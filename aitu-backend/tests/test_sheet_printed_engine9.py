"""The frames engine on a sheet read as printed with three pentagramas of one size (implementation 08, Phase 3, review 2,
the user's decision: "3 líneas de pentagramas: lo vamos a permitir y vamos a permitir intersecciones cruzadas").

A pentagrama extra below the hands' and not small (``extra X=below``) is a third pentagrama of the piano: it is drawn
at the hands' size over every line, with its clef and armadura in the header, its key and clef changes and its
octava lines, the bar lines, the brace and the line that joins the staves reach it, and its beam groups may join the
hands' (groups across two or three staves, read from the print). A small or an other-placed extra keeps its own
stretches and beam groups (``test_sheet_printed_engine3``).
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\n"

BODY = (
    # b1: the three staves, stems as printed (the upper staff's down, the others up)
    "f0       R: E5:16 b1 dn\n"
    "f3       L: G4:16 b1 up\n"
    "f6       X: C3:16 b1 up\n"
    "f9       R: D5:16 b1 dn\n"
    # b2: the two lower staves, every stem up (the beam above the middle staff's heads)
    "f12      R: C5:4  L: C4:8 b2 up\n"
    "f18      X: G2:8 b2 up\n"
    # b3: the two lower staves, the middle one's stem down and the lower one's up
    "f24 bar\n"
    "f24      R: C5:4  L: E4:8 b3 dn\n"
    "f30      X: E3:8 b3 up\n"
    "f36 bar=repeat-end\n"
    "f36      R: C5:4  L: C4:4  X: C2:4 8vb\n"
    "f48 key=1b\n"
    "f48      R: F5:4  L: F4:4  X: clef=treble F4:4\n"
    "f60 bar=final\n"
)


def text(extra: str = "below", clefs: str = "R=treble L=treble X=bass") -> str:
    return HEAD + f"key=0 clefs: {clefs}\nextra X={extra}\n" + BODY


def drawing(t: str, width: float = 70.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay)


def staff_prims(sysm, staff: int, kind: str | None = None) -> list:
    return [p for p in sysm.prims if p.staff == staff and (kind is None or p.kind == kind)]


def staff_lines(sysm, staff: int) -> list:
    return [
        p
        for p in staff_prims(sysm, staff, "l")
        if p.cls == "" and p.data[1] == p.data[3] and p.data[2] - p.data[0] > 3
    ]


def group_prims(sysm, kind: str, cls: str) -> list:
    return [p for p in sysm.prims if p.staff == 0 and p.kind == kind and cls in p.cls.split()]


# ------------------------------------------------------------------ which sheets have one


@pytest.mark.parametrize(
    "extra, printed, third",
    [
        ("below", True, True),
        ("below,small", True, False),
        ("above", True, False),
        ("between", True, False),
        ("below", False, False),
    ],
)
def test_a_third_pentagrama_is_a_printed_extra_below_at_the_hands_size(extra, printed, third):
    t = text(extra)
    if not printed:
        t = t.replace(" printed=1", "")
    assert engine._third(f1.read(t)) is third


# ------------------------------------------------------------------ the staff


def test_it_is_drawn_at_the_hands_size_over_the_whole_line():
    lay, eng = drawing(text())
    assert lay.stretches is None and lay.extra_beams == {}
    (sysm,) = eng.systems
    assert sysm.extra_space == 1.0
    # under the lower staff, as far from it as the hands' staves are apart at least
    assert sysm.extra_top >= sysm.bass_top + 4 + engine.Options().min_staff_gap - 1e-9
    lines = staff_lines(sysm, 3)
    assert len(lines) == 5
    assert all(p.data[0] == 0.0 and p.data[4] == pytest.approx(layout.STAFF_LINE_W) for p in lines)
    assert {p.data[2] for p in lines} == {p.data[2] for p in staff_lines(sysm, 1)}
    # its clef in the header, where the hands' clefs are, at the hands' size; its notes at the hands' size too
    clefs = {p.staff: p for p in sysm.prims if p.kind == "g" and p.data[0] in ("gClef", "fClef")}
    assert clefs[3].data[0] == "fClef" and clefs[3].data[1] == clefs[1].data[1] and clefs[3].data[3] == 1.0
    heads = [p for p in staff_prims(sysm, 3, "g") if p.cls.startswith("nh")]
    assert heads and {p.data[3] for p in heads} == {1.0}
    # the drawing holds it
    assert sysm.ymax >= sysm.extra_top + 4
    row = engine.render_frames(text(), engine.Options(width=70.0)).systems[0]
    assert row["extra_bottom"] - row["extra_top"] == pytest.approx(4.0, abs=1e-3)


def test_bar_lines_brace_and_the_start_line_reach_it():
    _, eng = drawing(text())
    (sysm,) = eng.systems
    bottom = sysm.extra_top + 4
    bars = group_prims(sysm, "l", "bar-line")
    assert bars and all(p.data[1] == 0.0 and p.data[3] == pytest.approx(bottom) for p in bars)
    start = [p for p in sysm.prims if p.staff == 0 and p.kind == "l" and p.data[0] == layout.BAR_W / 2]
    assert len(start) == 1 and start[0].data[1] == 0.0 and start[0].data[3] == pytest.approx(bottom)
    brace = [p for p in sysm.prims if p.staff == 0 and p.kind == "z"]
    ys = [v for p in brace for seg in p.data[0] for v in seg[2::2]]
    assert max(ys) == pytest.approx(bottom - layout.STEM_W, abs=1e-6)
    # the dots of the repetition in the two middle spaces of each of the three staves
    dots = sorted(round(p.data[1], 6) for p in sysm.prims if p.kind == "e" and p.cls == "bar-line")
    tops = (0.0, sysm.bass_top, sysm.extra_top)
    assert dots == sorted(round(t + y, 6) for t in tops for y in (1.5, 2.5))


def test_its_key_change_clef_change_and_octava_line():
    lay, eng = drawing(text())
    (sysm,) = eng.systems
    flats = [p for p in sysm.prims if p.kind == "g" and p.data[0] == "accidentalFlat"]
    assert {p.staff for p in flats} == {1, 2, 3}  # the armadura change on each staff
    assert [p.data[0] for p in staff_prims(sysm, 3, "g") if p.data[0].endswith("ClefChange")] == ["gClefChange"]
    octava = [p for p in staff_prims(sysm, 3) if p.cls == "ottava"]
    assert octava  # the 8vb line under it


# ------------------------------------------------------------------ the beam groups


def test_beam_groups_join_the_three_staves():
    lay, eng = drawing(text())
    staves = {bid: sorted({c.staff for c in members}) for bid, members in lay.beams.items()}
    assert staves == {1: [1, 2, 3], 2: [2, 3], 3: [2, 3]}
    assert all(c.cross for members in lay.beams.values() for c in members)
    # the stems as printed
    assert [c.stem for c in lay.beams[1]] == [-1, 1, 1, -1]
    assert [c.stem for c in lay.beams[2]] == [1, 1] and [c.stem for c in lay.beams[3]] == [-1, 1]
    (sysm,) = eng.systems
    beams = group_prims(sysm, "p", "beam")
    assert len(beams) >= 3


def test_each_stem_reaches_from_its_head_to_the_beam():
    lay, eng = drawing(text())
    (sysm,) = eng.systems
    tops = {1: 0.0, 2: sysm.bass_top, 3: sysm.extra_top}
    # the stems of the groups across the staves: plain lines in system y (staff 0), not the start line
    stems = [p for p in sysm.prims if p.staff == 0 and p.kind == "l" and p.cls == "" and p.data[0] != layout.BAR_W / 2]
    for members in lay.beams.values():
        for c in members:
            head = layout.y_of(c.heads[0].pos) + tops[c.staff]  # system y of its head
            mine = [p for p in stems if abs(p.data[1] - head) < 0.6 and p.data[3] == pytest.approx(c.stem_end, abs=0.2)]
            assert len(mine) == 1, (c.staff, c.time)


def test_a_group_of_the_two_lower_staves_with_its_stems_up_has_its_beam_over_the_middle_staff():
    """Placed in the y of its upper staff (the middle one), not pulled to the middle line of the top staff."""
    lay, eng = drawing(text())
    (sysm,) = eng.systems
    up = lay.beams[2]
    beam_y = up[0].stem_end
    assert sysm.bass_top - 4 < beam_y < sysm.extra_top
    # above the middle staff's head, which is under the top staff
    head = layout.y_of(up[0].heads[0].pos) + sysm.bass_top
    assert beam_y < head - 2.5


def test_a_mixed_group_of_the_two_lower_staves_has_its_beam_between_them():
    lay, eng = drawing(text())
    (sysm,) = eng.systems
    for c in lay.beams[3]:
        assert sysm.bass_top < c.stem_end < sysm.extra_top + 4


# ------------------------------------------------------------------ others keep their drawing


def test_a_small_extra_below_keeps_its_own_stretches_and_groups():
    t = HEAD + "key=0 clefs: R=treble L=treble X=bass\nextra X=below,small\n" + (
        "f0       R: E5:8 b1  L: C4:8 b2  X: C3:8 b3\n"
        "f6       R: D5:8 b1  L: D4:8 b2  X: D3:8 b3\n"
        "f12 bar=final\n"
    )
    lay, eng = drawing(t)
    assert sorted(lay.extra_beams) == [3] and sorted(lay.beams) == [1, 2]
    assert eng.systems[0].extra_space == engine.EXTRA_SMALL
