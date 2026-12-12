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


def set_dir(set_name: str, root: Path | None = None) -> Path:
    return Path(root or ROOT) / set_name


@functools.lru_cache(maxsize=None)
def crops_of(set_name: str) -> tuple[str, ...]:
    """The crop ids of a set, sorted."""
    if set_name in GRANULAR:
        from ..det.silencios import known as K

        return tuple(K.crops_of(GRANULAR[set_name]))
    if set_name == "pval":
        with open(SPLITS_31, newline="") as f:
            ids = [r["crop"] for r in csv.DictReader(f) if r["split"] == "val"]
        return tuple(sorted(c for c in ids if (ANN / f"{c}.ann").is_file()))
    raise ValueError(f"unknown set {set_name!r}: one of {SETS}")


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

