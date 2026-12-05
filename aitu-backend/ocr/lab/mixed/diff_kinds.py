"""Where a reading is wrong, by kind of difference, over the val crops (the comparison of the runner, ``aitu_ocr.metrics.compare``).

    PYTHONPATH=ocr:src python3 -m lab.mixed.diff_kinds <readings A> <readings B> <out.md>
    (A = the mixed reader's .ann folder, B = the OCR hints' .ann folder, e.g. e00c)

Kinds: ``head missing`` / ``head extra`` (a head with no match: a wrong place, a missed or an invented note), the fields of a matched head
(sign, figure, puntillos, size gr/sm, tie, grupo), and the mark items (bar, clef, key, octava, trino, zzend, number) with their state
(wrong, missing, extra). Each error also gets a signature (crop, truth side, what was read) to say whether A is wrong the same way as B.
"""

from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

from aitu_ocr.metrics.compare import compare

SAMPLES = Path(__file__).resolve().parents[2] / "dataset" / "samples"


def val_crops() -> list[str]:
    return sorted(r["crop"] for r in csv.DictReader(open(SAMPLES / "splits.csv")) if r["split"] == "val" and (SAMPLES / "ann" / f"{r['crop']}.ann").is_file())


def errors(truth: str, read: str) -> list[tuple[str, tuple]]:
    """[(kind, signature)] of every wrong head and item of one crop."""
    c = compare(truth, read)
    out: list[tuple[str, tuple]] = []
    if c.unreadable:
        return [("unreadable", ("unreadable",))]
    for h in c.heads:
        if h.read is None:
            out.append(("head missing", ("m", h.truth.staff, h.truth.text, h.truth.column)))
        for f in h.fields:
            out.append((f"head {f}", (f, h.truth.staff, h.truth.text, h.truth.column, h.read.text)))
    for h in c.extra_heads:
        out.append(("head extra", ("x", h.staff, h.text)))
    for i in c.items:
        if i.state == "right":
            continue
        kind = f"{i.kind} {i.state}"
        out.append((kind, (i.kind, i.state, i.truth.text if i.truth else None, i.read.text if i.read else None)))
    return out


def main(a_dir: Path, b_dir: Path, out: Path) -> None:
    crops = val_crops()
    tally = {n: collections.Counter() for n in "AB"}
    where = {n: collections.defaultdict(set) for n in "AB"}
    same = collections.Counter()  # kind -> errors of A already in B
    new = collections.Counter()
    for cid in crops:
        truth = (SAMPLES / "ann" / f"{cid}.ann").read_text()
        errs = {}
        for n, d in (("A", a_dir), ("B", b_dir)):
            p = d / f"{cid}.ann"
            errs[n] = errors(truth, p.read_text() if p.is_file() else "")
            for k, _ in errs[n]:
                tally[n][k] += 1
                where[n][k].add(cid)
        pool = collections.Counter(sig for _, sig in errs["B"])
        for k, sig in errs["A"]:
            if pool[sig] > 0:
                pool[sig] -= 1
                same[k] += 1
            else:
                new[k] += 1
    kinds = sorted(set(tally["A"]) | set(tally["B"]), key=lambda k: -tally["A"][k])
    lines = [
        f"# Wrong items by kind, val ({len(crops)} crops)", "",
        f"A = {a_dir}", f"B = {b_dir}", "",
        "Items = wrong heads (missing, extra, wrong field) and wrong mark items. `same as B` = A is wrong in the same way as B on that crop (it followed the hint); `new` = A's own error.", "",
        "| kind | A items | A crops | same as B | new | B items | B crops |", "|---|---|---|---|---|---|---|",
    ]
    for k in kinds:
        lines.append(f"| {k} | {tally['A'][k]} | {len(where['A'][k])} | {same[k]} | {new[k]} | {tally['B'][k]} | {len(where['B'][k])} |")
    ta, tb, ts, tn = sum(tally["A"].values()), sum(tally["B"].values()), sum(same.values()), sum(new.values())
    lines.append(f"| **total** | {ta} | {len({c for s in where['A'].values() for c in s})} | {ts} | {tn} | {tb} | {len({c for s in where['B'].values() for c in s})} |")
    lines += ["", f"Of the {ta} wrong items of A, {ts} ({100 * ts / max(ta, 1):.0f} %) were wrong the same way in B and {tn} ({100 * tn / max(ta, 1):.0f} %) are new."]
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
