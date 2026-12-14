# Copied from aitu-backend/ocr/lab/granular/palos.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The palo (stem) of a head, measured on the RAW ink (Phase 3B.1, gate G2, 2026-12-09). The box given here IS the box of the dataset: nobody
moves it afterwards.

    from aitu_backend.ocr.granular import palos
    p = palos.find_palo(crop, [head_box, ...], "up")          # crop: a crop id, a grey image, a ``tiles.Crop`` or a ``palos.PaloImage``
    p.box                  # (x0, y0, x1, y1) crop pixels, x1 and y1 exclusive
    p.x, p.y_head, p.y_tip # the centre column, the row of the head end (the centre of the farthest head) and the row of the tip
    p.up, p.end            # the direction; "beam", "flag" or "free"
    p.score                # a cost: 0 = exactly where a palo has to be, 1 and more = doubtful
    p, why = palos.search_palo(...)    # the same with the reason when p is None (REASONS)

Trial folders (A and B rebuild apart from the live dataset):

    cd aitu-backend && export PYTHONPATH=ocr; R=<your scratch folder>
    taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.match --split dev --out-root $R --jobs 2    (and --split train; 3 s)
    taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.tiles --out-root $R --jobs 2 [--draw]       (30 s; reads $R/match/units)
    taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.audit --samples $R/samples.jsonl --name <name> --jobs 2     ($R/pool.jsonl: no 260 cap)

Method (2026-12-09; it won against run-length filaments, opening + components and a learned stem map, ``phase-3B/palos-notes.md``): from each
column where the palo can be (right edge of a head going up, left edge going down, both for a chord) the ink is followed row by row from the
head on; a thin row (12 px) moves the centre, a wide one (staff line, bar, slur) only has to have ink at it, a white one ends it. Then the tip:
the outer edge of its own bar for a member of a grupo (no bar = rejected), before the bar of another grupo else, less the line or slur it ends
on; a palo that goes on past a white break, or a corchea with no flag, is rejected. The box = the 15 and 85 % columns of the thin rows.

The rule (the user): one unbroken vertical run of ink. A row with no ink in the palo's columns ends it, always; a staff line is ink (the lines are
not erased), so it is never a hole.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from numba import njit

SP = 24.0
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
LENIENT_K = 0.12  # a row is white when nothing in the palo's columns is darker than paper - 12 % of the span (the level of audit.py)
THIN = 12  # px: the widest run that is still a palo
TILT = 0.06  # the palo may lean this much (px per row)
REASONS = ("no-head", "no-ink", "too-short", "not-thin", "off-centre", "broken", "broken-at-head", "broken-in-chord", "head-uncovered", "no-beam", "no-flag", "other-system")


@dataclass
class Palo:
    box: tuple[int, int, int, int]
    x: float
    y_head: int
    y_tip: int
    up: bool
    end: str  # "beam" | "flag" | "free"
    score: float
    side: str  # the side of the near head: "right" | "left"
    w: float


class PaloImage:
    """The ink of one crop: ``L`` lenient (is there any ink?), ``S`` strict (how wide is it?), their horizontal runs, and the crop's own system."""

    def __init__(self, img: np.ndarray, band=None):
        self.img = img
        self.H, self.W = img.shape
        bg, dark = float(np.percentile(img, 80)), float(np.percentile(img, 1))
        self.L = img < bg - LENIENT_K * max(bg - dark, 1.0)
        thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
        self.S = img < thr
        self.Ls, self.Le = _runs_of(self.L)
        self.Ss, self.Se = _runs_of(self.S)
        self.top = np.zeros(self.W, np.float32) if band is None else np.asarray(band.top, np.float32)
        self.bottom = np.full(self.W, self.H, np.float32) if band is None else np.asarray(band.bottom, np.float32)
        self.lw = _line_width(self.S)


def _runs_of(m: np.ndarray):
    H, W = m.shape
    idx = np.broadcast_to(np.arange(W, dtype=np.int32), (H, W))
    white = ~m
    s = np.maximum.accumulate(np.where(white, idx, -1), axis=1) + 1
    e = np.minimum.accumulate(np.where(white, idx, W)[:, ::-1], axis=1)[:, ::-1] - 1
    return s.astype(np.int32), e.astype(np.int32)


def _line_width(S: np.ndarray) -> int:
    """The usual thickness (px) of the thin horizontal strokes (staff and ledger lines): the commonest vertical run of 2 to 9 px."""
    d = np.diff(np.pad(S[:, ::3].astype(np.int8), ((1, 1), (0, 0))), axis=0).T
    n = np.nonzero(d == -1)[1] - np.nonzero(d == 1)[1]
    n = n[(n >= 2) & (n <= 9)]
    return int(np.bincount(n).argmax()) if n.size else 3


_CACHE: dict = {}


def image(crop) -> PaloImage:
    """The ``PaloImage`` of a crop id, a grey array, a ``tiles.Crop`` or itself (cached for the last crops)."""
    if isinstance(crop, PaloImage):
        return crop
    if isinstance(crop, np.ndarray):
        return PaloImage(crop)
    cid = crop if isinstance(crop, str) else crop.id
    if cid not in _CACHE:
        from aitu_backend.ocr.granular import systems

        if len(_CACHE) > 8:
            _CACHE.clear()
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        try:
            band = systems.band(cid)
        except Exception:  # noqa: BLE001  (a crop with no OCR has no band)
            band = None
        _CACHE[cid] = PaloImage(img, band)
    return _CACHE[cid]


@njit(cache=True)
def _trace(L, Ls, Le, S, Ss, Se, c, r0, rend, step, kind, path):
    """Follow the ink from row ``r0`` (column ``c``) row by row to ``rend`` until a row has no ink within 1 px of the palo's centre. ``kind[r]``:
    1 thin (a row of palo), 2 wide (a head, a beam, a staff line, a slur), ``path[r]`` the centre. Returns the last row with ink (r0 - step: none)."""
    H, W = L.shape
    x = float(c)
    r = r0
    last = r0 - step
    while r != rend + step and 0 <= r < H:
        xi = int(np.floor(x))
        hit = -1
        for d in (0, -1, 1):
            q = xi + d
            if 0 <= q < W and L[r, q]:
                hit = q
                break
        if hit < 0:
            break
        a, b = Ls[r, hit], Le[r, hit]
        # the strict run inside the lenient one gives the edges (no anti-aliasing)
        for d in (0, -1, 1, -2, 2):
            q = xi + d
            if 0 <= q < W and S[r, q] and a <= q <= b:
                a, b = Ss[r, q], Se[r, q]
                break
        wd = b - a + 1
        cen = 0.5 * (a + b + 1)
        if wd <= 12 and abs(cen - (x + 0.0)) <= 3.5:
            kind[r] = 1
            dx = cen - x
            if dx > 0.4:
                dx = 0.4
            elif dx < -0.4:
                dx = -0.4
            lean = 3.0 + 0.06 * abs(r - r0)  # (a flag must not pull it away from its column)
            if abs(x + dx - c) <= lean:
                x += dx
        else:
            kind[r] = 2
        path[r] = x
        last = r
        r += step
    return last


def _blocks(v: np.ndarray):
    """[(start, end exclusive)] of the runs of True."""
    d = np.diff(np.concatenate([[0], v.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def find_palo(crop, head_boxes, direction: str | None = None, **kw) -> Palo | None:
    """The palo of one unit (a head, or the heads of a chord), or None. ``direction``: "up" / "dn" / "down" / None (both are tried).

    ``beam``: True when the unit is a member of a grupo (its palo has to end at a thick bar), False when it has no bar (a thick bar is another
    grupo's: the palo ends before it), None unknown. ``flag``: the unit has a flag. ``x_hint``: the column where the OCR saw the stem.
    ``min_sp``: the least length from the near head's centre, in staff spaces. ``stop_heads``: the boxes of other heads of the crop."""
    return search_palo(crop, head_boxes, direction, **kw)[0]


def search_palo(crop, head_boxes, direction: str | None = None, *, beam: bool | None = None, flag: bool = False, x_hint: float | None = None, min_sp: float | None = None,
                stop_heads=()) -> tuple[Palo | None, str]:
    im = image(crop)
    heads = [tuple(float(v) for v in b) for b in head_boxes]
    if not heads:
        return None, "no-head"
    best, why = None, "no-ink"
    dirs = {"up": [True], "dn": [False], "down": [False]}.get(direction, [True, False])
    for up in dirs:
        p, w = _one(im, heads, up, beam, flag, x_hint, min_sp, stop_heads)
        if p is not None and (best is None or p.score < best.score):
            best = p
        if p is None and REASONS.index(w) > REASONS.index(why):
            why = w
    return best, "" if best is not None else why


def _one(im: PaloImage, heads, up: bool, beam, flag, x_hint, min_sp, stop_heads):
    step = -1 if up else 1
    cy = cy_
    near = min(heads, key=cy) if up else max(heads, key=cy)  # the head on the tip's side
    far = max(heads, key=cy) if up else min(heads, key=cy)
    hh = float(np.median([b[3] - b[1] for b in heads]))
    r_near, r_far = int(round(cy(near))), int(round(cy(far)))
    r_edge = int(round(near[1] if up else near[3]))
    small = min(1.0, hh / 20.0)  # a nota de adorno is smaller, and so is its palo
    lmin = (min_sp if min_sp is not None else 1.4 * small) * SP
    # where the palo can be: the right edge of a head going up, the left edge going down; a chord with heads on both sides has it in the middle
    cands: dict[int, float] = {}
    for b in heads:
        for side, pen in (("right", 0.0 if up else 1.0), ("left", 1.0 if up else 0.0)):
            if pen and len(heads) == 1:
                continue  # one head: up is always on its right, down on its left
            if pen:
                pen = 0.5
            e = b[2] if side == "right" else b[0]
            s = -1 if side == "right" else 1  # towards the head's inside
            for d in range(-4, 9):
                c = int(round(e + s * d))
                q = pen + abs(d - 2) / 12.0
                if 3 <= c < im.W - 4 and (c not in cands or q < cands[c]):
                    cands[c] = q
    rend = max(0, int(r_near - 20 * SP)) if up else min(im.H - 1, int(r_near + 20 * SP))
    best, why = None, "no-ink"
    for c, pen in sorted(cands.items(), key=lambda kv: kv[1]):
        if best is not None and pen >= best.score + 0.4:
            break
        p, w = _candidate(im, heads, up, step, c, pen, near, far, r_near, r_far, r_edge, rend, lmin, small, beam, flag, x_hint, stop_heads)
        if p is not None:  # (the same palo seen from two columns of the head: the one that follows it farther)
            far_ = 0 if best is None else step * (p.y_tip - best.y_tip)
            if best is None or (p.score < best.score and far_ > -8) or (far_ > 8 and p.score < best.score + 0.4):
                best = p
        if p is None and REASONS.index(w) > REASONS.index(why):
            why = w
    return best, why


def _candidate(im, heads, up, step, c, pen, near, far, r_near, r_far, r_edge, rend, lmin, small, beam, flag, x_hint, stop_heads):
    kind, path = np.zeros(im.H, np.int8), np.zeros(im.H, np.float64)
    last = _trace(im.L, im.Ls, im.Le, im.S, im.Ss, im.Se, float(c) + 0.5, r_near, rend, step, kind, path)
    if step * (last - r_edge) < 4 and len(heads) == 1:
        # the print left a white sliver (3 rows at most) between the head and its palo: the palo starts after it
        r1 = next((r for r in range(last + 2 * step, last + 5 * step, step) if abs(r - r_edge) <= 6 and 0 <= r < im.H and im.L[r, c - 1:c + 2].any()), None)
        if r1 is not None:
            last = _trace(im.L, im.Ls, im.Le, im.S, im.Ss, im.Se, float(c) + 0.5, r1, rend, step, kind, path)
            kind[min(r_near, r1 - step):max(r_near, r1 - step) + 1] = 2
    length = step * (last - r_near)
    if length < lmin:
        return None, "no-ink" if step * (last - r_edge) < 4 else "too-short"
    # the crop's own system only
    xi = int(path[last])
    lim = int(np.ceil(im.top[xi])) if up else int(im.bottom[xi]) - 1
    if step * (last - lim) > 0:
        last = lim
        if step * (last - r_near) < lmin:
            return None, "other-system"
    rows = np.arange(r_near, last + step, step)
    k = kind[rows]
    out = step * (rows - r_edge) >= 0  # past the near head
    # thick wide stretches past the head: a beam, a flag, another head
    wide = (k == 2) & out
    tip_i = len(rows) - 1
    end = "free"
    e0 = int(np.argmax(out)) if out.any() else 0  # (a block that starts right at the head's edge is the head, which the OCR's box cuts short)
    thick = [(a, b) for a, b in _blocks(wide) if b - a >= (max(6, im.lw + 2) if small > 0.85 else max(5, im.lw + 1)) and (a > e0 + 2 or b - a > 0.7 * SP)]
    bars = [] if flag else [(a, b) for a, b in thick if not _near_head(rows[a:b], path, stop_heads) and _is_bar(im, rows[a:b], path, small)]
    if bars and beam is False:
        tip_i = max(bars[0][0] - 1, 0)  # the bar of another grupo: the palo is over before it
    elif bars:
        end = "beam"
        # its own bar is the last one before another unit's head (a thick ledger line, or one that touches a head, may look like a bar on the way)
        stop = min((a for a, b in thick if a > bars[0][0] and _near_head(rows[a:b], path, stop_heads)), default=len(rows))
        b = max(b for a, b in bars if a < stop)
        after = k[b:]
        if after.size > 0.75 * SP and int((after == 1).sum()) >= 0.6 * SP:
            tip_i = b - 1  # the outer edge of its bar, though thin ink goes on
        elif after.size <= im.lw + 7:
            tip_i = b - 1
    if end != "beam":
        # a thin wide stretch right at the tip (a slur, a line the palo ends on) is not palo
        a = tip_i
        while a > 0 and k[a] == 2 and out[a]:
            a -= 1
        if 0 < tip_i - a <= im.lw + (4 if flag else 5) and not (flag and not _to_the_left(im, rows[a + 1:tip_i + 1], path)):
            tip_i = a  # (wide rows at the tip of a corchea that go to the right only are its flag)
        if flag:
            end = "flag"
    tip = int(rows[tip_i])
    if step * (tip - r_near) < lmin:
        return None, "too-short"
    # enough rows of a real palo past the head
    sel = rows[:tip_i + 1][(k[:tip_i + 1] == 1) & out[:tip_i + 1]]
    if len(sel) < max(4, 0.25 * step * (tip - r_edge) if end != "beam" else 0.06 * step * (tip - r_edge)):
        return None, "not-thin"
    if beam and end != "beam" and tip_i == len(rows) - 1:
        # the same at the other end: a white sliver between the palo and its bar
        for g in (2, 3, 4):
            q = tip + g * step
            k2, p2 = np.zeros(im.H, np.int8), np.zeros(im.H, np.float64)
            z = _trace(im.L, im.Ls, im.Le, im.S, im.Ss, im.Se, path[tip], q, min(max(q + step * 40, 0), im.H - 1), step, k2, p2) if 0 < q < im.H - 1 else q
            rr = np.arange(q, z + step, step)
            if step * (z - q) >= 5 and (k2[rr[:6]] == 2).all() and _is_bar(im, rr[:int(SP)], p2, small):
                end = "beam"
                break
    if beam and end != "beam":
        why = "broken" if _goes_on(im, path[tip], tip, step) else "no-beam"
        return None, why
    if not beam and end == "free" and _goes_on(im, path[tip], tip, step, step * (tip - r_near) < 2.9 * SP * small):
        return None, "broken"
    if flag and not _has_flag(im, path[tip], tip, step, small):
        return None, "no-flag"
    # the columns: a line through the centres of the thin rows (then with the thin rows between the heads of a chord too), their median width
    a_, b_ = _run_edges(im, sel, path)
    sel, a_, b_ = sel[~np.isnan(a_)], a_[~np.isnan(a_)], b_[~np.isnan(a_)]
    if len(sel) < 4:
        return None, "not-thin"
    m, n, w = _fit(sel, a_, b_)
    if step * (r_near - r_far) > 0.5 * SP:
        ext = np.arange(r_near, r_far - step, -step)
        path[ext] = m * ext + n
        ea, eb = _run_edges(im, ext, path)
        ok = (np.abs(0.5 * (ea + eb) - (m * ext + n)) <= 2.5) & (eb - ea <= THIN) & im.L[ext, np.clip(np.round(path[ext]).astype(int), 0, im.W - 1)]
        m, n, w = _fit(np.concatenate([sel, ext[ok]]), np.concatenate([a_, ea[ok]]), np.concatenate([b_, eb[ok]]))
        a_, b_ = np.concatenate([a_, ea[ok]]), np.concatenate([b_, eb[ok]])
    slim = b_ - a_ <= w + (3 if flag else THIN)  # (not the rows where a flag begins)
    a_, b_ = a_[slim], b_[slim]
    fail = ""
    for q in (15, 5, 0):  # (a palo that leans needs the whole spread of its edges)
        x0, x1 = _columns(a_, b_, w, q)
        # unbroken from the tip to the head: the palo meets the head a little before its centre, and its tip may be ragged
        run = np.arange(tip, r_far - step, -step)
        ink = im.L[run, max(0, x0):x1].any(1)
        lead = int(np.argmax(ink)) if ink.any() else len(run)
        ink = ink[lead:]
        fail, y_tip, y_head = "", tip - step * lead, r_far
        if lead > 4:
            fail = "broken"
        elif not ink.all():
            y_head = y_tip - step * (int(np.argmin(ink)) - 1)
            gap = step * (y_head - r_far) - 0.5 * (far[3] - far[1])
            if gap > (4 if len(heads) == 1 else 1):
                fail = "broken-in-chord" if step * (r_near - y_head) > 0 else "broken-at-head"
        if not fail and x1 - x0 > w + 6:
            fail = "broken-in-chord"  # (only a box much wider than the palo has ink in every row)
        if not fail:
            break
    if fail:
        return None, fail
    tip, r_far = y_tip, y_head
    ya, yb = (tip, r_far) if up else (r_far, tip)
    x = m * 0.5 * (tip + r_far) + n
    if not _fits(im, x0, x1, ya, yb):
        return None, "off-centre"
    for b in heads:  # every head of the chord stands beside it
        hw = b[2] - b[0]
        d = abs(m * cy_(b) + n - 0.5 * (b[0] + b[2]))
        if not (0.2 * hw <= d <= 0.5 * hw + 5):
            return None, "head-uncovered"
    score = pen + (0.0 if x_hint is None else 0.04 * min(abs(x - x_hint), 12))
    return Palo((x0, ya, x1, yb + 1), float(x), r_far, tip, up, end, float(score), "right" if x > 0.5 * (near[0] + near[2]) else "left", w), ""


def _fit(rows, a, b):
    """(m, n, w): the palo's centre is m * row + n, its width w. A short stretch or a lean of more than TILT: upright."""
    cen = 0.5 * (a + b)
    w = float(np.median(b - a))
    if np.ptp(rows) >= 30:
        m, n = np.polyfit(rows, cen, 1)
        keep = np.abs(cen - (m * rows + n)) <= 1.5
        if keep.sum() >= 6:
            m, n = np.polyfit(rows[keep], cen[keep], 1)
        if abs(m) <= TILT:
            return float(m), float(n), w
    return 0.0, float(np.median(cen)), w


def _columns(a, b, w: float, q: int) -> tuple[int, int]:
    """The columns (x0, x1 exclusive) of the palo from the edges of its rows: the spread between the ``q`` % and 100 - ``q`` % rows, centred on it."""
    x0, x1 = int(round(np.percentile(a, q))), int(round(np.percentile(b, 100 - q)))
    if q >= 15 and x1 - x0 > w + 4:  # rows that run into a flag or a line
        x0, x1 = int(round(np.percentile(a, 22))), int(round(np.percentile(b, 78)))
    mid = float(np.median(0.5 * (a + b)))
    if abs(0.5 * (x0 + x1) - mid) > 1.5:
        x0, x1 = int(round(mid - w / 2)), int(round(mid + w / 2))
    return x0, max(x1, x0 + 2)


def _fits(im: PaloImage, x0: int, x1: int, ya: int, yb: int) -> bool:
    """The box lies on the palo: of the rows where the strict ink is at most 10 px wide, the middle one is at most 2 px off the box's centre, and
    the box is at most 4 px wider than it."""
    a, b = [], []
    for r in range(ya, yb + 1):
        q = next((c for c in range(max(0, x0), x1) if im.S[r, c]), None)
        if q is None:
            continue
        e = next(c for c in range(x1 - 1, x0 - 1, -1) if im.S[r, c])
        if im.Se[r, e] - im.Ss[r, q] < 10:
            a.append(im.Ss[r, q])
            b.append(im.Se[r, e] + 1)
    if len(a) < 5:
        return True
    a, b = np.array(a), np.array(b)
    return abs(0.5 * (x0 + x1) - np.median(0.5 * (a + b))) <= 2 and x1 - x0 <= np.median(b - a) + 4


def cy_(b) -> float:
    return 0.5 * (b[1] + b[3])


def _run_edges(im: PaloImage, rows, path):
    """(start, end exclusive) of the strict run at the palo's centre in every row (the lenient run less its two grey edges where no strict ink is);
    (nan, nan) in a row where neither is thin."""
    a, b = np.full(len(rows), np.nan), np.full(len(rows), np.nan)
    for i, r in enumerate(rows):
        xi = int(path[r])
        for M, s, e, g in ((im.S, im.Ss, im.Se, 0), (im.L, im.Ls, im.Le, 1)):
            q = next((xi + d for d in (0, -1, 1, -2, 2) if 0 <= xi + d < im.W and M[r, xi + d]), None)
            if q is not None and e[r, q] - s[r, q] < THIN:
                g = g if e[r, q] - s[r, q] >= 3 else 0
                a[i], b[i] = s[r, q] + g, e[r, q] + 1 - g
                break
    return a, b


def _is_bar(im: PaloImage, rows, path, small: float) -> bool:
    """A línea gruesa crosses the palo at these rows: 0.4 to 0.8 spaces beside the palo, on one side at least, a run of ink that starts at these
    rows is as thick as a bar (a ledger line is as thick as a staff line, ``lw``, also where it touches the head)."""
    lo, hi = int(min(rows)), int(max(rows))
    need = max(im.lw + (4 if small > 0.85 else 1), 0.28 * SP * small)
    if hi - lo + 1 < need - 1:
        return False
    for s in (-1, 1):
        n = 0
        for d in (9, 12, 15, 18):
            x = int(path[rows[0]]) + s * int(round(d * small))
            if not (0 <= x < im.W):
                continue
            o = max(0, lo - 9)
            t = max([b - a for a, b in _blocks(im.S[o:hi + 10, x]) if min(b + o, hi + 1) - max(a + o, lo) >= 0.35 * (b - a)], default=0)
            n += t >= need
        if n >= 3:
            return True
    return False


def _to_the_left(im: PaloImage, rows, path) -> bool:
    """Half of the rows or more have ink that goes on 7 px or more to the left of the palo's centre (a line or a slur, not a flag)."""
    n = 0
    for r in rows:
        x = int(path[r])
        q = next((x + d for d in (0, -1, 1) if 0 <= x + d < im.W and im.L[r, x + d]), None)
        n += q is not None and x - im.Ls[r, q] >= 7
    return n * 2 >= len(rows)


def _near_head(rows, path, boxes) -> bool:
    x = path[rows[0]]
    return any(b[0] - 6 <= x <= b[2] + 6 and b[1] - 3 <= max(rows) and b[3] + 3 >= min(rows) for b in boxes)


def _goes_on(im: PaloImage, x: float, tip: int, step: int, short: bool = False) -> bool:
    """Past a white break of at most 0.4 spaces the same thin run goes on straight for half a space: the palo is broken in the print. A palo that
    is ``short`` for a palo is broken with less: 9 thin rows on its column in the next 1.4 spaces."""
    n, total, xi = 0, 0, int(x)
    for d in range(1, int((1.4 if short else 0.4) * SP) + (0 if short else 13)):
        r = tip + step * d
        if not (0 <= r < im.H):
            break
        q = next((xi + e for e in (0, -1, 1) if 0 <= xi + e < im.W and im.L[r, xi + e]), None)
        if q is not None and im.Le[r, q] - im.Ls[r, q] < THIN and abs(0.5 * (im.Le[r, q] + im.Ls[r, q] + 1) - x) <= 2:
            n, total = n + 1, total + 1
            if n >= 12 or (short and total >= 9):
                return True
        else:
            n = 0
    return False


def _has_flag(im: PaloImage, x: float, tip: int, step: int, small: float) -> bool:
    """Ink of a flag to the right of the palo's end (5 to 10 px away from its centre), in the 1.6 spaces before the tip."""
    n = 0
    for d in range(0, int(1.6 * SP * small)):
        r = tip - step * d
        xa = int(x) + 4
        if 0 <= r < im.H and im.S[r, xa:xa + max(4, int(7 * small))].any():
            n += 1
    return n >= max(im.lw + 5, 9 * small)
