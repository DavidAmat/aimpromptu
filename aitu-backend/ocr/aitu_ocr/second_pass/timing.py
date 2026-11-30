"""The onsets: every column gets a time, the columns of a compás in their written order, always (README.md, "Time").

Times are exact fractions of a negra until the notas de adorno, which are placed in ms.
"""

from __future__ import annotations

import math
from fractions import Fraction

from aitu_backend.sheet.sheet.data import FRAME_MS, GRACE_MS

from .model import INFO, WARNING, ColRec, Problem, UnitRec


def _candidates(
    u: UnitRec, earlier: list[ColRec], grupo_stems
) -> tuple[Fraction | None, list[Fraction]]:
    """(tight, bounds) for a unit: where the note before it in its voice ends.

    Tight: the stem before it in its grupo (no silencio is assumed inside a grupo). Bounds, in order: the last
    earlier unit of its pentagrama in the compás with its stem side, then the units of the last earlier column that
    holds its pentagrama (the one that ends first). A bound is a lower bound: the voice may rest after it.
    """
    if u.beam is not None:
        stems = grupo_stems[u.beam]
        k = next(i for i, s in enumerate(stems) if u in s)
        if k > 0 and stems[k - 1][0].col.t is not None:
            return stems[k - 1][0].end, []
    bounds = []
    if u.unit.stem is not None:
        for c in reversed(earlier):
            same = [
                v
                for v in c.units
                if v.staff == u.staff and not v.grace and v.unit.stem == u.unit.stem
            ]
            if same:
                bounds.append(min(v.end for v in same))
                break
    for c in reversed(earlier):
        same = [v for v in c.units if v.staff == u.staff and not v.grace]
        if same:
            bounds.append(min(v.end for v in same))
            break
    return None, bounds


def onsets(
    cols: list[ColRec], compases: int, grupo_stems, problems: list[Problem]
) -> list[Fraction]:
    """Give every column in time its onset `t` (negras). Returns the end of each compás (negras): the latest end of
    its units; the next compás starts there."""
    by_compas: dict[int, list[ColRec]] = {}
    for c in cols:
        by_compas.setdefault(c.compas, []).append(c)
    start = Fraction(0)
    out = []
    for k in range(max(compases, max(by_compas, default=-1) + 1)):
        timed = [c for c in by_compas.get(k, []) if not c.grace]
        for j, c in enumerate(timed):
            if j == 0:
                c.t = start
                continue
            c.t = _onset(c, timed[:j], grupo_stems, problems)
        ends = [u.end for c in timed for u in c.units if not u.grace]
        start = max(ends, default=start)
        out.append(start)
    return out


def _onset(c: ColRec, earlier: list[ColRec], grupo_stems, problems: list[Problem]) -> Fraction:
    """The onset of a column that is not the first of its compás (README.md, "Time")."""
    prev = earlier[-1].t
    tight, bound = [], []
    for u in c.units:
        if u.grace:
            continue
        t, bounds = _candidates(u, earlier, grupo_stems)
        if t is not None:
            tight.append(t)
        elif bounds:  # the first predecessor that ends after the column before, else the first one
            bound.append(next((b for b in bounds if b > prev), bounds[0]))
    later = [v.end for e in earlier for v in e.units if not v.grace and v.end > prev]
    nxt = min(later, default=prev + Fraction(1, 4))
    tight_after = sorted({e for e in tight if e > prev})
    bound_after = sorted({e for e in bound if e > prev})

    def conflict(t: Fraction, why: str) -> Fraction:
        problems.append(
            Problem(
                "time-conflict",
                WARNING,
                c.ai,
                c.line,
                f"{why}: the column is put at {_q(t)} negras (the column before is at {_q(prev)})",
            )
        )
        return t

    def says() -> str:
        parts = []
        if tight:
            parts.append("its grupos end at " + ", ".join(_q(e) for e in sorted(set(tight))))
        if bound:
            parts.append(
                "the notes before it end at " + ", ".join(_q(e) for e in sorted(set(bound)))
            )
        return " and ".join(parts)

    if tight_after:
        t = tight_after[0]
        if len(set(tight)) > 1 or any(b > t for b in bound):
            return conflict(t, says())
        return t
    if tight:
        if bound_after:
            return conflict(bound_after[-1], says())
        return conflict((prev + nxt) / 2, says() + ", not after the column before")
    if bound_after:
        return bound_after[
            -1
        ]  # a candidate at or before the column before is a voice that rests (a silencio)
    why = (
        says() + ", not after the column before"
        if bound
        else "no note before this column in its pentagramas"
    )
    problems.append(
        Problem(
            "time-guess",
            INFO,
            c.ai,
            c.line,
            f"{why}: it is put where the next note ends ({_q(nxt)} negras)",
        )
    )
    return nxt


def place_graces(cols: list[ColRec], ends: list[Fraction], quarter_ms: float) -> float:
    """The ms of every column (`ColRec.ms`), the notas de adorno included, and their `grace_after` and lengths.

    A run of grace columns (consecutive in reading order, in one compás) ends at the next column in time of the
    compás, or at the end of the compás; the k-th of n starts (n - k + 1) x 60 ms before that point and lasts 60 ms,
    unless the column before the run is nearer than n x 60 ms: then the run shares that gap in n + 1 equal parts.
    A nota de adorno with no note of its pentagrama after it in the compás is drawn after its note (`grace_after`).
    Returns the end of the passage in ms, everything moved later by whole 40 ms columns when a nota de adorno would
    start before 0."""
    for c in cols:
        if not c.grace:
            c.ms = float(c.t) * quarter_ms
            for u in c.units:
                if (
                    u.grace
                ):  # a nota de adorno that shares a column with a note of another pentagrama
                    u.len_ms = GRACE_MS
    i = 0
    while i < len(cols):
        if not cols[i].grace:
            i += 1
            continue
        j = i
        while j < len(cols) and cols[j].grace and cols[j].compas == cols[i].compas:
            j += 1
        run = cols[i:j]
        nxt_col = next((c for c in cols[j:] if c.compas == run[0].compas and not c.grace), None)
        if nxt_col is not None:
            nxt = nxt_col.ms
        else:
            nxt = float(ends[run[0].compas]) * quarter_ms
        prev = cols[i - 1].ms if i > 0 else None
        n = len(run)
        if prev is not None and n * GRACE_MS >= nxt - prev:
            step = (nxt - prev) / (n + 1)
            times = [prev + k * step for k in range(1, n + 1)]
        else:
            step = GRACE_MS
            times = [nxt - (n - k + 1) * GRACE_MS for k in range(1, n + 1)]
        for c, t in zip(run, times):
            c.ms = t
            for u in c.units:
                u.len_ms = step
        i = j
    # grace_after: no note in time of its pentagrama after it in the compás
    for c in cols:
        for u in c.units:
            if u.grace:
                u.grace_after = not any(
                    v.staff == u.staff and not v.grace
                    for d in cols[c.index + 1 :]
                    if d.compas == c.compas
                    for v in d.units
                )
    low = min((c.ms for c in cols), default=0.0)
    lead = math.ceil(-low / FRAME_MS - 1e-9) * FRAME_MS if low < 0 else 0.0
    for c in cols:
        c.ms += lead
    return float(ends[-1] if ends else 0) * quarter_ms + lead


def _q(t: Fraction) -> str:
    return str(t) if t.denominator != 1 else str(t.numerator)
