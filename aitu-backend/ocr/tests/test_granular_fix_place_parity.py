"""The parity step (``lab.granular.fix.place.parity``): a head beyond the staff on an even place with no ledger line through it goes to the odd place beside the last real line; a head with a line through it stays.
Synthetic images (no GPU): one staff (24 px per space, top line at y=100), a ledger line at y=76 (place 10), a filled ellipse head."""
import copy
import json

import cv2
import numpy as np
import pytest

from lab.granular.fix.place import parity as P
from lab.granular.scene import crop as C

W, H = 500, 300
SP = 24.0
TOP = 100.0
X = 250
Y10 = TOP - SP  # place 10: the first ledger line above the staff


def image(ledger_y=Y10, half=40):
    im = np.full((H, W), 255, np.uint8)
    for k in range(5):
        y = int(TOP + SP * k)
        im[y - 1 : y + 2, 20 : W - 20] = 0
    if ledger_y is not None:
        y = int(ledger_y)
        im[y - 1 : y + 2, X - half : X + half + 1] = 0
    return im


def head(im, y, x=X):
    cv2.ellipse(im, (x, int(y)), (14, 11), -20, 0, 360, 0, -1)
    return [x - 15.0, y - 12.0, x + 15.0, y + 12.0]


def scene(box, place, with_alt=True):
    lines = [[0, *[TOP + SP * k for k in range(5)]], [W, *[TOP + SP * k for k in range(5)]]]
    s = {
        "staffs": [{"lines": lines, "x0": 0, "x1": W, "role": None}],
        "heads": [{"id": "h0", "box": box, "pentagrama": 0, "place": place, "hollow": False, "small": False, "score": 0.9, "owner": None, "of": None, "why": None}],
        "alteraciones": [],
        "params": {},
    }
    if with_alt:
        s["alteraciones"] = [
            {"id": "al0", "box": [box[0] - 30, box[1], box[0] - 18, box[3]], "kind": "sostenido", "pentagrama": 0, "place": place, "head": "h0"},
            {"id": "al1", "box": [10, 10, 20, 20], "kind": "bemol", "pentagrama": 0, "place": 4, "head": None},
        ]
    return s


def test_a_line_through_the_head_keeps_its_even_place():
    im = image()
    sc = scene(head(im, Y10), 10)
    new, moves = P.apply_to_scene(sc, im)
    assert moves == [] and new["heads"][0]["place"] == 10 and "place_parity" not in new["params"]


def test_no_line_through_the_head_goes_to_the_odd_place_beside_the_line():
    im = image()  # the last real line is at place 10; the head rests on it, one step up: the space above, place 11, read as 12 by the scene
    sc = scene(head(im, Y10 - SP / 2), 12)
    before = copy.deepcopy(sc)
    new, moves = P.apply_to_scene(sc, im)
    assert sc == before  # the input is not changed
    assert new["heads"][0]["place"] == 11
    assert [(m["head"], m["old_place"], m["place"]) for m in moves] == [("h0", 12, 11)]
    assert set(moves[0]) == {"head", "old_place", "place", "p0", "r", "raw"} and abs(moves[0]["p0"] - 11) < 0.6
    assert new["params"]["place_parity"] == moves
    # the sign of that head follows it; a sign of another head does not
    assert [a["place"] for a in new["alteraciones"]] == [11, 4]


def test_a_head_under_the_line_goes_the_other_way():
    im = image()
    sc = scene(head(im, Y10 + SP / 2 - 1), 10)  # in the space between the line and the staff's top line: place 9, the scene's 10 has no line through it
    new, moves = P.apply_to_scene(sc, im)
    assert new["heads"][0]["place"] == 9 and moves[0]["old_place"] == 10


def test_places_inside_the_staff_and_odd_places_are_not_looked_at():
    im = image(ledger_y=None)
    for pl, y in ((4, TOP + 2 * SP), (9, TOP - SP / 2), (11, TOP - 1.5 * SP), (8, TOP), (0, TOP + 4 * SP)):
        sc = scene(head(im, y), pl)
        new, moves = P.apply_to_scene(sc, im)
        assert moves == [] and new["heads"][0]["place"] == pl


def test_a_line_on_one_side_only_is_no_ledger_line():
    im = image(ledger_y=None)
    im[int(Y10) - 1 : int(Y10) + 2, X : X + 60] = 0  # a stub on the right of the head only (a beam's edge, a stem)
    sc = scene(head(im, Y10), 10)
    assert P.apply_to_scene(sc, im)[1] == []  # the chain's float place sits on the even place (d_min): left alone
    new, moves = P.apply_to_scene(sc, im, {"d_min": 0.0})
    assert len(moves) == 1 and moves[0]["place"] in (9, 11)


def test_a_small_head_keeps_its_place_with_a_line_on_one_side():
    # a grace head: its ledger line is short, often broken or faint on one side (gtrain liszt rhapsodies p0109 l2, p0025 l3)
    im = image(ledger_y=None)
    im[int(Y10) - 1 : int(Y10) + 2, X : X + 60] = 0
    sc = scene(head(im, Y10), 10)
    sc["heads"][0]["small"] = True
    assert P.apply_to_scene(sc, im, {"d_min": 0.0})[1] == []  # one side shows a line: kept, whatever the float place says
    assert len(P.apply_to_scene(sc, im, {"d_min": 0.0, "small_one_side": 0})[1]) == 1  # both sides asked, as for any head
    # no line on either side: a small head moves as any other
    im2 = image(ledger_y=None)
    sc2 = scene(head(im2, Y10 - SP / 2), 12)
    sc2["heads"][0]["small"] = True
    new, moves = P.apply_to_scene(sc2, im2)
    assert new["heads"][0]["place"] == 11 and len(moves) == 1


def test_the_tie_goes_toward_the_staff():
    assert P.new_place(10, 10.0) == 9 and P.new_place(-2, -2.0) == -1 and P.new_place(10, 10.9) == 11 and P.new_place(-2, -2.9) == -3


def test_the_params_override_the_thresholds():
    im = image(ledger_y=None)
    sc = scene(head(im, Y10), 10)
    assert P.apply_to_scene(sc, im, {"d_min": 0.0})[1] != []
    im2 = image()
    sc2 = scene(head(im2, Y10), 10)
    assert P.apply_to_scene(sc2, im2, {"d_min": 0.0})[1] == []  # a line through the head
    assert P.apply_to_scene(sc2, im2, {"d_min": 0.0, "thr": 1e9})[1] != []  # the line is no line for a threshold nothing reaches


def test_the_shared_root_and_the_source_are_refused(tmp_path):
    with pytest.raises(SystemExit):
        P.run("val", C.ROOT, C.ROOT)
    with pytest.raises(SystemExit):
        P.run("val", tmp_path, tmp_path)
