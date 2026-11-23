"""Plan 02, the tab "Nota equivocada": the "s" of "sf" or "cresc." passes for a lone "8", with the stroke of the next letter for the end of the line (Sonatas p. 23, Polonaises p. 86)."""

import numpy as np

from aitu_backend.omr import symbols
from aitu_backend.omr.symbols import Mark
from test_omr_assembly import TOP, W, staffs

X, Y = 500, int(TOP[1]) - 40  # between the two pentagramas


def eight(ink):
    """Two closed rings, one over the other."""
    ink[Y - 14:Y + 14, X - 9:X + 10] = True
    ink[Y - 10:Y - 3, X - 5:X + 6] = False
    ink[Y + 3:Y + 10, X - 5:X + 6] = False


def letter_s(ink, speck=False):
    """No closed ring: two bays open on opposite sides."""
    ink[Y - 14:Y + 14, X - 9:X + 10] = True
    ink[Y - 10:Y - 3, X - 5:X + 10] = False
    ink[Y + 3:Y + 10, X - 9:X + 6] = False
    if speck:
        ink[Y - 13:Y - 11, X - 2:X + 1] = False


def stroke(ink):
    """The small stroke at the end of the extent, or the stem of the "f" that follows an "s"."""
    ink[Y - 18:Y + 18, X + 24:X + 28] = True


def lone(draw, **kw):
    ink = np.zeros((600, W), bool)
    draw(ink, **kw)
    stroke(ink)
    return symbols.lone_eights([Mark("ottava_number", float(X), float(Y), 0.4, 1)], [], ink, staffs())


def test_a_lone_eight_with_its_stroke_is_a_line():
    assert len(lone(eight)) == 1


def test_sonatas_p23_the_s_of_sf_is_no_eight():
    assert not lone(letter_s)


def test_polonaises_p86_a_speck_of_paper_closed_by_a_blot_is_no_hole_of_an_eight():
    assert not lone(letter_s, speck=True)
