"""Clef changes at their printed place (3B.4.10): which crops the switch changes, and what it does to them.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 26-29 .venv/bin/python -m lab.granular.fix.spacing.clefs --readings DIR [--share 0 0.5 1] [--out FILE]

For each crop of ``--readings`` (``.ann`` + ``.boxes.json``): the clef marks, the crops whose reading ``drawing.clefs_placed`` changes
(per ``CLEF_SHARE``), and for those crops the position error (``measure``) and the ink overlaps with the switch off and on. A crop the
switch does not change draws the same either way (one JSON row a crop changed, ``--out``).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aitu_ocr import drawing as D
from aitu_ocr.annotation import Mark, parse

from . import layout as LY
from . import measure as M


def clef_marks(text: str) -> int:
    return sum(isinstance(m, Mark) and m.kind == "clef" for m in parse(text).lines)


def moved(text: str, lay: dict) -> list[tuple[int, int]]:
    """[(line of the clef, columns it passed: > 0 right, < 0 left)] of the reading under the current ``D.CLEF_SHARE``."""
    a = parse(text)
    b = D.clefs_placed([a], lay)[0]
    if b is a:
        return []
    out = []
    ia = [x for x in a.lines]
    for k, m in enumerate(b.lines):
        if isinstance(m, Mark) and m.kind == "clef":
            i = next(n for n, x in enumerate(ia) if x is m)
            out.append((m.line, sum(1 for x in b.lines[i:k] if not isinstance(x, Mark)) if k > i else -sum(1 for x in b.lines[k:i] if not isinstance(x, Mark))))
    return [o for o in out if o[1]]


def clef_error(text: str, lay: dict, offset: float) -> float | None:
    """Mean |drawn x - printed x - offset| (staff spaces) of the drawn clef changes (engine glyphs ``?ClefChange``) against the
    printed clef boxes, matched in x order (None: no clef change, or a different number drawn, e.g. a drawing on several lines)."""
    from aitu_backend.sheet.engrave import frames as E
    from aitu_backend.sheet.engrave.glyphs import box

    out, _, _ = M.draw_heads(text, lay)
    eng = E.draw(E.plan(out.sheet, D._options(out.width, out.places)))
    drawn = sorted(
        x + (box(name).left + box(name).right) * sc / 2
        for sysm in eng.systems for p in sysm.prims if p.kind == "g" and "ClefChange" in str(p.data[0])
        for name, x, _, sc, _ in [p.data]
    )
    printed = sorted((c["x0"] + c["x1"]) / 2 / LY.SPACE for c in lay.get("clefs", []))
    if not printed or len(drawn) != len(printed):
        return None
    return round(sum(abs(d - o - offset) for d, o in zip(drawn, printed)) / len(drawn), 3)


def stats(text: str, boxes: dict, lay: dict, on: bool) -> dict:
    D.CLEF_PLACE = on
    try:
        rows = M.positions(text, boxes, lay)
        st = M.crop_stats(rows)
        return {"mean": st["mean_all"], "max": st["max_all"], "order": st["order"], "overlaps": M.overlap_count(text, lay), "overlaps_more": M.overlap_count(text, lay, True),
                "clef": clef_error(text, lay, st["offset"] or 0.0)}
    except M.DrawError as e:
        return {"error": str(e)[:150]}
    finally:
        D.CLEF_PLACE = False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--readings", type=Path, required=True)
    ap.add_argument("--share", type=float, nargs="+", default=None, help="CLEF_SHARE values (default: drawing.CLEF_SHARE)")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    a.share = a.share or [D.CLEF_SHARE]
    names = sorted(p.name[: -len(".ann")] for p in a.readings.glob("*.ann") if (a.readings / (p.name[:-4] + ".boxes.json")).is_file())
    clefs = sum(clef_marks((a.readings / f"{c}.ann").read_text(encoding="utf-8")) for c in names)
    print(f"{len(names)} crops, {clefs} clef marks")
    rows = []
    for share in a.share:
        D.CLEF_SHARE = share
        ch = []
        for c in names:
            text = (a.readings / f"{c}.ann").read_text(encoding="utf-8")
            boxes = json.loads((a.readings / f"{c}.boxes.json").read_text())
            lay = LY.build(text, boxes, None, c)
            mv = moved(text, lay)
            if not mv:
                continue
            off, on = stats(text, boxes, lay, False), stats(text, boxes, lay, True)
            svg = [D.draw(text, layout=lay, clef_place=v).svg for v in (False, True)]
            ch.append({"crop": c, "share": share, "moved": mv, "off": off, "on": on, "svg_changed": svg[0] != svg[1]})
        rows += ch
        print(f"share {share}: {len(ch)} crops with a clef moved in the text, {sum(r['svg_changed'] for r in ch)} whose drawing changes")
        for r in ch:
            f = lambda s: s.get("error") or f"mean {s['mean']:.3f} max {s['max']:.2f} order {s['order']} ov {s['overlaps']}/{s['overlaps_more']} clef {s['clef']}"
            print(f"  {r['crop']}  moved {r['moved']} svg {'CHANGED' if r['svg_changed'] else 'same'}  off: {f(r['off'])}  on: {f(r['on'])}")
    if a.out:
        a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
