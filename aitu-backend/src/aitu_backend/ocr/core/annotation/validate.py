# Copied from aitu-backend/ocr/aitu_ocr/annotation/validate.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The validator: the rules of the format that the parser does not check. It never raises."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .model import (
    BAR_KINDS,
    BEAMS,
    CLEFS,
    FIGURES,
    LETTERS,
    MARK_KINDS,
    OCTAVA_ENDS,
    OCTAVA_KINDS,
    SIGNS,
    SIZES,
    STEMS,
    TRILLS,
    Annotation,
    Column,
    Mark,
    Unit,
)
from .normal import grupo_positions, short_counts
from .places import ledger_lines, placed_heads
from .write import head_text, unit_text

ERROR = "error"
WARNING = "warning"
MAX_LEDGER = 8


@dataclass
class Problem:
    line: int | None
    level: str  # "error" or "warning"
    code: str
    message: str

    def __str__(self) -> str:
        where = f"line {self.line}" if self.line is not None else "?"
        return f"{where}: {self.level} {self.code}: {self.message}"


def validate(ann: Annotation) -> list[Problem]:
    """The problems of `ann`, sorted by line. Errors break a rule; warnings are likely mistakes."""
    problems: list[Problem] = []
    for check in (_values, _staves, _heads, _grupos, _numbers, _ties, _octavas, _wavy, _rests):
        try:
            check(ann, problems)
        except Exception as exc:  # a model built in code can hold anything; never raise
            problems.append(
                Problem(None, ERROR, "internal", f"{check.__name__[1:]} failed: {exc!r}")
            )
    problems.sort(key=lambda p: (p.line is None, p.line or 0))
    return problems


def _txt(unit: Unit) -> str:
    try:
        return unit_text(unit, unit.counts)
    except Exception:
        return repr(unit)


def _values(ann: Annotation, out: list[Problem]) -> None:
    """The values of a model built in code (the parser only makes valid ones)."""
    bad = lambda line, msg: out.append(Problem(line, ERROR, "bad-value", msg))  # noqa: E731
    if not re.match(r"^(?:0|[1-7][#b])$", str(ann.key)):
        bad(None, f"the armadura `{ann.key}` of the context is not 0, 1# to 7# or 1b to 7b")
    for s in ann.staves:
        if s.clef not in CLEFS:
            bad(None, f"the clef `{s.clef}` of `{s.name}` is not one of {', '.join(CLEFS)}")
    for line in ann.lines:
        if isinstance(line, Mark):
            ok = line.kind in MARK_KINDS
            if line.kind == "bar":
                ok = line.value is None or line.value in BAR_KINDS
            elif line.kind == "clef":
                ok = line.value in CLEFS and line.staff is not None
            elif line.kind == "key":
                ok = bool(re.match(r"^(?:0|[1-7][#b])$", str(line.value)))
            elif line.kind in OCTAVA_KINDS:
                ok = line.value in OCTAVA_ENDS and line.staff is not None
            elif line.kind == "zzend":
                ok = line.staff is not None
            elif line.kind == "rest":
                m = re.match(r"^(\d+)(\.*)$", str(line.value))
                ok = line.staff is None and bool(m) and int(m.group(1)) in FIGURES
            if not ok:
                bad(line.line, f"the mark `{line.kind} {line.staff} {line.value}` is not valid")
            continue
        for units in line.parts.values():
            for unit in units:
                msgs = []
                if not unit.heads:
                    msgs.append("it has no head")
                for h in unit.heads:
                    if (
                        h.letter not in LETTERS
                        or not isinstance(h.octave, int)
                        or not 0 <= h.octave <= 9
                    ):
                        msgs.append(
                            f"the head {h.letter}{h.octave} is not a letter C to B and an octave 0 to 9"
                        )
                    if h.sign is not None and h.sign not in SIGNS:
                        msgs.append(f"the sign `{h.sign}` is not one of {', '.join(SIGNS)}")
                    if h.tie and h.again:
                        msgs.append("a head takes `~` or `=`, not both")
                if unit.figure not in FIGURES:
                    msgs.append(f"the figure {unit.figure} is not one of {FIGURES}")
                if unit.stem is not None and unit.stem not in STEMS:
                    msgs.append(f"the stem side `{unit.stem}` is not up or dn")
                if unit.size is not None and unit.size not in SIZES:
                    msgs.append(
                        f"the size `{unit.size}` is not one of gr, gr/, sm (`gr` together with `sm` is not allowed: "
                        "a nota de adorno takes no time, a small note `sm` is played in time)"
                    )
                if unit.trill is not None and (
                    unit.trill[0] not in TRILLS or unit.trill[1] not in (None, *SIGNS)
                ):
                    msgs.append(f"the trino `{unit.trill}` is not tr, zz or trzz with a sign")
                if unit.counts is not None and unit.grupo is None:
                    msgs.append("it has counts but no grupo")
                for m in msgs:
                    bad(line.line, f"`{_txt(unit)}`: {m}")


PIANO_NAMES = ("U", "L", "X")


def _normal_names(ann: Annotation) -> list[str]:
    return [s.name for s in ann.staves if not s.small]


def third_staff(ann: Annotation) -> bool:
    """A línea of three pentagramas of the piano (format section 3): `U`, `L`, `X` of one size, from top to bottom.
    The notes of `X` are then played; a small pentagrama (an ossia) is not."""
    return _normal_names(ann)[:3] == list(PIANO_NAMES)


def _staff_names(ann: Annotation, out: list[Problem]) -> None:
    """The pentagramas of the piano (the ones of normal size) are `U`, `L` and a third `X`, from top to bottom; a
    small pentagrama takes `X`, else `Y`. A warning: the context is given with the crop."""
    normal = _normal_names(ann)
    if normal != list(PIANO_NAMES[: len(normal)]):
        out.append(
            Problem(
                2,
                WARNING,
                "staff-order",
                f"the context names the pentagramas of normal size `{' '.join(normal)}`: they are `U`, `L` and a third "
                "`X`, from top to bottom, whatever their clefs (two: `ctx U=treble L=bass key=0`; three: `ctx "
                "U=treble L=bass X=bass key=0`). A small pentagrama (an ossia) is `X` or `Y` with `,small`. Count "
                "the five-line sets of the crop before you name them",
            )
        )


def _staves(ann: Annotation, out: list[Problem]) -> None:
    _staff_names(ann, out)
    order = {name: i for i, name in enumerate(ann.staff_names)}
    named = " ".join(ann.staff_names)
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.staff is not None and line.staff not in order:
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "unknown-staff",
                        f"`{line.kind} {line.staff}`: the context names only {named}",
                    )
                )
            continue
        last = -1
        for staff in line.parts:
            if staff not in order:
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "unknown-staff",
                        f"`{staff}:`: the context names only {named}. Write only the pentagramas of the context",
                    )
                )
                continue
            if order[staff] < last:
                right = " ".join(
                    f"{s}:" for s in sorted(line.parts, key=lambda s: order.get(s, 99))
                )
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "part-order",
                        f"the parts go in the order of the context (top to bottom): {right}",
                    )
                )
                break
            last = order[staff]


def _heads(ann: Annotation, out: list[Problem]) -> None:
    for col in ann.columns:
        for staff, units in col.parts.items():
            for ui, unit in enumerate(units):
                steps = [h.step for h in unit.heads if not h.again]
                if steps != sorted(steps):
                    out.append(
                        Problem(
                            col.line,
                            WARNING,
                            "heads-order",
                            f"`{_txt(unit)}`: write the heads from the lowest to the highest",
                        )
                    )
                if len(set(steps)) != len(steps):
                    out.append(
                        Problem(
                            col.line,
                            WARNING,
                            "heads-twice",
                            f"`{_txt(unit)}`: a head is written twice in one unit. Two heads at one height are two "
                            "units (two voices), or one head with two stems (`=`)",
                        )
                    )
                if unit.figure == 1 and unit.stem is not None:
                    out.append(
                        Problem(
                            col.line,
                            WARNING,
                            "stem-whole",
                            f"`{_txt(unit)}`: a redonda (figure 1) has no stem: leave out `{unit.stem}`, or check the figure",
                        )
                    )
                for h in unit.heads:
                    if not h.again:
                        continue
                    earlier = [
                        other
                        for other in units[:ui]
                        if any(
                            not g.again and g.letter == h.letter and g.octave == h.octave
                            for g in other.heads
                        )
                    ]
                    found = bool(earlier)
                    if found and (unit.grupo is None or earlier[-1].grupo is None):
                        out.append(
                            Problem(
                                col.line,
                                ERROR,
                                "again-no-grupo",
                                f"`{head_text(h)}`: `=` is only for a head whose two stems both end on a grupo: "
                                "both units need a grupo tag (`b<id>`). A head on a grupo that also has a stem with "
                                "a gancho or a plain stem is written once, as a note of the grupo",
                            )
                        )
                    if not found:
                        out.append(
                            Problem(
                                col.line,
                                ERROR,
                                "again-no-head",
                                f"`{head_text(h)}`: `=` is a second stem on a head written earlier in this part of "
                                f"the column, and there is no {h.name} before it. Write the head first "
                                f"(`{h.name}:16 dn b1 ={h.name}:8 up b2`), or leave out `=` for a new head",
                            )
                        )
    for ph in placed_heads(ann):
        if ph.place is None or ph.head.again:
            continue
        n = ledger_lines(ph.place)
        if n > MAX_LEDGER:
            side = "above" if ph.place > 0 else "below"
            out.append(
                Problem(
                    ph.line,
                    WARNING,
                    "far-ledger",
                    f"`{head_text(ph.head)}` on `{ph.staff}` ({ph.clef}) needs {n} ledger lines {side} the pentagrama: "
                    "check the clef and the octave",
                )
            )


def _grupos(ann: Annotation, out: list[Problem]) -> None:
    small_staves = {s.name for s in ann.staves if s.small}
    for gid, positions in grupo_positions(ann).items():
        staves = {staff for pos in positions for staff, _ in pos.units}
        if staves & small_staves and staves - small_staves:
            small = " ".join(sorted(staves & small_staves))
            out.append(
                Problem(
                    positions[0].line,
                    WARNING,
                    "grupo-ossia",
                    f"the grupo b{gid} joins the small pentagrama {small} to a pentagrama of the piano: a small "
                    "pentagrama (an ossia) has its own grupos. A grupo may join any of the pentagramas U, L and X of "
                    "the same size",
                )
            )
        shorts = short_counts(positions)
        single = len(positions) == 1
        sizes = set()
        for k, (pos, short) in enumerate(zip(positions, shorts)):
            for staff, unit in pos.units:
                sizes.add(unit.size is not None)
                t = _txt(unit)
                if unit.stem is None:
                    if unit.size in ("gr", "gr/"):
                        out.append(
                            Problem(
                                pos.line,
                                WARNING,
                                "grupo-stem-grace",
                                f"`{t}`: write the stem side (`up` or `dn`) on every unit of a grupo",
                            )
                        )
                    else:
                        out.append(
                            Problem(
                                pos.line,
                                ERROR,
                                "grupo-stem",
                                f"`{t}`: every unit of a grupo has its stem side: add `up` or `dn`",
                            )
                        )
                if unit.figure not in BEAMS:
                    out.append(
                        Problem(
                            pos.line,
                            ERROR,
                            "grupo-figure",
                            f"`{t}`: a unit of a grupo has the figure of its líneas gruesas: 8 (1 línea), 16 (2), 32 (3) "
                            "or 64 (4), also when the head is hollow",
                        )
                    )
                    continue
                n = BEAMS[unit.figure]
                if single:
                    if unit.counts is None or unit.counts == (0, 0):
                        out.append(
                            Problem(
                                pos.line,
                                ERROR,
                                "grupo-single",
                                f"`{t}`: the grupo b{gid} has one unit. A grupo joins two or more stems; when it goes on "
                                f"outside the crop write the counts (`b{gid}=0/{n}` into the next compás, `b{gid}={n}/0` from "
                                "the compás before); a stem with ganchos and no línea gruesa has no `b` tag",
                            )
                        )
                        continue
                c = unit.counts if unit.counts is not None else short
                if unit.counts is None and 0 < k < len(positions) - 1 and max(c) < n:
                    out.append(
                        Problem(
                            pos.line,
                            ERROR,
                            "grupo-short-middle",
                            f"`{t}`: this unit has more líneas gruesas than the units on both sides, so it has a short "
                            f"línea gruesa: write the counts with the side where it points, as `b{gid}={n}/{c[1]}` (left) or "
                            f"`b{gid}={c[0]}/{n}` (right)",
                        )
                    )
                    continue
                if max(c) != n or min(c) < 0 or max(c) > 4:
                    out.append(
                        Problem(
                            pos.line,
                            ERROR,
                            "grupo-counts",
                            f"`{t}`: the counts {c[0]}/{c[1]} do not agree with the figure {unit.figure}: the larger count "
                            "is 1 for a corchea (8), 2 for a semicorchea (16), 3 for a fusa (32), 4 for a semifusa (64)",
                        )
                    )
            if len(pos.units) > 1:
                staffs = [s for s, _ in pos.units]
                first = pos.units[0][1]
                fc = first.counts if first.counts is not None else shorts[k]
                same = all(
                    u.figure == first.figure
                    and u.stem == first.stem
                    and (u.counts if u.counts is not None else shorts[k]) == fc
                    for _, u in pos.units[1:]
                )
                if len(set(staffs)) != len(staffs) or not same:
                    out.append(
                        Problem(
                            pos.line,
                            ERROR,
                            "grupo-column",
                            f"the grupo b{gid} has {len(pos.units)} units in this column. Two units of one grupo in one "
                            "column are one stem across two pentagramas: one unit in each part, with the same figure, "
                            "stem side and counts. Two stems in one column are in two grupos",
                        )
                    )
        if sizes == {True, False}:
            out.append(
                Problem(
                    positions[0].line,
                    WARNING,
                    "grupo-mixed-size",
                    f"the grupo b{gid} mixes small units (gr, gr/, sm) and normal ones: small notes joined by their "
                    "own líneas gruesas are a grupo of their own",
                )
            )


def _numbers(ann: Annotation, out: list[Problem]) -> None:
    seen: dict[int, int] = {}
    covers: dict[int, list[int | None]] = {}  # id -> the line of each unit under it
    for col in ann.columns:
        for units in col.parts.values():
            for unit in units:
                if unit.number is None:
                    continue
                nid, n = unit.number
                covers.setdefault(nid, []).append(col.line)
                if nid in seen and seen[nid] != n:
                    out.append(
                        Problem(
                            col.line,
                            ERROR,
                            "number-mixed",
                            f"`t{nid}={n}`: the number t{nid} was {seen[nid]} before. Every unit under one printed number "
                            "has the same `t<id>=<n>`; another printed number takes another id",
                        )
                    )
                seen.setdefault(nid, n)
    for nid, lines in covers.items():
        if len(lines) == 1:
            out.append(
                Problem(
                    lines[0],
                    WARNING,
                    "number-single",
                    f"`t{nid}={seen[nid]}` covers only one unit: a printed number covers the units under it: "
                    "write the tag on each of them",
                )
            )


def _ties(ann: Annotation, out: list[Problem]) -> None:
    since_bar: dict[str, int] = {}
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.kind == "bar":
                since_bar = {}
            continue
        for staff, units in line.parts.items():
            if since_bar.get(staff, 0) > 0:
                for unit in units:
                    for h in unit.heads:
                        if h.tie:
                            out.append(
                                Problem(
                                    line.line,
                                    WARNING,
                                    "tie-not-first",
                                    f"`{head_text(h)}`: `~` is a ligadura across the bar line just before the head, so the "
                                    f"head is in the first column of `{staff}` after a bar line or at the start of the crop. "
                                    "Other ligaduras are not written",
                                )
                            )
            since_bar[staff] = since_bar.get(staff, 0) + 1


def _octavas(ann: Annotation, out: list[Problem]) -> None:
    # staff -> (kind, "start" | "end") of its last octava mark
    state: dict[str, tuple[str, str]] = {}
    for line in ann.lines:
        if not isinstance(line, Mark) or line.kind not in OCTAVA_KINDS or line.staff is None:
            continue
        last = state.get(line.staff)
        if line.value == "start":
            if last is not None and last[1] == "start":
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "octava-twice",
                        f"`{line.kind} {line.staff} start`: an octava line of {line.staff} started before "
                        f"(`{last[0]} {line.staff} start`) and has no end: write `{last[0]} {line.staff} end` after its "
                        "last column",
                    )
                )
        elif line.value == "end":
            if last is not None and last[1] == "start" and last[0] != line.kind:
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "octava-kind",
                        f"`{line.kind} {line.staff} end`: the line that is open on {line.staff} is `{last[0]}`: "
                        f"`{last[0]} {line.staff} end`",
                    )
                )
            elif last is not None and last[1] == "end":
                out.append(
                    Problem(
                        line.line,
                        ERROR,
                        "octava-end-twice",
                        f"`{line.kind} {line.staff} end`: the octava line of {line.staff} ended before and no line "
                        "started since. Only the first end may close a line that started before the crop",
                    )
                )
        state[line.staff] = (line.kind, str(line.value))


def _wavy(ann: Annotation, out: list[Problem]) -> None:
    open_at: dict[str, int] = {}  # staff -> column index of its open wavy line (zz or trzz)
    ci = -1
    for line in ann.lines:
        if isinstance(line, Column):
            ci += 1
            for staff, units in line.parts.items():
                for unit in units:
                    if unit.trill is not None and unit.trill[0] in ("zz", "trzz"):
                        open_at[staff] = ci
            continue
        if line.kind != "zzend" or line.staff is None:
            continue
        start = open_at.pop(line.staff, None)
        if start is None:
            out.append(
                Problem(
                    line.line,
                    WARNING,
                    "zzend-alone",
                    f"`zzend {line.staff}`: no `zz` or `trzz` on {line.staff} before it. Right if the wavy line comes "
                    "from before the crop; else check the trino tag",
                )
            )
        elif start == ci:
            out.append(
                Problem(
                    line.line,
                    WARNING,
                    "zzend-empty",
                    f"`zzend {line.staff}` right after the column of its trino covers no column: a wavy line that does "
                    "not go past the next column needs no `zzend`",
                )
            )


def _rests(ann: Annotation, out: list[Problem]) -> None:
    """A column of silencios (`rest`, review 3) stands between grupos, never inside one: a silencio inside a grupo is
    not written (section 5.3)."""
    ids = [
        set()
        if isinstance(line, Mark)
        else {u.grupo for units in line.parts.values() for u in units if u.grupo is not None and u.size not in ("gr", "gr/")}
        for line in ann.lines
    ]
    for i, line in enumerate(ann.lines):
        if not isinstance(line, Mark) or line.kind != "rest":
            continue
        inside = set().union(*ids[:i]) & set().union(*ids[i + 1 :])
        if inside:
            out.append(
                Problem(
                    line.line,
                    WARNING,
                    "rest-in-grupo",
                    f"`rest {line.value}` stands inside the grupo b{min(inside)}: a silencio inside a grupo is not "
                    "written",
                )
            )
