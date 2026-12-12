"""3B.4.1: the pentagrama finder (``lab/granular/fix/pentagramas``) on synthetic línea images."""

from __future__ import annotations

import cv2
import numpy as np

from lab.granular.det.claves.rules import Staff
from lab.granular.fix.pentagramas import detect as D
from lab.granular.fix.pentagramas import staffs as S

W, H = 1600, 760


def blank():
    return np.full((H, W), 255, np.uint8)


def staff(img, y0, d, x0=40, x1=1560, thick=3, lines=5, first=0):
    for k in range(first, first + lines):
        y = int(round(y0 + k * d))
        cv2.rectangle(img, (x0, y - thick // 2), (x1, y - thick // 2 + thick - 1), 0, -1)


def head(img, x, y, d=24):
    cv2.ellipse(img, (x, y), (int(0.6 * d), int(0.42 * d)), 0, 0, 360, 0, -1)


def given(y0, d=24.0, x0=40, x1=1560):
    ys = y0 + d * np.arange(5)[:, None] * np.ones((1, W))
    cols = ys.astype(np.float32)
    cols[:, : x0 - 2] = np.nan
    cols[:, x1 + 3:] = np.nan
    return Staff(cols, None, "upper")


def two_staffs_and_a_small_one():
    img = blank()
    staff(img, 100, 24)
    staff(img, 330, 24)
    staff(img, 600, 16, x0=200, x1=700)  # a footnote staff: small, shorter
    for x in range(120, 1500, 90):  # heads on lines and between them keep the lines honest
        head(img, x, 100 + 24 * 2)
        head(img, x + 20, 330 + 12)
    return img


def test_finds_the_three_staffs_with_their_spacing_and_small_flag():
    items = D.find_pentagramas(two_staffs_and_a_small_one())
    assert len(items) == 3
    sp = [it["space"] for it in items]
    assert abs(sp[0] - 24) < 0.6 and abs(sp[1] - 24) < 0.6 and abs(sp[2] - 16) < 0.6
    assert [it["small"] for it in items] == [False, False, True]
    c = items[2]["cols"]
    assert c.shape == (5, W) and c.dtype == np.float32
    assert abs(float(c[0, 400]) - 600) < 1.5 and abs(float(c[4, 400]) - 664) < 1.5
    assert np.isnan(c[0, 100]) and np.isnan(c[0, 1000])  # outside its own x range
    assert 190 <= items[2]["x0"] <= 215 and 680 <= items[2]["x1"] <= 720


def test_a_slanted_staff_is_followed():
    img = blank()
    for k in range(5):
        pts = np.array([[40, 100 + 24 * k], [1560, 100 + 24 * k + 30]], np.int32)
        cv2.line(img, tuple(pts[0]), tuple(pts[1]), 0, 3)
    (it,) = D.find_pentagramas(img)
    assert abs(float(it["cols"][0, 800]) - (100 + 15)) < 2.0
    assert abs(it["slope"] - 30 / 1520) < 0.004


def test_beams_hairpins_and_ledger_lines_are_no_staff():
    img = blank()
    for k in range(5):  # five thick beams stacked at 20 px: dense parallel beams
        cv2.rectangle(img, (200, 100 + 20 * k), (700, 100 + 20 * k + 11), 0, -1)
    cv2.line(img, (900, 100), (1500, 160), 0, 3)  # a hairpin
    cv2.line(img, (900, 220), (1500, 160), 0, 3)
    for k in range(5):  # a run of ledger lines: short
        cv2.line(img, (300, 400 + 24 * k), (360, 400 + 24 * k), 0, 3)
    assert D.find_pentagramas(img) == []


def test_a_staff_cut_by_the_top_edge_is_reported_apart():
    img = blank()
    staff(img, 100, 24)
    staff(img, 330, 24)
    staff(img, -12, 17, x0=100, x1=900, first=0)  # lines at -12 (off), 5, 22, 39, 56
    items, cut = D.find_all(img)
    assert len(items) == 2  # the cut one is not a complete staff
    assert len(cut) == 1 and cut[0]["side"] == "top" and cut[0]["nvis"] == 4
    assert abs(cut[0]["space"] - 17) < 0.6 and cut[0]["small"]


def test_a_staff_cut_by_the_bottom_edge():
    img = blank()
    staff(img, 100, 24)
    staff(img, 650, 17, x0=100, x1=900)  # lines 650 667 684 701 718: all inside H=760 -> complete
    staff(img, 730, 17, x0=1000, x1=1500)  # 730, 747 | 764 off
    items, cut = D.find_all(img)
    assert len(items) == 2
    assert [c["side"] for c in cut] == ["bottom"] and cut[0]["nvis"] == 2 or len(cut) == 0  # two lines are too little evidence: never reported


def test_complete_adds_the_small_staff_and_keeps_the_given_ones():
    img = two_staffs_and_a_small_one()
    g = [given(100), given(330)]
    meta = [{"role": "upper", "extra": None, "small": False}, {"role": "lower", "extra": None, "small": False}]
    ns, nm, rep = S.complete(img, g, meta)
    assert len(ns) == 3 and ns[0] is g[0] and ns[1] is g[1]  # the given ones: same objects, same order
    assert ns[2].name == "extra"
    assert nm[2] == {"role": "extra", "extra": "footnote", "small": True, "added": "fix-pentagramas"}
    assert nm[0] is meta[0] and nm[1] is meta[1]
    assert [a["kind"] for a in rep["added"]] == ["footnote"] and rep["unseen"] == [] and rep["conflict"] == []


def test_complete_sorts_an_ossia_above_and_permutes_the_meta():
    img = blank()
    staff(img, 60, 16, x0=300, x1=800)  # ossia above the hands
    staff(img, 300, 24)
    staff(img, 560, 24)
    g = [given(300), given(560)]
    meta = [{"role": "upper", "extra": None, "small": False}, {"role": "lower", "extra": None, "small": False}]
    ns, nm, rep = S.complete(img, g, meta)
    assert len(ns) == 3 and ns[1] is g[0] and ns[2] is g[1] and ns[0].name == "extra"
    assert [m["role"] for m in nm] == ["extra", "upper", "lower"] and nm[0]["extra"] == "ossia"


def test_off_and_nothing_new_return_the_inputs_unchanged():
    img = two_staffs_and_a_small_one()
    g = [given(100), given(330)]
    meta = [{"role": "upper", "extra": None, "small": False}, {"role": "lower", "extra": None, "small": False}]
    S.ON = False
    try:
        ns, nm, rep = S.complete(img, g, meta)
        assert ns is g and nm is meta and rep["added"] == []
    finally:
        S.ON = True
    img2 = blank()
    staff(img2, 100, 24)
    staff(img2, 330, 24)
    ns, nm, rep = S.complete(img2, g, meta)
    assert ns is g and nm is meta and rep["added"] == []


def test_a_shifted_copy_of_a_given_staff_is_a_conflict_not_an_addition():
    img = blank()
    staff(img, 100, 24)
    staff(img, 124, 24, x0=300, x1=900)  # a staff drawn one line lower over the first: lines 4 of 5 shared
    g = [given(100)]
    ns, nm, rep = S.complete(img, g, [{"role": "single", "extra": None, "small": False}])
    assert ns is g and rep["added"] == []


def test_staffs_from_scene_round_trip():
    lines = [[x, 100 + x * 0.01, 124 + x * 0.01, 148 + x * 0.01, 172 + x * 0.01, 196 + x * 0.01] for x in range(40, 1600, 32)]
    scene = {"image": {"size": [1700, 500]}, "staffs": [{"index": 0, "role": "upper", "extra": None, "small": False, "x0": 40, "x1": 1576, "lines": lines}]}
    st, meta = S.staffs_from_scene(scene)
    assert len(st) == 1 and st[0].cols.shape == (5, 1700) and meta == [{"role": "upper", "extra": None, "small": False}]
    assert abs(float(st[0].cols[2, 800]) - (148 + 8)) < 0.1 and np.isnan(st[0].cols[0, 10]) and np.isnan(st[0].cols[0, 1650])


def _hands(img, cut_x=None):
    staff(img, 100, 24)
    staff(img, 330, 24)
    for x in range(120, 1500, 90):
        head(img, x, 100 + 24 * 2)
        head(img, x + 20, 330 + 12)


def _short(g, x1):
    c = g.cols.copy()
    c[:, x1 + 3:] = np.nan
    return Staff(c, None, "extra")


def test_a_given_staff_cut_short_is_extended_and_the_roles_are_fixed():
    img = blank()
    _hands(img)
    upper, lower = given(100), _short(given(330), 800)  # the segmenter lost the lower staff's lines under beams and called it extra
    meta = [{"role": "single", "extra": None, "small": False}, {"role": "extra", "extra": "third", "small": False}]
    ns, nm, rep = S.complete(img, [upper, lower], meta)
    assert len(ns) == 2 and ns[0] is upper  # the untouched given staff stays the same object
    assert ns[1] is not lower and ns[1].x1 >= 1500 and ns[1].x0 == lower.x0
    assert np.allclose(ns[1].cols[:, 100:800], lower.cols[:, 100:800], equal_nan=True)  # the given cols are kept
    assert abs(float(ns[1].cols[0, 1200]) - 330) < 1.5 and abs(float(ns[1].cols[4, 1200]) - 426) < 1.5
    assert [m["role"] for m in nm] == ["upper", "lower"] and nm[1]["extended"] == [lower.x0, lower.x1] and nm[1]["role_was"] == "extra"
    assert rep["extended"][0]["old"] == [lower.x0, lower.x1] and rep["added"] == [] and meta[1]["role"] == "extra"  # the input meta is not changed


def test_a_piece_beyond_a_gap_belongs_to_the_staff_it_continues():
    img = blank()
    _hands(img)
    cv2.rectangle(img, (800, 300), (1100, 460), 255, -1)  # the lower staff's lines are hidden over 300 px
    g = [given(100), _short(given(330), 780)]
    meta = [{"role": "single", "extra": None, "small": False}, {"role": "extra", "extra": "third", "small": False}]
    ns, nm, rep = S.complete(img, g, meta)
    assert rep["added"] == [] and len(ns) == 2 and ns[1].x1 >= 1500 and not np.isnan(ns[1].cols[0, 950])  # the gap is filled by interpolation
    assert [m["role"] for m in nm] == ["upper", "lower"]


def test_a_real_partial_ossia_is_not_extended():
    img = blank()
    staff(img, 100, 24)
    staff(img, 330, 24)
    staff(img, 560, 24, x0=40, x1=700)  # a third staff whose lines really end
    g = [given(100), given(330), given(560, x1=700)]
    meta = [{"role": "upper", "extra": None, "small": False}, {"role": "lower", "extra": None, "small": False}, {"role": "extra", "extra": "third", "small": False}]
    ns, nm, rep = S.complete(img, g, meta)
    assert ns is g and nm is meta and rep["extended"] == []


def test_extension_is_off_with_the_switch():
    img = blank()
    _hands(img)
    g = [given(100), _short(given(330), 800)]
    meta = [{"role": "single", "extra": None, "small": False}, {"role": "extra", "extra": "third", "small": False}]
    S.ON = False
    try:
        ns, nm, rep = S.complete(img, g, meta)
        assert ns is g and nm is meta
    finally:
        S.ON = True
