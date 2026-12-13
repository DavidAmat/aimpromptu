"""3B.4.16 ``lab.granular.fix.small.heads``: a missing stacked head of a chord of small notes (synthetic image at 24 px a staff space)."""

from __future__ import annotations

import copy
import json

import cv2
import numpy as np

from lab.granular.fix.small import heads as HD

SP = 24
Y0 = 100  # the top staff line; the bottom line is Y0 + 4 * SP
W, H = 400, 320
CX = 200  # the chord's column


def _y(place: int) -> float:
    """centre y of a place (0 = the bottom line)"""
    return Y0 + 4 * SP - place * SP / 2.0


def _head(img, place: int, cx: int = CX, hollow: bool = False) -> None:
    c = (cx, int(round(_y(place))))
    if hollow:
        cv2.ellipse(img, c, (10, 8), -20, 0, 360, 0, 2)
    else:
        cv2.ellipse(img, c, (10, 8), -20, 0, 360, 0, -1)


def _ledger(img, place: int, cx: int = CX) -> None:
    y = int(round(_y(place)))
    cv2.line(img, (cx - 17, y), (cx + 17, y), 0, 2)


def _canvas():
    img = np.full((H, W), 255, np.uint8)
    for k in range(5):
        cv2.line(img, (0, Y0 + k * SP), (W - 1, Y0 + k * SP), 0, 2)
    return img


def _box(place: int, cx: int = CX):
    y = _y(place)
    return [cx - 10.0, y - 8.5, cx + 10.0, y + 8.5]


def _scene(end_place: int, up: bool, extra_heads=()):
    """one grupo member (stem down: palo from the end head down; stem up: palo from the end head up) with one head at ``end_place``; ``extra_heads`` = [(place, cx)] other heads of the scene"""
    hs = [{"id": "h0", "box": _box(end_place), "pentagrama": 0, "place": end_place, "hollow": False, "small": True, "score": 0.9, "owner": "grupo", "of": "g0", "why": None}]
    for k, (pl, cx) in enumerate(extra_heads, 1):
        hs.append({"id": f"h{k}", "box": _box(pl, cx), "pentagrama": 0, "place": pl, "hollow": False, "small": True, "score": 0.9, "owner": "orphan", "of": None, "why": None})
    y = _y(end_place)
    palo = [CX - 12.0, y - 80, CX - 8.0, y] if up else [CX - 12.0, y, CX - 8.0, y + 80]
    g = {"id": "g0", "box": [CX - 12.0, min(palo[1], y - 8.5), CX + 10.0, max(palo[3], y + 8.5)], "score": 0.9, "pentagramas": [0],
         "members": [{"palo": palo, "up": up, "heads": ["h0"], "left": 0, "right": 0, "figure": 32, "score": 0.9}], "polys": []}
    staff = {"index": 0, "role": "treble", "extra": False, "small": False, "x0": 0, "x1": W, "lines": [[0] + [Y0 + k * SP for k in range(5)], [W] + [Y0 + k * SP for k in range(5)]]}
    return {"version": 1, "staffs": [staff], "heads": hs, "grupos": [g], "figuras": [], "adornos": [], "orphans": [], "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [],
            "claves": [], "armaduras": [], "octavas": [], "dropped": [], "params": {}}


def _added(s):
    return [h for h in s["heads"] if h.get("added") == "small-heads"]


def test_adds_missing_stacked_head_above_stem_down_on_a_ledger_line():
    img = _canvas()
    _head(img, 8)  # the chord's top head on the top line
    _ledger(img, 10)
    _head(img, 11)  # the missing head: B5-like, above ledger line 10
    sc = _scene(8, up=False)
    out, info = HD.apply(sc, img)
    a = _added(out)
    assert info == {"added": 1} and len(a) == 1
    h = a[0]
    assert h["place"] == 11 and h["small"] is True and h["hollow"] is False and h["owner"] == "grupo" and h["of"] == "g0" and h["pentagrama"] == 0
    assert abs(0.5 * (h["box"][1] + h["box"][3]) - _y(11)) <= 2 and abs(0.5 * (h["box"][0] + h["box"][2]) - CX) <= 2
    g = out["grupos"][0]
    m = g["members"][0]
    assert m["heads"] == [h["id"], "h0"] and m["inferred_heads"] == [h["id"]]  # top head first
    assert m["palo"][1] <= h["box"][1] + 9 and g["box"][1] <= h["box"][1]  # the palo and the grupo box reach the new head
    log = out["params"]["small_heads"]
    assert log["added"][0]["head"] == h["id"] and log["added"][0]["place"] == 11
    assert len({x["id"] for x in out["heads"]}) == len(out["heads"])


def test_adds_head_on_the_ledger_line_itself():
    img = _canvas()
    _head(img, 8)
    _ledger(img, 10)
    _head(img, 10)
    out, _ = HD.apply(_scene(8, up=False), img)
    a = _added(out)
    assert len(a) == 1 and a[0]["place"] == 10


def test_adds_missing_head_below_a_stem_up_chord():
    img = _canvas()
    _head(img, 0)  # the chord's bottom head on the bottom line
    _ledger(img, -2)
    _head(img, -3)
    out, _ = HD.apply(_scene(0, up=True), img)
    a = _added(out)
    assert len(a) == 1 and a[0]["place"] == -3
    assert out["grupos"][0]["members"][0]["heads"] == ["h0", a[0]["id"]]  # bottom head last (sorted by y, top first)


def test_nothing_when_the_stack_has_no_head():
    img = _canvas()
    _head(img, 8)
    out, info = HD.apply(_scene(8, up=False), img)
    assert info == {} and not _added(out)


def test_digit_dot_slur_and_hollow_ring_are_refused():
    def shapes():
        d = _canvas()
        cv2.putText(d, "4", (CX - 7, int(_y(11)) + 9), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2)  # fingering digit
        yield "digit", d
        d = _canvas()
        cv2.circle(d, (CX, int(_y(11))), 3, 0, -1)  # a dot
        yield "dot", d
        d = _canvas()
        cv2.ellipse(d, (CX, int(_y(11)) + 8), (14, 9), 0, 200, 340, 0, 2)  # a slur arc
        yield "slur", d
        d = _canvas()
        _ledger(d, 10)
        _head(d, 11, hollow=True)  # a hollow ring
        yield "ring", d

    for name, img in shapes():
        _head(img, 8)
        out, info = HD.apply(_scene(8, up=False), img)
        assert not _added(out), name
        assert info == {}, name


def test_nothing_when_the_window_holds_an_existing_head():
    img = _canvas()
    _head(img, 8)
    _ledger(img, 10)
    _head(img, 11)
    sc = _scene(8, up=False, extra_heads=[(11, CX)])  # a detector found it (an orphan): the step leaves it
    out, info = HD.apply(sc, img)
    assert info == {} and not _added(out)


def test_head_beyond_the_reach_or_off_the_column_is_not_taken():
    img = _canvas()
    _head(img, 8)
    _head(img, 22, cx=CX)  # 14 places = 7 spaces above: beyond 4 spaces
    out, _ = HD.apply(_scene(8, up=False), img)
    assert not _added(out)
    img = _canvas()
    _head(img, 8)
    _head(img, 11, cx=CX + 30)  # another column
    out, _ = HD.apply(_scene(8, up=False), img)
    assert not _added(out)


def test_place_must_be_close_to_a_whole_place():
    img = _canvas()
    _head(img, 8)
    c = (CX, int(round(_y(11) + 6)))  # a quarter of a space off: between two places
    cv2.ellipse(img, c, (10, 8), -20, 0, 360, 0, -1)
    out, _ = HD.apply(_scene(8, up=False), img)
    assert not _added(out)


def test_a_big_blob_is_not_a_head():
    img = _canvas()
    _head(img, 8)
    cv2.rectangle(img, (CX - 20, int(_y(11)) - 8), (CX + 20, int(_y(11)) + 9), 0, -1)  # a thick bar, twice a head
    out, _ = HD.apply(_scene(8, up=False), img)
    assert not _added(out)


def test_off_is_identical_and_input_untouched():
    img = _canvas()
    _head(img, 8)
    _ledger(img, 10)
    _head(img, 11)
    sc = _scene(8, up=False)
    before = json.dumps(sc, sort_keys=True)
    out, info = HD.step_off(sc, img)
    assert json.dumps(out, sort_keys=True) == before and info == {}
    out2, _ = HD.apply(sc, img)
    assert json.dumps(sc, sort_keys=True) == before  # the input is never changed
    assert out2 is not sc and _added(out2)
    out3, _ = HD.apply(sc, img, on=False)
    assert json.dumps(out3, sort_keys=True) == before
    assert HD.apply(copy.deepcopy(sc), None)[0]["heads"] == sc["heads"]  # no image: nothing
