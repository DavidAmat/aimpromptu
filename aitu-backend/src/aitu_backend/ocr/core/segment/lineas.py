# Copied from aitu-backend/ocr/aitu_ocr/segment/lineas.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Pentagramas -> líneas: which pentagramas print one system, and which two of them are the hands.

**Joins of two neighbour pentagramas** (one above the other, overlapping in x). Measured on the strokes of
``strokes.py`` and on the ink of the gap between the two:

* *system line*: a stroke at the left end of both that goes from one to the other through the gap. Its ends must be
  on the outer lines of pentagramas (a black edge of a scan goes on past them, Rachmaninoff concerto 3);
* *bars*: strokes in the body that go through the gap (bar lines drawn through both pentagramas);
* *brace*: ink left of the pentagramas over most rows of the gap (a brace or a square bracket);
* *dotted*: bar lines of the two pentagramas at the same x with some ink in the gap between them, but not a full
  line (Op. 2 joins its third pentagrama with dotted bar lines);
* *aligned*: bar lines (clean strokes, see ``bars.is_bar``) of the two at the same x.

**Groups.** Normal pentagramas joined by a system line, a brace or bars (two at least) are one system. Two free
neighbours are paired by the gap of the page (07: the gap close to the median gap inside systems, and smaller than
their other gaps). A pentagrama left alone joins the system next to it when they are dotted or aligned (most of its
bar lines) and close. A small pentagrama (an ossia, ``staffs.py``) joins the system above or below whose bar lines join
it, else the nearest one it overlaps; a small pentagrama under the last system that nothing joins, or far from every
system, is a **footnote** (a written-out ornament, a music example) and belongs to no línea; so is a lone pentagrama
under every two-hand system of the page, narrower than ``FOOT_SHARE`` of them. Líneas whose x ranges do not overlap
stand in **columns** (an index of incipits) and are sorted column by column.

**Roles.** In a system of two normal pentagramas: upper and lower. Of three or more: the hands are the neighbour pair
joined most strongly (a brace, then bars through the gap, then the smallest gap); four pentagramas made of two braced
pairs (two pianos) give two líneas of the same system. Every other pentagrama of the system is an extra of its línea:
``ossia`` when it covers less than ``PARTIAL`` of the width, or is small and stands above the hands;
``other-instrument`` when it stands above the hands at normal size (the voice of a song); ``third`` when it stands
below them (Op. 2, pages 9 to 11, prints it small). A system of
one pentagrama is a línea with one pentagrama, role ``single``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from aitu_backend.ocr.core.segment.staffs import Pentagrama
from aitu_backend.ocr.core.segment.strokes import Stroke

__all__ = ["Join", "LineaPlan", "group"]

MATCH_SS = 0.6  # two strokes of neighbour pentagramas are one line when their x differ by less (plus the slant)
END_SS = 0.5  # a stroke ends on a line when it stops within this of it
BRACE_COVER = 0.75
SMALL_RATIO = 0.85  # a pentagrama with a smaller staff space than this share of the page's is small
PARTIAL = 0.6
ALIGNED_SHARE = 0.6
ATTACH_GAP = 1.6
FOOT_SHARE = 0.5  # a lone pentagrama under every two-hand system, shorter than this share of them, is a footnote
SMALL_REACH_SS = 16.0  # a small pentagrama joins a línea at most this far  # a lone pentagrama joins a system when its gap is at most this times the gap inside systems


@dataclass
class Join:
    gap: float  # px between the bottom line of the upper and the top line of the lower
    system_line: bool = False
    bars: int = 0  # strokes through the gap in the body
    brace: bool = False
    dotted: int = 0
    aligned: int = 0
    bars_upper: int = 0  # bar line candidates of each one (for the share of aligned ones)
    bars_lower: int = 0

    @property
    def strong(self) -> bool:
        return self.system_line or self.brace or self.bars >= 2

    def score(self) -> float:
        return 10 * self.brace + 2 * self.bars + 3 * self.system_line + 0.5 * self.dotted + 0.25 * self.aligned


@dataclass
class LineaPlan:
    staffs: list[int]  # pentagrama indexes of the línea, top to bottom
    roles: dict[int, str] = field(default_factory=dict)  # upper / lower / extra / single
    kinds: dict[int, str] = field(default_factory=dict)  # extra kind: ossia / third / other-instrument / unknown
    system: int = 0  # index of the system on the page (from 1)
    joined_by: str = ""  # how the system holds together: system-line, brace, bars, gap, dotted, aligned, single
    column: int = 0  # the column of the page (from 0; an index page prints its incipits in columns)

    @property
    def main(self) -> list[int]:
        return [i for i in self.staffs if self.roles.get(i) in ("upper", "lower", "single")]


def overlap(a: Pentagrama, b: Pentagrama) -> float:
    return min(a.x1, b.x1) - max(a.x0, b.x0)


def _tilt(staffs: list[Pentagrama]) -> float:
    """dy/dx of the lines of the page (the median of the pentagramas): a vertical line leans by -tilt."""
    t = [(p.y(2, p.x1) - p.y(2, p.x0)) / max(1.0, p.x1 - p.x0) for p in staffs if p.x1 - p.x0 > 10 * p.space]
    return float(np.median(t)) if t else 0.0


def _ends_on_staff(y_end: float, x: float, staffs: list[Pentagrama], line: int, space: float) -> bool:
    """A stroke end at ``y_end`` stops on an outer line of some pentagrama over x: the given line (0 top, 4 bottom)
    first, or the other one (a bar line drawn through the gap that stops on the next pentagrama)."""
    for q in staffs:
        if q.x0 - 2 * space <= x <= q.x1 + 2 * space and min(abs(q.y(line, x) - y_end), abs(q.y(4 - line, x) - y_end)) <= END_SS * space + q.thickness:
            return True
    return False


def through(a: Stroke, b: Stroke, gap_at: float, space: float) -> bool:
    """Stroke ``a`` of the upper pentagrama and ``b`` of the lower one are one line through the gap."""
    tol = END_SS * space
    return a.down >= gap_at - tol and b.up >= gap_at - tol


def measure_join(ink_t: np.ndarray, staffs: list[Pentagrama], i: int, j: int, strokes: list[list[Stroke]],
                 bars: list[list[Stroke]], tilt: float) -> Join:
    a, b = staffs[i], staffs[j]
    s = 0.5 * (a.space + b.space)
    xa, xb = max(a.x0, b.x0), min(a.x1, b.x1)
    xm = 0.5 * (xa + xb)
    gap = b.y(0, xm) - a.y(4, xm)
    jn = Join(gap=gap)
    start = xa
    for sa in strokes[i]:
        if not xa - 1.5 * s <= sa.x <= xb + 1.5 * s:
            continue
        g = b.y(0, sa.x) - a.y(4, sa.x)
        for sb in strokes[j]:
            if abs(sb.x - sa.x + tilt * (g + 4 * s)) > MATCH_SS * s + 1 or not through(sa, sb, g, s):
                continue
            top_ok = sa.up <= END_SS * s or _ends_on_staff(sa.top_y - sa.up, sa.x, staffs, 0, s)
            bot_ok = sb.down <= END_SS * s or _ends_on_staff(sb.bottom_y + sb.down, sb.x, staffs, 4, s)
            if not (top_ok and bot_ok):
                continue
            if abs(sa.x - start) <= 1.5 * s:
                jn.system_line = True
            else:
                jn.bars += 1
            break
    # brace: ink left of the start over most rows of the gap, the system line left out
    w, h = ink_t.shape
    c0, c1 = int(max(0, start - 3.5 * s)), int(max(0, start + 0.3 * s))
    y0, y1 = int(a.y(4, start)) + 2, int(b.y(0, start)) - 1
    if c1 > c0 and y1 > y0 + 2:
        win = ink_t[c0:c1, max(0, y0):min(h, y1)]
        line = win.mean(axis=1) >= 0.85
        line = line | np.r_[line[1:], False] | np.r_[False, line[:-1]]
        rows = win[~line].any(axis=0) if (~line).any() else np.zeros(win.shape[1], bool)
        jn.brace = bool(rows.mean() >= BRACE_COVER)
        if jn.brace:  # a brace ends near the outer lines; the black edge of a scan goes on far above and below
            cols = np.flatnonzero(win.any(axis=1)) + c0
            ya0, yb1 = int(a.y(0, start) - 3.0 * s), int(a.y(0, start) - 1.5 * s)
            yc0, yc1 = int(b.y(4, start) + 1.5 * s), int(b.y(4, start) + 3.0 * s)
            out_up = ink_t[cols][:, max(0, ya0):max(0, yb1)].any(axis=0).mean() if yb1 > max(0, ya0) else 0.0
            out_dn = ink_t[cols][:, min(h, yc0):min(h, yc1)].any(axis=0).mean() if min(h, yc1) > min(h, yc0) else 0.0
            if out_up > 0.8 and out_dn > 0.8:
                jn.brace = False
    # aligned and dotted bar lines
    jn.bars_upper = sum(1 for sa in bars[i] if xa - s <= sa.x <= xb + s)
    jn.bars_lower = sum(1 for sb in bars[j] if xa - s <= sb.x <= xb + s)
    for sa in bars[i]:
        g = b.y(0, sa.x) - a.y(4, sa.x)
        for sb in bars[j]:
            if abs(sb.x - sa.x + tilt * (g + 4 * s)) <= MATCH_SS * s + 1:
                jn.aligned += 1
                xi = int(0.5 * (sa.x + sb.x))
                ya, yb = int(a.y(4, sa.x)) + 2, int(b.y(0, sb.x)) - 1
                if yb > ya + 2:
                    col = ink_t[max(0, xi - 2):xi + 3, max(0, ya):min(h, yb)].any(axis=0).mean()
                    if 0.15 <= col < 0.85:
                        jn.dotted += 1
                break
    return jn


def group(ink_t: np.ndarray, staffs: list[Pentagrama], strokes: list[list[Stroke]], bars: list[list[Stroke]]
          ) -> tuple[list[LineaPlan], dict[tuple[int, int], Join]]:
    """The líneas of a page (sorted top to bottom, then left to right; a page in columns column by column) and the joins
    measured."""
    n = len(staffs)
    if not n:
        return [], {}
    space = float(np.median([p.space for p in staffs]))
    tilt = _tilt(staffs)
    small = [p.small or p.space < SMALL_RATIO * space for p in staffs]
    normal = [i for i in range(n) if not small[i]]

    # the next normal pentagrama down that overlaps in x
    below: dict[int, int] = {}
    for k, i in enumerate(normal):
        for j in normal[k + 1:]:
            if staffs[j].top > staffs[i].bottom and overlap(staffs[i], staffs[j]) > 0.3 * min(
                    staffs[i].x1 - staffs[i].x0, staffs[j].x1 - staffs[j].x0):
                below[i] = j
                break
    joins = {(i, j): measure_join(ink_t, staffs, i, j, strokes, bars, tilt) for i, j in below.items()}

    parent = {i: i for i in normal}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    how: dict[int, str] = {}

    def union(i: int, j: int, why: str) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri
            how[ri] = how.get(ri) or why

    for (i, j), jn in joins.items():
        if jn.strong:
            union(i, j, "brace" if jn.brace else "system-line" if jn.system_line else "bars")
    inner = [jn.gap for jn in joins.values() if jn.strong]
    ref = float(np.median(inner)) if inner else 0.0

    def size(i: int) -> int:
        r = find(i)
        return sum(1 for k in normal if find(k) == r)

    # two free neighbours: by the gap of the page
    above = {j: i for i, j in below.items()}
    for i, j in below.items():
        if size(i) > 1 or size(j) > 1:
            continue
        g = joins[(i, j)].gap
        after = joins[(j, below[j])].gap if j in below else np.inf
        before = joins[(above[i], i)].gap if i in above else np.inf
        if (ref and abs(g - ref) <= 0.35 * ref and g < 1.25 * min(after, before)) or (
                g < before and g < after and (not ref or g <= 2.5 * ref)):
            union(i, j, "gap")
    # a lone pentagrama joins its neighbour system when dotted or aligned bar lines say so
    for i in normal:
        if size(i) > 1:
            continue
        best, best_score = None, 0.0
        for key in ((above.get(i), i), (i, below.get(i))):
            if None in key:
                continue
            jn = joins[key]
            other = key[0] if key[1] == i else key[1]
            if size(other) < 2 or (ref and jn.gap > ATTACH_GAP * ref):
                continue
            mine = jn.bars_lower if key[1] == i else jn.bars_upper
            share = jn.aligned / max(1, mine)
            ok = jn.dotted >= 2 or (jn.aligned >= 2 and share >= ALIGNED_SHARE)
            sc = jn.dotted + share
            if ok and sc > best_score:
                best, best_score = other, sc
        if best is not None:
            union(best, i, "dotted")

    systems: dict[int, list[int]] = {}
    for i in normal:
        systems.setdefault(find(i), []).append(i)
    groups = sorted(systems.values(), key=lambda g: (staffs[g[0]].top, staffs[g[0]].x0))
    plans: list[LineaPlan] = []
    for sysno, g in enumerate(groups, 1):
        g = sorted(g, key=lambda i: staffs[i].top)
        why = how.get(find(g[0]), "single") if len(g) > 1 else "single"
        plans.extend(_roles(staffs, g, joins, sysno, why))
    footnotes: list[int] = []
    # small pentagramas join the línea above or below them that their bar lines join (dotted, aligned, through the
    # gap), else the nearest one
    for i in range(n):
        if not small[i]:
            continue
        p = staffs[i]
        cands = []
        for pl in plans:
            for k in pl.staffs:
                q = staffs[k]
                if overlap(p, q) <= 0:
                    continue
                d = q.top - p.bottom if q.top >= p.bottom else p.top - q.bottom
                if d > 0:
                    cands.append((d, pl, k))
        above_c = min((c for c in cands if staffs[c[2]].top < p.top), key=lambda c: c[0], default=None)
        below_c = min((c for c in cands if staffs[c[2]].top > p.top), key=lambda c: c[0], default=None)
        best, best_key, best_below = None, None, False
        for c in (above_c, below_c):
            if c is None or c[0] > SMALL_REACH_SS * space:
                continue
            d, pl, k = c
            jn = measure_join(ink_t, staffs, k, i, strokes, bars, tilt) if staffs[k].top < p.top else \
                measure_join(ink_t, staffs, i, k, strokes, bars, tilt)
            key = (10 * jn.strong + 2 * jn.dotted + jn.aligned, -d)
            if best_key is None or key > best_key:
                best, best_key, best_below = pl, key, staffs[k].top < p.top
        # a small pentagrama under a system that nothing joins to it (no line, no dotted or aligned bar line) and with
        # no system under it is a footnote (an ornament written out): it belongs to no línea
        if best is not None and best_below and best_key[0] == 0 and below_c is None:
            footnotes.append(i)
            continue
        if best is not None:
            best.staffs = sorted(best.staffs + [i], key=lambda k: staffs[k].top)
            best.roles[i] = "extra"
            wide = max(staffs[k].x1 - staffs[k].x0 for k in best.main)
            below_hands = p.top > max(staffs[k].top for k in best.main)
            best.kinds[i] = "third" if below_hands and p.x1 - p.x0 >= PARTIAL * wide else "ossia"
        elif plans:
            footnotes.append(i)  # far from every system: a music example in a footnote or the text
        else:
            plans.append(LineaPlan([i], {i: "single"}, {}, 0, "single"))
    # a lone short pentagrama under every system of a page of two-hand systems: a music example in a footnote
    width = lambda pl: max(staffs[k].x1 for k in pl.staffs) - min(staffs[k].x0 for k in pl.staffs)
    two = [pl for pl in plans if len(pl.main) >= 2]
    if len(two) >= 2 and plans:
        low = max(plans, key=lambda pl: staffs[pl.staffs[0]].top)
        if (len(low.staffs) == 1 and low not in two and width(low) < FOOT_SHARE * float(np.median([width(pl) for pl in two]))
                and staffs[low.staffs[0]].top > max(staffs[k].bottom for pl in two for k in pl.staffs)):
            plans.remove(low)
            footnotes.append(low.staffs[0])
    # columns: the x ranges of the líneas, merged where they overlap; more than one range is a page in columns (an
    # index of incipits), read column by column
    spans = sorted((min(staffs[k].x0 for k in pl.staffs), max(staffs[k].x1 for k in pl.staffs)) for pl in plans)
    cols: list[list[float]] = []
    for a, b in spans:
        if cols and a < cols[-1][1]:
            cols[-1][1] = max(cols[-1][1], b)
        else:
            cols.append([a, b])
    for pl in plans:
        x0 = min(staffs[k].x0 for k in pl.staffs)
        pl.column = max(c for c, (a, b) in enumerate(cols) if a <= x0 + 1e-6)
    plans.sort(key=lambda pl: (pl.column, staffs[pl.staffs[0]].top, staffs[pl.staffs[0]].x0))
    # number the systems again in page order (a lone small pentagrama got 0)
    seen: dict[int, int] = {}
    for pl in plans:
        key = pl.system if pl.system else -id(pl)
        if key not in seen:
            seen[key] = len(seen) + 1
        pl.system = seen[key]
    return plans, joins


def _roles(staffs: list[Pentagrama], g: list[int], joins: dict[tuple[int, int], Join], sysno: int, why: str
           ) -> list[LineaPlan]:
    """The líneas of one system of normal pentagramas ``g`` (top to bottom)."""
    if len(g) == 1:
        return [LineaPlan(g, {g[0]: "single"}, {}, sysno, why)]
    width = max(staffs[i].x1 - staffs[i].x0 for i in g)
    full = [i for i in g if staffs[i].x1 - staffs[i].x0 >= PARTIAL * width]
    partial = [i for i in g if i not in full]
    pairs = [(a, b) for a, b in zip(full, full[1:]) if (a, b) in joins]
    if len(full) == 1 or not pairs:
        heads = [LineaPlan([full[0]], {full[0]: "single"}, {}, sysno, why)] if full else []
        for i in full[1:]:
            heads.append(LineaPlan([i], {i: "single"}, {}, sysno, why))
    elif len(full) == 2:
        heads = [LineaPlan(list(full), {full[0]: "upper", full[1]: "lower"}, {}, sysno, why)]
    else:
        # the hands: braced pairs first; two braced pairs that do not share a pentagrama are two pianos
        braced = [pr for pr in pairs if joins[pr].brace]
        chosen: list[tuple[int, int]] = []
        for pr in sorted(braced, key=lambda pr: staffs[pr[0]].top):
            if not any(set(pr) & set(c) for c in chosen):
                chosen.append(pr)
        if not chosen:
            best = max(pairs, key=lambda pr: (joins[pr].score(), -joins[pr].gap))
            chosen = [best]
        heads = [LineaPlan(list(pr), {pr[0]: "upper", pr[1]: "lower"}, {}, sysno, why) for pr in chosen]
        for i in full:
            if any(i in h.staffs for h in heads):
                continue
            h = min(heads, key=lambda h: min(abs(staffs[i].top - staffs[k].top) for k in h.staffs))
            h.staffs = sorted(h.staffs + [i], key=lambda k: staffs[k].top)
            h.roles[i] = "extra"
            h.kinds[i] = "other-instrument" if staffs[i].top < staffs[h.main[0]].top else "third"
    for i in partial:
        if not heads:
            heads = [LineaPlan([i], {i: "single"}, {}, sysno, why)]
            continue
        h = min(heads, key=lambda h: min(abs(staffs[i].top - staffs[k].top) for k in h.staffs))
        h.staffs = sorted(h.staffs + [i], key=lambda k: staffs[k].top)
        h.roles[i] = "extra"
        h.kinds[i] = "third" if staffs[i].top > max(staffs[k].top for k in h.main) else "ossia"
    return heads
