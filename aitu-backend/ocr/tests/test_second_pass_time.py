"""The second pass: the onsets and lengths (README.md of aitu_ocr.second_pass, "Time"). One negra is 500 ms.

Each annotation is made up; the expected values are written by hand.
"""

from __future__ import annotations

from fractions import Fraction
from textwrap import dedent

import pytest

from aitu_ocr.second_pass import duration, second_pass, tuplet_ratio
from aitu_ocr.annotation import parse


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def column_ms(r, ai: int = 0) -> list[float]:
    """The onset of each column of annotation `ai`, in ms."""
    out: dict[int, float] = {}
    for k, n in r.note_of.items():
        if k[0] == ai:
            out.setdefault(k[1], n.on_ms)
    return [round(out[i], 3) for i in sorted(out)]


def kinds(r) -> list[str]:
    return [p.kind for p in r.problems]


def test_durations_and_printed_numbers():
    u = parse(
        ann(
            "U: C5:8. up b1 t1=3\nU: D5:16 up b1 t1=3\nU: E5:4..\nU: F5:16 up b2 t2=5\nU: G5:16 up b2 t2=5"
        )
    ).columns
    F = Fraction
    assert [duration(c.parts["U"][0]) for c in u] == [F(1, 2), F(1, 6), F(7, 4), F(1, 5), F(1, 5)]
    assert [tuplet_ratio(n) for n in (3, 5, 6, 7, 10, 22, 2, 4, 8)] == [
        (3, 2),
        (5, 4),
        (6, 4),
        (7, 4),
        (10, 8),
        (22, 16),
        (2, 3),
        (4, 3),
        (8, 6),
    ]


def test_two_hands_with_different_figures():
    r = second_pass([ann("""
        U: C5:4 L: C3:8 up b1
        L: D3:8 up b1
        U: D5:4 L: E3:8 up b2
        L: F3:8 up b2
        bar
    """)])
    assert column_ms(r) == [0, 250, 500, 750]
    assert [n.frame for n in sorted(r.sheet.notes, key=lambda n: n.on_ms) if n.staff == 2] == [
        0,
        6,
        13,
        19,
    ]
    assert r.sheet.bar_lines == [(25, "normal")]
    assert kinds(r) == []


def test_one_hand_rests_while_the_other_plays():
    r = second_pass([ann("""
        U: C5:4 L: C3:4
        U: D5:4
        U: E5:4 L: E3:4
        bar
    """)])
    assert column_ms(r) == [0, 500, 1000]
    assert r.note_of[(0, 2, "L", 0, 0)].on_ms == 1000
    assert kinds(r) == []


def test_a_dotted_corchea_and_a_semicorchea_against_two_corcheas():
    r = second_pass([ann("""
        U: C5:8. up b1 L: C3:8 dn b2
        L: D3:8 dn b2
        U: D5:16 up b1
        bar
    """)])
    assert column_ms(r) == [0, 250, 375]
    assert [r.note_of[(0, 0, "U", 0, 0)].len_ms, r.note_of[(0, 2, "U", 0, 0)].len_ms] == [375, 125]
    assert r.sheet.bar_lines == [(13, "normal")]  # 500 ms = 12.5 columns, halves up
    assert kinds(r) == []


def test_a_printed_tresillo_against_two_corcheas():
    r = second_pass([ann("""
        U: C5:8 up b1 t1=3 L: C3:8 dn b2
        U: D5:8 up b1 t1=3
        L: D3:8 dn b2
        U: E5:8 up b1 t1=3
        bar
    """)])
    assert column_ms(r) == [0, 166.667, 250, 333.333]
    u = [r.note_of[(0, i, "U", 0, 0)] for i in (0, 1, 3)]
    assert {n.tuplet for n in u} == {"3/2"} and len({n.tgroup for n in u}) == 1
    assert u[0].len_ms == pytest.approx(500 / 3)
    assert kinds(r) == []


def test_three_corcheas_with_no_number_against_two_the_columns_win():
    """The L corchea is not after the U one before it (both at 250 ms): it goes halfway to the next end (500 ms),
    and the conflict is listed; the order of the columns is kept."""
    r = second_pass([ann("""
        U: C5:8 up b1 L: C3:8 dn b2
        U: D5:8 up b1
        L: D3:8 dn b2
        U: E5:8 up b1
        bar
    """)])
    assert column_ms(r) == [0, 250, 375, 500]
    conflicts = [p for p in r.problems if p.kind == "time-conflict"]
    assert [(p.ann, p.line) for p in conflicts] == [(0, 5)]
    assert r.sheet.bar_lines == [
        (19, "normal")
    ]  # the compás ends at the latest end of its units: 500 + 250 ms


def test_notas_de_adorno_take_no_time():
    r = second_pass([ann("""
        U: C5:4
        U: E5:16 up b1 gr/
        U: F5:16 up b1 gr/
        U: G5:4
        bar
    """)])
    assert column_ms(r) == [0, 380, 440, 500]
    graces = [r.note_of[(0, i, "U", 0, 0)] for i in (1, 2)]
    assert [(g.grace, g.gslot, g.beam, g.grace_after, g.len_ms) for g in graces] == [
        ("acc", 0, 1, False, 60)  # their grupo b1 is kept (review 3 of 08)
    ] * 2
    assert kinds(r) == []
    assert r.sheet.bar_lines == [(25, "normal")]


def test_notas_de_adorno_share_a_short_gap():
    """Three notas de adorno need 180 ms; the gap between the two semicorcheas is 125 ms: they share it in 4."""
    r = second_pass([ann("""
        U: C5:16 up b1
        U: D5:16 up b1
        U: E5:32 gr
        U: F5:32 gr
        U: A5:32 gr
        U: G5:16 up b1
        bar
    """)])
    assert column_ms(r) == [0, 125, 156.25, 187.5, 218.75, 250]
    assert r.note_of[(0, 2, "U", 0, 0)].len_ms == 31.25


def test_a_nota_de_adorno_at_the_start_moves_everything_by_whole_columns():
    r = second_pass([ann("""
        U: D5:8 gr
        U: C5:4
        bar
    """)])
    assert column_ms(r) == [20, 80]
    assert [n.frame for n in r.sheet.notes] == [1, 2]  # 20 ms is half a column: halves up
    assert r.sheet.bar_lines == [(15, "normal")]  # 580 ms = 14.5 columns


def test_two_voices_in_one_pentagrama():
    r = second_pass([ann("""
        U: C5:2 up E4:8 dn b1
        U: F4:8 dn b1
        U: G4:8 dn b1
        U: A4:8 dn b1
        U: D5:2 up B4:2 dn
        bar
    """)])
    assert column_ms(r) == [0, 250, 500, 750, 1000]
    assert r.note_of[(0, 4, "U", 1, 0)].on_ms == 1000
    assert r.sheet.bar_lines == [(50, "normal")]
    assert kinds(r) == []


def test_a_voice_that_takes_turns_with_another_stem_side():
    """A bass note with its stem up and chords with their stems down in one pentagrama: the chord after the bass
    starts where the bass ends (its note before with the same stem side ends too early)."""
    r = second_pass([ann("""
        U: C5:2 L: C3:8 up
        L: E3,G3:8 dn
        L: C3:8 up
        L: E3,G3:8 dn
        bar
    """)])
    assert column_ms(r) == [0, 250, 500, 750]
    assert kinds(r) == []


def test_a_column_with_no_note_before_it_after_the_column_before():
    """The L enters after a silencio, then the U comes back after a silencio: each is put where the next note that
    sounds ends (a guess, listed as such)."""
    r = second_pass([ann("""
        U: C5:4
        L: C3:4
        U: D5:4
        bar
    """)])
    assert column_ms(r) == [0, 500, 1000]
    assert [(p.kind, p.level, p.line) for p in r.problems] == [
        ("time-guess", "info", 4),
        ("time-guess", "info", 5),
    ]


def test_compases_follow_each_other_and_their_columns_keep_the_order():
    r = second_pass([ann("""
        U: C5:2
        bar
        U: D5:8 up b1 L: D3:4
        U: E5:8 up b1
        bar
    """)])
    assert column_ms(r) == [0, 1000, 1250]
    assert r.sheet.bar_lines == [(25, "normal"), (38, "normal")]  # 1500 ms = 37.5 columns


def test_second_voice_on_its_own_line_starts_with_the_column_before():
    """A second voice of a pentagrama that follows a line of its pentagrama and starts when its own voice's last note
    ended (the column before's time) is put a little after that column, not where the column before ends: the
    grupo after it needs no conflict (the Schubert crop that gave `time-conflict` and `beam group broken`)."""
    r = second_pass(
        [
            ann(
                """
                U: #C5:2 up
                U: D5:8. dn b1
                U: B4:4 up
                U: #C5:16 dn b1
                """
            )
        ]
    )
    assert "time-conflict" not in kinds(r) and "time-guess" not in kinds(r)
    ms = column_ms(r)
    assert ms[1] == 1000 and 1000 < ms[2] < 1040 and ms[3] == 1375
    assert not [p for p in r.problems if p.kind == "check"]
