# Copied from aitu-backend/ocr/lab/granular/det/figuras/ink.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Ink helpers of the Figuras sueltas detector: the ink of an image, the staff-line-free ink, places on the pentagrama, the palo's run of ink."""
from __future__ import annotations
import math
import cv2, numpy as np
from scipy.ndimage import map_coordinates
from ..claves import rules as R
from . import fast as FK
from ... import tiles as T

FAST = True  # ``ledger_response`` with the compiled interpolation of ``figuras/fast.py`` (the same float32 bytes; scipy runs for points outside the image) and ``ledgers`` remembered per image; False: the old code
SP = 24.0
LSTEP = 0.05
LOCAL = True
LEDGER_W = 0.35   # width of the strip beside the head (spaces)
LEDGER_PRIOR = 20.0   # grey levels per space that a ledger line stands off its expected place (one spacing from the last line)
LEDGER_GAP, LEDGER_OUTER, LEDGER_THR = 0.65, 1.0, 40.0   # as lab/ocrs/layer1_staff.LEDGER


class Ink:
    """the ink of one image (grey uint8, 24 px per space) with the staffs (list of ``claves.rules.Staff``)"""

    def __init__(self, img: np.ndarray, staffs):
        self.img = img; self.staffs = staffs or []; self.H, self.W = img.shape
        self.nl, self.ink, self.thr, self.lw = R.nl_of(img, self.staffs)
        self.loose = img < min(205, self.thr + 40); self.inkf = 255.0 - img.astype(np.float32); self.faint = img < min(238, self.thr + 85)

    # ------------------------------------------------------------------ places (the ledger lines counted on the ink, as ``lab/ocrs/layer1_staff.py`` does it: a chain from the staff's outer line)
    def lines_at(self, i, x):
        s = self.staffs[i]; return [s._at(k, x) for k in range(5)]

    def ledger_response(self, x, sp, y0, y1, hw=None):
        """contrast of a row over the rows 0.3 sp above and below it, beside the head (0.65 .. 1.15 sp from its centre) on both sides; the weaker side counts"""
        ys = np.arange(y0, y1, sp * LSTEP); ext = sp * 0.3; sides = []
        for sgn in (-1, 1):
            g = LEDGER_GAP * sp if hw is None else hw + 0.6; xs = x + sgn * np.arange(g, g + LEDGER_W * sp, 2.0); xs = xs[(xs >= 0) & (xs < self.W)]
            if len(xs) < 3: sides.append(np.full(len(ys), -1e3)); continue
            if FAST:
                f = FK.side(self.inkf, xs, ys, ext)
                if f is not None:
                    if FK.SHADOW:
                        q = self._side_scipy(xs, ys, ext); np.savez("/tmp/claude-1000/s/154818577961/scratchpad/bad.npz", inkf=self.inkf, xs=xs, ys=ys, ext=ext) if not np.array_equal(f.view(np.int32), q.view(np.int32)) else None; assert np.array_equal(f.view(np.int32), q.view(np.int32)), f"shadow: ledger_response differs {xs} {ys[:3]} {ys[-3:]} ext={ext} H={self.H} W={self.W} bad={np.nonzero(f.view(np.int32) != q.view(np.int32))[0][:5]} {f[:3]} {q[:3]} {q.dtype}"
                    sides.append(f); continue
            S = lambda yy: map_coordinates(self.inkf, [np.repeat(yy[:, None], len(xs), 1), np.broadcast_to(xs.astype(np.float32)[None, :], (len(yy), len(xs)))], order=1, mode="nearest").mean(1)
            sides.append(S(ys) - 0.5 * (S(ys - ext) + S(ys + ext)))
        return ys, np.minimum(sides[0], sides[1])

    def _side_scipy(self, xs, ys, ext):
        S = lambda yy: map_coordinates(self.inkf, [np.repeat(yy[:, None], len(xs), 1), np.broadcast_to(xs.astype(np.float32)[None, :], (len(yy), len(xs)))], order=1, mode="nearest").mean(1)
        return S(ys) - 0.5 * (S(ys - ext) + S(ys + ext))

    def ledgers(self, i, x, direction, n_max, hw=None):
        """chain of ledger lines of staff i at x on one side (+1 below, -1 above): (ys, found, step); remembered per image (the same point is placed again by every reader)"""
        if not FAST: return self._ledgers(i, x, direction, n_max, hw)
        memo = self.__dict__.setdefault("_ledgers_memo", {}); key = (type(self), tuple(self.lines_at(i, x)), x, direction, n_max, hw); r = memo.get(key)  # (what ``_ledgers`` reads of the staff: its five lines at x; a view with another ``ledger_response`` shares this dict: the class is in the key)
        if r is None:
            r = memo[key] = self._ledgers(i, x, direction, n_max, hw)
        if FK.SHADOW: assert repr(r) == repr(self._ledgers(i, x, direction, n_max, hw)), "shadow: ledgers differs"
        return list(r[0]), list(r[1]), r[2]

    def _ledgers(self, i, x, direction, n_max, hw=None):
        ln = self.lines_at(i, x); sp = (ln[4] - ln[0]) / 4.0; edge = ln[4] if direction > 0 else ln[0]
        ys, found, step = [edge], [True], sp; yp, miss = edge, 0
        for n in range(1, n_max + 1):
            lo, hi = (0.75 * sp, 1.4 * sp) if n == 1 else (step - 0.3 * sp, step + 0.3 * sp)
            a, b = yp + direction * lo, yp + direction * hi; y0, y1 = (a, b) if direction > 0 else (b, a)
            if y1 < 0 or y0 > self.H: break
            yy, r = self.ledger_response(x, sp, max(y0, 0.0), min(y1, self.H - 1.0), hw)
            if len(yy) == 0: break
            exp = yp + direction * (sp if n == 1 else step); j = int(np.argmax(r - LEDGER_PRIOR * np.abs(yy - exp) / sp))
            if r[j] >= LEDGER_THR:
                y = float(yy[j]); step = 0.5 * step + 0.5 * abs(y - yp) if n > 1 else abs(y - yp); step = float(np.clip(step, 0.92 * sp, 1.12 * sp)); ys.append(y); found.append(True); yp, miss = y, 0
            else:
                miss += 1; yp = yp + direction * (step if n > 1 else sp); ys.append(yp); found.append(False)
                if miss >= 2: break
        return ys, found, step

    def place_in(self, i, led, x, y):
        ln = self.lines_at(i, x); sp = (ln[4] - ln[0]) / 4.0
        if ln[0] <= y <= ln[4]:
            k = int(np.clip(np.searchsorted(ln, y) - 1, 0, 3)); f = (y - ln[k]) / max(ln[k + 1] - ln[k], 1e-6); return 8 - 2 * (k + f)
        d = 1 if y > ln[4] else -1
        if led is None: led = ([ln[4] if d > 0 else ln[0]], [True], sp)
        ys, found, step = led; ys = np.array(ys); k = int(np.argmin(np.abs(ys - y)))
        st = (abs(ys[k] - ys[k - 1]) if (k >= 1 and found[k] and found[k - 1]) else step) if len(ys) > 1 else sp
        base = (-2 * k) if d > 0 else (8 + 2 * k); off = (y - ys[k]) / (0.5 * st)
        return base - off

    def local_place(self, i, x, y, hw, pl):
        """a head near a ledger line: the line nearest the head found on the ink beside it (no chain, no prior), counted from the staff's edge by the spacing, and the head's place from it: a head that rests on
        a line (its centre half a step above it) is the place above that line, whatever the chain from the staff's edge found"""
        ln = self.lines_at(i, x); sp = (ln[4] - ln[0]) / 4.0; top = y < ln[0]
        yy, r = self.ledger_response(x, sp, max(0.0, y - 0.9 * sp), min(self.H - 1.0, y + 0.9 * sp), hw)
        if len(yy) == 0: return pl
        ok = np.nonzero(r >= LEDGER_THR)[0]
        if len(ok) == 0: return pl
        j = ok[int(np.argmin(np.abs(yy[ok] - y)))]
        # the peak of that line
        a = j
        while a > 0 and r[a - 1] >= r[a] and r[a - 1] >= LEDGER_THR: a -= 1
        b = j
        while b < len(r) - 1 and r[b + 1] >= r[b] and r[b + 1] >= LEDGER_THR: b += 1
        yl = float(yy[a + int(np.argmax(r[a:b + 1]))]); edge = ln[0] if top else ln[4]; n = abs(edge - yl) / sp
        if abs(n - round(n)) > 0.3 or round(n) < 1: return pl
        base = 8 + 2 * round(n) if top else -2 * round(n)
        return int(base + round((yl - y) / (0.5 * sp)))

    def chain(self, i, x, y, hw=None):
        t, _, b = self.lines_at(i, x)[0], 0, self.lines_at(i, x)[4]; sp = (b - t) / 4.0
        if t <= y <= b: return None
        d = 1 if y > b else -1; n = int(math.ceil(abs(y - (b if d > 0 else t)) / sp)) + 1
        return self.ledgers(i, x, d, min(max(n, 1), 9), hw)

    def place(self, x: float, y: float, detail: bool = False, hw=None):
        """(pentagrama index, place in half spaces from the bottom line) of a point: the nearest pentagrama (between two, the one whose ledger stack reaches the point).
        ``detail``: also (ledger lines needed up to the point, ledger lines found among them)"""
        c = [i for i, s in enumerate(self.staffs) if s.x0 - 40 <= x <= s.x1 + 40]
        if not c: return (None, None, 0, 0, 0.0) if detail else (None, None)
        d = {}
        for i in c:
            ln = self.lines_at(i, x); sp = (ln[4] - ln[0]) / 4.0; d[i] = max(ln[0] - y, y - ln[4], 0.0) / sp
        order = sorted(c, key=lambda i: d[i]); si = order[0]; chains = {}
        if len(order) > 1 and d[order[1]] - d[si] < 1.5 and d[si] > 0.4:
            cand = []
            for i in order[:2]:
                led = self.chain(i, x, y, hw) if d[i] > 0 else None; chains[i] = led; miss = 0
                if led is not None: miss = sum(1 for n in range(1, int(math.floor(d[i] + 0.25)) + 1) if not (n < len(led[1]) and led[1][n]))
                cand.append((miss, d[i], i))
            cand.sort(); si = cand[0][2]
        led = (chains.get(si) or self.chain(si, x, y, hw)) if d[si] > 0 else None
        pl = int(round(self.place_in(si, led, x, y)))
        if LOCAL and d[si] > 0.3 and hw is not None and led is not None and not led[1][int(np.argmin(np.abs(np.array(led[0]) - y)))]: pl = self.local_place(si, x, y, hw, pl)   # the nearest line of the chain was only estimated: look for the real one beside the head
        if not detail: return si, pl
        need = 0 if 0 <= pl <= 8 else (pl - 8) // 2 if pl > 8 else (-pl) // 2
        got = sum(1 for n in range(1, need + 1) if led is not None and n < len(led[1]) and led[1][n])
        return si, pl, need, got, float(self.place_in(si, led, x, y))

    @property
    def nlf(self):
        """the faint ink (a fainter level than ``loose``) with the staff lines taken out: the tails of faint flags"""
        if getattr(self, '_nlf', None) is None: self._nlf = R.T.remove_lines(self.faint, R.lines_of(self.staffs), self.lw) if self.staffs else self.faint
        return self._nlf

    @property
    def nll(self):
        """the loose ink (threshold + 40, as the matcher measured the flags) with the staff lines taken out"""
        if getattr(self, '_nll', None) is None: self._nll = R.T.remove_lines(self.loose, R.lines_of(self.staffs), self.lw) if self.staffs else self.loose
        return self._nll

    def line_weight(self) -> float:
        """ink weight of a staff line (px of black across it, median over the five lines of every pentagrama sampled along it); the unit of ``stroke_weight``"""
        if getattr(self, '_lweight', None) is None:
            ws = []
            for s in self.staffs:
                for x in range(int(s.x0) + 10, int(s.x1) - 10, 40):
                    for k in range(5):
                        y = int(round(s._at(k, x)))
                        if 6 <= y < self.H - 6: ws.append(float(self.inkf[y - 5:y + 6, x].sum()) / 255.0)
            self._lweight = float(np.median(ws)) if ws else 0.0
        return self._lweight

    def stroke_weight(self, x: float, y0: float, y1: float, boxes=(), half: int = 5):
        """ink weight (px of black across the stroke, 255 = 1 px) of a vertical stroke at x between y0 and y1: the median over rows that are 8 px clear of the boxes and 4 px clear of staff lines; None with fewer than 4 rows"""
        out = []; xi = int(round(x)); a, b = max(0, xi - half), min(self.W, xi + half + 1)
        lines = [(s, k) for s in self.staffs for k in range(5) if s.x0 - 4 <= x <= s.x1 + 4]
        for y in range(max(0, int(y0)) + 4, min(self.H, int(y1)) - 4, 2):
            if any(bx[1] - 8 <= y <= bx[3] + 8 and bx[0] - 10 <= x <= bx[2] + 10 for bx in boxes): continue
            if any(abs(s._at(k, x) - y) <= 4 for s, k in lines): continue
            out.append(float(self.inkf[y, a:b].sum()) / 255.0)
        return float(np.median(out)) if len(out) >= 4 else None

    def stem_run(self, x: float, ya: float, yb: float, up: bool) -> float:
        """fraction of the rows between ya and yb where the stem's column holds ink (the column nearest x that has ink, searched +- 3 px)"""
        a, b = int(min(ya, yb)), int(max(ya, yb)); a, b = max(0, a), min(self.H, b)
        if b - a < 2: return 1.0
        best = 0.0
        for dx in (0, -1, 1, -2, 2, -3, 3):
            xx = int(round(x)) + dx
            if 0 <= xx < self.W: best = max(best, float(self.loose[a:b, xx].mean()))
        return best

    def on_line(self, x: float, y: float) -> bool:
        """is the row y inside the band of a staff line at x (or a ledger line: a long thin horizontal run through the row)"""
        half = self.lw // 2 + 2
        for s in self.staffs:
            if not (s.x0 - 4 <= x <= s.x1 + 4): continue
            for k in range(5):
                if abs(s._at(k, x) - y) <= half: return True
        # a ledger line: ink on both sides of the stem at the row, 4 to 12 px away
        xi = int(round(x)); a, b = max(0, xi - 12), min(self.W, xi + 13)
        row = self.loose[int(y)]
        return bool(row[a:max(a, xi - 5)].mean() > 0.8 if xi - 5 > a else False) and bool(row[min(b, xi + 6):b].mean() > 0.8 if b > xi + 6 else False)
