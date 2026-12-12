"""Step 5 of the final run: every family's rule checks (``lab.granular.rules.run``) on the final readings of gval and pdev -> ``final4/<set>/rules/`` and ``final4/rules.md``.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 20-27 .venv/bin/python -m lab.granular.final4.rules [--stage final]

The scenes are the scene-6 ones (``scene6/<set>/scenes``), the readings ``final4/<set>/<stage>/`` with their ``boxes.json`` (the rendering rules draw the reading with the layout built from the boxes). The table gives
the violations of each rule on the scene-6 reader and on the final reading, per set; the rules of the plan's section 7.1 are named; the crops of ``fix.crops.filter.bad_crops()`` (rule 2) are looked up in both sets.
Every violation left is listed with its crop.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..fix.crops.filter import bad_crops
from ..rules import run as R
from . import OUT, SCENE6, SETS, SPLIT, crops_of, scenes_dir, set_dir

# the rules of the user (plan 08-plan-phase-3B.md section 7.1) and the checks that stand for them
USER_RULES = [
    ("1", "Five parallel staff lines in the línea are a pentagrama of the scene", ["five-lines-pentagrama", "staff-cut-short", "place-staff-cut-short"]),
    ("2", "A crop that cuts a pentagrama or a grupo is listed and left out of every measure", ["(bad_crops: crops of the set in the list)"]),
    ("3", "No nota de adorno without a small head clearly printed; no adorno box on a silencio", ["adorno-on-palo", "adorno-small-head", "adorno-on-silencio"]),
    ("4", "A puntillo belongs to a head of its own pentagrama and size; never drawn over another head", ["puntillo-pentagrama", "puntillo-size", "puntillo-over-head", "puntillo-split-unit", "rendering-puntillo-over-head"]),
    ("5", "A head between two members of a grupo, alone at that x in its pentagrama, belongs to the grupo even with a faint palo", ["grupo-faint-palo", "grupo-shared-palo-no-head"]),
    ("6", "Chords joined by the same líneas gruesas are in one grupo", ["grupo-chord-split", "grupo-chord-second-palo"]),
    ("7", "In the rendering the x order of the columns is the original's and the spans keep its proportions", ["rendering-order", "rendering-position"]),
]


def run_set(set_name: str, stage: str, out: Path | None = None) -> dict:
    mods, skipped = R.discover()
    readings = set_dir(set_name) / stage
    out = Path(out) if out else set_dir(set_name) / "rules" / stage
    res = R.run_rules(crops_of(set_name), SPLIT[set_name], scenes_dir(set_name), readings, mods, set_name)
    R.write(res, out, {"set": set_name, "readings": str(readings), "scenes": str(scenes_dir(set_name)), "split": SPLIT[set_name], "families": sorted(mods), "skipped": skipped, "seconds": 0})
    return res


def counts(res: dict) -> dict[str, dict[str, int]]:
    """{rule: {"violations": n, "crops": n}} flattened over the families (rule names are unique across families)"""
    return {r: d for fam in res["counts"].values() for r, d in fam.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", default="final")
    a = ap.parse_args(argv)
    t0 = time.time()
    results = {}
    for s in SETS:
        results[s] = {"final": run_set(s, a.stage)}
        # the scene-6 reader: the folder the final run starts from
        results[s]["reader"] = run_set(s, "reader")
    rows: dict[str, dict] = {}
    for s in SETS:
        for k in ("reader", "final"):
            for fam, rs in results[s][k]["counts"].items():
                for r, d in rs.items():
                    rows.setdefault(r, {"family": fam})[(s, k)] = d["violations"]
    bad = bad_crops()
    in_sets = {s: sorted(set(crops_of(s)) & bad) for s in SETS}
    L = ["# final4: the rule checks on the final readings", "",
         f"Final readings `final4/<set>/{a.stage}/` (+ `.boxes.json`), scene-6 scenes; scene-6 reader -> final. Crops checked: "
         + ", ".join(f"{s} {results[s]['final']['crops']}" for s in SETS) + f"; {time.time() - t0:.0f} s.", "",
         "| family | rule | gval reader -> final | pdev reader -> final |", "|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (rows[r]["family"], r)):
        d = rows[r]
        L.append(f"| {d['family']} | {r} | " + " | ".join(f"{d.get((s, 'reader'), 0)} -> {d.get((s, 'final'), 0)}" for s in SETS) + " |")
    L += ["", "## The user's rules (plan 7.1)", "", "| # | rule | checks | gval | pdev |", "|---|---|---|---|---|"]
    for n, text, names in USER_RULES:
        if n == "2":
            L.append(f"| 2 | {text} | `bad_crops()` ({len(bad)} crops in all) | {len(in_sets['gval'])} | {len(in_sets['pdev'])} |")
            continue
        cells = []
        for s in SETS:
            tot = sum(rows.get(r, {}).get((s, "final"), 0) for r in names)
            cells.append(str(tot))
        L.append(f"| {n} | {text} | " + ", ".join(f"`{r}`" for r in names) + " | " + " | ".join(cells) + " |")
    L += ["", "## Violations left on the final readings", ""]
    left = 0
    for s in SETS:
        for v in results[s]["final"]["violations"]:
            left += 1
            L.append(f"- {s} `{v['crop']}` **{v['rule']}**: {v.get('detail', '')}")
    if not left:
        L.append("none")
    for s in SETS:
        for fam, c, tb in results[s]["final"]["errors"]:
            L.append(f"\n{s} {fam} {c}: the check raised:\n```\n{tb[-400:]}\n```")
        if results[s]["final"]["missing"]:
            L.append(f"\n{s}: crops without scene or reading: {results[s]['final']['missing'][:5]}")
    L.append("")
    (OUT / "rules.md").write_text("\n".join(L))
    (OUT / "rules.json").write_text(json.dumps({"rows": {r: {"family": d["family"], **{f"{s}-{k}": d.get((s, k), 0) for s in SETS for k in ("reader", "final")}} for r, d in rows.items()},
                                                 "bad_crops_in_sets": in_sets, "violations": {s: results[s]["final"]["violations"] for s in SETS}}, indent=1, ensure_ascii=False, default=str))
    print((OUT / "rules.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
