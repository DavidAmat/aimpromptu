"""3B.4.14 round 3: the head steps ``sameside`` (a second on one side of a stem), ``gap`` (a head between two staffs) and their chain, on small synthetic scenes (CPU)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular.fix.frame import gap, heads_chain, sameside

SP = 24
W = 400


def _staff(index, top):
    ys = [top + k * SP for k in range(5)]
    return {"index": index, "role": "upper" if index == 0 else "lower", "extra": None, "small": False, "x0": 0, "x1": W, "lines": [[0] + ys, [W] + ys]}


def _img(staffs):
    img = np.full((620, W), 255, np.uint8)
    for st in staffs:
        for y in st["lines"][0][1:]:
            cv2.line(img, (0, int(y)), (W - 1, int(y)), 0, 2)
    return img


def _head(i, x, y, pent, place, owner="figura", of="f0"):
    return {"id": i, "box": [x - 12.0, y - 12.0, x + 12.0, y + 12.0], "pentagrama": pent, "place": place, "hollow": False, "small": False, "score": 0.9, "owner": owner, "of": of, "why": None}


def _scene(heads, staffs, grupos=None, figuras=None):
    return {"heads": heads, "staffs": staffs, "grupos": grupos or [], "figuras": figuras or [], "adornos": [], "orphans": [], "alteraciones": [], "puntillos": [], "numeros": [], "trinos": [],
            "dropped": [], "params": {}}


def _y(place):  # staff 0: bottom line at y = 196, a half space = 12 px
    return 196.0 - 12.0 * place


def _second():
    """a figura of two heads stood one above the other on one side: places 7 and 6, the ink says the lower one is at 5"""
    st = [_staff(0, 100)]
    hs = [_head("h0", 200, _y(7), 0, 7), _head("h1", 200, _y(5), 0, 6)]
    sc = _scene(hs, st, figuras=[{"id": "f0", "box": [188, 100, 212, 200], "heads": ["h0", "h1"], "palo": None, "up": None, "figure": 4, "pentagrama": 0}])
    sc["alteraciones"] = [{"id": "al0", "box": [160, 130, 176, 160], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 6, "head": "h1", "score": 0.9}]
    return sc, _img(st)


def test_off_returns_the_scene_unchanged():
    sc, img = _second()
    ref = copy.deepcopy(sc)
    for mod in (sameside, gap, heads_chain):
        out, info = mod.apply(sc, img, on=False)
        assert out is sc and out == ref and info == {}
    sameside.ON = False
    try:
        out, info = sameside.apply(sc, img)
        assert out == ref and info == {}
    finally:
        sameside.ON = True


def test_second_on_one_side_moves_one_head_away():
    sc, img = _second()
    ref = copy.deepcopy(sc)
    new, info = sameside.apply(sc, img)
    assert sc == ref  # the input is never changed
    assert [(m["head"], m["old"], m["new"]) for m in info["moved"]] == [("h1", 6, 5)]
    h = {x["id"]: x for x in new["heads"]}
    assert (h["h0"]["place"], h["h1"]["place"]) == (7, 5)
    assert new["alteraciones"][0]["place"] == 5  # the sign of the moved head follows
    assert new["params"]["sameside"]["moved"] == info["moved"]


def test_second_with_a_close_cost_is_left():
    st = [_staff(0, 100)]
    hs = [_head("h0", 200, _y(7.5), 0, 7), _head("h1", 200, _y(5.5), 0, 6)]  # floats 7.5 and 5.5: moving either costs the same
    sc = _scene(hs, st, figuras=[{"id": "f0", "box": [188, 100, 212, 200], "heads": ["h0", "h1"], "palo": None, "up": None, "figure": 4, "pentagrama": 0}])
    new, info = sameside.apply(sc, _img(st))
    assert new == sc and info == {}


def test_two_sides_are_a_real_second():
    st = [_staff(0, 100)]
    hs = [_head("h0", 200, _y(7), 0, 7), _head("h1", 224, _y(6), 0, 6)]  # the lower on the other side of the stem: boxes overlap by a half at most
    sc = _scene(hs, st, figuras=[{"id": "f0", "box": [188, 100, 236, 200], "heads": ["h0", "h1"], "palo": None, "up": None, "figure": 4, "pentagrama": 0}])
    new, info = sameside.apply(sc, _img(st))
    assert new == sc and info == {}


def test_duplicate_middle_head_is_dropped():
    st = [_staff(0, 100)]
    hs = [_head("h0", 200, _y(7), 0, 7), _head("h1", 200, _y(6), 0, 6), _head("h2", 200, _y(5), 0, 5)]
    sc = _scene(hs, st, figuras=[{"id": "f0", "box": [188, 100, 212, 200], "heads": ["h0", "h1", "h2"], "palo": None, "up": None, "figure": 4, "pentagrama": 0}])
    sc["alteraciones"] = [{"id": "al0", "box": [160, 100, 176, 130], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 7, "head": "h1", "score": 0.9}]
    ref = copy.deepcopy(sc)
    new, info = sameside.apply(sc, _img(st))
    assert sc == ref
    assert [d["head"] for d in info["dropped"]] == ["h1"] and not info["moved"]
    assert [h["id"] for h in new["heads"]] == ["h0", "h2"]
    assert new["figuras"][0]["heads"] == ["h0", "h2"]
    assert new["alteraciones"][0]["head"] in ("h0", "h2", None)  # no sign points at a head that is gone
    assert new["dropped"][-1]["item"] == "h1"
    assert all("h1" not in (a.get("head"), *p["heads"]) for a in new["alteraciones"] for p in new["figuras"])


def test_duplicate_in_a_grupo_member_and_a_lone_head_is_kept():
    st = [_staff(0, 100)]
    hs = [_head("h0", 200, _y(7), 0, 7, "grupo", "g0"), _head("h1", 200, _y(6), 0, 6, "grupo", "g0"), _head("h2", 200, _y(5), 0, 5, "grupo", "g0")]
    g = {"id": "g0", "box": [180, 100, 220, 200], "pentagramas": [0], "members": [{"palo": None, "heads": ["h0", "h1", "h2"]}], "polys": []}
    sc = _scene(hs, st, grupos=[g])
    new, info = sameside.apply(sc, _img(st))
    assert new["grupos"][0]["members"][0]["heads"] == ["h0", "h2"]
    one = _scene([_head("h0", 200, _y(7), 0, 7)], st, figuras=[{"id": "f0", "box": [188, 100, 212, 200], "heads": ["h0"], "palo": None, "up": None, "figure": 4, "pentagrama": 0}])
    assert sameside.apply(one, _img(st)) == (one, {})


def _gap_scene(gap_pent=0):
    st = [_staff(0, 100), _staff(1, 400)]
    img = _img(st)
    # a beam of two members: the left one in the lower staff (place 5, y = 436: its bottom line is at 496), the right one a single head in the gap, 4 spaces below the upper staff
    h_low = _head("h0", 100, 436.0, 1, 5, "grupo", "g0")
    h_gap = _head("h1", 200, 300, gap_pent, -4, "grupo", "g0")
    g = {"id": "g0", "box": [80, 280, 220, 400], "pentagramas": sorted({1, gap_pent}), "members": [{"palo": None, "heads": ["h0"]}, {"palo": None, "heads": ["h1"]}], "polys": []}
    sc = _scene([h_low, h_gap], st, grupos=[g])
    sc["alteraciones"] = [{"id": "al0", "box": [170, 290, 186, 310], "kind": "bemol", "small": False, "parens": False, "pentagrama": gap_pent, "place": -4, "head": "h1", "score": 0.9}]
    return sc, img


def test_gap_head_goes_where_its_grupo_stands():
    from lab.granular.scene import ledger as LG
    from lab.granular.scene.ledger_posthoc import staffs_of
    from lab.granular.det.figuras import ink as I

    sc, img = _gap_scene()
    d = LG.decide(I.Ink(img, staffs_of(sc, W)), sc["heads"][1]["box"], 0)
    assert d is not None and d["pick"] is None  # a doubt: no ledger line reaches it
    ref = copy.deepcopy(sc)
    new, info = gap.apply(sc, img)
    assert sc == ref
    assert [(m["head"], m["old"], m["new"], m["why"]) for m in info["moved"]] == [("h1", 0, 1, "unit")]
    h = {x["id"]: x for x in new["heads"]}
    assert h["h1"]["pentagrama"] == 1 and h["h1"]["place"] == info["moved"][0]["place"] and h["h1"]["place"] > 8
    assert new["grupos"][0]["pentagramas"] == [1]
    assert (new["alteraciones"][0]["pentagrama"], new["alteraciones"][0]["place"]) == (1, h["h1"]["place"])
    assert new["params"]["gap"] == info["moved"]
    assert gap.apply(new, img) == (new, {})  # nothing more to do


def test_gap_head_with_its_grupo_in_both_staffs_stays():
    sc, img = _gap_scene()
    other = copy.deepcopy(sc["heads"][0])
    other.update({"id": "h2", "pentagrama": 0, "place": 12, "box": [88, 80, 112, 104]})
    sc["heads"].append(other)
    sc["grupos"][0]["members"].append({"palo": None, "heads": ["h2"]})
    new, info = gap.apply(sc, img)
    assert new == sc and info == {}


def test_chain_runs_both_and_off():
    sc, img = _second()
    new, info = heads_chain.apply(sc, img)
    assert "sameside" in info and new["params"]["sameside"]["moved"][0]["new"] == 5
    g, gi = _gap_scene()
    new, info = heads_chain.apply(g, gi)
    assert "gap" in info and "sameside" not in info
    assert heads_chain.apply(g, gi, on=False) == (g, {})


REAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7/gtrain/scenes/lineas-train/mozart__piano_concerto_no3__p0003__l7")


@pytest.mark.skipif(not REAL.with_suffix(".json").is_file(), reason="scene-7 data not mounted")
def test_gap_on_a_real_linea_read_only():
    sc = json.loads(REAL.with_suffix(".json").read_text())
    img = cv2.imread(str(REAL.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
    ref = copy.deepcopy(sc)
    new, info = gap.apply(sc, img)
    assert sc == ref
    assert {m["head"] for m in info["moved"]} == {"h58", "h62", "h80", "h84", "h104"}
    assert all(m["new"] == 1 and 10 <= m["place"] <= 14 for m in info["moved"])
    from lab.granular.scene import assemble as A

    assert A.check_scene(new) == A.check_scene(sc)
