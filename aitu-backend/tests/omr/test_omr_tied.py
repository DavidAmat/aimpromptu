"""The tests the rule needs (not in the repo: the caller adds them)."""
from fractions import Fraction as F
from aitu_backend.sheet.sheet.data import Note, Sheet
from aitu_backend.omr import app
from aitu_backend.omr.reading import Reading, Tie, from_dict, to_dict


def note(t, midi_step="C", octave=5, fig=8, staff=1, **kw):
    return Note(time=F(t), staff=staff, step=midi_step, alter=0, octave=octave, figure=fig, **kw)


def fig_of(r, step, octave=5):
    fs, _ = app.to_frames(r)
    return [n.figure for n in fs.notes if n.step == step and n.octave == octave]


def test_a_corchea_tied_to_a_fusa_is_a_negra_never_a_dotted_figure():
    a = note(0)
    b = note(F(5, 8), "D")
    r = Reading(sheet=Sheet(notes=[a, b]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0), F(1, 8))])
    assert fig_of(r, "C") == [4]
    assert app.to_notes(r).notes.len_ms[0] == 312.5


def test_a_long_tie_stops_at_a_blanca_a_corchea_tied_to_a_blanca_is_no_redonda():
    a = note(0)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0), F(2))])
    assert fig_of(r, "C") == [2]
    assert app.to_notes(r).notes.len_ms[0] == 1250  # the sound keeps its whole length


def test_a_note_printed_as_a_redonda_stays_a_redonda():
    a = note(0, fig=1)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(4), 1, a.midi, F(0), F(1))])
    assert fig_of(r, "C") == [1]


def test_two_corcheas_are_a_negra_and_a_negra_and_a_corchea_a_blanca():
    a = note(0)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0), F(1, 2))])
    assert fig_of(r, "C") == [4]
    a = note(0, fig=4)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(1), 1, a.midi, F(0), F(1, 2))])
    assert fig_of(r, "C") == [2]


def test_a_chain_of_ties_reaches_the_first_note():
    a = note(0)
    t = [Tie(F(1, 2), 1, a.midi, F(0), F(1, 2)), Tie(F(1), 1, a.midi, F(1, 2), F(1))]
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=t)
    assert fig_of(r, "C") == [2]
    assert app.to_notes(r).notes.len_ms[0] == 1000


def test_a_tie_that_arrives_from_the_system_before_reaches_the_last_onset_of_its_key():
    a, b = note(0, fig=4), note(1, fig=4)
    r = Reading(sheet=Sheet(notes=[a, b]).sort(), ties=[Tie(F(2), 1, a.midi, None, F(1))])
    assert app.to_notes(r).notes.len_ms.tolist() == [500, 1000]


def test_a_tie_with_no_length_changes_nothing():
    a = note(0)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0))])
    assert fig_of(r, "C") == [8]
    assert app.to_notes(r).notes.len_ms[0] == 250


def test_a_chord_with_one_head_tied_keeps_its_figure_and_holds_that_head():
    a, b = note(0), note(0, "E")
    c, d = note(F(1, 2)), note(F(1, 2), "E")
    r = Reading(sheet=Sheet(notes=[a, b, note(1, "G")]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0), F(1, 2))])
    assert fig_of(r, "C") == [8] and fig_of(r, "E") == [8]
    assert sorted(app.to_notes(r).notes.len_ms.tolist()) == [250, 250, 500]


def test_a_held_note_leaves_its_beam_and_the_rest_of_the_group_stays():
    a = note(0, beam=1)
    rest = [note(F(1, 2) + F(k, 8), s, fig=32, beam=1) for k, s in enumerate("DEFG")]
    r = Reading(sheet=Sheet(notes=[a] + rest).sort(), ties=[Tie(F(1, 4), 1, a.midi, F(0), F(1, 4))])
    fs, _ = app.to_frames(r)
    first = min(fs.notes, key=lambda n: n.frame)
    assert first.figure == 4 and first.beam is None
    assert len({n.beam for n in fs.notes if n is not first}) == 1 and all(n.beam is not None for n in fs.notes if n is not first)


def test_a_chord_under_a_tied_note_of_a_tuplet_sounds_before_the_rest_of_the_run():
    run = [note(F(1, 2), "F", 6, 8, tuplet="5/6", tgroup=1, beam=1)]
    run += [note(F(6, 5) + F(k, 10), s, 5, 32, tuplet="5/6", tgroup=1, beam=1) for k, s in enumerate("DBGFD")]
    for k, n in enumerate(run):
        n.at = (100.0 + 40 * k + (60 if k else 0), 0.0)
    lh = note(1, "C", 3, 8, staff=2)
    lh.at = (161.0, 300.0)
    tie = Tie(F(11, 10), 1, run[0].midi, F(1, 2), F(1, 10), (160.0, 0.0), 1)
    r = Reading(sheet=Sheet(notes=run + [lh]).sort(), ties=[tie])
    assert app.on_the_tuplet(r.sheet.notes, r.ties) == {(2, F(1)): F(11, 10)}
    assert app.on_the_tuplet(r.sheet.notes) == {(2, F(1)): F(6, 5)}  # with no tied note it joined the Re


def test_the_length_of_a_tie_is_stored():
    a = note(0)
    r = Reading(sheet=Sheet(notes=[a]).sort(), ties=[Tie(F(1, 2), 1, a.midi, F(0), F(1, 8))])
    assert from_dict(to_dict(r)).ties == r.ties


def test_a_tied_note_does_not_make_a_run_of_two_notes():
    run = [note(F(1, 2), "F", 6, 8, tuplet="3/2", tgroup=1), note(F(5, 6), "D", 6, 8, tuplet="3/2", tgroup=1)]
    for k, n in enumerate(run):
        n.at = (100.0 + 40 * k, 0.0)
    lh = note(F(2, 3), "C", 3, 4, staff=2)
    lh.at = (161.0, 300.0)
    tie = Tie(F(7, 6), 1, run[1].midi, F(5, 6), F(1, 3), (180.0, 0.0), 1)
    assert app.on_the_tuplet(Sheet(notes=run + [lh]).sort().notes, [tie]) == {}
