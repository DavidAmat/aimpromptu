"""Plan 02, the tab "Nota equivocada": a sign just under the floor of the network, in front of its note, comes back when the network and the signs of its page agree (Sonatas p. 57)."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Mark
from test_omr_assembly import head, staffs

X, Y = 600, 150  # the sign under the floor: a head in front of nothing else


def flat(ink, x, y):
    ink[y - 26:y + 10, x - 8:x - 5] = True
    ink[y - 2:y + 1, x - 8:x + 6] = True
    ink[y - 2:y + 10, x + 4:x + 7] = True
    ink[y + 8:y + 11, x - 8:x + 6] = True


def natural(ink, x, y):
    ink[y - 26:y + 8, x - 7:x - 4] = True
    ink[y - 8:y + 26, x + 4:x + 7] = True
    ink[y - 9:y - 5, x - 7:x + 7] = True
    ink[y + 5:y + 9, x - 7:x + 7] = True


SIGNS = {"acc_flat": flat, "acc_natural": natural}


def read(sign=flat, cls="acc_flat", score=0.297, note=True, sure=("acc_flat", "acc_natural"), marks=(), at=(X, Y)):
    ps = staffs()
    ink = np.zeros(ps.no_lines.shape, bool)
    got = list(marks)
    for k, c in enumerate(sure):
        for i in range(4):
            x, y = 100 + 80 * i, 450 + 70 * k
            SIGNS[c](ink, x, y)
            got.append(Mark(c, float(x), float(y), 0.9, 1))
    sign(ink, *at)
    ps.no_lines = np.where(ink, 0, 255).astype(np.uint8)
    heads = [head(X + 30, 0, 6)] if note else []
    if note:
        heads[0].y = float(Y + 11)
    n = len(got)
    symbols.signs_under_the_floor({cls: np.array([[float(at[0]), float(at[1]), score]])}, got, heads, ps, 0.3)
    return got[n:]


def test_sonatas_p57_a_flat_just_under_the_floor_in_front_of_its_note_comes_back():
    got = read()
    assert len(got) == 1 and got[0].cls == "acc_flat" and got[0].staff == 0


def test_a_sign_the_network_calls_a_flat_and_that_looks_like_a_natural_stays_out():
    assert not read(sign=natural)


def test_a_sign_the_network_calls_a_natural_and_that_looks_like_a_flat_stays_out():
    assert not read(cls="acc_natural")


def test_a_sign_with_no_note_after_it_stays_out():
    assert not read(note=False)


def test_a_sign_over_the_floor_is_already_in():
    assert not read(score=0.31)


def test_a_page_that_shows_one_class_of_signs_has_nothing_to_tell_them_apart():
    assert not read(sure=("acc_flat",))


def test_a_sign_already_read_on_the_same_place_is_not_read_twice():
    assert not read(marks=[Mark("acc_flat", X + 4.0, Y + 12.0, 0.8, 0)])


def test_sonatas_p57_two_flats_at_one_height_are_one_double_flat():
    assert not read(marks=[Mark("acc_flat", X - 22.0, float(Y), 0.8, 0)])


def test_sonatas_p57_a_flat_higher_up_on_another_note_does_not_stop_it():
    assert len(read(marks=[Mark("acc_flat", X - 9.0, Y + 27.0, 0.8, 0)])) == 1
