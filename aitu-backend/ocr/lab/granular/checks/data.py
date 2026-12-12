"""The truths of the musical checks (README section 5): the pasajes crops of granular ``train`` and ``val``.

A crop is in ``crops("train")`` when its pasajes split (``dataset/samples/splits-3.1.csv``) is ``train`` or ``dev``, the granular split of
its page group is the asked one, and it has a ``dataset/samples/ann/<crop>.ann``. Granular ``test`` and the pasajes ``val`` / ``test`` crops
are never read.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

OCR_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = OCR_ROOT / "dataset" / "samples"
ANN_DIR = SAMPLES / "ann"
SPLITS_31 = SAMPLES / "splits-3.1.csv"
GRANULAR_SPLITS = OCR_ROOT / "dataset" / "granular" / "splits.csv"
OUT_DIR = Path("/mnt/ssd2/aimpromptu/ocr/granular/checks")

SPLITS = ("train", "val")
_CROP = re.compile(r"^(?P<pdf>.+)__p(?P<page>\d+)__l\d+")


@lru_cache(maxsize=1)
def _lists() -> dict[str, list[str]]:
    from lab.granular.tiles import group_of

    with open(GRANULAR_SPLITS, newline="", encoding="utf-8") as f:
        gsplit = {r["group"]: r["split"] for r in csv.DictReader(f)}
    out: dict[str, list[str]] = {s: [] for s in SPLITS}
    with open(SPLITS_31, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in sorted(rows, key=lambda r: r["crop"]):
        if r["split"] not in ("train", "dev"):
            continue
        m = _CROP.match(r["crop"])
        if not m:
            continue
        split = gsplit.get(group_of(m.group("pdf"), int(m.group("page"))))
        if split in out and (ANN_DIR / f"{r['crop']}.ann").is_file():
            out[split].append(r["crop"])
    return out


def crops(split: str) -> list[str]:
    """The crop ids (sorted) of ``split`` ("train" or "val"); "test" is refused."""
    if split not in SPLITS:
        raise ValueError(f"the split is one of {SPLITS}, not {split!r} (granular test is never opened here)")
    return list(_lists()[split])


def truth(crop: str) -> str:
    """The text of ``dataset/samples/ann/<crop>.ann``."""
    return (ANN_DIR / f"{crop}.ann").read_text(encoding="utf-8")
