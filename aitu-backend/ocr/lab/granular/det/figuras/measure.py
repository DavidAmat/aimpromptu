"""The measure of the Figuras sueltas detector (``det/README.md`` section 10), on granular tiles and on whole crops of a split.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.figuras.measure --pred DIR --mode tiles|crops [--split val] [--thr 0.5] [--out DIR]
    (``--split test`` refuses without ``--read-test-once``: only the orchestrator reads it)

``DIR`` holds one ``<id>.json`` per granular tile (the sample id) or per crop, the contract of section 10 in the pixels of that image (a tile: its own pixels; the staffs the
measure uses are the crop's: the pentagrama of a head is the nearest one of the OCR's lines, the place is the detector's).

**Tiles** (one sample = one main figura suelta): the sample is right when a predicted figura has the same heads (one to one, centre within 0.5 space, the same place), the palo
(x within 5 px, each end within 0.75 space, null when the truth has none) and the same figure. Parts are reported apart (heads, palo, figure, gancho IoU >= 0.6). Every other
predicted figura of the tile is classified by the crop's truth: right (a whole truth unit), error (a truth figura wrong, a note of a grupo, a nota de adorno or small head) or
``unknown`` (nothing explains it: counted apart); one that touches the tile's border and is not right is ignored (cut).
**Crops**: the truth is every unit of the ``.ann`` (``known.scene``). A truth figura is right when a predicted one has the same heads (the same pentagrama and place, x within 0.5
space of the OCR head, 2 spaces when the column was estimated) and the same figure; kinds of error: ``not-found``, ``heads-missing`` (the prediction holds some of the heads),
``heads-extra``, ``heads-wrong``, ``figure`` (expected -> got). A prediction that explains no truth unit is ``extra``; one on a note of a grupo ``grupo-note``; on a small
head ``small``; a second one for a unit already right ``duplicate``; one that shares heads with a figura but is wrong ``related``. Precision = right predictions / predictions.
Recall and precision per subgrupo (the truth's for recall, the prediction's for precision)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from . import known as K

SP = 24.0
SUBS = ("redonda", "blanca", "negra", "corchea", "semicorchea", "fusa-o-semifusa", "acorde")
GATE_EXACT, GATE_EST = 0.5 * SP, 2.0 * SP


def cx(b): return 0.5 * (b[0] + b[2])
def cy(b): return 0.5 * (b[1] + b[3])


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0: return 0.0
    i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def line_y(line, x):
    x0, y0, x1, y1 = line
    return y0 if x1 == x0 else y0 + (y1 - y0) * (min(max(x, x0), x1) - x0) / (x1 - x0)


def staff_of(staffs: list, x: float, y: float) -> str | None:
    """name of the pentagrama of the OCR whose middle line is the nearest to (x, y)"""
    if not staffs: return None
    return min(staffs, key=lambda s: abs(line_y(s["lines"][2], x) - y))["name"]


def subgrupo_of(p: dict) -> str:
    """the subgrupo a prediction claims (its own ``subgrupo`` when given, else from heads and figure)"""
    if p.get("subgrupo"): return p["subgrupo"]
    if len(p["heads"]) >= 2: return "acorde"
    return {1: "redonda", 2: "blanca", 4: "negra", 8: "corchea", 16: "semicorchea"}.get(p["figure"], "fusa-o-semifusa")


def prep_pred(p: dict, staffs: list, dx=0.0, dy=0.0) -> dict:
    """a predicted figura with its heads placed: [(staff name, place, x, y)] in crop pixels (the pred is in tile pixels, shifted by (dx, dy))"""
    hs = []
    for h in p["heads"]:
        b = h["box"]; x, y = cx(b) + dx, cy(b) + dy
        hs.append((staff_of(staffs, x, y), int(h["place"]), x, y))
    palo = [p["palo"][0] + dx, p["palo"][1] + dy, p["palo"][2] + dx, p["palo"][3] + dy] if p.get("palo") else None
    gb = p.get("gancho"); gb = [gb[0] + dx, gb[1] + dy, gb[2] + dx, gb[3] + dy] if gb else None
    box = [p["box"][0] + dx, p["box"][1] + dy, p["box"][2] + dx, p["box"][3] + dy]
    return {"same_note": bool(p.get("same_note")), "heads": hs, "palo": palo, "gancho": gb, "figure": int(p["figure"]), "sub": subgrupo_of(p), "score": float(p.get("score", 1.0)), "box": box, "raw": p}


def head_gate(u_head) -> float:
    return GATE_EXACT if u_head["ocr"] is not None else GATE_EST


def match_heads(ph: list, uh: list, loose: bool = False):
    """one-to-one pairs between predicted heads [(staff, place, x, y)] and truth heads (dicts): same staff and place, x within the gate; cheapest total |dx|"""
    pairs = []
    cand = []
    for i, p in enumerate(ph):
        for j, t in enumerate(uh):
            if p[0] == t["staff"] and p[1] == t["place"] and (t["x"] is None or abs(p[2] - t["x"]) <= (GATE_EST if loose else head_gate(t))):
                cand.append((abs(p[2] - (t["x"] if t["x"] is not None else p[2])), i, j))
    cand.sort(); ui, uj = set(), set()
    for d, i, j in cand:
        if i in ui or j in uj: continue
        ui.add(i); uj.add(j); pairs.append((i, j))
    return pairs


def classify_crop(units: list, preds: list) -> dict:
    """truth units (kind figura / grupo / adorno / small) against predictions (``prep_pred``) of one crop -> {"truth": [row], "pred": [row]}"""
    fig = [u for u in units if u["kind"] == "figura"]
    share = {}   # (ti, pi) -> pairs
    for ti, u in enumerate(units):
        for pi, p in enumerate(preds):
            pr = match_heads(p["heads"], u["heads"], p.get("same_note", False))
            if pr: share[(ti, pi)] = pr
    right_of = {}   # truth index -> pred index
    trows = []
    for ti, u in enumerate(units):
        if u["kind"] != "figura": continue
        nT = len(u["heads"]); best = None
        for pi, p in enumerate(preds):
            pr = share.get((ti, pi))
            if not pr: continue
            full = len(pr) == nT == len(p["heads"])
            exact = full and p["figure"] == u["figure"]
            key = (exact, full, len(pr), p["score"])
            if best is None or key > best[0]: best = (key, pi)
        if best is None: kind, det, pi = "not-found", {}, None
        else:
            pi = best[1]; p = preds[pi]; (exact, full, m, _), nP = best[0], len(p["heads"])
            if exact: kind, det = "right", {}; right_of[ti] = pi
            elif full: kind, det = "figure", {"expected": u["figure"], "got": p["figure"]}
            elif m == nP: kind, det = "heads-missing", {"missing": nT - m}
            elif m == nT: kind, det = "heads-extra", {"extra": nP - m}
            else: kind, det = "heads-wrong", {"missing": nT - m, "extra": nP - m}
        trows.append({"ti": ti, "key": u["key"], "sub": u["sub"], "figure": u["figure"], "kind": kind, "detail": det, "pred": pi, "box": u["box"], "heads": [(h["staff"], h["place"]) for h in u["heads"]],
                      "x": u["x"], "fail": u["fail"]})
    taken = set(right_of.values()); prows = []
    for pi, p in enumerate(preds):
        if pi in taken:
            prows.append({"pi": pi, "sub": p["sub"], "kind": "right", "score": p["score"], "box": p["box"], "figure": p["figure"]}); continue
        tis = [ti for ti in range(len(units)) if (ti, pi) in share]
        kind, det = "extra", {}
        figs = [ti for ti in tis if units[ti]["kind"] == "figura"]
        if figs:
            if any(ti in right_of and right_of[ti] != pi for ti in figs) and all(ti in right_of for ti in figs): kind = "duplicate"
            else: kind = "related"
            det = {"truth": [units[ti]["key"] for ti in figs]}
        elif tis:
            ks = {units[ti]["kind"] for ti in tis}
            kind = "grupo-note" if "grupo" in ks else "small"
        if p.get("same_note") and kind in ("extra", "grupo-note", "small", "duplicate"): kind = "same-note"   # the truth writes the same note once: the other figura is neither right nor an error
        prows.append({"pi": pi, "sub": p["sub"], "kind": kind, "detail": det, "score": p["score"], "box": p["box"], "figure": p["figure"], "heads": [h[:2] for h in p["heads"]]})
    return {"truth": trows, "pred": prows}


# ------------------------------------------------------------------------------------------------ tiles


def palo_ok(pb, tb) -> bool:
    if pb is None or tb is None: return pb is None and tb is None
    return abs(cx(pb) - cx(tb)) <= 5 and abs(pb[1] - tb[1]) <= 0.75 * SP and abs(pb[3] - tb[3]) <= 0.75 * SP


def tile_truth(s: dict) -> dict:
    """the main figura of a tile sample: heads (box, place), palo box, gancho box, figure (tile pixels)"""
    hs = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]; pa = [b for b in s["boxes"] if b["label"] == "palo" and b["main"]]; ga = [b for b in s["boxes"] if b["label"] == "gancho" and b["main"]]
    bx = lambda b: [b["x0"], b["y0"], b["x1"], b["y1"]]
    return {"heads": [(bx(b), b["place"]) for b in hs], "palo": bx(pa[0]) if pa else None, "gancho": bx(ga[0]) if ga else None, "figure": s["fields"]["figure"], "sub": s["subgrupo"]}


def tile_match(T: dict, p: dict) -> dict:
    """a prepared prediction (tile pixels, dx = dy = 0) against the main truth: which parts are right"""
    ph = p["heads"]; used = set(); n_ok = 0
    for hb, pl in T["heads"]:
        for i, h in enumerate(ph):
            if i in used or h[1] != pl: continue
            if abs(h[2] - cx(hb)) <= 0.5 * SP and abs(h[3] - cy(hb)) <= 0.5 * SP: used.add(i); n_ok += 1; break
    heads_ok = n_ok == len(T["heads"]) == len(ph)
    return {"heads": heads_ok, "n_heads": n_ok, "palo": palo_ok(p["palo"], T["palo"]), "figure": p["figure"] == T["figure"],
            "gancho": (iou(p["gancho"], T["gancho"]) >= 0.6) if (p["gancho"] and T["gancho"]) else (p["gancho"] is None and T["gancho"] is None)}


def measure_tiles(pred_dir: Path, split: str, thr: float, only_crops=None) -> dict:
    acc = defaultdict(Counter); rows = []; unk = []; missing = 0; part = defaultdict(Counter); errs = []; prec = defaultdict(Counter); rule_n = Counter()
    for s in K.tile_samples(split):
        if only_crops and s["crop"] not in only_crops: continue
        sc = K.scene(s["crop"]); f = pred_dir / f"{s['id']}.json"
        if sc is None: continue
        T = tile_truth(s); tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"figuras": []}
        staffs = sc["staffs"]
        preds = [prep_pred(p, staffs, tb[0], tb[1]) for p in d.get("figuras", []) if p.get("score", 1) >= thr]
        sub = s["subgrupo"]; acc[sub]["n"] += 1
        main = K.unit_of_sample(sc, s); main_key = main["key"] if main else None
        # the tile's main: the best prediction on it (tile pixels)
        tpreds = [prep_pred(p, staffs, 0, 0) for p in d.get("figuras", []) if p.get("score", 1) >= thr]
        best = None
        for p in tpreds:
            m = tile_match(T, p); k = (m["heads"] and m["palo"] and m["figure"], m["heads"], m["n_heads"], m["palo"], m["figure"], p["score"])
            if m["n_heads"] > 0 and (best is None or k > best[0]): best = (k, p, m)
        if best is None: acc[sub]["not_found"] += 1; errs.append({"id": s["id"], "kind": "not-found", "truth": sub, "figure": T["figure"]}); right_pred = None
        else:
            _, p, m = best
            for k in ("heads", "palo", "figure", "gancho"): part[sub][k] += bool(m[k]); part["all"][k] += bool(m[k])
            part[sub]["n"] += 1; part["all"]["n"] += 1
            if m["heads"] and m["palo"] and m["figure"]: acc[sub]["right"] += 1; right_pred = p
            else:
                right_pred = None
                why = [k for k in ("heads", "palo", "figure") if not m[k]]
                errs.append({"id": s["id"], "kind": "wrong:" + ",".join(why), "truth": sub, "figure": T["figure"], "got": p["figure"], "n_heads": [m["n_heads"], len(T["heads"]), len(p["heads"])]})
        # every predicted figura of the tile: right / error / unknown / cut by the border
        inside = [p for p in preds if cx(p["box"]) - tb[0] >= -4 and cx(p["box"]) - tb[0] <= W + 4 and cy(p["box"]) - tb[1] >= -4 and cy(p["box"]) - tb[1] <= H + 4]
        units = sc["units"]; res = classify_crop(units, inside)
        for r in res["pred"]:
            p = inside[r["pi"]]; psub = p["sub"]; is_main = right_pred is not None and p["raw"] is right_pred["raw"]
            b = r["box"]; cut = b[0] - tb[0] < 3 or b[1] - tb[1] < 3 or b[2] - tb[0] > W - 3 or b[3] - tb[1] > H - 3
            if is_main: kind = "right"
            elif r["kind"] == "right": kind = "right"
            elif r["kind"] == "same-note": kind = "ignored"
            elif r["kind"] == "extra": kind = "unknown"
            else: kind = "error"
            if kind != "right" and cut: kind = "ignored"
            if kind == "unknown" and not cut:
                unk.append({"id": s["id"], "box": [round(v, 1) for v in b], "score": p["score"], "sub": psub})
            prec[psub][kind] += 1; prec["all"][kind] += 1
            if kind == "error": errs.append({"id": s["id"], "kind": "pred:" + r["kind"], "pred": psub, "figure": p["figure"], "box": [round(v, 1) for v in b]})
    return {"acc": acc, "part": part, "prec": prec, "errors": errs, "unknown": unk, "missing": missing}


def summarise_tiles(r: dict) -> dict:
    out = {}
    names = list(SUBS) + ["all"]
    tot = Counter()
    for sub in SUBS: tot.update(r["acc"][sub])
    for sub in names:
        a = tot if sub == "all" else r["acc"][sub]; pr = r["prec"][sub]
        n = a["n"]; right_pred = pr["right"]; den = pr["right"] + pr["error"]
        out[sub] = {"truth": n, "right": a["right"], "recall": a["right"] / n if n else None, "pred_right": right_pred, "pred_error": pr["error"], "pred_unknown": pr["unknown"], "pred_ignored": pr["ignored"],
                    "precision": right_pred / den if den else None,
                    "parts": {k: (r["part"][sub][k], r["part"][sub]["n"]) for k in ("heads", "palo", "figure", "gancho")}}
    return out


# ------------------------------------------------------------------------------------------------ crops


def measure_crops(pred_dir: Path, crops: list[str], thr: float) -> dict:
    t_rows, p_rows, missing, none = [], [], 0, []
    for cid in crops:
        sc = K.scene(cid)
        if sc is None: none.append(cid); continue
        f = pred_dir / f"{cid}.json"
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"figuras": []}
        preds = [prep_pred(p, sc["staffs"]) for p in d.get("figuras", []) if p.get("score", 1) >= thr]
        res = classify_crop(sc["units"], preds)
        for r in res["truth"]: r["crop"] = cid; t_rows.append(r)
        for r in res["pred"]: r["crop"] = cid; p_rows.append(r)
    return {"truth": t_rows, "pred": p_rows, "missing": missing, "no_scene": none}


def summarise_crops(r: dict) -> dict:
    out = {}
    for sub in list(SUBS) + ["all"]:
        ts = [x for x in r["truth"] if sub == "all" or x["sub"] == sub]; ps = [x for x in r["pred"] if sub == "all" or x["sub"] == sub]
        right = sum(x["kind"] == "right" for x in ts); pr = sum(x["kind"] == "right" for x in ps); sn = sum(x["kind"] == "same-note" for x in ps); ps = [x for x in ps if x["kind"] != "same-note"]
        out[sub] = {"truth": len(ts), "right": right, "recall": right / len(ts) if ts else None, "pred": len(ps), "pred_right": pr, "precision": pr / len(ps) if ps else None, "same_note_ignored": sn,
                    "truth_errors": dict(Counter(x["kind"] for x in ts if x["kind"] != "right")), "pred_errors": dict(Counter(x["kind"] for x in ps if x["kind"] != "right"))}
    return out


def fmt(v): return "  -  " if v is None else f"{v:.3f}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", required=True, type=Path); ap.add_argument("--mode", required=True, choices=("tiles", "crops")); ap.add_argument("--split", default="val", choices=("train", "val", "test"))
    ap.add_argument("--thr", type=float, default=0.05); ap.add_argument("--out", type=Path, default=None); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    pdfs = {x for x in a.only_pdfs.split(",") if x}
    crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    out = a.out or a.pred.parent / f"measure-{a.mode}-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    if a.mode == "tiles":
        r = measure_tiles(a.pred, a.split, a.thr, set(crops) if pdfs else None); S = summarise_tiles(r)
        print(f"tiles {a.split}: missing predictions {r['missing']}; thr {a.thr}")
        for k, v in S.items():
            if v["truth"] == 0 and k != "all": continue
            print(f"  {k:16s} truth {v['truth']:4d} right {v['right']:4d} recall {fmt(v['recall'])} | pred right {v['pred_right']:4d} err {v['pred_error']:3d} unk {v['pred_unknown']:3d} ign {v['pred_ignored']:2d} precision {fmt(v['precision'])} | parts {v['parts']}")
        (out / "metrics.json").write_text(json.dumps({"summary": S, "missing": r["missing"], "thr": a.thr}, indent=1))
        with open(out / "errors.jsonl", "w") as f:
            for e in r["errors"]: f.write(json.dumps(e) + "\n")
        with open(out / "unknown.jsonl", "w") as f:
            for e in r["unknown"]: f.write(json.dumps(e) + "\n")
    else:
        r = measure_crops(a.pred, crops, a.thr); S = summarise_crops(r)
        print(f"crops {a.split}: {len(crops)} crops, missing predictions {r['missing']}, no truth {len(r['no_scene'])}; thr {a.thr}")
        for k, v in S.items():
            if v["truth"] == 0 and v["pred"] == 0: continue
            print(f"  {k:16s} truth {v['truth']:4d} right {v['right']:4d} recall {fmt(v['recall'])} | pred {v['pred']:4d} right {v['pred_right']:4d} precision {fmt(v['precision'])} | truth errors {v['truth_errors']} pred errors {v['pred_errors']}")
        (out / "metrics.json").write_text(json.dumps({"summary": S, "missing": r["missing"], "thr": a.thr}, indent=1))
        with open(out / "errors.jsonl", "w") as f:
            for x in r["truth"]:
                if x["kind"] != "right": f.write(json.dumps({"what": "truth", **x}) + "\n")
            for x in r["pred"]:
                if x["kind"] != "right": f.write(json.dumps({"what": "pred", **x}) + "\n")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
