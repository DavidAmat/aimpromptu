# Copied from aitu-backend/ocr/lab/granular/det/adornos/rules.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""The user's hard rules on every predicted nota de adorno (``det/README.md`` sections 2.1, 8, 10 and 11), run by ``predict.build`` on EVERY adorno and by the tests / the measure: ``check(a, ic, gstaffs, others)`` ->
[rule names] (empty = it obeys them).

- every head box holds ink and its whole head, tight (``empty``, ``white-border``), none lies over the lines of another pentagrama (``head-in-other-pentagrama``): ``figuras.rules.check`` on each member;
- a palo of a figura is one run of ink from its head to its tip, its box centred on it (``palo-*``, as the figuras detector; a slash crossing it is no break); the palos of a grupo come out of the grupo detector (``check_grupos``);
- a línea gruesa only where a palo of the grupo comes out of it, one pack, none in a pentagrama where the grupo has no head, the box not taller than its pack (``check_grupos``: a, b, c, d, e); a poly that no palo
  touches is cut away by ``fix_polys`` and what is left is checked again;
- nothing else in the box: no head of another note (``other-note-in-box``) inside the box of a figura (a grupo spans its notes: only a normal head standing ON a head of the grupo counts);
- a slash and a gancho are inside the box.
``fix`` puts right what it can; what it cannot is flagged (``a["flags"]``), never dropped: a printed note is never lost (the orchestrator, 2026-12-10)."""
from __future__ import annotations
import numpy as np
from ..figuras import rules as FR
from .. import check_grupos as CG

SP = 24.0


def ctr(b): return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def member_as_figura(a, m):
    return {"heads": m["heads"], "pentagrama": a["pentagrama"], "palo": m.get("palo"), "up": m.get("up"), "gancho": m.get("gancho"), "palo_broken": True}   # palo checks are the grupo detector's (a grupo) / done below (a figura)


def check(a: dict, ic, gstaffs=None, others=None) -> list[str]:
    v = []
    for m in a["members"]:
        f = member_as_figura(a, m)
        if a["kind"] == "grupo" and m["heads"]:   # a grupo may stand between the two pentagramas: each member is checked against the pentagrama of its own heads
            x, y = ctr(m["heads"][0]["box"]); pg = ic.place(x, y)[0]; f["pentagrama"] = pg if pg is not None else a["pentagrama"]
        if a["kind"] == "figura" and m.get("palo") and not a.get("palo_broken"): f["palo_broken"] = False
        vv = FR.check(f, ic)
        if a.get("slash"): vv = [r for r in vv if r != "palo-broken"]   # the slash crosses the palo: the run of ink is broken by it, by the print
        v += vv
    if a["kind"] == "grupo" and a.get("polys"):
        g = {"members": [{"palo": m["palo"], "heads": [h["box"] for h in m["heads"]], "up": m.get("up")} for m in a["members"] if m.get("palo")], "polys": a["polys"]}
        ink = (ic.img < CG.INK).astype(np.uint8)
        v += ["grupo-" + c for c, _ in CG.check_grupo(g, ink, gstaffs) if c != "n"]
    if others:
        x0, y0, x1, y1 = a["box"]; mine = [h["box"] for m in a["members"] for h in m["heads"]]
        for b in others:
            cx, cy = ctr(b)
            if x0 < cx < x1 and y0 < cy < y1 and not any(abs(cx - ctr(h)[0]) <= 6 and abs(cy - ctr(h)[1]) <= 8 for h in mine):
                if a["kind"] == "figura" or any(abs(cx - ctr(h)[0]) <= 0.7 * (h[2] - h[0]) and abs(cy - ctr(h)[1]) <= 0.7 * (h[3] - h[1]) for h in mine): v.append("other-note-in-box"); break
    return sorted(set(v))


def fix_polys(a: dict, ic, gstaffs=None) -> list[dict]:
    """cut away the polys that no palo of the grupo touches (rule ``a``); returns what was cut"""
    cut = []
    if a["kind"] != "grupo" or not a.get("polys"): return cut
    ink = (ic.img < CG.INK).astype(np.uint8)
    for _ in range(4):
        g = {"members": [{"palo": m["palo"], "heads": [h["box"] for h in m["heads"]], "up": m.get("up")} for m in a["members"] if m.get("palo")], "polys": a["polys"]}
        bad = [int(w.split()[1]) for c, w in CG.check_grupo(g, ink, gstaffs) if c == "a"]
        if not bad: break
        for j in sorted(bad, reverse=True): cut.append(a["polys"].pop(j))
    return cut
