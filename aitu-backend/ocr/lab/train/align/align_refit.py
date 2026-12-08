"""e02b: the e02 alignment with the place computed by `lab/ocrs/layer1_staff` (refit lines, ledger chain, foreign staves) instead of the segmenter's lines.

    cd aitu-backend && OMP_NUM_THREADS=4 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.train.align.align_refit \\
        --model /mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt --out /mnt/ssd2/aimpromptu/ocr/runs/phase3.1/e02b
Splits: only the `train` rows of `dataset/samples/splits-3.1.csv` with a truth are read (dev and val never get labels). D2 is run on CPU, its dets cached
in `<out>/dets/<crop>.json` (same format as the audit's cache). Accepted = the e02 rule (every truth head has exactly one detection with the same
(pentagrama, place), none is left over, column order kept), the places from `layer1_staff.Geometry.place` and the region filter with foreign staves.
Labels as e02 (`labels/<crop>.json`, `lab.train.heads.data.load_real` and `lab.train.dense.real_labels` read them), the lines in them are the refit ones.
Option `--snap`: a crop that fails only by places (every missing/extra pair on one pentagrama, at most one place apart) is accepted with the y of
the head put on the truth's place (the x stays the detection's) -> `labels-snap/`; those labels carry `"snapped": true` on the object.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import torch

from lab.ocrs import layer1_staff as L1
from lab.train.audit.heads_audit import crops_of
from lab.train.dense.dets import decode, infer, load_net
from lab.train.heads import data
from lab.train.heads.eval import CROPS, SAMPLES, _ys, layout

from .align import align, box_of, truth_heads

DEFAULT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/e02b")
OLD = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase4/e02/labels")


def raw_dets(cache, cid, img, net):
    f = cache / f"{cid}.json"
    if f.is_file():
        d = json.loads(f.read_text())
    else:
        d = decode(infer(net, data.to12(img), "cpu"), {"head": 0.2, "tip": 0.3, "obj": 0.3})
        d["heat"] = None
        f.write_text(json.dumps(d))
    return [(p["c"][0] * 0.5, p["c"][1] * 0.5, p["score"], ("head_filled", "head_hollow", "head_whole").index(p["cls"]) + 3 * p["small"]) for p in d["heads"]]


def y_of_place(geo, si, x, place, y_hint):
    """y (px) of `place` on pentagrama `si` at x, from the refit lines inside the staff and the ledger chain outside it; None when it cannot be told."""
    ln = L1.ys_of(geo.own[si], x)
    sp = (ln[4] - ln[0]) / 4.0
    if 0 <= place <= 8:
        k = (8 - place) / 2.0
        i = int(min(int(k), 3))
        return ln[i] + (ln[i + 1] - ln[i]) * (k - i)
    below = place < 0
    n = (-place if below else place - 8) / 2.0  # ledger lines (and half) away from the staff's outer line
    led = geo.chain(si, x, (ln[4] if below else ln[0]) + (1 if below else -1) * (n + 1.0) * sp)
    if led is None:
        return None
    ys = led.ys
    i = int(np.floor(n))
    if i + 1 >= len(ys) and n > i:
        return None
    if n == i:
        return ys[i] if i < len(ys) else None
    return 0.5 * (ys[i] + ys[i + 1])


def label_of(cid, img, names, geo, truth, dets, pairs, raw, own_lines, x_range, snap=None):
    objs = []
    for i, j in pairs:
        t, d = truth[i], dets[j]
        ln = _ys(own_lines[t["staff"]], d[5])
        sp = (ln[4] - ln[0]) / 4
        w, h = box_of(t["kind"], t["small"], sp)
        cx, cy, snapped = d[5], d[6], False
        if snap == "lattice" and (t["staff"], t["place"]) == (d[0], d[1]):  # every head to the place's own y when the ink supports it (<= 0.5 place away)
            y = y_of_place(geo, t["staff"], d[5], t["place"], d[6])
            if y is not None and abs(y - d[6]) <= 0.25 * sp:
                cy, snapped = y, True
        elif snap is not None and (t["staff"], t["place"]) != (d[0], d[1]):
            y = y_of_place(geo, t["staff"], d[5], t["place"], d[6])
            if y is None or abs(y - d[6]) > 0.75 * sp:
                return None
            cy, snapped = y, True
        o = {"cls": ("head_filled", "head_hollow", "head_whole")[t["kind"]], "box": [round(cx - w / 2, 2), round(cy - h / 2, 2), round(cx + w / 2, 2), round(cy + h / 2, 2)],
             "c": [round(cx, 2), round(cy, 2)], "small": t["small"], "in_truth": True, "box_estimated": True,
             "ann": {"line": t["line"], "part": t["part"], "unit": t["unit"], "head": t["head"]}, "score": round(d[4], 3)}
        if snapped:
            o["snapped"] = True
        objs.append(o)
    kept = [(d[5], d[6]) for d in dets]
    outside = [[round(d[0] / data.SCALE, 2), round(d[1] / data.SCALE, 2), d[3]] for d in raw
               if not any(abs(d[0] / data.SCALE - kx) < 0.6 and abs(d[1] / data.SCALE - ky) < 0.6 for kx, ky in kept)]
    return {"id": cid, "real": True, "outside_dets": outside, "px_per_space": 24.0, "size": [img.shape[1], img.shape[0]],
            "source": "e02b alignment of D2 to the truth, places from layer1_staff", "staves": [{"name": names[k], "lines_left": s["yl"], "lines_right": s["yr"], "x0": s["x0"], "x1": s["x1"]} for k, s in enumerate(own_lines)],
            "x_range": list(x_range), "objects": objs}


def place_only(missing, extra, truth, dets):
    """Every missing/extra pair is on one pentagrama, at most one place apart (the e02 `place` reason, one-to-one)."""
    if not missing or len(missing) != len(extra):
        return False
    ex = list(extra)
    for i in missing:
        c = [j for j in ex if dets[j][0] == truth[i]["staff"] and abs(dets[j][1] - truth[i]["place"]) <= 1]
        if not c:
            return False
        ex.remove(c[0])
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", default=str(DEFAULT))
    ap.add_argument("--thr", type=float, default=0.4)
    ap.add_argument("--snap", action="store_true", help="also write labels-snap/: place-only failures accepted with y on the truth's place")
    ap.add_argument("--lattice", action="store_true", help="labels-lattice/: like --snap, and every head's y is put on its place's own y (within 0.5 place)")
    ap.add_argument("--threads", type=int, default=5)
    ap.add_argument("--split", default="train", choices=["train"])
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    net = load_net(a.model, "cpu")
    out = Path(a.out)
    (out / "dets").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(exist_ok=True)
    if a.snap:
        (out / "labels-snap").mkdir(exist_ok=True)
    if a.lattice:
        (out / "labels-lattice").mkdir(exist_ok=True)
    res = {}
    old = {p.stem for p in OLD.glob("*.json")}
    for k, r in enumerate(crops_of(a.split)):
        cid = r["id"]
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        truth, names = truth_heads((SAMPLES / "ann" / f"{cid}.ann").read_text())
        own, foreign, xr = layout(r, img.shape, len(names))
        if len(own) != len(names):
            res[cid] = {"status": "fail", "reason": "staves", "old": cid in old}
            continue
        raw = raw_dets(out / "dets", cid, img, net)
        geo = L1.build(img, own, foreign, xr, foreign_ink=True)
        dets = L1.net_heads([d for d in raw if d[2] >= a.thr], geo)
        raw_t = [d for d in raw if d[2] >= a.thr]
        status, why, pairs, missing, extra = align(truth, dets)
        ledger_only = all(truth[i]["place"] < 0 or truth[i]["place"] > 8 for i in missing) and all(dets[j][1] < 0 or dets[j][1] > 8 for j in extra)
        res[cid] = {"status": status, "reason": why, "truth": len(truth), "missing": len(missing), "extra": len(extra), "old": cid in old, "ledger_only": bool(ledger_only and (missing or extra)),
                    "n_missing_below_thr": 0}
        if status == "fail" and why in ("missing", "both"):
            # a missing head with a detection of score 0.2..thr near the truth place would be "low score"
            res[cid]["lowscore"] = len(missing)
        if status == "ok":
            lab = label_of(cid, img, names, geo, truth, dets, pairs, raw_t, geo.own, xr)
            (out / "labels" / f"{cid}.json").write_text(json.dumps(lab))
        if (a.snap or a.lattice) and (status == "ok" or (status == "fail" and why == "place" and place_only(missing, extra, truth, dets))):
            pr = list(pairs)
            if status != "ok":  # a place-only failure: the pairs by column order within a pentagrama
                for st in {truth[i]["staff"] for i in missing}:
                    mi = sorted((i for i in missing if truth[i]["staff"] == st), key=lambda i: truth[i]["col"])
                    ej = sorted((j for j in extra if dets[j][0] == st), key=lambda j: dets[j][5])
                    pr += list(zip(mi, ej))
            for flag, mode, folder in ((a.snap, True, "labels-snap"), (a.lattice, "lattice", "labels-lattice")):
                if not flag:
                    continue
                lab = label_of(cid, img, names, geo, truth, dets, pr, raw_t, geo.own, xr, snap=mode)
                if lab is not None:
                    (out / folder / f"{cid}.json").write_text(json.dumps(lab))
                    if status != "ok":
                        res[cid]["snap"] = True
        if k % 100 == 0:
            print(k, cid, status, why, flush=True)
    n = len(res)
    ok = [c for c, v in res.items() if v["status"] == "ok"]
    why = Counter((v["reason"] + ("-ledger" if v.get("ledger_only") else "")) for v in res.values() if v["status"] == "fail")
    summary = {"split": a.split, "thr": a.thr, "crops": n, "accepted": len(ok), "share": round(len(ok) / max(n, 1), 4), "fail_reasons": dict(why),
               "accepted_old_e02_too": sum(1 for c in ok if res[c]["old"]), "accepted_new_only": sum(1 for c in ok if not res[c]["old"]),
               "old_accepted_among_these": sum(1 for v in res.values() if v["old"]), "old_accepted_now_failing": [c for c, v in res.items() if v["old"] and v["status"] != "ok"],
               "heads_in_accepted": sum(res[c]["truth"] for c in ok), "snap_extra": sum(1 for v in res.values() if v.get("snap"))}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    (out / "per-crop.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "old_accepted_now_failing"}, indent=1))
    print("old accepted now failing:", len(summary["old_accepted_now_failing"]))


if __name__ == "__main__":
    main()
