# Copied from aitu-backend/ocr/aitu_ocr/annotation/places.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The place of a head on its pentagrama: 0 is the bottom line, +1 per line or space going up, negative below."""

from __future__ import annotations

from dataclasses import dataclass

from .model import LETTERS, Annotation, Column, Head, Unit

# The note on the bottom line of each clef: treble E4, bass G2, alto (C4 on the middle line) F3, tenor D3.
BOTTOM_LINE = {"treble": ("E", 4), "bass": ("G", 2), "alto": ("F", 3), "tenor": ("D", 3)}


def place(head: Head, clef: str) -> int:
    """The place of `head` read with `clef` (treble: E4 is 0, F5 is 8, C4 is -2)."""
    letter, octave = BOTTOM_LINE[clef]
    return head.step - (octave * 7 + LETTERS.index(letter))


def ledger_lines(p: int) -> int:
    """How many ledger lines a head at place `p` needs (0 on the pentagrama)."""
    if p > 8:
        return (p - 8) // 2
    if p < 0:
        return -p // 2
    return 0


@dataclass
class PlacedHead:
    line: int | None  # the source line of the column
    column: int  # index in ann.columns
    staff: str
    unit_index: int  # index of the unit in its part
    unit: Unit
    head: Head
    clef: str | None  # the clef in force; None for a pentagrama with no clef (not in the context)
    place: int | None


def placed_heads(ann: Annotation) -> list[PlacedHead]:
    """Every head of the annotation (also the `=` ones: see `head.again`), with the clef in force and its place.

    The clef of a pentagrama is the one of the context line, changed by each `clef` mark before the column.
    """
    clefs: dict[str, str] = {s.name: s.clef for s in ann.staves}
    out: list[PlacedHead] = []
    ci = -1
    for line in ann.lines:
        if not isinstance(line, Column):
            if line.kind == "clef" and line.staff is not None and line.value is not None:
                clefs[line.staff] = line.value
            continue
        ci += 1
        for staff, units in line.parts.items():
            clef = clefs.get(staff)
            for ui, unit in enumerate(units):
                for head in unit.heads:
                    p = place(head, clef) if clef in BOTTOM_LINE else None
                    out.append(PlacedHead(line.line, ci, staff, ui, unit, head, clef, p))
    return out
