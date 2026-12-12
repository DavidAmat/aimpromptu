"""Tests of ``lab/granular/det/check_grupos.py`` (the rule of README section 2.1) and of the fix of the polys of the Grupos detector (``palo_polys``, ``split_by_polys``,
``staffs``) on made-up cases: two pentagramas, beams and palos drawn by hand. No GPU, no weights."""

import numpy as np

from lab.granular.det import check_grupos as C
from lab.granular.det.grupos import predict as P
from lab.granular.det.grupos.staffs import Staffs

SP = 24.0
H, W = 640, 700
# two pentagramas: lines at y 100..196 and 400..496 (24 px apart)
STAFFS = Staffs([[(0, 100 + 24 * k, W, 100 + 24 * k) for k in range(5)], [(0, 400 + 24 * k, W, 400 + 24 * k) for k in range(5)]])


def _ink(bars, palos):
    """A grey image: ink for the bars (x0, x1, y0, y1) and the palos (x, y0, y1)."""
    img = np.full((H, W), 255, np.uint8)
    for x0, x1, y0, y1 in bars:
        img[y0:y1, x0:x1] = 0
    for x, y0, y1 in palos:
        img[y0:y1, x - 2:x + 2] = 0
    return img


def _poly(x0, x1, y0, y1, level=1):
    return {"level": level, "stub": False, "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _member(x, y0, y1, up, heads):
    return {"palo": [x - 2, y0, x + 2, y1], "up": up, "heads": heads, "left": 0, "right": 1, "figure": 8}


def _grupo(polys, members):
    return {"polys": polys, "members": members, "refused": ""}


def _codes(g, ink, staffs=STAFFS):
    return {c for c, _ in C.check_grupo(g, (ink < C.INK).astype(np.uint8), staffs)}


# the grupo of the first pentagramma: three palos up, the beam above them at y 40..54, heads in the pentagrama
HEADS1 = [[[x - 14, 120, x + 2, 134]] for x in (100, 200, 300)]
BARS = [(98, 302, 40, 54), (98, 302, 400 - 100 + 20, 400 - 100 + 34)]  # second bar: the beam of another grupo at y 320..334
PALOS = [(100, 54, 130), (200, 54, 130), (300, 54, 130)]


def _members():
    return [_member(x, 40, 130, True, h) for (x, _, _), h in zip(PALOS, HEADS1)]


def test_a_good_grupo_has_no_failure():
    ink = _ink(BARS[:1], PALOS)
    assert _codes(_grupo([_poly(98, 302, 40, 54)], _members()), ink) == set()


def test_poly_of_another_pentagrama_is_a_b_d_failure():
    ink = _ink(BARS, PALOS)
    g = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 320, 334)], _members())  # the old fallback: every beam in the x range
    assert {"a", "b", "d"} <= _codes(g, ink) or {"a", "b"} <= _codes(g, ink)
    # the second poly lies inside the five lines of no pentagrama here (y 320..334): only a and b; put it inside the second pentagrama and d fires too
    ink2 = _ink([(98, 302, 40, 54), (98, 302, 440, 454)], PALOS)
    g2 = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 440, 454)], _members())
    assert {"a", "b", "d"} <= _codes(g2, ink2)


def test_white_between_polys_is_measured_on_the_palo_columns():
    ink = _ink([(98, 302, 40, 54), (98, 302, 80, 94)], PALOS)
    far = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 80, 94)], _members())  # 26 px of white
    assert "b" in _codes(far, ink)
    near = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 62, 76, 2)], _members())  # 8 px
    ink3 = _ink([(98, 302, 40, 54), (98, 302, 62, 76)], PALOS)
    assert "b" not in _codes(near, ink3)


def test_inclined_beam_is_not_white():
    pts = [[98, 100], [302, 60], [302, 74], [98, 114]]
    ink = _ink([], [])
    import cv2

    cv2.fillPoly(ink, [np.array(pts, np.int32)], 0)
    for x in (100, 200, 300):
        ink[60 + int((300 - x) * 0.2):130, x - 2:x + 2] = 0
    g = _grupo([{"level": 1, "stub": False, "points": pts}], [_member(x, 60 + int((300 - x) * 0.2), 130, True, h) for x, h in zip((100, 200, 300), HEADS1)])
    assert _codes(g, ink) == set()


def test_palo_that_touches_no_poly_is_c():
    ink = _ink([(98, 202, 40, 54)], [(100, 54, 130), (200, 54, 130), (300, 54, 130)])
    g = _grupo([_poly(98, 202, 40, 54)], _members())  # the third palo has no beam
    assert "c" in _codes(g, ink)


def test_box_much_taller_than_the_pack_is_e():
    ink = _ink([(98, 302, 40, 54), (98, 302, 100, 114)], PALOS + [(100, 54, 114)])
    g = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 100, 114, 2)], _members())  # 46 px of white would be b; keep the pack within 14 px with a middle bar
    ink = _ink([(98, 302, 40, 54), (98, 302, 66, 80), (98, 302, 92, 106)], PALOS + [(100, 54, 106), (200, 54, 106)])
    g = _grupo([_poly(98, 302, 40, 54), _poly(98, 302, 66, 80, 2), _poly(98, 302, 92, 106, 3)], _members())
    assert "e" not in _codes(g, ink)  # a pack of three bars is a pack
    # a pack whose polys drift: the first bar flat, the last one far down on the right: the pack is as tall as its bbox; a step is not a pack of one slope
    g2 = _grupo([_poly(98, 202, 40, 54), {"level": 1, "stub": False, "points": [[200, 54], [302, 120], [302, 134], [200, 68]]}], _members())
    ink2 = _ink([(98, 202, 40, 54)], PALOS)
    assert "e" in _codes(g2, ink2) or "b" in _codes(g2, ink2) or "a" in _codes(g2, ink2)


def test_shared_grupo_needs_a_common_poly():
    # heads in both pentagramas: the palos of pentagrama 1 reach one beam, the palos of pentagrama 2 another: not shared
    heads2 = [[[x - 14, 420, x + 2, 434]] for x in (500, 600)]
    ink = _ink([(98, 302, 40, 54), (498, 602, 330, 344)], PALOS + [(500, 330, 430), (600, 330, 430)])
    ms = _members() + [_member(500, 330, 430, False, heads2[0]), _member(600, 330, 430, False, heads2[1])]
    g = _grupo([_poly(98, 302, 40, 54), _poly(498, 602, 330, 344)], ms)
    assert "d" in {c for c, _ in C.check_grupo(g, (ink < C.INK).astype(np.uint8), STAFFS)}
    # one beam that both reach (palos up and down from it): shared
    ink2 = _ink([(98, 602, 330, 344)], [(100, 250, 344), (200, 250, 344), (300, 250, 344), (500, 330, 430), (600, 330, 430)])
    ms2 = [_member(x, 250, 344, True, h) for x, h in zip((100, 200, 300), HEADS1)] + [_member(500, 330, 430, False, heads2[0]), _member(600, 330, 430, False, heads2[1])]
    g2 = _grupo([_poly(98, 602, 330, 344)], ms2)
    assert "d" not in _codes(g2, ink2)


def test_staffs_of_a_point():
    assert STAFFS.of_point(50, 130) == 0 and STAFFS.of_point(50, 420) == 1
    assert STAFFS.inside(50, 440) == [1] and STAFFS.inside(50, 300) == []


# ---------------------------------------------------------------- the fix


def _decoded(mask, tips):
    ms = [{"k": i, "heads": [], "left": 0, "right": 1, "up": True} for i in range(len(tips))]
    T = [{"tip": np.array([x, y], float), "base": np.array([x, y + 80], float)} for x, y in tips]
    return ms, T


def test_palo_polys_keeps_only_the_beams_its_palos_touch():
    bm = np.zeros((H, W), np.uint8)
    bm[40:54, 98:302] = 1  # the grupo's beam
    bm[330:344, 98:302] = 1  # the beam of another pentagrama in the same x range
    ms, T = _decoded(bm, [(100, 40), (200, 40), (300, 40)])
    bars = P.palo_polys(bm, ms, T)
    assert len(bars) == 1
    own, poly = bars[0]
    assert own == {0, 1, 2} and not poly["stub"]
    ys = [p[1] for p in poly["points"]]
    assert 38 <= min(ys) <= 42 and 52 <= max(ys) <= 56
    # the old fallback took both
    assert len(P.polys_from_mask(bm[::2, ::2].astype(np.float32), [100, 200, 300])) == 2


def test_palo_polys_one_parallelogram_per_bar_and_stubs():
    bm = np.zeros((H, W), np.uint8)
    bm[40:54, 98:302] = 1
    bm[60:74, 98:202] = 1  # a second bar between the first two palos only
    bm[60:74, 200:226] = 1  # a stub that hangs from the second palo
    ms, T = _decoded(bm, [(100, 40), (200, 40), (300, 40)])
    bars = P.palo_polys(bm, ms, T)
    assert len(bars) == 2  # the second bar and the stub are one piece (they touch): it joins palos 0 and 1
    assert any(own == {0, 1} for own, _ in bars)


def test_palo_polys_drops_a_foreign_pentagrama_bar_with_staffs():
    bm = np.zeros((H, W), np.uint8)
    bm[440:454, 98:302] = 1  # inside the second pentagrama
    ms, T = _decoded(bm, [(100, 440), (200, 440), (300, 440)])
    for mm in ms:
        mm["heads"] = [[90, 120, 100, 134]]  # heads in the first pentagrama
    head_st = lambda hb: [STAFFS.of_point(0.5 * (h[0] + h[2]), 0.5 * (h[1] + h[3])) for h in hb]  # noqa: E731
    assert P.palo_polys(bm, ms, T, head_st, STAFFS) == []
    assert len(P.palo_polys(bm, ms, T)) == 1  # the palo rule alone keeps it (its palos do touch it)


def test_split_by_polys_cuts_where_no_bar_is_shared():
    bars = [({0, 1}, {}), ({2, 3, 4}, {})]
    assert P.split_by_polys(5, bars) == [[0, 1], [2, 3, 4]]
    assert P.split_by_polys(3, [({0}, {})]) == []  # a stub alone is no grupo


def test_closed_image_fills_small_white_gaps():
    img = np.full((60, 20), 255, np.uint8)
    img[:20] = 0
    img[24:] = 0  # a 4-row white gap (the stem broken from its beam)
    assert (P._closed(img)[20:24] == 0).all() and (P._closed(img)[:20] == 0).all()
    img2 = np.full((60, 20), 255, np.uint8)
    img2[:20] = 0
    img2[25:] = 0  # a 5-row white gap stays
    assert (P._closed(img2)[20:25] == 255).all()
