"""Anatomy of the critical differences of a run on dev or val (``lab/truth_audit/anatomy.analyse`` per crop, the splits of splits-3.1.csv).

    PYTHONPATH=ocr python -m lab.ocrs.layer1_anatomy <run> <split> [--show N]  ->  <run>/<split>/anatomy.csv and a table of kinds.
"""
from __future__ import annotations

import argparse
import collections
import csv
from pathlib import Path

from lab.truth_audit.anatomy import analyse

OCR = Path(__file__).resolve().parents[2]
RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("split")
    ap.add_argument("--show", type=int, default=0)
    a = ap.parse_args()
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(OCR / "dataset/samples/splits-3.1.csv"))}
    crops = sorted(c for c in sp if sp[c] == a.split and (OCR / "dataset/samples/ann" / f"{c}.ann").is_file())
    rows_all = []
    kinds = collections.Counter()
    ckinds = collections.defaultdict(set)
    for c in crops:
        f = RUNS / a.run / a.split / "ann" / f"{c}.ann"
        read = f.read_text() if f.is_file() else ""
        rows, stats, info = analyse(c, (OCR / "dataset/samples/ann" / f"{c}.ann").read_text(), read)
        for r in rows:
            if r.severity == "critical":
                k = (r.kind, r.subkind)
                kinds[k] += 1
                ckinds[k].add(c)
            rows_all.append((c, r.kind, r.subkind, r.severity, r.detail, r.truth_text, r.read_text))
    with open(RUNS / a.run / a.split / "anatomy.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["crop", "kind", "subkind", "severity", "detail", "truth_text", "read_text"])
        w.writerows(rows_all)
    print(f"{a.run} {a.split}: {len(crops)} crops, critical rows {sum(kinds.values())}, crops with a critical row {len({c for s in ckinds.values() for c in s})}")
    for k, n in kinds.most_common(a.show or 14):
        print(f"  {k[0]:14s} {k[1] or '-':20s} rows {n:4d} crops {len(ckinds[k])}")


if __name__ == "__main__":
    main()
