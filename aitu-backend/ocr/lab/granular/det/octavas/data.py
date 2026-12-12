"""The training examples of the Octavas detector (synthesis carries the training: the real data holds 60 octavas of the train groups).

A random window (1024 x 320 px, 24 px per staff space) of a TRAIN crop that has no open octava mark (``prep.py`` cache), so every ink of it is known to be no octava but the packs the matcher found
(real positives: the ink of the line boxes and of the number boxes). On top of that:
- DRAWN octavas (about 70 % of the windows): above or below a staff, a number (real glyphs of the train packs, or text: 8, 8va, 8a, 8va bassa, 15, 15ma, 8vb, 15mb, in several fonts) and a dashed or dotted line
  (dash 5-22 px, gap 4-22 px, thickness 1-3 px, slope, jitter, missing dashes, scan noise), with or without a hook (a vertical stroke at the end toward the staff), starting and/or ending outside the window.
  They cross real notes, stems and slurs (the ink is composed over the real image, the target is the drawn dash pixels only);
- HARD NEGATIVES (target 0, weight 1): fingering digits with no line ("5", "1 5", a lone "8"), "cresc. - - -" / "rit. - - -" (text plus dashes), pedal lines ("Ped." and a solid line with a notch), dotted
  slurs, dashed bar lines, trino "tr" + a zigzag, solid horizontal lines, hairpins.
Targets at 1/2 resolution: ``dash`` (the line, hook included), ``num8`` (the number 8 / 8va of an octava), ``num15``; weight 0 in a ring of 2 px around every positive (the border of a thin stroke is not known).
Run it to see 24 examples (``/mnt/ssd2/aimpromptu/ocr/models/det/octavas/gen.png``)."""
from __future__ import annotations
import glob, math, pickle, random, sys
from pathlib import Path
import cv2, numpy as np

cv2.setNumThreads(1)
CACHE = Path("/mnt/ssd2/aimpromptu/ocr/models/det/octavas/cache")
WW, WH = 1024, 320
FONTS = [cv2.FONT_HERSHEY_SIMPLEX | cv2.FONT_ITALIC, cv2.FONT_HERSHEY_COMPLEX | cv2.FONT_ITALIC, cv2.FONT_HERSHEY_DUPLEX | cv2.FONT_ITALIC, cv2.FONT_HERSHEY_TRIPLEX | cv2.FONT_ITALIC, cv2.FONT_HERSHEY_SCRIPT_COMPLEX,
         cv2.FONT_HERSHEY_COMPLEX, cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_SIMPLEX]
NUMBERS = ["8", "8", "8", "8va", "8va", "8va.", "8a", "8a bassa", "8va bassa", "8vb", "8", "15", "15ma", "15mb", "15", "(8va)", "8 va", "15 ma"]
TEXTS = ["cresc.", "rit.", "dim.", "poco a poco", "accel.", "cresc. poco a poco", "riten.", "stringendo", "dolce", "cresc", "rall.", "sempre"]


def unpack(a, W): return np.unpackbits(a, axis=1)[:, :W].astype(bool)


class Data:
    def __init__(self, hold_pdfs=(), limit=None):
        pdf = lambda cid: cid.split("__p0")[0]
        cs = [pickle.load(open(f, "rb")) for f in sorted(glob.glob(str(CACHE / "*.pkl"))) if not f.endswith("glyphs.pkl")][:limit]
        self.crops = [c for c in cs if not c["open"] and pdf(c["cid"]) not in hold_pdfs and c["staffs"]]
        self.pos = [(i, j) for i, c in enumerate(self.crops) for j in range(len(c["lines"]))]
        g = pickle.load(open(CACHE / "glyphs.pkl", "rb"))["numbers"]; self.glyphs = [x for x in g if pdf(x["cid"]) not in hold_pdfs]


def text_patch(txt, font, h_px, R, thick=None):
    """float alpha patch (0..1) of a text of cap height ~h_px"""
    (w1, h1), base = cv2.getTextSize(txt, font, 1.0, 1); sc = h_px / max(1, h1); th = thick or max(1, int(round(sc * R.uniform(1.0, 2.0))))
    (w, h), base = cv2.getTextSize(txt, font, sc, th); w, h = max(3, w + 6), max(3, h + base + 6)
    p = np.zeros((h, w), np.uint8); cv2.putText(p, txt, (3, h - base - 3), font, sc, 255, th, cv2.LINE_AA)
    return p.astype(np.float32) / 255.0


def affine_patch(p, R, rot=2.0, sh=0.12):
    h, w = p.shape; a = math.radians(R.gauss(0, rot)); s = R.gauss(0, sh)
    M = np.array([[math.cos(a), -math.sin(a) + s, 0], [math.sin(a), math.cos(a), 0]], np.float32); c = M[:, :2] @ np.array([w / 2, h / 2]); nw, nh = int(w * 1.3) + 4, int(h * 1.3) + 4; M[:, 2] = np.array([nw / 2, nh / 2]) - c
    return cv2.warpAffine(p, M, (nw, nh), flags=cv2.INTER_LINEAR)


def tight(p, thr=0.15):
    ys, xs = np.nonzero(p > thr)
    if len(ys) == 0: return None
    return p[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


class Gen:
    def __init__(self, D: Data):
        self.D = D

    # ------------------------------------------------------------------ window
    def window(self, R):
        D = self.D; real = R.random() < 0.22 and D.pos
        if real:
            i, j = R.choice(D.pos); c = D.crops[i]; l = c["lines"][j]; cx = (l[0] + l[2]) / 2 + R.uniform(-0.45, 0.45) * WW; cy = (l[1] + l[3]) / 2 + R.uniform(-0.4, 0.4) * WH
        else:
            c = R.choice(D.crops); si = R.randrange(len(c["staffs"])); ta, ba = c["staffs"][si][0], c["staffs"][si][4]; x = R.uniform(0, c["W"]); xi = int(min(max(x, 0), c["W"] - 1))
            t, b = ta[xi], ba[xi]
            if np.isnan(t): t, b = np.nanmin(ta), np.nanmax(ba)
            sp = (b - t) / 4; cx = x + R.uniform(-0.3, 0.3) * WW; cy = R.choice([t - R.uniform(0, 5) * sp, b + R.uniform(0, 5) * sp, (t + b) / 2 + R.uniform(-3, 3) * sp])
        s = R.uniform(0.9, 1.1) if R.random() < 0.5 else 1.0; sw, sh = int(WW / s), int(WH / s)
        x0, y0 = int(cx - sw / 2), int(cy - sh / 2); H, W = c["H"], c["W"]
        if R.random() < 0.7: x0 = max(min(x0, W - sw), 0) if W > sw else R.choice([0, W - sw]) if R.random() < 0.5 else 0
        ax0, ay0 = max(x0, 0), max(y0, 0); ax1, ay1 = min(W, x0 + sw), min(H, y0 + sh)
        paper = float(np.percentile(c["img"], 92)); paper = paper if paper > 150 else 255.0
        img = np.full((sh, sw), paper, np.float32); dash = np.zeros((sh, sw), bool); n8 = np.zeros((sh, sw), bool); n15 = np.zeros((sh, sw), bool)
        if ax1 > ax0 and ay1 > ay0:
            img[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] = c["img"][ay0:ay1, ax0:ax1]
            for m, k in ((dash, "dash"), (n8, "n8"), (n15, "n15")): m[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] = unpack(c[k], W)[ay0:ay1, ax0:ax1]
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
        win = cv2.resize(img, (WW, WH), interpolation=interp); ms = lambda m: cv2.resize(m.astype(np.uint8), (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        dash, n8, n15 = ms(dash), ms(n8), ms(n15)
        stf = []
        for cols in c["staffs"]:
            ta, ba = cols[0][max(x0, 0):x0 + sw], cols[4][max(x0, 0):x0 + sw]
            if x0 < 0: ta = np.concatenate([np.full(-x0, np.nan, np.float32), ta]); ba = np.concatenate([np.full(-x0, np.nan, np.float32), ba])
            if len(ta) < sw: ta = np.pad(ta, (0, sw - len(ta)), constant_values=np.nan); ba = np.pad(ba, (0, sw - len(ba)), constant_values=np.nan)
            ta = (cv2.resize(ta[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0] - y0) / s; ba = (cv2.resize(ba[None], (WW, 1), interpolation=cv2.INTER_LINEAR)[0] - y0) / s
            if np.isnan(ta).all(): continue
            stf.append((ta, ba))
        used = [(l[1], l[3]) for l in c["lines"]]
        return win, dash, n8, n15, stf, paper, s, [((l[1] - y0) / s, (l[3] - y0) / s) for l in c["lines"] if (l[2] > x0 and l[0] < x0 + sw)]

    # ------------------------------------------------------------------ strokes
    def stroke_line(self, lay, x0, x1, y, R, kind, sp, ang=0.0, th=None):
        """dashes or dots from x0 to x1 at height y (slope ang radians); draws on ``lay`` (float 0..1); returns the pixel list of drawn dashes [(xa, xb)]"""
        th = th or R.uniform(1.0, 3.2); dot = kind == "dots"; dl = R.uniform(2, 5.5) if dot else R.uniform(5, 22) * R.choice([1, 1, 1.3]); gp = (R.uniform(4, 14) + max(0.0, th - 3) * R.uniform(0.8, 1.5)) if dot else R.uniform(4, 22); jit = R.uniform(0, 0.9); miss = R.choice([0, 0, 0.04, 0.1])
        x = x0; segs = []
        while x < x1:
            L = dl * R.uniform(0.8, 1.2)
            if R.random() >= miss:
                xa, xb = x, min(x + L, x1); ya = y + math.tan(ang) * (xa - x0) + R.gauss(0, jit); yb = y + math.tan(ang) * (xb - x0) + R.gauss(0, jit * 0.5)
                if dot: cv2.circle(lay, (int(round(xa)), int(round(ya))), max(1, int(round(th / 2 + 0.3))), 1.0, -1, cv2.LINE_AA)
                else: cv2.line(lay, (int(round(xa * 16)), int(round(ya * 16))), (int(round(xb * 16)), int(round(yb * 16))), 1.0, max(1, int(round(th))), cv2.LINE_AA, 4)
                segs.append((xa, xb))
            x += L + gp * R.uniform(0.8, 1.25)
        return segs

    def comp(self, win, lay, R, dark=None):
        dark = dark if dark is not None else R.uniform(0.55, 1.0); lay = cv2.GaussianBlur(lay, (0, 0), R.uniform(0.3, 0.8)) if R.random() < 0.7 else lay
        lay = np.clip(lay * 1.3, 0, 1) * dark; win *= (1 - lay); return lay

    def staff_at(self, stf, x):
        xi = int(min(max(x, 0), WW - 1))
        for ta, ba in stf:
            if not np.isnan(ta[xi]): return ta[xi], ba[xi]
        return None

    # ------------------------------------------------------------------ one octava
    def draw_octava(self, win, dash, n8, n15, stf, R, taken, mask_extra=None):
        D = self.D
        if not stf: return False
        si = R.randrange(len(stf)); ta, ba = stf[si]; ok = np.nonzero(~np.isnan(ta))[0]
        if len(ok) == 0: return False
        xm = int(R.choice(list(ok))); t, b = ta[xm], ba[xm]; sp = (b - t) / 4.0
        if not (14 < sp < 40): return False
        above = R.random() < (0.8 if si == 0 or len(stf) == 1 else 0.45) if True else True
        if above: yl = t - R.uniform(1.0, 6.0) * sp
        else: yl = b + R.uniform(1.2, 5.5) * sp
        if yl < 10 or yl > WH - 10: return False
        if any(abs(yl - q) < 2.2 * sp for q in taken): return False
        r = R.random(); xs = R.uniform(-80, WW - 120) if r < 0.45 else R.uniform(15, WW - 120) if r < 0.85 else -40.0
        L = R.choice([R.uniform(60, 300), R.uniform(200, 900), R.uniform(600, 1600)]); xe = xs + L
        has_start = xs >= 4; has_end = xe <= WW - 4
        if not has_end: xe = WW + 40.0
        if not has_start: xs = -40.0
        ang = math.radians(R.gauss(0, 0.35)); dstyle = "dots" if R.random() < 0.14 else "dash"
        lay = np.zeros((WH, WW), np.float32); th = R.uniform(1.0, 3.0) if R.random() < 0.8 else R.uniform(2.5, 3.6)
        if dstyle == "dots": th = R.uniform(2.0, 5.0) if R.random() < 0.6 else R.uniform(5.0, 10.5)
        # number first: the line starts after it
        num_box = None; nlay = np.zeros((WH, WW), np.float32); is15 = False; hpx = None
        if has_start:
            txt = R.choice(NUMBERS); is15 = txt.startswith("15"); h_px = R.uniform(0.85, 2.3) * sp * (0.62 if len(txt) > 2 and R.random() < 0.5 else 1.0)
            if D.glyphs and R.random() < 0.5 and not is15 and txt in ("8", "8va", "8va.", "8vb", "8"):
                g = R.choice(D.glyphs); gimg = np.clip((g["bg"] - g["img"].astype(np.float32)) / max(40.0, g["bg"] - 30.0), 0, 1) * g["ink"]; sc = h_px / max(1, gimg.shape[0]) * R.uniform(0.9, 1.15)
                p = cv2.resize(gimg, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR); p = np.pad(p, 2)
            else:
                p = text_patch(txt, R.choice(FONTS), h_px, R); p = affine_patch(p, R)
            p = tight(p)
            if p is None: return False
            ph, pw = p.shape; gap = R.uniform(0.05, 0.6) * sp; nx1 = xs - gap; nx0 = nx1 - pw
            frac = R.uniform(0.05, 0.5); ny0 = yl - frac * ph if (above or R.random() < 0.5) else yl - (1 - frac) * ph
            nx0i, ny0i = int(round(nx0)), int(round(ny0))
            if nx0i < -pw + 3 or nx0i + pw > WW or ny0i < 0 or ny0i + ph > WH: return False
            sx0, sy0 = max(nx0i, 0), max(ny0i, 0); nlay[sy0:min(WH, ny0i + ph), sx0:min(WW, nx0i + pw)] = p[sy0 - ny0i:min(WH, ny0i + ph) - ny0i, sx0 - nx0i:min(WW, nx0i + pw) - nx0i]
            num_box = (nx0i, ny0i, nx0i + pw, ny0i + ph)
        segs = self.stroke_line(lay, xs, xe, yl, R, dstyle, sp, ang, th)
        hook = False
        if has_end and segs and R.random() < 0.55:
            hook = True; hx = segs[-1][1] + R.uniform(0, 8); hl = R.uniform(0.4, 1.7) * sp; dy = hl if above else -hl; yy = yl + math.tan(ang) * (hx - xs)
            if R.random() < 0.45: cv2.line(lay, (int(hx), int(yy)), (int(hx), int(yy + dy)), 1.0, max(1, int(round(th))), cv2.LINE_AA)
            else:
                n = max(2, int(abs(dy) / R.uniform(4, 8))); 
                for k in range(n): cv2.line(lay, (int(hx), int(yy + dy * k / n)), (int(hx), int(yy + dy * (k + 0.55) / n)), 1.0, max(1, int(round(th))), cv2.LINE_AA)
        if R.random() < 0.15: lay = cv2.resize(cv2.resize(lay, (WW // 2, WH // 2), interpolation=cv2.INTER_AREA), (WW, WH), interpolation=cv2.INTER_NEAREST) * R.uniform(0.6, 1.0)   # a low resolution scan: square, light dots
        dk = R.uniform(0.55, 1.0); a = self.comp(win, lay, R, dk); dash |= a > 0.35
        if num_box is not None:
            an = self.comp(win, nlay, R, dk * R.uniform(0.9, 1.0)); (n15 if is15 else n8).__ior__(an > 0.35)
        taken.append(yl); return True

    # ------------------------------------------------------------------ hard negatives
    def draw_negative(self, win, stf, R, taken=()):
        kind = R.choice(["finger", "finger", "cresc", "cresc", "pedal", "dotslur", "barline", "trill", "solid", "hairpin", "finger15", "ottavalike"])
        if not stf: return
        ta, ba = stf[R.randrange(len(stf))]; ok = np.nonzero(~np.isnan(ta))[0]
        if len(ok) == 0: return
        xm = int(R.choice(list(ok))); t, b = ta[xm], ba[xm]; sp = (b - t) / 4.0
        if not (14 < sp < 40): return
        yl = R.choice([t - R.uniform(0.8, 6.0) * sp, b + R.uniform(0.8, 5.0) * sp, R.uniform(t, b)]) if kind not in ("pedal",) else b + R.uniform(1.5, 5) * sp
        if yl < 8 or yl > WH - 8: return
        lay = np.zeros((WH, WW), np.float32); x0 = R.uniform(0, WW - 60); put = lambda p, x, y: self.put(lay, p, x, y)
        if kind in ("finger", "finger15"):
            for _ in range(R.randrange(1, 3)):
                txt = R.choice(["1", "2", "3", "4", "5", "5", "4", "3", "2 1", "5 3", "8", "15"]) if kind == "finger" else R.choice(["1 5", "15", "8", "1 8", "5 1"]); p = affine_patch(text_patch(txt, R.choice(FONTS), R.uniform(0.5, 1.1) * sp, R), R, 3, 0.1); p = tight(p)
                if p is not None: put(p, x0 + R.uniform(0, 300), yl + R.uniform(-0.5, 0.5) * sp)
            if R.random() < 0.5:
                xa = x0 + R.uniform(0, 100); cv2.ellipse(lay, (int(xa), int(yl)), (int(R.uniform(20, 70)), int(R.uniform(4, 10))), 0, 180, 360, 1.0, 2, cv2.LINE_AA)
        elif kind in ("cresc", "ottavalike"):
            txt = R.choice(TEXTS) if kind == "cresc" else R.choice(["8", "8va", "5", "1 5"]); p = tight(affine_patch(text_patch(txt, R.choice(FONTS), R.uniform(0.6, 1.2) * sp, R), R, 2, 0.15))
            if p is None: return
            put(p, x0, yl); xs = x0 + p.shape[1] + R.uniform(0.2, 1.2) * sp
            if kind == "cresc": self.stroke_line(lay, xs, xs + R.choice([R.uniform(60, 250), R.uniform(250, 900)]), yl + R.uniform(0.2, 0.5) * sp, R, "dash", sp, math.radians(R.gauss(0, 0.3)))
            # ottavalike: a number and NO line (fingering): or a line far from it
            elif R.random() < 0.3: self.stroke_line(lay, xs + R.uniform(150, 400), xs + R.uniform(450, 700), yl, R, "dash", sp, 0)
        elif kind == "pedal":
            p = tight(affine_patch(text_patch("Ped.", R.choice(FONTS), R.uniform(0.8, 1.3) * sp, R), R, 3, 0.2))
            if p is not None: put(p, x0, yl)
            xe = x0 + R.uniform(150, 800); th = max(1, int(round(R.uniform(1, 2.6)))); xs = x0 + 60; cv2.line(lay, (int(xs), int(yl)), (int(xe), int(yl)), 1.0, th, cv2.LINE_AA)
            cv2.line(lay, (int(xe), int(yl)), (int(xe), int(yl - R.uniform(0.4, 1) * sp)), 1.0, th, cv2.LINE_AA)
            if R.random() < 0.6: cv2.line(lay, (int(xs), int(yl)), (int(xs), int(yl - 0.5 * sp)), 1.0, th, cv2.LINE_AA)
            if R.random() < 0.4: p2 = tight(text_patch("*", cv2.FONT_HERSHEY_SIMPLEX, 0.7 * sp, R)); put(p2, xe + 6, yl - 6) if p2 is not None else None
        elif kind == "dotslur":
            xa = x0; xb = xa + R.uniform(60, 400); hh = R.uniform(0.4, 2.0) * sp; n = int((xb - xa) / R.uniform(5, 9))
            for k in range(n + 1):
                u = k / max(1, n); cv2.circle(lay, (int(xa + u * (xb - xa)), int(yl - 4 * hh * u * (1 - u))), R.choice([1, 1, 2]), 1.0, -1, cv2.LINE_AA)
        elif kind == "barline":
            xb = x0 + 50; dl = R.uniform(5, 14); gp = R.uniform(4, 12); y = t - R.uniform(0, 1) * sp
            while y < b + R.uniform(0, 1) * sp:
                cv2.line(lay, (int(xb), int(y)), (int(xb), int(y + dl)), 1.0, max(1, int(R.uniform(1, 2.6))), cv2.LINE_AA); y += dl + gp
        elif kind == "trill":
            p = tight(affine_patch(text_patch("tr", R.choice(FONTS), R.uniform(0.9, 1.4) * sp, R), R, 3, 0.25))
            if p is not None: put(p, x0, yl)
            per = R.uniform(5, 11); amp = R.uniform(1.5, 4); xs = x0 + 30; xe = xs + R.uniform(80, 700); xx = np.arange(xs, xe, 1.0); yy = yl + amp * np.sign(np.sin(2 * np.pi * (xx - xs) / per)) * (np.abs(np.sin(2 * np.pi * (xx - xs) / per)) ** 0.6) if R.random() < 0.5 else yl + amp * np.sin(2 * np.pi * (xx - xs) / per)
            cv2.polylines(lay, [np.stack([xx, yy], 1).astype(np.int32)], False, 1.0, max(1, int(R.uniform(1, 2.2))), cv2.LINE_AA)
        elif kind == "solid":
            cv2.line(lay, (int(x0), int(yl)), (int(x0 + R.uniform(30, 600)), int(yl + R.uniform(-3, 3))), 1.0, max(1, int(R.uniform(1, 3))), cv2.LINE_AA)
        elif kind == "hairpin":
            ln = R.uniform(60, 300); op = R.uniform(4, 14); xa = x0
            cv2.line(lay, (int(xa), int(yl)), (int(xa + ln), int(yl - op)), 1.0, 1, cv2.LINE_AA); cv2.line(lay, (int(xa), int(yl)), (int(xa + ln), int(yl + op)), 1.0, 1, cv2.LINE_AA)
        self.comp(win, lay, R)

    def put(self, lay, p, x, y):
        h, w = p.shape; x, y = int(x), int(y - h / 2); sx0, sy0 = max(x, 0), max(y, 0); sx1, sy1 = min(WW, x + w), min(WH, y + h)
        if sx1 > sx0 and sy1 > sy0: lay[sy0:sy1, sx0:sx1] = np.maximum(lay[sy0:sy1, sx0:sx1], p[sy0 - y:sy1 - y, sx0 - x:sx1 - x])

    def __call__(self, R):
        win, dash, n8, n15, stf, paper, s, existing = self.window(R)
        taken = [(a + b) / 2 for a, b in existing]
        pos0 = dash | n8 | n15
        if R.random() < 0.45:
            for _ in range(R.choice([1, 1, 1, 2])): self.draw_negative(win, stf, R)
        n_new = R.choice([1, 1, 1, 2]) if R.random() < 0.72 else 0
        for _ in range(n_new):
            for _try in range(4):
                if self.draw_octava(win, dash, n8, n15, stf, R, taken): break
        # scan noise
        if R.random() < 0.6: win = win + np.random.default_rng(R.randrange(1 << 30)).normal(0, R.uniform(0, 6), win.shape).astype(np.float32)
        if R.random() < 0.3: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.3, 0.9))
        win = np.clip(win * (R.uniform(0.85, 1.0) if R.random() < 0.5 else 1.0), 0, 255)
        return win.astype(np.uint8), dash, n8, n15


def targets(dash, n8, n15):
    """-> y (3, H/2, W/2) float32, w (1, H/2, W/2): 2x2 max pooling of the masks; weight 0 in a ring of 2 px around the positives (the border of a thin stroke is not known)"""
    pos = np.stack([dash, n8, n15]).astype(np.uint8); H, W = dash.shape; y = pos.reshape(3, H // 2, 2, W // 2, 2).max((2, 4)).astype(np.float32)
    anyp = (dash | n8 | n15).astype(np.uint8); ring = (cv2.dilate(anyp, np.ones((5, 5), np.uint8)) > 0) & ~(anyp > 0)
    w = 1.0 - ring.reshape(H // 2, 2, W // 2, 2).all((1, 3)).astype(np.float32)
    return y, w[None]


def main():
    D = Data(); G = Gen(D); R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0); print(len(D.crops), "crops", len(D.pos), "real packs", len(D.glyphs), "glyphs")
    cells = []
    for i in range(24):
        win, dash, n8, n15 = G(R); rgb = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR); rgb[dash] = (0, 0, 255); rgb[n8] = (255, 0, 0); rgb[n15] = (255, 0, 255); cells.append(cv2.resize(np.vstack([cv2.cvtColor(win, cv2.COLOR_GRAY2BGR), rgb]), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
    out = Path("/mnt/ssd2/aimpromptu/ocr/models/det/octavas/gen.png"); out.parent.mkdir(parents=True, exist_ok=True); cv2.imwrite(str(out), np.vstack([np.hstack(cells[i:i + 3]) for i in range(0, 12, 3)])); print(out)
    import time; t = time.time()
    for _ in range(20): G(R)
    print("ms per window", (time.time() - t) / 20 * 1000)


if __name__ == "__main__":
    main()
