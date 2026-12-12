"""The review set ``silencios-nuevos``: every silencio that the detector finds on the val crops and that no label knows, for the user's eyes.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.silencios.review_unknowns UNKNOWNS.jsonl [--name silencios-nuevos]

The least sure first. Tiles in /mnt/ssd2/aimpromptu/ocr/granular/pilots/<name>/; the boxes are the detector's. Nothing of granular 1 is touched."""
import argparse, json
from pathlib import Path
import cv2
from ... import tiles as T

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("unknowns"); ap.add_argument("--name", default="silencios-nuevos"); a = ap.parse_args()
out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True)
rows = sorted((json.loads(x) for x in open(a.unknowns)), key=lambda r: r["score"]); crops = T._crop_rows(); lines = []; nth = {}
for k, r in enumerate(rows):
    im = cv2.imread(str(T.CROPS / crops[r["crop"]]["image"]), 0); b = r["box"]
    x0, y0, x1, y1 = max(0, int(b[0]) - 100), max(0, int(b[1]) - 90), min(im.shape[1], int(b[2]) + 100), min(im.shape[0], int(b[3]) + 90)
    n = nth[r["crop"]] = nth.get(r["crop"], 900) + 1; sid = f"{r['crop']}#silencios-{n}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
    lines.append(json.dumps({"id": sid, "categoria": "silencios", "subgrupo": r["kind"], "rasgos": [], "crop": r["crop"], "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1],
        "boxes": [{"label": "silencio", "x0": round(b[0] - x0, 1), "y0": round(b[1] - y0, 1), "x1": round(b[2] - x0, 1), "y1": round(b[3] - y0, 1), "main": True, "ink": True}],
        "source": "auto", "status": "to-review", "split": "val", "order": k, "fields": {"score": r["score"], "note": r["note"]}}))
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(lines) + "\n"); print(len(lines), {k: sum(r["kind"] == k for r in rows) for k in {r["kind"] for r in rows}})
