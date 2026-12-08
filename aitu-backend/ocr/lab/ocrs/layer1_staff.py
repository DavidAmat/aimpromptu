"""Layer 1, the PLACE of a head from the ink (subphase 3.1.4, rounds h-r1 / h-r2).

The segmenter gives five lines per pentagrama as two straight lines (left / right end). They are often 0.1-0.3 staff space off the ink and a
head near a rounding boundary (half a place = 0.25 sp) lands one place away; heads on ledger lines are off by one the most. This module puts the
place computation on the ink of the crop (no truth, no model):

- `refit_staff` moves the five lines of a pentagrama onto the crop's ink: a common shift and slope (skew) fitted robustly on windows along x (the
  median over the columns of a window, so heads, beams, text and stems on the lines do not count). A pentagrama whose x range stops short of the
  crop's compases is first extended along its own lines (`extend_staff`). It returns a dict in the segmenter's format (`x0 x1 yl yr role`), so every
  function of `lab/train/heads/eval.py` (`_ys`) keeps working.
- `find_ledgers` finds the ledger lines above or below a pentagrama at one x as a chain from the staff's outer line, on the ink beside the head (the head
  itself is skipped; the spacing of the chain is the one measured: ledger lines are often printed 1.1 sp apart); `place_in` counts the place of a head
  outside the staff from the nearest line of the chain, inside it by interpolation between the refit lines.
- `Geometry.place(x, y)` -> (pentagrama index, place, float place); the pentagrama of a head between two pentagramas is the one whose ledger stack reaches
  it, else the nearest. `Geometry.chain` gives the chain the place was counted on.
- `foreign_staves` (round r2) finds five-line sets on the ink that are not one of the crop's pentagramas (a footnote example, an ossia that is not in
  the context) and are not a stack of ledger lines; `in_region` then cuts the heads halfway to them. `build(img, own, foreign, xr, foreign_ink=True)`.
- `net_heads(dets, geo)` is `heads/eval.net_heads` with all of the above (D2's detections at 12 px per space -> (staff, place, small, kind, score, x, y)).

Measure: `lab/train/audit/heads_audit.py --stage measure --staff refit[,foreign] --dets <cached D2 dets>`, `--stage round` for the summary.

Coordinates are crop pixels at 24 px per staff space. Places: 0 = bottom line, 8 = top line, 2 per line (odd = space), ledger places extend the rule.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.ndimage import map_coordinates

SP = 24.0
STEP = 0.05  # shift grid (staff spaces)
# Ledger lines are looked for in strips beside the head (staff spaces from its centre: `gap` .. `outer`), a line counts when both sides show contrast >= `thr`
# (grey levels). `est_penalty`: an estimated ledger line (none found on the ink) counts this many steps farther than a found one when the nearest
# line is chosen; 0 = off (dev: no gain).
LEDGER = {'gap': 0.65, 'outer': 1.0, 'thr': 40.0, 'est_penalty': 0.0}


# ------------------------------------------------------------------ helpers

def ys_of(s, x):
    """The five line y of staff `s` (segmenter format) at x (clamped to the staff's x range)."""
    t = min(max((x - s["x0"]) / max(s["x1"] - s["x0"], 1.0), 0.0), 1.0)
    return [a + (b - a) * t for a, b in zip(s["yl"], s["yr"])]


def sp_of(s, x=None):
    ln = ys_of(s, s["x0"] if x is None else x)
    return (ln[4] - ln[0]) / 4.0


def to_ink(img):
    """Grey image (255 = paper) -> float ink (0 = paper, 255 = black)."""
    return 255.0 - img.astype(np.float32)


def _sample_rows(ink, ys, xs):
    """ink at (ys[j, i], xs[i]) with bilinear interpolation; ys (J, N), xs (N,)."""
    xx = np.broadcast_to(xs[None, :], ys.shape)
    return map_coordinates(ink, [ys, xx], order=1, mode="nearest")


def _parabola(v, j):
    """Sub-step position of the peak of v around index j."""
    if 0 < j < len(v) - 1:
        a, b, c = v[j - 1], v[j], v[j + 1]
        den = a - 2 * b + c
        if den < -1e-9:
            return j + 0.5 * (a - c) / den
    return float(j)


# ------------------------------------------------------------------ (a) refit of the five lines

@dataclass
class RefitInfo:
    shift_sp: float = 0.0  # shift at the middle of the staff (sp, + = down)
    slope_sp: float = 0.0  # shift at the right end minus at the left end (sp)
    windows: int = 0  # windows along x that were confident
    ok: bool = False


def _line_profile(ink, s, xs, span, sp):
    """Contrast of each of the five lines of `s` over the paper 0.3 sp above and below, at shifts -span..span (steps of STEP sp) from the line.
    -> (shifts, array (5 lines, J shifts, N columns))."""
    shifts = np.arange(-span, span + 1e-9, STEP)
    L = np.array([ys_of(s, x) for x in xs])  # N, 5
    out = np.zeros((5, len(shifts), len(xs)), np.float32)
    m = int(round(0.3 / STEP))
    ext = np.arange(-span - 0.3 - STEP, span + 0.3 + STEP + 1e-9, STEP)
    i0 = int(round((-span - ext[0]) / STEP))  # index in ext of shift -span
    for k in range(5):
        v = _sample_rows(ink, L[:, k][None, :] + ext[:, None] * sp, xs.astype(np.float32))  # (E, N)
        for j in range(len(shifts)):
            c = i0 + j
            out[k, j] = v[c] - 0.5 * (v[c - m] + v[c + m])
    return shifts, out


def extend_staff(s, xr, margin=1.0, min_len=20.0):
    """A pentagrama whose x range (the segmenter's) stops short of the crop's compases is extended along its own straight lines to cover `xr` +- `margin`
    spaces (a staff shorter than `min_len` spaces is too short to extrapolate: left as it is)."""
    sp = sp_of(s)
    a, b = s["x0"], s["x1"]
    na, nb = min(a, xr[0] - margin * sp), max(b, xr[1] + margin * sp)
    if (na >= a and nb <= b) or (b - a) < min_len * sp:
        return s
    t = lambda x: (x - a) / (b - a)
    f = lambda x: [yl + (yr - yl) * t(x) for yl, yr in zip(s["yl"], s["yr"])]
    return {**s, "x0": na, "x1": nb, "yl": f(na), "yr": f(nb)}


def refit_staff(ink, s, span=0.6, win=4.0, slope=True, min_conf=12.0, xr=None):
    """Move the five lines of staff `s` (segmenter format) onto the ink: a common shift and a slope (skew). -> (new staff dict, RefitInfo). The staff is
    returned as it came when it is shorter than 6 spaces or no window is confident.

    Windows of `win` staff spaces along the staff (half overlapping): each one gives the shift (+-`span` sp) at which the five lines together have the most
    contrast over the paper 0.3 sp above and below (the MEDIAN over the columns of the window, so heads, beams, text and stems on the lines do not count)
    and a confidence (peak minus median of the curve). A Tukey-IRLS line through the confident windows gives shift and slope. One line per pentagrama
    (not one per staff line, not a curve) is enough: measured, per-line offsets made it worse and after the line fit only 0.6 % of the pentagramas have a
    window more than 0.15 sp from it."""
    H, W = ink.shape
    if xr is not None:
        s = extend_staff(s, xr)
    sp = sp_of(s)
    a, b = max(int(s["x0"]), 0), min(int(s["x1"]), W - 1)
    if b - a < 6 * sp:
        return s, RefitInfo()
    wpx = int(win * sp)
    xs_all = np.arange(a, b, 2).astype(np.float32)
    shifts, prof = _line_profile(ink, s, xs_all, span, sp)  # (5, J, N)
    P, X, C = [], [], []  # per window: best common shift, x, confidence
    for st in list(range(a, b - wpx + 1, wpx // 2)) or [a]:
        sel = (xs_all >= st) & (xs_all < st + wpx)
        if sel.sum() < 8:
            continue
        tot = np.median(prof[:, :, sel], axis=2).sum(0)  # (J,) median over x of each line's contrast, summed over the lines
        j = int(np.argmax(tot))
        P.append(float(shifts[0] + _parabola(tot, j) * STEP))
        X.append(float(xs_all[sel].mean()))
        C.append(float(tot[j] - np.median(tot)) / 5.0)
    if not P:
        return s, RefitInfo()
    P, X, C = np.array(P), np.array(X), np.array(C)
    good = C >= min_conf
    if good.sum() < 1:
        return s, RefitInfo()
    t = (X - 0.5 * (s["x0"] + s["x1"])) / max(s["x1"] - s["x0"], 1.0)  # -0.5 at the left end of the staff, +0.5 at the right end
    w = np.where(good, C, 0.0)
    c0, c1 = float(np.average(P[good], weights=w[good])), 0.0
    if slope and good.sum() >= 3 and (t[good].max() - t[good].min()) > 0.3:
        c = np.array([float(np.average(P[good], weights=w[good])), 0.0])
        for _ in range(8):
            r = P - (c[0] + c[1] * t)
            sc = max(1.4826 * np.median(np.abs(r[good])), 0.03)
            u = np.clip(r / (4.685 * sc), -1, 1)
            wt = w * (1 - u ** 2) ** 2
            if wt[good].sum() < 1e-6:
                break
            A = np.stack([np.ones_like(t), t], 1) * np.sqrt(wt)[:, None]
            c, *_ = np.linalg.lstsq(A[good], (P * np.sqrt(wt))[good], rcond=None)
        if abs(c[1]) <= 0.5:  # a slope that moves an end by more than half a space is not a skew
            c0, c1 = float(c[0]), float(c[1])
    info = RefitInfo(shift_sp=c0, slope_sp=c1, windows=int(good.sum()), ok=True)
    yl = [y + (c0 - 0.5 * c1) * sp for y in s["yl"]]
    yr = [y + (c0 + 0.5 * c1) * sp for y in s["yr"]]
    return {**s, "yl": yl, "yr": yr}, info


# ------------------------------------------------------------------ (b) ledger lines

@dataclass
class Ledger:
    """The ledger lines on one side of one pentagrama at one x, as a chain from the staff's outer line: `ys[0]` is that line, `ys[n]` the n-th ledger
    line (found on the ink, or estimated at the last spacing when the ink shows none: `found[n]` False). `step` = spacing (px) of the chain."""
    direction: int
    ys: list
    found: list
    step: float


def ledger_response(ink, x, sp, y0, y1, half_width=None, gap=None):
    """Response of a ledger line at rows y0..y1 (step 1/20 sp) next to x: contrast of the row over the rows 0.3 sp above and below, measured left and
    right of the head (x -+ gap..half_width + 0.15 sp, the head itself is skipped); the weaker side counts. -> (ys, response)."""
    H, W = ink.shape
    gap = LEDGER['gap'] if gap is None else gap
    half_width = LEDGER['outer'] - 0.15 if half_width is None else half_width
    ys = np.arange(y0, y1, sp * STEP)
    ext = sp * 0.3
    sides = []
    for sgn in (-1, 1):
        xs = x + sgn * np.arange(gap * sp, (half_width + 0.15) * sp, 2.0)
        xs = xs[(xs >= 0) & (xs < W)]
        if len(xs) < 3:
            sides.append(np.full(len(ys), -1e3))
            continue
        c = _sample_rows(ink, np.repeat(ys[:, None], len(xs), 1), xs.astype(np.float32)).mean(1)
        up = _sample_rows(ink, np.repeat((ys - ext)[:, None], len(xs), 1), xs.astype(np.float32)).mean(1)
        dn = _sample_rows(ink, np.repeat((ys + ext)[:, None], len(xs), 1), xs.astype(np.float32)).mean(1)
        sides.append(c - 0.5 * (up + dn))
    return ys, np.minimum(sides[0], sides[1])


def find_ledgers(ink, s, x, direction, n_max=8, thr=None, miss_max=2):
    """Chain of ledger lines of staff `s` (a refit one) on one side (+1 below, -1 above) at x. Line n is searched within +-0.3 sp of the previous line
    plus the spacing so far (the first one 0.75-1.4 sp from the staff's outer line); the chain stops after `miss_max` lines in a row not found."""
    thr = LEDGER['thr'] if thr is None else thr
    ln = ys_of(s, x)
    sp = (ln[4] - ln[0]) / 4.0
    H = ink.shape[0]
    edge = ln[4] if direction > 0 else ln[0]
    ys, found, step = [edge], [True], sp
    y_prev, miss = edge, 0
    for n in range(1, n_max + 1):
        if n == 1:
            lo, hi = 0.75 * sp, 1.4 * sp
        else:
            lo, hi = step - 0.3 * sp, step + 0.3 * sp
        a, b = y_prev + direction * lo, y_prev + direction * hi
        y0, y1 = (a, b) if direction > 0 else (b, a)
        if y1 < 0 or y0 > H:
            break
        yy, r = ledger_response(ink, x, sp, max(y0, 0.0), min(y1, H - 1.0))
        if len(yy) == 0:
            break
        j = int(np.argmax(r))
        if r[j] >= thr:
            y = float(yy[j] + (_parabola(r, j) - j) * sp * STEP)
            step = 0.5 * step + 0.5 * abs(y - y_prev) if n > 1 else abs(y - y_prev)
            ys.append(y)
            found.append(True)
            y_prev, miss = y, 0
        else:
            miss += 1
            y_prev = y_prev + direction * (step if n > 1 else sp)
            ys.append(y_prev)
            found.append(False)
            if miss >= miss_max:
                break
    return Ledger(direction, ys, found, step)


# ------------------------------------------------------------------ (c) place

def place_in(s, led, x, y):
    """Float place of the point (x, y) for staff `s`: piecewise linear on the five lines inside the staff (so a line that is off its neighbours is
    respected); outside, counted from the nearest line of the ledger chain `led` (found lines count; the estimated ones too, so a hole in a stack is
    bridged). With no ledger chain the staff's outer line and the staff's own space are the reference."""
    ln = ys_of(s, x)
    sp = (ln[4] - ln[0]) / 4.0
    if ln[0] <= y <= ln[4]:
        k = int(np.clip(np.searchsorted(ln, y) - 1, 0, 3))
        f = (y - ln[k]) / max(ln[k + 1] - ln[k], 1e-6)
        return 8 - 2 * (k + f)
    if led is None:
        led = Ledger(1 if y > ln[4] else -1, [ln[4] if y > ln[4] else ln[0]], [True], sp)
    d = led.direction
    ys = np.array(led.ys)
    found = np.array(led.found)
    k = int(np.argmin(np.abs(ys - y) + np.where(found, 0.0, LEDGER['est_penalty'] * led.step)))
    # distance in places from line k: half a spacing per place; the spacing near line k is the chain's own step (k >= 1) or the staff's
    step = led.step if len(ys) > 1 else sp
    if k >= 1:
        step = abs(ys[k] - ys[k - 1]) if led.found[k] and led.found[k - 1] else led.step
    base = (-2 * k) if d > 0 else (8 + 2 * k)
    off = (y - ys[k]) / (0.5 * step)
    return base - off if d > 0 else base - off


@dataclass
class Geometry:
    """The place computation for one crop: the refit own pentagramas, the foreign ones, the x range of the compases."""
    ink: np.ndarray
    own: list
    foreign: list
    xr: tuple
    ledger: bool = True
    infos: list = field(default_factory=list)

    def band(self, si, x):
        ln = ys_of(self.own[si], x)
        return ln[0], ln[4], (ln[4] - ln[0]) / 4.0

    def chain(self, si, x, y):
        """The ledger chain of staff si on the side of y, long enough to pass y (None inside the staff band)."""
        t, b, sp = self.band(si, x)
        if t <= y <= b:
            return None
        direction = 1 if y > b else -1
        n = int(math.ceil(abs(y - (b if direction > 0 else t)) / sp)) + 1
        return find_ledgers(self.ink, self.own[si], x, direction, n_max=min(max(n, 1), 9))

    def place(self, x, y):
        """-> (pentagrama index, place, float place). The pentagrama is the nearest one (distance to the staff band); between two pentagramas whose
        distances differ by less than 1.5 sp, the one whose ledger stack reaches the head wins (the lines 1..n up to the head are all found)."""
        d = []
        for i in range(len(self.own)):
            t, b, sp = self.band(i, x)
            d.append(max(t - y, y - b, 0.0) / sp)
        order = np.argsort(d)
        si = int(order[0])
        chains = {}
        if self.ledger and len(order) > 1 and d[int(order[1])] - d[si] < 1.5 and d[si] > 0.4:
            cand = []
            for i in order[:2]:
                i = int(i)
                led = self.chain(i, x, y) if d[i] > 0 else None
                chains[i] = led
                miss = 0
                if led is not None:
                    need = int(math.floor(d[i] + 0.25))
                    miss = sum(1 for n in range(1, need + 1) if not (n < len(led.found) and led.found[n]))
                cand.append((miss, d[i], i))
            cand.sort()
            si = cand[0][2]
        led = None
        if self.ledger and d[si] > 0:
            led = chains.get(si) or self.chain(si, x, y)
        pf = place_in(self.own[si], led, x, y)
        return si, int(round(pf)), pf


def build(img, own, foreign, xr, refit=True, slope=True, ledger=True, foreign_ink=False, extend=True):
    """Geometry of a crop from its grey image and the segmenter's layout (`eval.layout`)."""
    ink = to_ink(img)
    new, infos = [], []
    for s in own:
        if refit:
            n, inf = refit_staff(ink, s, slope=slope, xr=xr if extend else None)
        else:
            n, inf = s, RefitInfo()
        new.append(n)
        infos.append(inf)
    g = Geometry(ink, new, list(foreign), xr, ledger=ledger, infos=infos)
    if foreign_ink:
        g.foreign = list(foreign) + foreign_staves(ink, new, foreign, xr)
    return g


# ------------------------------------------------------------------ (r2) staves that are not the crop's own

def staff_segments(ink, sp, x0=0, x1=None, win=6.0, hop=3.0, min_cover=0.6, tol=0.15, sp_range=(0.55, 1.4)):
    """Five-line sets found on the ink, wherever they are: windows of `win` staff spaces (hop `hop`) along x; in each, the rows covered (after a horizontal
    opening of 2.5 sp, which removes heads, stems and text) over at least `min_cover` of the window are grouped into lines, and five lines at an even
    spacing (within `tol`, spacing `sp_range` x sp) make a segment. -> list of dicts (x0, x1, yl, yr, role='ink'): yl = yr = the five y."""
    H, W = ink.shape
    x1 = W if x1 is None else min(int(x1), W)
    binary = (ink > 110).astype(np.uint8)
    k = max(3, int(2.5 * sp))
    opened = np.empty_like(binary)
    cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)), dst=opened)
    wpx, hpx = int(win * sp), int(hop * sp)
    out = []
    for a in range(int(x0), max(int(x0) + 1, x1 - wpx + 1), hpx):
        prof = opened[:, a:a + wpx].mean(1)
        rows = np.nonzero(prof >= min_cover)[0]
        if len(rows) < 5:
            continue
        splits = np.nonzero(np.diff(rows) > 1)[0] + 1
        centers = [float(np.average(g, weights=prof[g])) for g in np.split(rows, splits)]
        used = set()
        for i in range(len(centers) - 4):
            if i in used:
                continue
            for j in range(i + 1, len(centers)):
                d = centers[j] - centers[i]
                if not (sp_range[0] * sp <= d <= sp_range[1] * sp):
                    continue
                chain = [i]
                for _ in range(4):
                    nxt = [m for m, c in enumerate(centers) if m not in used and abs(c - (centers[chain[-1]] + d)) <= tol * d]
                    if not nxt:
                        break
                    chain.append(min(nxt, key=lambda m: abs(centers[m] - (centers[chain[-1]] + d))))
                if len(chain) == 5:
                    ys = [centers[m] for m in chain]
                    out.append({"x0": float(a), "x1": float(min(a + wpx, W)), "yl": ys, "yr": list(ys), "role": "ink"})
                    used.update(chain)
                    break
    return out


def _merge_segments(segs, sp, gap, tol=0.35):
    """Windows that overlap or touch (`gap` px) and whose lines are within `tol` sp of each other are one staff: x0 of the first, x1 of the last, the
    lines of the first window at the left end and of the last at the right end."""
    out = []
    for g in sorted(segs, key=lambda g: g["x0"]):
        for m in out:
            if g["x0"] <= m["x1"] + gap and max(abs(a - b) for a, b in zip(g["yl"], m["yr"])) <= tol * sp:
                m["x1"], m["yr"] = g["x1"], list(g["yr"])
                break
        else:
            out.append({**g, "yl": list(g["yl"]), "yr": list(g["yr"])})
    return out


def foreign_staves(ink, own, known, xr=None, near=0.4, min_len=12.0):
    """Five-line sets on the ink that are none of the crop's own pentagramas (`own`, refit) nor one already `known` as foreign (the segmenter's other
    pentagramas): a footnote example, an ossia the context does not name. Windows (`staff_segments`) are merged into staves along x and kept when
    they run at least `min_len` spaces (a stack of ledger lines under a run of chords is five lines at one spacing but short), are not the same staff as
    a given one (at least three lines within `near` sp of that staff's lines at the segment's middle) and are not ledger lines of an own pentagrama
    (at least three lines on its ledger lattice, within 0.3 sp). -> segments in the staff dict format (x0, x1, yl, yr)."""
    sp = float(np.mean([sp_of(s) for s in own])) if own else SP
    found = staff_segments(ink, sp, x0=0 if xr is None else max(0, xr[0] - 2 * sp), x1=None if xr is None else xr[1] + 2 * sp)
    out = []
    for g in _merge_segments(found, sp, 3 * sp):
        if g["x1"] - g["x0"] < min_len * sp:
            continue
        xm = 0.5 * (g["x0"] + g["x1"])
        ys = [0.5 * (a + b) for a, b in zip(g["yl"], g["yr"])]
        same = False
        for s in list(own) + list(known):
            if not (s["x0"] - 5 <= xm <= s["x1"] + 5):
                continue
            ln = ys_of(s, xm)
            if sum(min(abs(a - b) for b in ln) <= near * sp for a in ys) >= 3:
                same = True
                break
        if not same and abs((ys[4] - ys[0]) / 4 - sp) <= 0.15 * sp:
            for s in own:  # the ledger lattice of an own staff (a stack of ledger lines has the staff's own spacing)
                ln = ys_of(s, xm)
                lat = [ln[4] + n * (ln[4] - ln[0]) / 4 for n in range(1, 8)] + [ln[0] - n * (ln[4] - ln[0]) / 4 for n in range(1, 8)]
                if sum(min(abs(a - b) for b in lat) <= 0.3 * sp for a in ys) >= 4:
                    same = True
                    break
        if not same:
            out.append(g)
    return out



def in_region(x, y, si, own, foreign, ledger=6.0, own_cut=False):
    """Is the point within its own pentagrama (index si) plus `ledger` staff spaces, stopping halfway to any foreign pentagrama (a neighbour línea,
    an extra staff, a footnote staff) whose x range covers x? Unlike `heads/eval.in_region` the other OWN pentagramas do not cut (`own_cut=False`): a
    head between U and L (cross-staff) is decided by `Geometry.place`, not by the halfway line."""
    ln = ys_of(own[si], x)
    sp = (ln[4] - ln[0]) / 4.0
    up = dn = ledger * sp
    others = ([s for j, s in enumerate(own) if j != si] if own_cut else []) + list(foreign)
    for s in others:
        if not (s["x0"] - 5 <= x <= s["x1"] + 5):
            continue
        o = ys_of(s, x)
        if o[4] <= ln[0]:
            up = min(up, (ln[0] - o[4]) / 2)
        elif o[0] >= ln[4]:
            dn = min(dn, (o[0] - ln[4]) / 2)
    return ln[0] - up <= y <= ln[4] + dn


def net_heads(dets, geo, tol=8.0, scale=0.5):
    """Same as `heads/eval.net_heads` (dets at 12 px/space -> (staff, place, small, kind, score, x, y at 24 px)) with the place from `geo`, and the
    region filter on the refit lines."""
    out = []
    xr = geo.xr
    for x, y, sc, c in dets:
        x, y = x / scale, y / scale
        if not (xr[0] - tol <= x <= xr[1] + tol):
            continue
        si, pl, _ = geo.place(x, y)
        if not in_region(x, y, si, geo.own, geo.foreign):
            continue
        out.append((si, pl, c >= 3, c % 3, sc, x, y))
    return out
