"""Plan 02b, phase 5: ties. One test per rule, named after the passage that showed the fault (experiments/02b-E05-ties/log.md). Each rule is checked in
both directions: the case it must change, and a case it must leave alone."""

from collections import Counter
from fractions import Fraction as F

import numpy as np

from aitu_backend.omr import rhythm
from aitu_backend.omr.assembly import Chord, _strands
from test_omr_assembly import CLEFS, W, head, page, sign


def curve_between(curve, x0, y0, x1, y1, rise, thick=3):
    """A curve from (x0, y0) to (x1, y1) whose middle stands ``rise`` pixels above the line between its ends (below when negative)."""
    for x in range(x0, x1 + 1):
        f = (x - x0) / (x1 - x0)
        y = int(round(y0 + f * (y1 - y0) - rise * 4 * f * (1 - f)))
        curve[y - thick // 2:y + thick // 2 + 1, x] = True


def two_notes(first, second, signs, rise):
    """Two heads of the right hand, ``first`` and ``second`` as (x, step), stems down, and a curve under them from one to the other."""
    a, b = head(first[0], 0, first[1]), head(second[0], 0, second[1])
    curve = np.zeros((600, W), bool)
    curve_between(curve, int(a.x) + 6, int(a.y) + 14, int(b.x) - 6, int(b.y) + 14, -rise)
    stems = [(a.x - 10, a.y, a.y + 70, [0], False), (b.x - 10, b.y, b.y + 70, [1], False)]
    r, _, _ = page([a, b], stems, CLEFS + list(signs), curve=curve)
    return r


# ------------------------------------------------------------------ P009: a tie between two names of one key


def test_p009_a_curve_from_bb4_to_a_sharp_4_is_a_tie_the_same_key_under_another_name():
    r = two_notes((300, 4), (400, 5), [sign("acc_flat", 285, 0, 4), sign("acc_sharp", 385, 0, 5)], 8)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1
    assert r.ties[0].midi == r.sheet.notes[0].midi == 70


def test_p009_a_curve_from_bb4_to_a4_is_a_slur_two_keys():
    r = two_notes((300, 4), (400, 5), [sign("acc_flat", 285, 0, 4)], 8)
    assert len(r.sheet.notes) == 2 and not r.ties


def test_p009_a_curve_from_b4_to_a_sharp_4_is_a_slur_two_keys():
    r = two_notes((300, 4), (400, 5), [sign("acc_sharp", 385, 0, 5)], 8)
    assert len(r.sheet.notes) == 2 and not r.ties


def test_p009_a_tie_on_one_step_still_wins_over_a_head_one_step_away():
    """Bb4, then A#4 and Bb4 at one place: the curve ties the Bb4 of the same step."""
    a, b, c = head(300, 0, 4), head(400, 0, 5), head(400, 0, 4)
    curve = np.zeros((600, W), bool)
    curve_between(curve, int(a.x) + 6, int(a.y) + 14, int(c.x) - 6, int(c.y) + 14, -8)
    stems = [(a.x - 10, a.y, a.y + 70, [0], False), (b.x - 10, c.y, b.y + 70, [1, 2], False)]
    marks = [sign("acc_flat", 285, 0, 4), sign("acc_sharp", 380, 0, 5)]
    r, _, _ = page([a, b, c], stems, CLEFS + marks, curve=curve)
    assert len(r.ties) == 1 and r.ties[0].at[1] == c.y


# ------------------------------------------------------------------ P009: the ends of a blob of curve ink


def blob() -> np.ndarray:
    """An arc with a burr under each end (where a mark of a pentagrama line touches it), and a piece of a line that touches its middle and leaves it."""
    m = np.zeros((40, 120), bool)
    for x in range(120):
        y = int(round(20 - 8 * (1 - ((x - 60) / 60) ** 2)))
        m[y:y + 3, x] = True
    m[24:26, 0:3] = True
    m[22:26, 3] = True
    m[24:26, 117:120] = True
    m[22:26, 116] = True
    m[20:23, 30:60] = True
    m[8:13, 80:82] = True  # a burr that leaves the top of the arc and ends
    m[8:10, 82:85] = True
    return m


def test_p009_the_first_and_last_columns_of_a_blob_are_ends_of_an_arc_even_with_burrs():
    got = {(a, b) for a, b, *_ in _strands(blob(), 10)}
    assert (0, 120) in got


def test_p009_a_branch_shorter_than_a_stub_is_still_no_arc_of_its_own():
    """The burrs stay burrs: no arc ends at the burr on the top of the arc, and the piece of the line is still its own strand."""
    got = {(a, b) for a, b, *_ in _strands(blob(), 10)}
    assert (30, 60) in got and {b for _, b in got} <= {60, 120}


# ------------------------------------------------------------------ P004: a hollow head keeps the figure of its head


def test_p004_a_blanca_keeps_its_figure_when_a_rule_of_time_tries_its_stem():
    """Ballades p. 31, bar 45: the fingering 5 at the stem tip of a dotted blanca is read as two flags. The bar does not add up, so ``_repair_levels``
    tries the stem without them and restores them: the blanca must stay a blanca (its length 3 negras), never a dotted semicorchea."""
    c = Chord([0], 2, 100.0, stem=0, up=False, level=2, figure=2, hollow=2, dots=1, bare=True)
    rhythm._repair_levels([[c]], F(2), Counter())
    assert (c.figure, c.length) == (2, F(3))


def test_p004_a_black_head_with_a_mark_taken_for_a_flag_is_still_repaired():
    """The rule is for hollow heads only: a corchea whose flag is a digit becomes a negra when the bar needs it."""
    a = Chord([0], 2, 100.0, stem=0, up=False, level=1, figure=8, bare=True)
    b = Chord([1], 2, 200.0, stem=1, up=False, figure=4)
    rhythm._repair_levels([[a], [b]], F(2), Counter())
    assert a.figure == 4


def test_p004_a_hollow_head_read_from_the_page_carries_the_figure_of_its_head():
    """``figures`` gives a blanca its hollow figure, so any later level keeps it; a redonda the same."""
    a = head(300, 0, 4, kind="half")
    r, _, _ = page([a], [(a.x - 10, a.y, a.y + 70, [0], False)], CLEFS)
    assert [n.figure for n in r.sheet.notes] == [2]
    c = Chord([0], 1, 100.0, figure=1, hollow=1)
    c.set_level(3)
    assert c.figure == 1


# ------------------------------------------------------------------ P003: a slur that starts after the dot of a head is no rest of a tie


def dotted_pair(slur_from: int):
    """A4, then a dotted A4, stems up, and a short flat arc over them that shows only its top (its ends lost under the heads), and a curve at the same
    height from x ``slur_from`` to the right, with no head at its end."""
    from aitu_backend.omr.symbols import Mark

    a, b = head(300, 0, 5), head(400, 0, 5)
    curve = np.zeros((600, W), bool)
    y = int(a.y) - 16
    curve[y - 1:y + 2, int(a.x) + 14:int(b.x) - 14] = True
    curve[y - 1:y + 2, slur_from:600] = True
    dot = Mark("dot", b.x + 20, b.y, 0.9, 0)
    r, _, _ = page([a, b], [(a.x + 10, 40, a.y, [0], True), (b.x + 10, 40, b.y, [1], True)], CLEFS + [dot], curve=curve)
    return r


def test_p003_a_slur_that_starts_after_the_dot_of_the_second_head_leaves_the_short_tie_a_tie():
    r = dotted_pair(431)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1


def test_p003_a_curve_that_runs_over_the_place_of_the_dot_still_goes_on_past_the_head():
    r = dotted_pair(414)
    assert len(r.sheet.notes) == 2 and not r.ties


def test_p004_only_a_sure_hollow_head_keeps_its_figure_an_unsure_one_takes_its_stem():
    """Piano concerto 2 p. 3: the network calls a black head with a flag hollow, with a score of 0.58. Such a head keeps today's reading, where its stem can
    decide; a hollow head the network is sure of (P004: 0.89) keeps the figure of its head."""
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols, Stem
    from test_omr_assembly import SP, staffs

    def chord_of(score):
        a = head(300, 0, 4, kind="half")
        a.score, a.stems = score, [0]
        st = Stem(290.0, a.y, a.y + 70, [0], up=False)
        sym = PageSymbols([a], [st], [], list(CLEFS), [], [], 0.5 * SP)
        s = assembly._System(0, staffs(), sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
        cs = s._chords_of_stem(0, st, [0])
        s.figures(cs)
        return cs[0]

    sure, unsure = chord_of(0.89), chord_of(0.58)
    assert (sure.figure, sure.hollow) == (2, 2)
    assert (unsure.figure, unsure.hollow) == (2, 0)


def fork_at_start(curve, x0, y0, tie_x1, slur_x1, oy=0, rise=80):
    """A tie from (x0, y0) to ``tie_x1`` and a slur from the same point to ``slur_x1``, higher: the two leave one head and part at once (Scherzos p. 45)."""
    curve_between(curve, x0, y0 + oy, tie_x1, y0 + oy, 8)
    curve_between(curve, x0, y0 + oy, slur_x1, y0 + oy - 6, rise)


def test_scherzos_p45_a_tie_and_a_slur_that_leave_one_head_are_two_arcs():
    m = np.zeros((140, 220), bool)
    fork_at_start(m, 0, 120, 100, 210)
    got = {(a, b) for a, b, *_ in _strands(m, 10)}
    assert (0, 101) in got and (0, 211) in got


def test_scherzos_p45_the_tie_under_the_slur_holds_the_second_note():
    a, b = head(300, 0, 5), head(400, 0, 5)
    curve = np.zeros((600, W), bool)
    fork_at_start(curve, int(a.x) + 10, int(a.y) - 14, int(b.x) - 8, 560, rise=120)
    r, _, _ = page([a, b], [(a.x - 10, a.y, a.y + 70, [0], False), (b.x - 10, b.y, b.y + 70, [1], False)], CLEFS, curve=curve)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1


# ------------------------------------------------------------------ test7-00157: a piece of a long slur between two stems


# the network's curve map of test7-00157 (x 550 to 745, y 405 to 422): a long flat slur along a line, cut by the stems of two F3 heads (x 593 and 647, y 380)
TEST7_00157 = (
    "....................................................................................................................................................................................................",
    ".....##.......###...................................................................................................................................................................................",
    ".....##############..........................................................................................................................................................................##.....",
    "......#######################.....................#.................................................................................................................................................",
    "......#######################....................####......#...............................................................................................................#....#####...............",
    "......#######################...................##################...................................................................................................################...............",
    "......##########.................................####################............#...........##########...........................................................###################...#######.....",
    "......##########.................................#####################..#######..#.......#..###################################################################################################.....",
    "......######################......................#############################.............###################################################################################################.....",
    "......#######################.....................##############....###########.............#################################################################################################.......",
    "......##.####################....................##############################...........###########################################################...##############..............................",
    "..................##########......................################################........###.############################################..............#############...............................",
    "..................##########.......................###############################.......################################################...............#####################################.......",
    "...........##################......................###############################.......####################################################################################################.......",
    "...........##################......................###############################.......####################################################################################################.......",
    "...........#################......................################################.......####################################################################################################.......",
    ".............###.....######........................######..######################........#################.####.................#####################...........................####.###....#.......",
    "...................................................###.............................................................................#................................................................",
)


def slur_piece_of_test7():
    """Two heads of one key, stems down, and the real curve ink of test7-00157 under them: its piece between the stems forks at both edges."""
    a, b = head(300, 0, 5), head(354, 0, 5)
    curve = np.zeros((600, W), bool)
    m = np.array([[c == "#" for c in r] for r in TEST7_00157])
    y, x = int(a.y) + 405 - 380, 300 - (593 - 550)
    curve[y:y + m.shape[0], x:x + m.shape[1]] = m
    r, _, _ = page([a, b], [(a.x - 10, a.y, a.y + 70, [0], False), (b.x - 10, b.y, b.y + 70, [1], False)], CLEFS, curve=curve)
    return r


def test_test7_00157_an_arc_of_the_edge_columns_of_a_flat_slur_piece_is_no_tie():
    r = slur_piece_of_test7()
    assert len(r.sheet.notes) == 2 and not r.ties


def tie_with_a_mark(mark: int):
    """A tie over two A4 (stems down) whose right end forks: a mark of ``mark`` pixels rises from it, parted from the tie in its last columns. A flat
    slur goes on at both sides of the tie at the height of its ends."""
    a, b = head(300, 0, 5), head(431, 0, 5)
    curve = np.zeros((600, W), bool)
    x0, x1, ye = int(a.x) + 6, int(b.x) - 6, int(a.y) - 14
    for x in range(x0, x1):
        f = (x - x0) / (x1 - x0 - 1)
        y = int(round(ye - 8 * 4 * f * (1 - f)))
        curve[y:y + 3, x] = True
    curve[ye - 2 - mark:ye - 2, x1 - 3:x1] = True
    curve[ye - 2 - mark:ye + 3, x1 - 4] = True
    curve[ye:ye + 3, 150:x0 - 4] = True
    curve[ye:ye + 3, x1 + 4:600] = True
    r, _, _ = page([a, b], [(a.x - 10, a.y, a.y + 70, [0], False), (b.x - 10, b.y, b.y + 70, [1], False)], CLEFS, curve=curve)
    return r


def test_test7_00157_a_tie_whose_end_a_mark_drags_away_still_stands_alone():
    """The blob as one arc ends up the mark, far from the tie's end: it does not stand for the arc of the tie, which keeps its own curve."""
    r = tie_with_a_mark(20)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1

