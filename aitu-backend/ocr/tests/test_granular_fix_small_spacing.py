"""The clef changes at their printed place (3B.4.10): ``layout.build`` carries the clef boxes, ``drawing.clefs_placed`` moves a clef among the
columns that hold no head of its pentagrama, ``draw(clef_place=)`` / ``CLEF_PLACE`` (off by default). CPU only."""

import json

from aitu_ocr import drawing as D
from aitu_ocr.annotation import Column, Mark, parse
from lab.granular.fix.spacing import layout as LY

#: line 2: c1 (both hands), 3: c2, 4: the clef of L, 5: c3 (U only), 6: c4 (U only), 7: bar (0-based text lines). No later column holds a head of L: the
#: engine draws such a clef after the last column its frame reaches (the only clefs whose place in the text changes the drawing).
READ = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:1\nU: E5:4\nclef L treble\nU: G5:4\nU: C5:4\nbar\n"
#: the clef written after c3 (line 5): c3 is line 4, c4 line 6
READ_AFTER = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:1\nU: E5:4\nU: G5:4\nclef L treble\nU: C5:4\nbar\n"
#: c4 holds a head of L
READ_L4 = READ.replace("U: C5:4\nbar", "U: C5:4 L: C4:1\nbar")


def head(line, part, name, x0, x1):
    return {"line": line, "part": part, "unit": 0, "head": 0, "name": name, "id": "h", "box": [x0, 0, x1, 24], "est": False}


def boxes(clef_line, clef_x0, clef_x1, c3_line=5, c3_L=False, c4_L=False):
    """c1 (line 2, x 60), c2 (line 3, x 120), c3 (x 182, U only; ``c3_L``: and a head of L), c4 (x 242, U only; ``c4_L``: and a head of L)"""
    hs = [head(2, "U", "C5", 48, 72), head(2, "L", "C3", 48, 72), head(3, "U", "E5", 108, 132), head(c3_line, "U", "G5", 170, 194), head(c3_line + 1, "U", "C5", 230, 254)]
    if c3_L:
        hs.append(head(c3_line, "L", "E3", 170, 194))
    if c4_L:
        hs.append(head(c3_line + 1, "L", "C4", 230, 254))
    return {"crop": "t", "heads": hs, "marks": [{"line": clef_line, "kind": "clef", "id": 1, "box": [clef_x0, 0, clef_x1, 60], "est": False}, {"line": 7, "kind": "bar", "id": 1, "box": [290, 0, 294, 100], "est": False}]}


def order(ann) -> list[str]:
    ann = parse(ann) if isinstance(ann, str) else ann
    return ["clef" if isinstance(x, Mark) and x.kind == "clef" else "col" if isinstance(x, Column) else x.kind for x in ann.lines]


def test_layout_carries_the_clefs():
    lay = LY.build(READ, boxes(4, 160, 200))
    assert lay["clefs"] == [{"line": 4, "staff": "L", "x0": 160.0, "x1": 200.0}]
    assert [c["line"] for c in lay["columns"]] == [2, 3, 5, 6]  # the existing keys are unchanged


def test_clef_over_a_column_without_head_of_its_pentagrama_goes_after_it():
    lay = LY.build(READ, boxes(4, 160, 200))  # the clef's box covers c3 (170-194)
    (a,) = D.clefs_placed([READ], lay)
    assert order(a) == ["col", "col", "col", "clef", "col", "bar"]
    assert [c.line for c in a.columns] == [3, 4, 6, 7]  # the columns keep their order and their lines
    assert order(READ) == ["col", "col", "clef", "col", "col", "bar"]  # the reading itself is not changed


def test_clef_left_of_the_column_stays():
    lay = LY.build(READ, boxes(4, 120, 165))
    (a,) = D.clefs_placed([READ], lay)
    assert order(a) == ["col", "col", "clef", "col", "col", "bar"]


def test_a_column_with_a_head_of_the_pentagrama_never_crosses_the_clef():
    lay = LY.build(READ_L4, boxes(4, 160, 260, c4_L=True))  # the clef covers c3 and c4, c4 holds a head of L
    (a,) = D.clefs_placed([READ_L4], lay)
    assert order(a) == ["col", "col", "col", "clef", "col", "bar"]
    text = READ.replace("U: G5:4\n", "U: G5:4 L: E3:1\n")  # c3 holds one
    lay = LY.build(text, boxes(4, 160, 260, c3_L=True))
    (a,) = D.clefs_placed([text], lay)
    assert order(a) == ["col", "col", "clef", "col", "col", "bar"]


def test_a_clef_passes_every_column_it_covers_but_never_a_bar():
    lay = LY.build(READ, boxes(4, 160, 290))
    (a,) = D.clefs_placed([READ], lay)
    assert order(a) == ["col", "col", "col", "col", "clef", "bar"]


def test_clef_written_after_a_column_printed_right_of_it_goes_before():
    lay = LY.build(READ_AFTER, boxes(5, 100, 160, c3_line=4))  # the clef box ends left of c3's heads (170)
    (a,) = D.clefs_placed([READ_AFTER], lay)
    assert order(a) == ["col", "col", "clef", "col", "col", "bar"]
    lay = LY.build(READ_AFTER, boxes(5, 160, 230, c3_line=4))  # it covers c3: stays after it
    (a,) = D.clefs_placed([READ_AFTER], lay)
    assert order(a) == ["col", "col", "col", "clef", "col", "bar"]


def test_without_clef_boxes_nothing_moves():
    lay = LY.build(READ, boxes(4, 160, 200))
    lay.pop("clefs")
    ann = parse(READ)
    assert D.clefs_placed([ann], lay)[0] is ann
    assert D.clefs_placed([READ], None) == [READ]


def clef_x(d) -> float:
    from aitu_backend.sheet.engrave import frames as E
    from aitu_backend.sheet.engrave.glyphs import box

    eng = E.draw(E.plan(d.sheet, D._options(d.width, d.places)))
    (x,) = [p.data[1] + (box(p.data[0]).left + box(p.data[0]).right) * p.data[3] / 2 for s in eng.systems for p in s.prims if p.kind == "g" and "ClefChange" in str(p.data[0])]
    return x


def head_x(d, name_midi: int) -> float:
    (x,) = [v[0] for k, v in d.heads.items() if k[1] == name_midi and k[2] == 1]
    return x


def test_switch_off_is_the_same_drawing_and_on_puts_the_clef_after_the_column():
    lay = LY.build(READ, boxes(4, 160, 200))
    assert D.CLEF_PLACE is False
    off = D.draw(READ, layout=lay)
    assert off.error is None and off.svg
    assert D.draw(READ, layout=lay, clef_place=False).svg == off.svg
    assert D.draw(READ).svg == D.draw(READ, layout=None, clef_place=True).svg  # no layout: no switch
    on = D.draw(READ, layout=lay, clef_place=True)
    assert on.error is None and on.svg != off.svg
    g5 = 79
    assert clef_x(off) < head_x(off, g5)  # off: the clef before c3
    assert head_x(on, g5) < clef_x(on)  # the column is drawn before the clef
    D.CLEF_PLACE = True
    try:
        assert D.draw(READ, layout=lay).svg == on.svg
    finally:
        D.CLEF_PLACE = False


def test_switch_on_changes_nothing_when_the_clef_stays():
    lay = LY.build(READ, boxes(4, 120, 165))
    assert D.draw(READ, layout=lay, clef_place=True).svg == D.draw(READ, layout=lay).svg


def test_switch_on_keeps_the_column_at_its_printed_x_better():
    """the clef pushed the column right by its own width; after it the column stands at its place (the heads' x error against the print)"""
    from lab.granular.fix.spacing import measure as M

    b = boxes(4, 160, 200)
    lay = LY.build(READ, b)
    errs = {}
    for on in (False, True):
        D.CLEF_PLACE = on
        try:
            errs[on] = M.crop_stats(M.positions(READ, b, lay))["mean_all"]
        finally:
            D.CLEF_PLACE = False
    assert errs[True] <= errs[False] + 1e-9
