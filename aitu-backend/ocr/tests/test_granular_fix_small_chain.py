"""3B.4.16 the chain (``lab/granular/fix/small/chain``) and the rule ``small-run-out-of-grupo``, on synthetic scenes."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lab.granular.fix.small import chain as CHN  # noqa: E402
from lab.granular.fix.small import rules as R  # noqa: E402
from lab.granular.fix.small import size as SZ  # noqa: E402


def staff(i=0, sp=24.0):
    y0 = 200.0
    return {"index": i, "small": False, "lines": [[x, *[y0 + sp * k for k in range(5)]] for x in range(0, 641, 32)]}


def head(hid, cx, cy, w, pent=0, small=False, owner="figura"):
    return {"id": hid, "box": [cx - w / 2.0, cy - w * 0.4, cx + w / 2.0, cy + w * 0.4], "pentagrama": pent, "place": 2, "hollow": False, "small": small, "score": 0.9, "owner": owner, "of": None}


def scene(heads, grupos=()):
    return {"image": {"kind": "linea", "id": "synthetic-linea", "size": [700, 500]}, "staffs": [staff()], "heads": list(heads), "grupos": list(grupos), "figuras": [], "adornos": [], "orphans": [], "params": {}}


def base():
    """three normal heads (30 px) and four small ones (20 px) on one línea: the size step marks the small ones"""
    hs = [head(f"n{i}", 60.0 + 80 * i, 260.0, 30) for i in range(3)] + [head(f"s{i}", 340.0 + 40 * i, 260.0, 20) for i in range(4)]
    return scene(hs)


def dump(s):
    return json.dumps(s, sort_keys=True)


def no_net(monkeypatch):
    """the steps that would load a network or a model are replaced by identity steps"""
    from lab.granular.fix.small import heads as HD
    from lab.granular.fix.small import signs as SG
    calls = []
    monkeypatch.setattr(SG, "apply", lambda s, img=None, *a, **k: (calls.append("signs") or (copy.deepcopy(s), {})))
    monkeypatch.setattr(HD, "apply", lambda s, img=None, *a, **k: (calls.append("heads") or (copy.deepcopy(s), {})))
    return calls


def test_default_steps_and_all():
    assert CHN.ALL == ("size", "chords", "place", "signs", "heads")
    assert set(CHN.MODULES) == set(CHN.ALL) and all(v == f"lab.granular.fix.small.{k}" for k, v in CHN.MODULES.items())
    assert CHN.steps() == ["size", "chords", "place", "signs", "heads"]


def test_steps_parsing(monkeypatch):
    monkeypatch.setattr(CHN, "STEPS", " place , size ,")
    assert CHN.steps() == ["place", "size"]
    monkeypatch.setattr(CHN, "STEPS", "")
    assert CHN.steps() == []


def test_unknown_step_raises(monkeypatch):
    monkeypatch.setattr(CHN, "STEPS", "size,nope,other")
    with pytest.raises(ValueError, match="nope"):
        CHN.steps()
    with pytest.raises(ValueError):
        CHN.apply(base(), None)


def test_names_empty_is_an_identical_copy():
    sc = base()
    before = dump(sc)
    for out, info in (CHN.apply(sc, None, names=[]), CHN.off(sc, None)):
        assert dump(out) == before and out is not sc and info == {}
    assert dump(sc) == before


def test_names_size_equals_size_alone():
    sc = base()
    before = dump(sc)
    out, info = CHN.apply(sc, None, names=["size"])
    alone, ialone = SZ.apply(sc, None)
    assert dump(out) == dump(alone) and info == {"size": ialone}
    assert {h["id"] for h in out["heads"] if h["small"]} == {"s0", "s1", "s2", "s3"}
    assert dump(sc) == before


def test_default_chain_with_mocked_networks(monkeypatch):
    calls = no_net(monkeypatch)
    monkeypatch.setattr(CHN, "STEPS", ",".join(CHN.ALL))
    sc = base()
    before = dump(sc)
    out, info = CHN.step(sc, None)
    assert calls == ["signs", "heads"]  # in the order of the chain, once each
    assert "size" in info and out["params"]["small_size"]["ref"] == 30.0 and out["heads"][-1]["small"]
    assert dump(sc) == before and out is not sc


def test_order_and_env_steps(monkeypatch):
    order = []
    for n in CHN.ALL:
        mod = __import__(CHN.MODULES[n], fromlist=["apply"])
        monkeypatch.setattr(mod, "apply", (lambda name: lambda s, img=None, *a, **k: (order.append(name) or (copy.deepcopy(s), {name: 1})))(n))
    monkeypatch.setattr(CHN, "STEPS", "heads,size")
    out, info = CHN.step(base(), None)
    assert order == ["heads", "size"] and info == {"heads": {"heads": 1}, "size": {"size": 1}}
    order.clear()
    monkeypatch.setattr(CHN, "STEPS", "")
    out, info = CHN.step(base(), None)
    assert order == [] and info == {}


def test_unchanged_input_when_a_step_adds_data(monkeypatch):
    calls = no_net(monkeypatch)
    sc = base()
    before = dump(sc)
    CHN.apply(sc, None, names=["size", "place", "signs"])
    assert calls == ["signs"] and dump(sc) == before


# ------------------------------------------------------------------------------------------ the rule small-run-out-of-grupo
SX, SY = 400.0, 260.0  # the small head's centre
BEAM = [[300.0, 150.0], [500.0, 150.0], [500.0, 160.0], [300.0, 160.0]]


def rule_scene(small_flag=True):
    """a línea of one staff: normal heads (30 px), the small head s0 (20 px) with its palo up to the beam of grupo g0; the head ids have the pentagrama 0"""
    hs = [head(f"n{i}", 60.0 + 60 * i, 260.0, 30) for i in range(3)] + [head("s0", SX, SY, 20, small=small_flag)]
    g = {"id": "g0", "pentagramas": [0], "members": [{"heads": ["n0"]}], "polys": [{"points": [list(p) for p in BEAM]}]}
    return scene(hs, grupos=[g])


def rule_image(stem=True):
    img = np.full((500, 700), 255, np.uint8)
    cv2.ellipse(img, (int(SX), int(SY)), (10, 8), 0, 0, 360, 0, -1)
    if stem:
        x = int(SX + 10 - 1)  # the stem up stands at the right edge of the head
        cv2.line(img, (x, 155), (x, int(SY)), 0, 3)
    return img


def rule_inputs(reading):
    lin = rule_scene()
    boxes = {"heads": [{"line": 2, "part": "U", "unit": 0, "head": 0, "id": "s0", "box": lin["heads"][-1]["box"]}]}
    return dict(lin, _linea=copy.deepcopy(lin)), reading, boxes


NO_GRUPO = "ann 1\nctx U=treble key=0\nU: C4:8 up\n"
IN_GRUPO = "ann 1\nctx U=treble key=0\nU: C4:8 up b1\n"


def only_rule(vs, name="small-run-out-of-grupo"):
    return [v for v in vs if v["rule"] == name]


@pytest.fixture
def stem_img(monkeypatch):
    holder = {"img": rule_image(True)}
    monkeypatch.setattr(R, "_grey", lambda name: holder["img"] if name == "synthetic-linea" else None)
    return holder


def test_run_out_of_grupo_one_violation(stem_img):
    crop, reading, boxes = rule_inputs(NO_GRUPO)
    assert SZ.measure(crop["_linea"])["s0"]["small"]
    v = R.small_run_out_of_grupo(crop, reading, boxes)
    assert len(v) == 1 and v[0]["rule"] == "small-run-out-of-grupo" and v[0]["heads"] == ["s0"] and v[0]["line"] == 2 and "g0" in v[0]["detail"]
    assert only_rule(R.check(crop, reading, boxes)) == v
    assert "small-run-out-of-grupo" in R.RULES


def test_run_out_of_grupo_no_stem_ink(stem_img):
    stem_img["img"] = rule_image(False)
    crop, reading, boxes = rule_inputs(NO_GRUPO)
    assert R.small_run_out_of_grupo(crop, reading, boxes) == []


def test_run_out_of_grupo_written_in_a_grupo(stem_img):
    crop, reading, boxes = rule_inputs(IN_GRUPO)
    assert R.small_run_out_of_grupo(crop, reading, boxes) == []


def test_run_out_of_grupo_other_cases(stem_img):
    crop, reading, boxes = rule_inputs(NO_GRUPO)
    assert R.small_run_out_of_grupo(crop, reading, None) == []
    assert R.small_run_out_of_grupo(crop, "", boxes) == []
    assert R.small_run_out_of_grupo({"heads": []}, reading, boxes) == []  # no _linea
    # a gr unit is a grace note: not a run
    assert R.small_run_out_of_grupo(crop, NO_GRUPO.replace("up", "gr"), boxes) == []
    # the head is not small (30 px wide among normals and the scene flag off)
    big = copy.deepcopy(crop)
    b = big["_linea"]["heads"][-1]
    b["box"] = [SX - 15, SY - 12, SX + 15, SY + 12]
    b["small"] = False
    assert R.small_run_out_of_grupo(big, reading, boxes) == []
    # a línea whose image is not found
    stem_img["img"] = None
    assert R.small_run_out_of_grupo(crop, reading, boxes) == []


def test_run_out_of_grupo_beam_too_far_or_beside(stem_img):
    crop, reading, boxes = rule_inputs(NO_GRUPO)
    far = copy.deepcopy(crop)
    far["_linea"]["grupos"][0]["polys"][0]["points"] = [[300.0, 40.0], [500.0, 40.0], [500.0, 50.0], [300.0, 50.0]]  # > 4.5 spaces up
    assert R.small_run_out_of_grupo(far, reading, boxes) == []
    side = copy.deepcopy(crop)
    side["_linea"]["grupos"][0]["polys"][0]["points"] = [[100.0, 150.0], [250.0, 150.0], [250.0, 160.0], [100.0, 160.0]]  # does not span the head's x
    assert R.small_run_out_of_grupo(side, reading, boxes) == []
    other = copy.deepcopy(crop)
    other["_linea"]["grupos"][0]["pentagramas"] = [1]
    assert R.small_run_out_of_grupo(other, reading, boxes) == []
