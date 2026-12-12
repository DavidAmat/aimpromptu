"""The review set ``octavas-nuevas`` (gate G3): every octava that the detector finds on the full líneas of val, for the user's eyes (one tile per octava, the boxes are the DETECTOR's).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.octavas.review_set [--pred DIR] [--name octavas-nuevas]"""
import argparse, json
from pathlib import Path
import cv2

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/octavas/final/lineas-val")); ap.add_argument("--name", default="octavas-nuevas"); ap.add_argument("--thr", type=float, default=0.4)
a = ap.parse_args(); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True); rows = []
for f in sorted(a.pred.glob("*.json")):
    os_ = [o for o in json.load(open(f))["octavas"] if o["score"] >= a.thr]
    for n, o in enumerate(os_):
        im = cv2.imread(str(f.with_suffix(".png")), 0); H, W = im.shape; bs = [o["linea"], *([o["numero"]] if o["numero"] else []), *([o["hook_box"]] if o.get("hook_box") else [])]
        x0, y0 = max(0, int(min(b[0] for b in bs)) - 50), max(0, int(min(b[1] for b in bs)) - 110); x1, y1 = min(W, int(max(b[2] for b in bs)) + 80), min(H, int(max(b[3] for b in bs)) + 150); bx = []
        for q in os_:
            for lab, b in (("octava-numero", q["numero"]), ("octava-linea", q["linea"]), ("octava-linea", q.get("hook_box"))):
                if b and b[2] > x0 + 4 and b[0] < x1 - 4 and b[3] > y0 + 2 and b[1] < y1 - 2: bx.append({"label": lab, "x0": round(max(b[0], x0) - x0, 1), "y0": round(max(b[1], y0) - y0, 1), "x1": round(min(b[2], x1) - x0, 1), "y1": round(min(b[3], y1) - y0, 1), "main": q is o, "ink": True})
        sid = f"{f.stem}#octavas-{901 + n}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
        rows.append({"id": sid, "categoria": "octavas", "subgrupo": o["kind"], "rasgos": [], "crop": f.stem, "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review", "split": "val", "order": len(rows), "fields": {"score": o["score"]}})
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); print(len(rows))
