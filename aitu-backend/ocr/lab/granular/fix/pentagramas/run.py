"""Run the pentagrama step over every línea of a set (3B.4.1).

    cd aitu-backend/ocr && PYTHONPATH=. OMP_NUM_THREADS=3 taskset -c 18-19 ../.venv/bin/python -m lab.granular.fix.pentagramas.run --set gval|gtrain|pdev [--scene] [--device cpu] [--limit N]

Reads the base scenes (``/mnt/ssd2/aimpromptu/ocr/granular/base4/<set>/scenes``; if a set is not there yet, ``/mnt/ssd2/aimpromptu/ocr/granular/scene`` for val and train), runs
``staffs.complete`` on every línea PNG with the scene's staffs, and writes ``<OUT>/<set>/report.jsonl`` (one line per línea) and the drawings of the líneas with an added or cut staff
(``<OUT>/<set>/draw/<línea>.png``; the other findings (unseen, range, conflict) go to ``draw-other/``). With ``--scene`` the líneas with an added staff are read again by the scene with the new
staffs and a scene root ``<OUT>/<set>/scenes/`` is written (copy of the index; PNG and unchanged JSON are symlinks to the base root).
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import cv2

from . import detect as D
from . import staffs as S
from .draw import BLUE, GREEN, ORANGE, RED, draw

BASE = Path("/mnt/ssd2/aimpromptu/ocr/granular/base4")
OLD = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/pentagramas")
SPLIT = {"gval": "val", "gtrain": "train", "pdev": "pdev"}


def scene_root(set_name: str) -> tuple[Path, str]:
    """-> (scene root, note): the base4 root of the set, or (val, train) the older scene root when base4 has no index for it"""
    sp = SPLIT[set_name]
    r = BASE / set_name / "scenes"
    if (r / f"index-{sp}.json").is_file():
        return r, "base4"
    if set_name in ("gval", "gtrain"):
        return OLD, "old scene root (base4 not complete)"
    raise FileNotFoundError(f"no scenes for {set_name}")


def lineas_of(set_name: str, root: Path) -> list[str]:
    sp = SPLIT[set_name]
    ix = json.loads((root / f"index-{sp}.json").read_text())
    return [n for n in ix["lineas"] if (root / f"lineas-{sp}" / f"{n}.json").is_file()]


def process(name: str, root: Path, sp: str, draw_dir: Path | None = None, other_dir: Path | None = None) -> dict:
    p = root / f"lineas-{sp}" / name
    sc = json.loads(p.with_suffix(".json").read_text())
    img = cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
    staffs, meta = S.staffs_from_scene(sc)
    t = time.perf_counter()
    found = D.find_all(img)
    t_find = time.perf_counter() - t
    ns, nm, rep = S.complete(img, staffs, meta, found=found)
    items, cut = rep.pop("_items"), rep.pop("_cut")
    rep.pop("found", None)
    line = {"linea": name, "given": len(staffs), "found": len(items), "seconds": round(t_find, 3), **rep}
    flagged = bool(rep["added"] or rep["cut"] or rep["extended"])
    other = bool(rep["unseen"] or rep["range"] or rep["conflict"])
    d = draw_dir if flagged else (other_dir if other else None)
    if d is not None:
        d.mkdir(parents=True, exist_ok=True)
        new_ids = {id(s) for s in ns} - {id(s) for s in staffs}
        layers = [(f["cols"], BLUE, f"found sp {f['space']}") for f in items]
        layers += [(s.cols, RED, ("EXTENDED " if "extended" in m else "ADDED ") + str(m.get("extra") or m["role"])) for s, m in zip(ns, nm) if id(s) in new_ids]  # red first, the given ones over it in green
        layers += [(g.cols, GREEN, f"given {i}") for i, g in enumerate(staffs)]
        layers += [(c["cols"], ORANGE, f"cut {c['side']}") for c in cut]
        draw(img, layers, d / f"{name}.png", scale=0.5)
    line["_staffs"], line["_meta"] = ns, nm
    return line


def reread(name: str, root: Path, sp: str, out_root: Path, sc_obj, ns, nm) -> dict:
    p = root / f"lineas-{sp}" / name
    sc = json.loads(p.with_suffix(".json").read_text())
    img = cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
    t = time.perf_counter()
    new = sc_obj.read(img, ns, sc["bars"], sc["compases"], sc["image"], nm)
    dt = time.perf_counter() - t
    dst = out_root / f"lineas-{sp}" / f"{name}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink() or dst.exists():
        dst.unlink()
    dst.write_text(json.dumps(new))
    return {"seconds": round(dt, 2), "heads_before": len(sc["heads"]), "heads_after": len(new["heads"])}


def link_scene_root(set_name: str, root: Path, sp: str, changed: set[str]) -> Path:
    out_root = OUT / set_name / "scenes"
    (out_root / f"lineas-{sp}").mkdir(parents=True, exist_ok=True)
    ix = out_root / f"index-{sp}.json"
    ix.write_text((root / f"index-{sp}.json").read_text())
    for name in lineas_of(set_name, root):
        for ext in (".png", ".json"):
            dst = out_root / f"lineas-{sp}" / f"{name}{ext}"
            src = root / f"lineas-{sp}" / f"{name}{ext}"
            if ext == ".json" and name in changed:
                continue
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            os.symlink(src, dst)
    return out_root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, choices=list(SPLIT))
    ap.add_argument("--scene", action="store_true", help="read again the líneas with an added staff and write the scene root")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="comma separated línea names")
    a = ap.parse_args()
    root, note = scene_root(a.set)
    sp = SPLIT[a.set]
    names = lineas_of(a.set, root)
    if a.only:
        names = [n for n in names if n in set(a.only.split(","))]
    if a.limit:
        names = names[: a.limit]
    out = OUT / a.set
    out.mkdir(parents=True, exist_ok=True)
    lines, changed = [], {}
    t0 = time.time()
    for i, n in enumerate(names):
        r = process(n, root, sp, out / "draw", out / "draw-other")
        if r["added"] or r["extended"]:
            changed[n] = (r["_staffs"], r["_meta"])
        r.pop("_staffs"), r.pop("_meta")
        lines.append(r)
        if i % 50 == 0:
            print(i, len(names), round(time.time() - t0), flush=True)
    sc_out = None
    if a.scene:
        sc_out = link_scene_root(a.set, root, sp, set(changed))
        if changed:
            from lab.granular.scene import Scene

            sc_obj = Scene(device=a.device)
            for n, (ns, nm) in changed.items():
                info = reread(n, root, sp, sc_out, sc_obj, ns, nm)
                for r in lines:
                    if r["linea"] == n:
                        r["reread"] = info
                print("reread", n, info, flush=True)
    with open(out / "report.jsonl", "w") as f:
        for r in lines:
            f.write(json.dumps(r) + "\n")
    meta = {"set": a.set, "scene_root": str(root), "note": note, "lineas": len(lines), "changed": sorted(changed), "scene_out": str(sc_out) if sc_out else None}
    (out / "run.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
