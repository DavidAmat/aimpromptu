"""Contact sheets of the Octavas detector (at most 1500 px wide).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.octavas.sheet --lineas DIR [--thr 0.4] [--start 0 --n 10] [--what found|dropped] --out x.png
        one cell per octava found (or per dropped candidate) on the líneas of DIR (``measure_lineas.py`` output): the strip of the línea around it, boxes drawn (red = line, blue = number, magenta = hook, yellow = dropped)
    ... --val-crops DIR [--run r1] --out sheet-val.png
        the val crops with a known octava or a prediction: errors first, then the right ones, truth in green"""
from __future__ import annotations
import argparse, json
from pathlib import Path
import cv2, numpy as np
from . import known as K, view as V, measure as M
from ... import tiles as T

OUT = K.G / "det" / "octavas"
SP = 24.0
WMAX = 1500


def cell(img, title, wmax=WMAX - 4, scale=1.4, width=WMAX):
    f = min(scale, wmax / img.shape[1]); c = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    pad = np.full((c.shape[0] + 18, width, 3), 255, np.uint8); pad[18:, 2:2 + c.shape[1]] = c; cv2.putText(pad, title[:int(width / 9)], (2, 13), 0, 0.4, (0, 0, 0), 1); cv2.rectangle(pad, (0, 0), (width - 1, pad.shape[0] - 1), (160, 160, 160), 1)
    return pad


def strip(img, box, pred, truth=None, thr=0.4, up=4.5, down=4.5, pad=2.5):
    full = V.draw(img, pred, truth, thr, True, 1)
    x0, x1 = int(max(0, box[0] - pad * SP)), int(min(img.shape[1], box[2] + pad * SP)); yc = (box[1] + box[3]) / 2
    return full[int(max(0, yc - up * SP)):int(min(img.shape[0], yc + down * SP)), x0:x1]


def lineas_sheet(d, thr, what, start, n, out):
    cells = []; items = []
    for jp in sorted(Path(d).glob("*.json")):
        p = json.load(open(jp)); png = jp.with_suffix(".png")
        if what == "found": items += [(jp.stem, o, p, png) for o in p["octavas"] if o["score"] >= thr]
        else: items += [(jp.stem, {"linea": o["box"], "kind": o["why"], "score": o["score"]}, p, png) for o in p["dropped"] if o["score"] >= thr or o["why"] != "number-no-line"]
    print(len(items), what)
    for name, o, p, png in items[start:start + n]:
        img = cv2.imread(str(png), 0); cells.append(cell(strip(img, o["linea"], p, None, thr), f"{name} {o['kind']} {o['score']:.2f} x {o['linea'][0]:.0f}-{o['linea'][2]:.0f}"))
    if cells: sheet = np.vstack(cells); cv2.imwrite(out, sheet); print(out, sheet.shape)


def val_sheet(crops_dir, split, thr, out, n_right=8, max_err=12, errors_file=None, two_col=False):
    ef = Path(errors_file) if errors_file else Path(crops_dir).parent / "measure" / "errors-crops.jsonl"; errs = [json.loads(l) for l in open(ef)] if ef.is_file() else []
    CW = 748 if two_col else WMAX; cell_ = (lambda im, t: cell(im, t, CW - 6, 1.0, CW)) if two_col else cell
    cells = []; seen = set()
    for e in errs[:max_err]:
        cid = e["id"]; p = Path(crops_dir) / f"{cid}.json"; pred = json.load(open(p)) if p.is_file() else None; img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0); b = e.get("pred") or e.get("truth")
        cells.append(cell_(strip(img, b, pred, K.known(cid), thr), f"ERR {e['kind']} {cid[:60]}"))
    for cid in K.crops_of(split):
        kn = K.known(cid); p = Path(crops_dir) / f"{cid}.json"
        if not kn["octavas"] or not p.is_file() or len([c for c in cells if c is not None]) >= max_err + n_right: continue
        if cid in {e["id"] for e in errs}: continue
        pred = json.load(open(p)); img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0); cells.append(cell_(strip(img, kn["octavas"][0]["linea"], pred, kn, thr), f"ok {cid[:70]}"))
    if two_col:
        if len(cells) % 2: cells.append(np.full_like(cells[0], 255))
        rows = []
        for i in range(0, len(cells), 2):
            a, b = cells[i], cells[i + 1]; h = max(a.shape[0], b.shape[0]); pa = np.full((h, a.shape[1], 3), 255, np.uint8); pa[:a.shape[0]] = a; pb = np.full((h, b.shape[1], 3), 255, np.uint8); pb[:b.shape[0]] = b; rows.append(np.hstack([pa, pb]))
        cells = rows
    cv2.imwrite(out, np.vstack(cells)); print(out, np.vstack(cells).shape)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--lineas", default=""); ap.add_argument("--val-crops", default=""); ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--start", type=int, default=0); ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--what", default="found"); ap.add_argument("--out", required=True); ap.add_argument("--split", default="val"); ap.add_argument("--errors", default=""); ap.add_argument("--two-col", action="store_true"); ap.add_argument("--n-right", type=int, default=8); a = ap.parse_args()
    if a.lineas: lineas_sheet(a.lineas, a.thr, a.what, a.start, a.n, a.out)
    else: val_sheet(a.val_crops, a.split, a.thr, a.out, a.n_right, 12, a.errors or None, a.two_col)
