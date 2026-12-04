"""The drawing of an annotation: the second pass, then the app's frames engine (implementation 08, Phase 2).

- `draw(annotations, width=None, colors=None) -> Drawing` (`.svg`, `.problems`, `.error`; never raises);
- `render(sheet, width=None, colors=None) -> Drawing`: the same for an app `Sheet`;
- `to_png(svg, scale=3) -> bytes`;
- `pair(crop_png, svg, height=None) -> bytes`: the crop above, the drawing below, at one staff space;
- `overlaps(engraving(sheet))`: the signs, heads, stems and líneas gruesas that share ink (review 2, review 3).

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


def _inks(eng) -> list[Ink]:
    """The signs, heads, stems, ledger lines and líneas gruesas of an engraving (`frames.draw`)."""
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


def overlaps(eng, white: float = 0.0) -> list[tuple[str, int, float, float]]:
    """The overlaps of signs with signs, heads, stems and ledger lines, of stems through heads, of heads with heads and
    of líneas gruesas with heads (``"beam-head"``), in an engraving: (``"sign-head"`` ..., system, x, y) of each. Every
    drawn element is a box (a sign's box with Verovio's cut-out corners, a head's ellipse, a stem's line, a línea
    gruesa's parallelogram); two elements overlap when they share ink. ``white`` > 0: a sign
    also overlaps a head, a stem or a ledger line that stands less than this far from it (a sign that touches)."""
    inks = _inks(eng)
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
            if kinds not in OVERLAP_AREA and kinds != (HEAD, STEM):
                continue
            if white and (SIGN not in kinds or kinds == (SIGN, SIGN)):
                continue
            if kinds == (HEAD, STEM):
                stem, head = (a, b) if a.kind == STEM else (b, a)
                hit = _cuts_head(stem, head)
            else:
                hit = _shared(a, b) >= OVERLAP_AREA[kinds]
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
