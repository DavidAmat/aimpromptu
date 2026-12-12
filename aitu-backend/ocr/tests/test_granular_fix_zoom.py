"""3B.4.3 zoom step: density, tiles mapping, merge, apply_to_scene with a fake detector, the switch off, the CLI --off (CPU only)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from lab.granular.fix.zoom import density as D
from lab.granular.fix.zoom import merge as M
from lab.granular.fix.zoom import posthoc as P
from lab.granular.fix.zoom import reconcile as RC
from lab.granular.fix.zoom import tiles as T

GVAL = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene/trial-ledger")


def _scene(n_small=6, x_start=500.0, step=40.0, small_h=17.0, normal_at=2500.0):
    """a línea of 3200 x 600 px: a grupo of ``n_small`` small members (heads 17 px high) from x_start, a normal grupo of 3 members far away"""
    heads, members, nm = [], [], []
    for i in range(n_small):
        x = x_start + i * step
        heads.append({"id": f"h{i}", "box": [x - 10, 300.0, x + 10, 300.0 + small_h], "owner": "grupo", "of": "g0", "small": False, "pentagrama": 0, "place": 4})
        members.append({"palo": [x + 9, 200.0, x + 12, 310.0], "up": True, "tip": [x + 10, 200.0], "heads": [f"h{i}"], "left": 0 if i == 0 else 3, "right": 0 if i == n_small - 1 else 3, "figure": 32, "score": 0.9})
    for j in range(3):
        x = normal_at + j * 100
        heads.append({"id": f"n{j}", "box": [x - 14, 300.0, x + 14, 327.0], "owner": "grupo", "of": "g1", "small": False, "pentagrama": 0, "place": 4})
        nm.append({"palo": [x + 12, 200.0, x + 15, 310.0], "up": True, "tip": [x + 13, 200.0], "heads": [f"n{j}"], "left": 0 if j == 0 else 1, "right": 0 if j == 2 else 1, "figure": 8, "score": 0.9})
    return {"version": "t", "image": {"kind": "linea", "id": "t", "size": [3200, 600], "space": 24}, "heads": heads,
            "grupos": [{"id": "g0", "box": [0, 0, 1, 1], "members": members}, {"id": "g1", "box": [0, 0, 1, 1], "members": nm}], "adornos": [], "params": {"runs": {}}}


class FakeDet:
    """gives zoom members directly (as ``posthoc.zoom_members`` accepts)"""

    def __init__(self, ms):
        self.ms = ms

    def zoom_members(self, scene, parts):
        return self.ms


def _zm(palo, left, right, first=False, last=False, part=0, **kw):
    return {"palo": palo, "left": left, "right": right, "figure": 64, "score": 0.8, "first": first, "last": last, "part": part, "tile": 0, "z": 1.6, **kw}


def test_density_parts_small_only():
    sc = _scene()
    ps = D.parts(sc)
    assert len(ps) == 1
    p = ps[0]
    assert p["kind"] == "small"
    assert p["x0"] == pytest.approx(490 - 3 * 24) and p["x1"] == pytest.approx(500 + 5 * 40 + 10 + 3 * 24)
    assert p["z"] == pytest.approx(27.0 / 17.0, abs=1e-3)
    assert p["density"]["members"] == 6 and p["density"]["heads"] == 6 and p["density"]["levels_per_member"] > 2


def test_density_needs_n_min_gap_and_z():
    sc = _scene(n_small=2)
    assert D.parts(sc) == []
    sc = _scene(n_small=6, step=200.0)  # gaps of 8 spaces: no crowd
    assert D.parts(sc) == []
    sc = _scene(small_h=23.0)  # 23 > 0.8 * 27: not small
    assert D.parts(sc) == []
    sc = _scene(small_h=14.0)  # z capped at Z_MAX
    assert D.parts(sc)[0]["z"] == D.Z_MAX


def test_density_normal_dense_is_off_by_default():
    sc = _scene(n_small=0)
    for g in sc["grupos"][1]["members"]:
        g["left"], g["right"] = 3, 3
    sc["grupos"][1]["members"][0]["left"] = 0
    sc["grupos"][1]["members"][2]["right"] = 0
    for j, m in enumerate(sc["grupos"][1]["members"]):  # 20 px apart: closer than 1.5 spaces
        m["palo"] = [2500 + j * 20, 200.0, 2503 + j * 20, 310.0]
    assert D.parts(sc) == []
    ps = D.parts(sc, D.Cfg(normal_dense=True))
    assert [p["kind"] for p in ps] == ["normal"] and ps[0]["z"] == D.NORMAL_Z


def test_windows_overlap_and_single_tile():
    cfg = D.Cfg()
    one = T.windows({"x0": 600.0, "x1": 900.0}, 3200, cfg)
    assert len(one) == 1 and one[0]["x1"] - one[0]["x0"] == 768 and not one[0]["inner_left"] and one[0]["x0"] <= 600 and one[0]["x1"] >= 900
    ws = T.windows({"x0": 0.0, "x1": 2500.0}, 3200, cfg)
    assert ws[0]["x0"] == 0 and ws[-1]["x1"] == 2500 and not ws[0]["inner_left"] and not ws[-1]["inner_right"]
    for a, b in zip(ws, ws[1:]):
        assert a["x1"] - b["x0"] >= 192 and a["inner_right"] and b["inner_left"]
    xs = np.arange(0, 2500)
    assert all(any(w["x0"] <= x <= w["x1"] for w in ws) for x in xs[::50])


def test_map_back_and_tile_members():
    assert T.map_back([150.0, 30.0, 180.0, 60.0], 1.5, 1000) == [1100.0, 20.0, 1120.0, 40.0]
    assert T.map_back([150.0, 30.0], 1.5, 1000) == [1100.0, 20.0]
    grupos = [{"members": [{"palo": [300.0, 15.0, 303.0, 150.0], "tip": [301.5, 15.0], "heads": [[280.0, 120.0, 300.0, 135.0]], "left": 3, "right": 0, "figure": 32, "score": 0.7},
                           {"palo": [150.0, 15.0, 153.0, 150.0], "tip": [151.5, 15.0], "heads": [], "left": 0, "right": 3, "figure": 32, "score": 0.9}]}]
    ms = T.tile_members(grupos, 1.5, 1000)
    assert [m["first"] for m in ms] == [True, False] and [m["last"] for m in ms] == [False, True]
    assert ms[0]["palo"] == [1100.0, 10.0, 1102.0, 100.0] and ms[1]["heads"][0] == [1186.7, 80.0, 1200.0, 90.0]


def _tile(k, x0, x1, ms, il, ir):
    return {"part": 0, "tile": k, "x0": x0, "x1": x1, "inner_left": il, "inner_right": ir, "z": 1.5, "members": ms}


def _m(cx, score=0.8, left=3, right=3):
    return {"palo": [cx - 1.5, 200.0, cx + 1.5, 300.0], "tip": None, "heads": [], "left": left, "right": right, "figure": 32, "score": score, "first": False, "last": False}


def test_merge_same_palo_in_two_tiles_one_member_the_central_one():
    # tile 0 [0, 768], tile 1 [576, 1344]: overlap 192; a palo at x = 640 is 128 from tile 0's right edge, 64 from tile 1's left one -> tile 1's copy is dropped
    t0 = _tile(0, 0, 768, [_m(640, left=4, right=4), _m(100)], False, True)
    t1 = _tile(1, 576, 1344, [_m(640.5, left=2, right=2), _m(1000)], True, False)
    out = M.merge([t0, t1])
    assert [round(m["palo"][0] + 1.5) for m in out] == [100, 640, 1000]
    assert out[1]["tile"] == 0 and out[1]["left"] == 4
    # a palo 50 px from the inner edge of tile 0 is dropped even without a copy
    assert [round(m["palo"][0] + 1.5) for m in M.merge([_tile(0, 0, 768, [_m(730)], False, True)])] == []
    # no inner edge (a single tile): kept near its border
    assert len(M.merge([_tile(0, 0, 768, [_m(730)], False, False)])) == 1


def test_merge_duplicates_in_the_overlap_core_resolved_by_edge_then_score():
    # overlap of 300 px (a last tile pushed left): palo at 600 is 168 from tile 0's edge (768), 24+... tile 1 starts at 468: 132 -> both kept after the drop rule, tile 0 is more central
    t0 = _tile(0, 0, 768, [_m(600, score=0.5, left=4, right=4)], False, True)
    t1 = _tile(1, 468, 1236, [_m(600, score=0.9, left=2, right=2)], True, False)
    out = M.merge([t0, t1])
    assert len(out) == 1 and out[0]["tile"] == 0


def test_apply_to_scene_changes_only_matched_members_in_parts():
    sc = _scene()
    before = json.dumps(sc)
    ms = sc["grupos"][0]["members"]
    zoom = [_zm(ms[0]["palo"], 0, 4, first=True),  # first member: left 0 -> right 4
            _zm(ms[1]["palo"], 4, 4),
            _zm([ms[2]["palo"][0] + 3, 200.0, ms[2]["palo"][2] + 3, 310.0], 4, 3),  # 3 px off: still the same palo
            _zm([ms[3]["palo"][0] + 20, 200.0, ms[3]["palo"][2] + 20, 310.0], 4, 4),  # 20 px off: no match
            _zm(sc["grupos"][1]["members"][0]["palo"], 4, 4, first=True),  # a normal grupo, outside the part
            _zm(ms[4]["palo"], 4, 4, first=True)]  # decoded first but the base member is not first: its left count stays
    new, ch = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet(zoom), cfg=D.Cfg(reconcile=False))
    assert json.dumps(sc) == before  # the input is not changed
    nm = new["grupos"][0]["members"]
    assert nm[0]["right"] == 4 and nm[0]["figure"] == 64 and nm[0]["left"] == 0
    assert nm[1]["left"] == nm[1]["right"] == 4 and nm[1]["figure"] == 64
    assert nm[2]["left"] == 4 and nm[2]["right"] == 3 and nm[2]["figure"] == 64
    assert nm[3] == ms[3]  # no match: unchanged
    assert new["grupos"][1] == sc["grupos"][1]  # outside the part
    assert nm[4]["left"] == ms[4]["left"] and nm[4]["right"] == 4 and nm[4]["figure"] == 64  # the seam rule kept the base count on the side where the grouping disagrees
    assert nm[5] == ms[5]
    assert [(c["item"], c["member"]) for c in ch] == [("g0", 0), ("g0", 1), ("g0", 2), ("g0", 4)]
    assert ch[0] == {"item": "g0", "member": 0, "old": [0, 3, 32], "new": [0, 4, 64], "z": new["params"]["zoom"]["parts"][0]["z"]}
    assert new["params"]["zoom"]["changes"] == ch and new["params"]["zoom"]["parts"][0]["kind"] == "small"


def test_apply_to_scene_adorno_grupo():
    sc = _scene(n_small=0)
    hb = [{"id": f"h{i}", "box": [100 + 40 * i, 300, 120 + 40 * i, 317], "owner": "adorno", "of": "a0", "small": True, "pentagrama": 0, "place": 4} for i in range(4)]
    sc["heads"] += hb
    sc["adornos"] = [{"id": "a0", "kind": "grupo", "box": [0, 0, 1, 1], "members": [{"heads": [f"h{i}"], "palo": [120 + 40 * i, 200.0, 123 + 40 * i, 310.0], "up": True, "figure": 16, "left": 0 if i == 0 else 2, "right": 0 if i == 3 else 2} for i in range(4)]}]
    am = sc["adornos"][0]["members"]
    zoom = [_zm(am[1]["palo"], 3, 3), _zm(am[2]["palo"], 3, 3)]
    new, ch = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet(zoom), cfg=D.Cfg(reconcile=False))
    assert [(c["item"], c["member"], c["new"]) for c in ch] == [("a0", 1, [3, 3, 32]), ("a0", 2, [3, 3, 32])]
    assert new["adornos"][0]["members"][1]["figure"] == 32 and new["adornos"][0]["members"][0]["figure"] == 16


def test_apply_to_scene_off_is_equal():
    sc = _scene()
    new, ch = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet([_zm(sc["grupos"][0]["members"][1]["palo"], 4, 4)]), on=False)
    assert ch == [] and json.dumps(new) == json.dumps(sc) and new is not sc
    new2, ch2 = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet([]), on=True)  # nothing matched: the scene gets params.zoom with the parts but no member changes
    assert ch2 == [] and new2["grupos"] == sc["grupos"]


@pytest.mark.skipif(not (GVAL / "index-val.json").is_file(), reason="the gval trial root is not here")
def test_cli_off_is_byte_identical(tmp_path):
    idx = json.loads((GVAL / "index-val.json").read_text())
    names = idx["lineas"][:2]
    assert P.main(["--split", "val", "--src", str(GVAL), "--out", str(tmp_path), "--off", "--lineas", ",".join(names)]) == 0
    for n in names:
        for ext in (".json", ".png"):
            assert (tmp_path / "lineas-val" / (n + ext)).read_bytes() == (GVAL / "lineas-val" / (n + ext)).read_bytes()
    assert json.loads((tmp_path / "zoom-timing-val.json").read_text()).keys() == set(names)


def test_cli_refuses_the_shared_root():
    with pytest.raises(SystemExit):
        P.run("val", GVAL, Path("/mnt/ssd2/aimpromptu/ocr/granular/scene"), on=False)
    with pytest.raises(SystemExit):
        P.run("val", GVAL, GVAL, on=False)


def _item(counts, stub_at=None):
    """members at x = 100, 140, ...; counts = [(left, right), ...]"""
    ms = [{"palo": [100 + 40 * i, 200.0, 103 + 40 * i, 300.0], "left": l, "right": r, "figure": {0: 8, 1: 8, 2: 16, 3: 32, 4: 64}[max(l, r)], "heads": []} for i, (l, r) in enumerate(counts)]
    polys = [{"level": 3, "stub": True, "points": [[stub_at, 250.0], [stub_at + 10, 250.0], [stub_at + 10, 260.0]]}] if stub_at else []
    return {"id": "g0", "members": ms, "polys": polys}


def test_reconcile_mode_of_the_consistent_gaps():
    it = _item([(0, 3), (3, 3), (3, 4), (3, 3), (3, 0)])  # gaps: 3/3 ok, 3/3 ok, 4 vs 3 bad, 3/3 ok: the mode is 3
    r = RC.reconcile_item(it, zoomed={2}, scope={2})
    assert [m["right"] for m in it["members"]] == [3, 3, 3, 3, 0] and it["members"][2]["figure"] == 32
    assert [(x["member"], x["old"], x["new"]) for x in r] == [(2, [3, 4, 64], [3, 3, 32])]


def test_reconcile_zoom_side_when_no_mode_and_unchanged_otherwise():
    it = _item([(0, 3), (4, 4), (4, 0)])  # one gap 3 vs 4, no consistent gap with a value > 0 apart from (4,4)->(4): 4 vs 4 consistent -> mode 4
    RC.reconcile_item(it, zoomed={1}, scope={0, 1, 2})
    assert it["members"][0]["right"] == 4
    it = _item([(0, 2), (3, 0)])  # no consistent gap: the zoom side (member 1, left 3) wins
    RC.reconcile_item(it, zoomed={1}, scope={1})
    assert (it["members"][0]["right"], it["members"][1]["left"]) == (3, 3)
    it = _item([(0, 2), (3, 0)])  # both or none zoomed: unchanged
    assert RC.reconcile_item(it, zoomed=set(), scope={1}) == [] and it["members"][0]["right"] == 2


def test_reconcile_leaves_a_gap_with_a_stub_and_a_gap_out_of_scope():
    it = _item([(0, 3), (3, 4), (3, 3), (3, 0)], stub_at=140.0)  # the 3 vs 4 ... gap (1, 2) is 4 vs 3 with a stub at x 140..150 between palos 143 and 180
    assert RC.reconcile_item(it, zoomed={1}, scope={1, 2}) == []
    it = _item([(0, 3), (3, 3), (4, 3), (3, 0)])
    assert RC.reconcile_item(it, zoomed=set(), scope={0}) == []  # the bad gap (1, 2) has no member in scope


def test_apply_to_scene_reconcile_records_why():
    sc = _scene()
    ms = sc["grupos"][0]["members"]  # counts 0/3 3/3 3/3 3/3 3/3 3/0 (all 32)
    zoom = [_zm(ms[1]["palo"], 3, 4)]  # the zoom says right 4 on member 1, left of member 2 is 3: a gap that disagrees
    new, ch = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet(zoom))
    nm = new["grupos"][0]["members"]
    assert nm[1]["right"] == nm[2]["left"] == 3  # the mode of the consistent gaps wins
    assert [c.get("why") for c in ch] == [None, "reconcile", "reconcile"] or all(c.get("why") in (None, "reconcile") for c in ch)
    assert any(c.get("why") == "reconcile" for c in ch)
    off, ch2 = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet(zoom), cfg=D.Cfg(reconcile=False))
    assert off["grupos"][0]["members"][1]["right"] == 4 and off["grupos"][0]["members"][2]["left"] == 3 and all("why" not in c for c in ch2)


def test_vote_majority_tie_goes_to_scale_one_else_base():
    assert P._vote([4, 3, 3], [0.9, 1.0, 1.1], 2) == 3
    assert P._vote([4, 3], [0.9, 1.0], 2) == 3  # a tie: the read at f = 1.0
    assert P._vote([4, 3], [0.9, 1.1], 2) == 2  # a tie with no read at 1.0: the base count


def test_part_scales_clip_and_dedupe():
    cfg = D.Cfg(scales=(0.9, 1.0, 1.1))
    assert P.part_scales({"z": 1.5}, cfg) == [(1.0, 1.5), (0.9, 1.35), (1.1, 1.65)]
    assert P.part_scales({"z": 1.75}, cfg) == [(1.0, 1.75), (0.9, 1.575)]  # 1.1 clips to Z_MAX = the z already read
    assert P.part_scales({"z": 1.5}, D.Cfg()) == [(1.0, 1.5)]


def test_apply_to_scene_scale_vote():
    sc = _scene()
    ms = sc["grupos"][0]["members"]
    zoom = [_zm(ms[2]["palo"], 4, 4, scale=0.9), _zm(ms[2]["palo"], 3, 3, scale=1.0), _zm(ms[2]["palo"], 4, 4, scale=1.1),  # two of three say 4
            _zm(ms[3]["palo"], 4, 4, scale=0.9), _zm(ms[3]["palo"], 2, 2, scale=1.0), _zm(ms[3]["palo"], 3, 3, scale=1.1)]  # no majority: the read at 1.0 (2)
    new, ch = P.apply_to_scene(sc, np.zeros((600, 3200), np.uint8), FakeDet(zoom), cfg=D.Cfg(scales=(0.9, 1.0, 1.1), reconcile=False))
    nm = new["grupos"][0]["members"]
    assert (nm[2]["left"], nm[2]["right"], nm[2]["figure"]) == (4, 4, 64)
    assert (nm[3]["left"], nm[3]["right"], nm[3]["figure"]) == (2, 2, 16)
