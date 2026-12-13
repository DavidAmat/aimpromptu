"""Tests of the ganchos step (3B.4.12, ``lab/granular/fix/figuras/ganchos``): made-up scenes and images (a staff, a head, a palo down, strokes, a ledger line).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_figuras_ganchos.py -q
"""

import copy

import cv2
import numpy as np

from lab.granular.fix.figuras import ganchos as GA
from lab.granular.scene import assemble as A

LINES = [220.0, 244.0, 268.0, 292.0, 316.0]
W, H = 800, 500


def scene(figura_heads, figuras):
    heads = [{"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": 0, "place": 0, "hollow": False, "small": False, "score": 0.9, "owner": "figura", "of": "f0", "why": None}
             for i, cx, cy in figura_heads]
    return {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
            "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": W, "lines": [[0] + LINES, [W] + LINES]}], "compases": [], "bars": [], "heads": heads,
            "grupos": [], "figuras": figuras, "adornos": [], "orphans": [], "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [], "claves": [], "armaduras": [], "octavas": [], "trinos": [],
            "dropped": [], "params": {}, "timing": {}}


def figura(ganchos, heads=("h0",), palo=(311, 150, 315, 260), up=False):
    return {"id": "f0", "box": [285, 150, 345, 262], "heads": list(heads), "palo": list(palo), "up": up, "ganchos": ganchos, "gancho": [315, 200, 345, 260], "figure": {1: 8, 2: 16, 3: 32}[ganchos],
            "subgrupo": None, "palo_broken": False, "same_note": False, "pentagrama": 0, "score": 0.9}


def image(strokes=((224, 229), (234, 239)), ledger=196):
    """a head above the staff, a palo down (x 313, 150 to 260), a flag of ``strokes`` (y ranges, from the palo to the right) and a ledger line at y ``ledger`` that crosses the palo"""
    im = np.full((H, W), 255, np.uint8)
    for y in LINES:
        cv2.line(im, (0, int(y)), (W - 1, int(y)), 0, 3)
    cv2.ellipse(im, (300, 150), (15, 13), 0, 0, 360, 0, -1)
    cv2.rectangle(im, (311, 150), (314, 260), 0, -1)
    for a, b in strokes:
        cv2.rectangle(im, (314, a), (340, b), 0, -1)
    if ledger:
        cv2.line(im, (270, ledger), (356, ledger), 0, 3)
    return im


def test_off_is_equal_and_input_unchanged():
    s = scene([("h0", 300, 150)], [figura(3)])
    img = image()
    before = copy.deepcopy(s)
    out, info = GA.apply(s, img, on=False)
    assert out == s and info == {} and GA.off(s, img)[0] == s
    new, info = GA.apply(s, img)
    assert s == before and new != s
    GA.ON = False
    try:
        assert GA.step(s, img)[0] == s
    finally:
        GA.ON = True


def test_a_ledger_line_across_the_flag_is_no_gancho():
    s = scene([("h0", 300, 150)], [figura(3)])
    new, info = GA.apply(s, image())
    assert info["changes"] == 1
    f = new["figuras"][0]
    assert f["ganchos"] == 2 and f["figure"] == 16
    assert new["params"]["figuras_ganchos"]["changes"][0]["old"] == 3 and new["params"]["figuras_ganchos"]["changes"][0]["new"] == 2
    assert not [b for b in A.check_scene(new) if b not in A.check_scene(s)]


def test_three_real_strokes_stay():
    """no line: the three strokes are the ganchos"""
    s = scene([("h0", 300, 150)], [figura(3)])
    new, info = GA.apply(s, image(strokes=((200, 205), (212, 217), (224, 229)), ledger=0))
    assert new == s and info["changes"] == 0


def test_a_count_the_ink_does_not_give_is_left_alone():
    """the figura says 3, the ink (lines in) shows 2 strokes: the network's count (readnet.recount) is not taken back"""
    s = scene([("h0", 300, 150)], [figura(3)])
    new, info = GA.apply(s, image(strokes=((224, 229), (234, 239)), ledger=0))
    assert new == s


def test_a_figura_with_no_gancho_is_never_touched():
    f = figura(1)
    f.update({"ganchos": 0, "gancho": None, "figure": 4})
    s = scene([("h0", 300, 150)], [f])
    new, info = GA.apply(s, image())
    assert new == s


def test_two_heads_with_strokes_between_them_are_left_alone():
    s = scene([("h0", 300, 150), ("h1", 300, 180)], [figura(3, heads=("h0", "h1"))])
    new, info = GA.apply(s, image())
    assert new == s


def test_a_count_only_goes_down_by_one():
    """a figura of 1 gancho is never raised (and 3 of 3 strokes never lowered by more than one)"""
    new, _ = GA.apply(scene([("h0", 300, 150)], [figura(1)]), image())
    assert new["figuras"][0]["ganchos"] == 1
