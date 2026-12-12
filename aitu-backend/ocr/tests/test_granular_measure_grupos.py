"""Proof of the Grupos measure (lab/granular/det/measure_grupos.py): the truth read as a prediction scores 100 %, and every kind of mutation is caught and named.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m pytest ocr/tests/test_granular_measure_grupos.py -q
"""

import copy
import json
from pathlib import Path

import pytest

from lab.granular.det import measure_grupos as M

REAL_OK = (M.DATASET / "samples.jsonl").is_file() and (M.ROOT / "match" / "units").is_dir()
needs_data = pytest.mark.skipif(not REAL_OK, reason="granular data not on this machine")

SP = 24


def box(x0, y0, x1, y1, label, main=True, **kw):
    return {"label": label, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "main": main, "ink": True, **kw}


def grupo_boxes(xs, y_top=60, y_bot=200, main=True, label_polys=True):
    """A grupo of corcheas: palos at the x of ``xs`` (5 px wide), a head left of each palo foot, one beam along the tops."""
    out = []
    for x in xs:
        out.append(box(x - 2, y_top, x + 3, y_bot, "palo", main))
        out.append(box(x - 30, y_bot - 24, x + 3, y_bot, "cabeza", main))
    pts = [[xs[0] - 2, y_top], [xs[-1] + 3, y_top], [xs[-1] + 3, y_top + 14], [xs[0] - 2, y_top + 14]]
    lg = box(xs[0] - 2, y_top, xs[-1] + 3, y_top + 14, "linea-gruesa", main)
    lg["polys"] = [{"level": 1, "stub": False, "points": pts}]
    out.append(lg)
    return out


def element(id_, kind, xs, figures, whole=True, y_top=60, y_bot=200):
    """A known element in tile pixels (the format of ``known_of``)."""
    bx = grupo_boxes(xs, y_top, y_bot, False)
    palos = [{"box": [float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])], "figure": f, "count": f"{1 if i else 0}/{1 if i < len(xs) - 1 else 0}", "i": i}
             for i, (b, f) in enumerate(zip([b for b in bx if b["label"] == "palo"], figures))]
    polys = [p["points"] for b in bx if b["label"] == "linea-gruesa" for p in b["polys"]] if len(xs) > 1 else []
    heads = [[float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])] for b in bx if b["label"] == "cabeza"]
    return {"id": id_, "kind": kind, "subgrupo": "x", "whole": whole, "palos": palos, "cabezas": heads, "polys": polys, "figures": figures,
            "counts": [p["count"] for p in palos]}


MAIN_X = [60, 140, 220, 300]
NEIGH_X = [420, 500, 580]
FIG_X = 700
ADORNO_X = [100, 140]
TILE = (800, 320)


def make_case():
    """A tile: the main grupo of four corcheas, a whole known grupo of three, a figura suelta, a nota de adorno grupo, a grupo cut by the border."""
    bx = grupo_boxes(MAIN_X)
    known = [element("n#grupos-2", "grupo", NEIGH_X, [8, 8, 8]),
             element("n#figuras-sueltas-1", "figura", [FIG_X], [4]),
             element("n#notas-de-adorno-1", "adorno", ADORNO_X, [16, 16], y_top=250, y_bot=300),
             element("n#grupos-3", "grupo", [760, 790], [8, 8], whole=False)]
    for k in known:
        for p in k["palos"]:
            b = p["box"]
            bx.append(box(int(b[0]), int(b[1]), int(b[2]), int(b[3]), "palo", False))
        for hb in k["cabezas"]:
            bx.append(box(int(hb[0]), int(hb[1]), int(hb[2]), int(hb[3]), "cabeza", False))
    sample = {"id": "n#grupos-1", "categoria": "grupos", "subgrupo": "mas-de-3-corcheas", "rasgos": [], "crop": "n", "tile": "n#grupos-1.png", "tile_box": [0, 0, *TILE],
              "boxes": bx, "source": "auto", "status": "auto", "split": "val", "unknown_inside": {},
              "fields": {"figures": [8, 8, 8, 8], "counts": ["0/1", "1/1", "1/1", "1/0"], "members": 4}}
    return sample, known


@pytest.fixture
def case():
    return make_case()


@pytest.fixture
def truth(case):
    s, k = case
    return s, k, M.truth_to_pred(s, k)


def ev(case_, pred, thr=0.5):
    s, k = case_
    return M.evaluate_tile(s, k, pred, thr)


# ------------------------------------------------------------------------------------------------ (a) the truth is 100 %


def test_truth_as_prediction_is_perfect(truth):
    s, k, pred = truth
    r = M.evaluate_tile(s, k, pred)
    assert r["main"]["ok"] and r["main"]["members_right"] and r["main"]["figures_right"]
    assert r["counted"] == 2 and r["tp"] == 2  # the main grupo and the whole known one; the adorno and the cut one are ignored
    assert r["ignored"] == 2 and r["unknown"] == 0 and r["extra"] == []
    assert r["line"]["tp"] == r["line"]["pred"] == r["line"]["truth"] == 2
    t = M.summarise([r])
    assert t["recall"] == t["precision"] == 1.0 and t["members_right_rate"] == 1.0
    for lab in ("palo", "cabeza", "linea-gruesa"):
        assert t[lab]["recall"] == 1.0 and t[lab]["precision"] == 1.0
    assert t["palo"]["median_iou"] == 1.0 and t["cabeza"]["median_iou"] == 1.0 and t["linea-gruesa"]["median_iou"] == 1.0


@needs_data
def test_truth_of_every_val_tile_is_perfect(tmp_path):
    """The real val tiles, with the known elements of the pool: truth turned into predictions gives 100 % in every number."""
    samples = M.load_samples("val")
    assert len(samples) > 200
    pred_dir = tmp_path / "pred"
    pred_dir.mkdir()
    for s in samples:
        k = M.known_of(s, M.pool_of(s["crop"]))
        (pred_dir / f"{s['id']}.json").write_text(json.dumps(M.truth_to_pred(s, k)))
    met = M.run(pred_dir, "val", tmp_path / "out", quiet=True)
    a = met["table"]["all"]
    assert a["n"] == len(samples) and met["missing_pred"] == 0
    assert a["members_right"] == a["figures_right"] == a["n"]
    assert a["recall"] == a["precision"] == 1.0 and a["unknown"] == 0 and a["errors"] == {}
    for lab in ("palo", "cabeza", "linea-gruesa"):
        assert a[lab]["recall"] == 1.0 and a[lab]["precision"] == 1.0 and a[lab]["median_iou"] == pytest.approx(1.0)
    for sub, t in met["table"].items():
        assert t["recall"] == 1.0, sub
    assert (tmp_path / "out" / "errors.jsonl").read_text() == ""
    assert all(r["recall"] == 1.0 for r in met["sweep"])


# ------------------------------------------------------------------------------------------------ (b) mutations: each is caught and named


def main_g(pred):
    return pred["grupos"][0]


def test_mutation_1_nothing_found(case):
    r = ev(case, {"grupos": [], "cabezas": [], "palos": []})
    assert r["main"]["kind"] == "nothing" and not r["main"]["members_right"]
    assert ev(case, None)["main"]["kind"] == "nothing"


def test_mutation_2_a_palo_missing(truth):
    s, k, pred = truth
    del main_g(pred)["members"][1]
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "palo-missing" and r["main"]["detail"] == {"missing": 1, "found": 3}
    assert not r["main"]["members_right"] and r["tp"] == 1  # the neighbour is still right


def test_mutation_3_a_palo_too_many(truth):
    s, k, pred = truth
    m = copy.deepcopy(main_g(pred)["members"][-1])
    for key in ("palo",):
        m[key] = [380.0, 60.0, 385.0, 200.0]  # a palo where nothing is known
    main_g(pred)["members"].append(m)
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "palo-extra" and r["main"]["detail"] == {"extra": 1}
    assert r["main"]["members_right"] is False


def test_mutation_4_joined_with_another_grupo(truth):
    s, k, pred = truth
    g0, g1 = pred["grupos"][0], pred["grupos"][1]
    g0["members"] += g1["members"]
    del pred["grupos"][1]
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "joined" and r["main"]["detail"]["with"] == ["grupo"] * 3
    assert r["tp"] == 0 and r["counted"] == 1  # the joined grupo is one wrong grupo; the neighbour was lost in it


def test_mutation_5_split_in_two(truth):
    s, k, pred = truth
    g = main_g(pred)
    a, b = copy.deepcopy(g), copy.deepcopy(g)
    a["members"], b["members"] = g["members"][:2], g["members"][2:]
    pred["grupos"][0:1] = [a, b]
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "split" and r["main"]["detail"]["pieces"] == 2 and r["main"]["detail"]["palos"] == [2, 2]
    assert r["counted"] == 3 and r["tp"] == 1  # both halves are wrong grupos


def test_mutation_6_wrong_count_names_the_member(truth):
    s, k, pred = truth
    m = main_g(pred)["members"][2]
    m["left"], m["right"], m["figure"] = 2, 2, 16
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "wrong-figure" and r["main"]["members_right"] and not r["main"]["figures_right"]
    assert r["main"]["detail"]["figures"] == [{"member": 3, "expected": 8, "got": 16}]
    t = M.summarise([r])
    assert t["members_right"] == 1 and t["figures_right"] == 0 and t["recall"] == 0.0


def test_mutation_6b_figure_from_the_counts_when_no_figure_field(truth):
    s, k, pred = truth
    for m in main_g(pred)["members"]:
        del m["figure"]
    assert ev((s, k), pred)["main"]["ok"]  # figure = 8 by max(left, right) = 1
    main_g(pred)["members"][0]["left"] = 3
    r = ev((s, k), pred)
    assert r["main"]["detail"]["figures"] == [{"member": 1, "expected": 8, "got": 32}]


def test_mutation_7_shift_8_px_is_nothing_and_4_px_is_right(truth):
    s, k, pred = truth
    p8 = copy.deepcopy(pred)
    for m in main_g(p8)["members"]:
        m["palo"][0] += 8
        m["palo"][2] += 8
    assert ev((s, k), p8)["main"]["kind"] == "nothing"
    p4 = copy.deepcopy(pred)
    for m in main_g(p4)["members"]:
        m["palo"][0] += 4
        m["palo"][2] += 4
    assert ev((s, k), p4)["main"]["ok"]


def test_mutation_8_duplicate_grupo_costs_precision(truth):
    s, k, pred = truth
    pred["grupos"].append(copy.deepcopy(main_g(pred)))
    r = ev((s, k), pred)
    assert r["main"]["ok"] and r["counted"] == 3 and r["tp"] == 2
    assert [e["on"] for e in r["extra"]] == ["main-extra"]


def test_mutation_9_unknown_grupo_is_counted_apart(truth):
    s, k, pred = truth
    g = copy.deepcopy(main_g(pred))
    for i, m in enumerate(g["members"][:2]):
        m["palo"] = [300.0 + 90 * i, 10.0, 305.0 + 90 * i, 40.0]
    g["members"] = g["members"][:2]
    pred["grupos"].append(g)
    r = ev((s, k), pred)
    assert r["unknown"] == 1 and r["counted"] == 2 and r["tp"] == 2
    assert [e["kind"] for e in r["extra"]] == ["unknown-grupo"]


def test_mutation_10_grupo_over_a_figura_suelta_is_wrong(truth):
    s, k, pred = truth
    g = copy.deepcopy(main_g(pred))
    g["members"] = g["members"][:2]
    g["members"][0]["palo"] = [FIG_X - 2.0, 60.0, FIG_X + 3.0, 200.0]  # the palo of the figura suelta ...
    g["members"][1]["palo"] = [FIG_X - 82.0, 60.0, FIG_X - 77.0, 200.0]  # ... and one where nothing is known
    pred["grupos"].append(g)
    r = ev((s, k), pred)
    assert [e.get("on") for e in r["extra"]] == ["figura"]
    assert r["counted"] == 3 and r["tp"] == 2 and r["main"]["ok"] and r["unknown"] == 0


def test_mutation_11_nota_de_adorno_grupo_is_ignored(truth):
    s, k, pred = truth
    assert any(abs(M.cy(m["palo"]) - 275) < 5 for g in pred["grupos"] for m in g["members"])  # the truth prediction holds it
    pred2 = copy.deepcopy(pred)
    pred2["grupos"] = [g for g in pred2["grupos"] if M.cy(g["members"][0]["palo"]) < 200]
    r1, r2 = ev((s, k), pred), ev((s, k), pred2)
    assert r1["ignored"] == 2 and r1["counted"] == r2["counted"] == 2  # with it or without it: no penalty, no credit


def test_mutation_12_score_threshold_and_sweep(truth):
    s, k, pred = truth
    for g in pred["grupos"]:
        g["score"] = 0.3
    assert ev((s, k), pred, thr=0.5)["main"]["kind"] == "nothing"
    assert ev((s, k), pred, thr=0.2)["main"]["ok"]
    res = [M.evaluate_tile(s, k, pred, t) for t in (0.2, 0.5)]
    assert [r["main"]["ok"] for r in res] == [True, False]


def test_mutation_13_wrong_members(truth):
    s, k, pred = truth
    g = main_g(pred)
    del g["members"][0]
    extra = copy.deepcopy(g["members"][0])
    extra["palo"] = [380.0, 60.0, 385.0, 200.0]
    g["members"].append(extra)
    r = ev((s, k), pred)
    assert r["main"]["kind"] == "wrong-members" and r["main"]["detail"]["missing"] == 1 and r["main"]["detail"]["extra"] == 1


def test_mutation_14_beam_shifted_loses_the_linea_gruesa_only(truth):
    s, k, pred = truth
    for p in main_g(pred)["polys"]:
        p["points"] = [[x, y + 20] for x, y in p["points"]]
    r = ev((s, k), pred)
    assert r["main"]["ok"] and r["line"]["tp"] == 1 and r["line"]["pred"] == 2 and r["line"]["truth"] == 2
    t = M.summarise([r])
    assert t["linea-gruesa"]["recall"] == 0.5 and t["linea-gruesa"]["precision"] == 0.5


def test_mutation_15_palo_end_off_by_more_than_075_space(truth):
    s, k, pred = truth
    g = main_g(pred)
    g["members"][0]["palo"][1] -= 30  # 30 px higher: vertical overlap is still > 60 %, so the member is right ...
    for p in pred["palos"]:
        if abs(p["box"][0] - 58) < 1:
            p["box"][1] -= 30  # ... and the palo of the list is longer than 0.75 space off
    r = ev((s, k), pred)
    assert r["main"]["ok"]
    assert r["palo"]["tp"] == r["palo"]["truth"] - 1 and r["palo"]["fp"] >= 1


def test_mutation_16_cabeza_off_by_more_than_half_a_space(truth):
    s, k, pred = truth
    pred["cabezas"][0]["box"] = [b + 14 for b in pred["cabezas"][0]["box"]]
    r = ev((s, k), pred)
    assert r["cabeza"]["tp"] == r["cabeza"]["truth"] - 1
    pred["cabezas"][0]["box"] = [b - 10 for b in pred["cabezas"][0]["box"]]  # back to 4 px from the truth: right again
    assert ev((s, k), pred)["cabeza"]["tp"] == r["cabeza"]["truth"]


def test_mutation_17_a_grupo_of_one_member_is_no_grupo(truth):
    s, k, pred = truth
    g = main_g(pred)
    g["members"] = g["members"][:1]
    assert ev((s, k), pred)["main"]["kind"] == "nothing"


def test_mutation_18_unknown_inside_forgives_the_palos_the_truth_does_not_know(truth):
    s, k, pred = truth
    pred["palos"].append({"box": [380.0, 20.0, 385.0, 90.0], "score": 0.9})
    r = ev((s, k), pred)
    assert r["palo"]["fp"] == 1 and r["palo"]["fp_forgiven"] == 1
    s2 = dict(s, unknown_inside={"palo": 1})
    r2 = M.evaluate_tile(s2, k, pred, 0.5)
    assert r2["palo"]["fp"] == 1 and r2["palo"]["fp_forgiven"] == 0
    t = M.summarise([r, r2])
    assert t["palo"]["precision_strict"] < t["palo"]["precision"] < 1.0
    # a palo that touches the border of the tile is the piece of something cut: ignored
    pred["palos"][-1]["box"] = [380.0, 0.0, 385.0, 60.0]
    assert ev((s, k), pred)["palo"]["fp"] == 0


def test_error_rows_name_the_kind(case, truth):
    s, k, pred = truth
    del main_g(pred)["members"][1]
    r = ev((s, k), pred)
    rows = M.error_rows([s], [r], 0.5)
    assert len(rows) == 1 and rows[0]["kind"] == "palo-missing" and rows[0]["id"] == s["id"] and rows[0]["detail"]["missing"] == 1


# ------------------------------------------------------------------------------------------------ files, the test split


def test_test_split_is_refused():
    with pytest.raises(PermissionError):
        M.load_samples("test")
    assert M.main(["--pred", "/nonexistent", "--split", "test"]) == 2


def test_run_writes_metrics_and_errors(tmp_path, monkeypatch, truth):
    s, k, pred = truth
    del main_g(pred)["members"][1]
    pred_dir = tmp_path / "pred"
    pred_dir.mkdir()
    (pred_dir / f"{s['id']}.json").write_text(json.dumps(pred))
    monkeypatch.setattr(M, "load_samples", lambda split, read_test_once=False, data=None: [s])
    monkeypatch.setattr(M, "known_of", lambda sample, pool: k)
    monkeypatch.setattr(M, "pool_of", lambda crop, rebuild=False, cache=None: [])
    met = M.run(pred_dir, "val", tmp_path / "out", quiet=True)
    rows = [json.loads(x) for x in (tmp_path / "out" / "errors.jsonl").read_text().splitlines()]
    assert [r["kind"] for r in rows] == ["palo-missing"]
    assert met["table"]["all"]["errors"] == {"palo-missing": 1} and met["missing_pred"] == 0
    assert (tmp_path / "out" / "metrics.json").is_file()
    # a tile with no file is an empty prediction, and is reported
    (pred_dir / f"{s['id']}.json").unlink()
    met = M.run(pred_dir, "val", tmp_path / "out2", quiet=True)
    assert met["missing_pred"] == 1 and met["table"]["all"]["errors"] == {"nothing": 1}


# ------------------------------------------------------------------------------------------------ the optional `order` of the review page


def test_review_page_respects_order(tmp_path):
    from lab.granular import review

    rows = [{"id": f"c#grupos-{i}", "categoria": "grupos", "tile": f"{i}.png"} for i in range(6)]
    rows[4]["order"], rows[1]["order"], rows[5]["order"] = 0, 1, 2
    d = tmp_path / "data"
    (d / "pilots").mkdir(parents=True)
    (d / "pilots" / "o.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    got = review.Store(d, tmp_path).samples("o")[0]
    assert [s["id"] for s in got[:3]] == ["c#grupos-4", "c#grupos-1", "c#grupos-5"]
    # no `order` anywhere: the old order (the AI first, then the fixed pseudo-random one) is unchanged
    plain = [{k: v for k, v in r.items() if k != "order"} for r in rows]
    assert sorted(review.order_key(r) for r in plain) == [review.order_key(r) for r in sorted(plain, key=review.order_key)]
    assert review.order_key(plain[0]) == review.order_key({"id": plain[0]["id"], "order": "x"})  # a non-numeric order is no order


# ------------------------------------------------------------------------------------------------ the review set


def test_review_set_puts_errors_first_with_spanish_comments(tmp_path, truth):
    from PIL import Image

    from lab.granular.det import review_set as R

    s, k, pred = truth
    good = dict(s, id="n#grupos-9", tile="n#grupos-9.png")
    bad_pred = copy.deepcopy(pred)
    m = main_g(bad_pred)["members"][2]
    m["left"], m["right"], m["figure"] = 2, 2, 16
    tiles, data, pd = tmp_path / "tiles", tmp_path / "data", tmp_path / "pred"
    (tiles / "tiles").mkdir(parents=True)
    pd.mkdir()
    for x in (s, good):
        Image.new("L", TILE, 255).save(tiles / "tiles" / x["tile"])
    (pd / f"{s['id']}.json").write_text(json.dumps(bad_pred))
    (pd / f"{good['id']}.json").write_text(json.dumps(pred))
    rows = []
    for x, p in ((s, bad_pred), (good, pred)):
        r = M.evaluate_tile(x, k, p)
        rows += M.error_rows([x], [r], 0.5)
    (tmp_path / "errors.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    res = R.build(pd, tmp_path / "errors.jsonl", "prueba", "val", 5, data=data, tiles=tiles, samples=[good, s])  # the right tile is listed first on purpose
    assert res["n"] == 2 and res["errors"] == 1 and res["ok"] == 1
    got = [json.loads(x) for x in (data / "pilots" / "prueba.jsonl").read_text().splitlines()]
    assert [g["id"] for g in got] == [s["id"], good["id"]] and [g["order"] for g in got] == [0, 1]
    assert got[0]["note"] == "palo 3: corchea leída como semicorchea" and got[0]["compare"]["agree"] is False
    assert got[1]["note"] == "correcto" and got[1]["compare"]["agree"] is True
    labels = {b["label"] for b in got[0]["boxes"]}
    assert {"grupo", "palo", "cabeza", "linea-gruesa"} <= labels
    assert any(b.get("polys") for b in got[0]["boxes"] if b["label"] == "linea-gruesa")
    assert sum(1 for b in got[0]["boxes"] if b["label"] == "palo" and b["main"]) == 4  # the predicted palos of the grupo that holds the main one
    assert (tiles / "pilots" / "prueba" / s["tile"]).is_file()
    # the page reads it through review.py in that order
    from lab.granular import review

    assert [x["id"] for x in review.Store(data, tiles).samples("prueba")[0]] == [s["id"], good["id"]]
    R.delete("prueba", data, tiles)
    assert not (data / "pilots" / "prueba.jsonl").exists() and not (tiles / "pilots" / "prueba").exists()


def test_review_comments_in_spanish():
    from lab.granular.det import review_set as R

    c = lambda kind, **d: R.comment_of({"kind": kind, "detail": d})  # noqa: E731
    assert c("palo-missing", missing=1) == "falta un palo" and c("palo-missing", missing=2) == "faltan 2 palos"
    assert c("palo-extra", extra=1) == "sobra un palo" and c("split", pieces=2) == "partido en 2 grupos"
    assert c("nothing") == "no se encontró el grupo" and "unido" in c("joined", extra=1)
    assert c("wrong-members", missing=1, extra=2) == "falta 1 palo y sobran 2 palos"
    assert c("wrong-figure", figures=[{"member": 2, "expected": 8, "got": 16}]) == "palo 2: corchea leída como semicorchea"
