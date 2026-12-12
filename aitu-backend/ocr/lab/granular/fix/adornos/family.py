"""The measure of the family of 3B.4.2 on a folder of readings (``<crop>.ann``) against the truths: invented adorno heads, wrong adorno places, puntillo rows.

    PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.adornos.family --readings <dir> [--crops-file f] [--out f.json] [--list]

Per crop, from ``aitu_ocr.metrics.compare`` (canonical forms, the same pairing as the reader's measure):
- ``adorno_read``: heads of the reading in a ``gr`` / ``gr/`` unit; ``adorno_truth``: the same in the truth.
- ``adorno_extra`` (**invented**): a read adorno head with no truth partner (critical extra heads; a column shift is not one).
- ``adorno_not_adorno``: a read adorno head whose truth partner is a normal note (size difference).
- ``adorno_place``: a truth adorno head missing while a read adorno head of the same pentagrama in the aligned column (or the same unaligned gap) is extra: the small head
  was seen but placed wrong (counted once per such pair).
- ``adorno_missing``: a truth adorno head with no partner (wrong places included).
- ``puntillo_rows``: critical ``puntillos`` differences (any head); ``puntillo_adorno``: of them, on a head that is an adorno in the reading or the truth.
Every count also lists the crops behind it."""
from __future__ import annotations
import argparse, json
from collections import Counter, defaultdict
from pathlib import Path

from aitu_ocr.annotation import parse
from aitu_ocr.metrics.compare import compare, CRITICAL

TRUTH = Path(__file__).resolve().parents[4] / "dataset" / "samples" / "ann"


def _unit(ann, col, staff, unit):
    return ann.columns[col].parts[staff][unit]


def _is_gr(u) -> bool:
    return (u.size or "").startswith("gr")


def crop_counts(truth_text: str, read_text: str) -> dict:
    c = compare(truth_text, read_text); T, R = c.truth, c.read

    class _N(dict):
        def __missing__(self, k): return 0
    n = _N()
    if c.unreadable: n["unreadable"] = 1; return dict(n)
    for col in R.columns:
        for st, us in col.parts.items():
            for u in us:
                if _is_gr(u): n["adorno_read"] += len(u.heads)
    for col in T.columns:
        for st, us in col.parts.items():
            for u in us:
                if _is_gr(u): n["adorno_truth"] += len(u.heads)
    tcol_of = {r: t for t, r in c.pairs}
    extra_gr = []
    for h in c.extra_heads_critical:
        if _is_gr(_unit(R, h.column, h.staff, h.unit)): n["adorno_extra"] += 1; extra_gr.append(h); n.setdefault("_extra", []).append((h.line, h.staff, h.text))
    miss_gr = []
    for hr in c.heads:
        t = hr.truth; tu = _unit(T, t.column, t.staff, t.unit)
        p = hr.partner
        if p is None:
            if _is_gr(tu): n["adorno_missing"] += 1; miss_gr.append(t); n.setdefault("_missing", []).append((t.line, t.staff, t.text))
        else:
            pu = _unit(R, p.column, p.staff, p.unit)
            if _is_gr(pu) and not _is_gr(tu): n["adorno_not_adorno"] += 1; n.setdefault("_not", []).append((p.line, p.staff, p.text))
        if "puntillos" in hr.critical:
            n["puntillo_rows"] += 1; n.setdefault("_punt", []).append((t.line, p.line if p else None, t.staff, t.text, tu.dots, _unit(R, p.column, p.staff, p.unit).dots if p else None, tu.size, _unit(R, p.column, p.staff, p.unit).size if p else None))
            if _is_gr(tu) or (p is not None and _is_gr(_unit(R, p.column, p.staff, p.unit))): n["puntillo_adorno"] += 1
    # a wrong place: a missing truth adorno head and an extra read adorno head of the same pentagrama in aligned columns (or between the same aligned columns)
    used = set()
    def gap_of_read(rc):
        return sum(1 for t, r in c.pairs if r < rc)
    def gap_of_truth(tc):
        return sum(1 for t, r in c.pairs if t < tc)
    for t in miss_gr:
        for i, h in enumerate(extra_gr):
            if i in used or h.staff != t.staff: continue
            same = tcol_of.get(h.column) == t.column or (h.column not in tcol_of and gap_of_read(h.column) == gap_of_truth(t.column))
            if same: used.add(i); n["adorno_place"] += 1; break
    return dict(n)


def run(readings: Path, crops: list[str] | None = None, truth: Path = TRUTH) -> dict:
    tot = Counter(); by = defaultdict(list); per = {}
    files = sorted(readings.glob("*.ann")) if crops is None else [readings / f"{c}.ann" for c in crops]
    for f in files:
        c = f.stem; tp = truth / f"{c}.ann"
        if not tp.is_file() or not f.is_file(): continue
        r = crop_counts(tp.read_text(), f.read_text()); per[c] = r
        for k, v in r.items():
            if k.startswith("_"): continue
            tot[k] += v
            if v and k not in ("adorno_read", "adorno_truth"): by[k].append(c)
    return {"crops": len(per), "totals": dict(tot), "crops_of": {k: sorted(v) for k, v in by.items()}, "per_crop": per}


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--readings", required=True); ap.add_argument("--crops-file", default=""); ap.add_argument("--out", default=""); ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    crops = [l.strip() for l in Path(a.crops_file).read_text().split() if l.strip()] if a.crops_file else None
    r = run(Path(a.readings), crops)
    if a.out: Path(a.out).write_text(json.dumps(r, indent=1))
    print(json.dumps({"crops": r["crops"], "totals": r["totals"]}))
    if a.list:
        for k, v in r["crops_of"].items(): print(k, len(v), v[:12])


if __name__ == "__main__":
    main()
