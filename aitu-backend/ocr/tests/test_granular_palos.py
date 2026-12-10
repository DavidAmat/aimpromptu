"""Tests of lab/granular/palos.py: the palo (stem) of a head on made-up ink, then on a few real crops (the user's images of 2026-12-09).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_palos.py -q
"""

from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from lab.granular import audit
from lab.granular import palos as P

HEAD = [85, 288, 115, 312]  # the box of the head at (100, 300)


def page(h=420, w=320):
    img = np.full((h, w), 255, np.uint8)
    for y in range(120, 220, 24):
        img[y:y + 3] = 0  # five staff lines
    return img


def head(img, x=100, y=300):
    cv2.ellipse(img, (x, y), (15, 11), -20, 0, 360, 0, -1)
    return img


def stem(img, x0, y0, y1, w=4, grey=0):
    img[y0:y1, x0:x0 + w] = np.minimum(img[y0:y1, x0:x0 + w], grey)
    return img


def clean(img, p, heads=(HEAD,)):
    return audit.check_palo(audit.Ctx(img), p.box, [tuple(h) for h in heads])


def test_palo_up_over_staff_lines_is_one_run_as_wide_as_its_ink():
    img = stem(head(page()), 111, 170, 300)
    p = P.find_palo(img, [HEAD], "up")
    assert p.up and p.end == "free" and p.side == "right"
    assert p.box[0] == 111 and p.box[2] == 115 and abs(p.y_tip - 170) <= 1 and 295 <= p.box[3] <= 301
    assert clean(img, p) == {}


def test_palo_down_is_on_the_left_and_the_other_direction_is_none():
    img = stem(head(page(), 100, 130), 86, 130, 260)
    h = [85, 118, 115, 142]
    p = P.find_palo(img, [h], "dn")
    assert not p.up and p.side == "left" and p.box[0] == 86 and abs(p.y_tip - 259) <= 1
    assert P.find_palo(img, [h], "up") is None
    assert P.find_palo(img, [h]) is not None  # no direction: both are tried


def test_a_white_row_ends_it_and_the_slur_beyond_is_not_reached():
    img = stem(head(page()), 111, 235, 300)
    img[225:230, 60:200] = 0  # a slur, 5 white rows above the tip
    stem(img, 111, 170, 225)  # the stem of another grupo above the slur
    p, why = P.search_palo(img, [HEAD], "up", beam=False)
    assert p is None or p.y_tip >= 234  # cut at the white, or rejected as broken; never through it
    img = stem(head(page()), 111, 235, 300)
    img[215:220, 60:200] = 0
    p = P.find_palo(img, [HEAD], "up", beam=False)
    assert p is not None and abs(p.y_tip - 235) <= 1


def test_one_white_row_is_a_break():
    img = stem(head(page()), 111, 170, 300)
    img[250, :] = 255
    assert P.search_palo(img, [HEAD], "up") == (None, "broken")


def test_staff_line_is_no_hole_and_a_faint_stem_is_ink():
    img = stem(head(page()), 111, 160, 300, grey=170)
    p = P.find_palo(img, [HEAD], "up")
    assert p is not None and abs(p.y_tip - 160) <= 1 and clean(img, p) == {}


def test_palo_ends_at_the_outer_edge_of_its_bar():
    img = stem(head(page()), 111, 160, 300)
    cv2.line(img, (111, 166), (250, 190), 0, 12)  # one bar
    p = P.find_palo(img, [HEAD], "up", beam=True)
    assert p.end == "beam" and p.y_tip <= 162 and clean(img, p) == {}
    cv2.line(img, (111, 184), (250, 208), 0, 12)  # two bars, white between them beside the stem
    p = P.find_palo(img, [HEAD], "up", beam=True)
    assert p.end == "beam" and p.y_tip <= 162


def test_member_of_a_grupo_with_no_bar_is_rejected():
    img = stem(head(page()), 111, 160, 300)
    assert P.search_palo(img, [HEAD], "up", beam=True) == (None, "no-beam")


def test_a_bar_is_another_grupos_when_the_unit_has_none():
    img = stem(head(page()), 111, 160, 300)
    img[160:174, 60:200] = 0  # the bar of another hand, touching the stem
    p = P.find_palo(img, [HEAD], "up", beam=False)
    assert p is not None and p.y_tip >= 173


def test_flag_belongs_to_the_right_and_its_lack_rejects():
    img = stem(head(page()), 111, 160, 300)
    assert P.search_palo(img, [HEAD], "up", beam=False, flag=True) == (None, "no-flag")
    cv2.ellipse(img, (115, 185), (14, 24), 0, -90, 60, 0, 5)
    p = P.find_palo(img, [HEAD], "up", beam=False, flag=True)
    assert p.end == "flag" and p.box[2] - p.box[0] <= 8 and abs(p.y_tip - 160) <= 4


def test_chord_with_heads_on_both_sides_has_it_in_the_middle():
    img = stem(head(head(page(), 100, 300), 128, 288), 111, 160, 300)
    hs = [HEAD, [113, 276, 143, 300]]
    p = P.find_palo(img, hs, "up")
    assert p is not None and p.box[0] == 111 and clean(img, p, hs) == {}
    assert P.search_palo(img, [HEAD, [200, 200, 230, 224]], "up")[0] is None  # a head that the palo does not touch


def test_leaning_stem_is_held_whole():
    img = head(page())
    for r in range(150, 300):
        x = 111 + (300 - r) // 40
        img[r, x:x + 3] = 0
    p = P.find_palo(img, [HEAD], "up")
    assert p is not None and "P1" not in clean(img, p) and p.box[2] - p.box[0] <= 9


def test_small_grace_note():
    img = page()
    cv2.ellipse(img, (100, 300), (9, 7), -20, 0, 360, 0, -1)
    stem(img, 106, 260, 298, w=3)
    p = P.find_palo(img, [[91, 292, 109, 308]], "up")
    assert p is not None and abs(p.y_tip - 260) <= 1


def test_the_crop_of_another_system_is_not_entered():
    class Band:
        top, bottom = np.full(320, 200.0), np.full(320, 420.0)

    img = stem(head(page()), 111, 100, 300)
    p = P.find_palo(P.PaloImage(img, Band()), [HEAD], "up")
    assert p is None or p.y_tip >= 200  # (rejected: the ink goes on into the other system)


REAL = [  # (crop, the truth's unit): the two images of the user and marks of the same kind
    ("schumman__piano_works_3__p0195__l2__c7", None),
    ("chopin__archive__polonaises__p0124__l5__c2", None),
    ("beethoven__sonatas_32__p0173__l9__c1-2", None),
    ("schumman__piano_works_4__p0101__l5__c2", None),
]


@pytest.mark.parametrize("cid", [c for c, _ in REAL])
def test_real_palos_of_the_marked_crops_are_clean(cid):
    from lab.granular import match as M

    if M.load_ocr(cid) is None or not (P.CROPS / f"{cid}.png").is_file():
        pytest.skip("granular data not on this machine")
    recs, _ = M.match_units(cid)
    ctx = audit.Ctx(cv2.imread(str(P.CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE))
    n = 0
    for r in recs:
        for q in r["parts"]:
            if q["label"] == "palo":
                n += 1
                bad = audit.check_palo(ctx, [int(v) for v in q["box"]], [p["box"] for p in r["parts"] if p["label"] == "cabeza"])
                assert not ({"P1", "P1b", "P2", "P2c", "P4", "P4b"} & set(bad)), (cid, r["key"], q["box"], bad)
    assert n
    json.dumps(recs)
