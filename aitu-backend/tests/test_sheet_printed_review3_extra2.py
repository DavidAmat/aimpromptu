"""The second pentagrama extra of a printed sheet (review 3 of implementation 08, the user on Brahms works 1 p0174:
"el último pentagrama, el cuarto, que es el segundo adicional, no lo estás poniendo. Renderízalo").

A línea of four pentagramas: the hands' and an ossia of two small pentagramas (``extra X=below,small`` and
``extra Y=below,small``, notes ``Y:``, ``staff=4``). The second one is drawn apart, as the first one is: next to it
when both stand on one side (an ossia of two pentagramas: the same stretches, bar lines through both, a start line
and a brace), else on its own side. A sheet with no ``Y`` draws as before (the audio sheets are checked byte for byte
by the review's audio check).
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave.svg import to_svg
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as frames_mod

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\n"

BODY = (
    "f0       R: C5:4  L: C3:4  X: C5:4  Y: C3:4\n"
    "f12      R: D5:8 b1 dn  L: B2:4  X: D5:8 b2 dn  Y: B2:8 b3 up\n"
    "f18      R: E5:8 b1 dn  X: E5:8 b2 dn  Y: G2:8 b3 up\n"
    "f24 bar\n"
    "f24      R: F5:2  L: A2:2\n"
    "f48 bar=final\n"
)


def text(x: str = "below,small", y: str = "below,small", clefs: str = "R=treble L=bass X=treble Y=bass") -> str:
    return HEAD + f"key=0 clefs: {clefs}\nextra X={x}\nextra Y={y}\n" + BODY


def drawing(t: str, width: float = 60.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay)


def heads(sysm, staff: int) -> list:
    return [p for p in sysm.prims if p.staff == staff and p.kind == "g" and p.data[0].startswith("notehead")]


def test_f1_reads_and_writes_the_second_pentagrama_extra():
    sheet = f1.read(text())
    assert sheet.extra_staff2 is not None and sheet.extra_staff2.small and sheet.extra_staff2.place == "below"
    assert sheet.clefs[4] == "F4"
    assert sorted({n.staff for n in sheet.notes}) == [1, 2, 3, 4]
    back = f1.write(sheet, mode="frames")
    assert "extra Y=below,small" in back and " Y=bass" in back
    assert f1.write(f1.read(back), mode="frames") == back  # beam numbers are renumbered in the text order


def test_the_check_accepts_staff_4_only_with_a_second_pentagrama_extra():
    sheet = f1.read(text())
    assert frames_mod.check(sheet) == []
    sheet.extra_staff2 = None
    assert any("second pentagrama extra" in p for p in frames_mod.check(sheet))


def test_an_ossia_of_two_pentagramas_draws_both_under_the_hands():
    lay, eng = drawing(text())
    sysm = eng.systems[0]
    assert sysm.extra_top is not None and sysm.extra2_top is not None
    bass_bottom = sysm.bass_top + 4
    # X under the hands, Y under X, both at the small size
    assert bass_bottom < sysm.extra_top < sysm.extra_top + 4 * 0.7 < sysm.extra2_top
    assert sysm.extra2_space == pytest.approx(0.7)
    assert len(heads(sysm, 4)) == 3 and len(heads(sysm, 3)) == 3
    # the same stretch (compás 1), its five lines on staff 4
    assert lay.stretches2 == lay.stretches
    lines4 = [p for p in sysm.prims if p.staff == 4 and p.kind == "l" and p.data[1] == p.data[3] and p.cls == ""]
    assert len(lines4) == 5
    # a brace for the ossia (filled Bézier halves on staff 0) beside the hands' one
    assert len([p for p in sysm.prims if p.kind == "z" and p.staff == 0]) == 4
    # the line that joins the staves reaches the bottom line of Y (the stretch starts at the line's start)
    start = [p for p in sysm.prims if p.staff == 0 and p.kind == "l" and p.data[0] == p.data[2] and p.data[0] < 0.2]
    assert max(p.data[3] for p in start) == pytest.approx(sysm.extra2_top + 4 * 0.7)
    # the svg offsets staff 4 by its top line
    assert sysm.ymax >= sysm.extra2_top + 4 * 0.7
    svg = to_svg(eng)
    y4 = sysm.top + sysm.extra2_top
    assert f",{y4 + 0.0:.2f}" in svg or str(round(y4, 1)) in svg


def test_the_bar_line_of_the_ossia_goes_through_both_pentagramas():
    _, eng = drawing(text())
    sysm = eng.systems[0]
    hi, lo = sysm.extra_top + 4 * 0.7, sysm.extra2_top
    gap_lines = [
        p for p in sysm.prims
        if p.staff == 0 and p.kind == "l" and p.data[0] == p.data[2]
        and p.data[1] == pytest.approx(hi) and p.data[3] == pytest.approx(lo)
    ]
    assert gap_lines  # the bar line at the end of compás 1 between X and Y


def test_two_pentagramas_extra_above_stand_x_then_y_then_the_hands():
    _, eng = drawing(text("above,small", "above,small"))
    sysm = eng.systems[0]
    assert sysm.extra_top + 4 * 0.7 < sysm.extra2_top < sysm.extra2_top + 4 * 0.7 < 0.0


def test_an_ossia_above_and_one_below_stand_on_their_sides():
    lay, eng = drawing(text("above,small", "below,small"))
    sysm = eng.systems[0]
    assert sysm.extra_top + 4 * 0.7 < 0.0
    assert sysm.extra2_top > sysm.bass_top + 4
    assert len(heads(sysm, 4)) == 3


def test_a_sheet_with_one_pentagrama_extra_has_no_staff_4():
    t = HEAD + "key=0 clefs: R=treble L=bass X=treble\nextra X=below,small\n" + "\n".join(
        ln.split("  Y:")[0] for ln in BODY.splitlines()
    ) + "\n"
    _, eng = drawing(t)
    sysm = eng.systems[0]
    assert sysm.extra2_top is None and not [p for p in sysm.prims if p.staff == 4]
