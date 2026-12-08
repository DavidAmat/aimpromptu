"""`aggregate` on a small made-up set, computed by hand."""

import pytest

from aitu_ocr.metrics import aggregate, compare

W = "ann 1\nctx U=treble L=bass key=0\n"
B = W + "U: E5:8 up b1 L: C3,G3:4\nU: F5:8 up b1\nU: G5:4 L: E3:4\nbar\n"  # 6 heads, 1 bar
G = W + "U: B4:8 gr/\nU: C5:4 L: C3:4\nbar\n"  # 3 heads, 1 bar


def test_aggregate_by_hand():
    right = compare(B, B)  # 1, 7/7, 6/6
    moved = compare(B, B.replace("U: F5:8 up b1", "U: G5:8 up b1"))  # 0, (7-2)/(7+1), 5/7
    grace = compare(G, G.replace(" gr/", ""))  # 0, 3/4, 3/3
    assert (moved.items_right, moved.items_truth, moved.items_extra) == (5, 7, 1)  # strict
    assert (moved.heads_right_place, moved.heads_truth, moved.heads_extra) == (5, 6, 1)
    rows = [
        ("s1", "figuras", "negras", right),
        ("s2", "figuras", "corcheas", moved),
        ("s3", "adornos", "gr", grace),
    ]
    got = aggregate(rows)
    g = got["global"]
    assert g["samples"] == 3
    # strict: every difference counts
    assert g["accuracy (strict)"] == pytest.approx(1 / 3)
    assert g["accuracy (intra-muestra, strict)"] == pytest.approx((1 + 5 / 8 + 3 / 4) / 3)
    assert g["accuracy (notas, place)"] == pytest.approx((6 + 5 + 3) / (6 + 7 + 3))  # pooled, not a mean
    # critical differences only: E5's grupo is minor (6 of 8 items right); the grace read as a normal head is minor too
    assert g["accuracy"] == pytest.approx(2 / 3)
    assert g["accuracy (intra-muestra)"] == pytest.approx((1 + 6 / 8 + 1) / 3)
    assert g["accuracy (notas)"] == pytest.approx((6 + 5 + 3) / (6 + 7 + 3))
    assert (g["critical"], g["minor"]) == (2, 2)  # F5 missing, G5 extra; E5's grupo and B4's adorno
    f = got["sections"]["figuras"]
    assert (f["accuracy"], f["samples"]) == (0.5, 2)
    assert f["accuracy (intra-muestra)"] == pytest.approx((1 + 6 / 8) / 2)
    assert f["accuracy (intra-muestra, strict)"] == pytest.approx((1 + 5 / 8) / 2)
    assert f["accuracy (notas)"] == pytest.approx(11 / 13)
    a = got["sections"]["adornos"]
    assert (a["accuracy"], a["accuracy (intra-muestra)"]) == (1.0, 1.0)
    assert (a["accuracy (notas)"], a["accuracy (notas, place)"]) == (1.0, 1.0)
    assert (a["accuracy (strict)"], a["accuracy (intra-muestra, strict)"]) == (0.0, 0.75)
    assert got["subsections"]["figuras"]["negras"] == {
        "accuracy": 1.0,
        "accuracy (intra-muestra)": 1.0,
        "accuracy (notas)": 1.0,
        "accuracy (strict)": 1.0,
        "accuracy (intra-muestra, strict)": 1.0,
        "accuracy (notas, place)": 1.0,
        "critical": 0,
        "minor": 0,
        "samples": 1,
    }
    assert got["subsections"]["figuras"]["corcheas"]["accuracy (notas)"] == pytest.approx(5 / 7)
    assert set(got["subsections"]) == {"figuras", "adornos"}


def test_aggregate_of_nothing():
    assert aggregate([])["global"]["samples"] == 0
