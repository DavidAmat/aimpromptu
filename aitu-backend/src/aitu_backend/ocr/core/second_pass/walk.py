# Copied from aitu-backend/ocr/aitu_ocr/second_pass/walk.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The walk along the annotations: the state that goes from crop to crop, the sounding alteración of every head,
the global grupos and printed numbers, and where each mark stands (before which column).

Nothing here knows time: `timing.py` gives the onsets, `build.py` the sheet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from aitu_backend.sheet.sheet.common import parse_key
from aitu_backend.sheet.sheet.data import CLEF_CODES, ExtraStaff
from aitu_backend.sheet.sheet.spelling import key_alter

from aitu_backend.ocr.core.annotation.model import Annotation, Column, Mark, Unit

from .model import ERROR, INFO, WARNING, ColRec, HeadRec, Problem, UnitRec

STAFF_NO = {"U": 1, "L": 2, "X": 3, "Y": 4}  # Y: the second pentagrama extra (review 3, `Sheet.extra_staff2`)
SIGN_ALTER = {"bb": -2, "b": -1, "n": 0, "#": 1, "x": 2}
OTTAVA = {"8va": 1, "8vb": -1, "15ma": 2, "15mb": -2}
GRACE_SIZES = ("gr", "gr/")


def tuplet_ratio(n: int) -> tuple[int, int]:
    """A printed number `n` -> (n, m): n in the time of m. m is the largest power of two below n (3:2, 5:4, 6:4,
    7:4, 10:8, 22:16); a power of two itself is a duplet-like group: 2:3, 4:3, 8:6, 16:12."""
    if n < 2:
        return (n, n)
    if n & (n - 1) == 0:
        return (n, 3 if n <= 4 else 3 * n // 4)
    m = 1
    while m * 2 < n:
        m *= 2
    return (n, m)


def duration(unit: Unit) -> Fraction:
    """The written length of a unit in negras: its figure, its puntillos, its printed number."""
    d = Fraction(4, unit.figure) * (2 - Fraction(1, 2**unit.dots))
    if unit.number is not None:
        n, m = tuplet_ratio(unit.number[1])
        d = d * m / n
    return d


def rest_length(value: str) -> Fraction:
    """The length in negras of a column of silencios, `rest 8.` -> 3/4."""
    fig = value.rstrip(".")
    dots = len(value) - len(fig)
    return Fraction(4, int(fig)) * (2 - Fraction(1, 2**dots))


@dataclass
class _Open:
    """A grupo that goes on after its crop: its global id, the pentagramas and stem side of its last stem."""

    gid: int
    staffs: set
    stem: str | None
    ai: int


@dataclass
class _Wavy:
    unit: UnitRec
    kind: str  # "zz" | "trzz"
    ai: int


@dataclass
class Walk:
    problems: list[Problem]
    cols: list[ColRec] = field(default_factory=list)
    heads: list[HeadRec] = field(default_factory=list)
    # (index of the column the mark stands before, value); an index equal to len(cols) is the end of the passage
    bars: list[tuple[int, str]] = field(default_factory=list)
    key_changes: list[tuple[int, int]] = field(default_factory=list)
    clef_changes: list[tuple[int, int, str]] = field(default_factory=list)
    wavy_ends: list[tuple[UnitRec, int]] = field(
        default_factory=list
    )  # (unit, index of the last column covered)
    header_key: int = 0
    header_clefs: dict[int, str] = field(default_factory=dict)
    extra: ExtraStaff | None = None
    extra2: ExtraStaff | None = None  # the pentagrama Y
    compases: int = 0  # how many compases were opened (the last one may be empty)
    grupo_positions: dict[int, list[list[UnitRec]]] = field(
        default_factory=dict
    )  # global id -> stems
    # the state that goes from crop to crop
    clefs: dict[str, str] = field(default_factory=dict)
    key: int = 0
    ottava: dict[str, int] = field(default_factory=dict)
    wavy: dict[str, _Wavy] = field(default_factory=dict)
    open_grupos: list[_Open] = field(default_factory=list)
    grace_gmap: dict[int, int] = field(default_factory=dict)  # the crop's grupos of notas de adorno -> beam
    acc: dict[tuple, int] = field(default_factory=dict)
    prev_acc: dict[tuple, int] = field(default_factory=dict)
    prev_key: int = 0
    _next_beam: int = 0
    _next_tgroup: int = 0
    _started: bool = False
    _first_ai: int = 0  # the index of the first annotation of the walk

    def problem(
        self, kind: str, level: str, ai: int | None, line: int | None, message: str
    ) -> None:
        self.problems.append(Problem(kind, level, ai, line, message))

    # -------------------------------------------------------------- the crops

    def run(self, anns: list[tuple[int, Annotation]]) -> None:
        if anns:
            self._first_ai = anns[0][0]
        for k, (ai, ann) in enumerate(anns):
            nxt = anns[k + 1][1] if k + 1 < len(anns) else None
            self._crop(ai, ann, nxt)
        for w in self.wavy.values():  # still open at the end of the passage
            self._close_short(w)
        self.wavy = {}

    def _crop(self, ai: int, ann: Annotation, nxt: Annotation | None) -> None:
        self._context(ai, ann)
        gmap = self._grupos(ai, ann)
        numbers: dict[int, int] = {}
        crop_heads: dict[str, list[HeadRec]] = {}
        dropped: set[str] = set()
        since_boundary = 0
        ci = -1
        for line in ann.lines:
            if isinstance(line, Mark):
                if line.kind == "bar":
                    since_boundary = 0
                if line.kind == "rest":  # a column of silencios (review 3): a column in time with no note
                    since_boundary += 1
                    self.cols.append(
                        ColRec(
                            index=len(self.cols), ai=ai, ci=-1, line=line.line, compas=self.compases,
                            rest=rest_length(line.value),
                        )
                    )
                    continue
                self._mark(ai, line, crop_heads, dropped)
                continue
            ci += 1
            since_boundary += 1
            self._column(ai, ci, line, gmap, numbers, crop_heads, dropped)
        if since_boundary:
            self.problem(
                "no-bar",
                WARNING,
                ai,
                None,
                "the crop does not end with a bar line: its last compás ends at the end of the crop",
            )
            self._boundary()
        # wavy lines still open: carried when the next crop ends them first, else short (see README)
        for staff, w in list(self.wavy.items()):
            if nxt is None or not _ends_first(nxt, staff):
                self._close_short(w)
                del self.wavy[staff]

    def _context(self, ai: int, ann: Annotation) -> None:
        names = ann.staff_names
        key = parse_key(ann.key)
        if not self._started:
            self._started = True
            self.header_key = self.key = self.prev_key = key
            for s in ann.staves:
                if s.name in STAFF_NO:
                    self.header_clefs.setdefault(STAFF_NO[s.name], CLEF_CODES[s.clef])
            self.header_clefs.setdefault(1, "G2")
            self.header_clefs.setdefault(2, "F4")
        elif key != self.key:
            self.problem(
                "context-differs",
                WARNING,
                ai,
                2,
                f"the context says key={ann.key}, the crops before leave {_key_text(self.key)}: the context wins",
            )
            self.key_changes.append((len(self.cols), key))
            self.key = key
        for s in ann.staves:
            if s.name not in STAFF_NO:
                continue
            if s.name in self.clefs and self.clefs[s.name] != s.clef:
                self.problem(
                    "context-differs",
                    WARNING,
                    ai,
                    2,
                    f"the context says {s.name}={s.clef}, the crops before leave {self.clefs[s.name]}: the context wins",
                )
                self.clef_changes.append((len(self.cols), STAFF_NO[s.name], CLEF_CODES[s.clef]))
            if s.name in ("X", "Y"):
                self.header_clefs.setdefault(STAFF_NO[s.name], CLEF_CODES[s.clef])
                place = _place_of(names, s.name)
                now = self.extra if s.name == "X" else self.extra2
                if now is None:
                    if s.name == "X":
                        self.extra = ExtraStaff(place=place, small=s.small)
                    else:
                        self.extra2 = ExtraStaff(place=place, small=s.small)
                elif now.place != place:
                    self.problem(
                        "context-differs",
                        WARNING,
                        ai,
                        2,
                        f"the pentagrama {s.name} stands {place} here and {now.place} before: kept {now.place}",
                    )
            self.clefs[s.name] = s.clef

    def _boundary(self) -> None:
        """A compás ends: its alteraciones end (kept for a `~` head of the next compás)."""
        self.prev_acc, self.prev_key = self.acc, self.key
        self.acc = {}
        self.compases += 1

    # -------------------------------------------------------------- grupos

    def _grupos(self, ai: int, ann: Annotation) -> dict[int, int]:
        """local grupo id -> global id. A grupo whose first stem has líneas gruesas on its left continues a grupo
        that a crop before left open (one whose last stem has líneas gruesas on its right)."""
        local: dict[int, list[tuple[int, list[tuple[str, Unit]]]]] = {}
        for ci, col in enumerate(ann.columns):
            for staff, units in col.parts.items():
                for unit in units:
                    if unit.grupo is None or unit.size in GRACE_SIZES or staff not in STAFF_NO:
                        continue
                    pos = local.setdefault(unit.grupo, [])
                    if pos and pos[-1][0] == ci:
                        pos[-1][1].append((staff, unit))
                    else:
                        pos.append((ci, [(staff, unit)]))
        gmap: dict[int, int] = {}
        incoming = []
        for gid, pos in local.items():
            first = pos[0][1]
            if (first[0][1].counts or (0, 0))[0] > 0:
                incoming.append((pos[0][0], gid, {s for s, _ in first}, first[0][1].stem))
            else:
                gmap[gid] = self._new_beam()
        waiting = list(self.open_grupos)
        for _, gid, staffs, stem in sorted(incoming, key=lambda x: x[0]):
            best = max(
                waiting, key=lambda o: (bool(o.staffs & staffs), o.stem == stem), default=None
            )
            if best is None:
                gmap[gid] = self._new_beam()
                if ai != self._first_ai:
                    self.problem(
                        "grupo-join",
                        WARNING,
                        ai,
                        None,
                        f"the grupo b{gid} comes from the compás before, and no grupo of the crop before goes on",
                    )
            else:
                gmap[gid] = best.gid
                waiting.remove(best)
        for o in waiting:
            self.problem(
                "grupo-join",
                WARNING,
                o.ai,
                None,
                f"a grupo goes on after crop {o.ai}, and crop {ai} does not continue it",
            )
        self.open_grupos = []
        for gid, pos in local.items():
            last = pos[-1][1]
            if (last[0][1].counts or (0, 0))[1] > 0:
                self.open_grupos.append(_Open(gmap[gid], {s for s, _ in last}, last[0][1].stem, ai))
        # the grupos of notas de adorno (review 3): each its own beam, inside the crop (Liszt: three grupos after a
        # trino were drawn as one)
        self.grace_gmap = {}
        for col in ann.columns:
            for staff, units in col.parts.items():
                for unit in units:
                    if unit.grupo is not None and unit.size in GRACE_SIZES and staff in STAFF_NO:
                        if unit.grupo not in self.grace_gmap:
                            self.grace_gmap[unit.grupo] = self._new_beam()
        return gmap


    def _new_beam(self) -> int:
        self._next_beam += 1
        return self._next_beam

    # -------------------------------------------------------------- columns

    def _column(self, ai, ci, line: Column, gmap, numbers, crop_heads, dropped) -> None:
        col = ColRec(index=len(self.cols), ai=ai, ci=ci, line=line.line, compas=self.compases)
        parts = {}
        for staff, units in line.parts.items():
            if staff in STAFF_NO:
                parts[staff] = units
            elif staff not in dropped:
                dropped.add(staff)
                self.problem(
                    "staff-dropped",
                    WARNING,
                    ai,
                    line.line,
                    f"the pentagrama {staff} is left out: the app's sheet has the pentagramas U, L, X and Y",
                )
        # a sign printed in this column counts for every head of its letter and octave in the column
        for staff, units in parts.items():
            for unit in units:
                for h in unit.heads:
                    if not h.again and h.sign is not None:
                        self.acc[(staff, h.letter, h.octave)] = SIGN_ALTER[h.sign]
        for staff, units in parts.items():
            for ui, unit in enumerate(units):
                grace = unit.size in GRACE_SIZES
                u = UnitRec(
                    ai, ci, staff, ui, unit, col, grace, Fraction(0) if grace else duration(unit)
                )
                if unit.number is not None and not grace:
                    n, m = tuplet_ratio(unit.number[1])
                    if n != m:
                        u.tuplet = f"{n}/{m}"
                        if unit.number[0] not in numbers:
                            self._next_tgroup += 1
                            numbers[unit.number[0]] = self._next_tgroup
                        u.tgroup = numbers[unit.number[0]]
                if grace and unit.grupo is not None and unit.grupo in self.grace_gmap:
                    u.beam = self.grace_gmap[unit.grupo]
                if unit.grupo is not None and unit.grupo in gmap and not grace:
                    u.beam, u.counts = gmap[unit.grupo], unit.counts
                    stems = self.grupo_positions.setdefault(u.beam, [])
                    if stems and stems[-1][0].col is col:
                        stems[-1].append(u)
                    else:
                        stems.append([u])
                for hi, h in enumerate(unit.heads):
                    key = (ai, ci, staff, ui, hi)
                    if h.again:
                        target = next(
                            (
                                r
                                for r in reversed(crop_heads.get(staff, []))
                                if r.unit.col is col
                                and r.of is None
                                and (r.head.letter, r.head.octave) == (h.letter, h.octave)
                            ),
                            None,
                        )
                        if target is None:
                            self.problem(
                                "stem2-no-head",
                                ERROR,
                                ai,
                                line.line,
                                f"`={h.letter}{h.octave}`: no head {h.letter}{h.octave} before it in the part: left out",
                            )
                            continue
                        rec = HeadRec(key, h, u, target.alter, target.ottava, of=target)
                    else:
                        rec = HeadRec(key, h, u, self._alter(staff, h), self.ottava.get(staff, 0))
                    u.heads.append(rec)
                    crop_heads.setdefault(staff, []).append(rec)
                    self.heads.append(rec)
                col.units.append(u)
                if unit.trill is not None and unit.trill[0] in ("zz", "trzz"):
                    if staff in self.wavy:
                        self._close_short(self.wavy[staff])
                    self.wavy[staff] = _Wavy(u, unit.trill[0], ai)
        self.cols.append(col)

    def _alter(self, staff: str, h) -> int:
        """The sounding alteración of a head (README, "Pitch")."""
        if h.sign is not None:
            return SIGN_ALTER[h.sign]
        k = (staff, h.letter, h.octave)
        if k in self.acc:
            return self.acc[k]
        if h.tie:
            return self.prev_acc.get(k, key_alter(self.prev_key, h.letter))
        return key_alter(self.key, h.letter)

    # -------------------------------------------------------------- marks

    def _mark(self, ai: int, m: Mark, crop_heads, dropped) -> None:
        here = len(self.cols)
        if m.staff is not None and m.staff not in STAFF_NO:
            if m.staff not in dropped:
                dropped.add(m.staff)
                self.problem(
                    "staff-dropped",
                    WARNING,
                    ai,
                    m.line,
                    f"the pentagrama {m.staff} is left out: the app's sheet has the pentagramas U, L, X and Y",
                )
            return
        if m.kind == "bar":
            self.bars.append((here, m.value or "normal"))
            self._boundary()
        elif m.kind == "clef":
            if self.clefs.get(m.staff) != m.value:
                self.clef_changes.append((here, STAFF_NO[m.staff], CLEF_CODES[m.value]))
                self.clefs[m.staff] = m.value
        elif m.kind == "key":
            k = parse_key(m.value)
            if k != self.key:
                self.key_changes.append((here, k))
                self.key = k
        elif m.kind in OTTAVA:
            if m.value == "start":
                self.ottava[m.staff] = OTTAVA[m.kind]
            elif self.ottava.get(m.staff):
                self.ottava[m.staff] = 0
            else:  # the line started before the crop: it covers the heads of the crop so far
                if ai != self._first_ai:
                    self.problem(
                        "octava-no-start",
                        WARNING,
                        ai,
                        m.line,
                        f"`{m.kind} {m.staff} end`: no line was open from the crop before; the heads of {m.staff} of this crop before the mark take it",
                    )
                for r in crop_heads.get(m.staff, []):
                    r.ottava = OTTAVA[m.kind]
        elif m.kind == "zzend":
            w = self.wavy.pop(m.staff, None)
            if w is not None:
                self.wavy_ends.append((w.unit, here - 1))

    def _close_short(self, w: _Wavy) -> None:
        """A wavy line with no `zzend`: a `trzz` line ends after its own column; a `zz` has no line."""
        if w.kind == "trzz":
            self.wavy_ends.append((w.unit, w.unit.col.index))


def _ends_first(ann: Annotation, staff: str) -> bool:
    """The crop ends a wavy line of `staff` (a `zzend`) before any new `zz` or `trzz` of that pentagrama."""
    for line in ann.lines:
        if isinstance(line, Mark):
            if line.kind == "zzend" and line.staff == staff:
                return True
        else:
            for unit in line.parts.get(staff, []):
                if unit.trill is not None and unit.trill[0] in ("zz", "trzz"):
                    return False
    return False


def _place_of(names: list[str], name: str = "X") -> str:
    """Where the pentagrama X (or Y) stands, from the order of the context line."""
    i = names.index(name)
    if "U" in names and i < names.index("U"):
        return "above"
    if "L" in names and i > names.index("L"):
        return "below"
    return "between"


def _key_text(k: int) -> str:
    return "0" if k == 0 else f"{abs(k)}{'#' if k > 0 else 'b'}"


__all__ = ["INFO", "Walk", "duration", "tuplet_ratio"]
