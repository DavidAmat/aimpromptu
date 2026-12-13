"""Pasajes val (pval) once with the chain of round 2 (Phase 3B.4.11): scene-7 readings, the LLM checker on at most 50 calls chosen by code, the guards, the same-head fix. A thin driver over the existing code.

Data: ``/mnt/ssd2/aimpromptu/ocr/granular/pval7/`` (``scenes-5/``, ``pent/``, ``scene6/``, ``scene7/``, ``reader/``, ``choose/``, ``final/``, ``measure.{md,json}``, ``calls-count.json``). Notes: ``context/implementations/08-ocr-best/08-implementation-phase-3B.4.11-pval.md``.
Every guarded step goes through ``full/once.py`` with ``REASON``. Nothing here opens a truth except ``measure.py`` (claimed as ``pval measure``).
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/pval7")
SPLIT = "pval"
SET = "pval"
INPUTS_NAME = "pval7"
RUN = "best-v2"
REASON = "3B.4.11 round 2: scene-7 chain, the user's word of 2026-12-13"
HARD_STOP = 55  # claude -p calls in all


def scenes5() -> Path:
    return ROOT / "scenes-5"


def pent() -> Path:
    return ROOT / "pent"


def scene6() -> Path:
    return ROOT / "scene6" / "scenes"


def scene7() -> Path:
    return ROOT / "scene7" / "scenes"


def reader() -> Path:
    return ROOT / "reader"


def register_split() -> None:
    """``base4.posthoc`` knows the split names of the tuning sets only: add ``pval`` for this process (a dict update, nothing on disk)"""
    from ..base4 import SCENE_SPLIT

    SCENE_SPLIT.setdefault(SET, SPLIT)
