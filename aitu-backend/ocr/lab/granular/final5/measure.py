"""Measure the stages of a final5 run (``final5/<set>/<name>/``) against the truth of the tuning set: per crop accuracy / intra / notas, critical rows (by kind), crops better / worse than the reader, pdev's bench.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 24-29 .venv/bin/python -m lab.granular.final5.measure --set gval --name scene6 [--set pdev ...]

Writes ``final5/<set>/<name>/measure.{json,md}``; also the checker's corrections (each alone against the truth: fix / break / none) by kind and by guard, and the stale crops.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS

from ..base4 import measure as BM
from . import SETS, check_set, run_dir

ROWS = (("reader", "reader"), ("nochecker", "reader + same-head (no checker)"), ("checker", "checker c + place guard"), ("checker+subgrupos", "+ subgrupos guard"),
        ("final-off", "final, subgrupos guard off"), ("final-on", "final, subgrupos guard on"))


def measure_folders(set_name: str, folders: dict[str, Path], base: str = "reader") -> dict:
    res = {k: BM.measure_set(set_name, f) for k, f in folders.items()}
    out = {}
    for k, r in res.items():
        a = r["all"]
        row = {"folder": str(folders[k]), "accuracy": a["global"][ACCURACY], "intra": a["global"][INTRA], "notas": a["global"][NOTAS], "critical": a["critical"], "crops": a["crops"], "crops_right": a["crops_right"],
               "crops_with_critical": a["crops_with_critical"], "critical_by_group": a["critical_by_group"], "critical_by_kind": a["critical_by_kind"], "missing_readings": r["missing_readings"]}
        if "bench" in r:
            row["bench"] = {"accuracy": r["bench"]["all"][ACCURACY], "intra": r["bench"]["all"][INTRA], "notas": r["bench"]["all"][NOTAS], "critical": r["bench"]["all"]["critical"], "samples": r["bench"]["all"]["samples"]}
        if k != base:
            c = BM.compare_with(res[base], r)
            row["vs_reader"] = {"better": c["better"], "worse": c["worse"]}
        out[k] = row
    return out


def measure_run(set_name: str, name: str) -> dict:
    base = run_dir(set_name, name)
    folders = {k: base / k for k, _ in ROWS}
    folders["final"] = base / "final"
    st = json.loads((base / "stages.json").read_text())
    m = {"set": set_name, "name": name, "rows": measure_folders(set_name, folders), "stale": st["stale"], "no_answer": st["no_answer"], "subgrupos_guard": st["subgrupos_guard"]}
    eff: dict = {}
    for rec in st["per_crop"].values():
        for c in rec["corrections"]:
            if not c["kept_op"]:
                key = "sign (dropped by the policy)" if c["op"] == "sign" else f"{c['op']} (dropped)"
            elif c["place_refused"]:
                key = "refused by the place guard"
            elif c["sub_refused"]:
                key = "refused by the subgrupos guard"
            else:
                key = "applied"
            eff.setdefault(key, {}).setdefault(c["op"], {"fix": 0, "break": 0, "none": 0, "refused": 0})[c["effect"]] += 1
    m["corrections"] = eff
    return m


def markdown(m: dict) -> str:
    rows = m["rows"]
    L = [f"# final5 {m['set']} / {m['name']}: {rows['reader']['crops']} crops, subgrupos guard {'on' if m['subgrupos_guard'] else 'off'}", "",
         f"Stale crops (the stored answer does not fit the reading; no checker for them): {len(m['stale'])}" + (": " + ", ".join(f"`{c}` ({w})" for c, w in m['stale'].items()) if m['stale'] else "") +
         f"; crops with no stored answer: {len(m['no_answer'])}.", "",
         "| stage | accuracy | intra-muestra | notas | critical | crops right | with critical | better / worse vs reader |", "|---|---|---|---|---|---|---|---|"]
    labels = dict(ROWS, final="final (the switch)")
    for k, r in rows.items():
        vr = r.get("vs_reader")
        L.append(f"| {labels[k]} | {r['accuracy']:.4f} | {r['intra']:.4f} | {r['notas']:.4f} | {r['critical']} | {r['crops_right']} | {r['crops_with_critical']} | {'%d / %d' % (len(vr['better']), len(vr['worse'])) if vr else ''} |")
    if any("bench" in r for r in rows.values()):
        L += ["", "Bench (one row a sample):", "", "| stage | accuracy | intra | notas | critical | samples |", "|---|---|---|---|---|---|"]
        for k, r in rows.items():
            b = r.get("bench")
            if b:
                L.append(f"| {labels[k]} | {b['accuracy']:.4f} | {b['intra']:.4f} | {b['notas']:.4f} | {b['critical']} | {b['samples']} |")
    groups = sorted({g for r in rows.values() for g in r["critical_by_group"]})
    L += ["", "Critical rows by kind:", "", "| stage | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for k, r in rows.items():
        L.append(f"| {labels[k]} | " + " | ".join(str(r["critical_by_group"].get(g, 0)) for g in groups) + " |")
    L += ["", "The checker's corrections of the non-stale crops, each applied alone and scored against the truth (fix / break / none / refused by apply):", "", "| class | op | fix | break | none | refused |", "|---|---|---|---|---|---|"]
    for key, ops in sorted(m["corrections"].items()):
        for op, e in sorted(ops.items()):
            L.append(f"| {key} | {op} | {e['fix']} | {e['break']} | {e['none']} | {e['refused']} |")
    for k in ("final-off", "final-on"):
        vr = rows[k]["vs_reader"]
        if vr["worse"]:
            L.append(f"\n- {labels[k]}: crops worse than the reader: " + ", ".join(f"`{x}`" for x in vr["worse"]))
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", action="append", required=True, dest="sets")
    ap.add_argument("--name", required=True)
    a = ap.parse_args(argv)
    for s in a.sets:
        check_set(s)
        m = measure_run(s, a.name)
        d = run_dir(s, a.name)
        (d / "measure.json").write_text(json.dumps(m, indent=1, ensure_ascii=False))
        (d / "measure.md").write_text(markdown(m))
        print(markdown(m))
    return 0


if __name__ == "__main__":
    sys.exit(main())
