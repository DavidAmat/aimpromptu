"""Builds the cache of the TRAIN crops of the Silencios detector (granular page groups of ``train`` only) and the clean silencio glyphs to paste.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.silencios.prep [--workers 4]

Per crop: the grey image, the ink without staff lines (``nl``), the ``ignore`` mask (weight 0: ink near a pentagrama that nothing known explains, and the
labelled silencios that have no final box), the positives (final boxes + kind), the known objects (for the pasting), the staff lines.
Glyphs: the final box of a real silencio whose ink inside the box is one clean symbol: grey crop + mask + where it sits on its staff (in spaces)."""
from __future__ import annotations
import argparse, pickle, sys, time
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

KINDS = ("redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/silencios/cache")
SP = 24.0
cv2.setNumThreads(1)


def rect(m, b, pad=0, v=1):
    H, W = m.shape
    x0, y0, x1, y1 = int(max(0, b[0] - pad)), int(max(0, b[1] - pad)), int(min(W, b[2] + pad + 1)), int(min(H, b[3] + pad + 1))
    if x1 > x0 and y1 > y0:
        m[y0:y1, x0:x1] = v


def staff_rows(c: "T.Crop"):
    """per staff: (top_y, bottom_y) arrays over x (nan where the staff is absent)"""
    out = []
    for cols in c.lines:
        out.append((cols[0].astype(np.float32), cols[4].astype(np.float32)))
    return out


def build(cid: str):
    try:
        c = T.Crop(cid)
    except Exception:
        return None
    kn = K.known(cid)
    H, W = c.img.shape
    E = np.zeros((H, W), np.uint8)
    for n in kn["neg"]:
        pad = 2 if n["what"] not in ("bar", "stem") else 1
        rect(E, n["box"], pad)
    if c.core.any():
        E |= (cv2.dilate(c.core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0).astype(np.uint8)
    P = np.zeros((H, W), np.uint8)
    for s in kn["sil"]:
        rect(P, s["box"], 3)
    ign = np.zeros((H, W), np.uint8)
    for s in kn["neutral"]:
        rect(ign, s["box"], 8)
    # the band of every pentagrama (1.5 spaces above and below)
    band = np.zeros((H, W), bool)
    for si in range(len(c.names)):
        t, b = c.staff_band(c.names[si], 0, W - 1)
        band[int(max(0, t - 1.5 * SP)):int(min(H, b + 1.5 * SP)), :] = True
    res = c.nl & ~(cv2.dilate(E | P, np.ones((5, 5), np.uint8)) > 0) & band
    n, lab, st, _ = cv2.connectedComponentsWithStats(res.astype(np.uint8), connectivity=8)
    blobs = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a >= 12 and w <= 3.5 * SP and h <= 5 * SP:
            blobs[lab == i] = 1
    ign |= (cv2.dilate(blobs, np.ones((13, 13), np.uint8)) > 0).astype(np.uint8)
    pos = [(*s["box"], KINDS.index(s["kind"]) if s["kind"] in KINDS else -1) for s in kn["sil"]]
    objs = [(*n["box"][:4], n["what"]) for n in kn["neg"] if n["what"] in ("head", "stem", "sign", "clef", "digit", "dot", "alteracion", "cabeza", "palo", "texto", "gancho", "puntillo", "ligadura", "otro", "clave", "signo-armadura", "armadura")]
    staffs = [(a, b) for a, b in staff_rows(c)]
    # glyphs
    G = []
    for s in kn["sil"]:
        if not s["main"] or s["kind"] not in KINDS or s.get("sample") == "sol":
            continue
        b = [int(round(v)) for v in s["box"]]
        x0, y0, x1, y1 = max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3])
        if x1 - x0 < 6 or y1 - y0 < 6:
            continue
        # clean: no OCR object touches the box
        if any(o[4] in ("head", "stem", "sign", "clef", "digit", "alteracion", "cabeza", "palo", "gancho") and K._iou([x0 - 2, y0 - 2, x1 + 2, y1 + 2], list(o[:4])) > 0 and
               (min(x1 + 2, o[2]) - max(x0 - 2, o[0])) > 0 and (min(y1 + 2, o[3]) - max(y0 - 2, o[1])) > 0 for o in objs):
            continue
        sub = c.nl[y0:y1, x0:x1].astype(np.uint8)
        k, lb, stt, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
        keep = [i for i in range(1, k) if stt[i][4] >= 8]
        if not keep:
            continue
        m = np.isin(lb, keep).astype(np.uint8)
        # the ink inside the box must be there on the border of the box only if the symbol is cut: skip symbols that touch the box on 3 sides with ink of other stuff
        ys, xs = np.nonzero(m)
        if (xs.max() + 1 - xs.min()) < 0.6 * (x1 - x0) or (ys.max() + 1 - ys.min()) < 0.6 * (y1 - y0):
            continue
        # the glyph's own mask: the ink without lines, dilated, plus the line pixels that lie between its ink above and below (a closing)
        mm = cv2.dilate(m, np.ones((3, 3), np.uint8))
        mm = cv2.morphologyEx(mm, cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8))
        # which staff
        yc = (y0 + y1) / 2; xc = int((x0 + x1) / 2)
        best = None
        for si, (ta, ba) in enumerate(staffs):
            t, bt = ta[min(W - 1, xc)], ba[min(W - 1, xc)]
            if np.isnan(t):
                continue
            d = abs(yc - (t + bt) / 2)
            if best is None or d < best[0]:
                best = (d, si, float(t), float(bt))
        if best is None:
            continue
        _, si, t, bt = best
        G.append({"kind": KINDS.index(s["kind"]), "img": c.img[y0:y1, x0:x1].copy(), "mask": mm.astype(bool), "ink": m.astype(bool), "y_top": (y0 - t) / SP, "y_bot": (y1 - t) / SP,
                  "h_staff": (bt - t) / SP, "cid": cid, "box": [x0, y0, x1, y1], "bg": int(np.median(c.img[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6]))})
    return {"cid": cid, "img": c.img, "nl": np.packbits(c.nl, axis=1), "ign": np.packbits(ign.astype(bool), axis=1), "W": W, "H": H, "pos": pos, "objs": objs,
            "staffs": staffs, "first_x": c.first_x if hasattr(c, "first_x") else None, "thr": int(c.thr), "lw": int(c.lw)}, G


def work(cid):
    t = time.time()
    try:
        r = build(cid)
    except Exception as e:  # noqa
        return cid, None, repr(e)
    return cid, r, ""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    crops = K.crops_of("train")
    print("train crops", len(crops), flush=True)
    glyphs, n_ok, bad = [], 0, []
    with Pool(a.workers) as p:
        for cid, r, err in p.imap_unordered(work, crops, chunksize=4):
            if r is None:
                bad.append((cid, err)); continue
            d, G = r
            pickle.dump(d, open(OUT / f"{cid}.pkl", "wb"), protocol=4)
            glyphs += G; n_ok += 1
    pickle.dump(glyphs, open(OUT / "glyphs.pkl", "wb"), protocol=4)
    from collections import Counter
    print("ok", n_ok, "bad", len(bad), bad[:3], "glyphs", len(glyphs), Counter(KINDS[g["kind"]] for g in glyphs))


if __name__ == "__main__":
    sys.exit(main())
