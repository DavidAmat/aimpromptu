"""A piece made from the PDF of a printed piano sheet (implementation 07, Phase 7; the reader of implementation 08, Phase 5).

The flow, one piece per upload (the user's answer 1 of the first discussion):

1. :func:`ingest`: the uploaded PDF is checked (a PDF, at most :data:`MAX_BYTES`, at least one page, no password)
   and becomes a new project of the user's Personal Vault with one part of source kind ``pdf``, no audio and no
   notes yet. The PDF is kept as a temporary file of the part (``paths.pdf_source_path``), as a video is.
2. :func:`picture`: a small picture of a page, for the page choice (cached in ``pdf/pages/``).
3. :func:`read_and_write`, the job ``pdf-read:<part>``: the reader's weights checked (``measure``), the chosen
   pages read in one child process (``pdf_piece.reading.read_pdf``: on the GPU when it has room, else on the CPU;
   one annotation per línea, :mod:`aitu_backend.ocr`), then :func:`write`. :func:`stop` stops it after the page in
   progress.
4. :func:`write`: what a piece needs. The second pass of implementation 08 (``ocr.reader.piece``) gives the notes
   that sound and the sheet as printed. ``notes.pmn`` from its notes (negra = 500 ms, the hands of the print, saved
   as a whole), ``sheet.f1`` from its sheet, marked ``printed`` (kept as printed,
   :mod:`aitu_backend.part_sheet.printed`; the AI does not write it), for the same ``handsRevision``, and the piano
   sound of the notes (:mod:`.sound`). ``read.json`` keeps what was read. A second reading of the same part
   replaces the notes and the sheet, as a new transcription does (the old ones go to the history).

A piece read from a PDF has no recording: its status is the one of From scratch (only the Sheet step,
``pieces.status``), and its Sheet tab plays the piano sound.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import uuid as uuid_module
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.matrix.time_grid import DEFAULT_FRAME_MS
from aitu_backend.pmn import events_file
from aitu_backend.progress import BaseProgress, default_reporter
from aitu_backend.storage import bundle, paths
from aitu_backend.transcription import pipeline
from aitu_backend.transcription.engine import NoteEvent

__all__ = [
    "ENGINE",
    "MAX_BYTES",
    "MAX_PAGES_READ",
    "Ingested",
    "NotAPdf",
    "Stopped",
    "Written",
    "info",
    "ingest",
    "picture",
    "arm",
    "attach",
    "in_span",
    "span_of",
    "pages_of",
    "read_and_write",
    "stop",
    "write",
]

log = logging.getLogger(__name__)

#: The ``engine`` of ``notes.pmn`` for notes read from a PDF.
ENGINE = "pdf-reader"
#: The largest PDF taken (a scanned book of a few hundred pages is 50 to 150 MB).
MAX_BYTES = 300 * 1024 * 1024
#: The most pages one piece reads (about 2 minutes each on the CPU).
MAX_PAGES_READ = 60
#: The widths a page picture is drawn at, in pixels.
PICTURE_MIN, PICTURE_MAX = 80, 1600
#: The velocity of every note read from a print (it says nothing about loudness), as the video reader does.
VELOCITY = 64


class NotAPdf(ValueError):
    """The upload is not a PDF this app reads (or it is too large, empty, or locked)."""


class Stopped(RuntimeError):
    """The user stopped the reading."""


class PageNotRead(RuntimeError):
    """The reader found no music on the chosen pages, or it failed: the message says it in the user's words; the
    reader's own error goes to the log. A page with no music (a title page, a page of text) gives no línea and no
    error; only when no page gave music is the reading refused."""

    def __init__(self, page: int | None, *, no_music: bool = False) -> None:
        self.page = page
        if no_music:
            message = "No music was found on these pages. Choose the pages with the staves and read again."
        else:
            where = f"Page {page}" if page is not None else "A page"
            message = f"{where} could not be read. Leave it out and read again."
        super().__init__(message)


@dataclass(frozen=True)
class Ingested:
    project_id: str
    part_id: str
    title: str
    pages: int


@dataclass
class Written:
    """What one reading wrote, for the job's ``done`` frame and ``read.json``."""

    part_id: str
    pages: list[int]
    notes: int
    device: str
    seconds: float
    #: What the second pass found, by kind (``time-guess``, ``grupo-cut``, ...), and the líneas not read.
    changes: dict[str, Any] = field(default_factory=dict)
    #: What ``frames.check`` finds in the sheet (empty on a good reading).
    problems: list[str] = field(default_factory=list)
    #: The lab commit the reader was copied from (``ocr/granular/__init__.py``'s header).
    reader: str | None = None
    #: The líneas read (one annotation each), and those that failed.
    lineas: int = 0
    failed_lineas: int = 0


# ------------------------------------------------------------------ the upload


def _open(path: Path) -> Any:
    import pymupdf  # noqa: PLC0415 - only for PDF pieces

    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # pymupdf raises its own types for a broken file
        raise NotAPdf("This file is not a PDF that can be read.") from exc
    if not doc.is_pdf:
        doc.close()
        raise NotAPdf("This file is not a PDF.")
    if doc.needs_pass:
        doc.close()
        raise NotAPdf("This PDF is locked with a password.")
    if doc.page_count == 0:
        doc.close()
        raise NotAPdf("This PDF has no pages.")
    return doc


def _info_path(part_id: str) -> Path:
    return paths.pdf_dir(part_id) / "pdf.json"


def info(part_id: str) -> dict[str, Any]:
    """What the part knows of its PDF: ``fileName``, ``pages``, ``sizeBytes``, ``uploaded``, and ``read`` (the last
    reading: pages, notes, device, seconds) once it was read. Raises ``FileNotFoundError`` for a part with no PDF.
    """
    path = _info_path(part_id)
    if not path.is_file() or not paths.pdf_source_path(part_id).is_file():
        raise FileNotFoundError("This piece has no PDF.")
    return json.loads(path.read_text(encoding="utf-8"))


def _save_info(part_id: str, payload: dict[str, Any]) -> None:
    path = _info_path(part_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def ingest(
    stream: BinaryIO, filename: str, *, owner_id: int | None, title: str | None = None
) -> Ingested:
    """The uploaded PDF made into a new project (module, step 1). Raises :class:`NotAPdf`."""
    name = Path(filename or "").name
    if not name.lower().endswith(".pdf"):
        raise NotAPdf(f"'{name or 'The file'}' is not a PDF file (.pdf).")
    upload_dir = paths.tmp_dir()
    upload_dir.mkdir(parents=True, exist_ok=True)
    temporary = upload_dir / f".upload-{uuid_module.uuid4().hex}.pdf"
    try:
        size = 0
        with temporary.open("wb") as handle:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise NotAPdf(f"This PDF is larger than {MAX_BYTES // (1024 * 1024)} MB.")
                handle.write(chunk)
        with temporary.open("rb") as handle:
            if not handle.read(1024).lstrip().startswith(b"%PDF"):
                raise NotAPdf("This file is not a PDF.")
        doc = _open(temporary)
        pages = doc.page_count
        doc.close()
        words = (title or "").strip() or Path(name).stem
        project = bundle.create_project(
            owner_id=owner_id,
            title=words,
            source=bundle.PartSource(kind="pdf", format="pdf", original_filename=name),
            frame_ms=DEFAULT_FRAME_MS,
        )
        part_id = project.parts[0].id
        destination = paths.pdf_source_path(part_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(temporary), destination)
        _save_info(
            part_id,
            {
                "fileName": name,
                "pages": pages,
                "sizeBytes": size,
                "uploaded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
        )
        return Ingested(project_id=project.id, part_id=part_id, title=words, pages=pages)
    finally:
        temporary.unlink(missing_ok=True)


def picture(part_id: str, page: int, width: int) -> Path:
    """A PNG of ``page`` (from 1), ``width`` pixels wide (kept between :data:`PICTURE_MIN` and
    :data:`PICTURE_MAX`), made once. Raises ``FileNotFoundError`` and ``IndexError``."""
    width = max(PICTURE_MIN, min(PICTURE_MAX, int(width)))
    source = paths.pdf_source_path(part_id)
    if not source.is_file():
        raise FileNotFoundError("This piece has no PDF.")
    path = paths.pdf_dir(part_id) / "pages" / f"p{page}-w{width}.png"
    if path.is_file():
        return path
    import pymupdf  # noqa: PLC0415

    doc = _open(source)
    try:
        if not 1 <= page <= doc.page_count:
            raise IndexError(f"The PDF has {doc.page_count} pages.")
        one = doc[page - 1]
        zoom = width / max(one.rect.width, 1.0)
        pix = one.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        pix.save(str(tmp), output="png")
        tmp.replace(path)
    finally:
        doc.close()
    return path


# ------------------------------------------------------------------ the job

_stops: dict[str, threading.Event] = {}
_stops_lock = threading.Lock()


def arm(part_id: str) -> None:
    """A reading of ``part_id`` is about to be submitted: :func:`stop` works while it waits in the GPU queue."""
    with _stops_lock:
        flag = _stops.get(part_id)
        if flag is None or flag.is_set():
            _stops[part_id] = threading.Event()


def stop(part_id: str) -> bool:
    """Ask the reading of ``part_id`` to stop; whether one was going."""
    with _stops_lock:
        flag = _stops.get(part_id)
    if flag is None:
        return False
    flag.set()
    return True


def pages_of(text: str | list[int], count: int, limit: int | None = MAX_PAGES_READ) -> list[int]:
    """The pages a user chose (``"1-3, 5"`` or a list), from 1, in order, each once, at most ``limit`` of them (``None``:
    no limit, for a work of a book that the ingest cut). Raises ``ValueError``."""
    chosen: list[int] = []
    if isinstance(text, str):
        for piece in text.replace(" ", "").split(","):
            if not piece:
                continue
            a, dash, b = piece.partition("-")
            try:
                first, last = int(a), int(b) if dash else int(a)
            except ValueError:
                raise ValueError(f"'{piece}' is not a page or a range of pages.") from None
            if last < first:
                raise ValueError(f"'{piece}': the range goes backwards.")
            chosen.extend(range(first, last + 1))
    else:
        chosen = [int(p) for p in text]
    out = sorted(set(chosen))
    if not out:
        raise ValueError("Choose at least one page.")
    if out[0] < 1 or out[-1] > count:
        raise ValueError(f"The PDF has pages 1 to {count}.")
    if limit is not None and len(out) > limit:
        raise ValueError(f"One piece reads at most {limit} pages.")
    return out


def read_and_write(
    part_id: str, pages: list[int], *, reporter: BaseProgress | None = None
) -> Written:
    """The job (module, step 3): ``measure`` (the reader's weights checked), ``read`` (one tick per page), ``write``."""
    from aitu_backend.pdf_piece import networks, reading  # noqa: PLC0415

    progress = default_reporter(reporter)
    source = paths.pdf_source_path(part_id)
    if not source.is_file():
        raise FileNotFoundError("This piece has no PDF.")
    with _stops_lock:
        flag = _stops.setdefault(part_id, threading.Event())
    try:
        with progress.stage("measure", total=1) as stage:
            networks.check()
            stage.advance(1)
        if flag.is_set():
            raise Stopped("The reading was stopped.")
        with progress.stage("read", total=len(pages)) as stage:
            finished: list[int] = []

            def on_page(page: int, done: int, total: int) -> None:
                finished.append(page)
                stage.advance(1, f"page {page}")
                if flag.is_set():
                    raise Stopped("The reading was stopped.")

            try:
                read = reading.read_pdf(source, pages, on_page=on_page)
            except (Stopped, networks.NetworksError):
                raise
            except Exception as exc:
                # The pages are read in order: the one that failed is the first not finished.
                failed = next((p for p in pages if p not in finished), None)
                log.exception("The reader failed on page %s of %s", failed, part_id)
                raise PageNotRead(failed) from exc
        if flag.is_set():
            raise Stopped("The reading was stopped.")
        read.lineas = in_span(read.lineas, part_id)
        if not any(ln.ann for ln in read.lineas):
            if any(ln.error for ln in read.lineas):
                failed = next(ln.page for ln in read.lineas if ln.error)
                raise PageNotRead(failed)
            raise PageNotRead(None, no_music=True)
        with progress.stage("write", total=1) as stage:
            written = write(
                part_id, read.lineas, pages=pages, device=read.device, seconds=read.seconds
            )
            stage.advance(1)
        return written
    finally:
        with _stops_lock:
            if _stops.get(part_id) is flag:
                _stops.pop(part_id, None)


def span_of(part_id: str) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """The span ``((page, linea), (page, linea))`` of the work in this piece's own PDF, for a piece the ingest cut from a book
    (``pdf.json``'s ``book``); ``None`` for any other piece."""
    try:
        book = info(part_id).get("book")
    except FileNotFoundError:
        return None
    if not book or not book.get("span"):
        return None
    a, b = book["span"]["start"], book["span"]["end"]
    return (int(a["page"]), int(a["linea"])), (int(b["page"]), int(b["linea"]))


def in_span(lineas: list[Any], part_id: str) -> list[Any]:
    """The líneas inside the work's span: on a page the work shares with a neighbour, the neighbour's líneas stay out."""
    span = span_of(part_id)
    if span is None:
        return lineas
    return [ln for ln in lineas if span[0] <= (ln.page, ln.linea) <= span[1]]


def attach(
    part_id: str, source: Path, *, file_name: str, pages: int, extra: dict[str, Any] | None = None
) -> None:
    """The PDF of a part that was made by something other than an upload (the ingest of a book): ``source`` is copied to the
    part's PDF place and ``pdf.json`` is written, with ``extra`` (the ``book`` of a work) in it. Safe to repeat.
    """
    destination = paths.pdf_source_path(part_id)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(".tmp")
    shutil.copyfile(source, tmp)
    tmp.replace(destination)
    _save_info(
        part_id,
        {
            "fileName": file_name,
            "pages": pages,
            "sizeBytes": destination.stat().st_size,
            "uploaded": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **(extra or {}),
        },
    )


def _reader_commit() -> str | None:
    """The lab commit the reader was copied from (in the first line of every copied file: ``(lab commit <c>)``)."""
    path = Path(__file__).resolve().parent.parent / "ocr" / "granular" / "__init__.py"
    try:
        first = path.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError):
        return None
    _, mark, rest = first.partition("(lab commit ")
    return rest.split(")")[0] if mark else None


def write(
    part_id: str,
    lineas: list[Any],
    *,
    pages: list[int],
    device: str = "cpu",
    seconds: float = 0.0,
    sound_too: bool = True,
) -> Written:
    """What a piece needs from the líneas of a reading (module, step 4), under the part's lock. ``sound_too=False`` leaves the
    piano sound out: ``GET /audio/{uuid}/file`` makes it on demand (:func:`sound.wav_for`), as the ingest of a book does.
    """
    from aitu_backend.editing import history  # noqa: PLC0415 - history imports pipeline
    from aitu_backend.ocr import reader as ocr_reader  # noqa: PLC0415
    from aitu_backend.part_sheet import build, edits, printed, store  # noqa: PLC0415
    from aitu_backend.pdf_piece import sound  # noqa: PLC0415
    from aitu_backend.pmn.columns import decode_hands  # noqa: PLC0415
    from aitu_backend.sheet.sheet import f1  # noqa: PLC0415
    from aitu_backend.sheet.sheet.frames import check  # noqa: PLC0415

    result = ocr_reader.piece(lineas)
    sheet = result.sheet
    sheet.printed = True
    changes: dict[str, Any] = {}
    for p in result.problems:
        changes[p.kind] = changes.get(p.kind, 0) + 1
    failed = sum(1 for ln in lineas if ln.ann is None)
    if failed:
        changes["lineas-not-read"] = failed
    body = result.pmn
    hands = decode_hands(body["hand"]) if body["key"] else []
    events = [
        NoteEvent(
            midi_note=int(key) + LOWEST_MIDI,
            start=float(on) / 1000.0,
            end=(float(on) + float(length)) / 1000.0,
            velocity=VELOCITY,
            hand={1: "right", 2: "left"}.get(int(hand)),
        )
        for key, on, length, hand in zip(body["key"], body["onMs"], body["lenMs"], hands)
    ]
    events.sort(key=lambda event: (event.start, event.midi_note))
    duration = max((event.end for event in events), default=0.0) + 0.5
    with pipeline.piece_lock(part_id):
        before = events_file.read_header(pipeline.events_path(part_id))
        had = pipeline.has_events(part_id)
        if had:
            history.snapshot_notes(part_id, reason="a new reading of the PDF replaced these notes")
        notes_revision = before.notes_revision + 1 if had else 1
        header = replace(
            before,
            engine=ENGINE,
            notes_revision=notes_revision,
            hands_revision=before.hands_revision + 1,
            # The print says the hand of every note: the hands are saved as a whole for these notes.
            hands_notes_revision=notes_revision,
            lag_correction_ms=0.0,
        )
        title = bundle.read_project(_project_of(part_id)).title or None
        pipeline.save_note_events(part_id, events, duration, title, header=header)
        written_header = events_file.read_header(pipeline.events_path(part_id))
        # ``notes.pmn`` keeps the times to 0.1 ms: the sheet is laid on the notes as stored (kept as printed,
        # :mod:`aitu_backend.part_sheet.printed`), so that its columns are the print columns of these times.
        stored = pipeline.load_note_events(part_id)
        sheet = printed.reapply(sheet, events_file.notes_from_events(stored.events))
        problems = check(sheet)
        text = f1.write(sheet, mode="frames")
        pipeline.clear_rhythm(part_id)
        pipeline.clear_needs_rederivation(part_id)
        # Not ``pipeline.clear_new_sheet``: that asks the AI for the sheet, and the AI does not write this one.
        store.clear(part_id)
        edits.forget(part_id)
        store.save(
            part_id,
            text,
            store.Record(
                source="algorithm",
                hands_revision=written_header.hands_revision,
                quarter_ms=sheet.quarter_ms,
                reference="pdf",
                written=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                printed=True,
            ),
        )
        build.forget(part_id)
    if sound_too:
        started = time.monotonic()
        try:
            sound.wav_for(part_id)
        except Exception as exc:  # noqa: BLE001 - a piano that cannot play never fails a reading
            # ``GET /audio/{uuid}/file`` tries the sound again when the Sheet tab asks for it.
            log.warning("pdf piece %s: the sound could not be made: %s", part_id, exc)
        else:
            log.info(
                "pdf piece %s: %d notes, sound in %.1f s",
                part_id,
                len(events),
                time.monotonic() - started,
            )
    out = Written(
        part_id=part_id,
        pages=list(pages),
        notes=len(events),
        device=device,
        seconds=round(float(seconds), 2),
        changes=changes,
        problems=list(problems),
        reader=_reader_commit(),
        lineas=sum(1 for ln in lineas if ln.ann is not None),
        failed_lineas=failed,
    )
    try:
        payload = info(part_id)
    except FileNotFoundError:
        payload = {}
    payload["read"] = {
        **asdict(out),
        "written": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _save_info(part_id, payload)
    return out


def _project_of(part_id: str) -> str:
    from aitu_backend.storage import locate  # noqa: PLC0415

    return locate.part(part_id).project_id
