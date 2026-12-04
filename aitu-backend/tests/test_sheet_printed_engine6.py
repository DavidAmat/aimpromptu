"""The frames engine, step E6 (implementation 08, Phase 5): three faults of the drawing of a printed sheet.

1. A beam group that joins notes of the two pentagramas with every stem on one side stands outside both staves: below
   its lowest head (stems down) or above its highest (stems up), with stems of the usual least length, and the staves
   keep their usual space (no room is made between them for it).
2. The room of a column of a printed sheet is what is printed in it (heads, signs, dots, a compact room by figure for
   the notes of a beam group), not the time to the next column: the notes of a beam group are equally spaced, a
   small group gives a small drawing, and the hands are aligned only in the columns the annotation makes (one frame).
3. A second voice on its own column right after a column of its hand stands right after that column's head and dot,
   and its notes do not break the beam group of the other voice (``frames.check``).
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as rules

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"


def drawing(t: str, width: float = 80.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def heads(sysm, staff: int) -> list[tuple[float, float]]:
    """(left x, y) of each notehead of a staff, left to right."""
    return sorted(
        (p.data[1], p.data[2])
        for p in sysm.prims
        if p.kind == "g" and p.staff == staff and p.data[0].startswith("notehead") and p.cls.split()[0] == "nh"
    )


def system_ys(sysm, staff: int) -> list[float]:
    off = 4 + sysm.gap if staff == 2 else 0.0
    return [y + off for _, y in heads(sysm, staff)]


def stems(sysm) -> list[tuple[float, float, float]]:
    """The stems of a system of beam groups: (x, start y, end y) of the vertical lines of the system (staff 0)."""
    return sorted(
        (p.data[0], p.data[1], p.data[3])
        for p in sysm.prims
        if p.staff == 0 and p.kind == "l" and p.data[0] == p.data[2] and p.cls == ""
    )


def beam_ys(sysm) -> list[float]:
    return [y for p in sysm.prims if p.staff == 0 and p.kind == "p" and p.cls == "beam" for _, y in p.data]


# ------------------------------------------------------------------ 1. a group across the staves, every stem on one side


def test_cross_group_stems_down_is_below_its_lowest_head():
    lay, sysm = drawing(PRINTED + (
        "f0       R: F5:16 b1=0/2 dn\nf3       R: E5:16 b1=2/2 dn\n"
        "f6       L: C3:16 b1=2/2 dn\nf9       L: E3:16 b1=2/0 dn\nf12      R: C5:4  L: C3:4\n"
    ))
    assert all(c.cross for c in lay.beams[1])
    lowest = max(system_ys(sysm, 1) + system_ys(sysm, 2)[:2])  # the heads of the group
    ys = beam_ys(sysm)
    assert min(ys) > lowest  # every line under every head
    st = [t for t in stems(sysm) if t[0] > 1][:4]  # (the bar line at the start is a line too)
    assert all(end > start for _, start, end in st)  # all the stems go down
    # the stems of the lower staff have the usual least length (2.5 staff spaces) from their head to the first line
    for (_, start, end), y in zip(st[2:], system_ys(sysm, 2)[:2]):
        assert end - y >= 2.5
    # the stem of the upper staff's note is long: it goes down through the space between the staves
    assert st[0][2] - st[0][1] > 8
    assert sysm.gap == pytest.approx(6.0)  # the usual space, no room made for the beam


def test_cross_group_stems_up_is_above_its_highest_head():
    lay, sysm = drawing(PRINTED + (
        "f0       R: F5:16 b1=0/2 up\nf3       R: E5:16 b1=2/2 up\n"
        "f6       L: C3:16 b1=2/2 up\nf9       L: E3:16 b1=2/0 up\nf12      R: C5:4  L: C3:4\n"
    ))
    assert all(c.cross for c in lay.beams[1])
    highest = min(system_ys(sysm, 1)[:2] + system_ys(sysm, 2)[:2])
    assert max(beam_ys(sysm)) < highest
    st = [t for t in stems(sysm) if t[0] > 1][:4]  # (the bar line at the start is a line too)
    assert all(end < start for _, start, end in st)
    for (_, start, end), y in zip(st[:2], system_ys(sysm, 1)[:2]):
        assert y - end >= 2.5
    # a stem of the lower staff is long: it rises through the space between the staves to the beam
    assert st[3][1] - st[3][2] > 8


def test_cross_group_between_the_staves_is_as_before():
    """Right hand down and left hand up: the beam between the staves, and the space it needs."""
    lay, sysm = drawing(PRINTED + (
        "f0       R: C5:16 b1=0/2 dn\nf3       R: E5:16 b1=2/2 dn\n"
        "f6       L: C3:16 b1=2/2 up\nf9       L: E3:16 b1=2/0 up\nf12      R: C6:4  L: C3:4\n"
    ))
    st = [t for t in stems(sysm) if t[0] > 1][:4]
    assert [end > start for _, start, end in st] == [True, True, False, False]  # the right hand down, the left up
    for (_, _, end), y in zip(st[:2], system_ys(sysm, 1)[:2]):
        assert end - y >= 2.5  # the lines under the right hand's heads
    for (_, _, end), y in zip(st[2:], system_ys(sysm, 2)[:2]):
        assert y - end >= 2.5  # and over the left hand's
    assert max(beam_ys(sysm)) < min(system_ys(sysm, 2)[:2])


# ------------------------------------------------------------------ 2. the room of a column is what is printed in it


def test_notes_of_a_group_are_equally_spaced_with_the_other_hand_between_them():
    """Four semicorcheas of the right hand; a note of the left hand starts between the second and the third (time),
    in a column of its own."""
    lay, sysm = drawing(PRINTED + (
        "f0       R: C5:16 b1=0/2 dn  L: C3:8 b2=0/1 dn\nf3       R: D5:16 b1=2/2 dn\n"
        "f5       L: D3:8 b2=1/0 dn\nf6       R: E5:16 b1=2/2 dn\nf9       R: F5:16 b1=2/0 dn\n"
        "f12      R: C5:4  L: C3:4\n"
    ))
    xs = [x for x, _ in heads(sysm, 1)][:4]
    steps = [round(b - a, 3) for a, b in zip(xs, xs[1:])]
    assert steps == [pytest.approx(engine.BEAMED_ROOM[16], abs=0.01)] * 3
    # the hands are aligned in the column the annotation makes (one frame): the heads of frame 0 stand at one x
    assert heads(sysm, 1)[0][0] == pytest.approx(heads(sysm, 2)[0][0])


def test_the_room_does_not_depend_on_the_time_between_columns():
    near = "".join(f"f{3 * i}       R: {p}:16 b1 dn\n" for i, p in enumerate(["C5", "D5", "E5", "F5"]))
    far = "".join(f"f{12 * i}      R: {p}:16 b1 dn\n" for i, p in enumerate(["C5", "D5", "E5", "F5"]))
    a, _ = drawing(PRINTED + near + "f40      R: C5:4\n")
    b, _ = drawing(PRINTED + far + "f80      R: C5:4\n")
    assert [round(g, 3) for g in a.nat[:3]] == [round(g, 3) for g in b.nat[:3]]
    assert a.nat[0] == pytest.approx(engine.BEAMED_ROOM[16])


def test_a_small_group_gives_a_small_drawing_and_figures_have_their_room():
    def width(fig: int, frames: int) -> float:
        text = "".join(f"f{frames * i}       R: C5:{fig} b1 dn\n" for i in range(4)) + f"f{frames * 5}  R: C5:4\n"
        lay, _ = drawing(PRINTED + text)
        return lay.nat[0]

    # compact for corcheas and shorter, whatever the time between the notes
    assert width(8, 6) == pytest.approx(engine.BEAMED_ROOM[8])
    assert width(16, 3) == pytest.approx(engine.BEAMED_ROOM[16])
    assert width(32, 2) == pytest.approx(engine.BEAMED_ROOM[32])
    assert engine.BEAMED_ROOM[8] > engine.BEAMED_ROOM[16] > engine.BEAMED_ROOM[32]
    # a negra of no group keeps the room of its length
    lay, _ = drawing(PRINTED + "f0       R: C5:4\nf13      R: D5:4\nf26      R: E5:2\nf60      R: F5:4\n")
    assert lay.nat[0] < lay.nat[2]


def test_a_sign_or_a_dot_gets_more_room_in_a_group():
    lay, sysm = drawing(PRINTED + (
        "f0       R: C5:8. b1=0/1 dn\nf9       R: D5:16 b1=2/0 dn\nf12      R: C5:4\n"
    ))
    assert lay.nat[0] >= engine.BEAMED_ROOM[8] + engine.BEAMED_DOT - 1e-9


def test_columns_of_one_frame_share_an_x_and_other_sheets_keep_their_time():
    lay, sysm = drawing(PRINTED + "f0       R: C5:8 b1 dn  L: C3:4 up\nf6       R: D5:8 b1 dn\nf12      R: E5:4  L: C3:4\n")
    assert heads(sysm, 1)[0][0] == pytest.approx(heads(sysm, 2)[0][0])
    # a sheet that is not printed: the gaps are by time, as before
    plain = engine.plan(f1.read(PRINTED.replace(" printed=1", "") + "f0       R: C5:16 b1 dn\nf3       R: D5:16 b1 dn\nf30      R: E5:4\n"))
    assert plain.nat[1] > 2 * plain.nat[0]


# ------------------------------------------------------------------ 3. a second voice next to its column

VOICE = (
    "f0       R: D5:8. b1=0/1 dn\nf1       R: B4:4 up\nf9       R: C5:16 b1=2/0 dn\nf24      R: E5:4\n"
)


def test_second_voice_stands_right_after_the_head_and_dot_of_its_column():
    lay, sysm = drawing(PRINTED + VOICE)
    # the room after the first column is what the glyphs need, no more: the head, its dot, the clearance
    assert lay.nat[0] == pytest.approx(lay.mins[0])
    col, nxt = lay.columns[0], lay.columns[1]
    assert lay.mins[0] == pytest.approx(col.rights[1] + nxt.lefts[1] + 0.3, abs=1e-6)
    xs = [x for x, _ in heads(sysm, 1)]
    assert xs[1] - xs[0] < 3.0  # next to the first head (a dotted head is about 1.2 wide, its dot 0.5 more)
    # and the column after the second voice has the room of the group: the first note's width, from its own column
    assert lay.nat[1] + lay.nat[0] >= engine.BEAMED_ROOM[8] + engine.BEAMED_DOT - 1e-9


def test_a_second_voice_between_the_notes_of_a_group_does_not_break_it():
    sheet = f1.read(PRINTED + VOICE)
    assert not [p for p in rules.check(sheet) if "broken by" in p]
    # a note of the group's own side there does
    broken = f1.read(PRINTED + VOICE.replace("B4:4 up", "B4:4 dn"))
    assert [p for p in rules.check(broken) if "broken by" in p]
