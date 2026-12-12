"""The review set ``trinos`` (gate G3): every trino the detector finds on the full líneas of val, the weakest first. What is not the sign is drawn in light grey (the user, 2026-12-11: a crop holds only its categoría).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.otros.review_set [--name trinos]"""
import argparse, json
from pathlib import Path
import cv2, numpy as np

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/otros/final")); ap.add_argument("--images", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final/lineas-val")); ap.add_argument("--name", default="trinos"); ap.add_argument("--thr", type=float, default=0.5)
a = ap.parse_args(); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True); rows = []; C = []
for f in sorted((a.pred / "lineas-val").glob("*.json")):
    for t in json.load(open(f))["trinos"]:
        if t["score"] >= a.thr: C.append((t["score"], f, t))
for i, (s, f, t) in enumerate(sorted(C, key=lambda c: c[0])):
    im = cv2.imread(str(a.images / f"{f.stem}.png"), 0); H, W = im.shape; keep = np.zeros(im.shape, bool); bs = [("trino", t["box"])]
    if t["wave"] and t["wave"] != t["box"]: bs.append(("trino", t["wave"]))
    if t["alteracion"]: bs.append(("alteracion", t["alteracion"]["box"]))
    head = (t["note"] or {}).get("head"); u = [b for _, b in bs] + ([head] if head else [])
    for b in u: keep[max(0, int(b[1])):int(b[3] + 1), max(0, int(b[0])):int(b[2] + 1)] = True
    r = [max(0, int(min(b[0] for b in u) - 60)), max(0, int(min(b[1] for b in u) - 45)), min(W, int(max(b[2] for b in u) + 60)), min(H, int(max(b[3] for b in u) + 45))]
    show = np.where(keep, im, 255 - (255 - im.astype(np.int32)) * 0.28).astype(np.uint8); sid = f"{f.stem}#trinos-{900 + i}"; cv2.imwrite(str(out / f"{sid}.png"), show[r[1]:r[3], r[0]:r[2]])
    if head: bs.append(("cabeza", head))
    rows.append({"id": sid, "categoria": "otros", "subgrupo": {"tr": "tr", "zigzag": "zigzag", "tr-zigzag": "tr con línea ondulada"}[t["kind"]] + (f" + {t['alteracion']['kind']}" if t["alteracion"] else ""), "rasgos": [], "crop": f.stem, "tile": f"{sid}.png", "tile_box": r,
                 "boxes": [{"label": l, "x0": round(b[0] - r[0], 1), "y0": round(b[1] - r[1], 1), "x1": round(b[2] - r[0], 1), "y1": round(b[3] - r[1], 1), "main": True, "ink": True} for l, b in bs], "source": "auto", "status": "to-review", "split": "val", "order": i, "fields": {}})
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n"); print(len(rows))
