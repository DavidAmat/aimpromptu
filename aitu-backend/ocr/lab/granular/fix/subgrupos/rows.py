"""Heads of the truth in grupos whose members have different figures ("mixed"), and their critical figure / missing rows in a folder of readings (3B.4.8).

A grupo of the truth is mixed when its members do not all have the same figure: those are the heads that a líneas-gruesas count of each own palo decides. ``analyse(set, folder)`` -> (totals, per crop, examples):
``mixed:heads``, ``mixed:figure`` (the head's figure is a critical difference), ``mixed:missing``, the same for ``plain`` (a grupo whose members share one figure) and ``nogrupo``; ``mixed:grupos``, ``grupos``.

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.subgrupos.rows gval /mnt/ssd2/.../scene6/gval/reader
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.metrics import compare

from ... import base4 as B

ANN = Path("dataset/samples/ann")


def grupos_of(ann) -> dict:
    g = defaultdict(list)  # grupo id -> [(column, staff, unit index, unit)]
    for ci, col in enumerate(ann.columns):
        for st, units in col.parts.items():
            for ui, u in enumerate(units):
                if u.grupo is not None:
                    g[u.grupo].append((ci, st, ui, u))
    return g


def analyse(set_name: str, folder, ann_dir: Path = ANN):
    folder = Path(folder)
    tot = Counter()
    per_crop = {}
    examples = []
    for crop in B.crops_of(set_name):
        r = folder / f"{crop}.ann"
        t = ann_dir / f"{crop}.ann"
        if not r.exists() or not t.exists():
            continue
        c = compare(t.read_text(), r.read_text())
        g = grupos_of(c.truth)
        mixed = {k for k, v in g.items() if len({u.figure for *_, u in v}) > 1}
        unitkey = {}
        for k, v in g.items():
            for ci, st, ui, u in v:
                unitkey[(ci, st, ui)] = k
        n = Counter()
        for h in c.heads:
            k = unitkey.get((h.truth.column, h.truth.staff, h.truth.unit))
            cls = "nogrupo" if k is None else ("mixed" if k in mixed else "plain")
            n[cls + ":heads"] += 1
            if h.partner is None:
                n[cls + ":missing"] += 1
            elif "figure" in h.critical:
                n[cls + ":figure"] += 1
                if cls == "mixed":
                    examples.append((crop, h.truth.line, h.truth.text, h.partner.text))
        n["mixed:grupos"] = len(mixed)
        n["grupos"] = len(g)
        per_crop[crop] = n
        tot.update(n)
    return tot, per_crop, examples


if __name__ == "__main__":
    tot, pc, ex = analyse(sys.argv[1], sys.argv[2])
    print(sys.argv[1], dict(sorted(tot.items())))
    crops = Counter({c: n["mixed:figure"] for c, n in pc.items() if n["mixed:figure"]})
    print("crops with mixed:figure rows:", len(crops), crops.most_common(30))
    for e in ex if len(sys.argv) > 3 else []:
        print(e)
