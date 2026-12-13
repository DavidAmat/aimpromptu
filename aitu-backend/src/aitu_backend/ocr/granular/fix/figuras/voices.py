# Copied from aitu-backend/ocr/lab/granular/fix/figuras/voices.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.12 a second voice taken into a chord: a post hoc step ``scene JSON in -> scene JSON out`` (family "figuras").

A palo (stem) up runs along the RIGHT side of its heads, from the highest one down to the middle of the lowest; a palo down along the LEFT side, from the lowest up to the middle of the highest. A head on the wrong side of
the palo is only the other head of a second: a step apart from a head on the normal side (palo up: the head on its right is the HIGHER one, palo down: the head on its left is the LOWER one). All the heads of one palo have one
figure (hollow and filled heads never share a beamed or flagged one).

The detectors put into a chord (a member of a grupo, a figura) a head that has a palo of its own: the head of a second voice (a negra or a blanca whose palo goes the other way, collinear with the chord's palo, or a hollow
head under a beamed palo); the reader then writes it with the chord's figure. Units tried: members of grupos and figuras with a palo and two heads or more; a head held by two units (a chord shared by two grupos) is never touched.
Rules (switch ``SW``), each looks for the head's own palo in the ink (the other direction, 3 px column at the head's edge, 70 % ink, at least ``MIN_SEEN`` head heights, going on past every head of the unit; the head is the last one
of the unit in that direction and no head of another chord lies on the palo's way):

- ``side``: a head on the palo's wrong side that is no second (no head on the normal side one step lower for a palo up, one step higher for a palo down) and whose own palo is at least ``MIN_OWN`` head heights long.
- ``edge``: a head on the normal side whose own palo stands at its other edge: it counts when a beam or ganchos stand at the palo's end (``MIN_OWN_END`` head heights) or when the palo is long (``MIN_OWN_EDGE``: a hairline of a
  sign or a tie is shorter). Another chord's head on the way is no change.
- ``hollow``: a hollow head in a unit of filled heads with a beam or ganchos leaves it (a blanca of another voice); it is a figura of 2 with the palo of the unit's direction at its own side.

A head that leaves is a figura of its own (hollow: figure 2; filled: 4 or, with ``SW["gancho"]``, its ganchos counted in the ink at the free end of its palo; ``rule: figura``), or a head of the chord whose palo it is (the same
direction, at the same x: ``rule: join``). The heads that leave by one palo form one figura. Dots, signs and numbers stay attached to the head (they refer to its id). Every change goes to
``scene["params"]["figuras_voices"]``. ``ON = False`` (or ``on=False``) returns a deep copy of the scene; the input is never changed.

    new, info = voices.step(scene, img)          # ``run7 --step aitu_backend.ocr.granular.fix.figuras.voices:step``
"""

from __future__ import annotations

import copy

import numpy as np

from ..grupos import geom as G
from ..grupos import posthoc as P

ON = True
SW = {"side": True, "edge": True, "hollow": True, "gancho": True}
VERSION = "figuras-voices-1"
SP = 24.0
TOL_X = 0.4  # head widths: a head's edge on the palo within this
STEP_MIN, STEP_MAX = 0.3, 0.8  # head heights: the distance of a second's two heads
BEYOND = 1.6  # head heights: the own palo goes past every head of the unit by this
MIN_SEEN = 2.0  # head heights: the shortest column of ink taken for a palo
MIN_OWN = 2.0  # head heights: the own palo of a head on the wrong side
MIN_OWN_END = 2.0  # (a palo at the head's other edge with a beam or ganchos at its end)
MIN_OWN_EDGE = 2.8  # (a palo at the head's other edge with nothing at its end)
BAR_TOL = 0.3 * SP
EDGE_JOIN = False  # a head at the normal side whose own palo is another chord's palo joins that chord (off: the head stays)
EVIDENCE_DOT = True  # a dotted head counts as evidence of a palo of its own (a long note of another voice)
BEAM_THICK = 0.35
FIGURE = {1: 8, 2: 16, 3: 32, 4: 64}
HOLLOW_FILL = 0.25
HOLLOW_STEM = 3.5 * SP  # the palo given to a hollow head that leaves a beamed chord


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on=False)


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _hh(c: dict) -> float:
    return c["box"][3] - c["box"][1]


# ------------------------------------------------------------------------------------------------------------------------------ the units


def _uid(u: dict):
    return (u["kind"], u["m"]["id"] if u["kind"] == "figura" else u["g"]["id"], u["k"])


def _units(s: dict, min_heads: int = 2) -> list:
    """[{"kind": "grupo"|"figura", "g", "k", "m": member | figura, "up", "px", "heads": ids}] of the units with a palo and ``min_heads`` heads or more"""
    out = []
    for g in s["grupos"]:
        for k, m in enumerate(g["members"]):
            if len(m["heads"]) >= min_heads and m.get("palo") and m.get("up") is not None:
                out.append({"kind": "grupo", "g": g, "k": k, "m": m, "up": bool(m["up"]), "px": G.palo_x(m), "heads": list(m["heads"])})
    for f in s["figuras"]:
        if len(f["heads"]) >= min_heads and f.get("palo") and f.get("up") is not None:
            p = f["palo"]
            out.append({"kind": "figura", "g": None, "k": 0, "m": f, "up": bool(f["up"]), "px": 0.5 * (p[0] + p[2]), "heads": list(f["heads"])})
    return out


def _sides(u: dict, hbi: dict) -> dict:
    """head id -> "normal" | "other" | None: on which side of the palo the head stands (its edge on the palo's x within TOL_X head widths)"""
    out = {}
    for i in u["heads"]:
        b = hbi[i]["box"]
        tol = TOL_X * (b[2] - b[0])
        e_n, e_o = (b[2], b[0]) if u["up"] else (b[0], b[2])  # the edge that touches the palo on the normal side / on the other
        a, o = abs(e_n - u["px"]) <= tol, abs(e_o - u["px"]) <= tol
        out[i] = "normal" if a and not o else "other" if o and not a else None
    return out


def _is_second(u: dict, c: dict, hbi: dict, sides: dict) -> bool:
    """is head ``c`` (on the other side) the other head of a second: a head on the normal side one step lower (palo up) or higher (palo down)?"""
    cy = _c(c["box"])[1]
    hh = _hh(c)
    for i, sd in sides.items():
        if sd != "normal" or i == c["id"]:
            continue
        d = (_c(hbi[i]["box"])[1] - cy) if u["up"] else (cy - _c(hbi[i]["box"])[1])
        if STEP_MIN * hh <= d <= STEP_MAX * hh:
            return True
    return False


# ------------------------------------------------------------------------------------------------------------------------------ the own palo in the ink


def _second_palo(img, c: dict, down: bool, min_len: float):
    """``grupos.geom.second_palo`` for one head with the shortest palo a parameter: -> (x, y start, y end) of the best 3 px column within 4 px of the head's left edge (down) or right edge (up) whose ink holds on >= 70 % of
    the rows for at least ``min_len`` (gaps of up to 6 px crossed), or None"""
    edge = c["box"][0] if down else c["box"][2]
    y0 = int(round(_c(c["box"])[1]))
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
        if last < min_len or int((idx <= last).sum()) / (last + 1) < G.PALO2_INK:
            continue
        if best is None or last > best[0]:
            best = (last, x)
    if best is None:
        return None
    last, x = best
    return x, y0, (y0 + last if down else y0 - last)


def _own_palo(img, u: dict, c: dict, hbi: dict):
    """the palo of head ``c`` in the other direction than the unit's: ((x, y start, y end, up), ids of the heads on its way) when it goes on past every head of the unit by BEYOND head heights and the head is the last of
    the unit that way; else None."""
    down = u["up"]  # the unit's palo goes up: the own one goes down
    hh = _hh(c)
    r = _second_palo(img, c, down, MIN_SEEN * hh)
    if r is None:
        return None
    x, y0, ye = r
    ys = [_c(hbi[j]["box"])[1] for j in u["heads"]]
    cy = _c(c["box"])[1]
    if (max(ys) > cy + 3) if down else (min(ys) < cy - 3):
        return None  # a head of the unit lies on the way: the column runs through it
    far = max(ys) if down else min(ys)
    if ((ye - far) < BEYOND * hh) if down else ((far - ye) < BEYOND * hh):
        return None
    blockers: list = []
    for h in hbi.values():  # heads of other chords on the palo's way
        if h["id"] == c["id"] or h["pentagrama"] is None:
            continue
        b = h["box"]
        hy = _c(b)[1]
        if b[0] - 1 <= x <= b[2] + 1 and ((cy + 0.3 * hh < hy < ye) if down else (ye < hy < cy - 0.3 * hh)):
            blockers.append(h["id"])
    return (float(x), float(y0), float(ye), not down), blockers


def _beam_at_end(img, x: float, ye: float, up: bool, boxes: list = ()) -> bool:
    """a beam leaves the free end of the palo (x, ye): a dark run of ``BEAM_THICK`` or more flush with the end in the column 10 px beside it, on either side, that ``trace_beam`` follows for 1.5 spaces or more"""
    a, b = (int(ye - 0.4 * SP), int(ye + 1.2 * SP)) if up else (int(ye - 1.2 * SP), int(ye + 0.4 * SP))
    for step_ in (1, -1):
        xs = x + 10 * step_
        if not (0 <= xs < img.shape[1]):
            continue
        col = G._col2(img, int(round(xs)), a, b)
        runs, st = [], None
        for i, v in enumerate(list(col) + [False]):
            if v and st is None:
                st = i
            elif not v and st is not None:
                if i - st >= BEAM_THICK * SP:
                    runs.append((a + st, a + i - 1))
                st = None
        if not runs:
            continue
        t0, t1 = runs[0] if up else runs[-1]
        if (up and t0 > ye + 0.35 * SP) or (not up and t1 < ye - 0.35 * SP):
            continue
        if any(b[0] - 2 <= xs <= b[2] + 2 and b[1] - 2 <= 0.5 * (t0 + t1) <= b[3] + 2 for b in boxes):
            continue  # the run is a head
        pts = G.trace_beam(img, xs, 0.5 * (t0 + t1), step_)
        if abs(pts[-1][0] - x) >= 1.5 * SP:
            return True
    return False


def _gancho_count(ic, c_boxes: list, x: float, y0: float, ye: float, up: bool):
    """(ganchos, flag box) of a palo at x from the head to the free end ye, by ``det.figuras.read`` (the columns agree, the flag at least 1.4 spaces tall); (0, None) when there is none"""
    from ...det.figuras.read import RuleReader, stroke_count

    palo = [x - 2, ye, x + 2, y0] if up else [x - 2, y0, x + 2, ye]
    n, cols = stroke_count(ic, palo, up, c_boxes)
    if n < 1 or sum(c == n for c in cols) < 3:
        return 0, None
    n_box, fb, _ = RuleReader().ganchos(ic, palo, up, c_boxes)
    if fb is None or fb[3] - fb[1] < 1.4 * SP:
        return 0, None
    n = min(n, n_box)
    if n >= 2 and fb[3] - fb[1] < 3.0 * SP:
        n = 1
    return n, fb


def _ink(s: dict, img, cache: dict):
    if "ic" not in cache:
        from ...det.figuras.ink import Ink
        from ...scene.ledger_posthoc import staffs_of

        cache["ic"] = Ink(img, staffs_of(s, img.shape[1]))
    return cache["ic"]


def _hollow(s: dict, img, cache: dict, c: dict) -> bool:
    """is head ``c`` hollow: the scene's flag, or (when the detector left it open) the fill of its middle in the ink (``det.figuras.read.head_fill`` < ``HOLLOW_FILL``: clearly white, a filled head with a hole is 0.35)"""
    if isinstance(c.get("hollow"), bool):
        return c["hollow"]
    from ...det.figuras.read import head_fill

    return head_fill(_ink(s, img, cache), c["box"]) < HOLLOW_FILL


def find(s: dict, img, hbi: dict | None = None, cache: dict | None = None) -> list:
    """the heads that leave their unit: [{"head", "u", "why", "palo": (x, y0, ye, up), "blockers": ids}] (a head that two units hold is a chord shared by two grupos: never)"""
    hbi = hbi or G.heads_by_id(s)
    cache = {} if cache is None else cache
    held: dict = {}
    for u in _units(s, 1):
        for i in u["heads"]:
            held[i] = held.get(i, 0) + 1
    out = []
    dotted = {p["head"] for p in s.get("puntillos") or [] if p.get("of") == "nota" and p.get("head")}
    for u in _units(s):
        sides = _sides(u, hbi)
        stay = [i for i in u["heads"] if sides.get(i) == "normal"]
        if not stay:
            continue
        beamed = u["kind"] == "grupo" or (u["m"].get("ganchos") or 0) > 0 or (u["m"].get("figure") or 4) >= 8
        hol = {j: _hollow(s, img, cache, hbi[j]) for j in u["heads"]} if SW["hollow"] and beamed else {}
        n_hollow = sum(hol.values())
        for i in u["heads"]:
            c = hbi[i]
            if held.get(i, 0) != 1:
                continue
            sd = sides.get(i)
            kind = None
            if SW["side"] and sd == "other" and not _is_second(u, c, hbi, sides):
                kind = "side"
            elif SW["edge"] and sd == "normal" and len(stay) >= 2:
                kind = "edge"
            r = _own_palo(img, u, c, hbi) if kind else None
            if r is not None:
                (x, y0, ye, up), blockers = r
                n = abs(ye - y0) / _hh(c)
                lo, hi = min(y0, ye), max(y0, ye)
                if any(abs(x - b["x"]) <= BAR_TOL for b in s["bars"]) or any(a["box"][0] - 2 <= x <= a["box"][2] + 2 and min(hi, a["box"][3]) - max(lo, a["box"][1]) >= 0.5 * (hi - lo)
                                                                           for a in (s.get("alteraciones") or []) + (s.get("silencios") or [])):
                    r = None  # a bar line, or a stroke of a sign (a flat's stem) or of a rest
                elif kind == "side" and n < MIN_OWN:
                    r = None
                elif kind == "edge":
                    ev = _beam_at_end(img, x, ye, up, [h["box"] for h in s["heads"]]) or _gancho_count(_ink(s, img, cache), [h["box"] for h in s["heads"]], x, y0, ye, up)[0] >= 1 or (EVIDENCE_DOT and i in dotted)
                    if n < MIN_OWN_END or (n < MIN_OWN_EDGE and not ev) or (blockers and not ev):
                        r = None
            if r is not None:
                out.append({"head": i, "u": u, "why": kind, "palo": r[0], "blockers": r[1]})
            elif hol.get(i) and n_hollow == 1 and len(u["heads"]) - n_hollow >= 1:
                out.append({"head": i, "u": u, "why": "hollow", "palo": _hollow_palo(c, u), "blockers": []})
    return out


def _hollow_palo(c: dict, u: dict) -> tuple:
    """(x, y start, y end, up) of the palo given to a hollow head that leaves a beamed chord: the unit's direction, at its x"""
    cy = _c(c["box"])[1]
    up = u["up"]
    return float(u["px"]), cy, (cy - HOLLOW_STEM if up else cy + HOLLOW_STEM), up


# ------------------------------------------------------------------------------------------------------------------------------ the change


def _new_id(s: dict, pre: str) -> str:
    ids = {x["id"] for k in ("grupos", "figuras", "adornos") for x in s[k]}
    n = 0
    while f"{pre}{n}" in ids:
        n += 1
    return f"{pre}{n}"


def _take_out(s: dict, u: dict, ids: list) -> None:
    """heads ``ids`` leave unit ``u`` (its palo shrinks to the heads that stay)"""
    m = u["m"]
    m["heads"] = [j for j in m["heads"] if j not in ids]
    hbi = G.heads_by_id(s)
    ys = [_c(hbi[j]["box"])[1] for j in m["heads"]]
    p = m["palo"]
    if u["up"]:
        m["palo"] = [p[0], p[1], p[2], min(p[3], max(ys))]
    else:
        m["palo"] = [p[0], max(p[1], min(ys)), p[2], p[3]]
    if u["kind"] == "grupo":
        g = u["g"]
        m["inferred_heads"] = [j for j in m.get("inferred_heads", []) if j not in ids]
        for nu in s["numeros"]:
            if nu.get("grupo") == g["id"] and set(ids) & set(nu.get("heads", [])):
                nu["heads"] = [j for j in nu["heads"] if j not in ids]
        P._refresh(s, g, hbi)
    else:
        b = m["box"]
        m["box"] = [min(hbi[j]["box"][0] for j in m["heads"]), min([m["palo"][1]] + [hbi[j]["box"][1] for j in m["heads"]]), b[2], max([m["palo"][3]] + [hbi[j]["box"][3] for j in m["heads"]])]


def _figura(s: dict, img, cache: dict, heads: list, p: tuple, why: str) -> str:
    """a new figura of ``heads`` (boxes, one palo): hollow 2, filled 4, or the ganchos counted in the ink"""
    x, y0, ye, up = p
    hs = sorted(heads, key=lambda h: _c(h["box"])[1])
    cys = [_c(h["box"])[1] for h in hs]
    hollow = all(_hollow(s, img, cache, h) for h in hs)
    palo = [x - 2, ye, x + 2, max(cys)] if up else [x - 2, min(cys), x + 2, ye]
    n, fb = (0, None)
    if SW["gancho"] and not hollow:
        n, fb = _gancho_count(_ink(s, img, cache), [h["box"] for h in hs], x, max(cys) if up else min(cys), ye, up)
    figure = 2 if hollow else (FIGURE[n] if n else 4)
    fid = _new_id(s, "f")
    box = [min(min(h["box"][0] for h in hs), palo[0]), min(min(h["box"][1] for h in hs), palo[1]), max(max(h["box"][2] for h in hs), palo[2], 0 if fb is None else fb[2]), max(max(h["box"][3] for h in hs), palo[3])]
    s["figuras"].append({"id": fid, "box": [round(v, 1) for v in box], "heads": [h["id"] for h in hs], "palo": [round(v, 1) for v in palo], "up": up, "ganchos": n,
                         "gancho": None if fb is None else [round(v, 1) for v in fb], "figure": figure, "subgrupo": None, "palo_broken": False, "same_note": False,
                         "pentagrama": hs[0]["pentagrama"], "score": round(float(np.mean([h["score"] for h in hs])), 3), "inferred": f"figuras-voices:{why}"})
    for h in hs:
        h["owner"], h["of"], h["why"] = "figura", fid, None
    return fid


def _same_palo(s: dict, hbi: dict, p: tuple, pent, skip: set):
    """the unit (not in ``skip``) whose palo is the palo ``p`` = (x, y0, ye, up): the same direction, within 5 px in x, the y ranges overlapping by 1 space or more, its heads in pentagrama ``pent``"""
    x, y0, ye, up = p
    lo, hi = min(y0, ye), max(y0, ye)
    best = None
    for u in _units(s, 1):
        if _uid(u) in skip or u["up"] != up or abs(u["px"] - x) > 5:
            continue
        a, b = u["m"]["palo"][1], u["m"]["palo"][3]
        ov = min(hi, b) - max(lo, a)
        if ov < SP or any(hbi[i]["pentagrama"] != pent for i in u["heads"]):
            continue
        if best is None or ov > best[0]:
            best = (ov, u)
    return None if best is None else best[1]


def _join(s: dict, hbi: dict, u: dict, c: dict) -> None:
    """head ``c`` is a head of unit ``u`` (a chord: one palo)"""
    m = u["m"]
    m["heads"] = sorted(m["heads"] + [c["id"]], key=lambda j: _c(hbi[j]["box"])[1])
    cy = _c(c["box"])[1]
    p = m["palo"]
    m["palo"] = [p[0], min(p[1], cy), p[2], max(p[3], cy)]
    if u["kind"] == "grupo":
        m["inferred_heads"] = list(m.get("inferred_heads", [])) + [c["id"]]
        P._own(s, hbi, [c["id"]], u["g"])
        P._grow(u["g"], m["palo"])
        P._grow(u["g"], c["box"])
        P._refresh(s, u["g"], hbi)
    else:
        b = m["box"]
        m["box"] = [min(b[0], c["box"][0]), min(b[1], c["box"][1]), max(b[2], c["box"][2]), max(b[3], c["box"][3])]
        c["owner"], c["of"], c["why"] = "figura", m["id"], None


def apply(scene: dict, img=None, on: bool | None = None, debug: bool = False):
    """-> (the scene with the voices fix applied, info {"changes": heads moved by rule}); the input is never changed"""
    s = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return s, {}
    changes: list = []
    hbi = G.heads_by_id(s)
    cache: dict = {}
    found = find(s, img, hbi, cache)
    # the heads that leave one unit by one palo form one chord
    groups: dict = {}
    for f in found:
        x, _, _, up = f["palo"]
        key = next((k for k in groups if k[0] == _uid(f["u"]) and k[1] == up and abs(k[2] - x) <= 5), None) or (_uid(f["u"]), up, x)
        groups.setdefault(key, []).append(f)
    for (uid, up, x), fs in groups.items():
        u = fs[0]["u"]
        if len(u["m"]["heads"]) - len(fs) < 1:
            continue
        ids = [f["head"] for f in fs]
        palo = max((f["palo"] for f in fs), key=lambda p: abs(p[2] - p[1]))
        palo = (float(np.mean([f["palo"][0] for f in fs])), palo[1], palo[2], up)
        heads = [hbi[i] for i in ids]
        why = fs[0]["why"]
        tgt = _same_palo(s, hbi, palo, heads[0]["pentagrama"], {uid}) if why != "hollow" else None
        if tgt is not None and why == "edge" and not EDGE_JOIN:
            continue
        blockers = {j for f in fs for j in f["blockers"]}
        if blockers and (tgt is None or not blockers <= set(tgt["heads"])):
            continue  # another chord's head on the way, and the palo is not that chord's
        _take_out(s, u, ids)
        if tgt is not None:
            for c in heads:
                _join(s, hbi, tgt, c)
            changes.append({"rule": "join", "why": why, "unit": list(_uid(tgt)), "heads": ids, "from": list(uid)})
            continue
        fid = _figura(s, img, cache, heads, palo, why)
        changes.append({"rule": "figura", "why": why, "figura": fid, "heads": ids, "from": list(uid)})
    if changes:
        s["params"] = dict(s.get("params") or {}, figuras_voices={"version": VERSION, "changes": changes})
    out: dict = {}
    for c in changes:
        out[c["rule"]] = out.get(c["rule"], 0) + len(c["heads"])
    return s, {"changes": out}
