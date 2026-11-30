"""The OCR that reads nothing: the context line of the crop and no column or mark (the floor of the metrics)."""

from __future__ import annotations

from pathlib import Path

from aitu_ocr.dataset import Crop


def read(crops: list[Crop], images_root: Path, **options) -> dict[str, str]:
    return {c.id: f"ann 1\n{c.ctx.strip()}\n" for c in crops}
