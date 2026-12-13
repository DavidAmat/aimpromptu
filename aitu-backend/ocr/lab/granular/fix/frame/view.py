"""Zoomed drawings of the rows of ``causes.py``: the línea image around the row, the scene's staff lines (blue), the real heads (green, red for the row's head) with their
places, the perfect head of a missing row (magenta, dashed), and for marks the region between the row's neighbours. One PNG a row.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.frame.view --set gval [--rows causes.jsonl] [--kinds head:missing,head:extra] [--scenes ROOT] [--out DIR] [--zoom 3]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from ...base4 import SCENE_SPLIT
from .causes import OUT as CAUSES, S7

FRAME = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/frame")


def _lines(sub, scene, a, c, b, zoom, col=(255, 120, 0)):
    for st in scene["staffs"]:
        r = np.array(st["lines"], float)
        if r.ndim != 2 or r.shape[1] < 6:
            continue
        for k in range(5):
            pts = [((x - a) * zoom, int((np.interp(x, r[:, 0], r[:, k + 1]) - c) * zoom)) for x in range(int(a), int(b), 3)]
            cv2.polylines(sub, [np.array(pts, np.int32)], False, col, 1)


def draw(scene: dict, img: np.ndarray, center, half=(90, 110), zoom=3, mark=None, pbox=None, label="", show_lines=True) -> np.ndarray:
    cx, cy = center
    a, b = int(max(0, cx - half[0])), int(min(img.shape[1], cx + half[0]))
    c, d = int(max(0, cy - half[1])), int(min(img.shape[0], cy + half[1]))
    sub = cv2.cvtColor(img[c:d, a:b], cv2.COLOR_GRAY2BGR)
    sub = cv2.resize(sub, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_NEAREST)
    if show_lines:
        _lines(sub, scene, a, c, b, zoom)
    for o in scene["heads"]:
        bx = o["box"]
        if bx[2] < a or bx[0] > b or bx[3] < c or bx[1] > d:
            continue
        col = (0, 0, 255) if o["id"] == mark else (0, 160, 0)
        cv2.rectangle(sub, (int((bx[0] - a) * zoom), int((bx[1] - c) * zoom)), (int((bx[2] - a) * zoom), int((bx[3] - c) * zoom)), col, 1)
        cv2.putText(sub, f"{o['place']}{'s' if o.get('small') else ''}", (int((bx[2] - a) * zoom) + 2, int((bx[1] - c) * zoom) + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1)
    for bar in scene.get("bars", []):
        x = bar["x"]
        if a <= x <= b:
            cv2.line(sub, (int((x - a) * zoom), 0), (int((x - a) * zoom), 12), (200, 0, 200), 2)
    if pbox is not None:
        p = [int((pbox[0] - a) * zoom), int((pbox[1] - c) * zoom), int((pbox[2] - a) * zoom), int((pbox[3] - c) * zoom)]
        for i in range(p[0], p[2], 6):
            cv2.line(sub, (i, p[1]), (min(i + 3, p[2]), p[1]), (255, 0, 255), 1)
            cv2.line(sub, (i, p[3]), (min(i + 3, p[2]), p[3]), (255, 0, 255), 1)
        for j in range(p[1], p[3], 6):
            cv2.line(sub, (p[0], j), (p[0], min(j + 3, p[3])), (255, 0, 255), 1)
            cv2.line(sub, (p[2], j), (p[2], min(j + 3, p[3])), (255, 0, 255), 1)
    bar_h = 18
    out = np.full((sub.shape[0] + bar_h, max(sub.shape[1], 10), 3), 255, np.uint8)
    out[bar_h:, : sub.shape[1]] = sub
    cv2.putText(out, label[:150], (3, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 180), 1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--rows", default=None)
    ap.add_argument("--kinds", default="head:missing,head:extra")
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--zoom", type=int, default=3)
    ap.add_argument("--crops", default=None)
    a = ap.parse_args(argv)
    split = SCENE_SPLIT[a.set_name]
    root = Path(a.scenes or S7 / a.set_name / "scenes")
    rows = [json.loads(x) for x in open(a.rows or CAUSES / f"{a.set_name}.jsonl")]
    kinds = set(a.kinds.split(","))
    crops = set(a.crops.split(",")) if a.crops else None
    out = Path(a.out or FRAME / "look" / a.set_name)
    out.mkdir(parents=True, exist_ok=True)
    idx = json.loads((root / f"index-{split}.json").read_text())["crops"]
    for i, r in enumerate(rows):
        if r["kind"] not in kinds or (crops and r["crop"] not in crops):
            continue
        e = idx[r["crop"]]
        lp = root / f"lineas-{split}" / f"{e['linea']}.json"
        scene = json.loads(lp.read_text())
        img = cv2.imread(str(lp.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        dx, dy = e["shift"]
        mark = pbox = None
        if r["kind"] == "head:missing" and r.get("pbox"):
            b = r["pbox"]
            pbox = [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
            center = ((pbox[0] + pbox[2]) / 2, (pbox[1] + pbox[3]) / 2)
            mark = r.get("real")
        elif r["kind"] == "head:extra" and r.get("rbox"):
            b = r["rbox"]
            center = ((b[0] + b[2]) / 2 + dx, (b[1] + b[3]) / 2 + dy)
            mark = r.get("real")
        else:
            bx = e["box"]
            center = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
        if r["kind"].startswith("head:"):
            lab = f"{i} {r['kind'][5:]} {r.get('detail')} p{r.get('place', r.get('rplace'))} {r['why'][:30]} | T {r.get('truth_text', '')[:40]} | R {r.get('read_text', '')[:40]}"
            im = draw(scene, img, center, zoom=a.zoom, mark=mark, pbox=pbox, label=lab)
        else:
            bx = e["box"]
            lab = f"{i} {r['kind']} {r.get('detail')} {r['why'][:30]}"
            im = draw(scene, img, center, half=((bx[2] - bx[0]) / 2 + 20, (bx[3] - bx[1]) / 2 + 10), zoom=1, label=lab)
        p = out / f"{i:03d}_{r['kind'].replace(':', '-')}_{r['crop']}.png"
        cv2.imwrite(str(p), im)
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
