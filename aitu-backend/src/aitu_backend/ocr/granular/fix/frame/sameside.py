# Copied from aitu-backend/ocr/lab/granular/fix/frame/sameside.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.14 round 3: a second on the same side of one stem: a post hoc step ``scene JSON in -> scene JSON out``.

The annotation format (section 4): "Heads on the same side of a stem are always a third or more apart: a segunda always puts one head on the other side of the stem." Two heads of ONE unit (a grupo
member = one stem, a figura, an adorno member) in one pentagrama whose boxes overlap in x by at least half the narrower head width stand on the same side of the stem; their places must differ by two or
more. On scene-7 every such pair with places that differ by one (8 pairs with a truth, all three sets) had one wrong head and none had both right. Two parts, each with its own switch (module attributes
read at every call):

- ``DUP``: a head between two others of the same side at consecutive places (p + 1, p, p - 1; its box overlaps both in x) is a duplicate box of one head (a heavy print: three boxes on a stack of two heads,
  Rachmaninoff PC3 p0033: the truth has no head at the middle one). It is dropped from the scene (heads, its unit, orphans, the numbers that list it; the signs that pointed at it look for their head again).
  Done one at a time, the one whose float place fits worst first, and never the only head of its unit.
- ``PAIR``: the pair (upper at p + 1, lower at p) moves ONE head one step AWAY from the other: the upper up (p + 2) or the lower down (p - 1), whichever fits the float places of the two heads better
  (``Ink.place(...)[4]``, as ``fix/heads/step._floats``; the sum of the two heads' distance to their float). The costs differ by exactly 2 * (the float centre minus the place centre) of the pair; the pair is left
  alone when the two costs are less than ``cost_gap`` apart (data: the closest right case differs by 0.12). A head does not move to a place that another head of its unit already holds, or that would make a
  new same-side pair with another head of the unit.

The alteración whose ``head`` is a moved head and whose place is its old place follows. Every change is written to ``scene["params"]["sameside"]`` ({"moved": [...], "dropped": [...]}) and returned in
``info``. ``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    new, info = sameside.apply(scene, img)       # ``run7 --step aitu_backend.ocr.granular.fix.frame.sameside:apply``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

ON = True
DUP = True
PAIR = True


@dataclass(frozen=True)
class Cfg:
    overlap: float = 0.5  # the two boxes overlap in x by this share of the narrower one: the same side of the stem
    cost_gap: float = 0.1  # the two ways to fix a pair differ in cost by at least this (float places) or the pair is left alone


CFG = Cfg()


def _same_side(a: dict, b: dict, cfg: Cfg) -> bool:
    ov = min(a["box"][2], b["box"][2]) - max(a["box"][0], b["box"][0])
    w = min(a["box"][2] - a["box"][0], b["box"][2] - b["box"][0])
    return w > 0 and ov >= cfg.overlap * w


def units_of(scene: dict) -> list:
    """[(kind, unit id, [head ids])]: one stem a unit (a grupo member, a figura, an adorno member)"""
    out = []
    for g in scene.get("grupos", []):
        for m in g.get("members", []):
            out.append(("grupo", g["id"], list(m.get("heads", []))))
    for f in scene.get("figuras", []):
        out.append(("figura", f["id"], list(f.get("heads", []))))
    for a in scene.get("adornos", []):
        for m in a.get("members", []):
            out.append(("adorno", a["id"], list(m.get("heads", []))))
    return out


def _floats(scene: dict, img, ids) -> dict:
    from ...det.figuras.ink import Ink
    from ...scene.ledger_posthoc import staffs_of

    ic = Ink(img, staffs_of(scene, img.shape[1]))
    heads = {h["id"]: h for h in scene["heads"]}
    out = {}
    for hid in ids:
        b = heads[hid]["box"]
        r = ic.place(0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]), True, 0.5 * (b[2] - b[0]))
        out[hid] = float(r[4])
    return out


def _consecutive(ids: list, heads: dict, places: dict, cfg: Cfg) -> list:
    """[(upper, lower)] pairs of one unit: one pentagrama, same side, places differing by one"""
    out = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = heads[ids[i]], heads[ids[j]]
            if a.get("pentagrama") is None or a["pentagrama"] != b.get("pentagrama") or places[a["id"]] is None or places[b["id"]] is None:
                continue
            if abs(places[a["id"]] - places[b["id"]]) == 1 and _same_side(a, b, cfg):
                out.append((a, b) if places[a["id"]] > places[b["id"]] else (b, a))
    return out


def repair(scene: dict, img, cfg: Cfg = CFG) -> dict:
    """-> {"dropped": [{"head", "unit", "above", "below", "float"}], "moved": [{"head", "unit", "old", "new", "mate", "float", "cost_gap"}]} (nothing is changed here)"""
    heads = {h["id"]: h for h in scene.get("heads", [])}
    units = [(k, u, [i for i in dict.fromkeys(ids) if i in heads]) for k, u, ids in units_of(scene)]
    places = {i: h.get("place") for i, h in heads.items()}
    gone: set = set()
    first = [_consecutive(ids, heads, places, cfg) for k, u, ids in units]
    if not any(first):
        return {"dropped": [], "moved": []}
    need = {h["id"] for ps in first for pr in ps for h in pr}
    fl = _floats(scene, img, need)
    dropped, moved = [], []
    if DUP:
        for n, (kind, uid, ids) in enumerate(units):
            if not first[n]:
                continue
            while True:
                live = [i for i in ids if i not in gone]
                cand = []
                for m in live:
                    hm = heads[m]
                    if hm.get("pentagrama") is None or places[m] is None or len(live) < 2:
                        continue
                    up = [i for i in live if i != m and heads[i].get("pentagrama") == hm["pentagrama"] and places[i] == places[m] + 1 and _same_side(heads[i], hm, cfg)]
                    lo = [i for i in live if i != m and heads[i].get("pentagrama") == hm["pentagrama"] and places[i] == places[m] - 1 and _same_side(heads[i], hm, cfg)]
                    if up and lo:
                        if m not in fl:
                            fl.update(_floats(scene, img, {m}))
                        cand.append((abs(fl[m] - places[m]), m, up[0], lo[0]))
                if not cand:
                    break
                _, m, u, l = max(cand)
                gone.add(m)
                dropped.append({"head": m, "unit": uid, "above": u, "below": l, "place": places[m], "float": round(fl[m], 2)})
    if PAIR:
        todo = []
        for kind, uid, ids in units:
            live = [i for i in ids if i not in gone]
            for up, lo in _consecutive(live, heads, places, cfg):
                fu, fl_ = fl[up["id"]] if up["id"] in fl else _floats(scene, img, {up["id"]})[up["id"]], fl[lo["id"]] if lo["id"] in fl else _floats(scene, img, {lo["id"]})[lo["id"]]
                pu, pl = places[up["id"]], places[lo["id"]]
                a = abs(fu - (pu + 1)) + abs(fl_ - pl)  # the upper goes up
                b = abs(fu - pu) + abs(fl_ - (pl - 1))  # the lower goes down
                todo.append((abs(a - b), kind, uid, live, up, lo, a, b, fu, fl_))
        todo.sort(key=lambda t: -t[0])
        done: set = set()
        for gap, kind, uid, live, up, lo, a, b, fu, fl_ in todo:
            if gap < cfg.cost_gap or up["id"] in done or lo["id"] in done:
                continue
            who, mate, new, f = (up, lo, places[up["id"]] + 1, fu) if a < b else (lo, up, places[lo["id"]] - 1, fl_)
            if any(o != who["id"] and o != mate["id"] and heads[o].get("pentagrama") == who["pentagrama"] and places[o] is not None and abs(places[o] - new) <= 1 and _same_side(heads[o], who, cfg) for o in live) \
                    or any(o != who["id"] and heads[o].get("pentagrama") == who["pentagrama"] and places[o] == new for o in live):
                continue
            moved.append({"head": who["id"], "unit": uid, "old": places[who["id"]], "new": new, "mate": mate["id"], "float": round(f, 2), "cost_gap": round(gap, 2)})
            places[who["id"]] = new
            done.update((up["id"], lo["id"]))
    return {"dropped": dropped, "moved": moved}


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg = CFG) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on):
        return scene, {}
    r = repair(scene, img, cfg) if (DUP or PAIR) else {"dropped": [], "moved": []}
    if not r["dropped"] and not r["moved"]:
        return scene, {}
    new = copy.deepcopy(scene)
    heads = {h["id"]: h for h in new["heads"]}
    for m in r["moved"]:
        h = heads[m["head"]]
        h["place"] = m["new"]
        for a in new.get("alteraciones", []):
            if a.get("head") == m["head"] and a.get("place") == m["old"]:
                a["place"] = m["new"]
    if r["dropped"]:
        _drop(new, {d["head"] for d in r["dropped"]}, r["dropped"])
    new.setdefault("params", {})["sameside"] = r
    return new, r


def _drop(new: dict, ids: set, dropped: list) -> None:
    from ...scene import assemble as A

    by = {d["head"]: d for d in dropped}
    boxes = {h["id"]: h["box"] for h in new["heads"] if h["id"] in ids}
    new["heads"] = [h for h in new["heads"] if h["id"] not in ids]
    new["orphans"] = [i for i in new.get("orphans", []) if i not in ids]
    for g in new.get("grupos", []):
        for m in g.get("members", []):
            m["heads"] = [i for i in m["heads"] if i not in ids]
    for f in new.get("figuras", []):
        f["heads"] = [i for i in f["heads"] if i not in ids]
    for a in new.get("adornos", []):
        for m in a.get("members", []):
            m["heads"] = [i for i in m["heads"] if i not in ids]
    for n in new.get("numeros", []):
        n["heads"] = [i for i in n.get("heads", []) if i not in ids]
    for a in new.get("alteraciones", []):
        if a.get("head") in ids:
            best = A.alt_head(a, new["heads"])
            a["head"] = best[1] if best else None
    for p in new.get("puntillos", []):
        if p.get("head") in ids:
            p["head"] = None
    for t in new.get("trinos", []):
        if t.get("head") in ids:
            t["head"] = None
    for i in ids:
        new.setdefault("dropped", []).append({"detector": "sameside", "item": i, "why": "duplicate", "box": boxes[i], "score": None})
        by[i]["box"] = boxes[i]
