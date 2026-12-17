# Copied from aitu-backend/ocr/lab/granular/fix/pentagramas/detect.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""A finder of pentagramas for a línea image (grey uint8, 24 px per staff space): every set of five parallel, evenly spaced, thin, long horizontal lines, at any
spacing 10-32 px, partial width allowed (an ossia spans a few compases), slanted or curved (piecewise per block). Subphase 3B.4.1 (gate G4: "five parallel lines are a pentagrama").

Method (no network):
  1. the ink is soft (darkness over 3 rows, so a 1 px grey line between two rows still counts), closed over 5 px along x; in every block of ``BLOCK`` columns (stride ``STRIDE``) the rows that
     are ink all along the block (a line hidden by a head still counts) and thin (no head, no beam) over at least ``THIN`` of it, at most ``TMAX`` rows thick = a line candidate (a hairpin or a
     slur is not horizontal enough to fill a row, a ledger line is short);
  2. in a block, five candidates evenly spaced (spacing 10-32, residual <= 10 % of the spacing, thickness <= 0.38 spacing + 1) = a set; four will do when the fifth lies under ink (a beam);
  3. the sets of neighbouring blocks that agree (same five heights within 0.3 spacing, same spacing) are one track (gaps up to ``GAP`` blocks); the track is extended along its
     lines while the ink holds on all five (under dense beams the ink holds even when the candidates were not clean), and tracks that now share their lines are merged;
  4. a track shorter than ``MIN_LEN`` spaces, or sharing 3 lines with a longer one (in any line order), is dropped. ``MIN_LEN`` = 12 spaces keeps beam groups and ledger runs out.
``cut``: the same with 2 to 4 lines whose continuation, at the same spacing, leaves the image at the top or at the bottom; reported apart.
"""

from __future__ import annotations

import cv2
import numpy as np

from ...det.grupos import fast as FX

FAST = True  # the candidates of ``_sets_in`` from the compiled loops of ``det/grupos/fast.py`` (the same sets, in the same order); False: the python loops
BLOCK, STRIDE = 40, 20
GAPF = 0.12  # a row of a line may miss this fraction of its block
THIN = 0.3  # and is thin (no head, no beam) over at least this fraction
TMAX = 11  # a line (with the 3-row smoothing) is at most this many rows thick
THICK = 0.38  # a line is at most this x the spacing (+1 px) thick
MASS = 0.55  # darkness over 3 rows that counts as ink
SP_MIN, SP_MAX = 10.0, 32.0
RES = 0.10  # residual of the five lines to an even spacing, in spacings
GAP = 6  # blocks a track may skip
MIN_LEN = 12.0  # spaces (an ossia spans a few compases; a beam group or a run of ledger lines is shorter)
MIN_BLOCKS = 4
EXT_FRAC = 0.7


def _ink(img: np.ndarray):
    """-> (soft, thin): ``soft`` = 1 where the darkness summed over 3 rows is >= ``MASS`` (white = the 95th percentile of the grey; a line of 1 px that falls between two rows has half
    its darkness in each), closed over 5 px along x; ``thin`` = the pixels of ``soft`` whose vertical run is shorter than ``TMAX + 1`` rows (not a head, a beam, a stem's foot)."""
    white = max(float(np.percentile(img, 95)), 128.0)
    dark = np.clip((white - img.astype(np.float32)) / white, 0, 1)
    m3 = cv2.boxFilter(dark, -1, (1, 3), normalize=False, borderType=cv2.BORDER_CONSTANT)
    soft = cv2.morphologyEx((m3 >= MASS).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))
    thick = cv2.morphologyEx(soft, cv2.MORPH_OPEN, np.ones((TMAX + 1 + ((TMAX + 1) % 2 == 0), 1), np.uint8))  # an odd kernel: an even one shifts the opening by a row
    return soft, (soft & (1 - thick)).astype(np.uint8)


def _block_sums(a: np.ndarray, xs, W):
    H = a.shape[0]
    cs = np.concatenate([np.zeros((H, 1), np.int32), np.cumsum(a, axis=1, dtype=np.int32)], 1)
    return (cs[:, np.minimum(xs + BLOCK, W)] - cs[:, xs]) / float(min(BLOCK, W))


def _fractions(ink: np.ndarray, thin: np.ndarray):
    """-> (frac (H, nb) fraction of soft ink of every row in every block, thin fraction, x of the block starts)"""
    H, W = ink.shape
    xs = np.arange(0, max(1, W - BLOCK + 1), STRIDE)
    xs = xs[xs + BLOCK <= W] if W >= BLOCK else np.array([0])
    return _block_sums(ink, xs, W).astype(np.float32), _block_sums(thin, xs, W).astype(np.float32), xs


def _candidates(col: np.ndarray, tcol: np.ndarray):
    """[(y centre, thickness)] of the runs of rows that are ink all along the block (>= 1 - GAPF: a line hidden by a head still counts) and thin over at least ``THIN`` of it"""
    idx = np.flatnonzero((col >= 1.0 - GAPF) & (tcol >= THIN))
    if idx.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > 1) + 1
    out = []
    for g in np.split(idx, cuts):
        if len(g) <= TMAX:
            w = tcol[g] + 1e-6
            out.append((float((g * w).sum() / w.sum()), len(g)))
    return out


def _fit(ys):
    """evenly spaced 5 -> (y0, d, residual) of the least-squares line through ys (five heights)"""
    k = np.arange(5)
    d, y0 = np.polyfit(k, np.asarray(ys, float), 1)
    res = np.abs(np.asarray(ys) - (y0 + d * k)).max()
    return float(y0), float(d), float(res)


def _grid(ys, i, ki, m, d, tol):
    """the five positions of a grid whose line ``ki`` is ys[i] and whose spacing is ``d`` -> {k: index of the candidate} for the matched ones (None when fewer than 4 match)"""
    got = {ki: i}
    n = len(ys)
    for k in range(ki + 1, 5):
        want = ys[i] + (k - ki) * d
        best = None
        for q in range(i + 1, n):
            if abs(ys[q] - want) <= tol and (best is None or abs(ys[q] - want) < abs(ys[best] - want)):
                best = q
            if ys[q] > want + tol:
                break
        if best is not None:
            got[k] = best
    return got


def _combos_py(ys, four):
    """(i, ki, m, j, got) of every candidate of the triple loop of ``_sets_in`` that passes the grid test, in the order of the loops (the python loops)"""
    n = len(ys)
    for i in range(n):
        for ki in (0, 1) if four else (0,):
            for m in (1, 2) if four else (1,):
                for j in range(i + 1, n):
                    D = ys[j] - ys[i]
                    d = D / m
                    if d < SP_MIN:
                        continue
                    if d > SP_MAX:
                        break
                    got = _grid(ys, i, ki, m, d, max(2.0, RES * d))
                    if ki + m > 4 or got.get(ki + m) != j or len(got) < 4:
                        continue
                    yield i, ki, m, j, got


def _combos_fast(ys, four):
    """the same, with the loops and ``_grid`` compiled (``det/grupos/fast.py``)"""
    meta, gots = FX.sets_combos(np.asarray(ys, np.float64), bool(four), SP_MIN, SP_MAX, RES)
    for (i, ki, m, j), g in zip(meta.tolist(), gots.tolist()):
        yield i, ki, m, j, {k: v for k, v in enumerate(g) if v >= 0}


def _sets_in(cands, H, partial=False, four=True, fcol=None):
    """The five-line sets of one block (the fifth line may be missing when ``four``: a beam hides it) or, ``partial``, the 2-4 line chains whose missing lines are off the image
    -> [(five y (missing ones extrapolated), n lines seen, residual)]."""
    ys = [c[0] for c in cands]
    th = [c[1] for c in cands]
    n = len(ys)
    out = []
    if not partial:
        for i, ki, m, j, got in (_combos_fast(ys, four) if FAST else _combos_py(ys, four)):
            ks = np.array(sorted(got))
            yy = np.array([ys[got[k]] for k in ks])
            dd, y0 = np.polyfit(ks, yy, 1)
            res = float(np.abs(yy - (y0 + dd * ks)).max())
            if any(th[got[k]] > THICK * dd + 1.0 for k in ks):  # a beam (or a bar's thick stroke), not a line
                continue
            if SP_MIN <= dd <= SP_MAX and res <= max(1.6, RES * dd) and y0 >= 1.0 and y0 + 4 * dd <= H - 2.0:  # a missing line off the image: a cut staff, not this
                v = [y0 + dd * k for k in range(5)]
                if len(ks) == 4 and fcol is not None:  # the hidden line must be under ink (a beam, a head), not on white paper
                    kmiss = [k for k in range(5) if k not in got][0]
                    r = max(2, int(round(0.12 * dd)))
                    yy_ = int(round(v[kmiss]))
                    if fcol[max(0, yy_ - r):yy_ + r + 1].max() < 0.5:
                        continue
                out.append((v, len(ks), res))
        return out
    for i in range(n):
        for j in range(i + 1, n):
            d = ys[j] - ys[i]
            if d < SP_MIN:
                continue
            if d > SP_MAX:
                break
            tol = max(2.0, RES * d)
            chain = [ys[i], ys[j]]
            thk = [th[i], th[j]]
            last = j
            for k in (2, 3, 4):
                want = ys[i] + k * d
                best = None
                for q in range(last + 1, n):
                    if abs(ys[q] - want) <= tol and (best is None or abs(ys[q] - want) < abs(ys[best] - want)):
                        best = q
                    if ys[q] > want + tol:
                        break
                if best is None:
                    break
                chain.append(ys[best])
                thk.append(th[best])
                last = best
            if 3 <= len(chain) <= 4:  # (two lines alone are no evidence: a slur's flat part)
                m = len(chain)
                kk = np.arange(m)
                dd, y0 = np.polyfit(kk, chain, 1) if m > 2 else (chain[1] - chain[0], chain[0])
                res = float(np.abs(np.asarray(chain) - (y0 + dd * kk)).max())
                if res > max(1.6, RES * dd) or not SP_MIN <= dd <= SP_MAX:
                    continue
                if any(t_ > THICK * dd + 1.0 for t_ in thk):
                    continue
                # top cut: the line above the chain is off the image: the chain holds the LOWEST m lines of the staff
                white = lambda y: fcol is None or fcol[max(0, int(round(y)) - 3):max(0, int(round(y)) + 4)].max() < 0.5  # noqa: E731  (no ink where the next line would be)
                if y0 - dd < 4.0 and (i == 0 or ys[i - 1] < y0 - dd - tol) and white(y0 + m * dd):
                    out.append(([y0 + dd * (k - (5 - m)) for k in range(5)], m, res))
                # bottom cut: the chain holds the TOP m lines; the line below the chain is off the image
                elif y0 + m * dd > H - 4.0 and all(y < chain[-1] + 0.5 * dd for y in ys[last + 1:]) and white(y0 - dd):
                    out.append(([y0 + dd * k for k in range(5)], m, res))
    return out


def _dedupe(sets):
    """of the sets of one block that share a line (within 2 px), keep the one with the smaller residual / more lines"""
    sets = sorted(sets, key=lambda s: (-s[1], s[2]))
    keep = []
    for s in sets:
        if all(not any(abs(a - b) < 3.0 for a in s[0] for b in t[0]) for t in keep):
            keep.append(s)
    return keep


class _Track:
    def __init__(self, bi, v, n):
        self.b = [bi]
        self.v = [np.asarray(v, float)]
        self.n = [n]

    def last(self):
        return self.v[-1]

    def d(self):
        return (self.v[-1][4] - self.v[-1][0]) / 4.0


def _track(blocks_sets):
    tracks: list[_Track] = []
    for bi, sets in enumerate(blocks_sets):
        used = set()
        for s in sets:
            v = np.asarray(s[0], float)
            d = (v[4] - v[0]) / 4.0
            best = None
            for ti, t in enumerate(tracks):
                if ti in used or bi - t.b[-1] > GAP + 1:
                    continue
                dev = float(np.abs(t.last() - v).max())
                if dev <= 0.3 * d and abs(t.d() - d) <= 0.2 * d and (best is None or dev < best[0]):
                    best = (dev, ti)
            if best:
                t = tracks[best[1]]
                t.b.append(bi)
                t.v.append(v)
                t.n.append(s[1])
                used.add(best[1])
            else:
                tracks.append(_Track(bi, v, s[1]))
                used.add(len(tracks) - 1)
    return tracks


def _line_ok(frac, xs, bi, y, d):
    r = max(2, int(round(0.12 * d)))
    yy = int(round(y))
    lo, hi = max(0, yy - r), min(frac.shape[0], yy + r + 1)
    if hi <= lo:
        return False
    return float(frac[lo:hi, bi].max()) >= EXT_FRAC


def _extend(tr, frac, nb):
    """extend a track left / right along its lines while the ink holds on all five; returns {block: five y} of the whole run"""
    pts = {b: v for b, v in zip(tr.b, tr.v)}
    d = float(np.median([(v[4] - v[0]) / 4 for v in tr.v]))
    H = frac.shape[0]
    for step, start in ((-1, min(tr.b)), (1, max(tr.b))):
        b = start
        v = pts[b].copy()
        # slope from the last few points
        bs = sorted(pts)
        near = [x for x in bs if abs(x - start) <= 8]
        slope = np.zeros(5)
        if len(near) >= 3:
            xs_ = np.array(near, float)
            slope = np.array([np.polyfit(xs_, [pts[x][k] for x in near], 1)[0] for k in range(5)])
            slope = np.clip(slope, -0.15 * d, 0.15 * d)
        miss = 0
        while 0 <= b + step < nb:
            b += step
            v = v + step * slope
            ok = all(_line_ok(frac, None, b, v[k], d) for k in range(5) if 2 <= v[k] <= H - 3)
            if ok:
                # re-centre every line on its local row maximum
                pts[b] = v.copy()
                miss = 0
            else:
                miss += 1
                if miss > 1:
                    break
        # drop the trailing blocks that never held (the loop keeps only successful ones)
    return pts


def _to_staff(tr_pts, xs, W, d, n_fill):
    bs = sorted(tr_pts)
    xc = np.array([xs[b] + BLOCK / 2.0 for b in bs])
    Y = np.array([tr_pts[b] for b in bs])
    xa = np.arange(W, dtype=np.float32)
    cols = np.stack([np.interp(xa, xc, Y[:, k]) for k in range(5)]).astype(np.float32)
    x0, x1 = float(xs[bs[0]]), float(xs[bs[-1]] + BLOCK - 1)
    cols[:, (xa < x0) | (xa > x1)] = np.nan
    return cols, x0, x1


def _overlap_lines(a, b, d):
    """(n, w): the number of lines of ``b`` that coincide (within 0.3 spacing, median over the common x range) with ANY line of ``a`` (so a copy shifted by one line counts 4),
    and the width of the common x range; (0, 0) when it is narrower than 8 px"""
    ok = ~np.isnan(a[0]) & ~np.isnan(b[0])
    if ok.sum() < 8:
        return 0, 0
    dev = np.median(np.abs(a[:, None, ok] - b[None, :, ok]), axis=2)  # (5, 5): line k of a against line j of b
    return int(sum(dev[:, j].min() <= 0.3 * d for j in range(5))), int(ok.sum())


def slope_of(cols: np.ndarray) -> float:
    """dy / dx of the middle line of a (5, W) staff over its x range (0 when it has fewer than 8 columns)"""
    ok = np.flatnonzero(~np.isnan(cols[2]))
    if ok.size < 8:
        return 0.0
    return float(np.polyfit(ok, cols[2, ok], 1)[0])


def _tracks_to_items(tracks, frac, xs, W, H, cut=False):
    items = []
    for tr in tracks:
        if len(tr.b) < 2:
            continue
        pts = _extend(tr, frac, len(xs))
        d = float(np.median([(v[4] - v[0]) / 4 for v in tr.v]))
        bs = sorted(pts)
        if len(bs) < MIN_BLOCKS:
            continue
        cols, x0, x1 = _to_staff(pts, xs, W, d, 0)
        length = x1 - x0
        if length < MIN_LEN * d:
            continue
        hit = float(np.mean([np.mean([frac[int(np.clip(round(pts[b][k]), 0, H - 1)), b] for k in range(5)]) for b in tr.b if b in pts]))
        score = round(float(min(1.0, length / (14.0 * d)) * hit), 3)
        items.append({"cols": cols, "x0": x0, "x1": x1, "slope": slope_of(cols), "space": round(d, 2), "score": score, "nvis": int(np.median(tr.n)), "blocks": len(tr.b)})
    return items


def _merge(items):
    """tracks of one image that share all their lines over a common x range are one pentagrama (the union)"""
    items = sorted(items, key=lambda it: -(it["x1"] - it["x0"]))
    out = []
    for it in items:
        d = it["space"]
        placed = False
        for o in out:
            n, w = _overlap_lines(o["cols"], it["cols"], max(d, o["space"]))
            if n >= 3 and w >= 8:
                # the same staff (n == 5) -> union; sharing 3-4 lines only: a spurious sub-set of the same lines, the longer one stays
                if n == 5:
                    c = o["cols"]
                    fill = np.isnan(c) & ~np.isnan(it["cols"])
                    c[fill] = it["cols"][fill]
                    ok = ~np.isnan(c[0])
                    xs_ = np.flatnonzero(ok)
                    o["x0"], o["x1"] = float(xs_[0]), float(xs_[-1])
                    o["score"] = max(o["score"], it["score"])
                placed = True
                break
        if not placed:
            out.append(it)
    return out


def _small_flags(items):
    big = [it["space"] for it in items if it["space"] >= 19.5]
    ref = float(np.median(big)) if big else 24.0
    for it in items:
        it["small"] = bool(it["space"] < 0.85 * ref)
    return items


def find_pentagramas(img: np.ndarray, with_cut: bool = True):
    """-> ``list[dict]`` of the complete pentagramas (top to bottom): ``cols`` (5, W) float32 (nan outside), ``x0``, ``x1``, ``space``, ``small``, ``score``.
    ``find_pentagramas(img, with_cut=True)`` returns ``(items, cut)`` only through ``find_all``; here the list of the complete ones."""
    return find_all(img, with_cut)[0]


def find_all(img: np.ndarray, with_cut: bool = True):
    """-> (items, cut): ``cut`` = [{"side": "top"|"bottom", "cols": (5, W) extrapolated, "x0", "x1", "space", "nvis", "small", "score"}]"""
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = img.shape
    ink, thin = _ink(img)
    frac, dfr, xs = _fractions(ink, thin)
    nb = len(xs)
    cands = [_candidates(frac[:, b], dfr[:, b]) for b in range(nb)]
    sets = [_dedupe(_sets_in(c, H, fcol=frac[:, b])) for b, c in enumerate(cands)]
    items = _tracks_to_items(_track(sets), frac, xs, W, H)
    items = _merge(items)
    items.sort(key=lambda it: float(np.nanmean(it["cols"][0])))
    _small_flags(items)
    cut = []
    if with_cut:
        psets = [_dedupe(_sets_in(c, H, partial=True, fcol=frac[:, b])) for b, c in enumerate(cands)]
        for tr in _track(psets):
            if len(tr.b) < 2:
                continue
            d = float(np.median([(v[4] - v[0]) / 4 for v in tr.v]))
            bs = sorted(tr.b)
            # the cut staff's x range: its tracked blocks, no extension (the hidden lines are not seen)
            pts = _extend(tr, frac, len(xs))
            cols, x0, x1 = _to_staff(pts, xs, W, d, 0)
            nvis = int(np.median(tr.n))
            if x1 - x0 < MIN_LEN * d or len(bs) < MIN_BLOCKS:
                continue
            side = "top" if float(np.nanmedian(cols[0])) < 2.0 else "bottom"
            if any(_overlap_lines(it["cols"], cols, d)[0] >= 2 for it in items):
                continue
            ref = [it["space"] for it in items if it["space"] >= 19.5]
            small = d < 0.85 * (float(np.median(ref)) if ref else 24.0)
            cut.append({"side": side, "cols": cols, "x0": x0, "x1": x1, "space": round(d, 2), "nvis": nvis, "small": bool(small), "score": round(min(1.0, (x1 - x0) / (14.0 * d)), 3)})
        # two cut tracks that are the same staff: keep the longer
        cut.sort(key=lambda c: -(c["x1"] - c["x0"]))
        keep = []
        for c in cut:
            if all(_overlap_lines(k["cols"], c["cols"], c["space"])[0] < 2 for k in keep):
                keep.append(c)
        cut = keep
    return items, cut
