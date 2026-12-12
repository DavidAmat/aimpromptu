"""Drawing helpers: an image with the predicted octavas (red = line box, blue = number box, magenta = hook, yellow thin = what the rules took out) and the known truth (green thin).

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.octavas.view --pred DIR --id <crop> [--zoom 1.0] [--box x0,y0,x1,y1] --out x.png"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T


def draw(img, pred=None, truth=None, thr=0.4, label=True, th=2, dropped=True):
    c = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR); r = lambda b: (int(b[0]), int(b[1]), int(b[2]), int(b[3]))
    for t in (truth or {}).get("octavas", []):
        x0, y0, x1, y1 = r(t["linea"]); cv2.rectangle(c, (x0 - 2, y0 - 2), (x1 + 2, y1 + 2), (0, 170, 0), 1)
        if t["numero"]: x0, y0, x1, y1 = r(t["numero"]); cv2.rectangle(c, (x0 - 2, y0 - 2), (x1 + 2, y1 + 2), (0, 170, 0), 1)
    if pred:
        for o in pred.get("octavas", []):
            if o["score"] < thr: continue
            x0, y0, x1, y1 = r(o["linea"]); cv2.rectangle(c, (x0, y0), (x1, y1), (0, 0, 255), th)
            if o.get("numero"): x0n, y0n, x1n, y1n = r(o["numero"]); cv2.rectangle(c, (x0n, y0n), (x1n, y1n), (255, 80, 0), th)
            if o.get("hook"): cv2.circle(c, (x1, (y0 + y1) // 2), 6, (255, 0, 255), th)
            if label: cv2.putText(c, f"{o['kind']} {o['score']:.2f}" + ("" if o.get("has_start") else " >") + ("" if o.get("has_end") else " >>"), (x0, max(10, y0 - 4)), 0, 0.5, (0, 0, 255), 1)
        if dropped:
            for d in pred.get("dropped", []):
                x0, y0, x1, y1 = r(d["box"]); cv2.rectangle(c, (x0, y0), (x1, y1), (0, 200, 255), 1)
                if label: cv2.putText(c, d["why"][:18], (x0, min(c.shape[0] - 3, y1 + 12)), 0, 0.4, (0, 140, 255), 1)
    return c


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--pred", required=True); ap.add_argument("--id", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--zoom", type=float, default=1.0); ap.add_argument("--box", default=""); ap.add_argument("--thr", type=float, default=0.4); a = ap.parse_args()
    cid = a.id.split("#")[0]; p = Path(a.pred) / f"{a.id}.json"; pred = json.load(open(p)) if p.is_file() else None
    kn = K.known(cid); img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0)
    c = draw(img, pred, kn, a.thr)
    if a.box: x0, y0, x1, y1 = [int(v) for v in a.box.split(",")]; c = c[y0:y1, x0:x1]
    if a.zoom != 1: c = cv2.resize(c, None, fx=a.zoom, fy=a.zoom, interpolation=cv2.INTER_LINEAR)
    cv2.imwrite(a.out, c)
