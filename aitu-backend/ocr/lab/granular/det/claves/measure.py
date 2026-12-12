"""The official measure of the Claves and Armadura detector on the granular tiles and whole crops (rules: ``lab/granular/det/README.md`` section 6).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.claves.measure --pred DIR --split val [--crops-pred DIR2 [--ocr-staffs]] [--thr 0.4]

``--pred DIR`` holds ``<sample id>.json`` (the output of ``predict.py``, in pixels of the tile; a missing file = empty prediction, counted in ``missing_pred``). ``--crops-pred DIR2`` holds
``<crop>.json`` of whole crops. ``--split test`` refuses to run without ``--read-test-once`` (the orchestrator reads test once).

What is known of a crop: ``known.py`` (samples with final boxes, the uncapped records of the clefs, the alteraciones of notes confirmed by the truth). Every prediction with score >= ``--thr``
is classified, in this order:
- clave: ``right`` (IoU >= 0.6 with a known clave and the same kind; the best score takes a truth, a second one is ``dup``), ``wrong-kind`` (IoU >= 0.6, the other clave), ``box`` (0.3 <= IoU < 0.6);
- armadura: ``right`` = IoU >= 0.6 with a known armadura, the SAME kind and the SAME count of signs; ``wrong-count`` / ``wrong-kind`` (IoU >= 0.6); ``box``; and for every sign IoU >= 0.6 + the sign kind
  (``sign_recall`` / ``sign_precision`` per kind, on the armaduras found);
- the error that matters most: ``on-alteracion`` (a clave or an armadura sign that sits on an alteracion of a note, IoU >= 0.3 or inside it by 60 %) and ``on-armadura`` / ``on-clave``;
- ``neutral``: on an armadura that has no final boxes (a record only): ignored; ``border`` (tiles): touches the tile's border, none of the above: ignored;
- ``unknown``: nothing known explains it. Counted apart (``unknown``), never an error by itself; ``precision_strict`` counts it as wrong.
Recall per subgrupo = right / known (a tile sample's main item; on whole crops every known item with a final box). Precision per predicted kind = right / (right + errors).
RULE CHECKS (``rules.check_pred``: a box in one pentagrama, nothing empty, no white border of more than 4 px, an armadura's signs in order at plausible heights) run over EVERY prediction of
the split that reaches the threshold (the output of ``predict.py`` obeys them by construction: what it took out is in ``dropped``, counted here too); ``metrics.json`` holds the violations by rule.
Writes ``metrics.json``, ``errors.jsonl``, ``unknowns.jsonl`` (+ ``-crops``)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter
from pathlib import Path
import cv2, numpy as np
from . import known as K, rules as R
from ... import tiles as T

SUBS = ("clave-de-sol", "clave-de-fa", "sostenidos", "bemoles", "cambio-con-becuadros")
THRS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
IOU_RIGHT, IOU_BOX = 0.6, 0.3
OUT = K.G / "det" / "claves"


def iou(a, b): return K._iou(a, b)


def inside(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    return w * h / max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def shifted(b, tb): return [b[0] - tb[0], b[1] - tb[1], b[2] - tb[0], b[3] - tb[1]]


def on_alt(b, alts):
    return any(iou(b, a["box"]) >= IOU_BOX or inside(b, a["box"]) >= 0.6 for a in alts)


def border(b, size): return bool(size) and (b[0] <= 1 or b[1] <= 1 or b[2] >= size[0] - 1 or b[3] >= size[1] - 1)


def classify_clefs(preds, clefs, keys, neutral, alts, size=None):
    """-> [(class, detail, truth index or None, iou)] in the order of ``preds`` (sorted by score) and {truth index: iou} of those taken"""
    out, taken = [], {}
    for p in preds:
        b = p["box"]; best = max(range(len(clefs)), key=lambda i: iou(b, clefs[i]["box"]), default=None); bi = iou(b, clefs[best]["box"]) if best is not None else 0.0
        if best is not None and bi >= IOU_RIGHT:
            t = clefs[best]
            if t["kind"] != p["kind"]: out.append(("wrong-kind", f"{p['kind']} on {t['kind']}", best, bi)); continue
            if best in taken: out.append(("dup", "", best, bi)); continue
            taken[best] = bi; out.append(("right", "", best, bi)); continue
        if best is not None and bi >= IOU_BOX:
            out.append(("box" if clefs[best]["kind"] == p["kind"] else "wrong-kind", f"iou {bi:.2f} {p['kind']} on {clefs[best]['kind']}", best, bi)); continue
        if on_alt(b, alts): out.append(("on-alteracion", "", None, 0)); continue
        if any(inside(b, s["box"]) >= 0.6 for k in keys for s in k["signs"]) or any(iou(b, k["box"]) >= IOU_BOX for k in keys): out.append(("on-armadura", "", None, 0)); continue
        if any(iou(b, n["box"]) >= IOU_BOX or inside(b, n["box"]) >= 0.6 for n in neutral): out.append(("neutral", "", None, 0)); continue
        if border(b, size): out.append(("border", "", None, 0)); continue
        out.append(("unknown", "", None, 0))
    return out, taken


def classify_keys(preds, keys, clefs, neutral, alts, size=None):
    out, taken = [], {}
    for p in preds:
        b = p["box"]; best = max(range(len(keys)), key=lambda i: iou(b, keys[i]["box"]), default=None); bi = iou(b, keys[best]["box"]) if best is not None else 0.0
        if best is not None and bi >= IOU_RIGHT:
            t = keys[best]
            if t["kind"] != p["kind"]: out.append(("wrong-kind", f"{p['kind']} on {t['kind']}", best, bi)); continue
            if t["count"] != p["count"]: out.append(("wrong-count", f"{p['count']} on {t['count']}", best, bi)); continue
            if best in taken: out.append(("dup", "", best, bi)); continue
            ok = len(p["signs"]) == len(t["signs"]) and all(iou(a["box"], c["box"]) >= IOU_RIGHT and a["kind"] == c["kind"] for a, c in zip(p["signs"], t["signs"]))
            taken[best] = (p, bi, ok)
            out.append(("right" if ok else "right-signs-off", "" if ok else "a sign box or kind off", best, bi)); continue
        if best is not None and bi >= IOU_BOX: out.append(("box", f"iou {bi:.2f}", best, bi)); continue
        if any(on_alt(s["box"], alts) for s in p["signs"]): out.append(("on-alteracion", "", None, 0)); continue
        if any(iou(b, c["box"]) >= IOU_BOX for c in clefs): out.append(("on-clave", "", None, 0)); continue
        if any(iou(b, n["box"]) >= IOU_BOX or inside(b, n["box"]) >= 0.6 for n in neutral): out.append(("neutral", "", None, 0)); continue
        if border(b, size): out.append(("border", "", None, 0)); continue
        out.append(("unknown", "", None, 0))
    return out, taken


def read_pred(path: Path, thr):
    if not path.is_file(): return None
    d = json.load(open(path)); f = lambda L: sorted([p for p in L if p["score"] >= thr], key=lambda p: -p["score"])
    return {"claves": f(d.get("claves", [])), "armaduras": f(d.get("armaduras", [])), "dropped": d.get("dropped", [])}


def new_acc():
    return {"n": 0, "found": 0, "right": 0, "wrong_kind": 0, "wrong_count": 0, "signs_off": 0, "missed": 0, "pred_right": 0, "pred_err": 0, "pred_unk": 0, "errors": Counter(), "ious": [],
            "sign_found": 0, "sign_total": 0}


def score_item(acc, kind, cl, p, truth_kind=None):
    c = cl[0]
    if c in ("neutral", "border"): return
    if c == "right" or c == "right-signs-off": acc[kind]["pred_right"] += 1 if c == "right" else 0; acc[kind]["pred_err"] += 1 if c != "right" else 0
    elif c == "unknown": acc[kind]["pred_unk"] += 1
    else: acc[kind]["pred_err"] += 1; acc[kind]["errors"][c] += 1


def violations(pred_full, img, staffs):
    """rule violations of the items of a prediction that reach the threshold (what ``read_pred`` kept) + the number it took out itself"""
    return R.check_pred({"claves": pred_full["claves"], "armaduras": pred_full["armaduras"]}, img, staffs)


def measure(pred_dir: Path, split: str, thr: float, errors_out: list, unknowns_out: list, crops=False, ocr_staffs=False, pdfs=(), check_rules=True, skip_crops=()):
    acc = {k: new_acc() for k in SUBS}; rg = {}; viol = Counter(); dropped = Counter(); missing = 0; nitems = 0; sign_stats = Counter()
    if not crops:
        samples = [s for lst in K.samples_by_crop().values() for s in lst if s["split"] == split and s["categoria"] in ("claves", "armadura") and (not pdfs or s["crop"].split("__p0")[0] in pdfs)]
        units = [(s["id"], s["crop"], s) for s in sorted(samples, key=lambda s: s["id"])]
    else:
        units = [(c, c, None) for c in K.crops_of(split) if (not pdfs or c.split("__p0")[0] in pdfs) and (pred_dir / f"{c}.json").is_file()]
    for uid, cid, s in units:
        if cid in skip_crops: continue
        kn = K.known(cid)
        if s is not None:
            tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]; size = (W, H)
            mv = lambda b: shifted(b, tb)
            inb = lambda b: iou(b, [tb[0], tb[1], tb[2], tb[3]]) > 0 and inside(b, [tb[0], tb[1], tb[2], tb[3]]) >= 0.8
            clefs = [{**c, "box": mv(c["box"])} for c in kn["clefs"] if inb(c["box"])]
            keys = [{**k, "box": mv(k["box"]), "signs": [{**q, "box": mv(q["box"])} for q in k["signs"]]} for k in kn["keys"] if inb(k["box"])]
            neutral = [{"box": mv(n["box"])} for n in kn["neutral"]]; alts = [{"box": mv(a["box"])} for a in kn["alt"]]
            img = cv2.imread(str(T.TILES / s["tile"]), cv2.IMREAD_GRAYSCALE)
        else:
            size = None; clefs, keys, neutral, alts = kn["clefs"], kn["keys"], kn["neutral"], kn["alt"]
            img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), cv2.IMREAD_GRAYSCALE)
        pred = read_pred(pred_dir / f"{uid}.json", thr)
        if pred is None: missing += 1; pred = {"claves": [], "armaduras": [], "dropped": []}
        for d in pred["dropped"]:
            if d["score"] >= thr: dropped[d["rule"]] += 1
        # the rule checks over every prediction that reaches the threshold
        if check_rules and img is not None and (pred["claves"] or pred["armaduras"]):
            if ocr_staffs and crops:
                o, _ = T.load_ocr(cid); staffs = R.staffs_from_ocr(o, img.shape[1])
            elif ocr_staffs and s is not None: staffs = R.staffs_for_tile(cid, s["tile_box"], img.shape[1])
            else: staffs = R.find_staffs(img)
            nitems += len(pred["claves"]) + len(pred["armaduras"])
            for v in violations(pred, img, staffs): viol[v["rule"]] += 1; errors_out.append({"id": uid, "kind": "rule:" + v["rule"], "detail": f"{v['item']} {v['index']}"})
        ccl, ctaken = classify_clefs(pred["claves"], clefs, keys, neutral, alts, size)
        kcl, ktaken = classify_keys(pred["armaduras"], keys, clefs, neutral, alts, size)
        for (c, d, bi, v), p in zip(ccl, pred["claves"]):
            score_item(acc, p["kind"], (c, d), p)
            if c == "unknown": unknowns_out.append({"id": uid, "crop": cid, "item": "clave", "kind": p["kind"], "box": p["box"], "score": p["score"]})
            elif c not in ("right", "neutral", "border"): errors_out.append({"id": uid, "kind": c, "detail": d, "item": "clave", "pred": p["box"], "pred_kind": p["kind"], "score": p["score"]})
        for (c, d, bi, v), p in zip(kcl, pred["armaduras"]):
            score_item(acc, {"sostenidos": "sostenidos", "bemoles": "bemoles"}.get(p["kind"], "cambio-con-becuadros"), (c, d), p)
            if c == "unknown": unknowns_out.append({"id": uid, "crop": cid, "item": "armadura", "kind": p["kind"], "count": p["count"], "box": p["box"], "score": p["score"]})
            elif c != "right" and c not in ("neutral", "border"): errors_out.append({"id": uid, "kind": c, "detail": d, "item": "armadura", "pred": p["box"], "pred_kind": p["kind"], "count": p["count"], "score": p["score"]})
            if bi is not None and c in ("right", "right-signs-off", "wrong-count", "wrong-kind"):   # the signs of the armadura found
                t = keys[bi]
                for q in t["signs"]:
                    sign_stats[(q["kind"], "truth")] += 1
                    if any(iou(q["box"], a["box"]) >= IOU_RIGHT and a["kind"] == q["kind"] for a in p["signs"]): sign_stats[(q["kind"], "found")] += 1
                for a in p["signs"]:
                    sign_stats[(a["kind"], "pred")] += 1
                    if any(iou(q["box"], a["box"]) >= IOU_RIGHT and a["kind"] == q["kind"] for q in t["signs"]): sign_stats[(a["kind"], "pred-right")] += 1
        # recall side
        if s is not None:
            main_k = [i for i, k in enumerate(keys) if k.get("sample") == s["id"]]; main_c = [i for i, c in enumerate(clefs) if c.get("sample") == s["id"]]
            targets = [("c", i) for i in main_c] + [("k", i) for i in main_k]
        else:
            targets = [("c", i) for i, c in enumerate(clefs)] + [("k", i) for i, k in enumerate(keys)]
        for kind_, i in targets:
            t = clefs[i] if kind_ == "c" else keys[i]; sub = t["kind"]; a = acc[sub]; a["n"] += 1
            tag = ("pequena" if t.get("small") else ("inicio-de-linea" if s and "inicio-de-linea" in s["rasgos"] else ("medio-de-linea" if s else None))) if kind_ == "c" else None
            if tag: rg.setdefault((sub, tag), Counter())["n"] += 1
            taken = ctaken if kind_ == "c" else ktaken
            if i in taken:
                a["found"] += 1
                okp = taken[i] if kind_ == "c" else taken[i][1]
                if kind_ == "c" or taken[i][2]:
                    a["right"] += 1; a["ious"].append(okp)
                    if tag: rg[(sub, tag)]["right"] += 1
                else: a["signs_off"] += 1; errors_out.append({"id": uid, "kind": "missed-signs-off", "truth_kind": sub})
            else:
                a["missed"] += 1; cl_ = ccl if kind_ == "c" else kcl
                why = next((c for (c, d, bi, v) in cl_ if bi == i and c != "dup"), "missed-nothing")
                errors_out.append({"id": uid, "kind": "missed:" + why, "truth_kind": sub, "truth": t["box"], "count": t.get("count")})
    return acc, rg, viol, dropped, missing, nitems, sign_stats


def summarise(acc, rg, sign_stats):
    rows = {}
    for k in SUBS:
        a = acc[k]; r, e, u = a["pred_right"], a["pred_err"], a["pred_unk"]
        rows[k] = {"truth": a["n"], "found": a["found"], "right": a["right"], "recall": a["right"] / a["n"] if a["n"] else None, "pred_right": r, "pred_errors": e, "pred_unknown": u,
                   "precision": r / (r + e) if r + e else None, "precision_strict": r / (r + e + u) if r + e + u else None, "median_iou": float(np.median(a["ious"])) if a["ious"] else None,
                   "errors": dict(a["errors"]), "signs_off": a["signs_off"], "missed": a["missed"]}
    rows["_rasgos"] = {f"{k[0]}/{k[1]}": {"n": v["n"], "right": v["right"]} for k, v in rg.items()}
    rows["_signs"] = {k: {"truth": sign_stats[(k, "truth")], "found": sign_stats[(k, "found")], "pred": sign_stats[(k, "pred")], "pred_right": sign_stats[(k, "pred-right")]} for k in ("sostenido", "bemol", "becuadro")}
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", default=""); ap.add_argument("--split", required=True, choices=("train", "val", "test")); ap.add_argument("--crops-pred", default=""); ap.add_argument("--out", default="")
    ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--ocr-staffs", action="store_true")
    ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    base = Path(a.pred or a.crops_pred); out = Path(a.out) if a.out else base.parent / f"measure-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    pdfs = tuple(x for x in a.only_pdfs.split(",") if x); M = {"split": a.split, "thr": a.thr}
    sp = Path(__file__).with_name("truth-suspect.txt"); suspect = {l.split("#")[0].strip() for l in open(sp) if l.strip() and not l.startswith("#")} if sp.is_file() else set()
    for name, d, crops in (("tiles", a.pred, False), ("crops", a.crops_pred, True)):
        if not d: continue
        errs, unk = [], []
        acc, rg, viol, dropped, missing, nitems, ss = measure(Path(d), a.split, a.thr, errs, unk, crops, a.ocr_staffs, pdfs)
        M[name] = {"missing_pred": missing, "subgrupos": summarise(acc, rg, ss), "rule_violations": dict(viol), "items_checked": nitems, "dropped_by_rules": dict(dropped)}
        sweep = []
        for t in THRS:
            e2, u2 = [], []; acc2, rg2, _, _, _, _, _ = measure(Path(d), a.split, t, e2, u2, crops, a.ocr_staffs, pdfs); s2 = summarise(acc2, rg2, ss)
            sweep.append({"thr": t, **{k: {"recall": s2[k]["recall"], "precision": s2[k]["precision"]} for k in SUBS[:4]}})
        M[name]["sweep"] = sweep
        if suspect and a.split == "val":   # the same measure without the crops whose truth looks wrong (``truth-suspect.txt``, found by eye on the drawn errors)
            acc3, rg3, _, _, _, _, ss3 = measure(Path(d), a.split, a.thr, [], [], crops, a.ocr_staffs, pdfs, check_rules=False, skip_crops=suspect)
            M[name]["without_suspect_truths"] = {"crops_skipped": sorted(suspect), "subgrupos": {k: v for k, v in summarise(acc3, rg3, ss3).items() if not k.startswith("_")}}
        with open(out / f"errors-{name}.jsonl", "w") as f:
            for e in errs: f.write(json.dumps(e) + "\n")
        with open(out / f"unknowns-{name}.jsonl", "w") as f:
            for e in unk: f.write(json.dumps(e) + "\n")
        if not a.quiet:
            print(f"== {name}: split {a.split} thr {a.thr} missing_pred {missing}; rule checks over {nitems} predictions: violations {dict(viol)}, dropped by rules {dict(dropped)}")
            print(f"{'subgrupo':22s} {'n':>4s} {'right':>5s} {'recall':>7s} {'prec':>7s} {'(r/e/u)':>10s} {'strict':>7s} {'medIoU':>6s} errors")
            for k in SUBS:
                r = M[name]["subgrupos"][k]; f = lambda v: "   -   " if v is None else f"{v:7.3f}"
                print(f"{k:22s} {r['truth']:4d} {r['right']:5d} {f(r['recall'])} {f(r['precision'])} {r['pred_right']:3d}/{r['pred_errors']:2d}/{r['pred_unknown']:3d} {f(r['precision_strict'])} {f(r['median_iou'])[:6]} {r['errors']} found {r['found']} off {r['signs_off']}")
            print("rasgos", M[name]["subgrupos"]["_rasgos"]); print("signs", M[name]["subgrupos"]["_signs"])
            if "without_suspect_truths" in M[name]:
                print("without the", len(suspect), "crops whose truth looks wrong:", {k: (v["right"], v["truth"], round(v["recall"] or 0, 3), round(v["precision"] or 0, 3)) for k, v in M[name]["without_suspect_truths"]["subgrupos"].items() if v["truth"]})
            for s_ in M[name]["sweep"]: print(" thr", s_["thr"], {k.split('-')[-1][:4]: (round(v["recall"] or 0, 3), round(v["precision"] or 0, 3)) for k, v in s_.items() if k != "thr"})
    json.dump(M, open(out / "metrics.json", "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
