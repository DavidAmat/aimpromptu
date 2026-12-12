"""The figure rows of the family "dense passages" (3B.4.3) in a reader run: every critical ``head:figure`` row of ``diffs.csv`` with the truth unit and the read unit.

    cd aitu-backend/ocr && ../.venv/bin/python -m lab.granular.fix.zoom.rows <run dir or run name> [--base <run>] [--csv out.csv]

A row is classed by the truth unit: ``adorno`` (gr / gr/), ``grupo`` (b<id>), ``suelta``; ``dense`` when the truth grupo has 6 members or more, or its figure is 32 or shorter.
With ``--base``: the rows of both runs, per crop, and the crops better / worse on the family.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.annotation import Column, parse

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/granular/reader/runs")
ANN = Path(__file__).resolve().parents[4] / "dataset" / "samples" / "ann"


def run_dir(r: str) -> Path:
    p = Path(r)
    return p if p.is_absolute() else RUNS / r


def _name(h) -> str:
    return f"{h.letter}{h.octave}"


def _strip(s: str) -> str:
    return re.sub(r"^[~#bnx]+|^bb", "", s.strip())


def _unit_at(ann, line: int, name: str):
    """the unit of the column written at ``line`` (1-based) that holds a head named ``name`` -> (part, unit, grupo size) or None"""
    for c in ann.lines:
        if isinstance(c, Column) and c.line == line:
            for part, units in c.parts.items():
                for u in units:
                    if any(_name(h) == name for h in u.heads):
                        size = None
                        if u.grupo is not None:
                            size = sum(1 for cc in ann.lines if isinstance(cc, Column) for uu in cc.parts.get(part, []) if uu.grupo == u.grupo)
                        return part, u, size
    return None


def _desc(u) -> str:
    if u is None:
        return "-"
    s = str(u.figure)
    if u.counts:
        s += f"={u.counts[0]}/{u.counts[1]}"
    if u.grupo is not None:
        s += f" b{u.grupo}"
    if u.size:
        s += f" {u.size}"
    return s


def _diffs_of_readings(folder: Path):
    """the rows of ``diffs.csv`` (reader measure) computed on a folder of readings ``<crop>.ann`` (a base4 reader folder or a posthoc trial's ``reader/``)"""
    from aitu_ocr.metrics import compare

    from ...reader.measure import diff_rows

    for f in sorted(folder.glob("*.ann")):
        crop = f.stem
        t = ANN / f"{crop}.ann"
        if t.exists():
            yield from diff_rows(compare(t.read_text(), f.read_text()), crop, None)


def family_rows(run: str) -> list[dict]:
    """``run``: a reader run (name or folder with ``diffs.csv`` and ``real/``) or a folder of readings (``*.ann``: base4 ``<set>/reader`` or a trial's ``reader/``)"""
    d = run_dir(run)
    if (d / "diffs.csv").exists():
        real, src = d / "real", csv.DictReader(open(d / "diffs.csv"))
    else:
        d = d / "reader" if (d / "reader").is_dir() else d
        real, src = d, _diffs_of_readings(d)
    out = []
    cache: dict = {}
    for r in src:
        if r["severity"] != "critical" or r["kind"] != "head:figure":
            continue
        crop = r["crop"]
        if crop not in cache:
            rp = real / f"{crop}.ann"
            cache[crop] = (parse((ANN / f"{crop}.ann").read_text()), parse(rp.read_text()) if rp.exists() else None)
        truth, read = cache[crop]
        a, b = (x.strip() for x in r["detail"].split("->"))
        t = _unit_at(truth, int(r["truth_line"]), _strip(a))
        g = _unit_at(read, int(r["read_line"]), _strip(b)) if read and r["read_line"] else None
        tu = t[1] if t else None
        kind = "suelta"
        if tu is not None and tu.size in ("gr", "gr/"):
            kind = "adorno"
        elif tu is not None and tu.grupo is not None:
            kind = "grupo"
        dense = bool(tu is not None and kind != "suelta" and ((t[2] or 0) >= 6 or tu.figure >= 32))
        out.append({"crop": crop, "line": r["truth_line"], "head": a, "kind": kind, "dense": dense, "truth": _desc(tu), "read": _desc(g[1] if g else None),
                    "truth_fig": tu.figure if tu else None, "read_fig": g[1].figure if g else None})
    return out


def summary(rows: list[dict]) -> dict:
    c = Counter((r["kind"], "dense" if r["dense"] else "-") for r in rows)
    swap = Counter((r["kind"], r["truth_fig"], r["read_fig"]) for r in rows)
    return {"rows": len(rows), "by_kind": {f"{k}/{d}": n for (k, d), n in sorted(c.items())},
            "family": sum(1 for r in rows if r["kind"] == "adorno" or r["dense"]),
            "top_swaps": [[f"{k} {a}->{b}", n] for (k, a, b), n in swap.most_common(10)]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--base", default=None)
    ap.add_argument("--csv", default=None)
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args(argv)
    rows = family_rows(a.run)
    print(json.dumps(summary(rows), ensure_ascii=False))
    fam = lambda rr: Counter(r["crop"] for r in rr if r["kind"] == "adorno" or r["dense"])  # noqa: E731
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["crop"])
            w.writeheader()
            w.writerows(rows)
    if a.base:
        b = family_rows(a.base)
        print("base:", json.dumps(summary(b), ensure_ascii=False))
        ca, cb = fam(rows), fam(b)
        better = sorted(k for k in set(ca) | set(cb) if ca[k] < cb[k])
        worse = sorted(k for k in set(ca) | set(cb) if ca[k] > cb[k])
        print(f"crops better {len(better)} worse {len(worse)}")
        for k in worse:
            print("  worse", k, cb[k], "->", ca[k])
        for k in better:
            print("  better", k, cb[k], "->", ca[k])
    else:
        for k, n in fam(rows).most_common(a.top):
            print(n, k)
    return 0


if __name__ == "__main__":
    sys.exit(main())
