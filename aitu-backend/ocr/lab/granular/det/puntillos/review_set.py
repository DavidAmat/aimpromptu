"""The review set ``puntillos`` (gate G3), clean crops (the user, 2026-12-11: a crop holds only its categoría, and everything of it has a box). Every box is the DETECTOR's, on full líneas of val.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.puntillos.review_set [--pred DIR] [--name puntillos-numeros]

Dots: every round dot of the crop has a box: ``puntillo`` (the detector says puntillo) or ``picado`` (a dot it says is no puntillo); a crop with a dot that is neither over nor under a head, nor right of one, is not used.
Numbers: the crop of one number (label ``numero``); a fingering digit in it has no box."""
import argparse, json, random
from pathlib import Path
import cv2, numpy as np
from . import rules as R

SP = 24
OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/puntillos/final")); ap.add_argument("--heads", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final/lineas-val-grupos")); ap.add_argument("--name", default="puntillos"); ap.add_argument("--numbers", action="store_true"); ap.add_argument("--seed", type=int, default=2)
a = ap.parse_args(); random.seed(a.seed); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True)
ctr = lambda b: (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))


def dots(img):
    """the round isolated dots of the ink, staff lines out: boxes"""
    st = R.find_staffs(img); nl = R.nl_of(img, st)[0].astype(np.uint8); n, lab, s, _ = cv2.connectedComponentsWithStats(nl, connectivity=8); L = []
    for k in range(1, n):
        x, y, w, h, ar = s[k]
        ring = nl[max(0, y - 5):y + h + 5, max(0, x - 5):x + w + 5]
        if int(ring.sum()) - int(ar) > 0.15 * ar: continue   # something else stands close: a piece of a digit or of a letter
        if 6 <= w <= 14 and 6 <= h <= 14 and 0.65 <= w / h <= 1.5 and ar >= 0.6 * w * h: L.append([float(x), float(y), float(x + w), float(y + h)])
    return L


D, N = [], []   # (line, rect, boxes, sub, order key)
for f in sorted((a.pred / "lineas-val").glob("*.json")):
    p = json.load(open(f)); im = cv2.imread(str(f.with_suffix(".png")), 0); H, W = im.shape; G = json.load(open(a.heads / f.name)) if (a.heads / f.name).is_file() else {"cabezas": []}
    hs = [c["box"] for c in G["cabezas"] if c["score"] >= 0.4]; pun = [x for x in p["puntillos"] if x["score"] >= 0.5]; dd = dots(im)
    same = lambda b, L: any(abs(ctr(b)[0] - ctr(o)[0]) < 7 and abs(ctr(b)[1] - ctr(o)[1]) < 7 for o in L)
    def win(u, px, py):
        w, h = max(px * 2 + u[2] - u[0], 190), max(py * 2 + u[3] - u[1], 190); cx, cy = ctr(u); return [max(0, int(cx - w / 2)), max(0, int(cy - h / 2)), min(W, int(cx + w / 2)), min(H, int(cy + h / 2))]
    def content(r):
        """boxes of every dot of the window, or None when one is cut or cannot be explained"""
        inb = lambda b: r[0] <= b[0] and b[2] <= r[2] and r[1] <= b[1] and b[3] <= r[3]; cut = lambda b: not inb(b) and b[0] < r[2] and r[0] < b[2] and b[1] < r[3] and r[1] < b[3]
        P_ = [x for x in pun if inb(x["box"])]
        if any(cut(x["box"]) for x in pun): return None
        weak = [x for x in p["puntillos"] if x["score"] < 0.5 and inb(x["box"])]; bx = [("puntillo", x["box"]) for x in P_]; pic = 0
        for b in dd:
            if cut(b): return None
            if not inb(b) or same(b, [x["box"] for x in P_]): continue
            x, y = ctr(b); near = [h for h in hs if abs(ctr(h)[0] - x) < 11 and 10 < abs(ctr(h)[1] - y) < 130]
            if not near and not same(b, [w["box"] for w in weak]): return None
            bx.append(("picado", b)); pic += 1
        return bx, pic
    for x in pun:
        u = x["box"]; h = x["head"] or u; r = win([min(u[0], h[0]), min(u[1], h[1]), max(u[2], h[2]), max(u[3], h[3])], 60, 60); c = content(r)
        if c: D.append((f, r, c[0], "doble puntillo" if x["order"] == 2 else "puntillo de silencio" if x["of"] == "silencio" else "puntillo y picado" if c[1] else "puntillo", x["score"]))
    for b in dd:   # the dots it says are no puntillos, over or under a head
        x, y = ctr(b)
        if same(b, [q["box"] for q in pun]) or not any(abs(ctr(h)[0] - x) < 9 and 14 < abs(ctr(h)[1] - y) < 45 for h in hs): continue
        r = win(b, 70, 70); c = content(r)
        if c: D.append((f, r, c[0], "puntillo y picado" if any(l == "puntillo" for l, _ in c[0]) else "picado", 0.5))
    for x in p["numeros"]:
        if x["score"] >= 0.35: g = x["grupo"] or x["box"]; N.append((f, win([min(x["box"][0], g[0]), min(x["box"][1], g[1]), max(x["box"][2], g[2]), max(x["box"][3], g[3])] if g[2] - g[0] < 320 and g[3] - g[1] < 300 else x["box"], 30, 30), [("numero", x["box"])], f"número {x['n']}", x["score"]))
pick, seen = [], {}
def take(L, n, key=None):
    L = sorted(L, key=key) if key else random.sample(L, len(L)); k = 0
    for c in L:
        if k >= n: break
        if seen.get((c[0].name, c[3]), 0) >= 1 or any(c[0] == o[0] and not (c[1][2] < o[1][0] or o[1][2] < c[1][0] or c[1][3] < o[1][1] or o[1][3] < c[1][1]) for o in pick): continue
        pick.append(c); seen[(c[0].name, c[3])] = seen.get((c[0].name, c[3]), 0) + 1; k += 1
sub = lambda s: [c for c in D if c[3] == s]
if not a.numbers: take(sub("puntillo"), 8, key=lambda c: c[4]); take(sub("doble puntillo"), 4); take(sub("puntillo de silencio"), 2); take(sub("puntillo y picado"), 8); take(sub("picado"), 4); take(sub("puntillo"), 10)
else: take(N, 10, key=lambda c: c[4]); take(N, 26)
rows, nth = [], {}
for f, r, bx, s, sc in pick:
    im = cv2.imread(str(f.with_suffix(".png")), 0); n = nth[f.stem] = nth.get(f.stem, 900) + 1; sid = f"{f.stem}#puntillos-{n}"; cv2.imwrite(str(out / f"{sid}.png"), im[r[1]:r[3], r[0]:r[2]])
    rows.append({"id": sid, "categoria": "puntillos", "subgrupo": s, "rasgos": [], "crop": f.stem, "tile": f"{sid}.png", "tile_box": r, "boxes": [{"label": l, "x0": round(b[0] - r[0], 1), "y0": round(b[1] - r[1], 1), "x1": round(b[2] - r[0], 1), "y1": round(b[3] - r[1], 1), "main": True, "ink": True} for l, b in bx], "source": "auto", "status": "to-review", "split": "val", "order": len(rows), "fields": {}})
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"); print(len(rows), len(D), len(N), {s: len(sub(s)) for s in {c[3] for c in D}})
