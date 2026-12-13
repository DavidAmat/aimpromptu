"""Pictures of alignment (3B.4.17): the original crop, scene-8's drawing and the new drawing, stacked at one scale (24 px a staff space), each
drawing shifted so that its heads stand under the original's (the median offset of the heads, as ``fix.spacing.measure``).

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 26-29 .venv/bin/python -m lab.granular.fix.columns.pictures --set pdev \\
        --new DIR [--new-flag module:ATTR=value ...] --out DIR [--x0 X --x1 X] <crop> [<crop> ...]

``--new``: the folder of the new readings (``.ann`` + ``.boxes.json``); ``--new-flag``: switches set only while the new row is drawn
(``lab.granular.fix.spacing.layout:STEM_X=1``). The rows: original / scene-8 (its reading, the layout of 3B.4.6) / new. ``--x0 --x1``: a window in
the crop's pixels (the drawings are cut to the same window through the offset). Each row carries the mean and max error of the heads.
"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

from ...scene8.run8 import _flag
from ..spacing import layout as LY
from ..spacing import pictures as SP

S8 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene8")


def _flags(specs: list[str]) -> dict:
    """Set the flags; return their old values ({(module, attr): value})."""
    old = {}
    for spec in specs:
        lhs = spec.partition("=")[0]
        mod, _, attr = lhs.partition(":")
        old[(mod, attr)] = getattr(importlib.import_module(mod), attr)
        _flag(spec)
    return old


def _restore(old: dict) -> None:
    for (mod, attr), v in old.items():
        setattr(importlib.import_module(mod), attr, v)


def _drawing(crop: str, readings: Path) -> tuple[Image.Image, float, dict]:
    ann = (readings / f"{crop}.ann").read_text(encoding="utf-8")
    boxes = json.loads((readings / f"{crop}.boxes.json").read_text())
    return SP._row(ann, boxes, LY.build(ann, boxes))


def picture(crop: str, set_name: str, new: Path, new_flags: list[str], x0: float | None = None, x1: float | None = None) -> Image.Image:
    orig = Image.open(SP.IMAGES / f"{crop}.png").convert("RGB")
    rows = [("original", orig, 0.0, None)]
    img, off, st = _drawing(crop, S8 / set_name / "final" / "reader")
    rows.append(("scene-8", img, off, st))
    old = _flags(new_flags)
    try:
        img, off, st = _drawing(crop, new)
    finally:
        _restore(old)
    rows.append(("nuevo", img, off, st))
    a = 0 if x0 is None else int(x0)
    b = orig.width if x1 is None else int(x1)
    label, pad = 130, 10
    cut = []
    for name, im, off, st in rows:
        if name == "original":
            cut.append((name, im.crop((a, 0, b, im.height)), st))
        else:
            dx = round((off + SP.MARGIN) * SP.SPACE)  # drawing x = original x + dx
            cut.append((name, im.crop((a + dx, 0, b + dx, im.height)), st))
    w = label + (b - a) + pad
    h = sum(im.height for _, im, _ in cut) + pad * (len(cut) + 1)
    out = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(out)
    y = pad
    for name, im, st in cut:
        out.paste(im, (label, y))
        d.text((6, y + 6), name, fill=(0, 0, 0))
        if st is not None and st.get("mean_all") is not None:
            d.text((6, y + 22), f"error medio {st['mean_all']:.2f}", fill=(90, 90, 90))
            d.text((6, y + 36), f"error max {st['max_all']:.2f}", fill=(90, 90, 90))
        y += im.height + pad
        d.line([(0, y - pad // 2), (w, y - pad // 2)], fill=(190, 190, 190), width=1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("crops", nargs="+")
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--new", type=Path, required=True)
    ap.add_argument("--new-flag", action="append", default=[])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--x0", type=float, default=None)
    ap.add_argument("--x1", type=float, default=None)
    ap.add_argument("--zoom", type=float, default=1.0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    for c in a.crops:
        im = picture(c, a.set_name, a.new, a.new_flag, a.x0, a.x1)
        if a.zoom != 1.0:
            im = im.resize((int(im.width * a.zoom), int(im.height * a.zoom)))
        p = a.out / f"{c}.png"
        im.save(p)
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
