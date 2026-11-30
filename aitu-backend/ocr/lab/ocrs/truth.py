"""The OCR that gives back the ground truth: it must score 1.0 everywhere (a check of the runner and the metrics)."""

from __future__ import annotations

from pathlib import Path

from aitu_ocr.dataset import Crop


def read(crops: list[Crop], images_root: Path, **options) -> dict[str, str]:
    return {c.id: c.ann_path.read_text(encoding="utf-8") for c in crops}
