"""The image-code-only baseline of the Octavas detector (no network): the same decode as ``predict.py`` on maps made by plain code. ``--run imgcode`` in ``predict.py`` / ``measure_lineas.py``.

dash map: the ink (Otsu) without the long horizontal runs (staff lines, ledger lines: a run of 41 px or more), its connected components that are short and flat (3-45 px wide, at most 8 px tall, wider than
1.3 x tall) or a dot; number map: the compact blobs of 0.7-2.4 staff spaces tall, at most 3.5 wide, that are no dash. The code cannot tell an 8 from a 5 or a letter: the number is whatever blob
stands before the dash chain."""
from __future__ import annotations
import cv2, numpy as np


def maps(img: np.ndarray) -> np.ndarray:
    H, W = img.shape; thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)); ink = (img < thr).astype(np.uint8)
    longrun = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, 41), np.uint8)); longrun = cv2.dilate(longrun, np.ones((3, 1), np.uint8)); ink2 = ink & (1 - longrun)
    n, lab, st, _ = cv2.connectedComponentsWithStats(ink2, connectivity=8); P = np.zeros((3, H, W), np.float32); dash = np.zeros(n, bool); blob = np.zeros(n, bool)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 3: continue
        if (3 <= w <= 45 and h <= 8 and w >= 1.3 * h) or (w <= 6 and h <= 6 and a >= 3): dash[i] = True
        elif 0.7 * 24 <= h <= 2.4 * 24 and w <= 3.5 * 24 and w >= 6: blob[i] = True
    P[0] = dash[lab] * 0.95; P[1] = blob[lab] * 0.9
    return P.reshape(3, H // 2 * 2 // 2, 2, W // 2 * 2 // 2, 2)[:, :, :, :, :].max((2, 4)) if H % 2 == 0 and W % 2 == 0 else cv2.resize(P.transpose(1, 2, 0), ((W + 1) // 2, (H + 1) // 2), interpolation=cv2.INTER_AREA).transpose(2, 0, 1) * 1.0
