"""Draws the errors of a crop measure zoomed: the truth units (green: head centres, their place, the palo of the record) and the predictions (red boxes, blue palo), the error written on top.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.view --pred DIR --measure DIR/errors.jsonl --out SHEET.png [--kinds heads-missing,figure] [--n 12] [--zoom 1.5] [--what truth|pred]
(``--crop NAME`` draws a whole crop.)"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
from . import known as K, measure as M

SP = 24.0


def draw_crop(cid, pred, box=None, zoom=1.5, pad=2.5, note=""):
    sc = K.scene(cid); img = cv2.imread(str(K.T.CROPS / K.T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE); H, W = img.shape
    rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    for u in sc["units"]:
        col = (0, 160, 0) if u["kind"] == "figura" else (0, 150, 220) if u["kind"] == "grupo" else (200, 0, 200)
        for h in u["heads"]:
            if h["x"] is None: continue
            y = h["y"]
            if y is None:
                s = next(s for s in sc["staffs"] if s["name"] == h["staff"]); ys = [M.line_y(l, h["x"]) for l in s["lines"]]; y = ys[4] - h["place"] * (ys[4] - ys[0]) / 8
            cv2.circle(rgb, (int(h["x"]), int(y)), 5, col, 2)
            if u["kind"] == "figura": cv2.putText(rgb, f"{u['figure']}", (int(h["x"]) - 18, int(y) - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
        if u["kind"] == "figura" and u["rec"]:
            for q in u["rec"]["parts"]:
                if q["label"] == "palo": b = [int(v) for v in q["box"]]; cv2.rectangle(rgb, (b[0] - 3, b[1]), (b[2] + 3, b[3]), (0, 200, 0), 1)
    for f in pred.get("figuras", []):
        b = [int(v) for v in f["box"]]; cv2.rectangle(rgb, (b[0] - 2, b[1] - 2), (b[2] + 2, b[3] + 2), (0, 0, 230), 1)
        for h in f["heads"]: hb = [int(v) for v in h["box"]]; cv2.rectangle(rgb, (hb[0], hb[1]), (hb[2], hb[3]), (230, 0, 0) if h.get("hollow") else (0, 0, 230), 1); cv2.putText(rgb, str(h["place"]), (hb[2] + 2, hb[3]), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 230), 1)
        if f.get("palo"): pb = [int(v) for v in f["palo"]]; cv2.rectangle(rgb, (pb[0], pb[1]), (pb[2], pb[3]), (230, 120, 0), 1)
        cv2.putText(rgb, f"{f['figure']}", (b[0], b[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 230), 1)
    for s in pred.get("small", []):
        b = [int(v) for v in s["box"]]; cv2.rectangle(rgb, (b[0], b[1]), (b[2], b[3]), (150, 150, 150), 1)
    for d in pred.get("dropped", []):
        b = [int(v) for v in d["box"]]; cv2.rectangle(rgb, (b[0], b[1]), (b[2], b[3]), (0, 200, 255), 1); cv2.putText(rgb, d["rule"][:12], (b[0], b[3] + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 140, 255), 1)
    if box is not None:
        cx, cy = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3]); w = max(box[2] - box[0], 3 * SP) / 2 + pad * SP; h = max(box[3] - box[1], 3 * SP) / 2 + pad * SP
        x0, y0, x1, y1 = int(max(0, cx - w)), int(max(0, cy - h)), int(min(W, cx + w)), int(min(H, cy + h)); rgb = rgb[y0:y1, x0:x1]
    rgb = cv2.resize(rgb, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LINEAR)
    cv2.rectangle(rgb, (0, 0), (rgb.shape[1], 16), (255, 255, 255), -1); cv2.putText(rgb, note[:90], (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1)
    return rgb


def sheet(tiles, cols=3, w=620, h=420):
    rows = []
    for i in range(0, len(tiles), cols):
        r = []
        for t in tiles[i:i + cols]:
            c = np.full((h, w, 3), 255, np.uint8); hh, ww = min(h, t.shape[0]), min(w, t.shape[1]); c[:hh, :ww] = t[:hh, :ww]; cv2.rectangle(c, (0, 0), (w - 1, h - 1), (0, 0, 0), 1); r.append(c)
        while len(r) < cols: r.append(np.full((h, w, 3), 255, np.uint8))
        rows.append(np.hstack(r))
    return np.vstack(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, required=True); ap.add_argument("--measure", type=Path); ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--kinds", default=""); ap.add_argument("--n", type=int, default=12); ap.add_argument("--skip", type=int, default=0); ap.add_argument("--zoom", type=float, default=1.5); ap.add_argument("--what", default="truth"); ap.add_argument("--crop", default="")
    ap.add_argument("--cols", type=int, default=3)
    a = ap.parse_args(argv)
    if a.crop:
        cv2.imwrite(str(a.out), draw_crop(a.crop, json.loads((a.pred / f"{a.crop}.json").read_text()), None, 1.0)); return 0
    kinds = set(x for x in a.kinds.split(",") if x); rows = [json.loads(l) for l in open(a.measure)]; rows = [r for r in rows if r["what"] == a.what and (not kinds or r["kind"] in kinds)][a.skip:a.skip + a.n]
    tiles = []
    for r in rows:
        pred = json.loads((a.pred / f"{r['crop']}.json").read_text()); box = r.get("box")
        note = f"{r['crop'].split('__')[0][:8]}..{r['crop'].split('__')[2]}{r['crop'].split('__')[-1]} {r['kind']} {r.get('detail', '')} fig {r.get('figure')} {r.get('heads', '')}"
        tiles.append(draw_crop(r["crop"], pred, box, a.zoom, 2.0, note))
    cv2.imwrite(str(a.out), sheet(tiles, a.cols, int(280 * a.zoom * 1.2), int(260 * a.zoom * 1.2)))
    print(len(tiles), "drawn")
    return 0


if __name__ == "__main__":
    sys.exit(main())
