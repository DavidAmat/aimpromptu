"""F1 marks of a printed sheet (implementation 07, Phase 4): the trill tags of the PDF reader (research plan 02b,
phase 5d; the user's decision of 2026-11-15) and the mark of small print played in time.

``tr`` the letters, ``trs`` the short trill, an accidental printed above the sign as a suffix (``tr#``, ``trb``,
``trn``), and ``~>`` the end of the wavy line: a position in the note's bar, ``<bar>:<position>`` in a later bar
(bars view), or a column with at most two decimals (frames view). ``small``: a note of small print played in time.

The first ten tests are the research's ``tests/test_f1_trills.py`` (research commit ``6a08a4c``) on the app's names;
from this phase they are the app's tests, not copied again.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.data import Note, Sheet, to_frames_sheet
from aitu_backend.sheet.sheet.frames import check

BARS = """F1 bars
clefs: R=treble L=bass
bar 249 meter=3/4 key=3#
1        L: E3:4  R: E#4:16 b1 grace F#4:4. tr ~>2+5/6
2        L: A3,C4:4
3        L: A3:4  R: E5:8 b2 trs# G5:8 b2 tr ~>250:1+1/2
bar 250
1        L: D3:2  R: A4:2 trn
"""

HEAD = "F1 frames frameMs=40\nkey=0 clefs: R=treble L=bass\n"


def _by(sheet, step, octave):
    return next(n for n in sheet.notes if n.step == step and n.octave == octave)


# ------------------------------------------------------------------ the research's tests (trills)


def test_polonaises_089_line_ends_between_two_left_hand_chords():
    """P051: the line of F#4 ends between the left-hand chords of beats 2+2/3 and 3, in the same bar."""
    s = f1.read(BARS)
    n = _by(s, "F", 4)
    assert n.ornaments == ("trill",) and n.trill_end == Fraction(11, 6) and n.trill_acc is None
    assert not _by(s, "E", 4).ornaments  # the decoration note before the trill keeps no tag


def test_line_end_in_a_later_bar_and_round_trip():
    s = f1.read(BARS)
    g = _by(s, "G", 5)
    assert g.trill_end == Fraction(7, 2)  # bar 250 starts at 3 quarters; 1+1/2 is half a quarter later
    text = f1.write(s)
    assert "tr ~>250:1+1/2" in text and "tr ~>2+5/6" in text
    assert f1.write(f1.read(text)) == text


def test_polonaises_020_short_trill_and_accidentals():
    """P048: the short trill sign is ``trs``; a sign above a natural is ``trn``."""
    s = f1.read(BARS)
    assert _by(s, "E", 5).ornaments == ("shorttrill",) and _by(s, "E", 5).trill_acc == 1
    assert _by(s, "A", 4).ornaments == ("trill",) and _by(s, "A", 4).trill_acc == 0


def test_chords_with_another_trill_end_are_two_chords():
    s = f1.read(BARS)
    text = f1.write(s)
    assert "E5:8 b2 trs# G5:8 b2 tr ~>250:1+1/2" in text  # one hand, one time, two tag sets: two groups


def test_frames_view_end_is_a_frame():
    s = f1.read(HEAD + "f0       R: C5:4 tr ~>f30\n")
    assert s.notes[0].trill_end == 30
    assert f1.write(s, mode="frames").splitlines()[-1].endswith("C5:4 tr ~>f30")


@pytest.mark.parametrize("bad", ["~>", "~>9:1", "~>2+x"])
def test_bad_ends_are_errors(bad):
    with pytest.raises(f1.F1Error):
        f1.read(BARS.replace("~>2+5/6", bad))


def test_frames_end_must_be_a_frame():
    with pytest.raises(f1.F1Error):
        f1.read(HEAD + "f0       R: C5:4 tr ~>2\n")


def test_notes_that_differ_only_in_the_end_of_the_line_stay_apart():
    """F1 chords share every tag: two notes of one hand and time whose lines end apart are written as two groups,
    or one end would be lost."""
    text = "F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=0\n1        R: C5:4 tr ~>2 E5:4 tr ~>3\n"
    s = f1.read(text)
    assert sorted(n.trill_end for n in s.notes) == [Fraction(1), Fraction(2)]
    assert sorted(n.trill_end for n in f1.read(f1.write(s)).notes) == [Fraction(1), Fraction(2)]


# ------------------------------------------------------------------ the frames end with decimals (Phase 4)


def test_frames_end_keeps_two_decimals():
    """The reader puts the end between the columns of the two onsets around it, at the share of the print (the
    user's rule of 2026-11-15): with onsets one column apart, only a decimal column is between them."""
    s = f1.read(HEAD + "f0       R: C5:4 tr ~>f61.53\nf61      R: B4:16 b1\nf62      R: C5:16 b1\n")
    assert _by(s, "C", 5).trill_end == pytest.approx(61.53)
    text = f1.write(s, mode="frames")
    assert "C5:4 tr ~>f61.53" in text
    assert f1.write(f1.read(text), mode="frames") == text


@pytest.mark.parametrize(
    ("end", "text"), [(61.5333, "61.53"), (61.5, "61.5"), (30.0, "30"), (30, "30"), (12345.678, "12345.68")]
)
def test_frames_end_text(end, text):
    s = Sheet(notes=[Note(time=None, staff=1, step="C", alter=0, octave=5, figure=4, frame=0,
                          ornaments=("trill",), trill_end=end)], clefs={1: "G2", 2: "F4"}, key=0)
    assert f1.write(s, mode="frames").splitlines()[-1].endswith(f"tr ~>f{text}")


@pytest.mark.parametrize("bad", ["~>f61.533", "~>f61.", "~>f.5", "~>f-3"])
def test_bad_frames_ends_are_errors(bad):
    with pytest.raises(f1.F1Error):
        f1.read(HEAD + f"f0       R: C5:4 tr {bad}\n")


def test_a_failed_read_leaves_nothing_for_the_next_one():
    """The ends of the bars view wait for the last bar; a text that fails after a ``~>`` must not hand its end to
    the next text read (the backend reads F1 on several threads)."""
    broken = BARS.replace("bar 250\n", "bar 250 colour=red\n")
    with pytest.raises(f1.F1Error):
        f1.read(broken)
    s = f1.read("F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=0\n1        R: C5:4 tr\n")
    assert s.notes[0].trill_end is None


def test_end_in_an_unknown_bar_names_the_bar_of_the_note():
    with pytest.raises(f1.F1Error, match="bar 249"):
        f1.read(BARS.replace("~>250:1+1/2", "~>251:1"))


# ------------------------------------------------------------------ small print in time (Phase 4)


def test_small_print_round_trip_in_both_views():
    bars = "F1 bars\nclefs: R=treble L=bass\nbar 1 meter=4/4 key=0\n1        R: C5:16 b1 small\n1+1/4    R: D5:16 b1 small\n"
    s = f1.read(bars)
    assert all(n.print_small for n in s.notes)
    assert f1.write(s) == bars
    frames = HEAD + "f0       R: C5:16 b1 small\nf1       R: D5:16 b1 small\n"
    assert f1.write(f1.read(frames), mode="frames") == frames


def test_small_and_big_heads_of_one_column_are_two_groups():
    """A chord shares every tag: a small head beside a big one is written apart, or the size of one would be lost."""
    s = f1.read(HEAD + "f0       R: C5:4 E5:4 small\n")
    assert [n.print_small for n in sorted(s.notes, key=lambda n: n.midi)] == [False, True]
    assert f1.write(s, mode="frames").splitlines()[-1].endswith("R: C5:4 E5:4 small")


def test_a_sheet_with_no_new_mark_writes_as_before():
    """Every old sheet: no new field set, no new tag written."""
    text = HEAD + "f0       L: C3:4  R: E5:8 b1 tr G5:8 b1\n[]x5\nf6       R: F5:8 b1\n"
    s = f1.read(text)
    assert all(n.trill_end is None and n.trill_acc is None and not n.print_small for n in s.notes)
    assert f1.write(s, mode="frames") == text


def test_marks_are_part_of_the_note():
    n = Note(time=None, staff=1, step="C", alter=0, octave=5, figure=16, frame=0)
    assert n != replace(n, print_small=True)
    assert n != replace(n, trill_acc=1)
    assert n != replace(n, trill_end=3)


# ------------------------------------------------------------------ the checker of the frames sheet (Phase 4)


def _frames(*lines: str):
    return f1.read(HEAD + "".join(line + "\n" for line in lines))


def test_check_accepts_the_new_marks():
    s = _frames("f0       R: C5:4 trs# ~>f5.5", "f6       R: D5:16 b1 small", "f7       R: E5:16 b1 small")
    assert check(s) == []


def test_check_wants_a_sign_under_an_accidental():
    s = _frames("f0       R: C5:4 tr#")
    s.notes[0].ornaments = ()
    assert check(s) == ["f0: an accidental above no trill sign on C5"]
    s.notes[0].ornaments, s.notes[0].trill_acc = ("trill",), 3
    assert check(s) == ["f0: trill accidental 3 on C5"]


def test_check_wants_the_line_to_end_after_its_note():
    assert check(_frames("f4       R: C5:4 tr ~>f4")) == ["f4: the wavy line of C5 ends at f4, not after its note"]
    assert check(_frames("f4       R: C5:4 ~>f6")) == []  # a line with no letters: the print has them


# ------------------------------------------------------------------ bars sheet -> frames sheet


def test_to_frames_sheet_turns_the_end_into_a_column():
    s = f1.read(BARS)
    for n in s.notes:
        n.frame = None
    fs = to_frames_sheet(s, tempo=60.0)  # one quarter = 1000 ms = 25 columns
    assert _by(fs, "F", 4).trill_end == 46  # 11/6 quarters = 1833 ms -> column 45.8 -> 46
    assert _by(fs, "G", 5).trill_end == 88  # 7/2 quarters = 3500 ms
    assert _by(fs, "A", 4).trill_end is None
    assert "~>f46" in f1.write(fs, mode="frames")
