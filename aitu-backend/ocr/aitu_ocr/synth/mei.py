"""An annotation (`.ann`) -> MEI that Verovio draws as the crop the annotation describes (08 Phase 4, task 4.4).

The picture must show the annotation as printed (`08-annotation-format.md`): the heads at their places, the printed signs
only, the columns in their order, the exact líneas gruesas on each side of every stem, the marks. What Verovio cannot draw
as the format means it raises `Unsupported(reason)`; nothing else is drawn in its place.

How the columns are kept (Verovio aligns by time):

* Every column of a measure gets its own onset, in the order of the annotation; every unit of a column starts there.
* The units are written with their printed figure (`dur`, `dots`), so the heads, stems, flags and dots are the printed ones.
  The time from one column to the next is the shortest figure that starts in the column, at most a negra (a grace
  column: a 32nd; more before a grace column and after a chord with a second). A unit that would still sound at the next
  onset of its layer pushes that onset later. Every gap of a layer is filled with
  invisible `<space>`.
* Units go to layers by stem side (one layer per voice of a pentagrama, more when two units of one side share a column).
* Grupos are `<beamSpan>` (they cross layers, pentagramas and bar lines; spaces between their units are allowed), with
  `breaksec` for a sub-grupo. Printed numbers are `<tupletSpan num=n numbase=n>` (no time change). So no container
  changes the time.
* A grace column is an onset with only spaces: the grace notes stand just before it (Verovio's grace alignment).

The crop shows a piece of the compás before and after: a left neighbour measure (its right bar line is the left edge of
the crop; it carries the notes that a grupo, a tie `~` or an octava line come from) and a right neighbour measure (where a
grupo, an octava line goes on). They are not in truth. At the start of a línea (the annotation starts with a clef for every
pentagrama) there is no left neighbour: the clefs and the armadura are Verovio's own start of the system.

`to_mei(ann)` returns a `MeiDoc`: the MEI text, the truth as drawn and the owner in the annotation of every MEI id.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from aitu_ocr.annotation import Annotation, Column, Mark, Unit, parse, resolve, write
from aitu_ocr.annotation.model import BEAMS
from aitu_ocr.annotation.normal import effective_counts, grupo_positions
from aitu_ocr.annotation.places import place

WHOLE = 4096  # ticks of a redonda; a 256th (the smallest space) is 16
GRACE_SLOT = WHOLE // 32
MAX_STEP = WHOLE // 4
NEIGHBOUR_TIME = WHOLE // 2
SPACES = [(8192, "breve")] + [(WHOLE // f, str(f)) for f in (1, 2, 4, 8, 16, 32, 64, 128, 256)]
SIGN = {"#": "s", "b": "f", "n": "n", "x": "x", "bb": "ff"}
CLEF = {"treble": ("G", 2), "bass": ("F", 4), "alto": ("C", 3), "tenor": ("C", 4)}
BAR = {
    None: "single",
    "double": "dbl",
    "final": "end",
    "repeat-start": "rptstart",
    "repeat-end": "rptend",
    "repeat-both": "rptboth",
}
OCTAVA = {"8va": ("8", "above"), "8vb": ("8", "below"), "15ma": ("15", "above"), "15mb": ("15", "below")}
FIGURE_OF_BEAMS = {1: 8, 2: 16, 3: 32, 4: 64}
SMALL_STAFF_SCALE = 70  # percent
REST_PLACE = {"treble": ("b", 4), "bass": ("d", 3), "alto": ("c", 4), "tenor": ("a", 3)}  # the middle line, per clef


class Unsupported(ValueError):
    """The annotation holds something that this engine cannot draw as the format means it."""

    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass
class Clutter:
    """A thing that is drawn and that the OCR must ignore (agent G3). Never in truth.

    kind "control": `xml` is an MEI control event (slur, dynam, hairpin, fing, pedal, arpeg, fermata, dir...) put in the
    measure `measure` ("left", "right", or the index of a target measure from 0).
    kind "note": `xml` is an MEI element of a layer (a rest, `<rest dur="8"/>`) put in a free layer of `staff` at the onset
    of the column on line `line` of the truth text (None: at the end of the measure `measure`). Its time is the time of
    the column: give it a duration no longer than the column's.
    kind "attr": `xml` is attributes (`artic="stacc"`) added to the element of the unit `unit`; with `unit` =
    (line, part, index, head) they go on the printed sign of that head (`enclose="paren"`).
    In `xml`, `{unit:<line>:<part>:<index>}` is replaced by the MEI id of that unit's element (line of the truth text).
    """

    kind: str
    xml: str
    measure: str | int = 0
    staff: str | None = None
    line: int | None = None
    unit: tuple[int, str, int] | None = None


@dataclass
class MeasureInfo:
    id: str
    role: str  # "left", "target", "right"
    right: str  # MEI @right
    left: str | None = None  # MEI @left
    bar_line: int | None = None  # the line of the bar mark of its right bar line (None: not in truth)
    left_bar_line: int | None = None  # the line of a bar mark drawn at its left (repeat start after the clefs)


@dataclass
class MeiDoc:
    mei: str
    truth: Annotation  # what is drawn, by the rules of the format
    text: str  # write(truth): the line numbers of the owners refer to this text
    changes: list[str]  # where the truth differs from the input annotation
    staves: list[str]  # names, top to bottom; MEI staff n = index + 1
    small_staves: set[str]
    first_of_line: bool
    measures: list[MeasureInfo]
    # MEI id -> owner. A note: {"line","part","unit","head"}; a chord: {"line","part","unit"}; a mark: {"line"}.
    owners: dict[str, dict] = field(default_factory=dict)
    again: set[str] = field(default_factory=set)  # note ids of `=` heads (a second stem, not a new head)
    small: set[str] = field(default_factory=set)  # unit element ids of gr, gr/, sm units
    also: dict[str, list[dict]] = field(default_factory=dict)  # chord id -> the other units of a cross-staff stem
    beams: dict[str, dict] = field(default_factory=dict)  # beamSpan id -> {"grupo", "stems": [element ids]}
    tuplets: dict[str, dict] = field(default_factory=dict)  # tupletSpan id -> {"line", "n", "units": [element ids]}
    ties: dict[str, dict] = field(default_factory=dict)  # tie id -> the owner of the `~` head
    start_marks: dict[tuple[int, str], int] = field(default_factory=dict)  # (staff n, "clef"|"keySig") -> line
    measure_keys: dict[str, int] = field(default_factory=dict)  # measure id -> line of its key mark (scoreDef)
    expected_counts: dict[str, tuple[int, int]] = field(default_factory=dict)  # stem element id -> (left, right)
    stem_side: dict[str, str] = field(default_factory=dict)  # element id -> "up" | "dn" (as drawn)
    # clutter note id -> the unit of the head it is drawn on, exactly on top (`@gancho`: a second stem with a gancho on a
    # head of a grupo): {"line","part","unit","head"}. Its head is not a head (the true one is); its stem and flag are
    # real ink of that unit that the format ignores (labels: owner = that unit, `in_truth` false, `ignored` true).
    ghosts: dict[str, dict] = field(default_factory=dict)


@dataclass
class _Event:
    t: int
    order: tuple
    dur: int
    xml: str


@dataclass
class _Layer:
    side: str
    free: int = 0
    events: list[_Event] = field(default_factory=list)


def _key(key: str) -> str:
    if key == "0":
        return "0"
    return key[:-1] + ("s" if key[-1] == "#" else "f")


# Where the printed armadura stands, per clef (pitch name, octave): the cancelling naturals of `key 0` go there.
_KEY_ORDER = {
    "#": "fcgdaeb",
    "b": "beadgcf",
}
_KEY_OCT = {  # octave of each letter of the order above, per clef
    ("#", "treble"): [5, 5, 5, 5, 4, 5, 4],
    ("#", "bass"): [3, 3, 3, 3, 2, 3, 2],
    ("#", "alto"): [4, 4, 4, 4, 3, 4, 3],
    ("#", "tenor"): [3, 4, 3, 4, 3, 4, 3],
    ("b", "treble"): [4, 5, 4, 5, 4, 5, 4],
    ("b", "bass"): [2, 3, 2, 3, 2, 3, 2],
    ("b", "alto"): [3, 4, 3, 4, 3, 4, 3],
    ("b", "tenor"): [3, 4, 3, 4, 3, 4, 3],
}


def _cancel_key_xml(kid: str, old: str, clef: str) -> str:
    """`<keySig>` of the naturals that cancel the armadura `old` ("3#", "2b") on a staff with `clef`. Verovio draws no
    cancelling naturals for a `key 0` inside a compás (`cancelaccid` is ignored there), so they are written as
    `keyAccid`s at the places of the printed armadura."""
    n, kind = int(old[:-1]), old[-1]
    letters, octs = _KEY_ORDER[kind], _KEY_OCT[(kind, clef)]
    acc = "".join(f'<keyAccid pname="{letters[i]}" oct="{octs[i]}" accid="n"/>' for i in range(n))
    return f'<keySig xml:id="{kid}">{acc}</keySig>'


def duration(figure: int, dots: int = 0) -> int:
    d = WHOLE // figure
    total, add = d, d
    for _ in range(dots):
        add //= 2
        total += add
    return total


def _spaces(gap: int) -> str:
    if gap % 16:
        raise Unsupported("time", f"a gap of {gap} ticks")
    out = []
    for value, name in SPACES:
        while gap >= value:
            out.append(f'<space dur="{name}"/>')
            gap -= value
    return "".join(out)


def _is_col(x) -> bool:
    """A column line: a column of notes, or a column of silencios (`rest 8`, format section 7), which is drawn as a
    column of its own (its silencios in the pentagramas that are silent there)."""
    return isinstance(x, Column) or (isinstance(x, Mark) and x.kind == "rest")


def _uid(li: int, part: str, ui: int) -> str:
    return f"u{li + 3}{part}{ui}"


def _line(li: int) -> int:
    """The line of the truth text (`write`: line 1 `ann 1`, line 2 the context) of ann.lines[li]."""
    return li + 3


class _Builder:
    def __init__(self, ann: Annotation, left: Annotation | None, right: Annotation | None, clutter, variants):
        self.ann = ann
        self.left_ann = left
        self.right_ann = right
        self.clutter = list(clutter or [])
        self.variants = variants or {}
        self.changes: list[str] = []
        self.names = [s.name for s in ann.staves]
        self.n = {name: i + 1 for i, name in enumerate(self.names)}
        self.small_staves = {s.name for s in ann.staves if s.small}
        self.controls: dict[str, list[str]] = {}
        self.doc: MeiDoc | None = None
        self.cue_keys: set[tuple[int, str, int]] = set()  # graces drawn as cue notes (in a column with other notes)

    # ------------------------------------------------------------------ analysis

    def analyse(self) -> None:
        ann = self.ann
        lines = ann.lines
        first_col = next((i for i, x in enumerate(lines) if _is_col(x)), None)
        self.has_cols = first_col is not None
        if first_col is None:  # a crop of empty compases (no note, no column of silencios): the marks and bar lines are drawn
            first_col = next((i for i, x in enumerate(lines) if isinstance(x, Mark) and x.kind == "bar"), None)
            if first_col is None:
                raise Unsupported("empty", "no note and no bar line")
        self.first_col = first_col
        lead = lines[:first_col]
        lead_clefs = {m.staff for m in lead if isinstance(m, Mark) and m.kind == "clef"}
        self.first_of_line = lead_clefs == set(self.names)
        # clef in force per line index, the place of every head
        clefs = {s.name: s.clef for s in ann.staves}
        self.clef_at: dict[int, dict[str, str]] = {}
        for i, x in enumerate(lines):
            if isinstance(x, Mark) and x.kind == "clef":
                clefs[x.staff] = x.value
            self.clef_at[i] = dict(clefs)
        for c in clefs.values():
            if c not in CLEF:
                raise Unsupported("clef", c)
        # segments (measures): [(line index, Column | Mark)], closing bar
        self.segments: list[dict] = []
        cur: list[tuple[int, object]] = []
        self.lead_bar: tuple[int, str | None] | None = None
        for i, x in enumerate(lines):
            if isinstance(x, Mark) and x.kind == "bar":
                if self.has_cols and not self.segments and not any(_is_col(y) for _, y in cur):
                    if self.lead_bar is not None:
                        raise Unsupported("bar", "two bar lines before the first note")
                    self.lead_bar = (i, x.value)
                    continue
                self.segments.append({"items": cur, "bar": (i, x.value)})
                cur = []
            else:
                cur.append((i, x))
        if cur:
            if not any(_is_col(y) for _, y in cur) or not self.has_cols:
                raise Unsupported("marks after the last bar line", ", ".join(_mark_text(y) for _, y in cur))
            self.segments.append({"items": cur, "bar": None})
        if self.lead_bar is not None and self.lead_bar[1] not in ("repeat-start", "double", None):
            raise Unsupported("bar", f"`bar {self.lead_bar[1]}` before the first note")
        # the column index (ann.columns) of each line index
        self.col_of_line: dict[int, int] = {}
        ci = 0
        for i, x in enumerate(lines):
            if isinstance(x, Column):
                self.col_of_line[i] = ci
                ci += 1
        self.line_of_col = {c: i for i, c in self.col_of_line.items()}
        self.seg_of_line: dict[int, int] = {}
        for si, seg in enumerate(self.segments):
            for i, _ in seg["items"]:
                self.seg_of_line[i] = si
            if seg["bar"]:
                self.seg_of_line[seg["bar"][0]] = si

    # ------------------------------------------------------------------ units

    def _places(self, li: int, part: str, unit: Unit) -> list[int]:
        clef = self.clef_at[li][part]
        return [place(h, clef) for h in unit.heads]

    def _has_second(self, li: int, part: str, unit: Unit) -> bool:
        ps = sorted(self._places(li, part, unit))
        return any(b - a == 1 for a, b in zip(ps, ps[1:]))

    def side(self, li: int, part: str, unit: Unit) -> str:
        if unit.stem:
            return unit.stem
        if unit.figure == 1:
            return "none"
        ps = self._places(li, part, unit)
        return "dn" if (min(ps) + max(ps)) / 2 >= 4 else "up"

    def grupos(self) -> None:
        """Stems of every grupo, the counts, breaksec, cross-staff merges."""
        ann = self.ann
        counts = effective_counts(ann)
        self.merged: dict[tuple[int, str, int], str] = {}  # unit key -> host element id (cross-staff stems)
        self.host_parts: dict[str, list[tuple[int, str, int]]] = {}
        self.grupo_stems: dict[int, list[dict]] = {}
        unit_key = {}
        for li, x in enumerate(ann.lines):
            if isinstance(x, Column):
                for part, units in x.parts.items():
                    for ui, u in enumerate(units):
                        unit_key[id(u)] = (li, part, ui)
        self.unit_key = unit_key
        self.breaksec: dict[str, int] = {}
        for gid, positions in grupo_positions(ann).items():
            stems = []
            for pos in positions:
                keys = [unit_key[id(u)] for _, u in pos.units]
                units = [u for _, u in pos.units]
                parts = [k[1] for k in keys]
                if len(set(parts)) != len(parts):
                    raise Unsupported("grupo", f"two units of grupo {gid} in one part of one column")
                c = {counts[id(u)] for u in units}
                if len(c) != 1:
                    raise Unsupported("grupo", f"one stem of grupo {gid} with two counts")
                figs = {(u.figure, u.stem, u.size) for u in units}
                if len(figs) != 1:
                    raise Unsupported("cross-staff stem", f"grupo {gid}: the units of one stem differ")
                host = _uid(*keys[0])
                for k in keys[1:]:
                    self.merged[k] = host
                self.host_parts[host] = keys
                stems.append({"id": host, "counts": c.pop(), "figure": units[0].figure, "keys": keys,
                              "unit": units[0]})
            self.grupo_stems[gid] = stems

    # ------------------------------------------------------------------ build

    def build(self) -> MeiDoc:
        self.analyse()
        self.grupos()
        ann = self.ann
        truth = self.truth = copy.deepcopy(ann)
        doc = self.doc = MeiDoc(
            mei="", truth=truth, text="", changes=self.changes, staves=self.names,
            small_staves=self.small_staves, first_of_line=self.first_of_line, measures=[],
        )
        # the measures
        target = []
        for si, seg in enumerate(self.segments):
            bar = seg["bar"]
            mi = MeasureInfo(id=f"m{si + 1}", role="target", right=BAR[bar[1]] if bar else "invis",
                             bar_line=_line(bar[0]) if bar else None)
            target.append(mi)
        left = None
        if not self.first_of_line:
            left = MeasureInfo(id="m0", role="left", right="single")
            if self.lead_bar is not None:
                left.right = BAR[self.lead_bar[1]]
                left.bar_line = _line(self.lead_bar[0])
        elif self.lead_bar is not None:
            target[0].left = BAR[self.lead_bar[1]]
            target[0].left_bar_line = _line(self.lead_bar[0])
        right = None
        if self.segments[-1]["bar"] is not None and self.segments[-1]["bar"][1] != "final":
            right = MeasureInfo(id=f"m{len(target) + 1}", role="right", right="invis")
        doc.measures = ([left] if left else []) + target + ([right] if right else [])
        self.left_m, self.right_m, self.target_m = left, right, target
        # time and layers of the target measures
        self.layers: dict[str, dict[str, list[_Layer]]] = {}
        self.col_time: dict[int, int] = {}  # line index -> onset
        self.measure_end: dict[str, int] = {}
        self.unit_elem: dict[tuple[int, str, int], str] = {}  # unit key -> element id
        self.unit_layer: dict[tuple[int, str, int], _Layer] = {}
        for si, seg in enumerate(self.segments):
            self._measure(target[si].id, seg)
        self._neighbours()
        self._grupo_controls()
        self._marks()
        self._tuplets()
        self._trills()
        self._ties()
        self._clutter()
        doc.text = write(truth)
        if resolve(parse(doc.text)).lines != resolve(truth).lines:  # the owners' line numbers must be those of the text
            raise RuntimeError("the truth text does not parse back to the truth")
        doc.mei = self._mei()
        return doc

    # ------------------------------------------------------------------ one measure

    def _new_layers(self, mid: str) -> dict[str, list[_Layer]]:
        out = {name: [] for name in self.names}
        self.layers[mid] = out
        return out

    def _measure(self, mid: str, seg: dict) -> None:
        layers = self._new_layers(mid)
        t = 0
        cols = [(i, x) for i, x in seg["items"] if _is_col(x)]
        grace_col = [isinstance(x, Column) and all(u.size in ("gr", "gr/") for us in x.parts.values() for u in us)
                     for _, x in cols]
        for ci, (i, col) in enumerate(cols):
            if isinstance(col, Mark):  # a column of silencios
                step = self._rest_column(mid, layers, i, col, t)
                self.col_time[i] = t
                if ci + 1 < len(cols) and grace_col[ci + 1]:
                    step = max(step * 2, WHOLE // 8)  # room for the grace notes, drawn left of their onset
                t += step
                continue
            units = []  # (key, unit, side, dur)
            flags = {(part, ui): u.size in ("gr", "gr/") for part, us in col.parts.items() for ui, u in enumerate(us)}
            mixed = len(set(flags.values())) > 1
            if mixed:
                # a nota de adorno on the vertical line of a note of the other pentagrama (format section 4, rule 4):
                # Verovio puts a grace note before the onset, never over a head of another pentagrama, so it is drawn
                # as a small note (`cue`) at the onset of the column, which is what the print shows
                normal_staves = {part for (part, ui), g in flags.items() if not g}
                for (part, ui), g in flags.items():
                    if g and (part in normal_staves or col.parts[part][ui].size == "gr/"):
                        raise Unsupported(
                            "grace column",
                            "a nota de adorno " + ("with a slash" if part not in normal_staves else "on a pentagrama that has a note")
                            + " in a column with notes of the other pentagrama")
            for part, us in col.parts.items():
                for ui, u in enumerate(us):
                    key = (i, part, ui)
                    is_grace = u.size in ("gr", "gr/")
                    if mixed and is_grace:
                        self.cue_keys.add(key)
                    if key in self.merged:
                        continue
                    units.append((key, u, self.side(i, part, u),
                                  0 if is_grace and not mixed else duration(u.figure, u.dots)))
            # layer choice
            chosen = []
            used: set[int] = set()
            start = t
            for key, u, side, dur in units:
                cands = [ly for ly in layers[key[1]] if ly.side == side and id(ly) not in used]
                if cands:
                    ly = min(cands, key=lambda ly: ly.free)
                else:
                    ly = _Layer(side)
                    layers[key[1]].append(ly)
                used.add(id(ly))
                chosen.append((key, u, ly, dur))
                start = max(start, ly.free)
            for key, u, ly, dur in chosen:
                eid = _uid(*key)
                ly.events.append(_Event(start, (i, 1, key[2]), dur, self._unit_xml(key, u)))
                ly.free = start + dur
                self.unit_elem[key] = eid
                self.unit_layer[key] = ly
            for k, host in self.merged.items():
                if k[0] == i:
                    self.unit_elem[k] = host
            self.col_time[i] = start
            durs = [d for *_, d in chosen if d > 0]
            # the shortest figure that starts here, at most a negra: a long note does not stretch the line (a voice
            # that still sounds pushes its own next onset later, see `free`)
            step = min(min(durs), MAX_STEP) if durs else GRACE_SLOT
            if durs and any(self._has_second(i, k[1], u) for k, u, *_ in chosen):
                step = step * 3 // 2  # a head beside the stem takes room: Verovio does not see it from the other staff
            if durs and ci + 1 < len(cols) and grace_col[ci + 1]:
                step = max(step * 2, WHOLE // 8)  # room for the grace notes, drawn left of their onset
            t = start + step
        end = max([t] + [ly.free for lys in layers.values() for ly in lys])
        if not cols:
            end = max(end, WHOLE // 2)
        self.measure_end[mid] = end
        for i, x in seg["items"]:
            if isinstance(x, Mark):
                nxt = [self.col_time[j] for j, _ in cols if j > i]
                self.col_time[i] = nxt[0] if nxt else end

    def _rest_column(self, mid: str, layers: dict[str, list[_Layer]], i: int, mark: Mark, t: int) -> int:
        """A column of silencios (`rest 8`): one silencio of the printed figure in every pentagrama of the piano that is
        silent at `t` (no note sounds in any of its layers), else in the first one. The room is that of a note of
        that figure (at most a negra); a long silencio pushes the next onset of its layer later, as a long note does.
        Returns the time to the next column."""
        m = re.match(r"^(\d+)(\.*)$", mark.value or "")
        fig, dots = int(m.group(1)), len(m.group(2))
        dur = duration(fig, dots)
        normal = [n for n in self.names if n not in self.small_staves]
        silent = [n for n in normal if all(ly.free <= t for ly in layers[n])]
        for name in silent or normal[:1]:
            lys = layers[name]
            if silent and not lys:
                lys.append(_Layer("up"))
            ly = lys[0] if silent else _Layer("rest")
            if not silent:
                lys.append(ly)
            rid = f"r{_line(i)}{name}"
            # at the middle line: Verovio moves a rest of a layer up or down when the pentagrama has several layers
            pl, oc = REST_PLACE[self.clef_at[i][name]]
            attrs = f'xml:id="{rid}" dur="{fig}" ploc="{pl}" oloc="{oc}"' + (f' dots="{dots}"' if dots else "")
            ly.events.append(_Event(t, (i, 1, 0), dur, f"<rest {attrs}/>"))
            ly.free = t + dur
            self.doc.owners[rid] = {"line": _line(i)}
        return min(dur, MAX_STEP)

    def _free_layer(self, mid: str, staff: str, t: int) -> _Layer:
        """A layer of `staff` with no note sounding over time `t` (a new one when every layer is busy)."""
        lys = self.layers[mid][staff]
        for ly in lys:
            if not any(e.t < t < e.t + e.dur for e in ly.events):
                return ly
        ly = _Layer("mark")
        lys.append(ly)
        return ly

    @staticmethod
    def _after_sounding(ly: _Layer, t: int) -> int:
        for e in ly.events:
            if e.t < t < e.t + e.dur:
                return e.t + e.dur
        return t

    def _layer1(self, mid: str, staff: str) -> _Layer:
        lys = self.layers[mid][staff]
        if not lys:
            lys.append(_Layer("up"))
        return lys[0]

    # ------------------------------------------------------------------ the xml of a unit

    def _unit_xml(self, key, u: Unit, *, eid: str | None = None, owner: bool = True) -> str:
        li, part, ui = key
        eid = eid or _uid(*key)
        doc = self.doc
        parts = self.host_parts.get(eid, [key])
        side = self.side(li, part, u)
        attrs = [f'xml:id="{eid}"', f'dur="{u.figure}"']
        if u.dots:
            attrs.append(f'dots="{u.dots}"')
        if u.figure > 1 and side in ("up", "dn"):
            attrs.append(f'stem.dir="{"up" if side == "up" else "down"}"')
            doc.stem_side[eid] = side
        if key in self.cue_keys:
            attrs.append('cue="true"')
        elif u.size == "gr":
            attrs.append('grace="acc"')
        elif u.size == "gr/":
            attrs.append('grace="unacc"')
        elif u.size == "sm":
            attrs.append('cue="true"')
        if u.size and owner:
            doc.small.add(eid)
        if eid in self.breaksec:
            attrs.append(f'breaksec="{self.breaksec[eid]}"')
        if self.variants.get("hollow") and (_line(li), part, ui) in self.variants["hollow"] and u.grupo is not None:
            attrs.append('head.fill="void"')
        heads = []  # (note id, head, staff name, key)
        for k in parts:
            unit = u if k == key else self._unit(k)
            for hi, h in enumerate(unit.heads):
                heads.append((f"h{k[0] + 3}{k[1]}{k[2]}_{hi}", h, k[1], k, hi))
        if owner:
            doc.owners[eid] = {"line": _line(li), "part": part, "unit": ui}
            if len(parts) > 1:
                doc.also[eid] = [{"line": _line(k[0]), "part": k[1], "unit": k[2]} for k in parts[1:]]
        notes = []
        for nid, h, staff, k, hi in heads:
            a = [f'pname="{h.letter.lower()}"', f'oct="{h.octave}"']
            if staff != part:
                a.append(f'staff="{self.n[staff]}"')
            body = ""
            if h.sign and not h.again:
                body = f'<accid accid="{SIGN[h.sign]}"/>'
            if owner:
                doc.owners[nid] = {"line": _line(k[0]), "part": k[1], "unit": k[2], "head": hi}
                if h.again:
                    doc.again.add(nid)
            notes.append((nid, a, body))
        if len(notes) == 1:
            nid, a, body = notes[0]
            if owner:
                doc.owners[eid] = doc.owners.pop(nid)
                if nid in doc.again:
                    doc.again.discard(nid)
                    doc.again.add(eid)
            return f'<note {" ".join(attrs + a)}>{body}</note>'
        inner = "".join(f'<note xml:id="{nid}" {" ".join(a)}>{body}</note>' for nid, a, body in notes)
        return f'<chord {" ".join(attrs)}>{inner}</chord>'

    def _unit(self, key) -> Unit:
        li, part, ui = key
        return self.ann.lines[li].parts[part][ui]

    # ------------------------------------------------------------------ neighbours

    def _neighbour_measure(self, mi: MeasureInfo, ann: Annotation | None) -> None:
        layers = self._new_layers(mi.id)
        if ann is None:
            self.measure_end[mi.id] = NEIGHBOUR_TIME
            return
        if [s.name for s in ann.staves] != self.names:
            raise Unsupported("neighbour", "its pentagramas are not those of the crop")
        t = 0
        for i, col in enumerate(ann.columns):
            chosen = []
            start = t
            used: set[int] = set()
            for part, us in col.parts.items():
                for ui, u in enumerate(us):
                    side = u.stem or ("none" if u.figure == 1 else "up")
                    cands = [ly for ly in layers[part] if ly.side == side and id(ly) not in used]
                    ly = min(cands, key=lambda ly: ly.free) if cands else None
                    if ly is None:
                        ly = _Layer(side)
                        layers[part].append(ly)
                    used.add(id(ly))
                    dur = 0 if u.size in ("gr", "gr/") else duration(u.figure, u.dots)
                    chosen.append((part, ui, u, ly, dur))
                    start = max(start, ly.free)
            for part, ui, u, ly, dur in chosen:
                xu = copy.deepcopy(u)
                xu.grupo = None  # neighbour grupos are not drawn (a hook: plain columns)
                xu.number = None
                xu.trill = None
                eid = f"x{mi.id}c{i}{part}{ui}"
                xml = self._plain_xml(eid, xu, part)
                ly.events.append(_Event(start, (i, 1, ui), dur, xml))
                ly.free = start + dur
            durs = [d for *_, d in chosen if d > 0]
            t = start + (min(durs) if durs else GRACE_SLOT)
        self.measure_end[mi.id] = max([t, NEIGHBOUR_TIME // 2] + [ly.free for lys in layers.values() for ly in lys])

    def _plain_xml(self, eid: str, u: Unit, part: str, extra: str = "") -> str:
        """A unit that is not in truth (neighbours)."""
        attrs = [f'xml:id="{eid}"', f'dur="{u.figure}"']
        if u.dots:
            attrs.append(f'dots="{u.dots}"')
        if u.stem and u.figure > 1:
            attrs.append(f'stem.dir="{"up" if u.stem == "up" else "down"}"')
        if u.size == "gr":
            attrs.append('grace="acc"')
        elif u.size == "gr/":
            attrs.append('grace="unacc"')
        elif u.size == "sm":
            attrs.append('cue="true"')
        if extra:
            attrs.append(extra)
        notes = []
        for hi, h in enumerate(u.heads):
            body = f'<accid accid="{SIGN[h.sign]}"/>' if h.sign and not h.again else ""
            notes.append((f"{eid}_{hi}", f'pname="{h.letter.lower()}" oct="{h.octave}"', body))
        if len(notes) == 1:
            return f'<note {" ".join(attrs)} {notes[0][1]}>{notes[0][2]}</note>'
        return f'<chord {" ".join(attrs)}>' + "".join(
            f'<note xml:id="{n}" {a}>{b}</note>' for n, a, b in notes) + "</chord>"

    def _neighbours(self) -> None:
        if self.left_m:
            self._neighbour_measure(self.left_m, self.left_ann)
        if self.right_m:
            self._neighbour_measure(self.right_m, self.right_ann)

    def _add_neighbour_note(self, where: str, staff: str, xml: str, dur: int) -> None:
        """A continuation note in a new layer of a neighbour measure: at its end (left), at its start (right)."""
        mi = self.left_m if where == "left" else self.right_m
        end = self.measure_end[mi.id]
        t = max(0, end - dur) if where == "left" else 0
        ly = _Layer("cont", free=t + dur)
        ly.events.append(_Event(t, (10**6, 0, 0), dur, xml))
        self.layers[mi.id][staff].append(ly)

    # ------------------------------------------------------------------ grupos

    def _grupo_controls(self) -> None:
        doc = self.doc
        for gid, stems in self.grupo_stems.items():
            ids = [s["id"] for s in stems]
            counts = [s["counts"] for s in stems]
            for s in stems:
                n = BEAMS.get(s["figure"], 0)
                if max(s["counts"]) != n:
                    raise Unsupported("grupo counts", f"grupo {gid}: counts {s['counts']} for a figure {s['figure']}")
                doc.expected_counts[s["id"]] = s["counts"]
            # neighbours for a grupo that comes from or goes on outside the crop
            first, last = stems[0], stems[-1]
            if counts[0][0] > 0:
                if self.left_m is None:
                    raise Unsupported("grupo from the line before", f"grupo {gid}")
                ids.insert(0, self._continuation(first, counts[0][0], "left", gid))
                counts.insert(0, (0, counts[0][0]))
            if counts[-1][1] > 0:
                if self.right_m is None:
                    raise Unsupported("grupo to the next line", f"grupo {gid}")
                ids.append(self._continuation(last, counts[-1][1], "right", gid))
                counts.append((counts[-1][1], 0))
            if len(ids) < 2:
                raise Unsupported("grupo of one stem", f"grupo {gid}")
            beams = [max(c) for c in counts]
            for i in range(len(ids) - 1):
                joined = min(counts[i][1], counts[i + 1][0])
                if joined == 0:
                    raise Unsupported("grupo", f"grupo {gid}: no línea gruesa between two stems")
                if joined < min(beams[i], beams[i + 1]):
                    self.breaksec[ids[i]] = joined
                pl = counts[i][0] - (min(counts[i - 1][1], counts[i][0]) if i > 0 else 0)
                pr = counts[i][1] - joined
                if pl > 0 and pr > 0:
                    raise Unsupported("short líneas gruesas on both sides of a stem", f"grupo {gid}")
            bid = f"bm{gid}"
            doc.beams[bid] = {"grupo": gid, "stems": ids}
            plist = " ".join(f"#{x}" for x in ids)
            self._control(self._measure_of(ids[0]),
                          f'<beamSpan xml:id="{bid}" startid="#{ids[0]}" endid="#{ids[-1]}" plist="{plist}"/>')
        # breaksec is an attribute of the unit: rebuild the xml of the units that need it
        for mid, staves in self.layers.items():
            for lys in staves.values():
                for ly in lys:
                    for ev in ly.events:
                        m = re.match(r'<(note|chord) xml:id="([^"]+)"', ev.xml)
                        if m and m.group(2) in self.breaksec and "breaksec" not in ev.xml.split(">", 1)[0]:
                            ev.xml = ev.xml.replace(f'xml:id="{m.group(2)}"',
                                                    f'xml:id="{m.group(2)}" breaksec="{self.breaksec[m.group(2)]}"', 1)

    def _continuation(self, stem: dict, beams: int, where: str, gid: int) -> str:
        key = stem["keys"][0]
        u = stem["unit"]
        xu = Unit(heads=[copy.deepcopy(u.heads[0])], figure=FIGURE_OF_BEAMS[beams], stem=u.stem, size=u.size)
        xu.heads[0].sign = None
        xu.heads[0].tie = xu.heads[0].again = False
        eid = f"x{where}g{gid}"
        side = self.side(key[0], key[1], u)
        xu.stem = side if side in ("up", "dn") else "up"
        self._add_neighbour_note(where, key[1], self._plain_xml(eid, xu, key[1]), duration(xu.figure))
        return eid

    def _measure_of(self, eid: str) -> str:
        for mid, staves in self.layers.items():
            for lys in staves.values():
                for ly in lys:
                    for ev in ly.events:
                        if f'xml:id="{eid}"' in ev.xml:
                            return mid
        raise RuntimeError(f"no element {eid}")

    def _control(self, mid: str, xml: str) -> None:
        self.controls.setdefault(mid, []).append(xml)

    # ------------------------------------------------------------------ marks

    def _units_of_staff(self, staff: str) -> list[tuple[int, str]]:
        """(line index, element id) of every unit drawn on `staff` (cross-staff heads count), in order."""
        out = []
        for key, eid in self.unit_elem.items():
            if key[1] == staff:
                out.append((key[0], eid))
        return sorted(set(out))

    def _marks(self) -> None:
        doc = self.doc
        ann = self.ann
        lines = ann.lines
        first_col = self.first_col
        self.staff_def = {s.name: {"clef": s.clef} for s in ann.staves}
        self.start_key = _key(ann.key) if not self.first_of_line else "0"
        self.measure_scoredef: dict[str, str] = {}
        octavas: dict[str, dict] = {}
        cur_key = ann.key if not self.first_of_line else "0"  # the armadura in force at this mark (ann form: "3b")
        clef_now = {s.name: s.clef for s in ann.staves}
        for i, x in enumerate(lines):
            if not isinstance(x, Mark) or x.kind in ("bar", "rest"):  # rest: no MEI (the clutter draws rests)
                continue
            line = _line(i)
            si = self.seg_of_line.get(i, 0)
            mid = self.target_m[si].id
            at_start = not any(_is_col(y) and j < i for j, y in self.segments[si]["items"])
            if x.kind == "clef":
                if self.first_of_line and i < first_col:
                    self.staff_def[x.staff]["clef"] = x.value
                    doc.start_marks[(self.n[x.staff], "clef")] = line
                    continue
                clef_now[x.staff] = x.value
                shape, cl = CLEF[x.value]
                cid = f"k{line}"
                t = self.col_time[i]
                vis = self._free_layer(mid, x.staff, t)
                # Verovio reads a clef change in its own layer only: an invisible copy goes into every other layer,
                # after the note that sounds over the clef's time in that layer
                for k, ly in enumerate(self.layers[mid][x.staff]):
                    if ly is vis:
                        xml = f'<clef xml:id="{cid}" shape="{shape}" line="{cl}"/>'
                        ly.events.append(_Event(t, (i, 0, 0), 0, xml))
                    else:
                        xml = f'<clef xml:id="{cid}v{k}" shape="{shape}" line="{cl}" visible="false"/>'
                        ly.events.append(_Event(self._after_sounding(ly, t), (-1, i, 0), 0, xml))
                doc.owners[cid] = {"line": line}
            elif x.kind == "key":
                old_key, cur_key = cur_key, x.value
                if self.first_of_line and i < first_col:
                    self.start_key = _key(x.value)
                    for name in self.names:
                        doc.start_marks[(self.n[name], "keySig")] = line
                    continue
                if at_start and si > 0 or (at_start and si == 0 and self.left_m is not None):
                    self.measure_scoredef[mid] = _key(x.value)
                    doc.measure_keys[mid] = line
                    continue
                if x.value == "0" and old_key == "0":
                    raise Unsupported("key 0", "inside a compás with no armadura to cancel: nothing is drawn")
                for name in self.names:
                    kid = f"y{line}{name}"
                    ly = self._free_layer(mid, name, self.col_time[i])
                    xml = (_cancel_key_xml(kid, old_key, clef_now[name]) if x.value == "0"
                           else f'<keySig xml:id="{kid}" sig="{_key(x.value)}" cancelaccid="none"/>')
                    ly.events.append(_Event(self.col_time[i], (i, 0, 0), 0, xml))
                    doc.owners[kid] = {"line": line}
            elif x.kind in OCTAVA:
                o = octavas.setdefault(x.staff, {})
                if x.value == "start":
                    if o.get("start") is not None and o.get("end") is None:
                        raise Unsupported("octava", "two starts")
                    octavas[x.staff] = {"start": i, "kind": x.kind}
                else:
                    if o.get("kind") not in (None, x.kind):
                        raise Unsupported("octava", "the end is not of the kind of the start")
                    o["end"] = i
                    o["kind"] = x.kind
                    self._octava(x.staff, o)
                    octavas[x.staff] = {}
            elif x.kind == "zzend":
                pass  # with the trills
            else:
                raise Unsupported("mark", x.kind)
        for staff, o in octavas.items():
            if o.get("start") is not None:
                self._octava(staff, o)

    def _octava(self, staff: str, o: dict) -> None:
        doc = self.doc
        dis, place_ = OCTAVA[o["kind"]]
        units = self._units_of_staff(staff)
        start, end = o.get("start"), o.get("end")
        oid = f"o{_line(start if start is not None else end)}"
        attrs = [f'xml:id="{oid}"', f'dis="{dis}"', f'dis.place="{place_}"', f'staff="{self.n[staff]}"']
        if start is not None:
            after = [e for li, e in units if li > start]
            if not after:
                raise Unsupported("octava", "no note of its pentagrama after the start")
            attrs.append(f'startid="#{after[0]}"')
            mid = self._measure_of(after[0])
        else:
            if self.left_m is None:
                raise Unsupported("octava from the line before", "")
            # a hidden start in the left neighbour
            xid = f"xo{_line(end)}"
            self._add_neighbour_note("left", staff, f'<space xml:id="{xid}" dur="8"/>', WHOLE // 8)
            attrs.append(f'startid="#{xid}"')
            mid = self.left_m.id
        if end is not None:
            before = [e for li, e in units if li < end]
            if not before:
                raise Unsupported("octava", "no note of its pentagrama before the end")
            attrs.append(f'endid="#{before[-1]}"')
        else:
            if self.right_m is None:
                last = units[-1][1]
                attrs.append(f'endid="#{last}"')
            else:
                xid = f"xoe{oid}"
                self._add_neighbour_note("right", staff, f'<space xml:id="{xid}" dur="4"/>', WHOLE // 4)
                attrs.append(f'endid="#{xid}"')
        doc.owners[oid] = {"line": _line(start) if start is not None else _line(end)}
        if start is not None and end is not None:
            doc.owners[oid]["end_line"] = _line(end)
        self._control(mid, f'<octave {" ".join(attrs)} lform="dashed"/>')

    # ------------------------------------------------------------------ numbers, trills, ties

    def _tuplets(self) -> None:
        doc = self.doc
        groups: dict[int, list] = {}
        for li, x in enumerate(self.ann.lines):
            if not isinstance(x, Column):
                continue
            for part, us in x.parts.items():
                for ui, u in enumerate(us):
                    if u.number is not None:
                        groups.setdefault(u.number[0], []).append(((li, part, ui), u))
        for tid, members in groups.items():
            ns = {u.number[1] for _, u in members}
            if len(ns) != 1:
                raise Unsupported("tuplet", f"t{tid} with two numbers")
            n = ns.pop()
            elems = []
            for key, _ in members:
                e = self.unit_elem[key]
                if e not in elems:
                    elems.append(e)
            grupos = {u.grupo for _, u in members}
            beamed = None not in grupos and len(grupos) == 1
            if beamed:
                gstems = [s["id"] for s in self.grupo_stems[grupos.pop()]]
                beamed = gstems == elems
            line = _line(members[0][0][0])
            tid_x = f"t{line}n{tid}"
            staff = self.n[members[0][0][1]]
            doc.tuplets[tid_x] = {"line": line, "n": n, "units": elems}
            doc.owners[tid_x] = {"line": line}
            self._control(
                self._measure_of(elems[0]),
                f'<tupletSpan xml:id="{tid_x}" startid="#{elems[0]}" endid="#{elems[-1]}" num="{n}" numbase="{n}" '
                f'staff="{staff}" num.visible="true" bracket.visible="{"false" if beamed else "true"}"/>',
            )

    def _trills(self) -> None:
        doc = self.doc
        lines = self.ann.lines
        open_: dict[str, tuple] = {}
        pending = []
        for li, x in enumerate(lines):
            if isinstance(x, Column):
                for part, us in x.parts.items():
                    for ui, u in enumerate(us):
                        if u.trill is not None:
                            pending.append(((li, part, ui), u))
                            if u.trill[0] == "trzz":
                                open_[part] = ((li, part, ui), u, len(pending) - 1)
            elif isinstance(x, Mark) and x.kind == "zzend":
                if x.staff not in open_:
                    raise Unsupported("zzend", "no wavy line of a trino open on that pentagrama")
                key, u, idx = open_.pop(x.staff)
                pending[idx] = (key, u, li)
        for item in pending:
            key, u = item[0], item[1]
            zz_end = item[2] if len(item) > 2 else None
            kind, sign = u.trill
            eid = self.unit_elem[key]
            rid = f"r{_line(key[0])}{key[1]}{key[2]}"
            staff = self.n[key[1]]
            acc = f' accidupper="{SIGN[sign]}"' if sign else ""
            mid = self._measure_of(eid)
            self.doc.owners[rid] = {"line": _line(key[0]), "part": key[1], "unit": key[2]}
            if kind == "tr":
                self._control(mid, f'<trill xml:id="{rid}" startid="#{eid}" staff="{staff}"{acc}/>')
            elif kind == "zz":
                self._control(mid, f'<mordent xml:id="{rid}" startid="#{eid}" staff="{staff}" form="upper"{acc}/>')
            else:
                end = self._wavy_end(key[0], zz_end, mid)
                if zz_end is not None:
                    self.doc.owners[rid]["end_line"] = _line(zz_end)
                self._control(mid, f'<trill xml:id="{rid}" startid="#{eid}" staff="{staff}" extender="true" {end}{acc}/>')

    def _wavy_end(self, li: int, zz_end: int | None, mid: str) -> str:
        """The end of a wavy line: the first element of the column after `zzend` (or after the trill's own column), in
        the same measure; else the end of the measure."""
        after = zz_end if zz_end is not None else li
        seg = self.seg_of_line[li]
        if zz_end is not None and self.seg_of_line.get(zz_end) != seg:
            raise Unsupported("zzend", "the wavy line crosses a bar line")
        for j, x in self.segments[seg]["items"]:
            if j > after and isinstance(x, Column):
                for part, us in x.parts.items():
                    return f'endid="#{self.unit_elem[(j, part, 0)]}"'
        # to the end of the measure: tstamp2 in beats of 4/4 (Verovio's default meter)
        # (Verovio draws no wiggle when the line is shorter than about 1.5 beats: a trzz on a short last note gets the
        # measure a little longer; `labels.fix_wavy` then cuts the line where the format puts its end)
        beats = self.measure_end[mid] / (WHOLE / 4)
        onset = self.col_time[li] / (WHOLE / 4)
        return f'tstamp2="0m+{max(beats + 0.9, onset + 1.65):.3f}"'

    def _ties(self) -> None:
        doc = self.doc
        lines = self.ann.lines
        for li, x in enumerate(lines):
            if not isinstance(x, Column):
                continue
            for part, us in x.parts.items():
                for ui, u in enumerate(us):
                    for hi, h in enumerate(u.heads):
                        if not h.tie:
                            continue
                        key = (li, part, ui)
                        target_id = self._head_id(key, hi)
                        si = self.seg_of_line[li]
                        start = None
                        if si > 0:
                            for j, y in reversed(self.segments[si - 1]["items"]):
                                if not isinstance(y, Column):
                                    continue
                                for k, (p2, us2) in enumerate(y.parts.items()):
                                    if p2 != part:
                                        continue
                                    for ui2, u2 in enumerate(us2):
                                        for hi2, h2 in enumerate(u2.heads):
                                            if h2.step == h.step and not h2.again:
                                                start = self._head_id((j, p2, ui2), hi2)
                                                break
                                        if start:
                                            break
                                if start:
                                    break
                            if start is None:
                                raise Unsupported("~", "no head at that height in the compás before")
                            mid = self._measure_of_note(start)
                        else:
                            if self.left_m is None:
                                # the tie comes from the line before: Verovio cannot draw it in one system
                                self.truth.lines[li].parts[part][ui].heads[hi].tie = False
                                self.changes.append(f"line {_line(li)}: `~` dropped (a tie from the line before)")
                                continue
                            xid = f"xt{_line(li)}{part}{ui}_{hi}"
                            xu = Unit(heads=[copy.deepcopy(h)], figure=4)
                            xu.heads[0].tie = False
                            xu.heads[0].sign = None
                            self._add_neighbour_note("left", part, self._plain_xml(xid, xu, part), WHOLE // 4)
                            start = xid
                            mid = self.left_m.id
                        tid = f"ti{_line(li)}{part}{ui}_{hi}"
                        doc.ties[tid] = {"line": _line(li), "part": part, "unit": ui, "head": hi}
                        self._control(mid, f'<tie xml:id="{tid}" startid="#{start}" endid="#{target_id}"/>')

    def _head_id(self, key, hi: int) -> str:
        eid = self.unit_elem[key]
        u = self._unit(key)
        if eid == _uid(*key) and len(u.heads) == 1 and key not in self.merged and len(self.host_parts.get(eid, [key])) == 1:
            return eid
        return f"h{key[0] + 3}{key[1]}{key[2]}_{hi}"

    def _measure_of_note(self, nid: str) -> str:
        for mid, staves in self.layers.items():
            for lys in staves.values():
                for ly in lys:
                    for ev in ly.events:
                        if f'xml:id="{nid}"' in ev.xml:
                            return mid
        raise RuntimeError(nid)

    # ------------------------------------------------------------------ clutter

    def _clutter(self) -> None:
        for zi, c in enumerate(self.clutter):
            xml = re.sub(r"\{unit:(\d+):([A-Z]):(\d+)\}",
                         lambda m: self.unit_elem[(int(m.group(1)) - 3, m.group(2), int(m.group(3)))], c.xml)
            if c.kind == "attr":
                key = (c.unit[0] - 3, c.unit[1], c.unit[2])
                eid = self.unit_elem[key]
                if len(c.unit) > 3:  # (line, part, unit, head): on the printed sign of that head (G3: parentheses)
                    self._add_accid_attr(eid, self._head_id(key, c.unit[3]), xml)
                    continue
                self._add_attr(eid, xml)
                continue
            if 'xml:id="' not in xml.split(">", 1)[0]:
                xml = re.sub(r"^<(\w+)", rf'<\1 xml:id="z{zi}"', xml, count=1)
            mid = self._clutter_measure(c.measure)
            if c.kind == "control":
                self._control(mid, xml)
            elif c.kind == "note":
                if c.line is not None:
                    li = c.line - 3
                    mid = self.target_m[self.seg_of_line[li]].id
                    t = self.col_time[li]
                else:
                    t = self.measure_end[mid]
                self._register_ghost(xml, c)
                m = re.search(r'dur="(\d+)"', xml)
                dots = len(re.search(r'dots="(\d)"', xml).group(1)) if 'dots="' in xml else 0
                dur = duration(int(m.group(1)), int(dots)) if m else 0
                lys = [ly for ly in self.layers[mid][c.staff] if ly.free <= t]
                if lys:
                    ly = lys[0]
                else:
                    ly = _Layer("clutter")
                    self.layers[mid][c.staff].append(ly)
                ly.events.append(_Event(t, (c.line or 10**6, 2, zi), dur, xml))
                ly.free = t + dur
            else:
                raise ValueError(f"clutter kind {c.kind}")

    def _register_ghost(self, xml: str, c: Clutter) -> None:
        """A clutter `<note pname= oct=>` at a column whose unit has a head at that pitch is drawn on top of that head."""
        m = re.match(r'<note [^>]*xml:id="(z\d+)"', xml)
        pn, oc = re.search(r'pname="(\w)"', xml), re.search(r'oct="(\d)"', xml)
        if not (m and pn and oc and c.line is not None and c.staff):
            return
        col = self.truth.lines[c.line - 3]
        if not isinstance(col, Column):
            return
        for ui, u in enumerate(col.parts.get(c.staff, [])):
            for hi, h in enumerate(u.heads):
                if h.letter.lower() == pn.group(1) and str(h.octave) == oc.group(1) and not h.again:
                    self.doc.ghosts[m.group(1)] = {"line": c.line, "part": c.staff, "unit": ui, "head": hi}
                    return

    def _clutter_measure(self, where) -> str:
        if where == "left":
            if not self.left_m:
                raise Unsupported("clutter", "no left neighbour")
            return self.left_m.id
        if where == "right":
            if not self.right_m:
                raise Unsupported("clutter", "no right neighbour")
            return self.right_m.id
        return self.target_m[int(where)].id

    def _add_attr(self, eid: str, attrs: str) -> None:
        for staves in self.layers.values():
            for lys in staves.values():
                for ly in lys:
                    for ev in ly.events:
                        if f'xml:id="{eid}"' in ev.xml:
                            ev.xml = ev.xml.replace(f'xml:id="{eid}"', f'xml:id="{eid}" {attrs}', 1)
                            return

    def _add_accid_attr(self, eid: str, nid: str, attrs: str) -> None:
        """Attributes on the `<accid>` of the note `nid` inside the unit element `eid` (nothing when it has none)."""
        for staves in self.layers.values():
            for lys in staves.values():
                for ly in lys:
                    for ev in ly.events:
                        if f'xml:id="{eid}"' not in ev.xml:
                            continue
                        at = ev.xml.find(f'xml:id="{nid}"')
                        end = ev.xml.find("</note>", at)
                        acc = ev.xml.find("<accid ", at, end)
                        if at >= 0 and acc >= 0:
                            ev.xml = ev.xml[:acc] + f"<accid {attrs} " + ev.xml[acc + len("<accid "):]
                        return

    # ------------------------------------------------------------------ the text

    def _layer_xml(self, ly: _Layer, end: int, n: int) -> str:
        out = []
        cursor = 0
        for ev in sorted(ly.events, key=lambda e: (e.t, e.order)):
            if ev.t < cursor:
                raise RuntimeError(f"two events overlap in a layer at {ev.t} < {cursor}")
            out.append(_spaces(ev.t - cursor))
            out.append(ev.xml)
            cursor = ev.t + ev.dur
        if end > cursor:
            out.append(_spaces(end - cursor))
        return f'<layer n="{n}">{"".join(out)}</layer>'

    def _mei(self) -> str:
        doc = self.doc
        staff_defs = []
        for name in self.names:
            shape, line = CLEF[self.staff_def[name]["clef"]]
            scale = f' scale="{SMALL_STAFF_SCALE}%"' if name in self.small_staves else ""
            staff_defs.append(f'<staffDef n="{self.n[name]}" lines="5" clef.shape="{shape}" clef.line="{line}"{scale}/>')
        sym = ' symbol="brace"' if self.first_of_line and len(self.names) > 1 else ""
        score_def = (f'<scoreDef key.sig="{self.start_key}" keysig.cancelaccid="none">'
                     f'<staffGrp{sym} bar.thru="false">{"".join(staff_defs)}</staffGrp></scoreDef>')
        measures = []
        for mi in doc.measures:
            end = self.measure_end[mi.id]
            staves = []
            for name in self.names:
                lys = self.layers[mi.id][name] or [_Layer("up")]
                staves.append(f'<staff n="{self.n[name]}">'
                              + "".join(self._layer_xml(ly, end, k + 1) for k, ly in enumerate(lys)) + "</staff>")
            attrs = f'xml:id="{mi.id}" right="{mi.right}"' + (f' left="{mi.left}"' if mi.left else "")
            pre = ""
            if mi.id in self.measure_scoredef:
                pre = f'<scoreDef key.sig="{self.measure_scoredef[mi.id]}" keysig.cancelaccid="none"/>'
            measures.append(f'{pre}<measure {attrs}>{"".join(staves)}{"".join(self.controls.get(mi.id, []))}</measure>')
        return ('<?xml version="1.0" encoding="UTF-8"?><mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.0">'
                '<meiHead><fileDesc><titleStmt><title/></titleStmt><pubStmt/></fileDesc></meiHead><music><body><mdiv>'
                f'<score>{score_def}<section>{"".join(measures)}</section></score></mdiv></body></music></mei>')


def _mark_text(m) -> str:
    return " ".join(x for x in (m.kind, m.staff, m.value) if x)


def to_mei(
    ann: Annotation | str,
    *,
    left: Annotation | str | None = None,
    right: Annotation | str | None = None,
    clutter: list[Clutter] | None = None,
    variants: dict | None = None,
) -> MeiDoc:
    """The MEI of `ann` (parsed, or its text).

    `left`, `right`: the annotation of the compás before / after, drawn in the neighbour measures (not in truth; its
    columns only: its grupos, numbers and trills are not drawn). `clutter`: things to draw that the OCR must ignore.
    `variants`: drawing choices that do not change the truth: {"hollow": {(line, part, unit)}} draws those units of a grupo
    with a hollow head. Raises `Unsupported`.
    """
    if isinstance(ann, str):
        ann = parse(ann)
    if isinstance(left, str):
        left = parse(left)
    if isinstance(right, str):
        right = parse(right)
    return _Builder(ann, left, right, clutter, variants).build()
