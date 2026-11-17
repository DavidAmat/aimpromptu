"""Plan 02b, phase 2 (figure values): one test per rule, named after the page that showed the fault.

* ``symbols._count`` and ``symbols._measured_gap``: n beams merged in one run of dark print are counted with the white between two beams measured on the page
  (P016, Impromptus p. 23);
* ``symbols._count(big=True)``: a run thinner than half a beam beside a stem of big print is a pentagrama line, not a beam (Impromptus p. 23);
* ``assembly._System._tip_levels``: ink beyond the outer edge of the group's outermost beam at a stem tip is no beam (P017: the hook of a bracket; dev9: the foot
  of a tuplet digit);
* ``assembly._System._free_sides(inner=True)``: where the line of the beam is known, a digit beyond the tip does not cancel the short beam under it
  (Polonaises p. 105);
* ``symbols.worn_stems``: a head close under a beam with a stem worn to nothing hangs from that beam (P064), and a head far from it does not (Etudes p. 56);
* ``symbols.flags_under_the_floor``: a flag the network sees under its floor counts when the ink shows its root along the stem (P041);
* ``rhythm._place_line``: a vertical line placed by a rest alone does not move the short note of a dotted pair (P003).
"""

from fractions import Fraction as F
from types import SimpleNamespace

import numpy as np

from aitu_backend.omr import assembly, rhythm, symbols
from aitu_backend.omr.staffs import PageStaffs
from aitu_backend.omr.symbols import Head, Mark, Stem

SP = 20.0


# ------------------------------------------------------------------ the white between two beams, measured on the page


def test_p016_three_beams_merged_in_one_run_of_dark_print_count_three():
    """Impromptus p. 23 (P016): one beam measures 14 px and the next one starts 15 px further, so three beams merged by the ink stand 42 px tall. With the
    quarter of a staff space of white that the count assumed, 42 px rounded to two beams, and the first fusa of each sloped group became a semicorchea."""
    run = [(10, 52)]
    assert symbols._count(run, 14.0, SP, 1.0) == 3
    assert symbols._count(run, 14.0, SP) == 2  # the old count, with no measured white


def test_p016_two_beams_merged_stay_two_and_one_beam_stays_one():
    assert symbols._count([(0, 29)], 14.0, SP, 1.0) == 2
    assert symbols._count([(0, 14)], 14.0, SP, 1.0) == 1
    assert symbols._count([(0, 20)], 14.0, SP, 1.0) == 1  # a beam thickened by its slope or a speck stays one beam


def test_impromptus_p23_the_white_between_beams_comes_from_beams_that_show_apart():
    pairs = [[(10, 24), (25, 39)]] * symbols.BEAM_GAP_PAIRS
    assert symbols._measured_gap(pairs, 14.0, SP) == 1.0
    clean = [[(10, 22), (27, 39)]] * symbols.BEAM_GAP_PAIRS  # clean print: 12 px of beam, 5 of white
    assert symbols._measured_gap(clean, 12.0, SP) == 5.0


def test_impromptus_p23_too_few_pairs_say_nothing_and_a_tall_run_is_no_pair():
    assert symbols._measured_gap([[(10, 24), (25, 39)]] * (symbols.BEAM_GAP_PAIRS - 1), 14.0, SP) is None
    assert symbols._measured_gap([[(10, 52), (53, 67)]] * symbols.BEAM_GAP_PAIRS, 14.0, SP) is None  # a merged run is not one beam


def test_impromptus_p23_the_measured_white_stays_between_dark_and_clean_print():
    wide = [[(0, 12), (30, 42)]] * symbols.BEAM_GAP_PAIRS
    assert symbols._measured_gap(wide, 12.0, SP) == symbols.BEAM_GAP_SS[1] * SP


# ------------------------------------------------------------------ a pentagrama line inside the beams


def test_impromptus_p23_a_pentagrama_line_under_three_beams_is_no_fourth_beam():
    """The last stem of a group of fusas: three beams (13-26, 28-56) and, 6 px tall, the pentagrama line under them, which the mask takes in."""
    runs = [(13, 26), (28, 42), (43, 56), (62, 68)]
    assert symbols._count(runs, 14.0, SP, 1.0, big=True) == 3
    assert symbols._count(runs, 14.0, SP, 1.0) == 4  # without the rule (and for small print, whose beams are thin)


def test_impromptus_p23_a_thin_beam_of_its_page_stays_a_beam():
    assert symbols._count([(0, 8)], 14.0, SP, 1.0, big=True) == 1  # more than half a beam


# ------------------------------------------------------------------ ink outside the outermost beam


def _p017(hook: bool = True, stub: bool = False, digit: bool = False):
    """P017, the quintuplet of the left hand, stems up to two beams: three stems 60 px apart. The hook of the bracket of the 5 touches the tip of the first
    stem from above, 2 px over the first beam; ``stub``: a short third beam inside the two, under them, on the right of the first stem; ``digit``: the foot
    of a tuplet digit merged with the first beam at the middle stem, 10 px over it (the triplets of dev9)."""
    m = np.zeros((600, 400), bool)
    xs = (100.0, 160.0, 220.0)
    m[209:223, 100:221] = True  # beam 1
    m[224:238, 100:221] = True  # beam 2
    if hook:
        m[194:206, 100:140] = True  # the hook and the start of the bracket, which the network marks as beam
    if stub:
        m[239:253, 100:120] = True
    if digit:
        m[199:209, 150:171] = True
    tops = (194.0 if hook else 209.0, 199.0 if digit else 209.0, 209.0)
    stems = [Stem(x, t, 300.0, heads=[i], up=True) for i, (x, t) in enumerate(zip(xs, tops))]
    for st in stems:
        st.levels = tuple(symbols._count(symbols._runs_at_tip(m, st, side, SP, (0.3, 0.5)), 14.0, SP) for side in (-1, 1))
    sym = SimpleNamespace(stems=stems, beam_thick=14.0, beam_gap=1.0)
    sysm = SimpleNamespace(sym=sym, sp=SP, beam_mask=m, _beam_line=lambda n, beside, end: assembly._System._beam_line(sysm, n, beside, end))
    nodes = [(0, True), (1, True), (2, True)]
    beside = {nodes[0]: {1: nodes[1]}, nodes[1]: {-1: nodes[0], 1: nodes[2]}, nodes[2]: {-1: nodes[1]}}
    end = {n: 216.0 for n in nodes}
    end[nodes[0]] = 200.0 if hook else 216.0  # the outermost band at the first stem is the hook
    return sysm, nodes, beside, end


def test_p017_the_hook_of_a_bracket_at_the_tip_is_no_beam():
    sysm, nodes, beside, end = _p017()
    assert sysm.sym.stems[0].levels[1] == 3  # what the stem tip shows: the hook and two beams
    assert assembly._System._tip_levels(sysm, 0, nodes[0], (-1, 1), (-1, 1), beside, end) == 2


def test_p017_a_short_beam_inside_the_beams_stays():
    sysm, nodes, beside, end = _p017(hook=False, stub=True)
    assert assembly._System._tip_levels(sysm, 0, nodes[0], (-1, 1), (-1, 1), beside, end) == 3


def test_dev9_the_foot_of_a_digit_merged_with_the_beam_is_no_beam():
    """The middle stem of a triplet: the digit 3 over it touches the first beam, and the two print as one run. The line of the beam comes from the stems before
    and after it."""
    sysm, nodes, beside, end = _p017(hook=False, digit=True)
    assert sysm.sym.stems[1].levels[1] == 3
    assert assembly._System._tip_levels(sysm, 1, nodes[1], (), (-1, 1), beside, end) == 2


def test_p017_with_one_stem_beside_it_the_old_digit_rule_decides():
    sysm, nodes, beside, end = _p017()
    beside[nodes[1]] = {-1: nodes[0]}  # a group of two stems: the line of the beam is not known
    assert assembly._System._tip_levels(sysm, 0, nodes[0], (-1, 1), (-1, 1), beside, end) == 3
    assert assembly._System._tip_levels(sysm, 0, nodes[0], (-1,), (-1, 1), beside, end) == 0  # a digit near the tip: the side it stands on does not count


def test_dev9_00198_a_stem_from_the_other_side_of_the_beam_gives_no_line():
    """A beam with stems up and stems down: a stem down ends on the lower edge of the beams, so its end is no point of the line of the upper edge."""
    sysm, nodes, beside, end = _p017(hook=False, stub=True)
    sysm.sym.stems[1].up = False
    nodes2 = [nodes[0], (1, False), nodes[2]]
    beside = {nodes2[0]: {1: nodes2[1]}, nodes2[1]: {-1: nodes2[0], 1: nodes2[2]}, nodes2[2]: {-1: nodes2[1]}}
    end = {n: 216.0 for n in nodes2}
    end[nodes2[1]] = 231.0
    assert assembly._System._beam_line(sysm, nodes2[0], beside, end) is None


# ------------------------------------------------------------------ a digit beyond the tip


def _digit(y: float):
    st = Stem(100.0, 200.0, 290.0, heads=[0], up=True)
    sysm = SimpleNamespace(sym=SimpleNamespace(stems=[st]), sp=SP, marks=[Mark("tuplet_number", 85.0, y, 0.7)])
    return sysm


def test_polonaises_p105_a_fingering_over_the_beam_leaves_the_short_beam_under_it():
    """A fingering 4 over the beam, read as a tuplet number, 1.5 staff spaces left and 1.5 over the tip: the short beam on the left of the stem stands under
    the beam, out of the digit's reach."""
    assert assembly._System._free_sides(_digit(200.0 - 0.9 * SP), 0, True, inner=True) == (-1, 1)
    assert assembly._System._free_sides(_digit(200.0 - 0.9 * SP), 0, True) == (1,)  # where the line of the beam is not known, the old rule


def test_p023_a_digit_on_the_heads_side_still_cancels_the_short_beam_of_its_side():
    assert assembly._System._free_sides(_digit(200.0 + 0.8 * SP), 0, True, inner=True) == (1,)


# ------------------------------------------------------------------ a worn stem


def _p064(specks: bool = True, beam: bool = True):
    """The three decoration semicorcheas of P064, stems up to two small beams (as measured: heads at x 459, 482, 503; stems at 466 and 508; beams 1018 to 1040).
    The stem of the middle head is worn to a few specks."""
    ink = np.zeros((1200, 700), bool)
    mask = np.zeros((1200, 700), bool)
    if beam:
        for y in (1020, 1032):
            mask[y:y + 7, 466:509] = True
            ink[y:y + 7, 466:509] = True
    ink[1018:1082, 466] = ink[1018:1062, 508] = True
    if specks:
        ink[1045:1048, 491] = ink[1053:1056, 491] = True  # 6 of the 30 px of its way
    heads = [Head(459.0, 1080.0, "black", True, 0.8, 0, 0, stems=[0]), Head(482.0, 1069.0, "black", True, 0.8, 0, 0), Head(503.0, 1060.0, "black", True, 0.8, 0, 0, stems=[1])]
    stems = [Stem(466.0, 1020.0, 1082.0, heads=[0], levels=(0, 2), up=True, small=True), Stem(508.0, 1018.0, 1062.0, heads=[2], levels=(2, 0), up=True, small=True)]
    return heads, stems, mask, ink


def test_p064_a_head_under_the_beam_with_a_worn_stem_hangs_from_the_beam():
    heads, stems, mask, ink = _p064()
    symbols.worn_stems(heads, stems, mask, ink, SP, 13.0)
    assert heads[1].stems == [2] and stems[2].up and stems[2].heads == [1] and max(stems[2].levels) == 2


def test_p064_a_short_way_can_be_worn_to_nothing():
    heads, stems, mask, ink = _p064(specks=False)  # 0.65 staff spaces of white between the beams and the head, as printed
    symbols.worn_stems(heads, stems, mask, ink, SP, 13.0)
    assert heads[1].stems == [2]


def test_etudes_p56_a_head_far_from_the_beam_with_a_stroke_beside_it_stays_alone():
    """A head over three staff spaces from the beam, with a slanted stroke on the way that joins it to a chord: a long stem does not wear away to nothing."""
    heads, stems, mask, ink = _p064()
    heads[1].y = 1069.0 + 2 * SP
    ink[1040:1100, 491] = True
    symbols.worn_stems(heads, stems, mask, ink, SP, 13.0)
    assert heads[1].stems == [] and len(stems) == 2


def test_p064_a_big_head_under_a_beam_of_small_notes_stays_alone():
    heads, stems, mask, ink = _p064()
    heads[1].small = False
    symbols.worn_stems(heads, stems, mask, ink, SP, 13.0)
    assert heads[1].stems == []


def test_p064_a_head_in_the_beams_is_no_head_under_them():
    heads, stems, mask, ink = _p064()
    heads[1].y = 1030.0  # in the beams: the end of a beam, not a head that hangs from it
    symbols.worn_stems(heads, stems, mask, ink, SP, 13.0)
    assert heads[1].stems == []


# ------------------------------------------------------------------ a flag under the floor


def _p041(root: bool = True, score: float = 0.23):
    """P041: the corchea Bb4, stem up from 2940 to 2864 at x 750; its narrow flag runs down along the stem into the flat of the next note."""
    ink = np.zeros((3100, 900), bool)
    ink[2864:2940, 749:752] = True
    if root:
        ink[2866:2892, 752:756] = True  # the root of the flag, along the stem from its tip
        ink[2882:2922, 758:762] = True
    heads = [Head(738.0, 2940.0, "black", False, 0.9, 0, 0, stems=[0])]
    stems = [Stem(750.5, 2864.0, 2940.0, heads=[0], up=True)]
    peaks = {"flag_1": np.array([[756.6, 2891.2, score]]), "flag_2": np.zeros((0, 3))}
    staffs = PageStaffs((3100, 900), SP, 2.0)
    return peaks, heads, stems, ink, staffs


def test_p041_a_flag_under_the_floor_with_its_root_in_the_ink_counts():
    peaks, heads, stems, ink, staffs = _p041()
    symbols.flags_under_the_floor(peaks, heads, stems, ink, staffs, SP, 0.3)
    assert stems[0].flags == 1


def test_p041_with_no_root_in_the_ink_the_weak_peak_is_no_flag():
    peaks, heads, stems, ink, staffs = _p041(root=False)
    symbols.flags_under_the_floor(peaks, heads, stems, ink, staffs, SP, 0.3)
    assert stems[0].flags == 0


def test_p041_a_peak_under_the_low_floor_is_no_flag_and_a_beamed_stem_takes_none():
    peaks, heads, stems, ink, staffs = _p041(score=0.1)
    symbols.flags_under_the_floor(peaks, heads, stems, ink, staffs, SP, 0.3)
    assert stems[0].flags == 0
    peaks, heads, stems, ink, staffs = _p041()
    stems[0].levels = (0, 1)
    symbols.flags_under_the_floor(peaks, heads, stems, ink, staffs, SP, 0.3)
    assert stems[0].flags == 0


# ------------------------------------------------------------------ a rest of the other hand


def _p003(soft: bool = True, dots: int = 1, pin=F(1, 2)):
    """Ballades p. 30 (P003), the right hand of bar 19: a dotted corchea chord at 0, the semicorchea Bb4 on its beam, a corchea at 1 negra. The left hand,
    placed first, has a corchea rest at 1/2 on the vertical line of the Bb4 (7 px apart in the print)."""
    def chord(x, length, dots_=0, beam=1):
        return SimpleNamespace(x=x, rest=False, beam=beam, dots=dots_, length=F(length), tuplet=None, time=None, run=False)
    dotted, b4, nxt = chord(1617, F(3, 4) if dots else F(1, 2), dots), chord(1691, F(1, 4)), chord(1743, F(1, 2))
    st = [[dotted], [b4], [nxt]]
    cols = {id(dotted): 0, id(b4): 1, id(nxt): 2}
    placed = {0: F(0), 1: pin, 2: F(1), rhythm.END: F(3)}
    xs = {0: 1617.0, 1: 1684.0, 2: 1743.0, rhythm.END: 2000.0}
    rhythm._place_line(st, cols, placed, xs, {}, set(), SP, {1} if soft else set())
    return dotted, b4, nxt


def test_p003_a_rest_of_the_other_hand_does_not_move_the_short_note_of_a_dotted_pair():
    dotted, b4, nxt = _p003()
    assert (dotted.time, b4.time, nxt.time) == (0, F(3, 4), 1)


def test_p003_a_note_on_the_vertical_line_of_another_note_takes_its_time():
    dotted, b4, nxt = _p003(soft=False)  # the vertical line placed by a note: what is printed together sounds together
    assert b4.time == F(1, 2)


def test_test7_with_no_dotted_pair_the_rest_still_places_the_note():
    """A corchea with no dot before the semicorchea, and the rest at 1/4: with no dotted pair, the rest keeps its vertical line, as before (the triplets of
    test7, whose factor is not known yet when the line is placed, need it)."""
    dotted, b4, nxt = _p003(dots=0, pin=F(1, 4))
    assert b4.time == F(1, 4)
