# Copied from aitu-backend/ocr/lab/granular/fix/figuras/counts.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""3B.4.12 (kind D) the beam counts of grupo members, once more: a post hoc step ``scene JSON in -> scene JSON out`` (family "figuras").

``fix.subgrupos.step`` (3B.4.8) changes an inner side by one against the ink count (``subgrupos.ink.side_count``) only when the grupo's other inner sides agree with the net, so a grupo of two members (8. 16: the facing
sides are the only inner sides, and the two of them disagree when the truth is mixed) is never changed by it. This step takes the ink count of an inner side of a grupo of ``SIZES`` members without that agreement
(``min_others`` 0) when every column agrees (``min_cols``), the count differs from the net's by one in a direction in ``DIRS``, and the beam thickness was measured (``min_samples``) or not (0: the defaults).
Polys follow as in the subgrupos step. Changes in ``scene["params"]["figuras_counts"]``. ``ON = False`` (or ``on=False``): a deep copy of the input.

    run7 --step aitu_backend.ocr.granular.fix.figuras.counts:step         # this step alone
    run7 --step aitu_backend.ocr.granular.fix.figuras.counts:chain_step   # the figuras chain, then this step
"""

from __future__ import annotations

import copy
from dataclasses import replace

from ..subgrupos import step as SG
from . import chain

ON = True
SIZES = tuple(range(2, 64))
UP = False
DOWN = True
MIN_OTHERS = 0
MIN_SAMPLES = 0  # beam thickness measured on at least this many columns (grupos of more than two members)
MIN_SAMPLES2 = 0  # (grupos of two members: the one beam often lies on a staff line, nothing can be measured)
PAIR_EXCL = True
MIN_COLS = 2
T_MAX = 0.8  # SP: a grupo whose measured beam thickness is more than this has its levels merged in the print (the thickness of two beams): no count by thickness


def cfg(n: int = 3):
    return replace(SG.CFG, min_others=MIN_OTHERS, min_samples=MIN_SAMPLES2 if n == 2 else MIN_SAMPLES, up=UP, down=DOWN, pair_excl=PAIR_EXCL, t_max=T_MAX, min_cols=MIN_COLS)


def apply(scene: dict, img=None, on: bool | None = None):
    out = copy.deepcopy(scene)
    if not (ON if on is None else on) or img is None:
        return out, {"changes": 0, "on": False}
    log = []
    for g in out.get("grupos", []):
        if len(g.get("members", [])) not in SIZES:
            continue
        c = cfg(len(g["members"]))
        meas = SG.sides_of(out, img, g, c)
        for r in SG.decide(meas, c):
            m = g["members"][r["member"]]
            old = m.get("figure")
            m[r["side"]] = int(r["new"])
            m["figure"] = SG.FIG[max(int(m.get("left") or 0), int(m.get("right") or 0))]
            added, removed = SG.update_polys(out, img, g, r, meas, c)
            log.append({"grupo": g["id"], "member": r["member"], "side": r["side"], "old": r["net"], "new": r["new"], "figure": [old, m["figure"]], "cols": r["cols"], "polys_added": added, "polys_removed": removed})
    if log:
        out["params"] = dict(out.get("params") or {}, figuras_counts={"changes": log})
    return out, {"changes": len(log)}


def step(scene: dict, img=None):
    return apply(scene, img)


def off(scene: dict, img=None):
    return apply(scene, img, on=False)


def chain_step(scene: dict, img=None):
    """the figuras chain, which ends with this step since 3B.4.12's final (``chain.ORDER``)"""
    return chain.apply(scene, img)
