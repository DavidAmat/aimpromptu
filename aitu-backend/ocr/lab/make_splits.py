"""Task 3.7: the splits of plan section 2.7, written to ``<dataset>/splits.csv`` (columns ``crop,split``).

- test: every crop of a PDF of ``dataset/test-pdfs.csv`` (whole PDFs held out).
- train / val: the other crops, by page, about 80/20. A page and the pages ``same_as`` links it to (``inventory/pages.csv``, the same
  music in another PDF) are one group and get one split. The split of a group is a hash of its smallest page key, so a crop added later
  lands in the split of its page, and the split of a page never changes.
- held: a non-test page whose group holds a page of a test PDF (the same music as a test page): in no split, never read.

Run from ``aitu-backend``: ``.venv/bin/python ocr/lab/make_splits.py [--dataset ocr/dataset/samples] [--val-percent 20]``
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path

OCR = Path(__file__).resolve().parents[1]
DATA = OCR / "dataset"


def groups() -> dict[tuple[str, int], tuple[str, int]]:
    """(pdf_id, page) -> the smallest page key of its same_as group (union-find)."""
    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    with open(DATA / "inventory/pages.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            a = (r["pdf_id"], int(r["page"]))
            find(a)
            for other in filter(None, (r.get("same_as") or "").split(";")):
                pdf, _, page = other.rpartition(":")
                b = find((pdf, int(page)))
                ra = find(a)
                if ra != b:
                    lo, hi = sorted((ra, b))
                    parent[hi] = lo
    return {k: find(k) for k in list(parent)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(DATA / "samples"))
    ap.add_argument("--val-percent", type=int, default=20)
    a = ap.parse_args(argv)
    folder = Path(a.dataset)
    test = {r["pdf_id"] for r in csv.DictReader(open(DATA / "test-pdfs.csv", encoding="utf-8"))}
    root = groups()
    members = collections.defaultdict(set)
    for k, r in root.items():
        members[r].add(k[0])
    out = []
    for line in (folder / "crops.jsonl").read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        pdf = c.get("pdf_id") or c["pdf"]
        key = (pdf, int(c["page"]))
        r = root.get(key, key)
        if pdf in test:
            split = "test"
        elif members.get(r, {pdf}) & test:
            split = "held"
        else:
            h = int(hashlib.sha1(f"{r[0]}:{r[1]}".encode()).hexdigest(), 16) % 100
            split = "val" if h < a.val_percent else "train"
        out.append((c["id"], split))
    with open(folder / "splits.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["crop", "split"])
        w.writerows(sorted(out))
    print(dict(collections.Counter(s for _, s in out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
