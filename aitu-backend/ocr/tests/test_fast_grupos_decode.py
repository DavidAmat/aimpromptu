"""The compiled kernels of the grupos decode (``lab/granular/det/grupos/fast.py``, 09 task 2.4) give the same bytes as the numpy / Python code they replace.

Synthetic cases (random masks, maps, drawn beams) need no data; the replay of saved ``decode`` calls reads the fixtures in
``/mnt/ssd2/aimpromptu/ocr/fast/p2/decode/fixtures/`` (copied by ``lab/fast/decode_replay.py capture``; the test is skipped when they are missing).
"""

from __future__ import annotations

import pickle
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.fast.decode_replay import deep_diff, pickle_eq
from lab.granular import grupos as GR
from lab.granular import palos as P
from lab.granular.det.grupos import fast as FX
from lab.granular.det.grupos import predict as GP

FIXTURES = Path("/mnt/ssd2/aimpromptu/ocr/fast/p2/decode/fixtures")


@pytest.fixture(autouse=True)
def _restore_switch():
    old = GP.FAST
    yield
    GP.FAST = old


def _same(a, b):
    assert a.shape == b.shape
    if a.size:  # (an empty result: only ``find_grupo`` looks at it, for its length)
        assert a.dtype == b.dtype and a.tobytes() == b.tobytes()


@pytest.mark.parametrize("seed", range(4))
def test_runs_of_equals_numpy(seed):
    rng = np.random.default_rng(seed)
    m = rng.random((int(rng.integers(3, 60)), int(rng.integers(3, 90)))) < rng.random()
    for a, b in zip(FX.runs_of(m), P._runs_of(m)):
        _same(a, b)


@pytest.mark.parametrize("seed", range(4))
def test_peaks_equal_torch(seed):
    rng = np.random.default_rng(seed)
    m = (rng.random((int(rng.integers(3, 50)), int(rng.integers(3, 70)))) * 8).round().astype(np.float32) / 8  # many ties
    for thr in (0.0, 0.12, 0.3, 0.5, 0.625):
        GP.FAST = False
        old = GP.peaks(m, thr)
        GP.FAST = True
        assert GP.peaks(m, thr) == old


@pytest.mark.parametrize("seed", range(3))
def test_median_equals_numpy(seed):
    rng = np.random.default_rng(seed)
    for n in (1, 2, 3, 6, 7, 40):
        for dt in (np.float32, np.float64):
            a = (rng.random(n) * 300).astype(dt)
            assert FX.median(a) == float(np.median(a))
    assert FX.median([1.5, 2.25, 4.0, 9.0]) == float(np.median([1.5, 2.25, 4.0, 9.0]))


@pytest.mark.parametrize("seed", range(4))
def test_stem_run_and_palo_end_equal_python(seed):
    rng = np.random.default_rng(seed)
    pm = (rng.random((60, 40)) * (rng.random((60, 40)) < 0.5)).astype(np.float32)
    m = {"palo": pm}
    for _ in range(30):
        tip = np.array([rng.uniform(-8, 90), rng.uniform(-10, 130)])
        base = np.array([tip[0], tip[1] + rng.uniform(-60, 60)])
        t = {"tip": tip, "base": base}
        res = []
        for fast in (False, True):
            GP.FAST = fast
            r = []
            for call in (lambda: GP.palo_end(m, t), lambda: GP.stem_run(m, tip[0], tip[1], 1.0), lambda: GP.stem_run(m, tip[0], tip[1], -1.0)):
                try:
                    r.append(call())
                except ValueError:  # an empty slice: the python code raises and the compiled path leaves it to the python code
                    r.append("error")
            res.append(r)
        a, b = res
        assert a == b


def _grupo(rng, up: bool, exact: bool = True):
    """a drawn grupo: stems, a sloped beam of one to three bars, heads; -> (grey image, members)"""
    H, W = 260, 520
    img = np.full((H, W), 255, np.uint8)
    for k in range(5):  # the staff: thin lines (they set the usual line width, 3 px)
        img[150 + 24 * k:153 + 24 * k] = 0
    n = int(rng.integers(2, 6))
    xs = np.sort(rng.choice(np.arange(60, W - 60, 6), n, replace=False))
    while np.min(np.diff(xs)) < 14 and n > 2:
        xs = np.sort(rng.choice(np.arange(60, W - 60, 6), n, replace=False))
    slope = rng.uniform(-0.12, 0.12)
    y0 = int(rng.integers(60, 100))
    bars = int(rng.integers(1, 4))
    for b in range(bars):
        for x in range(xs[0] - 1, xs[-1] + 3):
            top = int(y0 + slope * (x - xs[0]) + b * 13)
            img[top:top + 7, x] = 0
    members = []
    for x in xs:
        tip = int(y0 + slope * (x - xs[0]))
        base = tip + int(rng.integers(60, 90))
        img[tip:base, x - 1:x + 2] = 0
        cv2.ellipse(img, (int(x) - 9, base), (10, 7), -20, 0, 360, 0, -1)
        members.append(GR.Member((int(x) - 2, tip, int(x) + 2, base), True, base - 7, int(rng.integers(0, bars + 1)), int(rng.integers(0, bars + 1))))
    if not up:  # flip the picture: stems and beam below, heads on top
        img = img[::-1].copy()
        members = [GR.Member((m.box[0], H - m.box[3], m.box[2], H - m.box[1]), False, H - m.y_edge, m.left, m.right) for m in members]
    for i, m in enumerate(members):
        left = (bars if exact else int(rng.integers(0, bars + 1))) if i else 0
        right = (bars if exact else int(rng.integers(0, bars + 1))) if i < len(members) - 1 else 0
        members[i] = GR.Member(m.box, m.up, m.y_edge, max(left, 1 if i else 0), max(right, 1 if i < len(members) - 1 else 0))
    return img, members


@pytest.mark.parametrize("seed", range(12))
def test_lines_and_find_grupo_equal_python(seed):
    rng = np.random.default_rng(seed)
    img, ms = _grupo(rng, up=bool(seed % 2), exact=seed % 3 != 0)
    a, b = GR.BeamImage(img), FX.beam_image(img)
    _same(a.S, b.S)
    for h in (7, 6):
        for fill in (GR.FILL_LINE, 0.8):
            for x, y in zip(GR._lines(a, ms, h, fill=fill), FX._lines(b, ms, h, 4, fill)):
                _same(x, y)
    ga, gb = GR.find_grupo(a, ms), FX.find_grupo(b, ms)
    assert ga == gb  # the dataclass compares the floats of every poly exactly
    for counts in ((1, 1), (2, 2), (3, 1)):  # the count hypotheses of one grupo ask again with other counts (the memo of the lines)
        ms2 = [GR.Member(m.box, m.up, m.y_edge, min(m.left, counts[0]) if i else 0, min(m.right, counts[1]) if i < len(ms) - 1 else 0) for i, m in enumerate(ms)]
        assert GR.find_grupo(a, ms2) == FX.find_grupo(b, ms2)


def _fixtures():
    return sorted(FIXTURES.glob("c*.pkl")) if FIXTURES.is_dir() else []


@pytest.mark.skipif(not _fixtures(), reason="no saved decode calls in " + str(FIXTURES))
@pytest.mark.parametrize("path", _fixtures(), ids=lambda p: p.name)
def test_saved_decode_calls_equal_saved_output(path):
    import torch

    torch.set_num_threads(1)
    with open(path, "rb") as f:
        rec = pickle.load(f)
    for fast in (False, True):
        GP.FAST = fast
        out = GP.decode(rec["m"], rec["img"], *rec["args"], **rec["kwargs"])
        assert deep_diff(out, rec["out"]) is None, f"FAST={fast}"
        assert pickle_eq(out, rec["out"]), f"FAST={fast}"


def test_merge_pieces_equals_python_loops():
    """``puntillos.digits.merge_pieces`` with the compiled search for the pair (fuzz: random boxes of python and numpy ints, labels or tuples of labels)"""
    import random

    from lab.granular.det.puntillos import digits as DG

    R = random.Random(3)
    old = DG.FAST
    try:
        for _ in range(400):
            cs = []
            for i in range(R.randint(0, 14)):
                x, y, w, h = R.randint(0, 80), R.randint(0, 80), R.randint(2, 40), R.randint(2, 60)
                typ = R.choice([int, np.int32, np.int64])
                cs.append((typ(x), typ(y), typ(x + w), typ(y + h), R.choice([i + 1, (i + 1,)])))
            DG.FAST = False
            a = DG.merge_pieces(list(cs))
            DG.FAST = True
            b = DG.merge_pieces(list(cs))
            assert deep_diff(a, b) is None
    finally:
        DG.FAST = old


# ------------------------------------------------------------------------------------------------ the other decoders (09 task 2.4, follow-up B) and the GPU mean (A)


@pytest.mark.parametrize("seed", range(4))
def test_keep_peaks_and_neg_pool_equal_torch(seed):
    import torch
    import torch.nn.functional as F

    rng = np.random.default_rng(seed)
    heat = (rng.random((int(rng.integers(1, 7)), int(rng.integers(3, 40)), int(rng.integers(3, 50)))) * 8).round().astype(np.float32) / 8  # many ties
    for ms in (0.05, 0.12, 0.3):
        old = (F.max_pool2d(torch.from_numpy(heat)[None], 3, 1, 1)[0].numpy() == heat) & (heat >= ms)
        assert np.array_equal(FX.keep_peaks(heat, ms), old)
        assert np.array_equal(FX.keep_peaks(heat[0], ms), old[0])
        assert np.array_equal(np.nonzero(FX.keep_peaks(heat, ms)), np.nonzero(old))  # the same order
    h2 = heat[:2] if heat.shape[0] >= 2 else np.concatenate([heat, heat])
    old = F.max_pool2d(torch.from_numpy(h2).max(0)[0][None, None], 5, 1, 2)[0, 0].numpy()
    _same(FX.neg_pool(h2), old)
    assert FX.keep_peaks(heat.astype(np.float64), 0.1) is None  # not float32: torch runs


@pytest.mark.parametrize("seed", range(6))
def test_sets_in_equals_python_loops(seed):
    from lab.granular.fix.pentagramas import detect as D

    rng = np.random.default_rng(seed)
    old = D.FAST
    try:
        for _ in range(25):
            base = rng.uniform(20, 300)
            sp = rng.uniform(11, 30)
            ys = list(base + sp * np.arange(5) + rng.normal(0, 0.4, 5))
            ys += list(rng.uniform(0, 600, int(rng.integers(0, 14))))
            ys = sorted(float(v) for v in ys)
            cands = [(y, int(rng.integers(2, 6))) for y in ys]
            fcol = rng.random(700).astype(np.float32) if seed % 2 else None
            for four in (True, False):
                D.FAST = False
                a = D._sets_in(cands, 700, four=four, fcol=fcol)
                D.FAST = True
                b = D._sets_in(cands, 700, four=four, fcol=fcol)
                assert deep_diff(a, b) is None
    finally:
        D.FAST = old


@pytest.mark.parametrize("seed", range(5))
def test_line_thickness_equals_python_loops(seed):
    from lab.granular import tiles as T

    rng = np.random.default_rng(seed)
    H, W = 160, 400
    ink = np.zeros((H, W), bool)
    staves = []
    for s in range(2):
        top = 30 + 70 * s
        cols = []
        for k in range(5):
            y = np.full(W, float(top + 6 * k)) + rng.normal(0, 0.2, W)
            y[rng.random(W) < 0.1] = np.nan
            if s == 1:
                y[:50] = np.nan
            cols.append(y)
            for x in range(W):
                if not np.isnan(y[x]):
                    r = int(round(y[x]))
                    ink[r - int(rng.integers(0, 3)):r + int(rng.integers(1, 4)), x] = True
        staves.append(cols)
    old = T.FAST
    try:
        T.FAST = False
        a = T.line_thickness(ink, staves)
        T.FAST = True
        b = T.line_thickness(ink, staves)
    finally:
        T.FAST = old
    assert type(a) is type(b) and a == b


def test_ledger_response_equals_scipy():
    from lab.granular.det.figuras import ink as I

    rng = np.random.default_rng(2)
    for _ in range(20):
        H, W = int(rng.integers(120, 260)), int(rng.integers(120, 260))
        ik = I.Ink.__new__(I.Ink)
        ik.H, ik.W = H, W
        ik.inkf = (255.0 - rng.integers(0, 256, (H, W)).astype(np.float32) * (rng.random((H, W)) < 0.3)).astype(np.float32)
        x = float(rng.uniform(20, W - 20))
        sp = float(rng.uniform(16, 28))
        y0 = float(rng.uniform(15, H / 2))
        y1 = y0 + float(rng.uniform(5, 40))
        hw = None if rng.random() < 0.5 else float(rng.uniform(5, 20))
        old = I.FAST
        try:
            I.FAST = False
            a = ik.ledger_response(x, sp, y0, y1, hw)
            I.FAST = True
            b = ik.ledger_response(x, sp, y0, y1, hw)
        finally:
            I.FAST = old
        for u, v in zip(a, b):
            _same(u, v)


@pytest.mark.skipif(not __import__("torch").cuda.is_available() or not Path("/mnt/ssd2/aimpromptu/ocr/models/det/grupos/g234/ensemble.json").is_file(), reason="needs the GPU and the grupos weights")
def test_raw_gpu_mean_equals_numpy_mean():
    rng = np.random.default_rng(0)
    img = np.full((190, 520), 255, np.uint8)
    for _ in range(40):
        x, y = int(rng.integers(5, 500)), int(rng.integers(5, 170))
        img[y:y + 3, x:x + int(rng.integers(5, 60))] = 0
        img[y:y + int(rng.integers(10, 40)), x:x + 2] = 0
    det = GP.Detector(GP.weights_of("g234"), "cuda")
    GP.GPU_MEAN = False
    a = det.raw(img)
    GP.GPU_MEAN = True
    b = det.raw(img)
    assert a["shape"] == b["shape"]
    for k in a:
        if k != "shape":
            _same(a[k], b[k])
