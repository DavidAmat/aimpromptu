"""A drawing of a part of a línea: the base members' figure (top) and the zoom members' figure (bottom) over their palos, the figures that differ in red.

    cd aitu-backend/ocr && ../.venv/bin/python -m lab.granular.fix.zoom.pics --src <source root> --run <step output root> --split train --name <línea> --x0 100 --x1 900 --out x.png
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .density import Cfg, _cx, members_of
from .merge import palo_match


def _panel(img, mems, x0, x1, y0, y1, k, title, other, cfg):
    c = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_GRAY2BGR)
    c = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    for i, (palo, fig) in enumerate(mems):
        if not (x0 <= _cx(palo) <= x1):
            continue
        diff = not any(palo_match(palo, o, cfg) and f == fig for o, f in other)
        col = (0, 0, 255) if diff else (0, 140, 0)
        px = int((_cx(palo) - x0) * k)
        ya, yb = int((palo[1] - y0) * k), int((palo[3] - y0) * k)
        cv2.line(c, (px, ya), (px, yb), col, 1)
        cv2.putText(c, str(fig), (px - 9, max(12, ya - 4 - 12 * (i % 2))), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1, cv2.LINE_AA)
    cv2.putText(c, title, (4, c.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 0, 0), 1, cv2.LINE_AA)
    return c


def draw(src_scene: dict, new_scene: dict, img, x0: int, x1: int, k: float = 2.0, y0: int | None = None, y1: int | None = None, final: bool = False) -> np.ndarray:
    cfg = Cfg()
    base = [(m["palo"], m["m"]["figure"]) for m in members_of(src_scene)]
    if final:  # the members of the output scene (after the replacement and the reconcile)
        zm = [(m["palo"], m["m"]["figure"]) for m in members_of(new_scene)]
    else:
        zm = [(m["palo"], m["figure"]) for m in new_scene["params"]["zoom"]["members"]]
    inx = [p for p, _ in base + zm if x0 <= _cx(p) <= x1]
    ya = int(max(0, min(p[1] for p in inx) - 50)) if y0 is None else y0
    yb = int(min(img.shape[0], max(p[3] for p in inx) + 50)) if y1 is None else y1
    top = _panel(img, base, x0, x1, ya, yb, k, "base figures", zm, cfg)
    bot = _panel(img, zm, x0, x1, ya, yb, k, "final figures" if final else "zoom figures", base, cfg)
    return np.vstack([top, np.full((6, top.shape[1], 3), 90, np.uint8), bot])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--x0", type=int, required=True)
    ap.add_argument("--x1", type=int, required=True)
    ap.add_argument("--final", action="store_true", help="the bottom panel shows the output scene's members (after reconcile) instead of the raw zoom reads")
    ap.add_argument("--k", type=float, default=2.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    p = f"lineas-{a.split}/{a.name}"
    s = json.loads((Path(a.src) / f"{p}.json").read_text())
    n = json.loads((Path(a.run) / f"{p}.json").read_text())
    img = cv2.imread(str(Path(a.run) / f"{p}.png"), cv2.IMREAD_GRAYSCALE)
    cv2.imwrite(a.out, draw(s, n, img, a.x0, a.x1, a.k, final=a.final))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
