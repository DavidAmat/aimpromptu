"""Tests of the voices step (3B.4.12, ``lab/granular/fix/figuras/voices``): made-up scenes and images (a staff, heads, palos, a beam).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_figuras_voices.py -q
"""

import copy

import cv2
import numpy as np

from lab.granular.fix.figuras import voices as V
from lab.granular.scene import assemble as A

LINES = [220.0, 244.0, 268.0, 292.0, 316.0]
W, H = 800, 500


def head(i, cx, cy, owner="grupo", of="g0", hollow=None):
    return {"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": 0, "place": 0, "hollow": hollow, "small": False, "score": 0.9, "owner": owner, "of": of, "why": None}


def scene(heads, grupos=(), figuras=(), bars=(), puntillos=()):
    return {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
            "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": W, "lines": [[0] + LINES, [W] + LINES]}], "compases": [],
            "bars": [{"x": x, "kind": "normal", "joined": False, "score": None} for x in bars], "heads": heads, "grupos": list(grupos), "figuras": list(figuras), "adornos": [],
            "orphans": [], "silencios": [], "alteraciones": [], "puntillos": list(puntillos), "numeros": [], "claves": [], "armaduras": [], "octavas": [], "trinos": [], "dropped": [], "params": {}, "timing": {}}


def canvas(heads=(), palos=(), beams=(), hollow=()):
    im = np.full((H, W), 255, np.uint8)
    for y in LINES:
        cv2.line(im, (0, int(y)), (W - 1, int(y)), 0, 3)
    for h in heads:
        b = h["box"]
        c = (int((b[0] + b[2]) / 2), int((b[1] + b[3]) / 2))
        cv2.ellipse(im, c, (int((b[2] - b[0]) / 2), int((b[3] - b[1]) / 2)), 0, 0, 360, 0, -1)
        if h["id"] in hollow:
            cv2.ellipse(im, c, (10, 8), 0, 0, 360, 255, -1)
    for x, y0, y1 in palos:
        cv2.rectangle(im, (int(x) - 2, int(min(y0, y1))), (int(x) + 1, int(max(y0, y1))), 0, -1)
    for poly in beams:
        cv2.fillPoly(im, [np.array(poly, np.int32)], 0)
    return im


def member(heads, px, top, bottom, up=True, figure=8):
    return {"palo": [px - 2, top, px + 2, bottom], "up": up, "tip": [px, top if up else bottom], "heads": list(heads), "left": 0, "right": 1, "figure": figure, "score": 0.8}


def grupo(members, gid="g0"):
    return {"id": gid, "box": [0, 0, W, H], "score": 0.8, "pentagramas": [0], "members": members, "polys": []}


def two_voices():
    """an up palo (x 313) with ha on its normal side and hb on its other side one step BELOW ha (no second); hb has a palo down of its own at its left edge (collinear with the up palo)"""
    ha, hb = head("h0", 300, 232), head("h1", 328, 244)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 244)])])
    img = canvas([ha, hb], [(313, 100, 354)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    return s, img


def test_off_is_equal_and_input_unchanged():
    s, img = two_voices()
    before = copy.deepcopy(s)
    out, info = V.apply(s, img, on=False)
    assert out == s and info == {}
    assert V.off(s, img)[0] == s
    new, info = V.apply(s, img)
    assert s == before and new != s and info["changes"]
    V.ON = False
    try:
        assert V.step(s, img)[0] == s
    finally:
        V.ON = True


def test_a_head_of_the_other_side_with_a_palo_of_its_own_is_a_second_voice():
    s, img = two_voices()
    new, info = V.apply(s, img)
    assert info["changes"] == {"figura": 1}
    f = new["figuras"][0]
    assert f["heads"] == ["h1"] and f["up"] is False and f["figure"] == 4 and f["ganchos"] == 0
    assert f["palo"][1] <= 244 + 1 and f["palo"][3] >= 300
    m = new["grupos"][0]["members"][0]
    assert m["heads"] == ["h0"] and m["palo"][3] <= 232 + 1e-6
    hb = {h["id"]: h for h in new["heads"]}
    assert hb["h1"]["owner"] == "figura" and hb["h1"]["of"] == f["id"] and hb["h0"]["owner"] == "grupo"
    assert new["params"]["figuras_voices"]["changes"][0]["why"] == "side"
    assert not [b for b in A.check_scene(new) if b not in A.check_scene(s)]


def test_the_other_head_of_a_second_stays():
    """hb is the HIGHER head of a second (one step above ha) on the palo's other side, with nothing else: a chord"""
    ha, hb = head("h0", 300, 232), head("h1", 328, 220)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 232)])])
    img = canvas([ha, hb], [(313, 100, 232)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    new, info = V.apply(s, img)
    assert new == s and info["changes"] == {}


def test_a_second_with_a_palo_in_the_ink_below_is_still_no_second_when_no_palo():
    """the lower head on the other side but no palo of its own in the ink: nothing"""
    ha, hb = head("h0", 300, 232), head("h1", 328, 244)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 244)])])
    img = canvas([ha, hb], [(313, 100, 244)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    new, info = V.apply(s, img)
    assert new == s


def test_a_head_held_by_two_units_is_never_moved():
    """a chord shared by two grupos (an up palo and a down palo hold the same heads): left alone"""
    s, img = two_voices()
    s["grupos"].append(grupo([member(["h1"], 313, 244, 354, up=False)], "g1"))
    new, info = V.apply(s, img)
    assert new == s


def test_a_palo_that_is_a_bar_line_is_no_palo():
    s, img = two_voices()
    s["bars"] = [{"x": 313, "kind": "normal", "joined": False, "score": None}]
    new, info = V.apply(s, img)
    assert new == s


def test_a_palo_that_is_a_stroke_of_a_sign_is_no_palo():
    s, img = two_voices()
    s["alteraciones"] = [{"id": "al0", "box": [300, 240, 326, 360], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 0, "head": None, "score": 0.9}]
    new, info = V.apply(s, img)
    assert new == s


def edge_case(palo_len=110, beam=True, dot=False):
    """a down palo (x 287) with two heads on its normal side; the top head has a palo up at its right edge (x 313), ``palo_len`` long, with a beam at its end"""
    ht, hl = head("h0", 300, 230), head("h1", 300, 254)
    s = scene([ht, hl], [grupo([member(["h0", "h1"], 287, 230, 340, up=False)])], puntillos=[{"box": [330, 225, 340, 235], "of": "nota", "head": "h0", "silencio": None, "order": 1, "pentagrama": 0, "score": 0.9}] if dot else ())
    top = 230 - palo_len
    beams = [[(313, top), (420, top), (420, top + 14), (313, top + 14)]] if beam else []
    img = canvas([ht, hl], [(287, 230, 340), (313, top, 230)], beams)
    return s, img


def test_a_head_at_the_normal_side_with_a_palo_and_a_beam_at_its_other_edge_leaves():
    s, img = edge_case()
    new, info = V.apply(s, img)
    assert info["changes"] == {"figura": 1}
    f = new["figuras"][0]
    assert f["heads"] == ["h0"] and f["up"] is True
    assert new["grupos"][0]["members"][0]["heads"] == ["h1"]
    assert new["params"]["figuras_voices"]["changes"][0]["why"] == "edge"


def test_a_short_palo_at_the_other_edge_with_nothing_at_its_end_is_a_hairline():
    s, img = edge_case(palo_len=60, beam=False)
    new, info = V.apply(s, img)
    assert new == s


def test_a_long_palo_at_the_other_edge_needs_no_beam():
    s, img = edge_case(palo_len=110, beam=False)
    assert V.apply(s, img)[1]["changes"] == {"figura": 1}


def test_a_dotted_head_counts_for_a_short_palo():
    s, img = edge_case(palo_len=60, beam=False, dot=True)
    assert V.apply(s, img)[1]["changes"] == {"figura": 1}
    s0, img0 = edge_case(palo_len=60, beam=False, dot=False)
    assert V.apply(s0, img0)[0] == s0


def test_the_edge_rule_can_be_switched_off():
    s, img = edge_case()
    V.SW["edge"] = False
    try:
        assert V.apply(s, img)[0] == s
    finally:
        V.SW["edge"] = True


def test_a_head_that_is_not_the_last_of_its_unit_on_the_palos_way_stays():
    """the column at the right edge of the lower head runs through the upper head: the lower one has no palo of its own (only the top head leaves)"""
    ht, hl = head("h0", 300, 230), head("h1", 300, 254)
    s = scene([ht, hl], [grupo([member(["h0", "h1"], 287, 230, 340, up=False)])])
    img = canvas([ht, hl], [(287, 230, 340), (313, 100, 254)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    new, info = V.apply(s, img)
    assert [f["heads"] for f in new["figuras"]] == [["h0"]] and new["grupos"][0]["members"][0]["heads"] == ["h1"]


def test_a_hollow_head_in_a_beamed_chord_is_a_half_note():
    ha, hb = head("h0", 300, 232), head("h1", 300, 290, hollow=True)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 290)])])
    img = canvas([ha, hb], [(313, 100, 290)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    new, info = V.apply(s, img)
    assert info["changes"] == {"figura": 1}
    f = new["figuras"][0]
    assert f["heads"] == ["h1"] and f["figure"] == 2 and f["up"] is True
    assert new["grupos"][0]["members"][0]["heads"] == ["h0"] and new["params"]["figuras_voices"]["changes"][0]["why"] == "hollow"


def test_a_hollow_head_found_in_the_ink_when_the_detector_left_it_open():
    ha, hb = head("h0", 300, 232), head("h1", 300, 290)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 290)])])
    img = canvas([ha, hb], [(313, 100, 290)], [[(313, 100), (420, 100), (420, 114), (313, 114)]], hollow=["h1"])
    assert V.apply(s, img)[1]["changes"] == {"figura": 1}


def test_a_filled_head_with_a_white_spot_is_no_hollow_head():
    ha, hb = head("h0", 300, 232), head("h1", 300, 290)
    s = scene([ha, hb], [grupo([member(["h0", "h1"], 313, 100, 290)])])
    img = canvas([ha, hb], [(313, 100, 290)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    cv2.ellipse(img, (300, 290), (5, 4), 0, 0, 360, 255, -1)  # a small white spot in the head
    assert V.apply(s, img)[0] == s


def test_a_hollow_head_of_a_chord_with_no_beam_and_no_flag_stays():
    ha, hb = head("h0", 300, 232, "figura", "f0"), head("h1", 300, 290, "figura", "f0", hollow=True)
    f = {"id": "f0", "box": [285, 100, 330, 303], "heads": ["h0", "h1"], "palo": [311, 100, 315, 290], "up": True, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": None, "palo_broken": False,
         "same_note": False, "pentagrama": 0, "score": 0.9}
    s = scene([ha, hb], figuras=[f])
    img = canvas([ha, hb], [(313, 100, 290)], hollow=["h1"])
    assert V.apply(s, img)[0] == s


def test_the_own_palo_of_another_chord_is_joined():
    """hb's palo down is the palo of the figura f0 (head hc below it at the same column): one chord"""
    ha, hb, hc = head("h0", 300, 232), head("h1", 328, 244), head("h2", 328, 300, "figura", "f0")
    f = {"id": "f0", "box": [313, 287, 343, 356], "heads": ["h2"], "palo": [311, 300, 315, 354], "up": False, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": None, "palo_broken": False,
         "same_note": False, "pentagrama": 0, "score": 0.9}
    s = scene([ha, hb, hc], [grupo([member(["h0", "h1"], 313, 100, 244)])], [f])
    img = canvas([ha, hb, hc], [(313, 100, 354)], [[(313, 100), (420, 100), (420, 114), (313, 114)]])
    new, info = V.apply(s, img)
    assert info["changes"] == {"join": 1}
    f2 = new["figuras"][0]
    assert f2["heads"] == ["h1", "h2"] and new["grupos"][0]["members"][0]["heads"] == ["h0"]
    assert {h["id"]: h["of"] for h in new["heads"]}["h1"] == "f0"
