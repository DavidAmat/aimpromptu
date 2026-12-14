# Copied from aitu-backend/ocr/lab/granular/fix/adornos/zoom.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Post hoc step of 3B.4.9 (notas de adorno with zoom): the small notes of a línea are read again on enlarged tiles with the notas de adorno detector and the scene's adornos are fixed from that read.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m aitu_backend.ocr.granular.fix.adornos.zoom --scene <línea json> [--out <json>]

``step(scene, img) -> (scene, info)`` is the form of ``base4.posthoc --step aitu_backend.ocr.granular.fix.adornos.zoom:step``; ``apply_to_scene(scene, img, det=None, on=True)`` takes the detector.

1. seeds: heads with ``small`` or owner adorno, on a staff that is not small. Parts: seeds by x, one part while the gap to the part's right edge is <= ``gap_sp`` spaces; the tile of a part is its x range
   +- ``pad_sp`` spaces, the full height of the línea.
2. each part is read on its tile at every scale of ``scales`` (``det.scale``) with ``force_small`` = the seeds' boxes (the adornos in time are left out). Every head of a read is matched to the nearest head of the
   scene (centres within ``match_px``); one that matches none is only counted (``new_heads``).
3. one read is chosen per part (``choose``: "cover" = the read whose adornos hold most seeds, ties by ``pref``; a number: that scale). For each adorno U of it, H = the scene heads of its members; U is skipped
   (and logged) if a member has no scene head, a head of H is neither small nor an adorno head, or a head of H belongs to a normal grupo. O = the units that own H. Then one of
   - figure   (``figure``) O is one adorno with exactly U's heads and members: the members whose figure differs get U's figure, ganchos, left, right (a figura adorno takes U's slash);
   - merge    (``merge``)  U has >= 2 members and O >= 2 units, each figura / adorno of O has all its heads in H: a new adorno grupo from U replaces them;
   - convert  (``convert``) U has one member, O is one figura with exactly H or only orphans, and ``min_votes`` reads hold these heads in an adorno: a new adorno figura from U replaces them;
   - otherwise U is skipped.
   ``place`` (off): a head whose place is the same at every scale and 1 off from the scene's gets it.
   Guards (supervisor, from the gval / gtrain cases; each a CFG key): ``figure_votes`` (2 reads give the new figure / slash), ``figure_up_only`` (a figure only gets more ganchos / líneas gruesas),
   ``gancho_native`` (a figura's new figure also read at 1.35, the tip network's own scale), ``convert_up`` (a converted figura has its palo up), ``cue_sp`` (no convert / merge next to another
   small note that is not an adorno: a cue passage in time).
4. ``fill``: a small head of an adorno chord that no network found (a filled head-sized ellipse on the chord's column at a free place 2+ places from its heads, ink >= ``fill_min``) is added.
Every change is written to ``scene["params"]["adornozoom"]``. The input is never changed; with ``ON = False`` or no seed the output equals the input and the detector is not loaded.
"""
from __future__ import annotations

import copy
import json
import os
import time
from collections import Counter

import numpy as np

from ...scene import reuse as RE

SP = 24.0
ON = True
CFG: dict = {
    "scales": (1.35, 1.7, 2.0), "pref": (1.7, 2.0, 1.35), "gap_sp": 3.0, "pad_sp": 4.0, "match_px": 7.0, "choose": "cover",
    "convert": True, "merge": True, "figure": True, "place": False, "min_votes": 1,
    "convert_up": True,   # (supervisor) a new adorno figura has its palo up: in the truths 3 of 158 adorno figuras have a palo down (a small cue note with a palo down was taken: gval schumman pw2 p0149 l1 h7)
    "figure_votes": 2,    # (supervisor) a member's figure changes only when at least this many reads (scales) give the new figure to a member with the same heads (one read alone made gtrain liszt
                          # p0079 l3 64 -> 32 and schubert 8 -> 16)
    "figure_up_only": True,  # (supervisor) the zoom only adds ganchos / líneas gruesas (what 1x misses): a shorter figure is never made longer (32 -> 16 on merged beam blobs, gval mozart sonatas
                             # p0066 l7, debussy p0103 l5; 64 -> 32 on gtrain liszt rhapsodies p0079 l3)
    "gancho_native": 1.35,   # (supervisor) the figure of an adorno figura (its ganchos, read by the tip network trained on images enlarged 1.35) changes only when the read at this scale
                             # gives it too: at 1.7 / 2.0 the tip network reads the loop of one gancho as two (gtrain schubert sonatas p0190 l4, impromptus p0046 l1: 8 -> 16); None = off
    "fill": True,         # (supervisor) a small head of an adorno chord that no network found: a filled ellipse of the chord's head size on its palo's column, at a free place 2+ places from its heads
    "fill_min": 0.85,     # ... ink fill at least this (gval liszt rhapsodies_ii p0014 l6: the C4 on a ledger line 0.91; the next best on gval / gtrain / pdev, a staff line crossed by a palo, 0.76)
    "cue_sp": 5.0,        # (supervisor) convert / merge only where no other small note that is not an adorno stands within this many spaces in the same pentagrama: a small note among small notes is a cue
                          # passage in time (gval schumman pw2 p0138 l5 "Tutti": h11 h12 taken as adornos); 0 = off
}
GANCHOS = {4: 0, 8: 1, 16: 2, 32: 3, 64: 4}


def _fix(v):
    return tuple(v) if isinstance(v, list) else v


def configure(**kw) -> dict:
    """override ``CFG`` keys (a list becomes a tuple); an unknown key is an error"""
    for k, v in kw.items():
        if k not in CFG:
            raise KeyError(f"unknown adornozoom setting {k}")
        CFG[k] = _fix(v)
    return CFG


if os.environ.get("ADORNOZOOM_CFG"):
    configure(**json.loads(os.environ["ADORNOZOOM_CFG"]))


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _union(bs):
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


def _shift(b, x0):
    return None if b is None else [round(b[0] + x0, 1), round(b[1], 1), round(b[2] + x0, 1), round(b[3], 1)]


# ------------------------------------------------------------------------------------------------------------------------------ seeds, parts

def _staff_small(scene: dict, pent) -> bool:
    if pent is None:
        return False
    for st in scene.get("staffs", []):
        if st.get("index") == pent:
            return bool(st.get("small"))
    sts = scene.get("staffs", [])
    return bool(sts[pent].get("small")) if isinstance(pent, int) and 0 <= pent < len(sts) else False


def seeds_of(scene: dict) -> list[dict]:
    """the small / adorno heads on a normal staff, by x"""
    out = [h for h in scene["heads"] if (h.get("small") or h.get("owner") == "adorno") and not _staff_small(scene, h.get("pentagrama"))]
    return sorted(out, key=lambda h: h["box"][0])


def parts_of(seeds: list[dict], W: int, cfg: dict) -> list[dict]:
    """[{"x0", "x1" (tile columns, ints), "seeds": [head dicts]}]"""
    raw: list[list] = []
    for h in seeds:
        if raw and h["box"][0] - raw[-1][1] <= cfg["gap_sp"] * SP:
            raw[-1][1] = max(raw[-1][1], h["box"][2])
            raw[-1][2].append(h)
        else:
            raw.append([h["box"][0], h["box"][2], [h]])
    pad = cfg["pad_sp"] * SP
    return [{"x0": int(max(0, np.floor(a - pad))), "x1": int(min(W, np.ceil(b + pad))), "seeds": hs} for a, b, hs in raw]


# ------------------------------------------------------------------------------------------------------------------------------ one read

def _match(zb: list, heads: list[dict], px: float):
    """the id of the nearest scene head whose centre is within px (both axes) of the centre of the zoom head box ``zb``, or None"""
    zx, zy = _c(zb)
    best = None
    for h in heads:
        hx, hy = _c(h["box"])
        dx, dy = abs(hx - zx), abs(hy - zy)
        if dx <= px and dy <= px:
            d = dx * dx + dy * dy
            if best is None or d < best[0]:
                best = (d, h["id"])
    return best[1] if best else None


def read_part(img, staffs, part: dict, det, scales, heads: list[dict], cfg: dict) -> dict:
    """{scale: [adorno dicts in línea pixels, each with ``hids`` (per member the matched scene head id or None for each head) and ``new`` (heads matched to none)]}"""
    from ..zoom.tiles import cut_staffs

    a, b = part["x0"], part["x1"]
    tile = np.ascontiguousarray(img[:, a:b])
    st = cut_staffs(staffs, a, b)
    fs = [[h["box"][0] - a, h["box"][1], h["box"][2] - a, h["box"][3]] for h in part["seeds"]]
    old = getattr(det, "scale", None)
    reads: dict = {}
    G0 = RE.tile_G0(det, tile, st) if len(scales) > 1 else None  # the native-scale Grupos read of the tile is the same at every scale: once (``scene.reuse``)
    try:
        for k, s in enumerate(scales):
            det.scale = s
            kw = {} if G0 is None else {"G0": G0 if k == len(scales) - 1 else RE.copy_of(G0)}
            r = det.detect(tile, st, F0={"figuras": []}, force_small=fs, **kw)
            out = []
            for ad in r["adornos"]:
                if ad.get("in_time"):
                    continue
                mem = []
                for m in ad["members"]:
                    hb = [_shift(h["box"], a) for h in m["heads"]]
                    mem.append({**m, "heads": [{"box": bb, "place": h.get("place")} for bb, h in zip(hb, m["heads"])], "palo": _shift(m.get("palo"), a),
                                "hids": [_match(bb, heads, cfg["match_px"]) for bb in hb]})
                polys = [{"level": p.get("level", 1), "stub": p.get("stub", False), "points": [[round(q[0] + a, 1), round(q[1], 1)] for q in p["points"]]} for p in ad.get("polys", [])]
                out.append({**ad, "box": _shift(ad["box"], a), "members": mem, "polys": polys})
            reads[s] = out
    finally:
        if old is not None:
            det.scale = old
    return reads


def _hids(ad: dict) -> set:
    return {i for m in ad["members"] for i in m["hids"] if i is not None}


def choose_read(reads: dict, seed_ids: set, cfg: dict):
    """(scale, {scale: seeds covered})"""
    cover = {s: len(seed_ids & {i for ad in r for i in _hids(ad)}) for s, r in reads.items()}
    if cfg["choose"] != "cover":
        return float(cfg["choose"]), cover
    order = [s for s in cfg["pref"] if s in reads] + [s for s in reads if s not in cfg["pref"]]
    best = None
    for s in order:
        if best is None or cover[s] > cover[best]:
            best = s
    return best, cover


# ------------------------------------------------------------------------------------------------------------------------------ the changes

class _Scene:
    """the scene under change: lookups and the edits"""

    def __init__(self, scene: dict):
        self.s = scene
        self.H = {h["id"]: h for h in scene["heads"]}
        n = [int(a["id"][1:]) for a in scene.get("adornos", []) if a["id"][:1] == "a" and a["id"][1:].isdigit()]
        self.next_id = (max(n) + 1) if n else 0

    def new_id(self) -> str:
        i = f"a{self.next_id}"
        self.next_id += 1
        return i

    def adorno(self, aid: str):
        return next((a for a in self.s["adornos"] if a["id"] == aid), None)

    def figura(self, fid: str):
        return next((f for f in self.s["figuras"] if f["id"] == fid), None)

    def owners(self, hids):
        """-> (set of ("adorno"|"figura", id), set of orphan head ids, why-not or None)"""
        units, orph = set(), set()
        for i in hids:
            h = self.H[i]
            o = h.get("owner")
            if o == "grupo":
                return units, orph, f"grupo-head {i}"
            if not (h.get("small") or o == "adorno"):
                return units, orph, f"normal-head {i}"
            if o in ("adorno", "figura"):
                units.add((o, h["of"]))
            elif o == "orphan":
                orph.add(i)
            else:
                return units, orph, f"owner {o} of {i}"
        return units, orph, None

    def unit_heads(self, kind: str, uid: str) -> set:
        if kind == "adorno":
            a = self.adorno(uid)
            return {i for m in a["members"] for i in m["heads"]} if a else set()
        f = self.figura(uid)
        return set(f["heads"]) if f else set()

    def remove(self, kind: str, uid: str) -> None:
        key = "adornos" if kind == "adorno" else "figuras"
        u = next(x for x in self.s[key] if x["id"] == uid)
        self.s[key] = [x for x in self.s[key] if x["id"] != uid]
        self.s.setdefault("dropped", []).append({"detector": "adornozoom", "item": kind, "why": "adornozoom", "box": u.get("box"), "score": u.get("score")})

    def put(self, u: dict, kind: str, hids: set, removed: list) -> dict:
        """the new adorno ``kind`` ("grupo" / "figura") from the zoom adorno ``u`` replaces ``removed`` ([(kind, id)]); the heads of ``hids`` and the orphans are moved"""
        for k, i in removed:
            self.remove(k, i)
        n = len(u["members"])
        mems = []
        order = sorted(range(n), key=lambda j: np.mean([_c(self.H[i]["box"])[0] for i in u["members"][j]["hids"]]))
        for pos, j in enumerate(order):
            m = u["members"][j]
            ids = sorted(m["hids"], key=lambda i: _c(self.H[i]["box"])[1])
            fig = m.get("figure")
            lv = GANCHOS.get(fig, m.get("ganchos") or 0)
            left, right = (0, 0) if kind == "figura" else (lv if pos > 0 else 0, lv if pos < n - 1 else 0)
            mems.append({"heads": ids, "palo": m.get("palo"), "up": m.get("up"), "ganchos": m.get("ganchos"), "figure": fig, "left": left, "right": right})
        allh = [i for m in mems for i in m["heads"]]
        boxes = [self.H[i]["box"] for i in allh] + [m["palo"] for m in mems if m["palo"]]
        pent = Counter(self.H[i]["pentagrama"] for i in allh).most_common(1)[0][0]
        slash = False if kind == "grupo" else bool(u.get("slash"))
        aid = self.new_id()
        a = {"id": aid, "box": [round(v, 1) for v in _union(boxes)], "kind": kind, "slash": slash, "members": mems, "polys": u.get("polys", []), "pentagrama": pent, "score": u.get("score")}
        self.s["adornos"].append(a)
        for i in allh:
            h = self.H[i]
            h.update({"owner": "adorno", "of": aid, "why": None})
        self.s["orphans"] = [o for o in self.s["orphans"] if o not in set(allh)]
        return a


def _try_figure(S: _Scene, u: dict, H: set, units: set, cfg: dict, mfig: dict | None = None):
    """-> (change dict or None, why-not); ``mfig``: frozenset of member head ids -> Counter of the figures the reads give it (``figure_votes``)"""
    if not cfg["figure"] or len(units) != 1 or any(k != "adorno" for k, _ in units):
        return None, "no-figure"
    a = S.adorno(next(iter(units))[1])
    if a is None or H != {i for m in a["members"] for i in m["heads"]} or len(a["members"]) != len(u["members"]) or a["kind"] != u["kind"]:
        return None, "no-figure"
    bym = {frozenset(m["heads"]): m for m in a["members"]}
    pair = []
    for zm in u["members"]:
        am = bym.get(frozenset(zm["hids"]))
        if am is None:
            return None, "no-figure"
        pair.append((am, zm))
    if len({id(am) for am, _ in pair}) != len(pair):
        return None, "no-figure"
    n = len(a["members"])
    frm, to, hit = [], [], False
    for pos, am in enumerate(a["members"]):
        zm = next(z for m2, z in pair if m2 is am)
        if zm.get("figure") is None or zm["figure"] == am.get("figure"):
            continue
        if mfig is not None and mfig.get(frozenset(am["heads"]), Counter())[zm["figure"]] < cfg.get("figure_votes", 1):
            continue
        if cfg.get("figure_up_only") and am.get("figure") is not None and zm["figure"] < am["figure"]:
            continue
        if mfig is not None and a["kind"] == "figura" and cfg.get("gancho_native") is not None and mfig.get(("native", frozenset(am["heads"])), Counter())[zm["figure"]] < 1:
            continue
        lv = GANCHOS.get(zm["figure"], zm.get("ganchos") or 0)
        frm.append({"member": pos, "figure": am.get("figure"), "ganchos": am.get("ganchos"), "left": am.get("left"), "right": am.get("right")})
        am["figure"], am["ganchos"] = zm["figure"], GANCHOS.get(zm["figure"], zm.get("ganchos"))
        am["left"], am["right"] = (0, 0) if a["kind"] == "figura" else (lv if pos > 0 else 0, lv if pos < n - 1 else 0)
        to.append({"member": pos, "figure": am["figure"], "ganchos": am["ganchos"], "left": am["left"], "right": am["right"]})
        hit = True
    if a["kind"] == "figura" and u.get("slash") is not None and bool(u["slash"]) != bool(a.get("slash")) and (
            mfig is None or mfig.get(("slash", frozenset(a["members"][0]["heads"])), Counter())[bool(u["slash"])] >= cfg.get("figure_votes", 1)):
        frm.append({"slash": a.get("slash")})
        a["slash"] = bool(u["slash"])
        to.append({"slash": a["slash"]})
        hit = True
    if hit and a["kind"] == "grupo" and u.get("polys"):
        a["polys"] = u["polys"]
    return ({"kind": "figure", "heads": sorted(H), "adorno": a["id"], "from": frm, "to": to} if hit else {"kind": "same", "heads": sorted(H)}), None


def _cue_neighbour(S: _Scene, H: set, sp: float):
    """a small head that is not an adorno head, not in ``H``, in a pentagrama of ``H``, whose centre is within ``sp`` spaces (x) of a head of ``H`` -> its id, else None"""
    pents = {S.H[i]["pentagrama"] for i in H}
    xs = [_c(S.H[i]["box"])[0] for i in H]
    for h in S.s["heads"]:
        if h["id"] in H or not h.get("small") or h.get("owner") == "adorno" or h.get("pentagrama") not in pents:
            continue
        x = _c(h["box"])[0]
        if any(abs(x - v) <= sp * SP for v in xs):
            return h["id"]
    return None


def apply_part(S: _Scene, reads: dict, chosen: float, cfg: dict, info: dict) -> None:
    """the changes of the chosen read of one part"""
    changes, skipped = info["changes"], info["skipped"]
    votes = {s: [_hids(ad) for ad in r] for s, r in reads.items()}
    mfig: dict = {}
    for sc_, r in reads.items():
        for ad in r:
            for m in ad["members"]:
                if all(i is not None for i in m["hids"]) and m.get("figure") is not None:
                    mfig.setdefault(frozenset(m["hids"]), Counter())[m["figure"]] += 1
                    if cfg.get("gancho_native") is not None and abs(sc_ - float(cfg["gancho_native"])) < 1e-6 and ad["kind"] == "figura":
                        mfig.setdefault(("native", frozenset(m["hids"])), Counter())[m["figure"]] += 1
            if ad["kind"] == "figura" and ad.get("slash") is not None and all(i is not None for i in ad["members"][0]["hids"]):
                mfig.setdefault(("slash", frozenset(ad["members"][0]["hids"])), Counter())[bool(ad["slash"])] += 1
    for u in reads[chosen]:
        if any(i is None for m in u["members"] for i in m["hids"]):
            skipped.append({"heads": sorted(_hids(u)), "why": "member-without-head"})
            continue
        ids = [i for m in u["members"] for i in m["hids"]]
        if len(set(ids)) != len(ids):
            skipped.append({"heads": sorted(set(ids)), "why": "head-twice"})
            continue
        H = set(ids)
        units, orph, bad = S.owners(H)
        if bad:
            skipped.append({"heads": sorted(H), "why": bad})
            continue
        ch, _ = _try_figure(S, u, H, units, cfg, mfig)
        if ch is not None:
            if ch["kind"] != "same":
                changes.append(ch)
            continue
        whole = all(S.unit_heads(k, i) <= H for k, i in units)
        nm = len(u["members"])
        if whole and cfg.get("cue_sp") and (any(k == "figura" for k, _ in units) or orph):
            cue = _cue_neighbour(S, H, cfg["cue_sp"])
            if cue:
                skipped.append({"heads": sorted(H), "why": f"cue-context {cue}"})
                continue
        if cfg["merge"] and nm >= 2 and len(units) + len(orph) >= 2 and whole:
            removed = sorted(units)
            a = S.put(u, "grupo", H, removed)
            changes.append({"kind": "merge", "heads": sorted(H), "from": [f"{k}:{i}" for k, i in removed] + sorted(orph), "to": a["id"], "figures": [m["figure"] for m in a["members"]]})
            continue
        if cfg["convert"] and nm == 1 and whole and ((len(units) == 1 and not orph and next(iter(units))[0] == "figura" and S.unit_heads(*next(iter(units))) == H) or (not units and orph)):
            if cfg.get("convert_up") and u["members"][0].get("up") is not True:
                skipped.append({"heads": sorted(H), "why": "palo-not-up"})
                continue
            v = sum(1 for s in votes if any(H <= hs for hs in votes[s]))
            if v < cfg["min_votes"]:
                skipped.append({"heads": sorted(H), "why": f"votes {v} < {cfg['min_votes']}"})
                continue
            removed = sorted(units)
            a = S.put(u, "figura", H, removed)
            changes.append({"kind": "convert", "heads": sorted(H), "from": [f"{k}:{i}" for k, i in removed] + sorted(orph), "to": a["id"], "figures": [m["figure"] for m in a["members"]], "votes": v})
            continue
        skipped.append({"heads": sorted(H), "why": "partial-units" if not whole else "no-rule"})
    if cfg["place"]:
        per: dict = {}
        for s, r in reads.items():
            for ad in r:
                for m in ad["members"]:
                    for i, hh in zip(m["hids"], m["heads"]):
                        if i is not None and hh.get("place") is not None:
                            per.setdefault(i, {}).setdefault(s, set()).add(hh["place"])
        for i, byS in per.items():
            vals = {p for ps in byS.values() for p in ps}
            if len(byS) == len(reads) and len(vals) == 1:
                new = next(iter(vals))
                old = S.H[i]["place"]
                if old is not None and abs(new - old) == 1:
                    S.H[i]["place"] = new
                    changes.append({"kind": "place", "heads": [i], "from": old, "to": new})


# ------------------------------------------------------------------------------------------------------------------------------ the step

_DET = None


def _device() -> str:
    return os.environ.get("ADORNOZOOM_DEVICE", "cuda")


def load_detector(device: str | None = None):
    """the notas de adorno detector built as the scene does (no alteraciones net), the GPU capped"""
    from ...det.adornos import common as AC
    from ...det.adornos import predict as AP
    from ...scene import assemble as A

    device = device or _device()
    if device.startswith("cuda"):
        AC.cap_gpu()
    R = A.RUNS
    return AP.Detector(R["figuras"], device, R["grupos"], tip_run=R["adornos_tip"], alt_run=None)


def _staff_y(st: dict, x: float, place: int) -> float:
    """the y of ``place`` (half spaces from the bottom line) on the staff ``st`` (``lines``: [x, y top .. y bottom] samples) at ``x``"""
    ls = st["lines"]
    xs = [ln[0] for ln in ls]
    k = int(np.clip(np.searchsorted(xs, x) - 1, 0, max(0, len(ls) - 2)))
    a, b = ls[k], ls[min(k + 1, len(ls) - 1)]
    t = 0.0 if b[0] == a[0] else (x - a[0]) / (b[0] - a[0])
    ys = [a[i] + t * (b[i] - a[i]) for i in range(1, 6)]
    return ys[4] - place * (ys[4] - ys[0]) / 8.0


def fill_chords(S: _Scene, img, cfg: dict, info: dict) -> None:
    """``fill``: every adorno member with 2+ heads: a free place between its top and bottom head, 2+ places from each of them, whose head-sized ellipse (0.8 of the median head box, on the
    heads' median x) is filled with ink >= ``fill_min``, gets a new small head (owner the adorno)"""
    import cv2

    ink = None
    n = [int(h["id"][1:]) for h in S.s["heads"] if h["id"][:1] == "h" and h["id"][1:].isdigit()]
    nxt = (max(n) + 1) if n else 0
    for a in S.s["adornos"]:
        for m in a["members"]:
            hs = [S.H[i] for i in m["heads"] if i in S.H]
            if len(hs) < 2 or any(h.get("place") is None for h in hs) or len({h["pentagrama"] for h in hs}) != 1:
                continue
            pent = hs[0]["pentagrama"]
            if pent is None or pent >= len(S.s["staffs"]):
                continue
            if ink is None:
                ink = (img < 128).astype(np.uint8)
            occ = sorted(h["place"] for h in hs)
            w = float(np.median([h["box"][2] - h["box"][0] for h in hs]))
            hh = float(np.median([h["box"][3] - h["box"][1] for h in hs]))
            cx = float(np.median([_c(h["box"])[0] for h in hs]))
            for p in range(occ[0] + 2, occ[-1] - 1):
                if any(abs(p - q) < 2 for q in occ):
                    continue
                y = _staff_y(S.s["staffs"][pent], cx, p)
                mask = np.zeros_like(ink)
                cv2.ellipse(mask, (int(round(cx)), int(round(y))), (max(1, int(w * 0.4)), max(1, int(hh * 0.4))), -20, 0, 360, 1, -1)
                fill = float((ink * mask).sum()) / max(1.0, float(mask.sum()))
                if fill < cfg["fill_min"]:
                    continue
                hid = f"h{nxt}"
                nxt += 1
                h = {"id": hid, "box": [round(cx - w / 2, 1), round(y - hh / 2, 1), round(cx + w / 2, 1), round(y + hh / 2, 1)], "pentagrama": pent, "place": p, "hollow": False,
                     "small": True, "score": round(fill, 3), "owner": "adorno", "of": a["id"], "why": None}
                S.s["heads"].append(h)
                S.H[hid] = h
                m["heads"] = sorted(m["heads"] + [hid], key=lambda i: _c(S.H[i]["box"])[1])
                info["changes"].append({"kind": "fill", "heads": [hid], "adorno": a["id"], "place": p, "fill": round(fill, 3)})


def apply_to_scene(scene: dict, img, det=None, on: bool = True, cfg: dict | None = None):
    """(the new scene, info); the input is not changed. ``on=False`` / ``ON = False`` / no seed: an equal copy and no detector call; ``det`` None: the shared detector is loaded at the first part"""
    global _DET
    s = copy.deepcopy(scene)
    cfg = {**CFG, **{k: _fix(v) for k, v in (cfg or {}).items()}}
    info = {"parts": [], "changes": [], "skipped": [], "new_heads": 0}
    if not (on and ON):
        return s, info
    seeds = seeds_of(s)
    if not seeds:
        return s, info
    t0 = time.perf_counter()
    if det is None:
        if _DET is None:
            _DET = load_detector()
        det = _DET
    from ...scene.ledger_posthoc import staffs_of

    staffs = staffs_of(s, img.shape[1])
    S = _Scene(s)
    scales = list(cfg["scales"])
    if cfg["choose"] != "cover" and float(cfg["choose"]) not in scales:
        scales.append(float(cfg["choose"]))
    for p in parts_of(seeds, img.shape[1], cfg):
        reads = read_part(img, staffs, p, det, scales, s["heads"], cfg)
        sid = {h["id"] for h in p["seeds"]}
        best, cover = choose_read(reads, sid, cfg)
        info["new_heads"] += sum(1 for ad in reads[best] for m in ad["members"] for i in m["hids"] if i is None)
        info["parts"].append({"x0": p["x0"], "x1": p["x1"], "seeds": [h["id"] for h in p["seeds"]], "cover": {str(k): v for k, v in cover.items()}, "chosen": best})
        apply_part(S, reads, best, cfg, info)
    if cfg.get("fill"):
        fill_chords(S, img, cfg, info)
    info["cfg"] = {k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.items()}
    info["seconds"] = round(time.perf_counter() - t0, 3)
    s["params"] = dict(s.get("params") or {}, adornozoom=info)
    return s, info


def step(scene: dict, img):
    """``(scene, img) -> (scene, info)`` for ``base4.posthoc --step aitu_backend.ocr.granular.fix.adornos.zoom:step``"""
    s, info = apply_to_scene(scene, img)
    return s, {"parts": len(info["parts"]), "changes": len(info["changes"]), "skipped": len(info["skipped"]), "new_heads": info["new_heads"], "seconds": info.get("seconds", 0.0)}


def step_off(scene: dict, img):
    """the step with its switch off (the proof: scene-6 byte for byte)"""
    s, info = apply_to_scene(scene, img, on=False)
    return s, {}


def main(argv=None) -> int:
    import argparse
    from pathlib import Path

    import cv2

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scene", required=True, nargs="+")
    ap.add_argument("--out", default=None, help="the written scene (one --scene), or a folder (several)")
    ap.add_argument("--cfg", default="{}", help="CFG overrides as JSON")
    a = ap.parse_args(argv)
    cfg = json.loads(a.cfg)
    for p in a.scene:
        p = Path(p)
        sc = json.loads(p.read_text())
        img = cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        new, info = apply_to_scene(sc, img, cfg=cfg)
        print(f"== {p.stem}: parts {len(info['parts'])} changes {len(info['changes'])} skipped {len(info['skipped'])} new_heads {info['new_heads']} seconds {info.get('seconds', 0)}")
        for pt in info["parts"]:
            print("   part", pt)
        for c in info["changes"]:
            print("   change", json.dumps(c))
        for c in info["skipped"]:
            print("   skip", json.dumps(c))
        if a.out:
            o = Path(a.out)
            o = o if (len(a.scene) == 1 and o.suffix == ".json") else o / p.name
            o.parent.mkdir(parents=True, exist_ok=True)
            o.write_text(json.dumps(new))
            import shutil

            shutil.copyfile(p.with_suffix(".png"), o.with_suffix(".png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
