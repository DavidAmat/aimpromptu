# Copied from aitu-backend/ocr/lab/granular/det/grupos/staffs.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The pentagramas of an image as an optional input of the Grupos detector (the rule of ``lab/granular/det/README.md`` section 2.1).

``Staffs(lines)``: ``lines`` = one list per pentagrama of five lines ``(x0, y0, x1, y1)`` in the pixels of the image, top pentagrama first (the ``staffs`` of
``granular/ocr/<crop>.json`` hold them, name and lines; a tile is the crop shifted by its ``tile_box``: ``Staffs.of_ocr(ocr, dx, dy)``). Only the five lines
of each pentagrama are used, never the OCR's notes.

    st.ys(x)            (n, 5) y of every line of every pentagrama at x
    st.of_point(x, y)   the pentagrama whose middle line is the nearest (None when there is none)
    st.inside(x, y)     the pentagramas whose five lines enclose y at x, with a margin ``m`` px
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

SP = 24.0
OCR = Path(__file__).resolve().parents[4]
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")


def line_y(line, x: float) -> float:
    x0, y0, x1, y1 = line
    return y0 if x1 == x0 else y0 + (y1 - y0) * (min(max(x, x0), x1) - x0) / (x1 - x0)


class Staffs:
    def __init__(self, lines):
        self.lines = [[tuple(float(v) for v in ln) for ln in s] for s in lines if len(s) == 5]

    @classmethod
    def of_ocr(cls, ocr: dict, dx: float = 0.0, dy: float = 0.0) -> "Staffs":
        """The staffs of an OCR JSON (crop pixels) in the pixels of a window that starts at (dx, dy) of the crop."""
        return cls([[(a - dx, b - dy, c - dx, d - dy) for a, b, c, d in s["lines"]] for s in ocr.get("staffs", [])])

    def __len__(self):
        return len(self.lines)

    def ys(self, x: float) -> np.ndarray:
        return np.array([[line_y(ln, x) for ln in s] for s in self.lines]).reshape(-1, 5)

    def of_point(self, x: float, y: float):
        if not self.lines:
            return None
        ys = self.ys(x)
        return int(np.argmin(np.abs(ys[:, 2] - y)))

    def inside(self, x: float, y: float, m: float = 0.0) -> list[int]:
        if not self.lines:
            return []
        ys = self.ys(x)
        return [i for i in range(len(ys)) if ys[i, 0] - m <= y <= ys[i, 4] + m]

    def x_range(self):
        return (min(ln[0] for s in self.lines for ln in s), max(ln[2] for s in self.lines for ln in s)) if self.lines else (0.0, 0.0)


_TILES: dict | None = None


def tile_info(name: str):
    """(crop, tile file, tile_box) of a granular tile id, or None."""
    global _TILES
    if _TILES is None:
        _TILES = {}
        for line in open(OCR / "dataset" / "granular" / "samples.jsonl"):
            s = json.loads(line)
            _TILES[s["id"]] = (s["crop"], s["tile"], s["tile_box"])
    return _TILES.get(name)


def item_inputs(name: str, use_staffs: bool = True):
    """(grey image or None, Staffs or None) of a name: a crop id (``<crop>``) or a granular tile id (``<crop>#<categoria>-<n>``; its pentagramas are the crop's, moved by
    the tile's box). The names of a raw-cache file use ``@`` for ``#``."""
    name = name.replace("@", "#")
    if "#" in name:
        ti = tile_info(name)
        if ti is None:
            return None, None
        crop, tile, box = ti
        img = cv2.imread(str(GRAN / "tiles" / tile), cv2.IMREAD_GRAYSCALE)
        dx, dy = box[0], box[1]
    else:
        crop, dx, dy = name, 0, 0
        img = cv2.imread(str(CROPS / f"{name}.png"), cv2.IMREAD_GRAYSCALE)
    st = None
    f = GRAN / "ocr" / f"{crop}.json"
    if use_staffs and f.is_file():
        st = Staffs.of_ocr(json.loads(f.read_text()), dx, dy)
    return img, st
