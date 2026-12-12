"""The training examples of the Alteraciones detector.

A random window of a TRAIN crop (granular page groups of ``train`` only; the cache of ``prep.py``). The final boxes of the alteraciones of notes (5 kinds) are the positives, the armaduras' signs and the
claves are classes of their own, the signs the records hold but the segmenter was not sure of and the ink that nothing known explains are ``ignore`` (weight 0), the rest is background.
On top of that, CLEAN REAL glyphs (train crops only) are pasted as CONSTRUCTS whose boxes are known by construction: a sign before a note (also after a bar line or a clave, small, between parentheses,
on ledger lines far above and below the pentagrama), DENSE acordes of 2 to 5 notes whose signs are staggered and touch one another, the heads, a stem or a slur, signs before the notes of a grupo with
a beam, and rare kinds (doble sostenido, doble bemol: also two bemoles pressed together) often enough. Negatives: armaduras (their own classes), claves, silencios (a negra looks like a becuadro), text,
trinos and fingering digits. Run it to see 24 examples (``/mnt/ssd2/aimpromptu/ocr/models/det/alteraciones/gen.png``)."""
from __future__ import annotations
import glob, pickle, random, sys
from pathlib import Path
import cv2, numpy as np
from ..claves.data import warp_glyph, unpack
from ..claves.rules import POS

cv2.setNumThreads(1)
SP = 24.0
CACHE = Path("/mnt/ssd2/aimpromptu/ocr/models/det/alteraciones/cache")
CLAVES_CACHE = Path("/mnt/ssd2/aimpromptu/ocr/models/det/claves/cache")
WW, WH = 512, 384
STRIDE = 4
NCH = 10
KINDS = ("sostenido", "bemol", "becuadro", "doble-sostenido", "doble-bemol")
CH = {k: i for i, k in enumerate(KINDS)}
CH_ARM = {"sostenido": 5, "bemol": 6, "becuadro": 7}
ANCHOR = {"sostenido": 0.51, "bemol": 0.7225, "becuadro": 0.5025, "doble-sostenido": 0.46, "doble-bemol": 0.698}   # where the head's height lies in the sign's box (fitted on the train truth: ``rules.ANCHOR``)
KIND_W = {"sostenido": 0.24, "bemol": 0.2, "becuadro": 0.25, "doble-sostenido": 0.17, "doble-bemol": 0.14}   # kind of a pasted sign
CW, CH_ = 340, 520   # a construct's canvas
YB = 380             # y of the bottom line of the staff on the canvas (place 0)


class Data:
    def __init__(self, hold_pdfs=(), limit=None):
        pdf = lambda cid: cid.split("__p0")[0]
        self.crops = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(str(CACHE / "*.pkl"))) if not f.endswith("glyphs.pkl")][:limit]
        self.crops = [c for c in self.crops if pdf(c["cid"]) not in hold_pdfs]
        g = pickle.load(open(CACHE / "glyphs.pkl", "rb")); gc = pickle.load(open(CLAVES_CACHE / "glyphs.pkl", "rb"))
        keep = lambda L: [x for x in L if pdf(x["cid"]) not in hold_pdfs]
        self.alts = {k: keep([x for x in g["alts"] if x["kind"] == k]) for k in KINDS}
        self.sil = keep(g["sil"]); self.txt = keep(g["txt"])
        self.signs = {k: keep([x for x in gc["signs"] if x["kind"] == k]) for k in ("sostenido", "bemol")}   # the signs of the armaduras (sp pool of sostenido and bemol too)
        self.clefs = keep(gc["clefs"]); self.clef_by = {0: [x for x in self.clefs if x["cls"] == 0], 1: [x for x in self.clefs if x["cls"] == 1]}
        self.dy = gc["dy_median"]; self.gap = {k: float(np.median([x["start"] / x["n"] for x in keep(gc["signs"]) if x["kind"] == k and x["n"] >= 1])) for k in ("sostenido", "bemol")}
        self.pos_index = [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["pos"]) if p[4] < 5]
        self.neg_index = [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["pos"]) if p[4] >= 5]
        w = np.array([4.0 if self.crops[i]["pos"][j][4] >= 3 else 1.0 for i, j in self.pos_index]); self.pos_w = w / w.sum()   # the rare kinds more often


# ------------------------------------------------------------------------------------------------ constructs on a canvas
class Cv:
    """a canvas of one construct: grey 255 where nothing is, the ink mask, and the boxes (x0, y0, x1, y1, channel) of its signs"""
    def __init__(self):
        self.img = np.full((CH_, CW), 255.0, np.float32); self.ink = np.zeros((CH_, CW), bool); self.boxes = []; self.sp = SP

    def y(self, p):
        return YB - p * self.sp / 2.0

    def blit(self, patch, ink, x, y, paper=255.0):
        h, w = ink.shape
        if x < 0 or y < 0 or x + w > CW or y + h > CH_: return False
        sub = self.img[y:y + h, x:x + w]; v = np.clip(patch * paper / 255.0, 0, 255); sub[ink] = np.minimum(sub[ink], v[ink]); self.ink[y:y + h, x:x + w] |= ink
        return True

    def draw(self, fn, val=22.0):
        m = np.zeros((CH_, CW), np.uint8); fn(m); mk = m > 100
        self.img[mk] = np.minimum(self.img[mk], val); self.ink |= mk

    def line(self, x0, y0, x1, y1, th=3):
        self.draw(lambda m: cv2.line(m, (int(x0), int(y0)), (int(x1), int(y1)), 255, th))


def pick_sign(R, D, kind, scale, arm=False):
    """a real glyph of ``kind`` warped: (patch, ink, (w, h)) or None. A doble bemol is often made of two real bemoles pressed together (the real ones are 7)."""
    if kind == "doble-bemol" and (not D.alts[kind] or R.random() < 0.55):
        pool = D.alts["bemol"] + D.signs["bemol"]
        if not pool: return None
        g = R.choice(pool); a = warp_glyph(g, R, scale)
        if a is None: return None
        p, k, (w, h) = a; ov = int(R.uniform(0.2, 0.4) * w); W2 = 2 * w - ov
        P = np.full((h, W2), 255.0, np.float32); K = np.zeros((h, W2), bool); P[:, :w] = p; K[:, :w] = k
        sh = R.randint(-1, 1); q = np.roll(p, sh, 0); kk = np.roll(k, sh, 0)
        P[:, w - ov:] = np.where(kk, np.minimum(P[:, w - ov:], q), P[:, w - ov:]); K[:, w - ov:] |= kk
        return P, K, (W2, h)
    pool = list(D.alts[kind]) + (D.signs.get(kind, []) if kind in D.signs and R.random() < 0.3 else [])
    if not pool: return None
    return warp_glyph(R.choice(pool), R, scale)


def put_sign(cv, R, D, kind, p, x, scale, chan=None, register=True, dy_px=0):
    """pastes a sign of ``kind`` whose anchor stands at place ``p`` and whose left edge is at ``x``; -> its box or None"""
    a = pick_sign(R, D, kind, scale)
    if a is None: return None
    patch, ink, (gw, gh) = a
    yy = int(round(cv.y(p) - ANCHOR[kind] * gh + dy_px)); xx = int(round(x))
    if not cv.blit(patch, ink, xx, yy): return None
    bx = [xx, yy, xx + gw, yy + gh]
    if register: cv.boxes.append((*bx, CH[kind] if chan is None else chan))
    return bx


def ledger(cv, p, x0, x1, th=3):
    """ledger lines from the staff's edge to the note at place ``p`` (even places beyond the staff: 0 is the bottom line, 8 the top one)"""
    if p <= -2:
        for q in range(-2, int(p) - 1, -2): cv.line(x0, cv.y(q), x1, cv.y(q), th)
    if p >= 10:
        for q in range(10, int(p) + 1, 2): cv.line(x0, cv.y(q), x1, cv.y(q), th)


def head(cv, R, x, p, up, scale=1.0, hollow=False, stem=True, stem_len=3.3):
    """a drawn note head with its stem; x = left edge. -> head box"""
    yc = cv.y(p); rx, ry = int(14 * scale), int(10 * scale); cx = int(x + rx)
    def f(m):
        cv2.ellipse(m, (cx, int(yc)), (rx, ry), -20, 0, 360, 255, -1, cv2.LINE_AA)
    cv.draw(f)
    if hollow:
        m = np.zeros((CH_, CW), np.uint8); cv2.ellipse(m, (cx, int(yc)), (max(2, rx - 5), max(2, ry - 4)), -20, 0, 360, 255, -1); k = m > 100
        cv.img[k] = 255.0; cv.ink[k] = False
    if stem:
        sx = int(cx + (rx - 1 if up else -rx + 1)); L = int(stem_len * cv.sp * scale)
        cv.line(sx, yc, sx, yc - L if up else yc + L, R.choice([2, 3]))
    return [x, yc - ry, x + 2 * rx, yc + ry]


def c_single(R, D, cv, far=False, after=None):
    """one sign before a note: also small, in parentheses, after a bar line or a clave, on ledger lines far from the staff"""
    kind = R.choices(KINDS, [KIND_W[k] for k in KINDS])[0]; small = R.random() < 0.12; sc = R.uniform(0.62, 0.8) if small else R.uniform(0.95, 1.05)
    p = R.choice(list(range(-10, -2)) + list(range(11, 19))) if far else R.randint(-3, 11)
    x = 70 if after is None else after
    if after is None and R.random() < 0.35:   # a bar line (sometimes a double one) just before
        cv.line(x - R.uniform(6, 14), cv.y(0), x - R.uniform(6, 14), cv.y(8), R.choice([2, 3, 4])) if False else None
        bx = x - R.uniform(8, 16); cv.line(bx, cv.y(8) - 1, bx, cv.y(0) + 1, R.choice([2, 3, 4]))
        if R.random() < 0.15: cv.line(bx + 7, cv.y(8) - 1, bx + 7, cv.y(0) + 1, 2)
    box = put_sign(cv, R, D, kind, p, x, sc)
    if box is None: return False
    if R.random() < 0.06:   # in parentheses (outside the box)
        h = box[3] - box[1]; cy = (box[1] + box[3]) / 2
        cv.draw(lambda m: cv2.ellipse(m, (int(box[0] - 3 + 8), int(cy)), (8, int(h * 0.55)), 0, 120, 240, 255, 2))
        cv.draw(lambda m: cv2.ellipse(m, (int(box[2] + 3 - 8), int(cy)), (8, int(h * 0.55)), 0, -60, 60, 255, 2))
        box[2] += 0
    hx = box[2] + R.uniform(-3, 14) + (10 if R.random() < 0.06 else 0)
    ledger(cv, p, hx - 8, hx + 38, 3)
    if R.random() < 0.9: head(cv, R, hx, p, p < 4 if R.random() < 0.85 else R.random() < 0.5, scale=0.7 if small else 1.0, hollow=R.random() < 0.15)
    return True


def c_chord(R, D, cv):
    """a dense acorde: 2 to 5 heads, a sign for most of them, staggered to the left (zigzag columns) and touching one another and the heads"""
    n = R.choices([2, 3, 4, 5], [0.35, 0.3, 0.22, 0.13])[0]; p = R.randint(-2, 7 - min(6, n)); places = []
    for _ in range(n):
        places.append(p); p += R.choice([1, 2, 2, 3, 3, 4])
    kinds = [R.choices(KINDS, [KIND_W[k] for k in KINDS])[0] if R.random() < 0.7 else None for _ in places]
    if sum(k is not None for k in kinds) < 2: kinds[0] = "sostenido"; kinds[-1] = R.choice(["bemol", "becuadro"])
    ordv = list(range(n)); R.shuffle(ordv) if R.random() < 0.3 else None
    ordv = sorted(range(n), key=lambda i: -places[i]) if R.random() < 0.7 else sorted(range(n), key=lambda i: places[i]); cols = {}; boxes = []
    sc = R.uniform(0.95, 1.05); xh = 200.0; xs = []
    ncol = R.choice([2, 3, 3, 4]); small_chord = False
    for r_, i in enumerate(ordv):
        if kinds[i] is None: continue
        col = (r_ % ncol) if R.random() < 0.85 else R.randrange(ncol)
        # the sign's right edge sits against the previous column's left edge (touching or overlapping by a few px)
        xs.append((i, col))
    gx = {}
    for i, col in xs:
        a = pick_sign(R, D, kinds[i], sc)
        if a is None: continue
        w = a[2][0]; x_r = xh - 4 - R.uniform(-1, 6) - sum(gx.get(c, 22) for c in range(col)) - col * R.uniform(-5, 3)
        gx[col] = max(gx.get(col, 0), w)
        bx = put_sign(cv, R, D, kinds[i], places[i], x_r - w, sc)
        if bx is not None: boxes.append(bx)
    if len(boxes) < 2: return False
    up = R.random() < 0.5; xr = max(b[2] for b in boxes) + R.uniform(-2, 10)
    for k, i in enumerate(range(n)):   # the heads: seconds are displaced to the other side of the stem
        off = 28 if (i > 0 and places[i] - places[i - 1] == 1 and (i % 2)) else 0
        head(cv, R, xr + off if False else xh + off, places[i], up, stem=False, hollow=R.random() < 0.1)
        ledger(cv, places[i], xh - 8, xh + 38, 3)
    sx = int(xh + (27 if up else 1)); cv.line(sx, cv.y(places[0]), sx, cv.y(places[-1]) - 3.3 * cv.sp if up else cv.y(places[-1]) + 3.3 * cv.sp, 3) if False else None
    ytop, ybot = cv.y(max(places)), cv.y(min(places))
    sx = int(xh + (27 if up else 1)); cv.line(sx, ybot, sx, ytop - 3.2 * cv.sp if up else ytop, 3) if up else cv.line(sx, ybot + 3.2 * cv.sp, sx, ytop, 3)
    if R.random() < 0.25:   # a slur or a tie crossing the signs
        y0 = int(min(b[1] for b in boxes) + R.uniform(0.2, 0.7) * (max(b[3] for b in boxes) - min(b[1] for b in boxes))); x0 = min(b[0] for b in boxes) - 8
        cv.draw(lambda m: cv2.ellipse(m, (int(x0 + 50), y0), (60, 14), 0, 190, 350, 255, 2))
    return True


def c_group(R, D, cv):
    """a grupo: 2 to 4 notes joined by a beam; signs stand before some heads (the beam and the stems pass near them)"""
    n = R.randint(2, 4); up = R.random() < 0.5; x = 60.0; p = R.randint(0, 6); hs = []; boxes = []; plain = R.random() < 0.25   # a grupo with no sign at all: beams, stems and heads are the negatives
    for i in range(n):
        kind = None if plain else (R.choices(KINDS, [KIND_W[k] for k in KINDS])[0] if (R.random() < 0.55 or (i == 0 and R.random() < 0.8)) else None)
        if kind:
            bx = put_sign(cv, R, D, kind, p, x, R.uniform(0.95, 1.05))
            if bx is None: return False
            boxes.append(bx); x = bx[2] + R.uniform(-2, 10)
        hb = head(cv, R, x, p, up, stem=False); hs.append((x, p)); x += R.uniform(48, 80); p = int(np.clip(p + R.randint(-3, 3), -2, 10))
    if not boxes and not plain: return False
    L = 3.3 * cv.sp; sxs = [(hx + (27 if up else 1), cv.y(pp)) for hx, pp in hs]; top = (min if up else max)((sy - L if up else sy + L) for _, sy in sxs)
    for sx, sy in sxs: cv.line(sx, sy, sx, top, 3)
    th = R.randint(7, 10); y1 = top
    for lv in range(R.choice([1, 1, 2])):
        yy = y1 + (lv * (th + 4) * (1 if up else -1)); cv.draw(lambda m: cv2.line(m, (int(sxs[0][0]), int(yy)), (int(sxs[-1][0]), int(yy)), 255, th))
    return True


def c_arm(R, D, cv, key_note=True):
    """a clef then an armadura (own classes) and often a note with its own alteracion right after it"""
    kind = R.choice(["sostenido", "bemol"]); n = R.choices(range(1, 8), [3, 3, 3, 3, 2.5, 2, 1.5])[0]; clef = R.choice(["treble", "bass"]); x = 40.0
    if R.random() < 0.6:
        pool = D.clef_by[0 if clef == "treble" else 1]
        if pool:
            g = R.choice(pool); wg = warp_glyph(g, R, 1.0)
            if wg is not None:
                patch, ink, (gw, gh) = wg; yy = int(cv.y(8) + g["y_top"] * cv.sp)
                if cv.blit(patch, ink, int(x), yy): cv.boxes.append((x, yy, x + gw, yy + gh, 8 if clef == "treble" else 9)); x += gw + R.uniform(6, 20)
    sc = R.uniform(0.95, 1.05); last = x
    mode = R.choices(["key", "nat", "change"], [0.7, 0.1, 0.2])[0]
    if mode in ("nat", "change"):
        oldk = R.choice(["sostenido", "bemol"]); m = R.randint(1, 7)
        for q in range(m):
            bx = put_sign(cv, R, D, "becuadro", POS[(clef, oldk)][q], x, sc, chan=7)
            if bx is None: return False
            x = bx[0] + D.gap[oldk] * sc * R.uniform(0.92, 1.08); last = bx[2]
        if mode == "nat": n = 0
    for q in range(n):
        bx = put_sign(cv, R, D, kind, POS[(clef, kind)][q], x, sc, chan=CH_ARM[kind])
        if bx is None: break
        x = bx[0] + D.gap[kind] * sc * R.uniform(0.92, 1.08); last = bx[2]
    if key_note and R.random() < 0.5: c_single(R, D, cv, after=last + R.uniform(14, 60))
    return len(cv.boxes) > 0


def c_clef_sign(R, D, cv):
    """a small clave (or a big one) and then a note with its sign right after it"""
    cls = R.choice([0, 1]); pool = D.clef_by[cls]
    if not pool: return False
    g = R.choice(pool); sc = R.uniform(0.6, 1.02) if R.random() < 0.5 else 1.0; wg = warp_glyph(g, R, sc)
    if wg is None: return False
    patch, ink, (gw, gh) = wg; yt = cv.y(8) + (g["y_top"] + (0 if sc == 1.0 else (g["y_bot"] - g["y_top"]) * (1 - sc) / 2)) * cv.sp; x = 50
    if not cv.blit(patch, ink, x, int(yt)): return False
    cv.boxes.append((x, int(yt), x + gw, int(yt) + gh, 8 if cls == 0 else 9))
    return c_single(R, D, cv, after=x + gw + R.uniform(4, 22))


def c_rest(R, D, cv):
    if not D.sil: return False
    g = R.choice(D.sil); wg = warp_glyph(g, R, 1.0)
    if wg is None: return False
    patch, ink, (gw, gh) = wg; kind = g["kind"]
    cy = cv.y(4) + R.uniform(-1.5, 1.5) * cv.sp if kind != "redonda-o-blanca" else cv.y(R.choice([2, 6]))
    cv.blit(patch, ink, 80, int(cy - gh / 2)); 
    if R.random() < 0.5: head(cv, R, 80 + gw + R.uniform(10, 30), R.randint(0, 8), R.random() < 0.5)
    return True


def c_text(R, D, cv):
    if not D.txt: return False
    for _ in range(R.choice([1, 1, 2])):
        g = R.choice(D.txt); wg = warp_glyph(g, R, 1.0)
        if wg is None: return False
        patch, ink, (gw, gh) = wg; cy = cv.y(R.choice([R.uniform(-9, -2.5), R.uniform(10.5, 18), R.uniform(0, 8)])); x = int(R.uniform(40, 200))
        cv.blit(patch, ink, x, int(cy - gh / 2))
    return True


# ------------------------------------------------------------------------------------------------ the window
class Gen:
    def __init__(self, D: Data):
        self.D = D

    def __call__(self, R: random.Random):
        D = self.D
        s = R.uniform(0.92, 1.08); sw, sh = int(WW / s), int(WH / s); r0 = R.random()
        if r0 < 0.42 and D.pos_index:
            k = np.random.default_rng(R.randrange(1 << 30)).choice(len(D.pos_index), p=D.pos_w); i, j = D.pos_index[k]; c = D.crops[i]; p = c["pos"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.45, 0.45) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.45, 0.45) * sh
        elif r0 < 0.55 and D.neg_index:
            i, j = R.choice(D.neg_index); c = D.crops[i]; p = c["pos"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.45, 0.45) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.45, 0.45) * sh
        else:
            c = R.choice(D.crops); si = R.randrange(len(c["staffs"])); ta, ba = c["staffs"][si][0], c["staffs"][si][4]
            x = R.choice([R.uniform(0, c["W"]), R.uniform(0, 0.4 * sw)]); xi = int(min(max(x, 0), c["W"] - 1)); t, b = ta[xi], ba[xi]
            if np.isnan(t): t, b = np.nanmin(ta), np.nanmax(ba)
            cx, cy = x, (t + b) / 2 + R.uniform(-0.6, 0.6) * sh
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
        pos = []
        for p in c["pos"]:
            b = tr(p[:4])
            if b[2] <= 0 or b[0] >= WW or b[3] <= 0 or b[1] >= WH: continue
            area = (b[2] - b[0]) * (b[3] - b[1]); vis = (min(b[2], WW) - max(b[0], 0)) * (min(b[3], WH) - max(b[1], 0))
            if vis > 0.85 * area: pos.append((b, p[4]))
            else: ign[max(0, int(b[1]) - 3):int(b[3]) + 4, max(0, int(b[0]) - 3):int(b[2]) + 4] = True
        paper = float(np.percentile(win, 90)); staffs = []
        for si, cols in enumerate(c["staffs"]):
            ta, ba = (cols[0][x0:x0 + sw] - y0) * fy, (cols[4][x0:x0 + sw] - y0) * fy
            if len(ta) < sw: ta = np.pad(ta, (0, sw - len(ta)), constant_values=np.nan); ba = np.pad(ba, (0, sw - len(ba)), constant_values=np.nan)
            ta = cv2.resize(ta[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0]; ba = cv2.resize(ba[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0]
            if np.isnan(ta).all(): continue
            staffs.append((c["clefs"][si], ta, ba))
        placed = []
        # constructs pasted on free places of the window (the real ink there is untouched): the construct is drawn on its own canvas and pasted where nothing else is
        plan = [(c_single, 0.9, False), (c_single, 0.5, True), (c_chord, 0.9, False), (c_group, 0.45, False), (c_arm, 0.45, False), (c_clef_sign, 0.3, False), (c_rest, 0.5, False), (c_text, 0.4, False)]
        occ = nl.copy()
        for fn, rate, far in plan:
            for _ in range(R.choices([0, 1, 2], [1 - rate, rate * 0.7, rate * 0.3])[0] if rate < 1 else 1):
                if not staffs: break
                clef, ta, ba = R.choice(staffs); xc = int(R.uniform(60, WW - 160)); t, b = ta[xc], ba[xc]
                if np.isnan(t) or np.isnan(b): continue
                cv = Cv(); cv.sp = (b - t) / 4.0; ok = fn(R, D, cv, far) if fn is c_single and far else fn(R, D, cv)
                if not ok or not cv.ink.any(): continue
                ys, xs = np.nonzero(cv.ink); cx0, cx1, cy0, cy1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
                if cx1 - cx0 > WW - 40: continue
                dyoff = int(round(b - YB)); tries = 0; ox = None
                while tries < 8:
                    cand = int(R.uniform(10, WW - (cx1 - cx0) - 10)) - cx0; tries += 1
                    X0, X1, Y0, Y1 = cand + cx0, cand + cx1, dyoff + cy0, dyoff + cy1
                    if X0 < 4 or X1 > WW - 4 or Y0 < 2 or Y1 > WH - 2: continue
                    reg = occ[Y0 - 3:Y1 + 3, X0 - 3:X1 + 3]; sub = cv.ink[cy0 - 3 if cy0 >= 3 else 0:cy1 + 3, max(0, cx0 - 3):cx1 + 3]
                    if reg[3 if cy0 >= 3 else 0:, :].shape == (0,):
                        continue
                    if not occ[Y0:Y1, X0:X1][cv.ink[cy0:cy1, cx0:cx1]].any() and not (cv2.dilate(occ[Y0:Y1, X0:X1].astype(np.uint8), np.ones((3, 3), np.uint8)) & cv.ink[cy0:cy1, cx0:cx1]).any():
                        ox = cand; break
                if ox is None: continue
                # compose: min of the grey, the ink mask into nl
                gy0, gx0 = dyoff, ox
                ys0, ys1 = max(0, -gy0), min(CH_, WH - gy0); xs0, xs1 = max(0, -gx0), min(CW, WW - gx0)
                sg = cv.img[ys0:ys1, xs0:xs1]; mk = cv.ink[ys0:ys1, xs0:xs1]; dst = win[gy0 + ys0:gy0 + ys1, gx0 + xs0:gx0 + xs1]
                dst[mk] = np.minimum(dst[mk], np.clip(sg[mk] * paper / 255.0, 0, 255)); nl[gy0 + ys0:gy0 + ys1, gx0 + xs0:gx0 + xs1] |= mk; occ[gy0 + ys0:gy0 + ys1, gx0 + xs0:gx0 + xs1] |= mk
                ign[gy0 + ys0:gy0 + ys1, gx0 + xs0:gx0 + xs1] &= ~cv2.dilate(mk.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
                for bx in cv.boxes:
                    placed.append(([bx[0] + gx0, bx[1] + gy0, bx[2] + gx0, bx[3] + gy0], bx[4]))
        pos += placed
        win = np.clip(win, 0, 255)
        # --- damage
        if R.random() < 0.3: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.4, 1.5))
        if R.random() < 0.15:
            f = R.uniform(0.4, 0.75); win = cv2.resize(cv2.resize(win, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (WW, WH), interpolation=R.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
        r = R.random()
        if r < 0.28: win = cv2.erode(win, np.ones((3, 3), np.uint8) if R.random() < 0.5 else np.ones((2, 2), np.uint8))   # a bold scan
        elif r < 0.36: win = cv2.dilate(win, np.ones((2, 2), np.uint8))
        if R.random() < 0.3: a_ = R.uniform(0.6, 1.0); win = 255 - (255 - win) * a_
        if R.random() < 0.2: win = win + np.random.default_rng(R.randrange(1 << 30)).normal(0, R.uniform(2, 10), win.shape)
        if R.random() < 0.1:
            ys, xs = np.nonzero(win < 120)
            for _ in range(R.randint(20, 120) if len(ys) else 0):
                k = R.randrange(len(ys)); cv2.circle(win, (int(xs[k]), int(ys[k])), R.randint(1, 2), 255, -1)
        if R.random() < 0.08: win = np.where(win < R.uniform(110, 170), 0, 255)
        return np.clip(win, 0, 255).astype(np.uint8), pos, ign


def targets(pos, ign, H=WH, W=WW):
    """heat (10,H/4,W/4) gaussians, reg (4,..) in staff spaces, regmask, weight (zero on ignored cells)"""
    h, w = H // STRIDE, W // STRIDE
    heat = np.zeros((NCH, h, w), np.float32); reg = np.zeros((4, h, w), np.float32); rm = np.zeros((h, w), np.float32)
    ys, xs = (np.arange(h) * STRIDE + (STRIDE - 1) / 2.0)[:, None], (np.arange(w) * STRIDE + (STRIDE - 1) / 2.0)[None, :]
    wgt = 1.0 - cv2.resize(ign.astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32).clip(0, 1)
    wgt = (wgt > 0.999).astype(np.float32)
    for b, k in pos:
        bx0, by0, bx1, by1 = b; cxp, cyp = (bx0 + bx1) / 2, (by0 + by1) / 2; bw, bh = bx1 - bx0, by1 - by0
        if bw < 3 or bh < 3: continue
        sx, sy = max(1.0, bw / STRIDE / 5.0), max(1.0, bh / STRIDE / 5.0)
        g = np.exp(-(((xs - cxp) / STRIDE / sx) ** 2 + ((ys - cyp) / STRIDE / sy) ** 2) / 2.0)
        ci, cj = int(min(h - 1, max(0, cyp // STRIDE))), int(min(w - 1, max(0, cxp // STRIDE))); g[ci, cj] = 1.0
        heat[k] = np.maximum(heat[k], g)
        sel = g > 0.45
        reg[0][sel] = np.broadcast_to((xs - bx0) / SP, sel.shape)[sel]; reg[1][sel] = np.broadcast_to((ys - by0) / SP, sel.shape)[sel]
        reg[2][sel] = np.broadcast_to((bx1 - xs) / SP, sel.shape)[sel]; reg[3][sel] = np.broadcast_to((by1 - ys) / SP, sel.shape)[sel]
        rm[sel] = np.maximum(rm[sel], g[sel])
        wgt[g > 0.45] = 1.0
    return heat, reg, rm, wgt


if __name__ == "__main__":
    D = Data(); print(len(D.crops), {k: len(v) for k, v in D.alts.items()}, len(D.sil), len(D.txt), len(D.signs["sostenido"]), D.gap)
    R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    import time; t = time.time(); cells = []
    names = ["#", "b", "n", "x", "bb", "A#", "Ab", "An", "sol", "fa"]; colors = [(200, 0, 0), (0, 160, 0), (160, 0, 160), (0, 120, 220), (0, 0, 220), (150, 100, 100), (100, 150, 100), (150, 100, 150), (0, 0, 120), (0, 60, 120)]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    for i in range(n):
        win, ap, ign = Gen(D)(R)
        c = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR); c[ign] = (c[ign] * 0.8 + np.array([0, 50, 0])).astype(np.uint8)
        for b, k in ap:
            cv2.rectangle(c, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), colors[k], 1); cv2.putText(c, names[k], (int(b[0]), int(b[1]) - 2), 0, 0.45, colors[k], 1)
        cells.append(cv2.copyMakeBorder(c, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
    print((time.time() - t) / n)
    cv2.imwrite("/mnt/ssd2/aimpromptu/ocr/models/det/alteraciones/gen.png", np.vstack([np.hstack(cells[i:i + 2]) for i in range(0, n - 1, 2)]))
