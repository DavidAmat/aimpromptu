"""Drawings of a run, for the orchestrator: the crop with the real scene on it and the lines that differ under it.

    cd aitu-backend && PYTHONPATH=ocr:src taskset -c 23-25 .venv/bin/python -m lab.granular.reader.draw --run <name> --crops a,b

One PNG per crop in `runs/<name>/draw/`: the crop image with the scene's heads (green = right, red = a critical difference names the
head; a head the scene lacks is drawn red at the place of the perfect one), the other items in blue (signs, dots, claves, armaduras,
silencios, octava numbers and lines, trinos, numeros, bars), 3 px lines; under it the truth line and the read line of each difference
(kind, cause). Scenes come from `summary.json` of the run (`real` or `perfect`); the reading from the `.ann` the run wrote.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from aitu_ocr.annotation import parse
from aitu_ocr.metrics import compare
from aitu_ocr.metrics.compare import CRITICAL

from . import measure as M
from . import perfect as P
from .causes import Causes

GREEN, RED, BLUE = (0, 160, 0), (0, 0, 220), (200, 90, 0)  # BGR
LINE = 3
FONT = cv2.FONT_HERSHEY_SIMPLEX
MAX_TEXT_LINES = 16


def _box(img, b, color):
    cv2.rectangle(img, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), color, LINE)


def _lines(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def draw_crop(run: str, crop: str, summary: dict, out_dir: Path) -> Path:
    scenes = summary["scenes"]
    split = summary.get("split") or "val"
    sdir = Path(summary["scenes_out"]) if summary.get("scenes_out") else M.scenes_dir(scenes)
    real = Path(str(scenes)).name == "real"
    perfect = M._load_scene(crop, "perfect" if real else scenes)
    if real:
        ri = M.real_inputs(crop, split, summary.get("scene_root"))
        scene, dx, dy = ri["crop_scene"], *ri["shift"]
        lbars = ri["linea"]["bars"]
        bar_x = lambda i: (lbars[i]["x"] - dx) if i is not None and 0 <= i < len(lbars) else None  # noqa: E731
    else:
        scene = perfect
        bar_x = lambda i: perfect["bars"][i]["x"] if i is not None and 0 <= i < len(perfect["bars"]) else None  # noqa: E731
    bj = sdir / f"{crop}.boxes.json"
    boxes = json.loads(bj.read_text()) if bj.exists() else {}
    truth_text = (P.ANN / f"{crop}.ann").read_text()
    read_text = (sdir / f"{crop}.ann").read_text()
    rows = M.diff_rows(compare(truth_text, read_text), crop, None)
    cz = Causes(scene, perfect, boxes, bar_x)
    for r in rows:
        r["cause"], r["why"] = cz.of(r)

    img = cv2.imread(str(P.CROP_IMAGES / f"{crop}.png"))
    if img is None:
        raise FileNotFoundError(crop)
    # which heads a critical difference names
    named, missing = set(), []
    for r in rows:
        if r["severity"] != CRITICAL or not r["kind"].startswith("head:"):
            continue
        if r["kind"] == "head:extra":
            rid = cz._read_head(r)
            if rid is not None:
                named.add(rid)
            continue
        pid = cz._perfect_head(r["truth_line"], r.get("_t_staff"), r.get("_t_place"))
        if pid is None:
            continue
        rid = cz.d["heads"][pid]["real"]
        if rid is not None:
            named.add(rid)
        else:
            missing.append(perfect["heads"][[h["id"] for h in perfect["heads"]].index(pid)]["box"])
    # items in blue
    for key in ("alteraciones", "puntillos", "claves", "armaduras", "silencios", "numeros", "trinos"):
        for it in scene.get(key, []):
            if it.get("box"):
                _box(img, it["box"], BLUE)
    for o in scene.get("octavas", []):
        for k in ("numero", "linea"):
            if o.get(k):
                _box(img, o[k], BLUE)
    H = img.shape[0]
    for b in scene.get("bars", []):
        cv2.line(img, (int(b["x"]), 0), (int(b["x"]), H), BLUE, LINE)
    for h in scene["heads"]:
        _box(img, h["box"], RED if h["id"] in named else GREEN)
    for b in missing:
        _box(img, b, RED)
    # the text under the image
    W = max(img.shape[1], 900)
    texts = []
    tl, rl = _lines(P.ANN / f"{crop}.ann"), _lines(sdir / f"{crop}.ann")
    seen = set()
    for r in rows:
        t, rd = r["truth_line"], r["read_line"]
        key = (r["kind"], t, rd)
        if key in seen:
            continue
        seen.add(key)
        ttxt = tl[t - 1] if t != "" and 0 < t <= len(tl) else ""
        rtxt = rl[rd - 1] if rd != "" and 0 < rd <= len(rl) else ""
        texts.append((r["severity"] == CRITICAL, f"{r['severity'][:4]} {r['kind']} [{r['cause']}]"))
        if ttxt:
            texts.append((r["severity"] == CRITICAL, f"   T{t}: {ttxt[:150]}"))
        if rtxt:
            texts.append((r["severity"] == CRITICAL, f"   R{rd}: {rtxt[:150]}"))
        if len(texts) >= MAX_TEXT_LINES * 3:
            texts.append((False, "..."))
            break
    pad = 22 * (len(texts) + 2)
    canvas = np.full((img.shape[0] + pad, W, 3), 255, np.uint8)
    canvas[: img.shape[0], : img.shape[1]] = img
    y = img.shape[0] + 20
    cv2.putText(canvas, f"{crop}  run {run}", (5, y), FONT, 0.5, (0, 0, 0), 1)
    for crit, tx in texts:
        y += 22
        cv2.putText(canvas, tx, (5, y), FONT, 0.5, RED if crit and not tx.startswith("   ") else (0, 0, 0), 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{crop}.png"
    cv2.imwrite(str(path), canvas)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--crops", required=True, help="comma separated crop ids")
    a = ap.parse_args(argv)
    run_dir = M.RUNS / a.run
    summary = json.loads((run_dir / "summary.json").read_text())
    for c in a.crops.split(","):
        sp = P.split_of(c)
        if sp not in P.ALLOWED:
            print(f"{c}: split {sp!r} not allowed", file=sys.stderr)
            return 2
        print(draw_crop(a.run, c, summary, run_dir / "draw"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
