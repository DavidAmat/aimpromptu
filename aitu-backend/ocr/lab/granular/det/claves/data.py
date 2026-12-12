"""The training examples of the Claves and Armadura detector.

A random window of a TRAIN crop (granular page groups of ``train`` only; the cache of ``prep.py``). The real clefs and signs of armaduras with a final box in it are positives; the
alteraciones of notes (confirmed by the truth) are the auxiliary class 5; ink near a pentagrama that nothing known explains is ``ignore`` (weight 0); the rest is background.
On top of that, CLEAN REAL glyphs are pasted on free places of the staffs of the window, their boxes known by construction: clefs (also small ones, as in the middle of a línea),
armaduras of 1 to 7 signs at the standard places of the staff's clef (alone, after a pasted clef, after a bar), changes with becuadros (becuadros then the new signs, and
becuadros alone: the real data holds 8 of them), and the HARD cases: a note (a drawn head and stem) with its own alteración right after an armadura, or alone.
Run it to see 24 examples (``/mnt/ssd2/aimpromptu/ocr/models/det/claves/gen.png``)."""
from __future__ import annotations
import glob, pickle, random, sys
from pathlib import Path
import cv2, numpy as np
from .rules import POS

cv2.setNumThreads(1)
SP = 24.0
CACHE = Path("/mnt/ssd2/aimpromptu/ocr/models/det/claves/cache")
WW, WH = 512, 384
STRIDE = 4
NCH = 6
CH = {"sostenido": 2, "bemol": 3, "becuadro": 4}


def unpack(a, W):
    return np.unpackbits(a, axis=1)[:, :W].astype(bool)


class Data:
    def __init__(self, hold_pdfs=(), limit=None):
        pdf = lambda cid: cid.split("__p0")[0]
        self.crops = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(str(CACHE / "*.pkl"))) if not f.endswith("glyphs.pkl")][:limit]
        self.crops = [c for c in self.crops if pdf(c["cid"]) not in hold_pdfs]
        g = pickle.load(open(CACHE / "glyphs.pkl", "rb"))
        keep = lambda L: [x for x in L if pdf(x["cid"]) not in hold_pdfs]
        self.clefs = keep(g["clefs"]); self.signs = keep(g["signs"]); self.alts = keep(g["alts"]); self.dy = g["dy_median"]
        self.clef_by = {0: [x for x in self.clefs if x["cls"] == 0], 1: [x for x in self.clefs if x["cls"] == 1]}
        self.sign_by = {k: [x for x in self.signs if x["kind"] == k] for k in ("sostenido", "bemol")}
        self.alt_by = {k: [x for x in self.alts if x["kind"] == k] for k in ("sostenido", "bemol", "becuadro")}
        self.gap = {k: float(np.median([x["start"] / x["n"] for x in v if x["n"] >= 1])) for k, v in self.sign_by.items()}
        self.pos_index = [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["pos"])]
        self.aux_index = [(i, j) for i, c in enumerate(self.crops) for j, p in enumerate(c["aux"])]


SQUEEZE = 0.35   # how often a window gets a clave squeezed between notes


def warp_glyph(g, R, scale=1.0):
    """-> (patch grey float 0..255 paper-normalised, ink mask bool, (w, h)) of a real glyph, scaled and slightly sheared"""
    img = g["img"].astype(np.float32); m = g["mask"].astype(np.uint8)
    bg = max(150, g["bg"]); img = np.clip(img * 255.0 / bg, 0, 255)
    h, w = m.shape; s = scale * R.uniform(0.93, 1.07)
    sx, sy = s * R.uniform(0.96, 1.04), s * R.uniform(0.96, 1.04); sh = R.gauss(0, 0.02)
    p = 4; M = np.array([[sx, sh, 0], [0, sy, 0]], np.float32)
    c = M[:, :2] @ np.array([w / 2, h / 2]); nw, nh = int(w * sx) + 2 * p + 6, int(h * sy) + 2 * p + 6
    M[:, 2] = np.array([nw / 2, nh / 2]) - c
    interp = cv2.INTER_AREA if s < 0.8 else cv2.INTER_LINEAR
    im = cv2.warpAffine(img, M, (nw, nh), flags=interp, borderValue=255)
    mk = cv2.warpAffine(m * 255, M, (nw, nh), flags=cv2.INTER_LINEAR, borderValue=0) > 127
    ink = mk & (im < 170); ys, xs = np.nonzero(ink)
    if len(ys) < 20: return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    return im[y0:y1, x0:x1], ink[y0:y1, x0:x1], (x1 - x0, y1 - y0)


def paste(win, patch, ink, x0, y0, paper):
    h, w = ink.shape
    if x0 < 0 or y0 < 0 or x0 + w > win.shape[1] or y0 + h > win.shape[0]: return False
    sub = win[y0:y0 + h, x0:x0 + w]; val = np.clip(patch * paper / 255.0, 0, 255)
    sub[ink] = np.minimum(sub[ink], val[ink]); return True


def squeeze(R, D, win, nl, ign, pos, staffs, paper):
    """opens a gap in the band of one pentagrama where its notes stand close together and puts a clave in it. The rows of the gap outside the band (smeared ink) get weight 0."""
    same = (win, nl, ign, pos, staffs, None); cand = [q for q in staffs if q[0] in ("treble", "bass")]
    if not cand: return same
    _, ta, ba = R.choice(cand); H, W = nl.shape
    cls = 0 if R.random() < 0.6 else 1; g = R.choice(D.clef_by[cls]); sc = R.uniform(0.6, 1.05); wg = warp_glyph(g, R, sc)
    if wg is None: return same
    patch, ink, (gw, gh) = wg; y0, y1 = int(max(0, np.nanmin(ta) - 2.3 * SP)), int(min(H, np.nanmax(ba) + 2.3 * SP))
    busy = nl[y0:y1].any(0) | np.isnan(ta) | np.isnan(ba); runs, x = [], 0
    while x < W:
        if busy[x]: x += 1; continue
        e = x
        while e < W and not busy[e]: e += 1
        if 3 <= e - x <= 60 and 20 < x and e < W - gw - 40: runs.append((x, e))
        x = e
    if not runs: return same
    a, e = R.choice(runs); gl, gr = R.randint(1, 9), R.randint(1, 11); add = max(0, gl + gw + gr - (e - a)); x = (a + e) // 2
    t, b = float(ta[x]), float(ba[x]); sp = (b - t) / 4.0; hold = 3.0 if cls == 0 else 1.0   # a small clave keeps its line (sol: the second from below, fa: the second from above)
    yy = int(round(t + (hold + (g["y_top"] - hold) * gh / max(1.0, (g["y_bot"] - g["y_top"]) * sp)) * sp)); xx = a + gl
    if yy < 0 or yy + gh > H or xx + gw > W: return same
    if add:
        ins = lambda m: np.concatenate([m[:, :x], np.repeat(m[:, x:x + 1], add, 1), m[:, x:]], 1)[:, :W].copy()
        win, nl, ign = ins(win), ins(nl), ins(ign); ign[:y0, x:x + add] = True; ign[y1:, x:x + add] = True
        staffs = [(c, np.concatenate([p[:x], np.repeat(p[x:x + 1], add), p[x:]])[:W], np.concatenate([q[:x], np.repeat(q[x:x + 1], add), q[x:]])[:W]) for c, p, q in staffs]; new = []
        for bx, k in pos:
            if bx[2] <= x: new.append((bx, k)); continue
            n = [bx[0] + (add if bx[0] >= x else 0), bx[1], bx[2] + add, bx[3]]
            if bx[0] >= x and n[2] <= W: new.append((n, k))
            else: ign[max(0, int(n[1]) - 3):int(n[3]) + 4, max(0, int(n[0]) - 3):int(min(W, n[2])) + 4] = True
        pos = new
    if not paste(win, patch, ink, xx, yy, paper): return same[:5] + (None,) if not add else (win, nl, ign, pos, staffs, None)
    nl[yy:yy + gh, xx:xx + gw] |= ink; ign[yy:yy + gh, xx:xx + gw] = False
    return win, nl, ign, pos, staffs, ([xx, yy, xx + gw, yy + gh], cls)


class Gen:
    def __init__(self, D: Data):
        self.D = D

    def free_runs(self, nl, ta, ba, minw):
        """x ranges where the band of a staff (1 space above to 1 below its lines; ink without lines) is empty and long enough"""
        W = nl.shape[1]; free = np.ones(W, bool)
        for x in range(0, W):
            pass
        t0, b0 = int(max(0, np.nanmin(ta) - 0.5 * SP)), int(min(nl.shape[0], np.nanmax(ba) + 0.5 * SP))
        busy = nl[t0:b0].any(0)
        busy = cv2.dilate(busy.astype(np.uint8)[None], np.ones((1, 9), np.uint8))[0] > 0
        runs, i = [], 0
        while i < W:
            if not busy[i] and not np.isnan(ta[min(i, len(ta) - 1)]):
                j = i
                while j < W and not busy[j] and not np.isnan(ta[min(j, len(ta) - 1)]): j += 1
                if j - i >= minw: runs.append((i, j))
                i = j
            else: i += 1
        return runs

    def __call__(self, R: random.Random):
        D = self.D
        s = R.uniform(0.92, 1.08); sw, sh = int(WW / s), int(WH / s)
        r0 = R.random()
        if r0 < 0.34 and D.pos_index:
            i, j = R.choice(D.pos_index); c = D.crops[i]; p = c["pos"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.45, 0.45) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.45, 0.45) * sh
        elif r0 < 0.5 and D.aux_index:
            i, j = R.choice(D.aux_index); c = D.crops[i]; p = c["aux"][j]
            cx, cy = (p[0] + p[2]) / 2 + R.uniform(-0.45, 0.45) * sw, (p[1] + p[3]) / 2 + R.uniform(-0.45, 0.45) * sh
        else:
            c = R.choice(D.crops); si = R.randrange(len(c["staffs"])); ta, ba = c["staffs"][si][0], c["staffs"][si][4]
            x = R.choice([R.uniform(0, c["W"]), R.uniform(0, 0.4 * sw)]); xi = int(min(max(x, 0), c["W"] - 1))
            t, b = ta[xi], ba[xi]
            if np.isnan(t): t, b = np.nanmin(ta), np.nanmax(ba)
            cx, cy = x, (t + b) / 2 + R.uniform(-0.5, 0.5) * sh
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
        pos = []   # (box, channel)
        for p in c["pos"]:
            b = tr(p[:4])
            if b[2] <= 0 or b[0] >= WW or b[3] <= 0 or b[1] >= WH: continue
            area = (b[2] - b[0]) * (b[3] - b[1]); vis = (min(b[2], WW) - max(b[0], 0)) * (min(b[3], WH) - max(b[1], 0))
            if vis > 0.85 * area: pos.append((b, p[4]))
            else: ign[max(0, int(b[1]) - 3):int(b[3]) + 4, max(0, int(b[0]) - 3):int(b[2]) + 4] = True
        for p in c["aux"]:
            b = tr(p)
            if b[2] <= 0 or b[0] >= WW or b[3] <= 0 or b[1] >= WH: continue
            if (min(b[2], WW) - max(b[0], 0)) * (min(b[3], WH) - max(b[1], 0)) > 0.85 * (b[2] - b[0]) * (b[3] - b[1]): pos.append((b, 5))
        paper = float(np.percentile(win, 90))
        staffs = []
        for si, cols in enumerate(c["staffs"]):
            ta, ba = (cols[0][x0:x0 + sw] - y0) * fy, (cols[4][x0:x0 + sw] - y0) * fy
            if len(ta) < sw: ta = np.pad(ta, (0, sw - len(ta)), constant_values=np.nan); ba = np.pad(ba, (0, sw - len(ba)), constant_values=np.nan)
            ta = cv2.resize(ta[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0]; ba = cv2.resize(ba[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0]
            if np.isnan(ta).all(): continue
            staffs.append((c["clefs"][si], ta, ba))
        placed = []
        box_hit = lambda b: any(b[0] < q[2] + 2 and b[2] > q[0] - 2 and b[1] < q[3] + 2 and b[3] > q[1] - 2 for q in [p[0] for p in pos if p[1] < 5] + [pp[0] for pp in placed])

        def stn(ta, ba, x):
            xi = int(min(max(x, 0), WW - 1)); t, b = ta[xi], ba[xi]
            return (t, b, (b - t) / 4.0) if not (np.isnan(t) or np.isnan(b)) else (None, None, None)

        def put_sign(kind, p, x, ta, ba, scale, chan=None, aux=False, register=True):
            """paste a sign glyph of ``kind`` with its centre on the place ``p``; its left edge at ``x``. -> its box or None"""
            pool = D.sign_by.get(kind) if not aux else D.alt_by[kind]
            if not pool: return None
            g = R.choice(pool); wg = warp_glyph(g, R, scale)
            if wg is None: return None
            patch, ink, (gw, gh) = wg
            t, b, sp = stn(ta, ba, x + gw / 2)
            if t is None: return None
            dy = D.dy.get(kind, 0.0) if kind != "becuadro" else 0.0
            yc = t + (p / 2.0 + dy * scale) * sp
            xx, yy = int(round(x)), int(round(yc - gh / 2))
            if not paste(win, patch, ink, xx, yy, paper): return None
            nl[yy:yy + gh, xx:xx + gw] |= ink
            bx = [xx, yy, xx + gw, yy + gh]
            if register: placed.append((bx, chan if chan is not None else CH[kind]))
            return bx

        def put_clef(cls, x, ta, ba, small):   # small: every size from a cue clave to nearly the normal one (before 2026-12-10 only 0.62 to 0.82: a medium clave was missed)
            pool = D.clef_by[cls]
            g = R.choice(pool); wg = warp_glyph(g, R, R.uniform(0.6, 1.02) if small else 1.0)
            if wg is None: return None
            patch, ink, (gw, gh) = wg; sc = patch.shape[0] / max(1, g["img"].shape[0])
            t, b, sp = stn(ta, ba, x + gw / 2)
            if t is None: return None
            yt = t + g["y_top"] * sp + (R.uniform(-1, 1) * sp if small else R.gauss(0, 0.06) * sp)
            if small: yt = t + (g["y_top"] + (g["y_bot"] - g["y_top"]) * 0.5) * sp - gh / 2 + R.uniform(-0.6, 0.6) * sp
            xx, yy = int(round(x)), int(round(yt))
            if not paste(win, patch, ink, xx, yy, paper): return None
            nl[yy:yy + gh, xx:xx + gw] |= ink
            bx = [xx, yy, xx + gw, yy + gh]; placed.append((bx, cls)); return bx

        def draw_note(x, p, ta, ba, up):
            t, b, sp = stn(ta, ba, x)
            if t is None: return None
            yc = t + p / 2.0 * sp; cvx = np.zeros((WH, WW), np.uint8)
            cv2.ellipse(cvx, (int(x + 13), int(yc)), (int(0.58 * SP), int(0.4 * SP)), -20, 0, 360, 255, -1, cv2.LINE_AA)
            sx = int(x + 13 + (0.5 * SP if up else -0.5 * SP)); L = int(3.3 * SP)
            cv2.line(cvx, (sx, int(yc)), (sx, int(yc - L if up else yc + L)), 255, 3)
            m = cvx > 100
            if (m & nl).sum() > 0.15 * m.sum(): return None
            win[m] = np.minimum(win[m], 20.0); nl[m] = True; return [x, yc - 0.4 * SP, x + 26, yc + 0.4 * SP]

        def draw_bar(x, ta, ba, double=False):
            t, b, sp = stn(ta, ba, x)
            if t is None: return
            cv2.line(win, (int(x), int(t)), (int(x), int(b)), 25, R.choice([2, 3, 4])); nl[int(t):int(b), int(x) - 2:int(x) + 3] = True
            if double: cv2.line(win, (int(x) + 7, int(t)), (int(x) + 7, int(b)), 25, 2)

        # --- a clave squeezed in the middle of a full measure: a gap is opened in the real music and a clave of any size put in it, a few px from the notes of both sides
        if R.random() < SQUEEZE:
            win, nl, ign, pos, staffs, bx = squeeze(R, D, win, nl, ign, pos, staffs, paper)
            if bx is not None: placed.append(bx)
        # --- pasted armaduras (with the hard cases), clefs, notes with alteraciones
        for _ in range(R.choices([0, 1, 2], [0.45, 0.4, 0.15])[0]):
            cand = [q for q in staffs if q[0] in ("treble", "bass")]
            if not cand: break
            clef, ta, ba = R.choice(cand)
            runs = self.free_runs(nl, ta, ba, 60)
            if not runs: continue
            a, b_ = R.choice(runs); scale = R.uniform(0.95, 1.05) if R.random() > 0.08 else R.uniform(0.7, 0.85)
            x = a + R.uniform(2, 14); budget = b_ - 6
            kind = R.choice(["sostenido", "bemol"]); n = R.choices(range(1, 8), [3, 3, 3, 3, 2.5, 2, 1.5])[0]
            mode = R.choices(["key", "change", "naturals", "clef-key"], [0.45, 0.17, 0.08, 0.30])[0]
            if mode == "clef-key":
                cb_ = put_clef(0 if clef == "treble" else 1, x, ta, ba, False)
                if cb_ is None: continue
                x = cb_[2] + R.uniform(6, 20)
            elif R.random() < 0.3:   # a bar line before
                t, bt, sp = stn(ta, ba, x)
                if t is not None and x + 12 < budget:
                    cv2.line(win, (int(x), int(t)), (int(x), int(bt)), 25, 3)
                    x += R.uniform(8, 20)
            ok = True; keyboxes = []
            if mode in ("change", "naturals"):
                oldk = R.choice(["sostenido", "bemol"]); m_ = R.randint(1, 7)
                for q in range(m_):
                    bx = put_sign("becuadro", POS[(clef, oldk)][q], x, ta, ba, scale, aux=True, register=False)
                    if bx is None: ok = False; break
                    placed.append((bx, 4)); keyboxes.append(bx); x = bx[0] + D.gap[oldk] * scale * R.uniform(0.92, 1.08)
                if mode == "naturals": n = 0
                else: x += R.uniform(0, 8)
            if not ok: continue
            for q in range(n):
                if x > budget: break
                bx = put_sign(kind, POS[(clef, kind)][q], x, ta, ba, scale)
                if bx is None: break
                keyboxes.append(bx); x = bx[0] + D.gap[kind] * scale * R.uniform(0.92, 1.08)
            if R.random() < 0.5 and keyboxes:   # hard: a note with its own alteración right after the armadura (or a lone one)
                xa = max(b[2] for b in keyboxes) + R.uniform(14, 60)
                self.note_with_sign(R, D, xa, ta, ba, put_sign, draw_note, placed)
        for _ in range(R.choices([0, 1, 2], [0.4, 0.4, 0.2])[0]):   # notes with alteraciones alone
            cand = [q for q in staffs]
            if cand:
                clef, ta, ba = R.choice(cand); runs = self.free_runs(nl, ta, ba, 70)
                if runs:
                    a, b_ = R.choice(runs); self.note_with_sign(R, D, a + R.uniform(10, max(11, b_ - a - 50)), ta, ba, put_sign, draw_note, placed, draw_bar)
        for _ in range(R.choices([0, 1, 2], [0.5, 0.38, 0.12])[0]):   # clefs alone (small ones included: the middle of a línea)
            cand = [q for q in staffs if q[0] in ("treble", "bass")]
            if not cand: break
            clef, ta, ba = R.choice(cand); runs = self.free_runs(nl, ta, ba, 40)
            if not runs: continue
            a, b_ = R.choice(runs); small = R.random() < 0.55
            put_clef(R.choice([0, 1]) if R.random() < 0.3 else (0 if clef == "treble" else 1), a + R.uniform(2, max(3, b_ - a - 40)), ta, ba, small)
            if placed and placed[-1][1] in (0, 1) and R.random() < 0.6:   # notes hard against the clave, as in the middle of a full measure
                bx = placed[-1][0]
                if R.random() < 0.7: draw_note(bx[0] - 28 - R.uniform(0, 12), R.randint(-1, 9), ta, ba, R.random() < 0.5)
                if R.random() < 0.7: draw_note(bx[2] + R.uniform(2, 14), R.randint(-1, 9), ta, ba, R.random() < 0.5)
        pos += placed
        win = np.clip(win, 0, 255)
        # --- damage
        if R.random() < 0.25: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.4, 1.1))
        if R.random() < 0.15:
            f = R.uniform(0.4, 0.75); win = cv2.resize(cv2.resize(win, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (WW, WH), interpolation=R.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
        r = R.random()
        if r < 0.18: win = cv2.erode(win, np.ones((3, 3), np.uint8) if R.random() < 0.5 else np.ones((2, 2), np.uint8))   # a bold scan
        elif r < 0.28: win = cv2.dilate(win, np.ones((2, 2), np.uint8))   # a thin one
        if R.random() < 0.3: a_ = R.uniform(0.6, 1.0); win = 255 - (255 - win) * a_
        if R.random() < 0.2: win = win + np.random.default_rng(R.randrange(1 << 30)).normal(0, R.uniform(2, 10), win.shape)
        if R.random() < 0.1:   # broken ink
            ys, xs = np.nonzero(win < 120)
            for _ in range(R.randint(20, 120) if len(ys) else 0):
                k = R.randrange(len(ys)); cv2.circle(win, (int(xs[k]), int(ys[k])), R.randint(1, 2), 255, -1)
        if R.random() < 0.08: win = np.where(win < R.uniform(110, 170), 0, 255)
        return np.clip(win, 0, 255).astype(np.uint8), pos, ign

    @staticmethod
    def note_with_sign(R, D, x, ta, ba, put_sign, draw_note, placed, draw_bar=None):
        """hard negatives: a note (or a chord of 2 to 3 notes, the alteraciones staggered to its left) with its own alteraciones: the class 5"""
        n = R.choices([1, 2, 3], [0.55, 0.3, 0.15])[0]; p0 = R.randint(-2, 7 - 2 * (n - 1)); up = R.random() < 0.5; xs = []
        if draw_bar is not None and R.random() < 0.45:   # the first note of a measure: its alteracion stands right after the bar line (never an armadura)
            draw_bar(x - R.uniform(10, 24), ta, ba, R.random() < 0.15)
        for i in range(n):
            kind = R.choice(["sostenido", "bemol", "becuadro"]); p = p0 + 2 * i if n > 1 else p0
            xa = x + (0 if i % 2 == 0 else -R.uniform(16, 26))
            bx = put_sign(kind, p, xa, ta, ba, R.uniform(0.95, 1.05), chan=5, aux=True)
            if bx is not None: xs.append((bx[2], p))
        if xs:
            xr = max(v[0] for v in xs) + R.uniform(3, 14)
            for i in range(n): draw_note(xr, p0 + 2 * i if n > 1 else p0, ta, ba, up)


def targets(pos, ign, H=WH, W=WW):
    """heat (6,H/4,W/4) gaussians, reg (4,..) in staff spaces, regmask, weight (zero on ignored cells)"""
    h, w = H // STRIDE, W // STRIDE
    heat = np.zeros((NCH, h, w), np.float32); reg = np.zeros((4, h, w), np.float32); rm = np.zeros((h, w), np.float32)
    ys, xs = (np.arange(h) * STRIDE + (STRIDE - 1) / 2.0)[:, None], (np.arange(w) * STRIDE + (STRIDE - 1) / 2.0)[None, :]
    wgt = 1.0 - cv2.resize(ign.astype(np.uint8), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32).clip(0, 1)
    wgt = (wgt > 0.999).astype(np.float32)
    for b, k in pos:
        bx0, by0, bx1, by1 = b; cxp, cyp = (bx0 + bx1) / 2, (by0 + by1) / 2; bw, bh = bx1 - bx0, by1 - by0
        sx, sy = max(1.0, bw / STRIDE / 5.0), max(1.0, bh / STRIDE / 5.0)
        g = np.exp(-(((xs - cxp) / STRIDE / sx) ** 2 + ((ys - cyp) / STRIDE / sy) ** 2) / 2.0)
        ci, cj = int(min(h - 1, max(0, cyp // STRIDE))), int(min(w - 1, max(0, cxp // STRIDE))); g[ci, cj] = 1.0
        heat[k] = np.maximum(heat[k], g)
        if k < 5:
            sel = g > 0.45
            reg[0][sel] = np.broadcast_to((xs - bx0) / SP, sel.shape)[sel]; reg[1][sel] = np.broadcast_to((ys - by0) / SP, sel.shape)[sel]
            reg[2][sel] = np.broadcast_to((bx1 - xs) / SP, sel.shape)[sel]; reg[3][sel] = np.broadcast_to((by1 - ys) / SP, sel.shape)[sel]
            rm[sel] = np.maximum(rm[sel], g[sel])
        wgt[g > 0.45] = 1.0
    return heat, reg, rm, wgt


if __name__ == "__main__":
    D = Data(); print(len(D.crops), len(D.clefs), len(D.signs), len(D.alts), len(D.pos_index), D.gap)
    R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    import time; t = time.time(); cells = []
    names = ["sol", "fa", "#", "b", "n", "alt"]; colors = [(0, 0, 220), (0, 120, 220), (200, 0, 0), (0, 160, 0), (160, 0, 160), (120, 120, 0)]
    for i in range(12):
        win, ap, ign = Gen(D)(R)
        c = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR); ov = ign
        c[ov] = (c[ov] * 0.8 + np.array([0, 50, 0])).astype(np.uint8)
        for b, k in ap:
            cv2.rectangle(c, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), colors[k], 1); cv2.putText(c, names[k], (int(b[0]), int(b[1]) - 2), 0, 0.45, colors[k], 1)
        cells.append(cv2.copyMakeBorder(c, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
    print((time.time() - t) / 12)
    cv2.imwrite("/mnt/ssd2/aimpromptu/ocr/models/det/claves/gen.png", np.vstack([np.hstack(cells[i:i + 2]) for i in range(0, 12, 2)]))
