# Copied from aitu-backend/ocr/aitu_ocr/second_pass/timing.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The onsets: every column gets a time, the columns of a compás in their written order, always (README.md, "Time").

Times are exact fractions of a negra until the notas de adorno, which are placed in ms.
"""

from __future__ import annotations

import math
from fractions import Fraction

from aitu_backend.sheet.sheet.data import FRAME_MS, GRACE_MS

from .model import INFO, WARNING, ColRec, Problem, UnitRec


#: A second voice on its own line that starts with the column before follows it by this much (negras).
VOICE_LAG = Fraction(1, 100)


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


def _rested(u: UnitRec, earlier: list[ColRec], prev: Fraction) -> Fraction | None:
    """When the last earlier unit of the pentagrama of ``u`` with its stem side (its voice) ends at or before the
    column before (``prev``): ``prev`` plus that unit's length (the guess of a silencio of its figure), else None."""
    if u.unit.stem is None:
        return None
    for c in reversed(earlier):
        same = [v for v in c.units if v.staff == u.staff and not v.grace and v.unit.stem == u.unit.stem]
        if same:
            v = min(same, key=lambda v: v.end)
            return prev + v.dur if v.end <= prev and v.dur > 0 else None
    return None


def _goes_on(v: UnitRec, grupo_stems) -> bool:
    """The unit stands in a grupo that has a later stem: its voice is not done."""
    return v.beam is not None and not any(v in stem for stem in grupo_stems[v.beam][-1:])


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
        staffs = {u.staff for c in timed for u in c.units if not u.grace}
        notes: list[ColRec] = []  # the columns with notes, in time
        waiting: list[ColRec] = []  # columns of silencios (review 3) before the next column with notes
        for c in timed:
            if c.rest is not None:
                waiting.append(c)
                continue
            t = start if not notes else _onset(c, notes, grupo_stems, problems)
            if waiting:
                t = _place_rests(waiting, notes[-1] if notes else None, t, start, notes, staffs, problems)
                waiting = []
            c.t = t
            notes.append(c)
        ends = [u.end for c in notes for u in c.units if not u.grace]
        end = max(ends, default=start)
        if waiting:  # silencios at the end of the compás
            end = max(end, _place_rests(waiting, notes[-1] if notes else None, None, start, notes, staffs, problems))
        start = end
        out.append(start)
    return out


def _place_rests(
    rests: list[ColRec],
    before: ColRec | None,
    after_t: Fraction | None,
    start: Fraction,
    notes: list[ColRec],
    staffs: set,
    problems: list[Problem],
) -> Fraction:
    """Times of a run of columns of silencios (`rest`, review 3) between the column with notes ``before`` (None: the
    start of the compás, ``start``) and the next one, which its own notes put at ``after_t`` (None: the end of the
    compás). Returns where the run ends: the next column starts there or later.

    The run starts at the earliest time a pentagrama of the compás has nothing sounding after ``before`` (a
    pentagrama with no note there is free at once) and its silencios follow one another by their figures; when the
    next column's own notes come later, the run ends at that column (a silencio not written, a negra rest beside a
    held note, comes before it: the Chopin rondó of review 3)."""
    total = sum((r.rest for r in rests), Fraction(0))
    if before is None:
        s = start
    else:
        t0 = before.t
        free = []
        for st in staffs:
            ends = [u.end for c in notes for u in c.units if u.staff == st and not u.grace and c.t <= t0 < u.end]
            free.append(max(ends, default=t0))
        s = min(free, default=t0)
        if after_t is not None:
            s = max(s, after_t - total)
        if s <= t0:
            s = t0 + min((u.dur for u in before.units if not u.grace and u.dur > 0), default=total)
            problems.append(
                Problem(
                    "time-guess",
                    INFO,
                    rests[0].ai,
                    rests[0].line,
                    f"the silencios after the column at {_q(t0)} negras start {_q(s)}: no pentagrama is free before",
                )
            )
    for r in rests:
        r.t = s
        s += r.rest
    return s if after_t is None else max(after_t, s)


def _onset(c: ColRec, earlier: list[ColRec], grupo_stems, problems: list[Problem]) -> Fraction:
    """The onset of a column that is not the first of its compás (README.md, "Time")."""
    prev = earlier[-1].t
    tight, bound = [], []
    for u in c.units:
        if u.grace:
            continue
        t, bounds = _candidates(u, earlier, grupo_stems)
        if (
            t is None
            and bounds
            and bounds[0] == prev
            and any(
                v.staff == u.staff and not v.grace and _goes_on(v, grupo_stems) for v in earlier[-1].units
            )
        ):
            # a second voice of the same pentagrama that starts with the column before (its own voice ends there) and
            # stands inside a grupo of the voice of that column, which goes on: on its own line, so a little after it
            bounds = [prev + VOICE_LAG, *bounds[1:]]
        if t is not None:
            tight.append(t)
        elif bounds:  # the first predecessor that ends after the column before, else the first one
            b = next((b for b in bounds if b > prev), bounds[0])
            rest = _rested(u, earlier, prev)
            if rest is not None and b > rest:
                # its own voice ended at or before the column before (a silencio, not written): it comes back after a
                # silencio of the figure of the note before it, not when a note of another voice ends (review 2)
                b = rest
            bound.append(b)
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
        nxt_col = next(
            (c for c in cols[j:] if c.compas == run[0].compas and not c.grace and c.rest is None), None
        )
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
