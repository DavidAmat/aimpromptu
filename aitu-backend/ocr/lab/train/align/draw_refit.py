"""Draw e02b labels zoomed on the ledger heads of a crop: the refit staff lines (blue), the label boxes, the truth's place of each head as text.

    PYTHONPATH=ocr .venv/bin/python -m lab.train.align.draw_refit OUT_DIR CROP_ID [CROP_ID ...] [--labels DIR] [--zoom 2.5]
Without crop ids: five crops accepted by e02b and not by e02 with the most ledger heads.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from lab.train.heads.eval import CROPS, SAMPLES

from .align import truth_heads

E = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/e02b")
COL = {"head_filled": (0, 0, 255), "head_hollow": (0, 150, 0), "head_whole": (255, 0, 0)}


def draw(cid, labels, out, zoom, win=None):
    lab = json.loads((labels / f"{cid}.json").read_text())
    truth, _ = truth_heads((SAMPLES / "ann" / f"{cid}.ann").read_text())
    pl = {(t["line"], t["part"], t["unit"], t["head"]): t["place"] for t in truth}
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_COLOR)
    H, W = img.shape[:2]
    big = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for s in lab["staves"]:
        for k in range(5):
            p0, p1 = (int(s["x0"] * zoom), int(s["lines_left"][k] * zoom)), (int(s["x1"] * zoom), int(s["lines_right"][k] * zoom))
            cv2.line(big, p0, p1, (255, 120, 0), 1)
    led = []
    for o in lab["objects"]:
        x0, y0, x1, y1 = (int(v * zoom) for v in o["box"])
        a = o["ann"]
        p = pl.get((a["line"], a["part"], a["unit"], a["head"]))
        cv2.rectangle(big, (x0, y0), (x1, y1), (0, 140, 255) if o.get("snapped") else COL[o["cls"]], 1)
        cv2.putText(big, str(p), (x0, y0 - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        if p is not None and (p < 0 or p > 8):
            led.append((o["c"][0], o["c"][1]))
    if led and win is None:
        xs, ys = [p[0] for p in led], [p[1] for p in led]
        sp = 24.0
        x0, x1 = max(min(xs) - 4 * sp, 0), min(max(xs) + 4 * sp, W)
        y0, y1 = max(min(ys) - 5 * sp, 0), min(max(ys) + 5 * sp, H)
        if x1 - x0 > 1100:  # a long run: the 1100 px around the median
            m = float(np.median(xs))
            x0, x1 = max(m - 550, 0), min(m + 550, W)
        big = big[int(y0 * zoom):int(y1 * zoom), int(x0 * zoom):int(x1 * zoom)]
    cv2.imwrite(str(out / f"{cid}.png"), big)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("crops", nargs="*")
    ap.add_argument("--labels", default=str(E / "labels"))
    ap.add_argument("--zoom", type=float, default=2.5)
    ap.add_argument("--n", type=int, default=5)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    labels = Path(a.labels)
    ids = a.crops
    if not ids:
        per = json.loads((E / "per-crop.json").read_text())
        cand = []
        for cid, v in per.items():
            if v["status"] == "ok" and not v["old"]:
                truth, _ = truth_heads((SAMPLES / "ann" / f"{cid}.ann").read_text())
                cand.append((sum(t["place"] < 0 or t["place"] > 8 for t in truth), cid))
        cand.sort(reverse=True)
        ids = [c for _, c in cand[: a.n]]
        print(cand[: a.n])
    for cid in ids:
        draw(cid, labels, out, a.zoom)


if __name__ == "__main__":
    main()
