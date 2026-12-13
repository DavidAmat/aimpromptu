# Copied from aitu-backend/ocr/lab/granular/scene/assemble.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""From the outputs of the detectors on one línea to the JSON of a scene (``README.md`` sections 3 and 4). Pure code: no network, no image reading beyond ``Ink`` (the place of a head); the tests feed it made-up outputs.

``build_scene(raw, staffs, ic, image, ...)`` -> the scene dict. ``raw`` = {"grupos": G0 (Grupos output), "grupos_more": the same with the heads of the enlarged read (or None), "silencios": [...], "claves": ..., "octavas": ...,
"alteraciones": ..., "figuras": F0, "puntillos": ..., "adornos": ..., "otros": ...} (each the dict the detector gives; the thresholds of ``THR`` are applied here). ``check_scene`` lists what is wrong in a scene.
"""

from __future__ import annotations

import math

import numpy as np

from ..det.puntillos.rules import near_pentagrama
from . import conflicts as K
from . import ledger as LG

VERSION = "scene-5"
SP = 24.0
MERGE_PX = 11.0  # the same printed head: centres this close (0.5 staff space = 12 px)
SHARE_PX = 7.0  # the adornos' own "same head" (``adornos.predict.share``)
ALT_REACH = 4 * SP  # an alteración and its head: at most 4 staff spaces apart
ALT_SAME_COL = 1.5 * SP  # a head at the sign's own place may stand this much farther right than the nearest head (staggered chords)
PRIO = {"adorno": 0, "grupo": 1, "figura": 2, "orphan": 3, "in_time": 4}

# the thresholds of the final measures of 3B.2 (each ``measure_lineas`` of ``det/<detector>``): see ``params`` of every scene
THR = {"grupos": 0.005, "figuras": 0.05, "adornos": 0.05, "silencios": 0.4, "claves": 0.4, "armaduras": 0.4, "octavas": 0.4, "alteraciones": 0.4, "puntillos": 0.5, "numeros": 0.35, "trinos": 0.5,
       "head_sure": 0.5, "context_heads": 0.3, "context_silencios": 0.2, "context_octavas": 0.5, "arm_veto": 0.4}
RUNS = {"grupos": "g234", "silencios": "r3,r5,r6", "claves": "r3,r4", "octavas": "final", "alteraciones": "r2", "figuras": "f4a,f4b,f4c", "puntillos": "p2", "digits": "d2", "numclf": "c2",
        "adornos_tip": "a1", "otros": "r3,r3s5,r3s6"}


def alt_head(a: dict, heads: list, moved: dict | None = None):
    """(distance, head id) of the head an alteración belongs to, or None: the nearest head to the right of the sign in its pentagrama, within ``ALT_REACH``; but when
    the nearest is not at the sign's own place and a head at that place stands in the same first column (at most ``ALT_SAME_COL`` farther right: a chord's heads are
    staggered), that head. ``moved``: head id -> the pentagrama it was taken from (``ledger``): a sign that stands in that pentagrama still belongs to it."""
    ax, ay = ctr(a["box"])
    moved = moved or {}
    cands = []
    for h in heads:
        hx, hy = ctr(h["box"])
        if hx <= ax or (a.get("pentagrama") is not None and h["pentagrama"] is not None and h["pentagrama"] != a["pentagrama"] and moved.get(h["id"]) != a["pentagrama"]):
            continue
        d = math.hypot(hx - ax, hy - ay)
        if d <= ALT_REACH:
            cands.append((d, hx - ax, h))
    if not cands:
        return None
    best = min(cands, key=lambda c: c[0])
    if a.get("place") is not None and best[2]["place"] != a["place"]:
        near_dx = min(c[1] for c in cands)
        same = [c for c in cands if c[2]["place"] == a["place"] and c[1] <= near_dx + ALT_SAME_COL]
        if same:
            best = min(same, key=lambda c: c[0])
    return best[0], best[2]["id"]


def ctr(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def rb(b):
    return None if b is None else [round(float(v), 1) for v in b]


def dist(a, b):
    (ax, ay), (bx, by) = ctr(a), ctr(b)
    return math.hypot(ax - bx, ay - by)


def area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def inter(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b):
    i = inter(a, b)
    return i / max(1e-9, area(a) + area(b) - i)


def jsonable(o):
    """numpy numbers and arrays to plain Python, tuples to lists"""
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return jsonable(o.tolist())
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


# ------------------------------------------------------------------------------------------------------------------------------ staffs, compases, bars


def staffs_json(staffs, meta=None, step: int = 32) -> list:
    """``lines`` sampled every ``step`` px from x0 to x1 (and at x1): [x, y of the five lines top to bottom]"""
    out = []
    for i, s in enumerate(staffs):
        m = (meta[i] if meta and i < len(meta) else {}) or {}
        xs = list(range(int(s.x0), int(s.x1) + 1, step))
        if not xs or xs[-1] != int(s.x1):
            xs.append(int(s.x1))
        lines = [[x] + [round(float(s._at(k, x)), 1) for k in range(5)] for x in xs]
        out.append({"index": i, "role": m.get("role") or s.name or "single", "extra": m.get("extra"), "small": bool(m.get("small", False)), "x0": int(s.x0), "x1": int(s.x1), "lines": lines})
    return out


# ------------------------------------------------------------------------------------------------------------------------------ the heads


class HeadTable:
    """one entry per printed head: the same head found by several detectors (centres within ``MERGE_PX``) is one. ``claim`` gives it its owner (the strongest: adorno, grupo, figura)."""

    def __init__(self):
        self.h: list[dict] = []

    def find(self, box, tol=MERGE_PX, exclude=None):
        best = None
        for i, it in enumerate(self.h):
            if exclude is not None and exclude in it["units"]:  # two heads of one unit are two printed heads, however close
                continue
            d = dist(box, it["box"])
            if d <= tol and (best is None or d < best[0]):
                best = (d, i)
        return best[1] if best else None

    def add(self, box, prio, place=None, hollow=None, small=False, score=None, why=None, unit=None):
        box = [float(v) for v in box]
        i = self.find(box, exclude=unit)
        if i is None:
            self.h.append({"box": box, "prio": prio, "place": place, "hollow": hollow, "small": bool(small), "score": score, "owner": None, "of": None, "why": why, "units": {unit} if unit is not None else set()})
            return len(self.h) - 1
        it = self.h[i]
        if unit is not None:
            it["units"].add(unit)
        if prio < it["prio"]:
            it["box"], it["prio"] = box, prio
            if place is not None:
                it["place"] = place
        elif it["place"] is None:
            it["place"] = place
        if hollow is not None and it["hollow"] is None:
            it["hollow"] = hollow
        it["small"] = it["small"] or bool(small)
        if score is not None:
            it["score"] = score if it["score"] is None else max(it["score"], score)
        return i

    def claim(self, i, owner, key):
        """-> True when ``owner`` (kind, key) holds head ``i`` after the call"""
        it = self.h[i]
        cur = it["owner"]
        if cur is None or PRIO[owner] < PRIO[cur]:
            it["owner"], it["of"] = owner, key
            return True
        return cur == owner and it["of"] == key


def _cabeza_score(G, box):
    best = None
    for c in G.get("cabezas", []):
        d = dist(box, c["box"])
        if d <= MERGE_PX and (best is None or d < best[0]):
            best = (d, float(c["score"]))
    return best[1] if best else None


def _shares(a_boxes, b_boxes, t=SHARE_PX):
    return any(abs(ctr(a)[0] - ctr(b)[0]) <= t and abs(ctr(a)[1] - ctr(b)[1]) <= t for a in a_boxes for b in b_boxes)


def _source_lr(a, m, G0, G1):
    """``left`` / ``right`` of an adorno's member: those of the member of the source grupo (same palo) in the Grupos output the adorno was read from; 0 for a figura (``adornos.predict`` does not keep them)"""
    if a["kind"] != "grupo":
        return 0, 0
    p = m.get("palo")
    if p is None:
        return None, None
    for G in ([G1, G0] if a.get("src") == "g1" else [G0, G1]):
        for g in (G or {}).get("grupos", []):
            for sm in g["members"]:
                q = sm["palo"]
                if abs(ctr(p)[0] - ctr(q)[0]) <= 5 and min(p[3], q[3]) - max(p[1], q[1]) > 0.5 * min(p[3] - p[1], q[3] - q[1]):
                    return sm.get("left"), sm.get("right")
    return None, None


def covered_members(n: dict, g: dict, bracket_pad: float = 12.0) -> list:
    """the indexes of the members of grupo ``g`` (scene dict) that the number ``n`` covers: the palos under the bracket (+- 0.5 space), else the ``n`` neighbouring members nearest the number's centre"""
    ms = [(i, 0.5 * (m["palo"][0] + m["palo"][2])) for i, m in enumerate(g["members"]) if m.get("palo")]
    if not ms:
        return []
    br = n.get("bracket")
    sel = [i for i, x in ms if br and br[0] - bracket_pad <= x <= br[2] + bracket_pad]
    if sel:
        return sel
    k = max(1, min(int(n["n"]), len(ms)))
    cx = ctr(n["box"])[0]
    a = min(range(len(ms) - k + 1), key=lambda a: sum(abs(ms[j][1] - cx) for j in range(a, a + k)))
    return [ms[j][0] for j in range(a, a + k)]


def _norm_dropped(det, items, default_item):
    out = []
    for d in items or []:
        box = d.get("box")
        if box is None and d.get("heads"):
            box = d["heads"][0]
        why = d.get("rule") or d.get("why") or d.get("reason") or "?"
        out.append({"detector": det, "item": d.get("item") or default_item, "why": str(why), "box": rb(box), "score": None if d.get("score") is None else round(float(d["score"]), 4)})
    return out


# ------------------------------------------------------------------------------------------------------------------------------ assemble


def build_scene(raw: dict, staffs, ic, image: dict, staff_meta=None, compases=None, bars=None, params=None, timing=None) -> dict:
    G = raw["grupos"]
    Gm = raw.get("grupos_more") or G
    F = raw["figuras"]
    AD = raw["adornos"]
    dropped: list = []
    T = HeadTable()

    # --- adornos: the real ones own their heads; the in_time ones are normal notes
    ads = [a for a in AD["adornos"] if a["score"] >= THR["adornos"]]
    real = [a for a in ads if not a.get("in_time")]
    intime = [a for a in ads if a.get("in_time")]
    ad_heads = [h["box"] for a in real for m in a["members"] for h in m["heads"]]
    rm_g = {gi for gi in AD.get("grupos_de_adorno", []) if gi < len(G["grupos"]) and _shares([h for m in G["grupos"][gi]["members"] for h in m["heads"]], ad_heads)}
    rm_f = {fi for fi in AD.get("figuras_de_adorno", []) if fi < len(F["figuras"]) and _shares([h["box"] for h in F["figuras"][fi]["heads"]], ad_heads)}
    for gi in sorted(rm_g):
        g = G["grupos"][gi]
        dropped.append({"detector": "scene", "item": "grupo", "why": "adorno", "box": rb(g["box"]), "score": round(float(g["score"]), 4)})
    for fi in sorted(rm_f):
        f = F["figuras"][fi]
        dropped.append({"detector": "scene", "item": "figura", "why": "adorno", "box": rb(f["box"]), "score": round(float(f["score"]), 4)})

    units = {"adorno": [], "grupo": [], "figura": []}  # lists of dicts holding head indexes of T
    for ka, a in enumerate(real):
        ms = []
        for m in a["members"]:
            ix = [T.add(h["box"], PRIO["adorno"], place=h.get("place"), small=True, score=a["score"], unit=("adorno", ka)) for h in m["heads"]]
            ms.append({"idx": ix, "src": m})
        units["adorno"].append({"src": a, "members": ms})
    for gi, g in enumerate(G["grupos"]):
        if gi in rm_g or g["score"] < THR["grupos"]:
            continue
        ms = []
        for m in g["members"]:
            ix = [T.add(h, PRIO["grupo"], score=_cabeza_score(G, h), unit=("grupo", gi)) for h in m["heads"]]
            ms.append({"idx": ix, "src": m})
        units["grupo"].append({"src": g, "members": ms})
    for fi, f in enumerate(F["figuras"]):
        if fi in rm_f or f["score"] < THR["figuras"]:
            continue
        ix = [T.add(h["box"], PRIO["figura"], place=h.get("place"), hollow=h.get("hollow"), score=f["score"], unit=("figura", fi)) for h in f["heads"]]
        units["figura"].append({"src": f, "idx": ix})

    # --- claims, strongest owner first
    for k, u in enumerate(units["adorno"]):
        for m in u["members"]:
            for i in m["idx"]:
                T.claim(i, "adorno", k)
    for k, u in enumerate(units["grupo"]):
        for m in u["members"]:
            for i in m["idx"]:
                T.claim(i, "grupo", k)
    for k, u in enumerate(units["figura"]):
        for i in u["idx"]:
            T.claim(i, "figura", k)

    # in_time adornos: normal notes. Heads already in a grupo or figura get small = true; an in_time adorno none of whose heads is in any unit becomes a figura or a grupo of its own
    extra_units = {"figura": [], "grupo": []}
    n_intime_new = 0
    for kt, a in enumerate(intime):
        idx = [[T.find(h["box"]) for h in m["heads"]] for m in a["members"]]
        matched = [i for row in idx for i in row if i is not None and T.h[i]["owner"] in ("grupo", "figura", "adorno")]
        if matched:
            for i in matched:
                T.h[i]["small"] = True
            for row, m in zip(idx, a["members"]):
                for i, h in zip(row, m["heads"]):
                    if i is None:  # a head of the in_time unit that no unit has: a head of its own (an orphan, small)
                        j = T.add(h["box"], PRIO["in_time"], place=h.get("place"), small=True, score=a["score"], why="in-time-unmatched")
                        T.claim(j, "orphan", None)
            continue
        n_intime_new += 1
        ms = []
        for m in a["members"]:
            ix = [T.add(h["box"], PRIO["in_time"], place=h.get("place"), small=True, score=a["score"], unit=("in_time", kt)) for h in m["heads"]]
            ms.append({"idx": ix, "src": m})
        kind = "figura" if a["kind"] == "figura" else "grupo"
        k = len(units[kind])
        u = {"src": a, "members": ms, "from_in_time": True} if kind == "grupo" else {"src": a, "idx": [i for m in ms for i in m["idx"]], "member": a["members"][0], "from_in_time": True}
        units[kind].append(u)
        for i in (j for m in ms for j in m["idx"]):
            T.claim(i, kind, k)

    # --- heads the detectors saw and no unit holds: en_grupo figuras, small heads, sure cabezas
    drop_boxes = []
    for src_det, lst in (("figuras", F.get("dropped", [])), ("adornos", AD.get("dropped", []))):
        for d in lst:
            bs = list(d.get("heads") or []) + ([d["box"]] if d.get("box") else [])
            drop_boxes += [(b, src_det, d) for b in bs]

    def dropped_for(box):
        return next(((s, d) for b, s, d in drop_boxes if dist(box, b) <= MERGE_PX), None)

    for f in F.get("en_grupo", []):
        for h in f["heads"]:
            if T.find(h["box"]) is None:
                j = T.add(h["box"], PRIO["orphan"], place=h.get("place"), hollow=h.get("hollow"), score=_cabeza_score(Gm, h["box"]) or f.get("score"), why="en-grupo")
                T.claim(j, "orphan", None)
    def orphan_or_drop(box, score, small, why):
        """a head the detectors saw and no unit holds: an orphan, with the detector's reason of dropping it as ``why`` (or ``why`` itself); only a reason that proves it is no note goes to ``dropped``"""
        hit = dropped_for(box)
        r = str(hit[1].get("rule") or hit[1].get("why") or "?") if hit else why
        if hit and K.not_a_note(r):
            dropped.append({"detector": hit[0], "item": "head", "why": r, "box": rb(box), "score": None if score is None else round(float(score), 4)})
            return
        j = T.add(box, PRIO["orphan"], small=small, score=score, why=r)
        T.claim(j, "orphan", None)

    for s in list(F.get("small", [])) + list(AD.get("small", [])):
        if T.find(s["box"]) is None:
            orphan_or_drop(s["box"], s.get("score"), True, "small")
    for c in Gm.get("cabezas", []):
        if c["score"] < THR["head_sure"] or T.find(c["box"]) is not None:
            continue
        orphan_or_drop(c["box"], float(c["score"]), False, "no-unit")

    sil_boxes = [s["box"] for s in raw["silencios"] if s["score"] >= THR["silencios"]]
    arm_signs = [s["box"] for a in raw["claves"]["armaduras"] if a["score"] >= THR["armaduras"] for s in a["signs"]]
    # --- an orphan that a stem serves belongs to the figura or the grupo member of that stem (a second beside its neighbour, the far end of a chord)
    palos = [(m["src"].get("palo"), ("grupo", k, mi)) for k, u in enumerate(units["grupo"]) for mi, m in enumerate(u["members"])] + [(u["src"].get("palo"), ("figura", k, 0)) for k, u in enumerate(units["figura"]) if not u.get("from_in_time")]
    held = [(T.h[i]["box"], ("grupo", k, mi)) for k, u in enumerate(units["grupo"]) for mi, m in enumerate(u["members"]) for i in m["idx"] if T.h[i]["owner"] == "grupo" and T.h[i]["of"] == k and not T.h[i]["small"]]
    held += [(T.h[i]["box"], ("figura", k, 0)) for k, u in enumerate(units["figura"]) for i in u["idx"] if T.h[i]["owner"] == "figura" and T.h[i]["of"] == k and not T.h[i]["small"]]
    for i, it in enumerate(T.h):
        if it["owner"] != "orphan" or it["small"]:  # a small head beside a stem is a cue, a fingering, a text: not adopted
            continue
        hit = K.unit_serving(it["box"], palos)
        if hit is None:
            hit = K.unit_touching(it["box"], held)
        if hit is None:
            continue
        kind, k, mi = hit
        if kind == "grupo":
            units["grupo"][k]["members"][mi]["idx"].append(i)
        else:
            units["figura"][k]["idx"].append(i)
        it["owner"], it["of"] = kind, k
        it["adopted"] = True
    # --- the places (once, here); a head that is no note of the línea (outside the pentagramas) is out with its unit
    for it in T.h:
        cx, cy = ctr(it["box"])
        pent, place, _need, got, _raw = ic.place(cx, cy, True, 0.5 * (it["box"][2] - it["box"][0]))
        it["pent"] = pent
        if it["place"] is None or pent is None:
            it["place"] = place
        out_why = ("outside-pentagramas" if K.outside_pentagramas(ic, cx, cy, got) else "armadura" if it["owner"] == "orphan" and K.head_on_armadura(it["box"], arm_signs)
                   else "silencio" if K.head_in_silencio(it["box"], it["small"], it["owner"], sil_boxes) else None)
        it["outside"], it["out_why"] = out_why is not None, out_why
        if out_why:
            dropped.append({"detector": "scene", "item": "head", "why": out_why, "box": rb(it["box"]), "score": None if it["score"] is None else round(float(it["score"]), 4)})
    n_out: dict = {}  # unit -> why it lost a head (outside the pentagramas, ...): the reason its own drop gets when no head is left

    # --- a head between two pentagramas goes to the pentagrama whose ledger lines reach it, else to the one of its palo (``ledger``, scene-5)
    moved_heads = []
    if LG.ON:
        mates_of: dict = {}
        for k, u in enumerate(units["grupo"]):
            for m in u["members"]:
                ix = [i for i in m["idx"] if T.h[i]["owner"] == "grupo" and T.h[i]["of"] == k]
                for i in ix:
                    mates_of.setdefault(i, ix)
        for k, u in enumerate(units["figura"]):
            ix = [i for i in u["idx"] if T.h[i]["owner"] == "figura" and T.h[i]["of"] == k]
            for i in ix:
                mates_of.setdefault(i, ix)
        moved_heads = LG.apply(ic, T.h, mates_of)

    # --- a head that a unit lists but another owner holds (or that is outside the pentagramas): taken out of that unit
    def keep_idx(ix, owner, key):
        out = []
        for i in ix:
            it = T.h[i]
            if it["outside"]:
                n_out[(owner, key)] = it["out_why"]
            elif it["owner"] == owner and it["of"] == key:
                out.append(i)
            else:
                dropped.append({"detector": "scene", "item": "head-ref", "why": f"head owned by {it['owner']}", "box": rb(it["box"]), "score": it["score"]})
        return out

    for k, u in enumerate(units["grupo"]):
        for m in u["members"]:
            m["idx"] = keep_idx(m["idx"], "grupo", k)
    for k, u in enumerate(units["figura"]):
        u["idx"] = keep_idx(u["idx"], "figura", k)
    for k, u in enumerate(units["adorno"]):
        for m in u["members"]:
            m["idx"] = keep_idx(m["idx"], "adorno", k)

    # --- the head ids
    order = sorted((i for i in range(len(T.h)) if not T.h[i]["outside"]), key=lambda i: (ctr(T.h[i]["box"])[0], ctr(T.h[i]["box"])[1]))
    hid = {i: f"h{n}" for n, i in enumerate(order)}
    heads = [{"id": hid[i], "box": rb(T.h[i]["box"]), "pentagrama": T.h[i]["pent"], "place": T.h[i]["place"], "hollow": T.h[i]["hollow"], "small": bool(T.h[i]["small"]), "score": None if T.h[i]["score"] is None else round(float(T.h[i]["score"]), 4),
              "owner": T.h[i]["owner"] or "orphan", "of": None, "why": None} for i in order]
    by_id = {h["id"]: h for h in heads}
    moved_ids = {hid[i]: T.h[i]["moved_from"] for i in range(len(T.h)) if T.h[i].get("moved_from") is not None and i in hid}
    ids = lambda ix: [hid[i] for i in ix]  # noqa: E731
    pents_of = lambda ix: sorted({T.h[i]["pent"] for i in ix if T.h[i]["pent"] is not None})  # noqa: E731

    # --- units to JSON
    grupos, figuras, adornos = [], [], []
    for ku, u in enumerate(units["adorno"]):
        if not any(m["idx"] for m in u["members"]):
            dropped.append({"detector": "scene", "item": "adorno", "why": n_out.get(("adorno", ku), "no-heads"), "box": rb(u["src"]["box"]), "score": round(float(u["src"]["score"]), 4)})
            continue
        a = u["src"]
        aid = f"a{len(adornos)}"
        for m in u["members"]:
            for i in m["idx"]:
                by_id[hid[i]]["of"] = aid
        lr = [_source_lr(a, m["src"], G, AD.get("grupos_1")) for m in u["members"]]
        adornos.append({"id": aid, "box": rb(a["box"]), "kind": a["kind"], "slash": a.get("slash"), "members": [{"heads": ids(m["idx"]), "palo": rb(m["src"].get("palo")), "up": m["src"].get("up"), "ganchos": m["src"].get("ganchos"), "figure": m["src"].get("figure"), "left": l, "right": r} for m, (l, r) in zip(u["members"], lr)],
                        "polys": a.get("polys", []), "pentagrama": a.get("pentagrama"), "score": round(float(a["score"]), 4)})
    for ku, u in enumerate(units["grupo"]):
        if not any(m["idx"] for m in u["members"]):
            dropped.append({"detector": "scene", "item": "grupo", "why": n_out.get(("grupo", ku), "no-heads"), "box": rb(u["src"]["box"]), "score": round(float(u["src"]["score"]), 4)})
            continue
        g = u["src"]
        gid = f"g{len(grupos)}"
        allix = [i for m in u["members"] for i in m["idx"]]
        for i in allix:
            by_id[hid[i]]["of"] = gid
        if u.get("from_in_time"):
            mem = [{"palo": rb(m["src"].get("palo")), "up": m["src"].get("up"), "tip": None, "heads": ids(m["idx"]), "left": _source_lr(u["src"], m["src"], G, AD.get("grupos_1"))[0], "right": _source_lr(u["src"], m["src"], G, AD.get("grupos_1"))[1], "figure": m["src"].get("figure"), "score": round(float(g["score"]), 4)} for m in u["members"]]
            polys = g.get("polys", [])
        else:
            mem = [{"palo": rb(m["src"]["palo"]), "up": m["src"].get("up"), "tip": rb(m["src"].get("tip")), "heads": ids(m["idx"]), "left": m["src"].get("left"), "right": m["src"].get("right"), "figure": m["src"].get("figure"),
                    "score": round(float(m["src"].get("score", g["score"])), 4)} for m in u["members"]]
            polys = [{"level": p.get("level"), "stub": bool(p.get("stub", False)), "points": [rb(q) for q in p["points"]]} for p in g.get("polys", [])]
        grupos.append({"id": gid, "box": rb(g["box"]), "score": round(float(g["score"]), 4), "pentagramas": pents_of(allix), "members": mem, "polys": polys})
    for ku, u in enumerate(units["figura"]):
        if not u["idx"]:
            dropped.append({"detector": "scene", "item": "figura", "why": n_out.get(("figura", ku), "no-heads"), "box": rb(u["src"]["box"]), "score": round(float(u["src"]["score"]), 4)})
            continue
        f = u["src"]
        fid = f"f{len(figuras)}"
        for i in u["idx"]:
            by_id[hid[i]]["of"] = fid
        if u.get("from_in_time"):
            m = u["member"]
            fig = m.get("figure")
            figuras.append({"id": fid, "box": rb(f["box"]), "heads": ids(u["idx"]), "palo": rb(m.get("palo")), "up": m.get("up"), "ganchos": m.get("ganchos"), "gancho": None, "figure": fig, "subgrupo": "acorde" if len(u["idx"]) >= 2 else None,
                            "palo_broken": False, "same_note": False, "pentagrama": (pents_of(u["idx"]) or [f.get("pentagrama")])[0], "score": round(float(f["score"]), 4)})
        else:
            figuras.append({"id": fid, "box": rb(f["box"]), "heads": ids(u["idx"]), "palo": rb(f.get("palo")), "up": f.get("up"), "ganchos": f.get("ganchos"), "gancho": rb(f.get("gancho")), "figure": f.get("figure"), "subgrupo": f.get("subgrupo"),
                            "palo_broken": bool(f.get("palo_broken", False)), "same_note": bool(f.get("same_note", False)), "pentagrama": f.get("pentagrama"), "score": round(float(f["score"]), 4)})
    inv = {v: k for k, v in hid.items()}
    for h in heads:
        if h["owner"] != "orphan" and h["of"] is None:  # its unit was dropped (no heads left): the head is an orphan
            h["owner"] = "orphan"
            T.h[inv[h["id"]]]["why"] = "unit-dropped"
        if h["owner"] == "orphan":
            h["why"] = T.h[inv[h["id"]]]["why"] or "no-unit"
    orphans = [h["id"] for h in heads if h["owner"] == "orphan"]

    # --- silencios, claves, armaduras
    sils = []
    for s in sorted([s for s in raw["silencios"] if s["score"] >= THR["silencios"]], key=lambda s: ctr(s["box"])[0]):
        sils.append({"id": f"s{len(sils)}", "box": rb(s["box"]), "kind": s["kind"], "puntillo": rb(s.get("puntillo")), "pentagrama": near_pentagrama(staffs, s["box"]) if staffs else None, "score": round(float(s["score"]), 4)})
    C = raw["claves"]
    claves = [{"id": f"c{n}", "box": rb(c["box"]), "kind": c["kind"], "small": bool(c.get("small", False)), "pentagrama": c.get("pentagrama"), "score": round(float(c["score"]), 4)}
              for n, c in enumerate(sorted([c for c in C["claves"] if c["score"] >= THR["claves"]], key=lambda c: c["box"][0]))]
    armaduras = [{"box": rb(a["box"]), "kind": a["kind"], "count": a.get("count"), "signs": [{"box": rb(s["box"]), "kind": s["kind"]} for s in a["signs"]], "pentagrama": a.get("pentagrama"), "score": round(float(a["score"]), 4)}
                 for a in sorted([a for a in C["armaduras"] if a["score"] >= THR["armaduras"]], key=lambda a: a["box"][0])]
    sign_boxes = [s["box"] for a in armaduras for s in a["signs"]] + [a["box"] for a in armaduras]

    # --- octavas
    octavas = []
    for o in sorted([o for o in raw["octavas"]["octavas"] if o["score"] >= THR["octavas"]], key=lambda o: o["linea"][0]):
        left = min([o["linea"][0]] + ([o["numero"][0]] if o.get("numero") else []))
        octavas.append({"kind": o["kind"], "numero": rb(o.get("numero")), "linea": rb(o["linea"]), "line": [rb(p) for p in o.get("line", [])], "x0": round(float(left), 1), "x1": round(float(o["linea"][2]), 1), "has_start": bool(o.get("has_start")),
                        "has_end": bool(o.get("has_end")), "hook": o.get("hook"), "pentagrama": o.get("pentagrama"), "side": o.get("side"), "score": round(float(o["score"]), 4)})
    oct_boxes = [b for o in octavas for b in (o["numero"], o["linea"]) if b]

    # --- alteraciones: the nearest head to the right of the sign (by place in a staggered chord: ``alt_head``)
    alts = []
    for a in sorted([a for a in raw["alteraciones"]["alteraciones"] if a["score"] >= THR["alteraciones"]], key=lambda a: ctr(a["box"])[0]):
        if K.is_armadura_sign(a["box"], sign_boxes):
            dropped.append({"detector": "scene", "item": "alteracion", "why": "armadura", "box": rb(a["box"]), "score": round(float(a["score"]), 4)})
            continue
        best = alt_head(a, heads, moved_ids)
        if best and best[1] in moved_ids and a.get("pentagrama") == moved_ids[best[1]]:  # the head went to the other pentagrama: so did its sign
            a = {**a, "pentagrama": by_id[best[1]]["pentagrama"], "place": by_id[best[1]]["place"]}
        alts.append({"id": f"al{len(alts)}", "box": rb(a["box"]), "kind": a["kind"], "small": bool(a.get("small", False)), "parens": bool(a.get("parens", False)), "pentagrama": a.get("pentagrama"), "place": a.get("place"), "head": best[1] if best else None,
                     "score": round(float(a["score"]), 4)})

    # --- puntillos and numeros
    def nearest_head(box, tol):
        best = None
        for h in heads:
            d = dist(box, h["box"])
            if d <= tol and (best is None or d < best[0]):
                best = (d, h["id"])
        return best[1] if best else None

    puntillos = []
    P = raw["puntillos"]
    for p in sorted([p for p in P["puntillos"] if p["score"] >= THR["puntillos"]], key=lambda p: ctr(p["box"])[0]):
        sil_id, head_id = None, None
        if p["of"] == "silencio":
            best = None
            for s in sils:
                d = dist(p["head"], s["box"]) if p.get("head") else 1e9
                if d <= MERGE_PX and (best is None or d < best[0]):
                    best = (d, s["id"])
            sil_id = best[1] if best else None
            if sil_id is None:
                dropped.append({"detector": "scene", "item": "puntillo", "why": "silencio-not-in-scene", "box": rb(p["box"]), "score": round(float(p["score"]), 4)})
                continue
        else:
            head_id = nearest_head(p["head"], 2 * MERGE_PX) if p.get("head") else None
            if K.in_octava(p["box"], oct_boxes):
                dropped.append({"detector": "scene", "item": "puntillo", "why": "octava", "box": rb(p["box"]), "score": round(float(p["score"]), 4)})
                continue
            if K.is_silencio_dot(p["box"], sils):
                dropped.append({"detector": "scene", "item": "puntillo", "why": "silencio", "box": rb(p["box"]), "score": round(float(p["score"]), 4)})
                continue
            if K.in_alteracion(p["box"], [x["box"] for x in alts]):
                dropped.append({"detector": "scene", "item": "puntillo", "why": "alteracion", "box": rb(p["box"]), "score": round(float(p["score"]), 4)})
                continue
        puntillos.append({"box": rb(p["box"]), "of": p["of"], "head": head_id, "silencio": sil_id, "order": p.get("order", 1), "pentagrama": p.get("pentagrama"), "score": round(float(p["score"]), 4)})
    numeros = []
    for n in sorted([n for n in P["numeros"] if n["score"] >= THR["numeros"]], key=lambda n: ctr(n["box"])[0]):
        if K.number_is_octava_digit(n["box"], oct_boxes):
            dropped.append({"detector": "scene", "item": "numero", "why": "octava", "box": rb(n["box"]), "score": round(float(n["score"]), 4)})
            continue
        gid, bestv = None, 0.0
        if n.get("grupo"):
            for g in grupos:
                v = inter(n["grupo"], g["box"]) / max(1e-9, area(n["grupo"]))
                if v > bestv:
                    gid, bestv = g["id"], v
            if bestv < 0.5:
                gid = None
        mem, hs = [], []
        if gid is not None:
            g = next(g for g in grupos if g["id"] == gid)
            mem = covered_members({"box": rb(n["box"]), "n": n["n"], "bracket": rb(n.get("bracket"))}, g)
            hs = [h for i in mem for h in g["members"][i]["heads"]]
        numeros.append({"box": rb(n["box"]), "n": n["n"], "bracket": rb(n.get("bracket")), "grupo": gid, "members": mem, "heads": hs, "pentagrama": n.get("pentagrama"), "score": round(float(n["score"]), 4)})

    # --- trinos
    trinos = []
    for t in sorted([t for t in raw["otros"]["trinos"] if t["score"] >= THR["trinos"]], key=lambda t: ctr(t["box"])[0]):
        nb = (t.get("note") or {}).get("box")
        trinos.append({"box": rb(t["box"]), "kind": t["kind"], "wave": rb(t.get("wave")), "head": nearest_head(nb, 2 * MERGE_PX) if nb else None,
                       "alteracion": ({"box": rb(t["alteracion"]["box"]), "kind": t["alteracion"]["kind"]} if t.get("alteracion") else None), "pentagrama": t.get("pentagrama"), "score": round(float(t["score"]), 4)})

    # --- what the detectors dropped
    dropped += _norm_dropped("grupos", G.get("dropped"), "grupo")
    dropped += _norm_dropped("figuras", F.get("dropped"), "figura")
    dropped += _norm_dropped("adornos", AD.get("dropped"), "adorno")
    # a head a detector dropped that is an orphan now says why in its own ``why``: not told twice
    dropped = [d for d in dropped if not (d["item"] == "head" and d["detector"] in ("figuras", "adornos") and d["box"] and any(dist(d["box"], h["box"]) <= MERGE_PX for h in heads))]
    dropped += _norm_dropped("claves", C.get("dropped"), "clave")
    dropped += _norm_dropped("alteraciones", raw["alteraciones"].get("dropped"), "alteracion")
    dropped += _norm_dropped("octavas", raw["octavas"].get("dropped"), "octava")
    dropped += _norm_dropped("puntillos", P.get("dropped"), "puntillo")
    dropped += _norm_dropped("otros", raw["otros"].get("dropped"), "trino")

    scene = {"version": VERSION, "image": image, "staffs": staffs_json(staffs, staff_meta), "compases": compases or [], "bars": bars or [], "heads": heads, "grupos": grupos, "figuras": figuras, "adornos": adornos, "orphans": orphans,
             "silencios": sils, "alteraciones": alts, "puntillos": puntillos, "numeros": numeros, "claves": claves, "armaduras": armaduras, "octavas": octavas, "trinos": trinos, "dropped": dropped,
             "params": dict(params or {"runs": RUNS, "thresholds": THR}), "timing": timing or {}}
    if moved_heads:  # the heads that the ledger rule took to the other pentagrama of their gap (head id, from, to, why)
        scene["params"]["ledger"] = [{"head": hid[c["i"]], "old": c["old"], "new": c["new"], "why": c["why"], "old_place": c["old_place"], "place": c["place"]} for c in moved_heads if c["i"] in hid]
    return jsonable(scene)


# ------------------------------------------------------------------------------------------------------------------------------ the checks of a scene

KEYS = ("version", "image", "staffs", "compases", "bars", "heads", "grupos", "figuras", "adornos", "orphans", "silencios", "alteraciones", "puntillos", "numeros", "claves", "armaduras", "octavas", "trinos", "dropped", "params", "timing")
HEAD_KEYS = ("id", "box", "pentagrama", "place", "hollow", "small", "score", "owner", "of", "why")


def check_scene(s: dict) -> list:
    """the problems of a scene (an empty list: right): every key of README section 3, every id reference resolves, every head has one owner, ``orphans`` = the heads with owner orphan"""
    bad = []
    for k in KEYS:
        if k not in s:
            bad.append(f"missing key {k}")
    if bad:
        return bad
    for k in ("kind", "id", "pdf", "page", "linea", "size", "origin", "zoom", "space", "box_pt"):
        if k not in s["image"]:
            bad.append(f"image.{k} missing")
    heads = {h["id"]: h for h in s["heads"]}
    if len(heads) != len(s["heads"]):
        bad.append("duplicate head ids")
    for h in s["heads"]:
        for k in HEAD_KEYS:
            if k not in h:
                bad.append(f"head {h.get('id')} lacks {k}")
        if h.get("owner") not in ("grupo", "figura", "adorno", "orphan"):
            bad.append(f"head {h['id']} owner {h.get('owner')}")
        if (h.get("owner") == "orphan") != bool(h.get("why")):
            bad.append(f"head {h['id']}: why {h.get('why')!r} with owner {h.get('owner')}")
    units = {}
    for lst in ("grupos", "figuras", "adornos", "silencios", "alteraciones", "claves"):
        for u in s[lst]:
            if u["id"] in units:
                bad.append(f"duplicate id {u['id']}")
            units[u["id"]] = lst
    held: dict = {}  # head id -> the units that list it
    for g in s["grupos"]:
        for m in g["members"]:
            for h in m["heads"]:
                held.setdefault(h, []).append(g["id"])
    for f in s["figuras"]:
        for h in f["heads"]:
            held.setdefault(h, []).append(f["id"])
    for a in s["adornos"]:
        for m in a["members"]:
            for h in m["heads"]:
                held.setdefault(h, []).append(a["id"])
    for h, us in held.items():
        if h not in heads:
            bad.append(f"head {h} of {us} does not exist")
            continue
        if len(us) != 1:
            bad.append(f"head {h} held by {us}")
        elif heads[h]["owner"] == "orphan" or heads[h]["of"] != us[0]:
            bad.append(f"head {h}: owner {heads[h]['owner']}/{heads[h]['of']} but listed by {us[0]}")
    for h in s["heads"]:
        if h["owner"] == "orphan":
            if h["id"] in held:
                bad.append(f"orphan {h['id']} held by {held[h['id']]}")
            if h["of"] is not None:
                bad.append(f"orphan {h['id']} has of {h['of']}")
        else:
            if h["id"] not in held:
                bad.append(f"head {h['id']} owner {h['owner']} but no unit lists it")
            elif units.get(h["of"]) != {"grupo": "grupos", "figura": "figuras", "adorno": "adornos"}[h["owner"]]:
                bad.append(f"head {h['id']} owner {h['owner']} of {h['of']}")
    if sorted(s["orphans"]) != sorted(h["id"] for h in s["heads"] if h["owner"] == "orphan"):
        bad.append("orphans != heads with owner orphan")
    for a in s["alteraciones"]:
        if a["head"] is not None and a["head"] not in heads:
            bad.append(f"alteracion {a['id']} head {a['head']}")
    sil_ids = {x["id"] for x in s["silencios"]}
    for p in s["puntillos"]:
        if p["head"] is not None and p["head"] not in heads:
            bad.append("puntillo head " + str(p["head"]))
        if p["silencio"] is not None and p["silencio"] not in sil_ids:
            bad.append("puntillo silencio " + str(p["silencio"]))
        if p["of"] == "silencio" and p["silencio"] is None:
            bad.append("puntillo of silencio with no silencio")
    gids = {g["id"] for g in s["grupos"]}
    gby = {g["id"]: g for g in s["grupos"]}
    for n in s["numeros"]:
        if n["grupo"] is not None and n["grupo"] not in gids:
            bad.append("numero grupo " + str(n["grupo"]))
        for k in ("members", "heads"):
            if k not in n:
                bad.append(f"numero lacks {k}")
        if n.get("grupo") is None and (n.get("members") or n.get("heads")):
            bad.append("numero with members but no grupo")
        elif n.get("grupo") is not None:
            ms = gby[n["grupo"]]["members"]
            if any(not (isinstance(i, int) and 0 <= i < len(ms)) for i in n.get("members", [])):
                bad.append(f"numero members {n.get('members')} out of the grupo's {len(ms)}")
            elif sorted(n.get("heads", [])) != sorted(h for i in n.get("members", []) for h in ms[i]["heads"]):
                bad.append("numero heads are not the heads of its members")
    for t in s["trinos"]:
        if t["head"] is not None and t["head"] not in heads:
            bad.append("trino head " + str(t["head"]))
    nb = len(s["bars"])
    for c in s["compases"]:
        for k in ("left", "right"):
            if not (isinstance(c[k], int) and 0 <= c[k] < nb):
                bad.append(f"compas {c.get('index')} {k} bar {c[k]}")
    for st in s["staffs"]:
        if not st["lines"] or any(len(r) != 6 for r in st["lines"]):
            bad.append(f"staff {st['index']} lines")
    return bad
