"""Builds the cache of the TRAIN crops of the Puntillos y numeros detector (granular page groups of ``train`` only) and the clean real glyphs to paste.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.puntillos.prep [--workers 2]

Channels of the network: 0 puntillo (a dot right of a head or of a silencio), 1 numero (the printed number of a tuplet), 2 a text digit that is no numero (a fingering digit: the negative that matters
most for the numeros), 3 a dot that is no puntillo (a picado, the dots of a clave de fa, of a repeat, of a text: the negative that matters most for the puntillos).
Per crop: the grey image, the ink without staff lines (``nl``), the ``ign`` mask (weight 0: a dot right of a head or of a silencio that no truth explains, a text digit that may be an unwritten number,
a dot-like blob near an unknown thing), the positives ``(x0, y0, x1, y1, channel, n)``, the heads that may get a pasted dot (the heads of a ``complete`` crop with no dot, free to the right), the grupos
(for the pasted numbers), the staff lines. Glyphs: the dots, the numbers (with their ``n``), the fingering digits."""
from __future__ import annotations
import argparse, pickle, sys
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/puntillos/cache")
SP = 24.0
cv2.setNumThreads(1)


def rect(m, b, pad=0, v=1):
    H, W = m.shape
    x0, y0, x1, y1 = int(max(0, b[0] - pad)), int(max(0, b[1] - pad)), int(min(W, b[2] + pad + 1)), int(min(H, b[3] + pad + 1))
    if x1 > x0 and y1 > y0: m[y0:y1, x0:x1] = v


def glyph_of(c, box, pad=2, min_fill=0.0):
    """grey patch + ink mask of a real symbol inside a final box (padded)"""
    H, W = c.img.shape
    x0, y0, x1, y1 = max(0, int(np.floor(box[0])) - pad), max(0, int(np.floor(box[1])) - pad), min(W, int(np.ceil(box[2])) + pad), min(H, int(np.ceil(box[3])) + pad)
    if x1 - x0 < 5 or y1 - y0 < 5: return None
    sub = (c.img[y0:y1, x0:x1] < c.thr)
    sub_nl = c.nl[y0:y1, x0:x1]
    m = sub_nl if sub_nl.sum() >= 0.6 * sub.sum() else sub
    if m.sum() < 12: return None
    bg = int(np.median(c.img[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6]))
    return {"img": c.img[y0:y1, x0:x1].copy(), "ink": m.copy(), "bg": bg, "box": [x0, y0, x1, y1]}


def split_digits(g):
    """the components of a glyph, left to right (a number of two digits = 2 components, when they do not touch)"""
    m = g["ink"].astype(np.uint8); k, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    comps = sorted([i for i in range(1, k) if st[i][4] >= 12], key=lambda i: st[i][0])
    out = []
    for i in comps:
        x, y, w, h, a = st[i]; mm = (lab[y:y + h, x:x + w] == i)
        out.append({"img": g["img"][y:y + h, x:x + w].copy(), "ink": mm, "bg": g["bg"], "w": w, "h": h, "x": x})
    return out


def dot_blobs(c):
    """dot-like blobs of the ink without staff lines: [(box, centre)]"""
    n, lab, st, cen = cv2.connectedComponentsWithStats(c.nl.astype(np.uint8), connectivity=8); out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if 10 <= a <= 300 and 5 <= w <= 17 and 5 <= h <= 17 and 0.5 <= w / h <= 2.0 and a >= 0.45 * w * h: out.append(([float(x), float(y), float(x + w), float(y + h)], cen[i]))
    return out


def build(cid: str):
    try:
        c = T.Crop(cid)
    except Exception:
        return None
    kn = K.known(cid); H, W = c.img.shape
    pos, G_dot, G_num, G_fing = [], [], [], []
    ign = np.zeros((H, W), np.uint8); expl = np.zeros((H, W), np.uint8)
    heads, units, dots = kn["heads"], kn["units"], kn["dots"]
    # positives: the dots of the truth, the dots of the silencios
    for d in dots:
        pos.append((*d["box"], 0, 0)); rect(expl, d["box"], 3)
        g = glyph_of(c, d["box"])
        if g is not None and d["src"] != "record-box": g["cid"] = cid; G_dot.append(g)
    for s in kn["sil"]:
        if s["dot"]: pos.append((*s["dot"], 0, 0)); rect(expl, s["dot"], 3)
    for n in kn["numeros"]:
        pos.append((*n["box"], 1, n["n"])); rect(expl, n["box"], 3)
        g = glyph_of(c, n["box"], pad=2)
        if g is not None: g.update({"n": n["n"], "cid": cid, "dig": split_digits(g)}); G_num.append(g)
    # the other dot-like blobs: explained negatives (channel 3) or unsure (ignored)
    sil_boxes = [s["box"] for s in kn["sil"]]
    ocr_heads = [[h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2] for h in c.o.get("heads", [])]
    for b, cen in dot_blobs(c):
        if expl[int(cen[1]), int(cen[0])]: continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2; kind = None
        if any(cl["kind"] == "clave-de-fa" and cl["box"][0] <= cx <= cl["box"][2] and cl["box"][1] - 6 <= cy <= cl["box"][3] + 6 for cl in kn["claves"]): kind = "neg"
        elif any(t["box"][0] - 3 <= cx <= t["box"][2] + 3 and t["box"][1] - 3 <= cy <= t["box"][3] + 3 for t in kn["texto"]): kind = "neg"
        else:
            right_of = False; under = False
            for h in heads:   # known heads
                hb = h["box"]; hx, hy = (hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2; dx, dy = cx - hb[2], cy - hy
                if h["small"]: continue
                if -0.4 * SP <= dx <= 2.8 * SP and abs(dy) <= 1.2 * SP:
                    u = units[h["unit"]]
                    if u["dots"] == 0 and kn["complete"]: right_of = True   # the truth is complete here: but an unwritten puntillo (an ignored stem, a merged head) is possible
                    else: right_of = True
                elif abs(cx - hx) <= 0.7 * SP and 0.7 * SP < abs(cy - hy) <= 2.8 * SP and kn["complete"] and u_ok(units, h): under = True
            if right_of: kind = "ign"
            elif under: kind = "neg"
            else:
                for hb in ocr_heads:
                    if -0.4 * SP <= cx - hb[2] <= 2.8 * SP and abs(cy - (hb[1] + hb[3]) / 2) <= 1.2 * SP: kind = "ign"; break
                if kind is None:
                    for sb in sil_boxes:
                        if sb[2] - 8 <= cx <= sb[2] + 1.8 * SP and sb[1] - 0.6 * SP <= cy <= sb[3] + 0.4 * SP: kind = "ign"; break
                if kind is None:
                    if cx < 14 or cx > W - 8: kind = "ign"
                    else: kind = "neg"
        if kind == "neg": pos.append((*b, 3, 0)); rect(expl, b, 2)
        else: rect(ign, b, 7)
    # text digits: fingering (channel 2), the ones that may be an unwritten tuplet number (ignored)
    for t in kn["texto"]:
        txt = str(t["text"]).strip()
        if "truth" in t["src"] or not txt.isdigit(): continue
        b = K.tight_number(c, t["box"])
        if b is None: continue
        if any(K._iou(b, n["box"]) > 0.3 for n in kn["numeros"]): continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        near_head = any(abs(cx - (h["box"][0] + h["box"][2]) / 2) <= 1.3 * SP and abs(cy - (h["box"][1] + h["box"][3]) / 2) <= 2.6 * SP for h in heads if not h["small"])
        in_grupo = any(abs(cx - (g["box"][0] + g["box"][2]) / 2) <= 0.2 * (g["box"][2] - g["box"][0]) + 8 and g["box"][1] - 2.2 * SP <= cy <= g["box"][3] + 2.2 * SP for g in kn["grupos"])   # centred on a grupo: maybe an unwritten tuplet number (ignored); a digit off the centre is a fingering
        if txt in ("1", "2", "3", "4", "5") and near_head and not in_grupo and (b[3] - b[1]) <= 1.6 * SP:
            pos.append((*b, 2, 0)); rect(expl, b, 2)
            g = glyph_of(c, b, pad=1)
            if g is not None: g.update({"n": int(txt), "cid": cid}); G_fing.append(g)
        else: rect(ign, b, 4)
    # heads that may get a pasted dot: of a complete crop, no dot, not small, free to the right
    free_heads = []
    if kn["complete"]:
        for h in heads:
            u = units[h["unit"]]
            if h["small"] or u["dots"] != 0 or h["place"] is None: continue
            free_heads.append({"box": h["box"], "place": h["place"], "staff": h["staff"]})
    # the ignore mask of the whole unknown: a number-like blob over a beam that nothing knows (a digit the truth does not write) is ignored through the texto above
    return {"cid": cid, "img": c.img, "nl": np.packbits(c.nl, axis=1), "ign": np.packbits(ign.astype(bool), axis=1), "W": W, "H": H, "pos": pos, "heads": free_heads, "all_heads": [h["box"] for h in heads],
            "grupos": [g for g in kn["grupos"] if g["beam"] is not None], "staffs": [cols.astype(np.float32) for cols in c.lines], "lw": int(c.lw), "thr": int(c.thr)}, G_dot, G_num, G_fing


def u_ok(units, h): return units[h["unit"]]["dots"] == 0


def work(cid):
    try:
        return cid, build(cid), ""
    except Exception:  # noqa
        import traceback
        return cid, None, traceback.format_exc()[-400:]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=2); a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    crops = K.crops_of("train"); print("train crops", len(crops), flush=True)
    gd, gn, gf, ok, bad = [], [], [], 0, []
    with Pool(a.workers) as p:
        for cid, r, err in p.imap_unordered(work, crops, chunksize=4):
            if r is None: bad.append((cid, err)); continue
            d, a_, b_, c_ = r; pickle.dump(d, open(OUT / f"{cid}.pkl", "wb"), protocol=4); gd += a_; gn += b_; gf += c_; ok += 1
    pickle.dump({"dots": gd, "nums": gn, "fing": gf}, open(OUT / "glyphs.pkl", "wb"), protocol=4)
    from collections import Counter
    print("ok", ok, "bad", len(bad), bad[:2], "dots", len(gd), "nums", Counter(g["n"] for g in gn), "fing", Counter(g["n"] for g in gf))


if __name__ == "__main__":
    sys.exit(main())
