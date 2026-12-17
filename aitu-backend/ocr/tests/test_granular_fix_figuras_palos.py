"""Tests of the palos step (3B.4.12, ``lab/granular/fix/figuras/palos``): made-up scenes and images (a staff, filled heads, palos, beams, a flag).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_figuras_palos.py -q
"""

import copy

import cv2
import numpy as np

from lab.granular.fix.figuras import palos as PA
from lab.granular.scene import assemble as A

LINES = [220.0, 244.0, 268.0, 292.0, 316.0]
W, H = 800, 400


def head(i, cx, cy, owner="orphan", of=None, small=False):
    return {"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": 0, "place": 0, "hollow": False, "small": small, "score": 0.9, "owner": owner, "of": of,
            "why": "no-unit" if owner == "orphan" else None}


def scene(heads, grupos=(), figuras=(), bars=()):
    return {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
            "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": W, "lines": [[0] + LINES, [W] + LINES]}], "compases": [],
            "bars": [{"x": x, "kind": "normal", "joined": False, "score": None} for x in bars], "heads": heads, "grupos": list(grupos), "figuras": list(figuras), "adornos": [],
            "orphans": [h["id"] for h in heads if h["owner"] == "orphan"], "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [], "claves": [], "armaduras": [], "octavas": [],
            "trinos": [], "dropped": [], "params": {}, "timing": {}}


def canvas(heads=(), palos=(), beams=(), staff=True):
    """white image with the staff lines (3 px), filled heads, palos (4 px wide: (x, y_from, y_to)) and beams (polygons: [(x, y), ...])"""
    im = np.full((H, W), 255, np.uint8)
    if staff:
        for y in LINES:
            cv2.line(im, (0, int(y)), (W - 1, int(y)), 0, 3)
    for h in heads:
        b = h["box"]
        cv2.ellipse(im, (int((b[0] + b[2]) / 2), int((b[1] + b[3]) / 2)), (int((b[2] - b[0]) / 2), int((b[3] - b[1]) / 2)), 0, 0, 360, 0, -1)
    for x, y0, y1 in palos:
        cv2.rectangle(im, (int(x) - 2, int(min(y0, y1))), (int(x) + 1, int(max(y0, y1))), 0, -1)
    for poly in beams:
        cv2.fillPoly(im, [np.array(poly, np.int32)], 0)
    return im


def orphan_with_palo(i, cx, cy=260, top=120):
    h = head(i, cx, cy)
    return h, (cx + 13, top, cy)  # the palo at the head's right edge, going up to ``top``


def test_off_is_equal_and_input_unchanged():
    h, p = orphan_with_palo("h0", 300)
    s = scene([h])
    img = canvas([h], [p], [[(190, 118), (302, 118), (302, 132), (190, 132)]])
    before = copy.deepcopy(s)
    out, info = PA.apply(s, img, on=False)
    assert out == s and info == {}
    out2, _ = PA.off(s, img)
    assert out2 == s
    new, info = PA.apply(s, img)
    assert s == before  # the input is never changed
    assert new != s and info["changes"]
    PA.ON = False
    try:
        assert PA.step(s, img)[0] == s
    finally:
        PA.ON = True


def test_edge_stub_to_the_left_is_a_grupo_of_one():
    h, p = orphan_with_palo("h0", 300)
    s = scene([h])
    img = canvas([h], [p], [[(230, 120), (315, 120), (315, 134), (230, 134)]])  # a beam that comes from the left (3.5 spaces)
    new, info = PA.apply(s, img)
    assert info["changes"] == {"edge": 1}
    g = new["grupos"][0]
    m = g["members"][0]
    assert (m["left"], m["right"], m["figure"], m["up"]) == (1, 0, 8, True)
    assert m["heads"] == ["h0"]
    assert new["heads"][0]["owner"] == "grupo" and new["heads"][0]["of"] == g["id"] and new["orphans"] == []
    assert new["params"]["figuras_palos"]["changes"][0]["rule"] == "edge"
    assert not [b for b in A.check_scene(new) if b not in A.check_scene(s)]


def test_two_palos_joined_by_a_beam_make_a_grupo():
    a, pa = orphan_with_palo("h0", 200)
    b, pb = orphan_with_palo("h1", 400)
    s = scene([a, b])
    beam = [(213, 118), (413, 118), (413, 134), (213, 134)]
    img = canvas([a, b], [pa, pb], [beam, [(213, 142), (413, 142), (413, 150), (213, 150)]])  # two levels (the second one thinner: 0.33 of a space)
    new, info = PA.apply(s, img)
    assert info["changes"] == {"new": 2}
    g = new["grupos"][0]
    assert [(m["left"], m["right"]) for m in g["members"]][0][0] == 0 and g["members"][-1]["right"] == 0
    assert g["members"][0]["right"] >= 1 and g["members"][1]["left"] >= 1
    assert [m["heads"] for m in g["members"]] == [["h0"], ["h1"]]
    assert new["orphans"] == [] and all(h["owner"] == "grupo" for h in new["heads"])
    assert g["polys"]
    assert not [x for x in A.check_scene(new) if x not in A.check_scene(s)]


def test_orphan_at_the_end_of_a_grupo_joins_it():
    """a grupo of two members whose beam goes on in the ink to the palo of an orphan"""
    h0, h1 = head("h0", 100, 260, "grupo", "g0"), head("h1", 300, 260, "grupo", "g0")
    o, po = orphan_with_palo("h2", 500)
    mem = lambda hid, cx, l, r: {"palo": [cx + 11.5, 120.0, cx + 15.5, 260.0], "up": True, "tip": [cx + 13.5, 120.0], "heads": [hid], "left": l, "right": r, "figure": 8, "score": 0.8}  # noqa: E731
    g0 = {"id": "g0", "box": [85, 118, 330, 273], "score": 0.8, "pentagramas": [0], "members": [mem("h0", 100, 0, 1), mem("h1", 300, 1, 0)],
          "polys": [{"level": 1, "stub": False, "points": [[113.5, 120], [313.5, 120], [313.5, 134], [113.5, 134]]}]}
    s = scene([h0, h1, o], [g0])
    img = canvas([h0, h1, o], [(113, 120, 260), (313, 120, 260), po], [[(113, 118), (513, 118), (513, 132), (113, 132)]])
    new, info = PA.apply(s, img)
    assert info["changes"] == {"grupo": 1}
    g = new["grupos"][0]
    assert [m["heads"] for m in g["members"]] == [["h0"], ["h1"], ["h2"]]
    assert g["members"][2]["left"] == 1 and g["members"][2]["right"] == 0 and g["members"][1]["right"] == 1
    assert new["heads"][2]["owner"] == "grupo" and new["orphans"] == []


def test_gancho_of_an_orphan_makes_a_figura():
    h, p = orphan_with_palo("h0", 300, 260, 140)
    s = scene([h])
    flag = np.array([(315, 140), (320, 150), (335, 170), (340, 190), (332, 200), (336, 188), (330, 165), (318, 150)], np.int32)
    img = canvas([h], [p])
    cv2.fillPoly(img, [flag], 0)
    new, info = PA.apply(s, img)
    assert info["changes"] == {"gancho": 1}
    f = new["figuras"][0]
    assert f["figure"] == 8 and f["ganchos"] == 1 and f["heads"] == ["h0"] and f["up"] is True
    assert new["heads"][0]["owner"] == "figura" and new["heads"][0]["of"] == f["id"] and new["orphans"] == []


def test_a_palo_with_no_beam_and_no_flag_stays():
    h, p = orphan_with_palo("h0", 300)
    s = scene([h])
    new, info = PA.apply(s, canvas([h], [p]))
    assert new == s and info["changes"] == {}


def test_a_bar_line_is_no_palo():
    h = head("h0", 300, 260)
    s = scene([h], bars=[313])
    new, info = PA.apply(s, canvas([h], [(313, 100, 400)], [[(230, 100), (315, 100), (315, 114), (230, 114)]]))
    assert new == s


def test_a_tie_is_no_beam():
    """a stroke that touches the palo's end and bends away (a slur, a tie) is no beam: nothing changes"""
    h, p = orphan_with_palo("h0", 300)
    s = scene([h])
    img = canvas([h], [p])
    cv2.polylines(img, [np.array([(313, 124), (293, 124), (268, 190)], np.int32)], False, 0, 12)  # a thick stroke (12 px) that leaves the tip to the left, bends and goes down
    new, info = PA.apply(s, img)
    assert new == s


def test_a_staff_line_is_no_beam():
    """a palo that ends on a staff line (a print with thick lines): the line is no beam"""
    h = head("h0", 300, 330)
    s = scene([h])
    img = canvas([h], [(313, 220, 330)])
    cv2.line(img, (0, 220), (W - 1, 220), 0, 10)  # a thick staff line
    new, info = PA.apply(s, img)
    assert new == s


def test_a_voice_of_another_unit_is_left_alone():
    """the palo of a grupo member is not taken as the palo of an orphan beside it"""
    h0, h1 = head("h0", 100, 260, "grupo", "g0"), head("h1", 300, 260, "grupo", "g0")
    o = head("h2", 120, 330)
    mem = lambda hid, cx, l, r: {"palo": [cx + 11.5, 120.0, cx + 15.5, 260.0], "up": True, "tip": [cx + 13.5, 120.0], "heads": [hid], "left": l, "right": r, "figure": 8, "score": 0.8}  # noqa: E731
    g0 = {"id": "g0", "box": [85, 118, 330, 273], "score": 0.8, "pentagramas": [0], "members": [mem("h0", 100, 0, 1), mem("h1", 300, 1, 0)],
          "polys": [{"level": 1, "stub": False, "points": [[113.5, 120], [313.5, 120], [313.5, 134], [113.5, 134]]}]}
    s = scene([h0, h1, o], [g0])
    img = canvas([h0, h1, o], [(113, 120, 260), (313, 120, 260)], [[(113, 118), (313, 118), (313, 132), (113, 132)]])
    new, info = PA.apply(s, img)
    assert new["orphans"] == ["h2"] and info["changes"] == {}


def test_a_loose_figura_with_a_beam_leaves_its_figura():
    h = head("h0", 300, 260, "figura", "f0")
    f = {"id": "f0", "box": [285, 120, 330, 273], "heads": ["h0"], "palo": [311, 150, 315, 260], "up": True, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": "negra", "palo_broken": False,
         "same_note": False, "pentagrama": 0, "score": 0.9}
    s = scene([h], figuras=[f])
    img = canvas([h], [(313, 120, 260)], [[(230, 120), (315, 120), (315, 134), (230, 134)]])
    new, info = PA.apply(s, img)
    assert info["changes"] == {"edge": 1} and new["figuras"] == []
    assert new["heads"][0]["owner"] == "grupo" and new["grupos"][0]["members"][0]["left"] == 1


def test_an_orphan_on_the_far_end_of_a_members_palo_is_a_head_of_it():
    """the palo of a member reaches the lower pentagrama: the orphan at its end is a head of the chord (the stem is one)"""
    h0 = head("h0", 100, 150, "grupo", "g0")
    o = head("h1", 100, 330)
    m = {"palo": [111.5, 100.0, 115.5, 200.0], "up": True, "tip": [113.5, 100.0], "heads": ["h0"], "left": 0, "right": 1, "figure": 8, "score": 0.8}
    g0 = {"id": "g0", "box": [85, 98, 130, 200], "score": 0.8, "pentagramas": [0], "members": [m], "polys": []}
    s = scene([h0, o], [g0])
    img = canvas([h0, o], [(113, 100, 330)])
    new, info = PA.apply(s, img)
    assert info["changes"] == {"serve": 1} and new["params"]["figuras_palos"]["changes"][0]["rule"] == "serve"
    assert new["grupos"][0]["members"][0]["heads"] == ["h0", "h1"] and new["orphans"] == [] and new["heads"][1]["owner"] == "grupo"


def test_mean_score_leaves_out_heads_with_none():
    """a head added by a rule has no score (Boléro Op. 19, page 8)"""
    from aitu_backend.ocr.granular.fix.figuras import palos

    assert palos._mean_score({"a": {"score": None}, "b": {"score": 0.8}}, ["a", "b"]) == 0.8
    assert palos._mean_score({"a": {"score": None}}, ["a"]) == 0.5
