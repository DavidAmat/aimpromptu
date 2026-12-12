"""My own quick measure of the Grupos detector on granular tiles (for tuning; the official one is ``lab/granular/det/measure_grupos.py``).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.grupos.measure --run g1 --split val [--tag ""] [--worst 10]

Reads ``/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/<run>/<split><tag>/pred/*.json`` and ``dataset/granular/samples.jsonl`` (+ the label cache for the known
whole grupos of a tile). Per subgrupo: the main grupos of the tiles with members right / grupo right (members and figures) and the precision of the predicted
grupos that share a palo with a known element; plus the objects (heads, palos, líneas gruesas). Rules of README section 3, simplified: the known elements
of a tile are the boxes of ``samples.jsonl`` (main or not), a known whole grupo of the crop (label cache) is counted for the precision.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from . import data as D

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/grupos")
SP = 24.0
FIG = {8: 1, 16: 2, 32: 3, 64: 4}


def same_palo(a, b, dx=6.0, ov=0.6):
    if abs(0.5 * (a[0] + a[2]) - 0.5 * (b[0] + b[2])) > dx:
        return False
    o = min(a[3], b[3]) - max(a[1], b[1])
    return o >= ov * min(a[3] - a[1], b[3] - b[1])


def same_members(pa, pb):
    return len(pa) == len(pb) and all(same_palo(x, y) for x, y in zip(sorted(pa, key=lambda b: b[0]), sorted(pb, key=lambda b: b[0])))


def poly_union(polys, h, w):
    m = np.zeros((h, w), np.uint8)
    for p in polys:
        cv2.fillPoly(m, [np.round(np.array(p)).astype(np.int32)], 1)
    return m


def draw_one(base: Path, s: dict, why: str, zoom: int = 2):
    """The tile at 2x: the truth (green: palos, polys of the main grupo, counts) and the prediction (red palos with their counts, blue polys, yellow heads)."""
    img = cv2.imread(str(D.GRAN / "tiles" / s["tile"]), cv2.IMREAD_COLOR)
    img = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    P = json.loads((base / "pred" / f"{s['id']}.json").read_text())
    z = lambda v: int(round(v * zoom))
    for b in s["boxes"]:
        if b["main"] and b["label"] == "palo":
            cv2.rectangle(img, (z(b["x0"]), z(b["y0"])), (z(b["x1"]), z(b["y1"])), (0, 160, 0), 2)
        if b["main"] and b["label"] == "linea-gruesa":
            for p in b["polys"]:
                cv2.polylines(img, [np.array([[z(x), z(y)] for x, y in p["points"]])], True, (0, 160, 0), 2)
    for g in P["grupos"]:
        for p in g["polys"]:
            cv2.polylines(img, [np.array([[z(x), z(y)] for x, y in p["points"]])], True, (255, 80, 0), 1)
        for m in g["members"]:
            b = m["palo"]
            cv2.line(img, (z(0.5 * (b[0] + b[2])), z(b[1])), (z(0.5 * (b[0] + b[2])), z(b[3])), (0, 0, 230), 1)
            cv2.putText(img, f"{m['left']}/{m['right']}", (z(0.5 * (b[0] + b[2])) - 14, z(m["tip"][1]) + (-6 if m["up"] else 16)), 0, 0.5, (0, 0, 200), 1)
    for h in P["cabezas"]:
        b = h["box"]
        cv2.circle(img, (z(0.5 * (b[0] + b[2])), z(0.5 * (b[1] + b[3]))), 3, (0, 220, 220), -1)
    cv2.putText(img, why[:90], (4, 14), 0, 0.5, (0, 0, 0), 2)
    cv2.putText(img, why[:90], (4, 14), 0, 0.5, (255, 255, 255), 1)
    out = base / "errors"
    out.mkdir(exist_ok=True)
    cv2.imwrite(str(out / (s["id"].replace("#", "_") + ".png")), img)


def run(runname: str, split: str, tag: str = "", worst: int = 10, draw: int = 0):
    cache = D.Cache(split)
    base = OUT / runname / (split + tag)
    S = [json.loads(l) for l in open(Path(__file__).resolve().parents[4] / "dataset" / "granular" / "samples.jsonl")]
    S = [s for s in S if s["split"] == split and s["categoria"] == "grupos"]
    per = defaultdict(lambda: defaultdict(float))
    errs = []
    objs = defaultdict(lambda: defaultdict(float))
    ious = []
    for s in S:
        f = base / "pred" / f"{s['id']}.json"
        if not f.is_file():
            continue
        P = json.loads(f.read_text())
        tb = s["tile_box"]
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        main_p = [[b["x0"], b["y0"], b["x1"], b["y1"]] for b in s["boxes"] if b["label"] == "palo" and b["main"]]
        known_p = [[b["x0"], b["y0"], b["x1"], b["y1"]] for b in s["boxes"] if b["label"] == "palo"]
        figs = s["fields"]["figures"]
        sub = s["subgrupo"]
        d = per[sub]
        d["n"] += 1
        d["n_all"] += 1
        per["ALL"]["n"] += 1
        # recall
        hit = None
        for g in P["grupos"]:
            if same_members([m["palo"] for m in g["members"]], main_p):
                hit = g
                break
        ok_m = hit is not None
        ok_f = ok_m and [m["figure"] for m in sorted(hit["members"], key=lambda m: m["palo"][0])] == [fg for fg in figs]
        for k, v in (("members", ok_m), ("figures", ok_f)):
            d[k] += v
            per["ALL"][k] += v
        # whole known grupos of the crop in the tile (other than main): for the precision
        lab = cache.L.get(s["crop"])
        known = []
        if lab:
            for g in lab["grupos"]:
                bx = [[m["box"][0] - tb[0], m["box"][1] - tb[1], m["box"][2] - tb[0], m["box"][3] - tb[1]] for m in g["members"]]
                if all(b[0] >= -1 and b[2] <= tw + 1 and b[1] >= -1 and b[3] <= th + 1 for b in bx):
                    known.append((bx, [m["figure"] for m in sorted(g["members"], key=lambda m: m["box"][0])]))
        for g in P["grupos"]:
            pp = [m["palo"] for m in g["members"]]
            shares = any(same_palo(a, b) for a in pp for b in known_p)
            if not shares:
                d["unknown"] += 1
                per["ALL"]["unknown"] += 1
                continue
            right = False
            for bx, fg in known:
                if same_members(pp, bx) and [m["figure"] for m in sorted(g["members"], key=lambda m: m["palo"][0])] == fg:
                    right = True
            d["pred"] += 1
            d["pred_ok"] += right
            per["ALL"]["pred"] += 1
            per["ALL"]["pred_ok"] += right
        if not ok_f:
            why = "no grupo with these palos"
            if ok_m:
                why = "figures " + str([m["figure"] for m in sorted(hit["members"], key=lambda m: m["palo"][0])]) + " vs " + str(figs)
            else:
                best = max(P["grupos"], key=lambda g: sum(any(same_palo(a, m["palo"]) for a in main_p) for m in g["members"]), default=None)
                if best is not None:
                    nsh = sum(any(same_palo(a, m["palo"]) for a in main_p) for m in best["members"])
                    why = f"closest predicted grupo: {len(best['members'])} palos, {nsh} of {len(main_p)} truth palos shared, score {best['score']}"
                else:
                    why = "no predicted grupo"
            errs.append((s["id"], sub, why, hit["score"] if hit else 0.0))
        # objects
        for lab_, key in (("cabeza", "cabezas"), ("palo", "palos")):
            tr = [b for b in s["boxes"] if b["label"] == lab_]
            pr = [p["box"] for p in P[key]]
            used = set()
            tp = 0
            for b in tr:
                if lab_ == "cabeza":
                    c = (0.5 * (b["x0"] + b["x1"]), 0.5 * (b["y0"] + b["y1"]))
                    cand = [i for i, p in enumerate(pr) if i not in used and np.hypot(0.5 * (p[0] + p[2]) - c[0], 0.5 * (p[1] + p[3]) - c[1]) <= 12]
                else:
                    t = [b["x0"], b["y0"], b["x1"], b["y1"]]
                    cand = [i for i, p in enumerate(pr) if i not in used and abs(0.5 * (p[0] + p[2]) - 0.5 * (t[0] + t[2])) <= 5 and abs(p[1] - t[1]) <= 18 and abs(p[3] - t[3]) <= 18]
                if cand:
                    used.add(cand[0])
                    tp += 1
            inside = [p for p in pr if p[0] >= 3 and p[2] <= tw - 3 and p[1] >= 3 and p[3] <= th - 3]
            objs[lab_]["tp"] += tp
            objs[lab_]["truth"] += len(tr)
            objs[lab_]["pred"] += len(inside)
        # beams: IoU of the union of polys of the matched grupo (or best)
        tp_ = [b["polys"] for b in s["boxes"] if b["label"] == "linea-gruesa" and b["main"]]
        if tp_ and tp_[0]:
            mt = poly_union([p["points"] for p in tp_[0]], th, tw)
            if hit is not None:
                mp = poly_union([p["points"] for p in hit["polys"]], th, tw)
                iou = float((mt & mp).sum() / max((mt | mp).sum(), 1))
            else:
                iou = 0.0
            ious.append(iou)
    print(f"{runname} {split}{tag}: {int(per['ALL']['n'])} main grupos")
    print(f"{'subgrupo':28s} {'n':>4s} {'members':>8s} {'figures':>8s} {'prec':>6s} {'unknown':>7s}")
    rows = sorted(k for k in per if k != "ALL") + ["ALL"]
    for k in rows:
        d = per[k]
        print(f"{k:28s} {int(d['n']):4d} {d['members'] / max(d['n'], 1):8.3f} {d['figures'] / max(d['n'], 1):8.3f} {d['pred_ok'] / max(d['pred'], 1):6.3f} {int(d['unknown']):7d}")
    for k, d in objs.items():
        print(f"{k}: recall {d['tp'] / max(d['truth'], 1):.3f}  precision (inside) {d['tp'] / max(d['pred'], 1):.3f}  (truth {int(d['truth'])}, predicted inside {int(d['pred'])})")
    if ious:
        print(f"linea-gruesa IoU of the main grupo: median {np.median(ious):.3f}, >=0.6: {np.mean(np.array(ious) >= 0.6):.3f}")
    errs.sort(key=lambda e: -e[3])
    if draw:
        for e in errs[:draw]:
            draw_one(base, next(x for x in S if x["id"] == e[0]), e[2])
    print(f"\n{len(errs)} main grupos not right; first {worst} (by score of the nearest hit):")
    for e in errs[:worst]:
        print(" ", e)
    return per, errs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--split", default="val")
    ap.add_argument("--tag", default="")
    ap.add_argument("--worst", type=int, default=10)
    ap.add_argument("--draw", type=int, default=0, help="draw this many of the worst errors to <run>/<split>/errors/")
    a = ap.parse_args()
    run(a.run, a.split, a.tag, a.worst, a.draw)
