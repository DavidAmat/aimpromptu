"""Notas de adorno detector (``lab/granular/det/adornos``): the measure gives 100 % for the truth as prediction and catches mutations; the rules."""
import copy
import json
import numpy as np
import pytest
from lab.granular.det.adornos import measure as M, known as K

SPLIT = "val"


def _tiles(tmp, mutate=None):
    d = tmp / "t"; d.mkdir(exist_ok=True)
    for s in K.tile_samples(SPLIT):
        p = K.truth_pred_tile(s)
        if mutate: p = mutate(s, p)
        (d / f"{s['id']}.json").write_text(json.dumps(p))
    r = M.measure_tiles(d, SPLIT, 0.0); return M.summarise_tiles(r), r


def _crops(tmp, mutate=None):
    d = tmp / "c"; d.mkdir(exist_ok=True); crops = [c for c in K.crops_of(SPLIT) if K.scene(c) is not None]
    for cid in crops:
        p = K.truth_pred(K.scene(cid))
        if mutate: p = mutate(cid, p)
        (d / f"{cid}.json").write_text(json.dumps(p))
    r = M.measure_crops(d, crops, 0.0); return M.summarise_crops(r), r


def test_truth_is_perfect_on_tiles(tmp_path):
    S, r = _tiles(tmp_path)
    assert r["missing"] == 0 and r["errors"] == [] and S["all"]["right"] == S["all"]["truth"] == 22 and S["all"]["precision"] == 1.0
    for k in M.SUBS: assert S[k]["recall"] == 1.0
    assert S["all"]["parts"]["slash"][0] == S["all"]["parts"]["slash"][1] and S["all"]["parts"]["alteraciones"][0] == S["all"]["parts"]["alteraciones"][1]


def test_truth_is_perfect_on_crops(tmp_path):
    S, r = _crops(tmp_path)
    assert r["missing"] == 0
    miss = [x for x in r["truth"] if x["kind"] != "right"]   # the truth adornos with a head the OCR did not find have no box: not in the prediction
    n_nobox = sum(1 for cid in K.crops_of(SPLIT) if K.scene(cid) for a in K.adornos(K.scene(cid)) if any(h["box"] is None for h in a["heads"]))
    assert len(miss) == n_nobox and all(x["kind"] == "not-found" for x in miss)
    assert S["all"]["precision"] == 1.0 and r["pred"] and all(x["kind"] == "right" for x in r["pred"])
    assert S["all"]["found"] == S["all"]["right"] and S["all"]["slash_ok"] == S["all"]["found"] and S["all"]["alts_ok"] == S["all"]["found"]


def _key(p, pred):
    return next(i for i, a in enumerate(p["adornos"]) if pred(a))


def test_tile_mutations(tmp_path):
    seen = {}

    def mut(s, p):
        p = copy.deepcopy(p); hit = [i for i, a in enumerate(p["adornos"]) if a["kind"] == ("grupo" if s["subgrupo"] == "grupos" else "figura")]
        if not hit: return p
        a = p["adornos"][hit[0]]
        if s["subgrupo"] == "figuras" and "drop" not in seen: seen["drop"] = s["id"]; p["adornos"].pop(hit[0])
        elif s["subgrupo"] == "figuras" and "fig" not in seen: seen["fig"] = s["id"]; a["members"][0]["figure"] = 4 if a["members"][0]["figure"] != 4 else 8
        elif s["subgrupo"] == "figuras" and "place" not in seen: seen["place"] = s["id"]; a["members"][0]["heads"][0]["place"] += 1
        elif s["subgrupo"] == "grupos" and "kind" not in seen: seen["kind"] = s["id"]; a["kind"] = "figura"
        elif s["subgrupo"] == "grupos" and "members" not in seen: seen["members"] = s["id"]; a["members"] = [{**a["members"][0], "heads": [h for m in a["members"] for h in m["heads"]]}]
        elif s["subgrupo"] == "grupos" and "miss" not in seen: seen["miss"] = s["id"]; a["members"][-1]["heads"] = []; a["members"] = a["members"][:-1]
        return p
    S, r = _tiles(tmp_path, mut)
    kinds = {e["id"]: e["kind"] for e in r["errors"] if not e["kind"].startswith("pred:")}
    assert kinds[seen["drop"]] == "not-found" and kinds[seen["fig"]] == "figure" and kinds[seen["place"]] in ("heads-wrong", "not-found", "heads-missing")
    assert kinds[seen["kind"]] == "kind" and kinds[seen["members"]] == "members" and kinds[seen["miss"]] == "heads-missing"
    assert S["all"]["right"] == S["all"]["truth"] - len(kinds)


def test_normal_note_is_the_worst_error_and_sm_is_neutral(tmp_path):
    ex = {}

    def mut(cid, p):
        p = copy.deepcopy(p); sc = K.scene(cid)
        if "dup" not in ex and p["adornos"]:
            ex["dup"] = cid; p["adornos"].append(copy.deepcopy(p["adornos"][0]))
        if "normal" not in ex:
            u = next((u for u in sc["units"] if u["kind"] == "figura" and all(h["box"] for h in u["heads"])), None)
            if u:
                ex["normal"] = cid; p["adornos"].append({"box": u["box"], "kind": "figura", "slash": False, "polys": [], "alteraciones": [], "pentagrama": 0, "in_time": False, "score": 0.9,
                                                       "members": [{"heads": [{"box": h["box"], "place": h["place"]} for h in u["heads"]], "palo": None, "up": None, "ganchos": 0, "figure": u["figure"]}]})
        if "sm" not in ex:
            u = next((u for u in sc["units"] if u["kind"] == "small" and all(h["box"] for h in u["heads"])), None)
            if u:
                ex["sm"] = cid; p["adornos"].append({"box": u["box"], "kind": "figura", "slash": False, "polys": [], "alteraciones": [], "pentagrama": 0, "in_time": False, "score": 0.9,
                                                   "members": [{"heads": [{"box": h["box"], "place": h["place"]} for h in u["heads"]], "palo": None, "up": None, "ganchos": 0, "figure": u["figure"]}]})
        return p
    S, r = _crops(tmp_path, mut)
    bad = [x for x in r["pred"] if x["kind"] != "right"]
    assert any(x["kind"] == "normal-note" and x["crop"] == ex["normal"] for x in bad) and any(x["kind"] == "sm" and x["crop"] == ex["sm"] for x in bad)
    assert any(x["kind"] == "duplicate" and x["crop"] == ex["dup"] for x in bad)
    assert S["all"]["neutral"].get("sm") == 1 and S["all"]["pred_errors"].get("normal-note") == 1 and S["all"]["pred_errors"].get("duplicate") == 1 and "sm" not in S["all"]["pred_errors"]


def test_in_time_is_neutral_and_slash_alteracion_reported(tmp_path):
    def mut(cid, p):
        p = copy.deepcopy(p)
        for a in p["adornos"]:
            a["slash"] = not a["slash"]; a["alteraciones"] = a["alteraciones"][:-1] if a["alteraciones"] else [{"box": None, "kind": "sostenido", "place": 3}]
        return p
    S, r = _crops(tmp_path, mut)
    assert S["all"]["right"] == S["all"]["found"] and S["all"]["slash_ok"] == 0 and S["all"]["alts_ok"] == 0

    def mut2(cid, p):
        p = copy.deepcopy(p)
        for a in p["adornos"]: a["in_time"] = True
        return p
    S2, _ = _crops(tmp_path, mut2)
    assert S2["all"]["pred"] == 0 and S2["all"]["neutral"]["in-time"] > 0


def test_measure_refuses_test():
    assert M.main(["--pred", "/nonexistent", "--mode", "tiles", "--split", "test"]) == 2


# ------------------------------------------------------------------------------------------------ the detector's pieces
import cv2
from pathlib import Path
from lab.granular.det.adornos import alts as AL, sizes as SZ, rules as RU, common as C, predict as P
from lab.granular.det.figuras import ink as I
from lab.granular.det.claves import rules as CR


def _staff_image():
    img = np.full((260, 400), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, 100 + 24 * k), (399, 100 + 24 * k), 0, 3)
    cv2.ellipse(img, (100, 148), (11, 9), -20, 0, 360, 0, -1); cv2.line(img, (109, 148), (109, 80), 0, 3)
    return img


def test_alteraciones_belong_to_the_nearest_head():
    head = {"box": [90, 140, 112, 157], "place": 3}; ad = [{"members": [{"heads": [head]}]}]
    sign = lambda x0, pl: {"box": [x0, 130, x0 + 12, 165], "kind": "sostenido", "place": pl}
    assert len(AL.assign(copy.deepcopy(ad), [sign(75, 3)], [head["box"]])[0]["alteraciones"]) == 1
    assert AL.assign(copy.deepcopy(ad), [sign(30, 3)], [head["box"]])[0]["alteraciones"] == []   # too far
    assert AL.assign(copy.deepcopy(ad), [sign(75, 7)], [head["box"]])[0]["alteraciones"] == []   # another height
    normal = [78, 140, 100, 157]; r = AL.assign(copy.deepcopy(ad), [{"box": [55, 130, 67, 165], "kind": "bemol", "place": 3}], [head["box"], normal])
    assert r[0]["alteraciones"] == []


def test_size_is_measured_on_a_staff_of_24_px():
    heads = [{"score": 0.9, "w24": 30.0, "h24": 26.0} for _ in range(10)]
    assert SZ.reference(heads)["all"] == 30.0
    few = SZ.reference([{"score": 0.9, "w24": 18.0, "h24": 16.0}] * 3)   # too few heads to know: the usual size
    assert few["all"] == 28.5 and few["h"] == 25.0


def test_rules_flag_an_empty_head_and_an_other_note_in_the_box():
    img = _staff_image(); st = CR.find_staffs(img); ic = I.Ink(img, st)
    good = {"kind": "figura", "pentagrama": 0, "box": [89, 80, 112, 158], "members": [{"heads": [{"box": [89, 139, 112, 158], "place": 3}], "palo": None, "up": True, "gancho": None}]}
    assert "empty" not in RU.check(good, ic)
    empty = copy.deepcopy(good); empty["members"][0]["heads"][0]["box"] = [250, 139, 273, 158]
    assert "empty" in RU.check(empty, ic)
    assert "other-note-in-box" in RU.check(good, ic, None, [[92, 120, 108, 130]])


def test_rules_cut_the_poly_no_palo_touches():
    img = _staff_image(); st = CR.find_staffs(img); ic = I.Ink(img, st)
    a = {"kind": "grupo", "pentagrama": 0, "box": [80, 70, 160, 160], "members": [{"heads": [{"box": [89, 139, 112, 158], "place": 3}], "palo": [107, 80, 111, 148], "up": True},
                                                                                     {"heads": [{"box": [139, 139, 162, 158], "place": 3}], "palo": [157, 80, 161, 148], "up": True}],
         "polys": [{"level": 1, "stub": False, "points": [[107, 80], [161, 80], [161, 86], [107, 86]]}, {"level": 2, "stub": False, "points": [[107, 200], [161, 200], [161, 206], [107, 206]]}]}
    cut = RU.fix_polys(a, ic, None)
    assert len(cut) == 1 and len(a["polys"]) == 1 and a["polys"][0]["level"] == 1


@pytest.mark.skipif(not (Path(C.WEIGHTS / "a1" / "weights.pt").is_file()), reason="no weights")
def test_detector_on_a_val_crop_cpu():
    from lab.granular.det.adornos import cache_g as CG
    cid = "chopin__archive__etudes__p0129__l2__c6"; im, st, gst = C.inputs_of_crop(cid)
    G0 = json.loads((CG.cache_dir("g234", 1.0) / f"{cid}.json").read_text()); G1 = json.loads((CG.cache_dir("g234", C.SCALE) / f"{cid}.json").read_text())
    det = P.Detector(device="cpu", alt_run=None); d = det.detect(im, st, G0, G1, gst, [])
    assert {"adornos", "grupos_de_adorno", "small", "dropped", "violations"} <= set(d)
    assert len(d["adornos"]) == 1 and d["adornos"][0]["kind"] == "figura" and d["adornos"][0]["members"][0]["figure"] == 8 and d["adornos"][0]["slash"] is True
    assert d["adornos"][0]["members"][0]["heads"][0]["place"] == 5


def test_after_rules_join_drop_and_cue():
    """a grace chord read in pieces is one; a small head with no palo is dropped; a small negra keeps the time"""
    import numpy as np
    from lab.granular.det.adornos import after as AF
    u = lambda heads, palo, fig, slash, score=0.9, ratio=0.6: {"kind": "figura", "src": "fs", "score": score, "ratio": ratio, "slash": slash, "flags": [], "pent": 0, "polys": [], "members": [
        {"heads": [{"box": [x - 9, y - 8, x + 9, y + 8], "place": 0} for x, y in heads], "palo": palo, "up": True, "ganchos": {8: 1}.get(fig, 0), "figure": fig}]}
    dropped = []; units = AF.join_chords([u([(100, 100)], [108, 40, 110, 100], 8, True), u([(101, 150)], None, 4, None, 0.6), u([(300, 100)], None, 4, None, 0.5), u([(400, 100)], [408, 40, 410, 100], 4, False)], [], lambda b: 0, dropped)
    assert len(units) == 3 and len(units[0]["members"][0]["heads"]) == 2
    units = AF.no_palo(units, dropped); assert [d["rule"] for d in dropped] == ["no-palo"]
    AF.cues(units, np.full((300, 500), 255, np.uint8)); assert [v["cue"] for v in units] == [False, True]
