"""The size step and the rule of 3B.4.16 (``lab/granular/fix/small``) on synthetic scenes."""

import copy
import json

from lab.granular.fix.small import rules as R
from lab.granular.fix.small import size as SZ


def staff(i=0, sp=24.0, small=False):
    y0 = 100.0 + 300 * i
    return {"index": i, "small": small, "lines": [[x, *[y0 + sp * k for k in range(5)]] for x in (0, 32, 64)]}


def head(i, w, pent=0, small=False, owner="grupo", x=None):
    x0 = x if x is not None else 40.0 * i
    return {"id": f"h{i}", "box": [x0, 100.0, x0 + w, 100.0 + w * 0.9], "pentagrama": pent, "place": 0, "hollow": None, "small": small, "score": 0.9, "owner": owner, "of": None}


def scene(heads, grupos=(), figuras=(), adornos=(), staffs=None):
    return {"staffs": staffs or [staff()], "heads": list(heads), "grupos": list(grupos), "figuras": list(figuras), "adornos": list(adornos), "orphans": [], "params": {}}


def grupo(ids):
    return {"id": "g0", "members": [{"heads": [i]} for i in ids]}


def flags(sc):
    return {h["id"]: h["small"] for h in sc["heads"]}


def normal_and_run():
    hs = [head(i, 30) for i in range(4)] + [head(i, 20) for i in range(4, 10)]
    return scene(hs, grupos=[grupo([f"h{i}" for i in range(4, 10)])], figuras=[{"id": "f0", "heads": [f"h{i}"]} for i in range(4)])


def test_run_of_six_becomes_small():
    out, info = SZ.apply(normal_and_run())
    f = flags(out)
    assert all(not f[f"h{i}"] for i in range(4)) and all(f[f"h{i}"] for i in range(4, 10))
    assert info["changed"] == 6
    ch = out["params"]["small_size"]
    assert ch["ref"] == 30.0 and {c["id"] for c in ch["changed"]} == {f"h{i}" for i in range(4, 10)}


def test_no_normal_head_uses_default_ref():
    hs = [head(i, 20) for i in range(5)]
    out, _ = SZ.apply(scene(hs, grupos=[grupo([h["id"] for h in hs])]))
    assert out["params"]["small_size"]["ref"] == 29.0 and all(flags(out).values())


def test_small_staff_and_adorno_untouched():
    hs = [head(i, 30) for i in range(4)] + [head(4, 14, pent=1), head(5, 14, pent=1), head(6, 18, owner="adorno")]
    sc = scene(hs, staffs=[staff(0), staff(1, sp=15.0, small=True)], adornos=[{"id": "a0", "members": [{"heads": ["h6"]}]}])
    out, _ = SZ.apply(sc)
    assert not any(flags(out).values())
    assert SZ.measure(sc)["h4"]["skip"] and not SZ.measure(sc)["h0"]["skip"]
    # a staff of 15 px spaces without the flag is small too (below 0.85 of the largest)
    sc["staffs"][1]["small"] = False
    assert SZ.measure(sc)["h4"]["skip"]


def test_off_is_identical():
    sc = normal_and_run()
    before = json.dumps(sc)
    out, _ = SZ.apply(sc, on=False)
    assert json.dumps(out) == before and out is not sc
    out2, _ = SZ.step_off(sc, None)
    assert json.dumps(out2) == before
    assert json.dumps(sc) == before  # the input is never changed


def test_module_switch(monkeypatch):
    monkeypatch.setattr(SZ, "ON", False)
    sc = normal_and_run()
    assert json.dumps(SZ.step(sc, None)[0]) == json.dumps(sc)


def test_vote_grupo_of_five_small_one_normal():
    hs = [head(i, 30) for i in range(4)] + [head(i, 20) for i in range(4, 9)] + [head(9, 30)]
    sc = scene(hs, grupos=[grupo([f"h{i}" for i in range(4, 10)])])
    out, _ = SZ.apply(sc)
    assert all(flags(out)[f"h{i}"] for i in range(4, 10))
    off, _ = SZ.apply(sc, cfg=SZ.Cfg(vote=False))
    assert not flags(off)["h9"] and flags(off)["h4"]


def test_vote_normal_majority_keeps_normal():
    hs = [head(i, 30) for i in range(6)] + [head(6, 20)]
    sc = scene(hs, grupos=[grupo([f"h{i}" for i in range(7)])])
    assert not any(flags(SZ.apply(sc)[0]).values())


def test_unset_variant():
    hs = [head(i, 30) for i in range(4)] + [head(4, 29, small=True)]
    sc = scene(hs, figuras=[{"id": "f0", "heads": ["h4"]}])
    assert flags(SZ.apply(sc)[0])["h4"]  # the scene's flag is kept by default
    out, _ = SZ.step_unset(sc, None)
    assert not flags(out)["h4"]


def test_scene_flag_is_kept():
    hs = [head(i, 30) for i in range(4)] + [head(4, 26, small=True)]
    out, _ = SZ.apply(scene(hs, figuras=[{"id": "f0", "heads": ["h4"]}]), cfg=SZ.Cfg(unset=True))
    assert flags(out)["h4"]  # ratio 0.87 < 0.88


# ------------------------------------------------------------------------------------------ the rule
READ = "ann 1\nctx U=treble key=0\nU: C4:8 up b1\nU: D4:8 up b1 sm\nU: E4:8 up b1\n"


def rule_inputs(reading=READ):
    hs = [head(0, 30), head(1, 18), head(2, 18)]
    lin = scene(hs, grupos=[grupo(["h0", "h1", "h2"])])
    boxes = {"heads": [{"line": i + 2, "part": "U", "unit": 0, "head": 0, "id": f"h{i}", "box": h["box"]} for i, h in enumerate(hs)]}
    crop = dict(lin, _linea=copy.deepcopy(lin))
    return crop, reading, boxes


def test_rule_one_violation_per_unit():
    crop, reading, boxes = rule_inputs()
    v = R.check(crop, reading, boxes)
    # h0 is normal (ratio 1), h1 is in a unit with sm, h2 (18/29 = 0.62) in a unit without
    assert [x["heads"] for x in v] == [["h2"]] and v[0]["rule"] == "small-head-read-normal" and v[0]["line"] == 4
    assert "small-head-read-normal" in R.RULES


def test_rule_gr_and_missing_boxes():
    crop, reading, boxes = rule_inputs(READ.replace("E4:8 up b1", "E4:8 gr"))
    assert R.check(crop, reading, boxes) == []
    assert R.check(crop, READ, None) == []
    boxes["heads"] = [dict(e, id="nope") for e in boxes["heads"]]
    assert R.check(crop, READ, boxes) == []


def test_rule_two_heads_one_unit():
    reading = "ann 1\nctx U=treble key=0\nU: C4,E4:8 up b1\n"
    hs = [head(0, 18), head(1, 18), head(2, 30), head(3, 30), head(4, 30)]
    lin = scene(hs)
    boxes = {"heads": [{"line": 2, "part": "U", "unit": 0, "head": k, "id": f"h{k}", "box": hs[k]["box"]} for k in range(2)]}
    v = R.check(dict(lin, _linea=lin), reading, boxes)
    assert len(v) == 1


def test_an_orphan_on_no_staff_is_dropped():
    """the brace taken for a small head (Nocturne Op. 9 No. 1, first línea): it has no staff, and stopped the whole línea"""
    from aitu_backend.ocr.granular.fix.small import size

    ghost = {"id": "h0", "box": [32, 368, 45, 394], "pentagrama": None, "small": True, "owner": "orphan"}
    note = {"id": "h1", "box": [100, 100, 129, 124], "pentagrama": 0, "small": False, "owner": "figura"}
    staff = {"index": 0, "lines": [[0, 80, 104, 128, 152, 176], [500, 80, 104, 128, 152, 176]]}
    out, _ = size.apply({"staffs": [staff], "heads": [ghost, note]})
    assert [h["id"] for h in out["heads"]] == ["h1"]
