"""A fake reader for the tests of the PDF reading pool: the chain, the page cutter and the reader of the child's pool,
named as ``"pdf_piece_fakes:chain"`` and so on (loaded inside the child and its reader processes; no GPU, no weights, no PDF).

``FAKE_PIDS`` (a folder) gets one file per reader process; the línea 2 of page 2 fails; the page 99 does not cut.
"""

from __future__ import annotations

import os
import time
from pathlib import Path


class Chain:
    def __init__(self, device="cpu", threads=1):
        self.device, self.threads = device, threads


def chain(device="cpu", threads=1):
    return Chain(device, threads)


def prep(path: str, page: int):
    if page == 99:
        raise ValueError("cannot cut page 99")
    return ("seg", page), [
        (k, {"page": page, "linea": k}, 1000) for k in range(1, 1 + 1 + page % 3)
    ]


def read(chain: Chain, ln: dict, seg):
    folder = os.environ.get("FAKE_PIDS")
    if folder:
        (Path(folder) / str(os.getpid())).write_text("x")
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0.02")) * (3 - ln["linea"]))
    if ln["page"] == 2 and ln["linea"] == 2:
        raise ValueError("a línea that cannot be read")
    info = {
        "numba": os.environ.get("NUMBA_CACHE_DIR", ""),
        "threads": os.environ.get("OMP_NUM_THREADS", ""),
        "cores": sorted(os.sched_getaffinity(0)),
        "device": chain.device,
    }
    return f"ann {ln['page']}:{ln['linea']}", info
