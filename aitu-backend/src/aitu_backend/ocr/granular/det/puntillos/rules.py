# Copied from aitu-backend/ocr/lab/granular/det/puntillos/rules.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The RULE CHECKS of the contract (``lab/granular/det/README.md`` section 9; the user's hard rules), run by ``predict.py`` over EVERY prediction before it is written (what it takes out goes to
``dropped``) and by ``measure.py`` / ``measure_lineas.py`` over every prediction that reaches the threshold.

``check_pred(pred, img, staffs, nl=None)`` -> [{item: 'puntillo'|'numero', index, rule, detail}]; empty = the prediction obeys. Rules, measured on the truth of train + val (693 + 149 dots, 158 numbers):
PUNTILLO box: ``empty`` (no ink), ``white-border`` (not tight on the ink: more than 2 px between the box and the ink), ``cut`` (the blob of the ink goes on beyond the box: the dot is fused with
  something that is not in the box, or the box holds a piece of something else), ``size`` (a dot is 0.2 to 0.8 staff spaces wide and tall: 99 % of the truth is 7 to 14 px), ``leaves-pentagrama``
  (the box lies over the lines of a pentagrama that is not its own, or no pentagrama is within 3.5 spaces).
PUNTILLO place: ``no-head`` (a dot of a note has a head), ``head-pentagrama`` (the head's pentagrama is not the dot's), ``place-x`` (a first dot starts at most 1.7 spaces right of the head's right edge, not
  more than 0.3 spaces inside it: the truth's maximum is 1.35), ``place-y`` (its centre is within 0.8 space of the head's centre), ``order`` (the second dot of a doble puntillo follows a first one of the same
  head, 0.1 to 1.2 spaces to its right at the same level; at most two dots per head), ``silencio-place`` (a dot of a silencio: right of its box within 1.7 spaces, between its top - 0.6 and its bottom + 0.3).
NUMERO box: ``empty``, ``white-border``, ``cut`` (the digits are whole inside the box and nothing but digits is: no beam, stem, head, bracket line or staff line), ``n`` (2 to 48; two digits only when the box
  is wide enough for two), ``small`` (a number is at least 0.85 spaces tall: a fingering digit is smaller), ``leaves-pentagrama`` (it lies over the lines of two pentagramas, or of none and is far from all),
  ``grupo`` (a grupo that it names is within 3.5 spaces and its x range holds the number's centre +- 0.8 spaces)."""
from __future__ import annotations
import cv2, numpy as np
from ..claves import rules as CR
from ..claves.rules import Staff, find_staffs, nl_of, tight_box, pentagrama_of, staffs_from_ocr, staffs_from_seg, staffs_for_tile  # noqa: F401  (re-exported)

SP = 24.0
WHITE = 2.0   # px of white allowed between a box and its ink


def comps_near(nl: np.ndarray, box, pad: int = 3):
    """connected components of the ink that touch the box (grown by ``pad``): [(x0, y0, x1, y1, area, mask in the window)]; the window's origin is returned too"""
    H, W = nl.shape
    x0, y0, x1, y1 = int(max(0, np.floor(box[0]) - pad)), int(max(0, np.floor(box[1]) - pad)), int(min(W, np.ceil(box[2]) + pad)), int(min(H, np.ceil(box[3]) + pad))
    if x1 <= x0 or y1 <= y0: return [], (x0, y0)
    sub = nl[y0:y1, x0:x1].astype(np.uint8)
    # the component must be followed beyond the window: label a bigger window
    X0, Y0, X1, Y1 = max(0, x0 - 40), max(0, y0 - 40), min(W, x1 + 40), min(H, y1 + 40)
    n, lab, st, _ = cv2.connectedComponentsWithStats(nl[Y0:Y1, X0:X1].astype(np.uint8), connectivity=8); out = []
    seen = np.unique(lab[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0]);
    for i in seen:
        if i == 0: continue
        x, y, w, h, a = st[i]; out.append((X0 + x, Y0 + y, X0 + x + w, Y0 + y + h, int(a), i))
    return out, (X0, Y0)


def opened(ink: np.ndarray, lw: int = 3) -> np.ndarray:
    """the ink opened by a disc a little thicker than a staff line: what ``predict.tight_dot`` boxes (a dot that touches a line or a stem stands alone in it)"""
    return cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(5, int(lw) + 2) | 1,) * 2)) > 0


def _box_checks(box, nl, kind: str, op: np.ndarray | None = None):
    """empty / white-border / cut of one box. kind 'dot' (judged on the opened ink ``op``) or 'digits' (on ``nl``)"""
    v = []
    base = op if (kind == "dot" and op is not None) else nl
    if kind == "dot" and op is not None and int(op[int(max(0, box[1])):int(box[3]), int(max(0, box[0])):int(box[2])].sum()) < 10: base = nl   # a small dot the opening takes away: ``tight_dot`` falls back to the ink without lines too
    tb = tight_box(base, box)
    ink_n = int(base[int(max(0, box[1])):int(box[3]), int(max(0, box[0])):int(box[2])].sum())
    if tb is None or ink_n < (10 if kind == "dot" else 20): return ["empty"]
    if max(tb[0] - box[0], tb[1] - box[1], box[2] - tb[2], box[3] - tb[3]) > (3.0 if kind == "dot" else 4.0): v.append("white-border")
    if kind == "dot":   # a round dot fills 0.4 to 1.0 of its box (a low-resolution scan draws it square); a box that holds a thin stroke is nearly empty
        x0, y0, x1, y1 = int(max(0, box[0])), int(max(0, box[1])), int(min(base.shape[1], box[2])), int(min(base.shape[0], box[3]))
        if float(base[y0:y1, x0:x1].mean()) < 0.4: v.append("cut")
        return v
    if kind == "digits":
        x0, y0, x1, y1 = int(max(0, box[0])), int(max(0, box[1])), int(min(nl.shape[1], box[2])), int(min(nl.shape[0], box[3]))
        for y in range(y0, y1):
            xa, xb = max(0, x0 - 2), min(nl.shape[1], x1 + 2)
            if nl[y, xa:xb].all() and xb - xa >= 0.6 * SP and (y1 - y0) > 4: v.append("cut"); break
        for x in range(x0, x1):
            ya, yb = max(0, y0 - 2), min(nl.shape[0], y1 + 2)
            if nl[ya:yb, x].all() and yb - ya >= 0.8 * SP: v.append("cut"); break
    return v


def near_pentagrama(staffs, box, reach: float = 7.0):
    """the pentagrama nearest to a box (a dot right of a head on many ledger lines stands far from its lines): within ``reach`` spaces of its lines; None otherwise"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; best = None
    for i, s in enumerate(staffs):
        if not (s.x0 - 8 <= cx <= s.x1 + 8): continue
        t, b = s.top(cx), s.bot(cx); sp = max(1.0, (b - t) / 4); d = 0.0 if t <= cy <= b else min(abs(cy - t), abs(cy - b)) / sp
        if d <= reach and (best is None or d < best[0]): best = (d, i)
    return best[1] if best else None


def _dist_to_other_staff(box, staffs, pent):
    cx = (box[0] + box[2]) / 2
    for i, s in enumerate(staffs):
        if i == pent or not (s.x0 - 8 <= cx <= s.x1 + 8): continue
        if box[1] < s.bot(cx) - 2 and box[3] > s.top(cx) + 2: return True
    return False


def check_pred(pred: dict, img: np.ndarray, staffs: list, nl: np.ndarray | None = None) -> list[dict]:
    if nl is None: nl = nl_of(img, staffs)[0]
    from .digits import clean_for_digits
    nld = clean_for_digits(nl, CR.ink_of(img)[0], 3) if pred.get("numeros") else nl   # the digits are judged on the ink as the reader sees it (staff-line gaps filled, beams taken out)
    op = None
    if pred.get("puntillos"):
        _, ink_, _, lw_ = nl_of(img, staffs); op = opened(ink_, lw_)
    out = []
    add = lambda item, i, rule, d="": out.append({"item": item, "index": i, "rule": rule, "detail": d})
    P = pred.get("puntillos", [])
    for i, p in enumerate(P):
        b = p["box"]; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2; w, h = b[2] - b[0], b[3] - b[1]
        for r in _box_checks(b, nl, "dot", op): add("puntillo", i, r)
        if not (0.2 * SP <= w <= 0.8 * SP and 0.2 * SP <= h <= 0.8 * SP): add("puntillo", i, "size", f"{w:.0f}x{h:.0f}")
        pent = near_pentagrama(staffs, b) if staffs else None
        if staffs and pent is None: add("puntillo", i, "leaves-pentagrama", "no pentagrama")
        elif staffs and _dist_to_other_staff(b, staffs, pent): add("puntillo", i, "leaves-pentagrama", "over another")
        hd = p.get("head")
        if p.get("of", "nota") == "nota":
            if hd is None:
                if b[0] >= 2.6 * SP: add("puntillo", i, "no-head")   # a dot at the image's left border may follow a head the border cut
                continue
            hcx, hcy = (hd[0] + hd[2]) / 2, (hd[1] + hd[3]) / 2
            if p.get("order", 1) == 1:
                dx = b[0] - hd[2]
                if not (-0.3 * SP <= dx <= 1.7 * SP): add("puntillo", i, "place-x", f"{dx:.0f}px")
                if abs(cy - hcy) > 0.8 * SP: add("puntillo", i, "place-y", f"{cy - hcy:.0f}px")
            else:
                first = [q for k, q in enumerate(P) if k != i and q.get("order", 1) == 1 and q.get("head") is not None and np.hypot((q["head"][0] + q["head"][2]) / 2 - hcx, (q["head"][1] + q["head"][3]) / 2 - hcy) < 3]
                if not first: add("puntillo", i, "order", "second dot with no first")
                else:
                    f = first[0]["box"]; dx = b[0] - f[2]; dy = cy - (f[1] + f[3]) / 2
                    if not (0.1 * SP <= dx <= 1.2 * SP) or abs(dy) > 0.2 * SP: add("puntillo", i, "order", f"dx {dx:.0f} dy {dy:.0f}")
            if sum(1 for q in P if q.get("head") is not None and np.hypot((q["head"][0] + q["head"][2]) / 2 - hcx, (q["head"][1] + q["head"][3]) / 2 - hcy) < 3) > 2: add("puntillo", i, "order", "more than two dots on a head")
        else:
            if hd is None: add("puntillo", i, "silencio-place", "no silencio"); continue
            dx = b[0] - hd[2]
            if not (-0.35 * SP <= dx <= 1.7 * SP) or not (hd[1] - 0.6 * SP <= cy <= hd[3] + 0.3 * SP): add("puntillo", i, "silencio-place", f"dx {dx:.0f}")
    for i, n in enumerate(pred.get("numeros", [])):
        b = n["box"]; w, h = b[2] - b[0], b[3] - b[1]
        for r in _box_checks(b, nld, "digits"): add("numero", i, r)
        if not (2 <= n.get("n", 0) <= 48) or (n["n"] >= 10 and w < 0.55 * SP * 1.4): add("numero", i, "n", str(n.get("n")))
        if h < 0.85 * SP: add("numero", i, "small", f"{h:.0f}px")
        pent = near_pentagrama(staffs, b, 10.0) if staffs else None
        if staffs:
            cx = (b[0] + b[2]) / 2; over = [k for k, s in enumerate(staffs) if s.x0 - 8 <= cx <= s.x1 + 8 and b[1] < s.bot(cx) - 2 and b[3] > s.top(cx) + 2]
            if len(over) > 1: add("numero", i, "leaves-pentagrama", "over two")
            if pent is None: add("numero", i, "leaves-pentagrama", "no pentagrama")
        g = n.get("grupo")
        if g is not None:
            cx = (b[0] + b[2]) / 2
            dy = max(g[1] - b[3], b[1] - g[3], 0.0)
            if not (g[0] - 0.8 * SP <= cx <= g[2] + 0.8 * SP) or dy > 3.5 * SP: add("numero", i, "grupo", f"dy {dy:.0f}")
    return out
