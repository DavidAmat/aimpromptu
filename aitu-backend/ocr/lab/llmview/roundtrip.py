"""The round trip of the converter on every truth: `.ann` -> `to_view` -> `from_view` (the truth's own ctx, no geometry) -> compare.

    PYTHONPATH=ocr taskset -c 16-31 python -m lab.llmview.roundtrip [--out .../llmview/roundtrip.md]

0 critical differences are required (spec 2.1); minor ones are counted by kind.
"""

from __future__ import annotations

import argparse
import csv
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.annotation import parse
from aitu_ocr.metrics import CRITICAL, MINOR, compare
from lab.llmview.view import ViewError, from_view, to_view

SAMPLES = Path(__file__).resolve().parents[2] / "dataset" / "samples"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/roundtrip.md")
CHARS_PER_TOKEN = 3.5


def ctx_line(text: str) -> str:
    return next(l for l in text.splitlines() if l.startswith("ctx"))


def critical_reasons(c) -> list[str]:
    out = []
    for h in c.heads:
        if h.partner is None:
            out.append(f"head missing {h.truth.text}")
        elif h.critical:
            out.append(f"head {h.truth.text}: {','.join(h.critical)}")
    out += [f"extra head {h.text}" for h in c.extra_heads_critical]
    out += [f"{i.state} {i.kind} {(i.truth or i.read).text}: {i.reason}" for i in c.items if i.severity == CRITICAL]
    if c.context_clef_differs or c.context_key_differs:
        out.append("ctx differs")
    return out


def minor_kinds(c) -> Counter:
    k: Counter = Counter()
    for h in c.heads:
        if h.partner is not None:
            for m in h.minor:
                k[f"head: {m}"] += 1
    k["grupo (unit)"] += len(c.grupo_units)
    for i in c.items:
        if i.severity == MINOR:
            k[f"{i.kind} ({i.state}): {i.reason or ''}".strip()] += 1
    return +k


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    rows = list(csv.DictReader(open(SAMPLES / "splits-3.1.csv")))
    n = 0
    per_split: dict[str, Counter] = defaultdict(Counter)
    minor: Counter = Counter()
    minor_crops: Counter = Counter()
    critical, errors = [], []
    ann_sizes, view_sizes = [], []
    for r in rows:
        path = SAMPLES / "ann" / f"{r['crop']}.ann"
        if not path.is_file():
            continue
        n += 1
        truth = path.read_text()
        per_split[r["split"]]["crops"] += 1
        view = to_view(truth)
        ann_sizes.append(len(truth))
        view_sizes.append(len(view))
        try:
            read = from_view(view, ctx_line(truth))
        except ViewError as exc:
            errors.append((r["split"], r["crop"], exc.messages))
            per_split[r["split"]]["errors"] += 1
            continue
        c = compare(truth, read)
        why = critical_reasons(c)
        if why or c.n_critical:
            critical.append((r["split"], r["crop"], why))
            per_split[r["split"]]["critical crops"] += 1
        per_split[r["split"]]["critical"] += c.n_critical
        mk = minor_kinds(c)
        for kind, cnt in mk.items():
            minor[kind] += cnt
            minor_crops[kind] += 1
        per_split[r["split"]]["minor"] += sum(mk.values())
    tot_a, tot_v = sum(ann_sizes), sum(view_sizes)
    L = ["# Round trip of the LLM view (3.1.3.2)", "",
         f"`.ann` -> `to_view` -> `from_view` (the truth's ctx, no geometry) -> `compare(truth, read)`. Truths of splits-3.1.csv with an ann: **{n}** crops.", "",
         "| split | crops | critical crops | critical differences | converter errors | minor differences |", "|---|---|---|---|---|---|"]
    for s in ("train", "dev", "val", "test"):
        p = per_split[s]
        L.append(f"| {s} | {p['crops']} | {p['critical crops']} | {p['critical']} | {p['errors']} | {p['minor']} |")
    L += ["", f"**Critical differences: {sum(p['critical'] for p in per_split.values())} in {len(critical)} crops. Converter errors (ViewError): {len(errors)}.**", ""]
    for s, cid, why in critical:
        L.append(f"- [{s}] {cid}: " + "; ".join(why[:6]))
    for s, cid, msgs in errors:
        L.append(f"- [{s}] ViewError {cid}: " + " | ".join(msgs[:3]))
    L += ["", "## Minor differences by kind", "", "| kind | differences | crops |", "|---|---|---|"]
    for kind, cnt in minor.most_common():
        L.append(f"| {kind} | {cnt} | {minor_crops[kind]} |")
    L += ["", "## Size", "",
          f"- `.ann` (with header and ctx): median {statistics.median(ann_sizes):.0f} chars, total {tot_a} chars.",
          f"- view: median {statistics.median(view_sizes):.0f} chars, total {tot_v} chars ({100 * tot_v / tot_a:.1f} % of the `.ann`).",
          f"- saved: median {statistics.median(a - v for a, v in zip(ann_sizes, view_sizes)):.0f} chars per crop; total {tot_a - tot_v} chars = "
          f"about {(tot_a - tot_v) / CHARS_PER_TOKEN / n:.0f} output tokens per crop (chars / {CHARS_PER_TOKEN}), {(tot_a - tot_v) / CHARS_PER_TOKEN:.0f} over the {n} crops.", ""]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
