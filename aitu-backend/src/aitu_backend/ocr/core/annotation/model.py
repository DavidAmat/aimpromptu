# Copied from aitu-backend/ocr/aitu_ocr/annotation/model.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The data model of an annotation (`.ann`), as written: nothing is computed here.

See context/implementations/08-ocr-best/08-annotation-format.md. Source line numbers (``line``) are kept on
columns and marks but never compared: two annotations are equal when their content is equal.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SIGNS = ("bb", "b", "n", "#", "x")  # the printed alteraciones, from low to high
LETTERS = "CDEFGAB"
FIGURES = (1, 2, 4, 8, 16, 32, 64)
CLEFS = ("treble", "bass", "alto", "tenor")
STEMS = ("up", "dn")
SIZES = ("gr", "gr/", "sm")
TRILLS = ("tr", "zz", "trzz")
BAR_KINDS = ("double", "final", "repeat-start", "repeat-end", "repeat-both")
OCTAVA_KINDS = ("8va", "8vb", "15ma", "15mb")
OCTAVA_ENDS = ("start", "end")
MARK_KINDS = ("bar", "clef", "key") + OCTAVA_KINDS + ("zzend", "rest")

# Líneas gruesas of a figure: corchea 1, semicorchea 2, fusa 3, semifusa 4 (0 for a negra or longer).
BEAMS = {8: 1, 16: 2, 32: 3, 64: 4}


@dataclass
class Head:
    letter: str  # "C" to "B", as read with the clef in force
    octave: int  # C4 is the Do central
    sign: str | None = None  # the printed alteración: "#", "b", "n", "x", "bb"
    tie: bool = False  # "~": a ligadura comes into this head across the bar line before it
    again: bool = False  # "=": a second stem on a head written earlier in the same part

    @property
    def step(self) -> int:
        """Diatonic number: 7 per octave, C0 is 0 (so C4 is 28)."""
        return self.octave * 7 + LETTERS.index(self.letter)

    @property
    def name(self) -> str:
        return f"{self.letter}{self.octave}"


@dataclass
class Unit:
    heads: list[Head]
    figure: int  # 1 redonda ... 64 semifusa
    dots: int = 0  # puntillos
    stem: str | None = None  # "up", "dn"
    grupo: int | None = None  # the id of b<id>
    # (left, right) of b<id>=<left>/<right>; None for the short form b<id>
    counts: tuple[int, int] | None = None
    number: tuple[int, int] | None = None  # (id, n) of t<id>=<n>
    size: str | None = None  # "gr", "gr/", "sm"
    trill: tuple[str, str | None] | None = None  # ("tr" | "zz" | "trzz", sign or None)
    extra: list[str] = field(default_factory=list)  # "@" fields, without the "@"


@dataclass
class Column:
    parts: dict[str, list[Unit]]  # pentagrama -> units, in the written order
    line: int | None = field(default=None, compare=False)


@dataclass
class Mark:
    kind: str  # "bar", "clef", "key", "8va", "8vb", "15ma", "15mb", "zzend", "rest"
    staff: str | None = None  # the pentagrama of clef, octava lines and zzend
    # bar: the kind or None; clef: the clef; key: "2#"; octava: "start" | "end"; rest: the figure and its
    # puntillos ("8", "16.") of a column of silencios (no head in any pentagrama; review 3)
    value: str | None = None
    extra: list[str] = field(default_factory=list)
    line: int | None = field(default=None, compare=False)


@dataclass
class Staff:
    name: str  # "U", "L", "X", "Y"
    clef: str  # the clef in force at the left edge of the crop
    small: bool = False


@dataclass
class Annotation:
    staves: list[Staff]  # from top to bottom
    key: str  # the armadura at the left edge: "0", "3b", "2#"
    lines: list[Column | Mark] = field(default_factory=list)
    version: int = 1

    @property
    def columns(self) -> list[Column]:
        return [x for x in self.lines if isinstance(x, Column)]

    @property
    def staff_names(self) -> list[str]:
        return [s.name for s in self.staves]
