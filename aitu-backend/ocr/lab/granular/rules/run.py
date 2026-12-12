"""Run the rule checks of every family on a set of readings and their scenes; write ``violations.jsonl`` and a count per rule.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-17 .venv/bin/python -m lab.granular.rules.run --set gval|gtrain|pdev [--families a,b] [--out DIR]
    ... --readings <dir of <crop>.ann + .boxes.json> --scenes <scene root> [--split val] --out DIR [--rules-module pkg.mod ...]

A family's rules are ``lab/granular/fix/<family>/rules.py`` with ``check(scene, reading, boxes) -> list[dict]`` (and optionally ``RULES = {"rule name": "one line"}``, so that a rule with no violation
still has a count of 0). The runner imports every such file that exists (a family with no ``rules.py`` is skipped and listed); ``--rules-module`` adds a module by its dotted name (tests, a trial).
The three arguments of ``check`` (``README.md`` section 1): ``scene`` = the crop scene (the línea scene cut to the crop, crop pixels) with the whole línea scene under ``scene["_linea"]``; ``reading`` =
the text of the ``.ann``; ``boxes`` = the reading's ``boxes.json`` (crop pixels) or None. A violation is a dict with at least ``detail``; the runner adds ``family``, ``rule`` (the dict's own ``rule``, else the
family's name), ``crop`` and ``set``. A ``check`` that raises is an error of that family on that crop (``errors.txt``), never a stop.

Written to ``--out`` (default ``base4/<set>/rules/``): ``violations.jsonl`` (one violation a line), ``counts.json`` and ``counts.md`` (per family and rule: violations, crops with one; per family: errors).
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
import traceback
from collections import defaultdict
from pathlib import Path

from .. import base4
from ..reader import measure as M

FIX_DIR = Path(__file__).resolve().parents[1] / "fix"


def discover(families: list[str] | None = None) -> tuple[dict, list[str]]:
    """({family: module}, the families of ``fix/`` with no ``rules.py`` or whose ``rules.py`` does not import) for every ``fix/<family>/rules.py`` (or only ``families``)"""
    mods, skipped = {}, []
    names = sorted(p.name for p in FIX_DIR.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))) if FIX_DIR.is_dir() else []
    for fam in families if families is not None else names:
        if not (FIX_DIR / fam / "rules.py").is_file():
            skipped.append(fam)
            continue
        try:
            mods[fam] = importlib.import_module(f"lab.granular.fix.{fam}.rules")
        except Exception as e:  # noqa: BLE001 - a family's rules.py that does not import (half written) is listed, never a stop
            skipped.append(f"{fam} (import failed: {type(e).__name__}: {str(e)[:80]})")
    return mods, skipped


def load_modules(modules: dict) -> dict:
    """check every module has ``check``"""
    for fam, m in modules.items():
        if not callable(getattr(m, "check", None)):
            raise TypeError(f"{fam}: the rules module has no check(scene, reading, boxes)")
    return modules


def crop_inputs(crop: str, split: str, scenes: Path, readings: Path) -> tuple[dict, str, dict | None]:
    """(scene, reading text, boxes) of one crop; ``M.MissingScene`` when the scene root has none; FileNotFoundError when there is no reading"""
    ri = M.real_inputs(crop, split, scenes)
    cs = ri["crop_scene"]
    cs["_linea"] = ri["linea"]
    cs["_box"] = ri["box"]
    cs["_shift"] = ri["shift"]
    cs["_crop"] = crop
    text = (readings / f"{crop}.ann").read_text()
    bp = readings / f"{crop}.boxes.json"
    return cs, text, (json.loads(bp.read_text()) if bp.is_file() else None)


def run_rules(crops: list[str], split: str, scenes: Path, readings: Path, modules: dict, set_name: str = "") -> dict:
    """run every module's ``check`` on every crop -> {"violations": [...], "counts": {family: {rule: {"violations", "crops"}}}, "errors": [(family, crop, traceback)], "missing": [(crop, why)], "crops": n}"""
    modules = load_modules(modules)
    viol, errors, missing = [], [], []
    per_rule: dict = {fam: {r: {"violations": 0, "crops": set()} for r in (getattr(m, "RULES", None) or {})} for fam, m in modules.items()}
    n = 0
    for c in crops:
        try:
            scene, text, boxes = crop_inputs(c, split, Path(scenes), Path(readings))
        except (M.MissingScene, FileNotFoundError) as e:
            missing.append((c, str(e)[:120]))
            continue
        n += 1
        for fam, m in modules.items():
            try:
                found = m.check(scene, text, boxes) or []
            except Exception:  # noqa: BLE001 - a rule that crashes is an error of its family, never a stop
                errors.append((fam, c, traceback.format_exc()))
                continue
            for v in found:
                v = dict(v)
                v.setdefault("rule", fam)
                v.update({"family": fam, "crop": c, "set": set_name})
                viol.append(v)
                d = per_rule[fam].setdefault(v["rule"], {"violations": 0, "crops": set()})
                d["violations"] += 1
                d["crops"].add(c)
    counts = {fam: {r: {"violations": d["violations"], "crops": len(d["crops"])} for r, d in sorted(rs.items())} for fam, rs in per_rule.items()}
    return {"violations": viol, "counts": counts, "errors": errors, "missing": missing, "crops": n}


def write(res: dict, out: Path, meta: dict) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "violations.jsonl", "w") as f:
        f.writelines(json.dumps(v, ensure_ascii=False) + "\n" for v in res["violations"])
    err_by = defaultdict(int)
    for fam, _c, _tb in res["errors"]:
        err_by[fam] += 1
    summary = {**meta, "crops_checked": res["crops"], "crops_without_scene_or_reading": len(res["missing"]), "violations": len(res["violations"]), "counts": res["counts"], "errors": dict(err_by)}
    (out / "counts.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (out / "errors.txt").write_text("".join(f"=== {fam} {c}\n{tb}\n" for fam, c, tb in res["errors"]))
    L = [f"# rules: {meta.get('set') or meta.get('readings')}", "", f"{res['crops']} crops checked, {len(res['violations'])} violations; families with rules: {', '.join(meta['families']) or 'none'}"
         + (f"; no rules.py yet: {', '.join(meta['skipped'])}" if meta["skipped"] else ""), ""]
    if any(res["counts"].values()):
        L += ["| family | rule | violations | crops |", "|---|---|---|---|"]
        for fam, rs in res["counts"].items():
            for r, d in rs.items():
                L.append(f"| {fam} | {r} | {d['violations']} | {d['crops']} |")
    for fam, n in err_by.items():
        L.append(f"\n{fam}: {n} crops where `check` raised (see errors.txt)")
    if res["missing"]:
        L.append(f"\n{len(res['missing'])} crops without a scene or a reading: " + ", ".join(c for c, _ in res["missing"][:8]))
    (out / "counts.md").write_text("\n".join(L) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", choices=base4.SETS, dest="set_name")
    ap.add_argument("--readings", default=None, help="folder of <crop>.ann + .boxes.json (default with --set: base4/<set>/reader/)")
    ap.add_argument("--scenes", default=None, help="a scene root (default with --set: base4/<set>/scenes)")
    ap.add_argument("--split", default=None, help="the split name of the scene root (default: that of the set, else the only index-<split>.json of the root)")
    ap.add_argument("--families", default=None, help="comma separated (default: every fix/<family>/rules.py)")
    ap.add_argument("--rules-module", action="append", default=[], help="a dotted module name with check(); repeatable (a family named after its last part)")
    ap.add_argument("--crops", default=None, help="comma separated crop ids (default: the crops of the set, else those with a reading)")
    ap.add_argument("--out", default=None, help="default with --set: base4/<set>/rules/")
    a = ap.parse_args(argv)
    if not a.set_name and not (a.readings and a.scenes and a.out):
        ap.error("--set, or --readings and --scenes and --out")
    if a.set_name:
        readings = Path(a.readings) if a.readings else base4.reader_dir(a.set_name)
        scenes = Path(a.scenes) if a.scenes else base4.scenes_dir(a.set_name)
        split = a.split or base4.SCENE_SPLIT[a.set_name]
        crops = a.crops.split(",") if a.crops else base4.crops_of(a.set_name)
        out = Path(a.out) if a.out else base4.set_dir(a.set_name) / "rules"
    else:
        readings, scenes, out = Path(a.readings), Path(a.scenes), Path(a.out)
        found = sorted(p.name[len("index-"):-len(".json")] for p in scenes.glob("index-*.json"))
        split = a.split or (found[0] if len(found) == 1 else None)
        if split is None:
            ap.error(f"--split: the scene root holds {found or 'no index-<split>.json'}")
        crops = a.crops.split(",") if a.crops else sorted(p.name[: -len(".ann")] for p in readings.glob("*.ann"))
    mods, skipped = discover(a.families.split(",") if a.families else None)
    for dotted in a.rules_module:
        mods[dotted.rsplit(".", 1)[-1]] = importlib.import_module(dotted)
    t0 = time.time()
    res = run_rules(crops, split, scenes, readings, mods, a.set_name or "")
    write(res, out, {"set": a.set_name, "readings": str(readings), "scenes": str(scenes), "split": split, "families": sorted(mods), "skipped": skipped, "seconds": round(time.time() - t0, 1)})
    print((out / "counts.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
