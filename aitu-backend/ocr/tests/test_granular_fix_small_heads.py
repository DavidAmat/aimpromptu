"""3B.4.10 the heads of a chord (``lab/granular/fix/heads``): the step (same place, second off), its switches, and the rule check, on small synthetic scenes."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.heads import rules as R  # noqa: E402
from lab.granular.fix.heads import step as ST  # noqa: E402

SP = 24
TOP = 300.0  # the top line of the staff (place 8); place 10 is the first ledger line above, at y = 276


def image(ledger=True):
    img = np.full((520, 500), 255, np.uint8)
    for k in range(5):
        cv2.line(img, (20, int(TOP + k * SP)), (480, int(TOP + k * SP)), 0, 3)
    if ledger:
        cv2.line(img, (170, int(TOP - SP)), (230, int(TOP - SP)), 0, 3)  # the ledger line of place 10
    return img


def head(img, hid, cx, cy, place):
    cv2.ellipse(img, (int(cx), int(cy)), (15, 11), -20, 0, 360, 0, -1)
    return {"id": hid, "box": [cx - 15.3, cy - 13.2, cx + 15.3, cy + 13.2], "pentagrama": 0, "place": place, "hollow": False, "small": False, "score": 0.9, "owner": "grupo", "of": "g0", "why": None}


def scene(heads, palo_x=200.0, ids=None):
    ids = ids or [h["id"] for h in heads]
    return {"version": "scene-5", "image": {"kind": "linea", "id": "t", "size": [500, 520]},
            "staffs": [{"index": 0, "role": "upper", "extra": None, "small": False, "x0": 20, "x1": 480, "lines": [[20] + [TOP + k * SP for k in range(5)], [480] + [TOP + k * SP for k in range(5)]]}],
            "heads": heads, "grupos": [{"id": "g0", "box": [150, 200, 250, 330], "score": 1.0, "pentagramas": [0],
                                        "members": [{"palo": [palo_x - 2, 200.0, palo_x + 2, 290.0], "up": True, "tip": [palo_x, 200.0], "heads": ids, "left": 0, "right": 0, "figure": 8, "score": 0.9}]}],
            "figuras": [], "adornos": [], "alteraciones": [], "params": {}, "dropped": []}


def second(places=(10, 10), palo_x=200.0, dy=SP / 2):
    """B3 (place 9, y 288) left of the stem and C4 (place 10, on the ledger line, y 276) right of it: a second"""
    img = image()
    a = head(img, "h0", 185.0, 276.0 + dy, places[1])  # the lower head, left of the stem
    b = head(img, "h1", 215.0, 276.0, places[0])  # the upper head, right of the stem
    return scene([a, b], palo_x), img


def test_same_place_repaired():
    sc, img = second((10, 10))
    before = copy.deepcopy(sc)
    new, info = ST.apply(sc, img)
    assert sc == before  # the input is never changed
    pl = {h["id"]: h["place"] for h in new["heads"]}
    assert pl == {"h0": 9, "h1": 10}
    assert info["moved"][0]["part"] == "same_place" and info["moved"][0]["head"] == "h0"
    assert new["params"]["heads"] == info["moved"]


def test_second_off_repaired():
    sc, img = second((10, 8))  # a second in the print, places two apart: the lower is wrong (its float is 9)
    new, info = ST.apply(sc, img)
    assert {h["id"]: h["place"] for h in new["heads"]} == {"h0": 9, "h1": 10}
    assert info["moved"][0]["part"] == "second_off"


def test_switches_off(monkeypatch):
    sc, img = second((10, 10))
    out, info = ST.apply(sc, img, on=False)
    assert out is sc and info == {}
    monkeypatch.setattr(ST, "SAME_PLACE", False)
    out, info = ST.apply(sc, img)
    assert out is sc and info == {}
    sc2, img2 = second((10, 8))
    out, info = ST.apply(sc2, img2)  # second_off alone still works
    assert info["moved"][0]["part"] == "second_off"
    monkeypatch.setattr(ST, "SECOND_OFF", False)
    out, info = ST.apply(sc2, img2)
    assert out is sc2 and info == {}


def test_each_part_alone(monkeypatch):
    sc, img = second((10, 10))
    monkeypatch.setattr(ST, "SAME_PLACE", False)
    assert ST.apply(sc, img)[1] == {}  # same place off: the user's case is left alone
    monkeypatch.setattr(ST, "SAME_PLACE", True)
    monkeypatch.setattr(ST, "SECOND_OFF", False)
    assert ST.apply(sc, img)[1]["moved"][0]["part"] == "same_place"


def test_clear_third_never_changed():
    img = image()
    a = head(img, "h0", 185.0, 300.0, 8)  # a third below: one space (2 half spaces), side by side
    b = head(img, "h1", 215.0, 276.0, 10)
    for pa, pb in ((8, 10), (10, 10), (8, 8), (9, 10)):
        a["place"], b["place"] = pa, pb
        sc = scene([copy.deepcopy(a), copy.deepcopy(b)])
        out, info = ST.apply(sc, img)
        assert out is sc and info == {}, (pa, pb)


def test_unison_and_far_heads_never_changed():
    img = image()
    a = head(img, "h0", 185.0, 276.0, 10)  # a unison on both sides of the stem: same place, same height
    b = head(img, "h1", 215.0, 276.0, 10)
    out, info = ST.apply(scene([a, b]), img)
    assert info == {}
    sc, img = second((10, 10), palo_x=300.0)  # the stem is not between them: not one chord
    assert ST.apply(sc, img)[1] == {}
    sc, img = second((10, 10))
    sc["heads"][0]["pentagrama"] = None
    assert ST.apply(sc, img)[1] == {}


def test_alteracion_follows_its_head():
    sc, img = second((10, 10))
    sc["alteraciones"] = [{"id": "al0", "box": [150, 270, 170, 300], "kind": "sostenido", "head": "h0", "place": 10, "pentagrama": 0}]
    new, _ = ST.apply(sc, img)
    assert new["alteraciones"][0]["place"] == 9


def test_rules():
    sc, img = second((10, 10))
    boxes = {"heads": [{"id": "h1", "line": 1, "part": "U", "unit": 0, "head": 0, "name": "C4", "box": sc["heads"][1]["box"]}]}
    v = R.check(sc, "ann 1\n", boxes)
    assert [x["rule"] for x in v] == ["second-one-place"] and v[0]["lost"] == 1
    assert R.check(sc, "ann 1\n", None)[0]["lost"] is None
    new, _ = ST.apply(sc, img)
    assert R.check(new, "ann 1\n", boxes) == []
    off, _ = second((10, 8))
    assert [x["rule"] for x in R.check(off, "", None)] == ["second-wrong-step"]
    third = copy.deepcopy(sc)
    third["heads"][0]["box"] = [v_ for v_ in (170.0, 288.0, 200.0, 314.0)]
    third["heads"][0]["place"] = 8
    assert R.check(third, "", None) == []
    tall = copy.deepcopy(new)
    tall["heads"][1]["box"] = [200.0, 250.0, 230.0, 250.0 + 1.7 * SP]
    assert [x["rule"] for x in R.check(tall, "", None)] == ["head-box-two-heads"]
    assert set(R.RULES) == {"second-one-place", "second-wrong-step", "head-box-two-heads"}
