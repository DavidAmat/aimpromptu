"""Plan 02, the tab "Nota equivocada": a head on a ledger line that the search of lines left out (Nocturnes p. 80, Mazurkas p. 23)."""

from test_omr_assembly import TOP, staffs

X = 500


def on_line(y, left=True, right=True, reach=17):
    """A head under the pentagrama with a stroke that leaves it at ``y``."""
    ps = staffs()
    ps.ledgers = []
    ink = ps.no_lines
    ink[y - 10:y + 11, X - 12:X + 13] = 0
    if left:
        ink[y - 2:y + 3, X - reach:X] = 0
    if right:
        ink[y - 2:y + 3, X:X + reach] = 0
    return ps


BOTTOM = int(TOP[0]) + 80  # the fifth line of the upper pentagrama
LOW = BOTTOM + 17  # a head that measures 1.7 steps past it


def step_of(ps, y=LOW):
    return ps.head_step(0, float(X), float(y))


def test_nocturnes_p80_a_line_on_both_sides_of_the_head_is_a_ledger_line_close_to_the_pentagrama():
    assert step_of(on_line(LOW)) == 10


def test_mazurkas_p23_the_same_above_the_pentagrama():
    y = int(TOP[0]) - 17
    assert on_line(y).head_step(0, float(X), float(y)) == -2


def test_with_no_line_the_head_stays_in_the_next_space():
    assert step_of(on_line(LOW, left=False, right=False)) == 9


def test_a_tie_that_leaves_the_head_on_one_side_is_no_ledger_line():
    assert step_of(on_line(LOW, left=False)) == 9
    assert step_of(on_line(LOW, right=False)) == 9


def test_variations_p9_the_rim_of_a_head_beside_a_ledger_line_is_no_line_through_it():
    ps = on_line(LOW, left=False, right=False)
    ps.no_lines[LOW - 10:LOW + 11, X - 16:X + 17] = 0  # a wide head: its rim fills the place of the line
    assert step_of(ps) == 9


def test_etudes_p95_the_arm_of_a_sign_beside_the_head_is_no_ledger_line():
    ps = on_line(LOW)
    ps.no_lines[LOW - 12:LOW + 12, X - 17:X - 12] = 0  # a stroke of a natural, as tall as the head
    assert step_of(ps) == 9


def test_a_line_at_the_foot_of_the_head_is_no_line_through_its_middle():
    ps = on_line(LOW, left=False, right=False)
    ps.no_lines[LOW + 6:LOW + 10, X - 17:X + 18] = 0
    assert step_of(ps) == 9


def test_a_page_with_no_image_of_its_ink_keeps_the_old_reading():
    ps = on_line(LOW)
    ps.no_lines = None
    assert step_of(ps) == 9
