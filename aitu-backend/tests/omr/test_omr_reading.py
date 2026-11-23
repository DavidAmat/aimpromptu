"""Plan 02 phase 3: the reading model and the app conversion (spelling, the frames sheet). The converters, the metrics and the reminder natural sign are in ``test_omr_reading_research.py``."""

from __future__ import annotations


import pytest

from aitu_backend.sheet.sheet import f1 as app_f1
from aitu_backend.sheet.sheet.frames import printed_signs
from aitu_backend.sheet.sheet.spelling import WHITE, STEP_PC, key_alter, spell
from aitu_backend.sheet.sheet import f1
from aitu_backend.omr import app

# ------------------------------------------------------------------ reading model


# ------------------------------------------------------------------ converters


# ------------------------------------------------------------------ app conversion


@pytest.mark.parametrize("key", range(-7, 8))
def test_spelling_is_written_for_the_pianist(key):
    """User, 2026-11-04: white keys are natural notes, black keys follow the family of the key signature."""
    white = {0, 2, 4, 5, 7, 9, 11}
    for midi in range(21, 109):
        step, alter, octave = app.spell_note(midi, key)
        assert (octave + 1) * 12 + STEP_PC[step] + alter == midi
        in_signature = alter == key_alter(key, step)
        if midi % 12 in white:
            assert alter == 0 or in_signature, (midi, key, step, alter)
        elif not in_signature and key:  # user, 2026-11-09: the sign nearer the key signature; a tie, its family
            pc = midi % 12
            other = (WHITE[pc - 1], 1) if alter < 0 else (WHITE[(pc + 1) % 12], -1)
            mine, theirs = app.sign_distance(step, alter, key), app.sign_distance(*other, key)
            assert mine < theirs or (mine == theirs and alter == (-1 if key < 0 else 1)), (midi, key, step, alter)


def test_the_nearer_sign_of_the_users_examples():
    """User, 2026-11-09: Solb is the next flat with 4 flats; with 3 flats it is the second, and Fa# the first sharp."""
    assert app.spell_note(66, -4) == ("G", -1, 4)  # a tie, 1 and 1: the family
    assert app.spell_note(66, -3) == ("F", 1, 4)  # Solb 2, Fa# 1
    assert app.spell_note(61, -1) == ("C", 1, 4)  # Reb 3 (Mi La Re), Do# 2 (Fa Do)
    assert app.spell_note(70, 2) == ("B", -1, 4)  # La# 3 after Fa Do, Sib 1
    assert [app.spell_note(m, 0) for m in (61, 63, 66, 68, 70)] == [("C", 1, 4), ("E", -1, 4), ("F", 1, 4), ("A", -1, 4), ("B", -1, 4)]


def test_spelling_of_the_users_examples():
    assert app.spell_note(59, -4) == ("B", 0, 3)  # the key Si with Si Mi La Re flat: not Dob
    assert app.spell_note(64, -4) == ("E", 0, 4)  # the key Mi: not Fab
    assert app.spell_note(66, -4) == ("G", -1, 4)  # Solb, not Fa#
    assert app.spell_note(60, 4) == ("C", 0, 4)  # the key Do with Fa Do Sol Re sharp: not Si#
    assert app.spell_note(65, 4) == ("F", 0, 4)  # the key Fa: not Mi#
    assert app.spell_note(70, 4) == ("A", 1, 4)  # La#, not Sib
    assert app.spell_note(59, -6) == ("C", -1, 4)  # in the key signature: no sign is printed


def test_no_key_signature_takes_the_name_that_ranks_higher():
    """User, 2026-11-04: Do mayor and La menor; Sol# and Lab are both 3rd, a tie that is Lab with no other sign."""
    names = {pc: app.black_without_signature(pc) for pc in (1, 3, 6, 8, 10)}
    assert names == {1: ("C", 1), 3: ("E", -1), 6: ("F", 1), 8: ("A", -1), 10: ("B", -1)}
    assert app.black_without_signature(8, sharp=True) == ("G", 1)
    assert app.spell_note(68, 0) == ("A", -1, 4)
    assert app.spell_note(68, 0, sharp=True) == ("G", 1, 4)
    assert app.spell_note(70, 0) == ("B", -1, 4)
    others = [m for m in range(21, 109) if m % 12 != 8]
    assert [app.spell_note(m, 0) for m in others] == [spell(m, 0) for m in others]  # only Lab needs an sp tag


def tie_names(*bars):
    text = "F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=0\n" + "\n".join(bars) + "\n"
    fs, info = app.to_frames(f1.read(text))
    assert info["problems"] == []
    return [(n.step, n.alter) for n in sorted(fs.notes, key=lambda n: n.frame) if n.midi % 12 == 8]


def test_sol_sharp_or_la_flat_with_no_key_signature():
    """User, 2026-11-04: the chord decides, then any flat before, and with nothing clear it is Lab."""
    assert tie_names("1  R: F4,Ab4,C5:4") == [("A", -1)]  # Fa Lab Do
    assert tie_names("1  R: E4,G#4,B4:4") == [("G", 1)]  # Mi Sol# Si
    assert tie_names("1  L: E3:4  R: G#4:4") == [("G", 1)]  # the two hands are one chord
    # a flat came before, but Lab would stand a second from Si: the chord rule of 2026-11-09 comes first
    assert tie_names("1  R: Bb4:4", "2  R: E4,G#4,B4:4") == [("G", 1)]
    assert tie_names("1  R: Bb4:4", "2  R: G#4:4") == [("A", -1)]  # a single note: a flat came before
    assert tie_names("1  R: G#4:4") == [("A", -1)]  # nothing clear
    assert tie_names("1  R: G4,G#4,B4,F5:4") == [("A", -1)]  # Si and Fa: not clear


def chord_names(key, chord):
    text = f"F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key={key}\n1  R: {chord}:4\n"
    fs, info = app.to_frames(f1.read(text))
    assert info["problems"] == []
    return [f"{n.step}{ {1: '#', -1: 'b', 0: ''}[n.alter]}{n.octave}" for n in sorted(fs.notes, key=lambda n: n.midi)]


def test_a_chord_prefers_thirds_to_seconds():
    """User, 2026-11-04, from P069: Si#, Mi#, Dob, Fab when the natural name would make heads collide."""
    assert chord_names("4#", "C4,D#4,G#4") == ["B#3", "D#4", "G#4"]  # Do Re# collide, Si# Re# do not
    assert chord_names("4#", "C4,D#4,G#4,C5") == ["B#3", "D#4", "G#4", "B#4"]  # both octaves take the name
    assert chord_names("1#", "F4,G4,C5") == ["E#4", "G4", "C5"]
    assert chord_names("1b", "B3,C4,F4") == ["B3", "C4", "F4"]  # Dob on the line of Do is no better
    assert chord_names("4b", "B3,Db4,F4") == ["B3", "Db4", "F4"]  # a third already
    assert chord_names("2b", "E4,F4,A4") == ["E4", "F4", "A4"]  # Fab would stand on the line of Fa
    assert chord_names("2b", "Db4,E4,A4") == ["C#4", "E4", "A4"]  # 2026-11-09: a third with Do#, not the rare Fab


def test_the_chord_rule_of_the_users_choices():
    """User, 2026-11-09, gallery "Cómo nombrar un acorde": each line is a card and the spelling the user chose."""
    assert chord_names(0, "Eb4,F#4,A4") == ["D#4", "F#4", "A4"]  # 3n-01: thirds before the family
    assert chord_names("3b", "Eb4,F#4,A4") == ["D#4", "F#4", "A4"]  # 3n-02: even with flats and one sign more
    assert chord_names(0, "Eb4,F#4") == ["D#4", "F#4"]  # 2n-01: a tie of thirds; Fa# and Re# rank higher
    assert chord_names("2#", "E4,F#4") == ["E4", "F#4"]  # 2n-02: no sign at all beats a third
    assert chord_names(0, "C4,D4,E4") == ["C4", "D4", "E4"]  # 3n-11: so does a cluster
    assert chord_names("2b", "F#4,G#4") == ["Gb4", "Ab4"]  # 2n-06: never a printed sharp with a printed flat
    assert chord_names("2#", "C#4,E4,G4,A#4") == ["C#4", "E4", "G4", "Bb4"]  # 4n-04: Do# of the key signature is not printed
    assert chord_names(0, "C5,C#5") == ["C5", "Db5"]  # 2n-07: a second before two notes on one line
    assert chord_names("4#", "C5,D#5") == ["B#4", "D#5"]  # 2n-08: one sign, not two
    assert chord_names("2b", "B4,D#5") == ["B4", "Eb5"]  # 2n-09: a natural sign only, not a natural and a sharp
    assert chord_names("3b", "C4,E4,G#4") == ["C4", "E4", "Ab4"]  # 3n-10: the same
    assert chord_names("1b", "D4,G#4") == ["D4", "G#4"]  # 2n-10: the shorter chord
    assert chord_names(0, "C#4,F4,G#4,B4") == ["C#4", "E#4", "G#4", "B4"]  # 4n-07: thirds, all sharps
    assert chord_names("2#", "C4,Eb4,G4,C5") == ["C4", "Eb4", "G4", "C5"]  # 4n-09: no rare name when signs tie


def test_the_chord_rule_of_the_confirmed_passages():
    """User, 2026-11-09, gallery section "Para confirmar": the cards and their notes."""
    assert chord_names("3b", "B3,D#4,F#4") == ["B3", "D#4", "F#4"]  # cf-01: Si Re# Fa# are common, Dob is strange
    assert chord_names("6b", "C4,Gb4,Ab4") == ["C4", "Gb4", "Ab4"]  # cf-03: a second with no sign beside it stays
    assert chord_names("6b", "Bb3,D4,Ab4,Bb4") == ["Bb3", "D4", "Ab4", "Bb4"]  # cf-04
    assert chord_names("4#", "G4,A#4,D#5") == ["G4", "A#4", "D#5"]  # cf-06: no flat with a natural in a key of sharps
    assert chord_names("2b", "B3,G#4") == ["B3", "G#4"]  # cf-05: the shorter chord
    left = f1.read("F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=4#\n1  L: D#2,D#3,G3,C#4,D#4:4\n")
    fs, _ = app.to_frames(left)  # cf-02: one natural sign, not three flats and a natural
    assert sorted((n.midi, n.step, n.alter) for n in fs.notes)[0][1:] == ("D", 1)


def test_a_chord_keeps_its_names_when_another_spelling_looks_the_same():
    """The rule leaves the key signature's family only to draw better: an octave Solb with 4 flats is not a Fa#."""
    assert chord_names("4b", "Gb4,Gb5") == ["Gb4", "Gb5"]
    assert chord_names("3#", "E4,A#4,D5") == ["E4", "Bb4", "D5"]  # Sib is the nearer sign (La# is 2 after Fa Do Sol)
    assert chord_names("2b", "F#4,G#4") == ["Gb4", "Ab4"]  # 2n-06: Fa# Sol# looks the same as Solb Lab
    assert chord_names("4#", "C4,D#4,G#4,C5") == ["B#3", "D#4", "G#4", "B#4"]  # P069 (user, 2026-11-04)


def test_a_line_where_both_names_meet_a_neighbour():
    """User, 2026-11-09 (ln-08, ln-09, ln-12): with no key signature the sharp is written; Reb between two Re# is not."""
    assert line_names(0, "1 R: E4:4", "2 R: Eb4:4", "3 R: D4:4") == ["E4", "D#4", "D4"]
    assert line_names(0, "1 R: C5:4", "2 R: C#5:4", "3 R: D5:4") == ["C5", "C#5", "D5"]
    assert line_names("4#", "1 R: D#5:4", "2 R: F#5:4", "3 R: C#5:4", "4 R: C5:4", "5 R: D#5:4") == ["D#5", "F#5", "C#5", "C5", "D#5"]


def test_no_new_name_without_a_collision_or_a_natural_sign():
    assert chord_names("4#", "C4,E4,G#4") == ["C4", "E4", "G#4"]  # a third: the natural sign stays
    assert chord_names("4#", "C4") == ["C4"]  # alone
    assert chord_names("0", "C4,D4,G4") == ["C4", "D4", "G4"]  # no natural sign to replace: a plain second stays
    assert chord_names("4#", "B3,C4,G#4") == ["B3", "C4", "G#4"]  # Si# would stand on the line of Si


def line_names(key, *bars):
    text = f"F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key={key}\n" + "\n".join(bars) + "\n"
    fs, info = app.to_frames(f1.read(text))
    assert info["problems"] == []
    return [f"{n.step}{ {1: '#', -1: 'b', 0: ''}[n.alter]}{n.octave}" for n in sorted(fs.notes, key=lambda n: (n.frame, n.staff, n.midi))]


def test_a_single_note_leaves_the_height_of_its_neighbour():
    """User, 2026-11-09: Si Sib Si reads as one repeated note; Si La# Si shows the heads at two heights."""
    assert line_names("1b", "1 R: B4:4", "2 R: Bb4:4", "3 R: B4:4") == ["B4", "A#4", "B4"]  # against the flats
    assert line_names("2b", "1 R: B4:4", "2 R: Bb4:4") == ["B4", "A#4"]  # two notes are enough
    assert line_names("2b", "1 R: Bb4:4", "2 R: B4:4", "3 R: Bb4:4") == ["A#4", "B4", "A#4"]
    assert line_names(0, "1 R: F4:4", "2 R: F#4:4", "3 R: F4:4") == ["F4", "Gb4", "F4"]
    assert line_names("2#", "1 R: D5:4", "2 R: D#5:4", "3 R: D5:4") == ["D5", "Eb5", "D5"]  # against the sharps
    assert line_names("1b", "1 R: D5,B4:4", "2 R: Bb4:4") == ["B4", "D5", "A#4"]  # a chord is a neighbour too


def test_heights_stay_when_the_rule_does_not_apply():
    assert line_names("1b", "1 R: E4:4", "2 R: Eb4:4", "3 R: D4:4") == ["E4", "Eb4", "D4"]  # Re# on the line of Re
    assert line_names(0, "1 R: C5:4", "2 R: C#5:4", "3 R: D5:4") == ["C5", "C#5", "D5"]  # Reb on the line of Re
    assert line_names("1b", "1 R: B4:4", "2 R: Bb5:4") == ["B4", "Bb5"]  # another octave
    assert line_names("1b", "1 R: B4:4", "2 L: Bb3:4") == ["B4", "Bb3"]  # the other hand
    assert line_names("1b", "1 R: B4:4", "2 R: G4:4", "3 R: Bb4:4") == ["B4", "G4", "Bb4"]  # not the next figure
    assert line_names("1b", "1 R: B4:4", "2 R: G4,Bb4:4") == ["B4", "G4", "Bb4"]  # in a chord: the chord rules decide
    assert line_names("1b", "1 R: Bb4:4", "2 R: Bb4:4") == ["Bb4", "Bb4"]  # the same key


def test_natural_sign_is_drawn_and_kept_by_the_app():
    text = "F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=4b\n1 R: B4:4 Cb5:4\n2 R: E5:4\n"
    fs, info = app.to_frames(f1.read(text))
    assert info["problems"] == []  # frames.check accepts what the user's rule writes
    assert {(n.step, n.alter) for n in fs.notes} == {("B", 0), ("E", 0)}
    assert not any(n.spelled for n in fs.notes)  # the user's spelling rule is the app's own (07 Phase 5 in aimpromptu)
    assert set(printed_signs(fs).values()) == {"n"}
    assert " sp" not in app.frames_text(fs)  # so the frames text needs no tag to keep these names
    assert [n.midi for n in app_f1.read(app.frames_text(fs)).notes] == [n.midi for n in fs.notes]


def test_frames_sheet_rules_on_hard_input():
    # two figures at one column of one hand, a beam of 10 semifusas (columns closer than 40 ms), a dotted note
    text = ("F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=0\n"
            "1 R: C4:2 E5:8 b1\n1+1/2 R: F5:8 b1\n"
            + "".join(f"2+{k}/16 R: {p}:64 b2\n" if k else f"2 R: {p}:64 b2\n"
                      for k, p in enumerate(["C5", "D5", "E5", "F5", "G5", "A5", "B5", "C6", "D6", "E6"]))
            + "3 L: C3:4.\n4+1/2 L: G2:8\n")
    fs, info = app.to_frames(f1.read(text))
    assert info["problems"] == []
    assert info["two_figures"] == 1 and info["beams_cut"] == 1
    cols = sorted({n.frame for n in fs.notes if n.staff == 1})
    assert len(cols) == len(set(cols)) == 12  # every onset keeps its own column
    dotted = next(n for n in fs.notes if n.step == "C" and n.octave == 3)
    assert dotted.figure == 4 and dotted.len_ms == 750.0


# ------------------------------------------------------------------ metrics
