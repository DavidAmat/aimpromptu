"""3B.4.16 the place step (``lab/granular/fix/small/place``) on synthetic scenes: a staff of 24 px spaces, ledger lines and small filled heads drawn with cv2."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.small import place as PL  # noqa: E402
from lab.granular.fix.small import size as SZ  # noqa: E402

SP = 24.0
Y0 = 200.0  # top line; the bottom line (place 0) is at Y0 + 4 * SP = 296
YB = Y0 + 4 * SP
W, H = 700, 500


def y_of(place):
    return YB - place * SP / 2.0


def staff(i=0, small=False, y0=Y0):
    return {"index": i, "small": small, "lines": [[x, *[y0 + SP * k for k in range(5)]] for x in range(0, 641, 32)]}


def head(hid, cx, cy, w=20, h=16, place=0, pent=0, owner="figura", small=False):
    return {"id": hid, "box": [cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0], "pentagrama": pent, "place": place, "hollow": False, "small": small, "score": 0.9, "owner": owner, "of": None}


def normals():
    """four normal heads (30 px wide) inside the staff: the línea's reference is 30"""
    return [head(f"n{i}", 60.0 + 80 * i, y_of(2), w=30, h=26, place=2) for i in range(4)]


def scene(heads, staffs=None, adornos=()):
    return {"staffs": staffs or [staff()], "heads": normals() + list(heads), "grupos": [], "figuras": [], "adornos": list(adornos), "orphans": [], "params": {}}


def canvas():
    return np.full((H, W), 255, np.uint8)


def draw_head(img, h):
    b = h["box"]
    cv2.ellipse(img, (int(round((b[0] + b[2]) / 2)), int(round((b[1] + b[3]) / 2))), (int((b[2] - b[0]) / 2), int((b[3] - b[1]) / 2)), 0, 0, 360, 0, -1)


def draw_ledger(img, cx, place, half=20):
    y = int(round(y_of(place)))
    cv2.line(img, (int(cx) - half, y), (int(cx) + half, y), 0, 2)


def draw_staff(img):
    for k in range(5):
        y = int(round(Y0 + SP * k))
        cv2.line(img, (0, y), (W - 1, y), 0, 2)


CX = 400.0


def high_small(place=13, cy=None, **kw):
    """a small head centred on the 3rd ledger line above the staff (place 14, y 128) whose scene place is ``place``"""
    return head("s0", CX, y_of(14) if cy is None else cy, place=place, **kw)


def dump(s):
    return json.dumps(s, sort_keys=True)


def test_geo_place():
    st = staff()
    assert PL.geo_place(st, 100, YB) == 0.0
    assert PL.geo_place(st, 100, Y0) == 8.0
    assert abs(PL.geo_place(st, 100, y_of(14)) - 14.0) < 1e-9
    # a sloped staff: the lines at the head's x are interpolated
    sl = {"index": 0, "lines": [[0] + [Y0 + SP * k for k in range(5)], [64] + [Y0 + 64 + SP * k for k in range(5)]]}
    assert abs(PL.geo_place(sl, 32, YB + 32) - 0.0) < 1e-9


def test_ledger_seen():
    st = staff()
    h = high_small()
    img = canvas()
    draw_head(img, h)
    assert not PL.ledger_seen(img, st, h["box"], 14, PL.CFG)
    draw_ledger(img, CX, 14)
    assert PL.ledger_seen(img, st, h["box"], 14, PL.CFG)
    assert PL.ledger_seen(None, st, h["box"], 14, PL.CFG)
    # place 13 is a space: it needs the ledger line 12 on the staff's side; line 14 does not count for it
    assert not PL.ledger_seen(img, st, h["box"], 13, PL.CFG)
    img2 = canvas()
    draw_ledger(img2, CX, 12)
    assert PL.ledger_seen(img2, st, h["box"], 13, PL.CFG)


def test_corrects_place_when_ledger_sticks_out():
    sc = scene([high_small(place=13)])
    img = canvas()
    draw_head(img, sc["heads"][-1])
    draw_ledger(img, CX, 14)
    before = dump(sc)
    out, info = PL.apply(sc, img)
    hb = {h["id"]: h for h in out["heads"]}
    assert hb["s0"]["place"] == 14 and info == {"place": 1}
    p = out["params"]["small_place"]
    assert p["version"] == PL.VERSION and p["refused"] == []
    assert p["changes"] == [{"head": "s0", "old": 13, "new": 14, "geo": 14.0}]
    assert dump(sc) == before and out is not sc  # the input is never changed


def test_corrects_a_place_too_high_below_the_staff():
    # the 2nd ledger line below (place -4, y 344) read as -3
    h = head("s0", CX, y_of(-4), place=-3)
    sc = scene([h])
    img = canvas()
    draw_head(img, h)
    draw_ledger(img, CX, -4)
    out, info = PL.apply(sc, img)
    assert {x["id"]: x["place"] for x in out["heads"]}["s0"] == -4 and info == {"place": 1}


def test_refused_without_ledger_ink():
    sc = scene([high_small(place=13)])
    img = canvas()
    draw_head(img, sc["heads"][-1])  # no ledger line in the ink
    before = dump(sc)
    out, info = PL.apply(sc, img)
    assert {x["id"]: x["place"] for x in out["heads"]}["s0"] == 13 and info == {}
    p = out["params"]["small_place"]
    assert p["changes"] == [] and p["refused"] == [{"head": "s0", "old": 13, "new": 14, "geo": 14.0, "why": "no-ledger-ink"}]
    assert [h["place"] for h in out["heads"]] == [h["place"] for h in sc["heads"]]
    assert dump(sc) == before


def test_no_image_skips_the_ink_check():
    out, info = PL.apply(scene([high_small(place=13)]), None)
    assert {x["id"]: x["place"] for x in out["heads"]}["s0"] == 14 and info == {"place": 1}


def test_ledger_ink_off():
    sc = scene([high_small(place=13)])
    img = canvas()
    draw_head(img, sc["heads"][-1])
    out, _ = PL.apply(sc, img, cfg=PL.Cfg(ledger_ink=False))
    assert {x["id"]: x["place"] for x in out["heads"]}["s0"] == 14


def test_correct_place_is_not_logged():
    sc = scene([high_small(place=14)])
    img = canvas()
    draw_head(img, sc["heads"][-1])
    draw_ledger(img, CX, 14)
    out, info = PL.apply(sc, img)
    assert info == {} and "small_place" not in out["params"] and dump(out) == dump(sc)


def test_normal_head_never_changed():
    h = high_small(place=13, w=30, h=26)  # 30 px wide: a normal head of the línea
    sc = scene([h])
    img = canvas()
    draw_head(img, h)
    draw_ledger(img, CX, 14, half=30)
    assert not SZ.measure(sc)["s0"]["small"]
    out, info = PL.apply(sc, img)
    assert dump(out) == dump(sc) and info == {}


def test_head_inside_the_staff_unchanged():
    h = head("s0", CX, y_of(4.0), place=3)  # geo 4 but the scene's place 3 is inside the staff: not this step's
    sc = scene([h])
    img = canvas()
    draw_staff(img)
    draw_head(img, h)
    out, info = PL.apply(sc, img)
    assert dump(out) == dump(sc) and info == {}


def test_geo_far_from_a_whole_place_unchanged():
    h = high_small(place=13, cy=y_of(13.6))  # geo 13.6: 0.4 from 14 (margin 0.2)
    sc = scene([h])
    img = canvas()
    draw_head(img, h)
    draw_ledger(img, CX, 14)
    out, info = PL.apply(sc, img)
    assert dump(out) == dump(sc) and info == {}
    # at 0.15 it is corrected
    h2 = high_small(place=13, cy=y_of(13.85))
    out2, _ = PL.apply(scene([h2]), None)
    assert {x["id"]: x["place"] for x in out2["heads"]}["s0"] == 14


def test_small_staff_unchanged():
    h = high_small(place=13)
    sc = scene([h], staffs=[staff(), staff(1, small=True, y0=Y0)])
    sc["heads"][-1]["pentagrama"] = 1
    img = canvas()
    draw_head(img, sc["heads"][-1])
    draw_ledger(img, CX, 14)
    out, info = PL.apply(sc, img)
    assert dump(out) == dump(sc) and info == {}
    # an adorno head on a small staff (the adorno ids are small whatever the staff) is left alone too
    sc2 = scene([high_small(place=13, pent=1, owner="adorno")], staffs=[staff(), staff(1, small=True, y0=Y0)], adornos=[{"id": "a0", "members": [{"heads": ["s0"]}]}])
    out2, info2 = PL.apply(sc2, img)
    assert dump(out2) == dump(sc2) and info2 == {}


def test_off_is_identical():
    sc = scene([high_small(place=13)])
    img = canvas()
    draw_head(img, sc["heads"][-1])
    draw_ledger(img, CX, 14)
    before = dump(sc)
    for out in (PL.apply(sc, img, on=False)[0], PL.step_off(sc, img)[0], PL.step_off(sc, None)[0]):
        assert dump(out) == before and out is not sc
    assert PL.step_off(sc, img)[1] == {}
    assert dump(sc) == before


def test_module_switch(monkeypatch):
    sc = scene([high_small(place=13)])
    monkeypatch.setattr(PL, "ON", False)
    out, info = PL.step(sc, None)
    assert dump(out) == dump(sc) and info == {}
    assert PL.apply(sc, None, on=True)[0]["heads"][-1]["place"] == 14


def test_step_on_by_default():
    out, info = PL.step(scene([high_small(place=13)]), None)
    assert info == {"place": 1} and out["heads"][-1]["place"] == 14
    assert copy.deepcopy(out)["params"]["small_place"]["changes"][0]["head"] == "s0"
