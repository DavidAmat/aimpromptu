"""Contact sheets of heading crops for a look by eye (app venv): ``--manifest M --out DIR --per 8 --width 1300``. Each crop gets its id above it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--per", type=int, default=8)
    ap.add_argument("--width", type=int, default=1300)
    a = ap.parse_args()
    rows = [json.loads(ln) for ln in Path(a.manifest).read_text().splitlines() if ln.strip() and "#page" not in ln.split('"png"')[0]]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for s in range(0, len(rows), a.per):
        parts = []
        for r in rows[s:s + a.per]:
            im = cv2.imread(r["png"], cv2.IMREAD_GRAYSCALE)
            h, w = im.shape
            im = cv2.resize(im, (a.width, max(1, int(h * a.width / w))), interpolation=cv2.INTER_AREA)
            lab = np.full((26, a.width), 255, np.uint8)
            cv2.putText(lab, f"{r['id']}  ({r['note'] or 'ok'})", (4, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 0, 1)
            parts += [lab, im, np.full((6, a.width), 120, np.uint8)]
        cv2.imwrite(str(out / f"sheet{s // a.per + 1}.png"), np.vstack(parts))
    print(f"{len(rows)} crops -> {out}")


if __name__ == "__main__":
    main()
