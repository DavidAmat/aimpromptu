"""Builds the cache of the TRAIN crops of the Alteraciones detector (granular page groups of ``train`` only) and the clean real glyphs to paste.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.alteraciones.prep [--workers 4]

Channels: 0 sostenido, 1 bemol, 2 becuadro, 3 doble-sostenido, 4 doble-bemol (alteraciones of notes: the positives; the final boxes of the truth), 5 sostenido / 6 bemol / 7 becuadro of an armadura,
8 clave de sol, 9 clave de fa (the things that look like an alteracion and are not: classes of their own, so that the ink is explained). Per crop: the grey image, the ink without staff lines (``nl``),
the ``ign`` mask (weight 0: the signs the records hold but whose box the segmenter was not sure of, the armaduras of a record with no final boxes, and the ink near a pentagrama that nothing known
explains), the positives ``(x0, y0, x1, y1, channel)``, the staff lines. Glyphs (clean real symbols whose ink touches nothing, from TRAIN crops only): ``alts`` per kind, ``sil`` silencios, ``txt``
text / trinos / digits."""
from __future__ import annotations
import argparse, json, pickle, sys
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ..claves import known as CK
from ..claves.prep import rect
from ..silencios import known as SK
from ... import tiles as T

OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/alteraciones/cache")
CH = {"sostenido": 0, "bemol": 1, "becuadro": 2, "doble-sostenido": 3, "doble-bemol": 4}
CH_ARM = {"sostenido": 5, "bemol": 6, "becuadro": 7}
CH_CLEF = {"clave-de-sol": 8, "clave-de-fa": 9}
SP = 24
cv2.setNumThreads(1)


def clean_glyph(c, lab, st, box, pad=2, fill=0.85):
    """the real symbol inside ``box`` when its ink is a whole connected piece that touches nothing else (None otherwise): grey patch, ink mask, paper level"""
    H, W = c.img.shape
    x0, y0, x1, y1 = int(max(0, np.floor(box[0]))), int(max(0, np.floor(box[1]))), int(min(W, np.ceil(box[2]))), int(min(H, np.ceil(box[3])))
    if x1 - x0 < 5 or y1 - y0 < 5: return None
    sub = lab[y0:y1, x0:x1]; ids, cnt = np.unique(sub[sub > 0], return_counts=True)
    ids = [int(i) for i, n in zip(ids, cnt) if n >= 3]
    if not ids: return None
    for i in ids:   # every piece lies inside the box (the sign touches nothing: no head, stem, slur, line of the staff that was not removed)
        x, y, w, h, a = st[i]
        if x < x0 - pad or y < y0 - pad or x + w > x1 + pad or y + h > y1 + pad: return None
    m = np.isin(lab[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad], ids)
    ys, xs = np.nonzero(m)
    if (xs.max() + 1 - xs.min()) < fill * (x1 - x0) or (ys.max() + 1 - ys.min()) < fill * (y1 - y0): return None
    ya, xa = max(0, y0 - pad), max(0, x0 - pad)
    mk = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    return {"img": c.img[ya:ya + m.shape[0], xa:xa + m.shape[1]].copy(), "mask": mk, "ink": m, "box": [x0, y0, x1, y1],
            "bg": int(np.median(c.img[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6]))}


def staff_geo(c, box, name=None):
    cx = (box[0] + box[2]) / 2; cy = (box[1] + box[3]) / 2; best = None
    for si, cols in enumerate(c.lines):
        xi = int(min(max(cx, 0), c.W - 1)); t, b = cols[0, xi], cols[4, xi]
        if np.isnan(t): continue
        d = abs(cy - (t + b) / 2)
        if best is None or d < best[0]: best = (d, si, float(t), float(b))
    return best


def build(cid: str):
    try:
        c = T.Crop(cid)
    except Exception:
        return None
    kn = K.known(cid); H, W = c.img.shape
    pos, G = [], {"alts": [], "sil": [], "txt": []}
    E = np.zeros((H, W), np.uint8); P = np.zeros((H, W), np.uint8); ign = np.zeros((H, W), np.uint8)
    for n in SK.ocr_negs(c.o): rect(E, n["box"], 2 if n["what"] not in ("bar", "stem") else 1)
    for p in (T.GRAN / "match" / "units" / f"{cid}.json", T.GRAN / "match" / "marks" / f"{cid}.json"):
        if p.is_file():
            for r in json.load(open(p)):
                for part in r["parts"]: rect(E, part["box"], 2)
    p = T.GRAN / "match" / "texto" / f"{cid}.json"
    if p.is_file():
        for t in json.load(open(p)):
            if isinstance(t, dict) and "box" in t: rect(E, t["box"], 2)
    if c.core.any(): E |= (cv2.dilate(c.core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0).astype(np.uint8)
    nl8 = c.nl.astype(np.uint8); n_, lab, st, _ = cv2.connectedComponentsWithStats(nl8, connectivity=8)
    for a in kn["alt"]:
        pos.append((*a["box"], CH[a["kind"]])); rect(P, a["box"], 3)
        g = clean_glyph(c, lab, st, a["box"]); geo = staff_geo(c, a["box"])
        if g and geo:
            sp = (geo[3] - geo[2]) / 4.0; g.update({"kind": a["kind"], "cid": cid, "sp": sp, "small": a["small"]}); G["alts"].append(g)
    for a in kn["unsure"]: rect(ign, a["box"], 8)   # a real sign whose box the segmenter was not sure of: not a positive, not a negative
    names = kn["staff_names"]
    for cl in kn["clefs"]:
        w_ = cl["box"][2] - cl["box"][0]
        if cl["box"][0] > 3 and w_ < (40 if cl["kind"] == "clave-de-sol" else 25): rect(ign, cl["box"], 8); continue
        pos.append((*cl["box"], CH_CLEF[cl["kind"]])); rect(P, cl["box"], 3)
    for k in kn["keys"]:
        for s in k["signs"]: pos.append((*s["box"], CH_ARM[s["kind"]])); rect(P, s["box"], 3)
        rect(P, k["box"], 3)
    for k in kn["neutral"]: rect(ign, k["box"], 8)
    # glyphs of the things that are not signs: rests, text
    for s in SK.known(cid)["sil"]:
        if s["main"] and s["kind"]:
            g = clean_glyph(c, lab, st, s["box"], fill=0.8)
            if g: g["kind"] = s["kind"]; g["cid"] = cid; G["sil"].append(g)
    for t in kn["ornament"]:
        g = clean_glyph(c, lab, st, t["box"], fill=0.7)
        if g and g["ink"].sum() > 20: g["cid"] = cid; G["txt"].append(g)
    for d in c.o.get("digits", []):
        g = clean_glyph(c, lab, st, [d["x"] - 0.4 * SP, d["y"] - 0.55 * SP, d["x"] + 0.4 * SP, d["y"] + 0.55 * SP], fill=0.5)
        if g and g["ink"].sum() > 20: g["cid"] = cid; G["txt"].append(g)
    # the ink that nothing known explains (a sign the matcher failed on, ornaments...) is not background
    band = np.zeros((H, W), bool)
    for cols in c.lines:
        t0, b0 = np.nanmin(cols[0]), np.nanmax(cols[4])
        band[int(max(0, t0 - 4.5 * SP)):int(min(H, b0 + 4.5 * SP)), :] = True
    res = c.nl & ~(cv2.dilate(E | P, np.ones((5, 5), np.uint8)) > 0) & band
    n, lb, sts, _ = cv2.connectedComponentsWithStats(res.astype(np.uint8), connectivity=8)
    blobs = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = sts[i]
        if a >= 12 and w <= 4 * SP and h <= 8 * SP and x > 5: blobs[lb == i] = 1
    ign |= (cv2.dilate(blobs, np.ones((13, 13), np.uint8)) > 0).astype(np.uint8)
    clef_of = {s["name"]: s.get("clef") for s in c.o["staffs"]}
    return {"cid": cid, "img": c.img, "nl": np.packbits(c.nl, axis=1), "ign": np.packbits(ign.astype(bool), axis=1), "W": W, "H": H, "pos": pos,
            "staffs": [cols.astype(np.float32) for cols in c.lines], "clefs": [clef_of.get(n) for n in c.names], "lw": int(c.lw), "thr": int(c.thr)}, G


def work(cid):
    try:
        return cid, build(cid), ""
    except Exception:  # noqa
        import traceback
        return cid, None, traceback.format_exc()[-400:]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    crops = K.crops_of("train"); print("train crops", len(crops), flush=True)
    G = {"alts": [], "sil": [], "txt": []}; ok = 0; bad = []
    with Pool(a.workers) as p:
        for cid, r, err in p.imap_unordered(work, crops, chunksize=4):
            if r is None: bad.append((cid, err)); continue
            d, g = r; pickle.dump(d, open(OUT / f"{cid}.pkl", "wb"), protocol=4); ok += 1
            for k in G: G[k] += g[k]
    # the fraction of the box's height where the sign's anchor stands (the head's height), by kind: measured on the box and the place of the truth (``rules.ANCHOR``)
    pickle.dump(G, open(OUT / "glyphs.pkl", "wb"), protocol=4)
    from collections import Counter
    print("ok", ok, "bad", len(bad), bad[:2], "alts", Counter(g["kind"] for g in G["alts"]), "sil", Counter(g["kind"] for g in G["sil"]), "txt", len(G["txt"]))


if __name__ == "__main__":
    sys.exit(main())
