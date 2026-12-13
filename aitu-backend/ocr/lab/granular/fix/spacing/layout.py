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


def build(reading: str, boxes: dict, scene: dict | None = None, crop: str | None = None) -> dict:
    """The layout of one reading (text of the ``.ann``) from its boxes (and its crop scene, optional)."""
    ann = parse(reading)
    grace_of: dict[tuple[int, str, int], bool] = {}
    for col in ann.columns:
        for staff, units in col.parts.items():
            for ui, u in enumerate(units):
                grace_of[((col.line or 0) - 1, staff, ui)] = u.size in GRACE_SIZES
    by_line: dict[int, dict] = {}
    for h in boxes.get("heads", []):
        if h.get("est") or not h.get("box"):
            continue
        x0, _, x1, _ = h["box"]
        rec = by_line.setdefault(h["line"], {"main": [], "graces": {}})
        if grace_of.get((h["line"], h["part"], h["unit"]), False):
            rec["graces"].setdefault(h["part"], []).append((x0 + x1) / 2)
        else:
            rec["main"].append((x0, x1))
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
                "x": round(statistics.median((a + b) / 2 for a, b in main), 2) if main else None,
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
