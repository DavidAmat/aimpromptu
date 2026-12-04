"""The frames engine, review 3 of the OCR dataset (implementation 08, Phase 3, group ``r3-adorno-dos-manos``).

The user: a grupo of notas de adorno that starts in the mano izquierda and goes on in the mano derecha (Debussy: fusas
de adorno joined by one beam, before the main notes) is drawn in that order, left hand first, then right hand, all
small, one grupo, then the main notes; never with the left-hand notes moved next to another grupo of their hand.
"""

from __future__ import annotations

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as sheet_frames

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"

# the left hand's fusas de adorno go on in the right hand, then the right hand's grupo; the left hand plays later
ACROSS = PRINTED + (
    "f0       L: F3:32 grace up b1\nf1       L: A3:32 grace up b1\nf2       R: F4:32 grace dn b1\n"
    "f3       R: A4:32 grace dn b1\nf5       R: G5:16 dn b2\nf7       R: E5:16 dn b2\n"
    "f9       L: F4:16 up b3\nf11      L: C4:16 up b3\n"
)


def drawing(t: str, width: float = 80.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def grace_heads(sysm, staff: int) -> list[float]:
    return sorted(
        p.data[1]
        for p in sysm.prims
        if p.kind == "g" and p.staff == staff and p.data[0].startswith("notehead") and p.cls.split()[:1] == ["grace"]
    )


def main_heads(sysm, staff: int) -> list[float]:
    return sorted(
        p.data[1]
        for p in sysm.prims
        if p.kind == "g" and p.staff == staff and p.data[0].startswith("notehead") and p.cls.split()[:1] != ["grace"]
    )


def test_left_hand_grace_notes_first_then_right_hand_then_the_main_notes():
    _, sysm = drawing(ACROSS)
    left, right = grace_heads(sysm, 2), grace_heads(sysm, 1)
    assert len(left) == 2 and len(right) == 2
    assert max(left) < min(right)  # the left hand first
    assert max(right) < min(main_heads(sysm, 1))  # then the right hand, then the first main note
    assert max(right) < min(main_heads(sysm, 2))  # not next to the left hand's own grupo


def test_one_beam_between_the_staves_joins_the_grace_notes_of_both_hands():
    _, sysm = drawing(ACROSS)
    left, right = grace_heads(sysm, 2), grace_heads(sysm, 1)
    beams = [p for p in sysm.prims if p.kind == "p" and p.staff == 0]
    assert beams
    xs = [x for p in beams for x, _ in p.data]
    assert min(xs) < min(left) + 1.0 and max(xs) > max(right)  # from the first left-hand stem to the last right-hand
    ys = [y for p in beams for _, y in p.data]
    assert 4.0 < min(ys) and max(ys) < 4.0 + sysm.gap  # between the staves (system y)
    stems = [p for p in sysm.prims if p.kind == "l" and p.staff == 0 and abs(p.data[0] - p.data[2]) < 1e-6]
    assert len([s for s in stems if min(left) - 0.5 < s.data[0] < max(right) + 1.0]) == 4


def test_grace_notes_across_the_hands_are_no_problem_of_the_sheet():
    # Debussy p0359: the right hand has only notas de adorno, their note is the left hand's
    t = PRINTED.replace("R=treble", "R=bass") + (
        "f0       R: E3:32 grace dn b1\nf1       R: A2:32 grace dn b1\nf2       L: A2:32 grace up b1\n"
        "f4       L: D2:8 up\n"
    )
    assert not sheet_frames.check(f1.read(t))
    _, sysm = drawing(t)
    assert len(grace_heads(sysm, 1)) == 2 and len(grace_heads(sysm, 2)) == 1
    assert max(grace_heads(sysm, 1)) < min(grace_heads(sysm, 2)) < min(main_heads(sysm, 2))


def test_a_clef_change_inside_the_grace_notes_stands_between_them():
    t = PRINTED.replace("R=treble", "R=bass") + (
        "f0       L: E2:32 grace up b1\nf1       R: B2:32 grace dn b1\n"
        "f2       L: clef=treble E4:32 grace up b1\nf3       L: G4:32 grace up b1\n"
        "f5       R: D3:4 up L: E4,G4:1\n"
    )
    _, sysm = drawing(t)
    clefs = [p for p in sysm.prims if p.kind == "g" and p.staff == 2 and p.data[0] == "gClefChange"]
    assert len(clefs) == 1
    x = clefs[0].data[1]
    left = grace_heads(sysm, 2)
    assert left[0] < x < left[1]  # after the grace note in the bass clef, before those in the treble clef
    header = [p for p in sysm.prims if p.kind == "g" and p.staff == 2 and p.data[0] in ("fClef", "gClef")]
    assert [p.data[0] for p in header] == ["fClef"]  # the line starts in the clef of the first grace note


def test_grace_notes_of_both_hands_at_once_stay_with_each_hand():
    # Chopin: a grupo of notas de adorno in octaves, both hands in each column: each hand before its own note
    t = PRINTED + (
        "f0       R: E4:16 grace up b1 L: E3:16 grace up b1\nf1       R: F4:16 grace up b1 L: F3:16 grace up b1\n"
        "f3       R: G4:4 up L: G3:4 dn\n"
    )
    _, sysm = drawing(t)
    assert grace_heads(sysm, 1) == grace_heads(sysm, 2)
    assert not [p for p in sysm.prims if p.kind == "p" and p.staff == 0]  # no beam between the staves


def test_an_audio_sheet_draws_its_grace_notes_as_before():
    lay, _ = drawing(ACROSS.replace(" printed=1", ""))
    assert not any(c.grace_cross for col in lay.columns for c in col.chords)
