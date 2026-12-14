# Copied from aitu-backend/ocr/lab/granular/fix/signs/small.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.13 the alteraciones of small notes that the alteraciones detector found but dropped by its size rule: a post hoc step ``scene JSON in -> scene JSON out``.

``det/alteraciones/rules.check_one`` drops a sign whose box is outside ``SIZE[kind]`` (the sizes of a NORMAL sign, ``why: "size"``); a sign of a cadenza or of a run of small heads (0.6 to 0.75 of the normal
size) is dropped by it, with no kind (``scene["dropped"]``: ``{"detector": "alteraciones", "item": "alteracion", "why": "size", "box", "score"}``). The detector's second pass (the image enlarged 1.35 times) rescues
only the ones a few px short. This step reads every such box again:

1. candidates: a ``size``-dropped box of the alteraciones detector that stands just left of a head of the scene (gap from the box's right edge to the head's left edge from ``Cfg.gap[0]`` to ``Cfg.gap[1]``
   spaces; the head's centre within the box's height, ``Cfg.dy`` spaces of slack) in the same pentagrama, that no kept alteración of the scene touches (a stem beside a kept sign is no second sign), and whose head has no sign of the scene yet. One candidate
   a head (the best score);
2. its kind: the alteraciones network (``det/alteraciones/predict``, the weights the scene was made with, CPU) runs again on a tile around the box enlarged ``Cfg.zooms`` times (the network was trained on
   normal signs: a small one is seen better enlarged); each zoom gives the candidates that stand on the box (``iou`` / ``inside``), boxes back in the line's pixels. The kind with the best summed score wins;
   it is accepted when its best score is at least ``Cfg.min_score`` and at least ``Cfg.votes`` zooms give it a score of ``Cfg.vote_score`` or more;
3. the sign must pass every rule of ``rules.check_one`` but ``size`` (empty, not-tight, place, leaves-pentagrama...), fit ``SIZE[kind]`` scaled for a small sign (``Cfg.size_lo`` of the smallest normal height and ``Cfg.width_lo`` of the smallest normal width, up to
   the normal range), not stand on an armadura and not be a duplicate of a kept sign.

An accepted sign goes into ``scene["alteraciones"]`` ({id, box, kind, small: true, parens, pentagrama, place, head, score, ``restored: "small-size"``}) and out of ``dropped``. Every decision is written to
``scene["params"]["signs_small"]`` and returned in ``info``. The truth is never read. ``ON = False`` (or ``on=False``) returns the scene unchanged; the input is never changed.

    from aitu_backend.ocr.granular.fix.signs import small
    new, info = small.apply(scene, img)       # ``scene7.run7 --step aitu_backend.ocr.granular.fix.signs.small:apply``
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

import cv2
import numpy as np

ON = True
SP = 24.0
WEIGHTS = "r2"  # the run of the scene's own detector; ``scene["params"]["runs"]["alteraciones"]`` wins when it names one
DEVICE = "cpu"


@dataclass(frozen=True)
class Cfg:
    gap: tuple = (-0.3, 1.5)  # gap (spaces) from the box's right edge to the head's left edge
    dy: float = 0.3  # the head's centre within the box's height, plus this much (spaces) a side
    min_drop_score: float = 0.05  # a dropped box below this score is not read again
    zooms: tuple = (1.35, 1.7, 2.0)  # the tile is read enlarged by each of these (the first pass at 1.0 is the detector's own: its small signs are dropped)
    tile: tuple = (5.0, 4.0)  # the tile reaches this far (spaces) right / left and up / down of the box
    min_score: float = 0.6  # the best score of the kind over the zooms
    votes: int = 2  # zooms that give the kind at least ``vote_score``
    vote_score: float = 0.3
    size_lo: float = 0.5  # a small sign is at least this part of the height of the smallest normal one (a sign of small print is 0.6 to 0.75 of the normal height)
    width_lo: float = 0.8  # and at least this part of its width (a stem next to a head is 0.2 to 0.3 spaces wide: a sign is not thinner than the print makes it)
    size_hi: float = 1.05  # and at most this part of the largest normal one
    on: bool = True


CFG = Cfg()

_NET: dict = {}


def _net(run: str):
    if run not in _NET:
        from ...det.alteraciones import predict as P

        _NET[run] = P.load(run, DEVICE)
    return _NET[run]


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _staffs(scene: dict, W: int):
    from ...scene.ledger_posthoc import staffs_of

    return staffs_of(scene, W)


# ------------------------------------------------------------------------------------------------------------------------------ candidates


def candidates(scene: dict, staffs: list, cfg: Cfg = CFG) -> list:
    """[{"drop": index in scene["dropped"], "box", "score", "head": id, "pent"}]: the ``size``-dropped boxes that stand just left of a head, the best a head, in the dropped list's order"""
    kept = scene.get("alteraciones") or []
    heads = scene.get("heads") or []
    signed = {str(a.get("head")) for a in kept if a.get("head") is not None}
    from ...det.alteraciones import rules as R

    best: dict = {}
    for i, d in enumerate(scene.get("dropped") or []):
        if d.get("detector") != "alteraciones" or d.get("item") != "alteracion" or d.get("why") != "size" or not d.get("box"):
            continue
        b = [float(v) for v in d["box"]]
        sc = float(d.get("score") or 0.0)
        if sc < cfg.min_drop_score:
            continue
        cx, cy = _c(b)
        pent = R.pent_of(staffs, cx, cy) if staffs else None
        if pent is None:
            continue
        if any(R.iou(b, a["box"]) > 0.1 or R.inside(b, a["box"]) > 0.3 or _inter(b, a["box"]) > 0 for a in kept if a.get("box")):
            continue
        near = []
        for h in heads:
            if h.get("pentagrama") != pent or str(h["id"]) in signed:
                continue
            gap = (h["box"][0] - b[2]) / SP
            hy = _c(h["box"])[1]
            if cfg.gap[0] <= gap <= cfg.gap[1] and b[1] - cfg.dy * SP <= hy <= b[3] + cfg.dy * SP:
                near.append((abs(gap - 0.3), h["id"]))
        if not near:
            continue
        hid = min(near)[1]
        if hid not in best or sc > best[hid]["score"]:
            best[hid] = {"drop": i, "box": b, "score": sc, "head": hid, "pent": pent}
    return sorted(best.values(), key=lambda c: c["drop"])


# ------------------------------------------------------------------------------------------------------------------------------ the network on a tile


def read_tile(img, box, run: str, cfg: Cfg = CFG) -> list:
    """the candidates of the alteraciones network on the box, at every zoom: [{"zoom", "kind", "score", "box"}] (box in the image's pixels)"""
    from ...det.alteraciones import predict as P
    from ...det.alteraciones import rules as R

    H, W = img.shape
    px, py = cfg.tile[0] * SP, cfg.tile[1] * SP
    x0, y0, x1, y1 = int(max(0, box[0] - px)), int(max(0, box[1] - py)), int(min(W, box[2] + px)), int(min(H, box[3] + py))
    tile = img[y0:y1, x0:x1]
    net, out = _net(run), []
    for z in cfg.zooms:
        big = cv2.resize(tile, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC) if z != 1.0 else tile
        for q in P.predict_maps(net, big, DEVICE, 6_000_000, False, 0.05):
            if q["cls"] >= 5:
                continue
            qb = [q["box"][0] / z + x0, q["box"][1] / z + y0, q["box"][2] / z + x0, q["box"][3] / z + y0]
            if R.iou(qb, box) >= 0.3 or R.inside(qb, box) >= 0.5 or R.inside(box, qb) >= 0.5:
                out.append({"zoom": z, "kind": P.KIND_OF[q["cls"]], "score": float(q["score"]), "box": qb})
    return out


def choose(reads: list, cfg: Cfg = CFG):
    """(kind, score, box, votes) of the kind with the best summed score over the zooms that passes ``min_score`` and ``votes``; the box and the score are the best candidate's. None when no kind does."""
    by: dict = {}
    for r in reads:
        by.setdefault(r["kind"], []).append(r)
    best = None
    for kind, rs in by.items():
        top = {}
        for r in rs:  # one candidate a zoom: the best
            if r["zoom"] not in top or r["score"] > top[r["zoom"]]["score"]:
                top[r["zoom"]] = r
        tot = sum(r["score"] for r in top.values())
        mx = max(top.values(), key=lambda r: r["score"])
        votes = sum(1 for r in top.values() if r["score"] >= cfg.vote_score)
        if mx["score"] >= cfg.min_score and votes >= cfg.votes and (best is None or tot > best[4]):
            best = (kind, mx["score"], mx["box"], votes, tot)
    return best[:4] if best else None


# ------------------------------------------------------------------------------------------------------------------------------ rules of the restored sign


def fits(box, kind: str, sp: float, cfg: Cfg = CFG) -> bool:
    from ...det.alteraciones import rules as R

    w0, w1, h0, h1 = R.SIZE[kind]
    w, h = (box[2] - box[0]) / sp, (box[3] - box[1]) / sp
    return w0 * cfg.width_lo <= w <= w1 * cfg.size_hi and h0 * cfg.size_lo <= h <= h1 * cfg.size_hi


def check(box, kind: str, staffs: list, nl, H: int, W: int, kept: list, arm: list, cfg: Cfg = CFG):
    """(why, item): why = None when the sign passes (the rules of ``check_one`` but ``size``, the small size range, armadura, duplicates), else the rule; item = the checked sign's fields"""
    from ...det.alteraciones import rules as R

    bx = [float(v) for v in box]
    tb = R.tight_box(nl, bx)
    if tb is None:
        return "empty", None
    if max(tb[0] - bx[0], tb[1] - bx[1], bx[2] - tb[2], bx[3] - tb[3]) > 3.0:
        bx = [float(v) for v in tb]
    pent, place = R.place_of(bx, kind, staffs)
    it = {"box": bx, "kind": kind, "pentagrama": pent, "place": place}
    v = [r for r in R.check_one(it, nl, staffs, H, W) if r != "size"]
    if v:
        return v[0], it
    sp = max(8.0, staffs[pent].sp(0.5 * (bx[0] + bx[2])))
    if not fits(bx, kind, sp, cfg):
        return "size", it
    if any(R.iou(bx, a["box"]) >= 0.3 or R.inside(bx, a["box"]) >= 0.5 for a in arm):
        return "on-armadura", it
    for q in kept:
        if R.iou(bx, q["box"]) > 0.3 or (R.inside(bx, q["box"]) > 0.6 and kind == q.get("kind")):
            return "duplicate", it
        if (R.inside(q["box"], bx) >= 0.6 and R.area(bx) > R.area(q["box"])) or (R.inside(bx, q["box"]) >= 0.6 and R.area(q["box"]) >= R.area(bx)):
            return "two-signs", it
    return None, it


# ------------------------------------------------------------------------------------------------------------------------------ the step


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg = CFG) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed."""
    if not (ON if on is None else on) or not cfg.on or img is None:
        return scene, {}
    H, W = img.shape
    staffs = _staffs(scene, W) if scene.get("staffs") else []
    if not staffs:
        return scene, {}
    cands = candidates(scene, staffs, cfg)
    if not cands:
        return scene, {}
    from ...det.alteraciones import rules as R
    from ... import tiles as T

    run = ((scene.get("params") or {}).get("runs") or {}).get("alteraciones") or WEIGHTS
    nl, _, _, lw = R.nl_of(img, staffs)
    arm = []
    for a in scene.get("armaduras") or []:
        arm.append({"box": a["box"]})
        arm += [{"box": s["box"]} for s in a.get("signs") or []]
    new = copy.deepcopy(scene)
    kept = [a for a in new.get("alteraciones") or [] if a.get("box")]
    n_id = 1 + max([int(str(a["id"])[2:]) for a in kept if str(a.get("id", "")).startswith("al") and str(a["id"])[2:].isdigit()] + [-1])
    log, gone = [], set()
    for c in cands:
        reads = read_tile(img, c["box"], run, cfg)
        entry = {"drop": c["drop"], "box": [round(v, 1) for v in c["box"]], "drop_score": round(c["score"], 4), "head": c["head"],
                 "reads": [{"zoom": r["zoom"], "kind": r["kind"], "score": round(r["score"], 3)} for r in reads]}
        ch = choose(reads, cfg)
        if ch is None:
            entry["result"] = "no-kind"
            log.append(entry)
            continue
        kind, score, box, votes = ch
        why, it = check(box, kind, staffs, nl, H, W, kept, arm, cfg)
        entry.update({"kind": kind, "score": round(score, 4), "votes": votes})
        if why is not None:
            entry["result"] = "rule:" + why
            log.append(entry)
            continue
        try:
            parens = bool(T.parentheses_around(nl, [int(v) for v in it["box"]], lw))
        except Exception:
            parens = False
        sign = {"id": f"al{n_id}", "box": [round(v, 1) for v in it["box"]], "kind": kind, "small": True, "parens": parens, "pentagrama": it["pentagrama"], "place": it["place"], "head": c["head"],
                "score": round(score, 4), "restored": "small-size"}
        n_id += 1
        new["alteraciones"].append(sign)
        kept.append(sign)
        gone.add(c["drop"])
        entry.update({"result": "restored", "id": sign["id"], "sign_box": sign["box"], "place": sign["place"]})
        log.append(entry)
    if not gone:
        return scene, {"read": log}
    new["dropped"] = [d for i, d in enumerate(new["dropped"]) if i not in gone]
    new.setdefault("params", {})["signs_small"] = log
    return new, {"restored": [e for e in log if e["result"] == "restored"], "read": [e for e in log if e["result"] != "restored"]}
