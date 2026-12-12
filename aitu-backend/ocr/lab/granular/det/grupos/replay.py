"""Decode again from the raw maps kept by ``cache_raw.py`` (no network): the predictions of a folder of raw maps, in 4 processes.

    PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.replay --cache DIR --out DIR [--no-repair] [--no-staffs] [--only NAME ...] [--jobs 4]

Writes ``<out>/pred/<name>.json`` (the contract of ``lab/granular/det/README.md`` section 2; a tile id keeps its ``#``). ``--no-repair``: the decode as it was before the fix of
the polys (polys from the beam mask whenever ``find_grupo`` refuses); ``--no-staffs``: the image alone, without the pentagramas of the OCR.
"""

from __future__ import annotations

import argparse
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2


def _one(args):
    name, cache, out, repair, use_staffs = args
    import numpy as np  # noqa: F401
    import torch

    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    from .cache_raw import load
    from .predict import decode
    from .staffs import item_inputs

    img, st = item_inputs(name, use_staffs)
    m = load(cache, name)
    pred = decode(m, img, staffs=st, repair=repair)
    pred["image"] = name.replace("@", "#")
    (Path(out) / "pred" / f"{name.replace('@', '#')}.json").write_text(json.dumps(pred))
    return name


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-repair", action="store_true")
    ap.add_argument("--no-staffs", action="store_true")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    names = sorted(p.stem for p in Path(a.cache).glob("*.npz"))
    if a.only:
        names = [n for n in names if n.replace("@", "#") in a.only or n in a.only]
    (Path(a.out) / "pred").mkdir(parents=True, exist_ok=True)
    jobs = [(n, a.cache, a.out, not a.no_repair, not a.no_staffs) for n in names]
    with Pool(a.jobs) as p:
        for k, _ in enumerate(p.imap_unordered(_one, jobs)):
            pass
    print(len(names), "->", Path(a.out) / "pred")


if __name__ == "__main__":
    sys.path.insert(0, "ocr")
    main()
