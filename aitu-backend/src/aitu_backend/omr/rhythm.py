"""Time from the print (plan 02, phase 8): when each chord of a system starts.

Compases are not a target, but the bar is the only check of time the print gives, so everything happens inside one bar:

1. **Lines of music.** The chords of a pentagrama form one line of music, or two when stems up and stems down stand on one vertical line. This
   is no voice model: a line is only the list of chords whose lengths must follow each other. A beam between the pentagramas joins two lines.
2. **Bar length.** The length that most lines of the page add up to. The meter is not read.
3. **Tuplets.** A line that does not add up to the bar is repaired with the groups that can be tuplets: first the ones with a printed number, then
   the ones with an odd count. Many print no number (phase 7: 28 numbers for 45 groups), so the count of the notes decides the ratio. A long run
   that fills what is left of the bar gets the ratio that fills it (Chopin's groups of 20).
4. **Vertical lines.** The line that adds up with the most chords gives its times to its vertical lines. Every other line takes the time of a vertical
   line it stands on, also when its own lengths say otherwise: what is printed on one vertical line sounds together (user, 2026-11-03).
5. **Frames.** Time follows the print from left to right, across both hands (user, 2026-11-06). A bar whose times go against the order of its heads is read again as one row of frames, the
   vertical lines of the whole bar: a line of music can pass from one hand to the other, and the frames do not ask which hand plays them. See :func:`_frames`.
6. **Heads with no stem.** A head with no stem is a note, but it has no figure to count: when a line adds up only without such heads, they stay outside it. See :func:`_no_stem`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import combinations, count

import numpy as np

from aitu_backend.omr.symbols import SIZE_SHARE

__all__ = ["Solved", "solve", "natural_ratio"]

COLUMN_SS = 0.65  # two chords this close in x stand on one vertical line
PIN_SS = 0.4  # a note of a run this close to a chord of the other hand sounds with it
PIN_RUN = 0.5  # a small note of a run this close to a vertical line of the other hand stands on it (``_pins``; H016: 0.17 to 0.44 spaces)
GRACE_TOGETHER_SS = 0.4  # decoration notes of one hand this close in x sound together: the heads of two voices in one vertical line; the next note of one voice stands a head width (0.9) and more away
BACK_MARGIN = 0.5  # negras
BRACKET_SS = 2.0  # the number of a bracket stands this close to the middle of its chords
BRACKET_REACH_SS = 6.0  # the chords of a bracket stand this close to its number
OVER_VOTES = 2  # votes a length loses for each bar with a chord longer than it
BESIDE_SS = 2.0  # a line that starts this close to a chord starts with it
TOGETHER_SS = 0.75  # staff spaces: chords of two hands that sound together stand at most 0.71 apart in the print, and chords one after the other at least 1.19 (plan 02b, phase 5b, 90 passages)
SECOND_SS = 1.4  # staff spaces: a head set aside for a second or a unison of two voices stands about a head width (1.15) from the chord it sounds with
SMALL_SYSTEM = 12  # chords: fewer in a system say nothing about its print
SMALL_STRAY = 0.1  # chords of big print a system printed small can hold, as a share of all
BIG_HEAD_SS = 1.15  # staff spaces: the width of a big head, as in ``assembly._page_head``
X_MARGIN = 0.08  # negras: printed spacing says nothing about smaller differences
END = 1 << 30  # the vertical line of the barline that closes a bar
FLAGS = tuple(Fraction(1, 2 ** n) for n in range(1, 5))  # a figure read too long, in flags or beams lost
LONG_RUN = 7  # a group of at least this many notes can fill what is left of the bar with any ratio
MAX_TRIES = 12  # groups tried as tuplets in one line
_BRACKET_IDS = count(1)  # tuplet groups of chords with no beam: negative, so they never meet the number of a beam


@dataclass
class Solved:
    bar_starts: list[Fraction]
    bar_lengths: list[Fraction]
    bar_length: Fraction | None
    checks: Counter = field(default_factory=Counter)
    grace_kind: dict[int, str] = field(default_factory=dict)
    grace_slot: dict[int, int] = field(default_factory=dict)


@dataclass
class _Group:
    """The chords of one beam inside one line of music, or a chord alone."""

    chords: list
    number: bool = False  # a tuplet number stands on it
    bracket: bool = False  # chords with no beam under a number

    @property
    def written(self) -> Fraction:
        return sum((c.length for c in self.chords), Fraction(0))


@dataclass
class _Number:
    """A printed tuplet number."""

    x: float
    hand: int = 0
    free: bool = False  # over no beam: the number of a bracket
    beam: int | None = None  # the one beam it belongs to


def natural_ratio(group: list) -> tuple[int, int] | None:
    """``(a, b)``: a notes in the time of b, the usual ratio for this group: 3 in 2, 5 in 4, 6 in 4, 7 in 4, 9 in 8 ... None when its count is a power of two."""
    unit = min(c.length for c in group)
    n = sum(c.length for c in group) / unit
    if n.denominator != 1 or n < 3:
        return None
    n = int(n)
    b = 1
    while b * 2 < n:
        b *= 2
    return None if b * 2 == n else (n, b)


def _key(c) -> tuple:
    return (c.hand, bool(c.up)) if c.up is not None else (c.hand, None)


def _lines(chords: list, cols: dict[int, int]) -> list[list]:
    """The lines of music of one bar: see the module text."""
    out: list[list] = []
    for hand in (1, 2):
        mine = [c for c in chords if c.hand == hand]
        by_col: dict[int, set] = {}
        for c in mine:
            by_col.setdefault(cols[id(c)], set()).add("rest" if c.rest else c.up)
        # stems up and down on one vertical line, or a rest beside a chord (P078): two lines of music
        two = any((True in v and False in v) or ("rest" in v and len(v) > 1) for v in by_col.values())
        if two:
            up = [c for c in mine if c.up is True]
            down = [c for c in mine if c.up is False]
            for c in mine:
                if c.up is None:
                    (up if (c.above if c.rest else len(up) >= len(down)) else down).append(c)
            out += [sorted(up, key=lambda c: c.x), sorted(down, key=lambda c: c.x)]
        elif mine:
            out.append(sorted(mine, key=lambda c: c.x))
    out = [x for x in out if x]
    # a beam between the two pentagramas joins two lines
    for _ in range(4):
        merged = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                bi = {c.beam for c in out[i] if c.beam is not None}
                bj = {c.beam for c in out[j] if c.beam is not None}
                if bi & bj:
                    out[i] = sorted(out[i] + out[j], key=lambda c: c.x)
                    del out[j]
                    merged = True
                    break
            if merged:
                break
        if not merged:
            break
    return out


def _columns(chords: list, sp: float, heads: list = ()) -> dict[int, int]:
    """The vertical line of each chord and rest. A chord set aside from a chord of its own hand for a second or a unison stands on its vertical line (:func:`_set_aside`)."""
    out: dict[int, int] = {}
    col, last = -1, None
    here: list = []
    order = sorted(chords, key=lambda c: c.x)
    for k, c in enumerate(order):
        # a chord that stands on one vertical line with the next chord of its hand belongs there (Piano concerto 1 p. 16: a negra of the lower voice under a corchea of the run above,
        # one head width after the corchea before it)
        nxt = next((o for o in order[k + 1:] if o.hand == c.hand and not o.rest), None)
        on_next = nxt is not None and nxt.x - c.x <= COLUMN_SS * sp
        aside = not on_next and any(_set_aside(c, o, heads, sp) for o in here)
        if last is None or (c.x - last > COLUMN_SS * sp and not aside):
            col += 1
            last = c.x
            here = []
        elif aside:
            last = c.x  # the vertical line reaches the chord set aside: a chord of the other hand under it stands on it (test7-00398)
        out[id(c)] = col
        here.append(c)
    return out


def _set_aside(c, o, heads: list, sp: float) -> bool:
    """Two chords of one hand that the print set side by side: two voices that sound together, whose heads cannot share one place. When two voices meet, engraving moves the
    voice with stems up to the right of the voice with stems down, by about a head width (plan 02b, phase 5b: Mazurkas p. 105, a blanca with its stem up 0.7 staff spaces right of
    the negra chord with its stem down that it sounds with; Waltzes p. 37, a negra with its stem up 1.15 staff spaces right of a blanca with its stem down; test7-00398, a corchea
    with its stem up a second under a dotted negra with its stem down). So the left chord has its stem down and the right one its stem up, and either a head of one stands a second
    or a unison from a head of the other, or neither is on a beam: with a beam and no second, it is a run beside a slower voice (Piano concerto 1 p. 16), and two notes with stems
    in one direction a step apart are two notes of one line (a beam the reader lost, Piano concerto 1 p. 16)."""
    if not heads or c.rest or o.rest or c.hand != o.hand or c.small or o.small or (c.beam is not None and o.beam is not None):
        return False
    if abs(c.x - o.x) > SECOND_SS * sp:
        return False
    left, right = (o, c) if o.x <= c.x else (c, o)
    if not (left.up is False and right.up is True):
        return False
    if c.beam is None and o.beam is None:
        return True
    return any(heads[i].staff == heads[j].staff and abs(heads[i].step - heads[j].step) <= 1 for i in c.heads for j in o.heads)


def _steps(line: list, cols: dict[int, int]) -> list[list]:
    """A line as a list of vertical lines: the chords of a line on one vertical line start together."""
    out: list[list] = []
    last = None
    for c in line:
        if cols[id(c)] == last:
            out[-1].append(c)
        else:
            out.append([c])
            last = cols[id(c)]
    return out


def _sum(steps: list[list], factor: dict[int, Fraction]) -> Fraction:
    return sum((min(c.length * factor.get(id(c), Fraction(1)) for c in s) for s in steps), Fraction(0))


def _numbers(chords: list, marks: list, sp: float, heads: list = ()) -> list[_Number]:
    """The tuplet numbers of a system. A number stands by the chords nearest to it in height, whatever pentagrama is nearest (the 11 under a run of the right hand can stand closer to the left
    hand, dev9-00227): it is the number of a bracket when chords with no beam stand nearer than any beam over the same x."""
    def dy(m, c) -> float:
        return min((abs(heads[i].y - m.y) for i in c.heads), default=0.0) if heads else 0.0

    beams: dict[int, list] = {}
    for c in chords:
        if c.beam is not None:
            beams.setdefault(c.beam, []).append(c)
    plain = [c for c in chords if c.beam is None and not c.small]
    out = []
    for m in marks:
        cover = [(b, g) for b, g in beams.items() if min(c.x for c in g) - sp <= m.x <= max(c.x for c in g) + sp]
        near = [c for c in plain if abs(c.x - m.x) <= BRACKET_REACH_SS * sp]
        free = not cover or (bool(near) and min(dy(m, c) for c in near) < min(dy(m, c) for _, g in cover for c in g))
        # one number, one group: a group of its own pentagrama before a beam that comes from elsewhere (P057, dev9-00225), then the group it stands in the middle of
        hand = getattr(m, "hand", 0)
        own = None if free else min(cover, key=lambda bg: (hand != 0 and any(c.hand != hand for c in bg[1]), abs((min(c.x for c in bg[1]) + max(c.x for c in bg[1])) / 2 - m.x)))[0]
        out.append(_Number(m.x, hand, free, own))
    return out


def _bracket(line: list, m: _Number, sp: float) -> list | None:
    """The chords under the number of a bracket: two or three neighbours with no beam that make a triplet, centred on the number."""
    best = None
    for n in (3, 2):
        for k in range(len(line) - n + 1):
            part = line[k:k + n]
            if any(c.beam is not None or c.small or (m.hand and c.hand != m.hand) for c in part) or natural_ratio(part) != (3, 2):
                continue
            d = abs((part[0].x + part[-1].x) / 2 - m.x)
            if d <= BRACKET_SS * sp and (best is None or d < best[0]):
                best = (d, part)
    return best[1] if best else None


def _groups(line: list, numbers: list, sp: float) -> list[_Group]:
    by: dict[int, list] = {}
    for c in line:
        if c.beam is not None:
            by.setdefault(c.beam, []).append(c)
    out = []
    for b, g in by.items():
        out.append(_Group(sorted(g, key=lambda c: c.x), any(m.beam == b for m in numbers)))
    taken: set[int] = set()
    for m in numbers:
        part = _bracket(line, m, sp) if m.free else None
        if part and not taken & {id(c) for c in part}:
            taken |= {id(c) for c in part}
            out.append(_Group(part, True, True))
    return out


def _fit_line(steps: list[list], line: list, numbers: list, target: Fraction, sp: float, checks: Counter) -> tuple[dict[int, Fraction], int]:
    """The factors that make a line add up to ``target``, and how: 1 with the usual ratios, 2 with a run that fills the bar, 3 not at all."""
    groups = _groups(line, numbers, sp)
    options = []
    for g in groups:
        r = natural_ratio(g.chords)
        if r is None and g.number:
            r = _ratio_with_rest(g, line)
        if r is not None and (g.number or len({c.length for c in g.chords}) == 1):  # no number and mixed figures: a figure read wrong is likelier than a tuplet
            options.append((g, Fraction(r[1], r[0])))
    options.sort(key=lambda o: (not o[0].number, o[0].chords[0].x))
    options = options[:MAX_TRIES]
    best = None
    inner = _off_centre(groups, numbers, steps, target, sp) or _inner_triplets(groups, steps, target)
    if inner:
        checks["line repaired by tuplets"] += 1
        return inner, 1
    for size in range(len(options), 0, -1):
        for pick in combinations(options, size):
            f = {id(c): r for g, r in pick for c in g.chords}
            if _sum(steps, f) == target:
                marked = sum(g.number for g, _ in pick)
                if best is None or marked > best[0]:
                    best = (marked, f)
        if best is not None:
            break
    if best is not None:
        checks["line repaired by tuplets"] += 1
        return best[1], 1
    # a long run takes what the rest of the line leaves. Only its shortest notes are the run: a longer note at its head keeps its length (P042, P035)
    runs = sorted((g for g in groups if len(g.chords) >= LONG_RUN), key=lambda g: -len(g.chords))
    for g in runs:
        unit = min(c.length for c in g.chords)
        k = next(i for i, c in enumerate(g.chords) if c.length <= 2 * unit)
        run = g.chords[k:]  # a longer note at its head keeps its length; one inside the run is part of it (E09: a dotted corchea and its semicorchea)
        run += [c for c in line if c.rest and run[0].x < c.x < run[-1].x]  # a rest under the beam counts in the group (P035)
        ids = {id(c) for c in run}
        others = sum((min(c.length for c in s) for s in steps if not any(id(c) in ids for c in s)), Fraction(0))
        left = target - others
        if left > 0:
            checks["line filled by a run"] += 1
            r = left / sum((c.length for c in run), Fraction(0))
            return {id(c): r for c in run}, 2
    return {}, 3


def _inner_triplets(groups: list[_Group], steps: list[list], target: Fraction) -> dict[int, Fraction]:
    """Three short notes and a longer one on a beam (16 16 16 8): the three that share the second beam are the triplet, not the five units of the whole group (P058). All the groups of this kind
    change together, and only if the line then adds up."""
    f: dict[int, Fraction] = {}
    for g in groups:
        unit = min(c.length for c in g.chords)
        short = [c for c in g.chords if c.length == unit]
        if len(short) == 3 and len(g.chords) > 3 and natural_ratio(g.chords) is not None:
            f.update({id(c): Fraction(2, 3) for c in short})
    return f if f and _sum(steps, f) == target else {}


def _off_centre(groups: list[_Group], numbers: list, steps: list[list], target: Fraction, sp: float) -> dict[int, Fraction]:
    """A number stands in the middle of its tuplet. Off the middle of a longer beam group, it marks the three chords around it, and the rest of the group is plain (dev9-00182: 3 over the first
    three of five semicorcheas). All such groups change together, and only if the line then adds up."""
    f: dict[int, Fraction] = {}
    for g in groups:
        if not g.number or g.bracket or len(g.chords) <= 3:
            continue
        lo, hi = g.chords[0].x, g.chords[-1].x
        for m in numbers:
            if m.beam != g.chords[0].beam or abs(m.x - (lo + hi) / 2) <= sp:
                continue
            k = min(range(len(g.chords)), key=lambda i: abs(g.chords[i].x - m.x))
            part = g.chords[k - 1:k + 2] if 0 < k < len(g.chords) - 1 else []
            if len(part) == 3 and len({c.length for c in part}) == 1:
                f.update({id(c): Fraction(2, 3) for c in part})
    return f if f and _sum(steps, f) == target else {}


def _ratio_with_rest(g: _Group, line: list) -> tuple[int, int] | None:
    """A printed tuplet whose last or first note is a rest (P057): the rest is not on the beam, so the count of the group is short. The rest joins the group, and takes its factor."""
    k = [i for i, c in enumerate(line) if c in g.chords]
    for j in (k[-1] + 1, k[0] - 1):
        if 0 <= j < len(line) and line[j].rest and line[j].length == min(c.length for c in g.chords):
            r = natural_ratio(g.chords + [line[j]])
            if r is not None:
                g.chords = sorted(g.chords + [line[j]], key=lambda c: c.x)
                return r
    return None


def _ratio_text(group: list, f: Fraction) -> str:
    """``a/b``: a notes in the time of b, in the figure of the group."""
    unit = Counter(c.length for c in group).most_common(1)[0][0]  # the figure of the group: a dotted note and its short partner do not change it (E09: 7/6, not 14/12)
    a = sum(c.length for c in group) / unit
    b = a * f
    if a.denominator == 1 and b.denominator == 1:
        return f"{int(a)}/{int(b)}"
    return f"{f.denominator}/{f.numerator}"


METERS = tuple(Fraction(x) for x in ("3/2", "2", "3", "4", "9/2", "6", "5/2", "5", "7/2", "9", "12"))
COMMON = tuple(Fraction(x) for x in ("2", "3", "4", "6"))  # three corcheas in a group look the same in 3/4 and in 9/8: the common meter wins a close vote


def votes(steps_of_bars: list[list[list[list]]], lines_of_bars: list[list[list]], numbers: list = (), sp: float = 1.0) -> Counter:
    """What the lines of some bars say about the length of a bar. Two lines of one bar that add up to the same length say the most, also when one of them does
    so only with the usual ratios on its groups: three triplets against three negras are a bar of 3, while 9 corcheas against three dotted negras are a bar of 9/2. A group
    with a printed number is a tuplet in every count."""
    out: Counter = Counter()
    for steps, lines in zip(steps_of_bars, lines_of_bars):
        raw, fit, tupled = [], [], []
        for st, line in zip(steps, lines):
            f: dict[int, Fraction] = {}
            marked: dict[int, Fraction] = {}
            for g in _groups(line, numbers, sp):
                r = natural_ratio(g.chords)
                if r is None and g.number:
                    r = _ratio_with_rest(g, line)
                if r is not None:
                    f.update({id(c): Fraction(r[1], r[0]) for c in g.chords})
                    if g.number:
                        marked.update({id(c): Fraction(r[1], r[0]) for c in g.chords})
            raw.append(_sum(st, marked))
            fit.append(_sum(st, f))
            tupled.append(set(f))
        longest = max((c.length for st, free in zip(steps, tupled) for s in st for c in s if id(c) not in free), default=Fraction(0))
        for m in METERS:
            if longest > m:
                out[m] -= OVER_VOTES  # no chord is longer than its bar
        for a in range(len(raw)):
            out[raw[a]] += 1
            out["chords", raw[a]] += len(steps[a])  # breaks a tie, which a page of one or two bars can have: the line with more chords has more to say (dev9-00214)
            if fit[a] != raw[a] and raw[a] not in METERS:  # a line that adds up to a meter as printed says nothing for its unmarked groups as tuplets: six corcheas on a beam are 3/4 first
                out[fit[a]] += 1
            for b in range(len(raw)):
                if a != b and raw[b] in (raw[a], fit[a]):
                    out[raw[b]] += 3
    return out


def bar_votes(chords: list, rests: list, sp: float, edges: list[float], marks: list = (), heads: list = ()) -> Counter:
    """The votes of one system."""
    numbers = _numbers(chords, marks, sp, heads)
    per_bar: list[list] = [[] for _ in range(len(edges) + 1)]
    for c in [c for c in chords if not c.small] + [r for r in rests if r.length is not None]:
        per_bar[min(c.bar, len(edges))].append(c)
    big = {min(c.bar, len(edges)) for c in chords if not c.small}
    alone = [c for c in chords if c.small and min(c.bar, len(edges)) not in big]  # a bar of small notes only says its length too: a tutti can fill a page (Piano concerto 1 p. 3)
    for c in alone:
        per_bar[min(c.bar, len(edges))].append(c)
    plain = [c for c in alone if c.plain]
    for c in plain:
        c.set_level(0)
    lines_of, steps_of = [], []
    for cs in per_bar:
        cols = _columns(cs, sp, heads)
        lines = _lines(cs, cols)
        lines_of.append(lines)
        steps_of.append([_steps(x, cols) for x in lines])
    said = votes(steps_of, lines_of, numbers, sp)
    for c in plain:
        c.set_level(1)
    return said


def _bar_length(score: Counter, known: Fraction | None) -> Fraction | None:
    """Only a length that a meter can have counts, which leaves out the sums of a misread bar. The meter itself is not read."""
    good = {m: score[m] * (1 if m in COMMON else 0.5) for m in METERS if score[m]}
    if known is not None:
        good[known] = good.get(known, 0) + 2
    if not good:
        return known
    best = max(good.values())
    return max((m for m, v in good.items() if v == best), key=lambda m: (score["chords", m], -m))


def solve(chords: list, rests: list, heads: list, numbers: list, sp: float, known: Fraction | None, edges: list[float], end_x: float, *, fixed: bool = False) -> Solved:
    """``edges``: the x of the barlines inside the system; ``end_x``: the end of the system; ``fixed``: ``known`` is the length of a bar of this page."""
    bars = len(edges) + 1
    numbers = _numbers(chords, numbers, sp, heads)
    checks: Counter = Counter()
    grace_kind: dict[int, str] = {}
    grace_slot: dict[int, int] = {}
    timed = [c for c in chords if not c.small]
    small = [c for c in chords if c.small]
    per_bar: list[list] = [[] for _ in range(bars)]
    for c in timed + [r for r in rests if r.length is not None]:
        per_bar[min(c.bar, bars - 1)].append(c)

    def plan_bar(cs: list) -> tuple:
        cols = _columns(cs, sp, heads)
        lines = _lines(cs, cols)
        return cols, lines, [_steps(x, cols) for x in lines]

    plans = [plan_bar(cs) for cs in per_bar]
    length = known if fixed and known is not None else _bar_length(votes([p[2] for p in plans], [p[1] for p in plans], numbers, sp), known)
    # small notes: a long run under its own beam that its bar needs is played in time (user, 2026-11-04: P051, P073); the rest are decoration notes
    runs: dict[int, list] = {}
    by_place: list[tuple] = []  # runs played in time over a full bar: timed by the print after the bar, never in its plan (``_pins``)
    for c in small:
        if c.beam is not None:
            runs.setdefault(c.beam, []).append(c)
    for g in runs.values():
        if len(g) < LONG_RUN or length is None:
            continue
        hand = g[0].hand
        for b in sorted({min(c.bar, bars - 1) for c in g}):  # a barline can stand under a run, in one pentagrama only: each bar keeps its part of the run (P073)
            part = [c for c in g if min(c.bar, bars - 1) == b]
            here = [st for st, line in zip(plans[b][2], plans[b][1]) if line[0].hand == hand]
            if not here or min(_sum(st, {}) for st in here) < length:
                per_bar[b] += part
                plans[b] = plan_bar(per_bar[b])
                for c in part:
                    c.run = True
            elif pins := _pins(part, per_bar[b], plans[b][0], sp):
                for c in part:
                    c.run = True
                by_place.append((b, part, pins))
    def in_time(b: int, cs: list) -> None:
        for c in cs:
            c.small, c.print_small = False, True
            if c.beam is not None:
                c.beam &= ~1  # the number of its beam among big notes (``assembly.beam_groups``): a head the network called big must not cut a group of six in two (Piano concerto 1 p. 3)
            for i in c.heads:
                heads[i].small = False
            per_bar[b].append(c)
            timed.append(c)
            small.remove(c)
        plans[b] = plan_bar(per_bar[b])

    def small_of(b: int) -> list:
        return [c for c in small if min(c.bar, bars - 1) == b and not c.run]

    printed_small = set()  # bars of small notes only, played in time
    for b in range(bars):
        alone = all(c.rest for c in per_bar[b])
        got = _played_in_time(small_of(b), per_bar[b], plan_bar, length)
        in_time(b, got)
        if got and alone:
            printed_small.add(b)
    for order in (range(bars), range(bars - 1, -1, -1)):  # small print goes on: beside such a bar, a bar of small notes only is music too, even if a lost dot or flag keeps its lines from adding up (Piano concerto 1 p. 16)
        for b in order:
            cs = small_of(b)
            if cs and all(c.rest for c in per_bar[b]) and {b - 1, b + 1} & printed_small:
                for c in cs:
                    if c.plain:
                        c.set_level(0)
                in_time(b, cs)
                printed_small.add(b)
    if _printed_small(small, timed, heads):  # the whole system is small print: there is no big note to decorate, whatever a bar adds up to (Piano concerto 2 p. 3)
        for c, whole in _cut_stems(small, timed, heads):
            if len(c.heads) > len(whole.heads):
                whole.x = c.x
            whole.heads += c.heads
            for i in c.heads:
                heads[i].small = False  # a tie does not start on a small head
            small.remove(c)
            chords.remove(c)
            b = min(whole.bar, bars - 1)
            plans[b] = plan_bar(per_bar[b])
        every = small + timed
        for b in range(bars):
            cs = _same_size(small_of(b), every, heads)
            for c in cs:
                if c.plain:
                    c.set_level(0)
            in_time(b, cs)
        for c in timed:
            c.print_small = True
    for b in range(bars):
        for st in plans[b][2]:
            cue = [c for s in st for c in s if c.cue]
            if cue and _sum([k for k in ([c for c in s if not c.cue] for s in st) if k], {}) == length:  # the bar is full without them: decoration notes on the beam of their main notes (regression-00049)
                for c in cue:
                    c.small = True
                    per_bar[b].remove(c)
                    timed.remove(c)
                    small.append(c)
                plans[b] = plan_bar(per_bar[b])
                break
    starts: list[Fraction] = []
    lengths: list[Fraction] = []
    t = Fraction(0)
    whole = [r for r in rests if r.length is None]
    dotted = _dotted_pairs([c for c in timed if not c.rest])
    for b, cs in enumerate(per_bar):
        cols, lines, steps = plans[b]
        got = _solve_bar(cs, cols, lines, steps, numbers, length, sp, checks, edges[b] if b < len(edges) else end_x, dotted)
        if not got and any(min(r.bar, bars - 1) == b for r in whole) and length:
            got = length
        starts.append(t)
        lengths.append(got)
        t += got
    placed = {id(c) for _, part, _ in by_place for c in part}
    for g in runs.values():
        _even_run([c for c in g if c.run and id(c) not in placed], starts, bars)
    for b, part, pins in by_place:
        _by_place(part, pins, per_bar[b], lengths[b])
    _attach_graces([c for c in small if c.time is None], timed + [c for c in small if c.time is not None], grace_kind, grace_slot, sp)
    return Solved(starts, lengths, length, checks, grace_kind, grace_slot)


def _width(c, heads: list) -> float:
    return float(np.median([heads[i].width for i in c.heads if heads[i].width] or [0.0]))


def _printed_small(small: list, timed: list, heads: list) -> bool:
    """A system printed small from end to end: a tutti in the piano part. Decoration notes need big notes around them. The network calls some of its heads big, and bars that add up are already in time when
    this is asked, so the width of all its chords decides: Piano concerto 2 p. 3 had 4 small chords left of 72."""
    every = small + timed
    if len(every) < SMALL_SYSTEM or not heads:
        return False
    return sum(_width(c, heads) >= SIZE_SHARE * BIG_HEAD_SS for c in every) < SMALL_STRAY * len(every)


def _cut_stems(small: list, timed: list, heads: list) -> list[tuple]:
    """In a system printed small a stem has one size of print: a head with a pentagrama line through it measures less, and the network can call it small beside a head of its own stem (Piano concerto 2 p. 3:
    the two notes of an octave; Piano concerto 1 p. 3: a chord of four). Gives each small chord and the chord in time of its stem. A blanca and a negra on one stem stay two chords, as in ``_chords_of_stem``."""
    def kind(c) -> str:
        return heads[c.heads[0]].kind

    return [(c, t) for c in small for t in timed if c.stem is not None and t.stem == c.stem and t.up == c.up and t.end == c.end and kind(t) == kind(c)]


def _area(h) -> float:
    """The size of a head, from its area: a row through a head says little in small print, where a pentagrama line or a stem can leave half its width (Piano concerto 2 p. 3: 0.49 for a head of 0.84)."""
    return getattr(h, "size", 0.0) or h.width or 0.0


def _same_size(cs: list, every: list, heads: list) -> list:
    """The notes of the normal size of a system printed small: its decoration notes are smaller still (the same share as big and small print, ``symbols.SIZE_SHARE``), and they have no beam of a line and no dot.
    All the heads of the system say what normal is, and any head of a chord proves its print: its other heads can stand on lines (Piano concerto 2 p. 3). The real ones are far under it (Variations p. 9)."""
    if not cs:
        return []
    normal = float(np.median([_area(heads[i]) for c in every for i in c.heads]))
    return [c for c in cs if max(_area(heads[i]) for i in c.heads) >= SIZE_SHARE * normal or c.beam is not None or getattr(c, "dots", 0)]


def _pins(run: list, cs: list, cols: dict[int, int], sp: float) -> dict[int, object]:
    """The notes of a long run of small notes, on its own beam, that sound with a vertical line of the other hand: id of the run note -> the first chord
    of that line. Such a run is music played in time, a voice of its own, even when its bar adds up without it, if two or more of its notes, and a third
    of them, stand on those lines (the user, 2026-11-16, held-out H016: eight small corcheas under a held D6, three of them on the lines of the left
    hand's triplet). A decoration run stands before its main note and meets a line only by chance: none if it does not qualify (Polonaises p. 20,
    after a trill: 3 of 17; synthetic test7-00269: 1 of 9). A note pins to the nearest line within ``PIN_RUN`` spaces, in the order of the print."""
    if not run or not cs:
        return {}
    lines: dict[int, list] = {}
    for x in cs:
        if x.hand != run[0].hand and not x.rest:
            lines.setdefault(cols[id(x)], []).append(x)
    g = sorted(run, key=lambda c: c.x)
    pins: dict[int, object] = {}
    last = -1
    for col in sorted(lines, key=lambda k: min(x.x for x in lines[k])):
        first = min(lines[col], key=lambda x: x.x)
        k = min(range(len(g)), key=lambda k: abs(g[k].x - first.x))
        if abs(g[k].x - first.x) <= PIN_RUN * sp and k > last:
            pins[id(g[k])] = first
            last = k
    return pins if len(pins) >= 2 and 3 * len(pins) >= len(g) else {}


def _by_place(run: list, pins: dict[int, object], cs: list, end: Fraction | None) -> None:
    """The times of a run of ``_pins``: a note on a line takes the time of that line; the notes between two such notes share the time between them
    equally, the notes before the first share it with the onset before them, and the notes after the last share it up to the end of the bar. The big
    notes keep the times of their bar: small notes never move them (the user, 2026-11-16)."""
    g = sorted(run, key=lambda c: c.x)
    ks = [k for k, c in enumerate(g) if id(c) in pins and pins[id(c)].time is not None]
    if len(ks) < 2:
        return
    for k in ks:
        g[k].time = pins[id(g[k])].time
    t0 = g[ks[0]].time
    a = max((o.time for o in cs if o.time is not None and o.x < g[0].x and o.time < t0), default=Fraction(0))
    edges = [(-1, a)] + [(k, g[k].time) for k in ks] + [(len(g), max(end, g[ks[-1]].time) if end is not None else None)]
    for (i, ta), (j, tb) in zip(edges, edges[1:]):
        inner = g[i + 1:j]
        if not inner:
            continue
        if tb is None or tb <= ta:
            continue  # no time left for them: they stay decoration notes of the next note
        for n, c in enumerate(inner, 1):
            c.time = ta + (tb - ta) * n / (len(inner) + 1)


def _played_in_time(small: list, cs: list, plan_bar, length: Fraction | None) -> list:
    """The small notes of a bar that are music printed small, and not decoration notes: a tutti or a cue is the same notation at a smaller size (user, 2026-11-06, Piano concerto 1 p. 16). The proof is the
    time: read as big notes, with the figures their stems show, a line that holds them fills the bar. A bar with no big note at all needs one such line. Elsewhere a line of small notes and rests, or a chord
    with no beam in a hole of a line, on the vertical line of a big chord of the other hand: a decoration note stands before its main note, on no vertical line, and adds to a line that was full (Preludes
    p. 45); small notes on the beams of big ones stay decoration notes (P058). Small notes all on beams of their own that fill what a line of big notes leaves at the end of the bar are music too: the orchestra
    answers a chord of the soloist (the user, Piano concerto 1 p. 15). With a big note after them they can be its decoration, whatever the sum says (Preludes p. 50). ``cs``: the big notes and rests of the bar."""
    if not small or length is None:
        return []
    plain = [c for c in small if c.plain]
    alone = all(c.rest for c in cs)
    for level in (0, 1) if alone else (0,):  # no flag on the stem: a negra, or in a bar with no big note a corchea whose thin flag the network missed
        for c in plain:
            c.set_level(level)
        cols, lines, steps = plan_bar(cs + small)
        full = [line for line, st in zip(lines, steps) if _sum(st, {}) == length and any(c.small for c in line)]
        if full:
            break

    def under(c) -> bool:
        return c.beam is None and any(cols[id(x)] == cols[id(c)] and x.hand != c.hand and not x.rest for x in cs)

    big_beams = {c.beam >> 1 for c in cs if c.beam is not None}  # the two sizes of one beam differ in the last bit of its number (``assembly.beam_groups``)

    def own_beams(line: list) -> bool:
        tail = [c for c in line if c.small]
        return all(c.beam is not None and c.beam >> 1 not in big_beams for c in tail) and all(c.x < tail[0].x for c in line if not c.small and not c.rest)

    out = small if full and alone else [c for line in full for c in line if c.small and (all(x.small or x.rest for x in line) or under(c) or own_beams(line))]
    for c in plain:
        if c not in out:
            c.set_level(1)
    return out


def _even_run(g: list, starts: list[Fraction], bars: int) -> None:
    """A run that crosses a barline is one group, and the notes of a tuplet stay equal: each bar timed its own part, and the whole run shares the time of the two parts (P073: 5 + 8 notes in 3 negras)."""
    g = sorted((c for c in g if c.time is not None), key=lambda c: c.x)
    if len({c.bar for c in g}) < 2 or len(g) < 2:
        return

    def at(c) -> Fraction:
        return starts[min(c.bar, bars - 1)] + c.time

    t0, unit = at(g[0]), g[0].length
    span = 2 * at(g[-1]) - at(g[-2]) - t0
    for k, c in enumerate(g):
        c.time = t0 + k * span / len(g) - starts[min(c.bar, bars - 1)]
    b = span / unit
    text = f"{len(g)}/{int(b)}" if b.denominator == 1 else None
    for c in g:
        c.tuplet, c.tgroup = text or c.tuplet, g[0].beam


def _solve_bar(cs: list, cols: dict[int, int], lines: list[list], steps: list[list[list]], numbers: list, length: Fraction | None, sp: float,
               checks: Counter, edge: float, dotted: set = frozenset()) -> Fraction:
    if not cs:
        return Fraction(0)
    printed = [(c, c.level, c.figure, c.dots, c.lost_dot) for c in cs if not c.rest]  # as read, before any repair of a line
    length = _own_length(lines, steps, numbers, length, sp, checks)
    length = _whole_bars(lines, steps, length, checks)
    lines, steps, free = _no_stem(lines, steps, cols, numbers, length, sp, checks)
    cs = [c for c in cs if not any(c is f for f in free)]
    lines, steps = _by_stems(lines, steps, cols, length, checks)
    factors: dict[int, Fraction] = {}
    grade = []  # 0: adds up as printed, 1: with the usual ratios, 2: a run fills the bar, 3: does not add up
    fill: set[int] = set()
    for line, st in zip(lines, steps):
        if length is not None and _sum(st, {}) != length:
            _repair_levels(st, length, checks, dotted)
        total = _sum(st, {})
        if length is not None and total == length:
            grade.append(0)
            continue
        f: dict[int, Fraction] = {}
        kind = 3
        if length is not None and total > length:
            f, kind = _fit_line(st, line, numbers, length, sp, checks)
        factors.update(f)
        for g in _groups(line, numbers, sp):
            if g.bracket and all(id(c) in f for c in g.chords):
                _name_bracket(g, f)
        if kind == 2:
            fill |= set(f)
        grade.append(kind)
    # of the lines that add up, the one with the most chords: it has the most vertical lines to give (P051: a triplet line against a dotted negra printed over its second note)
    order = sorted(range(len(lines)), key=lambda i: (grade[i] > 1, grade[i] if grade[i] > 1 else 0, -len(steps[i]), grade[i]))
    placed: dict[int, Fraction] = {}  # vertical line -> time
    xs: dict[int, float] = {}
    for c in cs:
        if not c.rest:
            xs.setdefault(cols[id(c)], c.x)
    for c in cs:
        xs.setdefault(cols[id(c)], c.x)
    if length is not None and min(grade) < 3:
        placed[END] = length
        xs[END] = edge
    if min(grade) == 3 and len(lines) > 1:
        checks["bar by vertical lines"] += 1
        _column_walk(cs, cols, lines, steps, placed, factors)
    else:
        by_rest: set[int] = set()  # vertical lines of the lines placed so far that hold a rest, and those that hold a note
        by_note: set[int] = set()
        for rank, i in enumerate(order):
            if rank == 0:
                _walk(steps[i], cols, placed, factors)
            else:
                _place_line(steps[i], cols, placed, xs, factors, fill, sp, by_rest - by_note)
            for s in steps[i]:
                (by_rest if all(c.rest for c in s) else by_note).add(cols[id(s[0])])
    framed = length is not None and _against_print(cs, sp) and _frames(cs, cols, lines, numbers, length, sp, printed, factors)
    if framed:
        checks["bar by frames"] += 1
    done: set[int] = set()
    for c in cs:
        f = factors.get(id(c))
        if f is None or f == 1 or c.beam in done or c.beam is None:
            continue
        done.add(c.beam)
        g = [x for x in cs if x.beam == c.beam and id(x) in factors]
        text = _ratio_text(g, f)
        for x in g:
            x.tuplet = text
            x.tgroup = c.beam
    end = max((c.time + c.length * factors.get(id(c), Fraction(1)) for c in cs), default=Fraction(0))
    if framed or (length is not None and (end <= length or (min(grade) < 3 and all(c.time < length for c in cs)))):
        end = length  # a long note of a line that did not add up does not move the next barline (Polonaises p. 89): only a chord that starts past the bar says that a barline is missing
    _between(free, cs, end)
    return end


def _adds_up(line: list, st: list[list], numbers: list, length: Fraction, sp: float) -> bool:
    return _sum(st, {id(c): Fraction(r[1], r[0]) for g in _groups(line, numbers, sp) if g.number and (r := natural_ratio(g.chords)) for c in g.chords}) == length


def _no_stem(lines: list[list], steps: list[list[list]], cols: dict[int, int], numbers: list, length: Fraction | None, sp: float, checks: Counter) -> tuple[list[list], list[list[list]], list]:
    """A head with no stem is a note, with a plain figure, but the print gives it no length: it only stands between two chords (user, 2026-11-06: Etudes p. 56, Mazurkas p. 146). Counted as a negra it
    breaks a line that is whole without it, and the repair then moves every note of the bar. A line that adds up only without these heads leaves them out; a line that adds up with them keeps them, as
    a stem can be lost in the print (Mazurkas p. 23). First as printed, then with the printed tuplets: a digit of a fingering reads as a number (Etudes p. 56: six corcheas and a head with no stem as
    6 in 4), and a ratio with no number can make any line add up. Gives the lines, their steps and the heads left out."""
    lines, steps, free = list(lines), list(steps), []
    for k, (line, st) in enumerate(zip(lines, steps)):
        out = [c for c in line if not c.rest and c.stem is None and c.figure > 1]  # a redonda has no stem
        rest = [c for c in line if not any(c is o for o in out)]
        if length is None or not out or not rest:
            continue
        left = _steps(rest, cols)
        for printed in ([], numbers):
            if _adds_up(line, st, printed, length, sp):
                break
            if _adds_up(rest, left, printed, length, sp):
                lines[k], steps[k] = rest, left
                free += out
                checks["head with no stem left out of its line"] += len(out)
                break
    return lines, steps, free


def _between(free: list, cs: list, end: Fraction) -> None:
    """The time of the heads with no stem: they share equally the time between the two onsets they stand between, in either hand."""
    gaps: dict[tuple[Fraction, Fraction], list] = {}
    for c in sorted(free, key=lambda c: c.x):
        a = max((o.time for o in cs if o.x <= c.x), default=Fraction(0))
        b = min((o.time for o in cs if o.x > c.x and o.time > a), default=max(end, a))
        gaps.setdefault((a, b), []).append(c)
    for (a, b), g in gaps.items():
        for k, c in enumerate(g, 1):
            c.time = a + (b - a) * k / (len(g) + 1)


def _against_print(cs: list, sp: float) -> bool:
    """A head that stands clearly to the right of another head sounds after it, whatever hand plays it. Rests do not count: they stand anywhere in their time."""
    seen: list = []
    for c in sorted((c for c in cs if not c.rest), key=lambda c: c.x):
        if any(c.x - o.x > BESIDE_SS * sp and c.time <= o.time for o in seen):
            return True
        seen.append(c)
    return False


def _frames(cs: list, cols: dict[int, int], lines: list[list], numbers: list, length: Fraction, sp: float, printed: list, factors: dict[int, Fraction]) -> bool:
    """The bar as one row of frames, the vertical lines from left to right: each frame starts when the first note still sounding ends, in either hand. So a line of music can pass from one hand to
    the other (Rondeaus p. 96: a run of 12 notes, 9 in one hand and 3 in the other), and voices that share notes need no line of their own (Mazurkas p. 142). It is kept only as a proof: the bar ends
    on the barline, and every note ends on a frame. The figures are the printed ones, first as they stand, then with the printed tuplets, then with every group of an odd count. Gives whether it
    holds, and then sets the times and ``factors``."""
    frames: dict[int, list] = {}
    for c in cs:
        if not c.rest:
            frames.setdefault(cols[id(c)], []).append(c)
    loose = []  # a rest that stands on no head says nothing of where a frame is
    for c in cs:
        if c.rest:
            (frames[cols[id(c)]] if cols[id(c)] in frames else loose).append(c)
    after = [(c, c.level, c.figure, c.dots, c.lost_dot) for c, *_ in printed]

    def put(state: list) -> None:
        for c, level, figure, dots, lost in state:
            c.level, c.figure, c.dots, c.lost_dot = level, figure, dots, lost

    put(printed)
    groups = [g for line in lines for g in _groups(line, numbers, sp)]
    ratios = [(g, natural_ratio(g.chords) or (_ratio_with_rest(g, line := next(x for x in lines if g.chords[0] in x)) if g.number else None)) for g in groups]
    marked = {id(c): Fraction(r[1], r[0]) for g, r in ratios if r and g.number for c in g.chords}
    usual = {id(c): Fraction(r[1], r[0]) for g, r in ratios if r and (g.number or len({c.length for c in g.chords}) == 1) for c in g.chords}
    for f in ({}, marked, usual):
        at = _frame_times(frames, f, length)
        if at is not None:
            for col, t in at.items():
                for c in frames[col]:
                    c.time = t
            for c in loose:
                c.time = at[min(at, key=lambda col: abs(frames[col][0].x - c.x))]
            factors.clear()
            factors.update(f)
            return True
    put(after)
    return False


def _frame_times(frames: dict[int, list], f: dict[int, Fraction], length: Fraction) -> dict[int, Fraction] | None:
    """The time of each frame, or None when the bar does not close."""
    out: dict[int, Fraction] = {}
    ends: set[Fraction] = set()
    t = Fraction(0)
    for n, col in enumerate(sorted(frames)):
        if n:
            later = [e for e in ends if e > t]
            if not later:
                return None
            t = min(later)
        out[col] = t
        ends |= {t + c.length * f.get(id(c), Fraction(1)) for c in frames[col]}
    return out if max(ends) == length and ends <= {*out.values(), length} else None


def _own_length(lines: list[list], steps: list[list[list]], numbers: list, length: Fraction | None, sp: float, checks: Counter) -> Fraction | None:
    """The meter can change on a page (dev9-00165: 4 then 3). Two lines of a bar that add up to one length a meter can have, with the printed numbers counted, say the length of that bar better than
    the vote of the page, unless a line says the length of the page."""
    if length is None or len(lines) < 2:
        return length
    said = []
    for line, st in zip(lines, steps):
        f: dict[int, Fraction] = {}
        for g in _groups(line, numbers, sp):
            r = natural_ratio(g.chords)
            if r is None and g.number:
                r = _ratio_with_rest(g, line)
            if r is not None and g.number:
                f.update({id(c): Fraction(r[1], r[0]) for c in g.chords})
        said.append(_sum(st, f))
    best = Counter(said).most_common(1)[0]
    if length in said or best[1] < 2 or best[0] not in METERS or max(said) > best[0]:  # a line longer than that length shows it is not the length of the bar (Ballades p. 12)
        return length
    checks["bar of its own length"] += 1
    return best[0]


def _name_bracket(g: _Group, f: dict[int, Fraction]) -> None:
    """The tuplet text of a bracket the line took as a tuplet. Only these: a chord with no beam that a line only stretches to fit is no tuplet."""
    k = next(_BRACKET_IDS)
    for c in g.chords:
        if not c.rest:
            r = f[id(c)]
            c.tuplet, c.tgroup = f"{r.denominator}/{r.numerator}", -k


def _by_stems(lines: list[list], steps: list[list[list]], cols: dict[int, int], length: Fraction | None, checks: Counter) -> tuple[list[list], list[list[list]]]:
    """Two lines of music in one pentagrama need not share a vertical line (E06: the chords of the upper line stand a staff space from those of the lower one). A line that does not add up
    is split by the direction of its stems when both parts then fill the bar and no beam joins them. One part is not enough: a single melody has stems both ways as it passes the middle of the
    pentagrama, and half of it can add up by chance (test7-00201)."""
    if length is None or not any(_sum(st, {}) == length for st in steps):
        return lines, steps  # no line proves the length of this bar: with a wrong length, the halves of a line can fill it by chance (test7-00201)
    out_l, out_s = [], []
    for line, st in zip(lines, steps):
        up, down = [c for c in line if c.up is True], [c for c in line if c.up is False]
        if up and down and len({c.hand for c in line}) == 1 and not any(c.small for c in line) and _sum(st, {}) != length:
            for c in line:
                if c.up is None:
                    (up if (c.above if c.rest else len(up) >= len(down)) else down).append(c)
            a, b = sorted(up, key=lambda c: c.x), sorted(down, key=lambda c: c.x)
            sa, sb = _steps(a, cols), _steps(b, cols)
            shared = {c.beam for c in a if c.beam is not None} & {c.beam for c in b if c.beam is not None}
            if not shared and _sum(sa, {}) == length == _sum(sb, {}):
                checks["line split by stems"] += 1
                out_l += [a, b]
                out_s += [sa, sb]
                continue
        out_l.append(line)
        out_s.append(st)
    return out_l, out_s


def _whole_bars(lines: list[list], steps: list[list[list]], length: Fraction | None, checks: Counter) -> Fraction | None:
    """A barline the network did not see joins two bars: a line that adds up to exactly two or three bars says so, as printed or with the usual ratios."""
    if length is None or any(_sum(st, {}) == length for st in steps):
        return length  # a line that fills the bar shows that no barline is missing, whatever the others add up to: two lines read as one add up to two bars (E06)
    for k in (2, 3):
        for line, st in zip(lines, steps):
            f: dict[int, Fraction] = {}
            for g in _groups(line, [], 1.0):
                r = natural_ratio(g.chords)
                if r is not None and len(g.chords) < LONG_RUN:  # a long run can take any ratio, so its usual one proves nothing
                    f.update({id(c): Fraction(r[1], r[0]) for c in g.chords})
            if k * length in (_sum(st, {}), _sum(st, f)) and len(st) >= 2 * k:
                checks["bars joined"] += 1
                return k * length
    return length


def _repair_levels(st: list[list], length: Fraction, checks: Counter, dotted: set = frozenset()) -> None:
    """The bar must add up: the most likely error first. A short beam read where none is printed (a line too short by that much), or one not seen after a dotted
    figure, which always has it (a line too long by that much). A change is kept only when the line then adds up."""
    chords = [c for s in st for c in s if not c.rest]
    if _lost_dot(chords, st, length, checks, dotted) or _stray_dot(chords, st, length, checks):
        return
    stubs = sorted((c for c in chords if c.level > c.span_level and c.beam is not None), key=lambda c: not c.one_band)  # a short beam that stands apart from its beam is sure: the bar speaks against the others first
    after_dot = [b for a, b in zip(chords, chords[1:]) if a.dots and b.beam is not None and a.beam == b.beam and b.level == a.level]
    tries = [(c, c.span_level) for c in stubs] + [(c, c.level - 1) for c in stubs if c.level - c.span_level >= 2] + [(c, c.level + 1) for c in after_dot] + [(c, 0) for c in chords if c.bare]
    for n in (1, 2, 3):
        for pick in combinations(tries[:10], n):
            old = [(c, c.level) for c, _ in pick]
            for c, lv in pick:
                c.set_level(lv)
            if _sum(st, {}) == length:
                checks["bar repaired by a beam"] += 1
                return
            for c, lv in old:
                c.set_level(lv)
    hinted = [c for c in chords if c.more_flags]
    for n in range(1, len(hinted) + 1):
        for pick in combinations(hinted[:8], n):
            for c in pick:
                c.set_level(c.level + 1)
            if _sum(st, {}) == length:
                checks["bar repaired by a flag"] += 1
                return
            for c in pick:
                c.set_level(c.level - 1)


def _dotted_pairs(chords: list) -> set:
    """The levels of a dotted figure and of the short note on its beam, where the print has them."""
    groups: dict[int, list] = {}
    for c in sorted(chords, key=lambda c: c.x):
        if c.beam is not None:
            groups.setdefault(c.beam, []).append(c)
    return {(a.level, b.level) for g in groups.values() for a, b in zip(g, g[1:]) if a.dots and b.level > max(a.level, b.span_level)}


def _lost_dot(chords: list, st: list[list], length: Fraction, checks: Counter, dotted: set = frozenset()) -> bool:
    """A figure of a dot and a short beam stands in the line, and the same figure stands without its dot: the short beam proves that the print lost the dot (P058, bar 22). The note keeps what is
    printed, and only its length counts the dot. Kept only when the line then adds up."""
    pairs = [(a, b) for a, b in zip(chords, chords[1:]) if a.beam is not None and a.beam == b.beam and b.level > max(a.level, b.span_level)]
    dotted = set(dotted) | {(a.level, b.level) for a, b in pairs if a.dots}  # the system can show the figure in another bar (dev9-00224)
    bare = [a for a, b in pairs if not a.dots and (a.level, b.level) in dotted]
    for n in range(1, len(bare) + 1):
        for pick in combinations(bare, n):
            for c in pick:
                c.lost_dot = True
            if _sum(st, {}) == length:
                checks["dot not printed"] += 1
                return True
            for c in pick:
                c.lost_dot = False
    return False


def _stray_dot(chords: list, st: list[list], length: Fraction, checks: Counter) -> bool:
    """A speck after a head reads as a dot (dev9-00016): a line too long, that adds up with no dot on the chords that stand in a beam with nothing shorter than them. Such a dot has no note
    to pay for it. Kept only when the line then adds up."""
    if _sum(st, {}) <= length:
        return False
    free = [c for c in chords if c.dots and c.beam is not None and not any(o.beam == c.beam and o.length < c.length / 2 for o in chords)]
    for n in range(1, min(len(free), 3) + 1):
        for pick in combinations(free, n):
            old = [c.dots for c in pick]
            for c in pick:
                c.dots = 0
            if _sum(st, {}) == length:
                checks["stray dot"] += 1
                return True
            for c, d in zip(pick, old):
                c.dots = d
    return False


def _length(s: list, factors: dict[int, Fraction]) -> Fraction:
    return min(c.length * factors.get(id(c), Fraction(1)) for c in s)


def _walk(st: list[list], cols: dict[int, int], placed: dict[int, Fraction], factors: dict[int, Fraction]) -> None:
    """The line that sets the time: its lengths, one after the other."""
    t = Fraction(0)
    for s in st:
        placed.setdefault(cols[id(s[0])], t)
        for c in s:
            c.time = t
        t += _length(s, factors)


def _column_walk(cs: list, cols: dict[int, int], lines: list[list], steps: list[list[list]], placed: dict[int, Fraction], factors: dict[int, Fraction]) -> None:
    """No line adds up, as when a line of music passes from stems up to stems down. The vertical lines are taken in order: the next one comes when the chord
    before a chord of it ends; with no such chord, at the first end after the last vertical line."""
    before: dict[int, list] = {}  # the step before, in its line
    for st in steps:
        for a, b in zip(st, st[1:]):
            for c in b:
                before[id(c)] = a
    by_col: dict[int, list] = {}
    for c in cs:
        by_col.setdefault(cols[id(c)], []).append(c)
    size = {id(c): len(st) for st in steps for s in st for c in s}
    t = Fraction(0)
    ends: list[Fraction] = []
    for n, col in enumerate(sorted(by_col)):
        if n:
            own = [(-size[id(c)], before[id(c)][0].time + _length(before[id(c)], factors)) for c in by_col[col] if id(c) in before and before[id(c)][0].time is not None]
            later = sorted(e for e in own if e[1] > t)
            if later:
                t = later[0][1]  # the line with the most chords knows the time best
            else:
                free = [e for e in ends if e > t]
                t = min(free) if free else t + Fraction(1, 4)
        placed[col] = t
        for c in by_col[col]:
            c.time = t
            ends.append(t + c.length * factors.get(id(c), Fraction(1)))


def _x_time(placed: dict[int, Fraction], xs: dict[int, float]):
    """Time as a function of x, from the vertical lines already placed: printed spacing is only a hint, so this serves to choose between readings, never to give a time."""
    pts = sorted((xs[c], float(t)) for c, t in placed.items() if c in xs)
    keep: list[tuple[float, float]] = []
    for x, t in pts:
        if not keep or (x > keep[-1][0] and t > keep[-1][1]):
            keep.append((x, t))
    if len(keep) < 2:
        return None
    xa = [p[0] for p in keep]
    ta = [p[1] for p in keep]
    return lambda x: float(np.interp(x, xa, ta))


def _place_line(st: list[list], cols: dict[int, int], placed: dict[int, Fraction], xs: dict[int, float], factors: dict[int, Fraction], fill: set[int], sp: float,
                soft: set[int] = frozenset()) -> None:
    """A line after the first: what stands on a vertical line already placed takes its time (what is printed together sounds together), and the parts between
    two such places are measured against the time they have. A rest stands anywhere in its time, and the short note of a dotted pair (a dotted note and the
    shorter note after it on its beam) starts when the dotted note ends; so a vertical line placed by a rest alone (``soft``) does not move that short note
    (P003: a corchea rest of the left hand under the semicorchea after a dotted corchea of the right hand)."""
    def inner(k: int) -> bool:
        """A chord inside its beam group: its place comes from the group. Heads of two hands that only pass close to each other are not on one vertical line (P055), and notes of a group stay equal
       ."""
        s = st[k][0]
        if s.beam is None or k == 0 or st[k - 1][0].beam != s.beam:
            return False
        return id(s) in factors or abs(xs[cols[id(s)]] - s.x) > PIN_SS * sp

    fixed = [k for k, s in enumerate(st) if cols[id(s[0])] in placed and not s[0].rest and not inner(k)]
    keep: list[int] = []
    for k in fixed:
        if cols[id(st[k][0])] in soft and keep and k >= 1 and _dotted_pair(st[k - 1], st[k]):
            a = keep[-1]
            if placed[cols[id(st[a][0])]] + sum((_length(s, factors) for s in st[a:k]), Fraction(0)) != placed[cols[id(st[k][0])]]:
                continue  # the short note of a dotted pair starts when the dotted note ends: the rest does not move it
        keep.append(k)
    fixed = keep
    x_of = _x_time(placed, xs)
    if not fixed or fixed[0] != 0:
        t0 = Fraction(0)
        if x_of is not None and st[0][0].x > min(xs.values()) + sp:
            t0 = _snap(x_of(st[0][0].x))
            if not fixed and END in placed:
                # a line that stands on no vertical line: what it adds up to, counted back from the end of the bar, is better than printed spacing when the two nearly agree (E02)
                back = placed[END] - sum((_length(s, factors) for s in st), Fraction(0))
                if back >= 0 and abs(float(back) - x_of(st[0][0].x)) <= BACK_MARGIN:
                    t0 = back
        first = fixed[0] if fixed else len(st)
        _lay(st, 0, first, t0, placed[cols[id(st[first][0])]] if fixed else placed.get(END), cols, placed, factors, fill, x_of, sp, xs, soft)
    for a, k in enumerate(fixed):
        nxt = fixed[a + 1] if a + 1 < len(fixed) else len(st)
        t1 = placed[cols[id(st[nxt][0])]] if nxt < len(st) else placed.get(END)
        _lay(st, k, nxt, placed[cols[id(st[k][0])]], t1, cols, placed, factors, fill, x_of, sp, xs, soft)


def _lay(st: list[list], a: int, b: int, t0: Fraction, t1: Fraction | None, cols: dict[int, int], placed: dict[int, Fraction], factors: dict[int, Fraction], fill: set[int],
         x_of, sp: float, xs: dict[int, float] | None = None, soft: set[int] = frozenset()) -> None:
    """The steps ``a`` to ``b`` of a line, in the time from ``t0`` to ``t1`` (None: open). When the steps leave part of that time free, the free time goes where the print puts
    it (:func:`_with_the_print`); ``xs`` and ``soft``: the x of the vertical lines placed so far, and those that hold only rests."""
    seg = st[a:b]
    if not seg:
        return
    b_is_pin = b < len(st)
    written = sum((_length(s, factors) for s in seg), Fraction(0))
    span = None if t1 is None else t1 - t0
    if span is not None and len(seg) > 1 and _length(seg[0], factors) == span == written - span and seg[1][0].x - seg[0][0].x <= BESIDE_SS * sp:
        # the first chord fills the time alone, and the others fill it together, starting right beside it: they run with it, a third line of music (E02)
        for c in seg[0]:
            c.time = t0
        placed.setdefault(cols[id(seg[0][0])], t0)
        seg = seg[1:]
        written = span
    elif span is not None and len(seg) > 1 and x_of is not None and _length(seg[0], factors) == span and 0 < written - span < span and abs(x_of(seg[1][0].x) - float(t1 - (written - span))) <= BACK_MARGIN:
        # the first chord fills the time alone, and the others are shorter than it and stand where they end with it: a second line of music that starts late, with no rest printed (dev9-00052)
        for c in seg[0]:
            c.time = t0
        placed.setdefault(cols[id(seg[0][0])], t0)
        seg = seg[1:]
        written, span = written - span, written - span
        t0 = t1 - written
    if span is not None and span > 0 and len(seg) > 1 and written != span:
        beamed = [c for s in seg for c in s if c.beam is not None]
        r = span / written
        if any(id(c) in fill for c in beamed) or _usual(r, seg) or _one_run(seg):
            for s in seg:
                for c in s:
                    factors[id(c)] = factors.get(id(c), Fraction(1)) * r
        elif span < written:
            wrong = _wrong_steps(seg, written - span, t0, x_of, factors)
            if wrong:
                t = t0
                for i, s in enumerate(seg):
                    for c in s:
                        c.time = t
                    placed.setdefault(cols[id(s[0])], t)
                    t += _length(s, factors) - wrong.get(i, 0)
                return
            if b_is_pin:
                for s in seg:
                    for c in s:
                        factors[id(c)] = factors.get(id(c), Fraction(1)) * r
        elif x_of is not None:
            _try_ratio(seg, t0, x_of, factors, sp)
    elif x_of is not None and len(seg) > 1 and span is None:
        _try_ratio(seg, t0, x_of, factors, sp)
    starts = _with_the_print(seg, t0, t1, cols, placed, factors, x_of, sp, xs, soft)
    for s, t in zip(seg, starts):
        for c in s:
            c.time = t
        placed.setdefault(cols[id(s[0])], t)


def _with_the_print(seg: list[list], t0: Fraction, t1: Fraction | None, cols: dict[int, int], placed: dict[int, Fraction], factors: dict[int, Fraction], x_of, sp: float,
                    xs: dict[int, float] | None, soft: set[int]) -> list[Fraction]:
    """The start of each step of a part of a line, one after the other from ``t0``. When they end before ``t1``, part of the time is free, and the line does not say where: a rest
    printed in another line, or a line of music that passes from one stem direction to the other. Laid from ``t0``, a chord can then sound with or before a chord of a vertical line
    that stands clearly to its left (plan 02b, phase 5b, P003: the 16th G3,Db4,Eb4 of the right hand under the negra Eb2,Eb3 of the left hand that stands 4 staff spaces before it,
    with the 8th rest and the 16th rest of the right hand between them). Then the free time goes before the steps the print places later: of the places that do not go against the
    print, the one nearest to the printed spacing, and the latest one among equals (the old reading, when it is one of them). The vertical lines placed so far decide only when they agree
    with the print at the first step of the part, whose time the line itself gives (Ballades p. 12: a right-hand chord read two negras late beside the first left-hand chord)."""
    lengths = [_length(s, factors) for s in seg]
    forward = [t0 + sum(lengths[:i], Fraction(0)) for i in range(len(seg))]
    if t1 is None or xs is None or len(seg) < 2 or forward[-1] + lengths[-1] >= t1:
        return forward
    own = {cols[id(s[0])] for s in seg}
    marks = [(xs[c], t) for c, t in placed.items() if c in xs and c != END and c not in soft and c not in own]

    def against(starts: list[Fraction]) -> bool:
        for s, t in zip(seg, starts):
            if all(c.rest for c in s):
                continue  # a rest stands anywhere in its time
            x = s[0].x
            if any((mx < x - BESIDE_SS * sp and mt >= t) or (mx > x + BESIDE_SS * sp and mt <= t) for mx, mt in marks):
                return True
        return False

    if not against(forward):
        return forward
    x0 = seg[0][0].x
    if any((abs(mx - x0) <= TOGETHER_SS * sp and mt != t0) or (mx < x0 - BESIDE_SS * sp and mt > t0) or (mx > x0 + BESIDE_SS * sp and mt < t0) for mx, mt in marks):
        return forward  # the vertical lines placed so far go against the print at the first step of this part, which the line itself places: they say nothing reliable here (Ballades p. 12)
    best = None
    for k in range(len(seg) - 1, -1, -1):  # the steps from k on end at t1
        back = t1 - sum(lengths[k:], Fraction(0))
        starts = forward[:k] + [back + sum(lengths[k:i], Fraction(0)) for i in range(k, len(seg))]
        if against(starts):
            continue
        miss = sum(abs(float(t) - x_of(s[0].x)) for s, t in zip(seg, starts)) if x_of is not None else 0.0
        if best is None or miss < best[0] - 1e-9:
            best = (miss, starts)
    return best[1] if best is not None else forward


def _dotted_pair(a: list, b: list) -> bool:
    """Two steps of a line that are a dotted pair: a dotted note, then a shorter note on its beam, with no tuplet."""
    x, y = a[0], b[0]
    return not x.rest and not y.rest and x.dots > 0 and x.beam is not None and x.beam == y.beam and y.length < x.length and not x.tuplet and not y.tuplet


def _one_run(seg: list[list]) -> bool:
    """All of it is one long run under one beam: a long run can take any ratio."""
    return all(c.run for s in seg for c in s if not c.rest) or (len(seg) >= LONG_RUN and len({s[0].beam for s in seg}) == 1 and seg[0][0].beam is not None)


def _wrong_steps(seg: list[list], over: Fraction, t0: Fraction, x_of, factors: dict[int, Fraction]) -> dict[int, Fraction]:
    """A part of a line that does not fill its time, with no tuplet to explain it, holds a figure read wrong: one flag or one beam too few or too many, or a dot. The notes before it stand where the
    line says and the notes after it stand where they end with the time: only that step is wrong, and the rest of the bar keeps its lengths. One flag first, then two figures, then a dot; among equals,
    the one that puts the notes nearest to where they are printed. Gives what each wrong step must lose."""
    lengths = [_length(s, factors) for s in seg]
    flags = FLAGS if over > 0 else tuple(1 / q for q in FLAGS)
    one = [{k: over} for k, ln in enumerate(lengths) if ln > over and (ln - over) / ln in flags]
    two = [{a: lengths[a] * (1 - p), b: lengths[b] * (1 - q)} for a, b in combinations(range(len(seg)), 2) for p in flags for q in flags if lengths[a] * (1 - p) + lengths[b] * (1 - q) == over]
    dots = [{k: over} for k, ln in enumerate(lengths) if ln > over and (ln - over) / ln == (Fraction(2, 3) if over > 0 else Fraction(3, 2))]
    held = [{k: over} for k, ln in enumerate(lengths) if ln > over and (ln - over) / ln == Fraction(1, 3)]
    plans = one or held or two or dots
    if not plans:
        return {}
    if x_of is None:
        return plans[-1]

    def misfit(w: dict[int, Fraction]) -> float:
        t, e = t0, 0.0
        for i, s in enumerate(seg):
            e += abs(float(t) - x_of(s[0].x))
            t += lengths[i] - w.get(i, 0)
        return e

    return min(reversed(plans), key=misfit)


def _usual(r: Fraction, seg: list[list]) -> bool:
    """Is ``r`` the ratio of a tuplet of this many notes?"""
    n = sum(1 for s in seg if not s[0].rest)
    return n >= 2 and r in (Fraction(2, 3), Fraction(4, 5), Fraction(4, 6), Fraction(4, 7), Fraction(8, 9), Fraction(8, 10), Fraction(8, 11), Fraction(8, 12))


def _try_ratio(seg: list[list], t0: Fraction, x_of, factors: dict[int, Fraction], sp: float) -> None:
    """A beam group that stands apart from the vertical lines of the other hand, with nothing to measure it against: the ratio whose times fall nearest to where
    it is printed. A triplet of which the last note is a rest, or a group that ends the bar, has only this."""
    def error(r: Fraction) -> float:
        t, e = t0, 0.0
        for s in seg:
            e += abs(float(t) - x_of(s[0].x))
            t += _length(s, factors) * r
        return e / len(seg)

    if not all(c.beam is not None for s in seg for c in s):
        return
    plain = error(Fraction(1))
    r, best = min(((r, error(r)) for r in (Fraction(2, 3), Fraction(4, 5), Fraction(4, 6))), key=lambda v: v[1])
    if plain > X_MARGIN and best * 1.5 < plain:
        for s in seg:
            for c in s:
                factors[id(c)] = factors.get(id(c), Fraction(1)) * r


def _snap(t: float) -> Fraction:
    return Fraction(round(t * 8), 8)


def _attach_graces(graces: list, chords: list, kind: dict[int, str], slot: dict[int, int], sp: float) -> None:
    """A decoration note takes the time of the next chord of its hand, and the order among the small notes before it."""
    timed = sorted((c for c in chords if c.time is not None), key=lambda c: (c.bar, c.x))
    groups: dict[int, list] = {}
    for g in sorted(graces, key=lambda c: (c.bar, c.x)):
        after = [c for c in timed if c.bar > g.bar or (c.bar == g.bar and c.x > g.x)]
        nxt = next((c for c in after if c.hand == g.hand), None) or (after[0] if after else None)
        if nxt is None:  # a small note at the end of a passage with no big note after it stays a timed note (plan, phase 8)
            last = [c for c in timed if c.hand == g.hand] or timed
            g.time = (last[-1].time + last[-1].length) if last else Fraction(0)
            g.trailing = True
            continue
        g.grace = True
        g.bar = nxt.bar
        g.time = nxt.time
        groups.setdefault(id(nxt), []).append(g)
    for gs in groups.values():
        # decoration notes in one vertical line sound together: two voices of small notes, stems up and down, in octaves (Scherzos p. 45)
        ks, k, x = [], -1, None
        for g in gs:
            if x is None or g.x - x > GRACE_TOGETHER_SS * sp:
                k, x = k + 1, g.x
            ks.append(k)
        for g, k in zip(gs, ks):
            kind[id(g)] = "acc" if ks[-1] == 0 else "unacc"
            slot[id(g)] = k
