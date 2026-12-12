"""The conflicts of the scene (``lab/granular/scene/conflicts.py``, README section 4): who owns a printed mark, the orphans and their ``why``, the heads outside the pentagramas, the audit and the cache (3B.3.1.2). No GPU."""
import copy
import pickle

import numpy as np
import pytest
from test_granular_scene import TOPS, W, _img, _raw, _staffs, hb

from lab.granular.det.figuras import ink as I
from lab.granular.scene import assemble as A
from lab.granular.scene import cache as CA
from lab.granular.scene import conflicts as K

IMG_META = {"kind": "linea", "id": "toy__p0001__l1", "pdf": "toy", "page": 1, "linea": 1, "size": [W, 520], "origin": [0, 0], "zoom": 4.0, "space": 24, "box_pt": [0, 0, 300, 130]}


def build(raw, img=None):
    st = _staffs()
    ic = I.Ink(img if img is not None else _img(st), st)
    return A.build_scene(raw, st, ic, dict(IMG_META), [{"role": "upper"}, {"role": "lower"}], [], [], None, {})


def heads_at(sc, box):
    return [h for h in sc["heads"] if K.centre_in(box, h["box"]) or K.iou(box, h["box"]) > 0.5]


# ------------------------------------------------------------------------------------------------------------------------------ orphans


def test_every_orphan_has_a_why_and_only_orphans():
    sc = build(_raw())
    assert A.check_scene(sc) == []
    orphans = [h for h in sc["heads"] if h["owner"] == "orphan"]
    assert len(orphans) == 2 and all(h["why"] for h in orphans)
    assert {h["why"] for h in orphans} == {"no-unit", "small"}
    assert all(h["why"] is None for h in sc["heads"] if h["owner"] != "orphan")


def test_a_head_a_detector_dropped_is_an_orphan_with_its_reason():
    raw = _raw()
    box = hb(1050, TOPS[0] + 36.0, 18, 16)
    raw["grupos"]["cabezas"].append({"box": box, "score": 0.9})
    raw["adornos"]["dropped"].append({"item": "head", "rule": "chord-neighbour", "box": box, "score": 0.9})
    sc = build(raw)
    h = heads_at(sc, box)[0]
    assert h["owner"] == "orphan" and h["why"] == "chord-neighbour" and h["id"] in sc["orphans"]
    assert not [d for d in sc["dropped"] if d["item"] == "head" and d["box"] == [round(v, 1) for v in box]]


def test_a_head_a_rule_proved_no_note_goes_to_dropped():
    for rule in ("cut-by-edge", "no-ledger-lines"):
        raw = _raw()
        box = hb(1050, TOPS[0] + 36.0, 18, 16)
        raw["grupos"]["cabezas"].append({"box": box, "score": 0.9})
        raw["figuras"]["dropped"].append({"item": "figura", "rule": rule, "box": box, "heads": [box], "score": 0.9})
        sc = build(raw)
        assert not heads_at(sc, box)
        assert any(d["item"] == "head" and d["why"] == rule and d["detector"] == "figuras" for d in sc["dropped"])


def test_an_unsure_head_is_not_an_orphan():
    raw = _raw()
    box = hb(1050, TOPS[0] + 36.0, 18, 16)
    raw["grupos"]["cabezas"].append({"box": box, "score": 0.3})
    assert not heads_at(build(raw), box)


def test_which_reasons_prove_a_head_is_no_note():
    assert all(K.not_a_note(r) for r in ("cut-by-edge", "no-ledger-lines", "no-pentagrama", "small-no-unit", "no-palo"))
    assert not K.not_a_note("chord-neighbour") and not K.not_a_note("something-new")  # an unknown reason leaves the head an orphan: never lost in silence


# ------------------------------------------------------------------------------------------------------------------------------ outside the pentagramas


def _with_footnote(ledgers: bool):
    """a grupo of two heads and a figura 10 staff spaces under the lower staff (a footnote's example), and one head 8 half spaces above the upper staff on ledger lines (or not)"""
    raw = _raw()
    y = TOPS[1] + 96.0 + 24.0 * 10  # 10 spaces under the lower staff's bottom line
    g = {"score": 0.9, "box": [300, y - 60, 400, y + 20], "members": [
        {"palo": [315, y - 50, 319, y], "tip": [317.0, y - 50], "up": True, "heads": [hb(305, y)], "left": 0, "right": 1, "figure": 8, "score": 0.9},
        {"palo": [365, y - 50, 369, y], "tip": [367.0, y - 50], "up": True, "heads": [hb(355, y - 12)], "left": 1, "right": 0, "figure": 8, "score": 0.9}], "polys": []}
    f = {"box": [500, y - 40, 530, y + 20], "heads": [{"box": hb(510, y), "place": -20, "hollow": False}], "palo": [525, y - 40, 529, y], "up": True, "ganchos": 0, "gancho": None, "figure": 4, "subgrupo": "negra", "same_note": False,
         "pentagrama": 1, "shared": False, "palo_broken": False, "beam": None, "score": 0.9}
    raw["grupos"]["grupos"].append(g)
    raw["figuras"]["figuras"].append(f)
    raw["grupos"]["cabezas"] += [{"box": h, "score": 0.95} for m in g["members"] for h in m["heads"]] + [{"box": f["heads"][0]["box"], "score": 0.9}]
    st = _staffs()
    img = _img(st)
    if ledgers:  # ledger lines every 24 px under the lower staff up to the figura's head
        y0 = TOPS[1] + 96.0
        for k in range(1, 11):
            yy = int(y0 + 24 * k)
            img[yy - 1 : yy + 2, 280:560] = 0
    return raw, img, y


def test_heads_far_from_every_pentagrama_with_no_ledger_lines_are_dropped_with_their_units():
    raw, img, y = _with_footnote(False)
    base = build(_raw())
    sc = build(raw, img)
    assert A.check_scene(sc) == []
    assert len(sc["heads"]) == len(base["heads"])  # the three heads of the footnote are not there
    assert len(sc["grupos"]) == len(base["grupos"]) and len(sc["figuras"]) == len(base["figuras"])
    out = [d for d in sc["dropped"] if d["why"] == "outside-pentagramas"]
    assert sum(1 for d in out if d["item"] == "head") == 3
    assert {d["item"] for d in out} >= {"grupo", "figura"}
    assert not [h for h in sc["heads"] if h["box"][1] > TOPS[1] + 96.0 + 24.0 * 6]


def test_the_same_heads_on_ledger_lines_stay():
    raw, img, y = _with_footnote(True)
    sc = build(raw, img)
    assert not [d for d in sc["dropped"] if d["why"] == "outside-pentagramas" and d["item"] == "head"]
    assert len(sc["grupos"]) == 2 and len(sc["figuras"]) == 2


def test_outside_needs_both_the_distance_and_the_absence_of_ledger_lines():
    st = _staffs()
    ic = I.Ink(_img(st), st)
    near = TOPS[0] - 24.0 * 5  # 5 spaces above the upper staff
    far = TOPS[0] - 24.0 * 8
    assert K.staff_distance(ic, 400.0, near)[0] == pytest.approx(5.0, abs=0.01)
    assert not K.outside_pentagramas(ic, 400.0, near, 0)
    assert K.outside_pentagramas(ic, 400.0, far, 0)
    assert not K.outside_pentagramas(ic, 400.0, far, 3)
    assert not K.outside_pentagramas(ic, 400.0, TOPS[0] + 48.0, 0)  # inside a pentagrama


# ------------------------------------------------------------------------------------------------------------------------------ one owner per mark


def test_signs_of_an_armadura_are_no_alteraciones_and_dots_are_no_puntillos():
    sc = build(_raw())
    assert [d["why"] for d in sc["dropped"] if d["detector"] == "scene" and d["item"] == "alteracion"] == ["armadura"] or sc["alteraciones"]
    assert not [a for a in sc["alteraciones"] if K.is_armadura_sign(a["box"], [s["box"] for r in sc["armaduras"] for s in r["signs"]])]
    raw = _raw()
    raw["puntillos"]["puntillos"].append({"box": [800, 38, 810, 47], "of": "nota", "head": hb(790, TOPS[0] + 24.0), "order": 1, "pentagrama": 0, "score": 0.9})  # on the octava's line
    sc = build(raw)
    assert any(d["item"] == "puntillo" and d["why"] == "octava" for d in sc["dropped"])
    raw = _raw()
    raw["silencios"][0]["puntillo"] = [440, TOPS[0] + 50, 452, TOPS[0] + 62]
    raw["puntillos"]["puntillos"].append({"box": [440, TOPS[0] + 50, 452, TOPS[0] + 62], "of": "nota", "head": hb(200, TOPS[0] + 72.0), "order": 1, "pentagrama": 0, "score": 0.9})
    sc = build(raw)
    assert any(d["item"] == "puntillo" and d["why"] == "silencio" for d in sc["dropped"])
    raw = _raw()
    raw["puntillos"]["numeros"].append({"box": [710, 32, 726, 58], "n": 8, "bracket": None, "grupo": None, "pentagrama": 0, "score": 0.9})  # the octava's digit
    sc = build(raw)
    assert any(d["item"] == "numero" and d["why"] == "octava" for d in sc["dropped"])


def test_overlap_and_audit_count_pairs_of_different_detectors():
    assert K.overlap([0, 0, 10, 10], [5, 5, 15, 15], 0.1) and K.overlap([0, 0, 40, 40], [15, 15, 20, 20]) and not K.overlap([0, 0, 10, 10], [30, 30, 40, 40])
    sc = build(_raw())
    sc["alteraciones"][0]["box"] = list(sc["heads"][0]["box"])  # an alteración on top of a head
    pairs = K.pairs_of(sc)
    assert any({p[0], p[2]} == {"alteracion", f"head:{sc['heads'][0]['owner']}"} for p in pairs)
    cnt, ex, own = K.audit([("toy", sc)])
    assert sum(cnt.values()) == len(pairs) and ex and own
    # two heads of different owners count; the two boxes of one octava do not
    assert not any(p[0] == p[2] for p in pairs) or all(p[0].startswith("head") for p in pairs if p[0] == p[2])
    assert not any(p[0].startswith("oct-") and p[2].startswith("oct-") and p[1] == p[3] for p in pairs)


# ------------------------------------------------------------------------------------------------------------------------------ the cache


def test_a_cached_scene_rebuilds_the_same(tmp_path):
    st = _staffs()
    img = _img(st)
    args = {"raw": _raw(), "staffs": st, "image": dict(IMG_META), "staff_meta": [{"role": "upper"}, {"role": "lower"}], "compases": [], "bars": [], "params": {"runs": {}, "thresholds": {}}, "timing": {}, "img": img}
    src = tmp_path / "cache" / "val"
    src.mkdir(parents=True)
    al = {"shift": [0, 0], "size": [W, 520], "ncc": 0.99, "box_pt": [0, 0, 300, 130]}
    (src / "toy__p0001__l1.pkl").write_bytes(pickle.dumps({"args": args, "crops": {"toy__p0001__l1__c1": al}}))
    out = tmp_path / "out"
    r = CA.rebuild("val", out, tmp_path / "cache")
    assert r["lineas"] == 1 and r["crops"] == 1 and r["problems"] == []
    import json

    got = json.loads((out / "lineas-val" / "toy__p0001__l1.json").read_text())
    want = build(copy.deepcopy(args["raw"]))
    assert got["heads"] == want["heads"] and got["dropped"] == want["dropped"] and got["version"] == A.VERSION
    assert (out / "crops-val" / "toy__p0001__l1__c1.json").is_file() and json.loads((out / "index-val.json").read_text())["crops"]["toy__p0001__l1__c1"]["linea"] == "toy__p0001__l1"
    assert [n for n, _ in CA.scenes_from_cache("val", tmp_path / "cache")] == ["toy__p0001__l1"]


def test_the_shared_scenes_are_never_written():
    assert CA.main(["rebuild", "--split", "val", "--out", str(CA.C.ROOT)]) == 2
    assert np.float32(1) == 1  # the module imports without torch


# ------------------------------------------------------------------------------------------------------------------------------ the rules that give a mark to its owner


def test_a_small_loose_head_on_a_sign_of_an_armadura_is_no_note():
    raw = _raw()
    sign = raw["claves"]["armaduras"][0]["signs"][0]["box"]  # [95, 100, 120, 160]
    box = [100.0, 120.0, 118.0, 136.0]
    raw["grupos"]["cabezas"].append({"box": box, "score": 0.9})
    raw["adornos"]["small"] = [{"box": box, "score": 0.9}]
    sc = build(raw)
    assert not heads_at(sc, box) and any(d["item"] == "head" and d["why"] == "armadura" for d in sc["dropped"])
    assert K.head_on_armadura(box, [sign]) and not K.head_on_armadura([300, 300, 320, 316], [sign])


def test_a_dot_inside_an_alteracion_is_a_stroke_of_the_sign():
    assert K.in_alteracion([516, 62, 528, 75], [[513, 62, 531, 128]]) and not K.in_alteracion([540, 90, 552, 102], [[513, 62, 531, 128]])


def test_the_blob_of_a_rest_is_no_small_head():
    sil = [[400.0, 507.0, 423.0, 557.0]]
    assert K.head_in_silencio([405, 511, 423, 527], True, "figura", sil)
    assert not K.head_in_silencio([405, 511, 423, 527], False, "figura", sil)  # a normal head is a note
    assert not K.head_in_silencio([405, 511, 423, 527], True, "grupo", sil)  # a head of a grupo has stems: a note
    assert not K.head_in_silencio([505, 511, 523, 527], True, "figura", sil)


def test_a_stem_serves_the_heads_at_its_edges_over_its_length():
    palo = [200.0, 100.0, 206.0, 200.0]
    assert K.palo_serves([176, 150, 203, 176], palo) is not None  # a head to the left of the stem (down stem)
    assert K.palo_serves([203, 150, 230, 176], palo) is not None  # a second on the other side
    assert K.palo_serves([203, 195, 230, 221], palo) is not None  # the far end of the stem (within half a space)
    assert K.palo_serves([260, 150, 287, 176], palo) is None  # a head of the next note
    assert K.palo_serves([203, 240, 230, 266], palo) is None  # beyond the stem
    assert K.unit_serving([203, 150, 230, 176], [(palo, ("figura", 0, 0)), (None, ("figura", 1, 0))]) == ("figura", 0, 0)


def test_an_orphan_that_a_stem_serves_joins_that_unit_but_a_small_one_does_not():
    for small, joined in ((False, True), (True, False)):
        raw = _raw()
        f = raw["figuras"]["figuras"][0]  # palo [805, 100, 809, 180], head centred (790, TOPS[0] + 24)
        box = hb(824, TOPS[0] + 36.0, 20 if small else 30, 18 if small else 26)  # right of the palo: a second
        if small:
            raw["figuras"]["small"].append({"box": box, "score": 0.8})
        else:
            raw["grupos"]["cabezas"].append({"box": box, "score": 0.9})
        sc = build(raw)
        h = heads_at(sc, box)[0]
        assert (h["owner"] == "figura") == joined and (h["why"] is None) == joined
        fig = [x for x in sc["figuras"] if x["palo"] and abs(x["palo"][0] - 805) < 1][0]
        assert (h["id"] in fig["heads"]) == joined and A.check_scene(sc) == []
        assert (h["id"] in sc["orphans"]) != joined


def test_an_orphan_stacked_on_a_head_of_a_chord_joins_it():
    assert K.unit_touching([100, 130, 130, 156], [([100, 105, 130, 131], ("grupo", 2, 1)), ([300, 105, 330, 131], ("figura", 0, 0))]) == ("grupo", 2, 1)
    assert K.unit_touching([100, 150, 130, 176], [([100, 105, 130, 131], ("grupo", 2, 1))]) is None  # not touching
    assert K.unit_touching([160, 130, 190, 156], [([100, 105, 130, 131], ("grupo", 2, 1))]) is None  # the next note: a whole head's width away


def test_the_rules_can_be_switched_off_one_by_one():
    saved = dict(K.ON)
    try:
        for k in K.ON:
            K.ON[k] = False
        assert K.not_a_note("x")  # orphans off: every dropped head stays dropped, as before 3B.3.1.2
        assert K.not_a_note("small") and not K.outside_pentagramas(*(lambda st: (I.Ink(_img(st), st), 400.0, TOPS[0] - 300.0, 0))(_staffs()))
        assert not K.head_on_armadura([0, 0, 1, 1], [[0, 0, 5, 5]]) and not K.in_alteracion([0, 0, 1, 1], [[0, 0, 5, 5]])
        assert K.unit_touching([0, 0, 30, 26], [([0, 20, 30, 46], 1)]) is None
    finally:
        K.ON.update(saved)
