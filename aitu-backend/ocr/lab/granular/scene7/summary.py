"""Build ``scene7/measure.md``: the table set x (scene-6, scene-7), the user's 10 G5 crops, the rule table, the hard-rule violations left, the time a línea of each step.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.scene7.summary [--root DIR]

Reads ``<root>/<set>/`` (the trial ``final``: ``measure.json``, ``timing.json``, ``rules/``), ``<root>/scene6-rules/<set>/`` and the marks of page ``g5-final`` (``full/g4-reviews.jsonl``).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from aitu_ocr.metrics import compare

from ..base4 import crops_of
from ..base4 import measure as BM
from ..full import sets as full_sets
from ..reader import measure as RM
from .run import ROOT

SETS = ("gval", "gtrain", "pdev")
REVIEWS = Path("/mnt/ssd2/aimpromptu/ocr/granular/full/g4-reviews.jsonl")
S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
# the hard rules of 3B.4 (plan 7.1 and 7.10): the families / rules that check them
HARD = {"pentagramas": "1-2 pentagramas", "adornos/adorno-small-head": "3 adorno", "adornos/adorno-on-silencio": "3 adorno", "adornos/puntillo-pentagrama": "4 puntillo", "adornos/puntillo-size": "4 puntillo",
        "adornos/puntillo-over-head": "4 puntillo", "adornos/puntillo-split-unit": "4 puntillo", "grupos/grupo-faint-palo": "5 faint palo", "grupos/grupo-chord-split": "6 chords", "grupos/grupo-chord-second-palo": "6 chords",
        "spacing/rendering-order": "7 rendering order", "spacing/rendering-position": "7 rendering position", "spacing/rendering-puntillo-over-head": "4 puntillo",
        "subgrupos/subgrupo-own-beams": "8 own beams", "subgrupos/subgrupo-staff-line-beam": "8 staff line", "adornos/adorno-gancho": "9 gancho", "heads/second-one-place": "10 second",
        "heads/second-wrong-step": "10 second", "ornament/alteracion-of-ornament": "11 ornament"}


def g5_crops() -> list[str]:
    seen: list[str] = []
    for line in REVIEWS.read_text().splitlines():
        d = json.loads(line)
        if d.get("page") == "g5-final" and d["crop"] not in seen:
            seen.append(d["crop"])
    return seen


def set_of(crop: str) -> str | None:
    for s in SETS:
        if crop in crops_of(s):
            return s
    return None


def kinds(cmp_) -> dict:
    out: dict = {}
    for r in RM.diff_rows(cmp_, "", None):
        if r["severity"] == "critical":
            out[r["kind"]] = out.get(r["kind"], 0) + 1
    return out


def one_crop(crop: str, s6: Path, s7: Path) -> dict:
    truth = (full_sets.ANN / f"{crop}.ann").read_text()
    res = {}
    for name, d in (("scene6", s6), ("scene7", s7)):
        txt = (d / f"{crop}.ann").read_text()
        c = compare(truth, txt)
        res[name] = {"critical": c.n_critical, "kinds": kinds(c), "rows": len(RM.diff_rows(c, crop, None)), "same_text": txt.strip() == truth.strip(), "equal": len(RM.diff_rows(c, crop, None)) == 0}
    return res


def load(root: Path, s: str) -> dict | None:
    p = Path(root) / s / "measure.json"
    return json.loads(p.read_text()) if p.is_file() else None


def counts(p: Path) -> dict:
    return json.loads(p.read_text())["counts"] if p.is_file() else {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    root = Path(a.root)
    L = ["# scene-7 = scene-6 + subgrupos + adorno zoom + heads + ornament (reader only, no LLM checker)", "",
         "Against scene-6 (`scene6/<set>/`, made with `--input pent`). Steps in the order subgrupos, adornozoom, heads, ornament (`scene7.chain`). Only critical rows matter.", "",
         "## 1. The sets", "", "| set | | accuracy | intra-muestra | notas | critical | crops right | with critical | better / worse |", "|---|---|---|---|---|---|---|---|---|"]
    G = BM.MAIN
    R = {s: load(root, s) for s in SETS}
    for s, r in R.items():
        if r is None:
            continue
        b, n, c = r["base_measure"]["all"], r["new"]["all"], r["compare"]
        for lab, x, bw in (("scene-6", b, ""), ("scene-7", n, f"{len(c['better'])} / {len(c['worse'])}")):
            g = x["global"]
            L.append(f"| {s} | {lab} | {g[G[0]]:.4f} | {g[G[1]]:.4f} | {g[G[2]]:.4f} | {x['critical']} | {x['crops_right']} | {x['crops_with_critical']} | {bw} |")
        if "bench" in n:
            b0, b1 = r["base_measure"]["bench"]["all"], n["bench"]["all"]
            L.append(f"| {s} bench | scene-6 -> scene-7 | {b0['accuracy']:.4f} -> {b1['accuracy']:.4f} | {b0['accuracy (intra-muestra)']:.4f} -> {b1['accuracy (intra-muestra)']:.4f} | {b0['accuracy (notas)']:.4f} -> {b1['accuracy (notas)']:.4f} | {b0['critical']} -> {b1['critical']} | | | |")
    L += ["", "### Critical rows by kind (scene-6 -> scene-7)", ""]
    for s, r in R.items():
        if r is None:
            continue
        kb, kn = r["base_measure"]["all"]["critical_by_kind"], r["new"]["all"]["critical_by_kind"]
        L.append(f"- **{s}**: " + ", ".join(f"{k} {kb.get(k, 0)}->{kn.get(k, 0)}" for k in sorted(set(kb) | set(kn), key=lambda k: -max(kb.get(k, 0), kn.get(k, 0)))))
    L += ["", "### Better and worse crops", ""]
    for s, r in R.items():
        if r is None:
            continue
        pb, pn = r["base_measure"]["all"]["per_crop_critical"], r["new"]["all"]["per_crop_critical"]
        c = r["compare"]
        L.append(f"- **{s}** better {len(c['better'])}: " + (", ".join(f"{x} ({pb[x]}->{pn[x]})" for x in c["better"]) or "none"))
        L.append(f"- **{s}** worse {len(c['worse'])}: " + (", ".join(f"{x} ({pb[x]}->{pn[x]})" for x in c["worse"]) or "none"))
    L += ["", "## 2. The user's 10 G5 crops (`g5-final`)", "", "| crop | set | scene-6 critical | scene-7 critical | scene-7 rows left (all severities) | equals the truth (0 rows) |", "|---|---|---|---|---|---|"]
    for c in g5_crops():
        s = set_of(c)
        if s is None:
            L.append(f"| {c} | not in a tuning set | | | | |")
            continue
        r = one_crop(c, S6 / s / "reader", root / s / "reader")
        L.append(f"| {c} | {s} | {r['scene6']['critical']} {r['scene6']['kinds'] or ''} | {r['scene7']['critical']} {r['scene7']['kinds'] or ''} | {r['scene7']['rows']} | {'yes' if r['scene7']['equal'] else 'no'} |")
    L += ["", "## 3. Rules (`lab.granular.rules.run`, every family, `drawing.CLEF_PLACE` on; violations scene-6 -> scene-7)", "", "| family / rule | hard rule | " + " | ".join(SETS) + " |", "|---|---|" + "---|" * len(SETS)]
    c6 = {s: counts(root / "scene6-rules" / s / "counts.json") for s in SETS}
    c7 = {s: counts(root / s / "rules" / "counts.json") for s in SETS}
    names = sorted({(f, r) for s in SETS for cc in (c6[s], c7[s]) for f, rs in cc.items() for r in rs})
    for f, r in names:
        cells = [f"{c6[s].get(f, {}).get(r, {}).get('violations', 0)} -> {c7[s].get(f, {}).get(r, {}).get('violations', 0)}" for s in SETS]
        L.append(f"| {f}/{r} | {HARD.get(f + '/' + r, HARD.get(f, ''))} | " + " | ".join(cells) + " |")
    L += ["", "### Violations left in scene-7 (rule: crops)", ""]
    for s in SETS:
        p = root / s / "rules" / "violations.jsonl"
        if not p.is_file():
            continue
        by: dict = defaultdict(list)
        for line in p.read_text().splitlines():
            v = json.loads(line)
            by[f"{v['family']}/{v['rule']}"].append(v["crop"])
        L.append(f"- **{s}**: " + ("; ".join(f"{k} {len(v)} ({', '.join(sorted(set(v)))})" + (" HARD " + HARD.get(k, HARD.get(k.split('/')[0], '')) if (k in HARD or k.split('/')[0] in HARD) else "") for k, v in sorted(by.items())) or "none"))
    L += ["", "## 4. Time a línea of each step (CPU i9 cores 18-23, adorno zoom on the GPU)", "", "| set | línea | " + " | ".join(["subgrupos", "adornozoom", "heads", "ornament"]) + " | reader (s, all crops) |", "|---|---|---|---|---|---|"]
    for s in SETS:
        p = root / s / "timing.json"
        if p.is_file():
            t = json.loads(p.read_text())
            ps = t["per_step"]
            L.append(f"| {s} | {t['lineas']} | " + " | ".join(f"{ps[k]['ms_a_linea']} ms" if k in ps else "" for k in ("subgrupos", "adornozoom", "heads", "ornament")) + f" | {t.get('read_seconds')} |")
    (root / "measure.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
