"""One work of the book written as a piece (implementation 09, Phase 5, notes section 2.4).

A project of the job's owner with one part of source kind ``pdf``, whose PDF holds only the pages of the work (cut with pymupdf), so
the piece stands alone. ``pdf.json`` gets ``book``: the library path of the book, its sha1, the book's page range, the span of the
work as ``(page, linea)`` of the piece's own PDF, the work's index, the job and the parts. Reading the piece again through
``/pdf/{uuid}/read`` keeps the span (:func:`aitu_backend.pdf_piece.piece.in_span`): the líneas of a neighbour work on a shared
page stay out.

The writing is a list of steps, each saved in ``works/NNN.json`` before the next begins, and each safe to repeat; the project id
is chosen and saved BEFORE the project is made, so a crash anywhere never makes a second project for the work:

``claimed`` (the id) -> ``created`` (the project) -> ``pdf`` (the cut PDF and ``pdf.json``) -> ``written`` (``piece.write``) ->
``filed`` (:mod:`aitu_backend.pdf_ingest.filing`; an error there is kept, never loses the piece, and a resume calls it again).

``FAULT`` is called after each step with its name; the tests raise from it to crash between any two steps.
"""

from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from aitu_backend.matrix.time_grid import DEFAULT_FRAME_MS
from aitu_backend.ocr.reader import Linea
from aitu_backend.pdf_ingest import filing, titles
from aitu_backend.pdf_ingest.state import JobDir, now, read_json, write_json
from aitu_backend.pdf_piece import piece
from aitu_backend.skeleton.model import FileHint, Work
from aitu_backend.storage import bundle, locate

__all__ = ["FAULT", "STEPS", "cut_pdf", "gather", "write_work"]

log = logging.getLogger(__name__)

STEPS = ("claimed", "created", "pdf", "written", "filed")

#: Called with the step's name after each step of the writing; the tests raise a crash from it.
FAULT: Callable[[str, int], None] | None = None


def _fault(step: str, index: int) -> None:
    if FAULT is not None:
        FAULT(step, index)


def cut_pdf(source: Path, first: int, last: int, out: Path) -> int:
    """Pages ``first``..``last`` (from 1) of ``source`` as a PDF at ``out``; the page count."""
    import pymupdf  # noqa: PLC0415

    with pymupdf.open(source) as src, pymupdf.open() as new:
        new.insert_pdf(src, from_page=first - 1, to_page=last - 1)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        new.save(tmp, garbage=1)
    tmp.replace(out)
    return last - first + 1


def gather(
    job: JobDir, work: Work
) -> tuple[list[Linea], list[dict[str, Any]], list[dict[str, Any]]]:
    """The líneas of the work, in order, from the page files: ``(lineas, failed lineas, failed pages)``.

    Only the líneas with ``start <= (page, linea) <= end`` of the skeleton belong to the work: a page that two works share is read
    once and given to both by this rule. Their ``page`` is the page of the piece's own PDF (the book's page - first + 1).
    """
    first = work.start.page
    lo, hi = (work.start.page, work.start.linea), (work.end.page, work.end.linea)
    out: list[Linea] = []
    failed: list[dict[str, Any]] = []
    bad_pages: list[dict[str, Any]] = []
    for page in range(first, work.end.page + 1):
        body = read_json(job.page_file(page))
        if body is None:
            continue
        if body.get("error"):
            bad_pages.append(
                {"page": page, "error": str(body["error"]).strip().splitlines()[-1][:300]}
            )
            continue
        for row in body.get("lineas", []):
            if not lo <= (page, int(row["linea"])) <= hi:
                continue
            out.append(Linea(**{**row, "page": page - first + 1}))
            if row.get("ann") is None:
                failed.append(
                    {
                        "page": page,
                        "linea": int(row["linea"]),
                        "error": (
                            str(row.get("error") or "").strip().splitlines()[-1][:300]
                            if row.get("error")
                            else ""
                        ),
                    }
                )
    return out, failed, bad_pages


def reading_facts(job: JobDir, work: Work) -> tuple[str, float]:
    """``(device, seconds)`` of the reading of the work, from its page files: the device(s) the pages were read on (``cuda``,
    ``cpu``, ``cuda+cpu`` for a job resumed on the other, ``unknown`` for a file without one), and the SUM of the seconds of the
    work's líneas, each as its own reader process measured it (the readers run side by side, so this is more than the wall time).
    """
    lo, hi = (work.start.page, work.start.linea), (work.end.page, work.end.linea)
    devices: set[str] = set()
    seconds = 0.0
    for page in range(work.start.page, work.end.page + 1):
        body = read_json(job.page_file(page))
        if body is None or body.get("error"):
            continue
        devices.add(str(body.get("device") or "unknown"))
        seconds += sum(
            float(ln.get("seconds") or 0.0)
            for ln in body.get("lineas", [])
            if lo <= (page, int(ln["linea"])) <= hi
        )
    return ("+".join(sorted(devices)) or "unknown"), round(seconds, 2)


def _own(pos: Any, first: int) -> dict[str, int]:
    return {"page": pos.page - first + 1, "linea": pos.linea}


def book_info(job: JobDir, meta: dict[str, Any], work: Work) -> dict[str, Any]:
    first, last = work.start.page, work.end.page
    return {
        "book": {
            "libraryPath": meta["library_path"],
            "sha1": meta.get("sha1"),
            "bookPages": [first, last],
            "bookPageCount": meta.get("pages"),
            "span": {"start": _own(work.start, first), "end": _own(work.end, first)},
            "work": work.index,
            "job": job.id,
            "parts": [
                {
                    "index": p.index,
                    "kind": p.kind,
                    "heading": p.heading,
                    **{"start": _own(p.start, first)},
                }
                for p in work.parts
            ],
        }
    }


def _project_ready(project_id: str) -> bool:
    try:
        bundle.read_project(project_id)
        return True
    except (locate.NotFound, FileNotFoundError, ValueError):
        return False


def _ensure_project(project_id: str, owner: int, title: str, file_name: str) -> None:
    """The project of the work, once: made when absent, left alone when whole, made again when a crash left half of it."""
    if _project_ready(project_id):
        return
    try:
        bundle.create_project(
            owner_id=owner,
            title=title,
            source=bundle.PartSource(kind="pdf", format="pdf", original_filename=file_name),
            frame_ms=DEFAULT_FRAME_MS,
            project_id=project_id,
        )
    except (
        FileExistsError
    ):  # rows or a folder without the project file: a crash in the middle of making it
        try:
            bundle.delete_project(project_id)
        except Exception:  # noqa: BLE001
            log.exception("could not remove the half-made project %s", project_id)
        bundle.create_project(
            owner_id=owner,
            title=title,
            source=bundle.PartSource(kind="pdf", format="pdf", original_filename=file_name),
            frame_ms=DEFAULT_FRAME_MS,
            project_id=project_id,
        )


def write_work(
    job: JobDir,
    meta: dict[str, Any],
    work: Work,
    file_hint: FileHint | None,
    *,
    owner: int,
    prefix: str = "",
    sound: bool = False,
) -> dict[str, Any]:
    """Write one work as a piece, from the first step it has not done; the state of the work (``works/NNN.json``)."""
    path = job.work_file(work.index)
    state = read_json(path) or {}
    state.setdefault("index", work.index)
    state["start"], state["end"] = work.start.to_json(), work.end.to_json()
    first, last = work.start.page, work.end.page

    def save(**changes: Any) -> None:
        state.update(changes)
        write_json(path, state)

    if state.get("status") == "failed" and not state.get("retryable"):
        return state
    if state.get("status") in ("failed", "pending"):
        for key in ("error", "retryable", "failed_pages", "failed_lineas"):
            state.pop(key, None)
        save(status="writing")
    if "project_id" not in state:
        save(
            project_id=uuid.uuid4().hex,
            title=titles.title_of(work, file_hint, prefix),
            stage="claimed",
            status="writing",
        )
        _fault("claimed", work.index)
    project_id, title = state["project_id"], state["title"]

    def reached(step: str) -> bool:
        return STEPS.index(state.get("stage", "claimed")) >= STEPS.index(step)

    if not reached("created") or not _project_ready(project_id):
        _ensure_project(project_id, owner, title, Path(meta["library_path"]).name)
        save(stage="created")
        _fault("created", work.index)
    lineas, failed, bad_pages = gather(job, work)
    pdf_name = Path(meta["library_path"]).name
    if not reached("pdf"):
        temp = job.works_dir / f"{work.index:03d}.pdf"
        pages = cut_pdf(job.source, first, last, temp)
        piece.attach(
            project_id, temp, file_name=pdf_name, pages=pages, extra=book_info(job, meta, work)
        )
        temp.unlink(missing_ok=True)
        save(stage="pdf")
        _fault("pdf", work.index)
    if not reached("written"):
        started = time.perf_counter()
        device, seconds = reading_facts(job, work)
        written = piece.write(
            project_id,
            lineas,
            pages=list(range(1, last - first + 2)),
            device=device,
            seconds=seconds,
            sound_too=sound,
        )
        save(
            stage="written",
            status="written",
            notes=written.notes,
            lineas=written.lineas,
            failed_lineas=failed,
            failed_pages=bad_pages,
            problems=list(written.problems),
            changes=written.changes,
            write_seconds=round(time.perf_counter() - started, 2),
            written=now(),
        )
        _fault("written", work.index)
    if state.get("filing", {}).get("status") != "filed":
        try:
            result = filing.file_work(
                project_id, work, meta["library_path"], file_hint, meta.get("sha1")
            )
            save(filing={"status": "filed", "result": result}, stage="filed")
        except filing.NotYet as exc:
            save(filing={"status": "not-yet", "error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - kept in the state; the piece stays
            log.exception("filing work %s of %s failed", work.index, job.id)
            save(filing={"status": "error", "error": f"{type(exc).__name__}: {exc}"[:500]})
        _fault("filed", work.index)
    return state


def fail_work(
    job: JobDir,
    work: Work,
    reason: str,
    bad_pages: list[dict[str, Any]] | None = None,
    *,
    retryable: bool = False,
) -> dict[str, Any]:
    """The work cannot be written (no music read, pages missing): no project is made (one that exists is kept, with its id, so a
    later write goes into it); the reason is in the state. ``retryable``: its pages were not read, so a resume that reads them
    writes the work."""
    old = read_json(job.work_file(work.index)) or {}
    state = {
        **{k: old[k] for k in ("project_id", "title", "stage", "filing") if k in old},
        "index": work.index,
        "start": work.start.to_json(),
        "end": work.end.to_json(),
        "status": "failed",
        "error": reason,
        "retryable": retryable,
        "failed_pages": bad_pages or [],
        "written": None,
    }
    write_json(job.work_file(work.index), state)
    return state


__all__ += ["book_info", "fail_work", "reading_facts"]
