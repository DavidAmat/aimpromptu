# Copied from aitu-backend/ocr/lab/granular/fix/adornos/step.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Post hoc step of 3B.4.2 (invented notas de adorno, small notes): ``apply(scene, img) -> (scene, info)`` for ``aitu_backend.ocr.granular.base4.posthoc --step``.

Three rules, each behind a switch of ``ON`` (SP = 24 px a staff space):

- ``palo``      an adorno (kind figura) whose palo is a normal unit's palo is no nota de adorno: its head goes back to a grupo member that has none (when the head is as wide as the
                grupo's heads), or the head is dropped when it stands on the palo of a normal note.
- ``chord``     a small orphan head joins the all-small unit (adorno, figura, grupo member) whose palo serves it or whose head it is stacked on.
- ``nopalo``    an adorno (kind figura) with no palo whose head stands at the head end of the palo of a grupo member that has no head (the scene's conflicts gave it to the adorno),
                and is as wide as the grupo's heads, goes back to that member (a normal note the adornos detector read as small).
- ``same_note`` a figura keeps ``same_note`` only if some head of it has a partner (beside it, same place) of the same size; a big head next to a small one is not the same note twice.

Every change is written to ``scene["params"]["fix_adornos"]`` (a list of dicts) and returned in ``info``. The input is never changed.
One rule alone: ``apply_palo``, ``apply_chord``, ``apply_same_note`` (trials), or ``apply`` with the switches of ``ON``.
"""
from __future__ import annotations

import copy
import statistics

SP = 24.0
ON = {"palo": True, "nopalo": True, "chord": True, "same_note": True}

# thresholds (px unless said)
PALO_DX = 6.0          # two palos are the same one: centres closer than this
PALO_OVERLAP = 0.3     # ... and overlap in y more than this part of the adorno's palo
W_RATIO = 0.8          # head of the adorno at least this part of the grupo's head width: the grupo's own head
Y_PAD_SP = 0.5         # adorno head within the heads' y range +- this: on the palo of a chord
TIP_SP = 1.0           # palo beyond the adorno head, toward the tip, at least this: on the palo
SERVE_DX = 7.0         # chord (i): palo centre within this of the head's edge
SERVE_PAD_SP = 0.5     # chord (i): head centre within the palo's y span +- this
STACK_DX = 0.6         # chord (ii): |dx| <= this x width, |dy| <= STACK_DY_SP
STACK_DY_SP = 1.6     # a fourth (1.5 spaces) between two heads of a chord (supervisor: 1.3 missed C4 under F4 of a grace chord, gval rachmaninoff p0008 l5 h128)
BESIDE_DX = 1.4        # chord (ii): a second beside it: |dx| <= this x width, |dy| <= BESIDE_DY_SP
BESIDE_DY_SP = 0.6
SAME_DY = 6.0          # same_note partner: |dy| <= this, 0.5 w <= |dx| <= 1.35 w
SAME_DX = (0.5, 1.35)


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _w(b):
    return b[2] - b[0]


def _union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _log(scene: dict, info: dict, entry: dict) -> None:
    scene.setdefault("params", {}).setdefault("fix_adornos", []).append(entry)
    info.setdefault(entry["rule"], []).append(entry)


# ------------------------------------------------------------------------------------------------------------------------------ R1 palo


def _normal_units(scene: dict, exclude_adorno: str):
    """-> [(palo box, up, heads ids, member or figura dict, grupo or None)] of every normal unit that has a palo"""
    out = []
    for g in scene.get("grupos", []):
        for m in g["members"]:
            if m.get("palo"):
                out.append((m["palo"], m.get("up"), m["heads"], m, g))
    H = {h["id"]: h for h in scene["heads"]}
    for f in scene.get("figuras", []):
        if f.get("palo") and f["heads"] and all(not H[i]["small"] for i in f["heads"] if i in H):
            out.append((f["palo"], f.get("up"), f["heads"], f, None))
    return out


def _drop_head(scene: dict, hid: str) -> None:
    scene["heads"] = [h for h in scene["heads"] if h["id"] != hid]
    scene["orphans"] = [o for o in scene.get("orphans", []) if o != hid]
    for key in ("puntillos", "alteraciones", "trinos"):
        for x in scene.get(key, []):
            if x.get("head") == hid:
                x["head"] = None


def _rule_palo(scene: dict, info: dict) -> None:
    H = {h["id"]: h for h in scene["heads"]}
    for a in list(scene.get("adornos", [])):
        if a.get("kind") != "figura" or len(a["members"]) != 1:
            continue
        m = a["members"][0]
        P = m.get("palo")
        if not P or len(m["heads"]) != 1 or m["heads"][0] not in H:
            continue
        hid = m["heads"][0]
        h = H[hid]
        hb = h["box"]
        px = 0.5 * (P[0] + P[2])
        plen = P[3] - P[1]
        cands = []
        for Q, up, qheads, unit, grupo in _normal_units(scene, a["id"]):
            if abs(px - 0.5 * (Q[0] + Q[2])) > PALO_DX:
                continue
            if min(P[3], Q[3]) - max(P[1], Q[1]) <= PALO_OVERLAP * plen:
                continue
            cands.append((Q, up, qheads, unit, grupo))
        # (a) a grupo member with no head: the adorno's head is its own
        act = None
        for Q, up, qheads, unit, grupo in cands:
            if grupo is not None and not qheads:
                refs = [_w(H[i]["box"]) for mm in grupo["members"] if mm is not unit for i in mm["heads"] if i in H]
                if not refs:
                    continue
                wref = statistics.median(refs)
                if _w(hb) >= W_RATIO * wref:
                    act = ("back", unit, grupo, round(_w(hb) / wref, 3))
                    break
        if act is None:
            for Q, up, qheads, unit, grupo in cands:
                if not qheads or any(i not in H or H[i]["small"] for i in qheads):
                    continue
                ys = [_c(H[i]["box"])[1] for i in qheads]
                cy = _c(hb)[1]
                lo, hi = min(ys) - Y_PAD_SP * SP, max(ys) + Y_PAD_SP * SP
                if lo <= cy <= hi:
                    act = ("drop", "inside", Q)
                    break
                if up is None:
                    continue
                if up and cy < min(ys) and cy > Q[1] and hb[1] - Q[1] >= TIP_SP * SP:
                    act = ("drop", "beyond", Q)
                    break
                if not up and cy > max(ys) and cy < Q[3] and Q[3] - hb[3] >= TIP_SP * SP:
                    act = ("drop", "beyond", Q)
                    break
        if act is None:
            continue
        dropped = scene.setdefault("dropped", [])
        adorno_item = {"detector": "fix-adornos", "item": "adorno", "box": a["box"], "score": a.get("score")}
        if act[0] == "back":
            _, unit, grupo, ratio = act
            h.update({"owner": "grupo", "of": grupo["id"], "small": False, "why": None})
            unit["heads"] = [hid]
            scene["adornos"] = [x for x in scene["adornos"] if x["id"] != a["id"]]
            dropped.append(dict(adorno_item, why="adorno-head-to-grupo"))
            _log(scene, info, {"rule": "palo", "what": "back-to-grupo", "heads": [hid], "adorno": a["id"], "grupo": grupo["id"], "w_ratio": ratio})
        else:
            _, how, Q = act
            dropped.append({"detector": "fix-adornos", "item": "head", "why": "adorno-on-palo", "box": hb, "score": h.get("score")})
            dropped.append(dict(adorno_item, why="adorno-on-palo"))
            _drop_head(scene, hid)
            scene["adornos"] = [x for x in scene["adornos"] if x["id"] != a["id"]]
            _log(scene, info, {"rule": "palo", "what": "dropped-" + how, "heads": [hid], "adorno": a["id"]})
        H = {h["id"]: h for h in scene["heads"]}


NOPALO_END_SP = 0.75   # nopalo: the head's centre within this of the head end of the member's palo
NOPALO_DX = 7.0        # ... and the palo's centre within this of the head's left or right edge


def _rule_nopalo(scene: dict, info: dict) -> None:
    H = {h["id"]: h for h in scene["heads"]}
    for a in list(scene.get("adornos", [])):
        if a.get("kind") != "figura" or len(a["members"]) != 1:
            continue
        m = a["members"][0]
        if m.get("palo") or len(m["heads"]) != 1 or m["heads"][0] not in H:
            continue
        hid = m["heads"][0]; h = H[hid]; hb = h["box"]; cx, cy = _c(hb)
        best = None
        for g in scene.get("grupos", []):
            for mm in g["members"]:
                Q = mm.get("palo")
                if mm["heads"] or not Q or mm.get("up") is None:
                    continue
                qx = 0.5 * (Q[0] + Q[2]); end = Q[3] if mm["up"] else Q[1]
                if min(abs(qx - hb[0]), abs(qx - hb[2])) > NOPALO_DX or abs(end - cy) > NOPALO_END_SP * SP:
                    continue
                refs = [_w(H[i]["box"]) for o in g["members"] if o is not mm for i in o["heads"] if i in H]
                if not refs or _w(hb) < W_RATIO * statistics.median(refs):
                    continue
                d = abs(end - cy)
                if best is None or d < best[0]:
                    best = (d, mm, g, round(_w(hb) / statistics.median(refs), 3))
        if best is None:
            continue
        _, mm, g, ratio = best
        h.update({"owner": "grupo", "of": g["id"], "small": False, "why": None})
        mm["heads"] = [hid]
        scene["adornos"] = [x for x in scene["adornos"] if x["id"] != a["id"]]
        scene.setdefault("dropped", []).append({"detector": "fix-adornos", "item": "adorno", "why": "adorno-head-to-grupo", "box": a["box"], "score": a.get("score")})
        _log(scene, info, {"rule": "nopalo", "what": "back-to-grupo", "heads": [hid], "adorno": a["id"], "grupo": g["id"], "w_ratio": ratio})


# ------------------------------------------------------------------------------------------------------------------------------ R2 chord


def _small_units(scene: dict, H: dict):
    """-> [dict(kind, owner, of, heads (the unit's own list), palo, unit (dict whose box grows), pent)] of every unit whose heads are all small (at least one)"""
    out = []

    def add(kind, owner, of, heads, palo, box_holder):
        if heads and all(i in H and H[i]["small"] for i in heads):
            out.append({"kind": kind, "owner": owner, "of": of, "heads": heads, "palo": palo, "box_holder": box_holder})

    for a in scene.get("adornos", []):
        for m in a["members"]:
            add("adorno", "adorno", a["id"], m["heads"], m.get("palo"), a)
    for f in scene.get("figuras", []):
        add("figura", "figura", f["id"], f["heads"], f.get("palo"), f)
    for g in scene.get("grupos", []):
        for m in g["members"]:
            add("grupo", "grupo", g["id"], m["heads"], m.get("palo"), g)
    return out


def _serves(hb, palo) -> bool:
    if not palo:
        return False
    px = 0.5 * (palo[0] + palo[2])
    cy = _c(hb)[1]
    return (abs(px - hb[0]) <= SERVE_DX or abs(px - hb[2]) <= SERVE_DX) and palo[1] - SERVE_PAD_SP * SP <= cy <= palo[3] + SERVE_PAD_SP * SP


def _stacked(hb, kb) -> bool:
    (hx, hy), (kx, ky) = _c(hb), _c(kb)
    w = max(_w(hb), _w(kb))
    dx, dy = abs(hx - kx), abs(hy - ky)
    if dx <= STACK_DX * w and dy <= STACK_DY_SP * SP:
        return True
    return dx <= BESIDE_DX * w and dy <= BESIDE_DY_SP * SP


def _rule_chord(scene: dict, info: dict) -> None:
    changed = True
    while changed:
        changed = False
        H = {h["id"]: h for h in scene["heads"]}
        units = _small_units(scene, H)
        for oid in list(scene.get("orphans", [])):
            h = H.get(oid)
            if h is None or not h["small"] or h.get("owner") != "orphan":
                continue
            best = None
            for u in units:
                uh = [H[i] for i in u["heads"]]
                if any(k["pentagrama"] != h["pentagrama"] for k in uh):
                    continue
                if any(k["place"] == h["place"] for k in uh):
                    continue
                cand = []
                if _serves(h["box"], u["palo"]):
                    px = 0.5 * (u["palo"][0] + u["palo"][2])
                    cand.append((min(abs(px - h["box"][0]), abs(px - h["box"][2])), "palo"))
                for k in uh:
                    if _stacked(h["box"], k["box"]):
                        (hx, hy), (kx, ky) = _c(h["box"]), _c(k["box"])
                        cand.append((((hx - kx) ** 2 + (hy - ky) ** 2) ** 0.5, "stacked"))
                d, how = min(cand) if cand else (None, None)
                if how and (best is None or d < best[0]):
                    best = (d, u, how)
            if best is None:
                continue
            _, u, how = best
            h.update({"owner": u["owner"], "of": u["of"], "why": None})
            u["heads"].append(oid)
            scene["orphans"] = [o for o in scene["orphans"] if o != oid]
            bh = u["box_holder"]
            if bh.get("box"):
                bh["box"] = _union(bh["box"], h["box"])
            _log(scene, info, {"rule": "chord", "what": "joined-" + how, "heads": [oid], "unit": u["of"], "kind": u["kind"]})
            changed = True
            break


# ------------------------------------------------------------------------------------------------------------------------------ R3 same_note


def _rule_same_note(scene: dict, info: dict) -> None:
    H = {h["id"]: h for h in scene["heads"]}
    for f in scene.get("figuras", []):
        if not f.get("same_note"):
            continue
        keep = False
        for i in f["heads"]:
            h = H.get(i)
            if h is None:
                continue
            cx, cy = _c(h["box"])
            w = _w(h["box"])
            for o in scene["heads"]:
                if o["id"] == i or o["pentagrama"] != h["pentagrama"] or o["place"] != h["place"]:
                    continue
                ox, oy = _c(o["box"])
                if abs(oy - cy) <= SAME_DY and SAME_DX[0] * w <= abs(ox - cx) <= SAME_DX[1] * w and bool(o["small"]) == bool(h["small"]):
                    keep = True
        if not keep:
            f["same_note"] = False
            _log(scene, info, {"rule": "same_note", "what": "unflagged", "heads": list(f["heads"]), "figura": f["id"]})


# ------------------------------------------------------------------------------------------------------------------------------ the step

_RULES = (("palo", _rule_palo), ("nopalo", _rule_nopalo), ("chord", _rule_chord), ("same_note", _rule_same_note))


def _run(scene: dict, on: dict):
    sc = copy.deepcopy(scene)
    info: dict = {}
    for name, fn in _RULES:
        if on.get(name):
            fn(sc, info)
    return sc, {k: v for k, v in info.items()}


def apply(scene: dict, img=None):
    """the three rules as ``ON`` says -> (scene, info); the input is not changed"""
    return _run(scene, ON)


def apply_palo(scene: dict, img=None):
    return _run(scene, {"palo": True})


def apply_nopalo(scene: dict, img=None):
    return _run(scene, {"nopalo": True})


def apply_chord(scene: dict, img=None):
    return _run(scene, {"chord": True})


def apply_same_note(scene: dict, img=None):
    return _run(scene, {"same_note": True})
