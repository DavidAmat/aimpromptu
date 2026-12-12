"""The engine of the new sheet: an F1 frames sheet -> SVG, without compases (implementation 03, Phase 3).

The bars engine (:mod:`aitu_backend.sheet.engrave.layout`) needs compases for its voices, rests, accidentals,
spacing and line breaks. The new sheet has none (plan section 3.1), so this module lays it out again and reuses the
bars engine for the look of every element (noteheads, stems, flags, beams, grace notes, ornaments, 8va, ledger
lines, clefs, armaduras, the brace: Verovio's drawing rules and the Leipzig glyphs).

* **Columns.** One x per drawn column (``Note.frame``) for both hands: what sounds together is on one vertical line.
  A grace note is drawn before the next note of its hand, not at its own column. Notes ``covered`` by an ornament
  (``orn``) are not drawn. One hand has one voice: no rests, no voices, no compás lines, no meter, no bar numbers.
* **Frame marks** (implementation 04-3, Phase 2b) take the place of bar lines, so that the user can name a place of
  the sheet ("at frame 300"): every ``FRAME_MARK_EVERY`` frames (100, 200, ...) a grey dashed line across both staves
  and beyond them, at the x of that frame (the cursor's rule: between two columns by time), behind the notes, with
  the frame number on its top and the time of the frame above it (``01:09``, minutes and seconds; the bars engine's
  bar-number digits); the numbers of a line share one height, above the ink of the upper staff around any of them. The
  line may cross a note; the number never sits on one. ``Options.frame_numbers`` turns them off.
* **Spacing** (plan section 3.2). The gap after a column comes from the time to the next column in either hand,
  through the measured spacing model (``spacing_model.json``) with the reference figure as its negra: many short
  notes in one hand widen the stretch for both hands. When no hand starts a note for longer than a blanca, the time
  beyond the blanca keeps only ``Options.silence`` of the width it would add (empty time, also after a redonda).
  Figures are not durations and are not read by the spacing.
* **Accidentals**: the signs of :func:`aitu_backend.sheet.sheet.frames.printed_signs` (rule 1, every note outside
  the armadura every time; rule 7, the courtesy sign after a becuadro). An armadura change prints the cancelling
  becuadros and the new armadura before its column; a clef change prints a small clef before its column.
* **Lyrics** (implementation 03, Phase 8): each piece is drawn above the upper staff of the line that holds its first
  column, from the x of that column (between two drawn columns, by time, as the cursor), on one line of words per
  system just above the highest ink of the upper staff under the pieces; ``Lyric.lift`` raises a piece further.
  The text carries ``data-lyric`` (its place in the sheet's lyrics, by start), so a page can pick and light it.
* **The sheet's own settings** (Phase 8): ``Sheet.space_ms`` is the reference figure of the spacing when Transpose
  figures renamed the figures (the page keeps its widths), ``Sheet.line_space`` the space between lines.
* **A sheet read as printed** (implementation 08, Phase 2, spec section 5, items 1 to 4; the fields are never set on
  another sheet, which draws as before): the stem side of the print (``Note.stem``); the beam lines of each stem
  (``Note.beam_counts``: sub-grupos, short lines on the side the counts say, stems up and down around one beam, groups
  across the staves; ``layout._draw_printed_beam``, ``vrv.count_polygons``); a second stem on one head
  (``Note.stem2``: a chord of its own that draws no head, never merged, no ``data-note``); puntillos and one tuplet
  number per tuplet group (``layout._vrv_dots``, ``layout._tuplet_marks_vrv``; none on a group across the staves);
  doble sostenido and doble bemol. The pentagrama extra (``Sheet.extra_staff``, ``staff=3``; spec item 11): at its
  place, at ``EXTRA_SMALL`` of the size when small, on the hands' columns, only over the whole compases that hold its
  notes (``_stretches``, ``_extra_segments``, ``_draw_extra``). Below the hands' and not small it is a third
  pentagrama of the piano (implementation 08, Phase 3, review 2; ``_third``): drawn as the hands' staves are over every
  line, the bar lines, the brace and the start line reach it, and its beam groups may join the hands' (groups across
  two or three staves, each placed in the y of its upper staff). A second pentagrama extra (``Sheet.extra_staff2``,
  ``staff=4``; review 3: a fourth pentagrama) is drawn apart as the first one is: next to it when both stand on one
  side (an ossia of two pentagramas: the same stretches, bar lines through both, a start line and a brace; ``_pair``),
  else on its own side (``System.extra2_top``).
* **Line breaks** only where no beam group is cut; from the columns that fill a line to at least ``Options.fill``,
  the one after the longest pause (time between two columns). A line starts at a pause again when a change moved
  the lines before it, so a changed segment moves the rest of the sheet little (Phase 5 redraws one segment).

:func:`render_frames` draws a whole song or the systems of one segment, with the cursor map and note ids.
"""

from __future__ import annotations

import bisect
import math
import re
import threading
import time
from contextlib import contextmanager
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction

from aitu_backend.sheet.engrave import layout as L
from aitu_backend.sheet.engrave import vrv
from aitu_backend.sheet.engrave.glyphs import box
from aitu_backend.sheet.engrave.layout import Chord, Engraving, Head, Pen, System
from aitu_backend.sheet.engrave.lyric_text import text_width, wrap
from aitu_backend.sheet.engrave.spacing import SpacingModel, load
from aitu_backend.sheet.engrave.svg import to_svg
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as frames_mod
from aitu_backend.sheet.sheet.data import FRAME_MS, LYRIC_SIZE, ExtraStaff, Lyric, Note, Sheet

__all__ = [
    "Options",
    "Layout",
    "Rendered",
    "draw",
    "engrave_frames",
    "plan",
    "render_frames",
    "render_pages",
]

SIGN_ALTER = {"#": 1, "b": -1, "n": 0, "##": 2, "bb": -2}
KEY_PAD = (
    1.5  # staff spaces before an armadura change inside a line: it must not read as an accidental
)
KEY_AFTER = 1.0
LONG_GAP = 2.0  # reference negras (a blanca): time beyond it between two columns is empty time
LYRIC_BASE = (
    -2.0
)  # the highest baseline of a line of words: this far above the top staff line, in staff spaces
LYRIC_CLEAR = 0.8  # and at least this far above the ink of the upper staff under the pieces
LYRIC_LEADING = 1.2  # the distance between two lines of one piece, in its size
CLEF_PAD = 0.3  # staff spaces before a clef change inside a line
CLEF_AFTER = 0.6  # and between it and the notes it changes
DEFAULT_QUARTER_MS = 500.0
FRAME_MARK_EVERY = 100  # a frame mark on every frame that is a multiple of this (4 seconds of 40 ms frames)
FRAME_NUMBER_SCALE = 0.7  # the digits of a frame number, as the bars engine's bar numbers
FRAME_NUMBER_BASE = -2.4  # the lowest baseline of a frame number (above the top staff line)
FRAME_NUMBER_CLEAR = 0.8  # and at least this far above the ink of the upper staff around its line
FRAME_NUMBER_ROOM = 0.6  # a number this close to the one before it is left out (its line stays)
FRAME_TIME_GAP = 0.35  # the time of a mark stands this far above its frame number
FRAME_LINE_TOP = 0.35  # the dashed line starts this far under its number's baseline
FRAME_LINE_BELOW = 2.0  # and ends this far under the lower staff
FRAME_LINE_W = 0.09
FRAME_LINE_DASH = (0.45, 0.35)
# Bar lines (``Sheet.bar_lines``; implementation 08, Phase 2, spec 5.5), in staff spaces: the parts of each kind from
# left to right, the widths of a thin and a thick line, the room between two lines and between a line and the dots
# of a repetition, the radius of a dot, and the extra space on each side of a bar line.
BAR_PARTS = {
    "normal": ("thin",),
    "double": ("thin", "thin"),
    "final": ("thin", "thick"),
    "repeat-start": ("thick", "thin", "dots"),
    "repeat-end": ("dots", "thin", "thick"),
    "repeat-both": ("dots", "thin", "thick", "thin", "dots"),
}
BAR_THIN = L.BAR_W
BAR_THICK = 0.5
BAR_SEP = 0.35
BAR_DOT_SEP = 0.3
BAR_DOT_R = 0.2
BAR_PAD = 1.0
BAR_START = 0.5  # a repeat-start at the start of a line: this far after the header
# The space between groups of a printed sheet (spec 5.6): before a beam group that follows another note of its hand,
# and where the lines of a group break into sub-grupos.
GROUP_PAD = 0.4
SUBGROUP_PAD = 0.25
# The room of a column in a printed sheet depends on what is printed in it, not on time (implementation 08, Phase 5):
# the room after a note of a beam group, by figure, in staff spaces (compact: a small grupo gives a small drawing), and
# the extra room of each puntillo; a note of no group takes the spacing model's gap for its length.
BEAMED_ROOM = {8: 2.3, 16: 1.9, 32: 1.6, 64: 1.5, 128: 1.4}
BEAMED_DOT = 0.5
# A printed sheet (review 3, the user: a grupo of small notes takes the width it has in the print, about half): the
# room of a chord of small notes (``Chord.small``, ``sm``) is SMALL_ROOM of a normal note's (the prints measure 1.3
# to 1.4 staff spaces between the stems of small corcheas, against 2.3 for normal ones)
SMALL_ROOM = 0.6
SMALL_MIN = 1.2  # ... and at least this in a grupo (small fusas and semifusas: 1.2 in the prints, Schubert, Liszt)
SMALL_FREE = 1.7  # ... and this for a small note of no grupo (a cadenza of small negras: 1.7 in a Chopin polonaise)
PRINT_LEAD = 1.0  # a printed sheet: room added before the first column of a line (review 2: the prints of the dataset
# have about 2.4 staff spaces from the bar line or the armadura to the first head)
FACING_STEMS = 1.0  # a printed sheet: the least distance between a stem up and the stem down of the next column
SIGN_WHITE = 0.3  # a printed sheet: the least white between a note and the signs of the next column, any hand
GRACE_WHITE = 1.0  # a printed sheet: the least white between a note and the grace notes of the next column (review 2)
# A printed sheet (review 2, render-colisiones): the signs of a grupo with a chord whose signs stack, and of a chord with
# DENSE_SIGNS signs or more, are drawn at SIGN_SMALL of their size (the user: smaller signs rather than more space);
# the signs of the next note of a staff stand LEDGER_ROOM further from a head on ledger lines on their side of the
# staff (the ledger line goes past the head)
SIGN_SMALL = 0.7
DENSE_SIGNS = 3
STACK_STEPS = 6  # two signs whose heads are fewer staff steps apart stand in two columns
LEDGER_ROOM = 0.3
DENSE_WHITE = 0.6  # the white before small signs (a dense column: the user asked a little more space too)
HANG_SHIFT = 0.5  # a voice beside another voice with its stem on the same side: this many heads aside (D5)
# A printed sheet (review 3, the user: notes aligned in the print stay aligned, notes a little aside stay a little
# aside): a voice with its stem on the same side as another voice of its column, whose stem would run along that
# voice's head, keeps the column's x and gets a short stem (ending SHORT_STEM_CLEAR staff spaces before that head)
# when the heads are SHORT_STEM_GAP staff steps apart or more; two voices whose stems face each other's heads (a
# stem down from above, a stem up from below) stand CROSS_SHIFT heads apart (the stem-up voice right of the other)
# when one voice's heads stand around the other's, a whole head when every head of the stem-down voice is above.
SHORT_STEM_GAP = 5
SHORT_STEM_CLEAR = 0.75
CROSS_SHIFT = 0.35
# The octava line of the frames engine (spec 5.8; the user's brief of implementation 08): a stroke towards the notes
# a little before the first head of the run (or its sign or grace notes), a dashed line to a little after its last
# head, a stroke there, and the number above the line near its start (under it for 8vb and 15mb).
OCT_BEFORE = 0.6  # the start stroke, left of the first ink of the run
OCT_AFTER = 0.5  # the end stroke, right of the last head of the run
OCT_CLEAR = 0.9  # the line, this far from the ink under it (over it for 8vb)
OCT_OUT = 1.5  # and at least this far out of the staff
OCT_STROKE = 0.7  # the length of a stroke
OCT_W = 0.1  # the width of the line and the strokes
OCT_DASH = (0.45, 0.3)  # on, off: the off part is fitted so that the line ends on a dash
OCT_SCALE = 0.75  # the number, at this size of the glyph
OCT_NUM_X = 0.25  # the number starts this far right of the start stroke
OCT_NUM_GAP = 0.2  # and stands this far from the line
# The pentagrama extra (``Sheet.extra_staff``, its notes ``staff=3``; spec 5.11): its size when ``small``, the least
# space between its lines and the next pentagrama's and the least paper between their inks, the room between the
# bar line where a stretch starts and its clef, the gaps after its clef and before its notes (its own staff spaces), and
# (a sheet with no bar lines) how far its lines go on after its last column of a line.
EXTRA_SMALL = 0.7
EXTRA_MIN_GAP = 5.0
EXTRA_CLEAR = 1.5
EXTRA_CLEF_PAD = 0.5
EXTRA_HEAD_GAP = 0.6
EXTRA_HEAD_END = 1.0
EXTRA_END_PAD = 1.0


@dataclass
class Options:
    width: float = 130.0  # staff width in staff spaces
    model: SpacingModel | None = None
    clearance: float | None = None  # override model.clearance
    min_staff_gap: float = 6.0
    system_gap: float = 5.0
    justify_last: bool = False
    silence: float = (
        0.3  # share of its width that empty time keeps (time beyond a blanca between two columns)
    )
    fill: float = 0.8  # a line breaks at its longest pause once it is this full
    merge_unisons: bool = True
    quarter_ms: float | None = None  # the reference figure (default: the sheet's)
    key_line: bool = False  # a thin double line before an armadura change inside a line
    frame_numbers: bool = True  # the frame marks: dashed lines with their frame numbers (module notes)
    print_room: bool = True  # a printed sheet: the room of a column by what is printed in it (False: by time, as before)
    # the x of the print (implementation 08, 3B.4.6; staff spaces, any origin; None: off, the drawing of before):
    # ``place`` {column frame: x of its normal heads' left edge}, ``grace_place`` {(grace frame, staff): x of the
    # grace head's left edge}, ``bar_place`` {bar line frame: x where its ink starts} (:func:`_placed_gaps`)
    place: dict | None = None
    grace_place: dict | None = None
    bar_place: dict | None = None
    # with ``place``: {column frame: the least gap after that column that its glyphs need}, in place of the engine's own
    # horizontal estimate (a caller that checks the drawn ink for overlaps, as ``aitu_ocr.drawing`` does: a sign tucked
    # under the head before it in a run, as printed); bar lines, pads and octava strokes still add their room
    place_need: dict | None = None


@dataclass
class Column:
    frame: int
    chords: list[Chord]
    lefts: dict[int, float] = field(
        default_factory=dict
    )  # per staff, clef and armadura changes included
    rights: dict[int, float] = field(default_factory=dict)
    note_left: dict[int, float] = field(default_factory=dict)  # per staff: accidentals, grace notes
    # a printed sheet (review 3): per staff, the white left of small heads with stems up and nothing on their left
    blank: dict[int, float] = field(default_factory=dict)
    clef_changes: list[tuple[int, str]] = field(
        default_factory=list
    )  # (staff, clef) drawn before the column
    clef_in: dict[int, str] = field(
        default_factory=dict
    )  # per staff, the clef drawn before the column
    key_change: tuple[int, int] | None = None  # (old, new) armadura drawn before the column
    key_w: float = 0.0
    key_pad: float = KEY_PAD  # the room before an armadura change (after a bar line: the bar line's own)
    accidental: bool = False
    x: float = 0.0

    @property
    def ms(self) -> float:
        return self.frame * FRAME_MS

    @property
    def left(self) -> float:
        return max(self.lefts.values(), default=0.0)

    @property
    def right(self) -> float:
        return max(self.rights.values(), default=L.HEAD_W)


@dataclass
class Layout:
    """Everything before the drawing: the columns with their room, the gaps, the systems (column ranges)."""

    sheet: Sheet
    columns: list[Column]
    nat: list[float]  # natural gap after each column (the last column: to the end of the line)
    mins: list[float]  # the least gap the glyphs need
    ends: list[tuple[float, float]]  # (natural, least) room after a column that ends a line
    lines: list[tuple[int, int, float]]  # (first column, end column, justification e)
    beams: dict[int, list[Chord]]
    clefs_at: dict[int, list[tuple[int, str]]]  # staff -> [(frame, clef)]
    key_at: object
    opts: Options
    parts: dict | None = (
        None  # the lyrics parts of each line (lyric_parts), made when the first line is drawn
    )
    # bar lines (spec 5.5): the kind of the bar line before a column, and the one after the last column
    bar_at: dict[int, str] = field(default_factory=dict)
    end_bar: str | None = None
    # the pentagrama extra (spec 5.11): the beam groups of staff 3, and its stretches as column ranges [a, b) of
    # whole compases (None: a sheet with no bar lines, where each line draws it from its first to its last column)
    extra_beams: dict[int, list[Chord]] = field(default_factory=dict)
    stretches: list[tuple[int, int]] | None = None
    stretches2: list[tuple[int, int]] | None = None  # those of the second pentagrama extra (staff 4)
    # a printed sheet: the clef changes after the last chord of their hand, (staff, clef) by the column before which
    # they stand (len(columns): after the last column), at the end of the compás (:func:`_tail_clefs`; e5)
    tail_clefs: dict[int, list[tuple[int, str]]] = field(default_factory=dict)
    # a printed sheet: the room of the columns of silencios after a bar line, by the column before which the bar line
    # stands, and before the first column (:func:`_rest_room`; review 3)
    bar_shift: dict[int, float] = field(default_factory=dict)
    rest_lead: float = 0.0


# ------------------------------------------------------------------ the chords


def merge_unisons(sheet: Sheet) -> Sheet:
    """One notehead for one pitch in one column of one hand (the user's rule, research phase 11): the note of the
    larger beam group is kept, else the shorter figure. Grace notes, ``orn`` notes and second stems (``stem2``: not
    heads, they stand on the head that is kept) stay as they are.
    """
    size = Counter(n.beam for n in sheet.notes if n.beam is not None)
    best: dict[tuple, tuple] = {}
    for i, n in enumerate(sheet.notes):
        if n.grace or n.covered or n.stem2:
            continue
        k = (n.frame, n.staff, n.midi)
        rank = (size.get(n.beam, 0), n.figure or 0)
        if k not in best or rank > best[k][0]:
            best[k] = (rank, i)
    keep = {i for _, i in best.values()}
    drop = [
        i
        for i, n in enumerate(sheet.notes)
        if not (n.grace or n.covered or n.stem2) and i not in keep
    ]
    if not drop:
        return sheet
    dropped = set(drop)
    return replace(sheet, notes=[n for i, n in enumerate(sheet.notes) if i not in dropped])


def _extra_ref(n: Note) -> Note:
    """A head of the pentagrama extra with its own ``data-note``, ``"<frame>:<midi>:3"`` (implementation 08, Phase 5,
    decision 4; the second one ``":4"``): the frame stays the first number, and it never names a note of a hand at the
    same column and key."""
    if n.staff not in (3, _Y) or n.stem2 or n.frame is None or n.ref is not None:
        return n
    return replace(n, ref=f"{n.frame}:{n.midi}:{n.staff}")


def _staves(sheet: Sheet) -> tuple[int, ...]:
    """The staves the engine draws: the two hands, and the pentagrama extra (staff 3) when the sheet has one, and
    the second one (staff 4, review 3)."""
    if sheet.extra_staff is None:
        return (1, 2)
    return (1, 2, 3, _Y) if sheet.extra_staff2 is not None else (1, 2, 3)


def _extra_of(sheet: Sheet, staff: int = 3) -> ExtraStaff | None:
    """The pentagrama extra drawn on ``staff`` (3: ``Sheet.extra_staff``, 4: ``Sheet.extra_staff2``)."""
    return sheet.extra_staff2 if staff == _Y else sheet.extra_staff


def _first_clef(sheet: Sheet, staff: int) -> str:
    if staff in (3, _Y):  # a pentagrama extra: its own clef, else the clef of the hand it is an alternative of
        extra = _extra_of(sheet, staff)
        hand = extra.hand if extra is not None else 2
        return sheet.clefs.get(staff) or L.DEFAULT_CLEF.get(hand, "F4")
    return sheet.clefs.get(staff, L.DEFAULT_CLEF[staff])


def _extra_k(sheet: Sheet, staff: int = 3) -> float:
    """The size of a pentagrama extra: its staff space, in staff spaces of the hands' pentagramas."""
    extra = _extra_of(sheet, staff)
    return EXTRA_SMALL if extra is not None and extra.small else 1.0


def _extra_dx(k: float) -> float:
    """A smaller head of the pentagrama extra stands this far right of its column's x: the centres of the heads of a
    column are on one vertical line."""
    return L.HEAD_W * (1.0 - k) / 2


def _clef_timeline(sheet: Sheet) -> dict[int, list[tuple[int, str]]]:
    tl = {s: [(-(10**9), _first_clef(sheet, s))] for s in _staves(sheet)}
    for f, s, c in sorted(sheet.clef_changes, key=lambda c: c[0]):
        if s in tl:
            tl[s].append((int(f), c))
    return tl


def _clef_at(tl: dict[int, list[tuple[int, str]]], staff: int, frame: int) -> str:
    clef = tl[staff][0][1]
    for f, c in tl[staff]:
        if f <= frame:
            clef = c
        else:
            break
    return clef


def _chords(sheet: Sheet, signs: dict[int, str], tl) -> list[Chord]:
    """One chord per hand and drawn column; grace notes join the next chord of their hand (one slot per column), a
    grace note after a note (``Note.grace_after``) the chord before it.

    The octava of a column of one staff is that of its lowest note (``Chord.ottava``, on every voice of the column);
    every head of the column, and the grace notes drawn with its chord, stand where that octava puts them (written
    octave = sounding octave - the column's octava), so that each head reads right under the line its column has, or
    without one (implementation 08, Phase 2)."""
    out: list[Chord] = []
    cross = _cross_graces(sheet)
    crossed = {id(n) for notes, _, _ in cross.values() for n in notes}
    for staff in _staves(sheet):
        mains: dict[int, list[Note]] = defaultdict(list)
        graces: dict[int, list[Note]] = defaultdict(list)
        after: dict[int, list[Note]] = defaultdict(list)
        for n in sheet.notes:
            if n.staff != staff or n.covered or n.frame is None or id(n) in crossed:
                continue
            (after if n.grace and n.grace_after else graces if n.grace else mains)[n.frame].append(n)
        for g in sorted(after):  # no note before it in its hand: it goes with the next one, as a grace note
            if not any(f < g for f in mains):
                graces[g] += after.pop(g)
        last = max(mains, default=None)
        for g in sorted(graces):  # a grace note with no note after it is drawn as a note
            if last is None or g > last:
                mains[g] = graces.pop(g)
        order = sorted(mains)
        chords: dict[int, Chord] = {}
        for f in order:
            notes = sorted(mains[f], key=lambda n: n.midi)
            ottava = next((n.ottava for n in notes if not n.stem2), notes[0].ottava) or 0
            figs = Counter(n.figure or 4 for n in notes)
            fig = min(figs, key=lambda k: (-figs[k], k))
            beam = next((n.beam for n in notes if n.beam is not None), None) if fig >= 8 else None
            orn: set[str] = set()
            for n in notes:
                orn.update(n.ornaments)
            c = Chord(
                staff,
                0,
                0,
                Fraction(f),
                Fraction(1),
                fig,
                max((n.dots for n in notes if (n.figure or 4) == fig), default=0),
                _tuplet_of(notes),
                beam,
                _tgroup_of(notes),
                notes,
                clef=_clef_at(tl, staff, f),
                ornaments=orn,
                ottava=ottava,
                counts=_counts_of(notes),
                stem2=all(n.stem2 for n in notes),
                grace_slash=sheet.printed,
                small=all(n.print_small for n in notes),
                grace_figures=sheet.printed,  # each grace note with its own figure (e5)
            )
            # a second stem stands on its head: the head's place on the staff, no sign
            heads = {n.midi: n for n in notes if not n.stem2}
            c.heads = [
                (
                    Head(n, L.pos_of(heads.get(n.midi, n), c.clef, ottava))
                    if n.stem2
                    else _head(n, c.clef, signs, ottava)
                )
                for n in notes
            ]
            chords[f] = c
        for g in sorted(graces):
            target = next(f for f in order if f > g)
            c = chords[target]
            slot = sorted(graces[g], key=lambda n: n.midi)
            c.graces.append(slot)
            c.grace_heads.append([_head(n, _clef_at(tl, staff, g), signs, c.ottava) for n in slot])
            c.grace_frames = getattr(c, "grace_frames", []) + [g]
        for g in sorted(after):
            c = chords[max(f for f in order if f < g)]
            slot = sorted(after[g], key=lambda n: n.midi)
            c.graces_after.append(slot)
            # a printed sheet: an octava line that ends before them (review 2) does not move them
            ott = (lambda n: n.ottava) if sheet.printed else (lambda n: c.ottava)
            c.after_heads.append([_head(n, _clef_at(tl, staff, g), signs, ott(n)) for n in slot])
        out += chords.values()
    if cross:
        _attach_cross_graces(sheet, cross, out, signs, tl)
    out = [d for c in out for d in _voices(c, sheet.printed)]
    _hollow_stems(sheet, out)
    return out


def _cross_graces(sheet: Sheet) -> dict[int, tuple[list[Note], int, int]]:
    """A printed sheet (review 3, r3-adorno-dos-manos): the grupos of grace notes that go from one hand to the other
    (one ``Note.beam`` over notes of two or three of the hands' staves; Debussy: fusas de adorno that start in the
    mano izquierda and go on in the mano derecha, joined by one beam, before the main notes). Each is drawn as one
    grupo, in the order of the print, before the first column after it that has a note of any hand (its target),
    not split between the next notes of each hand. Returns beam -> (its notes, the target frame, the staff of the
    chord that carries them: the staff of its last grace note when that staff has a note at the target). A grupo
    with no note after it, or with a column of grace notes in two staves at once, keeps the old drawing."""
    if not sheet.printed:
        return {}
    hands = {s for s in _staves(sheet) if not _apart(s)}
    by_beam: dict[int, list[Note]] = defaultdict(list)
    for n in sheet.notes:
        if n.grace and n.beam is not None and n.staff in hands and not n.covered and n.frame is not None:
            by_beam[n.beam].append(n)
    mains: dict[int, set[int]] = defaultdict(set)
    for n in sheet.notes:
        if not n.grace and not n.covered and n.frame is not None and n.staff in hands:
            mains[n.frame].add(n.staff)
    out = {}
    for b, notes in by_beam.items():
        at: dict[int, set[int]] = defaultdict(set)
        for n in notes:
            at[n.frame].add(n.staff)
        # one staff per grace column (both hands at once, Chopin's grace notes in octaves: each hand before its note)
        if len({n.staff for n in notes}) < 2 or any(len(st) > 1 for st in at.values()):
            continue
        last = max(notes, key=lambda n: (n.frame, n.staff))
        target = min((f for f in mains if f > last.frame), default=None)
        if target is None:
            continue
        carrier = last.staff if last.staff in mains[target] else min(mains[target])
        out[b] = (notes, target, carrier)
    return out


def _attach_cross_graces(
    sheet: Sheet, cross: dict[int, tuple[list[Note], int, int]], chords: list[Chord], signs: dict[int, str], tl
) -> None:
    """The grace notes of each grupo across the hands (:func:`_cross_graces`) join the chord of its carrier staff at
    its target frame, one slot per frame and staff, in time order with the chord's own grace notes; each head keeps
    the clef of its own staff at its frame. The clef changes of a staff of the grupo that fall inside it (after its
    first grace note, at or before a grace note of that staff) stand before the first grace note at or after them
    (``Chord.grace_clefs``)."""
    at = {(c.staff, int(c.time)): c for c in chords}
    for b, (notes, target, carrier) in sorted(cross.items(), key=lambda t: min(n.frame for n in t[1][0])):
        c = at[(carrier, target)]
        frames = list(getattr(c, "grace_frames", []))
        slots = list(zip(frames, [s[0].staff if s else c.staff for s in c.graces], c.graces, c.grace_heads))
        cells: dict[tuple[int, int], list[Note]] = defaultdict(list)
        for n in notes:
            cells[(n.frame, n.staff)].append(n)
        for (g, st), ns in cells.items():
            slot = sorted(ns, key=lambda n: n.midi)
            ott = c.ottava if st == c.staff else (slot[0].ottava or 0)
            slots.append((g, st, slot, [_head(n, _clef_at(tl, st, g), signs, ott) for n in slot]))
        slots.sort(key=lambda t: (t[0], t[1]))
        c.graces = [t[2] for t in slots]
        c.grace_heads = [t[3] for t in slots]
        c.grace_frames = [t[0] for t in slots]
        c.grace_cross = c.grace_cross | {b}
    for (carrier, target), c in at.items():  # the clef changes, once every grupo has its slot
        if not c.grace_cross:
            continue
        clefs = []
        for b in sorted(c.grace_cross):
            notes = cross[b][0]
            staves = {n.staff for n in notes}
            first = min(n.frame for n in notes)
            for f, st, clef in sorted(sheet.clef_changes, key=lambda t: t[0]):
                if st not in staves or not first < f <= max(n.frame for n in notes if n.staff == st):
                    continue
                i = next(i for i, g in enumerate(c.grace_frames) if g >= f)
                name = "gClefChange" if clef != "F4" else "fClefChange"
                clefs.append((i, st, name, box(name).width + 2 * L.GRACE_CLEF_PAD, f))
        c.grace_clefs = tuple(clefs)


def _run_clefs(chords: list[Chord]) -> set[tuple[int, int]]:
    """The clef changes (frame, staff) drawn among grace notes across the hands (``Chord.grace_clefs``)."""
    return {(g[4], g[1]) for c in chords for g in c.grace_clefs}


def _cross_staves(col: "Column") -> set[int]:
    """The staves of the grace notes across the hands that a column carries."""
    return {n.staff for c in col.chords if c.grace_cross for slot in c.graces for n in slot}


def _voices(c: Chord, printed: bool = False) -> list[Chord]:
    """A chord of a hand and column as one chord per voice (``frames.voices_of``, the user's rule of 2026-11-06;
    implementation 07, Phase 5, fix 5): the highest voice has its stems up, the others down, each follows its own
    beam group. The grace notes go with the first voice. The voices of a column know each other (``column``), so their
    signs are placed together. The second stems of a column (``Note.stem2``) are voices of their own, after the
    voices of the heads. In a printed sheet, notes with another stem side or other puntillos are voices too
    (``voices_of(printed=True)``). Every voice keeps the octava of its column (``Chord.ottava``, :func:`_chords`)."""
    heads = [n for n in c.notes if not n.stem2]
    stems2 = [n for n in c.notes if n.stem2]
    parts = frames_mod.voices_of(heads, printed=printed) + (
        frames_mod.voices_of(stems2, printed=printed) if stems2 else []
    )
    if printed and stems2:
        parts = _shared_stems(parts)
    if len(parts) == 1:
        return [c]
    out = []
    for v, notes in enumerate(parts):
        mine = {id(n) for n in notes}
        out.append(
            replace(
                c,
                voice=v,
                nvoices=len(parts),
                figure=notes[0].figure or 4,
                dots=max(n.dots for n in notes),
                tuplet=_tuplet_of(notes),
                beam=notes[0].beam,
                tgroup=_tgroup_of(notes),
                notes=notes,
                heads=[h for h in c.heads if id(h.note) in mine],
                ornaments={o for n in notes for o in n.ornaments},
                ottava=c.ottava,
                graces=c.graces if not v else [],
                grace_heads=c.grace_heads if not v else [],
                graces_after=c.graces_after if not v else [],
                after_heads=c.after_heads if not v else [],
                counts=_counts_of(notes),
                stem2=all(n.stem2 for n in notes),
                small=all(n.print_small for n in ([n for n in notes if not n.stem2] or notes)),
            )
        )
    out[0].grace_frames = getattr(c, "grace_frames", [])
    for d in out:
        d.column = out
    return out


def _hollow_stems(sheet: Sheet, chords: list[Chord]) -> None:
    """A chord where a hollow head stands beside black heads or on a beam group takes its stem, beam and flags from
    ``frames.stem_figures``; each hollow head keeps its shape on that stem (``layout._draw_chord``; the user's rule of
    2026-11-06, implementation 07, Phase 5, fix 6)."""
    figures = frames_mod.stem_figures(sheet.notes)
    if not figures:
        return
    for c in chords:
        fig = figures.get((c.staff, int(c.time)))
        own = [n.figure or 4 for n in c.notes if (n.figure or 4) > L.HOLLOW]
        if own and fig is not None:
            fig = own[0]
        if (
            fig is not None
            and len(own) < len(c.notes)
            and (own or any(n.beam is not None for n in c.notes))
        ):
            c.figure = fig
            beam = next((n.beam for n in c.notes if n.beam is not None), None)
            c.beam = beam if fig >= 8 else None


def _graces_before(col: "Column", staff: int, frame: int) -> bool:
    return any(
        g < frame for c in col.chords if c.staff == staff for g in getattr(c, "grace_frames", [])
    )


def _main_left(c: Chord) -> float:
    """The room a chord needs on its left without its grace notes."""
    bare = replace(c, graces=[], grace_heads=[])
    L._extents(bare)
    return bare.left


def _clef_w(clef: str) -> float:
    return box("gClefChange" if clef != "F4" else "fClefChange").width + CLEF_PAD + CLEF_AFTER


def _head(n: Note, clef: str, signs: dict[int, str], ottava: int | None = None) -> Head:
    """A head with its sign, placed by the octava of its column (``ottava``) when it is given."""
    s = signs.get(id(n))
    return Head(n, L.pos_of(n, clef, ottava), acc=SIGN_ALTER[s] if s else None)


def _tuplet_of(notes: list[Note]) -> str | None:
    return next((n.tuplet for n in notes if n.tuplet), None)


def _tgroup_of(notes: list[Note]) -> int | None:
    return next((n.tgroup for n in notes if n.tgroup is not None), None)


def _counts_of(notes: list[Note]) -> tuple[int, int] | None:
    return next((n.beam_counts for n in notes if n.beam_counts is not None), None)


# ------------------------------------------------------------------ a sheet read as printed: stems and beam lines


def _printed_stems(chords: list[Chord]) -> None:
    """The stem side of the print (``Note.stem``; implementation 08, Phase 2, spec section 5.1) over the engine's own
    (``layout._stems``), on every chord with a stem; heads a second apart take their sides again.
    """
    for c in chords:
        side = next((n.stem for n in c.notes if n.stem), None)
        if side and c.stem:
            c.stem = side
            L._sides(c.heads, side)


def _printed_group(members: list[Chord]) -> bool:
    """A beam group drawn by ``layout._draw_printed_beam``: it has beam lines of the print, or stems the engine's
    own beam does not draw (up and down in one staff; across the staves, other than right hand down and left hand
    up). Every other group, an old sheet's always, is drawn as before."""
    if any(c.counts is not None for c in members):
        return True
    if not any(n.stem for c in members for n in c.notes):
        return False
    if members[0].cross:
        top = min(c.staff for c in members)
        return any(c.stem != (-1 if c.staff == top else 1) for c in members)
    return len({c.stem for c in members}) > 1


def _outside(members: list[Chord]) -> bool:
    """A printed beam group across the staves with every stem on one side: its beam stands outside both staves."""
    sides = {c.stem for c in members}
    return _printed_group(members) and len(sides) == 1 and 0 not in sides


def _second_stems(chords: list[Chord]) -> None:
    """A chord of second stems (``Chord.stem2``) stands where its head is drawn (the head's voice shift and side), and
    a dot of a second stem is drawn by its head."""
    for c in chords:
        if not c.stem2:
            continue
        for o in getattr(c, "column", None) or []:
            h = next((h for h in o.heads if not o.stem2 and h.note.midi == c.notes[0].midi), None)
            if h is not None:
                c.shift = o.shift + L._head_dx(o, h)
                o.dots, c.dots = max(o.dots, c.dots), 0
                break


def _unit_of(n: Note) -> tuple:
    return (n.stem, n.beam, n.figure, n.dots, n.beam_counts)


def _shared_stems(parts: list[list[Note]]) -> list[list[Note]]:
    """A printed sheet (review 2, D2 of render-espaciado): a second stem (``Note.stem2``) and heads of its column with
    the same stem side, figure and beam lines are one unit of the print (``=D4,E4:8 up b2``): one stem from the
    second stem's head through the new heads. They are one voice; the second stem's note draws no head (its head is
    the other voice's), and the heads a second from it go to the other side of the stem."""
    out = [p for p in parts if not all(n.stem2 for n in p)]
    for p in parts:
        if not all(n.stem2 for n in p):
            continue
        mate = next(
            (q for q in out if not any(n.stem2 for n in q) and _unit_of(q[0]) == _unit_of(p[0]) and p[0].stem),
            None,
        )
        if mate is None:
            out.append(p)
        else:
            mate += p
    return out


def _same_side_shifts(cs: list[Chord]) -> None:
    """A printed sheet (review 2, D5 of render-espaciado): a note hanging in a grupo (no beam of its own) with its stem
    on the same side as the grupo's note of its column, and its head on the far side of that note's head (above it
    with stems down, below it with stems up), would run its stem along that note's head and share its stem: it stands
    half a head aside, on the side of its stem (left of a stem down, right of a stem up), with a stem of its own; a
    whole head when their heads are a second or less apart. Two voices with no grupo keep one x (the print joins their
    stems into one line). Review 3 (the user: aligned in the print, aligned in the drawing): a negra or longer whose
    heads are ``SHORT_STEM_GAP`` staff steps or more from that note's heads, with no head of a third voice a third or
    less from its own, keeps the column's x and gets a short stem that ends before that note's head (``stem_stop``)."""
    by_time: dict[Fraction, list[Chord]] = defaultdict(list)
    for c in cs:
        if c.notes and c.stem and c.figure >= 2:
            by_time[c.time].append(c)
    for group in by_time.values():
        for i, a in enumerate(group):
            for b in group[i + 1 :]:
                if a.stem != b.stem or a.shift or b.shift or (a.beam is None) == (b.beam is None):
                    continue
                move, other = (a, b) if a.beam is None else (b, a)
                if move.stem < 0:
                    far = min(h.pos for h in move.heads) > max(h.pos for h in other.heads)
                else:
                    far = max(h.pos for h in move.heads) < min(h.pos for h in other.heads)
                if not far:
                    continue
                gap = min(abs(h.pos - g.pos) for h in move.heads for g in other.heads)
                thirds = [g.pos for o in group if o is not move and o is not other for g in o.heads]
                crowd = any(abs(h.pos - p) <= 2 for h in move.heads for p in thirds)  # a third voice close by
                if gap >= SHORT_STEM_GAP and move.figure <= 4 and not crowd:  # aligned, a short stem (review 3)
                    if move.stem > 0:
                        move.stem_stop = L.y_of(min(g.pos for g in other.heads)) + SHORT_STEM_CLEAR
                    else:
                        move.stem_stop = L.y_of(max(g.pos for g in other.heads)) - SHORT_STEM_CLEAR
                    continue
                k = 1.0 if gap <= 1 else HANG_SHIFT
                move.shift = (k if move.stem > 0 else -k) * other.head_w


def _crossed_shifts(cs: list[Chord]) -> None:
    """A printed sheet (review 3): two voices of a column whose stems face each other's heads (the stem-down voice has
    a head above the lowest head of the stem-up voice) and no head a second or less from the other voice's heads.
    ``layout._voice_shifts`` moves the lower voice a whole head (two with a head beside the stem); the print keeps
    them close: the stem-up voice stands ``CROSS_SHIFT`` of a head right of the stem-down voice, which keeps the
    column's x, when one voice's heads stand around the other's (an octave around a note), and a whole head right
    of it, heads side by side, when every head of the stem-down voice is above the stem-up voice."""
    by_time: dict[Fraction, list[Chord]] = defaultdict(list)
    for c in cs:
        if c.notes and c.heads:
            by_time[c.time].append(c)
    for group in by_time.values():
        if len(group) != 2:
            continue
        up, dn = sorted(group, key=lambda c: -c.stem)
        if up.stem <= 0 or dn.stem >= 0 or min(h.pos for h in up.heads) > max(h.pos for h in dn.heads):
            continue
        if any(abs(h.pos - g.pos) <= 1 for h in up.heads for g in dn.heads):
            continue  # a second or a unison: side by side (``layout._voice_shifts``)
        apart = min(h.pos for h in dn.heads) > max(h.pos for h in up.heads)
        up.shift, dn.shift = (1.0 if apart else CROSS_SHIFT) * dn.head_w, 0.0


def _stacked(c: Chord) -> bool:
    """Two signs of a chord close enough in height to stand in two columns (a sign is about three staff spaces tall:
    heads less than a sixth apart)."""
    pos = sorted(h.pos for h in c.heads if h.acc is not None)
    return any(b - a < STACK_STEPS for a, b in zip(pos, pos[1:]))


def _sign_scales(chords: list[Chord], beams: dict[int, list[Chord]]) -> None:
    """A printed sheet (review 2): the signs of every chord of a grupo in which a chord's signs stand in two columns or
    more, and of a chord with ``DENSE_SIGNS`` signs or more, are small (``SIGN_SMALL``, ``Chord.sign_scale``). Signs in
    one column (an octave) keep their size."""
    for members in beams.values():
        if any(_stacked(c) for c in members):
            for c in members:
                c.sign_scale = SIGN_SMALL
    for c in chords:
        if sum(h.acc is not None for h in c.heads) >= DENSE_SIGNS:
            c.sign_scale = SIGN_SMALL
        if c.small and c.notes:  # review 3: the signs of small notes at the size of their heads, against them
            c.sign_scale = min(c.sign_scale, L.GRACE_SCALE)


def _small_signs(col: Column) -> bool:
    """A column with small signs (``_sign_scales``; the signs of small notes are small with their heads)."""
    return any(
        c.sign_scale < 1.0 and not c.small and any(h.acc is not None for h in c.heads) for c in col.chords
    )


def _ledger_room(col: Column, nxt: Column, staff: int) -> float:
    """``LEDGER_ROOM`` when a head of ``col`` on ``staff`` stands on ledger lines and a sign of the next column of that
    staff stands on the same side of the staff (a printed sheet; review 2)."""

    def sides(c: Chord, signed: bool) -> set[int]:
        return {
            1 if h.pos >= (9 if signed else 10) else -1
            for h in c.heads
            if (h.acc is not None or not signed) and (h.pos >= (9 if signed else 10) or h.pos <= (-1 if signed else -2))
        }

    mine = {s for c in col.chords if c.staff == staff and not c.stem2 for s in sides(c, False)}
    theirs = {s for c in nxt.chords if c.staff == staff and not c.stem2 for s in sides(c, True)}
    return LEDGER_ROOM if mine & theirs else 0.0


def _left_ink(col: Column, staff: int, notes_only: bool = False) -> float:
    """What a column has left of its x on ``staff``: its signs, grace notes, clef and armadura changes (``notes_only``:
    its signs and grace notes, ``Column.note_left``); less the white left of small heads with nothing before them
    (``Column.blank``; review 3)."""
    left = (col.note_left if notes_only else col.lefts).get(staff, 0.0)
    return left - col.blank.get(staff, 0.0) if left <= 1e-9 else left


def _staff_room(columns: list[Column], staves: tuple[int, ...], mins: list[float], clearance: float) -> None:
    """A printed sheet (review 2): the least gaps keep the ink of two notes of one staff apart also when columns of
    another staff stand between them (the signs of a note reached the heads of the note before it in its staff over a
    column of the other hand). The room missing goes into the gap before the later note."""
    for s in staves:
        ks = [k for k, col in enumerate(columns) if s in col.rights and s in col.note_left]
        for a, b in zip(ks, ks[1:]):
            if b - a < 2:
                continue
            need = columns[a].rights[s] + _left_ink(columns[b], s) + _ledger_room(columns[a], columns[b], s)
            need += clearance
            have = sum(mins[a:b])
            if have < need:
                mins[b - 1] += need - have


# ------------------------------------------------------------------ armadura changes


def _key_steps(fifths: int) -> list[str]:
    """The altered steps of an armadura, in the order they are printed."""
    if fifths > 0:
        return list(L.SHARP_ORDER[:fifths])
    return list(L.SHARP_ORDER[::-1][:-fifths]) if fifths < 0 else []


def _cancels(sheet: Sheet, new: int) -> bool:
    """An armadura change prints the cancelling becuadros, except in a printed sheet (spec 5.7: only the new
    armadura), where it prints them only when the new armadura has no sign (else nothing would show the change)."""
    return not sheet.printed or new == 0


def _cancelled(old: int, new: int, cancel: bool = True) -> list[str]:
    """The steps of the old armadura that the new one does not alter the same way: they print a becuadro."""
    if not cancel:
        return []
    keep = L.key_alters(new)
    sign = 1 if old > 0 else -1
    return [s for s in _key_steps(old) if keep[s] != sign]


def _key_change_width(old: int, new: int, cancel: bool = True, pad: float = KEY_PAD) -> float:
    nat = box("accidentalNatural").width + 0.2
    return len(_cancelled(old, new, cancel)) * nat + L._key_sig_width(new) + pad + KEY_AFTER


def _draw_key_change(
    pen: Pen, staff: int, clef: str, old: int, new: int, x: float, cancel: bool = True
) -> None:
    shift = -2 if clef == "F4" else 0
    old_pos = L.SHARP_POS if old > 0 else L.FLAT_POS
    steps = _key_steps(old)
    for s in _cancelled(old, new, cancel):
        pen.g(staff, "accidentalNatural", x, L.y_of(old_pos[steps.index(s)] + shift))
        x += box("accidentalNatural").width + 0.2
    L._draw_key(pen, staff, clef, new, x)


# ------------------------------------------------------------------ the plan: columns, gaps, lines


#: A printed sheet (review 2 of 08): its small notes (grace notes, ``sm``) at this size of a normal one, as the prints
#: of the dataset have them (0.53 to 0.65 measured); heads, signs, flags, stems and beam lines. Other sheets: the
#: style's own (``layout.GRACE_SCALE``, ``vrv.CUE``).
PRINT_CUE = 0.6
_SIZES = threading.RLock()  # the sizes are module values of layout and vrv: one sheet at a time sets and reads them
#: The staff drawn apart, in its own stretches and staff spaces (the pentagrama extra, spec 5.11): 3, or 0 (none)
#: while a sheet whose staff 3 is a third pentagrama of the piano (:func:`_third`) is planned or drawn.
_APART = 3
#: The second pentagrama extra (``Sheet.extra_staff2``, review 3: an ossia of two pentagramas, the fourth pentagrama
#: of the línea): always drawn apart, as the first one is.
_Y = 4


def _apart(staff: int) -> bool:
    """A staff drawn apart, in its own stretches and staff spaces (a pentagrama extra)."""
    return staff == _APART or staff == _Y


def _third(sheet: Sheet) -> bool:
    """Staff 3 is a third pentagrama of the piano (implementation 08, review 2: three pentagramas of one size, all
    played): a printed sheet whose pentagrama extra is below the hands' and not small. It is drawn over every line at
    the hands' size, as they are, and its beam groups may join theirs (groups across two or three staves)."""
    x = sheet.extra_staff
    return bool(sheet.printed) and x is not None and not x.small and x.place == "below"


@contextmanager
def _sizes(sheet: Sheet):
    """The sizes of the small notes while a sheet is planned or drawn (a printed sheet: ``PRINT_CUE``, and líneas
    gruesas clear of the heads, ``layout.CLEAR_HEADS``), and the staff drawn apart (``_APART``)."""
    global _APART
    with _SIZES:
        apart = _APART
        _APART = 0 if _third(sheet) else 3
        try:
            if not sheet.printed:
                yield
                return
            saved = L.GRACE_SCALE, vrv.CUE, L.CLEAR_HEADS
            L.GRACE_SCALE = vrv.CUE = PRINT_CUE
            L.CLEAR_HEADS = True  # the líneas gruesas clear every head (review 3, r3-lineas-gruesas)
            try:
                yield
            finally:
                L.GRACE_SCALE, vrv.CUE, L.CLEAR_HEADS = saved
        finally:
            _APART = apart


def plan(sheet: Sheet, opts: Options | None = None) -> Layout:
    """The columns of a frames sheet with their room, the natural and least gaps, and the line breaks."""
    with _sizes(sheet):
        return _plan(sheet, opts)


def _plan(sheet: Sheet, opts: Options | None = None) -> Layout:
    opts = opts or Options()
    L._metrics()
    if sheet.bars:
        raise ValueError("engrave_frames draws a frames sheet (no compases)")
    if opts.merge_unisons:
        sheet = merge_unisons(sheet)
    if sheet.extra_staff is not None:  # a head of the pentagrama extra is "<frame>:<midi>:3" (08, Phase 5)
        sheet = replace(sheet, notes=[_extra_ref(n) for n in sheet.notes])
    model = opts.model or load()
    clearance = opts.clearance if opts.clearance is not None else model.clearance
    quarter = opts.quarter_ms or sheet.space_ms or sheet.quarter_ms or DEFAULT_QUARTER_MS
    signs = frames_mod.printed_signs(sheet)
    tl = _clef_timeline(sheet)
    key_at = frames_mod.key_at(sheet)
    chords = _chords(sheet, signs, tl)
    staves = _staves(sheet)
    third = _third(sheet)
    by_staff: dict[tuple[int, int], list[Chord]] = {(0, s): [] for s in ((1, 2, 3) if third else (1, 2))}
    # the pentagrama extra (spec 5.11) has beam groups of its own, never joined to the hands' groups (a third
    # pentagrama of the piano: one of the hands' staves)
    extra_by: dict[tuple[int, int], list[Chord]] = {(0, 3): []}
    if sheet.extra_staff2 is not None:  # the second pentagrama extra (review 3): groups of its own too
        extra_by[(0, _Y)] = []
    for c in chords:
        (extra_by if _apart(c.staff) else by_staff)[(0, c.staff)].append(c)
    for cs in [*by_staff.values(), *extra_by.values()]:
        cs.sort(key=lambda c: c.time)
    beams = L._stems(by_staff)
    extra_by = {k: cs for k, cs in extra_by.items() if cs}
    extra_beams = L._stems(extra_by) if extra_by else {}
    _printed_stems(chords)
    if sheet.printed:
        _sign_scales(chords, {**beams, **extra_beams})
    for cs in [*by_staff.values(), *extra_by.values()]:
        if cs:  # a second between two voices of a column: the heads stand side by side
            L._voice_shifts([c for c in cs if not c.stem2])
            if sheet.printed:
                _crossed_shifts([c for c in cs if not c.stem2])
                _same_side_shifts([c for c in cs if not c.stem2])
    _second_stems(chords)
    for c in chords:
        L._extents(c)
    for column in {id(c.column): c.column for c in chords if getattr(c, "column", None)}.values():
        L._column_accidentals_vrv(column)  # the signs of the voices of a column are placed together
    if opts.place is not None and opts.grace_place:
        _grace_targets(chords, opts.place, opts.grace_place)
    cols_of: dict[int, list[Chord]] = defaultdict(list)
    for c in chords:
        cols_of[int(c.time)].append(c)
    # the pentagrama extra is drawn in its own staff spaces: its room, in the hands' staff spaces, from its column's x
    ks = {s: _extra_k(sheet, s) for s in (3, _Y)}
    columns = []
    for f in sorted(cols_of):
        col = Column(f, cols_of[f])
        for c in col.chords:
            if c.staff in (3, _Y):
                kk = ks[c.staff]
                left, right = (c.left - c.shift) * kk - _extra_dx(kk), (c.right + c.shift) * kk + _extra_dx(kk)
            else:
                left, right = c.left - c.shift, c.right + c.shift
                if sheet.printed and c.small and c.notes and not c.stem2 and c.stem < 0 and not c.dots:
                    # review 3: a small head stands against its stem, at the size of a grace note; the rest of a
                    # normal head's place is white (right of it with a stem down, left of it with a stem up)
                    right -= (1 - L.GRACE_SCALE) * L.HEAD_W
            col.note_left[c.staff] = max(col.note_left.get(c.staff, 0.0), left)
            col.rights[c.staff] = max(col.rights.get(c.staff, 0.0), right)
        if sheet.printed:
            for st in {c.staff for c in col.chords if c.staff not in (3, _Y)}:
                mine = [c for c in col.chords if c.staff == st and not c.stem2]
                if mine and all(c.small and c.notes and c.stem > 0 and c.left <= 1e-9 and not c.shift for c in mine):
                    col.blank[st] = (1 - L.GRACE_SCALE) * L.HEAD_W
        # grace notes across the hands (review 3): they stand left of the column on each staff they touch
        for c in col.chords:
            if c.grace_cross and c.graces:
                for st in _cross_staves(col) - {c.staff}:
                    col.note_left[st] = max(col.note_left.get(st, 0.0), c.left - c.shift)
        col.accidental = any(h.acc is not None for c in col.chords for h in c.heads)
        columns.append(col)
    frames = [col.frame for col in columns]
    # clef changes: before the first column of that hand at or after the change; when grace notes of that column
    # sound before the change, the clef goes between them and their note (they keep the clef they sound in)
    placed: dict[tuple[int, int], tuple[list[str], list[str]]] = (
        {}
    )  # (column, staff) -> (before, inner)
    tail: list[tuple[int, int, str]] = []  # a printed sheet: changes with no later chord of their hand (e5)
    # a change among grace notes across the hands (review 3) is drawn among them (``Chord.grace_clefs``); here it
    # only gives the clef in force after them
    run_clefs = _run_clefs(chords)
    runs: dict[tuple[int, int], list[str]] = {}
    for f, s, clef in sorted(sheet.clef_changes, key=lambda c: c[0]):
        k = next(
            (k for k, col in enumerate(columns) if col.frame >= f and s in col.note_left), None
        )
        if k is not None and (f, s) in run_clefs:
            runs.setdefault((k, s), []).append(clef)
            continue
        if k is None and sheet.printed and not _apart(s):
            tail.append((f, s, clef))
        if k is None or (k == 0 and not _graces_before(columns[0], s, f)):
            continue
        placed.setdefault((k, s), ([], []))[1 if _graces_before(columns[k], s, f) else 0].append(
            clef
        )
    # What the reader sees: changes that fall where that hand plays nothing meet before its next chord, and only the
    # last of them is drawn; a change that gives back the clef in force is not drawn (two clefs on one spot, a bass
    # and a treble, was the user's report on 7 Years). The clef before each column is kept for the line starts.
    now = (
        {
            s: next(
                (c.clef for c in columns[0].chords if c.staff == s),
                _first_clef(sheet, s),
            )
            for s in staves
        }
        if columns
        else {}
    )
    if columns:  # grace notes across the hands at the start: the clef of each staff is the one of its first grace note
        for c in columns[0].chords:
            if c.grace_cross and c.graces:
                for s in _cross_staves(columns[0]):
                    g = min(f for f, slot in zip(c.grace_frames, c.graces) if slot and slot[0].staff == s)
                    now[s] = _clef_at(tl, s, g)
    for k, col in enumerate(columns):
        col.clef_in = dict(now)
        for s in staves:
            before, inner = placed.get((k, s), ([], []))
            if before and before[-1] != now[s]:
                col.clef_changes.append((s, before[-1]))
            if before:
                now[s] = before[-1]
            if runs.get((k, s)):
                now[s] = runs[(k, s)][-1]
            if inner and inner[-1] != now[s]:
                chord = next(c for c in col.chords if c.staff == s)
                chord.inner_clef = inner[-1]
                chord.main_left = _main_left(chord)
                chord.left += 0.3
                col.clef_changes.append((s, inner[-1]))
            if inner:
                now[s] = inner[-1]
    # bar lines (spec 5.5): before the first column at or after their frame
    bar_at, end_bar = _bar_places(sheet, columns)
    tail_clefs = _tail_clefs(columns, tail, now) if tail else {}
    for t, changes in tail_clefs.items():  # a line that starts after it has that clef in its header
        for col in columns[t:]:
            col.clef_in.update(changes)
    # armadura changes: before the first column at or after the change (after its bar line, with no more room)
    for f, k in sorted(sheet.key_changes):
        target = next((col for col in columns if col.frame >= f), None)
        old = key_at(f - 1)
        if target is not None and target is not columns[0] and k != old:
            target.key_change = (old, k)
            if columns.index(target) in bar_at:
                target.key_pad = 0.0
            target.key_w = _key_change_width(old, k, _cancels(sheet, k), target.key_pad)
    # the pentagrama extra (spec 5.11): its stretches of whole compases; one that starts after a bar line has room for
    # its clef and armadura between the bar line and its notes
    stretches = (
        _stretches(columns, bar_at, _pair(sheet) or (3,))
        if sheet.extra_staff is not None and sheet.bar_lines and not third
        else None
    )
    # the second pentagrama extra (review 3): the stretches of the first one when the two stand on one side (an ossia
    # of two pentagramas, drawn together), else its own
    stretches2 = None
    if sheet.extra_staff2 is not None and sheet.bar_lines:
        stretches2 = stretches if _pair(sheet) and stretches is not None else _stretches(columns, bar_at, (_Y,))
    starts = {
        3: {a for a, _ in stretches or [] if a in bar_at},
        _Y: {a for a, _ in stretches2 or [] if a in bar_at},
    }
    for idx, col in enumerate(columns):
        note_left = max(col.note_left.values(), default=0.0)
        for s in staves:
            base = col.note_left.get(s, 0.0)
            if col.key_change:
                base = note_left + col.key_w
            # every clef change of the hand at this column: two when a grace note sounds in one clef and its
            # note in another (one before the grace notes, one between them and their note)
            if s in (3, _Y):
                kk = ks[s]
                base += sum(_clef_w(c) for st, c in col.clef_changes if st == s) * kk
                if idx in starts[s]:
                    head = _extra_head(col, tl, key_at, s)[2] * kk
                    base += max(0.0, EXTRA_CLEF_PAD + head - BAR_PAD)
            else:
                base += sum(_clef_w(c) for st, c in col.clef_changes if st == s)
            if base or s in col.note_left:
                col.lefts[s] = base
    # in a printed sheet, the space between groups (spec 5.6)
    pads = _group_pads(columns, beams, extra_beams) if sheet.printed else {}
    by_print = sheet.printed and opts.print_room
    # the gaps: the time to the next column in either hand (figures are not read); a long gap is shortened
    nat, mins, ends = [], [], []
    for i, col in enumerate(columns):
        nxt = columns[i + 1] if i + 1 < len(columns) else None
        if by_print:
            g = _printed_room(col, model, opts.silence)
        else:
            g = _gap(model, ((nxt.ms - col.ms) if nxt else quarter) / quarter, opts.silence)
        ends.append((model.to_barline * g + L.HEAD_W / 2, col.right + 0.6))
        closing = bar_at.get(i + 1) if nxt is not None else end_bar
        if closing:  # a bar line at the end of a line stands at its end, after the column
            w = _bar_width(_line_end_kind(closing))
            ends[-1] = (ends[-1][0] + w, col.right + BAR_PAD + w)
        if nxt is not None:
            if by_print:  # only a hand that plays in both columns needs room between them
                need = max(
                    (
                        col.rights[s] + _left_ink(nxt, s) + _ledger_room(col, nxt, s)
                        for s in staves
                        if s in col.rights and s in nxt.note_left
                    ),
                    default=0.0,
                )
                floor = L.HEAD_W if need else L.HEAD_W / 2
                if sheet.printed and all(
                    c.small for k in (col, nxt) for c in k.chords if c.notes and not c.stem2
                ):  # small notes only (review 3): the floor of small heads
                    floor *= L.GRACE_SCALE
                if _facing_stems(col, nxt):  # a stem up, then a stem down: two stems, not one (review 2)
                    floor = max(floor, L.HEAD_W + FACING_STEMS - clearance)
            else:
                need = max(col.rights.get(s, 0.0) + nxt.lefts.get(s, 0.0) for s in staves)
                floor = L.HEAD_W
            nat.append(g + (model.accidental if nxt.accidental else 0.0))
            if opts.place is not None and opts.place_need and col.frame in opts.place_need:
                mins.append(opts.place_need[col.frame])
            else:
                mins.append(max(need, floor) + clearance)
            if closing:  # the bar line and a little space on each side of it
                w = _bar_width(closing) + 2 * BAR_PAD
                nat[-1] += w
                mins[-1] = max(
                    mins[-1], max(col.rights.values(), default=0.0) + w + nxt.left
                )
            elif pads.get(i + 1):
                nat[-1] += pads[i + 1]
                mins[-1] += pads[i + 1]
        else:
            nat.append(ends[-1][0])
            mins.append(ends[-1][1])
    # grace notes after a note (spec 5.9) stand at its end, before the next column of its hand or the bar line
    # before it: room for them in the gap before that column (or after the last column)
    for k, col in enumerate(columns):
        for c in col.chords:
            if not c.after_heads or by_print:  # a printed sheet: their room is a span (:func:`_after_room`)
                continue
            t = _after_target(columns, bar_at, k, c.staff)
            room = c.after_w + 2 * L.GRACE_GAP
            if t is None:
                ends[-1] = (ends[-1][0] + room, ends[-1][1] + room)
                nat[-1], mins[-1] = ends[-1]
            else:
                mins[t - 1] += room
                nat[t - 1] = max(nat[t - 1], mins[t - 1])
    # a printed sheet: room for the clef changes at the end of a compás, before its bar line (e5)
    for t, changes in tail_clefs.items():
        room = max(sum(_clef_w(c) for s, c in changes if s == st) for st, _ in changes)
        ends[t - 1] = (ends[t - 1][0] + room, ends[t - 1][1] + room)
        if t == len(columns):
            nat[-1], mins[-1] = ends[-1]
        else:
            mins[t - 1] += room
            nat[t - 1] = max(nat[t - 1], mins[t - 1])
    # the strokes of an octava line need room beside the run: before its first column and after its last (spec 5.8)
    for staff in staves:
        seq = _octava_seq(columns, staff)
        for n, (k, o, _) in enumerate(seq):
            if o and n and seq[n - 1][1] != o and k:
                mins[k - 1] += OCT_BEFORE
            if o and n + 1 < len(seq) and seq[n + 1][1] != o:
                mins[k] += OCT_AFTER
    if by_print:
        _staff_room(columns, staves, mins, clearance)
        nat = _printed_gaps(columns, mins, nat, pads, bar_at, model, opts.silence, quarter)
        _after_room(columns, bar_at, tail_clefs, nat, mins, ends)
    bar_shift, rest_lead = (
        _rest_room(sheet, columns, nat, ends, pads, bar_at, end_bar, model, opts.silence, quarter)
        if by_print and sheet.rests
        else ({}, 0.0)
    )
    lay = Layout(sheet, columns, nat, mins, ends, [], beams, tl, key_at, opts, None, bar_at, end_bar)
    lay.extra_beams, lay.stretches, lay.stretches2 = extra_beams, stretches, stretches2
    lay.bar_shift, lay.rest_lead = bar_shift, rest_lead
    lay.tail_clefs = tail_clefs
    if opts.place is not None:
        _placed_gaps(lay)
    lay.lines = _break_lines(lay, frames)
    return lay


def _grace_targets(chords: list[Chord], place: dict, grace_place: dict) -> None:
    """``Options.grace_place``: the printed x of each grace slot relative to the printed x of its chord's column
    (``Chord.grace_target``), and the room it adds left of the chord."""
    for c in chords:
        frames_g = list(getattr(c, "grace_frames", []) or [])
        if not c.grace_heads or c.grace_clefs or _apart(c.staff) or not (len(frames_g) == len(c.graces) == len(c.grace_heads)):
            continue
        main = place.get(int(c.time))
        if main is None:
            continue
        tg = tuple(
            grace_place[(g, slot[0].staff)] - main if slot and (g, slot[0].staff) in grace_place else None
            for g, slot in zip(frames_g, c.graces)
        )
        if any(v is not None for v in tg):
            c.grace_target = tg
            c.left += L.grace_extra(c)


def _placed_gaps(lay: Layout) -> None:
    """``Options.place`` (implementation 08, 3B.4.6: the drawing of a print keeps its horizontal proportions): the
    columns as near to their printed x as the least gaps let them (:func:`layout.fit_places`; a column with no x
    keeps today's gap to the one before), the bar lines of ``Options.bar_place`` moved left towards their printed x
    (never into the ink of the column before), the line's end at the printed x of its closing bar line."""
    opts, cols = lay.opts, lay.columns
    n = len(cols)
    t = [opts.place.get(col.frame) for col in cols]
    known = [i for i, v in enumerate(t) if v is not None]
    if n < 2 or not known:
        return
    w = [1.0 if v is not None else 1e-3 for v in t]
    for i in range(known[0] - 1, -1, -1):
        t[i] = t[i + 1] - max(lay.nat[i], lay.mins[i])
    for i in range(known[0] + 1, n):
        if t[i] is None:
            t[i] = t[i - 1] + max(lay.nat[i - 1], lay.mins[i - 1])
    x = L.fit_places(t, w, lay.mins[: n - 1])
    for i in range(n - 1):
        lay.nat[i] = x[i + 1] - x[i]
    bars = opts.bar_place or {}
    frames = [col.frame for col in cols]
    for f, _ in lay.sheet.bar_lines:
        if f not in bars:
            continue
        k = bisect.bisect_left(frames, f)
        if 0 < k < n and lay.bar_at.get(k):
            kind = lay.bar_at[k]
            at = x[k] - cols[k].left - BAR_PAD - _bar_width(kind)
            lowest = x[k - 1] + cols[k - 1].right + BAR_PAD
            shift = min(max(at - bars[f], 0.0), max(at - lowest, 0.0))
            lay.bar_shift[k] = max(lay.bar_shift.get(k, 0.0), shift)
        elif k >= n and lay.end_bar:
            w_end = _bar_width(_line_end_kind(lay.end_bar))
            room = bars[f] + w_end - L.BAR_W / 2 - x[-1]
            lay.ends[-1] = (max(room, lay.ends[-1][1]), lay.ends[-1][1])
            lay.nat[-1] = lay.ends[-1][0]


def _pair(sheet: Sheet) -> tuple[int, ...]:
    """(3, 4) when the two pentagramas extra stand on one side of the hands' (an ossia of two pentagramas, review 3):
    they are drawn together, over the same stretches, the second one next to the first; else ()."""
    x, y = sheet.extra_staff, sheet.extra_staff2
    if x is None or y is None or _third(sheet) or x.place != y.place or x.place == "between":
        return ()
    return (3, _Y)


def _side(extra: ExtraStaff) -> str:
    """The side of the hands' pentagramas a pentagrama extra is drawn on: ``above`` or ``below`` (a second one
    ``between`` them is drawn under them)."""
    return "above" if extra.place == "above" else "below"


def _stretches(
    columns: list[Column], bar_at: dict[int, str], staves: tuple[int, ...] = (3,)
) -> list[tuple[int, int]]:
    """The stretches of the pentagrama extra (spec 5.11), as column ranges [a, b): the whole compases (from the bar
    lines) that hold a column with a chord of ``staves``; compases next to each other are one stretch."""
    cuts = sorted(set(bar_at) | {0, len(columns)})
    out: list[tuple[int, int]] = []
    for k, col in enumerate(columns):
        if not any(c.staff in staves for c in col.chords):
            continue
        a = max(c for c in cuts if c <= k)
        b = min(c for c in cuts if c > k)
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _extra_head(col: Column, tl, key_at, staff: int = 3) -> tuple[str, int | None, float]:
    """The clef and armadura of a pentagrama extra where a stretch starts at ``col``, and their width in its own
    staff spaces (an armadura change at the column draws the new armadura itself: no armadura here)."""
    clef = next((c.clef for c in col.chords if c.staff == staff), None) or col.clef_in.get(staff)
    clef = clef or _clef_at(tl, staff, col.frame)
    key = None if col.key_change else key_at(col.frame)
    w = box("fClef" if clef == "F4" else "gClef").width + EXTRA_HEAD_END
    if key:
        w += EXTRA_HEAD_GAP + L._key_sig_width(key)
    return clef, key, w


def _bar_places(sheet: Sheet, columns: list[Column]) -> tuple[dict[int, str], str | None]:
    """Where each bar line of ``Sheet.bar_lines`` stands: before the first column at or after its frame (several on
    one place: the last one), or after the last column."""
    at: dict[int, str] = {}
    end = None
    for f, kind in sorted(sheet.bar_lines):
        k = next((k for k, col in enumerate(columns) if col.frame >= f), None)
        if kind not in BAR_PARTS:
            kind = "normal"
        if k is None:
            end = kind
        else:
            at[k] = kind
    return at, end


def _tail_clefs(
    columns: list[Column], tail: list[tuple[int, int, str]], now: dict[int, str]
) -> dict[int, list[tuple[int, str]]]:
    """A printed sheet (e5): the clef changes ``tail`` (frame, staff, clef) that no later chord of their hand
    follows. The print shows such a clef at the end of its compás, for the next one: it stands before the first
    column at or after it (and before that column's bar line), or after the last column (``len(columns)``). Only the
    last one of a hand is drawn, and none when it gives back the clef in force (``now``, the clef after the last
    chord of each hand)."""
    last: dict[int, tuple[int, str]] = {}
    for f, s, clef in tail:
        last[s] = (f, clef)
    out: dict[int, list[tuple[int, str]]] = {}
    for s, (f, clef) in sorted(last.items()):
        t = next((k for k, col in enumerate(columns) if col.frame >= f), len(columns))
        if t and clef != now.get(s):
            out.setdefault(t, []).append((s, clef))
    return out


def _tail_w(lay: "Layout", t: int, staff: int) -> float:
    """The room of the clef changes of ``staff`` that stand at the end of a compás before column ``t`` (e5)."""
    return sum(_clef_w(c) for s, c in lay.tail_clefs.get(t, []) if s == staff)


def _draw_tail_clefs(lay: "Layout", si: int, end_x: float, pen: Pen) -> None:
    """The clef changes after the last chord of their hand (a printed sheet, e5): small, on their staff, ``CLEF_PAD``
    before the bar line at the end of their compás (or before the next column, or the end of the line)."""
    i, j, _ = lay.lines[si]
    for t, changes in lay.tail_clefs.items():
        if not i < t <= j:
            continue
        if t < j:
            nxt = lay.columns[t]
            kind = lay.bar_at.get(t)
            limit = nxt.x - nxt.left - (BAR_PAD + _bar_width(kind) if kind else 0.0)
        else:
            closing = lay.bar_at.get(j) if j < len(lay.columns) else lay.end_bar
            limit = end_x + L.BAR_W / 2 - _bar_width(_line_end_kind(closing)) if closing else end_x
        for s, clef in changes:
            name = "gClefChange" if clef != "F4" else "fClefChange"
            pen.g(s, name, limit - CLEF_PAD - box(name).width, L.y_of(2 if clef != "F4" else 6))


def _bar_width(kind: str) -> float:
    parts = BAR_PARTS[kind]
    w = sum(BAR_THIN if p == "thin" else BAR_THICK if p == "thick" else 2 * BAR_DOT_R for p in parts)
    for a, b in zip(parts, parts[1:]):
        w += BAR_DOT_SEP if "dots" in (a, b) else BAR_SEP
    return w


def _line_end_kind(kind: str) -> str:
    """A bar line at a line break: the end of the line draws its closing part (a repetition that starts there
    starts at the start of the next line)."""
    return {"repeat-start": "normal", "repeat-both": "repeat-end"}.get(kind, kind)


def _draw_bar_line(
    pen: Pen,
    kind: str,
    x: float,
    bottom: float,
    bass_top: float | None,
    *,
    staff: int = 0,
    space: float = 1.0,
    more_tops: tuple[float, ...] = (),
) -> None:
    """A bar line whose ink starts at ``x``, through both staves (system y from the top line to ``bottom``), with
    the dots of a repetition in the two middle spaces of each staff. The pentagrama extra (spec 5.11): ``staff`` 3,
    ``bass_top`` None (one staff, from its top line to ``bottom``) and ``space`` its staff space."""
    parts = BAR_PARTS[kind]
    for i, part in enumerate(parts):
        if i:
            x += BAR_DOT_SEP if "dots" in (part, parts[i - 1]) else BAR_SEP
        if part == "dots":
            for top in (0.0, bass_top, *more_tops) if bass_top is not None else (0.0,):
                for y in (1.5, 2.5):
                    pen.e(staff, x + BAR_DOT_R, top + y * space, BAR_DOT_R * space, cls="bar-line")
            x += 2 * BAR_DOT_R
            continue
        w = BAR_THIN if part == "thin" else BAR_THICK
        pen.l(staff, x + w / 2, 0.0, x + w / 2, bottom, w, cls="bar-line")
        x += w


def _group_pads(
    columns: list[Column],
    beams: dict[int, list[Chord]],
    extra: dict[int, list[Chord]] | None = None,
) -> dict[int, float]:
    """The extra space before a column of a printed sheet (spec 5.6): before the first note of a beam group that
    follows another note of its hand, and where the lines of a group break into sub-grupos (fewer lines join two
    notes next to each other than both have). ``extra``: the groups of the pentagrama extra."""
    index = {col.frame: k for k, col in enumerate(columns)}
    first: dict[int, int] = {}
    for k, col in enumerate(columns):
        for c in col.chords:
            first.setdefault(c.staff, k)
    pads: dict[int, float] = {}
    for members in [*beams.values(), *(extra or {}).values()]:
        ks = [index[int(c.time)] for c in members]
        if first.get(members[0].staff, ks[0]) < ks[0]:
            pads[ks[0]] = max(pads.get(ks[0], 0.0), GROUP_PAD)
        derived = vrv.derived_counts([vrv.dur_index(c.figure) for c in members])
        counts = [c.counts or d for c, d in zip(members, derived)]
        for i in range(len(members) - 1):
            a, b = counts[i], counts[i + 1]
            if ks[i + 1] > ks[i] and min(a[1], b[0]) < min(max(a), max(b)):
                pads[ks[i + 1]] = max(pads.get(ks[i + 1], 0.0), SUBGROUP_PAD)
    return pads


def _printed_width(c: Chord, model: SpacingModel, silence: float) -> float:
    """The room a note of a printed sheet asks after it (staff spaces): by its figure when it stands in a beam group
    (compact for corcheas and shorter, a little more for each puntillo), else the spacing model's gap for its length."""
    k = SMALL_ROOM if c.small and c.notes else 1.0
    if c.beamed and c.figure in BEAMED_ROOM:
        room = BEAMED_ROOM[c.figure] + BEAMED_DOT * c.dots
        return max(room * k, min(room, SMALL_MIN))
    quarters = 4.0 / max(c.figure, 1) * (2.0 - 0.5**c.dots)
    gap = _gap(model, quarters, silence)
    return max(gap * k, min(gap, SMALL_FREE))


def _hand_widths(col: Column, model: SpacingModel, silence: float) -> dict[int, float]:
    """The room each hand asks after a column of a printed sheet: its shortest voice's (a longer voice goes on)."""
    out: dict[int, float] = {}
    for c in col.chords:
        w = _printed_width(c, model, silence)
        out[c.staff] = min(out.get(c.staff, w), w)
    return out


def _facing_stems(col: Column, nxt: Column) -> bool:
    """A printed sheet: in one grupo across the hands, a column with a stem up (on the right of its head) followed by a
    column of the other hand with a stem down (on the left of its head): at the least gap both stems fall on one x
    and read as one chord across the pentagramas."""
    ups = {(c.staff, c.beam) for c in col.chords if c.stem > 0 and c.beam is not None and c.notes}
    downs = {(c.staff, c.beam) for c in nxt.chords if c.stem < 0 and c.beam is not None and c.notes}
    return any(a[0] != b[0] and a[1] == b[1] for a in ups for b in downs)


def _grace_room(col: Column) -> float:
    """The room the grace notes of a column take left of its notes (their heads, signs, flags and the gap to the
    note's own signs), the widest of its hands: a printed sheet keeps the room of the note before them whole and
    adds this (review 2: the print has a white step before the grace notes, then the grace notes close to their
    note)."""
    return max(
        (max(0.0, c.left - L._room_of_note(c)) for c in col.chords if c.grace_heads and not _apart(c.staff)),
        default=0.0,
    )


def _printed_room(col: Column, model: SpacingModel, silence: float) -> float:
    return max(_hand_widths(col, model, silence).values(), default=model.gap(0.25))


def _printed_gaps(
    columns: list[Column],
    mins: list[float],
    nat: list[float],
    pads: dict[int, float],
    bar_at: dict[int, str],
    model: SpacingModel,
    silence: float,
    quarter: float,
) -> list[float]:
    """The natural gaps of a printed sheet: what is printed in each column decides, never the time between columns.
    Two units on one line of the annotation are one column (one frame, one x). From the least gaps the glyphs need,
    each note asks that the space to the next note of its voice (the first column of its hand that starts when it
    ends) be at least its room (:func:`_printed_width`, plus the bar line and the space before a group between them);
    a column that starts while the note sounds (a second voice, the other hand) takes only the room of its own heads,
    and the missing room is shared among the gaps between the two notes by the time between them. So the notes of a
    beam group are equally spaced when nothing else forces more room."""
    n = len(columns)
    eff = list(mins[: n - 1])
    fixed = [
        (_bar_width(bar_at[k + 1]) + 2 * BAR_PAD if k + 1 in bar_at else 0.0) + pads.get(k + 1, 0.0)
        for k in range(n - 1)
    ]
    spans: list[tuple[int, int, float]] = []
    for i, col in enumerate(columns):
        for c in col.chords:
            if c.stem2:
                continue
            # where the voice of this note goes on: the length it sounds, else the one its figure and puntillos give
            lens = [n.len_ms or quarter * 4.0 / max(n.figure or 4, 1) * (2.0 - 0.5 ** (n.dots or 0)) for n in c.notes]
            end = col.ms + min(lens) - FRAME_MS / 2
            # the next column of any hand that starts when the note ends (review 2): the notes of a grupo that goes
            # from one hand to the other, or a note of the other hand that follows it, are one step of its figure
            # apart; its grace notes stand in that step, after the room of the note (:func:`_grace_room`)
            j = next((j for j in range(i + 1, n) if columns[j].ms >= end), None)
            if j is not None:
                w, gr = _printed_width(c, model, silence), _grace_room(columns[j])
                # what stands left of the next column's heads (its signs and grace notes, any hand) stands in the
                # white after the note, not over it; before grace notes a wider white step than the one between them
                # and their note
                # (a small note, review 3: only what stands left of its own hand's heads; a run of small notes
                # passes over the other hand's signs, as printed)
                left = max(
                    (_left_ink(columns[j], s, True) for s in columns[j].note_left if not c.small or s == c.staff),
                    default=0.0,
                )
                white = GRACE_WHITE if gr else DENSE_WHITE if _small_signs(columns[j]) else SIGN_WHITE
                white += _ledger_room(col, columns[j], c.staff)
                spans.append((i, j, max(w + gr, col.rights.get(c.staff, L.HEAD_W) + white + left)))
    for i, j, w in sorted(spans, key=lambda t: (t[1] - t[0], t[0])):
        need = w + sum(fixed[i:j])
        have = sum(eff[i:j])
        if have >= need:
            continue
        times = [columns[k + 1].ms - columns[k].ms for k in range(i, j)]
        total = sum(times)
        for k, t in zip(range(i, j), times):
            eff[k] += (need - have) * (t / total if total > 0 else 1 / (j - i))
    return [max(e, m) for e, m in zip(eff, mins)] + nat[n - 1 :]  # the last: its room to the end of the line


def _rest_room(
    sheet: Sheet,
    columns: list[Column],
    nat: list[float],
    ends: list[tuple[float, float]],
    pads: dict[int, float],
    bar_at: dict[int, str],
    end_bar: str | None,
    model: SpacingModel,
    silence: float,
    quarter: float,
) -> tuple[dict[int, float], float]:
    """A printed sheet: the blank space of its columns of silencios (``Sheet.rests``; review 3 of implementation 08:
    "el espacio en blanco significa no tocar nada"). Each is a point of time with no head: the gap that holds it is
    at least the room from the column before to it (by the time between them), then a rest's room
    (``model.rest`` of a note's) from each one to the next point. Silencios after a bar line stand after it: the bar
    line moves left by their room (the returned ``{column: shift}``); silencios before the first column add their
    room to the line's lead (the returned float); after the last column, to its end."""
    n = len(columns)
    if not n:
        return {}, 0.0
    frames = [col.frame for col in columns]
    by_gap: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for f, ln in sorted(sheet.rests):
        by_gap[bisect.bisect_left(frames, f) - 1].append((f, ln))

    def room(ms: float) -> float:
        return _gap(model, max(ms, 0.0) / quarter, silence)

    shift: dict[int, float] = {}
    lead = 0.0
    for k, rests in sorted(by_gap.items()):
        pts = [f * FRAME_MS for f, _ in rests]
        nxt = columns[k + 1].ms if k + 1 < n else None
        # the room of each silencio: to the next silencio, to the next column, or its own length (the last of a line)
        segs = [
            model.rest * room((pts[i + 1] if i + 1 < len(pts) else nxt if nxt is not None else pts[i] + ln) - pts[i])
            for i, (_, ln) in enumerate(rests)
        ]
        if k < 0:
            lead = sum(segs)
            continue
        first = room(pts[0] - columns[k].ms)
        if nxt is None:
            w = first + sum(segs) + L.HEAD_W / 2 + (_bar_width(_line_end_kind(end_bar)) if end_bar else 0.0)
            ends[-1] = (max(ends[-1][0], w), ends[-1][1])
            nat[-1] = max(nat[-1], ends[-1][0])
            continue
        fixed = (_bar_width(bar_at[k + 1]) + 2 * BAR_PAD if k + 1 in bar_at else 0.0) + pads.get(k + 1, 0.0)
        nat[k] = max(nat[k], first + sum(segs) + fixed + _grace_room(columns[k + 1]))
        if k + 1 in bar_at:  # the silencios that start the next compás stand after its bar line
            bar = max((f for f, _ in sheet.bar_lines if frames[k] < f <= frames[k + 1]), default=None)
            if bar is not None:
                shift[k + 1] = sum(w for (f, _), w in zip(rests, segs) if f >= bar)
    return shift, lead


def _gap(model: SpacingModel, quarters: float, silence: float) -> float:
    """The natural gap after a column whose next column comes ``quarters`` reference negras later: the measured
    spacing up to a blanca, then ``silence`` of the width the rest of the time would add (empty time, plan section
    3.2: no hand starts a note in it, whatever still sounds)."""
    if quarters <= LONG_GAP:
        return model.gap(quarters)
    return model.gap(LONG_GAP) + silence * (model.gap(quarters) - model.gap(LONG_GAP))


def _header(lay: Layout, i: int) -> float:
    return L.header_width({}, lay.key_at(lay.columns[i].frame), None)


def _first_lead(col: Column) -> float:
    return max(1.2, max(col.note_left.values(), default=0.0) + 0.8)


def _lead(lay: Layout, i: int) -> float:
    """The room from the header to the x of the line's first column: a repeat-start bar line there stands after the
    header (spec 5.5)."""
    col = lay.columns[i]
    if lay.bar_at.get(i) in ("repeat-start", "repeat-both"):
        w = _bar_width("repeat-start")
        return BAR_START + w + BAR_PAD + max(col.note_left.values(), default=0.0)
    if lay.sheet.printed and lay.opts.print_room:  # as printed: about two staff spaces before the first head
        # (and the blank space of the silencios before the first column, :func:`_rest_room`)
        rests = lay.rest_lead if i == 0 else 0.0
        return max(1.2 + PRINT_LEAD, max(col.note_left.values(), default=0.0) + 0.8) + rests
    return _first_lead(col)


def _line_width(lay: Layout, i: int, j: int, e: float = 0.0) -> float:
    """Width of the line of columns [i, j): header, lead, the gaps inside, the room after its last column."""
    w = _header(lay, i) + _lead(lay, i)
    for k in range(i, j - 1):
        w += max(lay.nat[k] + e, lay.mins[k])
    end_nat, end_min = lay.ends[j - 1]
    return w + max(end_nat + e, end_min)


def _break_lines(lay: Layout, frames: list[int]) -> list[tuple[int, int, float]]:
    n = len(lay.columns)
    if not n:
        return []
    index = {f: i for i, f in enumerate(frames)}
    # a break before column j: (beam groups it cuts, of which with a part of one note)
    cost = [[0, 0] for _ in range(n + 1)]
    for members in [*lay.beams.values(), *lay.extra_beams.values()]:
        idx = sorted({index[int(c.time)] for c in members})
        for k, j in enumerate(idx[1:], start=1):
            for jj in range(idx[k - 1] + 1, j + 1):
                cost[jj][0] += 1
                cost[jj][1] += k == 1 or k == len(idx) - 1
    width = lay.opts.width
    room = [max(a, b) for a, b in zip(lay.nat, lay.mins)]  # gaps at their natural width
    end = [max(a, b) for a, b in lay.ends]
    out = []
    i = 0
    while i < n:
        start = _header(lay, i) + _lead(lay, i)
        widths = {i + 1: start + end[i]}  # line [i, k) -> natural width
        inner = start
        j = i + 1
        while j < n:
            inner += room[j - 1]
            if inner + end[j] > width:
                break
            j += 1
            widths[j] = inner + end[j - 1]
        if j < n:
            cand = range(i + 1, j + 1)
            full = [k for k in cand if widths[k] >= lay.opts.fill * width] or [j]
            least = min((cost[k][1], cost[k][0]) for k in full)
            if least != (0, 0):  # no free place in the full part: the latest free one if any
                free = [k for k in cand if cost[k] == [0, 0]]
                if free and widths[free[-1]] >= 0.5 * width:
                    full, least = free[-1:], (0, 0)
            full = [k for k in full if (cost[k][1], cost[k][0]) == least]
            j = max(full, key=lambda k: (lay.columns[k].ms - lay.columns[k - 1].ms, k))
        last = j >= n
        natural = widths[j]
        if last and not lay.opts.justify_last and natural < 0.8 * width:
            e = 0.0
        else:
            lo, hi = -10.0, 60.0
            if _line_width(lay, i, j, lo) > width:
                e = lo
            else:
                for _ in range(50):
                    mid = (lo + hi) / 2
                    if _line_width(lay, i, j, mid) > width:
                        hi = mid
                    else:
                        lo = mid
                e = lo
        out.append((i, j, e))
        i = j
    return out


# ------------------------------------------------------------------ drawing


def _draw_system(lay: Layout, si: int) -> tuple[System, list[dict]]:
    i, j, e = lay.lines[si]
    opts = lay.opts
    cols = lay.columns[i:j]
    first = cols[0]
    key = lay.key_at(first.frame)
    header = _header(lay, i)
    sysm = System([], opts.width, header)
    pen = Pen()
    # a third pentagrama of the piano (staff 3): drawn as the hands' staves are, under them, over the whole line
    third = _third(lay.sheet)
    hands = (1, 2, 3) if third else (1, 2)
    for staff in hands:
        clef = first.clef_in.get(staff) or _clef_at(lay.clefs_at, staff, first.frame)
        if staff in first.note_left and staff not in _cross_staves(first):
            # a clef change at the first column is the header's clef (not when grace notes across the hands stand
            # before its notes: they read in the clef in force before them, review 3)
            clef = next((c.clef for c in first.chords if c.staff == staff), clef)
        if clef == "F4":
            pen.g(staff, "fClef", 0.8, L.y_of(6))
        else:
            pen.g(staff, "gClef", 0.8, L.y_of(2))
        L._draw_key(pen, staff, clef, key, 0.8 + box("gClef").width + 0.8)
    xs, end_x = _column_xs(lay, si)
    k3 = _extra_k(lay.sheet)
    k4 = _extra_k(lay.sheet, _Y)
    ks = {3: k3, _Y: k4}
    for col, x in zip(cols, xs):
        col.x = x
        for c in col.chords:
            # a pentagrama extra is drawn in its own staff spaces, scaled by its k at the end (spec 5.11)
            c.x = x if not _apart(c.staff) else (x + _extra_dx(ks[c.staff])) / ks[c.staff]
    sysm.width = end_x
    sys_chords = [c for col in cols for c in col.chords if not _apart(c.staff)]
    # armadura and clef changes inside the line
    key_lines = []
    for col in cols[1:]:
        note_left = max(col.note_left.values(), default=0.0)
        if col.key_change:
            old, new = col.key_change
            for staff in hands:
                clef = _clef_at(lay.clefs_at, staff, col.frame)
                _draw_key_change(
                    pen,
                    staff,
                    clef,
                    old,
                    new,
                    col.x - note_left - col.key_w + col.key_pad,
                    _cancels(lay.sheet, new),
                )
            if opts.key_line:
                key_lines.append(col.x - note_left - col.key_w + 0.3)
        for s, clef in col.clef_changes:
            if _apart(s):  # a pentagrama extra: _draw_extra
                continue
            name = "gClefChange" if clef != "F4" else "fClefChange"
            inner = next(
                (c for c in col.chords if c.staff == s and getattr(c, "inner_clef", None)), None
            )
            last = [c for st, c in col.clef_changes if st == s][-1] == clef
            if inner is not None and last:  # between the grace notes and their note
                left = inner.main_left
            elif inner is not None:  # before the grace notes, which moved left of the inner clef
                left = col.note_left.get(s, 0.0) + _clef_w(inner.inner_clef) + 0.3
            else:
                left = note_left + col.key_w if col.key_change else col.note_left.get(s, 0.0)
            pen.g(
                s,
                name,
                col.x - left - box(name).width - CLEF_AFTER,
                L.y_of(2 if clef != "F4" else 6),
            )
    if lay.tail_clefs:
        _draw_tail_clefs(lay, si, end_x, pen)
    _place_graces_after(lay, si, end_x)
    drawn, cross_groups = _draw_chords(pen, sys_chords, lay.beams)
    _trill_waves(lay, si, cols, end_x, pen, cross=False)
    # one number per tuplet group (cross-staff groups: none)
    if any(c.tgroup is not None for c in sys_chords):
        L._tuplet_marks_vrv(pen, [c for c in sys_chords if not c.cross])
    _octava_lines(lay, si, end_x, pen, staves=hands)
    # the pentagrama extra (spec 5.11): its stretches on this line, drawn apart and scaled to the hands' staff spaces
    segs = _extra_segments(lay, si, end_x) if lay.sheet.extra_staff is not None and not third else []
    extra = _draw_extra(lay, si, end_x, segs) if segs else []
    place = lay.sheet.extra_staff.place if segs else None
    lo3, hi3 = _y_span(extra, 4 * k3)
    extra_top = None
    # the second pentagrama extra (review 3): next to the first one when both stand on one side, else on its own side
    pair = bool(_pair(lay.sheet))
    segs4 = _extra_segments(lay, si, end_x, _Y) if lay.sheet.extra_staff2 is not None else []
    extra4 = _draw_extra(lay, si, end_x, segs4, _Y) if segs4 else []
    place4 = _side(lay.sheet.extra_staff2) if segs4 else None
    lo4, hi4 = _y_span(extra4, 4 * k4)
    y_top = None
    more: list[L.Prim] = []
    top1 = min([0.0] + [L._prim_yrange(p)[0] for p in pen.prims if p.staff == 1])
    if place4 == "above":  # over the upper staff's ink (an ossia of two pentagramas: the one next to the hands)
        y_top = -(4 * k4 + max(EXTRA_MIN_GAP, (hi4 - 4 * k4) - top1 + EXTRA_CLEAR))
        more += [_transform(p, dy=y_top, staff=1) for p in extra4]
    if place == "above":  # over the upper staff's ink; the frame numbers and the lyrics go over it
        if y_top is not None and pair:  # over the second one, as the hands' staves stand
            extra_top = y_top - 4 * k3 - _pair_gap(hi3 - 4 * k3, lo4, k3)
        else:
            extra_top = -(4 * k3 + max(EXTRA_MIN_GAP, (hi3 - 4 * k3) - top1 + EXTRA_CLEAR))
        more += [_transform(p, dy=extra_top, staff=1) for p in extra]
    marks = _frame_marks(lay, si, cols, end_x, pen, more)
    _lyrics(lay, si, cols, end_x, pen, more)
    below, above = 4.0, 0.0
    for p in pen.prims:
        lo, hi = L._prim_yrange(p)
        if p.staff == 1:
            below = max(below, hi)
        elif p.staff == 2:
            above = min(above, lo)
    gap = max(opts.min_staff_gap, (below - 4.0) + (-above) + 2.0)
    if place == "between":  # between the two staves: the space between them holds it
        gap_a = max(EXTRA_MIN_GAP, (below - 4.0) - lo3 + EXTRA_CLEAR)
        gap_b = max(EXTRA_MIN_GAP, (hi3 - 4 * k3) - above + EXTRA_CLEAR)
        gap = max(gap, gap_a + 4 * k3 + gap_b)
        extra_top = 4.0 + gap_a
    for members in cross_groups:
        if not _outside(members):
            gap = max(gap, L._cross_need(members))
    # grace notes across the hands (review 3): their beam between the staves
    carriers = [c for c in drawn if L.cross_grace_runs(c)]
    for c in carriers:
        gap = max(gap, L.cross_grace_need(c))
    outside = any(_outside(members) for members in cross_groups)
    if outside:
        gap = math.ceil(gap * 2) / 2  # a beam outside both staves: the lower staff's steps stay whole
    sysm.gap = gap
    tops = None
    if third:  # the space between the lower staff and the third one, as between the two hands
        below2, above3 = 4.0, 0.0
        for p in pen.prims:
            lo, hi = L._prim_yrange(p)
            if p.staff == 2:
                below2 = max(below2, hi)
            elif p.staff == 3:
                above3 = min(above3, lo)
        gap2 = max(opts.min_staff_gap, (below2 - 4.0) + (-above3) + 2.0)
        for members in cross_groups:
            if not _outside(members):
                gap2 = max(gap2, L._cross_need(members, 2, 3))
        for c in carriers:
            gap2 = max(gap2, L.cross_grace_need(c, 2, 3))
        if outside:
            gap2 = math.ceil(gap2 * 2) / 2
        extra_top = 4 + gap + 4 + gap2
        tops = {1: 0.0, 2: 4 + gap, 3: extra_top}
    for members in cross_groups:
        if _printed_group(members):
            L._draw_printed_beam(pen, members, bass_top=4 + gap, tops=tops)
        else:
            L._draw_cross_beam(pen, members, 4 + gap, lambda c: None, tops=tops)
    for c in carriers:
        L.draw_cross_graces(pen, c, tops or {1: 0.0, 2: 4 + gap})
    for c in drawn:
        if c.cross:
            L._ornaments(pen, c)
            L._fingers(pen, c)
    _trill_waves(lay, si, cols, end_x, pen, cross=True)
    bass_bottom = 4 + gap + 4
    bottom2 = max([4.0] + [L._prim_yrange(p)[1] for p in pen.prims if p.staff == 2])
    if place == "below":  # under the lower staff's ink
        extra_top = bass_bottom + max(EXTRA_MIN_GAP, (bottom2 - 4.0) - lo3 + EXTRA_CLEAR)
    for staff in hands:
        for k in range(5):
            pen.l(staff, 0.0, k * 1.0, end_x + L.BAR_W / 2, k * 1.0, L.STAFF_LINE_W)
    if third:  # the bar lines, the line that joins the staves, the brace and the key lines reach the third one
        bass_bottom = extra_top + 4
    if place4 == "below":
        if pair and extra_top is not None:  # under the first one, as the hands' staves stand
            y_top = extra_top + 4 * k3 + _pair_gap(hi3 - 4 * k3, lo4, k4)
        else:  # under the ink of the lowest of the hands' staves (a third one included)
            if third:
                low_ink = max([bass_bottom] + [L._prim_yrange(p)[1] + extra_top for p in pen.prims if p.staff == 3])
            else:
                low_ink = max(bass_bottom, bottom2 + 4 + gap)
            y_top = bass_bottom + max(EXTRA_MIN_GAP, (low_ink - bass_bottom) - lo4 + EXTRA_CLEAR)
    _bar_lines(lay, si, header, end_x, pen, bass_bottom, 4 + gap, (extra_top,) if third else ())
    top, low = 0.0, bass_bottom  # the system y of the highest and the lowest staff line
    if segs:
        top, low = min(top, extra_top), max(low, extra_top + 4 * k3)
        extra += _extra_bars(lay, si, header, end_x, segs, k3)
        extra_pen = Pen()
        for s0, _, x0, _, _ in segs:
            # a stretch joins the line: the system-start line at the line's start, else a thin line from the
            # pentagrama it stands next to (the bar line where it starts goes through the staves between them)
            if s0 == lay.lines[si][0]:
                continue
            x = x0 + BAR_THIN / 2
            if place == "above":
                extra_pen.l(0, x, extra_top + 4 * k3, x, 0.0, BAR_THIN)
            elif place == "below":
                extra_pen.l(0, x, bass_bottom, x, extra_top, BAR_THIN)
            elif s0 not in lay.bar_at:
                extra_pen.l(0, x, 4.0, x, extra_top, BAR_THIN)
        extra += extra_pen.prims
    if segs4:  # the second pentagrama extra (review 3)
        top, low = min(top, y_top), max(low, y_top + 4 * k4)
        extra4 += _extra_bars(lay, si, header, end_x, segs4, k4, _Y)
        extra_pen = Pen()
        if pair and segs:  # an ossia of two pentagramas: its bar lines through both, its start line and brace
            hi_y, lo_y = extra_top + 4 * k3, y_top
            for kind, x in _bar_spots(lay, si, header, end_x):
                if any(x0 - 1e-6 <= x and x + _bar_width(kind) <= x1 + 1e-6 for _, _, x0, x1, _ in segs4):
                    gap_pen = Pen()  # its lines through the space between them (the dots stay on the staves)
                    _draw_bar_line(gap_pen, kind, x, lo_y - hi_y, None)
                    extra_pen.prims += [_transform(q, dy=hi_y) for q in gap_pen.prims if q.kind == "l"]
            for s0, _, x0, _, _ in segs4:
                x = x0 + BAR_THIN / 2
                if s0 != lay.lines[si][0]:
                    extra_pen.l(0, x, extra_top, x, y_top + 4 * k4, BAR_THIN)
                extra_pen.prims += _brace_at(x - (0.15 if s0 != lay.lines[si][0] else 0.0), extra_top, y_top + 4 * k4)
        else:
            for s0, _, x0, _, _ in segs4:
                if s0 == lay.lines[si][0]:
                    continue
                x = x0 + BAR_THIN / 2
                if place4 == "above":
                    extra_pen.l(0, x, y_top + 4 * k4, x, 0.0, BAR_THIN)
                else:
                    extra_pen.l(0, x, bass_bottom, x, y_top, BAR_THIN)
        extra4 += extra_pen.prims
    for frame, x, y in reversed(marks):  # first in the drawing: the notes are drawn over the lines
        pen.prims.insert(
            0,
            L.Prim(
                "l",
                0,
                (x, y, x, low + FRAME_LINE_BELOW, FRAME_LINE_W, FRAME_LINE_DASH),
                "frame-line",
                str(frame),
            ),
        )
    # the line that joins the staves (and the pentagramas extra when a stretch starts at the line's start)
    joined = any(s0 == lay.lines[si][0] for s0, *_ in [*segs, *segs4])
    pen.l(0, L.BAR_W / 2, top if joined else 0.0, L.BAR_W / 2, low if joined else bass_bottom, L.BAR_W)
    for kx in key_lines:
        for dx in (0.0, 0.45):
            pen.l(0, kx + dx, 0.0, kx + dx, bass_bottom, L.BAR_W * 0.6)
    L._vrv_brace(pen, bass_bottom)
    pen.prims += extra + extra4
    sysm.prims = pen.prims
    sysm.extra_top, sysm.extra_space = extra_top, k3
    sysm.extra2_top, sysm.extra2_space = y_top, k4
    ys = []
    for p in pen.prims:
        lo, hi = L._prim_yrange(p)
        off = 4 + gap if p.staff == 2 else extra_top if p.staff == 3 else y_top if p.staff == _Y else 0.0
        ys += [lo + off, hi + off]
    sysm.ymin, sysm.ymax = min(ys + [0.0]), max(ys + [bass_bottom])
    rows = [{"system": si, "frame": col.frame, "x": col.x, "ms": col.ms} for col in cols]
    return sysm, rows


def _pair_gap(below: float, above: float, k: float) -> float:
    """The space between the two pentagramas of an ossia of two (review 3), from the bottom line of the upper one to
    the top line of the lower one: as between the hands' staves (``Options.min_staff_gap``, 6), at the ossia's size,
    and more when the ink below the upper one (``below``, under its bottom line) and above the lower one (``above``,
    negative, over its top line) needs it."""
    return max(Options().min_staff_gap * k, below - above + 2.0 * k)


def _brace_at(x: float, y0: float, y1: float) -> list[L.Prim]:
    """A brace whose right edge stands at ``x``, from system y ``y0`` to ``y1`` (an ossia of two pentagramas)."""
    pen = Pen()
    L._vrv_brace(pen, y1 - y0)
    out = []
    for q in pen.prims:
        segs, w = q.data
        segs = tuple((s[0], *(v + (y0 if n % 2 else x) for n, v in enumerate(s[1:]))) for s in segs)
        out.append(L.Prim(q.kind, 0, (segs, w), q.cls, q.ref))
    return out


def _draw_chords(
    pen: Pen, chords: list[Chord], beams: dict[int, list[Chord]]
) -> tuple[list[Chord], list[list[Chord]]]:
    """The chords of a line with their dots, grace notes, stems, ledger lines, beam groups (those across the staves
    are returned, to be drawn once the space between the staves is known), ornaments and fingers."""
    # a chord of second stems draws no head, sign, dot or mark
    drawn = [c for c in chords if not c.stem2]
    if L._vrv():
        L._vrv_dots(drawn)
    for c in chords:
        if getattr(c, "inner_clef", None) and c.graces:
            graces, heads = c.graces, c.grace_heads
            c.graces, c.grace_heads = [], []
            L._draw_chord(pen, c)
            c.graces, c.grace_heads = graces, heads
            x = c.x
            c.x -= _clef_w(c.inner_clef) + 0.3
            L._draw_graces(pen, c)
            c.x = x
        elif not c.stem2:
            L._draw_chord(pen, c)
        if c.after_heads:
            L._draw_graces_after(pen, c)
        if not c.beamed:
            L._draw_unbeamed_stem(pen, c)
    L._vrv_ledgers(pen, drawn)
    here = {id(c) for c in chords}
    cross_groups = []
    for bid in sorted({c.beam for c in chords if c.beamed}):
        members = [c for c in beams.get(bid, []) if id(c) in here]
        if len(members) < 2:
            for c in members:
                c.beamed = False
                L._extents(c)
                L._draw_unbeamed_stem(pen, c)
            continue
        if members[0].cross:
            cross_groups.append(members)
        elif _printed_group(members):
            L._draw_printed_beam(pen, members)
        else:
            L._draw_beam_group(pen, members, lambda c: None, [])
    for c in drawn:
        if not c.cross:
            L._ornaments(pen, c)
            L._fingers(pen, c)
    return drawn, cross_groups


# ------------------------------------------------------------------ the pentagrama extra (spec 5.11)


def _extra_segments(
    lay: Layout, si: int, end_x: float, staff: int = 3
) -> list[tuple[int, int, float, float, float | None]]:
    """The stretches of the pentagrama extra on a line: (first column, end column, x where its lines start, x where
    they end, x of its clef; None: the clef of the line's header). With bar lines, a stretch starts and ends at its
    bar lines (at the line's start when it starts there or goes on from the line before; at the line's end when it
    goes on). With none, it is drawn from its first to its last column of the line, its clef just before."""
    i, j, _ = lay.lines[si]
    cols = lay.columns
    k3 = _extra_k(lay.sheet, staff)
    stretches = lay.stretches2 if staff == _Y else lay.stretches
    if stretches is not None:
        spans = [(max(a, i), min(b, j)) for a, b in stretches if max(a, i) < min(b, j)]
    else:
        on = _pair(lay.sheet) or (staff,)  # an ossia of two pentagramas: both over the columns of either
        has = [k for k in range(i, j) if any(c.staff in on for c in cols[k].chords)]
        spans = [(has[0], has[-1] + 1)] if has else []
    out = []
    for s0, s1 in spans:
        col = cols[s0]
        if s0 == i:
            x0, head = 0.0, None
        elif s0 in lay.bar_at:
            w = _bar_width(lay.bar_at[s0])
            x0 = col.x - col.left - BAR_PAD - w
            head = x0 + w + EXTRA_CLEF_PAD
        else:
            head = col.x - col.lefts.get(staff, 0.0) - _extra_head(col, lay.clefs_at, lay.key_at, staff)[2] * k3
            x0 = head - EXTRA_CLEF_PAD
        if s1 == j:
            x1 = end_x + L.BAR_W / 2
        elif s1 in lay.bar_at:
            x1 = cols[s1].x - cols[s1].left - BAR_PAD
        else:
            x1 = cols[s1 - 1].x + cols[s1 - 1].rights.get(staff, L.HEAD_W) + EXTRA_END_PAD
        out.append((s0, s1, x0, x1, head))
    return out


def _draw_extra(
    lay: Layout, si: int, end_x: float, segs: list[tuple[int, int, float, float, float | None]], staff: int = 3
) -> list[L.Prim]:
    """The pentagrama extra of a line (spec 5.11), drawn in its own staff spaces as the hands' staves are (its chords
    stand at their column's x over ``k3``) and then scaled by ``k3``: its notes, beam groups, ledger lines, dots,
    grace notes, ornaments, octava lines, clef and armadura changes, and over each stretch its five lines with its
    clef and armadura at the start. Primitives of ``staff`` (3; 4 the second pentagrama extra), in the hands' staff
    spaces, y from its top line."""
    i, j, _ = lay.lines[si]
    k3 = _extra_k(lay.sheet, staff)
    dx3 = _extra_dx(k3)
    cols = lay.columns[i:j]
    chords = [c for col in cols for c in col.chords if c.staff == staff]
    pen = Pen()
    _place_graces_after(lay, si, end_x, k3, staff)
    _draw_chords(pen, chords, lay.extra_beams)
    _trill_waves(lay, si, cols, end_x, pen, cross=False, k3=k3, staff=staff)
    if any(c.tgroup is not None for c in chords):
        L._tuplet_marks_vrv(pen, chords)
    _octava_lines(lay, si, end_x / k3, pen, staves=(staff,))
    firsts = {s0 for s0, *_ in segs}
    inside = {k for s0, s1, *_ in segs for k in range(s0, s1)}
    for k in range(i + 1, j):  # armadura and clef changes inside the line
        col = lay.columns[k]
        if k not in inside:
            continue
        note_left = max(col.note_left.values(), default=0.0)
        if col.key_change:
            old, new = col.key_change
            x = (col.x - note_left - col.key_w + col.key_pad) / k3
            clef = _clef_at(lay.clefs_at, staff, col.frame)
            _draw_key_change(pen, staff, clef, old, new, x, _cancels(lay.sheet, new))
        if k in firsts:  # the clef where a stretch starts is its own
            continue
        cx = (col.x + dx3) / k3  # the x of its chords
        for s, clef in col.clef_changes:
            if s != staff:
                continue
            name = "gClefChange" if clef != "F4" else "fClefChange"
            inner = next((c for c in col.chords if c.staff == staff and getattr(c, "inner_clef", None)), None)
            last = [c for st, c in col.clef_changes if st == staff][-1] == clef
            if inner is not None and last:
                left = inner.main_left
            elif inner is not None:
                left = (col.note_left.get(staff, 0.0) + dx3) / k3 + _clef_w(inner.inner_clef) + 0.3
            else:
                left = (note_left + col.key_w if col.key_change else col.note_left.get(staff, 0.0)) + dx3
                left /= k3
            pen.g(staff, name, cx - left - box(name).width - CLEF_AFTER, L.y_of(2 if clef != "F4" else 6))
    for s0, _, x0, x1, head in segs:
        clef, key, _ = _extra_head(lay.columns[s0], lay.clefs_at, lay.key_at, staff)
        name = "fClef" if clef == "F4" else "gClef"
        if head is None:  # at the line's start: as the header of the hands' staves
            key = lay.key_at(lay.columns[i].frame)
            cx, kx = 0.8, 0.8 + box("gClef").width + 0.8
        else:
            cx = head / k3
            kx = cx + box(name).width + EXTRA_HEAD_GAP
        pen.g(staff, name, cx, L.y_of(6 if clef == "F4" else 2))
        if key:
            L._draw_key(pen, staff, clef, key, kx)
        for n in range(5):
            pen.l(staff, x0 / k3, n * 1.0, x1 / k3, n * 1.0, L.STAFF_LINE_W)
    return [_transform(p, k3) for p in pen.prims]


def _extra_bars(
    lay: Layout,
    si: int,
    header: float,
    end_x: float,
    segs: list[tuple[int, int, float, float, float | None]],
    k3: float,
    staff: int = 3,
) -> list[L.Prim]:
    """The bar lines of the line that stand on a stretch of a pentagrama extra, through it (at the x of the hands'
    bar lines, with their widths; primitives of ``staff``)."""
    pen = Pen()
    for kind, x in _bar_spots(lay, si, header, end_x):
        if any(x0 - 1e-6 <= x and x + _bar_width(kind) <= x1 + 1e-6 for _, _, x0, x1, _ in segs):
            _draw_bar_line(pen, kind, x, 4 * k3, None, staff=staff, space=k3)
    return pen.prims


def _transform(p: L.Prim, k: float = 1.0, dy: float = 0.0, staff: int | None = None) -> L.Prim:
    """A primitive scaled by ``k`` (from x = 0 and its staff's top line), moved down by ``dy``, on ``staff``."""
    d = p.data
    if p.kind == "g":
        name, x, y, s, rot = d
        data = (name, x * k, y * k + dy, s * k, rot)
    elif p.kind == "l":
        x1, y1, x2, y2, w, dash = d
        data = (x1 * k, y1 * k + dy, x2 * k, y2 * k + dy, w * k, tuple(v * k for v in dash) if dash else dash)
    elif p.kind == "p":
        data = tuple((x * k, y * k + dy) for x, y in d)
    elif p.kind == "e":
        data = (d[0] * k, d[1] * k + dy, d[2] * k)
    elif p.kind == "z":
        segs, w = d
        data = (
            tuple(
                (seg[0], *(v * k + (dy if n % 2 else 0.0) for n, v in enumerate(seg[1:])))
                for seg in segs
            ),
            w * k,
        )
    elif p.kind == "n":
        x, y, text, s, frame = d
        data = (x * k, y * k + dy, text, s * k, frame)
    else:
        data = d
    return L.Prim(p.kind, p.staff if staff is None else staff, data, p.cls, p.ref)


def _y_span(prims: list[L.Prim], bottom: float) -> tuple[float, float]:
    """The highest and the lowest ink of some primitives, with a staff from 0 to ``bottom`` at least."""
    ys = [y for p in prims for y in L._prim_yrange(p)]
    return min(ys + [0.0]), max(ys + [bottom])


def _after_target(
    columns: list[Column], bar_at: dict[int, str], k: int, staff: int
) -> int | None:
    """The column before which the grace notes after a chord of column ``k`` stand: the next column with a chord of
    its staff, or the first bar line before it (None: the end of the piece)."""
    for t in range(k + 1, len(columns)):
        if t in bar_at or any(c.staff == staff for c in columns[t].chords):
            return t
    return None


def _after_span(columns: list[Column], bar_at: dict[int, str], k: int, c: Chord) -> tuple[int, int | None, bool]:
    """A printed sheet (review 2): where the grace notes after the chord ``c`` of column ``k`` stand, by their time
    and not by their hand. (a, t, on): after column ``a``, the last column at or before their first frame (``k``, or
    a later column of the other hand); before column ``t``, the first column after their last frame or the bar line
    before it (None: the end); ``on``: the first one shares column ``a`` with a note of another hand (a nota de adorno
    written on that column's line), so it stands on that column's x."""
    frames = [n.frame for slot in c.graces_after for n in slot if n.frame is not None]
    first, last = (min(frames), max(frames)) if frames else (columns[k].frame, columns[k].frame)
    a = k
    while a + 1 < len(columns) and columns[a + 1].frame <= first and a + 1 not in bar_at:
        a += 1
    t = next((t for t in range(a + 1, len(columns)) if t in bar_at or columns[t].frame > last), None)
    on = a != k and columns[a].frame == first and all(d.staff != c.staff for d in columns[a].chords)
    return a, t, on


def _after_room(
    columns: list[Column],
    bar_at: dict[int, str],
    tail_clefs: dict[int, list[tuple[int, str]]],
    nat: list[float],
    mins: list[float],
    ends: list[tuple[float, float]],
) -> None:
    """A printed sheet: the grace notes after a note (spec 5.9) need room between the column they follow and the
    column (or bar line) before which they stand (:func:`_after_span`); the gaps there grow only when they are too
    short (the room of the notes of the other hand under them is theirs too, as printed)."""
    n = len(columns)
    for k, col in enumerate(columns):
        for c in col.chords:
            if not c.after_heads or _apart(c.staff):
                continue
            a, t, on = _after_span(columns, bar_at, k, c)
            ink = 0.0 if on else (c.after_x if a == k else columns[a].rights.get(c.staff, 0.0)) + L.GRACE_GAP
            end = n if t is None else t
            tail = max((sum(_clef_w(cl) for s, cl in tail_clefs.get(end, []) if s == c.staff),), default=0.0)
            if t is None or t in bar_at:
                after = BAR_PAD + (_bar_width(bar_at[t]) if t is not None else 0.0)
            else:
                after = columns[t].lefts.get(c.staff, 0.0) + L.GRACE_GAP
            need = ink + c.after_w + tail + after
            idx = list(range(a, end - 1)) if t is None else list(range(a, t))
            for vals, pick in ((nat, 0), (mins, 1)):
                have = sum(max(nat[i], mins[i]) if pick == 0 else mins[i] for i in idx)
                if t is None:
                    have += ends[-1][pick]
                if have >= need:
                    continue
                if t is None:
                    e = list(ends[-1])
                    e[pick] += need - have
                    ends[-1] = (e[0], e[1])
                    vals[-1] = ends[-1][pick]
                else:
                    vals[t - 1] += need - have
            if t is not None:
                nat[t - 1] = max(nat[t - 1], mins[t - 1])


def _place_graces_after(lay: Layout, si: int, end_x: float, k3: float | None = None, staff: int = 3) -> None:
    """The grace notes after a note (``Note.grace_after``, the end of a trill; spec 5.9) stand at the end of the
    note: just before the next column (before its bar line), or before the end of the line; never left of the
    note's own ink. The wavy line of the trill ends before them. ``k3``: those of the pentagrama extra, in its own
    staff spaces, on ``staff`` (else those of the hands)."""
    i, j, _ = lay.lines[si]
    for k in range(i, j):
        for c in lay.columns[k].chords:
            if not c.after_heads or ((c.staff != staff) if k3 is not None else _apart(c.staff)):
                continue
            printed = lay.sheet.printed and lay.opts.print_room and k3 is None
            a = k
            if printed:
                a, t, on = _after_span(lay.columns, lay.bar_at, k, c)
                if on and a < j:  # on the x of the column whose line it is written on
                    first = L._plan_accidentals(c.after_heads[0], L.GRACE_SCALE)
                    c.after_left = lay.columns[a].x - first
                    continue
            else:
                t = _after_target(lay.columns, lay.bar_at, k, c.staff)
            if t is not None and t < j:
                nxt = lay.columns[t]
                kind = lay.bar_at.get(t)
                left = nxt.lefts.get(c.staff, 0.0) if printed and not kind else nxt.left
                limit = nxt.x - left - (BAR_PAD + _bar_width(kind) if kind else 0.3)
            else:
                closing = lay.bar_at.get(j) if j < len(lay.columns) else lay.end_bar
                limit = end_x - (BAR_PAD + _bar_width(_line_end_kind(closing)) if closing else 0.3)
            if lay.tail_clefs:  # a clef change at the end of the compás stands after them (e5)
                limit -= _tail_w(lay, len(lay.columns) if t is None else t, c.staff)
            if k3 is not None:
                limit /= k3
            own = c.x + c.shift + c.after_x + L.GRACE_GAP
            if k < a < j:  # never left of the ink of the column they follow
                anchor = lay.columns[a]
                own = max(own, anchor.x + anchor.rights.get(c.staff, 0.0) + L.GRACE_GAP)
            c.after_left = max(own, limit - L.GRACE_GAP - c.after_w)


def _bar_lines(
    lay: Layout,
    si: int,
    header: float,
    end_x: float,
    pen: L.Pen,
    bottom: float,
    bass_top: float,
    more_tops: tuple[float, ...] = (),
) -> None:
    """The bar lines of a line (spec 5.5): before their columns, ``BAR_PAD`` left of the column's ink; the one
    before the next line's first column (or after the last column) at the end of the line; a repetition that starts
    at the line's first column after the header. ``more_tops``: the top line of a third pentagrama of the piano."""
    for kind, x in _bar_spots(lay, si, header, end_x):
        _draw_bar_line(pen, kind, x, bottom, bass_top, more_tops=more_tops)


def _bar_spots(lay: Layout, si: int, header: float, end_x: float) -> list[tuple[str, float]]:
    """(kind, x where its ink starts) of each bar line of a line, in the order :func:`_bar_lines` draws them."""
    i, j, _ = lay.lines[si]
    out = []
    for k in range(i + 1, j):
        kind = lay.bar_at.get(k)
        if kind:
            col = lay.columns[k]
            out.append((kind, col.x - col.left - BAR_PAD - _bar_width(kind) - lay.bar_shift.get(k, 0.0)))
    closing = lay.bar_at.get(j) if j < len(lay.columns) else lay.end_bar
    if closing:
        kind = _line_end_kind(closing)
        out.append((kind, end_x + L.BAR_W / 2 - _bar_width(kind)))
    if lay.bar_at.get(i) in ("repeat-start", "repeat-both"):
        out.append(("repeat-start", header + BAR_START))
    return out


def _ink_left(c: Chord) -> float:
    """The left edge of a chord's heads and signs, and of its grace notes (they stand under its column's octava)."""
    x = c.x + c.shift
    left = min(x + L._head_dx(c, h) for h in c.heads)
    left = min([left] + [x - h.acc_off for h in c.heads if h.acc is not None])
    if c.grace_heads:
        for gx, heads in zip(L._grace_positions(c), c.grace_heads):
            left = min([left, gx] + [gx - h.acc_off for h in heads if h.acc is not None])
    return left


def _ink_right(c: Chord) -> float:
    """The right edge of a chord's heads, and of the grace notes after it."""
    x = c.x + c.shift
    right = max(x + L._head_dx(c, h) + c.head_w for h in c.heads)
    if c.after_heads:
        for gx, slot in zip(L._after_positions(c, L._after_left(c)), c.graces_after):
            if c.grace_figures and any((n.ottava or 0) != (c.ottava or 0) for n in slot):
                continue  # out of the octava line of their chord (a printed sheet)
            right = max(right, gx + L.HEAD_W * L.GRACE_SCALE)
    return right


def _octava_seq(columns: list[Column], staff: int) -> list[tuple[int, int, list[Chord]]]:
    """(column index, octava, chords) of every column where a staff has a drawn chord, in order. The octava of a
    column is that of the lowest note of the staff there (``Chord.ottava``, the same on every voice; :func:`_chords`)."""
    seq = []
    for k, col in enumerate(columns):
        cs = [c for c in col.chords if c.staff == staff and c.notes and not c.stem2]
        if cs:
            seq.append((k, cs[0].ottava, cs))
    return seq


def _octava_lines(
    lay: Layout, si: int, end_x: float, pen: L.Pen, staves: tuple[int, ...] = (1, 2)
) -> None:
    """The octava lines of a line (spec 5.8, the user's brief of implementation 08; the bars engine keeps
    ``layout._ottavas``). A run is the columns of one staff in a row whose chords have one octava (``Chord.ottava``):
    a stroke towards the notes ``OCT_BEFORE`` left of the first ink of the run (its heads, signs and grace notes),
    a dashed line ``OCT_CLEAR`` clear of the ink under it to ``OCT_AFTER`` right of its last head, a stroke there, and
    the number (8 or 15) above the line near its start. For 8vb and 15mb the line is under the staff, the strokes go
    up and the number is under the line. Close to a neighbour column, a stroke stands half way between the two. A run
    that goes on into the next line ends at the end of this line with no stroke, and goes on after the next line's
    header, with its number and no stroke, so that the strokes show only where the run starts and ends. The pentagrama
    extra (``staves`` (3,)) is drawn in its own staff spaces (``end_x`` in them too)."""
    i, j, _ = lay.lines[si]
    header = _header(lay, i)
    for staff in staves:
        seq = _octava_seq(lay.columns, staff)
        n = 0
        while n < len(seq):
            k, o, _ = seq[n]
            if not o or not i <= k < j:
                n += 1
                continue
            m = n
            while m + 1 < len(seq) and seq[m + 1][1] == o and seq[m + 1][0] < j:
                m += 1
            before = n > 0 and seq[n - 1][1] == o  # the run started in an earlier line
            after = m + 1 < len(seq) and seq[m + 1][1] == o  # and goes on in the next line
            if before:
                x0 = header + 0.2
            else:
                left = min(_ink_left(c) for c in seq[n][2])
                x0 = left - OCT_BEFORE
                if n > 0 and seq[n - 1][0] >= i:
                    x0 = max(x0, (max(_ink_right(c) for c in seq[n - 1][2]) + left) / 2)
            if after:
                x1 = end_x
            else:
                right = max(_ink_right(c) for c in seq[m][2])
                x1 = right + OCT_AFTER
                if m + 1 < len(seq) and seq[m + 1][0] < j:
                    x1 = min(x1, (right + min(_ink_left(c) for c in seq[m + 1][2])) / 2)
            _octava_line(pen, staff, o, x0, x1, not before, not after)
            n = m + 1


def _octava_line(
    pen: L.Pen, staff: int, o: int, x0: float, x1: float, start: bool, end: bool
) -> None:
    above = o > 0
    edge = L._ink_edge(pen, staff, x0, x1, above)
    y = min(edge - OCT_CLEAR, -OCT_OUT) if above else max(edge + OCT_CLEAR, 4 + OCT_OUT)
    d = 1 if above else -1  # the strokes go towards the notes
    length = x1 - x0
    on, off = OCT_DASH
    count = max(1, round((length + off) / (on + off)))
    while count > 1 and (length - count * on) / (count - 1) < 0.15:
        count -= 1
    gap = (length - count * on) / (count - 1) if count > 1 else 0.0
    dash = (on, gap) if count > 1 and length > on else None
    pen.l(staff, x0, y, x1, y, OCT_W, dash=dash, cls="ottava")
    for x, keep in ((x0 + OCT_W / 2, start), (x1 - OCT_W / 2, end)):
        if keep:
            pen.l(staff, x, y - d * OCT_W / 2, x, y + d * OCT_STROKE, OCT_W, cls="ottava")
    name = "ottava" if abs(o) == 1 else "quindicesima"
    g = box(name)
    if above:
        gy = y - OCT_W / 2 - OCT_NUM_GAP + g.bottom * OCT_SCALE
    else:
        gy = y + OCT_W / 2 + OCT_NUM_GAP + g.top * OCT_SCALE
    pen.g(staff, name, x0 + OCT_NUM_X, gy, OCT_SCALE, cls="ottava")


def _trill_waves(
    lay: Layout,
    si: int,
    cols: list[Column],
    end_x: float,
    pen: L.Pen,
    *,
    cross: bool,
    k3: float | None = None,
    staff: int = 3,
) -> None:
    """The wavy lines of the trills that reach this line (implementation 07, Phase 5, fix 9): from the start the
    chord's ornaments chose (``Chord.trill_wave``: after the letters "tr", or over the head) to ``Note.trill_end``, a
    column that may fall between two drawn columns (``_x_of``: the cursor's rule), on to the next lines when it goes
    on. A line that goes on from the line before starts after this line's header, just above the ink under it. The
    lines are drawn before the frame numbers and the lyrics, which clear them. ``k3``: the trills of the pentagrama
    extra, in its own staff spaces (else those of the hands)."""
    i, j, _ = lay.lines[si]
    for k in range(j):
        for c in lay.columns[k].chords:
            if c.cross != cross or c.rest or ((c.staff != staff) if k3 is not None else _apart(c.staff)):
                continue
            end = next((n.trill_end for n in c.notes if n.trill_end is not None), None)
            if end is None:
                continue
            start, last = _line_of(lay, lay.columns[k].frame), _line_of(lay, end)
            if not start <= si <= last:
                continue
            x1 = _x_of(lay, si, cols, end_x, end) if last == si else end_x
            if k3 is not None:
                x1 /= k3
            if c.after_heads and last == si:  # the grace notes after the trill end it (spec 5.9)
                x1 = min(x1, L._after_left(c) - 0.1)
            if si == start:
                if c.trill_wave is None:
                    continue
                x0, y, _ = c.trill_wave
            else:
                x0 = _header(lay, i) + 0.3
                y = (
                    L._ink_edge(pen, c.staff, x0, x1, True)
                    - 0.25
                    + box("ornamentTrill").bottom
                    - 0.12
                )
            _wiggles(pen, c.staff, x0, x1 - 0.2, y)


def _wiggles(pen: L.Pen, staff: int, x0: float, x1: float, y: float) -> None:
    n = int((x1 - x0) / L.WIGGLE_STEP)
    for k in range(max(n, 1 if x1 - x0 > 0.4 else 0)):
        pen.g(staff, "wiggleTrill", x0 + k * L.WIGGLE_STEP, y, cls="ornament trill-line")


def _column_xs(lay: Layout, si: int) -> tuple[list[float], float]:
    """The x of each column of a line and the x where the line ends, without drawing it."""
    i, j, e = lay.lines[si]
    x = _header(lay, i) + _lead(lay, i)
    xs = []
    for k in range(i, j):
        xs.append(x)
        if k + 1 < j:
            x += max(lay.nat[k] + e, lay.mins[k])
        else:
            x += max(lay.ends[k][0] + e, lay.ends[k][1])
    last = j == len(lay.columns)
    end_x = x if (e == 0.0 and last and not lay.opts.justify_last) else max(x, lay.opts.width)
    return xs, end_x


def _x_of(lay: Layout, si: int, cols: list[Column], end_x: float, frame: int) -> float:
    """The x of a frame in a system: the column's own, or between two columns by time (the cursor's rule); after the
    last column, towards the end of the line by the time to the next line's first column."""
    if frame <= cols[0].frame:
        return cols[0].x
    for a, b in zip(cols, cols[1:]):
        if a.frame <= frame < b.frame:
            return a.x + (b.x - a.x) * (frame - a.frame) / (b.frame - a.frame)
    last = cols[-1]
    i, j, _ = lay.lines[si]
    nxt = lay.columns[j].frame if j < len(lay.columns) else None
    if nxt is None or nxt <= last.frame:
        return last.x
    return last.x + (end_x - last.x) * min(1.0, (frame - last.frame) / (nxt - last.frame))


def _ink_x(p: L.Prim) -> tuple[float, float] | None:
    if p.kind == "g":
        name, x, _, s, _ = p.data
        return x, x + box(name).width * s
    if p.kind == "l":
        return min(p.data[0], p.data[2]), max(p.data[0], p.data[2])
    if p.kind == "p":
        xs = [pt[0] for pt in p.data]
        return min(xs), max(xs)
    if p.kind == "n":
        return L._prim_xrange(p)
    return None


def _frame_marks(
    lay: Layout,
    si: int,
    cols: list[Column],
    end_x: float,
    pen: L.Pen,
    more: list[L.Prim] = (),
) -> list[tuple[int, float, float]]:
    """The frame marks of this line (module notes): the numbers are drawn now, before the lyrics so that the words
    clear them; the dashed lines once the space between the staves is known. A line holds the frames from its first
    column to the next line's first column (the last line: to its last column). Returns (frame, x, top of the line).
    ``more``: other ink above the upper staff, in its y (the pentagrama extra ``above``).
    """
    if not lay.opts.frame_numbers:
        return []
    i, j, _ = lay.lines[si]
    a = cols[0].frame
    b = lay.columns[j].frame if j < len(lay.columns) else cols[-1].frame + 1
    inks = []
    for p in [*pen.prims, *more]:
        span = _ink_x(p) if p.staff == 1 else None
        if span is not None:
            inks.append((span[0], span[1], L._prim_yrange(p)[0]))
    found = []
    for frame in range(-(-a // FRAME_MARK_EVERY) * FRAME_MARK_EVERY, b, FRAME_MARK_EVERY):
        if frame <= 0:
            continue
        x = min(_x_of(lay, si, cols, end_x, frame) + L.HEAD_W / 2, end_x - 0.3)
        text = str(frame)
        seconds = int(frame * FRAME_MS // 1000)
        clock = f"{seconds // 60:02d}:{seconds % 60:02d}"
        wide = max(L.number_width(text, FRAME_NUMBER_SCALE), L.number_width(clock, FRAME_NUMBER_SCALE))
        left = x - wide / 2
        top = min((lo for p, q, lo in inks if q >= left - 0.3 and p <= left + wide + 0.3), default=0.0)
        found.append((frame, x, text, clock, left, wide, top))
    # One height for the numbers of a line, as a row of bar numbers: above the highest ink under any of them.
    y = min([FRAME_NUMBER_BASE] + [top - FRAME_NUMBER_CLEAR for *_, top in found])
    marks, last = [], None
    high = max(box(f"tuplet{d}").top for d in "0123456789") * FRAME_NUMBER_SCALE
    for frame, x, text, clock, left, wide, _ in found:
        if last is None or left >= last + FRAME_NUMBER_ROOM:
            for label, at, cls in ((text, y, "frame-number"), (clock, y - high - FRAME_TIME_GAP, "frame-time")):
                w = L.number_width(label, FRAME_NUMBER_SCALE)
                pen.prims.append(L.Prim("n", 1, (x - w / 2, at, label, FRAME_NUMBER_SCALE, frame), cls))
            last = left + wide
        marks.append((frame, x, y + FRAME_LINE_TOP))
    return marks


@dataclass
class _LyricPart:
    """The words of a lyrics piece drawn in one line: the whole piece, or its share of the words when its frames
    cross a line break (the user's request of Phase 8A++)."""

    index: int  # the piece's place in the sheet's lyrics, by start (the drawing's ``data-lyric``)
    piece: Lyric
    text: str
    part: int  # 0 for the piece's first part (the one moved by hand), then 1, 2 ...


def _line_of(lay: Layout, frame: int) -> int:
    """The line that holds a frame: the last line starting at or before it (the first line for an earlier one)."""
    found = 0
    for si, (i, _, _) in enumerate(lay.lines):
        if lay.columns[i].frame <= frame:
            found = si
    return found


def _x_in(lay: Layout, si: int, xs: list[float], end_x: float, frame: int) -> float:
    """``_x_of`` for a line that is not drawn now (its column x from :func:`_column_xs`)."""
    i, j, _ = lay.lines[si]
    frames = [c.frame for c in lay.columns[i:j]]
    if frame <= frames[0]:
        return xs[0]
    for (fa, xa), (fb, xb) in zip(zip(frames, xs), zip(frames[1:], xs[1:])):
        if fa <= frame < fb:
            return xa + (xb - xa) * (frame - fa) / (fb - fa)
    nxt = lay.columns[j].frame if j < len(lay.columns) else None
    if nxt is None or nxt <= frames[-1]:
        return xs[-1]
    return xs[-1] + (end_x - xs[-1]) * min(1.0, (frame - frames[-1]) / (nxt - frames[-1]))


def _share_words(text: str, shares: list[float]) -> list[str]:
    """The words of ``text`` dealt in order into parts of about ``shares`` (fractions summing to 1) of its letters:
    each cut at the space nearest to its share."""
    words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    if len(shares) == 1 or len(words) < 2:
        return [text] + [""] * (len(shares) - 1)
    total = sum(b - a + 1 for a, b in words)
    cuts, done, at = [], 0.0, 0
    for share in shares[:-1]:
        done += share * total
        # The word boundary whose letters before it come nearest to the share so far.
        best, best_d, run = at, abs(done), 0
        for w, (a, b) in enumerate(words):
            run += b - a + 1
            if w + 1 >= at and abs(run - done) < best_d:
                best, best_d = w + 1, abs(run - done)
        at = max(at, best)
        cuts.append(at)
    parts, prev = [], 0
    for cut in cuts + [len(words)]:
        if cut <= prev:
            parts.append("")
            continue
        parts.append(text[words[prev][0] : words[cut - 1][1]])
        prev = cut
    return parts


def lyric_parts(lay: Layout) -> dict[int, list[_LyricPart]]:
    """The parts of the lyrics pieces each line draws. A piece whose frames cross line breaks is drawn in one part
    per line, its words shared by the width its frames take in each line (60 % of the width, about 60 % of the
    letters); a block moved by hand to another line than its first frame's stays whole there."""
    out: dict[int, list[_LyricPart]] = {}
    if not lay.lines:
        return out
    xs_of: dict[int, tuple[list[float], float]] = {}

    def x_at(si: int, frame: int) -> float:
        if si not in xs_of:
            xs_of[si] = _column_xs(lay, si)
        xs, end_x = xs_of[si]
        return _x_in(lay, si, xs, end_x, frame)

    lyrics = sorted(lay.sheet.lyrics, key=lambda one: (one.start, one.end))
    for k, one in enumerate(lyrics):
        first = _line_of(lay, one.start)
        if one.free and _line_of(lay, one.at if one.at is not None else one.start) != first:
            out.setdefault(_line_of(lay, one.at), []).append(_LyricPart(k, one, one.text, 0))
            continue
        last = _line_of(lay, max(one.start, one.end - 1))
        if last == first:
            out.setdefault(first, []).append(_LyricPart(k, one, one.text, 0))
            continue
        widths = []
        for si in range(first, last + 1):
            i, j, _ = lay.lines[si]
            a = one.start if si == first else lay.columns[i].frame
            nxt = lay.columns[j].frame if j < len(lay.columns) else one.end
            b = min(one.end, nxt)
            if si < last and b >= nxt:
                left = x_at(si, a)
                widths.append(max(0.0, xs_of[si][1] - left))
            else:
                widths.append(max(0.0, x_at(si, b) - x_at(si, a)))
        total = sum(widths) or 1.0
        texts = _share_words(one.text, [w / total for w in widths])
        part = 0
        for si, text in zip(range(first, last + 1), texts):
            if text.strip():
                out.setdefault(si, []).append(_LyricPart(k, one, text, part))
                part += 1
    return out


def _lyrics(
    lay: Layout,
    si: int,
    cols: list[Column],
    end_x: float,
    pen: L.Pen,
    more: list[L.Prim] = (),
) -> None:
    """The lyrics of this line, above the upper staff (module notes): the pieces in the line of words share one
    baseline above the ink under them; a block moved by hand sits where it was put (``Lyric.at``, ``dx``, ``dy``).
    A block with a width has its words wrapped to it (:mod:`lyric_text`); no block passes the end of its line.
    ``more``: other ink above the upper staff, in its y (the pentagrama extra ``above``).
    """
    if not lay.sheet.lyrics:
        return
    if lay.parts is None:
        lay.parts = lyric_parts(lay)
    mine = lay.parts.get(si, [])
    if not mine:
        return
    placed = []
    for p in mine:
        one = p.piece
        size = one.size or LYRIC_SIZE
        lines = wrap(p.text, one.width, size, one.font, one.bold, one.italic)
        wide = max(
            1.0, max(text_width(line, size, one.font, one.bold, one.italic) for line in lines)
        )
        if p.part == 0 and one.free:
            x = _x_of(lay, si, cols, end_x, one.at if one.at is not None else one.start) + one.dx
        elif p.part == 0:
            x = _x_of(lay, si, cols, end_x, one.start)
        else:
            x = cols[0].x
        x = max(0.0, min(x, end_x - wide))
        placed.append((p, size, tuple(lines), x, x + wide))
    tops = []
    in_line = [(x, right) for p, _, _, x, right in placed if not p.piece.free]
    for prim in [*pen.prims, *more]:
        if prim.staff != 1:
            continue
        span = _ink_x(prim)
        if span is None or not any(span[1] >= a and span[0] <= b for a, b in in_line):
            continue
        tops.append(L._prim_yrange(prim)[0])
    base = min([LYRIC_BASE] + [t - LYRIC_CLEAR for t in tops])
    for p, size, lines, x, _ in placed:
        one = p.piece
        last = one.dy if one.free else base - one.lift
        style = {
            "font": one.font,
            "bold": one.bold,
            "italic": one.italic,
            "width": one.width,
            "part": p.part,
        }
        y = last - (len(lines) - 1) * size * LYRIC_LEADING
        pen.prims.append(
            L.Prim("t", 1, (x, y, lines, size, p.index, one.start, one.end, style), "lyric")
        )


def draw(lay: Layout, systems: list[int] | None = None) -> Engraving:
    """The systems of a plan (all, or the given ones, stacked from the top) as an :class:`Engraving`; its
    ``columns`` are one row per drawn column: system, frame, x (notehead left edge), ms."""
    with _sizes(lay.sheet):
        return _draw(lay, systems)


def _draw(lay: Layout, systems: list[int] | None = None) -> Engraving:
    picked = range(len(lay.lines)) if systems is None else systems
    drawn, rows = [], []
    for si in picked:
        sysm, r = _draw_system(lay, si)
        drawn.append(sysm)
        rows += r
    margin = 3.0
    gap = lay.sheet.line_space if lay.sheet.line_space is not None else lay.opts.system_gap
    y = margin
    for sysm in drawn:
        sysm.top = y - sysm.ymin
        y = sysm.top + sysm.ymax + gap
    height = y - gap + margin if drawn else 2 * margin
    width = max((s.width for s in drawn), default=lay.opts.width) + 2 * margin + 2.0
    return Engraving(drawn, width, height, rows, [], margin)


def engrave_frames(sheet: Sheet, opts: Options | None = None) -> Engraving:
    return draw(plan(sheet, opts))


# ------------------------------------------------------------------ the render step


@dataclass
class Rendered:
    svg: str
    columns: list[dict]  # system, frame, x (SVG units, margin included), ms
    systems: list[
        dict
    ]  # index, first and last frame, top, bottom, staff_top, staff_bottom, left, right
    width: float
    height: float
    lines: int  # systems of the whole song
    timings: dict


def render_frames(
    text: str | Sheet,
    opts: Options | None = None,
    *,
    segment: tuple[int, int] | None = None,
    px_per_space: float = 10.0,
    note_ids: bool = True,
    colors: dict | None = None,
) -> Rendered:
    """F1 frames text (or its sheet) -> :class:`Rendered`. ``segment=(a, b)``: only the systems that hold a column
    in [a, b), with the line breaks of the whole song, so that they replace the same systems of a page.
    ``colors``: a style per class for the diff drawing (``svg.to_svg``): the heads carry ``Note.mark``, the stems,
    flags and beam lines ``Note.stem_mark`` (the beam lines of a group: the first mark of its notes).
    """
    t0 = time.perf_counter()
    sheet = f1.read(text) if isinstance(text, str) else text
    t1 = time.perf_counter()
    lay = plan(sheet, opts)
    t2 = time.perf_counter()
    picked = None
    if segment is not None:
        a, b = segment
        picked = [
            si
            for si, (i, j, _) in enumerate(lay.lines)
            if lay.columns[i].frame < b and lay.columns[j - 1].frame >= a
        ]
    eng = draw(lay, picked)
    t3 = time.perf_counter()
    svg = to_svg(eng, px_per_space=px_per_space, note_ids=note_ids, colors=colors)
    t4 = time.perf_counter()
    m = eng.margin
    cols = [{**r, "x": round(r["x"] + m, 3), "ms": round(r["ms"], 1)} for r in eng.columns]
    indices = list(range(len(lay.lines))) if picked is None else picked
    systems = []
    for si, s in zip(indices, eng.systems):
        row = {
            "index": si,
            "first": lay.columns[lay.lines[si][0]].frame,
            "last": lay.columns[lay.lines[si][1] - 1].frame,
            "top": round(s.top + s.ymin, 3),
            "bottom": round(s.top + s.ymax, 3),
            "staff_top": round(s.top, 3),
            "staff_bottom": round(s.top + s.bass_top + 4, 3),
            "left": round(m, 3),
            "right": round(m + s.width, 3),
        }
        if s.extra_top is not None:  # a line that draws the pentagrama extra: its top and bottom lines
            row["extra_top"] = round(s.top + s.extra_top, 3)
            row["extra_bottom"] = round(s.top + s.extra_top + 4 * s.extra_space, 3)
        systems.append(row)
    t5 = time.perf_counter()
    ms = {
        "parse_ms": (t1 - t0) * 1e3,
        "plan_ms": (t2 - t1) * 1e3,
        "draw_ms": (t3 - t2) * 1e3,
        "svg_ms": (t4 - t3) * 1e3,
        "cursor_ms": (t5 - t4) * 1e3,
        "total_ms": (t5 - t0) * 1e3,
    }
    return Rendered(
        svg=svg,
        columns=cols,
        systems=systems,
        width=eng.width,
        height=eng.height,
        lines=len(lay.lines),
        timings={k: round(v, 2) for k, v in ms.items()},
    )


def render_pages(
    text: str | Sheet,
    opts: Options,
    *,
    page_height: float,
    first_height: float | None = None,
    gap: float | None = None,
    px_per_space: float = 10.0,
) -> list[dict]:
    """The sheet on paper (Print to PDF, implementation 03, Phase 8): drawn once at the paper's staff width
    (``opts.width``), then dealt out as whole lines onto pages ``page_height`` staff spaces high (the first page
    ``first_height``, under its title). A line never splits across a page turn; a line taller than a page has a page
    of its own. ``gap`` is the space between two lines on paper (default: the sheet's own). Returns one
    ``{"svg", "width", "height", "first", "last"}`` per page (the frames of its first and last columns).
    """
    sheet = f1.read(text) if isinstance(text, str) else text
    lay = plan(sheet, opts)
    eng = draw(lay)
    between = (
        gap
        if gap is not None
        else (sheet.line_space if sheet.line_space is not None else opts.system_gap)
    )
    margin = eng.margin
    pages: list[list[int]] = []
    room = first_height if first_height is not None else page_height
    used = 0.0
    for si, sysm in enumerate(eng.systems):
        tall = sysm.ymax - sysm.ymin
        need = tall if not pages or not pages[-1] or used == 0.0 else tall + between
        if pages and pages[-1] and used + need > room - 2 * margin:
            pages.append([])
            room, used, need = page_height, 0.0, tall
        if not pages:
            pages.append([])
        pages[-1].append(si)
        used += need
    out = []
    for picked in pages:
        drawn = [eng.systems[si] for si in picked]
        y = margin
        for sysm in drawn:
            sysm.top = y - sysm.ymin
            y = sysm.top + sysm.ymax + between
        height = y - between + margin
        page = Engraving(drawn, eng.width, height, [], [], margin)
        i, j = lay.lines[picked[0]][0], lay.lines[picked[-1]][1]
        out.append(
            {
                "svg": to_svg(page, px_per_space=px_per_space, note_ids=False),
                "width": round(eng.width, 3),
                "height": round(height, 3),
                "first": lay.columns[i].frame,
                "last": lay.columns[j - 1].frame,
            }
        )
    return out
