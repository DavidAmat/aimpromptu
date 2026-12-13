# Copied from aitu-backend/ocr/lab/granular/det/figuras/prep.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The training patches of the readers of the Figuras sueltas detector, cut from the real crops of the granular ``train`` (and ``val``, for the monitor) page groups.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.det.figuras.prep [--jobs 2]

Writes ``/mnt/ssd2/aimpromptu/ocr/granular/det/figuras/data/{tips,heads}.npz``:
  tips:  ``x`` (N, 136, 80) uint8, the window around the free end (tip) of a palo with the tip at row 14 and the stem at column 29, flipped so that the heads are always below (a down palo is
         mirrored vertically); ``y`` 0..4 = the ganchos of a figura suelta (a negra and a blanca 0), 5 = a palo of a grupo (its beams); ``flag`` (N, 136, 80) uint8, the ink of the flag of a
         one-gancho palo (to make 2, 3, 4 ganchos by copy), 0 elsewhere; ``fig`` the figure; ``crop``, ``split``, ``hollow``.
  heads: ``x`` (M, 56, 56) uint8 around the centre of a head, ``y`` 1 = hollow (redonda, blanca), 0 = filled (any other figura, a head of a grupo), 2 = small (nota de adorno, ``sm``), ``crop``, ``split``.
What is cut is read from the matcher's records of the truth (``match/units``): only full records; the notas de adorno and small notes are left out. Train never sees a val or test crop."""
from __future__ import annotations
import argparse, json, sys, time
from multiprocessing import Pool
from pathlib import Path
import cv2, numpy as np
from . import known as K, ink as I
from ..claves import rules as CR

SP = 24.0
OUT = K.G / "det" / "figuras" / "data"
TH, TW, TX, TY = 136, 80, 29, 14     # tip window: height, width, stem column, tip row
HP = 56


def pad_cut(img, x0, y0, w, h, fill=255):
    H, W = img.shape; out = np.full((h, w), fill, img.dtype)
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xb > xa and yb > ya: out[ya - y0:yb - y0, xa - x0:xb - x0] = img[ya:yb, xa:xb]
    return out


def tip_patch(img, xs, tip, up, fill=255):
    x0 = int(round(xs)) - TX
    y0 = int(round(tip)) - TY if up else int(round(tip)) - (TH - TY - 1)
    p = pad_cut(img, x0, y0, TW, TH, fill)
    return p if up else p[::-1].copy()


def flag_mask(nlp, stem_rows, long: float = 3.6):
    """the ink of the flag in a tip window of the staff-line-free ink ``nlp`` (bool): the pieces right of the stem that touch it, from the tip to 3.6 spaces down (and above the head), that do not run
    off the window's right edge (a slur, a beam)"""
    m = np.zeros_like(nlp); lim = int(min(TY + long * SP, TY + stem_rows - 12)); lim = max(lim, 0)
    c0 = TX + 3
    sub = nlp[:lim, c0:c0 + int(1.5 * SP)]
    if sub.size == 0 or not sub.any(): return m
    d = cv2.dilate(sub.astype(np.uint8), np.ones((3, 3), np.uint8))
    n, lab = cv2.connectedComponents(d, connectivity=8); keep = []
    for k in range(1, n):
        ys, xs = np.nonzero((lab == k) & sub)
        if len(ys) >= 12 and xs.min() <= 4 and ys.min() <= 1.6 * SP: keep.append(k)
    if keep: m[:lim, c0:c0 + sub.shape[1]] = np.isin(lab, keep) & sub
    return m


def stem_rows_of(nlp):
    """rows of ink contiguous along the stem column from the tip row"""
    col = nlp[:, TX - 2:TX + 3].any(1); r = TY
    while r < TH and (col[r] or (r + 1 < TH and col[r + 1]) or (r + 2 < TH and col[r + 2])): r += 1
    return r - TY


def one(cid: str):
    sc = K.scene(cid)
    if sc is None: return [], []
    row = K.T._crop_rows().get(cid)
    img = cv2.imread(str(K.T.CROPS / row["image"]), cv2.IMREAD_GRAYSCALE)
    if img is None: return [], []
    st = CR.staffs_from_ocr(sc["ocr"], img.shape[1]); ic = I.Ink(img, st); nl8 = K.T.remove_lines(ic.loose, CR.lines_of(st), ic.lw).astype(np.uint8) * 255   # the loose level: a thin flag
    recs = json.load(open(K.UNITS / f"{cid}.json")) if (K.UNITS / f"{cid}.json").is_file() else []
    tips, heads = [], []
    byu = {u["key"]: u for u in sc["units"]}
    for u in sc["units"]:   # the small heads (notas de adorno, ``gr`` / ``gr/``, and ``sm``) of every unit, beamed or not: class 2
        if u["kind"] in ("adorno", "small") or (u["kind"] == "grupo" and u.get("size")):
            for h in u["heads"]:
                if h["box"] is None: continue
                cx, cy = 0.5 * (h["box"][0] + h["box"][2]), 0.5 * (h["box"][1] + h["box"][3])
                heads.append((pad_cut(img, int(round(cx)) - HP // 2, int(round(cy)) - HP // 2, HP, HP), 2, cid))
    for r in recs:
        cat = r["categoria"]
        if cat not in ("figuras-sueltas", "grupos"): continue
        palos = [q for q in r["parts"] if q["label"] == "palo" and q.get("stem")]
        if cat == "figuras-sueltas":
            u = byu.get(r["key"]); fig = r["fields"]["figure"]
            if u is None: continue
            lab = {1: 0, 2: 0, 4: 0, 8: 1, 16: 2, 32: 3, 64: 4}[fig]
            for q in palos[:1]:
                s = q["stem"]; up = bool(s["up"]); tp = tip_patch(img, s["x"], s["tip"], up); nlp = tip_patch(nl8, s["x"], s["tip"], up, 0) > 0
                fl = flag_mask(nlp, stem_rows_of(nlp), 3.6 if lab <= 1 else 4.8) if lab >= 1 else np.zeros_like(nlp)
                tips.append((tp, lab, fl, fig, cid))
            for h in u["heads"]:
                if h["box"] is None: continue
                cx, cy = 0.5 * (h["box"][0] + h["box"][2]), 0.5 * (h["box"][1] + h["box"][3])
                heads.append((pad_cut(img, int(round(cx)) - HP // 2, int(round(cy)) - HP // 2, HP, HP), int(fig <= 2), cid))
        else:
            for q in palos:
                s = q["stem"]; up = bool(s["up"]); tips.append((tip_patch(img, s["x"], s["tip"], up), 5, np.zeros((TH, TW), bool), 0, cid))
            for q in r["parts"]:
                if q["label"] != "cabeza": continue
                cx, cy = 0.5 * (q["box"][0] + q["box"][2]), 0.5 * (q["box"][1] + q["box"][3])
                heads.append((pad_cut(img, int(round(cx)) - HP // 2, int(round(cy)) - HP // 2, HP, HP), 0, cid))
    return tips, heads


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--jobs", type=int, default=2); ap.add_argument("--splits", default="train,val")
    a = ap.parse_args(argv); cv2.setNumThreads(1); OUT.mkdir(parents=True, exist_ok=True)
    res = {"tips": {}, "heads": {}}
    for sp in a.splits.split(","):
        if sp == "test": print("refused: test"); return 2
        crops = K.crops_of(sp); t0 = time.time()
        with Pool(a.jobs) as p: out = p.map(one, crops, chunksize=8)
        tips = [t for o in out for t in o[0]]; heads = [h for o in out for h in o[1]]
        res["tips"][sp] = tips; res["heads"][sp] = heads
        print(sp, len(crops), "crops", len(tips), "tips", len(heads), "heads", round(time.time() - t0), "s", flush=True)
    T_ = {"x": [], "y": [], "flag": [], "fig": [], "crop": [], "split": []}; H_ = {"x": [], "y": [], "crop": [], "split": []}
    for sp, tips in res["tips"].items():
        for tp, lab, fl, fig, cid in tips: T_["x"].append(tp); T_["y"].append(lab); T_["flag"].append(fl.astype(np.uint8)); T_["fig"].append(fig); T_["crop"].append(cid); T_["split"].append(sp)
    for sp, hs in res["heads"].items():
        for hp, lab, cid in hs: H_["x"].append(hp); H_["y"].append(lab); H_["crop"].append(cid); H_["split"].append(sp)
    np.savez_compressed(OUT / "tips.npz", **{k: np.array(v) for k, v in T_.items()}); np.savez_compressed(OUT / "heads.npz", **{k: np.array(v) for k, v in H_.items()})
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
