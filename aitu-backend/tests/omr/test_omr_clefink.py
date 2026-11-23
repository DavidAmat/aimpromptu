"""Plan 02, the tab "Nota equivocada": a bass clef the network does not see, between two notes of a pentagrama (Piano concerto 2 p. 34, Piano concerto 1 p. 3)."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Mark
from test_omr_assembly import TOP, W, head, staffs, y_of

X = 500
LINE = int(TOP[1]) + 20  # the second line of the lower pentagrama


def clef(ink, cut=False):
    """The curve of a small bass clef: 30 px wide, from 0.8 staff spaces over the second line to 1.6 under it."""
    ink[LINE - 16:LINE + 32, X:X + 8] = True
    ink[LINE - 16:LINE - 8, X:X + 30] = True
    ink[LINE - 16:LINE + 10, X + 22:X + 30] = True
    if cut:
        ink[LINE - 2:LINE + 3] = False  # the pentagrama line goes, and the curve with it
        ink[LINE + 18:LINE + 23] = False


def dots(ink, up=-8, down=4):
    for dy in (up, down):
        if dy is not None:
            ink[LINE + dy - 2:LINE + dy + 3, X + 34:X + 39] = True


def page(ink=None, marks=(), heads=()):
    marks = list(marks)
    symbols.clefs_in_ink(marks, list(heads), ink, staffs())
    return [m for m in marks if m.cls == "clef_f"]


def blank():
    return np.zeros((600, W), bool)


def drawn(**kw):
    ink = blank()
    clef(ink, **kw)
    dots(ink)
    return ink


def test_concerto_2_p34_a_small_bass_clef_the_network_missed():
    got = page(drawn())
    assert len(got) == 1 and got[0].staff == 1 and X < got[0].x < X + 30


def test_concerto_2_p34_the_removal_of_the_lines_cuts_the_curve_in_pieces():
    assert len(page(drawn(cut=True))) == 1


def test_concerto_2_p34_two_dots_that_stand_close_stay_two_dots():
    ink = blank()
    clef(ink)
    dots(ink, up=-5, down=3)
    ink[LINE - 3:LINE + 2, X + 34:X + 39] = False  # a gap of a few rows, less than a line: closing it would make one dot
    assert len(page(ink)) == 1


def test_a_curve_with_no_dots_is_no_clef():
    ink = blank()
    clef(ink)
    assert not page(ink)


def test_a_curve_with_one_dot_is_no_clef():
    for up, down in ((-8, None), (None, 4)):
        ink = blank()
        clef(ink)
        dots(ink, up, down)
        assert not page(ink)


def test_two_dots_around_the_middle_line_are_a_repeat_sign_and_no_clef():
    ink = blank()
    clef(ink)
    dots(ink, up=12, down=28)
    assert not page(ink)


def test_a_chord_of_two_heads_with_their_dots_is_no_clef():
    assert not page(drawn(), heads=[head(X + 15, 1, 1)])


def test_a_clef_of_the_network_stays_alone():
    seen = Mark("clef_f", X + 15.0, y_of(1, 2), 0.9, 1)
    assert page(drawn(), marks=[seen]) == [seen]
