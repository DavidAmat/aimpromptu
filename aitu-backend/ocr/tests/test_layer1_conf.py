"""Tests of `lab/ocrs/layer1_conf.py`: the calibrators (identity / logistic / isotonic from a JSON dict), the reliability and threshold helpers, the head features
on a synthetic drawn staff with synthetic net maps, the tip features, and the `head_conf` / `tip_conf` / `grupo_conf` API with a temporary `calib.json`."""
from __future__ import annotations

import json

import cv2
import numpy as np

from lab.ocrs import layer1_conf as C
from lab.ocrs import layer1_staff as L1

SP = 24.0
W, H = 600, 480


# ------------------------------------------------------------------ helpers

def staff_img(top=200.0):
    img = np.full((H, W), 255, np.uint8)
    for k in range(5):
        cv2.line(img, (10, int(top + k * SP)), (W - 10, int(top + k * SP)), 0, 2)
    own = [{"x0": 10.0, "x1": W - 10.0, "yl": [top + k * SP for k in range(5)], "yr": [top + k * SP for k in range(5)], "role": "upper"}]
    return img, own


def maps_with(peaks, tips=()):
    """Raw net maps (12 px per staff space, stride 4) with head peaks [(x24, y24, score, class)] and tips [(x24, y24, score, left, right, flag, p)]."""
    h12, w12 = H // 2, W // 2
    gh, gw = -(-h12 // 4), -(-w12 // 4)
    m = {"heads": np.zeros((6, gh, gw), np.float32), "hoff": np.full((2, gh, gw), 0.5, np.float32), "tip": np.zeros((gh, gw), np.float32), "tip_off": np.full((2, gh, gw), 0.5, np.float32),
         "left": np.zeros((5, gh, gw), np.float32), "right": np.zeros((5, gh, gw), np.float32), "flag": np.zeros((5, gh, gw), np.float32), "shape": np.array([h12, w12])}
    for x, y, sc, cls in peaks:
        px, py = x / 2, y / 2
        cx, cy = int(px // C.STRIDE), int(py // C.STRIDE)
        m["heads"][cls, cy, cx] = sc
        m["hoff"][:, cy, cx] = (px / C.STRIDE - cx, py / C.STRIDE - cy)
    for x, y, sc, l, r, f, p in tips:
        px, py = x / 2, y / 2
        cx, cy = int(px // C.STRIDE), int(py // C.STRIDE)
        m["tip"][cy, cx] = sc
        m["tip_off"][:, cy, cx] = (px / C.STRIDE - cx, py / C.STRIDE - cy)
        for key, v in (("left", l), ("right", r), ("flag", f)):
            m[key][:, cy, cx] = (1 - p) / 4
            m[key][v, cy, cx] = p
    return m


def geo_of(img, own):
    return L1.build(img, own, [], (0.0, float(W)), refit=True, slope=True, ledger=True, foreign_ink=False, extend=False)


# ------------------------------------------------------------------ calibrators and helpers

def test_cal_kinds():
    ident = C.Cal({"kind": "identity", "features": ["p"]})
    assert np.allclose(ident(np.array([[0.2], [0.9]])), [0.2, 0.9])
    ident_logit = C.Cal({"kind": "identity", "features": ["z"], "logit": True})
    assert np.allclose(ident_logit(np.array([[0.0]])), [0.5])
    lg = C.Cal({"kind": "logistic", "features": ["a", "b"], "mean": [1.0, 0.0], "std": [2.0, 1.0], "w": [1.0, -1.0], "b": 0.5})
    z = (np.array([3.0, 2.0]) - [1.0, 0.0]) / [2.0, 1.0] @ np.array([1.0, -1.0]) + 0.5
    assert np.allclose(lg(np.array([[3.0, 2.0]])), 1 / (1 + np.exp(-z)))
    iso = C.Cal({"kind": "isotonic", "features": ["s"], "x": [0.0, 0.5, 1.0], "y": [0.0, 0.2, 1.0]})
    assert np.allclose(iso(np.array([[0.25], [0.75], [2.0]])), [0.1, 0.6, 1.0])
    assert np.allclose(lg({"a": np.array([3.0]), "b": np.array([2.0])}), lg(np.array([[3.0, 2.0]])))


def test_fit_model_is_calibrated_on_its_data():
    rng = np.random.RandomState(0)
    x = rng.randn(4000, 2)
    p = 1 / (1 + np.exp(-(1.5 * x[:, 0] - 0.5 * x[:, 1] + 1.0)))
    y = (rng.rand(4000) < p).astype(int)
    d = C.fit_model({"kind": "logistic", "features": ["a", "b"], "C": 10.0}, x, y)
    q = C.Cal(d)(x)
    assert abs(q.mean() - y.mean()) < 0.01
    assert C.ece_bins(q, y, 10)[1] < 0.03
    iso = C.fit_model({"kind": "isotonic", "features": ["a"]}, x[:, :1], y)
    r = C.Cal(iso)(x[:, :1])
    assert np.all(np.diff(r[np.argsort(x[:, 0])]) >= -1e-12)


def test_ece_and_reliability():
    p = np.linspace(0.01, 0.99, 1000)
    y = (np.random.RandomState(1).rand(1000) < p).astype(int)
    rows, e = C.ece_bins(p, y, 10)
    assert len(rows) == 10 and sum(r[2] for r in rows) == 1000 and e < 0.06
    _, e_bad = C.ece_bins(np.full(1000, 0.99), y, 10)  # overconfident on a ~50 % set
    assert e_bad > 0.4
    rows_w, _ = C.ece_bins(p, y, 10, "width")
    assert rows_w[0][0] >= 0 and rows_w[-1][1] <= 1


def test_threshold_for_picks_largest_sure_set():
    p = np.array([0.99, 0.98, 0.97, 0.9, 0.8, 0.7, 0.6, 0.5])
    y = np.array([1, 1, 1, 1, 0, 1, 0, 0])
    t, share, prec = C.threshold_for(p, y, 1.0)
    assert t == 0.9 and share == 0.5 and prec == 1.0
    t, share, prec = C.threshold_for(p, y, 0.8)
    assert prec >= 0.8 and share == 6 / 8  # {0.99..0.7}: 5 of 6 right = 0.833
    assert C.threshold_for(np.array([0.5, 0.4]), np.array([0, 0]), 0.9)[0] is None


# ------------------------------------------------------------------ head features

def test_head_features_inside_staff_and_between_places():
    img, own = staff_img()
    top = own[0]["yl"][0]
    y_on = top + 2 * SP  # the middle line: place 4
    y_half = top + 2 * SP + SP / 4  # a quarter of a space off: halfway between places 4 and 3
    m = maps_with([(100, y_on, 0.95, 0), (300, y_half, 0.9, 0), (200, y_on, 0.8, 4)])
    rows = C.head_features(m, geo_of(img, own), 0.4)
    by = sorted(rows, key=lambda r: r["x"])
    assert [r["place"] for r in by][0] == 4
    assert by[0]["f"]["frac"] < 0.1 and by[2]["f"]["frac"] > 0.3  # the head between two places has the larger frac
    assert by[0]["f"]["ledger"] == 0.0 and by[0]["f"]["n_missing_ledger"] == 0.0
    assert by[1]["small"] is True and by[1]["kind"] == 1 and by[0]["small"] is False  # class 4 = hollow small
    assert 0 < by[0]["f"]["margin"] <= 1.0
    assert all(set(C.HEAD_FEATURES) <= set(r["f"]) for r in rows)


def test_head_features_ledger_found_or_missing_and_order_and_threshold():
    img, own = staff_img()
    top, bottom = own[0]["yl"][0], own[0]["yl"][4]
    y_led = bottom + SP  # first ledger line below: place -2
    for x in (150,):
        cv2.line(img, (int(x - 1.15 * SP), int(y_led)), (int(x + 1.15 * SP), int(y_led)), 0, 2)
    m = maps_with([(150, y_led, 0.9, 0), (400, y_led, 0.9, 0), (500, top - 3 * SP, 0.2, 0)])
    geo = geo_of(img, own)
    rows = C.head_features(m, geo, 0.4)
    assert [round(r["x"]) for r in rows] == [150, 400]  # same order as net_heads, the 0.2 peak is below the threshold
    a, b = rows
    assert a["place"] == -2 and b["place"] == -2
    assert a["f"]["ledger"] == 1.0 and a["f"]["n_missing_ledger"] == 0.0  # the line is on the ink beside the head
    assert b["f"]["n_missing_ledger"] == 1.0  # no line drawn at x = 400: estimated
    weak = C.head_features(m, geo, 0.1)
    assert len(weak) == 3  # the weak peak passes the same filters when asked
    assert [r["f"]["nb_same"] for r in rows] == [0.0, 0.0]


def test_neighbour_features_see_weak_peaks():
    img, own = staff_img()
    y = own[0]["yl"][2]
    m = maps_with([(300, y, 0.9, 0), (330, y, 0.3, 0)])  # a weak duplicate 30 px beside: the strong head sees it even when only heads >= 0.4 are asked for
    rows = C.head_features(m, geo_of(img, own), 0.4)
    assert len(rows) == 1 and abs(rows[0]["f"]["nb_same"] - 0.3) < 1e-6
    far = maps_with([(300, y, 0.9, 0), (480, y, 0.3, 0)])  # 7.5 sp away: not a neighbour
    assert C.head_features(far, geo_of(img, own), 0.4)[0]["f"]["nb_same"] == 0.0
    adj = maps_with([(300, y, 0.9, 0), (322, y + SP / 2, 0.35, 0)])
    assert abs(C.head_features(adj, geo_of(img, own), 0.4)[0]["f"]["nb_adj"] - 0.35) < 1e-6  # one place above/below, close in x


def test_head_candidates_band(tmp_path):
    img, own = staff_img()
    y = own[0]["yl"][2]
    m = maps_with([(100, y, 0.9, 0), (300, y, 0.25, 0), (450, y, 0.05, 0)])
    calib = _calib(tmp_path)
    c = C.head_candidates(m, geo_of(img, own), path=calib)
    assert len(c) == 1 and 0.2 < c[0]["score"] < 0.3 and 0.0 <= c[0]["conf"] <= 1.0


# ------------------------------------------------------------------ tips

def test_tip_features_counts_neighbours_and_order():
    tips = [(100, 100, 0.95, 2, 2, 0, 0.99), (160, 104, 0.9, 2, 1, 0, 0.9), (700 * 0 + 400, 300, 0.5, 0, 0, 1, 0.6)]
    m = maps_with([], tips)
    t = C.tip_features(m, 0.25)
    assert [(a["left"], a["right"], a["flag"]) for a in t] == [(2, 2, 0), (2, 1, 0), (0, 0, 1)]
    assert abs(t[0]["p"][0] - 0.99) < 1e-6
    f0, f1, f2 = (a["f"] for a in t)
    assert f0["no_prev"] == 1.0 and f0["mism_next"] == 0.0 and f1["mism_prev"] == 0.0  # 2 | 2 agree
    assert f1["mism_next"] == 0.0 and f1["no_next"] == 1.0  # nothing after it
    assert f2["no_prev"] == 1.0 and f2["no_next"] == 1.0  # far away: no neighbour
    assert all(set(C.TIP_FEATURES) <= set(a["f"]) for a in t)
    mism = C.tip_features(maps_with([], [(100, 100, 0.9, 0, 2, 0, 0.9), (160, 104, 0.9, 1, 0, 0, 0.9)]), 0.25)
    assert mism[0]["f"]["mism_next"] == 1.0 and mism[1]["f"]["mism_prev"] == 1.0  # right 2 vs left 1
    assert C.tip_features(maps_with([], [(100, 100, 0.2, 0, 0, 0, 0.9)]), 0.25) == []


# ------------------------------------------------------------------ API with a temporary calib.json

def _calib(tmp_path):
    rng = np.random.RandomState(0)
    n = 600
    X = rng.randn(n, len(C.HEAD_FEATURES))
    y = (rng.rand(n) < 1 / (1 + np.exp(-(2 + X[:, 0])))).astype(int)
    head = C.fit_model({"kind": "logistic", "features": list(C.HEAD_FEATURES), "C": 1.0}, X, y)
    TX = rng.randn(n, len(C.TIP_FEATURES))
    ty = (rng.rand(n) < 1 / (1 + np.exp(-(1 + TX[:, 0])))).astype(int)
    tip = C.fit_model({"kind": "logistic", "features": list(C.TIP_FEATURES), "C": 1.0}, TX, ty)
    cand = C.fit_model({"kind": "isotonic", "features": ["score"]}, np.array([[0.1], [0.2], [0.3], [0.35]]), np.array([0, 0, 1, 1]))
    path = tmp_path / "calib.json"
    path.write_text(json.dumps({"head": {"model": head, "unsure_below": 0.9}, "tip": {"model": tip, "unsure_below": 0.8}, "grupo": {"combine": "minimum", "unsure_below": 0.7}, "cand": {"model": cand}}))
    return path


def test_api_head_tip_grupo(tmp_path):
    path = _calib(tmp_path)
    img, own = staff_img()
    y = own[0]["yl"][2]
    m = maps_with([(100, y, 0.95, 0), (300, y + SP / 4, 0.5, 0)], [(100, 100, 0.95, 2, 2, 0, 0.99), (160, 104, 0.9, 2, 2, 0, 0.9)])
    feats = C.head_features(m, geo_of(img, own), 0.4)
    conf = C.head_conf(feats, path)
    assert conf.shape == (2,) and np.all((0 <= conf) & (conf <= 1))
    sure = C.head_sure(conf, path)
    assert sure.dtype == bool and np.array_equal(sure, conf >= 0.9)
    assert C.head_conf([], path).shape == (0,)
    tf = C.tip_features(m, 0.25)
    tc = C.tip_conf(tf, path)
    assert tc.shape == (2,) and np.array_equal(C.tip_sure(tc, path), tc >= 0.8)
    assert C.grupo_conf([0.9, 0.8], path=path) == 0.8  # combine = minimum
    assert C.grupo_conf([0.9, 0.8], n_stems=3, path=path) == 0.0  # a stem without a tip: unsure
    assert C.grupo_conf([], path=path) == 0.0
    assert C.grupo_sure(0.75, path) and not C.grupo_sure(0.6, path)
    assert C.crop_sure([True, True], [True]) and not C.crop_sure([True, False], [True])


def test_fitted_calib_if_present():
    """The shipped calib.json (fitted on dev): thresholds in (0, 1), the head model is a logistic or isotonic one, weak scores are less sure than strong ones."""
    if not C.CALIB.is_file():
        return
    cal = C.load_calib()
    assert 0.5 < cal["head"]["unsure_below"] < 1.0 and 0.0 < cal["tip"]["unsure_below"] < 1.0 and 0.0 < cal["grupo"]["unsure_below"] < 1.0
    img, own = staff_img()
    y = own[0]["yl"][2]
    m = maps_with([(100, y, 0.98, 0), (300, y, 0.41, 0)])
    conf = C.head_conf(C.head_features(m, geo_of(img, own), 0.4))
    assert conf[0] > conf[1]
