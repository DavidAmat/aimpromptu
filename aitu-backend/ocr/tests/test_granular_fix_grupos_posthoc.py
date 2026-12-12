"""Tests of the grupos fix (3B.4.4, ``lab/granular/fix/grupos``): made-up scenes only.

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_grupos_posthoc.py -q
"""

import copy
import json

import numpy as np

from lab.granular.fix.grupos import geom as G
from lab.granular.fix.grupos import posthoc as P
from lab.granular.scene import assemble as A

BEAM_Y = (100.0, 160.0)  # the 2 beams (levels 1 and 2) span y 100..160 (palos up: the beam hangs at the top)


def head(i, cx, cy, owner="orphan", of=None, pent=0, hollow=False, small=False):
    return {"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": pent, "place": 0, "hollow": hollow, "small": small, "score": 0.9, "owner": owner, "of": of,
            "why": "en-grupo" if owner == "orphan" else None}


def member(hid, cx, cy, left, right, up=True):
    px = cx + 13.5  # the palo at the head's right edge
    return {"palo": [px - 2, 100.0, px + 2, cy], "up": up, "tip": [px, 100.0], "heads": [hid], "left": left, "right": right, "figure": 32, "score": 0.8}


def make(extra_heads=(), figuras=(), grupos=None, numeros=()):
    """a grupo g0 of 3 members (palos up, 2 beams) at x 100, 300, 500, heads at y 260; the extras on top"""
    heads = [head("h0", 100, 260, "grupo", "g0"), head("h1", 300, 260, "grupo", "g0"), head("h2", 500, 260, "grupo", "g0")]
    heads += list(extra_heads)
    ms = [member("h0", 100, 260, 0, 2), member("h1", 300, 260, 2, 2), member("h2", 500, 260, 2, 0)]
    poly = lambda l, y0, y1: {"level": l, "stub": False, "points": [[113.5, y0], [513.5, y0], [513.5, y1], [113.5, y1]]}  # noqa: E731
    g0 = {"id": "g0", "box": [85, 100, 530, 273], "score": 0.8, "pentagramas": [0], "members": ms, "polys": [poly(1, 100, 130), poly(2, 130, 160)]}
    s = {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [700, 400], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
         "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": 700, "lines": [[0, 220, 244, 268, 292, 316], [700, 220, 244, 268, 292, 316]]}],
         "compases": [], "bars": [], "heads": heads, "grupos": [g0] if grupos is None else grupos, "figuras": list(figuras), "adornos": [], "orphans": [h["id"] for h in heads if h["owner"] == "orphan"],
         "silencios": [], "alteraciones": [], "puntillos": [], "numeros": list(numeros), "claves": [], "armaduras": [], "octavas": [], "trinos": [], "dropped": [], "params": {}, "timing": {}}
    return s


def figura(fid, hs, cx, palo_y0=200.0, up=True, figure=4):
    px = cx + 13.5
    return {"id": fid, "box": [cx - 15, palo_y0, cx + 15, 273], "heads": hs, "palo": [px - 1.5, palo_y0, px + 1.5, 260], "up": up, "ganchos": 0, "gancho": None, "figure": figure, "subgrupo": "negra",
            "palo_broken": False, "same_note": False, "pentagrama": 0, "score": 0.7}


def of_head(s, i):
    return next(h for h in s["heads"] if h["id"] == i)


def test_orphan_between_two_members_joins_with_the_right_figure():
    s = make([head("h3", 200, 260)])
    assert A.check_scene(s) == []
    new, ch = P.apply(s)
    assert A.check_scene(new) == []
    g = new["grupos"][0]
    assert [m["heads"] for m in g["members"]] == [["h0"], ["h3"], ["h1"], ["h2"]]
    m = g["members"][1]
    assert m["figure"] == 16 and m["left"] == m["right"] == 2 and m["up"] is True and m["inferred"] == "join"
    assert abs((m["palo"][0] + m["palo"][2]) / 2 - 213.5) < 1e-6  # the heads' right edge (215) - 1.5
    assert m["palo"][1] == 100.0 and m["palo"][3] == 260 and m["tip"] == [213.5, 100.0]
    h = of_head(new, "h3")
    assert (h["owner"], h["of"], h["why"]) == ("grupo", "g0", None)
    assert new["orphans"] == [] and s["orphans"] == ["h3"]  # the input is untouched
    assert new["params"]["fix_grupos"]["version"] == P.VERSION
    assert new["params"]["fix_grupos"]["changes"] == [{"rule": "join", "grupo": "g0", "member": 1, "heads": ["h3"], "from": "orphan"}]
    assert ch == new["params"]["fix_grupos"]["changes"]


def test_figura_between_two_members_joins_and_leaves_the_figuras():
    s = make([head("h3", 200, 240, "figura", "f0")], figuras=[figura("f0", ["h3"], 200, palo_y0=190)])
    assert A.check_scene(s) == []
    new, ch = P.apply(s)
    assert A.check_scene(new) == []
    assert new["figuras"] == [] and len(new["grupos"][0]["members"]) == 4
    assert ch[0]["from"] == "figura f0" and of_head(new, "h3")["owner"] == "grupo"


def test_figura_with_the_opposite_palo_is_another_voice():
    s = make([head("h3", 200, 240, "figura", "f0")], figuras=[figura("f0", ["h3"], 200, palo_y0=190, up=False)])
    s["figuras"][0]["palo"] = [186.5, 240, 189.5, 300]
    new, ch = P.apply(s)
    assert ch == [] and new == s


def test_another_grupo_covering_the_x_in_the_pentagrama_blocks_the_join():
    s = make([head("h3", 200, 260), head("h4", 150, 262, "grupo", "g1"), head("h5", 260, 262, "grupo", "g1")])
    g1 = {"id": "g1", "box": [135, 100, 275, 275], "score": 0.8, "pentagramas": [0], "members": [member("h4", 150, 262, 0, 1), member("h5", 260, 262, 1, 0)],
          "polys": [{"level": 1, "stub": False, "points": [[163.5, 100], [273.5, 100], [273.5, 120], [163.5, 120]]}]}
    s["grupos"].append(g1)
    s["orphans"] = ["h3"]
    assert A.check_scene(s) == []
    new, ch = P.apply(s)
    assert [c for c in ch if c["rule"] == "join"] == []
    assert of_head(new, "h3")["owner"] == "orphan"


def test_a_head_above_the_beam_side_or_hollow_is_not_taken():
    s = make([head("h3", 200, 140)])  # under the beams' inner edge + 0.5 SP: no (it is in the beam)
    assert P.apply(s)[1] == []
    s = make([head("h3", 200, 260, hollow=True)])
    assert P.apply(s)[1] == []


def test_two_candidates_between_the_same_pair_both_join_in_x_order():
    s = make([head("h3", 160, 262), head("h4", 240, 258)])
    new, ch = P.apply(s)
    assert A.check_scene(new) == []
    assert [m["heads"] for m in new["grupos"][0]["members"]] == [["h0"], ["h3"], ["h4"], ["h1"], ["h2"]]
    assert sorted(c["heads"][0] for c in ch) == ["h3", "h4"] and [c["member"] for c in ch] == [1, 2]


def test_numeros_members_are_remapped_and_the_new_member_added():
    n = {"box": [100, 70, 520, 95], "n": 3, "bracket": [100, 80, 520, 95], "grupo": "g0", "members": [0, 1, 2], "heads": ["h0", "h1", "h2"], "pentagrama": 0, "score": 0.9}
    n2 = {"box": [300, 70, 520, 95], "n": 2, "bracket": [300, 80, 520, 95], "grupo": "g0", "members": [1, 2], "heads": ["h1", "h2"], "pentagrama": 0, "score": 0.9}
    s = make([head("h3", 200, 260)], numeros=[n, n2])
    assert A.check_scene(s) == []
    new, _ = P.apply(s)
    assert A.check_scene(new) == []
    a, b = new["numeros"]
    assert a["members"] == [0, 1, 2, 3] and sorted(a["heads"]) == ["h0", "h1", "h2", "h3"]  # it covers both neighbours: it covers the new one
    assert b["members"] == [2, 3] and sorted(b["heads"]) == ["h1", "h2"]  # shifted (h1 and h2 are now members 2 and 3)


def test_chord_head_stacked_on_a_member_goes_to_it():
    s = make([head("h3", 300, 236)])  # stacked right over h1 (a second above it), the palo of h1 serves it
    assert A.check_scene(s) == []
    new, ch = P.apply(s)
    assert A.check_scene(new) == []
    assert [c["rule"] for c in ch] == ["chord"] and ch[0]["member"] == 1
    m = new["grupos"][0]["members"][1]
    assert m["heads"] == ["h3", "h1"] and m["inferred_heads"] == ["h3"] and len(new["grupos"][0]["members"]) == 3
    assert of_head(new, "h3")["owner"] == "grupo"


def test_chord_head_in_the_column_below_a_palo_with_ink():
    # a head far under the member's head (3 SP) with the stem's ink between: the column rule; with no ink it is not taken
    s = make([head("h3", 300, 330)])
    ink = np.full((400, 700), 255, np.uint8)
    assert P.apply(s, ink)[1] == []
    ink[260:330, 311:316] = 0
    new, ch = P.apply(s, ink)
    assert [(c["rule"], c["heads"]) for c in ch] == [("chord", ["h3"])]
    # a head whose edge is not on the palo (a second voice's head at 1.5 head widths) is no chord of it, with ink or not
    s = make([head("h3", 345, 330)])
    assert P.apply(s, ink, on={"join": False})[1] == []


def test_switches_off_give_the_input():
    s = make([head("h3", 200, 260), head("h4", 300, 236)])
    new, ch = P.apply(s, on={"join": False, "chord": False})
    assert ch == [] and json.dumps(new) == json.dumps(s) and new is not s
    new, ch = P.apply(s, on={"join": False})
    assert [c["rule"] for c in ch] == ["chord"]
    new, ch = P.apply(s, on={"chord": False})
    assert {c["rule"] for c in ch} == {"join"} and of_head(new, "h4")["owner"] == "orphan" and of_head(new, "h3")["owner"] == "grupo"


def test_input_is_never_changed():
    s = make([head("h3", 200, 260), head("h4", 300, 236)])
    before = copy.deepcopy(s)
    P.apply(s)
    assert s == before


def test_candidate_units_columns():
    s = make([head("h3", 200, 260), head("h4", 205, 220), head("h5", 400, 260, hollow=True), head("h6", 400, 220)])
    u = {tuple(u["heads"]) for u in G.candidate_units(s)}
    assert u == {("h4", "h3"), ("h6",)}  # two orphans stacked in one column are one unit; the hollow one is no candidate


def test_geom_beam_at_and_neighbours():
    s = make()
    g = s["grupos"][0]
    n, in_up, in_dn, out_up, out_dn = G.beam_at(g, 200)
    assert n == 2 and in_up == 160 and out_up == 100 and G.beam_at(g, 50) is None
    hbi = G.heads_by_id(s)
    L, R = G.neighbours(g, 200, 0, hbi)
    assert L is g["members"][0] and R is g["members"][1] and G.neighbours(g, 200, 1, hbi) == (None, None)
    assert G.members_x(g) == [113.5, 313.5, 513.5]


def test_a_head_of_another_unit_on_the_path_to_the_beam_blocks_the_join():
    # h3 (unit) at y 260 between h0 and h1; another head h4 (a chord of another pentagrama) stands in the column of the inferred palo, between h3 and the beam
    s = make([head("h3", 200, 260), head("h4", 203, 200, "figura", "f0", pent=1)], figuras=[figura("f0", ["h4"], 203, palo_y0=120)])
    s["figuras"][0]["pentagrama"] = 1
    assert A.check_scene(s) == []
    new, ch = P.apply(s)
    assert [c for c in ch if "h3" in c["heads"]] == [] and of_head(new, "h3")["owner"] == "orphan"
    # the same head farther away in x (more than half a head width from the palo) does not block
    s = make([head("h3", 200, 260), head("h4", 240, 200, "grupo", "g0")])
    s["grupos"][0]["members"][1]["heads"].append("h4")
    s["orphans"] = ["h3"]
    assert A.check_scene(s) == []
    assert [c["heads"] for c in P.apply(s)[1]] == [["h3"]]


# ------------------------------------------------------------------------------------------------------------------------------ extend


def two_members(extra_heads):
    """grupo g0 with only h0 (x 100) and h1 (x 300) (palos up, 2 beams, polys from x 113.5 to 313.5); the extras are what the detectors left out"""
    s = make(extra_heads)
    s["heads"] = [h for h in s["heads"] if h["id"] != "h2"]
    g = s["grupos"][0]
    g["members"] = g["members"][:2]
    g["members"][1]["right"] = 0
    g["members"][1]["palo"][3] = 260
    for p in g["polys"]:
        p["points"] = [[x if x < 300 else 313.5, y] for x, y in p["points"]]
    g["box"] = [85, 100, 330, 273]
    s["orphans"] = [h["id"] for h in s["heads"] if h["owner"] == "orphan"]
    return s


def beam_img(x_end, stem_x=413.5, stem=True, levels=((100, 112), (118, 130))):
    """a made-up line: the beam (two levels, rows y0..y1) from x 111 to x_end, and the stem of the orphan at stem_x from the beam to its head (y 260)"""
    img = np.full((400, 700), 255, np.uint8)
    for a, b in levels:
        img[a:b, 111:int(x_end)] = 0
    if stem:
        img[100:260, int(stem_x) - 2:int(stem_x) + 2] = 0
    return img


def test_extend_a_beam_that_goes_on_to_an_orphan_with_a_stem():
    s = two_members([head("h3", 400, 260)])
    assert A.check_scene(s) == []
    img = beam_img(418)
    assert G.follow_beam(img, s["grupos"][0], "right") >= 410
    new, ch = P.apply(s, img)
    assert A.check_scene(new) == []
    assert [(c["rule"], c["heads"], c["side"]) for c in ch] == [("extend", ["h3"], "right")]
    g = new["grupos"][0]
    assert [m["heads"] for m in g["members"]] == [["h0"], ["h1"], ["h3"]]
    m = g["members"][2]
    assert (m["left"], m["right"], m["figure"], m["up"], m["inferred"]) == (2, 0, 16, True, "extend")
    assert g["members"][1]["right"] == 2  # the old end member's facing count: the beams at the midpoint
    assert abs((m["palo"][0] + m["palo"][2]) / 2 - 413.5) < 1e-6 and m["palo"][1] == 100 and m["palo"][3] == 260
    assert len(g["polys"]) == 2 + 2 and g["box"][2] >= 415 and of_head(new, "h3")["owner"] == "grupo" and new["orphans"] == []
    assert new["params"]["fix_grupos"]["changes"][0]["rule"] == "extend"


def test_extend_a_beam_that_stops_before_the_orphan_is_no_join():
    s = two_members([head("h3", 400, 260)])
    img = beam_img(340)  # the beam ends 70 px before the orphan's stem
    new, ch = P.apply(s, img)
    assert ch == [] and of_head(new, "h3")["owner"] == "orphan"
    # no stem in the ink: no join either
    new, ch = P.apply(s, beam_img(418, stem=False))
    assert ch == []
    # no image: no extension
    assert P.apply(s)[1] == []


def test_extend_counts_beams_in_the_ink_and_follows_a_gap():
    s = two_members([head("h3", 400, 260)])
    img = beam_img(418, levels=((100, 112),))  # one beam only on the right
    img[100:112, 340:343] = 255  # a gap of 3 px (a staff line, a broken print) is crossed
    new, ch = P.apply(s, img)
    m = new["grupos"][0]["members"][2]
    assert (m["left"], m["figure"]) == (1, 8) and new["grupos"][0]["members"][1]["right"] == 1
    img[100:112, 340:350] = 255  # a gap of 10 px stops the beam
    assert P.apply(s, img)[1] == []


def test_extend_off_gives_the_input_and_ink_beams():
    s = two_members([head("h3", 400, 260)])
    img = beam_img(418)
    new, ch = P.apply(s, img, on={"extend": False})
    assert ch == [] and json.dumps(new) == json.dumps(s)
    assert G.ink_beams(img, 380, 100.0, True) == 2 and G.ink_beams(img, 380, 90.0, False) == 0


# ------------------------------------------------------------------------------------------------------------------------------ share and bridge


def two_grupos(empty=True):
    """g0 (made by ``make``: members h0 (x 100), h1, h2, palos up at the heads' right edge) and g1: a member with no heads whose palo goes DOWN from the left edge of h0 (x 85), and a member with its own head h5 at x 300,
    y 330 (palo down at its left edge)"""
    s = make([head("h5", 300, 330, "grupo", "g1", pent=0)])
    m_empty = {"palo": [83.0, 260.0, 87.0, 340.0], "up": False, "tip": [85.0, 340.0], "heads": [], "left": 0, "right": 2, "figure": 16, "score": 0.5}
    m5 = {"palo": [283.0, 330.0, 287.0, 340.0], "up": False, "tip": [285.0, 340.0], "heads": ["h5"], "left": 2, "right": 0, "figure": 16, "score": 0.7}
    s["grupos"].append({"id": "g1", "box": [83, 260, 315, 343], "score": 0.7, "pentagramas": [0], "members": [m_empty, m5],
                        "polys": [{"level": 1, "stub": False, "points": [[83.0, 328.0], [287.0, 328.0], [287.0, 340.0], [83.0, 340.0]]}]})
    return s


def test_share_a_member_with_no_heads_whose_palo_serves_the_heads_of_another_direction():
    s = two_grupos()
    new, ch = P.apply(s, on={"join": False, "chord": False, "bridge": False, "extend": False})
    assert [(c["rule"], c["grupo"], c["member"], c["heads"]) for c in ch] == [("share", "g1", 0, ["h0"])]
    m = new["grupos"][1]["members"][0]
    assert m["heads"] == ["h0"] and m["shared_heads"] == ["h0"] and new["grupos"][0]["members"][0]["heads"] == ["h0"]
    assert of_head(new, "h0")["owner"] == "grupo" and of_head(new, "h0")["of"] == "g0"  # the owner stays
    assert [b for b in A.check_scene(new) if b not in A.check_scene(s)] == ["head h0 held by ['g0', 'g1']"]  # on purpose: the reader writes the head with =
    assert [c["rule"] for c in P.apply(s, on={"join": False, "share": False, "chord": False, "bridge": False, "extend": False})[1]] == []


def test_share_nothing_served_and_the_same_direction_stay():
    s = two_grupos()
    s["grupos"][1]["members"][0]["palo"] = [40.0, 260.0, 44.0, 340.0]  # far from every head
    assert P.apply(s)[1] == []
    s = two_grupos()
    s["grupos"][1]["members"][0]["up"] = True  # the same direction as the member that holds h0: that palo is the other palo of the same stem, not a chord shared
    s["grupos"][1]["members"][0]["palo"] = [112.0, 150.0, 116.0, 260.0]
    assert [c for c in P.apply(s)[1] if c["rule"] == "share"] == []


def test_share_numero_heads_follow():
    s = two_grupos()
    n = {"box": [80, 330, 300, 350], "n": 2, "bracket": [80, 330, 300, 345], "grupo": "g1", "members": [0, 1], "heads": ["h5"], "pentagrama": 0, "score": 0.9}
    s["numeros"] = [n]
    new, _ = P.apply(s, on={"join": False, "chord": False, "bridge": False, "extend": False})
    assert sorted(new["numeros"][0]["heads"]) == ["h0", "h5"]


def bridge_scene(extra_heads=()):
    """g0: member M (heads h0, h1 stacked at x 100, palo up at the right edge); g1: member N (head h2 at x 400, palo down at its left edge x 385 from y 200 to the beam at y 342); the chord's second palo and the beam are in the ink"""
    s = make([head("h2", 400, 200, "grupo", "g1", pent=0)] + list(extra_heads))
    s["heads"] = [h for h in s["heads"] if h["id"] not in ("h1",)]
    s["heads"].append(head("h1", 100, 224, "grupo", "g0"))
    g0 = s["grupos"][0]
    g0["members"] = [{"palo": [111.5, 100.0, 115.5, 224.0], "up": True, "tip": [113.5, 100.0], "heads": ["h0", "h1"], "left": 0, "right": 0, "figure": 8, "score": 0.8}]
    g0["members"][0]["heads"] = ["h0", "h1"]
    s["heads"] = [h for h in s["heads"] if h["id"] != "h2"] + [head("h2", 400, 200, "grupo", "g1", pent=0)]
    h0 = of_head(s, "h0")
    h0["box"] = [85, 187, 115, 213]
    h0["owner"], h0["of"] = "grupo", "g0"
    g0["box"] = [85, 100, 130, 237]
    g0["polys"] = []
    n = {"palo": [383.0, 200.0, 387.0, 342.0], "up": False, "tip": [385.0, 342.0], "heads": ["h2"], "left": 0, "right": 0, "figure": 8, "score": 0.7}
    s["grupos"].append({"id": "g1", "box": [383, 187, 415, 342], "score": 0.7, "pentagramas": [0], "members": [n], "polys": []})
    s["orphans"] = [h["id"] for h in s["heads"] if h["owner"] == "orphan"]
    return s


def bridge_img(beam_to=388, gap=None):
    img = np.full((400, 700), 255, np.uint8)
    img[224:342, 83:87] = 0  # the chord's second palo, down from the left edge of its heads
    img[330:342, 83:beam_to] = 0  # the beam (12 px) to N's palo
    img[200:342, 383:387] = 0  # N's palo
    if gap:
        img[330:342, gap[0]:gap[1]] = 255
    return img


def test_bridge_a_chords_second_palo_and_its_beam_to_another_grupo():
    s = bridge_scene()
    assert A.check_scene(s) == []
    img = bridge_img()
    new, ch = P.apply(s, img)
    assert [(c["rule"], c["grupo"], c["member"], c["heads"]) for c in ch] == [("bridge", "g1", 0, ["h0", "h1"])]
    g1 = new["grupos"][1]
    m, n = g1["members"]
    assert m["inferred"] == "bridge" and m["up"] is False and m["heads"] == ["h0", "h1"] and m["shared_heads"] == ["h0", "h1"]
    assert (m["left"], m["right"], m["figure"]) == (0, 1, 8) and n["left"] == 1  # the counts by the ink; N's facing count
    assert abs((m["palo"][0] + m["palo"][2]) / 2 - 85) <= 4 and m["palo"][3] > 335 and len(g1["polys"]) == 1 and g1["pentagramas"] == [0]
    assert len(new["grupos"][0]["members"]) == 1  # M keeps its member
    assert [c["rule"] for c in P.apply(new, img)[1]] == []  # a second run finds nothing: the heads are held by a member of that direction
    assert [c["rule"] for c in P.apply(s, img, on={"bridge": False})[1]] == [] and json.dumps(P.apply(s, img, on={"bridge": False, "share": False})[0]) == json.dumps(s)


def test_bridge_is_rejected_when_the_beam_reaches_nothing_or_a_head_is_in_the_way_or_no_image():
    s = bridge_scene()
    assert P.apply(s, bridge_img(beam_to=300))[1] == []  # the beam stops 85 px before N's palo
    assert P.apply(s, bridge_img(gap=(200, 230)))[1] == []  # a gap of 30 px
    assert P.apply(s)[1] == []  # no image
    assert P.apply(bridge_scene([head("h9", 200, 335, "grupo", "g0")]), bridge_img())[1] == []  # a head on the beam
    s = bridge_scene([head("h9", 72, 280, "grupo", "g0")])  # a head of another unit on the second palo
    assert P.apply(s, bridge_img())[1] == []


def test_bridge_is_rejected_when_the_second_palo_runs_inside_an_alteracion():
    s = bridge_scene()
    s["alteraciones"] = [{"id": "al0", "box": [78.0, 180.0, 100.0, 345.0], "kind": "sostenido", "small": False, "parens": False, "pentagrama": 0, "place": 0, "head": None, "score": 0.9}]
    assert P.apply(s, bridge_img())[1] == []  # the "palo" and its "beam" are strokes of a sign
