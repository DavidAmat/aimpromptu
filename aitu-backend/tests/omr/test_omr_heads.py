"""Plan 02b, phase 1 (note heads): one test per rule, named after the page that showed the fault.

* ``symbols.strokes_of_signs``: the left stroke of a flat or a natural that touches a head is no stem (P036, Minor works p. 19, Polonaises p. 16);
* ``assembly._System._on_a_wave``: a bump of the wave of an arpeggio is no small head (P004);
* ``app._ms_of``: a decoration note never starts before the note that comes before it in its hand (P036).
"""

from fractions import Fraction as F
from types import SimpleNamespace

import numpy as np

from aitu_backend.sheet.sheet.data import Note, Sheet
from aitu_backend.omr import app, assembly, symbols
from aitu_backend.omr.reading import Reading
from aitu_backend.omr.symbols import Head, Mark, Stem

SP = 20.0


# ------------------------------------------------------------------ the stroke of a sign is no stem


def p036():
    """The sixth 16th of P036, as the reader saw it: a C5 head with its stem down to two beams, and the flat of the Eb5 after it, whose left stroke touches the head."""
    h = Head(654.0, 2938.0, "black", False, 0.92, 0, 6, stems=[0, 1])
    real = Stem(642.5, 2938.0, 3010.0, heads=[0], levels=(2, 2), up=False)
    stroke = Stem(666.5, 2891.0, 2937.0, heads=[0], levels=(0, 0), up=True)
    flat = Mark("acc_flat", 673.0, 2912.0, 0.47, 0)
    return [h], [real, stroke], [flat]


def test_p036_the_stroke_of_a_flat_that_touches_a_head_is_no_second_stem():
    heads, stems, marks = p036()
    assert symbols.strokes_of_signs(heads, stems, marks, SP) == 1
    assert heads[0].stems == [0] and stems[1].heads == []


def test_p036_the_head_keeps_two_stems_when_no_sign_stands_on_the_second():
    heads, stems, _ = p036()
    assert symbols.strokes_of_signs(heads, stems, [], SP) == 0
    assert heads[0].stems == [0, 1]


def test_polonaises_p86_a_stem_with_the_natural_of_the_next_head_beside_it_stays():
    """The natural of the next head stands 0.6 to 0.76 staff spaces right of a real stem: its own left stroke is apart from the stem. As measured at x 1800 of the
    page, the stem lies within the height of the natural, so only the distance tells it from the stroke of the sign."""
    y = 2838.0
    h = Head(1790.0, y + 1.51 * SP, "black", False, 0.9, 0, 4, stems=[0])
    st = Stem(1800.0, y - 1.09 * SP, y + 1.59 * SP, heads=[0], levels=(0, 0), up=True)
    natural = Mark("acc_natural", 1800.0 + 0.68 * SP, y, 0.87, 0)
    assert symbols.strokes_of_signs([h], [st], [natural], SP) == 0
    assert h.stems == [0]


def test_p036_a_stroke_with_a_flag_or_a_beam_is_a_stem():
    for levels, flags in (((1, 1), 0), ((0, 0), 1)):
        heads, stems, marks = p036()
        stems[1].levels, stems[1].flags = levels, flags
        assert symbols.strokes_of_signs(heads, stems, marks, SP) == 0


def test_p036_a_stem_that_runs_on_past_the_sign_stays():
    heads, stems, marks = p036()
    stems[1].top = 2912.0 - 3.0 * SP  # a stem of a negra runs 3.5 staff spaces from its head, past the top of the flat
    assert symbols.strokes_of_signs(heads, stems, marks, SP) == 0


def test_polonaises_p16_the_top_head_of_a_chord_stays_on_its_stem_down():
    """Gb4 and Eb4 on a stem down to a beam; the stroke of the first of two flats after them touches Gb4. Before the rule, ``_one_stem_per_head`` kept Gb4 on the
    stroke (the stem up) and Gb4 became a negra."""
    gb = Head(1321.0, 2828.0, "black", False, 0.9, 0, 5, stems=[0, 1])
    eb = Head(1321.0, 2848.0, "black", False, 0.9, 0, 4, stems=[0])
    down = Stem(1311.5, 2822.0, 2897.0, heads=[0, 1], levels=(1, 1), up=False)
    stroke = Stem(1333.5, 2781.0, 2829.0, heads=[0], levels=(0, 0), up=True)
    dflat = Mark("acc_flat", 1333.5 + 0.33 * SP, 2781.0 + 1.09 * SP, 0.59, 0)  # as measured on the page: the first flat of the two
    heads, stems = [gb, eb], [down, stroke]
    symbols.strokes_of_signs(heads, stems, [dflat], SP)
    symbols._one_stem_per_head(heads, stems)
    assert gb.stems == [0] and 0 in down.heads


# ------------------------------------------------------------------ a bump of an arpeggio wave is no head


def _system(ink: np.ndarray):
    sys_ = SimpleNamespace(ps=SimpleNamespace(no_ledgers=np.where(ink, 0, 255).astype(np.uint8)), sp=SP)
    sys_._ink_shape = lambda h: assembly._System._ink_shape(sys_, h)
    return sys_


def _wave(ink: np.ndarray, x: int, y0: int, y1: int) -> None:
    for y in range(y0, y1):
        c = x + int(round(3 * np.sin(y / 4.0)))
        ink[y, c - 4:c + 5] = True  # about half a staff space wide


def _small_head(ink: np.ndarray, x: int, y: int) -> None:
    yy, xx = np.mgrid[-8:9, -8:9]
    ink[y - 8:y + 9, x - 8:x + 9] |= (xx / 7.5) ** 2 + (yy / 5.5) ** 2 <= 1


def test_p004_a_bump_of_the_wave_of_an_arpeggio_is_no_small_head():
    ink = np.zeros((400, 400), bool)
    _wave(ink, 200, 60, 340)
    h = Head(200.0, 200.0, "black", True, 0.68)
    assert assembly._System._on_a_wave(_system(ink), h)


def test_p004_a_small_head_with_its_stem_up_stays_a_head():
    """Six decoration notes of the real pages have a stem the reader missed: the ink runs on above the head only."""
    ink = np.zeros((400, 400), bool)
    _small_head(ink, 200, 200)
    ink[130:200, 206:209] = True
    h = Head(200.0, 200.0, "black", True, 0.8)
    assert not assembly._System._on_a_wave(_system(ink), h)


def test_p004_a_small_head_with_a_stem_and_a_slur_under_it_stays_a_head():
    ink = np.zeros((400, 400), bool)
    _small_head(ink, 200, 200)
    ink[130:200, 206:209] = True
    for x in range(150, 330):
        ink[int(210 + 0.002 * (x - 240) ** 2 + 30):int(210 + 0.002 * (x - 240) ** 2 + 33), x] = True
    ink[200:245, 198:201] = True  # the slur leaves the head
    h = Head(200.0, 200.0, "black", True, 0.8)
    assert not assembly._System._on_a_wave(_system(ink), h)


# ------------------------------------------------------------------ a decoration note stands after the note before it


def _p036_beat():
    """The end of the group of nine 16ths of P036, then the decoration C5 and the Ab5 of beat 2."""
    notes = [Note(time=F(k, 9), staff=1, step="C", alter=0, octave=5, figure=16, tuplet="9/4", beam=1, tgroup=1) for k in range(9)]
    grace = Note(time=F(1), staff=1, step="C", alter=0, octave=5, figure=8, grace="acc")
    main = Note(time=F(1), staff=1, step="A", alter=-1, octave=5, figure=8)
    return notes, grace, main


def test_p036_a_decoration_note_never_sounds_before_the_note_before_it():
    notes, grace, main = _p036_beat()
    timed = {id(t.note): t for t in app._ms_of(Reading(sheet=Sheet(notes=[*notes, grace, main]).sort()), app.QUARTER_MS, app.GRACE_MS)}
    ninth, g, m = timed[id(notes[-1])].on_ms, timed[id(grace)].on_ms, timed[id(main)].on_ms
    assert ninth < g < m  # the ninth 16th is 56 ms before the main note, less than GRACE_MS


def test_p036_the_decoration_notes_are_drawn_after_the_note_before_them():
    notes, grace, main = _p036_beat()
    fs, _ = app.to_frames(Reading(sheet=Sheet(notes=[*notes, grace, main]).sort()))
    order = [(n.frame, n.grace is None) for n in fs.notes]
    g = next(n.frame for n in fs.notes if n.grace)
    last16 = max(n.frame for n in fs.notes if n.figure == 16 and n.grace is None)
    assert last16 < g, order


def test_a_decoration_note_after_a_long_note_keeps_its_usual_time():
    a = Note(time=F(0), staff=1, step="E", alter=0, octave=5, figure=4)
    grace = Note(time=F(1), staff=1, step="C", alter=0, octave=5, figure=8, grace="acc")
    main = Note(time=F(1), staff=1, step="D", alter=0, octave=5, figure=4)
    timed = {id(t.note): t for t in app._ms_of(Reading(sheet=Sheet(notes=[a, grace, main]).sort()), app.QUARTER_MS, app.GRACE_MS)}
    assert timed[id(main)].on_ms - timed[id(grace)].on_ms == app.GRACE_MS
