"""e05b: real labels of stem tips (counts) and digits (tuplet / fingering) on the accepted train crops of e02.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.train.dense.real_labels \\
        --model /mnt/ssd2/aimpromptu/ocr/models/e05/D1/last.pt --out /mnt/ssd2/aimpromptu/ocr/runs/phase4/e05b/labels

For each accepted crop (e02 labels: heads at pixels, tied to the truth's units) D1 is run on the crop. A truth unit with a stem
(figure >= 2, `stem` side up/dn) takes the D1 tip whose x is within TOL_X of the stem x (right edge of the heads for `up`, left edge for `dn`)
and that lies on the stem side of the heads; the label is the unit's (left, right) from the resolved truth for a unit of a grupo, and
(0, 0, flags of the figure) for a unit outside a grupo. A unit is refused when no tip fits, when two tips fit (second within AMB_DX of
the first), or when two units with different labels want the same tip. A digit detection (either class) inside the x span of the heads of a
unit with a `t` tag (+-1.5 spaces) and at least 2 spaces vertically from every head of the tagged units and centred on them (|x - mid| <= 0.15 span + 0.75 space) is "tuplet"; every other digit is
"fingering"; one in the span at 1.2 spaces or more that fails either test is refused. Only train crops are read.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import torch

from aitu_ocr.annotation import parse, resolve
from aitu_ocr.annotation.places import placed_heads

from ..heads import data as hd
from ..heads.eval import CROPS, SAMPLES
from .dets import decode, infer, load_net

SP = 24.0
TOL_X = 13.0
AMB_DX = 5.0
HEAD_HALF = 13.0  # half head width at 24 px/space (stem x offset from the head centre)
EXPECT_FLAG = {8: 1, 16: 2, 32: 3, 64: 4}


def units_of(text, labels):
    """unit key -> (Unit, [head centres]) from the resolved truth and the e02 label objects."""
    ann = parse(text)
    ann = ann[0] if isinstance(ann, tuple) else ann
    ann = resolve(ann)
    by = {}
    for ph in placed_heads(ann):
        by[(ph.line, ph.staff, ph.unit_index)] = ph.unit
    out = {}
    for o in labels["objects"]:
        a = o["ann"]
        k = (a["line"], a["part"], a["unit"])
        if k in by:
            out.setdefault(k, (by[k], []))[1].append(tuple(o["c"]))
    return out


def label_crop(units, d, thr_tip=0.3, thr_dig=0.3):
    tips = [t for t in d["stems"] if t["score"] >= thr_tip]
    claims = defaultdict(list)  # tip idx -> [(unit key, label)]
    refused = []
    for k, (u, pts) in units.items():
        if u.figure < 2 or u.stem not in ("up", "dn"):
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        sx = max(xs) + HEAD_HALF if u.stem == "up" else min(xs) - HEAD_HALF
        cand = []
        for j, t in enumerate(tips):
            tx, ty = t["tip"]
            beyond = (min(ys) - ty if u.stem == "up" else ty - max(ys))
            if abs(tx - sx) <= TOL_X and beyond >= 0.8 * SP:
                cand.append((abs(tx - sx), j))
        cand.sort()
        if not cand:
            refused.append({"unit": list(k), "why": "no_tip"})
            continue
        if len(cand) > 1 and cand[1][0] - cand[0][0] <= AMB_DX and abs(tips[cand[0][1]]["tip"][1] - tips[cand[1][1]]["tip"][1]) < 2 * SP:
            refused.append({"unit": list(k), "why": "ambiguous"})
            continue
        if u.grupo is not None and u.counts:
            lab = (int(u.counts[0]), int(u.counts[1]), 0)
        elif u.grupo is None:
            lab = (0, 0, EXPECT_FLAG.get(u.figure, 0))
        else:
            refused.append({"unit": list(k), "why": "no_counts"})
            continue
        claims[cand[0][1]].append((k, lab))
    out_tips = []
    for j, cl in claims.items():
        if len({lab for _, lab in cl}) > 1:
            refused += [{"unit": list(k), "why": "shared_tip_conflict"} for k, _ in cl]
            continue
        t = tips[j]
        out_tips.append({"c": t["tip"], "left": cl[0][1][0], "right": cl[0][1][1], "flag": cl[0][1][2], "units": [list(k) for k, _ in cl],
                         "grupo": any(units[k][0].grupo is not None for k, _ in cl), "d1": [t["left"], t["right"], t["flag"]]})
    # digits
    tagged = defaultdict(list)
    for k, (u, pts) in units.items():
        if u.number:
            tagged[u.number[0]] += pts
    digs, ref_d = [], 0
    for a in d["digits"]:
        if a["score"] < thr_dig:
            continue
        x, y = a["c"]
        cls, near = "fingering", False
        for tid, pts in tagged.items():
            xs = [p[0] for p in pts]
            if min(xs) - 1.5 * SP <= x <= max(xs) + 1.5 * SP:
                dy = min(abs(y - p[1]) for p in pts)
                mid = (min(xs) + max(xs)) / 2
                centred = abs(x - mid) <= 0.15 * (max(xs) - min(xs)) + 0.75 * SP
                if dy >= 2 * SP and centred:
                    cls = "tuplet_num"
                elif dy >= 1.2 * SP:
                    cls = None
        if cls is None:
            ref_d += 1
            continue
        digs.append({"c": [x, y], "cls": cls, "d1": a["cls"], "score": a["score"]})
    return out_tips, refused, digs, ref_d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--e02", default="/mnt/ssd2/aimpromptu/ocr/runs/phase4/e02/labels")
    ap.add_argument("--threads", type=int, default=5)
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    net = load_net(a.model, "cpu")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    S = Counter()
    why = Counter()
    for f in sorted(Path(a.e02).glob("*.json")):
        lab = json.loads(f.read_text())
        cid = lab["id"]
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        d = decode(infer(net, hd.to12(img), "cpu"), {"head": 0.2, "tip": 0.3, "obj": 0.3})
        units = units_of((SAMPLES / "ann" / f"{cid}.ann").read_text(), lab)
        tips, refused, digs, ref_d = label_crop(units, d)
        n_stem_units = sum(u.figure >= 2 and u.stem in ("up", "dn") for u, _ in units.values())
        S["crops"] += 1
        S["stem_units"] += n_stem_units
        S["tips_labelled"] += len(tips)
        S["tips_grupo"] += sum(t["grupo"] for t in tips)
        S["units_refused"] += len(refused)
        S["digits_tuplet"] += sum(x["cls"] == "tuplet_num" for x in digs)
        S["digits_fingering"] += sum(x["cls"] == "fingering" for x in digs)
        S["digits_refused"] += ref_d
        S["tips_d1_wrong"] += sum((t["left"], t["right"]) != tuple(t["d1"][:2]) for t in tips)
        why.update(r["why"] for r in refused)
        (out / f"{cid}.json").write_text(json.dumps({"id": cid, "tips": tips, "digits": digs, "refused": refused, "digits_refused": ref_d}))
    S["refused_reasons"] = dict(why)
    (out.parent / "labels-summary.json").write_text(json.dumps(S, indent=1))
    print(json.dumps(S, indent=1))


if __name__ == "__main__":
    main()
