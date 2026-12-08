"""The data of the diff drawing (plan section 2.6), with no drawing code.

The drawing is of the READING (`Comparison.read`, canonical): every index refers to it, except the missing heads,
which are heads of `Comparison.truth` placed in the reading by the alignment.

Every coloured element carries its severity: `critical` (red: it changes what is played) or `minor` (orange: only the
drawing), see `compare.py`. A head of the reading is critical when it has no partner in the truth or a critical field,
minor when it has only minor fields or is the partner of a column shift (grupo apart); a unit is critical when a head
has a wrong figure, minor when only its grupo differs (a grupo unit with an unmatched head too).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aitu_ocr.annotation import Unit

from .compare import CRITICAL, MINOR, NONE, Comparison, HeadRef, ItemResult, _Side


@dataclass
class DiffHead:
    ref: HeadRef  # a head of the reading
    # "right", "wrong-place" (no partner in the truth: red outline), "wrong-fields", "shifted" (a column shift partner)
    state: str
    fields: list[str] = field(default_factory=list)  # the strict fields that differ (grupo included)
    severity: str = NONE  # of the head itself (grupo apart): "critical", "minor" or "none"
    critical: list[str] = field(default_factory=list)
    minor: list[str] = field(default_factory=list)


@dataclass
class DiffUnit:
    column: int
    staff: str
    unit: int
    line: int | None
    stem_wrong: bool  # its stem and líneas gruesas are coloured (red or orange, see `severity`)
    severity: str = NONE  # "critical" (red), "minor" (orange: only its grupo) or "none"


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
    marks: list[ItemResult]  # the wrong, missing and extra mark items (`.severity` on each), critical first


def diff_marks(c: Comparison) -> DiffMarks:
    R = _Side(c.read)
    extra = {(h.column, h.staff, h.unit, h.head) for h in c.extra_heads}
    heads: list[DiffHead] = []
    state_of: dict[int, DiffHead] = {}
    for h in R.heads:
        key = (h.ref.column, h.ref.staff, h.ref.unit, h.ref.head)
        res = c.read_heads.get(key)
        shifted = c.shift_heads.get(key)
        if shifted is not None:
            d = DiffHead(
                h.ref, "shifted", [], _severity(shifted), list(shifted.critical), list(shifted.minor)
            )
        elif res is None or key in extra:
            d = DiffHead(h.ref, "wrong-place", [], CRITICAL)
        elif res.fields:
            d = DiffHead(
                h.ref, "wrong-fields", list(res.fields), _severity(res), list(res.critical), list(res.minor)
            )
        else:
            d = DiffHead(h.ref, "right")
        heads.append(d)
        state_of[h.id] = d
    units: list[DiffUnit] = []
    for (ci, staff, ui), unit in R.units.items():
        ds = [state_of[h] for h in R.unit_heads[(ci, staff, ui)]]
        if any("figure" in d.critical for d in ds):
            sev = CRITICAL
        elif any("grupo" in d.fields for d in ds) or (
            unit.grupo is not None and any(d.state == "wrong-place" for d in ds)
        ):
            sev = MINOR
        else:
            sev = NONE
        units.append(DiffUnit(ci, staff, ui, R.col_lines[ci], sev != NONE, sev))
    t_to_r = dict(c.pairs)
    missing: list[DiffMissing] = []
    for res in c.heads:
        if res.partner is not None:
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
    marks.sort(key=lambda i: i.severity != CRITICAL)  # critical first (the sort is stable)
    return DiffMarks(heads, units, missing, marks)


def _severity(res) -> str:
    """The severity of a head with a partner, grupo apart."""
    return CRITICAL if res.critical else MINOR if res.minor else NONE
