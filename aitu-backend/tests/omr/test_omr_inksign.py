"""Plan 02, wrong notes in small print: a sign the network does not see at all is read from its own ink, by its strokes, when a head stands at its right (Piano concerto 1 p. 16)."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Mark
from test_omr_assembly import head, staffs

X, Y = 600, 150


def sharp(ink, x, y, tall=1.0):
    """The sharp of small print on Piano concerto 1 p. 16: two strokes 0.35 apart, the right one a little higher, two thick bars."""
    a, b = int(22 * tall), int(26 * tall)
    ink[y - a:y + a, x - 4:x - 1] = True
    ink[y - b:y + b - 8, x + 3:x + 6] = True
    ink[y - 8:y - 3, x - 7:x + 9] = True
    ink[y + 4:y + 9, x - 7:x + 9] = True


def natural(ink, x, y):
    ink[y - 26:y + 8, x - 7:x - 4] = True
    ink[y - 8:y + 26, x + 4:x + 7] = True
    ink[y - 9:y - 5, x - 7:x + 7] = True
    ink[y + 5:y + 9, x - 7:x + 7] = True


def flat(ink, x, y):
    ink[y - 26:y + 10, x - 8:x - 5] = True
    ink[y - 2:y + 1, x - 8:x + 6] = True
    ink[y - 2:y + 10, x + 4:x + 7] = True
    ink[y + 8:y + 11, x - 8:x + 6] = True


def rest(ink, x, y):
    """The hook and the slanted stroke of a rest of a corchea: no vertical stroke."""
    ink[y - 20:y - 13, x - 6:x + 1] = True
    for k in range(40):
        ink[y - 18 + k, x + 4 - k // 6:x + 7 - k // 6] = True


def read(draw=sharp, note_dy=0.0, note=True, marks=()):
    ps = staffs()
    ink = np.zeros(ps.no_lines.shape, bool)
    draw(ink, X, Y)
    ps.no_lines = np.where(ink, 0, 255).astype(np.uint8)
    heads = [head(X + 25, 0, 6)] if note else []
    for h in heads:
        h.y = float(Y + note_dy)
    got = list(marks)
    n = len(got)
    symbols.signs_in_the_ink(got, heads, ps)
    return got[n:]


def test_piano_concerto_1_p16_a_sharp_the_network_does_not_see_is_read_from_its_strokes():
    got = read()
    assert len(got) == 1 and got[0].cls == "acc_sharp" and got[0].staff == 0 and abs(got[0].y - Y) <= 3


def test_a_natural_has_its_right_stroke_lower():
    got = read(natural)
    assert [m.cls for m in got] == ["acc_natural"]


def test_a_flat_has_one_stroke_and_its_bowl_below_and_alters_the_head_under_its_middle():
    assert [m.cls for m in read(flat, note_dy=11.0)] == ["acc_flat"]
    assert not read(flat, note_dy=-8.0)  # a head at the middle of the box of a flat is not its note


def test_a_sign_with_no_head_at_its_right_stays_out():
    assert not read(note=False)


def test_a_head_off_the_height_of_the_sign_is_not_its_note():
    assert not read(note_dy=16.0)


def test_a_sign_already_read_there_is_not_read_twice():
    assert not read(marks=[Mark("acc_sharp", X + 3.0, Y - 4.0, 0.6, 0)])


def test_a_rest_has_no_stroke_and_stays_out():
    assert not read(rest)


def test_a_double_sharp_is_too_short_for_a_sharp():
    assert not read(lambda ink, x, y: sharp(ink, x, y, tall=0.5))


def test_a_sharp_shorter_than_its_least_height_stays_out():
    assert not read(lambda ink, x, y: sharp(ink, x, y, tall=0.65))


def two_strokes_half_apart_in_height(ink, x, y):
    """Two strokes whose right one is lower by a tenth of the height: neither the level strokes of a sharp nor the steps of a natural."""
    ink[y - 26:y + 21, x - 4:x - 1] = True
    ink[y - 21:y + 26, x + 3:x + 6] = True
    ink[y - 8:y - 3, x - 7:x + 9] = True
    ink[y + 4:y + 9, x - 7:x + 9] = True


def test_strokes_between_a_sharp_and_a_natural_say_nothing():
    assert not read(two_strokes_half_apart_in_height)


def one_with_a_foot(ink, x, y):
    """The digit 1 of a fingering: a stroke in the middle and a foot at the bottom."""
    ink[y - 18:y + 18, x - 1:x + 2] = True
    ink[y + 14:y + 18, x - 7:x + 8] = True


def test_a_stroke_in_the_middle_of_its_ink_is_no_flat():
    assert not read(one_with_a_foot, note_dy=11.0)


def a_stroke_with_a_bar_at_its_top(ink, x, y):
    ink[y - 26:y + 14, x - 8:x - 5] = True
    ink[y - 26:y - 22, x - 8:x + 6] = True


def test_a_flat_has_its_bowl_below_not_above():
    assert not read(a_stroke_with_a_bar_at_its_top, note_dy=11.0)
