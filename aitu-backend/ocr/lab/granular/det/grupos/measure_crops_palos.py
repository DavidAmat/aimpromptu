"""Second number of the whole-crop measure: members and figures right WHATEVER THE HEADS (palos only).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.measure_crops_palos --pred DIR --crops FILE [--list-failures] [--splits train,dev]

Uses the truth of the official crops measure (``lab/granular/det/measure_grupos_crops.py``: the truth grupos of the ``.ann``, a member = a stem position with its
x = the x of its heads) but matches a predicted member to a truth member by the x of its PALO alone (|x palo - x truth| <= 1 staff space, one to one, cheapest total
|dx|): the heads of the prediction are never read, because in the final reader the heads come from another detector. Two outcomes per truth grupo:
``palos`` = some predicted grupo has exactly the truth's members (one to one); ``palos+figures`` = and every member's figure is the truth's. The official measure's
own number (heads included) is printed beside, recomputed from the same predictions. ``--splits`` allows other crop splits of ``splits-3.1.csv`` than the default
(train, dev: the official check still refuses val and test; the granular-val crops are pasajes train/dev crops).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from lab.granular.det import measure_grupos_crops as MC
from lab.granular.det.measure_grupos import assign, cx

GATE = 1.0 * MC.SP


def pred_palos(pred: dict) -> list[dict]:
    out = []
    for gi, g in enumerate(pred.get("grupos", [])):
        ms = [{"x": cx(m["palo"]), "figure": m["figure"]} for m in sorted(g.get("members", []), key=lambda m: cx(m["palo"]))]
        if len(ms) >= 2:
            out.append({"gi": gi, "score": float(g.get("score", 1.0)), "members": ms})
    return out


def ok(p, t) -> bool:
    return t["x"] is None or abs(p["x"] - t["x"]) <= GATE


def cost(p, t) -> float:
    return abs(p["x"] - (t["x"] or p["x"]))


def one_crop(cid: str, truth: dict, pred: dict | None, thr: float = 0.0) -> list[dict]:
    pgs = [g for g in pred_palos(pred or {}) if g["score"] >= thr]
    rows = []
    for G in truth["grupos"]:
        nG = len(G["members"])
        best = None
        for g in pgs:
            pairs = assign(g["members"], G["members"], ok, cost)
            if len(pairs) == nG and len(g["members"]) == nG:
                figs = all(g["members"][i]["figure"] == G["members"][j]["figure"] for i, j in pairs)
                best = (figs, g["gi"]) if best is None or (figs and not best[0]) else best
        rows.append({"crop": cid, "gid": G["gid"], "subgrupo": G["subgrupo"], "n_members": nG, "palos": best is not None, "palos_figures": bool(best and best[0])})
    return rows


def run(pred_dir: Path, crops: list[str], thr: float = 0.0, splits=MC.ALLOWED) -> dict:
    MC.check_crops(crops)
    rows = []
    for cid in crops:
        truth = MC.truth_of(cid)
        if truth is None:
            continue
        p = Path(pred_dir) / f"{cid}.json"
        rows += one_crop(cid, truth, json.loads(p.read_text()) if p.is_file() else None, thr)
    n = len(rows)
    return {"truth_grupos": n, "palos": sum(r["palos"] for r in rows), "palos_figures": sum(r["palos_figures"] for r in rows), "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, type=Path)
    ap.add_argument("--crops", required=True, type=Path)
    ap.add_argument("--thr", type=float, default=0.0, help="drop predicted grupos with a score below this")
    ap.add_argument("--list-failures", action="store_true")
    a = ap.parse_args(argv)
    r = run(a.pred, MC.read_crops(a.crops), a.thr)
    n = r["truth_grupos"]
    print(f"{n} truth grupos; palos only (members right whatever the heads): {r['palos']} ({100 * r['palos'] / n:.1f} %); palos + figures: {r['palos_figures']} ({100 * r['palos_figures'] / n:.1f} %)")
    if a.list_failures:
        for x in r["rows"]:
            if not x["palos_figures"]:
                print("  fail", x["crop"], x["gid"], x["subgrupo"], "members", x["n_members"], "palos-ok" if x["palos"] else "palos-WRONG")
    return 0


if __name__ == "__main__":
    sys.exit(main())
