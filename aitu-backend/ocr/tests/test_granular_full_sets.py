"""The three sets of the full chain (3B.3.5): sizes and disjointness, from ids and split files only (no truth is read)."""

import csv
from pathlib import Path

import pytest

DATA = Path("/mnt/ssd2/aimpromptu/ocr/granular")
pytestmark = pytest.mark.skipif(not (DATA / "match").exists(), reason="/mnt/ssd2 granular data absent")

from lab.granular.full import sets  # noqa: E402
from lab.granular.reader import perfect as P  # noqa: E402


def test_sizes():
    assert len(sets.crops_of("gval")) == 190
    assert len(sets.crops_of("gtest")) == 187
    assert len(sets.crops_of("pval")) == 243


def test_disjoint_and_sorted():
    a, b, c = (set(sets.crops_of(s)) for s in sets.SETS)
    assert not (a & b) and not (a & c) and not (b & c)
    for s in sets.SETS:
        assert list(sets.crops_of(s)) == sorted(sets.crops_of(s))


def test_granular_sets_are_the_granular_splits():
    assert set(sets.crops_of("gval")) == set(P.crops_of("val"))
    assert set(sets.crops_of("gtest")) == set(P.crops_of("test"))


def test_pval_is_pasajes_val_with_a_truth():
    with open(sets.SPLITS_31, newline="") as f:
        split = {r["crop"]: r["split"] for r in csv.DictReader(f)}
    pval = sets.crops_of("pval")
    assert all(split[c] == "val" and (sets.ANN / f"{c}.ann").is_file() for c in pval)
    assert sum(1 for s in split.values() if s == "val") == 261  # 18 of them have no truth: not measured by the bench either
    # the granular sets never take a crop of pasajes val
    for s in ("gval", "gtest"):
        assert all(split[c] != "val" for c in sets.crops_of(s))


def test_split_of():
    assert sets.split_of(sets.crops_of("gtest")[0]) == "gtest"
    assert sets.split_of(sets.crops_of("pval")[-1]) == "pval"
    assert sets.split_of(sets.crops_of("gval")[3]) == "gval"
    assert sets.split_of("nope") is None
    assert sets.SCENE_SPLIT == {"gval": "val", "gtest": "test", "pval": "pval"}
