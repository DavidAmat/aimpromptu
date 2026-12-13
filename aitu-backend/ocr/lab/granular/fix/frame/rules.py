"""The rule checks of 3B.4.14 (heads missing or extra, and the frame) for ``lab/granular/rules/run.py`` (contract ``rules/README.md`` section 1). Rules of music notation the scene broke in scene-7, as code:

- ``second-same-side``: two heads of one stem (a grupo member, a figura, an adorno member) in one pentagrama, on the same side of the stem (their boxes overlap in x by half the narrower head), a second apart
  (places differ by one). The format, section 4: "Heads on the same side of a stem are always a third or more apart". Scene-7: 8 such pairs in the three sets, one head wrong in each.
- ``gap-head-alone``: a head between two pentagramas (outside both) that is the only head of its grupo in its pentagrama while every other head of the grupo stands in the other pentagrama of that gap. A head on
  ledger lines belongs to the pentagrama its ledger lines continue (format section 9); a grupo of one hand with one head given to the other hand is that fault (mozart pc3 p0003 l7).
- ``key-change-unread``: an armadura of kind ``cambio-con-becuadros`` in the crop: the reader reads only sostenidos / bemoles / becuadros, so the change of armadura is lost.
- ``clef-dropped-start``: a clave the detector dropped only as ``before-the-pentagrama`` that reaches 1.5 spaces over its staff's start, with no clave of that staff at the línea start: the clef of a línea is lost
  (checked on the línea, reported on a crop that holds the línea start).
The octava rule (a dropped line with a digit at its start) needs the image: it is ``octavas.py`` itself, not a check here.

Nothing of ``scene`` is changed; the truth is never used.
"""

from __future__ import annotations

import numpy as np

from .sameside import CFG, _same_side, units_of

SP = 24.0
RULES = {
    "second-same-side": "two heads of one stem on the same side a second apart",
    "gap-head-alone": "a head between two staffs alone in its pentagrama, the rest of its grupo in the other one",
    "key-change-unread": "a change of armadura held as cambio-con-becuadros (the reader skips it)",
    "clef-dropped-start": "a línea-start clave dropped as before-the-pentagrama and no clave of that staff at the start",
}


def _top_bot(st, x):
    r = np.array(st["lines"], float)
    if r.ndim != 2 or r.shape[1] < 6:
        return None
    return float(np.interp(x, r[:, 0], r[:, 1])), float(np.interp(x, r[:, 0], r[:, 5]))


def _in_gap(scene, h):
    """the (upper, lower) staff indexes whose gap holds the head's centre, or None"""
    cx, cy = (h["box"][0] + h["box"][2]) / 2, (h["box"][1] + h["box"][3]) / 2
    tb = []
    for st in scene.get("staffs", []):
        if st.get("x0", 0) - 40 <= cx <= st.get("x1", 1e9) + 40:
            v = _top_bot(st, cx)
            if v:
                tb.append((v[0], v[1], st["index"]))
    tb.sort()
    for (_t0, b0, i0), (t1, _b1, i1) in zip(tb, tb[1:]):
        if b0 < cy < t1:
            return i0, i1
    return None


def _box2(a, b):
    return [min(a["box"][0], b["box"][0]), min(a["box"][1], b["box"][1]), max(a["box"][2], b["box"][2]), max(a["box"][3], b["box"][3])]


def check(scene: dict, reading: str, boxes: dict | None) -> list[dict]:
    out = []
    H = {h["id"]: h for h in scene.get("heads", [])}
    for kind, uid, ids in units_of(scene):
        hs = [H[i] for i in ids if i in H]
        for i in range(len(hs)):
            for j in range(i + 1, len(hs)):
                a, b = hs[i], hs[j]
                if a["pentagrama"] == b["pentagrama"] and abs(a["place"] - b["place"]) == 1 and _same_side(a, b, CFG):
                    out.append({"rule": "second-same-side", "detail": f"{kind} {uid}: {a['id']} place {a['place']} and {b['id']} place {b['place']} on one side of the stem",
                                "box": _box2(a, b), "heads": [a["id"], b["id"]]})
    for g in scene.get("grupos", []):
        hs = [H[x] for m in g.get("members", []) for x in m.get("heads", []) if x in H]
        for h in hs:
            pair = _in_gap(scene, h)
            if pair is None or h["pentagrama"] not in pair:
                continue
            other = pair[1] if h["pentagrama"] == pair[0] else pair[0]
            rest = [o for o in hs if o["id"] != h["id"]]
            inside = [o for o in rest if _in_gap(scene, o) is None]
            if inside and all(o["pentagrama"] == other for o in inside) and not any(o["pentagrama"] == h["pentagrama"] for o in rest):
                out.append({"rule": "gap-head-alone", "detail": f"grupo {g['id']}: head {h['id']} in pentagrama {h['pentagrama']} (gap {pair}), the rest of the grupo in {other}",
                            "box": list(h["box"]), "heads": [h["id"]]})
    for a in scene.get("armaduras", []):
        if a.get("kind") == "cambio-con-becuadros":
            out.append({"rule": "key-change-unread", "detail": f"armadura cambio-con-becuadros of {a.get('count')} signs, pentagrama {a.get('pentagrama')}", "box": list(a["box"])})
    lin, shift = scene.get("_linea"), scene.get("_shift") or [0, 0]
    if lin is not None and shift[0] <= 2 * SP:  # the crop holds the línea start
        claves = lin.get("claves", [])
        for d in lin.get("dropped", []):
            if d.get("detector") != "claves" or d.get("item") != "clave" or d.get("why") != "before-the-pentagrama" or not d.get("box"):
                continue
            b = d["box"]
            cy = (b[1] + b[3]) / 2
            for st in lin.get("staffs", []):
                x0 = st.get("x0", 0)
                tb = _top_bot(st, x0)
                if not tb or not (tb[0] - SP <= cy <= tb[1] + SP):
                    continue
                if b[2] >= x0 + 1.5 * SP and not any(c.get("pentagrama") == st["index"] and c["box"][0] < x0 + 6 * SP for c in claves):
                    out.append({"rule": "clef-dropped-start", "detail": f"clave {b} dropped before-the-pentagrama, staff {st['index']} has no línea-start clave",
                                "box": [b[0] - shift[0], b[1] - shift[1], b[2] - shift[0], b[3] - shift[1]]})
                break
    return out
