"""Claves and Armadura detector (``lab/granular/det/claves``): the measure gives 100 % for the truth as prediction and catches mutations; the rule checks catch what they are for;
the grouping of signs into armaduras obeys the standard places."""
import json
import cv2
import numpy as np
import pytest
from lab.granular.det.claves import measure as M, known as K, rules as R, predict as P

SPLIT = "val"


def _items_of(kn, tb=None, size=None):
    """claves / armaduras in the contract format from what is known (tile coordinates when ``tb``)"""
    mv = (lambda b: [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]) if tb else (lambda b: list(b))
    inb = (lambda b: 0 <= (b[0] + b[2]) / 2 < size[0] and 0 <= (b[1] + b[3]) / 2 < size[1]) if tb else (lambda b: True)
    cl = [{"box": mv(c["box"]), "kind": c["kind"], "small": False, "pentagrama": None, "score": 0.9} for c in kn["clefs"] if inb(mv(c["box"]))]
    ar = [{"box": mv(k["box"]), "kind": k["kind"], "count": k["count"], "pentagrama": None, "score": 0.9, "signs": [{"box": mv(s["box"]), "kind": s["kind"], "score": 0.9} for s in k["signs"]]}
          for k in kn["keys"] if inb(mv(k["box"]))]
    return cl, ar


def _write(tmp, mutate=None, crops=False):
    d = tmp / ("crops" if crops else "tiles"); d.mkdir(exist_ok=True)
    if crops:
        for cid in K.crops_of(SPLIT):
            cl, ar = _items_of(K.known(cid))
            if mutate: cl, ar = mutate(cid, cl, ar, K.known(cid))
            (d / f"{cid}.json").write_text(json.dumps({"claves": cl, "armaduras": ar, "dropped": []}))
    else:
        for lst in K.samples_by_crop().values():
            for s in lst:
                if s["split"] != SPLIT or s["categoria"] not in ("claves", "armadura"): continue
                tb = s["tile_box"]; cl, ar = _items_of(K.known(s["crop"]), tb, (tb[2] - tb[0], tb[3] - tb[1]))
                if mutate: cl, ar = mutate(s["id"], cl, ar, K.known(s["crop"]))
                (d / f"{s['id']}.json").write_text(json.dumps({"claves": cl, "armaduras": ar, "dropped": []}))
    return d


def _measure(tmp, mutate=None, crops=False):
    d = _write(tmp, mutate, crops); out = tmp / "out"
    errs, unk = [], []
    acc, rg, viol, dropped, missing, n, ss = M.measure(d, SPLIT, 0.4, errs, unk, crops, False, (), check_rules=False)
    return M.summarise(acc, rg, ss), errs, unk, missing


@pytest.mark.parametrize("crops", [False, True])
def test_truth_is_perfect(tmp_path, crops):
    S, errs, unk, missing = _measure(tmp_path, crops=crops)
    assert missing == 0 and errs == [] and unk == []
    for k in ("clave-de-sol", "clave-de-fa", "sostenidos", "bemoles"):
        assert S[k]["truth"] >= 28 and S[k]["recall"] == 1.0 and S[k]["precision"] == 1.0 and S[k]["median_iou"] == 1.0, k
    assert sum(v["truth"] for v in S["_signs"].values()) > 100 and all(v["found"] == v["truth"] and v["pred_right"] == v["pred"] for v in S["_signs"].values())


def test_test_split_is_refused(tmp_path):
    assert M.main(["--pred", str(tmp_path), "--split", "test"]) == 2


def test_wrong_kind_is_caught(tmp_path):
    flip = {"clave-de-sol": "clave-de-fa", "clave-de-fa": "clave-de-sol"}
    S, errs, _, _ = _measure(tmp_path, lambda i, cl, ar, kn: ([{**c, "kind": flip[c["kind"]]} for c in cl], ar))
    assert S["clave-de-sol"]["recall"] == 0 and S["clave-de-fa"]["recall"] == 0 and any(e["kind"] == "wrong-kind" for e in errs)


def test_wrong_count_is_caught(tmp_path):
    def drop_sign(i, cl, ar, kn):
        out = []
        for a in ar:
            if len(a["signs"]) > 1: a = {**a, "signs": a["signs"][:-1], "count": a["count"] - 1}
            out.append(a)
        return cl, out
    S, errs, _, _ = _measure(tmp_path, drop_sign)
    assert S["sostenidos"]["recall"] < 0.3 and S["bemoles"]["recall"] < 0.3 and any(e["kind"] in ("wrong-count", "missed:wrong-count") for e in errs)


def test_wrong_sign_kind_is_caught(tmp_path):
    def flip_sign(i, cl, ar, kn):
        return cl, [{**a, "signs": [{**s, "kind": "bemol" if s["kind"] == "sostenido" else "sostenido"} for s in a["signs"]]} for a in ar]
    S, errs, _, _ = _measure(tmp_path, flip_sign)
    assert S["sostenidos"]["recall"] == 0.0 and S["bemoles"]["recall"] == 0.0 and S["sostenidos"]["signs_off"] > 0


def test_shifted_box_is_caught(tmp_path):
    def sh(i, cl, ar, kn):
        mv = lambda b: [b[0] + 0.6 * (b[2] - b[0]), b[1], b[2] + 0.6 * (b[2] - b[0]), b[3]]
        return [{**c, "box": mv(c["box"])} for c in cl], [{**a, "box": mv(a["box"]), "signs": [{**s, "box": mv(s["box"])} for s in a["signs"]]} for a in ar]
    S, errs, _, _ = _measure(tmp_path, sh)
    assert S["clave-de-sol"]["recall"] == 0 and S["bemoles"]["recall"] == 0 and any(e["kind"] == "box" or e["kind"].startswith("missed") for e in errs)


def test_missing_prediction_is_missed(tmp_path):
    S, errs, _, _ = _measure(tmp_path, lambda i, cl, ar, kn: ([], []))
    assert S["clave-de-sol"]["recall"] == 0 and S["sostenidos"]["recall"] == 0 and sum(1 for e in errs if e["kind"].startswith("missed")) > 100


def test_armadura_sign_on_an_alteracion_is_the_error_that_matters(tmp_path):
    """an armadura predicted on the alteracion of a note, and a clave on one, are errors ``on-alteracion``, never unknown"""
    def on_alt(i, cl, ar, kn):
        # tiles: the known alteraciones of the crop are in crop pixels; only whole crops are checked here
        extra = [{"box": a["box"], "kind": "sostenidos", "count": 1, "pentagrama": None, "score": 0.9, "signs": [{"box": a["box"], "kind": "sostenido", "score": 0.9}]} for a in kn["alt"][:2]]
        return cl, ar + extra
    S, errs, unk, _ = _measure(tmp_path, on_alt, crops=True)
    assert sum(1 for e in errs if e["kind"] == "on-alteracion") > 10 and unk == []
    assert S["sostenidos"]["precision"] < 0.9


def test_unknown_is_apart(tmp_path):
    def extra(i, cl, ar, kn):
        return cl + [{"box": [5, 5, 60, 90], "kind": "clave-de-sol", "small": False, "pentagrama": None, "score": 0.9}], ar
    S, errs, unk, _ = _measure(tmp_path, extra, crops=True)
    assert len(unk) > 50 and S["clave-de-sol"]["pred_errors"] < len(unk) and S["clave-de-sol"]["precision_strict"] < S["clave-de-sol"]["precision"]


# ------------------------------------------------------------------------------------------------ the rule checks
def _staff_img(W=600, H=300, top=100):
    img = np.full((H, W), 255, np.uint8)
    for k in range(5): cv2.line(img, (0, top + 24 * k), (W - 1, top + 24 * k), 0, 3)
    return img


def _staffs(W=600, tops=(100,)):
    return [R.Staff(np.stack([np.full(W, t + 24.0 * k, np.float32) for k in range(5)]), "treble") for t in tops]


def test_rules_empty_and_white_border():
    img = _staff_img(); st = _staffs()
    cv2.rectangle(img, (100, 90), (122, 160), 0, -1)       # a solid sign-like block
    ok = {"claves": [], "armaduras": [{"box": [100, 90, 123, 161], "kind": "sostenidos", "count": 1, "pentagrama": 0, "score": 0.9, "signs": [{"box": [100, 90, 123, 161], "kind": "sostenido", "score": 0.9}]}]}
    assert not [v for v in R.check_pred(ok, img, st) if v["rule"] in ("empty", "white-border")]
    empty = {"claves": [{"box": [300, 150, 340, 230], "kind": "clave-de-sol", "small": False, "pentagrama": 0, "score": 0.9}], "armaduras": []}
    assert any(v["rule"] == "empty" for v in R.check_pred(empty, img, st))
    loose = {"claves": [{"box": [90, 70, 150, 190], "kind": "clave-de-sol", "small": False, "pentagrama": 0, "score": 0.9}], "armaduras": []}
    assert any(v["rule"] == "white-border" for v in R.check_pred(loose, img, st))


def test_rules_box_in_one_pentagrama():
    img = _staff_img(H=420); st = _staffs(tops=(100, 260))
    for k in range(5): cv2.line(img, (0, 260 + 24 * k), (599, 260 + 24 * k), 0, 3)
    cv2.rectangle(img, (200, 120), (240, 330), 0, -1)       # a block that crosses from the first staff into the second
    bad = {"claves": [{"box": [200, 120, 241, 331], "kind": "clave-de-fa", "small": False, "pentagrama": 0, "score": 0.9}], "armaduras": []}
    assert any(v["rule"] in ("leaves-pentagrama", "pentagrama-mismatch") for v in R.check_pred(bad, img, st))


def _sign(x, p, kind="sostenido", h=60, w=20, top=100):
    cy = top + p * 12.0
    return {"box": [x, cy - h / 2, x + w, cy + h / 2], "kind": kind, "score": 0.9}


def _arm(signs, kind="sostenidos"):
    return {"box": [min(s["box"][0] for s in signs), min(s["box"][1] for s in signs), max(s["box"][2] for s in signs), max(s["box"][3] for s in signs)], "kind": kind, "count": len(signs), "pentagrama": 0,
            "score": 0.9, "signs": signs}


def _img_with(signs):
    img = _staff_img()
    for s in signs: cv2.rectangle(img, (int(s["box"][0]), int(s["box"][1])), (int(s["box"][2]) - 1, int(s["box"][3]) - 1), 0, -1)
    return img


def test_rules_signs_in_order_at_plausible_heights():
    st = _staffs(); good = [_sign(100 + 22 * n, p) for n, p in enumerate(POS_SHARP)]
    assert R.check_pred({"claves": [], "armaduras": [_arm(good)]}, _img_with(good), st) == []
    wrong_h = [_sign(100, 0), _sign(122, 8)]     # the second sharp should stand at p = 3
    assert any(v["rule"] == "implausible-heights" for v in R.check_pred({"claves": [], "armaduras": [_arm(wrong_h)]}, _img_with(wrong_h), st))
    swapped = [good[1], good[0]]
    assert any(v["rule"] in ("signs-out-of-order", "implausible-heights") for v in R.check_pred({"claves": [], "armaduras": [_arm(swapped)]}, _img_with(swapped), st))
    mixed = [_sign(100, 0), _sign(122, 1, "bemol")]
    assert any(v["rule"] == "mixed-or-misordered-kinds" for v in R.check_pred({"claves": [], "armaduras": [_arm(mixed)]}, _img_with(mixed), st))


POS_SHARP = R.POS[("treble", "sostenido")][:4]


def test_grouping_ends_the_armadura_where_the_standard_places_end():
    """one sharp key and a note's own alteracion right after it at another height: the alteracion is not part of the armadura"""
    st = _staffs(); items = []
    for n, p in enumerate((0, 3, 5)):    # F# C# then a sharp at p = 5 (should be -1): the third stands off
        s = _sign(100 + 22 * n, p); items.append({"box": s["box"], "cls": 2, "score": 0.95, "probs": []})
    img = _img_with([{"box": i["box"]} for i in items])
    out = P.build(items, img, st, anchor=False)
    assert len(out["armaduras"]) == 1 and out["armaduras"][0]["count"] == 2 and any(d["rule"] == "implausible-heights" for d in out["dropped"])
    far = [{"box": _sign(100, 0)["box"], "cls": 2, "score": 0.9, "probs": []}, {"box": _sign(200, 0)["box"], "cls": 2, "score": 0.9, "probs": []}]   # 78 px apart: two armaduras
    out = P.build(far, _img_with(far), st, anchor=False)
    assert [a["count"] for a in out["armaduras"]] == [1, 1]


def test_cambio_with_becuadros_and_naturals_alone():
    st = _staffs(); nat = [_sign(100 + 22 * n, p, "becuadro") for n, p in enumerate(R.POS[("treble", "bemol")][:3])]
    items = [{"box": s["box"], "cls": 4, "score": 0.9, "probs": []} for s in nat]
    out = P.build(items, _img_with(nat), st, anchor=False)
    assert len(out["armaduras"]) == 1 and out["armaduras"][0]["kind"] == "cambio-con-becuadros" and out["armaduras"][0]["count"] == 3
    new = [_sign(172 + 22 * n, p) for n, p in enumerate(POS_SHARP[:2])]
    items += [{"box": s["box"], "cls": 2, "score": 0.9, "probs": []} for s in new]
    out = P.build(items, _img_with(nat + new), st, anchor=False)
    assert len(out["armaduras"]) == 1 and out["armaduras"][0]["count"] == 5 and [s["kind"] for s in out["armaduras"][0]["signs"]] == ["becuadro"] * 3 + ["sostenido"] * 2


def test_staff_finder_on_a_synthetic_staff():
    img = _staff_img(W=800, H=300); st = R.find_staffs(img)
    assert len(st) == 1 and abs(st[0].top(400) - 100) < 2 and abs(st[0].sp(400) - 24) < 1


def test_a_lone_alteracion_is_not_an_armadura_unless_a_clave_or_a_bar_stands_before_it():
    """a sharp in the middle of a pentagrama (a note's alteracion) is dropped as ``unanchored``; after a clave, after a bar line or at the left edge it is an armadura"""
    st = _staffs(); s = _sign(300, 0); items = [{"box": s["box"], "cls": 2, "score": 0.95, "probs": []}]
    img = _img_with([s])
    out = P.build(items, img, st)
    assert out["armaduras"] == [] and any(d["rule"] == "unanchored" for d in out["dropped"])
    bar = img.copy(); cv2.line(bar, (270, 98), (270, 198), 0, 3)     # a bar line 1.2 spaces before the sign
    assert len(P.build(items, bar, st)["armaduras"]) == 1
    clef = {"box": [215.0, 80.0, 266.0, 215.0], "cls": 0, "score": 0.95, "probs": []}; wc = img.copy(); cv2.rectangle(wc, (215, 80), (265, 214), 0, -1)
    out = P.build(items + [clef], wc, st)
    assert len(out["armaduras"]) == 1 and len(out["claves"]) == 1
    s0 = _sign(30, 0); edge = P.build([{"box": s0["box"], "cls": 2, "score": 0.95, "probs": []}], _img_with([s0]), st)
    assert len(edge["armaduras"]) == 1


# ---------------------------------------------------------------- the place of a clave, the becuadros of a change of armadura (orchestrator, 2026-12-10)
def _flat_staff(x0=50, W=1000, top=200, sp=24):
    import numpy as np
    cols = np.stack([np.full(W, top + k * sp, np.float32) for k in range(5)]); cols[:, :x0] = np.nan
    from lab.granular.det.claves import rules
    return rules.Staff(cols)


def test_place_of_a_clave():
    from lab.granular.det.claves import rules
    st = _flat_staff()
    assert rules.check_clave_place([80, 160, 145, 335], "clave-de-sol", st) == []
    assert rules.check_clave_place([80, 200, 145, 278], "clave-de-fa", st) == []
    assert rules.check_clave_place([30, 160, 62, 320], "clave-de-sol", st)          # the brace
    assert rules.check_clave_place([400, 225, 425, 270], "clave-de-fa", st)         # a silencio de corchea


def test_becuadros_cancel_any_part_of_the_old_armadura():
    from lab.granular.det.claves import rules
    st = _flat_staff(); pos = rules.POS[("treble", "bemol")]
    at = lambda i, p: {"kind": "becuadro", "box": [300 + 25 * i, st.y_of(p, 300) - 30, 318 + 25 * i, st.y_of(p, 300) + 30]}
    assert rules.nat_run_ok([at(i, p) for i, p in enumerate(pos[3:6])], st, "treble")   # 6 to 3 bemoles
    assert not rules.nat_run_ok([at(0, -6)], st, "treble")
