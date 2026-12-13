"""Calibration data of the size measure (3B.4.16): every real scene head of a crop matched to its perfect-scene head (the truth's size), with its box features.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.small.sizedata --set gval [--scenes ROOT] --out FILE.jsonl

One row a matched head: crop, línea, real head id, pentagrama, place, box (línea px), w, h, the staff space of its pentagrama, the owner kind in the real scene, the
truth size (``small``: the perfect head is small; ``adorno``: its owner is an adorno), and the línea's head-width stats. The 3 bad crops are left out.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from ... import base4 as B
from ...fix.crops.filter import bad_crops
from ...fix.figuras.trace import _perfect
from ...reader import measure as RM
from ...reader.causes import scene_diff

S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")


def staff_space(st: dict) -> float:
    ls = st["lines"]
    ys = [(r[1] + r[-1]) / 2.0 for r in ls] if isinstance(ls[0], (list, tuple)) and len(ls[0]) == 4 else None
    if ys is None:  # lines as [x, y0, y1, ...] samples
        col = [r[1:] for r in ls]
        d = [np.diff(c) for c in zip(*col)] if False else None
        sp = [float(np.median(np.diff(r[1:]))) for r in ls]
        return float(np.median(sp))
    return float(np.median(np.diff(sorted(ys))))


def owner_kind(scene: dict, hid: str) -> str:
    for g in scene["grupos"]:
        for m in g["members"]:
            if hid in m["heads"]:
                return "grupo"
    for f in scene["figuras"]:
        if hid in f["heads"]:
            return "figura"
    for a in scene["adornos"]:
        for m in a["members"]:
            if hid in m["heads"]:
                return "adorno"
    return "orphan"


def collect(set_name: str, scenes: Path | None = None) -> list[dict]:
    scenes = Path(scenes or S8 / set_name / "final" / "scenes")
    split = B.SCENE_SPLIT[set_name]
    bad = bad_crops()
    rows = []
    for crop in B.crops_of(set_name):
        if crop in bad:
            continue
        try:
            ri = RM.real_inputs(crop, split, scenes)
        except RM.MissingScene:
            continue
        cs, lin = ri["crop_scene"], ri["linea"]
        dx, dy = ri["shift"]
        perfect = _perfect(crop)
        d = scene_diff(cs, perfect)
        psmall = {h["id"]: bool(h.get("small")) for h in perfect["heads"]}
        padorno = {hid for a in perfect.get("adornos", []) for m in a["members"] for hid in m["heads"]}
        pest = {h["id"]: bool(h.get("est")) for h in perfect["heads"]}
        ws = [h["box"][2] - h["box"][0] for h in lin["heads"]]
        lstat = {"n": len(ws), "p25": float(np.percentile(ws, 25)) if ws else None, "p50": float(np.median(ws)) if ws else None, "p75": float(np.percentile(ws, 75)) if ws else None,
                 "p90": float(np.percentile(ws, 90)) if ws else None}
        sp = {s["index"]: staff_space(s) for s in lin["staffs"]}
        rh = {h["id"]: h for h in cs["heads"]}
        for pid, v in d["heads"].items():
            rid = v.get("real")
            if rid is None or rid not in rh:
                continue
            h = rh[rid]
            b = h["box"]
            rows.append({"set": set_name, "crop": crop, "linea": lin["image"]["id"], "rid": rid, "pid": pid, "pent": h["pentagrama"], "place": h["place"],
                         "box": [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy], "w": b[2] - b[0], "h": b[3] - b[1], "sp": sp.get(h["pentagrama"]),
                         "own": owner_kind(cs, rid), "scene_small": bool(h.get("small")), "hollow": h.get("hollow"), "score": h.get("score"),
                         "t_small": psmall.get(pid, False), "t_adorno": pid in padorno, "p_est": pest.get(pid, False), "lstat": lstat})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = collect(a.set_name, a.scenes)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(a.set_name, len(rows), "heads,", sum(r["t_small"] for r in rows), "small in the truth")
    return 0


if __name__ == "__main__":
    sys.exit(main())
