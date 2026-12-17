# Copied from aitu-backend/ocr/lab/granular/det/adornos/sizes.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The size of a head against the normal heads of the same image, and what a small unit is (``det/README.md`` section 11: a small head is 0.75 of the normal ones or less, 0.85 or more is normal)."""
from __future__ import annotations
import numpy as np

SP = 24.0
MIN_HEADS = 8


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def reference(heads: list, ic=None) -> dict:
    """the size of a normal head: {"all": p75 of the widths, "h": p75 of the heights} of the heads the Grupos detector is sure of (``score`` >= 0.5), every size as on a staff of 24 px per space (``w24``, ``h24``)"""
    ws = [h["w24"] for h in heads if h["score"] >= 0.5]; hs = [h["h24"] for h in heads if h["score"] >= 0.5]
    p = lambda v, d: float(np.percentile(v, 75)) if len(v) >= MIN_HEADS else max(d, float(np.percentile(v, 75)) if v else d)   # too few heads to know the normal size of the line: 28.5 x 25 px, the lower half of the usual sizes
    return {"all": p(ws, 28.5), "h": p(hs, 25.0)}


def head_width(box, G0) -> float:
    """the width of the head ``box``: the one of the Grupos detector's head at the same place on the plain image when there is one (the network's own box on the original), else the box's"""
    x, y = ctr(box); best = None
    for c in G0.get("cabezas", []):
        if c["score"] < 0.3: continue
        cx, cy = ctr(c["box"])
        if abs(cx - x) <= 6 and abs(cy - y) <= 6 and (best is None or abs(cx - x) + abs(cy - y) < best[0]): best = (abs(cx - x) + abs(cy - y), c["box"][2] - c["box"][0])
    return best[1] if best else box[2] - box[0]


def rate(u: dict, ref: dict, G0: dict, ic, heads=None) -> None:
    """``u["ratio"]``: the median size ratio of the unit's heads (``heads`` = the merged heads of both reads, each with its ``ratio`` and ``small`` flag); ``u["small_flags"]`` = the flag of each head"""
    rs, fl = [], []
    for m in u["members"]:
        for h in m["heads"]:
            x, y = ctr(h["box"]); best = None
            for c in heads or []:
                cx, cy = ctr(c["box"])
                if abs(cx - x) <= 6 and abs(cy - y) <= 6 and (best is None or abs(cx - x) + abs(cy - y) < best[0]): best = (abs(cx - x) + abs(cy - y), c["ratio"], c["small"])
            rs.append(best[1] if best else 1.0); fl.append(bool(best[2]) if best else False)
    u["ratio"] = float(np.median(rs)) if rs else 1.0; u["small_flags"] = fl


def in_time(u: dict, ref: dict, cfg: dict) -> bool:
    return len(u["members"]) > cfg["max_run"]
