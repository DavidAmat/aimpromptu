"""The three sets of the full chain (Phase 3B.3.5): `gval` (granular val, 190 crops), `gtest` (granular test, 187), `pval` (pasajes val with a truth, 243 of the 261 of the split).

Only ids and split files are read here (never a truth): the granular sets by the page group of ``lab/granular/tiles.py`` in ``dataset/granular/splits.csv`` and the crops that have a
match record and an OCR; ``pval`` by ``dataset/samples/splits-3.1.csv`` and the existence of ``dataset/samples/ann/<crop>.ann``.
"""

from __future__ import annotations

import csv
import functools
from pathlib import Path

OCR_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = OCR_ROOT / "dataset" / "samples"
SPLITS_31 = SAMPLES / "splits-3.1.csv"
ANN = SAMPLES / "ann"
ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/full")
SETS = ("gval", "gtest", "pval")
GRANULAR = {"gval": "val", "gtest": "test"}
SCENE_SPLIT = {"gval": "val", "gtest": "test", "pval": "pval"}  # the split name under the scene root (index-<split>.json, lineas-<split>/, crops-<split>/)


# 3B.4.0: the tuning sets of Phase 3B.4 (no write-once guard; not in ``SETS``, which are the measured-once sets of 3B.3.5): ``gtrain`` (granular train, 642 crops; the detectors saw
# them: examples and a number marked "train"), ``pdev`` (pasajes dev of ``splits-3.1.csv`` with a truth, 150 of the 154, minus the 17 that are granular test crops (``gtest_in_pdev``): 133, none of them
# a test page). Their scenes live under ``/mnt/ssd2/aimpromptu/ocr/granular/base4/<set>/scenes``.
TUNING_SETS = ("gval", "gtrain", "pdev")
TUNING_SCENE_SPLIT = {"gval": "val", "gtrain": "train", "pdev": "pdev"}
TUNING_GRANULAR = {"gval": "val", "gtrain": "train"}


def set_dir(set_name: str, root: Path | None = None) -> Path:
    return Path(root or ROOT) / set_name


@functools.cache
def crops_of(set_name: str) -> tuple[str, ...]:
    """The crop ids of a set, sorted."""
    if set_name in GRANULAR:
        from ..det.silencios import known as K

        return tuple(K.crops_of(GRANULAR[set_name]))
    if set_name == "pval":
        with open(SPLITS_31, newline="") as f:
            ids = [r["crop"] for r in csv.DictReader(f) if r["split"] == "val"]
        return tuple(sorted(c for c in ids if (ANN / f"{c}.ann").is_file()))
    if set_name == "gtrain":
        from ..det.silencios import known as K

        return tuple(K.crops_of("train"))
    if set_name == "pdev":
        return tuple(c for c in _pdev_with_truth() if c not in set(gtest_in_pdev()))
    raise ValueError(f"unknown set {set_name!r}: one of {SETS + ('gtrain', 'pdev')}")


@functools.lru_cache(maxsize=1)
def _pdev_with_truth() -> tuple[str, ...]:
    with open(SPLITS_31, newline="") as f:
        ids = [r["crop"] for r in csv.DictReader(f) if r["split"] == "dev"]
    return tuple(sorted(c for c in ids if (ANN / f"{c}.ann").is_file()))


@functools.lru_cache(maxsize=1)
def gtest_in_pdev() -> tuple[str, ...]:
    """the pasajes dev crops (with a truth) that are granular test crops (ids only): left out of ``crops_of("pdev")``, listed in ``base4/pdev/gtest-crops.txt``"""
    g = set(crops_of("gtest"))
    return tuple(c for c in _pdev_with_truth() if c in g)


@functools.lru_cache(maxsize=1)
def _owner() -> dict:
    out: dict = {}
    for s in SETS:
        for c in crops_of(s):
            out.setdefault(c, s)
    return out


def split_of(crop: str) -> str | None:
    """The set of a crop (None: in none)."""
    return _owner().get(crop)

