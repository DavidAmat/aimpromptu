"""3B.4.17 alignment and the symmetry of grupos: the stem-side geometry (``fix.columns.geom``), the reader's columns from the stem side
(``COLUMNS_STEM``, ``VOICES``, ``SECOND_CHAIN``), the layout's ``STEM_X`` / ``COLUMN_X``, the drawing's ``TUCK_SIGN_LEDGER`` and the symmetry count.
Small hand-built scenes and readings (no image, no model); every switch is restored after a test."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aitu_ocr import drawing as D  # noqa: E402
from aitu_ocr.annotation import parse, write  # noqa: E402
from lab.granular.fix.columns import count as CN  # noqa: E402
from lab.granular.fix.columns import flags as FL  # noqa: E402
from lab.granular.fix.columns import geom as G  # noqa: E402
from lab.granular.fix.spacing import layout as LY  # noqa: E402
from lab.granular.reader import columns as RC  # noqa: E402
from lab.granular.reader import read as R  # noqa: E402
from test_granular_reader_read import SB, lines, rd  # noqa: E402


@pytest.fixture(autouse=True)
def _restore():
    old = (R.COLUMNS_STEM, RC.VOICES, RC.SECOND_CHAIN, LY.STEM_X, LY.COLUMN_X, LY.GRUPO_MIN, D.TUCK_SIGN_LEDGER)
    yield
    R.COLUMNS_STEM, RC.VOICES, RC.SECOND_CHAIN, LY.STEM_X, LY.COLUMN_X, LY.GRUPO_MIN, D.TUCK_SIGN_LEDGER = old


def box(cx, w=28.0):
    return [cx - w / 2, 0.0, cx + w / 2, 20.0]


# ------------------------------------------------------------------------------------------------ 1. geom


def test_up_stem_chord_with_the_upper_head_of_a_second_on_the_right():
    bs = [box(100), box(100), box(128)]  # C, E and the upper head of a second F printed right of the stem
    assert G.normal_heads(bs, True) == [0, 1]
    assert G.displaced_heads(bs, True) == [2]
    assert G.anchor(bs, True) == pytest.approx(100.0)
    assert G.anchor(bs, None) == pytest.approx(100.0)  # no stem: as an up stem


def test_down_stem_chord_with_a_head_on_the_left():
    bs = [box(72), box(100), box(100)]
    assert G.normal_heads(bs, False) == [1, 2]
    assert G.displaced_heads(bs, False) == [0]
    assert G.anchor(bs, False) == pytest.approx(100.0)
    assert G.anchor(bs, True) == pytest.approx(72.0)  # the same heads read as an up stem: the leftmost is the side


def test_no_displacement_and_a_single_head():
    bs = [box(100), box(104), box(100)]  # off by 4 px: far less than half a head
    assert G.normal_heads(bs, True) == [0, 1, 2] and G.displaced_heads(bs, False) == []
    assert G.anchor(bs, True) == pytest.approx((100 + 104 + 100) / 3)
    assert G.normal_heads([box(50)], False) == [0] and G.anchor([box(50)], False) == pytest.approx(50.0)
    assert G.normal_heads([], True) == [] and G.anchor([], True) is None


def test_stem_up():
    assert (G.stem_up("up"), G.stem_up("dn"), G.stem_up(None)) == (True, False, None)


# ------------------------------------------------------------------------------------------------ 2. reader


def grupo_over_chord() -> SB:
    """3B.4.17 geometry (schubert p0132-like): a right-hand grupo A5 G5 F5, the left hand's chord C4 E4 F4 (up stem, F4 printed right of the stem)
    under it: A5 overlaps C4/E4 by 18 of 28 px, the displaced F4 overlaps G5 by 21 of 28."""
    sb = SB()
    a, g, f = sb.head(1212, 10), sb.head(1253, 9), sb.head(1312.5, 8)
    sb.grupo([([a], True, 0, 2), ([g], True, 2, 2), ([f], True, 2, 0)])
    c, e, f4 = sb.head(1222, 10, pent=1), sb.head(1222, 12, pent=1), sb.head(1246, 13, pent=1)
    sb.fig([c, e, f4], 4, up=True)
    return sb


def test_the_displaced_head_of_a_chord_places_it_only_with_columns_stem_off():
    R.COLUMNS_STEM = False
    assert lines(grupo_over_chord()) == ["U: A5:16 up b1", "U: G5:16 up b1 L: C4,E4,F4:4 up", "U: F5:16 up b1"]
    R.COLUMNS_STEM = True
    assert lines(grupo_over_chord()) == ["U: A5:16 up b1 L: C4,E4,F4:4 up", "U: G5:16 up b1", "U: F5:16 up b1"]


def _unit(up, specs):
    """a read._U with heads (cx, place)"""
    hs = [R._H(id=f"h{i}", box=box(cx), pent=0, staff="U", place=pl, small=False, hollow=None, est=False) for i, (cx, pl) in enumerate(specs)]
    return R._U(uid=0, kind="figura", staff="U", pent=0, heads=hs, up=up)


def test_stem_heads_of_a_reader_unit():
    up = _unit(True, [(100, 0), (100, 2), (128, 3)])  # the head of the second (3 next to 2) is right of an up stem
    assert [h.id for h in RC.stem_heads(up)] == ["h0", "h1"] and RC.stem_cx(up) == pytest.approx(100.0)
    dn = _unit(False, [(72, 0), (100, 1), (100, 3)])
    assert [h.id for h in RC.stem_heads(dn)] == ["h1", "h2"]
    far = _unit(True, [(100, 0), (128, 2)])  # far but no second: nothing moved across the stem
    assert len(RC.stem_heads(far)) == 2
    assert len(RC.stem_heads(_unit(True, [(100, 0)]))) == 1


def voices_scene() -> SB:
    """two voices of one pentagrama, opposite stems, printed shifted: the heads overlap by 0.3 of a head (not a second: places 4 and 9)"""
    sb = SB()
    a, b = sb.head(300, 4), sb.head(300 + 28 * 0.7, 9)
    sb.fig([a], 4, up=True)
    sb.fig([b], 4, up=False)
    return sb


def test_voices_shifted_are_one_column_on_two_off():
    R.COLUMNS_STEM = True
    RC.VOICES = True
    assert lines(voices_scene()) == ["U: B4:4 up G5:4 dn"]
    RC.VOICES = False
    assert lines(voices_scene()) == ["U: B4:4 up", "U: G5:4 dn"]


def test_voices_with_a_smaller_overlap_stay_two_columns():
    R.COLUMNS_STEM = True
    RC.VOICES = True
    sb = SB()
    a, b = sb.head(300, 4), sb.head(300 + 28 * 0.9, 9)  # overlap 0.1 of a head: at most VOICE_OVERLAP
    sb.fig([a], 4, up=True)
    sb.fig([b], 4, up=False)
    assert lines(sb) == ["U: B4:4 up", "U: G5:4 dn"]


def chain_scene() -> SB:
    """a second side by side (D5 up, G5... places 10 and 9, opposite stems) and a third unit under the lower one: it overlaps the lower head of the second
    by a whole head and is linked to it (rule b), not to the upper one"""
    sb = SB()
    a, b, c = sb.head(300, 10), sb.head(328, 9), sb.head(328, 6)
    sb.fig([a], 4, up=True)
    sb.fig([b], 4, up=False)
    sb.fig([c], 4, up=True)
    return sb


def test_second_chain_links_the_unit_linked_to_one_head_of_a_second_to_the_other():
    R.COLUMNS_STEM = True
    RC.SECOND_CHAIN = True
    assert lines(chain_scene()) == ["U: D5:4 up G5:4 dn A5:4 up"]
    RC.SECOND_CHAIN = False
    assert lines(chain_scene()) == ["U: G5:4 dn A5:4 up", "U: D5:4 up"]


# ------------------------------------------------------------------------------------------------ 3. layout


def head(line, part, unit, h, name, cx):
    return {"line": line, "part": part, "unit": unit, "head": h, "name": name, "id": "h", "box": [cx - 12, 0, cx + 12, 24], "est": False}


def xs(lay):
    return {c["line"]: c["x"] for c in lay["columns"]}


def test_stem_x_drops_the_displaced_head_of_the_column_x():
    txt = "ann 1\nctx U=treble L=bass key=0\nU: C5,D5:4 up\n"  # D5 (a second above C5) printed right of the stem
    boxes = {"crop": "t", "heads": [head(2, "U", 0, 0, "C5", 100), head(2, "U", 0, 1, "D5", 128)], "marks": []}
    LY.STEM_X = False
    assert xs(LY.build(txt, boxes))[2] == pytest.approx(114.0)
    LY.STEM_X = True
    assert xs(LY.build(txt, boxes))[2] == pytest.approx(100.0)
    assert LY.build(txt, boxes)["columns"][0]["x1"] == pytest.approx(112.0)  # the span x0/x1 keeps the heads that are not displaced
    assert LY._displaced(parse(txt), boxes) == {(2, "U", 0, 1)}


def test_stem_x_keeps_a_head_that_is_far_but_not_a_second():
    txt = "ann 1\nctx U=treble L=bass key=0\nU: C5,E5:4 up\n"  # E5 is no second of C5: nothing moved across the stem
    boxes = {"crop": "t", "heads": [head(2, "U", 0, 0, "C5", 100), head(2, "U", 0, 1, "E5", 128)], "marks": []}
    LY.STEM_X = True
    assert xs(LY.build(txt, boxes))[2] == pytest.approx(114.0)
    assert LY._displaced(parse(txt), boxes) == set()


CHORD_COL = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3,E3,G3:4\n"


def chord_col_boxes():
    return {"crop": "t", "marks": [], "heads": [head(2, "U", 0, 0, "C5", 200), head(2, "L", 0, 0, "C3", 100), head(2, "L", 0, 1, "E3", 100), head(2, "L", 0, 2, "G3", 100)]}


def test_column_x_heads_is_the_old_median_of_the_heads():
    LY.COLUMN_X = "heads"
    assert xs(LY.build(CHORD_COL, chord_col_boxes()))[2] == pytest.approx(100.0)  # [200, 100, 100, 100]


def test_column_x_units_weighs_a_chord_as_one_unit():
    LY.COLUMN_X = "units"
    assert xs(LY.build(CHORD_COL, chord_col_boxes()))[2] == pytest.approx(150.0)  # median of [200, 100]


GRUPO3 = "ann 1\nctx U=treble L=bass key=0\nU: C5:16 up b1\nU: D5:16 up b1 L: C3,E3,G3:4\nU: E5:16 up b1\n"


def grupo3_boxes():
    return {"crop": "t", "marks": [], "heads": [head(2, "U", 0, 0, "C5", 100), head(3, "U", 0, 0, "D5", 200), head(3, "L", 0, 0, "C3", 120),
                                                  head(3, "L", 0, 1, "E3", 120), head(3, "L", 0, 2, "G3", 120), head(4, "U", 0, 0, "E5", 300)]}


def test_column_x_grupo_takes_the_member_of_a_grupo_of_three():
    b = grupo3_boxes()
    LY.COLUMN_X = "heads"
    assert xs(LY.build(GRUPO3, b))[3] == pytest.approx(120.0)  # [200, 120, 120, 120]
    LY.COLUMN_X = "units"
    assert xs(LY.build(GRUPO3, b))[3] == pytest.approx(160.0)
    LY.COLUMN_X = "grupo"
    got = xs(LY.build(GRUPO3, b))
    assert got[3] == pytest.approx(200.0)  # the grupo member's x, not the chord's
    assert got[2] == pytest.approx(100.0) and got[4] == pytest.approx(300.0)  # columns without other units are untouched


def test_column_x_grupo_ignores_a_grupo_of_fewer_than_grupo_min_members():
    txt = "ann 1\nctx U=treble L=bass key=0\nU: C5:16 up b1\nU: D5:16 up b1 L: C3,E3,G3:4\n"  # a grupo of two
    b = grupo3_boxes()
    b["heads"] = b["heads"][:-1]
    LY.COLUMN_X = "grupo"
    assert LY.GRUPO_MIN == 3
    assert xs(LY.build(txt, b))[3] == pytest.approx(160.0)  # as "units"
    LY.GRUPO_MIN = 2
    assert xs(LY.build(txt, b))[3] == pytest.approx(200.0)


# ------------------------------------------------------------------------------------------------ 4. drawing


def test_tuck_hits_filters_ledger_sign_only_with_the_switch(monkeypatch):
    calls = []

    def fake(eng, white=0.0, more=False):
        calls.append((white, more))
        return [("ledger-sign", 0, 1.0, 2.0), ("sign-head", 0, 3.0, 2.0)] if more else [("ledger-sign", 0, 4.0, 2.0), ("sign-sign", 0, 5.0, 2.0)]

    monkeypatch.setattr(D, "overlaps", fake)
    D.TUCK_SIGN_LEDGER = False
    assert [h[0] for h in D._tuck_hits(object())] == ["ledger-sign", "sign-head", "ledger-sign", "sign-sign"]
    D.TUCK_SIGN_LEDGER = True
    assert [h[0] for h in D._tuck_hits(object())] == ["sign-head", "sign-sign"]
    assert (0.0, True) in calls and (D.TUCK_WHITE, False) in calls


# ------------------------------------------------------------------------------------------------ 5. symmetry


SYM_TXT = "ann 1\nctx U=treble L=bass key=0\nU: C5:16 up b1\nU: D5:16 up b1\nU: E5:16 up b1\n"


def sym_boxes(cxs=(100, 200, 300)):
    return {"crop": "t", "marks": [], "heads": [head(2 + i, "U", 0, 0, n, x) for i, (n, x) in enumerate(zip(("C5", "D5", "E5"), cxs))]}


def sym_rows(drawn):
    return [{"line": 2 + i, "part": "U", "unit": 0, "head": 0, "drawn": x} for i, x in enumerate(drawn)]


def test_symmetry_broken_when_printed_equal_and_drawn_unequal():
    ann = parse(SYM_TXT)
    out = CN.symmetry(ann, sym_boxes(), sym_rows((100, 160, 300)))
    assert len(out) == 1 and out[0]["broken"] is True
    assert out[0]["printed"] == pytest.approx([100 / 24, 100 / 24], abs=1e-3) and out[0]["drawn"] == pytest.approx([60, 140])


def test_symmetry_not_broken_when_drawn_equal_and_no_rows():
    ann = parse(SYM_TXT)
    out = CN.symmetry(ann, sym_boxes(), sym_rows((100, 201, 302)))
    assert len(out) == 1 and out[0]["broken"] is False  # drawn gaps 101 and 101
    out = CN.symmetry(ann, sym_boxes(), None)
    assert len(out) == 1 and out[0]["drawn"] is None and out[0]["broken"] is False


def test_symmetry_skips_a_triple_printed_unequal():
    ann = parse(SYM_TXT)
    assert CN.symmetry(ann, sym_boxes((100, 200, 330)), sym_rows((100, 160, 300))) == []


def test_flags_set_and_unset_every_switch():
    FL.set_flags(True)
    assert (R.COLUMNS_STEM, LY.STEM_X, LY.COLUMN_X, D.TUCK_SIGN_LEDGER) == (True, True, "grupo", True)
    FL.set_flags(False)
    assert (R.COLUMNS_STEM, LY.STEM_X, LY.COLUMN_X, D.TUCK_SIGN_LEDGER) == (False, False, "heads", False)
