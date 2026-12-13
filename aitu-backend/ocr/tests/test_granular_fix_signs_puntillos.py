"""3B.4.13 puntillos step (``lab.granular.fix.puntillos``): the ignored stem (P1) and the repeat-bar dots (P3) on made-up scenes, the switches off, the input never changed, the rule checks, and real scene-7 scenes (CPU only)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from lab.granular.fix.puntillos import rules as R
from lab.granular.fix.puntillos import step as S

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
SP = 24.0


def head(i, x, cy, owner="grupo", of="g0", hollow=None, w=28.0, pent=0):
    return {"id": i, "box": [x, cy - 10, x + w, cy + 10], "pentagrama": pent, "place": 4, "hollow": hollow, "small": False, "score": 0.9, "owner": owner, "of": of, "why": None}


def member(hid, palo, up=True, figure=8, **kw):
    return dict({"palo": palo, "up": up, "tip": [0, 0], "heads": [hid], "left": 0, "right": 0, "figure": figure, "score": 0.9}, **kw)


def dot(x, cy, hid=None, pent=0, of="nota"):
    return {"box": [x - 5, cy - 5, x + 5, cy + 5], "of": of, "head": hid, "silencio": None, "order": 1, "pentagrama": pent, "score": 0.9}


def staff(index=0, y0=100.0, x1=2000.0):
    ys = [y0 + SP * k for k in range(5)]
    return {"index": index, "role": "single", "x0": 0.0, "x1": x1, "lines": [[0.0] + ys, [x1] + ys]}


def scene(**kw):
    s = {"version": "t", "staffs": [staff()], "bars": [], "heads": [], "grupos": [], "figuras": [], "adornos": [], "silencios": [], "puntillos": [], "dropped": [], "params": {}}
    s.update(kw)
    return s


def run(sc, **kw):
    before = copy.deepcopy(sc)
    out, info = S.apply(sc, None, **kw)
    assert sc == before, "the input changed"
    return out, info


def p1_scene(up=True, second=True, fig2=8, second_dx=0.0, second_len=3.0):
    """a grupo of two members; the first member's head h1 (centre y 300) has a dot; its member palo goes up (up) or down; the second stem is a dropped palo on the other side of the head"""
    cy = 300.0
    if up:
        mp = [121.0, 200.0, 125.0, cy]
        sp = [100.0 + second_dx, cy, 104.0 + second_dx, cy + second_len * SP]  # the other stem goes down
    else:
        mp = [100.0, cy, 104.0, 400.0]
        sp = [121.0 + second_dx, cy - second_len * SP, 125.0 + second_dx, cy]
    g = {"id": "g0", "box": [0, 0, 1, 1], "score": 0.9, "pentagramas": [0], "polys": [], "members": [member("h1", mp, up), member("h2", [300.0, 200.0, 304.0, 300.0], up, figure=fig2)]}
    return scene(heads=[head("h1", 100.0, cy), head("h2", 280.0, cy)], grupos=[g], puntillos=[dot(140.0, cy, "h1")],
                 dropped=[{"detector": "figuras", "item": "palo", "why": "no-heads", "box": sp, "score": 0.9}] if second else [])


# ------------------------------------------------------------------------------------------------------------------------------ P1


@pytest.mark.parametrize("up", [True, False])
def test_p1_drops_the_dot_of_the_second_stem(up):
    sc = p1_scene(up=up)
    out, info = run(sc)
    assert out["puntillos"] == []
    d = out["dropped"][-1]
    assert (d["detector"], d["item"], d["why"]) == ("scene", "puntillo", "ignored-stem") and d["box"] == sc["puntillos"][0]["box"]
    assert out["params"]["puntillos_fix"][0]["head"] == "h1" and info["dropped"][0]["why"] == "ignored-stem"
    assert len(out["dropped"]) == len(sc["dropped"]) + 1


def test_p1_second_stem_of_a_figura_counts():
    sc = p1_scene()
    box = sc["dropped"].pop()["box"]
    sc["figuras"] = [{"id": "f0", "box": box, "heads": ["h9"], "palo": box, "up": False, "figure": 4, "pentagrama": 0, "score": 0.9}]
    out, _ = run(sc)
    assert out["puntillos"] == []


def test_p1_keeps_the_dot_with_no_second_stem():
    out, info = run(p1_scene(second=False))
    assert len(out["puntillos"]) == 1 and info == {}


def test_p1_keeps_the_dot_when_the_other_stem_is_the_members_own_or_runs_the_same_way():
    sc = p1_scene()
    sc["dropped"][0]["box"] = [121.0, 200.0, 125.0, 300.0]  # the member's own palo (up)
    assert len(run(sc)[0]["puntillos"]) == 1
    sc = p1_scene()
    sc["dropped"][0]["box"] = [100.0, 220.0, 104.0, 300.0]  # a stem on the left that goes UP: the same way as the member's
    assert len(run(sc)[0]["puntillos"]) == 1


def test_p1_second_stem_far_in_x_or_too_short_is_not_one():
    assert len(run(p1_scene(second_dx=-40.0))[0]["puntillos"]) == 1
    assert len(run(p1_scene(second_len=1.0))[0]["puntillos"]) == 1


def test_p1_neighbour_with_more_beams_keeps_the_dot():
    # 16. 16 over a 32: the next member has a short línea gruesa, the dot is the grupo's own
    assert len(run(p1_scene(fig2=16))[0]["puntillos"]) == 1
    assert run(p1_scene(fig2=8))[0]["puntillos"] == []
    sc = p1_scene(fig2=8)
    sc["grupos"][0]["members"][1]["left"] = 2  # two beams drawn at its left: more than the member's one
    assert len(run(sc)[0]["puntillos"]) == 1


def test_p1_dot_without_head_goes_by_geometry_and_silencio_dots_are_left_alone():
    sc = p1_scene()
    sc["puntillos"][0]["head"] = None
    assert run(sc)[0]["puntillos"] == []
    sc = p1_scene()
    sc["puntillos"][0].update({"of": "silencio", "silencio": "s0"})
    assert len(run(sc)[0]["puntillos"]) == 1


def test_p1_hollow_option():
    sc = p1_scene(second=False)
    sc["heads"][0]["hollow"] = True
    assert len(run(sc)[0]["puntillos"]) == 1  # off by default
    assert run(sc, cfg=S.Cfg(p1_hollow=True))[0]["puntillos"] == []


def test_p1_ink_option():
    sc = p1_scene(second=False)
    img = np.full((600, 400), 255, np.uint8)
    img[300:372, 100:104] = 0  # a stem at the head's left edge going down
    assert S.classify(sc, img, S.Cfg(p1_ink=True))[0]["how"] == "ink"
    assert S.classify(sc, img, S.Cfg()) == []


# ------------------------------------------------------------------------------------------------------------------------------ P3


def p3_scene(third=False, heads=0):
    ys = [100.0 + SP * k for k in range(5)]
    m5, m3 = 0.5 * (ys[1] + ys[2]), 0.5 * (ys[2] + ys[3])
    sc = scene(bars=[{"x": 500.0, "kind": "repeat-end", "joined": True, "score": None}], puntillos=[dot(470.0, m5), dot(470.0, m3)])
    if third:
        sc["puntillos"].append(dot(470.0, 0.5 * (ys[3] + ys[4])))
    if heads >= 1:  # a head of its own before the upper dot (a head in that space: dot at its height)
        sc["heads"].append(head("h1", 420.0, m5, owner="orphan", of=None))
    if heads >= 2:
        sc["heads"].append(head("h2", 430.0, m3, owner="orphan", of=None))
    return sc, ys


def test_p3_drops_the_two_dots_of_a_repeat_sign():
    sc, _ = p3_scene()
    out, info = run(sc)
    assert out["puntillos"] == [] and [d["why"] for d in out["dropped"]] == ["repeat-dots", "repeat-dots"]
    assert all(m["bar_kind"] == "repeat-end" and m["twin"] == "puntillo" for m in info["dropped"])


def test_p3_a_lone_dot_or_a_dot_far_from_a_bar_or_off_the_middle_spaces_stays():
    sc, ys = p3_scene()
    sc["puntillos"].pop()  # no twin
    assert len(run(sc)[0]["puntillos"]) == 1
    sc, ys = p3_scene()
    sc["bars"][0]["x"] = 700.0  # no bar near
    assert len(run(sc)[0]["puntillos"]) == 2
    sc, ys = p3_scene()
    sc["puntillos"][0] = dot(470.0, ys[0] - 12.0)  # not in a middle space
    assert len(run(sc)[0]["puntillos"]) == 2


def test_p3_a_third_dot_is_a_chord_not_a_repeat_sign():
    sc, _ = p3_scene(third=True)
    assert len(run(sc)[0]["puntillos"]) == 3


def test_p3_two_dotted_heads_before_a_bar_stay_but_one_head_with_a_free_dot_is_a_repeat():
    sc, _ = p3_scene(heads=2)
    assert len(run(sc)[0]["puntillos"]) == 2
    sc, _ = p3_scene(heads=1)
    assert run(sc)[0]["puntillos"] == []


def test_p3_ink_twin():
    sc, ys = p3_scene()
    m3 = 0.5 * (ys[2] + ys[3])
    sc["puntillos"].pop()
    img = np.full((400, 700), 255, np.uint8)
    yy, xx = np.ogrid[:400, :700]
    img[(yy - m3) ** 2 + (xx - 470) ** 2 <= 5**2] = 0
    out, info = run(sc, cfg=S.Cfg(p1=False))  # no image given to ``run``: no ink twin
    assert len(out["puntillos"]) == 1
    new, info = S.apply(sc, img)
    assert new["puntillos"] == [] and info["dropped"][0]["twin"] == "ink"


def test_p3_third_dot_in_the_ink_keeps_the_pair():
    sc, ys = p3_scene()
    img = np.full((400, 700), 255, np.uint8)
    yy, xx = np.ogrid[:400, :700]
    for y in (0.5 * (ys[3] + ys[4]),):
        img[(yy - y) ** 2 + (xx - 470) ** 2 <= 5**2] = 0
    assert len(S.apply(sc, img)[0]["puntillos"]) == 2


# ------------------------------------------------------------------------------------------------------------------------------ switches, input, parts


def test_off_returns_the_scene_unchanged():
    sc = p1_scene()
    before = json.dumps(sc)
    out, info = S.apply(sc, None, on=False)
    assert out is sc and info == {} and json.dumps(out) == before
    S.ON = False
    try:
        out, info = S.apply(sc, None)
        assert out is sc and info == {}
    finally:
        S.ON = True


def test_parts_are_separate_switches():
    a, _ = p1_scene(), None
    assert run(a, cfg=S.Cfg(p1=False))[0]["puntillos"] == a["puntillos"]
    assert run(a, cfg=S.Cfg(p3=False))[0]["puntillos"] == []
    sc, _ = p3_scene()
    assert len(run(sc, cfg=S.Cfg(p3=False))[0]["puntillos"]) == 2
    assert run(sc, cfg=S.Cfg(p1=False))[0]["puntillos"] == []
    assert S.apply_p1(sc, None)[0]["puntillos"] == sc["puntillos"] and S.apply_p3(sc, None)[0]["puntillos"] == []


def test_the_input_is_never_changed_with_both_parts_on():
    sc = p1_scene()
    sc["bars"] = [{"x": 10.0, "kind": "normal", "joined": True, "score": None}]
    run(sc)


# ------------------------------------------------------------------------------------------------------------------------------ the rule checks


def crop_scene_of(sc):
    return dict(sc, _linea=sc, _box=[0, 0, 2000, 1000], _shift=[0, 0], _crop="c")


def boxes_for(sc, ids):  # the reading's text line 3 is line index 2 of the boxes
    return {"heads": [{"line": 2, "part": "U", "unit": k, "head": 0, "name": "C4", "id": i, "box": next(h["box"] for h in sc["heads"] if h["id"] == i)} for k, i in enumerate(ids)]}


def reading_of(*dots):
    return "ann 1\nctx U=treble key=0\nU: " + " ".join(f"C4:8{'.' * d} up" for d in dots) + "\n"


def test_rule_ignored_stem_flags_a_written_dot_only():
    sc = p1_scene()
    cs = crop_scene_of(sc)
    v = R.check(cs, reading_of(1, 0), boxes_for(sc, ["h1", "h2"]))
    assert [x["rule"] for x in v] == ["puntillo-ignored-stem"] and v[0]["head"] == "h1"
    assert R.check(cs, reading_of(0, 0), boxes_for(sc, ["h1", "h2"])) == []
    assert R.check(crop_scene_of(p1_scene(second=False)), reading_of(1, 0), boxes_for(sc, ["h1", "h2"])) == []
    assert R.check(cs, reading_of(1, 0), None) == []


def test_rule_repeat_dots_flags_a_dot_on_a_head():
    sc, _ = p3_scene(heads=1)
    sc["puntillos"][0]["head"] = "h1"
    cs = crop_scene_of(sc)
    v = R.check(cs, reading_of(1), boxes_for(sc, ["h1"]))
    assert [x["rule"] for x in v] == ["puntillo-repeat-dots"]
    assert R.check(cs, reading_of(0), boxes_for(sc, ["h1"])) == []


def test_rules_dict_names_both_rules():
    assert set(R.RULES) == {"puntillo-ignored-stem", "puntillo-repeat-dots"}


# ------------------------------------------------------------------------------------------------------------------------------ real scenes


def _real(name, split="val", sets="gval"):
    p = S7 / sets / "scenes" / f"lineas-{split}" / f"{name}.json"
    if not p.is_file():
        pytest.skip("scene-7 data not here")
    import cv2

    return json.loads(p.read_text()), cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)


def test_real_scene_with_both_parts_off_is_byte_identical():
    sc, img = _real("chopin__archive__nocturnes__p0088__l1")
    before = json.dumps(sc)
    out, info = S.apply(copy.deepcopy(sc), img, cfg=S.Cfg(p1=False, p3=False))
    assert info == {} and json.dumps(out) == before


def test_real_scene_drops_the_dot_of_the_ignored_stem():
    sc, img = _real("chopin__archive__nocturnes__p0088__l1")
    before = json.dumps(sc)
    out, info = S.apply(sc, img)
    assert json.dumps(sc) == before
    assert [m["head"] for m in info["dropped"]] == ["h36"] and len(out["puntillos"]) == len(sc["puntillos"]) - 1


def test_real_scene_repeat_dots_of_mozart():
    sc, img = _real("mozart__klavierstucke__p0105__l5", "train", "gtrain")
    out, info = S.apply(sc, img)
    assert [m["why"] for m in info["dropped"]] == ["repeat-dots"] and info["dropped"][0]["twin"] == "ink"
    assert S.apply(sc, img, cfg=S.Cfg(p3=False))[1] == {}


def test_real_scene_of_a_dotted_chord_before_a_bar_keeps_its_dots():
    sc, img = _real("schubert__sonatas__p0049__l1")
    assert [m for m in S.classify(sc, img) if m["why"] == "repeat-dots"] == []
