"""e02: align the detections of a head net to the truth of REAL crops; accepted crops give pixel labels of heads.

    PYTHONPATH=ocr .venv/bin/python -m lab.train.align.align --dets DIR --split train [--labels OUT] --out SUMMARY_DIR [--thr 0.4]
Accepted = every truth head (the `=` ones are not new heads) has exactly one detection with the same (pentagrama, place) inside the filtered
region (own pentagramas + ledger range, stopping halfway to any other pentagrama of the page), no detection is left over, and the detections
are in the truth's column order. Labels only for `--split train` (val is counted, never labelled). Class and size come from the TRUTH; the
centre from the detection; the box is estimated from the staff space (the net gives centres only).
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import placed_heads
from lab.train.heads import data
from lab.train.heads.dets import crops_of
from lab.train.heads.eval import CROPS, SAMPLES, Tally, _ys, layout, net_heads

ORDER_TOL = 12.0  # px at 24 px/space between the mean x of consecutive columns that may be out of order


def truth_heads(text: str):
    ann = parse(text)
    ann = ann[0] if isinstance(ann, tuple) else ann
    names = [s.name for s in ann.staves]
    small = {s.name: s.small for s in ann.staves}
    out = []
    for ph in placed_heads(ann):
        if ph.head.again or ph.place is None or ph.staff not in names:
            continue
        u = ph.unit
        kind = 2 if u.figure == 1 else 1 if u.figure == 2 else 0
        out.append({"col": ph.column, "staff": names.index(ph.staff), "place": ph.place, "small": bool(u.size or small[ph.staff]), "kind": kind,
                    "line": ph.line, "part": ph.staff, "unit": ph.unit_index, "head": next(i for i, h in enumerate(u.heads) if h is ph.head)})
    return out, names


def align(truth, dets):
    """-> (status, reason, pairs[(truth idx, det idx)], missing[truth idx], extra[det idx])."""
    tk, dk = defaultdict(list), defaultdict(list)
    for i, t in enumerate(truth):
        tk[(t["staff"], t["place"])].append(i)
    for j, d in enumerate(dets):
        dk[(d[0], d[1])].append(j)
    pairs, missing, extra = [], [], []
    for key in set(tk) | set(dk):
        a = sorted(tk.get(key, []), key=lambda i: truth[i]["col"])
        b = sorted(dk.get(key, []), key=lambda j: dets[j][5])
        m = min(len(a), len(b))
        pairs += list(zip(a[:m], b[:m]))
        missing += a[m:]
        extra += b[m:]
    if missing or extra:
        # a place error: every missing/extra pair sits on the same pentagrama one step apart
        why = "missing" if missing and not extra else "extra" if extra and not missing else "both"
        if missing and extra and len(missing) == len(extra):
            ex = list(extra)
            ok = True
            for i in missing:
                c = [j for j in ex if dets[j][0] == truth[i]["staff"] and abs(dets[j][1] - truth[i]["place"]) <= 1]
                if not c:
                    ok = False
                    break
                ex.remove(c[0])
            if ok:
                why = "place"
        return "fail", why, pairs, missing, extra
    # order: mean x per truth column must not go backwards
    cols = defaultdict(list)
    for i, j in pairs:
        cols[truth[i]["col"]].append(dets[j][5])
    mx = [np.mean(cols[c]) for c in sorted(cols)]
    if any(b < a - ORDER_TOL for a, b in zip(mx, mx[1:])):
        return "fail", "order", pairs, missing, extra
    return "ok", "", pairs, missing, extra


def box_of(kind, small, sp):
    w = (1.5 if kind == 2 else 1.25) * sp * (0.75 if small else 1.0)
    h = 1.0 * sp * (0.75 if small else 1.0)
    return w, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dets", required=True)
    ap.add_argument("--split", required=True, choices=["train", "val"])
    ap.add_argument("--labels", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--thr", type=float, default=0.4)
    a = ap.parse_args()
    if a.labels and a.split != "train":
        raise SystemExit("labels only from train")
    sec = defaultdict(list)
    for l in open(SAMPLES / "samples.jsonl"):
        s = json.loads(l)
        if s.get("status", "accepted") == "accepted":
            sec[s["crop"]].append(s["section"])
    res, tally, flt_tally = {}, Tally(), Tally()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.labels:
        Path(a.labels).mkdir(parents=True, exist_ok=True)
    for r in crops_of(a.split):
        cid = r["id"]
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        truth, names = truth_heads((SAMPLES / "ann" / f"{cid}.ann").read_text())
        own, foreign, xr = layout(r, img.shape, len(names))
        raw = json.loads((Path(a.dets) / a.split / f"{cid}.json").read_text())
        raw = [d for d in raw if d[2] >= a.thr]
        dets = net_heads(raw, own, xr, foreign=foreign) if len(own) == len(names) else None
        if dets is None:
            res[cid] = {"status": "fail", "reason": "staves", "sections": sec[cid]}
            continue
        flt_tally.add([(t["staff"], t["place"], t["small"], t["kind"]) for t in truth], [h[:4] for h in dets])
        status, why, pairs, missing, extra = align(truth, dets)
        res[cid] = {"status": status, "reason": why, "truth": len(truth), "missing": len(missing), "extra": len(extra), "sections": sec[cid],
                    "kind_wrong": sum(truth[i]["kind"] != dets[j][3] for i, j in pairs), "small_wrong": sum(truth[i]["small"] != dets[j][2] for i, j in pairs),
                    "normal_truth_net_small": sum((not truth[i]["small"]) and dets[j][2] for i, j in pairs)}
        if status == "ok" and a.labels:
            objs = []
            for i, j in pairs:
                t, d = truth[i], dets[j]
                ln = _ys(own[t["staff"]], d[5])
                sp = (ln[4] - ln[0]) / 4
                w, h = box_of(t["kind"], t["small"], sp)
                objs.append({"cls": ("head_filled", "head_hollow", "head_whole")[t["kind"]], "box": [round(d[5] - w / 2, 2), round(d[6] - h / 2, 2), round(d[5] + w / 2, 2), round(d[6] + h / 2, 2)],
                             "c": [round(d[5], 2), round(d[6], 2)], "small": t["small"], "in_truth": True, "box_estimated": True,
                             "ann": {"line": t["line"], "part": t["part"], "unit": t["unit"], "head": t["head"]}, "score": round(d[4], 3)})
            kept = [(d[5], d[6]) for d in dets]
            outside = [[round(d[0] / data.SCALE, 2), round(d[1] / data.SCALE, 2), d[3]] for d in raw
                       if not any(abs(d[0] / data.SCALE - kx) < 0.6 and abs(d[1] / data.SCALE - ky) < 0.6 for kx, ky in kept)]
            lab = {"id": cid, "real": True, "outside_dets": outside, "px_per_space": 24.0, "size": [img.shape[1], img.shape[0]], "source": "e02 alignment of the e01 net A to the truth",
                   "staves": [{"name": names[k], "lines_left": s["yl"], "lines_right": s["yr"], "x0": s["x0"], "x1": s["x1"]} for k, s in enumerate(own)],
                   "x_range": list(xr), "objects": objs}
            (Path(a.labels) / f"{cid}.json").write_text(json.dumps(lab))
    n = len(res)
    ok = [c for c, v in res.items() if v["status"] == "ok"]
    why = Counter(v["reason"] for v in res.values() if v["status"] == "fail")
    by_sec = {}
    for s in sorted({s for v in res.values() for s in v["sections"]}):
        cs = [c for c, v in res.items() if s in v["sections"]]
        by_sec[s] = {"crops": len(cs), "accepted": sum(res[c]["status"] == "ok" for c in cs), "share": round(sum(res[c]["status"] == "ok" for c in cs) / len(cs), 3)}
    sm = sum(v.get("small_wrong", 0) for c, v in res.items() if c in ok)
    summary = {"split": a.split, "thr": a.thr, "crops": n, "accepted": len(ok), "share": round(len(ok) / n, 4), "fail_reasons": dict(why),
               "heads_in_accepted": sum(res[c]["truth"] for c in ok), "kind_wrong_in_accepted": sum(res[c]["kind_wrong"] for c in ok),
               "small_wrong_in_accepted": sm, "normal_truth_net_small_in_accepted": sum(res[c]["normal_truth_net_small"] for c in ok),
               "by_section": by_sec, "filtered_table": flt_tally.row()}
    (out / f"summary-{a.split}.json").write_text(json.dumps(summary, indent=1))
    (out / f"per-crop-{a.split}.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
