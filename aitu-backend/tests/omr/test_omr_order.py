"""Plan 02b, phase 5b (the order of notes across both hands): one test per rule, named after the page that showed the fault.

* ``rhythm._with_the_print`` (through ``rhythm._place_line``): when a part of a line leaves time free, the free time goes where the print puts it, so no chord sounds with or
  before a chord of the other hand that stands clearly to its left (P003, Ballades p. 30, bar 20);
* ``rhythm._columns`` with ``rhythm._set_aside``: two chords of one hand that the print set side by side (a second or a unison, or the stems-up voice moved right of the
  stems-down voice) stand on one vertical line (Mazurkas p. 105, Waltzes p. 37);
* ``app.on_the_tuplet``: a tuplet ends where its last note ends, so the first chord of the next bar keeps its time (Mazurkas p. 34).
"""

from fractions import Fraction as F
from types import SimpleNamespace

from aitu_backend.sheet.sheet.data import Note
from aitu_backend.omr import app, rhythm

SP = 20.0


# ------------------------------------------------------------------ the free time of a line goes where the print puts it


def _chord(x, length, beam=None, rest=False, dots=0):
    return SimpleNamespace(x=x, rest=rest, beam=beam, dots=dots, length=F(length), tuplet=None, time=None, run=False)


def _p003(x16: float = 2232.0, soft_negra: bool = False):
    """Ballades p. 30 (P003), the right hand of bar 20 as the reader builds its upper line: the dotted negra Bb4 at x 1976, then the semicorchea chord G3,Db4,Eb4 at x 2232 and the
    corchea chord at x 2298 on one beam (the lower voice, whose stems turn up after the dotted negra ends). The left hand, placed first: a corchea at 0 (x 1978), a corchea at 1
    (x 2106), the negra Eb2,Eb3 at 3/2 (x 2151), a corchea rest at 5/2 (x 2296); the bar lasts 3 negras."""
    dotted, sixteenth, eighth = _chord(1976, F(3, 2), dots=1), _chord(x16, F(1, 4), beam=18), _chord(2298, F(1, 2), beam=18)
    st = [[dotted], [sixteenth], [eighth]]
    cols = {id(dotted): 0, id(sixteenth): 3, id(eighth): 4}
    placed = {0: F(0), 1: F(1), 2: F(3, 2), 4: F(5, 2), rhythm.END: F(3)}
    xs = {0: 1978.0, 1: 2106.0, 2: 2151.0, 4: 2296.0, rhythm.END: 2340.0}
    soft = {4} | ({2} if soft_negra else set())
    rhythm._place_line(st, cols, placed, xs, {}, set(), SP, soft)
    return dotted, sixteenth, eighth


def test_p003_the_sixteenth_printed_right_of_the_left_hand_negra_sounds_after_it():
    """Laid from the start, the semicorchea took 3/2, the time of the left-hand negra 4 staff spaces to its left, and the free quarter went between the semicorchea and the
    corchea of its own beam. The print puts it after the negra: it ends where the corchea starts, at 9/4."""
    dotted, sixteenth, eighth = _p003()
    assert (dotted.time, sixteenth.time, eighth.time) == (0, F(9, 4), F(5, 2))


def test_p003_a_chord_printed_beside_the_negra_keeps_the_time_its_line_gives():
    """The same line with the semicorchea printed 0.45 staff spaces right of the negra: nothing in the print goes against the time of its line, which stays as read (a line of
    music that ends early leaves its free time at the end)."""
    dotted, sixteenth, eighth = _p003(x16=2160.0)
    assert sixteenth.time == F(3, 2)


def test_p003_a_vertical_line_of_rests_only_says_nothing_of_the_order():
    """A rest stands anywhere in its time: when the vertical line at 3/2 holds only a rest of the other hand, the line keeps the time it gives."""
    dotted, sixteenth, eighth = _p003(soft_negra=True)
    assert sixteenth.time == F(3, 2)


def test_ballades_p12_vertical_lines_that_go_against_the_print_at_the_first_step_do_not_move_the_line():
    """Ballades p. 12, system 1, bar 1: the left-hand line of two negras at x 934 and x 1022, in a bar the reader made 8 negras long. A right-hand chord read two negras late
    stands 13 px from the first negra, at time 2. Laid from the start the second negra goes against that chord, but the chord itself goes against the print at the first negra,
    so the vertical lines placed so far say nothing reliable: the line keeps its times (the rule had moved the second negra to 7)."""
    a, b = _chord(934, 1), _chord(1022, 1)
    seg = [[a], [b]]
    cols = {id(a): 10, id(b): 11}
    placed, xs = {1: F(2), 2: F(8)}, {1: 947.0, 2: 1101.0}
    assert rhythm._with_the_print(seg, F(0), F(8), cols, placed, {}, None, SP, xs, set()) == [0, 1]


# ------------------------------------------------------------------ chords that the print set side by side


def _heads(*steps):
    return [SimpleNamespace(staff=1, step=s) for s in steps]


def _c(x, up, heads, beam=None, hand=2, small=False):
    return SimpleNamespace(x=x, up=up, heads=heads, beam=beam, hand=hand, small=small, rest=False)


def test_mazurkas_105_a_blanca_with_its_stem_up_beside_the_negra_chord_stands_on_its_vertical_line():
    """Mazurkas p. 105, system 0, bar 1: the negra chord of the left hand (stem down, steps -6 and -1) at x 918, and the blanca of the inner voice (stem up, step -4) 0.7 staff
    spaces to its right. Engraving moves the voice with stems up to the right of the voice with stems down. In two vertical lines, the blanca was laid half a beat late."""
    heads = _heads(-6, -1, -4)
    negra, blanca = _c(918.0, False, [0, 1]), _c(932.0, True, [2])
    cols = rhythm._columns([negra, blanca], SP, heads)
    assert cols[id(negra)] == cols[id(blanca)]
    lines = rhythm._lines([negra, blanca], cols)
    assert len(lines) == 2  # stems up and down on one vertical line: two lines of music


def test_waltzes_37_a_negra_with_its_stem_up_beside_a_blanca_with_its_stem_down_stands_on_its_vertical_line():
    """Waltzes p. 37, system 1, bar 4: the blanca of the left hand (stem down, step 3) at x 1554 and a negra (stem up, step 0) 1.15 staff spaces to its right."""
    heads = _heads(3, 0)
    blanca, negra = _c(1554.0, False, [0]), _c(1577.0, True, [1])
    cols = rhythm._columns([blanca, negra], SP, heads)
    assert cols[id(blanca)] == cols[id(negra)]


def test_set_aside_only_with_the_stems_up_voice_on_the_right():
    """The other way round (stem up on the left, stem down on the right) the print does not set voices aside: two times. Two chords with stems in one direction a step apart are two
    notes of one line, even when one lost its beam (Piano concerto 1 p. 16: the B4 of a run of corcheas, read with no beam, 1.38 staff spaces after the A4 before it)."""
    heads = _heads(0, 2)
    up, down = _c(1000.0, True, [0]), _c(1016.0, False, [1])
    cols = rhythm._columns([up, down], SP, heads)
    assert cols[id(up)] != cols[id(down)]
    heads = _heads(3, 4)
    a4, b4 = _c(474.0, True, [0], beam=0, hand=1), _c(501.0, True, [1], hand=1)
    cols = rhythm._columns([a4, b4], SP, heads)
    assert cols[id(a4)] != cols[id(b4)]


def test_set_aside_with_a_beam_needs_a_second():
    """With one chord on a beam, only a second or a unison sets the voices aside (test7-00398 holds a second); a beamed corchea a third from a negra beside it is a run beside a
    slower voice (Piano concerto 1 p. 16)."""
    heads = _heads(6, 7)
    a, b = _c(1000.0, False, [0]), _c(1021.0, True, [1], beam=3)
    cols = rhythm._columns([a, b], SP, heads)
    assert cols[id(a)] == cols[id(b)]
    heads = _heads(6, 3)
    cols = rhythm._columns([a, b], SP, heads)
    assert cols[id(a)] != cols[id(b)]


def test_piano_concerto_1_p16_a_chord_on_one_vertical_line_with_the_next_chord_is_not_set_aside():
    """Piano concerto 1 p. 16, system 2: the negra D#4 of the lower voice (stem down) stands under the corchea E4 of the run (3 px apart), one head width after the corchea before
    it. It belongs on the vertical line of the corchea it stands under."""
    heads = _heads(2, 1, 2)
    before = _c(474.0, False, [0], hand=1)
    low, under = _c(500.0, True, [1], hand=1), _c(503.0, True, [2], beam=0, hand=1)
    cols = rhythm._columns([before, low, under], SP, heads)
    assert cols[id(low)] == cols[id(under)] != cols[id(before)]


def test_set_aside_not_for_two_beamed_chords_nor_far_apart_nor_two_hands():
    """Two chords each on a beam are notes of runs; past 1.4 staff spaces two chords are two times; chords of two hands are never set aside for each other."""
    heads = _heads(0, 1)
    a, b = _c(1000.0, False, [0], beam=1), _c(1016.0, True, [1], beam=2)
    assert rhythm._columns([a, b], SP, heads)[id(a)] != rhythm._columns([a, b], SP, heads)[id(b)]
    a, b = _c(1000.0, False, [0]), _c(1030.0, True, [1])  # 1.5 staff spaces
    cols = rhythm._columns([a, b], SP, heads)
    assert cols[id(a)] != cols[id(b)]
    a, b = _c(1000.0, False, [0], hand=1), _c(1016.0, True, [1], hand=2)
    cols = rhythm._columns([a, b], SP, heads)
    assert cols[id(a)] != cols[id(b)]


def test_test7_00398_a_chord_of_the_other_hand_under_the_chord_set_aside_stands_on_the_same_vertical_line():
    """test7-00398, bar 88: the dotted negra Gb4 of the right hand (stem down, no beam) and the corchea F4 a second below it (stem up, on a beam) 1.05 staff spaces to its right;
    the corchea Eb3 of the left hand stands under the corchea. The vertical line reaches the chord set aside, so the Eb3 stands on it too, as before the rule."""
    heads = _heads(6, 7, -3)
    gb4, f4, eb3 = _c(1216.0, False, [0], hand=1), _c(1237.0, True, [1], beam=20, hand=1), _c(1240.0, True, [2], beam=10, hand=2)
    cols = rhythm._columns([gb4, f4, eb3], SP, heads)
    assert cols[id(gb4)] == cols[id(f4)] == cols[id(eb3)]


def test_columns_without_heads_are_as_before():
    """Callers that give no heads get the old vertical lines (0.65 staff spaces)."""
    a, b = _c(1000.0, False, [0]), _c(1014.0, True, [1])
    cols = rhythm._columns([a, b], SP)
    assert cols[id(a)] != cols[id(b)]


# ------------------------------------------------------------------ the end of a tuplet in the app


def _n(t, staff, figure, x, tuplet=None, tgroup=None):
    n = Note(time=F(t), staff=staff, step="C", alter=0, octave=4, figure=figure, tuplet=tuplet, tgroup=tgroup)
    n.at = (x, 100.0)
    return n


def test_mazurkas_34_the_first_chord_of_the_next_bar_keeps_its_time():
    """Mazurkas p. 34, system 1: the right hand ends bar 4 with a 5:4 tuplet of a corchea and two semicorcheas (35, 35 1/5, 35 3/5, ending at 36), and the left hand starts
    bar 5 at 36. The mean step of the tuplet (2/5) reached past 36, so the app drew the left-hand chord with the last tuplet note, at 35.8."""
    tup = [_n(35, 1, 8, 1800, "5/4", 16), _n(F(177, 5), 1, 16, 1830, "5/4", 16), _n(F(179, 5), 1, 16, 1855, "5/4", 16)]
    nxt = _n(36, 2, 2, 1888)
    assert (2, F(36)) not in app.on_the_tuplet(tup + [nxt])


def test_mazurkas_34_a_plain_note_inside_the_tuplet_still_joins_it():
    """Inside the time of the tuplet the rule of 2026-11-06 holds: a plain note of the other hand joins the tuplet note nearest to it in the print."""
    tup = [_n(35, 1, 8, 1800, "5/4", 16), _n(F(177, 5), 1, 16, 1830, "5/4", 16), _n(F(179, 5), 1, 16, 1855, "5/4", 16)]
    inside = _n(F(71, 2), 2, 8, 1840)
    assert app.on_the_tuplet(tup + [inside]) == {(2, F(71, 2)): F(177, 5)}
