"""The training examples of the Silencios detector.

A random window of a TRAIN crop (granular page groups of ``train`` only; the cache of ``prep.py``). The real silencios with a final box in it are positives
(kind + box); ink near a pentagrama that nothing known explains is ``ignore`` (weight 0); the rest is background. On top of that, CLEAN REAL silencios
(the glyphs of ``prep.py``) are pasted on the window, their box known by construction (complete labels): over the staff lines at the kind's usual height
(or off it, between two voices), touching or very near other ink, worn, small (cue size), several in a row, two voices in one column. Hard negatives
are pasted too: alteraciones (natural, sharp, flat signs from the train crops), thick bar stubs, slur pieces. Run it to see 24 examples
(``/mnt/ssd2/aimpromptu/ocr/models/det/silencios/gen.png``)."""
from __future__ import annotations
import glob, math, pickle, random, sys, json
from pathlib import Path
import cv2, numpy as np

cv2.setNumThreads(1)
SP = 24.0
CACHE = Path("/mnt/ssd2/aimpromptu/ocr/models/det/silencios/cache")
WW, WH = 384, 320
STRIDE = 4
KIND_W = [1, 1, 1, 1, 1.5]
SYNTH_FUSA = 0.55   # share of the fusa pastes that use a synthetic glyph (``synth.py``)


def unpack(a, W):
    return np.unpackbits(a, axis=1)[:, :W].astype(bool)


class Data:
    def __init__(self, with_signs=True, limit=None, hold_pdfs=()):
        """``hold_pdfs``: PDFs left out of everything (crops, glyphs, patches): a test of the generalisation to PDFs never seen"""
        pdf = lambda cid: cid.split("__p0")[0]
        self.crops = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(str(CACHE / "*.pkl"))) if not f.endswith("glyphs.pkl") and not f.endswith("glyphs.pkl")][:limit]
        self.crops = [c for c in self.crops if pdf(c["cid"]) not in hold_pdfs]
        self.glyphs = [g for g in pickle.load(open(CACHE / "glyphs.pkl", "rb")) if pdf(g["cid"]) not in hold_pdfs]
        self.by_kind = [[g for g in self.glyphs if g["kind"] == k] for k in range(5)]
        sp = CACHE / "synth-glyphs.pkl"
        self.synth = pickle.load(open(sp, "rb")) if sp.is_file() else []
        self.patches = []   # texts and digits of the train crops (negatives to paste elsewhere)
        for c in self.crops:
            W = c["W"]; nl = None
            for o in c["objs"]:
                if o[4] in ("texto", "digit") and 6 < o[2] - o[0] < 150 and 6 < o[3] - o[1] < 70:
                    if nl is None: nl = unpack(c["nl"], W)
                    x0, y0, x1, y1 = [int(v) for v in o[:4]]
                    if x0 < 0 or y0 < 0 or x1 > W or y1 > c["H"]: continue
                    m = nl[y0:y1, x0:x1]
                    if m.sum() < 20: continue
                    self.patches.append((c["img"][y0:y1, x0:x1].astype(np.float32), cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0))
        self.signs = []
        if with_signs:
            gj = Path("/mnt/ssd2/aimpromptu/ocr/granular/alteraciones-trial/net/")
            from . import known as K
            train = {c["cid"] for c in self.crops}
            for i, o in enumerate(json.load(open(gj / "glyphs.json"))):
                if o["crop"] in train:  # only glyphs of granular-train crops
                    g = cv2.imread(str(gj / "glyphs" / o["file"]), 0)
                    if g is not None:
                        self.signs.append(g)
        self.pos_index = [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["pos"]) if p[4] >= 0]
        self.hard_index = [(i, j) for i, c in enumerate(self.crops) for j, o in enumerate(c["objs"]) if o[4] in ("texto", "digit", "dot", "gancho", "puntillo", "ligadura", "otro", "alteracion", "sign", "clave", "clef", "signo-armadura", "armadura")]


def warp_glyph(g, R, small=False):
    """-> (patch grey float 0..255 normalised to paper 255, mask bool) warped, scaled."""
    img = g["img"].astype(np.float32); m = g["mask"].astype(np.uint8)
    bg = max(150, g["bg"]); img = np.clip(img * 255.0 / bg, 0, 255)
    h, w = m.shape
    s = R.uniform(0.9, 1.12) * (R.uniform(0.62, 0.82) if small else 1.0)
    sx, sy = s * R.uniform(0.95, 1.05), s * R.uniform(0.95, 1.05)
    a = R.gauss(0, 0.02); sh = R.gauss(0, 0.04)
    p = 4
    M = np.array([[sx, sh + a, 0], [-a, sy, 0]], np.float32)
    c = M[:, :2] @ np.array([w / 2, h / 2]); nw, nh = int(w * sx) + 2 * p + 6, int(h * sy) + 2 * p + 6
    M[:, 2] = np.array([nw / 2, nh / 2]) - c
    interp = cv2.INTER_AREA if s < 0.8 else cv2.INTER_LINEAR
    im = cv2.warpAffine(img, M, (nw, nh), flags=interp, borderValue=255)
    mk = cv2.warpAffine(m * 255, M, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=0) > 127
    r = R.random()
    if r < 0.15:
        im = cv2.erode(im, np.ones((2, 2), np.uint8)); mk = mk
    elif r < 0.27:
        im = cv2.dilate(im, np.ones((2, 2), np.uint8)) if False else cv2.erode(im, np.ones((2, 2), np.uint8), iterations=1) if False else im
    if R.random() < 0.25:  # worn: a few light specks inside the symbol
        for _ in range(R.randint(1, 5)):
            ys, xs = np.nonzero(mk)
            if len(ys):
                i = R.randrange(len(ys)); cv2.circle(im, (int(xs[i]), int(ys[i])), R.randint(1, 2), 255, -1)
    ink = mk & (im < 170)
    ys, xs = np.nonzero(ink)
    if len(ys) < 20:
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    return im[y0:y1, x0:x1], ink[y0:y1, x0:x1], (x1 - x0, y1 - y0), s


def place(win, nlw, objs, patch, ink, cx, cy, paper, R, tol=0.06, strict=True):
    """Paste ``patch`` (ink mask ``ink``) centred at (cx, cy) of the window ``win``; None if it hides existing ink or sits on an object"""
    h, w = ink.shape; H, W = win.shape
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    if x0 < 3 or y0 < 3 or x0 + w > W - 3 or y0 + h > H - 3:
        return None
    for o in objs:
        if o[0] < x0 + w - 2 and o[2] > x0 + 2 and o[1] < y0 + h - 2 and o[3] > y0 + 2:
            return None
    under = nlw[y0:y0 + h, x0:x0 + w] & ink
    if under.sum() > tol * ink.sum():
        return None
    return x0, y0


def paste(win, patch, ink, x0, y0, paper):
    h, w = ink.shape
    val = np.clip(patch * paper / 255.0, 0, 255)
    sub = win[y0:y0 + h, x0:x0 + w]
    sub[ink] = np.minimum(sub[ink], val[ink])
    # soft edge: the antialiased pixels of the patch around the mask
    return


def thick_bar(R, h, w):
    p = np.full((h, w), 255.0, np.float32); p[:] = 255
    p[:] = np.where(np.ones((h, w), bool), 255, 255)
    m = np.ones((h, w), bool); p[m] = R.uniform(0, 40)
    return p, m


def slur_piece(R):
    w, t = R.randint(40, 110), R.randint(3, 7); hh = R.randint(8, 22)
    im = np.full((hh + t + 4, w + 4), 255, np.uint8)
    cv2.ellipse(im, (w // 2 + 2, 2), (w // 2, hh), 0, 0, 180, 0, t, cv2.LINE_AA)
    k = R.randint(0, 1)
    if k: im = im[::-1]
    return im.astype(np.float32), im < 170


class Gen:
    def __init__(self, D: Data, hold=None):
        self.D = D

    def staff_xy(self, c, si, x):
        t, b = c["staffs"][si]
        xi = int(min(max(x, 0), c["W"] - 1))
        return t[xi], b[xi]

    def __call__(self, R: random.Random):
        D = self.D
        # --- the window
        s = R.uniform(0.9, 1.1)
        sw, sh = int(WW / s), int(WH / s)
        r0 = R.random()
        if r0 < 0.28 and D.pos_index:
            i, j = R.choice(D.pos_index); c = D.crops[i]; p = c["pos"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.4, 0.4) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.4, 0.4) * sh
        elif r0 < 0.45 and D.hard_index:   # a window around a known thing that is no silencio (text, digit, dot, slur piece, flag, sign)
            i, j = R.choice(D.hard_index); c = D.crops[i]; p = c["objs"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.4, 0.4) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.4, 0.4) * sh
        else:
            c = R.choice(D.crops)
            si = R.randrange(len(c["staffs"])); x = R.uniform(0, c["W"])
            t, b = self.staff_xy(c, si, x)
            if np.isnan(t): t, b = np.nanmin(c["staffs"][si][0]), np.nanmax(c["staffs"][si][1])
            cx, cy = x, (t + b) / 2 + R.uniform(-0.45, 0.45) * sh
        x0, y0 = int(cx - sw / 2), int(cy - sh / 2)
        H, W = c["H"], c["W"]
        x0 = max(0, min(x0, W - sw)) if W >= sw else 0
        y0 = max(0, min(y0, H - sh)) if H >= sh else 0
        ax0, ay0, ax1, ay1 = x0, y0, min(W, x0 + sw), min(H, y0 + sh)
        img = np.full((sh, sw), 255, np.uint8); nl = np.zeros((sh, sw), bool); ign = np.zeros((sh, sw), bool)
        img[:ay1 - ay0, :ax1 - ax0] = c["img"][ay0:ay1, ax0:ax1]
        nl[:ay1 - ay0, :ax1 - ax0] = unpack(c["nl"], W)[ay0:ay1, ax0:ax1]
        ign[:ay1 - ay0, :ax1 - ax0] = unpack(c["ign"], W)[ay0:ay1, ax0:ax1]
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
        img = cv2.resize(img, (WW, WH), interpolation=interp).astype(np.float32)
        nl = cv2.resize(nl.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        ign = cv2.resize(ign.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        fx, fy = WW / sw, WH / sh
        tr = lambda b: [(b[0] - x0) * fx, (b[1] - y0) * fy, (b[2] - x0) * fx, (b[3] - y0) * fy]
        objs = [tr(o[:4]) for o in c["objs"]]
        objs = [o for o in objs if o[2] > 0 and o[0] < WW and o[3] > 0 and o[1] < WH]
        pos = []  # (box, kind)
        for p in c["pos"]:
            b = tr(p[:4])
            if b[2] <= 0 or b[0] >= WW or b[3] <= 0 or b[1] >= WH:
                continue
            area = (b[2] - b[0]) * (b[3] - b[1])
            vis = (min(b[2], WW) - max(b[0], 0)) * (min(b[3], WH) - max(b[1], 0))
            if p[4] >= 0 and vis > 0.85 * area and b[0] > -1 and b[1] > -1:
                pos.append((b, p[4]))
            else:
                ign[max(0, int(b[1]) - 3):int(b[3]) + 4, max(0, int(b[0]) - 3):int(b[2]) + 4] = True
        for b, k in pos:  # a real symbol's own ink is not 'unexplained'
            ign[int(b[1]) - 2:int(b[3]) + 3, int(b[0]) - 2:int(b[2]) + 3] = False if False else ign[int(b[1]) - 2:int(b[3]) + 3, int(b[0]) - 2:int(b[2]) + 3]
        paper = float(np.percentile(img, 90))
        win = img
        staffs = []
        for si, (ta, ba) in enumerate(c["staffs"]):
            staffs.append((si, (ta[x0:x0 + sw] - y0) * fy, (ba[x0:x0 + sw] - y0) * fy))
        placed = []   # pasted boxes
        # --- pasted silencios
        n = R.choices([0, 1, 2, 3, 4], [0.12, 0.3, 0.28, 0.18, 0.12])[0]
        tries = 0
        def one(kind, mode, base_x=None, dy_extra=0.0, small=None):
            nonlocal win
            g = R.choice(D.synth) if kind == 4 and D.synth and R.random() < SYNTH_FUSA else R.choice(D.by_kind[kind])
            small = (R.random() < 0.12) if small is None else small
            wg = warp_glyph(g, R, small)
            if wg is None:
                return None
            patch, ink, (gw, gh), sc = wg
            cand = [q for q in staffs if q[1].shape[0] and not np.isnan(q[1]).all()]
            if not cand:
                return None
            si, ta, ba = R.choice(cand)
            for _ in range(6):
                if mode == "near" and objs:
                    o = R.choice(objs); side = R.choice([-1, 1]); gap = R.uniform(-2, 7)
                    cx_ = (o[2] + gap + gw / 2) if side > 0 else (o[0] - gap - gw / 2)
                else:
                    cx_ = base_x if base_x is not None else R.uniform(gw, WW - gw)
                xi = int(min(max(cx_, 0), len(ta) - 1))
                t, b = ta[xi], ba[xi]
                if np.isnan(t) or np.isnan(b):
                    cx_ = R.uniform(gw, WW - gw); continue
                sp = (b - t) / 4.0
                yc = t + ((g["y_top"] + g["y_bot"]) / 2) * sp
                if small:
                    yc += R.uniform(-1, 1) * sp * 1.0
                if mode == "off":
                    yc += R.choice([-1, 1]) * R.uniform(0.6, 1.6) * sp
                elif mode != "two":
                    yc += R.gauss(0, 0.1) * sp
                yc += dy_extra * sp
                pl = place(win, nl, objs, patch, ink, cx_, yc, paper, R)
                if pl is None:
                    continue
                x0_, y0_ = pl
                # also never over a real or pasted box
                bx = [x0_, y0_, x0_ + gw, y0_ + gh]
                if any(bx[0] < q[2] + 1 and bx[2] > q[0] - 1 and bx[1] < q[3] + 1 and bx[3] > q[1] - 1 for q in [p[0] for p in pos] + [pp[0] for pp in placed]):
                    continue
                paste(win, patch, ink, x0_, y0_, paper)
                placed.append((bx, kind))
                return bx
            return None
        for _ in range(n):
            kind = R.choices(range(5), KIND_W)[0]
            r = R.random()
            if r < 0.30:
                one(kind, "near")
            elif r < 0.45:
                one(kind, "off")
            elif r < 0.60:   # several in a row
                b = one(kind, "plain")
                for _ in range(R.randint(1, 2)):
                    if b is None: break
                    gap = R.uniform(1.2, 4) * SP * s
                    b2 = one(R.choices(range(5), KIND_W)[0], "plain", base_x=b[2] + gap + R.uniform(6, 14))
                    b = b2
            elif r < 0.72:   # two voices in one column
                k2 = R.choices(range(5), KIND_W)[0]; bx = R.uniform(40, WW - 60)
                one(kind, "two", base_x=bx, dy_extra=-R.uniform(0.9, 1.7)); one(k2, "two", base_x=bx + R.uniform(-5, 5), dy_extra=R.uniform(0.9, 1.7))
            else:
                one(kind, "plain")
        # --- hard negatives pasted
        for _ in range(R.choices([0, 1, 2, 3, 4], [0.2, 0.25, 0.25, 0.18, 0.12])[0]):
            r = R.random()
            cand = [q for q in staffs if not np.isnan(q[1]).all()]
            if not cand:
                break
            si, ta, ba = R.choice(cand)
            if r < 0.3 and D.signs:
                g = R.choice(D.signs).astype(np.float32); sc = R.uniform(0.9, 1.1)
                g = cv2.resize(g, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR); ink = g < 170
            elif r < 0.55 and D.patches:   # a text or a digit of another crop
                g, ink = R.choice(D.patches); g = g.copy(); g[~ink] = 255; ink = ink & (g < 170)
            elif r < 0.78:
                h_ = int(R.uniform(1.5, 4.5) * SP); w_ = R.randint(5, 10); g, ink = thick_bar(R, h_, w_)
            else:
                g, ink = slur_piece(R)
            if ink.sum() < 10: continue
            for _ in range(4):
                cx_ = R.uniform(g.shape[1], WW - g.shape[1]); xi = int(min(max(cx_, 0), len(ta) - 1)); t, b = ta[xi], ba[xi]
                if np.isnan(t): continue
                cy_ = t + R.uniform(-1.0, 5.0) * (b - t) / 4
                pl = place(win, nl, objs, g, ink, cx_, cy_, paper, R, tol=0.1)
                if pl is None: continue
                if any(pl[0] < q[0][2] + 2 and pl[0] + ink.shape[1] > q[0][0] - 2 and pl[1] < q[0][3] + 2 and pl[1] + ink.shape[0] > q[0][1] - 2 for q in placed): continue
                paste(win, g, ink, pl[0], pl[1], paper); break
        win = np.clip(win, 0, 255)
        # --- damage
        r = R.random()
        if r < 0.25: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.4, 1.1))
        if R.random() < 0.15:
            f = R.uniform(0.4, 0.75); win = cv2.resize(cv2.resize(win, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (WW, WH), interpolation=R.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
        if R.random() < 0.18:   # a bold scan: the ink gets thicker (the held-out PDFs of thick prints read sharps and clefs as rests)
            win = cv2.erode(win, np.ones((3, 3), np.uint8) if R.random() < 0.5 else np.ones((2, 2), np.uint8))
        if R.random() < 0.3:
            a_ = R.uniform(0.6, 1.0); win = 255 - (255 - win) * a_
        if R.random() < 0.2: win = win + np.random.default_rng(R.randrange(1 << 30)).normal(0, R.uniform(2, 10), win.shape)
        if R.random() < 0.08: win = np.where(win < R.uniform(110, 170), 0, 255)
        win = np.clip(win, 0, 255).astype(np.uint8)
        allpos = [(b, k) for b, k in pos] + placed
        return win, allpos, ign


def targets(allpos, ign, H=WH, W=WW):
    """heat (5,H/4,W/4) gaussians, reg (4,..) in staff spaces, regmask, weight (1,.. ) zero on ignored cells"""
    h, w = H // STRIDE, W // STRIDE
    heat = np.zeros((5, h, w), np.float32); reg = np.zeros((4, h, w), np.float32); rm = np.zeros((h, w), np.float32)
    ys, xs = (np.arange(h) * STRIDE + (STRIDE - 1) / 2.0)[:, None], (np.arange(w) * STRIDE + (STRIDE - 1) / 2.0)[None, :]
    wgt = 1.0 - cv2.resize(ign.astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32).clip(0, 1) * 1.0
    wgt = (wgt > 0.999).astype(np.float32)   # a cell is ignored when any ignored pixel lies in it
    for b, k in allpos:
        bx0, by0, bx1, by1 = b; cxp, cyp = (bx0 + bx1) / 2, (by0 + by1) / 2
        bw, bh = bx1 - bx0, by1 - by0
        sx, sy = max(1.0, bw / STRIDE / 5.0), max(1.0, bh / STRIDE / 5.0)
        g = np.exp(-(((xs - cxp) / STRIDE / sx) ** 2 + ((ys - cyp) / STRIDE / sy) ** 2) / 2.0)
        ci, cj = int(min(h - 1, max(0, cyp // STRIDE))), int(min(w - 1, max(0, cxp // STRIDE)))
        g[ci, cj] = 1.0
        heat[k] = np.maximum(heat[k], g)
        sel = g > 0.45
        reg[0][sel] = ((xs - bx0) / SP)[np.broadcast_to(sel, sel.shape)] if False else np.broadcast_to((xs - bx0) / SP, sel.shape)[sel]
        reg[1][sel] = np.broadcast_to((ys - by0) / SP, sel.shape)[sel]
        reg[2][sel] = np.broadcast_to((bx1 - xs) / SP, sel.shape)[sel]
        reg[3][sel] = np.broadcast_to((by1 - ys) / SP, sel.shape)[sel]
        rm[sel] = np.maximum(rm[sel], g[sel])
        wgt[sel] = 1.0   # a positive's own cells are never ignored
    return heat, reg, rm, wgt


if __name__ == "__main__":
    D = Data(); print(len(D.crops), len(D.glyphs), len(D.signs), len(D.pos_index))
    R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    import time; t = time.time(); cells = []
    for i in range(24):
        win, ap, ign = Gen(D)(R)
        heat, reg, rm, wgt = targets(ap, ign)
        c = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR)
        ov = cv2.resize((ign.astype(np.uint8)), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        c[ov] = (c[ov] * 0.7 + np.array([0, 90, 0])).astype(np.uint8)
        for b, k in ap:
            cv2.rectangle(c, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 0, 220), 1); cv2.putText(c, str(k), (int(b[0]), int(b[1]) - 2), 0, 0.45, (200, 0, 0), 1)
        cells.append(cv2.copyMakeBorder(c, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
    print((time.time() - t) / 24)
    cv2.imwrite("/mnt/ssd2/aimpromptu/ocr/models/det/silencios/gen.png", np.vstack([np.hstack(cells[i:i + 3]) for i in range(0, 24, 3)]))
