"""A PDF read on the right device (implementation 07, Phase 6, the user's decision 6, 2026-11-18).

:func:`read_pdf` reads the pages of one piece with :func:`aitu_backend.omr.reader.read_pdf` and
gives its :class:`~aitu_backend.omr.reading.Reading`:

* **on the GPU** (:func:`aitu_backend.pdf_piece.networks.device` says ``cuda``: the GPU has room),
  inside the backend's process, with the networks loaded once; the GPU memory given back after;
* **on the CPU** otherwise, in a child process (:mod:`aitu_backend.pdf_piece.cpu_worker`) tied to
  :func:`aitu_backend.config.omr_cpu_cores` with :func:`aitu_backend.config.omr_cpu_threads` torch
  threads: by default the efficiency cores 16-31 and 4 threads. Torch's own choice (24 threads on
  every core), and even 4 threads on the fast cores, heat this machine's i9-14900KF to 100 °C in
  seconds (Phase 6 report, section 5.3). A child process keeps the setting out of the backend (torch's
  threads are one setting per process) and can be stopped at once. One CPU reading at a time.

``on_page(page, done, total)`` is called after each page with the page number (from 1); when it
raises, the reading stops (the child process is killed) and the exception goes on.

    read = reading.read_pdf(path, [3, 4, 5], space=space, on_page=progress)
    notes = app.to_notes(read.reading)
"""

from __future__ import annotations

import json
import logging
import os
import pickle
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from aitu_backend import config
from aitu_backend.pdf_piece import networks

if TYPE_CHECKING:  # the reader loads OpenCV, pymupdf and scipy: only when a reading runs
    from aitu_backend.omr.reading import Reading

__all__ = ["PdfReading", "ReadingError", "read_on_cpu", "read_on_gpu", "read_pdf"]

log = logging.getLogger(__name__)

OnPage = Callable[[int, int, int], None]

#: Held by a reading on the CPU: one at a time, so two readings never add up their threads.
_cpu_lock = threading.Lock()


class ReadingError(RuntimeError):
    """A reading on the CPU failed in its child process; the message holds the end of its errors."""


@dataclass
class PdfReading:
    reading: "Reading"
    device: str  # "cuda" or "cpu"
    seconds: float
    cores: list[int] = field(default_factory=list)  # the cores of a reading on the CPU
    threads: int = 0  # its torch threads


def read_pdf(
    path: str | Path,
    pages: list[int],
    *,
    space: str | float = "pdf",
    on_page: OnPage | None = None,
) -> PdfReading:
    """The pages of one piece read in one call (the state goes from page to page), GPU or CPU."""
    if networks.device() == "cuda":
        return read_on_gpu(path, pages, space=space, on_page=on_page)
    return read_on_cpu(path, pages, space=space, on_page=on_page)


def read_on_gpu(
    path: str | Path, pages: list[int], *, space: str | float = "pdf", on_page: OnPage | None = None
) -> PdfReading:
    from aitu_backend.omr import reader  # noqa: PLC0415

    nets = networks.load("cuda")
    start = time.perf_counter()
    try:
        out = reader.read_pdf(
            path,
            pages,
            nets,
            device="cuda",
            space=space,
            on_page=(
                None if on_page is None else (lambda p, done, total: on_page(p.page, done, total))
            ),
        )
    finally:
        networks.release(nets)
    return PdfReading(out.reading, "cuda", time.perf_counter() - start)


def read_on_cpu(
    path: str | Path, pages: list[int], *, space: str | float = "pdf", on_page: OnPage | None = None
) -> PdfReading:
    networks.check()  # a missing or wrong file is said here, in plain words, not by the child
    threads = config.omr_cpu_threads()
    asked = sorted(config.omr_cpu_cores())
    with _cpu_lock, tempfile.TemporaryDirectory(prefix="aitu-pdf-") as tmp:
        work = Path(tmp)
        job = {
            "path": str(Path(path).resolve()),
            "pages": list(pages),
            "space": space,
            "models": str(networks.folder()),
            "cores": asked,
            "threads": threads,
            "out": str(work / "reading.pickle"),
        }
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        env = dict(os.environ)
        env.update(
            CUDA_VISIBLE_DEVICES="",
            OMP_NUM_THREADS=str(threads),
            MKL_NUM_THREADS=str(threads),
            OPENBLAS_NUM_THREADS="1",
        )
        start = time.perf_counter()
        with open(work / "stderr.txt", "w+", encoding="utf-8") as err:
            child = subprocess.Popen(
                [sys.executable, "-m", "aitu_backend.pdf_piece.cpu_worker", str(work / "job.json")],
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
                env=env,
            )
            used: list[int] = []
            got_threads = 0
            try:
                assert child.stdout is not None
                for line in child.stdout:
                    words = line.split()
                    if words[:1] == ["cores"] and len(words) == 4:
                        used = [int(c) for c in words[1].split(",")]
                        got_threads = int(words[3])
                        log.info(
                            "Reading a PDF on the CPU: cores %s, %d threads", words[1], got_threads
                        )
                    elif words[:1] == ["page"] and len(words) == 4 and on_page is not None:
                        on_page(int(words[1]), int(words[2]), int(words[3]))
            except BaseException:
                child.kill()
                child.wait()
                raise
            code = child.wait()
            if code != 0:
                err.seek(0)
                tail = err.read()[-2000:].strip()
                raise ReadingError(f"The PDF reading on the CPU failed (exit {code}): {tail}")
        with open(job["out"], "rb") as f:
            result = pickle.load(f)  # written by our own child process just now
        return PdfReading(result, "cpu", time.perf_counter() - start, used, got_threads)
