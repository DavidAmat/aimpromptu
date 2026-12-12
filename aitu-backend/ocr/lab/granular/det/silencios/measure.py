"""The official measure of the Silencios detector on the granular tiles (rules: ``lab/granular/det/README.md`` section 4).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.silencios.measure --pred DIR --split val
        [--crops-pred DIR2] [--out DIR] [--thr 0.4]

``--pred DIR`` holds ``<sample id>.json`` = {"silencios": [{"box","kind","score","puntillo"}]} in pixels of the tile (a missing file = empty
prediction, counted in ``missing_pred``). ``--crops-pred DIR2`` holds ``<crop>.json`` of whole crops (the unknown predictions are listed from them).
``--split test`` refuses to run without ``--read-test-once`` (the orchestrator reads test once).

Every prediction with score >= ``--thr`` is classified against what is known of its crop (``known.py``), in this order:
- ``right``: IoU >= 0.6 with a known silencio box and the same kind (the best score takes a truth; a second one is ``dup``);
- ``wrong-kind``: IoU >= 0.6 and another kind; ``box``: 0.3 <= IoU < 0.6 with a known silencio of that kind (found badly boxed);
- ``border`` (tiles only): the box touches the tile's border and is none of the above: ignored;
- ``on-<what>``: sits on a thing CONFIRMED to be no silencio (a ligadura or otro label; the parts of the matchers' records: cabeza, palo, gancho, puntillo, alteracion,
  clave, signo-armadura, armadura, octava, trino): inside the object for 60 % of the smaller of the two, or IoU >= 0.3. A hit on the raw OCR of today (head, stem, sign,
  dot, digit, clef, bar) or on the text reader's boxes is WEAK (they are sometimes wrong: a real fusa read as a clef): the prediction is ``unknown`` with the note ``weak:<what>``;
- ``neutral``: on a labelled silencio that has no final box: ignored (no error, no count);
- ``unknown``: nothing known explains it. Counted apart (``unknown``), never an error by itself.
Recall per subgrupo (a sample = one tile, its main box = the truth) = right / main. Precision per predicted kind = right / (right + errors); ``precision_strict``
counts the unknown as wrong too. ``found`` = IoU >= 0.6 whatever the kind. Median IoU of the right ones. Writes ``metrics.json``, ``errors.jsonl``
(by kind), ``unknowns-tiles.jsonl`` and, with ``--crops-pred``, ``unknowns-crops.jsonl`` + the same numbers on the whole crops of the split."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from . import known as K

KINDS = ("redonda-o-blanca", "negra", "corchea", "semicorchea", "fusa-o-mas-corta")
THRS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
IOU_RIGHT, IOU_BOX = 0.6, 0.3
OUT = K.G / "det" / "silencios"


def iou(a, b):
    return K._iou(a, b)


def inside(a, b):
    """share of the smaller box that lies inside the other"""
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def classify(preds, sil, neutral, neg, size=None):
    """preds: list of dicts (box, kind, score) sorted by score; -> list of (class, detail) and the set of truth indices taken.
    ``size`` = (W, H) of a tile: a prediction touching its border is ``border``."""
    out, taken = [], {}
    for p in preds:
        b = p["box"]
        best = max(range(len(sil)), key=lambda i: iou(b, sil[i]["box"]), default=None)
        bi = iou(b, sil[best]["box"]) if best is not None else 0.0
        if best is not None and bi >= IOU_RIGHT:
            t = sil[best]
            if t["kind"] is not None and t["kind"] != p["kind"]:
                out.append(("wrong-kind", f"{p['kind']} on {t['kind']}", best, bi)); continue
            if best in taken:
                out.append(("dup", "", best, bi)); continue
            taken[best] = (p, bi); out.append(("right", "", best, bi)); continue
        if best is not None and bi >= IOU_BOX and sil[best]["kind"] in (None, p["kind"]):
            out.append(("box", f"iou {bi:.2f}", best, bi)); continue
        if best is not None and bi >= IOU_BOX:
            out.append(("wrong-kind", f"{p['kind']} on {sil[best]['kind']} (iou {bi:.2f})", best, bi)); continue
        if any(iou(b, n["box"]) >= IOU_BOX for n in neutral):
            out.append(("neutral", "", None, 0)); continue
        if size and (b[0] <= 1 or b[1] <= 1 or b[2] >= size[0] - 1 or b[3] >= size[1] - 1):
            out.append(("border", "", None, 0)); continue
        hit, weak = None, []
        for n in neg:
            if iou(b, n["box"]) >= IOU_BOX or inside(b, n["box"]) >= 0.6:
                if n.get("weak"):
                    weak.append(n["what"]); continue
                hit = n["what"] if hit is None or n["what"] in ("ligadura", "otro") else hit
        if hit:
            out.append(("on-" + hit, "", None, 0)); continue
        out.append(("unknown", "weak:" + ",".join(sorted(set(weak))) if weak else "", None, 0))
    return out, taken


def tile_truth(s):
    return [{"box": [float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])], "kind": s["subgrupo"] if b["main"] else None, "main": b["main"]}
            for b in s["boxes"] if b["label"] == "silencio"]


def shifted(items, tb):
    out = []
    for n in items:
        b = n["box"]; out.append({**n, "box": [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]})
    return out


def read_pred(path: Path, thr):
    if not path.is_file():
        return None
    P = [p for p in json.load(open(path)).get("silencios", []) if p["score"] >= thr]
    return sorted(P, key=lambda p: -p["score"])


def new_acc():
    return {"samples": 0, "found": 0, "right": 0, "wrong_kind": 0, "missed": 0, "pred": Counter(), "right_by_pred": Counter(), "err_by_pred": Counter(),
            "unk_by_pred": Counter(), "ious": [], "errors": Counter()}


def measure_tiles(pred_dir: Path, split: str, thr: float, errors_out: list, unknowns_out: list, pdfs=()):
    acc = {k: new_acc() for k in KINDS}
    samples = [s for lst in K.samples_by_crop().values() for s in lst if s["split"] == split and (not pdfs or s["crop"].split("__p0")[0] in pdfs)]
    missing = 0
    for s in sorted(samples, key=lambda s: s["id"]):
        if s["subgrupo"] not in acc:
            continue
        a = acc[s["subgrupo"]]; a["samples"] += 1
        preds = read_pred(pred_dir / (s["id"] + ".json"), thr)
        if preds is None:
            missing += 1; preds = []
        kn = K.known(s["crop"]); tb = s["tile_box"]
        main = tile_truth(s)
        # the truth of the tile = the sample's own boxes + the other known silencios (final boxes of other samples) that fall in the tile
        sil = list(main)
        for t in shifted(kn["sil"], tb):
            if t.get("sample") != s["id"] and not any(iou(t["box"], m["box"]) > 0.5 for m in sil):
                sil.append(t)
        neutral = shifted(kn["neutral"], tb)
        neg = shifted(kn["neg"], tb)
        W, H = tb[2] - tb[0], tb[3] - tb[1]
        cl, taken = classify(preds, sil, neutral, neg, (W, H))
        mi = next(i for i, m in enumerate(sil) if m.get("main"))
        ok = False
        for (c, d, bi_, v), p in zip(cl, preds):
            k = p["kind"]; a2 = acc[k] if k in acc else new_acc()
            a2["pred"][c] += 1
            if c == "right":
                a2["right_by_pred"]["n"] += 1
            elif c == "unknown":
                a2["unk_by_pred"]["n"] += 1; unknowns_out.append({"note": d, "sample": s["id"], "crop": s["crop"], "box": [p["box"][0] + tb[0], p["box"][1] + tb[1], p["box"][2] + tb[0], p["box"][3] + tb[1]], "kind": k, "score": p["score"]})
            elif c not in ("neutral", "border"):
                a2["err_by_pred"]["n"] += 1; a2["errors"][c.split(" ")[0]] += 1
                errors_out.append({"sample": s["id"], "kind": c, "detail": d, "pred": [round(x, 1) for x in p["box"]], "pred_kind": k, "score": round(p["score"], 3), "truth_kind": s["subgrupo"]})
        # recall side
        for (c, d, bi_, v), p in zip(cl, preds):
            if bi_ == mi and c in ("right", "wrong-kind") and v >= IOU_RIGHT:
                a["found"] += 1
                if c == "right":
                    a["right"] += 1; a["ious"].append(v); ok = True
                else:
                    a["wrong_kind"] += 1
                break
        if not ok:
            a["missed"] += 1
            near = max((iou(p["box"], sil[mi]["box"]) for p in preds), default=0.0)
            kind = "missed-nothing" if not preds else ("missed-low-iou" if near >= 0.1 else "missed-nothing")
            if not any(e["sample"] == s["id"] and e["kind"] in ("wrong-kind",) for e in errors_out):
                errors_out.append({"sample": s["id"], "kind": kind, "detail": f"best iou {near:.2f}", "truth_kind": s["subgrupo"], "truth": sil[mi]["box"]})
            else:
                errors_out.append({"sample": s["id"], "kind": "missed-wrong-kind", "detail": "", "truth_kind": s["subgrupo"], "truth": sil[mi]["box"]})
    return acc, missing


def summarise(acc):
    rows = {}
    tot = new_acc()
    for k in KINDS:
        a = acc[k]
        r = a["right_by_pred"]["n"]; e = a["err_by_pred"]["n"]; u = a["unk_by_pred"]["n"]
        rows[k] = {"samples": a["samples"], "found": a["found"], "right": a["right"], "recall": a["right"] / a["samples"] if a["samples"] else None,
                   "pred_right": r, "pred_errors": e, "pred_unknown": u, "precision": r / (r + e) if r + e else None,
                   "precision_strict": r / (r + e + u) if r + e + u else None, "median_iou": float(np.median(a["ious"])) if a["ious"] else None,
                   "errors": dict(a["errors"]), "wrong_kind_truth": a["wrong_kind"]}
        for f in ("samples", "found", "right"):
            tot[f] += a[f]
        tot["right_by_pred"]["n"] += r; tot["err_by_pred"]["n"] += e; tot["unk_by_pred"]["n"] += u; tot["ious"] += a["ious"]
    r, e, u = (tot[k]["n"] for k in ("right_by_pred", "err_by_pred", "unk_by_pred"))
    rows["all"] = {"samples": tot["samples"], "found": tot["found"], "right": tot["right"], "recall": tot["right"] / max(1, tot["samples"]), "pred_right": r, "pred_errors": e,
                   "pred_unknown": u, "precision": r / (r + e) if r + e else None, "precision_strict": r / (r + e + u) if r + e + u else None,
                   "median_iou": float(np.median(tot["ious"])) if tot["ious"] else None}
    return rows


def measure_crops(pred_dir: Path, split: str, thr: float, unknowns_out: list, errors_out: list, pdfs=()):
    """Whole crops of the split: every known silencio with a final box (samples of the crop) is a truth; unknown predictions are listed."""
    c = Counter(); per = {k: Counter() for k in KINDS}; ious = []
    crops = [cid for cid in K.crops_of(split) if (pred_dir / f"{cid}.json").is_file() and (not pdfs or cid.split("__p0")[0] in pdfs)]
    for cid in crops:
        preds = read_pred(pred_dir / f"{cid}.json", thr); kn = K.known(cid)
        cl, taken = classify(preds, kn["sil"], kn["neutral"], kn["neg"])
        for (cc, d, bi_, v), p in zip(cl, preds):
            c[cc if not cc.startswith("on-") else "error-on"] += 1
            if cc == "right":
                per[p["kind"]]["right"] += 1; ious.append(v)
            elif cc == "unknown":
                per[p["kind"]]["unknown"] += 1; unknowns_out.append({"crop": cid, "box": [round(x, 1) for x in p["box"]], "kind": p["kind"], "score": round(p["score"], 4), "note": d})
            elif cc not in ("neutral", "border"):
                per[p["kind"]]["error"] += 1
                errors_out.append({"crop": cid, "kind": cc, "detail": d, "pred": [round(x, 1) for x in p["box"]], "pred_kind": p["kind"], "score": round(p["score"], 3)})
        for i, t in enumerate(kn["sil"]):
            if t["main"]:
                k = t["kind"] if t["kind"] in per else "other"
                per.setdefault(k, Counter())["truth"] += 1
                if i in taken:
                    per[k]["found_right"] += 1
                else:
                    errors_out.append({"crop": cid, "kind": "missed", "truth_kind": t["kind"], "truth": t["box"]})
    out = {"crops": len(crops), "classes": dict(c), "per_kind": {k: dict(v) for k, v in per.items()}, "median_iou": float(np.median(ious)) if ious else None}
    for k, v in out["per_kind"].items():
        r, e, u = v.get("right", 0), v.get("error", 0), v.get("unknown", 0)
        v["precision"] = r / (r + e) if r + e else None; v["precision_strict"] = r / (r + e + u) if r + e + u else None
        v["recall"] = v.get("found_right", 0) / v["truth"] if v.get("truth") else None
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", required=True); ap.add_argument("--split", required=True, choices=("train", "val", "test"))
    ap.add_argument("--crops-pred", default=""); ap.add_argument("--out", default=""); ap.add_argument("--thr", type=float, default=0.4)
    ap.add_argument("--only-pdfs", default="", help="only the samples and crops of these PDFs (comma separated)"); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    pred = Path(a.pred); out = Path(a.out) if a.out else pred.parent / f"measure-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    errs, unk = [], []
    pdfs = tuple(x for x in a.only_pdfs.split(",") if x)
    acc, missing = measure_tiles(pred, a.split, a.thr, errs, unk, pdfs)
    M = {"split": a.split, "thr": a.thr, "missing_pred": missing, "tiles": summarise(acc)}
    sweep = []
    for t in THRS:
        e2, u2 = [], []
        acc2, _ = measure_tiles(pred, a.split, t, e2, u2, pdfs); s = summarise(acc2)["all"]
        sweep.append({"thr": t, **{k: s[k] for k in ("recall", "precision", "precision_strict", "pred_right", "pred_errors", "pred_unknown")}})
    M["sweep"] = sweep
    with open(out / "errors.jsonl", "w") as f:
        for e in errs: f.write(json.dumps(e) + "\n")
    with open(out / "unknowns-tiles.jsonl", "w") as f:
        for e in unk: f.write(json.dumps(e) + "\n")
    if a.crops_pred:
        cu, ce = [], []
        M["crops"] = measure_crops(Path(a.crops_pred), a.split, a.thr, cu, ce, pdfs)
        with open(out / "unknowns-crops.jsonl", "w") as f:
            for e in cu: f.write(json.dumps(e) + "\n")
        with open(out / "errors-crops.jsonl", "w") as f:
            for e in ce: f.write(json.dumps(e) + "\n")
    json.dump(M, open(out / "metrics.json", "w"), indent=1)
    if not a.quiet:
        print(f"split {a.split} thr {a.thr} missing_pred {missing}")
        print(f"{'subgrupo':18s} {'n':>3s} {'found':>5s} {'right':>5s} {'recall':>6s} {'prec':>6s} {'(r/e/u)':>10s} {'strict':>6s} {'medIoU':>6s}")
        for k, r in M["tiles"].items():
            f = lambda v: "  -   " if v is None else f"{v:6.3f}"
            print(f"{k:18s} {r['samples']:3d} {r['found']:5d} {r['right']:5d} {f(r['recall'])} {f(r['precision'])} {r['pred_right']:3d}/{r['pred_errors']:2d}/{r['pred_unknown']:3d} {f(r['precision_strict'])} {f(r['median_iou'])}")
        if "crops" in M:
            print("crops:", json.dumps(M["crops"]["classes"]), "median iou", M["crops"]["median_iou"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
