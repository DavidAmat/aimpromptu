"""Offline choice of the checker policy (no LLM calls): which of the stored best-v2 corrections to keep, measured against the scene-6 reader.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 20-27 .venv/bin/python -m lab.granular.final4.policy [--apply]

Policies = a set of kept ``op`` kinds x the place guard on / off. ``a`` all kinds, ``b`` no ``figure``, ``c`` the kinds with more fixes than breaks on gval + pdev together (each correction scored alone, ``stages.json``).
The guard's refusals are those stored in ``stages.json`` (``guard_refused``). Every policy ends with the same-head fix. Writes ``final4/policy.md`` / ``policy.json``; with ``--apply`` the best qualifying policy is written
as the ``final`` stage of both sets (``final4/<set>/final``; boxes from the reader's file for an unchanged crop, ``boxmap`` for a changed one) and recorded in ``final4/policy-chosen.json``.
The chosen policy: the fewest critical rows on gval + pdev, not worse than the reader alone (critical rows) on either set; none qualifies: the reader alone.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..base4 import measure as BM
from ..checker import boxmap as BX
from ..checker import corrections as corr_mod
from ..checker.score import _answer_corrections
from ..checker.sets import ROOT as CHECKER
from ..full.final import samehead
from . import INPUTS_NAME, OCR_DIR, OUT, RUN, SETS, crops_of, set_dir

OPS = ("place", "sign", "figure", "add", "remove")


def load(set_name: str) -> dict:
    """{crop: {"reader", "proposed", "ids", "cs": [correction], "refused": {index}, "effect": [..]}} from the inputs, the answers and stages.json"""
    st = json.loads((set_dir(set_name) / "stages.json").read_text())
    out = {}
    for crop in crops_of(set_name):
        d = CHECKER / "inputs" / INPUTS_NAME[set_name] / "v2" / crop
        ans = CHECKER / "answers" / INPUTS_NAME[set_name] / RUN / f"{crop}.json"
        cs = _answer_corrections(json.loads(ans.read_text())) if ans.is_file() else []
        pc = st["per_crop"][crop]["corrections"]
        assert len(pc) == len(cs), crop
        out[crop] = {"reader": (set_dir(set_name) / "reader" / f"{crop}.ann").read_text(), "proposed": (d / "proposed.ann").read_text(), "ids": json.loads((d / "ids.json").read_text()),
                     "cs": cs, "refused": {i for i, p in enumerate(pc) if p["guard_refused"]}, "effect": [p["effect"] for p in pc]}
    return out


def kind_table(data: dict[str, dict]) -> dict[str, dict[str, int]]:
    t: dict = {}
    for r in data.values():
        for c, e in zip(r["cs"], r["effect"]):
            if isinstance(c, dict):
                t.setdefault(c.get("op"), {"fix": 0, "break": 0, "none": 0, "refused": 0})[e] += 1
    return t


def text_of(r: dict, ops: set[str], guard: bool) -> str:
    kept = [c for i, c in enumerate(r["cs"]) if isinstance(c, dict) and c.get("op") in ops and not (guard and i in r["refused"])]
    if not kept:
        return samehead(r["reader"])[0] if r["proposed"] == r["reader"] else samehead(r["proposed"])[0]
    new, _, _ = corr_mod.apply(r["proposed"], r["ids"], kept)
    return samehead(new)[0]


def write(set_name: str, data: dict, ops: set[str] | None, guard: bool, folder: Path, boxes: bool = False) -> None:
    """readings of a policy (``ops`` None: the reader alone) into ``folder``"""
    folder.mkdir(parents=True, exist_ok=True)
    for crop, r in data.items():
        t = r["reader"] if ops is None else text_of(r, ops, guard)
        (folder / f"{crop}.ann").write_text(t)
        if boxes:
            if t == r["reader"]:
                b = json.loads((set_dir(set_name) / "reader" / f"{crop}.boxes.json").read_text())
            else:
                b = BX.boxmap(t, json.loads((OCR_DIR[set_name] / f"{crop}.json").read_text()))
                b["crop"] = crop
            (folder / f"{crop}.boxes.json").write_text(json.dumps(b, ensure_ascii=False) + "\n")


def measure(set_name: str, folder: Path, reader: dict) -> dict:
    r = BM.measure_set(set_name, folder)
    g = r["all"]["global"]
    cmp = BM.compare_with(reader, r)
    row = {"accuracy": g["accuracy"], "intra": g["accuracy (intra-muestra)"], "notas": g["accuracy (notas)"], "critical": r["all"]["critical"], "right": r["all"]["crops_right"],
           "better": len(cmp["better"]), "worse": len(cmp["worse"])}
    if "bench" in r:
        b = r["bench"]["all"]
        row["bench"] = {"accuracy": b["accuracy"], "critical": b["critical"]}
    return row, r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--choose", default=None, help="apply this policy label instead of the best one (e.g. 'c + guard': the orchestrator keeps the guard for the user's rule that a clear note is never moved)")
    a = ap.parse_args(argv)
    data = {s: load(s) for s in SETS}
    kinds = {s: kind_table(data[s]) for s in SETS}
    tot = {op: sum(kinds[s].get(op, {}).get("fix", 0) for s in SETS) - sum(kinds[s].get(op, {}).get("break", 0) for s in SETS) for op in OPS}
    keep_c = {op for op in OPS if tot[op] > 0}
    policies = {"a": set(OPS), "b": set(OPS) - {"figure"}, "c": keep_c}
    scratch = OUT / "policy"
    readers = {}
    rows: dict = {}
    for s in SETS:
        write(s, data[s], None, False, scratch / s / "reader-only")
        row, readers[s] = measure(s, scratch / s / "reader-only", BM.measure_set(s, set_dir(s) / "reader"))
        rows[("reader alone", s)] = row
    for name, ops in policies.items():
        for guard in (False, True):
            label = f"{name} {'+ guard' if guard else 'no guard'}"
            for s in SETS:
                folder = scratch / s / f"{name}-{'guard' if guard else 'noguard'}"
                write(s, data[s], ops, guard, folder)
                rows[(label, s)], _ = measure(s, folder, readers[s])
    labels = ["reader alone"] + [f"{n} {g}" for n in policies for g in ("no guard", "+ guard")]
    sums = {l: rows[(l, "gval")]["critical"] + rows[(l, "pdev")]["critical"] for l in labels}
    ok = [l for l in labels[1:] if all(rows[(l, s)]["critical"] <= rows[("reader alone", s)]["critical"] for s in SETS)]
    best = min(ok, key=lambda l: (sums[l], l)) if ok else "reader alone"
    if ok and sums[best] >= sums["reader alone"]:
        best = "reader alone"
    L = ["# final4: the checker policy, chosen offline (no LLM calls)", "", "Kinds of correction, each scored alone against the truth (fix / break / no change):", "", "| kind | gval | pdev | fix - break together |", "|---|---|---|---|"]
    for op in OPS:
        f = lambda s: "{fix} / {break} / {none}".format(**kinds[s].get(op, {"fix": 0, "break": 0, "none": 0}))
        L.append(f"| {op} | {f('gval')} | {f('pdev')} | {tot[op]:+d} |")
    L += ["", f"Policies: a = all kinds; b = no `figure`; c = kinds with fix > break together = {sorted(keep_c)}. Doubt calls and verify are kept as they are (they are inside best-v2). Same-head fix last in every row.", "",
          "| policy | gval acc | gval crit | gval right | better / worse | pdev acc | pdev crit | better / worse | pdev bench acc | bench crit | gval + pdev crit |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for l in labels:
        g, p = rows[(l, "gval")], rows[(l, "pdev")]
        L.append(f"| {l} | {g['accuracy']:.4f} | {g['critical']} | {g['right']} | {g['better']} / {g['worse']} | {p['accuracy']:.4f} | {p['critical']} | {p['better']} / {p['worse']} | {p['bench']['accuracy']:.4f} | {p['bench']['critical']} | {sums[l]} |")
    L += ["", f"Qualify (critical not above the reader's on gval and on pdev): {ok or 'none'}. **Chosen: {best}.**", ""]
    (OUT / "policy.md").write_text("\n".join(L))
    (OUT / "policy.json").write_text(json.dumps({"kinds": kinds, "tot": tot, "keep_c": sorted(keep_c), "rows": {f"{l}|{s}": v for (l, s), v in rows.items()}, "sums": sums, "ok": ok, "chosen": best}, indent=1))
    print("\n".join(L))
    if a.apply:
        if a.choose:
            assert a.choose in labels, labels
            best = a.choose
        if best == "reader alone":
            ops, guard = None, False
        else:
            n, g = best.split(" ", 1)
            ops, guard = policies[n], g == "+ guard"
        for s in SETS:
            write(s, data[s], ops, guard, set_dir(s) / "final", boxes=True)
        (OUT / "policy-chosen.json").write_text(json.dumps({"chosen": best, "ops": sorted(ops) if ops else None, "guard": guard}, indent=1))
        print("applied:", best)
    return 0


if __name__ == "__main__":
    sys.exit(main())
