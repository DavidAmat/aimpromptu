"""3B.4.16 the chord step (``lab/granular/fix/small/chords``): fill, join, palos switches and the rule checks, on synthetic scenes (24 px a staff space)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.small import chords as CH  # noqa: E402
from lab.granular.fix.small import rules as R  # noqa: E402

SP = 24


def canvas():
    return np.full((600, 700), 255, np.uint8)


def solid(img, cx, cy):
    cv2.ellipse(img, (int(cx), int(cy)), (15, 12), 0, 0, 360, 0, -1)


def ring(img, cx, cy):
    cv2.ellipse(img, (int(cx), int(cy)), (15, 12), 0, 0, 360, 0, 4)


def head(hid, cx, cy, hollow=False, owner="orphan", of=None):
    return {"id": hid, "box": [cx - 15.0, cy - 13.0, cx + 15.0, cy + 13.0], "pentagrama": 0, "place": 0, "hollow": hollow, "small": False, "score": 0.9, "owner": owner, "of": of, "why": None}


def scene(heads, up=False, figuras=(), px=None, palo=None):
    """one grupo g0 with one member whose head is h0 (centre 300,300): stem down on the left of the head (palo x 285) or up on its right (x 315)"""
    px = px if px is not None else (315.0 if up else 285.0)
    palo = palo or ([px - 2, 180.0, px + 2, 300.0] if up else [px - 2, 300.0, px + 2, 420.0])
    h0 = head("h0", 300, 300, owner="grupo", of="g0")
    hs = [h0] + list(heads)
    return {"version": "scene-5", "image": {"kind": "linea", "id": "t", "size": [700, 600]},
            "staffs": [{"index": 0, "role": "upper", "extra": None, "small": False, "x0": 20, "x1": 680, "lines": [[20] + [100.0 + k * SP for k in range(5)], [680] + [100.0 + k * SP for k in range(5)]]}],
            "heads": hs, "grupos": [{"id": "g0", "box": [270, palo[1], 330, palo[3]], "score": 1.0, "pentagramas": [0],
                                     "members": [{"palo": palo, "up": up, "tip": [px, palo[3] if not up else palo[1]], "heads": ["h0"], "left": 3, "right": 3, "figure": 32, "score": 0.9}]}],
            "figuras": list(figuras), "adornos": [], "alteraciones": [], "numeros": [], "orphans": [h["id"] for h in hs if h["owner"] == "orphan"], "params": {}, "dropped": []}


def figura(fid, ids, figure=1, palo=None, up=None):
    return {"id": fid, "box": [0, 0, 1, 1], "heads": list(ids), "palo": palo, "up": up, "ganchos": 0, "gancho": None, "figure": figure, "subgrupo": "redonda", "palo_broken": False, "same_note": False, "pentagrama": 0, "score": 0.5}


def drawn(*cs):
    img = canvas()
    solid(img, 300, 300)
    for cx, cy, kind in cs:
        (solid if kind == "solid" else ring)(img, cx, cy)
    return img


def dump(s):
    return json.dumps(s, sort_keys=True)


ONLY_JOIN = {"fill": False, "join": True, "palos": False}
ONLY_FILL = {"fill": True, "join": False, "palos": False}


def test_fill_flips_solid_and_keeps_ring():
    img = drawn((450, 300, "solid"), (550, 300, "ring"))
    sc = scene([head("h1", 450, 300, True, "figura", "f0"), head("h2", 550, 300, True, "figura", "f1")], figuras=[figura("f0", ["h1"]), figura("f1", ["h2"])])
    before = dump(sc)
    out, info = CH.apply(sc, img, on=ONLY_FILL)
    hb = {h["id"]: h for h in out["heads"]}
    assert hb["h1"]["hollow"] is False and hb["h2"]["hollow"] is True
    fg = {f["id"]: f for f in out["figuras"]}
    assert fg["f0"]["figure"] == 4 and fg["f0"]["subgrupo"] == "negra" and fg["f1"]["figure"] == 1
    assert info["fill"] == 1 and dump(sc) == before
    assert out["params"]["small_chords"]["changes"][0]["heads"] == ["h1"]


def test_fill_figure_two_with_palo_and_ganchos_kept():
    img = drawn((450, 300, "solid"), (550, 300, "solid"))
    f0 = figura("f0", ["h1"], figure=2, palo=[462, 200, 466, 300], up=True)
    f1 = figura("f1", ["h2"], figure=2, palo=[562, 200, 566, 300], up=True)
    f1["ganchos"] = 1
    sc = scene([head("h1", 450, 300, True, "figura", "f0"), head("h2", 550, 300, True, "figura", "f1")], figuras=[f0, f1])
    out, _ = CH.apply(sc, img, on=ONLY_FILL)
    fg = {f["id"]: f["figure"] for f in out["figuras"]}
    assert fg == {"f0": 4, "f1": 2}


def stacked_down(kind="solid", cx=300, cy=276, owner="orphan", hollow=False):
    img = drawn((cx, cy, kind))
    sc = scene([head("h1", cx, cy, hollow, owner, "f0" if owner == "figura" else None)], figuras=[figura("f0", ["h1"])] if owner == "figura" else [])
    return sc, img


def test_join_above_down_member():
    sc, img = stacked_down()
    out, info = CH.apply(sc, img, on=ONLY_JOIN)
    m = out["grupos"][0]["members"][0]
    assert info["join"] == 1 and m["heads"] == ["h1", "h0"]  # sorted by y, top first
    h1 = next(h for h in out["heads"] if h["id"] == "h1")
    assert h1["owner"] == "grupo" and h1["of"] == "g0" and out["orphans"] == []
    assert m["palo"][1] == 276.0 and out["grupos"][0]["box"][1] <= 263


def test_join_below_up_member():
    img = drawn((300, 324, "solid"))
    sc = scene([head("h1", 300, 324)], up=True)
    out, info = CH.apply(sc, img, on=ONLY_JOIN)
    assert info["join"] == 1 and out["grupos"][0]["members"][0]["heads"] == ["h0", "h1"]


def test_join_from_figura_removes_it_and_solid_hollow_flag_counts():
    img = drawn((300, 276, "solid"))
    sc = scene([head("h1", 300, 276, True, "figura", "f0")], figuras=[figura("f0", ["h1"])])  # flagged hollow but solid: a candidate with fill off
    out, info = CH.apply(sc, img, on=ONLY_JOIN)
    assert info["join"] == 1 and out["figuras"] == [] and out["grupos"][0]["members"][0]["heads"] == ["h1", "h0"]


def test_join_figura_with_other_head_stays():
    img = drawn((300, 276, "solid"), (500, 276, "solid"))
    sc = scene([head("h1", 300, 276, False, "figura", "f0"), head("h2", 500, 276, False, "figura", "f0")], figuras=[figura("f0", ["h1", "h2"])])
    out, _ = CH.apply(sc, img, on=ONLY_JOIN)
    assert [f["heads"] for f in out["figuras"]] == [["h2"]]


def test_join_refusals():
    # wrong side of the palo (the head sits to the right of a stem that is on the left, its left edge is a head width from the palo)
    sc, img = stacked_down(cx=330)
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0
    # too far above (beyond the reach of 4 spaces above the palo top)
    sc, img = stacked_down(cy=300 - 13 - 100)
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0
    # a ring (hollow, white centre): not a candidate
    sc, img = stacked_down(kind="ring", hollow=True)
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0
    # down member, head below the palo's end less one space
    img = drawn((300, 405, "solid"))
    sc = scene([head("h1", 300, 405)])
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0
    # a head with another pentagrama
    sc, img = stacked_down()
    sc["heads"][1]["pentagrama"] = 1
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0
    # the same head twice
    sc, img = stacked_down(cy=296)
    assert CH.apply(sc, img, on=ONLY_JOIN)[1]["join"] == 0


def test_join_refused_with_a_head_between():
    img = drawn((300, 252, "solid"), (300, 276, "solid"))
    sc = scene([head("h1", 300, 252), head("h2", 300, 276, owner="figura", of="f1")], figuras=[figura("f1", ["h2"])])
    sc["orphans"] = ["h1"]
    # h1 (252) is above h2 (276) which is above h0 (300): the chain takes h2 first, then h1 (a head of the member by then)
    out, info = CH.apply(sc, img, on=ONLY_JOIN)
    assert info["join"] == 2 and out["grupos"][0]["members"][0]["heads"] == ["h1", "h2", "h0"]
    # a head of another unit between them (a grupo head, not a candidate) blocks it
    sc2 = scene([head("h1", 300, 252), head("h2", 300, 276, owner="grupo", of="g9")])
    sc2["orphans"] = ["h1"]
    assert CH.apply(sc2, img, on=ONLY_JOIN)[1]["join"] == 0


def test_to_figuras_variant():
    img = drawn((300, 276, "solid"))
    img2 = img.copy()
    sc = scene([head("h1", 300, 276)])
    sc["grupos"] = []
    sc["heads"][0].update(owner="figura", of="f9")
    sc["figuras"] = [figura("f9", ["h0"], figure=4, palo=[283, 300, 287, 420], up=False)]
    assert CH.step(sc, img2)[1]["join"] == 0
    out, info = CH.step_to_figuras(sc, img2)
    assert info["join"] == 1 and out["figuras"][0]["heads"] == ["h1", "h0"] and out["heads"][1]["owner"] == "figura"


def test_palos_runs_only_after_a_fill(monkeypatch):
    calls = []
    from lab.granular.fix.figuras import palos as PA

    def fake(s, img=None, on=None, debug=False):
        calls.append(1)
        return s, {"changes": {"new": 2}}

    monkeypatch.setattr(PA, "apply", fake)
    sc, img = stacked_down(kind="solid")
    out, info = CH.apply(sc, img)  # nothing hollow: no call
    assert calls == [] and info["palos"] == 0
    img = drawn((450, 300, "solid"))
    sc = scene([head("h1", 450, 300, True, "figura", "f0")], figuras=[figura("f0", ["h1"])])
    out, info = CH.apply(sc, img, on={"fill": True, "join": True, "palos": True})
    assert calls == [1] and info["fill"] == 1 and info["palos"] == 2
    CH.apply(sc, img, on={"fill": True, "palos": False})
    assert calls == [1]


def test_all_off_is_identical():
    sc, img = stacked_down()
    before = dump(sc)
    out, info = CH.apply(sc, img, on={"fill": False, "join": False, "palos": False})
    assert dump(out) == before and out is not sc and info == {}
    assert dump(CH.step_off(sc, img)[0]) == before and dump(sc) == before
    out, _ = CH.apply(sc, None)  # no image: nothing to do
    assert dump(out) == before


def test_input_never_changed_when_on():
    sc, img = stacked_down()
    before = copy.deepcopy(sc)
    CH.step(sc, img)
    assert sc == before


# ------------------------------------------------------------------------------------------------ the rules
def lin_scene(sc, monkeypatch, img):
    monkeypatch.setattr(R, "_grey", lambda name: img)
    return {"image": {"size": [700, 600]}, "_linea": sc, "_shift": (0, 0), "_box": [0, 0, 700, 600]}


def test_rule_chord_head_cut(monkeypatch):
    sc, img = stacked_down()
    v = R.chord_head_cut(lin_scene(sc, monkeypatch, img))
    assert [x["heads"] for x in v] == [["h1"]] and v[0]["rule"] == "chord-head-cut"
    out, _ = CH.apply(sc, img, on=ONLY_JOIN)  # joined: no violation
    assert R.chord_head_cut(lin_scene(out, monkeypatch, img)) == []
    sc, img = stacked_down(kind="ring", hollow=True)
    assert R.chord_head_cut(lin_scene(sc, monkeypatch, img)) == []
    monkeypatch.setattr(R, "_grey", lambda name: None)  # no image: silent
    sc, img = stacked_down()
    assert R.chord_head_cut({"image": {"size": [700, 600]}, "_linea": sc}) == []


def test_rule_filled_read_hollow(monkeypatch):
    img = drawn((450, 300, "solid"), (550, 300, "ring"))
    sc = scene([head("h1", 450, 300, True, "figura", "f0"), head("h2", 550, 300, True, "figura", "f1")], figuras=[figura("f0", ["h1"]), figura("f1", ["h2"])])
    reading = "ann 1\nctx U=treble key=0\nclef U treble\nU: A5:1 B5:2\n"
    boxes = {"heads": [{"line": 3, "part": "U", "unit": 0, "head": 0, "name": "A5", "id": "h1", "box": [435, 287, 465, 313]}, {"line": 3, "part": "U", "unit": 1, "head": 0, "name": "B5", "id": "h2", "box": [535, 287, 565, 313]}]}
    v = R.filled_read_hollow(lin_scene(sc, monkeypatch, img), reading, boxes)
    assert [x["heads"] for x in v] == [["h1"]]

