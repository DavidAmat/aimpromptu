# Copied from aitu-backend/ocr/lab/granular/det/figuras/read.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Readers of a unit: hollow or filled head, and the ganchos of a palo. ``RuleReader`` reads them on the ink (the first measure of what rules alone give); ``NetReader`` (``readnet.py``) is the small
network that replaces what the rules get wrong."""
from __future__ import annotations
import cv2, numpy as np

SP = 24.0


def _bands(ic, x, half=None):
    half = (ic.lw // 2 + 2) if half is None else half; out = []
    for s in ic.staffs:
        if not (s.x0 - 4 <= x <= s.x1 + 4): continue
        for k in range(5): out.append(s._at(k, x))
    return [(int(round(y)) - half, int(round(y)) + half + 1) for y in out]


def head_fill(ic, box) -> float:
    """fraction of ink in the middle of a head, the rows of the staff lines left out: ~1 for a filled head, ~0 for a hollow one"""
    cx, cy = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3]); w, h = box[2] - box[0], box[3] - box[1]
    x0, x1, y0, y1 = int(round(cx - 0.22 * w)), int(round(cx + 0.22 * w)), int(round(cy - 0.22 * h)), int(round(cy + 0.22 * h))
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(ic.W, max(x1, x0 + 1)), min(ic.H, max(y1, y0 + 1))
    sub = ic.ink[y0:y1, x0:x1]
    if sub.size == 0: return 1.0
    rows = np.ones(sub.shape[0], bool)
    for a, b in _bands(ic, cx): rows[max(0, a - y0):max(0, b - y0)] = False
    if rows.sum() >= 3: return float(sub[rows].mean())
    return float(sub.mean())


class RuleReader:
    def hollow(self, ic, box):
        f = head_fill(ic, box)
        return f < 0.5, abs(f - 0.5) * 2

    def ganchos(self, ic, palo, up, heads):
        """(count 0..4, box of the flag or None, confidence)"""
        fb = flag_box(ic, palo, up, heads)
        if fb is None: return 0, None, 0.6
        h = (fb[3] - fb[1]) / SP
        n = 1 if h < 2.85 else 2 if h < 3.7 else 3 if h < 4.6 else 4
        return n, fb, 0.5


def stroke_count(ic, palo, up, heads, L=4.4 * SP, cols=(3, 4, 5, 6, 7)):
    """the number of strokes (ganchos or trémolo strokes) that leave the right side of a palo near its free end, counted on the ink: the runs of ink (3 px or more thick) that a column a few px right of the stem
    crosses between the tip and 4.4 spaces towards the heads (rows of staff lines, of the heads and of a línea gruesa far wider than a stroke left out), the most common count over the columns. -> (count, [counts])"""
    edge = stem_edge(ic, palo); tip = palo[1] if up else palo[3]
    y0, y1 = (int(tip - 0.3 * SP), int(min(tip + L, palo[3]))) if up else (int(max(tip - L, palo[1])), int(tip + 0.3 * SP))
    y0, y1 = max(0, y0), min(ic.H, y1); res = []
    ink = ic.nll
    for d in cols:
        x = int(round(edge)) + d
        if not 0 <= x < ic.W: continue
        col = ink[y0:y1, x].copy()
        for b in heads: col[max(0, int(b[1] - 3) - y0):max(0, int(b[3] + 3) - y0)] = False if b[0] - 6 <= x <= b[2] + 6 else col[max(0, int(b[1] - 3) - y0):max(0, int(b[3] + 3) - y0)]
        n = 0; run = 0
        for v in col:
            if v: run += 1
            else:
                if run >= 3: n += 1
                run = 0
        if run >= 3: n += 1
        res.append(n)
    if not res: return 0, []
    vals, cnt = np.unique(res, return_counts=True)
    return int(vals[int(np.argmax(cnt))]), res


def stem_edge(ic, palo):
    """x of the right edge of the stem (the thin ink run at the middle of the palo)"""
    x = int(round(0.5 * (palo[0] + palo[2]))); y0, y1 = int(palo[1]), int(palo[3]); es = []
    for y in range(max(0, y0 + 4), min(ic.H, y1 - 4), 2):
        row = ic.loose[y]; c = x
        if not row[c]:
            ok = [c + d for d in (-1, 1, -2, 2, -3, 3) if 0 <= c + d < ic.W and row[c + d]]
            if not ok: continue
            c = ok[0]
        b = c
        while b < ic.W - 1 and row[b + 1]: b += 1
        a = c
        while a > 0 and row[a - 1]: a -= 1
        if b - a + 1 <= 10: es.append(b + 1)
    return float(np.median(es)) if es else float(palo[2])


def _flag_mask(ic, ink, palo, up, heads, edge, wy0, wy1, wx0, wx1, dil):
    sub = ink[wy0:wy1, wx0:wx1].copy()
    for b in heads:
        sub[max(0, int(b[1] - 3) - wy0):max(0, int(b[3] + 3) - wy0), max(0, int(b[0] - 3) - wx0):max(0, int(b[2] + 3) - wx0)] = False
    s8 = sub.astype(np.uint8)
    hz = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.7 * SP)), 1))) > 0
    vt = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, ic.lw + 3))) > 0
    sub &= ~(hz & ~vt)
    s8 = sub.astype(np.uint8); bm = np.zeros(sub.shape, bool)
    for a, b in _bands(ic, edge + 0.5 * SP): bm[max(0, a - wy0):max(0, b - wy0), :] = True
    d = (cv2.dilate(s8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dil, dil))) > 0) | ((cv2.dilate(s8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0) & bm)   # a tail that crosses a staff line is joined across its band
    n, lab = cv2.connectedComponents(d.astype(np.uint8), connectivity=8)
    return sub, lab, n


def flag_box(ic, palo, up, heads, faint="loose", wmul=1.5, Lmul=4.4, dil=7, follow=True):
    """the WHOLE flag at the free end of the palo: [x0, y0, x1, y1] or None. The flag is found on the loose ink (the level the matcher measured it on); when the print is faint (``follow``) the stroke is followed to its
    end on the fainter ink: the pieces of faint ink that touch the flag, thin and in the window, are part of it (a faint tail of the lens-shaped ganchos of some prints)"""
    edge = stem_edge(ic, palo); tip = palo[1] if up else palo[3]
    L = Lmul * SP
    wy0, wy1 = (int(tip - 0.3 * SP), int(tip + L)) if up else (int(tip - L), int(tip + 0.3 * SP))
    if up: wy1 = min(wy1, int(palo[3]))
    else: wy0 = max(wy0, int(palo[1]))
    wy0, wy1 = max(0, wy0), min(ic.H, wy1); wx0, wx1 = int(edge + 1), int(min(ic.W, edge + wmul * SP))
    if wy1 - wy0 < 4 or wx1 - wx0 < 3: return None
    sub, lab, n = _flag_mask(ic, ic.nl if faint is False else ic.nll if faint == "loose" else ic.nlf, palo, up, heads, edge, wy0, wy1, wx0, wx1, dil)
    keep = []
    for k in range(1, n):
        ys, xs = np.nonzero((lab == k) & sub)
        if len(ys) >= 12 and xs.min() <= 5: keep.append(k)
    if not keep: return None
    m = np.isin(lab, keep) & sub
    if follow:   # the stroke on the faint ink: the pieces that touch what was found, within the same window
        subf, labf, nf = _flag_mask(ic, ic.nlf, palo, up, heads, edge, wy0, wy1, wx0, wx1, 5)
        ids = np.unique(labf[m & (labf > 0)])
        mf = np.isin(labf, ids[ids > 0]) & subf
        if mf.sum() <= 2.2 * m.sum(): m = m | mf   # (a faint component far bigger than the flag is something else joined to it: a slur, a beam; not taken)
    m = trim_flag(m); ys, xs = np.nonzero(m)
    return [float(wx0 + xs.min()), float(wy0 + ys.min()), float(wx0 + xs.max() + 1), float(wy0 + ys.max() + 1)]


def trim_flag(m):
    """takes away from a flag's mask what is not its stroke: the thin flat remains of a staff line (or any other small piece) that stand beside it, so that the box is tight. The stroke = the biggest piece, and the pieces
    that continue it (taller than 5 px, starting at most 3 px beyond its right side)"""
    n, lab, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
    if n <= 2 and n > 1:
        k0 = 1
    else: k0 = 1 + int(np.argmax(st[1:, 4]))
    out = lab == k0; x1 = st[k0][0] + st[k0][2]
    for k in sorted(range(1, n), key=lambda k: st[k][0]):
        if k == k0: continue
        x, y, w, h, a = st[k]
        if (h > 5 and x <= x1 + 3) or (x + w <= x1 and a >= 6): out |= lab == k; x1 = max(x1, x + w)
    while True:   # the right columns that hold only a flat piece (a staff line's remain glued to the stroke): no column of a stroke's end has less than 3 px of ink while the next ones to its left have more
        cols = out.sum(0); xs = np.nonzero(cols)[0]
        if len(xs) < 8 or cols[xs[-4:]].max() > 3: break
        runs = np.nonzero(out[:, xs[-4:]].any(1))[0]
        if runs.max() - runs.min() > 4: break   # a stroke leaves the column at more than one height, or is steep: it is the flag
        out[:, xs[-1]] = False
    return out


def hole_area(ic, box) -> int:
    """the biggest white area (4-connected, staff lines out) in the middle of a head box (central 60 %): ~185 px for a hollow head, under 20 for the specks of a filled one"""
    cx, cy = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3]); w, h = box[2] - box[0], box[3] - box[1]
    sub = ic.nl[max(0, int(cy - 0.3 * h)):int(cy + 0.3 * h), max(0, int(cx - 0.3 * w)):int(cx + 0.3 * w)]
    if sub.size == 0: return 0
    n, lab, st, _ = cv2.connectedComponentsWithStats((~sub).astype(np.uint8), connectivity=4)
    if n <= 1: return 0
    a = int(st[1:, 4].max()); t = int(st[1:, 4].sum())
    return a if (a >= 40 or t < 40 or a < 20) else 40   # white in pieces (a ledger line through the hole): counts when it adds up to 40 px with a piece of 20
