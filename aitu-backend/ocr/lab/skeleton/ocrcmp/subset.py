"""A stratified subset of the groups of ``testset.py`` (for the slow engines): per role, spread over the books.

    python -m lab.skeleton.ocrcmp.subset --root $R --work 90 --part 50 --neg 50 --name sub --seed 7
Writes ``<root>/<name>_gids.txt`` and ``<root>/<name>/<mode>/manifest.jsonl`` for every mode of the root (same png paths).
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", required=True)
    ap.add_argument("--work", type=int, default=90)
    ap.add_argument("--part", type=int, default=50)
    ap.add_argument("--neg", type=int, default=50)
    ap.add_argument("--name", default="sub")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    root = Path(a.root)
    groups = [json.loads(ln) for ln in (root / "groups.jsonl").read_text().splitlines() if ln.strip()]
    rng = random.Random(a.seed)
    keep: set[str] = set()
    for role, n in (("work", a.work), ("part", a.part), ("neg", a.neg)):
        pool = [g for g in groups if g["role"] == role]
        by = defaultdict(list)
        for g in pool:
            by[g["book"]].append(g["gid"])
        for v in by.values():
            rng.shuffle(v)
        # round robin over the books, weighted by sqrt(size) through repeated passes
        chosen: list[str] = []
        order = sorted(by, key=lambda b: -len(by[b]))
        while len(chosen) < min(n, len(pool)):
            for b in order:
                if by[b] and len(chosen) < n:
                    chosen.append(by[b].pop())
        keep.update(chosen)
    (root / f"{a.name}_gids.txt").write_text("\n".join(sorted(keep)))
    for man in root.glob("*/manifest.jsonl"):
        if man.parent.name == a.name:
            continue
        rows = [json.loads(ln) for ln in man.read_text().splitlines() if ln.strip()]
        sel = [r for r in rows if r["gid"] in keep]
        out = root / a.name / man.parent.name
        out.mkdir(parents=True, exist_ok=True)
        (out / "manifest.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sel))
        print(man.parent.name, len(sel), "crops")
    print(len(keep), "groups")


if __name__ == "__main__":
    main()
