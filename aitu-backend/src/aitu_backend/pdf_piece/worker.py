"""The child process of a PDF reading (implementation 08, Phase 5; the cores of implementation 07, decision 6).

Run by :func:`aitu_backend.pdf_piece.reading.read_pdf` as ``python -m aitu_backend.pdf_piece.worker <job.json>``, on the
GPU or on the CPU (``CUDA_VISIBLE_DEVICES=""``). Before it loads numpy or torch, it ties itself to the job's cores (on
this machine 16-31, the efficiency cores of the i9-14900KF: the fast cores reach 100 °C in seconds with only 4 threads
of the networks), so every thread it starts later stays on them; on the GPU the networks run on the card and the rest
of the reader (the decoders and the rules, pure Python) on those cores. Then it loads the reader
(:class:`aitu_backend.ocr.reader.Reader`), reads the pages and writes the líneas as JSON.

Lines on stdout, for the parent: ``cores <c1,c2,...> threads <n>`` once the reader is loaded, then
``page <page> <done> <total>`` after each page. Errors go to stderr, with a non-zero exit.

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
    os.environ["AITU_OCR_MODELS"] = job["models"]  # before the reader's modules ask for their folders

    import torch  # noqa: PLC0415

    torch.set_num_threads(job["threads"])
    from aitu_backend.ocr.reader import Reader  # noqa: PLC0415

    reader = Reader(job["device"], job["threads"])
    print(f"cores {','.join(map(str, sorted(cores)))} threads {torch.get_num_threads()}", flush=True)
    lineas = []
    total = len(job["pages"])
    for done, page in enumerate(job["pages"], 1):
        lineas += reader.page(job["path"], page)
        print(f"page {page} {done} {total}", flush=True)
    with open(job["out"], "w", encoding="utf-8") as f:
        json.dump([asdict(ln) for ln in lineas], f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
