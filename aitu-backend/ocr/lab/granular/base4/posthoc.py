"""One command to measure a post hoc step (``scene JSON in -> scene JSON out``) against the base: step -> scenes -> reader -> measure -> better / worse crops (-> rule checks).

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.base4.posthoc --set gval --step lab.granular.fix.zoom.step:apply --name zoom-1 --out /mnt/ssd2/aimpromptu/ocr/granular/fix/zoom/zoom-1
    ... --set pdev --scenes <a scene root you already wrote> --name x --out DIR          # no step: only read + measure the scenes of that root
    ... --step pkg.mod:func --lineas name1,name2                                          # only these líneas go through the step, the others stay as in the base

``--step module:function``: ``function(scene: dict, img: numpy.ndarray) -> scene`` (or ``(scene, info)``) is called on every línea scene of the base (``base4/<set>/scenes/lineas-<split>/<línea>.json``) with
its grey image (the .png beside it, 24 px per staff space); it must not change its input (``copy.deepcopy`` first, as ``scene/ledger_posthoc.py`` does). Written to ``--out`` (never into the base, the shared scene root or ``full/``):

    <out>/scenes/                  the scene root of the result: index-<split>.json, lineas-<split>/ (JSON + the same PNG), crops-<split>/ (cut again with the base's crop boxes)
    <out>/reader/                  the readings (``<crop>.ann`` + ``.boxes.json``; the reader only, no LLM checker)
    <out>/measure.md, measure.json the measure (as ``base4.measure``), the base beside it, and the crops better / worse
    <out>/rules/                   the rule checks (``rules/run.py``) on the new readings, when ``--rules`` (counts beside the base's, when ``base4/<set>/rules/`` exists)

The base is ``base4/<set>/reader/`` (written by ``base4.read``): this command measures it again from the files, so a stale base shows at once. ``pdev``: the bench and the unseen-pages numbers too.
"""

from __future__ import annotations

import argparse
import copy
import importlib
import json
import shutil
import sys
import time
from pathlib import Path

import cv2

from ..scene import crop as C
from . import ROOT, SCENE_SPLIT, SETS, crops_of, reader_dir, scenes_dir, set_dir
from . import measure as BM
from . import read as BR


def _refuse(out: Path, set_name: str) -> None:
    o = out.resolve()
    for bad in (C.ROOT, ROOT / set_name / "scenes", ROOT / set_name / "reader", Path("/mnt/ssd2/aimpromptu/ocr/granular/full")):
        b = bad.resolve()
        if o == b or b in o.parents:
            raise SystemExit(f"refused: {out} is inside {bad}: the base, the shared scenes and full/* are never written by a trial")


def load_step(spec: str):
    mod, _, fn = spec.partition(":")
    if not fn:
        raise SystemExit(f"--step wants module:function, got {spec!r}")
    return getattr(importlib.import_module(mod), fn)


def apply_step(set_name: str, step, out_scenes: Path, src: Path | None = None, only: set | None = None) -> dict:
    """``step(scene, img)`` on every línea scene of ``src`` (default: the base's) -> a scene root at ``out_scenes``; the crop scenes cut again with the same boxes. -> {"lineas", "changed", "info"}"""
    split = SCENE_SPLIT[set_name]
    src = Path(src or scenes_dir(set_name))
    out = Path(out_scenes)
    idx = json.loads((src / f"index-{split}.json").read_text())
    ld, cd = out / f"lineas-{split}", out / f"crops-{split}"
    ld.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)
    by_linea: dict = {}
    for c, v in idx["crops"].items():
        by_linea.setdefault(v["linea"], []).append(c)
    changed, info = 0, {}
    for name in idx["lineas"]:
        sp = C.linea_path(split, name, src)
        sc = json.loads(sp.read_text())
        new = sc
        if only is None or name in only:
            img = cv2.imread(str(sp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
            r = step(copy.deepcopy(sc), img)
            new, extra = (r if isinstance(r, tuple) else (r, None))
            if extra:
                info[name] = extra
        if new != sc:
            changed += 1
        (ld / f"{name}.json").write_text(json.dumps(new))
        shutil.copyfile(sp.with_suffix(".png"), ld / f"{name}.png")
        lin2 = dict(new, numeros=[dict(n, members=n.get("members", []), heads=n.get("heads", [])) for n in new.get("numeros", [])])
        for c in by_linea.get(name, []):
            v = idx["crops"][c]
            old = json.loads((src / f"crops-{split}" / f"{c}.json").read_text())["image"]
            C.write_scene(C.cut_scene(lin2, c, v["shift"], old["size"], old.get("box_pt"), v.get("ncc")), cd / f"{c}.json")
    index = dict(idx, written=time.strftime("%Y-%m-%d %H:%M:%S"))
    (out / f"index-{split}.json").write_text(json.dumps(index))
    return {"lineas": len(idx["lineas"]), "changed": changed, "info": info}


def table(base: dict, new: dict, name: str) -> str:
    G = BM.MAIN
    a, b = base["all"], new["all"]
    L = ["| | accuracy | intra-muestra | notas | critical | crops right | with critical |", "|---|---|---|---|---|---|---|"]
    for label, r in (("base", a), (name, b)):
        g = r["global"]
        L.append(f"| {label} | {g[G[0]]:.4f} | {g[G[1]]:.4f} | {g[G[2]]:.4f} | {r['critical']} | {r['crops_right']} | {r['crops_with_critical']} |")
    L.append(f"| delta | {b['global'][G[0]] - a['global'][G[0]]:+.4f} | {b['global'][G[1]] - a['global'][G[1]]:+.4f} | {b['global'][G[2]] - a['global'][G[2]]:+.4f} | {b['critical'] - a['critical']:+d} | {b['crops_right'] - a['crops_right']:+d} | {b['crops_with_critical'] - a['crops_with_critical']:+d} |")
    return "\n".join(L)


def run(set_name: str, name: str, out: Path, step=None, scenes: Path | None = None, only: set | None = None, rules: bool = False, workers: int = 1) -> dict:
    out = Path(out)
    _refuse(out, set_name)
    t0 = time.time()
    res: dict = {"set": set_name, "name": name, "out": str(out)}
    if step is not None:
        res["step"] = apply_step(set_name, step, out / "scenes", only=only)
        res["step"]["info"] = {k: v for k, v in list(res["step"]["info"].items())[:200]}
        sc_root = out / "scenes"
    else:
        sc_root = Path(scenes) if scenes else scenes_dir(set_name)
    res["scenes"] = str(sc_root)
    res["read"] = BR.read_set(set_name, sc_root, out / "reader", workers=workers)
    base_folder = reader_dir(set_name)
    base = BM.measure_set(set_name, base_folder)
    new = BM.measure_set(set_name, out / "reader")
    cmp_ = BM.compare_with(base, new)
    res.update({"base": BM.clean(base), "new": BM.clean(new), "compare": cmp_})
    md = [f"# {name} on {set_name} (against the base)", "", table(base, new, name), "",
          f"Crops better {len(cmp_['better'])}, worse {len(cmp_['worse'])} (of which right before and wrong now: {len(cmp_['crops_broken'])}), fixed (wrong before, right now): {len(cmp_['crops_fixed'])}.", "",
          "Critical by group, new minus base: " + (", ".join(f"{k} {v:+d}" for k, v in cmp_["d_critical_by_group"].items() if v) or "no change"), ""]
    if "unseen" in new:
        for k in ("seen", "unseen"):
            md.append(f"pdev {k} crops:\n\n" + table({"all": base[k]}, {"all": new[k]}, name))
            md.append("")
        md.append("Bench (one row a sample), base -> new:")
        md.append("")
        md.append("| crops | base accuracy / intra / notas / critical | new accuracy / intra / notas / critical |\n|---|---|---|")
        for k in ("all", "unseen", "seen"):
            b0, b1 = base["bench"][k], new["bench"][k]
            md.append(f"| {k} | {b0['accuracy']:.4f} / {b0['accuracy (intra-muestra)']:.4f} / {b0['accuracy (notas)']:.4f} / {b0['critical']} | {b1['accuracy']:.4f} / {b1['accuracy (intra-muestra)']:.4f} / {b1['accuracy (notas)']:.4f} / {b1['critical']} |")
        md.append("")
    if cmp_["worse"]:
        md.append("Worse crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["worse"][:40]) + "")
    if cmp_["better"]:
        md.append("Better crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["better"][:40]))
    if rules:
        from ..rules import run as RR

        mods, skipped = RR.discover()
        r = RR.run_rules(crops_of(set_name), SCENE_SPLIT[set_name], sc_root, out / "reader", mods, set_name)
        RR.write(r, out / "rules", {"set": set_name, "readings": str(out / "reader"), "scenes": str(sc_root), "split": SCENE_SPLIT[set_name], "families": sorted(mods), "skipped": skipped})
        res["rules"] = {"violations": len(r["violations"]), "counts": r["counts"]}
        bp = set_dir(set_name) / "rules" / "counts.json"
        if bp.is_file():
            bc = json.loads(bp.read_text())["counts"]
            md += ["", "Rule violations (base -> new): " + (", ".join(f"{fam}/{rule} {bc.get(fam, {}).get(rule, {}).get('violations', 0)} -> {d['violations']}" for fam, rs in r["counts"].items() for rule, d in rs.items()) or "no rules yet")]
    res["seconds"] = round(time.time() - t0, 1)
    (out / "measure.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "measure.md").write_text("\n".join(md) + "\n")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    ap.add_argument("--name", required=True, help="the label of the trial (in the tables)")
    ap.add_argument("--out", required=True, help="the trial folder (not under base4/<set>/scenes or reader, the shared scenes, or full/)")
    ap.add_argument("--step", default=None, help="module:function(scene, img) -> scene")
    ap.add_argument("--scenes", default=None, help="a scene root already written (instead of --step)")
    ap.add_argument("--lineas", default=None, help="comma separated línea names: only these go through the step")
    ap.add_argument("--rules", action="store_true", help="also run the rule checks on the new readings")
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args(argv)
    if bool(a.step) == bool(a.scenes):
        ap.error("exactly one of --step and --scenes")
    r = run(a.set_name, a.name, Path(a.out), load_step(a.step) if a.step else None, Path(a.scenes) if a.scenes else None, set(a.lineas.split(",")) if a.lineas else None, a.rules, a.workers)
    print((Path(a.out) / "measure.md").read_text())
    print(f"({r['seconds']} s; {r['read']['read']} crops read, {r['read']['read_errors']} errors, {r['read']['missing_scenes']} without a scene)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
