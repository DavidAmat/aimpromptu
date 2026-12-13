"""3B.4.8 the own-beams step (``fix/subgrupos``): a synthetic línea (white, five staff lines, a grupo with a stub) where the step corrects the count, a stub that stays with its own member, the switch off,
the byte-identical ``--off`` output on real scene-6 líneas, and the two rule checks (CPU only)."""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from lab.granular.fix.subgrupos import ink
from lab.granular.fix.subgrupos import rules as R
from lab.granular.fix.subgrupos import step as ST

S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6/gval/scenes")


def _rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _scene(xs, lefts, rights, stubs, line_ys=(144, 168, 192, 216, 240)):
    """a línea of 400 x 300 px with a grupo whose palos (down, 4 px wide) stand at ``xs``; one full beam (y 228..240); ``stubs`` = [(x0, x1)] level-2 stubs (y 210..222) drawn in the ink AND as stub polys;
    the counts ``lefts`` / ``rights`` are the net's. -> (scene, grey image)"""
    img = np.full((300, 420), 255, np.uint8)
    for y in line_ys:
        img[y - 1 : y + 2, :] = 0
    members = []
    for i, x in enumerate(xs):
        img[100:241, x - 2 : x + 2] = 0
        members.append({"palo": [x - 2.0, 100.0, x + 2.0, 240.0], "up": False, "tip": [float(x), 240.0], "heads": [f"h{i}"], "left": lefts[i], "right": rights[i], "figure": ST.FIG.get(max(lefts[i], rights[i]), 8), "score": 0.9})
    img[228:241, xs[0] - 2 : xs[-1] + 2] = 0
    polys = [{"level": 1, "stub": False, "points": _rect(xs[0] - 2.0, 228.0, xs[-1] + 2.0, 240.0)}]
    for a, b in stubs:
        img[210:223, a:b] = 0
        polys.append({"level": 2, "stub": True, "points": _rect(float(a), 210.0, float(b), 222.0)})
    heads = [{"id": f"h{i}", "box": [x - 14.0, 90.0, x - 2.0, 100.0], "owner": "grupo", "of": "g0", "small": False, "pentagrama": 0, "place": 4} for i, x in enumerate(xs)]
    rows = [[0.0] + [float(y) for y in line_ys], [419.0] + [float(y) for y in line_ys]]
    scene = {"version": "t", "image": {"kind": "linea", "id": "t", "size": [420, 300], "space": 24}, "staffs": [{"index": 0, "role": "main", "extra": False, "small": False, "x0": 0.0, "x1": 419.0, "lines": rows}],
             "heads": heads, "grupos": [{"id": "g0", "box": [xs[0] - 2.0, 90.0, xs[-1] + 2.0, 241.0], "pentagramas": [0], "members": members, "polys": polys}], "adornos": [], "params": {"runs": {}}}
    return scene, img


def test_missed_stub_is_counted():
    # the stub (x 176..200) belongs to member 1 (palo at x 200): the net counts 1 on its left, the ink 2; the sides that the ink can count in the rest of the grupo agree
    sc, img = _scene([100, 200, 300], [0, 1, 1], [1, 1, 0], [(176, 199)])
    new, info = ST.apply(sc, img)
    m = new["grupos"][0]["members"]
    assert info["changes"] == 1
    assert (m[1]["left"], m[1]["right"], m[1]["figure"]) == (2, 1, 16)
    assert (m[0]["right"], m[2]["left"]) == (1, 1)
    c = new["params"]["subgrupos"]["changes"][0]
    assert (c["grupo"], c["member"], c["side"], c["old"], c["new"]) == ("g0", 1, "left", 1, 2)
    assert c["cols"] and c["t"] > 0 and "gap" in c
    assert sc["grupos"][0]["members"][1]["left"] == 1 and "subgrupos" not in sc["params"]  # the input is not changed


def test_staff_line_next_to_a_stub_is_dropped():
    # the net took the staff line through the stub for a second level on the left of member 1 (left 3 but one stub and one beam); the ink counts 2
    sc, img = _scene([100, 200, 300], [0, 3, 1], [1, 1, 0], [(176, 199)])
    new, _ = ST.apply(sc, img)
    assert new["grupos"][0]["members"][1]["left"] == 2 and new["grupos"][0]["members"][1]["figure"] == 16


def test_stub_stays_with_its_own_member():
    # the stub is member 1's (right of its palo, x 204..228); the net gave it to member 2 (counts 1 / 2): both sides are wrong at once. The ink counts the stub on member 1's right only
    sc, img = _scene([100, 200, 300], [0, 1, 2], [1, 1, 0], [(204, 228)])
    sc["grupos"][0]["members"][1]["right"] = 1
    cfg = dataclasses.replace(ST.CFG, pair_excl=True)
    new, info = ST.apply(sc, img, cfg=cfg)
    m = new["grupos"][0]["members"]
    assert (m[1]["right"], m[2]["left"]) == (2, 1)  # the stub goes to member 1, member 2 keeps its one beam
    assert m[1]["figure"] == 16 and m[2]["figure"] == 8
    # the ink never gives a stub to the neighbour: member 2's own count is 1 whatever stands right of member 1's palo
    t, gap = ink.beam_metrics(img, sc["grupos"][0])
    n2, _ = ink.side_count(img, sc["grupos"][0], sc["grupos"][0]["members"][2], "left", t, gap)
    assert n2 == 1


def test_outer_sides_and_unmeasured_grupos_stay():
    sc, img = _scene([100, 200, 300], [1, 1, 1], [1, 1, 1], [(176, 199)])  # the left of member 0 and the right of member 2 are outer sides
    sc["grupos"][0]["members"][0]["left"] = 3
    new, info = ST.apply(sc, img)
    assert new["grupos"][0]["members"][0]["left"] == 3 and info["changes"] == 1  # only member 1's left changes (1 -> 2)
    # a grupo with one member has no inner side
    one, im1 = _scene([100], [0], [0], [])
    one["grupos"][0]["members"][0]["left"] = 1
    assert ST.apply(one, im1)[1]["changes"] == 0


def test_switch_off_returns_the_input():
    sc, img = _scene([100, 200, 300], [0, 1, 1], [1, 1, 0], [(176, 199)])
    before = copy.deepcopy(sc)
    new, info = ST.apply(sc, img, on=False)
    assert new == before and new is not sc and info["changes"] == 0
    old = ST.ON
    try:
        ST.ON = False
        assert ST.step(sc, img)[0] == before
    finally:
        ST.ON = old
    assert sc == before


def test_rule_own_beams_finds_its_case():
    sc, img = _scene([100, 200, 300], [0, 1, 1], [1, 1, 0], [(176, 199)])
    got = _run_rules(sc, img)
    own = [v for v in got if v["rule"] == "subgrupo-own-beams"]
    assert len(own) == 1 and (own[0]["grupo"], own[0]["member"], own[0]["side"], own[0]["net"], own[0]["ink"]) == ("g0", 1, "left", 1, 2)
    fixed, _ = ST.apply(sc, img)
    assert [v for v in _run_rules(fixed, img) if v["rule"] == "subgrupo-own-beams"] == []


def test_rule_staff_line_beam_finds_its_case():
    # a stub poly of the net that holds only the staff line (y 216 +- 1) and no ink of a stub; the real stub poly (with ink) is not flagged
    sc, img = _scene([100, 200, 300], [0, 1, 1], [1, 1, 0], [(176, 199)])
    img[209:224, 176:200] = 255  # take the stub's ink out
    img[215:218, 176:200] = 0  # only the staff line at y 216 is left in it
    got = _run_rules(sc, img)
    sl = [v for v in got if v["rule"] == "subgrupo-staff-line-beam"]
    assert len(sl) == 1 and sl[0]["poly"] == 1 and sl[0]["stub"] is True
    sc2, img2 = _scene([100, 200, 300], [0, 2, 1], [1, 1, 0], [(176, 199)])
    assert [v for v in _run_rules(sc2, img2) if v["rule"] == "subgrupo-staff-line-beam"] == []


def _run_rules(sc, img):
    R._grey.cache_clear()
    R._STAFF.clear()
    orig = R._grey
    R._grey = lambda name: img  # the ink is given, not looked up in the scene roots
    try:
        crop = copy.deepcopy(sc)
        crop["_linea"] = sc
        crop["_box"] = [0, 0, 420, 300]
        crop["_shift"] = [0, 0]
        return R.check(crop, "", None)
    finally:
        R._grey = orig


@pytest.mark.skipif(not (S6 / "index-val.json").is_file(), reason="needs the scene-6 scenes of gval")
def test_off_is_byte_identical_on_real_lineas(tmp_path):
    from lab.granular.base4 import posthoc as PH

    idx = json.loads((S6 / "index-val.json").read_text())
    names = [n for n in idx["lineas"] if json.loads((S6 / "lineas-val" / f"{n}.json").read_text()).get("grupos")][:3]
    assert len(names) == 3
    src = tmp_path / "src"
    (src / "lineas-val").mkdir(parents=True)
    (src / "crops-val").mkdir()
    small = dict(idx, lineas=names, crops={c: v for c, v in idx["crops"].items() if v["linea"] in names})
    (src / "index-val.json").write_text(json.dumps(small))
    for n in names:
        for ext in (".json", ".png"):
            shutil.copyfile(S6 / "lineas-val" / f"{n}{ext}", src / "lineas-val" / f"{n}{ext}")
    for c in small["crops"]:
        shutil.copyfile(S6 / "crops-val" / f"{c}.json", src / "crops-val" / f"{c}.json")
    out = tmp_path / "off"
    r = PH.apply_step("gval", lambda s, i: ST.apply(s, i, on=False), out, src=src)
    assert r["changed"] == 0
    for n in names:
        assert (out / "lineas-val" / f"{n}.json").read_bytes() == (S6 / "lineas-val" / f"{n}.json").read_bytes()
        assert (out / "lineas-val" / f"{n}.png").read_bytes() == (S6 / "lineas-val" / f"{n}.png").read_bytes()


def test_polys_follow_an_added_stub():
    # the ink shows a stub on member 1's left that the net has no poly for: the count goes 1 -> 2 and a stub poly (level 2, from the palo toward the neighbour, the ink run's y) is added
    sc, img = _scene([100, 200, 300], [0, 1, 1], [1, 1, 0], [(176, 199)])
    sc["grupos"][0]["polys"] = [p for p in sc["grupos"][0]["polys"] if not p["stub"]]
    new, info = ST.apply(sc, img)
    g = new["grupos"][0]
    assert info["changes"] == 1 and g["members"][1]["left"] == 2
    added = [p for p in g["polys"] if p["stub"]]
    assert len(added) == 1 and added[0]["level"] == 2
    xs = [q[0] for q in added[0]["points"]]
    ys = [q[1] for q in added[0]["points"]]
    assert 174 <= min(xs) <= 178 and 199 <= max(xs) <= 202  # from the palo (x 200) about 1 SP toward member 0
    assert 207 <= min(ys) <= 213 and 219 <= max(ys) <= 225  # the stub's ink (y 210..222)
    c = new["params"]["subgrupos"]["changes"][0]
    assert len(c["polys_added"]) == 1 and c["polys_removed"] == []
    assert len(sc["grupos"][0]["polys"]) == 1  # the input is not changed


def test_staff_line_poly_goes_to_dropped():
    # the net drew a stub level (a poly) on member 1's left where the ink holds only the staff line at y 216: the count 2 -> 1 and the poly goes to dropped as a staff line
    sc, img = _scene([100, 200, 300], [0, 2, 1], [1, 1, 0], [(176, 199)])
    img[209:224, 176:200] = 255
    img[215:218, 176:200] = 0
    new, info = ST.apply(sc, img)
    g = new["grupos"][0]
    assert info["changes"] == 1 and g["members"][1]["left"] == 1 and g["members"][1]["figure"] == 8
    assert [p["stub"] for p in g["polys"]] == [False]  # the full beam stays, the stub poly is gone
    d = new["dropped"]
    assert len(d) == 1 and d[0]["detector"] == "subgrupos" and d[0]["why"] == "staff-line" and d[0]["item"]["stub"] is True
    assert new["params"]["subgrupos"]["changes"][0]["polys_removed"][0]["why"] == "staff-line"
    # the same poly where no staff line passes is dropped as "no-ink"
    sc2, img2 = _scene([100, 200, 300], [0, 2, 1], [1, 1, 0], [(176, 199)], line_ys=(20, 44, 68, 92, 116))
    img2[209:224, 176:200] = 255
    new2, _ = ST.apply(sc2, img2)
    assert [d["why"] for d in new2["dropped"]] == ["no-ink"]


def test_polys_off_keeps_the_polys():
    sc, img = _scene([100, 200, 300], [0, 2, 1], [1, 1, 0], [(176, 199)])
    img[209:224, 176:200] = 255
    new, _ = ST.apply(sc, img, cfg=dataclasses.replace(ST.CFG, polys=False))
    assert new["grupos"][0]["polys"] == sc["grupos"][0]["polys"] and "dropped" not in new
