"""Pick the pages of the visual check of the segmenter (task 1.4 of 08-plan).

Rules (decided by the orchestrator of Phase 1, written in 08-implementation-phase-1.md):

* only unique pages (``pages.csv`` column ``unique_page``), never a dev page of the segmenter (``segments/dev-pages.csv``), never a page that
  repeats a dev page;
* music pages, plus a few no-staff and unsure pages (the segmenter must give an empty result there);
* every print gets at least 3 pages (2 in round-b); the rest goes by the square root of its number of pages, so the big prints do not take all;
  Op. 2 gets at least 8 pages (4) and each concerto print at least 6 (3);
* fixed seed, two disjoint sets: ``round-a`` (200 pages, checked up to two times) and ``round-b`` (200 fresh pages, for the check after the
  fixes, because the plan allows at most two rounds on the same pages).

Output: ``dataset/segments/check-pages.csv`` (set, pdf_id, page, print_id, page_kind).
CLI: ``PYTHONPATH=ocr uv run python ocr/lab/pick_check_pages.py``.
"""

from __future__ import annotations

import csv
import math
import random
from collections import defaultdict

from aitu_ocr.pdfs import DATASET

SEED = 8
SIZES = {"round-a": 200, "round-b": 200, "round-c": 200}
NON_MUSIC = {"round-a": 8, "round-b": 8, "round-c": 8}  # no-staff and unsure pages in each set
MIN_PER_PRINT = {"round-a": 3, "round-b": 2, "round-c": 2}
FORCED = {"round-a": {"unknown-20": 8}, "round-b": {"unknown-20": 8}, "round-c": {"unknown-20": 8}}  # Op. 2
CONCERTO_MIN = {"round-a": 6, "round-b": 5, "round-c": 5}


def main() -> None:
    inv = DATASET / "inventory"
    pdfs = {r["pdf_id"]: r for r in csv.DictReader(open(inv / "pdfs.csv"))}
    pages = list(csv.DictReader(open(inv / "pages.csv")))
    dev = {(r["pdf_id"], r["page"]) for r in csv.DictReader(open(DATASET / "segments/dev-pages.csv"))}
    dev_keys = {f"{a}:{b}" for a, b in dev}

    pool = defaultdict(list)  # print_id -> music pages
    other = []  # no-staff and unsure pages
    for r in pages:
        key = (r["pdf_id"], r["page"])
        if r["unique_page"] != "yes" or key in dev or r["same_as"] in dev_keys:
            continue
        pid = pdfs[r["pdf_id"]]["print_id"]
        item = {"pdf_id": r["pdf_id"], "page": r["page"], "print_id": pid, "page_kind": r["page_kind"]}
        (pool[pid] if r["page_kind"] == "music" else other).append(item)

    rng = random.Random(SEED)
    for v in pool.values():
        rng.shuffle(v)
    rng.shuffle(other)

    concerto = {p for p in pool if any("concert" in d["pdf_id"] for d in pool[p])}
    rows = []
    for name, size in SIZES.items():
        n_music = size - NON_MUSIC[name]
        quota = {}
        for p, v in pool.items():
            low = max(MIN_PER_PRINT[name], FORCED[name].get(p, 0), CONCERTO_MIN[name] if p in concerto else 0)
            quota[p] = min(len(v), low)
        weight = {p: math.sqrt(len(v)) for p, v in pool.items()}
        while sum(quota.values()) < n_music:
            p = max((p for p in pool if quota[p] < len(pool[p])), key=lambda p: weight[p] / (quota[p] + 1))
            quota[p] += 1
        for p, k in quota.items():
            # Spread the pages of one print over its PDFs: take round robin by PDF.
            by_pdf = defaultdict(list)
            for d in pool[p]:
                by_pdf[d["pdf_id"]].append(d)
            order = []
            while any(by_pdf.values()):
                for pid in sorted(by_pdf):
                    if by_pdf[pid]:
                        order.append(by_pdf[pid].pop())
            chosen, rest = order[:k], order[k:]
            pool[p] = rest
            rows += [{"set": name, **d} for d in chosen]
        rows += [{"set": name, **d} for d in other[: NON_MUSIC[name]]]
        other = other[NON_MUSIC[name]:]

    out = DATASET / "segments/check-pages.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, ["set", "pdf_id", "page", "print_id", "page_kind"])
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["set"], r["pdf_id"], int(r["page"]))))
    for name in SIZES:
        sub = [r for r in rows if r["set"] == name]
        print(name, len(sub), "pages,", len({r["print_id"] for r in sub}), "prints,", len({r["pdf_id"] for r in sub}), "PDFs")
    print("written", out)


if __name__ == "__main__":
    main()
