"""The skeleton of the book, in a child process (implementation 09, Phase 5, notes section 2.1).

``python -m aitu_backend.pdf_ingest.skeleton_stage <stage.json>``. A child, so that the backend's threads never fork the signal
workers (``book_signals`` forks), its cores are the job's cores, and a stop can kill it. It runs :func:`build`:

1. :func:`aitu_backend.skeleton.decoder_stage` on the job's copy of the PDF with the segments of ``seg_dir`` (no second
   segmentation); ``rel`` is the book's library path, which gives the composer, the genre and the file-name hint that the copy's
   own path cannot. The decoder's skeleton is saved at once (``decoder_out``);
2. with ``structure: llm``, :func:`aitu_backend.skeleton.refine_skeleton` with an ``OpenCodeReader``: the starts and parts read by
   the LLM from the stage's own signals. Any failure keeps the decoder's skeleton, with the reason in ``structure["failure"]``.
   The final skeleton is saved (``final_out``).

Lines on stdout: ``decoder <seconds>``, ``llm``, ``done <splitter>``. The stage's function (``fn``, ``"module:function"``) and the
LLM reader (``llm_reader``) are named so that the tests put fakes in their place.
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import os
import sys
import time
from typing import Any, Callable

DEFAULT_FN = "aitu_backend.pdf_ingest.skeleton_stage:build"


def _load(spec: str) -> Any:
    mod, _, name = spec.partition(":")
    return getattr(importlib.import_module(mod), name)


def build(cfg: dict[str, Any], say: Callable[[str], None]) -> None:
    from aitu_backend.skeleton import decoder_stage, refine_skeleton  # noqa: PLC0415
    from aitu_backend.skeleton.structure_reader import (
        DEFAULT_MODEL,
        OpenCodeReader,
    )  # noqa: PLC0415
    from aitu_backend.skeleton.text import TesseractReader, tesseract_available  # noqa: PLC0415

    workers = int(cfg.get("workers", 4))
    reader = TesseractReader(threads=workers) if tesseract_available() else None
    t0 = time.perf_counter()
    try:
        stage = decoder_stage(
            cfg["pdf"], cfg["seg_dir"], workers, reader, rel=cfg.get("rel") or None
        )
    finally:
        if reader is not None:
            reader.close()
    skeleton = stage.skeleton
    skeleton.save(cfg["decoder_out"])
    say(f"decoder {time.perf_counter() - t0:.1f}")
    final = skeleton
    if cfg.get("structure", "llm") == "llm":
        say("llm")
        try:
            llm = (
                _load(cfg["llm_reader"])()
                if cfg.get("llm_reader")
                else OpenCodeReader(DEFAULT_MODEL, float(cfg.get("llm_timeout", 1800)))
            )
            final = refine_skeleton(stage, llm)
        except (
            Exception
        ) as exc:  # noqa: BLE001 - the decoder's skeleton is the answer, with the reason
            final = dataclasses.replace(
                skeleton, structure={"failure": f"{type(exc).__name__}: {exc}"[:500]}
            )
    final.save(cfg["final_out"])
    say(f"done {final.splitter}")


def main(argv: list[str]) -> int:
    with open(argv[1], encoding="utf-8") as f:
        cfg = json.load(f)
    cores = set(cfg.get("cores") or [])
    if cores:
        try:
            os.sched_setaffinity(0, cores & os.sched_getaffinity(0) or os.sched_getaffinity(0))
        except OSError:
            pass
    from aitu_backend.pdf_piece import room  # noqa: PLC0415

    room.lowest_priority()
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

    def say(line: str) -> None:
        print(line, flush=True)

    _load(cfg.get("fn") or DEFAULT_FN)(cfg, say)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
