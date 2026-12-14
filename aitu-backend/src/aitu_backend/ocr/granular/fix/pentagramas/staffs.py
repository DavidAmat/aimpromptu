# Copied from aitu-backend/ocr/lab/granular/fix/pentagramas/staffs.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The step ``staffs in -> staffs out`` before the scene (3B.4.1): the pentagramas that ``detect.find_all`` sees in the línea image and the segmenter's staffs do not have are added.

``complete(img, staffs, staff_meta)`` keeps the given staffs exactly as they are (the same objects, the same order in the relative order of the list) and adds the found ones that no given
staff explains, then sorts all of them top to bottom (``staff_meta`` permuted the same way). With ``ON = False``, or nothing new, the inputs come back unchanged (the same list objects).
Never added: a found staff that shares some lines with a given one (a shifted or shorter copy: reported as ``conflict``) and the staffs cut by the image's edge (reported as ``cut``).
"""

from __future__ import annotations

import numpy as np

from ...det.claves.rules import Staff
from . import detect as D

ON = True
MAX_GAP = 1200  # px: a found piece that continues a given staff across a gap this wide belongs to it
JOINT = 400  # px over which the offset between the given and the found lines at the joint decays
ROLE_FULL = 0.9  # a staff this wide (x the widest of the línea) is a hand
SLOPE_TOL = 0.012  # an added staff has the page's skew: the slope of the given staffs (the median), within this


def _band(cols):
    return float(np.nanmin(cols[0])), float(np.nanmax(cols[4]))


def _match(f, g):
    """how a found item ``f`` relates to a given Staff ``g``: 'same' (all five lines coincide at the shared x), 'conflict' (some lines coincide or the bands cross over a shared x), None (apart)"""
    d = f["space"]
    ok = ~np.isnan(f["cols"][0]) & ~np.isnan(g.cols[0]) & ~np.isnan(g.cols[4])
    if ok.sum() < 8:
        return None
    dev = np.median(np.abs(f["cols"][:, ok] - g.cols[:, ok]), axis=1)  # line k of f against line k of g
    if bool((dev <= 0.3 * max(d, float(g.sp(g.x0)))).all()):
        return "same"
    n, _ = D._overlap_lines(g.cols, f["cols"], d)
    if n >= 1:
        return "conflict"
    fa, fb = _band(np.where(ok[None, :], f["cols"], np.nan))
    ga, gb = _band(np.where(ok[None, :], g.cols, np.nan))
    if min(fb, gb) - max(fa, ga) > 0.3 * min(fb - fa, gb - ga):
        return "conflict"
    return None


def _kind(item, staffs, meta):
    """ossia | footnote | third | unknown for an added staff"""
    hands = [s for s, m in zip(staffs, meta) if m.get("role") in ("upper", "lower", "single") or (m.get("role") != "extra" and not m.get("extra"))]
    if not hands:
        return "unknown"
    top, bot = _band(item["cols"])
    h_top = min(_band(s.cols)[0] for s in hands)
    h_bot = max(_band(s.cols)[1] for s in hands)
    if bot < h_top:
        return "ossia"
    if top > h_bot:
        return "footnote" if item["small"] else "third"
    return "unknown"


def _ends(cols):
    ok = np.flatnonzero(~np.isnan(cols[0]) & ~np.isnan(cols[4]))
    return (int(ok[0]), int(ok[-1])) if ok.size else (0, 0)


def _collinear(fcols, comp, d):
    """a found piece that does not overlap a component (a given staff or a piece already owned by it) in x, but continues its five lines across a gap (<= ``MAX_GAP`` px) at the component's slope"""
    fa, fb = _ends(fcols)
    ca, cb = _ends(comp)
    if fa > cb:
        gap, xj, xf, sgn = fa - cb, cb, fa, 1
    elif fb < ca:
        gap, xj, xf, sgn = ca - fb, ca, fb, -1
    else:
        return False
    if gap > MAX_GAP:
        return False
    w = slice(max(ca, cb - 200), cb + 1) if sgn == 1 else slice(ca, min(cb, ca + 200) + 1)
    xs = np.arange(comp.shape[1])[w]
    slope = float(np.median([np.polyfit(xs, comp[k, w], 1)[0] for k in range(5)])) if len(xs) > 8 else 0.0
    slope = float(np.clip(slope, -0.01, 0.01))
    tol = 0.4 * d + 0.004 * gap
    for k in range(5):
        pred = comp[k, xj] + slope * (xf - xj)
        win = slice(xf, xf + 100) if sgn == 1 else slice(max(0, xf - 100), xf + 1)
        v = fcols[k, win]
        v = v[~np.isnan(v)]
        if v.size == 0 or abs(float(np.median(v)) - pred) > tol:
            return False
    return True


def _extend(g, pieces, sp):
    """the given staff ``g`` with the lines of its found ``pieces`` laid over the stretches beyond its own x range (more than 2 spaces): -> (new cols, [x0, x1]) or None.
    The found lines meet the given ones at the joint (the offset there decays over ``JOINT`` px); across a gap between pieces the lines are interpolated; the given cols stay as they are."""
    W = g.cols.shape[1]
    gx0, gx1 = _ends(g.cols)
    ux0 = min(_ends(f["cols"])[0] for f in pieces)
    ux1 = max(_ends(f["cols"])[1] for f in pieces)
    left, right = gx0 - ux0 > 2 * sp, ux1 - gx1 > 2 * sp
    if not (left or right):
        return None
    F = np.full((5, W), np.nan)
    for f in sorted(pieces, key=lambda f: -(f["x1"] - f["x0"])):
        fill = np.isnan(F) & ~np.isnan(f["cols"])
        F[fill] = f["cols"][fill]
    xs = np.arange(W)
    lo, hi = min(ux0, gx0), max(ux1, gx1)
    Fi = np.full((5, W), np.nan)
    for k in range(5):
        kn = ~np.isnan(F[k])
        Fi[k, lo:hi + 1] = np.interp(xs[lo:hi + 1], xs[kn], F[k, kn])
    cols = g.cols.astype(np.float64).copy()
    if right:
        x = xs[gx1 + 1:ux1 + 1]
        for k in range(5):
            cols[k, x] = Fi[k, x] + (g.cols[k, gx1] - Fi[k, gx1]) * np.clip(1 - (x - gx1) / JOINT, 0, 1)
    if left:
        x = xs[ux0:gx0]
        for k in range(5):
            cols[k, x] = Fi[k, x] + (g.cols[k, gx0] - Fi[k, gx0]) * np.clip(1 - (gx0 - x) / JOINT, 0, 1)
    return cols.astype(np.float32), [gx0, gx1]


def own(items, staffs):
    """-> (owner {found index: given index}, rels {found index: [(given index, 'same'|'conflict'|None)]}): which given staff each found piece is a part of (its five lines coincide with the
    given ones where they overlap in x, or continue them across a gap), and which given staffs a piece only partly shares lines with (a conflict)"""
    owner: dict[int, int] = {}
    rels: dict[int, list] = {}
    for fi, f in enumerate(items):
        rels[fi] = [(gi, _match(f, g)) for gi, g in enumerate(staffs)]
        same = [gi for gi, r in rels[fi] if r == "same"]
        if same:
            owner[fi] = same[0]
    # pieces that continue a given staff across a gap (or past its end) without overlapping it
    for _ in range(3):
        grew = False
        for fi, f in enumerate(items):
            if fi in owner or any(r == "conflict" for _, r in rels[fi]):
                continue
            for gi, g in enumerate(staffs):
                comps = [g.cols] + [items[o]["cols"] for o, og in owner.items() if og == gi]
                if any(_collinear(f["cols"], c, f["space"]) for c in comps):
                    owner[fi] = gi
                    grew = True
                    break
        if not grew:
            break
    return owner, rels


def complete(img, staffs, staff_meta=None, found=None):
    """-> (staffs, staff_meta, report). ``found`` = ``detect.find_all(img)`` already computed (items, cut), to avoid reading the image twice.
    (1) a found staff that no given one explains is added; (2) a given staff that the found lines (its own pieces, across gaps too) run past by more than 2 spaces is extended over them
    (the segmenter loses the lines under dense beams and then calls the short staff ``extra``); the roles of the normal-size full-width staffs are then recomputed (two: upper, lower; one: single)."""
    items, cut = found if found is not None else D.find_all(img)
    meta_in = staff_meta if staff_meta is not None else [{"role": s.name, "extra": None, "small": False} for s in staffs]
    report: dict = {"added": [], "cut": [], "unseen": [], "range": [], "conflict": [], "extended": [], "roles": [], "found": len(items), "given": len(staffs), "_items": items, "_cut": cut}
    owner, rels = own(items, staffs)
    matched: dict[int, int] = {}
    for fi, gi in owner.items():
        matched.setdefault(gi, fi)
    new = []
    for fi, f in enumerate(items):
        if fi in owner:
            continue
        rel = rels[fi]
        if any(r == "conflict" for _, r in rel):
            report["conflict"].append({"found": fi, "x0": f["x0"], "x1": f["x1"], "space": f["space"], "with": [gi for gi, r in rel if r == "conflict"]})
            continue
        if staffs and abs(f["slope"] - float(np.median([D.slope_of(g.cols) for g in staffs]))) > SLOPE_TOL:
            report["conflict"].append({"found": fi, "x0": f["x0"], "x1": f["x1"], "space": f["space"], "with": [], "why": "slope"})  # sloping beams, not the page's skew
            continue
        new.append(f)
    ext: dict[int, tuple] = {}
    for gi, g in enumerate(staffs):
        if gi not in matched:
            report["unseen"].append({"staff": gi, "x0": g.x0, "x1": g.x1})
            continue
        f = items[matched[gi]]
        sp = float(f["space"])
        d0, d1 = f["x0"] - g.x0, f["x1"] - g.x1
        if abs(d0) > 2 * sp or abs(d1) > 2 * sp:
            report["range"].append({"staff": gi, "given": [g.x0, g.x1], "found": [f["x0"], f["x1"]], "dx0": round(float(d0), 1), "dx1": round(float(d1), 1)})
        pieces = [items[fi] for fi, og in owner.items() if og == gi]
        e = _extend(g, pieces, sp)
        if e is not None:
            ext[gi] = e
    for c in cut:
        if any(_match({"cols": c["cols"], "space": c["space"]}, g) is not None for g in staffs):
            continue
        if staffs and abs(D.slope_of(c["cols"]) - float(np.median([D.slope_of(g.cols) for g in staffs]))) > SLOPE_TOL:
            continue  # not the page's skew: a sloping beam or slur
        report["cut"].append({"side": c["side"], "x0": c["x0"], "x1": c["x1"], "space": c["space"], "nvis": c["nvis"], "small": c["small"]})
    if not ON or not (new or ext):
        return staffs, staff_meta, report
    allst = list(staffs)
    allmeta = list(meta_in)
    was: dict[int, list] = {}
    for gi, (cols, old) in ext.items():
        g = staffs[gi]
        allst[gi] = Staff(cols, g.clef, g.name)
        allmeta[gi] = dict(meta_in[gi], extended=old)
        was[gi] = old
    n_given = len(allst)
    for f in new:
        kind = _kind(f, staffs, meta_in)
        allst.append(Staff(f["cols"], None, "extra"))
        allmeta.append({"role": "extra", "extra": kind, "small": bool(f["small"]), "added": "fix-pentagramas"})
        report["added"].append({"kind": kind, "x0": f["x0"], "x1": f["x1"], "space": f["space"], "small": bool(f["small"]), "score": f["score"]})
    order = sorted(range(len(allst)), key=lambda i: float(np.nanmedian(allst[i].cols[0])))
    # roles: an extended normal-size ``extra`` that now spans >= 90 % of the widest staff is a hand
    width = [allst[i].x1 - allst[i].x0 for i in range(len(allst))]
    widest = max(width)
    full = [i for i in order if not allmeta[i].get("small") and width[i] >= ROLE_FULL * widest]
    if any(i in was and allmeta[i].get("role") == "extra" for i in full):
        roles = ["upper", "lower"] if len(full) == 2 else ["single"] if len(full) == 1 else None
        if roles is None:
            report["roles"].append({"unresolved": [i for i in full], "why": f"{len(full)} normal-size full-width staffs"})
        else:
            for i, role in zip(full, roles):
                if allmeta[i].get("role") != role or allmeta[i].get("extra"):
                    allmeta[i] = dict(allmeta[i], role=role, extra=None, role_was=allmeta[i].get("role"), extra_was=allmeta[i].get("extra"))
                    report["roles"].append({"staff": i if i < n_given else None, "role": role, "role_was": allmeta[i]["role_was"]})
    for gi, (cols, old) in ext.items():
        g2 = allst[gi]
        report["extended"].append({"staff": gi, "old": old, "new": [g2.x0, g2.x1], "role_was": meta_in[gi].get("role"), "role": allmeta[gi].get("role")})
    return [allst[i] for i in order], [allmeta[i] for i in order], report


def staffs_from_scene(scene: dict):
    """-> (staffs, meta): ``Staff`` objects from the scene's ``staffs[].lines`` (samples [x, y0..y4] every 32 px, linear between) over the image width, and the ``staff_meta`` list."""
    W = int(scene["image"]["size"][0])
    xa = np.arange(W, dtype=np.float32)
    out, meta = [], []
    for s in scene["staffs"]:
        L = np.array(s["lines"], np.float64)
        xs = L[:, 0]
        cols = np.stack([np.interp(xa, xs, L[:, 1 + k]) for k in range(5)]).astype(np.float32)
        cols[:, (xa < xs[0] - 4) | (xa > xs[-1] + 4)] = np.nan
        out.append(Staff(cols, None, s["role"]))
        meta.append({"role": s["role"], "extra": s.get("extra"), "small": bool(s.get("small", False))})
    return out, meta
