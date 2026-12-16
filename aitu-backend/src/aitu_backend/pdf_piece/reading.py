"""A PDF read on the right device (implementation 08, Phase 5; the cores of implementation 07, decision 6; the pool of
implementation 09, Phase 2).

:func:`read_pdf` reads the pages of one piece in a child process (:mod:`aitu_backend.pdf_piece.worker`) that runs a pool of
reader processes (:mod:`aitu_backend.pdf_piece.pool`, each with the scene-9 chain of :class:`aitu_backend.ocr.reader.Reader`
loaded once) and gives its líneas (:class:`aitu_backend.ocr.reader.Linea`, one annotation each, the same bytes as one
process reading them one after another):

* **on the GPU** when :func:`aitu_backend.pdf_piece.networks.device` says ``cuda`` (the GPU has room). The job runs in
  the GPU queue of :mod:`aitu_backend.transcription.jobs`, so it never shares the card with a transcription. It starts
  :func:`networks.workers_for` readers (``AITU_OMR_GPU_WORKERS``, 10 at most, fewer when the card's free memory or the
  cores are fewer: about 2 GB each), one thread each; each caps its GPU memory (4 GB, 12 GB for the retry of a línea that
  ran out of it) and they give it all back when the child ends;
* **on the CPU** otherwise (``CUDA_VISIBLE_DEVICES=""``), one CPU reading at a time: ``AITU_OMR_CPU_WORKERS`` readers (1)
  of :func:`aitu_backend.config.omr_cpu_threads` threads.

In both cases the child is tied to :func:`aitu_backend.config.omr_cpu_cores`: by default the efficiency cores 16-31 (the
readers share them, one core each on the GPU). Torch's own choice (24 threads on every core), and even 4 threads on the
fast cores, heat this machine's i9-14900KF to 100 °C in seconds (07, Phase 6 report, section 5.3). A child process keeps
the setting out of the backend (torch's threads are one setting per process) and can be stopped at once: the readers
die with it. The compiled decoders (numba) keep their cache in :func:`aitu_backend.config.numba_cache_dir`.

For the ingest of a whole book (:mod:`aitu_backend.pdf_ingest`) :func:`read_pdf` also takes ``seg_dir`` (the exact segments the
page cutter uses), ``page_dir`` (each page's líneas written to its own file as soon as the page is done), ``keep_going`` (a page
that cannot be cut is written with its error and the others are read) and ``stop_file`` (when it appears, the reading ends after
the open pages: ``PdfReading.stopped``). With none of them the reading is what it always was.

``on_page(page, done, total)`` is called after each page with the page number (from 1), in the order of ``pages``; when it
raises, the reading stops (the child process is killed) and the exception goes on.

    read = reading.read_pdf(path, [3, 4, 5], on_page=progress)
    result = ocr.reader.piece(read.lineas)
"""

from __future__ import annotations

import json
import logging
import os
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

if TYPE_CHECKING:
    from aitu_backend.ocr.reader import Linea

__all__ = ["PdfReading", "ReadingError", "read_pdf"]

log = logging.getLogger(__name__)

OnPage = Callable[[int, int, int], None]

#: What the child loads inside its reader processes (``chain``, ``prep``, ``read`` as ``"module:function"``); empty: the app's
#: own (:mod:`aitu_backend.pdf_piece.pool`). The tests name fakes here.
READER: dict[str, str] = {}

#: Held by a reading on the CPU: one at a time, so two readings never add up their threads.
_cpu_lock = threading.Lock()


class ReadingError(RuntimeError):
    """A reading failed in its child process; the message holds the end of its errors."""


@dataclass
class PdfReading:
    lineas: list["Linea"]
    device: str  # "cuda" or "cpu"
    seconds: float
    cores: list[int] = field(default_factory=list)  # the cores of the child
    threads: int = 0  # the torch threads of each reader process
    workers: int = 0  # the reader processes (0: not told)
    stopped: bool = False  # ended early on its ``stop_file``: the pages not read are still to read
    page_errors: list[int] = field(
        default_factory=list
    )  # pages that could not be cut (``keep_going``)


def read_pdf(
    path: str | Path,
    pages: list[int],
    *,
    device: str | None = None,
    on_page: OnPage | None = None,
    seg_dir: str | Path | None = None,
    page_dir: str | Path | None = None,
    stop_file: str | Path | None = None,
    keep_going: bool = False,
    workers: int | None = None,
    on_child: Callable[[subprocess.Popen[str]], None] | None = None,
) -> PdfReading:
    """The pages of one piece read in one child process, on ``device`` (``None``: :func:`networks.device`), by ``workers`` readers
    (``None``: what the settings, the card and the machine's room allow, at least 1).
    ``on_child`` gets the child once it runs, for a caller that must be able to kill it at any moment.
    """
    extra = {
        k: (str(v) if k != "keep_going" else v)
        for k, v in (
            ("seg_dir", seg_dir),
            ("page_dir", page_dir),
            ("stop_file", stop_file),
            ("keep_going", keep_going),
        )
        if v
    }
    where = (
        networks.check()
    )  # a missing or wrong file is said here, in plain words, not by the child
    on = device or networks.device()
    if on == "cpu":
        with _cpu_lock:
            return _run(
                path,
                pages,
                on,
                where,
                on_page,
                workers=workers,
                on_child=on_child,
                **({"extra": extra} if extra else {}),
            )
    return _run(
        path,
        pages,
        on,
        where,
        on_page,
        workers=workers,
        on_child=on_child,
        **({"extra": extra} if extra else {}),
    )


def _run(
    path,
    pages,
    on: str,
    where: Path,
    on_page: OnPage | None,
    extra: dict | None = None,
    workers: int | None = None,
    on_child: Callable[[subprocess.Popen[str]], None] | None = None,
) -> PdfReading:
    from aitu_backend.ocr.reader import Linea  # noqa: PLC0415 - only the standard library at load

    threads = networks.threads_for(on)
    if workers is None:  # the machine's room too: the user keeps a part of it (``pdf_piece.room``)
        workers = min(networks.workers_for(on), max(1, networks.readers_that_fit(on)))
    asked = sorted(config.omr_cpu_cores())
    with tempfile.TemporaryDirectory(prefix="aitu-pdf-") as tmp:
        work = Path(tmp)
        job = {
            "path": str(Path(path).resolve()),
            "pages": list(pages),
            "device": on,
            "models": str(where),
            "cores": asked,
            "threads": threads,
            "workers": workers,
            "parent": os.getpid(),  # the child ends when this process dies
            **READER,
            **(extra or {}),
            "out": str(work / "lineas.json"),
        }
        (work / "job.json").write_text(json.dumps(job), encoding="utf-8")
        env = dict(os.environ)
        env.update(
            OMP_NUM_THREADS=str(threads), MKL_NUM_THREADS=str(threads), OPENBLAS_NUM_THREADS="1"
        )
        if on == "cpu":
            env["CUDA_VISIBLE_DEVICES"] = ""
        if not env.get("NUMBA_CACHE_DIR") and (cache := config.numba_cache_dir()) is not None:
            env["NUMBA_CACHE_DIR"] = str(
                cache
            )  # the compiled decoders: a writable folder that lasts
        # the child imports the same ``aitu_backend`` as this process (a checkout other than the installed one)
        root = str(Path(__file__).resolve().parents[2])
        env["PYTHONPATH"] = os.pathsep.join([root, *filter(None, [env.get("PYTHONPATH")])])
        start = time.perf_counter()
        with open(work / "stderr.txt", "w+", encoding="utf-8") as err:
            child = subprocess.Popen(
                [sys.executable, "-m", "aitu_backend.pdf_piece.worker", str(work / "job.json")],
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
                env=env,
            )
            if on_child is not None:
                on_child(child)
            used: list[int] = []
            got_threads = 0
            got_workers = 0
            stopped = False
            page_errors: list[int] = []
            try:
                assert child.stdout is not None
                for line in child.stdout:
                    words = line.split()
                    if words[:1] == ["cores"] and len(words) == 4:
                        used = [int(c) for c in words[1].split(",")]
                        got_threads = int(words[3])
                    elif words[:1] == ["workers"] and len(words) == 2:
                        got_workers = int(words[1])
                        log.info(
                            "Reading a PDF on %s: %d workers x %d threads, cores %s",
                            on,
                            got_workers,
                            got_threads,
                            ",".join(map(str, used)),
                        )
                    elif words[:1] == ["stopped"]:
                        stopped = True
                    elif words[:1] == ["pageerror"] and len(words) == 2:
                        page_errors.append(int(words[1]))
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
                raise ReadingError(f"The PDF reading on {on} failed (exit {code}): {tail}")
        rows = json.loads(Path(str(job["out"])).read_text(encoding="utf-8"))
        lineas = [Linea(**r) for r in rows]
        for ln in lineas:
            if ln.error:
                log.warning(
                    "PDF page %d, línea %d not read: %s",
                    ln.page,
                    ln.linea,
                    ln.error.strip().splitlines()[-1],
                )
        return PdfReading(
            lineas,
            on,
            time.perf_counter() - start,
            used,
            got_threads,
            got_workers,
            stopped,
            page_errors,
        )
