"""Draws predictions on an image or tile (for the rounds: look at the errors, at most 10 zoomed images per round).

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.silencios.view --pred DIR --id <sample or crop> [--id ...] --out file.png [--thr 0.3] [--zoom 2]
Truth in blue (final boxes), prediction in red (kind and score); every image side by side. A crop is cut around the boxes given by --focus x0,y0,x1,y1 (optional)."""
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

ap = argparse.ArgumentParser(); ap.add_argument("--pred", required=True); ap.add_argument("--id", action="append", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--thr", type=float, default=0.3); ap.add_argument("--zoom", type=float, default=2.0); ap.add_argument("--pad", type=int, default=90)
ap.add_argument("--focus", action="append", default=[]); ap.add_argument("--cols", type=int, default=0); a = ap.parse_args()
cells = []
for n, i in enumerate(a.id):
    if "#" in i:
        im = cv2.imread(str(T.TILES / (i + ".png")), 0); s = next(s for l in K.samples_by_crop().values() for s in l if s["id"] == i); tb = s["tile_box"]
        truth = [([b["x0"], b["y0"], b["x1"], b["y1"]], s["subgrupo"] if b["main"] else "?") for b in s["boxes"] if b["label"] == "silencio"]; off = (0, 0)
    else:
        im = cv2.imread(str(T.CROPS / T._crop_rows()[i]["image"]), 0); truth = [(t["box"], t["kind"] or "?") for t in K.known(i)["sil"]]
        off = (0, 0)
        if n < len(a.focus):
            f = [int(float(v)) for v in a.focus[n].split(",")]; x0, y0 = max(0, f[0] - a.pad), max(0, f[1] - a.pad); x1, y1 = min(im.shape[1], f[2] + a.pad), min(im.shape[0], f[3] + a.pad)
            im = im[y0:y1, x0:x1]; off = (x0, y0); truth = [([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0], k) for b, k in truth]
    P = [p for p in json.load(open(Path(a.pred) / (i + ".json")))["silencios"] if p["score"] >= a.thr]
    c = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR); c = cv2.resize(c, None, fx=a.zoom, fy=a.zoom, interpolation=cv2.INTER_CUBIC)
    for b, k in truth: cv2.rectangle(c, (int(b[0] * a.zoom), int(b[1] * a.zoom)), (int(b[2] * a.zoom), int(b[3] * a.zoom)), (230, 80, 0), 1)
    for p in P:
        b = [(p["box"][0] - off[0]) * a.zoom, (p["box"][1] - off[1]) * a.zoom, (p["box"][2] - off[0]) * a.zoom, (p["box"][3] - off[1]) * a.zoom]
        cv2.rectangle(c, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 0, 230), 1); cv2.putText(c, f"{p['kind'][:4]} {p['score']:.2f}", (int(b[0]), max(10, int(b[1]) - 3)), 0, 0.4, (0, 0, 200), 1)
    cv2.putText(c, i[-28:], (2, 12), 0, 0.4, (0, 120, 0), 1); cells.append(cv2.copyMakeBorder(c, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
Hh = max(c.shape[0] for c in cells); Ww = max(c.shape[1] for c in cells)
cells = [cv2.copyMakeBorder(c, 0, Hh - c.shape[0], 0, Ww - c.shape[1] if a.cols else 0, cv2.BORDER_CONSTANT, value=(255, 255, 255)) for c in cells]
if a.cols:
    while len(cells) % a.cols: cells.append(np.full_like(cells[0], 255))
    cv2.imwrite(a.out, np.vstack([np.hstack(cells[i:i + a.cols]) for i in range(0, len(cells), a.cols)]))
else:
    cv2.imwrite(a.out, np.hstack(cells))
