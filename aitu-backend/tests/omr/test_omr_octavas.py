"""Octava lines (plan 02b, phase 4): rows of long dashes (P052), and the side of a line between two pentagramas (P080, P065)."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.staffs import PageStaffs, StaffSystem

SPACE = 20.0


class FakeStaff:
    def __init__(self, top, x0=100.0, x1=1100.0):
        self.top, self.bottom, self.x0, self.x1, self.space = top, top + 80.0, x0, x1, SPACE

    def y(self, line, x):
        return self.top + line * SPACE


def one_staff():
    return PageStaffs((800, 1200), SPACE, 3.0, pentagramas=[FakeStaff(300.0)])


def three_staffs():
    return PageStaffs((1000, 1200), SPACE, 3.0, pentagramas=[FakeStaff(100.0), FakeStaff(300.0), FakeStaff(700.0)],
                      systems=[StaffSystem([0, 1], "run"), StaffSystem([2], "single")])


def eight(ink, y, x, holes=2):
    """An 8: 28 px tall, 22 wide, with two holes (one: an "e" or an "o"; none: an "s" or a "c")."""
    ink[y:y + 28, x:x + 22] = True
    if holes >= 1:
        ink[y + 4:y + 12, x + 6:x + 16] = False
    if holes >= 2:
        ink[y + 16:y + 24, x + 6:x + 16] = False


def dashes(ink, x0, x1, y, pitch, width=12):
    for x in range(x0, x1, pitch):
        ink[y:y + 3, x:x + width] = True


def long_line(pitch=36, letters=False, holes=2):
    """A row of dashes 1.8 staff spaces apart (P052: 1.62; Polonaises p. 93: 2.09) over the pentagrama, with its "8"; ``letters``: the end of "cresc." left of it."""
    ink = np.zeros((800, 1200), bool)
    dashes(ink, 300, 900, 200, pitch)
    eight(ink, 188, 262, holes)
    if letters:
        for x in (200, 222, 244):  # three letters of a word, 0.2 staff spaces apart
            ink[196:216, x:x + 16] = True
    return ink


def test_p052_long_dashes_after_a_sure_eight_are_an_octava_line():
    o = symbols.octavas_of(long_line(), one_staff())
    assert len(o) == 1 and o[0].above and o[0].number is not None and o[0].x1 > 880


def test_p052_without_the_rule_the_long_dashes_are_lost(monkeypatch):
    monkeypatch.setattr(symbols, "OCT_WIDE_SS", symbols.OCT_PITCH_SS)
    assert symbols.octavas_of(long_line(), one_staff()) == []


def test_p052_long_dashes_after_the_letters_of_cresc_are_no_line():
    assert symbols.octavas_of(long_line(letters=True), one_staff()) == []


def test_p052_the_letters_left_of_the_shape_are_what_rejects_cresc(monkeypatch):
    monkeypatch.setattr(symbols, "EIGHT_ALONE_SHARE", 1.0)
    assert len(symbols.octavas_of(long_line(letters=True), one_staff())) == 1


def test_p052_long_dashes_after_a_shape_with_one_hole_are_no_line():
    assert symbols.octavas_of(long_line(holes=1), one_staff()) == []


def test_p052_long_dashes_with_no_eight_are_no_line():
    ink = np.zeros((800, 1200), bool)
    dashes(ink, 300, 900, 200, 36)
    assert symbols.octavas_of(ink, one_staff()) == []


def test_p052_dashes_wider_than_2_2_staff_spaces_are_no_line_even_after_an_eight(monkeypatch):
    assert symbols.octavas_of(long_line(pitch=48), one_staff()) == []
    monkeypatch.setattr(symbols, "OCT_WIDE_SS", 2.6)
    assert len(symbols.octavas_of(long_line(pitch=48), one_staff())) == 1


def test_p052_a_line_of_long_dashes_goes_on_past_a_slur():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dashes(ink, 300, 600, 200, 36)
    dashes(ink, 740, 1000, 200, 36)  # 7 staff spaces of paper, where a slur cut the row
    o = symbols.octavas_of(ink, one_staff())
    assert len(o) == 1 and o[0].x1 > 960


def test_p052_long_dashes_with_no_eight_do_not_carry_on_a_dotted_line():
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dashes(ink, 300, 600, 200, 12, width=4)  # the usual dots
    dashes(ink, 700, 1000, 200, 36)  # the dashes of a "cresc." further on, at the same height
    o = symbols.octavas_of(ink, one_staff())
    assert len(o) == 1 and o[0].x1 < 620


def test_p052_a_row_of_the_usual_pitch_is_chained_as_before(monkeypatch):
    ink = np.zeros((800, 1200), bool)
    eight(ink, 188, 262)
    dashes(ink, 300, 600, 200, 12, width=4)
    ink[200:203, 634:638] = True  # a speck 2.3 staff spaces past the last dot
    assert symbols.octavas_of(ink, one_staff())[0].x1 < 620
    monkeypatch.setattr(symbols, "OCT_GAP_SS", symbols.OCT_WIDE_GAP_SS)  # the wide gap for every row would take the speck
    assert symbols.octavas_of(ink, one_staff())[0].x1 > 630


def black(x, y):
    return symbols.Head(x, y, "black", False, 0.9)


def between(hook):
    """A line 6 staff spaces under the second pentagrama (bottom 380) and 10 over the third (top 700), as the reader finds it: over the lower one."""
    ink = np.zeros((1000, 1200), bool)
    dashes(ink, 300, 700, 500, 12, width=4)
    if hook in ("down", "both"):
        ink[504:524, 700:703] = True
    if hook in ("up", "both"):
        ink[477:497, 700:703] = True
    return symbols.Octava(300.0, 700.0, 501.0, 2, True, (280.0, 501.0), hook in ("down", "both")), ink


def test_p080_a_line_with_its_hook_down_stays_over_the_lower_pentagrama():
    o, ink = between("down")
    heads = [black(x, 400.0) for x in (350.0, 450.0, 550.0, 650.0)] + [black(x, 640.0) for x in (400.0, 600.0)]  # 4 bass heads hang from above, 2 rise
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 2 and o.above


def test_p080_the_old_count_of_heads_moved_it_wrongly():
    o, ink = between("down")
    heads = [black(x, 400.0) for x in (350.0, 450.0, 550.0, 650.0)] + [black(x, 640.0) for x in (400.0, 600.0)]
    assert sum(380 < h.y < o.y for h in heads) > sum(o.y < h.y < 700 for h in heads)  # what the old rule counted: more heads over the line


def test_rondeaus_p84_the_hook_down_wins_over_nearer_heads_above():
    o, ink = between("down")
    heads = [black(400.0, 445.0), black(600.0, 560.0)]  # 2.8 staff spaces over the line, 3 under it
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 2 and o.above


def test_an_8vb_with_its_hook_up_under_its_notes_moves_to_the_pentagrama_above():
    o, ink = between("up")
    heads = [black(400.0, 450.0), black(600.0, 450.0), black(500.0, 650.0)]
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 1 and not o.above and o.hook


def test_a_hook_up_with_nearer_heads_under_it_stays_over_the_lower_pentagrama():
    o, ink = between("up")
    heads = [black(400.0, 420.0), black(500.0, 560.0)]
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 2 and o.above


def test_a_stroke_both_up_and_down_at_the_end_is_no_hook_up():
    o, ink = between("both")  # a stem through the end of the line
    heads = [black(400.0, 450.0), black(500.0, 650.0)]
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 2 and o.above


def test_a_line_with_no_hook_stays_over_the_lower_pentagrama():
    o, ink = between("none")  # Minor works p. 19: the heads over it stand nearer (3.71 against 3.94 staff spaces); it is an 8va
    heads = [black(400.0, 430.0), black(500.0, 580.0)]
    symbols.place_octavas([o], heads, three_staffs(), ink)
    assert o.staff == 2 and o.above
