"""The final run of Phase 3B.4.7 on granular val (``gval``) and pasajes dev (``pdev``): scene-6 readings -> the LLM checker -> the place guard -> the same-head fix.

Stages written to ``/mnt/ssd2/aimpromptu/ocr/granular/final4/<set>/<stage>/<crop>.ann`` (+ ``.boxes.json``): ``reader`` (the scene-6 readings), ``checker`` (best-v2 applied),
``checker+guard`` (the place guard on the checker's corrections), ``final`` (the same-head fix, last). See ``README.md``.
"""

from __future__ import annotations

from pathlib import Path

from .. import base4

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/final4")
SCENE6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
GRANULAR = Path("/mnt/ssd2/aimpromptu/ocr/granular")
SETS = ("gval", "pdev")
STAGES = ("reader", "checker", "checker+guard", "final")
#: the checker's inputs folder name (``checker/inputs/<name>/v2/<crop>/``) and answers folder (``checker/answers/<name>/<run>/``)
INPUTS_NAME = {"gval": "f4-gval", "pdev": "f4-pdev"}
#: the OCR of today, for the checker's patches: granular's for gval, the one of 3B.4.0 for pdev
OCR_DIR = {"gval": GRANULAR / "ocr", "pdev": base4.set_dir("pdev") / "ocr"}
SPLIT = base4.SCENE_SPLIT  # gval -> val, pdev -> pdev
RUN = "best-v2"


def set_dir(set_name: str) -> Path:
    return OUT / set_name


def crops_of(set_name: str) -> list[str]:
    return base4.crops_of(set_name)


def scenes_dir(set_name: str) -> Path:
    """the scene-6 scene root of a set (``index-<split>.json``, ``lineas-<split>/``)"""
    return SCENE6 / set_name / "scenes"
