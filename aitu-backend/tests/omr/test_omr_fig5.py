"""Plan 02, the cases the user marked in the Figura tab on 2026-11-06: one test per rule, named after the page that showed the fault, on small drawn pages (the style of ``test_omr_figura``)."""

import warnings
from collections import Counter
from fractions import Fraction as F

import numpy as np

from aitu_backend.omr import rhythm, symbols
from aitu_backend.omr.assembly import Chord
from aitu_backend.omr.symbols import Mark, Stem
from test_omr_assembly import CLEFS, SP, W, head, page
from test_omr_figura import chords_of_width, frames_of, small_note, solved, timed
from test_omr_loop import beamed, free_page, prepared, read_symbols_of, system_of
from test_omr_tied import note

# ------------------------------------------------------------------ two stems printed as one stroke


def one_stroke(step_left, step_right, **kw):
    hs = [head(190, 0, step_left), head(210, 0, step_right)]
    return prepared(hs, [Stem(200.0, 20.0, 250.0, [0, 1], levels=(0, 1), up=True, **kw)])


def test_polonaises_p121_heads_of_a_second_on_the_two_sides_of_one_stroke_sound_together():
    a, b = one_stroke(5, 6)
    assert a.up is True and b.up is False and a.x == b.x


def test_polonaises_p121_a_unison_on_the_two_sides_of_one_stroke_sounds_together_too():
    a, b = one_stroke(5, 5)
    assert a.x == b.x


def test_heads_with_room_between_them_stand_apart_only_because_they_follow_each_other():
    a, b = one_stroke(2, 6)
    assert a.x != b.x


def far_end(flag_y, heads_right=True):
    hs = [head(190, 0, 5), head(210 if heads_right else 190, 0, 6)]
    st = Stem(200.0, 20.0, 250.0, [0, 1], up=True)
    symbols.flags_at_far_end(hs, [st], [Mark("flag_1", 208.0, flag_y, 0.9, 0)], np.zeros((600, W), bool), 20.0)
    return st


def test_polonaises_p121_the_flag_at_the_far_end_of_one_stroke_is_read():
    assert far_end(235.0).far_flags == 1


def test_a_flag_far_from_that_end_is_not_its_flag():
    assert far_end(60.0).far_flags == 0


def test_a_stem_with_all_its_heads_on_one_side_has_no_far_end():
    assert far_end(235.0, heads_right=False).far_flags == 0


def test_a_stem_with_all_its_heads_on_the_far_side_has_no_far_end_either():
    hs = [head(210, 0, 5), head(210, 0, 6)]
    st = Stem(200.0, 20.0, 250.0, [0, 1], up=True)
    symbols.flags_at_far_end(hs, [st], [Mark("flag_1", 208.0, 235.0, 0.9, 0)], np.zeros((600, W), bool), 20.0)
    assert st.far_flags == 0


def ink_flag_at_the_bottom(ink, tip):
    """A flag in the ink at the bottom tip of a stem at x 200: solid where it leaves the stem, then rising to the right."""
    ink[20:tip, 200:202] = True
    ink[tip - 14:tip - 4, 202:212] = True
    for k in range(40):
        ink[tip - 16 - 2 * k:tip - 8 - 2 * k, 202 + k // 2:204 + k // 2] = True


def test_polonaises_p121_the_free_end_is_measured_from_the_heads_of_the_far_side():
    ink = np.zeros((600, W), bool)
    ink_flag_at_the_bottom(ink, 290)
    hs = [head(190, 0, 37), head(210, 0, 3)]  # the head on the near side stands at the very tip: it says nothing of the far end
    st = Stem(201.0, 20.0, 290.0, [0, 1], up=True)
    symbols.flags_at_far_end(hs, [st], [], ink, 20.0, free_page())
    assert st.far_flags


def test_polonaises_p121_the_page_reads_the_flag_of_the_far_end():
    ink = np.zeros((600, W), bool)
    stem = np.zeros((600, W), bool)
    stem[40:250, 200:203] = True
    sym = read_symbols_of({"head_black": [(190.0, 150.0, 0.9), (211.0, 160.0, 0.9)], "flag_1": [(209.0, 238.0, 0.9)]}, ink, stem=stem)
    assert [s.far_flags for s in sym.stems] == [1]


def test_polonaises_p121_the_chord_of_the_far_end_is_a_corchea_and_the_other_keeps_its_figure():
    a, b = one_stroke(5, 6, far_flags=1)
    assert (a.figure, b.figure) == (4, 8)


def test_polonaises_p16_each_end_of_one_stroke_has_its_own_flag():
    a, b = one_stroke(5, 6, flags=2, far_flags=1)
    assert (a.figure, b.figure) == (16, 8)


# ------------------------------------------------------------------ a short beam the bar speaks against


def repaired(sure_first):
    """Rondeaus p. 51: corchea, semicorchea, corchea read semicorchea, semicorchea in a bar of 3/2: two short beams, and the bar proves one false."""
    a, b, c, d = beamed(["1/2", "1/4", "1/4", "1/4"], beam=1)
    for x, level, span in ((a, 1, 1), (b, 2, 1), (c, 2, 1), (d, 2, 2)):
        x.level, x.span_level = level, span
    c.one_band = True
    line = [a, b, c, d] if sure_first else [a, c, b, d]
    rhythm._repair_levels([[x] for x in line], F(3, 2), Counter())
    return b, c


def test_rondeaus_p51_the_bar_takes_the_short_beam_that_is_only_a_tall_run():
    b, c = repaired(True)
    assert (b.figure, c.figure) == (16, 8)


def test_rondeaus_p51_so_it_does_wherever_it_stands():
    b, c = repaired(False)
    assert (b.figure, c.figure) == (16, 8)


def group_of_two(mask):
    hs = [head(190, 0, 6), head(250, 0, 6)]
    return prepared(hs, [Stem(200.0, 100.0, hs[0].y, [0], levels=(0, 1), up=True), Stem(260.0, 100.0, hs[1].y, [1], levels=(2, 0), up=True)], mask)


def test_rondeaus_p51_a_short_beam_merged_with_its_beam_is_one_band():
    mask = np.zeros((600, W), bool)
    mask[100:110, 200:262] = True
    mask[110:124, 240:262] = True
    a, b = group_of_two(mask)
    assert b.level == 2 and b.one_band and not a.one_band


def test_rondeaus_p51_a_short_beam_that_stands_apart_is_sure():
    mask = np.zeros((600, W), bool)
    mask[100:110, 200:262] = True
    mask[114:124, 240:262] = True
    _, b = group_of_two(mask)
    assert b.level == 2 and not b.one_band


# ------------------------------------------------------------------ small print in time


def small_16(x, hand=2, beam_id=3):
    c = small_note(x, hand, plain=False, beam_id=beam_id)
    c.set_level(2)
    return c


def tutti(n=8, x0=300, dx=40, beam_id=3):
    """Groups of four semicorcheas: eight on one beam would be a long run, another rule."""
    return [small_16(x0 + dx * k, beam_id=beam_id + 2 * (k // 4)) for k in range(n)]


def test_piano_concerto_1_p15_small_notes_on_their_own_beams_fill_what_a_big_chord_leaves():
    line = tutti()
    solved([timed(100, hand=2)] + line, 3)
    assert not any(c.small for c in line)
    assert [c.time for c in line] == [1 + F(k, 4) for k in range(8)]


def test_piano_concerto_1_p15_they_keep_their_size_for_the_drawing():
    line = tutti()
    big = timed(100, hand=2)
    solved([big] + line, 3)
    assert all(c.print_small for c in line) and not big.print_small


def test_preludes_p50_with_a_big_note_after_them_they_can_be_its_decoration():
    line = tutti(4)
    solved([timed(100, hand=2)] + line + [timed(600, 2, hand=2)], 4)  # negra, four small notes, blanca: the sum fills the bar by chance
    assert all(c.small for c in line)


def test_small_notes_that_overflow_a_big_line_stay_decoration_notes():
    line = tutti(4)
    solved([timed(100, 3, hand=2)] + line, 3)
    assert all(c.small for c in line)


def test_piano_concerto_1_p15_a_small_note_on_a_beam_of_big_notes_proves_nothing():
    big = timed(100, 8, 2, 2)  # the beam of big notes has number 2, its small notes 3
    line = tutti(beam_id=3)
    solved([big, timed(150, 8, 2, 2)] + line, 3)
    assert all(c.small for c in line)


def test_piano_concerto_1_p3_small_notes_in_time_join_the_big_notes_of_their_beam():
    line = tutti(4, beam_id=5)
    solved(line, 1)
    assert not any(c.small for c in line) and {c.beam for c in line} == {4}


def test_piano_concerto_2_p3_a_system_is_small_print_however_few_small_chords_are_left():
    chords, heads = chords_of_width(*[0.84] * 72)
    assert rhythm._printed_small(chords[:4], chords[4:], heads)


def test_piano_concerto_2_p3_a_system_with_no_small_chord_left_is_small_print_too():
    chords, heads = chords_of_width(*[0.84] * 72)
    assert rhythm._printed_small([], chords, heads)


def test_piano_concerto_2_p3_its_notes_in_time_are_small_print_whatever_the_network_called_them():
    heads = [head(100 + 40 * k, 0, 4, width=0.84) for k in range(14)]
    chords = [Chord([k], 1, heads[k].x, k, True, small=k == 13, beam=None, bar=0) for k in range(14)]
    rhythm.solve(chords, [], heads, [], SP, F(14), [], 1300.0, fixed=True)
    assert all(c.print_small for c in chords)


def test_piano_concerto_2_p3_a_dotted_chord_is_no_decoration_note_however_narrow_its_head():
    chords, heads = chords_of_width(0.45, 0.84, 0.84, 0.84)
    for c in chords:
        c.dots = 0
    chords[0].dots = 1
    assert rhythm._same_size(chords[:1], chords, heads) == chords[:1]


def test_a_narrow_chord_with_no_dot_stays_a_decoration_note_of_a_small_system():
    chords, heads = chords_of_width(0.45, 0.84, 0.84, 0.84)
    for c in chords:
        c.dots = 0
    assert rhythm._same_size(chords[:1], chords, heads) == []


def test_small_system_with_nothing_to_size_gives_nothing():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert rhythm._same_size([], [], []) == []


def span_of(rows):
    """The beams counted between two small stems going down, tips at row 190: ``rows`` are the bands of the mask, in a column of the pentagrama at 300."""
    mask = np.zeros((600, W), bool)
    for a, b in rows:
        mask[a:b, 200:300] = True
    s = system_of(CLEFS, [], [], mask)
    return s._span_count(205.0, 190.0, 295.0, 190.0, False, 6.0, True)


def test_piano_concerto_1_p15_a_pentagrama_line_beside_two_beams_is_no_third():
    assert span_of([(159, 162), (165, 174), (177, 186)]) == 2


def test_piano_concerto_1_p15_a_line_joined_to_a_beam_by_a_speck_is_no_beam_either():
    assert span_of([(159, 174), (177, 186)]) == 2


def test_a_third_beam_of_small_notes_off_the_lines_is_a_beam():
    assert span_of([(153, 160), (165, 174), (177, 186)]) == 3


def spur(ink_rows, stem_bottom=100.0):
    beam_mask = np.zeros((600, W), bool)
    beam_mask[108:118, 100:200] = True
    ink = beam_mask.copy()
    ink[ink_rows[0]:ink_rows[1], 149:152] = True
    st = Stem(150.0, 20.0, stem_bottom)
    symbols.spurs_on_beams([st], beam_mask, ink, 20.0)
    return st


def test_piano_concerto_1_p3_a_stem_worn_away_before_its_beam_reaches_it_by_a_spur():
    assert spur((103, 108)).bottom == 108.0


def test_p069_with_no_spur_a_stem_under_a_beam_stays_short_of_it():
    assert spur((0, 0)).bottom == 100.0


def test_a_stem_too_far_from_the_beam_keeps_its_end_whatever_stands_there():
    assert spur((90, 108), 80.0).bottom == 80.0


def test_piano_concerto_1_p3_the_spur_works_from_a_beam_over_the_stem_too():
    beam_mask = np.zeros((600, W), bool)
    beam_mask[108:118, 100:200] = True
    ink = beam_mask.copy()
    ink[118:123, 149:152] = True
    st = Stem(150.0, 126.0, 300.0)
    symbols.spurs_on_beams([st], beam_mask, ink, 20.0)
    assert st.top == 117.0


def test_the_page_reads_the_spur_of_a_stem():
    ink = np.zeros((600, W), bool)
    ink[103:108, 149:152] = True
    stem = np.zeros((600, W), bool)
    stem[20:100, 149:152] = True
    beam_mask = np.zeros((600, W), bool)
    beam_mask[108:118, 100:200] = True
    ink |= beam_mask
    ink |= stem
    sym = read_symbols_of({"head_black": [(140.0, 30.0, 0.9)]}, ink, stem=stem, beam=beam_mask)
    assert any(s.bottom >= 108 for s in sym.stems)


def test_to_frames_keeps_the_size_of_each_note():
    a, b = note(0, "C", fig=4), note(1, "D", fig=4)
    a.print_small = True
    fs, _ = frames_of(a, b)
    assert [getattr(n, "print_small", False) for n in sorted(fs.notes, key=lambda n: n.frame)] == [True, False]


def read_of_small_bar(n):
    hs = [head(100 + 60 * k, 0, 6, small=True, width=0.84) for k in range(n)]
    return page(hs, [(110 + 60 * k, 60.0, hs[k].y, [k], True) for k in range(n)], CLEFS)


def test_piano_concerto_1_p16_a_note_in_time_of_small_print_says_so_in_the_reading():
    r, _, _ = read_of_small_bar(4)
    assert len(r.sheet.notes) == 4 and all(n.print_small for n in r.sheet.notes)


def test_a_big_note_says_nothing_of_small_print():
    hs = [head(100 + 60 * k, 0, 6) for k in range(4)]
    r, _, _ = page(hs, [(110 + 60 * k, 60.0, hs[k].y, [k], True) for k in range(4)], CLEFS)
    assert len(r.sheet.notes) == 4 and not any(n.print_small for n in r.sheet.notes)
