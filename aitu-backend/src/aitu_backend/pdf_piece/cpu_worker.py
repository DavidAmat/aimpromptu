"""The child process of a PDF reading on the CPU (implementation 07, Phase 6, the user's decision 6).

Run by :func:`aitu_backend.pdf_piece.reading.read_on_cpu` as
``python -m aitu_backend.pdf_piece.cpu_worker <job.json>``. Before it loads numpy or torch, it ties
itself to the job's cores (on this machine 16-31, the efficiency cores of the i9-14900KF: the fast
cores reach 100 °C in seconds with only 4 threads of the networks, Phase 6 report section 5.3), so
every thread it starts later stays on them. Then it reads the pages with the job's number of torch
threads and writes the :class:`~aitu_backend.omr.reading.Reading` as a pickle.

Lines on stdout, for the parent: ``cores <c1,c2,...> threads <n>`` once the networks are loaded,
then ``page <page> <done> <total>`` after each page. Errors go to stderr, with a non-zero exit.

The imports at the top are only the standard library: ``aitu_backend`` and ``aitu_backend.pdf_piece``
import nothing at load, so no thread exists before the cores are set.
"""

from __future__ import annotations

import json
import os
import pickle
import sys


def cores_for(asked: list[int], available: set[int]) -> set[int]:
    """The asked cores that this machine has; all the available ones when it has none of them."""
    return set(asked) & available or set(available)


def main(argv: list[str]) -> int:
    job = json.loads(open(argv[1], encoding="utf-8").read())
    cores = cores_for(job["cores"], os.sched_getaffinity(0))
    os.sched_setaffinity(0, cores)

    import torch  # noqa: PLC0415

    torch.set_num_threads(job["threads"])
    from aitu_backend.omr import models, reader  # noqa: PLC0415

    nets = models.load(job["models"], device="cpu")
    print(
        f"cores {','.join(map(str, sorted(cores)))} threads {torch.get_num_threads()}", flush=True
    )

    def on_page(page, done: int, total: int) -> None:
        print(f"page {page.page} {done} {total}", flush=True)

    out = reader.read_pdf(
        job["path"], job["pages"], nets, device="cpu", space=job["space"], on_page=on_page
    )
    with open(job["out"], "wb") as f:
        pickle.dump(out.reading, f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
