"""The edits of the musical checks (README section 2): `apply(ann_text, edits) -> new_ann_text`.

Every address of an edit refers to the annotation given to `apply`: the addresses are resolved on that model first, then the changes are made
in three passes (in place: place, sign, figure, dots, clef; insertions: add-head, add-unit, add-column, add-mark; removals: remove-head,
remove-mark), so the order of the list does not matter, except between insertions of the same gap (they go in list order).

Choices where the README was not exact:

- a result is refused when the validator reports more *errors* of some code than the given annotation had (warnings are not refused here;
  `plant` refuses new warnings too);
- two edits of the same field of one head (`place`, `sign`, `remove-head`) or unit (`figure`, `dots`), two of one mark (`remove-mark`) or
  of one clef (`clef` with the same pentagrama and `at`) are refused; so is an edit of a head, a unit (all its heads) or a clef mark that
  another edit of the list removes (README section 2, orchestrator's change of 2026-12-12);
- `add-column` and `add-mark` with `before` = the number of columns append at the very end of the lines (after the trailing marks);
- the result is written with the counts of the model as they are (`write(counts="keep")`): lines that do not change keep their counts as
  written, comments are lost.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from aitu_ocr.annotation import Annotation, Column, Head, Mark, Unit, parse_all, validate, write
from aitu_ocr.annotation.model import BEAMS, FIGURES, LETTERS, SIGNS
from aitu_ocr.annotation.normal import effective_counts, grupo_positions, short_counts
from aitu_ocr.annotation.parse import AnnError, _parse_head
from aitu_ocr.annotation.places import BOTTOM_LINE, place
from aitu_ocr.annotation.write import head_text, unit_text


class EditError(ValueError):
    """An edit that is not in the list, an address that does not exist, or a result that does not parse or validate."""


# op -> (required fields, optional fields); the types are checked in `_resolve`
OPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "place": (("column", "pentagrama", "unit", "head", "to"), ()),
    "sign": (("column", "pentagrama", "unit", "head", "to"), ()),
    "figure": (("column", "pentagrama", "unit", "to"), ()),
    "dots": (("column", "pentagrama", "unit", "to"), ()),
    "add-head": (("column", "pentagrama", "unit", "head"), ()),
    "remove-head": (("column", "pentagrama", "unit", "head"), ()),
    "again": (("column", "pentagrama", "unit", "head"), ()),
    "add-unit": (("column", "pentagrama", "unit"), ()),
    "add-column": (("before", "text"), ()),
    "remove-mark": (("line",), ()),
    "add-mark": (("before", "text"), ()),
    "clef": (("pentagrama", "at", "to"), ()),
}
_PLACE = re.compile(r"^([A-G])(\d)$")
_CTX = "ctx"


# ---------------------------------------------------------------------------------------------------------------- texts


def mark_text(mark: Mark) -> str:
    """The text of a mark line, as the writer writes it."""
    tokens = [mark.kind]
    if mark.staff is not None:
        tokens.append(mark.staff)
    if mark.value is not None:
        tokens.append(mark.value)
    tokens.extend("@" + e for e in mark.extra)
    return " ".join(tokens)


def column_text(col: Column) -> str:
    """The text of a column line (the counts of the units as they are written in the model)."""
    tokens: list[str] = []
    for staff, units in col.parts.items():
        tokens.append(f"{staff}:")
        tokens.extend(unit_text(u, u.counts) for u in units)
    return " ".join(tokens)


def insert_index(heads: list[Head], head: Head) -> int:
    """Where a head goes in a unit: after the last head (not `=`) that is not higher, so that the heads go from low to high."""
    pos = 0
    for i, h in enumerate(heads):
        if not h.again and h.step <= head.step:
            pos = i + 1
    return pos


def bottom_step(clef: str) -> int:
    letter, octave = BOTTOM_LINE[clef]
    return octave * 7 + LETTERS.index(letter)


def rename_for_clef(head: Head, old: str, new: str) -> tuple[str, int]:
    """The letter and octave that keep the place of `head` (read with `old`) when it is read with `new`."""
    step = head.step - bottom_step(old) + bottom_step(new)
    if step < 0 or step // 7 > 9:
        raise EditError(f"the head {head.name} read with {new} instead of {old} is out of the octaves 0 to 9")
    return LETTERS[step % 7], step // 7


# ---------------------------------------------------------------------------------------------------------------- resolve


def _int(e: dict, key: str, lo: int | None = None, hi: int | None = None) -> int:
    v = e.get(key)
    if isinstance(v, bool) or not isinstance(v, int):
        raise EditError(f"{e.get('op')}: `{key}` is an integer: {e!r}")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise EditError(f"{e.get('op')}: `{key}`={v} is out of 0..{hi}: {e!r}")
    return v


def _str(e: dict, key: str) -> str:
    v = e.get(key)
    if not isinstance(v, str) or not v:
        raise EditError(f"{e.get('op')}: `{key}` is a text: {e!r}")
    return v


def _column(ann: Annotation, e: dict) -> Column:
    cols = ann.columns
    ci = _int(e, "column")
    if not 0 <= ci < len(cols):
        raise EditError(f"{e['op']}: the column {ci} does not exist ({len(cols)} columns)")
    return cols[ci]


def _unit(ann: Annotation, e: dict) -> Unit:
    col = _column(ann, e)
    staff = _str(e, "pentagrama")
    if staff not in col.parts:
        raise EditError(f"{e['op']}: the column {e['column']} has no part {staff}")
    ui = _int(e, "unit")
    units = col.parts[staff]
    if not 0 <= ui < len(units):
        raise EditError(f"{e['op']}: the part {staff} of the column {e['column']} has no unit {ui}")
    return units[ui]


def _head(ann: Annotation, e: dict) -> tuple[Unit, Head]:
    unit = _unit(ann, e)
    hi = _int(e, "head")
    if not 0 <= hi < len(unit.heads):
        raise EditError(f"{e['op']}: the unit {e['unit']} has no head {hi}")
    return unit, unit.heads[hi]


def _anchor(ann: Annotation, e: dict) -> Column | None:
    n = len(ann.columns)
    before = _int(e, "before")
    if not 0 <= before <= n:
        raise EditError(f"{e['op']}: `before`={before} is out of 0..{n}")
    return ann.columns[before] if before < n else None


def _parse_line(text: str, what: str):
    ann, errors = parse_all("ann 1\nctx U=treble L=bass X=bass Y=bass key=0\n" + text)
    if ann is None or errors or len(ann.lines) != 1:
        raise EditError(f"{what}: `{text}` is not one line: {errors[0] if errors else 'no line'}")
    return ann.lines[0]


def _clef_region(ann: Annotation, staff: str, at: Any) -> tuple[Mark | None, str, list[Head]]:
    """(the clef mark or None for the ctx, the clef in force there, the heads read with it)."""
    start = None
    if at == _CTX:
        if staff not in ann.staff_names:
            raise EditError(f"clef: the context has no pentagrama {staff}")
        clef = next(s.clef for s in ann.staves if s.name == staff)
        begin = -1
    else:
        if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < len(ann.lines):
            raise EditError(f"clef: `at` is \"ctx\" or the line of a clef mark, not {at!r}")
        start = ann.lines[at]
        if not isinstance(start, Mark) or start.kind != "clef" or start.staff != staff:
            raise EditError(f"clef: the line {at} is not a clef mark of {staff}")
        clef = start.value
        begin = at
    heads: list[Head] = []
    for line in ann.lines[begin + 1 :]:
        if isinstance(line, Mark):
            if line.kind == "clef" and line.staff == staff:
                break
            continue
        for unit in line.parts.get(staff, []):
            heads.extend(unit.heads)
    return start, clef, heads


def _claim(claims: set, key: tuple, e: dict) -> None:
    if key in claims:
        raise EditError(f"two edits of the same {key[0]}: {e!r}")
    claims.add(key)


def apply(ann_text: str, edits: list[dict]) -> str:
    """The text of the annotation with `edits` made (section 2 of the README). Raises `EditError`."""
    ann, errors = parse_all(ann_text)
    if ann is None or errors:
        raise EditError(f"the annotation does not parse: {errors[0] if errors else 'empty'}")
    if not isinstance(edits, (list, tuple)):
        raise EditError("the edits are a list")
    base = _error_codes(ann)
    eff0 = effective_counts(ann)

    claims: set = set()
    place_ops: list[tuple[Head, str, int]] = []
    sign_ops: list[tuple[Head, str | None]] = []
    figure_ops: list[tuple[Unit, int]] = []
    dots_ops: list[tuple[Unit, int]] = []
    clef_ops: list[tuple[Mark | None, str, str, list[tuple[Head, str, int]]]] = []  # mark (None: ctx), staff, new clef, renames
    add_heads: list[tuple[Unit, Head]] = []
    add_units: list[tuple[Column, str, Unit]] = []
    add_lines: list[tuple[Column | None, Column | Mark]] = []
    rm_heads: list[tuple[Column, str, Unit, Head]] = []
    again_ops: list[tuple[Column, str, int, Head]] = []  # column, part, index of the unit, head
    rm_marks: list[Mark] = []

    for e in edits:
        if not isinstance(e, dict):
            raise EditError(f"an edit is a dict: {e!r}")
        op = e.get("op")
        if op not in OPS:
            raise EditError(f"unknown op {op!r}: the ops are {', '.join(OPS)}")
        for field in OPS[op][0]:
            if field not in e:
                raise EditError(f"{op}: the field `{field}` is missing: {e!r}")
        if op in ("place", "sign", "remove-head", "again"):
            col = _column(ann, e)
            unit, head = _head(ann, e)
            _claim(claims, (op, id(head)), e)
            if op == "place":
                m = _PLACE.match(e["to"]) if isinstance(e["to"], str) else None
                if not m:
                    raise EditError(f"place: `to` is a letter and an octave (`D5`): {e!r}")
                place_ops.append((head, m.group(1), int(m.group(2))))
            elif op == "sign":
                if e["to"] is not None and e["to"] not in SIGNS:
                    raise EditError(f"sign: `to` is one of {', '.join(SIGNS)} or null: {e!r}")
                sign_ops.append((head, e["to"]))
            elif op == "again":
                part = col.parts[e["pentagrama"]]
                if not any(
                    not h.again and (h.letter, h.octave) == (head.letter, head.octave) for u in part[: e["unit"]] for h in u.heads
                ):
                    raise EditError(f"again: no head {head.name} in an earlier unit of the part: {e!r}")
                again_ops.append((col, e["pentagrama"], e["unit"], head))
            else:
                rm_heads.append((col, e["pentagrama"], unit, head))
        elif op in ("figure", "dots"):
            unit = _unit(ann, e)
            _claim(claims, (op, id(unit)), e)
            to = e["to"]
            if isinstance(to, bool) or not isinstance(to, int):
                raise EditError(f"{op}: `to` is an integer: {e!r}")
            if op == "figure":
                if to not in FIGURES:
                    raise EditError(f"figure: `to` is one of {FIGURES}: {e!r}")
                figure_ops.append((unit, to))
            else:
                if to not in (0, 1, 2):
                    raise EditError(f"dots: `to` is 0, 1 or 2: {e!r}")
                dots_ops.append((unit, to))
        elif op == "add-head":
            unit = _unit(ann, e)
            text = _str(e, "head")
            try:
                head = _parse_head(0, text, text)
            except AnnError as exc:
                raise EditError(f"add-head: `{text}` is not a head: {exc.message}") from None
            add_heads.append((unit, head))
        elif op == "add-unit":
            col = _column(ann, e)
            staff = _str(e, "pentagrama")
            if staff not in ann.staff_names:
                raise EditError(f"add-unit: the context has no pentagrama {staff}")
            line = _parse_line("U: " + _str(e, "unit"), "add-unit")
            if not isinstance(line, Column) or len(line.parts.get("U", [])) != 1 or len(line.parts) != 1:
                raise EditError(f"add-unit: `unit` is the text of one unit: {e!r}")
            add_units.append((col, staff, line.parts["U"][0]))
        elif op == "add-column":
            anchor = _anchor(ann, e)
            line = _parse_line(_str(e, "text"), "add-column")
            if not isinstance(line, Column):
                raise EditError(f"add-column: `text` is a column line: {e!r}")
            add_lines.append((anchor, line))
        elif op == "add-mark":
            anchor = _anchor(ann, e)
            line = _parse_line(_str(e, "text"), "add-mark")
            if not isinstance(line, Mark):
                raise EditError(f"add-mark: `text` is a mark line: {e!r}")
            add_lines.append((anchor, line))
        elif op == "remove-mark":
            li = _int(e, "line")
            if not 0 <= li < len(ann.lines) or not isinstance(ann.lines[li], Mark):
                raise EditError(f"remove-mark: the line {li} is not a mark")
            _claim(claims, ("mark", li), e)
            rm_marks.append(ann.lines[li])
        else:  # clef
            staff = _str(e, "pentagrama")
            new = e["to"]
            if new not in BOTTOM_LINE:
                raise EditError(f"clef: `to` is one of {', '.join(BOTTOM_LINE)}: {e!r}")
            mark, old, heads = _clef_region(ann, staff, e["at"])
            _claim(claims, ("clef", staff, e["at"]), e)
            clef_ops.append((mark, staff, new, [(h, *rename_for_clef(h, old, new)) for h in heads]))

    removed_heads = {id(h) for _, _, _, h in rm_heads}
    removed_units = {id(u) for _, _, u, _ in rm_heads if all(id(h) in removed_heads for h in u.heads)}
    removed_marks = {id(m) for m in rm_marks}
    for head, *_ in place_ops + sign_ops + [(h,) for _, _, _, h in again_ops]:  # type: ignore[misc]
        if id(head) in removed_heads:
            raise EditError(f"an edit of the head {head.name} that another edit removes")
    for unit, _ in figure_ops + dots_ops:
        if id(unit) in removed_units:
            raise EditError("an edit of a unit that another edit removes")
    for mark, staff, *_ in clef_ops:
        if mark is not None and id(mark) in removed_marks:
            raise EditError(f"a clef edit of the mark of {staff} that another edit removes")

    # pass 1: in place
    for _, _, _, renames in clef_ops:
        for head, letter, octave in renames:
            head.letter, head.octave = letter, octave
    for mark, staff, new, _ in clef_ops:
        if mark is None:
            next(s for s in ann.staves if s.name == staff).clef = new
        else:
            mark.value = new
    for head, letter, octave in place_ops:
        head.letter, head.octave = letter, octave
    for head, sign in sign_ops:
        head.sign = sign
    for unit, to in dots_ops:
        unit.dots = to
    _figures(ann, figure_ops, eff0)
    for col, staff, ui, head in again_ops:  # last: after the place and sign edits of the same head
        part = col.parts[staff]
        earlier = [
            h for u in part[:ui] for h in u.heads if not h.again and (h.letter, h.octave) == (head.letter, head.octave)
        ]
        if not earlier:
            raise EditError(f"again: no head {head.name} in an earlier unit of the part")
        target = earlier[-1]
        if head.sign and not target.sign:
            target.sign = head.sign
        if head.tie and not target.tie:
            target.tie = True
        head.sign, head.tie, head.again = None, False, True

    # pass 2: insertions
    for unit, head in add_heads:
        unit.heads.insert(insert_index(unit.heads, head), head)
    for col, staff, unit in add_units:
        col.parts.setdefault(staff, []).append(unit)
        order = {n: i for i, n in enumerate(ann.staff_names)}
        col.parts = {s: col.parts[s] for s in sorted(col.parts, key=lambda s: (order.get(s, len(order)), s))}
    for anchor, line in add_lines:
        if anchor is None:
            ann.lines.append(line)
        else:
            ann.lines.insert(next(i for i, x in enumerate(ann.lines) if x is anchor), line)

    # pass 3: removals
    gone: dict[int, set[int]] = {}
    for col, staff, unit, head in rm_heads:
        gone.setdefault(id(unit), set()).add(id(head))
    touched = {id(col): col for col, _, _, _ in rm_heads}
    for col in touched.values():
        for staff in list(col.parts):
            kept = []
            for unit in col.parts[staff]:
                ids = gone.get(id(unit))
                if ids:
                    unit.heads = [h for h in unit.heads if id(h) not in ids]
                if unit.heads:
                    kept.append(unit)
            if kept:
                col.parts[staff] = kept
            else:
                del col.parts[staff]
    drop = {id(c) for c in touched.values() if not c.parts} | {id(m) for m in rm_marks}
    ann.lines = [x for x in ann.lines if id(x) not in drop]

    new_text = write(ann, counts="keep")
    new_ann, errors = parse_all(new_text)
    if new_ann is None or errors:
        raise EditError(f"the result does not parse: {errors[0] if errors else 'empty'}")
    worse = _error_codes(new_ann) - base
    if worse:
        shown = [str(p) for p in validate(new_ann) if p.level == "error" and p.code in worse][:3]
        raise EditError("the validator refuses the result: " + "; ".join(shown))
    return new_text


def _error_codes(ann: Annotation) -> Counter:
    return Counter(p.code for p in validate(ann) if p.level == "error")


# ---------------------------------------------------------------------------------------------------------------- figure


def _scaled(counts: tuple[int, int], old: int, new: int) -> tuple[int, int]:
    return tuple(new if c == old else min(c, new) for c in counts)  # type: ignore[return-value]


def _figures(ann: Annotation, figure_ops: list[tuple[Unit, int]], eff0: dict[int, tuple[int, int]]) -> None:
    """Change the figures; the counts of a unit of a grupo follow (scaled; the short form when it gives the same counts)."""
    changed: list[tuple[Unit, int, int]] = []  # unit, beams before, beams after
    for unit, to in figure_ops:
        old = unit.figure
        unit.figure = to
        if unit.grupo is not None and old != to and old in BEAMS and to in BEAMS:
            changed.append((unit, BEAMS[old], BEAMS[to]))
    if not changed:
        return
    ids = {id(u): (n_old, n_new) for u, n_old, n_new in changed}
    for positions in grupo_positions(ann).values():
        shorts = short_counts(positions)
        for k, (pos, short) in enumerate(zip(positions, shorts)):
            for _, unit in pos.units:
                if id(unit) not in ids:
                    continue
                n_old, n_new = ids[id(unit)]
                n = n_new
                scaled = _scaled(unit.counts if unit.counts is not None else eff0[id(unit)], n_old, n_new)
                if len(positions) > 1 and scaled == short:
                    unit.counts = None
                elif unit.counts is None and len(positions) > 1:
                    middle = 0 < k < len(positions) - 1
                    ok = max(short) == n and not (middle and max(short) < n)
                    unit.counts = None if ok else scaled
                else:
                    unit.counts = scaled
