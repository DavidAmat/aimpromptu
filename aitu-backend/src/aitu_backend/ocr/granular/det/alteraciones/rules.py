# Copied from aitu-backend/ocr/lab/granular/det/alteraciones/rules.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The place of a sign and the RULE CHECKS of the contract (``lab/granular/det/README.md`` sections 2.1 and 8; the user's hard rules), run by ``predict.py`` before it writes a prediction and by ``measure.py``
over EVERY prediction of the split that reaches the threshold (so what ``predict.py`` did not take out is seen here too).

Rules (a violation is named): ``out-of-image`` (the box leaves the image), ``empty`` (no ink in it), ``not-tight`` (a white border of more than 3 px on a side of the ink inside it), ``size`` (the box is
not as wide and as tall as the whole sign of its kind: too small = a sign cut, too wide = two signs; there is no ink-ring check for a cut: the truth's own boxes fail it 34 % of the time, a stem or a line passes through them; the ranges of ``lab/granular/alteraciones.SIZE``, the ones every box of the truth obeys), ``two-signs`` (another sign's box lies inside this box: one sign per box), ``duplicate`` (two boxes of the same sign), ``no-pentagrama``,
``leaves-pentagrama`` (the box lies over the lines of ANOTHER pentagrama), ``place`` (the reported ``place`` is not the one the box and the staff lines give), ``on-armadura`` (it overlaps a sign or the box of
an armadura found by the Claves and Armadura detector), ``bemoles-pressed`` (two bemoles side by side at one height are ONE doble bemol).
``place`` = the note height the sign stands at, in half staff spaces from the bottom line (0 = bottom line, 1 = the space over it...; the samples' ``place``): the anchor of the sign (the middle of a
sostenido, becuadro or doble sostenido; the bowl of a bemol, low in its box) is at the height of its head. The anchor is a fixed fraction of the box's height (fitted on the 2 300 boxes of the TRAIN truth)."""
from __future__ import annotations
import cv2, numpy as np
from ..claves.rules import Staff, staffs_from_ocr, staffs_from_seg, staffs_for_tile, find_staffs, pentagrama_of, tight_box, POS, ink_of, lines_of  # noqa: F401
from ... import tiles as T

SP = 24.0
KINDS = ("sostenido", "bemol", "becuadro", "doble-sostenido", "doble-bemol")
ANCHOR = {"sostenido": 0.51, "bemol": 0.7225, "becuadro": 0.5025, "doble-sostenido": 0.46, "doble-bemol": 0.698}   # fitted on the TRAIN truth (exact place 96-98 %; val 94-100 %)
SIZE = {"sostenido": (0.55, 1.6, 1.3, 3.7), "becuadro": (0.4, 1.35, 1.3, 4.1), "bemol": (0.45, 1.45, 1.2, 3.4), "doble-sostenido": (0.55, 1.6, 0.55, 1.6), "doble-bemol": (0.9, 2.5, 1.2, 3.4)}   # (min w, max w, min h, max h) in staff spaces
TYPICAL_H = {"sostenido": 2.98, "bemol": 2.45, "becuadro": 3.08, "doble-sostenido": 1.09, "doble-bemol": 2.44}   # median height (spaces) of the truth's signs: ``small`` is below 0.75 of it
PLACE_RANGE = (-12, 20)
def longest_run(m):
    best = cur = 0
    for v in m:
        cur = cur + 1 if v else 0; best = max(best, cur)
    return best


def nl_of(img: np.ndarray, staffs: list[Staff]):
    """(the ink of the signs, the ink, thr, line thickness): the staff lines taken out SOFTLY (``tiles.remove_lines_soft``: a line pixel stays where a symbol touches the band above or below it), the ink the
    truth's boxes are tight on (their white border on it is at most 2 px for 95 % of the 3 000 boxes; with ``remove_lines`` 29 % of them have more than 3 px, the tip of a sign that crosses a line is cut)"""
    ink, thr = ink_of(img)
    if not staffs: return ink, ink, thr, 3
    lw = T.line_thickness(ink, lines_of(staffs))
    return T.remove_lines_soft(ink, lines_of(staffs), lw), ink, thr, lw


def pent_of(staffs: list[Staff], x: float, y: float, far: float = 7.0):
    """the pentagrama nearest (vertically) to the point: a sign far above or below its staff (notes on ledger lines) belongs to the staff its head is nearest to, within ``far`` staff spaces"""
    best = None
    for i, s in enumerate(staffs):
        if not (s.x0 - 8 <= x <= s.x1 + 8): continue
        t, b = s.top(x), s.bot(x); sp = (b - t) / 4.0
        if sp <= 0: continue
        d = 0.0 if t <= y <= b else min(abs(y - t), abs(y - b))
        if d <= far * sp and (best is None or d < best[0]): best = (d, i)
    return best[1] if best else None


def place_of(box, kind: str, staffs: list[Staff], pent: int | None = None):
    """(pentagrama, place) of a sign from its box: the pentagrama that holds the anchor best (``pentagrama_of`` of the anchor point), the place from that staff's lines at the box's x"""
    cx = (box[0] + box[2]) / 2; ay = box[1] + ANCHOR[kind] * (box[3] - box[1])
    if pent is None: pent = pent_of(staffs, cx, ay) if staffs else None
    if pent is None: return None, None
    s = staffs[pent]; t, b = s.top(cx), s.bot(cx); sp = (b - t) / 4.0
    if sp <= 0: return pent, None
    return pent, int(round((b - ay) / (sp / 2.0)))


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def inside(a, b):
    """share of the smaller box that lies in the other"""
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def area(b): return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def centre_in(a, b):
    cx, cy = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    return b[0] <= cx <= b[2] and b[1] <= cy <= b[3]


def refine(nl: np.ndarray, box, kind: str, sp: float = SP):
    """The box of the sign on the ink: when the sign's connected piece(s) in the box (staff lines out) are a whole sign by themselves (their union fits the kind's size), the union's box (a box cut a few
    px short is whole again); else the tight box of the ink inside ``box`` (a sign that touches a head or a slur). -> [x0, y0, x1, y1] or None (no ink)"""
    H, W = nl.shape; p = 8
    x0, y0, x1, y1 = int(max(0, np.floor(box[0]) - p)), int(max(0, np.floor(box[1]) - p)), int(min(W, np.ceil(box[2]) + p)), int(min(H, np.ceil(box[3]) + p))
    if x1 <= x0 or y1 <= y0: return None
    sub = nl[y0:y1, x0:x1].astype(np.uint8)
    if not sub.any(): return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    bx = [box[0] - x0, box[1] - y0, box[2] - x0, box[3] - y0]; keep = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 6: continue
        iw = min(x + w, bx[2]) - max(x, bx[0]); ih = min(y + h, bx[3]) - max(y, bx[1])
        if iw > 0 and ih > 0 and (np.count_nonzero(lab[max(0, int(bx[1])):int(bx[3]) + 1, max(0, int(bx[0])):int(bx[2]) + 1] == i) >= 0.4 * a): keep.append(i)
    if keep:
        xs0 = min(st[i][0] for i in keep); ys0 = min(st[i][1] for i in keep); xs1 = max(st[i][0] + st[i][2] for i in keep); ys1 = max(st[i][1] + st[i][3] for i in keep)
        w0, w1, h0, h1 = SIZE[kind]
        if w0 * sp * 0.8 <= xs1 - xs0 <= w1 * sp and h0 * sp * 0.8 <= ys1 - ys0 <= h1 * sp and xs0 >= x0 - x0 - 1 and abs((xs1 - xs0) - (box[2] - box[0])) <= 0.5 * sp and abs((ys1 - ys0) - (box[3] - box[1])) <= 0.8 * sp:
            return [float(x0 + xs0), float(y0 + ys0), float(x0 + xs1), float(y0 + ys1)]
    tb = tight_box(nl, box)
    return [float(v) for v in tb] if tb else None


def check_one(it: dict, nl: np.ndarray, staffs: list[Staff], H: int, W: int) -> list[str]:
    """the violations of one sign (its own box): ``it`` = {box, kind, pentagrama, place}"""
    b, kind = it["box"], it["kind"]; v = []
    if b[0] < -0.5 or b[1] < -0.5 or b[2] > W + 0.5 or b[3] > H + 0.5 or b[2] <= b[0] or b[3] <= b[1]: return ["out-of-image"]
    tb = tight_box(nl, b)
    if tb is None or (tb[2] - tb[0]) * (tb[3] - tb[1]) < 12 or nl[int(max(0, b[1])):int(b[3]), int(max(0, b[0])):int(b[2])].sum() < 15: return ["empty"]
    if max(tb[0] - b[0], tb[1] - b[1], b[2] - tb[2], b[3] - tb[3]) > 3.0: v.append("not-tight")
    if staffs:
        cx = (b[0] + b[2]) / 2; pent = it.get("pentagrama")
        if pent is None: v.append("no-pentagrama")
        else:
            sp = max(1.0, staffs[pent].sp(cx)); w0, w1, h0, h1 = SIZE[kind]; w, h = (b[2] - b[0]) / sp, (b[3] - b[1]) / sp
            if not (w0 * 0.9 <= w <= w1 * 1.05 and h0 * 0.9 <= h <= h1 * 1.05): v.append("size")
            pl = place_of(b, kind, staffs, pent)[1]
            if it.get("place") != pl or pl is None or not PLACE_RANGE[0] <= pl <= PLACE_RANGE[1]: v.append("place")
        for i, s in enumerate(staffs):
            if i == pent or not (s.x0 - 8 <= cx <= s.x1 + 8): continue
            if b[1] < s.bot(cx) - 2 and b[3] > s.top(cx) + 2: v.append("leaves-pentagrama"); break
    return v


def check_pred(pred: dict, img: np.ndarray, staffs: list[Staff], nl: np.ndarray | None = None, arm=None) -> list[dict]:
    """every violation of every sign of one prediction (``pred["alteraciones"]``): [{item: 'alteracion', index, rule}]; ``arm`` = the boxes ({"box"}) of the armaduras and their signs found by
    the Claves and Armadura detector in the same image. Empty = the prediction obeys the rules."""
    if nl is None: nl = nl_of(img, staffs)[0]
    H, W = img.shape; out = []; items = pred.get("alteraciones", [])
    add = lambda i, r: out.append({"item": "alteracion", "index": i, "rule": r})
    for i, it in enumerate(items):
        for r in check_one(it, nl, staffs, H, W): add(i, r)
        for j, o in enumerate(items):
            if j == i: continue
            if j > i and (iou(it["box"], o["box"]) > 0.3 or (inside(it["box"], o["box"]) > 0.6 and it["kind"] == o["kind"])): add(i, "duplicate")
            if inside(o["box"], it["box"]) >= 0.6 and iou(it["box"], o["box"]) <= 0.3 and area(it["box"]) > area(o["box"]): add(i, "two-signs")
            if j > i and it["kind"] == "bemol" == o["kind"] and abs((it["box"][1] + it["box"][3]) / 2 - (o["box"][1] + o["box"][3]) / 2) <= 5 and -6 <= max(it["box"][0], o["box"][0]) - min(it["box"][2], o["box"][2]) <= 4: add(i, "bemoles-pressed")
        for a in arm or []:
            if iou(it["box"], a["box"]) >= 0.3 or inside(it["box"], a["box"]) >= 0.5: add(i, "on-armadura"); break
    return out
