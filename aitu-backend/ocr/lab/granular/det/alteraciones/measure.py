"""The official measure of the Alteraciones detector on the granular tiles and whole crops (rules: ``lab/granular/det/README.md`` section 8).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.alteraciones.measure --pred DIR --split val [--crops-pred DIR2] [--thr 0.4]

``--pred DIR`` holds ``<sample id>.json`` (the output of ``predict.py`` on the tiles of the categoría alteraciones, pixels of the tile; a missing file = empty prediction, counted in ``missing_pred``);
``--crops-pred DIR2`` holds ``<crop>.json`` of whole crops (also of the crops cut out of a full línea). ``--split test`` refuses to run without ``--read-test-once`` (the orchestrator reads test once).

What is known of a crop: ``known.py`` (every sign of the matchers' records with a final box: the one box of the dataset's truth, made by the segmentation network of ``lab/granular/alteraciones.py``, which
limits the box measures: a box that the network got wrong is a wrong truth). **A crop's truth is complete** when every sign printed in its annotation has a record (``known.complete``): then a prediction that nothing
known explains is a real error (``extra``); in an incomplete crop it is ``unknown``. Every prediction with score >= ``--thr`` is classified, in this order:
- ``right``: box IoU >= 0.6 with a known sign, the same kind AND the same ``place``; ``wrong-place`` (IoU >= 0.6, same kind, other place: found but at the wrong note), ``wrong-kind``, ``box`` (0.3 <= IoU < 0.6, same
  kind), ``dup`` (the truth was taken by a better score);
- not on a known sign: ``unsure-truth`` (on a sign the records hold with no final box: ignored), ``on-armadura`` / ``on-clave`` (the error that matters most), ``on-text`` (a word, a dynamic, a digit), ``on-head``
  (a head, stem, flag, dot or rest of the records), ``ornament`` (over a trino: ``unknown``, apart), ``border`` (tiles: touches the border, nothing else explains it: ignored), then ``extra`` (a complete crop) or ``unknown``.
Recall per subgrupo = right / known signs (tiles: the main sign of each sample; crops: every known sign with a box); also per rasgo; ``place`` right = among the signs found with the right kind.
Precision per predicted kind = right / (right + errors); ``precision_strict`` counts the unknowns as wrong. Also: what the RULES took out (``dropped``), classified the same way (a real sign the rules threw away is
``dropped_real``), and the rule checks over EVERY prediction that reaches the threshold (``rules.check_pred``). Writes ``metrics.json``, ``errors-*.jsonl``, ``unknowns-*.jsonl``, ``dropped-*.jsonl``."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
import cv2, numpy as np
from . import known as K, rules as R
from ... import tiles as T

SUBS = K.KINDS
THRS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
RASGOS = ("dentro-de-grupo", "en-acorde", "pequena", "entre-parentesis")
IOU_RIGHT, IOU_BOX = 0.6, 0.3
OUT = K.G / "det" / "alteraciones"
iou, inside = R.iou, R.inside


def shifted(b, tb): return [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]


def border(b, size): return bool(size) and (b[0] <= 1 or b[1] <= 1 or b[2] >= size[0] - 1 or b[3] >= size[1] - 1)


def classify(preds, alts, ctx, size=None, complete=True, taken=None):
    """-> [(class, detail, truth index or None, iou)] in the order of ``preds`` (sorted by score). ``taken`` = {truth index: ...} (filled; None = do not take: used for dropped items)"""
    out = []; take = taken is not None; taken = taken if take else {}
    for p in preds:
        b = p["box"]; best = max(range(len(alts)), key=lambda i: iou(b, alts[i]["box"]), default=None); bi = iou(b, alts[best]["box"]) if best is not None else 0.0
        if best is not None and bi >= IOU_RIGHT:
            t = alts[best]
            if t["kind"] != p["kind"]: out.append(("wrong-kind", f"{p['kind']} on {t['kind']}", best, bi)); continue
            if best in taken and take: out.append(("dup", "", best, bi)); continue
            if t["place"] is not None and p.get("place") != t["place"]: out.append(("wrong-place", f"{p.get('place')} on {t['place']}", best, bi)); taken.setdefault(best, ("place", bi, p)); continue
            if take: taken[best] = ("right", bi, p)
            out.append(("right", "", best, bi)); continue
        if best is not None and bi >= IOU_BOX:
            out.append(("box" if alts[best]["kind"] == p["kind"] else "wrong-kind", f"iou {bi:.2f} {p['kind']} on {alts[best]['kind']}", best, bi)); continue
        if any(iou(b, u["box"]) >= 0.2 or inside(b, u["box"]) >= 0.5 for u in ctx["unsure"]): out.append(("unsure-truth", "", None, 0)); continue
        if any(inside(b, s["box"]) >= 0.5 or iou(b, s["box"]) >= IOU_BOX for k in ctx["keys"] for s in k["signs"]) or any(iou(b, k["box"]) >= IOU_BOX for k in ctx["keys"]): out.append(("on-armadura", "", None, 0)); continue
        if any(iou(b, n["box"]) >= IOU_BOX or inside(b, n["box"]) >= 0.5 for n in ctx["neutral"]): out.append(("on-armadura", "neutral", None, 0)); continue
        if any(iou(b, c["box"]) >= IOU_BOX for c in ctx["clefs"]): out.append(("on-clave", "", None, 0)); continue
        if any(inside(b, t["box"]) >= 0.5 or iou(b, t["box"]) >= IOU_BOX for t in ctx["text"]): out.append(("on-text", "", None, 0)); continue
        if any(inside(b, o["box"]) >= 0.5 for o in ctx["other"]) or any(iou(b, o["box"]) >= 0.5 for o in ctx["other"]): out.append(("on-head", "", None, 0)); continue
        if any(inside(b, o["box"]) >= 0.5 or iou(b, o["box"]) >= IOU_BOX for o in ctx["ornament"]): out.append(("ornament", "", None, 0)); continue
        if border(b, size): out.append(("border", "", None, 0)); continue
        out.append(("extra" if complete else "unknown", "", None, 0))
    return out


def new_acc():
    return {"n": 0, "found": 0, "right": 0, "wrong_place": 0, "wrong_kind": 0, "missed": 0, "pred_right": 0, "pred_err": 0, "pred_unk": 0, "errors": Counter(), "ious": []}


def score_item(acc, kind, c, d=""):
    if c in ("border", "unsure-truth"): return
    a = acc[kind]
    if c == "right": a["pred_right"] += 1
    elif c in ("unknown", "ornament"): a["pred_unk"] += 1
    else: a["pred_err"] += 1; a["errors"][c] += 1


def read_pred(path: Path, thr):
    if not path.is_file(): return None
    d = json.load(open(path)); f = lambda L: sorted([p for p in L if p["score"] >= thr], key=lambda p: -p["score"])
    return {"alteraciones": f(d.get("alteraciones", [])), "dropped": [x for x in d.get("dropped", []) if x["score"] >= thr], "arm": d.get("arm", [])}


def context(kn, tb=None):
    """the known things of a crop (or of a tile: shifted into its pixels; a sign with a box is kept when at least 80 % of it lies inside the tile)"""
    if tb is None:
        return {k: kn[k] for k in ("alt", "unsure", "other", "text", "ornament", "neutral", "clefs", "keys")}
    W, H = tb[2] - tb[0], tb[3] - tb[1]; tile = [0, 0, W, H]
    mv = lambda L, need=0.0: [{**x, "box": shifted(x["box"], tb)} for x in L if inside(shifted(x["box"], tb), tile) > need and (min(x["box"][2] - tb[0], W) - max(x["box"][0] - tb[0], 0)) * (min(x["box"][3] - tb[1], H) - max(x["box"][1] - tb[1], 0))
                              >= need * (x["box"][2] - x["box"][0]) * (x["box"][3] - x["box"][1])]
    keys = [{**k, "box": shifted(k["box"], tb), "signs": [{**q, "box": shifted(q["box"], tb)} for q in k["signs"]]} for k in kn["keys"]]
    return {"alt": mv(kn["alt"], 0.8), "unsure": mv(kn["unsure"]), "other": mv(kn["other"]), "text": mv(kn["text"]), "ornament": mv(kn["ornament"]), "neutral": mv(kn["neutral"]), "clefs": mv(kn["clefs"]), "keys": keys}


def measure(pred_dir: Path, split: str, thr: float, errors_out: list, unknowns_out: list, dropped_out: list, crops=False, pdfs=(), check_rules=True, skip_crops=()):
    acc = {k: new_acc() for k in SUBS}; rg = {}; viol = Counter(); dropped = Counter(); dropped_cls = Counter(); missing = 0; nitems = 0; placed = Counter(); flags = Counter(); n_units = 0
    if not crops:
        samples = [s for lst in K.alt_samples().values() for s in lst if s["split"] == split and (not pdfs or s["crop"].split("__p0")[0] in pdfs)]
        units = [(s["id"], s["crop"], s) for s in sorted(samples, key=lambda s: s["id"])]
    else:
        units = [(c, c, None) for c in K.crops_of(split) if (not pdfs or c.split("__p0")[0] in pdfs) and (pred_dir / f"{c}.json").is_file() and K.known(c)["has_truth"]]
    for uid, cid, s in units:
        if cid in skip_crops: continue
        kn = K.known(cid); n_units += 1
        if s is not None:
            tb = s["tile_box"]; size = (tb[2] - tb[0], tb[3] - tb[1]); ctx = context(kn, tb)
            img = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE); complete = kn["complete"]
        else:
            size = None; ctx = context(kn); img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE); complete = kn["complete"]
        alts = ctx["alt"]
        pred = read_pred(pred_dir / f"{uid}.json", thr)
        if pred is None: missing += 1; pred = {"alteraciones": [], "dropped": [], "arm": []}
        for d in pred["dropped"]: dropped[d["rule"]] += 1
        if check_rules and img is not None and pred["alteraciones"]:
            if s is not None: staffs = R.staffs_for_tile(cid, s["tile_box"], img.shape[1])
            else: o, _ = T.load_ocr(cid); staffs = R.staffs_from_ocr(o, img.shape[1])
            nitems += len(pred["alteraciones"])
            for v in R.check_pred({"alteraciones": pred["alteraciones"]}, img, staffs or [], None, pred["arm"]): viol[v["rule"]] += 1; errors_out.append({"id": uid, "kind": "rule:" + v["rule"], "detail": f"alteracion {v['index']}"})
        taken = {}
        cl = classify(pred["alteraciones"], alts, ctx, size, complete, taken)
        for (c, d, bi, v), p in zip(cl, pred["alteraciones"]):
            score_item(acc, p["kind"], c, d)
            if c in ("unknown", "ornament"): unknowns_out.append({"id": uid, "crop": cid, "kind": p["kind"], "place": p.get("place"), "box": p["box"], "score": p["score"], "class": c})
            elif c not in ("right", "border", "unsure-truth"): errors_out.append({"id": uid, "crop": cid, "kind": c, "detail": d, "pred": p["box"], "pred_kind": p["kind"], "pred_place": p.get("place"), "score": p["score"]})
        # what the rules took out, classified the same way (nothing is taken from the truth)
        dl = classify([{**d, "place": None} for d in pred["dropped"]], alts, ctx, size, complete, None)
        for (c, dd, bi, v), d in zip(dl, pred["dropped"]):
            ok = c in ("right", "wrong-place")   # right box and kind: a real sign thrown away
            dropped_cls[(d["rule"], "real" if ok else c)] += 1
            if ok: dropped_out.append({"id": uid, "crop": cid, "rule": d["rule"], "box": d["box"], "kind": d["kind"], "score": d["score"], "truth_place": alts[bi]["place"]})
        # recall side
        if s is not None: targets = [i for i, t in enumerate(alts) if s["id"] in t.get("samples", [])]
        else: targets = list(range(len(alts)))
        for i in targets:
            t = alts[i]; a = acc[t["kind"]]; a["n"] += 1
            for r in t["rasgos"]:
                if r in RASGOS: rg.setdefault((t["kind"], r), Counter())["n"] += 1; rg.setdefault(("all", r), Counter())["n"] += 1
            if not t["rasgos"] or not any(r in RASGOS for r in t["rasgos"]): rg.setdefault(("all", "(ninguno)"), Counter())["n"] += 1
            tk = taken.get(i)
            if tk is not None:
                a["found"] += 1; p = tk[2]
                placed[(t["kind"], "found")] += 1; placed[("all", "found")] += 1
                if tk[0] == "right":
                    a["right"] += 1; a["ious"].append(tk[1]); placed[(t["kind"], "place")] += 1; placed[("all", "place")] += 1
                    for r in t["rasgos"]:
                        if r in RASGOS: rg[(t["kind"], r)]["right"] += 1; rg[("all", r)]["right"] += 1
                    if not any(r in RASGOS for r in t["rasgos"]): rg[("all", "(ninguno)")]["right"] += 1
                    flags[("pequena", "n")] += 1; flags[("pequena", "ok")] += (("pequena" in t["rasgos"]) == bool(p.get("small"))); flags[("parens", "n")] += 1; flags[("parens", "ok")] += (("entre-parentesis" in t["rasgos"]) == bool(p.get("parens")))
                else:
                    a["wrong_place"] += 1; errors_out.append({"id": uid, "crop": cid, "kind": "missed:wrong-place", "truth_kind": t["kind"], "truth": t["box"], "truth_place": t["place"], "pred_place": p.get("place")})
            else:
                a["missed"] += 1
                why = next((c for (c, d, bi, v) in cl if bi == i and c not in ("dup",)), "missed-nothing")
                errors_out.append({"id": uid, "crop": cid, "kind": "missed:" + why, "truth_kind": t["kind"], "truth": t["box"], "truth_place": t["place"], "rasgos": t["rasgos"]})
    return {"acc": acc, "rg": rg, "viol": viol, "dropped": dropped, "dropped_cls": dropped_cls, "missing": missing, "nitems": nitems, "placed": placed, "flags": flags, "units": n_units}


def summarise(m):
    acc, rg, placed = m["acc"], m["rg"], m["placed"]; rows = {}
    tot = new_acc()
    for k in SUBS:
        a = acc[k]; r, e, u = a["pred_right"], a["pred_err"], a["pred_unk"]
        rows[k] = {"truth": a["n"], "found": a["found"], "right": a["right"], "recall": a["right"] / a["n"] if a["n"] else None, "pred_right": r, "pred_errors": e, "pred_unknown": u,
                   "precision": r / (r + e) if r + e else None, "precision_strict": r / (r + e + u) if r + e + u else None, "median_iou": float(np.median(a["ious"])) if a["ious"] else None,
                   "errors": dict(a["errors"]), "wrong_place": a["wrong_place"], "missed": a["missed"], "place_right_of_found": (placed[(k, "place")] / placed[(k, "found")]) if placed[(k, "found")] else None}
        for f in ("n", "found", "right", "pred_right", "pred_err", "pred_unk", "wrong_place", "missed"): tot[f] += a[f]
        tot["errors"].update(a["errors"]); tot["ious"] += a["ious"]
    rows["_all"] = {"truth": tot["n"], "found": tot["found"], "right": tot["right"], "recall": tot["right"] / tot["n"] if tot["n"] else None, "pred_right": tot["pred_right"], "pred_errors": tot["pred_err"],
                    "pred_unknown": tot["pred_unk"], "precision": tot["pred_right"] / max(1, tot["pred_right"] + tot["pred_err"]), "precision_strict": tot["pred_right"] / max(1, tot["pred_right"] + tot["pred_err"] + tot["pred_unk"]),
                    "median_iou": float(np.median(tot["ious"])) if tot["ious"] else None, "errors": dict(tot["errors"]), "wrong_place": tot["wrong_place"], "missed": tot["missed"],
                    "place_right_of_found": placed[("all", "place")] / placed[("all", "found")] if placed[("all", "found")] else None}
    rows["_rasgos"] = {f"{k[0]}/{k[1]}": {"n": v["n"], "right": v["right"], "recall": v["right"] / v["n"] if v["n"] else None} for k, v in sorted(rg.items())}
    rows["_flags"] = {k: {"n": m["flags"][(k, "n")], "agree": m["flags"][(k, "ok")]} for k in ("pequena", "parens")}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", default=""); ap.add_argument("--split", required=True, choices=("train", "val", "test")); ap.add_argument("--crops-pred", default=""); ap.add_argument("--out", default="")
    ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    base = Path(a.pred or a.crops_pred); out = Path(a.out) if a.out else base.parent / f"measure-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    pdfs = tuple(x for x in a.only_pdfs.split(",") if x); M = {"split": a.split, "thr": a.thr}
    for name, d, crops in (("tiles", a.pred, False), ("crops", a.crops_pred, True)):
        if not d: continue
        errs, unk, drp = [], [], []
        m = measure(Path(d), a.split, a.thr, errs, unk, drp, crops, pdfs)
        M[name] = {"units": m["units"], "missing_pred": m["missing"], "subgrupos": summarise(m), "rule_violations": dict(m["viol"]), "items_checked": m["nitems"], "dropped_by_rules": dict(m["dropped"]),
                   "dropped_classified": {f"{k[0]}/{k[1]}": v for k, v in sorted(m["dropped_cls"].items())}}
        sweep = []
        for t in THRS:
            m2 = measure(Path(d), a.split, t, [], [], [], crops, pdfs, check_rules=False); s2 = summarise(m2)
            sweep.append({"thr": t, **{k: {"recall": s2[k]["recall"], "precision": s2[k]["precision"]} for k in SUBS + ("_all",)}})
        M[name]["sweep"] = sweep
        for nm, L in (("errors", errs), ("unknowns", unk), ("dropped", drp)):
            with open(out / f"{nm}-{name}.jsonl", "w") as f:
                for e in L: f.write(json.dumps(e) + "\n")
        if not a.quiet:
            S = M[name]["subgrupos"]
            print(f"== {name}: split {a.split} thr {a.thr} units {m['units']} missing_pred {m['missing']}; rule checks over {m['nitems']} predictions: violations {dict(m['viol'])}")
            print(f"   dropped by rules {dict(m['dropped'])}; classified {M[name]['dropped_classified']}")
            print(f"{'subgrupo':16s} {'n':>4s} {'right':>5s} {'recall':>7s} {'prec':>7s} {'(r/e/u)':>10s} {'strict':>7s} {'medIoU':>6s} {'place|found':>11s} errors")
            for k in SUBS + ("_all",):
                r = S[k]; f = lambda v: "   -   " if v is None else f"{v:7.3f}"
                print(f"{k:16s} {r['truth']:4d} {r['right']:5d} {f(r['recall'])} {f(r['precision'])} {r['pred_right']:3d}/{r['pred_errors']:2d}/{r['pred_unknown']:3d} {f(r['precision_strict'])} {f(r['median_iou'])[:6]} {f(r['place_right_of_found'])[:7]:>11s} {r['errors']} wrongplace {r['wrong_place']} missed {r['missed']}")
            print("rasgos", S["_rasgos"]); print("flags", S["_flags"])
            for s_ in M[name]["sweep"]: print(" thr", s_["thr"], {k[:5]: (round(v["recall"] or 0, 3), round(v["precision"] or 0, 3)) for k, v in s_.items() if k != "thr"})
    json.dump(M, open(out / "metrics.json", "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
