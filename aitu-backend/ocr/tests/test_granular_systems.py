"""Tests of lab/granular/systems.py: made-up images (a foreign staff above, ink hanging from it, an own note) and real crops (the four the user marked,
crops with foreign ink).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m pytest ocr/tests/test_granular_systems.py -q
"""

import json
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from lab.granular import systems as SY

SP = 24
W, H = 520, 560
needs_data = pytest.mark.skipif(not (SY.GRAN / "ocr").is_dir(), reason="granular data not on this machine")

USER_CROPS = [
    "beethoven__piano-compositions-i__p0062__l4__c2",
    "schumman__piano_works_4__p0101__l5__c2",
    "beethoven__sonatas_32__p0173__l9__c1-2",
    "chopin__archive__polonaises__p0124__l5__c2",
]
WITH_FOREIGN = [
    "schumman__piano_works_3__p0113__l4__c1",
    "liszt__rhapsodies__p0034__l3__c1-2",
    "debussy__full_works__p0358__l2__c2-4",
    "schubert__sonatas_ii__p0021__l3__c1",
    "rachmaninoff__piano_concerto_no3__p0020__l6__c6",
    "beethoven__sonatas_32__p0213__l5__c1",
]


# ------------------------------------------------------------------------------------------------ made-up images


def staff_lines(y_top: float, width: int = W):
    return np.array([[0, y_top + k * SP, width, y_top + k * SP] for k in range(5)], np.float32)


def draw_staff(img, y_top, width=W):
    for k in range(5):
        y = int(y_top + k * SP)
        img[y - 1:y + 2, :width] = 0


def note_up(img, cx, cy, y_tip):
    cv2.ellipse(img, (cx, cy), (15, 11), -20, 0, 360, 0, -1)
    img[y_tip:cy, cx + 11:cx + 16] = 0


def scene(foreign_above=True, hang_to=230, with_own_stem=True):
    """Own staff at y 300..396; a foreign staff at y 20..116 (its last line at 116); a stem hangs from it down to ``hang_to``;
    an own note at x 200 with a stem up to y 250."""
    img = np.full((H, W), 255, np.uint8)
    draw_staff(img, 300)
    own = staff_lines(300)
    foreign = []
    if foreign_above:
        draw_staff(img, 20)
        foreign.append(staff_lines(20))
        img[117:hang_to, 400:405] = 0  # a stem hanging from the foreign staff
        img[hang_to - 12:hang_to, 340:405] = 0  # with a beam
    if with_own_stem:
        note_up(img, 200, 360, 250)
    return img, [SY.staff_ys(own.tolist(), W)], [SY.staff_ys(f.tolist(), W) for f in foreign]


def test_no_foreign_staff_the_band_is_the_crop():
    img, own, foreign = scene(foreign_above=False)
    b = SY.compute_band(img, own, foreign)
    assert not b.has_top.any() and not b.has_bottom.any()
    assert (b.top == 0).all() and (b.bottom == H).all()
    assert b.inside((10, 0, 300, H))


def test_foreign_ink_is_cut_and_ours_is_kept():
    img, own, foreign = scene()
    heads = [(200, 360, 30, 22)]
    b = SY.compute_band(img, own, foreign, heads)
    assert b.has_top.all() and not b.has_bottom.any()
    assert b.cuts_top == 0
    # the foreign stem and its beam are foreign ink, the own stem and head are not
    assert b.foreign_ink[150, 402] and b.foreign_ink[225, 360]
    assert not b.foreign_ink[300, 211] and not b.foreign_ink[360, 200]
    # the seam runs under the foreign beam (to y 230), hugging our ink: a few px over the tip of our stem (y 250), over the staff line (y 299) elsewhere
    assert 230 <= b.top[211] <= 251
    for x in (100, 380, 402):
        assert 230 <= b.top[x] <= 300, (x, b.top[x])
    # our stem box is inside, one that climbs into the foreign beam is not
    assert b.inside((209, 250, 218, 360))
    assert not b.inside((209, 200, 218, 360))
    assert b.overflow((209, 200, 218, 360))[0] >= 40


def test_own_mask_excludes_foreign_ink_and_the_system_above():
    img, own, foreign = scene()
    b = SY.compute_band(img, own, foreign, [(200, 360, 30, 22)])
    m = b.own_mask()
    assert m.shape == (H, W) and m.dtype == bool
    assert m[360, 200] and m[300, 50]  # the head, an own staff line
    assert not m[100, 50] and not m[225, 360] and not m[117, 402]  # the system above, the foreign beam and stem


def test_the_seam_goes_round_a_piece_it_can_avoid():
    img, own, foreign = scene()
    img[100:230, 90:95] = 0  # a free foreign stem standing in the corridor (it touches the foreign staff, as its other stems do)
    b = SY.compute_band(img, own, foreign, [(200, 360, 30, 22)])
    assert b.foreign_ink[200, 92]
    assert b.top[92] >= 229  # the seam is under it, no cut through it
    assert b.cuts_top == 0


def test_own_ink_touching_the_crop_edge_is_not_cut():
    img = np.full((H, W), 255, np.uint8)
    draw_staff(img, 300)
    note_up(img, 200, 360, 0)  # a stem that reaches the top row
    own = [SY.staff_ys(staff_lines(300).tolist(), W)]
    foreign = [SY.staff_ys(staff_lines(-250).tolist(), W)]  # a foreign staff above the crop (its last line at y -154)
    b = SY.compute_band(img, own, foreign, [(200, 360, 30, 22)])
    assert b.cuts_top == 0
    assert b.top[213] <= 0  # our stem is ours to its tip at row 0
    assert b.inside((211, 0, 216, 360))


def test_a_foreign_beam_at_the_edge_without_its_staff_in_the_crop():
    """The segmenter's page staves put the neighbour's staff above the crop; its beam hangs into the first rows."""
    img = np.full((H, W), 255, np.uint8)
    draw_staff(img, 300)
    img[0:14, 80:260] = 0  # a beam cut by the crop's top edge (its staff lies at y < 0)
    img[0:60, 80:85] = 0  # and a stem
    note_up(img, 380, 360, 250)
    own = [SY.staff_ys(staff_lines(300).tolist(), W)]
    foreign = [SY.staff_ys(staff_lines(-130).tolist(), W)]  # last line at y -34
    b = SY.compute_band(img, own, foreign, [(380, 360, 30, 22)])
    assert b.has_top.all()
    assert b.foreign_ink[5, 150] and b.foreign_ink[40, 82]
    assert b.top[150] >= 14 and b.top[82] >= 60
    assert b.inside((389, 250, 398, 360)) and not b.inside((389, 0, 398, 360))


def test_a_digit_clipped_by_the_top_edge_stays_ours():
    img = np.full((H, W), 255, np.uint8)
    draw_staff(img, 200)
    img[0:18, 300:320] = 0  # a small blob (a fingering digit) on the top edge: not a beam, not a stem
    img[0:14, 40:200] = 0  # a beam on the top edge: foreign
    own = [SY.staff_ys(staff_lines(200).tolist(), W)]
    foreign = [SY.staff_ys(staff_lines(-346).tolist(), W)]  # last line at y -250
    b = SY.compute_band(img, own, foreign)
    assert not b.foreign_ink[5, 310]
    assert b.foreign_ink[5, 100]


def test_the_band_below():
    img = np.full((H, W), 255, np.uint8)
    draw_staff(img, 100)
    draw_staff(img, 430)  # the next system's staff
    img[404:446, 300:305] = 0  # its stem hangs up from it? (a stem from the staff below reaching up)
    note_up(img, 200, 160, 40)
    own = [SY.staff_ys(staff_lines(100).tolist(), W)]
    foreign = [SY.staff_ys(staff_lines(430).tolist(), W)]
    b = SY.compute_band(img, own, foreign, [(200, 160, 30, 22)])
    assert b.has_bottom.all() and not b.has_top.any()
    assert b.foreign_ink[420, 302]
    assert b.bottom[300] <= 404 and b.bottom[300] >= 197


def test_a_connected_foreign_and_own_ink_is_split_not_labelled_foreign():
    """A long stem of ours that touches the foreign beam: it stays ours down to the middle of the link, the beam stays foreign."""
    img, own, foreign = scene()
    img[218:250, 211:216] = 0  # our stem now goes up into a foreign beam
    img[218:231, 190:230] = 0  # the foreign beam
    img[117:218, 205:210] = 0  # which hangs from the foreign staff by its own stem
    b = SY.compute_band(img, own, foreign, [(200, 360, 30, 22)])
    assert not b.foreign_ink[300, 213]  # our stem near our head is ours
    assert b.foreign_ink[150, 207]  # the hanging stem is foreign
    assert b.cuts_top <= 3


# ------------------------------------------------------------------------------------------------ real crops


def real(cid):
    if SY.load_ocr(cid) is None:
        pytest.skip(f"no OCR of {cid} on this machine")
    return SY.band(cid)


@needs_data
@pytest.mark.parametrize("cid", USER_CROPS)
def test_user_crops_keep_their_heads_and_are_fast(cid):
    SY.band.cache_clear()
    t = time.time()
    b = real(cid)
    dt = time.time() - t
    assert dt < 0.6  # the first call also loads the image and the page json; later ones are ~20 ms
    o = SY.load_ocr(cid)
    for h in o["heads"] + [dict(zip("xywh", u)) for u in SY._unit_heads(cid)]:
        box = (h["x"] - h.get("w", 30) / 2, h["y"] - h.get("h", 24) / 2, h["x"] + h.get("w", 30) / 2, h["y"] + h.get("h", 24) / 2)
        assert b.inside(box, 2), (cid, box)
    assert b.cuts_top == 0 and b.cuts_bottom == 0


@needs_data
@pytest.mark.parametrize("cid", WITH_FOREIGN)
def test_crops_with_foreign_ink(cid):
    b = real(cid)
    assert b.has_top.any() or b.has_bottom.any()
    assert b.n_foreign_px > 0
    assert b.cuts_top == 0 and b.cuts_bottom == 0
    o = SY.load_ocr(cid)
    for h in o["heads"]:
        box = (h["x"] - 12, h["y"] - 10, h["x"] + 12, h["y"] + 10)
        assert b.inside(box, 2), (cid, box)
    # the own mask is True on the staves' middle and False on the foreign ink
    m = b.own_mask()
    s0 = o["staffs"][0]["lines"][2]
    assert m[int(s0[1]), int(0.5 * (s0[0] + s0[2]))]
    assert not (m & b.foreign_ink).any()


@needs_data
def test_a_wide_sample_of_crops_never_cuts_our_ink():
    ids = sorted(p.stem for p in (SY.GRAN / "ocr").glob("*.json") if p.stem != "index")[::25]
    bad = []
    for cid in ids:
        try:
            b = SY.band(cid)
        except Exception as e:  # noqa: BLE001
            bad.append((cid, repr(e)))
            continue
        if b.doubtful:
            bad.append((cid, b.cuts_top, b.cuts_bottom))
        SY.band.cache_clear()
    assert not bad, bad
