"""Offline measure of the figure guard (``fix.subgrupos.guard``) on the stored checker answers of gval and pdev (3B.4.8; no LLM call of any kind).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 18-21 .venv/bin/python -m lab.granular.fix.subgrupos.guard_measure

1. every stored ``figure`` correction with its effect alone (``final4/<set>/stages.json``: fix / break / none), whether the guard refuses it and why;
2. the policy texts "c + guard" (today's final: the kinds of ``final4/policy-chosen.json`` with the place guard, then the same-head fix) and "c + guard + figure guard" (the same with the refused ``figure`` corrections
   dropped), built with ``final4.policy`` and measured (accuracy / intra / notas, critical, better / worse against the scene-6 reader, the bench of pdev);
3. the critical ``figure`` / missing rows in truth grupos whose members have different figures ("mixed"), on both policies.

Writes ``/mnt/ssd2/aimpromptu/ocr/granular/fix/subgrupos/guard/{measure.md,measure.json,<set>/<policy>/<crop>.ann}``; never writes ``final4/``.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.metrics import compare

from ...base4 import measure as BM
from ...checker.sets import ROOT as CHECKER
from ...final4 import INPUTS_NAME, OUT as FINAL4, SETS, SPLIT, crops_of, scenes_dir, set_dir
from ...final4 import policy as P
from ...final4.stages import SceneCache
from ...full import sets as full_sets
from . import guard as GD

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/subgrupos/guard")
POLICIES = ("c + guard", "c + guard + figure guard")


def figure_rows(set_name: str, data: dict) -> tuple[list[dict], dict[str, set]]:
    """(one row per stored figure correction, {crop: indexes the figure guard refuses})"""
    scenes = SceneCache(scenes_dir(set_name), SPLIT[set_name])
    rows, refused = [], defaultdict(set)
    for crop, r in data.items():
        d = CHECKER / "inputs" / INPUTS_NAME[set_name] / "v2" / crop
        boxes = json.loads((d / "boxes.json").read_text())
        scene, img = scenes.get(crop)
        for i, (c, e) in enumerate(zip(r["cs"], r["effect"])):
            if not (isinstance(c, dict) and c.get("op") == "figure"):
                continue
            _, ref = GD.guard([c], r["ids"], boxes, scene, img, r["proposed"])
            row = {"crop": crop, "index": i, "head": c.get("head"), "to": c.get("to"), "why_checker": c.get("why"), "effect": e, "place_guard_refused": i in r["refused"], "refused": bool(ref)}
            if ref:
                row["why_refused"] = ref[0]["why_refused"]
                refused[crop].add(i)
            rows.append(row)
    return rows, refused


# ------------------------------------------------------------------------------------------------------------------ mixed grupos (copy of the supervisor's check)


def grupos_of(ann) -> dict:
    g = defaultdict(list)  # grupo id -> [(column, staff, unit index, unit)]
    for ci, col in enumerate(ann.columns):
        for st, units in col.parts.items():
            for ui, u in enumerate(units):
                if u.grupo is not None:
                    g[u.grupo].append((ci, st, ui, u))
    return g


def mixed_rows(set_name: str, folder: Path) -> Counter:
    """heads, critical ``figure`` rows and missing heads of truth grupos whose members have different figures (``mixed``), of the other grupos (``plain``) and of heads in no grupo"""
    tot: Counter = Counter()
    for crop in crops_of(set_name):
        r, t = folder / f"{crop}.ann", full_sets.ANN / f"{crop}.ann"
        if not r.exists() or not t.exists():
            continue
        c = compare(t.read_text(), r.read_text())
        g = grupos_of(c.truth)
        mixed = {k for k, v in g.items() if len({u.figure for *_, u in v}) > 1}
        unitkey = {(ci, st, ui): k for k, v in g.items() for ci, st, ui, _ in v}
        for h in c.heads:
            k = unitkey.get((h.truth.column, h.truth.staff, h.truth.unit))
            cls = "nogrupo" if k is None else ("mixed" if k in mixed else "plain")
            tot[cls + ":heads"] += 1
            if h.partner is None:
                tot[cls + ":missing"] += 1
            elif "figure" in h.critical:
                tot[cls + ":figure"] += 1
        tot["mixed:grupos"] += len(mixed)
        tot["grupos"] += len(g)
    return tot


# ------------------------------------------------------------------------------------------------------------------ main


def main(argv=None) -> int:
    chosen = json.loads((FINAL4 / "policy-chosen.json").read_text())
    assert chosen["chosen"] == "c + guard" and chosen["guard"], chosen
    ops = set(chosen["ops"])
    OUT.mkdir(parents=True, exist_ok=True)
    res: dict = {"ops": sorted(ops), "sets": {}}
    L = ["# The figure guard, measured offline on the stored checker answers (no LLM call)", "",
         f"Policies: `c + guard` = kinds {sorted(ops)} with the place guard, then the same-head fix (today's final); `c + guard + figure guard` = the same with the `figure` corrections that `fix.subgrupos.guard` refuses dropped.", ""]
    for s in SETS:
        data = P.load(s)
        rows, refused = figure_rows(s, data)
        eff = lambda rs: {e: sum(r["effect"] == e for r in rs) for e in ("fix", "break", "none")}
        ref_rows = [r for r in rows if r["refused"]]
        kept_rows = [r for r in rows if not r["refused"]]
        res["sets"][s] = {"figure_corrections": len(rows), "all": eff(rows), "refused": eff(ref_rows), "kept": eff(kept_rows), "rows": rows}
        L += [f"## {s}", "", f"Figure corrections: {len(rows)}; alone {eff(rows)}. Refused by the guard: {len(ref_rows)} {eff(ref_rows)}; kept: {len(kept_rows)} {eff(kept_rows)}.", "",
              "| crop | head | to | effect alone | place guard | figure guard | why |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            L.append(f"| {r['crop']} | {r['head']} | {r['to']} | {r['effect']} | {'refused' if r['place_guard_refused'] else ''} | {'REFUSED' if r['refused'] else 'kept'} | {r.get('why_refused', '')} |")
        L.append("")
        data2 = {c: {**r, "refused": r["refused"] | refused.get(c, set())} for c, r in data.items()}
        reader = BM.measure_set(s, set_dir(s) / "reader")
        pol: dict = {}
        for name, d in zip(POLICIES, (data, data2)):
            folder = OUT / s / name.replace(" + ", "-").replace(" ", "-")
            P.write(s, d, ops, True, folder)
            row, _ = P.measure(s, folder, reader)
            row["mixed"] = dict(sorted(mixed_rows(s, folder).items()))
            pol[name] = row
        res["sets"][s]["policies"] = pol
        res["sets"][s]["reader_critical"] = reader["all"]["critical"]
        L += [f"Reader alone: critical {reader['all']['critical']}.", "",
              "| policy | accuracy | intra | notas | critical | crops right | better / worse vs reader | bench acc | bench critical | mixed critical figure rows | mixed missing | mixed grupos |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name in POLICIES:
            r = pol[name]
            b = r.get("bench", {})
            m = r["mixed"]
            L.append(f"| {name} | {r['accuracy']:.4f} | {r['intra']:.4f} | {r['notas']:.4f} | {r['critical']} | {r['right']} | {r['better']} / {r['worse']} | {b.get('accuracy', float('nan')):.4f} | {b.get('critical', '')} | "
                     f"{m.get('mixed:figure', 0)} | {m.get('mixed:missing', 0)} | {m.get('mixed:grupos', 0)} |")
        L.append("")
    (OUT / "measure.md").write_text("\n".join(L))
    (OUT / "measure.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print("\n".join(l for l in L if not l.startswith("| ") or "policy" in l or "guard |" in l and "REFUSED" not in l))
    return 0


if __name__ == "__main__":
    sys.exit(main())
