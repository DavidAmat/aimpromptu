"""Alteraciones detector (``lab/granular/det/alteraciones``): the measure gives 100 % for the truth as prediction and catches mutations (wrong kind, place off by one, shifted box, an armadura's sign
reported, a doble bemol as two); ``--split test`` is refused; the place is computed from the box; the rule checks catch what they are for."""
import json
import numpy as np
import pytest
from lab.granular.det.alteraciones import measure as M, known as K, rules as R

SPLIT = "val"


def _items(kn, tb=None, size=None):
    """the signs of the truth in the contract format (tile coordinates when ``tb``), place and kind as the truth has them"""
    mv = (lambda b: [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]) if tb else (lambda b: list(b))
    inb = (lambda b: (min(b[2], size[0]) - max(b[0], 0)) * (min(b[3], size[1]) - max(b[1], 0)) >= 0.8 * (b[2] - b[0]) * (b[3] - b[1])) if tb else (lambda b: True)
    return [{"box": mv(a["box"]), "kind": a["kind"], "small": a["small"], "parens": a["parens"], "pentagrama": a["pent"], "place": a["place"], "score": 0.9} for a in kn["alt"] if inb(mv(a["box"]))]


def _write(tmp, mutate=None, crops=False):
    d = tmp / ("crops" if crops else "tiles"); d.mkdir(exist_ok=True)
    if crops:
        for cid in K.crops_of(SPLIT):
            if not K.known(cid)["has_truth"]: continue
            al = _items(K.known(cid))
            if mutate: al = mutate(cid, al, K.known(cid))
            (d / f"{cid}.json").write_text(json.dumps({"alteraciones": al, "dropped": [], "arm": []}))
    else:
        for lst in K.alt_samples().values():
            for s in lst:
                if s["split"] != SPLIT: continue
                tb = s["tile_box"]; al = _items(K.known(s["crop"]), tb, (tb[2] - tb[0], tb[3] - tb[1]))
                if mutate: al = mutate(s["id"], al, K.known(s["crop"]))
                (d / f"{s['id']}.json").write_text(json.dumps({"alteraciones": al, "dropped": [], "arm": []}))
    return d


def _measure(tmp, mutate=None, crops=False):
    d = _write(tmp, mutate, crops); errs, unk, drp = [], [], []
    m = M.measure(d, SPLIT, 0.4, errs, unk, drp, crops, (), check_rules=False)
    return M.summarise(m), errs, unk, m


@pytest.mark.parametrize("crops", [False, True])
def test_truth_is_perfect(tmp_path, crops):
    S, errs, unk, m = _measure(tmp_path, crops=crops)
    assert m["missing"] == 0 and unk == [] and errs == []
    for k in ("sostenido", "bemol", "becuadro", "doble-sostenido"):
        assert S[k]["truth"] >= 10 and S[k]["recall"] == 1.0 and S[k]["precision"] == 1.0 and S[k]["median_iou"] == 1.0, k
    assert S["_all"]["place_right_of_found"] == 1.0 and S["_all"]["truth"] >= (100 if not crops else 400)


def test_test_split_is_refused(tmp_path):
    assert M.main(["--pred", str(tmp_path), "--split", "test"]) == 2


def test_wrong_kind_is_caught(tmp_path):
    flip = {"sostenido": "bemol", "bemol": "becuadro", "becuadro": "sostenido", "doble-sostenido": "sostenido", "doble-bemol": "bemol"}
    S, errs, _, _ = _measure(tmp_path, lambda i, al, kn: [{**a, "kind": flip[a["kind"]]} for a in al])
    assert S["_all"]["recall"] == 0.0 and any(e["kind"] == "wrong-kind" for e in errs)


def test_place_off_by_one_is_caught(tmp_path):
    S, errs, _, _ = _measure(tmp_path, lambda i, al, kn: [{**a, "place": a["place"] + 1} for a in al])
    assert S["_all"]["recall"] == 0.0 and S["_all"]["wrong_place"] == S["_all"]["truth"] and any(e["kind"] == "wrong-place" for e in errs)


def test_shifted_box_is_caught(tmp_path):
    def shift(i, al, kn):
        return [{**a, "box": [a["box"][0] + 0.5 * (a["box"][2] - a["box"][0]), a["box"][1], a["box"][2] + 0.5 * (a["box"][2] - a["box"][0]), a["box"][3]]} for a in al]
    S, errs, _, _ = _measure(tmp_path, shift)
    assert S["_all"]["recall"] < 0.1 and any(e["kind"] in ("box", "extra", "on-head", "missed:box", "unknown") or e["kind"].startswith("missed") for e in errs)


def test_armadura_sign_reported_is_an_error(tmp_path):
    def add_arm(i, al, kn):
        extra = [{"box": list(s["box"]) if True else None, "kind": s["kind"] if s["kind"] != "becuadro" else "becuadro", "small": False, "parens": False, "pentagrama": 0, "place": 0, "score": 0.9}
                 for k in kn["keys"] for s in k["signs"]]
        if not extra: return al
        tb = None
        return al + extra
    S, errs, _, _ = _measure(tmp_path, add_arm, crops=True)
    assert any(e["kind"] == "on-armadura" for e in errs) and S["_all"]["precision"] < 1.0


def test_doble_bemol_as_two_is_caught(tmp_path):
    def split2(i, al, kn):
        out = []
        for a in al:
            if a["kind"] == "doble-bemol":
                x0, y0, x1, y1 = a["box"]; xm = (x0 + x1) / 2
                out += [{**a, "kind": "bemol", "box": [x0, y0, xm, y1]}, {**a, "kind": "bemol", "box": [xm, y0, x1, y1]}]
            else: out.append(a)
        return out
    S, errs, _, _ = _measure(tmp_path, split2, crops=True)
    assert S["doble-bemol"]["recall"] == 0.0 and S["bemol"]["pred_errors"] >= 2


def test_place_from_the_box_is_the_truth_place():
    """the place computed by code from the box, the kind and the staff lines gives the truth's place for nearly all of the truth boxes (``rules.ANCHOR`` was measured on them)"""
    from lab.granular import tiles as T
    ok = n = 0
    for cid in K.crops_of(SPLIT):
        o, _ = T.load_ocr(cid)
        if not o: continue
        st = R.staffs_from_ocr(o, o["W"])
        for a in K.known(cid)["alt"]:
            if a["pent"] is None or a["place"] is None: continue
            n += 1; ok += R.place_of(a["box"], a["kind"], st, a["pent"])[1] == a["place"]
    assert n > 400 and ok / n > 0.93


def _staff(sp=24.0, top=100.0, W=400):
    cols = np.stack([np.full(W, top + k * sp, np.float32) for k in range(5)]); return [R.Staff(cols, "treble", "U")]


def test_rule_checks_catch_what_they_are_for():
    st = _staff(); H, W = 300, 400; img = np.full((H, W), 255, np.uint8); img[130:200, 100:120] = 0; img[150:180, 150:170] = 0   # a black bar the size of a becuadro and a small one
    nl = img < 128
    good = {"box": [100.0, 130.0, 120.0, 200.0], "kind": "becuadro", "pentagrama": 0, "place": R.place_of([100, 130, 120, 200], "becuadro", st)[1], "score": 0.9}
    assert R.check_pred({"alteraciones": [good]}, img, st, nl) == []
    bad = lambda **kw: R.check_pred({"alteraciones": [{**good, **kw}]}, img, st, nl)
    assert {v["rule"] for v in bad(box=[100.0, 130.0, 150.0, 200.0])} >= {"not-tight"}                  # white border: not tight
    assert {v["rule"] for v in bad(box=[100.0, 130.0, 106.0, 200.0])} >= {"size"}                       # the box cuts the sign: too narrow for any sign
    assert {v["rule"] for v in bad(place=good["place"] + 1)} == {"place"}                                # a place that the box does not give
    assert {v["rule"] for v in bad(box=[-5.0, 130.0, 120.0, 200.0])} >= {"out-of-image"}
    assert {v["rule"] for v in bad(box=[300.0, 130.0, 320.0, 200.0])} >= {"empty"}
    assert {v["rule"] for v in R.check_pred({"alteraciones": [good]}, img, st, nl, arm=[{"box": [95.0, 125.0, 125.0, 205.0]}])} == {"on-armadura"}
    assert {v["rule"] for v in R.check_pred({"alteraciones": [good, {**good, "box": [101.0, 131.0, 121.0, 199.0]}]}, img, st, nl)} >= {"duplicate"}
    two = R.check_pred({"alteraciones": [{**good, "box": [90.0, 120.0, 190.0, 210.0], "kind": "sostenido"}, {**good, "box": [150.0, 150.0, 170.0, 180.0]}]}, img, st, nl)
    assert "two-signs" in {v["rule"] for v in two} and "size" in {v["rule"] for v in two}


def test_two_bemoles_pressed_are_one_doble_bemol():
    from lab.granular.det.alteraciones import predict as P
    a = {"box": [100.0, 100.0, 122.0, 170.0], "cls": 1, "score": 0.9}; b = {"box": [120.0, 101.0, 142.0, 171.0], "cls": 1, "score": 0.8}
    out = P.merge_bemoles([a, b]); assert len(out) == 1 and out[0]["cls"] == 4 and out[0]["box"][2] - out[0]["box"][0] == 42
    c = {"box": [100.0, 40.0, 122.0, 110.0], "cls": 1, "score": 0.8}   # two flats of two notes of an acorde (other heights): two items
    assert len(P.merge_bemoles([a, c])) == 2


def test_detector_output_obeys_the_rules_on_val_tiles():
    """the weights of the final run on a few val tiles: the output has the contract's fields and no violation of ``rules.check_pred`` (the armaduras of the Claves detector are checked too)"""
    import cv2
    from pathlib import Path
    from lab.granular import tiles as T
    from lab.granular.det.alteraciones import predict as P
    run = "r2"
    if not (P.WEIGHTS / run / "weights.pt").is_file(): pytest.skip("no weights")
    det = P.Detector(run, "cpu"); n = 0
    for lst in K.alt_samples().values():
        for s in lst:
            if s["split"] != SPLIT or n >= 6: continue
            img = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE); st = R.staffs_for_tile(s["crop"], s["tile_box"], img.shape[1]); out = det.detect(img, st)
            assert set(out) >= {"alteraciones", "dropped", "arm"}
            for a in out["alteraciones"]:
                assert set(a) >= {"box", "kind", "small", "parens", "pentagrama", "place", "score"} and a["kind"] in R.KINDS
            assert R.check_pred({"alteraciones": out["alteraciones"]}, img, st, None, out["arm"]) == []
            n += 1
    assert n == 6
