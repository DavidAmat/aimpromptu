# Copied from aitu-backend/ocr/lab/granular/det/otros/tail.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The wavy line after the letters "tr" that the network missed: a row of small pieces of ink (or one long wavy piece), right of the letters, low in their height, with short gaps. ``band``: the (y0, y1) to look in, when the line has started. Not a ligadura (a long piece whose height changes)."""
import cv2, numpy as np

SP = 24.0


def wave_after(img, box, limit=None, band=None, min_w=1.8, min_turns=4):
    """-> the box of the wavy line right of the letters ``box``, or None. ``limit``: x it never passes"""
    x0, y0, x1, y1 = [int(round(v)) for v in box]; H, W = img.shape; h = y1 - y0; ya, yb = max(0, int(y0 + 0.1 * h)), min(H, int(y1 + 0.25 * h))
    if band: ya, yb = max(0, int(band[0])), min(H, int(band[1]))
    xe = min(W, int(limit or W), x1 + int(40 * SP))
    if xe - x1 < 20: return None
    roi = (img[ya:yb, x1 + 1:xe] < 140).astype(np.uint8); n, _, st, _ = cv2.connectedComponentsWithStats(roi, connectivity=8); P = []
    for k in range(1, n):
        x, y, w, hh, ar = st[k]
        if w >= 8 and 3 <= hh <= 15 and w >= 1.3 * hh and y > 0 and y + hh < yb - ya: P.append((x, y, w, hh))
    P.sort(); row = []
    for p in P:
        if not row:
            if p[0] <= 1.0 * SP: row.append(p)
            continue
        q = row[-1]
        if p[0] - (q[0] + q[2]) <= 0.6 * SP and abs((p[1] + p[3] / 2) - (q[1] + q[3] / 2)) <= 5: row.append(p)
    if not row: return None
    b = [min(p[0] for p in row), min(p[1] for p in row), max(p[0] + p[2] for p in row), max(p[1] + p[3] for p in row)]
    if b[2] - b[0] < min_w * SP or b[3] - b[1] > 18: return None
    # wavy: the middle of the ink goes up and down at least 3 times along the line
    part = roi[b[1]:b[3], b[0]:b[2]]; mid = np.array([np.mean(np.nonzero(c)[0]) if c.any() else np.nan for c in part.T]); mid = mid[~np.isnan(mid)]
    if len(mid) < 12: return None
    k = np.convolve(mid, np.ones(3) / 3, "valid"); turns, last, d = 0, k[0], 0
    for v in k:
        if abs(v - last) >= 1.2:
            s = 1 if v > last else -1
            if s != d: turns += 1; d = s
            last = v
        elif (v - last) * d > 0: last = v
    if turns < min_turns: return None
    return [x1 + 1 + b[0], ya + b[1], x1 + 1 + b[2], ya + b[3]]


def extend(img, wave):
    """the wave box up to the real end of its line (the network often gives only the first part)"""
    w = list(wave)
    for _ in range(6):
        e = wave_after(img, w, band=(w[1] - 6, w[3] + 6), min_w=0.8, min_turns=2)
        if e is None: break
        w = [w[0], min(w[1], e[1]), e[2], max(w[3], e[3])]
    return w
