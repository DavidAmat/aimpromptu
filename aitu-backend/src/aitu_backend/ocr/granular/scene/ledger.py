# Copied from aitu-backend/ocr/lab/granular/scene/ledger.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Which pentagrama a head between two pentagramas belongs to (3B.3.5, scene-5): the ledger lines in the ink, then the palo.

``ic.place`` (``det/figuras/ink.py``) takes the nearest pentagrama and looks at ledger lines only when the two nearest are less than 1.5 staff spaces apart in distance. A head high above the lower
staff (an A4 over three ledger lines of the bass staff) that is 1.7 spaces below the upper staff and 3.6 above the lower one went to the upper staff by distance, with no ledger line under it.

The rule, for a head whose centre is in the gap between two pentagramas of the línea (outside both):
1. the pentagrama whose ledger lines in the ink reach the head (every ledger line between the staff's edge and the head found, ``ic.chain``) when only one does;
2. when the ink shows a reach for both or for neither: the pentagrama of the other heads of its own palo, if all of them (the ones that are no gap head of this same doubt) are in one of the two;
3. else the nearest, as ``ic.place`` says (nothing changes).
A head that goes to the other pentagrama gets its place there (``place_in_staff``: the same ledger chain as ``ic.place``). ``ON`` switches the rule off (as ``conflicts.ON``).
"""

from __future__ import annotations

import math

import numpy as np

ON = True


def _strict_response(self, x, sp, y0, y1, hw=None):
    """``Ink.ledger_response`` with the contrast taken over the darker of the rows 0.3 sp above and below (not their mean): a thin line stands out of both, the edge of a beam does not; the stronger side counts
    (the palo of the head, or a neighbour's, may stand on the other side: a vertical stroke has no contrast)"""
    from scipy.ndimage import map_coordinates

    ys = np.arange(y0, y1, sp * 0.05)
    ext = sp * 0.3
    sides = []
    for sgn in (-1, 1):
        g = 0.65 * sp if hw is None else hw + 0.6
        xs = x + sgn * np.arange(g, g + 0.35 * sp, 2.0)
        xs = xs[(xs >= 0) & (xs < self.W)]
        if len(xs) < 3:
            sides.append(np.full(len(ys), -1e3))
            continue
        S = lambda yy: map_coordinates(self.inkf, [np.repeat(yy[:, None], len(xs), 1), np.broadcast_to(xs.astype(np.float32)[None, :], (len(yy), len(xs)))], order=1, mode="nearest").mean(1)  # noqa: E731
        sides.append(S(ys) - np.maximum(S(ys - ext), S(ys + ext)))
    return ys, np.maximum(sides[0], sides[1])


def strict(ic):
    """a view of the Ink ``ic`` (same image, same caches) whose ledger lines are the strict ones (``_strict_response``); built once per Ink"""
    v = getattr(ic, "_strict_view", None)
    if v is None:
        cls = type("StrictInk", (type(ic),), {"ledger_response": _strict_response})
        v = object.__new__(cls)
        v.__dict__ = ic.__dict__  # shares the state
        ic._strict_view = v
    return v


def gap_pair(ic, x: float, y: float):
    """(upper index, lower index) of the two consecutive pentagramas of the línea whose gap holds the point (outside both, between the bottom line of the upper and the top line of the lower), or None"""
    c = [i for i, s in enumerate(ic.staffs) if s.x0 - 40 <= x <= s.x1 + 40]
    c.sort(key=lambda i: ic.lines_at(i, x)[0])
    for a, b in zip(c, c[1:]):
        if ic.lines_at(a, x)[4] < y < ic.lines_at(b, x)[0]:
            return a, b
    return None


def reach(ic, i: int, x: float, y: float, hw=None):
    """(needed, found, chain): the ledger lines of pentagrama i that stand between its edge and the point: ``needed`` = those the head's place there asks for (a head at place 15 of a bass staff: 3), ``found`` of
    them in the ink, in a row from the edge. (The count by distance alone, floor(d + 0.25) spaces, is wrong where the print spaces its ledger lines wider than the staff.)"""
    ln = ic.lines_at(i, x)
    if ln[0] <= y <= ln[4]:
        return 0, 0, None
    pl = place_in_staff(ic, i, x, y, hw)
    need = (pl - 8) // 2 if y < ln[0] else (-pl) // 2
    if need < 1:
        return max(need, 0), 0, None
    led = strict(ic).chain(i, x, y, hw)
    got = 0
    for n in range(1, need + 1):
        if led is not None and n < len(led[1]) and led[1][n]:
            got += 1
        else:
            break
    return need, got, led


def place_in_staff(ic, i: int, x: float, y: float, hw=None):
    """the place (half spaces from the bottom line) of the point in pentagrama i, by the same steps as ``Ink.place``"""
    ln = ic.lines_at(i, x)
    d = max(ln[0] - y, y - ln[4], 0.0) / ((ln[4] - ln[0]) / 4.0)
    led = ic.chain(i, x, y, hw) if d > 0 else None
    pl = int(round(ic.place_in(i, led, x, y)))
    if d > 0.3 and hw is not None and led is not None and not led[1][int(np.argmin(np.abs(np.array(led[0]) - y)))]:
        pl = ic.local_place(i, x, y, hw, pl)
    return pl


def decide(ic, box, pent: int | None):
    """what the ink says about a head: None when it is not a gap head, else {"pair": (u, l), "reach": {u: bool, l: bool}, "need": ..., "got": ..., "pick": the pentagrama the ledgers choose or None}"""
    x, y = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3])
    pair = gap_pair(ic, x, y)
    if pair is None:
        return None
    hw = 0.5 * (box[2] - box[0])
    out = {"pair": pair, "need": {}, "got": {}, "reach": {}}
    for i in pair:
        need, got, _led = reach(ic, i, x, y, hw)
        out["need"][i], out["got"][i] = need, got
        out["reach"][i] = got >= need
    r = [i for i in pair if out["reach"][i]]
    out["pick"] = r[0] if len(r) == 1 else None
    return out


def apply(ic, items: list, mates_of: dict) -> list:
    """Re-decide the pentagrama of the gap heads of ``items`` (the head table: dicts with "box", "pent", "place", "outside"). ``mates_of``: item index -> the item indexes of the same palo.
    Changes the items (``pent``, ``place``, ``ledger``: the old pentagrama and why) and returns the changes [{"i", "old", "new", "why"}]."""
    changes, doubt = [], {}
    for i, it in enumerate(items):
        if it.get("outside") or it.get("pent") is None:
            continue
        d = decide(ic, it["box"], it["pent"])
        if d is None:
            continue
        if d["pick"] is None:
            doubt[i] = d
            continue
        if d["pick"] != it["pent"]:
            changes.append(_move(ic, items, i, d["pick"], "ledger"))
    for i, d in doubt.items():  # neither or both staffs reached: the pentagrama of the palo's other heads (those no doubt of this same kind), when all stand in one of the two
        mates = [items[j] for j in mates_of.get(i, ()) if j != i and j not in doubt and not items[j].get("outside") and items[j].get("pent") is not None]
        pents = {m["pent"] for m in mates}
        if len(pents) == 1:
            p = next(iter(pents))
            if p in d["pair"] and p != items[i]["pent"]:
                changes.append(_move(ic, items, i, p, "palo"))
    return changes


def _move(ic, items, i, new, why):
    it = items[i]
    x, y = 0.5 * (it["box"][0] + it["box"][2]), 0.5 * (it["box"][1] + it["box"][3])
    ch = {"i": i, "old": it["pent"], "new": new, "why": why, "old_place": it["place"]}
    it["pent"], it["place"] = new, place_in_staff(strict(ic), new, x, y, 0.5 * (it["box"][2] - it["box"][0]))
    it["moved_from"] = ch["old"]
    ch["place"] = it["place"]
    return ch
