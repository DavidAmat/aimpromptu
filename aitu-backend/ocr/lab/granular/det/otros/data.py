"""The training examples of the Trinos detector (train pages only; own code).

A window (768 x 384 px, 24 px per staff space) of one of three sources: the SYNTHETIC images of ``set-e01-damaged`` made from train crops (Verovio, damaged like a scan, with the labels of every "tr" and wavy line, and
clutter: arpegios, text, dynamics, hairpins, octava lines, slurs); REAL train crops (the 49 real signs with a known box, ``ignore`` where a truth trino has no box, and the rest of the crops, whose truth lists every
trino: pure background); and on top of both DRAWN signs: real train signs cut out of the crops, "tr" in italic serif fonts, zigzags and wavy lines of every length, with their note's accidental, and hard negatives
(words with "tr": stretto, tranquillo, troppo...; a wavy line that is vertical (an arpegio); text; dotted lines).
Targets at 1/2 resolution: ``tr`` (the ink of the letters), ``wave`` (the ink of the line); weight 0 where a trino of the truth has no known box (``ignore``) and in a ring of 2 px around every positive.
Run it to see 24 examples (``.../models/det/otros/gen.png``)."""
from __future__ import annotations
import glob, math, pickle, random, sys
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
from . import known as K

cv2.setNumThreads(1)
CACHE = K.WEIGHTS / "cache"; SYN = Path("/mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged/images")
FONT_DIR = Path("/mnt/ssd2/aimpromptu/ocr/models/det/puntillos/fonts")
WW, WH = 768, 384; SP = 24.0
ITALIC = ["C059-Italic.otf", "DejaVuSerif-BoldItalic.ttf", "DejaVuSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf", "LiberationSerif-Italic.ttf", "NimbusRoman-BoldItalic.otf", "NimbusRoman-Italic.otf", "P052-BoldItalic.otf", "P052-Italic.otf"]
ROMAN = ["C059-Roman.otf", "LiberationSerif-Regular.ttf", "NimbusRoman-Regular.otf", "NimbusSans-Regular.otf", "NimbusSans-Italic.otf", "P052-Roman.otf", "STIXGeneral.ttf"] + ITALIC
WORDS = ["stretto", "tranquillo", "troppo", "ritenuto", "strepitoso", "trattenuto", "tre corde", "tristemente", "con trasporto", "dim.", "cresc.", "dolce", "legato", "ped.", "rit.", "a tempo", "pp", "sf", "poco a poco", "sotto voce",
         "fp", "una corda", "espress.", "cantabile", "animato", "ten.", "stacc.", "m.d.", "m.s.", "tr tr", "mf", "ff", "morendo", "smorz.", "con fuoco", "calando", "ad lib.", "Ped.", "*", "marcato"]


def pdf_of(cid): return cid.split("__p0")[0]


class Data:
    def __init__(self, hold_pdfs=()):
        real = pickle.load(open(CACHE / "real.pkl", "rb")); syn = pickle.load(open(CACHE / "syn.pkl", "rb"))
        self.real = [c for c in real if c["pdf"] not in hold_pdfs and c["staffs"]]
        self.real_pos = [(i, j) for i, c in enumerate(self.real) for j in range(len(c["pos"]))]
        self.real_neg = [i for i, c in enumerate(self.real) if not c["has_trino"]]
        self.patches = [p for c in self.real for p in c["patches"]]
        self.syn = [s for s in syn if s["pdf"] not in hold_pdfs]
        self.syn_pos = [s for s in self.syn if s["tr"] or s["wave"]]; self.syn_neg = [s for s in self.syn if not (s["tr"] or s["wave"])]
        self.fonts = {}


def font(name, size, cache={}):
    k = (name, size)
    if k not in cache: cache[k] = ImageFont.truetype(str(FONT_DIR / name), size)
    return cache[k]


def text_alpha(txt, fname, size, R, bold=0):
    """float alpha (0..1) of a text, tight"""
    f = font(fname, size); im = Image.new("L", (int(size * (len(txt) + 2) * 0.8) + 10, int(size * 2) + 10), 0); d = ImageDraw.Draw(im)
    d.text((5, 5), txt, font=f, fill=255, stroke_width=bold, stroke_fill=255)
    a = np.asarray(im, np.float32) / 255.0; ys, xs = np.nonzero(a > 0.2)
    if len(ys) == 0: return None
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def rot_shear(p, R, rot=2.5, sh=0.1):
    h, w = p.shape; a = math.radians(R.gauss(0, rot)); s = R.gauss(0, sh)
    M = np.array([[math.cos(a), -math.sin(a) + s, 0], [math.sin(a), math.cos(a), 0]], np.float32); c = M[:, :2] @ np.array([w / 2, h / 2]); nw, nh = int(w * 1.3) + 6, int(h * 1.3) + 6; M[:, 2] = np.array([nw / 2, nh / 2]) - c
    q = cv2.warpAffine(p, M, (nw, nh), flags=cv2.INTER_LINEAR); ys, xs = np.nonzero(q > 0.15)
    return q[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else p


def wave_alpha(L, R, style=None):
    """float alpha (0..1) of a wavy line of length L px (24 px per staff space): a zigzag, a sine, or a line broken into short pieces of tilde (thin, faint prints: a trzz of an old edition)"""
    long_ = L > 3 * SP; style = style or R.choice(["zig", "zig", "sine", "sine", "sine", "pieces", "pieces", "leaf", "leaf"])
    if style == "leaf" and long_:   # a line of small leaves (tilde pieces printed as lozenges), thin and faint prints
        h = int(R.uniform(0.35, 0.6) * SP) + 6; lay = np.zeros((h * 4, int(L) * 4 + 16), np.float32); x = 2.0; ph = R.uniform(0, 6.28)
        while x < L:
            ln = R.uniform(9, 24); th = R.uniform(2.0, 5.5); ang = math.radians(R.uniform(-25, 25)); yy = h / 2 + 2.0 * math.sin(ph + x / 9)
            cv2.ellipse(lay, (int((x + ln / 2 + 4) * 4), int(yy * 4)), (int(ln / 2 * 4), int(th / 2 * 4)), math.degrees(ang), 0, 360, 1.0, -1, cv2.LINE_AA); x += ln + R.uniform(1.5, 7)
        a = cv2.resize(lay, (lay.shape[1] // 4, lay.shape[0] // 4), interpolation=cv2.INTER_AREA); ys, xs = np.nonzero(a > 0.12); return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    A = (R.uniform(0.06, 0.32) if R.random() < 0.7 else R.uniform(0.1, 0.35)) * SP if long_ else R.uniform(0.2, 0.5) * SP
    P = R.uniform(0.3, 0.75) * SP if long_ else R.uniform(0.45, 0.9) * SP; th = (R.uniform(0.8, 2.6) if R.random() < 0.7 else R.uniform(1.4, 3.0)) if long_ else R.uniform(1.8, 4.2)
    h = int(2 * A + th * 2 + 8); lay = np.zeros((h * 4, int(L) * 4 + 16), np.float32)
    n = max(4, int(L / (P / 4))); xs = np.linspace(0, L, n); phase = R.uniform(0, 2 * math.pi)
    if style == "zig": ys = A * (2 / math.pi) * np.arcsin(np.sin(2 * math.pi * xs / P + phase))
    else: ys = A * np.sin(2 * math.pi * xs / P + phase)
    ys = ys + R.uniform(-0.05, 0.05) * A * np.sin(xs / (3 * P)); pts = np.stack([(xs + 4) * 4, (ys + h / 2) * 4], 1).astype(np.int32)
    if style == "pieces" and long_:   # pieces of 6 to 26 px with gaps of 2 to 12 px
        x = 0.0; seg = []
        while x < L:
            ln = R.uniform(6, 26); gp = R.uniform(2, 12); seg.append((x, min(L, x + ln))); x += ln + gp
        for xa, xb in seg:
            m = (xs >= xa) & (xs <= xb)
            if m.sum() >= 2: cv2.polylines(lay, [pts[m].reshape(-1, 1, 2)], False, 1.0, max(1, int(round(th * 4))), cv2.LINE_AA)
    else: cv2.polylines(lay, [pts.reshape(-1, 1, 2)], False, 1.0, max(1, int(round(th * 4))), cv2.LINE_AA)
    a = cv2.resize(lay, (lay.shape[1] // 4, lay.shape[0] // 4), interpolation=cv2.INTER_AREA)
    if R.random() < 0.3 and not long_:   # a mordente: a small vertical stroke through the zigzag
        x = int(R.uniform(0.35, 0.65) * a.shape[1]); cv2.line(a, (x, 0), (x, a.shape[0] - 1), 1.0, max(1, int(th)))
    ys, xs = np.nonzero(a > 0.12)
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else a


def vwave_alpha(Lv, R):
    """an arpegio: a vertical wavy line of length Lv"""
    a = np.transpose(wave_alpha(Lv, R, "sine")); return a


class Gen:
    def __init__(self, D: Data): self.D = D

    # ---------------------------------------------------------------- the three sources: -> (img float32 paper-white window, positives [(kind, box)], ignore rects, staffs [(top, bottom, x0, x1)] in window px, paper)
    def window_of(self, img, c_xy, s, R):
        H, W = img.shape; sw, sh = int(WW / s), int(WH / s); x0 = int(c_xy[0] - sw / 2 + R.uniform(-0.3, 0.3) * sw); y0 = int(c_xy[1] - sh / 2 + R.uniform(-0.3, 0.3) * sh)
        paper = float(np.percentile(img, 92)); paper = paper if paper > 150 else 255.0
        out = np.full((sh, sw), paper, np.float32); ax0, ay0, ax1, ay1 = max(x0, 0), max(y0, 0), min(W, x0 + sw), min(H, y0 + sh)
        if ax1 > ax0 and ay1 > ay0: out[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] = img[ay0:ay1, ax0:ax1]
        return out, x0, y0, paper

    def finish(self, win, x0, y0, s, R):
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
        return cv2.resize(win, (WW, WH), interpolation=interp)

    def tf(self, box, x0, y0, s): return [(box[0] - x0) * s, (box[1] - y0) * s, (box[2] - x0) * s, (box[3] - y0) * s]

    def source(self, R):
        D = self.D; r = R.random(); s = R.uniform(0.9, 1.12) if R.random() < 0.5 else 1.0
        if r < 0.30 and D.syn_pos:   # synthetic with a trino
            e = R.choice(D.syn_pos); img = cv2.imread(str(SYN / f"{e['id']}.png"), cv2.IMREAD_GRAYSCALE); b = R.choice(e["tr"] + e["wave"]); c = ((b[0] + b[2]) / 2 + R.uniform(-200, 200), (b[1] + b[3]) / 2)
            win, x0, y0, paper = self.window_of(img, c, s, R); pos = [("tr", self.tf(b2, x0, y0, s)) for b2 in e["tr"]] + [("wave", self.tf(b2, x0, y0, s)) for b2 in e["wave"]]
            stf = [(self.tf([0, t, 0, 0], x0, y0, s)[1], self.tf([0, bm, 0, 0], x0, y0, s)[1], (xa - x0) * s, (xb - x0) * s) for t, bm, xa, xb in e["staffs"]]
            return cv2.resize(win, (WW, WH), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR), pos, [], stf, paper, "syn"
        if r < 0.40 and D.syn_neg:   # synthetic, nothing: a random place of a staff
            e = R.choice(D.syn_neg); img = cv2.imread(str(SYN / f"{e['id']}.png"), cv2.IMREAD_GRAYSCALE); st = R.choice(e["staffs"]); c = (R.uniform(0, e["size"][0]), (st[0] + st[1]) / 2 + R.uniform(-4, 3) * (st[1] - st[0]) / 4)
            win, x0, y0, paper = self.window_of(img, c, s, R)
            stf = [(self.tf([0, t, 0, 0], x0, y0, s)[1], self.tf([0, bm, 0, 0], x0, y0, s)[1], (xa - x0) * s, (xb - x0) * s) for t, bm, xa, xb in e["staffs"]]
            return cv2.resize(win, (WW, WH), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR), [], [], stf, paper, "synneg"
        if r < 0.55 and D.real_pos:   # real, around a real trino
            i, j = R.choice(D.real_pos); c = D.real[i]; p = c["pos"][j]; b = p["letters"] or p["wave"]; cc = ((b[0] + b[2]) / 2 + R.uniform(-150, 150), (b[1] + b[3]) / 2)
            src = "real"
        else: i = R.choice(D.real_neg) if R.random() < 0.8 else R.randrange(len(D.real)); c = D.real[i]; st = R.choice(c["staffs"]); xm = R.uniform(0, c["img"].shape[1]); xi = int(min(xm, c["img"].shape[1] - 1)); t, bm = st[0][xi], st[1][xi]; t, bm = (t, bm) if not np.isnan(t) else (np.nanmin(st[0]), np.nanmax(st[1])); cc = (xm, (t + bm) / 2 + R.uniform(-3, 3) * (bm - t) / 4); src = "realneg"
        win, x0, y0, paper = self.window_of(c["img"], cc, s, R); pos = []; ign = []
        for p in c["pos"]:
            if p["letters"]: pos.append(("tr", self.tf(p["letters"], x0, y0, s)))
            if p["wave"]: pos.append(("wave", self.tf(p["wave"], x0, y0, s)))
            if p["kind"] == "tr-zigzag" and not p["wave"]: b = p["letters"]; ign.append(self.tf([b[2], b[1] - 0.6 * SP, b[2] + 40 * SP, b[3] + 0.6 * SP], x0, y0, s))
        ign += [self.tf(g, x0, y0, s) for g in c["ignore"]]
        stf = []
        for top, bm in c["staffs"]:
            xs = np.nonzero(~np.isnan(top))[0]
            if len(xs): xi = int(np.median(xs)); stf.append(((top[xi] - y0) * s, (bm[xi] - y0) * s, (xs[0] - x0) * s, (xs[-1] - x0) * s))
        return cv2.resize(win, (WW, WH), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR), pos, ign, stf, paper, src

    # ---------------------------------------------------------------- drawn signs
    def place_free(self, ink, h, w, stf, R, tries=12, above=True):
        """a position (x, y of the top left) above (or below) a staff of the window where the box h x w holds almost no ink"""
        if not stf: return None
        for _ in range(tries):
            t, bm, xa, xb = R.choice(stf); sp = max(14.0, (bm - t) / 4); x = int(R.uniform(max(xa, -20) + 5, min(xb, WW) - w * 0.5)) if min(xb, WW) - w * 0.5 > max(xa, -20) + 5 else int(R.uniform(0, WW - w))
            y = int(t - R.uniform(0.8, 5.5) * sp - h) if (above or R.random() < 0.9) else int(bm + R.uniform(0.6, 3.5) * sp)
            if y < 2 or y + h > WH - 2 or x < -w // 2 or x + w > WW + w // 2: continue
            xx0, xx1 = max(0, x), min(WW, x + w); sub = ink[y:y + h, xx0:xx1]
            if sub.size and sub.mean() < 0.04: return x, y
        return None

    def paste(self, win, lay, x, y, R, dark=None):
        h, w = lay.shape; xx0, yy0 = max(x, 0), max(y, 0); xx1, yy1 = min(WW, x + w), min(WH, y + h)
        if xx1 <= xx0 or yy1 <= yy0: return None
        l = lay[yy0 - y:yy1 - y, xx0 - x:xx1 - x]; dark = dark if dark is not None else R.uniform(0.6, 1.0)
        l = cv2.GaussianBlur(l, (0, 0), R.uniform(0.3, 0.8)) if R.random() < 0.6 else l; l = np.clip(l * 1.25, 0, 1) * dark
        win[yy0:yy1, xx0:xx1] *= (1 - l); return (xx0, yy0, xx1, yy1), l

    def draw_sign(self, win, ink, stf, R, paper, D):
        """draws one trino (or a hard negative) -> list of (label, mask in window coords) , ignores"""
        k = R.random(); out = []
        if k < 0.12:    # a real sign cut out
            if not D.patches: return out
            p = R.choice(D.patches); f = R.uniform(0.85, 1.2); im = p["img"].astype(np.float32); pp = float(np.percentile(im, 90)); a = np.clip((pp - im) / max(40.0, pp - 30), 0, 1)
            a = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_LINEAR); ox, oy = p["origin"]
            def sub(b): return None if b is None else [int((b[0] - ox) * f), int((b[1] - oy) * f), int((b[2] - ox) * f), int((b[3] - oy) * f)]
            h, w = a.shape; pos = self.place_free(ink, h, w, stf, R)
            if pos is None: return out
            r = self.paste(win, a, pos[0], pos[1], R)
            if r is None: return out
            (xx0, yy0, xx1, yy1), l = r
            for lab, b in (("tr", sub(p["letters"])), ("wave", sub(p["wave"]))):
                if b is None: continue
                m = np.zeros((WH, WW), bool); bx0, by0, bx1, by1 = pos[0] + b[0], pos[1] + b[1], pos[0] + b[2], pos[1] + b[3]
                cx0, cy0, cx1, cy1 = max(bx0, xx0), max(by0, yy0), min(bx1, xx1), min(by1, yy1)
                if cx1 > cx0 and cy1 > cy0: m[cy0:cy1, cx0:cx1] = (l[cy0 - yy0:cy1 - yy0, cx0 - xx0:cx1 - xx0] > 0.3)
                out.append((lab, m))
            return out
        if k < 0.62:    # "tr" in a font, then maybe a wave
            fname = R.choice(ITALIC); size = int(R.uniform(34, 62)); a = text_alpha("tr", fname, size, R, bold=R.choice([0, 0, 1])); 
            if a is None: return out
            a = rot_shear(a, R, 3, 0.12); hh = R.uniform(0.9, 1.9) * SP; a = cv2.resize(a, None, fx=hh / a.shape[0] * R.uniform(0.9, 1.1), fy=hh / a.shape[0], interpolation=cv2.INTER_AREA)
            wv = None
            if R.random() < 0.55:
                L = R.choice([R.uniform(1.0, 3.0), R.uniform(3.0, 12.0), R.uniform(8.0, 24.0)]) * SP; wv = wave_alpha(L, R)
            gap = R.uniform(0.0, 0.3) * SP; wtot = a.shape[1] + (gap + wv.shape[1] if wv is not None else 0); htot = max(a.shape[0], wv.shape[0] if wv is not None else 0)
            pos = self.place_free(ink, int(htot), int(wtot), stf, R)
            if pos is None: return out
            xs, ys = pos; res = []
            r = self.paste(win, a, xs, ys + int((htot - a.shape[0]) * R.uniform(0.3, 1.0)), R, dark=R.uniform(0.7, 1.0))
            if r is not None:
                (x0_, y0_, x1_, y1_), l = r; m = np.zeros((WH, WW), bool); m[y0_:y1_, x0_:x1_] = l > 0.3; out.append(("tr", m))
            if wv is not None:
                yw = ys + int((htot - wv.shape[0]) * R.uniform(0.2, 0.9)); r = self.paste(win, wv, xs + a.shape[1] + int(gap), yw, R, dark=R.uniform(0.45, 1.0))
                if r is not None:
                    (x0_, y0_, x1_, y1_), l = r; m = np.zeros((WH, WW), bool); m[y0_:y1_, x0_:x1_] = l > 0.15; out.append(("wave", m))
            return out
        if k < 0.78:    # a zigzag alone (a mordente / a short trill)
            wv = wave_alpha(R.uniform(1.0, 3.2) * SP, R, "zig"); pos = self.place_free(ink, wv.shape[0], wv.shape[1], stf, R)
            if pos is None: return out
            r = self.paste(win, wv, pos[0], pos[1], R)
            if r is not None:
                (x0_, y0_, x1_, y1_), l = r; m = np.zeros((WH, WW), bool); m[y0_:y1_, x0_:x1_] = l > 0.15; out.append(("wave", m))
            return out
        # hard negatives: text with "tr", other text, an arpegio, dotted lines
        if k < 0.92:
            txt = R.choice(WORDS); a = text_alpha(txt, R.choice(ROMAN), int(R.uniform(30, 56)), R, bold=R.choice([0, 0, 1]))
            if a is None: return out
            a = rot_shear(a, R, 1.5, 0.05)
            if a.shape[0] > 2.4 * SP: a = cv2.resize(a, None, fx=2.4 * SP / a.shape[0], fy=2.4 * SP / a.shape[0], interpolation=cv2.INTER_AREA)
            pos = self.place_free(ink, a.shape[0], a.shape[1], stf, R, above=R.random() < 0.6)
            if pos is not None: self.paste(win, a, pos[0], pos[1], R)
            return out
        if k < 0.97:
            a = vwave_alpha(R.uniform(1.5, 6.0) * SP, R); pos = self.place_free(ink, a.shape[0], a.shape[1], stf, R, above=False)
            if pos is not None: self.paste(win, a, pos[0], pos[1], R)
            return out
        L = R.uniform(2, 14) * SP; a = np.zeros((6, int(L)), np.float32); step = R.uniform(8, 18)
        for xx in np.arange(0, L, step): a[2:4, int(xx):int(xx + step * R.uniform(0.3, 0.6))] = 1.0
        pos = self.place_free(ink, 6, int(L), stf, R)
        if pos is not None: self.paste(win, a, pos[0], pos[1], R)
        return out

    def __call__(self, R):
        D = self.D; win, pos, ign, stf, paper, src = self.source(R); win = win.astype(np.float32)
        thr = 0.62 * paper; ink = (win < thr).astype(np.float32); ink = cv2.blur(ink, (15, 9))
        tgt = np.zeros((2, WH, WW), bool); w = np.ones((WH, WW), np.float32)
        base_ink = win < thr
        for lab, b in pos:
            x0, y0, x1, y1 = [int(round(v)) for v in b]; x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(WW, x1), min(WH, y1)
            if x1 <= x0 or y1 <= y0: continue
            m = np.zeros((WH, WW), bool); m[y0:y1, x0:x1] = base_ink[y0:y1, x0:x1]; tgt[0 if lab == "tr" else 1] |= m
        for g in ign:
            x0, y0, x1, y1 = [int(round(v)) for v in g]; w[max(y0, 0):max(min(y1, WH), 0), max(x0, 0):max(min(x1, WW), 0)] = 0
        nd = 0 if src in ("synneg",) and R.random() < 0.5 else (R.choice([1, 1, 2, 3]) if R.random() < 0.65 else 0)
        for _ in range(nd):
            for lab, m in self.draw_sign(win, ink, stf, R, paper, D): tgt[0 if lab == "tr" else 1] |= m
            ink = cv2.blur((win < thr).astype(np.float32), (15, 9))
        win = win + R.gauss(0, 1) * 0 + np.random.randn(*win.shape).astype(np.float32) * R.uniform(0, 3.0)
        if R.random() < 0.4: win = np.clip(win * R.uniform(0.85, 1.05) + R.uniform(-10, 10), 0, 255)
        win = np.clip(win, 0, 255).astype(np.uint8)
        if R.random() < 0.15: win = cv2.GaussianBlur(win, (0, 0), R.uniform(0.4, 1.0))
        y = np.stack([cv2.resize((tgt[k] > 0).astype(np.uint8), (WW // 2, WH // 2), interpolation=cv2.INTER_AREA) > 0 for k in range(2)]).astype(np.float32)
        wt = cv2.resize(w, (WW // 2, WH // 2), interpolation=cv2.INTER_AREA); wt = (wt > 0.99).astype(np.float32)
        ring = cv2.dilate(y.max(0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0; wt[ring & (y.max(0) < 0.5)] = 0.0
        return win, y, wt


if __name__ == "__main__":
    D = Data(); print(len(D.real), "real crops", len(D.real_pos), "real positives", len(D.patches), "patches", len(D.syn_pos), "syn pos", len(D.syn_neg), "syn neg")
    R = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0); np.random.seed(0); g = Gen(D); tiles = []
    for _ in range(24):
        win, y, wt = g(R); im = cv2.cvtColor(win, cv2.COLOR_GRAY2BGR); t0 = cv2.resize(y[0], (WW, WH), interpolation=cv2.INTER_NEAREST) > 0; t1 = cv2.resize(y[1], (WW, WH), interpolation=cv2.INTER_NEAREST) > 0
        im[t0] = (0, 0, 255); im[t1] = (255, 0, 0); im[cv2.resize(wt, (WW, WH), interpolation=cv2.INTER_NEAREST) == 0] //= 2
        tiles.append(cv2.resize(im, (WW // 2, WH // 2)))
    rows = [np.hstack(tiles[i:i + 4]) for i in range(0, 24, 4)]; (K.WEIGHTS).mkdir(parents=True, exist_ok=True); cv2.imwrite(str(K.WEIGHTS / "gen.png"), np.vstack(rows)); print("wrote", K.WEIGHTS / "gen.png")
