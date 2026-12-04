"""The frames engine on a sheet read as printed, step E5 (implementation 08, Phase 2): four drawings the check of the
dataset found wrong.

1. A clef change after the last chord of its hand (the print shows it at the end of the compás, for the next one) is
   drawn there, small, before the bar line (it was dropped).
2. Grace notes that form their own grupo, before a note or after one, are drawn at the grace size with the beam
   lines of their figures.
3. A lone grace note is drawn with its own figure: 8 one flag, 16 two, 32 three; the slash only for ``grace/``.
4. A grace negra has a stem and no flag, a grace blanca a hollow head; grace negras in a row are not beamed.

A sheet without ``printed`` draws as before (every grace note as a corchea, the clef change dropped).
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout, vrv
from aitu_backend.sheet.sheet import f1

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\n"


def drawing(t: str, width: float = 60.0, printed: bool = True):
    if not printed:
        t = t.replace(" printed=1", "")
    lay = engine.plan(f1.read(t), engine.Options(width=width, frame_numbers=False))
    return lay, engine.draw(lay)


def glyphs(sysm, staff: int, prefix: str) -> list:
    return [p for p in sysm.prims if p.staff == staff and p.kind == "g" and p.data[0].startswith(prefix)]


def grace_heads(sysm, staff: int = 1) -> list:
    return [p for p in sysm.prims if p.staff == staff and p.kind == "g" and p.cls.startswith("grace")]


def beams(sysm, staff: int = 1) -> list:
    return [p for p in sysm.prims if p.staff == staff and p.kind == "p" and p.cls.startswith("beam")]


def stems_near(sysm, staff: int, x0: float, x1: float) -> list:
    """Vertical lines (stems) of a staff between x0 and x1."""
    return [
        p
        for p in sysm.prims
        if p.staff == staff and p.kind == "l" and p.data[0] == p.data[2] and x0 <= p.data[0] <= x1
    ]


def bar_ink(lay, sysm) -> list[float]:
    return sorted(p.data[0] - p.data[4] / 2 for p in sysm.prims if p.kind == "l" and p.cls == "bar-line")


# ------------------------------------------------------------------ 1. a clef change after the last chord of its hand

CLEF_END = (
    HEAD
    + "key=0 clefs: R=treble L=bass\n"
    + "f0       R: C5:4  L: C3:4\n"
    + "f12      R: D5:4  L: clef=treble E4:4\n"
    + "f24      R: E5:4\n"
    + "f36 bar\n"
    + "f36      L: clef=bass\n"
)


def test_a_clef_change_at_the_end_is_drawn_before_the_bar_line():
    lay, eng = drawing(CLEF_END)
    sysm = eng.systems[0]
    clefs = glyphs(sysm, 2, "fClefChange")
    assert len(clefs) == 1  # small, on the lower staff
    g = clefs[0]
    right = g.data[1] + layout.box("fClefChange").width
    last = lay.columns[-1]
    assert last.x + layout.HEAD_W < g.data[1]  # after the last column's head
    assert right + engine.CLEF_PAD == pytest.approx(bar_ink(lay, sysm)[-1])  # just before the end bar line
    assert g.data[2] == layout.y_of(6)  # the F clef on its line
    assert lay.tail_clefs == {len(lay.columns): [(2, "F4")]}


def test_the_clef_at_the_end_takes_its_room():
    lay, _ = drawing(CLEF_END)
    plain, _ = drawing(CLEF_END.replace("f36      L: clef=bass\n", ""))
    assert lay.ends[-1][1] == pytest.approx(plain.ends[-1][1] + engine._clef_w("F4"))


def test_a_clef_change_before_a_bar_line_inside_the_passage():
    # the lower hand plays nothing after the change; the upper one goes on in the next compás
    t = (
        HEAD
        + "key=0 clefs: R=treble L=bass\n"
        + "f0       R: C5:4  L: clef=treble E4:4\n"
        + "f12 bar\n"
        + "f12      R: D5:4  L: clef=bass\n"
        + "f24      R: E5:4\n"
        + "f36 bar\n"
    )
    lay, eng = drawing(t)
    sysm = eng.systems[0]
    (g,) = glyphs(sysm, 2, "fClefChange")
    bars = bar_ink(lay, sysm)
    assert g.data[1] + layout.box("fClefChange").width + engine.CLEF_PAD == pytest.approx(bars[0])
    assert g.data[1] > lay.columns[0].x + layout.HEAD_W
    # a line that starts after it has the new clef in its header
    assert [col.clef_in[2] for col in lay.columns] == ["G2", "F4", "F4"]
    _, narrow = drawing(t, width=12.0)
    assert len(narrow.systems) > 1
    assert glyphs(narrow.systems[-1], 2, "fClef") and not glyphs(narrow.systems[-1], 2, "gClef")


def test_a_clef_change_at_the_end_that_gives_back_the_clef_in_force_is_not_drawn():
    t = CLEF_END.replace("L: clef=treble E4:4", "L: E3:4")
    lay, eng = drawing(t)
    assert not glyphs(eng.systems[0], 2, "fClefChange")
    assert lay.tail_clefs == {}


def test_a_clef_change_at_the_end_of_a_sheet_not_printed_is_dropped_as_before():
    lay, eng = drawing(CLEF_END, printed=False)
    assert not glyphs(eng.systems[0], 2, "fClefChange")
    assert lay.tail_clefs == {}


def test_grace_notes_after_a_note_stand_left_of_the_clef_at_the_end():
    t = (
        HEAD
        + "key=0 clefs: R=treble L=bass\n"
        + "f0       R: C5:2  L: clef=treble E4:2 tr ~>f40\n"
        + "f44      L: D4:16 grace after\n"
        + "f46      L: E4:16 grace after\n"
        + "f50 bar\n"
        + "f50      L: clef=bass\n"
    )
    lay, eng = drawing(t)
    sysm = eng.systems[0]
    (g,) = glyphs(sysm, 2, "fClefChange")
    heads = grace_heads(sysm, 2)
    assert len(heads) == 2
    assert max(h.data[1] for h in heads) + layout.HEAD_W * engine.PRINT_CUE < g.data[1]


# ------------------------------------------------------------------ 2. grace notes in their own grupo


@pytest.mark.parametrize("figure,lines", [(8, 1), (16, 2), (32, 3)])
def test_a_grupo_of_grace_notes_before_a_note_has_the_lines_of_its_figures(figure, lines):
    t = (
        HEAD
        + "key=0 clefs: R=treble L=bass\n"
        + f"f0       R: C5:{figure} grace\n"
        + f"f1       R: D5:{figure} grace\n"
        + "f2       R: E5:4  L: C3:4\n"
    )
    _, eng = drawing(t)
    sysm = eng.systems[0]
    heads = grace_heads(sysm)
    assert len(heads) == 2 and all(h.data[3] == engine.PRINT_CUE for h in heads)
    polys = beams(sysm)
    assert len(polys) == lines
    # the lines of a group of grace notes: Verovio's cue thickness
    thick = polys[0].data[3][1] - polys[0].data[0][1]
    assert thick == pytest.approx(int(vrv.BEAM_BLACK * engine.PRINT_CUE) / vrv.VU, abs=1e-3)
    assert not glyphs(sysm, 1, "flag")


def test_a_grupo_of_grace_notes_after_a_note_is_small_with_two_lines():
    # the end of a trill: two grace semicorcheas after the note (chopin, sonatas, p. 72)
    t = (
        HEAD
        + "key=2# clefs: R=treble L=bass\n"
        + "f0       R: C#4:2  L: A#1:2 tr ~>f22\n"
        + "f23      L: G##1:16 grace after\n"
        + "f24      L: A#1:16 grace after\n"
        + "f25 bar\n"
    )
    _, eng = drawing(t)
    sysm = eng.systems[0]
    heads = grace_heads(sysm, 2)
    assert len(heads) == 2 and all(h.data[3] == engine.PRINT_CUE for h in heads)
    assert len(beams(sysm, 2)) == 2
    assert not glyphs(sysm, 2, "flag")
    for h in heads:  # each head has its stem on its right
        assert stems_near(sysm, 2, h.data[1], h.data[1] + 1.0)


# ------------------------------------------------------------------ 3 and 4. a lone grace note with its own figure

LONE = HEAD + "key=0 clefs: R=treble L=bass\nf0       R: B4:{fig} {tag}\nf1       R: C5:4  L: C3:4\n"


@pytest.mark.parametrize(
    "fig,flag", [(8, "flag8thUp"), (16, "flag16thUp"), (32, "flag32ndUp"), (4, None), (2, None)]
)
def test_a_lone_grace_note_is_drawn_with_its_own_figure(fig, flag):
    lay, eng = drawing(LONE.format(fig=fig, tag="grace"))
    sysm = eng.systems[0]
    (h,) = grace_heads(sysm)
    assert h.data[0] == ("noteheadHalf" if fig == 2 else "noteheadBlack")
    assert h.data[3] == engine.PRINT_CUE
    flags = glyphs(sysm, 1, "flag")
    assert [f.data[0] for f in flags] == ([flag] if flag else [])
    assert stems_near(sysm, 1, h.data[1], h.data[1] + 1.0)  # a stem on its right
    assert not beams(sysm)
    assert not [p for p in sysm.prims if p.kind == "l" and abs(p.data[4] - 21 / vrv.VU) < 1e-9]  # no slash


def test_the_flags_of_a_lone_grace_note_hang_from_its_stem():
    for fig in (8, 16, 32):
        _, eng = drawing(LONE.format(fig=fig, tag="grace"))
        sysm = eng.systems[0]
        (h,) = grace_heads(sysm)
        (f,) = glyphs(sysm, 1, "flag")
        b = layout.box(f.data[0])
        (stem,) = stems_near(sysm, 1, h.data[1], h.data[1] + 1.0)
        # the lowest ink of the flag (y grows down) stays above the head's centre, right of the stem
        assert f.data[2] - b.bottom * engine.PRINT_CUE < h.data[2]
        assert f.data[1] >= stem.data[0] - layout.STEM_W
        # the stem reaches the top of the flag (a fusa's flag reaches above its anchor)
        assert min(stem.data[1], stem.data[3]) == pytest.approx(f.data[2] - max(0.0, b.top) * engine.PRINT_CUE, abs=0.01)


def test_the_slash_only_for_a_slashed_grace_note():
    _, eng = drawing(LONE.format(fig=16, tag="grace/"))
    sysm = eng.systems[0]
    assert [f.data[0] for f in glyphs(sysm, 1, "flag")] == ["flag16thUp"]
    assert len([p for p in sysm.prims if p.kind == "l" and abs(p.data[4] - 21 / vrv.VU) < 1e-9]) == 1


def test_grace_negras_in_a_row_are_not_beamed():
    t = (
        HEAD
        + "key=0 clefs: R=treble L=bass\n"
        + "f0       R: A4:4 grace\nf1       R: B4:4 grace\nf2       R: C5:4 grace\n"
        + "f3       R: D5:4  L: C3:4\n"
    )
    _, eng = drawing(t)
    sysm = eng.systems[0]
    heads = grace_heads(sysm)
    assert len(heads) == 3
    assert not beams(sysm) and not glyphs(sysm, 1, "flag")
    xs = sorted(h.data[1] for h in heads)
    for x in xs:
        assert len(stems_near(sysm, 1, x, x + layout.HEAD_W * engine.PRINT_CUE + 0.05)) == 1
    assert xs[1] - xs[0] > layout.HEAD_W * engine.PRINT_CUE  # apart, not on each other


def test_a_lone_grace_note_after_a_note_has_its_own_figure():
    t = (
        HEAD
        + "key=0 clefs: R=treble L=bass\n"
        + "f0       R: C5:2 tr ~>f22  L: C3:2\n"
        + "f23      R: B4:16 grace after\n"
        + "f25 bar\n"
    )
    _, eng = drawing(t)
    assert [f.data[0] for f in glyphs(eng.systems[0], 1, "flag")] == ["flag16thUp"]


@pytest.mark.parametrize("fig", [16, 32, 4])
def test_a_sheet_not_printed_draws_every_grace_note_as_a_corchea(fig):
    _, eng = drawing(LONE.format(fig=fig, tag="grace"), printed=False)
    sysm = eng.systems[0]
    assert [f.data[0] for f in glyphs(sysm, 1, "flag")] == ["flag8thUp"]
    assert grace_heads(sysm)[0].data[0] == "noteheadBlack"
