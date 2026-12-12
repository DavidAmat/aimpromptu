"""Draws the predictions (red) and the truth (green: grace units, blue: ``sm``, grey: normal units) of notas de adorno on crops, zoomed, for the errors or for everything.

    PYTHONPATH=ocr .venv/bin/python -m lab.granular.det.adornos.view --pred DIR [--split val] [--errors FILE.jsonl | --all] [--out DIR] [--zoom 2] [--sheet 6]"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

TXT = cv2.FONT_HERSHEY_SIMPLEX


def draw(img, pred, sc=None, region=None, zoom=2.0, title="", dropped=True):
    """a BGR picture of ``img`` (grey) with the adornos of ``pred`` and the truth ``sc`` (``known.scene``) inside ``region`` [x0, y0, x1, y1]"""
    im = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR); H, W = img.shape
    x0, y0, x1, y1 = [int(v) for v in (region or [0, 0, W, H])]; x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0: return np.full((60, 120, 3), 255, np.uint8)
    z = lambda v: int(round(v * zoom))
    out = cv2.resize(im[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    def rect(b, col, t=1, off=0):
        cv2.rectangle(out, (z(b[0] - x0) - off, z(b[1] - y0) - off), (z(b[2] - x0) + off, z(b[3] - y0) + off), col, t)
    if sc:
        for u in sc["units"]:
            col = {"adorno": (0, 170, 0), "small": (255, 120, 0), "figura": (150, 150, 150), "grupo": (150, 150, 150)}[u["kind"]]
            for h in u["heads"]:
                if h["box"]: rect(h["box"], col, 2 if u["kind"] == "adorno" else 1, 3)
    for a in pred.get("adornos", []):
        col = (0, 0, 255) if not a.get("in_time") else (200, 0, 200)
        for m in a["members"]:
            for h in m["heads"]: rect(h["box"], col, 2)
            if m.get("palo"): rect(m["palo"], (0, 120, 255), 1)
        for pl in a.get("polys", []): cv2.polylines(out, [np.array([[z(q[0] - x0), z(q[1] - y0)] for q in pl["points"]], np.int32)], True, (0, 200, 255), 1)
        for al in a.get("alteraciones", []):
            if al.get("box"): rect(al["box"], (255, 0, 255), 1)
        b = a["box"]; txt = f"{a['kind'][0]}{''.join(str(m['figure']) for m in a['members'])[:8]} r{a.get('ratio', 0):.2f}{' /' if a.get('slash') else ''}{' IT' if a.get('in_time') else ''}"
        cv2.putText(out, txt, (z(b[0] - x0), max(10, z(b[1] - y0) - 3)), TXT, 0.4, col, 1, cv2.LINE_AA)
    if dropped:
        for d in pred.get("dropped", []):
            if d.get("box"): rect(d["box"], (0, 255, 255), 1, 2)
    if title: cv2.putText(out, title, (2, 12), TXT, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
    return out


def sheet(tiles, cols=3, w=640):
    hs = []
    for t in tiles:
        s = w / t.shape[1]; hs.append(cv2.resize(t, (w, max(1, int(t.shape[0] * s)))))
    rows = []
    for i in range(0, len(hs), cols):
        r = hs[i:i + cols]; hh = max(t.shape[0] for t in r); rows.append(np.hstack([np.pad(t, ((0, hh - t.shape[0]), (0, 0), (0, 0)), constant_values=255) for t in r] + [np.full((hh, w, 3), 255, np.uint8)] * (cols - len(r))))
    return np.vstack(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--pred", required=True, type=Path); ap.add_argument("--split", default="val"); ap.add_argument("--errors", type=Path, default=None)
    ap.add_argument("--all", action="store_true"); ap.add_argument("--out", type=Path, required=True); ap.add_argument("--zoom", type=float, default=2.0); ap.add_argument("--sheet", type=int, default=6); ap.add_argument("--pad", type=float, default=3.0)
    ap.add_argument("--read-test-once", action="store_true"); ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.read_test_once: print("refused", file=sys.stderr); return 2
    a.out.mkdir(parents=True, exist_ok=True); jobs = []
    if a.errors:
        for line in open(a.errors):
            e = json.loads(line)
            if e.get("crop"): jobs.append((e["crop"], e.get("box"), f"{e.get('what', '')} {e['kind']} {e.get('detail') or ''}"[:70]))
    else:
        jobs = [(c, None, c) for c in K.crops_of(a.split)]
    seen = set(); tiles = []
    for cid, box, title in jobs:
        if a.only and a.only not in cid: continue
        key = (cid, tuple(box) if box else None)
        if key in seen: continue
        seen.add(key); f = a.pred / f"{cid}.json"
        if not f.is_file(): continue
        d = json.loads(f.read_text())
        if not box and not a.all and not d.get("adornos"): continue
        img = cv2.imread(str(T.CROPS / T._crop_rows()[cid]["image"]), 0); sc = K.scene(cid); pad = a.pad * 24
        region = [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad] if box else None
        tiles.append(draw(img, d, sc, region, a.zoom, title + " " + cid.split("__p0")[0][-24:] + cid[-14:]))
    n = a.sheet
    for i in range(0, len(tiles), n):
        cv2.imwrite(str(a.out / f"sheet-{i // n:03d}.png"), sheet(tiles[i:i + n], 2 if n <= 4 else 3, 800 if n <= 4 else 640))
    print(len(tiles), "pictures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
