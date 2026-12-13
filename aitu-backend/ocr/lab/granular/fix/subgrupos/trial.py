"""3B.4.8 trial of the own-beams step on the scene-6 scenes of a set, measured against the scene-6 reader.

    cd aitu-backend/ocr && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=. taskset -c 18-21 ../.venv/bin/python -m lab.granular.fix.subgrupos.trial --set gval --name t1 [--off] [--rules] [--lineas a,b] [--full]
        [--min-others N] [--share F] [--thin F] [--t-min F] [--t-max F] [--skip-small] [--skip-zoomed] [--no-up] [--no-down] [--cfg key=val,key=val]

The step (``step.apply``) goes on every línea scene of ``scene6/<set>/scenes`` (or only ``--lineas``); the result is written to ``fix/subgrupos/trials/<set>-<name>/{scenes,reader}`` (never into the shared
roots). Only the crops of the líneas the step changed are read again, the others are copied from the scene-6 reader (``--full``: every crop is read, to prove that the reader is deterministic).
``--off`` runs the step with the switch off. Measured against the scene-6 reader (measured again from its files): accuracy / intra / notas, critical, crops better / worse (names), the pdev bench, the mixed
grupos (``rows.py``), the changes made, the time per línea; ``--rules``: the rule checks of every family on the new readings beside the scene-6 counts (``scene6/<set>/rules/counts.json``; this family's
rules on the scene-6 readings too). ``measure.md`` and ``measure.json`` go to the trial folder.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
import sys
import time
from pathlib import Path

from ... import base4 as B
from ...base4 import measure as BM
from ...base4 import posthoc as PH
from ...base4 import read as BR
from . import rows as ROWS
from . import step as ST

S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/subgrupos/trials")


def cfg_from(a) -> ST.Cfg:
    kw = {}
    for k in ("min_others", "share", "thin", "t_min", "t_max"):
        v = getattr(a, k, None)
        if v is not None:
            kw[k] = v
    if getattr(a, "skip_small", False):
        kw["skip_small"] = True
    if getattr(a, "skip_zoomed", False):
        kw["skip_zoomed"] = True
    if getattr(a, "no_up", False):
        kw["up"] = False
    if getattr(a, "no_down", False):
        kw["down"] = False
    for kv in (getattr(a, "cfg", None) or "").split(","):
        if kv:
            k, v = kv.split("=")
            kw[k] = None if v == "None" else (v == "True" if v in ("True", "False") else float(v))
            if k in ("min_samples", "min_others", "min_cols"):
                kw[k] = int(float(v))
    return dataclasses.replace(ST.CFG, **kw)


def run(set_name: str, name: str, off: bool = False, rules: bool = False, lineas: set | None = None, full: bool = False, cfg: ST.Cfg | None = None, workers: int = 1) -> dict:
    out = OUT / f"{set_name}-{name}"
    PH._refuse(out, set_name)
    src = S6 / set_name / "scenes"
    base_reader = S6 / set_name / "reader"
    split = B.SCENE_SPLIT[set_name]
    cfg = cfg or ST.CFG
    t0 = time.time()
    times: list = []

    def step(scene, img):
        t = time.time()
        r = ST.apply(scene, img, on=not off, cfg=cfg)
        times.append(time.time() - t)
        return r

    res: dict = {"set": set_name, "name": name, "out": str(out), "off": off, "cfg": dataclasses.asdict(cfg)}
    st = PH.apply_step(set_name, step, out / "scenes", src=src, only=lineas)
    res["step"] = {"lineas": st["lineas"], "changed_lineas": st["changed"], "changes": sum(v.get("changes", 0) for v in st["info"].values()),
                   "seconds_per_linea": round(sum(times) / max(1, len(times)), 4), "lineas_stepped": len(times)}
    # the crops to read again: those of a changed línea (--full: all)
    idx = json.loads((src / f"index-{split}.json").read_text())
    changed = {n for n, v in st["info"].items() if v.get("changes")}
    crops_all = B.crops_of(set_name)
    todo = [c for c in crops_all if full or idx["crops"].get(c, {}).get("linea") in changed]
    rd = out / "reader"
    rd.mkdir(parents=True, exist_ok=True)
    for c in crops_all:
        if c in todo:
            continue
        for ext in (".ann", ".boxes.json"):
            f = base_reader / f"{c}{ext}"
            if f.exists():
                shutil.copyfile(f, rd / f"{c}{ext}")
    res["read"] = BR.read_set(set_name, out / "scenes", rd, todo, workers) if todo else {"read": 0, "read_errors": 0, "missing_scenes": 0}
    res["read"]["crops_read"] = len(todo)
    base = BM.measure_set(set_name, base_reader)
    new = BM.measure_set(set_name, rd)
    cmp_ = BM.compare_with(base, new)
    res.update({"base": BM.clean(base), "new": BM.clean(new), "compare": cmp_})
    res["identical_to_base_readings"] = all((rd / f"{c}.ann").read_bytes() == (base_reader / f"{c}.ann").read_bytes() for c in crops_all if (base_reader / f"{c}.ann").exists())
    mb, _, _ = ROWS.analyse(set_name, base_reader)
    mn, _, _ = ROWS.analyse(set_name, rd)
    keys = ("mixed:figure", "mixed:missing", "mixed:heads", "plain:figure", "plain:missing", "nogrupo:figure", "nogrupo:missing")
    res["mixed"] = {"base": {k: mb.get(k, 0) for k in keys}, "new": {k: mn.get(k, 0) for k in keys}}
    md = [f"# {name} on {set_name} (against scene-6{', step OFF' if off else ''})", "", PH.table(base, new, name), "",
          f"Crops better {len(cmp_['better'])}, worse {len(cmp_['worse'])} (right before and wrong now: {len(cmp_['crops_broken'])}), fixed: {len(cmp_['crops_fixed'])}. Readings equal to scene-6's: {res['identical_to_base_readings']}.", "",
          f"Step: {res['step']['changes']} changes in {res['step']['changed_lineas']} of {res['step']['lineas']} líneas; {res['step']['seconds_per_linea'] * 1000:.1f} ms per línea; {len(todo)} crops read again.", "",
          "Mixed grupos / figure rows (scene-6 -> new): " + ", ".join(f"{k} {res['mixed']['base'][k]} -> {res['mixed']['new'][k]}" for k in keys), "",
          "Critical by group, new minus scene-6: " + (", ".join(f"{k} {v:+d}" for k, v in cmp_["d_critical_by_group"].items() if v) or "no change"), "", f"cfg: {dataclasses.asdict(cfg)}", ""]
    if "unseen" in new:
        md.append("Bench (one row a sample), scene-6 -> new:\n\n| crops | scene-6 accuracy / intra / notas / critical | new |\n|---|---|---|")
        for k in ("all", "unseen", "seen"):
            b0, b1 = base["bench"][k], new["bench"][k]
            md.append(f"| {k} | {b0['accuracy']:.4f} / {b0['accuracy (intra-muestra)']:.4f} / {b0['accuracy (notas)']:.4f} / {b0['critical']} | {b1['accuracy']:.4f} / {b1['accuracy (intra-muestra)']:.4f} / {b1['accuracy (notas)']:.4f} / {b1['critical']} |")
        md.append("")
    if cmp_["worse"]:
        md.append("Worse crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["worse"]))
    if cmp_["better"]:
        md.append("Better crops: " + ", ".join(f"{c} ({base['all']['per_crop_critical'][c]}->{new['all']['per_crop_critical'][c]})" for c in cmp_["better"]))
    ch = []
    for n_, v in sorted(st["info"].items()):
        if v.get("changes"):
            sc = json.loads((out / "scenes" / f"lineas-{split}" / f"{n_}.json").read_text())
            ch += [dict(c, linea=n_) for c in sc["params"]["subgrupos"]["changes"]]
    res["changes"] = ch
    res["polys"] = {"added": sum(len(c.get("polys_added", [])) for c in ch), "removed": sum(len(c.get("polys_removed", [])) for c in ch), "removed_why": {w: sum(1 for c in ch for q in c.get("polys_removed", []) if q["why"] == w) for w in ("staff-line", "no-ink")}}
    md.append(f"\nPolys made to agree with the changed sides: {res['polys']['added']} stubs added, {res['polys']['removed']} removed ({res['polys']['removed_why']}).")
    (out / "changes.json").write_text(json.dumps(ch, indent=1))
    if rules:
        from ...rules import run as RR

        mods, skipped = RR.discover()
        r = RR.run_rules(crops_all, split, out / "scenes", rd, mods, set_name)
        RR.write(r, out / "rules", {"set": set_name, "readings": str(rd), "scenes": str(out / "scenes"), "split": split, "families": sorted(mods), "skipped": skipped})
        fresh = OUT.parent / f"rules-scene6-{set_name}" / "counts.json"  # every family's rules on the scene-6 readings themselves (``rules.run --set ... --out``), written by the same code as the new counts
        if fresh.is_file():
            bc = json.loads(fresh.read_text())["counts"]
        else:
            rb = RR.run_rules(crops_all, split, src, base_reader, mods, set_name)
            bc = rb["counts"]
        res["rules"] = {"new": r["counts"], "base": bc, "errors": len(r["errors"])}
        rows = [(fam, rule, bc.get(fam, {}).get(rule, {}).get("violations", 0), d["violations"]) for fam, rs in r["counts"].items() for rule, d in rs.items()]
        md += ["", "Rule violations (scene-6 fresh base -> new), rules with a violation in either:", ""] + [f"- {fam}/{rule} {a} -> {b}" for fam, rule, a, b in rows if a or b]
        if r["errors"]:
            md.append(f"{len(r['errors'])} rule errors (see rules/errors.txt)")
    res["seconds"] = round(time.time() - t0, 1)
    (out / "measure.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "measure.md").write_text("\n".join(md) + "\n")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=B.SETS, dest="set_name")
    ap.add_argument("--name", required=True)
    ap.add_argument("--off", action="store_true", help="the switch off: the scenes must equal scene-6's")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--lineas", default=None)
    ap.add_argument("--full", action="store_true", help="read every crop again (default: only the crops of the changed líneas)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--min-others", type=int, dest="min_others")
    ap.add_argument("--share", type=float)
    ap.add_argument("--thin", type=float)
    ap.add_argument("--t-min", type=float, dest="t_min")
    ap.add_argument("--t-max", type=float, dest="t_max")
    ap.add_argument("--skip-small", action="store_true")
    ap.add_argument("--skip-zoomed", action="store_true")
    ap.add_argument("--no-up", action="store_true")
    ap.add_argument("--no-down", action="store_true")
    ap.add_argument("--cfg", default=None, help="any Cfg field: key=value,key=value (None, True, False, numbers)")
    a = ap.parse_args(argv)
    r = run(a.set_name, a.name, a.off, a.rules, set(a.lineas.split(",")) if a.lineas else None, a.full, cfg_from(a), a.workers)
    print((Path(r["out"]) / "measure.md").read_text())
    print(f"({r['seconds']} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
