# Copied from aitu-backend/ocr/aitu_ocr/segment/model.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The result of the segmenter for one page, and its JSON (spec in ``README.md``).

Every coordinate is in PDF points of the page as displayed (origin top left), rounded to 0.1 in the JSON.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["Bar", "Compas", "Linea", "PageSegments", "PentagramaSeg", "VERSION"]

VERSION = "seg-5"

Box = tuple[float, float, float, float]  # x0, y0, x1, y1


def _r(v: float) -> float:
    return round(float(v), 1)


def _box(b: Box) -> list[float]:
    return [_r(v) for v in b]


@dataclass
class Bar:
    x: float  # middle of the bar line (or of the group: double, final, repeat), at the middle of the línea
    kind: str  # start, none, normal, double, final, repeat-start, repeat-end, repeat-both
    x0: float = 0.0  # left and right edges of the group (with the strokes; dots are outside)
    x1: float = 0.0
    joined: bool = False  # drawn through the gap between the hands

    def to_json(self) -> dict:
        d = {"x": _r(self.x), "kind": self.kind}
        if self.kind != "none":
            d["x0"], d["x1"] = _r(self.x0), _r(self.x1)
            if self.joined:
                d["joined"] = True
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Bar":
        return cls(d["x"], d["kind"], d.get("x0", d["x"]), d.get("x1", d["x"]), d.get("joined", False))


@dataclass
class Compas:
    index: int  # in the línea, from 1
    number: int | None  # running index in the PDF, from 1 (None: earlier pages not segmented)
    box: Box  # x from the left bar line to the right one, y over the staff lines of the línea
    left: Bar
    right: Bar
    cont_prev: bool = False  # the compás began on the línea before (that one ended without a bar line)
    cont_next: bool = False  # the compás goes on in the next línea (this línea ends without a bar line)

    def to_json(self) -> dict:
        d = {"index": self.index, "number": self.number, "box": _box(self.box), "left": self.left.to_json(),
             "right": self.right.to_json()}
        if self.cont_prev:
            d["cont_prev"] = True
        if self.cont_next:
            d["cont_next"] = True
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Compas":
        return cls(d["index"], d.get("number"), tuple(d["box"]), Bar.from_json(d["left"]), Bar.from_json(d["right"]),
                   d.get("cont_prev", False), d.get("cont_next", False))


@dataclass
class PentagramaSeg:
    role: str  # upper, lower, single, extra
    extra: str | None  # for an extra: ossia, third, other-instrument, unknown
    x0: float
    x1: float
    y_left: list[float]  # y of the 5 lines (top to bottom) at x0
    y_right: list[float]  # at x1
    space: float  # staff space, points
    small: bool = False
    curve: list[list[float]] | None = None  # [[x, y top line, y bottom line], ...] when the lines bend

    def y(self, line: int, x: float) -> float:
        """y of a line (0 top .. 4 bottom) at x, on the straight line between the ends or on the curve."""
        if self.curve:
            xs = [c[0] for c in self.curve]
            import numpy as np
            top = float(np.interp(x, xs, [c[1] for c in self.curve]))
            bot = float(np.interp(x, xs, [c[2] for c in self.curve]))
            return top + (bot - top) * line / 4
        t = 0.0 if self.x1 == self.x0 else (x - self.x0) / (self.x1 - self.x0)
        return self.y_left[line] + (self.y_right[line] - self.y_left[line]) * t

    def to_json(self) -> dict:
        d = {"role": self.role}
        if self.role == "extra":
            d["extra"] = self.extra or "unknown"
        d.update({"x": [_r(self.x0), _r(self.x1)], "y_left": [_r(v) for v in self.y_left],
                  "y_right": [_r(v) for v in self.y_right], "space": round(float(self.space), 2)})
        if self.small:
            d["small"] = True
        if self.curve:
            d["curve"] = [[_r(v) for v in c] for c in self.curve]
        return d

    @classmethod
    def from_json(cls, d: dict) -> "PentagramaSeg":
        return cls(d["role"], d.get("extra"), d["x"][0], d["x"][1], d["y_left"], d["y_right"], d["space"],
                   d.get("small", False), d.get("curve"))


@dataclass
class Linea:
    index: int  # on the page, from 1, top to bottom
    number: int | None  # running index in the PDF
    system: int  # system on the page (two pianos: two líneas share one)
    box: Box  # the staff lines of all its pentagramas (x from the start of the línea to its end)
    ink: Box  # with the notes above and below, at most half way to the neighbour línea
    context: Box  # clefs + armadura (+ time signature)
    pentagramas: list[PentagramaSeg] = field(default_factory=list)
    compases: list[Compas] = field(default_factory=list)
    joined_by: str = ""
    flags: list[str] = field(default_factory=list)
    key: int | None = None  # the armadura: sharps (> 0) or flats (< 0), 0 none; None when unknown
    clefs: list[str | None] = field(default_factory=list)  # one per pentagrama, top to bottom (None: unknown)
    time_sig: bool = False  # a time signature in the context zone

    def to_json(self) -> dict:
        d = {"index": self.index, "number": self.number, "system": self.system, "box": _box(self.box),
             "ink": _box(self.ink), "context": _box(self.context), "key": self.key, "clefs": list(self.clefs),
             "time_sig": bool(self.time_sig), "joined_by": self.joined_by,
             "pentagramas": [p.to_json() for p in self.pentagramas], "compases": [c.to_json() for c in self.compases]}
        if self.flags:
            d["flags"] = self.flags
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Linea":
        return cls(d["index"], d.get("number"), d["system"], tuple(d["box"]), tuple(d["ink"]), tuple(d["context"]),
                   [PentagramaSeg.from_json(p) for p in d["pentagramas"]], [Compas.from_json(c) for c in d["compases"]],
                   d.get("joined_by", ""), d.get("flags", []), d.get("key"), d.get("clefs", []), d.get("time_sig", False))


@dataclass
class PageSegments:
    pdf_id: str
    page: int  # from 1
    width: float  # points
    height: float
    space: float  # median staff space of the page, points (0: none)
    status: str  # ok, no-staff, error
    message: str = ""
    version: str = VERSION
    zoom: float = 0.0  # pixels per point of the image the segmenter worked on
    seconds: float = 0.0  # render + segment
    lineas: list[Linea] = field(default_factory=list)
    before: tuple[int, int] | None = None  # líneas and compases of the PDF before this page (None: not known)

    def number(self, before: tuple[int, int], open_before: bool) -> None:
        """Fill the running numbers from the counts of the pages before, and ``cont_prev`` of the first compás when
        the last línea before ended without a bar line."""
        self.before = (int(before[0]), int(before[1]))
        nl, nc = self.before
        for ln in self.lineas:
            nl += 1
            ln.number = nl
            for c in ln.compases:
                nc += 1
                c.number = nc
        if self.lineas and self.lineas[0].compases:
            self.lineas[0].compases[0].cont_prev = open_before or self.lineas[0].compases[0].cont_prev

    def after(self) -> tuple[int, int] | None:
        """The counts for the next page, when this page is numbered."""
        if self.before is None:
            return None
        return self.before[0] + len(self.lineas), self.before[1] + self.n_compases

    @property
    def open_end(self) -> bool:
        """The last línea of the page ends without a bar line."""
        return bool(self.lineas and self.lineas[-1].compases and self.lineas[-1].compases[-1].cont_next)

    def to_json(self) -> dict:
        d = {"pdf_id": self.pdf_id, "page": self.page, "size": [_r(self.width), _r(self.height)],
             "space": round(float(self.space), 2), "status": self.status, "version": self.version,
             "zoom": round(float(self.zoom), 4), "seconds": round(float(self.seconds), 3)}
        if self.message:
            d["message"] = self.message
        d["before"] = list(self.before) if self.before is not None else None
        d["lineas"] = [ln.to_json() for ln in self.lineas]
        return d

    def dumps(self) -> str:
        return json.dumps(self.to_json(), separators=(",", ":"), ensure_ascii=False)

    @classmethod
    def from_json(cls, d: dict) -> "PageSegments":
        return cls(d["pdf_id"], d["page"], d["size"][0], d["size"][1], d["space"], d["status"], d.get("message", ""),
                   d.get("version", ""), d.get("zoom", 0.0), d.get("seconds", 0.0), [Linea.from_json(x) for x in d["lineas"]],
                   tuple(d["before"]) if d.get("before") is not None else None)

    @classmethod
    def load(cls, path: str | Path) -> "PageSegments":
        return cls.from_json(json.loads(Path(path).read_text()))

    @property
    def n_compases(self) -> int:
        return sum(len(ln.compases) for ln in self.lineas)
