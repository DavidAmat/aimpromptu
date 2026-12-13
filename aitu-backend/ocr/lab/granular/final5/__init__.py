"""The final stage of round 2 of Phase 3B.4 (3B.4.11), offline: no LLM call anywhere in this folder.

``final5`` runs the stages of ``final4`` on any folder of readings (scene-6, scene-7) with the checker's STORED answers (``checker/answers/f4-<set>/best-v2``): a crop gets its stored answer only when
the reading it was asked on equals the new reading (text and box head ids); otherwise it is ``stale`` and has no checker. Policy "c + guard" (every correction kind but ``sign``, the place guard), the subgrupos
guard (switch), then the same-head fix. ``choose.py`` picks at most N crops for a later checker run from facts that need no truth; ``budget.py`` simulates that budget on gval and pdev.
Data: ``/mnt/ssd2/aimpromptu/ocr/granular/final5/<set>/<input-name>/``. Sets: tuning sets only (``gval``, ``pdev``); pval, gtest and the granular / pasajes test are never opened here.
"""

from __future__ import annotations

from pathlib import Path

from .. import base4
from ..final4 import INPUTS_NAME, OCR_DIR, RUN, SPLIT  # noqa: F401  (the stored checker's names: f4-<set>, best-v2, the OCR of each set, the scene split)

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/final5")
GRANULAR = Path("/mnt/ssd2/aimpromptu/ocr/granular")
SETS = ("gval", "pdev")
#: the correction kinds of the chosen policy "c" (final4/policy-chosen.json): every kind but ``sign``
OPS_C = ("add", "figure", "place", "remove")


def check_set(set_name: str) -> str:
    if set_name not in SETS:
        raise ValueError(f"final5 works on the tuning sets {SETS} only (never pval or gtest): {set_name!r}")
    return set_name


def crops_of(set_name: str) -> list[str]:
    return base4.crops_of(check_set(set_name))


def input_name(readings: Path) -> str:
    """``.../scene6/gval/reader`` -> ``scene6`` (the folder that names the input); anything else: the parent's name"""
    p = Path(readings).resolve()
    return p.parent.parent.name if p.name == "reader" else p.parent.name


def run_dir(set_name: str, name: str) -> Path:
    return OUT / check_set(set_name) / name
