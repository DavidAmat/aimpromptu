"""The critical rows of the family "notas de adorno with zoom" (3B.4.9) in a folder of readings: every critical row whose truth head or read head is a nota de adorno (gr, gr/).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.adornos.zoomfam <readings dir> [--base <readings dir>] [--json out.json] [--list]

Classes (truth unit size / read unit size / the row's kind):
- ``not-adorno``: a printed nota de adorno read as a normal or ``sm`` note whose figure differs (the adorno was not found as an adorno: the critical ``head:figure`` of the user's chopin variations p0010);
- ``head-missing``: a head of a nota de adorno not read at all (``head-column``: read, in another column; ``head-place``: read a step away); ``head-extra``: a read adorno head that matches no truth head;
- ``invented``: a normal note read as an adorno with another figure;
- ``sign`` / ``puntillos`` / other kinds: the row's own kind, of an adorno unit.
Figure differences between two adornos are minor in the measure (``aitu_ocr.metrics.compare``: "adorno-figure"); they are counted apart (``adorno-figure``, minor) because hard rule 9 is about them."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from aitu_ocr.metrics import compare

ANN = Path(__file__).resolve().parents[4] / "dataset" / "samples" / "ann"
ADORNO = ("gr", "gr/")


def _unit(ann, ref):
    try:
        return ann.columns[ref.column].parts[ref.staff][ref.unit]
    except (IndexError, KeyError, AttributeError):
        return None


def _letters(t: str) -> str:
    return t.lstrip("#bnx~=")


def _why_missing(c, t) -> str:
    """a missing adorno head: ``head-column`` when an unmatched read head of the same pentagrama has its name (the head is read, in another column), ``head-place`` when one stands a step
    away (the small head's place), else ``head-missing`` (not read at all)"""
    ex = [r for r in c.extra_heads if r.staff == t.staff]
    if any(_letters(r.text) == _letters(t.text) for r in ex):
        return "head-column"
    if t.place is not None and any(r.place is not None and abs(r.place - t.place) == 1 for r in ex):
        return "head-place"
    return "head-missing"


def rows_of(truth: str, read: str, crop: str = "") -> list[dict]:
    c = compare(truth, read)
    out = []
    if c.unreadable:
        return out
    for h in c.heads:
        tu = _unit(c.truth, h.truth)
        ru = _unit(c.read, h.read) if h.read is not None else None
        ta = tu is not None and tu.size in ADORNO
        ra = ru is not None and ru.size in ADORNO
        if not (ta or ra):
            continue
        base = {"crop": crop, "head": h.truth.text, "line": h.truth.line, "truth": f"{tu.figure} {tu.size}" if tu else "-",
                "read": f"{ru.figure} {ru.size or ''}".strip() if ru else "-"}
        if h.read is None:
            out.append({**base, "severity": "critical", "cls": _why_missing(c, h.truth)})
            continue
        for f in h.critical:
            cls = f
            if f == "figure":
                cls = "not-adorno" if ta and not ra else "invented" if ra and not ta else "figure"
            out.append({**base, "severity": "critical", "cls": cls})
        if "adorno-figure" in h.minor:
            out.append({**base, "severity": "minor", "cls": "adorno-figure"})
    for r in c.extra_heads_critical:
        ru = _unit(c.read, r)
        if ru is not None and ru.size in ADORNO:
            out.append({"crop": crop, "head": r.text, "line": r.line, "truth": "-", "read": f"{ru.figure} {ru.size}", "severity": "critical", "cls": "head-extra"})
    return out


def family(folder: Path) -> list[dict]:
    folder = Path(folder)
    folder = folder / "reader" if (folder / "reader").is_dir() else folder
    out = []
    for f in sorted(folder.glob("*.ann")):
        t = ANN / f"{f.stem}.ann"
        if t.exists():
            out += rows_of(t.read_text(), f.read_text(), f.stem)
    return out


def summary(rows: list[dict]) -> dict:
    crit = [r for r in rows if r["severity"] == "critical"]
    return {"critical": len(crit), "by_class": dict(Counter(r["cls"] for r in crit).most_common()), "crops": len({r["crop"] for r in crit}),
            "adorno_figure_minor": sum(1 for r in rows if r["cls"] == "adorno-figure")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("readings")
    ap.add_argument("--base", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    rows = family(Path(a.readings))
    print(json.dumps(summary(rows), ensure_ascii=False))
    if a.list:
        for r in rows:
            if r["severity"] == "critical" or r["cls"] == "adorno-figure":
                print(f"  {r['severity'][:4]} {r['cls']:13} {r['crop']} l{r['line']} {r['head']}: {r['truth']} -> {r['read']}")
    if a.base:
        b = family(Path(a.base))
        print("base:", json.dumps(summary(b), ensure_ascii=False))
        ca = Counter(r["crop"] for r in rows if r["severity"] == "critical")
        cb = Counter(r["crop"] for r in b if r["severity"] == "critical")
        better = sorted(k for k in set(ca) | set(cb) if ca[k] < cb[k])
        worse = sorted(k for k in set(ca) | set(cb) if ca[k] > cb[k])
        print(f"crops better {len(better)} worse {len(worse)}")
        for k in worse:
            print("  worse", k, cb[k], "->", ca[k])
        for k in better:
            print("  better", k, cb[k], "->", ca[k])
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": summary(rows), "rows": rows}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
