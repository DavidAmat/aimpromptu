# Copied from aitu-backend/ocr/aitu_ocr/annotation/normal.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The counts of the short form (section 5.2), `resolve` and the canonical form of an annotation."""

from __future__ import annotations

import copy
from dataclasses import dataclass

from .model import BEAMS, SIGNS, Annotation, Column, Unit


@dataclass
class Position:
    """One stem of a grupo: its column, and its units there (two when the stem crosses two pentagramas)."""

    column: int  # index in ann.columns
    line: int | None
    units: list[tuple[str, Unit]]  # (pentagrama, unit)


def grupo_positions(ann: Annotation) -> dict[int, list[Position]]:
    """For every grupo id, its stems from left to right. Units of one grupo in one column are one stem."""
    out: dict[int, list[Position]] = {}
    for ci, col in enumerate(ann.columns):
        for staff, units in col.parts.items():
            for unit in units:
                if unit.grupo is None:
                    continue
                positions = out.setdefault(unit.grupo, [])
                if positions and positions[-1].column == ci:
                    positions[-1].units.append((staff, unit))
                else:
                    positions.append(Position(ci, col.line, [(staff, unit)]))
    return out


def short_counts(positions: list[Position]) -> list[tuple[int, int]]:
    """The counts that the short form `b<id>` gives to each stem of one grupo (section 5.2).

    A grupo of one stem gets (0, 0): the short form cannot say where its líneas gruesas go.
    """
    beams = [BEAMS.get(p.units[0][1].figure, 0) for p in positions]
    if len(beams) == 1:
        return [(0, 0)]
    out = []
    for i, n in enumerate(beams):
        if i == 0:
            out.append((0, n))
        elif i == len(beams) - 1:
            out.append((n, 0))
        else:
            out.append((min(n, beams[i - 1]), min(n, beams[i + 1])))
    return out


def effective_counts(ann: Annotation) -> dict[int, tuple[int, int]]:
    """id(unit) -> its counts: the written ones, else those of the short form."""
    out: dict[int, tuple[int, int]] = {}
    for positions in grupo_positions(ann).values():
        for pos, short in zip(positions, short_counts(positions)):
            for _, unit in pos.units:
                out[id(unit)] = unit.counts if unit.counts is not None else short
    return out


def resolve(ann: Annotation) -> Annotation:
    """A copy where every unit of a grupo has its counts."""
    out = copy.deepcopy(ann)
    counts = effective_counts(out)
    for col in out.columns:
        for units in col.parts.values():
            for unit in units:
                if unit.grupo is not None:
                    unit.counts = counts[id(unit)]
    return out


def _head_key(head) -> tuple:
    return (head.step, SIGNS.index(head.sign) if head.sign in SIGNS else 2.5, head.again, head.tie)


def _unit_key(unit: Unit) -> tuple:
    return (
        any(h.again for h in unit.heads),
        tuple(_head_key(h) for h in unit.heads),
        unit.figure,
        unit.dots,
        unit.stem or "",
        unit.size or "",
    )


def canonical(ann: Annotation) -> Annotation:
    """The one normal form of an annotation.

    - the counts of every unit of a grupo are resolved;
    - the heads of a unit go from low to high (then by sign: bb, b, n, none, #, x);
    - the parts of a column follow the order of the context (unknown pentagramas after, by name);
    - the units of a part: units with no `=` head first, then by their heads compared from the lowest one
      (by place, then sign), then by figure, puntillos, stem side and size; equal keys keep their written order;
    - grupo ids and number ids are renumbered from 1 in the order of first appearance (columns from left to
      right, parts, units);
    - tags are written in the order of the document by `write`; `@` fields, marks and their order are kept.
    """
    out = resolve(ann)
    order = {name: i for i, name in enumerate(out.staff_names)}
    grupo_ids: dict[int, int] = {}
    number_ids: dict[int, int] = {}
    for i, line in enumerate(out.lines):
        if not isinstance(line, Column):
            continue
        parts = {}
        for staff in sorted(line.parts, key=lambda s: (order.get(s, len(order)), s)):
            units = line.parts[staff]
            for unit in units:
                unit.heads.sort(key=_head_key)
            parts[staff] = sorted(units, key=_unit_key)
        out.lines[i] = Column(parts=parts, line=line.line)
        for units in parts.values():
            for unit in units:
                if unit.grupo is not None:
                    unit.grupo = grupo_ids.setdefault(unit.grupo, len(grupo_ids) + 1)
                if unit.number is not None:
                    nid = number_ids.setdefault(unit.number[0], len(number_ids) + 1)
                    unit.number = (nid, unit.number[1])
    return out
