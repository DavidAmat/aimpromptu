"""Simulate the checker's budget offline (no LLM call): the STORED answers applied only to the crops ``choose.py`` picks, measured against the truth of gval / pdev.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 24-29 .venv/bin/python -m lab.granular.final5.budget --set gval --set pdev --name scene6 [--n 25 --n 50 --n 75]

Needs ``final5/<set>/<name>/`` made by ``stages`` (the stages ``nochecker`` and ``final-on`` / ``final-off``) and the rules on the reader (``rules.py``: ``rules/reader/violations.jsonl``). For each N: the chosen crops
take the ``final`` stage (checker + guards + same-head), every other crop the reader + same-head fix. Rows: no checker, checker on all crops, the chosen crops at each N, and two references that read the truth
(never a way to choose): the BEST N crops (largest gain of the checker) and the mean of 200 random draws of N crops. The share of the checker's applied fixes and breaks that fall in the chosen crops.
N is given for pdev (``--n``); for another set it is also scaled by its size against pdev's (gval 190 / 133).
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from pathlib import Path

from ..base4 import measure as BM
from . import SETS, check_set, crops_of, run_dir
from . import choose as CH
from .measure import measure_folders

PDEV_SIZE = 133


def compose(base: Path, chosen: set[str], out: Path, crops: list[str], with_checker: str = "final") -> None:
    out.mkdir(parents=True, exist_ok=True)
    for c in crops:
        src = base / (with_checker if c in chosen else "nochecker") / f"{c}.ann"
        shutil.copyfile(src, out / f"{c}.ann")


def applied_effects(st: dict) -> dict[str, dict]:
    """{crop: {"fix": n, "break": n, "none": n}} of the corrections the policy applies (kept op, no guard refusal): each alone against the truth"""
    out = {}
    for c, rec in st["per_crop"].items():
        e = {"fix": 0, "break": 0, "none": 0}
        for x in rec["corrections"]:
            if x["kept_op"] and not x["place_refused"] and not x["sub_refused"] and x["effect"] in e:
                e[x["effect"]] += 1
        out[c] = e
    return out


def run_set(set_name: str, name: str, ns: list[int], n_random: int = 200, seed: int = 20261213, rules_from: str | None = None, max_calls: list[float] | None = None) -> dict:
    base = run_dir(set_name, name)
    st = json.loads((base / "stages.json").read_text())
    crops = crops_of(set_name)
    switch = "final"
    readings, scenes = Path(st["readings"]), Path(st["scenes"])
    rows = CH.facts_of_set(set_name, readings, scenes, crops, CH.load_violations(run_dir(set_name, rules_from or name) / "rules" / "reader" / "violations.jsonl"))
    m0 = measure_folders(set_name, {"reader": base / "reader", "nochecker": base / "nochecker", "all": base / switch})
    per_no, per_all = {}, {}
    for c in crops:  # critical rows of a crop: no checker / checker (the truth; to measure and for the references only)
        per_no[c], per_all[c] = None, None
    r_no = BM.measure_set(set_name, base / "nochecker")["all"]["per_crop_critical"]
    r_all = BM.measure_set(set_name, base / switch)["all"]["per_crop_critical"]
    eff = applied_effects(st)
    tot_fix, tot_break = sum(e["fix"] for e in eff.values()), sum(e["break"] for e in eff.values())
    out = {"set": set_name, "name": name, "run": st.get("run"), "crops": len(crops), "stale": st["stale"], "no_checker": m0["nochecker"], "all": m0["all"], "reader": m0["reader"],
           "applied_corrections": {"fix": tot_fix, "break": tot_break, "crops_with_a_correction": sum(1 for e in eff.values() if sum(e.values()))}, "n": {}}
    gain = {c: r_no[c] - r_all[c] for c in crops}  # >0: the checker helps the crop
    scale = len(crops) / PDEV_SIZE
    plans = [(str(n), n, CH.choose(rows, n)) for n in sorted(set(ns) | {round(x * scale) for x in ns})]
    plans += [(f"calls<={int(mc)}", None, CH.choose(rows, 10 ** 6, mc)) for mc in (max_calls or [])]
    rank = {c: i + 1 for i, c in enumerate(sorted(rows, key=lambda c: (-rows[c]["need"] if rows[c]["facts"] > 0 else 1, c)))}
    for label, n, chosen in plans:
        cs = set(chosen)
        folder = base / "budget" / f"n{label}"
        compose(base, cs, folder, crops, switch)
        m = measure_folders(set_name, {"reader": base / "reader", "x": folder})["x"]
        # references that read the truth: the best n crops by gain and the mean over random draws (critical rows only)
        k = len(chosen)
        best = sorted(crops, key=lambda c: (-gain[c], c))[:k]
        crit = lambda ch: sum((r_all[c] if c in ch else r_no[c]) for c in crops)
        rng = random.Random(seed)
        rnd = sum(crit(set(rng.sample(crops, min(k, len(crops))))) for _ in range(n_random)) / n_random
        d = sum(len(rows[c]["doubts"]) for c in chosen)
        out["n"][label] = {"chosen": k, "measure": m, "best_possible_critical": crit(set(best)), "random_critical": round(rnd, 1),
                           "fix_in_chosen": sum(eff[c]["fix"] for c in chosen), "break_in_chosen": sum(eff[c]["break"] for c in chosen),
                           "crops_better": sum(1 for c in chosen if gain[c] > 0), "crops_worse": sum(1 for c in chosen if gain[c] < 0),
                           "gain_in_chosen": sum(gain[c] for c in chosen), "gain_all": sum(gain.values()), "chosen_crops": chosen,
                           "missed_gain_crops": [{"crop": c, "gain": gain[c], "rank_of_need": rank[c], "need": rows[c]["need"], "reason": rows[c]["reason"]} for c in crops if c not in cs and gain[c] != 0],
                           "chosen_stale": sorted(cs & set(st["stale"])), "calls_expected": {"full": k, "doubt": d, "verify": round(CH.VERIFY_RATE * k, 1)}}
    return out


def markdown(r: dict) -> str:
    L = [f"# budget {r['set']} / {r['name']}: {r['crops']} crops", "", f"Stored answers `{r['run']}`; stale crops {len(r['stale'])}; corrections applied by the policy (kinds c, both guards): {r['applied_corrections']['fix']} fix / {r['applied_corrections']['break']} break "
         f"(each alone) in {r['applied_corrections']['crops_with_a_correction']} crops. Rows read the truth only to measure.", "",
         "| row | crops asked | accuracy | intra | notas | critical | better / worse vs reader | fixes / breaks caught | gain caught / all | best possible crit | random crit |", "|---|---|---|---|---|---|---|---|---|---|---|"]

    def row(label, m, n_ask, fb, gain, best, rnd):
        vr = m.get("vs_reader")
        b = m.get("bench")
        return (f"| {label} | {n_ask} | {m['accuracy']:.4f} | {m['intra']:.4f} | {m['notas']:.4f} | {m['critical']}{' (bench ' + str(b['critical']) + ')' if b else ''} | "
                f"{'%d / %d' % (len(vr['better']), len(vr['worse'])) if vr else ''} | {fb} | {gain} | {best} | {rnd} |")

    L.append(row("reader", r["reader"], 0, "", "", "", ""))
    L.append(row("no checker (+ same-head)", r["no_checker"], 0, "", "", "", ""))
    for n, v in r["n"].items():
        ac = r["applied_corrections"]
        L.append(row(f"chosen N={n}", v["measure"], v["chosen"], f"{v['fix_in_chosen']} / {v['break_in_chosen']} of {ac['fix']} / {ac['break']}", f"{v['gain_in_chosen']} / {v['gain_all']}", v["best_possible_critical"], v["random_critical"]))
    L.append(row("checker on all crops", r["all"], r["crops"], f"{r['applied_corrections']['fix']} / {r['applied_corrections']['break']}", "", "", ""))
    L += ["", "Crops where the checker changes the critical rows but the choice left them out (crop, gain, rank by need, reason):", ""]
    big = max(r["n"].values(), key=lambda v: v["chosen"])
    L += [f"- `{x['crop']}` gain {x['gain']:+d}, rank {x['rank_of_need']}: {x['reason']}" for x in big["missed_gain_crops"]] or ["none"]
    if r["stale"]:
        L += ["", "Stale crops chosen (no stored answer: the simulation gives them no checker; a real run would ask them): " + "; ".join(f"N={n}: {len(v['chosen_stale'])}" for n, v in r["n"].items())]
    L += ["", "Calls a best-v2 run would make on the chosen crops (1 full + 1 per sure doubt + the verify rate):", ""]
    for n, v in r["n"].items():
        c = v["calls_expected"]
        L.append(f"- N={n}: {v['chosen']} crops: {c['full']} full + {c['doubt']} doubt + about {c['verify']} verify = {c['full'] + c['doubt'] + c['verify']:.0f}")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", action="append", required=True, dest="sets")
    ap.add_argument("--name", required=True)
    ap.add_argument("--n", type=int, action="append", default=None)
    ap.add_argument("--rules-from", default=None, help="the run name whose rules/reader/violations.jsonl to use (default: the same run)")
    ap.add_argument("--max-calls", type=float, action="append", default=None, help="also a row for this many expected calls (1 + sure doubts + verify rate a crop)")
    a = ap.parse_args(argv)
    for s in a.sets:
        check_set(s)
        r = run_set(s, a.name, a.n or [25, 50, 75], rules_from=a.rules_from, max_calls=a.max_calls)
        d = run_dir(s, a.name)
        (d / "budget.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str))
        (d / "budget.md").write_text(markdown(r))
        print(markdown(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
