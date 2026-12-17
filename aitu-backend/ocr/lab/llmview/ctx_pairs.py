"""Proof of `ctx_after` on the adjacent truth pairs of one línea (gap 0: crop k ends right before crop k+1 starts).

    PYTHONPATH=ocr python -m lab.llmview.ctx_pairs [--out /mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/ctx_pairs.md]
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from aitu_ocr.annotation import parse
from lab.llmview.ctx import ctx_after

SAMPLES = Path(__file__).resolve().parents[2] / "dataset" / "samples"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/ctx_pairs.md")


def pairs():
    split = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    by_linea = defaultdict(list)
    for line in open(SAMPLES / "crops.jsonl"):
        row = json.loads(line)
        if (SAMPLES / "ann" / f"{row['id']}.ann").is_file():
            by_linea[(row["pdf"], row["page"], row["linea"])].append(row)
    out = []
    for rows in by_linea.values():
        rows.sort(key=lambda r: min(r["compases"]))
        for a, b in zip(rows, rows[1:]):
            if max(a["compases"]) + 1 == min(b["compases"]):
                out.append((a["id"], b["id"], split.get(a["id"], "?")))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    bad, n = [], 0
    for a, b, split in pairs():
        n += 1
        ta = (SAMPLES / "ann" / f"{a}.ann").read_text()
        tb = parse((SAMPLES / "ann" / f"{b}.ann").read_text())
        got = parse(f"ann 1\n{ctx_after(ta)}\n")
        want = [(s.name, s.clef, s.small) for s in tb.staves], tb.key
        have = [(s.name, s.clef, s.small) for s in got.staves], got.key
        if want != have:
            bad.append((split, a, b, ctx_after(ta), "ctx " + " ".join(f"{s.name}={s.clef}" for s in tb.staves) + f" key={tb.key}"))
    lines = [f"# ctx_after on adjacent truth pairs", "", f"Pairs (gap 0, same línea, both with a truth): {n}. Mismatches: {len(bad)}.", ""]
    for split, a, b, got, want in bad:
        lines += [f"- [{split}] {a} -> {b}: ctx_after = `{got}`, next ctx = `{want}`"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
