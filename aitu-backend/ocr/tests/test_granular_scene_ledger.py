"""The ledger rule of the scene (`lab.granular.scene.ledger`, scene-5): a head between two pentagramas goes to the pentagrama whose ledger lines in the ink reach it, else to the pentagrama of its palo, else
the nearest. Synthetic images (no GPU). The case that made the rule: an A4 between the staves with three ledger lines of the bass staff under it, 1.7 spaces below the treble staff."""
import copy

import cv2
import numpy as np
import pytest
from test_granular_scene import _raw

from lab.granular.det.claves import rules as CR
from lab.granular.det.figuras import ink as I
from lab.granular.scene import assemble as A
from lab.granular.scene import ledger as LG

W, H = 500, 760
SP = 24.0
TOP_U, TOP_L = 100.0, 470.0  # U lines 100..196, L lines 470..566: a gap of 11.4 spaces
X = 250


def staffs():
    cols = lambda top: np.stack([np.full(W, top + SP * k, np.float32) for k in range(5)])  # noqa: E731
    return [CR.Staff(cols(t), None, r) for t, r in zip((TOP_U, TOP_L), ("upper", "lower"))]


def image(st, ledgers_up=0, ledgers_down=0, x=X, beam=None):
    """the staff lines; ``ledgers_down`` ledger lines under U, ``ledgers_up`` over L, 50 px wide at x; ``beam`` = (y0, y1) a thick bar across (a beam), drawn anywhere"""
    im = np.full((H, W), 255, np.uint8)
    for s in st:
        for k in range(5):
            y = int(round(s.cols[k][0]))
            im[y - 1 : y + 2, 20 : W - 20] = 0
    for n in range(1, ledgers_down + 1):
        y = int(round(TOP_U + 4 * SP + n * SP))
        im[y - 1 : y + 2, x - 25 : x + 26] = 0
    for n in range(1, ledgers_up + 1):
        y = int(round(TOP_L - n * SP))
        im[y - 1 : y + 2, x - 25 : x + 26] = 0
    if beam:
        im[beam[0] : beam[1], 150:400] = 0
    return im


def head(im, y, x=X):
    cv2.ellipse(im, (x, int(y)), (14, 11), -20, 0, 360, 0, -1)
    return [x - 15.0, y - 12.0, x + 15.0, y + 12.0]


def items_of(boxes, pents):
    return [{"box": b, "pent": p, "place": None, "outside": False} for b, p in zip(boxes, pents)]


def test_a_head_over_the_ledger_lines_of_the_lower_staff_goes_lower():
    st = staffs()
    im = image(st, ledgers_up=6)
    y = TOP_L - 6 * SP - 12.0  # resting on the sixth ledger line
    b = head(im, y)
    ic = I.Ink(im, st)
    assert ic.place(X, y, True, 15.0)[0] == 0  # by distance (4.9 against 6.5 spaces): the upper staff, with no ledger line
    it = items_of([b], [0])
    ch = LG.apply(ic, it, {})
    assert [(c["old"], c["new"], c["why"]) for c in ch] == [(0, 1, "ledger")]
    assert it[0]["pent"] == 1 and it[0]["place"] == 8 + 2 * 6 + 1  # the place counts in the lower staff


def test_a_head_under_the_ledger_lines_of_the_upper_staff_goes_upper():
    st = staffs()
    im = image(st, ledgers_down=6)
    y = TOP_U + 4 * SP + 6 * SP + 12.0
    b = head(im, y)
    ic = I.Ink(im, st)
    assert ic.place(X, y, True, 15.0)[0] == 1
    it = items_of([b], [1])
    ch = LG.apply(ic, it, {})
    assert [(c["old"], c["new"], c["why"]) for c in ch] == [(1, 0, "ledger")]
    assert it[0]["pent"] == 0 and it[0]["place"] == -2 * 6 - 1


def test_a_beam_over_the_head_is_no_ledger_line():
    # the Liszt case: the left hand's beam crosses the gap just under the upper staff; the ledger lines of the lower staff are the real ones
    st = staffs()
    beam = (int(TOP_U + 4 * SP + 12), int(TOP_U + 4 * SP + 30))
    im = image(st, ledgers_up=6, beam=beam)
    y = TOP_L - 6 * SP - 12.0
    b = head(im, y)
    ic = I.Ink(im, st)
    d = LG.decide(ic, b, 0)
    assert d["reach"][1] and not d["reach"][0] and d["pick"] == 1
    # the plain response of ``Ink`` takes the beam's lower edge for a ledger line; the strict one does not
    edge = TOP_U + 4 * SP
    _, plain = ic.ledger_response(X, SP, edge + 0.75 * SP, edge + 1.4 * SP, 15.0)
    _, strict = LG.strict(ic).ledger_response(X, SP, edge + 0.75 * SP, edge + 1.4 * SP, 15.0)
    assert plain.max() > 40 and strict.max() < 40


def test_no_ledger_lines_follows_the_palo():
    st = staffs()
    im = image(st)
    y = TOP_U + 4 * SP + 3 * SP  # in the gap, no ledger line at all
    b = head(im, y)
    low = head(im, TOP_L + 2 * SP, x=X + 40)  # a head of the same palo inside the lower staff
    ic = I.Ink(im, st)
    it = items_of([b, low], [0, 1])
    ch = LG.apply(ic, it, {0: [0, 1], 1: [0, 1]})
    assert [(c["old"], c["new"], c["why"]) for c in ch] == [(0, 1, "palo")] and it[0]["pent"] == 1
    # the palo in the upper staff: stays
    it = items_of([b, head(im, TOP_U + SP, x=X + 40)], [1, 0])
    assert [(c["old"], c["new"]) for c in LG.apply(ic, it, {0: [0, 1], 1: [0, 1]})] == [(1, 0)]
    # no palo (alone): nothing changes
    it = items_of([b], [0])
    assert LG.apply(ic, it, {}) == [] and it[0]["pent"] == 0


def test_a_palo_with_heads_in_both_staffs_changes_nothing():
    # Debussy: one stem, heads inside both staves, none in the gap
    st = staffs()
    im = image(st)
    u = head(im, TOP_U + 2 * SP)
    lo = head(im, TOP_L + 2 * SP, x=X + 1)
    ic = I.Ink(im, st)
    it = items_of([u, lo], [0, 1])
    assert LG.apply(ic, it, {0: [0, 1], 1: [0, 1]}) == []
    assert [i["pent"] for i in it] == [0, 1]
    # a gap head with no ledger line whose palo has heads in both staves: the nearest, as before
    mid = head(im, TOP_U + 4 * SP + 3 * SP, x=X + 2)
    it = items_of([u, lo, mid], [0, 1, 0])
    assert LG.apply(ic, it, {i: [0, 1, 2] for i in range(3)}) == [] and it[2]["pent"] == 0


def test_a_head_that_the_ledger_lines_of_both_staffs_reach_keeps_its_pentagrama():
    st = staffs()
    im = image(st, ledgers_up=6, ledgers_down=6)
    y = TOP_L - 6 * SP - 12.0
    b = head(im, y)
    ic = I.Ink(im, st)
    d = LG.decide(ic, b, 0)
    assert d["reach"][0] and d["reach"][1] and d["pick"] is None
    it = items_of([b], [0])
    assert LG.apply(ic, it, {}) == [] and it[0]["pent"] == 0


def test_heads_inside_a_staff_or_far_from_the_pair_are_not_touched():
    st = staffs()
    im = image(st, ledgers_up=6)
    u = head(im, TOP_U + SP)
    ic = I.Ink(im, st)
    assert LG.decide(ic, u, 0) is None
    below = head(im, TOP_L + 4 * SP + 3 * SP, x=X + 60)  # under the lower staff: no pair
    assert LG.decide(ic, below, 1) is None


def test_the_switch_and_the_scene():
    # build_scene with a loose head in the gap over six ledger lines of the lower staff: lower with the rule on, the nearest (upper) with it off; the version says scene-5
    st = staffs()
    y = TOP_L - 6 * SP - 12.0
    im2 = image(st, ledgers_up=6, x=X + 120)
    b = head(im2, y, x=X + 120)
    raw = _raw()
    raw["grupos"]["cabezas"].append({"box": b, "score": 0.95})
    meta = {"kind": "linea", "id": "toy__p0001__l1", "pdf": "toy", "page": 1, "linea": 1, "size": [W, H], "origin": [0, 0], "zoom": 4.0, "space": 24, "box_pt": [0, 0, 300, 130]}

    def build(on):
        old = LG.ON
        LG.ON = on
        try:
            return A.build_scene(copy.deepcopy(raw), st, I.Ink(im2, st), dict(meta), [{"role": "upper"}, {"role": "lower"}], [], [], None, {})
        finally:
            LG.ON = old

    def mine(sc):
        return [h for h in sc["heads"] if abs(0.5 * (h["box"][0] + h["box"][2]) - (X + 120)) < 6 and abs(0.5 * (h["box"][1] + h["box"][3]) - y) < 6][0]

    on, off = build(True), build(False)
    assert A.VERSION == "scene-5" and on["version"] == "scene-5"
    assert A.check_scene(on) == [] and A.check_scene(off) == []
    assert mine(off)["pentagrama"] == 0 and mine(on)["pentagrama"] == 1 and mine(on)["place"] == 21
    assert on["params"]["ledger"][0]["old"] == 0 and on["params"]["ledger"][0]["new"] == 1 and "ledger" not in off["params"]
