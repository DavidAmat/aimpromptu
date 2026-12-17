# Copied from aitu-backend/ocr/aitu_ocr/segment/strokes.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Vertical strokes that cross a whole pentagrama: the candidates for bar lines, the system line and joins.

For each pentagrama the ink is first **straightened**: column by column, the rows are shifted so that the five lines
of the model (``Pentagrama.y``) are horizontal (a slanted scan or a curved line moves each column by its own amount).
In the straightened band:

1. **Coverage.** For each column, the share of the rows from the top line to the bottom line that are ink. A column
   and its right neighbour are taken together (a thin bar line of a slanted page moves by up to one pixel over the
   height of a pentagrama). A run of columns with coverage >= ``COVER`` is a stroke; its width is measured where one
   column alone covers half the rows. A run wider than ``MAX_WIDTH_SS`` is a block of ink (a cluster of heads, a
   title letter), not a stroke; a stroke whose middle swings left and right from row to row (``WAVY_SS``) is the
   arpeggio sign of a chord, not a stroke.
2. **Ends.** From the top line up and from the bottom line down, the stroke is followed in the page ink (``follow``:
   chunks of rows, the stroke may lean by a column per chunk) until a white pixel: ``up`` and ``down`` (px). A bar line stops at the outer lines of
   its pentagrama (``up``/``down`` about 0) or goes on to the next pentagrama of the línea; a stem goes on to its head
   or beam, a clef goes past the lines.
3. **Heads.** The head of a stem touches it at one end, a beam at the other. Near each end of the stroke (0.7 staff
   space up and down), the columns beside it are checked on each side: a column is part of a head when it has a
   vertical run of ink of half a staff space (a pentagrama line is thin) or enough ink rows off the five lines (a
   hollow head). A head starts within a quarter of a staff space of the stroke and is at least half a staff space
   wide. A bar line has paper there (engravers leave room after it), or only lines, slurs and ties.

The ``Stroke`` keeps these numbers; ``lineas.py`` and ``bars.py`` decide what each stroke is.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from aitu_backend.ocr.core.segment.staffs import Pentagrama

__all__ = ["Band", "Stroke", "band", "find_strokes", "follow"]

COVER = 0.88  # share of the rows between the outer lines
MAX_WIDTH_SS = 1.4  # a wider run is a block of ink (a thin and a thick bar line that touch are 1 to 1.3)
EDGE_SS = 1.2  # strokes are searched from this far left of the pentagrama to this far right of it
FOLLOW_SS = 40.0  # how far a stroke is followed up or down
HEAD_RUN_SS = 0.45
CHUNK = 6
FAINT_REACH_SS = 4.0  # a system line or end bar line reached over faint lines stands at most this far out
END_REACH_SS = 1.0  # the system line or an end bar line stands at most this far out of the line ends
BEAD_W_SS = 0.38  # a beaded arpeggio line is this wide at least (a bar line is thinner)
BEAD_ALONE_SS = 1.0  # and has no other stroke this close
BEAD_MAX_SS = 0.7  # and is narrower than this
BEAD_SIDE_PX = 0.6  # and swells on both sides (standard deviation of each edge, px)
BEAD_STD_MAX = 2.2  # evenly (a bar line crossed by slurs and beams has a few rows much wider)
WAVY_SS = 0.06  # a stroke whose middle moves more than this from row to row (a straight line taken out) is wavy
NEED_HEAD_SS = 2.2  # a longer end out of the pentagramas is not looked at for heads (it can not end a bar line)
HEAD_ROWS_SS = 0.35
HEAD_NEAR_SS = 0.25
HEAD_W_SS = 0.5


@dataclass
class Band:
    """The straightened ink of a pentagrama. ``img[i, r]``: column ``xs[i]``, row ``base[i] + r`` of the page."""
    img: np.ndarray  # (len(xs), rows) bool
    xs: np.ndarray
    base: np.ndarray  # int, page row of band row 0 at each column
    top: int  # band row of the top line (rounded median)
    bottom: int  # band row of the bottom line
    line_mask: np.ndarray  # (len(xs), rows) bool: rows on one of the five lines
    img2: np.ndarray | None = None  # the same band of a second ink image (``band(also=...)``)


@dataclass
class Stroke:
    x0: float  # px, left edge (continuous: column i covers i..i+1)
    x1: float
    up: float  # px of ink above the top line, along the stroke
    down: float  # px below the bottom line
    top_y: float  # page y of the top line at the stroke
    bottom_y: float
    head_top: bool  # a head or a beam touches the upper end
    head_bottom: bool
    cover: float  # coverage of the central column

    @property
    def x(self) -> float:
        return 0.5 * (self.x0 + self.x1)

    @property
    def width(self) -> float:
        return self.x1 - self.x0


def band(ink_t: np.ndarray, p: Pentagrama, xa: int, xb: int, above: float, below: float,
         also: np.ndarray | None = None) -> Band:
    """Straightened ink of ``p`` over columns ``xa..xb-1``, from ``above`` px over the top line to ``below`` px under the
    bottom line."""
    w, h = ink_t.shape
    xs = np.arange(max(0, xa), min(w, xb))
    yt = np.interp(xs + 0.5, p.xs, p.ys[0])
    base = np.floor(yt - above).astype(int)
    span = float(np.median(np.interp(xs + 0.5, p.xs, p.ys[4]) - yt)) if len(xs) else 4 * p.space
    rows = int(np.ceil(above + span + below)) + 1
    yy = base[:, None] + np.arange(rows)[None, :]
    inside = (yy >= 0) & (yy < h)
    yc = np.clip(yy, 0, h - 1)
    img = ink_t[xs[:, None], yc] & inside
    img2 = also[xs[:, None], yc] & inside if also is not None else None
    mask = np.zeros_like(img)
    r = np.arange(rows)[None, :] + 0.5
    half = p.thickness / 2 + 0.8
    for k in range(5):
        yk = (np.interp(xs + 0.5, p.xs, p.ys[k]) - base)[:, None]
        mask |= np.abs(r - yk) <= half
    top = int(round(float(np.median(yt - base)))) if len(xs) else int(above)
    return Band(img, xs, base, top, int(round(top + span)), mask, img2)


def follow(ink_t: np.ndarray, x: float, y: float, direction: int, reach: int) -> int:
    """Pixels of ink from page row ``y`` going up (-1) or down (+1), along a stroke that may lean: rows are taken in
    chunks of ``CHUNK`` and the stroke may move by one column per chunk (a bar line through two pentagramas of a
    slanted scan moves by a few pixels)."""
    w, h = ink_t.shape
    xc = int(x)
    yi = int(y)
    done = 0
    while done < reach:
        if direction < 0:
            r1 = yi - done
            r0 = max(0, r1 - CHUNK)
            if r1 <= 0:
                break
        else:
            r0 = yi + 1 + done
            r1 = min(h, r0 + CHUNK)
            if r0 >= h:
                break
        c0, c1 = max(0, xc - 2), min(w, xc + 3)
        seg = ink_t[c0:c1, r0:r1]
        if direction < 0:
            seg = seg[:, ::-1]
        full = seg.all(axis=1)
        if full.any():
            cols = np.flatnonzero(full) + c0
            xc = int(cols[np.argmin(np.abs(cols - xc))])
            done += r1 - r0
            continue
        mid = ink_t[max(0, xc - 1):min(w, xc + 2), r0:r1]
        if direction < 0:
            mid = mid[:, ::-1]
        gaps = np.flatnonzero(~mid.any(axis=0))
        done += int(gaps[0]) if len(gaps) else r1 - r0
        break
    return int(min(done, reach))


def find_strokes(ink_t: np.ndarray, rl: np.ndarray, p: Pentagrama, others: list[Pentagrama],
                 light_t: np.ndarray | None = None, _keep: frozenset = frozenset()) -> list[Stroke]:
    """The strokes of one pentagrama (see the module text). ``light_t``: the light ink (``render.light_level``) for the
    coverage and the ends; a hair-thin bar line of an old print is drawn grey at this scale (heads use ``ink_t``)."""
    s = p.space
    light = ink_t if light_t is None else light_t
    xa, xb = int(p.x0 - EDGE_SS * s), int(np.ceil(p.x1 + EDGE_SS * s))
    b = band(light, p, xa, xb, 0.0, 0.0, also=ink_t if light_t is not None else None)
    if len(b.xs) < 3:
        return []
    core = b.img[:, max(0, b.top):b.bottom + 1]
    if not core.shape[1]:
        return []
    cov1 = core.mean(axis=1)
    if light_t is not None:  # the strokes are cut on the strict ink: two thin lines of a double bar touch in light ink
        strict1 = b.img2[:, max(0, b.top):b.bottom + 1].mean(axis=1)
    else:
        strict1 = cov1
    pair = core.copy()
    pair[:-1] |= core[1:]
    cov2 = pair.mean(axis=1)
    hit = cov2 >= COVER
    edges = np.flatnonzero(np.diff(np.r_[False, hit, False].astype(np.int8)))
    out: list[Stroke] = []
    beaded: list[tuple[float, float]] = []
    w = ink_t.shape[0]
    reach = int(FOLLOW_SS * s)
    spans = [(q, q.x0 - s, q.x1 + s, min(q.top, q.bottom) - 1.5 * s, max(q.top, q.bottom) + 1.5 * s) for q in others]

    def near(x: float, y: float) -> list[Pentagrama]:
        return [q for q, a, b, t, u in spans if a <= x <= b and t <= y <= u] or [p]

    over = [(a, b, t, u) for _, a, b, t, u in spans]

    def needed(length: float, x: float, y: float) -> bool:
        """The head at an end matters only for an end that can belong to a bar line: short, or not above the highest
        pentagrama over x nor below the lowest one (an end there is a stem of a note far out of the lines)."""
        if length <= NEED_HEAD_SS * s:
            return True
        here = [(t, u) for a, b, t, u in over if a <= x <= b]
        return bool(here) and min(t for t, _ in here) <= y <= max(u for _, u in here)
    for a, e in zip(edges[0::2], edges[1::2]):
        # the run of pairs a..e-1 covers columns a..e; inside it, each run of columns that alone cover half the rows is
        # a stroke (a double bar line is two strokes one pixel apart: the pairs join them)
        lo, hi = a, min(len(cov1), e + 1)
        parts = []
        for cov in (strict1, cov1):  # strict ink first; a hair-thin line shows only in light ink
            one = cov[lo:hi] >= 0.5
            sub = np.flatnonzero(np.diff(np.r_[False, one, False].astype(np.int8)))
            parts = [(lo + int(u), lo + int(v)) for u, v in zip(sub[0::2], sub[1::2])]
            if parts:
                break
        parts = parts or [(a, a + 1)]
        for c0, c1 in parts:
            if c1 - c0 > MAX_WIDTH_SS * s:
                continue
            if _wavy(core, b.line_mask[:, max(0, b.top):b.bottom + 1], c0, c1, s):
                continue
            if float(b.xs[c0]) not in _keep and _beaded(core, b.line_mask[:, max(0, b.top):b.bottom + 1], c0, c1, s):
                beaded.append((float(b.xs[c0]), float(b.xs[c1 - 1] + 1)))
                continue
            x0, x1 = float(b.xs[c0]), float(b.xs[c1 - 1] + 1)
            xm = 0.5 * (x0 + x1)
            yt = float(np.interp(xm, p.xs, p.ys[0]))
            yb = float(np.interp(xm, p.xs, p.ys[4]))
            up = follow(light, xm, yt - 0.5 * p.thickness, -1, reach)
            down = follow(light, xm, yb + 0.5 * p.thickness, 1, reach)
            k0, k1 = int(x0), int(np.ceil(x1))
            ht = needed(up, xm, yt - up) and _head(ink_t, rl, p, k0, k1, yt - up, near(xm, yt - up))
            hb = needed(down, xm, yb + down) and _head(ink_t, rl, p, k0, k1, yb + down, near(xm, yb + down))
            out.append(Stroke(x0, x1, float(up), float(down), yt, yb, ht, hb, float(cov1[c0:c1].max())))
    # a beaded line next to another stroke is the thick stroke of a bar line group: measure it as a stroke again
    near = frozenset(x0 for x0, x1 in beaded if any(min(abs(st.x0 - x1), abs(x0 - st.x1)) <= BEAD_ALONE_SS * s for st in out))
    if near:
        return find_strokes(ink_t, rl, p, others, light_t, _keep | near)
    return out


def _wavy(core: np.ndarray, mask: np.ndarray, c0: int, c1: int, s: float) -> bool:
    """The arpeggio sign of a chord: a zigzag, whose middle swings left and right from row to row (the spread of the
    middle of the ink around a straight line, on the rows off the lines where the ink near the stroke is not much
    wider than the stroke: a beam or a slur crosses it). The beaded line is ``_beaded``."""
    a, e = max(0, c0 - 2), min(core.shape[0], c1 + 2)
    win = core[a:e]
    off = ~mask[a:e].any(axis=0)
    cnt = win.sum(axis=0)
    ok = off & (cnt > 0) & (cnt <= (c1 - c0) + 2)
    if ok.sum() >= 6:
        cols = np.arange(a, e)[:, None]
        mid = (win * cols).sum(axis=0)[ok] / cnt[ok]
        rows = np.flatnonzero(ok).astype(np.float64)
        rc, mc = rows - rows.mean(), mid - mid.mean()
        slope = float((rc * mc).sum() / max(1e-9, (rc * rc).sum()))
        if float(np.std(mc - slope * rc)) > WAVY_SS * s:
            return True
    return False


def _beaded(core: np.ndarray, mask: np.ndarray, c0: int, c1: int, s: float) -> bool:
    """A beaded arpeggio line: wider than a bar line, swelling and thinning along its length. The width of the ink run
    through the middle column, row by row off the lines: its median from ``BEAD_W_SS`` to ``BEAD_MAX_SS``, its median distance from
    that at least a pixel, its standard deviation from 1.2 px to ``BEAD_STD_MAX`` (the beads are even; a bar line
    crossed by slurs and beams has a few rows much wider), each edge moving (``BEAD_SIDE_PX``). ``find_strokes`` keeps it when another stroke stands
    within ``BEAD_ALONE_SS`` (the thick stroke of a final bar line on a rough scan)."""
    # the run of ink through the middle column, on each row off the lines
    if c1 - c0 > BEAD_MAX_SS * s:
        return False  # a thick bar line (or a group of bar lines seen as one)
    cx = (c0 + c1 - 1) // 2
    r = int(np.ceil(BEAD_W_SS * s)) + 4
    lo, hi = max(0, cx - r), min(core.shape[0], cx + r + 1)
    rows = np.flatnonzero(~mask[lo:hi].any(axis=0) & core[cx])
    if len(rows) < 6:
        return False
    sub = core[lo:hi, rows]  # (columns, rows)
    k = cx - lo
    left = np.where(sub[:k + 1][::-1].all(axis=0), k + 1, np.argmin(sub[:k + 1][::-1], axis=0))
    right = np.where(sub[k:].all(axis=0), hi - cx, np.argmin(sub[k:], axis=0))
    widths = left + right - 1
    sd = float(widths.std())
    if not 1.2 <= sd <= BEAD_STD_MAX:
        return False  # (most strokes: a cheap test first)
    med = float(np.median(widths))
    # and it swells on both sides (two strokes of a double bar line that touch here and there: on one side only)
    return (BEAD_W_SS * s <= med <= BEAD_MAX_SS * s and float(np.median(np.abs(widths - med))) >= 1.0
            and min(float(left.std()), float(right.std())) >= BEAD_SIDE_PX)


def _head(ink_t: np.ndarray, rl: np.ndarray, p: Pentagrama, c0: int, c1: int, y_end: float, others: list[Pentagrama]) -> bool:
    """A head (or a beam) touches the stroke near its end at page row ``y_end``: on one side, columns with ink that is
    not a pentagrama line (a vertical run of at least ``HEAD_RUN_SS``, or ``HEAD_ROWS_SS`` of ink rows off the lines)
    start within ``HEAD_NEAR_SS`` of the stroke and go on for ``HEAD_W_SS`` at least."""
    s = p.space
    w, h = ink_t.shape
    r0, r1 = max(0, int(y_end - 0.7 * s)), min(h, int(np.ceil(y_end + 0.7 * s)))
    if r1 <= r0:
        return False
    reach = int(np.ceil(1.2 * s))
    xm = 0.5 * (c0 + c1)
    lines = np.array([np.interp(xm, q.xs, q.ys[k]) for q in others if q.x0 - s <= xm <= q.x1 + s for k in range(5)]
                     or [np.interp(xm, p.xs, p.ys[k]) for k in range(5)])
    rows = np.arange(r0, r1) + 0.5
    off = np.min(np.abs(rows[:, None] - lines[None, :]), axis=1) > p.thickness / 2 + 0.8
    for side in (-1, 1):
        if side < 0:
            cols = np.arange(c0 - 1, c0 - 1 - reach, -1)
        else:
            cols = np.arange(c1, c1 + reach)
        cols = cols[(cols >= 0) & (cols < w)]
        if not len(cols):
            continue
        ink = ink_t[cols, r0:r1]
        runs = rl[cols, r0:r1]
        tall = (runs >= HEAD_RUN_SS * s).any(axis=1) | ((ink & off[None, :]).sum(axis=1) >= HEAD_ROWS_SS * s)
        tall &= runs.max(axis=1) < 4.0 * s - 2  # a column of another bar line (through the whole pentagrama) is not a head
        near = int(np.ceil(HEAD_NEAR_SS * s))
        run = 0
        best = 0
        for k, v in enumerate(tall):
            if v:
                run += 1
                best = max(best, run)
            else:
                if k >= near and run == 0:
                    break
                if run:
                    break
        if best >= HEAD_W_SS * s:
            return True
    return False


OPEN_LEFT_SS = 3.0  # an open left end (no system line) moves out along the lines at most this far
CUT_EDGE_PX = 2  # full columns this close to the edge of the image (px, or CUT_EDGE_SS) are the cut edge of the scan
CUT_EDGE_SS = 0.3
GO_ON_SS = 2.2  # lines outside a full column, this close to it (past a clef), show that it is no system line


def refine_ends(ink_t: np.ndarray, p: Pentagrama) -> None:
    """Move ``p.x0`` and ``p.x1`` to the true ends of the lines (07's extents take in a brace, or stop short of faint or
    broken line ends and of the system line). Measured on the light ink (``render.light_level``), in the band of the
    pentagrama straightened, from 3 staff spaces before the old ends to 4 after:

    * a *line* column has ink on 3 of the 5 lines at least and paper on most rows between them (a brace or a clef
      covers the rows between); lines broken by the scan are bridged: the ends are where the share of line columns
      over a staff space falls under one half;
    * a *full* column has ink on nearly every row (the system line, an end bar line). A full column at most
      ``END_REACH_SS`` out of a line end, with lines on its inner side, is the end."""
    s = p.space
    pad = int(8.0 * s)
    b = band(ink_t, p, int(p.x0) - pad, int(np.ceil(p.x1)) + pad, 0.0, 0.0)
    n = len(b.xs)
    if n < 8:
        return
    core = b.img[:, max(0, b.top):b.bottom + 1]
    mask = b.line_mask[:, max(0, b.top):b.bottom + 1]
    rows = np.arange(core.shape[1]) + max(0, b.top)
    lines_hit = np.zeros(n, dtype=np.int8)
    for k in range(5):  # ink within one row of each line
        yk = np.interp(b.xs + 0.5, p.xs, p.ys[k]) - b.base
        near = np.abs(rows[None, :] + 0.5 - yk[:, None]) <= p.thickness / 2 + 1.0
        lines_hit += (core & near).any(axis=1)
    off = (core & ~mask).sum(axis=1) / np.maximum(1, (~mask).sum(axis=1))
    line = (lines_hit >= 3) & (off < 0.5)
    full = off >= 0.85
    k = max(3, int(round(s)))
    share = np.convolve(line.astype(np.float32), np.ones(k) / k, mode="same")
    good = np.flatnonzero(share >= 0.5)
    if not len(good):
        return
    i_old0, i_old1 = int(p.x0) - int(b.xs[0]), int(np.ceil(p.x1)) - int(b.xs[0])
    reach = int(END_REACH_SS * s)
    def lines_go_on(i: int, j: int, step: int) -> bool:
        """The lines go on outside the full columns ``i..j`` (``step`` points inwards): a clef at the cut left edge of
        a scan; the lines end at a system line or a bar line."""
        edge = min(i, j) if step > 0 else max(i, j)
        if step > 0 and b.xs[edge] <= max(CUT_EDGE_PX, CUT_EDGE_SS * s):
            return True  # a dark band at the cut left edge of the scan, not a system line (a bar line at the right edge
                         # can be printed: it is kept)
        r = max(3, int(round(GO_ON_SS * s)))
        out = line[max(0, edge - r):edge] if step > 0 else line[edge + 1:edge + 1 + r]  # (lines with paper between
        return int(out.sum()) >= 2                                                       # them: a brace is no line)

    def system_line(lo: int, hi: int, step: int) -> int | None:
        """The outermost full column in lo..hi with line ink on its inner side (a brace has paper there)."""
        rng = range(max(0, lo), min(n, hi)) if step > 0 else range(min(n, hi) - 1, max(0, lo) - 1, -1)
        done = set()
        for i in rng:
            if not full[i] or i in done:
                continue
            j = i
            while 0 <= j + step < n and full[j + step]:
                j += step
            o = i
            while 0 <= o - step < n and full[o - step]:
                o -= step  # the outer edge of the run (it may start before lo)
            done.update(range(min(i, j), max(i, j) + 1))
            inner = lines_hit[j + step:j + step + k] if step > 0 else lines_hit[max(0, j - k):j]
            if (inner >= 3).sum() >= 2 and not lines_go_on(o, j, step):
                return i
        return None

    def faint_end(i: int, step: int) -> int | None:
        """A full column up to ``FAINT_REACH_SS`` out of the end ``i``, reached over faint lines (2 of the 5 lines
        with light ink on most columns between)."""
        while 0 <= i + step < n and full[i + step]:
            i += step  # past the full column the end stands on
        lo, hi = (i + 1, min(n, i + int(FAINT_REACH_SS * s))) if step > 0 else (max(0, i - int(FAINT_REACH_SS * s)), i)
        cols = [j for j in range(lo, hi) if full[j]]
        for j in (cols if step > 0 else cols[::-1]):
            between = lines_hit[i + 1:j] if step > 0 else lines_hit[j + 1:i]
            if len(between) and ((between >= 2).mean() >= 0.4 or (between >= 1).mean() >= 0.5):
                j0 = j
                while 0 <= j + step < n and full[j + step]:
                    j += step  # the outer edge of the line
                if lines_go_on(j0, j, -step):
                    return None
                return j
            if len(between) == 0 and abs(j - i) <= 1:
                continue
        return None

    # left: the system line near the old end, else the first stretch of lines
    i0 = system_line(i_old0 - int(2 * s), i_old0 + int(2 * s), 1)
    p.left_line = i0 is not None
    if i0 is None:
        cand = good[(good >= i_old0 - int(3 * s)) & (good <= i_old0 + int(3 * s))]
        i0 = int(cand[0]) - k // 2 if len(cand) else i_old0
        i0 = max(0, i0)
    # right: the lines may go on, faint or broken, past the old end; an end bar line closes them
    cand = good[(good >= i_old1 - int(s)) & (good <= i_old1 + int(6 * s))]
    i1 = max(i_old1, int(cand[-1]) + k // 2) if len(cand) else i_old1
    i1 = min(i1, n - 1)
    e = system_line(i1 - int(2 * s), i1 + reach + 1, -1)
    f = faint_end(max(i1, e if e is not None else i1), 1)  # the lines can go on past a full column (a stem)
    if f is not None:
        e = f
    p.right_line = e is not None
    if e is not None:
        i1 = e
    if not p.left_line:
        f = faint_end(i0, -1)
        if f is not None:
            i0, p.left_line = f, True
    if not p.left_line:
        # no system line (a scan cut at the left): the lines go on to the left through the clef (ink on 3 of the 5
        # lines, gaps of a pixel or two bridged), at most OPEN_LEFT_SS
        lo = max(0, i0 - int(OPEN_LEFT_SS * s))
        i = i0
        while i - 1 >= lo and (lines_hit[i - 1] >= 3 or (i - 3 >= lo and lines_hit[i - 3:i - 1].max() >= 3)):
            i -= 1
        i0 = i
    p.x0 = float(b.xs[i0])
    p.x1 = float(b.xs[min(i1, n - 1)] + 1)


def line_continuity(ink_t: np.ndarray, p: Pentagrama) -> float:
    """The median over the five lines of the share of columns from ``p.x0`` to ``p.x1`` with ink within a pixel of the
    line (1.0 for printed lines, also faint ones in light ink; about 0.75 for the baselines of a text)."""
    w, h = ink_t.shape
    xs = np.arange(max(0, int(p.x0)), min(w, int(p.x1)))
    if not len(xs):
        return 0.0
    shares = []
    for k in range(5):
        y = np.interp(xs + 0.5, p.xs, p.ys[k]).astype(int)
        hit = np.zeros(len(xs), dtype=bool)
        for dy in (-1, 0, 1):
            hit |= ink_t[xs, np.clip(y + dy, 0, h - 1)]
        shares.append(float(hit.mean()))
    return float(np.median(shares))


HATCH_CONT = 0.88  # lines with less continuity than this
HATCH_OUTER = 0.28  # and this share of ink at one and two staff spaces above and below are hatching
HATCH_OUTER_LOW = 0.2  # (or this share when the comb saw less than HATCH_SEEN of its lines)
HATCH_SEEN = 0.5


def _share_at(ink_t: np.ndarray, p: Pentagrama, line: float) -> float:
    w, h = ink_t.shape
    xs = np.arange(max(0, int(p.x0)), min(w, int(p.x1)))
    if not len(xs):
        return 0.0
    y = np.asarray(p.y(line, xs + 0.5)).astype(int)
    hit = np.zeros(len(xs), dtype=bool)
    for dy in (-1, 0, 1):
        hit |= ink_t[xs, np.clip(y + dy, 0, h - 1)]
    return float(hit.mean())


def hatching(ink_t: np.ndarray, p: Pentagrama) -> bool:
    """The engraved hatching of a title page or a frame: even parallel lines that the comb takes for five, broken
    (continuity under ``HATCH_CONT``) and going on at the same gap over and under the five: ink at the places of lines
    -2, -1, 5 and 6 in at least ``HATCH_OUTER`` of the columns each (a pentagrama has ledger lines there only now and
    then)."""
    if line_continuity(ink_t, p) >= HATCH_CONT:
        return False
    outer = min(_share_at(ink_t, p, k) for k in (-2, -1, 5, 6))
    return outer >= HATCH_OUTER or (p.seen < HATCH_SEEN and outer >= HATCH_OUTER_LOW)

