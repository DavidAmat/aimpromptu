"""Plan 02, phase 8: from symbols to notes. Each test states one rule of the reading, on small made-up pages."""

from fractions import Fraction as F

import numpy as np
import pytest

from aitu_backend.omr import assembly, rhythm
from aitu_backend.omr.assembly import Chord, PageState, Rest, key_of_signs
from aitu_backend.omr.staffs import Ledger, PageStaffs, Pentagrama, StaffSystem
from aitu_backend.omr.symbols import Head, Mark, Octava, PageSymbols, Stem

SP = 20.0
TOP = (100.0, 300.0)  # the two pentagramas of a test page
W = 1400


def pentagrama(top: float) -> Pentagrama:
    xs = np.array([0.0, float(W)])
    return Pentagrama(xs, np.array([[top + k * SP] * 2 for k in range(5)]), 0.0, float(W), SP, 2.0, 1.0)


def staffs() -> PageStaffs:
    ps = PageStaffs((600, W), SP, 2.0, [pentagrama(t) for t in TOP], [StaffSystem([0, 1], "run", 10)])
    ps.no_lines = np.full((600, W), 255, np.uint8)
    return ps


def y_of(staff: int, step: float) -> float:
    return TOP[staff] + step * SP / 2


def head(x: float, staff: int, step: int, kind: str = "black", small: bool = False, width: float = 1.15) -> Head:
    return Head(x, y_of(staff, step), kind, small, 0.9, staff, step, width=width)


def page(heads, stems=(), marks=(), bars=(), octavas=(), mask=None, curve=None, state=None):
    """Reads a page. ``stems``: (x, top, bottom, head indexes, up); it links them as ``omr.symbols.link`` does."""
    st = []
    for i, (x, top, bottom, hs, up) in enumerate(stems):
        st.append(Stem(x, top, bottom, list(hs), up=up))
        for h in hs:
            heads[h].stems.append(i)
    sym = PageSymbols(list(heads), st, [], list(marks), [(x, 90.0, 400.0) for x in bars], list(octavas), 0.5 * SP)
    if mask is None:
        mask = np.zeros((600, W), bool)
    systems, out = assembly.read_page(staffs(), sym, mask, curve, state)
    return assembly.reading_of(systems), systems[0], out


def names(r):
    return [f"{n.step}{'#' * max(n.alter, 0)}{'b' * max(-n.alter, 0)}{n.octave}" for n in sorted(r.sheet.notes, key=lambda n: (n.time, n.staff, n.midi))]


def sign(cls: str, x: float, staff: int, step: float) -> Mark:
    drop = assembly.SIGN_DROP.get(cls, 0.0) * SP
    return Mark(cls, x, y_of(staff, step) - drop, 0.9, staff)


CLEFS = [Mark("clef_g", 30.0, y_of(0, 6), 0.9, 0), Mark("clef_f", 30.0, y_of(1, 2), 0.9, 1)]


# ------------------------------------------------------------------ key signature


@pytest.mark.parametrize("signs,clef,key", [
    ([("acc_sharp", 0), ("acc_sharp", 3), ("acc_sharp", -1)], "G2", 3),
    ([("acc_flat", 4), ("acc_flat", 1), ("acc_flat", 5), ("acc_flat", 2)], "G2", -4),
    ([("acc_sharp", 2), ("acc_sharp", 5)], "F4", 2),
    ([("acc_flat", 6), ("acc_flat", 3)], "F4", -2),
    ([("acc_natural", 0)], "G2", 0),
    ([], "G2", 0),
])
def test_a_row_of_signs_spells_its_key(signs, clef, key):
    assert key_of_signs(signs, clef) == key


def test_a_flat_that_breaks_the_order_is_not_part_of_the_key_signature():
    """The user's example: Si Mi La Re Sol flat, then a flat on Fa. A sixth flat would stand on Do."""
    five = [("acc_flat", s) for s in (4, 1, 5, 2, 6)]
    assert key_of_signs(five + [("acc_flat", 7)], "G2") == -5
    assert key_of_signs(five + [("acc_flat", 3)], "G2") == -6


def test_a_sign_read_up_to_almost_a_step_off_still_counts():
    """The print of the Mazurkas: real flats read 0.9 of a step from their place (P028)."""
    assert key_of_signs([("acc_flat", 4.9), ("acc_flat", 1.7)], "G2") == -2


def test_the_key_signature_gives_its_alteration_to_every_note_of_that_name():
    heads = [head(300, 0, 0), head(400, 0, 7)]  # F5 and F4
    marks = CLEFS + [sign("acc_sharp", 80, 0, 0), sign("acc_sharp", 80, 1, 2)]
    r, s, _ = page(heads, marks=marks)
    assert s.key == 1
    assert names(r) == ["F#5", "F#4"]


def test_a_flat_next_to_the_key_signature_but_out_of_order_alters_its_note():
    h = head(150, 0, 7)  # F4
    marks = CLEFS + [sign("acc_flat", 80, 0, 4), sign("acc_flat", 100, 0, 1), sign("acc_flat", 125, 0, 7),
                     sign("acc_flat", 80, 1, 6), sign("acc_flat", 100, 1, 3)]
    r, s, _ = page([h], marks=marks)
    assert s.key == -2
    assert names(r) == ["Fb4"]


def test_a_key_change_after_a_barline_cancels_the_old_key():
    heads = [head(200, 0, 4), head(700, 0, 4)]  # B4 and B4
    marks = CLEFS + [sign("acc_flat", 80, 0, 4), sign("acc_flat", 80, 1, 6),
                     sign("acc_natural", 520, 0, 4), sign("acc_natural", 520, 1, 6), sign("acc_sharp", 560, 0, 0), sign("acc_sharp", 560, 1, 2)]
    r, _, _ = page(heads, marks=marks, bars=[500.0, W - 2.0])
    assert names(r) == ["Bb4", "B4"]
    assert r.sheet.bars[1].key == 1


def test_a_natural_before_a_note_does_not_change_the_key():
    heads = [head(200, 0, 4), head(560, 0, 4), head(700, 0, 4)]
    marks = CLEFS + [sign("acc_flat", 80, 0, 4), sign("acc_flat", 80, 1, 6), sign("acc_natural", 530, 0, 4)]
    r, _, _ = page(heads, marks=marks, bars=[500.0, W - 2.0])
    assert names(r) == ["Bb4", "B4", "B4"]
    assert r.sheet.bars[1].key == -1


# ------------------------------------------------------------------ pitch


def test_a_clef_change_touches_only_the_notes_after_it():
    heads = [head(200, 1, 4), head(600, 1, 4)]  # the middle line: D3 in bass clef, B4 in treble clef
    r, _, _ = page(heads, marks=CLEFS + [Mark("clef_g", 500.0, y_of(1, 6), 0.9, 1)])
    assert names(r) == ["D3", "B4"]


def test_the_clef_goes_on_in_the_next_system_when_it_is_not_seen():
    r, s, state = page([head(200, 1, 4)], marks=CLEFS + [Mark("clef_g", 500.0, y_of(1, 6), 0.9, 1)])
    assert state.clefs[2] == "G2"


def test_an_alteration_lasts_until_the_barline_in_its_octave():
    heads = [head(200, 0, 7), head(300, 0, 7), head(400, 0, 0), head(700, 0, 7)]  # F4 F4 F5 | F4
    marks = CLEFS + [sign("acc_sharp", 175, 0, 7)]
    r, _, _ = page(heads, marks=marks, bars=[500.0, W - 2.0])
    assert names(r) == ["F#4", "F#4", "F5", "F4"]


def test_a_natural_cancels_an_alteration_inside_the_bar():
    heads = [head(200, 0, 7), head(300, 0, 7), head(400, 0, 7)]
    marks = CLEFS + [sign("acc_sharp", 175, 0, 7), sign("acc_natural", 275, 0, 7)]
    r, _, _ = page(heads, marks=marks)
    assert names(r) == ["F#4", "F4", "F4"]


def test_two_flats_side_by_side_are_one_double_flat():
    """The network sees a double flat as two flats (phase 7)."""
    h = head(300, 0, 4)
    marks = CLEFS + [sign("acc_flat", 250, 0, 4), sign("acc_flat", 270, 0, 4)]
    r, _, _ = page([h], marks=marks)
    assert names(r) == ["Bbb4"]


def test_signs_of_a_chord_go_to_the_heads_at_their_height():
    heads = [head(300, 0, 7), head(300, 0, 5), head(300, 0, 3)]  # F4 A4 C5
    marks = CLEFS + [sign("acc_sharp", 270, 0, 7), sign("acc_flat", 240, 0, 5), sign("acc_sharp", 270, 0, 3)]
    r, _, _ = page(heads, stems=[(312, 40, y_of(0, 7), [0, 1, 2], True)], marks=marks)
    assert names(r) == ["F#4", "Ab4", "C#5"]


def test_the_octava_notation_raises_the_notes_under_its_line():
    heads = [head(200, 0, 4), head(400, 0, 4), head(700, 0, 4)]
    line = Octava(300.0, 500.0, 60.0, 0, True, (290.0, 60.0), True)
    r, _, _ = page(heads, marks=CLEFS, octavas=[line])
    assert names(r) == ["B4", "B5", "B4"]
    assert [n.ottava for n in sorted(r.sheet.notes, key=lambda n: n.time)] == [0, 1, 0]


def test_an_octava_starts_at_the_printed_8_and_not_before():
    """P070: the music suggests an earlier start; the print decides (user, 2026-11-04)."""
    heads = [head(285, 0, 4), head(330, 0, 4)]
    line = Octava(320.0, 500.0, 60.0, 0, True, (310.0, 60.0), True)
    r, _, _ = page(heads, marks=CLEFS, octavas=[line])
    assert names(r) == ["B4", "B5"]


def test_hand_is_the_pentagrama_also_when_a_chord_crosses_to_the_other():
    heads = [head(300, 0, 8), head(300, 1, 0)]
    r, _, _ = page(heads, stems=[(288, y_of(0, 8), 320, [0, 1], False)], marks=CLEFS)
    assert sorted(n.staff for n in r.sheet.notes) == [1, 2]


# ------------------------------------------------------------------ figures, dots, beams


def test_head_kind_and_flags_give_the_figure():
    heads = [head(200, 0, 4, "whole"), head(320, 0, 4, "half"), head(440, 0, 4), head(560, 0, 4)]
    stems = [(332, 40, y_of(0, 4), [1], True), (452, 40, y_of(0, 4), [2], True), (572, 40, y_of(0, 4), [3], True)]
    marks = CLEFS
    r, _, _ = page(heads, stems=stems, marks=marks)
    assert [n.figure for n in sorted(r.sheet.notes, key=lambda n: n.time)] == [1, 2, 4, 4]


def test_a_dot_right_of_a_head_counts_and_a_dot_over_a_head_does_not():
    heads = [head(300, 0, 5), head(500, 0, 5)]
    stems = [(312, 40, y_of(0, 5), [0], True), (512, 40, y_of(0, 5), [1], True)]
    marks = CLEFS + [Mark("dot", 325.0, y_of(0, 5), 0.9, 0), Mark("dot", 500.0, y_of(0, 5) - 22, 0.9, 0)]
    r, _, _ = page(heads, stems=stems, marks=marks)
    assert [n.dots for n in sorted(r.sheet.notes, key=lambda n: n.time)] == [1, 0]


def beam(mask, xa, ya, xb, yb, thick=10):
    for x in range(int(xa), int(xb)):
        y = ya + (yb - ya) * (x - xa) / (xb - xa)
        mask[int(y) - thick // 2:int(y) + thick // 2, x] = True


def beamed(xs, top=40.0, step=4):
    heads = [head(x - 12, 0, step) for x in xs]
    return heads, [(x, top, y_of(0, step), [i], True) for i, x in enumerate(xs)]


def test_stems_on_one_beam_are_one_group_at_any_slope():
    heads, stems = beamed([300, 360, 420])
    for i, s in enumerate(stems):
        stems[i] = (s[0], 40.0 + 12 * i, s[2], s[3], s[4])
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 420, 69)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    assert len({n.beam for n in r.sheet.notes}) == 1 and r.sheet.notes[0].beam is not None
    assert [n.figure for n in r.sheet.notes] == [8, 8, 8]


def test_a_second_beam_makes_semicorcheas_and_a_thick_beam_does_not():
    heads, stems = beamed([300, 360])
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 360, 45)
    beam(mask, 300, 60, 360, 60)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    assert [n.figure for n in r.sheet.notes] == [16, 16]
    heads, stems = beamed([300, 360])
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 47, 360, 47, thick=14)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    assert [n.figure for n in r.sheet.notes] == [8, 8]


def test_a_stem_that_passes_its_beam_still_joins_it():
    """P032: the third stem of a triplet ends almost a staff space past the beam."""
    heads, stems = beamed([300, 360, 420])
    stems[2] = (420, 26.0, stems[2][2], stems[2][3], True)
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 420, 45)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    assert len({n.beam for n in r.sheet.notes}) == 1


def test_a_beam_does_not_jump_over_the_stem_of_the_next_group():
    """P051: three groups side by side: a line from the last stem of a group to a stem of the next one lies mostly on beams."""
    heads, stems = beamed([300, 360, 420, 480, 900])
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 360, 45)
    beam(mask, 420, 45, 900, 45)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    groups = {}
    for n in sorted(r.sheet.notes, key=lambda n: n.time):
        groups.setdefault(n.beam, []).append(n)
    assert sorted(len(v) for v in groups.values()) == [2, 3]


def test_small_heads_on_the_beam_of_big_ones_are_decoration_notes_with_their_own_beam():
    """P058 (user, 2026-11-04): the head size decides, not the beam."""
    xs = [300, 340, 380, 420]
    heads = [head(x - 12, 0, 4, width=w, small=s) for x, w, s in zip(xs, (1.2, 0.8, 0.8, 1.2), (False, True, True, False))]
    stems = [(x, 40.0, y_of(0, 4), [i], True) for i, x in enumerate(xs)]
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 420, 45)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    graces = [n for n in r.sheet.notes if n.grace]
    big = [n for n in r.sheet.notes if not n.grace]
    assert len(graces) == 2 and len(big) == 2
    assert {n.beam for n in graces}.isdisjoint({n.beam for n in big})


def test_heads_between_two_sizes_take_the_size_of_their_beam():
    """P023: 8 small and 7 big in one run, of one width: the network splits a size that is not split."""
    xs = [300 + 40 * k for k in range(6)]
    heads = [head(x - 12, 0, 4, width=0.92, small=k % 2 == 0) for k, x in enumerate(xs)]
    heads += [head(1000 + 30 * k, 1, 4, width=1.2) for k in range(4)]
    stems = [(x, 40.0, y_of(0, 4), [i], True) for i, x in enumerate(xs)]
    mask = np.zeros((600, W), bool)
    beam(mask, 300, 45, 500, 45)
    r, _, _ = page(heads, stems=stems, marks=CLEFS, mask=mask)
    assert len({bool(n.grace) for n in r.sheet.notes if n.staff == 1}) == 1


# ------------------------------------------------------------------ ties


def curve(mask, xa, xb, y, dip=8):
    for x in range(int(xa), int(xb)):
        t = (x - xa) / (xb - xa)
        mask[int(y + dip * 4 * t * (1 - t)), x] = True


def test_a_curve_between_two_heads_of_one_key_ties_them():
    heads = [head(300, 0, 5), head(400, 0, 5), head(500, 0, 3)]
    mask = np.zeros((600, W), bool)
    curve(mask, 305, 395, y_of(0, 5) + 12)
    r, _, _ = page(heads, marks=CLEFS, curve=mask)
    assert names(r) == ["A4", "C5"]
    assert len(r.ties) == 1 and r.ties[0].midi == 69


def test_a_curve_between_two_keys_is_a_slur():
    heads = [head(300, 0, 5), head(400, 0, 4)]
    mask = np.zeros((600, W), bool)
    curve(mask, 305, 395, y_of(0, 5) + 12)
    r, _, _ = page(heads, marks=CLEFS, curve=mask)
    assert names(r) == ["A4", "B4"] and not r.ties


def test_a_tied_note_carries_no_alteration_to_a_new_head():
    """P077: the strict rule (user, 2026-11-04): the alteration of a tied head stays with the tie, and the next bar starts clean."""
    heads = [head(300, 0, 5), head(700, 0, 5), head(800, 0, 5)]
    mask = np.zeros((600, W), bool)
    curve(mask, 305, 695, y_of(0, 5) + 12)
    r, _, _ = page(heads, marks=CLEFS + [sign("acc_sharp", 275, 0, 5)], bars=[500.0, W - 2.0], curve=mask)
    assert names(r) == ["A#4", "A4"]


# ------------------------------------------------------------------ time


def chord(x, figure, *, hand=1, up=True, beam=None, dots=0, bar=0, small=False):
    return Chord([0], hand, x, 0, up, figure=figure, dots=dots, beam=beam, bar=bar, small=small)


def solve(chords, rests=(), known=None, numbers=(), edges=(), fixed=False):
    return rhythm.solve(list(chords), list(rests), [], list(numbers), SP, known, list(edges), 1300.0, fixed=fixed)


@pytest.mark.parametrize("n,ratio", [(3, (3, 2)), (5, (5, 4)), (6, (6, 4)), (7, (7, 4)), (9, (9, 8)), (2, None), (4, None), (8, None)])
def test_the_count_of_a_group_gives_its_usual_ratio(n, ratio):
    assert rhythm.natural_ratio([chord(0, 8) for _ in range(n)]) == ratio


def test_the_shortest_figure_at_a_vertical_line_gives_the_next_one():
    a, b = chord(100, 8), chord(200, 8)
    low = chord(100, 4, hand=2)
    solve([a, b, low], known=F(1), fixed=True)
    assert (a.time, b.time, low.time) == (0, F(1, 2), 0)


def test_three_corcheas_against_a_negra_are_a_triplet_with_no_number():
    """Many tuplets print no number (phase 7: 28 numbers for 45 groups): the bar decides."""
    tri = [chord(100 + 40 * k, 8, beam=1) for k in range(3)] + [chord(220 + 40 * k, 8, beam=2) for k in range(3)] + [chord(340 + 40 * k, 8, beam=3) for k in range(3)]
    low = [chord(100, 4, hand=2), chord(220, 4, hand=2), chord(340, 4, hand=2)]
    solve(tri + low, known=F(3), fixed=True)
    assert [c.time for c in tri[:4]] == [0, F(1, 3), F(2, 3), 1]
    assert tri[0].tuplet == "3/2"


def test_what_stands_on_one_vertical_line_sounds_together_whatever_the_lengths_say():
    """P051: a dotted negra printed over the second note of a triplet starts with it."""
    low = [chord(100 + 40 * k, 8, hand=2, beam=1 + k // 3) for k in range(9)]
    high = [chord(100, 8), chord(140, 4, dots=1), chord(420, 4)]
    solve(low + high, known=F(3), fixed=True)
    assert high[1].time == F(1, 3)


def test_each_head_keeps_the_figure_of_its_own_stem():
    """Two lines of music in one pentagrama: a blanca with its stem down under corcheas with their stems up."""
    long = chord(100, 2, up=False)
    run = [chord(100 + 40 * k, 8, up=True, beam=1) for k in range(4)]
    solve([long] + run, known=F(2), fixed=True)
    assert long.time == 0 and [c.time for c in run] == [0, F(1, 2), 1, F(3, 2)]
    assert long.figure == 2


def test_a_long_run_fills_what_the_bar_leaves():
    """Chopin's groups of 20: no usual ratio gives their time."""
    a = chord(100, 4)
    run = [chord(200 + 20 * k, 8, beam=1) for k in range(20)]
    solve([a] + run, known=F(3), fixed=True)
    assert run[0].time == 1 and run[0].tuplet == "20/4"
    assert run[10].time == 2


def test_a_longer_note_at_the_head_of_a_run_keeps_its_length():
    """P042: a corchea, then 21 fusas under the same beam."""
    first = chord(100, 8, beam=1)
    run = [chord(160 + 25 * k, 32, beam=1) for k in range(21)]
    solve([first] + run, known=F(3), fixed=True)
    assert run[0].time == F(1, 2)
    assert run[20].time == F(1, 2) + F(5, 2) * 20 / 21


def test_a_rest_takes_its_time_in_its_line():
    a, b = chord(100, 4), chord(300, 4)
    r = Rest(200.0, 0.0, 1, F(1))
    solve([a, b], [r], known=F(3), fixed=True)
    assert b.time == 2


def test_a_rest_does_not_pull_a_chord_of_the_other_hand():
    high = [chord(100, 4), chord(300, 4)]
    low = chord(200, 4, hand=2)
    r = Rest(201.0, 0.0, 1, F(1))
    solve(high + [low], [r], known=F(3), fixed=True)
    assert low.time == 1


def test_small_notes_take_the_time_of_the_next_chord_of_their_hand():
    g = [chord(90, 16, beam=1, small=True), chord(100, 16, beam=1, small=True)]
    main = chord(120, 4)
    s = solve(g + [main], known=F(1), fixed=True)
    assert all(x.grace and x.time == 0 for x in g)
    assert [s.grace_slot[id(x)] for x in g] == [0, 1]


def test_a_small_run_that_its_bar_needs_is_played_in_time():
    """User, 2026-11-04 (P051, P073): a grace note lasts 60 ms, so as grace notes they would not fill their beats."""
    a = chord(100, 2)
    run = [chord(300 + 15 * k, 8, beam=1, small=True) for k in range(13)]
    solve([a] + run, known=F(3), fixed=True)
    assert not any(c.grace for c in run)
    assert run[0].time == 2


def test_two_lines_that_agree_say_the_bar_length():
    tri = [[[chord(100 + 40 * k, 8, beam=1 + k // 3)] for k in range(9)]]
    lines = [[c[0] for c in tri[0]]]
    low = [[chord(100, 4, hand=2)], [chord(220, 4, hand=2)], [chord(340, 4, hand=2)]]
    said = rhythm.votes([tri + [low]], [lines + [[c[0] for c in low]]])
    assert rhythm._bar_length(said, None) == 3


def test_nine_corcheas_over_three_dotted_negras_are_a_bar_of_nine():
    run = [[chord(100 + 40 * k, 8, beam=1 + k // 3)] for k in range(9)]
    low = [[chord(100, 4, dots=1, hand=2)], [chord(220, 4, dots=1, hand=2)], [chord(340, 4, dots=1, hand=2)]]
    said = rhythm.votes([[run, low]], [[[c[0] for c in run], [c[0] for c in low]]])
    assert rhythm._bar_length(said, None) == F(9, 2)


def test_a_barline_not_seen_joins_two_bars_with_their_time():
    a = [chord(100 + 40 * k, 4) for k in range(4)]
    low = [chord(100, 2, hand=2), chord(180, 2, hand=2)]
    s = solve(a + low, known=F(2), fixed=True)
    assert [c.time for c in a] == [0, 1, 2, 3]
    assert s.bar_lengths == [F(4)]


def test_a_bar_that_does_not_add_up_never_runs_into_the_next_one():
    a = [chord(100 + 40 * k, 2) for k in range(3)]
    b = chord(600, 4, bar=1)
    s = solve(a + [b], known=F(4), edges=[500.0], fixed=True)
    assert s.bar_starts[1] >= max(c.time + c.length for c in a)


def test_a_short_beam_read_by_mistake_is_dropped_when_the_bar_then_adds_up():
    cs = [chord(100 + 30 * k, 16, beam=1) for k in range(4)]
    for c in cs:
        c.level = c.span_level = 2
    cs[3].figure, cs[3].level = 32, 3
    rest = [chord(250 + 30 * k, 16, beam=2) for k in range(4)]
    for c in rest:
        c.level = c.span_level = 2
    solve(cs + rest, known=F(2), fixed=True)
    assert cs[3].figure == 16


def test_a_page_goes_on_from_the_page_before():
    r, _, state = page([head(300, 0, 4)], marks=CLEFS)
    r2, _, state2 = page([head(300, 0, 4)], state=state)
    assert r2.sheet.notes[0].time >= state.time - 1
    assert state2.time > state.time


def test_a_reading_writes_and_reads_back_as_f1():
    from aitu_backend.sheet.sheet import f1

    heads = [head(300, 0, 4), head(500, 0, 3)]
    r, _, _ = page(heads, marks=CLEFS, bars=[W - 2.0])
    back = f1.read(f1.write(r.sheet, mode="bars"))
    assert [n.midi for n in back.notes] == [n.midi for n in r.sheet.notes]
