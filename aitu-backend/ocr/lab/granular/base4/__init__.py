"""The shared base of Phase 3B.4 (3B.4.0): scenes, readings and measures of ``gval``, ``gtrain`` and ``pdev``; see ``README.md``."""

from __future__ import annotations

from pathlib import Path

from ..full import sets

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
SETS = sets.TUNING_SETS  # ("gval", "gtrain", "pdev")
SCENE_SPLIT = sets.TUNING_SCENE_SPLIT  # the split name under a scene root: index-<split>.json, lineas-<split>/, crops-<split>/
SCENE_VERSION = "scene-5"


def set_dir(set_name: str, root: Path | None = None) -> Path:
    if set_name not in SETS:
        raise ValueError(f"unknown set {set_name!r}: one of {SETS}")
    return Path(root or ROOT) / set_name


def scenes_dir(set_name: str, root: Path | None = None) -> Path:
    """the scene root of the base (holds ``index-<split>.json``, ``lineas-<split>/``, ``crops-<split>/``)"""
    return set_dir(set_name, root) / "scenes"


def reader_dir(set_name: str, root: Path | None = None) -> Path:
    return set_dir(set_name, root) / "reader"


def crops_of(set_name: str) -> list[str]:
    return list(sets.crops_of(set_name))
