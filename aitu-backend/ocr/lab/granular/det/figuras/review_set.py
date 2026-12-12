"""The review set ``figuras-sueltas`` (gate G3): what the Figuras sueltas detector finds, for the user's eyes. One tile per figura, every box is the DETECTOR's (the figura of the tile is ``main``, the others of the window are not).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.review_set [--pred DIR] [--name figuras-sueltas]

(1) the truth units of the whole test crops whose measure says error, (2) figuras of val líneas with a palo the print broke, (3) the same note twice, (4) random figuras of val líneas, per subgrupo. Nothing of granular 1 is touched."""
import argparse, json, random
from pathlib import Path
import cv2
from ... import tiles as T

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final")); ap.add_argument("--name", default="figuras-sueltas"); ap.add_argument("--thr", type=float, default=0.05)
a = ap.parse_args(); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True); rows, nth = [], {}
SUBS = ("redonda", "blanca", "negra", "corchea", "semicorchea", "fusa-o-semifusa", "acorde")


def add(im, pred, name, main, sub, split, at=None):
    """``main`` = the indexes of the figuras the tile shows (none: ``at`` = the box of the truth the detector missed)"""
    H, W = im.shape; fs = pred["figuras"]
    bs = [fs[i]["box"] for i in main] + ([at] if at else [])
    u = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
    px, py = max(70, (200 - (u[2] - u[0])) / 2), max(50, (210 - (u[3] - u[1])) / 2)
    x0, y0, x1, y1 = max(0, int(u[0] - px)), max(0, int(u[1] - py)), min(W, int(u[2] + px)), min(H, int(u[3] + py)); bx = []
    def box(label, b, m):
        b = [max(x0, b[0]), max(y0, b[1]), min(x1, b[2]), min(y1, b[3])]
        if b[2] - b[0] > 2 and b[3] - b[1] > 2: bx.append({"label": label, "x0": round(b[0] - x0, 1), "y0": round(b[1] - y0, 1), "x1": round(b[2] - x0, 1), "y1": round(b[3] - y0, 1), "main": m, "ink": True})
    for i, f in enumerate(fs):
        for h in f["heads"]: box("cabeza", h["box"], i in main)
        if f["palo"]: box("palo", f["palo"], i in main)
        if f["gancho"]: box("gancho", f["gancho"], i in main)
    n = nth[name] = nth.get(name, 900) + 1; sid = f"{name}#figuras-sueltas-{n}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
    rows.append({"id": sid, "categoria": "figuras-sueltas", "subgrupo": sub, "rasgos": [], "crop": name, "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review", "split": split, "order": len(rows), "fields": {}})


crops = T._crop_rows()
for l in open(a.pred / "measure-crops-test" / "errors.jsonl"):
    e = json.loads(l)
    if e["what"] != "truth": continue
    p = json.load(open(a.pred / "crops-test" / f"{e['crop']}.json")); b = e["box"]
    near = [i for i, f in enumerate(p["figuras"]) if min(f["box"][2], b[2]) > max(f["box"][0], b[0]) and min(f["box"][3], b[3]) > max(f["box"][1], b[1])]
    add(cv2.imread(str(T.CROPS / crops[e["crop"]]["image"]), 0), p, e["crop"], near, p["figuras"][near[0]]["subgrupo"] if near else e["sub"], "test", b)
L = [(f, json.load(open(f))) for f in sorted((a.pred / "lineas-val").glob("*.json"))]
img = lambda f: cv2.imread(str(f.with_suffix(".png")), 0)
random.seed(8); seen = set()
P = [(k, i) for k, (f, p) in enumerate(L) for i, x in enumerate(p["figuras"]) if x["score"] >= a.thr]
def take(ok, n):
    c = [(k, i) for k, i in P if (k, i) not in seen and ok(L[k][1]["figuras"][i])]; random.shuffle(c)
    for k, i in c[:n]:
        seen.add((k, i)); f, p = L[k]; add(img(f), p, f.stem, [i], p["figuras"][i]["subgrupo"], "val")
take(lambda x: x["palo_broken"] and x["palo"], 5)
twins = []
for k, (f, p) in enumerate(L):
    s = [i for i, x in enumerate(p["figuras"]) if x["same_note"]]
    for i in s:
        j = next((j for j in s if j > i and p["figuras"][j]["heads"][0]["place"] == p["figuras"][i]["heads"][0]["place"] and abs(p["figuras"][j]["box"][0] - p["figuras"][i]["box"][0]) < 50 and p["figuras"][j]["pentagrama"] == p["figuras"][i]["pentagrama"]), None)
        if j is not None: twins.append((k, i, j))
random.shuffle(twins)
for k, i, j in twins[:4]: seen |= {(k, i), (k, j)}; add(img(L[k][0]), L[k][1], L[k][0].stem, [i, j], "misma-nota-dos-lados", "val")
for s, n in (("redonda", 2), ("blanca", 3), ("negra", 2), ("corchea", 3), ("semicorchea", 3), ("fusa-o-semifusa", 2), ("acorde", 5)): take(lambda x: x["subgrupo"] == s and not x["palo_broken"] and not x["same_note"], n)
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); print(len(rows), len(twins))
