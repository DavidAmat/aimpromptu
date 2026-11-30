"""The data of the diff drawing (plan section 2.6), with no drawing code.

The drawing is of the READING (`Comparison.read`, canonical): every index refers to it, except the missing heads,
which are heads of `Comparison.truth` placed in the reading by the alignment.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aitu_ocr.annotation import Unit

from .compare import Comparison, HeadRef, ItemResult, _Side


@dataclass
class DiffHead:
    ref: HeadRef  # a head of the reading
    state: str  # "right", "wrong-place" (no match in the truth: red outline), "wrong-fields"
    fields: list[str] = field(default_factory=list)


@dataclass
class DiffUnit:
    column: int
    staff: str
    unit: int
    line: int | None
    stem_wrong: bool  # its stem and líneas gruesas are drawn red


@dataclass
class DiffMissing:
    truth: (
        HeadRef  # the head of the truth (column, unit and head indices refer to Comparison.truth)
    )
    unit: Unit  # its unit in the truth (to draw it)
    staff: str
    text: str
    read_column: int | None  # the reading column aligned with its truth column
    between: tuple[
        int | None, int | None
    ]  # else: the aligned reading columns before and after it (None: an edge)


@dataclass
class DiffMarks:
    heads: list[DiffHead]
    units: list[DiffUnit]
    missing: list[DiffMissing]
    marks: list[ItemResult]  # the wrong, missing and extra mark items


def diff_marks(c: Comparison) -> DiffMarks:
    R = _Side(c.read)
    extra = {(h.column, h.staff, h.unit, h.head) for h in c.extra_heads}
    heads: list[DiffHead] = []
    state_of: dict[int, DiffHead] = {}
    for h in R.heads:
        key = (h.ref.column, h.ref.staff, h.ref.unit, h.ref.head)
        res = c.read_heads.get(key)
        if res is None or key in extra:
            d = DiffHead(h.ref, "wrong-place")
        elif res.fields:
            d = DiffHead(h.ref, "wrong-fields", list(res.fields))
        else:
            d = DiffHead(h.ref, "right")
        heads.append(d)
        state_of[h.id] = d
    units: list[DiffUnit] = []
    for (ci, staff, ui), unit in R.units.items():
        ds = [state_of[h] for h in R.unit_heads[(ci, staff, ui)]]
        wrong = any("grupo" in d.fields or "figure" in d.fields for d in ds)
        if unit.grupo is not None and any(d.state == "wrong-place" for d in ds):
            wrong = True
        units.append(DiffUnit(ci, staff, ui, R.col_lines[ci], wrong))
    t_to_r = dict(c.pairs)
    missing: list[DiffMissing] = []
    for res in c.heads:
        if res.read is not None:
            continue
        ref = res.truth
        unit = c.truth.columns[ref.column].parts[ref.staff][ref.unit]
        if ref.column in t_to_r:
            missing.append(
                DiffMissing(ref, unit, ref.staff, ref.text, t_to_r[ref.column], (None, None))
            )
            continue
        before = [r for t, r in c.pairs if t < ref.column]
        after = [r for t, r in c.pairs if t > ref.column]
        missing.append(
            DiffMissing(
                ref,
                unit,
                ref.staff,
                ref.text,
                None,
                (before[-1] if before else None, after[0] if after else None),
            )
        )
    marks = [i for i in c.items if i.state != "right"]
    return DiffMarks(heads, units, missing, marks)
