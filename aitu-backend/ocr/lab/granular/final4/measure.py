"""Step 4 of the final run: measure every stage of a set, count the checker's corrections and the calls -> ``final4/<set>/measure.{json,md}`` and ``final4/measure.md``.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 20-27 .venv/bin/python -m lab.granular.final4.measure [--set gval|pdev ...]

The measure of each folder of readings is ``base4.measure.measure_set`` (the reader's measure per crop: ``aitu_ocr.metrics.aggregate`` over one row a crop; pdev also the bench's, one row a sample). Rows: the base4 reader
(scene-5), the scene-6 reader, the stages of the final run, and for gval 3B.3.5's final (scene-4 + checker + same-head). Truths are those of gval and pdev only (tuning sets).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from aitu_ocr.metrics import ACCURACY, INTRA, NOTAS

from .. import base4
from ..base4 import measure as BM
from ..checker.sets import ROOT as CHECKER
from . import INPUTS_NAME, OUT, SETS, STAGES, set_dir

FULL_3B35 = {"gval": Path("/mnt/ssd2/aimpromptu/ocr/granular/full/gval/final")}
REFERENCE = {"gval": {"base4": (0.8684, 0.9900, 0.9848, 58), "3B.3.5 final": (0.8947, 0.9917, 0.9919, 34)}, "pdev": {"base4": (0.7594, 0.9757, 0.9521, 176)}}  # the numbers of the brief


def calls_summary(set_name: str, log: Path = CHECKER / "calls.jsonl") -> dict:
    """the calls of the set's checker in ``calls.jsonl`` (tags ``<f4-set>/sonnet-v2/<crop>[#repair]``, ``verify/<f4-set>/...``, ``doubt/<f4-set>/...``): number and call-seconds by kind, tokens, first and last time"""
    name = INPUTS_NAME[set_name]
    kinds = {"full": re.compile(rf"^{re.escape(name)}/sonnet-v2/[^#]*$"), "full-repair": re.compile(rf"^{re.escape(name)}/sonnet-v2/.*#repair$"),
             "verify": re.compile(rf"^verify/{re.escape(name)}/"), "doubt": re.compile(rf"^doubt/{re.escape(name)}/")}
    out = {k: {"calls": 0, "seconds": 0.0, "failed": 0} for k in kinds}
    tokens: dict = {}
    ts = []
    cost = 0.0
    for line in open(log):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        tag = r.get("tag") or ""
        for k, rx in kinds.items():
            if rx.search(tag):
                out[k]["calls"] += 1
                out[k]["seconds"] += r.get("seconds") or 0.0
                out[k]["failed"] += not r.get("ok")
                for u, v in (r.get("usage") or {}).items():
                    tokens[u] = tokens.get(u, 0) + v
                cost += r.get("cost_usd") or 0.0
                ts.append(r.get("ts"))
                break
    tot = {"calls": sum(v["calls"] for v in out.values()), "seconds": round(sum(v["seconds"] for v in out.values()), 1), "failed": sum(v["failed"] for v in out.values())}
    for v in out.values():
        v["seconds"] = round(v["seconds"], 1)
    return {"by_kind": out, "total": tot, "tokens": tokens, "cost_usd": round(cost, 2), "first": min(ts) if ts else None, "last": max(ts) if ts else None}


def _g(r: dict) -> tuple:
    g = r["all"]["global"]
    return g[ACCURACY], g[INTRA], g[NOTAS], r["all"]["critical"]


def measure_set(set_name: str) -> dict:
    base = set_dir(set_name)
    folders = {"base4 reader (scene-5)": base4.reader_dir(set_name), "reader (scene-6)": base / "reader"}
    for s in STAGES[1:]:
        folders[s] = base / s
    if set_name in FULL_3B35:
        folders["3B.3.5 final (scene-4)"] = FULL_3B35[set_name]
    res = {k: BM.measure_set(set_name, f) for k, f in folders.items()}
    rd = res["reader (scene-6)"]
    b4 = res["base4 reader (scene-5)"]
    cmp_reader = {k: BM.compare_with(rd, v) for k, v in res.items() if k not in ("reader (scene-6)",)}
    cmp_base = {k: BM.compare_with(b4, v) for k, v in res.items() if k != "base4 reader (scene-5)"}
    out = {"set": set_name, "rows": {}, "calls": calls_summary(set_name)}
    for k, r in res.items():
        a = r["all"]
        row = {"folder": str(folders[k]), "accuracy": a["global"][ACCURACY], "intra": a["global"][INTRA], "notas": a["global"][NOTAS], "critical": a["critical"], "crops": a["crops"], "crops_right": a["crops_right"],
               "crops_with_critical": a["crops_with_critical"], "critical_by_group": a["critical_by_group"], "critical_by_kind": a["critical_by_kind"], "missing_readings": r["missing_readings"]}
        if "bench" in r:
            row["bench"] = r["bench"]
        if k in cmp_reader:
            c = cmp_reader[k]
            row["vs_reader"] = {"better": c["better"], "worse": c["worse"], "broken": c["crops_broken"], "fixed": c["crops_fixed"]}
        if k in cmp_base:
            c = cmp_base[k]
            row["vs_base4"] = {"better": c["better"], "worse": c["worse"], "broken": c["crops_broken"], "fixed": c["crops_fixed"]}
        out["rows"][k] = row
    sp = base / "stages.json"
    if sp.is_file():
        st = json.loads(sp.read_text())
        eff = {"all": {}, "guard_refused": {}, "kept_after_guard": {}}
        for rec in st["per_crop"].values():
            for c in rec["corrections"]:
                e = c["effect"]
                eff["all"][e] = eff["all"].get(e, 0) + 1
                eff["guard_refused" if c["guard_refused"] else "kept_after_guard"][e] = eff["guard_refused" if c["guard_refused"] else "kept_after_guard"].get(e, 0) + 1
        out["corrections"] = {"totals": st["corrections"], "effect_alone": eff, "samehead_fixes": st["samehead_fixes"], "samehead_crops": st["samehead_crops"], "no_inputs": st["no_inputs"],
                              "no_answer": st["no_answer"], "boxes_remade": st["boxes_remade"],
                              "crops_changed": {s: sum(1 for r in st["per_crop"].values() if r["changed"][s]) for s in ("checker", "checker+guard", "final")},
                              "guard_refused_list": [{"crop": c, "correction": x["correction"], "effect": x["effect"]} for c, r in st["per_crop"].items() for x in r["corrections"] if x["guard_refused"]]}
    return out


def markdown(m: dict) -> str:
    s = m["set"]
    rows = m["rows"]
    L = [f"# final4 {s}: {rows['reader (scene-6)']['crops']} crops", "", "Per crop (`aitu_ocr.metrics.aggregate`, one row a crop); better / worse = crops with fewer / more critical rows, against the scene-6 reader and against the base4 reader.", "",
         "| stage | accuracy | intra-muestra | notas | critical | crops right | with critical | better / worse vs reader | better / worse vs base4 |", "|---|---|---|---|---|---|---|---|---|"]
    for k, r in rows.items():
        vr = r.get("vs_reader")
        vb = r.get("vs_base4")
        L.append(f"| {k} | {r['accuracy']:.4f} | {r['intra']:.4f} | {r['notas']:.4f} | {r['critical']} | {r['crops_right']} | {r['crops_with_critical']} | "
                 f"{'%d / %d' % (len(vr['better']), len(vr['worse'])) if vr else ''} | {'%d / %d' % (len(vb['better']), len(vb['worse'])) if vb else ''} |")
    if any("bench" in r for r in rows.values()):
        L += ["", "The bench's measure (one row a SAMPLE; 554 samples of the 133 crops):", "", "| stage | accuracy | intra-muestra | notas | critical | samples |", "|---|---|---|---|---|---|"]
        for k, r in rows.items():
            b = r.get("bench", {}).get("all")
            if b:
                L.append(f"| {k} | {b[ACCURACY]:.4f} | {b[INTRA]:.4f} | {b[NOTAS]:.4f} | {b['critical']} | {b['samples']} |")
    L += ["", "Critical rows by kind:", "", "| stage | " + " | ".join(sorted({g for r in rows.values() for g in r["critical_by_group"]})) + " |", "|---|" + "---|" * len({g for r in rows.values() for g in r["critical_by_group"]})]
    groups = sorted({g for r in rows.values() for g in r["critical_by_group"]})
    for k, r in rows.items():
        L.append(f"| {k} | " + " | ".join(str(r["critical_by_group"].get(g, 0)) for g in groups) + " |")
    pc = OUT / "policy-chosen.json"
    if pc.is_file():
        ch = json.loads(pc.read_text())
        L += ["", f"**The `final` stage uses the policy chosen offline** (`policy.md`, no new calls): {ch['chosen']} (kinds kept: {ch['ops']}, guard {'on' if ch['guard'] else 'off'}), then the same-head fix. "
              "The `checker` and `checker+guard` rows are the stages of the first run (all kinds)."]
    c = m.get("corrections")
    if c:
        t = c["totals"]
        L += ["", "## The checker's corrections (best-v2), each applied alone to the proposed text and scored against the truth", "",
              f"{t['total']} corrections: {t['applied']} applied together, {t['refused_by_apply']} refused by `corrections.apply`; the place guard refused {t['guard_refused']}; same-head fix: {c['samehead_fixes']} in {c['samehead_crops']} crops. "
              f"Crops changed against the reader: checker {c['crops_changed']['checker']}, checker+guard {c['crops_changed']['checker+guard']}, final {c['crops_changed']['final']}. `boxes.json` remade (changed crops): {c['boxes_remade']}.", "",
              "| | fix | break | no change | refused (by apply) |", "|---|---|---|---|---|"]
        for lab, key in (("all corrections", "all"), ("refused by the guard", "guard_refused"), ("kept after the guard", "kept_after_guard")):
            e = c["effect_alone"][key]
            L.append(f"| {lab} | {e.get('fix', 0)} | {e.get('break', 0)} | {e.get('none', 0)} | {e.get('refused', 0)} |")
        if c["guard_refused_list"]:
            L += ["", "Refused by the guard:"] + [f"- `{x['crop']}` {json.dumps(x['correction'], ensure_ascii=False)} ({x['effect']})" for x in c["guard_refused_list"]]
        if c["no_inputs"] or c["no_answer"]:
            L += ["", f"No inputs: {c['no_inputs']}; no answer: {c['no_answer']}"]
        for k in ("checker", "checker+guard", "final"):
            vr = rows[k]["vs_reader"]
            if vr["worse"] and k != "checker+guard":
                L.append(f"- {k}: crops worse than the reader: " + ", ".join(f"`{x}`" for x in vr["worse"]))
    cs = m["calls"]
    L += ["", "## Calls (Sonnet 5.5 through `claude -p`, 3 at once)", "", "| kind | calls | call-seconds | failed |", "|---|---|---|---|"]
    for k, v in cs["by_kind"].items():
        L.append(f"| {k} | {v['calls']} | {v['seconds']} | {v['failed']} |")
    L.append(f"| **total** | **{cs['total']['calls']}** | **{cs['total']['seconds']}** | {cs['total']['failed']} |")
    L += ["", f"Tokens {json.dumps(cs['tokens'])}; cost per the CLI ${cs['cost_usd']}; from {cs['first']} to {cs['last']}."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", action="append", choices=SETS, dest="sets")
    a = ap.parse_args(argv)
    allm = {}
    for s in a.sets or SETS:
        m = measure_set(s)
        allm[s] = m
        set_dir(s).mkdir(parents=True, exist_ok=True)
        (set_dir(s) / "measure.json").write_text(json.dumps(m, indent=1, ensure_ascii=False))
        (set_dir(s) / "measure.md").write_text(markdown(m))
    if not a.sets or set(a.sets) == set(SETS):
        (OUT / "measure.md").write_text("# final4: the final run of 3B.4.7 on gval and pdev (made " + time.strftime("%Y-%m-%d %H:%M") + ")\n\n" + "\n".join(markdown(allm[s]).replace("# final4", "## final4", 1) for s in SETS))
    print((OUT / "measure.md").read_text() if (OUT / "measure.md").is_file() else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
