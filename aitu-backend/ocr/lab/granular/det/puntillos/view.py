"""Drawing helpers: zoomed cells around an item with boxes in colours, and contact sheets (always look at a drawn case zoomed in before believing a number).

    cell(img, centre, boxes, half=(110, 80), zoom=3, title="")  ->  BGR image;   sheet(cells, cols=4) -> one image."""
from __future__ import annotations
import cv2, numpy as np

COL = {"truth": (0, 160, 0), "pred": (0, 0, 220), "head": (200, 120, 0), "other": (150, 150, 150), "num": (0, 140, 255), "bracket": (200, 0, 200), "text": (120, 120, 0), "unk": (0, 200, 220)}


def cell(img, centre, boxes, half=(110, 80), zoom=3, title=""):
    """``boxes`` = [(box, colour name or BGR, label)]"""
    H, W = img.shape[:2]; cx, cy = centre
    x0, y0 = int(max(0, min(cx - half[0], W - 2 * half[0]))), int(max(0, min(cy - half[1], H - 2 * half[1])))
    x1, y1 = min(W, x0 + 2 * half[0]), min(H, y0 + 2 * half[1])
    sub = img[y0:y1, x0:x1]
    sub = cv2.cvtColor(sub, cv2.COLOR_GRAY2BGR) if sub.ndim == 2 else sub.copy()
    sub = cv2.resize(sub, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    for b, col, lab in boxes:
        col = COL.get(col, col) if isinstance(col, str) else col
        a = ((b[0] - x0) * zoom, (b[1] - y0) * zoom); e = ((b[2] - x0) * zoom, (b[3] - y0) * zoom)
        if e[0] < 0 or a[0] > sub.shape[1] or e[1] < 0 or a[1] > sub.shape[0]: continue
        cv2.rectangle(sub, (int(a[0]), int(a[1])), (int(e[0]), int(e[1])), col, 1)
        if lab: cv2.putText(sub, str(lab), (int(a[0]), max(10, int(a[1]) - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1)
    out = np.full((sub.shape[0] + 16, 2 * half[0] * zoom, 3), 255, np.uint8)
    out[16:16 + sub.shape[0], :sub.shape[1]] = sub
    if title: cv2.putText(out, title[:70], (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 0), 1)
    return cv2.copyMakeBorder(out, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=(0, 0, 0))


def sheet(cells, cols=3):
    if not cells: return np.full((10, 10, 3), 255, np.uint8)
    h = max(c.shape[0] for c in cells); w = max(c.shape[1] for c in cells)
    pad = [cv2.copyMakeBorder(c, 0, h - c.shape[0], 0, w - c.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for c in cells]
    while len(pad) % cols: pad.append(np.full((h, w, 3), 255, np.uint8))
    return np.vstack([np.hstack(pad[i:i + cols]) for i in range(0, len(pad), cols)])
