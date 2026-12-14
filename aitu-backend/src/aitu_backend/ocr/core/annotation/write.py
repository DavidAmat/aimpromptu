# Copied from aitu-backend/ocr/aitu_ocr/annotation/write.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The writer of an annotation: `Annotation` -> text, one line per column or mark, tags in the order of the document."""

from __future__ import annotations

from .model import Annotation, Column, Head, Mark, Unit
from .normal import effective_counts, grupo_positions, short_counts

COUNT_MODES = ("short", "explicit", "keep")


def write(ann: Annotation, counts: str = "short") -> str:
    """The text of `ann`, ending with a newline. No comments, no empty lines.

    `counts`: "short" writes `b<id>` when the counts are those of the short form and `b<id>=<l>/<r>` otherwise;
    "explicit" writes the counts on every unit of a grupo; "keep" writes them as they are in the model (None is
    the short form), so that `parse(write(a, counts="keep")) == a` for every `a`.
    """
    if counts not in COUNT_MODES:
        raise ValueError(f"counts is one of {COUNT_MODES}, not {counts!r}")
    written: dict[int, tuple[int, int] | None] = {}
    if counts != "keep":
        resolved = effective_counts(ann)
        for positions in grupo_positions(ann).values():
            for pos, short in zip(positions, short_counts(positions)):
                for _, unit in pos.units:
                    value = resolved[id(unit)]
                    written[id(unit)] = None if counts == "short" and value == short else value
    out = [f"ann {ann.version}", _context(ann)]
    for line in ann.lines:
        if isinstance(line, Column):
            out.append(_column(line, written, counts == "keep"))
        else:
            out.append(_mark(line))
    return "\n".join(out) + "\n"


def _context(ann: Annotation) -> str:
    fields = [f"{s.name}={s.clef}{',small' if s.small else ''}" for s in ann.staves]
    return " ".join(["ctx", *fields, f"key={ann.key}"])


def head_text(head: Head) -> str:
    pre = "~" if head.tie else "=" if head.again else ""
    return f"{pre}{head.sign or ''}{head.letter}{head.octave}"


def unit_text(unit: Unit, counts: tuple[int, int] | None = None) -> str:
    """The text of one unit; `counts` are written as given (None: the short form)."""
    tokens = [",".join(head_text(h) for h in unit.heads) + f":{unit.figure}" + "." * unit.dots]
    if unit.stem:
        tokens.append(unit.stem)
    if unit.grupo is not None:
        tokens.append(
            f"b{unit.grupo}" + (f"={counts[0]}/{counts[1]}" if counts is not None else "")
        )
    if unit.number is not None:
        tokens.append(f"t{unit.number[0]}={unit.number[1]}")
    if unit.size:
        tokens.append(unit.size)
    if unit.trill:
        tokens.append(unit.trill[0] + (unit.trill[1] or ""))
    tokens.extend("@" + e for e in unit.extra)
    return " ".join(tokens)


def _column(col: Column, written: dict[int, tuple[int, int] | None], keep: bool) -> str:
    tokens = []
    for staff, units in col.parts.items():
        tokens.append(f"{staff}:")
        for unit in units:
            tokens.append(unit_text(unit, unit.counts if keep else written.get(id(unit))))
    return " ".join(tokens)


def _mark(mark: Mark) -> str:
    tokens = [mark.kind]
    if mark.staff is not None:
        tokens.append(mark.staff)
    if mark.value is not None:
        tokens.append(mark.value)
    tokens.extend("@" + e for e in mark.extra)
    return " ".join(tokens)
