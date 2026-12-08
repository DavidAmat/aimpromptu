"""The keep rule of Phase 3.1 (subphase 3.1.1): a paired bootstrap over crops of the difference between two runs of
`lab.bench` (the runs must be measured with the severity metric: `samples.csv` holds the six numbers and the counts).

    python3 ocr/lab/experiments/keep_rule.py <run before> <run after> [--split val] [--runs-root DIR]
        [--resamples 2000] [--seed 20261207]

Per crop: the sum of `accuracy` and of `accuracy (intra-muestra)` over its samples, the number of samples, and the
numerator and denominator of `accuracy (notas)` (`heads_right_notas`, `heads_truth + heads_critical_extra`). A resample
draws the crops with replacement (as many as there are); its global values are those of the aggregation of `lab.bench`
(accuracy and intra-muestra: the mean over the samples of the drawn crops, so a crop with two samples weighs two; notas:
the pooled sum of right heads over the pooled denominators). The difference is `after - before`, on the same drawn crops.
The sections come from the samples (a crop is in every section of its samples) and are NOT bootstrapped: the change of
the accuracy of each is its point difference.

Verdict (the FINAL rule), KEEP when all of:
(a) a real gain: `accuracy (notas)` has at least 95 % of the resamples above 0, OR `accuracy` has;
(b) no real loss: neither notas nor accuracy has its 97.5 % percentile below 0 (not significantly down), and the point
    change of notas is at least -0.2 points;
(c) sections of 30 or more samples: none loses more than 2 points of notas (pooled per section, as `lab.bench` does)
    and none loses accuracy by more than 2 samples' worth (2 / the samples of the section).
Else DROP, with the reasons. Sections under 30 samples are listed apart and not used. The intra-muestra line is printed
for information and is not in the verdict.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs")
SEED = 20261207
RESAMPLES = 2000
MIN_SAMPLES = 30  # a section below it is not used
MAX_LOSS_NOTAS = 0.02  # a section of MIN_SAMPLES or more must not lose more than 2 points of notas
MAX_LOSS_SAMPLES = 2  # ... nor more than 2 samples' worth of accuracy
MAX_NOTAS_DOWN = 0.002  # the point change of notas must be >= -0.2 points
SHARE = 0.95  # the share of resamples above 0 that a real gain needs


def read(run: str, split: str, root: Path) -> dict[str, dict]:
    path = root / run / split / "samples.csv"
    if not path.is_file():
        raise SystemExit(f"{path}: not found")
    rows = {}
    for r in csv.DictReader(path.open(encoding="utf-8")):
        if "heads_right_notas" not in r:
            raise SystemExit(f"{path}: made with the old metric (no `heads_right_notas`): measure it again")
        rows[r["sample"]] = r
    return rows


def per_crop(before: dict[str, dict], after: dict[str, dict]):
    """(crops, A) with A[run][crop] = [accuracy sum, intra sum, samples, notas num, notas den] and the sections."""
    ids = sorted(set(before) & set(after))
    if not ids:
        raise SystemExit("the two runs have no sample in common")
    crops = sorted({before[i]["crop"] for i in ids})
    index = {c: k for k, c in enumerate(crops)}
    arr = [np.zeros((len(crops), 5)), np.zeros((len(crops), 5))]
    sections: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        for run, rows in enumerate((before, after)):
            r = rows[i]
            row = arr[run][index[r["crop"]]]
            row += [
                float(r["accuracy"]),
                float(r["accuracy (intra-muestra)"]),
                1,
                float(r["heads_right_notas"]),
                float(r["heads_truth"]) + float(r["heads_critical_extra"]),
            ]
        sections[before[i]["section"]].append(i)
    return crops, arr, sections, ids, len(before) - len(ids), len(after) - len(ids)


def metrics_of(x: np.ndarray) -> np.ndarray:
    """x: (..., 5) sums -> (..., 3) accuracy, intra-muestra, notas."""
    n = x[..., 2]
    den = x[..., 4]
    return np.stack([x[..., 0] / n, x[..., 1] / n, np.where(den > 0, x[..., 3] / np.maximum(den, 1), 1.0)], axis=-1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("--split", default="val")
    ap.add_argument("--runs-root", type=Path, default=RUNS)
    ap.add_argument("--resamples", type=int, default=RESAMPLES)
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    before, after = read(a.before, a.split, a.runs_root), read(a.after, a.split, a.runs_root)
    crops, arr, sections, ids, only_b, only_a = per_crop(before, after)
    names = ("accuracy", "accuracy (intra-muestra)", "accuracy (notas)")

    point = metrics_of(arr[1].sum(axis=0)) - metrics_of(arr[0].sum(axis=0))
    rng = np.random.default_rng(a.seed)
    draw = rng.integers(0, len(crops), size=(a.resamples, len(crops)))
    # sum over the drawn crops, for each resample: (resamples, 5)
    sums = [arr[k][draw].sum(axis=1) for k in (0, 1)]
    diff = metrics_of(sums[1]) - metrics_of(sums[0])

    out = [f"## keep rule: `{a.before}` -> `{a.after}` ({a.split})", ""]
    out.append(
        f"{len(ids)} samples in {len(crops)} crops in common"
        + (f" ({only_b} only in before, {only_a} only in after, left out)" if only_b or only_a else "")
        + f"; {a.resamples} paired resamples of crops, seed {a.seed}."
    )
    out += ["", "| metric | before | after | change | 2.5 % | median | 97.5 % | resamples above 0 |", "|---|---|---|---|---|---|---|---|"]
    mb, ma = metrics_of(arr[0].sum(axis=0)), metrics_of(arr[1].sum(axis=0))
    shares, highs = {}, {}
    for k, name in enumerate(names):
        lo, mid, hi = np.percentile(diff[:, k], [2.5, 50, 97.5])
        shares[name] = float((diff[:, k] > 0).mean())
        highs[name] = float(hi)
        out.append(
            f"| {name} | {mb[k]:.4f} | {ma[k]:.4f} | {point[k]:+.4f} | {lo:+.4f} | {mid:+.4f} | {hi:+.4f} | {100 * shares[name]:.1f} % |"
        )
    out.append("")

    # sections: from the samples (a crop is in every section of its samples)
    big, small = [], []
    for sec, sids in sorted(sections.items()):
        acc_b = np.mean([float(before[i]["accuracy"]) for i in sids])
        acc_a = np.mean([float(after[i]["accuracy"]) for i in sids])

        def pooled(rows):
            den = sum(float(rows[i]["heads_truth"]) + float(rows[i]["heads_critical_extra"]) for i in sids)
            return sum(float(rows[i]["heads_right_notas"]) for i in sids) / den if den else 1.0

        rec = (sec, len(sids), acc_b, acc_a, pooled(before), pooled(after))
        (big if len(sids) >= MIN_SAMPLES else small).append(rec)
    loses = [
        r for r in big if r[5] - r[4] < -MAX_LOSS_NOTAS or (r[3] - r[2]) * r[1] < -MAX_LOSS_SAMPLES - 1e-9
    ]
    out.append(
        f"Sections of {MIN_SAMPLES} or more samples that lose more than 2 points of notas or more than "
        f"{MAX_LOSS_SAMPLES} samples' worth of accuracy:"
    )
    out += [
        f"- {s_} ({n} samples): accuracy {b:.3f} -> {af:.3f} ({(af - b) * n:+.1f} samples), notas {nb:.3f} -> {na:.3f} ({100 * (na - nb):+.1f} points)"
        for s_, n, b, af, nb, na in loses
    ] or ["- none"]
    out.append("")
    if small:
        out.append(f"Sections under {MIN_SAMPLES} samples (listed apart, not used):")
        out += [
            f"- {s_} ({n}): accuracy {b:.3f} -> {af:.3f} ({(af - b) * n:+.1f} samples), notas {nb:.3f} -> {na:.3f} ({100 * (na - nb):+.1f} points)"
            for s_, n, b, af, nb, na in small
        ]
        out.append("")

    reasons = []
    n_acc, n_notas = names[0], names[2]
    if shares[n_notas] < SHARE and shares[n_acc] < SHARE:
        reasons.append(
            f"no real gain: {100 * shares[n_notas]:.1f} % of the notas resamples and {100 * shares[n_acc]:.1f} % of the accuracy resamples are above 0 (needs {100 * SHARE:.0f} % of one)"
        )
    for name in (n_notas, n_acc):
        if highs[name] < 0:
            reasons.append(f"{name} is significantly down (97.5 % percentile {highs[name]:+.4f})")
    if point[2] < -MAX_NOTAS_DOWN:
        reasons.append(f"the notas change is {100 * point[2]:+.2f} points (needs at least -0.2)")
    if loses:
        reasons.append("section(s) lose too much: " + ", ".join(r[0] for r in loses))
    out.append("**Verdict: KEEP**" if not reasons else "**Verdict: DROP** (" + "; ".join(reasons) + ")")
    out.append(
        f"(share above 0: notas {100 * shares[n_notas]:.1f} %, accuracy {100 * shares[n_acc]:.1f} %, intra-muestra {100 * shares[names[1]]:.1f} % (information only))"
    )
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
