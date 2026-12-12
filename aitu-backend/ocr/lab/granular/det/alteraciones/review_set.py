"""The review set ``alteraciones-nuevas`` (gate G3): what the Alteraciones detector finds on the val crops, for the user's eyes; every box is the DETECTOR's.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.alteraciones.review_set [--pred DIR] [--name alteraciones-nuevas]

36 tiles, at most one per crop: (1) the crops where the measure finds a kind or an extra error, (2) signs that no label knows, (3) the dense acordes (4 signs or more close together), (4) small
signs, parentheses, doble sostenido and doble bemol, (5) random ones."""
import argparse, json, random
from pathlib import Path
import cv2
from ... import tiles as T

OCR = Path(__file__).resolve().parents[4]; F = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/alteraciones/final")
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=F); ap.add_argument("--name", default="alteraciones-nuevas"); ap.add_argument("--thr", type=float, default=0.4); a = ap.parse_args()
out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True); rows, used = [], set()
P = {f.stem: [q for q in json.load(open(f))["alteraciones"] if q["score"] >= a.thr] for f in sorted((a.pred / "crops-val").glob("*.json"))}
jl = lambda n: [json.loads(x) for x in open(a.pred / "measure-val" / n)]


def add(cid, b):
    if cid in used: return
    used.add(cid); im = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0); H, W = im.shape; cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    x0, y0, x1, y1 = max(0, int(cx - 170)), max(0, int(cy - 130)), min(W, int(cx + 170)), min(H, int(cy + 130)); bx = []
    for q in P[cid]:
        c = q["box"]
        if x0 < (c[0] + c[2]) / 2 < x1 and y0 < (c[1] + c[3]) / 2 < y1: bx.append({"label": "alteracion", "x0": max(0, c[0] - x0), "y0": max(0, c[1] - y0), "x1": min(x1, c[2]) - x0, "y1": min(y1, c[3]) - y0, "main": True, "ink": True})
    near = min(P[cid], key=lambda q: abs(q["box"][0] - b[0]) + abs(q["box"][1] - b[1]), default=None); sid = f"{cid}#alteraciones-901"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
    rows.append({"id": sid, "categoria": "alteraciones", "subgrupo": near["kind"] if near else "sostenido", "rasgos": [], "crop": cid, "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review", "split": "val", "order": len(rows), "fields": {}})


for e in jl("errors-crops.jsonl"):
    if e["kind"] in ("extra", "wrong-kind", "missed:missed-nothing"): add(e["crop"], e.get("pred") or e["truth"])
for e in jl("unknowns-crops.jsonl"): add(e["crop"], e.get("pred") or e["box"])
dense = sorted(((sum(abs(q["box"][0] - r["box"][0]) < 70 and abs(q["box"][1] - r["box"][1]) < 120 for r in L), c, q["box"]) for c, L in P.items() for q in L), key=lambda d: -d[0])
for n, c, b in dense:
    if len(rows) >= 22: break
    if n >= 4: add(c, b)
for c, L in P.items():
    for q in L:
        if len(rows) < 30 and (q["small"] or q["parens"] or q["kind"].startswith("doble")): add(c, q["box"])
random.seed(4); rest = [(c, q["box"]) for c, L in P.items() for q in L]; random.shuffle(rest)
for c, b in rest:
    if len(rows) >= 36: break
    add(c, b)
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); print(len(rows))
