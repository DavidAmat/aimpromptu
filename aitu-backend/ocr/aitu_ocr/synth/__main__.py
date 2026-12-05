"""Draw one annotation as a synthetic crop.

    cd aitu-backend && PYTHONPATH=ocr uv run --with verovio==6.4.1 python -m aitu_ocr.synth a.ann --out DIR \
        [--font Leland] [--px 24] [--pair REAL_CROP.png]

Writes DIR/<name>.png (the image), <name>.json (the labels), <name>.ann (the truth as drawn), <name>.overlay.png (the
objects in colours by class, dashed when not in truth) and, with --pair, <name>.pair.png (the real crop above the
synthetic one). Prints the problems of the checks; exit code 1 when a check fails, 2 when the engine refuses.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

COLOURS = {
    "head_filled": (0, 170, 0),
    "head_hollow": (0, 120, 60),
    "head_whole": (0, 90, 90),
    "stem": (40, 80, 255),
    "beam": (230, 0, 0),
    "flag": (200, 0, 200),
    "dot": (255, 140, 0),
    "ledger": (0, 180, 220),
    "barline": (120, 60, 0),
    "tuplet_num": (160, 0, 90),
    "trill_tr": (90, 0, 160),
    "trill_wavy": (90, 0, 160),
    "octava_text": (0, 100, 160),
    "octava_line": (0, 100, 160),
    "rest": (200, 0, 0),  # only a silencio of a `rest` column is in truth
}


def colour(cls: str) -> tuple[int, int, int]:
    if cls in COLOURS:
        return COLOURS[cls]
    if cls.startswith("accid"):
        return (255, 100, 0)
    if cls.startswith("clef"):
        return (0, 140, 140)
    return (150, 150, 150)


def staff_line_points(labels: dict, st: dict, y: float, width: float, n: int = 48) -> list[tuple[float, float]]:
    """The points of one staff line, from `st["x0"]` to `st["x1"]`. `lines` are the y of the lines at `x_ref` (the middle
    of the staff) once the noise moved the labels; its `geom` (rotation, bend of the page) says how the line runs away from
    `x_ref`: slope tan(rotation) plus the bend (a sine of x, the one `noise._Geom` adds). Without noise (or `geom` off):
    flat."""
    x0, x1 = st["x0"], st["x1"]
    xs = [x0 + (x1 - x0) * k / n for k in range(n + 1)]
    g = (labels.get("noise") or {}).get("geom") or {}
    if not g.get("on") or "x_ref" not in st:
        return [(x, y) for x in xs]
    w = (labels.get("size") or [width])[0]
    amp = float(g.get("bend", 0.0)) * float(labels.get("px_per_space", 0.0)) / (float(g.get("scale", 1.0)) or 1.0)
    waves, phase = float(g.get("bend_waves", 0.5)), float(g.get("bend_phase", 0.0))

    def bend(x):
        return amp * math.sin(2 * math.pi * waves * x / max(w, 1) + phase)

    t = math.tan(math.radians(float(g.get("rotate", 0.0))))
    xr = st["x_ref"]
    return [(x, y + (x - xr) * t + bend(x) - bend(xr)) for x in xs]


def overlay(image: np.ndarray, labels: dict, scale: int = 2):
    """An RGB picture: the image, the staff lines in light blue (tilted and bent as the noise of the labels says), each
    object's box (beams: polygon) in its class colour; objects not in truth in grey."""
    from PIL import Image, ImageDraw

    img = Image.fromarray(image).convert("RGB")
    img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    d = ImageDraw.Draw(img)
    for st in labels.get("staves", []):
        for y in st["lines"]:
            d.line([(x * scale, yy * scale) for x, yy in staff_line_points(labels, st, y, image.shape[1])],
                   fill=(150, 200, 255), width=1)
    for o in labels.get("objects", []):
        c = colour(o["cls"]) if o["in_truth"] else (170, 170, 170)
        if o["cls"] == "beam" and o.get("poly"):
            d.polygon([(x * scale, y * scale) for x, y in o["poly"]], outline=c)
        else:
            x0, y0, x1, y1 = (v * scale for v in o["box"])
            d.rectangle([x0, y0, x1, y1], outline=c, width=1)
        if o["cls"] == "stem" and o.get("tip"):
            x, y = o["tip"]
            d.ellipse([x * scale - 3, y * scale - 3, x * scale + 3, y * scale + 3], outline=c)
    return img


def pair(real: np.ndarray, synth: np.ndarray, gap: int = 12) -> np.ndarray:
    w = max(real.shape[1], synth.shape[1])
    out = np.full((real.shape[0] + synth.shape[0] + gap, w), 255, dtype=np.uint8)
    out[: real.shape[0], : real.shape[1]] = real
    out[real.shape[0] + gap:, : synth.shape[1]] = synth
    out[real.shape[0] + gap // 2 - 1: real.shape[0] + gap // 2 + 1, :] = 128
    return out


def main(argv=None) -> int:
    from PIL import Image

    from . import make
    from .mei import Unsupported
    from .render import FONTS

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ann", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--font", default="Leipzig", choices=FONTS)
    ap.add_argument("--px", type=float, default=24.0, help="px per staff space")
    ap.add_argument("--pair", type=Path, help="a real crop to put above the synthetic one")
    ap.add_argument("--name", help="file name stem (default: the annotation's)")
    a = ap.parse_args(argv)
    name = a.name or a.ann.stem
    a.out.mkdir(parents=True, exist_ok=True)
    try:
        s = make(a.ann.read_text(encoding="utf-8"), font=a.font, px_per_space=a.px, sample_id=name)
    except Unsupported as exc:
        print(f"refused: {exc}")
        return 2
    Image.fromarray(s.image).save(a.out / f"{name}.png")
    (a.out / f"{name}.json").write_text(json.dumps(s.labels), encoding="utf-8")
    (a.out / f"{name}.ann").write_text(s.ann, encoding="utf-8")
    overlay(s.image, s.labels).save(a.out / f"{name}.overlay.png")
    if a.pair:
        real = np.asarray(Image.open(a.pair).convert("L"))
        Image.fromarray(pair(real, s.image)).save(a.out / f"{name}.pair.png")
    for c in s.changes:
        print(f"changed: {c}")
    for p in s.problems:
        print(f"problem: {p}")
    print(f"{name}: {s.image.shape[1]}x{s.image.shape[0]} px, {len(s.labels['objects'])} objects, "
          f"{len(s.problems)} problems, {s.seconds:.3f} s")
    return 1 if s.problems else 0


if __name__ == "__main__":
    sys.exit(main())
