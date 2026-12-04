"""The frames engine on a sheet read as printed (implementation 08, Phase 2, spec section 5, items 1 to 4).

Stems on the printed side (``Note.stem``), the beam lines of each stem (``Note.beam_counts``: sub-grupos, short lines on
the side the counts say, stems up and down around one beam, groups across the staves), a second stem on one head
(``Note.stem2``), puntillos and tuplet numbers, doble sostenido and doble bemol. A sheet without these fields draws
as before.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout, vrv
from aitu_backend.sheet.sheet import f1

HEAD = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"


def drawing(body: str, head: str = HEAD, width: float = 40.0):
    lay = engine.plan(f1.read(head + body), engine.Options(width=width))
    return lay, engine.draw(lay)


def prims(eng, kind: str, staff: int | None = None) -> list:
    return [
        p
        for s in eng.systems
        for p in s.prims
        if p.kind == kind and (staff is None or p.staff == staff)
    ]


def beams(eng, staff: int | None = None) -> list[tuple[float, float, float, float]]:
    """Each beam polygon as (left x, right x, top y, bottom y), left to right."""
    out = []
    for p in prims(eng, "p", staff):
        if p.cls == "beam":
            xs, ys = [x for x, _ in p.data], [y for _, y in p.data]
            out.append((min(xs), max(xs), min(ys), max(ys)))
    return sorted(out)


def levels(polys, above: bool) -> dict[int, list[tuple[float, float]]]:
    """Polygons of a horizontal one-side group by level (1: the primary line, the farthest from the heads)."""
    tops = sorted({round(p[2], 2) for p in polys}, reverse=not above)
    out: dict[int, list[tuple[float, float]]] = {}
    for p in polys:
        out.setdefault(tops.index(round(p[2], 2)) + 1, []).append((p[0], p[1]))
    return out


def stems(eng, staff: int) -> list[tuple[float, float, float]]:
    """Each stem as (x, y where it leaves the head, y of its end), left to right."""
    return sorted(
        (p.data[0], p.data[1], p.data[3])
        for p in prims(eng, "l", staff)
        if p.data[0] == p.data[2] and abs(p.data[4] - layout.STEM_W) < 1e-9
    )


def glyphs(eng, name: str) -> list:
    return [p for p in prims(eng, "g") if p.data[0] == name]


# ------------------------------------------------------------------ 1. stems and beam lines as given


def test_three_and_three_with_one_first_line():
    """Six semicorcheas 3 + 3: one first line over the six stems, two second lines of three stems each."""
    counts = ["0/2", "2/2", "2/1", "1/2", "2/2", "2/0"]
    body = "".join(f"f{3 * i}       R: C5:16 b1={c} up\n" for i, c in enumerate(counts))
    _, eng = drawing(body)
    xs = [x for x, _, _ in stems(eng, 1)]
    by = levels(beams(eng, 1), above=True)
    assert len(by[1]) == 1 and by[1][0][0] < xs[0] < xs[-1] < by[1][0][1]
    assert len(by[2]) == 2
    (a0, a1), (b0, b1) = sorted(by[2])
    near = lambda a, b: abs(a - b) < 0.06  # noqa: E731
    assert near(a0, xs[0]) and near(a1, xs[2]) and near(b0, xs[3]) and near(b1, xs[5])


def test_without_counts_the_figures_decide():
    """The same six semicorcheas with a plain ``b1``: both lines run over the six stems with no break, as before
    (Verovio's second line is one polygon per pair of stems)."""
    body = "".join(f"f{3 * i}       R: C5:16 b1 up\n" for i in range(6))
    _, eng = drawing(body)
    by = levels(beams(eng, 1), above=True)
    assert len(by[1]) == 1 and len(by[2]) == 5
    second = sorted(by[2])
    assert all(abs(a[1] - b[0]) < 1e-6 for a, b in zip(second, second[1:]))


@pytest.mark.parametrize(
    "first, second, side",
    [("C5:8. b1=0/1", "D5:16 b1=2/0", "left"), ("C5:8. b1=0/2", "D5:16 b1=1/0", "right")],
)
def test_short_line_on_the_side_the_counts_say(first, second, side):
    """A corchea con puntillo and a semicorchea: the second line is a short line on the semicorchea's left, or on the
    right of the corchea when the counts put it there."""
    _, eng = drawing(f"f0       R: {first} up\nf9       R: {second} up\nf12      R: E5:4\n")
    (x0, _, _), (x1, _, _) = stems(eng, 1)[:2]
    by = levels(beams(eng, 1), above=True)
    assert len(by[1]) == 1 and len(by[2]) == 1
    a, b = by[2][0]
    assert b - a < 0.6 * (x1 - x0) + 0.1
    if side == "left":
        assert abs(b - x1) < 0.1 and a > x0
    else:
        assert abs(a - x0) < 0.1 and b < x1


@pytest.mark.parametrize("counts, side", [("2/1", "left"), ("1/2", "right")])
def test_semicorchea_between_two_corcheas(counts, side):
    _, eng = drawing(
        f"f0       R: A4:8 b1=0/1 dn\nf6       R: A4:16 b1={counts} dn\nf9       R: A4:8 b1=1/0 dn\n"
    )
    xs = [x for x, _, _ in stems(eng, 1)]
    assert all(end > start for _, start, end in stems(eng, 1))  # stems down
    by = levels(beams(eng, 1), above=False)
    assert len(by[1]) == 1 and len(by[2]) == 1
    a, b = by[2][0]
    if side == "left":
        assert abs(b - xs[1]) < 0.1 and a > xs[0]
    else:
        assert abs(a - xs[1]) < 0.1 and b < xs[2]


def test_stems_up_and_down_around_one_beam():
    """A group of one staff with stems up and down: each stem keeps its printed side and reaches its lines."""
    lay, eng = drawing(
        "f0       R: C4:16 b1=0/2 up\nf3       R: E4:16 b1=2/2 up\n"
        "f6       R: C6:16 b1=2/2 dn\nf9       R: A5:16 b1=2/0 dn\nf12      R: E5:4\n"
    )
    group = lay.beams[1]
    assert [c.stem for c in group] == [1, 1, -1, -1]
    st = stems(eng, 1)[:4]
    assert [end < start for _, start, end in st] == [True, True, False, False]
    polys = beams(eng, 1)
    assert len(polys) == 2  # the first line and one second line, both over the four stems
    assert all(p[0] < st[0][0] + 0.1 and p[1] > st[-1][0] - 0.1 for p in polys)
    # the stems down end at the lower edge of the lower line, the stems up at the upper edge of the first line
    polys = [p.data for p in prims(eng, "p", 1) if p.cls == "beam"]
    low = max(polys, key=lambda pts: max(y for _, y in pts))
    high = next(pts for pts in polys if pts is not low)
    for x, start, end in st:
        if end > start:
            assert end == pytest.approx(edge(low, x, bottom=True), abs=0.02)
        else:
            assert end == pytest.approx(edge(high, x, bottom=False), abs=0.02)


def edge(pts, x: float, bottom: bool) -> float:
    """The y of a beam polygon's lower or upper edge at x (a parallelogram: points 0-1 and 3-2 are its long edges)."""
    lines = [(pts[0], pts[1]), (pts[3], pts[2])]
    ys = [a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]) for a, b in lines]
    return max(ys) if bottom else min(ys)


def test_group_across_the_staves_with_a_sub_group():
    """Three semicorcheas of the left hand (stems up) and three of the right hand (stems down) on one first line; the
    second lines break between the hands, each on the side of its heads."""
    lay, eng = drawing(
        "f0       L: C3:16 b1=0/2 up\nf3       L: E3:16 b1=2/2 up\nf6       L: G3:16 b1=2/1 up\n"
        "f9       R: C5:16 b1=1/2 dn\nf12      R: E5:16 b1=2/2 dn\nf15      R: G5:16 b1=2/0 dn\n"
        "f18      R: C6:4  L: C3:4\n"
    )
    assert all(c.cross for c in lay.beams[1])
    polys = beams(eng, 0)
    assert len(polys) == 3
    first = max(polys, key=lambda p: p[1] - p[0])
    seconds = sorted(p for p in polys if p is not first)
    xs = sorted(
        p.data[0]
        for p in prims(eng, "l", 0)
        if p.data[0] == p.data[2] and abs(p.data[4] - layout.STEM_W) < 1e-9
    )
    assert first[0] < xs[0] and first[1] > xs[5]
    left, right = seconds
    assert left[1] < xs[3] and right[0] > xs[2]
    mid = lambda p: (p[2] + p[3]) / 2  # noqa: E731
    # the left hand's line under the first line, the right hand's over it
    assert mid(left) > mid(first) > mid(right)


def test_derived_counts_are_verovios_lines():
    """A printed group without counts takes the lines Verovio's rule draws."""
    assert vrv.derived_counts([4] * 6) == [(0, 2), (2, 2), (2, 2), (2, 2), (2, 2), (2, 0)]
    assert vrv.derived_counts([3, 4]) == [(0, 1), (2, 0)]
    assert vrv.derived_counts([4, 3]) == [(0, 2), (1, 0)]


# ------------------------------------------------------------------ 2. two stems on one head

TWO_STEMS = (
    "f0       R: E5:8 b1=0/1 up E5:16 b2=0/2 dn stem2\n"
    "f3       R: C5:16 b2=2/2 dn\n"
    "f6       R: G5:8 b1=1/0 up G5:16 b2=2/2 dn stem2\n"
    "f9       R: D5:16 b2=2/0 dn\n"
    "f12      R: E5:4  L: C3:4\n"
)


def test_two_stems_one_head():
    """Four semicorcheas below and two corcheas above on notes 1 and 3: one head per note, two stems on notes 1 and
    3, no data-note for a second stem."""
    lay, eng = drawing(TWO_STEMS)
    refs = [p.ref for p in prims(eng, "g", 1) if p.ref]
    assert sorted(refs) == ["0:76", "12:76", "3:72", "6:79", "9:74"]
    st = stems(eng, 1)
    first, third = lay.columns[0].x, lay.columns[2].x
    on = lambda x: [s for s in st if x - 0.1 < s[0] < x + layout.HEAD_W + 0.1]  # noqa: E731
    assert len(on(first)) == 2 and len(on(third)) == 2
    assert sorted(end < start for _, start, end in on(first)) == [False, True]  # one up, one down
    assert len(lay.beams[1]) == 2 and len(lay.beams[2]) == 4
    assert len(beams(eng, 1)) == 3  # the corcheas' line, and the semicorcheas' two lines


def test_second_stem_is_not_merged():
    sheet = f1.read(HEAD + TWO_STEMS)
    assert engine.merge_unisons(sheet) is sheet
    svg = engine.render_frames(HEAD + TWO_STEMS).svg
    assert svg.count("data-note=") == 6  # five heads of the right hand, one of the left
    assert layout.note_ref(next(n for n in sheet.notes if n.stem2)) == ""


def test_second_stem_with_a_flag():
    """A second stem with no group draws its own flag."""
    _, eng = drawing("f0       R: E5:4 up E5:8 dn stem2\nf12      R: E5:4\n")
    assert len(glyphs(eng, "flag8thDown")) == 1
    assert len([p for p in prims(eng, "g", 1) if p.ref]) == 2


# ------------------------------------------------------------------ 3. puntillos and tuplet numbers


def test_puntillos():
    lay, eng = drawing(
        "f0       R: C5:8. b1=0/1 up\nf9       R: D5:16 b1=2/0 up\nf12      R: E5,G5:4.\n"
    )
    dots = prims(eng, "e", 1)
    assert len(dots) == 3  # one after the corchea, one per head of the chord
    assert lay.columns[0].chords[0].dots == 1


def test_tuplet_numbers_once_per_group():
    """A tresillo of corcheas: one 3 over its beam; a tresillo of negras: one 3 in its bracket."""
    _, eng = drawing(
        "f0       R: C5:8 b1=0/1 up (t3\nf4       R: D5:8 b1=1/1 up t3\nf8       R: E5:8 b1=1/0 up t3\n"
        "f12      R: F4:4 (t3\nf20      R: G4:4 t3\nf28      R: A4:4 t3\nf36      R: C5:4\n"
    )
    assert len(glyphs(eng, "tuplet3")) == 2


# ------------------------------------------------------------------ 4. doble sostenido and doble bemol


def test_double_signs():
    _, eng = drawing("f0       R: F##4,A4,C5:4\nf12      R: Bbb4:4\nf24      R: C5:4\n")
    assert len(glyphs(eng, "accidentalDoubleSharp")) == 1
    assert len(glyphs(eng, "accidentalDoubleFlat")) == 1


# ------------------------------------------------------------------ an old sheet draws the same

OLD = """F1 frames frameMs=40 quarterMs=500
key=1# clefs: R=treble L=bass
f0       L: G2,D3,G3:2  R: B4:8 b1
f6       R: C5:16 b1
f9       R: D5:16 b1
f12      R: G5:4 tr
f30      L: C3:8 b2  R: A5:16 grace/
f31      R: B5,E6:8 8va
f36      L: E3:8 b2
f42      R: G4:16 b3  L: C3:16 b3
f45      R: A4:16 b3  L: D3:16 b3
f60      R: E5:1
"""


def test_old_sheet_takes_none_of_the_new_paths(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the printed beam drawing ran on an old sheet")

    monkeypatch.setattr(layout, "_draw_printed_beam", refuse)
    lay = engine.plan(f1.read(OLD))
    engine.draw(lay)
    chords = [c for col in lay.columns for c in col.chords]
    assert not any(c.stem2 or c.counts or c.dots or c.tuplet for c in chords)


def test_printed_flag_alone_changes_no_drawing(monkeypatch):
    """The same notes (no signs) with ``printed=1`` and no printed field: the same drawing, but for the extra space
    between beam groups of a printed sheet (spec 5.6, step E2: set to nothing here)."""
    # a corchea grace note: a printed sheet draws a lone grace note with its own figure (step E5), a corchea alike
    plain = OLD.replace("key=1#", "key=0").replace("A5:16 grace/", "A5:8 grace/")
    printed = plain.replace("quarterMs=500", "quarterMs=500 printed=1")
    monkeypatch.setattr(engine, "GROUP_PAD", 0.0)
    monkeypatch.setattr(engine, "SUBGROUP_PAD", 0.0)
    # the small notes of a printed sheet at their printed size, close to their note (review 2): set to the style's
    monkeypatch.setattr(engine, "PRINT_CUE", layout.GRACE_SCALE)
    monkeypatch.setattr(layout, "PRINT_GRACE_GAP", layout.GRACE_GAP)
    # the room of the columns by time, as before (a printed sheet's own room: test_sheet_printed_engine6)
    assert engine.render_frames(plain).svg == engine.render_frames(printed, engine.Options(print_room=False)).svg
