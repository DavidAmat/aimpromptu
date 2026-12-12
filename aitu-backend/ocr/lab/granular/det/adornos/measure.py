"""The measure of the Notas de adorno detector (``det/README.md`` section 11), on granular tiles and on whole crops of a split.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.adornos.measure --pred DIR --mode tiles|crops [--split val] [--thr 0.5] [--out DIR] [--only-pdfs a,b]
    (``--split test`` refuses without ``--read-test-once``: only the orchestrator reads it)

``DIR`` holds one ``<id>.json`` per granular tile (the sample id) or per crop: ``{"adornos": [...]}`` as in section 11, in the pixels of that image (the staffs the measure uses are the crop's: the
pentagrama of a head is the nearest middle line of the OCR's, the place is the detector's).

**right** = the same kind (``figura`` | ``grupo``), the same members (each truth unit has a member with exactly its heads: one to one, same pentagrama and place, x within 0.5 space of the OCR head, 2 spaces
when the column was estimated) and the same ``figure`` of every member. Reported apart (on the adornos found): ``found`` (the heads alone), ``slash`` (``gr/``), the alteraciones (the same
(place, kind) multiset), and in tiles the ``palo`` of every member (x within 5 px, each end within 0.75 space) and the ``linea-gruesa`` (IoU of the union of the polys >= 0.6).
Kinds of error of a truth adorno: ``not-found``, ``heads-missing``, ``heads-extra``, ``heads-wrong``, ``kind`` (grupo <-> figura), ``members`` (the same heads in other members), ``figure`` (expected -> got).
A prediction that no truth adorno explains: on a head of a NORMAL unit (a figura suelta or a note of a grupo) ``normal-note`` (the worst error: the reader would lose that note); on an ``sm`` unit
``sm`` (neutral); a second one for an adorno already right ``duplicate``; one that shares heads with an adorno but is wrong ``related``; nothing explains it ``extra`` (the truth of a crop is complete: an error).
``in_time`` predictions are neutral. Precision = right / (right + every kind that is not neutral)."""
from __future__ import annotations
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ..figuras import measure as FM

SP = 24.0
SUBS = ("figuras", "grupos")
GATE_EXACT, GATE_EST = 0.5 * SP, 4.0 * SP   # a truth head the OCR did not find has only an estimated x (the column's): up to 4 spaces off
cx, cy, iou, staff_of, fmt = FM.cx, FM.cy, FM.iou, FM.staff_of, FM.fmt
KIND = {"#": "sostenido", "b": "bemol", "n": "becuadro", "x": "doble-sostenido", "bb": "doble-bemol"}


def prep_pred(p: dict, staffs: list, dx=0.0, dy=0.0) -> dict:
    """a predicted adorno with its heads placed: members [{"heads": [(staff, place, x, y)], "figure", "palo"}] in crop pixels (the pred is in tile pixels, shifted by (dx, dy))"""
    mv = lambda b: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy] if b else None
    ms = []
    for m in p["members"]:
        hs = []
        for h in m["heads"]:
            x, y = cx(h["box"]) + dx, cy(h["box"]) + dy; hs.append((staff_of(staffs, x, y), int(h["place"]), x, y))
        ms.append({"heads": hs, "figure": int(m["figure"]), "palo": mv(m.get("palo"))})
    ms.sort(key=lambda m: np.mean([h[2] for h in m["heads"]]))
    polys = [[[q[0] + dx, q[1] + dy] for q in pl["points"]] for pl in p.get("polys", [])]
    return {"kind": p["kind"], "members": ms, "flat": [h for m in ms for h in m["heads"]], "slash": p.get("slash"), "score": float(p.get("score", 1.0)), "box": mv(p["box"]),
            "alts": sorted((int(a["place"]), a["kind"]) for a in p.get("alteraciones", [])), "in_time": bool(p.get("in_time")), "polys": polys, "raw": p}


def head_gate(t) -> float: return GATE_EXACT if t["ocr"] is not None else GATE_EST


def match_heads(ph: list, th: list):
    """one-to-one pairs between predicted heads [(staff, place, x, y)] and truth heads (dicts): same staff and place, x within the gate; cheapest total |dx|"""
    cand = []
    for i, p in enumerate(ph):
        for j, t in enumerate(th):
            if p[0] == t["staff"] and p[1] == t["place"] and (t["x"] is None or abs(p[2] - t["x"]) <= head_gate(t)): cand.append((abs(p[2] - (t["x"] if t["x"] is not None else p[2])), i, j))
    cand.sort(); ui, uj, pairs = set(), set(), []
    for d, i, j in cand:
        if i in ui or j in uj: continue
        ui.add(i); uj.add(j); pairs.append((i, j))
    return pairs


def compare(a: dict, p: dict) -> dict:
    """a truth adorno against a prepared prediction: {"pairs", "full" (all the heads of both sides), "members_ok", "figures_ok", "kind_ok", "exact"}"""
    pr = match_heads(p["flat"], a["heads"]); full = len(pr) == len(a["heads"]) == len(p["flat"])
    used = set(); mem_ok = len(p["members"]) == len(a["units"]); fig_ok = True; nm = 0
    for u in a["units"]:
        uh = [h for h in u["heads"] if not h["again"]]; got = None
        for mi, m in enumerate(p["members"]):
            if mi in used: continue
            q = match_heads(m["heads"], uh)
            if len(q) == len(uh) == len(m["heads"]): got = mi; break
        if got is None: mem_ok = False; continue
        used.add(got); nm += 1
        if p["members"][got]["figure"] != u["figure"]: fig_ok = False
    mem_ok = mem_ok and nm == len(a["units"]) and len(p["members"]) == len(a["units"])
    kind_ok = p["kind"] == a["kind"]
    return {"pairs": pr, "n": len(pr), "full": full, "members_ok": mem_ok, "figures_ok": fig_ok, "kind_ok": kind_ok, "exact": full and mem_ok and fig_ok and kind_ok}


def alts_of(a: dict) -> list:
    return sorted((pl, KIND[sg]) for st, pl, sg in a["signs"])


def classify_crop(adornos: list, others: list, preds: list) -> dict:
    """truth adornos + the other units of the crop (kind figura / grupo / small) against predictions (``prep_pred``) -> {"truth": [row], "pred": [row]}"""
    cmp_ = {}
    for ti, a in enumerate(adornos):
        for pi, p in enumerate(preds):
            if p["in_time"]: continue   # small notes in time: found, never counted as an adorno
            c = compare(a, p)
            if c["n"]: cmp_[(ti, pi)] = c
    right_of, trows = {}, []
    for ti, a in enumerate(adornos):
        best = None
        for pi, p in enumerate(preds):
            c = cmp_.get((ti, pi))
            if not c: continue
            key = (c["exact"], c["full"], c["n"], p["score"])
            if best is None or key > best[0]: best = (key, pi, c)
        nT = len(a["heads"])
        if best is None: kind, det, pi, c = "not-found", {}, None, None
        else:
            _, pi, c = best; p = preds[pi]; nP = len(p["flat"])
            if c["exact"]: kind, det = "right", {}; right_of[ti] = pi
            elif c["full"]:
                if not c["kind_ok"]: kind, det = "kind", {"expected": a["kind"], "got": p["kind"]}
                elif not c["members_ok"]: kind, det = "members", {"expected": len(a["units"]), "got": len(p["members"])}
                else: kind, det = "figure", {"expected": [u["figure"] for u in a["units"]], "got": [m["figure"] for m in p["members"]]}
            elif c["n"] == nP: kind, det = "heads-missing", {"missing": nT - c["n"]}
            elif c["n"] == nT: kind, det = "heads-extra", {"extra": nP - c["n"]}
            else: kind, det = "heads-wrong", {"missing": nT - c["n"], "extra": nP - c["n"]}
        row = {"ti": ti, "key": a["key"], "sub": "grupos" if a["kind"] == "grupo" else "figuras", "kind": kind, "detail": det, "pred": pi, "box": a["box"], "x": a["x"], "figures": [u["figure"] for u in a["units"]], "exact_ocr": a["exact"]}
        if c is not None and c["full"]:   # found: reported apart
            p = preds[pi]; row["found"] = True; row["slash_ok"] = (bool(p["slash"]) == bool(a["slash"])); row["alts_ok"] = (p["alts"] == alts_of(a))
        trows.append(row)
    taken = set(right_of.values()); prows = []
    for pi, p in enumerate(preds):
        sub = "grupos" if p["kind"] == "grupo" else "figuras"
        if p["in_time"]: prows.append({"pi": pi, "sub": sub, "kind": "in-time", "detail": {}, "score": p["score"], "box": p["box"], "figures": [m["figure"] for m in p["members"]], "heads": [h[:2] for h in p["flat"]]}); continue
        if pi in taken: prows.append({"pi": pi, "sub": sub, "kind": "right", "score": p["score"], "box": p["box"], "figures": [m["figure"] for m in p["members"]]}); continue
        tis = [ti for ti in range(len(adornos)) if (ti, pi) in cmp_]
        kind, det = "extra", {}
        if tis:
            kind = "duplicate" if all(ti in right_of for ti in tis) else "related"; det = {"truth": [adornos[ti]["key"] for ti in tis]}
        else:
            ks = Counter();
            for u in others:
                if match_heads(p["flat"], u["heads"]): ks[u["kind"]] += 1
            if ks.get("figura") or ks.get("grupo"): kind = "normal-note"; det = {"units": dict(ks)}
            elif ks.get("small"): kind = "sm"
        if p["in_time"]: kind = "in-time"
        prows.append({"pi": pi, "sub": sub, "kind": kind, "detail": det, "score": p["score"], "box": p["box"], "figures": [m["figure"] for m in p["members"]], "heads": [h[:2] for h in p["flat"]]})
    return {"truth": trows, "pred": prows}


NEUTRAL = ("sm", "in-time")


# ------------------------------------------------------------------------------------------------ tiles
def palo_ok(pb, tb) -> bool:
    return abs(cx(pb) - cx(tb)) <= 5 and abs(pb[1] - tb[1]) <= 0.75 * SP and abs(pb[3] - tb[3]) <= 0.75 * SP


def poly_iou(a, b, shape) -> float:
    ma, mb = np.zeros(shape, np.uint8), np.zeros(shape, np.uint8)
    for pts in a: cv2.fillPoly(ma, [np.rint(np.array(pts)).astype(np.int32)], 1)
    for pts in b: cv2.fillPoly(mb, [np.rint(np.array(pts)).astype(np.int32)], 1)
    u = (ma | mb).sum(); return float((ma & mb).sum() / u) if u else 0.0


def measure_tiles(pred_dir: Path, split: str, thr: float, only_crops=None) -> dict:
    acc = defaultdict(Counter); errs = []; unk = []; prec = defaultdict(Counter); part = defaultdict(Counter); missing = 0
    for s in K.tile_samples(split):
        if only_crops and s["crop"] not in only_crops: continue
        sc = K.scene(s["crop"])
        if sc is None: continue
        tb = s["tile_box"]; W, H = tb[2] - tb[0], tb[3] - tb[1]; f = pred_dir / f"{s['id']}.json"
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"adornos": []}
        preds = [prep_pred(p, sc["staffs"], tb[0], tb[1]) for p in d.get("adornos", []) if p.get("score", 1) >= thr]
        sub = s["subgrupo"]; acc[sub]["n"] += 1; main = K.adorno_of_sample(sc, s)
        if main is None: acc[sub]["no_truth"] += 1; continue
        advs = K.adornos(sc); others = [u for u in sc["units"] if u["kind"] in ("figura", "grupo", "small")]
        inside = [p for p in preds if tb[0] - 4 <= cx(p["box"]) <= tb[2] + 4 and tb[1] - 4 <= cy(p["box"]) <= tb[3] + 4]
        res = classify_crop(advs, others, inside); mi = advs.index(main); tr = next(r for r in res["truth"] if r["ti"] == mi)
        if tr["kind"] == "right": acc[sub]["right"] += 1
        else: errs.append({"id": s["id"], "kind": tr["kind"], "truth": sub, "detail": tr["detail"]})
        if tr.get("found"):
            part[sub]["found"] += 1; part[sub]["slash"] += tr["slash_ok"]; part[sub]["alts"] += tr["alts_ok"]; p = inside[tr["pred"]]
            hs = [b for b in s["boxes"] if b["label"] == "cabeza" and b["main"]]; rb = [h["box"] for m in p["raw"]["members"] for h in m["heads"]]   # the prediction's head boxes (tile pixels)
            part[sub]["heads_box"] += all(any(abs(cx(b2) - (b["x0"] + b["x1"]) / 2) <= 0.5 * SP and abs(cy(b2) - (b["y0"] + b["y1"]) / 2) <= 0.5 * SP for b2 in rb) for b in hs)
            pa = [b for b in s["boxes"] if b["label"] == "palo" and b["main"]]; pp = [[v - o for v, o in zip(m["palo"], (tb[0], tb[1], tb[0], tb[1]))] for m in p["members"] if m.get("palo")]
            for b in pa:
                part[sub]["palo_n"] += 1; part[sub]["palo"] += any(palo_ok(q, [b["x0"], b["y0"], b["x1"], b["y1"]]) for q in pp)
            lg = [b for b in s["boxes"] if b["label"] == "linea-gruesa" and b["main"]]
            if lg:
                part[sub]["lg_n"] += 1; tp = [[[q[0], q[1]] for q in pl["points"]] for b in lg for pl in b.get("polys", [])]
                part[sub]["lg"] += poly_iou([[[q[0] - tb[0], q[1] - tb[1]] for q in pl] for pl in p["polys"]], tp, (H, W)) >= 0.6
        for r in res["pred"]:
            p = inside[r["pi"]]; b = r["box"]; cut = b[0] - tb[0] < 3 or b[1] - tb[1] < 3 or b[2] - tb[0] > W - 3 or b[3] - tb[1] > H - 3
            if r["kind"] == "right": kind = "right"
            elif r["kind"] in NEUTRAL: kind = "ignored"
            elif r["kind"] == "extra": kind = "error" if not cut else "ignored"
            else: kind = "error"
            if kind == "error" and cut and r["kind"] not in ("normal-note",): kind = "ignored"
            prec[r["sub"]][kind] += 1; prec["all"][kind] += 1
            if kind == "error": errs.append({"id": s["id"], "kind": "pred:" + r["kind"], "pred": r["sub"], "figures": r["figures"], "box": [round(v, 1) for v in b], "detail": r.get("detail")})
    return {"acc": acc, "part": part, "prec": prec, "errors": errs, "unknown": unk, "missing": missing}


def summarise_tiles(r: dict) -> dict:
    out = {}; tot = Counter()
    for sub in SUBS: tot.update(r["acc"][sub])
    for sub in list(SUBS) + ["all"]:
        a = tot if sub == "all" else r["acc"][sub]; pr = r["prec"][sub]; pt = r["part"]
        if sub == "all":
            pt = Counter();
            for s_ in SUBS: pt.update(r["part"][s_])
        else: pt = r["part"][sub]
        n = a["n"]; den = pr["right"] + pr["error"]
        out[sub] = {"truth": n, "right": a["right"], "recall": a["right"] / n if n else None, "pred_right": pr["right"], "pred_error": pr["error"], "pred_ignored": pr["ignored"],
                    "precision": pr["right"] / den if den else None,
                    "parts": {"found": (pt["found"], n), "heads_box": (pt["heads_box"], pt["found"]), "slash": (pt["slash"], pt["found"]), "alteraciones": (pt["alts"], pt["found"]), "palo": (pt["palo"], pt["palo_n"]), "linea-gruesa": (pt["lg"], pt["lg_n"])}}
    return out


# ------------------------------------------------------------------------------------------------ crops
def measure_crops(pred_dir: Path, crops: list[str], thr: float) -> dict:
    t_rows, p_rows, missing, none = [], [], 0, []
    for cid in crops:
        sc = K.scene(cid)
        if sc is None: none.append(cid); continue
        f = pred_dir / f"{cid}.json"
        if f.is_file(): d = json.loads(f.read_text())
        else: missing += 1; d = {"adornos": []}
        preds = [prep_pred(p, sc["staffs"]) for p in d.get("adornos", []) if p.get("score", 1) >= thr]
        res = classify_crop(K.adornos(sc), [u for u in sc["units"] if u["kind"] in ("figura", "grupo", "small")], preds)
        for r in res["truth"]: r["crop"] = cid; t_rows.append(r)
        for r in res["pred"]: r["crop"] = cid; p_rows.append(r)
    return {"truth": t_rows, "pred": p_rows, "missing": missing, "no_scene": none}


def summarise_crops(r: dict) -> dict:
    out = {}
    for sub in list(SUBS) + ["all"]:
        ts = [x for x in r["truth"] if sub == "all" or x["sub"] == sub]; ps = [x for x in r["pred"] if sub == "all" or x["sub"] == sub]
        neutral = Counter(x["kind"] for x in ps if x["kind"] in NEUTRAL); ps = [x for x in ps if x["kind"] not in NEUTRAL]
        right = sum(x["kind"] == "right" for x in ts); pr = sum(x["kind"] == "right" for x in ps); fd = [x for x in ts if x.get("found")]
        out[sub] = {"truth": len(ts), "right": right, "recall": right / len(ts) if ts else None, "found": len(fd), "slash_ok": sum(x["slash_ok"] for x in fd), "alts_ok": sum(x["alts_ok"] for x in fd),
                    "pred": len(ps), "pred_right": pr, "precision": pr / len(ps) if ps else None, "neutral": dict(neutral),
                    "truth_errors": dict(Counter(x["kind"] for x in ts if x["kind"] != "right")), "pred_errors": dict(Counter(x["kind"] for x in ps if x["kind"] != "right"))}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pred", required=True, type=Path); ap.add_argument("--mode", required=True, choices=("tiles", "crops")); ap.add_argument("--split", default="val", choices=("train", "val", "test"))
    ap.add_argument("--thr", type=float, default=0.05); ap.add_argument("--out", type=Path, default=None); ap.add_argument("--only-pdfs", default=""); ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--crops", default="", help="only these crops (comma separated or a file)")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once:
        print("refused: granular test is read once, by the orchestrator (--read-test-once)", file=sys.stderr); return 2
    pdfs = {x for x in a.only_pdfs.split(",") if x}
    crops = [c for c in K.crops_of(a.split) if not pdfs or c.split("__p0")[0] in pdfs]
    if a.crops: crops = [c for c in (Path(a.crops).read_text() if Path(a.crops).is_file() else a.crops).replace("\n", ",").split(",") if c]
    out = a.out or a.pred.parent / f"measure-{a.mode}-{a.split}"; out.mkdir(parents=True, exist_ok=True)
    if a.mode == "tiles":
        r = measure_tiles(a.pred, a.split, a.thr, set(crops) if pdfs else None); S = summarise_tiles(r)
        print(f"tiles {a.split}: missing predictions {r['missing']}; thr {a.thr}")
        for k, v in S.items():
            print(f"  {k:8s} truth {v['truth']:4d} right {v['right']:4d} recall {fmt(v['recall'])} | pred right {v['pred_right']:4d} err {v['pred_error']:3d} ign {v['pred_ignored']:2d} precision {fmt(v['precision'])} | parts {v['parts']}")
        (out / "metrics.json").write_text(json.dumps({"summary": S, "missing": r["missing"], "thr": a.thr}, indent=1))
        with open(out / "errors.jsonl", "w") as f:
            for e in r["errors"]: f.write(json.dumps(e) + "\n")
    else:
        r = measure_crops(a.pred, crops, a.thr); S = summarise_crops(r)
        print(f"crops {a.split}: {len(crops)} crops, missing predictions {r['missing']}, no truth {len(r['no_scene'])}; thr {a.thr}")
        for k, v in S.items():
            print(f"  {k:8s} truth {v['truth']:4d} right {v['right']:4d} recall {fmt(v['recall'])} found {v['found']} slash {v['slash_ok']} alts {v['alts_ok']} | pred {v['pred']:4d} right {v['pred_right']:4d} precision {fmt(v['precision'])} "
                  f"neutral {v['neutral']} | truth errors {v['truth_errors']} pred errors {v['pred_errors']}")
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
