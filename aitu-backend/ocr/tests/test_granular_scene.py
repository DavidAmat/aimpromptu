"""The scene (``lab/granular/scene``): the JSON of a línea built from made-up detector outputs (no GPU), its checks, the conflicts of README section 4 and the crop scenes of section 5."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from lab.granular.det.claves import rules as CR
from lab.granular.det.figuras import ink as I
from lab.granular.scene import assemble as A
from lab.granular.scene import crop as C

W, H = 1200, 520
TOPS = (100.0, 330.0)  # the y of the top line of the two staffs; 24 px per space


def _staffs():
    cols = lambda top: np.stack([np.full(W, top + 24.0 * k, np.float32) for k in range(5)])  # noqa: E731
    return [CR.Staff(cols(t), None, r) for t, r in zip(TOPS, ("upper", "lower"))]


def _img(staffs):
    im = np.full((H, W), 255, np.uint8)
    for s in staffs:
        for k in range(5):
            y = int(round(s.cols[k][0]))
            im[y - 1 : y + 2, 20 : W - 20] = 0
    return im


def hb(x, y, w=30.0, h=26.0):
    return [x - w / 2, y - h / 2, x + w / 2, y + h / 2]


def _raw():
    """two grupos (the second one is a grupo of notas de adorno), two figuras (the second one is an adorno's too), a small head, a loose head, one of everything else"""
    y_e, y_g = TOPS[0] + 72.0, TOPS[0] + 48.0  # place 2 (space between lines 3 and 4 from the bottom) etc.
    g_main = {"score": 0.97, "box": [190, 40, 520, 190], "members": [
        {"palo": [215, 60, 221, 150], "tip": [218.0, 60.0], "up": True, "heads": [hb(200, y_e)], "left": 0, "right": 1, "figure": 8, "score": 0.9},
        {"palo": [315, 60, 321, 150], "tip": [318.0, 60.0], "up": True, "heads": [hb(300, y_g)], "left": 1, "right": 0, "figure": 8, "score": 0.9}],
        "polys": [{"level": 1, "stub": False, "points": [[218, 60], [318, 60], [318, 75], [218, 75]]}]}
    g_ad = {"score": 0.9, "box": [590, 40, 700, 190], "members": [
        {"palo": [615, 60, 619, 150], "tip": [617.0, 60.0], "up": True, "heads": [hb(603, y_e, 20, 18)], "left": 0, "right": 1, "figure": 16, "score": 0.9},
        {"palo": [665, 60, 669, 150], "tip": [667.0, 60.0], "up": True, "heads": [hb(653, y_g, 20, 18)], "left": 1, "right": 0, "figure": 16, "score": 0.9}], "polys": []}
    cab = [{"box": h, "score": 0.95} for g in (g_main, g_ad) for m in g["members"] for h in m["heads"]]
    f_main = {"box": [780, 100, 810, 200], "heads": [{"box": hb(790, TOPS[0] + 24.0), "place": 6, "hollow": False}], "palo": [805, 100, 809, 180], "up": True, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": "negra", "same_note": False,
              "pentagrama": 0, "shared": False, "palo_broken": False, "beam": None, "score": 0.9}
    f_ad = {"box": [880, 100, 900, 200], "heads": [{"box": hb(890, TOPS[0] + 96.0, 20, 18), "place": 0, "hollow": False}], "palo": None, "up": None, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": "negra", "same_note": False,
            "pentagrama": 0, "shared": False, "palo_broken": False, "beam": None, "score": 0.8}
    cab += [{"box": f_main["heads"][0]["box"], "score": 0.9}, {"box": f_ad["heads"][0]["box"], "score": 0.8}, {"box": hb(1000, TOPS[0] + 60.0), "score": 0.93}]  # the last one is in no unit: an orphan
    G = {"grupos": [g_main, g_ad], "cabezas": cab, "palos": []}
    F = {"figuras": [f_main, f_ad], "en_grupo": [], "small": [{"box": hb(1100, TOPS[0] + 36.0, 18, 16), "score": 0.8}], "dropped": [{"item": "figura", "rule": "no-pentagrama", "box": [5, 5, 30, 30], "heads": [[5, 5, 30, 30]], "score": 0.5}]}
    ad_g = {"box": [590, 40, 700, 190], "kind": "grupo", "slash": False, "members": [{"heads": [{"box": hb(603, y_e, 20, 18), "place": 2}], "palo": [615, 60, 619, 150], "up": True, "ganchos": 2, "figure": 16},
                                                                                     {"heads": [{"box": hb(653, y_g, 20, 18), "place": 4}], "palo": [665, 60, 669, 150], "up": True, "ganchos": 2, "figure": 16}],
            "polys": [], "alteraciones": [], "pentagrama": 0, "in_time": False, "score": 0.9}
    ad_f = {"box": [880, 100, 900, 200], "kind": "figura", "slash": True, "members": [{"heads": [{"box": hb(890, TOPS[0] + 96.0, 20, 18), "place": 0}], "palo": None, "up": None, "ganchos": 0, "figure": 4}], "polys": [], "alteraciones": [],
            "pentagrama": 0, "in_time": False, "score": 0.8}
    AD = {"adornos": [ad_g, ad_f], "grupos_de_adorno": [1], "figuras_de_adorno": [1], "small": [], "dropped": [{"item": "head", "rule": "net-small", "box": [1, 1, 20, 20], "score": 0.3}]}
    return {
        "grupos": G, "grupos_more": None, "figuras": F, "adornos": AD,
        "silencios": [{"box": [400, TOPS[0] + 20, 430, TOPS[0] + 80], "kind": "negra", "score": 0.95, "puntillo": None}, {"box": [500, 10, 520, 40], "kind": "negra", "score": 0.2, "puntillo": None}],
        "claves": {"claves": [{"box": [30, 80, 90, 230], "kind": "clave-de-sol", "small": False, "pentagrama": 0, "score": 0.97}], "armaduras": [{"box": [95, 100, 140, 190], "kind": "sostenidos", "count": 1, "pentagrama": 0, "score": 0.9,
                   "signs": [{"box": [95, 100, 120, 160], "kind": "sostenido", "score": 0.9}]}], "dropped": [{"item": "clave", "rule": "tiny", "box": [1, 1, 5, 5], "score": 0.4}]},
        "octavas": {"octavas": [{"kind": "8va", "numero": [700, 30, 730, 60], "linea": [735, 40, 1000, 46], "line": [[735, 43], [1000, 43]], "has_start": True, "has_end": True, "hook": False, "pentagrama": 0, "side": "above", "score": 0.9}], "dropped": []},
        "alteraciones": {"alteraciones": [{"box": [160, y_e - 25, 185, y_e + 25], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 2, "score": 0.9},
                                          {"box": [96, 101, 119, 159], "kind": "sostenido", "small": False, "parens": False, "pentagrama": 0, "place": 8, "score": 0.9},  # on the armadura: out
                                          {"box": [250, 10, 270, 40], "kind": "bemol", "small": False, "parens": False, "pentagrama": 0, "place": 0, "score": 0.2}], "dropped": []},
        "puntillos": {"puntillos": [{"box": [225, y_e - 6, 237, y_e + 6], "of": "nota", "head": hb(200, y_e), "order": 1, "pentagrama": 0, "score": 0.9},
                                    {"box": [440, TOPS[0] + 50, 452, TOPS[0] + 62], "of": "silencio", "head": [400, TOPS[0] + 20, 430, TOPS[0] + 80], "order": 1, "pentagrama": 0, "score": 0.9}],
                      "numeros": [{"box": [255, 20, 285, 50], "n": 3, "bracket": None, "grupo": [190, 40, 520, 190], "pentagrama": 0, "score": 0.97}], "dropped": []},
        "otros": {"trinos": [{"box": [770, 40, 810, 70], "kind": "tr", "wave": None, "note": {"box": hb(790, TOPS[0] + 24.0), "x": 790.0}, "alteracion": None, "pentagrama": 0, "score": 0.9}], "dropped": [{"why": "no-note", "box": [2, 2, 9, 9], "kind": "tr", "score": 0.6}]},
    }


@pytest.fixture(scope="module")
def built():
    st = _staffs()
    ic = I.Ink(_img(st), st)
    comp = [{"index": 1, "number": 1, "x0": 40.0, "x1": 600.0, "left": 0, "right": 1, "cont_prev": False, "cont_next": False}, {"index": 2, "number": 2, "x0": 600.0, "x1": 1150.0, "left": 1, "right": 2, "cont_prev": False, "cont_next": True}]
    bars = [{"x": 40.0, "kind": "start", "joined": True, "score": None}, {"x": 600.0, "kind": "normal", "joined": True, "score": None}, {"x": 1150.0, "kind": "none", "joined": False, "score": None}]
    img_meta = {"kind": "linea", "id": "toy__p0001__l1", "pdf": "toy", "page": 1, "linea": 1, "size": [W, H], "origin": [100, 200], "zoom": 4.0, "space": 24, "box_pt": [0, 0, 300, 130]}
    return A.build_scene(_raw(), st, ic, img_meta, [{"role": "upper"}, {"role": "lower"}], comp, bars, None, {"grupos": 0.1, "total": 0.5}), st


def test_every_key_and_every_reference(built):
    sc, _ = built
    assert A.check_scene(sc) == []
    assert set(A.KEYS) <= set(sc)
    json.dumps(sc)  # plain JSON
    assert sc["version"] == A.VERSION
    for key in ("kind", "id", "pdf", "page", "linea", "size", "origin", "zoom", "space", "box_pt"):
        assert key in sc["image"]
    assert [s["index"] for s in sc["staffs"]] == [0, 1] and sc["staffs"][0]["lines"][0] == [0, 100.0, 124.0, 148.0, 172.0, 196.0]
    assert all(len(r) == 6 for r in sc["staffs"][0]["lines"]) and sc["staffs"][0]["lines"][-1][0] == sc["staffs"][0]["x1"]
    assert {"detector", "item", "why", "box", "score"} <= set(sc["dropped"][0])
    assert sc["params"]["thresholds"]["alteraciones"] == 0.4 and "total" in sc["timing"]


def test_owners_and_conflicts(built):
    sc, _ = built
    by = {h["id"]: h for h in sc["heads"]}
    owners = [h["owner"] for h in sc["heads"]]
    assert owners.count("grupo") == 2 and owners.count("adorno") == 3 and owners.count("figura") == 1 and owners.count("orphan") == 2
    # the adorno's grupo and figura are taken out of grupos / figuras (into dropped by the scene, why adorno)
    assert len(sc["grupos"]) == 1 and len(sc["figuras"]) == 1 and len(sc["adornos"]) == 2
    why = [(d["item"], d["why"]) for d in sc["dropped"] if d["detector"] == "scene"]
    assert ("grupo", "adorno") in why and ("figura", "adorno") in why
    assert {a["kind"] for a in sc["adornos"]} == {"grupo", "figura"}
    # the places of the heads: computed once (the staff's lines are 24 px apart)
    assert by[sc["grupos"][0]["members"][0]["heads"][0]]["place"] == 2 and by[sc["grupos"][0]["members"][1]["heads"][0]]["place"] == 4
    # each head listed by exactly one unit; orphans = the loose head and the small one
    assert sorted(sc["orphans"]) == sorted(h["id"] for h in sc["heads"] if h["owner"] == "orphan")
    small = [h for h in sc["heads"] if h["owner"] == "orphan" and h["small"]]
    assert len(small) == 1
    # what the detectors dropped is there with its detector's name
    assert {"figuras", "adornos", "claves", "otros"} <= {d["detector"] for d in sc["dropped"]}


def test_other_items(built):
    sc, _ = built
    assert len(sc["silencios"]) == 1  # the one of score 0.2 is under the threshold
    assert len(sc["alteraciones"]) == 1  # the sign on the armadura is dropped by the scene, the weak one by the threshold
    assert any(d["detector"] == "scene" and d["item"] == "alteracion" and d["why"] == "armadura" for d in sc["dropped"])
    al = sc["alteraciones"][0]
    heads = {h["id"]: h for h in sc["heads"]}
    assert al["head"] is not None and heads[al["head"]]["box"][0] > al["box"][2] - 12  # the nearest head to its right
    assert [p["of"] for p in sc["puntillos"]] == ["nota", "silencio"]
    assert sc["puntillos"][0]["head"] == sc["grupos"][0]["members"][0]["heads"][0] and sc["puntillos"][1]["silencio"] == sc["silencios"][0]["id"]
    assert sc["numeros"][0]["grupo"] == sc["grupos"][0]["id"]
    assert sc["numeros"][0]["members"] == [0, 1] and sc["numeros"][0]["heads"] == [h for m in sc["grupos"][0]["members"] for h in m["heads"]]
    assert sc["trinos"][0]["head"] == sc["figuras"][0]["heads"][0]
    assert sc["octavas"][0]["x0"] == 700.0 and sc["octavas"][0]["x1"] == 1000.0
    assert sc["armaduras"][0]["count"] == 1 and sc["claves"][0]["id"] == "c0"


def test_adorno_members_keep_left_and_right(built):
    sc, _ = built
    g = next(a for a in sc["adornos"] if a["kind"] == "grupo")
    f = next(a for a in sc["adornos"] if a["kind"] == "figura")
    assert [(m["left"], m["right"]) for m in g["members"]] == [(0, 1), (1, 0)]  # copied from the grupo of the Grupos output the adorno was read from
    assert [(m["left"], m["right"]) for m in f["members"]] == [(0, 0)]


def test_which_members_a_number_covers():
    g = {"members": [{"palo": [x - 2, 0, x + 2, 90], "heads": [f"h{i}"]} for i, x in enumerate((100, 160, 220, 280, 340, 400))]}
    # under the bracket (+- 12 px)
    assert A.covered_members({"box": [210, 0, 240, 20], "n": 3, "bracket": [150, 0, 290, 10]}, g) == [1, 2, 3]
    assert A.covered_members({"box": [210, 0, 240, 20], "n": 3, "bracket": [155, 0, 225, 10]}, g) == [1, 2]
    # no bracket: the n neighbouring members nearest the number's centre
    assert A.covered_members({"box": [200, 0, 240, 20], "n": 3, "bracket": None}, g) == [1, 2, 3]
    assert A.covered_members({"box": [330, 0, 350, 20], "n": 3, "bracket": None}, g) == [3, 4, 5]
    assert A.covered_members({"box": [330, 0, 350, 20], "n": 9, "bracket": None}, g) == [0, 1, 2, 3, 4, 5]


def test_two_heads_of_one_unit_are_never_merged():
    st = _staffs()
    raw = _raw()
    f = raw["figuras"]["figuras"][0]
    f["heads"].append({"box": hb(790, TOPS[0] + 24.0 + 9), "place": 5, "hollow": False})  # 9 px under the first head: closer than the merge distance
    sc = A.build_scene(raw, st, I.Ink(_img(st), st), {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 4.0, "space": 24, "box_pt": [0, 0, 1, 1]})
    assert A.check_scene(sc) == []
    fig = next(x for x in sc["figuras"] if x["box"][0] == 780)
    assert len(set(fig["heads"])) == 2


def test_in_time_adorno_stays_a_normal_note():
    raw = _raw()
    for a in raw["adornos"]["adornos"]:
        a["in_time"] = True
    st = _staffs()
    sc = A.build_scene(raw, st, I.Ink(_img(st), st), {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 4.0, "space": 24, "box_pt": [0, 0, 1, 1]})
    assert A.check_scene(sc) == []
    assert sc["adornos"] == [] and len(sc["grupos"]) == 2 and len(sc["figuras"]) == 2
    assert all(h["small"] for h in sc["heads"] if h["owner"] != "orphan" and (560 < h["box"][0] < 700 or h["box"][0] > 870))
    assert sum(h["small"] for h in sc["heads"] if h["owner"] != "orphan") == 3


def test_check_scene_finds_faults(built):
    sc, _ = built
    bad = copy.deepcopy(sc)
    bad["grupos"][0]["members"][0]["heads"].append("h999")
    assert any("h999" in p for p in A.check_scene(bad))
    bad = copy.deepcopy(sc)
    bad["figuras"][0]["heads"].append(bad["grupos"][0]["members"][0]["heads"][0])  # two owners
    assert A.check_scene(bad)
    bad = copy.deepcopy(sc)
    bad["orphans"].pop()
    assert any("orphans" in p for p in A.check_scene(bad))
    bad = copy.deepcopy(sc)
    del bad["trinos"]
    assert A.check_scene(bad) == ["missing key trinos"]


# ------------------------------------------------------------------------------------------------------------------------------ crop scenes


def test_cut_scene_keeps_and_drops(built):
    sc, _ = built
    # a crop 0..760 wide: grupo 0 (190..520) wholly inside; the adorno grupo (590..700) inside; the figura at 780 is out; the octava is cut by the border; the compás 2 centre (875) is out
    cs = C.cut_scene(sc, "toy__c1", (0, 0), (760, H), [0, 0, 190, 130], 0.99)
    assert A.check_scene(cs) == []
    assert [g["id"] for g in cs["grupos"]] == [g["id"] for g in sc["grupos"]]
    assert cs["figuras"] == [] and cs["octavas"] == [] and cs["trinos"] == []
    assert [a["kind"] for a in cs["adornos"]] == ["grupo"]  # the adorno figura at x = 890 is outside
    assert cs["image"]["kind"] == "crop" and cs["image"]["crop"] == "toy__c1" and cs["image"]["shift"] == [0, 0] and cs["image"]["size"] == [760, H]
    assert [c["index"] for c in cs["compases"]] == [1] and len(cs["bars"]) == 2  # compás 2's centre is out; the bar at 600 is inside
    assert all(h["owner"] == "orphan" or h["box"][2] <= 760 for h in cs["heads"])
    # puntillos' references that left the crop become null, never dangle
    assert all(p["head"] is None or p["head"] in {h["id"] for h in cs["heads"]} for p in cs["puntillos"])
    # a grupo cut by the border is left out with its heads
    cut = C.cut_scene(sc, "toy__c2", (0, 0), (400, H))
    assert cut["grupos"] == [] and all(h["id"] not in {x for g in sc["grupos"] for m in g["members"] for x in m["heads"]} for h in cut["heads"])
    assert A.check_scene(cut) == []


def test_cut_scene_reads_old_files_without_the_new_fields(built):
    sc, _ = built
    old = copy.deepcopy(sc)
    for n in old["numeros"]:
        del n["members"], n["heads"]
    cs = C.cut_scene(old, "toy__c4", (0, 0), (760, H))
    assert cs["numeros"] and cs["numeros"][0]["members"] == []


def test_cut_scene_moves_everything_by_the_shift(built):
    sc, _ = built
    dx, dy = 150, 20
    cs = C.cut_scene(sc, "toy__c3", (dx, dy), (700, 480))
    assert A.check_scene(cs) == []
    g_in = {g["id"]: g for g in sc["grupos"]}
    for g in cs["grupos"]:
        o = g_in[g["id"]]
        assert g["box"] == [round(o["box"][0] - dx, 1), round(o["box"][1] - dy, 1), round(o["box"][2] - dx, 1), round(o["box"][3] - dy, 1)]
        assert g["members"][0]["tip"] == [round(o["members"][0]["tip"][0] - dx, 1), round(o["members"][0]["tip"][1] - dy, 1)]
    assert cs["image"]["origin"] == [sc["image"]["origin"][0] + dx, sc["image"]["origin"][1] + dy]
    assert cs["staffs"][0]["x0"] == 0 and cs["staffs"][0]["lines"][0][0] == 0.0 and cs["staffs"][0]["lines"][0][1] == round(100.0 - dy, 1)
    ids = {h["id"] for h in cs["heads"]}
    assert all(a["head"] is None or a["head"] in ids for a in cs["alteraciones"])
    assert sc["heads"] and sc["grupos"][0]["box"][0] == 190.0  # the input scene is untouched


# ------------------------------------------------------------------------------------------------------------------------------ real files (when they exist)


def _saved(split="val"):
    d = C.ROOT / f"lineas-{split}"
    fs = sorted(d.glob("*.json")) if d.is_dir() else []
    return fs


@pytest.mark.skipif(not _saved(), reason="no saved scenes yet")
def test_saved_scenes_are_valid():
    n = 0
    for p in _saved():
        s = json.loads(p.read_text())
        if s.get("version") != A.VERSION:  # written by an older code
            continue
        n += 1
        assert A.check_scene(s) == [], p.name
        if n >= 30:
            break
        assert s["image"]["id"] == p.stem and p.with_suffix(".png").is_file()
    idx = C.ROOT / "index-val.json"
    if idx.is_file():
        ix = json.loads(idx.read_text())
        for c, e in list(ix["crops"].items())[:20] if ix.get("version") == A.VERSION else []:
            assert set(e) == {"linea", "box", "shift", "ncc"} and e["linea"] in ix["lineas"]
            cs = json.loads((C.ROOT / "crops-val" / f"{c}.json").read_text())
            assert A.check_scene(cs) == [] and cs["image"]["shift"] == e["shift"]
            assert cs["image"]["size"] == [e["box"][2] - e["box"][0], e["box"][3] - e["box"][1]]
