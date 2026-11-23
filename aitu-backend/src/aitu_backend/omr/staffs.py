"""Pentagrama lines: find, model, remove (plan 02, phase 6).

Input: a page image in grey (0 = black), usually ``omr.pages.normalised`` at 20 px per staff space; nothing here
depends on that size, because every length is measured on the page first and then used in staff spaces.

1. **Ink and sizes.** Otsu threshold; the vertical runs of ink and of paper give the line thickness and the staff
   space (the most common black run and black + white pair).
2. **Thin ink.** Only pixels in a vertical run close to the line thickness: a beam, a head, a stem or a clef leaves
   nothing here, so a beam that lies over a line can not look like a line.
3. **Coarse: pentagramas.** Wide bands of the page (12 staff spaces) are projected on the y axis, and a comb of five
   teeth finds the pentagramas of each band. A ledger line is short, so it can not beat a real line in a wide band.
   The bands are linked from left to right, and each chain is checked over the whole width, where false combs lose
   their ink. A blank gap splits a pentagrama (contents pages print two columns). A second pass looks for small
   pentagramas in the free rows.
4. **Fine: y(line, x).** Each line is measured in narrow strips near its predicted place. The five lines share one
   smooth curve, each line has its own offset (engraved plates are not regular) and a slow drift of its own. A part of
   a line hidden by a beam or a chord is predicted from the other lines and from both sides.
5. **Removal.** In each column, the band of a line is cleared when the ink stays inside it; ink that goes on above or
   below belongs to a symbol and stays.
6. **Ledger lines.** Short thin lines, outward from the pentagrama, each one touching the x range of the one before.
7. **Systems.** Two neighbour pentagramas are one system when a vertical run joins them (the barlines, the brace, a
   stem), or by the gaps of the page when nothing joins them.

Coordinates: x and y are continuous pixels of the input (row ``i`` covers y from ``i`` to ``i + 1``), the same as the
boxes of the synthetic samples. Lines are numbered 0 (top) to 4 (bottom). A staff step is half a staff space, counted
from the top line down: step 0 = top line, step 1 = the first space, step 8 = bottom line, step -2 = the first ledger
line above, step 10 = the first ledger line below.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np

__all__ = ["Ledger", "PageStaffs", "Pentagrama", "StaffSystem", "find_staffs", "otsu", "sizes", "vertical_runs"]

BAND_SS = 12.0  # width of a coarse band, staff spaces
STRIP_SS = 1.5  # width of a fine strip, staff spaces
MIN_LEN_SS = 8.0  # a shorter stretch of lines is not a pentagrama
SPLIT_SS = 2.0  # lines missing over this width split a pentagrama in two
CURVE_SS = 8.0  # smoothing of the shared curve (Gaussian sigma), staff spaces
DRIFT_SS = 25.0  # smoothing of the drift of one line, staff spaces
THIN_SS = 0.16  # to find the lines: a run up to the line thickness + this much can be a line
RUN_MARGIN = 0.07  # to remove them: a run up to the line thickness + this much, staff spaces
BAND_MARGIN = 0.04  # to remove them: the band of a line is its thickness + this much on each side, staff spaces
SMALL_SEEN = 0.5  # a small pentagrama must show this share of its lines
LEDGER_MAX = 12  # ledger lines searched on each side
LEDGER_LEN_SS = 6.5  # a longer ledger line is the lines of neighbouring notes touching: heads must cover LEDGER_HEADS of it
LEDGER_LONG_SS = 40.0
LEDGER_HEADS = 0.35
SHORT_SS = 30.0  # a pentagrama shorter than this must show SHORT_SEEN of its lines (a ladder of ledger lines shows less),
SHORT_SEEN = 0.55  # unless it has a partner: real pentagramas of a short system can show as little (0.47), but they come in pairs
PARTNER_ENDS_SS = 2.0  # a partner has the same two ends, within this, and is at least PARTNER_GAP_SS away (combs on one ladder
PARTNER_GAP_SS = 2.5  # stand closer; the closest real pentagramas stand 2.7 staff spaces apart)
LEDGER_THICK = 0.3  # a ledger line can be thicker than a pentagrama line by this much, staff spaces
LINE_BESIDE_SS = (0.65, 0.8)  # a ledger line shows this far from the middle of its head, past the head and before its own end
LINE_BESIDE_DY = 0.2  # and this far from its height
LINE_BESIDE_CLEAR = 0.6  # with nothing else this far over and under its head


@dataclass
class Pentagrama:
    xs: np.ndarray  # knots (x)
    ys: np.ndarray  # y of the five lines at the knots, shape (5, len(xs))
    x0: float
    x1: float
    space: float  # mean gap between lines
    thickness: float
    seen: float = 0.0  # share of (line, strip) cells where the line was measured
    rms: float = 0.0  # px: measured against fitted, over the seen cells
    small: bool = False  # printed smaller than the page's pentagramas: not part of a system

    def y(self, line: float, x) -> np.ndarray | float:
        """y at x of a line: 0 to 4, or any number, also outside the five (-1 = the place of the first ledger line
        above). Between two lines it interpolates; outside it steps by the gap of the nearest two lines."""
        x = np.asarray(x, dtype=np.float64)
        lo = int(np.clip(np.floor(line), 0, 3))
        a = np.interp(x, self.xs, self.ys[lo])
        b = np.interp(x, self.xs, self.ys[lo + 1])
        out = a + (b - a) * (line - lo)
        return float(out) if out.ndim == 0 else out

    def step(self, x: float, y: float) -> float:
        """The staff step of a point (see the module text), not rounded."""
        col = np.array([np.interp(x, self.xs, self.ys[k]) for k in range(5)])
        if y <= col[0]:
            return float(2 * (y - col[0]) / (col[1] - col[0]))
        if y >= col[4]:
            return float(8 + 2 * (y - col[4]) / (col[4] - col[3]))
        k = int(np.searchsorted(col, y)) - 1
        return float(2 * k + 2 * (y - col[k]) / (col[k + 1] - col[k]))

    @property
    def top(self) -> float:
        return float(self.y(0, (self.x0 + self.x1) / 2))

    @property
    def bottom(self) -> float:
        return float(self.y(4, (self.x0 + self.x1) / 2))


@dataclass
class Ledger:
    staff: int  # index in PageStaffs.pentagramas
    number: int  # -1, -2 ... above; +1, +2 ... below
    x0: float
    x1: float
    y: float


@dataclass
class StaffSystem:
    staffs: list[int]  # indexes in PageStaffs.pentagramas, top to bottom
    joined_by: str  # "run" (a vertical run joins them), "gap" (the gaps of the page), "single", "small"
    joins: int = 0  # number of columns of ink found between the first two


@dataclass
class PageStaffs:
    shape: tuple[int, int]
    space: float
    thickness: float
    pentagramas: list[Pentagrama] = field(default_factory=list)
    systems: list[StaffSystem] = field(default_factory=list)
    ledgers: list[Ledger] = field(default_factory=list)
    no_lines: np.ndarray | None = None  # grey, pentagrama lines removed
    no_ledgers: np.ndarray | None = None  # grey, pentagrama lines and ledger lines removed
    flags: list[str] = field(default_factory=list)

    def step(self, staff: int, x: float, y: float) -> float:
        """The staff step of a point on pentagrama ``staff``, not rounded. Outside the five lines it counts the ledger
        lines found at that x: some prints space them wider than the lines (Études, P013, P019), so the grid of
        :meth:`Pentagrama.step` alone reads a far head one step off."""
        p = self.pentagramas[staff]
        s = p.space
        col = np.array([np.interp(x, p.xs, p.ys[k]) for k in range(5)])
        if col[0] <= y <= col[4]:
            return p.step(x, y)
        side = -1 if y < col[0] else 1
        here = sorted((g for g in self.ledgers if g.staff == staff and g.number * side > 0
                       and g.x0 - 0.5 * s <= x <= g.x1 + 0.5 * s), key=lambda g: abs(g.number))
        steps, ys = [0.0 if side < 0 else 8.0], [float(col[0] if side < 0 else col[4])]
        for g in here:  # one ledger line per number, in order from the pentagrama, with no number missing
            if abs(g.number) == len(steps):
                steps.append(steps[0] + 2 * g.number)
                ys.append(g.y)
        k = int(np.searchsorted(side * np.array(ys), side * y)) - 1
        if k >= len(ys) - 1:
            return steps[-1] + 2 * side * abs(y - ys[-1]) / s
        return steps[k] + (steps[k + 1] - steps[k]) * (y - ys[k]) / (ys[k + 1] - ys[k])


    def stack(self, staff: int, x: float, side: int) -> int:
        """How many ledger lines stand in order from the pentagrama at this x, on one side (-1 above, 1 below)."""
        s = self.pentagramas[staff].space
        n = 0
        for g in sorted((g for g in self.ledgers if g.staff == staff and g.number * side > 0
                         and g.x0 - 0.5 * s <= x <= g.x1 + 0.5 * s), key=lambda g: abs(g.number)):
            if abs(g.number) == n + 1:
                n += 1
        return n

    def head_step(self, staff: int, x: float, y: float) -> int:
        """The whole staff step of a head. Past the last ledger line found, a head can only be in the next space: a head on one
        more line would show that line beside it. Wide stacks (P013) put a head 1.5 steps from the last line by measure."""
        raw = self.step(staff, x, y)
        side = -1 if raw < 4 else 1
        last = (0 if side < 0 else 8) + 2 * side * self.stack(staff, x, side)
        beyond = (raw - last) * side
        if 0.4 <= beyond <= 1.75:
            return last + (2 if self._line_beside(x, y) else 1) * side
        return int(round(raw))

    def _line_beside(self, x: float, y: float) -> bool:
        """A ledger line the search of lines left out: a thin stroke, with nothing else in its columns, that leaves the head on both sides at its middle (Nocturnes p. 80: it stands closer to the
        pentagrama than a gap, and the head measures 1.71 steps past the last line, as a head in the next space can). The rim of a head beside a line, or the arm of a sign, is no such stroke."""
        if self.no_lines is None:
            return False
        s = self.space
        top = max(0, int(y - LINE_BESIDE_CLEAR * s))
        band = self.no_lines[top:int(y + LINE_BESIDE_CLEAR * s) + 1] < 128
        for a, b in ((x - LINE_BESIDE_SS[1] * s, x - LINE_BESIDE_SS[0] * s), (x + LINE_BESIDE_SS[0] * s, x + LINE_BESIDE_SS[1] * s)):
            cols = band[:, max(0, int(a)):int(b) + 1]
            count = cols.sum(0)
            thin = (count > 0) & (count <= self.thickness + LEDGER_THICK * s)
            if not cols.size or thin.mean() < 0.85:
                return False
            if abs(float(np.nonzero(cols[:, thin])[0].mean()) + top - y) > LINE_BESIDE_DY * s:
                return False
        return True


# ---------------------------------------------------------------- ink and sizes


def otsu(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = hist.sum() - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (m0[-1] / hist.sum() * w0 - m0) ** 2 / (w0 * w1)
    between[~np.isfinite(between)] = 0
    return int(np.argmax(between))


def vertical_runs(ink_t: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``ink_t``: ink transposed (columns of the page as rows), bool, C order. Returns the length of the vertical run
    of each ink pixel (uint16, same shape, 0 on paper), and the arrays of black runs and of the white run after each one."""
    w, h = ink_t.shape
    a = np.zeros((w, h + 1), dtype=bool)  # one row of paper at the end of each column: runs never join two columns
    a[:, :h] = ink_t
    flat = a.ravel()
    edges = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    if flat[0]:
        edges = np.r_[0, edges]
    starts, ends = edges[0::2], edges[1::2]
    n = min(len(starts), len(ends))
    starts, ends = starts[:n], ends[:n]
    black = ends - starts
    rl = np.zeros(flat.shape, dtype=np.uint16)
    rl[flat] = np.repeat(black, black).astype(np.uint16)
    same_col = (starts[1:] // (h + 1)) == (starts[:-1] // (h + 1))
    white = starts[1:] - ends[:-1]
    return rl.reshape(w, h + 1)[:, :h], black[:-1][same_col], white[same_col]


def sizes(black: np.ndarray, white: np.ndarray) -> tuple[float, float]:
    """(staff space, line thickness) from the runs: the most common black + white pair among thin black runs."""
    if len(black) < 50:
        return 0.0, 0.0
    keep = black < white
    pair = (black + white)[keep]
    pair = pair[(pair >= 5) & (pair <= 400)]
    if len(pair) < 50:
        return 0.0, 0.0
    hist = np.bincount(pair).astype(np.float64)
    smooth = hist + np.r_[0, hist[:-1]] + np.r_[hist[1:], 0]
    mode = int(np.argmax(smooth))
    near = pair[np.abs(pair - mode) <= 1]
    space = float(near.mean())
    sel = keep & (np.abs(black + white - space) <= 1.5)
    b = black[sel]
    if not len(b):
        return space, 0.0
    t = int(np.bincount(b).argmax())
    near_t = b[np.abs(b - t) <= 1]
    return space, float(near_t.mean())


# ---------------------------------------------------------------- coarse: pentagramas in wide bands


def _comb(p: np.ndarray, space: float, gaps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``p``: (bands, rows) share of thin ink; ``gaps``: the gaps to try. Returns the best comb score at each top row and
    the gap that gave it. The score is the sum of the five teeth; a comb with two weak teeth scores 0."""
    k, h = p.shape
    pd = p.copy()
    pd[:, 1:] = np.maximum(pd[:, 1:], p[:, :-1])
    pd[:, :-1] = np.maximum(pd[:, :-1], p[:, 1:])
    best = np.zeros((k, h), dtype=np.float32)
    gap = np.full((k, h), space, dtype=np.float32)
    for g in gaps:
        offs = np.round(np.arange(5) * g).astype(int)
        n = h - offs[-1]
        if n <= 0:
            continue
        teeth = np.stack([pd[:, o:o + n] for o in offs])  # (5, bands, n)
        teeth = np.minimum(teeth, 0.7)
        srt = np.sort(teeth, axis=0)
        score = teeth.sum(axis=0) * (srt[1] >= 0.12)
        better = score > best[:, :n]
        best[:, :n][better] = score[better]
        gap[:, :n][better] = g
    return best, gap


def _band_hits(score: np.ndarray, gap: np.ndarray, space: float, floor: float = 1.2, most: int = 40) -> list[list[tuple[float, float, float]]]:
    """Per band, the combs (top row, gap, score). A band with many ledger lines can have a false comb stronger than
    the true one (some lines plus ledger lines), so each comb clears only 0.7 staff space: the chains decide."""
    out = []
    reach = int(0.7 * space)
    for k in range(score.shape[0]):
        s = score[k].copy()
        hits = []
        while len(hits) < most:
            y = int(np.argmax(s))
            v = float(s[y])
            if v < floor:
                break
            hits.append((float(y), float(gap[k, y]), v))
            s[max(0, y - reach):y + reach + 1] = 0
        out.append(sorted(hits))
    return out


def _chains(hits: list[list[tuple[float, float, float]]], centres: np.ndarray, space: float, ink_t: np.ndarray, half: int
            ) -> list[list[tuple]]:
    """Link the combs of the bands from left to right. A band with no comb can be crossed (up to 3 bands)."""
    chains: list[list[tuple]] = []
    for k, hs in enumerate(hits):
        taken: set[int] = set()
        for y, g, v in sorted(hs, key=lambda t: -t[2]):
            best, best_d = None, 0.7 * space
            for i, ch in enumerate(chains):
                if i in taken or k - ch[-1][0] > 4 or ch[-1][0] == k:
                    continue
                d = abs(ch[-1][1] - y)
                if d < best_d:
                    best, best_d = i, d
            if best is None:
                chains.append([(k, y, g, v)])
                taken.add(len(chains) - 1)
            else:
                chains[best].append((k, y, g, v))
                taken.add(best)
    chains = [c for c in chains if len(c) >= 2]
    if not chains:
        return []
    slopes = [(c[-1][1] - c[0][1]) / (c[-1][0] - c[0][0]) for c in chains if c[-1][0] - c[0][0] >= 6]
    tilt = float(np.median(slopes)) if slopes else 0.0  # px per band: some pages lean 1 degree (Rondeaus p. 69)

    # A comb can be false over a long stretch: 3 ledger lines over a run of small notes and 2 real lines, with the other
    # 3 real lines under thick beams (Variations p. 9). Over the whole width only the true place has ink on the lines.
    k_all = np.arange(min(c[0][0] for c in chains), max(c[-1][0] for c in chains) + 1)
    xs = np.arange(int(centres[k_all[0]] - half), int(centres[k_all[-1]] + half), 3)
    xs = xs[(xs >= 0) & (xs < ink_t.shape[0])]
    kx = np.interp(xs, centres, np.arange(len(centres)))
    rated = []
    for c in chains:
        tops = _top_line(c, kx, tilt)
        g = float(np.median([t[2] for t in c]))
        best_shift, best = 0, _support(ink_t, xs, tops, g, space)
        for shift in (-4, -3, -2, -1, 1, 2, 3, 4):
            v = _support(ink_t, xs, tops + shift * g, g, space)
            if v > 1.1 * best:
                best_shift, best = shift, v
        rated.append((best, [(k, y + best_shift * g, gg, v) for k, y, gg, v in c]))

    # strongest first: a chain over the same bands is the same pentagrama when it is at the same height, false otherwise
    rated.sort(key=lambda t: -t[0])
    kept: list[list[tuple]] = []
    for _, c in rated:
        ka, kb = c[0][0], c[-1][0]
        place = "free"
        for o in kept:
            if o[-1][0] < ka or o[0][0] > kb:
                continue
            d = abs(float(np.median([t[1] - tilt * (t[0] - ka) for t in o])) - float(np.median([t[1] - tilt * (t[0] - ka) for t in c])))
            if d < 0.7 * space:
                bands = {t[0] for t in o}
                o.extend(t for t in c if t[0] not in bands)
                o.sort(key=lambda t: t[0])
                place = "same"
                break
            if d < 4.5 * space:
                place = "false"
                break
        if place == "free":
            kept.append(list(c))
    # two chains at one height are one pentagrama for now: faint lines can cut a chain, and _extents splits the lines
    # again where the page is really blank
    kept.sort(key=lambda c: c[0][0])
    merged: list[list[tuple]] = []
    for c in kept:
        for o in merged:
            if o[-1][0] < c[0][0] and abs(o[-1][1] + tilt * (c[0][0] - o[-1][0]) - c[0][1]) < 0.7 * space:
                o.extend(c)
                break
        else:
            merged.append(list(c))
    return merged


def _top_line(chain: list[tuple], k: np.ndarray, tilt: float) -> np.ndarray:
    """y of the top line of a chain at the band positions ``k``; past its ends it goes on with the tilt of the page."""
    ks = np.array([t[0] for t in chain], dtype=np.float64)
    ys = np.array([t[1] for t in chain]) + 0.5
    y = np.interp(k, ks, ys)
    y = np.where(k < ks[0], ys[0] + tilt * (k - ks[0]), y)
    return np.where(k > ks[-1], ys[-1] + tilt * (k - ks[-1]), y)


def _support(ink_t: np.ndarray, xs: np.ndarray, tops: np.ndarray, gap: float, space: float) -> int:
    """Columns where all 5 lines of a comb have ink at their place (a comb one line off has 4 of them everywhere)."""
    h = ink_t.shape[1]
    r = max(2, int(round(0.15 * space)))
    cnt = np.zeros(len(xs), dtype=np.int16)
    for line in range(5):
        y = np.floor(tops + line * gap).astype(int)
        hit = np.zeros(len(xs), dtype=bool)
        for dy in range(-r, r + 1):
            yy = y + dy
            ok = (yy >= 0) & (yy < h)
            hit[ok] |= ink_t[xs[ok], yy[ok]]
        cnt += hit
    return int((cnt == 5).sum())


# ---------------------------------------------------------------- fine: y(line, x)


def _smooth_linear(x: np.ndarray, y: np.ndarray, w: np.ndarray, at: np.ndarray, sigma: float) -> np.ndarray:
    """Local linear regression of (x, y) with weights w, read at ``at``."""
    d = at[:, None] - x[None, :]
    k = np.exp(-0.5 * (d / sigma) ** 2) * w[None, :]
    s0 = k.sum(1)
    s1 = (k * d).sum(1)
    s2 = (k * d * d).sum(1)
    t0 = (k * y).sum(1)
    t1 = (k * d * y).sum(1)
    det = s0 * s2 - s1 * s1
    ok = det > 1e-6 * np.maximum(s0 * s2, 1e-12)
    with np.errstate(divide="ignore", invalid="ignore"):
        lin = (s2 * t0 - s1 * t1) / det
        mean = t0 / s0
    return np.where(ok, lin, mean)


def _measure(thin_q: np.ndarray, pred: np.ndarray, width: int, reach: int, thick: float) -> tuple[np.ndarray, np.ndarray]:
    """``thin_q``: (strips, rows) count of thin ink per strip. ``pred``: (5, strips) predicted y. Returns the measured y
    of each line and strip (NaN when not seen) and the share of the strip where the line shows."""
    n_lines, n = pred.shape
    h = thin_q.shape[1]
    rows = np.floor(pred).astype(int)[:, :, None] + np.arange(-reach, reach + 1)[None, None, :]
    inside = (rows >= 0) & (rows < h)
    prof = thin_q[np.arange(n)[None, :, None], np.clip(rows, 0, h - 1)].astype(np.float64) * inside
    peak = prof.max(axis=2, keepdims=True)
    w = np.where(prof >= 0.5 * peak, prof, 0.0)
    tot = w.sum(axis=2)
    with np.errstate(divide="ignore", invalid="ignore"):
        y = (w * (rows + 0.5)).sum(axis=2) / tot
    share = peak[:, :, 0] / width
    y[share < 0.3] = np.nan
    return y, share


def _fit(chain: list[tuple], centres: np.ndarray, thin_q: np.ndarray, strip_x: np.ndarray, width: int, space: float,
         thick: float) -> tuple[np.ndarray, float, float] | None:
    """Fit the five lines on the strips ``strip_x``: returns (ys at the strips, share seen, rms) or None."""
    bx = centres[[t[0] for t in chain]]
    tops = np.array([t[1] + 0.5 for t in chain])
    gaps = np.array([t[2] for t in chain])
    g0 = float(np.median(gaps))
    if len(tops) >= 3:
        med = tops.copy()
        med[1:-1] = np.median(np.stack([tops[:-2], tops[1:-1], tops[2:]]), axis=0)
        tops = med
    slope = np.polyfit(bx, tops, 1)[0] if len(bx) >= 2 else 0.0
    top = np.interp(strip_x, bx, tops)
    top = np.where(strip_x < bx[0], tops[0] + slope * (strip_x - bx[0]), top)
    top = np.where(strip_x > bx[-1], tops[-1] + slope * (strip_x - bx[-1]), top)
    off = np.arange(5)[:, None] * g0
    pred = top[None, :] + off
    fit = pred
    y = None
    for reach_ss in (0.4, 0.25, 0.2):
        reach = max(2, int(round(reach_ss * space)))
        y, share = _measure(thin_q, fit, width, reach, thick)
        seen = np.isfinite(y)
        if seen.sum() < 10:
            return None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # a line or a strip with nothing seen gives NaN
            o = np.nanmedian(y - fit, axis=1, keepdims=True)
            o = np.where(np.isfinite(o), o, 0.0)
            # the lines move by their own offsets, but stay near equal gaps: a slur must not pull a line away
            now = (fit - fit.mean(axis=0, keepdims=True)).mean(axis=1, keepdims=True)
            want = now + o
            step = float(np.median(np.diff(want[:, 0])))  # the five lines, as equal gaps, from their own medians
            grid = np.arange(-2, 3)[:, None] * step
            grid = grid + float(np.median(want - grid))
            o = np.clip(want, grid - 0.15 * space, grid + 0.15 * space) - now
            base = fit + o
            c = np.nanmedian(y - base, axis=0)  # shared curve: per strip, the median of the lines
        cnt = seen.sum(axis=0).astype(np.float64)
        ok = np.isfinite(c) & (cnt >= 2)
        if ok.sum() < 4:
            return None
        cs = _smooth_linear(strip_x[ok], np.clip(c[ok], -0.3 * space, 0.3 * space), cnt[ok], strip_x, CURVE_SS * space)
        fit = base + cs[None, :]
    # the drift of each line: slow, and pulled to 0 where the line is hidden
    res = y - fit
    good = np.isfinite(res) & (np.abs(res) <= 0.15 * space)
    d = strip_x[:, None] - strip_x[None, :]
    k = np.exp(-0.5 * (d / (DRIFT_SS * space)) ** 2)
    for line in range(5):
        g = good[line]
        if g.sum() < 4:
            continue
        num = k[:, g] @ res[line, g]
        den = k[:, g].sum(1) + 1.0
        fit[line] = fit[line] + num / den
    res = (y - fit)[np.isfinite(y)]
    keep = res[np.abs(res) <= 0.25 * space]
    rms = float(np.sqrt(np.mean(keep ** 2))) if len(keep) else 0.0
    return fit, float(np.isfinite(y).mean()), rms


def _extents(ink_t: np.ndarray, fit: np.ndarray, strip_x: np.ndarray, xa: int, xb: int, thick: float, space: float
             ) -> list[tuple[int, int]]:
    """Stretches of x with lines. A column counts when at least 4 of the 5 lines have ink within half a staff space of
    it (1-bit scans break faint lines into dashes: Mazurkas p. 15). A stretch ends only where the page is blank over
    SPLIT_SS (no ink at all across the pentagrama): a dense passage or broken lines do not cut it."""
    w, h = ink_t.shape
    xs = np.arange(max(0, xa), min(w, xb))
    if not len(xs):
        return []
    r = max(1, int(round(thick / 2)) + 1)
    half = max(1, int(round(0.25 * space)))
    cnt = np.zeros(len(xs), dtype=np.int16)
    tops = np.floor(np.interp(xs + 0.5, strip_x, fit[0])).astype(int)
    bots = np.floor(np.interp(xs + 0.5, strip_x, fit[4])).astype(int)
    for line in range(5):
        yc = np.floor(np.interp(xs + 0.5, strip_x, fit[line])).astype(int)
        hit = np.zeros(len(xs), dtype=bool)
        for dy in range(-r, r + 1):
            hit |= ink_t[xs, np.clip(yc + dy, 0, h - 1)]
        c = np.cumsum(np.r_[0, hit.astype(np.int32)])
        lo = np.clip(np.arange(len(xs)) - half, 0, len(xs))
        hi = np.clip(np.arange(len(xs)) + half + 1, 0, len(xs))
        cnt += (c[hi] - c[lo]) > 0
    ok = cnt >= 4
    # blank columns: nothing between the top and the bottom line
    y0, y1 = max(0, int(tops.min())), min(h, int(bots.max()) + 2)
    band = np.arange(y0, y1)[None, :]
    blank = ~(ink_t[xs, y0:y1] & (band >= tops[:, None]) & (band <= bots[:, None])).any(axis=1)
    edges = np.flatnonzero(np.diff(np.r_[False, blank, False].astype(np.int8)))
    cuts = [(int(a), int(b)) for a, b in zip(edges[0::2], edges[1::2]) if b - a >= SPLIT_SS * space]
    out = []
    start = 0
    for a, b in cuts + [(len(xs), len(xs))]:
        part = np.flatnonzero(ok[start:a])
        if len(part):
            x0, x1 = int(xs[start + part[0]]) + half, int(xs[start + part[-1]]) + 1 - half
            if x1 - x0 >= MIN_LEN_SS * space:
                out.append((x0, x1))
        start = b
    return out


def _has_partner(p: Pentagrama, found: list[Pentagrama], space: float) -> bool:
    """Another pentagrama with the same two ends, not on the same rows: the other half of a short system."""
    return any(q is not p and abs(q.x0 - p.x0) < PARTNER_ENDS_SS * space and abs(q.x1 - p.x1) < PARTNER_ENDS_SS * space
               and max(q.top - p.bottom, p.top - q.bottom) >= PARTNER_GAP_SS * space for q in found)


def _drop_near(staffs: list[Pentagrama], space: float) -> list[Pentagrama]:
    """The comb also finds five ledger lines under a low chord. Two pentagramas are never closer than 1.5 staff spaces
    over the same x, and a pentagrama closer than 3.5 (the concertos print 2.7) to a much longer one is such a comb."""
    out: list[Pentagrama] = []
    for p in sorted(staffs, key=lambda q: q.x0 - q.x1):
        clash = False
        for o in out:
            if min(p.x1, o.x1) <= max(p.x0, o.x0):
                continue
            gap = max(p.top - o.bottom, o.top - p.bottom)
            if gap < 1.5 * space or (gap < 3.5 * space and p.x1 - p.x0 < 0.5 * (o.x1 - o.x0)):
                clash = True
        if not clash:
            out.append(p)
    return sorted(out, key=lambda q: q.top)


# ---------------------------------------------------------------- removal and ledger lines


def _remove_lines(ink_t: np.ndarray, rl: np.ndarray, staffs: list[Pentagrama]) -> np.ndarray:
    """Mask (transposed) of the removed pixels. In each column, the band of a line (its thickness + a small margin) is
    cleared when the ink stays inside the band: paper just above and just below it. Ink that goes on above or below is
    a symbol, and it stays with the piece of line inside it. The model is exact to a few hundredths of a staff space,
    so the band can be tight: a thick stroke that crosses a line (the bars of a sharp) leaves the band and stays."""
    w, h = ink_t.shape
    out = np.zeros_like(ink_t)
    for p in staffs:
        xs = np.arange(max(0, int(p.x0)), min(w, int(np.ceil(p.x1))))
        up = p.thickness / 2 + BAND_MARGIN * p.space + 0.5
        for line in range(5):
            yc = np.interp(xs + 0.5, p.xs, p.ys[line])
            y0 = np.floor(yc - up).astype(int)
            y1 = np.floor(yc + up).astype(int)
            free = ~ink_t[xs, np.clip(y0 - 1, 0, h - 1)] & ~ink_t[xs, np.clip(y1 + 1, 0, h - 1)]
            limit = p.thickness + RUN_MARGIN * p.space
            for dy in range(int((y1 - y0).max()) + 1):
                yy = y0 + dy
                ok = free & (yy <= y1) & (yy >= 0) & (yy < h)
                ok[ok] &= rl[xs[ok], yy[ok]] <= limit
                out[xs[ok], yy[ok]] = True
    return out & ink_t


def _segments(row_hit: np.ndarray, bridge: int) -> list[tuple[int, int]]:
    ok = np.r_[False, row_hit, False]
    e = np.flatnonzero(ok[1:] != ok[:-1])
    out: list[list[int]] = []
    for a, b in zip(e[0::2], e[1::2]):
        if out and a - out[-1][1] <= bridge:
            out[-1][1] = int(b)
        else:
            out.append([int(a), int(b)])
    return [(a, b) for a, b in out]


def _find_ledgers(ink_t: np.ndarray, rl: np.ndarray, staffs: list[Pentagrama], limits: list[tuple[float, float]]
                  ) -> list[Ledger]:
    """Ledger lines of each pentagrama. The first one sits one gap outside the pentagrama, the next one a gap (up to
    1.45: P019 prints them wider) outside the one before, over the same x range. A ledger line is straight, has thin
    ink at one end at least, and its stack ends with a note head: a ledger line is printed for a head on it or just
    outside it, so the outermost line of a stack must have tall ink there (a slur next to the last head has none, nor has
    the top of a "Ped."; a line inside a stack can have only a stem)."""
    w, h = ink_t.shape
    out: list[Ledger] = []
    for si, p in enumerate(staffs):
        s = p.space
        thin = p.thickness + LEDGER_THICK * s
        xs = np.arange(max(0, int(p.x0 - s)), min(w, int(p.x1 + s)))
        lo_lim, hi_lim = limits[si]
        for side in (-1, 1):
            base = np.interp(xs + 0.5, p.xs, p.ys[0] if side < 0 else p.ys[4])
            prev: list[tuple[float, float, float]] = []  # the row before: (x0, x1, distance from the outer line)
            stack: list[list[tuple[float, float, float, bool]]] = []
            for n in range(1, LEDGER_MAX + 1):
                wins = [(0, len(xs), 0.8 * s, 1.25 * s)] if n == 1 else [
                    (max(0, int(a - xs[0] - 0.5 * s)), min(len(xs), int(b - xs[0] + 0.5 * s)), d + 0.8 * s, d + 1.45 * s)
                    for a, b, d in prev]
                found: dict[tuple[int, int], tuple[float, float, float, bool]] = {}
                for ia, ib, da, db in wins:
                    if ib - ia >= 2:
                        found.update(_ledger_row(rl, xs[ia:ib], base[ia:ib], side, da, db, lo_lim, hi_lim, p, thin, h))
                if not found:
                    break
                stack.append(list(found.values()))
                prev = [g[:3] for g in found.values()]
            # from the outer end inwards: a line stays when it has a head, or when a line further out stays over it
            keep: list[tuple[float, float]] = []
            for n in range(len(stack), 0, -1):
                row = []
                for a, b, d, tall in stack[n - 1]:
                    if tall or any(min(b, kb) > max(a, ka) for ka, kb in keep):
                        row.append((a, b))
                        ym = float(np.interp((a + b) / 2, xs + 0.5, base)) + side * (d + 0.5)
                        out.append(Ledger(si, side * n, a, b, ym))
                keep = row
    return out


def _ledger_row(rl: np.ndarray, sub_x: np.ndarray, sub_b: np.ndarray, side: int, da: float, db: float, lo_lim: float,
                hi_lim: float, p: Pentagrama, thin: float, h: int) -> dict:
    """Ledger lines between the distances ``da`` and ``db`` from the outer line: {(x0, x1): (x0, x1, distance, tall)}."""
    s = p.space
    rows = np.arange(int(np.floor(da)), int(np.ceil(db)) + 1)
    yy = np.floor(sub_b[None, :] + side * rows[:, None]).astype(int)
    inside = (yy >= 0) & (yy < h) & (yy >= lo_lim) & (yy < hi_lim)
    yc = np.clip(yy, 0, h - 1)
    run = rl[sub_x[None, :], yc]
    thin_px = (run > 0) & (run <= thin) & inside
    any_px = (run > 0) & inside
    counts = thin_px.sum(axis=1)
    out: dict = {}
    if counts.max() < 0.2 * s:
        return out
    best = int(np.argmax(counts + np.r_[counts[1:], 0] + np.r_[0, counts[:-1]]))
    sel = slice(max(0, best - 2), best + 3)
    hit = thin_px[sel].any(axis=0)
    solid = any_px[sel].any(axis=0)  # a head between two pieces of the ledger line: its ink joins them
    ends = max(2, int(0.15 * s))
    for a, b in _segments(solid, int(0.1 * s)):
        part = hit[a:b]
        if part.sum() < 0.2 * s or not 0.9 * s <= b - a <= LEDGER_LONG_SS * s:
            continue
        if part[:ends].sum() == 0 and part[-ends:].sum() == 0:
            continue
        rows_hit = np.nonzero(thin_px[sel][:, a:b].any(axis=1))[0]
        if rows_hit.max() - rows_hit.min() > thin:
            continue
        near = yy[min(best, len(rows) - 1), a:b]
        cols = sub_x[a:b]
        reach = int(0.5 * s)  # a head on the line, or in the space just outside it
        heads = [(rl[cols, np.clip(near + side * dy, 0, h - 1)] >= 0.5 * s) for dy in (0, reach // 2, reach)]
        if b - a > LEDGER_LEN_SS * s:  # heads are short stretches of tall ink; the edge of a beam has one long stretch
            over = np.any(heads, axis=0)
            if over.mean() < LEDGER_HEADS or max(y - x for x, y in _segments(over, 1) or [(0, 0)]) > 2 * s:
                continue
        tall = any(c.sum() >= 0.3 * s for c in heads)
        rr = np.nonzero(thin_px[sel][:, a:b])[0] + max(0, best - 2)
        out[(int(cols[0]), int(cols[-1]))] = (float(cols[0]), float(cols[-1]) + 1, float(rows[int(np.round(np.median(rr)))]),
                                              bool(tall))
    return out


def _clear_ledgers(ink_t: np.ndarray, rl: np.ndarray, ledgers: list[Ledger], staffs: list[Pentagrama]) -> np.ndarray:
    w, h = ink_t.shape
    out = np.zeros_like(ink_t)
    for g in ledgers:
        p = staffs[g.staff]
        thin = p.thickness + LEDGER_THICK * p.space
        r = int(np.ceil(p.thickness / 2 + 0.2 * p.space))
        xs = np.arange(max(0, int(g.x0)), min(w, int(np.ceil(g.x1))))
        y0 = int(np.floor(g.y))
        for dy in range(-r, r + 1):
            yy = int(np.clip(y0 + dy, 0, h - 1))
            run = rl[xs, yy]
            out[xs, yy] |= (run > 0) & (run <= thin)
    return out


# ---------------------------------------------------------------- systems


def _joins(ink_t: np.ndarray, rl: np.ndarray, a: Pentagrama, b: Pentagrama) -> int:
    """Columns of ink that go from the bottom line of ``a`` to the top line of ``b`` without a break."""
    x0, x1 = int(max(a.x0, b.x0) - 2 * a.space), int(min(a.x1, b.x1) + 1)
    w, h = ink_t.shape
    xs = np.arange(max(0, x0), min(w, x1))
    if not len(xs):
        return 0
    ya = np.floor(np.interp(xs + 0.5, a.xs, a.ys[4])).astype(int) + 1
    yb = np.floor(np.interp(xs + 0.5, b.xs, b.ys[0])).astype(int) - 1
    ym = (ya + yb) // 2
    need = int(np.median(yb - ya)) - 2
    if need <= 0:
        return 0
    joined = int((rl[xs, np.clip(ym, 0, h - 1)] >= need).sum())
    if joined:
        return joined
    # the line at the left end of a system can be broken by the scan: most of the rows are enough
    left = xs[np.abs(xs - max(a.x0, b.x0)) <= 2 * a.space]
    if not len(left):
        return 0
    y0, y1 = int(np.median(ya[: len(left)])), int(np.median(yb[: len(left)]))
    return int((ink_t[left, y0:y1].mean(axis=1) >= 0.7).sum())


def _group(ink_t: np.ndarray, rl: np.ndarray, staffs: list[Pentagrama]) -> list[StaffSystem]:
    """Pentagramas (sorted top to bottom) -> systems."""
    n = len(staffs)
    if not n:
        return []
    below: list[int | None] = [None] * n  # the next pentagrama down that overlaps in x
    for i in range(n):
        for j in range(i + 1, n):
            if min(staffs[i].x1, staffs[j].x1) - max(staffs[i].x0, staffs[j].x0) > 0.3 * min(
                    staffs[i].x1 - staffs[i].x0, staffs[j].x1 - staffs[j].x0):
                below[i] = j
                break
    joins = {i: _joins(ink_t, rl, staffs[i], staffs[below[i]]) for i in range(n) if below[i] is not None}
    linked = {i: j for i, j in enumerate(below) if j is not None and joins.get(i, 0) > 0}
    inner = [staffs[j].top - staffs[i].bottom for i, j in linked.items()]
    ref = float(np.median(inner)) if inner else 0.0
    # nothing joins a pair: pair two free neighbours by the gap of the page
    target = set(linked) | set(linked.values())
    how = {i: "run" for i in linked}
    for i in range(n):
        j = below[i]
        if j is None or i in target or j in target:
            continue
        g = staffs[j].top - staffs[i].bottom
        nxt = below[j]
        after = staffs[nxt].top - staffs[j].bottom if nxt is not None else np.inf
        prv = [k for k in range(n) if below[k] == i]
        before = staffs[i].top - staffs[prv[0]].bottom if prv else np.inf
        if (ref and abs(g - ref) <= 0.35 * ref) or (not ref and g < before and g < after):
            linked[i] = j
            how[i] = "gap"
            target |= {i, j}
    out: list[StaffSystem] = []
    done: set[int] = set()
    for i in range(n):
        if i in done:
            continue
        group = [i]
        kinds = []
        while group[-1] in linked:
            kinds.append(how[group[-1]])
            group.append(linked[group[-1]])
        done |= set(group)
        out.append(StaffSystem(group, ("run" if "run" in kinds else "gap") if kinds else "single",
                               joins.get(i, 0) if kinds else 0))
    return out


# ---------------------------------------------------------------- the page


def find_staffs(gray: np.ndarray, *, images: bool = True) -> PageStaffs:
    """Everything of the module for one page. ``images=False`` skips the images without lines."""
    h, w = gray.shape
    level = otsu(gray)
    ink_t = np.ascontiguousarray((gray <= level).T)
    rl, black, white = vertical_runs(ink_t)
    space, thick = sizes(black, white)
    page = PageStaffs((h, w), space, thick)
    if not space or not thick:
        page.flags.append("no_sizes")
        return page

    thin_runs = thick + THIN_SS * space
    thin_t = (rl > 0) & (rl <= thin_runs)

    # coarse
    half = max(8, int(BAND_SS * space / 2))
    idx = np.arange(0, w, half)
    q = np.add.reduceat(thin_t.astype(np.float32), idx, axis=0)
    widths = np.diff(np.r_[idx, w]).astype(np.float32)
    if len(idx) >= 2:
        bands = (q[:-1] + q[1:]) / (widths[:-1] + widths[1:])[:, None]
        centres = (idx[:-1] + half).astype(np.float64)
    else:
        bands = q / widths[:, None]
        centres = np.array([w / 2.0])
    width = max(4, int(round(STRIP_SS * space)))
    sidx = np.arange(0, w, width)
    thin_q = np.add.reduceat(thin_t.astype(np.int32), sidx, axis=0)
    strip_all = sidx + np.diff(np.r_[sidx, w]) / 2.0

    def look(gaps: np.ndarray, ref: float, profile: np.ndarray) -> list[Pentagrama]:
        """The pentagramas with these gaps: coarse, then fine."""
        score, gap = _comb(profile, ref, gaps)
        found: list[Pentagrama] = []
        for ch in _chains(_band_hits(score, gap, ref), centres, ref, ink_t, half):
            xa = int(centres[ch[0][0]] - half * 1.5)
            xb = int(centres[ch[-1][0]] + half * 1.5)
            sel = (strip_all >= xa) & (strip_all <= xb)
            if sel.sum() < 4:
                continue
            got = _fit(ch, centres, thin_q[sel], strip_all[sel], width, ref, thick)
            if got is None:
                continue
            fit, seen, rms = got
            sx = strip_all[sel]
            mean_gaps = np.diff(fit, axis=0).mean(axis=1)
            if mean_gaps.max() > 1.5 * mean_gaps.min():  # the comb was forced on lines of another size
                continue
            for x0, x1 in _extents(ink_t, fit, sx, xa, xb, thick, ref):
                found.append(Pentagrama(sx, fit, float(x0), float(x1), float(mean_gaps.mean()), thick, seen, rms))
        found = [p for p in found if p.seen >= SHORT_SEEN or p.x1 - p.x0 >= SHORT_SS * ref or _has_partner(p, found, ref)]
        return _drop_near(sorted(found, key=lambda p: p.top), ref)

    staffs = look(space * np.arange(0.92, 1.0801, 0.02), space, bands)
    if not staffs:
        page.flags.append("no_pentagramas")
        return page

    # small pentagramas (a variant printed above a system, Polonaises p. 30): only in the rows left free
    free = bands.copy()
    for p in staffs:
        ka, kb = np.searchsorted(centres, [p.x0 - half, p.x1 + half])
        free[ka:kb, max(0, int(p.top - space)):int(p.bottom + space) + 1] = 0
    small = look(space * np.arange(0.6, 0.8601, 0.02), 0.74 * space, free)
    small = [q_ for q_ in small if q_.seen >= SMALL_SEEN and q_.rms <= 0.03 * space and q_.space <= 0.85 * space
             and q_.x1 - q_.x0 >= 20 * space and all(
        min(q_.x1, p.x1) <= max(q_.x0, p.x0) or q_.bottom < p.top - space or q_.top > p.bottom + space for p in staffs)]
    for q_ in small:
        q_.small = True
    staffs = sorted(staffs + small, key=lambda p: p.top)
    page.pentagramas = staffs
    normal = [i for i, p in enumerate(staffs) if not p.small]
    page.systems = [StaffSystem([normal[k] for k in y.staffs], y.joined_by, y.joins)
                    for y in _group(ink_t, rl, [staffs[i] for i in normal])]
    page.systems += [StaffSystem([i], "small") for i, p in enumerate(staffs) if p.small]
    page.systems.sort(key=lambda y: staffs[y.staffs[0]].top)
    if any(len(y.staffs) != 2 for y in page.systems if y.joined_by != "small"):
        page.flags.append("system_not_two")
    if len(normal) < len(staffs):
        page.flags.append("small_pentagrama")

    limits = []  # ledger lines of a pentagrama stop just before its neighbours (a stack can pass the middle: v1-01444)
    for i, p in enumerate(staffs):
        up = max((q_.bottom for q_ in staffs if q_.top < p.top and q_.x1 > p.x0 and q_.x0 < p.x1), default=-np.inf)
        dn = min((q_.top for q_ in staffs if q_.top > p.top and q_.x1 > p.x0 and q_.x0 < p.x1), default=np.inf)
        limits.append((up + 0.5 * space if np.isfinite(up) else 0.0, dn - 0.5 * space if np.isfinite(dn) else float(h)))
    removed = _remove_lines(ink_t, rl, staffs)
    left_t = ink_t & ~removed
    rl2, _, _ = vertical_runs(np.ascontiguousarray(left_t))
    page.ledgers = _find_ledgers(left_t, rl2, staffs, limits)
    if images:
        page.no_lines = _paint(gray, removed)
        page.no_ledgers = _paint(gray, removed | _clear_ledgers(left_t, rl2, page.ledgers, staffs))
    return page


def _paint(gray: np.ndarray, removed_t: np.ndarray) -> np.ndarray:
    """White over the removed pixels and over the grey rim above and below them."""
    m = removed_t.T
    rim = m.copy()
    rim[1:] |= m[:-1]
    rim[:-1] |= m[1:]
    out = gray.copy()
    level = otsu(gray)
    out[m | (rim & (gray > level))] = 255
    return out
