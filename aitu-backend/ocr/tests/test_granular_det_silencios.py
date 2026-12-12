"""Silencios detector: the measure (``lab/granular/det/silencios/measure.py``) gives 100 % for the truth as prediction and catches mutations."""
import json
import pytest
from lab.granular.det.silencios import measure as M, known as K


def _truth_pred(tmp, split="val", mutate=None):
    d = tmp / "pred"; d.mkdir(exist_ok=True)
    for lst in K.samples_by_crop().values():
        for s in lst:
            if s["split"] != split:
                continue
            P = [{"box": b, "kind": k, "score": 0.9, "puntillo": None} for b, k in
                 [([m["x0"], m["y0"], m["x1"], m["y1"]], s["subgrupo"]) for m in s["boxes"] if m["label"] == "silencio" and m["main"]]]
            if mutate:
                P = mutate(s, P)
            (d / (s["id"] + ".json")).write_text(json.dumps({"silencios": P}))
    return d


def _run(tmp, mutate=None, split="val"):
    d = _truth_pred(tmp, split, mutate)
    out = tmp / "out"
    assert M.main(["--pred", str(d), "--split", split, "--out", str(out), "--quiet"]) == 0
    return json.load(open(out / "metrics.json")), [json.loads(l) for l in open(out / "errors.jsonl")]


def test_truth_is_perfect(tmp_path):
    m, e = _run(tmp_path)
    a = m["tiles"]["all"]
    assert a["recall"] == 1.0 and a["precision"] == 1.0 and a["median_iou"] == 1.0 and a["samples"] > 80 and e == []
    for k in M.KINDS:
        assert m["tiles"][k]["recall"] == 1.0


def test_test_split_is_refused(tmp_path):
    assert M.main(["--pred", str(tmp_path), "--split", "test"]) == 2


def test_wrong_kind_is_caught(tmp_path):
    other = {"negra": "corchea", "corchea": "negra", "semicorchea": "corchea", "redonda-o-blanca": "negra", "fusa-o-mas-corta": "semicorchea"}
    m, e = _run(tmp_path, lambda s, P: [{**p, "kind": other[p["kind"]]} for p in P])
    assert m["tiles"]["all"]["right"] == 0 and any(x["kind"] == "wrong-kind" for x in e) and any(x["kind"] == "missed-wrong-kind" for x in e)


def test_shifted_box_is_caught(tmp_path):
    def sh(s, P):
        for p in P:
            w = p["box"][2] - p["box"][0]; p["box"] = [p["box"][0] + 0.6 * w, p["box"][1], p["box"][2] + 0.6 * w, p["box"][3]]
        return P
    m, e = _run(tmp_path, sh)
    assert m["tiles"]["all"]["recall"] < 0.2 and any(x["kind"].startswith("missed") for x in e)


def test_missing_and_duplicate_are_caught(tmp_path):
    m, e = _run(tmp_path, lambda s, P: [] if s["id"].endswith("-1") else P + P)
    assert m["tiles"]["all"]["recall"] < 1.0 and any(x["kind"] == "dup" for x in e) and any(x["kind"] == "missed-nothing" for x in e)
    assert m["tiles"]["all"]["precision"] < 1.0


def test_prediction_on_a_confirmed_head_is_an_error(tmp_path):
    def extra(s, P):
        kn = K.known(s["crop"]); tb = s["tile_box"]
        heads = [n for n in kn["neg"] if n["what"] == "cabeza" and tb[0] < n["box"][0] and n["box"][2] < tb[2] and tb[1] < n["box"][1] and n["box"][3] < tb[3]]
        for h in heads[:1]:
            b = h["box"]; P = P + [{"box": [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]], "kind": "negra", "score": 0.8, "puntillo": None}]
        return P
    m, e = _run(tmp_path, extra)
    assert any(x["kind"] == "on-cabeza" for x in e)


# ---------------------------------------------------------------------------------------------- predict: no seam, any size
import os
import numpy as np
import cv2
import torch

_W = "/mnt/ssd2/aimpromptu/ocr/models/det/silencios/r1/weights.pt"


@pytest.mark.skipif(not os.path.isfile(_W), reason="no trained weights")
def test_strips_equal_whole_image():
    from lab.granular.det.silencios import predict as P
    from lab.granular import tiles as T
    ids = K.crops_of("val")[:6]
    ims = [cv2.imread(str(T.CROPS / T._crop_rows()[c]["image"]), 0) for c in ids]
    h = 448
    ims = [cv2.resize(i, (int(i.shape[1] * h / i.shape[0]), h)) for i in ims]
    line = np.hstack(ims)[:, :4000]
    net = P.load(_W, "cpu"); torch.set_num_threads(2)
    whole = P.predict_image(net, line, "cpu", max_px=10 ** 9, amp=False, min_score=0.3)
    strips = P.predict_image(net, line, "cpu", max_px=h * 1000, amp=False, min_score=0.3)
    assert len(whole) > 0
    # the same peaks (box within 1.5 px) whichever way the image is cut: no seam
    for a in whole:
        assert any(max(abs(x - y) for x, y in zip(a["box"], b["box"])) < 1.5 and a["kind"] == b["kind"] for b in strips), a
    assert len(whole) == len(strips)


@pytest.mark.skipif(not os.path.isfile(_W), reason="no trained weights")
def test_any_size_and_batched_tiles_equal_single(tmp_path):
    from lab.granular.det.silencios import predict as P
    net = P.load(_W, "cpu")
    rng = np.random.default_rng(0)
    a = (rng.random((140, 96)) * 60 + 195).astype(np.uint8); b = a.copy(); b[40:90, 30:50] = 0
    one = [P.predict_image(net, x, "cpu", amp=False) for x in (a, b)]
    P.run(net, [("a", a), ("b", b)], "cpu", tmp_path, 6_000_000, False)
    for k, n in enumerate("ab"):
        got = json.load(open(tmp_path / f"{n}.json"))["silencios"]
        assert [g["box"] for g in got] == [o["box"] for o in one[k]]
    for shape in ((33, 70), (200, 1301)):   # sizes that are no multiple of 32
        r = P.predict_image(net, np.full(shape, 255, np.uint8), "cpu", amp=False)
        assert all(0 <= p["box"][0] and p["box"][2] <= shape[1] and p["box"][3] <= shape[0] for p in r)
