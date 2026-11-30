"""Compare two sets of visual checks of the segmenter (task 1.4 of 08-plan): a cheaper checker against the reference.

An error is keyed by (pdf_id, page, línea) and its kind group (línea, compás, bar kind, context zone): the checkers number printed compases
differently, so a compás error matches when both checkers found a compás error in the same línea. For each group the script prints how many
errors of the reference the other checker found (recall), how many it found that the reference did not (extra), and the page counts.

CLI (from ``aitu-backend``): ``PYTHONPATH=ocr uv run python ocr/lab/check_compare.py round-a-1 round-a-1-sonnet [--batches 1-10] [--list]``.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

from aitu_ocr.pdfs import DATASET

CHECKS = DATASET / "segments/checks"
GROUPS = {"lineas_wrong": "línea", "compases_wrong": "compás", "bar_kind_wrong": "bar kind", "context_wrong": "context zone"}


def load(folder: str, batches: list[int]) -> tuple[dict, Counter]:
    keys: dict[str, set] = {g: set() for g in GROUPS}
    tot = Counter()
    for b in batches:
        f = CHECKS / folder / f"batch-{b:02d}.json"
        if not f.exists():
            continue
        tot["batches"] += 1
        for p in json.load(open(f))["pages"]:
            tot["lineas"] += p.get("lineas_total", 0)
            tot["compases"] += p.get("compases_total", 0)
            for g in GROUPS:
                for e in p.get(g, []):
                    keys[g].add((p["pdf_id"], int(p["page"]), e.get("linea")))
                    tot[g] += 1
    return keys, tot


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("other")
    ap.add_argument("--batches", default="1-20")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.batches.split("-"))
    batches = [b for b in range(lo, hi + 1) if (CHECKS / a.other / f"batch-{b:02d}.json").exists()]
    ref, rt = load(a.ref, batches)
    oth, ot = load(a.other, batches)
    print(f"batches compared: {len(batches)} {batches}")
    print(f"totals  ref: líneas {rt['lineas']} compases {rt['compases']} | other: líneas {ot['lineas']} compases {ot['compases']}")
    for g, name in GROUPS.items():
        both = ref[g] & oth[g]
        rec = len(both) / len(ref[g]) if ref[g] else 1.0
        print(f"{name:13s} ref {len(ref[g]):3d} (items {rt[g]:3d}) | other {len(oth[g]):3d} (items {ot[g]:3d}) | found {len(both):3d} "
              f"= recall {rec:.0%} | extra {len(oth[g] - ref[g]):3d}")
        if a.list:
            for k in sorted(ref[g] - oth[g]):
                print("   missed", k)
            for k in sorted(oth[g] - ref[g]):
                print("   extra ", k)


if __name__ == "__main__":
    main()
