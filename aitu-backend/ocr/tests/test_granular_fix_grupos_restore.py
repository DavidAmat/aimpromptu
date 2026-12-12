"""Tests of the grupos restore step (3B.4.4, ``lab/granular/fix/grupos/restore``): made-up scenes and a fake Grupos reader (no network).

    cd aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= .venv/bin/python -m pytest ocr/tests/test_granular_fix_grupos_restore.py -q
"""

import copy

import numpy as np
import pytest

from lab.granular.fix.grupos import restore as R
from lab.granular.scene import assemble as A

IMG = np.full((400, 900), 255, np.uint8)
BOX = [85.0, 100.0, 730.0, 280.0]  # the dropped grupo's box


def head(i, cx, cy=260.0, owner="orphan", of=None, small=True):
    return {"id": i, "box": [cx - 15, cy - 13, cx + 15, cy + 13], "pentagrama": 0, "place": 0, "hollow": False, "small": small, "score": 0.9, "owner": owner, "of": of, "why": "long-palo" if owner == "orphan" else None}


def make(n_orph=5, ad_sets=(("a0", ("h5", "h6")),), extra=(), figuras=()):
    """orphan heads h0..h(n-1) at x 100, 200, ...; adorno heads after them (one adorno per entry of ``ad_sets``: id and its head ids); ``extra``: more heads"""
    heads = [head(f"h{i}", 100 + 100 * i) for i in range(n_orph)]
    adornos = []
    k = n_orph
    for aid, ids in ad_sets:
        for hid in ids:
            heads.append(head(hid, 100 + 100 * k, owner="adorno", of=aid))
            k += 1
        adornos.append({"id": aid, "box": [0, 0, 1, 1], "kind": "figura", "slash": None, "members": [{"heads": list(ids), "palo": [0, 0, 1, 1], "up": True, "ganchos": 0, "figure": 32, "left": 0, "right": 0}], "polys": [], "pentagrama": 0, "score": 0.6})
    heads += list(extra)
    return {"version": "t", "image": {"kind": "linea", "id": "x", "pdf": "x", "page": 1, "linea": 1, "size": [900, 400], "origin": [0, 0], "zoom": 6.25, "space": 24, "box_pt": [0, 0, 1, 1]},
            "staffs": [{"index": 0, "role": "single", "extra": None, "small": False, "x0": 0, "x1": 900, "lines": [[0, 220, 244, 268, 292, 316], [900, 220, 244, 268, 292, 316]]}],
            "compases": [], "bars": [], "heads": heads, "grupos": [], "figuras": list(figuras), "adornos": adornos, "orphans": [h["id"] for h in heads if h["owner"] == "orphan"],
            "silencios": [], "alteraciones": [], "puntillos": [], "numeros": [], "claves": [], "armaduras": [], "octavas": [], "trinos": [],
            "dropped": [{"detector": "scene", "item": "grupo", "why": "adorno", "box": list(BOX), "score": 0.5}, {"detector": "adornos", "item": "palo", "why": "palo-broken", "box": [1, 1, 5, 9], "score": 0.2}],
            "params": {"runs": {"grupos": "g234"}}, "timing": {}}


def fake(s, ids=None, box=None, shift=0.0):
    """the Grupos output: one grupo whose members are the heads ``ids`` (one head a member, palos up)"""
    by = {h["id"]: h for h in s["heads"]}
    ids = ids if ids is not None else [h["id"] for h in s["heads"]]
    ms = []
    for i in ids:
        b = [by[i]["box"][0] + shift, by[i]["box"][1], by[i]["box"][2] + shift, by[i]["box"][3]]
        px = b[2] - 1
        ms.append({"palo": [px - 2, 110.0, px + 2, 260.0], "tip": [px, 110.0], "up": True, "heads": [b], "left": 2, "right": 2, "figure": 32, "score": 0.8})
    pg = {"score": 0.55, "box": list(box or BOX), "members": ms, "polys": [{"level": 1, "stub": False, "points": [[100, 110], [700, 110], [700, 130], [100, 130]]}]}
    return {"grupos": [pg], "cabezas": []}


@pytest.fixture(autouse=True)
def _reset():
    old = (R.ON, R.READER, R.STEAL_FIGURAS)
    yield
    R.ON, R.READER, R.STEAL_FIGURAS = old


def test_restore_when_orphans_dominate():
    s = make(5, (("a0", ("h5", "h6")),))
    assert A.check_scene(s) == []
    before = copy.deepcopy(s)
    R.READER = lambda sc, img: fake(sc)
    new, ch = R.restore(s, IMG)
    assert s == before  # the input is never changed
    assert A.check_scene(new) == []
    assert len(ch) == 1 and ch[0]["grupo"] == "g0" and ch[0]["adornos_released"] == ["a0"] and ch[0]["skipped_heads"] == []
    assert ch[0]["heads"] == [f"h{i}" for i in range(7)]
    g = new["grupos"][0]
    assert g["restored"] == "adorno" and len(g["members"]) == 7 and g["pentagramas"] == [0]
    assert [m["heads"] for m in g["members"]] == [[f"h{i}"] for i in range(7)]
    assert new["adornos"] == [] and new["orphans"] == []
    assert all(h["owner"] == "grupo" and h["of"] == "g0" and h["why"] is None for h in new["heads"])
    assert all(h["small"] for h in new["heads"])  # small stays on the heads
    assert [d["item"] for d in new["dropped"]] == ["palo"]  # the grupo's own record is gone, the others stay
    assert new["params"]["fix_grupos_restore"] == [{k: ch[0][k] for k in ("grupo", "heads", "adornos_released", "figuras_released", "skipped_heads")}]
    assert new["params"]["runs"] == {"grupos": "g234"}


def test_nothing_when_adorno_heads_dominate():
    s = make(2, (("a0", ("h2", "h3", "h4")),))

    def boom(sc, img):
        raise AssertionError("the network must not be read")

    R.READER = boom
    new, ch = R.restore(s, IMG)
    assert new == s and ch == []
    # three orphans but as many adorno heads: not more
    s = make(3, (("a0", ("h3", "h4", "h5")),))
    new, ch = R.restore(s, IMG)
    assert new == s and ch == []
    # fewer than three orphans
    s = make(2, (("a0", ("h2",)),))
    assert R.restore(s, IMG)[0] == s


def test_nothing_without_a_dropped_adorno_grupo():
    s = make(5, ())
    s["dropped"] = [d for d in s["dropped"] if d["item"] != "grupo"]
    R.READER = lambda sc, img: (_ for _ in ()).throw(AssertionError("no read"))
    assert R.restore(s, IMG) == (s, [])
    s = make(5, ())
    s["dropped"][0]["why"] = "no-heads"
    assert R.restore(s, IMG) == (s, [])


def test_switch_off():
    s = make(5)
    R.READER = lambda sc, img: fake(sc)
    R.ON = False
    new, ch = R.restore(s, IMG)
    assert new == s and ch == []


def test_partial_adorno_keeps_its_heads():
    # a0 has h5, h6 (both in the Grupos grupo); a1 has h7, h8 but only h7 is in it
    s = make(5, (("a0", ("h5", "h6")), ("a1", ("h7", "h8"))))
    R.READER = lambda sc, img: fake(sc, [f"h{i}" for i in range(8)])
    new, ch = R.restore(s, IMG)
    assert A.check_scene(new) == []
    assert ch[0]["adornos_released"] == ["a0"]
    assert [a["id"] for a in new["adornos"]] == ["a1"]
    by = {h["id"]: h for h in new["heads"]}
    assert by["h7"]["owner"] == "adorno" and by["h7"]["of"] == "a1" and by["h8"]["owner"] == "adorno"
    assert "h7" not in ch[0]["heads"] and ch[0]["heads"] == [f"h{i}" for i in range(7)]
    assert sorted(h for m in new["grupos"][0]["members"] for h in m["heads"]) == sorted(ch[0]["heads"])


def _fig(fid, ids):
    return {"id": fid, "box": [0, 0, 1, 1], "heads": list(ids), "palo": None, "up": True, "ganchos": 0, "gancho": None, "figure": 8, "subgrupo": None, "palo_broken": False, "same_note": False, "pentagrama": 0, "score": 0.7}


def test_unmapped_heads_and_heads_of_another_grupo_are_skipped():
    other = {"id": "g0", "box": [0, 0, 1, 1], "score": 0.9, "pentagramas": [0], "members": [{"palo": [0, 0, 1, 1], "up": True, "tip": None, "heads": ["h9"], "left": 0, "right": 0, "figure": 8, "score": 0.9}], "polys": []}
    s = make(5, (("a0", ("h5", "h6")),), extra=[head("h9", 1000, owner="grupo", of="g0")])
    s["grupos"] = [other]
    assert A.check_scene(s) == []
    pg = fake(s, [f"h{i}" for i in range(7)] + ["h9"])
    far = copy.deepcopy(pg["grupos"][0]["members"][0])
    far["heads"] = [[300.0, 20.0, 330.0, 46.0]]  # no scene head here
    pg["grupos"][0]["members"].append(far)
    R.READER = lambda sc, img: pg
    new, ch = R.restore(s, IMG)
    assert A.check_scene(new) == []
    assert ch[0]["grupo"] == "g1" and ch[0]["heads"] == [f"h{i}" for i in range(7)]
    assert sorted(x["why"] for x in ch[0]["skipped_heads"]) == ["held by g0", "no scene head"]
    assert [h for h in new["heads"] if h["id"] == "h9"][0]["of"] == "g0"


def test_a_figura_inside_the_grupo_is_taken_a_figura_half_outside_is_not():
    # f0 = h9 alone (inside the Grupos grupo): taken; f1 = h10 + h11 with only h10 in the grupo: stays
    s = make(5, (("a0", ("h5", "h6")),), extra=[head("h9", 1000, owner="figura", of="f0"), head("h10", 1100, owner="figura", of="f1"), head("h11", 1100, 200, owner="figura", of="f1")],
             figuras=[_fig("f0", ["h9"]), _fig("f1", ["h10", "h11"])])
    assert A.check_scene(s) == []
    R.READER = lambda sc, img: fake(sc, [f"h{i}" for i in range(7)] + ["h9", "h10"])
    new, ch = R.restore(s, IMG)
    assert A.check_scene(new) == []
    assert ch[0]["figuras_released"] == ["f0"] and "h9" in ch[0]["heads"] and "h10" not in ch[0]["heads"]
    assert [f["id"] for f in new["figuras"]] == ["f1"]
    assert [x["why"] for x in new["dropped"] if x["item"] == "figura"] == ["grupo-restored"]
    assert [x["why"] for x in ch[0]["skipped_heads"]] == ["held by f1"]
    # switch off: nothing of figuras is taken
    R.STEAL_FIGURAS = False
    try:
        new, ch = R.restore(s, IMG)
    finally:
        R.STEAL_FIGURAS = True
    assert ch[0]["figuras_released"] == [] and "h9" not in ch[0]["heads"] and [f["id"] for f in new["figuras"]] == ["f0", "f1"]


def test_no_matching_grupo_changes_nothing():
    s = make(5)
    R.READER = lambda sc, img: fake(sc, box=[85.0, 100.0, 300.0, 280.0])  # IoU far below 0.7
    new, ch = R.restore(s, IMG)
    assert new == s and len(ch) == 1 and ch[0]["grupo"] is None and "failed" in ch[0]
    # the Grupos output has no grupo at all
    R.READER = lambda sc, img: {"grupos": [], "cabezas": []}
    assert R.restore(s, IMG)[0] == s


def test_grupo_with_too_few_heads_is_not_restored():
    s = make(5)
    R.READER = lambda sc, img: fake(sc, ["h0", "h1"])
    new, ch = R.restore(s, IMG)
    assert new == s and ch[0]["grupo"] is None


def test_new_id_is_free_and_second_restore_is_independent():
    s = make(5)
    s["grupos"] = [{"id": "g3", "box": [0, 0, 1, 1], "score": 0.9, "pentagramas": [], "members": [], "polys": []}]
    R.READER = lambda sc, img: fake(sc)
    new, ch = R.restore(s, IMG)
    assert ch[0]["grupo"] == "g4" and [g["id"] for g in new["grupos"]] == ["g3", "g4"]
    assert A.check_scene(new) == []
    # restoring again finds nothing to do (the record is gone)
    assert R.restore(new, IMG)[1] == []


def test_staffs_of_gives_the_five_lines():
    st = R.staffs_of(make(3))
    assert len(st) == 1 and len(st.lines[0]) == 5 and st.lines[0][0] == (0.0, 220.0, 900.0, 220.0)
