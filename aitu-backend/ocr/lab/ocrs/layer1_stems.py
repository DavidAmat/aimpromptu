"""Layer 1 (3.1.4.5): stems, beams and ganchos from the ink of the crop, anchored on the detected heads (24 px per staff space).

The dense net's stem tips are found at only part of the stems of a grupo (the middle ones often have none), so the stems are looked for
on the pixels, next to each head: the stem of a head stands 8-15 px right of its centre (stem up) or 9-18 px left of it (stem down),
a thin vertical run of ink at least 1.5 spaces long. Heads on the same run are one stem; the end of the run that no head is near is its tip.
At the tip the líneas gruesas (or the ganchos) are counted on each side of the stem as the thick dark runs in a vertical strip 9-13 px beside it;
two stems of one direction are joined when the ink covers the straight line between their tips (moved 6 px inwards) from one to the other.
"""
from __future__ import annotations

import numpy as np

from dataclasses import dataclass

from .layer1_asm import H, S

SP = 24.0
WIN = {False: {"L": (-18, -9), "R": (7, 15)}, True: {"L": (-12, -5), "R": (5, 11)}}  # small heads
MIN_RUN = {False: 36, True: 26}
BAR_TOL = 3
GATE_FIRST = True
import os
FLAGS = os.environ.get('AITU_L1_FLAGS', 'net')  # ganchos of a lone stem: the net's tip count, the pixels', or the net's else the pixels'
GAP = 5  # rows of no ink that end a run
BEAM_COLS = (9, 11, 13)
BEAM_COLS_SMALL = (6, 8, 10)
BEAM_MIN = 6  # px of a beam run
BEAM_MIN_SMALL = 4
SPAN = 96  # px from the tip inwards in which líneas gruesas are counted
JOIN_FRAC = 0.8
JOIN_SHIFTS = (3, 7)
JOIN_OFFS = (-3, 0, 3)  # the tips are a few px off on a sloped beam  # the ink must cover the line at all of these depths (a staff line is thin)


def _end(nz: np.ndarray, r0: int, step: int) -> int:
    """Rows from r0 in direction step until GAP rows without ink: the length of the run."""
    seg = nz[r0:] if step > 0 else nz[:r0][::-1]
    if len(seg) < GAP:
        return len(seg)
    g = np.convolve(seg.astype(np.int8), np.ones(GAP, np.int8), "valid") == GAP
    return int(np.argmax(g)) if g.any() else len(seg)


def _runs(col: np.ndarray, min_len: int, max_gap: int = 1):
    """[(start, end)] of the runs of True of ``col`` (gaps of at most ``max_gap`` rows are closed) at least ``min_len`` long."""
    out, n, i = [], len(col), 0
    while i < n:
        if col[i]:
            j = i
            last = i
            while j < n and (col[j] or j - last <= max_gap):
                if col[j]:
                    last = j
                j += 1
            if last - i + 1 >= min_len:
                out.append((i, last))
            i = last + 1
        else:
            i += 1
    return out


def beam_cluster(ink: np.ndarray, x: float, y_from: float, up: bool, side: int, small: bool = False, y_end: float | None = None, gate: np.ndarray | None = None, need: int | None = None):
    """The líneas gruesas (or ganchos) on one side of a stem: the thick runs of ink 9-13 px beside it, between ``y_from`` (just outside the head nearest
    the tip) and 100 px beyond, taken from the outer end inwards while they are less than 14 px apart. -> (count, outer end y) (0, None)."""
    cols = BEAM_COLS_SMALL if small else BEAM_COLS
    xs = [int(round(x)) + side * c for c in cols]
    H, W = ink.shape
    xs = [c for c in xs if 0 <= c < W]
    if not xs:
        return 0, None
    y0 = int(round(y_from))
    reach = int(90 + (abs(y_end - y0) if y_end is not None else 20))
    ys = np.arange(y0, y0 - reach, -1) if up else np.arange(y0, y0 + reach)
    ys = ys[(ys >= 0) & (ys < H)]
    if len(ys) < 8:
        return 0, None
    sub = ink[np.ix_(ys, xs)]
    if gate is not None:
        sub = sub & gate[np.ix_(ys, xs)]
    prof = sub.sum(1) >= (need if need is not None else max(2, len(xs) - 1))
    runs = _runs(prof, BEAM_MIN_SMALL if small else BEAM_MIN, 0)
    if not runs:
        return 0, None
    # runs are in order along ys (outwards); the cluster is anchored at the end of the stem's own ink run (y_end) and goes outwards
    e = (abs(y_end - y0) if y_end is not None else len(ys) - 1)
    near = [k for k, (a, b) in enumerate(runs) if a - 14 <= e <= b + 14]
    if gate is not None and GATE_FIRST:  # the stem's ink run broke early (a thin stem): the first beam of the mask beyond the head
        near = [0]
    if not near:
        return 0, None
    k = near[0]
    cluster = [runs[k]]
    for a, b in reversed(runs[:k]):
        if cluster[0][0] - b - 1 <= 14:
            cluster.insert(0, (a, b))
        else:
            break
    for a, b in runs[k + 1:]:
        if a - cluster[-1][1] - 1 <= 14:
            cluster.append((a, b))
        else:
            break
    return min(len(cluster), 4), float(ys[cluster[-1][1]])


@dataclass
class Tip:
    x: float
    y: float
    left: int
    right: int
    flag: int
    score: float


def find_stems(ink: np.ndarray, heads: list[H], bars_x: list[float], tips: list | None = None, gate: np.ndarray | None = None, pairs: bool = False) -> tuple[list[S], list[tuple[int, int]]]:
    """Stems with their heads and counts, and the joins between stems (indices into the returned list)."""
    Hh, Ww = ink.shape
    c3 = ink[:, :-2] | ink[:, 1:-1] | ink[:, 2:]  # column x -> c3[:, x-1]
    nz_cache: dict[int, np.ndarray] = {}
    cands = []  # (x, top, bottom, head index)
    for hi, h in enumerate(heads):
        if h.kind == 2:
            continue
        x, y = int(round(h.x)), int(round(h.y))
        lo_y, hi_y = max(y - 6, 0), min(y + 7, Hh)
        for side, (a, b) in WIN[h.small].items():
            allc = []
            for dx in range(a, b + 1):
                xc = x + dx
                if not (1 <= xc < Ww - 1):
                    continue
                if any(abs(xc - bx) <= BAR_TOL for bx in bars_x):
                    continue
                col = c3[:, xc - 1]
                if not col[lo_y:hi_y].any():
                    continue
                r0 = lo_y + int(np.argmax(col[lo_y:hi_y]))
                nz = nz_cache.get(xc)
                if nz is None:
                    nz = nz_cache[xc] = ~c3[:, xc - 1]
                up = _end(nz, r0, -1)
                dn = _end(nz, r0, 1)
                L = max(up, dn)
                allc.append((L, xc, r0 - up, r0 + dn))
            if allc:
                bl = max(a[0] for a in allc)
                top_c = [a for a in allc if a[0] >= bl - 2]
                xm = int(round(np.mean([a[1] for a in top_c])))
                best = min(top_c, key=lambda a: abs(a[1] - xm))
                if best[0] >= MIN_RUN[h.small]:
                    cands.append((best[1], best[2], best[3], hi))
    cands.sort()
    clusters: list[list[tuple]] = []
    for c in cands:
        for cl in clusters:
            f = cl[0]
            if abs(c[0] - f[0]) <= 4 and min(c[2], f[2]) - max(c[1], f[1]) >= 20:
                cl.append(c)
                break
        else:
            clusters.append([c])
    stems: list[S] = []
    for cl in clusters:
        x = float(np.mean([c[0] for c in cl]))
        top = float(min(c[1] for c in cl))
        bot = float(max(c[2] for c in cl))
        his = sorted({c[3] for c in cl})
        ys = [heads[hi].y for hi in his]
        ext_top, ext_bot = min(ys) - top, bot - max(ys)
        small = all(heads[hi].small for hi in his)
        if ext_top > ext_bot + 6:
            up = True
        elif ext_bot > ext_top + 6:
            up = False
        else:  # heads at both ends (a stem across two pentagramas): the end with the thicker ink has the líneas gruesas
            nt = sum(beam_cluster(ink, x, min(ys) - 8, True, sd, small, top)[0] for sd in (1, -1))
            nb = sum(beam_cluster(ink, x, max(ys) + 8, False, sd, small, bot)[0] for sd in (1, -1))
            up = nt >= nb
        # a head on the wrong side of the stem (a second shifted to the other side) needs a head a place away on the proper side
        prim = [hi for hi in his if (x - heads[hi].x > 0) == up]
        keep = [hi for hi in his if hi in prim or any(heads[hi].staff == heads[q].staff and abs(heads[hi].place - heads[q].place) == 1 and 16 <= abs(heads[hi].x - heads[q].x) <= 36 for q in prim)]
        if not keep:
            continue
        if len(keep) < len(his):
            his, ys = keep, [heads[hi].y for hi in keep]
        y_from = min(ys) - 9 if up else max(ys) + 9
        (nl, el), (nr, er) = (beam_cluster(ink, x, y_from, up, sd, small, top if up else bot, gate) for sd in (-1, 1))
        tip = top if up else bot
        ends = [e for e in (el, er) if e is not None]
        if ends:  # the outer end of the líneas gruesas is the tip (the stem's ink run may stop at a gap between two of them)
            tip = min(ends + [tip]) if up else max(ends + [tip])
        base = max(ys) if up else min(ys)
        st = S(x=x, tip=tip, base=base, up=up, heads=his, left=nl, right=nr)
        if gate is not None:  # the ganchos are not in the beam mask: counted on the ink alone
            st.pix_flags = beam_cluster(ink, x, y_from, up, 1, small, top if up else bot, None, 1)[0]
            st.edge_l = beam_cluster(ink, x, y_from, up, -1, small, top if up else bot)[0]
            st.edge_r = beam_cluster(ink, x, y_from, up, 1, small, top if up else bot)[0]
        st.run_top, st.run_bot = top, bot
        stems.append(st)
    # a head has at most one stem of each direction: of two stems of one direction the one that ends at the head's own end wins
    by_head: dict[tuple[int, bool], list[int]] = {}
    for k, st_ in enumerate(stems):
        for hi in st_.heads:
            by_head.setdefault((hi, st_.up), []).append(k)
    for (hi, up_), ks in by_head.items():
        if len(ks) < 2:
            continue
        def gap(k):
            q = stems[k]
            ys_ = [heads[h_].y for h_ in q.heads]
            return abs(q.run_bot - max(ys_)) if up_ else abs(min(ys_) - q.run_top)
        best = min(ks, key=gap)
        for k in ks:
            if k != best:
                stems[k].heads = [h_ for h_ in stems[k].heads if h_ != hi]
    stems = [st_ for st_ in stems if st_.heads]
    stems.sort(key=lambda s: s.x)
    if tips:  # the net's counts at a tip next to the stem's end replace the pixel counts
        for s in stems:
            near = [t for t in tips if abs(t.x - s.x) <= 7 and abs(t.y - s.tip) <= 16]
            if near:
                t = max(near, key=lambda t: t.score)
                s.left, s.right, s.net_flag = t.left, t.right, t.flag
    joins = []
    for i, a in enumerate(stems):
        for j in range(i + 1, len(stems)):
            b = stems[j]
            if b.x - a.x > 10 * SP:
                break
            if b.x - a.x < 14 or b.up != a.up:
                continue
            if joined(ink, a, b):
                joins.append((i, j))
                break
    jset = {k for pair in joins for k in pair}
    if pairs:
        jc = {(i, j): pair_count(ink, stems[i], stems[j]) for i, j in joins}
        for k, st_ in enumerate(stems):
            pl = [v for (i, j), v in jc.items() if j == k]
            nx = [v for (i, j), v in jc.items() if i == k]
            tl, tr = st_.left, st_.right  # the net's counts at the tip, else the pixel counts
            l, r = (pl[0] if pl else tl), (nx[0] if nx else tr)
            if st_.net_flag >= 0 and max(tl, tr) > max(l, r) and (pl or nx):  # a short línea gruesa the plateaus do not see
                l, r = (max(l, tl) if pl else l), (max(r, tr) if nx else r)
            st_.left, st_.right = l, r
    for k, s in enumerate(stems):
        if FLAGS == "net":
            f = max(s.net_flag, 0)
        elif FLAGS == "pix":
            f = s.pix_flags if s.pix_flags >= 0 else s.right
        else:
            f = s.net_flag if s.net_flag >= 0 else (s.pix_flags if s.pix_flags >= 0 else s.right)
        s.flags = f if (k not in jset and s.left == 0) else 0
    return stems, joins


def pair_count(ink: np.ndarray, a: S, b: S) -> int:
    """How many líneas gruesas run all the way from stem a to stem b: the plateaus of the ink along lines parallel to the line between the tips,
    from 6 px outside it to 70 px inside (each row of the profile is the mean ink of the whole span between the stems)."""
    x0, x1 = int(a.x) + 5, int(b.x) - 5
    if x1 - x0 < 3:
        return 1
    xs = np.arange(x0, x1 + 1)
    t = (xs - a.x) / (b.x - a.x)
    y = a.tip + (b.tip - a.tip) * t
    sgn = 1 if a.up else -1
    H = ink.shape[0]
    f = []
    for d in range(-6, 72):
        yy = np.round(y + sgn * d).astype(int)
        if (yy < 0).any() or (yy >= H).any():
            f.append(0.0)
        else:
            f.append(float(ink[yy, xs].mean()))
    f = np.array(f)
    runs = _runs(f >= 0.9, 7, 1)
    if not runs:
        return 1
    cl = [runs[0]]
    for r in runs[1:]:
        if r[0] - cl[-1][1] - 1 <= 9:
            cl.append(r)
        else:
            break
    return max(1, min(len(cl), 4))


def joined(ink: np.ndarray, a: S, b: S) -> bool:
    """Does one línea gruesa run from stem a to stem b? The ink along the line between the tips, moved a few px inwards."""
    x0, x1 = int(a.x) + 4, int(b.x) - 4
    if x1 - x0 < 3:
        return False
    xs = np.arange(x0, x1 + 1)
    t = (xs - a.x) / (b.x - a.x)
    y = a.tip + (b.tip - a.tip) * t
    sgn = 1 if a.up else -1  # inwards: down for a stem up
    worst = 1.0
    for sh in JOIN_SHIFTS:
        best = 0.0
        for off in JOIN_OFFS:
            yy = np.round(y + sgn * (sh + off)).astype(int)
            if (yy < 0).any() or (yy >= ink.shape[0]).any():
                continue
            best = max(best, float(ink[yy, xs].mean()))
        worst = min(worst, best)
    return worst >= JOIN_FRAC
