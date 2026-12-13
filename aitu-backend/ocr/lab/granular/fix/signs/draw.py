"""Draw the traced rows (``trace.py``): the línea image around the head, 3x, the scene's heads (green; the row's head red), alteraciones (blue, with the kind), puntillos (magenta;
a dot's head named), the dropped items near (grey).

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.signs.draw --set gval [--trace FILE] [--scenes ROOT] [--out DIR] [--kind head:sign] [--only crop,...]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from ...base4 import SCENE_SPLIT
from .trace import OUT as TRACE, S7

PICS = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/signs/pics")
SP = 24
K = {"sostenido": "#", "bemol": "b", "becuadro": "n", "doble-sostenido": "x", "doble-bemol": "bb"}


def panel(img, lin, hid, x0, x1, y0, y1, z=3):
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_GRAY2BGR)
    g = cv2.resize(g, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)

    def R(b, c, t=1):
        cv2.rectangle(g, (int((b[0] - x0) * z), int((b[1] - y0) * z)), (int((b[2] - x0) * z), int((b[3] - y0) * z)), c, t)

    def T(s, b, c, dy=-3):
        cv2.putText(g, s, (int((b[0] - x0) * z), int((b[1] - y0) * z) + dy), cv2.FONT_HERSHEY_SIMPLEX, 0.45, c, 1, cv2.LINE_AA)

    def vis(b):
        return not (b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1)

    for d in lin.get("dropped") or []:
        b = d.get("box")
        if b and vis(b):
            R(b, (150, 150, 150))
            T(str(d.get("why"))[:10], b, (120, 120, 120), dy=int((b[3] - b[1]) * z) + 12)
    for h in lin["heads"]:
        b = h["box"]
        if vis(b):
            R(b, (0, 0, 230) if h["id"] == hid else (0, 160, 0), 2 if h["id"] == hid else 1)
            T(f"{h['id']}{'s' if h.get('small') else ''}", b, (0, 110, 0))
    for a in lin.get("alteraciones") or []:
        b = a["box"]
        if vis(b):
            R(b, (230, 80, 0), 2)
            T(f"{K.get(a.get('kind'), '?')}>{a.get('head')} {a.get('score', 0):.2f}", b, (200, 60, 0))
    for p in lin.get("puntillos") or []:
        b = p["box"]
        if vis(b):
            R(b, (200, 0, 200), 2)
            T(f"{p.get('head')}", [b[0], b[3] + 14 / z], (180, 0, 180))
    return g


def draw(set_name: str, trace: Path | None = None, scenes: Path | None = None, out: Path | None = None, kind: str | None = None, only: set | None = None) -> list[Path]:
    rows = json.loads(Path(trace or TRACE / f"{set_name}.json").read_text())
    scenes = Path(scenes or S7 / set_name / "scenes")
    out = Path(out or PICS / set_name)
    out.mkdir(parents=True, exist_ok=True)
    split = SCENE_SPLIT[set_name]
    paths = []
    for i, r in enumerate(rows):
        if (kind and r["kind"] != kind) or (only and r["crop"] not in only) or "box_linea" not in r:
            continue
        lp = scenes / f"lineas-{split}" / f"{r['linea']}.json"
        lin = json.loads(lp.read_text())
        img = cv2.imread(str(lp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        b = r["box_linea"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        x0, x1 = max(0, int(cx - 7 * SP)), min(img.shape[1], int(cx + 5 * SP))
        y0, y1 = max(0, int(cy - 5 * SP)), min(img.shape[0], int(cy + 5 * SP))
        g = panel(img, lin, r.get("head_id"), x0, x1, y0, y1)
        head = np.full((44, g.shape[1], 3), 255, np.uint8)
        cv2.putText(head, f"{r['crop'][-46:]}  {r['detail']}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(head, f"{r.get('sub')} | {r.get('cause')}: {r.get('why')}", (4, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 160), 1, cv2.LINE_AA)
        p = out / f"{i:03d}-{r['kind'].split(':')[1]}-{r['crop'][-40:]}.png"
        cv2.imwrite(str(p), np.vstack([head, g]))
        paths.append(p)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--trace", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--kind", default=None)
    ap.add_argument("--only", default=None)
    a = ap.parse_args(argv)
    ps = draw(a.set_name, a.trace, a.scenes, a.out, a.kind, set(a.only.split(",")) if a.only else None)
    print(len(ps), "pictures ->", ps[0].parent if ps else "-")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
