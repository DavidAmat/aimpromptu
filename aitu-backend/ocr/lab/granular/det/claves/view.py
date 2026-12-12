"""Drawing helpers: a crop / tile / línea with the predictions (red = clave, green = armadura and its signs, blue = dropped by the rules) and the known truth (yellow, thin).

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.claves.view --pred DIR --id <crop> [--zoom 1.0] [--box x0,y0,x1,y1] --out x.png"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T


def draw(img, pred=None, truth=None, thr=0.4, label=True, th=2):
    c = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    for k in (truth or {}).get("clefs", []): cv2.rectangle(c, (int(k["box"][0]), int(k["box"][1])), (int(k["box"][2]), int(k["box"][3])), (0, 220, 255), 1)
    for k in (truth or {}).get("keys", []):
        for s in k["signs"]: cv2.rectangle(c, (int(s["box"][0]), int(s["box"][1])), (int(s["box"][2]), int(s["box"][3])), (0, 220, 255), 1)
    for k in (truth or {}).get("neutral", []): cv2.rectangle(c, (int(k["box"][0]), int(k["box"][1])), (int(k["box"][2]), int(k["box"][3])), (200, 200, 200), 1)
    for a in (truth or {}).get("alt", []): cv2.rectangle(c, (int(a["box"][0]), int(a["box"][1])), (int(a["box"][2]), int(a["box"][3])), (255, 200, 120), 1)
    if pred:
        for k in pred.get("claves", []):
            if k["score"] < thr: continue
            cv2.rectangle(c, (int(k["box"][0]), int(k["box"][1])), (int(k["box"][2]), int(k["box"][3])), (0, 0, 255), th)
            if label: cv2.putText(c, ("sol" if k["kind"].endswith("sol") else "fa") + f" {k['score']:.2f}", (int(k["box"][0]), max(10, int(k["box"][1]) - 3)), 0, 0.5, (0, 0, 255), 1)
        for a in pred.get("armaduras", []):
            if a["score"] < thr: continue
            for s in a["signs"]: cv2.rectangle(c, (int(s["box"][0]), int(s["box"][1])), (int(s["box"][2]), int(s["box"][3])), (0, 160, 0), th)
            if label: cv2.putText(c, f"{a['kind'][:4]} {a['count']} {a['score']:.2f}", (int(a["box"][0]), max(10, int(a["box"][1]) - 3)), 0, 0.5, (0, 130, 0), 1)
        for k in pred.get("dropped", []):
            if k["score"] >= thr:
                cv2.rectangle(c, (int(k["box"][0]), int(k["box"][1])), (int(k["box"][2]), int(k["box"][3])), (255, 0, 0), 1)
                if label: cv2.putText(c, k["rule"][:16], (int(k["box"][0]), int(k["box"][3]) + 12), 0, 0.4, (255, 0, 0), 1)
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
