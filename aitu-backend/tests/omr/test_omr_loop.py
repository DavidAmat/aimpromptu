"""Plan 02, phase 9: one test per rule of the enhancement loop, named after the passage that showed the fault (log: experiments/02-E09-loop/log.md)."""

from fractions import Fraction as F

import numpy as np

from aitu_backend.omr import rhythm, symbols
from aitu_backend.omr.assembly import Chord, Rest
from aitu_backend.omr.symbols import Head, Mark, Octava, Stem
from test_omr_assembly import CLEFS, SP, W, head, names, page, sign, y_of


def beam(mask, x0, x1, y, thick=10):
    mask[y:y + thick, x0:x1] = True


def read_stems(heads, stems, marks, mask):
    """Stems with their measures given, which ``page`` leaves out: (x, top, bottom, heads, up, levels)."""
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    st = []
    for i, (x, top, bottom, hs, up, levels) in enumerate(stems):
        st.append(Stem(x, top, bottom, list(hs), levels=levels, up=up))
        for h in hs:
            heads[h].stems.append(i)
    sym = PageSymbols(list(heads), st, [], list(marks), [], [], 0.5 * SP)
    systems, _ = assembly.read_page(staffs(), sym, mask)
    return assembly.reading_of(systems).sheet.notes


def test_p044_the_tip_of_an_accent_over_a_stem_does_not_pull_the_line_off_its_beam():
    """The stems pass their beam by 0.8 staff spaces. At the tip of the first one stands a thin band of the mask: taken for the beam, the line from tip to tip misses it."""
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 56)
    mask[37:40, 190:212] = True
    heads = [head(190, 0, 6), head(250, 0, 6)]
    a, b = read_stems(heads, [(200, 40, heads[0].y, [0], True, (0, 1)), (260, 40, heads[1].y, [1], True, (1, 0))], CLEFS, mask)
    assert a.beam is not None and a.beam == b.beam


def test_p023_the_line_of_a_tuplet_bracket_under_a_stem_end_does_not_pull_it_either():
    mask = np.zeros((600, W), bool)
    y = int(y_of(0, 12))
    beam(mask, 200, 262, y)
    mask[y + 22:y + 25, 250:270] = True  # the bracket, under the second stem only
    heads = [head(210, 0, 2), head(270, 0, 2)]
    a, b = read_stems(heads, [(200, heads[0].y, y + 20, [0], False, (0, 1)), (260, heads[1].y, y + 20, [1], False, (1, 0))], CLEFS, mask)
    assert a.beam is not None and a.beam == b.beam


def test_p023_a_tuplet_number_against_the_beam_is_no_short_beam():
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 52)
    number = Mark("tuplet_number", 262.0, 75.0, 0.9, 0)

    def figures(marks):
        heads = [head(190, 0, 6), head(250, 0, 6)]
        return [n.figure for n in read_stems(heads, [(200, 50, heads[0].y, [0], True, (0, 1)), (260, 50, heads[1].y, [1], True, (1, 2))], marks, mask)]

    assert figures(CLEFS) == [8, 16]  # the ink of the digit reads as a short beam
    assert figures(CLEFS + [number]) == [8, 8]


class Maps:
    def __init__(self, beam):
        self.beam = beam

    def mask(self, name):
        return self.beam


def test_p015_solid_ink_fills_the_holes_the_network_leaves_in_a_beam():
    ink = np.zeros((100, 200), bool)
    ink[40:50, 20:180] = True
    mask = ink.copy()
    mask[:, 90:105] = False
    got = symbols.beam_ink(Maps(mask), ink, 20.0)
    assert got[45, 20:180].all()


def test_p015_thin_ink_beside_the_mask_is_no_beam():
    ink = np.zeros((100, 200), bool)
    ink[40:50, 20:100] = True
    ink[44:46, 100:180] = True  # a pentagrama line or a slur
    mask = np.zeros_like(ink)
    mask[40:50, 20:100] = True
    assert not symbols.beam_ink(Maps(mask), ink, 20.0)[45, 130]


def test_p060_the_edge_of_a_flag_is_no_stem():
    heads = [Head(100.0, 300.0, "black", False, 0.9)]
    stems = [Stem(90.0, 300.0, 400.0), Stem(115.0, 290.0, 330.0)]  # the true stem goes down on the left; the sliver stands on the wrong side of the head
    symbols.link(heads, stems, np.zeros((500, 300), bool), 20.0)
    assert heads[0].stems == [0] and not stems[1].heads


def test_p012_a_small_head_keeps_the_stem_on_its_normal_side():
    heads = [Head(100.0, 300.0, "black", True, 0.9), Head(122.0, 290.0, "black", True, 0.9)]
    stems = [Stem(110.0, 220.0, 302.0), Stem(131.0, 220.0, 292.0)]
    symbols.link(heads, stems, np.zeros((500, 300), bool), 20.0)
    assert heads[1].stems == [1]


def test_e03_a_sliver_beside_a_real_stem_loses_the_head():
    heads = [Head(100.0, 300.0, "black", False, 0.9), Head(100.0, 322.0, "black", False, 0.9), Head(120.0, 296.0, "black", False, 0.9)]
    stems = [Stem(110.0, 180.0, 324.0), Stem(128.0, 272.0, 296.0)]
    symbols.link(heads, stems, np.zeros((500, 300), bool), 20.0)
    assert heads[2].stems == [0]


def test_e04_a_flag_the_network_missed_shows_in_the_ink():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    ink[104:114, 102:112] = True  # a flag: solid where it leaves the stem at its tip, then falling to the right
    for k in range(40):
        ink[108 + 2 * k:116 + 2 * k, 102 + k // 2:104 + k // 2] = True
    heads = [Head(90.0, 300.0, "black", False, 0.9)]
    stems = [Stem(101.0, 100.0, 300.0, heads=[0], up=True)]
    symbols.flags_in_ink(heads, stems, [], ink, 20.0)
    assert stems[0].flags >= 1


def test_e04_a_bare_stem_has_no_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    heads = [Head(90.0, 300.0, "black", False, 0.9)]
    stems = [Stem(101.0, 100.0, 300.0, heads=[0], up=True)]
    symbols.flags_in_ink(heads, stems, [], ink, 20.0)
    assert stems[0].flags == 0


def test_p034_the_curve_of_a_clef_beside_a_stem_is_no_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    ink[105:125, 102:130] = True
    heads = [Head(90.0, 300.0, "black", False, 0.9)]
    stems = [Stem(101.0, 100.0, 300.0, heads=[0], up=True)]
    symbols.flags_in_ink(heads, stems, [Mark("clef_g", 140.0, 200.0, 0.9)], ink, 20.0)
    assert stems[0].flags == 0


def test_e03_short_beams_on_a_lone_stem_work_as_flags_and_at_the_end_of_a_system_as_a_beam():
    h = head(1370, 0, 6)
    r, s, _ = page([h], [(1380, 40, h.y, [0], True)], CLEFS)
    assert r.sheet.notes[0].figure == 4
    st = Stem(1380.0, 40.0, h.y, [0], levels=(0, 2), up=True)
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs
    from aitu_backend.omr import assembly

    h2 = head(1370, 0, 6)
    h2.stems = [0]
    sym = PageSymbols([h2], [st], [], list(CLEFS), [], [], 0.5 * SP)
    systems, _ = assembly.read_page(staffs(), sym, np.zeros((600, W), bool))
    n = systems[0].notes[0]
    assert n.figure == 16 and n.beam is not None


def test_p044_a_blot_beside_a_head_of_its_step_is_no_note():
    heads = [head(200, 0, 6), head(235, 0, 6)]
    r, _, _ = page(heads, [(210, 40, heads[0].y, [0], True)], CLEFS)
    assert len(r.sheet.notes) == 1


def test_p015_a_sliver_on_a_beam_is_no_small_head_and_p051_a_small_head_on_a_beam_stays():
    mask = np.zeros((600, W), bool)
    y = int(y_of(0, 4))
    mask[y - 3:y + 3, 150:250] = True
    sliver = head(200, 0, 4, small=True, width=0.3)
    real = head(220, 0, 4, small=True, width=0.99)
    r, _, _ = page([sliver, real], [(205, 30, sliver.y, [0], True), (230, 30, real.y, [1], True)], CLEFS, mask=mask)
    assert len(r.sheet.notes) == 1


def test_p012_the_dot_of_a_double_sharp_is_no_dot_of_the_head_on_its_left():
    h1, h2 = head(200, 0, 6), head(290, 0, 6)
    dot = Mark("dot", 235.0, h1.y, 0.9, 0)
    dsharp = Mark("acc_dsharp", 245.0, h1.y, 0.9, 0)
    r, _, _ = page([h1, h2], [(210, 40, h1.y, [0], True), (300, 40, h2.y, [1], True)], CLEFS + [dot, dsharp])
    assert [n.dots for n in r.sheet.notes] == [0, 0]


def test_e06_a_dot_over_a_head_of_another_line_stays_when_its_own_head_stands_at_its_left():
    h1, other = head(200, 0, 6), head(232, 0, 9)
    dot = Mark("dot", 232.0, h1.y - 8, 0.9, 0)
    r, _, _ = page([h1, other], [(210, 40, h1.y, [0], True), (222, other.y, 200, [1], False)], CLEFS + [dot])
    assert next(n for n in r.sheet.notes if n.time == 0 and n.step == "B" or n.dots).dots == 1


def test_p069_two_dots_side_by_side_are_a_double_dot_and_p020_two_at_two_heights_are_not():
    h = head(200, 0, 6)
    both = [Mark("dot", 228.0, h.y, 0.9, 0), Mark("dot", 240.0, h.y, 0.9, 0)]
    r, _, _ = page([h], [(210, 40, h.y, [0], True)], CLEFS + both)
    assert r.sheet.notes[0].dots == 2
    a, b = head(200, 0, 6), head(200, 0, 4)
    rows = [Mark("dot", 228.0, a.y, 0.9, 0), Mark("dot", 228.0, b.y, 0.9, 0)]
    r, _, _ = page([a, b], [(210, 40, a.y, [0, 1], True)], CLEFS + rows)
    assert {n.dots for n in r.sheet.notes} == {1}


def test_p078_a_blanca_and_a_negra_on_one_stem_keep_their_figures():
    a, b = head(200, 0, 6, kind="half"), head(222, 0, 5)
    r, _, _ = page([a, b], [(211, 40, a.y, [0, 1], True)], CLEFS)
    assert sorted(n.figure for n in r.sheet.notes) == [2, 4]


def chord(x, length_fig, up, hand=1, beam=None):
    c = Chord([0], hand, float(x), up=up, beam=beam)
    c.figure = length_fig
    return c


def test_p078_a_rest_beside_a_chord_makes_two_lines_of_music():
    a, b = chord(100, 2, True), chord(300, 4, True)
    r = Rest(101.0, 200.0, 1, F(1), above=False)
    cs = [a, b, r]
    lines = rhythm._lines(cs, rhythm._columns(cs, SP))
    assert len(lines) == 2


def test_e06_a_line_splits_by_its_stems_when_both_parts_fill_the_bar():
    a, b, c, d = chord(100, 4, True), chord(130, 4, False), chord(300, 4, True), chord(330, 4, False)
    lh = chord(100, 2, True, hand=2)
    cs = [a, b, c, d, lh]
    cols = rhythm._columns(cs, SP)
    lines = [[a, b, c, d], [lh]]
    steps = [rhythm._steps(x, cols) for x in lines]
    from collections import Counter

    out, _ = rhythm._by_stems(lines, steps, cols, F(2), Counter())
    assert len(out) == 3


def test_test7_00201_no_split_when_no_line_proves_the_length_of_the_bar():
    a, b, c = chord(100, 2, True), chord(200, 4, False), chord(300, 4, False)
    cs = [a, b, c]
    cols = rhythm._columns(cs, SP)
    from collections import Counter

    out, _ = rhythm._by_stems([cs], [rhythm._steps(cs, cols)], cols, F(2), Counter())
    assert len(out) == 1


def test_e06_a_line_that_fills_the_bar_shows_that_no_barline_is_missing():
    from collections import Counter

    a = [chord(100 + 40 * k, 4, True) for k in range(4)]
    lh = chord(100, 2, True, hand=2)
    cs = a + [lh]
    cols = rhythm._columns(cs, SP)
    lines = [a, [lh]]
    assert rhythm._whole_bars(lines, [rhythm._steps(x, cols) for x in lines], F(2), Counter()) == F(2)


def test_p057_a_printed_triplet_with_a_rest_counts_the_rest():
    a, b = chord(100, 8, True, beam=1), chord(140, 8, True, beam=1)
    r = Rest(180.0, 100.0, 1, F(1, 2))
    g = rhythm._Group([a, b], True)
    assert rhythm._ratio_with_rest(g, [a, b, r]) == (3, 2)


def test_p058_three_short_notes_and_a_long_one_are_a_triplet_of_the_three():
    cs = [chord(100, 16, True, beam=1), chord(120, 16, True, beam=1), chord(140, 16, True, beam=1), chord(160, 8, True, beam=1)]
    cols = rhythm._columns(cs, SP)
    f = rhythm._inner_triplets([rhythm._Group(cs)], rhythm._steps(cs, cols), F(1))
    assert f[id(cs[0])] == F(2, 3) and id(cs[3]) not in f


def test_p058_a_gap_in_a_stem_is_closed_and_p051_the_strokes_of_a_natural_are_not_joined():
    long_ = [Stem(100.0, 50.0, 100.0), Stem(100.0, 106.0, 170.0)]
    assert len(symbols._join_stems(long_, 20.0)) == 1
    short = [Stem(100.0, 50.0, 75.0), Stem(100.0, 81.0, 100.0)]
    assert len(symbols._join_stems(short, 20.0)) == 2


def test_p044_an_unsure_sharp_with_the_strokes_of_a_natural_is_a_natural():
    ink = np.zeros((300, 300), bool)
    ink[100:152, 100:103] = True  # left stroke, higher
    ink[116:168, 110:113] = True  # right stroke, lower
    m = Mark("acc_sharp", 106.0, 134.0, 0.43)
    symbols.check_signs([m], ink, 20.0)
    assert m.cls == "acc_natural"


def test_mazurkas_a_sure_sharp_stays_a_sharp():
    ink = np.zeros((300, 300), bool)
    ink[100:152, 100:103] = True
    ink[116:168, 110:113] = True
    m = Mark("acc_sharp", 106.0, 134.0, 0.67)
    symbols.check_signs([m], ink, 20.0)
    assert m.cls == "acc_sharp"


def arc(curve, x0, x1, y):
    curve[y - 1:y + 2, x0:x1] = True


def two_systems(first_heads, second_heads, arcs, marks=()):
    """A page of two systems is too much here: the system before is given by ``state.held``."""
    from aitu_backend.omr.assembly import BOTTOM, PageState

    state = PageState()
    state.held = {(1, BOTTOM["G2"] + 8 - h.step): (a, 0) for h, a in first_heads}
    curve = np.zeros((600, W), bool)
    for x0, x1, y in arcs:
        arc(curve, x0, x1, y)
    heads = second_heads
    stems = [(h.x + 10, 40, h.y, [i], True) for i, h in enumerate(heads)]
    return page(heads, stems, CLEFS + list(marks), curve=curve, state=state)


def test_p007_a_tie_from_the_system_before_ends_on_the_first_chord_and_gives_no_onset():
    h = head(300, 0, 4)
    r, _, _ = two_systems([(h, 0)], [h], [(220, 292, int(h.y) - 12)])
    assert not r.sheet.notes and len(r.ties) == 1


def test_p077_the_tied_head_takes_its_alteration_from_the_system_before():
    h = head(300, 0, 5)
    other = head(400, 0, 5)
    r, s, _ = two_systems([(h, -1)], [h, other], [(220, 292, int(h.y) - 12)])
    assert len(r.ties) == 1 and r.ties[0].midi % 12 == 8  # A flat


def test_p047_with_no_system_before_an_arc_at_the_start_is_a_slur():
    h = head(300, 0, 4)
    curve = np.zeros((600, W), bool)
    arc(curve, 220, 292, int(h.y) - 12)
    r, _, _ = page([h], [(310, 40, h.y, [0], True)], CLEFS, curve=curve)
    assert len(r.sheet.notes) == 1


def test_p064_a_curve_from_decoration_notes_to_their_main_note_is_a_slur():
    small, h = head(250, 0, 5, small=True), head(300, 0, 4)
    r, _, _ = two_systems([(h, 0)], [small, h], [(220, 292, int(h.y) - 12)])
    assert len([n for n in r.sheet.notes if not n.grace]) == 1


def test_e06_a_barline_cuts_a_tie_in_two_and_the_pieces_are_one_arc():
    a, b = head(300, 0, 4), head(400, 0, 4)
    curve = np.zeros((600, W), bool)
    y = int(a.y) - 16
    arc(curve, 305, 348, y)
    arc(curve, 352, 396, y)
    r, _, _ = page([a, b], [(310, 40, a.y, [0], True), (410, 40, b.y, [1], True)], CLEFS, bars=[350], curve=curve)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1


def test_p050_an_arpeggio_sign_off_the_lines_is_no_barline():
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    h = head(300, 1, 4)
    sym = PageSymbols([h], [], [], list(CLEFS), [(250.0, 330.0, 470.0), (500.0, 90.0, 400.0)], [], 0.5 * SP)
    s = assembly._System(0, staffs(), sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
    assert s.barlines() == [500.0]


def test_e02_a_third_line_starts_with_the_chord_it_stands_beside():
    a = chord(100, 4, True)
    b, c = chord(120, 8, False, beam=1), chord(160, 8, False, beam=1)
    st = [[a], [b], [c]]
    cols = rhythm._columns([a, b, c], SP)
    placed: dict = {}
    rhythm._lay(st, 0, 3, F(5), F(6), cols, placed, {}, set(), None, SP)
    assert (a.time, b.time, c.time) == (F(5), F(5), F(11, 2))


def test_regression_00074_notes_far_after_a_long_chord_follow_it():
    a = chord(100, 1, True)
    b, c = chord(400, 2, False), chord(500, 2, False)
    st = [[a], [b], [c]]
    cols = rhythm._columns([a, b, c], SP)
    rhythm._lay(st, 0, 3, F(0), F(4), cols, {}, {}, set(), None, SP)
    assert b.time != F(0)


def test_p068_small_notes_at_the_end_of_a_system_are_decoration_notes_of_the_next_one():
    from aitu_backend.omr import assembly
    from aitu_backend.omr.assembly import SystemRead
    from aitu_backend.sheet.sheet.data import Note
    from collections import Counter

    n = Note(time=F(4), staff=1, step="A", alter=0, octave=6, figure=8)
    n.trailing, n.at = True, (1300.0, 40.0)
    m = Note(time=F(4), staff=1, step="C", alter=0, octave=5, figure=4)
    a = SystemRead(0, [n], [], [], {1: "G2", 2: "F4"}, [], 0, Counter())
    b = SystemRead(1, [m], [], [], {1: "G2", 2: "F4"}, [], 0, Counter())
    assembly.reading_of([a, b])
    assert n.grace == "unacc"
    k = Note(time=F(4), staff=1, step="A", alter=0, octave=6, figure=8)
    k.trailing, k.at = True, (1300.0, 40.0)
    assembly.reading_of([SystemRead(0, [k], [], [], {1: "G2", 2: "F4"}, [], 0, Counter())])
    assert k.grace is None


def test_p025_a_stem_up_and_a_stem_down_in_one_line_part_their_heads():
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    a, b = head(190, 0, 5), head(210, 0, 6)
    a.stems, b.stems = [0], [0]
    st = Stem(200.0, 20.0, 250.0, [0, 1], levels=(0, 1), up=True)
    sym = PageSymbols([a, b], [st], [], list(CLEFS), [], [], 0.5 * SP)
    s = assembly._System(0, staffs(), sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
    cs = s._chords_of_stem(0, st, [0, 1])
    assert {(c.up, c.end) for c in cs} == {(True, True), (False, False)}


# ------------------------------------------------------------------ round of agents 1 (v3, v4): symbols


def linked(heads, stems, mask=None):
    symbols.link(heads, stems, np.zeros((500, 300), bool) if mask is None else mask, 20.0)
    return [h.stems for h in heads]


def test_p060_the_edge_of_a_flag_that_reads_as_a_stem_down_loses_the_head_of_a_stem_up():
    heads = [Head(100.0, 300.0, "black", False, 0.9)]
    stems = [Stem(110.0, 220.0, 302.0), Stem(115.0, 295.0, 330.0)]
    assert linked(heads, stems) == [[0]] and not stems[1].heads


def test_p060_the_edge_of_a_flag_that_reads_as_a_stem_up_loses_the_head_of_a_stem_down():
    heads = [Head(100.0, 300.0, "black", False, 0.9)]
    stems = [Stem(90.0, 298.0, 380.0), Stem(85.0, 270.0, 310.0)]
    assert linked(heads, stems) == [[0]] and not stems[1].heads


def test_p012_small_notes_with_stems_down_keep_the_stem_on_their_normal_side():
    """The mirror of the P012 test: a head of a stem down stands on its right, so the stem on its own right is its neighbour's."""
    heads = [Head(100.0, 300.0, "black", True, 0.9), Head(122.0, 310.0, "black", True, 0.9)]
    stems = [Stem(90.0, 298.0, 380.0), Stem(112.0, 292.0, 390.0)]
    assert linked(heads, stems) == [[0], [1]]


def test_p058_a_stem_up_and_a_stem_down_on_one_side_of_a_head_the_wrong_one_is_the_neighbours():
    heads = [Head(100.0, 300.0, "black", False, 0.9), Head(78.0, 340.0, "black", False, 0.9)]
    stems = [Stem(88.0, 220.0, 345.0), Stem(92.0, 295.0, 400.0)]
    assert linked(heads, stems) == [[1], [0]]


def test_p058_the_size_of_a_head_is_its_ink_and_a_ledger_line_only_adds_to_its_width():
    mask = np.zeros((500, 300), bool)
    mask[95:105, 90:110] = True  # a small head
    mask[99:101, 60:140] = True  # the tips of its ledger line
    mask[195:211, 88:112] = True  # a big head
    small, big = Head(100.0, 100.0, "black", True, 0.9), Head(100.0, 203.0, "black", False, 0.9)
    symbols.measure_sizes([small, big], mask, 20.0)
    assert small.width > big.width and small.size < big.size


def size_group(sizes, smalls, width=1.15):
    """A beam group of heads of equal width, after ``_sizes``."""
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    hs = [head(200 + 40 * k, 0, 6, small=s, width=width) for k, s in enumerate(smalls)]
    st = []
    for k, (h, size) in enumerate(zip(hs, sizes)):
        h.size, h.stems = size, [k]
        st.append(Stem(h.x + 10, 40.0, h.y, [k], up=True))
    sym = PageSymbols(hs, st, [], list(CLEFS), [], [], 0.5 * SP)
    s = assembly._System(0, staffs(), sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
    by_stem = {k: [Chord([k], 1, h.x, stem=k, up=True, small=h.small)] for k, h in enumerate(hs)}
    s._sizes({0: [(k, True) for k in range(len(hs))]}, by_stem)
    return hs


def sized(sizes, smalls):
    return [h.small for h in size_group(sizes, smalls)]


def test_p058_small_and_big_heads_of_one_beam_part_by_their_ink_when_their_widths_agree():
    assert sized([0.8, 0.8, 1.1, 1.1], [False, True, True, False]) == [True, True, False, False]


def test_p023_heads_of_one_size_on_a_beam_are_all_big_however_each_one_read():
    assert sized([1.0, 1.02, 1.04, 1.06], [True, False, True, False]) == [False] * 4


def touching(up_levels, down_levels, others=True, down_other=320.0, up_other=280.0):
    """A head where a stem down (left) meets a stem up (right), as ``_one_stem_per_head`` sees it."""
    h = Head(100.0, 300.0, "black", False, 0.9, stems=[0, 1])
    below = Head(112.0, up_other, "black", False, 0.9)  # the stem up has the head over it
    over = Head(88.0, down_other, "black", False, 0.9)  # and the stem down the head under it
    heads = [h, below, over]
    down = Stem(90.0, 295.0, 400.0, [0, 2] if others else [0], levels=down_levels, up=False)
    up = Stem(110.0, 200.0, 305.0, [0, 1], levels=up_levels, up=True)
    symbols._one_stem_per_head(heads, [down, up])
    return h.stems


def test_p059_a_head_where_two_lines_meet_stays_on_the_stem_up_when_its_figure_is_the_longer():
    assert touching((0, 0), (1, 1)) == [1]


def test_p020_a_shorter_figure_on_the_stem_up_leaves_the_head_on_both_stems():
    assert touching((1, 1), (0, 0)) == [0, 1]


def test_p059_a_stem_down_with_no_other_head_keeps_its_head():
    assert touching((0, 0), (1, 1), others=False) == [0, 1]


def test_p059_a_head_in_the_middle_of_a_stem_is_no_meeting_of_two_lines():
    assert touching((0, 0), (1, 1), down_other=280.0) == [0, 1]  # it is not the top head of the stem down
    assert touching((0, 0), (1, 1), up_other=320.0) == [0, 1]  # it is not the bottom head of the stem up


def bowl(gray, x, y, w=12, h=14):
    """A closed bowl: a ring of ink around a hollow, centred on x, y."""
    x, y = int(x), int(y)
    gray[y - h // 2:y + h // 2, x - w // 2:x + w // 2] = 0
    gray[y - h // 2 + 2:y + h // 2 - 2, x - w // 2 + 2:x + w // 2 - 2] = 255


def test_e07b_a_second_bowl_beside_a_flat_makes_it_double_and_a_stem_has_no_hollow():
    gray = np.full((300, 400), 255, np.uint8)
    bowl(gray, 100, 100)
    m = Mark("acc_flat", 100.0, 100.0, 0.9)
    assert not symbols.second_bowl(gray, m, [m], [], 20.0)
    gray[80:120, 120:122] = 0  # a stem at the place of the second bowl
    assert not symbols.second_bowl(gray, m, [m], [], 20.0)
    gray[80:120, 120:122] = 255
    bowl(gray, 121, 100)
    assert symbols.second_bowl(gray, m, [m], [], 20.0)


def test_e07b_a_sign_with_no_bowl_of_its_own_has_no_second_one():
    gray = np.full((300, 400), 255, np.uint8)
    bowl(gray, 121, 100)
    m = Mark("acc_flat", 100.0, 100.0, 0.9)
    assert not symbols.second_bowl(gray, m, [m], [], 20.0)


def test_e07b_a_hollow_of_another_size_or_height_is_no_second_bowl():
    gray = np.full((300, 400), 255, np.uint8)
    bowl(gray, 100, 100)
    bowl(gray, 121, 100, w=24, h=20)  # the hollow of something else
    m = Mark("acc_flat", 100.0, 100.0, 0.9)
    assert not symbols.second_bowl(gray, m, [m], [], 20.0)
    gray = np.full((300, 400), 255, np.uint8)
    bowl(gray, 100, 100)
    bowl(gray, 121, 110)
    assert not symbols.second_bowl(gray, m, [m], [], 20.0)


def test_e07b_a_hollow_explained_by_a_sign_or_a_half_head_is_no_second_bowl():
    gray = np.full((300, 400), 255, np.uint8)
    bowl(gray, 100, 100)
    bowl(gray, 121, 100)
    m = Mark("acc_flat", 100.0, 100.0, 0.9)
    other = Mark("acc_natural", 121.0, 100.0, 0.9)
    half = Head(121.0, 100.0, "half", False, 0.9)
    assert not symbols.second_bowl(gray, m, [m, other], [], 20.0)
    assert not symbols.second_bowl(gray, m, [m], [half], 20.0)


def test_e07b_the_double_flat_of_one_centre_alters_its_note_by_two():
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    ps = staffs()
    ps.no_ledgers = np.full((600, W), 255, np.uint8)
    bowl(ps.no_ledgers, 100, 200)
    bowl(ps.no_ledgers, 121, 200)
    m = Mark("acc_flat", 100.0, 200.0, 0.9, 0)
    sym = PageSymbols([], [], [], [m], [], [], 0.5 * SP)
    s = assembly._System(0, ps, sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
    assert [x.cls for x in s._double_flats([m])] == ["acc_dflat"]


def free_page(thick=2.0):
    """Tests of flags work between the two pentagramas of the test page, rows 190 to 290: no line is in the way there."""
    from test_omr_assembly import staffs

    ps = staffs()
    ps.thickness = thick
    return ps


def stem_up(ink, flags=0):
    ink[190:290, 100:102] = True
    return [Head(90.0, 290.0, "black", False, 0.9)], [Stem(101.0, 190.0, 290.0, heads=[0], up=True, flags=flags)]


def flag(ink, top=190):
    """The flag of the E04 test: solid where it leaves the stem, then falling to the right."""
    ink[top + 4:top + 14, 102:112] = True
    for k in range(40):
        ink[top + 8 + 2 * k:top + 16 + 2 * k, 102 + k // 2:104 + k // 2] = True


def one_stroke(ink, top=190):
    """A flag as one stroke that falls away from the tip: one run of ink down any column beside the stem."""
    for x in range(102, 130):
        ink[top + 4 + x - 102:top + 14 + x - 102, x] = True


def test_p053_a_flag_running_into_a_clef_stays_a_flag():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    flag(ink)
    clef = Mark("clef_g", 140.0, 230.0, 0.9)
    symbols.flags_in_ink(heads, stems, [clef], ink, 20.0, free_page())
    assert stems[0].flags >= 1


def test_p034_a_sign_that_only_touches_the_stem_has_no_root_along_it():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    ink[200:206, 102:112] = True  # it falls like a flag, but runs along the stem for less than a root
    ink[200:212, 112:130] = True
    clef = Mark("clef_g", 140.0, 230.0, 0.9)
    symbols.flags_in_ink(heads, stems, [clef], ink, 20.0, free_page())
    assert stems[0].flags == 0


def test_p068_one_stroke_in_every_column_is_one_flag_whatever_the_network_says():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=2)
    one_stroke(ink)
    symbols.check_flags(heads, stems, ink, free_page(), 20.0)
    assert stems[0].flags == 1


def test_p068_two_strokes_in_a_column_are_two_flags():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=2)
    ink[195:202, 102:125] = True
    ink[212:219, 102:125] = True
    symbols.check_flags(heads, stems, ink, free_page(), 20.0)
    assert stems[0].flags == 2


def test_p068_what_is_left_of_a_line_beside_a_stem_is_no_second_flag():
    """A run on the row of a pentagrama line or of a ledger line, no thicker than a line."""
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=2)
    one_stroke(ink)
    ink[238:243, 108:125] = True  # on the row 240 of the grid
    symbols.check_flags(heads, stems, ink, free_page(thick=5.0), 20.0)
    assert stems[0].flags == 1


def test_p068_a_flag_crossing_a_line_is_one_stroke_and_not_two():
    ink = np.zeros((600, 300), bool)
    ink[150:290, 100:102] = True
    ink[152:178, 106:125] = True
    ink[159:162, 106:125] = False  # the line at row 160 was removed: the flag is in two pieces
    heads = [Head(90.0, 290.0, "black", False, 0.9)]
    stems = [Stem(101.0, 150.0, 290.0, heads=[0], up=True, flags=2)]
    symbols.check_flags(heads, stems, ink, free_page(), 20.0)
    assert stems[0].flags == 1


def test_dev9_a_fingering_digit_beside_a_stem_does_not_touch_it_so_it_is_no_flag():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    ink[200:210, 105:112] = True
    ink[200:220, 112:124] = True
    symbols.flags_in_ink(heads, stems, [], ink, 20.0, free_page())
    assert stems[0].flags == 0


def test_dev9_what_runs_level_from_a_stem_is_no_flag():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    ink[200:208, 102:130] = True
    symbols.flags_in_ink(heads, stems, [], ink, 20.0, free_page())
    assert stems[0].flags == 0


def test_dev9_what_leaves_a_stem_far_from_its_tip_is_no_flag():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    ink[225:232, 102:112] = True  # 1.75 staff spaces under the tip
    ink[225:240, 112:130] = True
    symbols.flags_in_ink(heads, stems, [], ink, 20.0, free_page())
    assert stems[0].flags == 0


def test_p073_two_flags_can_meet_at_the_stem_and_part_further_out():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    ink[195:215, 102:112] = True
    ink[195:203, 112:124] = True
    ink[209:217, 112:124] = True
    symbols.flags_in_ink(heads, stems, [], ink, 20.0, free_page())
    assert stems[0].flags == 2


def strokes(ink, n, x=108, top=195):
    for k in range(n):
        ink[top + 8 * k:top + 8 * k + 4, x:x + 16] = True


def test_dev9_four_strokes_beside_a_stem_are_a_semifusa_and_three_stay_a_fusa():
    for n, want in ((4, 4), (3, 3)):
        ink = np.zeros((600, 300), bool)
        heads, stems = stem_up(ink, flags=3)
        strokes(ink, n)
        symbols.fourth_flag(heads, stems, ink, 20.0)
        assert stems[0].flags == want


def test_dev9_the_strokes_of_a_stem_down_are_counted_from_its_bottom():
    ink = np.zeros((600, 300), bool)
    ink[190:290, 100:102] = True
    strokes(ink, 4, top=255)
    heads = [Head(112.0, 195.0, "black", False, 0.9)]
    stems = [Stem(101.0, 190.0, 290.0, heads=[0], up=False, flags=3)]
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert stems[0].flags == 4


def way(ink, x, y0, y1, hole=0):
    """A stem in pieces: ink from y0 to y1 with a hole of this many rows in its middle."""
    ink[y0:y1, x:x + 2] = True
    if hole:
        mid = (y0 + y1) // 2
        ink[mid:mid + hole, x:x + 2] = False


def reach(heads, stems=(), hole=8, extra=None, down=False):
    """The head at 100, 300 and a beam straight above its right side, or under its left side."""
    ink = np.zeros((500, 300), bool)
    beam_mask = np.zeros((500, 300), bool)
    stem_mask = np.zeros((500, 300), bool)
    if down:
        beam_mask[430:440, 60:160] = True
        way(ink, 88, 310, 430, hole)
    else:
        beam_mask[170:180, 60:160] = True
        way(ink, 110, 180, 290, hole)
    if extra is not None:
        extra(ink)
    return symbols.reach_beams(heads, list(stems), stem_mask, beam_mask, ink, 20.0)


def black(x=100.0, y=300.0, small=False, kind="black"):
    return Head(x, y, kind, small, 0.9)


def test_dev9_a_stem_in_pieces_still_reaches_its_beam():
    got = reach([black()])
    assert len(got) == 1 and got[0].top <= 180 and got[0].bottom == 300


def test_dev9_a_stem_down_in_pieces_still_reaches_its_beam():
    got = reach([black()], down=True)
    assert len(got) == 1 and got[0].bottom >= 430 and got[0].top == 300


def test_dev9_a_stem_in_pieces_takes_the_pieces_that_were_found_in_it():
    got = reach([black()], [Stem(110.5, 240.0, 290.0)])
    assert len(got) == 1 and got[0].top <= 180


def test_dev9_a_white_gap_is_two_stems_and_no_way_to_the_beam():
    assert not reach([black()], hole=20)


def test_dev9_no_way_for_a_small_head_or_a_half_head():
    assert not reach([black(small=True)])
    assert not reach([black(kind="half")])


def test_dev9_a_head_with_its_stem_the_other_way_needs_no_way_up():
    assert reach([black()], [Stem(90.0, 298.0, 380.0)]) == [Stem(90.0, 298.0, 380.0)]


def test_dev9_ink_as_wide_as_a_sign_is_no_stem():
    def wide(ink):
        ink[180:290, 104:118] = True

    assert not reach([black()], extra=wide)


def test_dev9_a_way_across_a_head_of_another_line_is_no_stem():
    assert not reach([black(), black(112.0, 240.0, small=True)])


def test_dev9_a_stem_that_stands_there_already_is_left_alone():
    s = Stem(112.0, 175.0, 302.0)
    assert reach([black()], [s]) == [s]


def ledger_page(x0=200.0, x1=240.0, y=200.0):
    from aitu_backend.omr.staffs import Ledger
    from test_omr_assembly import staffs

    ps = staffs()
    ps.ledgers = [Ledger(0, 5, x0, x1, y)]
    ps.no_lines[int(y) - 3:int(y) + 3, int(x0):int(x1)] = 0
    return ps


def test_dev9_a_ledger_line_with_a_stem_tip_at_each_end_and_no_head_is_a_beam():
    ps = ledger_page()
    got = symbols.beams_on_ledgers([], [Stem(200.0, 200.0, 300.0), Stem(240.0, 200.0, 300.0)], ps, 20.0)
    assert got[200, 220] and not got[150, 220]


def test_dev9_a_ledger_line_with_a_head_on_it_stays_a_ledger_line():
    ps = ledger_page()
    got = symbols.beams_on_ledgers([Head(220.0, 200.0, "black", False, 0.9)], [Stem(200.0, 200.0, 300.0), Stem(240.0, 200.0, 300.0)], ps, 20.0)
    assert not got.any()


def test_dev9_a_ledger_line_with_a_tip_at_one_end_only_stays_a_ledger_line():
    ps = ledger_page()
    assert not symbols.beams_on_ledgers([], [Stem(200.0, 200.0, 300.0)], ps, 20.0).any()


def test_dev9_a_ledger_line_between_two_tips_too_close_to_be_a_beam_stays_a_ledger_line():
    ps = ledger_page(200.0, 212.0)
    assert not symbols.beams_on_ledgers([], [Stem(202.0, 200.0, 300.0), Stem(210.0, 200.0, 300.0)], ps, 20.0).any()


def test_dev9_the_stem_beside_a_short_beam_does_not_count_it():
    """16 8 16 under one beam: the short beam of the first stem ends just left of the second one. It touches its own stem only."""
    mask = np.zeros((500, 300), bool)
    mask[100:110, 200:222] = True  # the beam
    mask[120:130, 200:208] = True  # the short beam of the first stem
    heads = [Head(190.0, 300.0, "black", False, 0.9), Head(212.0, 300.0, "black", False, 0.9)]
    stems = [Stem(200.0, 100.0, 300.0), Stem(222.0, 100.0, 300.0)]
    symbols.link(heads, stems, mask, 20.0)
    assert stems[0].levels[1] == 2 and stems[1].levels[0] == 1


def dots(ink, y=70, x0=100, n=12, pitch=20, high=3, wide=6):
    for k in range(n):
        x = x0 + k * pitch
        ink[y:y + high, x:x + wide] = True


def octava_page():
    from test_omr_assembly import staffs

    return staffs()


def dust(ink, n, seed=3):
    r = np.random.default_rng(seed)
    for y, x in zip(r.integers(0, 90, n).tolist() + r.integers(200, 290, n).tolist() + r.integers(400, 600, n).tolist(), r.integers(0, W, 3 * n).tolist()):
        ink[y:y + 2, x:x + 3] = True


def test_dust_a_row_of_dots_on_a_clean_page_is_a_dotted_line():
    ink = np.zeros((600, W), bool)
    dots(ink)
    dust(ink, 40)
    got = symbols.octavas_of(ink, octava_page())
    assert len(got) == 1 and abs(got[0].y - 71) < 2


def test_dust_on_a_dusty_page_any_row_holds_that_many_marks():
    ink = np.zeros((600, W), bool)
    dots(ink)
    dust(ink, 2500)
    assert not symbols.octavas_of(ink, octava_page())


def test_dev9_the_thin_marks_of_a_fine_print_make_a_dotted_line():
    ink = np.zeros((600, W), bool)
    dots(ink, high=1)
    assert len(symbols.octavas_of(ink, octava_page())) == 1


def number_at(ink, kind):
    """What stands left of the line: "8" has two holes, "5" has none, and only the "15" has a stroke beside it."""
    ink[60:84, 72:86] = True
    if kind == "8":
        ink[64:69, 76:82] = False
        ink[74:80, 76:82] = False
    if kind in ("15", "8 by a stem"):
        ink[60:84, 62:65] = True
    if kind == "8 by a stem":
        ink[64:69, 76:82] = False
        ink[74:80, 76:82] = False


def test_dev9_a_15_makes_two_octaves_and_an_8_or_a_lone_digit_one():
    for kind, want in (("15", 2), ("8", 1), ("5", 1), ("8 by a stem", 1)):
        ink = np.zeros((600, W), bool)
        dots(ink)
        number_at(ink, kind)
        got = symbols.octavas_of(ink, octava_page())
        assert len(got) == 1 and got[0].number is not None and got[0].octaves == want, kind


# ------------------------------------------------------------------ round of agents 1: time


def beamed(lengths, x0=100, dx=30, beam=1, hand=1):
    """Chords of one beam with these lengths in negras."""
    out = []
    for k, ln in enumerate(lengths):
        ln = F(ln)
        dotted = ln.numerator == 3
        c = chord(x0 + dx * k, int(4 / (ln * F(2, 3) if dotted else ln)), True, hand=hand, beam=beam)
        c.dots = int(dotted)
        out.append(c)
    return out


def fit(line, target, numbers=()):
    from collections import Counter

    cols = rhythm._columns(line, SP)
    checks = Counter()
    return rhythm._fit_line(rhythm._steps(line, cols), line, list(numbers), F(target), SP, checks)


def levels(c, level, span):
    c.level, c.span_level = level, span
    c.figure = 4 * 2 ** level


def lost_dot_line(first_dotted=True):
    a, b, c, d = beamed(["3/4" if first_dotted else "1/2", "1/4", "1/2", "1/4"])
    for x, lv in ((a, 1), (b, 2), (c, 1), (d, 2)):
        levels(x, lv, 1)
    return [a, b, c, d]


def repaired(line, length):
    from collections import Counter

    cols = rhythm._columns(line, SP)
    steps = rhythm._steps(line, cols)
    rhythm._repair_levels(steps, F(length), Counter())
    return steps


def test_p058_a_short_beam_proves_a_dot_the_print_lost():
    a, b, c, d = line = lost_dot_line()
    steps = repaired(line, 2)
    assert c.lost_dot and rhythm._sum(steps, {}) == F(2)
    assert (c.figure, c.dots) == (8, 0)  # the note keeps what is printed


def test_p058_no_dotted_figure_in_the_line_proves_nothing():
    line = lost_dot_line(first_dotted=False)
    repaired(line, F(7, 4))
    assert not any(c.lost_dot for c in line)


def test_p058_a_lost_dot_that_does_not_make_the_line_add_up_is_taken_back():
    line = lost_dot_line()
    repaired(line, 3)
    assert not any(c.lost_dot for c in line)


def run_across_a_barline():
    left = [chord(100, 4, True), chord(140, 4, True)]
    run = [Chord([0], 1, 200.0 + 20 * k, up=True, beam=1, small=True) for k in range(13)]
    for c in run:
        c.figure = 16
    right = chord(600, 2, True)
    bass = [chord(100, 2, False, hand=2), chord(180, 4, False, hand=2), chord(410, 2, False, hand=2), chord(500, 4, False, hand=2)]
    return left, run, right, bass


def test_p073_a_run_that_crosses_a_barline_is_shared_equally_by_its_two_bars():
    left, run, right, bass = run_across_a_barline()
    edge = run[5].x - 10  # 5 notes on one side, 8 on the other
    cs = left + run + [right] + bass
    for c in cs:
        c.bar = int(c.x > edge)
    s = rhythm.solve(cs, [], [], [], SP, F(3), [edge], 800.0, fixed=True)
    at = [s.bar_starts[c.bar] + c.time for c in run]
    assert {b - a for a, b in zip(at, at[1:])} == {F(2, 13)}
    assert run[0].tuplet == "13/8" and at[0] == F(2)


def test_p073_a_run_inside_one_bar_keeps_its_times():
    g = [Chord([0], 1, 100.0 + 20 * k, beam=1) for k in range(3)]
    for c, t in zip(g, (F(1), F(5, 4), F(2))):
        c.time, c.figure = t, 16
    rhythm._even_run(g, [F(0)], 1)
    assert [c.time for c in g] == [F(1), F(5, 4), F(2)]


def test_p042_a_long_note_at_the_head_of_a_run_keeps_its_length():
    head_, *run = line = beamed(["1/2"] + ["1/8"] * 9)
    f, kind = fit(line, "3/2")
    assert kind == 2 and id(head_) not in f and {f[id(c)] for c in run} == {F(8, 9)}


def test_e09_a_dotted_note_inside_a_run_is_part_of_it():
    line = beamed(["1/4"] * 3 + ["3/4"] + ["1/4"] * 4)
    f, kind = fit(line, "3/2")
    assert kind == 2 and id(line[3]) in f and set(f.values()) == {F(3, 5)}


def test_p035_a_rest_under_the_beam_of_a_run_counts_in_it():
    g = beamed(["1/4"] * 8)
    r = Rest(g[3].x + 15, 100.0, 1, F(1, 4))
    f, kind = fit(sorted(g + [r], key=lambda c: c.x), 2)
    assert kind == 2 and f[id(r)] == F(8, 9) and f[id(g[0])] == F(8, 9)


def test_p035_a_rest_outside_the_run_is_not_part_of_it():
    g = beamed(["1/4"] * 8)
    r = Rest(g[-1].x + 30, 100.0, 1, F(1, 4))
    f, kind = fit(g + [r], 2)
    assert kind == 2 and id(r) not in f


def number(x, y=0.0, hand=0):
    return Mark("tuplet_number", float(x), float(y), 0.9, 0, hand)


def with_heads(chords, ys):
    heads = []
    for c, y in zip(chords, ys):
        c.heads = [len(heads)]
        heads.append(Head(c.x, float(y), "black", False, 0.9))
    return heads


def test_dev9_00227_a_number_nearer_to_plain_chords_than_to_any_beam_is_of_a_bracket():
    g = beamed(["1/4"] * 3, x0=100, dx=30)
    plain = [chord(100, 4, True, hand=2), chord(130, 4, True, hand=2), chord(160, 4, True, hand=2)]
    heads = with_heads(g + plain, [100, 100, 100, 300, 300, 300])
    near_beam, near_plain = rhythm._numbers(g + plain, [number(130, 120), number(130, 280)], SP, heads)
    assert not near_beam.free and near_beam.beam == 1
    assert near_plain.free


def test_dev9_00227_a_number_with_no_beam_over_it_is_of_a_bracket():
    plain = [chord(100, 4, True), chord(130, 4, True)]
    assert rhythm._numbers(plain, [number(115)], SP, with_heads(plain, [100, 100]))[0].free


def test_p057_a_number_goes_to_the_group_of_its_own_pentagrama():
    """A beam from the other pentagrama stands right under it, but a group of its own hand covers its x."""
    own = beamed(["1/4"] * 3, x0=100, dx=30, beam=1, hand=1)
    other = beamed(["1/4"] * 3, x0=170, dx=30, beam=2, hand=2)
    m = rhythm._numbers(own + other, [number(180, hand=1)], SP)[0]
    assert m.beam == 1


def test_dev9_00225_of_two_groups_of_its_hand_a_number_takes_the_one_it_stands_in_the_middle_of():
    a = beamed(["1/4"] * 3, x0=100, dx=30, beam=1)
    b = beamed(["1/4"] * 3, x0=175, dx=30, beam=2)
    assert rhythm._numbers(a + b, [number(165, hand=1)], SP)[0].beam == 1
    assert rhythm._numbers(a + b, [number(175, hand=1)], SP)[0].beam == 2


def test_dev9_00182_a_number_off_the_middle_of_a_group_marks_the_three_around_it():
    line = beamed(["1/4"] * 5)
    f, kind = fit(line, 1, [rhythm._Number(line[1].x, 1, False, 1)])
    assert kind == 1 and f == {id(c): F(2, 3) for c in line[:3]}


def test_dev9_00182_a_number_in_the_middle_of_the_group_marks_it_all():
    line = beamed(["1/4"] * 5)
    f, kind = fit(line, 1, [rhythm._Number(line[2].x, 1, False, 1)])
    assert kind == 1 and f == {id(c): F(4, 5) for c in line}


def test_dev9_a_bracket_takes_the_three_chords_under_its_number():
    a, b, c, d = line = [chord(100, 2, True), chord(200, 4, True), chord(240, 4, True), chord(280, 4, True)]
    assert rhythm._bracket(line, rhythm._Number(240.0, 0, True), SP) == [b, c, d]


def test_dev9_of_two_triplets_a_number_could_mark_it_marks_the_one_it_stands_in_the_middle_of():
    a, b, c, d = line = [chord(100, 4, True), chord(140, 4, True), chord(180, 4, True), chord(220, 4, True)]
    assert rhythm._bracket(line, rhythm._Number(180.0, 0, True), SP) == [b, c, d]


def test_dev9_a_bracket_can_be_two_chords_a_negra_and_a_corchea():
    a, b, c = line = [chord(100, 2, True), chord(200, 4, True), chord(240, 8, True)]
    assert rhythm._bracket(line, rhythm._Number(220.0, 0, True), SP) == [b, c]


def test_dev9_a_bracket_has_no_beam_no_small_note_and_stands_on_its_hand():
    a, b, c = line = [chord(100, 4, True), chord(140, 4, True), chord(180, 4, True)]
    assert rhythm._bracket(line, rhythm._Number(140.0, 0, True), SP) == line
    assert rhythm._bracket(line, rhythm._Number(140.0, 2, True), SP) is None
    assert rhythm._bracket(line, rhythm._Number(400.0, 0, True), SP) is None
    b.small = True
    assert rhythm._bracket(line, rhythm._Number(140.0, 0, True), SP) is None
    b.small, b.beam = False, 1
    assert rhythm._bracket(line, rhythm._Number(140.0, 0, True), SP) is None


def test_dev9_00052_a_second_line_can_start_late_with_no_rest_printed():
    a, b = chord(100, 2, True), chord(300, 4, True)
    st = [[a], [b]]
    cols = rhythm._columns([a, b], SP)
    factors: dict = {}
    rhythm._lay(st, 0, 2, F(0), F(2), cols, {}, factors, set(), lambda x: x / 200 - 0.5, SP)
    assert (a.time, b.time) == (F(0), F(1)) and not factors


def test_dev9_00052_printed_near_its_chord_it_does_not_start_late():
    a, b = chord(100, 2, True), chord(120, 4, True)
    st = [[a], [b]]
    cols = rhythm._columns([a, b], SP)
    rhythm._lay(st, 0, 2, F(0), F(2), cols, {}, {}, set(), lambda x: 0.0, SP)
    assert b.time != F(1)


def bars_of(*lines):
    """Bars of one line each, as ``votes`` wants them."""
    out_s, out_l = [], []
    for line in lines:
        cols = rhythm._columns(line, SP)
        out_s.append([rhythm._steps(line, cols)])
        out_l.append([line])
    return out_s, out_l


def test_dev9_no_chord_is_longer_than_its_bar():
    """Two bars that read 2 by a missed note, and one chord of 3: a bar of 2 can not hold it."""
    steps, lines = bars_of([chord(100, 4, True), chord(140, 4, True)], [chord(100, 4, True), chord(140, 4, True)], [chord(100, 2, True)])
    lines[2][0][0].dots = 1
    got = rhythm.votes(steps, lines)
    assert got[F(2)] == 0 and rhythm._bar_length(got, None) == F(3)


def test_dev9_a_tuplet_of_long_notes_is_not_longer_than_its_bar():
    """The notes of a tuplet are shorter than they look."""
    trip = beamed(["2", "2", "2"])
    steps, lines = bars_of(trip)
    assert rhythm.votes(steps, lines)[F(3, 2)] >= 0


# ------------------------------------------------------------------ round of agents 1: ties, rests, beams


def tied(heads, stems, curve, marks=()):
    r, _, _ = page(heads, stems, CLEFS + list(marks), curve=curve)
    return r


def two_heads(step=4, x0=300, x1=440):
    a, b = head(x0, 0, step), head(x1, 0, step)
    return [a, b], [(x0 + 10, 40, a.y, [0], True), (x1 + 10, 40, b.y, [1], True)]


def assembly_strands(m, stub):
    from aitu_backend.omr import assembly

    return assembly._strands(m, stub)


def test_p013_two_curves_that_cross_are_read_as_their_arcs():
    m = np.zeros((40, 200), bool)
    for x in range(200):
        m[20 + int(15 * np.sin(x / 200 * 2 * np.pi)), x] = True
        m[20 - int(15 * np.sin(x / 200 * 2 * np.pi)), x] = True
    m[:, :4] = m[:, -4:] = False
    got = assembly_strands(m, 5.0)
    assert len(got) >= 4 and all(a < b for a, b, _, _ in got)


def test_p063_a_curve_with_no_branch_has_no_strands():
    m = np.zeros((10, 50), bool)
    m[4:6, 3:47] = True
    assert assembly_strands(m, 5.0) == []


def test_p063_a_burr_on_a_curve_is_no_arc():
    m = np.zeros((20, 60), bool)
    m[10:12, 2:58] = True
    m[6:10, 30:32] = True  # a burr: it leaves the curve and ends
    m[6:8, 32:35] = True
    assert assembly_strands(m, 5.0) == [(2, 58, 10.5, 10.5)]


def test_p013_the_arc_of_a_tie_that_touches_a_long_slur_is_still_a_tie():
    heads, stems = two_heads()
    y = int(heads[0].y) - 14
    curve = np.zeros((600, W), bool)
    curve[y - 1:y + 2, 306:434] = True
    for x in range(200, 540):
        yy = y - 30 + (x - 200) * 60 // 340  # a slur that crosses it, from far left to far right
        curve[yy - 1:yy + 2, x] = True
    r = tied(heads, stems, curve)
    assert len(r.sheet.notes) == 1 and len(r.ties) == 1


def chain(curve, x0, y, n, piece, gap):
    for k in range(n):
        x = x0 + k * (piece + gap)
        curve[y - 1:y + 2, x:x + piece] = True


def test_e06_an_arc_cut_in_short_pieces_by_stems_and_lines_is_one_arc():
    heads, stems = two_heads()
    curve = np.zeros((600, W), bool)
    chain(curve, 305, int(heads[0].y) - 14, 5, 13, 11)
    r = tied(heads, stems, curve)
    assert len(r.ties) == 1


def test_dev9_a_row_of_specks_is_no_arc():
    heads, stems = two_heads()
    curve = np.zeros((600, W), bool)
    chain(curve, 305, int(heads[0].y) - 14, 5, 13, 18)  # every gap is short enough, but paper is the most of the way
    r = tied(heads, stems, curve)
    assert not r.ties and len(r.sheet.notes) == 2


def test_e06_an_arc_starts_at_the_edge_of_a_chord_with_a_second():
    """The left head of the second has its arc start right of the whole chord, too far from that head alone."""
    a, a2, b = head(300, 0, 4), head(322, 0, 3), head(460, 0, 4)
    curve = np.zeros((600, W), bool)
    arc(curve, 336, 452, int(a.y) - 14)
    r = tied([a, a2, b], [(311, 40, a.y, [0, 1], True), (470, 40, b.y, [2], True)], curve)
    assert len(r.ties) == 1


def test_e06_an_arc_ends_at_the_edge_of_a_chord_with_a_second():
    a, b, b2 = head(300, 0, 4), head(438, 0, 3), head(460, 0, 4)  # the right head of the second holds the key of the first chord
    curve = np.zeros((600, W), bool)
    arc(curve, 308, 424, int(a.y) - 14)
    r = tied([a, b, b2], [(310, 40, a.y, [0], True), (449, 40, b.y, [1, 2], True)], curve)
    assert len(r.ties) == 1


def three_heads_two_arcs(ya, yb):
    a = [head(300, 0, s) for s in (2, 4, 6)]
    b = [head(440, 0, s) for s in (2, 4, 6)]
    curve = np.zeros((600, W), bool)
    arc(curve, 316, 430, ya)
    arc(curve, 316, 430, yb)
    r = tied(a + b, [(311, 40, a[2].y, [0, 1, 2], True), (451, 40, b[2].y, [3, 4, 5], True)], curve)
    return r


def test_dev9_one_arc_ties_one_head():
    r = three_heads_two_arcs(int(y_of(0, 3)), int(y_of(0, 5)))
    assert len(r.ties) == 2 and len(r.sheet.notes) == 4


def test_dev9_two_arcs_that_are_both_nearest_to_one_head_tie_two_heads():
    r = three_heads_two_arcs(int(y_of(0, 3.6)), int(y_of(0, 4.4)))
    assert len(r.ties) == 2


def rest_mark(cls, y=200.0):
    return Mark(cls, 200.0, y, 0.9, 0)


def rest_length(height, width=20, cls="rest_32"):
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    ps = staffs()
    ps.no_lines[int(200 - height / 2):int(200 + height / 2), 200 - width // 2:200 + width // 2] = 0
    sym = PageSymbols([], [], [], [rest_mark(cls)], [], [], 0.5 * SP)
    s = assembly._System(0, ps, sym, [0, 1], np.zeros((600, W), bool), None, assembly.PageState())
    return s.rests()[0].length


def test_p035_a_rest_of_four_hooks_is_counted_on_the_ink():
    assert rest_length(5.0 * SP) == F(1, 16)


def test_p035_a_rest_of_three_hooks_stays_a_fusa():
    assert rest_length(3.8 * SP) == F(1, 8)


def test_p035_ink_touching_a_rest_counts_as_read():
    assert rest_length(5.0 * SP, width=int(3.5 * SP)) == F(1, 8)


def span_of(second):
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    mask = np.zeros((600, W), bool)
    mask[50:60, 200:300] = True
    if second:
        mask[70:80, second[0]:second[1]] = True
    sym = PageSymbols([], [], [], [], [], [], 0.5 * SP)
    s = assembly._System(0, staffs(), sym, [0, 1], mask, None, assembly.PageState())
    return s._span_count(200.0, 55.0, 300.0, 55.0, True, 10.0)


def test_dev9_verovio_two_full_beams_are_two():
    assert span_of((200, 300)) == 2


def test_dev9_verovio_a_short_beam_over_most_of_the_span_is_no_second_beam():
    assert span_of((200, 270)) == 1
    assert span_of((230, 300)) == 1


# ------------------------------------------------------------------ round of agents 2: what the merge of the speed patch and of ``Head.cue`` adds


def test_speed_opencv_closes_grows_and_numbers_as_scipy_does_also_at_the_edges():
    import pytest
    from scipy import ndimage

    pytest.importorskip("cv2")
    r = np.random.default_rng(1)
    for _ in range(50):
        h, w = r.integers(1, 60, 2).tolist()
        m = r.random((h, w)) < r.choice([0.1, 0.4, 0.7])
        for n in (3, 4, 5, 6, 7):
            assert np.array_equal(symbols._close_down(m, n), ndimage.binary_closing(m, structure=np.ones((n, 1), bool)))
        assert np.array_equal(symbols._grown(m), ndimage.binary_dilation(m))
        assert np.array_equal(symbols._labels(m)[0], ndimage.label(m, structure=np.ones((3, 3), bool))[0])


def test_speed_the_holes_of_a_digit_are_counted_with_a_corner_of_paper_outside():
    ink = np.zeros((600, W), bool)
    dots(ink)
    number_at(ink, "8")
    ink[60:62, 72:74] = False  # a cut corner of the digit is paper of the outside, no hole
    assert symbols.octavas_of(ink, octava_page())[0].octaves == 1


def test_regression_00049_a_head_small_to_the_network_and_in_its_ink_on_a_big_beam_is_marked():
    hs = size_group([1.29, 0.97, 1.27, 1.24], [False, True, False, False], width=1.5)
    assert [h.small for h in hs] == [False] * 4 and [h.cue for h in hs] == [False, True, False, False]


def test_regression_00049_a_big_head_of_little_ink_is_not_marked():
    hs = size_group([1.29, 0.97, 1.27, 1.24], [False, False, True, False], width=1.5)
    assert not any(h.cue for h in hs)


def bar_with_cue(lengths, cue_at):
    line = beamed(lengths)
    line[cue_at].cue = True
    return line, line[cue_at]


def test_regression_00049_the_bar_is_full_without_it_so_it_is_a_decoration_note():
    line, g = bar_with_cue(["1/2", "1/2", "1/2", "1/2"], 1)
    rhythm.solve(line, [], [], [], SP, F(3, 2), [], 800.0, fixed=True)
    assert g.small and g.grace and g.time == line[2].time == F(1, 2)


def test_dev9_00034_the_bar_needs_it_so_it_is_a_note_of_the_line():
    line, g = bar_with_cue(["1/2", "1/2", "1/2", "1/2"], 1)
    rhythm.solve(line, [], [], [], SP, F(2), [], 800.0, fixed=True)
    assert not g.small and not g.grace and g.time == F(1, 2)


def test_regression_00049_a_marked_head_on_a_page_becomes_a_decoration_note():
    from aitu_backend.omr.assembly import PageState

    hs = [head(200, 0, 6), head(300, 0, 4), head(400, 0, 6)]
    hs[1].cue = True
    r, _, _ = page(hs, [(h.x + 10, 40, h.y, [i], True) for i, h in enumerate(hs)], CLEFS, state=PageState(bar_length=F(2)))
    assert [bool(n.grace) for n in sorted(r.sheet.notes, key=lambda n: n.at[0])] == [False, True, False]


# ------------------------------------------------------------------ round of agents 2: bar length, figures


def test_dev9_six_corcheas_that_add_up_to_a_meter_give_no_vote_as_a_tuplet():
    steps, lines = bars_of(beamed(["1/2"] * 6))
    got = rhythm.votes(steps, lines)
    assert got[F(3)] == 1 and got[F(2)] == 0


def test_dev9_a_line_that_is_no_meter_as_printed_votes_with_its_usual_ratio():
    steps, lines = bars_of(beamed(["1/4"] * 9))  # 9/4 as printed, 2 as 9 in 8
    assert rhythm.votes(steps, lines)[F(2)] == 1


def test_dev9_00214_a_tie_of_votes_goes_to_the_line_with_more_chords():
    two = [chord(100, 4, True), chord(140, 4, True)]
    three = [chord(100 + 40 * k, 8, True) for k in range(6)]
    steps, lines = bars_of(two, three)
    got = rhythm.votes(steps, lines)
    assert got[F(2)] == got[F(3)] and got["chords", F(3)] == 6 and rhythm._bar_length(got, None) == F(3)


def test_dev9_00214_a_tie_of_votes_and_of_chords_goes_to_the_shorter_bar():
    a, b = chord(100, 4, True), chord(140, 4, True)
    c, d = chord(100, 4, True), chord(140, 4, True)
    c.dots = d.dots = 1
    steps, lines = bars_of([a, b], [c, d])
    assert rhythm._bar_length(rhythm.votes(steps, lines), None) == F(2)


def test_dev9_00016_a_speck_read_as_a_dot_makes_a_line_too_long():
    line = beamed(["3/4", "1/2", "1/2", "1/2"])
    steps = repaired(line, 2)
    assert line[0].dots == 0 and rhythm._sum(steps, {}) == F(2)


def test_dev9_00016_two_specks_go_together():
    line = beamed(["3/4", "3/4", "1/2"])
    repaired(line, F(3, 2))
    assert [c.dots for c in line] == [0, 0, 0]


def test_dev9_00016_a_dot_with_its_short_note_on_the_beam_is_real():
    line = beamed(["3/4", "1/4", "1/2", "1/2"])
    repaired(line, F(7, 4))
    assert line[0].dots == 1


def test_dev9_00016_a_dot_with_no_beam_is_real():
    a, b = chord(100, 8, True), chord(140, 8, True)
    a.dots = 1
    repaired([a, b], 1)
    assert a.dots == 1


def test_dev9_00016_a_dot_that_does_not_make_the_line_add_up_is_given_back():
    line = beamed(["3/4", "1/2", "1/2", "1/2"])
    repaired(line, 1)
    assert line[0].dots == 1


def bare_line(bare=True):
    a, b, c = chord(100, 4, True), chord(140, 8, True), chord(180, 4, True)
    b.set_level(1)
    b.bare = bare
    return [a, b, c], b


def test_dev9_00020_a_digit_read_as_the_flag_of_a_lone_stem_goes_when_the_bar_asks():
    line, b = bare_line()
    repaired(line, 3)
    assert (b.level, b.figure) == (0, 4)


def test_dev9_00020_a_flag_the_network_saw_stays():
    line, b = bare_line(bare=False)
    repaired(line, 3)
    assert (b.level, b.figure) == (1, 8)


def test_dev9_00020_a_lone_stem_keeps_its_figure_when_the_bar_does_not_ask():
    line, b = bare_line()
    repaired(line, 4)
    assert (b.level, b.figure) == (1, 8)


def system_of(marks=(), heads=(), stems=(), mask=None, ps=None, state=None):
    from aitu_backend.omr import assembly
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import staffs

    sym = PageSymbols(list(heads), list(stems), [], list(marks), [], [], 0.5 * SP)
    return assembly._System(0, ps or staffs(), sym, [0, 1], np.zeros((600, W), bool) if mask is None else mask, None, state or assembly.PageState())


def prepared(hs, stems, mask=None):
    s = system_of(CLEFS, hs, stems, mask)
    for k, st in enumerate(stems):
        for i in st.heads:
            hs[i].stems.append(k)
    s.prepare()
    return s.chord_list


def one_stem(**kw):
    h = head(200, 0, 6)
    return [h], [Stem(210.0, 40.0, h.y, [0], up=True, **kw)]


def test_dev9_00020_a_figure_from_the_ink_alone_or_from_short_beams_is_bare():
    assert prepared(*one_stem(flags=1, ink_flags=True))[0].bare
    assert prepared(*one_stem(levels=(0, 1)))[0].bare


def test_dev9_00020_a_flag_of_the_network_is_not_bare():
    assert not prepared(*one_stem(flags=1))[0].bare


def test_p025_the_two_stems_of_one_line_are_not_bare():
    a, b = head(190, 0, 5), head(210, 0, 6)
    cs = prepared([a, b], [Stem(200.0, 20.0, 250.0, [0, 1], levels=(0, 1), up=True)])
    assert len(cs) == 2 and not any(c.bare for c in cs)


def test_dev9_00020_a_flag_found_in_the_ink_says_so():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    flag(ink)
    symbols.flags_in_ink(heads, stems, [], ink, 20.0, free_page())
    assert stems[0].flags and stems[0].ink_flags


def dotted_bar(x0, beam_id, dotted):
    a, b, c, d = beamed(["3/4" if dotted else "1/2", "1/4", "3/4" if dotted else "1/2", "1/4"], x0=x0, beam=beam_id)
    for x, lv in ((a, 1), (b, 2), (c, 1), (d, 2)):
        levels(x, lv, 1)
    return [a, b, c, d]


def test_dev9_00224_the_dotted_figures_of_a_system_are_its_pairs_of_levels():
    assert rhythm._dotted_pairs(dotted_bar(100, 1, True)[1::-1]) == {(1, 2)}  # in any order: the dot stands on the left one


def test_dev9_00224_a_pair_with_no_dot_or_with_a_full_beam_proves_no_figure():
    assert not rhythm._dotted_pairs(dotted_bar(100, 1, False))
    line = dotted_bar(100, 1, True)
    for c in line:
        c.span_level = 2
    assert not rhythm._dotted_pairs(line)


def test_dev9_00224_two_beams_make_no_pair():
    a, b, c, d = line = dotted_bar(100, 1, True)
    b.beam = d.beam = 2
    assert not rhythm._dotted_pairs(line)


def test_dev9_00224_another_bar_of_the_system_proves_the_lost_dots():
    first, second = dotted_bar(100, 1, True), dotted_bar(400, 2, False)
    for c in first:
        c.bar = 0
    for c in second:
        c.bar = 1
    rhythm.solve(first + second, [], [], [], SP, F(2), [300.0], 800.0, fixed=True)
    assert [c.lost_dot for c in second] == [True, False, True, False]


def test_dev9_00224_with_no_such_figure_in_the_system_no_dot_is_lost():
    first, second = dotted_bar(100, 1, False), dotted_bar(400, 2, False)
    for c in second:
        c.bar = 1
    rhythm.solve(first + second, [], [], [], SP, F(2), [300.0], 800.0, fixed=True)
    assert not any(c.lost_dot for c in first + second)


def merged_strokes(ink, n):
    """Three strokes all along the stem, and ``n`` in the columns next to it, where flags merge."""
    ink[195:199, 105:125] = ink[211:215, 105:125] = ink[227:231, 105:125] = True
    ink[190:240, 105:112] = False
    for k in range(n):
        ink[195 + 8 * k:199 + 8 * k, 105:112] = True


def test_p060_five_strokes_in_some_column_hint_at_a_flag_more():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=3)
    merged_strokes(ink, 5)
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert stems[0].more_flags and stems[0].flags == 3


def test_p060_four_strokes_in_some_column_hint_at_nothing():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=3)
    merged_strokes(ink, 4)
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert not stems[0].more_flags


def test_dev9_00266_a_sure_fourth_flag_is_no_hint():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=3)
    strokes(ink, 5, top=192)
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert stems[0].flags == 4 and not stems[0].more_flags


def hinted(n, hint=True):
    line = [chord(100 + 40 * k, 8, True) for k in range(n)] + [chord(400, 4, True)]
    for c in line[:n]:
        c.set_level(1)
        c.more_flags = hint
    return line


def test_dev9_00266_a_hinted_flag_comes_when_the_bar_asks():
    line = hinted(1)
    repaired(line + [chord(500, 4, True)], F(9, 4))
    assert (line[0].level, line[0].figure) == (2, 16)


def test_dev9_00266_two_hinted_flags_come_together():
    line = hinted(2)
    repaired(line, F(3, 2))
    assert [c.figure for c in line[:2]] == [16, 16]


def test_dev9_00266_a_hint_that_does_not_make_the_bar_add_up_changes_nothing():
    line = hinted(2)
    repaired(line, 1)
    assert [c.level for c in line[:2]] == [1, 1]


def test_dev9_00266_with_no_hint_no_flag_comes():
    line = hinted(2, hint=False)
    repaired(line, F(3, 2))
    assert [c.level for c in line] == [1, 1, 0]


def test_dev9_00266_a_lone_stem_takes_the_hint_of_its_ink():
    h, st = one_stem(flags=3, more_flags=True)
    assert prepared(h, st)[0].more_flags
    h, st = one_stem(flags=3)
    assert not prepared(h, st)[0].more_flags


def test_dev9_00266_a_stem_on_a_beam_does_not():
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 56)
    hs = [head(190, 0, 6), head(250, 0, 6)]
    cs = prepared(hs, [Stem(200.0, 50.0, hs[0].y, [0], levels=(0, 1), up=True, more_flags=True), Stem(260.0, 50.0, hs[1].y, [1], levels=(1, 0), up=True, more_flags=True)], mask)
    assert all(c.beam is not None and not c.more_flags for c in cs)


# ------------------------------------------------------------------ round of agents 2: key signatures


def flats(steps, x0=60, staff=0):
    return [sign("acc_flat", x0 + 20 * k, staff, s) for k, s in enumerate(steps)]


def natural(x, step, score, staff=0):
    return Mark("acc_natural", float(x), y_of(staff, step), score, staff)


def row_of(signs, marks=()):
    got, key = system_of(list(signs) + list(marks))._row(0, list(signs), 40.0, "G2", 400.0)
    return len(got), key


def test_dev9_00163_an_unsure_natural_inside_a_row_is_a_sign_of_the_row_misread():
    a, b, c = flats([4, 1, 2])
    c.x = 120.0
    assert row_of([a, b, natural(100, 5, 0.4), c]) == (4, -4)


def test_e05_a_sure_natural_after_the_row_is_the_sign_of_a_note():
    a, b, c = flats([4, 1, 2])
    c.x = 120.0
    assert row_of([a, b, natural(100, 5, 0.9), c]) == (2, -2)


def test_dev9_00163_an_unsure_natural_does_not_start_a_row():
    assert row_of([natural(60, 4, 0.4)] + flats([1, 5], 80)) == (0, 0)


def test_dev9_00162_a_row_stops_at_the_time_signature():
    assert row_of(flats([4, 1, 5, 2]), [Mark("timesig", 110.0, y_of(0, 4), 0.9, 0)]) == (3, -3)


def test_dev9_00162_the_time_signature_of_the_other_pentagrama_or_one_before_the_row_stops_nothing():
    assert row_of(flats([4, 1, 5, 2]), [Mark("timesig", 110.0, y_of(1, 4), 0.9, 1)]) == (4, -4)
    assert row_of(flats([4, 1, 5, 2]), [Mark("timesig", 30.0, y_of(0, 4), 0.9, 0)]) == (4, -4)


def clef_at(hand, x):
    return "G2" if hand == 1 else "F4"


def test_dev9_00196_a_row_of_three_signs_between_two_heads_can_change_the_key_with_no_barline():
    s = system_of(flats([4, 1, 5], 320), [head(300, 0, 6), head(420, 0, 6)])
    assert s._rows_with_no_barline(set(), [300.0, 420.0]) == [302.0]


def test_dev9_00196_two_signs_or_three_on_two_pentagramas_are_the_signs_of_notes():
    heads = [head(300, 0, 6), head(420, 0, 6)]
    assert not system_of(flats([4, 1], 320), heads)._rows_with_no_barline(set(), [300.0, 420.0])
    assert not system_of(flats([4, 1], 320) + flats([6], 320, 1), heads)._rows_with_no_barline(set(), [300.0, 420.0])


def test_dev9_00196_signs_already_used_or_marks_of_another_kind_do_not_count():
    heads = [head(300, 0, 6), head(420, 0, 6)]
    row = flats([4, 1, 5], 320)
    assert not system_of(row, heads)._rows_with_no_barline({id(row[2])}, [300.0, 420.0])
    assert not system_of(row[:2] + [Mark("dot", 360.0, 100.0, 0.9, 0)], heads)._rows_with_no_barline(set(), [300.0, 420.0])


def both_rows():
    return flats([4, 1, 5], 320) + flats([6, 3, 7], 320, 1)


def test_dev9_00196_with_no_barline_the_key_changes_on_a_row_in_both_pentagramas():
    s = system_of(both_rows(), [head(300, 0, 6), head(420, 0, 6)])
    got, taken = s.key_changes([], clef_at, [])
    assert got == [(302.0, -3)] and len(taken) == 6


def test_dev9_00196_a_barline_at_the_start_of_the_system_is_no_barline():
    s = system_of(both_rows(), [head(300, 0, 6), head(420, 0, 6)])
    assert s.key_changes([], clef_at, [50.0])[0] == [(302.0, -3)]


def test_dev9_00196_with_no_barline_a_row_in_one_pentagrama_changes_nothing_but_after_a_barline_it_does():
    s = system_of(flats([4, 1, 5], 320), [head(300, 0, 6), head(420, 0, 6)])
    assert s.key_changes([], clef_at, [])[0] == []
    assert s.key_changes([], clef_at, [310.0])[0] == [(310.0, -3)]


def cancelling_naturals():
    return [natural(520, 4, 0.9), natural(540, 1, 0.9), natural(520, 6, 0.9, 1), natural(540, 3, 0.9, 1)]


def test_dev9_naturals_cancel_the_key_this_system_starts_with():
    r, _, _ = page([head(300, 0, 4), head(900, 0, 4)], marks=CLEFS + flats([4, 1]) + flats([6, 3], 60, 1) + cancelling_naturals(), bars=[500])
    assert names(r) == ["Bb4", "B4"]


def test_dev9_naturals_do_not_cancel_the_key_of_the_system_before():
    from aitu_backend.omr.assembly import PageState

    s = system_of(cancelling_naturals(), [head(300, 0, 4), head(900, 0, 4)], state=PageState(key=-2))
    assert s.key_changes([], clef_at, [500.0], 0)[0] == []
    assert s.key_changes([], clef_at, [500.0], -2)[0] == [(500.0, 0)]


# ------------------------------------------------------------------ round of agents 2: staff lines, signs with no bars


def test_dev9_00204_a_flat_piece_along_a_staff_line_is_that_line():
    s = system_of()
    assert s._on_a_line(300.0, y_of(0, 2), 3) and s._on_a_line(300.0, y_of(1, 4), 3) and s._on_a_line(300.0, y_of(0, 2.2), 3)


def test_dev9_00204_in_a_space_tall_or_off_the_pentagrama_it_is_no_staff_line():
    s = system_of()
    assert not s._on_a_line(300.0, y_of(0, 3), 3)
    assert not s._on_a_line(300.0, y_of(0, 2.5), 3)
    assert not s._on_a_line(300.0, y_of(0, 2), 12)
    assert not s._on_a_line(300.0, y_of(0, -2), 3)
    assert not s._on_a_line(300.0, y_of(0, 10), 3)


def line_row(step):
    return int(y_of(0, step))


def test_dev9_00204_an_arc_along_a_line_ties_no_head_on_a_line():
    heads, stems = two_heads(step=2)
    curve = np.zeros((600, W), bool)
    arc(curve, 306, 434, line_row(0))
    assert not tied(heads, stems, curve).ties


def test_dev9_00204_nor_does_a_chain_of_pieces_along_a_line():
    heads, stems = two_heads(step=2)
    curve = np.zeros((600, W), bool)
    chain(curve, 305, line_row(0), 5, 13, 11)
    assert not tied(heads, stems, curve).ties


def test_dev9_00204_nor_a_piece_along_a_line_that_forks_where_the_print_breaks_it():
    heads, stems = two_heads(step=2)
    curve = np.zeros((600, W), bool)
    y = line_row(0)
    arc(curve, 306, 340, y)
    arc(curve, 380, 434, y)
    curve[y - 3:y - 1, 307:380] = curve[y + 2:y + 4, 340:380] = True  # thicker over its start, so its strand and the whole curve end at two heights
    assert not tied(heads, stems, curve).ties


def test_dev9_00009_a_head_in_a_space_can_have_its_arc_along_a_line():
    heads, stems = two_heads(step=3)
    curve = np.zeros((600, W), bool)
    arc(curve, 306, 434, line_row(2))
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_00204_a_curved_arc_over_a_head_on_a_line_is_a_tie():
    heads, stems = two_heads(step=2)
    curve = np.zeros((600, W), bool)
    for x in range(306, 434):
        y = 108 - int(14 * (1 - ((x - 370) / 64) ** 2))  # its middle lies on the top line, but it is no flat piece
        curve[y - 1:y + 2, x] = True
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_00204_a_chain_that_leaves_the_line_is_an_arc():
    heads, stems = two_heads(step=2)
    curve = np.zeros((600, W), bool)
    y = line_row(0)
    chain(curve, 305, y, 2, 13, 11)
    chain(curve, 353, y + 5, 3, 13, 11)
    assert len(tied(heads, stems, curve).ties) == 1


def two_systems_page(first_marks, first_heads, second_bars):
    """A real page of two systems: the first one as given, the second with one head and these barlines."""
    from aitu_backend.omr import assembly
    from aitu_backend.omr.staffs import PageStaffs, StaffSystem
    from aitu_backend.omr.symbols import PageSymbols
    from test_omr_assembly import pentagrama

    ps = PageStaffs((800, W), SP, 2.0, [pentagrama(t) for t in (100.0, 300.0, 450.0, 620.0)], [StaffSystem([0, 1], "run", 10), StaffSystem([2, 3], "run", 10)])
    ps.no_lines = np.full((800, W), 255, np.uint8)
    other = Head(300.0, 450.0 + 6 * SP / 2, "black", False, 0.9, 2, 6, width=1.15)
    clefs = [Mark("clef_g", 30.0, 510.0, 0.9, 2), Mark("clef_f", 30.0, 640.0, 0.9, 3)]
    sym = PageSymbols(list(first_heads) + [other], [], [], CLEFS + clefs + list(first_marks), [(x, 450.0, 700.0) for x in second_bars], [], 0.5 * SP)
    systems, _ = assembly.read_page(ps, sym, np.zeros((800, W), bool))
    return sorted((n for n in systems[0].notes), key=lambda n: n.at[0])


def repeated_f(sharp_x=270):
    return [sign("acc_sharp", sharp_x, 0, 7)], [head(300, 0, 7), head(500, 0, 7)]


def test_dev9_00143_on_a_page_with_no_barline_a_sign_holds_only_for_its_note():
    marks, heads = repeated_f()
    assert [n.alter for n in two_systems_page(marks, heads, [])] == [1, 0]


def test_cadenza_in_a_system_with_no_barline_the_strict_rule_holds_when_the_page_has_barlines():
    marks, heads = repeated_f()
    assert [n.alter for n in two_systems_page(marks, heads, [700.0])] == [1, 1]


def test_dev9_00143_a_barline_at_the_start_of_a_system_makes_no_bar():
    marks, heads = repeated_f()
    assert [n.alter for n in two_systems_page(marks, heads, [50.0])] == [1, 0]


def test_dev9_00143_with_no_barline_the_key_signature_still_holds():
    heads = [head(300, 0, 4), head(500, 0, 4)]
    r, _, _ = page(heads, marks=CLEFS + flats([4]) + flats([6], 60, 1))
    assert names(r) == ["Bb4", "Bb4"]


# ------------------------------------------------------------------ round of agents 3 (v6): time


def own(lines, length, numbers=()):
    from collections import Counter

    steps = []
    for line in lines:
        steps.append(rhythm._steps(line, rhythm._columns(line, SP)))
    return rhythm._own_length(lines, steps, list(numbers), length, SP, Counter())


def negras(n, x0=100, dx=40, hand=1):
    return [chord(x0 + dx * k, 4, True, hand=hand) for k in range(n)]


def test_dev9_00165_two_lines_that_add_up_to_one_meter_say_the_length_of_their_bar():
    assert own([negras(3), negras(3, hand=2)], F(4)) == F(3)


def test_dev9_00165_a_bar_of_its_own_length_reaches_the_solved_bars():
    s = rhythm.solve(negras(3) + negras(3, hand=2), [], [], [], SP, F(4), [], 800.0, fixed=True)
    assert s.bar_lengths == [F(3)]


def test_dev9_00165_a_line_that_says_the_length_of_the_page_keeps_it():
    assert own([negras(3), negras(3, hand=2), negras(2, hand=2)], F(2)) == F(2)


def test_dev9_00165_one_line_or_two_that_differ_prove_nothing():
    assert own([negras(3)], F(4)) == F(4)
    assert own([negras(3), negras(2, hand=2)], F(4)) == F(4)
    assert own([negras(3), negras(3, hand=2)], None) is None


def test_dev9_00165_a_sum_that_is_no_meter_proves_nothing():
    a, b = negras(1) + beamed(["3/4"], x0=200), negras(1, hand=2) + beamed(["3/4"], x0=200, hand=2, beam=2)
    assert own([a, b], F(4)) == F(4)


def test_ballades_a_line_longer_than_the_claimed_length_shows_it_is_not_the_bar():
    assert own([negras(3), negras(3, hand=2), negras(5, hand=2)], F(2)) == F(2)


def triplet_line(hand=1, beam_id=1):
    return negras(2, hand=hand) + beamed(["1/2"] * 3, x0=200, dx=30, beam=beam_id, hand=hand)


def test_dev9_00165_a_printed_number_counts_in_the_sum_of_a_line():
    line = triplet_line()
    assert own([line, negras(3, hand=2)], F(4), [rhythm._Number(230.0, 1, False, 1)]) == F(3)


def test_dev9_00165_a_group_with_no_number_counts_as_printed():
    assert own([triplet_line(), negras(3, hand=2)], F(4)) == F(4)


def seg_of(*lengths):
    return [[c] for c in beamed(lengths, beam=None)]


def wrong(seg, over, x_of=None):
    return rhythm._wrong_steps(seg, F(over), F(0), x_of, {})


def test_dev9_a_step_that_loses_one_flag_explains_a_line_too_long():
    assert wrong(seg_of("1/4", "1"), "1/2") == {1: F(1, 2)}


def test_dev9_of_two_steps_that_can_lose_a_flag_the_print_says_which():
    seg = seg_of("1", "1")
    assert wrong(seg, "1/2") == {1: F(1, 2)}  # nothing to measure against: the last one
    assert wrong(seg, "1/2", lambda x: 0.5 if x > 100 else 0.0) == {0: F(1, 2)}  # the second note stands at 1/2
    assert wrong(seg, "1/2", lambda x: 1.0 if x > 100 else 0.0) == {1: F(1, 2)}


def test_dev9_a_flag_comes_before_a_held_note():
    assert wrong(seg_of("3/4", "1"), "1/2") == {1: F(1, 2)}


def test_dev9_a_flag_comes_before_a_dot():
    assert wrong(seg_of("3/4", "1/2"), "1/4") == {1: F(1, 4)}


def test_dev9_of_two_steps_that_fit_the_print_equally_the_last_one():
    assert wrong(seg_of("1", "1"), "1/2", lambda x: 0.75 if x > 100 else 0.0) == {1: F(1, 2)}


def test_dev9_a_note_read_three_times_too_long_is_held():
    assert wrong(seg_of("3/4"), "1/2") == {0: F(1, 2)}


def test_dev9_two_figures_when_no_one_of_them_can_lose_it_all():
    assert wrong(seg_of("1/2", "1/2"), "1/2") == {0: F(1, 4), 1: F(1, 4)}


def test_dev9_a_dot_read_on_a_note_is_the_last_thing_tried():
    assert wrong(seg_of("3/4"), "1/4") == {0: F(1, 4)}
    assert wrong(seg_of("3/4", "1"), "1/4") == {0: F(1, 4)}


def test_dev9_a_line_too_short_gains_a_flag_or_a_dot():
    assert wrong(seg_of("1/4", "1"), "-1/4") == {0: F(-1, 4)}
    assert wrong(seg_of("1/2"), "-1/4") == {0: F(-1, 4)}


def test_dev9_what_no_figure_explains_stays_open():
    assert wrong(seg_of("1/2"), "1/8") == {}


def laid(lengths, t1, x_of=None, pin=False, beam_id=None):
    line = beamed(lengths, beam=beam_id)
    st = [[c] for c in line]
    if pin:
        st.append([chord(900, 4, True)])
    cols = rhythm._columns([c for s in st for c in s], SP)
    factors: dict = {}
    rhythm._lay(st, 0, len(line), F(0), F(t1), cols, {}, factors, set(), x_of, SP)
    return [c.time for c in line], factors


def test_dev9_a_wrong_step_loses_its_time_and_the_rest_keep_their_lengths():
    times, factors = laid(["1", "1", "1"], "5/2", pin=True)
    assert times == [F(0), F(1), F(2)] and not factors
    times, factors = laid(["1", "1", "1"], "5/2", lambda x: (x - 100) / 60, pin=True)  # printed with the first one short
    assert times == [F(0), F(1, 2), F(3, 2)] and not factors


def test_dev9_a_part_nothing_explains_is_squeezed_between_two_pins():
    times, factors = laid(["1", "1", "1"], "27/10", pin=True)
    assert times == [F(0), F(9, 10), F(9, 5)] and set(factors.values()) == {F(9, 10)}


def test_dev9_a_part_nothing_explains_at_the_end_of_the_bar_keeps_its_lengths():
    times, factors = laid(["1", "1", "1"], "27/10")
    assert times == [F(0), F(1), F(2)] and not factors


def test_p051_one_long_run_takes_any_ratio():
    times, factors = laid(["1/2"] * 7, "3", beam_id=1)
    assert set(factors.values()) == {F(6, 7)} and times[1] == F(3, 7)


def test_p051_seven_notes_under_one_beam_are_one_run_and_fewer_or_two_beams_are_not():
    seg = [[c] for c in beamed(["1/2"] * 7)]
    assert rhythm._one_run(seg)
    assert not rhythm._one_run(seg[:6])
    seg[3][0].beam = 2
    assert not rhythm._one_run(seg)
    assert not rhythm._one_run([[c] for c in beamed(["1/2"] * 7, beam=None)])


def test_p073_small_notes_played_in_time_are_a_run_with_their_rests():
    seg = [[c] for c in beamed(["1/2"] * 2, beam=None)]
    for s in seg:
        s[0].run = True
    assert rhythm._one_run(seg + [[Rest(300.0, 100.0, 1, F(1))]])
    assert not rhythm._one_run(seg + [[chord(300, 4, True)]])


def test_dev9_no_number_and_mixed_figures_is_a_figure_read_wrong_and_no_tuplet():
    line = beamed(["1/2", "1/2", "1/4"])
    assert fit(line, 1) == ({}, 3)


def test_dev9_with_a_number_mixed_figures_are_a_tuplet():
    line = beamed(["1/2", "1/2", "1/4"])
    f, kind = fit(line, 1, [rhythm._Number(line[1].x, 1, False, 1)])
    assert kind == 1 and set(f.values()) == {F(4, 5)}


def test_dev9_with_no_number_equal_figures_are_still_a_tuplet():
    f, kind = fit(beamed(["1/2"] * 3), 1)
    assert kind == 1 and set(f.values()) == {F(2, 3)}


def test_polonaises_a_long_note_of_a_line_that_does_not_add_up_moves_no_barline():
    s = rhythm.solve(negras(3) + [chord(100, 2, True, hand=2), chord(180, 2, True, hand=2)], [], [], [], SP, F(3), [], 800.0, fixed=True)
    assert s.bar_lengths == [F(3)]


def test_polonaises_with_no_line_that_adds_up_the_bar_is_as_long_as_it_reads():
    s = rhythm.solve([chord(100, 2, True), chord(180, 2, True)], [], [], [], SP, F(3), [], 800.0, fixed=True)
    assert s.bar_lengths == [F(4)]


def test_polonaises_a_chord_that_starts_past_the_bar_says_a_barline_is_missing():
    s = rhythm.solve(negras(3) + negras(5, hand=2), [], [], [], SP, F(3), [], 800.0, fixed=True)
    assert s.bar_lengths == [F(5)]


def test_dev9_a_short_beam_counted_twice_loses_one_of_them():
    a, b = beamed(["1/8", "1/2"])
    levels(a, 3, 1)
    levels(b, 1, 1)
    repaired([a, b], F(3, 4))
    assert a.level == 2


# ------------------------------------------------------------------ round of agents 3: beams and stems


def tip_system(mask):
    return system_of(mask=mask)


def test_polonaises_every_band_of_a_stem_end_stays_possible_the_outermost_first():
    mask = np.zeros((600, W), bool)
    mask[100:110, 190:210] = True
    mask[118:128, 190:210] = True
    s = tip_system(mask)
    st = Stem(200.0, 100.0, 300.0)
    assert s._beam_ends(st, True, 10.0) == [105.0, 123.0]
    assert s._beam_end(st, True, 10.0) == 105.0
    st = Stem(200.0, 40.0, 128.0)
    assert s._beam_ends(st, False, 10.0) == [122.0, 104.0]


def test_dev9_00214_the_inner_band_is_the_one_on_the_far_side_of_the_tip():
    mask = np.zeros((600, W), bool)
    mask[100:110, 190:210] = True
    mask[118:128, 190:210] = True
    s = tip_system(mask)
    assert s._beam_end(Stem(200.0, 100.0, 300.0), True, 10.0, inner=True) == 122.0
    assert s._beam_end(Stem(200.0, 40.0, 128.0), False, 10.0, inner=True) == 105.0


def test_dev9_00104_a_thin_stem_can_stop_short_of_the_end_of_its_beam():
    mask = np.zeros((600, W), bool)
    mask[80:90, 190:205] = True
    mask[310:320, 190:205] = True
    s = tip_system(mask)
    assert s._beam_ends(Stem(200.0, 100.0, 300.0), True, 10.0) == [84.0]
    assert s._beam_ends(Stem(200.0, 100.0, 300.0), False, 10.0) == [315.0]


def test_p069_a_beam_that_goes_on_past_a_stem_belongs_to_other_stems():
    mask = np.zeros((600, W), bool)
    mask[80:90, 150:250] = True
    assert tip_system(mask)._beam_ends(Stem(200.0, 100.0, 300.0), True, 10.0) == [105.0]


def beam_pair(hs, stems, mask):
    cs = prepared(hs, stems, mask)
    return cs


def test_polonaises_an_accent_on_the_end_of_a_stem_leaves_the_beam_further_in():
    mask = np.zeros((600, W), bool)
    mask[100:110, 190:212] = True  # the accent, thick as a beam
    mask[120:130, 200:262] = True
    hs = [head(190, 0, 6), head(250, 0, 6)]
    a, b = prepared(hs, [Stem(200.0, 100.0, hs[0].y, [0], levels=(0, 1), up=True), Stem(260.0, 120.0, hs[1].y, [1], levels=(1, 0), up=True)], mask)
    assert a.beam is not None and a.beam == b.beam


def test_polonaises_stems_of_two_beams_look_at_their_outermost_band_only():
    mask = np.zeros((600, W), bool)
    mask[100:110, 190:212] = True
    mask[120:130, 200:262] = True
    hs = [head(190, 0, 6), head(250, 0, 6)]
    a, b = prepared(hs, [Stem(200.0, 100.0, hs[0].y, [0], levels=(0, 2), up=True), Stem(260.0, 120.0, hs[1].y, [1], levels=(2, 0), up=True)], mask)
    assert a.beam is None


def test_dev9_00214_stems_from_both_sides_meet_on_the_outermost_beam_of_one():
    mask = np.zeros((600, W), bool)
    mask[100:110, 200:262] = True
    mask[120:130, 200:262] = True
    a, b = head(190, 0, 6), head(270, 0, -6)
    cs = prepared([a, b], [Stem(200.0, 100.0, a.y, [0], levels=(0, 2), up=True), Stem(260.0, b.y, 130.0, [1], levels=(2, 0), up=False)], mask)
    assert cs[0].beam is not None and cs[0].beam == cs[1].beam


def small_stems(dx, levels_=((0, 1), (1, 0)), small=True, mask=None):
    hs = [head(190, 0, 6, small=small, width=0.99), head(190 + dx, 0, 6, small=small, width=0.99)]
    return prepared(hs, [Stem(200.0, 50.0, hs[0].y, [0], levels=levels_[0], up=True), Stem(200.0 + dx, 50.0, hs[1].y, [1], levels=levels_[1], up=True)], mask)


def span_mask(rows=(50, 60)):
    mask = np.zeros((600, W), bool)
    mask[rows[0]:rows[1], 200:262] = True
    return mask


def test_etudes_small_notes_of_a_run_stand_closer_than_big_ones():
    a, b = small_stems(15, mask=span_mask())
    assert a.beam is not None and a.beam == b.beam
    a, b = small_stems(15, small=False, mask=span_mask())
    assert a.beam is None


def test_etudes_small_stems_too_close_are_no_beam_either():
    a, b = small_stems(10, mask=span_mask())
    assert a.beam is None


def test_etudes_the_beams_of_small_notes_are_thin_so_one_band_can_be_two():
    assert small_stems(40, mask=span_mask((50, 64)))[0].level == 2
    assert small_stems(40, small=False, mask=span_mask((50, 64)))[0].level == 1


def cross_staff(flags=0, ink=False, on_second=False):
    mask = np.zeros((600, W), bool)
    mask[210:220, 200:262] = True
    a, b = head(210, 0, 6), head(250, 1, 2)
    one = {"flags": flags, "ink_flags": ink}
    return prepared([a, b], [Stem(200.0, a.y, 220.0, [0], levels=(0, 1), up=False, **({} if on_second else one)), Stem(260.0, 210.0, b.y, [1], levels=(1, 0), up=True, **(one if on_second else {}))], mask)


def test_etudes_a_stem_with_its_own_flag_only_touches_the_beam_of_the_other_hand():
    assert cross_staff(flags=1)[0].beam is None
    assert cross_staff(flags=1, on_second=True)[0].beam is None


def test_etudes_in_one_hand_a_stem_with_a_flag_can_stand_on_a_beam():
    mask = span_mask()
    hs = [head(190, 0, 6), head(250, 0, 6)]
    a, b = prepared(hs, [Stem(200.0, 50.0, hs[0].y, [0], levels=(0, 1), flags=1, up=True), Stem(260.0, 50.0, hs[1].y, [1], levels=(1, 0), up=True)], mask)
    assert a.beam is not None and a.beam == b.beam


def test_etudes_a_stem_with_no_flag_or_a_flag_of_the_ink_alone_joins_the_other_hand():
    a, b = cross_staff()
    assert a.beam is not None and a.beam == b.beam
    a, b = cross_staff(flags=1, ink=True)
    assert a.beam is not None and a.beam == b.beam


def test_nocturnes_a_stem_of_the_other_hand_with_its_own_flag_does_not_cut_a_beam():
    mask = np.zeros((600, W), bool)
    mask[50:60, 200:302] = True
    a, m, b = head(190, 0, 6), head(240, 1, 2), head(290, 0, 6)
    cs = prepared([a, m, b], [Stem(200.0, 50.0, a.y, [0], levels=(0, 1), up=True), Stem(250.0, 50.0, m.y, [1], flags=1, up=True), Stem(300.0, 50.0, b.y, [2], levels=(1, 0), up=True)], mask)
    assert cs[0].beam is not None and cs[0].beam == [c for c in cs if c.hand == 1][1].beam


def beam_rows(rows=(170, 180), x0=60, x1=160):
    mask = np.zeros((500, 300), bool)
    mask[rows[0]:rows[1], x0:x1] = True
    return mask


def pieces(heads, stems, mask):
    return symbols.stems_in_pieces(heads, list(stems), mask, 20.0)


def test_dev9_00067_a_piece_at_a_beam_in_line_with_a_head_is_its_stem():
    got = pieces([black()], [Stem(111.0, 170.0, 255.0)], beam_rows())
    assert [(s.x, s.top, s.bottom) for s in got] == [(111.0, 170.0, 300.0)]


def test_dev9_00067_a_piece_under_a_head_is_the_stem_down_of_that_head():
    got = pieces([black()], [Stem(89.0, 345.0, 430.0)], beam_rows((420, 430)))
    assert [(s.x, s.top, s.bottom) for s in got] == [(89.0, 300.0, 430.0)]


def test_dev9_00067_the_pieces_between_head_and_beam_join_in_one_stem():
    got = pieces([black()], [Stem(111.0, 170.0, 215.0), Stem(111.0, 250.0, 302.0)], beam_rows())
    assert [(s.top, s.bottom) for s in got] == [(170.0, 302.0)]


def test_dev9_00067_a_gap_too_long_is_no_stem():
    s = Stem(111.0, 170.0, 245.0)
    assert pieces([black()], [s], beam_rows()) == [s]


def test_dev9_00067_a_piece_with_a_head_of_its_own_is_the_stem_of_that_head():
    s = Stem(111.0, 170.0, 255.0)
    assert pieces([black(), black(100.0, 230.0)], [s], beam_rows()) == [s]


def test_dev9_00067_a_head_with_its_beam_or_beside_a_stem_that_passes_it_has_nothing_to_find():
    s, over = Stem(111.0, 170.0, 302.0), Stem(111.0, 100.0, 150.0)
    assert pieces([black()], [over, s], beam_rows() | beam_rows((100, 110))) == [over, s]
    mine, passing = Stem(111.0, 240.0, 302.0), Stem(113.0, 250.0, 340.0)
    assert pieces([black()], [mine, passing], beam_rows((205, 215), x1=112)) == [mine, passing]


def test_dev9_00067_a_small_head_or_a_half_head_has_no_such_stem():
    s = Stem(111.0, 170.0, 255.0)
    assert pieces([black(small=True)], [s], beam_rows()) == [s]
    assert pieces([black(kind="half")], [s], beam_rows()) == [s]


def test_dev9_00104_the_piece_of_a_head_stops_under_the_end_of_a_beam():
    got = pieces([black()], [Stem(111.0, 240.0, 302.0)], beam_rows((205, 215), x1=112))
    assert [(s.top, s.bottom) for s in got] == [(205.0, 302.0)]


def test_dev9_00104_a_beam_can_end_there_from_the_other_side_with_all_its_beams():
    mask = beam_rows((205, 215), x0=110, x1=200) | beam_rows((190, 200), x0=110, x1=200)
    got = pieces([black()], [Stem(111.0, 240.0, 302.0)], mask)
    assert [(s.top, s.bottom) for s in got] == [(190.0, 302.0)]


def test_dev9_00104_a_beam_that_goes_on_past_the_piece_is_not_its_end():
    s = Stem(111.0, 240.0, 302.0)
    assert pieces([black()], [s], beam_rows((205, 215))) == [s]


def test_dev9_00067_the_page_finds_the_stem_of_a_head_in_pieces():
    stem, beams = np.zeros((600, W), bool), np.zeros((600, W), bool)
    stem[160:245, 201:203] = True
    beams[160:170, 150:260] = True
    sym = read_symbols_of({"head_black": [(190.0, 290.0, 0.9)]}, beams.copy(), stem=stem, beam=beams)
    assert sym.heads[0].stems


def test_variations_a_stroke_of_the_barline_mask_that_crosses_no_pentagrama_is_a_stem():
    from test_omr_assembly import staffs

    bars = np.zeros((600, W), bool)
    bars[190:290, 100:102] = True
    bars[95:185, 200:202] = True
    bars[120:150, 300:302] = True
    got = symbols.stems_in_bars(np.zeros((600, W), bool), bars, staffs(), SP)
    assert got[200, 100] and not got[120, 200] and got[130, 300]


def test_variations_the_page_takes_a_long_stem_from_the_barline_mask():
    bars = np.zeros((600, W), bool)
    bars[190:272, 200:202] = True
    assert read_symbols_of({"head_black": [(190.0, 270.0, 0.9)]}, barline=bars).heads[0].stems


def test_variations_the_stems_of_the_network_stay():
    from test_omr_assembly import staffs

    stems = np.zeros((600, W), bool)
    stems[10:20, 400] = True
    assert symbols.stems_in_bars(stems, np.zeros((600, W), bool), staffs(), SP)[15, 400]


def test_dev9_00155_a_stem_tip_on_a_ledger_and_the_rest_of_a_slanting_beam_past_it():
    ps = ledger_page()
    beam_mask = np.zeros((600, W), bool)
    beam_mask[195:205, 241:250] = True
    assert symbols.beams_on_ledgers([], [Stem(205.0, 200.0, 300.0)], ps, 20.0, beam_mask)[200, 220]
    beam_mask = np.zeros((600, W), bool)
    beam_mask[195:205, 190:199] = True
    assert symbols.beams_on_ledgers([], [Stem(235.0, 200.0, 300.0)], ps, 20.0, beam_mask)[200, 220]


def test_dev9_00155_the_page_gives_its_beams_to_the_ledgers():
    ps = ledger_page()
    ps.no_ledgers = ps.no_lines.copy()
    stem, beams = np.zeros((600, W), bool), np.zeros((600, W), bool)
    stem[200:290, 205:207] = True
    beams[195:205, 241:250] = True
    assert symbols.read_symbols(maps_of({}, stem=stem, beam=beams), ps, beams.copy()).extra_beams[200, 220]


def test_dev9_00155_with_no_stem_tip_or_no_beam_past_it_a_ledger_stays():
    ps = ledger_page()
    beam_mask = np.zeros((600, W), bool)
    beam_mask[195:205, 241:250] = True
    assert not symbols.beams_on_ledgers([], [], ps, 20.0, beam_mask).any()
    assert not symbols.beams_on_ledgers([], [Stem(205.0, 240.0, 300.0)], ps, 20.0, beam_mask).any()
    assert not symbols.beams_on_ledgers([], [Stem(205.0, 200.0, 300.0)], ps, 20.0, np.zeros((600, W), bool)).any()
    assert not symbols.beams_on_ledgers([], [Stem(205.0, 200.0, 300.0)], ps, 20.0).any()


# ------------------------------------------------------------------ round of agents 3: ties


def parabola(curve, x0, x1, y_end, rise):
    """An arc from ``x0`` to ``x1``: its ends on row ``y_end``, its middle ``rise`` rows higher (lower with a negative one)."""
    mid, half = (x0 + x1) / 2, (x1 - x0) / 2
    for x in range(x0, x1):
        y = y_end - int(round(rise * (1 - ((x - mid) / half) ** 2)))
        curve[y - 1:y + 2, x] = True


def slant(curve, x0, x1, y0, y1):
    for x in range(x0, x1):
        y = y0 + (y1 - y0) * (x - x0) // (x1 - x0)
        curve[y - 1:y + 2, x] = True


def blank():
    return np.zeros((600, W), bool)


def over_a_note(middle_up=False, more=(), bar=None):
    """Two heads of one key under an arc, with a negra of another key between them."""
    from aitu_backend.omr.assembly import PageState

    a, m, b = head(300, 0, 4), head(380, 0, 2), head(440, 0, 4)
    stems = [(310, 40, a.y, [0], True), (390, 40, m.y, [1], True) if middle_up else (370, m.y, 200, [1], False), (450, 40, b.y, [2], True)]
    hs = [a, m, b]
    for x in more:
        hs.append(head(x, 0, 6))
        stems.append((x + 10, 40, hs[-1].y, [len(hs) - 1], True))
    curve = blank()
    parabola(curve, 306, 434, int(a.y) - 12, 12)
    r, _, _ = page(hs, stems, CLEFS, curve=curve, state=PageState(bar_length=bar) if bar else None)
    return r


def test_dev9_00204_an_arc_over_a_note_of_its_line_is_a_slur():
    r = over_a_note()
    assert not r.ties and len(r.sheet.notes) == 3


def test_dev9_00167_a_bar_that_does_not_add_up_says_nothing_about_where_a_note_ends():
    assert len(over_a_note(more=[600], bar=F(3)).ties) == 1


def test_polonaises_a_chord_of_the_line_between_two_heads_shows_a_slur_even_then():
    assert not over_a_note(middle_up=True, more=[600], bar=F(3)).ties


def test_dev9_00204_the_other_line_of_music_can_move_under_a_tie():
    a, d = head(300, 0, 4, kind="half"), head(300, 0, 7)
    m = head(380, 0, 6)
    b, e = head(440, 0, 4), head(440, 0, 7)
    stems = [(310, 40, a.y, [0], True), (290, d.y, 260, [1], False), (370, m.y, 260, [2], False), (450, 40, b.y, [3], True), (430, e.y, 260, [4], False)]
    curve = blank()
    parabola(curve, 306, 434, int(a.y) - 12, 12)
    r, _, _ = page([a, d, m, b, e], stems, CLEFS, curve=curve)
    assert len(r.ties) == 1


def curve_system(curve):
    s = system_of()
    s.curve_mask = curve
    return s


def test_dev9_the_bulge_of_an_arc_is_counted_away_from_its_heads():
    curve = blank()
    parabola(curve, 306, 434, 120, 14)
    s = curve_system(curve)
    assert 12 <= s._bulge(306, 434, 120.0, 120.0, -20.0) <= 15
    assert -15 <= s._bulge(306, 434, 120.0, 120.0, 20.0) <= -12


def test_dev9_a_straight_piece_has_no_bulge_and_no_ink_none():
    curve = blank()
    arc(curve, 306, 434, 120)
    assert abs(curve_system(curve)._bulge(306, 434, 120.0, 120.0, -20.0)) <= 1
    assert curve_system(blank())._bulge(306, 434, 120.0, 120.0, -20.0) == 0.0


def test_dev9_the_bulge_is_read_on_the_curve_it_expects_of_two_in_a_column():
    curve = blank()
    arc(curve, 306, 434, 120)
    arc(curve, 306, 434, 112)
    arc(curve, 306, 434, 97)
    arc(curve, 306, 434, 138)
    assert curve_system(curve)._bulge(306, 434, 120.0, 120.0, -20.0) == 8


def test_dev9_curve_past_a_head_at_its_height_goes_on():
    curve = blank()
    arc(curve, 270, 285, 120)
    s = curve_system(curve)
    assert s._goes_on(300.0, 120.0, -1)
    assert not s._goes_on(300.0, 120.0, 1)
    assert not s._goes_on(300.0, 160.0, -1)
    far = blank()
    arc(far, 250, 262, 120)
    assert not curve_system(far)._goes_on(300.0, 120.0, -1)


def test_dev9_a_straight_piece_off_the_middle_of_the_gap_is_part_of_a_slur():
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 288, 413, int(heads[0].y) - 14)
    assert not tied(heads, stems, curve).ties


def test_dev9_with_a_bulge_it_is_a_tie():
    heads, stems = two_heads()
    curve = blank()
    parabola(curve, 288, 413, int(heads[0].y) - 14, 12)
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_a_straight_piece_in_the_middle_is_a_tie_that_shows_only_its_top():
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 306, 434, int(heads[0].y) - 14)
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_a_straight_piece_whose_curve_goes_on_past_a_head_is_part_of_a_slur():
    for piece in ((266, 286), (454, 474)):
        heads, stems = two_heads()
        curve = blank()
        y = int(heads[0].y) - 14
        arc(curve, 306, 434, y)
        arc(curve, *piece, y)
        assert not tied(heads, stems, curve).ties


def test_dev9_an_arc_with_a_bulge_can_have_a_slur_beyond_it():
    heads, stems = two_heads()
    curve = blank()
    y = int(heads[0].y) - 14
    parabola(curve, 306, 434, y, 12)
    arc(curve, 266, 286, y)
    assert len(tied(heads, stems, curve).ties) == 1


def tied_key(rise):
    """An arc between the two heads of a third: it belongs to the head it curves away from."""
    a, a2, b, b2 = head(300, 0, 4), head(300, 0, 6), head(440, 0, 4), head(440, 0, 6)
    curve = blank()
    parabola(curve, 306, 434, int(y_of(0, 5)), rise)
    r, _, _ = page([a, a2, b, b2], [(310, 40, a2.y, [0, 1], True), (450, 40, b2.y, [2, 3], True)], CLEFS, curve=curve)
    return [t.midi for t in r.ties]


def test_dev9_an_arc_that_curves_up_ties_the_head_under_it_and_one_that_curves_down_the_head_over_it():
    assert tied_key(12) == [67]
    assert tied_key(-12) == [71]


def test_dev9_00079_a_curve_that_climbs_is_a_slur():
    heads, stems = two_heads()
    curve = blank()
    y = int(heads[0].y)
    slant(curve, 306, 434, y - 20, y + 20)
    assert not tied(heads, stems, curve).ties


def test_dev9_00193_a_long_tie_can_climb_a_little():
    heads, stems = two_heads()
    curve = blank()
    y = int(heads[0].y)
    slant(curve, 306, 434, y - 14, y + 14)
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_00079_a_short_tie_can_climb_as_much_as_a_level_one():
    heads, stems = two_heads(x1=350)
    curve = blank()
    y = int(heads[0].y)
    slant(curve, 306, 344, y - 17, y - 5)
    assert len(tied(heads, stems, curve).ties) == 1


def stack(rows):
    a = [head(300, 0, s) for s in (2, 4, 6)]
    b = [head(440, 0, s) for s in (2, 4, 6)]
    curve = blank()
    for y in rows:
        arc(curve, 316, 430, y)
    return tied(a + b, [(311, 40, a[2].y, [0, 1, 2], True), (451, 40, b[2].y, [3, 4, 5], True)], curve)


def test_dev9_00259_as_many_arcs_as_keys_each_key_has_its_arc_however_far_the_stack_pushes_it():
    r = stack([96, 110, 124])
    assert len(r.ties) == 3 and len(r.sheet.notes) == 3


def test_dev9_00259_an_arc_of_a_stack_can_stand_past_the_limit_of_a_tie():
    assert len(stack([84, 96, 110]).ties) == 3


def test_dev9_00259_arcs_too_close_are_no_rows_of_a_stack():
    assert len(stack([96, 104, 124]).ties) == 2


def test_dev9_00259_an_arc_too_far_from_every_head_is_no_part_of_a_stack():
    assert len(stack([68, 82, 96]).ties) == 1


def test_p078_one_arc_far_from_a_lone_head_is_no_stack():
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 306, 434, int(heads[0].y) - 35)
    assert not tied(heads, stems, curve).ties


def test_dev9_an_arc_that_shows_only_its_top_stands_in_the_middle_of_the_gap():
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 335, 405, int(heads[0].y) - 14)
    assert len(tied(heads, stems, curve).ties) == 1


def test_dev9_the_top_of_an_arc_off_the_middle_or_too_far_from_its_chords_is_no_tie():
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 327, 401, int(heads[0].y) - 14)
    assert not tied(heads, stems, curve).ties
    heads, stems = two_heads()
    curve = blank()
    arc(curve, 350, 390, int(heads[0].y) - 14)
    assert not tied(heads, stems, curve).ties


def test_dev9_the_top_of_an_arc_is_nearly_all_ink():
    heads, stems = two_heads(x1=470)
    curve = blank()
    chain(curve, 331, int(heads[0].y) - 14, 5, 13, 11)
    assert not tied(heads, stems, curve).ties
    heads, stems = two_heads(x1=470)
    curve = blank()
    chain(curve, 333, int(heads[0].y) - 14, 6, 13, 5)
    assert len(tied(heads, stems, curve).ties) == 1


def broken_arc(y, gap):
    heads, stems = two_heads(step=3)
    curve = blank()
    arc(curve, 306, 350, y)
    arc(curve, 350 + gap, 434, y)
    return tied(heads, stems, curve)


def test_barcarolle_an_arc_along_a_line_can_have_a_longer_gap():
    assert len(broken_arc(line_row(2), 30).ties) == 1


def test_barcarolle_off_a_line_or_with_a_gap_longer_still_the_pieces_stay_apart():
    assert not broken_arc(line_row(2) + 6, 30).ties
    assert not broken_arc(line_row(2), 44).ties


def passing(middle=None, end=None):
    """Heads 0 and 1 are the ends of the arc; the chord of head 2 stands between them."""
    hs = [head(300, 0, 4), head(440, 0, 4), head(370, 0, 2)]
    s = system_of(heads=hs)
    a = Chord([0], 1, 300.0, up=True)
    b = Chord([1], 1, 440.0, up=True)
    a.time, b.time = F(0), F(2)
    m = Chord([2], 1, 370.0, up=True)
    m.time = F(1)
    for k, v in (middle or {}).items():
        setattr(m, k, v)
    for k, v in (end or {}).items():
        setattr(b, k, v)
        setattr(a, k, v)
    return s._passes_chord([a, b, m], 0, 1)


def test_polonaises_a_chord_of_the_line_between_the_ends_is_passed():
    assert passing()


def test_polonaises_a_chord_of_the_other_line_of_hand_or_a_small_note_is_not():
    assert not passing({"up": False})
    assert not passing({"hand": 2})
    assert not passing({"small": True})


def test_polonaises_a_chord_that_sounds_with_the_end_of_the_tie_does_not_stand_between():
    assert not passing({"time": F(2)})


def test_polonaises_a_chord_beside_an_end_does_not_stand_between():
    assert not passing({"x": 310.0})
    assert not passing({"x": 430.0})


def test_polonaises_ends_with_no_stem_say_nothing():
    assert not passing({"up": None}, {"up": None})


def test_polonaises_ends_on_two_lines_say_nothing():
    hs = [head(300, 0, 4), head(440, 0, 4), head(370, 0, 2)]
    a, b, m = Chord([0], 1, 300.0, up=True), Chord([1], 1, 440.0, up=False), Chord([2], 1, 370.0, up=True)
    a.time, b.time, m.time = F(0), F(2), F(1)
    assert not system_of(heads=hs)._passes_chord([a, b, m], 0, 1)


def fs_tie(marks, more=(), bars=()):
    heads, stems = two_heads(step=7)
    for x in more:
        heads.append(head(x, 0, 7))
        stems.append((x + 10, 40, heads[-1].y, [len(heads) - 1], True))
    curve = blank()
    parabola(curve, 306, 434, int(heads[0].y) - 14, 12)
    r, _, _ = page(heads, stems, CLEFS + list(marks), bars=list(bars), curve=curve)
    return r


def test_dev9_a_curve_with_another_sign_on_its_end_is_a_slur():
    r = fs_tie([sign("acc_sharp", 415, 0, 7)])
    assert not r.ties and names(r) == ["F4", "F#4"]


def test_dev9_a_tied_head_with_the_sign_of_its_key_stays_tied():
    r = fs_tie([sign("acc_sharp", 270, 0, 7), sign("acc_sharp", 415, 0, 7)])
    assert len(r.ties) == 1 and names(r) == ["F#4"]


def test_dev9_a_courtesy_sign_on_a_tied_head_lasts_to_the_barline():
    r = fs_tie([sign("acc_sharp", 270, 0, 7), sign("acc_sharp", 415, 0, 7)], more=[600], bars=[370])
    assert len(r.ties) == 1 and names(r) == ["F#4", "F#4"]


def test_dev9_with_no_sign_a_tied_head_leaves_the_next_bar_as_it_is():
    r = fs_tie([sign("acc_sharp", 270, 0, 7)], more=[600], bars=[370])
    assert len(r.ties) == 1 and names(r) == ["F#4", "F4"]


# ------------------------------------------------------------------ round of agents 3: signs, bars


def decoration_in_bar(marks):
    h1, g, h2 = head(200, 0, 7), head(340, 0, 7, small=True), head(450, 0, 7)
    r, _, _ = page([h1, g, h2], [], CLEFS + list(marks), bars=[360])
    return [n.alter for n in sorted(r.sheet.notes, key=lambda n: n.at[0])], r


def test_preludes_a_decoration_note_takes_the_signs_of_the_bar_it_is_printed_in():
    got, r = decoration_in_bar([sign("acc_sharp", 170, 0, 7)])
    assert got == [1, 1, 0] and any(n.grace for n in r.sheet.notes)


def test_polonaises_its_own_sign_ends_at_the_barline_after_it():
    assert decoration_in_bar([sign("acc_sharp", 315, 0, 7)])[0] == [0, 1, 0]


def test_preludes_a_decoration_note_with_no_chord_in_the_next_bar_of_its_hand_keeps_the_bar_it_is_printed_in():
    h1, g, lh, h2 = head(200, 0, 7), head(340, 0, 7, small=True), head(450, 1, 4), head(650, 0, 4)
    r, _, _ = page([h1, g, lh, h2], [], CLEFS + [sign("acc_sharp", 170, 0, 7)], bars=[360, 550])
    assert [n.alter for n in sorted(r.sheet.notes, key=lambda n: n.at[0])][:2] == [1, 1]


def key_rows(first, second, key, sharp=False):
    from aitu_backend.omr.assembly import PageState

    marks = CLEFS + flats(first) + flats(second, 60, 1)
    if sharp:
        marks = CLEFS + [sign("acc_sharp", 60, 0, 0)] + flats(second, 60, 1)
    s = system_of(marks, [head(300, 0, 6), head(300, 1, 2)], state=PageState(key=key))
    return s.start_key({1: "G2", 2: "F4"}, s.clef_marks())


def test_concerto_two_key_rows_that_differ_with_the_key_in_force_explaining_both():
    key, used = key_rows([4], [6, 3], -3)
    assert key == -3 and len(used) == 3


def test_concerto_two_rows_that_agree_show_a_change_of_key():
    assert key_rows([4, 1], [6, 3], -3)[0] == -2


def test_concerto_rows_that_differ_with_no_key_in_force_take_the_longer_one():
    assert key_rows([4], [6, 3], 0)[0] == -2


def test_concerto_a_row_longer_than_the_key_in_force_is_a_new_key():
    assert key_rows([4], [6, 3], -1)[0] == -2


def test_concerto_rows_of_the_other_family_are_no_missed_signs():
    assert key_rows([], [6, 3], 3, sharp=True)[0] == -2


def arpeggio_page(wide, rows=(95, 190)):
    from test_omr_assembly import staffs

    ps = staffs()
    ps.no_lines[rows[0]:rows[1], 500:500 + wide] = 0
    return system_of(ps=ps)


def test_p050_a_thick_stroke_in_one_pentagrama_is_an_arpeggio():
    s = arpeggio_page(10)
    assert s._arpeggio(505.0, 95.0, 190.0)
    s.sym.barlines = [(505.0, 95.0, 190.0)]
    assert s.barlines() == []


def test_p073_a_thin_stroke_in_one_pentagrama_is_a_barline():
    s = arpeggio_page(3)
    assert not s._arpeggio(501.0, 95.0, 190.0)
    s.sym.barlines = [(501.0, 95.0, 190.0)]
    assert s.barlines() == [501.0]


def test_p050_a_thick_stroke_across_both_pentagramas_is_a_final_barline():
    assert not arpeggio_page(10, (95, 385))._arpeggio(505.0, 95.0, 385.0)


def test_p073_ink_that_touches_a_thin_barline_at_a_few_rows_does_not_make_it_thick():
    s = arpeggio_page(3)
    s.ps.no_lines[140:150, 495:515] = 0
    assert not s._arpeggio(501.0, 95.0, 190.0)


def test_p073_a_head_beside_a_thin_barline_does_not_count_in_its_width():
    s = arpeggio_page(3)
    s.ps.no_lines[95:190, 505:515] = 0  # paper between the two: only the run of the line counts
    assert not s._arpeggio(501.0, 95.0, 190.0)


def test_p050_a_page_with_no_print_with_no_lines_has_no_arpeggio():
    s = arpeggio_page(10)
    s.ps.no_lines = None
    assert not s._arpeggio(505.0, 95.0, 190.0)


# ------------------------------------------------------------------ round of agents 3: heads


def on_a_beam_end(score=0.4, mask_it=True, far=True, top=55.0, kind="black", small=False):
    h = head(190, 0, -4, kind=kind, small=small)
    h.score, h.stems = score, [0]
    other = head(190, 0, 6 if far else 0)
    other.stems = [0]
    mask = np.zeros((600, W), bool)
    if mask_it:
        mask[55:65, 180:200] = True
    s = system_of(CLEFS, [h, other], [Stem(200.0, top, other.y, [0, 1], up=True)], mask)
    return 0 in s.head_ids


def test_barcarolle_the_thick_start_of_a_beam_at_the_far_end_of_a_stem_is_no_head():
    assert not on_a_beam_end()


def test_barcarolle_a_sure_head_stays():
    assert on_a_beam_end(score=0.9)


def test_barcarolle_a_head_off_the_beam_or_near_its_heads_or_inside_the_stem_stays():
    assert on_a_beam_end(mask_it=False)
    assert on_a_beam_end(far=False)
    assert on_a_beam_end(top=20.0)


def test_barcarolle_a_small_head_or_a_half_head_is_no_end_of_a_beam():
    assert on_a_beam_end(kind="half")
    assert on_a_beam_end(small=True, score=0.7)


def whole_on_ink(rows, cols):
    from test_omr_assembly import staffs

    ps = staffs()
    ps.no_ledgers = np.full((600, W), 255, np.uint8)
    for r, c in zip(rows, cols):
        ps.no_ledgers[r[0]:r[1], c[0]:c[1]] = 0
    return 0 in system_of(CLEFS, [head(300, 0, 4, kind="whole")], ps=ps).head_ids


def test_p063_a_hollow_in_tall_narrow_ink_is_a_sign():
    assert not whole_on_ink([(120, 162)], [(292, 308)])


def test_variations_a_whole_head_that_a_tie_touches_is_tall_ink_and_wide():
    assert whole_on_ink([(120, 162), (138, 142)], [(292, 308), (270, 330)])


def test_p063_a_low_head_stays():
    assert whole_on_ink([(132, 148)], [(290, 310)])


def side_by_side(b, a=None):
    a = a or head(300, 0, 4, kind="whole")
    cs = system_of(CLEFS, [a, b]).chords()
    return [c.x for c in cs]


def test_rondeaus_heads_with_no_stem_on_a_second_stand_on_one_place():
    assert side_by_side(head(322, 0, 5, kind="whole")) == [300.0, 300.0]


def test_rondeaus_heads_too_far_a_third_or_two_pentagramas_or_two_sizes_stand_where_they_stand():
    assert side_by_side(head(345, 0, 5, kind="whole")) == [300.0, 345.0]
    assert side_by_side(head(322, 0, 6, kind="whole")) == [300.0, 322.0]
    assert side_by_side(head(322, 1, 5, kind="whole")) == [300.0, 322.0]
    assert side_by_side(head(322, 0, 5, small=True), head(300, 0, 4)) == [300.0, 322.0]


def half_on_stem(beam_id=1, black_too=True, also_on=False, score=0.3):
    hs = [head(190, 0, 6), head(190, 0, 4, kind="half")]
    hs[1].score = score
    s = system_of(CLEFS, hs)
    cs = [Chord([1], 1, 190.0, stem=0, beam=beam_id)]
    if black_too:
        cs.append(Chord([0], 1, 190.0, stem=0, beam=beam_id))
    if also_on:
        cs.append(Chord([1], 1, 190.0, stem=1))
    return s, s._no_half_on_a_beam(cs)


def test_preludes_a_hollow_head_on_the_stem_of_a_beam_beside_black_heads_is_a_digit():
    s, kept = half_on_stem()
    assert [c.heads for c in kept] == [[0]] and 1 not in s.head_ids


def test_preludes_on_a_stem_of_its_own_too_it_is_a_head():
    s, kept = half_on_stem(also_on=True)
    assert 1 in s.head_ids and len(kept) == 2


def test_preludes_a_hollow_head_with_no_beam_or_alone_on_its_stem_stays():
    assert len(half_on_stem(beam_id=None)[1]) == 2
    s, kept = half_on_stem(black_too=False)
    assert len(kept) == 1 and 1 in s.head_ids


def test_waltzes_p73_a_sure_hollow_head_on_a_beam_is_a_blanca_and_stays():
    s, kept = half_on_stem(score=0.9)
    assert len(kept) == 2 and 1 in s.head_ids


def half_on_a_page(score):
    mask = np.zeros((600, W), bool)
    beam(mask, 200, 262, 50)
    hs = [head(190, 0, 6), head(190, 0, 4, kind="half"), head(250, 0, 6)]
    hs[1].score = score
    return prepared(hs, [Stem(200.0, 50.0, hs[0].y, [0, 1], levels=(0, 1), up=True), Stem(260.0, 50.0, hs[2].y, [2], levels=(1, 0), up=True)], mask)


def test_preludes_the_page_drops_it_before_the_notes():
    cs = half_on_a_page(0.3)
    assert len(cs) == 2 and all(1 not in c.heads for c in cs)


def test_waltzes_p73_the_page_keeps_a_sure_one():
    assert any(1 in c.heads for c in half_on_a_page(0.9))


def in_line(dx=4.0, down_step=6, small=(False, False)):
    a, b = head(190, 0, 6, small=small[0]), head(214, 0, down_step, small=small[1])
    return prepared([a, b], [Stem(200.0, 40.0, a.y, [0], up=True), Stem(200.0 + dx, b.y, 250.0, [1], up=False)])


def test_waltzes_a_stem_up_and_a_stem_down_in_one_line_sound_together():
    a, b = in_line()
    assert a.x == b.x == 202.0


def test_waltzes_a_second_too():
    a, b = in_line(down_step=7)
    assert a.x == b.x


def test_waltzes_stems_apart_or_heads_a_third_apart_stand_where_they_stand():
    a, b = in_line(dx=12.0)
    assert a.x != b.x
    a, b = in_line(down_step=8)
    assert a.x != b.x


def test_waltzes_two_hands_or_small_notes_stand_where_they_stand():
    a, b = head(190, 0, 6), head(214, 1, 6)
    c, d = prepared([a, b], [Stem(200.0, 40.0, a.y, [0], up=True), Stem(204.0, b.y, 450.0, [1], up=False)])
    assert c.x != d.x
    for small in ((True, True), (True, False), (False, True)):
        a, b = in_line(small=small)
        assert a.x != b.x


def rests_on(x, y, with_head=True):
    h = head(200, 0, 6)
    st = Stem(210.0, 40.0, h.y, [0] if with_head else [], up=True)
    if with_head:
        h.stems = [0]
    return system_of(CLEFS + [Mark("rest_long", float(x), float(y), 0.9, 0)], [h], [st]).rests()


def test_polonaises_a_thick_short_flag_at_the_tip_of_a_stem_is_no_rest():
    assert not rests_on(215, 45)


def test_polonaises_a_long_rest_off_the_stem_or_off_its_end_stands():
    assert rests_on(300, 45)
    assert rests_on(215, 100)


def test_polonaises_a_stem_with_no_head_says_nothing():
    assert rests_on(215, 45, with_head=False)


def test_polonaises_a_short_rest_on_a_stem_stands():
    h = head(200, 0, 6)
    h.stems = [0]
    assert system_of(CLEFS + [Mark("rest_8", 215.0, 45.0, 0.9, 0)], [h], [Stem(210.0, 40.0, h.y, [0], up=True)]).rests()


def small_note(**kw):
    h = head(200, 0, 6, small=True)
    return prepared([h], [Stem(210.0, 40.0, h.y, [0], up=True, **kw)])[0]


def test_waltzes_a_small_note_with_a_stem_has_a_flag_at_least():
    assert small_note().figure == 8


def test_waltzes_a_small_note_keeps_the_flags_it_shows():
    assert small_note(flags=2).figure == 16


def test_waltzes_a_big_note_and_a_small_head_with_no_stem_stay_negras():
    h = head(200, 0, 6)
    assert prepared([h], [Stem(210.0, 40.0, h.y, [0], up=True)])[0].figure == 4
    assert prepared([head(200, 0, 6, small=True)], [])[0].figure == 4


def maps_of(peaks, **masks):
    from aitu_backend.omr import symnet

    m = np.zeros((len(symnet.MASKS), 600, W), bool)
    for k, v in masks.items():
        m[symnet.MI[k]] = v
    return symnet.Maps({k: np.array(v, float).reshape(-1, 3) for k, v in peaks.items()}, m)


def read_symbols_of(peaks, ink=None, **masks):
    from test_omr_assembly import staffs

    ps = staffs()
    ps.no_ledgers = ps.no_lines.copy()
    return symbols.read_symbols(maps_of(peaks, **masks), ps, np.zeros((600, W), bool) if ink is None else ink)


def far_chord(far_class="head_half", mate=True):
    stem = np.zeros((600, W), bool)
    stem[150:270, 200:202] = True
    peaks = {far_class: [(190.0, 262.0, 0.9)]}
    if mate:
        peaks["head_black"] = peaks.get("head_black", []) + [(190.0, 160.0, 0.9)]
    sym = read_symbols_of(peaks, stem=stem)
    return next(h for h in sym.heads if h.y == 262.0)


def test_preludes_the_stem_of_a_chord_proves_its_far_head_and_its_pentagrama():
    h = far_chord()
    assert not h.loose and h.staff == 0 and h.step == 16


def test_preludes_a_far_head_with_no_chord_stays_loose():
    h = far_chord(mate=False)
    assert h.loose and h.staff == 1


def test_p058_a_far_black_head_stays_loose_unless_a_beam_proves_it():
    assert far_chord("head_black").loose


# ------------------------------------------------------------------ round of agents 3: flags, octavas


def stack_of(rows, cols=(105, 125), up=True):
    ink = np.zeros((600, 300), bool)
    for a, b in rows:
        ink[a:b, cols[0]:cols[1]] = True
    st = Stem(101.0, 190.0, 290.0, heads=[0], up=up)
    return ink, st


def test_dev9_the_height_of_a_stack_of_flags_is_counted_from_the_tip():
    ink, st = stack_of([(195, 241)])
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 46


def test_dev9_flags_close_together_are_one_stack_and_a_wide_gap_ends_it():
    ink, st = stack_of([(195, 205), (215, 225)])
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 30
    ink, st = stack_of([(195, 205), (225, 235)])
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 10


def test_dev9_a_stem_down_counts_from_its_bottom():
    ink, st = stack_of([(240, 245), (270, 280)], up=False)
    assert symbols._stack_height(ink, st, 230, 290, 20.0) == 10


def test_dev9_one_tall_column_does_not_make_a_tall_stack():
    ink, st = stack_of([(195, 205)])
    ink[195:250, 108:110] = True
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 10


def test_dev9_a_column_with_no_ink_counts_as_no_stack():
    ink, st = stack_of([(195, 241)], cols=(108, 110))
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 0


def test_dev9_no_ink_is_no_stack():
    ink, st = stack_of([])
    assert symbols._stack_height(ink, st, 186, 278, 20.0) == 0


def test_dev9_a_stack_of_four_flags_can_show_as_one_mass():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=3)
    ink[195:242, 105:125] = True
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert stems[0].flags == 4


def test_dev9_a_stack_of_three_flags_is_lower():
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink, flags=3)
    ink[195:236, 105:125] = True
    symbols.fourth_flag(heads, stems, ink, 20.0)
    assert stems[0].flags == 3


def lone(mark_x=300.0, mark_y=70.0, hook=(320, 322), lines=(), rows=(60, 80)):
    from test_omr_assembly import staffs

    ink = np.zeros((600, W), bool)
    if hook:
        ink[rows[0]:rows[1], hook[0]:hook[1]] = True
    return symbols.lone_eights([Mark("ottava_number", mark_x, mark_y, 0.9, 0)], list(lines), ink, staffs())


def test_dev9_00154_an_8_over_one_chord_is_its_number_and_the_stroke_beside_it():
    (o,) = lone()
    assert (o.x0, o.staff, o.above, o.number, o.hook) == (300.0, 0, True, (300.0, 70.0), True)
    assert 320 <= o.x1 <= 322


def test_dev9_00154_with_no_stroke_or_a_stroke_too_far_or_too_near_it_is_no_line():
    assert not lone(hook=None)
    assert not lone(hook=(346, 348))
    assert not lone(hook=(310, 312))
    assert not lone(rows=(60, 66))  # a speck


def test_dev9_00154_an_8_of_a_dotted_line_is_not_read_twice():
    near = Octava(300.0, 500.0, 70.0, 0, True, (305.0, 70.0), False)
    assert not lone(lines=[near])
    far = Octava(600.0, 900.0, 70.0, 0, True, (600.0, 70.0), False)
    nameless = Octava(300.0, 500.0, 70.0, 0, True, None, False)
    assert len(lone(lines=[far, nameless])) == 1


def test_dev9_00154_an_8_on_a_pentagrama_is_no_octava():
    assert not lone(mark_y=95.0, rows=(85, 105))


def test_dev9_00154_an_8_under_the_last_pentagrama_is_an_8vb():
    (o,) = lone(mark_y=420.0, rows=(410, 430))
    assert o.staff == 1 and not o.above


def test_dev9_00216_a_mark_of_another_class_is_no_8():
    from test_omr_assembly import staffs

    ink = np.zeros((600, W), bool)
    ink[60:80, 320:322] = True
    assert not symbols.lone_eights([Mark("finger", 300.0, 70.0, 0.9, 0)], [], ink, staffs())


def test_dev9_00233_the_page_reads_lone_eights():
    ink = np.zeros((600, W), bool)
    ink[60:80, 320:322] = True
    assert len(read_symbols_of({"ottava_number": [(300.0, 70.0, 0.9)]}, ink).octavas) == 1


def under_a_line(x, hook):
    o = Octava(200.0, 400.0, 70.0, 0, True, (200.0, 70.0), hook)
    h = head(x, 0, 6)
    r, _, _ = page([h], [], CLEFS, octavas=[o])
    return r.sheet.notes[0].ottava


def test_dev9_a_hook_is_the_printed_end_of_an_octava():
    assert under_a_line(390, True) == 1
    assert under_a_line(410, True) == 0


def test_dev9_with_no_hook_a_head_just_past_the_end_still_counts():
    assert under_a_line(410, False) == 1
