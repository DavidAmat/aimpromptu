"""The second pass: the sounding pitch and the printed name of every head (README.md of aitu_ocr.second_pass, "Pitch").

Each annotation is made up; the expected values are written by hand.
"""

from __future__ import annotations

from textwrap import dedent

from aitu_ocr.second_pass import second_pass


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def name(n) -> str:
    return f"{n.step}{ {-2: 'bb', -1: 'b', 0: '', 1: '#', 2: '##'}[n.alter]}{n.octave}"


def names(r, staff: str = "U", ai: int = 0) -> list[str]:
    keys = sorted(k for k in r.note_of if k[0] == ai and k[2] == staff)
    return [name(r.note_of[k]) for k in keys]


def no_errors(r) -> None:
    assert [str(p) for p in r.errors] == []


def test_the_armadura_alters_a_head_with_no_sign():
    r = second_pass(
        [
            ann(
                """
        U: B4:4
        U: E5:4
        U: A4:4
        U: C5:4
        bar
    """,
                "U=treble L=bass key=3b",
            )
        ]
    )
    no_errors(r)
    assert names(r) == ["Bb4", "Eb5", "Ab4", "C5"]
    assert [s.midi for s in r.sounding] == [70, 75, 68, 72]


def test_a_sign_lasts_to_the_end_of_the_compas_and_ends_at_the_bar_line():
    r = second_pass([ann("""
        U: #F4:4
        U: F4:4
        bar
        U: F4:4
        bar
    """)])
    no_errors(r)
    assert names(r) == ["F#4", "F#4", "F4"]


def test_a_sign_on_another_octave_or_pentagrama_does_not_carry():
    r = second_pass([ann("""
        U: #F4:4
        U: F5:4
        L: F4:4
        bar
    """)])
    no_errors(r)
    assert names(r, "U") == ["F#4", "F5"]
    assert names(r, "L") == ["F4"]


def test_a_becuadro_against_the_armadura_lasts_the_compas():
    r = second_pass(
        [
            ann(
                """
        U: F5:4
        U: nF5:4
        U: F5:4
        bar
        U: F5:4
        bar
    """,
                "U=treble L=bass key=1#",
            )
        ]
    )
    no_errors(r)
    assert names(r) == ["F#5", "F5", "F5", "F#5"]


def test_a_doble_sostenido_keeps_its_printed_name():
    r = second_pass([ann("""
        U: xF4:4
        U: F4:4
        bar
    """)])
    no_errors(r)
    assert names(r) == ["F##4", "F##4"]
    assert [s.midi for s in r.sounding] == [67, 67]


def test_a_tied_head_keeps_the_alteracion_of_the_compas_before_only_for_itself():
    r = second_pass([ann("""
        U: #G4:2
        bar
        U: ~G4:4
        U: G4:4
        bar
    """)])
    no_errors(r)
    assert names(r) == ["G#4", "G#4", "G4"]


def test_a_tied_head_with_no_sign_before_takes_the_armadura():
    r = second_pass(
        [
            ann(
                """
        U: G4:2
        bar
        U: ~G4:4
        bar
    """,
                "U=treble L=bass key=1#",
            )
        ]
    )
    no_errors(r)
    assert names(r) == ["G4", "G4"]


def test_a_tied_head_across_two_crops():
    a = ann("""
        U: bE5:2
        bar
    """)
    b = ann("""
        U: ~E5:4
        U: E5:4
        bar
    """)
    r = second_pass([a, b])
    no_errors(r)
    assert names(r, ai=1) == ["Eb5", "E5"]


def test_an_octava_line_moves_the_sound_not_the_written_place():
    r = second_pass([ann("""
        8va U start
        U: C6:4
        U: D6:4
        8va U end
        U: E6:4
        8vb L start
        L: C2:4
        8vb L end
        bar
    """)])
    no_errors(r)
    up = [r.note_of[(0, i, "U", 0, 0)] for i in range(3)]
    assert [(n.octave, n.ottava, n.midi) for n in up] == [(7, 1, 96), (7, 1, 98), (6, 0, 88)]
    low = r.note_of[(0, 3, "L", 0, 0)]
    assert (low.octave, low.ottava, low.midi) == (1, -1, 24)


def test_a_15ma_line_and_a_line_that_ends_in_the_crop_with_no_start():
    r = second_pass([ann("""
        U: C5:4
        U: D5:4
        15ma U end
        U: E5:4
        bar
    """)])
    no_errors(r)
    got = [
        (r.note_of[(0, i, "U", 0, 0)].ottava, r.note_of[(0, i, "U", 0, 0)].midi) for i in range(3)
    ]
    assert got == [(2, 96), (2, 98), (0, 76)]


def test_an_octava_line_goes_on_into_the_next_crop():
    a = ann("""
        8va U start
        U: C6:4
        bar
    """)
    b = ann("""
        U: D6:4
        8va U end
        U: E6:4
        bar
    """)
    r = second_pass([a, b])
    no_errors(r)
    assert [
        r.note_of[k].midi for k in [(0, 0, "U", 0, 0), (1, 0, "U", 0, 0), (1, 1, "U", 0, 0)]
    ] == [96, 98, 88]
    assert not [p for p in r.problems if p.kind == "octava-no-start"]


def test_a_clef_change_changes_the_drawing_not_the_written_pitch():
    r = second_pass([ann("""
        U: C5:4
        clef U bass
        U: C3:4
        bar
    """)])
    no_errors(r)
    assert names(r) == ["C5", "C3"]
    f = r.note_of[(0, 1, "U", 0, 0)].frame
    assert r.sheet.clefs == {1: "G2", 2: "F4"}
    assert r.sheet.clef_changes == [(f, 1, "F4")]


def test_the_name_of_a_head_is_its_printed_letter():
    """Mi sostenido stays Mi sostenido; the second pass never renames (and never sets ``sp``)."""
    r = second_pass([ann("""
        U: #E5:4
        U: bC5:4
        bar
    """)])
    no_errors(r)
    assert names(r) == ["E#5", "Cb5"]
    assert not any(n.spelled for n in r.sheet.notes)
