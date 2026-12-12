"""The spacing of the rendering (3B.4.6): ``fit_places`` of the engine, ``places_of`` and ``layout.build``, the measure and the rules of ``lab/granular/fix/spacing``.

CPU only; the one test on real data reads a crop of the base (granular val)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from aitu_backend.sheet.engrave import layout as EL
from aitu_backend.sheet.engrave.layout import Prim
from aitu_ocr import drawing as D
from aitu_ocr.second_pass import second_pass
from lab.granular.fix.spacing import layout as LY
from lab.granular.fix.spacing import measure as M
from lab.granular.fix.spacing import rules as R

READINGS = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4/gval/reader")

TWO = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:4\nU: E5:4\nbar\n"  # lines 2, 3 and the bar on line 4


def head(line, part, unit, h, name, x0, x1):
    return {"line": line, "part": part, "unit": unit, "head": h, "name": name, "id": "h", "box": [x0, 0, x1, 24], "est": False}


def boxes_two(x_c1=60.0, x_c2=180.0):
    """boxes of TWO: three heads in 2 columns (centres x_c1 and x_c2)"""
    return {"crop": "t", "heads": [head(2, "U", 0, 0, "C5", x_c1 - 12, x_c1 + 12), head(2, "L", 0, 0, "C3", x_c1 - 12, x_c1 + 12), head(3, "U", 0, 0, "E5", x_c2 - 12, x_c2 + 12)], "marks": [{"line": 4, "kind": "bar", "id": None, "box": [x_c2 + 40, 0, x_c2 + 44, 100], "est": False}]}


# ------------------------------------------------------------------ fit_places

def test_fit_places_exact_when_feasible():
    assert EL.fit_places([0.0, 3.0, 5.0], [1, 1, 1], [1.0, 1.0]) == pytest.approx([0.0, 3.0, 5.0])


def test_fit_places_order_and_min_gaps_kept():
    xs = EL.fit_places([5.0, 4.0, 4.5, 9.0, 1.0], [1, 1, 1, 1, 1], [1.0, 0.5, 2.0, 0.75])
    for a, b, g in zip(xs, xs[1:], [1.0, 0.5, 2.0, 0.75]):
        assert b - a >= g - 1e-9


def test_fit_places_tight_run_centred_on_the_mean_of_its_targets():
    xs = EL.fit_places([0.0, 0.2, 0.4], [1, 1, 1], [1.0, 1.0])
    assert xs[1] - xs[0] == pytest.approx(1.0) and xs[2] - xs[1] == pytest.approx(1.0)
    assert sum(xs) / 3 == pytest.approx((0.0 + 0.2 + 0.4) / 3)


def test_fit_places_weight_pulls():
    xs = EL.fit_places([0.0, 0.0], [1.0, 1e6], [1.0])  # the heavy one stays at its target
    assert xs[1] == pytest.approx(0.0, abs=1e-3) and xs[0] == pytest.approx(-1.0, abs=1e-3)


# ------------------------------------------------------------------ layout.build, places_of

def test_layout_build():
    lay = LY.build(TWO, boxes_two())
    cols = {c["line"]: c for c in lay["columns"]}
    assert set(cols) == {2, 3}
    assert cols[2]["x"] == pytest.approx(60.0) and cols[3]["x"] == pytest.approx(180.0)
    assert cols[2]["x0"] == pytest.approx(48.0) and cols[2]["x1"] == pytest.approx(72.0)
    assert lay["bars"] == [{"line": 4, "x0": 220.0, "x1": 224.0}]


def test_layout_build_skips_estimated_heads_and_splits_graces():
    t = "ann 1\nctx U=treble L=bass key=0\nU: D5:16 up b2 gr\nU: E5:4\nbar\n"
    b = {"heads": [head(2, "U", 0, 0, "D5", 10, 20), head(3, "U", 0, 0, "E5", 90, 114)]}
    b["heads"].append(dict(head(3, "U", 0, 0, "E5", 0, 5), est=True))
    lay = LY.build(t, b)
    cols = {c["line"]: c for c in lay["columns"]}
    assert cols[2]["x"] is None and cols[2]["graces"] == {"U": 15.0}
    assert cols[3]["x"] == pytest.approx(102.0) and cols[3]["graces"] == {}


def test_places_of_hand_written():
    res = second_pass([TWO])
    lay = {"space": 24.0, "columns": [{"line": 2, "x": 48.0, "graces": {}}, {"line": 3, "x": 96.0, "graces": {}}], "bars": [{"line": 4, "x0": 150.0}]}
    place, grace, bars = D.places_of([TWO], res.note_of, res.sheet, lay)
    f = sorted(place)
    assert len(f) == 2 and grace == {}
    assert place[f[0]] == pytest.approx(2.0 - EL.HEAD_W / 2) and place[f[1]] == pytest.approx(4.0 - EL.HEAD_W / 2)
    assert list(bars.values()) == [pytest.approx(150.0 / 24)]


def test_places_of_a_column_without_a_layout_has_no_place():
    res = second_pass([TWO])
    lay = {"space": 24.0, "columns": [{"line": 3, "x": 96.0, "graces": {}}], "bars": []}
    place, _, _ = D.places_of([TWO], res.note_of, res.sheet, lay)
    assert len(place) == 1


def test_draw_without_layout_is_unchanged():
    a = D.draw(TWO)
    assert a.svg and a.error is None
    assert D.draw(TWO, layout=None).svg == a.svg
    assert D.render(second_pass([TWO]).sheet).svg == a.svg
    assert a.heads is None


def test_draw_with_layout_keeps_the_proportions():
    d = D.draw(TWO, layout=LY.build(TWO, boxes_two()))
    assert d.error is None and d.heads
    xs = sorted(v[0] for v in d.heads.values())
    assert xs[-1] - xs[0] == pytest.approx(5.0, abs=0.05)  # 120 px = 5 staff spaces


# ------------------------------------------------------------------ measure, rules

def test_positions_and_stats_on_a_crafted_reading():
    b = boxes_two()
    lay = LY.build(TWO, b)
    today = M.crop_stats(M.positions(TWO, b))
    with_lay = M.crop_stats(M.positions(TWO, b, lay))
    assert today["heads"] == with_lay["heads"] == 3 and with_lay["missing"] == 0
    assert with_lay["mean_all"] < 0.05 and with_lay["order"] == 0
    assert today["mean_all"] > with_lay["mean_all"]  # the print has 5 spaces between the columns; the engine's gap is another
    assert with_lay["span"] == pytest.approx(1.0, abs=0.02)


def test_crop_stats_numbers():
    rows = [
        {"line": 2, "part": "U", "unit": 0, "head": 0, "name": "C5", "col": 0, "grace": False, "orig": 1.0, "drawn": 2.0},
        {"line": 3, "part": "U", "unit": 0, "head": 0, "name": "D5", "col": 1, "grace": False, "orig": 3.0, "drawn": 4.0},
        {"line": 4, "part": "U", "unit": 0, "head": 0, "name": "E5", "col": 2, "grace": False, "orig": 5.0, "drawn": 6.5},
        {"line": 5, "part": "U", "unit": 0, "head": 0, "name": "F5", "col": 3, "grace": True, "orig": 6.0, "drawn": None},
    ]
    s = M.crop_stats(rows)
    assert s["heads"] == 4 and s["missing"] == 1 and s["offset"] == pytest.approx(1.0)
    assert s["mean_all"] == pytest.approx(0.5 / 3, abs=1e-3) and s["max_all"] == pytest.approx(0.5) and s["n_grace"] == 0
    assert s["order"] == 0 and s["span"] == pytest.approx(4.5 / 4.0)


def test_column_order_flags_a_column_drawn_before_one_that_stands_left_of_it():
    rows = [
        {"line": 2, "col": 0, "grace": False, "orig": 5.0, "drawn": 1.0},
        {"line": 3, "col": 1, "grace": False, "orig": 2.0, "drawn": 3.0},
        {"line": 4, "col": 2, "grace": False, "orig": 2.1, "drawn": 5.0},  # 0.1 back: within the tolerance
    ]
    pairs = M.column_order(rows)
    assert [(p["a"], p["b"]) for p in pairs] == [(2, 3)]


def test_check_without_boxes_is_empty():
    assert R.check({}, TWO, None) == []


def test_check_flags_columns_out_of_order():
    b = boxes_two(x_c1=300.0, x_c2=60.0)  # the second column stands left of the first in the print
    found = R.check({}, TWO, b)
    assert {v["rule"] for v in found} >= {"rendering-order"}
    assert all({"rule", "detail", "where"} <= set(v) for v in found)
    assert set(R.RULES) == {"rendering-order", "rendering-position", "rendering-puntillo-over-head"}


def test_check_quiet_on_a_good_reading():
    assert R.check({}, TWO, boxes_two()) == []


def _fake_eng(heads, dots):
    prims = [Prim("g", 1, ("noteheadBlack", x, y, 1.0, 0.0), "nh", ref) for ref, x, y in heads] + [Prim("e", 1, (x, y, 0.2)) for x, y in dots]
    return SimpleNamespace(systems=[SimpleNamespace(top=0.0, bass_top=10.0, extra_top=None, extra2_top=None, prims=prims)])


def test_dots_over_heads_on_a_fake_engraving():
    w = EL.HEAD_W
    ok = _fake_eng([("0:72", 1.0, 1.5), ("1:74", 5.0, 1.0)], [(1.0 + w + 0.5, 1.5)])
    assert R.dots_over_heads(ok) == []
    bad = _fake_eng([("0:72", 1.0, 1.5), ("1:74", 2.0, 1.0)], [(1.0 + w + 0.5, 1.5)])  # the next head stands on the dot
    found = R.dots_over_heads(bad)
    assert len(found) == 1 and found[0]["system"] == 0


@pytest.mark.skipif(not READINGS.exists(), reason="base4 absent")
def test_positions_on_a_real_crop_layout_beats_today():
    name = "beethoven__piano-compositions-i__p0088__l4__c1"
    t, b = (READINGS / f"{name}.ann").read_text(), json.loads((READINGS / f"{name}.boxes.json").read_text())
    lay = LY.build(t, b)
    today, with_lay = M.crop_stats(M.positions(t, b)), M.crop_stats(M.positions(t, b, lay))
    assert with_lay["heads"] == today["heads"] > 10 and with_lay["missing"] == 0
    assert with_lay["mean_all"] < today["mean_all"] and with_lay["mean_all"] < 0.1


@pytest.mark.skipif(not READINGS.exists(), reason="base4 absent")
def test_a_placed_drawing_stays_on_one_line():
    # the engine's line breaker broke this crop in two at its natural width (the printed room after the last column is smaller than
    # the others'): the heads of the second line fell on the x of the first (mean error 6.26, 3 columns out of order)
    name = "chopin__archive__etudes__p0126__l4__c1"
    t, b = (READINGS / f"{name}.ann").read_text(), json.loads((READINGS / f"{name}.boxes.json").read_text())
    st = M.crop_stats(M.positions(t, b, LY.build(t, b)))
    assert st["mean_all"] < 0.2 and st["order"] == 0


def test_overlap_count_and_subset_table():
    lay = LY.build(TWO, boxes_two())
    assert M.overlap_count(TWO) == 0 and M.overlap_count(TWO, lay) == 0
    r = M.measure_crop(TWO, boxes_two(), lay)
    assert r["today"]["overlaps"] == 0 and r["layout"]["overlaps"] == 0
    rows = [{"crop": "a", **r}, {"crop": "b", **r}]
    text = M.summarize(rows, "x", {"a": "seen", "b": "unseen"})
    assert "ink overlaps (total)" in text and "| seen | 1 |" in text and "| unseen | 1 |" in text


def test_load_subsets(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("crop,seen,x\na,yes,1\nb,no,2\n")
    assert M.load_subsets(p) == {"a": "seen", "b": "unseen"}


# ------------------------------------------------------------------ overlaps(more=True), tucked_needs, Places

def test_overlaps_more_finds_a_puntillo_on_a_head_and_the_default_is_unchanged():
    w = EL.HEAD_W
    eng = _fake_eng([("0:72", 1.0, 1.5), ("1:74", 2.0, 1.0)], [(1.0 + w + 0.5, 1.5)])
    assert [o[0] for o in D.overlaps(eng, more=True)] == ["dot-head"]
    assert D.overlaps(eng) == []
    ok = _fake_eng([("0:72", 1.0, 1.5), ("1:74", 5.0, 1.0)], [(1.0 + w + 0.5, 1.5)])
    assert D.overlaps(ok, more=True) == []
    # a puntillo drawn as a glyph too
    glyph = _fake_eng([("1:74", 2.0, 1.0)], [])
    glyph.systems[0].prims.append(Prim("g", 1, ("augmentationDot", 2.5, 1.0, 1.0, 0.0), "", ""))
    assert any(o[0] == "dot-head" for o in D.overlaps(glyph, more=True)) and D.overlaps(glyph) == []


def test_places_unpacks_as_a_three_tuple():
    res = second_pass([TWO])
    places = D.places_of([TWO], res.note_of, res.sheet, LY.build(TWO, boxes_two()))
    place, grace, bars = places
    assert isinstance(places, D.Places) and isinstance(place, dict) and isinstance(grace, dict) and isinstance(bars, dict)
    assert len(places) == 3 and hasattr(places, "need")


def test_tucked_needs_none_when_the_print_is_wider_than_the_engine(monkeypatch):
    monkeypatch.setattr(D, "PLACE_TUCK", False)
    res = second_pass([TWO])
    places = D.places_of([TWO], res.note_of, res.sheet, LY.build(TWO, boxes_two()))  # 5 staff spaces between the columns
    assert D.tucked_needs(res.sheet, places) is None


def _width_and_overlaps(text, lay):
    from aitu_backend.sheet.engrave import frames as E

    res = second_pass([text])
    out = D.render(res.sheet, places=D.places_of([text], res.note_of, res.sheet, lay))
    assert out.error is None
    eng = E.draw(E.plan(res.sheet, D._options(out.width, out.places)))
    return out.width, len(D.overlaps(eng, more=True))


PDEV = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4/pdev/reader")


@pytest.mark.skipif(not PDEV.exists(), reason="base4 pdev absent")
def test_tucked_needs_on_a_dense_crop_is_narrower_with_no_new_overlap(monkeypatch):
    name = "chopin__archive__etudes__p0095__l5__c1"
    t, b = (PDEV / f"{name}.ann").read_text(), json.loads((PDEV / f"{name}.boxes.json").read_text())
    lay = LY.build(t, b)
    monkeypatch.setattr(D, "PLACE_TUCK", False)
    w0, ov0 = _width_and_overlaps(t, lay)
    monkeypatch.setattr(D, "PLACE_TUCK", True)
    w1, ov1 = _width_and_overlaps(t, lay)
    assert w1 < w0 and ov1 <= ov0
