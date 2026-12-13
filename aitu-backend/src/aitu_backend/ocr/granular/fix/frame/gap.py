# Copied from aitu-backend/ocr/lab/granular/fix/frame/gap.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.14 round 3: a head between two staffs in the wrong pentagrama: a post hoc step ``scene JSON in -> scene JSON out``.

``scene/ledger.py`` puts a head in the gap between two pentagramas in the pentagrama whose ledger lines reach it; when both or neither reach (a doubt: ``decide(...)["pick"] is None``) it takes the
pentagrama of the other heads of its palo, and when its palo gives no answer (a single-head member, or the mates are doubts too) it stays where ``Ink.place`` put it (the nearest staff). A beam of
Mozart PC3 p0003 l7 has four such heads (single-head members at place -4 of the upper staff whose grupo's other heads all stand in the lower staff: the truth puts them in the lower staff).

The step runs ``ledger.decide`` again on every head of the línea that stands in a gap and, for a doubt:
1. the other heads of its palo (its member of the grupo; the figura's heads; the adorno member), the ones that are no doubt of the same kind: if they stand in ONE pentagrama of the gap pair that is not
   the head's, it goes there (the ledger rule's own second step, for a scene that did not apply it);
2. else the other heads of its GRUPO (every member), the same way; or of its figura / adorno.
A head moves to the other pentagrama with ``ledger.place_in_staff`` (the ink's ledger chain of that staff), as ``ledger._move``; the ``pentagramas`` of the grupo, the alteraciones of the head (those
that stood in its old pentagrama) and the figura's ``pentagrama`` follow. ``params.gap`` and ``info`` list every move ({"head", "old", "new", "old_place", "place", "why"}).
``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    new, info = gap.apply(scene, img)       # ``run7 --step aitu_backend.ocr.granular.fix.frame.gap:apply``
"""

from __future__ import annotations

import copy

ON = True


def _palo_mates(scene: dict) -> tuple[dict, dict]:
    """head id -> the other heads of its palo, head id -> the other heads of its whole unit (grupo, figura, adorno)"""
    palo: dict = {}
    unit: dict = {}
    for g in scene.get("grupos", []):
        allh = [h for m in g.get("members", []) for h in m.get("heads", [])]
        for m in g.get("members", []):
            for h in m.get("heads", []):
                palo[h] = [o for o in m["heads"] if o != h]
                unit[h] = [o for o in allh if o != h]
    for f in scene.get("figuras", []):
        for h in f.get("heads", []):
            palo[h] = unit[h] = [o for o in f["heads"] if o != h]
    for a in scene.get("adornos", []):
        allh = [h for m in a.get("members", []) for h in m.get("heads", [])]
        for m in a.get("members", []):
            for h in m.get("heads", []):
                palo[h] = [o for o in m["heads"] if o != h]
                unit[h] = [o for o in allh if o != h]
    return palo, unit


def _answer(ids: list, heads: dict, doubts: dict, pair: tuple):
    """the one pentagrama of ``pair`` that all the heads of ``ids`` that are no doubt stand in, or None (no head, a head outside the pair, or two pentagramas)"""
    pents = {heads[i]["pentagrama"] for i in ids if i in heads and i not in doubts and heads[i].get("pentagrama") is not None}
    if len(pents) == 1:
        p = next(iter(pents))
        if p in pair:
            return p
    return None


def repair(scene: dict, img) -> list:
    """-> the moves [{"head", "old", "new", "why"}] (nothing is changed here)"""
    from ...det.figuras import ink as I
    from ...scene import ledger as LG
    from ...scene.ledger_posthoc import staffs_of

    heads = {h["id"]: h for h in scene.get("heads", [])}
    if not heads or len(scene.get("staffs", [])) < 2:
        return []
    ic = I.Ink(img, staffs_of(scene, img.shape[1]))
    doubts: dict = {}
    for h in scene["heads"]:
        if h.get("pentagrama") is None:
            continue
        d = LG.decide(ic, h["box"], h["pentagrama"])
        if d is not None and d["pick"] is None:
            doubts[h["id"]] = d
    if not doubts:
        return []
    palo, unit = _palo_mates(scene)
    moves = []
    for hid, d in doubts.items():
        h = heads[hid]
        for why, ids in (("palo", palo.get(hid, [])), ("unit", unit.get(hid, []))):
            p = _answer(ids, heads, doubts, d["pair"])
            if p is None:
                continue
            if p != h["pentagrama"]:
                moves.append({"head": hid, "old": h["pentagrama"], "new": p, "why": why, "old_place": h["place"], "need": d["need"], "got": d["got"]})
            break
    return moves


def apply(scene: dict, img, on: bool | None = None) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on):
        return scene, {}
    moves = repair(scene, img)
    if not moves:
        return scene, {}
    from ...det.figuras import ink as I
    from ...scene import ledger as LG
    from ...scene.ledger_posthoc import staffs_of

    new = copy.deepcopy(scene)
    heads = {h["id"]: h for h in new["heads"]}
    ic = I.Ink(img, staffs_of(new, img.shape[1]))
    for m in moves:
        h = heads[m["head"]]
        x, y = 0.5 * (h["box"][0] + h["box"][2]), 0.5 * (h["box"][1] + h["box"][3])
        h["pentagrama"], h["place"] = m["new"], LG.place_in_staff(LG.strict(ic), m["new"], x, y, 0.5 * (h["box"][2] - h["box"][0]))
        m["place"] = h["place"]
        for a in new.get("alteraciones", []):
            if a.get("head") == m["head"] and a.get("pentagrama") == m["old"]:
                a["pentagrama"], a["place"] = h["pentagrama"], h["place"]
    for g in new.get("grupos", []):
        g["pentagramas"] = sorted({heads[x]["pentagrama"] for mem in g["members"] for x in mem["heads"] if x in heads and heads[x]["pentagrama"] is not None})
    for f in new.get("figuras", []):
        ps = {heads[x]["pentagrama"] for x in f["heads"] if x in heads and heads[x]["pentagrama"] is not None}
        if len(ps) == 1:
            f["pentagrama"] = next(iter(ps))
    for a in new.get("adornos", []):
        ps = {heads[x]["pentagrama"] for mem in a["members"] for x in mem["heads"] if x in heads and heads[x]["pentagrama"] is not None}
        if len(ps) == 1:
            a["pentagrama"] = next(iter(ps))
    new.setdefault("params", {})["gap"] = moves
    return new, {"moved": moves}
