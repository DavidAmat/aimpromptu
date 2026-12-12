"""Pure geometry of the grupos fix (no image needed except in the column rule of ``chord_target``): where the beams of a grupo stand at an x, who the neighbouring members are, which heads may join a grupo
(``candidate_units``), where (``join_target``) and which member a stacked head belongs to (``chord_target``).

Rules of the user (3B.4.4):
- Rule 5: a head between two members of a grupo, in a pentagrama where only that grupo stands at that x, belongs to the grupo even with a faint palo (the palo is inferred from the beam and the head).
- Rule 6: chords joined by the same líneas gruesas (beams) are one member of the grupo: a head stacked in the column of a member (same stem) belongs to that member.

``scene`` is the scene dict of ``lab/granular/scene`` (README section 3); nothing here changes it.
"""

from __future__ import annotations

import numpy as np

from ...scene import conflicts as CF

SP = 24.0
COL = 0.6  # a column: heads whose centres lie within COL head widths in x
MIN_SIDE = 4.0  # px: the unit is this far from a neighbour's palo
INK = 140  # a pixel darker than this is ink
GAP_NO_IMG = 1.2 * SP  # column rule without an image: the gap between the palo's end and the head's centre
GAP_MAX = 4.5 * SP
NEAR_SP = 2.5  # see ``neighbours``; 0 = the pentagrama must be the same
EDGE = 8.0  # px: the head's edge on the palo's centre


def ctr(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def hw_of(h) -> float:
    return h["box"][2] - h["box"][0]


def heads_by_id(scene: dict) -> dict:
    return {h["id"]: h for h in scene["heads"]}


def palo_x(m) -> float:
    return 0.5 * (m["palo"][0] + m["palo"][2])


def members_x(g) -> list:
    """the palo centre x of every member of the grupo, in the member order"""
    return [palo_x(m) for m in g["members"]]


def _y_at(poly, x: float):
    """(top y, bottom y) of the polygon ``poly`` (list of points) on the vertical line x, or None"""
    ys = []
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if x0 == x1:
            if abs(x - x0) < 1e-6:
                ys += [y0, y1]
            continue
        if min(x0, x1) - 1e-6 <= x <= max(x0, x1) + 1e-6:
            t = (x - x0) / (x1 - x0)
            ys.append(y0 + t * (y1 - y0))
    return (min(ys), max(ys)) if ys else None


def beam_at(g, x: float):
    """-> (n_cover, inner_y_up, inner_y_down, outer_y_up, outer_y_down) of the beams of grupo ``g`` at the column x, or None when no (non-stub) poly holds x.
    n_cover = the number of beam levels that cover x. Palos up: the beams hang at the top, outer = the top edge of the highest poly (``outer_y_up``) and inner = the bottom edge of the lowest (``inner_y_up``, the beam nearest the heads);
    palos down: the beams stand at the bottom: inner = the top edge of the highest poly (``inner_y_down``), outer = the bottom edge of the lowest (``outer_y_down``)."""
    tops, bots, levels = [], [], set()
    for p in g.get("polys", []):
        if p.get("stub"):
            continue
        pts = p["points"]
        xs = [q[0] for q in pts]
        if not (min(xs) - 0.5 <= x <= max(xs) + 0.5):
            continue
        r = _y_at(pts, min(max(x, min(xs)), max(xs)))
        if r is None:
            continue
        tops.append(r[0])
        bots.append(r[1])
        levels.add(p.get("level"))
    if not tops:
        return None
    return len(levels), max(bots), min(tops), min(tops), max(bots)


def neighbours(g, x: float, pent, hbi: dict, side: float = MIN_SIDE, y: float | None = None):
    """the nearest members of ``g`` on each side of x by palo centre x (at least ``side`` px away), among the members with a head in pentagrama ``pent`` -> (L, R); either may be None.
    With ``y`` (the unit's mean centre y) a member also counts when one of its heads lies within ``NEAR_SP`` spaces of y whatever its pentagrama: a staff that ends in the line (an ``extra`` one) leaves the heads
    after its end in the other pentagrama (beethoven sonatas_32 p0092 l2 g6)."""
    L = R = None
    for m in g["members"]:
        if not any(hbi.get(i, {}).get("pentagrama") == pent or (y is not None and NEAR_SP > 0 and i in hbi and abs(ctr(hbi[i]["box"])[1] - y) <= NEAR_SP * SP) for i in m["heads"]):
            continue
        px = palo_x(m)
        if px < x - side and (L is None or px > palo_x(L)):
            L = m
        if px > x + side and (R is None or px < palo_x(R)):
            R = m
    return L, R


def _majority_small(g, hbi) -> bool:
    v = [bool(hbi[i].get("small")) for m in g["members"] for i in m["heads"] if i in hbi]
    return sum(v) * 2 > len(v)


# ------------------------------------------------------------------------------------------------------------------------------ the candidates


def candidate_units(scene: dict) -> list:
    """the heads that may join a grupo, in columns: [{"heads": ids (by y), "pentagrama", "figura": id|None, "palo": box|None, "up": bool|None, "x": centre x, "small": bool}], by x.
    (a) orphans that are not hollow, (b) figuras with every head filled, figure 4 (or 8 with at most one gancho), no ``same_note``; their palo (or its absence) is checked against the grupo later.
    The heads of one figura stay together; orphans of one pentagrama whose centres lie within 0.6 head widths in x of each other or of a figura's heads share its column; an orphan in the column of any other figura / adorno head is no candidate."""
    hbi = heads_by_id(scene)
    units: list = []
    cand_f = set()
    for f in scene["figuras"]:
        hs = [hbi[i] for i in f["heads"] if i in hbi]
        if not hs or f.get("same_note") or any(h.get("hollow") for h in hs):
            continue
        if f.get("figure") == 4 or (f.get("figure") == 8 and (f.get("ganchos") or 0) <= 1):
            pent = hs[0]["pentagrama"]
            if pent is None or any(h["pentagrama"] != pent for h in hs):
                continue
            cand_f.add(f["id"])
            units.append({"heads": [h["id"] for h in hs], "pentagrama": pent, "figura": f["id"], "palo": f.get("palo"), "up": f.get("up")})
    other = [h for h in scene["heads"] if h["owner"] in ("figura", "adorno") and h["of"] not in cand_f]  # the heads of non-candidate figuras and of adornos
    orphans = sorted((h for h in scene["heads"] if h["owner"] == "orphan" and not h.get("hollow") and h["pentagrama"] is not None), key=lambda h: (h["pentagrama"], ctr(h["box"])[0]))
    for h in orphans:
        cx = ctr(h["box"])[0]
        tol = COL * hw_of(h)
        if any(o["pentagrama"] == h["pentagrama"] and abs(ctr(o["box"])[0] - cx) <= tol for o in other):
            continue
        for u in units:  # the column of a candidate figura or of an orphan unit
            if u["pentagrama"] == h["pentagrama"] and any(abs(ctr(hbi[i]["box"])[0] - cx) <= tol for i in u["heads"]):
                u["heads"].append(h["id"])
                break
        else:
            units.append({"heads": [h["id"]], "pentagrama": h["pentagrama"], "figura": None, "palo": None, "up": None})
    out = []
    for u in units:
        hs = sorted((hbi[i] for i in u["heads"]), key=lambda h: ctr(h["box"])[1])
        u["heads"] = [h["id"] for h in hs]
        u["x"] = float(np.mean([ctr(h["box"])[0] for h in hs]))
        u["small"] = all(bool(h.get("small")) for h in hs)
        if len({bool(h.get("small")) for h in hs}) > 1:
            continue
        out.append(u)
    out.sort(key=lambda u: (u["x"], u["pentagrama"]))
    return out


# ------------------------------------------------------------------------------------------------------------------------------ rule 5: between two members


def _covered(scene, unit, g, hbi) -> bool:
    """is the unit's x inside the palo x range of a member group of another grupo with heads in the same pentagrama?"""
    for o in scene["grupos"]:
        if o is g or o["id"] == g["id"]:
            continue
        xs = [palo_x(m) for m in o["members"] if any(hbi.get(i, {}).get("pentagrama") == unit["pentagrama"] for i in m["heads"])]
        if xs and min(xs) <= unit["x"] <= max(xs):
            return True
    return False


def in_member_column(g, unit, hbi) -> bool:
    for m in g["members"]:
        for i in m["heads"]:
            h = hbi.get(i)
            if h and h["pentagrama"] == unit["pentagrama"]:
                for j in unit["heads"]:
                    if abs(ctr(h["box"])[0] - ctr(hbi[j]["box"])[0]) <= COL * hw_of(h):
                        return True
    return False


def new_palo_x(unit: dict, hbi: dict, up: bool) -> float:
    """x of the palo a new member gets: the heads' right edge - 1.5 px (up) or left edge + 1.5 px (down)"""
    return (max(hbi[i]["box"][2] for i in unit["heads"]) - 1.5) if up else (min(hbi[i]["box"][0] for i in unit["heads"]) + 1.5)


def path_free(scene: dict, unit: dict, px: float, up: bool, inner_y: float) -> bool:
    """is the path of the inferred palo free? No head that is not in the unit lies in the palo's column (centre x within half a head width of ``px``) between the unit's nearest head and the inner beam y
    (a head there has a palo of its own that runs to the beam: the real member at that x, as the upper chord of a grupo shared by two pentagramas)"""
    mine = set(unit["heads"])
    hbi = heads_by_id(scene)
    cy = [ctr(hbi[i]["box"])[1] for i in unit["heads"]]
    near = min(cy) if up else max(cy)
    lo, hi = (inner_y, near) if up else (near, inner_y)
    for h in scene["heads"]:
        if h["id"] in mine:
            continue
        x, y = ctr(h["box"])
        if abs(x - px) <= 0.5 * hw_of(h) and lo < y < hi:
            return False
    return True


def join_target(scene: dict, unit: dict, hbi: dict | None = None):
    """-> (grupo, insert index of the new member, n beams, direction up: bool) or None. All conditions of Rule 5 (see the module's docstring and the fix's plan)."""
    hbi = hbi or heads_by_id(scene)
    x, pent = unit["x"], unit["pentagrama"]
    for g in scene["grupos"]:
        L, R = neighbours(g, x, pent, hbi, y=float(np.mean([ctr(hbi[i]["box"])[1] for i in unit["heads"]])))
        if L is None or R is None or L["up"] != R["up"]:
            continue
        n = min(L["right"], R["left"])
        if n < 1:
            continue
        b = beam_at(g, x)
        if b is None:
            continue
        up = bool(L["up"])
        _, in_up, in_dn, out_up, out_dn = b
        ys = [ctr(hbi[i]["box"])[1] for i in unit["heads"]]
        plen = max(L["palo"][3] - L["palo"][1], R["palo"][3] - R["palo"][1])
        if unit.get("palo") is not None:
            plen = max(plen, unit["palo"][3] - unit["palo"][1])
        if up:  # the nearest head of a chord reaches as far as the members' palos; the chord's stem goes on to its farthest head
            if not all(y > in_up + 0.5 * SP for y in ys) or min(y - in_up for y in ys) > plen + 2 * SP:
                continue
        else:
            if not all(y < in_dn - 0.5 * SP for y in ys) or min(in_dn - y for y in ys) > plen + 2 * SP:
                continue
        if unit.get("palo") is not None:
            if unit.get("up") is None or bool(unit["up"]) != up:
                continue
            if up and unit["palo"][1] < out_up - 0.5 * SP:
                continue
            if not up and unit["palo"][3] > out_dn + 0.5 * SP:
                continue
        elif unit.get("up") is not None and bool(unit["up"]) != up:
            continue
        if unit["small"] != _majority_small(g, hbi):
            continue
        if _covered(scene, unit, g, hbi) or in_member_column(g, unit, hbi):
            continue
        px = new_palo_x(unit, hbi, up)
        if not (palo_x(L) + MIN_SIDE < px < palo_x(R) - MIN_SIDE):
            continue  # the inferred palo would stand on a neighbour's palo
        if not path_free(scene, unit, px, up, in_up if up else in_dn):
            continue
        idx = next((k for k, m in enumerate(g["members"]) if palo_x(m) > px), len(g["members"]))
        return g, idx, n, up
    return None


# ------------------------------------------------------------------------------------------------------------------------------ rule 6: a head stacked on a member


def _column_ink(img, x: float, ya: float, yb: float, shift: int = 4) -> float:
    """the share of the rows between ya and yb that have ink (< INK) in a 3 px wide column at x, the best column within +-``shift`` px of x (a faint stem of a scan is some pixels off the palo's box and broken: 0.6 on
    the pixels of the column would miss it)"""
    H, W = img.shape[:2]
    r0, r1 = max(0, int(round(min(ya, yb)))), min(H, int(round(max(ya, yb))) + 1)
    if r1 <= r0:
        return 0.0
    best = 0.0
    for d in range(-shift, shift + 1):
        xi = int(round(x)) + d
        x0, x1 = max(0, xi - 1), min(W, xi + 2)
        if x1 > x0:
            best = max(best, float((img[r0:r1, x0:x1] < INK).any(axis=1).mean()))
    return best


def chord_target(scene: dict, head: dict, img=None, hbi: dict | None = None):
    """the member of a grupo that the orphan ``head`` belongs to -> (grupo, member index, why) or None. The palo serves it (``conflicts.palo_serves``, reach 0.5 SP), it is stacked on a head of the member
    (``conflicts.unit_touching``), or the column rule: the head's edge on the palo (|edge - palo x| <= 8 px; right edge for palos up, left for down), the head beyond the palo's head end by at most 4.5 SP and, with an image,
    at least half of the 3 px column of the palo between its end and the head's centre is ink (without an image the gap is at most 1.2 SP). Only members with heads in the head's pentagrama; small heads only to small members."""
    if head.get("hollow") or head["pentagrama"] is None:
        return None
    hbi = hbi or heads_by_id(scene)
    pent = head["pentagrama"]
    small = bool(head.get("small"))
    hx, hy = ctr(head["box"])
    best = None  # (priority, distance, g, k, why)
    for g in scene["grupos"]:
        for k, m in enumerate(g["members"]):
            mh = [hbi[i] for i in m["heads"] if i in hbi and hbi[i]["pentagrama"] == pent]
            if not mh or any(bool(h.get("small")) != small for h in mh):
                continue
            d = CF.palo_serves(head["box"], m["palo"])
            if d is not None:
                c = (0, d, g, k, "palo")
            elif CF.unit_touching(head["box"], [(h["box"], k) for h in mh]) is not None:
                c = (1, min(np.hypot(ctr(h["box"])[0] - hx, ctr(h["box"])[1] - hy) for h in mh), g, k, "touch")
            else:
                c = None
                px = palo_x(m)
                up = bool(m["up"])
                edge = head["box"][2] if up else head["box"][0]
                if abs(edge - px) <= EDGE:
                    gap = (hy - m["palo"][3]) if up else (m["palo"][1] - hy)
                    if 0 < gap <= GAP_MAX:
                        if img is None:
                            ok = gap <= GAP_NO_IMG
                        else:
                            ya, yb = (m["palo"][3], hy) if up else (hy, m["palo"][1])
                            ok = _column_ink(img, px, ya, yb) >= 0.5
                        if ok:
                            c = (2, abs(edge - px), g, k, "column")
            if c and (best is None or c[:2] < best[:2]):
                best = c
    return None if best is None else (best[2], best[3], best[4])


# ------------------------------------------------------------------------------------------------------------------------------ extend: the beam goes on past the last (or before the first) member


FOLLOW_WIN = 0.4  # SP: the beam's rows are looked for within this of the predicted outer y
FOLLOW_RUN = 0.3  # SP: a dark run this thick in the window is the beam
FOLLOW_GAP = 4.0  # px: gaps of the beam in the ink (a staff line, a broken print) up to this are crossed
BEAM_RUN = 0.25  # SP: a dark run this thick is a beam (``ink_beams``)
EXT_INK = 0.6  # the share of rows with ink in the inferred palo's column


def beam_line(g, end: str):
    """the outer edge of the grupo's beam near its end ``end`` ("right" | "left") -> (x of the end member's palo, outer y there, inner y there, slope of the outer edge, up: bool, the end member, the next member) or None.
    The outer / inner y are those of ``beam_at`` at the end member and at the member next to it; the slope runs between them."""
    ms = sorted(g["members"], key=palo_x)
    if len(ms) < 2:
        return None
    ms = ms[::-1] if end == "right" else ms
    E = ms[0]
    up = bool(E["up"])
    xE = palo_x(E)
    bE = beam_at(g, xE)
    if bE is None:
        return None
    for N in ms[1:]:
        xN = palo_x(N)
        if abs(xN - xE) < SP:
            continue
        bN = beam_at(g, xN)
        if bN is None:
            continue
        k = 3 if up else 4  # outer: up -> outer_y_up (index 3), down -> outer_y_down (index 4)
        j = 1 if up else 2  # inner: up -> inner_y_up, down -> inner_y_down
        return xE, bE[k], bE[j], (bE[k] - bN[k]) / (xE - xN), up, E, N
    return None


def _y_out(line, x: float) -> float:
    return line[1] + line[3] * (x - line[0])


def _y_in(line, x: float) -> float:
    return line[2] + line[3] * (x - line[0])


def follow_beam(img, g, end: str, sp: float = SP):
    """follow the beam of grupo ``g`` in the ink beyond its end member (``end`` = "right" | "left"): from the end palo, column by column (2 px steps) along the slope of the grupo's beam, while the column holds a dark run (< 140) of
    at least 0.3 SP within +- 0.4 SP of the predicted outer y; gaps up to 4 px are crossed, the first longer gap stops it. -> the x reached, or None when it does not go past the end palo by 0.5 SP"""
    line = beam_line(g, end)
    if line is None:
        return None
    xE = line[0]
    H, W = img.shape[:2]
    step = 2 if end == "right" else -2
    last = xE
    x = xE
    need = max(1, int(round(FOLLOW_RUN * sp)))
    while 0 <= x + step < W:
        x += step
        yp = _y_out(line, x)
        r0, r1 = max(0, int(round(yp - FOLLOW_WIN * sp))), min(H, int(round(yp + FOLLOW_WIN * sp)) + 1)
        col = img[r0:r1, int(round(x))] < INK
        run = best = 0
        for v in col:
            run = run + 1 if v else 0
            best = max(best, run)
        if best >= need:
            last = x
        elif abs(x - last) > FOLLOW_GAP:
            break
    return last if abs(last - xE) >= 0.5 * sp else None


def beam_runs(img, x: float, outer_y: float, up: bool, sp: float = SP) -> list:
    """the beams seen in the column x (the pixel of 2 of the 3 columns x-1..x+1 dark): from the outer beam y inward (down the page for palos up, up for palos down) the dark runs of at least 0.25 SP separated by white,
    stopping at a white gap longer than 0.5 SP (the first beam may start up to 0.8 SP from outer_y) -> [(y top, y bottom)] from the outer beam inward"""
    H, W = img.shape[:2]
    xi = int(round(x))
    x0, x1 = max(0, xi - 1), min(W, xi + 2)
    if x1 <= x0:
        return []
    reach = int(round(5 * sp))
    out_margin = int(round(0.4 * sp))
    if up:
        y0, y1 = int(round(outer_y)) - out_margin, int(round(outer_y)) + reach
    else:
        y0, y1 = int(round(outer_y)) - reach, int(round(outer_y)) + out_margin
    y0, y1 = max(0, y0), min(H, y1)
    if y1 <= y0:
        return []
    col = (img[y0:y1, x0:x1] < INK).sum(axis=1) * 2 >= (x1 - x0)
    if not up:
        col = col[::-1]
    runs, start = [], None
    for i, v in enumerate(list(col) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i))
            start = None
    res, prev, first = [], 0, True
    for a, b in runs:
        gap = a - prev
        if gap > (0.8 if first else 0.5) * sp:
            break
        prev, first = b, False
        if b - a >= BEAM_RUN * sp:
            if up:
                res.append((float(y0 + a), float(y0 + b)))
            else:
                res.append((float(y1 - b), float(y1 - a)))
    return res


def ink_beams(img, x: float, outer_y: float, up: bool, sp: float = SP) -> int:
    """how many beams the ink shows in the column x from the outer beam y inward (``beam_runs``)"""
    return len(beam_runs(img, x, outer_y, up, sp))


def extend_target(scene: dict, unit: dict, img, hbi: dict | None = None, cache: dict | None = None):
    """a candidate unit past the last (or before the first) member of a grupo whose beam goes on in the ink to the unit's palo -> {"g", "idx", "side", "up", "px", "left", "right", "end_count", "line", "runs"} or None.
    The conditions of ``join_target`` for one neighbour only (the end member), the beam followed in the ink up to the unit's palo (``follow_beam``), the inferred palo's column with ink on at least 60 % of the rows between the
    nearest head and the beam, and ``path_free``. The beams of the new member are counted in the ink 6 px on its side of the grupo; the end member's facing count is that at the midpoint of the two palos (at least 1)."""
    if img is None:
        return None
    hbi = hbi or heads_by_id(scene)
    cache = {} if cache is None else cache
    x, pent = unit["x"], unit["pentagrama"]
    uy = float(np.mean([ctr(hbi[i]["box"])[1] for i in unit["heads"]]))
    ys = [ctr(hbi[i]["box"])[1] for i in unit["heads"]]
    for g in scene["grupos"]:
        if len(g["members"]) < 2:
            continue
        for side in ("right", "left"):
            line = beam_line(g, side)
            if line is None:
                continue
            xE, _, _, slope, up, E, N = line
            if bool(N["up"]) != up:
                continue
            if not any(hbi.get(i, {}).get("pentagrama") == pent or (NEAR_SP > 0 and i in hbi and abs(ctr(hbi[i]["box"])[1] - uy) <= NEAR_SP * SP) for i in E["heads"]):
                continue
            px = new_palo_x(unit, hbi, up)
            if side == "right" and not px > xE + MIN_SIDE or side == "left" and not px < xE - MIN_SIDE:
                continue
            key = (g["id"], side, round(xE, 1))
            if key not in cache:
                cache[key] = follow_beam(img, g, side)
            reached = cache[key]
            if reached is None or (side == "right" and px > reached + MIN_SIDE) or (side == "left" and px < reached - MIN_SIDE):
                continue
            inner = _y_in(line, px)
            outer = _y_out(line, px)
            plen = max(m["palo"][3] - m["palo"][1] for m in g["members"])
            if unit.get("palo") is not None:
                plen = max(plen, unit["palo"][3] - unit["palo"][1])
            if up:
                if not all(y > inner + 0.5 * SP for y in ys) or min(y - inner for y in ys) > plen + 2 * SP:
                    continue
            else:
                if not all(y < inner - 0.5 * SP for y in ys) or min(inner - y for y in ys) > plen + 2 * SP:
                    continue
            if unit.get("palo") is not None:
                if unit.get("up") is None or bool(unit["up"]) != up:
                    continue
                if up and unit["palo"][1] < outer - 0.5 * SP:
                    continue
                if not up and unit["palo"][3] > outer + 0.5 * SP:
                    continue
            elif unit.get("up") is not None and bool(unit["up"]) != up:
                continue
            if unit["small"] != _majority_small(g, hbi):
                continue
            if _covered(scene, unit, g, hbi) or in_member_column(g, unit, hbi):
                continue
            if not path_free(scene, unit, px, up, inner):
                continue
            near = min(ys) if up else max(ys)
            if _column_ink(img, px, near, inner) < EXT_INK:
                continue
            d = -6.0 if side == "right" else 6.0  # 6 px toward the grupo
            runs = beam_runs(img, px + d, _y_out(line, px + d), up)
            mid = 0.5 * (xE + px)
            n_mid = ink_beams(img, mid, _y_out(line, mid), up)
            n_new = max(1, len(runs))
            idx = next((k for k, m in enumerate(g["members"]) if palo_x(m) > px), len(g["members"]))
            return {"g": g, "idx": idx, "side": side, "up": up, "px": px, "n": n_new, "end_count": max(1, n_mid), "line": line, "runs": runs, "x_run": px + d, "E": E, "N": N, "reached": reached}
    return None
