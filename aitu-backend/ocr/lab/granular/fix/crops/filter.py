"""The bad pasajes crops (3B.4.1, gate G4: "algunos crops cortan grupos o la mitad del pentagrama; esas muestras las quitamos"), to take out of the measures and the bench.

    from lab.granular.fix.crops.filter import bad_crops, keep
    drop = bad_crops()                                   # the default: a staff cut at the top / bottom with >= 3 lines inside (pentagrama-top|bottom, high or medium)
    crops = keep(all_crop_ids)                           # the crops minus those
    crops = keep(all_crop_ids, kinds="all", min_confidence="medium")        # also the groups cut at an edge (for the user to decide)
    crops = keep(all_crop_ids, kinds={"grupo-cruza-barra"}, min_confidence="low")

How the measures and the bench should call it: every score on the pasajes crops (pasajes val / dev / test of ``dataset/samples/splits-3.1.csv``) is computed on ``keep(crops)`` and the bench reports
how many crops it dropped per split (``len(crops) - len(kept)``); the same ids are dropped from train when a model is fitted, never from the list the user reviews. ``keep`` keeps the order of its
input and accepts crop ids (str) or any object when ``key`` says how to read the id (``keep(rows, key=lambda r: r["id"])``). The table is ``bad-crops.csv`` next to this file (one row per crop and
kind: crop, split, what, edge, confidence, default_filter, who, evidence), made by ``flag.py`` from the crop images only; ``default_filter`` = yes for the rows ``bad_crops()`` returns; ``who`` says
which tool cut the crop (the segmenter's línea ink box for a top / bottom cut, its bar lines for a left / right cut), so a cut is fixed in the segmenter, not in a crop.

Kinds: ``pentagrama-top|bottom`` (a staff with fewer than 5 lines inside: high = 4 lines, long; medium = 3; low = 1-2 lines, default_filter no); ``grupo-cruza-barra`` (a beam crosses a printed bar line and
is cut at the edge: a musical case, not a crop error; low when it is not connected to a staff of the crop); ``grupo-vecino`` (a beam only in the margin beyond the bar line); ``grupo-top|bottom`` (a stem
with a solid head, or a beam, touching the edge and connected to a staff of the crop); ``cabeza-top|bottom`` (unreliable); ``footnote-cortado`` (a cut below the lowest hand staff: the truth never writes
a footnote).
"""

from __future__ import annotations

import csv
from pathlib import Path

CSV = Path(__file__).with_name("bad-crops.csv")
RANK = {"low": 0, "medium": 1, "high": 2}


def _rows(path: Path | None = None) -> list[dict]:
    with open(path or CSV, newline="") as fh:
        return list(csv.DictReader(fh))


DEFAULT_KINDS = ("pentagrama-top", "pentagrama-bottom")


def bad_crops(min_confidence: str = "medium", kinds=DEFAULT_KINDS, path: Path | None = None) -> set[str]:
    """ids of the crops with a finding of at least ``min_confidence`` and of one of ``kinds`` (default the staff cuts; ``"all"`` or None = every kind)"""
    lo = RANK[min_confidence]
    kinds = None if kinds in (None, "all") else set(kinds)
    return {r["crop"] for r in _rows(path) if RANK[r["confidence"]] >= lo and (kinds is None or r["what"] in kinds)}


def keep(crops, key=None, **kw) -> list:
    """``crops`` minus the bad ones (``bad_crops(**kw)``), in the same order; ``key`` maps an item to its crop id (the item itself by default)"""
    bad = bad_crops(**kw)
    return [c for c in crops if (key(c) if key else c) not in bad]
