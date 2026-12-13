"""3B.4.10 the alteración of an ornament sign (``lab/granular/fix/ornament``): the step (A trino, B sign in the ink, C arpegio), its switches, and the rule check, on small synthetic scenes."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.ornament import rules as R  # noqa: E402
from lab.granular.fix.ornament import step as ST  # noqa: E402

SP = 24


def blank(w=500, h=300):
    return np.full((h, w), 255, np.uint8)


def turn(img, x, y):
    """a turn-like sign: two thick diagonals, 32 x 12 px, at (x, y) top left"""
    cv2.line(img, (x, y + 12), (x + 16, y), 0, 4)
    cv2.line(img, (x + 16, y), (x + 32, y + 12), 0, 4)


def sharp_ink(img, box):
    x0, y0, x1, y1 = [int(v) for v in box]
    cv2.line(img, (x0 + 6, y0), (x0 + 6, y1), 0, 3)
    cv2.line(img, (x1 - 6, y0), (x1 - 6, y1), 0, 3)
    cv2.line(img, (x0, y0 + 20), (x1, y0 + 14), 0, 4)
    cv2.line(img, (x0, y0 + 40), (x1, y0 + 34), 0, 4)


def head(i, x, y, pent=0):
    return {"id": f"h{i}", "box": [x, y, x + 29, y + 24], "pentagrama": pent, "place": 4, "small": False}


def alt(i, box, kind="becuadro", score=0.9, pent=0):
    return {"id": f"al{i}", "box": list(box), "kind": kind, "small": False, "parens": False, "pentagrama": pent, "place": 4, "head": None, "score": score}


def scene(heads=(), alts=(), trinos=()):
    return {"image": {"id": "x", "size": [500, 300]}, "heads": list(heads), "alteraciones": list(alts), "trinos": list(trinos), "dropped": [], "params": {}, "grupos": [], "figuras": [], "adornos": [],
            "puntillos": [], "numeros": [], "silencios": [], "claves": [], "armaduras": []}


def trino(box, alteracion=None, kind="tr"):
    return {"box": list(box), "kind": kind, "wave": None, "head": None, "alteracion": alteracion, "pentagrama": 0, "score": 0.9}


# ---------------------------------------------------------------------------------------------------------------------------------- switches


def test_switch_off_is_the_input():
    sc = scene([head(0, 200, 100)], [alt(0, (100, 60, 117, 110))], [trino((90, 20, 130, 55))])
    before = copy.deepcopy(sc)
    new, info = ST.apply(sc, blank(), on=False)
    assert new is sc and info == {} and sc == before
    old = ST.ON
    try:
        ST.ON = False
        new, info = ST.apply(sc, blank())
        assert new is sc and info == {}
    finally:
        ST.ON = old


def test_no_alteracion_is_unchanged_and_input_never_changed():
    sc = scene([head(0, 200, 100)], [alt(0, (100, 60, 117, 110))], [trino((90, 20, 130, 55))])
    before = copy.deepcopy(sc)
    ST.apply(sc, blank())
    assert sc == before


# ---------------------------------------------------------------------------------------------------------------------------------- (A) trino


def test_a_alteracion_inside_trino_box_goes_to_the_trino():
    sc = scene([head(0, 130, 100)], [alt(0, (100, 60, 117, 110), "bemol")], [trino((90, 55, 200, 110))])
    new, info = ST.apply(sc, blank())
    assert new["alteraciones"] == []
    assert new["trinos"][0]["alteracion"] == {"box": [100, 60, 117, 110], "kind": "bemol"}
    assert new["params"]["ornament"][0]["why"] == "trino" and new["params"]["ornament"][0]["how"] == "inside" and info["moved"]
    assert sc["alteraciones"] and sc["trinos"][0]["alteracion"] is None


def test_a_alteracion_in_the_letters_alone_is_no_sign():
    # the box of "tr" is 52 px wide (2.2 spaces): the letters; a sign-like piece in it is a piece of them
    sc = scene([head(0, 300, 100)], [alt(0, (100, 60, 117, 100), "sostenido", 0.55)], [trino((98, 55, 150, 105))])
    new, info = ST.apply(sc, blank())
    assert new is sc and info == {}


def test_a_alteracion_whose_ink_is_part_of_something_bigger_is_not_taken():
    img = blank()
    cv2.line(img, (100, 60), (100, 120), 0, 4)
    cv2.line(img, (100, 100), (150, 55), 0, 4)  # a stroke far beyond the sign's box: one component
    sc = scene([head(0, 300, 100)], [alt(0, (96, 60, 116, 120), "bemol", 0.9)], [trino((90, 55, 200, 125))])
    assert ST.apply(sc, img)[1] == {}
    assert ST.apply(sc, blank())[1] != {}  # no ink to look at: the box test decides


def test_a_alteracion_over_trino_far_from_head_goes_to_the_trino():
    # the sign stands right over the "tr" (vertical gap 10 px), its head is 5 spaces away
    sc = scene([head(0, 300, 100)], [alt(0, (100, 0, 117, 45), "sostenido", 0.9)], [trino((90, 55, 140, 90))])
    new, _ = ST.apply(sc, blank())
    assert new["alteraciones"] == [] and new["trinos"][0]["alteracion"]["kind"] == "sostenido"


def test_a_alteracion_over_trino_with_its_head_close_is_kept():
    # the same sign, but the head starts 0.4 spaces after it: it is the head's own sign
    sc = scene([head(0, 127, 20)], [alt(0, (100, 0, 117, 45), "sostenido", 0.9)], [trino((90, 55, 140, 90))])
    new, info = ST.apply(sc, blank())
    assert new is sc and info == {}


def test_a_low_score_over_a_trino_is_dropped_not_given():
    sc = scene([head(0, 300, 100)], [alt(0, (100, 0, 117, 45), "bemol", 0.4)], [trino((90, 55, 140, 90))])
    new, _ = ST.apply(sc, blank())
    assert new["alteraciones"] == [] and new["trinos"][0]["alteracion"] is None
    assert new["dropped"][-1]["why"] == "ornament-sign" and new["dropped"][-1]["detector"] == "scene"


def test_a_trino_that_has_its_sign_already_drops_the_duplicate():
    t = trino((90, 55, 140, 90), {"box": [100, 0, 117, 45], "kind": "becuadro"})
    sc = scene([head(0, 300, 100)], [alt(0, (100, 0, 117, 45))], [t])
    new, _ = ST.apply(sc, blank())
    assert new["alteraciones"] == [] and new["trinos"][0]["alteracion"]["kind"] == "becuadro" and new["params"]["ornament"][0]["dup"] is True


def test_a_other_pentagrama_is_not_taken():
    sc = scene([head(0, 130, 100, 1)], [alt(0, (100, 60, 117, 110), "bemol", pent=1)], [trino((90, 55, 200, 110))])
    new, info = ST.apply(sc, blank())
    assert new is sc and info == {}


# ---------------------------------------------------------------------------------------------------------------------------------- (B) a sign in the ink


def _b_scene(head_x):
    img = blank()
    turn(img, 92, 40)  # over the alteración, x 92..124, y 40..52
    a = (100, 60, 117, 110)
    sc = scene([head(0, head_x, 70)], [alt(0, a)])
    return sc, img


def test_b_turn_over_a_natural_far_from_its_head_is_taken():
    sc, img = _b_scene(200)
    new, info = ST.apply(sc, img)
    assert new["alteraciones"] == []
    m = new["params"]["ornament"][0]
    assert m["why"] == "ornament-sign" and m["side"] == "above" and 0.9 <= m["w"] <= 1.6
    assert new["dropped"][-1]["why"] == "ornament-sign"


def test_b_the_usual_place_before_its_head_is_never_taken():
    sc, img = _b_scene(124)  # the head starts 0.3 spaces after the sign
    new, info = ST.apply(sc, img)
    assert new is sc and info == {}
    sc, img = _b_scene(140)  # 1 space
    assert ST.apply(sc, img)[1] == {}


def test_b_no_sign_in_the_ink_no_move():
    sc, _ = _b_scene(200)
    assert ST.apply(sc, blank())[1] == {}


def test_b_a_blob_that_is_a_head_is_no_ornament():
    sc, img = _b_scene(200)
    sc["heads"].append({"id": "h9", "box": [92, 36, 124, 54], "pentagrama": 1, "place": 4, "small": False})  # the blob is a head of another pentagrama
    assert ST.apply(sc, img)[1] == {}


def test_b_a_stagger_of_a_chord_is_kept():
    sc, img = _b_scene(200)
    sc["alteraciones"].append(alt(1, (140, 80, 157, 130), "sostenido"))  # another sign between this one and the head
    new, _ = ST.apply(sc, img)
    assert "al0" in [a["id"] for a in new["alteraciones"]]


def test_b_a_long_slur_is_no_ornament():
    sc, img = _b_scene(200)
    cv2.line(img, (60, 54), (160, 52), 0, 3)  # a thin long line over the sign: wider than a turn
    img[40:52, 92:124] = 255
    assert ST.apply(sc, img)[1] == {}


# ---------------------------------------------------------------------------------------------------------------------------------- (C) arpegio


def _wave(img, x, y_top, n, step=26):
    for k in range(n):
        y = y_top + k * step
        cv2.line(img, (x, y + 20), (x + 8, y), 0, 4)


def test_c_a_piece_of_a_dashed_vertical_run_is_taken():
    img = blank(300, 400)
    _wave(img, 100, 20, 11)  # fragments 12 x 20 px every 26 px
    y_last = 20 + 10 * 26
    sc = scene([head(0, 200, 150)], [alt(0, (99, y_last - 2, 113, y_last + 24), "sostenido")])
    new, info = ST.apply(sc, img)
    assert new["alteraciones"] == []
    m = new["params"]["ornament"][0]
    assert m["why"] == "arpegio" and m["span"] >= 5.0 and m["above"] >= 2.0
    assert new["dropped"][-1]["why"] == "arpegio"


def test_c_a_real_sign_is_never_an_arpegio_piece():
    img = blank(300, 400)
    box = (100, 100, 122, 160)  # 0.9 spaces wide: a printed sharp
    sharp_ink(img, box)
    _wave(img, 104, 175, 6)  # something stacked under it
    sc = scene([head(0, 200, 150)], [alt(0, box, "sostenido")])
    assert ST.apply(sc, img)[1] == {}


def test_c_a_short_run_is_no_arpegio():
    img = blank(300, 400)
    _wave(img, 100, 20, 3)
    sc = scene([head(0, 200, 150)], [alt(0, (99, 18, 113, 44), "sostenido")])
    assert ST.apply(sc, img)[1] == {}


# ---------------------------------------------------------------------------------------------------------------------------------- the rule check


READING = "ann 1\nctx U=treble L=bass key=0\nU: nD6:4 dn\nbar\n"


def _crop_inputs(sc, shift=(0, 0)):
    cs = copy.deepcopy(sc)
    cs["_linea"] = sc
    cs["_box"] = [0, 0, 500, 300]
    cs["_shift"] = list(shift)
    cs["_crop"] = "c"
    boxes = {"heads": [{"line": 2, "part": "U", "unit": 0, "head": 0, "name": "D6", "id": "h0", "box": [200 - shift[0], 70 - shift[1], 229 - shift[0], 94 - shift[1]]}], "marks": [], "skipped": [], "notes": []}
    return cs, boxes


def test_rule_finds_a_sign_written_on_the_next_head(monkeypatch):
    sc, img = _b_scene(200)
    monkeypatch.setattr(R, "_ink", lambda name: ST.Ink(img))
    cs, boxes = _crop_inputs(sc)
    v = R.check(cs, READING, boxes)
    assert len(v) == 1 and v[0]["rule"] == "alteracion-of-ornament" and v[0]["why"] == "ornament-sign" and v[0]["head"] == "h0"
    assert "alteracion-of-ornament" in R.RULES
    # the head with no sign in the reading: no violation
    assert R.check(cs, READING.replace("nD6", "D6"), boxes) == []
    # the step's own output has none left
    new, _ = ST.apply(sc, img)
    cs2, boxes2 = _crop_inputs(new)
    assert R.check(cs2, READING, boxes2) == []


def test_rule_does_not_flag_the_usual_sign(monkeypatch):
    sc, img = _b_scene(124)
    monkeypatch.setattr(R, "_ink", lambda name: ST.Ink(img))
    cs, boxes = _crop_inputs(sc)
    boxes["heads"][0]["box"][0] = 124
    assert R.check(cs, READING, boxes) == []
