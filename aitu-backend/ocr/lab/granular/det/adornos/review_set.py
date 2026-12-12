"""The review set of Notas de adorno (gate G3), clean crops (the user, 2026-12-11: a crop holds only its categoría, and everything of it has a box). A nota de adorno always stands close to a normal note, so what is not the nota de adorno is
drawn in light grey: grey = not to judge. The small notes that keep the time (``in_time``) and what the rules put aside stand black with no box in no crop: a window that touches one is not used.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.adornos.review_set [--pred DIR] [--name notas-de-adorno]"""
import argparse, json, random
from pathlib import Path
import cv2, numpy as np

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/adornos/final")); ap.add_argument("--name", default="notas-de-adorno"); ap.add_argument("--n", type=int, default=36); ap.add_argument("--seed", type=int, default=1)
a = ap.parse_args(); random.seed(a.seed); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True)
FIG = {4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa", 64: "semifusa"}
hit = lambda p, q: p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]


def ink_box(ad):
    bs = [ad["box"]] + [x["box"] for x in ad["alteraciones"]] + [[min(q[0] for q in p["points"]), min(q[1] for q in p["points"]), max(q[0] for q in p["points"]), max(q[1] for q in p["points"])] for p in ad["polys"]]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


C = []
for f in sorted((a.pred / "lineas-val").glob("*.json")):
    p = json.load(open(f)); im = cv2.imread(str(f.with_suffix(".png")), 0); H, W = im.shape
    good = [x for x in p["adornos"] if not x["in_time"]]; away = [x["box"] for x in p["adornos"] if x["in_time"]]
    for x in good:
        b = ink_box(x); r = [max(0, int(b[0] - 70)), max(0, int(b[1] - 50)), min(W, int(b[2] + 90)), min(H, int(b[3] + 50))]
        if any(hit(r, q) for q in away): continue
        inn = [y for y in good if hit(r, ink_box(y))]
        for y in inn: q = ink_box(y); r = [max(0, int(min(r[0], q[0] - 10))), max(0, int(min(r[1], q[1] - 10))), min(W, int(max(r[2], q[2] + 10))), min(H, int(max(r[3], q[3] + 10)))]
        C.append((f, r, [y for y in good if hit(r, ink_box(y))], min(y["score"] for y in inn), "grupo" if x["kind"] == "grupo" else "acorde" if len(x["members"][0]["heads"]) > 1 else "sola"))
picked, seen = [], {}
def take(L, n):
    for c in L:
        if n <= 0: return
        if seen.get(c[0].stem, 0) >= 2 or any(c[0] == o[0] and hit(c[1], o[1]) for o in picked): continue
        picked.append(c); seen[c[0].stem] = seen.get(c[0].stem, 0) + 1; n -= 1
sub = lambda s: random.sample([c for c in C if c[4] == s], len([c for c in C if c[4] == s]))
take(sorted(C, key=lambda c: c[3]), 8); take(sub("acorde"), 8); take(sub("grupo"), 12); take(sub("sola"), 40)
picked = picked[:a.n]; rows = []
for i, (f, r, ads, s, k) in enumerate(picked):
    im = cv2.imread(str(f.with_suffix(".png")), 0); keep = np.zeros(im.shape, bool)
    for y in ads: b = ink_box(y); keep[max(0, int(b[1])):int(b[3] + 1), max(0, int(b[0])):int(b[2] + 1)] = True
    show = np.where(keep, im, (255 - (255 - im.astype(np.int32)) * 0.28)).astype(np.uint8); sid = f"{f.stem}#notas-de-adorno-{900 + i}"; cv2.imwrite(str(out / f"{sid}.png"), show[r[1]:r[3], r[0]:r[2]])
    boxes = [("grupo", ink_box(y)) for y in ads]   # a label the page has a colour for
    txt = "; ".join(("grupo: " if y["kind"] == "grupo" else "acorde: " if len(y["members"][0]["heads"]) > 1 else "") + (f"{len(y['members'])} x " if y["kind"] == "grupo" else "") + FIG.get(y["members"][0]["figure"], "?") + (" con barra" if y["slash"] else "") + "".join(" + " + al["kind"] for al in y["alteraciones"]) for y in sorted(ads, key=lambda y: y["box"][0]))
    rows.append({"id": sid, "categoria": "notas-de-adorno", "subgrupo": txt, "rasgos": [], "crop": f.stem, "tile": f"{sid}.png", "tile_box": r, "boxes": [{"label": l, "x0": round(b[0] - r[0], 1), "y0": round(b[1] - r[1], 1), "x1": round(b[2] - r[0], 1), "y1": round(b[3] - r[1], 1), "main": True, "ink": True} for l, b in boxes],
                 "source": "auto", "status": "to-review", "split": "val", "order": i, "fields": {}})
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n"); print(len(rows), len(C), seen)
