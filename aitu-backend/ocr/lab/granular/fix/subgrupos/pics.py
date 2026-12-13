"""Before / after pictures of the figures of grupo members (3B.4.8): the crop image enlarged, every head whose figure differs between two readings boxed, the figure of the first reading
in red over it ("antes") and of the second in green ("ahora").

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.subgrupos.pics --before <dir> --after <dir> --crop <crop> --out x.png [--k 2]

``<dir>`` holds ``<crop>.ann`` and ``<crop>.boxes.json`` (the boxes of the second reading place the labels; a unit is known by its line, part and unit index; boxes.json lines count from 0).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from aitu_ocr.annotation import Column, parse

CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
FIG = {1: "1", 2: "2", 4: "4", 8: "8", 16: "16", 32: "32", 64: "64"}


def figures(text: str) -> dict:
    """{(line, part, unit index): figure} of a reading"""
    out = {}
    for c in parse(text).lines:
        if isinstance(c, Column):
            for part, units in c.parts.items():
                for ui, u in enumerate(units):
                    out[(c.line, part, ui)] = u.figure
    return out


def draw(before: Path, after: Path, crop: str, out: Path, k: float = 2.0) -> int:
    fb = figures((before / f"{crop}.ann").read_text())
    fa = figures((after / f"{crop}.ann").read_text())
    boxes = json.loads((after / f"{crop}.boxes.json").read_text())
    img = cv2.imread(str(CROPS / f"{crop}.png"))
    img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    pad = 60
    img = cv2.copyMakeBorder(img, pad, pad, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    n = 0
    seen = set()
    for h in boxes.get("heads", []):
        key = (h["line"] + 1, h["part"], h["unit"])  # boxes.json counts lines from 0, the parser from 1
        if key in seen or key not in fb or key not in fa or fb[key] == fa[key]:
            continue
        seen.add(key)
        n += 1
        x0, y0, x1, y1 = (int(v * k) for v in h["box"])
        y0, y1 = y0 + pad, y1 + pad
        cv2.rectangle(img, (x0 - 2, y0 - 2), (x1 + 2, y1 + 2), (0, 160, 0), 3)
        cx = (x0 + x1) // 2
        cv2.putText(img, FIG.get(fb[key], str(fb[key])), (cx - 14, max(22, y0 - 34)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 220), 2, cv2.LINE_AA)
        cv2.putText(img, FIG.get(fa[key], str(fa[key])), (cx - 14, max(44, y0 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 150, 0), 2, cv2.LINE_AA)
    cv2.putText(img, "rojo: antes   verde: ahora", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (60, 60, 60), 2, cv2.LINE_AA)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--crop", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--k", type=float, default=2.0)
    a = ap.parse_args(argv)
    print(draw(Path(a.before), Path(a.after), a.crop, Path(a.out), a.k), "units changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
