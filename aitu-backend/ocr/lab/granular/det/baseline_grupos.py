"""The baseline of the Grupos detector: the OCR of today turned into prediction JSONs (``lab/granular/det/README.md`` section 2), then measured.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.baseline_grupos [--out DIR] [--no-measure]

Reads ``/mnt/ssd2/aimpromptu/ocr/granular/ocr/<crop>.json`` (the OCR of today: heads, stems with their counts, grupos = stems joined by líneas
gruesas) and its beam mask. Writes, under ``--out`` (default ``/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/ocr-today``):

- ``pred/<sample id>.json``: one per granular ``val`` grupos tile, with only what lies inside the tile (the tile's own pixels);
- ``pred-crops/<crop>.json``: one per pasajes crop of ``crops-val.txt`` (train and dev crops whose page group is ``val`` in ``dataset/granular/splits.csv``
  or has no granular page group); whole crop pixels;
- ``measure-val/`` and ``measure-crops/`` with the metrics of both.

The conversion: a head = a box of the OCR head (``w`` x ``h`` around its centre; score = its score); a palo = the OCR stem (5 px wide, its ``y0``..``y1``;
score 1); a grupo = an OCR grupo (score 1) with a member per stem (its heads, its ``left`` / ``right`` counts; the figure is 8 * 2^(max - 1); a count
of 0 on a member of a grupo is read as 1); ``polys`` = one rough shape (level 1, no stubs): the parallelogram with vertical sides at the first and last stem,
along the line of the stem tips, as thick as the largest ``left`` / ``right`` count says (16 px a línea gruesa), on the side of the heads. (``MODE``: the
beam mask, as the minimum rotated rectangles of its pieces along that line, was tried: linea-gruesa recall 33 % against 67 %; the blocky stride-8 mask
bleeds 8 px on every side. ``both`` moves the parallelogram to the mask: 63 %.) In a tile a grupo keeps the members whose stem shows in the tile (at least 2).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from lab.granular import match as M
from lab.granular import tiles as T
from lab.granular.det import measure_grupos as MG
from lab.granular.det import measure_grupos_crops as MC

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular")
OUT = ROOT / "det" / "grupos" / "ocr-today"
SP = 24.0
STEM_W = 5.0


def figure_of(left: int, right: int) -> int:
    return {1: 8, 2: 16, 3: 32, 4: 64}[min(4, max(1, left, right))]


BEAM_T = 16.0  # px: thickness of one línea gruesa at 24 px per space
BEAM_GAP = 2.0
MODE = "tips"  # "mask": rotated rectangles of the mask pieces; "tips": parallelogram from the tip line and the counts; "both": the tips one moved to the mask


def beam_polys(mask: np.ndarray | None, stems: list[dict], mode: str | None = None) -> list[dict]:
    """A rough poly of the líneas gruesas of a grupo (crop pixels, one level-1 shape): ``tips``: the parallelogram with vertical sides at the first and last
    stem, along the line of the stem tips, as thick as the largest count (``left`` / ``right``) says, on the side of the heads; ``mask``: the minimum rotated
    rectangles of the pieces of the beam mask along that line; ``both``: the ``tips`` parallelogram moved along y to the centre of the mask pixels near it."""
    mode = mode or MODE
    xs = [s["x"] for s in stems]
    x0, x1 = min(xs) - 2.0, max(xs) + 3.0
    if len(stems) < 2 or max(xs) - min(xs) <= 1:
        return []
    f = np.polyfit(xs, [s["tip"] for s in stems], 1)
    n = max(1, max(max(s["left"], s["right"]) for s in stems))
    t = BEAM_T * n + BEAM_GAP * (n - 1)
    sgn = 1.0 if stems[0]["up"] else -1.0  # a stem up: the heads are below the tip
    ya, yb = float(np.polyval(f, x0)), float(np.polyval(f, x1))

    def para(dy0=0.0):
        return {"level": 1, "stub": False, "points": [[round(x0, 1), round(ya + dy0, 1)], [round(x1, 1), round(yb + dy0, 1)],
                                                       [round(x1, 1), round(yb + dy0 + sgn * t, 1)], [round(x0, 1), round(ya + dy0 + sgn * t, 1)]]}

    if mode == "tips" or mask is None:
        return [para()]
    H, W = mask.shape
    lo, hi = int(max(0, min(ya, yb) - 1.6 * SP)), int(min(H, max(ya, yb) + 1.6 * SP))
    xa, xb = int(max(0, x0)), int(min(W, x1))
    if hi <= lo or xb <= xa:
        return [para()]
    sub = mask[lo:hi, xa:xb].copy()
    yy, xx = np.mgrid[lo:hi, xa:xb]
    sub[np.abs(yy - np.polyval(f, xx)) > 1.6 * SP] = 0
    if mode == "both":
        if sub.sum() < 0.4 * SP * SP:
            return [para()]
        off = float(np.mean((yy - np.polyval(f, xx))[sub > 0]))
        return [para(off - sgn * t / 2)]
    out = []
    n_, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    for i in range(1, n_):
        if st[i, cv2.CC_STAT_AREA] < 0.4 * SP * SP or st[i, cv2.CC_STAT_WIDTH] < 0.8 * SP:
            continue
        pts = (np.column_stack(np.nonzero(lab == i))[:, ::-1] + [xa, lo]).astype(np.float32)
        box = cv2.boxPoints(cv2.minAreaRect(pts))
        out.append({"level": 1, "stub": False, "points": [[round(float(x), 1), round(float(y), 1)] for x, y in box]})
    return out or [para()]


def load_mask(cid: str) -> np.ndarray | None:
    ocr, p = T.load_ocr(cid)
    if p is None:
        return None
    im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    a = im[..., 3] if im.ndim == 3 and im.shape[2] == 4 else im
    return (a > 0).astype(np.uint8)


def ocr_to_pred(ocr: dict, mask: np.ndarray | None, region: list | None = None) -> dict:
    """The prediction of the OCR of today for a crop (``region`` None) or for the tile ``region`` = [x0, y0, x1, y1] in crop pixels (the output is in tile pixels)."""
    tx, ty, tx1, ty1 = region if region else (0, 0, ocr["W"], ocr["H"])
    w, h = tx1 - tx, ty1 - ty
    heads = ocr["heads"]
    hbox = []
    cab = []
    for i, k in enumerate(heads):
        b = [k["x"] - k["w"] / 2 - tx, k["y"] - k["h"] / 2 - ty, k["x"] + k["w"] / 2 - tx, k["y"] + k["h"] / 2 - ty]
        a = MG.area(b)
        ok = a > 0 and (region is None or MG.inter(b, [0, 0, w, h]) >= 0.5 * a)
        hbox.append(MG.clip(b, w, h) if ok else None)
        if ok:
            cab.append({"box": [round(v, 1) for v in hbox[-1]], "score": round(float(k["score"]), 3)})
    sbox = []
    palos = []
    for s in ocr["stems"]:
        b = [s["x"] - STEM_W / 2 - tx, s["y0"] - ty, s["x"] + STEM_W / 2 - tx, s["y1"] - ty]
        c = MG.clip(b, w, h)
        ok = 0 <= (b[0] + b[2]) / 2 <= w and c[3] - c[1] >= 0.4 * SP and c[2] > c[0]
        sbox.append(c if ok else None)
        if ok:
            palos.append({"box": [round(v, 1) for v in c], "score": 1.0})
    grupos = []
    for g in ocr["grupos"]:
        ids = [i for i in g["stems"] if sbox[i] is not None]
        if len(ids) < 2:
            continue
        ids.sort(key=lambda i: ocr["stems"][i]["x"])
        members = []
        for i in ids:
            s = ocr["stems"][i]
            hs = [hbox[j] for j in s["heads"] if hbox[j] is not None]
            members.append({"palo": [round(v, 1) for v in sbox[i]], "tip": [round(s["x"] - tx, 1), round(s["tip"] - ty, 1)], "up": bool(s["up"]),
                            "heads": [[round(v, 1) for v in b] for b in hs], "left": int(s["left"]), "right": int(s["right"]),
                            "figure": figure_of(int(s["left"]), int(s["right"])), "score": 1.0})
        polys = [{"level": p["level"], "stub": p["stub"], "points": [[round(x - tx, 1), round(y - ty, 1)] for x, y in p["points"]]} for p in beam_polys(mask, [ocr["stems"][i] for i in ids])]
        allb = [m["palo"] for m in members] + [b for m in members for b in m["heads"]]
        box = [min(b[0] for b in allb), min(b[1] for b in allb), max(b[2] for b in allb), max(b[3] for b in allb)]
        grupos.append({"score": 1.0, "box": box, "members": members, "polys": polys})
    return {"grupos": grupos, "cabezas": cab, "palos": palos}


def val_crops() -> list[str]:
    """Pasajes train and dev crops (with a truth and an OCR JSON) whose page group is ``val`` in granular ``splits.csv`` or has no granular page group."""
    gs = {r["group"]: r["split"] for r in csv.DictReader(open(MG.DATASET / "splits.csv"))}
    sm = MC.split_of_crops()
    rows = {}
    for line in open(M.SAMPLES / "crops.jsonl"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    out = []
    for cid, sp in sorted(sm.items()):
        if sp not in MC.ALLOWED or cid not in rows or not (M.SAMPLES / "ann" / f"{cid}.ann").is_file() or not (ROOT / "ocr" / f"{cid}.json").is_file():
            continue
        r = rows[cid]
        g = gs.get(T.group_of(r["pdf"], r["page"]))
        if g in (None, "val"):
            out.append(cid)
    return out


def run(out: Path = OUT, measure: bool = True) -> dict:
    out = Path(out)
    (out / "pred").mkdir(parents=True, exist_ok=True)
    (out / "pred-crops").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    samples = MG.load_samples("val")
    cache = {}
    for s in samples:
        c = s["crop"]
        if c not in cache:
            ocr, _ = T.load_ocr(c)
            cache = {c: (ocr, load_mask(c))}
        ocr, mask = cache[c]
        pred = ocr_to_pred(ocr, mask, s["tile_box"])
        (out / "pred" / f"{s['id']}.json").write_text(json.dumps(pred, separators=(",", ":")))
    crops = val_crops()
    (out / "crops-val.txt").write_text("".join(c + "\n" for c in crops))
    n = 0
    for c in crops:
        ocr, _ = T.load_ocr(c)
        if ocr is None or "heads" not in ocr:
            continue
        (out / "pred-crops" / f"{c}.json").write_text(json.dumps(ocr_to_pred(ocr, load_mask(c)), separators=(",", ":")))
        n += 1
    print(f"{len(samples)} tiles and {n} crops written under {out} in {time.time() - t0:.0f}s")
    res = {}
    if measure:
        res["granular"] = MG.run(out / "pred", "val", out / "measure-val")
        res["crops"] = MC.run(out / "pred-crops", crops, out / "measure-crops")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--no-measure", action="store_true")
    a = ap.parse_args(argv)
    run(a.out, not a.no_measure)
    return 0


if __name__ == "__main__":
    sys.exit(main())
