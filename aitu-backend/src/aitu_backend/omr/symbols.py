"""Symbols of a page (plan 02, phase 7): what the symbol network sees, measured and linked.

:func:`read_symbols` takes a page and its pentagramas (``omr.staffs``) and gives a :class:`PageSymbols`:

* **heads**: centre, kind (black, half, whole), small or big, pentagrama, staff step (``PageStaffs.step``);
* **stems**: x, top, bottom, the heads on them, the beams and the flags at their tip;
* **beams**: bands at any slope; **levels** of a stem = how many beams it holds, on each side;
* **marks**: every other symbol with a centre (dots, staccato, alterations, rests, clefs, flags, digits ...);
* **barlines**, **curves** (ties and slurs), **ottava lines**.

Everything here is measured in staff spaces of the page, so no number depends on the size of the print. No music is read
here: pitch, time and figures are phase 8.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
from scipy import ndimage

from aitu_backend.omr import symnet, textboxes
from aitu_backend.omr.staffs import Ledger, PageStaffs

try:
    import cv2
except ImportError:  # the base environment has no OpenCV: only the reader needs its speed, and only ``beam_ink`` can not go without it
    cv2 = None

__all__ = ["Beam", "Head", "heads_in_text", "Mark", "Octava", "PageSymbols", "Stem", "beam_ink", "octavas_of", "place_octavas", "read_symbols", "stems_of", "beams_of", "link", "link_flags"]

FLOOR = {"default": 0.3}  # the least peak that counts, per class
STEM_REACH_SS = 11.0  # a beam stands at most this far from its head
STEM_HOLE_SS = 0.75  # the longest hole in the way: a pentagrama line removed, or a nick
STEM_INK_SHARE = 0.6  # share of the way from a head to its beam that is ink
STEM_PIECES_SS = 2.5  # a worn stem can lose this much between two of its pieces
STEM_MIN_SS = 1.1  # a shorter vertical stroke is not a stem
STEM_GAP_SS = 0.5  # a stem can have a gap this long in the print (P058: 0.35)
STEM_JOIN_SS = 3.0  # two pieces in line are one stem if together they are this tall
STEM_SIDE_SS = 1.0  # a head touches a stem whose x is this far from its centre, at most
STEM_END_SS = 0.8  # a head may stand this far past the end of the stem it belongs to
BAR_LINE_SS = 0.5  # a barline ends this close to the outer line of a pentagrama
BAR_PAD_SS = 0.15  # the pieces of one barline stand this far apart sideways
BEAM_MIN_SS = 0.3  # a thinner run beside a stem is not a beam
WORN_DX_SS = (0.6, 3.5)  # a head with a worn stem stands this far from the stems of its beam on each side
WORN_SIDE_SS = 0.45  # its stem stands this far from its centre
WORN_SHORT_SS = 1.2  # a stem this short can be worn to nothing (P064: 0.65 staff spaces of white between the beams and the head)
BEAM_GAP_SS = (0.05, 0.25)  # the white between two beams, measured on the page: from dark print, where it nearly closes, to the quarter of a staff space of clean print
BEAM_GAP_ONE = (0.6, 1.4)  # two runs this share of one beam's thickness, one after the other at a stem tip, are two beams that show apart
BEAM_GAP_PAIRS = 20  # pairs of such beams that measure the white of a page
BEAM_THIN = 0.5  # beside a stem of big print, a run of beam ink thinner than this share of one beam of the page is a line, not a beam
BEAM_SPECK_SS2 = 0.25  # a part of the beam mask with less ink than this, in square staff spaces, is no beam
STUB_GAP_SS = 0.1  # a hair of white can part a short beam from its beam
STUB_SOLID = 0.55  # share of the columns of a short beam that are ink up to the beam: its end can be ragged, and a round head shows white on its far half
BEAM_PAST_STUB_SS = 0.75  # a beam goes on at least this far past a short beam under it: a ledger line ends 0.4 past its head
SHORT_BEAM_SS = 0.75  # the shortest beam beside a big stem, three quarters of that beside a small one: the foot of a fingering digit on a beam reads as beam too, and it measures 0.3 to 0.74
SIGN_STEP_SS = 0.3  # the right stroke of a natural stands this much lower than the left one
SIGN_TWICE_SS = 0.4  # two peaks of one sign class this close are one printed sign: the tall stroke of a flat can give two, 0.14 to 0.33 apart (35 pairs on 136 real pages, all one sign), and the nearest two real signs, the overlapping sharps of a second, stand 0.44 apart (Mazurkas p. 185)
SIGN_UNSURE = 0.6  # a score under this leaves the class of a sign open to its shape
SIGN_SURE = 0.7  # a sign this sure shows how the page prints its class
SIGN_LOOKS = 4  # this many of them make a look to compare with
SIGN_LIKE = 0.55  # a sign under the floor comes back with this correlation to the look of its class
SIGN_APART = 0.15  # and this much more than to the look of another class
INK_SIGN_TALL_SS = (1.4, 3.6)  # a sign alone in its ink, from the flat of small print to the sharp of big print; a double sharp is 1.2 tall and has no strokes
INK_SIGN_WIDE_SS = (0.3, 1.3)
INK_STROKE = 0.55  # a column whose longest run of ink is this share of the sign's height is part of a stroke
INK_SHARP_TALL_SS = 1.6  # a sharp or a natural is at least this tall: the smallest of the real pages measure 1.8
SIGN_STROKE_DX_SS = (0.15, 0.45)  # the centre of a flat or a natural stands this far right of its own left stroke; a stem beside a sign stands 0.59 to 0.76 from its centre (136 real pages)
SIGN_STROKE_REACH_SS = 1.7  # and the stroke ends within this of the sign's centre: a flat or a natural is 2.2 to 2.8 staff spaces tall
HEAD_UNSURE = 0.75  # a head under this score is open to its width
HEAD_TWICE_SS = 0.75  # a peak this close to a head is the same head
HEAD_STACK_SS = 1.2  # a head of a chord stands this close to the next head of its stem: a step or two
SIZE_SHARE = 0.88  # a head under this share of the big heads of its page has the width of a small one
HOLE_SS2 = 0.035  # square staff spaces: white shut in by a head, and no less, makes it hollow
RING_INK = 0.3  # the least share of ink in each side of the rim of a hollow head
HOLLOW_FILL = 0.85  # the share of ink in the middle of a head: over this on 24 700 of 24 704 black heads of the real pages, under it on 1 209 of 1 217 half heads
FLAG_LOW = 0.15  # a flag peak this sure, under the floor, counts with the root of a flag in the ink (P041: 0.23)
FLAG_TIP_SS = 1.5  # a flag starts this close to the tip of its stem
FLAG_FREE_SS = 2.0  # a stem end this far from its last head can hold a flag
FLAG_FAR_SS = 0.75  # a flag still shows this far from its stem
FLAG_SIGN_SS = 3.0  # a sign this far right of a stem can reach the place of its flag
FLAG_THICK_SS = 0.3  # a flag is at least this thick beside its stem, and half that further from it
FLAG_ROOT_SS = 0.6  # the root of a flag runs this long along its stem
FLAG_FOUR_SS = 2.3  # a stack of four flags beside its stem is at least this tall
FLAG_GAP_SS = 0.8  # the flags of a stack stand closer than this
FLAG_STROKE_SS = 0.25  # a stroke of a flag, counted across it, is at least this thick
BOWL_MIN_SS2 = 0.08  # square staff spaces: the least hollow of a flat
BOWL_PITCH_SS = (0.75, 1.35)  # the two bowls of a double flat stand this far apart
BOWL_DY_SS = 0.2  # and this far in height
BEAM_SOLID_SS = 0.3  # ink this thick can be a beam
BEAM_REACH_SS = 1.0  # the holes the network leaves in a beam are this long at most
CLEF_F_WIDE = (1.2, 2.8)  # a bass clef without its dots, in staff spaces, from the small ones between two notes to the big ones that start a system
CLEF_F_TALL = (2.0, 4.3)
CLEF_F_TOP = (-1.5, -0.45)  # its top and its foot, from the second line of the pentagrama
CLEF_F_BOTTOM = (1.3, 3.2)
RING_WIDE_SS = (0.95, 2.5)  # a whole note alone in its ink, from small print to big with a ledger line through it: 19 of the 31 sure ones of the real pages stand so, 1.65 to 2.5 wide
RING_TALL_SS = (0.7, 1.35)  # and 1.1 to 1.35 tall
RING_LONG = 1.25  # its width over its height, 1.37 and more: heads lie, the bowls of signs and the holes of clefs stand
RING_HOLE_SS2 = 0.05  # square staff spaces: the least white it shuts in
RING_MASK_SS2 = 0.2  # square staff spaces of the head mask around it: the second witness
CLEF_DOT_SS = (0.15, 0.8)  # the width and the height of one of its dots
OCT_MARK_MIN = 1  # px: the marks of a dotted line can be this small
OCT_GAP_SS = 2.0  # the next mark of a dotted line is at most this far
OCT_PITCH_SS = 1.6  # the usual distance of its marks is at most this: the coarsest print is 1.35; the dashes of "cresc." stand 4 and more
OCT_WIDE_SS = 2.2  # long dashes (Polonaises pp. 92, 93, 101, Preludes p. 55: 1.62 to 2.09) stand this far apart at most, and count only after a sure "8":
# from 1.6 on, "cresc.", "dim." and words have rows of marks too (1.68 to 1.91; all text from 2.2 on)
OCT_WIDE_GAP_SS = 2.6  # the next dash of such a row is at most this far
EIGHT_ALONE_SS = 2.0  # a sure "8" has two holes and no ink this far to its left at its height: the letters of a word stand there
EIGHT_ALONE_SHARE = 0.3  # share of those columns with ink: 0 left of every real "8" of a wide row, 0.86 and more left of the letters
OCT_ROW_NEAR_SS = 0.4  # the rows beside a dotted line stand this far from it
OCT_CHANCE = 6.0  # the row of a dotted line holds this many times the marks chance puts there: 1 to 3.5 on dusty pages, 12 and more on real lines
OCT_MIN_MARKS = 6  # fewer marks in a row are not a dotted line, unless an "8" stands at their left
OCT_SHORT_MARKS = 3
OCT_EVEN = 0.7  # the middle half of the gaps of a line spreads less than this share of their median
OCT_CLEAR_SS = 0.6  # a dotted line stands at least this far from its pentagrama
OCT_BELOW_SS = 6.0  # and under the last pentagrama of a page no further than this
OCT_JOIN_SS = 9.0  # pieces of a line, cut by a slur or a gap in the print, are at most this far apart
OCT_JOIN_DY_SS = 0.7  # and this far in height: a long line drifts on a page that leans (Polonaises p. 117)
OCT_SHORT_SS = 1.6  # a short row with an "8" is at least this long (the dots of a pedal star are shorter)
OCT_START_SS = 10.0  # with no "8", a line starts this close to the left of its pentagrama,
OCT_LONG_SS = 20.0  # or is this long
EIGHT_HOLE_SS2 = 0.05  # square staff spaces: the least of the larger hole of an "8"
LONE_HOOK_SS = (0.7, 2.2)  # the stroke beside a lone "8" stands this far right of its centre
OCT_EIGHT_FAR_SS = 8.0  # a slur can hide the first dots: the "8" of a line can be this far to its left
LEDGER_REACH_SS = 1.1  # a ledger line in the ink: a stroke across this far to each side of the head's centre (``_loose``),
LEDGER_HALF_SS = 0.25  # this far up or down from its place,
LEDGER_SHARE = 0.6  # through this share of those columns
TEXT_WINDOW_SS = (10.0, 2.5)  # the text detector looks this far left and right, up and down, around a head its ledger lines do not prove
TEXT_SHARE = 0.3  # a box of the detector is text when the network paints this share of its ink as text: on 136 real pages the boxes that hold the
#                   letters read as heads have 0.54 to 0.74, the one box with an unproven real head 0.10 (an accent beside a hollow head)


@dataclass
class Head:
    x: float
    y: float
    kind: str  # black | half | whole
    small: bool
    score: float
    staff: int = -1  # index in ``PageStaffs.pentagramas``
    step: int = 0  # whole staff step (``PageStaffs.head_step``)
    stems: list[int] = field(default_factory=list)
    loose: bool = False  # far from the pentagrama with no ledger line: not a note
    width: float = 0.0  # staff spaces, a black head only
    size: float = 0.0  # square root of its ink in the head mask, in staff spaces
    cue: bool = False  # read as big with its beam, but small to the network and in its ink: the bar decides (``rhythm.solve``)
    text: bool = False  # a letter of a word, not a note (``heads_in_text``); research field


@dataclass
class Stem:
    x: float
    top: float
    bottom: float
    heads: list[int] = field(default_factory=list)
    beams: list[int] = field(default_factory=list)
    levels: tuple[int, int] = (0, 0)  # beams on its left, on its right, at its tip
    flags: int = 0
    far_flags: int = 0  # flags at the other end of a stem up and a stem down printed in one line
    more_flags: bool = False  # the ink hints at one flag more than the network read
    ink_flags: bool = False  # the flags come from the ink alone
    up: bool | None = None  # the stem goes up from its heads
    small: bool = False  # all its heads are small


@dataclass
class Beam:
    x0: float
    y0: float
    x1: float
    y1: float
    thick: float
    stems: list[int] = field(default_factory=list)

    def y(self, x: float) -> float:
        return self.y0 + (self.y1 - self.y0) * (x - self.x0) / max(self.x1 - self.x0, 1e-6)


@dataclass
class Mark:
    cls: str
    x: float
    y: float
    score: float
    staff: int = -1
    hand: int = 0  # of a tuplet number: the hand of its pentagrama


@dataclass
class Octava:
    """A dotted line of the octava notation."""

    x0: float
    x1: float
    y: float
    staff: int
    above: bool  # over its pentagrama (8va), under it (8vb)
    number: tuple[float, float] | None  # the centre of its "8"; None: the line comes from the system before, or has no number
    hook: bool  # a small vertical stroke at its right end, the printed end of the extent
    octaves: int = 1  # 2: the number is a "15"
    rows: tuple[float, float] = (0.0, 0.0)  # marks in its row, and the mean of the rows beside it: dust fills them all alike


@dataclass
class PageSymbols:
    heads: list[Head]
    stems: list[Stem]
    beams: list[Beam]
    marks: list[Mark]
    barlines: list[tuple[float, float, float]]  # x, top, bottom
    octavas: list[Octava] = field(default_factory=list)
    beam_thick: float = 0.0  # px: the thickness of one beam on this page

    extra_beams: np.ndarray | None = None  # beams the pentagrama step took for ledger lines
    beam_mask: np.ndarray | None = None  # the beams of the page, those of ``extra_beams`` too
    beam_gap: float | None = None  # px: the white between two beams of big print on this page (:func:`_measured_gap`); None: not measured
    trills: list = field(default_factory=list)  # trill signs of the page (:func:`omr.trills.find`, plan 02b, phase 5d)

    def level(self, head: Head) -> int:
        """Beams or flags of a head: the most on any of its stems (0 = no beam and no flag)."""
        return max([max(*self.stems[i].levels, self.stems[i].flags) for i in head.stems], default=0)


def beam_ink(maps: symnet.Maps, ink: np.ndarray, space: float) -> np.ndarray:
    """The beams of a page: the mask of the network, where it marked ink. It can leave holes in a beam that is solid in the print (P015), so solid ink right beside the mask joins it:
    the opening keeps only what is as thick as a beam, which leaves stems, lines and the thin strokes of the signs out."""
    mask = maps.mask("beam") & ink
    k = max(3, int(round(BEAM_SOLID_SS * space)))
    solid = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, np.ones((k, 2 * k), np.uint8))
    near = cv2.dilate(mask.astype(np.uint8), np.ones((3, int(2 * BEAM_REACH_SS * space) | 1), np.uint8))
    return mask | ((solid & near) > 0)


def _labels(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The parts of a mask, touching corners included, and their boxes as (left, top, width, height) rows. Wu's method numbers them as ``ndimage.label`` does, in the order of a raster scan, in a quarter of the time."""
    if cv2 is None:
        lab, _ = ndimage.label(mask, structure=np.ones((3, 3), bool))
        return lab, np.array([(x.start, y.start, x.stop - x.start, y.stop - y.start) for y, x in ndimage.find_objects(lab)], int).reshape(-1, 4)
    _, lab, stats, _ = cv2.connectedComponentsWithStatsWithAlgorithm(np.ascontiguousarray(mask).view(np.uint8), 8, cv2.CV_32S, cv2.CCL_WU)
    return lab, stats[1:, :4]


def _components(mask: np.ndarray):
    lab, box = _labels(mask)
    return lab, [(slice(t, t + h), slice(x, x + w)) for x, t, w, h in box.tolist()]


def _close_down(mask: np.ndarray, n: int) -> np.ndarray:
    """``ndimage.binary_closing`` with a column of ``n`` pixels, also at the edges of the page."""
    if cv2 is None:
        return ndimage.binary_closing(mask, structure=np.ones((n, 1), bool))
    k = np.ones((n, 1), np.uint8)
    wide = cv2.dilate(np.ascontiguousarray(mask).view(np.uint8), k, anchor=(0, n - 1 - n // 2), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    return cv2.erode(wide, k, anchor=(0, n // 2), borderType=cv2.BORDER_CONSTANT, borderValue=0).view(bool)


def _grown(mask: np.ndarray) -> np.ndarray:
    """``ndimage.binary_dilation``: one pixel more on each side."""
    if cv2 is None:
        return ndimage.binary_dilation(mask)
    return cv2.dilate(np.ascontiguousarray(mask).view(np.uint8), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))).view(bool)


def stems_of(mask: np.ndarray, space: float) -> list[Stem]:
    """Vertical strokes of the stem mask. A gap of a few pixels (a nick of the line removal) is closed first."""
    close = max(3, int(round(0.3 * space)))
    lab, objs = _components(_close_down(mask, close))
    out = []
    for i, sl in enumerate(objs):
        if sl[0].stop - sl[0].start < STEM_MIN_SS * space:
            continue
        xs = np.nonzero(lab[sl] == i + 1)[1]
        out.append(Stem(x=float(np.median(xs)) + sl[1].start + 0.5, top=float(sl[0].start), bottom=float(sl[0].stop)))
    return _join_stems(sorted(out, key=lambda s: s.x), space)


def stems_in_bars(stems: np.ndarray, bars: np.ndarray, staffs: PageStaffs, space: float) -> np.ndarray:
    """A very long stem looks like a barline, and the network marks that part of it as one (Variations p. 55, Etudes p. 95). A barline crosses a whole pentagrama: a vertical stroke of the barline
    mask that crosses none is a stem."""
    out = stems.copy()
    lab, objs = _components(bars)
    for i, sl in enumerate(objs):
        a, b = sl[0].start, sl[0].stop
        if not any(a <= p.top + space and b >= p.bottom - space for p in staffs.pentagramas):
            run = _broken_barline(stems | bars, sl, staffs, space)
            if run is not None:
                out[run] = False
                continue
            out[sl] |= lab[sl] == i + 1
    return out


def _broken_barline(both: np.ndarray, sl: tuple[slice, slice], staffs: PageStaffs, space: float) -> tuple[slice, slice] | None:
    """The network can break a barline into pieces and mark some of them as stem (Mazurkas p. 146: a piece between the pentagramas, and stem at both lines). A barline runs from the top line of a
    pentagrama to the bottom line of the same one or of one below it, and a stem ends at its heads or its beam, not on two outer lines: the unbroken run of both masks down the columns of the piece,
    when it does that, is the barline, and none of it is a stem."""
    pad = max(1, int(BAR_PAD_SS * space))
    cols = slice(max(0, sl[1].start - pad), sl[1].stop + pad)
    line = both[:, cols].any(1)
    a, b = sl[0].start, sl[0].stop
    while a > 0 and line[a - 1]:
        a -= 1
    while b < line.size and line[b]:
        b += 1
    tops = [p.top for p in staffs.pentagramas if abs(a - p.top) <= BAR_LINE_SS * space]
    if not tops or not any(abs(b - p.bottom) <= BAR_LINE_SS * space and p.bottom > min(tops) for p in staffs.pentagramas):
        return None
    return slice(a, b), cols


def _band_at(ink: np.ndarray, g: Ledger, space: float) -> float:
    """How thick the ink is along a ledger line: the median over its columns of the run nearest to the line, 0 where no run stands within half a staff space."""
    y0 = max(0, int(g.y - space))
    got = []
    for x in range(max(0, int(g.x0)), min(ink.shape[1], int(g.x1) + 1)):
        d = np.diff(np.concatenate([[0], ink[y0:int(g.y + space) + 1, x].astype(np.int8), [0]]))
        runs = [(abs((p + q) / 2 + y0 - g.y), q - p) for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])]
        near = min(runs, default=(space, 0))
        got.append(near[1] if near[0] < 0.5 * space else 0)
    return float(np.median(got)) if got else 0.0


def beams_on_ledgers(heads: list[Head], stems: list[Stem], staffs: PageStaffs, space: float, beam_mask: np.ndarray | None = None) -> np.ndarray:
    """A short beam in the place of a ledger line is cleared with the ledger lines, and neither the network nor the ink sees it again. A ledger line is printed for a head: a line with no head on it
    or beside it, and the tip of a stem at each end, is a beam. Its ink is still in the page without pentagrama lines."""
    ink = staffs.no_lines < 128
    out = np.zeros(ink.shape, bool)
    reach = 0.8 * space
    for g in staffs.ledgers:
        if any(g.x0 - 0.5 * space <= h.x <= g.x1 + 0.5 * space and abs(h.y - g.y) <= 0.9 * space for h in heads):
            continue

        def tip(x: float) -> list[Stem]:
            return [s for s in stems if abs(s.x - x) <= reach and min(abs(s.top - g.y), abs(s.bottom - g.y)) <= space]

        left, right = tip(g.x0), tip(g.x1)
        def goes_on(x: float, way: int) -> bool:
            a, b = sorted((int(x), int(x + way * reach)))
            return beam_mask is not None and bool(beam_mask[max(0, int(g.y - space)):int(g.y + space) + 1, max(0, a):max(0, b)].any())

        two = left and right and min(b.x for b in right) - max(a.x for a in left) >= 0.9 * space  # two stems, as far apart as ``beam_groups`` asks
        tips = [s for s in stems if g.x0 - reach <= s.x <= g.x1 + reach and min(abs(s.top - g.y), abs(s.bottom - g.y)) <= space]
        # or a stem, and past one end the rest of a slanting beam (dev9-00155, 00227, 00230, 00234), if it is as thick as a beam: the side of a tuplet bracket under a beam is not (Variations p. 19)
        if two or (tips and (goes_on(g.x1, 1) or goes_on(g.x0, -1)) and _band_at(ink, g, space) >= BEAM_MIN_SS * space):
            y0, y1 = max(0, int(g.y - space)), int(g.y + space) + 1
            x0, x1 = max(0, int(g.x0)), int(g.x1) + 1
            # only the ink of the line itself: a digit of a tuplet under the beam stands in the same band, apart from it, and its flat top would count as one more beam
            # on the stem at its end (regression-00027 at 24 and 30 px per staff space: a 7 under a septuplet)
            lab, _ = ndimage.label(ink[y0:y1, x0:x1], structure=np.ones((3, 3), bool))
            row = int(g.y) - y0
            on = np.unique(lab[max(0, row - 1):row + 2])
            out[y0:y1, x0:x1] |= np.isin(lab, on[on > 0])
    return out


def reach_beams(heads: list[Head], stems: list[Stem], stem_mask: np.ndarray, beam_mask: np.ndarray, ink: np.ndarray, space: float) -> list[Stem]:
    """A thin stem can print in pieces, too short or too far apart for :func:`_join_stems`, and the head then loses its beam. The way from a black head to a beam straight above its right side or
    under its left side, mostly ink, is a stem. The pentagrama lines crossed are gone from the ink, so only part of the way can be asked for."""
    h, w = ink.shape
    line = ink | stem_mask
    r = max(1, int(0.25 * space))
    out = list(stems)
    hx, hy = np.array([o.x for o in heads]), np.array([o.y for o in heads])
    sx = np.array([s.x for s in stems])
    for n, hd in enumerate(heads):
        if hd.kind != "black" or hd.small:
            continue
        mine = [s for s in (stems[k] for k in np.nonzero(np.abs(sx - hd.x) <= STEM_SIDE_SS * space)[0].tolist()) if s.top - STEM_END_SS * space <= hd.y <= s.bottom + STEM_END_SS * space]
        for sign, side in ((-1, 1), (1, -1)):  # up: the stem stands on the right; down, on the left
            if any((s.bottom - hd.y if sign < 0 else hd.y - s.top) >= 1.5 * space for s in mine):
                continue  # the head has its stem the other way
            x0 = int(hd.x + side * 0.55 * space)
            if not r <= x0 < w - r:
                continue
            ya = int(hd.y + sign * 0.5 * space)
            yb = int(hd.y + sign * STEM_REACH_SS * space)
            ya, yb = min(max(ya, 0), h - 1), min(max(yb, 0), h - 1)
            lo, hi = min(ya, yb), max(ya, yb) + 1
            cols = line[lo:hi, x0 - r:x0 + r + 1].sum(0)
            x = x0 - r + int(np.argmax(cols))
            rows = beam_mask[lo:hi, max(0, x - r):x + r + 1].sum(1) >= r
            hits = np.nonzero(rows)[0]
            if not len(hits):
                continue
            yb = lo + int(hits[-1] if sign < 0 else hits[0])
            lo2, hi2 = min(ya, yb), max(ya, yb) + 1
            if hi2 - lo2 < 1.5 * space or line[lo2:hi2, max(0, x - 1):x + 2].any(1).mean() < STEM_INK_SHARE:
                continue
            on = line[lo2:hi2, max(0, x - 1):x + 2].any(1)
            d = np.diff(np.concatenate([[1], on.astype(np.int8), [1]]))
            holes = np.nonzero(d == 1)[0] - np.nonzero(d == -1)[0]
            if len(holes) and holes.max() > STEM_HOLE_SS * space:
                continue  # a white gap: two stems in one line, each one with its own end
            wide = ink[lo2:hi2, max(0, x - r):x + r + 1].sum(1) > 0.6 * (2 * r + 1)  # a stem is thin: ink as wide as a head or a sign is something else
            if wide.mean() > 1 - STEM_INK_SHARE:
                continue
            crosses = (np.abs(hx - hd.x) > 0.5 * space) & (np.abs(hx - x) <= 0.5 * space) & (lo2 <= hy) & (hy < hi2)
            crosses[n] = False
            if crosses.any():
                continue  # the way crosses a head of another line
            top, bottom = (yb, hd.y) if sign < 0 else (hd.y, yb)
            same = [s for s in out if abs(s.x - x) <= r and s.top <= bottom and s.bottom >= top]
            if any(s.top - 0.5 * space <= top and s.bottom + 0.5 * space >= bottom for s in same):
                continue  # a stem stands there already
            for s in same:
                top, bottom = min(top, s.top), max(bottom, s.bottom)
                out.remove(s)
            out.append(Stem(x=float(x) + 0.5, top=float(top), bottom=float(bottom)))
    return sorted(out, key=lambda s: s.x)


def spurs_on_beams(stems: list[Stem], beam_mask: np.ndarray, ink: np.ndarray, space: float) -> None:
    """A stem worn away just before its beam, in place: it stops up to :data:`STEM_GAP_SS` short of the beam, and a spur of ink leaves the beam in line with it. Without the spur it is a stem of another line under
    the beam (P069). The stems of small heads need it most, as :func:`reach_beams` does not look at them (Piano concerto 1 p. 3)."""
    h, w = beam_mask.shape
    gap, spur = int(STEM_GAP_SS * space) + 1, 2
    for st in stems:
        x = int(st.x)
        if not 2 <= x < w - 2:
            continue
        for sign, end in ((1, int(st.bottom)), (-1, int(st.top))):
            rows = [end + sign * k for k in range(1, gap + 1) if 0 <= end + sign * k < h]
            hit = next((y for y in rows if beam_mask[y, x - 1:x + 2].all()), None)
            if hit is None or abs(hit - end) <= spur or beam_mask[end, x - 1:x + 2].any():
                continue
            if all(ink[hit - sign * k, x - 1:x + 2].any() for k in range(1, spur + 1)):
                if sign > 0:
                    st.bottom = float(hit)
                else:
                    st.top = float(hit)


def _marked_beams(beam_mask: np.ndarray, marked: np.ndarray, space: float) -> np.ndarray:
    """The parts of the beam mask that the network itself marked as a beam. It leaves specks on a fermata, a digit or an accent, and :func:`beam_ink` can grow one along the thick middle of an arc."""
    lab, box = _labels(beam_mask)
    seen = np.bincount(lab[marked & beam_mask], minlength=len(box) + 1)
    out = beam_mask.copy()
    for k in np.nonzero(seen[1:] < BEAM_SPECK_SS2 * space * space)[0].tolist():
        x, y, w, h = box[k].tolist()
        out[y:y + h, x:x + w] &= lab[y:y + h, x:x + w] != k + 1
    return out


def stems_in_pieces(heads: list[Head], stems: list[Stem], beam_mask: np.ndarray, space: float, marked: np.ndarray | None = None, flag_mask: np.ndarray | None = None) -> list[Stem]:
    """A worn print can lose whole stretches of a stem (dev9-00067, dev9-00104), past what :func:`reach_beams` asks of the ink. Every stem on a beam ends on a head, and every black head in a beam
    has its stem: a piece at a beam with no head of its own, in line with a head that has no beam, is that stem, and so is the piece of a head that stops under the very end of a beam. Both ends
    prove it, so no ink is asked for between them. A speck of the mask proves nothing: the stem over a fermata reached it across white paper and lost its flags to the false tip (Nocturnes p. 81). A stem that ends in a flag is whole: no beam follows
    a flag (Waltzes p. 73: a fermata the network marked more of)."""
    out = list(stems)
    side, gap = STEM_SIDE_SS * space, STEM_PIECES_SS * space
    beam_mask = _marked_beams(beam_mask, beam_mask if marked is None else marked, space)
    r = max(1, int(0.25 * space))
    h, w = beam_mask.shape

    def beam_at(s: Stem, up: bool) -> bool:
        t = replace(s, up=up)
        return bool(_runs_at_tip(beam_mask, t, -1, space) or _runs_at_tip(beam_mask, t, 1, space))

    def own_head(s: Stem) -> bool:
        return any(abs(o.x - s.x) <= side and s.top - STEM_END_SS * space <= o.y <= s.bottom + STEM_END_SS * space for o in heads)

    for hd in heads:
        if hd.kind != "black" or hd.small:
            continue
        for up in (True, False):
            def toward(s: Stem) -> bool:  # up: the stem stands on the right of the head, over it
                return 0.2 * space <= (s.x - hd.x if up else hd.x - s.x) <= side and (s.top < hd.y if up else s.bottom > hd.y)

            line = sorted((s for s in out if toward(s)), key=lambda s: -s.bottom if up else s.top)
            if not line:
                continue
            x = line[0].x
            line = [s for s in line if abs(s.x - x) <= 0.2 * space]
            mine = [s for s in line if abs(hd.y - s.bottom if up else s.top - hd.y) <= STEM_END_SS * space]  # the piece of the head, if it has one
            if any(beam_at(s, up) for s in mine) or any(s not in mine and (s.bottom > hd.y + STEM_END_SS * space if up else s.top < hd.y - STEM_END_SS * space) for s in line):
                continue  # it has its beam, or a stem passes it: a head beside a stem of a chord
            tip, chain = (min((s.top for s in mine), default=hd.y) if up else max((s.bottom for s in mine), default=hd.y)), list(mine)
            done = False
            for s in line:
                if s in mine:
                    continue
                if (tip - s.bottom if up else s.top - tip) > gap or own_head(s):
                    break
                chain.append(s)
                tip = s.top if up else s.bottom
                if beam_at(s, up):
                    done = True
                    break
            ends_in_flag = flag_mask is not None and flag_mask[max(0, int(tip - space)):int(tip + space), int(x):int(x + 1.2 * space)].sum() >= BEAM_SPECK_SS2 * space * space
            if not done and mine and not ends_in_flag:  # the piece of the head stops under the end of a beam
                y0, y1 = (int(tip - gap), int(tip)) if up else (int(tip), int(tip + gap))
                y0, y1 = max(0, y0), min(h, y1)
                xi = int(x)
                if not 2 * r < xi < w - 2 * r:
                    continue
                f0, f1 = (max(0, y0 - int(space)), y1) if up else (y0, min(h, y1 + int(space)))  # past the window too: a slanted beam leaves it and goes on (Sonatas p. 23: the head under the middle of a beam)
                for sgn in (1, -1):  # a beam that ends here, coming from the one side or the other
                    near = np.nonzero(beam_mask[y0:y1, xi - sgn * r])[0]
                    if len(near) and not beam_mask[f0:f1, xi + sgn * 2 * r].any():
                        rows = near[::-1] if up else near  # from the stem outwards: all the beams of its end
                        far = rows[0]
                        for y in rows[1:]:
                            if abs(int(y) - int(far)) > 0.65 * space:
                                break
                            far = y
                        tip = y0 + int(far)
                        done = True
                        break
            if not done:
                continue
            top = min(tip, *(s.top for s in chain)) if chain else tip
            bottom = max(tip, *(s.bottom for s in chain)) if chain else tip
            top, bottom = (min(top, hd.y), max(bottom, hd.y))
            for s in chain:
                out.remove(s)
            out.append(Stem(x=x, top=float(top), bottom=float(bottom)))
    return sorted(out, key=lambda s: s.x)


def _join_stems(stems: list[Stem], space: float) -> list[Stem]:
    """A stem can have a gap in the print, and the part with the head then never reaches its beam (P058: 0.35 staff spaces). Two pieces in one line are one stem when together they are as tall as
    a stem: the strokes of a natural sign are not (P051)."""
    out: list[Stem] = []
    for s in sorted(stems, key=lambda s: (s.x, s.top)):
        for o in reversed(out[-6:]):
            a, b = (o, s) if o.top <= s.top else (s, o)
            if abs(o.x - s.x) <= 0.2 * space and 0 <= b.top - a.bottom <= STEM_GAP_SS * space and b.bottom - a.top >= STEM_JOIN_SS * space:
                o.top, o.bottom = a.top, b.bottom
                break
        else:
            out.append(s)
    return sorted(out, key=lambda s: s.x)


def beams_of(mask: np.ndarray, space: float) -> list[Beam]:
    """Bands of the beam mask, each fitted with a line. Stems cut a group of beams in pieces of one span, so a piece is a
    band from one stem to the next; pieces are joined later through the stems they share."""
    lab, objs = _components(mask)
    out = []
    for i, sl in enumerate(objs):
        if sl is None:
            continue
        ys, xs = np.nonzero(lab[sl] == i + 1)
        if len(xs) < BEAM_SPECK_SS2 * space * space:
            continue
        w = xs.max() - xs.min() + 1
        col = np.bincount(xs, minlength=w)
        keep = col > 0
        mid = np.bincount(xs, weights=ys, minlength=w)[keep] / col[keep]
        cx = np.nonzero(keep)[0]
        a, b = np.polyfit(cx, mid, 1) if len(cx) > 1 else (0.0, float(mid[0]))
        x0, x1 = float(sl[1].start), float(sl[1].stop)
        out.append(Beam(x0, a * (x0 - sl[1].start) + b + sl[0].start + 0.5, x1, a * (x1 - 1 - sl[1].start) + b + sl[0].start + 0.5,
                        float(np.median(col[keep]))))
    return out


def _runs_at_tip(mask: np.ndarray, stem: Stem, side: int, space: float, offsets: tuple[float, ...] = (0.3, 0.5, 0.75)) -> list[tuple[int, int]]:
    """The runs of the beam mask beside a stem, counted from its tip towards its heads: a run must start at the tip, and the
    next one must follow after a small gap. A beam that only crosses the stem further down is another group's beam."""
    h, w = mask.shape
    best: list[tuple[int, int]] = []
    tip = stem.top if stem.up else stem.bottom
    need = int(SHORT_BEAM_SS * (0.75 if stem.small else 1.0) * space)
    for o in offsets:
        x = int(round(stem.x + side * o * space))
        if not 0 <= x < w:
            continue
        reach = int(min(4.5 * space, stem.bottom - stem.top))
        a, b = (int(tip - 0.6 * space), int(tip + reach)) if stem.up else (int(tip - reach), int(tip + 0.6 * space))
        a, b = max(0, a), min(h, b)
        col = mask[a:b, x] if stem.up else mask[a:b, x][::-1]
        d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
        got: list[tuple[int, int]] = []
        last = 1.2 * space  # the first run starts within 1.2 staff spaces of the search start (0.6 past the tip)
        for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
            if q - p < BEAM_MIN_SS * space:  # a sliver of a pentagrama line beside a beam
                continue
            if p > last:
                break
            got.append((int(p), int(q)))
            last = q + 0.65 * space
        # beside a real beam, a piece short of its stem is the foot of a digit that stands on the beam, or the top of a sign under it (Polonaises p. 86, Preludes p. 18); past the tip, where no stem reaches it, it must be twice as long (Nocturnes p. 29: the flat foot of a 2)
        def beam(p: int, q: int) -> bool:
            ys = range(a + p, a + q) if stem.up else range(b - q, b - p)
            past = q <= 0.6 * space
            if not past and any(mask[y, min(x, int(stem.x)):max(x, int(stem.x))].all() for y in ys):
                return True
            n = need * (2 if past else 1)
            return max(_width_at(mask, x, y, n) for y in ys) >= n

        got = [r for r in got if beam(*r)] or got
        if sum(q - p for p, q in got) > sum(q - p for p, q in best):
            best = got
    return best


def _count(runs: list[tuple[int, int]], thick: float, space: float, gap: float | None = None, big: bool = False) -> int:
    """Beams in the runs. Two beams can print as one run in a dark scan, so a tall run counts for what it holds: n beams with the white between them stand
    ``n * thick + (n - 1) * gap`` tall. ``gap``: the white between two beams of the page (:func:`link`), a quarter of a staff space when it is not measured.
    ``big``: the runs stand beside a stem of big print, where a run thinner than half a beam of the page is no beam: a pentagrama line just inside the beams,
    which the mask takes in (Impromptus p. 23: a run of 6 pixels under three beams of 14 made a fusa a semifusa)."""
    gap = 0.25 * space if gap is None else gap
    return sum(max(1, int(round((q - p + gap) / (thick + gap)))) for p, q in runs if not (big and q - p < BEAM_THIN * thick))


def _measured_gap(lists: list[list[tuple[int, int]]], thick: float, space: float) -> float | None:
    """The white between two beams on this page: from the start of one beam to the start of the next, less one beam, where two beams of about one beam's
    thickness show apart at a stem tip. Dark print spreads the ink of every beam and closes this white, so a stack of n beams is shorter than a quarter of
    a staff space per gap says (136 real pages: one beam 0.60 staff spaces, the next one starts 0.75 further, median; Impromptus p. 23, P016: 0.70 and
    0.75, so three beams merged in one run of 2.1 staff spaces). None with too few pairs to say."""
    steps = [b[0] - a[0] for runs in lists for a, b in zip(runs, runs[1:])
             if all(BEAM_GAP_ONE[0] * thick <= q - p <= BEAM_GAP_ONE[1] * thick for p, q in (a, b))]
    if len(steps) < BEAM_GAP_PAIRS:
        return None
    return float(min(max(np.median(steps) - thick, BEAM_GAP_SS[0] * space), BEAM_GAP_SS[1] * space))


def link(heads: list[Head], stems: list[Stem], beam_mask: np.ndarray, space: float, found: dict | None = None) -> float:
    """Heads to stems, and the beams at the tip of each stem, in place; gives the thickness of one beam. A head belongs to a stem when the stem passes at
    its side and the head stands inside the stem's height; a head between two stems (stems up and down) takes both."""
    side = STEM_SIDE_SS * space
    end = STEM_END_SS * space
    xs = np.array([s.x for s in stems]) if stems else np.zeros(0)
    for hi, h in enumerate(heads):
        for si in np.nonzero(np.abs(xs - h.x) <= side * (0.75 if h.small else 1.0))[0] if len(xs) else ():
            st = stems[si]
            if st.top - end <= h.y <= st.bottom + end:
                h.stems.append(int(si))
                st.heads.append(hi)
    for st in stems:
        if st.heads:
            ys = [heads[i].y for i in st.heads]
            st.up = (st.top + st.bottom) / 2 < sum(ys) / len(ys)
            st.small = all(heads[i].small for i in st.heads)
    _drop_flag_edges(heads, stems)
    near = [(st, _runs_at_tip(beam_mask, st, -1, space, (0.3, 0.5)), _runs_at_tip(beam_mask, st, 1, space, (0.3, 0.5))) for st in stems if st.heads]

    def out_to(st: Stem, side: int, runs: list[tuple[int, int]]) -> list[tuple[int, int]]:
        far = _runs_at_tip(beam_mask, st, side, space, (0.75,))
        return far if sum(q - p for p, q in far) > sum(q - p for p, q in runs) else runs

    single = [q - p for st, a, b in near for p, q in out_to(st, -1, a) + out_to(st, 1, b)]
    # the most common run is one beam: the thickness of the print of this page
    thick = float(np.bincount(np.array(single)).argmax()) if single else 0.5 * space
    thick = min(max(thick, 0.35 * space), 0.85 * space)
    gap = _measured_gap([r for st, a, b in near if not st.small for r in (a, b)], thick, space)
    if found is not None:
        found["gap"] = gap
    for st, a, b in near:
        # a short beam touches its own stem: the end of the short beam of the stem beside it stands further off (16 8 16 under one beam)
        # at a stem tip the count keeps the quarter of a staff space of white: the end of a beam can print thick (Fantasia p. 28), and only the middle of a span, where
        # the beam runs at its own thickness, says how many beams merged (``_System._span_count``)
        st.levels = (_count(a, thick, space, None, not st.small), _count(b, thick, space, None, not st.small))
    return thick


def _stub_box(h: Head, st: Stem, others: list[float], ink: np.ndarray, beam_mask: np.ndarray, space: float) -> tuple[int, int, int, int] | None:
    """Rows and columns of the ink of ``h`` when it is a short beam and no head: it stands between the other heads of its stem (``others``, their heights) and the tip, a beam goes on past it, and
    its columns are ink up to that beam. A head is round, so white shows between it and a beam on its far side. Of 1 708 heads with a beam past them on 71 pages, short beams give 0.67 and more, real
    heads under 0.35, nearly all of them 0."""
    up = bool(others) and min(others) > h.y
    if not up and (not others or max(others) >= h.y):
        return None
    side, y = (-1 if h.x < st.x else 1), int(h.y)
    near = x = int(st.x + side * 0.25 * space)
    while 0 <= x < ink.shape[1] and abs(x - st.x) <= 2 * space and ink[y, x]:
        x += side
    past = int(x + side * BEAM_PAST_STUB_SS * space)
    a, b = (max(0, int(st.top - space)), y + 1) if up else (y, int(st.bottom + space))
    if abs(x - near) < BEAM_MIN_SS * space or not 0 <= past < ink.shape[1] or a >= b:
        return None
    d = np.diff(np.concatenate([[0], beam_mask[a:b, past].astype(np.int8), [0]]))
    bands = [int(p + q) // 2 for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]) if q - p >= BEAM_MIN_SS * space]
    if not bands:
        return None
    x0, x1 = sorted((near, x))
    left = min(x0, past)
    # the mask can touch the top of a real head, and a stem in the mask joins that piece to the beam (dev9-00198): with no stems, only the beam that goes on counts
    wide = cv2.morphologyEx(beam_mask[a:b, left:max(x1, past + 1)].astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, int(BEAM_MIN_SS * space) + 1), np.uint8))
    lab = ndimage.label(wide)[0]
    beam = np.isin(lab, [i for i in lab[bands, past - left] if i])
    solid = cv2.morphologyEx(ink[a:b, x0:x1].astype(np.uint8), cv2.MORPH_CLOSE, np.ones((2 * int(STUB_GAP_SS * space) + 1, 1), np.uint8)) > 0
    solid = solid[::-1] if up else solid
    run = np.where(solid.all(0), b - a, (~solid).argmax(0))  # rows of ink from the middle of the head towards the tip, column by column
    ends = y - run + 1 if up else y + run - 1
    edge = max(2, int(0.25 * space))  # the mask stops a little short of the edge of the ink
    on = [int(e) for c, e in zip(range(x0, x1), ends) if beam[max(0, (e if up else e - edge) - a):(e + edge if up else e) + 1 - a, c - left].any()]
    if len(on) < STUB_SOLID * (x1 - x0):
        return None
    half = int(0.75 * space)
    return (min(on), y + half, x0, x1) if up else (y - half, max(on) + 1, x0, x1)


def beam_stubs(heads: list[Head], stems: list[Stem], beam_mask: np.ndarray, ink: np.ndarray, space: float, thick: float, gap: float | None = None) -> np.ndarray:
    """A short beam under the beam of its stem reads as a head (Concerto 2 p. 34, Variations p. 55, with scores up to 0.87), in place: the head goes, and the ink it stands on is a beam, which
    the mask left out, so the stem is counted again. It gives that ink. Only a head of a stem with another head: a head with no stem proves nothing here."""
    out = np.zeros(ink.shape, bool)
    changed = []
    for st in stems:
        for i in list(st.heads):
            box = _stub_box(heads[i], st, [heads[j].y for j in st.heads if j != i], ink, beam_mask, space)
            if box is None:
                continue
            r0, r1, x0, x1 = box
            r0 = max(0, r0)
            out[r0:r1, x0:x1] = ink[r0:r1, x0:x1]
            for k in heads[i].stems:
                stems[k].heads.remove(i)
            heads[i].stems, heads[i].loose = [], True
            changed.append(st)
    mask = beam_mask | out
    for st in changed:
        st.levels = (_count(_runs_at_tip(mask, st, -1, space, (0.3, 0.5)), thick, space, None, not st.small), _count(_runs_at_tip(mask, st, 1, space, (0.3, 0.5)), thick, space, None, not st.small))
    return out


def worn_stems(heads: list[Head], stems: list[Stem], beam_mask: np.ndarray, ink: np.ndarray, space: float, thick: float, gap: float | None = None) -> None:
    """A stem worn away, in place (P064: the middle one of three decoration semicorcheas, whose stem left no ink). The head then has no stem, and the network
    leaves it as a lone note. A black head with no stem that stands between two stems of one beam, the same way and the same size as it, on the side of the
    heads of that beam and close under it (at most :data:`WORN_SHORT_SS` of white between the inner edge of the beams and the head), hangs from that beam: it
    gets its stem, from the head to the line between the two tips, and the beams the stem meets there. A longer stem does not wear away to nothing, and a
    head further from the beam is a note of another line, or a head joined to a chord by a slanted stroke (Etudes p. 56)."""
    h, w = ink.shape
    beamed = [k for k, st in enumerate(stems) if st.heads and st.up is not None and max(st.levels)]
    for i, hd in enumerate(heads):
        if hd.stems or hd.loose or hd.kind != "black":
            continue
        left = [k for k in beamed if WORN_DX_SS[0] * space <= hd.x - stems[k].x <= WORN_DX_SS[1] * space]
        right = [k for k in beamed if WORN_DX_SS[0] * space <= stems[k].x - hd.x <= WORN_DX_SS[1] * space]
        best = None
        for a in left:
            for b in right:
                sa, sb = stems[a], stems[b]
                if sa.up != sb.up or sa.small != hd.small or sb.small != hd.small or not (sa.levels[1] and sb.levels[0]):
                    continue
                side = 1 if sa.up else -1  # a stem up stands right of its head, a stem down left of it
                x = hd.x + side * WORN_SIDE_SS * space
                ta, tb = (sa.top, sb.top) if sa.up else (sa.bottom, sb.bottom)
                tip = ta + (tb - ta) * (x - sa.x) / max(sb.x - sa.x, 1e-6)
                xi = int(round(x))
                if not 0 < xi < w - 1:
                    continue
                if not beam_mask[max(0, int(tip - 0.3 * space)):int(tip + 0.3 * space) + 1, xi].any() and not beam_mask[max(0, int(tip + (0.3 if sa.up else -0.6) * space)):int(tip + (0.6 if sa.up else -0.3) * space) + 1, xi].any():
                    continue
                # the inner edge of the beams at the stem, from the tip inwards
                step = 1 if sa.up else -1
                y, white = int(tip), 0
                while 0 <= y + step < h and white <= 0.3 * space and abs(y - tip) <= 4 * space:
                    y += step
                    white = 0 if beam_mask[y, max(0, xi - 1):xi + 2].any() else white + 1
                inner = y - step * white
                way = (hd.y - side * 0.4 * space - inner) * step  # white from the beams to the edge of the head
                if not 0 <= way <= WORN_SHORT_SS * space:
                    continue  # in the beams, or too far from them
                best = (a, b, x, tip)
                break
            if best:
                break
        if best is None:
            continue
        a, b, x, tip = best
        up = stems[a].up
        st = Stem(x=float(x), top=float(tip) if up else float(hd.y), bottom=float(hd.y) if up else float(tip), heads=[i], up=up, small=hd.small)
        stems.append(st)
        hd.stems = [len(stems) - 1]
        st.levels = (_count(_runs_at_tip(beam_mask, st, -1, space, (0.3, 0.5)), thick, space, None, not st.small), _count(_runs_at_tip(beam_mask, st, 1, space, (0.3, 0.5)), thick, space, None, not st.small))


def _drop_flag_edges(heads: list[Head], stems: list[Stem]) -> None:
    """The right edge of a flag can read as a short stem beside the head of the stem it hangs on (P060). A real stem has at least one head on its normal side (left of a stem up, right of a
    stem down), so a stem whose heads all stand on the other side, and all have another stem, holds none of them."""
    for k, st in enumerate(stems):
        if not st.heads:
            continue
        side = -1 if st.up else 1
        if any((heads[i].x - st.x) * side > 0 or len(heads[i].stems) < 2 for i in st.heads):
            continue
        for i in st.heads:
            heads[i].stems.remove(k)
        st.heads = []
        st.up = None
    # a head on two stems that go the same way is the head of the stem on its normal side: small notes stand so close that a head reaches the stem of its neighbour (P012)
    for i, h in enumerate(heads):
        for up in (True, False):
            same = [k for k in h.stems if stems[k].up == up]
            if len(same) != 2:
                continue
            side = -1 if up else 1
            size = {k: stems[k].bottom - stems[k].top for k in same}
            short, long_ = sorted(same, key=lambda k: size[k])
            wrong = [short] if size[short] < 0.5 * size[long_] else [k for k in same if (h.x - stems[k].x) * side < 0]  # a sliver beside a real stem is the edge of its flag (E03)
            if len(wrong) == 1:
                h.stems.remove(wrong[0])
                stems[wrong[0]].heads.remove(i)
    # a head on a stem up and a stem down that both stand on one side of it: the one it stands on the wrong side of is a neighbour's, when a head of that stem stands on its normal side (P058)
    for i, h in enumerate(heads):
        if len(h.stems) == 2 and stems[h.stems[0]].up != stems[h.stems[1]].up:
            for k in list(h.stems):
                side = -1 if stems[k].up else 1
                other = next(o for o in h.stems if o != k)
                good = (h.x - stems[other].x) * (-1 if stems[other].up else 1) > 0
                if (h.x - stems[k].x) * side < 0 and good and any(j != i and (heads[j].x - stems[k].x) * side > 0 for j in stems[k].heads):
                    h.stems.remove(k)
                    stems[k].heads.remove(i)
                    break


def _ellipse(space: float, a: float, b: float) -> tuple[int, np.ndarray]:
    r = int(space)
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return r, (xx / (a * space)) ** 2 + (yy / (b * space)) ** 2 <= 1


def _around(ink: np.ndarray, x: float, y: float, r: int) -> np.ndarray:
    y0, x0 = int(round(y)) - r, int(round(x)) - r
    return ink[max(0, y0):y0 + 2 * r + 1, max(0, x0):x0 + 2 * r + 1]


def _fill(ink: np.ndarray, x: float, y: float, space: float) -> float:
    """The share of ink in the middle of a head."""
    r, inner = _ellipse(space, 0.3, 0.2)
    crop = _around(ink, x, y, r)
    return float(crop[inner].mean()) if crop.shape == inner.shape else 1.0


def _hollow(ink: np.ndarray, x: float, y: float, space: float) -> bool:
    """An empty middle, or white shut in by ink: a pentagrama line through a half head leaves ink in its middle, and white over and under it."""
    if _fill(ink, x, y, space) < HOLLOW_FILL:
        return True
    crop = _around(ink, x, y, int(0.7 * space))
    lab, n = ndimage.label(~crop)
    open_ = {*lab[0].tolist(), *lab[-1].tolist(), *lab[:, 0].tolist(), *lab[:, -1].tolist()}
    return sum(int((lab == k).sum()) for k in range(1, n + 1) if k not in open_) >= HOLE_SS2 * space ** 2


def _ring(ink: np.ndarray, st: Stem, side: int, space: float) -> tuple[float, float] | None:
    """The centre of a hollow ring at the end of a stem where its heads stand: ``side`` -1 at the left of its bottom, 1 at the right of its top. The ring can be broken, so no closed hollow is asked
    for, but it has ink over, under and on both sides of its middle: the white between a head and an accent has not."""
    r, outer = _ellipse(space, 0.5, 0.38)
    inner = _ellipse(space, 0.3, 0.2)[1]
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    rim = outer & ~inner
    parts = [rim & (yy < 0) & (abs(xx) < 0.25 * space), rim & (yy > 0) & (abs(xx) < 0.25 * space), rim & (xx < 0) & (abs(yy) < 0.2 * space), rim & (xx > 0) & (abs(yy) < 0.2 * space)]
    end = st.bottom if side < 0 else st.top
    best = None
    for dx in np.arange(0.35, 0.66, 0.1):
        for dy in np.arange(-0.4, 0.41, 0.1):
            x, y = st.x + side * dx * space, end + side * dy * space
            crop = _around(ink, x, y, r)
            if crop.shape != inner.shape:
                continue
            fill = float(crop[inner].mean())
            edge = min(float(crop[p].mean()) for p in parts)
            if fill < HOLLOW_FILL and edge >= RING_INK and (best is None or edge - fill > best[0]):
                best = (edge - fill, x, y)
    return best[1:] if best else None


def small_halves(heads: list[Head], stems: list[Stem], ink: np.ndarray, staffs: PageStaffs, space: float) -> None:
    """The network has seen no real small half head: on the real pages it marks none, and it reads one as a black head with a low score, or not at all (Piano concerto 1 p. 16). So the ink decides, in place.
    A small head it is unsure of, with a hollow middle and no beam, is a half head. A stem of small heads that runs on past its last head, to the end where its heads stand, has lost a head there
    when a hollow ring stands at that end: a stem ends on a head, and the heads of a stem are of one kind."""
    for h in heads:
        if h.small and h.kind == "black" and h.score < HEAD_UNSURE and not any(max(stems[k].levels) for k in h.stems) and _hollow(ink, h.x, h.y, space):
            h.kind = "half"
    for si, st in enumerate(stems):
        mine = [heads[i] for i in st.heads]
        if not mine or max(st.levels) or not all(h.small for h in mine):
            continue
        side = 1 if sum(h.x for h in mine) > len(mine) * st.x else -1  # at the left of the stem: a stem up, and its last head stands at the bottom
        if min(abs(h.y - (st.top if side > 0 else st.bottom)) for h in mine) < 1.5 * space:
            continue
        at = _ring(ink, st, side, space)
        if at:
            st.heads.append(len(heads))
            heads.append(Head(at[0], at[1], "half", True, 0.5, mine[0].staff, staffs.head_step(mine[0].staff, *at), [si]))
            for h in mine:
                h.kind = "half"


def strokes_of_signs(heads: list[Head], stems: list[Stem], marks: list[Mark], space: float) -> int:
    """The left stroke of a flat or a natural that touches a head is no stem of that head (plan 02b, phase 1). A stroke with no beam and no flag is the stroke
    of a sign found by the network when the sign's centre stands just right of it, as a sign's centre stands right of its own left stroke, and the stroke ends
    inside the height of the sign. A real stem with the sign of the next head beside it stands further left of that centre (0.59 to 0.76 staff spaces on the
    real pages, against 0.28 to 0.34 for the strokes) and runs past the sign. P036 (Nocturnes p. 54): the flat of Eb5 touches the C5 before it, whose real
    stem goes down to the beams; the stroke made it a second note, a negra. Minor works p. 19: the natural beside an F3. Polonaises p. 16: the stroke of a
    double flat took the top head of a chord on a stem down (``_one_stem_per_head`` keeps a head on the stem up). The head keeps its other stems; with none left
    it is a head with no stem. Gives the number of strokes taken away."""
    dx0, dx1 = SIGN_STROKE_DX_SS[0] * space, SIGN_STROKE_DX_SS[1] * space
    reach = SIGN_STROKE_REACH_SS * space
    signs = [m for m in marks if m.cls in ("acc_flat", "acc_natural", "acc_dflat")]
    n = 0
    for k, st in enumerate(stems):
        if not st.heads or max(st.levels) or st.flags or st.far_flags or st.ink_flags or st.more_flags:
            continue
        if not any(dx0 <= m.x - st.x <= dx1 and m.y - reach <= st.top and st.bottom <= m.y + reach for m in signs):
            continue
        for i in st.heads:
            heads[i].stems.remove(k)
        st.heads = []
        n += 1
    return n


def _one_stem_per_head(heads: list[Head], stems: list[Stem]) -> None:
    """Two lines of music in one hand meet where the top head of a stem down touches the bottom head of a stem up: the head reaches both stems, but it is one key. It stays on the stem up, the
    line it is drawn for, unless that figure is the shorter one (P059: a negra over a triplet chord; P020: a second on the stem up). The stem down keeps its other heads."""
    def figure(st: Stem) -> int:
        return max(*st.levels, st.flags)

    for i, h in enumerate(heads):
        if len(h.stems) != 2:
            continue
        a, b = h.stems
        k_up, k_down = (a, b) if stems[a].up else (b, a)
        up, down = stems[k_up], stems[k_down]
        if up.up is not True or down.up is not False or not down.x < h.x < up.x:
            continue
        others = [k for k in down.heads if k != i]
        if not others or h.y > min(heads[k].y for k in others) or any(heads[k].y > h.y for k in up.heads):
            continue
        if figure(up) <= figure(down):
            h.stems.remove(k_down)
            down.heads.remove(i)


def _strokes(ink: np.ndarray, x: float, y: float, space: float, reach: float) -> list[tuple[float, float, float]]:
    """The vertical strokes around a sign: (x, top, bottom), from the longest run of ink down each column."""
    x0, y0 = max(0, int(x - reach * space)), max(0, int(y - 2.4 * space))
    crop = ink[y0:int(y + 2.4 * space), x0:int(x + reach * space) + 1]
    cols: list[tuple[int, int, int] | None] = []
    for j in range(crop.shape[1]):
        d = np.diff(np.concatenate([[0], crop[:, j].astype(np.int8), [0]]))
        p, q = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        k = int(np.argmax(q - p)) if len(p) else -1
        cols.append((x0 + j, y0 + int(p[k]), y0 + int(q[k])) if k >= 0 and q[k] - p[k] >= 1.2 * space else None)
    out, run = [], []
    for c in cols + [None]:
        if c is not None:
            run.append(c)
        elif run:
            if len(run) <= 0.35 * space + 1:
                out.append((float(np.mean([r[0] for r in run])), float(min(r[1] for r in run)), float(max(r[2] for r in run))))
            run = []
    return out


def fourth_flag(heads: list[Head], stems: list[Stem], ink: np.ndarray, space: float) -> None:
    """The network has one class for three flags or more, so a semifusa reads as a fusa. Each flag adds the same height to the stack beside the stem: three flags stand 1.8 to 2.2 staff spaces tall,
    four 2.45 to 2.95. A lower stack can be four flags cut by other ink, so the strokes are counted there, from the tip to the heads."""
    for st in stems:
        if st.flags != 3 or st.up is None:
            continue
        ys = [heads[i].y for i in st.heads]
        a, b = (int(st.top - 0.3 * space), int(min(ys) - 0.6 * space)) if st.up else (int(max(ys) + 0.6 * space), int(st.bottom + 0.3 * space))
        a, b = max(0, a), min(ink.shape[0], b)
        if _stack_height(ink, st, a, b, space) >= FLAG_FOUR_SS * space:
            st.flags = 4
            continue
        counts = []
        for o in (0.3, 0.45, 0.6, 0.75, 0.9):
            x = int(st.x + o * space)
            if not 0 <= x < ink.shape[1] or b <= a:
                continue
            d = np.diff(np.concatenate([[0], ink[a:b, x].astype(np.int8), [0]]))
            counts.append(sum(q - p >= 2 for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])))
        if counts and np.median(counts) >= 4:
            st.flags = 4
        elif counts and max(counts) >= 5:
            st.more_flags = True  # flags merge near the stem: some column shows more strokes than three flags should, but only the bar can tell (P060 shows five on three, dev9-00266 on four)


def _stack_height(ink: np.ndarray, st: Stem, a: int, b: int, space: float) -> float:
    """The height of the flags of a stem: from the first ink at its tip, in a few columns beside it, to the first gap wider than the space between two flags."""
    out = []
    for o in (0.4, 0.6, 0.8):
        x = int(st.x + o * space)
        if not 0 <= x < ink.shape[1] or b <= a:
            continue
        col = ink[a:b, x] if st.up else ink[a:b, x][::-1]
        ys = np.nonzero(col)[0]
        if not len(ys):
            out.append(0.0)
            continue
        cut = np.nonzero(np.diff(ys) > FLAG_GAP_SS * space)[0]
        out.append(float(ys[cut[0]] - ys[0] + 1) if len(cut) else float(ys[-1] - ys[0] + 1))
    return float(np.median(out)) if out else 0.0


def second_bowl(gray: np.ndarray, m: Mark, marks: list[Mark], heads: list[Head], space: float) -> bool:
    """A double flat the network marks as one flat: a second closed bowl of the same size stands beside its own, at the same height. A stem or the edge of a head has no hollow, which is why this
    counts bowls and not strokes (E07b). A hollow another sign or a half head explains does not count."""
    x0, y0 = max(0, int(m.x - 2 * space)), max(0, int(m.y - 1.5 * space))
    crop = gray[y0:int(m.y + 1.5 * space), x0:int(m.x + 2 * space)] >= 128
    lab, n = ndimage.label(crop)
    bowls = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl[0].start == 0 or sl[1].start == 0 or sl[0].stop == crop.shape[0] or sl[1].stop == crop.shape[1]:
            continue
        ys, xs = np.nonzero(lab[sl] == k)
        bowls.append((float(xs.mean()) + sl[1].start + x0, float(ys.mean()) + sl[0].start + y0, len(ys) / space ** 2))
    own = [c for c in bowls if abs(c[0] - m.x) < 0.55 * space and abs(c[1] - m.y) < 0.9 * space and c[2] >= BOWL_MIN_SS2]
    if not own:
        return False
    ox, oy, oa = max(own, key=lambda c: c[2])
    for x, y, area in bowls:
        if not BOWL_PITCH_SS[0] * space <= abs(x - ox) <= BOWL_PITCH_SS[1] * space or abs(y - oy) > BOWL_DY_SS * space or not 0.6 <= area / oa <= 1.6:
            continue
        sign = any(q is not m and q.cls.startswith("acc") and abs(q.x - x) < 0.6 * space and abs(q.y - y) < 0.9 * space for q in marks)
        half = any(h.kind != "black" and abs(h.x - x) < 0.6 * space and abs(h.y - y) < 0.6 * space for h in heads)
        if not sign and not half:
            return True
    return False


def one_sign_per_peak(marks: list[Mark], space: float) -> list[Mark]:
    """The network can give one printed sign two peaks of its class, one above the other along its stroke (P010: a flat, 0.59 and 0.36, 4 px apart). The weaker one then goes
    to the next head at its height, which plays the wrong key. Two peaks of one class within :data:`SIGN_TWICE_SS` are one sign, and the stronger stays."""
    kept: list[Mark] = []
    for m in sorted((m for m in marks if m.cls.startswith("acc")), key=lambda m: -m.score):
        if not any(q.cls == m.cls and np.hypot(q.x - m.x, q.y - m.y) <= SIGN_TWICE_SS * space for q in kept):
            kept.append(m)
    keep = {id(m) for m in kept}
    return [m for m in marks if not m.cls.startswith("acc") or id(m) in keep]


def check_signs(marks: list[Mark], ink: np.ndarray, space: float) -> list[Mark]:
    """The shape of a sign, in place, when the network itself is not sure: it has seen few real naturals. The right stroke of a natural starts and ends lower than the left one, by 0.3 staff
    spaces and more on 98 % of the naturals of the dev pages; those of a sharp do not (P044, scored 0.43). A sure sharp stays one: a head touching it can pass for a stroke (Mazurkas p. 37)."""
    for m in marks:
        if m.cls == "acc_sharp" and m.score < SIGN_UNSURE:
            st = _strokes(ink, m.x, m.y, space, 0.95)
            left = [s for s in st if -0.9 * space <= s[0] - m.x < 0.05 * space]
            right = [s for s in st if -0.05 * space < s[0] - m.x <= 0.9 * space]
            if left and right:
                a, b = max(left), min(right)
                if b[1] - a[1] >= SIGN_STEP_SS * space and b[2] - a[2] >= SIGN_STEP_SS * space:
                    m.cls = "acc_natural"
        elif m.cls == "acc_flat" and m.score < SIGN_UNSURE:  # a flat has one stroke; two of one height, as close as those of a sharp, are a sharp beside a head (Piano concerto 1 p. 16)
            st = _strokes(ink, m.x, m.y, space, 0.6)
            left = [s for s in st if s[0] - m.x < 0]
            right = [s for s in st if s[0] - m.x > 0]
            if left and right:
                a, b = max(left), min(right)
                if 0.3 * space <= b[0] - a[0] <= 0.7 * space and abs(b[1] - a[1]) < SIGN_STEP_SS * space and abs(b[2] - a[2]) < SIGN_STEP_SS * space:
                    m.cls = "acc_sharp"
    return marks


def _column_runs(ink: np.ndarray, x: int, a: int, b: int, staffs: PageStaffs) -> list[tuple[int, int]]:
    """The runs of ink down a column, from the top. ``ink`` has no pentagrama lines, so a stroke crossing one comes in two pieces: they are one run again when the gap stands on a line."""
    d = np.diff(np.concatenate([[0], ink[a:b, x].astype(np.int8), [0]]))
    lines = [float(np.interp(x, p.xs, p.ys[k])) - a for p in staffs.pentagramas if p.x0 <= x <= p.x1 for k in range(5)]
    out: list[tuple[int, int]] = []
    for p, q in zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()):
        if out and p - out[-1][1] <= staffs.thickness + 2 and any(out[-1][1] - 1.5 <= y <= p + 1.5 for y in lines):
            out[-1] = (out[-1][0], q)
        else:
            out.append((p, q))
    return out


def _grid_at(staffs: PageStaffs, x: int, a: int) -> list[float]:
    """The rows of the pentagrama lines at a column, and of the ledger lines they lead to, from row ``a``: a run on one of them, no thicker than a line, is what is left of the line beside a
    stem (P068), and not every ledger line is found."""
    rows: list[float] = []
    for p in staffs.pentagramas:
        if p.x0 <= x <= p.x1:
            top, bottom = float(np.interp(x, p.xs, p.ys[0])), float(np.interp(x, p.xs, p.ys[4]))
            rows += [top + k * (bottom - top) / 4 - a for k in range(-6, 11)]
    return rows


def _flag_span(heads: list[Head], st: Stem, space: float, h: int) -> tuple[float, int, int, int]:
    """The free end of a stem: its tip, the rows from the tip to the last head, and which way is inwards."""
    ys = [heads[i].y for i in st.heads]
    tip, free = (st.top, min(ys) - st.top) if st.up else (st.bottom, st.bottom - max(ys))
    sign = 1 if st.up else -1
    a, b = sorted((tip - sign * 0.2 * space, tip + sign * (free - 0.9 * space)))
    return free, max(0, int(a)), min(h, int(b)), sign


def check_flags(heads: list[Head], stems: list[Stem], ink: np.ndarray, staffs: PageStaffs, space: float) -> None:
    """Two flags show as two strokes in some column beside the stem. A stem that shows one stroke in every column has one flag, however thick: the network takes a flag crossing the lines for
    more (P068)."""
    h, w = ink.shape
    for st in stems:
        if st.flags < 2 or max(st.levels) or st.up is None or not st.heads:
            continue
        free, a, b, _ = _flag_span(heads, st, space, h)
        if free < FLAG_FREE_SS * space or b <= a:
            continue
        xs = [int(st.x + o * space) for o in (0.35, 0.55, 0.75, 1.0)]
        counts = []
        for x in xs:
            if 0 <= x < w:
                lines = _grid_at(staffs, x, a)
                counts.append(sum(q - p >= FLAG_STROKE_SS * space and not (q - p <= staffs.thickness + 2 and any(p - 1 <= y <= q + 1 for y in lines)) for p, q in _column_runs(ink, x, a, b, staffs)))
        if counts and max(counts) == 1:
            st.flags = 1


def _flag_root(ink: np.ndarray, st: Stem, a: int, b: int, staffs: PageStaffs, space: float, share: float = 1.0) -> bool:
    """A flag leaves its stem at the tip and runs along it for a while, so ink beside a stem, near the tip, is a flag and not a sign that stands close (P053: a flag running into a clef)."""
    x = int(st.x + 0.15 * space)
    if not 0 <= x < ink.shape[1]:
        return False
    runs = _column_runs(ink, x, a, b, staffs)
    if not runs:
        return False
    p, q = runs[0] if st.up else runs[-1]
    return q - p >= FLAG_ROOT_SS * share * space


def link_flags(stems: list[Stem], marks: list[Mark], space: float) -> None:
    """A flag hangs on the right of a stem, near its tip, in place. Stems without heads take no flag."""
    for f in marks:
        if not f.cls.startswith("flag"):
            continue
        best, dist = None, 1e9
        for st in stems:
            if not st.heads or not -0.3 * space <= f.x - st.x <= 1.6 * space:
                continue
            tip = st.top if st.up else st.bottom
            d = abs(f.y - tip)
            if d <= 3.2 * space and st.top - space <= f.y <= st.bottom + space and d < dist:
                best, dist = st, d
        if best is not None:
            best.flags = max(best.flags, int(f.cls[-1]))


def flags_in_ink(heads: list[Head], stems: list[Stem], marks: list[Mark], ink: np.ndarray, space: float, staffs: PageStaffs | None = None) -> None:
    """A flag the network did not mark (E04, P013), in place: solid ink that leaves the free end of a stem on its right, and goes on for the width of a flag. A stem with no head near its
    end has only a flag or a beam there, and a slur or a pentagrama line crossing it is too thin to count. Ink of a sign the network knows is not a flag (P034: the curve of a clef)."""
    h, w = ink.shape
    signs = [m for m in marks if m.cls.startswith(("clef", "acc", "rest", "time"))]
    for st in stems:
        if not st.heads or st.flags or max(st.levels) or st.up is None:
            continue
        ys = [heads[i].y for i in st.heads]
        tip, free = (st.top, min(ys) - st.top) if st.up else (st.bottom, st.bottom - max(ys))
        if free < FLAG_FREE_SS * space:
            continue
        sign = 1 if st.up else -1
        a, b = sorted((tip - sign * 0.2 * space, tip + sign * (free - 0.9 * space)))
        a, b = max(0, int(a)), min(h, int(b))
        small = any(heads[i].small for i in st.heads)  # a flag of small print is shorter, as a short beam is (Piano concerto 2 p. 3: it ends 0.6 from its stem), and one small head tells the print: the network calls the heads of an octave apart
        if any(0 < m.x - st.x <= FLAG_SIGN_SS * space and a - 2 * space <= m.y <= b + 2 * space for m in signs) and not (staffs is not None and _flag_root(ink, st, a, b, staffs, space, 0.75 if small else 1.0)):
            continue
        for far in (FLAG_FAR_SS, FLAG_FAR_SS * 0.75) if small else (FLAG_FAR_SS,):
            counts = []
            for o, thick in ((0.35, FLAG_THICK_SS), (far, 0.5 * FLAG_THICK_SS)):
                x = int(st.x + o * space)
                if not 0 <= x < w or b <= a:
                    counts.append(0)
                    continue
                col = ink[a:b, x] if st.up else ink[a:b, x][::-1]
                d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
                counts.append(sum(q - p >= thick * space for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])))
            if counts[0] and counts[1] and ((counts == [1, 2] and far == FLAG_FAR_SS) or _flag_shape(ink, st, a, b, space, far)):  # that near the stem a tie beside it shows two strokes too (Piano concerto 1 p. 4)
                st.flags = 2 if counts == [1, 2] else int(min(counts[0], 4))  # two flags can meet at the stem and show apart only further out (P073)
                st.ink_flags = True
                break


def flags_under_the_floor(peaks: dict[str, np.ndarray], heads: list[Head], stems: list[Stem], ink: np.ndarray, staffs: PageStaffs, space: float, floor: float) -> None:
    """A flag the network sees under its floor, in place (P041: 0.23, a narrow flag that turns down along its stem into the flat of the next note, so the ink
    test of :func:`flags_in_ink` finds nothing 0.75 staff spaces out). It counts when its stem has a free end with no beam and no flag, the peak stands where
    :func:`link_flags` puts a flag, and the ink shows the root of a flag: a stroke that leaves the tip and runs along the stem (:func:`_flag_root`)."""
    h, w = ink.shape
    for cls, rows in peaks.items():
        if not cls.startswith("flag"):
            continue
        for fx, fy, sc in rows:
            if not FLAG_LOW <= sc < floor:
                continue
            best, dist = None, 1e9
            for st in stems:
                if not st.heads or st.up is None or not -0.3 * space <= fx - st.x <= 1.6 * space:
                    continue
                tip = st.top if st.up else st.bottom
                d = abs(fy - tip)
                if d <= 3.2 * space and st.top - space <= fy <= st.bottom + space and d < dist:
                    best, dist = st, d
            if best is None or best.flags or max(best.levels) or best.far_flags:
                continue
            free, a, b, _ = _flag_span(heads, best, space, h)
            if free < FLAG_FREE_SS * space or b <= a or not _flag_root(ink, best, a, b, staffs, space, 0.75 if best.small else 1.0):
                continue
            best.flags = int(cls[-1])


def flags_at_far_end(heads: list[Head], stems: list[Stem], marks: list[Mark], ink: np.ndarray, space: float, staffs: PageStaffs | None = None) -> None:
    """A stem up and a stem down printed in one line have one tip each: the heads on the other side of the stroke hang from its far end, and so does their flag (Polonaises p. 121)."""
    for st in stems:
        if st.up is None or not st.heads:
            continue
        far = [i for i in st.heads if (heads[i].x > st.x) == st.up]
        if not far or len(far) == len(st.heads):
            continue
        other = replace(st, up=not st.up, heads=far, flags=0, levels=(0, 0), ink_flags=False)
        link_flags([other], marks, space)
        flags_in_ink(heads, [other], marks, ink, space, staffs)
        st.far_flags = other.flags


def _flag_shape(ink: np.ndarray, st: Stem, a: int, b: int, space: float, reach: float = 0.75) -> bool:
    """A flag grows out of the tip of its stem, and falls towards the heads as it goes right. A fingering digit beside the stem does not touch it, and what is left of a line or a slur runs level."""
    def first(o: float) -> tuple[int, int] | None:
        x = int(st.x + o * space)
        col = ink[a:b, x] if st.up else ink[a:b, x][::-1]
        d = np.diff(np.concatenate([[0], col.astype(np.int8), [0]]))
        for p, q in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
            if q - p >= 0.5 * FLAG_THICK_SS * space:
                return int(p), int(q)
        return None

    near, far = first(0.35), first(reach)
    if near is None or far is None or near[0] > FLAG_TIP_SS * space:
        return False
    cut = reach < FLAG_FAR_SS and far[1] == near[1] == b - a and far[0] > near[0]  # on a short stem the rows end inside the flag: its top still falls (Piano concerto 2 p. 3)
    if far[1] <= near[1] and not cut:
        return False
    rows = range(a + near[0], a + near[1]) if st.up else range(b - near[1], b - near[0])
    x0, x1 = int(st.x) + 1, int(st.x + 0.35 * space) + 1
    return any(ink[y, x0:x1].all() for y in rows)


def place_octavas(octavas: list[Octava], heads: list[Head], staffs: PageStaffs, ink: np.ndarray | None = None) -> None:
    """A line between two pentagramas stands over the lower one (8va), in place, unless it is printed as an 8vb of the upper one: its end hook points up and
    not down, toward heads over it that stand nearer than any head under it. Then it moves under the upper pentagrama. Counting the heads on each side moved
    9 of the 118 lines between two pentagramas of 136 real pages, all of them 8va lines over the lower pentagrama with their hook down (P080, P065, Waltzes
    p. 91 four times, Scherzos p. 45, Rondeaus pp. 58 and 84, Minor works p. 19): the bass notes of the system above hang towards a line, the notes under it
    rise to it. With no ink the lines stay as they are."""
    if ink is None:
        return
    sp = staffs.space
    for o in octavas:
        if not o.above or o.staff == 0:
            continue
        up, down = staffs.pentagramas[o.staff - 1], staffs.pentagramas[o.staff]
        if not up.bottom <= o.y <= down.top:
            continue
        hook_up, hook_down = _hook_side(ink, o, sp, -1), _hook_side(ink, o, sp, 1)
        if hook_up is None or hook_down is not None:
            continue
        near = [h.y for h in heads if o.x0 <= h.x <= o.x1]
        over = min((o.y - y for y in near if up.bottom < y < o.y), default=np.inf)
        under = min((y - o.y for y in near if o.y < y < down.top), default=np.inf)
        if over < under:
            o.staff, o.above, o.x1, o.hook = o.staff - 1, False, max(o.x1, hook_up), True


def _hook_side(ink: np.ndarray, o: Octava, sp: float, side: int) -> float | None:
    """The x of a short vertical stroke at the right end of a line, going up from it (``side`` -1) or down (1): a column with ink over at least 0.5 staff
    spaces in the 1.4 staff spaces beside the line, from 0.2 staff spaces off it, within 1.2 staff spaces left of its end and 1.6 right of it."""
    a, b = (o.y - 1.6 * sp, o.y - 0.2 * sp) if side < 0 else (o.y + 0.2 * sp, o.y + 1.6 * sp)
    xa, xb = max(0, int(o.x1 - 1.2 * sp)), min(ink.shape[1], int(o.x1 + 1.6 * sp))
    cols = ink[max(0, int(a)):max(0, int(b)), xa:xb].sum(0)
    tall = np.nonzero(cols >= 0.5 * sp)[0]
    return float(xa + tall[-1]) if len(tall) else None


def _width_at(mask: np.ndarray, x: float, y: float, reach: int) -> int:
    """The run of the head mask through a head's centre, along its row."""
    row, c = mask[int(y)], int(x)
    if not (0 <= c < row.size) or not row[c]:
        return 0
    a = c
    while a > 0 and c - a < reach and row[a - 1]:
        a -= 1
    b = c
    while b < row.size - 1 and b - c < reach and row[b + 1]:
        b += 1
    return b - a + 1


def measure_sizes(heads: list[Head], mask: np.ndarray, space: float) -> None:
    """The width of each black head, in staff spaces, in place. Only a measure: the size stays the network's, because a limit on the width of
    a page read 204 big heads as small on the synthetic test (network: 0) for 3 more small heads of 38 on the real passages. Phase 8 can
    compare the heads of one beam, which is what P058 asks."""
    reach = int(2 * space)
    for h in heads:
        if h.kind == "black":
            h.width = _width_at(mask, h.x, h.y, reach) / space
            r = int(0.8 * space)
            y, x = int(h.y), int(h.x)
            h.size = float(np.sqrt(mask[max(0, y - r):y + r, max(0, x - r):x + r].sum())) / space


def unsure_sizes(heads: list[Head], space: float) -> None:
    """A small head the network is not sure about can come out big: the map with the most of its score names it, with 0.36 to 0.65 (Piano concerto 1 p. 16: width 0.8 to 0.95, the big heads 1.25). Only
    then, and beside a small head of its pentagrama, the width decides: as a rule for every head it fails on synthetic pages (``measure_sizes``), and on a head of a big beam (Waltzes p. 75)."""
    big = [h.width for h in heads if h.kind == "black" and not h.small and h.width and h.score >= 0.8]
    if big:
        limit = SIZE_SHARE * float(np.median(big))
        small = [h for h in heads if h.small]
        for h in heads:
            if h.kind == "black" and not h.small and h.score < HEAD_UNSURE and 0 < h.width <= limit and any(o.staff == h.staff and abs(o.x - h.x) <= 1.5 * space for o in small):
                h.small = True


def _rings(ink: np.ndarray, head_mask: np.ndarray, space: float) -> list[tuple[float, float]]:
    """The centres of the rings alone in their ink: a part of the print with no stem or beam joined to it, wider than tall, that shuts in some white, where the head mask responds. Beams, clefs, rests,
    letters and the bowls of signs are joined to something, or stand."""
    lab, box = _labels(ink)
    w, h = box[:, 2] / space, box[:, 3] / space
    size = (RING_WIDE_SS[0] <= w) & (w <= RING_WIDE_SS[1]) & (RING_TALL_SS[0] <= h) & (h <= RING_TALL_SS[1]) & (w >= RING_LONG * h)
    r = int(space)
    out = []
    for k in np.nonzero(size)[0]:
        x, y, wide, tall = box[k].tolist()
        part = lab[y:y + tall, x:x + wide] == k + 1
        hole = ndimage.binary_fill_holes(part) & ~part
        if hole.sum() < RING_HOLE_SS2 * space ** 2:
            continue
        ys, xs = np.nonzero(hole)
        cx, cy = x + float(xs.mean()), y + float(ys.mean())
        if head_mask[max(0, int(cy) - r):int(cy) + r, max(0, int(cx) - r):int(cx) + r].sum() >= RING_MASK_SS2 * space ** 2:
            out.append((cx, cy))
    return out


def small_wholes(heads: list[Head], head_mask: np.ndarray, staffs: PageStaffs) -> None:
    """The network has no class for a whole note of small print, and it gives no peak at all, in any class (Piano concerto 2 p. 3: a ring 1.25 staff spaces wide). A ring alone in its ink, on a pentagrama,
    where no head is known, is that note: it has no stem, and nothing else in the print is such a ring (of 43 shapes of that size on the 75 real pages, this one)."""
    if staffs.no_lines is None:
        return
    sp = staffs.space
    for x, y in _rings(staffs.no_lines < 128, head_mask, sp):
        k = next((i for i, p in enumerate(staffs.pentagramas) if p.x0 <= x <= p.x1 and p.top - 0.5 * sp <= y <= p.bottom + 0.5 * sp), -1)
        if k >= 0 and not any(abs(h.x - x) <= 1.2 * sp and abs(h.y - y) <= 1.2 * sp for h in heads):
            heads.append(Head(x, y, "whole", False, 0.5, k, staffs.head_step(k, x, y)))


def clefs_in_ink(marks: list[Mark], heads: list[Head], ink: np.ndarray, staffs: PageStaffs) -> None:
    """The network can miss a bass clef, above all a small one between two notes, and every note after it would be read in the wrong clef (Piano concerto 2 p. 34). Its print is unlike any other
    sign: a curve around the second line of the pentagrama with a dot just over that line and another just under it, at its right. The removal of the lines cuts the curve in pieces and leaves
    the two dots apart, so the curve is measured with the cuts closed and the dots without. Clefs the network sees are left as they are."""
    sp = staffs.space
    high = int(staffs.thickness) + 1
    closed = ink | ndimage.binary_closing(ink, structure=np.ones((2 * high + 1, 1), bool))
    box = _labels(closed)[1]
    parts = _labels(ink)[1]
    w, h = box[:, 2] / sp, box[:, 3] / sp
    size = (CLEF_F_WIDE[0] <= w) & (w <= CLEF_F_WIDE[1]) & (CLEF_F_TALL[0] <= h) & (h <= CLEF_F_TALL[1])
    specks = parts[(CLEF_DOT_SS[0] * sp <= parts[:, 2]) & (parts[:, 2] <= CLEF_DOT_SS[1] * sp) & (CLEF_DOT_SS[0] * sp <= parts[:, 3]) & (parts[:, 3] <= CLEF_DOT_SS[1] * sp)]
    for x, y, wide, tall in box[size].tolist():
        for k, p in enumerate(staffs.pentagramas):
            if not p.x0 <= x + wide / 2 <= p.x1:
                continue
            line = float(p.y(1, x + wide / 2))
            if not (CLEF_F_TOP[0] <= (y - line) / sp <= CLEF_F_TOP[1] and CLEF_F_BOTTOM[0] <= (y + tall - line) / sp <= CLEF_F_BOTTOM[1]):
                continue
            right = x + wide
            near = specks[(specks[:, 0] >= right - 0.4 * sp) & (specks[:, 0] + specks[:, 2] <= right + 1.3 * sp)]
            rows = (near[:, 1] + near[:, 3] / 2 - line) / sp
            if not (((-0.85 <= rows) & (rows <= -0.2)).any() and ((0.1 <= rows) & (rows <= 0.85)).any()):
                continue
            if any(x <= q.x <= right and y <= q.y <= y + tall for q in heads) or any(m.cls.startswith("clef") and m.staff == k and x - 2 * sp <= m.x <= right + 2 * sp for m in marks):
                continue
            marks.append(Mark("clef_f", x + wide / 2, line, 0.5, k))


def _sign_patch(ink: np.ndarray, x: float, y: float, sp: float) -> np.ndarray | None:
    """The ink around the centre of a sign, as a number per pixel."""
    w, h, c, r = int(0.75 * sp), int(1.6 * sp), int(round(x)), int(round(y))
    if c < w or r < h or c + w >= ink.shape[1] or r + h >= ink.shape[0]:
        return None
    return ink[r - h:r + h + 1, c - w:c + w + 1].astype(np.float32)


def _alike(a: np.ndarray, b: np.ndarray) -> float:
    """Normalized correlation of two patches."""
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def signs_under_the_floor(peaks: dict[str, np.ndarray], marks: list[Mark], heads: list[Head], staffs: PageStaffs, floor: float) -> None:
    """A sign can score just under the floor and still stand in front of its note (Sonatas p. 57: the flat of an Eb, 0.297, touching the flat of the Bb under it). Strokes cannot be measured on
    such a sign, but the sure signs of the page show how this print draws each class: a sign comes back when the network and the look of the page's own signs name the same class. Each witness
    fails alone: at these scores the network can name a flat "natural" (Preludes p. 18), and the look of a page can take a sharp for a natural (Piano concerto 1 p. 15). Two flats at one height
    are one double flat."""
    if staffs.no_lines is None:
        return
    sp = staffs.space
    ink = staffs.no_lines < 128
    looks = {}
    for c in ("acc_sharp", "acc_flat", "acc_natural"):
        kept = [p for p in (_sign_patch(ink, m.x, m.y, sp) for m in marks if m.cls == c and m.score >= SIGN_SURE) if p is not None]
        if len(kept) >= SIGN_LOOKS:
            looks[c] = np.mean(kept, axis=0)
    signs = [m for m in marks if m.cls.startswith("acc")]
    for c in looks if len(looks) > 1 else ():
        for x, y, s in peaks.get(c, np.zeros((0, 3))).tolist():
            drop = 0.55 * sp if c == "acc_flat" else 0.0
            note = [h for h in heads if 0.3 * sp <= h.x - x <= 2.5 * sp and abs(h.y - y - drop) <= 0.75 * sp]
            if s >= floor or not note or any(abs(m.x - x) < 0.6 * sp and abs(m.y - y) < 0.7 * sp or abs(m.x - x) < 1.5 * sp and abs(m.y - y) < 0.4 * sp for m in signs):
                continue
            seen = dict.fromkeys(looks, -1.0)
            for dx in range(-2, 3):
                for dy in range(-3, 4):
                    p = _sign_patch(ink, x + dx, y + dy, sp)
                    if p is not None:
                        seen = {k: max(v, _alike(p, looks[k])) for k, v in seen.items()}
            other = max(v for k, v in seen.items() if k != c)
            if seen[c] >= SIGN_LIKE and seen[c] - other >= SIGN_APART:
                marks.append(Mark(c, x, y, s, note[0].staff))


def _ink_strokes(m: np.ndarray) -> list[tuple[float, int, int, int]]:
    """The vertical strokes of a sign: runs of columns whose longest run of ink is long. Each one: its x, top, bottom and width, in px of ``m``."""
    h, w = m.shape
    longest = []
    for c in range(w):
        col = np.concatenate(([0], m[:, c].astype(np.int8), [0]))
        d = np.diff(col)
        st, en = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        k = int(np.argmax(en - st)) if len(st) else -1
        longest.append((int(en[k] - st[k]), int(st[k]), int(en[k])) if k >= 0 else (0, 0, 0))
    out, g = [], []
    for c, (n, t, b) in enumerate(longest + [(0, 0, 0)]):
        if n >= INK_STROKE * h:
            g.append((c, t, b))
        elif g:
            out.append((float(np.mean([q[0] for q in g])), min(q[1] for q in g), max(q[2] for q in g), len(g)))
            g = []
    return out


def _ink_sign(m: np.ndarray, sp: float) -> str | None:
    """The class of a sign from its strokes, or None when the shape does not say. A sharp: two long strokes of one height. A natural: two strokes, the right one lower
    by a fifth of the height and more. A flat: one stroke on its left, all its height, and a bowl in its lower half. On the 389 signs of the real pages it names, it agrees
    with the network on all of them; it stays silent on most, and on rests, digits, slurs and clefs."""
    h, w = m.shape
    st = _ink_strokes(m)
    if len(st) == 2:
        (xa, ta, ba, wa), (xb, tb, bb, wb) = st
        if not 0.2 * sp <= xb - xa <= 0.8 * sp or max(wa, wb) > 0.25 * sp or h < INK_SHARP_TALL_SS * sp:
            return None
        if m[:, int(xa + wa / 2) + 1:int(xb - wb / 2)].size == 0:
            return None
        dt, db = (tb - ta) / h, (bb - ba) / h
        if dt >= 0.2 and db >= 0.2:
            return "acc_natural"
        if dt <= 0.05 and db <= 0.05 and min(ba - ta, bb - tb) >= 0.75 * h:
            return "acc_sharp"
        return None
    if len(st) == 1:
        x, t, b, ww = st[0]
        if x > 0.35 * w or b - t < 0.8 * h or ww > 0.25 * sp:
            return None
        ys = np.nonzero(m[:, int(x + ww / 2) + 1:])[0]
        if len(ys) and ys.mean() >= 0.6 * h and ys.min() >= 0.3 * h:
            return "acc_flat"
    return None


def signs_in_the_ink(marks: list[Mark], heads: list[Head], staffs: PageStaffs) -> None:
    """A sign the network does not see at all (Piano concerto 1 p. 16: the sharp of a D#5 of small print, beside a barline, no peak at 0.2) can be read from its ink when it stands
    alone: a part of the ink of a sign's size, with no sign read on it and no head in it, and a head at its right at the height of the sign. Its strokes name the class, or it stays out."""
    if staffs.no_lines is None:
        return
    sp = staffs.space
    lab, objs = _components(staffs.no_lines < 128)
    signs = [m for m in marks if m.cls.startswith("acc")]
    for i, sl in enumerate(objs, 1):
        if sl is None:
            continue
        top, bot, left, right = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        h, w = bot - top, right - left
        if not (INK_SIGN_TALL_SS[0] * sp <= h <= INK_SIGN_TALL_SS[1] * sp and INK_SIGN_WIDE_SS[0] * sp <= w <= INK_SIGN_WIDE_SS[1] * sp):
            continue
        x, y = (left + right) / 2, (top + bot) / 2
        if any(abs(m.x - x) < 0.8 * sp and abs(m.y - y) < 1.2 * sp for m in signs):
            continue
        if any(left - 0.1 * sp <= q.x <= right + 0.1 * sp and top <= q.y <= bot for q in heads):
            continue
        beside = [q for q in heads if 0 <= q.x - right <= 2.5 * sp and top <= q.y <= bot]
        if not beside:
            continue
        c = _ink_sign(lab[sl] == i, sp)
        if c is None:
            continue
        drop = 0.55 if c == "acc_flat" else 0.0  # the box of a flat stands this far above its head, as in signs_under_the_floor
        note = [q for q in beside if abs(q.y - y - drop * sp) <= 0.5 * sp]
        if note:
            marks.append(Mark(c, float(x), float(y), FLOOR["default"], note[0].staff))


def heads_under_the_floor(peaks: dict[str, np.ndarray], heads: list[Head], stems: list[Stem], ink: np.ndarray, beam_mask: np.ndarray, staffs: PageStaffs, head_mask: np.ndarray,
                          floor: float) -> None:
    """A black head can score under the floor when its ink merges with the head beside it, or with its sign, and the stem still proves it (Mazurkas p. 22: F4 over D4 on one stem, one blob
    of ink, 0.28; Polonaises p. 86, Variations p. 9: a head with its natural, the only head of its stem). It comes back, in place, when its middle is solid ink and it stands where a head of
    that stem stands: a step or two from a sure head of the stem, or at the free end of a stem with no head. The end of a beam is no such place: it lies on the beam the network sees
    (``beam_ink`` is no witness here: it takes any solid blob, and a head on two ledger lines too, Polonaises p. 86)."""
    sp = staffs.space
    side, end = STEM_SIDE_SS * sp, STEM_END_SS * sp
    staff_y = np.array([(p.top + p.bottom) / 2 for p in staffs.pentagramas])
    new = []
    for x, y, s in peaks.get("head_black", np.zeros((0, 3))).tolist():
        if s >= floor or beam_mask[int(y), int(x)] or _fill(ink, x, y, sp) < HOLLOW_FILL or any(np.hypot(h.x - x, h.y - y) < HEAD_TWICE_SS * sp for h in heads + new):
            continue
        for st in stems:
            if abs(st.x - x) > side or not st.top - end <= y <= st.bottom + end:
                continue
            mine = [h for h in heads if not h.small and abs(st.x - h.x) <= side and st.top - end <= h.y <= st.bottom + end]
            if any(abs(h.y - y) <= HEAD_STACK_SS * sp for h in mine) or not mine and min(abs(y - st.top), abs(y - st.bottom)) <= end:
                k = int(np.argmin(np.abs(staff_y - y))) if len(staff_y) else -1
                k = _staff_of(staffs, x, y, k) if k >= 0 else k
                new.append(Head(x, y, "black", False, s, k, staffs.head_step(k, x, y) if k >= 0 else 0))
                break
    if staffs.no_lines is not None:
        lines = staffs.no_lines < 128
        for h in new:
            h.loose = h.staff >= 0 and _loose(staffs, lines, h)
    measure_sizes(new, head_mask, sp)
    heads += new


def octavas_of(ink: np.ndarray, staffs: PageStaffs) -> list[Octava]:
    """The dotted lines of the octava notation, by rule: the network scores them badly, and a row of small marks at an even pitch is
    a shape no other symbol has. The "8" is the tall ink at the left end of the row. A row that starts at the left end of a pentagrama
    with no "8" comes from the system before."""
    sp = staffs.space
    lab, box = _labels(ink)
    x, t, w, h = box.T
    dots = (OCT_MARK_MIN <= h) & (h <= 0.45 * sp) & (0.1 * sp <= w) & (w <= 0.95 * sp)
    small = sorted(zip(((2 * x + w) / 2)[dots].tolist(), ((2 * t + h) / 2)[dots].tolist(), w[dots].tolist()))
    tall = []
    for i in np.nonzero((0.9 * sp <= h) & (h <= 2.4 * sp) & (0.6 * sp <= w) & (w <= 2.0 * sp))[0].tolist():
        a, b, c, d = box[i].tolist()
        paper = np.pad(lab[b:b + d, a:a + c] != i + 1, 1, constant_values=True)
        tall.append((a, b, a + c, b + d, ndimage.label(paper)[1] - 1))  # all the paper around the shape is one part: the others are its holes
    bands = [(p.top - 0.35 * sp, p.bottom + 0.35 * sp) for p in staffs.pentagramas]
    small = [m for m in small if not any(a <= m[1] <= b for a, b in bands)]  # the nubs the removal of the lines leaves
    chains = _chains(small, [False] * len(small), OCT_GAP_SS * sp, sp)
    narrow = [c for c in chains if 0.25 * sp <= float(np.median(np.diff([m[0] for m in c]))) <= OCT_PITCH_SS * sp]
    # rows of long dashes: chained again with a wider gap, from the marks no row of the usual pitch took, so the rows of the usual pitch stay as they are
    taken = {id(m) for c in narrow for m in c}
    wide = [c for c in _chains(small, [id(m) in taken for m in small], OCT_WIDE_GAP_SS * sp, sp)
            if OCT_PITCH_SS * sp < float(np.median(np.diff([m[0] for m in c]))) <= OCT_WIDE_SS * sp]
    out: list[Octava] = []
    bits: list[Octava] = []
    long_lines: set[int] = set()  # ids of the lines of long dashes, with their sure "8"
    long_bits: list[Octava] = []  # rows of long dashes with no "8": they only carry such a line on past a slur or a gap
    for c in narrow + wide:
        x = np.array([m[0] for m in c])
        gaps = np.diff(x)
        mid = float(np.median(gaps))
        y = float(np.median([m[1] for m in c]))
        side, k, clear = _nearest_line(staffs, y)
        if clear < OCT_CLEAR_SS * sp or (side > 0 and clear > OCT_BELOW_SS * sp and k == len(staffs.pentagramas) - 1):
            continue  # on a pentagrama; or the publisher's line at the foot of the page
        if mid > OCT_PITCH_SS * sp:
            line = Octava(float(c[0][0]), float(c[-1][0]), y, k, side < 0, None, False, rows=(len(c), _rows_beside(small, c, y, sp)))
            line.number = _sure_eight(tall, ink, line.x0, y, sp)
            if line.number is None:
                long_bits.append(line)  # long dashes after letters ("cresc.", "dim.", a word), or the rest of a line cut by a slur
            elif not _text_row(ink, line.x0, line.x1, y, sp, 0.3):
                long_lines.add(id(line))
                out.append(line)
            continue
        number = _eight(tall, float(c[0][0]), y, sp)
        if number is None and _eight(tall, float(c[0][0]), y, sp, reach=OCT_EIGHT_FAR_SS) is None and np.percentile(gaps, 75) - np.percentile(gaps, 25) > OCT_EVEN * mid:
            continue  # specks in a row have uneven gaps; real lines can too (Concerto p. 43), but those have their 8
        line = Octava(float(c[0][0]), float(c[-1][0]), y, k, side < 0, number, False, rows=(len(c), _rows_beside(small, c, y, sp)))
        if _text_row(ink, line.x0, line.x1, y, sp, 0.3 if len(c) >= OCT_MIN_MARKS else 0.1):
            continue
        # A short row counts only with an 8 that has holes: a digit or a letter has none. A long row does not need them: requiring holes for
        # every row lost real lines (Concerto pp. 14 and 43, Polonaises p. 117).
        sure = _eight([b for b in tall if b[4]], line.x0, y, sp)
        if len(c) < OCT_MIN_MARKS and (sure is None or clear < 1.0 * sp or c[-1][0] - c[0][0] < OCT_SHORT_SS * sp):
            bits.append(line)  # too little to be a line, but it can carry one on past a slur
            continue
        out.append(line)
    out = _join_pieces(out, sp)
    for o in out:
        for b in sorted(bits + (long_bits if id(o) in long_lines else []), key=lambda b: b.x0):
            if abs(b.y - o.y) <= OCT_JOIN_DY_SS * sp and 0 <= b.x0 - o.x1 <= OCT_JOIN_SS * sp:
                o.x1 = b.x1
    kept = []
    h, w = ink.shape
    free = (h - sum((b - a) for a, b in bands)) * w / (sp * sp)  # the paper off the pentagramas, in square staff spaces
    dust = len(small) / max(free, 1.0)  # small marks of any kind per square staff space
    for o in out:
        band = sum(1 for m in small if o.x0 - 1 <= m[0] <= o.x1 + 1 and abs(m[1] - o.y) <= 0.18 * sp)
        o.rows = (band, dust * 0.36 * (o.x1 - o.x0) / sp)
        if band < OCT_CHANCE * o.rows[1]:
            continue  # the dust of this page puts as many marks in any row
        o.number = o.number or _eight(tall, o.x0, o.y, sp, reach=OCT_EIGHT_FAR_SS) or _eight_on_a_slur(ink, o, sp)
        p = staffs.pentagramas[o.staff]
        # with no "8" a line goes on from the system before, so it starts at the left of its pentagrama; a long row can have lost its start
        if o.number is None and o.x0 > p.x0 + OCT_START_SS * sp and o.x1 - o.x0 < OCT_LONG_SS * sp:
            continue
        o.x1, o.hook = _hook(ink, o, sp)
        o.octaves = 2 if o.number and _fifteen(ink, tall, o.number, sp) else 1
        kept.append(o)
    return kept


def _chains(small: list[tuple[float, float, float]], used: list[bool], gap: float, sp: float) -> list[list[tuple[float, float, float]]]:
    """Rows of small marks, left to right, each mark at most ``gap`` px right of the one before and at about its height; ``used`` marks are left out."""
    used = list(used)
    chains = []
    for i, m in enumerate(small):
        if used[i]:
            continue
        chain, last = [m], m
        j = i + 1
        while j < len(small) and small[j][0] - last[0] <= gap:
            q = small[j]
            if not used[j] and q[0] > last[0] and abs(q[1] - last[1]) <= 0.18 * sp:
                chain.append(q)
                used[j] = True
                last = q
            j += 1
        if len(chain) >= OCT_SHORT_MARKS:
            chains.append(chain)
    return chains


def _sure_eight(tall: list[tuple[int, int, int, int, int]], ink: np.ndarray, x: float, y: float, sp: float) -> tuple[float, float] | None:
    """The "8" of a row of long dashes: a tall shape with two holes left of the row, with no ink in the ``EIGHT_ALONE_SS`` to its left at its height."""
    for b in sorted((b for b in tall if b[4] >= 2), key=lambda b: -b[2]):
        if -1.0 * sp <= x - b[2] <= OCT_EIGHT_FAR_SS * sp and b[1] - 0.6 * sp <= y <= b[3] + 0.6 * sp and b[2] - b[0] <= 1.7 * sp:
            left = ink[b[1]:b[3], max(0, int(b[0] - EIGHT_ALONE_SS * sp)):max(0, b[0] - 2)]
            if left.size and float((left.sum(0) > 0).mean()) > EIGHT_ALONE_SHARE:
                return None
            return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    return None


def _fifteen(ink: np.ndarray, tall: list[tuple[int, int, int, int, int]], number: tuple[float, float], sp: float) -> bool:
    """A "15": the number has no hole, and a stroke of its height stands just left of it, the "1". An "8" has holes, and nothing beside it."""
    five = next((b for b in tall if b[0] <= number[0] <= b[2] and b[1] <= number[1] <= b[3]), None)
    if five is None or five[4]:
        return False
    x1, y0, y1 = five[0], five[1], five[3]
    cols = ink[y0:y1, max(0, int(x1 - 1.2 * sp)):x1].sum(0)
    return bool(len(cols)) and int(cols.max()) >= 0.6 * (y1 - y0)


def _rows_beside(small: list[tuple[float, float, float]], c: list, y: float, sp: float) -> float:
    """How many small marks stand in the rows just over and under a dotted line, on average: a page full of dust fills those as well as the row itself."""
    a, b = c[0][0], c[-1][0]
    n = sum(1 for m in small if a <= m[0] <= b and OCT_ROW_NEAR_SS * sp <= abs(m[1] - y) <= (OCT_ROW_NEAR_SS + 0.36) * sp)
    return n / 2


def _text_row(ink: np.ndarray, x0: float, x1: float, y: float, sp: float, share: float) -> bool:
    """A row of marks with taller ink around it is the dots of a line of text, or the feet of its letters: between the marks of a dotted
    line there is paper, with only the odd slur or stem. A short row has less to show, so it takes less ink (``share``) to reject it."""
    a, b = max(0, int(y - 1.0 * sp)), min(ink.shape[0], int(y + 0.2 * sp))
    cols = ink[a:b, max(0, int(x0)):int(x1) + 1].sum(0)
    return float((cols >= 0.5 * sp).mean()) > share


def _eight_on_a_slur(ink: np.ndarray, o: Octava, sp: float) -> tuple[float, float] | None:
    """An "8" that touches a slur is not a shape of its own: tall ink just left of the line, at its height."""
    a, b = max(0, int(o.y - 1.1 * sp)), min(ink.shape[0], int(o.y + 1.1 * sp))
    xa, xb = max(0, int(o.x0 - 2.4 * sp)), max(0, int(o.x0 - 0.1 * sp))
    tall = np.nonzero(ink[a:b, xa:xb].sum(0) >= 0.8 * sp)[0]
    return (float(xa + tall.mean()), o.y) if len(tall) >= 0.4 * sp else None


def _nearest_line(staffs: PageStaffs, y: float) -> tuple[int, int, float]:
    """Is y over (-1) or under (1) its pentagrama, which one, and how far. Between two pentagramas a line is over the lower one: of 17 lines
    on 240 pages nearer the pentagrama above, the 15 real ones all stood over the notes below them (seen by eye), and so did all 118 lines between two
    pentagramas of 136 real pages (plan 02b, phase 4). Only an 8vb printed with its hook up moves later (:func:`place_octavas`)."""
    ps = staffs.pentagramas
    k = int(np.argmin([min(abs(y - p.top), abs(y - p.bottom)) for p in ps]))
    p = ps[k]
    clear = 0.0 if p.top <= y <= p.bottom else min(abs(y - p.top), abs(y - p.bottom))
    if y > p.bottom and k + 1 < len(ps):
        k, p = k + 1, ps[k + 1]
    return (-1 if y < p.top else 1 if y > p.bottom else 0), k, clear


def _eight(tall: list[tuple[int, int, int, int, int]], x: float, y: float, sp: float, reach: float = 1.6) -> tuple[float, float] | None:
    """The tall ink at the left end of a dotted line. ``reach``: how far left, in staff spaces (a slur can hide the first dots)."""
    for b in sorted(tall, key=lambda b: -b[2]):
        if -1.0 * sp <= x - b[2] <= reach * sp and b[1] - 0.6 * sp <= y <= b[3] + 0.6 * sp and b[2] - b[0] <= 1.7 * sp:
            return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    return None


def _join_pieces(lines: list[Octava], sp: float) -> list[Octava]:
    """A slur, a stem or a gap in the print cuts a dotted line: pieces close together at about one height are one line."""
    out: list[Octava] = []
    for o in sorted(lines, key=lambda o: o.x0):
        for q in out:
            if q.staff == o.staff and abs(q.y - o.y) <= OCT_JOIN_DY_SS * sp and 0 <= o.x0 - q.x1 <= OCT_JOIN_SS * sp and o.number is None:
                q.x1 = o.x1
                break
        else:
            out.append(o)
    return out


def _hook(ink: np.ndarray, o: Octava, sp: float) -> tuple[float, bool]:
    """The small vertical stroke that ends a line, and where the line really ends: the last dots often touch it."""
    y0, y1 = max(0, int(o.y - 0.3 * sp)), min(ink.shape[0], int(o.y + 1.6 * sp))
    xa, xb = max(0, int(o.x1)), min(ink.shape[1], int(o.x1 + 1.6 * sp))
    cols = ink[y0:y1, xa:xb].sum(0)
    tall = np.nonzero(cols >= 0.5 * sp)[0]
    if len(tall):
        return float(xa + tall[-1]), True
    return o.x1, False


def lone_eights(marks: list[Mark], lines: list[Octava], ink: np.ndarray, staffs: PageStaffs) -> list[Octava]:
    """An "8" over one chord has no dotted row: the number of the network and the small stroke beside it, the printed end of the extent, are the whole line (dev9-00154, 00155, 00216, 00233)."""
    sp = staffs.space
    out = []
    for m in marks:
        if m.cls != "ottava_number" or any(o.number and abs(o.number[0] - m.x) <= OCT_EIGHT_FAR_SS * sp for o in lines):
            continue
        side, k, clear = _nearest_line(staffs, m.y)
        if clear < OCT_CLEAR_SS * sp:
            continue
        y0 = max(0, int(m.y - 1.0 * sp))
        cols = ink[y0:int(m.y + 1.0 * sp), max(0, int(m.x + LONE_HOOK_SS[0] * sp)):int(m.x + LONE_HOOK_SS[1] * sp)]
        tall = np.nonzero(cols.sum(0) >= 0.8 * sp)[0]
        if len(tall) and not _a_shape_with_no_holes(ink, m.x, m.y, sp):
            out.append(Octava(m.x, m.x + (LONE_HOOK_SS[0] + float(tall[-1]) / sp) * sp, m.y, k, side < 0, (m.x, m.y), True))
    return out


def _a_shape_with_no_holes(ink: np.ndarray, x: float, y: float, sp: float) -> bool:
    """An "8" closes two holes, and the "s" that passes for one closes none: "sf", "cresc.", "sost." and "stretto", with the stroke of the next letter for the end of the line, were all the lone
    eights of the real pages (Sonatas p. 23, Polonaises p. 86). A blot can close a speck of paper in an "s" (0.02 square staff spaces); the larger hole of a real "8" has 0.08 and more."""
    a, b = max(0, int(y - 1.2 * sp)), max(0, int(x - 1.2 * sp))
    crop = ink[a:int(y + 1.2 * sp), b:int(x + 1.2 * sp)]
    lab, box = _labels(crop)
    near = lab[max(0, int(y - 0.5 * sp) - a):int(y + 0.5 * sp) - a, max(0, int(x - 0.5 * sp) - b):int(x + 0.5 * sp) - b]
    parts = np.unique(near[near > 0]).tolist()
    for i in parts:
        u, v, w, h = box[i - 1].tolist()
        paper, n = ndimage.label(np.pad(lab[v:v + h, u:u + w] != i, 1, constant_values=True))
        if n > 1 and np.sort(np.bincount(paper.ravel())[1:])[-2] >= EIGHT_HOLE_SS2 * sp * sp:  # all the paper around the shape is one part, the largest: the others are its holes
            return False
    return bool(parts)


def _staff_of(staffs: PageStaffs, x: float, y: float, near: int) -> int:
    """The pentagrama of a head. Between two pentagramas distance can mislead: the ledger lines say which one the head counts from
    (P005: a head nearer the upper pentagrama, on the ledger lines of the lower one)."""
    p = staffs.pentagramas[near]
    if p.top <= y <= p.bottom:
        return near
    side = -1 if y < p.top else 1
    other = near + side
    if not 0 <= other < len(staffs.pentagramas):
        return near
    q = staffs.pentagramas[other]
    if not (min(p.bottom, q.bottom) <= y <= max(p.top, q.top)) or x < q.x0 or x > q.x1:
        return near
    space = staffs.space  # staff spaces of the page

    def reach(k: int, s: int) -> float:
        """How close the last ledger line of pentagrama k comes to the head, from its side."""
        n = staffs.stack(k, x, s)
        if not n:
            return np.inf
        return min((abs(g.y - y) for g in staffs.ledgers if g.staff == k and g.number * s > 0  # any line of the stack: in a run, the higher lines of the next head reach this x
                    and g.x0 - 0.5 * staffs.pentagramas[k].space <= x <= g.x1 + 0.5 * staffs.pentagramas[k].space), default=np.inf)

    return other if reach(other, -side) < min(reach(near, side), 1.1 * space) else near


def ledgers_needed(step: int) -> tuple[int, int]:
    """The side of a head (-1 above its pentagrama, 1 below, 0 on it) and how many ledger lines stand between it and the pentagrama."""
    if step < 0:
        return -1, (-step) // 2
    if step > 8:
        return 1, (step - 8) // 2
    return 0, 0


def ledgers_in_ink(staffs: PageStaffs, lines: np.ndarray, h: Head, side: int, n: int) -> int:
    """How many of the ``n`` places of ledger lines from the pentagrama hold a stroke across the head's column, in order, in the ink of the page without
    staff lines (the test of :func:`_loose` for the first place, at every place). It reads strokes the search of ledger lines left out."""
    p = staffs.pentagramas[h.staff]
    s = staffs.space
    y0 = float(p.y(0 if side < 0 else 4, h.x))
    x0, x1 = max(0, int(h.x - LEDGER_REACH_SS * s)), int(h.x + LEDGER_REACH_SS * s)
    k = 0
    for i in range(1, n + 1):
        y = y0 + side * i * s
        a, b = max(0, int(y - LEDGER_HALF_SS * s)), int(y + LEDGER_HALF_SS * s) + 1
        if b <= 0 or a >= lines.shape[0] or float(lines[a:b, x0:x1].any(0).mean()) < LEDGER_SHARE:
            break
        k += 1
    return k


def heads_in_text(heads: list[Head], staffs: PageStaffs, text: np.ndarray) -> int:
    """No note head stands inside a word (plan 02b, phase 5c). A head beyond its pentagrama that its ledger lines do not prove (neither the search of
    ledger lines nor the ink shows every line between it and the pentagrama) is looked at by the text detector (``omr.textboxes``) in a window around
    it; when it lies in a box whose ink the network paints as text for ``TEXT_SHARE`` or more, it is a letter, not a note. A real head far from its
    pentagrama shows its ledger lines, so it is never looked at; a real head in a word's box near its pentagrama (a head under "ff", a fingering digit
    beside a head) is proven the same way. On 136 real pages 14 heads are not proven, 3 of them letters: the "o" of "poco rall." (Mazurkas p. 22), the
    "a" of "accel." (Polonaises p. 26), the note of a metronome mark (Nocturnes p. 26). Returns the number of heads it removes."""
    if staffs.no_lines is None:
        return 0
    lines = staffs.no_lines < 128
    open_ = []
    for h in heads:
        if h.loose or h.staff < 0:
            continue
        side, n = ledgers_needed(h.step)
        if n and staffs.stack(h.staff, h.x, side) < n and ledgers_in_ink(staffs, lines, h, side, n) < n:
            open_.append(h)
    if not open_:
        return 0
    net = textboxes.detector()
    if net is None:
        return 0
    s = staffs.space
    hh, ww = lines.shape
    gone = 0
    for h in open_:
        x0, y0 = max(0, int(h.x - TEXT_WINDOW_SS[0] * s)), max(0, int(h.y - TEXT_WINDOW_SS[1] * s))
        x1, y1 = min(ww, int(h.x + TEXT_WINDOW_SS[0] * s)), min(hh, int(h.y + TEXT_WINDOW_SS[1] * s))
        for b in textboxes.boxes(net, staffs.no_lines[y0:y1, x0:x1]):
            box = (b[0] + x0, b[1] + y0, b[2] + x0, b[3] + y0)
            if box[0] <= h.x <= box[2] and box[1] <= h.y <= box[3] and textboxes.text_share(text, lines, box) >= TEXT_SHARE:
                h.loose = h.text = True
                gone += 1
                break
    return gone


def _loose(staffs: PageStaffs, lines: np.ndarray, h: Head) -> bool:
    """A head past the first ledger line, with no ledger line found and no line beside it where the first one must be."""
    side = -1 if h.step < 4 else 1
    if (h.step + 2 < 0 if side < 0 else h.step - 10 > 0) is False or staffs.stack(h.staff, h.x, side):
        return False
    p = staffs.pentagramas[h.staff]
    s = staffs.space
    y = float(p.y(0 if side < 0 else 4, h.x)) + side * s
    y0, y1 = int(y - 0.25 * s), int(y + 0.25 * s) + 1
    x0, x1 = max(0, int(h.x - 1.1 * s)), int(h.x + 1.1 * s)
    return float(lines[max(0, y0):y1, x0:x1].any(0).mean()) < 0.6


def read_symbols(maps: symnet.Maps, staffs: PageStaffs, ink: np.ndarray, floors: dict[str, float] | None = None) -> PageSymbols:
    """``maps``: :func:`omr.symnet.detect`; ``ink``: bool, the page without lines."""
    floors = {**FLOOR, **(floors or {})}
    space = staffs.space
    heads, marks = [], []
    staff_y = np.array([(p.top + p.bottom) / 2 for p in staffs.pentagramas])

    def near(y):
        return int(np.argmin(np.abs(staff_y - y))) if len(staff_y) else -1

    for c, rows in maps.peaks.items():
        for x, y, s in rows[rows[:, 2] >= floors.get(c, floors["default"])]:
            k = near(y)
            if c.startswith("head"):
                _, kind, *small = c.split("_")
                k = _staff_of(staffs, float(x), float(y), k) if k >= 0 else k
                heads.append(Head(float(x), float(y), kind, bool(small), float(s), k,
                                  staffs.head_step(k, float(x), float(y)) if k >= 0 else 0))
            else:
                marks.append(Mark(c, float(x), float(y), float(s), k))
    marks = one_sign_per_peak(marks, space)
    check_signs(marks, ink, space)
    clefs_in_ink(marks, heads, ink, staffs)
    signs_under_the_floor(maps.peaks, marks, heads, staffs, floors.get("acc_flat", floors["default"]))
    signs_in_the_ink(marks, heads, staffs)
    for x, y, s in maps.peaks.get("head_black_small", np.zeros((0, 3))):  # under the floor: the network hardly sees a small half head, so the ink speaks for it
        if s < floors.get("head_black_small", floors["default"]) and _hollow(ink, x, y, space):
            k = near(y)
            k = _staff_of(staffs, float(x), float(y), k) if k >= 0 else k
            heads.append(Head(float(x), float(y), "black", True, float(s), k, staffs.head_step(k, float(x), float(y)) if k >= 0 else 0))
    small_wholes(heads, maps.mask("head"), staffs)
    if staffs.no_lines is not None:
        lines = staffs.no_lines < 128
        for h in heads:
            h.loose = h.staff >= 0 and _loose(staffs, lines, h)
    measure_sizes(heads, maps.mask("head"), space)
    unsure_sizes(heads, space)
    beam_mask = beam_ink(maps, ink, space)
    stem_mask = stems_in_bars(maps.mask("stem"), maps.mask("barline"), staffs, space)
    stems = stems_of(stem_mask, space)
    extra = None
    marked = maps.mask("beam") & ink
    if staffs.no_lines is not None:
        extra = beams_on_ledgers(heads, stems, staffs, space, beam_mask)
        beam_mask = beam_mask | extra
        marked = marked | extra
    stems = reach_beams(heads, stems, stem_mask, beam_mask, ink, space)
    stems = stems_in_pieces(heads, stems, beam_mask, space, marked, maps.mask("flag") & ink)
    spurs_on_beams(stems, beam_mask, ink, space)
    beams = beams_of(beam_mask, space)
    heads_under_the_floor(maps.peaks, heads, stems, ink, maps.mask("beam"), staffs, maps.mask("head"), floors.get("head_black", floors["default"]))
    found: dict = {}
    thick = link(heads, stems, beam_mask, space, found)
    small_halves(heads, stems, ink, staffs, space)
    stubs = beam_stubs(heads, stems, beam_mask, staffs.no_lines < 128 if staffs.no_lines is not None else ink, space, thick, found.get("gap"))
    beam_mask = beam_mask | stubs
    extra = stubs if extra is None else extra | stubs
    worn_stems(heads, stems, beam_mask, ink, space, thick, found.get("gap"))
    for h in heads:  # a stem that reaches a beam proves a note: a ledger line hidden under its head can take the whole stack with it (P058: E6 and G6, scored 0.92 and 0.95). Ink on the beam itself is its end, not a head (Variations p. 55)
        h.loose = h.loose and (bool(beam_mask[int(h.y), int(h.x)]) or not any(max(stems[k].levels) for k in h.stems))
    for h in heads:  # the stem of a chord proves its far head, which belongs to the pentagrama of the others: its ledger lines can be gone with the line removal (Preludes p. 50, dev9-00231)
        mates = [heads[i] for k in h.stems for i in stems[k].heads if not heads[i].loose]
        if h.loose and h.kind != "black" and mates:
            h.staff, h.loose = mates[0].staff, False
            h.step = staffs.head_step(h.staff, h.x, h.y)
    heads_in_text(heads, staffs, maps.mask("text"))
    link_flags(stems, marks, space)
    check_flags(heads, stems, ink, staffs, space)
    flags_in_ink(heads, stems, marks, ink, space, staffs)
    flags_under_the_floor(maps.peaks, heads, stems, ink, staffs, space, floors.get("flag_1", floors["default"]))
    flags_at_far_end(heads, stems, marks, ink, space, staffs)
    fourth_flag(heads, stems, ink, space)
    strokes_of_signs(heads, stems, marks, space)
    _one_stem_per_head(heads, stems)
    lab, objs = _components(maps.mask("barline"))
    bars = [(float(sl[1].start + sl[1].stop) / 2, float(sl[0].start), float(sl[0].stop)) for sl in objs
            if sl is not None and sl[0].stop - sl[0].start >= 3 * space]
    octavas = octavas_of(ink, staffs)
    octavas += lone_eights(marks, octavas, ink, staffs)
    place_octavas(octavas, heads, staffs, ink)
    from aitu_backend.omr import trills

    signs = trills.find(maps, staffs, marks)  # after every other symbol: the accidentals above a sign come from ``marks``
    return PageSymbols(heads, stems, beams, marks, sorted(bars), octavas, thick, extra, beam_mask, found.get("gap"), signs)
