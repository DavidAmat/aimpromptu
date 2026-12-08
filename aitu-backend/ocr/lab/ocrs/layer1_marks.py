"""Layer 1 (3.1.4.5, round v4): clef changes from the ink, with no class of the net.

A clef printed inside the crop (a change, at the start of the crop or before a bar line) is a compact dark blob inside the staff band, left over when the
staff lines, the heads (the net's), the bar lines and the stems are taken away: a clef de sol is tall (at least 3.6 staff spaces, with its loops), a clef
de fa about 2-3.5 spaces tall and as wide as tall (with its two dots, joined by a closing). Accidentals (narrow), beams (flat and long), rests and
text outside the band do not pass. Returns [(pentagrama index, x, clef)]; a clef equal to the one in force is left to the caller.
"""
from __future__ import annotations

import cv2
import numpy as np

SP = 24.0


def clef_blobs(ink: np.ndarray, own: list, heads: list, stems: list, bars_x: list, xr: tuple, x_from: float | None = None) -> list[tuple[int, float, float, str]]:
    """-> [(pentagrama index, x left, x right, "treble" | "bass")]."""
    from lab.ocrs.layer1_staff import ys_of

    H, W = ink.shape
    m = ink.astype(np.uint8) * 255
    lines = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(2.5 * SP), 1)))
    lines = cv2.dilate(lines, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 3)))
    m[lines > 0] = 0
    for h in heads:
        cv2.circle(m, (int(h.x), int(h.y)), int(13 if not h.small else 9), 0, -1)
    for bx in bars_x:
        m[:, max(int(bx) - 3, 0):int(bx) + 4] = 0
    for s in stems:  # a stem is a thin vertical line: cut it out
        x0 = max(int(s.x) - 3, 0)
        m[int(min(s.tip, s.base)):int(max(s.tip, s.base)) + 1, x0:int(s.x) + 4] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7)))
    n, lab, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), connectivity=8)
    out = []
    lo = xr[0] + 0.3 * SP if x_from is None else max(xr[0], x_from)
    for k in range(1, n):
        x, y, w, h, area = st[k]
        if x < lo or x + w > xr[1] + 0.5 * SP:
            continue
        cy = y + h / 2
        for si, s in enumerate(own):
            ln = ys_of(s, x + w / 2)
            sp = (ln[4] - ln[0]) / 4
            if not (ln[0] - 0.3 * sp <= cy <= ln[4] + 0.3 * sp):
                continue
            hs, ws = h / sp, w / sp
            fill = area / max(w * h, 1)
            if 3.6 <= hs <= 7.5 and 1.0 <= ws <= 2.8 and fill > 0.25:
                out.append((si, float(x), float(x + w), "treble"))
            elif 1.9 <= hs <= 3.6 and 1.5 <= ws <= 3.0 and 0.65 <= ws / hs <= 1.5 and fill > 0.3:
                out.append((si, float(x), float(x + w), "bass"))
            break
    return out
