"""The frames engine, review 2 of the OCR dataset (implementation 08, Phase 3): the geometry of a printed sheet like
the print.

1. Grace notes: a white step after the note before them, then the grace notes almost touching their note, in the
   order grace note (with its own small sign), sign of the note, note; small notes at ``PRINT_CUE``; stems down when
   the print has them down.
2. The width of a grupo: the notes of a grupo are one step of their figure apart, also when the grupo goes from one
   hand to the other; a stem up and the stem down of the next column stand apart.
3. Grace notes after a note, written on the line of a column of the other hand, stand on that column's x.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"


def drawing(t: str, width: float = 80.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def glyphs(sysm, staff: int, prefix: str, cls: str | None = None) -> list:
    return sorted(
        (
            p
            for p in sysm.prims
            if p.kind == "g" and p.staff == staff and p.data[0].startswith(prefix)
            and (cls is None or p.cls.split()[:1] == [cls])
        ),
        key=lambda p: p.data[1],
    )


# ------------------------------------------------------------------ 1. grace notes


GRACE = PRINTED + (
    "f0       R: C5:8 b1=0/1 up\nf6       R: D5:8 b1=1/0 up\n"
    "f11      R: F#4:8 grace\nf12      R: A#4:4 up\nf24      R: C5:4 up\n"
)


def test_a_grace_note_stands_close_to_its_note_after_a_white_step():
    _, sysm = drawing(GRACE)
    (grace,) = glyphs(sysm, 1, "notehead", "grace")
    mains = glyphs(sysm, 1, "notehead", "nh")
    before = max((h for h in mains if h.data[1] < grace.data[1]), key=lambda h: h.data[1])
    main = min((h for h in mains if h.data[1] > grace.data[1]), key=lambda h: h.data[1])
    signs = glyphs(sysm, 1, "accidental")
    assert len(signs) == 2
    small, big = signs
    # left to right: the grace note's sign, the grace note, the sign of the note, the note
    assert small.data[1] < grace.data[1] < big.data[1] < main.data[1]
    # the sign of a grace note is small, the note's is not
    assert small.data[3] == pytest.approx(engine.PRINT_CUE)
    assert len(big.data) < 4 or big.data[3] in (None, 1.0)
    # almost touching: from the grace note's head to the note's sign, only its flag and a small gap
    flag = layout.box("flag8thUp").width * engine.PRINT_CUE
    room = big.data[1] - (grace.data[1] + layout.HEAD_W * engine.PRINT_CUE)
    assert room <= flag + layout.PRINT_GRACE_GAP + 0.05
    # a white step between the note before and the grace notes, wider than the room between them and their note
    white = small.data[1] - (before.data[1] + layout.HEAD_W)
    assert white >= engine.GRACE_WHITE - 0.05
    assert white > room


def test_a_grace_note_keeps_the_room_of_the_note_before_it():
    plain = GRACE.replace("f11      R: F#4:8 grace\n", "")
    lay_g, _ = drawing(GRACE)
    lay_p, _ = drawing(plain)
    # the corchea before keeps its room, the grace notes take theirs on top of it
    assert lay_g.nat[1] > lay_p.nat[1] + 1.0


def test_small_notes_of_a_printed_sheet_are_smaller():
    _, sysm = drawing(GRACE)
    (grace,) = glyphs(sysm, 1, "notehead", "grace")
    assert grace.data[3] == pytest.approx(engine.PRINT_CUE)
    assert engine.PRINT_CUE < layout.GRACE_SCALE  # an audio sheet keeps the style's size
    assert layout.GRACE_SCALE == pytest.approx(0.75)  # restored after the drawing


def test_grace_notes_with_stems_down_have_their_beam_below():
    _, sysm = drawing(PRINTED + "f0       R: D5:32 grace dn\nf1       R: E5:32 grace dn\nf3       R: C5:4 up\n")
    heads = glyphs(sysm, 1, "notehead", "grace")
    beams = [y for p in sysm.prims if p.kind == "p" and p.staff == 1 for _, y in p.data]
    assert len(heads) == 2 and beams
    assert min(beams) > max(h.data[2] for h in heads)  # under the heads


# ------------------------------------------------------------------ 2. the width of a grupo


def steps(sysm, staff: int | None = None) -> list[float]:
    xs = sorted(
        h.data[1] for s in ((staff,) if staff else (1, 2)) for h in glyphs(sysm, s, "notehead", "nh")
    )
    return [b - a for a, b in zip(xs, xs[1:])]


def test_a_grupo_of_semicorcheas_is_one_compact_step_per_note():
    _, sysm = drawing(PRINTED + (
        "f0       R: C5:16 b1=0/2 up\nf3       R: D5:16 b1=2/2 up\nf6       R: E5:16 b1=2/2 up\n"
        "f9       R: F5:16 b1=2/0 up\nf12      R: G5:4 up\n"
    ))
    st = steps(sysm, 1)
    assert st[:3] == pytest.approx([engine.BEAMED_ROOM[16]] * 3, abs=0.01)


def test_a_grupo_across_the_hands_keeps_its_step_and_two_stems():
    lay, sysm = drawing(PRINTED + (
        "f0       L: C3:16 b1=0/2 up\nf3       R: D5:16 b1=2/2 dn\nf6       L: E3:16 b1=2/2 up\n"
        "f9       R: F5:16 b1=2/0 dn\nf12      R: G5:4  L: C3:4\n"
    ))
    xs = [col.x for col in lay.columns]
    st = [b - a for a, b in zip(xs, xs[1:])][:3]
    assert min(st) >= engine.BEAMED_ROOM[16] - 0.01  # not the least room of two hands that do not meet
    # the stem up of a column (L) and the stem down of the next one (R) stand apart (not one chord across the staves)
    assert min(st[0], st[2]) - layout.HEAD_W >= engine.FACING_STEMS - 0.01


# ------------------------------------------------------------------ 3. grace notes after a note


def test_grace_notes_after_a_note_on_a_column_of_the_other_hand_stand_on_it():
    lay, sysm = drawing(PRINTED + (
        "f0       R: A5:2 up  L: C3:4\n"
        "f12      R: G#5:16 grace after  L: C3:4\n"
        "f13      R: A5:16 grace after\n"
    ))
    graces = glyphs(sysm, 1, "notehead", "grace")
    other = glyphs(sysm, 2, "notehead", "nh")
    assert len(graces) == 2 and len(other) == 2
    assert graces[0].data[1] == pytest.approx(other[1].data[1], abs=0.05)
