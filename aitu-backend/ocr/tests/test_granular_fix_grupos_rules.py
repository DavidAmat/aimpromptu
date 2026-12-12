"""The rule checks of the grupos fix (``lab/granular/fix/grupos/rules.py``, 3B.4.4) on synthetic scenes (no real file), and the runner on a crop of the base (granular val) that holds a faint-palo unit."""

import copy
from pathlib import Path

import numpy as np
import pytest

from lab.granular.fix.grupos import posthoc as PH
from lab.granular.fix.grupos import rules as R

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
STAFF = [[0, 200.0, 224.0, 248.0, 272.0, 296.0], [1000, 200.0, 224.0, 248.0, 272.0, 296.0]]


def head(i, x0, y0, owner="grupo", of="g0"):
    return {"id": i, "box": [x0, y0, x0 + 24, y0 + 20], "pentagrama": 0, "place": 2, "hollow": False, "small": False, "score": 0.9, "owner": owner, "of": of, "why": None}


def member(hid, px, left, right):
    return {"palo": [px - 2, 150.0, px + 2, 260.0], "up": True, "tip": [px, 150.0], "heads": [hid], "left": left, "right": right, "figure": 8, "score": 0.9}


def linea(extra_heads=(), extra_members=()):
    """one grupo of three members with palos up and one beam, heads on the second line from the bottom; ``extra_heads`` are orphans"""
    heads = [head("h0", 80, 250), head("h1", 280, 250), head("h2", 480, 250)] + list(extra_heads)
    g = {"id": "g0", "box": [80, 140, 504, 270], "score": 1.0, "pentagramas": [0], "members": [member("h0", 103, 0, 1), member("h1", 303, 1, 1), member("h2", 503, 1, 0)] + list(extra_members),
         "polys": [{"level": 1, "stub": False, "points": [[102.0, 150.0], [504.0, 150.0], [504.0, 166.0], [102.0, 166.0]]}]}
    return {"image": {"kind": "linea", "id": "synthetic__p0001__l1"}, "staffs": [{"index": 0, "lines": STAFF}], "heads": heads, "grupos": [g], "figuras": [], "numeros": [],
            "orphans": [h["id"] for h in heads if h["owner"] == "orphan"], "params": {}}


def crop(lin, box=(0, 0, 1000, 500), shift=(10, 20)):
    return {"_linea": lin, "_box": list(box), "_shift": list(shift), "_crop": "synthetic__c1", "heads": []}


def faint(x0=180):
    return head("h3", x0, 252, owner="orphan", of=None)


def by_rule(vs, rule):
    return [v for v in vs if v["rule"] == rule]


def test_faint_palo_one_violation_and_none_after_posthoc():
    lin = linea([faint()])
    vs = R.check(crop(lin), "", None)
    fp = by_rule(vs, "grupo-faint-palo")
    assert len(fp) == 1 and not by_rule(vs, "grupo-chord-split")
    assert fp[0]["heads"] == ["h3"] and fp[0]["grupo"] == "g0" and "h3" in fp[0]["detail"] and "g0" in fp[0]["detail"]
    assert fp[0]["box"] == [170.0, 232.0, 194.0, 252.0]  # the head's box [180, 252, 204, 272] minus the shift (10, 20)
    new, changes = PH.apply(lin)
    assert [c["rule"] for c in changes] == ["join"]
    assert not by_rule(R.check(crop(new), "", None), "grupo-faint-palo")
    assert all(v["rule"] in R.RULES for v in vs)


def test_chord_head_split():
    lin = linea([head("h4", 80, 274, owner="orphan", of=None)])  # stacked right under the first member's head
    vs = R.check(crop(lin), "", None)
    ch = by_rule(vs, "grupo-chord-split")
    assert len(ch) == 1 and ch[0]["heads"] == ["h4"] and ch[0]["grupo"] == "g0" and ch[0]["member"] == 0
    assert not by_rule(vs, "grupo-faint-palo")
    new, _ = PH.apply(lin)
    assert not by_rule(R.check(crop(new), "", None), "grupo-chord-split")


def test_unit_outside_the_crop_box_is_not_counted():
    lin = linea([faint()])
    assert len(by_rule(R.check(crop(lin, box=(0, 0, 1000, 500)), "", None), "grupo-faint-palo")) == 1
    assert not by_rule(R.check(crop(lin, box=(0, 0, 150, 500)), "", None), "grupo-faint-palo")  # the head's centre (192) is outside
    lin = linea([head("h4", 80, 274, owner="orphan", of=None)])
    assert not by_rule(R.check(crop(lin, box=(300, 0, 1000, 500)), "", None), "grupo-chord-split")


def test_inferred_member_is_tested_on_its_box_not_flagged_when_it_touches_a_poly(monkeypatch):
    new, _ = PH.apply(linea([faint()]))
    inf = [m for m in new["grupos"][0]["members"] if m.get("inferred") == "join"]
    assert len(inf) == 1
    assert not R.check(crop(new), "", None)  # no image: boxes only; the inferred palo touches the beam
    # with an image that has no ink at all: the inked members are flagged (palo touches no poly), the inferred one is not (box test)
    monkeypatch.setattr(R, "_grey", lambda name: np.full((600, 1100), 255, np.uint8))
    c = by_rule(R.check(crop(new), "", None), "grupo-palo-no-poly")
    assert len(c) == 3 and all(v["code"] == "c" for v in c)
    # an inferred palo that stands far from the beams is flagged
    far = copy.deepcopy(new)
    k = next(i for i, m in enumerate(far["grupos"][0]["members"]) if m.get("inferred"))
    far["grupos"][0]["members"][k]["palo"] = [200.0, 400.0, 204.0, 440.0]
    monkeypatch.setattr(R, "_grey", lambda name: None)
    c = by_rule(R.check(crop(far), "", None), "grupo-palo-no-poly")
    assert len(c) == 1 and "palo %d" % k in c[0]["detail"]


def test_old_rules_code_a_c_e_and_staffs():
    lin = linea()
    lin["grupos"][0]["polys"].append({"level": 2, "stub": False, "points": [[102.0, 400.0], [200.0, 400.0], [200.0, 410.0], [102.0, 410.0]]})  # a beam no palo touches, far below
    vs = R.check(crop(lin), "", None)
    assert by_rule(vs, "grupo-poly-no-palo") and by_rule(vs, "grupo-white-gap")
    assert not by_rule(vs, "grupo-palo-no-poly")
    # a beam inside the staff where the grupo has no head: the staff of the heads is the second one
    lin = linea()
    lin["staffs"].append({"index": 1, "lines": [[0, 400.0, 424.0, 448.0, 472.0, 496.0], [1000, 400.0, 424.0, 448.0, 472.0, 496.0]]})
    lin["grupos"][0]["polys"].append({"level": 2, "stub": False, "points": [[102.0, 440.0], [504.0, 440.0], [504.0, 450.0], [102.0, 450.0]]})
    vs = R.check(crop(lin), "", None)
    assert by_rule(vs, "grupo-other-pentagrama")
    assert all(v["box"] == [70.0, 120.0, 494.0, 250.0] for v in by_rule(vs, "grupo-other-pentagrama"))


def test_old_rules_only_for_grupos_with_the_box_centre_in_the_crop():
    lin = linea()
    lin["grupos"][0]["polys"].append({"level": 2, "stub": False, "points": [[102.0, 400.0], [200.0, 400.0], [200.0, 410.0], [102.0, 410.0]]})
    assert R.check(crop(lin), "", None)
    assert not R.check(crop(lin, box=(600, 0, 1000, 500)), "", None)  # the grupo's centre is at x 292


def test_clean_scene_has_no_violation_and_the_first_one_names_a_missing_image():
    assert R.check(crop(linea()), "", None) == []
    vs = R.check(crop(linea([faint()])), "", None)
    assert "no image" in vs[0]["detail"] and sum("no image" in v["detail"] for v in vs) == 1


def test_sampled_staffs_follow_the_bend():
    st = R.SampledStaffs([{"lines": [[0, 100.0, 124.0, 148.0, 172.0, 196.0], [32, 100.0, 124.0, 148.0, 172.0, 196.0], [64, 140.0, 164.0, 188.0, 212.0, 236.0]]}])
    assert len(st) == 1
    assert st.ys(32.0)[0, 0] == pytest.approx(100.0) and st.ys(48.0)[0, 0] == pytest.approx(120.0)  # the first-to-last segment would give 109.4
    assert st.of_point(10.0, 148.0) == 0


def test_check_does_not_change_its_inputs():
    new, _ = PH.apply(linea([faint(), head("h4", 80, 274, owner="orphan", of=None)]))
    lin = linea([faint(), head("h4", 80, 274, owner="orphan", of=None)])
    lin["grupos"][0]["polys"].append({"level": 2, "stub": False, "points": [[102.0, 400.0], [200.0, 400.0], [200.0, 410.0], [102.0, 410.0]]})
    for scene in (crop(lin), crop(new)):
        before = copy.deepcopy(scene)
        boxes = {"a": [1, 2, 3, 4]}
        bb = copy.deepcopy(boxes)
        R.check(scene, "ann", boxes)
        assert scene == before and boxes == bb


@pytest.mark.skipif(not (BASE / "gval" / "reader").exists(), reason="base4 absent")
def test_runner_on_a_real_crop_of_the_base_with_a_faint_palo_unit():
    from lab.granular.rules import run as RR

    c = "beethoven__sonatas_32__p0185__l7__c1"
    res = RR.run_rules([c], "val", BASE / "gval" / "scenes", BASE / "gval" / "reader", {"grupos": R}, "gval")
    assert not res["errors"] and not res["missing"]
    fp = [v for v in res["violations"] if v["rule"] == "grupo-faint-palo"]
    assert len(fp) == 1 and fp[0]["heads"] == ["h26"]
    assert set(res["counts"]["grupos"]) >= set(R.RULES)
    assert R._grey("beethoven__sonatas_32__p0185__l7") is not None  # the ink is found by the línea's name


def test_shared_palo_no_head_and_chord_second_palo_rules(monkeypatch):
    from test_granular_fix_grupos_posthoc import bridge_img, bridge_scene, two_grupos  # noqa: PLC0415

    lin = two_grupos()
    vs = R.check(crop(lin, box=(0, 0, 1000, 600)), "", None)
    sh = by_rule(vs, "grupo-shared-palo-no-head")
    assert len(sh) == 1 and sh[0]["heads"] == ["h0"] and sh[0]["grupo"] == "g1" and sh[0]["member"] == 0
    new, _ = PH.apply(lin)
    assert not by_rule(R.check(crop(new, box=(0, 0, 1000, 600)), "", None), "grupo-shared-palo-no-head")
    assert not by_rule(R.check(crop(lin, box=(600, 0, 1000, 600)), "", None), "grupo-shared-palo-no-head")  # the head is outside the crop
    b = bridge_scene()
    monkeypatch.setattr(R, "_grey", lambda name: bridge_img())
    cs = by_rule(R.check(crop(b, box=(0, 0, 1000, 600)), "", None), "grupo-chord-second-palo")
    assert len(cs) == 1 and cs[0]["heads"] == ["h0", "h1"] and cs[0]["grupo"] == "g1"
    new, _ = PH.apply(b, bridge_img())
    assert not by_rule(R.check(crop(new, box=(0, 0, 1000, 600)), "", None), "grupo-chord-second-palo")
    monkeypatch.setattr(R, "_grey", lambda name: None)
    assert not by_rule(R.check(crop(b, box=(0, 0, 1000, 600)), "", None), "grupo-chord-second-palo")  # no image: not testable
