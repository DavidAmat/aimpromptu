"""Every page of the book segmented once, by a few processes (implementation 09, Phase 5, notes section 2.1).

The segmentation is the one expensive step both the skeleton and the reader need. Each page is segmented here, in one of
``processes`` processes of one thread each (more than 8 overheat this machine's CPU), tied to the job's cores. Two files come
out of a page:

* ``seg/pNNNN.pkl``: the exact ``PageSegments``. The reader's page cutter uses it (:mod:`aitu_backend.pdf_piece.pool`): a rounded
  segment changes the reading, so the reader never sees the JSON;
* ``seg/pNNNN.json``: the rounded JSON the skeleton's ``seg_dir`` cache expects (``PageSegments.dumps``).

Then ``seg/pNNNN.meta.json`` (the page, its status, how many líneas, the seconds), written last: a page with its meta file is done.
The segmenter is named as ``"module:function"`` (``SEGMENTER``) and loaded inside the processes; the tests name a fake.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import pickle
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable

from aitu_backend.pdf_ingest.state import write_json

__all__ = ["SEGMENTER", "segment_pages"]

SEGMENTER = "aitu_backend.ocr.core.segment:segment_page"


def _init(cores: list[int]) -> None:
    """In a segmentation process: its cores, one thread of everything."""
    try:
        os.sched_setaffinity(0, set(cores) & os.sched_getaffinity(0) or os.sched_getaffinity(0))
    except OSError:
        pass
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[name] = "1"
    from aitu_backend.pdf_piece import room  # noqa: PLC0415

    room.lowest_priority()
    try:
        import cv2  # noqa: PLC0415

        cv2.setNumThreads(1)
    except ImportError:
        pass


def _load(spec: str) -> Callable[..., Any]:
    import importlib  # noqa: PLC0415

    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def _one(path: str, page: int, seg_dir: str, spec: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    seg = _load(spec)(path, page)
    folder = Path(seg_dir)
    stem = folder / f"p{page:04d}"
    tmp = stem.with_suffix(".pkl.tmp")
    with tmp.open("wb") as f:
        pickle.dump(seg, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, stem.with_suffix(".pkl"))
    tmp = stem.with_suffix(".json.tmp")
    tmp.write_text(seg.dumps(), encoding="utf-8")
    os.replace(tmp, stem.with_suffix(".json"))
    meta = {
        "page": page,
        "status": getattr(seg, "status", "ok"),
        "message": getattr(seg, "message", ""),
        "lineas": len(getattr(seg, "lineas", [])),
        "seconds": round(time.perf_counter() - t0, 3),
    }
    write_json(folder / f"p{page:04d}.meta.json", meta)
    return meta


def segment_pages(
    pdf: str | Path,
    pages: list[int],
    seg_dir: str | Path,
    *,
    processes: int,
    cores: list[int],
    spec: str | None = None,
    on_page: Callable[[dict[str, Any]], None] | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> bool:
    """Segment ``pages`` (from 1) of ``pdf`` into ``seg_dir``; whether all of them were done (``False``: stopped first).

    ``on_page(meta)`` is called in this process as each page finishes. A page that raises in the segmenter is written as
    ``status: error`` with the message, so the others still go on.
    """
    Path(seg_dir).mkdir(parents=True, exist_ok=True)
    spec = spec or SEGMENTER
    if not pages:
        return True
    with ProcessPoolExecutor(
        max_workers=max(1, min(processes, len(pages))),
        mp_context=mp.get_context("spawn"),
        initializer=_init,
        initargs=(list(cores),),
    ) as pool:
        todo = iter(pages)
        running: dict[Any, int] = {}

        def feed() -> None:
            while len(running) < max(2, processes * 2) and not should_stop():
                page = next(todo, None)
                if page is None:
                    return
                running[pool.submit(_one, str(pdf), page, str(seg_dir), spec)] = page

        feed()
        while running:
            finished, _ = wait(list(running), timeout=0.5, return_when=FIRST_COMPLETED)
            for fut in finished:
                page = running.pop(fut)
                try:
                    meta = fut.result()
                except (
                    Exception
                ) as exc:  # noqa: BLE001 - one page that fails is a finding, not a stop
                    meta = {
                        "page": page,
                        "status": "error",
                        "message": f"{type(exc).__name__}: {exc}"[-500:],
                        "lineas": 0,
                        "seconds": 0.0,
                    }
                    _write_failed(Path(seg_dir), meta)
                if on_page is not None:
                    on_page(meta)
            feed()
    return not should_stop() or all(
        (Path(seg_dir) / f"p{p:04d}.meta.json").is_file() for p in pages
    )


def _write_failed(folder: Path, meta: dict[str, Any]) -> None:
    """A page whose segmenter raised (a crashed process, not a ``status: error`` page): no pickle, so the reader segments nothing."""
    write_json(folder / f"p{meta['page']:04d}.meta.json", meta)
