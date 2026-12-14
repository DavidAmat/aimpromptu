# Copied from aitu-backend/ocr/lab/granular/det/grupos/fast.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Compiled kernels of the grupos decode (09 Phase 2, task 2.4): the hot array loops of ``predict.decode`` and of ``lab/granular/grupos.py`` (``find_grupo``) and ``palos.py``
(``_runs_of``) written as numba loops that give the same bytes as the numpy / Python code they replace.

Rules (so that the reading does not change): no ``fastmath``; every float32 expression of the numpy code is evaluated in float32 here, operation by operation, with the python scalars
rounded to float32 first (numpy 2: a weak python scalar takes the array's dtype); counts and indexes are integers; the order of the loops is the order of the numpy arrays (C order, first
match wins). The python functions stay in their modules: ``predict.FAST = False`` runs them alone, and ``SHADOW = True`` runs both and raises on any difference.

Numba writes its compiled code next to this file (``__pycache__``, ``cache=True``); a read-only folder needs ``NUMBA_CACHE_DIR``.
"""

from __future__ import annotations

import types

import cv2
import numpy as np
from numba import njit

from aitu_backend.ocr.granular import grupos as GR

SP = GR.SP

SHADOW = False  # run the python path as well and raise when a result differs (a debugging aid for the replay)


# ------------------------------------------------------------------------------------------------ grupos._lines


@njit(cache=True)
def lines_all(T, S, grid, a0, a1, b0, b1, slope_lim, rel, lo_i, hi_i, lo_t, hi_t, reach_min, xs_all, t_all, off, need, fill, xs0, t0, ok0, xs1, t1, ok1):
    """``grupos._lines`` in one pass: every (y at the first palo, y at the last) in the meshgrid's C order that (1) is a straight bar through all the palos (``lo_i/hi_i`` where it may cross palo i, ``lo_t/hi_t``
    where it counts as reached, float32), (2) has thick ink ``T`` under it on ``fill`` of the columns of every gap between two palos (``xs_all/t_all/off``: the columns of the gaps, int64 and
    float32 position along the line, where each gap starts; ``need``: the least count that reaches ``fill``; ``grid`` (G, H, H) uint8: the memo of ``_hits`` that the count hypotheses of one
    grupo share, 0 = not counted, 128 + k = at most k, else 1 + the exact count) and (3) is not a staff line (``not (side share >= 0.9 on both sides)``: ``xs0/xs1`` the columns beyond the first and the last palo).
    -> (ya, yb float32, worst float64, real bool) of the lines of (1) and (2); the caller keeps the ``real`` ones when any is."""
    M = rel.shape[0]
    H = T.shape[0]
    G = off.shape[0] - 1
    na, nb = max(a1 - a0 + 1, 0), max(b1 - b0 + 1, 0)
    cap = min(na * nb, 4096)
    oya = np.empty(cap, np.float32)
    oyb = np.empty(cap, np.float32)
    ow = np.empty(cap, np.float64)
    orl = np.empty(cap, np.bool_)
    n = 0
    # the first palo is at x0 and the last at xn: the line crosses them at ya and yb (rel is exactly 0 and 1, the sums are whole numbers), so only the palos between need the arithmetic;
    # the products of the whole step d = yb - ya with rel[i] are the same for every pair with that step: one table
    dmin = b0 - a1
    nd = max(b1 - a0 - dmin + 1, 0)
    prod = np.empty((M, nd), np.float32)
    for i in range(M):
        for q in range(nd):
            prod[i, q] = np.float32(dmin + q) * rel[i]
    hit_n = np.empty(nb, np.bool_)
    for j in range(nb):
        fb = np.float32(b0 + j)
        hit_n[j] = fb >= lo_t[M - 1] and fb <= hi_t[M - 1]
    for a in range(a0, a1 + 1):
        fa = np.float32(a)
        hit_0 = fa >= lo_t[0] and fa <= hi_t[0]
        for b in range(b0, b1 + 1):
            fb = np.float32(b)
            d = fb - fa
            if abs(d) > slope_lim:
                continue
            ends = 0
            if hit_0:
                ends += 1
            if hit_n[b - b0]:
                ends += 1
            reached = ends
            good = True
            q = b - a - dmin
            for i in range(1, M - 1):
                y = fa + prod[i, q]
                if not (y >= lo_i[i] and y <= hi_i[i]):
                    good = False
                    break
                if y >= lo_t[i] and y <= hi_t[i]:
                    reached += 1
            if not good:
                continue
            if not (ends == 2 or np.float64(reached) >= reach_min):
                continue
            w = 1.0
            for g in range(G):
                lo, hi = off[g], off[g + 1]
                cnt = hi - lo
                c = grid[g, a, b]
                hits = 0.0
                if 0 < c < 128:
                    hits = np.float64(c - 1)
                elif c == 0 or np.int64(c) - 128 >= need[g]:
                    miss = 0
                    lim = cnt - need[g]
                    dead = False
                    for q in range(lo, hi):
                        y = np.int32(np.rint(fa + d * t_all[q]))
                        if y < 0:
                            y = 0
                        elif y > H - 1:
                            y = H - 1
                        if not T[y, xs_all[q]]:
                            miss += 1
                            if miss > lim:
                                dead = True
                                break
                    if dead:
                        grid[g, a, b] = 128 + (cnt - miss)
                    else:
                        grid[g, a, b] = cnt - miss + 1
                        hits = np.float64(cnt - miss)
                r = hits / np.float64(cnt)
                if r < w:
                    w = r
                if not w >= fill:
                    break
            if not w >= fill:
                continue
            both = True
            for side in range(2):
                if side == 0:
                    if not ok0:
                        both = False
                        break
                    xs, t = xs0, t0
                else:
                    if not ok1:
                        both = False
                        break
                    xs, t = xs1, t1
                k = 0
                for q in range(xs.shape[0]):
                    y = np.int32(np.rint(fa + d * t[q]))
                    if y < 0:
                        y = 0
                    elif y > H - 1:
                        y = H - 1
                    if S[y, xs[q]]:
                        k += 1
                if not (np.float64(k) / np.float64(xs.shape[0]) >= 0.9):
                    both = False
                    break
            if n == cap:  # grow
                cap *= 4
                nya = np.empty(cap, np.float32)
                nyb = np.empty(cap, np.float32)
                nw = np.empty(cap, np.float64)
                nrl = np.empty(cap, np.bool_)
                nya[:n] = oya[:n]
                nyb[:n] = oyb[:n]
                nw[:n] = ow[:n]
                nrl[:n] = orl[:n]
                oya, oyb, ow, orl = nya, nyb, nw, nrl
            oya[n] = fa
            oyb[n] = fb
            ow[n] = w
            orl[n] = not both
            n += 1
    return oya[:n].copy(), oyb[:n].copy(), ow[:n].copy(), orl[:n].copy()


# ------------------------------------------------------------------------------------------------ predict.peaks


@njit(cache=True)
def _peaks(m, thr):
    H, W = m.shape
    cap = 256
    ys = np.empty(cap, np.int64)
    xs = np.empty(cap, np.int64)
    n = 0
    for y in range(H):
        for x in range(W):
            v = m[y, x]
            if not v >= thr:
                continue
            top = True
            for yy in range(max(y - 1, 0), min(y + 2, H)):
                for xx in range(max(x - 1, 0), min(x + 2, W)):
                    if m[yy, xx] > v:
                        top = False
            if top and v == v:
                if n == cap:
                    cap *= 4
                    ny = np.empty(cap, np.int64)
                    nx = np.empty(cap, np.int64)
                    ny[:n] = ys[:n]
                    nx[:n] = xs[:n]
                    ys, xs = ny, nx
                ys[n] = y
                xs[n] = x
                n += 1
    return ys[:n], xs[:n]


def peaks(m: np.ndarray, thr: float):
    """``predict.peaks``: the cells equal to the maximum of their 3 x 3 neighbourhood (the border pads with -inf) and at or above ``thr`` (rounded to float32, as torch does), row by row."""
    ys, xs = _peaks(m, np.float32(thr))
    return list(zip(ys.tolist(), xs.tolist()))


# ------------------------------------------------------------------------------------------------ palos.PaloImage / grupos.BeamImage of a grey array


@njit(cache=True)
def runs_of(m):
    """``palos._runs_of``: for every pixel the first and the last column of the run of ink (or of white) it lies in, + 1 / - 1 at a white pixel: int32 (H, W) twice."""
    H, W = m.shape
    s = np.empty((H, W), np.int32)
    e = np.empty((H, W), np.int32)
    for y in range(H):
        last = -1
        for x in range(W):
            if not m[y, x]:
                last = x
            s[y, x] = last + 1
        nxt = W
        for x in range(W - 1, -1, -1):
            if not m[y, x]:
                nxt = x
            e[y, x] = nxt - 1
    return s, e


def palo_image(img: np.ndarray):
    """``palos.PaloImage(img)`` (no band) with the compiled runs."""
    P = GR.P
    im = P.PaloImage.__new__(P.PaloImage)
    im.img = img
    im.H, im.W = img.shape
    bg, dark = float(np.percentile(img, 80)), float(np.percentile(img, 1))
    im.L = img < bg - P.LENIENT_K * max(bg - dark, 1.0)
    thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
    im.S = img < thr
    im.Ls, im.Le = runs_of(im.L)
    im.Ss, im.Se = runs_of(im.S)
    im.top = np.zeros(im.W, np.float32)
    im.bottom = np.full(im.W, im.H, np.float32)
    im.lw = P._line_width(im.S)
    return im


def beam_image(img: np.ndarray):
    """``grupos.BeamImage(img)`` of a grey array (no crop id: no foreign ink to take out)."""
    bi = GR.BeamImage.__new__(GR.BeamImage)
    im = palo_image(img)
    bi.im = im
    bi.H, bi.W = im.H, im.W
    bi.foreign = None
    bi.S = im.S.copy()
    bi.lw = im.lw
    bi._T = {}
    bi._memo = {}
    bi._grid = {}
    bi._Sp = None
    return bi


def image(crop):
    """``grupos.image``: a ``BeamImage`` of a grey array is built here, anything else as in ``grupos.py``."""
    if isinstance(crop, GR.BeamImage):
        return crop
    if isinstance(crop, np.ndarray):
        return beam_image(crop)
    return GR.image(crop)


# ------------------------------------------------------------------------------------------------ grupos._fit_edges


@njit(cache=True)
def edge_points(Sp, xs, xa, xb, y0, y1, out, reach):
    """``grupos._edge_points``: (x + 0.5, row of the edge) of the columns ``xs`` that have an edge, as float64 arrays (``Sp``: the strict ink with a white border of one row all round)."""
    Hp, Wp = Sp.shape
    H, W = Hp - 2, Wp - 2
    n = xs.shape[0]
    ox = np.empty(n, np.float64)
    oy = np.empty(n, np.float64)
    m = 0
    den = max(xb - xa, 1e-6)
    add1 = 1 if out == 1 else 0
    for i in range(n):
        x = xs[i]
        t = (np.float64(x) + 0.5 - xa) / den
        e = y0 + t * (y1 - y0)
        r = np.int64(np.rint(e)) - add1
        r0 = r - 3 * out
        xc = min(max(x, -1), W) + 1
        ok0 = Sp[min(max(r0, -1), H) + 1, xc]
        r1 = r0 - out
        if not ok0:
            if not Sp[min(max(r1, -1), H) + 1, xc]:
                continue
            r0 = r1
        k = 0
        for j in range(1, reach + 5):
            if Sp[min(max(r0 + out * j, -1), H) + 1, xc]:
                k += 1
            else:
                break
        if k < reach + 4:
            ox[m] = np.float64(x) + 0.5
            oy[m] = np.float64(r0 + out * k + add1)
            m += 1
    return ox[:m].copy(), oy[:m].copy()


@njit(cache=True)
def keep_near(xx, yy, y0, y1, xa, xb, reach):
    """``np.abs(yy - (y0 + (xx - xa) / max(xb - xa, 1e-6) * (y1 - y0))) <= reach``"""
    n = xx.shape[0]
    out = np.empty(n, np.bool_)
    den = max(xb - xa, 1e-6)
    for i in range(n):
        out[i] = abs(yy[i] - (y0 + (xx[i] - xa) / den * (y1 - y0))) <= reach
    return out


@njit(cache=True)
def keep_line(xx, yy, p0, p1, tol):
    """``np.abs(yy - np.polyval([p0, p1], xx)) <= tol`` (polyval: (0 * x + p0) * x + p1)"""
    n = xx.shape[0]
    out = np.empty(n, np.bool_)
    for i in range(n):
        out[i] = abs(yy[i] - ((0.0 * xx[i] + p0) * xx[i] + p1)) <= tol
    return out


@njit(cache=True)
def keep_stats(xx, keep):
    """(``keep.sum()``, ``np.ptp(xx[keep])`` (0 when none))"""
    n = 0
    lo = 0.0
    hi = 0.0
    for i in range(xx.shape[0]):
        if keep[i]:
            if n == 0:
                lo = xx[i]
                hi = xx[i]
            else:
                if xx[i] < lo:
                    lo = xx[i]
                if xx[i] > hi:
                    hi = xx[i]
            n += 1
    return n, hi - lo


@njit(cache=True)
def stem_free(xs, lo, hi):
    """``xs`` without the columns inside any of the stems [lo[i], hi[i])"""
    out = np.empty(xs.shape[0], xs.dtype)
    m = 0
    for q in range(xs.shape[0]):
        x = xs[q]
        ok = True
        for i in range(lo.shape[0]):
            if lo[i] <= x and x < hi[i]:
                ok = False
                break
        if ok:
            out[m] = x
            m += 1
    return out[:m].copy()


def fit_edges(bi, bars, ms, reach: int = 9) -> None:
    """``grupos._fit_edges`` with the compiled edge points and tests (the line fit stays ``np.polyfit``: its LAPACK bits are the reference)."""
    Sp = bi.Sp
    lo = np.array([m.box[0] - 2 for m in ms], np.float64)
    hi = np.array([m.box[2] + 2 for m in ms], np.float64)
    new = []
    for bar in bars:
        (xa, ta), (xb, tb), (_, bb), (_, ba) = bar.poly
        xs = np.arange(int(np.ceil(xa)), int(np.floor(xb)))
        xs = stem_free(xs, lo, hi)
        if len(xs) < 8 or (bar.stub and len(xs) < 12):
            new.append(None)
            continue
        res = []
        for y0, y1, out in ((ta, tb, -1), (ba, bb, 1)):
            xx, yy = edge_points(Sp, xs, float(xa), float(xb), float(y0), float(y1), out, reach)
            if len(xx) < max(6, 0.3 * len(xs)):
                res.append(None)
                continue
            keep = keep_near(xx, yy, float(y0), float(y1), float(xa), float(xb), float(reach))
            f = None
            for _ in range(4):
                nk, rng = keep_stats(xx, keep)
                if nk < 6 or rng < 6:
                    break
                f = np.polyfit(xx[keep], yy[keep], 1)
                keep = keep_line(xx, yy, f[0], f[1], 1.6)
            nk = int(keep.sum())
            res.append(f if f is not None and nk >= max(6, 0.25 * len(xs)) else None)
        new.append(res)
    for bar, res in zip(bars, new):
        if res is None:
            continue
        (xa, ta), (xb, tb), (_, bb), (_, ba) = bar.poly
        for f, i in ((res[0], 0), (res[1], 1)):
            if f is None:
                continue
            ya, yb = float(np.polyval(f, xa)), float(np.polyval(f, xb))
            o = (ta, tb) if i == 0 else (ba, bb)
            if abs(ya - o[0]) <= reach and abs(yb - o[1]) <= reach:
                if i == 0:
                    bar.poly[0][1], bar.poly[1][1] = ya, yb
                else:
                    bar.poly[3][1], bar.poly[2][1] = ya, yb


# ------------------------------------------------------------------------------------------------ grupos.Straight


@njit(cache=True)
def _gather(Sp, yc, D, xs):
    """``Sp[np.clip(ys, -1, H) + 1, np.clip(xs, -1, W) + 1]`` with ``ys = np.rint(yc[None, :] + D[:, None] - 0.5).astype(int)``: bool (len(D), len(xs))"""
    Hp, Wp = Sp.shape
    H, W = Hp - 2, Wp - 2
    R, C = D.shape[0], xs.shape[0]
    out = np.empty((R, C), np.bool_)
    for j in range(C):
        xc = min(max(xs[j], -1), W) + 1
        for i in range(R):
            y = np.int64(np.rint(yc[j] + np.float64(D[i]) - 0.5))
            out[i, j] = Sp[min(max(y, -1), H) + 1, xc]
    return out


@njit(cache=True)
def _row_counts(Sp, yc, D, xs):
    """``_gather(...).sum(1)`` without the (rows, columns) array: int64 (len(D),)"""
    Hp, Wp = Sp.shape
    H, W = Hp - 2, Wp - 2
    R, C = D.shape[0], xs.shape[0]
    out = np.zeros(R, np.int64)
    for j in range(C):
        xc = min(max(xs[j], -1), W) + 1
        for i in range(R):
            y = np.int64(np.rint(yc[j] + np.float64(D[i]) - 0.5))
            if Sp[min(max(y, -1), H) + 1, xc]:
                out[i] += 1
    return out


@njit(cache=True)
def _row_counts_many(Sp, yc2, D, xs):
    """for every row of ``yc2`` (one slope each): ``_row_counts``: int64 (len(yc2), len(D))"""
    n = yc2.shape[0]
    out = np.zeros((n, D.shape[0]), np.int64)
    for k in range(n):
        out[k] = _row_counts(Sp, yc2[k], D, xs)
    return out


class FStraight(GR.Straight):
    """``grupos.Straight`` with the reads of the ink compiled (the same numbers: the line is evaluated in numpy, the gather of the ink in numba)."""

    def at(self, xs, ds: float = 0.0, r0: int = 0, r1: int | None = None):
        xs = np.asarray(xs, int)
        yc = self.y(xs + 0.5) + ds * (xs - xs.mean())
        return _gather(self.bi.Sp, yc, self.D[r0:r1], xs)

    def profs(self, xs, dss, r0: int = 0, r1: int | None = None) -> np.ndarray:
        xs = np.asarray(xs, int)
        yc = self.y(xs + 0.5)[None, :] + np.asarray(dss, float)[:, None] * (xs - xs.mean())[None, :]
        return _row_counts_many(self.bi.Sp, yc, self.D[r0:r1], xs) / float(len(xs))

    def prof(self, xs, ds: float = 0.0, r0: int = 0, r1: int | None = None) -> np.ndarray:
        xs = np.asarray(xs, int)
        yc = self.y(xs + 0.5) + ds * (xs - xs.mean())
        return _row_counts(self.bi.Sp, yc, self.D[r0:r1], xs) / float(len(xs))


# ------------------------------------------------------------------------------------------------ predict.palo_end / stem_run


@njit(cache=True)
def walk(pm, c0, c1, y, last, step, gap, thr):
    """The last row of the walk of ``predict.palo_end`` / ``stem_run`` along the columns c0:c1 of the palo mask from row ``y`` by ``step`` (a gap of ``gap`` rows is crossed); ``last``: what it returns when no row has palo."""
    H = pm.shape[0]
    miss = 0
    while 0 <= y < H:
        top = pm[y, c0]
        for c in range(c0 + 1, c1):
            if pm[y, c] > top:
                top = pm[y, c]
        if top >= thr:
            last, miss = y, 0
        else:
            miss += 1
            if miss > gap:
                break
        y += step
    return last


# ------------------------------------------------------------------------------------------------ grupos.BeamImage.bar


@njit(cache=True)
def _run_hist(long):
    """the lengths (7 to 20) of the vertical runs of True of the columns that have any, as a histogram of 24 bins, and how many runs of those lengths there are"""
    H, W = long.shape
    h = np.zeros(24, np.int64)
    n = 0
    for x in range(W):
        y = 0
        while y < H:
            if long[y, x]:
                y0 = y
                while y < H and long[y, x]:
                    y += 1
                t = y - y0
                if 7 <= t <= 20:
                    h[t] += 1
                    n += 1
            else:
                y += 1
    return h, n


def bar_of(bi):
    """``BeamImage.bar`` with the runs counted in a loop (the same number; it is kept on the image as ``_bar``)."""
    if not hasattr(bi, "_bar"):
        T = bi.T(max(bi.lw + 4, 7)).astype(np.uint8)
        long = np.zeros_like(T)
        for sl in (0.0, 0.15, 0.3, -0.15, -0.3):
            n = 25
            off = [int(round(sl * c)) for c in range(n)]
            k = np.zeros((max(off) - min(off) + 1, n), np.uint8)
            for c, o in enumerate(off):
                k[o - min(off), c] = 1
            long |= cv2.morphologyEx(T, cv2.MORPH_OPEN, k)
        long = (long > 0) & (T > 0)
        h, n = _run_hist(long)
        bi._bar = None
        if n >= 60:
            hf = h.astype(float)
            hf = hf[:-1] + hf[1:]
            bi._bar = float(hf.argmax()) + 0.5
    return bi._bar


# ------------------------------------------------------------------------------------------------ np.median of a short vector


@njit(cache=True)
def _median(a):
    s = np.sort(a)
    n = s.shape[0]
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2


def median(a) -> float:
    """``float(np.median(a))`` for a non-empty float32 / float64 vector without nan (the two middle values are averaged in the dtype of ``a``, as ``np.mean`` does)."""
    a = np.asarray(a)
    if a.dtype not in (np.float32, np.float64) or a.ndim != 1 or a.size == 0:
        return float(np.median(a))
    return float(_median(a))


# ------------------------------------------------------------------------------------------------ grupos._turn


@njit(cache=True)
def _pairwise(a, n):
    """numpy's ``DOUBLE_pairwise_sum`` of a[:n] for n <= 128 (the order of the additions of ``np.add.reduce`` on a contiguous float64 vector)"""
    if n < 8:
        res = 0.0
        for i in range(n):
            res += a[i]
        return res
    r0 = a[0]
    r1 = a[1]
    r2 = a[2]
    r3 = a[3]
    r4 = a[4]
    r5 = a[5]
    r6 = a[6]
    r7 = a[7]
    i = 8
    while i < n - (n % 8):
        r0 += a[i]
        r1 += a[i + 1]
        r2 += a[i + 2]
        r3 += a[i + 3]
        r4 += a[i + 4]
        r5 += a[i + 5]
        r6 += a[i + 6]
        r7 += a[i + 7]
        i += 8
    res = ((r0 + r1) + (r2 + r3)) + ((r4 + r5) + (r6 + r7))
    while i < n:
        res += a[i]
        i += 1
    return res


@njit(cache=True)
def sharp_rows(pr):
    """``[float((np.diff(p) ** 2).sum()) for p in pr]`` for rows of at most 129 values"""
    n, m = pr.shape
    out = np.empty(n, np.float64)
    sq = np.empty(max(m - 1, 1), np.float64)
    for k in range(n):
        for j in range(m - 1):
            d = pr[k, j + 1] - pr[k, j]
            sq[j] = d * d
        out[k] = _pairwise(sq, m - 1) if m > 1 else 0.0
    return out


def turn(bi, x0, xn, A: float, B: float, allx: np.ndarray):
    """``grupos._turn`` (the same memo key and the same answer) with the reads of the ink and the sharpness compiled."""
    key = ("turn", A, B, x0, xn, allx.tobytes())
    r = bi._memo.get(key)
    if r is None:
        reach = int(0.6 * SP)
        da = np.arange(-24, 25) / 2
        ya, yb = A + da, B - da
        s = (yb - ya) / max(xn - x0, 1e-6)
        xs = np.asarray(allx, int)
        yc = (ya[:, None] + s[:, None] * ((xs + 0.5)[None, :] - x0)) + 0.0 * (xs - xs.mean())[None, :]
        D = np.arange(-reach, reach + 1)
        sel = np.flatnonzero((_row_counts_many(bi.Sp, yc, D[reach - 2:reach + 3], xs) / float(len(xs))).min(1) >= 0.8)  # a bar at the base line
        best = None
        if len(sel):
            pr = _row_counts_many(bi.Sp, np.ascontiguousarray(yc[sel]), D, xs) / float(len(xs))
            q = sharp_rows(pr) if pr.shape[1] <= 129 else np.array([float((np.diff(p) ** 2).sum()) for p in pr])
            i = int(np.argmax(q))  # (the first of the sharpest)
            best = (q[i], float(ya[sel[i]]), float(yb[sel[i]]))
        r = (A, B) if best is None else (best[1], best[2])
        if len(bi._memo) >= 512:
            bi._memo.clear()
        bi._memo[key] = r
    return r


# ------------------------------------------------------------------------------------------------ puntillos.digits.merge_pieces


@njit(cache=True)
def first_merge_pair(b, sp):
    """The first pair (i, j), i < j, in the order of the nested loops of ``digits.merge_pieces``, whose boxes (x0, y0, x1, y1 in the rows of ``b``) are pieces of one glyph; (-1, -1): none."""
    n = b.shape[0]
    for i in range(n):
        for j in range(i + 1, n):
            ov = min(b[i, 2], b[j, 2]) - max(b[i, 0], b[j, 0])
            gap = max(b[i, 1], b[j, 1]) - min(b[i, 3], b[j, 3])
            if ov >= 0.5 * min(b[i, 2] - b[i, 0], b[j, 2] - b[j, 0]) and gap <= 0.45 * sp and max(b[i, 3], b[j, 3]) - min(b[i, 1], b[j, 1]) <= 2.0 * sp:
                return i, j
    return -1, -1


# ------------------------------------------------------------------------------------------------ the 3 x 3 peaks of the heat maps of the other decoders


@njit(cache=True)
def _keep3(h, thr):
    C, H, W = h.shape
    out = np.zeros((C, H, W), np.bool_)
    for c in range(C):
        for y in range(H):
            for x in range(W):
                v = h[c, y, x]
                if not v >= thr:
                    continue
                top = True
                for yy in range(max(y - 1, 0), min(y + 2, H)):
                    for xx in range(max(x - 1, 0), min(x + 2, W)):
                        if h[c, yy, xx] > v:
                            top = False
                out[c, y, x] = top
    return out


def keep_peaks(heat: np.ndarray, min_score: float):
    """``(F.max_pool2d(t, 3, 1, 1)[0].numpy() == heat) & (heat >= min_score)`` of a (C, h, w) (or (h, w)) float32 heat map: the cells that are the maximum of their 3 x 3 neighbourhood and at or above
    ``min_score`` (rounded to float32 as numpy and torch do); None when the array is not what the loop takes (the caller runs torch)."""
    if heat.dtype != np.float32 or heat.ndim not in (2, 3) or np.isnan(heat).any():
        return None
    k = _keep3(heat if heat.ndim == 3 else heat[None], np.float32(min_score))
    return k if heat.ndim == 3 else k[0]


@njit(cache=True)
def _pool5(h):
    _, H, W = h.shape
    out = np.empty((H, W), np.float32)
    for y in range(H):
        for x in range(W):
            m = max(h[0, y, x], h[1, y, x])
            for yy in range(max(y - 2, 0), min(y + 3, H)):
                for xx in range(max(x - 2, 0), min(x + 3, W)):
                    v = max(h[0, yy, xx], h[1, yy, xx])
                    if v > m:
                        m = v
            out[y, x] = m
    return out


def neg_pool(heat2: np.ndarray):
    """``F.max_pool2d(torch.from_numpy(heat2).max(0)[0][None, None], 5, 1, 2)[0, 0].numpy()`` of a (2, h, w) float32 map; None when the loop does not take it"""
    if heat2.dtype != np.float32 or heat2.ndim != 3 or heat2.shape[0] != 2 or np.isnan(heat2).any():
        return None
    return _pool5(heat2)


# ------------------------------------------------------------------------------------------------ pentagramas.detect._sets_in


@njit(cache=True)
def sets_combos(ys, four, sp_min, sp_max, res):
    """The candidates (i, ki, m, j, got) of the triple loop of ``detect._sets_in`` (non-partial) that pass its grid test (``_grid``: for each k after ki the line nearest to its place within the tolerance,
    first one on a tie; at least four lines, the line ki + m is ys[j]), in the order of the loops: int64 (n, 4) and (n, 5) with -1 for a line not found."""
    n = ys.shape[0]
    cap = 64
    meta = np.empty((cap, 4), np.int64)
    gots = np.empty((cap, 5), np.int64)
    c = 0
    nki = 2 if four else 1
    for i in range(n):
        for ki in range(nki):
            for m in range(1, nki + 1):
                for j in range(i + 1, n):
                    D = ys[j] - ys[i]
                    d = D / m
                    if d < sp_min:
                        continue
                    if d > sp_max:
                        break
                    tol = max(2.0, res * d)
                    got = np.full(5, -1, np.int64)
                    got[ki] = i
                    for k in range(ki + 1, 5):
                        want = ys[i] + (k - ki) * d
                        best = -1
                        for q in range(i + 1, n):
                            if abs(ys[q] - want) <= tol and (best < 0 or abs(ys[q] - want) < abs(ys[best] - want)):
                                best = q
                            if ys[q] > want + tol:
                                break
                        if best >= 0:
                            got[k] = best
                    cnt = 0
                    for k in range(5):
                        if got[k] >= 0:
                            cnt += 1
                    if ki + m > 4 or got[min(ki + m, 4)] != j or cnt < 4:
                        continue
                    if c == cap:
                        cap *= 4
                        nm = np.empty((cap, 4), np.int64)
                        ng = np.empty((cap, 5), np.int64)
                        nm[:c] = meta[:c]
                        ng[:c] = gots[:c]
                        meta, gots = nm, ng
                    meta[c, 0] = i
                    meta[c, 1] = ki
                    meta[c, 2] = m
                    meta[c, 3] = j
                    gots[c] = got
                    c += 1
    return meta[:c].copy(), gots[:c].copy()


# ------------------------------------------------------------------------------------------------ tiles.line_thickness


@njit(cache=True)
def _thickness_runs(ink, y):
    """the thickness runs of ``tiles.line_thickness`` along one staff line ``y`` (float64 per column, nan where there is none): int64 array"""
    H, W = ink.shape
    out = np.empty(W // 7 + 2, np.int64)
    n = 0
    seen = 0
    for x in range(W):
        if y[x] != y[x]:
            continue
        take = seen % 7 == 0
        seen += 1
        if not take:
            continue
        yc = np.int64(np.rint(y[x]))
        if not (6 <= yc < H - 6):
            continue
        any_ = False
        for r in range(yc - 3, yc + 4):
            if ink[r, x]:
                any_ = True
        if not any_:
            continue
        y0 = yc
        while y0 > 0 and ink[y0 - 1, x]:
            y0 -= 1
        y1 = yc
        while y1 < H - 1 and ink[y1 + 1, x]:
            y1 += 1
        if ink[yc, x]:
            out[n] = y1 - y0 + 1
            n += 1
    return out[:n]


def thickness_runs(ink: np.ndarray, y) -> np.ndarray:
    return _thickness_runs(ink, np.asarray(y, np.float64))


def _columns_between(ms, k) -> np.ndarray:
    return GR._columns_between(ms, k)


def lines_fast(bi, ms, h: int, tol: int = 4, fill: float = GR.FILL_LINE):
    """``grupos._lines`` (the same arrays, byte for byte) with its two heavy loops compiled: -> (ya (n,), yb (n,), worst fill (n,))."""
    if SHADOW:
        o = GR._lines(bi, ms, h, tol, fill)
        r = _lines(bi, ms, h, tol, fill)
        assert all(a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes() for a, b in zip(o, r)), "shadow: _lines differs"
        return r
    return _lines(bi, ms, h, tol, fill)


def _lines(bi, ms, h, tol, fill):
    x0, xn = ms[0].x, ms[-1].x
    if not xn - x0 > 0:
        return GR._lines(bi, ms, h, tol, fill)
    inner = [tol + int((max(m.left, m.right) - 1) * 1.0 * SP) for m in ms]
    # what ``_lines`` reads of the members: x, the box (the columns between them and beyond), the tip and the edge of the heads (the rows), up, and the counts only through ``inner``
    memo = bi.__dict__.setdefault("_flines", {})
    key = (h, fill, tol, tuple((m.x, tuple(m.box), int(m.tip), int(m.y_edge), m.up, tl) for m, tl in zip(ms, inner)))
    r = memo.get(key)
    if r is None:
        if len(memo) >= 256:
            memo.clear()
        r = memo[key] = _lines_new(bi, ms, h, tol, fill, x0, xn, inner)
    return r


def _lines_new(bi, ms, h, tol, fill, x0, xn, inner):
    T = bi.T(h)
    (a0, a1), (b0, b1) = GR._y_range(ms[0], inner[0]), GR._y_range(ms[-1], inner[-1])
    rel = np.array([np.float32((m.x - x0) / (xn - x0)) for m in ms], np.float32)
    lo_i = np.array([GR._y_range(m, tl)[0] for m, tl in zip(ms, inner)], np.float32)
    hi_i = np.array([GR._y_range(m, tl)[1] for m, tl in zip(ms, inner)], np.float32)
    lo_t = np.array([GR._y_range(m, tol)[0] for m in ms], np.float32)
    hi_t = np.array([GR._y_range(m, tol)[1] for m in ms], np.float32)
    gaps, keys = [], []
    for k in range(len(ms) - 1):
        xs = GR._columns_between(ms, k)
        if len(xs) < 3:
            continue
        keys.append((int(xs[0]), len(xs)))
        if len(xs) > 40:
            xs = xs[np.linspace(0, len(xs) - 1, 40).round().astype(int)]
        if xs.min() < 0 or xs.max() >= bi.W:
            return GR._lines(bi, ms, h, tol, fill)  # (the numpy code wraps or raises on such a column: it keeps doing so)
        gaps.append(xs.astype(np.int64))
    G = len(gaps)
    xs_all = np.concatenate(gaps) if G else np.zeros(0, np.int64)
    t_all = ((xs_all - x0) / (xn - x0)).astype(np.float32)
    off = np.concatenate([[0], np.cumsum([len(g) for g in gaps])]).astype(np.int64)
    need = np.array([next((c for c in range(len(g) + 1) if c / len(g) >= fill), len(g) + 1) for g in gaps], np.int64)
    mkey = (h, tuple(keys), x0, xn)  # the memo of one grupo's gaps on this ink (the count hypotheses ask for the same lines again)
    memo = bi.__dict__.setdefault("_fgrid", {})
    grid = memo.get(mkey)
    if grid is None:
        if len(memo) >= 6:
            memo.clear()
        grid = memo[mkey] = np.zeros((max(G, 1), bi.H, bi.H), np.uint8)
    sides = []
    for xs in (np.arange(int(ms[0].box[0]) - 30, int(ms[0].box[0]) - 10), np.arange(int(ms[-1].box[2]) + 10, int(ms[-1].box[2]) + 30)):
        xs = xs[(xs >= 0) & (xs < bi.W)]
        sides.append((xs.astype(np.int64), ((xs - x0) / (xn - x0)).astype(np.float32), len(xs) >= 8))
    ya, yb, worst, real = lines_all(T, bi.S, grid, max(a0, 0), min(a1, bi.H - 1), max(b0, 0), min(b1, bi.H - 1), np.float32(GR.MAX_SLOPE * (xn - x0)), rel, lo_i, hi_i, lo_t, hi_t,
                                    float(max(1, 0.4 * len(ms))), xs_all, t_all, off, need, float(fill), sides[0][0], sides[0][1], sides[0][2], sides[1][0], sides[1][1], sides[1][2])
    if not G:
        worst = worst.astype(np.float32)  # (no gap to count: the numpy code leaves its float32 ones)
    if real.any():  # (a horizontal bar that lies exactly on a staff line keeps its other rows)
        ya, yb, worst = ya[real], yb[real], worst[real]
    return ya, yb, worst


# ------------------------------------------------------------------------------------------------ grupos.find_grupo (a copy with the compiled _lines)
# The body of ``lab/granular/grupos.py: find_grupo`` and ``_find`` as they are, with ``GR.`` in front of the helpers that stay there and ``lines`` for ``_lines``.


def find_grupo(crop, members: list[Member], small: bool = False, unit: float | None = None, debug: dict | None = None) -> Grupo:
    """The pack of líneas gruesas that joins the members of one grupo (left to right). ``small``: notas de adorno. ``unit``: the thickness of one bar."""
    bi = image(crop)
    hs = (max(bi.lw + 2, 5), max(bi.lw + 1, 4)) if small else (max(bi.lw + 3, 7), max(bi.lw + 2, 6))
    first = None
    for h, fill in ((hs[0], GR.FILL_LINE), (hs[1], GR.FILL_LINE), (hs[1], 0.8)):  # thinner bars, bars with white specks
        g = _find(bi, members, small, unit, debug, h, fill)
        if first is None or (g.ok and not first.ok):
            first = g
        if g.ok or not (g.reason == "no-beam" or "beyond" in g.reason):
            break
    return first


def _find(bi: BeamImage, members, small: bool, unit, debug, h: int, fill: float) -> Grupo:
    ms = list(members)
    if len(ms) < 2:
        return GR.Grupo(reason="members")
    if any(b.x - a.x < 4 for a, b in zip(ms, ms[1:])):
        return GR.Grupo(reason="order")
    ya, yb, wf = lines_fast(bi, ms, h, fill=fill)
    if not len(ya):
        return GR.Grupo(reason="no-beam")
    ups = {m.up for m in ms}
    inward = 0 if len(ups) == 2 else (1 if ms[0].up else -1)
    nmax = max(max(m.left, m.right) for m in ms)
    mid = 0.5 * (ya + yb)
    # the outermost bar: the lines nearest to the tips; its centre = the median of the lines within one bar of it
    if inward == 0:
        best = wf >= wf.max() - 1e-6
        ref = median(mid[best])
        near = np.abs(mid - ref) <= 0.35 * SP
    else:
        ref = float(mid.min() if inward == 1 else mid.max())
        near = np.abs(mid - ref) <= 0.3 * SP
    A, B = median(ya[near]), median(yb[near])
    x0, xn = ms[0].x, ms[-1].x
    reach = int((nmax + 1) * 1.0 * SP + 10)
    pairs = [GR._columns_between(ms, k) for k in range(len(ms) - 1)]
    allx = np.concatenate([p for p in pairs if len(p)]) if any(len(p) for p in pairs) else np.arange(int(x0), int(xn) + 1)
    if len(allx) > 160:
        allx = allx[np.linspace(0, len(allx) - 1, 160).round().astype(int)]
    A, B = turn(bi, x0, xn, A, B, allx)
    st = FStraight(bi, x0, A, xn, B, reach)
    D = st.D
    min_t = max(bi.lw + (1 if small else 2), 4 if small else 5)
    pairs_key = tuple((int(p[0]), len(p)) if len(p) else None for p in pairs)
    key = ("packs", A, B, x0, xn, reach, int(ms[0].box[0]), int(ms[-1].box[2]), pairs_key, small, unit, inward, min_t)
    mm = bi._memo.get(key)  # what the straightened ink says depends on the counts of the members only through ``reach`` (and ``inward``)
    if mm is None:
        mm = GR._packs(bi, st, ms, pairs, small, unit, inward, min_t, reach)
        if len(bi._memo) >= 512:
            bi._memo.clear()
        bi._memo[key] = mm
    hole, lines, outward, packs = mm
    if hole:  # a bar has no hole: the bar of a tremolo cut by a chord, two bars that face each other
        return GR.Grupo(reason="no-beam: the bar has a hole")
    trim = GR._trimmer(bi, lines, D, unit)
    if debug is not None:
        debug.update(line=(x0, A, xn, B), packs=packs, st=st)
    if outward and all(outward):
        return GR.Grupo(reason="levels: a bar beyond the palos' tips")
    # the thickness of one bar: the thinnest band of the base
    if unit is None:
        one = []
        for k, pk in enumerate(packs):
            n = min(ms[k].right, ms[k + 1].left)
            if pk and pk[1] and n:
                th = sorted((b[1] - b[0] for b in pk[1]), reverse=True)
                one += th[:n] if len(th) >= n else [sum(th) / n]
        unit_g = median(one) if one else None
        if unit_g is not None and not ((0.16 if small else 0.22) * SP <= unit_g <= 0.8 * SP):
            unit_g = None
    else:
        unit_g = unit
    crop_bar, own = bar_of(bi), unit_g
    if crop_bar is not None and not small:  # the crop's own bars say how thick one bar is (a steep one is thicker in a column)
        crop_bar = max(crop_bar, 0.38 * SP) * 0.93 * (1 + 0.5 * st.s ** 2)
        if unit_g is None or not (0.72 * crop_bar <= unit_g <= 1.3 * crop_bar):
            unit_g = crop_bar
    else:
        crop_bar = None
    bars: list[Bar] = []
    lev_of: list = []
    why = ""
    mixed = False
    for k, xs in enumerate(pairs):
        n = min(ms[k].right, ms[k + 1].left)
        pk = packs[k]
        if pk is None:
            lev_of.append(None)
            continue
        ds, ch, xs, _ = pk
        if n == 0:
            return GR.Grupo(reason="levels: the truth has none between two members")
        if len(ch) > n:  # a thick staff line or a slur beside the pack
            ch = [b for b in ch if b[1] - b[0] >= 0.62 * (unit_g or max(c - a for a, c in ch))]
        lv = GR._levels(ch, n, min(own, unit_g) if own and len(ch) == n else unit_g, unit_g)
        if lv is None and ms[k].up != ms[k + 1].up and 1 <= len(ch) < n:
            # the palos of this pair point opposite ways: the inner levels of each side stay on its own side of the base
            lv = GR._levels(ch, len(ch), unit_g)
            mixed = mixed or lv is not None
        if lv is None:
            why = f"levels: {len(ch)} bands {[round(b - a) for a, b in ch]} for {n} (bar {unit_g and round(unit_g)})"
            return GR.Grupo(reason=why, more=(k, len(ch), n) if len(ch) > n else None)
        lev_of.append((ds, lv, xs))
    if all(v is None for v in lev_of):
        return GR.Grupo(reason="no-beam")
    for k in range(len(pairs)):  # two palos closer than a bar can be read: the levels of the neighbour pair
        if lev_of[k] is None:
            src = next((lev_of[j] for j in sorted(range(len(pairs)), key=lambda j: abs(j - k)) if lev_of[j] is not None))
            n = min(ms[k].right, ms[k + 1].left)
            lv = src[1][:n] if inward >= 0 else src[1][-n:]
            lev_of[k] = (0.0, lv, pairs[k])

    def band_poly(ds, xs, b, xa, xb):
        xm = float(np.mean(xs)) if len(xs) else 0.5 * (xa + xb)
        f = lambda x: float(st.y(x) + ds * (x - 0.5 - xm))  # noqa: E731
        return [[xa, f(xa) + b[0]], [xb, f(xb) + b[0]], [xb, f(xb) + b[1]], [xa, f(xa) + b[1]]]

    for k, (ds, lv, xs) in enumerate(lev_of):
        order = lv if inward >= 0 else lv[::-1]
        for i, b in enumerate(order):
            bars.append(GR.Bar(i + 1, False, band_poly(ds, xs, b, float(ms[k].box[0]), float(ms[k + 1].box[2])), (k, k + 1)))
    # the bars' ends: the ink past the first and the last palo
    for end in (0, 1):
        m = ms[0] if end == 0 else ms[-1]
        ds, lv, xs = lev_of[0] if end == 0 else lev_of[-1]
        b = lv[0] if inward >= 0 else lv[-1]
        edge = int(m.box[0]) - 1 if end == 0 else int(m.box[2])
        step = -1 if end == 0 else 1
        i0, i1 = int(b[0] - D[0]) + 1, int(b[1] - D[0]) - 1
        n_out = 0
        for j in range(int(1.2 * SP)):
            col = st.at(np.array([edge + step * j]))[:, 0]
            if i1 > i0 and col[i0:i1].mean() >= 0.7:
                n_out += 1
            else:
                break
        if n_out > 0.75 * SP:
            return GR.Grupo(reason=f"goes-on: the bar goes {n_out} px past the {'first' if end == 0 else 'last'} palo")
        if n_out:
            kk = (0, 1) if end == 0 else (len(ms) - 2, len(ms) - 1)
            for bar in bars:
                if bar.k == kk:
                    GR._stretch(bar, st.s + ds, end, n_out)
    # the stubs
    for k, m in enumerate(ms):
        for side in ("right", "left"):
            j = k if side == "right" else k - 1
            if not (0 <= j < len(pairs)):
                continue
            n = min(ms[j].right, ms[j + 1].left)
            want = (m.right if side == "right" else m.left)
            if want <= n:
                continue
            ds, lv, xs = lev_of[j]
            got = GR._stubs(st, ds, xs, m, side, lv, want, unit_g, min_t, pairs[j], trim)
            if got is None:
                return GR.Grupo(reason=f"stub: {want - n} not seen at member {k + 1} ({side})")
            for i, (b, xa, xb) in enumerate(got):
                bars.append(GR.Bar(n + i + 1, True, band_poly(ds, xs, b, xa, xb), (k, k)))
    g = GR.Grupo(ok=True, bars=GR._merge(bars), slope=st.s, thick=unit_g or 0.0)
    fit_edges(bi, g.bars, ms)
    if mixed:
        g.review = "fewer levels than the truth between two palos that point opposite ways"
    g.red = GR._bbox([p for b in g.bars for p in b.poly])
    # the palos end at the outer edge of the pack
    for i, m in enumerate(ms):
        y0s = [GR._y_at(b, m.x) for b in g.bars if min(b.k) <= i <= max(b.k)]
        top, bot = min(y[0] for y in y0s), max(y[1] for y in y0s)
        x0_, y0_, x1_, y1_ = m.box
        out_edge = top if m.up else bot
        d = (m.tip - out_edge) if m.up else (out_edge - m.tip)  # > 0: the palo ends inside the pack
        if min(max(t - m.tip, m.tip - b, 0) for t, b in y0s) > 5 and d > 5:
            return GR.Grupo(reason=f"palo-off: the palo of member {i + 1} ends {d:.0f} px before the pack's edge, on no bar", bars=g.bars, red=g.red)
        e = int(round(out_edge))
        if inward == 0 and d > 0:
            e = int(m.tip)
        if d > 0:  # a longer palo: only over rows with ink (never over white)
            ink = bi.im.L[:, max(0, x0_):x1_].any(1)
            e0, e = e, int(m.tip)
            while e != e0 and 0 < e < bi.H and ink[e - 1 if m.up else e]:
                e += -1 if m.up else 1
        box = GR._joined(bi.im.L, (x0_, e, x1_, y1_) if m.up else (x0_, y0_, x1_, e), m.up)
        if box is None and d > 0:  # the print's palo ends on an inner bar of the pack
            box = GR._joined(bi.im.L, m.box, m.up)
        if box is None:
            return GR.Grupo(reason=f"palo-off: the ink of the palo of member {i + 1} is broken", bars=g.bars, red=g.red)
        g.palos.append(box)
    gaps = [b - a for k, (ds, lv, xs) in enumerate(lev_of) for (_, a), (b, _) in zip(lv, lv[1:])]
    g.gap = min(gaps) if gaps else None
    g.foreign = GR._foreign(bi, g)
    w = GR.white(g)
    for b in g.bars if not w else []:
        q = GR._ink_share(bi.im.L, b.poly)
        if q < GR.INK_BAR:
            w = f"a bar with {100 * q:.0f} % ink"
    if w:
        g.ok, g.reason = False, "white: " + w
    return g




GRF = types.SimpleNamespace(image=image, BeamImageOf=beam_image, BeamImage=GR.BeamImage, Member=GR.Member, find_grupo=find_grupo)  # what ``predict.finish`` uses of ``grupos.py``, with the compiled ``find_grupo``
