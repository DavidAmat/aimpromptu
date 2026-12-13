# Copied from aitu-backend/ocr/aitu_ocr/segment/staffs.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Pentagramas of a page: find them and model their five lines (copied from the 07 reader, ``aitu_backend/omr/staffs.py``
of 2026-11-17, research commit f6f1c12; the 07 file is not changed).

Input: a page image in grey (0 = black) at any scale; every length is measured on the page first and then used in
staff spaces. The segmenter draws pages at 10 to 16 px per staff space (``render.py``); 07 used 20.

What is kept from 07 (steps 1 to 4 of its module text):

1. **Ink and sizes.** The vertical runs of ink and of paper give the line thickness and the staff space (the most
   common black run and black + white pair).
2. **Thin ink.** Only pixels in a vertical run close to the line thickness: a beam, a head, a stem or a clef leaves
   nothing here, so a beam that lies over a line can not look like a line.
3. **Coarse: pentagramas.** Wide bands of the page (12 staff spaces) are projected on the y axis, and a comb of five
   teeth finds the pentagramas of each band. The bands are linked from left to right, and each chain is checked over
   the whole width. A blank gap splits a pentagrama. A second pass looks for small pentagramas (an ossia) in the free
   rows.
4. **Fine: y(line, x).** Each line is measured in narrow strips near its predicted place. The five lines share one
   smooth curve, each line has its own offset and a slow drift of its own.

What changed for the segmenter: the ink threshold (``render.ink_level``: never below 140, thin lines of a small
render are grey); no line removal, no ledger lines, no systems (``lineas.py`` groups the pentagramas); a second,
larger staff space is tried when the runs show one (``sizes(alt=True)``: four beams a stem make a false peak, Op. 2
p. 10) and the one whose pentagramas cover more wins; a comb whose fitted gap is 15 % off the staff space is dropped;
the small pentagramas pass accepts an ossia shorter than 20 staff spaces (down to ``SMALL_MIN_SS``); pieces of one
pentagrama at the same rows are joined (``_join_pieces``); ``np.nanmedian`` is replaced by a faster one, and the
support of a chain reads the ink once widened (for the speed of a page). A skewed scan (``_skew``: the shift that
best matches the thin ink of strips ``SKEW_APART_SS`` apart, at least ``SKEW_MIN``) has its bands summed from the
strips moved by the skew, and the chains expect it.

Coordinates: x and y are continuous pixels of the input (row ``i`` covers y from ``i`` to ``i + 1``). Lines are
numbered 0 (top) to 4 (bottom).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import cv2
import numpy as np

__all__ = ["PageStaffs", "Pentagrama", "find_pentagramas", "sizes", "vertical_runs"]

BAND_SS = 12.0  # width of a coarse band, staff spaces
STRIP_SS = 1.5  # width of a fine strip, staff spaces
MIN_LEN_SS = 8.0  # a shorter stretch of lines is not a pentagrama
SPLIT_SS = 2.0  # lines missing over this width split a pentagrama in two
CURVE_SS = 8.0  # smoothing of the shared curve (Gaussian sigma), staff spaces
DRIFT_SS = 25.0  # smoothing of the drift of one line, staff spaces
THIN_SS = 0.16  # to find the lines: a run up to the line thickness + this much can be a line
SMALL_SEEN = 0.5  # a small pentagrama must show this share of its lines
SMALL_MIN_SS = 10.0  # and be at least this long (07: 20; an ossia of one or two compases is shorter)
SHORT_SS = 30.0  # a pentagrama shorter than this must show SHORT_SEEN of its lines (a ladder of ledger lines shows less),
SHORT_SEEN = 0.55  # unless it has a partner: real pentagramas of a short system can show as little (0.47), but they come in pairs
PARTNER_ENDS_SS = 2.0  # a partner has the same two ends, within this, and is at least PARTNER_GAP_SS away
PARTNER_GAP_SS = 2.5


@dataclass
class PageStaffs:
    shape: tuple[int, int]
    space: float
    thickness: float
    pentagramas: list["Pentagrama"] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    ink_t: np.ndarray | None = None  # ink, transposed (x, y), bool
    rl: np.ndarray | None = None  # vertical run length of each ink pixel, transposed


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
    left_line: bool = False  # strokes.refine_ends found the system line at x0
    right_line: bool = False  # and a bar line at x1

    def y(self, line: float, x) -> np.ndarray | float:
        """y at x of a line: 0 to 4, or any number, also outside the five (-1 = the place of the first ledger line
        above). Between two lines it interpolates; outside it steps by the gap of the nearest two lines."""
        if type(line) is int and 0 <= line <= 4 and isinstance(x, (int, float)):
            return float(np.interp(x, self.xs, self.ys[line]))  # the common case, fast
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



# ---------------------------------------------------------------- ink and sizes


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


def sizes(black: np.ndarray, white: np.ndarray, alt: bool = False):
    """(staff space, line thickness) from the runs: the most common black + white pair among thin black runs.
    With ``alt``: also a second, larger staff space (or 0): a peak of the pairs at 1.15 to 1.8 times the first one with
    at least ``ALT_PEAK`` of its height. Pages of dense beams (Op. 2, p. 10: four beams a stem) or of many small
    pentagramas can make the smaller peak the higher one; ``find_pentagramas`` then tries both."""
    if alt:
        sp, th = sizes(black, white)
        return sp, th, _alt_space(black, white, sp)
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


ALT_PEAK = 0.3


def _alt_space(black: np.ndarray, white: np.ndarray, space: float) -> float:
    if not space:
        return 0.0
    keep = black < white
    pair = (black + white)[keep]
    pair = pair[(pair >= 5) & (pair <= 400)]
    hist = np.bincount(pair, minlength=401).astype(np.float64)
    smooth = hist + np.r_[0, hist[:-1]] + np.r_[hist[1:], 0]
    top = smooth[int(round(space))]
    lo, hi = int(np.ceil(1.15 * space)), int(1.8 * space)
    if hi <= lo or top <= 0:
        return 0.0
    k = lo + int(np.argmax(smooth[lo:hi + 1]))
    if smooth[k] < ALT_PEAK * top or smooth[k] < max(smooth[k - 1], smooth[min(len(smooth) - 1, k + 1)]):
        return 0.0
    near = pair[np.abs(pair - k) <= 1]
    return float(near.mean())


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
        score = teeth.sum(axis=0) * ((teeth < 0.12).sum(axis=0) <= 1)  # 07: the second weakest tooth >= 0.12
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


def _chains(hits: list[list[tuple[float, float, float]]], centres: np.ndarray, space: float, ink_t: np.ndarray, half: int,
            skew: float = 0.0) -> list[list[tuple]]:
    """Link the combs of the bands from left to right. A band with no comb can be crossed (up to 3 bands). ``skew``: the
    slope of the page (px per px), the link expects it."""
    chains: list[list[tuple]] = []
    for k, hs in enumerate(hits):
        taken: set[int] = set()
        for y, g, v in sorted(hs, key=lambda t: -t[2]):
            best, best_d = None, 0.7 * space
            for i, ch in enumerate(chains):
                if i in taken or k - ch[-1][0] > 4 or ch[-1][0] == k:
                    continue
                d = abs(ch[-1][1] + skew * (centres[k] - centres[ch[-1][0]]) - y)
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
    r = max(2, int(round(0.15 * space)))
    sub = cv2.dilate(np.ascontiguousarray(ink_t[xs]).view(np.uint8), np.ones((1, 2 * r + 1), np.uint8)).astype(bool)
    rated = []
    for c in chains:
        tops = _top_line(c, kx, tilt)
        g = float(np.median([t[2] for t in c]))
        best_shift, best = 0, _support(sub, tops, g)
        for shift in (-4, -3, -2, -1, 1, 2, 3, 4):
            v = _support(sub, tops + shift * g, g)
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


SKEW_APART_SS = 8.0  # the skew compares the strips this far apart
SKEW_MAX = 0.09  # px per px (5 degrees)
SKEW_MIN = 0.025  # a smaller skew keeps the plain bands (it smears a line over less than 0.3 staff space of a band)


def _skew(thin_q: np.ndarray, width: int, space: float) -> float:
    """The slope of the page lines (px down per px right) from the thin ink of the strips: for pairs of strips
    ``SKEW_APART_SS`` apart, the shift of the rows that matches their profiles best; the median of the pairs that match
    well. 0 when too few match (a page of text)."""
    n, h = thin_q.shape
    m = max(1, int(round(SKEW_APART_SS * space / width)))
    if n <= m + 3:
        return 0.0
    dist = m * width
    reach = int(np.ceil(SKEW_MAX * dist))
    a = thin_q.astype(np.float32)
    a -= a.mean(axis=1, keepdims=True)
    p, q = a[:-m], a[m:]
    energy = np.sqrt((p * p).sum(axis=1) * (q * q).sum(axis=1))
    cc = np.empty((2 * reach + 1, len(p)), dtype=np.float32)
    for j, sh in enumerate(range(-reach, reach + 1)):
        cc[j] = (p[:, :h - sh] * q[:, sh:]).sum(axis=1) if sh >= 0 else (p[:, -sh:] * q[:, :h + sh]).sum(axis=1)
    k = cc.argmax(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        good = cc[k, np.arange(len(p))] / energy > 0.3
    if good.sum() < 3:
        return 0.0
    return float(np.median(k[good] - reach)) / dist


def _top_line(chain: list[tuple], k: np.ndarray, tilt: float) -> np.ndarray:
    """y of the top line of a chain at the band positions ``k``; past its ends it goes on with the tilt of the page."""
    ks = np.array([t[0] for t in chain], dtype=np.float64)
    ys = np.array([t[1] for t in chain]) + 0.5
    y = np.interp(k, ks, ys)
    y = np.where(k < ks[0], ys[0] + tilt * (k - ks[0]), y)
    return np.where(k > ks[-1], ys[-1] + tilt * (k - ks[-1]), y)


def _support(sub: np.ndarray, tops: np.ndarray, gap: float) -> int:
    """Columns where all 5 lines of a comb have ink at their place (a comb one line off has 4 of them everywhere).
    ``sub``: the ink of the sampled columns, already widened by a few rows up and down (07 looped over the rows)."""
    n, h = sub.shape
    y = np.floor(tops[None, :] + _FIVE * gap).astype(np.intp)  # (5, n)
    ok = ((y >= 0) & (y < h)).all(axis=0)
    hit = sub[np.arange(n)[None, :], np.clip(y, 0, h - 1)].all(axis=0)
    return int((hit & ok).sum())


_FIVE = np.arange(5, dtype=np.float64)[:, None]


# ---------------------------------------------------------------- fine: y(line, x)


def _nanmedian(a: np.ndarray, axis: int, keepdims: bool = False) -> np.ndarray:
    """``np.nanmedian`` of a small 2-D array, without its overhead (07 spent a third of the fit there). NaN where a row
    has no number."""
    a = np.moveaxis(a, axis, -1)
    srt = np.sort(np.where(np.isfinite(a), a, np.inf), axis=-1)
    n = np.isfinite(a).sum(axis=-1)
    lo = np.clip((n - 1) // 2, 0, a.shape[-1] - 1)
    hi = np.clip(n // 2, 0, a.shape[-1] - 1)
    out = 0.5 * (np.take_along_axis(srt, lo[..., None], -1)[..., 0] + np.take_along_axis(srt, hi[..., None], -1)[..., 0])
    out = np.where(n > 0, out, np.nan)
    return np.expand_dims(out, axis) if keepdims else out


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
            o = _nanmedian(y - fit, axis=1, keepdims=True)
            o = np.where(np.isfinite(o), o, 0.0)
            # the lines move by their own offsets, but stay near equal gaps: a slur must not pull a line away
            now = (fit - fit.mean(axis=0, keepdims=True)).mean(axis=1, keepdims=True)
            want = now + o
            step = float(np.median(np.diff(want[:, 0])))  # the five lines, as equal gaps, from their own medians
            grid = np.arange(-2, 3)[:, None] * step
            grid = grid + float(np.median(want - grid))
            o = np.clip(want, grid - 0.15 * space, grid + 0.15 * space) - now
            base = fit + o
            c = _nanmedian(y - base, axis=0)  # shared curve: per strip, the median of the lines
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




# ---------------------------------------------------------------- the page


def find_pentagramas(gray: np.ndarray, level: int, runs=None) -> PageStaffs:
    """The pentagramas of a page (normal and small), sorted top to bottom. ``level``: ink is grey below it. ``runs``:
    (ink_t, rl, black, white) of this image at this level when they are already counted."""
    h, w = gray.shape
    if runs is not None:
        ink_t, rl, black, white = runs
    else:
        ink_t = np.ascontiguousarray((gray < level).T)
        rl, black, white = vertical_runs(ink_t)
    space, thick, alt = sizes(black, white, alt=True)
    page = PageStaffs((h, w), space, thick, ink_t=ink_t, rl=rl)
    if not space or not thick:
        page.flags.append("no_sizes")
        return page

    thin_t = (rl > 0) & (rl <= thick + THIN_SS * space)

    # coarse
    half = max(8, int(BAND_SS * space / 2))
    idx = np.arange(0, w, half)
    q = np.add.reduceat(thin_t.view(np.uint8), idx, axis=0, dtype=np.int32).astype(np.float32)
    widths = np.diff(np.r_[idx, w]).astype(np.float32)
    if len(idx) >= 2:
        bands = (q[:-1] + q[1:]) / (widths[:-1] + widths[1:])[:, None]
        centres = (idx[:-1] + half).astype(np.float64)
    else:
        bands = q / widths[:, None]
        centres = np.array([w / 2.0])
    width = max(4, int(round(STRIP_SS * space)))
    sidx = np.arange(0, w, width)
    thin_q = np.add.reduceat(thin_t.view(np.uint8), sidx, axis=0, dtype=np.int32)
    strip_all = sidx + np.diff(np.r_[sidx, w]) / 2.0
    # a skewed scan (Peters Schumann, up to 3 degrees): a band of 12 staff spaces smears each line over most of a staff
    # space, the comb misses it. The bands are then summed from the strips, each moved up or down by the skew (rows
    # y' = y - skew * (x - w / 2)); the combs found go back to page rows.
    skew = _skew(thin_q, width, space)
    shift = np.zeros(len(centres))
    if abs(skew) >= SKEW_MIN:
        page.flags.append(f"skew {skew:.3f}")
        moved = np.zeros_like(thin_q)
        for i, x in enumerate(strip_all):
            d = int(round(skew * (x - w / 2)))
            if d >= 0:
                moved[i, :h - d] = thin_q[i, d:]
            else:
                moved[i, -d:] = thin_q[i, :h + d]
        sw = np.diff(np.r_[sidx, w]).astype(np.float32)
        k_of = np.clip(np.searchsorted(centres, strip_all), 0, len(centres) - 1)  # (bands overlap: each strip feeds
        bands = np.zeros((len(centres), h), dtype=np.float32)                    # the two bands around it)
        tot = np.zeros(len(centres), dtype=np.float32)
        for i in range(len(strip_all)):
            for k in (k_of[i] - 1, k_of[i]):
                if 0 <= k < len(centres) and abs(strip_all[i] - centres[k]) <= half:
                    bands[k] += moved[i]
                    tot[k] += sw[i]
        bands /= np.maximum(tot, 1.0)[:, None]
        shift = skew * (centres - w / 2)
    else:
        skew = 0.0

    def look(gaps: np.ndarray, ref: float, profile: np.ndarray) -> list[Pentagrama]:
        """The pentagramas with these gaps: coarse, then fine."""
        score, gap = _comb(profile, ref, gaps)
        hits = _band_hits(score, gap, ref)
        if skew:
            hits = [[(y + shift[k], g, v) for y, g, v in hs] for k, hs in enumerate(hits)]
        found: list[Pentagrama] = []
        for ch in _chains(hits, centres, ref, ink_t, half, skew):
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
            if mean_gaps.max() > 1.5 * mean_gaps.min() or abs(mean_gaps.mean() - ref) > 0.15 * ref:
                continue  # the comb was forced on lines of another size
            for x0, x1 in _extents(ink_t, fit, sx, xa, xb, thick, ref):
                found.append(Pentagrama(sx, fit, float(x0), float(x1), float(mean_gaps.mean()), thick, seen, rms))
        found = [p for p in found if p.seen >= SHORT_SEEN or p.x1 - p.x0 >= SHORT_SS * ref or _has_partner(p, found, ref)]
        return _drop_near(sorted(found, key=lambda p: p.top), ref)

    staffs = look(space * np.arange(0.92, 1.0801, 0.02), space, bands)
    if alt:  # a larger staff space: keep the one whose pentagramas cover more
        other = look(alt * np.arange(0.92, 1.0801, 0.02), alt, bands)
        if sum(p.x1 - p.x0 for p in other) > sum(p.x1 - p.x0 for p in staffs):
            staffs, space = other, alt
            page.space = alt
            page.flags.append("alt_space")
    if not staffs:
        page.flags.append("no_pentagramas")
        return page

    # small pentagramas (an ossia printed above a system, Polonaises p. 30): only in the rows left free
    free = bands.copy()
    for p in staffs:
        ka, kb = np.searchsorted(centres, [p.x0 - half, p.x1 + half])
        if not skew:
            free[ka:kb, max(0, int(p.top - space)):int(p.bottom + space) + 1] = 0
            continue
        for k in range(ka, kb):
            c = float(np.clip(centres[k], p.x0, p.x1))
            free[k, max(0, int(p.y(0, c) - shift[k] - 1.5 * space)):max(0, int(p.y(4, c) - shift[k] + 1.5 * space) + 1)] = 0
    small = look(space * np.arange(0.6, 0.8601, 0.02), 0.74 * space, free)
    small = [s for s in small if s.seen >= SMALL_SEEN and s.rms <= 0.04 * space and s.space <= 0.85 * space
             and s.x1 - s.x0 >= SMALL_MIN_SS * space and all(
                 min(s.x1, p.x1) <= max(s.x0, p.x0) or s.bottom < p.top - space or s.top > p.bottom + space for p in staffs)]
    for s in small:
        s.small = True
    page.pentagramas = _join_pieces(sorted(staffs + small, key=lambda p: p.top), space)
    return page


JOIN_GAP_SS = 14.0


def _join_pieces(staffs: list[Pentagrama], space: float) -> list[Pentagrama]:
    """Two pieces of one pentagrama: at the same rows (within 0.6 staff space), of about the same size, overlapping in
    x or less than ``JOIN_GAP_SS`` apart. Pencil marks and blank stretches can cut a pentagrama (Beethoven,
    piano-compositions-ii p. 100); a cut over a wider gap stays (contents pages print two columns)."""
    out: list[Pentagrama] = []
    for p in sorted(staffs, key=lambda q: q.x0):
        for o in out:
            if (abs(o.top - p.top) < 0.6 * space and abs(o.bottom - p.bottom) < 0.6 * space
                    and abs(o.space - p.space) < 0.25 * max(o.space, p.space) and p.x0 - o.x1 < JOIN_GAP_SS * space):
                keep_o = o.xs < p.xs[0]
                o.xs = np.r_[o.xs[keep_o], p.xs]
                o.ys = np.c_[o.ys[:, keep_o], p.ys]
                o.x1 = max(o.x1, p.x1)
                o.small = o.small and p.small
                o.space = 0.5 * (o.space + p.space)
                break
        else:
            out.append(p)
    return sorted(out, key=lambda q: q.top)
