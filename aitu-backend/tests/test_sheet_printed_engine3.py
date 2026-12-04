"""The frames engine on a sheet read as printed, step E3 (implementation 08, Phase 2, spec section 5, item 11).

The pentagrama extra (``Sheet.extra_staff``, its notes ``staff=3``): at its place (above, between, below), at 0.7 of
the size when small, only over the whole compases that hold its notes (from the bar lines; a sheet with no bar lines:
from its first to its last column of each line), with its own clef and armadura where a stretch starts, its bar lines,
its beam groups and clef changes, on the columns of the other pentagramas. A sheet with no pentagrama extra draws the
same SVG as before.
"""

from __future__ import annotations

import hashlib

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\n"


def text(place: str = "above", small: bool = True, clef: str = "treble") -> str:
    """Four compases; the pentagrama extra in the second and third: a beam group, a dot, and a clef change."""
    return (
        HEAD
        + f"key=1# clefs: R=treble L=bass X={clef}\nextra X={place}{',small' if small else ''}\n"
        + "f0       R: G4:4  L: G2:4\nf12      R: B4:4  L: D3:4\n"
        + "f24 bar\n"
        + "f24      R: D5:4  L: B2:4  X: D6:8 b1 F#5:8 b1\n"
        + "f30      X: E6:8 b1\n"
        + "f36      R: C5:4  L: A2:4  X: C6:8 b2\n"
        + "f42      X: A5:8 b2\n"
        + "f48 bar\n"
        + "f48      R: B4:4  L: G2:4  X: G5:4.\n"
        + "f60      R: A4:4  L: D3:4  X: clef=bass D3:8 b3\n"
        + "f66      X: F#3:8 b3\n"
        + "f72 bar\n"
        + "f72      R: G4:4  L: G2:4\nf84      R: D5:4  L: B2:4\n"
        + "f96 bar=final\n"
    )


def drawing(t: str, width: float = 70.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay)


def staff_prims(sysm, staff: int = 3, kind: str | None = None) -> list:
    return [p for p in sysm.prims if p.staff == staff and (kind is None or p.kind == kind)]


def staff_lines(sysm, staff: int = 3) -> list:
    """The five lines of a staff: long plain horizontal lines (ledger lines are short)."""
    return [
        p
        for p in staff_prims(sysm, staff, "l")
        if p.cls == "" and p.data[1] == p.data[3] and p.data[2] - p.data[0] > 3
    ]


def head_glyphs(sysm, staff: int) -> list:
    return [p for p in staff_prims(sysm, staff, "g") if p.data[0].startswith("notehead") and p.cls.startswith("nh")]


def bar_x(lay, frame: int, kind: str = "normal") -> tuple[float, float]:
    """The x where the ink of the bar line before column ``frame`` starts and ends."""
    k = next(k for k, col in enumerate(lay.columns) if col.frame == frame)
    col = lay.columns[k]
    x = col.x - col.left - engine.BAR_PAD - engine._bar_width(kind)
    return x, x + engine._bar_width(kind)


# ------------------------------------------------------------------ the place and the size


@pytest.mark.parametrize("place", ["above", "between", "below"])
def test_the_three_places(place):
    lay, eng = drawing(text(place))
    sysm = eng.systems[0]
    k = engine.EXTRA_SMALL
    top = sysm.extra_top
    assert top is not None and sysm.extra_space == k
    if place == "above":
        assert top + 4 * k <= -engine.EXTRA_MIN_GAP + 1e-9
    elif place == "between":
        assert 4 + engine.EXTRA_MIN_GAP <= top + 1e-9
        assert top + 4 * k + engine.EXTRA_MIN_GAP <= sysm.bass_top + 1e-9
    else:
        assert sysm.bass_top + 4 + engine.EXTRA_MIN_GAP <= top + 1e-9
    # the drawing holds it: the systems' top and bottom, and the rows of the page
    assert sysm.ymin <= min(0.0, top) and sysm.ymax >= top + 4 * k
    r = engine.render_frames(text(place), engine.Options(width=70.0))
    row = r.systems[0]
    # staff_top and staff_bottom stay the top line of the upper staff and the bottom line of the lower one
    assert row["staff_bottom"] - row["staff_top"] == pytest.approx(sysm.bass_top + 4, abs=1e-3)
    assert row["extra_top"] == pytest.approx(row["staff_top"] + top, abs=1e-3)
    assert row["extra_bottom"] - row["extra_top"] == pytest.approx(4 * k, abs=1e-3)
    assert row["top"] <= min(row["staff_top"], row["extra_top"]) and row["bottom"] >= max(
        row["staff_bottom"], row["extra_bottom"]
    )


@pytest.mark.parametrize("small, k", [(True, engine.EXTRA_SMALL), (False, 1.0)])
def test_small_is_seven_tenths_of_the_size(small, k):
    _, eng = drawing(text("below", small))
    sysm = eng.systems[0]
    ys = sorted({round(p.data[1], 6) for p in staff_lines(sysm)})
    assert ys == pytest.approx([n * k for n in range(5)])
    assert all(p.data[4] == pytest.approx(layout.STAFF_LINE_W * k) for p in staff_lines(sysm))
    assert {round(p.data[3], 6) for p in head_glyphs(sysm, 3)} == {round(k, 6)}  # the heads' scale
    assert {p.data[3] for p in head_glyphs(sysm, 1)} == {1.0}
    clefs = [p for p in staff_prims(sysm, 3, "g") if p.data[0] in ("gClef", "fClef")]
    assert clefs and all(p.data[3] == pytest.approx(k) for p in clefs)


# ------------------------------------------------------------------ the stretches


def test_a_stretch_of_two_compases_in_the_middle_of_a_line():
    lay, eng = drawing(text("above"))
    assert lay.stretches == [(2, 9)]  # the columns of f24 to f66: the compases from the bar lines f24 and f72
    sysm = eng.systems[0]
    x0, _ = bar_x(lay, 24)
    _, x1 = bar_x(lay, 72)
    for p in staff_lines(sysm):  # its lines start and end at the bar lines
        assert p.data[0] == pytest.approx(x0) and p.data[2] == pytest.approx(x1)
    assert len(staff_lines(sysm)) == 5
    # the bar lines f24, f48 and f72 go through it; the final one (no notes of it there) does not
    bars = sorted(p.data[0] for p in staff_prims(sysm, 3, "l") if p.cls == "bar-line")
    assert len(bars) == 3 and bars[0] == pytest.approx(x0 + engine.BAR_THIN / 2)
    # its clef where it starts, after the bar line, and its armadura
    clef = next(p for p in staff_prims(sysm, 3, "g") if p.data[0] == "gClef")
    assert x0 < clef.data[1] < lay.columns[2].x
    assert any(p.data[0] == "accidentalSharp" and p.data[1] < lay.columns[2].x for p in staff_prims(sysm, 3, "g"))
    # nothing of it before its first bar line or after its last one
    for p in staff_prims(sysm, 3):
        a, b = layout._prim_xrange(p)
        assert x0 - 1e-6 <= a and b <= x1 + 1e-6
    # joined to the upper staff at its start by a thin line, from its bottom line to the upper staff's top line
    joins = [p for p in sysm.prims if p.staff == 0 and p.kind == "l" and p.data[0] == pytest.approx(x0 + engine.BAR_THIN / 2)]
    assert any(p.data[1] == pytest.approx(sysm.extra_top + 4 * engine.EXTRA_SMALL) and p.data[3] == 0.0 for p in joins)


def test_a_stretch_at_the_start_of_the_line_is_joined_by_the_system_start_line():
    t = text("below").replace("f12      R: B4:4  L: D3:4\n", "f12      R: B4:4  L: D3:4  X: G2:4\n")
    lay, eng = drawing(t)
    assert lay.stretches == [(0, 9)]
    sysm = eng.systems[0]
    start = [p for p in sysm.prims if p.staff == 0 and p.kind == "l" and p.data[0] == layout.BAR_W / 2]
    assert len(start) == 1 and start[0].data[1] == 0.0
    assert start[0].data[3] == pytest.approx(sysm.extra_top + 4 * engine.EXTRA_SMALL)
    assert all(p.data[0] == 0.0 for p in staff_lines(sysm))


def break_text() -> str:
    lines = []
    for m in range(6):
        f = m * 24
        if m:
            lines.append(f"f{f} bar\n")
        x = m in (2, 3, 4)
        lines.append(f"f{f}       R: C5:8 b{10 + m}  L: C3:4" + (f"  X: C3:8 b{20 + m}" if x else "") + "\n")
        lines.append(f"f{f + 6}       R: D5:8 b{10 + m}" + (f"  X: E3:8 b{20 + m}" if x else "") + "\n")
        lines.append(f"f{f + 12}      R: E5:4  L: G2:4" + ("  X: G3:4" if x else "") + "\n")
    lines.append("f144 bar=final\n")
    return HEAD + "key=0 clefs: R=treble L=bass X=bass\nextra X=below,small\n" + "".join(lines)


def test_a_line_break_inside_a_stretch():
    lay, eng = drawing(break_text(), width=45.0)
    assert len(lay.lines) == 2
    (a, b), = lay.stretches
    i, j, _ = lay.lines[1]
    assert a < i < b  # the stretch goes on over the break
    first, second = eng.systems
    assert first.extra_top is not None and second.extra_top is not None
    # the first line: from its bar line to the line's end; the next line: from its start (after its header)
    assert all(p.data[2] == pytest.approx(first.width + layout.BAR_W / 2) for p in staff_lines(first))
    assert all(p.data[0] == 0.0 for p in staff_lines(second))
    for sysm in (first, second):  # each part of the stretch has its clef
        assert [p.data[0] for p in staff_prims(sysm, 3, "g") if p.data[0] in ("gClef", "fClef")] == ["fClef"]
    # it ends at the bar line after the last compás with notes of it
    end = lay.columns[b]
    x1 = end.x - end.left - engine.BAR_PAD
    assert all(p.data[2] == pytest.approx(x1) for p in staff_lines(second))


def test_a_sheet_with_no_bar_lines_draws_it_from_its_first_to_its_last_column_of_each_line():
    t = (
        HEAD
        # small: a pentagrama extra below at the hands' size is a third pentagrama of the piano, drawn over the whole
        # line (test_sheet_printed_engine9)
        + "key=0 clefs: R=treble L=bass X=bass\nextra X=below,small\n"
        + "".join(
            f"f{f}       R: C5:8  L: C3:8" + ("  X: G3:8" if 24 <= f <= 48 else "") + "\n" for f in range(0, 96, 6)
        )
    )
    lay, eng = drawing(t)
    assert lay.stretches is None
    sysm = eng.systems[0]
    cols = {col.frame: col for col in lay.columns}
    lines = staff_lines(sysm)
    assert len(lines) == 5
    clef = next(p for p in staff_prims(sysm, 3, "g") if p.data[0] == "fClef")
    # its clef just before its first column (over the empty part of its staff: it takes no room from the notes)
    assert cols[12].x < lines[0].data[0] < clef.data[1] < cols[24].x
    assert cols[48].x < lines[0].data[2] < cols[54].x  # and its lines end after its last one


# ------------------------------------------------------------------ the notes


def test_a_head_of_the_extra_pentagrama_stands_on_its_column():
    for small in (True, False):
        lay, eng = drawing(text("between", small))
        sysm = eng.systems[0]
        k = engine.EXTRA_SMALL if small else 1.0
        centres = {}
        for staff in (1, 2, 3):
            for p in head_glyphs(sysm, staff):
                w = layout.HEAD_W * (k if staff == 3 else 1.0)
                centres.setdefault(p.ref.split(":")[0], {}).setdefault(staff, set()).add(round(p.data[1] + w / 2, 6))
        shared = [c for c in centres.values() if 3 in c and (1 in c or 2 in c)]
        assert len(shared) >= 3
        for c in shared:  # the centres of the heads of one column are on one vertical line
            assert len(set().union(*c.values())) == 1


def test_a_beam_group_and_a_clef_change_in_the_extra_pentagrama():
    lay, eng = drawing(text("above"))
    sysm = eng.systems[0]
    assert sorted(lay.extra_beams) == [1, 2, 3]
    assert all(c.staff == 3 for members in lay.extra_beams.values() for c in members)
    beams = [p for p in staff_prims(sysm, 3, "p") if "beam" in p.cls.split()]
    assert len(beams) == 3  # one line in each group of corcheas
    changes = [p for p in staff_prims(sysm, 3, "g") if p.data[0] == "fClefChange"]
    assert len(changes) == 1 and changes[0].data[3] == pytest.approx(engine.EXTRA_SMALL)
    f60 = next(col for col in lay.columns if col.frame == 60)
    assert changes[0].data[1] < f60.x
    # its notes after the change are read in the bass clef: D3 on the middle line
    d3 = next(p for p in head_glyphs(sysm, 3) if p.ref == "60:50:3")  # its own data-note (08, Phase 5)
    assert d3.data[2] == pytest.approx(2 * engine.EXTRA_SMALL)
    # the dot of the G5:4.
    dots = [p for p in staff_prims(sysm, 3, "g") if p.data[0] == "augmentationDot"]
    dots += [p for p in staff_prims(sysm, 3, "e") if p.cls != "bar-line"]
    assert len(dots) == 1


def test_lines_with_no_notes_of_it_keep_their_height():
    t = break_text()
    lay, eng = drawing(t, width=30.0)
    plain = [si for si, (i, j, _) in enumerate(lay.lines) if not any(c.staff == 3 for col in lay.columns[i:j] for c in col.chords)]
    stretched = {k for a, b in lay.stretches for k in range(a, b)}
    plain = [si for si in plain if not set(range(*lay.lines[si][:2])) & stretched]
    assert plain
    for si in plain:
        sysm = eng.systems[si]
        assert sysm.extra_top is None and not staff_prims(sysm)
        assert sysm.ymax - sysm.ymin < 20


# ------------------------------------------------------------------ a sheet with no pentagrama extra


OLD = {
    # the SVGs of the frames engine before step E3 (sha256), Options(width=60)
    "printed": (
        HEAD
        + "key=1# clefs: R=treble L=bass\n"
        + "f0       R: G4:4  L: G2:4\nf12      R: B4:8 b1 up  L: D3:4\nf18      R: D5:8 b1 up\n"
        + "f24 bar\nf24      R: D5:4.  L: B2:4\nf42      R: C5:8  L: A2:4\nf48 bar=final\n",
        "d623f5ef5408548188c357e2502bd81f098a9a94f235b6cf1c308131d45ed529",
    ),
    "plain": (
        "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\n"
        + "f0       R: C5:8 b1 E5:8 b1  L: C3:4\nf6       R: G5:8 b1\nf12      R: C6:4 8va  L: G2:4\n"
        + "f30      R: B4:4  L: G2:2\n",
        "e0d11a9199f8e19a0606da28c5a922ba9095239297c27ff7548af78ce88e5473",
    ),
}


@pytest.mark.parametrize("name", sorted(OLD))
def test_a_sheet_with_no_extra_staff_draws_as_before(name):
    t, digest = OLD[name]
    # the room of a printed sheet's columns is by what is printed in them now (test_sheet_printed_engine6): this pins the
    # rest of the drawing, with the room by time as it was
    r = engine.render_frames(t, engine.Options(width=60, print_room=False))
    assert hashlib.sha256(r.svg.encode()).hexdigest() == digest
    assert all("extra_top" not in row for row in r.systems)
