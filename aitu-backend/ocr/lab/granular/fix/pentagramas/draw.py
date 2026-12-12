"""Drawings for the supervisor: the found staffs on the línea image (given = green, added = red, cut = orange, found-but-not-new = blue)."""
from __future__ import annotations

import cv2
import numpy as np

GREEN, RED, ORANGE, BLUE = (0, 160, 0), (0, 0, 230), (0, 140, 255), (230, 80, 0)


def draw_staff(canvas, cols, color, x0=None, x1=None, label="", step=8, thick=2):
    W = cols.shape[1]
    xs = np.flatnonzero(~np.isnan(cols[0]))
    if xs.size == 0:
        return
    a, b = (int(xs[0]), int(xs[-1])) if x0 is None else (int(x0), int(x1))
    for k in range(5):
        pts = np.array([[x, cols[k, x]] for x in range(max(a, 0), min(b, W - 1) + 1, step) if not np.isnan(cols[k, x])], np.int32)
        if len(pts) > 1:
            cv2.polylines(canvas, [pts.reshape(-1, 1, 2)], False, color, thick)
    if label:
        y = int(np.nanmin(cols[0, a:b + 1]))
        cv2.putText(canvas, label, (a + 6, max(18, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)


def draw(img, layers, path, scale=0.5):
    """layers: [(cols (5, W), colour, label)]"""
    c = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    for cols, colour, label in layers:
        draw_staff(c, cols, colour, label=label)
    c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path), c)
