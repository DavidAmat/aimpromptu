# Copied from aitu-backend/ocr/lab/granular/fix/frame/octavas.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Rescues the octava lines that the octava detector FOUND but its rules DROPPED for lack of a number (3B.4.14, family "heads and the frame"): post hoc scene step.

    step: ``apply(scene, img) -> (scene, info)``     (``base4.posthoc`` / ``scene7.run7`` contract; the input is never changed)

The detector (``det/octavas/predict.py``) drops a dashed or dotted line with no number before it that does not start at the border of the image nor in the first 6 spaces of its staff
(``no-number-mid-linea``), a line whose band has too much other ink (``text-like``), a short one (``short-no-number``, ``short``) or one inside a staff. Its number finder
(the network's number maps) misses a number that touches a fingering digit, is cut by the image top or stands a little far from the first dash. Here the ink itself is asked:

1. the line: the dash comps (small blobs) of the dropped box give its height; the line is followed to the LEFT dash by dash (the detector's chain may start late: a first dot below the
   map's threshold), as far as gaps of ``GAP_SP`` spaces.
2. the number: the ink blobs just left of the first dash and level with the line, joined into a label (gaps of ``LABEL_GAP_SP``): a first glyph of an "8" (two closed holes, 1 to 2.2 spaces tall,
   at most 1.5 wide), or "1" + "5" (``15``), optionally followed by up to ``MAX_LETTERS`` small letters ("va", "a", "ma"), nothing else before it. A word (cresc., rit., dim., Ped.: a tall letter
   with fewer than two holes, or four letters) or no label at all: the line stays dropped.
3. a rescued line is built as ``scene/assemble.py`` builds one (kind from the side of its staff and the digit, ``x0`` = number's left edge, ``x1`` = last dash, ``has_start`` True,
   ``has_end`` as ``det/octavas/finish.py`` (``x1 < W - 0.8 sp``) and, with no hook, only when the line stops more than 1 space before the end of its staff: a line that runs to the border goes on in the next línea) with the dropped score and ``"rescued": true``; the entry leaves ``dropped``; a ``numeros`` item that stands on the digit is no número.

``ON = False`` returns the scene unchanged. ``scene["params"]["octavas_rescue"]`` and ``info`` list the moves.
"""

from __future__ import annotations

import copy

import cv2
import numpy as np

ON = True
SP = 24.0
REASONS = ("no-number-mid-linea", "text-like", "short-no-number", "short", "inside-staff")  # the drops that may hide a numbered line
GAP_SP = 1.8  # largest gap between two dashes of the line (to the left)
DASH_H_SP = 0.55  # a dash or dot is at most this tall ...
DASH_W_SP = 2.0  # ... and this wide
LONG_DASH_H_SP = 0.4  # joined dashes: thin ...
LONG_DASH_W_SP = 7.0  # ... and up to this long
DASH_DY_SP = 0.3  # and its centre this near the line
LABEL_MAX_GAP_SP = 1.9  # the label's last glyph stands at most this far left of the first dash
LABEL_CUT_GAP_SP = 3.0  # ... when the image top cuts the glyph
CUT_H_SP = (0.9, 2.3)
LOOP8_H_SP = 1.5
LABEL_GAP_SP = 0.75  # glyphs of one label are at most this far apart
LABEL_DY_SP = 0.75  # a glyph is level with the line: its box spans the line +- this
GLYPH_H_SP = (0.45, 2.4)
MAX_LETTERS = 3
EIGHT_H_SP = (0.9, 2.3)
EIGHT_W_SP = 1.6
MIN_LINE_SP = 3.0  # a rescued line (number to last dash) is at least this long ...
MIN_DASHES = 4  # ... and has this many dashes
HOOKLESS_END_SP = 1.0  # a line with no hook that ends this near the end of its staff has no end here
MIN_SCORE = 0.0


def _ink(img: np.ndarray) -> np.ndarray:
    return img < int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))


def _holes(lab: np.ndarray, i: int, st) -> int:
    x, y, w, h = int(st[0]), int(st[1]), int(st[2]), int(st[3])
    m = np.pad((lab[y:y + h, x:x + w] == i).astype(np.uint8), 1)
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is None:
        return 0
    return sum(1 for k, c in enumerate(cs) if hier[0][k][3] >= 0 and cv2.contourArea(c) >= 4)


def _staff_xy(staff: dict, x: float) -> tuple[float, float]:
    """top and bottom line of a scene staff at ``x`` (the nearest sample of its lines)"""
    lines = staff["lines"]
    s = min(lines, key=lambda r: abs(r[0] - x))
    return float(s[1]), float(s[5])


def _pentagrama(staffs: list, x: float, y: float):
    """-> (index, side) as ``det/octavas/rules.pentagrama_of``: nearest band; a line in the gap above a staff is its 8va; None when inside a band"""
    best = None
    for st in staffs:
        xx = min(max(x, st["x0"]), st["x1"])
        t, b = _staff_xy(st, xx)
        sp = max(1.0, (b - t) / 4.0)
        if y < t:
            d, s = (t - y) / sp, "above"
        elif y > b:
            d, s = (y - b) / sp, "below"
        else:
            d, s = 0.0, "inside"
        if best is None or d < best[0]:
            best = (d, st["index"], s)
    if best is None:
        return None, None, None
    d, i, s = best
    if s == "below":
        lower = []
        for st in staffs:
            xx = min(max(x, st["x0"]), st["x1"])
            t, b = _staff_xy(st, xx)
            if t - 0.3 * max(1.0, (b - t) / 4.0) > y:
                lower.append((t - y, st["index"]))
        if lower:
            g, j = min(lower)
            return j, "above", g / SP
    return i, s, d


def _boxes_overlap(a, b, frac=0.5) -> bool:
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return False
    return iw * ih >= frac * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


class _Ink:
    def __init__(self, img: np.ndarray):
        self.H, self.W = img.shape
        n, self.lab, st, cen = cv2.connectedComponentsWithStats(_ink(img).astype(np.uint8), connectivity=8)
        self.st, self.cen = st, cen
        self.ids = np.arange(1, n)
        a = st[1:, cv2.CC_STAT_AREA]
        keep = a >= 3
        self.ids = self.ids[keep]
        s = st[self.ids]
        self.L = s[:, 0].astype(float)
        self.T = s[:, 1].astype(float)
        self.R = (s[:, 0] + s[:, 2]).astype(float)
        self.B = (s[:, 1] + s[:, 3]).astype(float)
        self.w, self.h = self.R - self.L, self.B - self.T
        self.xc, self.yc = cen[self.ids, 0], cen[self.ids, 1]

    def dash_mask(self) -> np.ndarray:
        return ((self.h <= DASH_H_SP * SP) & (self.w <= DASH_W_SP * SP)) | ((self.h <= LONG_DASH_H_SP * SP) & (self.w <= LONG_DASH_W_SP * SP))   # dashes that print joined: a thin long segment


def _line_y(k: _Ink, dash: np.ndarray, box) -> float | None:
    x0, y0, x1, y1 = box
    sel = dash & (self_x(k, x0, x0 + 6 * SP)) & (k.yc >= y0 - 3) & (k.yc <= y1 + 3)
    if sel.sum() < 2:
        sel = dash & self_x(k, x0, x1) & (k.yc >= y0 - 3) & (k.yc <= y1 + 3)
    if sel.sum() < 2:
        return None
    return float(np.median(k.yc[sel]))


def self_x(k: _Ink, a: float, b: float) -> np.ndarray:
    return (k.xc >= a) & (k.xc <= b)


def _chain(k: _Ink, dash: np.ndarray, y: float, x_from: float, direction: int, stop: float | None = None):
    """the dash comps (indices) of a line at height ``y`` going from ``x_from`` to the left (-1) or right (+1), gaps up to ``GAP_SP``"""
    out = []
    cur = x_from
    ok = dash & (np.abs(k.yc - y) <= DASH_DY_SP * SP)
    for _ in range(400):
        if direction < 0:
            c = np.nonzero(ok & (k.R <= cur + 2) & (k.R >= cur - GAP_SP * SP) & (k.L < cur - 1))[0]
            if stop is not None:
                c = c[k.L[c] >= stop]
            if not len(c):
                break
            i = c[np.argmax(k.R[c])]
            cur = float(k.L[i])
        else:
            c = np.nonzero(ok & (k.L >= cur - 2) & (k.L <= cur + GAP_SP * SP) & (k.R > cur + 1))[0]
            if not len(c):
                break
            i = c[np.argmin(k.L[c])]
            cur = float(k.R[i])
        out.append(int(i))
    return out


def _label(k: _Ink, dash: np.ndarray, y: float, xl: float):
    """the number label whose last glyph stands left of ``xl`` (the first dash) -> dict or None. ``why`` says what refused it"""
    spn = SP
    glyph = (~dash) & (k.h >= GLYPH_H_SP[0] * spn) & (k.h <= GLYPH_H_SP[1] * spn) & (k.w <= 1.8 * spn) & (k.T <= y + LABEL_DY_SP * spn) & (k.B >= y - LABEL_DY_SP * spn)
    # the glyphs right of the line's first dash do not count, nor those far left
    cand = np.nonzero(glyph & (k.L < xl - 0.5) & (k.R <= xl + 1.6 * spn) & (k.R >= xl - 8 * spn))[0]
    if not len(cand):
        return {"why": "no-glyph"}
    # the closest glyph to the line, then to the left while the gap holds
    order = cand[np.argsort(-k.R[cand])]
    first = order[0]
    cut_top = bool(k.T[first] <= 1)  # the image top cuts the glyph (and its line): the gap may be wider
    if k.R[first] < xl - (LABEL_CUT_GAP_SP if cut_top else LABEL_MAX_GAP_SP) * spn:
        return {"why": "glyph-far"}
    chain = [int(first)]
    cur_l = float(k.L[first])
    while True:
        c = [int(j) for j in cand if j not in chain and k.R[j] <= cur_l + 0.3 * spn and k.R[j] >= cur_l - LABEL_GAP_SP * spn]
        if not c:
            break
        j = max(c, key=lambda q: k.R[q])
        chain.append(j)
        cur_l = float(min(cur_l, k.L[j]))
    chain.sort(key=lambda q: k.L[q])  # left to right
    # anything else just left of the label (another letter, a touching digit that the filters dropped) makes a word or a fingering
    left_extra = [int(j) for j in np.nonzero((~dash) & (k.h >= 0.35 * spn) & (k.h <= 3 * spn) & (k.R <= cur_l + 0.1 * spn) & (k.R >= cur_l - LABEL_GAP_SP * spn) & (k.T <= y + 1.5 * spn) & (k.B >= y - 1.5 * spn))[0] if int(j) not in chain]
    if left_extra:
        return {"why": "more-ink-left"}
    ids = k.ids
    holes = [_holes(k.lab, int(ids[j]), k.st[ids[j]]) for j in chain]
    gl = [(float(k.L[j]), float(k.T[j]), float(k.R[j]), float(k.B[j])) for j in chain]
    h0 = k.h[chain[0]] / spn
    w0 = k.w[chain[0]] / spn
    kind = None
    digits = 0
    if holes[0] >= 2 and EIGHT_H_SP[0] <= h0 <= EIGHT_H_SP[1] and w0 <= EIGHT_W_SP:
        kind, digits = "8", 1
    elif cut_top and chain[0] == int(first) and holes[0] >= 1 and CUT_H_SP[0] <= h0 <= EIGHT_H_SP[1] and w0 <= EIGHT_W_SP:   # an 8 cut by the top of the image: one loop left
        kind, digits = "8", 1
    elif holes[0] >= 1 and h0 >= LOOP8_H_SP and w0 <= EIGHT_W_SP and len(chain) - 1 <= 2 and all(k.h[j] / spn <= 1.0 for j in chain[1:]):   # a worn 8 (one loop open) is tall: no letter, no P, no d
        kind, digits = "8", 1
    elif len(chain) >= 2 and holes[0] == 0 and w0 <= 0.55 and h0 >= 0.8 and holes[1] == 0 and 0.8 <= k.h[chain[1]] / spn <= 2.0 and k.w[chain[1]] / spn <= 1.2 and k.L[chain[1]] - k.R[chain[0]] <= 0.5 * spn:
        kind, digits = "15", 2
    if kind is None:
        return {"why": "first-glyph-not-8"}
    letters = chain[digits:]
    if len(letters) > MAX_LETTERS:
        return {"why": "too-many-letters"}
    for j in letters:
        if k.h[j] / spn > 1.2:
            return {"why": "tall-letter"}
    x0 = min(g[0] for g in gl)
    y0 = min(g[1] for g in gl)
    x1 = max(g[2] for g in gl)
    y1 = max(g[3] for g in gl)
    # the number box is the digit(s); the letters belong to the label ("8va") so are in
    return {"kind": kind, "box": [x0, y0, x1, y1], "letters": len(letters), "digits": digits, "holes": holes}


def apply(scene: dict, img: np.ndarray):
    if not ON:
        return scene, {}
    sc = copy.deepcopy(scene)
    drops = [d for d in sc.get("dropped", []) if d.get("detector") == "octavas" and d.get("item") == "octava" and d.get("why") in REASONS]
    info = {"rescued": [], "refused": []}
    if not drops or not sc.get("staffs"):
        return scene, {}
    k = _Ink(img)
    dash = k.dash_mask()
    W = k.W
    have = [o for o in sc.get("octavas", [])]
    new_items, gone = [], []
    for d in drops:
        box = [float(v) for v in d["box"]]
        if d.get("score", 0) < MIN_SCORE:
            continue
        y = _line_y(k, dash, box)
        if y is None:
            info["refused"].append({"box": box, "why": d["why"], "no": "no-dashes"})
            continue
        left = _chain(k, dash, y, box[0], -1)
        xl = float(k.L[left[-1]]) if left else box[0]
        lab = _label(k, dash, y, xl)
        if "kind" not in lab:
            info["refused"].append({"box": box, "why": d["why"], "no": lab["why"]})
            continue
        right = _chain(k, dash, y, box[2] - 1, 1)
        x1 = float(k.R[right[-1]]) if right else box[2]
        on = dash & (k.L >= xl - 1) & (k.R <= x1 + 1) & (np.abs(k.yc - y) <= DASH_DY_SP * SP)
        ndash = int(on.sum())
        nb = lab["box"]
        if x1 - nb[0] < MIN_LINE_SP * SP or ndash < MIN_DASHES:
            info["refused"].append({"box": box, "why": d["why"], "no": "short-line", "len_sp": round((x1 - nb[0]) / SP, 1), "dashes": ndash})
            continue
        pent, side, dist = _pentagrama(sc["staffs"], (xl + x1) / 2, y)
        if pent is None or side == "inside" or (dist is not None and dist > 9.5):
            info["refused"].append({"box": box, "why": d["why"], "no": f"staff-{side}"})
            continue
        # not twice: a line already in the scene that covers it
        if any(min(o["linea"][2], x1) - max(o["linea"][0], xl) > 0.5 * SP and abs((o["linea"][1] + o["linea"][3]) / 2 - y) < 1.5 * SP for o in have + new_items):
            info["refused"].append({"box": box, "why": d["why"], "no": "already-there"})
            continue
        ty0, ty1 = float(k.T[on].min()), float(k.B[on].max())
        dsg = 1.0 if side == "above" else -1.0   # the hook goes from the last dash towards the notes
        hk = (np.abs(k.xc - x1) <= 0.6 * SP) & (k.w <= 0.6 * SP) & (k.h <= 1.8 * SP) & (dsg * (k.yc - y) >= 0.4 * SP) & (dsg * (k.yc - y) <= 1.8 * SP)
        has_hook = bool(hk.any())
        st_x1 = next((st["x1"] for st in sc["staffs"] if st["index"] == pent), W)
        has_end = bool(x1 < W - 0.8 * SP and (has_hook or x1 < st_x1 - HOOKLESS_END_SP * SP))   # a line with no hook that runs to the end of its staff goes on in the next línea
        if lab["kind"] == "15":
            kind = "15ma" if side == "above" else "15mb"
        else:
            kind = "8va" if side == "above" else "8vb"
        item = {"kind": kind, "numero": [round(v, 1) for v in nb], "linea": [xl, ty0, x1, ty1], "line": [[xl, y], [x1, y]], "x0": round(min(xl, nb[0]), 1), "x1": round(x1, 1), "has_start": True,
                "has_end": has_end, "hook": has_hook, "pentagrama": pent, "side": side, "score": round(float(d.get("score", 0.0)), 4), "rescued": True}
        new_items.append(item)
        gone.append(d)
        info["rescued"].append({"box": box, "why": d["why"], "number": lab["kind"], "kind": kind, "x0": item["x0"], "x1": item["x1"], "has_end": has_end, "hook": has_hook, "dashes": ndash, "holes": lab["holes"], "letters": lab["letters"]})
    if not new_items:
        info = {"refused": info["refused"]} if info["refused"] else {}
        return scene, info
    gid = {id(d) for d in gone}
    sc["dropped"] = [d for d in sc["dropped"] if id(d) not in gid]
    nbs = [it["numero"] for it in new_items]
    # a número that stands on the digit is no número; a leftover "number without line" there is no more a drop
    sc["numeros"] = [n for n in sc.get("numeros", []) if not any(_boxes_overlap(n["box"], b) for b in nbs)]
    sc["dropped"] = [d for d in sc["dropped"] if not (d.get("detector") == "octavas" and d.get("why") == "number-no-line" and any(_boxes_overlap(d["box"], b) for b in nbs))]
    sc["octavas"] = sorted(sc.get("octavas", []) + new_items, key=lambda o: o["linea"][0])
    sc.setdefault("params", {})["octavas_rescue"] = {"rescued": len(new_items), "lines": [[i["kind"], i["x0"], i["x1"]] for i in new_items]}
    return sc, info
