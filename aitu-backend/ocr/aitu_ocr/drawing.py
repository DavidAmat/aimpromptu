"""The drawing of an annotation: the second pass, then the app's frames engine (implementation 08, Phase 2).

- `draw(annotations, width=None, colors=None) -> Drawing` (`.svg`, `.problems`, `.error`; never raises);
- `render(sheet, width=None, colors=None) -> Drawing`: the same for an app `Sheet`;
- `to_png(svg, scale=3) -> bytes`;
- `pair(crop_png, svg, height=None) -> bytes`: the crop above, the drawing below, at one staff space;
- `overlaps(engraving(sheet))`: the signs, heads, stems and líneas gruesas that share ink (review 2, review 3).
- `layout=` (`draw`, `render`; implementation 08, 3B.4.6; off by default): the printed x of the crop (its
  `<crop>.layout.json`, `places`) -> the columns, grace notes and bar lines drawn at the original's relative x
  (`frames.Options.place`); `Drawing.heads` then holds the drawn x of each head (`head_xs`).
- `CLEF_PLACE` / `clef_place=` (`draw`; 3B.4.10; off by default): with a layout, a clef change is drawn at its printed place
  among the neighbouring columns that hold no head of its pentagrama (`clefs_placed`).

Command: ``python -m aitu_ocr.drawing a.ann [b.ann ...] [--svg F] [--png F] [--pair CROP.png OUT.png] [--width N]
[--overlaps]``.
"""

from __future__ import annotations

import argparse
import inspect
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from aitu_ocr.annotation import Annotation
from aitu_ocr.second_pass import Problem, second_pass

#: The engine draws 10 px per staff space (`render_frames(px_per_space=10)`).
PX_PER_SPACE = 10.0
#: A drawing wider than this (staff spaces) breaks into lines.
MAX_WIDTH = 400.0
#: Room added to the natural width of the one line, in staff spaces: only enough for the rounding of the line
#: break (review 2: two staff spaces shared among the gaps made a short crop look wider than its print).
SLACK = 0.01


@dataclass
class Drawing:
    svg: str = ""
    problems: list[Problem] = field(default_factory=list)
    error: str | None = None
    width: float | None = None  # the staff width used, in staff spaces
    sheet: object = None  # the app Sheet that was drawn
    # with a layout: (frame, midi, staff) -> the drawn x of the centres of the heads of that note, in staff spaces
    heads: dict | None = None
    places: tuple | None = None  # with a layout: (place, grace_place, bar_place) given to the engine


def natural_width(sheet, places: tuple | None = None) -> float:
    """The engine's own natural width of the whole sheet on one line (header, lead, gaps, end), in staff spaces."""
    from aitu_backend.sheet.engrave import frames as E

    lay = E.plan(sheet, _options(10_000.0, places))
    if not lay.columns:
        return 30.0
    return float(E._line_width(lay, 0, len(lay.columns)))


def draw(
    annotations: str | Annotation | list[str | Annotation],
    *,
    width: float | None = None,
    colors: dict | None = None,
    layout: dict | list[dict | None] | None = None,
    clef_place: bool | None = None,
) -> Drawing:
    """The drawing of one annotation, or of consecutive crops. `width` in staff spaces; None: the natural width of
    the content on one line (at most `MAX_WIDTH`). `colors` (a style per class) goes to the engine. `layout`: the
    `<crop>.layout.json` of each annotation (one dict, or a list with None for a crop with none): the drawing keeps
    the original's horizontal proportions (`places`); None: the drawing of before. `clef_place` (with a layout; None:
    `CLEF_PLACE`): the clef changes at their printed place (`clefs_placed`).
    """
    try:
        anns = annotations if isinstance(annotations, list) else [annotations]
        if layout is not None and (CLEF_PLACE if clef_place is None else clef_place):
            anns = clefs_placed(anns, layout)
        result = second_pass(anns)
    except Exception as exc:  # a drawing error is reported, never raised
        return Drawing(error=f"{type(exc).__name__}: {exc}")
    places = None
    if layout is not None:
        try:
            places = places_of(anns, result.note_of, result.sheet, layout)
        except Exception as exc:  # a layout that does not fit: drawn as before, and said
            result.problems.append(Problem("layout", "warning", None, None, f"{type(exc).__name__}: {exc}"))
    out = render(result.sheet, width=width, colors=colors, places=places)
    out.problems = result.problems + out.problems
    return out


def _options(width: float, places: tuple | None):
    from aitu_backend.sheet.engrave.frames import Options

    if places is None:
        return Options(width=width, frame_numbers=False)
    place, grace_place, bar_place = places
    extra = {"clearance": PLACE_CLEARANCE} if place and PLACE_CLEARANCE is not None else {}
    need = getattr(places, "need", None)
    if place and need:
        extra["place_need"] = need
    return Options(
        width=width, frame_numbers=False, place=place, grace_place=grace_place, bar_place=bar_place, **extra
    )


def render(
    sheet, *, width: float | None = None, colors: dict | None = None, places: tuple | None = None
) -> Drawing:
    """The drawing of an app `Sheet` (as `draw` does after the second pass). `places`: (place, grace_place,
    bar_place) of `places_of`. Never raises."""
    out = Drawing()
    try:
        from aitu_backend.sheet.engrave.frames import Options, render_frames

        if width is None:
            width = min(MAX_WIDTH, natural_width(sheet, places) + SLACK)
            if places is not None:
                width = _one_line_width(sheet, places, width)
        out.width = width
        out.sheet = sheet
        if places is not None:
            from aitu_backend.sheet.engrave import frames as E
            from aitu_backend.sheet.engrave.svg import to_svg

            lay = E.plan(sheet, _options(width, places))
            eng = E.draw(lay)
            out.svg = to_svg(eng, px_per_space=PX_PER_SPACE, note_ids=False, colors=colors)
            out.heads = head_xs(eng)
            out.places = places
            return out
        kwargs = {}
        if colors is not None:
            if "colors" in inspect.signature(render_frames).parameters:
                kwargs["colors"] = colors
            else:
                out.problems.append(
                    Problem("drawing", "warning", None, None, "the engine takes no colors yet")
                )
        rendered = render_frames(
            sheet,
            Options(width=width, frame_numbers=False),
            px_per_space=PX_PER_SPACE,
            note_ids=False,
            **kwargs,
        )
        out.svg = rendered.svg
    except Exception as exc:  # a drawing error is reported, never raised
        out.error = f"{type(exc).__name__}: {exc}"
    return out


# ------------------------------------------------------------------ the original's x (3B.4.6)

#: The most (staff spaces) `_one_line_width` adds to the natural width to keep a placed drawing on one line.
ONE_LINE_MAX = 4.0


def _one_line_width(sheet, places: tuple, width: float) -> float:
    """The least width >= `width` (to 0.02 staff space) at which the engine draws a placed sheet on one line. With
    `Options.bar_place` the room after the last column is the printed one, smaller than that of the other columns, and
    the engine's line breaker (`frames._break_lines`, which asks every column's own room after it) breaks a line that
    fits at its natural width (chopin etudes p0126 l4 c1: 29.844 natural, one line from 30.14). `width` itself when it
    is one line, when it is the one-line limit `MAX_WIDTH`, or when no width up to `ONE_LINE_MAX` more is one line."""
    from aitu_backend.sheet.engrave import frames as E

    def lines(w: float) -> int:
        return len(E.plan(sheet, _options(w, places)).lines)

    if width >= MAX_WIDTH or lines(width) <= 1:
        return width
    hi = width + ONE_LINE_MAX
    if lines(hi) > 1:
        return width
    lo = width
    while hi - lo > 0.02:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if lines(mid) <= 1 else (mid, hi)
    return hi

# ------------------------------------------------------------------ the clef changes at their printed place (3B.4.10)

#: Draw a clef change at its printed place (off: the clef stays where the reading writes it, before the next column of
#: its hand; `draw(..., clef_place=)` overrides it).
CLEF_PLACE = False
#: A column with no head of the clef's pentagrama goes before the clef when the share `CLEF_SHARE` of its width (from its
#: left edge) stands left of the clef's right edge, and after the clef otherwise. 0: the clef goes after every column its
#: box overlaps in x (the column keeps its printed x); 1: only after a column the clef reaches past. 0 (3B.4.10, scene-6
#: readings: no crop worse, the same crops better as 0.5 and debussy p0412 more).
CLEF_SHARE = 0.0


def clefs_placed(annotations: list, layout) -> list:
    """The annotations of `draw` with each clef change moved among the neighbouring columns that hold no head (no unit)
    of its pentagrama: a clef mark of pentagrama P changes nothing for such a column, so its place among them can
    follow the print. The engine draws a clef before the next chord of its hand, and one with no later chord of its
    hand (the clef at the end of a crop) after the column its frame reaches: a clef written before a column that the
    print has over it (a clef of the lower hand under the notes of the upper one, at the end of the line) was drawn as
    a frame of its own before that column and pushed it and the rest of the line right. Only such clefs change the
    drawing. The clef goes after a column when the clef's printed box reaches `CLEF_SHARE` of
    the column's width (0: any overlap), before it otherwise; it never crosses a column with a unit of P, a mark, a
    column with no printed x. Needs `layout["clefs"]` ({line, staff, x0, x1}, `fix/spacing/layout.py`); an annotation
    without one is returned as it is. The text of the reading is never changed; -> a new list (an annotation with
    nothing moved: the same object)."""
    from dataclasses import replace

    from aitu_ocr.annotation import Column, Mark, parse

    lays = layout if isinstance(layout, list) else [layout]
    out = []
    for k, a in enumerate(annotations):
        lay = lays[k] if k < len(lays) else None
        clefs = {c["line"]: c for c in (lay or {}).get("clefs", [])}
        if not clefs:
            out.append(a)
            continue
        ann = parse(a) if isinstance(a, str) else a
        cols = {c["line"]: c for c in lay.get("columns", [])}
        items = list(ann.lines)
        moved = False

        def after(col: Column, box: dict) -> bool | None:
            rec = cols.get((col.line or 0) - 1)
            if rec is None or rec.get("x0") is None:
                return None
            return rec["x0"] + CLEF_SHARE * (rec["x1"] - rec["x0"]) < box["x1"]

        for mark in [m for m in ann.lines if isinstance(m, Mark) and m.kind == "clef"]:
            box = clefs.get((mark.line or 0) - 1)
            if box is None or mark.staff is None:
                continue
            i = next(n for n, m in enumerate(items) if m is mark)
            free = lambda x: isinstance(x, Column) and not x.parts.get(mark.staff)  # noqa: E731
            j = i  # the last item the clef passes on its right
            while j + 1 < len(items) and free(items[j + 1]) and after(items[j + 1], box):
                j += 1
            h = i  # the first item the clef passes on its left
            while j == i and h > 0 and free(items[h - 1]) and after(items[h - 1], box) is False:
                h -= 1
            if j > i:
                items.insert(j, items.pop(i))
            elif h < i:
                items.insert(h, items.pop(i))
            moved = moved or j > i or h < i
        out.append(replace(ann, lines=items) if moved else a)
    return out


#: Between the x of two consecutive crops drawn with layouts, in staff spaces (their x are not comparable).
CROP_GAP = 3.0
#: The least paper between the glyphs of two neighbouring columns when the drawing keeps the print's x (the engine's
#: own is `SpacingModel.clearance`, 0.3; None: that one). 0.05 (3B.4.6, gval: mean error 0.165 -> 0.096 staff space, no overlap more).
PLACE_CLEARANCE: float | None = 0.05


def places_of(anns: list, note_of: dict, sheet, layout) -> tuple[dict, dict, dict]:
    """The printed x of the columns, grace slots and bar lines of the second pass's sheet, in staff spaces, from the
    layout of each annotation (`<crop>.layout.json`: `space` px per staff space; `columns` [{"line": 0-based text
    line, "x": centre of its heads that are not notas de adorno, "graces": {pentagrama: centre of its notas de
    adorno}}]; `bars` [{"line", "x0"}]; x in crop pixels). A column's x is that of the left edge of a normal head (the
    engine's), a grace slot's that of a small head.
    -> (`place` {frame: x}, `grace_place` {(frame, staff): x}, `bar_place` {frame: x})."""
    from aitu_backend.sheet.engrave import layout as L

    from aitu_ocr.annotation import Column, parse

    lays = layout if isinstance(layout, list) else [layout]
    place: dict[int, list[float]] = {}
    grace: dict[tuple[int, int], list[float]] = {}
    bars: dict[int, float] = {}
    by_col: dict[tuple[int, int], list] = {}
    for key, n in note_of.items():
        if n.frame is not None:
            by_col.setdefault(key[:2], []).append((key, n))
    offset = 0.0
    bar_frames = sorted(f for f, _ in sheet.bar_lines)
    for ai, (a, lay) in enumerate(zip(anns, lays)):
        if lay is None:
            continue
        a = parse(a) if isinstance(a, str) else a
        space = float(lay.get("space", 24.0))
        cols = {c["line"]: c for c in lay.get("columns", [])}
        far = 0.0
        frame_after: list[tuple[int, int]] = []  # (text line, frame) of each column
        for ci, col in enumerate(a.columns):
            rec = cols.get((col.line or 0) - 1)
            notes = by_col.get((ai, ci), [])
            mains = [n for _, n in notes if not n.grace]
            if mains:
                frame_after.append(((col.line or 0) - 1, min(n.frame for n in mains)))
            if rec is None:
                continue
            if rec.get("x") is not None and mains:
                x = rec["x"] / space + offset
                place.setdefault(min(n.frame for n in mains), []).append(x - L.HEAD_W / 2)
                far = max(far, x)
            for (_, _, staff, _, _), n in notes:
                gx = (rec.get("graces") or {}).get(staff)
                if n.grace and gx is not None:
                    x = gx / space + offset
                    grace.setdefault((n.frame, n.staff), []).append(x - L.HEAD_W * L.GRACE_SCALE / 2)
                    far = max(far, x)
        for b in lay.get("bars", []):
            nxt = [f for ln, f in frame_after if ln > b["line"]]
            if nxt:
                f = min(nxt)
                f = next((g for g in bar_frames if g <= f and g > max([ff for ln, ff in frame_after if ln < b["line"]], default=-1)), None)
            else:
                last = max([f for _, f in frame_after], default=None)
                f = next((g for g in bar_frames if last is not None and g > last), None)
            if f is not None:
                bars[f] = b["x0"] / space + offset
                far = max(far, b["x0"] / space + offset)
        offset = far + CROP_GAP
    med = lambda v: sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1 : len(v) // 2 + 1]) / 2
    out = Places(({f: med(v) for f, v in place.items()}, {k: med(v) for k, v in grace.items()}, bars))
    if PLACE_TUCK and out[0]:
        out.need = tucked_needs(sheet, out)
    return out


class Places(tuple):
    """(place, grace_place, bar_place) of `places_of`, and `need`: the least gaps found by `tucked_needs` (or None)."""

    need: dict | None = None


#: Tuck the glyphs as the print does (`tucked_needs`): on, the least gap, the step and the rounds of the search, the
#: white a sign keeps from other ink.
PLACE_TUCK = True
TUCK_FLOOR = 0.5
TUCK_STEP = 0.15
TUCK_ROUNDS = 16
TUCK_WHITE = 0.05
#: 3B.4.17 (off): the tucking lets a sign touch or cross the ledger line of the note before it, as prints do (a sharp tucked under the
#: head of the column before, on its ledger line): a "ledger-sign" overlap opens no gap, so the sign does not push its chord away
#: from where the print aligns it (gval: grupos drawn unequal 44 -> 39 of 395 printed equal).
TUCK_SIGN_LEDGER = False


def tucked_needs(sheet, places: tuple) -> dict | None:
    """The least gap after each column that the drawn ink needs, found on the drawing itself (3B.4.6): the engine's own
    least gaps are horizontal (the right side of a column against the left side of the next, at any height), so a run
    whose signs a printer tucks under the head before them (a scale with alteraciones) is drawn wider than its print.
    Start from the printed gap (at least `TUCK_FLOOR`, at most the engine's least gap) wherever the print is tighter
    than the engine, draw, find the ink that overlaps (`overlaps`: heads, signs, stems, líneas gruesas, puntillos,
    flags; a sign within `TUCK_WHITE` of other ink), and open the gap where each overlap stands by `TUCK_STEP`, until
    nothing overlaps (at most `TUCK_ROUNDS` drawings; a gap still in an overlap then takes the engine's least gap).
    -> {column frame: least gap} for `frames.Options.place_need`, or None when the engine's gaps fit the print."""
    import bisect

    from aitu_backend.sheet.engrave import frames as E

    place = places[0]
    base = Places(tuple(places))
    lay0 = E.plan(sheet, _options(10_000.0, base))
    cols = lay0.columns
    n = len(cols)
    frames = [c.frame for c in cols]
    cap = {frames[k]: lay0.mins[k] for k in range(n - 1)}
    need: dict[int, float] = {}
    for k in range(n - 1):
        a, b = place.get(frames[k]), place.get(frames[k + 1])
        if a is None or b is None:
            continue
        gap = max(TUCK_FLOOR, b - a)
        if gap < cap[frames[k]] - 1e-6:
            need[frames[k]] = gap
    if not need:
        return None
    for _ in range(TUCK_ROUNDS):
        trial = Places(tuple(places))
        trial.need = need
        lay = E.plan(sheet, _options(10_000.0, trial))
        eng = E.draw(lay)
        hits = _tuck_hits(eng)
        xs = [c.x for c in lay.columns]
        opened = False
        for _, _, x, _ in hits:
            f = _gap_of(xs, frames, need, x)
            if f is not None:
                need[f] += TUCK_STEP
                if need[f] >= cap[f]:
                    del need[f]
                opened = True
        if not hits or not opened:
            break
    else:  # still overlapping after the last round: those gaps go back to the engine's
        trial = Places(tuple(places))
        trial.need = need
        lay = E.plan(sheet, _options(10_000.0, trial))
        eng = E.draw(lay)
        xs = [c.x for c in lay.columns]
        for _, _, x, _ in _tuck_hits(eng):
            for _ in range(3):
                f = _gap_of(xs, frames, need, x)
                if f is not None:
                    need.pop(f)
    return need or None


def _tuck_hits(eng) -> list:
    """The overlaps that open a tucked gap: every one (``overlaps(more=True)`` and the signs within ``TUCK_WHITE``), less the
    ``ledger-sign`` ones when ``TUCK_SIGN_LEDGER`` is on."""
    hits = overlaps(eng, more=True) + overlaps(eng, TUCK_WHITE)
    if TUCK_SIGN_LEDGER:
        hits = [h for h in hits if h[0] != "ledger-sign"]
    return hits


def _gap_of(xs: list[float], frames: list[int], need: dict, x: float) -> int | None:
    """The tucked gap (a key of `need`) that an overlap at `x` asks to open: the gap where it stands (less than half a
    head right of a column's x is the gap before it), else the next one on the right (the sign of a later column
    reaches back past a column), else the one on the left; None when none of them is tucked."""
    import bisect

    n = len(xs)
    k = min(max(bisect.bisect_right(xs, x - L_HEAD_HALF()) - 1, 0), n - 2)
    for j in (k, k + 1, k - 1, k + 2):
        if 0 <= j < n - 1 and frames[j] in need:
            return frames[j]
    return None


def L_HEAD_HALF() -> float:
    """Half a normal head: an overlap less than this right of a column's x belongs to the gap before it (the stem or
    the sign of that column against the column before)."""
    from aitu_backend.sheet.engrave import layout as L

    return L.HEAD_W / 2


def head_xs(eng) -> dict[tuple[int, int, int], list[float]]:
    """The drawn x of the centre of every notehead of an engraving that names its note (`Prim.ref`, grace notes
    too), in staff spaces: {(frame, midi, staff): [x, ...]} (one note drawn twice, or merged unisons: several)."""
    from aitu_backend.sheet.engrave.glyphs import box

    out: dict[tuple[int, int, int], list[float]] = {}
    for sysm in eng.systems:
        for p in sysm.prims:
            if p.kind != "g" or not p.ref or not p.data[0].startswith("notehead"):
                continue
            name, x, _, sc, _ = p.data
            b = box(name)
            for ref in p.ref.split():
                parts = ref.split(":")
                staff = int(parts[2]) if len(parts) > 2 else p.staff
                out.setdefault((int(parts[0]), int(parts[1]), staff), []).append(x + (b.left + b.right) * sc / 2)
    return out


_LINE = re.compile(r"<line\b([^>]*?)/>")
_DASH_ATTR = re.compile(r'\s+stroke-dasharray="([^"]*)"')
_DASH_STYLE = re.compile(r"stroke-dasharray\s*:\s*([^;\"]*);?")


def _num(attrs: str, name: str) -> float | None:
    m = re.search(rf'\b{name}="([-0-9.eE+]+)"', attrs)
    return float(m.group(1)) if m else None


def dashes_to_pieces(svg: str) -> str:
    """Every straight `<line>` with a `stroke-dasharray` (attribute or style) becomes one `<line>` per dash, same
    width and colour (pymupdf ignores `stroke-dasharray`). Other elements are left as they are."""

    def split(m: re.Match) -> str:
        attrs = m.group(1)
        dm = _DASH_ATTR.search(attrs) or _DASH_STYLE.search(attrs)
        if not dm:
            return m.group(0)
        rest = (attrs[: dm.start()] + attrs[dm.end() :]).replace(' style=""', "")
        try:
            pat = [float(v) for v in re.split(r"[\s,]+", dm.group(1).strip()) if v]
        except ValueError:
            return m.group(0)
        x1, y1, x2, y2 = (_num(attrs, k) for k in ("x1", "y1", "x2", "y2"))
        if None in (x1, y1, x2, y2) or not pat or any(v < 0 for v in pat) or sum(pat) <= 0:
            return m.group(0)
        if len(pat) % 2:
            pat = pat * 2
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if length == 0 or length / sum(pat) > 5000:
            return m.group(0)
        rest = re.sub(r'\s+(x1|y1|x2|y2)="[^"]*"', "", rest)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        out, pos, i = [], 0.0, 0
        while pos < length:
            end = min(pos + pat[i % len(pat)], length)
            if i % 2 == 0 and end > pos:
                out.append(
                    f'<line x1="{x1 + ux * pos:.4f}" y1="{y1 + uy * pos:.4f}" '
                    f'x2="{x1 + ux * end:.4f}" y2="{y1 + uy * end:.4f}"{rest}/>'
                )
            pos = end
            i += 1
        return "".join(out)

    return _LINE.sub(split, svg) if "stroke-dasharray" in svg else svg


def to_png(svg: str, scale: float = 3) -> bytes:
    """The SVG as PNG bytes, `scale` pixels per SVG pixel, on white."""
    import pymupdf

    # pymupdf lets a `stroke="none"` attribute win over the stroke of a `style` (the browser does the opposite): the
    # red outline of a `wrong-place` head would be lost
    svg = re.sub(r'<(\w+) stroke="none"([^>]*style="[^"]*stroke:)', r"<\1\2", svg)
    svg = dashes_to_pieces(svg)  # pymupdf draws a dashed line solid
    doc = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
    pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return pix.tobytes("png")


def staff_space(gray: np.ndarray) -> float | None:
    """The staff space of an image of a print, in px: the distance between neighbouring staff lines (rows where
    most pixels are dark), the median one. None when no staff is found."""
    dark = (gray < 128).mean(axis=1)
    if dark.max() < 0.2:
        return None
    rows = np.flatnonzero(dark > 0.5 * dark.max())
    centres, run = [], [rows[0]]
    for r in rows[1:]:
        if r - run[-1] <= 1:
            run.append(r)
        else:
            centres.append(sum(run) / len(run))
            run = [r]
    centres.append(sum(run) / len(run))
    gaps = np.diff(centres)
    if len(gaps) < 2:
        return None
    small = np.sort(gaps)[
        : max(2, int(len(gaps) * 0.7))
    ]  # the gaps between staves are the larger ones
    return float(np.median(small))


def pair(crop_png_path: str | Path, svg: str, *, height: int | None = None) -> bytes:
    """One PNG: the crop above, the drawing below, both at the crop's staff space (measured on its staff lines; 20
    px when none is found), a thin grey line between them, white background. `height`: the height of the result.
    """
    from PIL import Image

    crop = Image.open(crop_png_path).convert("RGB")
    space = staff_space(np.asarray(crop.convert("L"))) or 20.0
    drawing = Image.open(io.BytesIO(to_png(svg, scale=space / PX_PER_SPACE))).convert("RGB")
    pad, line = 8, 2
    w = max(crop.width, drawing.width) + 2 * pad
    h = crop.height + drawing.height + 4 * pad + line
    out = Image.new("RGB", (w, h), "white")
    out.paste(crop, (pad, pad))
    y = crop.height + 2 * pad
    out.paste(Image.new("RGB", (w, line), (170, 170, 170)), (0, y))
    out.paste(drawing, (pad, y + line + pad))
    if height is not None and height != h:
        out = out.resize((max(1, round(w * height / h)), height), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return buf.getvalue()


# ------------------------------------------------------------------ overlaps (review 2, render-colisiones)

#: The kinds of ink the overlap check looks at: a sign (accidental), a head, a stem, a ledger line, a línea gruesa (one
#: beam line of a grupo, a parallelogram; review 3, r3-lineas-gruesas).
SIGN, HEAD, STEM, LEDGER, BEAM = "sign", "head", "stem", "ledger", "beam"
#: The grid of the overlap check, in staff spaces, and the least shared ink that counts as an overlap.
OVERLAP_STEP = 0.04
OVERLAP_AREA = {
    (SIGN, SIGN): 0.02,
    (HEAD, SIGN): 0.02,
    (SIGN, STEM): 0.02,
    (HEAD, HEAD): 0.05,
    (LEDGER, SIGN): 0.01,
    (BEAM, HEAD): 0.02,  # a línea gruesa over a head (review 3: "las líneas de las semifusas ... pasan por encima de ese do")
}
#: `overlaps(more=True)` (3B.4.6): a puntillo and a flag (their glyph boxes) on a head or a sign.
DOT, FLAG = "dot", "flag"
MORE_AREA = {(DOT, HEAD): 0.01, (DOT, SIGN): 0.01, (FLAG, HEAD): 0.02, (FLAG, SIGN): 0.02}
#: A stem cuts a head when it passes this far inside the head's sides (a stem stands on the side of its own heads).
STEM_INSIDE = 0.2


@dataclass
class Ink:
    """One drawn element in system coordinates (staff spaces, y down): its box and its shape."""

    kind: str
    system: int
    x0: float
    y0: float
    x1: float
    y1: float
    cuts: tuple = ()  # a sign: the corners cut out of its box, (x side, y side, x, y) with sides -1 / +1
    pts: tuple = ()  # a línea gruesa: the corners of its polygon (convex)

    def inside(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        ok = (x >= self.x0) & (x <= self.x1) & (y >= self.y0) & (y <= self.y1)
        if self.pts:  # inside every edge of the convex polygon (either winding)
            n = len(self.pts)
            sides = [
                (bx - ax) * (y - ay) - (by - ay) * (x - ax)
                for (ax, ay), (bx, by) in ((self.pts[i], self.pts[(i + 1) % n]) for i in range(n))
            ]
            ok &= np.logical_and.reduce([s >= 0 for s in sides]) | np.logical_and.reduce([s <= 0 for s in sides])
        if self.kind == HEAD:  # the ellipse in its box
            cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
            rx, ry = (self.x1 - self.x0) / 2, (self.y1 - self.y0) / 2
            ok &= ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0
        for sx, sy, cx, cy in self.cuts:
            ok &= ~(((x - cx) * sx > 0) & ((y - cy) * sy > 0))
        return ok


def _inks(eng, more: bool = False) -> list[Ink]:
    """The signs, heads, stems, ledger lines and líneas gruesas of an engraving (`frames.draw`); `more`: also its
    puntillos and flags (3B.4.6)."""
    from aitu_backend.sheet.engrave import vrv
    from aitu_backend.sheet.engrave.glyphs import box

    out: list[Ink] = []
    for si, sysm in enumerate(eng.systems):
        off = {0: sysm.top, 1: sysm.top, 2: sysm.top + sysm.bass_top}
        if sysm.extra_top is not None:
            off[3] = sysm.top + sysm.extra_top
        if sysm.extra2_top is not None:
            off[4] = sysm.top + sysm.extra2_top
        for p in sysm.prims:
            dy = off.get(p.staff)
            if dy is None:
                continue
            if p.kind == "g":
                name, x, y, s, rot = p.data
                if more and not rot and (name.startswith("augmentationDot") or name.startswith("flag")):
                    b = box(name)
                    out.append(
                        Ink(
                            DOT if name.startswith("augmentationDot") else FLAG, si, x + b.left * s, y + dy - b.top * s,
                            x + b.right * s, y + dy - b.bottom * s,
                        )
                    )
                    continue
                if rot or not (name.startswith("accidental") or name.startswith("notehead")):
                    continue
                b = box(name)
                x0, x1 = x + b.left * s, x + b.right * s
                y0, y1 = y + dy - b.top * s, y + dy - b.bottom * s
                cuts = []
                if name.startswith("accidental"):
                    # Verovio's cut-out corners (staff spaces, y up from the glyph's origin): the corner beyond the
                    # anchor is empty
                    for a, (ax, ay) in (vrv.ACC_DATA.get(name, (None, {}))[1]).items():
                        sx = 1 if a[1] == "E" else -1
                        sy = -1 if a[0] == "N" else 1  # y down: north is smaller y
                        cuts.append((sx, sy, x + ax * s, y + dy - ay * s))
                out.append(Ink(SIGN if name.startswith("accidental") else HEAD, si, x0, y0, x1, y1, tuple(cuts)))
            elif more and p.kind == "e" and not p.cls:  # the engine draws a puntillo as a circle (`layout.Pen.e`), not as a glyph
                cx, cy, r = p.data
                out.append(Ink(DOT, si, cx - r, cy + dy - r, cx + r, cy + dy + r))
            elif p.kind == "p" and "beam" in p.cls.split() and len(p.data) >= 3:
                xs, ys = [q[0] for q in p.data], [q[1] + dy for q in p.data]
                pts = tuple((q[0], q[1] + dy) for q in p.data)
                out.append(Ink(BEAM, si, min(xs), min(ys), max(xs), max(ys), pts=pts))
            elif p.kind == "l" and p.cls not in ("bar-line", "frame-line"):
                x1, y1, x2, y2, w, dash = p.data
                if dash or w > 0.2:
                    continue
                if abs(y1 - y2) < 1e-6 and abs(x2 - x1) < 3.0:  # a ledger line
                    out.append(Ink(LEDGER, si, min(x1, x2), y1 + dy - w / 2, max(x1, x2), y1 + dy + w / 2))
                elif abs(x1 - x2) < 1e-6 and w <= 0.15 and abs(y2 - y1) >= 0.3:
                    out.append(Ink(STEM, si, x1 - w / 2, min(y1, y2) + dy, x1 + w / 2, max(y1, y2) + dy))
    return out


def _shared(a: Ink, b: Ink) -> float:
    """The ink two elements share, in square staff spaces (on the grid `OVERLAP_STEP`)."""
    x0, x1 = max(a.x0, b.x0), min(a.x1, b.x1)
    y0, y1 = max(a.y0, b.y0), min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    xs = np.arange(x0 + OVERLAP_STEP / 2, x1, OVERLAP_STEP)
    ys = np.arange(y0 + OVERLAP_STEP / 2, y1, OVERLAP_STEP)
    if not len(xs) or not len(ys):  # thinner than the grid: a stem
        xs = np.array([(x0 + x1) / 2]) if not len(xs) else xs
        ys = np.array([(y0 + y1) / 2]) if not len(ys) else ys
        cell = (x1 - x0 if len(xs) == 1 else OVERLAP_STEP) * (y1 - y0 if len(ys) == 1 else OVERLAP_STEP)
    else:
        cell = OVERLAP_STEP**2
    gx, gy = np.meshgrid(xs, ys)
    return float((a.inside(gx, gy) & b.inside(gx, gy)).sum() * cell)


def _cuts_head(stem: Ink, head: Ink) -> bool:
    """A stem through a head (not on its side, where a stem stands on its own heads)."""
    x = (stem.x0 + stem.x1) / 2
    inside = head.x0 + STEM_INSIDE < x < head.x1 - STEM_INSIDE
    return inside and min(stem.y1, head.y1) - max(stem.y0, head.y0) > STEM_INSIDE


def overlaps(eng, white: float = 0.0, more: bool = False) -> list[tuple[str, int, float, float]]:
    """The overlaps of signs with signs, heads, stems and ledger lines, of stems through heads, of heads with heads and
    of líneas gruesas with heads (``"beam-head"``), in an engraving: (``"sign-head"`` ..., system, x, y) of each. Every
    drawn element is a box (a sign's box with Verovio's cut-out corners, a head's ellipse, a stem's line, a línea
    gruesa's parallelogram); two elements overlap when they share ink. ``white`` > 0: a sign
    also overlaps a head, a stem or a ledger line that stands less than this far from it (a sign that touches).
    ``more`` (3B.4.6): also a puntillo or a flag on a head or a sign (``"dot-head"``, ``"flag-sign"`` ...)."""
    inks = _inks(eng, more)
    area = {**OVERLAP_AREA, **MORE_AREA} if more else OVERLAP_AREA
    if white:
        grown = []
        for a in inks:
            if a.kind == SIGN:
                cuts = tuple((sx, sy, cx + sx * white, cy + sy * white) for sx, sy, cx, cy in a.cuts)
                a = Ink(a.kind, a.system, a.x0 - white, a.y0 - white, a.x1 + white, a.y1 + white, cuts)
            grown.append(a)
        inks = grown
    found = []
    for i, a in enumerate(inks):
        for b in inks[i + 1 :]:
            if a.system != b.system or a.x1 <= b.x0 or b.x1 <= a.x0 or a.y1 <= b.y0 or b.y1 <= a.y0:
                continue
            kinds = tuple(sorted((a.kind, b.kind)))
            if kinds not in area and kinds != (HEAD, STEM):
                continue
            if white and (SIGN not in kinds or kinds == (SIGN, SIGN)):
                continue
            if kinds == (HEAD, STEM):
                stem, head = (a, b) if a.kind == STEM else (b, a)
                hit = _cuts_head(stem, head)
            else:
                hit = _shared(a, b) >= area[kinds]
            if hit:
                x, y = (max(a.x0, b.x0) + min(a.x1, b.x1)) / 2, (max(a.y0, b.y0) + min(a.y1, b.y1)) / 2
                found.append((f"{kinds[0]}-{kinds[1]}", a.system, round(x, 2), round(y, 2)))
    return found


def engraving(sheet, width: float | None = None):
    """The engraving (`frames.draw`) of an app `Sheet`, at the width `render` uses."""
    from aitu_backend.sheet.engrave import frames as E

    if width is None:
        width = min(MAX_WIDTH, natural_width(sheet) + SLACK)
    lay = E.plan(sheet, E.Options(width=width, frame_numbers=False))
    return E.draw(lay)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aitu_ocr.drawing", description="The drawing of annotations"
    )
    ap.add_argument("ann", nargs="+", type=Path, help="consecutive crops, in reading order")
    ap.add_argument("--svg", type=Path)
    ap.add_argument("--png", type=Path)
    ap.add_argument("--pair", nargs=2, type=Path, metavar=("CROP.png", "OUT.png"))
    ap.add_argument("--width", type=float, help="staff width in staff spaces (default: one line)")
    ap.add_argument("--overlaps", action="store_true", help="list the overlaps of signs, heads and stems")
    ap.add_argument("--white", type=float, default=0.0, help="--overlaps: a sign closer than this to ink overlaps it")
    args = ap.parse_args(argv)
    d = draw([p.read_text(encoding="utf-8") for p in args.ann], width=args.width)
    for p in d.problems:
        print(p)
    if d.error:
        print(f"drawing failed: {d.error}", file=sys.stderr)
        return 1
    print(f"width {d.width:.1f} staff spaces")
    if args.svg:
        args.svg.write_text(d.svg, encoding="utf-8")
    if args.png:
        args.png.write_bytes(to_png(d.svg))
    if args.pair:
        args.pair[1].write_bytes(pair(args.pair[0], d.svg))
    if args.overlaps:
        found = overlaps(engraving(d.sheet, d.width), args.white)
        print(f"overlaps {len(found)}")
        for o in found:
            print(" ", *o)
    return 0


if __name__ == "__main__":
    sys.exit(main())
