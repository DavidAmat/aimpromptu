# Copied from aitu-backend/ocr/lab/granular/fix/small/signs.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.16 the alteraciones of SMALL note heads that the scene has no sign for: a post hoc scene step ``scene JSON in -> scene JSON out``.

The alteraciones network was trained on normal-size signs; the sign of a small note (a run of small notes, a nota de adorno, a worn print) is 0.6 to 0.75 of the normal size and the detector drops it by its size
rule or does not see it at all. ``fix.signs.small`` (3B.4.13) reads again only the boxes the detector dropped by size; this step looks at every small head instead:

1. candidates: a small head (``fix.small.size.measure`` says small, or the scene's ``small`` flag, or a head of an ``adornos`` member; heads of small staffs are left out) that no alteración of the scene points to
   (``head``) and with no alteración box in the zone just left of it at its height (the box's right edge ``Cfg.gap[0]`` to ``Cfg.gap[1]`` spaces left of the head's left edge, the head's centre within the box's
   height plus ``Cfg.dy`` spaces);
2. tiles: the candidates of one pentagrama that stand near each other share a tile (one network read per tile and zoom, not per head);
3. the network reads the tile enlarged ``Cfg.zooms`` times; the detections are boxes back in the línea's pixels; a detection that stands in a candidate's zone belongs to that candidate (the nearest if several
   stand there; a detection serves one head); the detections of one place are clustered across the zooms; ``small.choose`` takes the kind (best summed score; ``Cfg.min_score`` / ``Cfg.votes`` / ``Cfg.vote_score``);
4. ``small.check``: the rules of the detector but size, the small size range (``Cfg.size_lo`` / ``width_lo`` / ``size_hi``), not on an armadura, not a duplicate of a kept sign.

An accepted sign goes into ``scene["alteraciones"]`` ({id, box, kind, small: true, parens, pentagrama, place (the head's), head, score, ``restored: "small-zoom"``}) and out of ``dropped`` when the detector had it
there. Every decision (accepted, refused with the reason) is written to ``scene["params"]["small_signs"]``. The truth is never read. ``ON = False`` / ``on=False`` returns an identical copy; the input is never changed.

    step(scene, img) -> (scene, info)       # ``scene8.run8 --step aitu_backend.ocr.granular.fix.small.signs:step``
    step_off(scene, img)                    # the switch off
    step_zoom4 / step_votes1                # the variants of the measure
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace

import cv2

from ..signs import small as SM

ON = True
SP = 24.0
DEVICE = SM.DEVICE


@dataclass(frozen=True)
class Cfg:
    gap: tuple = (-0.3, 1.6)  # the box's right edge to the head's left edge, spaces: where the sign of a small note stands
    dy: float = 0.3  # the head's centre within the box's height, plus this much (spaces) a side
    zooms: tuple = (1.35, 1.7, 2.0)
    min_score: float = 0.6
    votes: int = 1  # 3B.4.16: votes=1 adds #B5 of liszt rhapsodies_ii p0012 l5 c1 (right), no wrong sign on the three sets, no extra time
    vote_score: float = 0.3
    size_lo: float = 0.5
    width_lo: float = 0.8
    size_hi: float = 1.05
    tile_left: float = 4.0  # a tile reaches this far (spaces) left of the zone's far edge, right of the head, up and down of the head's centre
    tile_right: float = 2.0
    tile_v: float = 4.0
    max_w: float = 16.0  # the largest tile (spaces) before the candidates are split into two
    max_h: float = 14.0
    min_read: float = 0.05  # the detections below this score are not kept
    on: bool = True


CFG = Cfg()


# ------------------------------------------------------------------------------------------------------------------------------ candidates


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def small_heads(scene: dict) -> set:
    """ids of the heads that are small: ``size.measure`` (heads of small staffs left out), the scene's flag, the heads of an adorno"""
    from . import size as SZ

    rows = SZ.measure(scene)
    out = {hid for hid, r in rows.items() if r["small"]}
    out |= {h["id"] for h in scene.get("heads", []) if h.get("small") or h.get("owner") == "adorno"}
    out |= SZ._adorno_ids(scene)
    skip = {hid for hid, r in rows.items() if r["skip"]}
    return out - skip


def in_zone(box, head_box, cfg: Cfg = CFG) -> bool:
    """the box stands in the zone left of the head at its height"""
    gap = (head_box[0] - box[2]) / SP
    hy = _c(head_box)[1]
    return cfg.gap[0] <= gap <= cfg.gap[1] and box[1] - cfg.dy * SP <= hy <= box[3] + cfg.dy * SP


def candidates(scene: dict, cfg: Cfg = CFG) -> list:
    """small heads that no alteración points to and that have no alteración in the zone left of them: [{"head", "box", "pent"}], by x"""
    kept = [a for a in scene.get("alteraciones") or [] if a.get("box")]
    signed = {str(a.get("head")) for a in kept if a.get("head") is not None}
    small = small_heads(scene)
    out = []
    for h in scene.get("heads") or []:
        if h["id"] not in small or str(h["id"]) in signed:
            continue
        if any(a.get("pentagrama") in (None, h.get("pentagrama")) and in_zone(a["box"], h["box"], cfg) for a in kept):
            continue
        out.append({"head": h["id"], "box": [float(v) for v in h["box"]], "pent": h.get("pentagrama")})
    return sorted(out, key=lambda c: (c["pent"] if c["pent"] is not None else -1, c["box"][0], c["box"][1]))


def tiles(cands: list, W: int, H: int, cfg: Cfg = CFG) -> list:
    """[{"box": [x0, y0, x1, y1] ints, "cands": [...]}]: neighbouring candidates of one pentagrama share a tile"""
    out: list = []

    def region(c):
        b = c["box"]
        cy = _c(b)[1]
        return [b[0] - (cfg.gap[1] + cfg.tile_left) * SP, cy - cfg.tile_v * SP, b[2] + cfg.tile_right * SP, cy + cfg.tile_v * SP]

    for c in cands:
        r = region(c)
        if out and out[-1]["pent"] == c["pent"]:
            t = out[-1]["region"]
            u = [min(t[0], r[0]), min(t[1], r[1]), max(t[2], r[2]), max(t[3], r[3])]
            if (u[2] - u[0]) <= cfg.max_w * SP and (u[3] - u[1]) <= cfg.max_h * SP:
                out[-1]["region"] = u
                out[-1]["cands"].append(c)
                continue
        out.append({"pent": c["pent"], "region": r, "cands": [c]})
    res = []
    for t in out:
        x0, y0, x1, y1 = t["region"]
        res.append({"box": [int(max(0, x0)), int(max(0, y0)), int(min(W, x1)), int(min(H, y1))], "cands": t["cands"]})
    return res


# ------------------------------------------------------------------------------------------------------------------------------ the network on a tile


def read_region(img, box, run: str, cfg: Cfg = CFG) -> list:
    """every detection of the network on the region at every zoom: [{"zoom", "kind", "score", "box"}] (box in the image's pixels)"""
    from ...det.alteraciones import predict as P

    x0, y0, x1, y1 = box
    tile = img[y0:y1, x0:x1]
    if tile.size == 0:
        return []
    net, out = SM._net(run), []
    for z in cfg.zooms:
        big = cv2.resize(tile, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC) if z != 1.0 else tile
        for q in P.predict_maps(net, big, DEVICE, 6_000_000, False, cfg.min_read):
            if q["cls"] >= 5:
                continue
            qb = [q["box"][0] / z + x0, q["box"][1] / z + y0, q["box"][2] / z + x0, q["box"][3] / z + y0]
            out.append({"zoom": z, "kind": P.KIND_OF[q["cls"]], "score": float(q["score"]), "box": qb})
    return out


def clusters(reads: list) -> list:
    """the detections of one place across the zooms and kinds: lists of reads, the best score first (a read joins a cluster when it overlaps the cluster's best read)"""
    from ...det.alteraciones import rules as R

    cl: list = []
    for r in sorted(reads, key=lambda r: -r["score"]):
        for c in cl:
            b = c[0]["box"]
            if R.iou(r["box"], b) >= 0.3 or R.inside(r["box"], b) >= 0.5 or R.inside(b, r["box"]) >= 0.5:
                c.append(r)
                break
        else:
            cl.append([r])
    return cl


def _cost(box, head_box) -> float:
    """how well a box stands left of a head: the gap from 0.35 spaces, the vertical offset (spaces)"""
    gap = (head_box[0] - box[2]) / SP
    return abs(gap - 0.35) + abs(_c(box)[1] - _c(head_box)[1]) / SP * 0.5


def assign(cl: list, cands: list, cfg: Cfg = CFG):
    """the candidate a cluster belongs to: the one whose zone holds the cluster's best box, the nearest; None when no zone does"""
    b = cl[0]["box"]
    near = [(_cost(b, c["box"]), c["head"]) for c in cands if in_zone(b, c["box"], cfg)]
    return min(near)[1] if near else None


# ------------------------------------------------------------------------------------------------------------------------------ the step


def apply(scene: dict, img, on: bool | None = None, cfg: Cfg | None = None) -> tuple[dict, dict]:
    """-> (new scene, info). The input is never changed; off: an identical copy."""
    cfg = cfg or CFG
    new = copy.deepcopy(scene)
    if not (ON if on is None else on) or not cfg.on or img is None or not new.get("staffs"):
        return new, {}
    cands = candidates(new, cfg)
    if not cands:
        return new, {}
    from ...det.alteraciones import rules as R
    from ... import tiles as T

    H, W = img.shape
    staffs = SM._staffs(new, W)
    if not staffs:
        return new, {}
    run = ((new.get("params") or {}).get("runs") or {}).get("alteraciones") or SM.WEIGHTS
    nl, _, _, lw = R.nl_of(img, staffs)
    arm = []
    for a in new.get("armaduras") or []:
        arm.append({"box": a["box"]})
        arm += [{"box": s["box"]} for s in a.get("signs") or []]
    kept = [a for a in new.get("alteraciones") or [] if a.get("box")]
    n_id = 1 + max([int(str(a["id"])[2:]) for a in kept if str(a.get("id", "")).startswith("al") and str(a["id"])[2:].isdigit()] + [-1])
    heads = {h["id"]: h for h in new.get("heads") or []}
    log: dict = {}
    accepted = []
    for t in tiles(cands, W, H, cfg):
        reads = read_region(img, t["box"], run, cfg)
        mine: dict = {c["head"]: [] for c in t["cands"]}
        for cl in clusters(reads):
            hid = assign(cl, t["cands"], cfg)
            if hid is not None:
                mine[hid].append(cl)
        for c in t["cands"]:
            entry = {"head": c["head"], "tile": t["box"], "reads": len(reads), "clusters": len(mine[c["head"]])}
            log[c["head"]] = entry
            if not mine[c["head"]]:
                entry["result"] = "no-detection"
                continue
            why_all = []
            for cl in mine[c["head"]]:  # the best cluster that passes
                ch = SM.choose(cl, cfg)
                if ch is None:
                    top = cl[0]
                    why_all.append(f"no-kind({top['kind']} {top['score']:.2f})")
                    continue
                kind, score, box, votes = ch
                why, it = SM.check(box, kind, staffs, nl, H, W, kept, arm, cfg)
                if why is not None:
                    why_all.append(f"rule:{why}({kind} {score:.2f})")
                    continue
                if not in_zone(it["box"], c["box"], cfg):
                    why_all.append(f"zone({kind} {score:.2f})")
                    continue
                try:
                    parens = bool(T.parentheses_around(nl, [int(v) for v in it["box"]], lw))
                except Exception:
                    parens = False
                hd = heads[c["head"]]
                sign = {"id": f"al{n_id}", "box": [round(v, 1) for v in it["box"]], "kind": kind, "small": True, "parens": parens, "pentagrama": it["pentagrama"],
                        "place": hd.get("place", it["place"]), "head": c["head"], "score": round(score, 4), "restored": "small-zoom"}
                n_id += 1
                kept.append(sign)
                accepted.append(sign)
                entry.update({"result": "accepted", "id": sign["id"], "kind": kind, "score": round(score, 4), "votes": votes, "sign_box": sign["box"]})
                break
            else:
                entry["result"] = "refused"
                entry["why"] = why_all
    new.setdefault("params", {})["small_signs"] = [log[c["head"]] for c in cands if c["head"] in log]
    if accepted:
        new["alteraciones"] = list(new.get("alteraciones") or []) + accepted
        gone = []
        for i, d in enumerate(new.get("dropped") or []):
            if d.get("detector") == "alteraciones" and d.get("box") and any(R.iou(d["box"], s["box"]) >= 0.3 or R.inside(d["box"], s["box"]) >= 0.5 or R.inside(s["box"], d["box"]) >= 0.5 for s in accepted):
                gone.append(i)
        if gone:
            new["dropped"] = [d for i, d in enumerate(new["dropped"]) if i not in set(gone)]
    return new, {"candidates": len(cands), "accepted": [{"head": s["head"], "kind": s["kind"], "score": s["score"], "box": s["box"]} for s in accepted],
                 "refused": [{"head": h, "result": e.get("result"), "why": e.get("why")} for h, e in log.items() if e.get("result") != "accepted"]}


def step(scene: dict, img=None):
    return apply(scene, img)


def step_off(scene: dict, img=None):
    return apply(scene, img, on=False)


def step_zoom4(scene: dict, img=None):
    return apply(scene, img, cfg=replace(CFG, zooms=(1.35, 1.7, 2.0, 2.4)))


def step_votes1(scene: dict, img=None):
    return apply(scene, img, cfg=replace(CFG, votes=1))
