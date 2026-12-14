# Copied from aitu-backend/ocr/lab/granular/fix/frame/keys.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""A change of armadura that the scene holds as one ``cambio-con-becuadros`` item -> the armaduras the reader reads (3B.4.14, post hoc ``scene JSON in -> scene JSON out``).

The claves detector (``det/claves/predict.make_armaduras``) gives a change of armadura printed after a bar line (the naturals that cancel the old one, then the new signs) as ONE item of kind ``cambio-con-becuadros``
whose ``count`` is every sign (4 naturals + 4 flats = 8) and whose ``signs`` list each sign's kind. The reader (``reader/read._key_clusters``) reads only ``sostenidos``, ``bemoles`` and ``becuadros``: the change was lost
(scene-7: gval beethoven sonatas_32 p0363 l5 2# -> 1#; gtrain beethoven pc_ii p0146 l2 4b -> 0, chopin waltzes p0069 l4 4# -> 4b, liszt dances p0027 l1 4# -> 4b).

The step splits the item by its signs: the naturals become a ``becuadros`` armadura (the cancellation: the reader keeps only the new one when it follows, and reads ``key 0`` when nothing follows), the sharps or flats
after them an armadura of that kind with their count. The armadura format (section 7): "Write only the new armadura; the becuadros that cancel the old one are ignored. A change to no armadura is ``key 0``."
``ON = False`` returns the scene unchanged; the input is never changed; the splits are in ``info`` and ``scene["params"]["keys"]``.
"""

from __future__ import annotations

import copy

ON = True
KIND = {"sostenido": "sostenidos", "bemol": "bemoles"}


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def split(a: dict) -> list[dict] | None:
    """the armaduras of one ``cambio-con-becuadros`` item, or None when its signs do not say (no signs, or two kinds of new signs)"""
    signs = a.get("signs") or []
    if not signs:
        return None
    nat = [s for s in signs if s.get("kind") == "becuadro"]
    new = [s for s in signs if s.get("kind") in KIND]
    if len(nat) + len(new) != len(signs) or len({s["kind"] for s in new}) > 1:
        return None
    base = {k: v for k, v in a.items() if k not in ("box", "kind", "count", "signs")}
    out = []
    if nat:
        out.append(dict(base, box=_union([s["box"] for s in nat]), kind="becuadros", count=len(nat), signs=nat, cambio=True))
    if new:
        out.append(dict(base, box=_union([s["box"] for s in new]), kind=KIND[new[0]["kind"]], count=len(new), signs=new, cambio=True))
    return out


def apply(scene: dict, img=None, on: bool | None = None):
    if not (ON if on is None else on):
        return scene, {}
    if not any(a.get("kind") == "cambio-con-becuadros" for a in scene.get("armaduras") or []):
        return scene, {}
    s = copy.deepcopy(scene)
    arms, moves = [], []
    for a in s["armaduras"]:
        parts = split(a) if a.get("kind") == "cambio-con-becuadros" else None
        if parts is None:
            arms.append(a)
            continue
        arms += parts
        moves.append({"pentagrama": a.get("pentagrama"), "box": a["box"], "to": [(p["kind"], p["count"]) for p in parts]})
    s["armaduras"] = arms
    if moves:
        s["params"] = dict(s.get("params") or {}, keys=moves)
    return s, {"keys": moves}
