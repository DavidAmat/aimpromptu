"""The official measure of the Octavas detector (rules: ``lab/granular/det/README.md`` section 7) on granular tiles and whole crops.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.octavas.measure --pred DIR --split val [--crops-pred DIR2] [--thr 0.4] [--out DIR3]

``--pred DIR`` holds ``<sample id>.json`` of the tiles (``{"octavas": [...]}`` in pixels of the tile, a missing file = empty prediction), ``--crops-pred DIR2`` holds ``<crop>.json`` of whole crops.
``--split test`` refuses to run without ``--read-test-once``. What is known of a crop: ``known.py`` (the packs, number AND line, found by the matcher; ``open`` = the truth has marks no pack explains).
Every prediction with score >= thr is classified, in this order:
- ``right``: a known octava whose line overlaps it in x by 30 % and lies within 3 staff spaces in y, the same kind, BOTH ends of the line within 1 staff space of the truth's, and, when the truth has a
  number and the prediction too, the number boxes with IoU >= 0.6. The best match takes the truth;
- ``wrong:*`` (``kind``, ``start``, ``end``, ``number``, ``dup`` a second piece over a truth already taken = one octava reported as two, ``nonumber`` the truth has a number the prediction misses and the line
  starts in the image): it lies on a known octava but is not right;
- ``unknown``: nothing known explains it and the crop (or tile) has truth marks that no pack explains (a failed match: the place is not known); never an error by itself;
- ``false``: nothing known explains it and the truth has no open mark in the crop: a fingering 8 / 15, a dash line of text, a pedal... taken as an octava. Counted in ``wrong``.
Recall per kind = right / known; precision per predicted kind = right / (right + wrong). The error of each end in staff spaces is taken over the predictions that lie on a known octava (right or not).
Writes ``metrics.json``, ``errors.jsonl``, ``unknowns.jsonl`` into ``--out`` (default ``<G>/det/octavas/measure``)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from . import known as K
from ... import tiles as T

SP = 24.0
KINDS = ("8va", "8vb", "15ma", "15mb")
END_TOL, Y_TOL, X_OV, NUM_IOU = 1.0, 3.0, 0.3, 0.6
OUT = K.G / "det" / "octavas" / "measure"


def iou(a, b):
    return T._iou(a, b)


def lay(o):
    """(x0, x1, ycentre) of the line of an octava (prediction or truth)"""
    b = o["linea"]; return b[0], b[2], (b[1] + b[3]) / 2


def overlaps(p, t) -> bool:
    px0, px1, py = lay(p); tx0, tx1, ty = lay(t); ov = min(px1, tx1) - max(px0, tx0)
    return ov >= X_OV * max(1.0, min(px1 - px0, tx1 - tx0)) and abs(py - ty) <= Y_TOL * SP


def judge(p, t) -> tuple[str, dict]:
    """-> (verdict, ends error in spaces) of a prediction that lies on the truth ``t``"""
    px0, px1, _ = lay(p); tx0, tx1, _ = lay(t); e = {"d0": (px0 - tx0) / SP, "d1": (px1 - tx1) / SP}
    if p["kind"] != t["kind"]: return "kind", e
    if abs(e["d0"]) > END_TOL: return "start", e
    if abs(e["d1"]) > END_TOL: return "end", e
    if t["numero"] is not None and p.get("numero") is not None and iou(p["numero"], t["numero"]) < NUM_IOU: return "number", e
    if t["numero"] is not None and p.get("numero") is None and t["has_start"]: return "nonumber", e
    return "right", e


def classify(preds, truth, is_open):
    """-> [(verdict, detail, truth index or None, ends)] in the order of ``preds`` (best score first takes the truth); ``taken`` {truth index: pred index}"""
    order = sorted(range(len(preds)), key=lambda i: -preds[i]["score"]); out = {}; taken = {}
    on = {i: [j for j in range(len(truth)) if overlaps(preds[i], truth[j])] for i in order}
    for i in order:
        p = preds[i]; cands = on[i]
        if not cands:
            out[i] = ("unknown" if is_open else "false", "", None, None); continue
        res = []
        for j in cands:
            v, e = judge(p, truth[j]); res.append((0 if v == "right" else 1, abs(e["d0"]) + abs(e["d1"]), j, v, e))
        res.sort(key=lambda r: r[:3]); _, _, j, v, e = res[0]
        if j in taken:
            out[i] = ("wrong", "dup", j, e); continue
        if v == "right": taken[j] = i; out[i] = ("right", "", j, e)
        else: out[i] = ("wrong", v, j, e)
    return [out[i] for i in range(len(preds))], taken


class Acc:
    def __init__(self):
        self.truth = Counter(); self.right = Counter(); self.pred_right = Counter(); self.pred_wrong = Counter(); self.pred_unknown = Counter(); self.reasons = Counter(); self.ends = []; self.errors = []; self.unknowns = []; self.truth_missed = Counter(); self.truth_wrong = Counter()

    def add(self, uid, preds, truth, is_open, thr):
        preds = [p for p in preds if p.get("score", 1.0) >= thr]
        for t in truth: self.truth[t["kind"]] += 1
        res, taken = classify(preds, truth, is_open)
        for p, (v, d, j, e) in zip(preds, res):
            k = p["kind"]
            if v == "right": self.pred_right[k] += 1; self.right[truth[j]["kind"]] += 1
            elif v == "unknown": self.pred_unknown[k] += 1; self.unknowns.append({"id": uid, "pred": p["linea"], "kind": k})
            else:
                self.pred_wrong[k] += 1; self.reasons[d or v] += 1; self.errors.append({"id": uid, "kind": f"{v}:{d}" if d else v, "pred": p["linea"], "pred_kind": k, "truth": truth[j]["linea"] if j is not None else None, "truth_kind": truth[j]["kind"] if j is not None else None, "ends": e})
            if e is not None: self.ends.append((e["d0"], e["d1"]))
        for j, t in enumerate(truth):
            if j not in taken:
                if any(overlaps(p, t) for p in preds): self.truth_wrong[t["kind"]] += 1
                else: self.truth_missed[t["kind"]] += 1; self.errors.append({"id": uid, "kind": "missed", "pred": None, "pred_kind": None, "truth": t["linea"], "truth_kind": t["kind"], "ends": None})

    def summary(self):
        S = {}
        for k in KINDS + ("all",):
            ks = KINDS if k == "all" else (k,); n = sum(self.truth[x] for x in ks); r = sum(self.right[x] for x in ks); pr = sum(self.pred_right[x] for x in ks); pw = sum(self.pred_wrong[x] for x in ks); pu = sum(self.pred_unknown[x] for x in ks)
            S[k] = {"truth": n, "right": r, "wrong": sum(self.truth_wrong[x] for x in ks), "missed": sum(self.truth_missed[x] for x in ks), "recall": r / n if n else None, "precision": pr / (pr + pw) if pr + pw else None, "pred_right": pr, "pred_wrong": pw, "pred_unknown": pu}
        e = np.array(self.ends) if self.ends else np.zeros((0, 2)); S["ends_sp"] = {"n": len(e), "start_median_abs": float(np.median(np.abs(e[:, 0]))) if len(e) else None, "end_median_abs": float(np.median(np.abs(e[:, 1]))) if len(e) else None, "start_mean_abs": float(np.mean(np.abs(e[:, 0]))) if len(e) else None, "end_mean_abs": float(np.mean(np.abs(e[:, 1]))) if len(e) else None,
                                                   "start_max_abs": float(np.max(np.abs(e[:, 0]))) if len(e) else None, "end_max_abs": float(np.max(np.abs(e[:, 1]))) if len(e) else None, "start_within_1sp": int((np.abs(e[:, 0]) <= 1).sum()) if len(e) else 0, "end_within_1sp": int((np.abs(e[:, 1]) <= 1).sum()) if len(e) else 0}
        S["wrong_reasons"] = dict(self.reasons); return S


def tile_truth(s):
    """the known octavas of a tile in the tile's pixels (the crop's packs clipped by the tile's box) and whether the tile's crop has an open mark"""
    tb = s["tile_box"]; kn = K.known(s["crop"]); out = []
    for t in kn["octavas"]:
        lin = [t["linea"][0] - tb[0], t["linea"][1] - tb[1], t["linea"][2] - tb[0], t["linea"][3] - tb[1]]
        W = tb[2] - tb[0]
        if lin[2] <= 0 or lin[0] >= W: continue
        num = None if t["numero"] is None else [t["numero"][0] - tb[0], t["numero"][1] - tb[1], t["numero"][2] - tb[0], t["numero"][3] - tb[1]]
        if num is not None and (num[2] <= 0 or num[0] >= W): num = None
        out.append({**t, "linea": [max(0.0, lin[0]), lin[1], min(float(W), lin[2]), lin[3]], "numero": num})
    return out, kn["open"]


def measure(pred_dir, split, thr=0.4, tiles=True, out=None, ids=None):
    """-> (Acc, missing). ``tiles``: the samples of the split (categoria octavas, 8va / 8vb) with their tile; else the crops of the split (``pred_dir/<crop>.json``)"""
    acc = Acc(); missing = 0
    if tiles:
        ss = [json.loads(l) for l in open(T.GRAN_DS / "samples.jsonl")]; ss = [s for s in ss if s["categoria"] == "octavas" and s["split"] == split]
        for s in ss:
            if ids and s["id"] not in ids: continue
            p = Path(pred_dir) / f"{s['id']}.json"
            if not p.is_file(): missing += 1; preds = []
            else: preds = json.load(open(p))["octavas"]
            truth, op = tile_truth(s); acc.add(s["id"], preds, truth, op, thr)
    else:
        for cid in K.crops_of(split):
            if ids and cid not in ids: continue
            p = Path(pred_dir) / f"{cid}.json"
            if not p.is_file(): missing += 1; preds = []
            else: preds = json.load(open(p))["octavas"]
            kn = K.known(cid); acc.add(cid, preds, kn["octavas"], kn["open"], thr)
    return acc, missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--pred", default=""); ap.add_argument("--crops-pred", default=""); ap.add_argument("--split", default="val", choices=("train", "val", "test"))
    ap.add_argument("--thr", type=float, default=0.4); ap.add_argument("--out", default=""); ap.add_argument("--read-test-once", action="store_true"); a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    base = Path(a.out) if a.out else OUT / a.split; base.mkdir(parents=True, exist_ok=True); res = {"split": a.split, "thr": a.thr}
    for name, d, tiles in (("tiles", a.pred, True), ("crops", a.crops_pred, False)):
        if not d: continue
        acc, missing = measure(d, a.split, a.thr, tiles); res[name] = {"missing_pred": missing, **acc.summary()}
        with open(base / f"errors-{name}.jsonl", "w") as f:
            for e in acc.errors: f.write(json.dumps(e) + "\n")
        with open(base / f"unknowns-{name}.jsonl", "w") as f:
            for e in acc.unknowns: f.write(json.dumps(e) + "\n")
        S = res[name]; print(f"{name} {a.split}: missing_pred {missing}")
        for k in KINDS + ("all",):
            r = S[k]
            if r["truth"] or r["pred_right"] + r["pred_wrong"]: print(f"  {k:5s} truth {r['truth']:3d} right {r['right']:3d} wrong {r['wrong']:2d} missed {r['missed']:2d} recall {r['recall'] if r['recall'] is None else round(r['recall'], 3)} prec {r['precision'] if r['precision'] is None else round(r['precision'], 3)} (pred right/wrong/unknown {r['pred_right']}/{r['pred_wrong']}/{r['pred_unknown']})")
        print("  ends (sp)", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in S["ends_sp"].items()}, "wrong reasons", S["wrong_reasons"])
    (base / "metrics.json").write_text(json.dumps(res, indent=1)); return 0


if __name__ == "__main__":
    sys.exit(main())
