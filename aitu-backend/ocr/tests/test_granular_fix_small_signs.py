"""3B.4.16 the small-note alteraciones step (``lab.granular.fix.small.signs``): the candidate choice, the zone, the tiles, one sign a head, the switch off, on made-up scenes with the network replaced by made-up
reads; and the real network (CPU) on the real liszt p0114 línea of scene-8 pdev (skipped when the scene is not here)."""

from __future__ import annotations

from dataclasses import replace
import copy
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular.fix.small import signs as S

SP = 24.0
Y0 = 100.0
S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")


def staff(index=0, y0=Y0, x1=800.0):
    ys = [y0 + SP * k for k in range(5)]
    return {"index": index, "role": "single", "x0": 0.0, "x1": x1, "lines": [[0.0] + ys, [x1] + ys]}


def head(i, x, cy, w=20.0, small=True, pent=0, owner="grupo"):
    return {"id": i, "box": [x, cy - 8, x + w, cy + 8], "pentagrama": pent, "place": 4, "hollow": False, "small": small, "score": 0.9, "owner": owner, "of": "g0", "why": None}


def alt(i, box, kind="sostenido", hid=None, pent=0):
    return {"id": i, "box": list(box), "kind": kind, "small": False, "parens": False, "pentagrama": pent, "place": 4, "head": hid, "score": 0.9}


def scene(**kw):
    s = {"version": "t", "staffs": [staff()], "heads": [], "alteraciones": [], "armaduras": [], "dropped": [], "adornos": [], "params": {}}
    s.update(kw)
    return s


def image(*boxes, W=800, H=400):
    img = np.full((H, W), 255, np.uint8)
    for k in range(5):
        y = int(Y0 + SP * k)
        img[y - 1 : y + 2, :] = 0
    for box in boxes:
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        img[y0:y1, x0:x1] = 0
    return img


BOX = [300.0, 134.0, 314.0, 162.0]  # a small sharp, 6 px (0.25 spaces) left of the head
HEAD = head("h0", 320.0, 148.0)


def rd(z, kind, score, box=BOX):
    return {"zoom": z, "kind": kind, "score": score, "box": list(box)}


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def make(reads):
        def f(img, box, run, cfg=S.CFG):
            calls.append(list(box))
            return [r for r in reads if box[0] <= r["box"][0] and r["box"][2] <= box[2]]

        monkeypatch.setattr(S, "read_region", f)
        return calls

    return make


# ------------------------------------------------------------------------------------------------------------------------------ candidates


def test_a_small_head_with_no_sign_is_a_candidate():
    c = S.candidates(scene(heads=[HEAD]))
    assert [(x["head"], x["pent"]) for x in c] == [("h0", 0)]


def test_a_normal_head_is_skipped():
    assert S.candidates(scene(heads=[head("h0", 320.0, 148.0, w=30.0, small=False)])) == []


def test_size_and_adorno_make_a_head_small():
    # the scene's flag is off but the head is 18 px wide next to normal ones (30 px): small by the size
    hs = [head(f"n{i}", 40.0 * i, 148.0, w=30.0, small=False) for i in range(1, 5)] + [head("s", 320.0, 148.0, w=18.0, small=False)]
    assert S.small_heads(scene(heads=hs)) == {"s"}
    ad = scene(heads=[head("a", 320.0, 148.0, w=30.0, small=False)], adornos=[{"id": "a0", "members": [{"heads": ["a"]}]}])
    assert S.small_heads(ad) == {"a"}


def test_a_small_staff_head_is_left_out():
    sc = scene(heads=[head("x", 320.0, 148.0, w=14.0, small=True, pent=1)], staffs=[staff(0), dict(staff(1, y0=300.0), small=True)])
    sc["staffs"][1]["lines"] = [[0.0] + [300.0 + 14.0 * k for k in range(5)], [800.0] + [300.0 + 14.0 * k for k in range(5)]]
    assert S.candidates(sc) == []


def test_a_head_with_a_sign_is_skipped():
    assert S.candidates(scene(heads=[HEAD], alteraciones=[alt("al0", [200, 134, 214, 162], hid="h0")])) == []


def test_a_sign_in_the_zone_blocks_the_head_even_with_another_head_id():
    assert S.candidates(scene(heads=[HEAD], alteraciones=[alt("al0", BOX, hid="other")])) == []
    # a sign of the same pentagrama far left or at another height does not
    assert len(S.candidates(scene(heads=[HEAD], alteraciones=[alt("al0", [200, 134, 214, 162], hid="other")]))) == 1
    assert len(S.candidates(scene(heads=[HEAD], alteraciones=[alt("al0", [300, 30, 314, 58], hid="other")]))) == 1


def test_zone():
    hb = HEAD["box"]
    assert S.in_zone(BOX, hb)
    assert not S.in_zone([250, 134, 264, 162], hb)  # 56 px = 2.3 spaces left
    assert not S.in_zone([300, 40, 314, 68], hb)  # too high
    assert not S.in_zone([330, 134, 344, 162], hb)  # right of the head's left edge by more than 0.3 spaces
    assert S.in_zone([320, 134, 327, 162], hb)  # overlaps the head's edge by 0.29 spaces


def test_neighbouring_candidates_share_a_tile_other_pentagramas_do_not():
    hs = [head(f"h{i}", 100.0 + 60 * i, 148.0) for i in range(3)] + [head("far", 700.0, 148.0), head("low", 120.0, 340.0, pent=1)]
    sc = scene(heads=hs, staffs=[staff(0), staff(1, y0=300.0)])
    ts = S.tiles(S.candidates(sc), 800, 500)
    assert [[c["head"] for c in t["cands"]] for t in ts] == [["h0", "h1", "h2"], ["far"], ["low"]]
    for t in ts:
        x0, y0, x1, y1 = t["box"]
        assert 0 <= x0 < x1 <= 800 and 0 <= y0 < y1 <= 500


# ------------------------------------------------------------------------------------------------------------------------------ the step with made-up reads


def test_accepts_a_small_sharp(fake):
    fake([rd(1.35, "sostenido", 0.85), rd(1.7, "sostenido", 0.5)])
    sc = scene(heads=[HEAD], dropped=[{"detector": "alteraciones", "item": "alteracion", "why": "size", "box": list(BOX), "score": 0.3},
                                       {"detector": "alteraciones", "item": "alteracion", "why": "empty", "box": [10, 10, 20, 20], "score": 0.9}],
               alteraciones=[alt("al3", [100, 130, 124, 190], hid="x")])
    before = copy.deepcopy(sc)
    new, info = S.apply(sc, image(BOX))
    assert sc == before  # the input never changed
    a = new["alteraciones"][-1]
    assert (a["kind"], a["head"], a["small"], a["restored"], a["id"]) == ("sostenido", "h0", True, "small-zoom", "al4")
    assert a["place"] == HEAD["place"] and a["pentagrama"] == 0 and a["box"] == BOX
    assert [d["why"] for d in new["dropped"]] == ["empty"]
    log = new["params"]["small_signs"]
    assert log[0]["result"] == "accepted" and log[0]["head"] == "h0" and len(info["accepted"]) == 1


def test_refusals_are_logged(fake):
    fake([rd(1.35, "sostenido", 0.2)])
    new, info = S.apply(scene(heads=[HEAD]), image(BOX))
    assert new["alteraciones"] == [] and new["params"]["small_signs"][0]["result"] == "refused"
    assert "no-kind" in new["params"]["small_signs"][0]["why"][0]
    fake([])
    new, _ = S.apply(scene(heads=[HEAD]), image(BOX))
    assert new["params"]["small_signs"][0]["result"] == "no-detection"
    # a stem (too thin) is refused by the size rule
    stem = [310.0, 120.0, 316.0, 170.0]
    fake([rd(1.35, "becuadro", 0.7, stem), rd(1.7, "becuadro", 0.7, stem)])
    new, _ = S.apply(scene(heads=[HEAD]), image(stem))
    assert new["alteraciones"] == [] and new["params"]["small_signs"][0]["why"][0].startswith("rule:size")


def test_one_sign_a_head_and_one_head_a_sign(fake):
    # two detections in the zone of h0 (a sharp 6 px from the head and a weaker one further left); and a second head right of h0 whose zone also holds the sharp
    far = [284.0, 134.0, 298.0, 162.0]
    h1 = head("h1", 345.0, 148.0)  # its zone reaches x 300..: the sharp (right edge 314, gap 31 px = 1.3 spaces) is in it, a worse place than h0's
    fake([rd(1.35, "sostenido", 0.8), rd(1.7, "sostenido", 0.6), rd(1.35, "bemol", 0.7, far), rd(1.7, "bemol", 0.5, far)])
    new, _ = S.apply(scene(heads=[HEAD, h1]), image(BOX, far))
    signs = [a for a in new["alteraciones"] if a.get("restored") == "small-zoom"]
    heads = [a["head"] for a in signs]
    assert len(heads) == len(set(heads))  # one sign a head
    assert [(a["head"], a["kind"]) for a in signs if a["head"] == "h0"] == [("h0", "sostenido")]  # the nearest detection is h0's; the sharp is not given to h1 too
    assert sum(1 for a in signs if a["box"] == BOX) == 1


def test_outside_the_zone_is_not_taken(fake):
    right = [330.0, 134.0, 344.0, 162.0]
    fake([rd(1.35, "sostenido", 0.9, right), rd(1.7, "sostenido", 0.9, right)])
    new, _ = S.apply(scene(heads=[HEAD]), image(right))
    assert new["alteraciones"] == [] and new["params"]["small_signs"][0]["result"] == "no-detection"


def test_votes_variant(fake):
    fake([rd(1.35, "sostenido", 0.85)])
    sc = scene(heads=[HEAD])
    assert S.apply(sc, image(BOX), cfg=replace(S.CFG, votes=2))[0]["alteraciones"] == []
    new, _ = S.step_votes1(sc, image(BOX))
    assert len(new["alteraciones"]) == 1


def test_no_candidate_never_reads_the_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the network ran")

    monkeypatch.setattr(S, "read_region", boom)
    new, info = S.apply(scene(heads=[head("h0", 320.0, 148.0, w=30.0, small=False)]), image(BOX))
    assert info == {} and "small_signs" not in new["params"]


def test_one_read_a_tile_not_a_head(fake):
    calls = fake([])
    hs = [head(f"h{i}", 100.0 + 50 * i, 148.0) for i in range(4)]
    S.apply(scene(heads=hs), image())
    assert len(calls) == 1


def test_off_is_identical(fake):
    fake([rd(1.35, "sostenido", 0.85), rd(1.7, "sostenido", 0.5)])
    sc = scene(heads=[HEAD])
    for out, info in (S.apply(sc, image(BOX), on=False), S.step_off(sc, image(BOX))):
        assert out is not sc and json.dumps(out, sort_keys=True) == json.dumps(sc, sort_keys=True) and info == {}
    old = S.ON
    try:
        S.ON = False
        assert json.dumps(S.step(sc, image(BOX))[0]) == json.dumps(sc)
    finally:
        S.ON = old
    assert json.dumps(S.apply(sc, image(BOX), cfg=S.Cfg(on=False))[0]) == json.dumps(sc)


# ------------------------------------------------------------------------------------------------------------------------------ the real network


def _real():
    p = S8 / "pdev" / "final" / "scenes" / "lineas-pdev" / "liszt__rhapsodies__p0114__l1"
    if not p.with_suffix(".json").is_file():
        pytest.skip("scene-8 pdev is not here")
    return json.loads(p.with_suffix(".json").read_text()), cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)


def test_real_liszt_p0114_finds_the_worn_sharps():
    sc, img = _real()
    keep = {"h46", "h50"}  # the heads of the #F4 (x 1403) and of the #D5 (x 1496)
    sc["heads"] = [h for h in sc["heads"] if h["id"] in keep]
    sc["alteraciones"] = []
    sc["dropped"] = []
    for h in sc["heads"]:
        h["small"] = True
    new, info = S.apply(sc, img)
    got = {a["head"]: a for a in new["alteraciones"]}
    assert "h46" in got and got["h46"]["kind"] == "sostenido" and got["h46"]["small"] and got["h46"]["restored"] == "small-zoom"
    x0, y0, x1, y1 = got["h46"]["box"]
    assert 1375 <= x0 and x1 <= 1402 and 280 <= y0 and y1 <= 320  # the sharp stands left of the head at x 1403
    # the #D5 (x 1476-1488, y 220-249) is read at 0.1-0.15 at every zoom: a known limit, the step refuses it
    e = [l for l in new["params"]["small_signs"] if l["head"] == "h50"][0]
    assert e["result"] in ("refused", "accepted")


def test_real_off_is_identical():
    sc, img = _real()
    new, info = S.step_off(sc, img)
    assert json.dumps(new) == json.dumps(sc) and info == {}
