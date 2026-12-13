"""Count the faults of alignment of a folder of readings (3B.4.17): the minor ``column`` rows, the drawing's position error, the symmetry of grupos.

    cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr:src taskset -c 26-29 .venv/bin/python -m lab.granular.fix.columns.count --set gval \\
        [--readings DIR] [--name LABEL] [--out DIR] [--no-draw] [--set-flag module:ATTR=value]

``--readings`` default: scene-8's (``scene8/<set>/final/reader/``). Per crop of the set (the bad crops left out):

- ``column``: the rows of kind ``head:column`` (minor) of ``reader.measure.diff_rows`` against the truth, with their lines and text;
- ``pos``: ``fix.spacing.measure.crop_stats`` of the drawing with the layout (``drawing.draw(ann, layout=...)``: mean / max error of the heads, staff spaces),
  ``rendering-position`` = mean > 0.5 or max > 2.0 (``fix.spacing.rules``);
- ``sym``: the symmetry of the grupos (``symmetry``): every three members in a row of one grupo whose printed gaps are equal (``SYM_PRINT``) and the
  drawn gaps; a triple is broken when the drawn gaps differ by more than ``SYM_DRAW`` (staff spaces).

Written to ``<out>/<name>/<set>/``: ``crops.jsonl`` (a row a crop), ``summary.md``. Default ``out`` = ``/mnt/ssd2/aimpromptu/ocr/granular/fix/columns/count``.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

from aitu_ocr.annotation import parse
from aitu_ocr.metrics import compare

from ...base4 import crops_of
from ...full import sets as full_sets
from ...reader import measure as RM
from ..crops.filter import bad_crops
from ..spacing import layout as LY
from ..spacing import measure as SM
from ..spacing import rules as SR
from . import geom as G

OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/columns/count")
S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")
SPACE = 24.0
#: Two printed gaps of a grupo are equal when they differ by at most this share of their mean (and at most SYM_PRINT_SS staff spaces).
SYM_PRINT = 0.12
SYM_PRINT_SS = 0.25
#: ... and a drawing keeps them equal when the drawn gaps differ by at most this many staff spaces.
SYM_DRAW = 0.35


def units_of(ann, boxes: dict) -> dict:
    """{(line, part, unit): {"col", "stem", "grupo", "size", "signs", "boxes": [box by head index], "names"}} of a reading with its boxes."""
    out = {}
    for ci, col in enumerate(ann.columns):
        line = (col.line or 0) - 1
        for part, units in col.parts.items():
            for ui, u in enumerate(units):
                out[(line, part, ui)] = {"col": ci, "stem": u.stem, "grupo": u.grupo, "size": u.size, "figure": u.figure,
                                         "signs": [h.sign for h in u.heads], "boxes": [None] * len(u.heads), "names": [h.name for h in u.heads]}
    for h in boxes.get("heads", []):
        k = (h["line"], h["part"], h["unit"])
        if k in out and not h.get("est") and h.get("box") and h["head"] < len(out[k]["boxes"]):
            out[k]["boxes"][h["head"]] = h["box"]
    return out


def unit_anchor(u: dict, xs: list | None = None) -> tuple[float | None, int | None]:
    """(x, the index of the head that places it) of a unit: its stem side (``geom.anchor``); ``xs`` (one x a head, or None) instead of the box centres."""
    idx = [i for i, b in enumerate(u["boxes"]) if b is not None]
    if not idx:
        return None, None
    nb = G.normal_heads([u["boxes"][i] for i in idx], G.stem_up(u["stem"]))
    k = idx[nb[0]] if nb else idx[0]
    if xs is None:
        return statistics.fmean(G.cx(u["boxes"][idx[i]]) for i in nb), k
    vals = [xs[idx[i]] for i in nb if xs[idx[i]] is not None]
    return (statistics.fmean(vals), k) if vals else (None, k)


def symmetry(ann, boxes: dict, rows: list[dict] | None) -> list[dict]:
    """Every three members in a row of one grupo (one pentagrama, one b id, no nota de adorno) with equal printed gaps:
    [{"part", "grupo", "lines", "printed": [g1, g2], "drawn": [d1, d2] | None, "broken": bool}] (staff spaces). ``rows`` = ``spacing.measure.positions``."""
    us = units_of(ann, boxes)
    drawn: dict = {}
    for r in rows or []:
        drawn[(r["line"], r["part"], r["unit"], r["head"])] = r["drawn"]
    grupos: dict = {}
    for k, u in us.items():
        if u["grupo"] is None or u["size"] in ("gr", "gr/"):
            continue
        grupos.setdefault((k[1], u["grupo"]), []).append(k)
    out = []
    for (part, gid), ks in grupos.items():
        ks.sort(key=lambda k: us[k]["col"])
        pts = []
        for k in ks:
            x, _ = unit_anchor(us[k])
            n = len(us[k]["boxes"])
            dx, _ = unit_anchor(us[k], [drawn.get((k[0], k[1], k[2], j)) for j in range(n)]) if rows is not None else (None, None)
            pts.append((k, x, dx))
        for a, b, c in zip(pts, pts[1:], pts[2:]):
            if a[1] is None or b[1] is None or c[1] is None:
                continue
            g1, g2 = (b[1] - a[1]) / SPACE, (c[1] - b[1]) / SPACE
            if g1 <= 0 or g2 <= 0:
                continue
            m = (g1 + g2) / 2
            if abs(g1 - g2) > min(SYM_PRINT * m, SYM_PRINT_SS):
                continue
            d = None if None in (a[2], b[2], c[2]) else [round(b[2] - a[2], 3), round(c[2] - b[2], 3)]
            out.append({"part": part, "grupo": gid, "lines": [a[0][0], b[0][0], c[0][0]], "printed": [round(g1, 3), round(g2, 3)], "drawn": d,
                        "broken": d is not None and abs(d[0] - d[1]) > SYM_DRAW})
    return out


def crop_row(crop: str, readings: Path, draw: bool = True) -> dict:
    ap, bp = readings / f"{crop}.ann", readings / f"{crop}.boxes.json"
    text = ap.read_text() if ap.is_file() else ""
    cmp_ = compare((full_sets.ANN / f"{crop}.ann").read_text(), text)
    rows = RM.diff_rows(cmp_, crop, None)
    row = {"crop": crop,
           "column": [{"t": r["truth_line"], "r": r["read_line"], "detail": r["detail"]} for r in rows if r["kind"] == "head:column"],
           "critical": sum(r["severity"] == "critical" for r in rows)}
    if not (draw and bp.is_file() and text):
        return row
    boxes = json.loads(bp.read_text())
    ann = parse(text)
    try:
        lay = LY.build(text, boxes, None, crop)
        pr = SM.positions(text, boxes, lay)
        st = SM.crop_stats(pr)
        row["pos"] = {"mean": st["mean_all"], "max": st["max_all"], "worst": st["worst"][:2]}
        row["rendering_position"] = st["mean_all"] is not None and (st["mean_all"] > SR.LIMIT_MEAN or st["max_all"] > SR.LIMIT_MAX)
    except Exception as e:  # noqa: BLE001 - a drawing that fails is counted
        row["draw_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        pr = None
    sym = symmetry(ann, boxes, pr)
    row["sym"] = {"triples": len(sym), "broken": [s for s in sym if s["broken"]]}
    return row


def summarize(rows: list[dict], name: str, set_name: str) -> str:
    col = [r for r in rows if r["column"]]
    pos = [r for r in rows if r.get("pos") and r["pos"]["mean"] is not None]
    means = [r["pos"]["mean"] for r in pos]
    maxs = [r["pos"]["max"] for r in pos]
    tri = sum(r.get("sym", {}).get("triples", 0) for r in rows)
    brk = sum(len(r.get("sym", {}).get("broken", [])) for r in rows)
    L = [f"# alignment counts: {name} on {set_name}", "",
         f"- crops {len(rows)}; critical rows {sum(r['critical'] for r in rows)}",
         f"- column rows {sum(len(r['column']) for r in rows)} in {len(col)} crops",
         f"- pos (drawing with the layout): mean of crop means {statistics.fmean(means):.4f}, mean of crop max {statistics.fmean(maxs):.4f}, median max {statistics.median(maxs):.4f}; "
         f"rendering-position {sum(bool(r.get('rendering_position')) for r in rows)}; drawing errors {sum('draw_error' in r for r in rows)}" if pos else "- pos: none",
         f"- symmetry: {tri} triples printed equal, {brk} drawn unequal (> {SYM_DRAW} staff space) in {sum(bool(r.get('sym', {}).get('broken')) for r in rows)} crops", "",
         "## column rows", ""]
    for r in col:
        L.append(f"- {r['crop']}: " + "; ".join(f"t{c['t']} r{c['r']} {c['detail']}" for c in r["column"]))
    L += ["", "## worst pos (mean > 0.3 or max > 1.5)", ""]
    for r in sorted(pos, key=lambda r: -r["pos"]["mean"]):
        if r["pos"]["mean"] > 0.3 or r["pos"]["max"] > 1.5:
            L.append(f"- {r['crop']}: mean {r['pos']['mean']:.3f} max {r['pos']['max']:.3f} worst {r['pos']['worst']}")
    L += ["", "## broken symmetry", ""]
    for r in rows:
        for s in r.get("sym", {}).get("broken", []):
            L.append(f"- {r['crop']} {s['part']} b{s['grupo']} lines {s['lines']}: printed {s['printed']} drawn {s['drawn']}")
    return "\n".join(L) + "\n"


def run(set_name: str, readings: Path, name: str, out: Path = OUT, draw: bool = True, only: set | None = None) -> list[dict]:
    bad = bad_crops()
    crops = [c for c in crops_of(set_name) if c not in bad and (only is None or c in only)]
    dest = out / name / set_name
    dest.mkdir(parents=True, exist_ok=True)
    rows = []
    with open(dest / "crops.jsonl", "w") as f:
        for i, c in enumerate(crops):
            r = crop_row(c, readings, draw)
            rows.append(r)
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            if (i + 1) % 100 == 0:
                print(f"{i + 1}/{len(crops)}", file=sys.stderr, flush=True)
    (dest / "summary.md").write_text(summarize(rows, name, set_name))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, choices=("gval", "gtrain", "pdev"), dest="set_name")
    ap.add_argument("--readings", type=Path, default=None)
    ap.add_argument("--name", default="scene8")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--no-draw", action="store_true")
    ap.add_argument("--crops", default=None)
    ap.add_argument("--set-flag", action="append", default=[], help="module:ATTR=value (as scene8.run8), e.g. lab.granular.fix.spacing.layout:STEM_X=1")
    a = ap.parse_args(argv)
    from ...scene8.run8 import _flag

    for f in a.set_flag:
        _flag(f)
    rd = a.readings or S8 / a.set_name / "final" / "reader"
    run(a.set_name, rd, a.name, a.out, not a.no_draw, set(a.crops.split(",")) if a.crops else None)
    print("\n".join((a.out / a.name / a.set_name / "summary.md").read_text().splitlines()[:7]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
