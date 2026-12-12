"""More labels for the Grupos detector (round 2): the grupos of the TRAIN crops that the matcher failed on (so the label cache ignores their region) but whose
prediction agrees with the ``.ann`` truth exactly (the same members, the same figures, every head of the members a head of the truth, a score of 0.5 or more, the
líneas gruesas found on the ink) become labels, and their region is no longer ignored.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.grupos.pseudo --pred DIR --out /mnt/ssd2/aimpromptu/ocr/granular/det/grupos/cache-r2

``--pred DIR``: the predictions of the (seen) model on the train crops (``predict --crops``). Only crops of ``train`` in ``dataset/granular/splits.csv`` and
``train`` / ``dev`` in ``splits-3.1.csv`` are read. Writes in ``--out``: ``labels.json`` (the cache's labels + the new grupos), ``ign.bin`` (the ignore maps with the
regions of the new grupos cleared), ``img.bin`` (a link) and ``added.json``. Train with ``train.py --cache DIR``.

Two kinds of new label. (1) The prediction found the líneas gruesas on the ink (``refused`` empty): a full label (the polys are the prediction's) and its region is no
longer ignored. (2) ``grupos.find_grupo`` refused (a palo whose ink is broken, a faint beam: the print that the network is weakest on) but the members and the figures
agree with the truth and every head is a truth head: the tips, the counts, the links and the heads are labelled and the region STAYS ignored for everything else (the
polys of such a grupo are the beam mask's rectangles: not good enough to teach a mask), so only the positives count; the grupo is marked ``rare`` (oversampled).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from lab.granular.det import measure_grupos_crops as MC
from lab.granular.det.measure_grupos import cx, cy

from . import data as D


def same_member(m, q, dx=6.0, dy=20.0):
    return abs(m["tip"][0] - q["tip"][0]) <= dx and abs(m["tip"][1] - q["tip"][1]) <= dy


def label_of(g: dict, sub: str) -> dict | None:
    members = []
    for m in sorted(g["members"], key=lambda m: m["tip"][0]):
        x0, y0, x1, y1 = m["palo"]
        x = 0.5 * (x0 + x1)
        tip = [float(m["tip"][0]), float(m["tip"][1])]
        far = float(y1 if m["up"] else y0)  # the base: the other end of the palo box
        members.append({"tip": tip, "base": [x, far], "up": bool(m["up"]), "box": [float(v) for v in m["palo"]], "left": int(min(m["left"], 4)), "right": int(min(m["right"], 4)),
                        "figure": int(m["figure"])})
    heads = [[float(v) for v in h] for m in g["members"] for h in m["heads"]]
    polys = [[[float(x), float(y)] for x, y in p["points"]] for p in g["polys"]]
    if not polys or len(members) < 2:
        return None
    rare = sub in ("fusas-y-semifusas", "otros") or len(members) >= 6
    return {"id": "pseudo", "sub": sub, "rare": rare, "members": members, "polys": polys, "heads": heads}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--min-score", type=float, default=0.5)
    a = ap.parse_args(argv)
    cache = D.Cache("train")
    sm = MC.split_of_crops()
    full = json.loads((D.CACHE / "labels.json").read_text())
    out_labels = dict(full)
    a.out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(D.CACHE / "ign.bin", a.out / "ign.bin")
    if not (a.out / "img.bin").exists():
        os.symlink(D.CACHE / "img.bin", a.out / "img.bin")
    ign = np.memmap(a.out / "ign.bin", np.uint8, "r+")
    info, added = Counter(), {}
    for cid in cache.ids:
        if sm.get(cid) not in MC.ALLOWED:
            info["crop not pasajes train/dev"] += 1
            continue
        pf = a.pred / "pred" / f"{cid}.json"
        if not pf.is_file():
            info["no prediction"] += 1
            continue
        truth = MC.truth_of(cid)
        if truth is None:
            info["no truth"] += 1
            continue
        pred = json.loads(pf.read_text())
        res = MC.evaluate_crop(cid, truth, pred)
        staffs, refs = MC.staff_geometry(truth["ocr"]), MC.head_refs(truth["ocr"])
        lab = json.loads(json.dumps(full[cid]))
        old = [m for g in lab["grupos"] for m in g["members"]] + lab["lones"]
        new = []
        for r in res["truth"]:
            if r["kind"] != "exact":
                info["truth grupo not exact"] += 1
                continue
            g = pred["grupos"][r["predicted_grupo"]]
            refused = bool(g.get("refused"))
            if g["score"] < a.min_score and not refused:
                info["exact but score low"] += 1
                continue
            if any(same_member(m, q) for m in g["members"] for q in old):
                info["exact, already a label"] += 1
                continue
            heads_ok = True
            th = [(h[0], h[1]) for h in truth["heads"]]
            for m in g["members"]:
                for b in m["heads"]:
                    if MC.head_place(b, staffs, refs) not in th:
                        heads_ok = False
            if not heads_ok:
                info["exact but a head not in the truth"] += 1
                continue
            lb = label_of(g, r["subgrupo"])
            if lb is None:
                info["no polys"] += 1
                continue
            lb["id"] = f"{cid}#pseudo-{r['gid']}"
            lb["refused"] = refused
            if refused:
                lb["rare"] = True
            new.append(lb)
            info["added (refused: positives only)" if refused else "added"] += 1
        if not new:
            continue
        lab["grupos"] += new
        known = [[0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])] for b in lab["heads"]]
        for lb in new:
            for b in lb["heads"]:
                c = [0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])]
                if not any(abs(c[0] - k[0]) < 10 and abs(c[1] - k[1]) < 10 for k in known):
                    lab["heads"].append(b)
                    known.append(c)
        H, W, off = lab["H"], lab["W"], lab["offset"]
        im = ign[off:off + H * W].reshape(H, W)
        for lb in new:
            pts = [m["box"] for m in lb["members"]] + [h for h in lb["heads"]] + [[min(p[0] for p in pl), min(p[1] for p in pl), max(p[0] for p in pl), max(p[1] for p in pl)] for pl in lb["polys"]]
            x0, y0 = min(b[0] for b in pts) - 6, min(b[1] for b in pts) - 6
            x1, y1 = max(b[2] for b in pts) + 6, max(b[3] for b in pts) + 6
            # a full label clears the ignore map in its box; a positives-only one sets it (the region may be only partly ignored in the cache)
            im[max(int(y0), 0):min(int(y1) + 1, H), max(int(x0), 0):min(int(x1) + 1, W)] = 1 if lb["refused"] else 0
        out_labels[cid] = lab
        added[cid] = [lb["id"] for lb in new]
    ign.flush()
    (a.out / "labels.json").write_text(json.dumps(out_labels))
    (a.out / "added.json").write_text(json.dumps({"info": dict(info), "added": added}, indent=1))
    print(json.dumps(dict(info), indent=1))
    print("train grupos before", sum(len(cache.L[c]["grupos"]) for c in cache.ids), "added", info["added"], "+", info["added (refused: positives only)"], "in", len(added), "crops")
    return 0


if __name__ == "__main__":
    sys.exit(main())
