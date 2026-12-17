# Copied from aitu-backend/ocr/lab/granular/fix/heads/step.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.10 the heads of a chord: a post hoc step ``scene JSON in -> scene JSON out``.

Hard rule 10 of round 2 (the user): "two heads of a second in a chord are two heads". Two heads of one unit (a grupo member = one stem, a figura, an adorno member) in one pentagrama that stand side by side
(their centres ``Cfg.dx`` staff spaces apart in x: a second is printed with one head on each side of the stem) and whose centres are about half a space apart vertically are a second: their places differ by one.
The scene gave some of them a wrong place: ``det/figuras/ink.Ink.place`` finds the head's ledger line beside it with a strip, and the strip of one head lands in the ink of its neighbour (the C4 head of a B3 - C4 second
sits on the ledger line, the strip beside the B3 head finds that line = the neighbour's head and the LOCAL step reads C4 for both: one place for two heads, and the reader writes a note once). The step takes the
float place of each head (``Ink.place`` ... ``[4]``: the staff's lines and the chain of ledger lines, no local re-reading) and gives the pair the two consecutive places that fit them best, changing ONE head by
ONE step. Two parts, each with its own switch (module attributes read at every call, so ``run6 --set-flag aitu_backend.ocr.granular.fix.heads.step:SECOND_OFF=false`` runs one alone):

- ``SAME_PLACE``: the pair has the same place (the user's crop) -> one head goes up or down by one step;
- ``SECOND_OFF``: the pair stands a second apart in geometry but its places differ by two (the grace chord C4, #D4 of Rachmaninoff PC3 p0008: the displaced head of the second got E4 instead of D4) -> the
  head whose float place is farther from its place goes one step toward the other.

Not done (3B.4.10 report): ``split`` of a head box that holds stacked heads. In scene-6 no head box is taller than 1.54 spaces (``refine_head`` shrinks, the network's boxes stop there), the tall ones (1.5) are
the middle heads of a stack of overlapping boxes, and the misses of the heavy prints (Mozart PC3 p0005: four hollow heads found as three boxes) have no box to split: a head is missing, not merged.

Nothing else is touched: the alteración that belongs to a moved head (``head`` of the sign, same place) follows; no head is added or removed. Every move is written to ``scene["params"]["heads"]`` and returned
in ``info``. ``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    new, info = step.apply(scene, img)       # ``run6 --step aitu_backend.ocr.granular.fix.heads.step:apply``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

ON = True
SAME_PLACE = True
SECOND_OFF = True
SP = 24.0


@dataclass(frozen=True)
class Cfg:
    dx: tuple = (0.5, 1.8)  # the two heads' centres are this far apart in x (spaces): side by side (a second: 1.1 to 1.3 spaces, the stem between them)
    dy: tuple = (0.7, 1.35)  # and this far in y in HALF spaces (a second = 1; the data of scene-6: 3 800 pairs of one unit, 99.9% of those at 0.75..1.25 half spaces differ by one place)
    stem: float = 0.35  # a unit with a stem: the stem's x lies between the two centres, within this many spaces
    cost_gap: float = 0.15  # the two candidates differ in cost by at least this (float places) or the pair is left alone


CFG = Cfg()


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def units_of(scene: dict) -> list:
    """[(kind, unit id, palo box or None, [head ids])] one chord a unit: a grupo's member (one stem), a figura, an adorno's member"""
    out = []
    for g in scene.get("grupos", []):
        for m in g.get("members", []):
            out.append(("grupo", g["id"], m.get("palo"), list(m.get("heads", []))))
    for f in scene.get("figuras", []):
        out.append(("figura", f["id"], f.get("palo"), list(f.get("heads", []))))
    for a in scene.get("adornos", []):
        for m in a.get("members", []):
            out.append(("adorno", a["id"], m.get("palo"), list(m.get("heads", []))))
    return out


def seconds(scene: dict, cfg: Cfg = CFG):
    """the pairs of one unit that stand side by side half a space apart: [(kind, unit, upper head, lower head, dx, dy)], ``dy`` in half spaces; the heads are scene dicts"""
    heads = {h["id"]: h for h in scene.get("heads", [])}
    out = []
    for kind, uid, palo, ids in units_of(scene):
        ids = [i for i in dict.fromkeys(ids) if i in heads]
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = heads[ids[i]], heads[ids[j]]
                if a.get("pentagrama") is None or a.get("pentagrama") != b.get("pentagrama") or a.get("place") is None or b.get("place") is None:
                    continue
                (ax, ay), (bx, by) = _c(a["box"]), _c(b["box"])
                dx, dy = abs(ax - bx) / SP, abs(ay - by) / (SP / 2)
                if not (cfg.dx[0] <= dx <= cfg.dx[1] and cfg.dy[0] <= dy <= cfg.dy[1]):
                    continue
                if palo is not None:
                    px = 0.5 * (palo[0] + palo[2])
                    if not (min(ax, bx) - cfg.stem * SP <= px <= max(ax, bx) + cfg.stem * SP):
                        continue
                up, lo = (a, b) if ay < by else (b, a)
                out.append((kind, uid, up, lo, round(dx, 2), round(dy, 2)))
    return out


def _floats(scene, img, ids):
    from ...det.figuras.ink import Ink
    from ...scene.ledger_posthoc import staffs_of

    ic = Ink(img, staffs_of(scene, img.shape[1]))
    heads = {h["id"]: h for h in scene["heads"]}
    out = {}
    for hid in ids:
        b = heads[hid]["box"]
        cx, cy = _c(b)
        r = ic.place(cx, cy, True, 0.5 * (b[2] - b[0]))
        out[hid] = (r[0], float(r[4]))
    return out


def repair(scene: dict, img, cfg: Cfg = CFG) -> list:
    """-> the moves [{"part", "unit", "head", "old", "new", "mate", "float"}] to apply to the places of ``scene`` (nothing is changed here)"""
    pairs = seconds(scene, cfg)
    cand = []
    for kind, uid, up, lo, dx, dy in pairs:
        dp = up["place"] - lo["place"]
        if dp == 0 and SAME_PLACE:
            cand.append(("same_place", kind, uid, up, lo, dx, dy))
        elif dp == 2 and SECOND_OFF:
            cand.append(("second_off", kind, uid, up, lo, dx, dy))
    if not cand:
        return []
    fl = _floats(scene, img, {h["id"] for c in cand for h in (c[3], c[4])})
    unit_heads = {}
    for kind, uid, palo, ids in units_of(scene):
        unit_heads[(kind, uid, tuple(ids))] = ids
    places = {h["id"]: h["place"] for h in scene["heads"]}
    moves, done = [], set()
    for part, kind, uid, up, lo, dx, dy in cand:
        u, l = up["id"], lo["id"]
        if u in done or l in done:
            continue
        if fl[u][0] != up["pentagrama"] or fl[l][0] != lo["pentagrama"]:
            continue  # the ink puts the head in another pentagrama: not a case of this step
        fu, fl_ = fl[u][1], fl[l][1]
        pu, pl = up["place"], lo["place"]
        if part == "same_place":
            opts = [((pu + 1, pl), u), ((pu, pl - 1), l)]  # the upper goes up or the lower goes down
        else:
            opts = [((pu - 1, pl), u), ((pu, pl + 1), l)]  # the upper goes down or the lower goes up (pu - pl = 2)
        scored = sorted(((abs(fu - a) + abs(fl_ - b), (a, b), who) for (a, b), who in opts), key=lambda t: t[0])
        if scored[1][0] - scored[0][0] < cfg.cost_gap:
            continue  # the ink does not say which of the two is wrong
        _, (a, b), who = scored[0]
        # another head of the unit must not already stand on the new place of the moved head
        new = a if who == u else b
        mates = next((ids for (k, i, _t), ids in unit_heads.items() if k == kind and i == uid and u in ids and l in ids), [])
        if any(places.get(o) == new for o in mates if o != who and o in places):
            continue
        old = places[who]
        places[who] = new
        done.update((u, l))
        moves.append({"part": part, "unit": uid, "head": who, "old": old, "new": new, "mate": l if who == u else u, "float": round(fu if who == u else fl_, 2), "dx": dx, "dy": dy})
    return moves


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg = CFG) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on):
        return scene, {}
    moves = repair(scene, img, cfg) if (SAME_PLACE or SECOND_OFF) else []
    if not moves:
        return scene, {}
    new = copy.deepcopy(scene)
    heads = {h["id"]: h for h in new["heads"]}
    for m in moves:
        h = heads[m["head"]]
        h["place"] = m["new"]
        for a in new.get("alteraciones", []):
            if a.get("head") == m["head"] and a.get("place") == m["old"]:
                a["place"] = m["new"]
    new.setdefault("params", {})["heads"] = moves
    return new, {"moved": moves}
