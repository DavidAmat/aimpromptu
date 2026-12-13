# Copied from aitu-backend/ocr/aitu_ocr/segment/bars.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Bar lines of a línea, their kind, and the compases between them.

1. **Clean strokes** (``is_bar``): a stroke of ``strokes.py`` not wider than a thick bar, with no head or beam at its
   ends, whose ends are on lines: from the top line it goes up by little (``LOOSE_SS``: a bar line broken in the gap,
   or dotted) or up to the top line of a pentagrama above, from the bottom line down by little or down to the bottom
   line of a pentagrama below. A stem ends at a head or a beam; a clef goes far past the lines.
2. **Bar lines** (``line_bars``): a stroke of the upper hand and one of the lower hand at the same x (the slant of the
   page allowed), with both outer ends clean (at most ``OUTER_SS`` past the outer lines, no head) and one inner end
   with no head; or one line through the gap from the top line of the upper hand to the bottom line of the lower one
   (heads may sit close to its ends then), also with a short break in the gap (``NEAR_GAP_SS``, or ``BREAK_SS`` when
   both parts end free: a word or a dynamic sits there) and no heads along it; or a line of one hand that crosses
   the gap to the other one (or stops within ``NEAR_GAP_SS`` of it where the other has ink at its x), faint there.
   A pair that is not one line through the gap must also stand alone in one hand (the left arc of a C time signature
   is part of a wider glyph in both). A línea of one pentagrama takes its clean strokes.
3. **Groups and kinds.** Bar lines closer than ``GROUP_SS`` make one group. Thin and thick strokes (thick: wider than
   ``THICK_SS``, or than ``THICK_RATIO`` times the usual bar line of the línea, or ``GROUP_RATIO`` times the narrowest
   of its group) and the repeat dots (two dots in the two middle spaces, within ``DOTS_SS`` of the group, in every
   hand, or in one hand when the group has a thick stroke) give the kind: ``normal`` (one thin), ``double`` (two thin,
   or thick + thin without dots), ``final`` (thin + thick, thick + thick, one thick), ``repeat-end`` (dots on the
   left), ``repeat-start`` (dots on the right), ``repeat-both`` (dots on both sides).
4. **Compases.** The línea starts at the left end of its hand pentagramas (a bar line there, or the system line found
   by ``strokes.refine_ends``, is the start line, kind ``start``; with no line there, ``none``; a stroke at the cut
   left edge of a scan is no line, and a stroke well inside the context zone is part of a time signature). A bar line in the
   context zone, just after it, with nothing between the zone and it, or a repeat or double bar line with no note (filled head or stem, ``_has_note``) between the clef
   and it (``FIRST_HEADLESS_SS``), is the left bar line of the first compás (a repeat after the armadura). A compás narrower than ``MIN_COMPAS_SS`` is not one: its two bar lines are one group. When the
   last bar line is not at the right end of the línea, the last compás goes on to the end with right kind ``none`` and
   continues on the next línea, unless what is left is narrower than ``OPEN_MIN_SS``, or narrower than
   ``COURTESY_SS`` (``COURTESY_DOUBLE_SS`` after a double bar line: naturals and a new armadura) with no note in it
   (a big filled head or a stem, ``_has_note``): the courtesy armadura, time signature or clef of
   the next línea, which belongs to no compás. The same holds for a last compás closed by the end bar line.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from aitu_backend.ocr.core.segment.lineas import MATCH_SS, _ends_on_staff
from aitu_backend.ocr.core.segment.staffs import Pentagrama
from aitu_backend.ocr.core.segment.strokes import CUT_EDGE_PX, CUT_EDGE_SS, Stroke, band

__all__ = ["BarGroup", "CompasPx", "compases", "is_bar", "line_bars"]

MAX_BAR_SS = 1.3
INNER_FAR_SS = 4.5  # an inner end this far from its pentagrama is in the gap: what it touches is no head of its own
APART_BESIDE_MAX = 0.45  # two strokes not joined through the gap: the sum of their shares of ink beside stays under this
BESIDE_MAX = 0.35  # a line through both hands with ink beside it on this share of the rows in both is a chord stem
OUTER_SS = 0.7  # the outer end of a bar line (over the top line of the upper hand, under the bottom line of the lower) stops this close to it, or on another pentagrama
LOOSE_SS = 2.0  # a bar line may go on past its pentagrama by this much (broken or dotted through the gap)
END_SS = 0.45
GROUP_MIN_SS = 0.33  # and at least this wide
GROUP_RATIO = 1.7  # in a group, a stroke this many times wider than the narrowest is thick
THICK_RATIO = 1.8  # and wider than this times the median bar stroke of the línea
THICK_SS = 0.3  # a stroke wider than this (staff spaces, plus one pixel) is a thick bar
GROUP_SS = 1.1  # bar strokes closer than this (gap between them) make one group
START_SS = 1.6
END_LINE_SS = 1.2
MIN_COMPAS_SS = 1.6
COURTESY_SS = 10.0  # an open end this narrow with no note head holds the courtesy signs of the next línea
COURTESY_DOUBLE_SS = 18.0  # after a double bar line: naturals and the new armadura (and a time signature)
IN_CONTEXT_SS = 0.3  # a stroke that ends this far inside the context zone is no bar line
DEEP_SS = 2.0  # a line of one hand this deep in the other one is a bar line
NEAR_BESIDE_MAX = 0.2  # and no more heads along it than this (see ``_beside``)
NEAR_GAP_SS = 1.5  # a line of one hand that stops this close to the other hand
BREAK_SS = 3.0  # a bar line broken in the gap (a word there) over this much, when both parts end free
COLUMN_SHARE = 0.6  # where the other hand has ink at its x over this share of its rows
HEAD_BOX_SS = (0.95, 0.6)  # a filled head holds a box this big (width, height); alteraciones and digits do not
OPEN_MIN_SS = 4.0  # an open last compás narrower than this is the courtesy signs after the end bar line
DOTS_SS = 1.0  # repeat dots stand this close to the bar line
DOT_MAX_SS = 0.7
CLEF_SKIP_SS = 4.2  # the clef (bold, it can hold a box of a head) is left out of that look
STEM_SS = 3.3
BIG_HEAD_SS = (1.05, 0.75)  # a head for sure (blurred alteraciones of small scans can hold the smaller box)
CHANGE_SS = 6.0  # a change of armadura or time after a double bar line is at most this wide
FIRST_HEADLESS_SS = 16.0  # a first compás this narrow with no filled head holds only clefs and armadura
AFTER_CONTEXT_SS = 2.0  # a bar line this close after the context zone opens the first compás


@dataclass
class BarGroup:
    strokes: list[Stroke]
    kind: str = "normal"
    dots_left: bool = False
    dots_right: bool = False
    joined: bool = False  # drawn through the gap between the hands
    hands: list[list[float]] = field(default_factory=list)  # per hand: [left edge, right edge] of its own strokes

    @property
    def x0(self) -> float:
        return min(s.x0 for s in self.strokes)

    @property
    def x1(self) -> float:
        return max(s.x1 for s in self.strokes)

    @property
    def x(self) -> float:
        return 0.5 * (self.x0 + self.x1)


@dataclass
class CompasPx:
    x0: float
    x1: float
    left: BarGroup | None  # None: the start of the línea without a line
    right: BarGroup | None  # None: the línea ends without a bar line
    left_kind: str = "normal"
    right_kind: str = "normal"
    cont_prev: bool = False
    cont_next: bool = False
    flags: list[str] = field(default_factory=list)


def is_bar(st: Stroke, p: Pentagrama, staffs: list[Pentagrama], loose: float = LOOSE_SS) -> bool:
    """A clean stroke: no head at either end; each end on a line, or at most ``loose`` staff spaces past it."""
    s = p.space
    if st.width > MAX_BAR_SS * s or st.head_top or st.head_bottom:
        return False
    up_ok = st.up <= loose * s or _ends_on_staff(st.top_y - st.up, st.x, staffs, 0, s)
    down_ok = st.down <= loose * s or _ends_on_staff(st.bottom_y + st.down, st.x, staffs, 4, s)
    return up_ok and down_ok


def _end_ok(st: Stroke, p: Pentagrama, staffs: list[Pentagrama], top: bool, loose: float) -> bool:
    s = p.space
    if top:
        return not st.head_top and (st.up <= loose * s or _ends_on_staff(st.top_y - st.up, st.x, staffs, 0, s))
    return not st.head_bottom and (st.down <= loose * s or _ends_on_staff(st.bottom_y + st.down, st.x, staffs, 4, s))


def _beside(ink_t: np.ndarray, p: Pentagrama, st: Stroke, near: list[Stroke] = ()) -> float:
    """Share of the rows of ``p`` off its lines with ink right beside the stroke (2 and 3 pixels left or right): the
    heads of a chord along a stem; a bar line has paper beside it, but where a slur or a beam crosses it."""
    w, h = ink_t.shape
    r0, r1 = int(st.top_y), int(np.ceil(st.bottom_y))
    rows = np.arange(max(0, r0), min(h, r1))
    if not len(rows):
        return 0.0
    lines = np.array([np.interp(st.x, p.xs, p.ys[k]) for k in range(5)])
    rows = rows[np.min(np.abs(rows[:, None] + 0.5 - lines[None, :]), axis=1) > p.thickness / 2 + 1.0]
    c0, c1 = int(st.x0), int(np.ceil(st.x1))
    def side(cols: np.ndarray) -> np.ndarray:
        if not cols.shape[0]:
            return np.zeros(len(rows), bool)
        part = cols[:, rows]
        part = part[part.mean(axis=1) < 0.85]  # a column of the other stroke of a double bar is no head
        return part.any(axis=0) if part.shape[0] else np.zeros(len(rows), bool)

    if any(o is not st and min(abs(o.x0 - st.x1), abs(st.x0 - o.x1)) < 0.8 * p.space for o in near):
        return 0.0  # the other line of a double or final bar line stands beside it
    left = side(ink_t[max(0, c0 - 3):max(0, c0 - 1)])  # the next column can be the line itself (a slant)
    right = side(ink_t[min(w, c1 + 1):min(w, c1 + 3)])
    return float((left | right).mean()) if len(rows) else 0.0


def _glyph_width(ink_t: np.ndarray, p: Pentagrama, st: Stroke) -> float:
    """Width (px) of the run of columns with ink off the five lines, between the outer lines, that holds the stroke. A
    bar line stands alone; the left arc of a C (time signature) or a stem with heads is part of a wider glyph."""
    s = p.space
    b = band(ink_t, p, int(st.x0 - 1.5 * s), int(np.ceil(st.x1 + 1.5 * s)), 0.0, 0.0)
    if not len(b.xs):
        return 0.0
    img = (b.img & ~b.line_mask)[:, max(0, b.top):b.bottom + 1]  # not out of the lines: a low note often follows a bar
    cols = img.sum(axis=1) >= max(2, 0.1 * s)
    c = int(np.clip(round(st.x - b.xs[0] - 0.5), 0, len(cols) - 1))
    if not cols[c]:
        return st.width
    a = c
    while a > 0 and cols[a - 1]:
        a -= 1
    e = c
    while e < len(cols) - 1 and cols[e + 1]:
        e += 1
    return float(e - a + 1)


def line_bars(ink_t: np.ndarray, mains: list[Pentagrama], strokes: list[list[Stroke]], staffs: list[Pentagrama], tilt: float
              ) -> list[tuple[Stroke, ...]]:
    """Bar lines of a línea: tuples of one stroke per hand pentagrama, at the same x. A línea of one pentagrama takes
    its clean strokes. For two hands, both outer ends (the top of the upper stroke, the bottom of the lower one) must
    be clean, and one inner end at least must have no head (a bar line broken in the gap may stop anywhere, and touch a
    dynamic or a fingering there). Two strokes that are one line through the gap need one clean outer end only (a
    head can sit close to the other end). A stroke of one hand alone counts when it goes through the gap to the other hand with no
    head at its far end (the bar line is faint or broken in the other hand)."""
    if len(mains) == 1:
        m = mains[0]
        return [(st,) for st in strokes[0] if is_bar(st, m, staffs) and _glyph_width(ink_t, m, st) - st.width <= 0.6 * m.space]
    u, l = mains[0], mains[1]
    s = 0.5 * (u.space + l.space)
    cand_u = [a for a in strokes[0] if a.width <= MAX_BAR_SS * s]
    cand_l = [b for b in strokes[1] if b.width <= MAX_BAR_SS * s]
    out = []
    used: set[int] = set()
    for a in cand_u:
        g = l.y(0, a.x) - u.y(4, a.x)
        best, best_d = None, MATCH_SS * s + 1
        for k, b in enumerate(cand_l):
            d = abs(b.x - a.x + tilt * (g + 4 * s))
            if k not in used and d <= best_d:
                best, best_d = k, d
        if best is None:
            continue
        b = cand_l[best]
        top_ok, bot_ok = _end_ok(a, u, staffs, True, OUTER_SS), _end_ok(b, l, staffs, False, OUTER_SS)
        through = a.down >= g - END_SS * s and b.up >= g - END_SS * s
        # or nearly: the two parts leave a short break in the gap where a dynamic or a word sits on the line (and no
        # head sits along either part: two stems of chords at one x)
        if not through and (a.down + b.up >= g - NEAR_GAP_SS * s or (
                a.down + b.up >= g - BREAK_SS * s and not a.head_bottom and not b.head_top)):
            through = max(_beside(ink_t, u, a, cand_u), _beside(ink_t, l, b, cand_l)) < NEAR_BESIDE_MAX
        # a line from the top line of the upper hand to the bottom line of the lower one: a bar line, also when heads
        # sit close to both ends (no stem spans two pentagramas and the gap and stops on both outer lines)
        if through and _beside(ink_t, u, a, cand_u) >= BESIDE_MAX and _beside(ink_t, l, b, cand_l) >= BESIDE_MAX:
            through = False  # the stem of a chord written over both hands: heads all along it
        exact = through and a.up <= END_SS * s and b.down <= END_SS * s
        # an inner end far into the gap that touches something touches a dynamic or a text, not the head of its stem
        inner_free = (not a.head_bottom or a.down > INNER_FAR_SS * s) or (not b.head_top or b.up > INNER_FAR_SS * s)
        # two strokes in each hand alone at one x: stems of notes of both hands, when heads (also hollow ones) sit beside
        apart_ok = top_ok and bot_ok and inner_free and (
            _beside(ink_t, u, a, cand_u) + _beside(ink_t, l, b, cand_l) < APART_BESIDE_MAX)
        if exact or (through and (top_ok or bot_ok)) or apart_ok:
            used.add(best)
            out.append((a, b))
    cand_u = [a for a in cand_u if _end_ok(a, u, staffs, True, OUTER_SS)]
    cand_l = [b for b in cand_l if _end_ok(b, l, staffs, False, OUTER_SS)]
    # a line seen in one hand only, that goes through the gap to the other hand (its part there is faint or broken), or
    # stops short of it where the other hand has ink at the same x over most of its height (a text over its top line)
    taken = [t[0].x for t in out]
    for st, inner, other, top in ([(b, b.up, u, False) for b in cand_l] + [(a, a.down, l, True) for a in cand_u]):
        g = l.y(0, st.x) - u.y(4, st.x)
        far_head = st.head_top if not top else st.head_bottom
        reach = inner >= g - END_SS * s or (inner >= g - NEAR_GAP_SS * s and _column(ink_t, other, st) >= COLUMN_SHARE)
        if (reach and not far_head and st.width <= MAX_BAR_SS * s and all(abs(x - st.x) > s for x in taken)
                and (inner >= g + DEEP_SS * s or _beside(ink_t, u if top else l, st) < NEAR_BESIDE_MAX)):
            taken.append(st.x)
            out.append((st, st))
    # a bar line stands alone in one hand at least (a C of a time signature is a wide glyph in both); a line drawn
    # through the gap is a bar line even when notes, slurs and alteraciones crowd it
    def through_gap(t: tuple[Stroke, ...]) -> bool:
        g = l.y(0, t[0].x) - u.y(4, t[0].x)
        if t[0] is t[1]:
            return True  # a line of one hand that goes deep into the other one (see above)
        return t[0].down >= g - END_SS * s and t[1].up >= g - END_SS * s

    return [t for t in out if through_gap(t) or min(_glyph_width(ink_t, m, st) - st.width for m, st in zip(mains, t)) <= 0.6 * s]


def _column(ink_t: np.ndarray, p: Pentagrama, st: Stroke) -> float:
    """Share of the rows of ``p`` (top line to bottom line) with ink at the columns of the stroke ``st`` (one pixel
    more on each side)."""
    w, h = ink_t.shape
    y0, y1 = int(p.y(0, st.x)), int(np.ceil(p.y(4, st.x))) + 1
    c0, c1 = max(0, int(st.x0) - 1), min(w, int(np.ceil(st.x1)) + 1)
    if y1 <= y0 or c1 <= c0:
        return 0.0
    return float(ink_t[c0:c1, max(0, y0):min(h, y1)].any(axis=0).mean())


def _dots(ink_t: np.ndarray, p: Pentagrama, edge: float, side: int) -> bool:
    """Repeat dots of ``p`` beside a bar line group whose edge is at ``edge`` (``side`` -1: to its left, +1: to its
    right): in the second and the third space, a small blob (at most ``DOT_MAX_SS`` wide and tall) starts within
    ``DOTS_SS`` of the edge, and the first and the fourth spaces have paper over the same columns (a head, a staccato
    dot of one note or an alteración is bigger, alone, or reaches the outer spaces)."""
    s = p.space
    lo, hi = (edge - 1.8 * s, edge) if side < 0 else (edge, edge + 1.8 * s)
    b = band(ink_t, p, int(lo), int(np.ceil(hi)), 0.0, 0.0)
    if len(b.xs) < 3:
        return False
    img = b.img & ~b.line_mask
    if side < 0:
        img = img[::-1]  # columns counted from the edge
    cols_hit = []
    for centre in (1.5, 2.5):
        r0, r1 = int(b.top + (centre - 0.5) * s), int(np.ceil(b.top + (centre + 0.5) * s))
        win = img[:, max(0, r0):max(0, r1)]
        cols = win.any(axis=1)
        idx = np.flatnonzero(cols)
        if not len(idx) or idx[0] > DOTS_SS * s:
            return False
        a = int(idx[0])
        e = a
        while e + 1 < len(cols) and cols[e + 1]:
            e += 1
        if e - a + 1 > DOT_MAX_SS * s:
            return False
        rows = np.flatnonzero(win[a:e + 1].any(axis=0))
        if rows[-1] - rows[0] + 1 > DOT_MAX_SS * s or (win[a:e + 1].sum() < 0.06 * s * s):
            return False
        cols_hit.append((a, e))
    a = min(c[0] for c in cols_hit)
    e = max(c[1] for c in cols_hit)
    if abs(cols_hit[0][0] - cols_hit[1][0]) > 0.3 * s:
        return False  # the two dots stand one over the other
    for centre in (0.5, 3.5):
        r0, r1 = int(b.top + (centre - 0.3) * s), int(np.ceil(b.top + (centre + 0.3) * s))
        if img[a:e + 1, max(0, r0):max(0, r1)].any():
            return False
    return True


def _empty(ink_t: np.ndarray, p: Pentagrama, xa: float, xb: float) -> bool:
    """No glyph between ``xa`` and ``xb`` (px) in the rows of ``p`` and one staff space around: at most a few columns
    with ink off the lines."""
    s = p.space
    if xb - xa < 1:
        return True
    b = band(ink_t, p, int(xa), int(np.ceil(xb)), 1.0 * s, 1.0 * s)
    if not len(b.xs):
        return True
    cols = (b.img & ~b.line_mask).sum(axis=1) >= 2
    return int(cols.sum()) <= 0.3 * s


def _has_head(ink_t: np.ndarray, p: Pentagrama, xa: float, xb: float, out_ss: float = 3.0,
              box: tuple[float, float] = HEAD_BOX_SS) -> bool:
    """A filled note head (or a beam) between ``xa`` and ``xb``: ink that survives an erosion by a box of
    ``HEAD_BOX_SS`` staff spaces (the strokes of alteraciones, time signatures and clefs are thinner)."""
    import cv2

    s = p.space
    if xb - xa < 2:
        return False
    b = band(ink_t, p, int(xa), int(np.ceil(xb)), out_ss * s, out_ss * s)
    if not len(b.xs):
        return False
    kw, kh = max(2, int(round(box[0] * s))), max(2, int(round(box[1] * s)))
    eroded = cv2.erode(b.img.astype(np.uint8), np.ones((kw, kh), np.uint8))  # band image is (x, y)
    return bool(eroded.any())


def _has_note(ink_t: np.ndarray, p: Pentagrama, xa: float, xb: float, box: tuple[float, float] = HEAD_BOX_SS,
              out_ss: float = 3.0, stem_ss: float = STEM_SS) -> bool:
    """A filled head (``_has_head``) or a stem (a vertical run of ink of ``STEM_SS``, lines included: the strokes of
    alteraciones and the digits of a time signature are shorter) between ``xa`` and ``xb``."""
    s = p.space
    if xb - xa < 2:
        return False
    if _has_head(ink_t, p, xa, xb, out_ss, box):
        return True
    b = band(ink_t, p, int(xa), int(np.ceil(xb)), 4.5 * s, 4.5 * s)
    if not len(b.xs):
        return False
    col = b.img.astype(np.int8)
    d = np.diff(np.c_[np.zeros((len(col), 1), np.int8), col, np.zeros((len(col), 1), np.int8)], axis=1)
    st, en = np.nonzero(d == 1), np.nonzero(d == -1)
    return bool(len(st[1]) and (en[1] - st[1]).max() >= stem_ss * s)


def _kind(g: BarGroup, s: float, thin: float = 0.0) -> str:
    """The kind of a group; ``thin``: the usual width of a bar line of the línea (a print with heavy bar lines).
    Inside a group of two or more strokes, a stroke ``GROUP_RATIO`` times wider than the narrowest is thick too."""
    widths = [st.width for st in g.strokes]
    narrow = min(widths)
    thick = [w > max(THICK_SS * s + 1, THICK_RATIO * thin) or (len(widths) > 1 and w >= max(GROUP_RATIO * narrow, GROUP_MIN_SS * s))
             for w in widths]
    if g.dots_left and g.dots_right:
        return "repeat-both"
    if g.dots_left:
        return "repeat-end"
    if g.dots_right:
        return "repeat-start"
    if len(thick) == 1:
        return "final" if thick[0] else "normal"
    if thick[-1]:
        return "final"  # thin + thick, or thick + thick (Mozart concertos)
    return "double"


def compases(ink_t: np.ndarray, mains: list[Pentagrama], line: list[tuple[Stroke, ...]], ctx_end: float,
             x_start: float, x_end: float, start_line: bool = False) -> list[CompasPx]:
    """The compases of a línea from its bar lines (see the module text)."""
    s = float(np.median([p.space for p in mains]))
    cut = max(CUT_EDGE_PX, CUT_EDGE_SS * s)  # a dark band at the cut left edge of a scan is no system line
    items = sorted((t for t in line if min(e.x0 for e in t) > cut), key=lambda t: t[0].x)
    groups: list[BarGroup] = []
    for t in items:
        # one stroke for the bar line: the narrower of its strokes (a beam end can widen one), ends of the outer ones
        nar = min(t, key=lambda x: x.width)
        st = Stroke(nar.x0, nar.x1, t[0].up, t[-1].down, t[0].top_y, t[-1].bottom_y, False, False, nar.cover)
        joined = len(t) > 1 and t[0].down >= (mains[1].y(0, t[0].x) - mains[0].y(4, t[0].x)) - END_SS * s
        if groups and st.x0 - groups[-1].x1 <= GROUP_SS * s:
            groups[-1].strokes.append(st)
            groups[-1].joined |= joined
            for h, e in zip(groups[-1].hands, t):
                h[0], h[1] = min(h[0], e.x0), max(h[1], e.x1)
        else:
            groups.append(BarGroup([st], joined=joined, hands=[[e.x0, e.x1] for e in t]))
    widths = [st.width for g in groups for st in g.strokes]
    thin = float(np.median(widths)) if widths else 0.0
    for g in groups:
        hands = g.hands if len(g.hands) == len(mains) else [[g.x0, g.x1]] * len(mains)
        # dots in every hand; in one hand is enough when the group has a thick stroke (a repeat sign has one)
        heavy = len(g.strokes) > 1 and max(st.width for st in g.strokes) >= GROUP_RATIO * min(st.width for st in g.strokes)
        test = any if heavy else all  # (lazy: a plain bar line stops at the first hand without dots)
        g.dots_left = test(_dots(ink_t, p, h[0] - 1, -1) for p, h in zip(mains, hands))
        g.dots_right = test(_dots(ink_t, p, h[1] + 1, 1) for p, h in zip(mains, hands))
        g.kind = _kind(g, s, thin)

    start: BarGroup | None = None
    body = []
    for g in groups:
        if g.x <= x_start + START_SS * s and start is None:
            start = g
        elif g.x <= x_start + START_SS * s:
            start.strokes.extend(g.strokes)
        elif g.x1 <= ctx_end - IN_CONTEXT_SS * s:
            continue  # a stroke well inside the context zone is part of a clef or a time signature (6 over 8)
        else:
            body.append(g)
    # a bar line in or just after the context zone opens the first compás (a repeat after the armadura)
    first_left = start
    first_kind = "start" if start is not None or start_line else "none"
    if body and (body[0].x0 <= ctx_end + AFTER_CONTEXT_SS * s
                 or all(_empty(ink_t, p, ctx_end, body[0].x0 - 0.2 * s) for p in mains)
                 or (body[0].kind != "normal" and body[0].x0 - x_start < FIRST_HEADLESS_SS * s
                     and not any(_has_note(ink_t, p, x_start + CLEF_SKIP_SS * s, body[0].x0 - 0.2 * s) for p in mains))):
        first_left = body.pop(0)
        first_kind = first_left.kind
    # a compás too narrow to hold anything: its bar lines are one group
    merged: list[BarGroup] = []
    for g in body:
        prev_x = merged[-1].x1 if merged else (first_left.x1 if first_left is not None else x_start)
        if g.x0 - prev_x < MIN_COMPAS_SS * s and merged:
            merged[-1].strokes.extend(g.strokes)
            merged[-1].dots_right = g.dots_right
            merged[-1].kind = _kind(merged[-1], s, thin)
        else:
            merged.append(g)
    body = merged
    # after a double bar line, a short stretch with no note holds a change of armadura or time signature: a stroke
    # there (the line of a C barred, a natural) is no bar line
    kept: list[BarGroup] = []
    for k, g in enumerate(body):
        prev = kept[-1] if kept else None
        if (prev is not None and prev.kind in ("double", "final", "repeat-end") and k < len(body) - 1
                and g.x0 - prev.x1 < CHANGE_SS * s
                and not any(_has_note(ink_t, p, prev.x1 + 0.3 * s, g.x0 - 1.2 * s, BIG_HEAD_SS, 1.0) for p in mains)):
            continue
        kept.append(g)
    body = kept
    end = None
    if body and body[-1].x1 >= x_end - END_LINE_SS * s:
        end = body.pop()
    out: list[CompasPx] = []
    left, left_kind = first_left, first_kind
    left_x = first_left.x if first_left is not None else x_start
    for g in body + ([end] if end is not None else []):
        out.append(CompasPx(left_x, g.x, left, g, left_kind, g.kind))
        left, left_kind, left_x = g, g.kind, g.x
    if end is None:
        wide = x_end - left_x
        # after a double bar line a change of armadura can be long (naturals, then the new signs)
        reach = COURTESY_DOUBLE_SS if left_kind in ("double", "final", "repeat-end") else COURTESY_SS
        courtesy = bool(out) and (wide < OPEN_MIN_SS * s or (
            wide < reach * s and not any(_has_note(ink_t, p, (left.x1 if left else left_x) + 0.3 * s, x_end, BIG_HEAD_SS)
                                         for p in mains)))
        if not courtesy:  # else: the signs after the last bar line (a new armadura or time) are no compás
            out.append(CompasPx(left_x, x_end, left, None, left_kind, "none", cont_next=True))
    # a last compás closed by the end bar line that only holds the courtesy signs (no head) is no compás
    if end is not None and len(out) >= 2:
        last = out[-1]
        wide = last.x1 - last.x0
        after_double = last.left_kind in ("double", "final", "repeat-end")
        narrow = wide < OPEN_MIN_SS * s or (after_double and wide < COURTESY_SS * s)
        if (after_double and wide < OPEN_MIN_SS * s) or (
                narrow and not any(_has_note(ink_t, p, last.x0 + 0.3 * s, last.x1 - 0.3 * s, BIG_HEAD_SS) for p in mains)):
            out.pop()
    if out and first_left is None and not start_line:
        out[0].left_kind = "none"
    return out
