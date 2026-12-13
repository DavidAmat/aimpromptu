"""Measure a post hoc step against scene-8 (round 4 of Phase 3B.4): scene-8 scenes -> step -> reader (the reader switches of 3B.4.13 on) -> measure against the scene-8 readings, crops better / worse, rule checks.

A copy of ``scene7/run7.py`` with the base moved to ``scene8/<set>/final/``; the measure is ``aitu_ocr.metrics.compare`` with the user's rules of gate G7 (no ligadura, a puntillo minor, a hollow head in a grupo = the grupo's figure).

    cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c <your cores> .venv/bin/python -m lab.granular.scene8.run8 --set gval \\
        --step lab.granular.fix.<family>.<module>:<function> --name <label> [--out DIR] [--rules] [--lineas a,b]
    ... --scenes <a scene root you wrote> --name x          # no step: read + measure that root
    ... --name x                                           # no step: read scene-8's own scenes again (= scene-8, checked) (with a reader switch set by --set-flag)
    ... --set-flag lab.granular.reader.read:SOME_SWITCH=1  # set a module attribute before reading (repeatable; ints, floats, true/false)

``--out`` default ``/mnt/ssd2/aimpromptu/ocr/granular/round4/trials/<set>/<name>``. Written there: ``scenes/`` (when a step runs), ``reader/``, ``measure.md|json``, ``rules/`` (``--rules``).
The base is ``scene8/<set>/final/reader/`` (measured again from the files) and ``scene8/<set>/final/rules/counts.json``. ``--no-reader-flags`` leaves the reader switches of 3B.4.13 off (then it is not scene-8). The step is ``base4.posthoc``'s contract: ``step(scene, img) -> scene`` or ``(scene, info)``.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path

from ..base4 import SCENE_SPLIT, SETS, crops_of
from ..base4 import measure as BM
from ..base4 import posthoc as PH
from ..base4 import read as BR

S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/round4/trials")


def scene8_scenes(set_name: str) -> Path:
    return S8 / set_name / "final" / "scenes"


def scene8_reader(set_name: str) -> Path:
    return S8 / set_name / "final" / "reader"


def _refuse(out: Path) -> None:
    o = out.resolve()
    for bad in (S6, S7, *(S8 / s / n for s in ("gval", "gtrain", "pdev") for n in ("final", "identity")), S8 / "g7", Path("/mnt/ssd2/aimpromptu/ocr/granular/final5"), Path("/mnt/ssd2/aimpromptu/ocr/granular/pval7"), Path("/mnt/ssd2/aimpromptu/ocr/granular/base4"), Path("/mnt/ssd2/aimpromptu/ocr/granular/full"), Path("/mnt/ssd2/aimpromptu/ocr/granular/final4"),
                Path("/mnt/ssd2/aimpromptu/ocr/granular/scene")):
        b = bad.resolve()
        if o == b or b in o.parents:
            raise SystemExit(f"refused: {out} is inside {bad} (shared data)")


def _flag(spec: str) -> None:
    lhs, _, val = spec.partition("=")
    mod, _, attr = lhs.partition(":")
    v: object = val
    if val.lower() in ("true", "false"):
        v = val.lower() == "true"
    else:
        try:
            v = int(val)
        except ValueError:
            try:
                v = float(val)
            except ValueError:
                pass
    setattr(importlib.import_module(mod), attr, v)


def run(set_name: str, name: str, out: Path | None = None, step=None, scenes: Path | None = None, only: set | None = None, rules: bool = False, workers: int = 1) -> dict:
    out = Path(out or OUT / set_name / name)
    _refuse(out)
    t0 = time.time()
    res: dict = {"set": set_name, "name": name, "out": str(out), "base": "scene-8"}
    if step is not None:
        res["step"] = PH.apply_step(set_name, step, out / "scenes", src=scene8_scenes(set_name), only=only)
        res["step"]["info"] = {k: v for k, v in list(res["step"]["info"].items())[:300]}
        sc_root = out / "scenes"
    else:
        sc_root = Path(scenes) if scenes else scene8_scenes(set_name)
    res["scenes"] = str(sc_root)
    t1 = time.time()
    res["read"] = BR.read_set(set_name, sc_root, out / "reader", workers=workers)
    res["read_seconds"] = round(time.time() - t1, 1)
    base = BM.measure_set(set_name, scene8_reader(set_name))
    new = BM.measure_set(set_name, out / "reader")
    cmp_ = BM.compare_with(base, new)
    res.update({"base_measure": BM.clean(base), "new": BM.clean(new), "compare": cmp_})
    md = [f"# {name} on {set_name} (against scene-8)", "", PH.table(base, new, name).replace("| base |", "| scene-8 |"), "",
          f"Crops better {len(cmp_['better'])}, worse {len(cmp_['worse'])} (right before and wrong now: {len(cmp_['crops_broken'])}), fixed: {len(cmp_['crops_fixed'])}.", "",
          "Critical by group, new minus scene-8: " + (", ".join(f"{k} {v:+d}" for k, v in cmp_["d_critical_by_group"].items() if v) or "no change"), ""]
    if "unseen" in new:
        b0, b1 = base["bench"]["all"], new["bench"]["all"]
        md += [f"pdev bench (one row a sample): scene-8 {b0['accuracy']:.4f} / {b0['accuracy (intra-muestra)']:.4f} / {b0['accuracy (notas)']:.4f} / {b0['critical']} -> "
               f"{b1['accuracy']:.4f} / {b1['accuracy (intra-muestra)']:.4f} / {b1['accuracy (notas)']:.4f} / {b1['critical']}", ""]
    if cmp_["worse"]:
        md.append("Worse crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["worse"][:60]))
    if cmp_["better"]:
        md.append("Better crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["better"][:60]))
    if rules:
        from ..rules import run as RR

        mods, skipped = RR.discover()
        r = RR.run_rules(crops_of(set_name), SCENE_SPLIT[set_name], sc_root, out / "reader", mods, set_name)
        RR.write(r, out / "rules", {"set": set_name, "readings": str(out / "reader"), "scenes": str(sc_root), "split": SCENE_SPLIT[set_name], "families": sorted(mods), "skipped": skipped})
        res["rules"] = {"violations": len(r["violations"]), "counts": r["counts"]}
        bp = S8 / set_name / "final" / "rules" / "counts.json"
        bc = json.loads(bp.read_text())["counts"] if bp.is_file() else {}
        md += ["", "Rule violations (scene-8 rules run -> new; a family that scene-8's run did not know shows 0 on the left): "
               + (", ".join(f"{fam}/{rule} {bc.get(fam, {}).get(rule, {}).get('violations', 0)} -> {d['violations']}" for fam, rs in r["counts"].items() for rule, d in rs.items()) or "no rules")]
    res["seconds"] = round(time.time() - t0, 1)
    out.mkdir(parents=True, exist_ok=True)
    (out / "measure.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "measure.md").write_text("\n".join(md) + "\n")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--step", default=None, help="module:function(scene, img) -> scene")
    ap.add_argument("--scenes", default=None, help="a scene root already written (instead of --step)")
    ap.add_argument("--lineas", default=None)
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--set-flag", action="append", default=[], help="module:ATTR=value, set before reading")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--no-reader-flags", action="store_true", help="leave the reader switches of 3B.4.13 off (not scene-8)")
    a = ap.parse_args(argv)
    if not a.no_reader_flags:
        from ..fix.signs import chain as signs

        signs.set_reader_flags(True)
    for f in a.set_flag:
        _flag(f)
    step = PH.load_step(a.step) if a.step else None
    res = run(a.set_name, a.name, Path(a.out) if a.out else None, step, Path(a.scenes) if a.scenes else None, set(a.lineas.split(",")) if a.lineas else None, a.rules, a.workers)
    b, n = res["base_measure"]["all"], res["new"]["all"]
    print(f"[{a.set_name}] {a.name}: critical {b['critical']} -> {n['critical']}, better {len(res['compare']['better'])} worse {len(res['compare']['worse'])}, {res['seconds']} s -> {res['out']}/measure.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
