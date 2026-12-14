# Copied from aitu-backend/ocr/lab/granular/det/otros/rules.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The rules of the Trinos detector (``det/README.md`` section 12): staff helpers, the note of a sign, and the hard rules as a check over EVERY prediction (``check_pred``)."""
from __future__ import annotations
import numpy as np
from ..claves.rules import Staff, staffs_from_seg, staffs_from_ocr, staffs_for_tile, find_staffs, SP  # noqa: F401
from ..octavas.rules import pentagrama_of  # noqa: F401


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def inter(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def area(b): return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def note_of(sign_box, kind, heads, staffs, tol_sp=2.0, reach_sp=14.0):
    """the head of the note that has the sign: the nearest column under the sign (over it when the sign is printed under the note). ``heads`` = boxes of every head of the image.
    -> (head box, pentagrama index) or (None, None). The column is looked for at the middle of the letters (``tr``, ``tr-zigzag``) or of the zigzag."""
    x, _ = ctr(sign_box); x -= 0.2 * SP; y0, y1 = sign_box[1], sign_box[3]; best = None
    for hb in heads:
        hx, hy = ctr(hb); dx = abs(hx - x) / SP
        if dx > tol_sp: continue
        below = hy > y1 - 0.3 * SP; dy = (hy - y1) / SP if below else (y0 - hy) / SP
        if dy > reach_sp: continue
        key = (0 if below else 1, dx + 0.15 * max(0.0, dy))
        if best is None or key < best[0]: best = (key, hb)
    if best is None: return None, None
    hb = best[1]; hx, hy = ctr(hb); p, _, _ = pentagrama_of(staffs, hx, hy) if staffs else (None, None, None)
    return hb, p


def check_pred(pred: dict, img: np.ndarray, staffs, thr: float = 0.5, heads=()) -> list:
    """The user's hard rules over EVERY trino with score >= thr: the box whole, tight and nothing else in it (no head of a note inside, ink on each side of the box's frame), nothing of another pentagrama (a sign is
    over its own note's pentagrama), the wave a wavy line (not vertical), the note's column under the sign. -> [{"rule", "box", ...}]"""
    import cv2
    H, W = img.shape; ink = img < min(205, int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)) + 40); out = []
    for t in pred["trinos"]:
        if t["score"] < thr: continue
        v = lambda rule, **k: out.append({"rule": rule, "box": t["box"], **k})
        for name in ("box", "wave"):
            b = t.get(name)
            if b is None: continue
            x0, y0, x1, y1 = [int(round(q)) for q in b]; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1); sub = ink[y0:y1 + 1, x0:x1 + 1]
            if sub.size == 0 or not sub.any(): v(f"{name}-empty"); continue
            if not (sub[:, :3].any() and sub[:, -3:].any() and sub[:3].any() and sub[-3:].any()): v(f"{name}-not-tight")
            for hb in heads:
                if inter(b, hb) > 0.25 * min(area(b), area(hb)): v(f"{name}-holds-a-head", head=hb); break
        if t["wave"] is not None and (t["wave"][3] - t["wave"][1]) > 1.8 * SP: v("wave-vertical")
        if t["note"] and t["note"].get("box") is not None and t["pentagrama"] is not None and staffs:
            if t["note"]["box"][1] < t["box"][1] - 20 * SP: v("note-far")
    return out
