"""A zoomed look at a crop (3B.4.17): the original with the reading's head boxes (U red, L blue, other green; the text line number under each)
and the scene's alteraciones (orange), cut to an x window and enlarged.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.columns.look --readings DIR --scenes DIR <crop> --x0 X --x1 X [--zoom 2] --out PNG
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
COLORS = {"U": (230, 0, 0), "L": (0, 0, 230)}


def look(crop: str, readings: Path, scenes: Path | None, x0: float, x1: float, zoom: float = 2.0) -> Image.Image:
    im = Image.open(IMAGES / f"{crop}.png").convert("RGB")
    d = ImageDraw.Draw(im)
    b = json.loads((readings / f"{crop}.boxes.json").read_text())
    for h in b["heads"]:
        bx = h["box"]
        d.rectangle(bx, outline=COLORS.get(h["part"], (0, 150, 0)), width=2)
        d.text((bx[0], bx[3] + 1), str(h["line"] + 1), fill=(0, 140, 0))
    if scenes is not None:
        p = scenes / f"{crop}.json"
        if p.is_file():
            for a in json.loads(p.read_text()).get("alteraciones", []):
                d.rectangle(a["box"], outline=(255, 140, 0), width=2)
    x0, x1 = max(0, int(x0)), min(im.width, int(x1))
    im = im.crop((x0, 0, x1, im.height))
    return im.resize((int(im.width * zoom), int(im.height * zoom)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("crop")
    ap.add_argument("--readings", type=Path, required=True)
    ap.add_argument("--scenes", type=Path, default=None)
    ap.add_argument("--x0", type=float, default=0)
    ap.add_argument("--x1", type=float, default=1e9)
    ap.add_argument("--zoom", type=float, default=2.0)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    look(a.crop, a.readings, a.scenes, a.x0, a.x1, a.zoom).save(a.out)
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
