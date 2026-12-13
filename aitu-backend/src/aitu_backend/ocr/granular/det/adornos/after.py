# Copied from aitu-backend/ocr/lab/granular/det/adornos/after.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""Rules on the units (``predict.build``) before they become adornos, from what was seen on the 169 full líneas of val (2026-12-11):

1. ``join_chords``: the pieces of one grace chord (its heads stand in one column) are one figura; a head of that column that another rule put aside comes back.
2. ``no_palo``: a small head with no palo that the head network is not sure of is a rest, a letter or a piece of a chord: not an adorno (logged in ``dropped``; the Figuras sueltas detector still has it if it is a note).
   One it is sure of keeps its place; a nota de adorno alone is a corchea at least, so its figure is 8.
3. ``join_grupos``: two grupos whose líneas gruesas are one and the same print (they lie on one line and the ink between them is black) are one grupo, with the notes that stand between them.
4. ``cues``: the notes of another instrument printed small keep the time of the compás (``sm``): they are ``in_time``."""
from __future__ import annotations
import numpy as np
from ..figuras import predict as FP

SP = 24.0
COL, GAP, BACK = 14.0, 4.0, 2.3      # px between the centres of two heads of a column; spaces between a piece and its chord; spaces between a lost head and its chord


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def _heads(u): return [h for m in u["members"] for h in m["heads"]]


def _col(u): return sum(ctr(h["box"])[0] for h in _heads(u)) / len(_heads(u))


def _gap(u, box): return min(abs(ctr(h["box"])[1] - ctr(box)[1]) for h in _heads(u)) / SP


def join_chords(units, heads, place, dropped):
    """``heads``: all the heads of both reads; ``place(box)`` -> the step of a head"""
    figs = [u for u in units if u["kind"] == "figura"]
    whole = [u for u in figs if u["members"][0]["palo"] and (u.get("slash") or u["members"][0]["ganchos"])]; gone = []
    piece = [u for u in figs if u not in whole and not u.get("slash")]
    for _ in range(3):
        for p in piece:
            if p in gone: continue
            c = [u for u in whole if abs(_col(u) - _col(p)) <= COL and min(_gap(u, h["box"]) for h in _heads(p)) <= GAP]
            if not c: continue
            u = min(c, key=lambda u: min(_gap(u, h["box"]) for h in _heads(p)))
            u["members"][0]["heads"] += [h for h in _heads(p) if not any(abs(ctr(h["box"])[1] - ctr(o["box"])[1]) < 8 for o in _heads(u))]; gone.append(p); u["joined"] = u.get("joined", 0) + 1
    for u in whole:   # the heads that another rule put aside
        if not u.get("slash"): continue
        for _ in range(4):
            new = [h for h in heads if h["score"] >= 0.3 and h["ratio"] <= 0.92 and abs(_col(u) - ctr(h["box"])[0]) <= 0.7 * COL and 8 < _gap(u, h["box"]) * SP <= BACK * SP and not any(
                abs(ctr(h["box"])[0] - ctr(o["box"])[0]) <= 8 and abs(ctr(h["box"])[1] - ctr(o["box"])[1]) <= 8 for v in units for o in _heads(v))]
            if not new: break
            h = new[0]; u["members"][0]["heads"].append({"box": h["box"], "place": place(h["box"]), "hollow": False}); u["joined"] = u.get("joined", 0) + 1
            dropped[:] = [d for d in dropped if not (d.get("item") == "head" and d.get("box") and abs(ctr(d["box"])[0] - ctr(h["box"])[0]) <= 7 and abs(ctr(d["box"])[1] - ctr(h["box"])[1]) <= 7)]
    for u in whole: u["members"][0]["heads"].sort(key=lambda h: ctr(h["box"])[1])
    return [u for u in units if u not in gone]


def _ends(u):
    """the líneas gruesas of a grupo at their left and at their right end: (x, top y, bottom y), and the slope"""
    pts = [p for q in u["polys"] for p in q["points"]]; xs = [p[0] for p in pts]; xl, xr = min(xs), max(xs)
    L = [p[1] for p in pts if p[0] - xl < 8]; R = [p[1] for p in pts if xr - p[0] < 8]
    return (xl, min(L), max(L)), (xr, min(R), max(R)), (0.5 * (min(R) + max(R)) - 0.5 * (min(L) + max(L))) / max(1.0, xr - xl)


def join_grupos(units, img):
    g = [u for u in units if u["kind"] == "grupo" and u["polys"]]
    for a in g:
        while a in units:
            hit = None
            for b in g:
                if b is a or b not in units: continue
                _, (xa, ta, ba), ka = _ends(a); (xb, tb, bb), _, kb = _ends(b); gap = xb - xa
                if not 0 < gap <= 4 * SP or abs(ka - kb) > 0.12: continue
                ya, yb = 0.5 * (ta + ba), 0.5 * (tb + bb)
                if abs(ya + ka * gap - yb) > 0.4 * SP: continue
                xs = np.arange(int(xa), int(xb) + 1); ys = np.round(ya + (yb - ya) * (xs - xa) / gap).astype(int)
                if not (0 <= ys.min() - 3 and ys.max() + 3 < img.shape[0]) or np.mean([img[y - 3:y + 4, x].min() < 140 for x, y in zip(xs, ys)]) < 0.98: continue
                hit = b; break
            if hit is None: break
            _, (xa, ta, ba), _ = _ends(a); (xb, tb, bb), _, _ = _ends(hit)
            a["polys"] = a["polys"] + hit["polys"] + [{"level": 1, "stub": False, "points": [[xa, ta], [xb, tb], [xb, bb], [xa, ba]]}]
            a["members"] += hit["members"]; a["score"] = min(a["score"], hit["score"]); a["joined"] = a.get("joined", 0) + 1; units = [u for u in units if u is not hit]
            for u in [u for u in units if u["kind"] == "figura" and not u["members"][0]["palo"] and xa - SP <= _col(u) <= xb + SP]:   # a note between them
                m = u["members"][0]; near = min(a["members"], key=lambda o: abs(ctr(o["heads"][0]["box"])[0] - _col(u))); h = m["heads"][0]["box"]; up = ctr(h)[1] > 0.5 * (ta + bb); x = (h[2] - 1) if up else (h[0] + 1); y1 = 0.5 * (ta + bb)
                m.update(palo=[x - 1.5, min(y1, ctr(h)[1]), x + 1.5, max(y1, ctr(h)[1])], up=up, figure=near["figure"], ganchos=near["ganchos"]); a["members"].append(m); units = [v for v in units if v is not u]
    return units


def no_palo(units, dropped):
    out = []
    for u in units:
        m = u["members"][0]
        if u["kind"] == "figura" and not m["palo"]:
            if u["score"] <= 0.6:
                dropped.append({"item": "figura", "rule": "no-palo", "box": _heads(u)[0]["box"], "heads": [h["box"] for h in _heads(u)], "score": u["score"]}); continue
            if m["figure"] == 4: m["figure"], m["ganchos"] = 8, 1; u["flags"] = u.get("flags", []) + ["no-palo"]
        out.append(u)
    return out


def is_cue(u, n_four: int, img) -> bool:
    """a small note in time: a negra; a note with no slash whose head is more than 0.75 of a normal one; with one, more than 0.8 and a línea gruesa at its palo; any single one with no slash where two negras or more are small"""
    if u["kind"] != "figura": return False
    m = u["members"][0]
    if not m["palo"]: return n_four >= 2
    return (m["figure"] == 4 and (not u.get("slash") or n_four >= 2)) or (u["ratio"] > 0.75 and not u.get("slash")) or (u["ratio"] > 0.8 and FP.under_bar(img, {**m, "heads": m["heads"]})) or (n_four >= 2 and not u.get("slash"))


def cues(units, img):
    n = sum(1 for u in units if u["kind"] == "figura" and u["members"][0]["palo"] and u["members"][0]["figure"] == 4)
    for u in units: u["cue"] = is_cue(u, n, img)
