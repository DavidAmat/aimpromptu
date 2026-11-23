"""Plan 02, the tab "Nota equivocada": a key signature skips no sign, so a row that fits later places of the order lost the others to the network (Piano concerto 2 pp. 3 and 34)."""

from test_omr_assembly import CLEFS, SP, head, sign, staffs, y_of
from test_omr_loop import system_of

X0, PITCH = 90, 20  # the first sign of a row, and the distance between two signs


def stroke(ps, x, staff, step):
    """The stem of a flat on ``step``: it stands above the middle of its bowl."""
    y = int(y_of(staff, step))
    ps.no_lines[y - int(1.6 * SP):y + int(0.5 * SP), x:x + 2] = 0


def read_key(rows, ink=(), state=None, marks=(), strokes=()):
    """``rows``: per pentagrama the places of the order that the network saw, from 0. ``ink``: the places it missed that stand in the print. Flats on the steps of the two clefs of CLEFS."""
    from aitu_backend.omr.assembly import FLAT_STEPS, PageState

    ps = staffs()
    signs = []
    for staff, (places, clef) in enumerate(zip(rows, ("G2", "F4"))):
        for i in places:
            signs.append(sign("acc_flat", X0 + PITCH * i, staff, FLAT_STEPS[clef][i]))
        for i in ink:
            stroke(ps, X0 + PITCH * i - 7, staff, FLAT_STEPS[clef][i])
    for x, step in strokes:
        stroke(ps, x, 0, step)
    s = system_of(CLEFS + signs + list(marks), [head(300, 0, 6), head(300, 1, 2)], ps=ps, state=PageState(key=state or 0))
    return s.start_key({1: "G2", 2: "F4"}, s.clef_marks())


def test_concerto_2_p34_the_first_flat_missed_in_both_pentagramas_stands_in_the_ink():
    key, used = read_key([[1, 2, 3], [1, 2, 3]], ink=[0], state=-4)
    assert key == -4 and len(used) == 6


def test_concerto_2_p3_the_first_system_of_a_page_has_no_key_in_force_and_the_ink_says_it_all():
    assert read_key([[1, 2, 3], [1, 2, 3]], ink=[0])[0] == -4


def test_concerto_2_p3_a_row_with_a_hole_in_the_middle():
    assert read_key([[0, 1, 3], [0, 3]], ink=[1, 2])[0] == -4


def test_concerto_2_p3_one_sign_at_the_end_of_the_row_with_the_others_in_the_ink():
    assert read_key([[3], [3]], ink=[0, 1, 2])[0] == -4


def test_the_signs_of_a_first_chord_that_fit_the_order_have_no_ink_before_them():
    assert read_key([[1, 2], [1, 2]])[0] == 0


def test_one_place_with_no_ink_is_enough_to_stop_the_row():
    assert read_key([[1, 2, 3], [1, 2, 3]], ink=[])[0] == 0


def test_concerto_2_p34_a_sign_after_a_whole_row_does_not_take_the_stroke_of_the_row_for_a_missed_sign():
    from aitu_backend.omr.assembly import FLAT_STEPS

    note = [sign("acc_flat", X0 + PITCH * 4, 0, FLAT_STEPS["G2"][5])]  # the sign of a note, close after the row: it fits place 5, and place 4 has only the stroke of place 3
    tall_stem = [(X0 + PITCH * 3 - 7, FLAT_STEPS["G2"][4])]  # the stem of the sign of place 3 is as tall as the place 4 asks
    assert read_key([[0, 1, 2, 3], [0, 1, 2, 3]], marks=note, strokes=tall_stem)[0] == -4
