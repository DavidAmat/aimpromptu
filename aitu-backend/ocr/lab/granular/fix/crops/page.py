"""The static review page of the flagged pasajes crops (3B.4.1): 3 columns, same-size frames, the crop with the cut edge marked (a red bar 3 px on the edge, the evidence boxed 3 px), a short
tag (kind, confidence, split), click to enlarge (the whole línea with the crop outlined too). High confidence first.

    cd aitu-backend/ocr && PYTHONPATH=. ../.venv/bin/python -m lab.granular.fix.crops.page [--min low|medium|high] [--only kind,kind]

Reads ``bad-crops.csv`` and ``/mnt/ssd2/aimpromptu/ocr/granular/fix/crops/flags.json``; writes ``/mnt/ssd2/aimpromptu/ocr/granular/fix/crops/page/`` (index.html, ``t/`` thumbnails, ``b/`` the
full-size marked crops, ``l/`` the linea images). http://192.168.0.112:8099/08/granular/fix/crops/page/index.html
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import shutil
from pathlib import Path

import cv2

from .flag import CROPS, CSV, DATA, RANK

PAGE = DATA / "page"
RED = (0, 0, 230)
THUMB = 440


def mark(img_bgr, boxes, edge, scale=1.0, bar_len=None):
    """draw the evidence boxes (3 px) and a red bar of 3 px on the cut edge; returns a new image scaled by ``scale``"""
    im = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1.0 else img_bgr.copy()
    H, W = im.shape[:2]
    x0 = min(b[0] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y0 = min(b[1] for b in boxes)
    y1 = max(b[3] for b in boxes)
    for b in boxes:
        cv2.rectangle(im, (int(b[0] * scale) - 2, int(b[1] * scale) - 2), (int(b[2] * scale) + 2, int(b[3] * scale) + 2), (0, 140, 255), 3)
    pad = int(12 * scale)
    if edge in ("top", "bottom"):
        a, b = max(0, int(x0 * scale) - pad), min(W - 1, int(x1 * scale) + pad)
        y = 1 if edge == "top" else H - 2
        cv2.line(im, (a, y), (b, y), RED, 3)
    else:
        a, b = max(0, int(y0 * scale) - pad), min(H - 1, int(y1 * scale) + pad)
        x = 1 if edge == "left" else W - 2
        cv2.line(im, (x, a), (x, b), RED, 3)
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min", default="low")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    rows = [r for r in csv.DictReader(open(CSV)) if RANK[r["confidence"]] >= RANK[a.min]]
    if a.only:
        keep = set(a.only.split(","))
        rows = [r for r in rows if r["what"] in keep]
    raw = json.loads((DATA / "flags.json").read_text())
    for d in ("t", "b", "l"):
        (PAGE / d).mkdir(parents=True, exist_ok=True)
    cards = []
    for r in sorted(rows, key=lambda r: (r["default_filter"] != "yes", -RANK[r["confidence"]], r["what"], r["crop"])):
        cid, kind, edge = r["crop"], r["what"], r["edge"]
        boxes = [f["box"] for f in raw[cid]["flags"] if f["kind"] == kind]
        im = cv2.imread(str(CROPS / f"{cid}.png"))
        big = mark(im, boxes, edge)
        s = THUMB / max(im.shape[:2])
        th = mark(im, boxes, edge, scale=min(1.0, s))
        key = f"{cid}__{kind}"
        cv2.imwrite(str(PAGE / "b" / f"{key}.png"), big)
        cv2.imwrite(str(PAGE / "t" / f"{key}.png"), th)
        lin = CROPS / f"{cid}.linea.png"
        if lin.exists() and not (PAGE / "l" / lin.name).exists():
            shutil.copy(lin, PAGE / "l" / lin.name)
        cards.append((r, key, cid))
    parts = ["<!doctype html><meta charset=utf-8><title>crops mal hechos</title><style>body{font:13px sans-serif;margin:8px;background:#fafafa}"
             ".g{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.c{border:1px solid #bbb;background:#fff;padding:4px}"
             ".f{height:" + str(THUMB) + "px;display:flex;align-items:center;justify-content:center;background:#eee}.f img{max-width:100%;max-height:100%}"
             ".t{padding:3px 0;font-weight:600}.high{color:#b00}.medium{color:#c60}.low{color:#666}small{color:#555;font-weight:400}a{color:#06c}</style>"]
    parts.append(f"<h3>{len(cards)} crops</h3><h3>se quitan (pentagrama cortado)</h3><div class=g>")
    split_done = False
    for r, key, cid in cards:
        if r["default_filter"] != "yes" and not split_done:
            parts.append("</div><h3>para decidir</h3><div class=g>")
            split_done = True
        lin = f"l/{cid}.linea.png"
        parts.append(f"<div class=c><div class=f><a href='b/{html.escape(key)}.png' target=_blank><img loading=lazy src='t/{html.escape(key)}.png'></a></div>"
                     f"<div class='t {r['confidence']}'>{r['what']} &middot; {r['confidence']} &middot; {r['split']} <small><a href='{html.escape(lin)}' target=_blank>l&iacute;nea</a></small></div>"
                     f"<small>{html.escape(cid)}</small></div>")
    parts.append("</div>")
    (PAGE / "index.html").write_text("\n".join(parts))
    print(f"{len(cards)} cards -> {PAGE}/index.html")


if __name__ == "__main__":
    main()
