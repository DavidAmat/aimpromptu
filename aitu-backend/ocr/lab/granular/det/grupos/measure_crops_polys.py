"""Third number of the whole-crop measure: the líneas gruesas (polys) of the grupos, against the pool's polys (the grupos of a crop as ``tiles.py`` measures them, in crop pixels).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.measure_crops_polys --pred DIR --crops FILE [--list-failures]

For every grupo of the pool of a crop (``measure_grupos.pool_of``: the cache of ``det/grupos/measure-pool``) that has polys: the predicted grupo whose palos are exactly the pool's palos
(``measure_grupos.match_palos``: x within 6 px, vertical overlap 60 %, one to one) is its prediction; **right** when the IoU of the union of the predicted polys and of the pool's polys is
0.6 or more. Grupos that no predicted grupo matches are counted apart (their members are measured by the other two numbers). The pool is read only for the crops given (granular val).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lab.granular.det import measure_grupos as MG
from lab.granular.det import measure_grupos_crops as MC


def pool_grupos(crop: str) -> list[dict]:
    out = []
    for el in MG.pool_of(crop):
        if el["categoria"] != "grupos":
            continue
        polys = [p for b in el["boxes"] if b["label"] == "linea-gruesa" for p in b.get("polys", [])]
        palos = sorted([b["box"] for b in el["boxes"] if b["label"] == "palo"], key=MG.cx)
        if polys and len(palos) >= 2:
            out.append({"id": el["id"], "polys": polys, "palos": palos})
    return out


def one_crop(crop: str, pred: dict | None) -> list[dict]:
    pgs = []
    for gi, g in enumerate((pred or {}).get("grupos", [])):
        ms = sorted(g.get("members", []), key=lambda m: MG.cx(m["palo"]))
        if len(ms) >= 2:
            pgs.append({"gi": gi, "palos": [m["palo"] for m in ms], "polys": [p["points"] for p in g.get("polys", []) if p.get("points")]})
    rows = []
    for G in pool_grupos(crop):
        best = None
        for g in pgs:
            pairs = MG.match_palos(g["palos"], G["palos"])
            if len(pairs) == len(G["palos"]) == len(g["palos"]):
                iou = MG.polys_iou(g["polys"], G["polys"])
                if best is None or iou > best[0]:
                    best = (iou, g["gi"])
        rows.append({"crop": crop, "id": G["id"], "matched": best is not None, "iou": best[0] if best else None, "grupo": best[1] if best else None})
    return rows


def run(pred_dir: Path, crops: list[str]) -> dict:
    MC.check_crops(crops)
    rows = []
    for c in crops:
        p = Path(pred_dir) / f"{c}.json"
        rows += one_crop(c, json.loads(p.read_text()) if p.is_file() else None)
    m = [r for r in rows if r["matched"]]
    right = [r for r in m if r["iou"] >= MG.LINE_IOU]
    ious = sorted(r["iou"] for r in m)
    return {"pool_grupos_with_polys": len(rows), "matched": len(m), "polys_right": len(right), "unmatched": len(rows) - len(m),
            "median_iou": ious[len(ious) // 2] if ious else None, "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, type=Path)
    ap.add_argument("--crops", required=True, type=Path)
    ap.add_argument("--list-failures", action="store_true")
    a = ap.parse_args(argv)
    r = run(a.pred, MC.read_crops(a.crops))
    print(f"{r['pool_grupos_with_polys']} pool grupos with polys; their palos found exactly by a predicted grupo: {r['matched']}; of those polys IoU >= {MG.LINE_IOU}: {r['polys_right']} "
          f"({100 * r['polys_right'] / max(r['matched'], 1):.1f} %); median IoU {r['median_iou']:.3f}; not matched {r['unmatched']}")
    if a.list_failures:
        for x in r["rows"]:
            if x["matched"] and x["iou"] < MG.LINE_IOU:
                print("  low", x["id"], round(x["iou"], 3), "grupo", x["grupo"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
