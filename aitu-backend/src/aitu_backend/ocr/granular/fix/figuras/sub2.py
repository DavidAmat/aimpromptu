# Copied from aitu-backend/ocr/lab/granular/fix/figuras/sub2.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""3B.4.12: the own beams of the members of a two-member grupo whose beam thickness the subgrupos step could not measure (a post hoc step, family "figuras").

``fix.subgrupos.step`` (3B.4.8, hard rule 8: a member's figure comes from its own líneas gruesas; a staff line is never a línea gruesa) refuses a grupo when no column between two members shows as many separate runs as
the polys have levels (``ink.beam_metrics_n`` samples = 0): in a grupo of two members (8. 16) the one beam often lies on a staff line. Here such a grupo, and only such a grupo, takes the ink count of an inner side with
the default beam thickness, only to LOWER a count by one (a staff line next to a stub taken as one more level; the user's G5 crop chopin variations p0010 l3 c2: A4 32 -> 16). The other inner side must agree with the
net (``subgrupos.step.decide``). Polys updated as the subgrupos step does. ``ON = False`` (or ``on=False``): a deep copy of the input. Changes in ``scene["params"]["figuras_sub2"]``.
"""

from __future__ import annotations

import copy
from dataclasses import replace

from ..subgrupos import step as SG

ON = True
CFG = replace(SG.CFG, min_samples=0, up=False)


def apply(scene: dict, img=None, on: bool | None = None):
    out = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return out, {"changes": 0, "on": False}
    log = []
    for g in out.get("grupos", []):
        if len(g.get("members", [])) != 2:
            continue
        meas = SG.sides_of(out, img, g, CFG)
        if meas.get("ns", 0) > 0:  # measured: the subgrupos step already decided
            continue
        for r in SG.decide(meas, CFG):
            m = g["members"][r["member"]]
            old = m.get("figure")
            m[r["side"]] = int(r["new"])
            m["figure"] = SG.FIG[max(int(m.get("left") or 0), int(m.get("right") or 0))]
            added, removed = SG.update_polys(out, img, g, r, meas, CFG)
            log.append({"grupo": g["id"], "member": r["member"], "side": r["side"], "old": r["net"], "new": r["new"], "figure": [old, m["figure"]], "cols": r["cols"],
                        "polys_added": added, "polys_removed": removed})
    if log:
        out["params"] = dict(out.get("params") or {}, figuras_sub2={"changes": log})
    return out, {"changes": len(log)}


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on=False)
