"""3B.4.9 the adornozoom step (lab/granular/fix/adornos/zoom.py): CPU only, a fake detector that returns prepared reads (in línea pixels)."""
import copy
import json

import numpy as np
import pytest

from lab.granular.fix.adornos import zoom as Z

W, H_IMG = 1600, 400


@pytest.fixture(autouse=True)
def _cfg():
    old = dict(Z.CFG)
    old_on = Z.ON
    yield
    Z.CFG.clear()
    Z.CFG.update(old)
    Z.ON = old_on


def head(i, x, y, owner="orphan", of=None, small=True, pent=0, place=0):
    return {"id": i, "box": [x, y, x + 20.0, y + 20.0], "pentagrama": pent, "place": place, "hollow": None, "small": small, "score": 0.5, "owner": owner, "of": of,
            "why": "net" if owner == "orphan" else None}


def mem(ids, fig=8, left=0, right=0, up=True, palo=None):
    return {"heads": list(ids), "palo": palo, "up": up, "ganchos": Z.GANCHOS[fig], "figure": fig, "left": left, "right": right}


def adorno(aid, kind, members, slash=False):
    return {"id": aid, "box": [0, 0, 1, 1], "kind": kind, "slash": slash, "members": members, "polys": [], "pentagrama": 0, "score": 0.5}


def scene(heads, **kw):
    s = {"staffs": [{"index": 0, "role": None, "extra": False, "small": False, "x0": 0, "x1": W, "lines": [[0, 100, 124, 148, 172, 196], [W, 100, 124, 148, 172, 196]]}],
         "heads": heads, "grupos": [], "figuras": [], "adornos": [], "orphans": [h["id"] for h in heads if h["owner"] == "orphan"], "dropped": [], "params": {}}
    s.update(kw)
    return s


def zad(kind, members, slash=None, score=0.7, in_time=False):
    """a zoom adorno in línea pixels: members = [(head boxes, figure)]"""
    ms = [{"heads": [{"box": list(b), "place": 0} for b in bs], "palo": [bs[0][2] - 3.0, bs[0][1] - 60.0, bs[0][2], bs[0][1]], "up": True, "ganchos": Z.GANCHOS[f], "figure": f} for bs, f in members]
    return {"box": [0, 0, 1, 1], "kind": kind, "slash": slash, "members": ms, "polys": [{"level": 1, "stub": False, "points": [[10.0, 10.0], [20.0, 10.0]]}], "pentagrama": 0, "in_time": in_time, "score": score}


class Fake:
    """the detector: {scale: [adornos in línea pixels]} per part (in call order); returns them in tile pixels"""

    def __init__(self, scene_, by_part, nscales=3):
        self.scale = 1.35
        self.by_part = by_part if isinstance(by_part, list) else [by_part]
        self.nscales = nscales
        self.calls = []
        self.x0s = [p["x0"] for p in Z.parts_of(Z.seeds_of(scene_), W, Z.CFG)]

    def detect(self, img, staffs=None, F0=None, force_small=None):
        part = len(self.calls) // self.nscales
        self.calls.append((self.scale, img.shape, F0, force_small))
        x0 = self.x0s[part]
        out = []
        for ad in self.by_part[part].get(self.scale, []):
            c = copy.deepcopy(ad)
            c["box"] = [c["box"][0] - x0, c["box"][1], c["box"][2] - x0, c["box"][3]]
            for m in c["members"]:
                m["heads"] = [{"box": [h["box"][0] - x0, h["box"][1], h["box"][2] - x0, h["box"][3]], "place": h["place"]} for h in m["heads"]]
                if m["palo"]:
                    m["palo"] = [m["palo"][0] - x0, m["palo"][1], m["palo"][2] - x0, m["palo"][3]]
            for p in c["polys"]:
                p["points"] = [[q[0] - x0, q[1]] for q in p["points"]]
            out.append(c)
        return {"adornos": out, "dropped": []}


IMG = np.full((H_IMG, W), 255, np.uint8)


def run(sc, by_part, **cfg):
    before = copy.deepcopy(sc)
    det = Fake(sc, by_part)
    out, info = Z.apply_to_scene(sc, IMG, det=det, cfg=cfg)
    assert sc == before   # the input is never changed
    return out, info, det


def consistent(s):
    """every head has one owner and every unit lists its heads; ids unique"""
    ids = [u["id"] for k in ("grupos", "figuras", "adornos") for u in s[k]]
    assert len(ids) == len(set(ids))
    held = {}
    for g in s["grupos"]:
        for m in g["members"]:
            for i in m["heads"]:
                held.setdefault(i, []).append(g["id"])
    for f in s["figuras"]:
        for i in f["heads"]:
            held.setdefault(i, []).append(f["id"])
    for a in s["adornos"]:
        for m in a["members"]:
            for i in m["heads"]:
                held.setdefault(i, []).append(a["id"])
    for h in s["heads"]:
        if h["owner"] == "orphan":
            assert h["id"] not in held and h["id"] in s["orphans"] and h["of"] is None
        else:
            assert held.get(h["id"]) == [h["of"]], h
            assert h["id"] not in s["orphans"]
    assert sorted(s["orphans"]) == sorted(h["id"] for h in s["heads"] if h["owner"] == "orphan")


def p0072():
    """h54 a small head of the figura f36, h55 a head of the figura adorno a1 (both read as one grupo of 16ths by the zoom)"""
    h54, h55 = head("h54", 1000, 300, "figura", "f36"), head("h55", 1050, 295, "adorno", "a1")
    f36 = {"id": "f36", "box": [1000, 240, 1020, 320], "heads": ["h54"], "palo": [1017, 240, 1020, 300], "up": True, "ganchos": 0, "figure": 4, "pentagrama": 0, "score": 0.2}
    a1 = adorno("a1", "figura", [mem(["h55"], 8)], slash=True)
    sc = scene([h54, h55], figuras=[f36], adornos=[a1])
    g = zad("grupo", [([h54["box"]], 16), ([h55["box"]], 16)], slash=False)
    return sc, g


# ------------------------------------------------------------------------------------------------------------------------------ the cases

def test_merge_figura_and_adorno_into_grupo():
    sc, g = p0072()
    out, info, det = run(sc, {2.0: [g]})
    consistent(out)
    assert [a["id"] for a in out["adornos"]] == ["a2"] and out["figuras"] == []
    a = out["adornos"][0]
    assert a["kind"] == "grupo" and a["slash"] is False and a["pentagrama"] == 0 and a["score"] == 0.7
    assert [m["heads"] for m in a["members"]] == [["h54"], ["h55"]]
    assert [(m["figure"], m["ganchos"], m["left"], m["right"]) for m in a["members"]] == [(16, 2, 0, 2), (16, 2, 2, 0)]
    assert a["box"][0] <= 1000 and a["box"][2] >= 1070 and a["box"][1] <= 240 - 1e-6 + 1  # the palos are in the box
    assert out["heads"][0]["owner"] == "adorno" and out["heads"][0]["of"] == "a2" and out["heads"][0]["why"] is None
    dropped = [d for d in out["dropped"] if d["detector"] == "adornozoom"]
    assert sorted((d["item"], d["why"]) for d in dropped) == [("adorno", "adornozoom"), ("figura", "adornozoom")]
    ch = out["params"]["adornozoom"]["changes"]
    assert [c["kind"] for c in ch] == ["merge"] and ch[0]["to"] == "a2"
    assert out["params"]["adornozoom"]["parts"][0]["chosen"] == 2.0
    assert det.calls[0][2] == {"figuras": []} and len(det.calls) == 3
    # the polys are mapped back to línea pixels
    assert a["polys"][0]["points"][0] == [10.0, 10.0]


def test_chosen_scale_by_cover_then_pref():
    sc, g = p0072()
    one = zad("figura", [([sc["heads"][0]["box"]], 8)], slash=False)
    out, info, _ = run(sc, {1.35: [one], 1.7: [g], 2.0: [g]})
    assert info["parts"][0]["cover"] == {"1.35": 1, "1.7": 2, "2.0": 2} and info["parts"][0]["chosen"] == 1.7   # tie 1.7 / 2.0: pref
    out, info, _ = run(sc, {1.35: [g], 1.7: [one], 2.0: [g]}, pref=(2.0, 1.7, 1.35))
    assert info["parts"][0]["chosen"] == 2.0
    out, info, _ = run(sc, {1.35: [g], 1.7: [one], 2.0: [g]}, choose=1.7)
    assert info["parts"][0]["chosen"] == 1.7 and [c["kind"] for c in info["changes"]] != ["merge"]


def test_figure_update_with_left_right_and_kept_members():
    Z.configure(figure_votes=1)                           # one read here: the vote of reads is tested in test_figure_needs_votes
    hs = [head("h1", 1000, 300, "adorno", "a0"), head("h2", 1040, 300, "adorno", "a0"), head("h3", 1080, 300, "adorno", "a0")]
    a0 = adorno("a0", "grupo", [mem(["h1"], 8, 0, 1), mem(["h2"], 16, 1, 1), mem(["h3"], 8, 1, 0)])
    sc = scene(hs, adornos=[a0])
    g = zad("grupo", [([hs[0]["box"]], 16), ([hs[1]["box"]], 16), ([hs[2]["box"]], 16)], slash=False)
    out, info, _ = run(sc, {2.0: [g]})
    consistent(out)
    ms = out["adornos"][0]["members"]
    assert [(m["figure"], m["ganchos"], m["left"], m["right"]) for m in ms] == [(16, 2, 0, 2), (16, 2, 1, 1), (16, 2, 2, 0)]   # the middle one was already 16: left / right kept
    assert out["adornos"][0]["id"] == "a0" and out["dropped"] == [] and [c["kind"] for c in info["changes"]] == ["figure"]
    assert info["changes"][0]["from"][0]["figure"] == 8 and info["changes"][0]["to"][0]["figure"] == 16


def test_figure_update_figura_adorno_slash_and_equal_read_is_no_change():
    Z.configure(figure_votes=1, gancho_native=None)                           # one read here: the vote of reads is tested in test_figure_needs_votes
    h = head("h1", 1000, 300, "adorno", "a0")
    a0 = adorno("a0", "figura", [mem(["h1"], 8)], slash=False)
    sc = scene([h], adornos=[a0])
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 16)], slash=True)]})
    m = out["adornos"][0]["members"][0]
    assert (m["figure"], m["ganchos"], m["left"], m["right"]) == (16, 2, 0, 0) and out["adornos"][0]["slash"] is True
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 8)], slash=None)]})   # same figure, slash unknown: nothing
    assert info["changes"] == [] and out["adornos"] == sc["adornos"]
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 16)], slash=None)]}, figure=False)
    assert info["changes"] == [] and out["adornos"] == sc["adornos"]


def test_convert_orphan_to_figura_adorno():
    h = head("h30", 1000, 300, "orphan")
    sc = scene([h])
    out, info, _ = run(sc, {1.35: [zad("figura", [([h["box"]], 8)], slash=True)], 1.7: [zad("figura", [([h["box"]], 8)], slash=True)]})
    consistent(out)
    a = out["adornos"][0]
    assert a["id"] == "a0" and a["kind"] == "figura" and a["slash"] is True and out["orphans"] == []
    assert a["members"][0]["heads"] == ["h30"] and (a["members"][0]["left"], a["members"][0]["right"]) == (0, 0)
    assert out["heads"][0]["owner"] == "adorno" and out["heads"][0]["of"] == "a0" and out["heads"][0]["why"] is None
    assert info["changes"][0]["kind"] == "convert" and info["changes"][0]["votes"] == 2
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 8)], slash=True)]}, convert=False)
    assert out["adornos"] == [] and out["orphans"] == ["h30"] and info["skipped"]


def test_convert_a_figura_with_a_small_head():
    h = head("h1", 1000, 300, "figura", "f1")
    f = {"id": "f1", "box": [1000, 240, 1020, 320], "heads": ["h1"], "palo": None, "up": None, "ganchos": 0, "figure": 4, "pentagrama": 0, "score": 0.2}
    sc = scene([h], figuras=[f])
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 16)], slash=False)]})
    consistent(out)
    assert out["figuras"] == [] and out["adornos"][0]["members"][0]["figure"] == 16 and out["adornos"][0]["slash"] is False
    assert [d["item"] for d in out["dropped"]] == ["figura"]


def test_skip_when_a_head_belongs_to_a_normal_grupo():
    hs = [head("h1", 1000, 300, "adorno", "a0"), head("h2", 1040, 300, "grupo", "g0", small=True)]
    g0 = {"id": "g0", "box": [0, 0, 1, 1], "members": [{"heads": ["h2"], "palo": None, "up": True, "ganchos": 2, "figure": 16, "left": 0, "right": 0}]}
    sc = scene(hs, adornos=[adorno("a0", "figura", [mem(["h1"], 8)])], grupos=[g0])
    out, info, _ = run(sc, {2.0: [zad("grupo", [([hs[0]["box"]], 16), ([hs[1]["box"]], 16)], slash=False)]})
    consistent(out)
    assert out["adornos"] == sc["adornos"] and out["grupos"] == sc["grupos"] and info["changes"] == []
    assert info["skipped"][0]["why"].startswith("grupo-head")


def test_skip_when_a_unit_would_lose_part_of_its_heads():
    hs = [head("h1", 1000, 300, "adorno", "a0"), head("h2", 1040, 300, "adorno", "a0"), head("h3", 1080, 300, "orphan")]
    a0 = adorno("a0", "grupo", [mem(["h1"], 8, 0, 1), mem(["h2"], 8, 1, 0)])
    sc = scene(hs, adornos=[a0])
    out, info, _ = run(sc, {2.0: [zad("grupo", [([hs[1]["box"]], 16), ([hs[2]["box"]], 16)], slash=False)]})
    consistent(out)
    assert out["adornos"] == sc["adornos"] and out["orphans"] == ["h3"] and info["changes"] == []
    assert info["skipped"][0]["why"] == "partial-units"
    # a figura that keeps a head out of H too
    f = {"id": "f1", "box": [0, 0, 1, 1], "heads": ["h1", "h2"], "palo": None, "up": None, "ganchos": 0, "figure": 4, "pentagrama": 0, "score": 0.2}
    hs = [head("h1", 1000, 300, "figura", "f1"), head("h2", 1000, 330, "figura", "f1"), head("h3", 1040, 300, "orphan")]
    sc = scene(hs, figuras=[f])
    out, info, _ = run(sc, {2.0: [zad("grupo", [([hs[0]["box"]], 16), ([hs[2]["box"]], 16)], slash=False)]})
    assert out["figuras"] == sc["figuras"] and info["skipped"][0]["why"] == "partial-units"


def test_skip_head_without_scene_head_and_normal_head():
    h = head("h1", 1000, 300, "orphan")
    sc = scene([h])
    far = [1300.0, 300.0, 1320.0, 320.0]
    out, info, _ = run(sc, {2.0: [zad("grupo", [([h["box"]], 16), ([far], 16)], slash=False)]})
    assert out["adornos"] == [] and info["skipped"][0]["why"] == "member-without-head" and info["new_heads"] == 1
    big = head("h2", 1000, 300, "figura", "f9", small=False)
    sc = scene([head("h1", 1040, 300, "orphan"), big], figuras=[{"id": "f9", "box": [0, 0, 1, 1], "heads": ["h2"], "palo": None, "up": None, "ganchos": 0, "figure": 4, "pentagrama": 0, "score": 1.0}])
    out, info, _ = run(sc, {2.0: [zad("grupo", [([sc["heads"][0]["box"]], 16), ([big["box"]], 16)], slash=False)]})
    assert out["adornos"] == [] and info["skipped"][0]["why"].startswith("normal-head")


def test_min_votes():
    h = head("h30", 1000, 300, "orphan")
    sc = scene([h])
    ad = zad("figura", [([h["box"]], 8)], slash=False)
    out, info, _ = run(sc, {2.0: [ad]}, min_votes=2)
    assert out["adornos"] == [] and info["skipped"][0]["why"].startswith("votes 1")
    out, info, _ = run(sc, {1.7: [ad], 2.0: [ad]}, min_votes=2)
    assert len(out["adornos"]) == 1 and info["changes"][0]["votes"] == 2
    out, info, _ = run(sc, {2.0: [ad]}, min_votes=1)
    assert len(out["adornos"]) == 1


def test_adornos_in_time_are_left_out():
    h = head("h30", 1000, 300, "orphan")
    sc = scene([h])
    out, info, _ = run(sc, {2.0: [zad("figura", [([h["box"]], 8)], in_time=True)]})
    assert out["adornos"] == [] and info["changes"] == [] and info["parts"][0]["cover"]["2.0"] == 0


def test_ids_unique_with_two_parts_and_existing_ids():
    h1, h2 = head("h1", 300, 300, "orphan"), head("h2", 1200, 300, "orphan")
    old = adorno("a5", "figura", [mem(["h9"], 8)])
    sc = scene([h1, h2, head("h9", 700, 300, "adorno", "a5", small=False)], adornos=[old])
    by = [{2.0: [zad("figura", [([h1["box"]], 8)])]}, {}, {2.0: [zad("figura", [([h2["box"]], 16)])]}]   # the middle part is the head of the old adorno a5 (a seed too): nothing read
    out, info, det = run(sc, by)
    consistent(out)
    assert len(info["parts"]) == 3 and info["parts"][0]["x1"] < info["parts"][2]["x0"] and len(det.calls) == 9
    assert [a["id"] for a in out["adornos"]] == ["a5", "a6", "a7"]


def test_small_staff_seeds_are_not_read():
    h = head("h1", 1000, 300, "orphan")
    sc = scene([h])
    sc["staffs"][0]["small"] = True
    out, info = Z.apply_to_scene(sc, IMG, det=object())   # a detector that has no detect: it is never called
    assert out == sc and info["parts"] == []


def test_off_and_no_seed_give_an_equal_scene_without_the_detector():
    class Boom:
        def detect(self, *a, **k):
            raise AssertionError("the detector must not be called")

    sc, g = p0072()
    out, info = Z.apply_to_scene(sc, IMG, det=Boom(), on=False)
    assert out == sc and out is not sc and "adornozoom" not in out["params"]
    Z.ON = False
    out, info = Z.apply_to_scene(sc, IMG, det=Boom())
    assert out == sc
    Z.ON = True
    big = scene([head("h1", 1000, 300, "orphan", small=False)])
    out, info = Z.apply_to_scene(big, IMG, det=Boom())
    assert out == big and "adornozoom" not in out["params"]


def test_params_written_and_serializable():
    sc, g = p0072()
    out, info, _ = run(sc, {2.0: [g]})
    p = out["params"]["adornozoom"]
    assert set(p) >= {"parts", "changes", "skipped", "new_heads", "cfg", "seconds"} and set(p["parts"][0]) == {"x0", "x1", "seeds", "cover", "chosen"}
    assert p["parts"][0]["seeds"] == ["h54", "h55"] and p["parts"][0]["x0"] == 1000 - 96 and p["parts"][0]["x1"] == 1070 + 96
    json.dumps(out)
    assert info is p


def test_place_switch():
    h = head("h1", 1000, 300, "orphan", place=-3)
    sc = scene([h])
    ad = lambda pl: {**zad("figura", [([h["box"]], 8)]), "members": [{**zad("figura", [([h["box"]], 8)])["members"][0], "heads": [{"box": h["box"], "place": pl}]}]}
    out, info, _ = run(sc, {1.35: [ad(-2)], 1.7: [ad(-2)], 2.0: [ad(-2)]}, place=True)
    assert out["heads"][0]["place"] == -2 and any(c["kind"] == "place" for c in info["changes"])
    out, info, _ = run(sc, {1.35: [ad(-2)], 1.7: [ad(-2)], 2.0: [ad(-1)]}, place=True)
    assert out["heads"][0]["place"] == -3                                     # the scales do not agree
    out, info, _ = run(sc, {1.35: [ad(-2)], 1.7: [ad(-2)], 2.0: [ad(-2)]})
    assert out["heads"][0]["place"] == -3                                     # switch off (default)
    out, info, _ = run(sc, {1.35: [ad(0)], 1.7: [ad(0)], 2.0: [ad(0)]}, place=True)
    assert out["heads"][0]["place"] == -3                                     # off by more than one


def test_configure_and_env_json(monkeypatch):
    Z.configure(scales=[1.5, 2.5], min_votes=3)
    assert Z.CFG["scales"] == (1.5, 2.5) and Z.CFG["min_votes"] == 3
    with pytest.raises(KeyError):
        Z.configure(nope=1)


# ------------------------------------------------------------------------------------------------------------------------------ the supervisor's guards (convert_up, cue_sp)

def _up_down(box, up):
    ad = zad("figura", [([box], 8)], slash=False)
    ad["members"][0]["up"] = up
    return ad


def test_convert_needs_a_palo_up():
    h = head("h30", 1000, 300, "orphan")
    sc = scene([h])
    for up in (False, None):
        out, info, _ = run(sc, {2.0: [_up_down(h["box"], up)]})
        assert out["adornos"] == [] and out["orphans"] == ["h30"] and info["changes"] == []
        assert info["skipped"][0]["why"] == "palo-not-up"
    out, info, _ = run(sc, {2.0: [_up_down(h["box"], True)]})
    assert len(out["adornos"]) == 1 and out["adornos"][0]["members"][0]["up"] is True
    Z.configure(convert_up=False)
    out, info, _ = run(sc, {2.0: [_up_down(h["box"], False)]})
    consistent(out)
    assert len(out["adornos"]) == 1 and out["adornos"][0]["members"][0]["up"] is False and info["changes"][0]["kind"] == "convert"


def _with_neighbour(dx_sp, owner="orphan", pent=0):
    """an orphan h30 to convert and a second head whose centre is dx_sp spaces to its right"""
    h = head("h30", 1000, 300, "orphan")
    n = head("h31", 1000 + dx_sp * 24, 300, owner, "a9" if owner == "adorno" else None, pent=pent)
    adorno_n = [adorno("a9", "figura", [mem(["h31"], 8)])] if owner == "adorno" else []
    sc = scene([h, n], adornos=adorno_n)
    # the neighbour is a seed too (a part of its own, read empty)
    out, info, _ = run(sc, [{2.0: [zad("figura", [([h["box"]], 8)], slash=False)]}, {}])
    return out, info


def test_cue_context_blocks_a_convert_near_another_small_note():
    out, info = _with_neighbour(5)
    assert out["adornos"] == [] and out["orphans"] == ["h30", "h31"]
    assert info["skipped"][0]["why"].startswith("cue-context") and "h31" in info["skipped"][0]["why"]
    out, info = _with_neighbour(6)
    consistent(out)
    assert [a["members"][0]["heads"] for a in out["adornos"]] == [["h30"]] and info["changes"][0]["kind"] == "convert"
    out, info = _with_neighbour(2, owner="adorno")        # an adorno head is no cue
    consistent(out)
    assert any(c["kind"] == "convert" for c in info["changes"]) and not any(s["why"].startswith("cue-context") for s in info["skipped"])
    out, info = _with_neighbour(2, pent=1)                # another pentagrama
    assert any(c["kind"] == "convert" for c in info["changes"]) and not any(s["why"].startswith("cue-context") for s in info["skipped"])
    Z.configure(cue_sp=0)                                 # guard off
    out, info = _with_neighbour(2)
    assert any(c["kind"] == "convert" for c in info["changes"])


def test_merge_of_p0072_is_not_blocked_by_its_own_heads():
    sc, g = p0072()
    assert Z.CFG["cue_sp"] and Z.CFG["convert_up"]
    out, info, _ = run(sc, {2.0: [g]})
    assert [c["kind"] for c in info["changes"]] == ["merge"] and info["skipped"] == []
    # ... but a third small head of the same pentagrama within 5 spaces blocks it
    sc2 = scene(sc["heads"] + [head("h56", 1120, 300, "orphan")], figuras=sc["figuras"], adornos=sc["adornos"])
    out, info, _ = run(sc2, [{2.0: [g]}, {}])
    assert info["changes"] == [] and info["skipped"][0]["why"].startswith("cue-context")


def test_figure_needs_votes():
    """a member's figure (and a figura's slash) change only when ``figure_votes`` reads give the new value"""
    hs = [head("h1", 1000, 300, "adorno", "a0")]
    a = {"id": "a0", "box": [990, 200, 1012, 312], "kind": "figura", "slash": False,
         "members": [{"heads": ["h1"], "palo": [1008, 200, 1011, 300], "up": True, "ganchos": 0, "figure": 4, "left": 0, "right": 0}], "polys": [], "pentagrama": 0, "score": 0.5}
    sc = scene(hs, adornos=[a])
    one = {1.7: [zad("figura", [([hs[0]["box"]], 8)], slash=True)]}
    out, info, _ = run(sc, one)
    assert out["adornos"][0]["members"][0]["figure"] == 4 and out["adornos"][0]["slash"] is False
    two = {1.7: [zad("figura", [([hs[0]["box"]], 8)], slash=True)], 2.0: [zad("figura", [([hs[0]["box"]], 8)], slash=True)]}
    out, info, _ = run(sc, two)
    assert out["adornos"][0]["members"][0]["figure"] == 4 and out["adornos"][0]["slash"] is True   # gancho_native: the 1.35 read must give the gancho too
    native = {1.35: [zad("figura", [([hs[0]["box"]], 8)], slash=True)], 1.7: [zad("figura", [([hs[0]["box"]], 8)], slash=True)]}
    out, info, _ = run(sc, native)
    assert out["adornos"][0]["members"][0]["figure"] == 8 and out["adornos"][0]["slash"] is True


def test_fill_adds_a_missed_head_of_an_adorno_chord():
    """``fill``: a filled small head on the chord's column at a free place 2+ places from its heads becomes a head of the adorno; an empty place, or one next to a head, does not"""
    import cv2

    hs = [head("h1", 1000, 124 - 10, "adorno", "a0", place=6), head("h2", 1000, 196 - 10, "adorno", "a0", place=0)]
    a = {"id": "a0", "box": [990, 60, 1025, 206], "kind": "figura", "slash": True,
         "members": [{"heads": ["h1", "h2"], "palo": [1018, 60, 1021, 200], "up": True, "ganchos": 1, "figure": 8, "left": 0, "right": 0}], "polys": [], "pentagrama": 0, "score": 0.5}
    sc = scene(hs, adornos=[a])
    img = IMG.copy()
    cv2.circle(img, (1010, 196 - 3 * 12), 10, 0, -1)          # place 3
    cv2.circle(img, (1010, 196 - 5 * 12), 10, 0, -1)          # place 5: next to the head at 6, left alone
    S = Z._Scene(copy.deepcopy(sc))
    info = {"changes": []}
    Z.fill_chords(S, img, Z.CFG, info)
    assert [c["place"] for c in info["changes"]] == [3]
    new = info["changes"][0]["heads"][0]
    assert S.H[new]["owner"] == "adorno" and S.H[new]["of"] == "a0" and S.H[new]["small"] is True
    assert S.s["adornos"][0]["members"][0]["heads"] == ["h1", new, "h2"]
    S2 = Z._Scene(copy.deepcopy(sc))
    info2 = {"changes": []}
    Z.fill_chords(S2, IMG, Z.CFG, info2)                     # white image: nothing
    assert info2["changes"] == []
