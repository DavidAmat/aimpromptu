"""From symbols to notes (plan 02, phase 8): what phases 6 and 7 see on a page becomes a :class:`~aitu_backend.omr.reading.Reading`.

Order of the work, per system of two pentagramas, always from left to right:

1. **Bars**: the barlines of the system. An alteration lasts until the next one, and the check "the bar adds up" works inside one.
2. **Clefs and key signature**: the clef in force at each x; the signs next to the clef that follow the order of sharps or flats.
   A sign that breaks the order is an alteration of a note. A later row of signs that follows the order, with no note after it, changes the key.
3. **Chords**: the heads of one stem start together and share a figure (a head with no stem is alone). A head on two stems has one
   chord per stem, each with the figure of its stem. This is what lets two lines of music share a pentagrama with no voice model.
4. **Beam groups**: stems joined by a beam, found along the line from tip to tip; the level of each stem comes from the two spans beside it.
5. **Dots**, **alterations**, **octava notation**: each one is given to the heads it belongs to.
6. **Pitch**: staff step + clef + key signature + the alterations of the bar + octava notation.
7. **Time**: ``omr.rhythm``.

Nothing here knows the size of the print: every distance is in staff spaces of the page.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from fractions import Fraction

import numpy as np

from aitu_backend.sheet.sheet.data import Bar, Note, Sheet
from aitu_backend.sheet.sheet.pitch import pitch_to_midi
from aitu_backend.omr import rhythm
from aitu_backend.omr.reading import Reading, Tie, written_quarters
from aitu_backend.omr.staffs import PageStaffs
from aitu_backend.omr.symbols import BEAM_MIN_SS, HEAD_UNSURE, STEM_SIDE_SS, Head, Mark, PageSymbols, Stem, _components, _count, _grown, _runs_at_tip, second_bowl

__all__ = ["Chord", "PageState", "SystemRead", "read_page", "reading_of", "key_of_signs"]

STEPS = "CDEFGAB"
BOTTOM = {"G2": 30, "F4": 18}  # diatonic number (octave * 7 + index in STEPS) of the bottom line
#: Staff steps of the signs of a key signature, in order (step 0 = top line).
SHARP_STEPS = {"G2": (0, 3, -1, 2, 5, 1, 4), "F4": (2, 5, 1, 4, 7, 3, 6)}
FLAT_STEPS = {"G2": (4, 1, 5, 2, 6, 3, 7), "F4": (6, 3, 7, 4, 8, 5, 9)}
SHARP_NAMES, FLAT_NAMES = "FCGDAEB", "BEADGCF"
ALTER = {"acc_sharp": 1, "acc_flat": -1, "acc_natural": 0, "acc_dsharp": 2, "acc_dflat": -2}
SIGN_DROP = {"acc_flat": 0.55, "acc_dflat": 0.55}  # the box of a flat stands this far above the head it alters (phase 3)

KEY_UNSURE = 0.6  # the score under which a network sign is unsure (as in check_signs)
TIE_FLAT_SS = 0.4  # a curve this flat, on a staff line, is the line
TIE_ON_LINE = 0.3  # staff steps
ARPEGGIO_SS = 0.3  # the wavy line of an arpeggio is at least this thick: a thin barline 0.2
BAR_JOIN_SS = 1.2  # two barlines this close are one (double, final, repeat)
KEY_STEP = 1.1  # a sign of a key signature stands this close to its step: real signs read up to 0.9 off, and the next sign in the order is 3 steps away
KEY_GAP_SS = 2.2  # the signs of a key signature stand at most this far apart
KEY_CLEF_SS = 7.0  # the first sign stands at most this far right of the clef
KEY_REACH_SS = (0.6, 1.9)  # the stroke of the sign before stands this far left of a sign
KEY_CLEAR_SS = 1.5  # and this far right of the middle of the clef: past its ink
KEY_SIGN_SS = 0.5  # and this far right of the middle of the sign before: past its ink
KEY_STROKE = 0.85  # share of ink down the stroke of a sign
KEY_TIME_SS = 2.0  # a sign this close to a head can be its alteration
CHORD_COLUMN_SS = 1.3  # the heads of one chord stand this close in x: a second puts one head on the other side of the stem
UNCROSS_SS = 0.15  # two signs, and their two heads, this far apart in height have an order (a step is 0.5)
DFLAT_WIDE_SS = 1.6  # the two halves of a double flat stand this far apart at most: 0.90 to 1.44 on 136 real pages (P014: 1.32), and the next pair of flats at one height, of a key signature, 1.77
SIGN_REACH_SS = 6.5  # a sign stands at most this far left of its head (staggered columns of a chord, a second, a dot)
SIGN_DY_SS = 0.4  # and this far from its height, then SIGN_DY2_SS when nothing else fits
SIGN_DY2_SS = 0.75
DOT_REACH_SS = 3.2  # a dot stands at most this far right of its head
DOT_CLEAR_SS = 0.45  # a dot nearer to the x of a head than this stands over or under it
DOT_DY_SS = 0.8
DOT_NEAR_SS = (0.8, 2.0)  # where the dot of a head stands, right of its centre
SPAN_MAX_SS = 45.0  # the longest distance between two stems of a beam
SPAN_COVER = 0.72  # share of the line from tip to tip that must be beam
SPAN_MIN_SS = 0.9  # the shortest distance between two stems of a beam
SPAN_SMALL_SS = 0.6  # and between two stems of small notes
SMALL_BEAM = 0.65  # the thickness of a beam of small notes, as a share of a big one
DIGIT_DX_SS = 1.5  # a tuplet number this close to a stem end can touch its beam
DIGIT_DY_SS = 2.5
DIGIT_OUT_SS = 0.5  # a digit whose centre stands further than this beyond a stem tip stands outside the beams
DIGIT_HALF_SS = 0.5  # a digit is about one staff space wide: from this far it stands beside the stem, and its ink stays on that side
BEAM_PAST_TIP_SS = 1.2  # a beam can stand this far past the end of a stem that printed in pieces
BEAM_END_THICK = 0.55  # a band of the mask at a stem end is a beam from this share of the thickness of a beam
TIE_END_SS = 1.3  # the end of a tie stands this close to the centre of its head, in x
TIE_DY_SS = 1.2  # and in y
TIE_DY_FAR_SS = 1.6  # the arc of a tie can curve further from its heads (P063: 1.3), when its two ends stand level on one side of them, which the ends of a slur rarely do
TIE_LEVEL_SS = 0.6
TIE_SLOPE = 0.25  # the ends of a tie stand level: a curve that climbs more than this is a slur (dev9-00079, 00193), unless both ends stand within TIE_LEVEL_SS
TIE_STACK_SS = 1.9  # the arcs of a chord stack, so the arc of an inner head can stand this far from it
TIE_BULGE_SS = 0.15  # the middle of a tie stands out of the line between its ends: real ties 0.2 to 0.7, pieces of a slur under 0.1
TIE_MIDDLE_SS = 1.2  # an arc that shows only its top stands in the middle of the gap, to this much
TIE_TOP_SS = 0.5  # the top of an arc, with its ends lost: as far from one chord as from the other, to this much
TIE_TOP_END_SS = 1.9  # and it stands at most this far from each one
TIE_OTHER_SIDE = 1000.0  # cost of pairing an arc with a head it curves towards
TIE_SOLID = 0.75  # the top of an arc is nearly all ink: a row of specks is not
TIE_ROW_SS = 0.6  # two arcs of a stack stand this far apart at least
TIE_ON_SS = 1.7  # curve within this of the centre of a head on its far side goes on past it
TIE_MIN_SS = 0.8  # a shorter curve is no tie
TIE_PIECE_SS = 0.3  # dust and nubs are shorter than a piece of an arc
TIE_LONG_SS = 0.7  # the longest piece of a cut arc
TIE_CHAIN = 6  # pieces of one arc at most
TIE_COVER = 0.55  # most of a cut arc is ink: a row of specks is not
REST_64_SS = (4.6, 5.5)  # height of a rest of four hooks
REST_ON_STEM_SS = 1.2  # a long rest this close to the end of a stem is its flag
REST_WIDE_SS = 3.0  # a rest wider than this touches something
TIE_GAP_SS = 0.8  # the gap a barline leaves in an arc
TIE_LINE_GAP_SS = 2.0  # and the gap where it runs along a staff line (Barcarolle bar 24)
TIE_STUB_SS = 0.5  # a branch of a curve shorter than this is a burr of the print, not an arc
TIE_WHOLE_SS = 0.3  # an arc of the edge columns of a blob ends this near the ends of the whole blob when the blob stands for it (test7-00157: 0.1, 0.23)
TIE_ARC_DY_SS = 1.8  # the end of an arc of a chord can stand this far from its head
DOT_HALF_SS = 0.25  # half the width of a dot
TIE_ARRIVES_SS = 8.0  # the half of a tie that arrives from the system before is at most this long: a longer curve is a slur
ARRIVES = -1  # the head a tie comes from, when it stands in the system before
FREE_END_SS = 1.3  # a stem end this far from its last head can hold a beam
TIP_EDGE_SS = 0.2  # a run at a stem tip reaches this far beyond the outer edge of the group's outermost beam, at most, as beam: the line of the beam and the edge of the print are not exact
SIZE_GAP = 1.12  # two widths of head in one beam group stand at least this far apart, as a ratio
SIZE_SPLIT = 1.22  # and their means this far
SIZE_PAGE = 0.88  # a beam group of one size is small under this share of the big heads of its page
SPECK_WIDTH = 0.6  # staff spaces
HEAD_ON_BEAM = 0.5  # a head under this score on the mask of a beam can be the end of the beam
BEAM_END_FAR_SS = 3.0  # when another head of its stem stands at least this far
BAR_STEM_SS = 0.5  # a stem this close to a barline prints as one stroke with it
OPEN_BEAM_SS = 5.0  # short beams on a lone stem this close to the end of a system go on in the next one
STEMS_IN_LINE_SS = 0.4  # a stem up and a stem down this close stand in one vertical line
TWO_STEMS_SS = 1.5  # a stem that goes on this far past its heads at both ends can be two stems
SECOND_SS = 2.0  # two heads of a second stand this close at most
TWIN_SS = 2.2  # a head with no stem this close to a head of its own step is a blot
STROKE_DY_SS = (2.0, 12.0)  # a slanted stem joins two heads this far apart in height
STROKE_DX_SS = 8.0  # and in x
STROKE_FOOT_SS = 0.7  # it leaves a head anywhere along its width, this far from its centre
STROKE_COVER = 0.85  # share of a thin stroke that the line removal leaves
WIDE_INK_SS = 2.5  # ink wider than this is no sign of a meter
THROUGH_SS = 0.6  # a stem runs on this far past a lone small head: the stroke of a sign (cut time), not a stem
TALL_INK_SS = 1.7  # ink taller than this is no head with no stem: the C of a time signature is about 2 staff spaces, a head about 1
WAVE_RUN_SS = 1.2  # a narrow line of ink that runs on this far both above and below a small head with no stem is a wave of an arpeggio: a head stands at one end of its stem
WAVE_WIDE_SS = 1.2  # and is no wider than this: the wave of an arpeggio is about half a staff space wide; a slur from a decoration note is wider
STACK_DX_SS = 0.6  # a head this close in x,
STACK_DY_SS = (0.35, 1.3)  # and a step or two away in height, stands on the same tall ink: a stack of heads (Nocturnes p. 80: 1.1)
DOT_IN_SIGN_DX_SS = 0.7  # a dot this close to an alteration is part of it (the dots of a double sharp, P012)
DOT_IN_SIGN_DY_SS = 0.8
DIGITS = ("tuplet_number", "finger")
DOT_IN_DIGIT_DX_SS = 0.5  # a dot this close to the centre of a digit is part of its ink: a digit is about one staff space wide and one and a half tall
DOT_IN_DIGIT_DY_SS = 0.75
OCTAVA_AFTER_SS = 1.2  # a head past the end of a dotted line by this much still counts: the ends are not exact (phase 7)
COVER_SHIFTS = np.arange(-0.25, 0.26, 0.125)[:, None]  # staff spaces: the small shifts up and down of the line of a beam


@dataclass
class Chord:
    """Heads that start together with one figure: the heads of one stem, or one head with no stem."""

    heads: list[int]  # indexes in ``PageSymbols.heads``
    hand: int  # 1 right hand, 2 left hand: the pentagrama of most of its heads
    x: float  # the vertical line of the chord
    stem: int | None = None
    up: bool | None = None
    level: int = 0
    figure: int = 4
    dots: int = 0
    small: bool = False
    beam: int | None = None
    grace: bool = False
    time: Fraction | None = None  # negras from the start of its bar
    tuplet: str | None = None
    tgroup: int | None = None
    bar: int = 0
    run: bool = False  # small heads played in time
    trailing: bool = False  # a small note with nothing after it in its system
    end: bool | None = None  # one of two stems printed in one line: True the top end is its own, False the bottom one
    span_level: int = 0  # beams that reach a neighbour stem: without the short ones
    one_band: bool = False  # its short beam is only a run as tall as two beams: a thick beam against a pentagrama line looks the same (Rondeaus p. 51)
    lost_dot: bool = False  # its figure has a dot that the print lost: it counts in the length only
    more_flags: bool = False  # its stem can have one flag more: the bar decides
    bare: bool = False  # a lone stem whose only figure is a mark the network did not call a flag: a digit of a fingering can look like one (dev9-00020)
    cue: bool = False  # all its heads are ``Head.cue``
    plain: bool = False  # a small note whose flag is only assumed: its stem shows none
    print_small: bool = False  # small print played in time: only its size tells it from big print
    hollow: int = 0  # the figure of a sure hollow head (1 a redonda, 2 a blanca), which its head gives and no flag or beam changes; 0 for a black or an unsure head
    rest = False

    @property
    def length(self) -> Fraction:
        q = Fraction(4, self.figure) if self.figure else Fraction(8)
        return q * (2 - Fraction(1, 2 ** (self.dots + self.lost_dot)))

    def set_level(self, level: int) -> None:
        """The beams or flags of its stem. A hollow head keeps the figure of its head: a blanca or a redonda has no flag, so a mark at its stem tip (P004: the
        fingering 5 under a blanca read as two flags) never makes it shorter, and a rule of time that tries other levels cannot change it (plan 02b, 5.1)."""
        self.level, self.figure = level, self.hollow or 4 * 2 ** level


@dataclass
class Rest:
    x: float
    y: float
    hand: int
    length: Fraction | None  # None: a rest of a whole bar
    above: bool = True  # over the middle of its pentagrama: it belongs to the stems up
    bar: int = 0
    time: Fraction | None = None
    beam = None
    up = None
    small = False
    cue = False
    rest = True
    tuplet: str | None = None
    tgroup: int | None = None


@dataclass
class PageState:
    """What goes from one system to the next: the clefs and the key, and the time."""

    clefs: dict[int, str] = field(default_factory=lambda: {1: "G2", 2: "F4"})
    key: int = 0
    time: Fraction = Fraction(0)
    bar_length: Fraction | None = None
    next_bar: int = 1
    next_beam: int = 1
    bar_fixed: bool = False  # bar_length holds for the whole page
    barless: bool = False  # no barline inside any system of the page, as in the app's frames
    held: dict[tuple[int, int], tuple[int, int]] | None = None  # the last chord of each hand of the system before: (hand, diatonic position) -> (alteration, midi); None: nothing before it


@dataclass
class SystemRead:
    index: int
    notes: list[Note]
    ties: list[Tie]
    bars: list[Bar]
    clefs: dict[int, str]
    clef_changes: list[tuple[Fraction, int, str]]
    key: int
    checks: Counter


# ------------------------------------------------------------------ small tools


def _research(n: Note | Tie, head: int, c: Chord, sym: PageSymbols, name: str, octave: int, system: int) -> None:
    """Research fields of a note or a tie end (plan 02b, phase 1), like ``at``: not part of the sheet, never sent to the app. ``head``: the index of its head in
    ``PageSymbols.heads``, so two notes of one head can be told from two printed heads; ``stem`` and ``stem_x``: its stem (None for a head with no stem); ``side``:
    the printed side of the head, -1 left of its stem, 1 right of it, 0 with no stem; ``up``: the stem goes up from the head; ``written``: the line or space of the
    head as a step and an octave before any octava line; ``small``: the head is small (a decoration note, or small print in time); ``system``: the index of its
    system on the page."""
    h = sym.heads[head]
    st = sym.stems[c.stem] if c.stem is not None else None
    n.head, n.stem, n.up = head, c.stem, c.up
    n.stem_x = st.x if st is not None else None
    n.side = 0 if st is None else (-1 if h.x < st.x else 1)
    n.written = (name, octave)
    n.small = bool(c.small)
    n.system = system


def _hand_of(sys_staffs: list[int], staff: int) -> int:
    """Hand = pentagrama (user, 2026-11-03)."""
    return 1 if staff == sys_staffs[0] or len(sys_staffs) == 1 else 2


def _clef_of(m: Mark) -> str:
    return "G2" if m.cls == "clef_g" else "F4"


def key_of_signs(signs: list[tuple[str, float]], clef: str) -> int:
    """The key signature that a row of signs spells, from the left: ``signs`` are (class, staff step). It stops at the first sign that breaks
    the order of sharps or flats: that sign is an alteration of a note, or the end of the row (the user's rule, plan section 5)."""
    if not signs:
        return 0
    kind = signs[0][0]
    if kind not in ("acc_sharp", "acc_flat"):
        return 0
    want = SHARP_STEPS[clef] if kind == "acc_sharp" else FLAT_STEPS[clef]
    n = 0
    for c, step in signs:
        if c != kind or n >= 7 or abs(step - want[n]) > KEY_STEP:
            break
        n += 1
    return n if kind == "acc_sharp" else -n


def _places_of_signs(signs: list[tuple[str, float]], clef: str) -> list[int]:
    """The place of each sign of a row in the order of its family, from the left: places can be skipped, which :func:`key_of_signs` does not allow. It stops at the first sign that fits no later place."""
    kind = signs[0][0] if signs else ""
    if kind not in ("acc_sharp", "acc_flat"):
        return []
    want = SHARP_STEPS[clef] if kind == "acc_sharp" else FLAT_STEPS[clef]
    out: list[int] = []
    for c, step in signs:
        later = [i for i in range((out[-1] if out else -1) + 1, 7) if abs(step - want[i]) <= KEY_STEP]
        if c != kind or not later:
            break
        out.append(min(later, key=lambda i: abs(step - want[i])))
    return out


def _key_alter(key: int, name: str) -> int:
    if key > 0 and name in SHARP_NAMES[:key]:
        return 1
    if key < 0 and name in FLAT_NAMES[:-key]:
        return -1
    return 0


# ------------------------------------------------------------------ one system


class _System:
    def __init__(self, index: int, ps: PageStaffs, sym: PageSymbols, staffs: list[int], beam_mask: np.ndarray, curve_mask: np.ndarray | None,
                 state: PageState, *, ties: bool = True):
        self.index, self.ps, self.sym, self.staffs = index, ps, sym, staffs
        self.beam_mask, self.curve_mask, self.state, self.use_ties = beam_mask, curve_mask, state, ties
        self.sp = ps.space
        # a small head with no stem and a weak score is a sign or a speck (a natural of a key change, P051)
        self.checks: Counter = Counter()
        self.head_ids = [i for i, h in enumerate(sym.heads) if h.staff in staffs and not h.loose and (h.stems or not h.small or h.score >= 0.6)]
        self.head_ids = [i for i in self.head_ids if not self._no_head(i)]
        self.marks = [m for m in sym.marks if m.staff in staffs]
        self.hand = {s: _hand_of(staffs, s) for s in staffs}
        self.x0 = min(ps.pentagramas[s].x0 for s in staffs)
        self.x1 = max(ps.pentagramas[s].x1 for s in staffs)
        self.sign_of: dict[int, int] = {}  # head index -> alter printed before it
        self.dot_x: dict[int, float] = {}  # head index -> the x of its first dot
        self.key_zone: list[Mark] = []  # the signs that stand where a key signature stands

    def _no_head(self, i: int) -> bool:
        """Ink the network took for a head, and what shows that it is not one."""
        h, sp = self.sym.heads[i], self.sp
        if h.small and h.width < SPECK_WIDTH and self.beam_mask[int(h.y), int(h.x)]:
            self.checks["small head on a beam"] += 1  # a speck of the beam (P015): the slivers measure 0.2 to 0.55 staff spaces, a real small head 0.8 and more (P051: 0.99, also on a beam)
            return True
        if h.kind == "black" and not h.small and h.score < HEAD_ON_BEAM and self.beam_mask[int(h.y), int(h.x)] and any(
                min(abs(self.sym.stems[k].top - h.y), abs(self.sym.stems[k].bottom - h.y)) <= self.sp and abs(self.sym.heads[j].y - h.y) >= BEAM_END_FAR_SS * self.sp
                for k in h.stems for j in self.sym.stems[k].heads):
            self.checks["beam end read as a head"] += 1  # the thick start of a beam at the far end of a stem from its heads (Barcarolle: 0.32, 0.47)
            return True
        if h.small and len(h.stems) == 1 and self._stroke_through(i):
            self.checks["stroke through a small head"] += 1  # the bar of a cut-time sign through the round end of its C (Sonatas p. 23)
            return True
        if h.stems:
            return False
        if h.kind == "black" and any(abs(o.x - h.x) <= TWIN_SS * sp and o.step == h.step and o.staff == h.staff and o.stems for o in self.sym.heads):
            self.checks["blot beside a head"] += 1  # a blot beside a head of its own step (P044): two heads on one step are a unison, and each one has its stem
            return True
        if h.kind == "black" and h.small and self._on_a_wave(h):
            self.checks["bump of an arpeggio wave"] += 1  # P004 (Ballades p. 31): the network reads one bump of the wave as a small head (score 0.68)
            return True
        if h.kind == "whole" and self._tall_ink(h) and not self._stacked(h):
            self.checks["sign read as a head"] += 1  # the hollow of the C of a time signature (P063)
            return True
        return False

    def _stacked(self, h: Head) -> bool:
        """Another head of the network stands on the ink of this one, a step or two away at its x: the tall ink is a chord of heads that touch, and a sign of a meter holds no head
        (Nocturnes p. 80: a whole head under a half head; Preludes p. 45, Rondeaus p. 97: chords of whole heads)."""
        sp = self.sp
        return any(o is not h and o.staff == h.staff and abs(o.x - h.x) <= STACK_DX_SS * sp and STACK_DY_SS[0] * sp <= abs(o.y - h.y) <= STACK_DY_SS[1] * sp for o in self.sym.heads)

    def _stroke_through(self, i: int) -> bool:
        """A head sits at an end of its stem. A bare stroke that runs on past a lone small head, with no flag, no beam and no other head at that end, is no stem but the stroke of a sign:
        the bar of a cut-time sign through the round end of its C. Of 1 678 small heads on a stem of their own on the real pages, none runs on 0.5 staff spaces past its head but where
        another head stands there; the C of Sonatas p. 23 runs on 1.0 and 1.1."""
        h, sp = self.sym.heads[i], self.sp
        st = self.sym.stems[h.stems[0]]
        if st.heads != [i] or st.up is None or st.flags or st.far_flags or st.more_flags or st.ink_flags or max(st.levels):
            return False
        end = st.bottom if st.up else st.top  # the end of the stem at its head
        if (end - h.y if st.up else h.y - end) < THROUGH_SS * sp:
            return False
        lo, hi = (h.y, end + 0.5 * sp) if st.up else (end - 0.5 * sp, h.y)
        return not any(j != i and abs(o.x - st.x) <= STEM_SIDE_SS * sp and lo < o.y < hi for j, o in enumerate(self.sym.heads))

    def _ink_shape(self, h: Head) -> tuple[np.ndarray, np.ndarray] | None:
        """The page coordinates (ys, xs) of the largest shape of ink around a head, within 4 staff spaces above and below it and 3 on each side."""
        from scipy import ndimage

        sp = self.sp
        ink = self.ps.no_ledgers
        if ink is None:
            return None
        x0, y0 = max(0, int(h.x - 3 * sp)), max(0, int(h.y - 4 * sp))
        crop = ink[y0:int(h.y + 4 * sp), x0:int(h.x + 3 * sp)] < 128
        lab, _ = ndimage.label(crop, structure=np.ones((3, 3), bool))
        r = int(0.7 * sp)
        cx, cy = int(h.x) - x0, int(h.y) - y0
        near = lab[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
        ids = near[near > 0]
        if not len(ids):
            return None
        ys, xs = np.nonzero(lab == np.bincount(ids).argmax())
        return ys + y0, xs + x0

    def _on_a_wave(self, h: Head) -> bool:
        """A small head with no stem in the middle of a narrow line of ink that runs on above and below it: a bump of the wave of an arpeggio (P004). A small head stands at
        one end of its stem, so its ink runs on to one side only, even when the reader missed that stem (6 such decoration notes on 136 real pages); a slur that leaves
        it is wide."""
        shape = self._ink_shape(h)
        if shape is None:
            return False
        ys, xs = shape
        sp = self.sp
        return float(ys.min()) < h.y - WAVE_RUN_SS * sp and float(ys.max()) > h.y + WAVE_RUN_SS * sp and float(xs.max() - xs.min()) <= WAVE_WIDE_SS * sp

    def _tall_ink(self, h: Head) -> bool:
        """The ink around a head with no stem is one tall shape, which no head is."""
        from scipy import ndimage

        sp = self.sp
        ink = self.ps.no_ledgers
        if ink is None:
            return False
        x0, y0 = max(0, int(h.x - 3 * sp)), max(0, int(h.y - 4 * sp))
        crop = ink[y0:int(h.y + 4 * sp), x0:int(h.x + 3 * sp)] < 128
        lab, _ = ndimage.label(crop, structure=np.ones((3, 3), bool))
        r = int(0.7 * sp)
        cx, cy = int(h.x) - x0, int(h.y) - y0
        near = lab[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
        ids = near[near > 0]
        if not len(ids):
            return False
        ys, xs = np.nonzero(lab == np.bincount(ids).argmax())
        # a sign is narrow: a whole head that a tie touches is tall ink too, and wide (Variations p. 9)
        return float(ys.max() - ys.min()) > TALL_INK_SS * sp and float(xs.max() - xs.min()) <= WIDE_INK_SS * sp

    # ---- bars

    def barlines(self) -> list[float]:
        p = [self.ps.pentagramas[s] for s in self.staffs]
        top, bottom = min(q.top for q in p), max(q.bottom for q in p)
        # a barline crosses a whole pentagrama: an arpeggio sign reads as one too, and it stands off the lines (P050)
        xs = sorted(x for x, a, b in self.sym.barlines if a < bottom and b > top and self.x0 - self.sp <= x <= self.x1 + self.sp
                    and any(a <= q.top + self.sp and b >= q.bottom - self.sp for q in p) and not self._arpeggio(x, a, b))
        out: list[float] = []
        for x in xs:
            if out and x - out[-1] <= BAR_JOIN_SS * self.sp:
                out[-1] = x  # the right line of a double barline: what follows it starts the new bar
            else:
                out.append(x)
        return out

    def _arpeggio(self, x: float, a: float, b: float) -> bool:
        """An arpeggio reads as a barline when it crosses a whole pentagrama: it crosses one only, and it is thick. A barline printed in one pentagrama is thin (P073), and a thick final one crosses both."""
        sp = self.sp
        q = [self.ps.pentagramas[s] for s in self.staffs]
        if len(q) < 2 or self.ps.no_lines is None or (a <= q[0].bottom and b >= q[1].top):
            return False
        x0 = max(0, int(x - sp))
        ink = self.ps.no_lines[int(a):int(b), x0:int(x + sp)] < 128
        c = int(x) - x0
        wide = []
        for row in ink:  # the run of ink at the line: what stands beside it does not count
            if row[c]:
                d = np.nonzero(~row)[0]
                wide.append(int(d[d > c].min(initial=row.size)) - int(d[d < c].max(initial=-1)) - 1)
        return bool(wide) and float(np.median(wide)) >= ARPEGGIO_SS * sp

    # ---- clefs and key signatures

    def clef_marks(self) -> dict[int, list[Mark]]:
        out = {1: [], 2: []}
        for m in self.marks:
            if m.cls in ("clef_g", "clef_f"):
                out[self.hand[m.staff]].append(m)
        for v in out.values():
            v.sort(key=lambda m: m.x)
        return out

    def _row(self, staff: int, signs: list[Mark], start: float, clef: str, first_head: float) -> tuple[list[Mark], int]:
        """The signs right of ``start`` that spell a key signature in pentagrama ``staff``, and that key."""
        meter = min((m.x for m in self.marks if m.cls == "timesig" and m.staff == staff and m.x > start), default=self.x1)  # a key signature stands before the time signature (dev9-00162)
        row = sorted((m for m in signs if m.staff == staff and start < m.x < min(first_head + 0.5 * self.sp, meter)), key=lambda m: m.x)
        kept: list[Mark] = []
        for m in row:
            if not kept and m.x - start > KEY_CLEF_SS * self.sp:
                break
            if kept and m.x - kept[-1].x > KEY_GAP_SS * self.sp:
                break
            kept.append(m)
        # no natural stands in a key signature: an unsure one inside the row is a sign of the row misread (dev9-00163). A sure one is the sign of a note that follows the row closely (E05)
        steps = [(kept[0].cls if m.cls == "acc_natural" and m.score < KEY_UNSURE else m.cls, self.ps.step(m.staff, m.x, m.y + SIGN_DROP.get(m.cls, 0.0) * self.sp)) for m in kept]
        key = key_of_signs(steps, clef)
        self.key_zone += kept[:abs(self.state.key)]
        places = _places_of_signs(steps, clef)
        if places and places[-1] + 1 > abs(key) and self._signs_in_ink(staff, kept, places, steps[0][0], clef, start):
            return kept[:len(places)], (places[-1] + 1) * (1 if steps[0][0] == "acc_sharp" else -1)
        return kept[:abs(key)], key

    def _signs_in_ink(self, staff: int, kept: list[Mark], places: list[int], kind: str, clef: str, start: float) -> bool:
        """A key signature skips no sign, so a row whose signs stand on later places of the order lost the others to the network, which can miss the same sign in both pentagramas (Piano
        concerto 2 pp. 3 and 34). Each place left must show its sign, from right to left: the signs of a first chord that happen to fit the order have no ink there."""
        if self.ps.no_lines is None:
            return False
        ink = self.ps.no_lines < 128
        p = self.ps.pentagramas[staff]
        want = (SHARP_STEPS if kind == "acc_sharp" else FLAT_STEPS)[clef]
        at = dict(zip(places, kept))
        x = at[places[-1]].x
        for i in range(places[-1] - 1, -1, -1):
            if i in at:
                x = at[i].x
                continue
            y = float(p.y(want[i] / 2, x))
            up, down = (0.8, 0.8) if kind == "acc_sharp" else (1.0, 0.35)
            rows = ink[max(0, int(y - up * self.sp)):int(y + down * self.sp) + 1]
            before = max((at[k].x for k in at if k < i), default=start + (KEY_CLEAR_SS - KEY_SIGN_SS) * self.sp)  # a stroke of the sign on its left is not this sign
            lo, hi = int(max(x - KEY_REACH_SS[1] * self.sp, before + KEY_SIGN_SS * self.sp)), int(x - KEY_REACH_SS[0] * self.sp)
            strokes = [c for c in range(hi, lo - 1, -1) if rows[:, c].mean() >= KEY_STROKE]
            if not strokes:
                return False
            x = strokes[0] + 0.35 * self.sp  # the stroke stands left of the middle of the sign
        return True

    def _signs_of_a_chord(self, row: list[Mark], staff: int) -> bool:
        """Signs that are the alterations of the first chord after them, not a key signature: the first head of the pentagrama stands within :data:`KEY_TIME_SS` of the last
        sign, and each sign stands at the height of its own head of that chord (P009: a natural, a natural, a flat and a flat before the chord Bb3 E4 G4 Bb4 after a barline,
        read as a key change to one flat; 8 such rows on 136 real pages, each the signs of a chord on the print, and none of the 30 real key changes)."""
        if not row:
            return False
        sp = self.sp
        heads = [self.sym.heads[i] for i in self.head_ids if self.sym.heads[i].staff == staff]
        last = max(m.x for m in row)
        first = min((h.x for h in heads if h.x > last), default=None)
        if first is None or first - last > KEY_TIME_SS * sp:
            return False
        chord = [h for h in heads if first - 0.1 * sp <= h.x <= first + CHORD_COLUMN_SS * sp]
        offers = sorted((abs(h.y - m.y - SIGN_DROP.get(m.cls, 0.0) * sp), a, b) for a, m in enumerate(row) for b, h in enumerate(chord)
                        if h.x - m.x >= 0.3 * sp and abs(h.y - m.y - SIGN_DROP.get(m.cls, 0.0) * sp) <= SIGN_DY2_SS * sp)
        signs, used = set(), set()
        for _, a, b in offers:
            if a not in signs and b not in used:
                signs.add(a)
                used.add(b)
        return len(signs) == len(row)

    def start_key(self, clefs: dict[int, str], clef_marks: dict[int, list[Mark]]) -> tuple[int, list[Mark]]:
        """The key signature at the start of the system: the two pentagramas repeat it, so the longer reading wins, and on a tie the key in force."""
        signs = [m for m in self.marks if m.cls in ALTER]
        rows = []
        self.key_zone = []
        for s in self.staffs:
            hand = self.hand[s]
            first = clef_marks[hand][0] if clef_marks[hand] and clef_marks[hand][0].x - self.x0 < 8 * self.sp else None
            start = first.x if first is not None else self.x0
            heads = [self.sym.heads[i].x for i in self.head_ids if self.sym.heads[i].staff == s and self.sym.heads[i].x > start]
            first_head = min(heads, default=self.x1)
            clef = _clef_of(first) if first is not None else clefs[hand]
            rows.append(self._row(s, signs, start, clef, first_head))
        if not rows:
            return self.state.key, []
        if len({k for _, k in rows}) > 1:
            # the two pentagramas repeat the key: a sign past the end of the shorter row that stands just before a head at its height is the alteration of the first note
            # (Etudes p. 33: the flat of Fb4 after six flats; Mazurkas pp. 29, 37, 142, Minor works p. 19, Preludes p. 43: the sharp or flat of the first bass note)
            short = min(abs(k) for _, k in rows)
            for n, (s, (kept, k)) in enumerate(zip(self.staffs, rows)):
                while abs(k) > short and len(kept) == abs(k) and self._signs_of_a_chord(kept[-1:], s):
                    self.checks["sign of a first note after the key signature"] += 1
                    kept, k = kept[:-1], k - (1 if k > 0 else -1)
                rows[n] = (kept, k)
        if len({k for _, k in rows}) > 1 and all(k * self.state.key >= 0 and abs(k) <= abs(self.state.key) for _, k in rows):
            # the two pentagramas repeat the key, so when they differ a sign was missed, and the key in force explains both (Concerto 1 p. 35: B and E not seen in one, B in the other)
            self.checks["key rows differ"] += 1
            return self.state.key, self.key_zone
        best = max(abs(k) for _, k in rows)
        keys = {k for _, k in rows if abs(k) == best}
        key = self.state.key if self.state.key in keys else next(iter(keys))
        if best == 0:
            key = 0
        used = [m for row, k in rows for m in row if k == key or (k * key > 0)]
        # the row of the other pentagrama can stop early at a missed sign: signs past it in the same zone are still the key signature
        for row, k in rows:
            if k != key and abs(k) < abs(key):
                self.checks["key rows differ"] += 1
        return key, used

    def _rows_with_no_barline(self, done: set[int], heads: list[float]) -> list[float]:
        """Where a key can change on a page with no barlines (the app's frames engine, dev9-00196): after a head, with a row of at least three signs before the next one."""
        out = []
        for a, b in zip(heads, heads[1:]):
            n = Counter(m.staff for m in self.marks if m.cls in ALTER and id(m) not in done and a < m.x < b)
            if n and max(n.values()) >= 3:
                out.append(a + 0.1 * self.sp)
        return out

    def key_changes(self, used: list[Mark], clef_at, bars: list[float], start_key: int = 0) -> tuple[list[tuple[float, int]], list[Mark]]:
        """Rows of signs after a barline, with no note just after them. Naturals cancel the old key first."""
        out: list[tuple[float, int]] = []
        taken: list[Mark] = []
        done = {id(m) for m in used}
        heads = sorted(self.sym.heads[i].x for i in self.head_ids)
        free = not any(self.x0 + 3 * self.sp < b for b in bars)
        for b in (self._rows_with_no_barline(done, heads) if free else bars[:-1] if bars and bars[-1] > self.x1 - 3 * self.sp else bars):
            found: dict[int, tuple[list[Mark], int, int]] = {}
            nxt = next((x for x in heads if x > b), self.x1)
            for s in self.staffs:
                row = sorted((m for m in self.marks if m.cls in ALTER and m.staff == s and id(m) not in done and b < m.x < nxt), key=lambda m: m.x)
                if not row or row[0].x - b > 10 * self.sp:
                    continue
                if self._signs_of_a_chord(row, s):
                    continue  # the signs of the first chord after the barline (P009)
                # naturals cancel the old key first, then come the new signs; a sign after them belongs to a note
                nat = [m for m in row if m.cls == "acc_natural"]
                family = next((m.cls for m in row if m.cls in ("acc_sharp", "acc_flat")), None)
                rest = []
                for m in row:
                    if m.cls == family and (not rest or m.x - rest[-1].x <= KEY_GAP_SS * self.sp):
                        rest.append(m)
                    elif rest:
                        break
                if rest:
                    nat = [m for m in nat if m.x < rest[0].x]
                elif nat and nxt - nat[-1].x < 2.0 * self.sp:
                    nat = nat[:-1]
                keep = nat + rest
                if not keep or (nxt - keep[-1].x < KEY_TIME_SS * self.sp and len(keep) == 1):
                    continue  # one sign just before its note
                clef = clef_at(self.hand[s], b + self.sp)
                steps = [(m.cls, self.ps.step(m.staff, m.x, m.y + SIGN_DROP.get(m.cls, 0.0) * self.sp)) for m in rest]
                key = key_of_signs(steps, clef)
                rest = rest[:abs(key)]
                keep = nat + rest
                if not rest and not nat:
                    continue
                if not rest and not self._cancels(nat, start_key if not out else out[-1][1], clef):
                    continue
                found[s] = (keep, key, len(nat))
            if len(found) == len(self.staffs) or (found and not free and max(len(v[0]) for v in found.values()) >= 2):
                keys = Counter(v[1] for v in found.values())
                key = max(keys, key=lambda k: (abs(k), keys[k]))
                out.append((b, key))
                for v in found.values():
                    taken += v[0]
                    done |= {id(m) for m in v[0]}
        return out, taken

    def _cancels(self, naturals: list[Mark], old: int, clef: str) -> bool:
        """Naturals alone change the key only when they stand on the signs of the old key, and nearly all of them are there."""
        steps = (SHARP_STEPS if old > 0 else FLAT_STEPS)[clef][:abs(old)]
        got = sum(any(abs(self.ps.step(m.staff, m.x, m.y) - s) <= KEY_STEP for s in steps) for m in naturals)
        return old != 0 and got == len(naturals) and got >= abs(old) - 1

    # ---- chords, beams

    def chords(self) -> list[Chord]:
        sym = self.sym
        out: list[Chord] = []
        seen: set[int] = set()
        stems = sorted({s for i in self.head_ids for s in sym.heads[i].stems})
        keep = set(self.head_ids)
        hung = self._on_slanted_stems(keep)
        for si in stems:
            st = sym.stems[si]
            hs = [i for i in st.heads if i in keep] + hung.get(si, [])
            if not hs:
                continue
            seen |= set(hs)
            self._size_of_stem(hs)
            out += self._chords_of_stem(si, st, hs)
        free = [i for i in self.head_ids if i not in seen]
        place = {i: sym.heads[i].x for i in free}
        for i in sorted(free, key=lambda i: sym.heads[i].x):  # heads with no stem side by side on a second stand so only because they cannot stand on one place (Rondeaus p. 97)
            for j in free:
                a, b = sym.heads[i], sym.heads[j]
                if a.staff == b.staff and a.small == b.small and abs(a.step - b.step) == 1 and 0 < b.x - a.x <= SECOND_SS * self.sp:
                    place[j] = place[i]
        for i in free:
            h = sym.heads[i]
            out.append(Chord([i], self.hand[h.staff], place[i], small=h.small))
        return sorted(out, key=lambda c: c.x)

    def _on_slanted_stems(self, keep: set[int]) -> dict[int, list[int]]:
        """A head with no stem of its own that a thin slanted stroke joins to a head of a chord belongs to that chord (user, 2026-11-06: Etudes p. 56). A chord holds a step once, so the second head of
        a fork, the A natural after the A flat, stays a note of its own, and so does a B flat that leads to the B natural of the chord. Gives the heads of each stem."""
        heads, sp = self.sym.heads, self.sp
        out: dict[int, list[int]] = {}
        if self.ps.no_ledgers is None:
            return out
        for i in sorted((i for i in keep if not heads[i].stems and heads[i].kind != "whole"), key=lambda i: heads[i].x):
            h = heads[i]
            near = [j for j in keep if heads[j].stems and heads[j].staff == h.staff and abs(heads[j].x - h.x) <= STROKE_DX_SS * sp and STROKE_DY_SS[0] * sp <= abs(heads[j].y - h.y) <= STROKE_DY_SS[1] * sp]
            for j in sorted(near, key=lambda j: abs(heads[j].x - h.x)):
                si = heads[j].stems[0]
                if self._stroke(h, heads[j]):
                    if all(heads[k].step != h.step for k in self.sym.stems[si].heads + out.get(si, [])):
                        out.setdefault(si, []).append(i)
                    break
        return out

    def _stroke(self, a: Head, b: Head) -> bool:
        """A straight thin line of ink runs from head to head. It leaves each head anywhere along its width, so every line from one width to the other is tried."""
        from scipy import ndimage

        sp = self.sp
        a, b = sorted((a, b), key=lambda h: h.y)
        y0, y1 = int(a.y + 0.45 * sp), int(b.y - 0.45 * sp)
        foot = STROKE_FOOT_SS * sp
        x0 = max(0, int(min(a.x, b.x) - foot - 2))
        crop = self.ps.no_ledgers[y0:y1, x0:int(max(a.x, b.x) + foot + 3)] < 128
        ink = ndimage.binary_dilation(crop, np.ones((3, 3), bool))  # a thin stroke loses pixels where it crosses a staff line
        rows = np.arange(ink.shape[0])
        share = rows / max(len(rows) - 1, 1)
        feet = np.arange(-foot, foot + 1, 0.1 * sp)
        for da in feet:
            for db in feet:
                xs = np.rint(a.x + da + (b.x + db - a.x - da) * share).astype(int) - x0
                if ink[rows, np.clip(xs, 0, ink.shape[1] - 1)].mean() >= STROKE_COVER:
                    return True
        return False

    def _page_head(self) -> float:
        big = [h.width for h in self.sym.heads if h.kind == "black" and not h.small and h.width and h.score >= 0.8]
        return float(np.median(big)) if big else 1.15

    def _size_of_stem(self, hs: list[int]) -> None:
        """The network calls each head alone, and a head on ledger lines can come out big beside a small one on its own stem (Rondeaus p. 96: an octave of decoration notes). Heads of a stem with
        one measure are one size, as in a beam group (:meth:`_sizes`); those that do split are two chords (P058)."""
        heads = self.sym.heads
        if len({heads[i].small for i in hs}) < 2 or not all(heads[i].kind == "black" and heads[i].width for i in hs):
            return
        size = [heads[i].size or heads[i].width for i in hs]
        if max(size) / min(size) < SIZE_SPLIT:
            small = bool(np.median([heads[i].width for i in hs]) <= SIZE_PAGE * self._page_head())
            for i in hs:
                heads[i].small = small

    def _chords_of_stem(self, si: int, st: Stem, hs: list[int]) -> list[Chord]:
        """Big and small heads on one stem are two chords: the head size decides, not the beam (user, 2026-11-04, P058)."""
        heads = self.sym.heads
        out = []
        for small in (False, True):
            part = [i for i in hs if heads[i].small == small]
            if not part:
                continue
            hands = Counter(self.hand[heads[i].staff] for i in part)
            side = -1 if st.up else 1
            normal = [heads[i].x for i in part if (heads[i].x - st.x) * side > 0]
            x = float(np.median(normal)) if normal else st.x + side * 0.62 * self.sp * (0.75 if small else 1.0)
            hand = hands.most_common(1)[0][0]
            ys = [heads[i].y for i in st.heads]
            left, right = [i for i in part if heads[i].x < st.x], [i for i in part if heads[i].x >= st.x]
            if left and right and max(st.levels) and min(ys) - st.top >= TWO_STEMS_SS * self.sp and st.bottom - max(ys) >= TWO_STEMS_SS * self.sp:
                # a stem up and a stem down in one vertical line read as one stem with heads in its middle (P025): the heads on its left hang from the stem up, those on its right from the stem down
                out.append(Chord(left, hand, float(np.median([heads[i].x for i in left])), stem=si, up=True, small=small, end=True))
                out.append(Chord(right, hand, float(np.median([heads[i].x for i in right])), stem=si, up=False, small=small, end=False))
                continue
            # a blanca and a negra can share a stem: they start together, and each one keeps its own figure (P078)
            for kind in sorted({heads[i].kind for i in part}):
                out.append(Chord([i for i in part if heads[i].kind == kind], hand, x, stem=si, up=st.up, small=small))
        return out

    def _cover(self, xa: float, ya: float, xb: float, yb: float) -> float:
        """Share of the line that lies on beam ink, with the best small shift up or down."""
        m = self.beam_mask
        n = max(4, int((xb - xa) / 2))
        xi = np.minimum(np.maximum(np.linspace(xa, xb, n).astype(int), 0), m.shape[1] - 1)
        yi = np.minimum(np.maximum((np.linspace(ya, yb, n) + COVER_SHIFTS * self.sp).astype(int), 0), m.shape[0] - 1)
        on = m[yi, xi]
        third = max(1, n // 3)
        # all along the span: a beam that starts past the first third belongs to a later stem (P051: a span of 76 % over the end of one group and the next group)
        whole = 2 * np.minimum(on[:, :third].sum(1), on[:, -third:].sum(1)) >= third
        return float(on[whole].sum(1).max()) / n if whole.any() else 0.0

    def _reaches(self, node: tuple, end: float, xa: float, ya: float, xb: float, yb: float) -> bool:
        y = ya + (yb - ya) * (self.sym.stems[node[0]].x - xa) / max(xb - xa, 1e-6)
        return abs(end - y) <= 0.6 * self.sp

    def _span_count(self, xa: float, ya: float, xb: float, yb: float, top: bool, thick: float, small: bool = False) -> int:
        """How many beams go from one stem to the next: the runs of beam ink down a few columns of the span, counted with the thickness of one beam of this page, so a
        thick beam is one beam and two beams that print as one band are two. Between small notes, bands with white between them in most columns are beams however thin (Scherzos p. 45), but not a pentagrama
        line beside the beams, which a speck joins to the mask (Piano concerto 1 p. 15)."""
        m, sp = self.beam_mask, self.sp
        got, apart = [], []
        for f in (0.2, 0.35, 0.5, 0.65, 0.8):
            x = int(xa + f * (xb - xa))
            y = ya + f * (yb - ya)
            a, b = (int(y - 0.7 * sp), int(y + 4.0 * sp)) if top else (int(y - 4.0 * sp), int(y + 0.7 * sp))
            col = m[max(0, a):max(0, b), min(x, m.shape[1] - 1)]
            col = col if top else col[::-1]
            d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))

            rows = [float(np.interp(x, g.xs, g.ys[k])) for g in self.ps.pentagramas if g.x0 <= x <= g.x1 for k in range(5)] if small else []
            lines = [r - max(0, a) if top else max(0, b) - r for r in rows]
            line = self.ps.thickness + 2

            def bands(least: float) -> list[tuple[int, int]]:
                runs, last = [], 1.3 * sp
                for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
                    if any(q - line <= g <= q + 1 for g in lines) and (q - p <= line or q - p >= 1.25 * (self.sym.beam_thick or 0.5 * sp)):
                        q -= line  # a pentagrama line, alone or against a beam
                    if q - p < least * sp:
                        continue
                    if p > last:
                        break
                    runs.append((int(p), int(q)))
                    last = q + 0.65 * sp
                return runs

            got.append(_count(bands(BEAM_MIN_SS), thick, sp, None if small else self.sym.beam_gap))
            apart.append(len(bands(SMALL_BEAM * BEAM_MIN_SS)))
        # a beam goes from stem to stem: one that stands at the end of the span only is the short beam of one of them, however long it is drawn (Verovio: 70 % of a span)
        n = max(1, min(int(np.median(got)), got[0], got[-1]))
        return max(n, int(np.median(apart))) if small else n

    def _ends(self, s: int) -> list[bool]:
        """The free ends of a stem, True for the top one: a beam can start only where no head stands. In P058 a stem has a big head in its middle, and a beam at each end."""
        st = self.sym.stems[s]
        ys = [self.sym.heads[i].y for i in st.heads]
        out = []
        if min(ys) - st.top >= FREE_END_SS * self.sp:
            out.append(True)
        if st.bottom - max(ys) >= FREE_END_SS * self.sp:
            out.append(False)
        return out or ([bool(st.up)] if st.up is not None else [])

    def _beam_end(self, st: Stem, top: bool, thick: float, inner: bool = False) -> float:
        return self._beam_ends(st, top, thick, inner)[0]

    def _beam_ends(self, st: Stem, top: bool, thick: float, inner: bool = False) -> list[float]:
        """The middle of the outermost beam on a stem end. A stem can pass its beam by almost a staff space (P032), so the end of the stem is only where to start looking. Only a band as
        thick as a beam counts: the tip of an accent (P044) and the line of a tuplet bracket (P023, P015) reach the mask too, and they would pull the line off its beam."""
        sp, m = self.sp, self.beam_mask
        tip = st.top if top else st.bottom
        xa, xb = max(0, int(st.x - 0.6 * sp)), int(st.x + 0.6 * sp) + 1
        ya, yb = (int(tip - 0.3 * sp), int(tip + 1.5 * sp)) if top else (int(tip - 1.5 * sp), int(tip + 0.3 * sp))
        ya = max(0, ya)
        rows = m[ya:max(0, yb), xa:xb].sum(1) >= 0.2 * sp
        if not rows.any() and st.heads and self._on_a_barline(st, tip):  # the stem runs on along the barline, past its beam (Scherzos p. 45): the beam stands between the heads and the tip
            ys = [self.sym.heads[i].y for i in st.heads]
            ya, yb = (max(0, int(tip)), int(min(ys))) if top else (int(max(ys)), int(tip))
            rows = m[ya:max(0, yb), xa:xb].sum(1) >= 0.2 * sp
        if not rows.any():  # a thin stem can stop short of the end of its beam (dev9-00104, 00247); a beam that goes on past it belongs to other stems (P069)
            ya, yb = (max(0, int(tip - BEAM_PAST_TIP_SS * sp)), ya) if top else (yb, int(tip + BEAM_PAST_TIP_SS * sp))
            band = m[ya:max(0, yb)]
            x, r = int(st.x), int(0.4 * sp)
            if not (band[:, max(0, x - 3 * r):max(0, x - r)].any() and band[:, x + r:x + 3 * r].any()):
                rows = band[:, xa:xb].sum(1) >= 0.2 * sp
            top = not top  # the band nearest to the tip
        if not rows.any():
            return [tip + (thick / 2 if not top else -thick / 2)]
        d = np.diff(np.concatenate([[0], rows.astype(np.int8), [0]]))
        runs = [(int(p), int(q)) for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])]
        good = [r for r in runs if r[1] - r[0] >= BEAM_END_THICK * thick] or runs
        if inner:  # the band on the far side of the tip
            p, q = good[-1] if top else good[0]
            return [float(ya + q - 1) - thick / 2 if top else float(ya + p) + thick / 2]
        # the outermost band first; an accent can touch the end of the stem, thick as a beam (Polonaises p. 20), so the bands further in stay possible
        return [float(ya + p) + thick / 2 if top else float(ya + q - 1) - thick / 2 for p, q in (good if top else good[::-1])]

    def _on_a_barline(self, st: Stem, tip: float) -> bool:
        """The end of this stem lies on a barline: stem and barline print as one stroke, so the end of the stroke says nothing about the stem."""
        return any(abs(x - st.x) <= BAR_STEM_SS * self.sp and a <= tip <= b for x, a, b in self.sym.barlines)

    def _stub(self, s: int, top: bool, sides: tuple[int, ...] = (-1, 1)) -> int:
        """Beams beside a stem at one end: a short beam (of a dotted figure) stands on one side only."""
        st = self.sym.stems[s]
        if not sides:
            return 0
        if st.up == top:
            return max(st.levels[side > 0] for side in sides)  # measured with the thickness of the beams of the page
        st = replace(st, up=top)
        return max(_count(_runs_at_tip(self.beam_mask, st, side, self.sp), 0.5 * self.sp, self.sp) for side in sides)

    def _beam_line(self, n: tuple, beside: dict[tuple, dict[int, tuple]], end: dict[tuple, float]) -> float | None:
        """The middle of the outermost beam of a group at the stem of node ``n``, from two other stems of the group: the stems before and after it (P016, the
        triplets of dev9), or the next two on one side (P017, the first stem). None in a group of two stems."""
        x = self.sym.stems[n[0]].x
        same = lambda o: o is not None and o[1] == n[1] and self.sym.stems[o[0]].up == self.sym.stems[n[0]].up  # a stem from the other side of the beam ends on its other edge
        nb = {k: o for k, o in beside.get(n, {}).items() if same(o)}
        pairs = [(nb[-1], nb[1])] if -1 in nb and 1 in nb else []
        for side in (-1, 1):
            o = nb.get(side)
            o2 = beside.get(o, {}).get(side) if o is not None else None
            if same(o2):
                pairs.append((o, o2))
        if not pairs:
            return None
        p, q = pairs[0]
        x1, x2 = self.sym.stems[p[0]].x, self.sym.stems[q[0]].x
        return end[p] + (end[q] - end[p]) * (x - x1) / (x2 - x1 if x2 != x1 else 1e-6)

    def _tip_levels(self, s: int, n: tuple, sides: tuple[int, ...], inner: tuple[int, ...], beside: dict[tuple, dict[int, tuple]], end: dict[tuple, float]) -> int:
        """Beams beside a stem at its tip. The outermost beam of a group joins all its stems, and a short beam stands inside it, nearer the heads; so ink that
        touches the tip from outside the line of that beam (:meth:`_beam_line`) is no beam: the hook of a tuplet bracket (P017), the foot of a tuplet digit
        over a triplet (dev9), a slur. The runs at the tip outside the run that holds the line are left out. Where the line is known, only a digit on the
        heads' side of the tip cancels the short beam of its side (``inner``: a fingering over the beam leaves the short beam under it, Polonaises p. 105);
        where it is not, any digit near the tip does (``sides``, :meth:`_free_sides`, P023)."""
        st, sp, m = self.sym.stems[s], self.sp, self.beam_mask
        thick = self.sym.beam_thick or 0.5 * sp
        y = self._beam_line(n, beside, end)
        if y is None:
            return max((st.levels[side > 0] for side in sides), default=0)
        tip = st.top if st.up else st.bottom
        a = max(0, int(tip - 0.6 * sp)) if st.up else max(0, int(tip - min(4.5 * sp, st.bottom - st.top)))
        b = min(m.shape[0], int(tip + 0.6 * sp))
        edge = y - thick / 2 if st.up else y + thick / 2  # the outer edge of the outermost beam
        tol = TIP_EDGE_SS * sp
        out = 0
        for side in inner:
            k = 1 if side > 0 else 0
            runs = _runs_at_tip(m, st, side, sp, (0.3, 0.5))
            rows = [(a + p, a + q) if st.up else (b - q, b - p) for p, q in runs]
            if not any(r0 - tol <= y <= r1 + tol for r0, r1 in rows):
                out = max(out, st.levels[k])  # no run holds the line: it says nothing here
                continue
            cut = [(max(r0, int(edge - tol)), r1) if st.up else (r0, min(r1, int(edge + tol))) for r0, r1 in rows]
            cut = [(r0, r1) for r0, r1 in cut if r1 - r0 >= BEAM_MIN_SS * sp * (0.65 if st.small else 1.0)]
            out = max(out, _count(cut, thick, sp, None, not st.small))
        return out

    def _free_sides(self, s: int, top: bool, inner: bool = False) -> tuple[int, ...]:
        """The sides of this stem end with no digit: the ink of a tuplet number against the beam reads as a short beam (P023). A digit beside the stem leaves the other side free: the fingering 3
        left of a first stem, read as a tuplet number, does not touch the short beam on its right (Etudes p. 73)."""
        st, sp = self.sym.stems[s], self.sp
        tip = st.top if top else st.bottom
        # ``inner``: only a digit on the heads' side of the tip: a short beam stands inside the beams, so a digit beyond the tip (a fingering over the beam, Polonaises p. 105)
        # does not touch it, and its own ink at the tip is left out by :meth:`_tip_levels`
        inside = (lambda m: m.y > tip - DIGIT_OUT_SS * sp) if top else (lambda m: m.y < tip + DIGIT_OUT_SS * sp)
        near = [m.x - st.x for m in self.marks if m.cls == "tuplet_number" and abs(m.x - st.x) <= DIGIT_DX_SS * sp and abs(m.y - tip) <= DIGIT_DY_SS * sp and (inside(m) or not inner)]
        return tuple(side for side in (-1, 1) if not any(side * dx > -DIGIT_HALF_SS * sp for dx in near))

    def beam_groups(self, chords: list[Chord]) -> list[Chord]:
        """Stems joined by a beam, in place: ``Chord.beam`` and ``Chord.level``. The line goes from tip to tip, so a stem of the other line of music
        under the beam is passed over; the number of beams of a span is counted on that same line, which reads a stem from the two sides it shares
        with its neighbours instead of from the few pixels beside it (phase 7: 94 % from one stem)."""
        sym, sp = self.sym, self.sp
        by_stem: dict[int, list[Chord]] = {}
        for c in chords:
            if c.stem is not None:
                by_stem.setdefault(c.stem, []).append(c)
        ids = sorted(by_stem, key=lambda s: sym.stems[s].x)
        nodes = [(s, top) for s in ids for top in self._ends(s)]
        thick = sym.beam_thick or 0.5 * sp
        ends = {n: self._beam_ends(sym.stems[n[0]], n[1], thick) for n in nodes}
        end = {n: v[0] for n, v in ends.items()}
        left: dict[tuple, int] = {}
        right: dict[tuple, int] = {}
        next_to: dict[tuple, dict[int, tuple]] = {}  # node -> side -> the node of the stem beside it on that side, in its group
        parent = {n: n for n in nodes}

        def find(a: tuple) -> tuple:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        for i, a in enumerate(nodes):
            sa = sym.stems[a[0]]
            for b in nodes[i + 1:]:
                sb = sym.stems[b[0]]
                if sb.x - sa.x > SPAN_MAX_SS * sp:
                    break
                tiny = all(c.small for k in (a[0], b[0]) for c in by_stem[k])  # small notes of a run stand closer than big ones (Etudes p. 95)
                if by_stem[a[0]][0].hand != by_stem[b[0]][0].hand and (sa.flags and not sa.ink_flags or sb.flags and not sb.ink_flags):
                    continue  # a stem with its own flag only touches the beam of the other hand (Etudes p. 29, Nocturnes p. 29)
                if b[0] == a[0] or sb.x - sa.x < (SPAN_SMALL_SS if tiny else SPAN_MIN_SS) * sp or b in left:
                    continue
                xa, xb = sa.x + 0.25 * sp, sb.x - 0.25 * sp
                big = not any(c.small for k in (a[0], b[0]) for c in by_stem[k]) and min(max(sa.levels), max(sb.levels)) <= 1
                pair = next(((p, q) for p in (ends[a] if big else ends[a][:1]) for q in (ends[b] if big else ends[b][:1]) if self._cover(xa, p, xb, q) >= SPAN_COVER), None)
                if pair is None and a[1] != b[1]:  # stems from both sides of a beam: the outermost beam of one is the innermost of the other (dev9-00214)
                    q = self._beam_end(sb, b[1], thick, inner=True)
                    if q != end[b] and self._cover(xa, end[a], xb, q) >= SPAN_COVER:
                        pair = end[a], q
                if pair is None:
                    continue
                if any(self._reaches(m, end[m], sa.x, pair[0], sb.x, pair[1]) for m in nodes[i + 1:] if sa.x < sym.stems[m[0]].x < sb.x and not (sym.stems[m[0]].flags and not sym.stems[m[0]].ink_flags)):
                    continue  # a stem between them ends on this line and has no beam to the first: two groups side by side, not one beam
                n = self._span_count(xa, pair[0], xb, pair[1], a[1], SMALL_BEAM * thick if tiny else thick, tiny)  # the beams of small notes are thin: two of them print as one band
                right[a] = n
                left[b] = n
                next_to.setdefault(a, {})[1] = b
                next_to.setdefault(b, {})[-1] = a
                parent[find(a)] = find(b)
                break
        groups: dict[tuple, list[tuple]] = {}
        for n in nodes:
            if n in left or n in right:
                groups.setdefault(find(n), []).append(n)
        self._sizes(groups, by_stem)
        ids_of: dict[tuple, int] = {}
        for g in groups.values():
            root = find(g[0])
            ids_of[root] = len(ids_of)
        for s in ids:
            joined = [n for n in nodes if n[0] == s and find(n) in ids_of and (n in left or n in right)]
            for c in by_stem[s]:
                mine = [n for n in joined if c.end is None or n[1] == c.end]
                if not mine:
                    # short straight beams on a stem with no partner work as flags; at the end of a system they are a beam that goes on in the next one (E03, E04)
                    st = sym.stems[s]
                    c.level = max(st.flags, *st.levels) if c.end is None else st.flags if c.end == st.up else st.far_flags
                    c.bare = c.end is None and (st.ink_flags or (not st.flags and max(st.levels) > 0))
                    if not st.flags and max(st.levels) and c.end is None and self.x1 - st.x <= OPEN_BEAM_SS * self.sp:
                        c.beam = 2 * (len(ids_of) + s) + (1 if c.small else 0)
                    continue
                n = mine[0]
                if len(mine) > 1:  # two beams on a stem: each size of head keeps the beam of its own size
                    n = max(mine, key=lambda m: sum(x.small == c.small for k in groups[find(m)] for x in by_stem[k[0]]))
                lv = max(left.get(n, 0), right.get(n, 0))
                c.span_level = lv
                sides = self._free_sides(s, n[1])
                stub = self._tip_levels(s, n, sides, self._free_sides(s, n[1], inner=True), next_to, end) if sym.stems[s].up == n[1] else self._stub(s, n[1], sides)
                c.level = max(lv, min(stub, lv + 2))
                c.one_band = c.level > lv and sym.stems[s].up == n[1] and not any(len(_runs_at_tip(self.beam_mask, sym.stems[s], side, sp, (0.3, 0.5))) > 1 for side in sides)
                c.beam = 2 * ids_of[find(n)] + (1 if c.small else 0)
        return sorted([c for c in chords if c.stem is None] + [c for cs in by_stem.values() for c in cs], key=lambda c: c.x)

    def _sizes(self, groups: dict[tuple, list[tuple]], by_stem: dict[int, list[Chord]]) -> None:
        """Small or big, per beam group: the heads of one beam are compared with each other, which is what P058 asks. Where they split in two widths, the width decides;
        where they do not, all of them are one size. A head between two sizes can read either way one by one (P023: 8 small, 7 big in one run)."""
        heads = self.sym.heads
        page = self._page_head()
        for g in groups.values():
            ids = sorted({i for s, _ in g for c in by_stem[s] for i in c.heads if heads[i].kind == "black" and heads[i].width})
            if len(ids) < 3 or len({heads[i].small for i in ids}) == 1:
                continue
            w = np.array([heads[i].width for i in ids])
            size = np.array([heads[i].size or heads[i].width for i in ids])  # a row through a head can run along the tips of its ledger line (P058): its ink cannot
            o = np.sort(size)
            gaps = o[1:] / np.maximum(o[:-1], 1e-6)
            k = int(np.argmax(gaps))
            if gaps[k] >= SIZE_GAP and min(k + 1, len(o) - k - 1) >= 1 and o[k + 1:].mean() / o[:k + 1].mean() >= SIZE_SPLIT and o[k + 1:].mean() > SIZE_PAGE * page:
                cut = (o[k] + o[k + 1]) / 2
                for i in ids:
                    heads[i].small = bool((heads[i].size or heads[i].width) <= cut)
            else:
                small = bool(np.median(w) <= SIZE_PAGE * page)
                if not small and gaps[k] >= SIZE_GAP and o[k + 1:].mean() / o[:k + 1].mean() >= SIZE_SPLIT:
                    for i in ids:  # a decoration note under the beam of big notes looks like a head drawn small in a line (dev9-00034): only the length of the bar tells them apart
                        heads[i].cue = heads[i].small and (heads[i].size or heads[i].width) <= o[k]
                for i in ids:
                    heads[i].small = small
        for s, cs in list(by_stem.items()):
            hs = sorted({i for c in cs for i in c.heads})
            if not any(heads[i].small != c.small for c in cs for i in c.heads):
                continue
            again = self._chords_of_stem(s, self.sym.stems[s], hs)
            cs[:] = again

    def _no_half_on_a_beam(self, chords: list[Chord]) -> list[Chord]:
        """A hollow head the network doubts, on the stem of a beam, beside black heads, is a digit of a fingering (Preludes p. 20: a 2 under a chord). A sure one is a blanca: a beam can have one (the user, Waltzes p. 73)."""
        heads = self.sym.heads
        black = {c.stem for c in chords if c.stem is not None and heads[c.heads[0]].kind == "black"}
        wrong = [c for c in chords if c.beam is not None and c.stem in black and heads[c.heads[0]].kind != "black" and heads[c.heads[0]].score < HEAD_ON_BEAM]
        kept = [c for c in chords if c not in wrong]
        held = {i for c in kept for i in c.heads}
        for c in wrong:
            self.checks["hollow head on a beam"] += 1
            self.head_ids = [i for i in self.head_ids if i not in c.heads or i in held]  # on a stem of its own too, it is a head
        return kept

    def _stems_in_line(self, chords: list[Chord]) -> None:
        """A stem up and a stem down in one vertical line, with heads on one step or a second: the heads stand side by side only because they cannot stand on one place, and they sound together
        (Waltzes p. 73, Polonaises p. 89). Two such stems can print as one stroke, split by :meth:`_chords_of_stem` (the user, Polonaises p. 121)."""
        sym, sp = self.sym, self.sp
        up = [c for c in chords if c.up is True and c.stem is not None and not c.small]
        down = [c for c in chords if c.up is False and c.stem is not None and not c.small]
        for a in up:
            for b in down:
                if a.hand == b.hand and abs(sym.stems[a.stem].x - sym.stems[b.stem].x) <= STEMS_IN_LINE_SS * sp and a.x != b.x \
                        and min(abs(sym.heads[i].step - sym.heads[j].step) for i in a.heads for j in b.heads) <= 1:
                    a.x = b.x = (a.x + b.x) / 2

    def figures(self, chords: list[Chord]) -> None:
        for c in chords:
            kinds = Counter(self.sym.heads[i].kind for i in c.heads)
            kind = kinds.most_common(1)[0][0]
            sure = max(self.sym.heads[i].score for i in c.heads if self.sym.heads[i].kind == kind) >= HEAD_UNSURE  # a hollow head the network doubts can be a black one (Piano concerto 2 p. 3, 0.58): its stem may still decide
            if kind == "whole":
                c.figure = 1
                c.hollow = 1 if sure else 0
            elif kind == "half":
                c.figure = 2
                c.hollow = 2 if sure else 0
            else:
                if c.small and c.stem is not None and c.beam is None and c.level == 0:
                    c.level, c.plain = 1, True  # a small note with a stem has a flag at least: the stroke of an acciaccatura hides it from the network (Waltzes p. 43)
                c.figure = 4 * 2 ** c.level
                c.more_flags = c.beam is None and c.stem is not None and self.sym.stems[c.stem].more_flags

    # ---- dots

    def dots(self, chords: list[Chord]) -> None:
        """A dot belongs to the chord of the head on its left, at its height or one staff step away. Each chord takes the dots of its heads."""
        heads = self.sym.heads
        sp = self.sp
        dots = sorted((m for m in self.marks if m.cls == "dot"), key=lambda m: m.x)
        of_head: dict[int, list[Chord]] = {}
        for c in chords:
            for i in c.heads:
                of_head.setdefault(i, []).append(c)
        counts: Counter = Counter()
        xs = np.array([heads[i].x for i in self.head_ids]) if self.head_ids else np.zeros(0)
        for d in dots:
            over = len(xs) and np.abs(xs - d.x).min() < DOT_CLEAR_SS * sp and any(abs(heads[i].x - d.x) < DOT_CLEAR_SS * sp and abs(heads[i].y - d.y) < 2.5 * sp for i in self.head_ids)
            # a dot over a head is staccato, unless it stands where the dot of the head on its left stands: then the head under it is of another line of music (E06)
            owner = any(DOT_NEAR_SS[0] * sp <= d.x - heads[i].x <= DOT_NEAR_SS[1] * sp and abs(d.y - heads[i].y) <= DOT_DY_SS * sp for i in self.head_ids)
            if over and not owner:
                self.checks["dot over a head"] += 1  # staccato: it stands over or under a head, never after one
                continue
            if any(m.cls in ALTER and abs(m.x - d.x) <= DOT_IN_SIGN_DX_SS * sp and abs(m.y - d.y) <= DOT_IN_SIGN_DY_SS * sp for m in self.marks):
                self.checks["dot in a sign"] += 1
                continue
            if any(m.cls in DIGITS and abs(m.x - d.x) <= DOT_IN_DIGIT_DX_SS * sp and abs(m.y - d.y) <= DOT_IN_DIGIT_DY_SS * sp for m in self.marks):
                self.checks["dot in a digit"] += 1  # the round end of a 3 that hangs beside the chord of the other hand (regression-00057 at 24 px per staff space: a dotted corchea that broke the vote of the bar)
                continue
            best, cost = None, 1e9
            for i in self.head_ids:
                h = heads[i]
                dx, dy = d.x - h.x, abs(d.y - h.y)
                if not 0.5 * sp <= dx <= DOT_REACH_SS * sp or dy > DOT_DY_SS * sp:
                    continue
                k = dx + 2.0 * dy
                if k < cost:
                    best, cost = i, k
            if best is None:
                self.checks["dot without head"] += 1
                continue
            cs = of_head.get(best, [])
            if len(cs) > 1:  # a head of two stems: the dot goes to the longer figure; of two equal ones, to the chord with fewer heads, since each head of a dotted chord has its dot (P069)
                cs = sorted(cs, key=lambda c: (c.figure, len(c.heads)))[:1]
            for c in cs:
                counts[(id(c), round(d.y / (0.3 * sp)))] += 1
            self.dot_x[best] = min(self.dot_x.get(best, d.x), d.x)
        per: Counter = Counter()
        for (cid, _), n in counts.items():  # the dots of a chord stand one per head; two at one height, side by side, are a double dot (P069)
            per[cid] = max(per[cid], n)
        for c in chords:
            c.dots = min(per.get(id(c), 0), 2)

    # ---- alterations

    def alterations(self, skip: set[int]) -> None:
        """Each sign goes to the head at its height on its right: the nearest one, then the next nearest when two signs want one head (staggered columns)."""
        heads = self.sym.heads
        sp = self.sp
        signs = [m for m in self.marks if m.cls in ALTER and id(m) not in skip]
        signs = self._double_flats(signs)
        offers = []
        for k, m in enumerate(signs):
            y = m.y + SIGN_DROP.get(m.cls, 0.0) * sp
            for i in self.head_ids:
                h = heads[i]
                dx, dy = h.x - m.x, abs(h.y - y)
                if 0.3 * sp <= dx <= SIGN_REACH_SS * sp and dy <= SIGN_DY2_SS * sp:
                    offers.append((dy > SIGN_DY_SS * sp, dx + 3.0 * dy, k, i))
        offers.sort()
        given: dict[int, int] = {}  # sign -> head
        for _, _, k, i in offers:
            if k in given or i in self.sign_of:
                continue
            self.sign_of[i] = ALTER[signs[k].cls]
            given[k] = i
        self._uncross(signs, given)
        used_sign = set(given)
        self.checks["sign without head"] += len(signs) - len(used_sign)

    def _uncross(self, signs: list[Mark], given: dict[int, int]) -> None:
        """The signs of one chord stand in the order of its heads: a sign higher than another never belongs to a lower head of that chord. Given one at a time, the nearer sign
        can take the head of the other one (P009: the flat of Bb4 stands nearer in x to the A4 of the second A4 Bb4, so it took the A4, and the natural of the A4 took the
        Bb4; Mazurkas p. 115: a natural and a sharp before the second D4 E4). Two such signs swap heads, when each one then stands at the height of its new head."""
        heads, sp = self.sym.heads, self.sp

        def y(k: int) -> float:
            return signs[k].y + SIGN_DROP.get(signs[k].cls, 0.0) * sp

        def fits(k: int, i: int) -> bool:
            return abs(heads[i].y - y(k)) <= SIGN_DY2_SS * sp and heads[i].x - signs[k].x >= 0.3 * sp

        for _ in range(len(given)):
            swap = next(((a, b) for a in given for b in given
                         if heads[given[a]].staff == heads[given[b]].staff and abs(heads[given[a]].x - heads[given[b]].x) <= CHORD_COLUMN_SS * sp
                         and y(b) - y(a) >= UNCROSS_SS * sp and heads[given[a]].y - heads[given[b]].y >= UNCROSS_SS * sp and fits(a, given[b]) and fits(b, given[a])), None)
            if swap is None:
                return
            a, b = swap
            given[a], given[b] = given[b], given[a]
            self.sign_of[given[a]], self.sign_of[given[b]] = ALTER[signs[a].cls], ALTER[signs[b].cls]
            self.checks["signs of a chord uncrossed"] += 1

    def _octaves(self, chords: list[Chord]) -> None:
        """Two small heads of a chord an octave apart are one note: the network misses signs in small print, so one printed sharp or flat holds for both (Piano concerto 1 p. 16: A#1 under A#2). A natural does not: a sign misread as one would spread (dev9-00155)."""
        heads = self.sym.heads
        for c in chords:
            if c.small:
                for i in c.heads:
                    for j in c.heads:
                        if self.sign_of.get(i) and j not in self.sign_of and heads[i].staff == heads[j].staff and heads[i].step != heads[j].step and (heads[i].step - heads[j].step) % 7 == 0:
                            self.sign_of[j] = self.sign_of[i]

    def _head_between(self, a: Mark, b: Mark) -> bool:
        """A head between two flats at their height: each flat is the sign of its own note."""
        y = (a.y + b.y) / 2 + SIGN_DROP["acc_flat"] * self.sp
        return any(a.x + 0.2 * self.sp < self.sym.heads[i].x < b.x - 0.2 * self.sp and abs(self.sym.heads[i].y - y) < 1.0 * self.sp for i in self.head_ids)

    def _double_flats(self, signs: list[Mark]) -> list[Mark]:
        """Two flats side by side at one height are one double flat: the network sees them as two (phase 7). Their halves stand up to :data:`DFLAT_WIDE_SS` apart (P014), with
        no head between them; two flats of a chord in seconds stand a step apart in height (0.38 to 0.63 staff spaces on the real pages), so they stay two."""
        out, skip = [], set()
        ordered = sorted(signs, key=lambda m: m.x)
        for a, m in enumerate(ordered):
            if a in skip:
                continue
            pair = None
            if m.cls == "acc_flat":
                pair = next((b for b in range(a + 1, len(ordered)) if b not in skip and ordered[b].x - m.x <= DFLAT_WIDE_SS * self.sp and ordered[b].cls == "acc_flat"
                             and ordered[b].x - m.x >= 0.4 * self.sp and ordered[b].staff == m.staff and abs(ordered[b].y - m.y) < 0.3 * self.sp
                             and not self._head_between(m, ordered[b])), None)
            if pair is None and m.cls == "acc_flat" and self.ps.no_ledgers is not None and second_bowl(self.ps.no_ledgers, m, signs, self.sym.heads, self.sp):
                out.append(Mark("acc_dflat", m.x, m.y, m.score, m.staff))
            elif pair is None:
                out.append(m)
            else:
                skip.add(pair)
                out.append(Mark("acc_dflat", ordered[pair].x, ordered[pair].y, m.score, m.staff))
        return out

    # ---- the whole system

    def prepare(self) -> None:
        """Everything that does not depend on the length of a bar. The next system needs only the clefs and the key this one leaves."""
        state, sp = self.state, self.sp
        clef_marks = self.clef_marks()
        start_clefs = dict(state.clefs)
        for hand, row in clef_marks.items():
            if row and row[0].x - self.x0 < 8 * sp:
                start_clefs[hand] = _clef_of(row[0])

        def clef_at(hand: int, x: float) -> str:
            clef = start_clefs[hand]
            for m in clef_marks[hand]:
                if m.x <= x:
                    clef = _clef_of(m)
            return clef

        bars_x = self.barlines()
        key, used = self.start_key(start_clefs, clef_marks)
        changes, taken = self.key_changes(used, clef_at, bars_x, key)
        skip = {id(m) for m in used + taken}

        def key_at(x: float) -> int:
            k = key
            for bx, kk in changes:
                if bx <= x:
                    k = kk
            return k

        chords = self.chords()
        chords = self.beam_groups(chords)
        chords = self._no_half_on_a_beam(chords)
        for c in chords:
            c.cue = all(self.sym.heads[i].cue for i in c.heads)
        self.figures(chords)
        self._stems_in_line(chords)
        self.dots(chords)
        self.alterations(skip)
        self._octaves(chords)
        rests = self.rests()
        edges = [b for b in bars_x if self.x0 + 3 * sp < b]
        for c in chords:
            c.bar = int(np.searchsorted(edges, c.x))
        for r in rests:
            r.bar = int(np.searchsorted(edges, r.x))
        self.chord_list, self.rest_list, self.edges = chords, rests, edges
        self.clef_at, self.key_at, self.start_clefs, self.clef_rows, self.key = clef_at, key_at, start_clefs, clef_marks, key
        self.clefs_before = dict(state.clefs)
        state.clefs = {h: clef_at(h, self.x1 + sp) for h in (1, 2)}
        state.key = key_at(self.x1 + sp)

    def finish(self) -> SystemRead:
        """The time of the chords, and the notes."""
        solved = rhythm.solve(self.chord_list, self.rest_list, self.sym.heads, self.tuplet_marks(), self.sp, self.state.bar_length, self.edges, self.x1, fixed=self.state.bar_fixed)
        self.checks.update(solved.checks)
        return self.notes(self.chord_list, solved, self.edges, self.clef_at, self.key_at, self.start_clefs, self.clef_rows, self.key)

    def rests(self) -> list[Rest]:
        out = []
        for m in self.marks:
            if not m.cls.startswith("rest"):
                continue
            hand = self.hand[m.staff]
            if m.cls == "rest_long" and any(abs(s.x - m.x) <= REST_ON_STEM_SS * self.sp and s.heads and min(abs(s.top - m.y), abs(s.bottom - m.y)) <= REST_ON_STEM_SS * self.sp for s in self.sym.stems):
                self.checks["flag read as a rest"] += 1  # a thick short flag at the tip of a stem (Polonaises p. 57): no rest stands on a stem
                continue
            if m.cls == "rest_long":
                step = self.ps.step(m.staff, m.x, m.y)
                ln = None if (step % 2) < 1.0 else Fraction(2)
            else:
                ln = Fraction(4, int(m.cls.split("_")[1]))
                if m.cls == "rest_32" and self._rest_hooks(m) >= 4:
                    ln = Fraction(1, 16)  # the network has one class for the shortest rests: the hooks are counted on the ink (P035)
            out.append(Rest(m.x, m.y, hand, ln, self.ps.step(m.staff, m.x, m.y) < 4))
        return sorted(out, key=lambda r: r.x)

    def _rest_hooks(self, m: Mark) -> int:
        """The hooks of a short rest, from its height on the print with no lines: each hook adds a staff space (2.0, 3.1, 3.8 and 5.0 on the dev pages). Ink that touches the rest makes it wide, or
        too tall: then it counts as read."""
        from scipy import ndimage

        sp = self.sp
        r = int(4 * sp)
        y0, x0 = max(0, int(m.y) - r), max(0, int(m.x) - r)
        lab, _ = ndimage.label(self.ps.no_lines[y0:int(m.y) + r, x0:int(m.x) + r] < 128, structure=np.ones((3, 3), bool))
        at = ndimage.distance_transform_edt(lab == 0, return_indices=True)[1][:, int(m.y) - y0, int(m.x) - x0]
        ys, xs = np.where(lab == lab[at[0], at[1]])
        h, w = (ys.max() - ys.min() + 1) / sp, (xs.max() - xs.min() + 1) / sp
        return 4 if REST_64_SS[0] <= h <= REST_64_SS[1] and w <= REST_WIDE_SS else 3

    def tuplet_marks(self) -> list[Mark]:
        out = [m for m in self.marks if m.cls == "tuplet_number"]
        for m in out:
            m.hand = self.hand[m.staff]
        return out

    def find_ties(self, chords: list[Chord], clef_at, starts: list[Fraction] | None = None, sound: list[bool] | None = None) -> dict[int, int]:
        """Ends of ties: {head that does not sound: head where the tie starts}. A curve whose two ends meet two heads on one staff step, with no head of
        that step between them. A small head never starts one: the curve from a decoration note to its main note is a slur (P051)."""
        self.enharmonic: set[int] = set()
        if self.curve_mask is None or not self.use_ties:
            return {}

        sp, heads = self.sp, self.sym.heads
        p = [self.ps.pentagramas[s] for s in self.staffs]
        y0, y1 = int(max(0, min(q.top for q in p) - 7 * sp)), int(max(q.bottom for q in p) + 7 * sp)
        lab, objs = _components(_grown(self.curve_mask[y0:y1]))
        by_d: dict[tuple, list[int]] = {}
        for i in sorted(self.head_ids, key=lambda i: heads[i].x):
            h = heads[i]
            hand = self.hand[h.staff]
            by_d.setdefault((hand, BOTTOM[clef_at(hand, h.x)] + 8 - h.step), []).append(i)
        out: dict[int, int] = {}
        strands: list[tuple[int, int, float, float]] = []  # a curve; one that touches another counts as the arcs inside it (P013, P063)
        pieces: list[tuple[int, int, float, float]] = []  # short curves too: parts of an arc cut by a barline, a stem or a line
        on_lines: set[tuple] = set()  # the pieces that are only a staff line, read as curve where the print breaks it
        whole_of: dict[tuple, tuple] = {}  # an arc between the edge columns of a blob, and the blob read as one arc
        for k, sl in enumerate(objs):
            ys, xs = np.nonzero(lab[sl] == k + 1)
            xa, xb = sl[1].start, sl[1].stop
            arc = (xa, xb, float(ys[xs <= xs.min() + 2].mean()) + sl[0].start + y0, float(ys[xs >= xs.max() - 2].mean()) + sl[0].start + y0)
            flat = self._on_a_line((xa + xb) / 2, sl[0].start + y0 + float(ys.mean()), sl[0].stop - sl[0].start - 2)
            if xb - xa < TIE_MIN_SS * sp:
                pieces.append(arc)
                if flat:
                    on_lines.add(arc)
                continue
            got, found = _strands_ends(lab[sl] == k + 1, TIE_STUB_SS * sp)
            forks = [(xa + a, xa + b, sl[0].start + y0 + ya, sl[0].start + y0 + yb) for a, b, ya, yb in got]
            if not found:
                whole_of.update({f: arc for f in forks})
            forks += [] if found else [arc]  # with no arc between free ends the whole blob stays an arc, as it was
            strands += forks
            if flat:
                on_lines.update(forks)
        # pieces that meet end to end at one height are one arc, whatever their length (E06); most of it must be ink, or it is a row of specks
        whole = list(strands)
        solid = set(strands)  # curves with hardly a gap
        ends = sorted(strands + [a for a in pieces if a[1] - a[0] >= TIE_PIECE_SS * sp])
        grown = [(a, a[1] - a[0], a[1] - a[0], 1, a in on_lines) for a in ends]
        while grown:
            a, ink, top, n, flat = grown.pop()
            for b in ends:
                gap = b[0] - a[1]
                if n < TIE_CHAIN and 0 <= gap <= TIE_LINE_GAP_SS * sp and (gap <= TIE_GAP_SS * sp or self._on_a_line((a[1] + b[0]) / 2, (a[3] + b[2]) / 2, 0)) and abs(a[3] - b[2]) <= 0.7 * sp:
                    c, m, longest, f = (a[0], b[1], a[2], b[3]), ink + b[1] - b[0], max(top, b[1] - b[0]), flat and b in on_lines
                    if c[1] - c[0] >= TIE_MIN_SS * sp and m >= TIE_COVER * (c[1] - c[0]) and longest >= TIE_LONG_SS * sp:
                        whole.append(c)
                        if m >= TIE_SOLID * (c[1] - c[0]):
                            solid.add(c)
                        if f:
                            on_lines.add(c)
                    grown.append((c, m, longest, n + 1, f))
        # the head beside its neighbour in a second: the arc ends at the edge of the chord, not at that head (E06)
        left = {i: min(heads[j].x for j in c.heads) for c in chords for i in c.heads}
        right = {i: max(heads[j].x for j in c.heads) for c in chords for i in c.heads}
        times: dict[int, list[tuple]] = {}
        onsets: dict[int, list[Fraction]] = {1: [], 2: []}
        if starts is not None:
            for c in chords:
                if c.time is not None:
                    onsets[c.hand].append(starts[c.bar] + c.time)
                    for i in c.heads:
                        times.setdefault(i, []).append((starts[c.bar] + c.time, c.length, sound[c.bar], c.hand))

        def lasts(a: int, b: int) -> bool:
            """A tie joins a note to the place where it ends: an arc on two heads of one key with other notes of its line between them is a slur (dev9-00204, 00236). The other line of music can move under a tie."""
            if a not in times or b not in times or not all(t[2] for t in times[a]):
                return True  # a bar that does not add up says nothing about where a note ends (dev9-00167)
            return any(not any(ta + ln <= t < tb for t in onsets[hand]) for ta, ln, _, hand in times[a] for tb, _, _, _ in times[b])

        chord_of = {i: id(c) for c in chords for i in c.heads}
        dot_of = {i: min(self.dot_x[j] for j in c.heads if j in self.dot_x) for c in chords if c.dots for i in c.heads if any(j in self.dot_x for j in c.heads)}  # where the dots of its chord stand
        stacks: dict[tuple, set[float]] = {}  # the heights of the arcs from one chord to the next
        offers, others = [], []
        pairs = [(a, b, False) for group in by_d.values() for a, b in zip(group, group[1:])] + [(a, b, True) for a, b in _one_step(by_d, heads)]
        for n, (xa, xb, ya, yb) in enumerate(whole):
            for a, b, other in pairs:
                ha, hb = heads[a], heads[b]
                if ha.small or hb.x - ha.x < 1.3 * sp or (whole[n] in on_lines and ha.step % 2 == 0):  # the arc of a head on a line leaves the lines; one in a space can run along one (dev9-00009)
                    continue
                ea, eb = xa - right.get(a, ha.x), left.get(b, hb.x) - xb
                inside = ha.x - TIE_END_SS * sp <= xa and ea <= TIE_END_SS * sp and eb <= TIE_END_SS * sp and xb <= hb.x + TIE_END_SS * sp
                if not inside and not (whole[n] in solid and 0 <= min(ea, eb) and max(ea, eb) <= TIE_TOP_END_SS * sp and abs(ea - eb) <= TIE_TOP_SS * sp):
                    continue
                far = max(abs(ya - ha.y), abs(yb - hb.y))
                level = abs(ya - yb) <= TIE_LEVEL_SS * sp and (ya - ha.y) * (yb - hb.y) > 0
                if abs(ya - yb) > max(TIE_LEVEL_SS * sp, TIE_SLOPE * (xb - xa)) or not lasts(a, b):
                    continue
                bulge = self._bulge(xa, xb, ya, yb, ya - ha.y + yb - hb.y)
                straight = bulge < TIE_BULGE_SS * sp
                w = whole_of.get(whole[n])
                if not straight and w is not None and max(abs(w[2] - ya), abs(w[3] - yb)) <= TIE_WHOLE_SS * sp:  # a blob that is flat as one arc is a piece of a
                    straight = self._bulge(*w, w[2] - ha.y + w[3] - hb.y) < TIE_BULGE_SS * sp  # long slur, and so is an arc of its edge columns that ends where it ends:
                    # a thin run at the top of an edge makes that arc look bulged (test7-00157). A mark at an end drags the end of the blob away: then the arc stands alone
                if straight and (abs(ea - eb) > TIE_MIDDLE_SS * sp or self._goes_on(left.get(a, ha.x), ya, -1) or self._goes_on(right.get(b, hb.x), yb, 1, dot_of.get(b))):
                    continue  # seen between two heads, a long slur is nearly straight: the curve goes on past them. A short or thin arc can show only its top, where its ends vanish under the heads of a chord
                if abs(ya - yb) <= TIE_LEVEL_SS * sp and far <= TIE_STACK_SS * sp and not other:
                    stacks.setdefault((chord_of[a], chord_of[b]), set()).add((ya + yb) / 2)
                if (far <= TIE_DY_SS * sp or (far <= TIE_DY_FAR_SS * sp and level)) and not self._passes_chord(chords, a, b):
                    (others if other else offers).append((far + (TIE_OTHER_SIDE if bulge <= -TIE_BULGE_SS * sp else 0.0), n, a, b))  # an arc curves away from its head: of two heads, the one it curves away from is the one
        # one arc ties one head, and as many heads as can have one: arcs of a chord stack like their heads, so the nearest head of each arc alone is not enough (three heads can have two arcs)
        used = _assign(offers, out)
        # as many arcs between two chords as keys they share: each key has its arc, however far the stack pushes it from its head (dev9-00259). One arc over a chord is a slur (P078)
        shared: dict[tuple, list[tuple[int, int]]] = {}
        for group in by_d.values():
            for a, b in zip(group, group[1:]):
                if a in chord_of and b in chord_of:
                    shared.setdefault((chord_of[a], chord_of[b]), []).append((a, b))
        for k, ys in stacks.items():
            ys = sorted(ys)
            if len(shared[k]) > 1 and 1 + sum(q - p >= TIE_ROW_SS * sp for p, q in zip(ys, ys[1:])) >= len(shared[k]):
                out.update({b: a for a, b in shared[k]})
        # a tie between two names of one key (P009: Bb4 to A#4 at an enharmonic change of key): a head one staff step away, on an arc that no tie of one step
        # took. Its key is known only with the names, so ``notes`` keeps it only when both heads play one key: a curve between two keys is a slur
        before = dict(out)
        _assign([o for o in others if o[1] not in used and o[3] not in out and o[2] not in out.values()], out)
        self.enharmonic = {b for b in out if b not in before}
        out.update(self._arrivals([(a[0], a[1], a[3]) for a in strands if a[1] - a[0] >= 1.2 * sp], clef_at))
        return out

    def _passes_chord(self, chords: list[Chord], a: int, b: int) -> bool:
        """A tie joins two notes that follow each other: a chord of their line of music between them shows a slur (Polonaises p. 63)."""
        heads = self.sym.heads
        ends = [c for c in chords if a in c.heads or b in c.heads]
        ups = {c.up for c in ends}
        last = {(c.bar, c.time) for c in ends if b in c.heads}  # a chord that sounds with the end of the tie does not stand between (Polonaises p. 105: a head moved aside by a second)
        return len(ups) == 1 and None not in ups and any(c.hand == ends[0].hand and c.up in ups and not c.small and heads[a].x + self.sp < c.x < heads[b].x - self.sp and (c.bar, c.time) not in last for c in chords if c not in ends)

    def _bulge(self, xa: float, xb: float, ya: float, yb: float, side: float) -> float:
        """How far the middle of a curve stands out of the line between its ends, away from its heads."""
        m, sp = self.curve_mask, self.sp
        out = []
        for f in (0.4, 0.45, 0.5, 0.55, 0.6):
            x = min(int(xa + f * (xb - xa)), m.shape[1] - 1)
            y = ya + f * (yb - ya)
            r0 = max(0, int(y - 1.6 * sp))
            col = m[r0:max(0, int(y + 1.6 * sp)), x]
            d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
            runs = [(p + q - 1) / 2 + r0 for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])]
            if runs:
                want = y + (0.5 if side > 0 else -0.5) * sp
                out.append((min(runs, key=lambda v: abs(v - want)) - y) * (1 if side > 0 else -1))
        return float(np.median(out)) if out else 0.0

    def _goes_on(self, x: float, y: float, way: int, dot: float | None = None) -> bool:
        """Curve ink on the far side of the head at the end of an arc, at its height: the arc is part of something longer, cut by a stem or a head. Past a
        dotted head, only the ink before its dot: a curve that starts at a dotted note starts after the dot, and one that goes on past the note covers the dot's
        place too (P003: the slur that starts after the dotted Bb4 is no rest of the short tie that ends on it)."""
        m, sp = self.curve_mask, self.sp
        a, b = sorted((int(x + way * 0.7 * sp), int(x + way * TIE_ON_SS * sp)))
        if dot is not None and way == 1:
            b = min(b, int(dot - DOT_HALF_SS * sp))
        return b > a and bool(m[max(0, int(y - 0.5 * sp)):max(0, int(y + 0.5 * sp)), max(0, a):max(0, b)].any())

    def _on_a_line(self, x: float, y: float, height: float) -> bool:
        """A flat piece of curve that lies along a staff line is that line, read as a curve where the print breaks it (dev9-00204)."""
        if height > TIE_FLAT_SS * self.sp:
            return False
        for s in self.staffs:
            step = self.ps.step(s, x, y)
            if -0.5 <= step <= 8.5 and abs(step - 2 * round(step / 2)) <= TIE_ON_LINE:
                return True
        return False

    def _arrivals(self, arcs: list[tuple[int, int, float]], clef_at) -> dict[int, int]:
        """Ties that come from the system before (P007, P077): a short arc that ends on a head of the first chord, starts where no head stands, and whose key the last chord of the
        system before holds. The arc of a chord curves outwards, so its end can stand far from its head: arcs and heads are paired one to one, the nearest first. With no system before there is
        nothing to prove a tie, and a slur looks the same (P015, P047). A curve from a decoration note to its main note is a slur (P064)."""
        if not self.state.held:
            return {}
        sp, heads = self.sp, self.sym.heads
        offers = []
        for n, (xa, xb, yb) in enumerate(arcs):
            for i in self._first_heads():
                h = heads[i]
                hand = self.hand[h.staff]
                if (hand, BOTTOM[clef_at(hand, h.x)] + 8 - h.step) not in self.state.held:
                    continue
                dy = abs(yb - h.y)
                if -TIE_END_SS * sp <= xb - h.x <= 0.5 * sp and dy <= TIE_ARC_DY_SS * sp and 1.5 * sp <= h.x - xa and xb - xa <= TIE_ARRIVES_SS * sp \
                        and not any(o.staff == h.staff and xa - sp <= o.x < h.x - 1.2 * sp for o in (heads[j] for j in self.head_ids)):
                    offers.append((dy, n, i))
        out: dict[int, int] = {}
        used: set[int] = set()
        for _, n, i in sorted(offers):
            if n not in used and i not in out:
                used.add(n)
                out[i] = ARRIVES
        return out

    def _first_heads(self) -> list[int]:
        """The heads of the first chord of each pentagrama of the system."""
        out: list[int] = []
        for s in self.staffs:
            mine = [i for i in self.head_ids if self.sym.heads[i].staff == s and not self.sym.heads[i].small]
            if mine:
                x = min(self.sym.heads[i].x for i in mine)
                out += [i for i in mine if self.sym.heads[i].x - x <= 1.5 * self.sp]
        return out

    def octava_of(self, h: Head) -> int:
        sp = self.sp
        for o in self.sym.octavas:
            if o.staff != h.staff:
                continue
            start = o.number[0] if o.number else o.x0
            if start - 0.5 * sp <= h.x <= o.x1 + (0.0 if o.hook else OCTAVA_AFTER_SS * sp):  # a hook is the printed end of the extent
                return o.octaves if o.above else -o.octaves
        return 0

    def notes(self, chords: list[Chord], solved, edges, clef_at, key_at, start_clefs, clef_marks, key) -> SystemRead:
        state, heads, sp = self.state, self.sym.heads, self.sp
        notes: list[Note] = []
        ties: list[Tie] = []
        alter_now: dict[tuple, int] = {}
        bar_now = -1
        beam_ids: dict[int, int] = {}
        starts = solved.bar_starts  # negras from the start of the system
        base = state.time
        tied = self.find_ties(chords, clef_at, starts, [ln == state.bar_length or state.bar_length is None for ln in solved.bar_lengths])
        printed = {id(c): int(np.searchsorted(edges, c.x)) for c in chords}  # a decoration note takes its time from the next bar, and its signs from the bar it is printed in (Preludes p. 18, Polonaises p. 57)
        order = sorted(((c, i) for c in chords for i in c.heads), key=lambda ci: (printed[id(ci[0])], heads[ci[1]].x))
        names: dict[int, tuple] = {}
        for c, i in order:
            if printed[id(c)] != bar_now:
                alter_now, bar_now = {}, printed[id(c)]
            if i in names:
                continue
            h = heads[i]
            hand = self.hand[h.staff]
            clef = clef_at(hand, h.x)
            d = BOTTOM[clef] + 8 - h.step
            name = STEPS[d % 7]
            k = (hand, d)
            if i in tied and i in self.enharmonic and tied[i] in names:
                own = dict(alter_now)
                if self.state.barless:
                    own = {}
                if i in self.sign_of:
                    own[k] = self.sign_of[i]
                alter = own.get(k, _key_alter(key_at(h.x), name))
                first = names[tied[i]]
                if pitch_to_midi(name, alter, d // 7 + self.octava_of(h)) == pitch_to_midi(first[0], first[1], first[2] + first[3]):
                    names[i] = (name, alter, d // 7, self.octava_of(h))  # the same key under another name: it keeps its own name and its sign, which lasts to the barline
                    alter_now = own
                    continue
                del tied[i]  # another key: the curve is a slur
            if i in tied and i in self.sign_of and tied[i] in names and self.sign_of[i] != names[tied[i]][1]:
                del tied[i]  # a tied head keeps its key: another sign shows that the curve is a slur
            if i in tied and tied[i] in names:
                names[i] = names[tied[i]][:2] + (d // 7, self.octava_of(h))  # a tied head keeps its key, and carries no alteration (P077)
                if i in self.sign_of:
                    alter_now[k] = self.sign_of[i]  # a courtesy sign on it still lasts to the barline
                continue
            if tied.get(i) == ARRIVES and state.held and k in state.held:
                names[i] = (name, state.held[k][0], d // 7, self.octava_of(h))  # its alteration stands in the system before
                continue
            if self.state.barless:
                alter_now = {}  # no barline on the whole page, as in the app's frames: no bar for a sign to last to, and the app prints every sign (dev9-00143). A cadenza fills a system, not a page
            if i in self.sign_of:
                alter_now[k] = self.sign_of[i]
            alter = alter_now.get(k, _key_alter(key_at(h.x), name))
            names[i] = (name, alter, d // 7, self.octava_of(h))
        for c in chords:
            if c.time is None:
                continue
            if c.beam is not None:
                beam_ids.setdefault(c.beam, state.next_beam + len(beam_ids))
            t = base + starts[c.bar] + c.time
            for slot_i in c.heads:
                name, alter, octv, ott = names[slot_i]
                h = heads[slot_i]
                n = Note(time=t, staff=self.hand[h.staff], step=name, alter=alter, octave=octv + ott, figure=c.figure, dots=c.dots, tuplet=c.tuplet,
                         beam=beam_ids.get(c.beam), tgroup=c.tgroup, ottava=ott)
                if slot_i in tied:
                    first = None if tied[slot_i] == ARRIVES else next((x for x in chords if tied[slot_i] in x.heads), None)
                    start = base + starts[first.bar] + first.time if first is not None and first.time is not None else None
                    ties.append(Tie(t, self.hand[h.staff], pitch_to_midi(name, alter, octv + ott), start, None if c.grace else written_quarters(n), (h.x, h.y), c.tgroup))
                    _research(ties[-1], slot_i, c, self.sym, name, octv, self.index)
                    continue
                n.trailing = c.trailing
                n.print_small = c.print_small or (c.small and not c.grace)  # like ``at``, not part of the sheet: F1 has no size for a note in time
                n.at = (h.x, h.y)  # where it stands on the page: not part of the sheet; the measures use it to stay inside a passage (phase 9)
                _research(n, slot_i, c, self.sym, name, octv, self.index)
                if c.grace:
                    n.grace = solved.grace_kind.get(id(c), "unacc")
                    n.gslot = solved.grace_slot.get(id(c), 0)
                    n.tuplet = n.tgroup = None
                notes.append(n)
        state.next_beam += len(beam_ids)
        bars = []
        for b in range(len(solved.bar_lengths)):
            ln = solved.bar_lengths[b]
            if ln <= 0:
                continue
            x_at = edges[b - 1] if b else self.x0
            bars.append(Bar(str(state.next_bar), base + starts[b], ln, _meter(ln), key_at(x_at + sp)))
            state.next_bar += 1
        out_changes: list[tuple[Fraction, int, str]] = []
        for hand, row in clef_marks.items():
            for m in row:
                if m.x - self.x0 < 8 * sp:
                    if self.index and _clef_of(m) != self.clefs_before[hand]:
                        out_changes.append((base, hand, _clef_of(m)))
                    continue
                b = int(np.searchsorted(edges, m.x))
                times = sorted((c.time + starts[c.bar] for c in chords if c.time is not None and c.hand == hand and c.x >= m.x), key=float)
                t = times[0] if times else starts[min(b, len(starts) - 1)] + (solved.bar_lengths[min(b, len(solved.bar_lengths) - 1)])
                out_changes.append((base + t, hand, _clef_of(m)))
        total = sum(solved.bar_lengths, Fraction(0))
        state.held = {}
        for hand in (1, 2):
            mine = [c for c in chords if c.hand == hand and not c.grace and c.time is not None]
            if mine:
                x = max(c.x for c in mine)
                for c in mine:
                    if x - c.x <= 1.5 * sp:
                        for i in c.heads:
                            name, alter, octv, ott = names[i]
                            d = BOTTOM[clef_at(hand, heads[i].x)] + 8 - heads[i].step
                            state.held[(hand, d)] = (alter, pitch_to_midi(name, alter, octv + ott))
        read = SystemRead(self.index, notes, ties, bars, dict(start_clefs), out_changes, key, self.checks)
        state.time = base + total
        return read


def _assign(offers: list, out: dict) -> list:
    """One arc ties one head: the offers (cost, arc, head where it starts, head where it ends) paired one to one at the least cost, into ``out``. Gives the
    arcs it used."""
    from scipy.optimize import linear_sum_assignment

    rows, cols = sorted({o[1] for o in offers}), sorted({o[3] for o in offers})
    if not offers:
        return []
    cost = np.full((len(rows), len(cols)), 1e7)
    start = {}
    for far, n, a, b in offers:
        if far < cost[rows.index(n), cols.index(b)]:
            cost[rows.index(n), cols.index(b)] = far
            start[(n, b)] = a
    used = []
    for r, c in zip(*linear_sum_assignment(cost)):
        if cost[r, c] < 1e7:
            out[cols[c]] = start[(rows[r], cols[c])]
            used.append(rows[r])
    return used


def _one_step(by_d: dict, heads: list) -> list[tuple[int, int]]:
    """Pairs of heads one staff step apart that a tie can join when they play one key (P009): for each head, the next head of its hand on the step above or
    below, with no head of its own step between them."""
    out = []
    for (hand, d), group in by_d.items():
        for nd in (d - 1, d + 1):
            other = by_d.get((hand, nd), [])
            for a in group:
                nxt = [b for b in other if heads[b].x > heads[a].x]
                if not nxt:
                    continue
                b = min(nxt, key=lambda b: heads[b].x)
                if not any(heads[a].x < heads[o].x < heads[b].x for o in group):
                    out.append((a, b))
    return out


def _meter(length: Fraction) -> str:
    """A meter text for a bar length: compases are not read (user, 2026-11-03), so this only keeps the F1 bars text valid."""
    den = 4
    while (length * den / 4).denominator != 1 and den < 64:
        den *= 2
    return f"{max(1, round(length * den / 4))}/{den}"


def _strands(m: np.ndarray, stub: float) -> list[tuple[int, int, float, float]]:
    """The arcs of a blob of curve ink (:func:`_strands_ends`)."""
    return _strands_ends(m, stub)[0]


def _strands_ends(m: np.ndarray, stub: float) -> tuple[list[tuple[int, int, float, float]], bool]:
    """Two curves that touch are one blob in the mask, and its ends are not the ends of either. Read left to right, a blob is runs of ink per column: every free left end joined to a free
    right end by a way through the runs is an arc, as (x start, x stop, y start, y end). A branch shorter than `stub` does not count. Nothing for a curve with no branch. Also gives whether the free ends alone found an arc."""
    col, row = np.nonzero(np.diff(m.astype(np.int8), axis=0, prepend=0, append=0).T)  # each run of a column starts and stops here, column by column
    if not len(col) or (col[2::2] != col[:-2:2]).all():
        return [], False  # one run in each column: no branch
    runs = list(zip(col[::2].tolist(), row[::2].tolist(), row[1::2].tolist()))
    nxt: list[list[int]] = [[] for _ in runs]
    back: list[list[int]] = [[] for _ in runs]
    prev: list[int] = []
    cur: list[int] = []
    last = -1
    for n, (x, a, b) in enumerate(runs):
        if x != last:
            prev, cur, last = cur if x == last + 1 else [], [], x
        for q in prev:
            if runs[q][1] <= b and a <= runs[q][2]:
                nxt[q].append(n)
                back[n].append(q)
        cur.append(n)
    if all(len(v) <= 1 for v in nxt) and all(len(v) <= 1 for v in back):
        return [], False

    def length(n: int, on: list[list[int]], off: list[list[int]]) -> int:
        """Columns from a free end to the first fork."""
        k = 0
        while len(on[n]) == 1 and len(off[on[n][0]]) == 1:
            n = on[n][0]
            k += 1
        return k

    starts = [n for n in range(len(runs)) if not back[n] and length(n, nxt, back) >= stub]
    stops = {n for n in range(len(runs)) if not nxt[n] and length(n, back, nxt) >= stub}
    mid = lambda n: (runs[n][1] + runs[n][2] - 1) / 2  # noqa: E731

    def arcs() -> list[tuple[int, int, float, float]]:
        reach: list[set[int]] = [set() for _ in runs]
        for n in range(len(runs) - 1, -1, -1):  # runs stand in order of column
            reach[n] = ({n} & stops).union(*(reach[q] for q in nxt[n]))
        return [(runs[a][0], runs[b][0] + 1, mid(a), mid(b)) for a in starts for b in sorted(reach[a])]
    out = arcs()
    # the first and the last column of a blob are ends of an arc, even when burrs part them: a tie that touches a mark of a pentagrama line at its ends forks
    # there into two short branches, and only a piece of the line stays an arc (P009, Bb4 to A#4); a tie and a slur that leave one head fork at once (Scherzos
    # p. 45), and with no free end the blob had no arc but the whole of it
    first, last = runs[0][0], runs[-1][0]
    found = bool(out)
    if not (any(runs[n][0] == first for n in starts) and any(runs[n][0] == last for n in stops)):
        if not any(runs[n][0] == first for n in starts):
            starts += [n for n in range(len(runs)) if runs[n][0] == first]
        if not any(runs[n][0] == last for n in stops):
            stops |= {n for n in range(len(runs)) if runs[n][0] == last}
        out = arcs()
    return out, found


def read_page(ps: PageStaffs, sym: PageSymbols, beam_mask: np.ndarray, curve_mask: np.ndarray | None = None, state: PageState | None = None, *,
              ties: bool = True) -> tuple[list[SystemRead], PageState]:
    """Every system of a page, from top to bottom. ``state`` goes on from the page before. The bar length is voted on the whole page before any time is given, because a
    single system can be all triplets (P051)."""
    state = state or PageState()
    state = replace(state, bar_fixed=False)
    if sym.extra_beams is not None:
        beam_mask = beam_mask | sym.extra_beams
    systems = [_System(k, ps, sym, list(s.staffs)[:2], beam_mask, curve_mask, state, ties=ties) for k, s in enumerate(q for q in ps.systems if q.joined_by != "small")]
    said: Counter = Counter()
    for s in systems:
        s.prepare()
        said.update(rhythm.bar_votes(s.chord_list, s.rest_list, s.sp, s.edges, s.tuplet_marks(), s.sym.heads))
    state.bar_length = rhythm._bar_length(said, state.bar_length)
    state.bar_fixed = state.bar_length is not None
    state.barless = not any(s.edges for s in systems)
    reads = [s.finish() for s in systems]
    from aitu_backend.omr import trills

    trills.link(getattr(sym, "trills", []), systems, reads, ps)  # plan 02b, phase 5d: the sign on its note, the end of a line as a time
    return reads, state


def reading_of(systems: list[SystemRead], source: str = "our pipeline v1") -> Reading:
    """The systems of a page or a work as one reading."""
    for a, b in zip(systems, systems[1:]):
        # small notes at the end of a system are decoration notes of the first chord of the next one (P068's page): they stay timed only at the end of the music
        tail = [n for n in a.notes if getattr(n, "trailing", False)]
        for k, n in enumerate(sorted(tail, key=lambda n: n.at[0])):
            n.grace, n.gslot, n.tuplet, n.tgroup, n.trailing = "unacc", k, None, None, False
    notes = [n for s in systems for n in s.notes]
    bars = [b for s in systems for b in s.bars]
    first = systems[0] if systems else None
    clefs = dict(first.clefs) if first else {1: "G2", 2: "F4"}
    changes = [c for s in systems for c in s.clef_changes]
    sheet = Sheet(notes=notes, bars=bars, clefs=clefs, clef_changes=changes, key=first.key if first else 0).sort()
    return Reading(sheet=sheet, ties=[t for s in systems for t in s.ties], source=source)
