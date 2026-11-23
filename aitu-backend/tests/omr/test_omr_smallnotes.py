"""Plan 02, wrong notes in small print: decoration notes of two voices in one vertical line, named after the page that showed the fault, on small drawn
fixtures (the style of ``test_omr_figura``)."""

from fractions import Fraction as F

from aitu_backend.omr import rhythm
from aitu_backend.omr.assembly import Chord
from test_omr_assembly import SP, head


def grace(x, up, beam_id, bar=0):
    """A small semicorchea of a beamed pair, stem up or down."""
    return Chord([0], 2, float(x), 0, up, level=2, figure=16, small=True, plain=False, bar=bar, beam=beam_id)


def bar_with_pairs(dx=1.0):
    """Scherzos p. 45: a blanca, then the pairs D2 Eb2 (stems up) and D1 Eb1 (stems down) before the negra of the next bar."""
    blanca = Chord([0], 2, 100.0, 0, True, figure=2)
    pairs = [grace(300, True, 7), grace(300 + dx, False, 8), grace(330, True, 7), grace(330 + dx, False, 8)]
    after = Chord([0], 2, 400.0, 0, True, figure=2, bar=1)
    s = rhythm.solve([blanca, *pairs, after], [], [head(0, 0, 0)], [], SP, F(2), [350.0], 1300.0, fixed=True)
    return s, pairs


def test_scherzos_p45_two_voices_of_decoration_notes_in_one_vertical_line_sound_together():
    s, (up1, down1, up2, down2) = bar_with_pairs()
    assert all(c.grace for c in (up1, down1, up2, down2))
    assert s.grace_slot[id(up1)] == s.grace_slot[id(down1)] == 0
    assert s.grace_slot[id(up2)] == s.grace_slot[id(down2)] == 1
    assert {s.grace_kind[id(c)] for c in (up1, up2)} == {"unacc"}


def test_scherzos_p45_decoration_notes_a_head_apart_still_follow_one_another():
    s, pairs = bar_with_pairs(dx=0.9 * SP)  # a second between the voices sets the heads a head width apart: they are read one after the other
    assert [s.grace_slot[id(c)] for c in pairs] == [0, 1, 2, 3]


def test_scherzos_p45_one_decoration_chord_in_two_voices_is_a_single_decoration():
    blanca = Chord([0], 2, 100.0, 0, True, figure=2)
    pair = [Chord([0], 2, 300.0, 0, True, level=1, figure=8, small=True, plain=False), Chord([0], 2, 301.0, 0, False, level=1, figure=8, small=True, plain=False)]
    after = Chord([0], 2, 400.0, 0, True, figure=2, bar=1)
    s = rhythm.solve([blanca, *pair, after], [], [head(0, 0, 0)], [], SP, F(2), [350.0], 1300.0, fixed=True)
    assert all(c.grace for c in pair)
    assert [s.grace_slot[id(c)] for c in pair] == [0, 0] and {s.grace_kind[id(c)] for c in pair} == {"acc"}
