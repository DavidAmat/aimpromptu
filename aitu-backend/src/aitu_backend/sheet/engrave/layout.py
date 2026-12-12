"""Layout of an F1-bars sheet: voices, rests, accidentals, stems, columns, spacing, lines, beams.

Input is a bars :class:`~aitu_backend.sheet.sheet.data.Sheet` (``f1.read`` of an F1-bars text, or
``from_ir``). The sheet content has no rests, no voices, no stems and no printed accidentals (phase 4),
so this module derives them:

* voices: per staff and bar, chords (same time, figure and tags) and whole beam groups go into the
  first voice that is free; with two or more voices the highest voice stems up, the others down;
* rests: times when the staff is silent (no note of any voice sounds) get visible rests (split on the beat), a
  staff with no note in a bar gets a whole-bar rest; ``Options.voice_rests`` gives the classical rule instead (every
  gap of the first voice, also over the notes of another voice);
* printed accidentals: rule ``spell.10`` with bars (an accidental is printed when the spelled alter
  differs from the key signature or from the last alter of the same step and octave in the bar);
* stems: single voice by the note furthest from the middle line; a beam group shares one direction;
  a beam group with notes in both staves is drawn between the staves (right-hand stems down,
  left-hand stems up).

Spacing follows ``engrave.spacing`` (duration, not content; no compression inside beams; no extra gap
between beam groups; additive justification). All lengths are in staff spaces, y grows downward; y of a
staff element is relative to the top line of its staff.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction

from aitu_backend.sheet.engrave import glyphs, vrv
from aitu_backend.sheet.engrave.glyphs import box
from aitu_backend.sheet.engrave.spacing import SpacingModel, load
from aitu_backend.sheet.sheet.common import figure_quarters
from aitu_backend.sheet.sheet.data import Note, Sheet, beat_unit

__all__ = ["Options", "Engraving", "engrave"]

STEPS = "CDEFGAB"
BOTTOM_LINE = {"G2": 30, "F4": 18, "C3": 24, "C4": 22}  # diatonic index of the bottom line per clef
DEFAULT_CLEF = {1: "G2", 2: "F4"}
HEAD_W = box(
    "noteheadBlack"
).width  # Leland 1.30 (Bravura 1.18); refreshed by _metrics() for the active font
WHOLE_W = box("noteheadWhole").width
STEM_W = 0.12
STAFF_LINE_W = 0.13
BAR_W = 0.16
LEDGER_W = 0.16
LEDGER_EXT = 0.4
BEAM_T = 0.65  # Chopin first editions: single beams 0.71 ss on the scans (other editions 0.55, ink included); E09 §9
BEAM_PITCH = 0.75
STEM_LEN = 3.5
ACC_GAP = 0.16
DOT_GAP = 0.3
GRACE_SCALE = 0.65
HOLLOW = 2  # the figures up to this one have a hollow head: redonda, blanca
FINGER_SCALE = 0.6  # finger digits (the tuplet digits, smaller)
FINGER_GAP = 0.2  # between the finger column of a chord and its accidentals / noteheads
FINGER_STEP = 0.95  # minimum distance between two finger digits of one chord (a second apart: 0.5)
CHANGE_CLEF_W = 2.0
SHARP_POS = [8, 5, 9, 6, 3, 7, 4]  # treble staff positions of the key signature (bass: 2 lower)
FLAT_POS = [4, 7, 3, 6, 2, 5, 1]
SHARP_ORDER = "FCGDAEB"
ACC_GLYPH = {
    -2: "accidentalDoubleFlat",
    -1: "accidentalFlat",
    0: "accidentalNatural",
    1: "accidentalSharp",
    2: "accidentalDoubleSharp",
}
# Beam slant (user feedback 2026-10-20; measured on the Chopin first editions, E09 README §9): the beam rises about
# two thirds of the interval between its end notes (second 0.37 ss, third 0.63, fifth 1.06, octave 2.4; flat in
# only 9 % of seconds), also when an inner note goes past the ends (flat in 5 %); it stays flat only when the end
# notes are the same. Replaces phase 9's table (flat for a second, at most 1 ss, flat when concave).
BEAM_RISE = 0.65  # rise / interval between the end notes (staff spaces)
BEAM_MAX_RISE = 3.0
BEAM_MAX_SLOPE = 0.33  # staff spaces of rise per staff space of length (prints: 0.11 for seconds, 0.33 beyond octave)
REST_GLYPH = {
    0: "restDoubleWhole",
    1: "restWhole",
    2: "restHalf",
    4: "restQuarter",
    8: "rest8th",
    16: "rest16th",
    32: "rest32nd",
    64: "rest64th",
    128: "rest128th",
}
FLAGS = {8: "8th", 16: "16th", 32: "32nd", 64: "64th", 128: "64th"}
DOT_R = 0.0  # > 0: augmentation dots drawn as circles of this radius (Verovio), centre DOT_GAP after the head

# Drawing styles (phase 10B). "verovio" (default since 2026-10-20, the user's choice): Verovio 6.3's look, measured on
# its SVG and ported from its code (``vrv``): Leipzig glyphs, staff lines 0.072, stems 0.10, ledger lines 0.12
# extending 0.27, barlines 0.15, beams 0.5 thick and 0.75 apart, round dots of radius 0.2 at 0.5 after the head,
# grace notes x 0.75, Verovio's stem lengths, beam places, slopes and stubs, Verovio's brace. "op62": the phase 10
# engraving after the user's second review (E09 README §9): heads drawn from the Op. 62 first edition, Leland,
# Leipzig flat, beams 0.65 thick slanting 0.65 x the interval, left-hand beams below.
STYLES = {
    "verovio": dict(
        font="Leipzig",
        engraved=False,
        glyph_font={},
        STAFF_LINE_W=13 / 180,
        STEM_W=18 / 180,
        BAR_W=27 / 180,
        LEDGER_W=22 / 180,
        LEDGER_EXT=48 / 180,
        BEAM_T=0.5,
        BEAM_PITCH=0.75,
        DOT_GAP=0.5,
        DOT_R=0.2,
        GRACE_SCALE=0.75,
    ),
    "op62": dict(
        font="Leland",
        engraved=True,
        glyph_font={"accidentalFlat": "Leipzig", "accidentalDoubleFlat": "Leipzig"},
        STAFF_LINE_W=0.13,
        STEM_W=0.12,
        BAR_W=0.16,
        LEDGER_W=0.16,
        LEDGER_EXT=0.4,
        BEAM_T=0.65,
        BEAM_PITCH=0.75,
        DOT_GAP=0.3,
        DOT_R=0.0,
        GRACE_SCALE=0.65,
    ),
}
STYLE = {"name": "verovio"}


def set_style(name: str) -> None:
    """Switch the drawing style (glyphs and the drawing constants and rules of this module)."""
    st = STYLES[name]
    glyphs.GLYPH_FONT.clear()
    glyphs.GLYPH_FONT.update(st["glyph_font"])
    glyphs.set_engraved(st["engraved"])
    glyphs.set_font(st["font"])
    globals().update({k: v for k, v in st.items() if k.isupper()})
    STYLE["name"] = name
    _metrics()


def _vrv() -> bool:
    return STYLE["name"] == "verovio"


@dataclass
class Options:
    width: float = 130.0  # staff width in staff spaces (Breitkopf line: 120-132)
    model: SpacingModel | None = None
    min_staff_gap: float = 6.0  # treble bottom line -> bass top line
    system_gap: float = 5.0  # paper between the lowest ink of a system and the highest of the next
    bar_numbers: bool = True
    justify_last: bool = False
    breaks: list[int] | None = None  # bar indices that start a system (None: fill lines greedily)
    clearance: float | None = None  # override model.clearance
    first_meter: bool = (
        True  # print the meter at the first bar (False: a passage from inside a piece)
    )
    auto_ottava: bool = True  # 8va over high treble runs when the sheet has no ottava of its own
    merge_unisons: bool = (
        True  # one notehead for the same pitch at the same time in one staff (user, phase 11)
    )
    # rests of the upper voice over the notes of another voice (classical two-voice writing); off: a rest only where
    # the hand is silent (user, phase 14: F1 has no voices, a rest over a chord the hand plays makes no sense)
    voice_rests: bool = False
    # comparisons only (phase 10B): x positions taken from a Verovio render of the same content, in staff spaces from
    # the staff start: {"chords": {chord_id: x of the notehead's left edge}, "bars": {bar index: closing barline x},
    # "clef": x, "key": [x, ...], "meter": x, "gap": staff gap}; the engine's own spacing is not used where given
    align: dict | None = None


# ------------------------------------------------------------------ model of the music


@dataclass
class Head:
    note: Note
    pos: int  # staff step, 0 = bottom line
    side: int = 0  # 1 = on the other side of the stem (a second in a chord)
    acc: int | None = None  # printed accidental (alter), None = none
    acc_off: float = 0.0  # left edge of the accidental, distance to the left of the chord x


@dataclass
class Chord:
    staff: int
    voice: int
    bar: int
    time: Fraction
    dur: Fraction
    figure: int
    dots: int
    tuplet: str | None
    beam: int | None
    tgroup: int | None
    notes: list[Note]  # empty: a rest
    graces: list[list[Note]] = field(default_factory=list)
    clef: str = "G2"
    heads: list[Head] = field(default_factory=list)
    grace_heads: list[list[Head]] = field(default_factory=list)
    stem: int = 0  # +1 up, -1 down, 0 none
    beamed: bool = False
    cross: bool = False  # member of a beam group drawn between the staves
    shift: float = 0.0
    left: float = 0.0
    right: float = field(default_factory=lambda: HEAD_W)
    x: float = 0.0
    measure_rest: bool = False
    nvoices: int = 1
    rpos: float | None = None  # staff step of a rest
    stem_end: float | None = None  # y of the stem end (staff-relative; cross-staff: system y)
    ornaments: set[str] = field(default_factory=set)
    ottava: int = 0
    finger_off: float | None = (
        None  # chords with 2+ fingers: distance from x to the right edge of the finger column
    )
    ink_top: float | None = (
        None  # highest ink of ornaments / fingers above the chord (staff y), for tuplets and 8va
    )
    ink_bot: float | None = None  # lowest ink of fingers below the chord
    grace_boxes: list[tuple[int, int, int, int]] | None = (
        None  # Verovio style: grace stems and flags (vrv units)
    )
    grace_x: list[float] | None = None  # comparisons only: x of each grace slot (Options.align)
    column_room: float = (
        0.0  # the signs of the other voices of its column reach this far left of x (two voices)
    )
    trill_wave: tuple | None = (
        None  # the frames engine: (x, y, end column) of the wavy line of its trill
    )
    beam_line: tuple | None = None
    dot_locs: set[int] | None = None  # Verovio style: staff steps of the dots
    dot_x: float = (
        0.0  # Verovio style: x of the first dot's centre  # Verovio style: (x, y, slope, above) of the drawn beam's outer edge (staff y)
    )
    # A sheet read as printed (the frames engine; implementation 08, Phase 2): the beam lines (left, right) of the
    # chord's stem (``Note.beam_counts``; None: from the figures), and a chord of second stems only (``Note.stem2``):
    # it draws its stem, flag and beam lines, never a head.
    counts: tuple[int, int] | None = None
    stem2: bool = False
    # Grace notes drawn after the chord (``Note.grace_after``, the end of a trill), one slot per frame, and their
    # heads; ``after_x``: the right of the chord's own ink, from the chord x, ``after_w``: the width of the grace
    # notes (``_extents``); ``after_left``: where the frames engine draws them (at the end of the note, before the
    # next column; None: right after the chord). ``grace_slash``: a group of slashed grace notes gets its slash on
    # the first stem (a printed sheet; implementation 08, Phase 2, spec 5.9).
    graces_after: list[list[Note]] = field(default_factory=list)
    after_heads: list[list[Head]] = field(default_factory=list)
    after_x: float = 0.0
    after_w: float = 0.0
    after_left: float | None = None
    grace_slash: bool = False
    # ``small``: every note of the chord is small print played in time (``Note.print_small``; set by the frames
    # engine only): a thinner and shorter stem and a smaller flag; a beam group of small chords only has thinner and
    # closer beam lines, as grace notes (implementation 08, Phase 2).
    small: bool = False
    # ``grace_figures``: a sheet read as printed (set by the frames engine only): each grace note is drawn with its own
    # figure (a lone one: 8 one flag, 16 two, 32 three; 4 no flag; 2 a hollow head), and grace notes of a negra or
    # longer are never beamed (implementation 08, Phase 2, e5). False: every grace note as a corchea, as before.
    grace_figures: bool = False
    # ``stem_stop``: a printed sheet (set by the frames engine only; review 3): the stem of this chord ends no further
    # than this staff y (a voice aligned under the head of another voice with its stem on the same side: a short
    # stem, as the print has it). None: the stem's own length.
    stem_stop: float | None = None
    # ``sign_scale``: the size of the signs of the chord's heads (a printed sheet: small in a dense grupo or chord, set
    # by the frames engine; review 2 of 08). 1.0: as before.
    sign_scale: float = 1.0
    # ``grace_cross``: a printed sheet (set by the frames engine only; review 3, r3-adorno-dos-manos): the grupos
    # (``Note.beam``) of the grace notes of this chord that go from one hand to the other. Their slots hold notes of
    # either staff (each head on its own staff), in the order of the print, and their stems and beam are drawn between
    # the staves once the space between them is known (:func:`draw_cross_graces`). ``grace_clefs``: clef changes
    # inside those grace notes, (slot, staff, clef glyph, room, frame): the clef stands before that slot.
    grace_cross: frozenset = frozenset()
    grace_clefs: tuple = ()
    # ``grace_target`` (the frames engine's ``Options.grace_place`` only; implementation 08, 3B.4.6): the x of the
    # head of each grace slot relative to the chord's x, as printed (None: no target); :func:`_grace_positions` puts
    # the grace notes as near to it as their own room lets them, never nearer their note than without it
    grace_target: tuple = ()

    @property
    def rest(self) -> bool:
        return not self.notes

    @property
    def head_w(self) -> float:
        return WHOLE_W if self.figure in (0, 1) else HEAD_W

    @property
    def levels(self) -> int:
        return {8: 1, 16: 2, 32: 3, 64: 4, 128: 5}.get(self.figure, 0)


@dataclass
class Column:
    bar: int
    time: Fraction
    chords: list[Chord]
    left: float = 0.0
    right: float = field(default_factory=lambda: HEAD_W)
    accidental: bool = False
    rest_only: bool = False
    clef_changes: list[tuple[int, str]] = field(
        default_factory=list
    )  # (staff, clef) drawn before the column
    x: float = 0.0
    lefts: dict[int, float] = field(default_factory=dict)  # per staff
    rights: dict[int, float] = field(default_factory=dict)


@dataclass
class BarLayout:
    index: int
    start: Fraction
    end: Fraction
    columns: list[Column]
    lead: float = 0.0  # barline -> first column x (after the start items)
    start_items: float = 0.0  # width of key / meter changes drawn after the barline
    trail: float = 0.0  # width of clef changes drawn before the closing barline
    trail_clefs: list[tuple[int, str]] = field(default_factory=list)
    nat: list[float] = field(default_factory=list)  # natural gaps (columns, then column -> barline)
    mins: list[float] = field(default_factory=list)
    x0: float = 0.0
    x1: float = 0.0
    key_change: bool = False
    meter_change: bool = False
    measure_rests: list[Chord] = field(default_factory=list)


@dataclass
class Prim:
    kind: str  # "g" glyph (name, x, y, scale, rotate), "l" line (x1, y1, x2, y2, w, dash), "p" polygon (points),
    # "t" a lyrics piece of the frames engine (x, y, lines, size, index, first frame, end frame; Phase 8A++ adds
    #     its style: font, bold, italic, width, part), its lines already wrapped; "n" a frame number of the frames
    #     engine (x, baseline y, digits, scale, frame), drawn with the tuplet digits from x (a ":" as two dots); its
    #     class (``frame-number``, ``frame-time``) names the ``<g>`` of the SVG
    staff: int  # 1 / 2: y relative to that staff's top line; 0: system y (treble top line = 0)
    data: tuple
    cls: str = ""
    ref: str = (
        ""  # a notehead: "<frame>:<midi>" of its note (``note_ref``), for the player to light it
    )


def note_ref(n: Note) -> str:
    """The identifier of a note in the SVG (``data-note``): its matrix column and MIDI pitch, ``"412:64"``; a notehead
    that also stands for unisons merged into it (``merge_unisons``) names them all, ``"29:82 31:82"``. A second stem
    (``Note.stem2``) is not a head: it has none.
    """
    if n.stem2:
        return ""
    if n.ref is not None:
        return n.ref
    return f"{n.frame}:{n.midi}" if n.frame is not None else ""


@dataclass
class System:
    bars: list[BarLayout]
    width: float  # staff line length
    header: float
    prims: list[Prim] = field(default_factory=list)
    gap: float = 6.0
    top: float = 0.0  # page y of the treble top line
    ymin: float = 0.0
    ymax: float = 0.0
    # The pentagrama extra of the frames engine (``Sheet.extra_staff``; implementation 08, Phase 2, spec 5.11), on a
    # line that draws it: the system y of its top line (its primitives are staff 3) and its staff space (0.7 small).
    extra_top: float | None = None
    extra_space: float = 1.0
    # the second pentagrama extra (staff 4, review 3 of implementation 08): the same, for its primitives
    extra2_top: float | None = None
    extra2_space: float = 1.0

    @property
    def bass_top(self) -> float:
        return 4 + self.gap


@dataclass
class Engraving:
    systems: list[System]
    width: float
    height: float
    columns: list[
        dict
    ]  # for metrics: system, bar, label, time, x (notehead left edge), staves, ioi
    beams: list[dict]  # drawn beam groups: id, system, staves, members
    margin: float = 3.0


# ------------------------------------------------------------------ helpers


def _dur(n: Note) -> Fraction:
    q = figure_quarters(n.figure, n.dots)
    if n.tuplet:
        a, b = (int(x) for x in n.tuplet.split("/"))
        q = q * b / a
    return q


def _written_octave(n: Note) -> int:
    return n.octave - (n.ottava or 0)


def pos_of(n: Note, clef: str, ottava: int | None = None) -> int:
    """The staff step of a head. ``ottava`` (the frames engine): the octava of the head's column, which its octava line
    shows, in place of the note's own (implementation 08, Phase 2)."""
    octave = _written_octave(n) if ottava is None else n.octave - ottava
    return 7 * octave + STEPS.index(n.step) - BOTTOM_LINE.get(clef, 30)


def y_of(pos: float) -> float:
    return (8 - pos) * 0.5


def key_alters(fifths: int) -> dict[str, int]:
    out = {s: 0 for s in STEPS}
    if fifths > 0:
        for s in SHARP_ORDER[:fifths]:
            out[s] = 1
    elif fifths < 0:
        for s in SHARP_ORDER[::-1][:-fifths]:
            out[s] = -1
    return out


def _compound(meter: str) -> bool:
    num, den = (int(x) for x in meter.split("/"))
    return num in (6, 9, 12) and den >= 8


REST_VALUES = [
    (Fraction(4), 1, 0),
    (Fraction(3), 2, 1),
    (Fraction(2), 2, 0),
    (Fraction(3, 2), 4, 1),
    (Fraction(1), 4, 0),
    (Fraction(3, 4), 8, 1),
    (Fraction(1, 2), 8, 0),
    (Fraction(1, 4), 16, 0),
    (Fraction(1, 8), 32, 0),
    (Fraction(1, 16), 64, 0),
]


def rest_split(start: Fraction, end: Fraction, bar_start: Fraction, meter: str) -> list[tuple]:
    """Rests that fill ``start..end``: the longest value that fits and starts on a multiple of itself
    (dotted values only in compound meters); a gap that no value fits is filled with triplet rests.
    """
    out = []
    t = start
    comp = _compound(meter)
    unit = beat_unit(meter)
    triplet = any((x - bar_start).denominator % 3 == 0 for x in (start, end))
    while end - t >= Fraction(1, 32):
        rem, off = end - t, t - bar_start
        choice = None
        if (
            triplet
        ):  # a gap on the triplet grid: triplet rests (inside the tuplet bracket of their notes)
            for v, fig, dots in REST_VALUES:
                tv = v * Fraction(2, 3)
                if not dots and tv <= rem and (off % unit) % tv == 0 and (off % unit) + tv <= unit:
                    choice = (tv, fig, 0, "3/2")
                    break
            if choice is not None:
                out.append((t, *choice))
                t += choice[0]
                continue
        for v, fig, dots in REST_VALUES:
            if dots and not comp:
                continue
            if v > rem:
                continue
            whole_beats = v % unit == 0 and off % unit == 0 and off % v == 0
            in_beat = v <= unit and (off % unit) + v <= unit and (off % unit) % v == 0
            if whole_beats or in_beat:
                choice = (v, fig, dots, None)
                break
        if choice is None:
            for v, fig, dots in REST_VALUES:
                if not dots and v * Fraction(2, 3) <= rem:
                    choice = (v * Fraction(2, 3), fig, 0, "3/2")
                    break
        if choice is None:
            break
        out.append((t, *choice))
        t += choice[0]
    return out


# ------------------------------------------------------------------ building the chords


def _clef_timeline(sheet: Sheet) -> dict[int, list[tuple[Fraction, str]]]:
    tl = {s: [(Fraction(-(10**6)), sheet.clefs.get(s, DEFAULT_CLEF[s]))] for s in (1, 2)}
    for t, s, c in sorted(sheet.clef_changes, key=lambda c: c[0]):
        if s in tl:
            tl[s].append((Fraction(t), c))
    return tl


def _clef_at(tl, staff: int, t: Fraction) -> str:
    c = tl[staff][0][1]
    for when, clef in tl[staff]:
        if when <= t:
            c = clef
        else:
            break
    return c


def build_chords(
    sheet: Sheet, voice_rests: bool = False
) -> tuple[dict[tuple[int, int], list[Chord]], list[Chord]]:
    """Chords and rests per (bar, staff), and the whole-bar rests. Rests fill the gaps of the first voice
    (``voice_rests``) or only the times when no voice of the staff sounds."""
    bars = sheet.bars
    tl = _clef_timeline(sheet)
    by_bar: dict[tuple[int, int], list[Note]] = defaultdict(list)
    starts = [b.start for b in bars]
    for n in sheet.notes:
        if n.time is None or n.staff not in (1, 2):
            continue
        bi = max(0, sum(1 for s in starts if s <= n.time) - 1)
        by_bar[(bi, n.staff)].append(n)
    # a beam group with notes on both staves fills its time span in both staves
    spans: dict[int, list[Note]] = defaultdict(list)
    for n in sheet.notes:
        if n.beam is not None and n.time is not None and not n.grace and (n.figure or 0) >= 8:
            spans[n.beam].append(n)
    occupied: dict[int, list[tuple[Fraction, Fraction]]] = {1: [], 2: []}
    for ns in spans.values():
        if len({n.time for n in ns}) < 2:
            continue
        span = (min(n.time for n in ns), max(n.time + _dur(n) for n in ns))
        for st in {n.staff for n in ns} if len({n.staff for n in ns}) == 1 else (1, 2):
            occupied[st].append(span)
    out: dict[tuple[int, int], list[Chord]] = {}
    for bi, bar in enumerate(bars):
        end = bar.start + bar.dur
        for staff in (1, 2):
            ns = by_bar.get((bi, staff), [])
            mains = [n for n in ns if not n.grace and n.figure is not None]
            graces = [n for n in ns if n.grace]
            groups: dict[tuple, list[Note]] = defaultdict(list)
            for n in mains:
                groups[
                    (n.time, n.figure, n.dots, n.tuplet, n.beam if (n.figure or 0) >= 8 else None)
                ].append(n)
            chords = []
            for (t, fig, dots, tup, beam), notes in groups.items():
                notes.sort(key=lambda n: n.midi)
                orn = set()
                for n in notes:
                    orn.update(n.ornaments)
                chords.append(
                    Chord(
                        staff,
                        0,
                        bi,
                        t,
                        _dur(notes[0]),
                        fig,
                        dots,
                        tup,
                        beam,
                        notes[0].tgroup,
                        notes,
                        clef=_clef_at(tl, staff, t),
                        ornaments=orn,
                        ottava=notes[0].ottava or 0,
                    )
                )
            # grace notes: attached to the earliest chord at their time (slots in order)
            for t in sorted({g.time for g in graces}):
                gs = [g for g in graces if g.time == t]
                slots = defaultdict(list)
                for g in gs:
                    slots[g.gslot].append(g)
                target = [c for c in chords if c.time == t]
                if target:
                    target.sort(key=lambda c: -c.notes[-1].midi)
                    target[0].graces = [
                        sorted(slots[k], key=lambda n: n.midi) for k in sorted(slots)
                    ]
            _assign_voices(chords)
            nv = 1 + max((c.voice for c in chords), default=0)
            for c in chords:
                c.nvoices = nv
            # rests of the first voice, or of the whole staff
            v0 = sorted(
                (c for c in chords if c.voice == 0 or not voice_rests), key=lambda c: c.time
            )
            rests = []
            if not chords:
                rests.append(
                    Chord(
                        staff,
                        0,
                        bi,
                        bar.start,
                        bar.dur,
                        1,
                        0,
                        None,
                        None,
                        None,
                        [],
                        clef=_clef_at(tl, staff, bar.start),
                        measure_rest=True,
                    )
                )
            else:
                cursor = bar.start
                v0 = sorted(
                    v0
                    + [
                        Chord(
                            staff,
                            0,
                            bi,
                            max(a, bar.start),
                            min(b, end) - max(a, bar.start),
                            4,
                            0,
                            None,
                            None,
                            None,
                            [],
                            measure_rest=True,
                        )
                        for a, b in occupied[staff]
                        if a < end and b > bar.start
                    ],
                    key=lambda c: c.time,
                )
                for c in v0 + [None]:
                    t = c.time if c else end
                    if t > cursor:
                        for rt, length, fig, dots, tup in rest_split(
                            cursor, t, bar.start, bar.meter
                        ):
                            rests.append(
                                Chord(
                                    staff,
                                    0,
                                    bi,
                                    rt,
                                    length,
                                    fig,
                                    dots,
                                    tup,
                                    None,
                                    None,
                                    [],
                                    clef=_clef_at(tl, staff, rt),
                                    nvoices=nv,
                                )
                            )
                    if c:
                        cursor = max(cursor, c.time + c.dur)
            unit = beat_unit(bar.meter)
            for r in rests:
                if not r.tuplet:
                    continue
                beat = (r.time - bar.start) // unit
                same = [
                    c
                    for c in v0
                    if c.tuplet and c.tgroup is not None and (c.time - bar.start) // unit == beat
                ]
                if same:
                    r.tgroup = min(same, key=lambda c: abs(c.time - r.time)).tgroup
            out[(bi, staff)] = sorted(chords + rests, key=lambda c: (c.time, c.voice))
    return out, []


def _assign_voices(chords: list[Chord]) -> None:
    """Units (a whole beam group, or one chord) go into the first voice that is free at their start;
    with several voices the highest one (mean pitch) becomes voice 0."""
    units: dict[object, list[Chord]] = defaultdict(list)
    for c in chords:
        units[("b", c.beam) if c.beam is not None else ("c", id(c))].append(c)
    ordered = sorted(units.values(), key=lambda u: (min(c.time for c in u), -max(c.dur for c in u)))
    ends: list[Fraction] = []
    members: list[list[Chord]] = []
    for u in ordered:
        u.sort(key=lambda c: c.time)
        # a beam unit whose chords overlap each other is split into chords
        ok = all(a.time + a.dur <= b.time for a, b in zip(u, u[1:]))
        parts = [u] if ok else [[c] for c in u]
        for part in parts:
            start = part[0].time
            stop = max(c.time + c.dur for c in part)
            for i, e in enumerate(ends):
                if e <= start:
                    members[i].extend(part)
                    ends[i] = stop
                    break
            else:
                members.append(list(part))
                ends.append(stop)
    order = sorted(
        range(len(members)),
        key=lambda i: -sum(n.midi for c in members[i] for n in c.notes)
        / max(1, sum(len(c.notes) for c in members[i])),
    )
    for v, i in enumerate(order):
        for c in members[i]:
            c.voice = v


# ------------------------------------------------------------------ accidentals, heads, stems


def _accidentals(sheet: Sheet, chords: dict[tuple[int, int], list[Chord]]) -> None:
    for (bi, staff), cs in chords.items():
        key = key_alters(sheet.bars[bi].key)
        state: dict[tuple[str, int], int] = {}
        events = []
        for c in cs:
            for k, slot in enumerate(c.graces):
                events.append((c.time, 0, k, slot, c, True, k))
            if c.notes:
                events.append((c.time, 1, 0, c.notes, c, False, 0))
        events.sort(key=lambda e: (e[0], e[1], e[2]))
        for _, _, _, notes, c, is_grace, k in events:
            heads = []
            for n in notes:
                h = Head(n, pos_of(n, c.clef))
                wk = (n.step, _written_octave(n))
                cur = state.get(wk, key[n.step])
                if n.alter != cur:
                    h.acc = n.alter
                state[wk] = n.alter
                heads.append(h)
            if is_grace:
                while len(c.grace_heads) <= k:
                    c.grace_heads.append([])
                c.grace_heads[k] = heads
            else:
                c.heads = heads


def _sides(heads: list[Head], stem: int) -> None:
    order = sorted(heads, key=lambda h: h.pos, reverse=(stem < 0))
    prev = None
    for h in order:
        h.side = 0
        # a second; Verovio also moves a unison of two spellings (e.g. B and Bb) to the other side
        if (
            prev is not None
            and prev.side == 0
            and (abs(h.pos - prev.pos) == 1 or (_vrv() and h.pos == prev.pos))
        ):
            h.side = 1
        prev = h


# Left-hand beam groups (lower staff): the beam goes below the notes unless the group sits high above the staff
# (Chopin first editions: beam below in 82.5 % of 378 lower-staff groups, 92 % of wide arpeggios; above only when the
# mean is > 6 steps above the middle line). The farthest-note rule predicts these prints in 61 %; this rule in 83 %.
# User choice 2026-10-20 (E09 README §9). The upper staff keeps the farthest-note rule.
LH_BEAM_ABOVE_FROM = 6  # staff steps of the group's mean above the middle line


def _stem_by_position(positions: list[int]) -> int:
    hi, lo = max(positions) - 4, 4 - min(positions)
    return -1 if hi > lo else 1 if lo > hi else -1


def _stems(chords: dict[tuple[int, int], list[Chord]]) -> dict[int, list[Chord]]:
    groups: dict[int, list[Chord]] = defaultdict(list)
    for cs in chords.values():
        for c in cs:
            if c.notes and c.beam is not None and c.figure >= 8:
                groups[c.beam].append(c)
    beams = {}
    for bid, members in groups.items():
        if len({c.time for c in members}) < 2:
            continue
        members.sort(key=lambda c: (c.time, c.staff))
        beams[bid] = members
        staves = {c.staff for c in members}
        for c in members:
            c.beamed = True
        if len(staves) >= 2:  # across the staves (three: a third pentagrama of the piano, implementation 08)
            top = min(staves)
            for c in members:
                c.cross = True
                c.stem = -1 if c.staff == top else 1
            continue
        multi = [c for c in members if c.nvoices > 1]
        if multi and _vrv():
            cs = chords[(members[0].bar, members[0].staff)]
            if (
                _sounding_voices(
                    members[0], cs, members[0].time, max(c.time + c.dur for c in members)
                )
                < 2
            ):
                multi = []
        if multi:
            d = 1 if multi[0].voice == 0 else -1
        elif _vrv():
            d = (
                1
                if vrv._place([vrv.Coord(0, [h.pos for h in c.heads], 3) for c in members], None)
                else -1
            )
        elif members[0].staff == 2:
            ps = [h.pos for c in members for h in c.heads]
            d = 1 if sum(ps) / len(ps) - 4 > LH_BEAM_ABOVE_FROM else -1
        else:
            d = _stem_by_position([h.pos for c in members for h in c.heads])
        for c in members:
            c.stem = d
    for cs in chords.values():
        for c in cs:
            if not c.notes:
                continue
            if not c.beamed:
                if c.figure in (0, 1):
                    c.stem = 0
                elif c.nvoices > 1 and (
                    not _vrv() or _sounding_voices(c, chords[(c.bar, c.staff)]) > 1
                ):
                    c.stem = 1 if c.voice == 0 else -1
                elif _vrv():
                    c.stem = 1 if vrv.chord_stem_up([h.pos for h in c.heads]) else -1
                else:
                    c.stem = _stem_by_position([h.pos for h in c.heads])
            _sides(c.heads, c.stem if c.stem else 1)
    return beams


def _plan_accidentals(heads: list[Head], scale: float = 1.0) -> float:
    """vexflow-v2's rule: top-down, each accidental in the innermost column where its box does not
    overlap another (Bravura boxes + 0.16 clearance). Returns the total width; sets ``acc_off``."""
    written = sorted((h for h in heads if h.acc is not None), key=lambda h: -h.pos)
    if not written:
        return 0.0
    cols: list[list[tuple[float, float]]] = []
    widths: list[float] = []
    which: dict[int, int] = {}
    for h in written:
        b = box(ACC_GLYPH[h.acc])
        base = -h.pos * 0.5
        ext = (base - b.top * scale, base - b.bottom * scale)
        k = 0
        while k < len(cols) and any(
            ext[0] < e[1] + ACC_GAP and e[0] < ext[1] + ACC_GAP for e in cols[k]
        ):
            k += 1
        if k == len(cols):
            cols.append([])
            widths.append(0.0)
        cols[k].append(ext)
        widths[k] = max(widths[k], b.width * scale)
        which[id(h)] = k
    for h in written:
        k = which[id(h)]
        h.acc_off = ACC_GAP * scale * (k + 1) + sum(widths[: k + 1])
    return sum(widths) + ACC_GAP * scale * len(widths)


def _right_side(c: Chord) -> bool:
    """The head on the other side of the stem (a second) stands right of the others: a stem up, or no stem (a
    redonda: :func:`_sides` orders it as a stem up). Review 2 of 08: the upper head of a segunda is always the right
    one, on the diagonal up-right of the print; a redonda's went left."""
    return c.stem > 0 or c.stem == 0


def _head_dx(c: Chord, h: Head) -> float:
    """x of a head relative to the chord x (a head on the other side of the stem: a second in a chord)."""
    return (c.head_w - STEM_W if _right_side(c) else -(c.head_w - STEM_W)) * h.side


def _small_dx(c: Chord, h: Head) -> float:
    """A printed sheet (``Chord.grace_figures``): how far right of its place a small head (``Note.print_small``) is
    drawn, against a stem on its right (:func:`_draw_chord`); 0 for every other head."""
    if not (c.grace_figures and h.note.print_small) or (c.stem > 0) == bool(h.side):
        return 0.0
    return (1 - GRACE_SCALE) * box("noteheadBlack").width


def _small_w(c: Chord, h: Head) -> float | None:
    """A printed sheet: the width of a small black head (its signs and ledger lines fit it); None for other heads."""
    if c.grace_figures and h.note.print_small and c.figure > HOLLOW:
        return box("noteheadBlack").width * GRACE_SCALE
    return None


def _column_accidentals_vrv(cs: list[Chord], aligned: bool = False) -> None:
    """Verovio places the accidentals of every voice at one time of a staff together (``AdjustAccidXFunctor`` runs
    per alignment): redo the chords of a column that has two or more voices."""
    k = vrv.VU
    by_time: dict[tuple[int, Fraction], list[Chord]] = defaultdict(list)
    for c in cs:
        if c.notes:
            by_time[(c.staff, c.time)].append(c)
    for group in by_time.values():
        if len(group) < 2 or not any(h.acc is not None for c in group for h in c.heads):
            continue
        heads, owner, stems = [], [], []
        base = min(c.x for c in group)
        for c in group:
            if aligned:  # comparisons: voices at Verovio's x (Options.align), no engine voice shift
                c.shift = c.x - base
            glyph = (
                "noteheadWhole"
                if c.figure in (0, 1)
                else "noteheadHalf" if c.figure == 2 else "noteheadBlack"
            )
            for h in c.heads:
                heads.append(
                    (
                        round((c.shift + _head_dx(c, h) + _small_dx(c, h)) * k),
                        h.pos,
                        ACC_GLYPH[h.acc] if h.acc is not None else None,
                        glyph,
                    )
                )
                owner.append((c, h))
            if c.figure >= 2 and c.stem:
                locs = [h.pos for h in c.heads]
                if c.stem < 0:
                    stems.append(
                        (
                            round(c.shift * k) + vrv.STEM_W // 2,
                            vrv.note_y(max(locs)) - 28,
                            vrv.note_y(min(locs)) - 630,
                        )
                    )
                else:
                    sx = round((c.shift + c.head_w) * k) - vrv.STEM_W // 2
                    stems.append((sx, vrv.note_y(min(locs)) + 28, vrv.note_y(max(locs)) + 630))
        scale = min(c.sign_scale for c in group)
        for c in group:  # the signs of one column, one size
            c.sign_scale = scale
        for (c, h), lx in zip(owner, vrv.place_accidentals(heads, stems, scale=scale, ledgers=any(c.grace_figures for c in group))):
            if lx is not None:
                h.acc_off = (c.shift * k - lx) / k
                c.left = max(c.left, h.acc_off)
        if aligned:
            for c in group:
                c.shift = 0.0
    # The grace notes of a voice stand left of the signs of every voice of its column (:func:`_room_of_note`).
    for voices in by_time.values():
        edge = max(_sign_room(c) - c.shift for c in voices)
        for c in voices:
            extra = edge + c.shift - _sign_room(c)
            if c.grace_heads and extra > 0:
                c.column_room = edge + c.shift
                c.left += extra


def _plan_accidentals_vrv(c: Chord) -> float:
    """Verovio's accidental placement (``vrv.place_accidentals``); ``acc_off`` = distance from the chord x to the
    accidental's left edge. Returns the room needed on the left."""
    if not any(h.acc is not None for h in c.heads):
        return 0.0
    k = vrv.VU
    glyph = (
        "noteheadWhole"
        if c.figure in (0, 1)
        else "noteheadHalf" if c.figure == 2 else "noteheadBlack"
    )
    heads = [
        (round((_head_dx(c, h) + _small_dx(c, h)) * k), h.pos, ACC_GLYPH[h.acc] if h.acc is not None else None)
        for h in c.heads
    ]
    stem = None
    if c.stem < 0 and c.figure >= 2:
        locs = [h.pos for h in c.heads]
        stem = (vrv.STEM_W // 2, vrv.note_y(max(locs)) - 28, vrv.note_y(min(locs)) - 630)
    lefts = vrv.place_accidentals(heads, stem, glyph, c.sign_scale, ledgers=c.grace_figures)
    out = 0.0
    for h, lx in zip(c.heads, lefts):
        if lx is not None:
            h.acc_off = -lx / k
            out = max(out, h.acc_off)
    return out


ARPEGGIO_ROOM = 1.2  # the room for an arpeggio, in staff spaces
GRACE_GAP = 0.4  # between a grace note and what stands on its right
GRACE_SIGN_GAP = 0.5  # between a grace note and the signs of the one after it
# a printed sheet (``Chord.grace_figures``; review 2 of 08): the grace notes almost touch their note, as printed
PRINT_GRACE_GAP = 0.15  # between the ink of the last grace note and the signs or head of its note


def _grace_gap(c: Chord) -> float:
    return PRINT_GRACE_GAP if c.grace_figures else GRACE_GAP


def _sign_room(c: Chord) -> float:
    return max((h.acc_off for h in c.heads if h.acc is not None), default=0.0)


def _room_of_note(c: Chord) -> float:
    """Distance from the chord x to the left edge of what stands beside the note itself, in the order of the user's
    rule (2026-11-04, from two printed Chopin passages; implementation 07, Phase 5). Left of a note, from the note
    outwards, each one starting where the one before ends: the head on the other side of the stem (a second in a
    chord); the signs of the chord, and of the other voices of its column; the column of chord fingers; the arpeggio.
    Then come the grace notes (:func:`_grace_positions`), then a clef or armadura change."""
    room = max(_sign_room(c), c.column_room)
    if c.stem < 0 and any(h.side for h in c.heads):
        room = max(room, c.head_w)
    if c.finger_off is not None:
        room = max(room, c.finger_off + _finger_w())
    return room + (ARPEGGIO_ROOM if "arpeggio" in c.ornaments else 0.0)


def _grace_fig(slot: list[Note]) -> int:
    """The figure of a grace note (a slot of one column): its own, 8 when it has none."""
    return (slot[0].figure or 8) if slot else 8


def _grace_alone(c: Chord, slots: list[list[Note]]) -> bool:
    """The grace notes ``slots`` of a chord are drawn one by one, each with its own stem (no beam): one grace note, or
    on a printed sheet (``Chord.grace_figures``) a group that holds a negra or a longer figure."""
    return len(slots) == 1 or (c.grace_figures and any(_grace_fig(s) < 8 for s in slots))


def _grace_flag(c: Chord, slot: list[Note]) -> str | None:
    """The flag of a grace note drawn alone: a corchea's, or on a printed sheet that of its own figure (8 one, 16 two,
    32 three; none for a negra or a longer figure)."""
    if not c.grace_figures:
        return "flag8thUp"
    f = _grace_fig(slot)
    return f"flag{FLAGS.get(f, '64th')}Up" if f >= 8 else None


def _grace_head(c: Chord, n: Note) -> str:
    """The head of a grace note: black, or on a printed sheet that of its figure (a blanca hollow, a redonda whole)."""
    f = (n.figure or 8) if c.grace_figures else 8
    return "noteheadWhole" if f <= 1 else "noteheadHalf" if f == HOLLOW else "noteheadBlack"


def _slot_beam(slot: list[Note]) -> int | None | bool:
    """The grupo (beam) of a grace slot: its notes' one beam, None when it has none, False when its notes are in two
    grupos (two voices of grace notes)."""
    beams = {n.beam for n in slot}
    return beams.pop() if len(beams) == 1 else False


def _grace_runs(c: Chord, slots: list[list[Note]]) -> list[tuple[int, int]]:
    """The grace notes ``slots`` of a chord in grupos, as ranges [a, b) of slots. A printed sheet (review 3): the
    grupos of the annotation (``Note.beam`` of a grace note), each with its own beam, and a grace note of no grupo
    alone with its flag (Liszt: three grupos of notas de adorno after a trino were drawn as one). Else, or when no
    grace note has a grupo (or two voices of grace notes share a slot): one run, as before."""
    n = len(slots)
    if not c.grace_figures or n < 2:
        return [(0, n)]
    beams = [_slot_beam(s) for s in slots]
    if any(b is False for b in beams) or all(b is None for b in beams):
        return [(0, n)]
    runs, a = [], 0
    for i in range(1, n + 1):
        if i == n or beams[i] is None or beams[i] != beams[a]:
            runs.append((a, i))
            a = i
    return runs


def _grace_voices(c: Chord, slots: list[list[Note]]) -> list[int]:
    """A printed sheet: the grupos of two or more voices of grace notes that share every slot (each slot holds notes
    of each of them, as Liszt's grace notes in octaves with stems up and down); [] otherwise."""
    if not c.grace_figures or len(slots) < 2:
        return []
    sets = [frozenset(n.beam for n in slot) for slot in slots]
    first = sets[0]
    if len(first) < 2 or None in first or any(s != first for s in sets):
        return []
    return sorted(first)


def _run_gaps(c: Chord, slots: list[list[Note]]) -> list[float]:
    """The room after each grace slot for the flag of a grace note drawn alone that ends a grupo and stands before
    another grace note (:func:`_grace_runs`); 0 elsewhere."""
    gaps = [0.0] * len(slots)
    runs = _grace_runs(c, slots)
    if len(runs) < 2:
        return gaps
    for a, b in runs[:-1]:
        if _grace_alone(c, slots[a:b]):
            name = _grace_flag(c, slots[b - 1])
            gaps[b - 1] = box(name).width * GRACE_SCALE if name else 0.0
    return gaps


def _lone_tail(c: Chord, slots: list[list[Note]]) -> float:
    """What the last of the grace notes ``slots`` has right of its head when they are drawn alone: its flag."""
    if not slots:
        return 0.0
    a, _ = _grace_runs(c, slots)[-1]
    if not _grace_alone(c, slots[a:]):
        return 0.0
    name = _grace_flag(c, slots[-1])
    return box(name).width * GRACE_SCALE if name else 0.0


def _grace_tail(c: Chord) -> float:
    """What a grace note has right of its head: a flag and a slash when it is alone; a beamed one has only its stem."""
    if c.grace_figures:
        return _lone_tail(c, c.graces)
    return box("flag8thUp").width * GRACE_SCALE if len(c.grace_heads) == 1 else 0.0


def _grace_positions(c: Chord) -> list[float]:
    """x of the head of each grace note of a chord, in time order. Each grace note takes all its ink: on its right
    the stem, the flag and the slash; then the head; on its left its own signs (the engines placed a grace note by
    its head only, and its flag ran into the sign or the head of its note)."""
    right = c.x + c.shift - _room_of_note(c) - _grace_gap(c) - _grace_tail(c)
    gaps = _run_gaps(c, c.graces) if len(c.graces) == len(c.grace_heads) else [0.0] * len(c.grace_heads)
    xs = []
    n = len(c.grace_heads)
    clefs = []
    for i, heads, gap in zip(reversed(range(n)), reversed(c.grace_heads), reversed(gaps)):
        x = right - gap - HEAD_W * GRACE_SCALE
        xs.append(x)
        right = x - _plan_accidentals(heads, GRACE_SCALE) - GRACE_SIGN_GAP
        room = _grace_clef_room(c, i)
        if room:  # a clef change inside grace notes across the hands: in the middle of a wider step
            ink = right + GRACE_SIGN_GAP
            for g in c.grace_clefs:
                if g[0] == i:
                    clefs.append((g[1], g[2], ink - (GRACE_SIGN_GAP + room + box(g[2]).width) / 2))
            right -= room
    if c.grace_clefs:
        c.grace_clef_x = clefs
    xs = xs[::-1]
    if c.grace_target and not c.grace_clefs and len(c.grace_target) == len(xs):
        xs = _placed_graces(c, xs)
    return xs


def fit_places(targets: list[float], weights: list[float], mins: list[float]) -> list[float]:
    """The x of each item, in order, as near to its target as it can be (least squares, ``weights`` > 0) with
    ``x[i + 1] - x[i] >= mins[i]``: an isotonic regression (pool adjacent violators) of the targets less the running
    sum of the least gaps. A run of items printed closer than they can be drawn is drawn around its own middle."""
    run = [0.0]
    for g in mins:
        run.append(run[-1] + g)
    blocks: list[list[float]] = []  # [mean, weight, count]
    for y, w in zip((t - r for t, r in zip(targets, run)), weights):
        blocks.append([y, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            m2, w2, c2 = blocks.pop()
            m1, w1, c1 = blocks.pop()
            blocks.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, c1 + c2])
    z = [m for m, _, c in blocks for _ in range(int(c))]
    return [a + b for a, b in zip(z, run)]


def _placed_graces(c: Chord, xs: list[float]) -> list[float]:
    """The grace notes at their printed x (``Chord.grace_target``): each step between two of them at least the one
    drawn without targets, the last one never nearer its note than without targets."""
    t = [c.x + v if v is not None else x for v, x in zip(c.grace_target, xs)] + [xs[-1]]
    w = [1.0 if v is not None else 1e-3 for v in c.grace_target] + [1e6]
    steps = [b - a for a, b in zip(xs, xs[1:])] + [0.0]
    return fit_places(t, w, steps)[:-1]


def grace_extra(c: Chord) -> float:
    """The room the printed x of a chord's grace notes (``Chord.grace_target``) adds left of it."""
    if not c.grace_target or not c.grace_heads:
        return 0.0
    keep = c.grace_target
    c.grace_target = ()
    try:
        plain = _grace_positions(c)
    finally:
        c.grace_target = keep
    placed = _grace_positions(c)
    return max(0.0, plain[0] - placed[0]) if plain and placed else 0.0


#: A printed sheet (review 3): the white on each side of a clef change inside grace notes across the hands.
GRACE_CLEF_PAD = 0.25


def _grace_clef_room(c: Chord, i: int) -> float:
    """The room of the clef changes that stand before grace slot ``i`` (``Chord.grace_clefs``; one room for two
    staves), added to the step before that slot; 0 for none, for the first slot (its clef stands before the grace
    notes, as a clef change of the column) and for slots the chord does not draw (another voice)."""
    if not c.grace_clefs or i <= 0 or i >= len(c.grace_heads):
        return 0.0
    return max((g[3] for g in c.grace_clefs if g[0] == i), default=0.0)


def _after_tail(c: Chord) -> float:
    """What a grace note after the chord has right of its head: a flag when it is alone."""
    if c.grace_figures:
        return _lone_tail(c, c.graces_after)
    return box("flag8thUp").width * GRACE_SCALE if len(c.after_heads) == 1 else 0.0


def _after_left(c: Chord) -> float:
    """Where the grace notes after a chord start (their first sign): ``Chord.after_left``, else right after the
    chord's own ink."""
    if c.after_left is not None:
        return c.after_left
    return c.x + c.shift + c.after_x + GRACE_GAP


def _after_positions(c: Chord, left: float) -> list[float]:
    """x of the head of each grace note drawn after the chord (``Note.grace_after``; implementation 08, Phase 2, spec
    5.9), in time order, for grace notes that start at ``left``: each one after its own signs."""
    right = left
    gaps = _run_gaps(c, c.graces_after) if len(c.graces_after) == len(c.after_heads) else [0.0] * len(c.after_heads)
    xs = []
    for heads, gap in zip(c.after_heads, gaps):
        x = right + _plan_accidentals(heads, GRACE_SCALE)
        xs.append(x)
        right = x + HEAD_W * GRACE_SCALE + GRACE_GAP + gap
    return xs


def _draw_graces_after(pen: Pen, c: Chord) -> None:
    """The grace notes after a chord (the end of a trill), drawn as grace notes are: stems up, a flag on a lone one,
    a beam on two or more."""
    xs = list(zip(_after_positions(c, _after_left(c)), c.after_heads))
    _draw_graces_vrv(pen, replace(c, graces=c.graces_after, grace_heads=c.after_heads, grace_slash=False), xs)


def _extents(c: Chord) -> None:
    """Room the chord needs left and right of its x (the left edge of a normal notehead)."""
    if c.rest:
        g = box(REST_GLYPH.get(c.figure, "restQuarter"))
        c.left, c.right = 0.0, max(g.width, 1.0) + (DOT_GAP + 0.45 * c.dots if c.dots else 0)
        return
    hw = c.head_w
    left = 0.0
    if c.stem < 0 and any(h.side for h in c.heads):
        left += hw
    if _vrv():
        left = max(left, _plan_accidentals_vrv(c))
    else:
        left += _plan_accidentals(c.heads)
    c.finger_off = None
    if (
        sum(1 for n in c.notes if n.finger) >= 2
    ):  # chord fingers: one column left of the accidentals (as printed)
        c.finger_off = left + FINGER_GAP
        left += FINGER_GAP + _finger_w()
    if "arpeggio" in c.ornaments:
        left += 1.2
    for slot in c.grace_heads:
        acc = _plan_accidentals(slot, GRACE_SCALE)
        left += HEAD_W * GRACE_SCALE + 0.5 + acc
    if len(c.graces) == len(c.grace_heads):
        left += sum(_run_gaps(c, c.graces))
    if c.grace_clefs:  # clef changes inside grace notes across the hands (review 3)
        left += sum(_grace_clef_room(c, i) for i in range(len(c.grace_heads)))
    if c.grace_heads and c.grace_figures:  # a printed sheet: the last grace note close to its note
        left -= GRACE_GAP - PRINT_GRACE_GAP
    c.left = left + _grace_tail(c)
    right = hw + (hw if _right_side(c) and any(h.side for h in c.heads) else 0)
    if c.dots:
        right += DOT_GAP + 0.4 + 0.5 * (c.dots - 1)
    if c.stem > 0 and not c.beamed and c.figure >= 8:
        right = max(right, hw + box(f"flag{FLAGS[c.figure]}Up").width - 0.1)
    c.after_x = right
    if c.after_heads:  # grace notes after the chord: their signs and heads, then the flag of a lone one
        c.after_w = _after_positions(c, 0.0)[-1] + HEAD_W * GRACE_SCALE + _after_tail(c)
    c.right = right


def _finger_w() -> float:
    return max(box(f"tuplet{d}").width for d in range(1, 6)) * FINGER_SCALE


def _voice_shifts(cs: list[Chord]) -> None:
    by_time: dict[Fraction, list[Chord]] = defaultdict(list)
    for c in cs:
        if c.notes:
            by_time[c.time].append(c)
    for group in by_time.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda c: c.voice)
        up = group[0]
        for other in group[1:]:
            if any(  # a printed sheet: the upper voice's stem starts on the other voice's head (a second stem)
                h.note.stem2 and any(g.note.midi == h.note.midi for g in other.heads) for h in up.heads
            ):
                continue
            lo = min(h.pos for h in up.heads)
            hi = max(h.pos for h in other.heads)
            if lo - hi <= 1:
                other.shift = up.head_w + (up.head_w if any(h.side for h in up.heads) else 0)


# ------------------------------------------------------------------ columns and widths


def _key_sig_width(fifths: int) -> float:
    fifths = max(-7, min(7, fifths))
    if not fifths:
        return 0.0
    g = box("accidentalSharp" if fifths > 0 else "accidentalFlat")
    return abs(fifths) * (g.width + 0.2)


def _meter_width(meter: str) -> float:
    num, den = meter.split("/")
    return max(len(num), len(den)) * box("timeSig0").width + 0.2


def header_width(clefs: dict[int, str], fifths: int, meter: str | None) -> float:
    w = 0.8 + box("gClef").width + 0.8 + _key_sig_width(fifths)
    if meter:
        w += 0.6 + _meter_width(meter)
    return w + 0.6


def build_bars(
    sheet: Sheet, chords: dict[tuple[int, int], list[Chord]], model: SpacingModel, clearance: float
) -> list[BarLayout]:
    tl_changes = defaultdict(list)  # bar -> [(time, staff, clef)]
    starts = [b.start for b in sheet.bars]
    for t, s, c in sheet.clef_changes:
        t = Fraction(t)
        bi = max(0, sum(1 for x in starts if x <= t) - 1)
        tl_changes[bi].append((t, s, c))
    out = []
    for bi, bar in enumerate(sheet.bars):
        end = bar.start + bar.dur
        cs = chords[(bi, 1)] + chords[(bi, 2)]
        for staff in (1, 2):
            _voice_shifts(chords[(bi, staff)])
        for c in cs:
            _extents(c)
        if _vrv():
            _column_accidentals_vrv(cs)
        times = sorted({c.time for c in cs if not c.measure_rest})
        cols = []
        for t in times:
            members = [c for c in cs if c.time == t and not c.measure_rest]
            col = Column(bi, t, members)
            for c in members:
                col.lefts[c.staff] = max(col.lefts.get(c.staff, 0.0), c.left - c.shift)
                col.rights[c.staff] = max(col.rights.get(c.staff, 0.0), c.right + c.shift)
            col.left = max(col.lefts.values())
            col.right = max(col.rights.values())
            col.accidental = any(h.acc is not None for c in members for h in c.heads)
            col.rest_only = all(c.rest for c in members)
            cols.append(col)
        bl = BarLayout(bi, bar.start, end, cols, measure_rests=[c for c in cs if c.measure_rest])
        # clef changes: at the bar start -> before the previous barline; else before their column
        for t, s, c in tl_changes.get(bi, []):
            if t == bar.start and bi > 0:
                out[-1].trail_clefs.append((s, c))
                continue
            target = next((col for col in cols if col.time >= t), cols[-1] if cols else None)
            if target is not None:
                target.clef_changes.append((s, c))
                w = box("gClefChange" if c != "F4" else "fClefChange").width + 0.2
                target.lefts[s] = target.lefts.get(s, 0.0) + w
                target.left = max(target.lefts.values())
        if bi > 0:
            prev = sheet.bars[bi - 1]
            bl.key_change = bar.key != prev.key
            bl.meter_change = bar.meter != prev.meter
            if bl.key_change:
                bl.start_items += max(_key_sig_width(bar.key), _key_sig_width(prev.key) * 0.5) + 1.0
            if bl.meter_change:
                bl.start_items += _meter_width(bar.meter) + 1.0
        out.append(bl)
    for bl in out:
        cols = bl.columns
        bl.nat, bl.mins = [], []
        for i, col in enumerate(cols):
            nxt = cols[i + 1] if i + 1 < len(cols) else None
            t_next = nxt.time if nxt else bl.end
            ioi = float(t_next - col.time)
            g = model.gap(ioi) * (model.rest if col.rest_only else 1.0)
            if nxt:
                g += model.accidental if nxt.accidental else 0.0
                bl.nat.append(g)
                need = max(col.rights.get(st, 0.0) + nxt.lefts.get(st, 0.0) for st in (1, 2))
                need = max(need, HEAD_W)  # two columns never share x
                bl.mins.append(need + clearance)
            else:
                bl.nat.append(model.to_barline * g + HEAD_W / 2)
                bl.mins.append(col.right + 0.6)
        if bl.trail_clefs:
            bl.trail = CHANGE_CLEF_W + 0.4
        first_left = cols[0].left if cols else 0.0
        bl.lead = (
            max(model.lead - HEAD_W / 2, first_left + (1.0 if first_left > 0.5 else 0.6))
            + bl.start_items
        )
        if not cols:
            bl.nat, bl.mins = [model.gap(float(bl.end - bl.start))], [4.0]
    return out


def _bar_width(bl: BarLayout, e: float) -> float:
    return bl.lead + bl.trail + sum(max(n + e, m) for n, m in zip(bl.nat, bl.mins))


def _first_lead(bl: BarLayout) -> float:
    """At a system start the lead is counted from the end of the header."""
    first_left = bl.columns[0].left if bl.columns else 0.0
    return max(1.2, first_left + 0.8)


def _system_width(bars: list[BarLayout], e: float, header: float) -> float:
    w = header
    for k, bl in enumerate(bars):
        w += _bar_width(bl, e) - (bl.lead - _first_lead(bl) if k == 0 else 0)
    return w


def _solve_e(bars: list[BarLayout], header: float, target: float) -> float:
    lo, hi = -10.0, 60.0
    if _system_width(bars, lo, header) > target:
        return lo
    for _ in range(60):
        mid = (lo + hi) / 2
        if _system_width(bars, mid, header) > target:
            hi = mid
        else:
            lo = mid
    return lo


def break_lines(
    sheet: Sheet, bars: list[BarLayout], opts: Options
) -> list[tuple[list[BarLayout], float, float]]:
    """Systems as (bars, header width, justification e)."""
    systems = []
    i = 0
    breaks = set(opts.breaks or [])
    while i < len(bars):
        b0 = sheet.bars[i]
        show = (i == 0 and opts.first_meter) or (i > 0 and b0.meter != sheet.bars[i - 1].meter)
        header = header_width({}, b0.key, b0.meter if show else None)
        j = i + 1
        if opts.breaks is not None:
            while j < len(bars) and j not in breaks:
                j += 1
        else:
            while j < len(bars):
                b = sheet.bars[j]
                if b.meter != b0.meter and False:
                    break
                if _system_width(bars[i : j + 1], 0.0, header) > opts.width:
                    break
                j += 1
        group = bars[i:j]
        last = j >= len(bars)
        natural = _system_width(group, 0.0, header)
        if last and not opts.justify_last and natural < 0.8 * opts.width and opts.breaks is None:
            e = 0.0
        else:
            e = _solve_e(group, header, opts.width)
        systems.append((group, header, e))
        i = j
    return systems


# ------------------------------------------------------------------ drawing


class Pen:
    def __init__(self):
        self.prims: list[Prim] = []

    def g(self, staff, name, x, y, scale=1.0, rot=0.0, cls="", ref=""):
        self.prims.append(Prim("g", staff, (name, x, y, scale, rot), cls, ref))

    def l(self, staff, x1, y1, x2, y2, w, dash=None, cls=""):
        self.prims.append(Prim("l", staff, (x1, y1, x2, y2, w, dash), cls))

    def p(self, staff, pts, cls=""):
        self.prims.append(Prim("p", staff, tuple(pts), cls))

    def e(self, staff, x, y, r, cls=""):
        """A filled circle (Verovio's augmentation dots)."""
        self.prims.append(Prim("e", staff, (x, y, r), cls))

    def z(self, staff, segs, w, cls=""):
        """A filled and stroked path: ``segs`` = [("M", x, y), ("C", x1, y1, x2, y2, x, y), ...] (Verovio's brace)."""
        self.prims.append(Prim("z", staff, (tuple(segs), w), cls))


def _prim_yrange(p: Prim) -> tuple[float, float]:
    if p.kind == "g":
        name, x, y, s, rot = p.data
        b = box(name)
        if rot:
            return y - b.width * s, y + 0.3
        return y - b.top * s, y - b.bottom * s
    if p.kind == "l":
        return min(p.data[1], p.data[3]) - p.data[4] / 2, max(p.data[1], p.data[3]) + p.data[4] / 2
    if p.kind == "b":
        return p.data[1], p.data[2]
    if p.kind == "e":
        return p.data[1] - p.data[2], p.data[1] + p.data[2]
    if p.kind == "z":
        ys = [v for seg in p.data[0] for v in seg[2::2]]
        return min(ys), max(ys)
    if p.kind == "n":  # a frame number (the frames engine): the digits stand on y
        _, y, text, s = p.data[:4]
        digits = [box(f"tuplet{ch}") for ch in text if ch != ":"]
        return y - max(b.top for b in digits) * s, y - min(b.bottom for b in digits) * s
    if p.kind == "t":  # a lyrics piece (the frames engine): its first line's baseline is y
        _, y, lines, size = p.data[:4]
        return y - 0.75 * size, y + (len(lines) - 1) * 1.2 * size + 0.25 * size
    ys = [pt[1] for pt in p.data]
    return min(ys), max(ys)


def _draw_header(
    pen: Pen,
    sheet: Sheet,
    bi: int,
    clefs: dict[int, str],
    meter: str | None,
    align: dict | None = None,
) -> None:
    fifths = sheet.bars[bi].key
    align = align or {}
    for staff in (1, 2):
        clef = clefs[staff]
        cx = align.get("clef", 0.8)
        if clef == "F4":
            pen.g(staff, "fClef", cx, y_of(6))
        else:
            pen.g(staff, "gClef", cx, y_of(2))
        x = 0.8 + box("gClef").width + 0.8
        x = _draw_key(pen, staff, clef, fifths, x, align.get("key"))
        if meter:
            _draw_meter(pen, staff, meter, align.get("meter", x + 0.6))


def _draw_key(
    pen: Pen, staff: int, clef: str, fifths: int, x: float, xs: list[float] | None = None
) -> float:
    fifths = max(-7, min(7, fifths))
    if not fifths:
        return x
    name = "accidentalSharp" if fifths > 0 else "accidentalFlat"
    positions = SHARP_POS if fifths > 0 else FLAT_POS
    shift = -2 if clef == "F4" else 0
    for k in range(abs(fifths)):
        if xs and k < len(xs):
            x = xs[k]
        pen.g(staff, name, x, y_of(positions[k] + shift))
        x += box(name).width + 0.2
    return x


def _draw_meter(pen: Pen, staff: int, meter: str, x: float) -> None:
    num, den = meter.split("/")
    w = _meter_width(meter) - 0.2
    for text, pos in ((num, 6), (den, 2)):
        tw = len(text) * box("timeSig0").width
        xx = x + (w - tw) / 2
        for ch in text:
            pen.g(staff, f"timeSig{ch}", xx, y_of(pos))
            xx += box("timeSig0").width


COLON_W = 0.5  # the width of a colon between tuplet digits (two dots: the font has no colon), in their scale


def number_width(text: str, scale: float) -> float:
    """The width of a number drawn with the tuplet digits (bar numbers, tuplets, frame numbers; a ``:`` is two
    dots, as in the times of the frame marks)."""
    return sum(COLON_W if ch == ":" else box(f"tuplet{ch}").width for ch in text) * scale


def _draw_number(
    pen: Pen, staff: int, text: str, x: float, y: float, scale: float = 0.75, center=True
) -> None:
    w = number_width(text, scale)
    xx = x - w / 2 if center else x
    for ch in text:
        pen.g(staff, f"tuplet{ch}", xx, y, scale)
        xx += box(f"tuplet{ch}").width * scale


def _rest_pos(c: Chord) -> float:
    if c.rpos is not None:
        return c.rpos
    return {1: 6, 0: 4, 2: 4}.get(c.figure, 4)


def _sounding_voices(c: Chord, cs: list[Chord], start=None, end=None) -> int:
    """Voices with a note or a rest during the chord (or [start, end)): Verovio's ``GetLayerCountForTimeSpanOf``,
    which decides whether voice stems (up / down) are used."""
    a = c.time if start is None else start
    b = c.time + c.dur if end is None else end
    return len({o.voice for o in cs if o.time < b and o.time + o.dur > a})


def _rest_positions(chords: dict[tuple[int, int], list[Chord]]) -> None:
    """A rest of the upper voice sits above the notes of the other voices that sound at its time."""
    if _vrv():
        return _rest_positions_vrv(chords)
    for cs in chords.values():
        for r in cs:
            if not r.rest or r.measure_rest or r.nvoices < 2:
                continue
            base = {1: 6, 0: 4, 2: 4}.get(r.figure, 4)
            end = r.time + r.dur
            hi = max(
                (
                    h.pos
                    for c in cs
                    if c.notes and c.voice > 0 and c.time < end and c.time + c.dur > r.time
                    for h in c.heads
                ),
                default=None,
            )
            if hi is None:
                r.rpos = base
                continue
            b = box(REST_GLYPH.get(r.figure, "restQuarter"))
            r.rpos = max(base, hi + 2 - math.floor(2 * b.bottom))


def _rest_positions_vrv(chords: dict[tuple[int, int], list[Chord]]) -> None:
    """Verovio's rest heights in a staff with two voices (``vrv.rest_loc``); the engine's rests are in voice 0."""
    for cs in chords.values():
        for r in cs:
            if not r.rest or r.measure_rest or r.nvoices < 2:
                continue
            end = r.time + r.dur
            others = [
                c
                for c in cs
                if c.notes and c.voice != r.voice and c.time < end and c.time + c.dur > r.time
            ]
            if not others:
                continue
            top = r.voice < min(c.voice for c in others)
            locs = [
                ((max if top else min)(h.pos for h in c.heads), c.time == r.time) for c in others
            ]
            own = sorted((c for c in cs if c.notes and c.voice == r.voice), key=lambda c: c.time)
            prev = next((c for c in reversed(own) if c.time < r.time), None)
            nxt = next((c for c in own if c.time > r.time), None)
            near = (
                (lambda c: min(h.pos for h in c.heads))
                if top
                else (lambda c: max(h.pos for h in c.heads))
            )
            r.rpos = vrv.rest_loc(
                r.figure,
                top,
                locs,
                near(prev) if prev else None,
                near(nxt) if nxt else None,
                rest_overlap=all(len(c.notes) > 1 for c in others),
            )


def _draw_chord(pen: Pen, c: Chord, cls: str = "") -> None:
    staff = c.staff
    x = c.x + c.shift
    if c.rest:
        name = REST_GLYPH.get(c.figure, "restQuarter")
        pen.g(staff, name, x, y_of(_rest_pos(c)), cls="rest")
        if c.dots:
            for k in range(c.dots):
                if DOT_R:
                    pen.e(staff, x + box(name).width + DOT_GAP + 0.5 * k, y_of(5), DOT_R)
                else:
                    pen.g(
                        staff, "augmentationDot", x + box(name).width + DOT_GAP + 0.5 * k, y_of(5)
                    )
        return
    hw = c.head_w
    head = (
        "noteheadWhole"
        if c.figure in (0, 1)
        else "noteheadHalf" if c.figure == 2 else "noteheadBlack"
    )
    # ledger lines (Verovio style: per measure and staff, ``_vrv_ledgers``)
    for h in ([] if _vrv() else c.heads):
        hx = x + (hw - STEM_W if _right_side(c) else -(hw - STEM_W)) * h.side
        if h.pos <= -2:
            for p in range(-2, h.pos - 1, -2):
                pen.l(staff, hx - LEDGER_EXT, y_of(p), hx + hw + LEDGER_EXT, y_of(p), LEDGER_W)
        if h.pos >= 10:
            for p in range(10, h.pos + 1, 2):
                pen.l(staff, hx - LEDGER_EXT, y_of(p), hx + hw + LEDGER_EXT, y_of(p), LEDGER_W)
    rightmost = x + hw
    for h in c.heads:
        hx = x + (hw - STEM_W if _right_side(c) else -(hw - STEM_W)) * h.side
        rightmost = max(rightmost, hx + hw)
        name, gx, scale = head, hx, 1.0
        figure = h.note.figure
        if figure is not None and figure <= HOLLOW < c.figure:
            # A hollow head on the stem of a chord or a beam group keeps its shape (fix 6 of implementation 07)
            name = "noteheadHalf" if figure == HOLLOW else "noteheadWhole"
            gx += (HEAD_W - box(name).width) / 2
        if h.note.stem2:  # a printed sheet: a second stem's note in a chord of heads; its head is another voice's
            continue
        if h.note.print_small:
            # Small print played in time: the head at the size of a grace note, against its stem (fix 10)
            scale = GRACE_SCALE
            if (c.stem > 0) != bool(h.side):  # its stem stands on its right
                gx += (1 - scale) * box(name).width
        pen.g(
            staff,
            name,
            gx,
            y_of(h.pos),
            scale,
            cls=f"{cls or 'nh'} {h.note.mark}" if h.note.mark else cls or "nh",
            ref=note_ref(h.note),
        )
        if h.acc is not None:
            if _vrv() and h.note.print_small and c.grace_figures:
                # a printed sheet: the sign of a small note is small too (review 2), placed at its size against its
                # small head (``_sign_scales``, ``_small_dx``; review 3)
                k = min(c.sign_scale, GRACE_SCALE)
                ax = x - h.acc_off + (c.sign_scale - k) * box(ACC_GLYPH[h.acc]).width
                pen.g(staff, ACC_GLYPH[h.acc], ax, y_of(h.pos), k)
            elif _vrv():
                pen.g(staff, ACC_GLYPH[h.acc], x - h.acc_off, y_of(h.pos), c.sign_scale)
            else:
                pen.g(
                    staff,
                    ACC_GLYPH[h.acc],
                    x - (hw if c.stem < 0 and any(k.side for k in c.heads) else 0) - h.acc_off,
                    y_of(h.pos),
                )
    if (
        c.dots and c.dot_locs is not None
    ):  # Verovio style (``_vrv_dots``): spaces and x chosen per column
        for p in sorted(c.dot_locs):
            for k in range(c.dots):
                pen.e(staff, c.dot_x + 0.75 * k, y_of(p), DOT_R)
    elif c.dots:
        done = set()
        for h in c.heads:
            p = h.pos + 1 if h.pos % 2 == 0 else h.pos
            if p in done:
                p -= 2
            done.add(p)
            for k in range(c.dots):
                if DOT_R:
                    pen.e(staff, rightmost + DOT_GAP + 0.5 * k, y_of(p), DOT_R)
                else:
                    pen.g(staff, "augmentationDot", rightmost + DOT_GAP + 0.5 * k, y_of(p))
    if "arpeggio" in c.ornaments and _vrv():  # View::DrawArpeg + AdjustArpegFunctor
        lo, hi = min(h.pos for h in c.heads), max(h.pos for h in c.heads)
        left = min(
            [_head_dx(c, h) for h in c.heads] + [-h.acc_off for h in c.heads if h.acc is not None]
        )
        ax = x + left - 0.5
        adv = 142 / vrv.VU
        length = (y_of(lo) - y_of(hi)) + 1.0
        y = y_of(lo) + 0.5
        for _ in range(int((length + adv / 2) / adv)):
            pen.g(staff, "wiggleArpeggiatoUp", ax, y, 1.0, -90.0)
            y -= adv
    elif "arpeggio" in c.ornaments:
        lo, hi = min(h.pos for h in c.heads), max(h.pos for h in c.heads)
        acc_w = max((h.acc_off for h in c.heads if h.acc is not None), default=0.0)
        ax = x - acc_w - 0.9
        y = y_of(lo) + 0.6
        top = y_of(hi) - 0.6
        seg = box("wiggleArpeggiatoUp").width * 0.78
        while y > top:
            pen.g(staff, "wiggleArpeggiatoUp", ax, y, 1.0, -90.0)
            y -= seg
    if c.graces:
        _draw_graces(pen, c)


def chord_id(c: Chord) -> str:
    """Stable name of a chord or rest (staff, voice, bar, time); measure rests: ``mr<staff>b<bar>``."""
    if c.measure_rest:
        return f"mr{c.staff}b{c.bar}"
    return f"s{c.staff}v{c.voice}b{c.bar}t{c.time.numerator}-{c.time.denominator}"


def _stem_x(c: Chord) -> float:
    x = c.x + c.shift
    return x + c.head_w - STEM_W / 2 if c.stem > 0 else x + STEM_W / 2


def _stem_base(c: Chord) -> float:
    """y where the stem leaves the chord (staff-relative): the head furthest from the stem end."""
    if c.stem > 0:
        return y_of(min(h.pos for h in c.heads)) - 0.17
    return y_of(max(h.pos for h in c.heads)) + 0.17


def _stem_tip_head(c: Chord) -> float:
    """y of the head nearest the stem end."""
    return y_of(max(h.pos for h in c.heads)) if c.stem > 0 else y_of(min(h.pos for h in c.heads))


def _draw_unbeamed_stem(pen: Pen, c: Chord) -> None:
    if c.rest or c.stem == 0 or c.figure in (0, 1):
        return
    if _vrv():
        stem = vrv.small_stem if c.small else vrv.unbeamed_stem
        st = stem(0, [h.pos for h in c.heads], c.stem > 0, c.figure, 2 if c.figure == 2 else 4)
        sx = c.x + c.shift + st.x / vrv.VU
        end = -st.y_end / vrv.VU
        if c.stem_stop is not None:
            end = max(end, c.stem_stop) if c.stem > 0 else min(end, c.stem_stop)
        mark = _mark_of(c.notes)
        w, s = _stem_size(c)
        pen.l(c.staff, sx, -st.y_start / vrv.VU, sx, end, w, cls=_cls("stem", mark))
        c.stem_end = end
        if c.figure >= 8:
            pen.g(
                c.staff,
                f"flag{FLAGS[c.figure]}{'Up' if c.stem > 0 else 'Down'}",
                sx - w / 2,
                end,
                s,
                cls=_cls("flag", mark),
            )
        _draw_tremolo(pen, c, sx, (_stem_tip_head(c) + end) / 2)
        return
    tip = _stem_tip_head(c)
    length = STEM_LEN + max(0, c.levels - 2) * 0.5
    end = tip - length if c.stem > 0 else tip + length
    if c.stem > 0 and end > 2.0 and c.nvoices == 1:
        end = 2.0
    if c.stem < 0 and end < 2.0 and c.nvoices == 1:
        end = 2.0
    if c.stem_stop is not None:
        end = max(end, c.stem_stop) if c.stem > 0 else min(end, c.stem_stop)
    sx = _stem_x(c)
    pen.l(c.staff, sx, _stem_base(c), sx, end, STEM_W)
    c.stem_end = end
    if c.figure >= 8:
        name = f"flag{FLAGS[c.figure]}{'Up' if c.stem > 0 else 'Down'}"
        pen.g(c.staff, name, sx - STEM_W / 2, end)
    _draw_tremolo(pen, c, sx, (tip + end) / 2)


def _stem_size(c: Chord) -> tuple[float, float]:
    """The width of a chord's stem and the scale of its flag: a chord of small notes (``Chord.small``) at the size of a
    grace note (``GRACE_SCALE``), every other chord as before."""
    return (STEM_W * GRACE_SCALE, GRACE_SCALE) if c.small else (STEM_W, 1.0)


def _draw_tremolo(pen: Pen, c: Chord, sx: float, y: float) -> None:
    if "tremolo" not in c.ornaments:
        return
    if c.stem == 0:
        sx, y = c.x + c.head_w / 2, _stem_tip_head(c) - 2.0
    pen.g(c.staff, "tremolo3" if c.figure <= 4 else "tremolo1", sx, y + 0.5)


#: A printed sheet: the white between a grace note's head and its puntillo, staff spaces
GRACE_DOT_GAP = 0.25
#: The slash of a group of slashed grace notes: half its width and height, staff spaces
GROUP_SLASH = 0.42


def _mark_of(notes: list[Note]) -> str | None:
    """The class of a stem and what it carries (``Note.stem_mark``, the diff drawing): the first note's that has one."""
    return next((n.stem_mark for n in notes if n.stem_mark), None)


def _group_mark(members: list[Chord]) -> str | None:
    """The class of the beam lines of a group: when one note of the group has a ``stem_mark``, the whole group's."""
    return next((m for m in (_mark_of(c.notes) for c in members) if m), None)


def _cls(kind: str, mark: str | None, plain: str = "") -> str:
    """The class of a stem, flag or beam line: ``"<kind> <mark>"`` when it has a mark, else ``plain`` (as before)."""
    return f"{kind} {mark}" if mark else plain


def _draw_graces_vrv(pen: Pen, c: Chord, xs: list[tuple[float, list[Head]]]) -> None:
    """Grace notes in Verovio's style: heads, ledger lines, accidentals at 0.75; stems by ``vrv.grace_stem`` or
    ``vrv.beam(cue=True)``; the slash of an acciaccatura as Verovio draws it."""
    s = GRACE_SCALE
    k = vrv.VU
    hw = vrv.HEAD_W / k * s
    ext = vrv.LEDGER_EXT / k * s
    for x, heads in xs:
        for h in heads:
            # grace notes across the hands (``Chord.grace_cross``): each head on its own staff
            st = h.note.staff if c.grace_cross else c.staff
            if h.pos <= -2:
                for p in range(-2, h.pos - 1, -2):
                    pen.l(st, x - ext, y_of(p), x + hw + ext, y_of(p), LEDGER_W)
            if h.pos >= 10:
                for p in range(10, h.pos + 1, 2):
                    pen.l(st, x - ext, y_of(p), x + hw + ext, y_of(p), LEDGER_W)
            pen.g(
                st,
                _grace_head(c, h.note),
                x,
                y_of(h.pos),
                s,
                cls=f"grace {h.note.mark}" if h.note.mark else "grace",
                ref=note_ref(h.note),
            )
            if h.acc is not None:
                pen.g(st, ACC_GLYPH[h.acc], x - h.acc_off, y_of(h.pos), s)
            if c.grace_figures and h.note.dots and DOT_R:  # a printed sheet: the puntillo of a grace note (review 3)
                p = h.pos + 1 if h.pos % 2 == 0 else h.pos
                for d in range(h.note.dots):
                    pen.e(st, x + hw + GRACE_DOT_GAP + 0.4 * d, y_of(p), DOT_R * s)
    marks = [_mark_of([h.note for h in heads]) for _, heads in xs]
    if c.grace_cross and len(c.graces) == len(xs):
        return _draw_graces_across(pen, c, xs, marks)
    voices = _grace_voices(c, c.graces)
    if voices:  # a printed sheet: two voices of grace notes, each grupo with its own stems and beam (review 3)
        c.grace_boxes = []
        for b in voices:
            vs = [[n for n in slot if n.beam == b] for slot in c.graces]
            vx = [(x, [h for h in heads if h.note.beam == b]) for x, heads in xs]
            sub = replace(c, graces=vs, grace_heads=[hs for _, hs in vx])
            if _grace_alone(sub, vs):
                for (x, heads), slot, mark in zip(vx, vs, marks):
                    c.grace_boxes += _draw_lone_grace(pen, sub, x, heads, slot, mark)
            else:
                _beam_graces(pen, sub, vx, marks)
        return
    runs = _grace_runs(c, c.graces)
    if len(runs) > 1:  # a printed sheet: each grupo of grace notes with its own beam (review 3)
        c.grace_boxes = []
        for a, b in runs:
            if _grace_alone(c, c.graces[a:b]):
                for (x, heads), slot, mark in zip(xs[a:b], c.graces[a:b], marks[a:b]):
                    c.grace_boxes += _draw_lone_grace(pen, c, x, heads, slot, mark)
            else:
                sub = replace(c, graces=c.graces[a:b], grace_heads=c.grace_heads[a:b])
                _beam_graces(pen, sub, xs[a:b], marks[a:b])
        return
    if c.grace_figures and _grace_alone(c, c.graces):  # a printed sheet: each with its own figure, no beam
        c.grace_boxes = []
        for (x, heads), slot, mark in zip(xs, c.graces, marks):
            c.grace_boxes += _draw_lone_grace(pen, c, x, heads, slot, mark)
        return
    if len(xs) == 1:
        x, heads = xs[0]
        st = vrv.grace_stem(0, [h.pos for h in heads])
        sx, end = x + st.x / k, -st.y_end / k
        pen.l(c.staff, sx, -st.y_start / k, sx, end, STEM_W, cls=_cls("stem", marks[0]))
        pen.g(c.staff, "flag8thUp", sx - STEM_W / 2, end, s, cls=_cls("flag", marks[0]))
        fb = box("flag8thUp")
        X = round(sx * k)
        c.grace_boxes = [
            (X - vrv.STEM_W // 2, X + vrv.STEM_W // 2, st.y_end, st.y_start),
            (
                X - vrv.STEM_W // 2,
                X + round(fb.width * s * k),
                st.y_end,
                st.y_end - round((fb.top - fb.bottom) * s * k),
            ),
        ]
        if (
            c.graces[0] and c.graces[0][0].grace == "acc"
        ):  # Verovio's slash (MEI grace="unacc"), measured on its SVG
            pen.l(
                c.staff,
                sx - 67 / k,
                end + 268 / k,
                sx + 134 / k,
                end + 67 / k,
                21 / k,
                cls=_cls("stem", marks[0]),
            )
        return
    _beam_graces(pen, c, xs, marks)


def _draw_graces_across(
    pen: Pen, c: Chord, xs: list[tuple[float, list[Head]]], marks: list[str | None]
) -> None:
    """A printed sheet (review 3, r3-adorno-dos-manos): the grace notes of a chord some of whose grupos go from one
    hand to the other (Debussy: fusas de adorno that start in the mano izquierda and go on in the mano derecha,
    joined by one beam, before the main notes). The clef changes among them; the grupos of one staff as
    :func:`_draw_graces_vrv` draws them; the stems and beam of a grupo across the staves wait for the space between
    the staves (:func:`draw_cross_graces`)."""
    c.grace_boxes = []
    c.grace_xs = [x for x, _ in xs]
    for staff, name, gx in getattr(c, "grace_clef_x", None) or []:
        pen.g(staff, name, gx, y_of(6 if name.startswith("f") else 2))
    for a, b in _grace_runs(c, c.graces):
        if _slot_beam(c.graces[a]) in c.grace_cross:
            continue
        if _grace_alone(c, c.graces[a:b]):
            for (x, heads), slot, mark in zip(xs[a:b], c.graces[a:b], marks[a:b]):
                c.grace_boxes += _draw_lone_grace(pen, c, x, heads, slot, mark)
        else:
            sub = replace(c, graces=c.graces[a:b], grace_heads=c.grace_heads[a:b])
            _beam_graces(pen, sub, xs[a:b], marks[a:b])


def cross_grace_runs(c: Chord) -> list[tuple[int, int]]:
    """The ranges [a, b) of the grace slots of ``c`` that are grupos across the staves (``Chord.grace_cross``)."""
    if not c.grace_cross or not c.graces or len(getattr(c, "grace_xs", None) or []) != len(c.graces):
        return []
    return [(a, b) for a, b in _grace_runs(c, c.graces) if _slot_beam(c.graces[a]) in c.grace_cross]


def cross_grace_need(c: Chord, upper: int = 1, lower: int = 2) -> float:
    """The space between the staves ``upper`` and ``lower`` that the grupos of grace notes across them need
    (:func:`_cross_need` at the size of grace notes): the upper staff's grace notes with stems down to a beam that
    stands between the staves, the lower staff's with stems up to it."""
    need = 0.0
    s = GRACE_SCALE
    for a, b in cross_grace_runs(c):
        heads = list(zip(c.graces[a:b], c.grace_heads[a:b]))
        rh = [y_of(min(h.pos for h in hs)) for slot, hs in heads if slot[0].staff == upper]
        lh = [y_of(max(h.pos for h in hs)) for slot, hs in heads if slot[0].staff == lower]
        if not rh or not lh:
            continue
        levels = max({8: 1, 16: 2, 32: 3, 64: 4, 128: 5}.get(slot[0].figure or 8, 1) for slot in c.graces[a:b])
        thick = (BEAM_T + BEAM_PITCH * (levels - 1)) * s
        need = max(need, max(rh) + 2.5 * s + thick + 2.5 * s - min(lh) - 4.0)
    return need


def draw_cross_graces(pen: Pen, c: Chord, tops: dict[int, float]) -> None:
    """The stems and beam of each grupo of grace notes of ``c`` across the staves (``Chord.grace_cross``), in system
    y (``tops``: the y of each staff's top line): the upper staff's stems down, the others up, to one beam between
    the staves (Verovio's mixed beam at the size of grace notes); the slot x of :func:`_draw_graces_across`."""
    k = vrv.VU
    up_dx = vrv.ANCHOR_UP[0] - vrv._cue(vrv.ANCHOR_UP[0])  # a stem up stands at the right of a small head
    for a, b in cross_grace_runs(c):
        slots = c.graces[a:b]
        staves = [slot[0].staff for slot in slots]
        upper = min(staves)
        base = tops[upper]
        rel = [st != upper for st in staves]
        coords = [
            vrv.Coord(
                round(x * k) - (up_dx if r else 0),
                [h.pos for h in hs],
                vrv.dur_index(max(8, slot[0].figure or 8)),
            )
            for x, hs, r, slot in zip(c.grace_xs[a:b], c.grace_heads[a:b], rel, slots)
        ]
        ys = [-round((tops[st] - base) * k) for st in staves]
        with vrv.small_sizes(True):
            bm = vrv.mixed_beam(coords, ys, rel)
        marks = [_mark_of(slot) for slot in slots]
        group = next((m for m in marks if m), None)
        for poly in bm.polys:
            pen.p(0, [(px / k, _lift(base, py / k)) for px, py in poly], cls=_cls("beam", group, "beam"))
        for co, mark in zip(bm.coords, marks):
            x = co.x / k
            pen.l(0, x, _lift(base, co.stem_start / k), x, _lift(base, co.stem_end / k), STEM_W, cls=_cls("stem", mark))


def _beam_graces(pen: Pen, c: Chord, xs: list[tuple[float, list[Head]]], marks: list[str | None]) -> None:
    """The stems and the beam of the grace notes ``c.graces`` (heads at ``xs``), and the slash of a slashed group."""
    k = vrv.VU
    figs = [max(8, g[0].figure or 8) for g in c.graces]
    coords = [
        vrv.Coord(round(x * k), [h.pos for h in heads], vrv.dur_index(f))
        for (x, heads), f in zip(xs, figs)
    ]
    b = vrv.beam(coords, not _graces_down(c), cue=True)
    group = next((m for m in marks if m), None)
    for poly in b.polys:
        pen.p(c.staff, [(px / k, -py / k) for px, py in poly], cls=_cls("beam", group, "beam"))
    for co, mark in zip(b.coords, marks):
        pen.l(
            c.staff,
            co.x / k,
            -co.stem_start / k,
            co.x / k,
            -co.stem_end / k,
            STEM_W,
            cls=_cls("stem", mark),
        )
    if c.grace_slash and c.graces[0] and c.graces[0][0].grace == "acc":
        # a group of slashed grace notes: one slash across the first stem, half way between its head and the
        # lowest beam line over it, at 45 degrees as Verovio's slash of one grace note (spec 5.9)
        co = b.coords[0]
        sx = co.x / k
        under = max(
            (-py / k for poly in b.polys for px, py in poly if abs(px - co.x) <= vrv.STEM_W * 2),
            default=-co.stem_end / k,
        )
        if not b.above:  # stems down: the beam is under the heads
            under = min(
                (-py / k for poly in b.polys for px, py in poly if abs(px - co.x) <= vrv.STEM_W * 2),
                default=-co.stem_end / k,
            )
        y = (under - co.stem_start / k) / 2 - 0.1
        pen.l(
            c.staff,
            sx - GROUP_SLASH,
            y + GROUP_SLASH,
            sx + GROUP_SLASH,
            y - GROUP_SLASH,
            21 / k,
            cls=_cls("stem", marks[0]),
        )


def _graces_down(c: Chord, slots: list[list[Note]] | None = None) -> bool:
    """A printed sheet (``Chord.grace_figures``): the grace notes have their stems down when the print has them so
    (every one ``dn``; review 2). Other sheets: always up."""
    slots = c.graces if slots is None else slots
    return bool(c.grace_figures and slots and all(n.stem == -1 for slot in slots for n in slot))


def _draw_lone_grace(
    pen: Pen, c: Chord, x: float, heads: list[Head], slot: list[Note], mark: str | None
) -> list[tuple[int, int, int, int]]:
    """The stem and flag of a grace note drawn alone on a printed sheet (``Chord.grace_figures``; implementation 08,
    Phase 2, e5): the stem of ``vrv.grace_stem``; the flag of its figure hangs from its end (a flag that reaches above
    its anchor, the fusa's, takes the stem on to its top); no flag for a negra or a blanca; no stem for a redonda;
    Verovio's slash on a ``grace/`` note. Returns the boxes a beam must clear (Verovio units)."""
    s, k = GRACE_SCALE, vrv.VU
    if _grace_fig(slot) <= 1:
        return []
    if _graces_down(c, [slot]):
        return _draw_lone_grace_down(pen, c, x, heads, slot, mark)
    st = _past_ledgers(vrv.grace_stem(0, [h.pos for h in heads]), heads, True)
    name = _grace_flag(c, slot)
    fb = box(name) if name else None
    top = round(max(0.0, fb.top) * s * k) if fb else 0
    sx, at = x + st.x / k, -st.y_end / k
    pen.l(c.staff, sx, -st.y_start / k, sx, at - top / k, STEM_W, cls=_cls("stem", mark))
    X = round(sx * k)
    boxes = [(X - vrv.STEM_W // 2, X + vrv.STEM_W // 2, st.y_end + top, st.y_start)]
    if fb:
        pen.g(c.staff, name, sx - STEM_W / 2, at, s, cls=_cls("flag", mark))
        boxes.append(
            (
                X - vrv.STEM_W // 2,
                X + round(fb.width * s * k),
                st.y_end + top,
                st.y_end + round(fb.bottom * s * k),
            )
        )
    if slot and slot[0].grace == "acc":  # Verovio's slash (MEI grace="unacc"), measured on its SVG
        pen.l(c.staff, sx - 67 / k, at + 268 / k, sx + 134 / k, at + 67 / k, 21 / k, cls=_cls("stem", mark))
    return boxes


#: A printed sheet (review 3): the stem of a grace note drawn alone whose head stands on ledger lines away from its
#: stem's end reaches this staff step (3: a step under the middle line for a stem up; 5 for a stem down), past its
#: ledger lines into the staff, and its flag hangs there, as printed (Chopin: a low Sol with three ledger lines).
LEDGER_STEM_REACH = 3


def _past_ledgers(st: "vrv.Stem", heads: list[Head], up: bool) -> "vrv.Stem":
    """The stem ``st`` of a grace note drawn alone, long enough to pass its ledger lines (:data:`LEDGER_STEM_REACH`)
    when its head stands on ledger lines on the side the stem leaves from."""
    if up and min(h.pos for h in heads) <= -2:
        return replace(st, y_end=max(st.y_end, vrv.note_y(LEDGER_STEM_REACH)))
    if not up and max(h.pos for h in heads) >= 10:
        return replace(st, y_end=min(st.y_end, vrv.note_y(8 - LEDGER_STEM_REACH)))
    return st


def _draw_lone_grace_down(
    pen: Pen, c: Chord, x: float, heads: list[Head], slot: list[Note], mark: str | None
) -> list[tuple[int, int, int, int]]:
    """:func:`_draw_lone_grace` with the stem down (a printed sheet, ``dn``): the stem on the left of the head at the
    cue length, the flag of its figure hanging under its end, the slash across it."""
    s, k = GRACE_SCALE, vrv.VU
    fig = max(_grace_fig(slot), 4)
    st = _past_ledgers(vrv.small_stem(0, [h.pos for h in heads], False, fig), heads, False)
    sx, at = x + st.x / k, -st.y_end / k
    pen.l(c.staff, sx, -st.y_start / k, sx, at, STEM_W, cls=_cls("stem", mark))
    X = round(sx * k)
    boxes = [(X - vrv.STEM_W // 2, X + vrv.STEM_W // 2, st.y_start, st.y_end)]
    name = _grace_flag(c, slot)
    if name:
        name = name.replace("Up", "Down")
        fb = box(name)
        pen.g(c.staff, name, sx - STEM_W / 2, at, s, cls=_cls("flag", mark))
        boxes.append((X - vrv.STEM_W // 2, X + round(fb.width * s * k), st.y_end + round(fb.top * s * k), st.y_end))
    if slot and slot[0].grace == "acc":
        pen.l(c.staff, sx - 67 / k, at - 268 / k, sx + 134 / k, at - 67 / k, 21 / k, cls=_cls("stem", mark))
    return boxes


def _draw_graces(pen: Pen, c: Chord) -> None:
    s = GRACE_SCALE
    hw = HEAD_W * s
    n = len(c.grace_heads)
    for heads in c.grace_heads:
        _plan_accidentals(heads, s)  # the signs' places (acc_off)
    at = c.grace_x if c.grace_x and len(c.grace_x) == n else _grace_positions(c)
    xs = list(zip(at, c.grace_heads))
    if _vrv():
        return _draw_graces_vrv(pen, c, xs)
    tips = []
    for x, heads in xs:
        for h in heads:
            if h.pos <= -2:
                for p in range(-2, h.pos - 1, -2):
                    pen.l(c.staff, x - 0.25, y_of(p), x + hw + 0.25, y_of(p), LEDGER_W * s)
            if h.pos >= 10:
                for p in range(10, h.pos + 1, 2):
                    pen.l(c.staff, x - 0.25, y_of(p), x + hw + 0.25, y_of(p), LEDGER_W * s)
            pen.g(c.staff, "noteheadBlack", x, y_of(h.pos), s, cls="grace", ref=note_ref(h.note))
            if h.acc is not None:
                pen.g(c.staff, ACC_GLYPH[h.acc], x - h.acc_off, y_of(h.pos), s)
        top = y_of(max(h.pos for h in heads))
        tips.append((x + hw - STEM_W * s / 2, y_of(min(h.pos for h in heads)) - 0.12, top - 2.4))
    if n == 1:
        sx, base, end = tips[0]
        pen.l(c.staff, sx, base, sx, end, STEM_W * s)
        pen.g(c.staff, "flag8thUp", sx - STEM_W * s / 2, end, s)
        if c.graces[0] and c.graces[0][0].grace == "acc":
            pen.l(c.staff, sx - 0.7, end + 1.5, sx + 0.8, end + 0.6, STEM_W)
    else:
        end = min(t[2] for t in tips)
        for sx, base, _ in tips:
            pen.l(c.staff, sx, base, sx, end, STEM_W * s)
        pen.p(
            c.staff,
            [
                (tips[0][0], end),
                (tips[-1][0], end),
                (tips[-1][0], end + BEAM_T * s),
                (tips[0][0], end + BEAM_T * s),
            ],
        )
        levels = max({8: 1, 16: 2, 32: 3}.get(g[0].figure or 8, 1) for g in c.graces)
        for lv in range(1, levels):
            yy = end + BEAM_PITCH * s * lv
            pen.p(
                c.staff,
                [
                    (tips[0][0], yy),
                    (tips[-1][0], yy),
                    (tips[-1][0], yy + BEAM_T * s),
                    (tips[0][0], yy + BEAM_T * s),
                ],
            )


def _slope(first_y: float, last_y: float, steps: int, dx: float) -> float:
    if dx <= 0 or steps == 0:
        return 0.0
    rise = min(BEAM_RISE * abs(last_y - first_y), BEAM_MAX_RISE)
    k = math.copysign(rise, last_y - first_y) / dx
    return max(-BEAM_MAX_SLOPE, min(BEAM_MAX_SLOPE, k))


def _beam_geometry(members: list[Chord]) -> tuple[float, float, float]:
    """(x of first stem, y at the first stem, slope) of the primary beam of a one-staff group;
    y is the outer edge (furthest from the notes)."""
    d = members[0].stem
    xs = [_stem_x(c) for c in members]
    tips = [_stem_tip_head(c) for c in members]
    levels = max(c.levels for c in members)
    min_stem = 3.0 + 0.75 * (levels - 1) if levels else 3.0
    first, last = tips[0], tips[-1]
    steps = round(abs(last - first) * 2)
    # the slant follows the end notes even when an inner note goes past them (the stems of the group stay long
    # enough: y0 below is set by the note that needs the most room)
    k = _slope(first, last, steps, xs[-1] - xs[0])
    x0 = xs[0]
    if d > 0:
        y0 = min(t - min_stem - k * (x - x0) for x, t in zip(xs, tips))
        xc = (xs[0] + xs[-1]) / 2
        if members[0].nvoices == 1:
            y0 = min(y0, 2.0 - k * (xc - x0))
    else:
        y0 = max(t + min_stem - k * (x - x0) for x, t in zip(xs, tips))
        xc = (xs[0] + xs[-1]) / 2
        if members[0].nvoices == 1:
            y0 = max(y0, 2.0 - k * (xc - x0))
    return x0, y0, k


def _beam_polys(
    pen: Pen, staff: int, members: list[Chord], x0: float, y0: float, k: float, sdir: int, beat_of
) -> None:
    """Primary and secondary beams; ``sdir`` = +1 when the levels stack downward from the primary."""
    xs = [_stem_x(c) for c in members]

    def seg(level, xa, xb):
        off = sdir * BEAM_PITCH * (level - 1)
        ya, yb = y0 + k * (xa - x0) + off, y0 + k * (xb - x0) + off
        pts = [
            (xa - STEM_W / 2, ya),
            (xb + STEM_W / 2, yb),
            (xb + STEM_W / 2, yb + sdir * BEAM_T),
            (xa - STEM_W / 2, ya + sdir * BEAM_T),
        ]
        pen.p(staff, pts, cls="beam")

    seg(1, xs[0], xs[-1])
    top = max(c.levels for c in members)
    for level in range(2, top + 1):
        i = 0
        while i < len(members):
            if members[i].levels < level:
                i += 1
                continue
            j = i
            while j + 1 < len(members) and members[j + 1].levels >= level:
                j += 1
            if j > i:
                seg(level, xs[i], xs[j])
            else:
                stub = min(
                    1.1, 0.6 * ((xs[i + 1] - xs[i]) if i + 1 < len(xs) else (xs[i] - xs[i - 1]))
                )
                left = (i == len(members) - 1) or (
                    i > 0
                    and beat_of(members[i]) != 0
                    and members[i - 1].levels < level
                    and beat_of(members[i - 1]) is not None
                )
                if i == 0:
                    left = False
                if left:
                    seg(level, xs[i] - stub, xs[i])
                else:
                    seg(level, xs[i], xs[i] + stub)
            i = j + 1


def _beam_obstacles(members: list[Chord], others: list[Chord]) -> list[tuple[int, int, int, int]]:
    """Boxes (Verovio units, Y up from the top line) that a beam must clear: grace notes and accidentals inside the
    group, and the notes of another voice of the staff during the group (``AdjustBeamsFunctor``)."""
    k = vrv.VU
    above = members[0].stem > 0
    out = []
    for c in members:
        x = c.x + c.shift
        for h in c.heads:
            if h.acc is not None:
                g = box(ACC_GLYPH[h.acc])
                ax = x - h.acc_off
                out.append(
                    (
                        round(ax * k),
                        round((ax + g.width) * k),
                        round((g.top - y_of(h.pos)) * k),
                        round((g.bottom - y_of(h.pos)) * k),
                    )
                )
        for gb in c.grace_boxes or []:
            out.append(gb)
    t0, t1 = members[0].time, members[-1].time + members[-1].dur
    for o in others:
        if o in members or o.time >= t1 or o.time + o.dur <= t0 or not o.notes:
            continue
        if (o.stem > 0) == above:
            continue
        x = o.x + o.shift
        for h in o.heads:
            y = vrv.note_y(h.pos)
            hx = round((x + _head_dx(o, h)) * k)
            out.append((hx, hx + vrv.HEAD_W, y + 95, y - 95))
    return out


CLEF_CHANGES = ("gClefChange", "fClefChange")


def _clef_boxes(pen: Pen, members: list[Chord]) -> list[tuple[int, int, int, int]]:
    """The clef changes already drawn between the first and the last stem of a beam group, as boxes the beam must
    clear (left, right, top, bottom in Verovio units, Y up from the top line of the staff): the beam moves away from
    the notes until it passes the clef, and the stems grow with it (the user, 2026-11-04, from a printed Chopin
    passage; implementation 07, Phase 5)."""
    k = vrv.VU
    first, last = (c.x + c.shift for c in (members[0], members[-1]))
    out = []
    for p in pen.prims:
        if (
            p.kind == "g"
            and p.staff == members[0].staff
            and p.data[0] in CLEF_CHANGES
            and first < p.data[1] < last
        ):
            name, x, y = p.data[:3]
            g = box(name)
            out.append(
                (
                    round((x + g.left) * k),
                    round((x + g.right) * k),
                    round((g.top - y) * k),
                    round((g.bottom - y) * k),
                )
            )
    return out


def _draw_vrv_beam(
    pen: Pen, members: list[Chord], others: list[Chord] | None = None
) -> tuple[float, float]:
    """A one-staff beam group drawn by Verovio's rules (``vrv.beam``); ``others``: chords of the staff that the beam
    must clear; a clef change inside the group is cleared too (:func:`_clef_boxes`)."""
    k = vrv.VU

    def coords():
        return [
            vrv.Coord(round((c.x + c.shift) * k), [h.pos for h in c.heads], vrv.dur_index(c.figure))
            for c in members
        ]

    above = members[0].stem > 0
    small = all(c.small for c in members)
    b = vrv.beam(coords(), above, small=small)
    obstacles = _beam_obstacles(members, others or []) + _clef_boxes(pen, members)
    if obstacles:
        with vrv.small_sizes(small):
            lift = vrv.beam_overlap(b, obstacles)
        if lift:
            b = vrv.beam(coords(), above, overlap=lift, small=small)
    fit = _fit_beam(pen, members, b.coords, b.polys, b.slope, lambda c: b.above)  # a printed sheet (review 3)
    if fit is not None:
        b.polys = [fit.poly(p) for p in b.polys]
        _fit_coords(b, fit)
    staff = members[0].staff
    group = _group_mark(members)
    for poly in b.polys:
        pen.p(staff, [(x / k, -y / k) for x, y in poly], cls=_cls("beam", group, "beam"))
    for c, co in zip(members, b.coords):
        sx = co.x / k
        end = -co.stem_end / k
        w = _stem_size(c)[0]
        pen.l(staff, sx, -co.stem_start / k, sx, end, w, cls=_cls("stem", _mark_of(c.notes)))
        c.stem_end = -co.y_beam / k
        _draw_tremolo(pen, c, sx, (end + _stem_tip_head(c)) / 2)
    f, l = b.coords[0], b.coords[-1]
    line = ((f.x - vrv.STEM_W // 2) / k, -f.y_beam / k, -b.slope, b.above)
    for c in members:
        c.beam_line = line
    xc = (f.x + l.x) / 2
    return xc / k, -(f.y_beam + b.slope * (xc - f.x)) / k


# ------------------------------------------------------------------ líneas gruesas clear of the heads (a printed sheet)

#: A printed sheet (review 3, r3-lineas-gruesas; set by the frames engine only, like ``GRACE_SCALE``): every línea
#: gruesa of a grupo is a box that no head of any pentagrama may overlap. The user (2026-12-04): "Debemos evitar
#: cualquier overlap entre las líneas gruesas y esos rectángulos ... A muy malas, ... hacerlas un poco menos gruesas
#: y más juntas".
CLEAR_HEADS = False
#: The least white between a línea gruesa and a head, staff spaces.
BEAM_HEAD_WHITE = 0.25
#: The least white between a línea gruesa and a puntillo or a sign (an accidental).
BEAM_DOT_WHITE = 0.1
#: The least stem (staff spaces, from a head of the grupo to its nearest línea gruesa) left when the lines move
#: towards that head: the white the prints leave (debussy p0415: about 0.5 under the Do of the third grupo).
BEAM_OWN_WHITE = 0.5
#: A member's stem keeps at least this much (staff spaces, from its head to its nearest línea gruesa) when the lines
#: move towards its head, or what it had when it was shorter.
BEAM_STEM_KEEP = 1.25
#: The slants tried when moving the lines alone does not clear the heads (the slope, staff spaces per staff space).
BEAM_FIT_SLOPES = [i / 20 for i in range(-20, 21)]
#: Thinner and closer lines (a share of their size), only when there is no room: each step costs as much as moving
#: the lines this many staff spaces.
BEAM_FIT_SIZES = [(1.0, 0.0), (0.8, 3.0), (0.65, 4.5), (0.5, 6.0)]
#: A change of slant costs this much per staff space its ends move (moving the whole group is preferred).
BEAM_FIT_TILT = 1.5


@dataclass
class BeamFit:
    """How the lines of a grupo move to clear the heads (Verovio units, Y up): ``y' = line(x) + (y - line(x)) * size +
    d + tilt * (x - xc)``, ``line`` the primary line before the move (``y0 + slope * (x - x0)``)."""

    x0: float
    y0: float
    slope: float
    xc: float
    size: float = 1.0
    d: float = 0.0
    tilt: float = 0.0

    def y(self, x: float, y: float) -> float:
        line = self.y0 + self.slope * (x - self.x0)
        return line + (y - line) * self.size + self.d + self.tilt * (x - self.xc)

    def poly(self, pts) -> list[tuple[float, float]]:
        return [(x, self.y(x, y)) for x, y in pts]


def _poly_span(pts, xa: float, xb: float) -> tuple[float, float] | None:
    """The lowest and highest y of a convex polygon between ``xa`` and ``xb`` (None: it is not there)."""
    lo, hi = max(xa, min(p[0] for p in pts)), min(xb, max(p[0] for p in pts))
    if hi < lo:
        return None
    ys = []
    n = len(pts)
    xs = {lo, hi} | {p[0] for p in pts if lo <= p[0] <= hi}
    for x in xs:
        for i in range(n):
            (ax, ay), (bx, by) = pts[i], pts[(i + 1) % n]
            if min(ax, bx) <= x <= max(ax, bx):
                if ax == bx:
                    ys += [ay, by]
                else:
                    ys.append(ay + (by - ay) * (x - ax) / (bx - ax))
    return (min(ys), max(ys)) if ys else None


def _beam_heads(
    pen: Pen, members: list[Chord], tops: dict[int, float] | None, base: float, above_of
) -> list[tuple[float, float, float, float, int | None]]:
    """The heads (and the puntillos, signs and flags) a grupo's lines must clear, as boxes in the beam's Verovio units (left, right, bottom,
    top, side; Y up): side +1 a head of the grupo above the lines (its stem down to them), -1 below, None a head of another
    note (either side will do). ``tops``: the system y of
    each staff's top line (a grupo across the staves), else the grupo's own staff; ``above_of(c)``: the beam is above
    the chord's heads (its stem up)."""
    k = vrv.VU
    staff = members[0].staff
    lo = min(c.x + c.shift for c in members) - 3 * HEAD_W
    hi = max(c.x + c.shift for c in members) + 3 * HEAD_W
    own: dict[tuple[int, float], list[tuple[float, int]]] = defaultdict(list)
    for c in members:
        side = -1 if above_of(c) else 1
        for h in c.heads:
            own[(c.staff, y_of(h.pos))].append((c.x + c.shift, side))
    out = []
    for p in pen.prims:
        if tops is None and p.staff != staff or tops is not None and p.staff not in tops:
            continue
        if p.kind == "e":  # a puntillo: a part of its note, with less white (the head's white less this)
            x, y, r = p.data
            Y = (tops[p.staff] if tops is not None else 0.0) + y
            r += BEAM_DOT_WHITE - BEAM_HEAD_WHITE
            if lo <= x <= hi:
                out.append(((x - r) * k, (x + r) * k, (base - Y - r) * k, (base - Y + r) * k, None))
            continue
        if p.kind != "g" or not p.data[0].startswith(("notehead", "flag", "accidental")) or p.data[4]:
            continue
        name, x, y, s, _ = p.data
        if not lo <= x <= hi:
            continue
        g = box(name)
        Y = (tops[p.staff] if tops is not None else 0.0) + y
        w = (g.right - g.left) * s
        x0, x1 = x + g.left * s + 0.1 * w, x + g.right * s - 0.1 * w  # an ellipse: its sides stand inside the box
        if name.startswith("accidental"):  # a sign: a part of its note, with less white (as a puntillo)
            x0, x1 = x + g.left * s, x + g.right * s
            e = BEAM_DOT_WHITE - BEAM_HEAD_WHITE
            Y0, Y1 = Y - g.top * s - e, Y - g.bottom * s + e
            out.append((x0 * k, x1 * k, (base - Y1) * k, (base - Y0) * k, None))
            continue
        side = None if name.startswith("flag") else next(
            (sd for cx, sd in own.get((p.staff, y), []) if cx - HEAD_W - 0.05 <= x <= cx + HEAD_W + 0.05),
            None,
        )
        out.append(
            (x0 * k, x1 * k, (base - (Y - g.bottom * s)) * k, (base - (Y - g.top * s)) * k, side)
        )
    return out


def _fit_beam(
    pen: Pen,
    members: list[Chord],
    coords: list["vrv.Coord"],
    polys: list[list[tuple[float, float]]],
    slope: float,
    above_of,
    tops: dict[int, float] | None = None,
    base: float = 0.0,
) -> BeamFit | None:
    """A printed sheet (``CLEAR_HEADS``; review 3, r3-lineas-gruesas): how to move the lines of a grupo (``polys``,
    Verovio units, Y up from ``base``) so that no head of any pentagrama overlaps them: each head and each line is a
    box, ``BEAM_HEAD_WHITE`` apart. First the lines move up or down (the stems grow), then their slant changes
    (``BEAM_FIT_SLOPES``), and only when there is no room they get thinner and closer (``BEAM_FIT_SIZES``). None: the
    lines clear every head already, or nothing clears them (they stay as they were)."""
    if not CLEAR_HEADS or not polys or len(coords) < 2:
        return None
    k = vrv.VU
    heads = _beam_heads(pen, members, tops, base, above_of)
    if not heads:
        return None
    white, own_white = BEAM_HEAD_WHITE * k, BEAM_OWN_WHITE * k
    f = coords[0]
    fit0 = BeamFit(f.x, f.y_beam, slope, (coords[0].x + coords[-1].x) / 2)
    xs = [x for poly in polys for x, _ in poly]
    span = max(xs) - min(xs)
    # the stems of the grupo: the white each keeps between its head and its nearest line
    stems = []
    for c, co in zip(members, coords):
        up = above_of(c)
        mine = [h for h in heads if h[4] == (-1 if up else 1) and h[0] - k <= co.x <= h[1] + k]
        if not mine:
            continue
        edge = max(h[3] for h in mine) if up else min(h[2] for h in mine)
        stems.append((co.x, edge, up))

    def bounds(fit: BeamFit) -> tuple[float, float, list[tuple[float, float]]]:
        ps = [fit.poly(p) for p in polys]
        lo, hi, forbid = -math.inf, math.inf, []
        for x0, x1, yb, yt, side in heads:
            for p in ps:
                sp = _poly_span(p, x0, x1)
                if sp is None:
                    continue
                bot, top = sp
                if side == -1:  # under the lines
                    lo = max(lo, yt + white - bot)
                elif side == 1:  # over the lines
                    hi = min(hi, yb - white - top)
                else:
                    forbid.append((yb - white - top, yt + white - bot))
        for x, edge, up in stems:
            sps = [s for s in (_poly_span(p, x - vrv.STEM_W, x + vrv.STEM_W) for p in ps) if s]
            if not sps:
                continue
            bot, top = min(s[0] for s in sps), max(s[1] for s in sps)
            ps0 = [s for s in (_poly_span(p, x - vrv.STEM_W, x + vrv.STEM_W) for p in polys) if s]
            if up:
                now = min(s[0] for s in ps0) - edge
                lo = max(lo, edge + max(own_white, min(now, BEAM_STEM_KEEP * k)) - bot)
            else:
                now = edge - max(s[1] for s in ps0)
                hi = min(hi, edge - max(own_white, min(now, BEAM_STEM_KEEP * k)) - top)
        return lo, hi, forbid

    def nearest(lo: float, hi: float, forbid: list[tuple[float, float]]) -> float | None:
        if lo > hi:
            return None
        cands = sorted({min(max(0.0, lo), hi), lo, hi} | {v for a, b in forbid for v in (a, b)}, key=abs)
        for d in cands:
            if not math.isfinite(d) or d < lo - 1e-6 or d > hi + 1e-6:
                continue
            if all(not (a + 1e-6 < d < b - 1e-6) for a, b in forbid):
                return d
        return None

    lo, hi, forbid = bounds(fit0)
    if nearest(lo, hi, forbid) == 0.0:
        return None  # clear already
    best, best_cost = None, math.inf
    for size, size_cost in BEAM_FIT_SIZES:
        if size_cost >= best_cost:
            break
        for s in sorted(BEAM_FIT_SLOPES + [slope], key=lambda v: abs(v - slope)):
            tilt = s - slope
            tilt_cost = BEAM_FIT_TILT * abs(tilt) * span / 2 / k
            if size_cost + tilt_cost >= best_cost:
                continue
            fit = BeamFit(fit0.x0, fit0.y0, slope, fit0.xc, size, 0.0, tilt)
            d = nearest(*bounds(fit))
            if d is None:
                continue
            cost = abs(d) / k + tilt_cost + size_cost
            if cost < best_cost:
                fit.d = d
                best, best_cost = fit, cost
    if _FIT_LOG is not None:
        _FIT_LOG.append((members[0].time, best and (best.size, best.d / k, best.tilt, slope)))
    return best


_FIT_LOG: list | None = None  # tests and checks: each grupo moved, (time, (size, move, tilt, slope) or None)


def _fit_coords(b: "vrv.Beam", fit: BeamFit) -> None:
    """The stems and the line of a beam moved as :class:`BeamFit` moves its lines."""
    for co in b.coords:
        co.stem_end = fit.y(co.x, co.stem_end)
        co.y_beam = fit.y(co.x, co.y_beam)
    b.slope += fit.tilt


def _lift(base: float, v: float) -> float:
    """System y of a y down from ``base`` (a staff's top line); exactly ``-v`` when ``base`` is 0 (an old sheet's
    numbers stay as they were, -0.0 too)."""
    return base - v if base else -v


def _draw_printed_beam(
    pen: Pen,
    members: list[Chord],
    others: list[Chord] | None = None,
    bass_top: float | None = None,
    tops: dict[int, float] | None = None,
) -> None:
    """A beam group of a sheet read as printed (the frames engine; implementation 08, Phase 2, spec section 5.1): the
    stems on the sides the chords have (``Note.stem``) and the beam lines of ``Chord.counts`` (``Note.beam_counts``;
    a member without counts takes Verovio's, ``vrv.derived_counts``), drawn by ``vrv.count_polygons``. One stem side
    in one staff: Verovio's one-staff beam, clear of ``others``, signs, grace notes and clef changes as in
    :func:`_draw_vrv_beam`. Stems up and down: Verovio's mixed beam (``vrv.mixed_beam``). Two staves (``bass_top``:
    the lines are in system y) with every stem on one side: one beam outside both staves, below its lowest head (stems
    down) or above its highest (stems up), the notes of the lower staff placed under the upper one's. ``tops``: the
    system y of the top line of each staff (three staves: a third pentagrama of the piano), else ``{1: 0, 2: bass_top}``.
    """
    k = vrv.VU
    if tops is None and bass_top is not None:
        tops = {1: 0.0, 2: bass_top}
    derived = vrv.derived_counts([vrv.dur_index(c.figure) for c in members])
    counts = [c.counts or d for c, d in zip(members, derived)]
    # the stems grow with the lines, as with the figures
    durs = [vrv.D8 - 1 + max(1, *n) for n in counts]

    cross = tops is not None
    ups = [c.stem > 0 for c in members]
    mixed = len(set(ups)) > 1
    # the group is placed in the y of its upper staff (Verovio's rules read the steps of one staff: a group of the
    # two lower staves of three is not drawn up to the middle line of the upper one), then moved by its top line
    base = tops[min(c.staff for c in members)] if cross else 0.0
    # one side only across the staves: the lower staves' steps are put under the upper one's (half spaces)
    steps = {s: round((t - base) * 2) for s, t in tops.items()} if cross and not mixed else {}

    def coords():
        return [
            vrv.Coord(
                round((c.x + c.shift) * k),
                [h.pos - steps.get(c.staff, 0) for h in c.heads],
                d,
            )
            for c, d in zip(members, durs)
        ]

    # a group of small notes only (``Chord.small``): thinner and closer lines, as grace notes
    small = all(c.small for c in members)
    if mixed:
        ys = [-round((tops[c.staff] - base) * k) if cross else 0 for c in members]
        with vrv.small_sizes(small):
            b = vrv.mixed_beam(coords(), ys, ups)
    else:
        b = vrv.beam(coords(), ups[0], small=small)
        obstacles = [] if cross else _beam_obstacles(members, others or []) + _clef_boxes(pen, members)
        with vrv.small_sizes(small):
            lift = vrv.beam_overlap(b, obstacles) if obstacles else 0
        if lift:
            b = vrv.beam(coords(), ups[0], overlap=lift, small=small)
    staff = 0 if cross else members[0].staff
    group = _group_mark(members)
    with vrv.small_sizes(small):
        polys = vrv.count_polygons(b, counts, ups, mixed)
    # a printed sheet: the lines clear every head (review 3)
    fit = _fit_beam(
        pen, members, b.coords, [p for _, p in polys], b.slope, lambda c: c.stem > 0, tops if cross else None, base
    )
    if fit is not None:
        polys = [(level, fit.poly(p)) for level, p in polys]
        _fit_coords(b, fit)
    for _, poly in polys:
        pen.p(staff, [(x / k, _lift(base, y / k)) for x, y in poly], cls=_cls("beam", group, "beam"))
    for c, co in zip(members, b.coords):
        sx = co.x / k
        end = _lift(base, co.stem_end / k)
        w = _stem_size(c)[0]
        pen.l(staff, sx, _lift(base, co.stem_start / k), sx, end, w, cls=_cls("stem", _mark_of(c.notes)))
        c.stem_end = end if mixed else _lift(base, co.y_beam / k)
        if not cross:
            _draw_tremolo(pen, c, sx, (end + _stem_tip_head(c)) / 2)
    if not mixed and not cross:
        f = b.coords[0]
        line = ((f.x - vrv.STEM_W // 2) / k, -f.y_beam / k, -b.slope, b.above)
        for c in members:
            c.beam_line = line


def _draw_beam_group(
    pen: Pen, members: list[Chord], beat_of, others: list[Chord] | None = None
) -> tuple[float, float]:
    if _vrv():
        return _draw_vrv_beam(pen, members, others)
    d = members[0].stem
    x0, y0, k = _beam_geometry(members)
    sdir = 1 if d > 0 else -1
    _beam_polys(pen, members[0].staff, members, x0, y0, k, sdir, beat_of)
    for c in members:
        sx = _stem_x(c)
        end = y0 + k * (sx - x0)
        pen.l(c.staff, sx, _stem_base(c), sx, end, STEM_W)
        c.stem_end = end
        _draw_tremolo(pen, c, sx, (end + _stem_tip_head(c)) / 2)
    xc = (_stem_x(members[0]) + _stem_x(members[-1])) / 2
    return xc, y0 + k * (xc - x0)


def _draw_cross_beam_vrv(
    pen: Pen, members: list[Chord], bass_top: float, tops: dict[int, float] | None = None
) -> tuple[float, float]:
    """Beam between the staves by Verovio's mixed-beam rules (``vrv.mixed_beam``), system y: the stems of the upper
    staff down to it, the others up. ``tops``: the system y of each staff's top line (default ``{1: 0, 2: bass_top}``)."""
    k = vrv.VU
    tops = tops or {1: 0.0, 2: bass_top}
    upper = min(c.staff for c in members)
    base = tops[upper]  # placed in the y of its upper staff, then moved by its top line
    coords = [
        vrv.Coord(round((c.x + c.shift) * k), [h.pos for h in c.heads], vrv.dur_index(c.figure))
        for c in members
    ]
    ys = [-round((tops[c.staff] - base) * k) for c in members]
    with vrv.small_sizes(all(c.small for c in members)):
        b = vrv.mixed_beam(coords, ys, [c.staff != upper for c in members])
    # a printed sheet: the lines clear every head (review 3)
    fit = _fit_beam(pen, members, b.coords, b.polys, b.slope, lambda c: c.staff != upper, tops, base)
    if fit is not None:
        b.polys = [fit.poly(p) for p in b.polys]
        _fit_coords(b, fit)
    group = _group_mark(members)
    for poly in b.polys:
        pen.p(0, [(x / k, _lift(base, y / k)) for x, y in poly], cls=_cls("beam", group, "beam"))
    for c, co in zip(members, b.coords):
        pen.l(
            0,
            co.x / k,
            _lift(base, co.stem_start / k),
            co.x / k,
            _lift(base, co.stem_end / k),
            _stem_size(c)[0],
            cls=_cls("stem", _mark_of(c.notes)),
        )
        c.stem_end = _lift(base, co.stem_end / k)
    f, l = b.coords[0], b.coords[-1]
    xc = (f.x + l.x) / 2
    return xc / k, _lift(base, (f.y_beam + b.slope * (xc - f.x)) / k)


def _draw_cross_beam(
    pen: Pen, members: list[Chord], bass_top: float, beat_of, tops: dict[int, float] | None = None
) -> tuple[float, float]:
    """Beam between the staves: right-hand stems down to it, left-hand stems up (system y)."""
    if _vrv():
        return _draw_cross_beam_vrv(pen, members, bass_top, tops)
    off = tops or {1: 0.0, 2: bass_top}
    xs = [_stem_x(c) for c in members]
    tips = [_stem_tip_head(c) + off[c.staff] for c in members]
    levels = max(c.levels for c in members)
    min_stem = 2.5
    thick = BEAM_T + BEAM_PITCH * (levels - 1)
    k = _slope(tips[0], tips[-1], round(abs(tips[-1] - tips[0]) * 2), xs[-1] - xs[0]) * 0.5
    x0 = xs[0]
    lo = max(
        (t + min_stem - k * (x - x0) for x, t, c in zip(xs, tips, members) if c.staff == 1),
        default=-1e9,
    )
    hi = min(
        (t - min_stem - thick - k * (x - x0) for x, t, c in zip(xs, tips, members) if c.staff == 2),
        default=1e9,
    )
    if lo <= hi:
        y0 = (lo + hi) / 2 if lo > -1e8 and hi < 1e8 else (lo if hi > 1e8 else hi)
    else:
        y0 = (lo + hi) / 2
    _beam_polys(pen, 0, members, x0, y0, k, 1, beat_of)
    for c in members:
        sx = _stem_x(c)
        yb = y0 + k * (sx - x0)
        lv = c.levels
        end = yb + BEAM_PITCH * (lv - 1) + BEAM_T if c.staff == 1 else yb
        base = _stem_base(c) + off[c.staff]
        pen.l(0, sx, base, sx, end, STEM_W)
        c.stem_end = end
    xc = (xs[0] + xs[-1]) / 2
    return xc, y0 + k * (xc - x0)


def _tuplet_marks_vrv(pen: Pen, sys_chords: list[Chord]) -> None:
    """Tuplet numbers and brackets by Verovio's rules (``Tuplet::CalcDrawingBracketAndNumPos``,
    ``AdjustTupletsYFunctor``, ``TupletNum::GetDrawingXMid``, ``View::DrawTupletBracket``)."""
    groups: dict[int, list[Chord]] = defaultdict(list)
    for c in sys_chords:
        if c.tgroup is not None and c.tuplet:
            groups[c.tgroup].append(c)
    r = vrv.HEAD_W / vrv.VU / 2  # drawing radius of a notehead
    half_h = 133 * 0.72 / vrv.VU  # half height of a Leipzig notehead
    for cs in groups.values():
        cs.sort(key=lambda c: c.time)
        notes = [c for c in cs if not c.rest]
        if not notes or any(c.cross for c in cs):
            continue
        num = cs[0].tuplet.split("/")[0]
        staff = cs[0].staff
        above = sum(1 for c in notes if c.stem > 0) > sum(1 for c in notes if c.stem <= 0)
        first, last = cs[0], cs[-1]
        xl = first.x + first.shift + min((_head_dx(first, h) for h in first.heads), default=0.0)
        xr = last.x + last.shift + max((_head_dx(last, h) for h in last.heads), default=0.0) + 2 * r
        w = sum(box(f"tuplet{ch}").width for ch in num)
        gh = box(f"tuplet{num[-1]}").top - box(f"tuplet{num[-1]}").bottom
        line = cs[0].beam_line if len({c.beam for c in cs}) == 1 and cs[0].beamed else None
        if line is not None and line[3] == above:
            xm = (xl + (r if above else 0.0) + xr - (0.0 if above else r)) / 2
            yb = line[1] + line[2] * (xm - line[0])
            y = yb - 1.0 if above else yb + 1.0
            y = min(y, 0.0) if above else max(y, 4.0)
            _draw_number(pen, staff, num, xm - w / 2, y + gh / 2, 1.0, center=False)
            continue
        # bracket: clear the notes, stems and rests of the group; try a tilt along the melody
        obstacles = []
        for c in cs:
            x = c.x + c.shift
            if c.rest:
                g = box(REST_GLYPH.get(c.figure, "restQuarter"))
                yr = y_of(_rest_pos(c))
                obstacles.append((x, yr - g.top if above else yr - g.bottom))
                continue
            ys = [y_of(h.pos) for h in c.heads]
            obstacles.append((x, min(ys) - half_h if above else max(ys) + half_h))
            if c.stem_end is not None and (c.stem > 0) == above:
                obstacles.append((_stem_x(c), c.stem_end - 0.05 if above else c.stem_end + 0.05))
            # fingers and ornaments (phase 10 review: the bracket stays clear of the finger digits; Verovio does
            # not look at fingerings here)
            ink = c.ink_top if above else c.ink_bot
            if ink is not None:
                obstacles.append((x, ink - 0.25 if above else ink + 0.25))
        edge = 0.0 if above else 4.0
        sign = -1.0 if above else 1.0  # away from the staff, in y down
        xmid = (xl + xr) / 2

        def shift_for(slope: float) -> float:
            return max([0.0] + [sign * ((oy - slope * (ox - xmid)) - edge) for ox, oy in obstacles])

        flat = shift_for(0.0)
        best, tilt_best = flat, 0
        width = xr - xl
        tops = [max(h.pos for h in c.heads) for c in (notes[0], notes[-1])]
        direction = 1 if tops[0] < tops[1] else -1 if tops[0] > tops[1] else 0
        for tilt in (-4, -2, 2, 4):
            if width <= 0 or (direction == 1 and tilt < 0) or (direction == -1 and tilt > 0):
                continue
            slope = -tilt * 0.5 / width  # y down: a positive tilt rises to the right
            sh = shift_for(slope)
            if sh < abs(tilt) * 0.25 or sh > flat - abs(tilt) * 0.125:
                continue
            if sh < best:
                best, tilt_best = sh, tilt
        ym = edge + sign * (best + 1.0)
        yl, yr = ym + tilt_best * 0.25, ym - tilt_best * 0.25
        lw = 0.1
        xa, xb = xl + lw / 2, xr - lw / 2
        nx = xmid - w / 2
        xnl, xnr = nx - 0.25, nx + w + 0.25
        slope = (yr - yl) / (xb - xa) if xb > xa else 0.0
        hook = -sign * gh / 2
        for x0, y0, x1, y1 in (
            (xa, yl, xnl, yl + slope * (xnl - xa)),
            (xb, yr, xnr, yr - slope * (xb - xnr)),
        ):
            pen.l(staff, x0, y0 + hook, x0, y0 + sign * lw / 2, lw)
            pen.l(staff, x0, y0, x1, y1, lw)
        _draw_number(pen, staff, num, nx, (yl + yr) / 2 + gh / 2, 1.0, center=False)


def _tuplet_marks(
    pen: Pen, sys_chords: list[Chord], beam_centres: dict[int, tuple], bass_top: float
) -> None:
    if _vrv():
        return _tuplet_marks_vrv(pen, sys_chords)
    groups: dict[int, list[Chord]] = defaultdict(list)
    for c in sys_chords:
        if c.tgroup is not None and c.tuplet:
            groups[c.tgroup].append(c)
    for gid, cs in groups.items():
        cs.sort(key=lambda c: c.time)
        num = cs[0].tuplet.split("/")[0]
        notes_only = [c for c in cs if not c.rest]
        if not notes_only:
            continue
        beams = {c.beam for c in cs}
        staff = cs[0].staff
        if len(beams) == 1 and None not in beams and cs[0].beam in beam_centres:
            xc, yb, d, cross = beam_centres[cs[0].beam]
            if cross:
                continue
            y = yb - 0.9 if d > 0 else yb + 1.9
            if d > 0:
                y = min([y] + [c.ink_top - 0.3 for c in cs if c.ink_top is not None])
            else:
                y = max([y] + [c.ink_bot + 1.4 for c in cs if c.ink_bot is not None])
            _draw_number(pen, staff, num, xc, y)
            continue
        # bracket above (stems up) or below
        up = notes_only[0].stem >= 0 if not notes_only[0].cross else True
        xa, xb = cs[0].x + cs[0].shift, cs[-1].x + cs[-1].shift + cs[-1].head_w
        ys = []
        for c in notes_only:
            ys.append(
                c.stem_end
                if c.stem_end is not None and c.stem == (1 if up else -1)
                else (
                    y_of(max(h.pos for h in c.heads)) if up else y_of(min(h.pos for h in c.heads))
                )
            )
            ink = c.ink_top if up else c.ink_bot
            if ink is not None:
                ys.append(ink + (0.6 if up else -0.6))
        y = (min(ys + [0.0]) - 1.6) if up else (max(ys + [4.0]) + 1.6)
        xc = (xa + xb) / 2
        h = 0.6 if up else -0.6
        pen.l(staff, xa, y + h, xa, y, 0.12)
        pen.l(staff, xa, y, xc - 0.8, y, 0.12)
        pen.l(staff, xc + 0.8, y, xb, y, 0.12)
        pen.l(staff, xb, y, xb, y + h, 0.12)
        _draw_number(pen, staff, num, xc, y + 0.45)


def _prim_xrange(p: Prim) -> tuple[float, float]:
    if p.kind == "g":
        name, x, y, s, rot = p.data
        b = box(name)
        if rot:
            return x - (b.top - b.bottom) * s, x
        return x + b.left * s, x + b.right * s
    if p.kind == "l":
        return min(p.data[0], p.data[2]), max(p.data[0], p.data[2])
    if p.kind == "e":
        return p.data[0] - p.data[2], p.data[0] + p.data[2]
    if p.kind == "p":
        xs = [pt[0] for pt in p.data]
        return min(xs), max(xs)
    if p.kind == "n":
        return p.data[0], p.data[0] + number_width(p.data[2], p.data[3])
    return 0.0, 0.0


def _ink_edge(pen: Pen, staff: int, x0: float, x1: float, above: bool) -> float:
    """Highest (``above``) or lowest ink of a staff between x0 and x1, staff lines excluded (staff top / bottom line
    at least): what a floating sign must clear (Verovio's ``AdjustFloatingPositioners``)."""
    edge = 0.0 if above else 4.0
    for p in pen.prims:
        if p.staff != staff or p.kind in ("b", "z"):
            continue
        if p.kind == "l" and p.data[1] == p.data[3] and p.data[0] <= 0.01 and p.cls == "":
            if (
                abs(p.data[1] - round(p.data[1])) < 1e-9
                and 0 <= p.data[1] <= 4
                and p.data[2] - p.data[0] > 5
            ):
                continue  # a staff line
        a, b = _prim_xrange(p)
        if b < x0 or a > x1:
            continue
        lo, hi = _prim_yrange(p)
        edge = min(edge, lo) if above else max(edge, hi)
    return edge


def _ornaments_vrv(pen: Pen, c: Chord) -> None:
    """Trill, mordent, turn, fermata above the chord, centred on the notehead, stacked 0.25 staff space above the
    ink under them (``defaultBottomMargin``)."""
    xc = c.x + c.shift + c.head_w / 2
    drawn = False
    for orn, name in (
        ("trill", "ornamentTrill"),
        ("mordent", "ornamentMordent"),
        ("turn", "ornamentTurn"),
        ("fermata", "fermataAbove"),
    ):
        if orn in c.ornaments:
            g = box(name)
            x = xc - g.width / 2
            y = (
                _ink_edge(pen, c.staff, x, x + g.width, True) - 0.25 + g.bottom
            )  # baseline: glyph bottom on the edge
            pen.g(c.staff, name, x, y, cls="ornament")
            drawn = True
    if drawn:
        c.ink_top = _ink_edge(pen, c.staff, xc - 0.5, xc + 0.5, True)


def _ornaments(pen: Pen, c: Chord) -> None:
    if c.rest:
        return
    first = len(pen.prims)
    if _vrv():
        _ornaments_vrv(pen, c)
    else:
        _ornaments_plain(pen, c)
    _trill_marks(pen, c, first)


WIGGLE_STEP = 198 / 250  # the advance of one wiggle of a wavy line, staff spaces (Leipzig)
SHORT_SCALE = 0.9  # the short trill of the print is about 2.2 staff spaces wide, Leipzig's 2.42
TRILL_ACC_SCALE = 0.65  # an accidental above a trill sign is printed smaller than one before a note
TRILL_ACC = {
    1: "accidentalSharp",
    -1: "accidentalFlat",
    0: "accidentalNatural",
    2: "accidentalDoubleSharp",
    -2: "accidentalDoubleFlat",
}


def _trill_marks(pen: Pen, c: Chord, first: int) -> None:
    """Trills as the classical print draws them (implementation 07, Phase 5, fix 9; from the research's plan 02b):
    the short trill sign (``shorttrill``) where the letters "tr" would stand, the accidental printed above either sign
    (``Note.trill_acc``), and the start of the wavy line of ``Note.trill_end`` (``Chord.trill_wave``: after the letters,
    or over the head when the print has no letters), which the frames engine draws to its end column
    (``frames._trill_waves``). ``first``: the first primitive the chord's ornaments drew."""
    trill = [
        n
        for n in c.notes
        if "trill" in n.ornaments or "shorttrill" in n.ornaments or n.trill_end is not None
    ]
    if not trill:
        return
    xc = c.x + c.shift + c.head_w / 2
    letters = next(
        (p for p in pen.prims[first:] if p.kind == "g" and p.data[0] == "ornamentTrill"), None
    )
    sign = letters
    if any("shorttrill" in n.ornaments for n in trill):
        g = box("ornamentShortTrill")
        w = g.width * SHORT_SCALE
        y = _ink_edge(pen, c.staff, xc - w / 2, xc + w / 2, True) - 0.25 + g.bottom * SHORT_SCALE
        pen.g(c.staff, "ornamentShortTrill", xc - w / 2, y, SHORT_SCALE, cls="ornament")
        sign = pen.prims[-1]
    acc = next((n.trill_acc for n in trill if n.trill_acc is not None), None)
    if sign is not None and acc in TRILL_ACC:
        name, x, y, scale = sign.data[:4]
        top = y - box(name).top * scale
        a = box(TRILL_ACC[acc])
        ax = x + box(name).width * scale / 2 - a.width * TRILL_ACC_SCALE / 2
        pen.g(
            c.staff,
            TRILL_ACC[acc],
            ax,
            top - 0.2 + a.bottom * TRILL_ACC_SCALE,
            TRILL_ACC_SCALE,
            cls="ornament",
        )
    end = next((n.trill_end for n in trill if n.trill_end is not None), None)
    if end is not None:
        if letters is not None:
            name, x, y = letters.data[:3]
            c.trill_wave = (x + box(name).width + 0.1, y - 0.12, end)
        else:  # a wavy line with no letters starts over the head, at the height the letters would have
            y = _ink_edge(pen, c.staff, c.x + c.shift, c.x + c.shift + c.head_w, True) - 0.25
            c.trill_wave = (c.x + c.shift, y, end)
    tops = [_prim_yrange(p)[0] for p in pen.prims[first:]]
    if tops:
        c.ink_top = min(tops + ([c.ink_top] if c.ink_top is not None else []))


def _ornaments_plain(pen: Pen, c: Chord) -> None:
    top = min(
        y_of(max(h.pos for h in c.heads)) - 0.6,
        (c.stem_end if c.stem > 0 and c.stem_end is not None and not c.cross else 99),
        -0.5,
    )
    y = top - 0.8
    xc = c.x + c.shift + c.head_w / 2
    drawn = False
    for orn, name in (
        ("trill", "ornamentTrill"),
        ("mordent", "ornamentMordent"),
        ("turn", "ornamentTurn"),
        ("fermata", "fermataAbove"),
    ):
        if orn in c.ornaments:
            pen.g(c.staff, name, xc - box(name).width / 2, y)
            y -= box(name).top - box(name).bottom + 0.4
            drawn = True
    if drawn:
        c.ink_top = y + 0.4


def _fingers(pen: Pen, c: Chord) -> None:
    """Finger numbers (phase 10). A chord with two or more fingers: one column to the left of its accidentals, each
    digit at the height of its note (the order finger, accidental, note of printed editions; user feedback
    2026-10-20). A single finger: above the note on the upper staff, below it on the lower staff. Records the ink
    extent (``ink_top`` / ``ink_bot``) so that tuplet marks and 8va lines clear it."""
    if c.rest or not any(n.finger for n in c.notes):
        return

    def cls(n: Note) -> str:
        return "finger " + n.finger_mark if n.finger_mark else "finger"

    def digit(n: Note, x_left: float, y: float) -> None:
        pen.g(c.staff, f"tuplet{n.finger}", x_left, y, FINGER_SCALE, cls=cls(n))

    half = box("tuplet1").top * FINGER_SCALE / 2  # digit height / 2
    if c.finger_off is not None:
        right = c.x + c.shift - c.finger_off
        items = sorted(
            ((h.pos, h.note) for h in c.heads if h.note.finger), key=lambda t: -t[0]
        )  # top first
        ys: list[float] = []
        for pos, n in items:
            y = y_of(pos) + half  # baseline: the digit centred on its notehead
            if ys and y < ys[-1] + FINGER_STEP:
                y = ys[-1] + FINGER_STEP
            ys.append(y)
        # keep the block centred on the notes when seconds pushed it down
        want = sum(y_of(p) + half for p, _ in items) / len(items)
        ys = [y - (sum(ys) / len(ys) - want) for y in ys]
        for (pos, n), y in zip(items, ys):
            digit(n, right - box(f"tuplet{n.finger}").width * FINGER_SCALE, y)
        c.ink_top = min(([c.ink_top] if c.ink_top is not None else []) + [ys[0] - 2 * half])
        c.ink_bot = max(ys)
        return
    xc = c.x + c.shift + c.head_w / 2
    n = next(n for n in c.notes if n.finger)
    w = box(f"tuplet{n.finger}").width * FINGER_SCALE
    if c.staff == 1:
        top = min(
            y_of(max(h.pos for h in c.heads)) - 0.7,
            (c.stem_end - 0.3 if c.stem > 0 and c.stem_end is not None and not c.cross else 99),
            -0.6,
        )
        if c.ink_top is not None:
            top = min(top, c.ink_top - 0.3)
        digit(n, xc - w / 2, top)
        c.ink_top = top - 2 * half
    else:
        bot = max(
            y_of(min(h.pos for h in c.heads)) + 1.5,
            (c.stem_end + 1.2 if c.stem < 0 and c.stem_end is not None and not c.cross else -99),
            5.4,
        )
        digit(n, xc - w / 2, bot)
        c.ink_bot = bot


def _ottavas(pen: Pen, cs: list[Chord]) -> None:
    for staff in (1, 2):
        seq = sorted((c for c in cs if c.staff == staff and c.notes), key=lambda c: c.time)
        i = 0
        while i < len(seq):
            o = seq[i].ottava
            if not o:
                i += 1
                continue
            j = i
            while j + 1 < len(seq) and seq[j + 1].ottava == o:
                j += 1
            run = seq[i : j + 1]
            name = {
                1: "ottavaAlta",
                2: "quindicesima",
                -1: "ottavaBassaVb",
                -2: "quindicesimaBassaMb",
            }.get(o, "ottavaAlta")
            xa = run[0].x + run[0].shift
            xb = run[-1].x + run[-1].shift + run[-1].head_w
            if (
                _vrv()
            ):  # Verovio: "8" (or "15") right-aligned on the first head's centre, dashed line, 1-space hook
                name = "ottava" if abs(o) == 1 else "quindicesima"
                g = box(name)
                gx = xa + run[0].head_w / 2 - g.width
                lw = 18 / vrv.VU
                # the sign and its line clear the ink of the whole span (user, phase 14: the dashed line never
                # crosses a note; Verovio measures under the "8" only)
                x1 = max(xb, gx + g.width)
                if o > 0:
                    gy = _ink_edge(pen, staff, gx, x1, True) - 0.5  # bottomMarginOctave
                    ly, hook = gy - g.top + lw / 2, 1.0
                else:
                    gy = _ink_edge(pen, staff, gx, x1, False) + 0.5 + g.top
                    ly, hook = gy - lw / 2, -1.0
                pen.g(staff, name, gx, gy, cls="ottava")
                x0 = gx + g.width + 19 / vrv.VU
                if xb > x0:
                    pen.l(staff, x0 - lw / 2, ly, xb, ly, lw, dash=(54 / vrv.VU, 54 / vrv.VU))
                    pen.l(staff, xb, ly + hook, xb, ly - (lw / 2 if hook > 0 else -lw / 2), lw)
                    pen.l(staff, xb - 0.5, ly, xb + lw / 2, ly, lw)
                i = j + 1
                continue
            if o > 0:
                tops = [y_of(max(h.pos for h in c.heads)) for c in run] + [
                    c.stem_end for c in run if c.stem_end is not None and c.stem > 0 and not c.cross
                ]
                tops += [c.ink_top + 0.4 for c in run if c.ink_top is not None]
                y = min(tops + [-0.5]) - 1.2
                hook = 0.8
            else:
                bots = [y_of(min(h.pos for h in c.heads)) for c in run] + [
                    c.stem_end for c in run if c.stem_end is not None and c.stem < 0 and not c.cross
                ]
                bots += [c.ink_bot + 0.6 for c in run if c.ink_bot is not None]
                y = max(bots + [4.5]) + 2.0
                hook = -0.8
            pen.g(staff, name, xa, y, 0.8)
            start = xa + box(name).width * 0.8 + 0.3
            if xb > start + 0.5:
                pen.l(staff, start, y - 0.5, xb, y - 0.5, 0.12, dash=(0.6, 0.4))
                pen.l(staff, xb, y - 0.5, xb, y - 0.5 + hook, 0.12)
            i = j + 1


# ------------------------------------------------------------------ main


OTTAVA_TOP = 15  # sounding treble step that starts an 8va run (F6: 51 % under 8va in the corpus)
OTTAVA_FLOOR = 6  # a run stays under 8va while its lowest note is at or above D5


def auto_ottava(sheet: Sheet) -> Sheet:
    """Right-hand treble runs that reach F6 or higher and stay at or above D5 are written an octave
    lower under 8va (measured: 51 % of treble notes at F6 are under 8va, 85 % at A6, 97 % at C7)."""
    if any(
        n.ottava for n in sheet.notes if n.staff == 1
    ):  # left-hand marks do not stop it (phase 14)
        return sheet
    tl = _clef_timeline(sheet)
    notes = [replace(n) for n in sheet.notes]
    by_time: dict[Fraction, list[Note]] = defaultdict(list)
    for n in notes:
        if n.staff == 1 and n.time is not None:
            by_time[n.time].append(n)
    times = sorted(by_time)

    def spos(n):
        return 7 * n.octave + STEPS.index(n.step) - 30

    def treble(t):
        return _clef_at(tl, 1, t) == "G2"

    i = 0
    while i < len(times):
        j = i
        run = []
        while (
            j < len(times)
            and treble(times[j])
            and min(spos(n) for n in by_time[times[j]]) >= OTTAVA_FLOOR
        ):
            run.append(times[j])
            j += 1
        if run and max(spos(n) for t in run for n in by_time[t]) >= OTTAVA_TOP:
            for t in run:
                for n in by_time[t]:
                    n.ottava = 1
        i = max(j, i + 1)
    return replace(sheet, notes=notes)


def _metrics() -> None:
    """Notehead widths of the active font (``glyphs.set_font``)."""
    global HEAD_W, WHOLE_W
    HEAD_W = box("noteheadBlack").width
    WHOLE_W = box("noteheadWhole").width


def merge_unisons(sheet: Sheet) -> Sheet:
    """A copy without duplicate notes: the same pitch at the same time in the same staff (two voices sharing a note,
    e.g. a melody note written also as the start of its decoration, ``Gb5:8 Gb5:16``) is drawn once. The user (phase
    11): a duplicated notehead is never wanted; inside a beam the length of a note does not matter. Kept: the note
    inside the larger beam group, else the shorter figure; graces are left as they are."""
    size = Counter(n.beam for n in sheet.notes if n.beam is not None)
    best: dict = {}
    for i, n in enumerate(sheet.notes):
        if n.grace:
            continue
        key = (n.time, n.staff, n.midi)
        rank = (size.get(n.beam, 0), n.figure or 0)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, i)
    keep = {i for _, i in best.values()}
    if len(keep) + sum(1 for n in sheet.notes if n.grace) == len(sheet.notes):
        return sheet
    merged: dict[int, list[Note]] = defaultdict(list)  # kept index -> the notes it stands for
    for i, n in enumerate(sheet.notes):
        if not n.grace:
            merged[best[(n.time, n.staff, n.midi)][1]].append(n)
    notes = []
    for i, n in enumerate(sheet.notes):
        if n.grace or i not in keep:
            if n.grace:
                notes.append(n)
            continue
        group = merged[i]
        refs = [
            f"{m.frame}:{m.midi}"
            for m in sorted(group, key=lambda m: m.frame or 0)
            if m.frame is not None
        ]
        notes.append(replace(n, ref=" ".join(dict.fromkeys(refs))) if len(group) > 1 else n)
    return replace(sheet, notes=notes)


def engrave(sheet: Sheet, opts: Options | None = None) -> Engraving:
    opts = opts or Options()
    _metrics()
    if opts.merge_unisons:
        sheet = merge_unisons(sheet)
    if opts.auto_ottava:
        sheet = auto_ottava(sheet)
    model = opts.model or load()
    clearance = opts.clearance if opts.clearance is not None else model.clearance
    if not sheet.bars:
        raise ValueError("engrave needs a bars sheet (F1-bars)")
    chords, _ = build_chords(sheet, opts.voice_rests)
    _accidentals(sheet, chords)
    beams = _stems(chords)
    _rest_positions(chords)
    bars = build_bars(sheet, chords, model, clearance)
    tl = _clef_timeline(sheet)
    systems = []
    columns_out = []
    beams_out = []
    for si, (group, header, e) in enumerate(break_lines(sheet, bars, opts)):
        b0 = group[0].index
        show = (b0 == 0 and opts.first_meter) or (
            b0 > 0 and sheet.bars[b0].meter != sheet.bars[b0 - 1].meter
        )
        meter = sheet.bars[b0].meter if show else None
        sysm = System(group, opts.width, header)
        pen = Pen()
        clefs = {s: _clef_at(tl, s, sheet.bars[b0].start) for s in (1, 2)}
        align = opts.align or {}
        _draw_header(pen, sheet, b0, clefs, meter, align)
        # x positions
        x = header
        barlines = []
        for k, bl in enumerate(group):
            bl.x0 = x
            lead = _first_lead(bl) if k == 0 else bl.lead
            if k > 0 and bl.start_items:
                xi = x + 0.8
                if bl.key_change:
                    for staff in (1, 2):
                        _draw_key(
                            pen,
                            staff,
                            _clef_at(tl, staff, bl.start),
                            sheet.bars[bl.index].key,
                            xi,
                            align.get("keys", {}).get(bl.index),
                        )
                    xi += max(_key_sig_width(sheet.bars[bl.index].key), 0.5) + 0.6
                if bl.meter_change:
                    for staff in (1, 2):
                        _draw_meter(
                            pen,
                            staff,
                            sheet.bars[bl.index].meter,
                            align.get("meters", {}).get(bl.index, xi),
                        )
            x += lead
            for i, col in enumerate(bl.columns):
                col.x = x
                for c in col.chords:
                    c.x = x
                    if chord_id(c) in align.get("chords", {}):
                        c.x, c.shift = align["chords"][chord_id(c)], 0.0
                    c.grace_x = align.get("graces", {}).get(chord_id(c))
                if align.get("chords"):
                    col.x = min((c.x for c in col.chords if c.notes), default=x)
                    if _vrv():
                        for st in (1, 2):
                            _column_accidentals_vrv(
                                [c for c in col.chords if c.staff == st], aligned=True
                            )
                x += max(bl.nat[i] + e, bl.mins[i])
            if not bl.columns:
                x += max(bl.nat[0] + e, bl.mins[0])
            xa = align.get("bars", {}).get(bl.index)
            if xa is not None:
                x = xa - bl.trail
            if bl.trail_clefs:
                for s, c in bl.trail_clefs:
                    cx = align.get("trail_clefs", {}).get((bl.index, s), x + 0.1)
                    pen.g(
                        s,
                        "gClefChange" if c != "F4" else "fClefChange",
                        cx,
                        y_of(2 if c != "F4" else 6),
                    )
                x += bl.trail
            bl.x1 = x
            barlines.append(x)
        end_x = (
            x
            if (
                e == 0.0
                and group[-1].index == len(bars) - 1
                and not opts.justify_last
                and opts.breaks is None
            )
            else max(x, opts.width)
        )
        sysm.width = end_x
        # chords of this system
        sys_chords = [c for bl in group for col in bl.columns for c in col.chords]
        for bl in group:
            for r in bl.measure_rests:
                r.x = (
                    bl.x0 + (bl.lead if bl is not group[0] else _first_lead(bl)) + bl.x1
                ) / 2 - 0.6
                if bl is group[0]:
                    r.x = (bl.x0 + bl.x1) / 2 - 0.6
                r.x = align.get("chords", {}).get(chord_id(r), r.x)
                sys_chords.append(r)
        # clef changes inside bars
        for bl in group:
            for col in bl.columns:
                for s, c in col.clef_changes:
                    acc = max(
                        (ch.left - ch.shift for ch in col.chords if ch.staff == s), default=0.0
                    )
                    name = "gClefChange" if c != "F4" else "fClefChange"
                    cx = align.get("mid_clefs", {}).get(
                        (bl.index, col.time, s), col.x - acc - box(name).width - 0.15
                    )
                    pen.g(s, name, cx, y_of(2 if c != "F4" else 6))
        if _vrv():
            _vrv_dots(sys_chords)
        for c in sys_chords:
            _draw_chord(pen, c)
            if not c.beamed:
                _draw_unbeamed_stem(pen, c)
        if _vrv():
            _vrv_ledgers(pen, sys_chords)
        # beams (one-staff groups; cross-staff later)
        ids_here = {c.beam for c in sys_chords if c.beamed}
        centres = {}
        cross_groups = []
        bar_of = {bl.index: sheet.bars[bl.index] for bl in group}

        def beat_of(c: Chord):
            bar = bar_of.get(c.bar)
            if bar is None:
                return None
            unit = beat_unit(bar.meter)
            return (c.time - bar.start) % unit

        for bid in ids_here:
            members = [c for c in beams[bid] if c in sys_chords] if bid in beams else []
            members = [c for c in members if any(c is s for s in sys_chords)]
            if len(members) < 2:
                for c in members:
                    c.beamed = False
                    _extents(c)
                    _draw_unbeamed_stem(pen, c)
                continue
            if members[0].cross:
                cross_groups.append((bid, members))
                continue
            xc, yc = _draw_beam_group(
                pen,
                members,
                beat_of,
                [c for c in sys_chords if c.staff == members[0].staff and c.bar == members[0].bar],
            )
            centres[bid] = (xc, yc, members[0].stem, False)
            beams_out.append(
                {"id": bid, "system": si, "staves": [members[0].staff], "members": len(members)}
            )
        cross_ids = {bid for bid, _ in cross_groups}
        for (
            c
        ) in sys_chords:  # ornaments and fingers first: tuplet marks and 8va lines clear their ink
            if not c.cross:
                _ornaments(pen, c)
                _fingers(pen, c)
        _tuplet_marks(pen, [c for c in sys_chords if c.beam not in cross_ids], centres, 0.0)
        _ottavas(pen, sys_chords)
        # staff gap from the ink between the staves
        below = 4.0
        above = 0.0
        for p in pen.prims:
            lo, hi = _prim_yrange(p)
            if p.staff == 1:
                below = max(below, hi)
            elif p.staff == 2:
                above = min(above, lo)
        gap = max(opts.min_staff_gap, (below - 4.0) + (-above) + 2.0)
        for bid, members in cross_groups:
            need = _cross_need(members)
            gap = max(gap, need)
        sysm.gap = align.get("gap", gap)
        gap = sysm.gap
        for bid, members in cross_groups:
            xc, yc = _draw_cross_beam(pen, members, 4 + gap, beat_of)
            centres[bid] = (xc, yc, 1, True)
            beams_out.append({"id": bid, "system": si, "staves": [1, 2], "members": len(members)})
        for c in sys_chords:
            if c.cross:
                _ornaments(pen, c)
                _fingers(pen, c)
        _tuplet_marks(pen, [c for c in sys_chords if c.beam in cross_ids], centres, 4 + gap)
        # staff lines, barlines, brace, bar number
        vr = _vrv()
        for staff in (1, 2):
            for k in range(5):
                pen.l(
                    staff, 0.0, k * 1.0, end_x + (BAR_W / 2 if vr else 0.0), k * 1.0, STAFF_LINE_W
                )
        bass_bottom = 4 + gap + 4
        pen.l(0, BAR_W / 2 if vr else 0.0, 0.0, BAR_W / 2 if vr else 0.0, bass_bottom, BAR_W)
        for k, xb in enumerate(barlines):
            last_bar = group[k].index == len(bars) - 1
            if k == len(barlines) - 1:
                xb = end_x
            nxt = group[k + 1] if k + 1 < len(group) else None
            if nxt is not None and nxt.key_change and not vr:
                pen.l(0, xb - 0.5, 0.0, xb - 0.5, bass_bottom, BAR_W)
            if last_bar and opts.breaks is None and False:
                pen.l(0, xb - 0.6, 0.0, xb - 0.6, bass_bottom, BAR_W)
                pen.l(0, xb - 0.25, 0.0, xb - 0.25, bass_bottom, 0.5)
            else:
                pen.l(0, xb, 0.0, xb, bass_bottom, BAR_W)
        if vr:
            _vrv_brace(pen, bass_bottom)
        else:
            pen.prims.append(Prim("b", 0, (-1.4, 0.0, bass_bottom)))
        if opts.bar_numbers:
            label = sheet.bars[b0].label
            if label and label.isdigit() and label not in ("0", "1"):
                _draw_number(pen, 1, label, 0.2, -2.3, 0.7, center=False)
        sysm.prims = pen.prims
        ys = []
        for p in pen.prims:
            lo, hi = _prim_yrange(p)
            off = 4 + gap if p.staff == 2 else 0.0
            ys += [lo + off, hi + off]
        sysm.ymin, sysm.ymax = min(ys + [0.0]), max(ys + [bass_bottom])
        systems.append(sysm)
        # metrics: one row per column
        for bl in group:
            bar = sheet.bars[bl.index]
            for i, col in enumerate(bl.columns):
                nxt_t = bl.columns[i + 1].time if i + 1 < len(bl.columns) else bl.end
                columns_out.append(
                    {
                        "system": si,
                        "bar": bl.index,
                        "label": bar.label,
                        "time": col.time,
                        "rel_time": col.time - bl.start,
                        "x": col.x,
                        "ioi": nxt_t - col.time,
                        "staves": sorted({c.staff for c in col.chords if not c.rest}),
                        "rest_only": col.rest_only,
                        "accidental": col.accidental,
                        "beams": {c.staff: c.beam for c in col.chords if c.beamed},
                        "barline_left": bl.x0,
                        "barline_right": bl.x1,
                        "first_bar": bl is group[0],
                        "last_col": i + 1 == len(bl.columns),
                        "e": e,
                    }
                )
    margin = 3.0
    y = margin
    for sysm in systems:
        sysm.top = y - sysm.ymin
        y = sysm.top + sysm.ymax + opts.system_gap
    height = y - opts.system_gap + margin
    width = max(s.width for s in systems) + 2 * margin + 2.0
    return Engraving(systems, width, height, columns_out, beams_out, margin)


def _vrv_dots(chords: list[Chord]) -> None:
    """Dots by Verovio's rules: spaces from ``vrv.optimal_dot_locs`` (a dot of a lower voice goes down), x half a
    staff space after the rightmost head of the chord (after the flag of an up-stem chord), and the dots of two
    voices that meet at one time aligned on the rightmost (``AdjustDotsFunctor``)."""
    cols: dict[tuple[int, int, Fraction], list[Chord]] = defaultdict(list)
    for c in chords:
        if c.notes:
            cols[(c.bar, c.staff, c.time)].append(c)
    by_bar: dict[tuple[int, int], list[Chord]] = defaultdict(list)
    for c in chords:
        by_bar[(c.bar, c.staff)].append(c)
    r = vrv.HEAD_W / vrv.VU / 2
    for group in cols.values():
        dotted = [c for c in group if c.dots]
        if not dotted:
            continue
        for c in dotted:
            locs = [h.pos for h in c.heads]
            layers = min(2, _sounding_voices(c, by_bar[(c.bar, c.staff)]))
            other = next(
                ((sorted(h.pos for h in o.heads), o.stem > 0) for o in group if o.voice != c.voice),
                None,
            )
            c.dot_locs = vrv.optimal_dot_locs(locs, c.stem > 0, layers, other)
            right = max(_head_dx(c, h) for h in c.heads) + 2 * r
            if c.stem > 0 and c.figure >= 8 and not c.beamed:
                top = max(c.heads, key=lambda h: h.pos)
                if len(c.heads) > 1 and not top.side:
                    right += 0.8 * box("flag8thUp").width
            c.dot_x = c.x + c.shift + right + DOT_GAP
        # dots that would touch another voice's dotted note move to the rightmost dot column (AdjustDotsFunctor)
        for c in dotted:
            for o in dotted:
                if o is c:
                    continue
                ox0 = o.x + o.shift + min(_head_dx(o, h) for h in o.heads)
                ox1 = o.x + o.shift + max(_head_dx(o, h) for h in o.heads) + 2 * r
                near = any(
                    abs(y_of(p) - y_of(h.pos)) < 0.5 + 0.33 + DOT_R
                    for p in c.dot_locs
                    for h in o.heads
                )
                if ox0 - 0.17 < c.dot_x + DOT_R and ox1 + 0.17 > c.dot_x - DOT_R and near:
                    c.dot_x = max(c.dot_x, o.dot_x)


def _vrv_ledgers(pen: Pen, chords: list[Chord]) -> None:
    """Ledger lines of every note, per measure and staff, by Verovio's rule (``vrv.ledger_dashes``)."""
    k = vrv.VU
    groups: dict[tuple[int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for c in chords:
        if c.rest:
            continue
        w = round(c.head_w * k) if c.figure in (0, 1) else vrv.HEAD_W
        for h in c.heads:
            x = c.x + c.shift + _head_dx(c, h)
            sw = _small_w(c, h)  # a printed sheet: a small head's ledger lines fit it (review 3)
            if sw is not None:
                groups[(c.bar, c.staff)].append((round((x + _small_dx(c, h)) * k), round(sw * k), h.pos))
                continue
            groups[(c.bar, c.staff)].append((round(x * k), w, h.pos))
    for (_, staff), notes in groups.items():
        for (side, i), dashes in vrv.ledger_dashes(notes).items():
            y = y_of(10 + 2 * i) if side == "above" else y_of(-2 - 2 * i)
            for a, b in dashes:
                pen.l(staff, a / k, y, b / k, y, LEDGER_W)


def _vrv_brace(pen: Pen, bottom: float) -> None:
    """``View::DrawBrace`` (Verovio's default, not the font glyph): two filled Bézier halves, stroked 0.1."""
    pw = STEM_W
    x = -0.5 + pw
    y1, y2 = 0.0 + pw, bottom - pw
    ym = (y1 + y2) / 2
    dec = 0.25 + STEM_W
    for y0, s in ((y2, -1), (y1, 1)):  # lower half, upper half
        p1 = (x - 2.0, y0 + 3.0 * s)
        p2 = (x + 0.5, ym - 1.0 * s)
        p3 = (x - 1.0, ym)
        pen.z(
            0,
            [
                ("M", x, y0),
                ("C", *p1, *p2, *p3),
                ("C", p2[0] + dec, p2[1], p1[0] + dec, p1[1], x, y0),
            ],
            pw,
        )


def _cross_need(members: list[Chord], upper: int = 1, lower: int = 2) -> float:
    """Staff gap a cross-staff beam needs between ``upper`` and ``lower``: the upper staff's notes above, the lower
    staff's notes below, stems of at least 2.5 staff spaces on both sides of the beam."""
    rh = [_stem_tip_head(c) for c in members if c.staff == upper]
    lh = [_stem_tip_head(c) for c in members if c.staff == lower]
    if not rh or not lh:
        return 0.0
    levels = max(c.levels for c in members)
    thick = BEAM_T + BEAM_PITCH * (levels - 1)
    # bass_top + min(lh) - 2.5 - thick >= max(rh) + 2.5
    need_top = max(rh) + 2.5 + thick + 2.5 - min(lh)
    return max(0.0, need_top - 4.0)


set_style(STYLE["name"])
