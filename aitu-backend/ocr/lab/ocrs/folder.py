"""An OCR that was run before: reads `<crop id>.ann` from the folder of `--ann-dir`. A crop with no file is left out."""

from __future__ import annotations

from pathlib import Path

from aitu_ocr.dataset import Crop


def read(
    crops: list[Crop], images_root: Path, ann_dir: Path | None = None, **options
) -> dict[str, str]:
    if ann_dir is None:
        raise SystemExit("the OCR `folder` needs --ann-dir <folder with <crop id>.ann files>")
    ann_dir = Path(ann_dir)
    if not ann_dir.is_dir():
        raise SystemExit(f"--ann-dir {ann_dir}: not a folder")
    out = {}
    for c in crops:
        path = ann_dir / f"{c.id}.ann"
        if path.is_file():
            out[c.id] = path.read_text(encoding="utf-8")
    return out
