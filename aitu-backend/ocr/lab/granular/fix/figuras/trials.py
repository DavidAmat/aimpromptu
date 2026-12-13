"""Small trial steps of 3B.4.12 (post hoc, scene-7 scene in -> scene out), for ``scene7.run7 --step lab.granular.fix.figuras.trials:<name>``."""

from __future__ import annotations

from dataclasses import replace

from ..subgrupos import step as SG


def sub0(scene, img):
    """the subgrupos step again with ``min_samples=0``: a grupo whose beam thickness could not be measured (two members, the beam on a staff line) still takes the ink count of a side"""
    return SG.apply(scene, img, on=True, cfg=replace(SG.CFG, min_samples=0))


def sub2down(scene, img):
    """the subgrupos step again, only on grupos of two members whose beam thickness could not be measured, only lowering a count (a staff line taken for a línea gruesa)"""
    import copy

    out = copy.deepcopy(scene)
    cfg = replace(SG.CFG, min_samples=0, up=False)
    log = []
    for g in out.get("grupos", []):
        if len(g.get("members", [])) != 2:
            continue
        meas = SG.sides_of(out, img, g, cfg)
        if meas.get("ns", 0) > 0:
            continue
        for r in SG.decide(meas, cfg):
            m = g["members"][r["member"]]
            m[r["side"]] = int(r["new"])
            m["figure"] = SG.FIG[max(int(m.get("left") or 0), int(m.get("right") or 0))]
            SG.update_polys(out, img, g, r, meas, cfg)
            log.append({"grupo": g["id"], "member": r["member"], "side": r["side"], "old": r["net"], "new": r["new"]})
    if log:
        out["params"] = dict(out.get("params") or {}, figuras_sub2={"changes": log})
    return out, {"changes": len(log)}
