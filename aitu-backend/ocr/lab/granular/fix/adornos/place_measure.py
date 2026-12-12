"""Calibration measure of the small-head place step (``place.py``): the base scenes of gval / gtrain against the perfect scenes (the truth with real boxes).

    cd aitu-backend/ocr && OMP_NUM_THREADS=3 PYTHONPATH=. taskset -c 20-21 ../.venv/bin/python -m lab.granular.fix.adornos.place_measure --sets gval,gtrain [--methods dt,tmpl,blob] [--list] [--out f.json]

A small head of a base línea scene (``small: true``) is matched to a truth head (the perfect scenes of the crops of the línea, shifted into línea pixels; centre within 14 px, same pentagrama); the truth heads are
the same heads of every crop that holds them (the nearest copy counts). Per method: the matched small heads, the places right before / after, changed right -> wrong and wrong -> right (with the head lists),
how many small heads the step moves (place or box) and by how much, and the mean |dy| of the head's centre to the truth's centre before / after. Normal heads: the step must not touch them (checked: counted).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from ...base4 import SCENE_SPLIT, scenes_dir
from ...scene import crop as C
from . import place as PL

PERFECT = Path("/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect")
MATCH_PX = 14.0


def _c(b):
    return 0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])


def truth_by_linea(set_name: str) -> dict:
    """{línea: [{"cx", "cy", "pent", "place", "small"}]} the truth heads of the crops of the set in línea pixels (a head seen in two crops is listed twice)"""
    root = scenes_dir(set_name)
    idx = json.loads((root / f"index-{SCENE_SPLIT[set_name]}.json").read_text())
    out: dict = defaultdict(list)
    for c, v in idx["crops"].items():
        t = json.loads((PERFECT / f"{c}.scene.json").read_text())
        sx, sy = v["shift"]
        for h in t["heads"]:
            cx, cy = _c(h["box"])
            out[v["linea"]].append({"cx": cx + sx, "cy": cy + sy, "pent": h["pentagrama"], "place": h["place"], "small": bool(h.get("small")), "crop": c})
    return out


def match(scene: dict, truths: list, only_small: bool = True) -> dict:
    """{head id: truth head} for the heads of the scene (small ones only when ``only_small``)"""
    out = {}
    for h in scene["heads"]:
        if only_small and not h.get("small"):
            continue
        cx, cy = _c(h["box"])
        best, bd = None, MATCH_PX
        for t in truths:
            if t["pent"] != h["pentagrama"]:
                continue
            d = float(np.hypot(t["cx"] - cx, t["cy"] - cy))
            if d <= bd:
                best, bd = t, d
        if best is not None:
            out[h["id"]] = best
    return out


def evaluate(set_name: str, methods: list[str], limit: int | None = None, quiet: bool = False) -> dict:
    root = scenes_dir(set_name)
    split = SCENE_SPLIT[set_name]
    idx = json.loads((root / f"index-{split}.json").read_text())
    truth = truth_by_linea(set_name)
    res = {m: {"n": 0, "before_right": 0, "after_right": 0, "r2w": [], "w2r": [], "moved": 0, "box_moved": 0, "shifts": [], "dy_before": [], "dy_after": [], "normal_touched": 0, "still_wrong": []} for m in methods}
    for k, name in enumerate(idx["lineas"][:limit]):
        sp = C.linea_path(split, name, root)
        sc = json.loads(sp.read_text())
        if not any(h.get("small") for h in sc["heads"]):
            continue
        img = cv2.imread(str(sp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        mt = match(sc, truth.get(name, []))
        before = {h["id"]: h for h in sc["heads"]}
        for m in methods:
            new, info = PL.apply(sc, img, method=m)
            after = {h["id"]: h for h in new["heads"]}
            R = res[m]
            for hid, t in mt.items():
                b, a = before[hid], after[hid]
                R["n"] += 1
                rb, ra = b["place"] == t["place"], a["place"] == t["place"]
                R["before_right"] += rb
                R["after_right"] += ra
                tag = f"{name}:{hid} {b['place']}->{a['place']} (truth {t['place']})"
                if rb and not ra:
                    R["r2w"].append(tag)
                if ra and not rb:
                    R["w2r"].append(tag)
                if not ra:
                    R["still_wrong"].append(tag)
                if b["place"] != a["place"]:
                    R["moved"] += 1
                if b["box"] != a["box"]:
                    R["box_moved"] += 1
                    R["shifts"].append(float(np.hypot(*(np.array(_c(a["box"])) - np.array(_c(b["box"]))))))
                R["dy_before"].append(abs(_c(b["box"])[1] - t["cy"]))
                R["dy_after"].append(abs(_c(a["box"])[1] - t["cy"]))
            for h in sc["heads"]:
                if not h.get("small") and after[h["id"]] != h:
                    R["normal_touched"] += 1
        if not quiet and k % 50 == 0:
            print(f"  {set_name} {k}/{len(idx['lineas'])}", file=sys.stderr, flush=True)
    return res


def summarise(res: dict, lists: bool) -> str:
    L = []
    for m, R in res.items():
        dyb, dya = np.array(R["dy_before"] or [0.0]), np.array(R["dy_after"] or [0.0])
        L.append(f"{m}: matched small heads {R['n']}; place right before {R['before_right']} after {R['after_right']}; right->wrong {len(R['r2w'])}, wrong->right {len(R['w2r'])}; place moved {R['moved']}, box moved {R['box_moved']} "
                 f"(median shift {np.median(R['shifts']) if R['shifts'] else 0:.1f} px, max {max(R['shifts']) if R['shifts'] else 0:.1f}); mean |dy| to truth centre {dyb.mean():.2f} -> {dya.mean():.2f} px; normal heads touched {R['normal_touched']}")
        if lists:
            L.append("  right->wrong: " + "; ".join(R["r2w"]))
            L.append("  wrong->right: " + "; ".join(R["w2r"]))
            L.append("  still wrong:  " + "; ".join(R["still_wrong"]))
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sets", default="gval,gtrain")
    ap.add_argument("--methods", default=",".join(PL.METHODS))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="")
    ap.add_argument("--set-param", action="append", default=[], help="NAME=value of a module constant of place.py (e.g. GATE_H=0.45), may repeat; the sweep of a threshold")
    a = ap.parse_args(argv)
    for kv in a.set_param:
        k, v = kv.split("=")
        setattr(PL, k, type(getattr(PL, k))(v) if not isinstance(getattr(PL, k), bool) else v == "True")
    allres = {}
    for s in a.sets.split(","):
        res = evaluate(s, a.methods.split(","), a.limit)
        allres[s] = res
        print(f"== {s}\n{summarise(res, a.list)}")
    if a.out:
        Path(a.out).write_text(json.dumps(allres, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
