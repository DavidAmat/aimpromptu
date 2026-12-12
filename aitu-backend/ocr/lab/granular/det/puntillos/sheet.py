"""Contact sheets of the errors / unknowns / any items of a measure, zoomed, truth (green) and prediction (red) drawn (look at every drawn case before believing a number).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.puntillos.sheet --pred DIR --errors DIR/errors-crops.jsonl [--kinds extra,picado] [--n 24] [--seed 1] --out x.png [--tiles] [--split val]
    ... --pred DIR --unknowns FILE ...      # the unknowns
    ... --pred DIR --item puntillos|numeros --sample 24         # a random sample of what is predicted (score >= --thr)
Every cell: the crop (or tile) around the item, 3x. Green = truth dots / numbers, orange = truth heads, red = predicted dots (``of`` / order / score), magenta = predicted numbers (n, score), yellow = brackets and grupos."""
from __future__ import annotations
import argparse, json, random, sys
from pathlib import Path
import cv2
from . import known as K, measure as M, view as V
from ... import tiles as T


def image_of(uid, tiles):
    if tiles:
        for lst in K.samples_by_crop().values():
            for s in lst:
                if s["id"] == uid: return cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE), s
        raise KeyError(uid)
    return cv2.imread(str(T.CROPS / T._crop_rows()[uid]["image"]), cv2.IMREAD_GRAYSCALE), None


def cell_of(pred_dir, uid, centre, tiles, thr, title, truth=True):
    img, s = image_of(uid, tiles); cid = s["crop"] if s else uid
    tr = M.truth_of(cid, s["tile_box"] if s else None, s) if truth else None
    boxes = []
    if tr:
        boxes += [(h["box"], "head", "") for h in tr["heads"] if abs((h["box"][0] + h["box"][2]) / 2 - centre[0]) < 140 and abs((h["box"][1] + h["box"][3]) / 2 - centre[1]) < 100]
        boxes += [(d["box"], "truth", f"t{d['order']}") for d in tr["dots"]] + [(n["box"], "truth", f"T{n['n']}") for n in tr["numeros"]] + [(sl["dot"], "truth", "ts") for sl in tr["sil"] if sl["dot"]]
        boxes += [(t["box"], "text", t["text"][:6]) for t in tr["texto"]]
    p = Path(pred_dir) / f"{uid}.json"
    if p.is_file():
        d = json.load(open(p))
        for q in d.get("puntillos", []):
            if q["score"] >= thr: boxes.append((q["box"], "pred", f"{q['of'][0]}{q['order']} {q['score']:.2f}"))
            if q["score"] >= thr and q.get("head"): boxes.append((q["head"], (200, 160, 0), ""))
        for q in d.get("numeros", []):
            if q["score"] >= thr:
                boxes.append((q["box"], (200, 0, 200), f"n{q['n']} {q['score']:.2f}"))
                if q.get("bracket"): boxes.append((q["bracket"], "unk", ""))
                if q.get("grupo"): boxes.append((q["grupo"], "unk", "g"))
    return V.cell(img, centre, boxes, title=title)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", required=True); ap.add_argument("--errors", default=""); ap.add_argument("--unknowns", default=""); ap.add_argument("--kinds", default=""); ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--out", required=True); ap.add_argument("--tiles", action="store_true"); ap.add_argument("--thr", type=float, default=0.5)
    ap.add_argument("--item", default=""); ap.add_argument("--sample", type=int, default=0); ap.add_argument("--cols", type=int, default=3); ap.add_argument("--no-truth", action="store_true")
    a = ap.parse_args(argv); R = random.Random(a.seed); items = []
    f = a.errors or a.unknowns
    if f:
        kinds = set(x for x in a.kinds.split(",") if x)
        for l in open(f):
            e = json.loads(l)
            if kinds and e["kind" if "kind" in e else "item"] not in kinds and not any(e.get("kind", "").startswith(k) for k in kinds): continue
            b = e.get("box") or e.get("truth")
            if b: items.append((e["id"], ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), f"{e.get('kind', e.get('item'))} {e.get('detail', '')}"[:60]))
    elif a.item:
        for p in sorted(Path(a.pred).glob("*.json")):
            d = json.load(open(p))
            for q in d.get("puntillos" if a.item == "puntillos" else "numeros", []):
                if q["score"] >= a.thr: items.append((p.stem, ((q["box"][0] + q["box"][2]) / 2, (q["box"][1] + q["box"][3]) / 2), f"{a.item} {q['score']:.2f}"))
    R.shuffle(items); items = items[:a.n or a.sample]
    cells = [cell_of(a.pred, uid, c, a.tiles, a.thr, f"{uid[-34:]} {t}", not a.no_truth) for uid, c, t in items]
    cv2.imwrite(a.out, V.sheet(cells, a.cols)); print(len(cells), "cells ->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
