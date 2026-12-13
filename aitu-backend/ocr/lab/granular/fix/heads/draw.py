"""Look at the heads a step changed: before (scene-6) over after (a trial root), 2x, boxes and places, around each moved head.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.heads.draw --set gval --name h1 [--out DIR] [--only línea,...]

One PNG per moved head to ``--out`` (default ``/mnt/ssd2/aimpromptu/ocr/granular/fix/small/heads/pics/<name>/<set>/``): the scene-6 drawing on top, the trial's below; a moved head's box is red, the others green, a number is the head's place.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

S6 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene6")
TR = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/small/heads/pics")
SPLIT = {"gval": "val", "gtrain": "train", "pdev": "pdev"}


def panel(img, scene, moved, x0, x1, y0, y1, mark=()):
    g = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    for h in scene["heads"]:
        b = h["box"]
        if b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1:
            continue
        c = (0, 0, 230) if h["id"] in moved else (0, 150, 0)
        cv2.rectangle(g, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), c, 1)
    sub = cv2.resize(g[int(y0):int(y1), int(x0):int(x1)], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    for h in scene["heads"]:
        b = h["box"]
        if b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1:
            continue
        c = (0, 0, 230) if h["id"] in moved else (0, 110, 0)
        cv2.putText(sub, str(h["place"]), (int((b[0] - x0) * 2), int((b[1] - y0) * 2) - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1, cv2.LINE_AA)
    return sub


def draw(set_name: str, name: str, out: Path | None = None, only: set | None = None, pad: int = 130) -> list:
    split = SPLIT[set_name]
    out = Path(out or OUT / name / set_name)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    new_root = TR / set_name / name / "scenes" / f"lineas-{split}"
    for f in sorted(new_root.glob("*.json")):
        if only and f.stem not in only:
            continue
        new = json.loads(f.read_text())
        mv = (new.get("params") or {}).get("heads")
        if not mv:
            continue
        old = json.loads((S6 / set_name / "scenes" / f"lineas-{split}" / f.name).read_text())
        img = cv2.imread(str(f.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        H = {h["id"]: h for h in new["heads"]}
        moved = {m["head"] for m in mv}
        for m in mv:
            b = H[m["head"]]["box"]
            x0, x1 = max(0, b[0] - pad), min(img.shape[1], b[2] + pad)
            y0, y1 = max(0, b[1] - 3.2 * 24), min(img.shape[0], b[3] + 3.2 * 24)
            top, bot = panel(img, old, moved, x0, x1, y0, y1), panel(img, new, moved, x0, x1, y0, y1)
            pic = np.vstack([top, np.full((6, top.shape[1], 3), 255, np.uint8), bot])
            p = out / f"{f.stem}.{m['head']}.png"
            cv2.imwrite(str(p), pic)
            paths.append(str(p))
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None)
    a = ap.parse_args(argv)
    for p in draw(a.set_name, a.name, Path(a.out) if a.out else None, set(a.only.split(",")) if a.only else None):
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
