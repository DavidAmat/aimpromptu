# Copied from aitu-backend/ocr/lab/granular/fix/adornos/place.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Post hoc step of 3B.4.2 (small notes read wrong): the place (height) of a SMALL head comes from the small head's own centre on the ink.

``apply(scene, img) -> (scene, info)`` for ``aitu_backend.ocr.granular.base4.posthoc --step``. For every head with ``small: true`` of a línea scene the head's box is refit on the ink (``refit``) and its place is
computed again with ``Ink.place`` (the ledger lines counted on the ink) from the new centre; the new place is used only when ``Ink.place`` gives the same pentagrama the head has (the scene-5 ledger rule may have
moved it). Normal heads are never touched. Every change goes to ``scene["params"]["fix_adornos_place"]`` (head id, old / new box, old / new place) and to ``info``. The input is never changed.
``ON = False`` -> the scene comes out equal to its input (a copy, no params).

The refit is applied only to a head whose box is too low to be a head (``GATE_H`` = 0.45 space, i.e. 10.8 px: a small head's box is 0.7 space = 16.8 px, the faulty boxes of the cases are 4-8 px, the next box in
gval + gtrain is 11.2 px). Calibrated against the perfect scenes on gval + gtrain (639 small heads matched to a truth head; ``place_measure.py``): the boxes of the other small heads are already within 0.8 px
of the truth's centre (std 1.07) and no refit beats that (the best, ``dt``, has std 1.37), so a refit of every small head loses (every small head refit: places right -> wrong / wrong -> right: ``dt`` 7 / 3, ``blob`` 33 / 2, ``tmpl`` 25 / 2).

The refit (``METHOD``; the three that were tried), on the raw ink of the line (the scene's staff lines can stand a few px off the real ones, and a head on a line was cut by the line removal: on the line-free ink ``nl`` the refit found nothing for the two thin-box heads of gtrain):
- ``dt``     the ink around the box (holes of a hollow head filled), opened with a disc of 0.17 space so the lines / stem / flag go, the component nearest the box; the head's centre is the centroid of
             its pixels near the peak of the distance transform.
- ``tmpl``   a filled ellipse of the small-head size (0.875 x 0.7 space, as the truth's small heads) matched (normalised correlation) on the opened ink inside +-0.5 space of the box centre.
- ``blob``   the bounding box's centre of the same component.
"""
from __future__ import annotations

import copy

import cv2
import numpy as np
from scipy import ndimage as ndi

ON = True
METHOD = "dt"

SP = 24.0
HEAD_W, HEAD_H = 0.875, 0.70   # a small head, in spaces (the truth's small heads are 21 x 16.8 px at 24 px a space)
WIN_X, WIN_Y = 1.0, 1.2        # half window around the box centre, in spaces
OPEN_R = 0.17                  # opening disc radius, spaces (a staff line is 3-4 px, a stem 2-3, a beam 5-6: gone; a small head is 14-17 px: stays)
HOLE_MAX = 0.2                 # holes of the ink (hollow head) up to this many square spaces are filled
INK = "raw"                    # "raw": the ink with the staff lines (the scene's lines may stand a few px off the real ones and a head on a line was cut by the line removal); "nl": the line-free ink
SEARCH_X, SEARCH_Y = 0.5, 0.5  # template: the centre may move this far from the box centre
GATE_H = 0.45                  # refit only a box lower than this many spaces (9.9: all); a head's box is 0.7 space high, the faulty ones are 0.2-0.35
MIN_SHIFT = 0.0                # ... and only a refit centre at least this many px from the box centre
SPECK = 0.25                   # a group of rows at the end of a blob (beyond a staff line) none of whose rows is this many spaces wide is not a head's part (a stem, a speck)
LINE_END = True                # a blob with such a speck dropped is centred on the rows left
TALL = 1.15                    # a blob taller than this x the median head height is cut to that height (see ``refit``)
MAX_SHIFT = 0.8                # a refit centre farther than this (spaces) from the box centre is not trusted


def _sp_at(ic, i, x):
    ln = ic.lines_at(i, x)
    return (ln[4] - ln[0]) / 4.0


def _fill_small_holes(w, sp):
    holes = ndi.binary_fill_holes(w) & ~w
    lab, n = ndi.label(holes)
    if n == 0:
        return w
    area = ndi.sum(holes, lab, range(1, n + 1))
    small = np.isin(lab, [k + 1 for k, a in enumerate(area) if a <= HOLE_MAX * sp * sp])
    return w | small


def _window(ic, cx, cy, sp):
    ink = ic.ink if INK == "raw" else ic.nl
    H, W = ink.shape
    x0, x1 = int(max(0, cx - WIN_X * sp)), int(min(W, cx + WIN_X * sp + 1))
    y0, y1 = int(max(0, cy - WIN_Y * sp)), int(min(H, cy + WIN_Y * sp + 1))
    return ink[y0:y1, x0:x1].astype(bool), x0, y0


def _disc(r):
    r = max(1, int(round(r)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _opened_components(w, sp):
    filled = _fill_small_holes(w, sp)
    op = cv2.morphologyEx(filled.astype(np.uint8), cv2.MORPH_OPEN, _disc(OPEN_R * sp))
    lab, n = ndi.label(op)
    return filled, op.astype(bool), lab, n


def _nearest_component(lab, n, px, py):
    """the label of the component nearest (px, py) in the window (0 when there is none) and its distance"""
    best, bd = 0, 1e9
    for k in range(1, n + 1):
        ys, xs = np.nonzero(lab == k)
        d = float(np.sqrt(np.min((xs - px) ** 2 + (ys - py) ** 2)))
        if d < bd:
            best, bd = k, d
    return best, bd


def refit_dt(ic, cx, cy, sp):
    w, x0, y0 = _window(ic, cx, cy, sp)
    if w.sum() < 10:
        return None
    filled, op, lab, n = _opened_components(w, sp)
    k, d = _nearest_component(lab, n, cx - x0, cy - y0)
    if not k or d > 0.4 * sp:
        return None
    comp = lab == k
    dt = ndi.distance_transform_edt(comp)
    m = dt.max()
    if m < 2:
        return None
    ys, xs = np.nonzero(dt >= 0.8 * m)
    # the peak region nearest the box centre
    j = int(np.argmin((xs - (cx - x0)) ** 2 + (ys - (cy - y0)) ** 2))
    px, py = xs[j], ys[j]
    near = np.hypot(xs - px, ys - py) <= 0.5 * m + 2
    return float(xs[near].mean() + x0), float(ys[near].mean() + y0)


def refit_blob(ic, cx, cy, sp):
    w, x0, y0 = _window(ic, cx, cy, sp)
    if w.sum() < 10:
        return None
    filled, op, lab, n = _opened_components(w, sp)
    k, d = _nearest_component(lab, n, cx - x0, cy - y0)
    if not k or d > 0.4 * sp:
        return None
    ys, xs = np.nonzero(lab == k)
    return float((xs.min() + xs.max()) / 2 + x0), float((ys.min() + ys.max()) / 2 + y0)


def refit_tmpl(ic, cx, cy, sp):
    w, x0, y0 = _window(ic, cx, cy, sp)
    if w.sum() < 10:
        return None
    filled = _fill_small_holes(w, sp)
    filled = cv2.morphologyEx(filled.astype(np.uint8), cv2.MORPH_OPEN, _disc(OPEN_R * sp)).astype(np.float32)
    tw, th = HEAD_W * sp, HEAD_H * sp
    pad = 3
    T = np.zeros((int(round(th)) + 2 * pad, int(round(tw)) + 2 * pad), np.float32)
    cv2.ellipse(T, (T.shape[1] // 2, T.shape[0] // 2), (int(round(tw / 2)), int(round(th / 2))), 0, 0, 360, 1.0, -1)
    if filled.shape[0] < T.shape[0] or filled.shape[1] < T.shape[1]:
        return None
    r = cv2.matchTemplate(filled, T, cv2.TM_CCOEFF_NORMED)
    # r[y, x] is the score of the template's top-left at (x, y): its centre is at (x + T.w/2, y + T.h/2)
    ys, xs = np.mgrid[0:r.shape[0], 0:r.shape[1]]
    ccx, ccy = xs + T.shape[1] / 2.0, ys + T.shape[0] / 2.0
    ok = (np.abs(ccx - (cx - x0)) <= SEARCH_X * sp) & (np.abs(ccy - (cy - y0)) <= SEARCH_Y * sp)
    if not ok.any():
        return None
    rr = np.where(ok, r, -2)
    j = np.unravel_index(int(np.argmax(rr)), rr.shape)
    if rr[j] < 0.3:
        return None
    return float(ccx[j] + x0), float(ccy[j] + y0)


METHODS = {"dt": refit_dt, "blob": refit_blob, "tmpl": refit_tmpl}


def _line_row(ic, x, y):
    """is the row y one of a staff line's rows at column x (the line's centre +- half its thickness + 1)"""
    half = ic.lw / 2.0 + 1.0
    return any(s.x0 - 4 <= x <= s.x1 + 4 and abs(s._at(k, x) - y) <= half for s in ic.staffs for k in range(5))


def _blob_extent(ic, cx, cy, sp):
    """(top row, bottom row, trimmed) of the ink component nearest the box (the opened ink of ``_window``) with the staff-line rows out: the rows of the component that are not a line's make groups (cut by the
    line's rows); a group none of whose rows is ``SPECK`` spaces wide at an end of the component (a speck beyond a line, not a head's part) is dropped and the extent runs from the first to the last row of the groups left,
    ``trimmed`` says one was. None when there is no component"""
    w, x0, y0 = _window(ic, cx, cy, sp)
    if w.sum() < 10:
        return None
    filled, op, lab, n = _opened_components(w, sp)
    k, d = _nearest_component(lab, n, cx - x0, cy - y0)
    if not k or d > 0.4 * sp:
        return None
    comp = lab == k
    wid = {int(r) + y0: int(comp[r].sum()) for r in np.nonzero(comp.any(1))[0]}
    rows = sorted(wid)
    groups, cur = [], []
    for r in rows:
        if _line_row(ic, cx, r):
            if cur:
                groups.append(cur)
            cur = []
        else:
            cur.append(r)
    if cur:
        groups.append(cur)
    if not groups:
        return float(rows[0]), float(rows[-1] + 1), False
    trimmed = False
    while len(groups) > 1 and max(wid[r] for r in groups[0]) < SPECK * sp:
        groups.pop(0)
        trimmed = True
    while len(groups) > 1 and max(wid[r] for r in groups[-1]) < SPECK * sp:
        groups.pop()
        trimmed = True
    return float(groups[0][0]), float(groups[-1][-1] + 1), trimmed


def refit(ic, box, pent, method=None, med_h=None):
    """-> (new box, (cx, cy)) or None: the head's box centred on the ink's head, at the small-head size (``med_h``: the median height of the línea's boxes that are not thin, px).
    The refit box is at most ``TALL`` x ``med_h`` high: a blob taller than that (a head that took the line and ink above it) is cut to a box of ``med_h`` on the side of the blob that holds the original
    thin box (the thin box lies inside the head), the staff-line rows left out of the blob's extent"""
    method = method or METHOD
    cx, cy = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3])
    sp = _sp_at(ic, pent, cx)
    if box[3] - box[1] >= GATE_H * sp:
        return None
    c = METHODS[method](ic, cx, cy, sp)
    if c is None:
        return None
    d = float(np.hypot(c[0] - cx, c[1] - cy))
    if d > MAX_SHIFT * sp or d < MIN_SHIFT:
        return None
    w, h = HEAD_W * sp, (med_h or HEAD_H * sp)
    ext = _blob_extent(ic, cx, cy, sp)
    if ext is not None and ext[1] - ext[0] > TALL * h:
        c = (c[0], ext[0] + h / 2 if cy < 0.5 * (ext[0] + ext[1]) else ext[1] - h / 2)
    elif ext is not None and ext[2] and LINE_END:   # a speck beyond a staff line was dropped: the head is the rows that are left
        c = (c[0], 0.5 * (ext[0] + ext[1]))
    return [c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2], c


def _staffs(scene, W):
    from ...scene.ledger_posthoc import staffs_of

    return staffs_of(scene, W)


def apply(scene: dict, img: np.ndarray, method: str | None = None):
    s = copy.deepcopy(scene)
    info: dict = {"moves": []}
    if not ON or not any(h.get("small") for h in s["heads"]):
        return s, {} if not ON else info
    from ...det.figuras import ink as I

    ic = I.Ink(img, _staffs(s, img.shape[1]))
    moves = []
    ok_h = [h["box"][3] - h["box"][1] for h in s["heads"] if h.get("small") and h.get("pentagrama") is not None
            and h["box"][3] - h["box"][1] >= GATE_H * _sp_at(ic, h["pentagrama"], 0.5 * (h["box"][0] + h["box"][2]))]
    med_h = float(np.median(ok_h)) if len(ok_h) >= 3 else None
    for h in s["heads"]:
        if not h.get("small") or h.get("pentagrama") is None:
            continue
        r = refit(ic, h["box"], h["pentagrama"], method, med_h)
        if r is None:
            continue
        box, (cx, cy) = r
        pent, pl = ic.place(cx, cy, True, 0.5 * (box[2] - box[0]))[:2]
        if pent != h["pentagrama"] or pl is None:
            continue
        old_box, old_pl = list(h["box"]), h["place"]
        h["box"] = [round(float(v), 1) for v in box]
        h["place"] = int(pl)
        moves.append({"head": h["id"], "old_box": old_box, "new_box": h["box"], "old_place": old_pl, "new_place": h["place"]})
    if moves:
        s["params"] = dict(s.get("params") or {}, fix_adornos_place=moves)
        info["moves"] = moves
    return s, info
