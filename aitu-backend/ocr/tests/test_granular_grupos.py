"""Tests of lab/granular/grupos.py: the pack of líneas gruesas of a grupo as shapes, on drawn images, and the tiles the user marked.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_grupos.py -q
"""

import cv2
import numpy as np
import pytest

from lab.granular import grupos as G
from lab.granular import match as M

BAR = 12


class Page:
    """A white image with staff lines (y 100 to 196), heads, palos and bars."""

    def __init__(self, w=420, h=420, staff=True):
        self.img = np.full((h, w), 255, np.uint8)
        if staff:
            for k in range(5):
                self.img[100 + 24 * k:103 + 24 * k, :] = 0

    def bar(self, x0, y0, x1, y1, t=BAR):
        """A bar whose upper left corner is (x0, y0) and upper right one (x1, y1)."""
        cv2.fillPoly(self.img, [np.array([[x0, y0], [x1, y1], [x1, y1 + t - 1], [x0, y0 + t - 1]], np.int32)], 0)

    def note(self, x, y_head, y_tip, left=0, right=0):
        """A head whose palo stands at x (4 px wide) from the head to the tip -> its ``Member``."""
        up = y_tip < y_head
        cx = x - 12 if up else x + 15
        cv2.ellipse(self.img, (cx, y_head), (14, 10), -20, 0, 360, 0, -1)
        a, b = (y_tip, y_head) if up else (y_head, y_tip)
        self.img[a:b, x:x + 4] = 0
        return G.Member((x, a, x + 4, b), up, y_head - 11 if up else y_head + 11, left, right)


def longs(g):
    return [b for b in g.bars if not b.stub]


def test_two_corcheas_have_one_bar_and_a_tight_box():
    p = Page()
    p.bar(60, 200, 163, 200)
    g = G.find_grupo(p.img, [p.note(60, 280, 200, 0, 1), p.note(160, 290, 200, 1, 0)])
    assert g.ok, g.reason
    assert len(g.bars) == 1 and not g.bars[0].stub
    for got, want in zip(g.red, (60, 200, 164, 212)):
        assert abs(got - want) <= 2
    assert [b[1] for b in g.palos] == [pytest.approx(200, abs=2)] * 2  # the palos end at the outer edge of the pack


def test_a_steep_bar_is_a_parallelogram_not_a_rectangle():
    p = Page(h=520)
    p.bar(60, 180, 263, 302)
    ms = [p.note(60, 330, 180, 0, 1), p.note(160, 390, 240, 1, 1), p.note(260, 450, 300, 1, 0)]
    g = G.find_grupo(p.img, ms)
    assert g.ok, g.reason
    assert 0.55 < g.slope < 0.65 and len(g.bars) == 1
    (xa, ya), (xb, yb), (_, yc), (_, yd) = g.bars[0].poly
    assert abs((yb - ya) / (xb - xa) - 0.6) < 0.03 and abs((yd - ya) - BAR) <= 2 and abs((yc - yb) - BAR) <= 2
    assert G.mask(g).mean() < 0.25  # most of the red rectangle is not beam, and it is still one pack
    assert G.white(g) == ""


def test_down_palos_with_two_levels_and_a_stub():
    p = Page()
    p.bar(60, 300, 263, 300)  # level 1 (the tips)
    p.bar(60, 281, 163, 281)  # level 2, between the first two
    p.bar(240, 281, 263, 281)  # a stub that hangs from the third palo
    ms = [p.note(60, 220, 312, 0, 2), p.note(160, 225, 312, 2, 1), p.note(260, 220, 312, 2, 0)]
    g = G.find_grupo(p.img, ms)
    assert g.ok, g.reason
    stubs = [b for b in g.bars if b.stub]
    assert len(stubs) == 1 and len({b.level for b in longs(g)}) == 2
    x0, x1 = stubs[0].poly[0][0], stubs[0].poly[1][0]
    assert abs(x0 - 240) <= 3 and 258 <= x1 <= 265
    assert abs(g.red[1] - 281) <= 2 and abs(g.red[3] - 312) <= 2


def test_levels_that_touch_are_counted_by_their_thickness():
    p = Page()
    p.bar(60, 200, 163, 200, t=24)
    g = G.find_grupo(p.img, [p.note(60, 290, 200, 0, 2), p.note(160, 290, 200, 2, 0)])
    assert g.ok, g.reason
    assert sorted(b.level for b in g.bars) == [1, 2]


def test_a_disagreement_with_the_truth_counts_is_a_rejection():
    p = Page()
    p.bar(60, 200, 163, 200)
    p.bar(60, 219, 163, 219)
    ms = [p.note(60, 300, 200, 0, 1), p.note(160, 300, 200, 1, 0)]
    g = G.find_grupo(p.img, ms)  # the ink shows two levels, the truth one
    assert not g.ok and g.reason.startswith("levels")
    for m in ms:
        m.left, m.right = 3 * (m.left > 0), 3 * (m.right > 0)
    assert not G.find_grupo(p.img, ms).ok


def test_a_stub_the_ink_does_not_show_is_a_rejection():
    p = Page()
    p.bar(60, 250, 163, 250)
    g = G.find_grupo(p.img, [p.note(60, 340, 250, 0, 1), p.note(160, 340, 250, 2, 0)])
    assert not g.ok and g.reason.startswith("stub")


def test_the_beam_of_the_other_hand_across_white_is_another_grupo():
    """The four marks of the user (2026-12-09): a palo that jumped over white and landed on the beam of the hand that faces it."""
    p = Page(staff=False)
    p.bar(60, 140, 263, 140)  # the other hand's beam
    p.bar(60, 250, 263, 250)  # ours
    ms = [p.note(60, 330, 250, 0, 1), p.note(160, 330, 250, 1, 1), p.note(260, 330, 250, 1, 0)]
    g = G.find_grupo(p.img, ms)
    assert g.ok and g.red[1] >= 248  # ours only
    # one palo goes on to the other beam (a wrong palo): no red box with white in the middle, never
    wrong = [ms[0], ms[1], G.Member((260, 140, 264, 330), True, 319, 1, 0)]
    g = G.find_grupo(p.img, wrong)
    assert not g.ok or g.red[1] >= 248
    # two palos of each
    p2 = Page(staff=False)
    p2.bar(60, 140, 163, 140)
    p2.bar(160, 250, 263, 250)
    ms = [p2.note(60, 330, 140, 0, 1), p2.note(160, 330, 250, 1, 1), p2.note(260, 330, 250, 1, 0)]
    assert not G.find_grupo(p2.img, ms).ok


def test_notes_with_no_bar_between_them_are_no_grupo():
    p = Page()
    g = G.find_grupo(p.img, [p.note(60, 330, 250, 0, 1), p.note(160, 330, 250, 1, 0)])
    assert not g.ok and g.reason == "no-beam"


def test_a_staff_line_is_no_bar_and_does_not_thicken_one():
    p = Page()
    # palos that end on a staff line: no grupo
    ms = [p.note(60, 260, 196, 0, 1), p.note(160, 260, 196, 1, 0)]
    assert not G.find_grupo(p.img, ms).ok
    p.bar(60, 196, 163, 196)  # a bar whose upper rows are the last staff line
    g = G.find_grupo(p.img, ms)
    assert g.ok and g.red[3] - g.red[1] <= BAR + 2


def test_a_bar_that_goes_on_past_the_last_palo_is_a_rejection():
    p = Page()
    p.bar(60, 250, 300, 250)
    g = G.find_grupo(p.img, [p.note(60, 330, 250, 0, 1), p.note(160, 330, 250, 1, 0)])
    assert not g.ok and g.reason.startswith("goes-on")


def test_palos_up_and_down_on_one_bar():
    p = Page(staff=False)
    p.bar(60, 200, 263, 200)
    ms = [p.note(60, 290, 200, 0, 1), p.note(160, 120, 212, 1, 1), p.note(260, 290, 200, 1, 0)]
    g = G.find_grupo(p.img, ms)
    assert g.ok, g.reason
    assert abs(g.red[1] - 200) <= 2 and abs(g.red[3] - 212) <= 2


def test_the_hard_rule_on_the_shapes():
    def bar(y):
        return G.Bar(1, False, [[0, y], [100, y], [100, y + 12], [0, y + 12]], (0, 1))

    near = G.Grupo(bars=[bar(0), bar(20)], red=(0, 0, 100, 32))
    far = G.Grupo(bars=[bar(0), bar(60)], red=(0, 0, 100, 72))
    assert G.white(near) == "" and G.white(far) != ""


def test_a_sloped_bar_keeps_the_members_out_of_order_away():
    p = Page()
    p.bar(60, 250, 163, 250)
    ms = [p.note(60, 330, 250, 0, 1), p.note(160, 330, 250, 1, 0)]
    assert G.find_grupo(p.img, ms[::-1]).reason == "order" and G.find_grupo(p.img, ms[:1]).reason == "members"


# ------------------------------------------------------------------------------------------------ the tiles the user marked

MARKED = [  # crop, (levels, stubs) of the marked grupo, the tallest its red box may be (px)
    ("beethoven__piano-compositions-i__p0062__l4__c2", (2, 1), 60),  # (these four: two grupos of the two hands in one red box)
    ("schumman__piano_works_4__p0101__l5__c2", (1, 0), 40),
    ("beethoven__sonatas_32__p0173__l9__c1-2", (1, 0), 60),
    ("chopin__archive__polonaises__p0124__l5__c2", (1, 0), 50),
    ("chopin__archive__fantasia-berceuse-barcarolle__p0003__l1__c3", (1, 2), 70),  # (a second bar that was not inside the red box)
]


@pytest.mark.parametrize("cid,bars,tall", MARKED)
def test_the_tiles_the_user_marked(cid, bars, tall):
    if M.load_truth(cid) is None or M.load_ocr(cid) is None or not (M.CROPS / f"{cid}.png").is_file():
        pytest.skip("data not on this machine")
    recs, _ = M.match_units(cid)
    found = []
    for r in recs:
        if r["categoria"] != "grupos":
            continue
        lg = [p for p in r["parts"] if p["label"] == "linea-gruesa"]
        assert len(lg) == 1
        x0, y0, x1, y1 = lg[0]["box"]
        pts = [q for b in lg[0]["polys"] for q in b["points"]]
        assert abs(min(q[0] for q in pts) - x0) <= 1 and abs(max(q[1] for q in pts) - y1) <= 1  # the red box is the box of the shapes
        n = (max(b["level"] for b in lg[0]["polys"] if not b["stub"]), sum(b["stub"] for b in lg[0]["polys"]))
        found.append((n, y1 - y0))
    assert any(n == bars and h <= tall for n, h in found), found
