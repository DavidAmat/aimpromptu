"""Proof of the whole-crop Grupos measure (lab/granular/det/measure_grupos_crops.py): the truth read as a prediction is 100 %, mutations are named, val and test crops are refused.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m pytest ocr/tests/test_granular_measure_grupos_crops.py -q
"""

import copy
import json

import pytest

from lab.granular import match as M
from lab.granular.det import measure_grupos_crops as C

READY = (M.ROOT / "ocr").is_dir() and (C.SAMPLES / "ann").is_dir()
needs_data = pytest.mark.skipif(not READY, reason="granular data not on this machine")
SP = 24.0


def usable_crops(n=12):
    from lab.granular.det import baseline_grupos as B

    return B.val_crops()[:n]


def head_box(staffs, name, place, x):
    """A head box at the place of a pentagrama: the inverse of ``head_place`` on the staff lines."""
    s = next(s for s in staffs if s["name"] == name)
    ys = [C._y_at(ln, x) for ln in s["lines"]]
    y = ys[4] - place * (ys[4] - ys[0]) / 8.0
    return [x - 15.0, y - 12.0, x + 15.0, y + 12.0]


def truth_pred(truth, only_gid=None):
    """The truth grupos of a crop as a prediction (the heads at their places, a palo beside each member), plus every head of the crop in ``cabezas``."""
    staffs = C.staff_geometry(truth["ocr"])
    gs = []
    for G in truth["grupos"]:
        ms = []
        for m in G["members"]:
            heads = [head_box(staffs, st, pl, m["x"]) for st, pl in sorted(m["key"])]
            x = m["x"] + 13.0
            ms.append({"palo": [x - 2.5, 100.0, x + 2.5, 200.0], "tip": [x, 100.0], "up": True, "heads": heads, "left": 1, "right": 1, "figure": m["figure"], "score": 1.0})
        gs.append({"score": 1.0, "box": [0, 0, 1, 1], "members": ms, "polys": []})
    cab = [{"box": head_box(staffs, st, pl, x), "score": 1.0} for st, pl, x in truth["heads"] if x is not None]
    return {"grupos": gs, "cabezas": cab, "palos": []}


@needs_data
def test_truth_as_prediction_is_perfect(tmp_path):
    crops = usable_crops()
    pred_dir = tmp_path / "pred"
    pred_dir.mkdir()
    n = 0
    for c in crops:
        t = C.truth_of(c)
        if t is None:
            continue
        n += len(t["grupos"])
        (pred_dir / f"{c}.json").write_text(json.dumps(truth_pred(t)))
    s = C.run(pred_dir, crops, tmp_path / "out", quiet=True)
    a = s["all"]
    assert n > 10 and a["truth_grupos"] == n and a["exact"] == n and a["exact_rate"] == 1.0
    assert a["by_kind"] == {"exact": n} and a["failures_head_caused"] == a["failures_grupo_caused"] == 0
    p = s["predicted"]
    assert p["total"] == p["exact"] == n and p["match_nothing"] == p["related_wrong"] == p["duplicate"] == 0
    assert (tmp_path / "out" / "errors.jsonl").read_text() == ""


def crop_with_grupo(min_members=3):
    for c in usable_crops(60):
        t = C.truth_of(c)
        if t and any(len(g["members"]) >= min_members for g in t["grupos"]):
            return c, t
    pytest.skip("no crop with a grupo of three members")


def run_one(c, t, pred, tmp_path):
    d = tmp_path / "p"
    d.mkdir(exist_ok=True)
    (d / f"{c}.json").write_text(json.dumps(pred))
    return C.evaluate_crop(c, t, pred)


def first_row(res, kind=None):
    rows = [r for r in res["truth"] if kind is None or r["kind"] == kind]
    return rows[0]


@needs_data
def test_mutations_are_named(tmp_path):
    c, t = crop_with_grupo()
    gi = next(i for i, g in enumerate(t["grupos"]) if len(g["members"]) >= 3)
    base = truth_pred(t)
    gid = t["grupos"][gi]["gid"]

    def kind_of(pred):
        res = run_one(c, t, pred, tmp_path)
        return next(r for r in res["truth"] if r["gid"] == gid), res

    r, _ = kind_of(base)
    assert r["kind"] == "exact"
    # a member missing (its head stays in cabezas: the grupo is at fault, not a head)
    p = copy.deepcopy(base)
    del p["grupos"][gi]["members"][1]
    r, _ = kind_of(p)
    assert r["kind"] == "split" or r["kind"] == "missing-members"
    assert r["cause"] == "grupo"
    # a member missing and its head not detected: a head cause
    p2 = copy.deepcopy(p)
    lost = t["grupos"][gi]["members"][1]
    p2["cabezas"] = [h for h in p2["cabezas"] if abs((h["box"][0] + h["box"][2]) / 2 - lost["x"]) > 3]
    r, _ = kind_of(p2)
    assert r["kind"] in ("split", "missing-members") and r["heads_missing"] >= 1 and r["cause"] == "head"
    # a wrong figure
    p3 = copy.deepcopy(base)
    p3["grupos"][gi]["members"][0]["figure"] = 64 if t["grupos"][gi]["members"][0]["figure"] != 64 else 8
    r, _ = kind_of(p3)
    assert r["kind"] == "wrong-figure" and r["detail"]["figures"][0]["member"] == 1 and r["cause"] == "grupo"
    # a wrong head (one place off): wrong members, caused by a head
    p4 = copy.deepcopy(base)
    h = p4["grupos"][gi]["members"][0]["heads"][0]
    p4["grupos"][gi]["members"][0]["heads"][0] = [h[0], h[1] - 12, h[2], h[3] - 12]
    r, _ = kind_of(p4)
    assert r["kind"] in ("wrong-members", "split", "missing-members", "extra-members") and r["cause"] == "head" and r["heads_wrong"] >= 1
    # nothing predicted
    r, res = kind_of({"grupos": [], "cabezas": base["cabezas"], "palos": []})
    assert r["kind"] == "not-found" and r["cause"] == "grupo"
    # a duplicate predicted grupo
    p5 = copy.deepcopy(base)
    p5["grupos"].append(copy.deepcopy(p5["grupos"][gi]))
    r, res = kind_of(p5)
    assert r["kind"] == "exact" and [x["class"] for x in res["pred"]] == ["duplicate"]
    # a grupo made of two members that match nothing
    p6 = copy.deepcopy(base)
    g = copy.deepcopy(p6["grupos"][gi])
    g["members"] = g["members"][:2]
    for m in g["members"]:
        m["heads"] = [[hb[0] + 5000, hb[1], hb[2] + 5000, hb[3]] for hb in m["heads"]]  # far from every note of the crop
        m["palo"] = [v + 5000 if i in (0, 2) else v for i, v in enumerate(m["palo"])]
    p6["grupos"].append(g)
    res = run_one(c, t, p6, tmp_path)
    assert [x["class"] for x in res["pred"]] == ["nothing"]


def test_val_and_test_crops_are_refused():
    sm = C.split_of_crops()
    val = next(c for c, s in sm.items() if s == "val")
    test = next(c for c, s in sm.items() if s == "test")
    ok = next(c for c, s in sm.items() if s == "dev")
    with pytest.raises(PermissionError):
        C.check_crops([ok, val])
    with pytest.raises(PermissionError):
        C.check_crops([test])
    with pytest.raises(PermissionError):
        C.check_crops(["not-a-crop"])
    C.check_crops([ok])
    with pytest.raises(PermissionError):
        C.run("/nonexistent", [val])


def test_head_place_on_made_up_staffs():
    staffs = [{"name": "U", "lines": [(0, 100 + 24 * k, 400, 100 + 24 * k) for k in range(5)]}, {"name": "L", "lines": [(0, 300 + 24 * k, 400, 300 + 24 * k) for k in range(5)]}]
    assert C.head_place([10, 184, 40, 208], staffs) == ("U", 0)  # on the bottom line (y 196)
    assert C.head_place([10, 100, 40, 124], staffs) == ("U", 8) or C.head_place([10, 88, 40, 112], staffs) == ("U", 8)
    assert C.head_place([10, 303 - 12, 40, 303 + 12], staffs)[0] == "L"
    assert C.head_place([10, 196 - 12 - 12, 40, 196 + 12 - 12], staffs) == ("U", 1)
    # with a reference head of the OCR near the box, its place wins
    assert C.head_place([10, 184, 40, 208], staffs, [(25.0, 196.0, "U", 3)]) == ("U", 3)
    assert C.head_place([10, 184, 40, 208], staffs, [(25.0, 400.0, "U", 3)]) == ("U", 0)
