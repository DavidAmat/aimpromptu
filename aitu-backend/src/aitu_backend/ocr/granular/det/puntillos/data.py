# Copied from aitu-backend/ocr/lab/granular/det/puntillos/data.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The training examples of the Puntillos y numeros detector.

A random window of a TRAIN crop (granular page groups of ``train`` only; the cache of ``prep.py``). The real puntillos (also those of silencios) and numbers in it are positives; the dots that are no puntillo
(picados, the dots of a clave de fa, of a text, of a repeat: channel 3) and the text digits that are no number (fingering: channel 2) are the explained negatives; ink that nothing explains next to a head or a
silencio is ``ignore`` (weight 0); the rest is background. On top of that REAL glyphs are pasted where the truth is known by construction:
- a dot right of a head that has none, in the place a puntillo takes (dx and dy measured on the truth: a head on a line puts it half a space up, one in a space puts it level), alone or doubled, real dots
  and drawn ones; the same dots over and under a head (picados, channel 3) and far from any head (channel 3);
- the printed number of a tuplet on a real beamed grupo (the beam side, centred, with and without a bracket), n = the number of members most of the time, real digits of the train numbers (numbers that the
  data does not hold are composed of real digits);
- fingering digits (real ones, and small real number digits) by a head (channel 2), also inside a grupo.
Run it to see 24 examples (``/mnt/ssd2/aimpromptu/ocr/models/det/puntillos/gen.png``)."""
from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402
import glob, pickle, random, sys
from pathlib import Path
import cv2, numpy as np
from .model import STRIDE, NCH, NN, n_to_class
from .fonts import font_glyph

cv2.setNumThreads(1)
SP = 24.0
CACHE = _weights("puntillos/cache")
WW, WH = 512, 384


def unpack(a, W):
    return np.unpackbits(a, axis=1)[:, :W].astype(bool)


def pdf_of(cid): return cid.split("__p0")[0]


class Data:
    def __init__(self, hold_pdfs=(), limit=None):
        self.crops = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(str(CACHE / "*.pkl"))) if not f.endswith("glyphs.pkl")][:limit]
        self.crops = [c for c in self.crops if pdf_of(c["cid"]) not in hold_pdfs]
        g = pickle.load(open(CACHE / "glyphs.pkl", "rb"))
        keep = lambda L: [x for x in L if pdf_of(x["cid"]) not in hold_pdfs]
        self.dots = keep(g["dots"]); self.nums = keep(g["nums"]); self.fing = keep(g["fing"])
        self.num_by = {}
        for x in self.nums: self.num_by.setdefault(x["n"], []).append(x)
        self.digit_by = {}   # real digit components of the numbers: {digit char: [component]}
        for x in self.nums:
            s = str(x["n"])
            if len(x["dig"]) == len(s): [self.digit_by.setdefault(ch, []).append(cp) for ch, cp in zip(s, x["dig"])]
        self.pos_by = {k: [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["pos"]) if p[4] == k] for k in range(NCH)}
        self.group_index = [(i, j) for i, c in enumerate(self.crops) for j in range(len(c["grupos"]))]
        self.head_index = [(i, j) for i, c in enumerate(self.crops) for j in range(len(c["heads"]))]


def warp_glyph(g, R, scale=1.0, shear=0.02):
    """-> (patch grey float paper-normalised, ink mask bool) of a real glyph, scaled and slightly sheared, cut to its ink"""
    img = g["img"].astype(np.float32); m = g["ink"].astype(np.uint8)
    bg = max(150, g["bg"]); img = np.clip(img * 255.0 / bg, 0, 255)
    h, w = m.shape; s = scale * R.uniform(0.94, 1.06)
    sx, sy = s * R.uniform(0.95, 1.05), s * R.uniform(0.95, 1.05); sh = R.gauss(0, shear)
    p = 3; M = np.array([[sx, sh, 0], [0, sy, 0]], np.float32)
    nw, nh = int(w * sx) + 2 * p + 4, int(h * sy) + 2 * p + 4
    c = M[:, :2] @ np.array([w / 2, h / 2]); M[:, 2] = np.array([nw / 2, nh / 2]) - c
    interp = cv2.INTER_AREA if s < 0.8 else cv2.INTER_LINEAR
    im = cv2.warpAffine(img, M, (nw, nh), flags=interp, borderValue=255)
    mk = cv2.warpAffine(cv2.dilate(m, np.ones((3, 3), np.uint8)) * 255, M, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=0) > 100
    ink = mk & (im < 175); ys, xs = np.nonzero(ink)
    if len(ys) < 8: return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    return im[y0:y1, x0:x1], ink[y0:y1, x0:x1]


def drawn_dot(R):
    d = R.uniform(7.5, 12.5); n = int(d) + 6; cvx = np.zeros((n, n), np.float32)
    cv2.ellipse(cvx, (n // 2, n // 2), (int(round(d / 2 * R.uniform(0.9, 1.1))), int(round(d / 2 * R.uniform(0.9, 1.1)))), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    if R.random() < 0.5: cvx = cv2.GaussianBlur(cvx, (0, 0), R.uniform(0.4, 0.9))
    ink = cvx > 0.45; ys, xs = np.nonzero(ink)
    patch = np.where(cvx > 0.1, 255 - 235 * cvx, 255).astype(np.float32)
    return patch[ys.min():ys.max() + 1, xs.min():xs.max() + 1], ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def paste(win, patch, ink, x0, y0, paper):
    h, w = ink.shape
    if x0 < 0 or y0 < 0 or x0 + w > win.shape[1] or y0 + h > win.shape[0]: return False
    sub = win[y0:y0 + h, x0:x0 + w]; val = np.clip(patch * paper / 255.0, 0, 255)
    sub[ink] = np.minimum(sub[ink], val[ink]); return True


def compose(parts, R, gap=None):
    """real digit components side by side (baseline aligned) -> glyph dict"""
    gap = R.randint(1, 4) if gap is None else gap
    h = max(p["h"] for p in parts); w = sum(p["w"] for p in parts) + gap * (len(parts) - 1)
    img = np.full((h, w), parts[0]["bg"], np.uint8); ink = np.zeros((h, w), bool); x = 0
    for p in parts:
        y = h - p["h"]; sub = img[y:y + p["h"], x:x + p["w"]]; m = p["ink"]; sub[m] = np.minimum(sub[m], p["img"][m]); ink[y:y + p["h"], x:x + p["w"]] |= m; x += p["w"] + gap
    return {"img": img, "ink": ink, "bg": parts[0]["bg"]}


class Gen:
    def __init__(self, D: Data):
        self.D = D

    def number_glyph(self, n, R):
        """a real glyph of the number (train pages) or one drawn with a serif italic font (half of them: the real ones are few and a net trained on them learns their shapes)"""
        D = self.D
        if R.random() < 0.55 or n not in D.num_by:
            g = font_glyph(str(n), R, True)
            if g is not None: return g
        if n in D.num_by and R.random() < 0.85: return R.choice(D.num_by[n])
        s = str(n)
        if all(ch in D.digit_by for ch in s): return compose([R.choice(D.digit_by[ch]) for ch in s], R)
        return R.choice(D.num_by[n]) if n in D.num_by else None

    def __call__(self, R: random.Random):
        D = self.D
        s = R.uniform(0.92, 1.08); sw, sh = int(WW / s), int(WH / s)
        r0 = R.random()
        if r0 < 0.30 and D.pos_by[0]: i, j = R.choice(D.pos_by[0]); c = D.crops[i]; p = c["pos"][j]
        elif r0 < 0.42 and D.pos_by[1]: i, j = R.choice(D.pos_by[1]); c = D.crops[i]; p = c["pos"][j]
        elif r0 < 0.52 and D.pos_by[2]: i, j = R.choice(D.pos_by[2]); c = D.crops[i]; p = c["pos"][j]
        elif r0 < 0.64 and D.pos_by[3]: i, j = R.choice(D.pos_by[3]); c = D.crops[i]; p = c["pos"][j]
        elif r0 < 0.74 and D.group_index: i, j = R.choice(D.group_index); c = D.crops[i]; g = c["grupos"][j]; p = g["beam"]
        elif r0 < 0.86 and D.head_index: i, j = R.choice(D.head_index); c = D.crops[i]; p = c["heads"][j]["box"]
        else:
            c = R.choice(D.crops); si = R.randrange(len(c["staffs"])); ta, ba = c["staffs"][si][0], c["staffs"][si][4]
            x = R.uniform(0, c["W"]); xi = int(min(max(x, 0), c["W"] - 1)); t, b = ta[xi], ba[xi]
            if np.isnan(t): t, b = np.nanmin(ta), np.nanmax(ba)
            p = [x, (t + b) / 2, x, (t + b) / 2]
        cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.42, 0.42) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.42, 0.42) * sh
        x0, y0 = int(cx - sw / 2), int(cy - sh / 2); H, W = c["H"], c["W"]
        x0 = max(0, min(x0, W - sw)) if W >= sw else 0; y0 = max(0, min(y0, H - sh)) if H >= sh else 0
        ax1, ay1 = min(W, x0 + sw), min(H, y0 + sh)
        img = np.full((sh, sw), 255, np.uint8); nl = np.zeros((sh, sw), bool); ign = np.zeros((sh, sw), bool)
        img[:ay1 - y0, :ax1 - x0] = c["img"][y0:ay1, x0:ax1]
        nl[:ay1 - y0, :ax1 - x0] = unpack(c["nl"], W)[y0:ay1, x0:ax1]; ign[:ay1 - y0, :ax1 - x0] = unpack(c["ign"], W)[y0:ay1, x0:ax1]
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
        win = cv2.resize(img, (WW, WH), interpolation=interp).astype(np.float32)
        nl = cv2.resize(nl.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        ign = cv2.resize(ign.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        fx, fy = WW / sw, WH / sh
        tr = lambda b: [(b[0] - x0) * fx, (b[1] - y0) * fy, (b[2] - x0) * fx, (b[3] - y0) * fy]
        pos = []   # (box, channel, n)
        for q in c["pos"]:
            b = tr(q[:4])
            if b[2] <= 0 or b[0] >= WW or b[3] <= 0 or b[1] >= WH: continue
            area = max(1e-6, (b[2] - b[0]) * (b[3] - b[1])); vis = (min(b[2], WW) - max(b[0], 0)) * (min(b[3], WH) - max(b[1], 0))
            if vis > 0.85 * area: pos.append((b, q[4], q[5]))
            else: ign[max(0, int(b[1]) - 3):int(b[3]) + 4, max(0, int(b[0]) - 3):int(b[2]) + 4] = True
        paper = float(np.percentile(win, 90)); occupied = []   # boxes of what is pasted
        heads = [(tr(h["box"]), h["place"]) for h in c["heads"] if tr(h["box"])[2] > 0 and tr(h["box"])[0] < WW and tr(h["box"])[3] > 0 and tr(h["box"])[1] < WH]
        allh = [tr(b) for b in c["all_heads"] if tr(b)[2] > 0 and tr(b)[0] < WW and tr(b)[3] > 0 and tr(b)[1] < WH]
        grupos = []
        for g in c["grupos"]:
            bb = tr(g["beam"]); gb = tr(g["box"])
            if bb[0] > -20 and bb[2] < WW + 20 and bb[3] > 0 and bb[1] < WH: grupos.append((bb, gb, g["up"], g["members"] or 3))
        free = lambda b, m=3: not nl[max(0, int(b[1]) - m):int(b[3]) + m + 1, max(0, int(b[0]) - m):int(b[2]) + m + 1].any() and not any(b[0] < q[2] + 2 and b[2] > q[0] - 2 and b[1] < q[3] + 2 and b[3] > q[1] - 2 for q in occupied)

        def put(patch, ink, x, y, ch, n=0, label=True):
            xx, yy = int(round(x)), int(round(y)); h, w = ink.shape
            if not paste(win, patch, ink, xx, yy, paper): return None
            nl[yy:yy + h, xx:xx + w] |= ink; bx = [xx, yy, xx + w, yy + h]; occupied.append(bx)
            if label: pos.append((bx, ch, n))
            return bx

        def dot_glyph(scale=1.0):
            if D.dots and R.random() < 0.6:
                wg = warp_glyph(R.choice(D.dots), R, scale * R.uniform(0.9, 1.1))
                if wg is not None: return wg
            p_, k_ = drawn_dot(R)
            return p_, k_

        # --- puntillos pasted right of a head that has none (the places a real one takes); doubled ones
        for _ in range(R.choices([0, 1, 2, 3, 4], [0.25, 0.3, 0.22, 0.13, 0.1])[0]):
            if not heads: break
            hb, place = R.choice(heads); hy = (hb[1] + hb[3]) / 2
            if place is None: continue
            dy = 0.0 if place % 2 else (-0.5 * SP if R.random() < 0.77 else 0.5 * SP)
            dxs = float(np.clip(R.gauss(12, 3.5), 5, 24)) * fx
            wg = dot_glyph(fx); patch, ink = wg; h_, w_ = ink.shape
            x = hb[2] + dxs; y = hy + dy * fy + R.gauss(0, 1.0) - h_ / 2
            if not free([x, y, x + w_, y + h_]): continue
            b1 = put(patch, ink, x, y, 0)
            if b1 is not None and R.random() < 0.18:   # a doble puntillo
                wg = dot_glyph(fx); p2, k2 = wg; x2 = b1[2] + R.uniform(3, 7) * fx
                if free([x2, y, x2 + k2.shape[1], y + k2.shape[0]]): put(p2, k2, x2, y + R.uniform(-1, 1), 0)
        # --- dots that are no puntillo: over or under a head (picado), far from any head
        for _ in range(R.choices([0, 1, 2, 3], [0.35, 0.35, 0.2, 0.1])[0]):
            if not allh: break
            hb = R.choice(allh); hx, hy = (hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2
            wg = dot_glyph(fx); patch, ink = wg; h_, w_ = ink.shape
            if R.random() < 0.8:
                sgn = R.choice([-1, 1]); y = hy + sgn * R.uniform(1.15, 2.1) * SP * fy - h_ / 2; x = hx + R.uniform(-0.18, 0.18) * SP * fx - w_ / 2
            else:
                x = hb[2] + R.uniform(3.2, 5.5) * SP * fx; y = hy + R.choice([-0.5, 0.0, 0.5, 1.0]) * SP * fy - h_ / 2
            if free([x, y, x + w_, y + h_], 5): put(patch, ink, x, y, 3)
        # --- numbers of tuplets on real grupos (with or without a bracket)
        for _ in range(R.choices([0, 1, 2], [0.4, 0.45, 0.15])[0]):
            if not grupos: break
            bb, gb, up, members = R.choice(grupos)
            if up is None or bb[2] - bb[0] < 0.7 * SP * fx: continue
            n = members if R.random() < 0.55 and 2 <= members <= 24 else R.choice([3, 3, 3, 3, 5, 6, 6, 7, 4, 9, 10, 11, 12, 13, 15, 17, 21, 2, 8, 14, 16, 18, 19, 20, 22, 23, 24, 3, 5, 6, 7, 25, 27, 30, 36, 48])
            g = self.number_glyph(n, R)
            if g is None: continue
            wg = warp_glyph(g, R, fx * R.uniform(0.92, 1.08)); patch, ink = wg if wg else (None, None)
            if patch is None: continue
            h_, w_ = ink.shape; gap = R.uniform(3, 16) * fy
            xc = (bb[0] + bb[2]) / 2 + R.uniform(-0.12, 0.12) * (bb[2] - bb[0]) if R.random() < 0.85 else R.uniform(bb[0], bb[2])
            y = (bb[1] - gap - h_) if up else (bb[3] + gap); x = xc - w_ / 2
            if not free([x, y, x + w_, y + h_], 2): continue
            bx = put(patch, ink, x, y, 1, n)
            if bx is not None and R.random() < 0.5 and (bb[2] - bb[0]) > w_ + 40:   # the bracket: lines at the number's middle with hooks toward the notes
                ym = int((bx[1] + bx[3]) / 2); th = R.choice([2, 2, 3]); hk = int(R.uniform(6, 12) * fy); xl, xr = int(min(bb[0], bx[0] - 12)), int(max(bb[2], bx[2] + 12)); dirn = 1 if up else -1
                col = 20.0
                if xl < bx[0] - 8 and xr > bx[2] + 8:
                    for (xa, xb, hx_) in ((xl, int(bx[0] - R.uniform(5, 9)), xl), (int(bx[2] + R.uniform(5, 9)), xr, xr)):
                        if xb - xa < 6: continue
                        cv2.line(win, (xa, ym), (xb, ym), col, th); cv2.line(win, (hx_, ym), (hx_, ym + dirn * hk), col, th)
        # --- digits that are no number: fingering by a head (real small digits and real number digits shrunk), also inside a grupo
        for _ in range(R.choices([0, 1, 2], [0.45, 0.4, 0.15])[0]):
            if not allh: break
            hb = R.choice(allh); hx, hy = (hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2
            u = R.random()
            if u < 0.4: g_, sc_ = font_glyph(str(R.randint(1, 5)), R, R.random() < 0.3, (0.7, 1.1)), fx
            elif u < 0.7 and D.fing: g_, sc_ = R.choice(D.fing), fx * R.uniform(0.9, 1.05)
            else:   # a number's digit shrunk to a fingering's size
                g_ = font_glyph(str(R.randint(2, 5)), R, True, (0.7, 1.05)) if R.random() < 0.5 else (R.choice([x for x in D.nums if x["n"] < 6]) if D.nums else None); sc_ = fx * R.uniform(0.6, 0.85) if g_ is not None and "n" in g_ else fx
            if g_ is None: continue
            wg = warp_glyph(g_, R, sc_)
            if wg is None: continue
            patch, ink = wg; h_, w_ = ink.shape; sgn = R.choice([-1, 1])
            y = hy + sgn * R.uniform(1.0, 2.0) * SP * fy - h_ / 2; x = hx + R.uniform(-0.6, 0.6) * SP * fx - w_ / 2
            if free([x, y, x + w_, y + h_], 4): put(patch, ink, x, y, 2)
        pos = pos
        win = np.clip(win, 0, 255)
        # --- damage
        if R.random() < 0.25: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.4, 1.0))
        if R.random() < 0.15:
            f = R.uniform(0.45, 0.8); win = cv2.resize(cv2.resize(win, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (WW, WH), interpolation=R.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
        r = R.random()
        if r < 0.15: win = cv2.erode(win, np.ones((2, 2), np.uint8))
        elif r < 0.25: win = cv2.dilate(win, np.ones((2, 2), np.uint8))
        if R.random() < 0.3: a_ = R.uniform(0.6, 1.0); win = 255 - (255 - win) * a_
        if R.random() < 0.2: win = win + np.random.default_rng(R.randrange(1 << 30)).normal(0, R.uniform(2, 10), win.shape)
        if R.random() < 0.08: win = np.where(win < R.uniform(110, 170), 0, 255)
        return np.clip(win, 0, 255).astype(np.uint8), pos, ign


def targets(pos, ign, H=WH, W=WW):
    """heat (NCH,H/2,W/2) gaussians, reg (4,..) in staff spaces, regmask, weight (zero on ignored cells), ncls (H/2,W/2) int (-1 where there is no number), nmask"""
    h, w = H // STRIDE, W // STRIDE
    heat = np.zeros((NCH, h, w), np.float32); reg = np.zeros((4, h, w), np.float32); rm = np.zeros((h, w), np.float32); nc = np.full((h, w), -1, np.int64)
    ys, xs = (np.arange(h) * STRIDE + (STRIDE - 1) / 2.0)[:, None], (np.arange(w) * STRIDE + (STRIDE - 1) / 2.0)[None, :]
    wgt = 1.0 - cv2.resize(ign.astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32).clip(0, 1)
    wgt = (wgt > 0.999).astype(np.float32)
    for b, k, n in pos:
        bx0, by0, bx1, by1 = b; cxp, cyp = (bx0 + bx1) / 2, (by0 + by1) / 2; bw, bh = bx1 - bx0, by1 - by0
        sx, sy = max(0.9, bw / STRIDE / 5.0), max(0.9, bh / STRIDE / 5.0)
        g = np.exp(-(((xs - cxp) / STRIDE / sx) ** 2 + ((ys - cyp) / STRIDE / sy) ** 2) / 2.0)
        ci, cj = int(min(h - 1, max(0, cyp // STRIDE))), int(min(w - 1, max(0, cxp // STRIDE))); g[ci, cj] = 1.0
        heat[k] = np.maximum(heat[k], g)
        if k < 2:
            sel = g > 0.45
            reg[0][sel] = np.broadcast_to((xs - bx0) / SP, sel.shape)[sel]; reg[1][sel] = np.broadcast_to((ys - by0) / SP, sel.shape)[sel]
            reg[2][sel] = np.broadcast_to((bx1 - xs) / SP, sel.shape)[sel]; reg[3][sel] = np.broadcast_to((by1 - ys) / SP, sel.shape)[sel]
            rm[sel] = np.maximum(rm[sel], g[sel])
            if k == 1: nc[sel] = n_to_class(n)
        wgt[g > 0.45] = 1.0
    return heat, reg, rm, wgt, nc


if __name__ == "__main__":
    D = Data(); print(len(D.crops), len(D.dots), len(D.nums), len(D.fing), {k: len(v) for k, v in D.pos_by.items()}, sorted(D.digit_by))
    R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    import time; t = time.time(); cells = []
    names = ["dot", "num", "fing", "nodot"]; colors = [(0, 0, 220), (0, 140, 0), (200, 0, 0), (200, 120, 0)]
    for i in range(12):
        win, ap, ign = Gen(D)(R)
        c = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR); c[ign] = (c[ign] * 0.8 + np.array([0, 50, 0])).astype(np.uint8)
        for b, k, n in ap:
            cv2.rectangle(c, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), colors[k], 1)
            if k == 1: cv2.putText(c, str(n), (int(b[0]), int(b[1]) - 2), 0, 0.5, colors[k], 1)
        cells.append(cv2.copyMakeBorder(c, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
    print((time.time() - t) / 12)
    cv2.imwrite(str(_weights("puntillos/gen.png")), np.vstack([np.hstack(cells[i:i + 2]) for i in range(0, 12, 2)]))
