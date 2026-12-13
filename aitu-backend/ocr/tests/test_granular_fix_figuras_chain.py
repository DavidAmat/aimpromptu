"""3B.4.12 (figuras): the chain voices -> palos -> ganchos -> sub2, the sub2 step, the rule checks and the checker guard."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import cv2
import pytest

from lab.granular.fix.figuras import chain, guard, rules, sub2

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7/gval/scenes/lineas-val")
LINEA = "chopin__archive__variations__p0010__l3"


def _real():
    p = S7 / f"{LINEA}.json"
    if not p.is_file():
        pytest.skip("scene-7 data not on this machine")
    return json.loads(p.read_text()), cv2.imread(str(S7 / f"{LINEA}.png"), cv2.IMREAD_GRAYSCALE)


def test_chain_off_is_identity():
    sc, img = _real()
    before = copy.deepcopy(sc)
    out, _ = chain.off(sc, img)
    assert out == before and sc == before


def test_chain_on_never_changes_input():
    sc, img = _real()
    before = copy.deepcopy(sc)
    chain.step(sc, img)
    assert sc == before


def test_configure():
    old = dict(chain.ON)
    try:
        assert chain.configure("voices,sub2") == {"voices": True, "palos": False, "ganchos": False, "sub2": True, "counts": False}
    finally:
        chain.ON.update(old)


def test_sub2_the_user_crop():
    """chopin variations p0010 l3 g7: 8. 16 read 8. 32 (a staff line next to the stub): the second member's left side 3 -> 2"""
    sc, img = _real()
    out, info = sub2.apply(sc, img)
    assert info["changes"] == 1
    g = next(g for g in out["grupos"] if g["id"] == "g7")
    m = next(m for m in g["members"] if "h29" in m["heads"])
    assert (m["left"], m["figure"]) == (2, 16)
    off, _ = sub2.off(sc, img)
    assert off == sc


def _scene():
    heads = [{"id": "h0", "box": [100, 100, 124, 120], "pentagrama": 0, "place": 2, "hollow": False},
             {"id": "h1", "box": [100, 124, 124, 144], "pentagrama": 0, "place": 0, "hollow": False},
             {"id": "h2", "box": [200, 100, 224, 120], "pentagrama": 0, "place": 2, "hollow": False}]
    return {"image": {"id": "x", "size": [400, 300]}, "heads": heads, "grupos": [],
            "figuras": [{"id": "f0", "heads": ["h0", "h1"], "palo": [122, 40, 125, 140], "up": True, "figure": 8, "ganchos": 1},
                        {"id": "f1", "heads": ["h2"], "palo": [222, 40, 225, 120], "up": True, "figure": 8, "ganchos": 1}], "adornos": [], "puntillos": []}


def _boxes():
    return {"heads": [{"line": 2, "part": "U", "unit": 0, "head": 0, "id": "h1"}, {"line": 2, "part": "U", "unit": 0, "head": 1, "id": "h0"},
                      {"line": 3, "part": "U", "unit": 0, "head": 0, "id": "h2"}]}


IDS = {"h0": {"line": 2, "pentagrama": "U", "unit": 0, "head": 1}, "h1": {"line": 2, "pentagrama": "U", "unit": 0, "head": 0}, "h2": {"line": 3, "pentagrama": "U", "unit": 0, "head": 0}}


def test_guard_one_palo_one_figure():
    sc, bx = _scene(), _boxes()
    c = {"op": "figure", "head": "h0", "to": "4"}
    kept, ref = guard.guard([c], IDS, bx, sc)
    assert not kept and ref and "one palo" in ref[0]["why_refused"]
    both = [c, {"op": "figure", "head": "h1", "to": "4"}]
    kept, ref = guard.guard(both, IDS, bx, sc)
    assert len(kept) == 2 and not ref
    lone = {"op": "figure", "head": "h2", "to": "16"}  # a one-head unit: kept
    kept, ref = guard.guard([lone, {"op": "sign", "head": "h0", "to": "#"}], IDS, bx, sc)
    assert len(kept) == 2 and not ref


def test_rule_chord_one_figure():
    sc, bx = _scene(), _boxes()
    good = "ann 1\nctx U=treble key=0\nU: E4,G4:8 up\nU: G4:8 up\n"
    bad = "ann 1\nctx U=treble key=0\nU: E4:4 up G4:8 dn\nU: G4:8 up\n"
    assert rules.chord_one_figure(sc, good, bx) == []
    bxb = {"heads": [{"line": 2, "part": "U", "unit": 0, "head": 0, "id": "h1"}, {"line": 2, "part": "U", "unit": 1, "head": 0, "id": "h0"},
                     {"line": 3, "part": "U", "unit": 0, "head": 0, "id": "h2"}]}
    v = rules.chord_one_figure(sc, bad, bxb)
    assert len(v) == 1 and v[0]["rule"] == "figura-chord-one-figure"


def test_rule_wrong_side_and_hollow():
    sc = _scene()
    sc["_shift"] = (0, 0)
    assert rules.wrong_side(sc) == []
    sc["heads"][1]["box"] = [124, 124, 148, 144]  # h1 right of a palo up, lower than h0: no second
    v = rules.wrong_side(sc)
    assert [x["head"] for x in v] == ["h1"]
    sc = _scene()
    sc["_shift"] = (0, 0)
    sc["heads"][1]["hollow"] = True
    v = rules.hollow_in_beamed(sc)
    assert len(v) == 1 and v[0]["heads"] == ["h1"]


def test_rule_dotted_pair():
    sc = {"image": {"id": "x", "size": [400, 300]}, "_shift": (0, 0),
          "heads": [{"id": "h0", "box": [100, 100, 124, 120]}, {"id": "h1", "box": [200, 100, 224, 120]}],
          "grupos": [{"id": "g0", "box": [100, 40, 225, 120], "members": [{"palo": [122, 40, 125, 110], "up": True, "heads": ["h0"], "left": 0, "right": 2, "figure": 16},
                                                                          {"palo": [222, 40, 225, 110], "up": True, "heads": ["h1"], "left": 2, "right": 0, "figure": 16}]}],
          "puntillos": [{"of": "nota", "head": "h0", "order": 1}]}
    assert len(rules.dotted_pair(sc)) == 1
    sc["grupos"][0]["members"][1]["left"] = 3
    sc["grupos"][0]["members"][1]["figure"] = 32
    assert rules.dotted_pair(sc) == []
