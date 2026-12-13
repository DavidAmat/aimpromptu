# Copied from aitu-backend/ocr/lab/granular/det/figuras/rules.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The user's hard rules on every predicted figura (``det/README.md`` section 10; the user, 2026-12-10), run by ``predict.build`` on EVERY figura before it is written (fallbacks included) and by the
tests / the measure: ``check(f, ic)`` -> [rule names] (empty = the figura obeys them).

- a palo is ONE unbroken run of ink from its head to its tip (``palo-broken``), its box centred on that ink (``palo-off-centre``), ending where the ink ends (``palo-tip``);
- a box holds its whole symbol, tight, and nothing else: no empty head box (``empty``), no white border of more than 4 px around the ink of the symbol (``white-border``), the flag whole
  (``flag-cut``: ink of the flag touching the palo outside the gancho box);
- nothing of another pentagrama: every head lies in its own pentagrama's band, none over the lines of another (``head-in-other-pentagrama``); a palo that runs through two pentagramas (one unit
  in each, ``shared``) is the one thing that crosses;
- a note of a grupo is never here (``grupo-note``, checked against the Grupos output when it is given).
``refine`` first puts the boxes on the ink (heads tightened, the palo centred and ended on its ink, trimmed to its unbroken run from the head); what it cannot make right is dropped by ``filter_figuras``
and written to ``dropped`` with the rule."""
from __future__ import annotations
import cv2
import numpy as np
from ..claves import rules as CR

SP = 24.0


def _run(row, c, W):
    l = c
    while l > 0 and row[l - 1]: l -= 1
    r = c
    while r < W - 1 and row[r + 1]: r += 1
    return l, r


def track(ic, x, y0, y1, gap: int = 3, max_w: int = 13, reach: int = 2, heads=(), seed=None):
    """follow a stem row by row from (x, y0) to y1 (a slanted stem drifts, at most 1.5 px a row): the stem's LEFT edge is followed (a flag, a head or a line joins on the right or crosses it, the left edge
    stays), its width is the narrowest of the first rows; ``gap`` rows without the stem are crossed, a line or a ledger line that crosses it (rows where the ink runs far to the left) for at most 6 rows.
    -> (rows [(y, left, right)], y of the last row followed): the run ends where the stem does. Rows inside a head box count as the stem"""
    step = 1 if y1 >= y0 else -1; y = int(round(y0)); rows = []; miss = 0; wide = 0; last = y - step; L = None; wst = None; widths = []
    if seed is not None: L, wst = float(seed[0]), float(seed[1]); widths = [wst]
    while 0 <= y < ic.H and (y - int(round(y1))) * step <= 0:
        xc = float(x) if L is None else L + wst / 2.0
        if any(h[1] <= y <= h[3] and h[0] - 4 <= xc <= h[2] + 4 for h in heads): last = y; miss = 0; wide = 0; y += step; continue   # inside a head: the stem is there
        row = ic.loose[y]; c = None
        for d in (0, -1, 1, -2, 2)[:2 * reach + 1]:
            xx = int(round(xc)) + d
            if 0 <= xx < ic.W and row[xx]: c = xx; break
        ok = False
        if c is not None:
            l, r = _run(row, c, ic.W)
            if L is None:
                # the first row: its left edge (the stem's, when a flag or a head joins it on the right); its width is the run's when thin, else the usual 5 px until a thin row tells
                L = float(l); wst = 5.0; ok = True
                if r - l + 1 <= max_w: widths.append(r - l + 1); wst = float(np.clip(min(widths), 3, 11))
            elif abs(l - L) <= 2.5:
                L = L + float(np.clip(l - L, -0.5, 0.5)); ok = True
                if len(widths) < 8 and r - l + 1 <= max_w: widths.append(r - l + 1); wst = float(np.clip(min(widths), 3, 11))
            elif l < L - 1.5 and wide < 6: wide += 1; miss = 0; last = y   # a line crosses the stem: ink runs far to the left
        if ok:
            rows.append((y, L, L + wst)); miss = 0; wide = 0; last = y
        elif not (c is not None and L is not None and l < L - 1.5 and wide <= 6):
            miss += 1
            if miss > gap: break
        y += step
    return rows, float(last)


def seed(ic, xs, ya, yb, reach: int = 3):
    """the stem's left edge and width from the thin runs (3 to 9 px) near xs on the rows ya..yb (the middle of the palo, clear of the flag and of the heads): (left, width, a row) or None"""
    Ls, Ws = [], []
    for y in range(int(min(ya, yb)), int(max(ya, yb)) + 1, 2):
        if not (0 <= y < ic.H): continue
        row = ic.loose[y]; c = None
        for d in (0, -1, 1, -2, 2, -3, 3)[:2 * reach + 1]:
            xx = int(round(xs)) + d
            if 0 <= xx < ic.W and row[xx]: c = xx; break
        if c is None: continue
        l, r = _run(row, c, ic.W)
        if 3 <= r - l + 1 <= 12: Ls.append(l); Ws.append(r - l + 1)
    if len(Ls) < 3: return None
    return float(np.median(Ls)), float(np.clip(np.median(Ws), 3, 11)), int(0.5 * (min(ya, yb) + max(ya, yb)))


def walk(ic, palo, up, heads, far=None):
    """the stem of a palo followed from its middle to the tip and to the farthest head's centre: (rows, last row towards the heads, top row towards the tip, far, tip) or None"""
    ys = sorted(0.5 * (h[1] + h[3]) for h in heads)
    if far is None: far = ys[-1] if up else ys[0]
    tip = palo[1] if up else palo[3]; xs = 0.5 * (palo[0] + palo[2]); d = 1 if up else -1   # d: direction from the tip towards the heads
    lo, hi = sorted((tip + 6 * d, far)); span = hi - lo
    mid = (lo + 0.3 * span, lo + 0.7 * span) if span > 3 * SP else (lo, hi)
    sd = seed(ic, xs, mid[0], mid[1])
    if sd is None: return None
    ys0 = sd[2]
    rows_h, last = track(ic, xs, ys0, far, 3, heads=heads, seed=sd)
    rows_t, first = track(ic, xs, ys0 - d, tip - 10 * d, 3, heads=heads, seed=sd)
    return rows_t[::-1] + rows_h, last, first, far, tip, d


def refine_palo(ic, palo, up, heads):
    """the palo's box on its ink: ([x0, y0, x1, y1], trimmed, indices of the heads the stem reaches) or (None, False, []) when there is no stem. The stem is followed from just inside its tip (the Grupos detector's tip, ink up to 10 px beyond it is
    taken in) to the centre of the farthest head, a slanted stem drifting with it; the box is the bounding box of what was followed (x0 / x1 the stem's edges), from the tip to the farthest head's
    centre. ``trimmed``: the run broke before the head, the palo stops where the ink does"""
    w = walk(ic, palo, up, heads)
    if w is None: return None, False, []
    rows, last, first, far, tip, d = w
    if len(rows) < 6: return None, False, []
    xl, xr = min(r[1] for r in rows), max(r[2] for r in rows)
    top = first if abs(first - (tip - 10 * d)) > 1 else tip   # the ink goes on past the window: another symbol's, the tip stays
    ys_ = sorted((top, last)); trimmed = (last - far) * d < -3 or (top - tip) * d > 10   # the run breaks short of the head, or more than 10 px short of the tip
    if ys_[1] - ys_[0] < 0.6 * SP: return None, trimmed, []
    reach = [i for i, h in enumerate(heads) if ys_[0] - 14 <= 0.5 * (h[1] + h[3]) <= ys_[1] + 14]   # the heads the stem's ink reaches
    return [float(xl), float(ys_[0]), float(xr), float(ys_[1])], trimmed, reach


def refine_head(ic, box):
    """the head's box shrunk onto its ink when it has a white border of more than 3 px (never grown). The Grupos boxes are within 1.5 px of the head's centre; a box cut down to the head body by an
    opening (a head that took a ledger line or a stem) was tried and was worse"""
    tb = CR.tight_box(ic.nl, box)
    if tb is None: return box
    out = list(box)
    for k, v in enumerate(tb):
        if (k < 2 and v - box[k] > 3) or (k >= 2 and box[k] - v > 3): out[k] = float(v)
    return out


def check(f, ic, G=None):
    v = []
    for h in f["heads"]:
        b = h["box"]; sub = ic.nl[max(0, int(b[1])):int(b[3]), max(0, int(b[0])):int(b[2])]
        if sub.size == 0 or sub.mean() < 0.12: v.append("empty"); break
        tb = CR.tight_box(ic.nl, b)
        if tb is not None and max(tb[0] - b[0], tb[1] - b[1], b[2] - tb[2], b[3] - tb[3]) > 4.5: v.append("white-border"); break
    if f["pentagrama"] is not None and ic.staffs:
        for h in f["heads"]:
            cx, cy = 0.5 * (h["box"][0] + h["box"][2]), 0.5 * (h["box"][1] + h["box"][3])
            for i, s in enumerate(ic.staffs):
                if i == f["pentagrama"] or not (s.x0 - 8 <= cx <= s.x1 + 8): continue
                if s.top(cx) - 0.2 * s.sp(cx) <= cy <= s.bot(cx) + 0.2 * s.sp(cx): v.append("head-in-other-pentagrama"); break
            else: continue
            break
    p = f.get("palo")
    if p:
        up = f.get("up"); w = None if f.get("palo_broken") else walk(ic, p, up, [h["box"] for h in f["heads"]], far=p[3] if up else p[1])   # the palo itself, from its tip to its other end (the heads may lie beyond a break)
        if f.get("palo_broken"): pass   # a faint or broken palo is kept, flagged
        elif w is None or len(w[0]) < 6: v.append("palo-no-ink")
        else:
            rows, last, first, far, tip, d = w
            if (last - far) * d < -3: v.append("palo-broken")
            if abs(first - tip) > 3 and abs(first - (tip - 10 * d)) > 1 and (first - tip) * d > 0 and (first - tip) * d > 3: v.append("palo-broken")   # the stem ends short of the tip it claims
            mx = np.mean([0.5 * (r[1] + r[2]) for r in rows])
            if abs(0.5 * (p[0] + p[2]) - mx) > 2.5 + 0.35 * (max(r[1] for r in rows) - min(r[1] for r in rows)): v.append("palo-off-centre")
    gb = f.get("gancho")
    if gb and f.get("palo") and gancho_cut(ic, gb, f["palo"], [h["box"] for h in f["heads"]]): v.append("gancho-cut")
    if G is not None:
        from . import assemble as A
        mh, _ = A.member_sets(G)
        if any(A.key(h["box"]) in mh for h in f["heads"]): v.append("grupo-note")
    return v


DROP = {"empty", "grupo-note"}   # the only things that are no figura: a head box with no ink, a head of a grupo. Anything else is flagged (``flags``), never dropped (the orchestrator, 2026-12-10)


def filter_figuras(figs, ic, G=None):
    ok, bad = [], []
    for f in figs:
        v = check(f, ic, G)
        if set(v) & DROP: bad.append({"item": "figura", "rule": ",".join(v), "box": f["box"], "score": f["score"]})
        else:
            if {"palo-no-ink", "palo-broken"} & set(v):   # the walk does not follow this palo on the ink: it is a faint or broken one, kept and flagged as such
                f["palo_broken"] = True; v = [r for r in v if r not in ("palo-no-ink", "palo-broken", "palo-off-centre")]
            if v: f["flags"] = v
            ok.append(f)
    return ok, bad


def bridge(ic, palo, up, heads, pr):
    """the palo of a figura whose stem is faint or broken in the print: from the farthest head's centre to the tip the Grupos detector gave, over the collinear pieces. x = the walked stem's edges when
    there are some (``pr``), else the Grupos detector's box; the tip stays the given one"""
    ys = sorted(0.5 * (h[1] + h[3]) for h in heads); far = ys[-1] if up else ys[0]; tip = palo[1] if up else palo[3]
    x0, x1 = (pr[0], pr[2]) if pr is not None else (palo[0], palo[2])
    y0, y1 = (tip, far) if up else (far, tip)
    return [float(x0), float(min(y0, y1)), float(x1), float(max(y0, y1))]


def gancho_cut(ic, gb, palo, heads, ring: int = 6, min_px: int = 4, debug=None, gap: int = 2) -> bool:
    """does ink of the stroke go on outside the gancho box? The faint ink pieces that touch the box (8-connected, the stem's column and the heads left out) that have pixels in the ring of ``ring`` px around the box"""
    H, W = ic.H, ic.W; x0, y0, x1, y1 = int(gb[0]), int(gb[1]), int(np.ceil(gb[2])), int(np.ceil(gb[3])); pad = ring + 6
    xa, ya, xb, yb = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    from .read import stem_edge
    sub = ic.nlf[ya:yb, xa:xb].copy(); edge = stem_edge(ic, palo) + 1.5
    sub[:, :max(0, int(edge) - xa)] = False   # the stem
    for b in heads: sub[max(0, int(b[1] - 3) - ya):max(0, int(b[3] + 3) - ya), max(0, int(b[0] - 3) - xa):max(0, int(b[2] + 3) - xa)] = False
    s8 = sub.astype(np.uint8); hz = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.7 * SP)), 1))) > 0
    vt = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, ic.lw + 3))) > 0
    sub &= ~(hz & ~vt); n, lab = cv2.connectedComponents(sub.astype(np.uint8), connectivity=8)
    inside = np.zeros(sub.shape, bool); inside[y0 - ya:y1 - ya, x0 - xa:x1 - xa] = True
    ring_m = np.zeros(sub.shape, bool); ring_m[max(0, y0 - ring - ya):y1 + ring - ya, max(0, x0 - ring - xa):x1 + ring - xa] = True; ring_m[max(0, y0 - gap - ya):y1 + gap - ya, max(0, x0 - gap - xa):x1 + gap - xa] = False   # the band 2 to 6 px outside the box (the blur of a tight box's edge is not a stroke)
    ids = np.unique(lab[inside & sub]); ids = ids[ids > 0]
    comp = np.isin(lab, ids)
    edge_in = inside.copy(); edge_in[max(0, y0 + 2 - ya):y1 - 2 - ya, max(0, x0 + 2 - xa):x1 - 2 - xa] = False   # the 2 px just inside the box's edge
    cross = cv2.dilate((comp & edge_in).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0   # the stroke crosses the edge: its ink inside the edge strip, and the ink just outside it
    thin = cv2.distanceTransform(comp.astype(np.uint8), cv2.DIST_L2, 3) < 3.2   # a stroke's tail is thin: a head, a dynamic or a line that touches the flag is not
    out = comp & ring_m & cross & thin
    if debug is not None: debug.append((xa, ya, out))
    return int(out.sum()) >= min_px
