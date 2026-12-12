"""Drawing helpers: a crop / tile / línea with the predictions (red = alteración, with kind, place and score; blue = what the rules took out; magenta = armaduras of the Claves detector) and the known truth
(yellow thin = a sign with a final box, orange thin = a sign with no final box).

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.alteraciones.view --pred DIR --id <crop> [--zoom 2] [--box x0,y0,x1,y1] --out x.png"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

SHORT = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}


def draw(img, pred=None, truth=None, thr=0.4, label=True, th=2, show_dropped=True):
    c = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR); R_ = lambda b: ((int(b[0]), int(b[1])), (int(b[2]), int(b[3])))
    for a in (truth or {}).get("alt", []):
        cv2.rectangle(c, *R_(a["box"]), (0, 220, 255), 1)
        if label: cv2.putText(c, f"{SHORT[a['kind']]}{a['place']}", (int(a["box"][0]), int(a["box"][3]) + 11), 0, 0.4, (0, 160, 200), 1)
    for a in (truth or {}).get("unsure", []): cv2.rectangle(c, *R_(a["box"]), (0, 140, 255), 1)
    if pred:
        for a in pred.get("arm", []): cv2.rectangle(c, *R_(a["box"]), (200, 0, 200), 1)
        for a in pred.get("alteraciones", []):
            if a["score"] < thr: continue
            cv2.rectangle(c, *R_(a["box"]), (0, 0, 255), th)
            if label: cv2.putText(c, f"{SHORT[a['kind']]}{a['place']} {a['score']:.2f}", (int(a["box"][0]), max(10, int(a["box"][1]) - 3)), 0, 0.45, (0, 0, 255), 1)
        if show_dropped:
            for d in pred.get("dropped", []):
                if d["score"] >= thr:
                    cv2.rectangle(c, *R_(d["box"]), (255, 0, 0), 1)
                    if label: cv2.putText(c, d["rule"][:14], (int(d["box"][0]), int(d["box"][3]) + 12), 0, 0.4, (255, 0, 0), 1)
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
