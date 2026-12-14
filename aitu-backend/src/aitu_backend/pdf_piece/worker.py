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

The imports at the top are only the standard library: no thread exists before the cores are set.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict


def cores_for(asked: list[int], available: set[int]) -> set[int]:
    """The asked cores that this machine has; all the available ones when it has none of them."""
    return set(asked) & available or set(available)


def main(argv: list[str]) -> int:
    job = json.loads(open(argv[1], encoding="utf-8").read())
    cores = cores_for(job["cores"], os.sched_getaffinity(0))
    os.sched_setaffinity(0, cores)
    os.environ["AITU_OCR_MODELS"] = job[
        "models"
    ]  # before the reader's modules ask for their folders

    from aitu_backend.ocr.reader import Linea  # noqa: PLC0415 - the reader's modules load lazily
    from aitu_backend.pdf_piece.pool import Pool  # noqa: PLC0415 - only the standard library

    workers, threads = int(job.get("workers", 1)), int(job["threads"])
    pool = Pool(
        workers,
        threads,
        job["device"],
        sorted(cores),
        prep_workers=1 if workers <= 2 else 2,
        pin=workers > 1,  # one reader keeps all the cores of the job, as the one process always did
        **{k: job[k] for k in ("chain", "prep", "read") if k in job},
    )
    lineas = []
    with pool:
        print(f"cores {','.join(map(str, sorted(cores)))} threads {threads}", flush=True)
        print(f"workers {workers}", flush=True)
        total = len(job["pages"])
        pairs = [(job["path"], page) for page in job["pages"]]
        for done, res in enumerate(pool.read_pages(pairs), 1):
            if res.error:  # the page did not segment: the reading stops, with the reason
                raise RuntimeError(f"page {res.page} could not be read: {res.error}")
            lineas += [
                Linea(
                    res.page, r.linea, r.ann, r.error, round(r.seconds, 2), r.info if r.ann else {}
                )
                for r in res.lineas
            ]
            print(f"page {res.page} {done} {total}", flush=True)
    with open(job["out"], "w", encoding="utf-8") as f:
        json.dump([asdict(ln) for ln in lineas], f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
