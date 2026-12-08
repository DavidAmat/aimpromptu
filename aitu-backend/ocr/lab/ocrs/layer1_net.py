"""Layer 1 (3.1.4.5): run the dense net D2 (or D3) on a crop and keep its raw maps (a cache of them makes the dev rounds fast).

``run_net(net, img24)`` -> the maps of ``lab.train.dense.dets.infer`` as float16 arrays plus ``shape`` (the crop at 12 px per staff space, fp32 on the CPU).
``load_maps(path)`` / ``save_maps(path, maps)`` keep them in a compressed ``.npz``.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

D2 = Path("/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt")
D3L = Path("/mnt/ssd2/aimpromptu/ocr/models/r3/D3L/last.pt")
KEYS = ("heads", "hoff", "stem", "beam", "clutter", "tip", "tip_off", "left", "right", "flag", "sign", "dot", "tuplet", "finger", "obj_off", "obj_size")


def load_net(path=D2, dev="cpu"):
    from lab.train.dense.dets import load_net as _load

    return _load(str(path), dev)


def to12(img24: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.resize(img24, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)


def run_net(net, img24: np.ndarray) -> dict:
    from lab.train.dense.dets import infer

    m = infer(net, to12(img24), "cpu")
    out = {k: np.asarray(m[k], np.float32) for k in KEYS}
    out["shape"] = np.array(m["shape"])
    return out


def save_maps(path, maps: dict) -> None:
    np.savez_compressed(path, **{k: (v.astype(np.float16) if k != "shape" else v) for k, v in maps.items()})


def load_maps(path) -> dict:
    z = np.load(path)
    return {k: (z[k].astype(np.float32) if k != "shape" else z[k]) for k in z.files}
