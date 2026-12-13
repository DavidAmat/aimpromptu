# Copied from aitu-backend/ocr/lab/granular/scene/ledger_posthoc.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The ledger rule (``ledger.py``, scene-5) applied to scenes that are already written: the stored línea scenes of a split + their images -> the scenes the same `build_scene` would give with the rule on.

For a trial on the final detectors' scenes (no detector cache, no GPU) and for the train split (no cache): the heads, the palos (members of grupos, heads of figuras), the staffs and the image are all in the written scene.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES= taskset -c 23-25 .venv/bin/python -m aitu_backend.ocr.granular.scene.ledger_posthoc --split val --src /mnt/ssd2/aimpromptu/ocr/granular/scene --out <trial folder>

The line scenes and the crop scenes (cut again with the alignment of the source crops' index) go to ``<out>/lineas-<split>``, ``<out>/crops-<split>``, ``index-<split>.json``. The shared root is never written.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from . import assemble as A
from . import crop as C
from . import ledger as LG


def staffs_of(scene: dict, W: int):
    """the claves ``Staff`` objects of the scene's staffs (lines sampled along x: interpolated to every column)"""
    from ..det.claves.rules import Staff

    out = []
    xa = np.arange(W, dtype=np.float64)
    for st in scene["staffs"]:
        r = np.array(st["lines"], np.float64)
        cols = np.stack([np.interp(xa, r[:, 0], r[:, k + 1]) for k in range(5)]).astype(np.float32)
        cols[:, (xa < st["x0"]) | (xa > st["x1"])] = np.nan
        out.append(Staff(cols, None, st.get("role")))
    return out


def apply_to_scene(scene: dict, img: np.ndarray):
    """(the scene with the ledger rule applied, the moves [{"head", "old", "new", "why", "old_place", "place"}]); the input is not changed"""
    from ..det.figuras import ink as I

    s = copy.deepcopy(scene)
    heads = s["heads"]
    pos = {h["id"]: i for i, h in enumerate(heads)}
    ic = I.Ink(img, staffs_of(s, img.shape[1]))
    items = [{"box": h["box"], "pent": h["pentagrama"], "place": h["place"], "outside": False} for h in heads]
    mates: dict = {}
    for g in s["grupos"]:
        for m in g["members"]:
            ix = [pos[x] for x in m["heads"] if x in pos]
            for i in ix:
                mates.setdefault(i, ix)
    for f in s["figuras"]:
        ix = [pos[x] for x in f["heads"] if x in pos]
        for i in ix:
            mates.setdefault(i, ix)
    ch = LG.apply(ic, items, mates)
    moved = {}
    for c in ch:
        h = heads[c["i"]]
        moved[h["id"]] = c["old"]
        h["pentagrama"], h["place"] = items[c["i"]]["pent"], items[c["i"]]["place"]
    for g in s["grupos"]:
        g["pentagramas"] = sorted({heads[pos[x]]["pentagrama"] for m in g["members"] for x in m["heads"] if x in pos and heads[pos[x]]["pentagrama"] is not None})
    for a in s["alteraciones"]:
        if a.get("head") in moved and a.get("pentagrama") == moved[a["head"]]:
            a["pentagrama"], a["place"] = heads[pos[a["head"]]]["pentagrama"], heads[pos[a["head"]]]["place"]
    if moved:  # a sign that had no head (its pentagrama was not the head's) finds it now, as ``build_scene`` does with the heads in their final pentagrama
        for a in s["alteraciones"]:
            if a.get("head") is None:
                best = A.alt_head(a, heads)
                if best:
                    a["head"] = best[1]
    s["version"] = A.VERSION
    moves = [{"head": heads[c["i"]]["id"], "old": c["old"], "new": c["new"], "why": c["why"], "old_place": c["old_place"], "place": c["place"]} for c in ch]
    if moves:
        s["params"] = dict(s.get("params") or {}, ledger=moves)
    return s, moves


def run(split: str, src: Path, out: Path, only: set | None = None) -> dict:
    out = Path(out)
    if out.resolve() == C.ROOT.resolve() or out.resolve() == Path(src).resolve():
        raise SystemExit("refused: the shared (or source) scenes are not written here")
    idx = json.loads((Path(src) / f"index-{split}.json").read_text())
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    index = {"lineas": [], "crops": idx["crops"], "version": A.VERSION, "written": time.strftime("%Y-%m-%d %H:%M:%S")}
    by_linea: dict = {}
    for c, v in idx["crops"].items():
        by_linea.setdefault(v["linea"], []).append(c)
    n_moved, all_moves, problems = 0, {}, []
    for name in idx["lineas"]:
        if only is not None and name not in only:
            continue
        sc = json.loads(C.linea_path(split, name, Path(src)).read_text())
        img = cv2.imread(str(C.linea_path(split, name, Path(src)).with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        new, moves = apply_to_scene(sc, img)
        bad = A.check_scene(new)
        if bad:
            problems.append((name, bad[:5]))
        C.write_scene(new, ld / f"{name}.json", img)
        index["lineas"].append(name)
        if moves:
            all_moves[name] = moves
            n_moved += len(moves)
        for c in by_linea.get(name, []):
            v = idx["crops"][c]
            old = json.loads((Path(src) / f"crops-{split}" / f"{c}.json").read_text())["image"]
            cs = C.cut_scene(new, c, v["shift"], old["size"], old.get("box_pt"), v.get("ncc"))
            C.write_scene(cs, cd / f"{c}.json")
    (out / f"index-{split}.json").write_text(json.dumps(index))
    return {"lineas": len(index["lineas"]), "moved": n_moved, "moves": all_moves, "problems": problems}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", default="val", choices=C.SPLITS)
    ap.add_argument("--src", default=str(C.ROOT))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    r = run(a.split, Path(a.src), Path(a.out))
    (Path(a.out) / f"ledger-moves-{a.split}.json").write_text(json.dumps(r["moves"], indent=1))
    print(f"{r['lineas']} líneas, {r['moved']} heads moved in {len(r['moves'])} líneas, {time.perf_counter() - t0:.1f}s; problems: {len(r['problems'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
