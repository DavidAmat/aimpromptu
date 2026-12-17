# Copied from aitu-backend/ocr/lab/granular/fix/zoom/reconcile.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Reconcile the beam counts of the gaps between neighbour palos of one grupo (or adorno grupo): the beams between two palos are one quantity seen from both sides, so ``right_i`` must equal ``left_{i+1}``
(unless a stub, a short línea gruesa, lies between the two palos: that gap really has different counts on its two sides)."""

from __future__ import annotations

from collections import Counter

FIG = {1: 8, 2: 16, 3: 32, 4: 64}


def stub_between(item: dict, xa: float, xb: float) -> bool:
    for pl in item.get("polys", []) or []:
        if pl.get("stub"):
            xs = [p[0] for p in pl.get("points", [])]
            if xs and min(xs) < xb and max(xs) > xa:
                return True
    return False


def _cx(m):
    return 0.5 * (m["palo"][0] + m["palo"][2])


def gaps(item: dict) -> list[tuple[int, int, int, int]]:
    """[(i, i + 1, right_i, left_{i+1})] of the members in x order (members are stored left to right)"""
    ms = item["members"]
    return [(i, i + 1, ms[i].get("right") or 0, ms[i + 1].get("left") or 0) for i in range(len(ms) - 1)]


def reconcile_item(item: dict, zoomed: set, scope: set) -> list[dict]:
    """Make right_i == left_{i+1} where they differ and no stub lies between the palos. ``zoomed``: member indexes whose counts came from the zoom; ``scope``: member indexes in a dense part
    (a gap is only touched when one of its two members is in ``scope``). The value: the mode of the consistent gaps of the item (a tie: none), else the side that is zoomed when only one is, else unchanged.
    Returns [{"member", "old": [l, r, fig], "new": [l, r, fig]}] (one record per member touched, the item is changed in place)."""
    ms = item["members"]
    if len(ms) < 2 or any(not m.get("palo") for m in ms):
        return []
    g = gaps(item)
    cons = Counter(r for _, _, r, l in g if r == l and r > 0)
    top = cons.most_common(2)
    mode = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
    before = {i: [ms[i].get("left"), ms[i].get("right"), ms[i].get("figure")] for i in range(len(ms))}
    touched: list[int] = []
    for i, j, r, l in g:
        if r == l or (i not in scope and j not in scope) or stub_between(item, ms[i]["palo"][2], ms[j]["palo"][0]):
            continue
        if mode is not None:
            v = mode
        elif (i in zoomed) != (j in zoomed):
            v = r if i in zoomed else l
        else:
            continue
        ms[i]["right"], ms[j]["left"] = v, v
        touched += [i, j]
    out = []
    for i in sorted(set(touched)):
        mx = max(ms[i].get("left") or 0, ms[i].get("right") or 0)
        if mx in FIG:
            ms[i]["figure"] = FIG[mx]
        new = [ms[i].get("left"), ms[i].get("right"), ms[i].get("figure")]
        if new != before[i]:
            out.append({"member": i, "old": before[i], "new": new})
    return out
