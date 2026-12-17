# Copied from aitu-backend/ocr/lab/granular/fix/figuras/palos.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.12 a head with a printed palo and a wrong figure: a post hoc step ``scene JSON in -> scene JSON out`` (family "figuras").

The reader writes a head that no unit owns (an ``orphan``) as a negra, and a loose figura with no gancho as figure 4; the print shows a palo (stem) that reaches a línea gruesa (beam) or carries ganchos (flags).
Units tried: columns of orphan heads (not hollow, not small, one pentagrama) and figuras of figure 4 with no gancho. For each unit:

1. the palo is looked for in the ink (``grupos.geom.second_palo``: a column of ink at the heads' right edge going up, or at the left edge going down, at least 2.5 spaces long, never a bar line, never the palo of
   another unit, no head of another unit on the way);
2. at the free end of the palo the beam is looked for on each side (a dark run of 0.35 spaces or more flush with the palo's end, followed in the ink by ``trace_beam``) and the palos it reaches are listed (the members of
   the grupos of the scene, and the palos of the other units of this step); a trace that reaches no palo and is long (>= 1.8 spaces; >= 0.8 on the left, where a gancho never stands) is a stub that leaves toward
   the edge of the línea;
3. the units linked by their beams form one component: reaches a member of a grupo of the scene -> the units become members of it (``rule: grupo``); else two or more units -> a new grupo (``rule: new``); a lone
   unit with a stub -> a grupo of one member with the count on that side (``rule: edge``, the reader writes ``b<id>=1/0``); no beam at all -> the ganchos are counted (``det.figuras.read``) and the unit becomes a
   figura with that figure (``rule: gancho``; no gancho: it stays as it is).

The counts of every side are read in the ink (``grupos.geom.beam_runs``, the columns 0.35, 0.55, 0.75 spaces from the palo). Every change goes to ``scene["params"]["figuras_palos"]``. ``ON = False`` (or ``on=False``)
returns a deep copy of the scene; the input is never changed. ``SW`` switches each rule.

    new, info = palos.step(scene, img)          # ``run7 --step aitu_backend.ocr.granular.fix.figuras.palos:step``
"""

from __future__ import annotations

import copy

import numpy as np

from ..grupos import geom as G
from ..grupos import posthoc as P

ON = True
SW = {"grupo": True, "new": True, "edge": True, "gancho": True, "stack": False, "serve": True}
VERSION = "figuras-palos-1"
SP = 24.0
FIGURE = {1: 8, 2: 16, 3: 32, 4: 64}
MIN_LEN = G.PALO2_MIN
THICK = 0.42  # SP: the beam that leaves a palo is at least this thick (a slur or a tie of a heavy print is 0.35)
COUNT_THICK = 0.3  # SP: a beam seen by the counts
STRAIGHT = 0.15 * SP  # px: how far the traced beam may lie from its line
TOL = G.BRIDGE_TOL
STUB_LEFT = 1.5 * SP  # the trace of a beam that leaves a palo to the left (a gancho never stands there)
STUB_RIGHT = 1.8 * SP  # to the right (a gancho is shorter than this)
BAR_TOL = 0.3 * SP
FIGURA_GANCHOS = False  # count ganchos of a loose figura of figure 4 too
STACK_WHY = {"palo"}  # how a loose figura's head may be served by a member (``G.chord_target``'s reasons)
SMALL = True  # small heads (a cue-sized note) too: their palo may be shorter
MIN_SMALL = 1.8 * SP
MIN_FLAG = 1  # ganchos counted at least
FLAG_H2 = 3.0  # SP: two ganchos or more need a flag box this tall
FLAG_H = 1.4  # SP: the box of the flag is at least this tall (a small note's: FLAG_H_SMALL)
FLAG_H_SMALL = 1.0


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on=False)


# ------------------------------------------------------------------------------------------------------------------------------ the units and their palos


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _staff_sp(s: dict, pent, x: float) -> float:
    """the staff space (px) of pentagrama ``pent`` at x: a small staff (an ossia) is drawn smaller than the 24 px of the línea's own"""
    for st in s["staffs"]:
        if st["index"] == pent:
            r = np.asarray(st["lines"], float)
            if len(r) >= 2:
                ys = [np.interp(x, r[:, 0], r[:, 1 + k]) for k in range(r.shape[1] - 1)]
                return float(np.clip((ys[-1] - ys[0]) / (len(ys) - 1), 12.0, 30.0))
    return SP


def _units(s: dict) -> list:
    out = []
    for u in G.candidate_units(s):
        if u["small"] and not SMALL:
            continue
        if u["figura"] is not None:
            f = next(f for f in s["figuras"] if f["id"] == u["figura"])
            if f.get("figure") != 4 or (f.get("ganchos") or 0) != 0:
                continue
        u["sp"] = _staff_sp(s, u["pentagrama"], u["x"])
        out.append(u)
    return out


def _all_palos(s: dict) -> list:
    """(x centre, y0, y1, owner key) of every palo of the scene"""
    out = []
    for g in s["grupos"]:
        for m in g["members"]:
            p = m["palo"]
            out.append((0.5 * (p[0] + p[2]), p[1], p[3], g["id"]))
    for f in s["figuras"]:
        if f.get("palo"):
            p = f["palo"]
            out.append((0.5 * (p[0] + p[2]), p[1], p[3], f["id"]))
    for a in s["adornos"]:
        for m in a.get("members", []):
            if m.get("palo"):
                p = m["palo"]
                out.append((0.5 * (p[0] + p[2]), p[1], p[3], a["id"]))
    return out


def _palo_of(s: dict, img, u: dict, hbi: dict, palos: list):
    """-> {"x", "y0", "ye", "up"} of the palo of unit ``u`` in the ink, or None"""
    hs = [hbi[i] for i in u["heads"]]
    best = None
    for down in (False, True):
        small = all(h.get("small") for h in hs)
        sp = u["sp"]
        r = _second_palo(img, hs, down, (MIN_SMALL if small else MIN_LEN) * sp / SP)
        if r is None:
            continue
        x, y0, ye = r
        if any(abs(x - b["x"]) <= BAR_TOL * sp / SP for b in s["bars"]):
            continue
        lo, hi = min(y0, ye), max(y0, ye)
        own = u["figura"]
        up = not down
        srv = _served_by(s, x, lo, hi, up)
        if srv is not None and u["figura"] is not None:
            f = next(f for f in s["figuras"] if f["id"] == u["figura"])
            if f.get("up") is not None and bool(f["up"]) != up:
                srv = None  # the figura's own palo goes the other way: another voice
        if srv is None and any(k != own and abs(px - x) <= 5 and min(hi, b) - max(lo, a) >= 0.4 * (hi - lo) for px, a, b, k in palos):
            continue  # the stem of another unit
        if srv is None and not G.path_free(s, u, float(x), up, float(ye)):
            continue
        if best is None or abs(ye - y0) > abs(best["ye"] - best["y0"]):
            best = {"x": float(x), "y0": float(y0), "ye": float(ye), "up": up, "served": srv, "sp": sp}
    return best


def _second_palo(img, hs: list, down: bool, min_len: float):
    """``grupos.geom.second_palo`` with the shortest palo a parameter: -> (x, y start, y end) of the best 3 px column at the heads' edge whose ink holds on >= 70 % of the rows for at least ``min_len``"""
    xs = [h["box"][0] for h in hs] if down else [h["box"][2] for h in hs]
    edge = min(xs) if down else max(xs)
    y0 = int(round(max(_c(h["box"])[1] for h in hs) if down else min(_c(h["box"])[1] for h in hs)))
    H = img.shape[0]
    best = None
    for dx in range(-4, 5):
        x = int(round(edge)) + dx
        col = G._col2(img, x, y0, min(H - 1, y0 + int(G.MAX_PALO2)) if down else max(0, y0 - int(G.MAX_PALO2)))
        idx = np.flatnonzero(col)
        if len(idx) == 0 or idx[0] > G.PALO2_GAP:
            continue
        brk = np.flatnonzero(np.diff(idx) > G.PALO2_GAP)
        last = int(idx[brk[0]]) if len(brk) else int(idx[-1])
        n_dark = int((idx <= last).sum())
        if last < min_len or n_dark / (last + 1) < G.PALO2_INK:
            continue
        if best is None or last > best[0]:
            best = (last, x)
    if best is None:
        return None
    last, x = best
    return x, y0, (y0 + last if down else y0 - last)


def _served_by(s: dict, x: float, lo: float, hi: float, up: bool):
    """(grupo, member index) whose palo is the same stem as the ink palo x, lo..hi: the same direction, within 5 px in x, the y ranges overlapping (the unit's heads stand on the far end of that palo) -> or None"""
    best = None
    for g in s["grupos"]:
        for k, m in enumerate(g["members"]):
            if bool(m["up"]) != up or abs(G.palo_x(m) - x) > 5:
                continue
            a, b = m["palo"][1], m["palo"][3]
            ov = min(hi, b) - max(lo, a)
            if ov > 0.5 * SP and (best is None or ov > best[0]):
                best = (ov, g, k)
    return None if best is None else (best[1], best[2])


def _chord_heads(s: dict, u: dict, p: dict, hbi: dict, units: list) -> None:
    """the orphans that sit on the palo's other side (a second: the displaced head of a chord) belong to the unit"""
    cys = [_c(hbi[i]["box"])[1] for i in u["heads"]]
    lo, hi = min(p["y0"], p["ye"], *cys), max(p["y0"], p["ye"], *cys)
    mine = set(u["heads"])
    taken = {i for o in units if o is not u and (o["figura"] is not None or o.get("done")) for i in o["heads"]}  # (the orphan units may give their heads)
    for h in s["heads"]:
        if h["id"] in mine or h["id"] in taken or h["owner"] != "orphan" or h.get("small") or h.get("hollow"):
            continue
        b = h["box"]
        cy = _c(b)[1]
        sp = p["sp"]
        if lo - 0.3 * sp <= cy <= hi + 0.3 * sp and (abs(b[0] - p["x"]) <= 6 * sp / SP or abs(b[2] - p["x"]) <= 6 * sp / SP) and abs(_c(b)[0] - p["x"]) <= 1.2 * sp:
            u["heads"].append(h["id"])
            for o in units:
                if o is not u and h["id"] in o["heads"]:
                    o["heads"].remove(h["id"])
                    if not o["heads"]:
                        o["done"] = True
    u["heads"] = sorted(u["heads"], key=lambda i: _c(hbi[i]["box"])[1])


# ------------------------------------------------------------------------------------------------------------------------------ the beam at a palo's end


def _side(img, p: dict, step: int, s: dict | None = None):
    """the beam that leaves the free end of palo ``p`` to ``step`` (+1 right, -1 left): {"pts", "extent"} or None. A dark run of THICK or more in the column 10 px beside the palo whose outer edge is flush with the palo's end"""
    x, ye, up, sp = p["x"], p["ye"], p["up"], p["sp"]
    xs = x + 10 * step * sp / SP
    if not (0 <= xs < img.shape[1]):
        return None
    a, b = (int(ye - 0.4 * sp), int(ye + 1.2 * sp)) if up else (int(ye - 1.2 * sp), int(ye + 0.4 * sp))
    col = G._col2(img, int(round(xs)), a, b)
    runs, st = [], None
    for i, v in enumerate(list(col) + [False]):
        if v and st is None:
            st = i
        elif not v and st is not None:
            if i - st >= THICK * sp:
                runs.append((a + st, a + i - 1))
            st = None
    if not runs:
        return None
    t, bt = runs[0] if up else runs[-1]  # the outermost run
    if (up and t > ye + 0.35 * sp) or (not up and bt < ye - 0.35 * sp):
        return None
    yc = 0.5 * (t + bt)
    pts = G.trace_beam(img, xs, yc, step, sp)
    pts = _straight(pts, sp)
    if s is not None and len(pts) >= 6 and np.mean([_on_staff(s, q[0], q[1], 0.15 * sp) for q in pts]) >= 0.8:
        return None  # a staff line (a print with thick ones): not a beam
    return {"pts": pts, "extent": abs(pts[-1][0] - x)}


def _on_staff(s: dict, x: float, y: float, tol: float = 0.15 * SP) -> bool:
    """does (x, y) lie on a line of a pentagrama (within ``tol``)?"""
    for st in s["staffs"]:
        r = np.asarray(st["lines"], float)
        if len(r) < 2 or not (r[0, 0] <= x <= r[-1, 0]):
            continue
        if any(abs(np.interp(x, r[:, 0], r[:, 1 + k]) - y) <= tol for k in range(r.shape[1] - 1)):
            return True
    return False


def _straight(pts: list, sp: float = SP) -> list:
    """the part of the trace that is a straight line (a beam): the longest prefix whose points all lie within STRAIGHT of their own least-squares line (a tie or a slur curves away, a palo is crossed)"""
    n = len(pts)
    if n < 6:
        return pts
    xs, ys = np.array([q[0] for q in pts]), np.array([q[1] for q in pts])
    i = 5
    while i < n:
        a, b = np.polyfit(xs[: i + 1], ys[: i + 1], 1)
        if np.abs(a * xs[: i + 1] + b - ys[: i + 1]).max() > STRAIGHT * sp / SP:
            return pts[:i]
        i += 1 if i < 40 else 3
    return pts


def _count(img, x: float, ye: float, up: bool, step: int, slope: float, room: float | None, sp: float = SP) -> int:
    """beams the ink shows beside the palo on ``step``'s side: the most common count of the columns 0.35, 0.55, 0.75 spaces off (limited to 0.45 of the way to the neighbour)"""
    cols = []
    for d in (0.35, 0.55, 0.75):
        if room is not None and d * sp > 0.45 * room:
            continue
        xc = x + step * d * sp
        cols.append(len(G.beam_runs(img, xc, ye + slope * step * d * sp, up, sp, COUNT_THICK)))
    if not cols:
        return 0
    v, n = np.unique(cols, return_counts=True)
    top = v[n == n.max()]
    return int(top.min())


# ------------------------------------------------------------------------------------------------------------------------------ the changes


def _outer(p: dict, slope: float, x: float) -> float:
    return p["ye"] + slope * (x - p["x"])


def _member(u: dict, p: dict, hbi: dict, left: int, right: int, inferred: str, score: float) -> dict:
    ys = [_c(hbi[i]["box"])[1] for i in u["heads"]]
    if p["up"]:
        palo, tip = [p["x"] - 2, p["ye"], p["x"] + 2, max(ys)], [p["x"], p["ye"]]
    else:
        palo, tip = [p["x"] - 2, min(ys), p["x"] + 2, p["ye"]], [p["x"], p["ye"]]
    return {"palo": [round(v, 1) for v in palo], "up": p["up"], "tip": [round(v, 1) for v in tip], "heads": list(u["heads"]), "left": left, "right": right,
            "figure": FIGURE.get(max(left, right), 64), "score": round(score, 3), "inferred": inferred}


def _drop_figura(s: dict, u: dict) -> None:
    if u["figura"] is not None:
        s["figuras"] = [f for f in s["figuras"] if f["id"] != u["figura"]]


def _polys(img, g: dict, xa: float, xb: float, xc: float, outer_c: float, slope: float, up: bool, n_levels: int | None = None, thick=COUNT_THICK, sp: float = SP) -> int:
    """the beam levels seen in the column xc (outer y ``outer_c``, along ``slope``) as polys over xa..xb; -> how many"""
    runs = G.beam_runs(img, xc, outer_c, up, sp, thick)
    if n_levels is not None:
        runs = runs[:n_levels]
    for k, (top, bot) in enumerate(runs):
        f = lambda x: slope * (x - xc)  # noqa: E731
        g["polys"].append({"level": k + 1, "stub": False, "points": [[round(xa, 1), round(top + f(xa), 1)], [round(xb, 1), round(top + f(xb), 1)], [round(xb, 1), round(bot + f(xb), 1)], [round(xa, 1), round(bot + f(xa), 1)]]})
    return len(runs)


def _stub_polys(img, g: dict, p: dict, step: int, slope: float, n: int) -> None:
    sp = p["sp"]
    xa, xb = (p["x"], p["x"] + step * sp) if step > 0 else (p["x"] + step * sp, p["x"])
    xc = p["x"] + step * 0.5 * sp
    runs = G.beam_runs(img, xc, _outer(p, slope, xc), p["up"], sp, COUNT_THICK)[:n]
    for k, (top, bot) in enumerate(runs):
        f = lambda x: slope * (x - xc)  # noqa: E731
        g["polys"].append({"level": k + 1, "stub": True, "points": [[round(xa, 1), round(top + f(xa), 1)], [round(xb, 1), round(top + f(xb), 1)], [round(xb, 1), round(bot + f(xb), 1)], [round(xa, 1), round(bot + f(xa), 1)]]})


def _grow_polys(g: dict, k0: int) -> None:
    for poly in g["polys"][k0:]:
        P._grow(g, [min(q[0] for q in poly["points"]), min(q[1] for q in poly["points"]), max(q[0] for q in poly["points"]), max(q[1] for q in poly["points"])])


def _slope_of(pts: list) -> float:
    if len(pts) < 3:
        return 0.0
    xs, ys = np.array([q[0] for q in pts]), np.array([q[1] for q in pts])
    if abs(xs[-1] - xs[0]) < 1:
        return 0.0
    return float(np.polyfit(xs, ys, 1)[0])


# ------------------------------------------------------------------------------------------------------------------------------ the pass


def apply(scene: dict, img=None, on: bool | None = None, debug: bool = False):
    """-> (the scene with the palos fix applied, info {"changes": counts by rule}); the input is never changed. ``debug``: info["units"] lists what the step saw of every unit (palo, beams, who they reach)"""
    s = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return s, {}
    changes: list = []
    hbi = G.heads_by_id(s)
    palos = _all_palos(s)
    units = _units(s)
    infos = []
    if SW["stack"]:
        for u in units:
            if u["figura"] is not None:
                _stack(s, u, img, hbi, changes)
    units = [u for u in units if not u.get("done")]
    for u in units:
        if u.get("done"):
            continue
        p = _palo_of(s, img, u, hbi, palos)
        if p is None:
            continue
        if p["served"] is not None and SW["serve"]:
            g, k = p["served"]
            _add_heads(s, hbi, g, k, u, "serve", changes)
            u["done"] = True
            continue
        u["p"] = p
        _chord_heads(s, u, p, hbi, units)
        infos.append(u)
    if not infos:
        return s, _finish(s, changes, units, debug)
    W = img.shape[1]
    # beams and who they reach
    members = [(g, k, m) for g in s["grupos"] for k, m in enumerate(g["members"])]
    for u in infos:
        p = u["p"]
        u["sides"] = {}
        for step_ in (-1, 1):
            b = _side(img, p, step_, s)
            if b is None:
                continue
            hit = _reach(s, img, u, b, step_, infos, members, hbi)
            b["hit"] = hit
            u["sides"][step_] = b
    # components: units linked by their beams
    idx = {id(u): i for i, u in enumerate(infos)}
    par = list(range(len(infos)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    for u in infos:
        for b in u["sides"].values():
            h = b["hit"]
            if h and h["kind"] == "unit" and h["u"]["p"]["up"] == u["p"]["up"]:
                par[find(idx[id(u)])] = find(idx[id(h["u"])])
    comps: dict = {}
    for u in infos:
        comps.setdefault(find(idx[id(u)]), []).append(u)
    ic = None
    for comp in comps.values():
        comp.sort(key=lambda u: u["p"]["x"])
        tgt = [b["hit"] for u in comp for b in u["sides"].values() if b["hit"] and b["hit"]["kind"] == "member"]
        if tgt and SW["grupo"]:
            g2 = max({t["g"]["id"]: t["g"] for t in tgt}.values(), key=lambda g: sum(t["g"] is g for t in tgt))
            _into_grupo(s, img, comp, g2, hbi, changes)
        elif len(comp) >= 2 and SW["new"]:
            _new_grupo(s, img, comp, hbi, changes)
        elif len(comp) == 1 and SW["edge"] and _edge(s, img, comp[0], hbi, changes, W):
            pass
        elif len(comp) == 1 and SW["gancho"] and _no_beam(comp[0]):
            if ic is None:
                from ...det.figuras.ink import Ink
                from ...scene.ledger_posthoc import staffs_of

                ic = Ink(img, staffs_of(s, W))
            _gancho(s, ic, comp[0], hbi, changes)
    return s, _finish(s, changes, units, debug)


def _add_heads(s: dict, hbi: dict, g: dict, k: int, u: dict, why: str, changes: list) -> None:
    """the heads of unit ``u`` are heads of member ``k`` of grupo ``g`` (a chord: one stem)"""
    m = g["members"][k]
    ids = list(u["heads"])
    m["heads"] = sorted(m["heads"] + ids, key=lambda i: _c(hbi[i]["box"])[1])
    ys = [_c(hbi[i]["box"])[1] for i in ids]
    pl = m["palo"]
    m["palo"] = [pl[0], min(pl[1], min(ys)), pl[2], max(pl[3], max(ys))]
    m["inferred_heads"] = list(m.get("inferred_heads", [])) + ids
    P._own(s, hbi, ids, g)
    _drop_figura(s, u)
    P._grow(g, m["palo"])
    for i in ids:
        P._grow(g, hbi[i]["box"])
    for nu in s["numeros"]:
        if nu.get("grupo") == g["id"] and k in nu.get("members", []):
            nu["heads"] = list(nu["heads"]) + ids
    P._refresh(s, g, hbi)
    u["done"] = True
    changes.append({"rule": why, "grupo": g["id"], "member": k, "heads": ids, "from": _from(u)})


def _stack(s: dict, u: dict, img, hbi: dict, changes: list) -> None:
    """a loose figura whose heads are all served by one member of a grupo (stacked on its heads, on its palo: Rule 6 of 3B.4.4, that the chord pass only applies to orphans)"""
    ts = set()
    for i in u["heads"]:
        t = G.chord_target(s, hbi[i], img, hbi)
        if t is None or t[2] not in STACK_WHY:
            return
        ts.add((t[0]["id"], t[1]))
    if len(ts) != 1:
        return
    gid, k = next(iter(ts))
    g = next(g for g in s["grupos"] if g["id"] == gid)
    _add_heads(s, hbi, g, k, u, "stack", changes)


def _finish(s: dict, changes: list, units: list, debug: bool) -> dict:
    """log the changes in the scene's params; -> the info"""
    if changes:
        s["params"] = dict(s.get("params") or {}, figuras_palos={"version": VERSION, "changes": changes})
    out: dict = {}
    for c in changes:
        out[c["rule"]] = out.get(c["rule"], 0) + len(c["heads"])  # heads moved by rule
    return {"changes": out, **({"units": [_brief(u) for u in units]} if debug else {})}


def _brief(u: dict) -> dict:
    """what the step saw of a unit (for the traces)"""
    p = u.get("p")
    return {"heads": list(u["heads"]), "palo": None if p is None else {k: (round(v, 1) if isinstance(v, float) else v) for k, v in p.items()},
            "sides": {k: {"extent": round(b["extent"], 1), "hit": None if b["hit"] is None else (b["hit"]["kind"], (b["hit"]["g"]["id"] if b["hit"]["kind"] == "member" else b["hit"]["u"]["heads"]))} for k, b in u.get("sides", {}).items()}}


def _reach(s, img, u, b, step_, infos, members, hbi):
    """the first palo the beam trace ``b`` of unit ``u`` reaches on ``step_``: {"kind": "member", "g", "k", "m"} | {"kind": "unit", "u"} | None"""
    p, pts = u["p"], b["pts"]
    if len(pts) < 3:
        return None
    cands = []
    for g, k, m in members:
        cands.append((G.palo_x(m), m["palo"][1], m["palo"][3], {"kind": "member", "g": g, "k": k, "m": m}))
    for o in infos:
        if o is not u:
            ye = o["p"]["ye"]  # the beam lies at the palo's free end, inward by its thickness
            cands.append((o["p"]["x"], ye if o["p"]["up"] else ye - 0.7 * o["p"]["sp"], ye + 0.7 * o["p"]["sp"] if o["p"]["up"] else ye, {"kind": "unit", "u": o}))
    mine = set(u["heads"])
    for xN, a, z, t in sorted(cands, key=lambda c: abs(c[0] - p["x"])):
        if (xN - p["x"]) * step_ <= 6 or (xN - pts[-1][0]) * step_ > 4:
            continue
        yb = G._y_on(pts, xN)
        if not (a - TOL * p["sp"] / SP <= yb <= z + TOL * p["sp"] / SP):
            continue
        # no head of another unit in the beam's band between the two palos
        band0, band1 = min(q[1] for q in pts) - 0.5 * p["sp"], max(q[1] for q in pts) + 0.5 * p["sp"]
        xa, xz = min(p["x"], xN), max(p["x"], xN)
        nset = set(t["m"]["heads"]) if t["kind"] == "member" else set(t["u"]["heads"])
        if any(h["id"] not in mine and h["id"] not in nset and xa + 6 < _c(h["box"])[0] < xz - 6 and h["box"][1] < band1 and h["box"][3] > band0 for h in s["heads"]):
            continue
        return t
    return None


def _edge(s, img, u, hbi, changes, W) -> bool:
    p = u["p"]
    best = None
    for step_, b in u["sides"].items():
        need = (STUB_LEFT if step_ < 0 else STUB_RIGHT) * p["sp"] / SP
        if b["hit"] is None and b["extent"] >= need and (_last_of_line(s, u, step_, hbi) or _ends_on_palo(img, b, p)):
            if best is None or b["extent"] > best[1]["extent"]:
                best = (step_, b)
    if best is None:
        return False
    step_, b = best
    slope = _slope_of(b["pts"])
    n = _count(img, p["x"], p["ye"], p["up"], step_, slope, None, p["sp"])
    if n < 1:
        return False
    left, right = (n, 0) if step_ < 0 else (0, n)
    score = _mean_score(hbi, u["heads"])
    m = _member(u, p, hbi, left, right, "figuras-palos:edge", score)
    g = {"id": _new_id(s, "g"), "box": [0, 0, 0, 0], "score": round(score, 3), "pentagramas": [], "members": [m], "polys": []}
    g["box"] = list(m["palo"])
    P._grow(g, m["palo"])
    for i in u["heads"]:
        P._grow(g, hbi[i]["box"])
    k0 = len(g["polys"])
    _stub_polys(img, g, p, step_, slope, n)
    _grow_polys(g, k0)
    s["grupos"].append(g)
    P._own(s, hbi, u["heads"], g)
    _drop_figura(s, u)
    P._refresh(s, g, hbi)
    changes.append({"rule": "edge", "grupo": g["id"], "heads": list(u["heads"]), "from": _from(u), "side": "left" if step_ < 0 else "right", "beams": n, "end_x": round(b["pts"][-1][0], 1), "staff_x": [min(st["x0"] for st in s["staffs"]), max(st["x1"] for st in s["staffs"])], "width": W})
    return True


def _ends_on_palo(img, b: dict, p: dict) -> bool:
    """the traced beam ends on a palo of the ink (a stem that hangs from it, 2.5 spaces at least, 85 % ink) that no unit of this step owns: the beam goes on to a chord whose stem the scene does not have (the other end of the grupo)"""
    sp, up = p["sp"], p["up"]
    xe, ye = b["pts"][-1]
    y0, y1 = (int(ye + 0.6 * sp), int(ye + 2.5 * sp)) if up else (int(ye - 2.5 * sp), int(ye - 0.6 * sp))
    for dx in range(-6, 7):
        col = G._col2(img, int(round(xe)) + dx, y0, y1)
        if len(col) and col.mean() >= 0.85:
            return True
    return False


def _no_beam(u) -> bool:
    """no beam leaves the palo: no trace reaches a palo or is long enough to be one"""
    return all(b["hit"] is None and b["extent"] < (STUB_LEFT if st_ < 0 else STUB_RIGHT) * u["p"]["sp"] / SP for st_, b in u["sides"].items())


def _last_of_line(s, u, step_, hbi) -> bool:
    """a beam that leaves toward the edge of the línea comes from (or goes to) a note of the next línea: no head of the same pentagrama lies on that side of the unit"""
    mine = set(u["heads"])
    x = u["p"]["x"]
    return not any(h["id"] not in mine and h["pentagrama"] == u["pentagrama"] and (_c(h["box"])[0] - x) * step_ > 0.5 * SP for h in s["heads"])


def _from(u) -> str:
    return f"figura {u['figura']}" if u["figura"] else "orphan"


def _new_id(s: dict, pre: str) -> str:
    ids = {x["id"] for k in ("grupos", "figuras", "adornos") for x in s[k]}
    n = 0
    while f"{pre}{n}" in ids:
        n += 1
    return f"{pre}{n}"


def _mean_score(hbi, heads) -> float:
    """the mean score of the heads that have one (a head added by a rule has none)"""
    known = [hbi[i]["score"] for i in heads if hbi[i].get("score") is not None]
    return float(np.mean(known)) if known else 0.5


def _gap_slope(comp, i):
    a, b = comp[i]["p"], comp[i + 1]["p"]
    return (b["ye"] - a["ye"]) / (b["x"] - a["x"])


def _new_grupo(s, img, comp, hbi, changes) -> None:
    ps = [u["p"] for u in comp]
    up = ps[0]["up"]
    if any(p["up"] != up for p in ps):
        return
    n = len(comp)
    score = _mean_score(hbi, [i for u in comp for i in u["heads"]])
    slopes = [_gap_slope(comp, i) for i in range(n - 1)]
    counts = []
    for i, u in enumerate(comp):
        p = u["p"]
        l = _count(img, p["x"], p["ye"], up, -1, slopes[i - 1], abs(p["x"] - ps[i - 1]["x"]), p["sp"]) if i > 0 else 0
        r = _count(img, p["x"], p["ye"], up, 1, slopes[i], abs(ps[i + 1]["x"] - p["x"]), p["sp"]) if i < n - 1 else 0
        counts.append((l, r))
    if any(max(l, r) < 1 for l, r in counts):
        return
    ms = [_member(u, u["p"], hbi, l, r, "figuras-palos:new", score) for u, (l, r) in zip(comp, counts)]
    g = {"id": _new_id(s, "g"), "box": list(ms[0]["palo"]), "score": round(score, 3), "pentagramas": [], "members": ms, "polys": []}
    for m in ms:
        P._grow(g, m["palo"])
    for u in comp:
        for i in u["heads"]:
            P._grow(g, hbi[i]["box"])
    for i in range(n - 1):
        a, b = ps[i], ps[i + 1]
        xm = 0.5 * (a["x"] + b["x"])
        k0 = len(g["polys"])
        _polys(img, g, a["x"] - 2, b["x"] + 2, xm, a["ye"] + slopes[i] * (xm - a["x"]), slopes[i], up, sp=a["sp"])
        _grow_polys(g, k0)
    s["grupos"].append(g)
    for u in comp:
        P._own(s, hbi, u["heads"], g)
        _drop_figura(s, u)
    P._refresh(s, g, hbi)
    changes.append({"rule": "new", "grupo": g["id"], "heads": [i for u in comp for i in u["heads"]], "from": "+".join(_from(u) for u in comp), "members": n, "counts": counts})


def _into_grupo(s, img, comp, g2, hbi, changes) -> None:
    """every unit of the component becomes a member of grupo ``g2`` (at its x), counts from the ink"""
    ms2 = sorted(g2["members"], key=G.palo_x)
    for u in comp:
        p = u["p"]
        px = p["x"]
        # neighbours among the members now (existing and new)
        L = max((m for m in g2["members"] if G.palo_x(m) < px - 4), key=G.palo_x, default=None)
        R = min((m for m in g2["members"] if G.palo_x(m) > px + 4), key=G.palo_x, default=None)
        slope = None
        for b in u["sides"].values():
            if b["hit"]:
                slope = _slope_of(b["pts"])
        if slope is None:
            slope = 0.0
        # a beam of the grupo at x: the slope of the grupo there
        cover = G.beam_at(g2, px)
        rl = abs(px - G.palo_x(L)) if L is not None else None
        rr = abs(G.palo_x(R) - px) if R is not None else None
        left = _count(img, px, p["ye"], p["up"], -1, slope, rl, p["sp"]) if L is not None or -1 in u["sides"] else 0
        right = _count(img, px, p["ye"], p["up"], 1, slope, rr, p["sp"]) if R is not None or 1 in u["sides"] else 0
        if max(left, right) < 1:
            continue
        score = _mean_score(hbi, u["heads"])
        m = _member(u, p, hbi, left, right, "figuras-palos:grupo", score)
        idx = next((j for j, q in enumerate(g2["members"]) if G.palo_x(q) > px), len(g2["members"]))
        k0 = len(g2["polys"])
        if cover is None:  # the beam piece between the new palo and the member it reaches
            for st_, b in u["sides"].items():
                h = b["hit"]
                if h and h["kind"] == "member":
                    xN = G.palo_x(h["m"])
                    xa, xb = (px - 2, xN + 2) if st_ > 0 else (xN - 2, px + 2)
                    xm = 0.5 * (px + xN)
                    sl = _slope_of(b["pts"])
                    _polys(img, g2, xa, xb, xm, p["ye"] + sl * (xm - px), sl, p["up"], sp=p["sp"])
                    N = h["m"]
                    n_mid = len(G.beam_runs(img, xm, p["ye"] + sl * (xm - px), p["up"], p["sp"], COUNT_THICK))
                    if st_ > 0:
                        N["left"] = max(N.get("left", 0), n_mid)
                    else:
                        N["right"] = max(N.get("right", 0), n_mid)
                    N["figure"] = FIGURE.get(max(N.get("left", 0), N.get("right", 0)), N["figure"])
        g2["members"].insert(idx, m)
        _grow_polys(g2, k0)
        P._grow(g2, m["palo"])
        for i in u["heads"]:
            P._grow(g2, hbi[i]["box"])
        P._own(s, hbi, u["heads"], g2)
        _drop_figura(s, u)
        P._refresh(s, g2, hbi)
        for nu in s["numeros"]:
            if nu.get("grupo") != g2["id"]:
                continue
            ms = [i + 1 if i >= idx else i for i in nu.get("members", [])]
            br = nu.get("bracket")
            if br and br[0] - 0.5 * SP <= px <= br[2] + 0.5 * SP and any(i in ms for i in (idx - 1, idx + 1)):
                ms.append(idx)
                nu["heads"] = list(nu["heads"]) + list(u["heads"])
            nu["members"] = sorted(set(ms))
        changes.append({"rule": "grupo", "grupo": g2["id"], "member": idx, "heads": list(u["heads"]), "from": _from(u), "counts": [left, right]})


def _window_free(s: dict, p: dict, hb: list, u: dict) -> bool:
    """no sign (alteración, silencio, número) and no head of another unit in the window where the ganchos are counted: 1.5 spaces to the right of the palo, from its free end 4.4 spaces toward the heads"""
    sp = p["sp"]
    x0, x1 = p["x"], p["x"] + 1.5 * sp
    y0, y1 = (p["ye"] - 0.3 * sp, p["ye"] + 4.4 * sp) if p["up"] else (p["ye"] - 4.4 * sp, p["ye"] + 0.3 * sp)
    mine = set(u["heads"])
    boxes = [a["box"] for a in s.get("alteraciones") or []] + [r["box"] for r in s.get("silencios") or []] + [n["box"] for n in s.get("numeros") or []] + [h["box"] for h in s["heads"] if h["id"] not in mine]
    return not any(b[0] < x1 and b[2] > x0 + 2 and b[1] < y1 and b[3] > y0 for b in boxes)


def _gancho(s, ic, u, hbi, changes) -> None:
    from ...det.figuras.read import RuleReader, stroke_count

    if u["figura"] is not None and not FIGURA_GANCHOS:
        return  # the figuras detector read its ganchos (0) with a trained reader: left alone
    p = u["p"]
    ys = [_c(hbi[i]["box"])[1] for i in u["heads"]]
    palo = [p["x"] - 2, p["ye"], p["x"] + 2, max(ys)] if p["up"] else [p["x"] - 2, min(ys), p["x"] + 2, p["ye"]]
    hb = [hbi[i]["box"] for i in u["heads"]]
    n, cols = stroke_count(ic, palo, p["up"], hb)
    if n < MIN_FLAG or sum(c == n for c in cols) < 3:
        return
    n_box, fb, _ = RuleReader().ganchos(ic, palo, p["up"], hb)
    if fb is None or fb[3] - fb[1] < (FLAG_H_SMALL if u["small"] else FLAG_H) * p["sp"]:
        return
    n = min(n, n_box)  # the strokes of the columns (a curl is crossed twice) and the flag's box (a staff line widens it): the smaller
    if n >= 2 and fb[3] - fb[1] < FLAG_H2 * p["sp"]:
        n = 1  # (a tie across the tip of the stem makes a second stroke)
    if not _window_free(s, p, hb, u):
        return
    figure = FIGURE.get(n, 64)
    palo = [round(v, 1) for v in palo]
    if u["figura"] is not None:
        f = next(f for f in s["figuras"] if f["id"] == u["figura"])
        f.update({"ganchos": n, "gancho": [round(v, 1) for v in fb], "figure": figure, "up": p["up"]})
        if not f.get("palo"):
            f["palo"] = palo
        fid = f["id"]
    else:
        fid = _new_id(s, "f")
        hs = [hbi[i] for i in u["heads"]]
        box = [min(h["box"][0] for h in hs), min(palo[1], min(h["box"][1] for h in hs)), max(palo[2], max(fb[2], max(h["box"][2] for h in hs))), max(palo[3], max(h["box"][3] for h in hs))]
        s["figuras"].append({"id": fid, "box": [round(v, 1) for v in box], "heads": list(u["heads"]), "palo": palo, "up": p["up"], "ganchos": n, "gancho": [round(v, 1) for v in fb], "figure": figure,
                             "subgrupo": None, "palo_broken": False, "same_note": False, "pentagrama": u["pentagrama"], "score": round(float(np.mean([h["score"] for h in hs])), 3),
                             "inferred": "figuras-palos"})
        for i in u["heads"]:
            hbi[i]["owner"], hbi[i]["of"], hbi[i]["why"] = "figura", fid, None
        s["orphans"] = [i for i in s["orphans"] if i not in set(u["heads"])]
    changes.append({"rule": "gancho", "figura": fid, "heads": list(u["heads"]), "from": _from(u), "ganchos": n})
