"""The child process of a PDF reading (implementation 08, Phase 5; the cores of implementation 07, decision 6; the pool of
implementation 09, Phase 2).

Run by :func:`aitu_backend.pdf_piece.reading.read_pdf` as ``python -m aitu_backend.pdf_piece.worker <job.json>``, on the
GPU or on the CPU (``CUDA_VISIBLE_DEVICES=""``). Before it loads numpy or torch, it ties itself to the job's cores (on
this machine 16-31, the efficiency cores of the i9-14900KF: the fast cores reach 100 °C in seconds with only 4 threads
of the networks), so every process and thread it starts later stays on them. Then it starts a pool
(:class:`aitu_backend.pdf_piece.pool.Pool`) of ``workers`` reader processes, each with the scene-9 chain
(:class:`aitu_backend.ocr.reader.Reader` reads one línea after another the same way) loaded once, ``threads`` torch
threads each and, with several, one core each, reads the pages and writes the líneas as JSON, in reading order.

Lines on stdout, for the parent: ``cores <c1,c2,...> threads <n>`` and ``workers <n>`` once the readers are loaded, then
``page <page> <done> <total>`` after each page, in the order of the job's pages. Errors go to stderr, with a non-zero
exit: a page that cannot be cut (segmented) stops the reading, as it always did; a línea that fails is kept with its
error and the others are still read. The readers die with this process (the parent kills it to stop a reading).

Four options more, for the ingest job of implementation 09, Phase 5 (:mod:`aitu_backend.pdf_ingest`); with none of them
the child does what it always did:

* ``seg_dir``: the folder of the exact segments (``pNNNN.pkl``) the page cutter uses instead of segmenting the page;
* ``page_dir``: each page's líneas are written to ``pNNNN.json`` (``{"page", "device", "lineas"}``, or ``{"page", "error"}``) as
  soon as the page is done, so a crash loses only the pages in flight;
* ``keep_going``: a page that cannot be cut is written with its error and the others are read (``page <n> <done> <total>``
  still follows it, then ``pageerror <n>``);
* ``stop_file``: when this file appears, no new page starts and the child ends after the open pages (``stopped <done>`` on
  stdout, exit 0).

The imports at the top are only the standard library: no thread exists before the cores are set.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from dataclasses import asdict


def cores_for(asked: list[int], available: set[int]) -> set[int]:
    """The asked cores that this machine has; all the available ones when it has none of them."""
    return set(asked) & available or set(available)


def _write_atomic(path: str, body: object) -> None:
    """``body`` as JSON at ``path``: written to a temporary name and then renamed, so the file is whole or absent."""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(body, f)
    os.replace(tmp, path)


def _watch(stop_file: str, pool) -> None:
    """Wait for ``stop_file`` and then tell the pool to start no new page."""
    while not os.path.exists(stop_file):
        time.sleep(0.2)
    pool.finish_open()


def _die_with_parent(parent: int | None) -> None:
    """Linux: SIGKILL this process when the parent dies, so a killed ingest job leaves no reading child (and, through the
    pool's own setting, no reader process) on the GPU."""
    try:
        import ctypes  # noqa: PLC0415
        import signal  # noqa: PLC0415

        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
        if parent is not None and os.getppid() != parent:  # it died before the line above
            os._exit(1)
    except (OSError, AttributeError):
        pass


def main(argv: list[str]) -> int:
    job = json.loads(open(argv[1], encoding="utf-8").read())
    _die_with_parent(job.get("parent"))
    with contextlib.suppress(OSError):
        os.setpriority(os.PRIO_PROCESS, 0, 19)  # after everybody else; the readers inherit it
    cores = cores_for(job["cores"], os.sched_getaffinity(0))
    os.sched_setaffinity(0, cores)
    os.environ["AITU_OCR_MODELS"] = job[
        "models"
    ]  # before the reader's modules ask for their folders

    from aitu_backend import config  # noqa: PLC0415 - after the cores are set
    from aitu_backend.ocr.reader import Linea  # noqa: PLC0415 - the reader's modules load lazily
    from aitu_backend.pdf_piece.pool import Pool  # noqa: PLC0415 - only the standard library

    if job.get(
        "seg_dir"
    ):  # the pool's processes inherit it: the page cutter uses the exact segments
        os.environ["AITU_PDF_SEG_DIR"] = job["seg_dir"]
    workers, threads = int(job.get("workers", 1)), int(job["threads"])
    pool = Pool(
        workers,
        threads,
        job["device"],
        sorted(cores),
        prep_workers=1 if workers <= 2 else 2,
        pin=workers > 1,  # one reader keeps all the cores of the job, as the one process always did
        stagger_s=config.omr_stagger_s() if workers > 2 else 0.0,
        ramp_s=config.omr_ramp_s() if workers > 2 else 0.0,
        spread=config.omr_core_cluster(),
        wait_all=False,  # the first reader reads while the others load
        **{k: job[k] for k in ("chain", "prep", "read") if k in job},
    )
    lineas = []
    page_dir = job.get("page_dir")
    stop_file = job.get("stop_file")
    stopped = False
    if page_dir:
        os.makedirs(page_dir, exist_ok=True)
    with pool:
        print(f"cores {','.join(map(str, sorted(cores)))} threads {threads}", flush=True)
        print(f"workers {workers}", flush=True)
        total = len(job["pages"])
        pairs = [(job["path"], page) for page in job["pages"]]
        if stop_file:
            threading.Thread(
                target=_watch, args=(stop_file, pool), daemon=True, name="stop-watch"
            ).start()
        done = 0
        for done, res in enumerate(pool.read_pages(pairs), 1):
            if res.error and not job.get("keep_going"):
                # the page did not segment: the reading stops, with the reason
                raise RuntimeError(f"page {res.page} could not be read: {res.error}")
            found = [
                Linea(
                    res.page, r.linea, r.ann, r.error, round(r.seconds, 2), r.info if r.ann else {}
                )
                for r in res.lineas
            ]
            lineas += found
            if page_dir:
                body = (
                    {"page": res.page, "error": res.error}
                    if res.error
                    else {
                        "page": res.page,
                        "device": job["device"],
                        "lineas": [asdict(ln) for ln in found],
                    }
                )
                _write_atomic(os.path.join(page_dir, f"p{res.page:04d}.json"), body)
            print(f"page {res.page} {done} {total}", flush=True)
            if res.error:
                print(f"pageerror {res.page}", flush=True)
        stopped = done < total
        if stopped:
            print(f"stopped {done}", flush=True)
    with open(job["out"], "w", encoding="utf-8") as f:
        json.dump([asdict(ln) for ln in lineas], f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
