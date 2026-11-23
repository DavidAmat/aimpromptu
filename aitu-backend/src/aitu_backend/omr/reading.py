"""The reading model: what every reader of a printed sheet gives (plan 02 section 6.1, phase 3).

A reading is a :class:`Reading`: one ``Sheet`` of the app's sheet package (``aitu_backend.sheet.sheet``) in its **bars view** (the printed sheet:
times in negras from the start, bars, dots, tuplets) plus what F1 does not carry:

* ``ties``: the notes that are the end of a tie (plan section 6.5). They are **not** in ``sheet.notes``: a tied note is
  not an onset, it is not pressed and does not sound. They are kept apart for the tie metric only.
* ``beam_levels``: the number of beams of a note when it differs from what its figure says (a corchea has 1 beam,
  a semicorchea 2 ...). Empty for almost every reading: the figure gives the level.
* ``boxes``: the box of each note head on the image the reading was made from, for the gallery overlays only
  (positions are never scored).
* ``source`` and ``meta``: who made the reading and from what.

Notes are named by :func:`note_key` (time, staff, MIDI key, grace slot): the extras survive any sorting and the F1
round trip. Two heads of one key at one time in one pentagrama (a unison of two voices) share a key; the extras of
such a pair are kept once, which is what the app draws (one head).

Storage: ``<stem>.f1`` (the F1 bars text of the sheet) and ``<stem>.json`` (the extras, :func:`save` /
:func:`load`); :func:`to_dict` / :func:`from_dict` hold both in one JSON object (the synthetic sets).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.common import figure_quarters
from aitu_backend.sheet.sheet.data import Note, Sheet

__all__ = ["Box", "Reading", "Tie", "beam_level", "from_dict", "load", "note_key", "save", "to_dict",
           "written_quarters"]

LEVEL_OF_FIGURE = {8: 1, 16: 2, 32: 3, 64: 4, 128: 5}


def note_key(n: Note) -> tuple:
    """The name of a note in a reading: ``(time as text, staff, MIDI, grace slot or -1)``."""
    return (str(n.time if n.time is not None else f"f{n.frame}"), n.staff, n.midi, n.gslot if n.grace else -1)


def written_quarters(n: Note) -> Fraction:
    """The full written length of a note in negras: dots and tuplet applied (a negra con punto lasts 3/2)."""
    q = figure_quarters(n.figure, n.dots)
    if n.tuplet:
        a, b = (int(x) for x in n.tuplet.split("/"))
        q = q * b / a
    return q


@dataclass
class Tie:
    """The end of a tie: a note of key ``midi`` in pentagrama ``staff`` drawn at ``time`` that does not sound (its
    first note, at ``start``, is the onset). ``length``: its written length, which the first note holds on (the user,
    2026-11-06; ``None`` when the source does not give it, and the first note keeps its own length). ``at`` and
    ``tgroup``: its place on the page and its tuplet, as on a note; like ``Note.at``, not stored."""

    time: Fraction
    staff: int
    midi: int
    start: Fraction | None = None
    length: Fraction | None = None
    at: tuple[float, float] | None = field(default=None, compare=False)
    tgroup: int | None = field(default=None, compare=False)

    def to_list(self) -> list:
        row = [str(self.time), self.staff, self.midi, None if self.start is None else str(self.start)]
        return row if self.length is None else row + [str(self.length)]

    @classmethod
    def from_list(cls, row: list) -> "Tie":
        return cls(Fraction(row[0]), int(row[1]), int(row[2]), None if row[3] is None else Fraction(row[3]),
                   Fraction(row[4]) if len(row) > 4 else None)


@dataclass
class Box:
    """A box on the image of the reading, in pixels: ``x0 y0 x1 y1`` (gallery overlays only)."""

    x0: float
    y0: float
    x1: float
    y1: float

    def to_list(self) -> list:
        return [round(v, 1) for v in (self.x0, self.y0, self.x1, self.y1)]


@dataclass
class Reading:
    sheet: Sheet
    ties: list[Tie] = field(default_factory=list)
    beam_levels: dict[tuple, int] = field(default_factory=dict)
    boxes: dict[tuple, Box] = field(default_factory=dict)
    source: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def level(self, n: Note) -> int:
        """Beams on the stem of ``n`` (0 for a note without a beam)."""
        return beam_level(n, self.beam_levels)


def beam_level(n: Note, levels: dict[tuple, int] | None = None) -> int:
    if n.beam is None or n.grace:
        return 0
    if levels:
        k = note_key(n)
        if k in levels:
            return levels[k]
    return LEVEL_OF_FIGURE.get(n.figure or 0, 0)


def as_reading(x: "Reading | Sheet") -> Reading:
    return x if isinstance(x, Reading) else Reading(sheet=x)


# ------------------------------------------------------------------ storage


def _key_text(k: tuple) -> str:
    return "|".join(str(v) for v in k)


def _key_of(text: str) -> tuple:
    t, staff, midi, slot = text.split("|")
    return (t, int(staff), int(midi), int(slot))


def to_dict(r: Reading) -> dict[str, Any]:
    out: dict[str, Any] = {"f1": f1.write(r.sheet, mode="bars"), "source": r.source}
    if r.ties:
        out["ties"] = [t.to_list() for t in r.ties]
    if r.beam_levels:
        out["beam_levels"] = {_key_text(k): v for k, v in r.beam_levels.items()}
    if r.boxes:
        out["boxes"] = {_key_text(k): b.to_list() for k, b in r.boxes.items()}
    if r.meta:
        out["meta"] = r.meta
    return out


def from_dict(d: dict[str, Any]) -> Reading:
    return Reading(sheet=f1.read(d["f1"]), ties=[Tie.from_list(t) for t in d.get("ties", [])],
                   beam_levels={_key_of(k): int(v) for k, v in d.get("beam_levels", {}).items()},
                   boxes={_key_of(k): Box(*v) for k, v in d.get("boxes", {}).items()},
                   source=d.get("source", ""), meta=d.get("meta", {}))


def save(r: Reading, stem: Path) -> None:
    """``<stem>.f1`` (F1 bars) and ``<stem>.json`` (the extras)."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    d = to_dict(r)
    stem.with_suffix(".f1").write_text(d.pop("f1"))
    stem.with_suffix(".json").write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")


def load(stem: Path) -> Reading:
    stem = Path(stem)
    side = stem.with_suffix(".json")
    d = json.loads(side.read_text()) if side.exists() else {}
    d["f1"] = stem.with_suffix(".f1").read_text()
    return from_dict(d)
