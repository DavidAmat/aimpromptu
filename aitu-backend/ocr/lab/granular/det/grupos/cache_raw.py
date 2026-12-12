"""Run the network(s) once on the CPU and keep the raw maps of every image as ``<dir>/<name>.npz`` (float32), so that the decode can be changed and run again without the network.

    PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.cache_raw --run g234 --tiles val --dir /some/dir --threads 4
    ... --crops FILE [--read-test-once]            # one crop id per line; granular test crops only with --read-test-once

``load(dir, name)`` -> the dict that ``Detector.raw`` returns. ``--run`` and the weights are those of ``predict.py``.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from .predict import CROPS, GRAN, Detector, tiles_of, weights_of


def save(d: Path, name: str, m: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    np.savez(d / f"{name.replace('#', '@')}.npz", **{k: np.asarray(v) for k, v in m.items()})


def load(d, name: str) -> dict:
    z = np.load(Path(d) / f"{name.replace('#', '@')}.npz")
    out = {k: z[k] for k in z.files}
    out["shape"] = tuple(int(v) for v in out["shape"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="g234")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tiles", metavar="SPLIT")
    g.add_argument("--crops", metavar="FILE")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    torch.set_num_threads(a.threads)
    cv2.setNumThreads(1)
    if a.tiles == "test" and not a.read_test_once:
        raise SystemExit("granular test is read once, by the orchestrator (--read-test-once)")
    if a.crops and not a.read_test_once:
        from . import data as D

        sp = D.crop_splits()
        bad = [c.strip() for c in open(a.crops) if c.strip() and sp.get(c.strip(), "none") == "test"]
        if bad:
            raise SystemExit(f"{len(bad)} crops are of the granular test split: {bad[:3]}")
    det = Detector(weights_of(a.run), "cpu")
    if a.tiles:
        items = [(s["id"], GRAN / "tiles" / s["tile"]) for s in tiles_of(a.tiles)]
    else:
        items = [(c.strip(), CROPS / f"{c.strip()}.png") for c in open(a.crops) if c.strip()]
    out = Path(a.dir)
    t0 = time.time()
    for k, (name, path) in enumerate(items):
        f = out / f"{name.replace('#', '@')}.npz"
        if f.is_file():
            continue
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        save(out, name, det.raw(img))
        if k % 10 == 0:
            print(k, len(items), f"{time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, "ocr")
    main()
