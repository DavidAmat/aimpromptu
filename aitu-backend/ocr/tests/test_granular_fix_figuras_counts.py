"""Tests of the counts step (3B.4.12, ``lab/granular/fix/figuras/counts``): a made-up grupo of two members whose net says two beams where the ink shows one.

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_figuras_counts.py -q
"""

import copy

import cv2
import numpy as np

from lab.granular.fix.figuras import counts as CO

LINES = [220.0, 244.0, 268.0, 292.0, 316.0]
W, H = 800, 500


def head(i, cx, cy):
    return {"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": 0, "place": 0, "hollow": False, "small": False, "score": 0.9, "owner": "grupo", "of": "g0", "why": None}


def member(hid, cx, left, right, figure):
    return {"palo": [cx + 11.5, 120.0, cx + 15.5, 260.0], "up": True, "tip": [cx + 13.5, 120.0], "heads": [hid], "left": left, "right": right, "figure": figure, "score": 0.8}


def poly(level, y0, y1):
    return {"level": level, "stub": False, "points": [[113.5, y0], [313.5, y0], [313.5, y1], [113.5, y1]]}


def scene(counts=(2, 2)):
    heads = [head("h0", 100, 260), head("h1", 300, 260)]
    g = {"id": "g0", "box": [85, 118, 330, 273], "score": 0.8, "pentagramas": [0], "members": [member("h0", 100, 0, counts[0], 16), member("h1", 300, counts[1], 0, 16)],
         "polys": [poly(1, 120, 132), poly(2, 138, 150)]}
    return {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
            "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": W, "lines": [[0] + LINES, [W] + LINES]}], "compases": [], "bars": [], "heads": heads, "grupos": [g],
            "figuras": [], "adornos": [], "orphans": [], "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [], "claves": [], "armaduras": [], "octavas": [], "trinos": [], "dropped": [],
            "params": {}, "timing": {}}


def image(levels=1):
    im = np.full((H, W), 255, np.uint8)
    for y in LINES:
        cv2.line(im, (0, int(y)), (W - 1, int(y)), 0, 3)
    for cx in (100, 300):
        cv2.ellipse(im, (cx, 260), (15, 13), 0, 0, 360, 0, -1)
        cv2.rectangle(im, (cx + 12, 120), (cx + 15, 260), 0, -1)
    for k in range(levels):
        cv2.fillPoly(im, [np.array([(113, 120 + 18 * k), (313, 120 + 18 * k), (313, 132 + 18 * k), (113, 132 + 18 * k)], np.int32)], 0)
    return im


def test_off_is_equal_and_input_unchanged():
    s, img = scene(), image()
    before = copy.deepcopy(s)
    out, info = CO.apply(s, img, on=False)
    assert out == s and info["changes"] == 0 and CO.off(s, img)[0] == s
    new, info = CO.apply(s, img)
    assert s == before
    CO.ON = False
    try:
        assert CO.step(s, img)[0] == s
    finally:
        CO.ON = True


def test_two_beams_in_the_net_and_one_in_the_ink_is_lowered():
    s = scene()
    new, info = CO.apply(s, image(1))
    assert info["changes"] >= 1
    m0, m1 = new["grupos"][0]["members"]
    assert m0["right"] == 1 and m1["left"] == 1
    assert m0["figure"] == 8 and m1["figure"] == 8
    assert new["params"]["figuras_counts"]["changes"]


def test_a_count_the_ink_confirms_stays():
    s = scene()
    new, info = CO.apply(s, image(2))
    assert new == s


def test_a_count_is_never_raised():
    s = scene((1, 1))
    new, info = CO.apply(s, image(2))
    assert new["grupos"][0]["members"][0]["right"] == 1
