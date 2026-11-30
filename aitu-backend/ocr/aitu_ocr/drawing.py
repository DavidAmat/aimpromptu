"""The drawing of an annotation: the second pass, then the app's frames engine (implementation 08, Phase 2).

- `draw(annotations, width=None, colors=None) -> Drawing` (`.svg`, `.problems`, `.error`; never raises);
- `render(sheet, width=None, colors=None) -> Drawing`: the same for an app `Sheet`;
- `to_png(svg, scale=3) -> bytes`;
- `pair(crop_png, svg, height=None) -> bytes`: the crop above, the drawing below, at one staff space.

Command: ``python -m aitu_ocr.drawing a.ann [b.ann ...] [--svg F] [--png F] [--pair CROP.png OUT.png] [--width N]``.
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
#: Room added to the natural width of the one line, in staff spaces.
SLACK = 2.0


@dataclass
class Drawing:
    svg: str = ""
    problems: list[Problem] = field(default_factory=list)
    error: str | None = None
    width: float | None = None  # the staff width used, in staff spaces
    sheet: object = None  # the app Sheet that was drawn


def natural_width(sheet) -> float:
    """The engine's own natural width of the whole sheet on one line (header, lead, gaps, end), in staff spaces."""
    from aitu_backend.sheet.engrave import frames as E

    lay = E.plan(sheet, E.Options(width=10_000.0, frame_numbers=False))
    if not lay.columns:
        return 30.0
    return float(E._line_width(lay, 0, len(lay.columns)))


def draw(
    annotations: str | Annotation | list[str | Annotation],
    *,
    width: float | None = None,
    colors: dict | None = None,
) -> Drawing:
    """The drawing of one annotation, or of consecutive crops. `width` in staff spaces; None: the natural width of
    the content on one line (at most `MAX_WIDTH`). `colors` (a style per class) goes to the engine.
    """
    try:
        anns = annotations if isinstance(annotations, list) else [annotations]
        result = second_pass(anns)
    except Exception as exc:  # a drawing error is reported, never raised
        return Drawing(error=f"{type(exc).__name__}: {exc}")
    out = render(result.sheet, width=width, colors=colors)
    out.problems = result.problems + out.problems
    return out


def render(sheet, *, width: float | None = None, colors: dict | None = None) -> Drawing:
    """The drawing of an app `Sheet` (as `draw` does after the second pass). Never raises."""
    out = Drawing()
    try:
        from aitu_backend.sheet.engrave.frames import Options, render_frames

        if width is None:
            width = min(MAX_WIDTH, natural_width(sheet) + SLACK)
        out.width = width
        out.sheet = sheet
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aitu_ocr.drawing", description="The drawing of annotations"
    )
    ap.add_argument("ann", nargs="+", type=Path, help="consecutive crops, in reading order")
    ap.add_argument("--svg", type=Path)
    ap.add_argument("--png", type=Path)
    ap.add_argument("--pair", nargs=2, type=Path, metavar=("CROP.png", "OUT.png"))
    ap.add_argument("--width", type=float, help="staff width in staff spaces (default: one line)")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
