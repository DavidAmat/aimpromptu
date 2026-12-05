"""Draw the labels of accepted crops (boxes by class; small ones in orange) : python -m lab.train.align.draw LABELS OUT N [seed]."""
import json, random, sys
from pathlib import Path
import cv2

COL = {"head_filled": (0, 0, 255), "head_hollow": (0, 170, 0), "head_whole": (255, 0, 0)}
labels, out, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
files = sorted(labels.glob("*.json"))
random.Random(int(sys.argv[4]) if len(sys.argv) > 4 else 0).shuffle(files)
out.mkdir(parents=True, exist_ok=True)
for f in files[:n]:
    lab = json.loads(f.read_text())
    img = cv2.imread(f"/mnt/ssd2/aimpromptu/ocr/crops/dataset/{lab['id']}.png", cv2.IMREAD_COLOR)
    big = cv2.resize(img, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    for o in lab["objects"]:
        x0, y0, x1, y1 = (int(v * 1.5) for v in o["box"])
        cv2.rectangle(big, (x0, y0), (x1, y1), (0, 140, 255) if o["small"] else COL[o["cls"]], 2)
    cv2.imwrite(str(out / f"{lab['id']}.png"), big)
