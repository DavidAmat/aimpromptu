"""Zoomed drawings of the rows of a trace (``trace.py``): the línea image around the head, the scene's staff lines (blue), the head's box (red),
the other heads (green), at 4x. One PNG per row in ``<trace dir>/view/``.

    PYTHONPATH=ocr:src .venv/bin/python -m lab.granular.fix.place.view --trace <name> --scene-root <root> --split <split> [--rows 0,1,2]
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

from .trace import OUT

ZOOM = 4
PAD = 70


def draw(scene: dict, img: np.ndarray, head_id: str, label: str = "") -> np.ndarray:
    h = {x["id"]: x for x in scene["heads"]}[head_id]
    x0, y0, x1, y1 = h["box"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    a, b = int(max(0, cx - PAD * 1.6)), int(min(img.shape[1], cx + PAD * 1.6))
    c, d = int(max(0, cy - PAD * 2)), int(min(img.shape[0], cy + PAD * 2))
    sub = cv2.cvtColor(img[c:d, a:b], cv2.COLOR_GRAY2BGR)
    sub = cv2.resize(sub, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_NEAREST)
    for st in scene["staffs"]:
        r = np.array(st["lines"], float)
        for k in range(5):
            pts = []
            for x in range(a, b, 2):
                y = np.interp(x, r[:, 0], r[:, k + 1])
                pts.append(((x - a) * ZOOM, int((y - c) * ZOOM)))
            cv2.polylines(sub, [np.array(pts, np.int32)], False, (255, 120, 0), 1)
    for o in scene["heads"]:
        bx = o["box"]
        col = (0, 0, 255) if o["id"] == head_id else (0, 170, 0)
        cv2.rectangle(sub, (int((bx[0] - a) * ZOOM), int((bx[1] - c) * ZOOM)), (int((bx[2] - a) * ZOOM), int((bx[3] - c) * ZOOM)), col, 1)
        if a <= bx[0] <= b and c <= bx[1] <= d:
            cv2.putText(sub, f"{o['place']}", (int((bx[2] - a) * ZOOM) + 2, int((bx[1] - c) * ZOOM) + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1)
    cv2.putText(sub, label, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 200), 1)
    return sub


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", required=True)
    ap.add_argument("--scene-root", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--rows")
    a = ap.parse_args(argv)
    tdir = OUT / a.trace
    rows = list(csv.DictReader(open(tdir / "rows.csv")))
    pick = [int(i) for i in a.rows.split(",")] if a.rows else range(len(rows))
    (tdir / "view").mkdir(exist_ok=True)
    root = Path(a.scene_root)
    for i in pick:
        r = rows[i]
        if not r.get("linea") or not r.get("head"):
            continue
        scene = json.loads((root / f"lineas-{a.split}" / f"{r['linea']}.json").read_text())
        img = cv2.imread(str(root / f"lineas-{a.split}" / f"{r['linea']}.png"), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        lab = f"{i} {r['crop'][-30:]} {r['staff']} truth {r['truth']} read {r['read']} s{r['s_place']} t{r['t_place']} geo {r['geo']}"
        out = tdir / "view" / f"{i:03d}_{r['crop']}_{r['head']}.png"
        cv2.imwrite(str(out), draw(scene, img, r["head"], lab))
        print(out)


if __name__ == "__main__":
    main()
