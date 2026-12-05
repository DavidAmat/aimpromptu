"""Draw the real tip/digit labels of e05b on their crops (zoomed): label l|r fN in green, D1's own in red when different; digits T / F.

    PYTHONPATH=ocr .venv/bin/python -m lab.train.dense.draw_real --labels DIR --out DIR ID...
"""
import argparse
import json
from pathlib import Path

import cv2

from ..heads.eval import CROPS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--zoom", type=float, default=1.5)
    ap.add_argument("ids", nargs="+")
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    z = a.zoom
    for cid in a.ids:
        r = json.loads((Path(a.labels) / f"{cid}.json").read_text())
        img = cv2.resize(cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_COLOR), None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
        for t in r["tips"]:
            p = (int(t["c"][0] * z), int(t["c"][1] * z))
            cv2.circle(img, p, 5, (0, 160, 0), -1)
            cv2.putText(img, f"{t['left']}|{t['right']}" + (f" f{t['flag']}" if t["flag"] else ""), (p[0] - 16, p[1] - 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 140, 0), 2)
            if tuple(t["d1"][:2]) != (t["left"], t["right"]):
                cv2.putText(img, f"D1 {t['d1'][0]}|{t['d1'][1]}", (p[0] - 16, p[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1)
        for d in r["digits"]:
            p = (int(d["c"][0] * z), int(d["c"][1] * z))
            c = (200, 0, 120) if d["cls"] == "tuplet_num" else (120, 120, 120)
            cv2.rectangle(img, (p[0] - 12, p[1] - 12), (p[0] + 12, p[1] + 12), c, 2)
            cv2.putText(img, "T" if d["cls"] == "tuplet_num" else "F", (p[0] - 12, p[1] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.6, c, 2)
        cv2.imwrite(str(Path(a.out) / f"{cid}.png"), img)


if __name__ == "__main__":
    main()
