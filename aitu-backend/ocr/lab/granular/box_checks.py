"""Counts of the four box faults fixed in ``tiles.py`` on 2026-12-09 (counts over a ``pool.jsonl`` of a trial run, or over ``samples.jsonl``).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.box_checks <pool.jsonl or samples.jsonl> [--ids]

1. ``gancho``: ink of the flag, joined to the palo, that lies outside the box by 6 px or more (the box held only the top of the flag);
2. ``cabeza`` of a blanca / redonda under 0.75 sp high (the box was cut at a staff line);
3. ``alteracion``: the box holds more than 15 % of its area of a head's ink (a head beside the sign), or a grace sign wider than 1.25 sp / taller than 3 sp;
4. ``octava-linea``: dashes on the line's level, each within 2 sp of the one before, beyond the box's end by 4 px or more.

The checks read the crop's ink; they are noisy by nature (a slur or a digit that touches a flag counts as ink outside) and are meant to be
compared before / after a change, then looked at, never to be taken as the truth.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import cv2
import numpy as np

from lab.granular import tiles as T

SP = 24


def _inter(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _abs(s, b):
    t = s["tile_box"]
    return [b["x0"] + t[0], b["y0"] + t[1], b["x1"] + t[0], b["y1"] + t[1]]


def flag_outside(cr, s) -> bool:
    g = [b for b in s["boxes"] if b["label"] == "gancho" and b["main"]]
    pal = [b for b in s["boxes"] if b["label"] == "palo" and b["main"]]
    if not g or not pal:
        return False
    gb = _abs(s, g[0])
    pb = _abs(s, min(pal, key=lambda b: abs(_abs(s, b)[2] - gb[0] - 1.5)))
    nl = cr.nls_loose.copy()
    H, W = nl.shape
    for h in cr.heads:
        nl[max(0, int(h["y"] - h["h"] / 2) - 3):int(h["y"] + h["h"] / 2) + 3, max(0, int(h["x"] - h["w"] / 2) - 3):int(h["x"] + h["w"] / 2) + 3] = False
    for b in s["boxes"]:
        if b["label"] == "cabeza":
            a = _abs(s, b)
            nl[max(0, a[1] - 3):a[3] + 3, max(0, a[0] - 3):a[2] + 3] = False
    wx0, wx1 = int(gb[0] - 2), int(min(W, gb[2] + SP))
    wy0, wy1 = int(max(0, gb[1] - 1.2 * SP)), int(min(H, gb[3] + 1.2 * SP))
    sub = nl[wy0:wy1, wx0:wx1].copy()
    sub[:, :max(0, int(pb[2]) + 3 - wx0)] = False
    s8 = sub.astype(np.uint8)
    hz = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (17, 1))) > 0
    vt = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, cr.lw + 3))) > 0
    sub &= ~(hz & ~vt)
    n, lab = cv2.connectedComponents(sub.astype(np.uint8), connectivity=8)
    inbox = np.zeros(sub.shape, bool)
    inbox[max(0, gb[1] - wy0 - 2):gb[3] - wy0 + 2, max(0, gb[0] - wx0 - 2):gb[2] - wx0 + 2] = True
    for k in range(1, n):
        m = lab == k
        if not (m & inbox).any():
            continue
        ys, xs = np.nonzero(m)
        if xs.min() + wx0 > pb[2] + 8:
            continue
        mo = m & ~inbox
        if mo.sum() >= 25:
            yy, xx = np.nonzero(mo)
            d = np.maximum.reduce([gb[0] - wx0 - xx, xx - (gb[2] - wx0), gb[1] - wy0 - yy, yy - (gb[3] - wy0)])
            if d.max() >= 6:
                return True
    return False


def hollow_short(s) -> bool:
    if s["categoria"] != "figuras-sueltas" or s["fields"].get("figure") not in (1, 2):
        return False
    return any(b["label"] == "cabeza" and b["main"] and (b["y1"] - b["y0"]) < 0.75 * SP for b in s["boxes"])


def sign_wrong(cr, s) -> bool:
    heads = [[h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2] for h in cr.heads]
    heads += [_abs(s, b) for b in s["boxes"] if b["label"] == "cabeza"]
    for b in s["boxes"]:
        if b["label"] != "alteracion" or not b["main"]:
            continue
        a = _abs(s, b)
        ar = (a[2] - a[0]) * (a[3] - a[1])
        for h in heads:
            hw, hh = h[2] - h[0], h[3] - h[1]
            core = [h[0] + .15 * hw, h[1] + .15 * hh, h[2] - .15 * hw, h[3] - .15 * hh]
            if _inter(a, core) > 0.15 * ar:
                return True
        if s["categoria"] == "notas-de-adorno" and ((a[2] - a[0]) > 1.25 * SP or (a[3] - a[1]) > 3.0 * SP):
            return True
    return False


def octava_short(cr, s) -> bool:
    b = [b for b in s["boxes"] if b["label"] == "octava-linea" and b["main"]]
    if not b:
        return False
    a = _abs(s, b[0])
    ly, x1 = (a[1] + a[3]) / 2, a[2]
    H, W = cr.ink.shape
    cs, _, _ = T.comps(cr.ink, [int(x1) - 2, int(ly - 14), W, int(ly + 14)], min_area=3)
    ds = sorted([c for c in cs if c["y1"] - c["y0"] <= 0.4 * SP and c["x1"] - c["x0"] <= 1.8 * SP and abs((c["y0"] + c["y1"]) / 2 - ly) <= 4 and c["x0"] >= x1 + 1], key=lambda c: c["x0"])
    last, yl = x1, ly
    for d in ds:
        if d["x0"] - last <= 2.0 * SP and abs((d["y0"] + d["y1"]) / 2 - yl) <= 3.5:
            last = max(last, d["x1"])
            yl = (d["y0"] + d["y1"]) / 2
    return last - x1 >= 4


def run(path: str) -> dict:
    samples = [json.loads(l) for l in open(path)]
    out = defaultdict(list)
    cache: dict = {}
    for s in samples:
        labs = {b["label"] for b in s["boxes"] if b["main"]}
        if not (labs & {"gancho", "alteracion", "octava-linea"}) and not hollow_short(s):
            continue
        if hollow_short(s):
            out["cabeza-hollow-short"].append(s["id"])
        if not (labs & {"gancho", "alteracion", "octava-linea"}):
            continue
        if s["crop"] not in cache:
            cache.clear()
            cache[s["crop"]] = T.Crop(s["crop"])
        cr = cache[s["crop"]]
        if "gancho" in labs and flag_outside(cr, s):
            out["gancho-ink-outside"].append(s["id"])
        if "alteracion" in labs and sign_wrong(cr, s):
            out["alteracion-head-or-big"].append(s["id"])
        if "octava-linea" in labs and octava_short(cr, s):
            out["octava-linea-short"].append(s["id"])
    return out


if __name__ == "__main__":
    res = run(sys.argv[1])
    for k in ("gancho-ink-outside", "cabeza-hollow-short", "alteracion-head-or-big", "octava-linea-short"):
        print(f"{k}: {len(res.get(k, []))}")
        if "--ids" in sys.argv:
            for i in res.get(k, []):
                print("   ", i)
