"""The review set ``claves-armadura`` (gate G3): what the Claves and Armadura detector finds, for the user's eyes. One tile per place, every box is the DETECTOR's.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.claves.review_set [--pred DIR] [--name claves-armadura]

(1) the crops of val and test whose measure says error, (2) every armadura in the middle or at the end of a val línea, (3) 10 random líneas starts of val. Nothing of granular 1 is touched."""
import argparse, json, random
from pathlib import Path
import cv2
from ... import tiles as T

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/claves/final")); ap.add_argument("--name", default="claves-armadura"); ap.add_argument("--thr", type=float, default=0.4)
a = ap.parse_args(); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True); rows, nth = [], {}


def add(im, pred, name, win, cat, sub, split):
    H, W = im.shape; x0, y0, x1, y1 = max(0, int(win[0])), max(0, int(win[1])), min(W, int(win[2])), min(H, int(win[3])); bx = []
    def box(label, b):
        b = [max(x0, b[0]), max(y0, b[1]), min(x1, b[2]), min(y1, b[3])]
        if b[2] - b[0] > 4 and b[3] - b[1] > 4: bx.append({"label": label, "x0": round(b[0] - x0, 1), "y0": round(b[1] - y0, 1), "x1": round(b[2] - x0, 1), "y1": round(b[3] - y0, 1), "main": True, "ink": True})
    for c in pred["claves"]:
        if c["score"] >= a.thr: box("clave", c["box"])
    for k in pred["armaduras"]:
        if k["score"] >= a.thr:
            for s in k["signs"]: box("signo-armadura", s["box"])
    n = nth[name] = nth.get(name, 900) + 1; sid = f"{name}#{cat}-{n}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
    rows.append({"id": sid, "categoria": cat, "subgrupo": sub, "rasgos": [], "crop": name, "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review", "split": split, "order": len(rows), "fields": {}})


crops = T._crop_rows()
for sp in ("val", "test"):
    for l in open(a.pred / f"measure-{sp}" / "errors-crops.jsonl"):
        e = json.loads(l)
        if "truth" not in e: continue
        p = json.load(open(a.pred / f"crops-{sp}" / f"{e['id']}.json")); b = e["truth"]
        add(cv2.imread(str(T.CROPS / crops[e["id"]]["image"]), 0), p, e["id"], [b[0] - 180, b[1] - 130, b[2] + 180, b[3] + 130], "claves" if "clave" in e["truth_kind"] else "armadura", e["truth_kind"], sp)
starts = []
for f in sorted((a.pred / "lineas-val").glob("*.json")):
    p = json.load(open(f)); png = f.with_suffix(".png"); groups = []
    for k in sorted((k for k in p["armaduras"] if k["score"] >= a.thr and k["box"][0] > 700), key=lambda k: k["box"][0]):
        if groups and k["box"][0] - groups[-1][-1]["box"][2] < 200: groups[-1].append(k)
        else: groups.append([k])
    for g in groups:
        u = [min(k["box"][0] for k in g), min(k["box"][1] for k in g), max(k["box"][2] for k in g), max(k["box"][3] for k in g)]
        add(cv2.imread(str(png), 0), p, f.stem, [u[0] - 200, u[1] - 90, u[2] + 120, u[3] + 90], "armadura", g[0]["kind"], "val")
    if p["claves"]: starts.append((f, p, png))
random.seed(3)
for f, p, png in random.sample(starts, 10):
    im = cv2.imread(str(png), 0); add(im, p, f.stem, [0, 0, 420, im.shape[0]], "claves", "clave-de-sol", "val")
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); print(len(rows))
