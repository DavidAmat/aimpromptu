"""Subphase 3B.3.1 rules of the detectors (``lab/granular/det``): the hairline that is no palo, the third stroke of a palo, the second pass of Alteraciones at 1.35 x (synthetic images, no weights)."""
import cv2
import numpy as np
import pytest

from lab.granular.det.claves import rules as CR
from lab.granular.det.figuras import assemble as A, ink as I, read as RD, readnet as RN


def _staff(W=400, top=60, sp=24.0):
    cols = np.stack([np.full(W, top + k * sp, np.float32) for k in range(5)])
    return CR.Staff(cols, "treble", "U")


def _page(staff, h=420, w=400, line=3):
    img = np.full((h, w), 255, np.uint8)
    for k in range(5):
        y = int(staff.cols[k, 0]); img[y - line // 2:y - line // 2 + line, :] = 0
    return img


def _hollow_head(img, cx, cy):
    cv2.ellipse(img, (cx, cy), (19, 11), -20, 0, 360, 0, 4)   # an open head as wide as a redonda (38 px): a ring with a white middle


# ------------------------------------------------------------------------------------------------ the hairline: a barline against a chord of redondas is no palo
def test_hairline_is_no_palo_of_hollow_heads():
    st = _staff(); img = _page(st)
    heads = [(150, 110), (150, 134)]
    for cx, cy in heads: _hollow_head(img, cx, cy)
    img[40:150, 166:168] = 150   # a light, thin line beside the heads: well under a staff line's ink
    ic = I.Ink(img, [st]); hb = [[cx - 19, cy - 12, cx + 19, cy + 12] for cx, cy in heads]
    assert ic.line_weight() > 1.5
    assert A.hairline(ic, [165.0, 40.0, 169.0, 150.0], hb)
    img2 = img.copy(); img2[40:150, 165:169] = 0   # the same place with a real stem (4 px of black)
    ic2 = I.Ink(img2, [st])
    assert not A.hairline(ic2, [165.0, 40.0, 169.0, 150.0], hb)


def test_hairline_never_touches_a_blanca():
    st = _staff(); img = _page(st)
    cv2.ellipse(img, (150, 110), (16, 11), -20, 0, 360, 0, 4)   # an open head of a blanca: 32 px wide
    img[40:110, 164:166] = 150
    ic = I.Ink(img, [st])
    assert not A.hairline(ic, [163.0, 40.0, 167.0, 110.0], [[134, 98, 166, 122]])


def test_hairline_never_touches_a_filled_head():
    st = _staff(); img = _page(st)
    cv2.ellipse(img, (150, 110), (14, 11), -20, 0, 360, 0, -1)
    img[40:110, 164:166] = 150
    ic = I.Ink(img, [st])
    assert not A.hairline(ic, [163.0, 40.0, 167.0, 110.0], [[134, 98, 166, 122]])


def test_units_gives_a_hairline_chord_no_palo():
    st = _staff(); img = _page(st)
    heads = [(150, 110), (150, 134)]
    for cx, cy in heads: _hollow_head(img, cx, cy)
    img[40:150, 166:168] = 150
    ic = I.Ink(img, [st]); hb = [[cx - 19.0, cy - 12.0, cx + 19.0, cy + 12.0] for cx, cy in heads]
    G = {"cabezas": [{"box": b, "score": 0.9} for b in hb], "palos": [{"box": [165.0, 40.0, 169.0, 150.0], "score": 0.8, "up": True}], "grupos": []}
    cands, small, dropped = A.units(img, [st], G, ic)
    assert len(cands) == 1 and cands[0]["palo"] is None and len(cands[0]["heads"]) == 2   # one chord of redondas, the line is dropped with its reason
    assert any(d.get("rule") == "hairline-barline" for d in dropped)


# ------------------------------------------------------------------------------------------------ the strokes of a palo
def _palo_with_strokes(n):
    st = _staff(); img = _page(st, h=520)
    img[300:420, 200:204] = 0   # a down palo, tip at y=420
    for k in range(n):
        y = 420 - 14 * k
        pts = np.array([[204, y - 6], [222, y - 14], [222, y - 9], [204, y]], np.int32); cv2.fillPoly(img, [pts], 0)
    cv2.ellipse(img, (190, 295), (14, 10), -20, 0, 360, 0, -1)
    return st, img


@pytest.mark.parametrize("n", [1, 2, 3])
def test_stroke_count(n):
    st, img = _palo_with_strokes(n); ic = I.Ink(img, [st])
    cnt, res = RD.stroke_count(ic, [200.0, 300.0, 204.0, 420.0], False, [[176, 285, 206, 306]])
    assert cnt == n


def test_recount_moves_two_to_three_only_with_the_ink():
    st, img = _palo_with_strokes(3); ic = I.Ink(img, [st])
    c = {"palo": [200.0, 300.0, 204.0, 420.0], "up": False, "heads": [[176, 285, 206, 306]]}
    g = np.array([0.0, 0.1, 0.8, 0.1, 0.0, 0.0])
    out = RN.NetReader.recount(ic, c, g, [0.0])
    assert int(np.argmax(out[:5])) in (2, 3)   # moved to 3 only when the flag spans 2.7 spaces: a box this small stays
    st2, img2 = _palo_with_strokes(2); ic2 = I.Ink(img2, [st2])
    assert int(np.argmax(RN.NetReader.recount(ic2, c, g, [0.0])[:5])) == 2
    assert int(np.argmax(RN.NetReader.recount(ic, c, np.array([0.0, 0.8, 0.1, 0.1, 0.0, 0.0]), [0.0])[:5])) == 1   # only a 2 is moved
    assert int(np.argmax(RN.NetReader.recount(ic, c, g, [0.9])[:5])) == 2   # a hollow head has no ganchos


# ------------------------------------------------------------------------------------------------ Alteraciones: the second pass at 1.35 x
def test_second_pass_replaces_small_signs_only(monkeypatch):
    from lab.granular.det.alteraciones import predict as P
    st = _staff(); img = np.full((300, 400), 255, np.uint8); sp = 24.0; z = P.ENL
    box = lambda x, y, h: [x * z, y * z, (x + 0.6 * sp * h / 3) * z, (y + h * sp) * z]   # boxes in the pixels of the ENLARGED image: h = height in spaces
    big = [{"box": box(50, 80, 2.0), "cls": 0, "score": 0.9},     # small, nobody saw it: added
           {"box": box(150, 80, 3.0), "cls": 0, "score": 0.9},    # normal: the first pass's business
           {"box": box(250, 80, 2.0), "cls": 0, "score": 0.9},    # small, on a small candidate of the first pass: replaces it
           {"box": box(300, 80, 2.0), "cls": 5, "score": 0.9},    # a class of an armadura: never
           {"box": box(350, 80, 2.0), "cls": 0, "score": 0.9}]    # small, on a NORMAL candidate of the first pass: the first pass has the say
    monkeypatch.setattr(P, "predict_maps", lambda *a, **k: big)
    first = [{"box": [250.0, 80.0, 262.0, 130.0], "cls": 0, "score": 0.2},      # small (2.1 spaces)
             {"box": [350.0, 80.0, 372.0, 152.0], "cls": 0, "score": 0.9},      # normal (3 spaces)
             {"box": [200.0, 80.0, 212.0, 130.0], "cls": 5, "score": 0.9}]
    out = P.second_pass(None, img, "cpu", 6_000_000, False, 0.05, first, [st])
    got = sorted((round(p["box"][0]), bool(p.get("enl"))) for p in out)
    assert got == [(50, True), (200, False), (250, True), (350, False)]


# ------------------------------------------------------------------------------------------------ Octavas: a line that runs into the end of its staff is open
def test_open_ends():
    from lab.granular.det.octavas import predict as OP
    cols = np.stack([np.full(500, 60 + k * 24.0, np.float32) for k in range(5)]); st = CR.Staff(cols, "treble", "U")   # x1 = 499
    mk = lambda x1, hook: {"has_end": True, "hook": hook, "pentagrama": 0, "linea": [100.0, 40.0, x1, 50.0]}
    p = OP.open_ends({"octavas": [mk(490.0, False), mk(480.0, False), mk(440.0, False), mk(496.0, True), mk(480.0, True), {**mk(490.0, False), "has_end": False}, {**mk(490.0, False), "pentagrama": None}]}, [st])
    assert [o["has_end"] for o in p["octavas"]] == [False, False, True, False, True, False, True]
