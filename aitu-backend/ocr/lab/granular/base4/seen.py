"""Which ``pdev`` crops lie on pages that the detectors saw (the page group is in granular train).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.base4.seen      # writes base4/pdev/seen-pages.csv

The granular splits cut whole page groups (``tiles.group_of``: (pdf, page) joined through ``same_as``) into train / val / test (``dataset/granular/splits.csv``); the detectors of 3B.2 trained on the
tiles (``samples.jsonl``) of the train groups. A pdev crop is ``seen`` when the page group of its page is in granular train (whether or not that very crop has tiles: ``crop_tiles`` says it), ``unseen``
otherwise (its group is in granular val). The 17 pdev crops on granular test pages are left out of ``pdev`` altogether (``gtest_crops``). Only ids and split files are read.
"""

from __future__ import annotations

import csv
import functools
import json
import re
import sys
from pathlib import Path

from . import ROOT, crops_of

OCR_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = OCR_ROOT / "dataset" / "granular" / "samples.jsonl"
SPLITS = OCR_ROOT / "dataset" / "granular" / "splits.csv"
PAGE = re.compile(r"^(?P<pdf>.+)__p(?P<page>\d+)__l\d+__c[\d-]+$")


@functools.lru_cache(maxsize=1)
def tile_crops() -> frozenset:
    """the crops that hold at least one tile of ``samples.jsonl``"""
    out = set()
    with open(SAMPLES) as f:
        for line in f:
            if line.strip():
                out.add(json.loads(line)["crop"])
    return frozenset(out)


@functools.lru_cache(maxsize=1)
def _group_split() -> dict:
    with open(SPLITS, newline="") as f:
        return {r["group"]: r["split"] for r in csv.DictReader(f)}


def page_of(crop: str) -> tuple[str, int]:
    m = PAGE.match(crop)
    if not m:
        raise ValueError(f"not a crop id: {crop!r}")
    return m["pdf"], int(m["page"])


def granular_split(crop: str) -> str:
    """the granular split of the crop's page group: train / val / test, or "none" """
    from ..tiles import group_of

    pdf, page = page_of(crop)
    return _group_split().get(group_of(pdf, page), "none")


def seen(crop: str) -> bool:
    return granular_split(crop) == "train"


def rows(crops=None) -> list[dict]:
    crops = list(crops if crops is not None else crops_of("pdev"))
    tc = tile_crops()
    out = []
    for c in crops:
        pdf, page = page_of(c)
        gs = granular_split(c)
        out.append({"crop": c, "seen": "yes" if gs == "train" else "no", "granular_split": gs, "pdf": pdf, "page": page, "crop_tiles": "yes" if c in tc else "no"})
    return out


def unseen_crops(crops=None) -> list[str]:
    return [r["crop"] for r in rows(crops) if r["seen"] == "no"]


def gtest_crops() -> list[str]:
    """the 17 pasajes dev crops that are granular test crops: not in ``crops_of("pdev")``, never read, measured or looked at (``pdev/gtest-crops.txt``)"""
    from ..full import sets

    return list(sets.gtest_in_pdev())


def write_gtest_list(path: Path | None = None) -> Path:
    path = Path(path or ROOT / "pdev" / "gtest-crops.txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(gtest_crops()) + "\n")
    return path


def write(path: Path | None = None) -> Path:
    path = Path(path or ROOT / "pdev" / "seen-pages.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    rs = rows()
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, ["crop", "seen", "granular_split", "pdf", "page", "crop_tiles"])
        w.writeheader()
        w.writerows(rs)
    return path


def load(path: Path | None = None) -> dict:
    """crop -> True (seen) / False, from the written file"""
    path = Path(path or ROOT / "pdev" / "seen-pages.csv")
    with open(path, newline="") as f:
        return {r["crop"]: r["seen"] == "yes" for r in csv.DictReader(f)}


def main() -> int:
    p = write()
    write_gtest_list()
    rs = rows()
    n = sum(r["seen"] == "yes" for r in rs)
    from collections import Counter

    print(f"{p}: {len(rs)} pdev crops, seen {n}, unseen {len(rs) - n}; granular split of the unseen: {dict(Counter(r['granular_split'] for r in rs if r['seen'] == 'no'))}; crops with tiles: {sum(r['crop_tiles'] == 'yes' for r in rs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
