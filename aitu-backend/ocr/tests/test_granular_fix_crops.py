"""3B.4.1: the crop checker (``lab/granular/fix/crops``) on synthetic crops, and the ``filter`` helpers."""

from __future__ import annotations

import csv

import cv2
import numpy as np

from lab.granular.fix.crops import edges as E
from lab.granular.fix.crops import filter as F

W, H = 760, 560  # a crop of one compás: 31 x 23 staff spaces at 24 px


def blank():
    return np.full((H, W), 255, np.uint8)


def staff(img, y0, d=24, x0=0, x1=W - 1, thick=3):
    for k in range(5):
        y = int(round(y0 + k * d))
        cv2.rectangle(img, (x0, y - thick // 2), (x1, y - thick // 2 + thick - 1), 0, -1)


def head(img, x, y, d=24):
    cv2.ellipse(img, (x, y), (int(0.6 * d), int(0.42 * d)), 0, 0, 360, 0, -1)


def bar(img, x, y0, y1, w=3):
    cv2.rectangle(img, (x, y0), (x + w - 1, y1), 0, -1)


def clean_crop():
    img = blank()
    staff(img, 200)
    staff(img, 360)
    bar(img, 24, 200, 456)
    bar(img, W - 27, 200, 456)
    for i, x in enumerate(range(90, 700, 90)):
        head(img, x, 248 + 12 * (i % 3))
    return img


def kinds(img):
    return {f["kind"]: f for f in E.find_flags(img)}


def test_clean_crop_has_no_flag():
    assert E.find_flags(clean_crop()) == []


def test_staff_cut_at_the_top():
    img = blank()
    staff(img, -48)  # lines at -48 .. 48: the top two are off the image, three inside (0, 24, 48 -> only 24, 48, 72 .. see below)
    staff(img, 280)
    f = kinds(img)
    assert "pentagrama-top" in f
    assert f["pentagrama-top"]["edge"] == "top"
    assert f["pentagrama-top"]["confidence"] in ("medium", "high")


def test_staff_cut_at_the_bottom_has_its_edge():
    img = blank()
    staff(img, 60)
    staff(img, H - 3 * 24 + 8 - 1)  # the last two lines of the second staff are off the image
    f = kinds(img)
    assert "pentagrama-bottom" in f and f["pentagrama-bottom"]["edge"] == "bottom"


def test_beam_touching_the_right_edge_without_a_bar_line_is_cortado():
    img = blank()
    staff(img, 200)
    staff(img, 360)
    cv2.rectangle(img, (W - 120, 150), (W - 1, 161), 0, -1)  # a beam 12 px thick ends at the edge
    for x in (W - 110, W - 60):
        cv2.rectangle(img, (x, 150), (x + 2, 230), 0, -1)  # stems
        head(img, x, 232)
    f = kinds(img)
    assert "grupo-cortado" in f
    assert f["grupo-cortado"]["edge"] == "right" and f["grupo-cortado"]["confidence"] == "high"


def test_beam_across_a_bar_line_is_cruza_barra():
    img = clean_crop()
    cv2.rectangle(img, (W - 120, 150), (W - 1, 161), 0, -1)
    for x in (W - 110, W - 60):
        cv2.rectangle(img, (x, 150), (x + 2, 230), 0, -1)
        head(img, x, 232)
    f = kinds(img)
    assert "grupo-cortado" not in f
    assert "grupo-cruza-barra" in f and f["grupo-cruza-barra"]["edge"] == "right"
    assert f["grupo-cruza-barra"]["confidence"] == "medium"


def test_a_slur_end_at_the_edge_is_no_beam():
    img = clean_crop()
    cv2.ellipse(img, (W - 1, 190), (160, 40), 0, 180, 270, 0, 4)  # a curved line of 4 px
    assert not any(k.startswith("grupo") for k in kinds(img))


def test_staff_line_thickness_is_measured():
    img = clean_crop()
    d = E._dark(img)
    assert 2.5 <= E.line_thickness(d) <= 4.0


def test_filter_default_is_the_staff_cuts_at_medium_or_more(tmp_path):
    p = tmp_path / "bad.csv"
    rows = [("a", "val", "pentagrama-top", "top", "high"), ("b", "train", "grupo-cruza-barra", "right", "medium"), ("c", "test", "cabeza-top", "top", "low"),
            ("e", "val", "pentagrama-bottom", "bottom", "medium"), ("f", "val", "pentagrama-top", "top", "low")]
    with open(p, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["crop", "split", "what", "edge", "confidence", "default_filter", "who", "evidence"])
        for r in rows:
            w.writerow([*r, "yes" if r[2].startswith("pentagrama") and r[4] != "low" else "no", "x", "y"])
    assert F.bad_crops(path=p) == {"a", "e"}  # default: pentagrama-*, medium or high
    assert F.bad_crops("high", path=p) == {"a"}
    assert F.bad_crops("low", path=p) == {"a", "e", "f"}
    assert F.bad_crops("medium", kinds="all", path=p) == {"a", "b", "e"}
    assert F.bad_crops("low", kinds={"cabeza-top"}, path=p) == {"c"}
    F.CSV, old = p, F.CSV  # keep reads the table next to filter.py: patch its path
    try:
        assert F.keep(["a", "b", "c", "d", "e"]) == ["b", "c", "d"]
        assert F.keep([{"id": "a"}, {"id": "z"}], key=lambda r: r["id"]) == [{"id": "z"}]
    finally:
        F.CSV = old


def test_the_real_table_has_the_user_example_and_a_default_filter_column():
    assert "liszt__rhapsodies_ii__p0057__l1__c1" in F.bad_crops()
    rows = F._rows()
    assert all(r["default_filter"] in ("yes", "no") for r in rows)
    assert {r["crop"] for r in rows if r["default_filter"] == "yes"} == F.bad_crops()


def test_a_beam_is_uniform_and_a_slur_end_tapers():
    m = np.zeros((200, 300), np.uint8)
    cv2.rectangle(m, (20, 90), (200, 101), 1, -1)
    med, std = E._uniform(m, cv2.minAreaRect(cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0][0]))
    assert 11 <= med <= 12.5 and std <= 1.0
    t = np.zeros((200, 300), np.uint8)
    cv2.fillPoly(t, [np.array([[20, 100], [220, 90], [220, 100], [20, 102]])], 1)  # a wedge
    med2, std2 = E._uniform(t, cv2.minAreaRect(cv2.findContours(t, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0][0]))
    assert std2 > 1.6


def test_text_like_counts_letters():
    stats = np.array([[0, 0, 500, 500, 9], [100, 100, 12, 20, 1], [120, 100, 12, 20, 1], [140, 102, 12, 18, 1], [160, 100, 12, 20, 1]])
    assert E._text_like(stats, 130, 110, 24, skip=-1)
    assert not E._text_like(stats[:3], 130, 110, 24, skip=-1)
