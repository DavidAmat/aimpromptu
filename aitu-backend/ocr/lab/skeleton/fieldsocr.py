"""Score ``printed_fields`` on the OCR outputs of the 30 one-work Chopin page-1 crops against the file-name truth (09 Phase 3).

    cd aitu-backend && PYTHONPATH=ocr:src .venv/bin/python -m lab.skeleton.fieldsocr [--root DIR] [--run d200]
Per engine: opus / number right (recall on the files whose name has one), wrong (a printed value that differs from the file name),
genre read from the printed title (and, failing that, ``derived_fields`` from the file name) against the file-name genre.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from aitu_backend.skeleton.fields import analyze_heading, genre_of

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/skeleton/ocr/chopin1")


def _digits(v):
    m = re.search(r"\d+", str(v or ""))
    return str(int(m.group())) if m else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--run", default="d200")
    a = ap.parse_args(argv)
    root = Path(a.root)
    truth = {json.loads(l)["id"]: json.loads(l) for l in (root / "truth.jsonl").read_text().splitlines()}
    print(f"{'engine':16s} {'opus ok':>8s} {'opus bad':>8s} {'num ok':>7s} {'num bad':>7s} {'genre ok':>9s} {'genre read':>10s} {'n':>3s}")
    for f in sorted((root / "runs" / a.run).glob("*.jsonl")):
        rows = [json.loads(l) for l in f.read_text().splitlines()]
        rows = [r for r in rows if "#" not in r["id"]]
        n = len(rows)
        oo = ob = no = nb = go = gr = 0
        for r in rows:
            t = truth[r["id"]]
            x = analyze_heading(r["lines"])
            po, pn = _digits(x.printed["opus"]), _digits(x.printed["number"])
            to, tn = _digits(t["opus"]), _digits(t["number"])
            if po:
                oo += po == to
                ob += po != to
            if pn:
                no += pn == tn
                nb += pn != tn
            g = genre_of(x.printed["title"])
            gr += g is not None
            go += g is not None and g == genre_of(t["title"])
        to_n = sum(1 for r in rows if truth[r["id"]]["opus"])
        tn_n = sum(1 for r in rows if truth[r["id"]]["number"])
        print(f"{f.stem:16s} {oo:4d}/{to_n:<3d} {ob:8d} {no:3d}/{tn_n:<3d} {nb:7d} {go:9d} {gr:10d} {n:3d}")


if __name__ == "__main__":
    main()
