# Copied from aitu-backend/ocr/lab/granular/det/adornos/alts.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The alteraciones of the notas de adorno: the signs of the finished detector ``alteraciones`` (r2) that stand before a small head. A sign belongs to the nearest head on its right (the heads of the
normal notes count: a sign nearer to a normal note is that note's), at most 1.5 spaces away, at the same place (one half space more or less)."""
from __future__ import annotations
SP = 24.0
MAX_GAP = 1.5 * SP


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def assign(adornos: list, alts: list, heads: list) -> list:   # heads: boxes
    """fills ``a["alteraciones"]`` of every adorno; ``alts`` = the ``alteraciones`` of the detector, ``heads`` = the boxes of every head of the image (the normal ones too, to give a sign to the nearest)"""
    pool = []   # (box, place, adorno index, member index, head index) of the adornos' heads; the others have adorno index None
    for ai, a in enumerate(adornos):
        for mi, m in enumerate(a["members"]):
            for hi, h in enumerate(m["heads"]): pool.append((h["box"], h["place"], ai))
    for a in adornos: a["alteraciones"] = []
    for s in alts:
        sb = s["box"]; best = None
        for hb, pl, ai in pool:
            gap = hb[0] - sb[2]
            if -6 <= gap <= MAX_GAP and abs(pl - s["place"]) <= 1 and abs(ctr(hb)[1] - ctr(sb)[1]) <= 1.6 * SP:
                if best is None or gap + 4 * abs(pl - s["place"]) < best[0]: best = (gap + 4 * abs(pl - s["place"]), ai, hb, pl)
        if best is None: continue
        near = min((hb[0] - sb[2] for hb in heads if -6 <= hb[0] - sb[2] <= MAX_GAP and abs(ctr(hb)[1] - ctr(sb)[1]) <= 1.6 * SP and not any(abs(ctr(hb)[0] - ctr(p[0])[0]) <= 6 and abs(ctr(hb)[1] - ctr(p[0])[1]) <= 6 for p in pool)), default=None)
        if near is not None and near + 2 < best[2][0] - sb[2]: continue   # a normal head is nearer: the sign is its
        adornos[best[1]]["alteraciones"].append({"box": [round(float(v), 1) for v in sb], "kind": s["kind"], "place": int(best[3]), "small": bool(s.get("small")), "score": s.get("score")})
    return adornos
