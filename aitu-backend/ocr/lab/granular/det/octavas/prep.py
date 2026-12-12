"""Builds the cache of the TRAIN crops of the Octavas detector (granular page groups of ``train`` only) and the clean real number glyphs to paste.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.octavas.prep [--workers 3]

Per crop: the grey image, the staff lines, the targets of the packs found by the matcher (``dash``: the ink of the line boxes, hook included; ``num8`` / ``num15``: the ink of the number boxes), and
``open`` (the truth has octava marks that no pack explains: the crop is not used at all, its octavas are somewhere unknown). A crop with no open mark is a CLEAN background: every other
ink in it (fingering digits, "cresc. - - -", pedal lines, trino lines, slurs) is a negative. Glyphs: the real numbers (``glyphs.pkl``) pasted by ``data.py`` beside drawn lines."""
from __future__ import annotations
import argparse, pickle, sys
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K
from ... import tiles as T

OUT = Path("/mnt/ssd2/aimpromptu/ocr/models/det/octavas/cache")
cv2.setNumThreads(1)


def build(cid: str):
    try:
        c = T.Crop(cid)
    except Exception:
        return None
    kn = K.known(cid); H, W = c.img.shape; ink = c.img < c.thr_loose
    dash = np.zeros((H, W), bool); n8 = np.zeros((H, W), bool); n15 = np.zeros((H, W), bool); G = []
    sp = float(np.median([(cols[4] - cols[0])[~np.isnan(cols[0])].mean() / 4 for cols in c.lines if (~np.isnan(cols[0])).any()] or [24.0]))
    for r in kn["octavas"]:
        x0, y0, x1, y1 = [int(round(v)) for v in r["linea"]]; y0, y1 = max(0, y0 - 1), min(H, y1 + 2); x0, x1 = max(0, x0 - 1), min(W, x1 + 2)
        dash[y0:y1, x0:x1] |= ink[y0:y1, x0:x1]
        if r["numero"] is not None:
            a, b, cc, d = [int(round(v)) for v in r["numero"]]; a, b, cc, d = max(0, a), max(0, b), min(W, cc), min(H, d)
            if cc - a < 4 or d - b < 4: continue
            m = ink[b:d, a:cc].copy()
            # the number is not the line: keep the ink left of the first dash only when the boxes overlap
            lx = int(round(r["linea"][0])) - a
            if 4 < lx < m.shape[1]: m[:, lx:] &= ~dash[b:d, a + lx:cc]
            (n15 if r["kind"].startswith("15") else n8)[b:d, a:cc] |= m
            if m.sum() > 30 and r["kind"] in ("8va", "8vb"): G.append({"img": c.img[b:d, a:cc].copy(), "ink": m.copy(), "bg": int(np.median(c.img[max(0, b - 5):d + 5, max(0, a - 5):cc + 5])), "sp": sp, "cid": cid, "kind": r["kind"]})
    n = [(float(r["linea"][0]), float(r["linea"][1]), float(r["linea"][2]), float(r["linea"][3])) for r in kn["octavas"]]
    return {"cid": cid, "img": c.img, "W": W, "H": H, "staffs": [cols.astype(np.float32) for cols in c.lines], "dash": np.packbits(dash, axis=1), "n8": np.packbits(n8, axis=1), "n15": np.packbits(n15, axis=1),
            "open": bool(kn["open"]), "lines": n, "kinds": [r["kind"] for r in kn["octavas"]], "sp": sp, "thr": int(c.thr_loose)}, G


def work(cid):
    try:
        return cid, build(cid), ""
    except Exception:
        import traceback
        return cid, None, traceback.format_exc()[-300:]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=3); a = ap.parse_args(); OUT.mkdir(parents=True, exist_ok=True)
    crops = K.crops_of("train"); print("train crops", len(crops), flush=True); gl, ok, bad = [], 0, []
    with Pool(a.workers) as p:
        for cid, r, err in p.imap_unordered(work, crops, chunksize=4):
            if r is None: bad.append((cid, err)); continue
            d, g = r; pickle.dump(d, open(OUT / f"{cid}.pkl", "wb"), protocol=4); gl += g; ok += 1
    pickle.dump({"numbers": gl}, open(OUT / "glyphs.pkl", "wb"), protocol=4)
    print("ok", ok, "bad", len(bad), bad[:2], "glyphs", len(gl))


if __name__ == "__main__":
    sys.exit(main())
