"""Build ``scene6/measure.md`` from the trials of ``scene6.run``, and put the chosen chain's output at ``scene6/<set>/`` (hard links, nothing recomputed).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.scene6.summary [--root DIR] [--order gz|zg]

Trials read (``<root>/trials/<set>/<name>/measure.json``): ``chain-gz`` (grupos, zoom, adornos, parity), ``chain-zg`` (zoom, grupos, adornos, parity) on gval / gtrain / pdev; ``alone-<step>`` and
``without-<step>`` on gval and pdev. The order kept is the one with fewer critical rows on gtrain + pdev (a tie: ``gz``, the order of the notes), unless ``--order`` says it.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from ..base4 import measure as BM
from ..base4 import set_dir
from .run import ROOT

SETS = ("gval", "gtrain", "pdev")
STEPS = ("grupos", "zoom", "adornos", "parity")
ORDERS = {"gz": ["grupos", "zoom", "adornos", "parity"], "zg": ["zoom", "grupos", "adornos", "parity"]}


def load(root: Path, set_name: str, name: str):
    p = Path(root) / "trials" / set_name / name / "measure.json"
    return json.loads(p.read_text()) if p.is_file() else None


def _g(r: dict) -> list[float]:
    g = r["global"]
    return [g[k] for k in BM.MAIN]


def pick_order(root: Path) -> tuple[str, dict]:
    tot = {}
    for o in ORDERS:
        t = 0
        for s in ("gtrain", "pdev"):
            r = load(root, s, f"chain-{o}")
            if r is None:
                return "gz", {}
            t += r["new"]["all"]["critical"]
        tot[o] = t
    return min(ORDERS, key=lambda o: (tot[o], o != "gz")), tot


def row(label: str, r: dict, base: dict) -> str:
    n = r["new"]["all"]
    g = _g(n)
    c = r["compare"]
    return f"| {label} | {g[0]:.4f} | {g[1]:.4f} | {g[2]:.4f} | {n['critical']} ({n['critical'] - base['critical']:+d}) | {n['crops_right']} | {len(c['better'])} / {len(c['worse'])} |"


HEAD = "| | accuracy | intra-muestra | notas | critical (vs base) | crops right | crops better / worse |\n|---|---|---|---|---|---|---|"


def base_row(r: dict) -> str:
    b = r["base"]["all"]
    g = _g(b)
    return f"| base4 | {g[0]:.4f} | {g[1]:.4f} | {g[2]:.4f} | {b['critical']} | {b['crops_right']} | |"


def timing(root: Path, set_name: str, name: str) -> dict | None:
    p = Path(root) / "trials" / set_name / name / "timing.json"
    return json.loads(p.read_text()) if p.is_file() else None


def rule_table(root: Path, chosen: str, more: str | None = None) -> list[str]:
    """base4 -> the trial ``chosen`` (-> the trial ``more``, when it has rule counts)"""
    cnt = {}
    for s in SETS:
        b = json.loads((set_dir(s) / "rules" / "counts.json").read_text())["counts"]
        parts = [b]
        for t in (chosen, more):
            if t is None:
                continue
            p = Path(root) / "trials" / s / t / "rules" / "counts.json"
            parts.append(json.loads(p.read_text())["counts"] if p.is_file() else {})
        cnt[s] = parts
    keys = sorted({(f, r) for s in SETS for part in cnt[s] for f, rs in part.items() for r in rs})
    L = ["| family | rule | " + " | ".join(SETS) + " |", "|---|---|" + "---|" * len(SETS)]
    for f, r in keys:
        cells = []
        for s in SETS:
            cells.append(" -> ".join(str(p.get(f, {}).get(r, {}).get("violations", 0)) for p in cnt[s]))
        L.append(f"| {f} | {r} | " + " | ".join(cells) + " |")
    return L


def build(root: Path, order: str | None = None) -> str:
    root = Path(root)
    o, tot = pick_order(root)
    if order:
        o = order
    chosen = f"chain-{o}"
    L = [f"# scene-6: the chain of the post hoc steps (3B.4.7, first part)", "",
         "Reader only (no LLM checker), against base4 (`scene-5`). Steps: grupos (`fix.grupos.step`), zoom (`fix.zoom.posthoc`, v2), adornos (`fix.adornos.chain`), place parity (`fix.place.parity`). "
         "The pentagramas step (3B.4.1) is not a scene-to-scene step: its scenes are the chain's input in section 4 (the slot in `chain.py` stays off).", "",
         "## 1. The order: grupos -> zoom or zoom -> grupos", "",
         f"Critical rows on gtrain + pdev: " + ", ".join(f"{ORDERS[k][0]} first {v}" for k, v in tot.items()) + f". **Kept: `{chosen}` = {' -> '.join(ORDERS[o])}.**", ""]
    for s in SETS:
        a, b = load(root, s, "chain-gz"), load(root, s, "chain-zg")
        if not a or not b:
            continue
        L += [f"### {s}", "", HEAD, base_row(a), row("grupos -> zoom -> adornos -> parity", a, a["base"]["all"]), row("zoom -> grupos -> adornos -> parity", b, a["base"]["all"]), ""]
        if s == "pdev":
            for k, lab in (("unseen", "unseen pages (25 crops)"), ("seen", "seen pages (108)")):
                bs = a["base"][k]
                L.append(f"pdev {lab}: base {bs['critical']} critical -> " + ", ".join(f"{n} {r['new'][k]['critical']}" for n, r in (("gz", a), ("zg", b))))
            bb = a["base"].get("bench") if "bench" in a["base"] else None
            if "bench" in a["new"]:
                x, y, z = a["base"]["bench"]["all"], a["new"]["bench"]["all"], b["new"]["bench"]["all"]
                L.append(f"pdev bench (one row a sample, 554): base {x['accuracy']:.4f} / {x['accuracy (intra-muestra)']:.4f} / {x['accuracy (notas)']:.4f} / {x['critical']} -> gz {y['accuracy']:.4f} / {y['accuracy (intra-muestra)']:.4f} / {y['accuracy (notas)']:.4f} / {y['critical']}; zg {z['accuracy']:.4f} / {z['accuracy (intra-muestra)']:.4f} / {z['accuracy (notas)']:.4f} / {z['critical']}")
            L.append("")
    L += ["## 2. Does each step still add when the others are in? (gval and pdev; critical rows against base4, crops better / worse)", ""]
    for s in ("gval", "pdev"):
        full = load(root, s, chosen)
        if not full:
            continue
        base = full["base"]["all"]
        L += [f"### {s}", "", HEAD, base_row(full)]
        for st in STEPS:
            r = load(root, s, f"alone-{st}")
            if r:
                L.append(row(f"{st} alone", r, base))
        L.append(row(f"**chain ({' + '.join(ORDERS[o])})**", full, base))
        for st in STEPS:
            r = load(root, s, f"without-{st}")
            if r:
                L.append(row(f"chain without {st}", r, base))
        L.append("")
        if s == "pdev" and "bench" in full["new"]:
            L.append("pdev bench critical (one row a sample), base " + str(full["base"]["bench"]["all"]["critical"]) + ": " + ", ".join(
                f"{n} {load(root, s, n)['new']['bench']['all']['critical']}" for n in [f"alone-{x}" for x in STEPS] + [chosen] + [f"without-{x}" for x in STEPS] if load(root, s, n)) + "\n")
    L += ["## 3. Time per línea (the chain, one process, cores 20-27; zoom on the GPU)", "", "| set | línea | grupos | zoom | adornos | parity | chain |", "|---|---|---|---|---|---|---|"]
    for s in SETS:
        t = timing(root, s, chosen)
        if t:
            ps = t["per_step"]
            L.append(f"| {s} | {t['lineas']} | " + " | ".join(f"{ps[x]['ms_a_linea']:.0f} ms" if x in ps else "-" for x in STEPS) + f" | {1000 * sum(v['seconds'] for v in ps.values()) / t['lineas']:.0f} ms |")
    pent = f"pent-{chosen}"
    have_pent = all(load(root, s, pent) for s in SETS)
    L += ["", "## 4. The pentagramas input (3B.4.1): scene-6 = its scenes -> the chain", "",
          "The input scenes are `fix/pentagramas/<set>/scenes` (the base4 scenes with the staffs corrected; 1 / 2 / 0 líneas changed on gval / gtrain / pdev). All against base4's readings.", ""]
    for s in SETS:
        a, b, c = load(root, s, chosen), load(root, s, "pent-only"), load(root, s, pent)
        if not (a and b and c):
            continue
        base = a["base"]["all"]
        L += [f"### {s}", "", HEAD, base_row(a), row("pentagramas only", b, base), row("chain on base4 scenes", a, base), row("**pentagramas -> chain (scene-6)**", c, base), ""]
        if s == "pdev" and "bench" in c["new"]:
            L.append("pdev bench critical, base " + str(a["base"]["bench"]["all"]["critical"]) + f": chain {a['new']['bench']['all']['critical']}, pentagramas -> chain {c['new']['bench']['all']['critical']}\n")
    L += ["## 5. The rule checks: base4 (counted again today, every family's `rules.py`) -> the chain" + (" -> pentagramas + chain" if have_pent else ""), "",
          "Violations of each rule on the readings and scenes of each (`rules.run`).", ""]
    L += rule_table(root, chosen, pent if have_pent else None)
    L += ["", "## 6. What looked wrong", "",
          "- gtrain `liszt__rhapsodies__p0109__l2__c2` is worse (0 -> 2 critical) with either input and either order. The chain changes two things in its grace group: zoom `F6:32 -> F6:16` (right: the truth is 16) and "
          "parity `C6 -> D6` (wrong: the truth is `C6:16 up b3 gr`; a small head on ledger lines moved a step). The fault is in `fix/place/parity.py` (3B.4.5): small grace heads whose ledger line is short or thin. Not edited here.",
          "- The two orders give the same numbers; their scenes differ in 9 gtrain and 6 pdev líneas (0 in gval).", ""]
    return "\n".join(L) + "\n"


def publish(root: Path, chosen: str) -> None:
    for s in SETS:
        for src, dst in ((Path(root) / "trials" / s / f"pent-{chosen}", Path(root) / s), (Path(root) / "trials" / s / chosen, Path(root) / f"{s}-base4-input")):
            if not src.is_dir():
                continue
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst, copy_function=os.link)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--order", choices=list(ORDERS), default=None)
    a = ap.parse_args(argv)
    root = Path(a.root)
    md = build(root, a.order)
    (root / "measure.md").write_text(md)
    o = a.order or pick_order(root)[0]
    publish(root, f"chain-{o}")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
