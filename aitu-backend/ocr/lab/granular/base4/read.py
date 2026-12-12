"""The reader (no LLM checker) on the real scenes of a set of the base -> ``<crop>.ann`` + ``<crop>.boxes.json`` per crop.

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.base4.read --set gval|gtrain|pdev [--scenes ROOT] [--out DIR] [--crops a,b]

``--scenes`` = a scene root (``index-<split>.json``, ``lineas-<split>/``; default ``base4/<set>/scenes``); ``--out`` default ``base4/<set>/reader/``. It is ``full/read.py`` (the reader of 3B.3.5 on the línea
scene cut to the crop, the boxes shifted to the crop's pixels) with the three sets of the base: the truth is never opened here. A crop the scene root has no scene for is not read (listed in ``summary.json``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..full import read as full_read
from . import SCENE_SPLIT, SETS, crops_of, reader_dir, scenes_dir


def read_set(set_name: str, scenes: Path | None = None, out: Path | None = None, crops: list[str] | None = None, workers: int = 1) -> dict:
    """read ``crops`` (default: the set) from the scene root ``scenes``; write the readings to ``out``; return the summary (``full.read.run``'s)"""
    if set_name not in SETS:
        raise ValueError(f"unknown set {set_name!r}: one of {SETS}")
    return full_read.run(set_name, list(crops) if crops is not None else crops_of(set_name), Path(out) if out else reader_dir(set_name), Path(scenes) if scenes else scenes_dir(set_name), workers, SCENE_SPLIT[set_name])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    ap.add_argument("--scenes", default=None, help="a scene root (default: base4/<set>/scenes)")
    ap.add_argument("--out", default=None, help="default: base4/<set>/reader/")
    ap.add_argument("--crops", default=None, help="comma separated crop ids")
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args(argv)
    s = read_set(a.set_name, a.scenes, a.out, a.crops.split(",") if a.crops else None, a.workers)
    print(json.dumps({k: v for k, v in s.items() if k != "missing_crops"}), *(["missing:", ",".join(s["missing_crops"][:10])] if s["missing_crops"] else []))
    return 0


if __name__ == "__main__":
    sys.exit(main())
