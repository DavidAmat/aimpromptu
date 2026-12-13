# Copied from aitu-backend/ocr/lab/granular/det/figuras/assemble.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""From the heads, palos and grupos of the Grupos detector to the units of figuras sueltas (the rule part of the detector; the readers of hollow / filled and of the ganchos are in ``read.py``).

``units(img, staffs, G)`` -> (candidates, dropped): a candidate = {"heads": [box...], "palo": box or None, "up": bool or None, "score": float} where ``G`` is the output of the Grupos
detector (``cabezas``, ``palos``, ``grupos``): a head or a palo that a predicted grupo holds is never here; the heads of a lone palo are the heads next to it (the head centre half a head width
from the palo, between its ends); a head with no palo stands alone (a redonda, or a note whose palo the print broke); small heads (notas de adorno) are put apart."""
from __future__ import annotations
import cv2, numpy as np
from . import ink as I

SP = 24.0
SMALL_R = (0.78, 0.82)   # a head narrower and lower than these fractions of the median head of the image is small (a nota de adorno)
SMALL_W = 18.5       # px: a head box narrower than this is a nota de adorno (normal heads are 25 to 34 px wide)
THR_HEAD = 0.3
HAIR_W = 0.55   # a stroke lighter than this fraction of a staff line's ink is a hairline (a barline drawn thin), never the palo of a hollow head (3B.3.1: the barline that touches a chord of redondas)
HAIR_HEAD = 1.5 * SP   # ... and the heads are as wide as a redonda's (a whole note: 1.5 spaces; a blanca's are 1.25): of the 11 hollow palos under HAIR_W on val, the 4 of redondas have heads of 37 to 40 px, the 7 faint stems of blancas 32 to 35


def key(b): return tuple(round(float(v), 1) for v in b)


def member_sets(G: dict):
    hs, ps = set(), []
    for g in G.get("grupos", []):
        for m in g["members"]:
            for h in m["heads"]: hs.add(key(h))
            ps.append(m["palo"])
    return hs, ps


def same_palo(a, b) -> bool:
    return abs(0.5 * (a[0] + a[2]) - 0.5 * (b[0] + b[2])) < 4 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])


def head_cost(hd, palo, up):
    """cost of the head ``hd`` (box) belonging to the palo (box, up); None when it cannot"""
    hx, hy = 0.5 * (hd[0] + hd[2]), 0.5 * (hd[1] + hd[3]); px = 0.5 * (palo[0] + palo[2]); hw = 0.5 * (hd[2] - hd[0])
    dx = px - hx
    if not (0.25 * hw <= abs(dx) <= hw + 6): return None
    if not (palo[1] - 14 <= hy <= palo[3] + 14): return None
    wrong = (dx < 0) if up else (dx > 0) if up is not None else False   # an up palo has its head on its left
    beyond = max(0.0, hy - palo[3]) if up else max(0.0, palo[1] - hy) if up is not None else 0.0   # past the palo's end at the heads: the palo does not reach it
    return abs(abs(dx) - hw) + (4 if wrong else 0) + 0.5 * beyond


def units(img: np.ndarray, staffs, G: dict, ic=None, thr_head: float = THR_HEAD, ratio_small: bool = True):
    """candidates and what was dropped / put apart"""
    mh, mp = member_sets(G)
    heads, small, dropped = [], [], []
    cb = [c["box"] for c in G.get("cabezas", []) if c["score"] >= 0.5]   # the size of a normal head of this image
    med_w, med_h = (float(np.median([b[2] - b[0] for b in cb])), float(np.median([b[3] - b[1] for b in cb]))) if len(cb) >= 3 else (30.5, 28.0)
    for c in G.get("cabezas", []):
        if c["score"] < thr_head: continue
        if key(c["box"]) in mh: continue
        if any(abs(0.5 * (c["box"][0] + c["box"][2]) - 0.5 * (h[0] + h[2])) < 3 and abs(0.5 * (c["box"][1] + c["box"][3]) - 0.5 * (h[1] + h[3])) < 3 for h in [list(k) for k in mh]): continue   # the same head of a grupo, a box apart
        w, h = c["box"][2] - c["box"][0], c["box"][3] - c["box"][1]
        (small if (w < SMALL_W or (ratio_small and w < SMALL_R[0] * med_w and h < SMALL_R[1] * med_h)) else heads).append(c)
    palos = [p for p in G.get("palos", []) if not any(same_palo(p["box"], q) for q in mp)]
    mine = {i: [] for i in range(len(palos))}; own = {}
    for hi, h in enumerate(heads):
        best = None
        for pi, p in enumerate(palos):
            c = head_cost(h["box"], p["box"], p.get("up"))
            if c is not None and (best is None or c < best[0]): best = (c, pi)
        if best: mine[best[1]].append(hi); own[hi] = best[1]
    # a chord stacks up beyond the end of the palo the Grupos detector gave: the heads in the same column that the stem's ink reaches, a step at a time
    for pi, p in enumerate(palos):
        up = p.get("up")
        if up is None or not mine[pi]: continue
        px = 0.5 * (p["box"][0] + p["box"][2])
        for _ in range(8):
            far = max(0.5 * (heads[h]["box"][1] + heads[h]["box"][3]) for h in mine[pi]) if up else min(0.5 * (heads[h]["box"][1] + heads[h]["box"][3]) for h in mine[pi]); nxt = []
            for hi, h in enumerate(heads):
                if hi in own or hi in mine[pi]: continue
                b = h["box"]; hy = 0.5 * (b[1] + b[3]); hw = 0.5 * (b[2] - b[0]); d = (hy - far) if up else (far - hy)
                if not (0 < d <= 27 and 0.25 * hw <= abs(px - 0.5 * (b[0] + b[2])) <= hw + 6): continue
                if d > 27 and ic is not None and ic.stem_run(px, far, hy, up) < 0.8: continue   # a third apart or less: the next head of the chord, the print may break the stem
                nxt.append(hi)
            if not nxt: break
            for hi in nxt: mine[pi].append(hi); own[hi] = pi
    hair = set()   # a palo that is a hairline beside a chord of hollow heads: a barline that touches redondas, not a palo (``hairline``)
    if ic is not None:
        hv = {pi: hairline(ic, p["box"], [heads[h]["box"] for h in mine[pi]], True) for pi, p in enumerate(palos) if mine[pi]}   # True / False / None (no clear row to weigh: the palo lies between its own heads)
        for pi, v in hv.items():
            if v is None:   # the same line goes on in the same column: a palo that stands on the line of one that is a hairline (the other piece of the same barline) is one too
                px = 0.5 * (palos[pi]["box"][0] + palos[pi]["box"][2])
                v = any(w and abs(0.5 * (palos[o]["box"][0] + palos[o]["box"][2]) - px) <= 4 and max(palos[o]["box"][1], palos[pi]["box"][1]) - min(palos[o]["box"][3], palos[pi]["box"][3]) <= 3 * SP for o, w in hv.items() if o != pi)
                if v and not all(RD_hollow(ic, heads[h]["box"]) for h in mine[pi]): v = False
            if v:
                p = palos[pi]; dropped.append({"item": "palo", "rule": "hairline-barline", "box": [round(x, 1) for x in p["box"]], "score": p["score"], "heads": [heads[h]["box"] for h in mine[pi]]})
                for hi in mine[pi]: own.pop(hi, None)
                mine[pi] = []; hair.add(pi)
    out = []
    pent = lambda b: ic.place(0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))[0] if ic is not None else 0
    for pi, p in enumerate(palos):
        if pi in hair: continue
        if not mine[pi]:
            # why a palo has no head: the other stem of a grupo's head, the second stem of a figura's head (one head, two palos), a head not sure enough (0.15 to 0.3), or nothing (an orphan)
            why = "orphan"
            for c in G.get("cabezas", []):
                if c["score"] < 0.15 or head_cost(c["box"], p["box"], p.get("up")) is None: continue
                why = "second-palo-of-a-grupo-head" if key(c["box"]) in mh else "second-palo-of-a-figura-head" if c["score"] >= thr_head else "head-below-threshold"; break
            dropped.append({"item": "palo", "rule": "no-heads", "why": why, "box": [round(v, 1) for v in p["box"]], "score": p["score"]}); continue
        by = {}   # a palo that runs through two pentagramas holds one unit in each (the truth writes a part per pentagrama)
        for h in mine[pi]: by.setdefault(pent(heads[h]["box"]), []).append(h)
        for pg, hs in sorted(by.items(), key=lambda kv: -len(kv[1])):
            hb = [heads[h]["box"] for h in hs]; hy = [0.5 * (b[1] + b[3]) for b in hb]; up = p.get("up")
            if up is None: up = bool(np.mean(hy) > 0.5 * (p["box"][1] + p["box"][3]))   # a palo cut by the border: the heads are at its far end
            out.append({"heads": hb, "palo": [float(v) for v in p["box"]], "up": bool(up), "pent": pg, "shared": len(by) > 1, "score": float(min([heads[h]["score"] for h in hs] + [p["score"]]))})
    # the heads with no palo: the heads of one column in one pentagrama are one unit (the redondas of a chord)
    loose = [hi for hi in range(len(heads)) if hi not in own]; loose.sort(key=lambda hi: (pent(heads[hi]["box"]) if pent(heads[hi]["box"]) is not None else -1, heads[hi]["box"][0]))
    groups = []
    for hi in loose:
        b = heads[hi]["box"]; hw = 0.5 * (b[2] - b[0]); g = None
        for G_ in groups:
            if G_["pent"] == pent(b) and any(linked(b, heads[o]["box"]) for o in G_["h"]): g = G_; break
        if g is None: groups.append({"pent": pent(b), "h": [hi]})
        else: g["h"].append(hi)
    for g in groups:
        hb = [heads[o]["box"] for o in g["h"]]; pk = ink_palo(ic, hb) if ic is not None else None
        if pk is not None and hairline(ic, pk[0], hb): dropped.append({"item": "palo", "rule": "hairline-barline", "box": [round(v, 1) for v in pk[0]], "score": 0.0, "heads": hb}); pk = None   # the same hairline found again on the ink
        out.append({"heads": hb, "palo": pk[0] if pk else None, "up": pk[1] if pk else None, "pent": g["pent"], "shared": False, "ink_palo": bool(pk), "score": float(min(heads[o]["score"] for o in g["h"]))})
    return out, [{"box": c["box"], "score": c["score"]} for c in small], dropped


def RD_hollow(ic, b) -> bool:
    from . import read as RD
    return RD.head_fill(ic, b) < 0.5 and b[2] - b[0] >= HAIR_HEAD


def hairline(ic, palo, hb, none_ok: bool = False):
    """the palo of a chord of HOLLOW heads is a hairline: its ink across is under ``HAIR_W`` of a staff line's (the thin barline a print draws against the last chord of a line: the heads are redondas, which have no palo).
    Only hollow chords (the middle of every head white) of redonda-wide heads (``HAIR_HEAD``) are looked at: a filled head, or a blanca, keeps its palo whatever the print. ``none_ok``: None when the palo has no row
    clear of its heads to weigh (a palo that lies between its own heads), else False"""
    lw = ic.line_weight()
    if lw <= 0 or not all(RD_hollow(ic, b) for b in hb): return False
    w = ic.stroke_weight(0.5 * (palo[0] + palo[2]), palo[1], palo[3], hb)
    if w is None: return None if none_ok else False
    return w < HAIR_W * lw


def linked(a, b) -> bool:
    """two stemless heads of one acorde: the same column (centres within 0.6 of a half head), or side by side and touching, a second apart (centres at most 2.3 half heads across and 1.1 spaces down)"""
    hw = 0.5 * min(a[2] - a[0], b[2] - b[0]); dx = abs(0.5 * (a[0] + a[2]) - 0.5 * (b[0] + b[2])); dy = abs(0.5 * (a[1] + a[3]) - 0.5 * (b[1] + b[3]))
    return (dx <= 1.1 * hw) or (dx <= 2.3 * hw and dy <= 1.1 * SP)


def ink_palo(ic, hb, min_len: float = 1.7 * SP):
    """a palo for heads that the Grupos detector gave none (a stem it did not find): the longest unbroken run of ink up from the right edge of the heads or down from their left edge
    ([x - 2, y0, x + 2, y1], up) or None"""
    xr = float(np.mean([b[2] for b in hb])); xl = float(np.mean([b[0] for b in hb])); cys = [0.5 * (b[1] + b[3]) for b in hb]; best = None
    for up, x0 in ((True, xr), (False, xl)):
        y_start = max(cys) if up else min(cys); y_far = min(cys) if up else max(cys)
        for dx in ((-5, -4, -3, -2, -1, 0, 1) if up else (0, 1, 2, 3, 4, 5, -1)):
            x = int(round(x0 + dx))
            if not (0 <= x < ic.W): continue
            col = ic.loose[:, x]; y = int(round(y_far)); step = -1 if up else 1; gap = 0; end = y
            while 0 < y < ic.H - 1 and gap <= 2:
                y += step
                if col[y]: gap = 0; end = y
                else: gap += 1
            run = abs(end - y_far)
            if run >= min_len and thin(ic, x, y_far, end, [b for b in hb]) and (best is None or run > best[0]): best = (run, up, x, end, y_start)
    if best is None: return None
    _, up, x, end, y_start = best
    y0, y1 = (float(end), float(y_start)) if up else (float(y_start), float(end))
    return [float(x - 2), y0, float(x + 2), y1], up


def thin(ic, x, ya, yb, hb, max_w: int = 9, frac: float = 0.85) -> bool:
    """the run of ink between ya and yb (beyond the heads ``hb``) is a stem: thin (``max_w`` px at most) on ``frac`` of its rows, not the touching edges of stacked heads"""
    n = ok = 0   # only the first 1.25 spaces beyond the head (flags widen the far end of a stem, and a chord's heads touch)
    a, b = (int(ya - 14 - 30), int(ya - 14)) if yb < ya else (int(ya + 14), int(ya + 14 + 30))
    for y in range(max(1, a), min(ic.H - 1, b)):
        if any(h[1] - 2 <= y <= h[3] + 2 and h[0] - 8 <= x <= h[2] + 8 for h in hb): continue
        row = ic.loose[y]; xs = [xx for xx in range(max(0, x - 5), min(ic.W, x + 6)) if row[xx]]
        if not xs: continue
        c = min(xs, key=lambda v: abs(v - x)); l = c
        while l > 0 and row[l - 1]: l -= 1
        r = c
        while r < ic.W - 1 and row[r + 1]: r += 1
        n += 1; ok += (r - l + 1) <= max_w
    return n >= 8 and ok >= frac * n
