# Copied from aitu-backend/ocr/lab/granular/grupos.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The líneas gruesas (beams) of one grupo, measured on the raw ink as SHAPES (Phase 3B.1, gate G2, 2026-12-09): one parallelogram per bar and
per stub; the red box is only their bounding box. The boxes given here ARE the boxes of the dataset: nobody moves them afterwards.

    from aitu_backend.ocr.granular import grupos
    g = grupos.find_grupo(crop, [grupos.Member(box, up, y_edge, left, right), ...])    # members from left to right; crop: what palos.image takes
    g.ok, g.reason          # "" or why this is not a grupo whose notes are joined by their own líneas gruesas (REASONS)
    g.red                   # (x0, y0, x1, y1) crop pixels, x1 and y1 exclusive
    g.bars                  # [Bar(level, stub, poly)]: poly = 4 points (left top, right top, right bottom, left bottom)
    g.palos                 # the members' palo boxes, each ending at the outer edge of the pack
    g.foreign               # beams of other grupos that unavoidably lie inside the red rectangle

Method (no truth is used for WHERE, only for HOW MANY):

1. A beam is straight: its first level goes from the first palo to the last one. All pairs (y at the first palo, y at the last) are tried on the thick
   ink (an opening taller than a staff line); a line counts when every pair of neighbour palos has ink under it on 88 % of the columns or more and it
   meets every palo on the palo's own unbroken ink. The outermost one (the palos' tips) is the base. No such line: not a grupo.
2. The ink is straightened along the base line (each column moved up or down), so that the bars of the pack become horizontal bands; the rows
   with ink on 60 % of the columns between two neighbour palos are its levels there. The base is turned until those bands are sharpest.
3. The pack = the base's band and the bands that follow it inwards with at most ``GAP`` px of white between them. What lies beyond white is
   another grupo (the other hand's), whatever its distance to the palos.
4. The levels between two palos must be as many as the truth's counts say (min of both sides); the levels that hang from one palo only (stubs) are looked
   for in the columns beside it. A disagreement is a rejection, never silent.
5. The user's hard rule (no red box with white in the middle) is checked on the shapes at the end.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from aitu_backend.ocr.granular import palos as P

SP = 24.0
GAP = 14  # px: the widest white between two levels of one grupo (0.6 spaces)
FILL_LINE = 0.88  # of the columns between two palos have ink under the base line
FILL_BAND = 0.6  # a row of the straightened ink belongs to a bar when this share of the columns is ink
HOLE = 4  # px: the widest white hole in a bar
INK_BAR = 0.862  # the least share of ink in a shape, its border included (audit.py G6: 0.85)
MAX_SLOPE = 1.3
REASONS = ("members", "order", "no-beam", "levels", "stub", "goes-on", "white", "palo-off")


@dataclass
class Member:
    box: tuple  # the palo (x0, y0, x1, y1), strict (palos.py)
    up: bool
    y_edge: float  # the edge of the head on the tip's side: the beam lies between it and the tip
    left: int  # beams on the left side (truth)
    right: int

    @property
    def x(self) -> float:
        return 0.5 * (self.box[0] + self.box[2])

    @property
    def tip(self) -> float:
        return float(self.box[1] if self.up else self.box[3])


@dataclass
class Bar:
    level: int
    stub: bool
    poly: list
    k: tuple  # (first member, last member) it joins; a stub: (member, member)


@dataclass
class Grupo:
    ok: bool = False
    reason: str = ""
    red: tuple | None = None
    bars: list = field(default_factory=list)
    palos: list = field(default_factory=list)
    foreign: int = 0
    slope: float = 0.0
    gap: float | None = None  # the narrowest white between two levels (px)
    thick: float = 0.0
    review: str = ""  # what a person should look at (the ink is sure, the truth's counts say something else)
    more: tuple | None = None  # a refusal "levels: N bands for n" with N > n: (k, N, n) = the ink shows N bars between members k and k + 1, the counts say n


class BeamImage:
    """The ink of a crop for the beams: ``S`` strict (the other systems' ink taken out), ``T`` thick (no staff line, no slur)."""

    def __init__(self, crop):
        im = P.image(crop)
        self.im = im
        self.H, self.W = im.H, im.W
        S = im.S.copy()
        self.foreign = None
        if isinstance(crop, str):
            try:
                from aitu_backend.ocr.granular import systems

                S &= ~systems.band(crop).foreign_ink
            except Exception:  # noqa: BLE001  (a crop with no OCR has no band)
                pass
        self.S = S
        self.lw = im.lw
        self._T = {}
        self._memo = {}  # results that depend on this ink and on what the key holds only (the count hypotheses of one grupo share them)
        self._grid = {}
        self._Sp = None

    @property
    def Sp(self) -> np.ndarray:
        """``S`` with one row of white all round: an index clipped to [-1, H] and [-1, W] (+ 1) reads white outside the image."""
        if self._Sp is None:
            self._Sp = np.zeros((self.H + 2, self.W + 2), bool)
            self._Sp[1:-1, 1:-1] = self.S
        return self._Sp

    def bar(self) -> float | None:
        """The usual thickness (px) of one bar in this crop: the commonest vertical run of the long thick ink; None when there is too little."""
        if not hasattr(self, "_bar"):
            T = self.T(max(self.lw + 4, 7)).astype(np.uint8)
            long = np.zeros_like(T)
            for sl in (0.0, 0.15, 0.3, -0.15, -0.3):
                n = 25
                off = [int(round(sl * c)) for c in range(n)]
                k = np.zeros((max(off) - min(off) + 1, n), np.uint8)
                for c, o in enumerate(off):
                    k[o - min(off), c] = 1
                long |= cv2.morphologyEx(T, cv2.MORPH_OPEN, k)
            long = (long > 0) & (T > 0)
            long = long[:, long.any(0)]  # (only the columns with ink: the lengths of the vertical runs are all that is read)
            d = np.diff(np.pad(long.astype(np.int8), ((1, 1), (0, 0))), axis=0).T
            t = np.nonzero(d == -1)[1] - np.nonzero(d == 1)[1]
            t = t[(t >= 7) & (t <= 20)]
            self._bar = None
            if t.size >= 60:
                h = np.bincount(t, minlength=24).astype(float)
                h = h[:-1] + h[1:]
                self._bar = float(h.argmax()) + 0.5
        return self._bar

    def T(self, h: int) -> np.ndarray:
        if h not in self._T:
            self._T[h] = cv2.morphologyEx(self.S.astype(np.uint8), cv2.MORPH_OPEN, np.ones((h, 1), np.uint8)) > 0
        return self._T[h]


_CACHE: dict = {}


def image(crop) -> BeamImage:
    if isinstance(crop, BeamImage):
        return crop
    if isinstance(crop, str):
        if crop not in _CACHE:
            if len(_CACHE) > 8:
                _CACHE.clear()
            _CACHE[crop] = BeamImage(crop)
        return _CACHE[crop]
    return BeamImage(crop)


# ------------------------------------------------------------------------------------------------ the base line


def _columns_between(ms, k) -> np.ndarray:
    """The columns strictly between the palos k and k + 1."""
    a, b = int(np.ceil(ms[k].box[2])) + 1, int(np.floor(ms[k + 1].box[0])) - 1
    return np.arange(a, b + 1)


def _y_range(m: Member, tol: int) -> tuple[int, int]:
    """The rows where the centre of the base bar may cross the palo of a member: from the head's edge to the tip."""
    return (int(m.tip) - tol, int(m.y_edge)) if m.up else (int(m.y_edge), int(m.tip) + tol)


def _hits(bi: BeamImage, T: np.ndarray, key, xs: np.ndarray, x0, xn, ya: np.ndarray, yb: np.ndarray, fill: float) -> np.ndarray:
    """For every line (ya, yb) (whole rows, float32) the number of the columns ``xs`` on which the thick ink ``T`` lies under it: float64 (n,); 0 for a line that has
    too few to reach ``fill`` (the caller drops it, whatever the number). The count of a line depends on the ink, ``key`` (T, the columns, the first and the last palo)
    and the line only, so the count hypotheses of one grupo, that ask for the same lines again, read it from ``bi._grid[key]`` (a table of H x H counts: 255 = not counted yet,
    128 + k = at most k) and count only the new ones, a few columns at a time, giving up the lines that have missed too many."""
    n = len(xs)
    need = next((c for c in range(n + 1) if c / n >= fill), n + 1)  # the least count that reaches ``fill``
    g = bi._grid.get(key)
    if g is None:
        if len(bi._grid) >= 24:
            bi._grid.clear()
        g = bi._grid[key] = np.full((bi.H, bi.H), 255, np.uint8)
    ia, ib = ya.astype(np.intp), yb.astype(np.intp)
    c = g[ia, ib]
    todo = (c == 255) | ((c >= 128) & (c.astype(np.int16) - 128 >= need))  # not counted, or counted only as "at most k" with k enough
    new = np.flatnonzero(todo)
    if new.size:
        t = ((xs - x0) / (xn - x0)).astype(np.float32)
        a, b = ya[new], yb[new]
        order = np.concatenate([np.arange(i, n, 4) for i in range(4)])
        cuts = [0, min(8, n), min(16, n), n]
        hits = np.zeros(new.size, np.int32)
        alive = np.arange(new.size)
        for lo, hi in zip(cuts, cuts[1:]):
            if lo == hi:
                continue
            cols = order[lo:hi]
            aa, bb = a[alive], b[alive]
            ys = np.rint(aa[:, None] + (bb - aa)[:, None] * t[cols][None, :]).astype(np.int32).clip(0, bi.H - 1)
            hits[alive] += T[ys, xs[cols][None, :]].sum(1)
            if hi < n:
                miss = hi - hits[alive]
                gone = miss > n - need  # it can no longer reach ``fill``
                if gone.any():
                    dead = alive[gone]
                    c[new[dead]] = 128 + (n - miss[gone])
                    g[ia[new[dead]], ib[new[dead]]] = c[new[dead]]
                    alive = alive[~gone]
        c[new[alive]] = hits[alive]
        g[ia[new[alive]], ib[new[alive]]] = hits[alive]
    out = c.astype(np.float64)
    out[(c >= 128) & (c < 255)] = 0.0
    return out


def _lines(bi: BeamImage, ms, h: int, tol: int = 4, fill: float = FILL_LINE):
    """Every (y at the first palo, y at the last one) that is a straight bar through all the palos: (ya (n,), yb (n,), worst fill (n,))."""
    T = bi.T(h)
    x0, xn = ms[0].x, ms[-1].x
    inner = [tol + int((max(m.left, m.right) - 1) * 1.0 * SP) for m in ms]  # a palo may end on an inner bar of its pack
    (a0, a1), (b0, b1) = _y_range(ms[0], inner[0]), _y_range(ms[-1], inner[-1])
    ya, yb = np.meshgrid(np.arange(max(a0, 0), min(a1, bi.H - 1) + 1), np.arange(max(b0, 0), min(b1, bi.H - 1) + 1), indexing="ij")
    ya, yb = ya.ravel().astype(np.float32), yb.ravel().astype(np.float32)
    ok = np.abs(yb - ya) <= MAX_SLOPE * (xn - x0)
    reached, ends = np.zeros(len(ya), np.int32), np.zeros(len(ya), np.int32)
    for i, (m, tl) in enumerate(zip(ms, inner)):
        y = ya + (yb - ya) * ((m.x - x0) / (xn - x0))
        lo, hi = _y_range(m, tl)
        ok &= (y >= lo) & (y <= hi)
        lo, hi = _y_range(m, tol)
        hit = (y >= lo) & (y <= hi)
        reached += hit
        if i in (0, len(ms) - 1):
            ends += hit
    ok &= (ends == 2) | (reached >= max(1, 0.4 * len(ms)))  # the palos at both ends (old prints: only those) or two of five go up to the base bar
    ya, yb = ya[ok], yb[ok]
    worst = np.ones(len(ya), np.float32)
    for k in range(len(ms) - 1):
        xs = _columns_between(ms, k)
        if len(xs) < 3:
            continue
        key = (h, int(xs[0]), len(xs), x0, xn)
        if len(xs) > 40:
            xs = xs[np.linspace(0, len(xs) - 1, 40).round().astype(int)]
        keep = worst >= fill
        ya, yb, worst = ya[keep], yb[keep], worst[keep]
        if not len(ya):
            break
        worst = np.minimum(worst, _hits(bi, T, key, xs, x0, xn, ya, yb, fill) / float(len(xs)))
    keep = worst >= fill
    ya, yb, worst = ya[keep], yb[keep], worst[keep]
    # a line whose ink goes on past both ends is a staff line
    if len(ya):
        side = []
        for xs in (np.arange(int(ms[0].box[0]) - 30, int(ms[0].box[0]) - 10), np.arange(int(ms[-1].box[2]) + 10, int(ms[-1].box[2]) + 30)):
            xs = xs[(xs >= 0) & (xs < bi.W)]
            if len(xs) < 8:
                side.append(np.zeros(len(ya)))
                continue
            t = ((xs - x0) / (xn - x0)).astype(np.float32)
            ys = np.rint(ya[:, None] + (yb - ya)[:, None] * t[None, :]).astype(np.int32).clip(0, bi.H - 1)
            side.append(bi.S[ys, np.broadcast_to(xs, ys.shape)].mean(1))
        real = ~((side[0] >= 0.9) & (side[1] >= 0.9))
        if real.any():  # (a horizontal bar that lies exactly on a staff line keeps its other rows)
            ya, yb, worst = ya[real], yb[real], worst[real]
    return ya, yb, worst


# ------------------------------------------------------------------------------------------------ the straightened ink


class Straight:
    """The ink read along the line through (x0, ya) and (xn, yb): ``at(xs)`` -> (len(D), len(xs)) bool, row i = the ink ``D[i]`` px below the line."""

    def __init__(self, bi: BeamImage, x0, ya, xn, yb, reach: int):
        self.bi, self.x0, self.ya = bi, x0, ya
        self.s = (yb - ya) / max(xn - x0, 1e-6)
        self.D = np.arange(-reach, reach + 1)

    def y(self, x):
        return self.ya + self.s * (np.asarray(x, float) - self.x0)

    def at(self, xs, ds: float = 0.0, r0: int = 0, r1: int | None = None):
        """``ds``: an extra slope around the middle of ``xs``. ``r0``, ``r1``: only the rows ``D[r0:r1]``."""
        xs = np.asarray(xs, int)
        yc = self.y(xs + 0.5) + ds * (xs - xs.mean())
        ys = np.rint(yc[None, :] + self.D[r0:r1, None] - 0.5).astype(int)
        bi = self.bi
        return bi.Sp[np.clip(ys, -1, bi.H) + 1, (np.clip(xs, -1, bi.W) + 1)[None, :]]  # (outside the image: white)

    def profs(self, xs, dss, r0: int = 0, r1: int | None = None) -> np.ndarray:
        """``[prof(xs, ds, r0, r1) for ds in dss]`` in one go: (len(dss), rows)"""
        xs = np.asarray(xs, int)
        bi = self.bi
        yc = self.y(xs + 0.5)[None, :] + np.asarray(dss, float)[:, None] * (xs - xs.mean())[None, :]
        ys = np.rint(yc[:, None, :] + self.D[None, r0:r1, None] - 0.5).astype(int)
        return bi.Sp[np.clip(ys, -1, bi.H) + 1, (np.clip(xs, -1, bi.W) + 1)[None, None, :]].sum(2) / float(len(xs))

    def prof(self, xs, ds: float = 0.0, r0: int = 0, r1: int | None = None) -> np.ndarray:
        """``at(xs, ds, r0, r1).mean(1)``"""
        return self.at(xs, ds, r0, r1).sum(1) / float(len(xs))


def _bands(prof: np.ndarray, D: np.ndarray, fill: float = FILL_BAND, peak: float = 0.76, min_t: float = 5) -> list[list[float]]:
    """[(d0, d1 exclusive)] of the bands of a profile (share of ink per straightened row)."""
    out = []
    on = prof >= fill
    d = np.diff(np.concatenate([[0], on.astype(np.int8), [0]]))
    for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
        if b - a >= min_t and prof[a:b].max() >= peak:
            out.append([float(D[a]), float(D[b - 1] + 1)])
    return out


def _longest(v: np.ndarray) -> int:
    """The longest run of True."""
    d = np.diff(np.concatenate([[0], v.astype(np.int8), [0]]))
    a, b = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    return int((b - a).max()) if len(a) else 0


def _sharp(prof: np.ndarray) -> float:
    return float((np.diff(prof) ** 2).sum())


def _chain(bands, seed: float, inward: int, gap: float = GAP):
    """The bands that follow each other with at most ``gap`` px of white, from the one nearest to ``seed`` on; ``inward``: +1 (only those below the
    seed's band), -1 (above) or 0 (both sides)."""
    if not bands:
        return []
    i = min(range(len(bands)), key=lambda j: max(bands[j][0] - seed, seed - bands[j][1], 0))
    if max(bands[i][0] - seed, seed - bands[i][1], 0) > 6:
        return []
    out = [bands[i]]
    if inward >= 0:
        j = i + 1
        while j < len(bands) and bands[j][0] - out[-1][1] <= gap:
            out.append(bands[j])
            j += 1
    if inward <= 0:
        j = i - 1
        while j >= 0 and out[0][0] - bands[j][1] <= gap:
            out.insert(0, bands[j])
            j -= 1
    return out


def _levels(bands, n: int, unit: float | None, top: float | None = None):
    """``n`` levels [(d0, d1)] from the bands of a pack (two levels may touch: one thick band), or None when they are not ``n``.
    ``unit``: the thickness of one bar (px), when it is known; ``top``: that of the crop's bars, when it is more."""
    if not bands or len(bands) > n:
        return None
    th = [b[1] - b[0] for b in bands]
    if len(bands) == n:
        lo, hi = 0.16 * SP, 0.85 * SP
        if unit:
            lo, hi = 0.6 * unit, (1.85 if len(th) > 1 and max(th) <= 1.35 * min(th) else 1.6) * (top or unit)
        return [tuple(b) for b in bands] if min(th) >= lo and max(th) <= hi else None
    u = unit or sum(th) / n
    m = [1] * len(th)
    while sum(m) < n:
        i = max(range(len(m)), key=lambda i: th[i] / u / (m[i] + 0.5))
        m[i] += 1
    out = []
    for b, t, k in zip(bands, th, m):
        lo, hi = (0.6 if k == 1 else 0.8) * u, (1.6 if k == 1 else 1.75) * u
        if not (lo <= t / k <= hi):
            return None
        out += [(b[0] + t * j / k, b[0] + t * (j + 1) / k) for j in range(k)]
    return out


def _turn(bi: BeamImage, x0, xn, A: float, B: float, allx: np.ndarray) -> tuple[float, float]:
    """The base line (x0, A) - (xn, B) turned until the bands are sharpest (the turn only: a shift does not change the sharpness)."""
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
        xc = (np.clip(xs, -1, bi.W) + 1)[None, None, :]

        def rows(sel, d0, d1):  # the share of ink of the rows D[d0:d1] of the turns ``sel``
            ys = np.rint(yc[sel][:, None, :] + D[None, d0:d1, None] - 0.5).astype(int)
            return bi.Sp[np.clip(ys, -1, bi.H) + 1, xc].sum(2) / float(len(xs))

        sel = np.flatnonzero(rows(slice(None), reach - 2, reach + 3).min(1) >= 0.8)  # a bar at the base line
        pr = rows(sel, 0, len(D))
        best = None
        for i, p_ in zip(sel, pr):
            q = _sharp(p_)
            if best is None or q > best[0]:
                best = (q, float(ya[i]), float(yb[i]))
        r = (A, B) if best is None else (best[1], best[2])
        if len(bi._memo) >= 512:
            bi._memo.clear()
        bi._memo[key] = r
    return r


def _trimmer(bi: BeamImage, lines: np.ndarray, D: np.ndarray, unit):
    def trim(b):
        a, c = b
        ia, ic = int(a - D[0]), int(c - D[0])
        n = 0
        while n < bi.lw + 1 and ia + n < ic and lines[ia + n]:
            n += 1
        m = 0
        while m < bi.lw + 1 and ic - 1 - m > ia and lines[ic - 1 - m]:
            m += 1
        t = (c - a)
        want = 0.36 * SP if unit is None else 0.9 * unit
        if n and t - n >= want:
            a += n
            t -= n
        if m and t - m >= want:
            c -= m
        return [a, c]

    return trim


def _packs(bi: BeamImage, st: Straight, ms, pairs, small: bool, unit, inward: int, min_t, reach: int):
    """The levels of every pair of palos read on the straightened ink: (a bar has a hole, the rows that are staff lines, which pairs have a bar beyond the palos' tips, [(ds, chain, xs, bands) per pair])."""
    D = st.D
    for xs in pairs:
        if len(xs) and _longest(~st.at(xs, 0.0, reach - 3, reach + 4).any(0)) > HOLE:
            return True, None, None, None
    # rows of the straightened ink that go on past both ends of the grupo are staff lines: they do not thicken a bar
    ext = np.concatenate([np.arange(int(ms[0].box[0]) - 34, int(ms[0].box[0]) - 10), np.arange(int(ms[-1].box[2]) + 10, int(ms[-1].box[2]) + 34)])
    lines = st.prof(ext) >= 0.8 if abs(st.s) < 0.04 else np.zeros(len(D), bool)
    trim = _trimmer(bi, lines, D, unit)
    outward: list[bool] = []
    seed = 0.0
    packs = []
    for k, xs in enumerate(pairs):
        if len(xs) < 4:
            packs.append(None)
            continue
        ds_best = 0.0
        if len(xs) >= 30:
            dss = (-0.03, -0.015, 0.0, 0.015, 0.03)
            r0, r1 = reach - int(0.7 * SP), reach + int(0.7 * SP) + 1
            prs = st.profs(xs, dss, r0, r1)
            q = {ds: _sharp(pr) * (1.0 if ds else 1.15) if pr[int(0.7 * SP)] >= 0.75 else 0.0 for ds, pr in zip(dss, prs)}
            ds_best = max(q, key=lambda d: (q[d], -abs(d)))
        prof = st.prof(xs, ds_best)
        bands = [trim(b) for b in _bands(prof, D, min_t=min_t)]
        ch = _chain(bands, seed, inward)
        if inward and ch:  # a bar just outside the base: the palos stop short of their own outer bar
            o = _chain(bands, seed, 0)
            extra = [b for b in o if (b[1] <= ch[0][0] if inward == 1 else b[0] >= ch[-1][1])]
            outward.append(bool(extra) and max(b[1] - b[0] for b in extra) >= max(bi.lw + 4, 7))
        packs.append((ds_best, ch, xs, bands))
    return False, lines, outward, packs


# ------------------------------------------------------------------------------------------------ one grupo


def find_grupo(crop, members: list[Member], small: bool = False, unit: float | None = None, debug: dict | None = None) -> Grupo:
    """The pack of líneas gruesas that joins the members of one grupo (left to right). ``small``: notas de adorno. ``unit``: the thickness of one bar."""
    bi = image(crop)
    hs = (max(bi.lw + 2, 5), max(bi.lw + 1, 4)) if small else (max(bi.lw + 3, 7), max(bi.lw + 2, 6))
    first = None
    for h, fill in ((hs[0], FILL_LINE), (hs[1], FILL_LINE), (hs[1], 0.8)):  # thinner bars, bars with white specks
        g = _find(bi, members, small, unit, debug, h, fill)
        if first is None or (g.ok and not first.ok):
            first = g
        if g.ok or not (g.reason == "no-beam" or "beyond" in g.reason):
            break
    return first


def _find(bi: BeamImage, members, small: bool, unit, debug, h: int, fill: float) -> Grupo:
    ms = list(members)
    if len(ms) < 2:
        return Grupo(reason="members")
    if any(b.x - a.x < 4 for a, b in zip(ms, ms[1:])):
        return Grupo(reason="order")
    ya, yb, wf = _lines(bi, ms, h, fill=fill)
    if not len(ya):
        return Grupo(reason="no-beam")
    ups = {m.up for m in ms}
    inward = 0 if len(ups) == 2 else (1 if ms[0].up else -1)
    nmax = max(max(m.left, m.right) for m in ms)
    mid = 0.5 * (ya + yb)
    # the outermost bar: the lines nearest to the tips; its centre = the median of the lines within one bar of it
    if inward == 0:
        best = wf >= wf.max() - 1e-6
        ref = float(np.median(mid[best]))
        near = np.abs(mid - ref) <= 0.35 * SP
    else:
        ref = float(mid.min() if inward == 1 else mid.max())
        near = np.abs(mid - ref) <= 0.3 * SP
    A, B = float(np.median(ya[near])), float(np.median(yb[near]))
    x0, xn = ms[0].x, ms[-1].x
    reach = int((nmax + 1) * 1.0 * SP + 10)
    pairs = [_columns_between(ms, k) for k in range(len(ms) - 1)]
    allx = np.concatenate([p for p in pairs if len(p)]) if any(len(p) for p in pairs) else np.arange(int(x0), int(xn) + 1)
    if len(allx) > 160:
        allx = allx[np.linspace(0, len(allx) - 1, 160).round().astype(int)]
    A, B = _turn(bi, x0, xn, A, B, allx)
    st = Straight(bi, x0, A, xn, B, reach)
    D = st.D
    min_t = max(bi.lw + (1 if small else 2), 4 if small else 5)
    pairs_key = tuple((int(p[0]), len(p)) if len(p) else None for p in pairs)
    key = ("packs", A, B, x0, xn, reach, int(ms[0].box[0]), int(ms[-1].box[2]), pairs_key, small, unit, inward, min_t)
    mm = bi._memo.get(key)  # what the straightened ink says depends on the counts of the members only through ``reach`` (and ``inward``)
    if mm is None:
        mm = _packs(bi, st, ms, pairs, small, unit, inward, min_t, reach)
        if len(bi._memo) >= 512:
            bi._memo.clear()
        bi._memo[key] = mm
    hole, lines, outward, packs = mm
    if hole:  # a bar has no hole: the bar of a tremolo cut by a chord, two bars that face each other
        return Grupo(reason="no-beam: the bar has a hole")
    trim = _trimmer(bi, lines, D, unit)
    if debug is not None:
        debug.update(line=(x0, A, xn, B), packs=packs, st=st)
    if outward and all(outward):
        return Grupo(reason="levels: a bar beyond the palos' tips")
    # the thickness of one bar: the thinnest band of the base
    if unit is None:
        one = []
        for k, pk in enumerate(packs):
            n = min(ms[k].right, ms[k + 1].left)
            if pk and pk[1] and n:
                th = sorted((b[1] - b[0] for b in pk[1]), reverse=True)
                one += th[:n] if len(th) >= n else [sum(th) / n]
        unit_g = float(np.median(one)) if one else None
        if unit_g is not None and not ((0.16 if small else 0.22) * SP <= unit_g <= 0.8 * SP):
            unit_g = None
    else:
        unit_g = unit
    crop_bar, own = bi.bar(), unit_g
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
            return Grupo(reason="levels: the truth has none between two members")
        if len(ch) > n:  # a thick staff line or a slur beside the pack
            ch = [b for b in ch if b[1] - b[0] >= 0.62 * (unit_g or max(c - a for a, c in ch))]
        lv = _levels(ch, n, min(own, unit_g) if own and len(ch) == n else unit_g, unit_g)
        if lv is None and ms[k].up != ms[k + 1].up and 1 <= len(ch) < n:
            # the palos of this pair point opposite ways: the inner levels of each side stay on its own side of the base
            lv = _levels(ch, len(ch), unit_g)
            mixed = mixed or lv is not None
        if lv is None:
            why = f"levels: {len(ch)} bands {[round(b - a) for a, b in ch]} for {n} (bar {unit_g and round(unit_g)})"
            return Grupo(reason=why, more=(k, len(ch), n) if len(ch) > n else None)
        lev_of.append((ds, lv, xs))
    if all(v is None for v in lev_of):
        return Grupo(reason="no-beam")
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
            bars.append(Bar(i + 1, False, band_poly(ds, xs, b, float(ms[k].box[0]), float(ms[k + 1].box[2])), (k, k + 1)))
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
            return Grupo(reason=f"goes-on: the bar goes {n_out} px past the {'first' if end == 0 else 'last'} palo")
        if n_out:
            kk = (0, 1) if end == 0 else (len(ms) - 2, len(ms) - 1)
            for bar in bars:
                if bar.k == kk:
                    _stretch(bar, st.s + ds, end, n_out)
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
            got = _stubs(st, ds, xs, m, side, lv, want, unit_g, min_t, pairs[j], trim)
            if got is None:
                return Grupo(reason=f"stub: {want - n} not seen at member {k + 1} ({side})")
            for i, (b, xa, xb) in enumerate(got):
                bars.append(Bar(n + i + 1, True, band_poly(ds, xs, b, xa, xb), (k, k)))
    g = Grupo(ok=True, bars=_merge(bars), slope=st.s, thick=unit_g or 0.0)
    _fit_edges(bi, g.bars, ms)
    if mixed:
        g.review = "fewer levels than the truth between two palos that point opposite ways"
    g.red = _bbox([p for b in g.bars for p in b.poly])
    # the palos end at the outer edge of the pack
    for i, m in enumerate(ms):
        y0s = [_y_at(b, m.x) for b in g.bars if min(b.k) <= i <= max(b.k)]
        top, bot = min(y[0] for y in y0s), max(y[1] for y in y0s)
        x0_, y0_, x1_, y1_ = m.box
        out_edge = top if m.up else bot
        d = (m.tip - out_edge) if m.up else (out_edge - m.tip)  # > 0: the palo ends inside the pack
        if min(max(t - m.tip, m.tip - b, 0) for t, b in y0s) > 5 and d > 5:
            return Grupo(reason=f"palo-off: the palo of member {i + 1} ends {d:.0f} px before the pack's edge, on no bar", bars=g.bars, red=g.red)
        e = int(round(out_edge))
        if inward == 0 and d > 0:
            e = int(m.tip)
        if d > 0:  # a longer palo: only over rows with ink (never over white)
            ink = bi.im.L[:, max(0, x0_):x1_].any(1)
            e0, e = e, int(m.tip)
            while e != e0 and 0 < e < bi.H and ink[e - 1 if m.up else e]:
                e += -1 if m.up else 1
        box = _joined(bi.im.L, (x0_, e, x1_, y1_) if m.up else (x0_, y0_, x1_, e), m.up)
        if box is None and d > 0:  # the print's palo ends on an inner bar of the pack
            box = _joined(bi.im.L, m.box, m.up)
        if box is None:
            return Grupo(reason=f"palo-off: the ink of the palo of member {i + 1} is broken", bars=g.bars, red=g.red)
        g.palos.append(box)
    gaps = [b - a for k, (ds, lv, xs) in enumerate(lev_of) for (_, a), (b, _) in zip(lv, lv[1:])]
    g.gap = min(gaps) if gaps else None
    g.foreign = _foreign(bi, g)
    w = white(g)
    for b in g.bars if not w else []:
        q = _ink_share(bi.im.L, b.poly)
        if q < INK_BAR:
            w = f"a bar with {100 * q:.0f} % ink"
    if w:
        g.ok, g.reason = False, "white: " + w
    return g


def _joined(L: np.ndarray, box, up: bool) -> tuple | None:
    """The palo box without the rows at its tip that are not joined to its head end by ink (the corner of a slanted bar), up to 2 px wider when the
    palo leans out of it; None: the palo is broken."""
    x0, y0, x1, y1 = box
    for a, b in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 1), (1, 2), (2, 2)):
        sub = L[max(y0, 0):y1, max(x0 - a, 0):x1 + b].astype(np.uint8)
        if sub.size == 0:
            return box
        _, lab = cv2.connectedComponents(sub, connectivity=8)
        ids = set(np.unique(lab[-1] if up else lab[0])) - {0}
        rows = np.flatnonzero(np.isin(lab, list(ids)).any(1)) if ids else np.array([], int)
        if rows.size and (int(rows[0]) if up else sub.shape[0] - 1 - int(rows[-1])) <= 6:
            return (x0 - a, y0 + int(rows[0]), x1 + b, y1) if up else (x0 - a, y0, x1 + b, y0 + int(rows[-1]) + 1)
    return None


def _foreign(bi: BeamImage, g: Grupo) -> int:
    """How many long thick straight pieces of ink inside the red box are none of its bars (the beam of another grupo under a steep pack)."""
    x0, y0, x1, y1 = g.red
    sub = bi.S[max(0, y0):max(0, y1), max(0, x0):max(0, x1)].astype(np.uint8).copy()
    if sub.size == 0:
        return 0
    m = cv2.dilate(mask(g).astype(np.uint8), np.ones((7, 7), np.uint8))[:sub.shape[0], :sub.shape[1]]
    sub[m > 0] = 0
    o = cv2.morphologyEx(sub, cv2.MORPH_OPEN, np.ones((8, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(o, connectivity=8)
    k = 0
    for i in range(1, n):
        if st[i][4] < 200:
            continue
        pts = np.column_stack(np.nonzero(lab == i))[:, ::-1].astype(np.float32)
        (_, _), (rw, rh), _a = cv2.minAreaRect(pts)
        a, b = max(rw, rh), max(min(rw, rh), 1)
        k += int(a >= 36 and a / b >= 2.2 and b >= 0.75 * (g.thick or 10) and st[i][4] / (a * b) >= 0.8)
    return k


def _y_at(bar: Bar, x: float):
    (xa, ta), (xb, tb), (_, bb), (_, ba) = bar.poly
    t = (x - xa) / max(xb - xa, 1e-6)
    t = min(max(t, 0.0), 1.0)
    return ta + t * (tb - ta), ba + t * (bb - ba)


def _stretch(bar: Bar, s: float, end: int, n: int) -> None:
    p = bar.poly
    if end == 0:
        p[0] = [p[0][0] - n, p[0][1] - s * n]
        p[3] = [p[3][0] - n, p[3][1] - s * n]
    else:
        p[1] = [p[1][0] + n, p[1][1] + s * n]
        p[2] = [p[2][0] + n, p[2][1] + s * n]


def _stubs(st: Straight, ds, xs, m: Member, side: str, lv, want: int, unit, min_t, pair_xs, trim):
    """The ``want - n`` bars that hang from one palo: [((d0, d1), x left, x right)] or None. The columns right beside the palo show ``want`` levels,
    the columns of the pair ``n``."""
    D, n = st.D, len(lv)
    plen = len(pair_xs)
    w = int(min(0.42 * SP, max(4, 0.45 * plen)))
    x_in = int(np.ceil(m.box[2])) + 1 if side == "right" else int(np.floor(m.box[0])) - 2
    cols = np.arange(x_in, x_in + w) if side == "right" else np.arange(x_in - w + 1, x_in + 1)
    xm = float(np.mean(xs))
    sub = np.zeros((len(D), len(cols)), bool)
    full = st.at(cols)
    # the local slope of the pair moves the rows a little
    for c, x in enumerate(cols):
        sh = int(round(ds * (x - xm)))
        sub[:, c] = np.roll(full[:, c], -sh)
    prof = sub.mean(1)
    bands = [trim(b) for b in _bands(prof, D, min_t=min_t, peak=0.8)]
    inward = 1 if m.up else -1  # the stubs lie between the base and the head
    outer = lv[0] if inward == 1 else lv[-1]
    seed = 0.5 * (outer[0] + outer[1])
    ch = _chain(bands, seed, inward)
    # the rows of the pair's own levels, then what is left of the chain
    rest = []
    for a, b in ch:
        pieces = [(a, b)]
        for l0, l1 in lv:
            nxt = []
            for p, q in pieces:
                if min(q, l1) - max(p, l0) <= 0:
                    nxt.append((p, q))
                    continue
                if l0 - p > 0:
                    nxt.append((p, l0))
                if q - l1 > 0:
                    nxt.append((l1, q))
            pieces = nxt
        t_min = 0.5 * unit if unit else 5
        rest += [p for p in pieces if p[1] - p[0] >= max(t_min, 4) and (0.5 * (p[0] + p[1]) - seed) * inward > 0]
    if not rest:
        return None
    rest.sort(key=lambda p: p[0], reverse=inward < 0)
    rest = rest[:want - n]  # the nearest ones; what follows is another thing (a head, a slur)
    levels = _levels([list(r) for r in rest], want - n, None) if len(rest) != want - n else [tuple(r) for r in rest]
    if levels is None or any(b - a > 0.85 * SP for a, b in levels):
        return None
    if inward < 0:
        levels = sorted(levels, reverse=True)
    out = []
    for a, b in levels:
        i0, i1 = int(a - D[0]) + 1, max(int(b - D[0]) - 1, int(a - D[0]) + 2)
        x, miss, last = x_in, 0, x_in
        step = 1 if side == "right" else -1
        lim = 1.9 * SP
        while abs(x - x_in) < min(lim, plen + 1):
            col = st.at(np.array([x]))[:, 0]
            col = np.roll(col, -int(round(ds * (x - xm))))
            if col[i0:i1].mean() >= 0.5:
                last, miss = x, 0
            else:
                miss += 1
                if miss > 1:
                    break
            x += step
        out.append(((a, b), float(m.box[0]), float(last + 1)) if side == "right" else ((a, b), float(last), float(m.box[2])))
    return out


def _merge(bars: list[Bar]) -> list[Bar]:
    """One shape per level over the neighbour pairs whose edges follow each other (2.5 px)."""
    out: list[Bar] = []
    for b in sorted((b for b in bars if not b.stub), key=lambda b: (b.level, b.k)):
        o = next((o for o in out if not o.stub and o.level == b.level and o.k[1] == b.k[0]), None)
        if o is not None:
            x = 0.5 * (o.poly[1][0] + b.poly[0][0])
            ot, ob = _y_at(o, x)
            bt, bb = _y_at(b, x)
            so = (o.poly[1][1] - o.poly[0][1]) / max(o.poly[1][0] - o.poly[0][0], 1)
            sb = (b.poly[1][1] - b.poly[0][1]) / max(b.poly[1][0] - b.poly[0][0], 1)
            if abs(ot - bt) <= 2.5 and abs(ob - bb) <= 2.5 and abs(so - sb) <= 0.05:
                o.poly = [o.poly[0], b.poly[1], b.poly[2], o.poly[3]]
                o.k = (o.k[0], b.k[1])
                continue
        out.append(Bar(b.level, False, [list(p) for p in b.poly], b.k))
    return out + [b for b in bars if b.stub]


def _edge_points(bi: BeamImage, xs: np.ndarray, xa, xb, y0, y1, out: int, reach: int):
    """The edge of a bar (from (xa, y0) to (xb, y1); ``out``: -1 the top one, 1 the bottom one) read on the columns ``xs``: (x + 0.5, row of the edge) of the columns that have one, as float arrays.
    From 3 px inside the bar outwards to the first white row; a column whose ink goes on for ``reach + 4`` rows is not an edge."""
    t = (xs + 0.5 - xa) / max(xb - xa, 1e-6)
    e = y0 + t * (y1 - y0)  # the edge, a boundary between two rows
    r = np.rint(e).astype(int) - (1 if out == 1 else 0)  # the last row inside
    r0 = r - 3 * out
    xc = np.clip(xs, -1, bi.W) + 1
    ink = lambda rows, cols: bi.Sp[np.clip(rows, -1, bi.H) + 1, cols]  # noqa: E731  (outside the image: white)
    ok0 = ink(r0, xc)
    r1 = r0 - out
    ok = ok0 | ink(r1, xc)
    r0 = np.where(ok0, r0, r1)[ok]
    xs, xc = xs[ok], xc[ok]
    j = out * np.arange(1, reach + 5)
    n = np.cumprod(ink(r0[:, None] + j[None, :], xc[:, None]), axis=1).sum(1)
    keep = n < reach + 4
    return xs[keep] + 0.5, (r0[keep] + out * n[keep] + (1 if out == 1 else 0)).astype(float)


def _fit_edges(bi: BeamImage, bars: list[Bar], ms, reach: int = 9) -> None:
    """The top and the bottom edge of every long bar as a straight line through its own ink (a column at a palo, at a slur or at a touching level,
    where the ink goes on, does not count)."""
    stems = [(m.box[0] - 2, m.box[2] + 2) for m in ms]
    new = []
    for bar in bars:
        (xa, ta), (xb, tb), (_, bb), (_, ba) = bar.poly
        xs = np.arange(int(np.ceil(xa)), int(np.floor(xb)))
        for a, b in stems:
            xs = xs[~((a <= xs) & (xs < b))]
        if len(xs) < 8 or (bar.stub and len(xs) < 12):
            new.append(None)
            continue
        res = []
        for y0, y1, out in ((ta, tb, -1), (ba, bb, 1)):
            xx, yy = _edge_points(bi, xs, xa, xb, y0, y1, out, reach)
            if len(xx) < max(6, 0.3 * len(xs)):
                res.append(None)
                continue
            keep = np.abs(yy - (y0 + (xx - xa) / max(xb - xa, 1e-6) * (y1 - y0))) <= reach
            f = None
            for _ in range(4):
                if keep.sum() < 6 or np.ptp(xx[keep]) < 6:
                    break
                f = np.polyfit(xx[keep], yy[keep], 1)
                keep = np.abs(yy - np.polyval(f, xx)) <= 1.6
            res.append(f if f is not None and keep.sum() >= max(6, 0.25 * len(xs)) else None)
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


def _bbox(pts) -> tuple:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return int(round(min(xs))), int(round(min(ys))), int(round(max(xs))), int(round(max(ys)))


def mask(g: Grupo, box=None) -> np.ndarray:
    """The shapes of a grupo drawn in its red box (bool)."""
    x0, y0, x1, y1 = box or g.red
    m = np.zeros((max(y1 - y0, 1), max(x1 - x0, 1)), np.uint8)
    for b in g.bars:
        cv2.fillPoly(m, [np.rint(np.array(b.poly) - np.array([x0, y0]) - 0.5).astype(np.int32)], 1)
    return m > 0


def _ink_share(L: np.ndarray, poly) -> float:
    """The share of ink in a shape (its border included)."""
    pts = np.array(poly)
    x0, y0 = np.floor(pts.min(0)).astype(int) - 1
    w, h = np.ceil(pts.max(0)).astype(int) - (x0, y0) + 2
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.round(pts - (x0, y0)).astype(np.int32)], 1)
    ys, xs = np.nonzero(m)
    ys, xs = ys + y0, xs + x0
    ok = (ys >= 0) & (ys < L.shape[0]) & (xs >= 0) & (xs < L.shape[1])
    return float(L[ys[ok], xs[ok]].mean()) if ok.any() else 0.0


def white(g: Grupo) -> str:
    """The user's hard rule, on the shapes: "" or what breaks it."""
    m = mask(g)
    rows = np.flatnonzero(m.any(1))
    if rows.size == 0:
        return "nothing in the red box"
    r = int(max(np.diff(np.r_[-1, rows, m.shape[0]]).max() - 1, 0))
    if r > GAP:
        return f"{r} rows of the red box with no beam"
    d = np.diff(np.pad(m.astype(np.int8), ((1, 1), (0, 0))), axis=0).T
    (cs, rs), (_, re) = np.nonzero(d == 1), np.nonzero(d == -1)  # the starts and the ends of the runs of every column, column by column
    same = cs[1:] == cs[:-1]
    gap, col = (rs[1:] - re[:-1])[same], cs[1:][same]  # the white between two runs of one column
    wide = gap > GAP + 2
    if wide.any():  # the first column with such a white
        return f"two bars {int(gap[col == col[wide][0]].max())} px apart in one column"
    n, _ = cv2.connectedComponents(cv2.dilate(m.astype(np.uint8), np.ones((GAP + 1, 3), np.uint8)))
    return "" if n == 2 else f"{n - 1} separate packs"
