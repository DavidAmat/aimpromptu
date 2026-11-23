"""Text on a page: the boxes of a general text detector (plan 02b, phase 5c).

The reader's network takes some letters of words for note heads (the "o" of "poco", the "a" of "accel.", the note of a metronome mark). Its own ``text``
mask does not help where it matters: a letter the network takes for a head is painted head, not text. A general text detector sees the whole word, so the
letter it took for a head lies inside the word's box.

The detector is the PP-OCRv6 small detection model of PaddleOCR (DB, differentiable binarisation: a map of the probability that a pixel is text, cut at a
threshold, each part grown into a box), 9.6 MB, Apache-2.0 for code and weights, run in ONNX form by OpenCV, which the reader already uses. Its boxes are
not trusted alone: it also boxes a flat with its head ("b" and "o") and a lone hollow head (an "o"). :func:`text_share` therefore asks the network how much
of a box's ink is text, and the rule in ``symbols.heads_in_text`` acts only on heads that their ledger lines do not prove.

The model file is ``ppocr-v6-det-small.onnx`` (from the RapidOCR 3.10.0 package, sha256 090f04ab..., ``models.json``). The caller names it with
:func:`use` (``aitu_backend.omr.models.load`` does), or with the environment variable ``OMR_TEXT_MODEL``; with no file, no head is checked for text.
"""

from __future__ import annotations

import os
import warnings
from functools import lru_cache
from pathlib import Path

import numpy as np

__all__ = ["MODEL", "boxes", "detector", "text_share", "use"]

MODEL: Path | None = Path(os.environ["OMR_TEXT_MODEL"]) if os.environ.get("OMR_TEXT_MODEL") else None
THRESH = 0.3  # a pixel is text over this probability (PaddleOCR's default)
BOX_THRESH = 0.5  # a part is a box when its mean probability is at least this (PaddleOCR's default)
UNCLIP = 1.6  # a part grows by its area times this over its perimeter on each side (PaddleOCR's default): the map is thinner than the letters


@lru_cache(maxsize=1)
def detector():
    """The detection network, or None when its file is missing (then no head is checked for text, and a warning says so once)."""
    try:
        import cv2
    except ImportError:
        return None
    if MODEL is None or not MODEL.exists():
        warnings.warn(f"no text detector at {MODEL}: heads are not checked for text", stacklevel=2)
        return None
    return cv2.dnn.readNet(str(MODEL))


def use(path: str | Path | None) -> None:
    """The text detector's file from now on (``None``: none)."""
    global MODEL
    MODEL = Path(path) if path is not None else None
    detector.cache_clear()


def boxes(net, gray: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Axis-aligned text boxes ``(x0, y0, x1, y1)`` of a grey image (0 = black), in its pixels. The image is padded white to a multiple of 32."""
    import cv2

    h, w = gray.shape
    hh, ww = (h + 31) // 32 * 32, (w + 31) // 32 * 32
    pad = np.full((hh, ww), 255, np.uint8)
    pad[:h, :w] = gray
    x = (np.repeat(pad[None], 3, 0).astype(np.float32) / 255.0 - 0.5) / 0.5
    net.setInput(x[None])
    p = net.forward().reshape(hh, ww)[:h, :w]
    bit = cv2.dilate((p > THRESH).astype(np.uint8), np.ones((2, 2), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(bit, connectivity=8)
    out = []
    for k in range(1, n):
        x0, y0, bw, bh, area = st[k]
        if min(bw, bh) < 3 or float(p[lab == k].mean()) < BOX_THRESH:
            continue
        d = bw * bh * UNCLIP / (2 * (bw + bh))
        out.append((max(0.0, x0 - d), max(0.0, y0 - d), min(float(w), x0 + bw + d), min(float(h), y0 + bh + d)))
    return out


def text_share(text: np.ndarray, ink: np.ndarray, box: tuple[float, float, float, float]) -> float:
    """The share of the ink inside a box that the network's ``text`` mask covers (0 when the box holds no ink)."""
    x0, y0, x1, y1 = max(0, int(box[0])), max(0, int(box[1])), int(np.ceil(box[2])), int(np.ceil(box[3]))
    i = ink[y0:y1, x0:x1]
    n = int(i.sum())
    return float((i & text[y0:y1, x0:x1]).sum()) / n if n else 0.0
