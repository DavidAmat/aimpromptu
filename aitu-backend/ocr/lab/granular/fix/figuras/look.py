"""Zoomed drawings of the traced figure rows (3B.4.12): the crop's part of the línea image with the scene's units on it.

    cd aitu-backend && PYTHONPATH=ocr .venv/bin/python -m lab.granular.fix.figuras.look --set gtrain --crops a,b [--trace FILE.jsonl] [--scenes ROOT] [--out DIR] [--k 2]

Heads: green = in a grupo member, blue = figura, red = orphan, magenta = adorno; a head of a traced row has a thick yellow frame. Palos: the member's or figura's palo box with its
figure (a member also its counts ``l/r``); the grupo polys thin grey-green. Under the image: one line per row (truth unit -> read unit, sub-cause, cause).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from ... import base4 as B
from ...reader import measure as RM

S7 = Path("/mnt/ssd2/aimpromptu/ocr/granular/scene7")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/fix/figuras/look")
GREEN, BLUE, RED, MAG, YEL, GREY = (0, 150, 0), (200, 90, 0), (0, 0, 220), (200, 0, 200), (0, 200, 255), (120, 160, 120)
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _u(u: dict) -> str:
    return f"{u['fig']}{'.' * u['dots']}{' b' + str(u['counts']) if u['grupo'] else ''}{' ' + u['size'] if u['size'] else ''} n{u['n']}"


def draw(set_name: str, crop: str, rows: list[dict], scenes: Path, out: Path, k: float = 2.0, margin: int = 60, focus: float = 0.0) -> Path:
    split = B.SCENE_SPLIT[set_name]
    ri = RM.real_inputs(crop, split, scenes)
    lin = ri["linea"]
    x0, y0, x1, y1 = ri["box"]
    png = scenes / f"lineas-{split}" / f"{lin['image']['id']}.png"
    img = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE)
    H, W = img.shape
    X0, Y0, X1, Y1 = max(0, int(x0) - margin), max(0, int(y0) - margin), min(W, int(x1) + margin), min(H, int(y1) + margin)
    rb = [r["real_box"] for r in rows if r.get("real_box")]
    if focus and rb:  # a window of `focus` spaces around the heads of the rows
        sx, sy = ri["shift"]
        f = focus * 24
        X0, X1 = max(0, int(min(b[0] for b in rb) + sx - f)), min(W, int(max(b[2] for b in rb) + sx + f))
        Y0, Y1 = max(0, int(min(b[1] for b in rb) + sy - 0.7 * f)), min(H, int(max(b[3] for b in rb) + sy + 0.7 * f))
    sub = cv2.cvtColor(img[Y0:Y1, X0:X1], cv2.COLOR_GRAY2BGR)
    sub = cv2.resize(sub, None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)

    def P(x, y):
        return int((x - X0) * k), int((y - Y0) * k)

    def rect(b, c, t=1):
        cv2.rectangle(sub, P(b[0], b[1]), P(b[2], b[3]), c, t)

    def text(s, x, y, c):
        cv2.putText(sub, s, P(x, y), FONT, 0.45, c, 1, cv2.LINE_AA)

    owner = {}
    for g in lin["grupos"]:
        for poly in g.get("polys", []):
            pts = np.array([P(*p) for p in poly["points"]], np.int32)
            cv2.polylines(sub, [pts], True, GREY, 1)
        for m in g["members"]:
            for h in m["heads"]:
                owner[h] = GREEN
            if m.get("palo"):
                rect(m["palo"], GREEN, 1)
                pb = m["palo"]
                text(f"{m.get('figure')} {m.get('left')}/{m.get('right')}{'*' if m.get('inferred') else ''}", pb[0] - 4, (pb[1] if m.get("up") else pb[3] + 9), GREEN)
    for f in lin["figuras"]:
        for h in f["heads"]:
            owner[h] = BLUE
        if f.get("palo"):
            rect(f["palo"], BLUE, 1)
            pb = f["palo"]
            text(f"{f.get('figure')}g{f.get('ganchos')}{'~' if f.get('palo_broken') else ''}", pb[2] + 2, (pb[1] + 8 if f.get("up") else pb[3]), BLUE)
        else:
            hb = lin_heads(lin, f["heads"])
            if hb:
                text(f"{f.get('figure')}", hb[2] + 2, hb[1], BLUE)
    for a in lin["adornos"]:
        for m in a["members"]:
            for h in m["heads"]:
                owner[h] = MAG
    hx = {h["id"]: h for h in lin["heads"]}
    for h in lin["heads"]:
        rect(h["box"], owner.get(h["id"], RED), 1)
        if h.get("hollow"):
            cv2.circle(sub, P(*((h["box"][0] + h["box"][2]) / 2, (h["box"][1] + h["box"][3]) / 2)), 2, RED, -1)
    dx, dy = ri["shift"]
    for r in rows:
        if r.get("real_box"):
            b = r["real_box"]
            rect([b[0] + dx - 3, b[1] + dy - 3, b[2] + dx + 3, b[3] + dy + 3], YEL, 2)
    rect([x0, y0, x1, y1], (0, 0, 0), 1)
    lines = [f"{crop}  ({set_name}; green grupo, blue figura, red orphan, magenta adorno, dot = hollow)"]
    for r in rows:
        lines.append(f"L{r['truth_line']} {r['head']}: {_u(r['truth'])} -> {_u(r['read'])}   {r['sub']} / {r['cause']} ({r['why']}) head {r['real_head']}")
    pad = 18 * len(lines) + 8
    canvas = np.full((sub.shape[0] + pad, max(sub.shape[1], 900), 3), 255, np.uint8)
    canvas[: sub.shape[0], : sub.shape[1]] = sub
    for i, s in enumerate(lines):
        cv2.putText(canvas, s, (6, sub.shape[0] + 16 + 18 * i), FONT, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{set_name}-{crop}.png"
    cv2.imwrite(str(p), canvas)
    return p


def lin_heads(lin, ids):
    bs = [h["box"] for h in lin["heads"] if h["id"] in ids]
    if not bs:
        return None
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", required=True, dest="set_name")
    ap.add_argument("--crops", default=None)
    ap.add_argument("--trace", default=None)
    ap.add_argument("--scenes", default=None)
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--k", type=float, default=2.0)
    ap.add_argument("--focus", type=float, default=0.0, help="crop to this many spaces around the rows' heads")
    a = ap.parse_args(argv)
    tr = Path(a.trace or f"/mnt/ssd2/aimpromptu/ocr/granular/fix/figuras/trace/scene7-{a.set_name}.jsonl")
    rows = [json.loads(line) for line in tr.read_text().splitlines()] if tr.is_file() else []
    crops = a.crops.split(",") if a.crops else sorted({r["crop"] for r in rows})
    scenes = Path(a.scenes or S7 / a.set_name / "scenes")
    for c in crops:
        print(draw(a.set_name, c, [r for r in rows if r["crop"] == c], scenes, Path(a.out), a.k, focus=a.focus))
    return 0


if __name__ == "__main__":
    sys.exit(main())
