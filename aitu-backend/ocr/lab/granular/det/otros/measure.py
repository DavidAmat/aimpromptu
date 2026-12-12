"""The measure of the Trinos detector (``det/README.md`` section 12), on granular tiles and on whole crops of a split.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.otros.measure --pred DIR --mode tiles|crops [--split val] [--thr 0.5] [--out DIR] [--only-pdfs a,b]
    (``--split test`` refuses without ``--read-test-once``: only the orchestrator reads it)

``DIR`` holds one ``<id>.json`` per granular tile (the sample id) or per crop: ``{"trinos": [...], "dropped": [...]}`` as in section 12, in the pixels of that image. A missing file = an empty prediction.
The truth of a crop lists EVERY trino (``tr``, ``zz``, ``trzz`` of the ``.ann``): a prediction nothing explains is an error.

**right** = a truth trino and a prediction of the same ``kind`` at the same note (the note's column within 1 space of the truth's, the same pentagrama: the one of the note's head when the prediction has a head
box, else the prediction's own); a truth column the OCR did not find has only an estimated x (the matcher's): 4 spaces. On tiles also box IoU >= 0.5 against the box of the sign of the granular sample
(the letters, or the letters + the wavy line: either box of the prediction is accepted; no box on the ink = no test). Reported apart on the trinos found (right place): ``kind``, ``note`` (the head box within half
a space of a truth head), ``alteracion`` (the same kind or both none), ``zzend`` (the right end of ``wave`` is past the right edge of the last column the line covers and before the end of the next column).
Kinds of error of a truth trino: ``not-found``, ``kind`` (found at the note with another kind: expected -> got), ``box`` (tiles). Of a prediction: ``duplicate`` (a second one on a trino already right), ``related`` (on a truth
note but not right), ``extra`` (nothing explains it; an error). A prediction cut by the border of a tile is ignored. Precision = right / (right + errors)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from . import known as K
from ..figuras import measure as FM

SP = 24.0
GATE_EXACT, GATE_EST = 1.0 * SP, 4.0 * SP
KINDS = K.KINDS
cx, cy, iou, staff_of, fmt = FM.cx, FM.cy, FM.iou, FM.staff_of, FM.fmt


def prep_pred(p: dict, staffs: list, dx=0.0, dy=0.0) -> dict:
    """a prediction in crop pixels (the file is in tile pixels shifted by (dx, dy)) with its pentagrama (that of the note's head when it has a box)"""
    mv = lambda b: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy] if b else None
    note = p.get("note") or {}; hb = mv(note.get("box")); x = note.get("x"); x = x + dx if x is not None else (cx(hb) if hb else None)
    names = [s["name"] for s in staffs]; pent = p.get("pentagrama")
    if hb is not None:
        nm = staff_of(staffs, cx(hb), cy(hb)); pent = names.index(nm) if nm in names else pent
    elif pent is None:
        b = mv(p["box"]); nm = staff_of(staffs, cx(b), cy(b)); pent = names.index(nm) if nm in names else None
    return {"kind": p["kind"], "box": mv(p["box"]), "wave": mv(p.get("wave")), "head": hb, "x": x, "pent": pent, "score": float(p.get("score", 1.0)), "sign": (p.get("alteracion") or {}).get("kind"), "raw": p}


def gate(t) -> float: return GATE_EXACT if t["exact"] else GATE_EST


def at_note(t, p) -> bool:
    return p["x"] is not None and p["pent"] == t["pent"] and abs(p["x"] - t["x"]) <= gate(t)


def box_ok(t, p) -> bool:
    if t["box"] is None: return True
    bs = [p["box"]]
    if p["wave"]: bs.append([min(p["box"][0], p["wave"][0]), min(p["box"][1], p["wave"][1]), max(p["box"][2], p["wave"][2]), max(p["box"][3], p["wave"][3])])
    return any(iou(b, t["box"]) >= 0.5 for b in bs)


def parts(t, p) -> dict:
    """the parts reported apart of a found trino"""
    out = {"kind": p["kind"] == t["kind"], "sign": (p["sign"] == t["sign"])}
    hb = [h["box"] for h in t["heads"] if h["box"]]
    out["note"] = p["head"] is not None and any(abs(cx(p["head"]) - cx(b)) <= 0.5 * SP and abs(cy(p["head"]) - cy(b)) <= 0.5 * SP for b in hb) if hb else None
    if t["zzend_x"] is not None and t["zzend_x"][0] is not None:
        a, b = t["zzend_x"]; x1 = p["wave"][2] if p["wave"] else None
        out["zzend"] = x1 is not None and a - 0.3 * SP < x1 < (b if b is not None else a + 3 * SP) + 1.2 * SP
    else: out["zzend"] = None
    return out


def classify(truth: list, preds: list, tile: bool = False) -> dict:
    """truth trinos (``known.scene``) against prepared predictions -> {"truth": [row], "pred": [row]}"""
    cand = {}
    for ti, t in enumerate(truth):
        for pi, p in enumerate(preds):
            if at_note(t, p): cand[(ti, pi)] = True
    right_of, trows = {}, []
    for ti, t in enumerate(truth):
        best = None
        for pi, p in enumerate(preds):
            if (ti, pi) not in cand: continue
            ok_kind = p["kind"] == t["kind"]; ok_box = (not tile) or box_ok(t, p)
            key = (ok_kind and ok_box, ok_kind, p["score"])
            if best is None or key > best[0]: best = (key, pi)
        row = {"ti": ti, "key": t["key"], "kind_truth": t["kind"], "kind": "not-found", "detail": {}, "pred": None, "box": t["box"], "x": t["x"], "exact": t["exact"]}
        if best is not None:
            (ok, ok_kind, _), pi = best; p = preds[pi]; row["pred"] = pi; row.update(parts(t, p))
            if ok: row["kind"] = "right"; right_of[ti] = pi
            elif not ok_kind: row["kind"] = "kind"; row["detail"] = {"expected": t["kind"], "got": p["kind"]}
            else: row["kind"] = "box"; row["detail"] = {"iou": round(max(iou(p["box"], t["box"]), iou([min(p["box"][0], (p["wave"] or p["box"])[0]), min(p["box"][1], (p["wave"] or p["box"])[1]), max(p["box"][2], (p["wave"] or p["box"])[2]), max(p["box"][3], (p["wave"] or p["box"])[3])], t["box"])), 2)}
        trows.append(row)
    taken = set(right_of.values()); prows = []
    for pi, p in enumerate(preds):
        row = {"pi": pi, "kind": p["kind"], "score": p["score"], "box": p["box"], "wave": p["wave"], "detail": {}}
        if pi in taken: row["verdict"] = "right"
        else:
            tis = [ti for ti in range(len(truth)) if (ti, pi) in cand]
            if tis: row["verdict"] = "duplicate" if all(ti in right_of for ti in tis) else "related"; row["detail"] = {"truth": [truth[ti]["key"] for ti in tis]}
            else: row["verdict"] = "extra"
        prows.append(row)
    return {"truth": trows, "pred": prows}


def summarise(trows: list, prows: list) -> dict:
    out = {}
    for k in KINDS + ("all",):
        ts = [r for r in trows if k == "all" or r["kind_truth"] == k]; ps = [r for r in prows if k == "all" or r["kind"] == k]
        right = sum(r["kind"] == "right" for r in ts); pr = sum(r["verdict"] == "right" for r in ps); err = sum(r["verdict"] not in ("right", "ignored") for r in ps); fd = [r for r in ts if r["kind"] in ("right", "kind", "box")]
        def part(name): v = [r[name] for r in fd if r.get(name) is not None]; return (sum(v), len(v))
        out[k] = {"truth": len(ts), "right": right, "recall": right / len(ts) if ts else None, "pred": pr + err, "pred_right": pr, "pred_errors": err, "precision": pr / (pr + err) if pr + err else None,
                  "found": len(fd), "parts": {n: part(n) for n in ("note", "sign", "zzend")}, "truth_errors": dict(Counter(r["kind"] for r in ts if r["kind"] != "right")),
                  "pred_error_kinds": dict(Counter(r["verdict"] for r in ps if r["verdict"] not in ("right", "ignored")))}
    return out


# ------------------------------------------------------------------------------------------------ tiles
def tile_truth(sc: dict, tb) -> list:
    """the truth trinos that lie inside a tile (the centre of the box, or the column and the pentagrama when the sign has no box)"""
    out = []; W = tb[2] - tb[0]
    for t in sc["trinos"]:
        if t["box"] is not None:
            if tb[0] <= cx(t["box"]) < tb[2] and tb[1] <= cy(t["box"]) < tb[3]: out.append(t)
        else:
            st = sc["staffs"][t["pent"]] if t["pent"] is not None else None
            if st and tb[0] + 0.5 * SP <= t["x"] < tb[2] - 0.5 * SP and tb[1] <= st["lines"][2][1] <= tb[3]: out.append(t)
    return out


def measure_tiles(pred_dir: Path, split: str, thr: float, only_crops=None) -> dict:
    trows, prows, missing = [], [], 0
    for s in K.tile_samples(split):
        if only_crops and s["crop"] not in only_crops: continue
        sc = K.scene(s["crop"])
        if sc is None: continue
        tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]; f = pred_dir / f"{s['id']}.json"
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"trinos": []}
        preds = [prep_pred(p, sc["staffs"], tb[0], tb[1]) for p in d.get("trinos", []) if p.get("score", 1) >= thr]
        inside = [p for p in preds if tb[0] <= cx(p["box"]) < tb[2] and tb[1] <= cy(p["box"]) < tb[3]]
        truth = tile_truth(sc, tb); main = next((t for t in sc["trinos"] if t["sample"] == s["id"]), None)
        if main is not None and main not in truth: truth.append(main)
        res = classify(truth, inside, tile=True)
        for r in res["truth"]: r["id"] = s["id"]; r["main"] = truth[r["ti"]] is main; trows.append(r)
        for r in res["pred"]:
            b = r["box"]; cut = b[0] - tb[0] < 3 or b[1] - tb[1] < 3 or b[2] - tb[0] > W - 3 or b[3] - tb[1] > H - 3
            if r["verdict"] == "extra" and cut: r["verdict"] = "ignored"
            r["id"] = s["id"]; prows.append(r)
    return {"truth": trows, "pred": prows, "missing": missing}


# ------------------------------------------------------------------------------------------------ crops
def measure_crops(pred_dir: Path, crops: list, thr: float) -> dict:
    trows, prows, missing, none = [], [], 0, []
    for cid in crops:
        sc = K.scene(cid)
        if sc is None: none.append(cid); continue
        f = pred_dir / f"{cid}.json"
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"trinos": []}
        preds = [prep_pred(p, sc["staffs"]) for p in d.get("trinos", []) if p.get("score", 1) >= thr]
        res = classify(sc["trinos"], preds)
        for r in res["truth"]: r["id"] = cid; trows.append(r)
        for r in res["pred"]: r["id"] = cid; prows.append(r)
    return {"truth": trows, "pred": prows, "missing": missing, "no_scene": none}


def report(name: str, S: dict) -> None:
    for k, v in S.items():
        if v["truth"] or v["pred"]:
            print(f"  {k:9s} truth {v['truth']:3d} right {v['right']:3d} recall {fmt(v['recall'])} | pred {v['pred']:3d} right {v['pred_right']:3d} err {v['pred_errors']:3d} precision {fmt(v['precision'])} | found {v['found']} parts {v['parts']} | "
                  f"truth errors {v['truth_errors']} pred errors {v['pred_error_kinds']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", required=True, type=Path); ap.add_argument("--mode", required=True, choices=("tiles", "crops")); ap.add_argument("--split", default="val", choices=("train", "val", "test"))
    ap.add_argument("--thr", type=float, default=0.5); ap.add_argument("--out", type=Path, default=None); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true")
    ap.add_argument("--crops", default="", help="only these crops (comma separated or a file)")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    pdfs = {x for x in a.only_pdfs.split(",") if x}
    crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    if a.crops: crops = [c for c in (Path(a.crops).read_text() if Path(a.crops).is_file() else a.crops).replace("\n", ",").split(",") if c]
    out = a.out or a.pred.parent / f"measure-{a.mode}-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    r = measure_tiles(a.pred, a.split, a.thr, set(crops) if (pdfs or a.crops) else None) if a.mode == "tiles" else measure_crops(a.pred, crops, a.thr)
    S = summarise(r["truth"], r["pred"])
    print(f"{a.mode} {a.split}: {'tiles' if a.mode == 'tiles' else str(len(crops)) + ' crops'}, missing predictions {r['missing']}; thr {a.thr}"); report(a.mode, S)
    (out / "metrics.json").write_text(json.dumps({"summary": S, "missing": r["missing"], "thr": a.thr}, indent=1))
    with open(out / "errors.jsonl", "w") as f:
        for x in r["truth"]:
            if x["kind"] != "right": f.write(json.dumps({"what": "truth", **x}) + "\n")
        for x in r["pred"]:
            if x["verdict"] not in ("right", "ignored"): f.write(json.dumps({"what": "pred", **x}) + "\n")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
