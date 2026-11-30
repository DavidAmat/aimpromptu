"""Sum the visual checks of the segmenter (task 1.4 of 08-plan): `checks/<round>/batch-NN.json` -> rates and errors.

Rules of the checks: ``dataset/segments/checks/CHECK-RULES.md``. Thresholds: 99.5 % líneas right, 98 % compases right.

CLI: ``PYTHONPATH=ocr uv run python ocr/lab/check_summary.py round-a-1 [--errors]`` (from ``aitu-backend``). Writes
``checks/<round>/summary.json`` and prints the rates, by print and by kind of error.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict

from aitu_ocr.pdfs import DATASET

CHECKS = DATASET / "segments/checks"
LINEA_MIN, COMPAS_MIN = 0.995, 0.98


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("round")
    ap.add_argument("--errors", action="store_true", help="print every error")
    a = ap.parse_args()
    folder = CHECKS / a.round
    prints = {r["pdf_id"]: r["print_id"] for r in csv.DictReader(open(DATASET / "inventory/pdfs.csv"))}

    tot = Counter()
    by_print = defaultdict(Counter)
    kinds_l, kinds_c = Counter(), Counter()
    errors = []
    batches = sorted(folder.glob("batch-*.json"))
    for f in batches:
        for p in json.load(open(f))["pages"]:
            pr = prints.get(p["pdf_id"], "?")
            lw, cw = len(p.get("lineas_wrong", [])), len(p.get("compases_wrong", []))
            row = Counter(pages=1, lineas=p.get("lineas_total", 0), lineas_wrong=lw, compases=p.get("compases_total", 0),
                          compases_wrong=cw, bar_kind_wrong=len(p.get("bar_kind_wrong", [])),
                          context_wrong=sum(1 for e in p.get("context_wrong", []) if e.get("error") not in ("key", "clef")),
                          key_or_clef_wrong=sum(1 for e in p.get("context_wrong", []) if e.get("error") in ("key", "clef")))
            tot.update(row)
            by_print[pr].update(row)
            for e in p.get("lineas_wrong", []):
                kinds_l[e.get("error", "?")] += 1
                errors.append(("linea", p["pdf_id"], p["page"], e))
            for e in p.get("compases_wrong", []):
                kinds_c[e.get("error", "?")] += 1
                errors.append(("compas", p["pdf_id"], p["page"], e))

    def rate(c: Counter, k: str) -> float:
        return 1 - c[f"{k}_wrong"] / c[k] if c[k] else 1.0

    summary = {
        "round": a.round, "batches": len(batches), **tot,
        "lineas_right": round(rate(tot, "lineas"), 4), "compases_right": round(rate(tot, "compases"), 4),
        "pass": rate(tot, "lineas") >= LINEA_MIN and rate(tot, "compases") >= COMPAS_MIN,
        "linea_errors": dict(kinds_l), "compas_errors": dict(kinds_c),
        "by_print": {k: {**v, "lineas_right": round(rate(v, "lineas"), 4), "compases_right": round(rate(v, "compases"), 4)}
                     for k, v in sorted(by_print.items())},
    }
    json.dump(summary, open(folder / "summary.json", "w"), indent=1, ensure_ascii=False)
    print(f"{a.round}: {len(batches)} batches, {tot['pages']} pages")
    print(f"líneas right {rate(tot, 'lineas'):.2%} ({tot['lineas'] - tot['lineas_wrong']}/{tot['lineas']}), min {LINEA_MIN:.1%}")
    print(f"compases right {rate(tot, 'compases'):.2%} ({tot['compases'] - tot['compases_wrong']}/{tot['compases']}), min {COMPAS_MIN:.0%}")
    print(f"bar kinds wrong {tot['bar_kind_wrong']}, context zones wrong {tot['context_wrong']}, key or clef wrong {tot['key_or_clef_wrong']}; pass: {summary['pass']}")
    print("línea errors:", dict(kinds_l))
    print("compás errors:", dict(kinds_c))
    print("worst prints (compases right):")
    for k, v in sorted(by_print.items(), key=lambda t: rate(t[1], "compases"))[:10]:
        print(f"  {k:40s} líneas {rate(v, 'lineas'):.1%} of {v['lineas']}, compases {rate(v, 'compases'):.1%} of {v['compases']}")
    if a.errors:
        for kind, pid, page, e in errors:
            print(kind, pid, page, json.dumps(e, ensure_ascii=False))


if __name__ == "__main__":
    main()
