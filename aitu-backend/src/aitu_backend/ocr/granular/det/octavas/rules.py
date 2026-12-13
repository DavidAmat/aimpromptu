# Copied from aitu-backend/ocr/lab/granular/det/octavas/rules.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Staff helpers of the Octavas detector (imports the staffs of ``det.claves.rules``; the pentagrama of a line and its side)."""
from __future__ import annotations
import numpy as np
from ..claves.rules import Staff, staffs_from_seg, staffs_from_ocr, staffs_for_tile, find_staffs, SP  # noqa: F401


def local_sp(staffs, x):
    for st in staffs:
        if st.x0 <= x <= st.x1: return st.sp(x)
    return None


def staff_x0(staffs, pent):
    return staffs[pent].x0 if pent is not None and 0 <= pent < len(staffs) else None


def pentagrama_of(staffs, x, y):
    """-> (index of the nearest pentagrama, "above" | "below" | "inside", distance in spaces from the staff's band (top line .. bottom line) or None). The nearest one by the distance to its band."""
    best = None
    for i, st in enumerate(staffs):
        xx = min(max(x, st.x0), st.x1); t, b = st.top(xx), st.bot(xx); sp = max(1.0, (b - t) / 4.0)
        if y < t: d, s = (t - y) / sp, "above"
        elif y > b: d, s = (y - b) / sp, "below"
        else: d, s = 0.0, "inside"
        if best is None or d < best[0]: best = (d, i, s)
    if best is None: return None, "above", None
    d, i, s = best
    if s == "below":
        # a line in the gap between two pentagramas is the 8va of the LOWER one (written above it); 8vb is a line below the last pentagrama of the línea
        lower = [(st.top(min(max(x, st.x0), st.x1)) - y, j) for j, st in enumerate(staffs) if st.top(min(max(x, st.x0), st.x1)) - 0.3 * st.sp(x) > y]
        if lower:
            g, j = min(lower); return j, "above", g / max(1.0, staffs[j].sp(x))
    return i, s, d if s != "inside" else 0.0


def side_of(staffs, y):
    return pentagrama_of(staffs, 0, y)[1]


def check_pred(pred: dict, img: np.ndarray, staffs, thr: float = 0.4) -> list[dict]:
    """The hard rules of ``det/README.md`` section 7 as a check over EVERY octava of a prediction with score >= thr (the user's rules: boxes whole, tight, nothing else; two octavas never share a dash; the kind agrees
    with the side; the number stands before the line; a line is not inside a pentagrama). -> [{"rule", "box", ...}]"""
    import cv2
    ink = img < min(205, int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180)) + 40); H, W = img.shape; out = []; os_ = [o for o in pred["octavas"] if o["score"] >= thr]
    for i, o in enumerate(os_):
        x0, y0, x1, y1 = [int(round(v)) for v in o["linea"]]; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1); v = lambda rule, **k: out.append({"rule": rule, "box": o["linea"], **k})
        if x1 - x0 < 2 * SP: v("line-short")
        sub = ink[y0:y1 + 1, x0:x1 + 1]
        if sub.size and (not sub[:, :4].any() or not sub[:, -4:].any() or not sub[:3].any() or not sub[-3:].any()) and not (not o["has_start"] and x0 <= 1) and not (not o["has_end"] and x1 >= W - 1): v("line-not-tight")
        if o.get("numero"):
            a, b, c, d = [int(round(q)) for q in o["numero"]]; s2 = ink[max(0, b):d + 1, max(0, a):c + 1]
            if s2.size == 0 or not s2.any(): v("number-empty")
            elif s2.any(1)[:2].any() is False or not (s2[:, :2].any() and s2[:, -2:].any() and s2[:2].any() and s2[-2:].any()): v("number-not-tight")
            if o["numero"][2] > o["linea"][0] + 2 * SP or o["numero"][0] < o["linea"][0] - 6 * SP: v("number-not-before-line")
        if o["pentagrama"] is not None and staffs:
            st = staffs[o["pentagrama"]]; xm = min(max((x0 + x1) / 2, st.x0), st.x1); yc = (o["linea"][1] + o["linea"][3]) / 2
            if st.top(xm) - 0.3 * st.sp(xm) <= yc <= st.bot(xm) + 0.3 * st.sp(xm): v("line-inside-pentagrama")
        if (o["kind"] in ("8va", "15ma")) != (o["side"] == "above"): v("kind-side")
        for j, q in enumerate(os_[:i]):
            if min(o["linea"][2], q["linea"][2]) - max(o["linea"][0], q["linea"][0]) > 0.5 * SP and abs((o["linea"][1] + o["linea"][3]) / 2 - (q["linea"][1] + q["linea"][3]) / 2) < 1.5 * SP: v("two-octavas-share-dashes", other=q["linea"])
    return out
