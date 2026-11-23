"""A plain note under a tuplet of the other hand stays on its vertical line when a plain note of the tuplet's own hand stands there (the user, 2026-11-15;
plan 02b, phase 5b, the open decision: Polonaises p. 16, Nocturnes p. 29, Piano concerto 2 p. 25)."""
from fractions import Fraction as F

from aitu_backend.sheet.sheet.data import Note
from aitu_backend.omr import app


def _n(t, staff, figure, x, tuplet=None, tgroup=None):
    n = Note(time=F(t), staff=staff, step="C", alter=0, octave=4, figure=figure, tuplet=tuplet, tgroup=tgroup)
    n.at = (x, 100.0)
    return n


def test_polonaises_16_plain_note_stays_with_the_plain_note_of_its_vertical_line():
    """The right hand plays a triplet and, at 1/2, a plain note of its own (a second voice); the left-hand note at 1/2 stands under that plain note. It stays
    at 1/2 instead of joining the nearest triplet note (1/3)."""
    tup = [_n(0, 1, 8, 1000, "3/2", 7), _n(F(1, 3), 1, 8, 1030, "3/2", 7), _n(F(2, 3), 1, 8, 1060, "3/2", 7)]
    voice = _n(F(1, 2), 1, 8, 1045)
    left = _n(F(1, 2), 2, 8, 1045)
    assert (2, F(1, 2)) not in app.on_the_tuplet(tup + [voice, left])


def test_with_no_plain_note_on_its_line_the_note_still_joins_the_tuplet():
    tup = [_n(0, 1, 8, 1000, "3/2", 7), _n(F(1, 3), 1, 8, 1030, "3/2", 7), _n(F(2, 3), 1, 8, 1060, "3/2", 7)]
    left = _n(F(1, 2), 2, 8, 1040)
    assert app.on_the_tuplet(tup + [left]) == {(2, F(1, 2)): F(1, 3)}
