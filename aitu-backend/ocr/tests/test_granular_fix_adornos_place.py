"""The place of a small head from its own ink (``lab/granular/fix/adornos/place.py``, 3B.4.2): a made-up línea (five lines, 24 px a space) with a small head off its thin box.

CPU only, no real data."""

import copy

import cv2
import numpy as np

from lab.granular.fix.adornos import place as PL

SP = 24
TOP = 100  # the top line's y: place 8; line k at TOP + 24 k holds place 8 - 2 k


def make_img(heads=((200, 160),), hw=10.5, hh=8.4):
    img = np.full((260, 400), 255, np.uint8)
    for k in range(5):
        cv2.line(img, (10, TOP + SP * k), (390, TOP + SP * k), 0, 3)
    for cx, cy in heads:
        cv2.ellipse(img, (cx, cy), (int(hw), int(hh)), 0, 0, 360, 0, -1)
        cv2.line(img, (cx + int(hw) - 1, cy), (cx + int(hw) - 1, cy - 60), 0, 2)   # a stem up on the right
    return img


def make_scene(heads):
    """heads: [(id, box, place, small)] on one pentagrama"""
    lines = [[x] + [float(TOP + SP * k) for k in range(5)] for x in (10, 200, 390)]
    return {
        "staffs": [{"index": 0, "role": None, "extra": False, "small": False, "x0": 10.0, "x1": 390.0, "lines": lines}],
        "heads": [{"id": i, "box": list(b), "pentagrama": 0, "place": p, "hollow": False, "small": s, "score": 0.9, "owner": "adorno" if s else "grupo", "of": "a0"} for i, b, p, s in heads],
        "grupos": [], "figuras": [], "adornos": [], "orphans": [], "alteraciones": [], "puntillos": [],
    }


THIN = [190, 140, 210, 147]       # 20 x 7 px, centre y 143.5: place 4; the ink's head is centred at y 160: place 3
NORMAL_BOX = [190, 150, 210, 167]  # 17 px high: not a faulty box


def test_thin_small_box_is_refit_on_the_ink():
    img = make_img()
    sc = make_scene([("h0", THIN, 4, True)])
    new, info = PL.apply(sc, img)
    h = new["heads"][0]
    assert h["place"] == 3
    cy = 0.5 * (h["box"][1] + h["box"][3])
    assert abs(cy - 160) <= 2.0
    log = new["params"]["fix_adornos_place"]
    assert log == info["moves"] and log[0]["head"] == "h0" and log[0]["old_box"] == THIN and log[0]["old_place"] == 4 and log[0]["new_place"] == 3
    assert log[0]["new_box"] == h["box"]


def test_normal_head_is_untouched():
    img = make_img()
    sc = make_scene([("h0", THIN, 4, False)])
    new, info = PL.apply(sc, img)
    assert new == sc and not info.get("moves")


def test_box_that_is_not_thin_is_left_alone():
    img = make_img(heads=((200, 163),))
    sc = make_scene([("h0", NORMAL_BOX, 3, True)])
    new, info = PL.apply(sc, img)
    assert new["heads"] == sc["heads"] and "params" not in new


def test_no_ink_no_change():
    img = make_img(heads=())
    sc = make_scene([("h0", THIN, 4, True)])
    new, info = PL.apply(sc, img)
    assert new["heads"] == sc["heads"]


def test_switch_off_is_the_input(monkeypatch):
    img = make_img()
    sc = make_scene([("h0", THIN, 4, True), ("h1", [290, 150, 310, 167], 3, False)])
    monkeypatch.setattr(PL, "ON", False)
    new, info = PL.apply(sc, img)
    assert new == sc and info == {} and new is not sc


def test_input_is_not_mutated():
    img = make_img()
    sc = make_scene([("h0", THIN, 4, True)])
    before, img0 = copy.deepcopy(sc), img.copy()
    new, _ = PL.apply(sc, img)
    assert sc == before and np.array_equal(img, img0)
    assert new["heads"][0]["place"] == 3 and new is not sc


def test_every_method_finds_the_head():
    img = make_img()
    for m in PL.METHODS:
        sc = make_scene([("h0", THIN, 4, True)])
        new, _ = PL.apply(sc, img, method=m)
        assert new["heads"][0]["place"] == 3, m
