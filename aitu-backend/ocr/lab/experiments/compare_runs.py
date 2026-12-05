"""Compare two runs of `lab.bench` on one split, with the keep rule of plan task 4.5 (a change is kept only if accuracy
(intra-muestra) does not go down in any section by more than 0.5 points).

    python3 ocr/lab/experiments/compare_runs.py <run before> <run after> [--split val]
"""
import argparse
import json
from pathlib import Path

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
KEYS = ("accuracy", "accuracy (intra-muestra)", "accuracy (notas)")


def load(run, split):
    return json.loads((RUNS / run / split / "metrics.json").read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--split", default="val")
    a = ap.parse_args()
    b, n = load(a.before, a.split), load(a.after, a.split)
    print("global  " + "  ".join(f"{k.split('(')[-1].rstrip(')')}: {b['global'][k]:.3f} -> {n['global'][k]:.3f}" for k in KEYS))
    worst = []
    for sec, m in sorted(n["sections"].items()):
        o = b["sections"].get(sec)
        if not o:
            continue
        d = (m[KEYS[1]] - o[KEYS[1]]) * 100
        if abs(d) >= 0.05:
            print(f"  {sec:22s} intra {o[KEYS[1]]:.3f} -> {m[KEYS[1]]:.3f} ({d:+.1f})  acc {o[KEYS[0]]:.3f} -> {m[KEYS[0]]:.3f}")
        if d < -0.5:
            worst.append(sec)
    print("rule 4.5:", "DROP (intra down > 0.5 in " + ", ".join(worst) + ")" if worst else "keep (no section down > 0.5)")


if __name__ == "__main__":
    main()
