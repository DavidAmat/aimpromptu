"""The clean review set of Figuras sueltas (the user, 2026-12-11): a crop is a good sample of a categoría only when it holds nothing of another one. Every note of the crop is a figura suelta of the detector, whole, and drawn; so a head with no
box is a fault, at a glance. Crops where a grupo, a nota de adorno or a head the detector says nothing about shows are not used.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.figuras.clean_set [--pred DIR] [--name figuras-sueltas-limpias] [--n 36]
Reads ``<pred>/lineas-val``; the grupos of each línea are found again (cached in ``<pred>/lineas-val-grupos``)."""
import argparse, json, random
from pathlib import Path
import cv2
from . import predict as P
from ..claves import rules as CR

OCR = Path(__file__).resolve().parents[4]
ap = argparse.ArgumentParser(); ap.add_argument("--pred", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/final")); ap.add_argument("--name", default="figuras-sueltas-limpias"); ap.add_argument("--n", type=int, default=36); ap.add_argument("--seed", type=int, default=1)
a = ap.parse_args(); random.seed(a.seed); out = Path("/mnt/ssd2/aimpromptu/ocr/granular/pilots") / a.name; out.mkdir(parents=True, exist_ok=True)
MAXW, MAXH, SP = 430, 330, 24
hit = lambda p, q: p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]
inside = lambda p, q: p[0] >= q[0] and p[1] >= q[1] and p[2] <= q[2] and p[3] <= q[3]
uni = lambda bs: [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
grow = lambda b, x, y: [b[0] - x, b[1] - y, b[2] + x, b[3] + y]
cache = a.pred / "lineas-val-grupos"; cache.mkdir(exist_ok=True); gr = None


def grupos(f, im):
    global gr
    p = cache / f.name
    if not p.is_file():
        if gr is None:
            from ..grupos import predict as GP
            gr = GP.Detector(GP.weights_of("g234"))
        st = CR.find_staffs(im); p.write_text(json.dumps(gr.predict(im, staffs=P.to_grupos_staffs(st) if st else None), default=float))
    return json.loads(p.read_text())


def windows(f):
    """the clean windows of a línea: [(rect, indexes of the figuras in it)]"""
    im = cv2.imread(str(f.with_suffix(".png")), 0); H, W = im.shape; p = json.load(open(f)); G = grupos(f, im); figs = p["figuras"]
    foreign = []
    for g in G["grupos"]:
        for m in g["members"]: foreign += [m["palo"]] + m["heads"]
        foreign += [uni([[x, y, x, y] for x, y in pl["points"]]) for pl in g["polys"]]
    foreign += [grow(s["box"], 10, 60) for s in p["small"]] + [e["box"] for e in p["en_grupo"]]
    fh = [h["box"] for x in figs for h in x["heads"]]; near = lambda q: any(abs(q[0] - b[0]) < 10 and abs(q[1] - b[1]) < 10 for b in fh)
    foreign += [grow(c["box"], 4, 4) for c in G["cabezas"] if c["score"] >= 0.15 and not near(c["box"])]
    foreign = [grow(b, 5, 5) for b in foreign]
    res = []
    for i in range(len(figs)):
        def close(S):   # the window of a set of figuras: every figura it touches joins it; None when a foreign thing is in it
            for px, py in ((46, 60), (34, 40), (26, 26), (18, 16)):
                T = set(S)
                while True:
                    u = uni([figs[k]["box"] for k in T]); r = grow(u, px, py); r = [max(0, r[0]), max(0, r[1]), min(W, r[2]), min(H, r[3])]
                    if r[2] - r[0] > MAXW or r[3] - r[1] > MAXH or any(hit(r, b) for b in foreign): r = None; break
                    N = {k for k in range(len(figs)) if hit(r, grow(figs[k]["box"], 4, 4))}
                    if N == T: break
                    T = N | T
                if r and not any(figs[k]["box"][1] < 3 or figs[k]["box"][3] > H - 3 for k in T): return r, frozenset(T)
            return None
        c = close({i})
        if c is None: continue
        while True:   # the widest clean window around it
            c0 = 0.5 * (c[0][0] + c[0][2]); order = sorted((k for k in range(len(figs)) if k not in c[1]), key=lambda k: abs(figs[k]["box"][0] - c0)); n = None
            for k in order[:5]:
                n = close(set(c[1]) | {k})
                if n: break
            if not n: break
            c = n
        res.append(c)
    uniq = {T: r for r, T in res}
    return im, p, [(r, sorted(T)) for T, r in uniq.items()]


C = []   # (línea, rect, figuras)
L = {}
for f in sorted((a.pred / "lineas-val").glob("*.json")):
    im, p, ws = windows(f); L[f] = (im, p)
    for r, T in ws: C.append((f, r, T))
print("clean windows", len(C), "figuras in them", len({(f, k) for f, r, T in C for k in T}), "of", sum(len(p["figuras"]) for _, p in L.values()))
kind = lambda x: "misma-nota-dos-lados" if x["same_note"] else x["subgrupo"]
WEIGHT = {"negra": 1.0, "acorde": 1.0, "corchea": 1.5, "blanca": 1.4, "semicorchea": 4, "fusa-o-semifusa": 3, "redonda": 4, "misma-nota-dos-lados": 4}
picked, used, cnt, per = [], set(), {}, {}
must = [c for c in C if "schumman__piano_works_2__p0177__l4" in c[0].name and any(L[c[0]][1]["figuras"][k]["figure"] == 1 for k in c[2])][:1]
def worth(c):
    fs = [L[c[0]][1]["figuras"][k] for k in c[2]]
    return sum(WEIGHT.get(kind(x), 1) / (1 + cnt.get(kind(x), 0)) * (1.4 if x["palo_broken"] else 1) for x in fs) / (1 + 2 * per.get(c[0].name, 0)) * random.uniform(0.8, 1.2)
pool = list(C)
while len(picked) < a.n and (pool or must):
    c = must.pop(0) if must else max(pool, key=worth)
    if c in pool: pool.remove(c)
    if any((c[0], k) in used for k in c[2]): continue
    picked.append(c); used |= {(c[0], k) for k in c[2]}; per[c[0].name] = per.get(c[0].name, 0) + 1
    for k in c[2]: s = kind(L[c[0]][1]["figuras"][k]); cnt[s] = cnt.get(s, 0) + 1
low = lambda c: min(L[c[0]][1]["figuras"][k]["score"] for k in c[2])
picked = sorted(picked, key=low); rows, nth = [], {}   # the least sure first
for f, r, T in picked:
    im, p = L[f]; x0, y0, x1, y1 = [int(v) for v in r]; bx = []
    def box(label, b): bx.append({"label": label, "x0": round(max(0, b[0] - x0), 1), "y0": round(max(0, b[1] - y0), 1), "x1": round(min(x1, b[2]) - x0, 1), "y1": round(min(y1, b[3]) - y0, 1), "main": True, "ink": True})
    for k in T:
        x = p["figuras"][k]
        for h in x["heads"]: box("cabeza", h["box"])
        if x["palo"]: box("palo", x["palo"])
        if x["gancho"]: box("gancho", x["gancho"])
    n = nth[f.stem] = nth.get(f.stem, 900) + 1; sid = f"{f.stem}#figuras-sueltas-{n}"; cv2.imwrite(str(out / f"{sid}.png"), im[y0:y1, x0:x1])
    FIG = {1: "redonda", 2: "blanca", 4: "negra", 8: "corchea", 16: "semicorchea", 32: "fusa", 64: "semifusa"}   # what is written under the image: the notes from left to right, one name per figura
    word = lambda x: ("acorde de " + FIG[x["figure"]] if len(x["heads"]) >= 2 else FIG[x["figure"]])
    names = [word(p["figuras"][k]) for k in sorted(T, key=lambda k: (round(p["figuras"][k]["heads"][0]["box"][0] / 20), p["figuras"][k]["heads"][0]["box"][1]))]; sub = {}
    for q in names: sub[q] = sub.get(q, 0) + 1
    main = ", ".join((f"{v} x " if v > 1 else "") + q for q, v in sub.items())
    rows.append({"id": sid, "categoria": "figuras-sueltas", "subgrupo": main, "rasgos": [], "crop": f.stem, "tile": f"{sid}.png", "tile_box": [x0, y0, x1, y1], "boxes": bx, "source": "auto", "status": "to-review", "split": "val", "order": len(rows), "fields": {"figuras": sub}})
(OCR / "dataset/granular/pilots" / f"{a.name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n"); print(len(rows), cnt)
