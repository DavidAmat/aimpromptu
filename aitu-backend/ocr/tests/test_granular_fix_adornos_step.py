"""3B.4.2 adornos step: the three rules (palo, chord, same_note) on made-up scenes, the switches off, the input never changed, and one real base scene each (CPU only)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from lab.granular.fix.adornos import step as S

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
SP = 24.0


def head(i, x, cy, small=False, place=0, owner="orphan", of=None, w=28.0, pent=0, why=None):
    return {"id": i, "box": [x, cy - 10, x + w, cy + 10], "pentagrama": pent, "place": place, "hollow": None, "small": small, "score": 0.9, "owner": owner, "of": of, "why": why}


def scene(**kw):
    s = {"version": "t", "heads": [], "grupos": [], "figuras": [], "adornos": [], "orphans": [], "silencios": [], "alteraciones": [], "puntillos": [], "trinos": [], "numeros": [],
         "dropped": [], "params": {}}
    s.update(kw)
    return s


def adorno(aid, hid, palo, up=True, box=None):
    return {"id": aid, "box": box or list(palo), "kind": "figura", "slash": False, "members": [{"heads": [hid], "palo": palo, "up": up, "ganchos": 1, "figure": 8, "left": 0, "right": 0}], "polys": [], "pentagrama": 0, "score": 0.6}


def grupo(gid, members):
    return {"id": gid, "box": [0, 0, 1, 1], "score": 0.9, "pentagramas": [0], "members": [dict({"up": True, "tip": [0, 0], "left": 0, "right": 0, "figure": 8, "score": 0.9}, **m) for m in members], "polys": []}


def run(sc, fn=S.apply):
    before = copy.deepcopy(sc)
    out, info = fn(sc, None)
    assert sc == before, "the input changed"
    return out, info


# ------------------------------------------------------------------------------------------------------------------------------ R1 palo


def palo_scene(adorno_cy, w_adorno=28.0, qheads=True, up=True, small_q=False):
    # a normal chord: palo at x 100, y 0..120 (up: tip at the top); heads at y 100 (and 80 when two)
    hs = [head("h1", 80, 100, owner="grupo", of="g0", small=small_q)] if qheads else []
    members = [{"palo": [98.0, 0.0, 102.0, 120.0], "heads": ["h1"] if qheads else [], "up": up}, {"palo": [300.0, 0.0, 304.0, 120.0], "heads": ["h2"], "up": up}]
    hs.append(head("h2", 280, 100, owner="grupo", of="g0"))
    hs.append(head("h9", 100 - w_adorno / 2, adorno_cy, small=True, owner="adorno", of="a0", w=w_adorno))
    return scene(heads=hs, grupos=[grupo("g0", members)], adornos=[adorno("a0", "h9", [99.0, 5.0, 103.0, 118.0], up=up)],
                 puntillos=[{"box": [0, 0, 1, 1], "of": "nota", "head": "h9", "silencio": None, "order": 1, "pentagrama": 0, "score": 0.9}])


def test_palo_head_inside_chord_range_dropped():
    out, info = run(palo_scene(adorno_cy=90, w_adorno=14.0))
    assert [h["id"] for h in out["heads"]] == ["h1", "h2"] and out["adornos"] == []
    assert {d["why"] for d in out["dropped"]} == {"adorno-on-palo"} and {d["item"] for d in out["dropped"]} == {"head", "adorno"}
    assert out["puntillos"][0]["head"] is None
    assert out["params"]["fix_adornos"][0]["rule"] == "palo" and info["palo"][0]["heads"] == ["h9"]


def test_palo_head_beyond_with_long_palo_dropped():
    # up stem, tip y0 = 0; adorno head at cy 30 (above the chord's heads at 100 by more than 12): palo beyond it 20 px < 24 -> stays; cy 50 -> 40 px -> dropped
    out, _ = run(palo_scene(adorno_cy=50, w_adorno=14.0))
    assert out["adornos"] == []
    out, _ = run(palo_scene(adorno_cy=30, w_adorno=14.0))
    assert len(out["adornos"]) == 1 and out == palo_scene(adorno_cy=30, w_adorno=14.0) | {}


def test_palo_head_beyond_down_stem():
    sc = palo_scene(adorno_cy=50, w_adorno=14.0, up=False)
    # down stems: tip at y1 = 120; the heads at 100 and the adorno at 50 are not between heads and the tip -> stays
    out, _ = run(sc)
    assert len(out["adornos"]) == 1


def test_palo_back_to_grupo_when_as_wide():
    sc = palo_scene(adorno_cy=100, w_adorno=26.0, qheads=False)
    out, info = run(sc)
    h = next(h for h in out["heads"] if h["id"] == "h9")
    assert (h["owner"], h["of"], h["small"], h["why"]) == ("grupo", "g0", False, None)
    assert out["grupos"][0]["members"][0]["heads"] == ["h9"] and out["adornos"] == []
    assert out["dropped"][0]["why"] == "adorno-head-to-grupo" and info["palo"][0]["what"] == "back-to-grupo"


def test_palo_grace_note_narrow_stays():
    sc = palo_scene(adorno_cy=100, w_adorno=18.0, qheads=False)   # 18 / 28 = 0.64 < 0.8
    out, info = run(sc)
    assert out == sc and not info


def test_palo_other_palo_untouched():
    sc = palo_scene(adorno_cy=90, w_adorno=14.0)
    sc["adornos"][0]["members"][0]["palo"] = [150.0, 5.0, 154.0, 118.0]
    out, _ = run(sc)
    assert len(out["adornos"]) == 1


def test_palo_small_q_heads_untouched():
    out, _ = run(palo_scene(adorno_cy=90, w_adorno=14.0, small_q=True))
    assert len(out["adornos"]) == 1


# ------------------------------------------------------------------------------------------------------------------------------ R2 chord


def chord_scene(orphan_x=60, orphan_cy=130, orphan_small=True, unit_small=True, place=-2):
    a = adorno("a2", "h1", [88.0, 0.0, 92.0, 120.0])
    hs = [head("h1", 90, 110, small=unit_small, owner="adorno", of="a2", place=0, w=20.0), head("h5", orphan_x, orphan_cy, small=orphan_small, place=place, w=20.0, why="chord-neighbour")]
    return scene(heads=hs, adornos=[a], orphans=["h5"])


def test_chord_joined_by_palo():
    out, info = run(chord_scene(orphan_x=66, orphan_cy=60, place=3))
    h = next(h for h in out["heads"] if h["id"] == "h5")
    assert (h["owner"], h["of"], h["why"]) == ("adorno", "a2", None) and out["orphans"] == [] and out["adornos"][0]["members"][0]["heads"] == ["h1", "h5"]
    assert info["chord"][0]["what"] == "joined-palo"


def test_chord_joined_stacked_and_chain():
    sc = chord_scene(orphan_x=92, orphan_cy=135, place=-1)      # stacked below h1: dx 2, dy 25
    sc["heads"].append(head("h6", 92, 158, small=True, place=-2, w=20.0, why="small"))   # stacked below h5 only (dy 48 from h1): the chain
    sc["orphans"].append("h6")
    out, info = run(sc)
    assert out["orphans"] == [] and out["adornos"][0]["members"][0]["heads"] == ["h1", "h5", "h6"] and len(info["chord"]) == 2


def test_chord_same_place_does_not_join():
    out, _ = run(chord_scene(orphan_x=92, orphan_cy=135, place=0))
    assert out["orphans"] == ["h5"]


def test_chord_never_big_orphan_or_normal_unit():
    out, _ = run(chord_scene(orphan_x=92, orphan_cy=135, place=-1, orphan_small=False))
    assert out["orphans"] == ["h5"]
    out, _ = run(chord_scene(orphan_x=92, orphan_cy=135, place=-1, unit_small=False))
    assert out["orphans"] == ["h5"]


def test_chord_too_far():
    out, _ = run(chord_scene(orphan_x=92, orphan_cy=200, place=-5))
    assert out["orphans"] == ["h5"]


def test_chord_other_pentagrama_does_not_join():
    sc = chord_scene(orphan_x=92, orphan_cy=135, place=-1)
    sc["heads"][1]["pentagrama"] = 1
    out, _ = run(sc)
    assert out["orphans"] == ["h5"]


# ------------------------------------------------------------------------------------------------------------------------------ R3 same_note


def fig(fid, hids, same=True):
    return {"id": fid, "box": [0, 0, 1, 1], "heads": hids, "palo": None, "up": None, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": None, "palo_broken": False, "same_note": same, "pentagrama": 0, "score": 0.9}


def same_scene(small_other, same=True):
    hs = [head("h1", 100, 100, owner="figura", of="f1", w=28.0), head("h2", 120, 100, small=small_other, owner="figura", of="f2", w=28.0)]
    return scene(heads=hs, figuras=[fig("f1", ["h1"], same), fig("f2", ["h2"], same)])


def test_same_note_big_and_small_unflagged():
    out, info = run(same_scene(small_other=True))
    assert [f["same_note"] for f in out["figuras"]] == [False, False] and len(info["same_note"]) == 2


def test_same_note_same_size_kept():
    sc = same_scene(small_other=False)
    out, info = run(sc)
    assert out == sc and not info


def test_same_note_no_partner_unflagged_and_false_stays():
    sc = same_scene(small_other=False)
    sc["heads"][1]["box"] = [400, 90, 428, 110]
    out, _ = run(sc)
    assert not out["figuras"][0]["same_note"]
    sc2 = same_scene(small_other=True, same=False)
    out, info = run(sc2)
    assert out == sc2 and not info


# ------------------------------------------------------------------------------------------------------------------------------ the switches


def all_scenes():
    return [palo_scene(90, 14.0), palo_scene(100, 26.0, qheads=False), chord_scene(66, 60, place=3), same_scene(True)]


@pytest.mark.parametrize("i", range(4))
def test_switches_off_same_output(i):
    sc = all_scenes()[i]
    saved = dict(S.ON)
    try:
        for k in S.ON:
            S.ON[k] = False
        out, info = run(sc)
    finally:
        S.ON.update(saved)
    assert out == sc and not info


@pytest.mark.parametrize("i,name", [(0, "apply_palo"), (2, "apply_chord"), (3, "apply_same_note")])
def test_one_rule_alone(i, name):
    sc = all_scenes()[i]
    out, info = run(sc, getattr(S, name))
    assert out != sc and len(info) == 1
    for other in ("apply_palo", "apply_chord", "apply_same_note"):
        if other != name:
            o2, _ = run(sc, getattr(S, other))
            assert o2 == sc


def test_one_switch_off():
    sc = same_scene(True)
    S.ON["same_note"] = False
    try:
        out, _ = run(sc)
    finally:
        S.ON["same_note"] = True
    assert out == sc


# ------------------------------------------------------------------------------------------------------------------------------ real base scenes


def real(set_name, split, name):
    p = BASE / set_name / "scenes" / f"lineas-{split}" / f"{name}.json"
    if not p.is_file():
        pytest.skip(f"{p} missing")
    return json.loads(p.read_text())


def test_real_palo_gtrain():
    sc = real("gtrain", "train", "debussy__full_works__p0341__l4")
    out, info = run(sc, S.apply_palo)
    assert "h9" not in {h["id"] for h in out["heads"]} and info["palo"][0]["heads"] == ["h9"]
    sc = real("gtrain", "train", "liszt__rhapsodies__p0034__l3")
    out, info = run(sc, S.apply_palo)
    h = next(h for h in out["heads"] if h["id"] == "h0")
    assert h["owner"] == "grupo" and not h["small"]
    sc = real("gtrain", "train", "chopin__archive__feuille_d_album__p0001__l4")
    out, info = run(sc, S.apply_palo)
    assert not info


def test_real_chord_gval():
    sc = real("gval", "val", "rachmaninoff__piano_concerto_no3__p0008__l5")
    out, info = run(sc, S.apply_chord)
    assert {"h129", "h130", "h131"} <= {e["heads"][0] for e in info["chord"]}
    a2 = next(a for a in out["adornos"] if a["id"] == "a2")
    assert {"h132", "h129", "h130", "h131"} <= set(a2["members"][0]["heads"])


def test_real_same_note_gval():
    sc = real("gval", "val", "chopin__archive__minor_works__p0019__l1")
    out, info = run(sc, S.apply_same_note)
    assert "h90" in info["same_note"][0]["heads"]


# ------------------------------------------------------------------------------------------------------------------------------ nopalo (supervisor)


def nopalo_scene(w_adorno, cy=100.0):
    # grupo g0: member 0 lost its head (palo up at x 108, head end y 118), member 1 keeps h2 (28 px wide); adorno a0 with no palo, head h9 left of the palo
    members = [{"palo": [106.0, 20.0, 110.0, 118.0], "heads": [], "up": True}, {"palo": [306.0, 20.0, 310.0, 118.0], "heads": ["h2"], "up": True}]
    hs = [head("h2", 280, 108, owner="grupo", of="g0"), head("h9", 108 - w_adorno, cy, small=True, owner="adorno", of="a0", w=w_adorno)]
    a = adorno("a0", "h9", [0.0, 0.0, 1.0, 1.0]); a["members"][0]["palo"] = None; a["box"] = hs[1]["box"]
    return scene(heads=hs, grupos=[grupo("g0", members)], adornos=[a])


def test_nopalo_back_to_grupo():
    out, info = run(nopalo_scene(26.0, cy=110.0), S.apply_nopalo)
    assert out["adornos"] == [] and out["grupos"][0]["members"][0]["heads"] == ["h9"]
    h9 = next(h for h in out["heads"] if h["id"] == "h9")
    assert h9["owner"] == "grupo" and h9["small"] is False and info["nopalo"][0]["heads"] == ["h9"]


def test_nopalo_small_head_stays():
    sc = nopalo_scene(16.0, cy=110.0)
    out, info = run(sc, S.apply_nopalo)
    assert out == sc and not info


def test_nopalo_far_from_palo_end_stays():
    sc = nopalo_scene(26.0, cy=60.0)
    out, info = run(sc, S.apply_nopalo)
    assert out == sc and not info
