"""Pictures of the spacing (3B.4.6): the original crop, today's drawing and the drawing at the original's x, stacked, one scale (24 px
a staff space), the original shifted so that its heads stand over the drawings' (the median offset of the heads, as the measure).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 28-31 .venv/bin/python -m lab.granular.fix.spacing.pictures --readings DIR --out DIR <crop> [<crop> ...]

One PNG per crop, ``<out>/<crop>.png``: three rows (original / hoy / nuevo), a thin grey line between them, the mean and max error of
each drawing written on its left margin.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
from pathlib import Path

from PIL import Image, ImageDraw

from aitu_ocr import drawing as D

from . import measure as M
from .layout import build

IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
SPACE = 24.0
#: The engine's margin: SVG x = engine x + this, in staff spaces (``frames.draw``).
MARGIN = 3.0


def _row(ann: str, boxes: dict, layout: dict | None, clef: bool = False) -> tuple[Image.Image, float, dict]:
    D.CLEF_PLACE = clef
    try:
        out, _, _ = M.draw_heads(ann, layout)
        rows = M.positions(ann, boxes, layout)
    finally:
        D.CLEF_PLACE = False
    ok = [r for r in rows if r["drawn"] is not None]
    off = statistics.median(r["drawn"] - r["orig"] for r in ok) if ok else 0.0
    img = Image.open(io.BytesIO(D.to_png(out.svg, scale=SPACE / D.PX_PER_SPACE))).convert("RGB")
    return img, off, M.crop_stats(rows)


def picture(crop: str, readings: Path, images: Path = IMAGES, clef: bool = False) -> Image.Image:
    """Original / hoy / nuevo; ``clef`` (3B.4.10): original / nuevo / nuevo con los cambios de clave en su sitio (the layout drawing without /
    with ``drawing.CLEF_PLACE``) instead of hoy / nuevo."""
    ann = (readings / f"{crop}.ann").read_text(encoding="utf-8")
    boxes = json.loads((readings / f"{crop}.boxes.json").read_text())
    orig = Image.open(images / f"{crop}.png").convert("RGB")
    lay = build(ann, boxes)
    if clef:
        today, off_t, st_t = _row(ann, boxes, lay, False)
        new, off_n, st_n = _row(ann, boxes, lay, True)
    else:
        today, off_t, st_t = _row(ann, boxes, None)
        new, off_n, st_n = _row(ann, boxes, lay)
    label = 150
    dx_t = round((off_t + MARGIN) * SPACE)
    dx_n = round((off_n + MARGIN) * SPACE)
    # the original over the NEW drawing; today's drawing shifted so that its heads stand under the original's too
    x_orig = label + max(dx_n, 0)
    x_new = label + max(-dx_n, 0)
    x_today = x_orig - dx_t
    left = min(x_orig, x_new, x_today)
    shift = label - left if left < label else 0
    x_orig, x_new, x_today = x_orig + shift, x_new + shift, x_today + shift
    w = max(x_orig + orig.width, x_new + new.width, x_today + today.width) + 10
    pad = 10
    h = orig.height + today.height + new.height + 4 * pad
    out = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(out)
    y = pad
    for name, im, x, st in (("original", orig, x_orig, None), ("sin" if clef else "hoy", today, x_today, st_t), ("con claves" if clef else "nuevo", new, x_new, st_n)):
        out.paste(im, (x, y))
        d.text((6, y + 6), name, fill=(0, 0, 0))
        if st is not None and st.get("mean_all") is not None:
            d.text((6, y + 22), f"error medio {st['mean_all']:.2f}", fill=(90, 90, 90))
            d.text((6, y + 36), f"error max {st['max_all']:.2f}", fill=(90, 90, 90))
            d.text((6, y + 50), "(espacios)", fill=(90, 90, 90))
        y += im.height + pad
        d.line([(0, y - pad // 2), (w, y - pad // 2)], fill=(190, 190, 190), width=1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("crops", nargs="+")
    ap.add_argument("--readings", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--images", type=Path, default=IMAGES)
    ap.add_argument("--clef", action="store_true", help="rows: original / without / with the clef changes at their printed place (3B.4.10)")
    ap.add_argument("--clef-share", type=float, default=None, help="drawing.CLEF_SHARE")
    args = ap.parse_args(argv)
    if args.clef_share is not None:
        D.CLEF_SHARE = args.clef_share
    args.out.mkdir(parents=True, exist_ok=True)
    for c in args.crops:
        picture(c, args.readings, args.images, args.clef).save(args.out / f"{c}.png")
        print(args.out / f"{c}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
