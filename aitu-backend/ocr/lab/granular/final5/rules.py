"""The rule checks (``lab.granular.rules.run``) on the readings of a final5 run: the reader and the final -> ``final5/<set>/<name>/rules/<stage>/`` and ``final5/<set>/<name>/rules.md``.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 24-29 .venv/bin/python -m lab.granular.final5.rules --set gval --set pdev --name scene6 [--stage final]

The scenes are those of the run (``stages.json``: ``scenes``), the readings ``final5/<set>/<name>/<stage>/`` with their ``boxes.json``. ``choose.py`` reads the reader's ``rules/reader/violations.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..final4.rules import USER_RULES
from ..fix.crops.filter import bad_crops
from ..rules import run as R
from . import SETS, SPLIT, check_set, crops_of, run_dir


def run_stage(set_name: str, name: str, stage: str, scenes: Path | None = None, reuse: bool = False) -> dict:
    d = run_dir(set_name, name)
    if reuse and (d / "rules" / stage / "counts.json").is_file():  # the files of an earlier run of the same readings
        c = json.loads((d / "rules" / stage / "counts.json").read_text())
        viol = [json.loads(x) for x in (d / "rules" / stage / "violations.jsonl").read_text().splitlines() if x.strip()]
        return {"violations": viol, "counts": c["counts"], "errors": [], "missing": [], "crops": c["crops_checked"]}
    scenes = Path(scenes) if scenes else Path(json.loads((d / "stages.json").read_text())["scenes"])
    mods, skipped = R.discover()
    res = R.run_rules(crops_of(set_name), SPLIT[set_name], scenes, d / stage, mods, set_name)
    R.write(res, d / "rules" / stage, {"set": set_name, "readings": str(d / stage), "scenes": str(scenes), "split": SPLIT[set_name], "families": sorted(mods), "skipped": skipped, "seconds": 0})
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", action="append", required=True, dest="sets")
    ap.add_argument("--name", required=True)
    ap.add_argument("--stage", default="final")
    ap.add_argument("--reuse", action="store_true", help="read the rule files already written for a stage instead of running the rules again")
    a = ap.parse_args(argv)
    for s in a.sets:
        check_set(s)
        res = {k: run_stage(s, a.name, k, reuse=a.reuse) for k in dict.fromkeys(("reader", a.stage))}
        rows: dict = {}
        for k, r in res.items():
            for fam, rs in r["counts"].items():
                for rule, c in rs.items():
                    rows.setdefault(rule, {"family": fam})[k] = c["violations"]
        bad = sorted(set(crops_of(s)) & bad_crops())
        L = [f"# final5 {s} / {a.name}: rule checks, reader -> {a.stage}", "", f"{res[a.stage]['crops']} crops checked; crops of `bad_crops()` in the set: {len(bad)}.", "", f"| family | rule | reader | {a.stage} |", "|---|---|---|---|"]
        for rule in sorted(rows, key=lambda r: (rows[r]["family"], r)):
            L.append(f"| {rows[rule]['family']} | {rule} | {rows[rule].get('reader', 0)} | {rows[rule].get(a.stage, 0)} |")
        L += ["", "## The user's rules (plan 7.1), violations on the final", "", "| # | rule | checks | count |", "|---|---|---|---|"]
        for n_, text_, names in USER_RULES:
            if n_ == "2":
                L.append(f"| 2 | {text_} | `bad_crops()` | {len(bad)} |")
            else:
                L.append(f"| {n_} | {text_} | " + ", ".join(f"`{r}`" for r in names) + f" | {sum(rows.get(r, {}).get(a.stage, 0) for r in names)} |")
        L += ["", f"## Violations left on `{a.stage}`", ""]
        v = res[a.stage]["violations"]
        L += [f"- `{x['crop']}` **{x['rule']}**: {x.get('detail', '')}" for x in v] or ["none"]
        for k, r in res.items():
            for fam, c, tb in r["errors"]:
                L.append(f"\n{k} {fam} {c}: the check raised:\n```\n{tb[-300:]}\n```")
        (run_dir(s, a.name) / "rules.md").write_text("\n".join(L) + "\n")
        print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
