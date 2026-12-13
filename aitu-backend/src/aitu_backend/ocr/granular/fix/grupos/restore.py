# Copied from aitu-backend/ocr/lab/granular/fix/grupos/restore.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Fix grupos (3B.4.4), post hoc on a scene: a grupo the scene dropped as "adorno" is put back when most of its heads are not adorno heads (scene JSON + línea image in -> scene JSON out).

``scene/assemble.build_scene`` lets the adornos take heads first and drops WHOLE every Grupos grupo that shares a head with a real adorno (``dropped``: item "grupo", why "adorno"; only its box and score are kept).
When the adornos detector took a few heads of a long run of small in-time notes (liszt rhapsodies p0025 l3: 5 heads of a beamed run of 32nds), the grupo is lost and the rest of its heads are orphans.

    trigger   a dropped grupo (why "adorno") whose box holds >= MIN_ORPHANS orphan heads (centre inside the box +- PAD px) and more orphans than adorno heads. Nothing else is done (the network is not loaded).
    read      the Grupos detector on the línea image (the run of ``params.runs.grupos``, the staffs of the scene; lazy, cached, CPU is fine); its grupo with the best IoU with the dropped box (>= MIN_IOU).
    map       every head of its members to the nearest scene head (centre within MAP_PX); no scene head, a head another grupo holds, a head of a figura that has other heads outside the grupo: skipped
              (told in the change). A figura all of whose heads belong to the grupo is taken into it (``STEAL_FIGURAS``; the figura is removed, ``dropped`` gets a record why 'grupo-restored').
    put back  the adornos whose heads all map into the grupo are removed (their heads go to the grupo, ``small`` stays); an adorno only partly inside keeps its heads (they leave the grupo's members; a member with no
              head left goes). The grupo is added with the next free id, ``"restored": "adorno"``; its heads are owner "grupo" and out of ``orphans``; the dropped record is removed.

    restore(scene, img) -> (scene, changes)     the input is never changed; ``ON = False``: the input comes back unchanged
    a step of ``python -m aitu_backend.ocr.granular.base4.posthoc --step aitu_backend.ocr.granular.fix.grupos.restore:restore``

``changes``: one dict per restored grupo ``{"grupo", "heads", "adornos_released", "figuras_released", "skipped_heads"}`` (also ``params["fix_grupos_restore"]``, only when something changed) and, for a trigger that could not be
done, ``{"grupo": None, "box", "failed": why}`` (in ``changes`` only).
"""

from __future__ import annotations

import copy

import numpy as np

from ...scene import assemble as A

ON = True
MIN_ORPHANS = 3  # the dropped grupo's box holds at least this many orphan heads
PAD = 5.0  # px: a head is in the box when its centre is within the box +- PAD
MIN_IOU = 0.7  # the Grupos grupo that is the dropped one: its IoU with the dropped box
MAP_PX = 12.0  # px (0.5 staff space): a member head and a scene head are the same printed head
STEAL_FIGURAS = True  # a figura all of whose heads belong to the Grupos grupo goes into it (the figuras detector made a figura of a head whose palo it did not see: rule 5 of the user)
MIN_HEADS = 3  # a grupo is put back only with this many heads in it, in at least two members

_DETECTORS: dict = {}  # run name -> grupos.predict.Detector (CPU)
READER = None  # tests: a function (scene, img) -> the Grupos output {"grupos": [...]} instead of the network


# ------------------------------------------------------------------------------------------------------------------------------ the Grupos detector


def detector(run: str):
    from ...det.grupos import predict as GP

    if run not in _DETECTORS:
        _DETECTORS[run] = GP.Detector(GP.weights_of(run), "cpu")
    return _DETECTORS[run]


def staffs_of(scene: dict):
    """the scene's staffs (``staffs_json``: x, y of the five lines every 32 px) as the ``Staffs`` the Grupos decode takes"""
    from ...det.grupos.staffs import Staffs

    out = []
    for s in scene["staffs"]:
        ls = s["lines"]
        if not ls:
            continue
        out.append([(float(ls[0][0]), float(ls[0][1 + k]), float(ls[-1][0]), float(ls[-1][1 + k])) for k in range(5)])
    return Staffs(out)


def read_grupos(scene: dict, img: np.ndarray) -> dict:
    """the Grupos output on the línea (the run and the staffs of the scene): the same read as ``scene.Scene.detect``'s, on CPU"""
    if READER is not None:
        return READER(scene, img)
    run = (scene.get("params") or {}).get("runs", {}).get("grupos") or A.RUNS["grupos"]
    return detector(run).predict(img, staffs=staffs_of(scene))


# ------------------------------------------------------------------------------------------------------------------------------ the trigger


def _inside(c, box, pad: float = PAD) -> bool:
    return box[0] - pad <= c[0] <= box[2] + pad and box[1] - pad <= c[1] <= box[3] + pad


def triggers(scene: dict) -> list:
    """the dropped grupos (``dropped`` records, why "adorno") whose box holds >= MIN_ORPHANS orphan heads and more orphans than adorno heads"""
    out = []
    for d in scene.get("dropped", []):
        if d.get("item") != "grupo" or d.get("why") != "adorno" or not d.get("box"):
            continue
        n_orph = sum(1 for h in scene["heads"] if h["owner"] == "orphan" and _inside(A.ctr(h["box"]), d["box"]))
        n_ad = sum(1 for h in scene["heads"] if h["owner"] == "adorno" and _inside(A.ctr(h["box"]), d["box"]))
        if n_orph >= MIN_ORPHANS and n_orph > n_ad:
            out.append(d)
    return out


# ------------------------------------------------------------------------------------------------------------------------------ one grupo put back


def _map_heads(scene: dict, pg: dict):
    """-> ({member index: [scene head id]}, [skipped head boxes with the reason], [figura ids whose heads all go to the grupo]); every scene head is used once"""
    heads = scene["heads"]
    taken: dict = {}  # scene head id -> (distance, member index)
    skipped = []
    for k, m in enumerate(pg["members"]):
        for hb in m["heads"]:
            best = None
            for h in heads:
                d = A.dist(hb, h["box"])
                if d <= MAP_PX and (best is None or d < best[0]):
                    best = (d, h)
            if best is None:
                skipped.append({"box": A.rb(hb), "why": "no scene head"})
            elif best[1]["owner"] == "grupo":
                skipped.append({"box": A.rb(hb), "why": f"held by {best[1]['of']}"})
            elif best[1]["id"] not in taken or best[0] < taken[best[1]["id"]][0]:
                taken[best[1]["id"]] = (best[0], k)
    by_id = {h["id"]: h for h in heads}
    stolen = []
    if STEAL_FIGURAS:  # a figura whose heads the Grupos grupo lists all (a single faint-palo head, a chord) is one of its members' heads
        stolen = [f["id"] for f in scene["figuras"] if f["heads"] and all(i in taken for i in f["heads"])]
    for hid in list(taken):
        h = by_id[hid]
        if h["owner"] == "figura" and h["of"] not in stolen:
            skipped.append({"box": h["box"], "why": f"held by {h['of']}"})
            del taken[hid]
    members: dict = {}
    for hid, (_d, k) in taken.items():
        members.setdefault(k, []).append(hid)
    return members, skipped, stolen


def _restore_one(s: dict, d: dict, pg: dict):
    """put the predicted grupo ``pg`` back in ``s`` (changed in place). -> the change dict, or None (nothing done: ``s`` untouched)"""
    by_id = {h["id"]: h for h in s["heads"]}
    members, skipped, stolen = _map_heads(s, pg)
    mem_of = {hid: k for k, ids in members.items() for hid in ids}
    inside = set(mem_of)
    released, partial = [], set()
    for a in s["adornos"]:
        hs = [h for m in a["members"] for h in m["heads"]]
        hit = [h for h in hs if h in inside]
        if not hit:
            continue
        if len(hit) == len(hs):
            released.append(a["id"])
        else:
            partial.update(hit)  # the adorno keeps its heads
    for hid in partial:
        k = mem_of.pop(hid)
        members[k].remove(hid)
    members = {k: ids for k, ids in members.items() if ids}
    allh = [h for ids in members.values() for h in ids]
    if len(allh) < MIN_HEADS or len(members) < 2:
        return None
    fig_gone = [f for f in stolen if all(i in allh for i in next(x["heads"] for x in s["figuras"] if x["id"] == f))]  # a figura keeps its heads when one of them stayed with an adorno
    gid = f"g{1 + max([int(g['id'][1:]) for g in s['grupos'] if g['id'][1:].isdigit()] + [-1])}"
    mem = []
    for k in sorted(members, key=lambda k: A.ctr(pg["members"][k]["palo"])[0]):
        m = pg["members"][k]
        ids = sorted(members[k], key=lambda i: A.ctr(by_id[i]["box"])[1])
        mem.append({"palo": A.rb(m["palo"]), "up": m.get("up"), "tip": A.rb(m.get("tip")), "heads": ids, "left": m.get("left"), "right": m.get("right"), "figure": m.get("figure"), "score": round(float(m.get("score", pg["score"])), 4)})
    polys = [{"level": p.get("level"), "stub": bool(p.get("stub", False)), "points": [A.rb(q) for q in p["points"]]} for p in pg.get("polys", [])]
    pents = sorted({by_id[i]["pentagrama"] for i in allh if by_id[i]["pentagrama"] is not None})
    s["grupos"].append({"id": gid, "box": A.rb(pg["box"]), "score": round(float(pg["score"]), 4), "pentagramas": pents, "members": mem, "polys": polys, "restored": "adorno"})
    s["adornos"] = [a for a in s["adornos"] if a["id"] not in released]
    for f in [x for x in s["figuras"] if x["id"] in fig_gone]:
        s["dropped"].append({"detector": "scene", "item": "figura", "why": "grupo-restored", "box": f["box"], "score": f["score"]})
    s["figuras"] = [f for f in s["figuras"] if f["id"] not in fig_gone]
    for i in allh:
        h = by_id[i]
        h["owner"], h["of"], h["why"] = "grupo", gid, None
    s["orphans"] = [i for i in s["orphans"] if i not in set(allh)]
    for j, r in enumerate(s["dropped"]):
        if r is d or r == d:
            del s["dropped"][j]
            break
    return {"grupo": gid, "heads": sorted(allh, key=lambda i: int(i[1:])), "adornos_released": released, "figuras_released": fig_gone, "skipped_heads": skipped}


# ------------------------------------------------------------------------------------------------------------------------------ the step


def restore(scene: dict, img: np.ndarray):
    """-> (scene, changes): the scene with the dropped "adorno" grupos put back where most of their heads are not adorno heads; ``scene`` is never changed. ``img``: the línea's grey image (24 px per space)."""
    if not ON or not triggers(scene):
        return scene, []
    new = copy.deepcopy(scene)
    G = None
    changes, done = [], []
    for d in triggers(scene):
        if G is None:
            G = read_grupos(scene, img)
        best = None
        for g in G["grupos"]:
            v = A.iou(g["box"], d["box"])
            if best is None or v > best[0]:
                best = (v, g)
        if best is None or best[0] < MIN_IOU:
            changes.append({"grupo": None, "box": d["box"], "failed": f"no Grupos grupo with IoU >= {MIN_IOU} (best {0.0 if best is None else best[0]:.2f})"})
            continue
        r = _restore_one(new, d, best[1])
        if r is None:
            changes.append({"grupo": None, "box": d["box"], "failed": "fewer than 3 heads or 2 members left"})
            continue
        changes.append(r)
        done.append(r)
    if not done:
        return scene, changes
    new["params"] = dict(new.get("params") or {}, fix_grupos_restore=done)
    return new, changes
