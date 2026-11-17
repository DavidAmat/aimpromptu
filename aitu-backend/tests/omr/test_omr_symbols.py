"""Plan 02, phase 7: labels of the symbol network, peaks, and the geometry of stems, beams and flags."""

import numpy as np
import pytest

from aitu_backend.omr import symbols, symnet

SPACE = 20.0


def head(x, y, cls="notehead_black"):
    return {"cls": cls, "box": [x - 12, y - 9, x + 12, y + 9], "staff": 1}


def test_every_centre_class_has_a_map():
    assert symnet.centre_class({"cls": "notehead_half"}) == "head_half"
    assert symnet.centre_class({"cls": "keysig_flat"}) == "acc_flat"  # the sign is the same; phase 8 tells them apart by rules
    assert symnet.centre_class({"cls": "clef_g_small"}) == "clef_g"
    assert symnet.centre_class({"cls": "stem"}) is None


@pytest.mark.parametrize("glyph,want", [("rest8th", "rest_8"), ("E4E7", "rest_16"), ("restHalf", "rest_long"), ("E4E5", "rest_4")])
def test_a_rest_takes_its_class_from_its_glyph_in_both_renderers(glyph, want):
    assert symnet.centre_class({"cls": "rest", "glyph": glyph}) == want


@pytest.mark.parametrize("glyph,want", [("flag8thUp", "flag_1"), ("flag16thDown", "flag_2"), ("flag32ndUp", "flag_3"), ("flag64thUp", "flag_3"),
                                        ("E241", "flag_1"), ("E243", "flag_2"), ("E246", "flag_3")])
def test_a_flag_counts_its_levels_in_both_renderers(glyph, want):
    assert symnet.centre_class({"cls": "flag", "glyph": glyph}) == want


def test_a_symbol_with_no_glyph_name_is_ignored_not_punished():
    ink = np.ones((100, 100), bool)
    cen, msk, ign = symnet.targets([{"cls": "rest", "box": [40, 40, 60, 60]}], ink)
    assert cen.max() == 0 and ign[50, 50] and not ign[10, 10]


def test_two_heads_a_step_apart_are_two_peaks():
    ink = np.ones((120, 120), bool)
    cen, _, _ = symnet.targets([head(60, 50), head(60, 60)], ink)
    xs, ys, _ = symnet.peaks(cen[symnet.CI["head_black"]], 0.5)
    assert len(ys) == 2 and abs(sorted(ys)[0] - 50) < 0.6 and abs(sorted(ys)[1] - 60) < 0.6
    assert np.allclose(xs, 60, atol=0.6)


def test_equal_values_around_a_peak_are_one_peak():
    a = np.zeros((30, 30), np.float32)
    a[10:12, 10:12] = 0.8
    assert len(symnet.peaks(a, 0.5)[0]) == 1


def test_a_mask_is_the_ink_inside_the_box_and_a_beam_stops_at_the_stem():
    ink = np.zeros((80, 80), bool)
    ink[30:40, 10:70] = True  # a beam
    ink[20:60, 40:43] = True  # a stem through it
    syms = [{"cls": "beam", "box": [10, 30, 70, 40]}, {"cls": "stem", "box": [40, 20, 43, 60]}]
    _, msk, _ = symnet.targets(syms, ink)
    beam, stem = msk[symnet.MI["beam"]], msk[symnet.MI["stem"]]
    assert beam[35, 20] and stem[50, 41] and not beam[35, 41]
    assert not beam[5, 5]


def test_a_curve_leaves_out_what_it_passes_over():
    ink = np.zeros((60, 100), bool)
    ink[30, 10:90] = True
    ink[20:40, 45:52] = True
    syms = [{"cls": "slur", "box": [10, 25, 90, 35]}, head(48, 30)]
    syms[1]["box"] = [45, 20, 52, 40]
    _, msk, _ = symnet.targets(syms, ink)
    assert msk[symnet.MI["curve"]][30, 20] and not msk[symnet.MI["curve"]][30, 48]


def test_one_box_for_the_dots_of_a_chord_becomes_one_dot_each():
    ink = np.zeros((100, 60), bool)
    ink[20:26, 30:36] = True
    ink[60:66, 30:36] = True
    out = symnet.split_dots([{"cls": "dot", "box": [29, 19, 37, 67]}, {"cls": "stem", "box": [0, 0, 2, 50]}], ink)
    dots = [s for s in out if s["cls"] == "dot"]
    assert len(dots) == 2 and len(out) == 3
    assert {round((d["box"][1] + d["box"][3]) / 2) for d in dots} == {23, 63}


def test_a_small_dot_box_stays_as_it_is():
    s = {"cls": "dot", "box": [10, 10, 16, 16]}
    assert symnet.split_dots([s], np.zeros((30, 30), bool)) == [s]


def test_peaks_give_a_position_finer_than_a_pixel():
    a = np.zeros((40, 40), np.float32)
    symnet._stamp(a, 20.3, 15.7, 1.6)
    x, y, s = symnet.peaks(a, 0.5)
    assert len(x) == 1 and abs(x[0] - 20.3) < 0.15 and abs(y[0] - 15.7) < 0.15


def test_a_nick_in_a_stem_does_not_cut_it_and_a_short_stroke_is_not_a_stem():
    m = np.zeros((200, 60), bool)
    m[20:120, 30:32] = True
    m[60:63, 30:32] = False  # a nick of the line removal
    m[150:165, 10:12] = True  # 15 px: under STEM_MIN_SS
    st = symbols.stems_of(m, SPACE)
    assert len(st) == 1 and st[0].top == 20 and st[0].bottom == 120


def make_group(n_beams, *, top=40, thick=10, gap=5, fuse=False):
    """A stem going up from a head, with beams on its right."""
    mask = np.zeros((220, 200), bool)
    st = symbols.Stem(x=60.0, top=float(top), bottom=160.0, up=True)
    y = top
    for i in range(n_beams):
        mask[y:y + thick, 62:180] = True
        y += thick + gap
    if fuse:
        mask[top:y - gap, 62:180] = True
    return mask, st


@pytest.mark.parametrize("n", [1, 2, 3, 4])
@pytest.mark.parametrize("fuse", [False, True])
def test_beams_at_a_tip_are_counted_also_when_a_dark_scan_fuses_them(n, fuse):
    mask, st = make_group(n, fuse=fuse)
    runs = symbols._runs_at_tip(mask, st, 1, SPACE)
    assert symbols._count(runs, 10.0, SPACE) == n


def test_a_beam_that_crosses_the_stem_far_from_its_tip_does_not_count():
    mask, st = make_group(1)
    mask[120:130, 62:180] = True  # another group's beam, near the head
    assert symbols._count(symbols._runs_at_tip(mask, st, 1, SPACE), 10.0, SPACE) == 1


def test_a_stem_with_no_beam_at_its_tip_has_level_zero():
    mask = np.zeros((220, 200), bool)
    mask[120:130, 62:180] = True
    st = symbols.Stem(x=60.0, top=40.0, bottom=160.0, up=True)
    assert symbols._runs_at_tip(mask, st, 1, SPACE) == []


def test_a_stem_going_down_counts_from_its_bottom():
    mask = np.zeros((220, 200), bool)
    mask[150:160, 20:58] = True
    mask[135:145, 20:58] = True
    st = symbols.Stem(x=60.0, top=40.0, bottom=160.0, up=False)
    assert symbols._count(symbols._runs_at_tip(mask, st, -1, SPACE), 10.0, SPACE) == 2


def heads_and_stem():
    stem = symbols.Stem(x=100.0, top=20.0, bottom=120.0)
    heads = [symbols.Head(88.0, 120.0, "black", False, 0.9), symbols.Head(112.0, 110.0, "black", False, 0.9),
             symbols.Head(300.0, 100.0, "black", False, 0.9)]
    return heads, stem


def test_heads_on_both_sides_of_a_stem_belong_to_it_and_a_far_head_does_not():
    heads, stem = heads_and_stem()
    symbols.link(heads, [stem], np.zeros((200, 400), bool), SPACE)
    assert stem.heads == [0, 1] and heads[2].stems == [] and stem.up is True


def test_a_head_between_two_stems_takes_both():
    h = symbols.Head(100.0, 100.0, "black", False, 0.9)
    up = symbols.Stem(x=112.0, top=20.0, bottom=100.0)
    down = symbols.Stem(x=88.0, top=100.0, bottom=180.0)
    symbols.link([h], [up, down], np.zeros((220, 300), bool), SPACE)
    assert sorted(h.stems) == [0, 1] and up.up is True and down.up is False


def test_a_flag_goes_to_the_stem_at_its_left_near_the_tip():
    stem = symbols.Stem(x=100.0, top=20.0, bottom=120.0, heads=[0], up=True)
    other = symbols.Stem(x=40.0, top=20.0, bottom=120.0, heads=[1], up=True)
    symbols.link_flags([other, stem], [symbols.Mark("flag_2", 112.0, 45.0, 0.9)], SPACE)
    assert stem.flags == 2 and other.flags == 0


def test_the_level_of_a_head_is_the_most_on_its_stems():
    h = symbols.Head(100.0, 100.0, "black", False, 0.9, stems=[0, 1])
    ps = symbols.PageSymbols([h], [symbols.Stem(0, 0, 1, levels=(0, 1)), symbols.Stem(0, 0, 1, levels=(3, 0))], [], [], [])
    assert ps.level(h) == 3


def test_every_class_with_a_centre_is_in_one_family():
    flat = [c for f in symnet.FAMILIES for c in f]
    assert sorted(flat) == sorted(c for c in symnet.CENTRES if c != "unused")
    assert len(flat) == len(set(flat))


class FakeStaff:
    def __init__(self, top, x0=0.0, x1=2000.0):
        self.top, self.bottom, self.x0, self.x1, self.space = top, top + 80.0, x0, x1, SPACE

    def y(self, line, x):
        return self.top + line * SPACE


def two_staffs(ledgers):
    from aitu_backend.omr.staffs import Ledger, PageStaffs

    ps = PageStaffs((1000, 2000), SPACE, 3.0, pentagramas=[FakeStaff(100.0), FakeStaff(400.0)])
    ps.ledgers = [Ledger(k, n, 90.0, 130.0, y) for k, n, y in ledgers]
    return ps


def test_the_ledger_lines_say_which_pentagrama_a_head_between_two_counts_from():
    ps = two_staffs([(1, -1, 380.0), (1, -2, 360.0), (1, -3, 340.0), (1, -4, 320.0), (1, -5, 300.0)])
    assert symbols._staff_of(ps, 110.0, 290.0, 0) == 1  # nearer the upper pentagrama, on the stack of the lower one


def test_a_head_with_no_ledger_lines_stays_with_the_nearest_pentagrama():
    assert symbols._staff_of(two_staffs([]), 110.0, 200.0, 0) == 0


def test_a_head_inside_a_pentagrama_never_moves():
    assert symbols._staff_of(two_staffs([(1, -1, 380.0)]), 110.0, 150.0, 0) == 0


def test_a_head_far_from_the_pentagrama_with_no_ledger_line_is_loose():
    ps = two_staffs([])
    h = symbols.Head(110.0, 40.0, "half", False, 0.9, staff=0, step=-6)
    assert symbols._loose(ps, np.zeros((1000, 2000), bool), h)


def test_a_head_with_the_line_of_a_ledger_beside_it_is_not_loose_when_the_stack_was_missed():
    ps = two_staffs([])
    lines = np.zeros((1000, 2000), bool)
    lines[79:82, 80:140] = True  # where the first ledger line above stands
    assert not symbols._loose(ps, lines, symbols.Head(110.0, 40.0, "black", False, 0.9, staff=0, step=-6))


def test_a_head_on_the_first_ledger_line_needs_no_more_proof():
    assert not symbols._loose(two_staffs([]), np.zeros((1000, 2000), bool), symbols.Head(110.0, 80.0, "black", False, 0.9, staff=0, step=-2))


def staffs_at(top=300.0):
    from aitu_backend.omr.staffs import PageStaffs

    return PageStaffs((800, 1200), SPACE, 3.0, pentagramas=[FakeStaff(top, 100.0, 1100.0)])


def system_of_two():
    from aitu_backend.omr.staffs import PageStaffs, StaffSystem

    return PageStaffs((800, 1200), SPACE, 3.0, pentagramas=[FakeStaff(100.0, 100.0, 1100.0), FakeStaff(420.0, 100.0, 1100.0)],
                      systems=[StaffSystem([0, 1], "run")])


def eight(ink, y, x):
    """An 8: 28 px tall, 22 wide, with two holes."""
    ink[y:y + 28, x:x + 22] = True
    ink[y + 4:y + 12, x + 6:x + 16] = False
    ink[y + 16:y + 24, x + 6:x + 16] = False


def dotted(ink, x0, x1, y, pitch=12):
    for x in range(x0, x1, pitch):
        ink[y:y + 3, x:x + 4] = True


def test_a_dotted_line_with_its_eight_and_its_hook_is_an_extent():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 200)
    eight(ink, 188, 262)  # the 8
    ink[200:225, 703:706] = True  # the hook
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and o[0].above and o[0].number is not None and o[0].hook
    assert abs(o[0].x0 - 302) < 2 and abs(o[0].x1 - 705) < 3  # the line ends at its hook


def test_a_dotted_line_that_comes_from_the_system_before_has_no_number():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 120, 500, 200)
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and o[0].number is None and not o[0].hook


def test_a_dotted_line_under_the_pentagrama_is_an_8vb():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 460)
    eight(ink, 448, 262)
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and not o[0].above


@pytest.mark.parametrize("pitch", [90, 200])
def test_the_dashes_of_cresc_are_too_far_apart(pitch):
    ink = np.zeros((800, 1200), bool)
    for x in range(200, 1100, pitch):
        ink[200:203, x:x + 12] = True
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_marks_inside_the_pentagrama_are_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 340)
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_a_short_row_counts_only_with_its_eight():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 350, 200)
    assert symbols.octavas_of(ink, staffs_at()) == []
    eight(ink, 188, 262)
    assert len(symbols.octavas_of(ink, staffs_at())) == 1


def test_a_dotted_line_between_two_pentagramas_is_over_the_lower_one():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 240)  # nearer the upper pentagrama
    eight(ink, 228, 262)
    o = symbols.octavas_of(ink, system_of_two())
    assert len(o) == 1 and o[0].staff == 1 and o[0].above


def test_a_line_cut_by_a_slur_is_one_line_and_keeps_its_eight():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dotted(ink, 300, 400, 200)
    dotted(ink, 520, 800, 200)
    ps = staffs_at()
    o = symbols.octavas_of(ink, ps)
    assert len(o) == 1 and o[0].number is not None and o[0].x1 > 780


def test_the_eight_can_stand_past_dots_hidden_by_a_slur():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dotted(ink, 400, 700, 200)
    assert symbols.octavas_of(ink, staffs_at())[0].number is not None


def test_a_row_of_marks_at_the_foot_of_the_page_is_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 600)  # 11 staff spaces under the last pentagrama
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_a_row_close_to_the_pentagrama_is_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 700, 292)
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_a_row_with_no_eight_far_from_the_start_of_the_pentagrama_is_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 500, 700, 200)
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_the_dots_of_a_line_of_text_are_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 150, 800, 200, pitch=20)
    for x in range(160, 800, 20):
        ink[185:202, x:x + 10] = True  # letters between the dots
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_an_eight_that_touches_a_slur_is_still_found():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 500, 900, 200)
    eight(ink, 188, 462)
    ink[186:189, 300:490] = True  # the slur that touches it: the shape is too wide to be an 8
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and o[0].number is not None


def test_a_broken_piece_of_a_line_just_under_a_pentagrama_is_not_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 120, 500, 190)  # 10 px under the upper pentagrama: far from the lower one, which it would be "over"
    assert symbols.octavas_of(ink, system_of_two()) == []


def page_of_heads(widths):
    mask = np.zeros((100, 60 * len(widths) + 60), bool)
    heads = []
    for i, w in enumerate(widths):
        x = 40 + 60 * i
        mask[45:55, x - w // 2:x - w // 2 + w] = True
        heads.append(symbols.Head(float(x), 50.0, "black", False, 0.9))
    return heads, mask


def test_the_width_of_a_head_is_measured_and_its_size_stays_the_network_s():
    heads, mask = page_of_heads([24, 17])
    heads[1].small = True
    symbols.measure_sizes(heads, mask, 20.0)
    assert heads[0].width == pytest.approx(1.2) and heads[1].width == pytest.approx(0.85)
    assert not heads[0].small and heads[1].small


def three_staffs():
    from aitu_backend.omr.staffs import PageStaffs, StaffSystem

    return PageStaffs((1000, 1200), SPACE, 3.0, pentagramas=[FakeStaff(100.0, 100.0, 1100.0), FakeStaff(300.0, 100.0, 1100.0), FakeStaff(700.0, 100.0, 1100.0)],
                      systems=[StaffSystem([0, 1], "run"), StaffSystem([2], "single")])


def line_at(y):
    return symbols.Octava(300.0, 700.0, y, 2, True, (280.0, y), False)


def test_a_line_between_two_systems_with_its_notes_under_it_stays_over_the_next_system():
    o = line_at(500.0)  # nearer the upper system, as 14 of 14 on the real pages
    symbols.place_octavas([o], [symbols.Head(400.0, 640.0, "black", False, 0.9), symbols.Head(500.0, 650.0, "black", False, 0.9)], three_staffs())
    assert o.staff == 2 and o.above


def test_a_line_with_its_notes_over_it_and_its_hook_up_is_an_8vb_of_the_pentagrama_above():
    o = line_at(500.0)
    ink = np.zeros((1000, 1200), bool)
    ink[470:492, 700:703] = True  # the hook points up, to the notes over the line (plan 02b, phase 4: the count of heads alone moved 9 real 8va lines)
    symbols.place_octavas([o], [symbols.Head(400.0, 420.0, "black", False, 0.9), symbols.Head(500.0, 430.0, "black", False, 0.9)], three_staffs(), ink)
    assert o.staff == 1 and not o.above


def test_a_line_with_no_heads_near_it_stays_where_it_is():
    o = line_at(500.0)
    symbols.place_octavas([o], [], three_staffs())
    assert o.staff == 2 and o.above


def test_a_long_line_that_drifts_on_a_leaning_page_is_one_line():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dotted(ink, 300, 500, 200)
    dotted(ink, 600, 1000, 212)
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and o[0].number is not None and o[0].x1 > 980


def test_a_digit_with_no_hole_is_not_an_eight():
    ink = np.zeros((800, 1200), bool)
    dotted(ink, 300, 350, 200)
    ink[188:216, 262:284] = True  # solid ink: a digit
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_specks_in_a_row_have_uneven_gaps():
    ink = np.zeros((800, 1200), bool)
    x = 150
    for gap in [8, 30, 9, 26, 7, 28, 10, 31, 8, 27, 9, 30, 11, 26] * 2:
        ink[200:203, x:x + 4] = True
        x += gap
    assert symbols.octavas_of(ink, staffs_at()) == []


def test_a_few_marks_past_a_slur_carry_a_line_on():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dotted(ink, 300, 500, 200)
    dotted(ink, 580, 625, 200)  # 4 marks: not a line by themselves
    o = symbols.octavas_of(ink, staffs_at())
    assert len(o) == 1 and o[0].x1 > 610


def test_a_line_with_its_eight_may_have_uneven_gaps():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    x = 300
    for gap in [8, 30, 9, 26, 7, 28, 10, 31, 8, 27, 9, 30, 11, 26] * 2:
        ink[200:203, x:x + 4] = True
        x += gap
    assert len(symbols.octavas_of(ink, staffs_at())) == 1


def test_the_feet_of_a_word_are_not_a_short_dotted_line():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)  # a letter with a hole
    dotted(ink, 300, 350, 200)
    ink[183:203, 322:332] = True  # the next letter stands on the row
    assert symbols.octavas_of(ink, staffs_at()) == []
