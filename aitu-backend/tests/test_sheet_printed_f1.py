"""F1 for sheets read "as printed" (implementation 08, Phase 2, step A of ``phase-2/f1-printed-spec.md``): the new fields
of ``Note`` and ``Sheet``, their F1 text in the frames view, what ``frames.check`` asks of a printed sheet, and the
signs of a printed sheet (``frames.printed_signs``).

A sheet that uses none of the additions reads, checks and writes as before; a sheet without ``printed`` keeps the old
rules (every new field is a problem there).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet.data import ExtraStaff, Note, Sheet, compare
from aitu_backend.sheet.sheet.frames import cells_of, check, printed_signs
from aitu_backend.sheet.sheet.matrix import cells_of_sheet
from aitu_backend.sheet.sheet.spelling import name_notes, sign

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\n"
PLAIN = "F1 frames frameMs=40 quarterMs=500\n"


def frames(*lines: str, key: str = "0", printed: bool = True, clefs: str = "R=treble L=bass") -> str:
    return (PRINTED if printed else PLAIN) + f"key={key} clefs: {clefs}\n" + "\n".join(lines) + "\n"


def round_trip(text: str) -> Sheet:
    sheet = f1.read(text)
    assert f1.write(sheet, mode="frames") == text
    return sheet


def by(sheet: Sheet, name: str, frame: int | None = None, **kw) -> Note:
    found = [
        n
        for n in sheet.notes
        if f1.spn(n.step, n.alter, n.octave) == name
        and (frame is None or n.frame == frame)
        and all(getattr(n, k) == v for k, v in kw.items())
    ]
    assert len(found) == 1, (name, frame, found)
    return found[0]


def signs(text: str) -> dict[tuple[str, int], str]:
    sheet = f1.read(text)
    got = printed_signs(sheet)
    return {(f1.spn(n.step, n.alter, n.octave), n.frame): got[id(n)] for n in sheet.notes if id(n) in got}


# ------------------------------------------------------------------ the text


def test_stem_side_and_beam_counts_round_trip():
    text = frames(
        "f0       R: C5:8 b1=1/1 up",
        "f1       R: D5:16 b1=1/2 dn",
        "f2       R: E5:16 b1=2/0",
    )
    s = round_trip(text)
    c, d, e = by(s, "C5"), by(s, "D5"), by(s, "E5")
    assert (c.stem, c.beam_counts) == (1, (1, 1))
    assert (d.stem, d.beam_counts) == (-1, (1, 2))
    assert (e.stem, e.beam_counts, e.beam) == (None, (2, 0), d.beam)
    assert check(s) == []


def test_second_stem_round_trip_and_not_a_note():
    text = frames(
        "f0       R: C4:8 b1=0/1 up E4:8 b2=0/1 dn",
        "f1       R: G4:8 b1=1/0 up G4:16 b2=1/2 dn stem2",
        "f2       R: B4:16 b2=2/0 dn",
    )
    s = round_trip(text)
    head = by(s, "G4", 1, stem2=False)
    second = by(s, "G4", 1, stem2=True)
    assert head.figure == 8 and second.figure == 16 and second.beam != head.beam and second.stem == -1
    assert s.notes.index(second) == s.notes.index(head) + 1  # Sheet.sort keeps a second stem right after its head
    assert check(s) == []
    assert len(cells_of_sheet(s)) == 4  # not a note of the matrix
    assert compare(s, s)["notes"] == 4


def test_second_stem_after_its_head_in_a_chord():
    """A second stem on the middle note of a chord does not cut the chord's token."""
    text = frames(
        "f0       R: C4,E4,G4:4 E4:8 b1=0/1 stem2",
        "f1       R: F4:8 b1=1/0",
    )
    s = round_trip(text)
    assert [n.stem2 for n in s.notes if n.frame == 0] == [False, False, True, False]
    assert check(s) == []


def test_grace_after_round_trip():
    text = frames("f0       R: D5:4 tr", "[]x7", "f8       R: C5:16 grace after", "f9       R: B4:16 grace/ after")
    s = round_trip(text)
    assert by(s, "C5").grace_after and by(s, "C5").grace == "unacc"
    assert by(s, "B4").grace_after and by(s, "B4").grace == "acc"
    assert check(s) == []  # a grace note after its note needs no note after it


def test_dots_and_tuplets_of_a_printed_sheet():
    text = frames(
        "f0       R: C5:8. b1=1/1",
        "f1       R: D5:16 b1=2/0",
        "[]x2",
        "f4       L: C3:8 (t3 b2=0/1",
        "f5       L: E3:8 t3 b2=1/1",
        "f6       L: G3:8 t3 b2=1/0",
    )
    s = round_trip(text)
    assert by(s, "C5").dots == 1 and {n.tuplet for n in s.notes if n.staff == 2} == {"3/2"}
    assert check(s) == []
    plain = f1.read(text.replace(" printed=1", ""))
    assert any("puntillo" in p for p in check(plain)) and any("tuplet" in p for p in check(plain))


@pytest.mark.parametrize("kind", ["double", "final", "repeat-start", "repeat-end", "repeat-both"])
def test_bar_lines_round_trip(kind):
    text = frames(
        "f0       R: C5:4",
        "[]x11",
        "f12 bar",
        "f12      R: D5:4",
        "[]x11",
        f"f24 bar={kind}",
    )
    s = round_trip(text)
    assert s.bar_lines == [(12, "normal"), (24, kind)]
    assert check(s) == []


def test_bar_line_with_a_key_change():
    text = frames("f0       R: C5:4", "[]x11", "f12 bar=double", "f12 key=2#", "f12      R: F#5:4")
    s = round_trip(text)
    assert s.bar_lines == [(12, "double")] and s.key_changes == [(12, 2)]


@pytest.mark.parametrize(
    "line, extra",
    [
        ("extra X=above", ExtraStaff("above", False, 1)),
        ("extra X=between,small", ExtraStaff("between", True, 2)),
        ("extra X=below,small,hand=R", ExtraStaff("below", True, 1)),
        ("extra X=above,hand=L", ExtraStaff("above", False, 2)),
    ],
)
def test_extra_staff_round_trip(line, extra):
    text = frames(
        line,
        "f0       L: C3:4  R: C5:4  X: E6:8 b1=0/1",
        "f1       X: clef=bass G6:8 b1=1/0",
        clefs="R=treble L=bass X=treble",
    )
    s = round_trip(text)
    assert s.extra_staff == extra and s.clefs[3] == "G2"
    assert {n.staff for n in s.notes if n.octave == 6} == {3}
    assert s.clef_changes == [(1, 3, "F4")]
    assert check(s) == []


def test_extra_line_after_the_titles():
    text = frames('title "Op. 2"', "extra X=above", "f0       X: C6:4", clefs="R=treble L=bass X=treble")
    s = round_trip(text)
    assert f1.with_titles(text, {"title": "Op. 3"}) == text.replace("Op. 2", "Op. 3")
    assert s.titles == {"title": "Op. 2"}


def test_bad_text_of_the_additions():
    with pytest.raises(f1.F1Error, match="unknown tag 'upp'"):
        f1.read(frames("f0       R: C5:4 upp"))
    with pytest.raises(f1.F1Error, match="unknown tag"):
        f1.read(frames("f0       R: C5:8 b1=1"))
    with pytest.raises(f1.F1Error, match="place"):
        f1.read(frames("extra X=over"))
    with pytest.raises(f1.F1Error, match="field"):
        f1.read(frames("extra X=above,big"))


def test_old_text_unchanged():
    """A sheet that uses none of the additions writes the same text as before, byte for byte."""
    text = (
        "F1 frames frameMs=40 quarterMs=500 printed=1\n"
        "key=3# clefs: R=treble L=bass\n"
        'title "Superestrella"\n'
        "[]x8\n"
        "f8       L: E3:4  R: C#5:8 b1\n"
        "f9       R: D5:8 b1 fg2\n"
        "[]x2\n"
        "f12      R: A4:16 grace/ E5:4 tr# ~>f20.5\n"
        "f13      L: C2:2 8va  R: F#5:4 small sp\n"
        "f14 key=2b\n"
        "f14      L: clef=treble Bb4:4 fix\n"
    )
    s = round_trip(text)
    assert not s.bar_lines and s.extra_staff is None
    assert not any(n.stem or n.beam_counts or n.stem2 or n.grace_after for n in s.notes)
    built = Sheet(
        notes=[Note(None, 1, "C", 0, 5, figure=8, beam=7, frame=0), Note(None, 1, "D", 0, 5, figure=8, beam=7, frame=1)],
        clefs={1: "G2", 2: "F4"},
        key=0,
    )
    assert f1.write(built, mode="frames") == (
        "F1 frames frameMs=40\nkey=0 clefs: R=treble L=bass\nf0       R: C5:8 b1\nf1       R: D5:8 b1\n"
    )


def test_notes_differing_in_a_new_field_are_two_chords():
    text = frames("f0       R: C5:4 up E5:4 dn")
    s = round_trip(text)
    assert [n.stem for n in s.notes] == [1, -1]


# ------------------------------------------------------------------ frames.check


def problems(*lines: str, printed: bool = True, **kw) -> list[str]:
    return check(f1.read(frames(*lines, printed=printed, **kw)))


def test_check_second_stem_without_a_head():
    got = problems("f0       R: C5:4 D5:8 stem2")
    assert got == ["f0: a second stem with no head D5"]


def test_check_beam_counts_without_a_beam():
    s = f1.read(frames("f0       R: C5:8"))
    s.notes[0].beam_counts = (1, 0)
    assert check(s) == ["f0: beam lines on C5, which has no beam group"]


def test_check_figure_against_beam_counts():
    got = problems("f0       R: C5:8 b1=1/2", "f1       R: D5:16 b1=2/0")
    assert got == ["f0: a 8 on C5 with beam lines 1/2"]
    assert problems("f0       R: C5:32 b1=0/3", "f1       R: D5:32 b1=3/0") == []


def test_check_unknown_bar_line():
    assert problems("f0       R: C5:4", "f12      bar=dashed") == ["f12: a bar line of an unknown kind 'dashed'"]


def test_check_staff_three_without_extra_staff():
    got = problems("f0       R: C5:4  X: C6:4", clefs="R=treble L=bass X=treble")
    assert got == ["f0: C6 is on the pentagrama extra, and the sheet has none"]


def test_check_after_on_a_note_that_is_not_a_grace():
    assert problems("f0       R: C5:4 after") == ["f0: 'after' on C5, which is not a grace note"]


def test_check_grace_after_needs_a_note_before():
    assert problems("f0       R: C5:16 grace after", "f2       R: D5:4") == ["f0 R: a grace note after no note"]


def test_check_long_beam_group_and_names_of_a_printed_sheet():
    run = [f"f{i:<7d}R: {p}:16 b1" for i, p in enumerate(["C5", "D5", "E5", "F5", "G5", "A5", "B5", "C6", "D6"])]
    assert problems(*run) == []
    assert problems(*run, printed=False) == ["f0 R: beam group of 9 notes (at most 8)"]
    # a printed name is kept (F##4 is G4 by the rules)
    assert problems("f0       R: F##4:4 Cb5:4") == []
    assert len(problems("f0       R: F##4:4 Cb5:4", printed=False)) == 2


def test_check_new_fields_in_a_sheet_that_is_not_printed():
    text = frames(
        "f0       R: C5:8 b1=0/1 up E5:8 b2 dn",
        "f1       R: D5:8 b1=1/0 E5:8 b2 stem2",
        "f2       R: E5:16 grace after",
        "f3       R: F5:4",
        "f12 bar",
        printed=False,
    )
    got = check(f1.read(text))
    for expected in (
        "bar lines in a sheet that is not printed",
        "f0: the stem side on C5 in a sheet that is not printed",
        "f0: beam lines on C5 in a sheet that is not printed",
        "f1: a second stem on E5 in a sheet that is not printed",
        "f2: 'after' on E5 in a sheet that is not printed",
    ):
        assert expected in got
    s = f1.read(frames("extra X=above", "f0       R: C5:4  X: C6:4", printed=False))
    got = check(s)
    assert "a pentagrama extra in a sheet that is not printed" in got and "f0: C6 has no hand" in got


def test_check_unchanged_for_an_old_sheet():
    text = frames("f0       R: C5:4.", "f1       R: F##4:4", printed=False)
    assert check(f1.read(text)) == ["f0: puntillo on C5", "f1: F+24 is written G+04 in the armadura 0"]


# ------------------------------------------------------------------ the signs of a printed sheet


def test_sign_of_double_alterations():
    assert sign("F", 2, 0) == "##" and sign("B", -2, -1) == "bb"
    assert sign("F", 1, 1) is None and sign("F", 0, 1) == "n"


def test_outside_the_armadura_every_time():
    text = frames("f0       R: F#5:4", "f12 bar", "f12      R: F#5:4", "f13      R: F##5:4", "f14      R: Bbb4:4")
    assert signs(text) == {("F#5", 0): "#", ("F#5", 12): "#", ("F##5", 13): "##", ("Bbb4", 14): "bb"}


def test_return_in_the_same_compas():
    text = frames("f0       R: F#5:4", "f1       R: G5:4", "f2       R: A5:4", "f3       R: F5:4", "f12      bar")
    assert signs(text) == {("F#5", 0): "#", ("F5", 3): "n"}


def test_return_in_the_next_compas_with_the_armadura():
    text = frames("f0       R: F5:4", "f12 bar", "f20      R: F#5:4", "f21      R: F#5:4", key="1#")
    assert signs(text) == {("F5", 0): "n", ("F#5", 20): "#"}  # only the first return


def test_no_return_sign_after_two_compases():
    text = frames("f0       R: Eb5:4", "f12 bar", "f24      bar", "f24      R: E5:4")
    assert signs(text) == {("Eb5", 0): "b"}


def test_return_of_a_double_alteration_to_the_armadura():
    text = frames("f0       R: F##5:4", "f1       R: F#5:4", key="1#")
    assert signs(text) == {("F##5", 0): "##", ("F#5", 1): "#"}


def test_return_only_in_the_same_staff_and_octave():
    text = frames("f0       L: F#3:4  R: F#5:4", "f1       L: F4:4  R: F4:4", "f2       R: F5:4", "f12      bar")
    assert signs(text) == {("F#3", 0): "#", ("F#5", 0): "#", ("F5", 2): "n"}


def test_return_without_bar_lines_same_group_or_next_note():
    group = frames("f0       R: F#5:8 b1", "f1       R: G5:8 b1", "f2       R: F5:8 b1", "f3       R: C5:4")
    assert signs(group) == {("F#5", 0): "#", ("F5", 2): "n"}
    later = frames("f0       R: F#5:4", "f1       R: G5:4", "f2       R: F5:4")
    assert signs(later) == {("F#5", 0): "#"}
    after = frames("f0       R: F#5:4", "f1       R: F5:4")
    assert signs(after) == {("F#5", 0): "#", ("F5", 1): "n"}


def test_signs_of_the_pentagrama_extra():
    text = frames(
        "extra X=above", "f0       X: C#6:4", "f1       X: C6:4", clefs="R=treble L=bass X=treble"
    )
    assert signs(text) == {("C#6", 0): "#", ("C6", 1): "n"}


def test_signs_of_a_sheet_without_printed_unchanged():
    """The old rules 7 and 8 stay: a reminder becuadro only on the next column; the sostenido again after a
    becuadro in the same beam group or the next note; no bar lines."""
    later = frames("f0       R: F#5:8 b1", "f1       R: G5:8 b1", "f2       R: F5:8 b1", printed=False)
    assert signs(later) == {("F#5", 0): "#"}
    courtesy = frames("f0       R: F5:8 b1", "f1       R: G5:8 b1", "f2       R: F#5:8 b1", key="1#", printed=False)
    assert signs(courtesy) == {("F5", 0): "n", ("F#5", 2): "#"}
    reminder = frames("f0       R: F#5:4", "f1       R: F5:4", printed=False)
    assert signs(reminder) == {("F#5", 0): "#", ("F5", 1): "n"}


def test_a_second_stem_prints_no_sign_and_takes_its_heads_name():
    s = f1.read(frames("f0       R: F#5:4 Gb5:8 b1 stem2", "f1       R: G5:8 b1"))
    got = printed_signs(s)
    assert [got.get(id(n)) for n in s.notes if n.frame == 0] == ["#", None]
    notes = [replace(n) for n in s.notes]
    name_notes(notes, lambda f: 0)
    assert {(n.step, n.alter) for n in notes if n.frame == 0} == {("F", 1)}


def test_cells_of_skips_a_second_stem():
    import numpy as np

    from aitu_backend.pmn.notes import HAND_RIGHT, Notes

    s = f1.read(frames("f0       R: C5:4 C5:8 b1 stem2", "f1       R: D5:8 b1"))
    notes = Notes.build(
        key=np.array([72 - 21, 74 - 21]), on_ms=np.array([0.0, 40.0]), len_ms=np.array([400.0, 200.0]),
        hand=np.array([HAND_RIGHT, HAND_RIGHT]),
    )
    got, lost = cells_of(s, notes)
    assert lost == 0 and sum(got.values()) == 2


# ------------------------------------------------------------------ beam groups across the pentagramas


CROSS = (
    "f0       L: C3:16 b1",
    "f1       L: E3:16 b1",
    "f2       L: G3:16 b1",
    "f3       R: C4:16 b1",
)


def test_beam_group_across_the_staves_with_one_stem_above():
    """The last grupo of an arpeggio: 3 stems in the left hand and 1 in the right hand, one group."""
    assert problems(*CROSS) == []


def test_beam_group_of_one_stem_is_still_a_problem():
    assert problems("f0       R: C5:8 b1", "f1       R: D5:4") == ["f0 R: beam group of one note"]
    # a second stem is a stem of its own group: alone, it is a group of one stem
    assert problems("f0       R: C5:4 C5:8 b1 stem2", "f1       R: D5:4") == ["f0 R: beam group of one note"]


def test_beam_group_across_the_staves_in_a_sheet_that_is_not_printed():
    assert problems(*CROSS, printed=False) == ["f3 R: beam group of one note"]
