"""Runner of 3B.4.9 (notas de adorno with zoom): a post hoc step measured against **scene-6** (the reader-only base of this round), not against base4.

    cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m lab.granular.fix.adornos.zrun --set gval|gtrain|pdev --name N \
        [--step module:function] [--lineas a,b] [--rules] [--workers 1] [--root DIR]

``--step module:function``: ``function(scene, img) -> scene`` or ``(scene, info)`` (as ``base4.posthoc``); applied to the scene-6 scenes of the set
(``scene6/<set>/scenes``); ``--lineas``: only those líneas go through the step, the others are copied (and their crops are not read again: their scene is the scene-6 one, so their
readings are copied from ``scene6/<set>/reader``). Without ``--step``: the identity (``zrun:identity``).

Written to ``<root>/<set>/<name>/`` (``--root`` default ``/mnt/ssd2/aimpromptu/ocr/granular/fix/adornozoom/trials``; never inside ``scene6/``, ``base4/``, ``scene/``, ``full/``, ``final4/``):

    scenes/ reader/ rules/        the scene root of the result, the readings, the rule checks (``--rules``: every family, counts beside scene-6's ``rules/counts.json``)
    measure.md, measure.json      the measure of scene-6's readings and of the new ones, the delta, the crops better / worse, the family "notas de adorno" (``zoomfam``) before -> after,
                                  the readings equal to scene-6's byte for byte, the rule counts, the time of the step

Time: ``seconds`` of the step per línea = the wall time around each call (``wall``) and, when the step's info (its second return value) holds ``seconds``, that number (``info``). A línea where the
step "ran" = its info is not empty (or ``info["ran"]`` is true when the step sets it).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from ...base4 import SCENE_SPLIT, SETS, crops_of
from ...base4 import measure as BM
from ...base4 import posthoc as PH
from ...base4 import read as BR
from . import zoomfam as ZF

SCENE6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
DEFAULT_ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/adornozoom/trials")
FORBIDDEN = ("scene6", "base4", "scene", "full", "final4")


def identity(scene: dict, img=None):
    """the step that changes nothing (the check of the runner: its readings must equal scene-6's byte for byte)"""
    return scene, {}


def _refuse(out: Path) -> None:
    parts = set(Path(out).resolve().parts)
    bad = [p for p in FORBIDDEN if p in parts]
    if bad:
        raise SystemExit(f"refused: {out} is inside a folder named {bad}: scene-6, the base and the shared roots are never written by a trial")


class Timed:
    """wraps a step: wall time and info of every call, in call order (apply_step calls it once per línea of ``names``, in order)"""

    def __init__(self, step, names: list[str]):
        self.step, self.names, self.rows = step, list(names), []

    def __call__(self, scene, img):
        t0 = time.perf_counter()
        r = self.step(scene, img)
        wall = time.perf_counter() - t0
        new, info = r if isinstance(r, tuple) else (r, None)
        i = len(self.rows)
        self.rows.append({"linea": self.names[i] if i < len(self.names) else f"#{i}", "wall": wall, "info": info})
        return new, info

    def summary(self) -> dict:
        def ran(r):
            i = r["info"]
            if isinstance(i, dict) and "ran" in i:
                return bool(i["ran"])
            return bool(i)

        def secs(r):
            i = r["info"]
            return float(i["seconds"]) if isinstance(i, dict) and isinstance(i.get("seconds"), (int, float)) else None

        rs = self.rows
        ran_rows = [r for r in rs if ran(r)]

        def mean(xs):
            xs = list(xs)
            return round(sum(xs) / len(xs), 4) if xs else None

        info_all = [secs(r) for r in rs if secs(r) is not None]
        info_ran = [secs(r) for r in ran_rows if secs(r) is not None]
        return {"lineas_stepped": len(rs), "lineas_ran": len(ran_rows),
                "wall_total_s": round(sum(r["wall"] for r in rs), 2), "wall_mean_all_s": mean(r["wall"] for r in rs), "wall_mean_ran_s": mean(r["wall"] for r in ran_rows),
                "info_seconds_mean_all_s": mean(info_all), "info_seconds_mean_ran_s": mean(info_ran), "info_seconds_n": len(info_all),
                "per_linea": {r["linea"]: {"wall": round(r["wall"], 4), "ran": ran(r), "info_seconds": secs(r)} for r in rs}}


def _same_readings(a: Path, b: Path, crops: list[str]) -> dict:
    same, diff, missing = 0, [], []
    for c in crops:
        for ext in (".ann", ".boxes.json"):
            fa, fb = a / f"{c}{ext}", b / f"{c}{ext}"
            if fa.is_file() != fb.is_file():
                missing.append(f"{c}{ext}")
            elif fa.is_file():
                if fa.read_bytes() == fb.read_bytes():
                    same += 1
                else:
                    diff.append(f"{c}{ext}")
    return {"files_equal": same, "files_different": len(diff), "files_missing_on_one_side": len(missing), "different": diff[:50], "missing": missing[:50]}


def _fam_compare(before: list[dict], after: list[dict]) -> dict:
    from collections import Counter

    ca = Counter(r["crop"] for r in after if r["severity"] == "critical")
    cb = Counter(r["crop"] for r in before if r["severity"] == "critical")
    better = sorted(k for k in set(ca) | set(cb) if ca[k] < cb[k])
    worse = sorted(k for k in set(ca) | set(cb) if ca[k] > cb[k])
    return {"before": ZF.summary(before), "after": ZF.summary(after), "better": {k: [cb[k], ca[k]] for k in better}, "worse": {k: [cb[k], ca[k]] for k in worse}}


def run(set_name: str, name: str, step=None, only: set | None = None, rules: bool = False, workers: int = 1, root: Path | None = None, scene6: Path | None = None) -> dict:
    scene6 = Path(scene6 or SCENE6)
    out = Path(root or DEFAULT_ROOT) / set_name / name
    _refuse(out)
    s6_scenes, s6_reader = scene6 / set_name / "scenes", scene6 / set_name / "reader"
    split = SCENE_SPLIT[set_name]
    t0 = time.time()
    res: dict = {"set": set_name, "name": name, "out": str(out), "base": "scene-6", "base_scenes": str(s6_scenes), "base_reader": str(s6_reader)}
    idx = json.loads((s6_scenes / f"index-{split}.json").read_text())
    names = [n for n in idx["lineas"] if only is None or n in only]
    if only is not None and set(names) != set(only):
        raise SystemExit(f"--lineas: not in the scenes of {set_name}: {sorted(set(only) - set(names))}")
    timed = Timed(step or identity, names)
    res["step"] = PH.apply_step(set_name, timed, out / "scenes", src=s6_scenes, only=only)
    res["step"].pop("info", None)
    res["step"]["infos"] = {r["linea"]: r["info"] for r in timed.rows if r["info"]}
    res["timing"] = timed.summary()
    crops = crops_of(set_name)
    reader = out / "reader"
    if only is None:
        res["read"] = BR.read_set(set_name, out / "scenes", reader, workers=workers)
        copied = 0
    else:
        mine = [c for c in crops if idx["crops"].get(c, {}).get("linea") in only]
        res["read"] = BR.read_set(set_name, out / "scenes", reader, crops=mine, workers=workers)
        copied = 0
        for c in crops:
            if c in mine:
                continue
            for ext in (".ann", ".boxes.json"):
                f = s6_reader / f"{c}{ext}"
                if f.is_file():
                    reader.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(f, reader / f"{c}{ext}")
                    copied += (ext == ".ann")
    res["readings_copied_from_scene6"] = copied
    base = BM.measure_set(set_name, s6_reader)
    new = BM.measure_set(set_name, reader)
    cmp_ = BM.compare_with(base, new)
    res.update({"scene6": BM.clean(base), "new": BM.clean(new), "compare": cmp_})
    res["same_readings"] = _same_readings(s6_reader, reader, crops)
    fb, fa = ZF.family(s6_reader), ZF.family(reader)
    res["family"] = _fam_compare(fb, fa)
    pcb, pca = base["all"]["per_crop_critical"], new["all"]["per_crop_critical"]

    md = [f"# {name} on {set_name} (against scene-6)", "", PH.table(base, new, name).replace("| base |", "| scene-6 |"), "",
          f"Crops better {len(cmp_['better'])}, worse {len(cmp_['worse'])} (of which right before and wrong now: {len(cmp_['crops_broken'])}), fixed (wrong before, right now): {len(cmp_['crops_fixed'])}.", "",
          "Critical by group, new minus scene-6: " + (", ".join(f"{k} {v:+d}" for k, v in cmp_["d_critical_by_group"].items() if v) or "no change"), "",
          f"Readings against scene-6's, byte for byte: {res['same_readings']['files_equal']} files equal, {res['same_readings']['files_different']} different, {res['same_readings']['files_missing_on_one_side']} missing on one side"
          + (f" (the {copied} readings of the líneas that did not go through the step were copied from scene-6)" if only is not None else "") + ".", ""]
    if "unseen" in new:
        for k in ("seen", "unseen"):
            md += [f"pdev {k} crops:", "", PH.table({"all": base[k]}, {"all": new[k]}, name).replace("| base |", "| scene-6 |"), ""]
        md += ["Bench (one row a sample), scene-6 -> new:", "", "| crops | scene-6 accuracy / intra / notas / critical | new accuracy / intra / notas / critical |", "|---|---|---|"]
        for k in ("all", "unseen", "seen"):
            b0, b1 = base["bench"][k], new["bench"][k]
            md.append(f"| {k} | {b0['accuracy']:.4f} / {b0['accuracy (intra-muestra)']:.4f} / {b0['accuracy (notas)']:.4f} / {b0['critical']} | {b1['accuracy']:.4f} / {b1['accuracy (intra-muestra)']:.4f} / {b1['accuracy (notas)']:.4f} / {b1['critical']} |")
        md.append("")
    f = res["family"]
    md += ["Family notas de adorno with zoom (critical rows of a truth or read head of a nota de adorno), scene-6 -> new:", "",
           f"- critical {f['before']['critical']} -> {f['after']['critical']}; crops with one {f['before']['crops']} -> {f['after']['crops']}; adorno-figure (minor) {f['before']['adorno_figure_minor']} -> {f['after']['adorno_figure_minor']}",
           f"- by class: scene-6 {json.dumps(f['before']['by_class'])}; new {json.dumps(f['after']['by_class'])}",
           f"- crops better on the family {len(f['better'])}: " + (", ".join(f"{c} ({a}->{b})" for c, (a, b) in f["better"].items()) or "none"),
           f"- crops worse on the family {len(f['worse'])}: " + (", ".join(f"{c} ({a}->{b})" for c, (a, b) in f["worse"].items()) or "none"), ""]
    if cmp_["worse"]:
        md.append("Worse crops (all critical rows): " + ", ".join(f"{c} ({pcb[c]}->{pca.get(c, 0)})" for c in cmp_["worse"]))
    if cmp_["better"]:
        md.append("Better crops (all critical rows): " + ", ".join(f"{c} ({pcb[c]}->{pca.get(c, 0)})" for c in cmp_["better"]))
    t = res["timing"]
    md += ["", f"Time of the step: {t['lineas_stepped']} líneas through it, {t['lineas_ran']} where its info says it ran; wall total {t['wall_total_s']} s, mean per línea {t['wall_mean_all_s']} s (all) / {t['wall_mean_ran_s']} s (ran)"
           + (f"; info `seconds` mean {t['info_seconds_mean_all_s']} s (all, {t['info_seconds_n']} with it) / {t['info_seconds_mean_ran_s']} s (ran)" if t["info_seconds_n"] else "; the step's info holds no `seconds`") + "."]
    if rules:
        md += _rules_md(res, set_name, out, scene6, split, crops)
    res["seconds"] = round(time.time() - t0, 1)
    (out / "measure.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "measure.md").write_text("\n".join(md) + "\n")
    return res


def _rules_md(res: dict, set_name: str, out: Path, scene6: Path, split: str, crops: list[str]) -> list[str]:
    from ...rules import run as RR

    mods, skipped = RR.discover()
    r = RR.run_rules(crops, split, out / "scenes", out / "reader", mods, set_name)
    RR.write(r, out / "rules", {"set": set_name, "readings": str(out / "reader"), "scenes": str(out / "scenes"), "split": split, "families": sorted(mods), "skipped": skipped})
    bp = scene6 / set_name / "rules" / "counts.json"
    bc = json.loads(bp.read_text())["counts"] if bp.is_file() else {}
    rows, missing = [], []
    for fam, rs in r["counts"].items():
        for rule, d in rs.items():
            b = bc.get(fam, {}).get(rule)
            if b is None:
                missing.append(f"{fam}/{rule}")
            rows.append({"family": fam, "rule": rule, "scene6": None if b is None else b["violations"], "new": d["violations"], "crops": d["crops"]})
    res["rules"] = {"violations": len(r["violations"]), "rows": rows, "errors": len(r["errors"]), "skipped": skipped, "missing_in_scene6": missing}
    md = ["", "Rule checks on the new readings (violations, scene-6 -> new; all families):", "", "| family | rule | scene-6 | new | crops |", "|---|---|---|---|---|"]
    md += [f"| {x['family']} | {x['rule']} | {'-' if x['scene6'] is None else x['scene6']} | {x['new']} | {x['crops']} |" for x in rows]
    md.append("")
    md.append(f"{len(r['violations'])} violations in all; {len(r['errors'])} crops where a check raised.")
    if missing:
        md.append(f"Note: scene-6's counts (`{bp}`) were made before the rule(s) {', '.join(missing)} existed: shown as `-`.")
    return md


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=SETS, dest="set_name")
    ap.add_argument("--name", required=True)
    ap.add_argument("--step", default=None, help="module:function(scene, img) -> scene or (scene, info); default: the identity")
    ap.add_argument("--lineas", default=None, help="comma separated línea names: only these go through the step")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    a = ap.parse_args(argv)
    r = run(a.set_name, a.name, PH.load_step(a.step) if a.step else None, set(a.lineas.split(",")) if a.lineas else None, a.rules, a.workers, Path(a.root))
    print((Path(r["out"]) / "measure.md").read_text())
    print(f"({r['seconds']} s; {r['read']['read']} crops read, {r['read']['read_errors']} errors, {r['read']['missing_scenes']} without a scene)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
