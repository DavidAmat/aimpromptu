# Copied from aitu-backend/ocr/aitu_ocr/second_pass/model.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""What the second pass gives back (`Result`) and what it works on (the records of the walk)."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from aitu_backend.sheet.sheet.data import Note, Sheet

from aitu_backend.ocr.core.annotation.model import Head, Unit

#: The key of a head of the input: (annotation index, column index in ``ann.columns``, pentagrama, unit index in
#: its part, head index in its unit).
HeadKey = tuple[int, int, str, int, int]

ERROR, WARNING, INFO = "error", "warning", "info"


@dataclass
class Problem:
    kind: str  # see README.md, "Problems"
    level: str  # "error", "warning", "info"
    ann: int | None  # index of the annotation in the input list
    line: int | None  # source line in that annotation
    message: str

    def __str__(self) -> str:
        where = (
            ""
            if self.ann is None
            else f"#{self.ann}" + ("" if self.line is None else f":{self.line}")
        )
        return f"{self.level} {self.kind} {where}: {self.message}".replace(" :", ":")


@dataclass
class Sounding:
    midi: int
    on_ms: float
    len_ms: float
    hand: int  # the pentagrama: 1 U, 2 L, 3 X
    head: HeadKey


@dataclass
class Result:
    sheet: Sheet
    f1_text: str
    sounding: list[Sounding]
    pmn: dict[str, Any]
    problems: list[Problem]
    note_of: dict[HeadKey, Note]

    @property
    def errors(self) -> list[Problem]:
        return [p for p in self.problems if p.level == ERROR]


# ------------------------------------------------------------------ the records of the walk


@dataclass(eq=False)
class ColRec:
    index: int  # global, in reading order
    ai: int
    ci: int
    line: int | None
    compas: int
    units: list["UnitRec"] = field(default_factory=list)
    t: Fraction | None = None  # onset in negras (columns with a note in time)
    ms: float = 0.0
    frame: int = 0
    # a column of silencios (`rest`, review 3): its length in negras (the figure of its shortest silencio); no units
    rest: Fraction | None = None

    @property
    def grace(self) -> bool:
        """Every unit of the column is a nota de adorno: the column takes no time."""
        return self.rest is None and all(u.grace for u in self.units)


@dataclass(eq=False)
class UnitRec:
    ai: int
    ci: int
    staff: str  # "U", "L", "X"
    ui: int
    unit: Unit
    col: ColRec
    grace: bool
    dur: Fraction  # negras; 0 for a nota de adorno
    beam: int | None = None  # the global grupo
    counts: tuple[int, int] | None = None
    tgroup: int | None = None
    tuplet: str | None = None
    heads: list["HeadRec"] = field(default_factory=list)
    grace_after: bool = False
    len_ms: float = 0.0  # a nota de adorno: its length
    trill_end: float | None = None

    @property
    def end(self) -> Fraction:
        assert self.col.t is not None
        return self.col.t + self.dur


@dataclass(eq=False)
class HeadRec:
    key: HeadKey
    head: Head
    unit: UnitRec
    alter: int
    ottava: int
    of: "HeadRec | None" = None  # a ``=`` head: the head its second stem stands on
