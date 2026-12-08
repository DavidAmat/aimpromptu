"""Triage of the truth audit (plan 3.1, task 3.1.1.2): the truth against two blind readers, by critical differences.

    PYTHONPATH=ocr:src .venv/bin/python -m lab.truth_audit.triage [--crops audit80.txt] [--out triage.md]

Readers: `runs/phase3.1/truth-audit/astra/<crop>/read.ann` (GPT-6.2 Astra high) and `.../opus/<crop>/read.ann` (Opus 5.5).
Per crop, with the metric by severity (`aitu_ocr.metrics`): the critical differences of each reader against the truth, and
of the two readers against each other. Classes:

- `confirmed`: every reader present has no critical difference with the truth and the same ctx;
- `consensus`: both readers present, they agree with each other (no critical difference, same ctx) and not with the truth:
  the truth is very likely wrong;
- `split`: anything else with at least one difference: the orchestrator looks at the crop;
- `pending`: no reading yet.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

from aitu_ocr.metrics import compare

OCR = Path(__file__).resolve().parents[2]
ANN = OCR / "dataset" / "samples" / "ann"
AUDIT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/truth-audit")
READERS = ("astra", "opus")


def critical(a: str, b: str) -> list[str]:
    """The critical differences of b against a, in words (a = the reference)."""
    c = compare(a, b)
    out = []
    if c.unreadable:
        return ["unreadable"]
    if getattr(c, "context_clef_differs", False) or getattr(c, "context_key_differs", False):
        out.append(f"ctx `{a.splitlines()[1] if len(a.splitlines()) > 1 else ''}` -> `{_ctx(b)}`")
    for h in c.heads:
        if h.read is None and getattr(h, "shift", None) is None:
            out.append(f"missing {h.truth.staff} {h.truth.text} (col {h.truth.column})")
        elif getattr(h, "critical", None):
            other = h.read or h.shift
            out.append(f"{'/'.join(h.critical)} {h.truth.staff} {h.truth.text} -> {other.text} (col {h.truth.column})")
    shifted = {id(h.shift) for h in c.heads if getattr(h, "shift", None) is not None}
    for h in c.extra_heads:
        if id(h) not in shifted and not _is_shift(c, h):
            out.append(f"extra {h.staff} {h.text} (read col {h.column})")
    for i in c.items:
        if getattr(i, "severity", None) == "critical":
            t = i.truth.text if i.truth else "-"
            r = i.read.text if i.read else "-"
            out.append(f"{i.kind} {i.state}: `{t}` -> `{r}`" + (f" ({i.reason})" if i.reason else ""))
    return out


def _is_shift(c, ref) -> bool:
    return any(getattr(h, "shift", None) == ref for h in c.heads)


def _ctx(text: str) -> str:
    return next((ln.strip() for ln in text.splitlines() if ln.startswith("ctx")), "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crops", default="/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/anatomy/audit80.txt")
    ap.add_argument("--out", default=str(AUDIT / "triage.md"))
    a = ap.parse_args()
    ids = [ln.split("#")[0].split()[-1] for ln in open(a.crops) if ln.split("#")[0].strip()]
    rows, classes = [], collections.Counter()
    for crop in ids:
        truth = (ANN / f"{crop}.ann").read_text()
        reads = {r: (AUDIT / r / crop / "read.ann").read_text() for r in READERS if (AUDIT / r / crop / "read.ann").is_file()}
        if not reads:
            classes["pending"] += 1
            rows.append({"crop": crop, "class": "pending"})
            continue
        diffs = {}
        for r, text in reads.items():
            try:
                diffs[r] = critical(truth, text)
            except Exception as e:  # noqa: BLE001 - a reading the metric cannot take is reported, not fatal
                diffs[r] = [f"error {e}"]
        between = None
        if len(reads) == 2:
            try:
                between = critical(reads["astra"], reads["opus"])
            except Exception as e:  # noqa: BLE001
                between = [f"error {e}"]
        if all(not d for d in diffs.values()):
            cls = "confirmed"
        elif len(reads) == 2 and not between and all(diffs.values()):
            cls = "consensus"
        else:
            cls = "split"
        classes[cls] += 1
        rows.append({"crop": crop, "class": cls, "readers": sorted(reads), "diffs": diffs, "between": between})
    order = {"consensus": 0, "split": 1, "confirmed": 2, "pending": 3}
    rows.sort(key=lambda r: (order[r["class"]], r["crop"]))
    lines = ["# Truth audit triage", "", f"{dict(classes)}", ""]
    for r in rows:
        lines.append(f"## {r['crop']}: {r['class']}" + (f" ({', '.join(r['readers'])})" if r.get("readers") else ""))
        for k, d in (r.get("diffs") or {}).items():
            lines.append(f"- truth -> {k}: " + ("none" if not d else "; ".join(d)))
        if r.get("between") is not None:
            lines.append("- astra -> opus: " + ("none" if not r["between"] else "; ".join(r["between"])))
        lines.append("")
    Path(a.out).write_text("\n".join(lines))
    (Path(a.out).with_suffix(".json")).write_text(json.dumps(rows, indent=1))
    print(dict(classes))


if __name__ == "__main__":
    main()
