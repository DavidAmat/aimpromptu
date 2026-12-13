"""Draw the dots the step drops (3B.4.13): the línea around the dot, 3x; the dropped dot boxed red, the second stem (P1) or the twin dot and the bar (P3) blue, heads green, the other puntillos magenta.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.puntillos.draw --set gval --linea chopin__archive__nocturnes__p0088__l1 [--head h36] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from ...base4 import SCENE_SPLIT
from . import step as ST

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/signs/trials/pics-puntillos")
SP = 24


def draw(set_name: str, linea: str, head: str | None = None, out: Path | None = None, z: int = 3) -> list[Path]:
    split = SCENE_SPLIT[set_name]
    p = S7 / set_name / "scenes" / f"lineas-{split}" / f"{linea}.json"
    sc = json.loads(p.read_text())
    img = cv2.imread(str(p.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
    out = Path(out or OUT)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for m in ST.classify(sc, img, ST.CFG):
        if head and m.get("head") != head:
            continue
        b = m["box"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        x0, x1 = max(0, int(cx - 5 * SP)), min(img.shape[1], int(cx + 4 * SP))
        y0, y1 = max(0, int(cy - 5 * SP)), min(img.shape[0], int(cy + 5 * SP))
        g = cv2.resize(cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_GRAY2BGR), None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)

        def R(bb, c, t=1):
            cv2.rectangle(g, (int((bb[0] - x0) * z), int((bb[1] - y0) * z)), (int((bb[2] - x0) * z), int((bb[3] - y0) * z)), c, t)

        for h in sc["heads"]:
            if not (h["box"][2] < x0 or h["box"][0] > x1 or h["box"][3] < y0 or h["box"][1] > y1):
                R(h["box"], (0, 160, 0), 1)
        for q in sc["puntillos"]:
            R(q["box"], (200, 0, 200), 1)
        if m["why"] == "ignored-stem":
            R(m["stem"], (230, 80, 0), 2)
        else:
            R(m["twin_box"], (230, 80, 0), 2)
            cv2.line(g, (int((m["bar"] - x0) * z), 0), (int((m["bar"] - x0) * z), g.shape[0]), (230, 80, 0), 1)
        R(b, (0, 0, 230), 2)
        head_bar = np.full((24, g.shape[1], 3), 255, np.uint8)
        cv2.putText(head_bar, f"{linea[-44:]} {m['why']} {m.get('head') or m.get('bar_kind')}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        f = out / f"{set_name}-{linea[-40:]}-{m['why']}-{m['i']}.png"
        cv2.imwrite(str(f), np.vstack([head_bar, g]))
        paths.append(f)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--linea", required=True)
    ap.add_argument("--head", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    for f in draw(a.set_name, a.linea, a.head, a.out):
        print(f)
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
