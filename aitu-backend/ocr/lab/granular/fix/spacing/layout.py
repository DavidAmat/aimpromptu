"""The printed x of a reading: ``<crop>.layout.json`` beside the ``.ann`` (3B.4.6; the ``.ann`` format does not change).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 28-31 .venv/bin/python -m lab.granular.fix.spacing.layout <dir of .ann + .boxes.json> [--out DIR] [--scenes ROOT --split val]

Built from the reader's ``<crop>.boxes.json`` (crop pixels, 24 px a staff space) and the written ``.ann`` (which units are notas de adorno);
with a crop scene (optional) the boxes of its grupos, adornos and silencios are kept too, for the record (the drawing does not read them).

    {"crop", "space": 24,
     "columns": [{"line": 0-based text line, "x": centre (median) of its heads that are not notas de adorno | null,
                  "x0", "x1": their span | null, "graces": {pentagrama: centre of its notas de adorno}}],
     "bars": [{"line", "x0", "x1"}],
     "clefs": [{"line": 0-based text line of the clef mark, "staff", "x0", "x1"}],
     "grupos": [{"id", "x0", "x1"}], "adornos": [{"id", "x0", "x1", "xc"}], "silencios": [{"id", "x0", "x1", "kind"}]}

``aitu_ocr.drawing.draw(ann, layout=...)`` reads it (``places_of``).
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from aitu_ocr.annotation import Column, Mark, parse

SPACE = 24.0
GRACE_SIZES = ("gr", "gr/")
#: 3B.4.17 (off): a column's x is the median centre of the heads on the stem side of each unit (``fix.columns.geom``): a head that a second
#: moved across its stem does not move the column (off: every head that is not a nota de adorno, as 3B.4.6).
STEM_X = False
#: 3B.4.17: how the x of a column comes from its heads: "heads" (the median centre of its heads, 3B.4.6), "units" (the median of the mean
#: centre of each unit: a chord of three heads weighs as much as the single note above it), "grupo" (the units in a grupo of at least
#: GRUPO_MIN members give the x when the column has one: a chord stays at the place of the grupo it sounds with, the user's rule at G7).
COLUMN_X = "heads"
GRUPO_MIN = 3


def build(reading: str, boxes: dict, scene: dict | None = None, crop: str | None = None) -> dict:
    """The layout of one reading (text of the ``.ann``) from its boxes (and its crop scene, optional)."""
    ann = parse(reading)
    grace_of: dict[tuple[int, str, int], bool] = {}
    grupo_of: dict[tuple[int, str, int], tuple | None] = {}
    size_of: dict[tuple, int] = {}
    for col in ann.columns:
        for staff, units in col.parts.items():
            for ui, u in enumerate(units):
                grace_of[((col.line or 0) - 1, staff, ui)] = u.size in GRACE_SIZES
                g = (staff, u.grupo) if u.grupo is not None and u.size not in GRACE_SIZES else None
                grupo_of[((col.line or 0) - 1, staff, ui)] = g
                if g is not None:
                    size_of[g] = size_of.get(g, 0) + 1
    by_line: dict[int, dict] = {}
    skip = _displaced(ann, boxes) if STEM_X else set()
    for h in boxes.get("heads", []):
        if h.get("est") or not h.get("box"):
            continue
        if (h["line"], h["part"], h["unit"], h["head"]) in skip:
            continue
        x0, _, x1, _ = h["box"]
        rec = by_line.setdefault(h["line"], {"main": [], "graces": {}, "units": {}})
        if grace_of.get((h["line"], h["part"], h["unit"]), False):
            rec["graces"].setdefault(h["part"], []).append((x0 + x1) / 2)
        else:
            rec["main"].append((x0, x1))
            rec["units"].setdefault((h["line"], h["part"], h["unit"]), []).append((x0 + x1) / 2)
    columns = []
    for col in ann.columns:
        line = (col.line or 0) - 1
        rec = by_line.get(line)
        if rec is None:
            continue
        main = rec["main"]
        columns.append(
            {
                "line": line,
                "x": round(_column_x(main, rec["units"], grupo_of, size_of), 2) if main else None,
                "x0": round(min(a for a, _ in main), 2) if main else None,
                "x1": round(max(b for _, b in main), 2) if main else None,
                "graces": {s: round(statistics.median(v), 2) for s, v in rec["graces"].items()},
            }
        )
    bars = [
        {"line": m["line"], "x0": round(m["box"][0], 2), "x1": round(m["box"][2], 2)}
        for m in boxes.get("marks", [])
        if m.get("kind") == "bar" and m.get("box") and not m.get("est")
    ]
    staff_of = {(m.line or 0) - 1: m.staff for m in ann.lines if isinstance(m, Mark) and m.kind == "clef"}
    clefs = [
        {"line": m["line"], "staff": staff_of[m["line"]], "x0": round(m["box"][0], 2), "x1": round(m["box"][2], 2)}
        for m in boxes.get("marks", [])
        if m.get("kind") == "clef" and m.get("box") and not m.get("est") and m.get("line") in staff_of
    ]
    out = {"crop": crop or boxes.get("crop"), "space": SPACE, "columns": columns, "bars": bars, "clefs": clefs}
    if scene is not None:
        out["grupos"] = [{"id": g["id"], "x0": g["box"][0], "x1": g["box"][2]} for g in scene.get("grupos", [])]
        out["adornos"] = [
            {"id": a["id"], "x0": a["box"][0], "x1": a["box"][2], "xc": (a["box"][0] + a["box"][2]) / 2}
            for a in scene.get("adornos", [])
        ]
        out["silencios"] = [
            {"id": s["id"], "x0": s["box"][0], "x1": s["box"][2], "kind": s.get("kind")} for s in scene.get("silencios", [])
        ]
    return out


def _column_x(main: list, units: dict, grupo_of: dict, size_of: dict) -> float:
    """The x of a column (``COLUMN_X``)."""
    if COLUMN_X == "heads" or not units:
        return statistics.median((a + b) / 2 for a, b in main)
    xs = {k: statistics.fmean(v) for k, v in units.items()}
    if COLUMN_X == "grupo":
        g = [x for k, x in xs.items() if grupo_of.get(k) is not None and size_of.get(grupo_of[k], 0) >= GRUPO_MIN]
        if g:
            return statistics.median(g)
    return statistics.median(xs.values())


def _displaced(ann, boxes: dict) -> set:
    """{(line, part, unit, head)} of the heads printed across their stem by a second (``fix.columns.geom``, a head a step from another of its unit)."""
    from ..columns import geom as G

    units: dict[tuple, dict] = {}
    for col in ann.columns:
        for part, us in col.parts.items():
            for ui, u in enumerate(us):
                units[((col.line or 0) - 1, part, ui)] = {"up": G.stem_up(u.stem), "steps": [h.step for h in u.heads], "boxes": {}}
    for h in boxes.get("heads", []):
        k = (h["line"], h["part"], h["unit"])
        if k in units and not h.get("est") and h.get("box"):
            units[k]["boxes"][h["head"]] = h["box"]
    out = set()
    for k, u in units.items():
        idx = sorted(u["boxes"])
        if len(idx) < 2:
            continue
        bs = [u["boxes"][i] for i in idx]
        keep = set(G.normal_heads(bs, u["up"]))
        for j, i in enumerate(idx):
            if j in keep or i >= len(u["steps"]):
                continue
            if any(abs(u["steps"][i] - u["steps"][o]) == 1 for o in idx if o != i and o < len(u["steps"])):
                out.add((*k, i))
    return out


def build_file(ann_path: Path, out_dir: Path | None = None, scene: dict | None = None) -> Path | None:
    """``<crop>.layout.json`` beside the ``.ann`` (or in ``out_dir``); None when the reading has no boxes file."""
    bx = ann_path.with_suffix(".boxes.json")
    if not bx.exists():
        return None
    lay = build(ann_path.read_text(encoding="utf-8"), json.loads(bx.read_text()), scene, ann_path.stem)
    dest = (out_dir or ann_path.parent) / f"{ann_path.stem}.layout.json"
    dest.write_text(json.dumps(lay, indent=0), encoding="utf-8")
    return dest


def load(ann_path: Path) -> dict | None:
    """The layout of a reading: its ``.layout.json`` when written, else built from its ``.boxes.json``; None when neither."""
    p = ann_path.parent / f"{ann_path.stem}.layout.json"
    if p.exists():
        return json.loads(p.read_text())
    bx = ann_path.parent / f"{ann_path.stem}.boxes.json"
    if bx.exists():
        return build(ann_path.read_text(encoding="utf-8"), json.loads(bx.read_text()), None, ann_path.stem)
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("readings", type=Path)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    n = sum(build_file(p, args.out) is not None for p in sorted(args.readings.glob("*.ann")))
    print(f"{n} layouts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
