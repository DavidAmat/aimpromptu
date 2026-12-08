"""Tests of `lab/ocrs/layer1_staff.py` on synthetic drawn staffs (24 px per staff space): the five lines refit onto the ink (offset, skew, beams and
heads on the lines), the ledger lines found beside a head and the place counted from them, the pentagrama of a head between two pentagramas, and
the foreign staves (a footnote example) found on the ink."""
from __future__ import annotations

import cv2
import numpy as np

from lab.ocrs import layer1_staff as L1

SP = 24.0
W, H = 1000, 760


def blank():
    return np.full((H, W), 255, np.uint8)


def draw_staff(img, top, x0=20, x1=W - 20, skew=0.0, sp=SP, thick=2):
    """Five lines whose top line is at y = `top` at the left; `skew` = how many staff spaces the lines go down over the width. -> truth lines
    (yl, yr) as drawn."""
    yl = [top + k * sp for k in range(5)]
    yr = [y + skew * sp for y in yl]
    for a, b in zip(yl, yr):
        cv2.line(img, (x0, int(round(a))), (x1, int(round(b))), 0, thick)
    return yl, yr


def seg(yl, yr, off=0.0, x0=20, x1=W - 20, sp=SP):
    """The segmenter's staff (dict) = the drawn one moved `off` spaces down."""
    return {"x0": float(x0), "x1": float(x1), "yl": [y + off * sp for y in yl], "yr": [y + off * sp for y in yr], "role": "upper"}


def head(img, x, y, w=26, h=18):
    cv2.ellipse(img, (int(x), int(round(y))), (w // 2, h // 2), -20, 0, 360, 0, -1)


def ledger(img, x, y, half=1.15 * SP):
    cv2.line(img, (int(x - half), int(round(y))), (int(x + half), int(round(y))), 0, 2)


def y_at(yl, yr, x, x0=20, x1=W - 20):
    t = (x - x0) / (x1 - x0)
    return [a + (b - a) * t for a, b in zip(yl, yr)]


def test_refit_removes_an_offset():
    img = blank()
    yl, yr = draw_staff(img, 300)
    for off in (-0.3, -0.15, 0.2, 0.3):
        s, inf = L1.refit_staff(L1.to_ink(img), seg(yl, yr, off))
        assert inf.ok
        assert max(abs(a - b) for a, b in zip(s["yl"], yl)) < 0.06 * SP
        assert max(abs(a - b) for a, b in zip(s["yr"], yr)) < 0.06 * SP


def test_refit_follows_a_skew():
    img = blank()
    yl, yr = draw_staff(img, 300, skew=0.3)
    s, inf = L1.refit_staff(L1.to_ink(img), seg(yl, [y - 0.3 * SP for y in yr], 0.0))  # the segmenter's lines are flat
    assert abs(inf.slope_sp - 0.3) < 0.08
    assert max(abs(a - b) for a, b in zip(s["yr"], yr)) < 0.08 * SP
    assert max(abs(a - b) for a, b in zip(s["yl"], yl)) < 0.08 * SP


def test_refit_ignores_beams_heads_stems_and_text_on_the_lines():
    img = blank()
    yl, yr = draw_staff(img, 300)
    cv2.rectangle(img, (200, 270), (480, 282), 0, -1)  # a beam across the lines
    for x in range(520, 760, 30):  # heads on the lines, stems
        head(img, x, 300 + (x % 4) * SP)
        cv2.line(img, (x + 12, 270), (x + 12, 420), 0, 2)
    cv2.putText(img, "cresc.", (820, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 3)
    s, inf = L1.refit_staff(L1.to_ink(img), seg(yl, yr, 0.2))
    assert max(abs(a - b) for a, b in zip(s["yl"], yl)) < 0.07 * SP


def test_refit_leaves_a_staff_without_ink_as_it_was():
    s0 = seg([300 + k * SP for k in range(5)], [300 + k * SP for k in range(5)])
    s, inf = L1.refit_staff(L1.to_ink(blank()), s0)
    assert not inf.ok
    assert s is s0 or s["yl"] == s0["yl"]


def test_place_inside_the_staff_uses_the_ink_not_the_segmenter():
    """Heads on the five lines and in the four spaces (places 0..8): the segmenter's lines 0.3 sp low round half of them wrong."""
    img = blank()
    yl, yr = draw_staff(img, 300)
    xs = {p: 100 + 80 * p for p in range(9)}
    for p, x in xs.items():
        head(img, x, 300 + (8 - p) * SP / 2)
    off = seg(yl, yr, 0.3)
    wrong = sum(round(L1.place_in(off, None, x, 300 + (8 - p) * SP / 2)) != p for p, x in xs.items())
    assert wrong >= 5  # the segmenter's lines as they are lose most of these heads
    g = L1.build(img, [off], [], (0, W))
    for p, x in xs.items():
        si, pl, _ = g.place(x, 300 + (8 - p) * SP / 2)
        assert (si, pl) == (0, p)


def test_ledger_heads_above_and_below_with_a_wider_ledger_spacing():
    """Ledger lines printed 1.1 sp apart (as in several editions): the lattice counted from the found lines, not extrapolated from the staff."""
    img = blank()
    yl, yr = draw_staff(img, 300)
    bottom, top = 300 + 4 * SP, 300.0
    step = 1.1 * SP
    cases = {}
    # below: places -2 .. -7 (ledger lines at -2, -4, -6 are drawn at bottom + n * step); a head in a space sits half a step below its upper line
    for i, p in enumerate(range(-2, -8, -1)):
        x = 100 + 120 * i
        n = -p // 2
        for k in range(1, n + 1):
            ledger(img, x, bottom + k * step)
        y = bottom + (-p / 2.0) * step
        head(img, x, y)
        cases[(x, y)] = p
    # above: places 10 .. 15
    for i, p in enumerate(range(10, 16)):
        x = 100 + 120 * i
        n = (p - 8) // 2
        for k in range(1, n + 1):
            ledger(img, x, top - k * step)
        y = top - ((p - 8) / 2.0) * step
        head(img, x, y)
        cases[(x, y)] = p
    g = L1.build(img, [seg(yl, yr, 0.1)], [], (0, W))
    for (x, y), p in cases.items():
        si, pl, pf = g.place(x, y)
        assert (si, pl) == (0, p), (p, pl, pf)


def test_ledger_chain_marks_what_is_found():
    img = blank()
    yl, yr = draw_staff(img, 300)
    x = 400
    for k in (1, 2):
        ledger(img, x, 300 + 4 * SP + k * SP)
    led = L1.find_ledgers(L1.to_ink(img), seg(yl, yr), x, +1)
    assert led.found[:3] == [True, True, True]
    assert not led.found[3] if len(led.found) > 3 else True
    assert abs(led.ys[1] - (300 + 5 * SP)) < 2 and abs(led.ys[2] - (300 + 6 * SP)) < 2
    none = L1.find_ledgers(L1.to_ink(img), seg(yl, yr), x, -1)  # above the staff: nothing printed
    assert not any(none.found[1:])


def test_a_head_inside_the_staff_does_not_look_for_ledger_lines():
    img = blank()
    yl, yr = draw_staff(img, 300)
    head(img, 500, 300 + 2 * SP)
    g = L1.build(img, [seg(yl, yr)], [], (0, W))
    assert g.chain(0, 500, 300 + 2 * SP) is None
    assert g.place(500, 300 + 2 * SP)[:2] == (0, 4)


def two_staves(gap_sp):
    img = blank()
    top1 = 100.0
    ya = draw_staff(img, top1)
    top2 = top1 + 4 * SP + gap_sp * SP
    yb = draw_staff(img, top2)
    return img, ya, yb, top1, top2


def test_a_head_between_two_pentagramas_goes_to_the_one_its_ledger_lines_reach():
    img, ya, yb, top1, top2 = two_staves(7.0)
    bot1 = top1 + 4 * SP
    # head of the upper staff, 3 ledger lines below it (place -6): nearer to the lower staff than to... put it 3.0 sp below the upper bottom line
    x = 300
    for k in (1, 2, 3):
        ledger(img, x, bot1 + k * SP)
    head(img, x, bot1 + 3 * SP)
    # head of the lower staff, 3 ledger lines above it (place 14): 3.0 sp above the lower top line... drawn in another column
    x2 = 600
    for k in (1, 2, 3):
        ledger(img, x2, top2 - k * SP)
    head(img, x2, top2 - 3 * SP)
    g = L1.build(img, [seg(*ya), seg(*yb)], [], (0, W))
    si, pl, _ = g.place(x, bot1 + 3 * SP)
    assert (si, pl) == (0, -6)
    si, pl, _ = g.place(x2, top2 - 3 * SP)
    assert (si, pl) == (1, 14)


def test_a_head_clearly_nearer_to_one_pentagrama_is_that_ones():
    img, ya, yb, top1, top2 = two_staves(9.0)
    bot1 = top1 + 4 * SP
    g = L1.build(img, [seg(*ya), seg(*yb)], [], (0, W))
    assert g.place(300, bot1 + 1.0 * SP)[:2] == (0, -2)
    assert g.place(300, top2 - 1.5 * SP)[:2] == (1, 11)


def test_region_keeps_a_cross_staff_head_between_the_own_pentagramas():
    img, ya, yb, top1, top2 = two_staves(7.0)
    own = [seg(*ya), seg(*yb)]
    mid = 0.5 * (top1 + 4 * SP + top2)
    assert L1.in_region(300, mid, 1, own, [])  # the stock filter would cut halfway
    foreign = [seg([top2 + 400 + k * SP for k in range(5)], [top2 + 400 + k * SP for k in range(5)])]
    assert not L1.in_region(300, top2 + 4 * SP + 3 * SP + 4.5 * SP, 1, own, foreign)  # halfway to a foreign staff below


def test_net_heads_maps_detections_at_12_px_to_places():
    img = blank()
    yl, yr = draw_staff(img, 300)
    head(img, 400, 300 + SP)  # place 6
    g = L1.build(img, [seg(yl, yr, 0.25)], [], (0, W))
    out = L1.net_heads([(200.0, (300 + SP) * 0.5, 0.9, 0)], g)
    assert [(h[0], h[1]) for h in out] == [(0, 6)]


def test_place_in_float_is_piecewise_linear_inside():
    s = {"x0": 0.0, "x1": 100.0, "yl": [0.0, 24.0, 48.0, 72.0, 96.0], "yr": [0.0, 24.0, 48.0, 72.0, 96.0], "role": None}
    assert abs(L1.place_in(s, None, 50, 48.0) - 4) < 1e-6
    assert abs(L1.place_in(s, None, 50, 12.0) - 7) < 1e-6


# ------------------------------------------------------------------ r2: staves that are not the crop's own, and a staff shorter than the crop

def test_a_staff_shorter_than_the_crop_is_extended_and_refit():
    img = blank()
    yl, yr = draw_staff(img, 300, skew=0.3)
    short = seg(yl, yr, 0.0, x0=20, x1=520)  # the segmenter stops at x = 520 (its lines for that stretch only)
    short["yr"] = [y_at(yl, yr, 520)[k] for k in range(5)]
    e = L1.extend_staff(short, (20, W - 20))
    assert e["x1"] >= W - 20 + SP - 1 and e["x0"] <= 20
    g = L1.build(img, [short], [], (20, W - 20))
    x = 900
    want = y_at(yl, yr, x)
    got = L1.ys_of(g.own[0], x)
    assert max(abs(a - b) for a, b in zip(want, got)) < 0.1 * SP
    assert g.place(x, want[1])[:2] == (0, 6)


def test_extension_leaves_short_staves_and_covered_staves_alone():
    s = seg([300 + k * SP for k in range(5)], [300 + k * SP for k in range(5)], x0=100, x1=100 + 10 * int(SP))
    assert L1.extend_staff(s, (0, W)) is s  # 10 spaces long: too short to extrapolate
    full = seg([300 + k * SP for k in range(5)], [300 + k * SP for k in range(5)])
    assert L1.extend_staff(full, (100, 900)) is full


def footnote_image():
    img = blank()
    yl, yr = draw_staff(img, 100)  # the crop's own pentagrama (one)
    fy = [300 + k * 16 for k in range(5)]  # a small staff (footnote example) 100 px below, 16 px between lines, from x = 200 to 800
    for y in fy:
        cv2.line(img, (200, y), (800, y), 0, 2)
    for x in range(230, 780, 40):  # heads on it and a beam through the lower lines
        head(img, x, fy[1] + 8, w=18, h=12)
    cv2.rectangle(img, (230, fy[4] + 4), (760, fy[4] + 12), 0, -1)
    return img, (yl, yr), fy


def test_a_footnote_staff_is_found_on_the_ink():
    img, (yl, yr), fy = footnote_image()
    own = [seg(yl, yr)]
    f = L1.foreign_staves(L1.to_ink(img), own, [], (20, W - 20))
    assert len(f) == 1
    assert 100 <= f[0]["x0"] <= 260 and 700 <= f[0]["x1"] <= 900
    assert max(abs(a - b) for a, b in zip(f[0]["yl"], fy)) < 3.5


def test_no_foreign_staff_when_the_ink_holds_only_the_own_one_or_ledger_lines():
    img = blank()
    yl, yr = draw_staff(img, 300)
    for x in range(100, 900, 70):  # a run of chords with a stack of five ledger lines under the staff (a ledger stack has the staff's spacing)
        for k in range(1, 6):
            ledger(img, x, 300 + 4 * SP + k * SP, half=1.3 * SP)
    own = [seg(yl, yr, 0.2)]
    g = L1.build(img, own, [], (20, W - 20), foreign_ink=True)
    assert g.foreign == []


def test_a_short_five_line_object_is_not_a_staff():
    img = blank()
    yl, yr = draw_staff(img, 100)
    for k in range(5):  # a 6-space stub of five lines (a table, a clef drawn alone) is under min_len
        cv2.line(img, (300, 400 + k * 16), (300 + 6 * 24, 400 + k * 16), 0, 2)
    assert L1.foreign_staves(L1.to_ink(img), [seg(yl, yr)], [], (20, W - 20)) == []


def test_heads_on_the_foreign_staff_are_dropped_and_own_ones_kept():
    img, (yl, yr), fy = footnote_image()
    head(img, 500, 100 + 2 * SP)  # an own head, place 4 (D4 on the third line)
    own = [seg(yl, yr, 0.15)]
    plain = L1.build(img, own, [], (20, W - 20))
    with_f = L1.build(img, own, [], (20, W - 20), foreign_ink=True)
    dets = [(500 * 0.5, (100 + 2 * SP) * 0.5, 0.9, 0)] + [(x * 0.5, (fy[1] + 8) * 0.5, 0.9, 0) for x in range(230, 780, 40)]
    assert len(L1.net_heads(dets, plain)) == len(dets)  # without the foreign staff every head is an own head
    kept = L1.net_heads(dets, with_f)
    assert [(h[0], h[1]) for h in kept] == [(0, 4)]
