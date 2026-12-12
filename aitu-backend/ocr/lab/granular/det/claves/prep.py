"""Builds the cache of the TRAIN crops of the Claves and Armadura detector (granular page groups of ``train`` only) and the clean real glyphs to paste.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.claves.prep [--workers 4]

Channels of the network: 0 clave-de-sol, 1 clave-de-fa, 2 sostenido of an armadura, 3 bemol of an armadura, 4 becuadro of an armadura, 5 alteracion of a note (an auxiliary
class: the negative that matters most). Per crop: the grey image, the ink without staff lines (``nl``), the ``ign`` mask (weight 0: an armadura of a record with no final boxes and the
ink near a pentagrama that nothing known explains), the positives ``(x0, y0, x1, y1, channel)``, the staff lines and their clefs. Glyphs: the clefs (``clefs``), the signs of the
armaduras (``signs``, with ``dy`` = the vertical offset in spaces between the box's centre and the place of the sign in the standard order) and the alteraciones of notes (``alts``)."""
from __future__ import annotations
import argparse, pickle, sys
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K
from .rules import POS, SP
from ..silencios import known as SK
from ... import tiles as T

OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/claves/cache")
CH = {"clave-de-sol": 0, "clave-de-fa": 1, "sostenido": 2, "bemol": 3, "becuadro": 4}
cv2.setNumThreads(1)


def rect(m, b, pad=0, v=1):
    H, W = m.shape
    x0, y0, x1, y1 = int(max(0, b[0] - pad)), int(max(0, b[1] - pad)), int(min(W, b[2] + pad + 1)), int(min(H, b[3] + pad + 1))
    if x1 > x0 and y1 > y0: m[y0:y1, x0:x1] = v


def glyph_of(c, box, extra=0):
    """grey patch + ink mask of the real symbol inside a final box (None when the ink does not fill the box)"""
    H, W = c.img.shape
    x0, y0, x1, y1 = max(0, int(round(box[0]))), max(0, int(round(box[1]))), min(W, int(round(box[2]))), min(H, int(round(box[3])))
    if x1 - x0 < 6 or y1 - y0 < 6: return None
    sub = c.nl[y0:y1, x0:x1].astype(np.uint8)
    k, lb, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    keep = [i for i in range(1, k) if st[i][4] >= 8]
    if not keep: return None
    m = np.isin(lb, keep).astype(np.uint8); ys, xs = np.nonzero(m)
    if (xs.max() + 1 - xs.min()) < 0.8 * (x1 - x0) or (ys.max() + 1 - ys.min()) < 0.8 * (y1 - y0): return None
    mm = cv2.morphologyEx(cv2.dilate(m, np.ones((3, 3), np.uint8)), cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8))
    return {"img": c.img[y0:y1, x0:x1].copy(), "mask": mm.astype(bool), "ink": m.astype(bool), "box": [x0, y0, x1, y1],
            "bg": int(np.median(c.img[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6]))}


def staff_at(c, box):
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
    clef_of = {s["name"]: s.get("clef") for s in c.o["staffs"]}
    pos, aux, G_cl, G_sg, G_alt = [], [], [], [], []
    E = np.zeros((H, W), np.uint8); P = np.zeros((H, W), np.uint8); ign = np.zeros((H, W), np.uint8)
    for n in SK.ocr_negs(c.o): rect(E, n["box"], 2 if n["what"] not in ("bar", "stem") else 1)
    for p in (T.GRAN / "match" / "units" / f"{cid}.json", T.GRAN / "match" / "marks" / f"{cid}.json"):
        if p.is_file():
            import json
            for r in json.load(open(p)):
                for part in r["parts"]: rect(E, part["box"], 2)
    p = T.GRAN / "match" / "texto" / f"{cid}.json"
    if p.is_file():
        import json
        for t in json.load(open(p)): rect(E, t["box"], 2)
    if c.core.any(): E |= (cv2.dilate(c.core.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0).astype(np.uint8)
    for a in kn["alt"]:
        aux.append(tuple(a["box"])); rect(E, a["box"], 2)
    for cl in kn["clefs"]:
        w_ = cl["box"][2] - cl["box"][0]
        if cl["box"][0] > 3 and w_ < (40 if cl["kind"] == "clave-de-sol" else 25):   # too narrow for a clef: the matcher labelled a sign (a sharp...) as a clave: not a positive, not a negative
            rect(ign, cl["box"], 8); rect(P, cl["box"], 3); continue
        pos.append((*cl["box"], CH[cl["kind"]])); rect(P, cl["box"], 3)
        g = glyph_of(c, cl["box"]); st = staff_at(c, cl["box"])
        if g and st and cl["kind"] in CH:
            _, si, t, b = st; sp = (b - t) / 4.0
            g.update({"cls": CH[cl["kind"]], "y_top": (g["box"][1] - t) / sp, "y_bot": (g["box"][3] - t) / sp, "small": cl["small"], "cid": cid, "sp": sp}); G_cl.append(g)
    for k in kn["keys"]:
        for n, s in enumerate(k["signs"]):
            pos.append((*s["box"], CH[s["kind"]])); rect(P, s["box"], 3)
        rect(P, k["box"], 3)
        st = staff_at(c, k["box"]); name = kn["staff_names"][k["pent"]] if k["pent"] is not None and k["pent"] < len(kn["staff_names"]) else None
        clef = clef_of.get(name)
        if st is None or clef not in ("treble", "bass"): continue
        _, si, t, b = st; sp = (b - t) / 4.0
        nat = [s for s in k["signs"] if s["kind"] == "becuadro"]; new = [s for s in k["signs"] if s["kind"] != "becuadro"]
        for n, s in enumerate(new):
            g = glyph_of(c, s["box"])
            if g is None or n >= 7: continue
            ey = t + POS[(clef, s["kind"])][n] * sp / 2.0
            g.update({"kind": s["kind"], "dy": ((s["box"][1] + s["box"][3]) / 2 - ey) / sp, "cid": cid, "n": n, "start": s["box"][0] - k["signs"][0]["box"][0], "clef": clef})
            G_sg.append(g)
    for k in kn["neutral"]: rect(ign, k["box"], 8)
    for a in kn["alt"]:
        if a.get("kind") in ("sostenido", "bemol", "becuadro"):
            g = glyph_of(c, a["box"])
            if g: g["kind"] = a["kind"]; g["cid"] = cid; G_alt.append(g)
    # the ink that nothing known explains (a clef the matcher failed on, a sign it did not match...) is not background
    band = np.zeros((H, W), bool)
    for cols in c.lines:
        t0, b0 = np.nanmin(cols[0]), np.nanmax(cols[4])
        band[int(max(0, t0 - 3.5 * SP)):int(min(H, b0 + 3.5 * SP)), :] = True
    res = c.nl & ~(cv2.dilate(E | P, np.ones((5, 5), np.uint8)) > 0) & band
    n, lab, st, _ = cv2.connectedComponentsWithStats(res.astype(np.uint8), connectivity=8)
    blobs = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a >= 12 and w <= 4 * SP and h <= 8 * SP and x > 5: blobs[lab == i] = 1   # a blob that touches the crop's left border is a brace or a bar: background, never ignored
    ign |= (cv2.dilate(blobs, np.ones((13, 13), np.uint8)) > 0).astype(np.uint8)
    return {"cid": cid, "img": c.img, "nl": np.packbits(c.nl, axis=1), "ign": np.packbits(ign.astype(bool), axis=1), "W": W, "H": H, "pos": pos, "aux": aux,
            "staffs": [cols.astype(np.float32) for cols in c.lines], "clefs": [clef_of.get(n) for n in c.names], "lw": int(c.lw), "thr": int(c.thr)}, G_cl, G_sg, G_alt


def work(cid):
    try:
        return cid, build(cid), ""
    except Exception as e:  # noqa
        import traceback
        return cid, None, traceback.format_exc()[-300:]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=4); a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    crops = K.crops_of("train"); print("train crops", len(crops), flush=True)
    gcl, gsg, galt, ok, bad = [], [], [], 0, []
    with Pool(a.workers) as p:
        for cid, r, err in p.imap_unordered(work, crops, chunksize=4):
            if r is None: bad.append((cid, err)); continue
            d, a_, b_, c_ = r; pickle.dump(d, open(OUT / f"{cid}.pkl", "wb"), protocol=4); gcl += a_; gsg += b_; galt += c_; ok += 1
    for g in gsg:
        pass
    from collections import Counter
    med = {k: float(np.median([g["dy"] for g in gsg if g["kind"] == k])) for k in ("sostenido", "bemol") if any(g["kind"] == k for g in gsg)}
    gsg = [g for g in gsg if abs(g["dy"] - med[g["kind"]]) < 0.45]   # a sign of a key that is not in the standard places (an octave off) is not used to paste
    pickle.dump({"clefs": gcl, "signs": gsg, "alts": galt, "dy_median": med}, open(OUT / "glyphs.pkl", "wb"), protocol=4)
    print("ok", ok, "bad", len(bad), bad[:2], "clef glyphs", Counter(g["cls"] for g in gcl), "sign glyphs", Counter(g["kind"] for g in gsg), "alts", Counter(g["kind"] for g in galt), med)


if __name__ == "__main__":
    sys.exit(main())
