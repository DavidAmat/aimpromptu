"""Plan 02, the cards of small print the user marked in the Figura tab on 2026-11-07: one test per rule, named after the page that showed the fault, on small drawn fixtures (the style of ``test_omr_fig5``)."""

from fractions import Fraction as F

import numpy as np

from aitu_backend.omr import rhythm, symbols
from aitu_backend.omr.assembly import Chord
from aitu_backend.omr.symbols import Head, Mark, Stem
from test_omr_assembly import SP, W, head, staffs, y_of
from test_omr_loop import free_page, maps_of, stem_up

# ------------------------------------------------------------------ the size of a chord in a system printed small


def small_print(n=14, size=0.78, width=0.84):
    """A system printed small: n chords of one head, each on its stem."""
    heads = [head(100 + 40 * k, 0, 4, width=width) for k in range(n)]
    for h in heads:
        h.size = size
    return heads, [Chord([k], 1, heads[k].x, k, False, bar=0) for k in range(n)]


def add_small(heads, chords, x, stem, size, width=0.54, step=2, kind="black", up=False, level=1):
    """A chord the network called small, on the stem ``stem`` or on one of its own."""
    h = head(x, 0, step, kind=kind, small=True, width=width)
    h.size = size
    heads.append(h)
    c = Chord([len(heads) - 1], 1, x, stem, up, level=level, figure=4 * 2 ** level, small=True, bar=0)
    chords.append(c)
    return c


def solve(heads, chords, length):
    return rhythm.solve(chords, [], heads, [], SP, F(length), [], 1300.0, fixed=True)


def test_piano_concerto_2_p3_the_two_notes_of_an_octave_are_one_chord():
    heads, chords = small_print()
    add_small(heads, chords, heads[5].x, 5, 0.65)
    solve(heads, chords, 14)
    assert len(chords) == 14
    assert chords[5].heads == [5, 14] and not chords[5].small and chords[5].time == 5


def test_a_chord_joined_on_its_stem_comes_out_once_in_the_list_of_the_system():
    heads, chords = small_print()
    c = add_small(heads, chords, heads[5].x, 5, 0.65)
    solve(heads, chords, 14)
    assert not any(x is c for x in chords)


def test_piano_concerto_1_p3_a_chord_of_four_stands_where_most_of_its_heads_stand():
    heads, chords = small_print()
    chords[5].x = 226.0  # the head on the far side of its stem, a second away
    x = heads[5].x
    add_small(heads, chords, x, 5, 0.81, step=2)
    chords[-1].heads += [_extra(heads, x, 0.76, 0), _extra(heads, x, 0.87, -2)]
    solve(heads, chords, 14)
    assert chords[5].x == x and len(chords[5].heads) == 4


def _extra(heads, x, size, step):
    h = head(x, 0, step, small=True, width=0.5)
    h.size = size
    heads.append(h)
    return len(heads) - 1


def test_a_chord_keeps_its_place_when_it_has_more_heads_than_the_part_cut_from_it():
    heads, chords = small_print()
    chords[5].heads.append(_extra(heads, heads[5].x, 0.8, 6))
    chords[5].x = 310.0
    add_small(heads, chords, 300.0, 5, 0.65)
    solve(heads, chords, 14)
    assert chords[5].x == 310.0


def test_a_blanca_and_a_negra_on_one_stem_stay_two_chords_in_small_print():
    heads, chords = small_print()
    heads[5].kind = "half"
    add_small(heads, chords, heads[5].x, 5, 0.75, width=0.8)
    solve(heads, chords, 14)
    assert len(chords) == 15


def test_stems_up_and_down_of_one_stroke_stay_two_chords_in_small_print():
    heads, chords = small_print()
    add_small(heads, chords, heads[5].x, 5, 0.75, up=True)
    solve(heads, chords, 14)
    assert len(chords) == 15


def test_preludes_p18_two_sizes_on_one_stem_stay_two_chords_in_big_print():
    heads, chords = small_print(size=1.08, width=1.2)
    c = add_small(heads, chords, heads[5].x, 5, 0.8, width=0.85)
    solve(heads, chords, 14)
    assert len(chords) == 15 and c.small


def test_piano_concerto_2_p3_a_head_cut_in_half_by_a_line_keeps_its_size():
    heads, chords = small_print()
    c = add_small(heads, chords, 760.0, 99, 0.74, width=0.49)
    assert rhythm._same_size([c], chords, heads) == [c]


def test_piano_concerto_2_p3_one_head_proves_the_print_of_its_chord():
    heads, chords = small_print()
    c = add_small(heads, chords, 760.0, 99, 0.78)
    c.heads.append(_extra(heads, 760.0, 0.61, 6))
    assert rhythm._same_size([c], chords, heads) == [c]


def test_piano_concerto_2_p3_normal_is_the_print_of_the_whole_system_and_not_of_what_is_left():
    heads, chords = small_print(size=0.78)
    a = add_small(heads, chords, 760.0, 99, 0.72)
    b = add_small(heads, chords, 800.0, 98, 0.95)
    assert a in rhythm._same_size([a], chords, heads)
    assert rhythm._same_size([a, b], [a, b], heads) == [b]  # the median of two is what the old rule would have asked


def test_variations_p9_a_tiny_head_stays_a_decoration_note_of_a_small_system():
    heads, chords = small_print(size=0.75)
    c = add_small(heads, chords, 760.0, 99, 0.47, width=0.45)
    assert rhythm._same_size([c], chords, heads) == []


def test_a_flagged_chord_of_small_print_goes_in_time_beside_a_chord_of_the_other_hand():
    heads, chords = small_print(n=13)
    c = add_small(heads, chords, 620.0, 99, 0.74, width=0.49)
    solve(heads, chords, 13)
    assert not c.small and not c.grace and c.print_small


def test_piano_concerto_1_p16_a_head_joined_to_its_chord_is_no_small_head_for_a_tie():
    heads, chords = small_print()
    add_small(heads, chords, heads[5].x, 5, 0.76)
    solve(heads, chords, 14)
    assert not any(heads[i].small for i in chords[5].heads)


def test_piano_concerto_2_p3_a_chord_left_over_is_measured_against_the_whole_system():
    heads, chords = small_print(n=13)
    a = add_small(heads, chords, 620.0, 99, 0.72)
    add_small(heads, chords, 660.0, 98, 0.95)
    solve(heads, chords, 15)
    assert not a.small


# ------------------------------------------------------------------ the flag of a small stem


def short_flag():
    """A stem up with a flag that ends 0.6 staff spaces from it, as on Piano concerto 2 p. 3: solid at the stem, and falling to the right."""
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(12):
        ink[104:116 + 3 * k, 102 + k] = True
    return ink


def flags_of(ink, small, far_head=None):
    heads = [Head(90.0, 300.0, "black", small, 0.9)]
    if far_head is not None:
        heads.append(Head(90.0, 230.0, "black", far_head, 0.9))
    stems = [Stem(101.0, 100.0, 300.0, heads=list(range(len(heads))), up=True, small=small and far_head is not False)]
    symbols.flags_in_ink(heads, stems, [], ink, 20.0)
    return stems[0].flags


def test_piano_concerto_2_p3_a_flag_of_small_print_ends_sooner():
    assert flags_of(short_flag(), True) == 1


def test_piano_concerto_2_p3_one_small_head_of_an_octave_tells_the_print_of_its_flag():
    assert flags_of(short_flag(), True, far_head=False) == 1


def flag_past_the_rows():
    """Stem up, free for 2.2 staff spaces: the rows searched end inside a flag, so its two columns end together."""
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(12):
        ink[104 + k:140, 102 + k] = True
    return ink


def flags_on_a_short_stem(ink, small):
    heads = [Head(90.0, 144.0, "black", small, 0.9)]
    stems = [Stem(101.0, 100.0, 144.0, heads=[0], up=True, small=small)]
    symbols.flags_in_ink(heads, stems, [], ink, 20.0)
    return stems[0].flags


def test_piano_concerto_2_p3_a_short_stem_cuts_its_flag_and_the_top_of_the_flag_still_falls():
    assert flags_on_a_short_stem(flag_past_the_rows(), True) == 1


def test_a_stroke_that_rises_on_a_short_stem_is_no_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(12):
        ink[116 - k:140, 102 + k] = True
    assert flags_on_a_short_stem(ink, True) == 0


def test_a_big_stem_keeps_the_old_shape_of_a_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(18):
        ink[104 + k:140, 102 + k] = True
    assert flags_on_a_short_stem(ink, False) == 0


def test_strokes_that_end_level_inside_the_rows_are_no_cut_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(12):
        ink[104 + k:126, 102 + k] = True
    assert flags_of(ink, True) == 0


def beside_a_sign(small, reach):
    """A flag with a root of 10 px along its stem, and a sign at its right: a root of big print is 12."""
    ink = np.zeros((600, 300), bool)
    heads, stems = stem_up(ink)
    heads[0].small = small
    for k in range(reach):
        ink[194 + k // 2:201 + 2 * k, 102 + k] = True
    symbols.flags_in_ink(heads, stems, [Mark("acc_natural", 140.0, 230.0, 0.9)], ink, 20.0, free_page())
    return stems[0].flags


def test_piano_concerto_2_p3_beside_a_sign_the_root_of_a_small_flag_is_shorter():
    assert beside_a_sign(True, 12) == 1


def test_beside_a_sign_a_big_stem_asks_for_the_root_of_big_print():
    assert beside_a_sign(False, 18) == 0


def test_a_stroke_that_short_beside_a_big_stem_is_no_flag():
    assert flags_of(short_flag(), False) == 0


def test_a_bare_small_stem_has_no_flag():
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    assert flags_of(ink, True) == 0


def two_thin_beams():
    """Scherzos p. 18: the two beams of small notes, with no neighbour found: two strokes that fall away at the far reach, and nearer the stem the first one ends too soon for the shape of a flag."""
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    for k in range(17):
        ink[100 + k // 2:107 + k // 2, 102 + k] = True
        ink[111 + k:119 + k, 102 + k] = True
    ink[110:113, 112] = False
    return ink


def test_scherzos_p18_two_thin_beams_of_a_small_stem_are_still_read_at_the_far_reach():
    assert flags_of(two_thin_beams(), True) == 2


def tie_beside_a_stem():
    """Piano concerto 1 p. 4: a stem up with no flag, and a tie that starts beside it, under its tip, and rises to the right."""
    ink = np.zeros((500, 300), bool)
    ink[100:300, 100:102] = True
    ink[125:132, 104:110] = True
    ink[123:127, 110:114] = True
    ink[129:132, 110:114] = True
    ink[121:125, 114:130] = True
    return ink


def test_piano_concerto_1_p4_a_tie_beside_a_small_stem_is_no_flag():
    assert flags_of(tie_beside_a_stem(), True) == 0


# ------------------------------------------------------------------ a whole note of small print


def blank():
    return np.zeros((300, 400), bool)


def ring(ink, x=100, y=100, wide=26, tall=19, slit=6):
    """An oval as on Piano concerto 2 p. 3: 26 px across, 19 tall, on a staff space of 20, with a narrow white slit."""
    yy, xx = np.mgrid[:ink.shape[0], :ink.shape[1]]
    ink |= ((xx - x) / (wide / 2)) ** 2 + ((yy - y) / (tall / 2)) ** 2 <= 1
    ink &= ~((abs(xx - x) <= slit // 2) & (abs(yy - y) <= 5))
    return ink


def head_mask(ink):
    return ink.copy()


def test_piano_concerto_2_p3_a_ring_alone_in_its_ink_is_found():
    ink = ring(blank())
    [(x, y)] = symbols._rings(ink, head_mask(ink), 20.0)
    assert abs(x - 100) <= 2 and abs(y - 100) <= 2


def test_a_big_whole_note_is_such_a_ring_too():
    ink = ring(blank(), wide=34, tall=24, slit=12)
    assert len(symbols._rings(ink, head_mask(ink), 20.0)) == 1


def test_a_ring_with_no_white_in_it_is_a_blot():
    ink = ring(blank(), slit=-2)
    ink[95:106, 96:105] = True
    assert symbols._rings(ink, head_mask(ink), 20.0) == []


def test_a_ring_with_a_stem_joined_to_it_is_left_to_the_stem():
    ink = ring(blank())
    ink[40:100, 112:114] = True
    assert symbols._rings(ink, head_mask(ink), 20.0) == []


def test_the_bowl_of_a_flat_stands_and_is_no_ring():
    ink = ring(blank(), wide=18, tall=25)
    assert symbols._rings(ink, head_mask(ink), 20.0) == []


def test_a_small_letter_is_too_narrow_for_a_ring():
    ink = blank()
    ink[100:114, 100:118] = True  # 0.9 staff spaces across, and it lies: only its width tells it from a ring
    ink[104:110, 106:112] = False
    assert symbols._rings(ink, head_mask(ink), 20.0) == []


def test_a_ring_too_wide_for_a_head_is_no_ring():
    ink = blank()
    ink[100:120, 100:152] = True
    ink[105:115, 110:140] = False
    assert symbols._rings(ink, head_mask(ink), 20.0) == []


def test_a_ring_where_the_head_mask_is_silent_is_nothing():
    ink = ring(blank())
    assert symbols._rings(ink, np.zeros_like(ink), 20.0) == []


class _Pent:
    x0, x1, top, bottom = 50.0, 350.0, 60.0, 140.0


class _Staffs:
    """A pentagrama from y 60 to 140, and only what ``small_wholes`` asks."""

    space = 20.0
    pentagramas = [_Pent()]

    def __init__(self, ink):
        self.no_lines = np.where(ink, 0, 255).astype(np.uint8)

    def head_step(self, staff, x, y):
        return 4


def test_piano_concerto_2_p3_the_ring_is_a_whole_note_in_time():
    ink = ring(blank())
    heads = []
    symbols.small_wholes(heads, head_mask(ink), _Staffs(ink))
    [h] = heads
    assert h.kind == "whole" and not h.small and h.staff == 0 and h.step == 4


def test_a_ring_off_the_pentagrama_is_no_note():
    ink = ring(blank(), y=200)
    heads = []
    symbols.small_wholes(heads, head_mask(ink), _Staffs(ink))
    assert heads == []


def test_a_ring_beyond_the_end_of_the_pentagrama_is_no_note():
    ink = ring(blank(), x=380)
    heads = []
    symbols.small_wholes(heads, head_mask(ink), _Staffs(ink))
    assert heads == []


def test_a_ring_on_a_head_the_network_knows_adds_nothing():
    ink = ring(blank())
    heads = [Head(100.0, 100.0, "whole", False, 0.9, 0, 4)]
    symbols.small_wholes(heads, head_mask(ink), _Staffs(ink))
    assert len(heads) == 1


def test_a_page_with_no_print_without_lines_has_no_ring():
    st = _Staffs(blank())
    st.no_lines = None
    heads = []
    symbols.small_wholes(heads, blank(), st)
    assert heads == []


def test_piano_concerto_2_p3_the_reader_of_a_page_finds_the_whole_note_the_network_does_not_see():
    ps = staffs()
    ps.no_lines = ps.no_lines.copy()
    ink = ring(np.zeros((600, W), bool), x=300, y=int(y_of(0, 3)))
    ps.no_lines[ink] = 0
    ps.no_ledgers = ps.no_lines.copy()
    sym = symbols.read_symbols(maps_of({}, head=ink), ps, np.zeros((600, W), bool))
    assert [(h.kind, h.staff) for h in sym.heads] == [("whole", 0)]
