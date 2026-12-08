"""Phase 3.1 (subphase 3.1.1): the ``dev`` split, carved out of ``train``, written to ``<dataset>/splits-3.1.csv`` (columns ``crop,split``).

Why: every round of Phase 4 tuned prompts and thresholds on the same val crops (over-tuning). From now on prompts, hints and thresholds
are tuned on ``dev``; ``val`` only decides; networks train on train minus dev.

- ``splits.csv`` (made by ``make_splits.py``) is read and never edited. Its val, test and held crops stay as they are.
- About 150 train crops with a ground truth (``ann/<crop>.ann``) move to ``dev``, by WHOLE page groups (``make_splits.groups``: a page and
  the pages its ``same_as`` links it to are one group), so no page group is in both dev and train.
- Stratified by section (a crop is in a section when it has an accepted sample of it): each section gets at least its share of train
  crops among the dev crops; the 5 hardest sections (lowest accuracy in ``--hard-metrics``, the try2 val run) 1.5 times that share;
  never more than 30 % of a section's train crops. Groups are picked greedily (most missing section crops per crop, new PDFs first),
  ties by a hash seeded with 20261207, so the result is deterministic.

Result (2026-12-07): 154 crops moved to dev (150 with a truth, on 104 page groups from 45 PDFs; 4 more crops with no truth on the same pages),
train 948, val 261, test 171. Every section has a larger share among the dev crops than among the train crops; trinos, pentagramas-extra,
tresillos, octavas and densidad (the 5 hardest) about 1.8 times. The loader and ``lab.bench`` read this file with ``--splits`` or
``AITU_SPLITS``; without it they read ``splits.csv`` as before (val: 243 crops, 695 samples, unchanged). ``--split train`` with the new file
is train minus dev.

Run from ``aitu-backend``: ``PYTHONPATH=ocr .venv/bin/python ocr/lab/make_splits_31.py [--dataset ocr/dataset/samples] [--total 150]``
Use it with ``python -m lab.bench --split dev --splits ocr/dataset/samples/splits-3.1.csv`` (or ``AITU_SPLITS=...``).
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_splits import groups  # noqa: E402

OCR = Path(__file__).resolve().parents[1]
SEED = 20261207
HARD_METRICS = "/mnt/ssd2/aimpromptu/ocr/runs/mixed-try2-hints-val/val/metrics.json"
N_HARD = 5
HARD_FACTOR = 1.5
CAP = 0.30
MIN_PDFS = 15


def _h(key: str) -> int:
    return int(hashlib.sha1(f"{SEED}:{key}".encode()).hexdigest(), 16)


def build(folder: Path, total: int, hard_metrics: Path):
    split_of = {r["crop"]: r["split"] for r in csv.DictReader(open(folder / "splits.csv", encoding="utf-8"))}
    crops = {}
    for line in folder.joinpath("crops.jsonl").read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        crops[c["id"]] = c
    sections: dict[str, set[str]] = collections.defaultdict(set)  # crop -> its sections
    nsamples: dict[tuple[str, str], int] = collections.Counter()  # (crop, section) -> accepted samples
    for line in folder.joinpath("samples.jsonl").read_text(encoding="utf-8").splitlines():
        s = json.loads(line)
        if s.get("status") == "accepted":
            sections[s["crop"]].add(s["section"])
            nsamples[(s["crop"], s["section"])] += 1
    root = groups()

    def group_of(cid: str):
        c = crops[cid]
        key = (c.get("pdf_id") or c["pdf"], int(c["page"]))
        return root.get(key, key)

    eligible = [c for c, s in split_of.items() if s == "train" and (folder / "ann" / f"{c}.ann").is_file()]
    by_group: dict[tuple, list[str]] = collections.defaultdict(list)
    for c in eligible:
        by_group[group_of(c)].append(c)
    n_train = len(eligible)
    train_sec = collections.Counter(s for c in eligible for s in sections[c])
    acc = json.load(open(hard_metrics))["sections"]
    hard = [k for k, _ in sorted(acc.items(), key=lambda kv: kv[1]["accuracy"])[:N_HARD]]
    share = {s: n / n_train for s, n in train_sec.items()}
    mult = {s: (HARD_FACTOR if s in hard else 1.0) for s in train_sec}
    cap = {s: math.floor(CAP * n) for s, n in train_sec.items()}

    dev_sec: collections.Counter = collections.Counter()
    dev_crops: list[str] = []
    dev_groups: set = set()
    dev_pdfs: set[str] = set()

    def deficit(s: str) -> int:
        want = math.ceil(share[s] * mult[s] * max(total, len(dev_crops)))
        return max(0, min(want, cap[s]) - dev_sec[s])

    while True:
        best = None
        for g, members in by_group.items():
            if g in dev_groups:
                continue
            add = collections.Counter(s for c in members for s in sections[c])
            if any(dev_sec[s] + n > cap[s] for s, n in add.items()):
                continue
            gain = sum(min(n, deficit(s)) * mult[s] for s, n in add.items())
            new_pdfs = {crops[c].get("pdf_id") or crops[c]["pdf"] for c in members} - dev_pdfs
            if gain <= 0 and not (len(dev_crops) < total and not any(deficit(s) for s in share)):
                continue
            if len(dev_crops) + len(members) > total * 1.25 and gain <= 0:
                continue
            score = (gain + 0.5 * len(new_pdfs)) / len(members)
            key = (score, -_h(f"{g[0]}:{g[1]}"))
            if best is None or key > best[0]:
                best = (key, g, members, add)
        if best is None:
            break
        _, g, members, add = best
        dev_groups.add(g)
        dev_crops += members
        dev_sec.update(add)
        dev_pdfs |= {crops[c].get("pdf_id") or crops[c]["pdf"] for c in members}
        if len(dev_crops) >= total and not any(deficit(s) for s in share):
            break
    # whole page groups: a train crop with no ground truth on a dev page goes to dev too
    out = {c: ("dev" if s == "train" and group_of(c) in dev_groups else s) for c, s in split_of.items()}
    return dict(split_of=split_of, out=out, crops=crops, sections=sections, nsamples=nsamples, group_of=group_of,
                dev_crops=dev_crops, dev_groups=dev_groups, dev_pdfs=dev_pdfs, eligible=eligible, train_sec=train_sec,
                hard=hard, share=share, root=root)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(OCR / "dataset/samples"))
    ap.add_argument("--total", type=int, default=150)
    ap.add_argument("--hard-metrics", default=HARD_METRICS)
    a = ap.parse_args(argv)
    folder = Path(a.dataset)
    r = build(folder, a.total, Path(a.hard_metrics))
    split_of, out, sections, nsamples = r["split_of"], r["out"], r["sections"], r["nsamples"]
    dev = set(r["dev_crops"])  # the dev crops with a ground truth (the table and the checks)
    n_moved = sum(1 for c, s in out.items() if s == "dev")

    # checks
    group_of, crops = r["group_of"], r["crops"]
    dev_g = {group_of(c) for c in dev}
    train_g = {group_of(c) for c, s in out.items() if s == "train"}
    ok_groups = not (dev_g & train_g)
    ok_frozen = all(out[c] == s for c, s in split_of.items() if s != "train") and all(
        split_of[c] == "train" for c, s in out.items() if s == "dev"
    )
    ok_pdfs = len(r["dev_pdfs"]) >= MIN_PDFS
    ok_cap = all(
        len([c for c in dev if s in sections[c]]) <= math.floor(CAP * n) for s, n in r["train_sec"].items()
    )
    ok_set = set(out) == set(split_of)

    with open(folder / "splits-3.1.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["crop", "split"])
        w.writerows(sorted(out.items()))

    print(f"{'section':<22}{'train before':>13}{'dev crops':>10}{'dev samples':>12}{'train after':>12}{'dev share':>10}{'train share':>12}")
    nd = len(dev)
    for s in sorted(r["train_sec"], key=lambda s: -r["train_sec"][s]):
        dc = sum(1 for c in dev if s in sections[c])
        ds = sum(nsamples[(c, s)] for c in dev)
        tb = r["train_sec"][s]
        mark = " *" if s in r["hard"] else ""
        print(f"{s + mark:<22}{tb:>13}{dc:>10}{ds:>12}{tb - dc:>12}{dc / nd:>10.3f}{r['share'][s]:>12.3f}")
    print(f"{'(all crops)':<22}{len(r['eligible']):>13}{nd:>10}{sum(nsamples[(c, s)] for c in dev for s in sections[c]):>12}{len(r['eligible']) - nd:>12}")
    print("* = hard section (try2 val):", ", ".join(r["hard"]))
    print(f"dev: {nd} crops, {len(r['dev_groups'])} page groups, {len(r['dev_pdfs'])} PDFs")
    print(f"crops moved to dev in splits-3.1.csv: {n_moved} ({n_moved - nd} without a ground truth, on the same pages)")
    print("counts:", dict(collections.Counter(out.values())))
    share_ok = all(
        sum(1 for c in dev if s in sections[c]) / nd >= r["share"][s] - 1e-9 for s in r["train_sec"]
    )
    for name, ok in [("no page group in dev and train", ok_groups), ("val/test/held untouched, only train moved", ok_frozen),
                     (f"dev from >= {MIN_PDFS} PDFs", ok_pdfs), ("<= 30% of a section's train crops", ok_cap),
                     ("every crop of splits.csv present", ok_set), ("each section share in dev >= its share in train", share_ok)]:
        print(("PASS " if ok else "FAIL ") + name)
    return 0 if all([ok_groups, ok_frozen, ok_pdfs, ok_cap, ok_set]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
