"""Segment pages into líneas and compases and write the JSON of each page (spec: ``aitu_ocr/segment/README.md``).

Usage (from ``aitu-backend``)::

    # one page, one PDF, a list of pages, or every PDF
    PYTHONPATH=ocr uv run python ocr/lab/segment.py page chopin__archive__chopin_op2_variations 9
    PYTHONPATH=ocr uv run python ocr/lab/segment.py pdf chopin__archive__chopin_op2_variations --jobs 6
    PYTHONPATH=ocr uv run python ocr/lab/segment.py list ocr/dataset/segments/dev-pages.csv --jobs 6 --overlays DIR
    PYTHONPATH=ocr uv run python ocr/lab/segment.py all --jobs 6

Each worker process is pinned to the cores 16-31 (``os.sched_setaffinity``) with one thread for numpy and OpenCV
(the machine overheats). The JSON files go to ``dataset/segments/<pdf_id>/p<NNNN>.json``; a timing log (one CSV row
per page: pdf_id, page, status, líneas, compases, seconds, renders, zoom) goes to ``--log`` (default
``RUNS/segment/timing-<time>.csv``).

**Running numbers.** ``number`` of líneas and compases counts from the start of the PDF, and ``cont_prev`` of the first
compás of a page depends on the last línea of the page before. ``pdf`` and ``all`` segment whole PDFs and number every
page (``before`` of each JSON: the líneas and compases of the pages before). ``page`` and ``list`` number a page only
when it is page 1 or the JSON of the page before is numbered; else the numbers and ``before`` stay null.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

CORES = set(range(16, 32))


def _pin() -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    try:
        os.sched_setaffinity(0, CORES & set(range(os.cpu_count() or 1)) or {0})
    except (AttributeError, OSError):
        pass
    import cv2

    cv2.setNumThreads(1)


_pin()

from aitu_ocr.pdfs import DATASET, RUNS, all_pdfs, pdf_id, pdf_path  # noqa: E402
from aitu_ocr.segment.model import PageSegments  # noqa: E402
from aitu_ocr.segment.page import segment_pdf_page  # noqa: E402
from aitu_ocr.segment.render import open_doc  # noqa: E402

OUT = DATASET / "segments"


def json_path(pid: str, page: int) -> Path:
    return OUT / pid / f"p{page:04d}.json"


def _work(args: tuple[str, int, str | None]) -> tuple[str, int, str, int, int, float, float, str]:
    pid, page, overlay_dir = args
    pdf = str(pdf_path(pid))
    seg, debug, img = segment_pdf_page(pdf, pid, page)
    path = json_path(pid, page)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(seg.dumps())
    if overlay_dir and seg.status == "ok":
        sys.path.insert(0, str(Path(__file__).parent))
        from overlay import write_overlays

        write_overlays(seg, pdf, Path(overlay_dir))
    return pid, page, seg.status, len(seg.lineas), seg.n_compases, seg.seconds, img.zoom if img else 0.0, seg.message[:120]


def _pdf_work(args: tuple[str, str | None]) -> list[tuple]:
    """Every page of one PDF, in order, numbered."""
    pid, overlay_dir = args
    doc = open_doc(str(pdf_path(pid)))
    rows = []
    before, open_before = (0, 0), False
    for page in range(1, doc.page_count + 1):
        rows.append(_work((pid, page, overlay_dir)))
        seg = PageSegments.load(json_path(pid, page))
        seg.number(before, open_before)
        json_path(pid, page).write_text(seg.dumps())
        before, open_before = seg.after(), seg.open_end
    return rows


def _number_from_previous(pid: str, page: int) -> None:
    """Number one page from the JSON of the page before (or as the first page)."""
    seg = PageSegments.load(json_path(pid, page))
    if page == 1:
        seg.number((0, 0), False)
    else:
        prev_path = json_path(pid, page - 1)
        if not prev_path.exists():
            return
        prev = PageSegments.load(prev_path)
        if prev.after() is None:
            return
        seg.number(prev.after(), prev.open_end)
    json_path(pid, page).write_text(seg.dumps())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=["page", "pdf", "list", "all"])
    ap.add_argument("args", nargs="*", help="page: pdf_id page; pdf: pdf_id ...; list: csv with pdf_id,page")
    ap.add_argument("--jobs", type=int, default=1, help="processes (at most 6 on this machine)")
    ap.add_argument("--overlays", default=None, help="also draw overlays to this folder")
    ap.add_argument("--log", type=Path, default=None)
    a = ap.parse_args()
    jobs = max(1, min(a.jobs, 6))
    t0 = time.perf_counter()
    rows: list[tuple] = []
    if a.mode in ("page", "list"):
        if a.mode == "page":
            tasks = [(a.args[0], int(a.args[1]), a.overlays)]
        else:
            with open(a.args[0]) as f:
                tasks = [(r["pdf_id"], int(r["page"]), a.overlays) for r in csv.DictReader(f)]
        if jobs == 1:
            rows = [_work(t) for t in tasks]
        else:
            with ProcessPoolExecutor(jobs, initializer=_pin) as ex:
                rows = list(ex.map(_work, tasks))
        for pid, page, *_ in rows:
            _number_from_previous(pid, page)
    else:
        pids = a.args if a.mode == "pdf" else [pdf_id(p) for p in all_pdfs()]
        tasks = [(pid, a.overlays) for pid in pids]
        if jobs == 1:
            for t in tasks:
                rows.extend(_pdf_work(t))
        else:
            with ProcessPoolExecutor(jobs, initializer=_pin) as ex:
                for r in ex.map(_pdf_work, tasks):
                    rows.extend(r)
    log = a.log or RUNS / "segment" / f"timing-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pdf_id", "page", "status", "lineas", "compases", "seconds", "zoom", "message"])
        w.writerows(rows)
    secs = sorted(r[5] for r in rows)
    if secs:
        p95 = secs[min(len(secs) - 1, int(round(0.95 * (len(secs) - 1))))]
        print(f"{len(rows)} pages in {time.perf_counter() - t0:.1f} s wall; per page median {secs[len(secs) // 2]:.3f} s, "
              f"p95 {p95:.3f} s, max {secs[-1]:.3f} s; statuses "
              + ", ".join(f"{s}={sum(1 for r in rows if r[2] == s)}" for s in ("ok", "no-staff", "error")))
    for r in rows:
        if r[2] == "error":
            print("ERROR", r)
    print("log:", log)


if __name__ == "__main__":
    main()
