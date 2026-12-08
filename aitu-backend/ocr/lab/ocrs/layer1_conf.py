"""Layer 1 (3.1.4.3): a calibrated confidence per head and per stem tip (beam / gancho counts), and the binary `sure` / `unsure` flag for layer 2.

Why: the vision LLM of layer 2 copies a wrong hint ~65 % of the time, precise hints with an `unsure` mark beat many hints, and numbers in a prompt hurt.
So the output that matters is a probability, calibrated on DEV (never on val), used to choose a binary flag whose precision on the "sure" set is measured.

API (all inputs are what ``layer1.py`` already has: the net's raw maps, the geometry of ``layer1_staff``)::

    feats = head_features(maps, geo, thr=0.4)    # the heads of ``layer1_staff.net_heads(detect(maps), geo)`` (same order), each a dict with the features
    conf  = head_conf(feats)                     # calibrated P(the head is right: pentagrama and place), numpy array
    sure  = head_sure(conf)                      # bool array: conf >= the `unsure` threshold of calib.json
    tf    = tip_features(maps, thr=0.25)         # the tips of ``layer1.detect`` (same order)
    tc    = tip_conf(tf)                         # calibrated P(left and right beam counts, and the gancho count, are right)
    ts    = tip_sure(tc)
    g     = grupo_conf(tc_of_its_tips)           # product over the tips of a grupo; grupo_sure(g)
    crop_sure(head_sure, tip_sure)               # every head and every tip counted is sure

``calib.json`` (default ``/mnt/ssd2/aimpromptu/ocr/models/r3/D3L/calib.json``) holds the fitted models (a logistic regression on standardised features, or an
isotonic table) and the thresholds. It is fitted by ``python -m lab.ocrs.layer1_conf fit`` from the table ``extract`` writes. Stages::

    cd aitu-backend && PYTHONPATH=ocr OMP_NUM_THREADS=3 taskset -c 16-31 .venv/bin/python -m lab.ocrs.layer1_conf extract   # net maps + features + labels, dev and val (CPU)
    ... fit      # cross-validated choice on dev, calibrator + thresholds -> calib.json
    ... report   # val once -> summary.md, metrics.json, reliability tables

Net D3L (fp32, CPU), fits and numbers: ``/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/confidence/``.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import pickle
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter

STRIDE = 4
SP = 24.0
CALIB = Path("/mnt/ssd2/aimpromptu/ocr/models/r3/D3L/calib.json")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/confidence")
D3L = Path("/mnt/ssd2/aimpromptu/ocr/models/r3/D3L/last.pt")
HEAD_THR = 0.4  # the score the assembler keeps heads at
TIP_THR = 0.25  # the score the assembler keeps tips at
CAND_LO = 0.1  # low-score head candidates (a missing head the net sees weakly)
HEAD_FEATURES = ["logit_score", "margin", "frac", "ledger", "n_missing_ledger", "small", "kind_hollow", "dist_ratio", "nb_same", "nb_adj", "frac_ledger"]
TIP_FEATURES = ["logit_tip", "logit_pl", "logit_pr", "logit_pf", "nz_left", "nz_right", "min_p", "prod_p", "logit_prod", "cnt_l", "cnt_r", "beams3", "mism_prev", "mism_next", "no_prev", "no_next"]


def _logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _peaks(m, thr):
    mx = maximum_filter(m, size=3, mode="constant")
    ys, xs = np.nonzero((m == mx) & (m >= thr))
    return list(zip(ys.tolist(), xs.tolist()))


# ------------------------------------------------------------------ heads

def head_peaks(maps, thr=CAND_LO):
    """Every head peak >= thr of the net's maps: dicts with x, y (12 px/space), score, the six class probabilities, class index."""
    h, w = (int(v) for v in maps["shape"])
    hm = maps["heads"]
    s, c = hm.max(0), hm.argmax(0)
    out = []
    for yy, xx in _peaks(s, thr):
        px = (xx + float(maps["hoff"][0, yy, xx])) * STRIDE
        py = (yy + float(maps["hoff"][1, yy, xx])) * STRIDE
        if px < w + 8 and py < h + 8:
            out.append({"x12": px, "y12": py, "score": float(s[yy, xx]), "probs": hm[:, yy, xx].astype(float).tolist(), "cls": int(c[yy, xx])})
    return out


def head_features(maps, geo, thr=HEAD_THR, tol=8.0):
    """The heads >= thr that ``layer1_staff.net_heads`` keeps, in its order, with the features of the confidence. Each dict: staff, place, small, kind, score,
    x, y (crop px at 24 px/space) and `f` = the feature values by name (``HEAD_FEATURES``)."""
    from lab.ocrs import layer1_staff as L1

    xr = geo.xr
    pk = head_peaks(maps, min(thr, CAND_LO))  # the neighbour features always see the weak peaks too
    rows = []
    for p in pk:
        x, y = p["x12"] / 0.5, p["y12"] / 0.5
        if not (xr[0] - tol <= x <= xr[1] + tol):
            continue
        si, pl, pf = geo.place(x, y)
        if not L1.in_region(x, y, si, geo.own, geo.foreign):
            continue
        rows.append({"staff": si, "place": pl, "pf": pf, "small": p["cls"] >= 3, "kind": p["cls"] % 3, "score": p["score"], "x": x, "y": y, "probs": p["probs"]})
    for r in rows:
        r["f"] = _head_f(r, rows, geo)
    return [r for r in rows if r["score"] >= thr]


def _head_f(r, rows, geo):
    from lab.ocrs import layer1_staff as L1

    probs = sorted(r["probs"], reverse=True)
    si, x, y, pl = r["staff"], r["x"], r["y"], r["place"]
    t, b, sp = geo.band(si, x)
    ledger = pl < 0 or pl > 8
    nmiss = 0
    if ledger and geo.ledger:
        need = int(math.ceil((-pl if pl < 0 else pl - 8) / 2))
        led = geo.chain(si, x, y)
        if led is not None:
            nmiss = sum(1 for n in range(1, need + 1) if not (n < len(led.found) and led.found[n]))
        else:
            nmiss = need
    # distance (staff spaces) from the head to its own pentagrama's band and to the nearest other one
    d = sorted((max(geo.band(i, x)[0] - y, y - geo.band(i, x)[1], 0.0) / geo.band(i, x)[2], i) for i in range(len(geo.own)))
    d_own = next(v for v, i in d if i == si) if len(d) else 0.0
    others = [v for v, i in d if i != si]
    ratio = d_own / (d_own + others[0]) if others and (d_own + others[0]) > 1e-6 else 0.0
    inf = geo.infos[si] if si < len(geo.infos) else None
    refit_bad = 0.0 if (inf is not None and inf.ok) else 1.0
    nb_same = nb_adj = 0.0
    for q in rows:
        if q is r or q["staff"] != si:
            continue
        dx = abs(q["x"] - x)
        if q["place"] == pl and dx < 1.5 * SP:
            nb_same = max(nb_same, q["score"])
        elif abs(q["place"] - pl) == 1 and dx < 1.0 * SP:
            nb_adj = max(nb_adj, q["score"])
    return {"logit_score": float(_logit(r["score"])), "margin": probs[0] - probs[1], "frac": abs(r["pf"] - round(r["pf"])), "ledger": float(ledger), "n_missing_ledger": float(nmiss),
            "small": float(r["small"]), "kind_hollow": float(r["kind"] == 1), "kind_whole": float(r["kind"] == 2), "dist_ratio": ratio, "refit_bad": refit_bad, "nb_same": nb_same, "nb_adj": nb_adj,
            "frac_ledger": abs(r["pf"] - round(r["pf"])) * float(ledger)}


def head_candidates(maps, geo, lo=CAND_LO, hi=HEAD_THR, path=CALIB):
    """Weak peaks (score in [lo, hi)) that pass the same place / region filter: heads the net sees weakly, to be offered to layer 2 as `unsure` extra heads. Each dict of
    ``head_features`` plus `conf` = P(it is a truth head that the reported heads miss), an isotonic fit on dev (a few rows: read it as a band, not a number)."""
    rows = [h for h in head_features(maps, geo, lo) if h["score"] < hi]
    if rows:
        c = np.interp([h["score"] for h in rows], load_calib(path)["cand"]["model"]["x"], load_calib(path)["cand"]["model"]["y"])
        for h, v in zip(rows, c):
            h["conf"] = float(v)
    return rows


# ------------------------------------------------------------------ tips

def tip_features(maps, thr=TIP_THR):
    """The tips of ``layer1.detect`` (same order): x, y (24 px), the argmax counts left / right / flag, the tip score, the probabilities of those counts."""
    out = []
    tp = maps["tip"]
    for yy, xx in _peaks(tp, thr):
        x = float((xx + maps["tip_off"][0, yy, xx]) * STRIDE * 2)
        y = float((yy + maps["tip_off"][1, yy, xx]) * STRIDE * 2)
        pl_, pr_, pf_ = (maps[k][:, yy, xx].astype(float) for k in ("left", "right", "flag"))
        l, r, f = int(pl_.argmax()), int(pr_.argmax()), int(pf_.argmax())
        q = (float(pl_[l]), float(pr_[r]), float(pf_[f]))
        out.append({"x": x, "y": y, "left": l, "right": r, "flag": f, "score": float(tp[yy, xx]), "p": q,
                    "f": {"logit_tip": float(_logit(tp[yy, xx])), "logit_pl": float(_logit(q[0])), "logit_pr": float(_logit(q[1])), "logit_pf": float(_logit(q[2])),
                          "nz_left": float(l > 0), "nz_right": float(r > 0), "min_p": min(q), "prod_p": q[0] * q[1] * q[2], "logit_prod": float(_logit(q[0] * q[1] * q[2]))}})
    # neighbours on the same beam line: the previous / next tip within 5 sp in x and 2.5 sp in y; the beams between two stems should be seen from both sides
    for t in out:
        pv = [q for q in out if 0 < t["x"] - q["x"] <= 5 * SP and abs(q["y"] - t["y"]) <= 2.5 * SP]
        nx = [q for q in out if 0 < q["x"] - t["x"] <= 5 * SP and abs(q["y"] - t["y"]) <= 2.5 * SP]
        pv = max(pv, key=lambda q: q["x"]) if pv else None
        nx = min(nx, key=lambda q: q["x"]) if nx else None
        t["f"].update({"cnt_l": float(t["left"]), "cnt_r": float(t["right"]), "beams3": float(max(t["left"], t["right"]) >= 3),
                       "mism_prev": float(pv is not None and pv["right"] != t["left"]), "mism_next": float(nx is not None and nx["left"] != t["right"]),
                       "no_prev": float(pv is None), "no_next": float(nx is None)})
    return out


# ------------------------------------------------------------------ calibrators

def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


class Cal:
    """A fitted calibrator: kind 'identity' (the raw probability in `col`), 'logistic' (standardised features, w, b) or 'isotonic' (a monotone table on one column)."""

    def __init__(self, d):
        self.d = d

    def __call__(self, F):
        """F: dict name -> array, or an (n, k) array in `features` order."""
        d = self.d
        cols = d["features"]
        X = F if isinstance(F, np.ndarray) else np.stack([np.asarray(F[c], float) for c in cols], 1)
        if d["kind"] == "identity":
            return _sigmoid(X[:, 0]) if d.get("logit") else X[:, 0]
        if d["kind"] == "logistic":
            Z = (X - np.array(d["mean"])) / np.array(d["std"])
            return _sigmoid(Z @ np.array(d["w"]) + d["b"])
        if d["kind"] == "isotonic":
            return np.interp(X[:, 0], d["x"], d["y"])
        raise ValueError(d["kind"])


def load_calib(path=CALIB):
    return json.loads(Path(path).read_text())


_cache = {}


def _cal(which, path=CALIB):
    key = (which, str(path))
    if key not in _cache:
        d = load_calib(path)
        _cache[key] = (Cal(d[which]["model"]), d[which]["unsure_below"], d[which]["model"]["features"])
    return _cache[key]


def _matrix(feats, cols):
    return np.array([[f["f"][c] for c in cols] for f in feats], float).reshape(len(feats), len(cols))


def head_conf(feats, path=CALIB):
    """Calibrated P(the head is right: its pentagrama and place are those of a truth head) for the dicts of ``head_features``."""
    cal, _, cols = _cal("head", path)
    return cal(_matrix(feats, cols)) if feats else np.zeros(0)


def head_sure(conf, path=CALIB, strict=False):
    """`sure` flag: conf >= `unsure_below` (dev: sure heads' precision >= 0.998 on dev out-of-fold), or the stricter `unsure_below_strict` (see ``TARGET_HEAD_STRICT``)."""
    t = load_calib(path)["head"]["unsure_below_strict"] if strict else _cal("head", path)[1]
    return np.asarray(conf) >= t


def tip_conf(feats, path=CALIB):
    """Calibrated P(the tip's left and right beam counts, and the gancho count, are right) for the dicts of ``tip_features``."""
    cal, _, cols = _cal("tip", path)
    return cal(_matrix(feats, cols)) if feats else np.zeros(0)


def tip_sure(conf, path=CALIB):
    return np.asarray(conf) >= _cal("tip", path)[1]


def grupo_conf(confs, n_stems=None, path=CALIB):
    """The grupo's counts are all right when every tip's are: the product (or minimum, `calib.json` -> grupo.combine) of the tips' calibrated probabilities. If the
    grupo has more stems than tips (`n_stems`), or no tip, the counts of some stem are unknown: 0.0 (unsure)."""
    c = np.asarray(list(confs), float)
    if len(c) == 0 or (n_stems is not None and n_stems > len(c)):
        return 0.0
    return float(np.prod(c) if load_calib(path)["grupo"]["combine"] == "product" else c.min())


def grupo_sure(g, path=CALIB):
    return g >= load_calib(path)["grupo"]["unsure_below"]


def crop_sure(head_sures, tip_sures):
    return bool(all(head_sures) and all(tip_sures))


# ------------------------------------------------------------------ extract (dev and val: maps, features, labels)

def _imports():
    global cv2, torch
    import cv2 as _cv2
    import torch as _torch

    cv2, torch = _cv2, _torch


def _maps_of(cid, img, net):
    """Raw maps of the crop (fp32 CPU), cached as float16 in OUT/maps."""
    from lab.train.dense.dets import infer
    from lab.train.heads import data as hd

    f = OUT / "maps" / f"{cid}.npz"
    keys = ("heads", "hoff", "tip", "tip_off", "left", "right", "flag")
    if f.is_file():
        z = np.load(f)
        m = {k: z[k].astype(np.float32) for k in keys}
        m["shape"] = z["shape"]
        return m
    m = infer(net, hd.to12(img), "cpu")
    out = {k: np.asarray(m[k], np.float32) for k in keys}
    out["shape"] = np.array(m["shape"])
    f.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(f, **{k: (v.astype(np.float16) if k != "shape" else v) for k, v in out.items()})
    return out


def _crop_rows():
    from lab.train.audit.heads_audit import SAMPLES

    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    rows = {}
    for l in open(SAMPLES / "crops.jsonl"):
        r = json.loads(l)
        rows[r["id"]] = r
    return sp, rows


EXPECT_FLAG = {8: 1, 16: 2, 32: 3, 64: 4}


def extract_crop(cid, r, net, split):
    """One crop -> dict with head rows (features, label right / wrong), missing-head info, candidate rows, tip rows, grupo rows. None if skipped."""
    from aitu_ocr.annotation import parse  # noqa: F401
    from lab.ocrs import layer1_staff as L1
    from lab.train.align.align import align, truth_heads
    from lab.train.audit.heads_audit import CROPS, SAMPLES, heads_of, match_d2
    from lab.train.dense.eval import units_of_truth
    from lab.train.heads.eval import layout

    text = (SAMPLES / "ann" / f"{cid}.ann").read_text()
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
    truth, names, _ = heads_of(text)
    own, foreign, xr = layout(r, img.shape, len(names))
    if len(own) != len(names):
        return None
    maps = _maps_of(cid, img, net)
    geo = L1.build(img, own, foreign, xr, refit=True, slope=True, ledger=True, foreign_ink=True, extend=True)
    allh = head_features(maps, geo, CAND_LO)  # >= 0.1; the reported heads are those >= HEAD_THR (features identical to head_features(.., HEAD_THR))
    rep = [h for h in allh if h["score"] >= HEAD_THR]
    cand = [h for h in allh if h["score"] < HEAD_THR]
    dets = [{"staff": h["staff"], "name": names[h["staff"]], "place": h["place"], "small": h["small"], "kind": h["kind"], "score": h["score"], "x": h["x"], "y": h["y"]} for h in rep]
    pairs, missing, extra, col_x = match_d2(truth, dets)
    matched = {j for _, j in pairs}
    crop = {"crop": cid, "split": split, "n_truth": len(truth), "n_missing": len(missing), "n_extra": len(extra), "heads": [], "cands": [], "tips": [], "grupos": []}
    for j, h in enumerate(rep):
        crop["heads"].append({"crop": cid, "split": split, "x": h["x"], "y": h["y"], "staff": h["staff"], "place": h["place"], "score": h["score"], "right": int(j in matched), "f": h["f"]})
    # candidates: a low-score peak that sits on a missing truth head (same pentagrama and place, within 1 sp of the truth column's x)
    used = set()
    cx = {c: v for c, v in col_x.items() if c != "_known"}
    for h in sorted(cand, key=lambda q: -q["score"]):
        hit = None
        for i in missing:
            t = truth[i]
            x = cx.get(t["col"])
            if i in used or x is None or t["staff"] != h["staff"] or t["place"] != h["place"] or abs(h["x"] - x) > SP:
                continue
            hit = i
            break
        if hit is not None:
            used.add(hit)
        crop["cands"].append({"crop": cid, "split": split, "score": h["score"], "right": int(hit is not None), "f": h["f"], "staff": h["staff"], "place": h["place"], "x": h["x"], "y": h["y"]})
    crop["missing_with_cand"] = len(used)
    # ---- tips and grupos (the units of the truth, aligned through the heads as in dense/eval.real_eval)
    ttruth, _ = truth_heads(text)
    units = units_of_truth(text)
    nh = [(h["staff"], h["place"], h["small"], h["kind"], h["score"], h["x"], h["y"]) for h in rep]
    status, why, pr2, _, _ = align(ttruth, nh)
    crop["accepted"] = int(status == "ok" and len(units) == len(ttruth))
    tips = tip_features(maps, TIP_THR)
    if len(units) != len(ttruth):
        crop["tips"] = []
        crop["tip_units"] = None
        return crop
    pos = defaultdict(list)
    for i, j in pr2:
        pos[id(units[i])].append((nh[j][5], nh[j][6]))
    uu = {id(u): u for u in units}
    stem_units = {k: u for k, u in uu.items() if u.figure >= 2}
    cand_m = []
    for k, u in stem_units.items():
        if not pos[k]:
            continue
        xs, ys = [p[0] for p in pos[k]], [p[1] for p in pos[k]]
        for j, a in enumerate(tips):
            dx = min(abs(a["x"] - min(xs)), abs(a["x"] - max(xs)))
            side = {"up": a["y"] < min(ys) - 0.75 * SP, "dn": a["y"] > max(ys) + 0.75 * SP}.get(u.stem, True)  # the tip is at the stem's free end (the truth gives up / dn)
            if dx <= 22 and abs(a["y"] - np.mean(ys)) <= 9 * SP and side:
                cand_m.append((dx, k, j))
    got, used_t = {}, set()
    for dx, k, j in sorted(cand_m):
        if k in got or j in used_t:
            continue
        got[k] = j
        used_t.add(j)
    j2k = {j: k for k, j in got.items()}
    for j, a in enumerate(tips):
        row = {"crop": cid, "split": split, "accepted": crop["accepted"], "x": a["x"], "y": a["y"], "score": a["score"], "f": a["f"], "left": a["left"], "right": a["right"], "flag": a["flag"],
               "matched": int(j in j2k), "grupo": None, "counts_ok": None, "flag_ok": None, "lr_ok": None}
        if j in j2k:
            u = uu[j2k[j]]
            row["tfig"], row["tcounts"] = int(u.figure), (tuple(u.counts) if u.counts else None)
            if u.grupo is not None and u.counts:
                row["grupo"] = int(u.grupo) if isinstance(u.grupo, (int, np.integer)) else str(u.grupo)
                row["lr_ok"] = int((a["left"], a["right"]) == tuple(u.counts))
                row["flag_ok"] = int(a["flag"] == 0)
            else:
                row["lr_ok"] = int(a["left"] == 0 and a["right"] == 0)
                row["flag_ok"] = int(a["flag"] == EXPECT_FLAG.get(u.figure, 0))
            row["counts_ok"] = int(row["lr_ok"] and row["flag_ok"])
        crop["tips"].append(row)
    # grupos of the truth: every unit with a stem that belongs to it must have a tip with right counts
    gs = defaultdict(list)
    for k, u in stem_units.items():
        if u.grupo is not None:
            gs[u.grupo].append(k)
    for g, ks in gs.items():
        tj = [got[k] for k in ks if k in got]
        crop["grupos"].append({"crop": cid, "split": split, "accepted": crop["accepted"], "units": len(ks), "with_tip": len(tj), "tips": tj,
                               "all_lr_ok": int(len(tj) == len(ks) and all(crop["tips"][j]["lr_ok"] for j in tj)), "seen_ok": int(all(crop["tips"][j]["lr_ok"] for j in tj))})
    crop["n_stem_units"] = len(stem_units)
    crop["n_tips"] = len(tips)
    crop["units_no_tip"] = sum(1 for k in stem_units if k not in got and pos[k])
    return crop


def stage_extract(a):
    _imports()
    torch.set_num_threads(3)
    from lab.train.dense.dets import load_net

    OUT.mkdir(parents=True, exist_ok=True)
    net = load_net(str(D3L), "cpu")
    sp, rows = _crop_rows()
    from lab.train.audit.heads_audit import SAMPLES

    res, skipped = [], []
    for split in a.splits.split(","):
        ids = [c for c in sorted(sp) if sp[c] == split and c in rows and (SAMPLES / "ann" / f"{c}.ann").is_file()]
        for k, cid in enumerate(ids):
            c = extract_crop(cid, rows[cid], net, split)
            if c is None:
                skipped.append(cid)
            else:
                res.append(c)
            if k % 40 == 0:
                print(split, k, len(ids), flush=True)
    pickle.dump({"crops": res, "skipped": skipped}, open(OUT / f"table-{a.splits.replace(',', '+')}.pkl", "wb"))
    print("crops", len(res), "skipped", skipped)


# ------------------------------------------------------------------ fit (dev only) and report (val once)

TARGET_HEAD = 0.998  # precision of the heads marked `sure`, on dev
TARGET_HEAD_STRICT = 0.999  # the strict head threshold: the sure heads' mean calibrated probability (dev out-of-fold) >= this; added because val has twice dev's error rate
TARGET_TIP = 0.995  # precision of the tips marked `sure` (counts of beams / gancho; 0.998 would leave ~2 % of the tips sure)
TARGET_GRUPO = 0.98  # precision of the grupos marked `sure` (a missing tip of a grupo counts as an error)
FOLDS, REPS = 5, 10


def load_table(split):
    d = pickle.load(open(OUT / f"table-{split}.pkl", "rb"))
    return d["crops"]


def ece_bins(p, y, n=10, mode="count"):
    """Reliability: n bins (equal count, or equal width on [0, 1]) -> rows (lo, hi, n, mean conf, accuracy) and the ECE (weighted mean |conf - acc|)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    if len(p) == 0:
        return [], float("nan")
    if mode == "count":
        order = np.argsort(p, kind="stable")
        idx = np.array_split(order, n)
    else:
        b = np.minimum((p * n).astype(int), n - 1)
        idx = [np.nonzero(b == k)[0] for k in range(n)]
    rows, e = [], 0.0
    for ix in idx:
        if len(ix) == 0:
            continue
        rows.append((float(p[ix].min()), float(p[ix].max()), int(len(ix)), float(p[ix].mean()), float(y[ix].mean())))
        e += len(ix) / len(p) * abs(p[ix].mean() - y[ix].mean())
    return rows, float(e)


def logloss(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def auc_wrong(p, y):
    """P(a wrong item has a lower confidence than a right one)."""
    from sklearn.metrics import roc_auc_score

    return float(roc_auc_score(np.asarray(y), np.asarray(p))) if 0 < np.sum(y) < len(y) else float("nan")


def threshold_for(p, y, target):
    """The lowest threshold t such that the items with p >= t ('sure') have precision >= target (largest sure set); -> (t, sure share, precision) or (None, 0, nan)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    order = np.argsort(-p, kind="stable")
    ps, ys = p[order], y[order]
    cum = np.cumsum(ys) / np.arange(1, len(ys) + 1)
    ok = np.nonzero(cum >= target)[0]
    # a threshold falls between distinct values: only the last position of a run of equal p counts
    last = np.append(ps[1:] != ps[:-1], True)
    ok = [i for i in ok if last[i]]
    if not ok:
        return None, 0.0, float("nan")
    i = ok[-1]
    t = float(ps[i])
    return t, float((i + 1) / len(p)), float(cum[i])


def expected_threshold(p, target):
    """The lowest threshold t whose sure set (p >= t) has a MEAN calibrated probability >= target: a rule from the model, not from the few wrong rows of dev."""
    o = np.sort(np.asarray(p, float))[::-1]
    cm = np.cumsum(o) / np.arange(1, len(o) + 1)
    ok = np.nonzero(cm >= target)[0]
    return float(o[ok[-1]]) if len(ok) else None


def fit_model(spec, X, y):
    """spec: dict(kind, features, C) -> the JSON dict of a calibrator fitted on (X columns in spec['features'] order, y)."""
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import LogisticRegression

    d = {"kind": spec["kind"], "features": list(spec["features"])}
    if spec["kind"] == "identity":
        d["logit"] = bool(spec.get("logit"))
    elif spec["kind"] == "logistic":
        mu, sd = X.mean(0), X.std(0)
        sd = np.where(sd < 1e-9, 1.0, sd)
        lr = LogisticRegression(C=spec.get("C", 1.0), max_iter=2000).fit((X - mu) / sd, y)
        d.update(mean=mu.tolist(), std=sd.tolist(), w=lr.coef_[0].tolist(), b=float(lr.intercept_[0]), C=spec.get("C", 1.0))
    elif spec["kind"] == "isotonic":
        iso = IsotonicRegression(increasing=True, out_of_bounds="clip").fit(X[:, 0], y)
        d.update(x=[float(v) for v in iso.X_thresholds_], y=[float(v) for v in iso.y_thresholds_])
    return d


def cv_oof(spec, X, y, groups, seed=0):
    """Out-of-fold predictions, FOLDS-fold, grouped by crop, averaged over REPS random group assignments; also the per-rep predictions for the metrics."""
    ug = np.unique(groups)
    rng = np.random.RandomState(seed)
    reps = []
    for _ in range(REPS):
        perm = rng.permutation(len(ug))
        fold_of = {g: k % FOLDS for k, g in zip(range(len(ug)), ug[perm])}
        f = np.array([fold_of[g] for g in groups])
        p = np.zeros(len(y))
        for k in range(FOLDS):
            tr, te = f != k, f == k
            if spec["kind"] != "identity" and (y[tr].min() == y[tr].max()):
                p[te] = float(y[tr].mean())
                continue
            p[te] = Cal(fit_model(spec, X[tr], y[tr]))(X[te])
        reps.append(p)
    return np.mean(reps, 0), reps


def compare(specs, Xall, cols, y, groups, target):
    """Cross-validated table of the candidate calibrators."""
    out = []
    for name, spec in specs.items():
        ix = [cols.index(c) for c in spec["features"]]
        X = Xall[:, ix]
        pm, reps = cv_oof(spec, X, y, groups)
        eces = [ece_bins(p, y, 10, "count")[1] for p in reps]
        eces_w = [ece_bins(p, y, 10, "width")[1] for p in reps]
        t, share, prec = threshold_for(pm, y, target)
        out.append({"name": name, "spec": spec, "logloss": float(np.mean([logloss(p, y) for p in reps])), "ece_count": float(np.mean(eces)), "ece_width": float(np.mean(eces_w)),
                    "auc": auc_wrong(pm, y), "threshold": t, "sure_share": share, "sure_precision": prec, "oof": pm})
    return out


def _arr(rows, key):
    return np.array([r[key] for r in rows])


def _mat(rows, cols):
    return np.array([[r["f"][c] for c in cols] for r in rows], float)


HEAD_SPECS = {
    "raw score": dict(kind="identity", features=["logit_score"], logit=True),
    "platt(score)": dict(kind="logistic", features=["logit_score"], C=1e4),
    "isotonic(score)": dict(kind="isotonic", features=["logit_score"]),
    "platt(score,frac,ledger)": dict(kind="logistic", features=["logit_score", "frac", "ledger", "frac_ledger"], C=1.0),
    "logistic(score,frac,ledger,nmiss)": dict(kind="logistic", features=["logit_score", "frac", "ledger", "frac_ledger", "n_missing_ledger"], C=1.0),
    "logistic(all)": dict(kind="logistic", features=["logit_score", "margin", "frac", "ledger", "frac_ledger", "n_missing_ledger", "small", "kind_hollow", "dist_ratio", "nb_same", "nb_adj"], C=0.3),
    "logistic(all, C=0.05)": dict(kind="logistic", features=["logit_score", "margin", "frac", "ledger", "frac_ledger", "n_missing_ledger", "small", "kind_hollow", "dist_ratio", "nb_same", "nb_adj"], C=0.05),
    "logistic(place feats)": dict(kind="logistic", features=["logit_score", "frac", "frac_ledger", "n_missing_ledger", "nb_same", "kind_hollow"], C=0.3),
}
TIP_SPECS = {
    "raw (p_l p_r p_f)": dict(kind="identity", features=["prod_p"]),
    "platt(logit prod)": dict(kind="logistic", features=["logit_prod"], C=1e4),
    "isotonic(prod)": dict(kind="isotonic", features=["prod_p"]),
    "isotonic(min p)": dict(kind="isotonic", features=["min_p"]),
    "logistic(logit pl, pr, pf)": dict(kind="logistic", features=["logit_pl", "logit_pr", "logit_pf"], C=1.0),
    "logistic(+tip, nz)": dict(kind="logistic", features=["logit_pl", "logit_pr", "logit_pf", "logit_tip", "nz_left", "nz_right"], C=1.0),
    "logistic(logit prod, tip, nz)": dict(kind="logistic", features=["logit_prod", "logit_tip", "nz_left", "nz_right"], C=1.0),
    "logistic(prod, tip, beams, mism)": dict(kind="logistic", features=["logit_prod", "logit_tip", "nz_left", "nz_right", "beams3", "mism_prev", "mism_next", "no_prev", "no_next"], C=0.3),
    "logistic(all tip feats)": dict(kind="logistic", features=["logit_pl", "logit_pr", "logit_pf", "logit_tip", "nz_left", "nz_right", "cnt_l", "cnt_r", "beams3", "mism_prev", "mism_next", "no_prev", "no_next"], C=0.3),
}


def tip_rows(crops, accepted_only=True):
    """The tips matched to a truth unit; fitted on the crops whose heads align exactly with the truth (clean labels), as the Phase 4 measure."""
    return [t for c in crops for t in c["tips"] if t["counts_ok"] is not None and (t["accepted"] or not accepted_only)]


def stage_fit(a):
    dev = load_table("dev")
    res = {}
    # ---- heads
    H = [h for c in dev for h in c["heads"]]
    y = _arr(H, "right").astype(int)
    g = np.array([h["crop"] for h in H])
    cols = list(HEAD_FEATURES)
    X = _mat(H, cols)
    cmp = compare(HEAD_SPECS, X, cols, y, g, TARGET_HEAD)
    res["head_compare"] = [{k: v for k, v in r.items() if k not in ("oof", "spec")} | {"features": r["spec"]["features"]} for r in cmp]
    # choice: the smallest unsure share at precision >= target, ties (within 1 head per 1000) by log loss
    best = min(cmp, key=lambda r: (1 - r["sure_share"] if r["threshold"] is not None else 2.0, r["logloss"]))
    # the choice is checked against the log loss too: a model that is much worse calibrated than the best one is not taken
    ll_best = min(r["logloss"] for r in cmp)
    ok = [r for r in cmp if r["logloss"] <= ll_best * 1.10 and r["threshold"] is not None]
    best = min(ok, key=lambda r: (round(1 - r["sure_share"], 3), r["logloss"])) if ok else best
    spec = best["spec"]
    model = fit_model(spec, X[:, [cols.index(c) for c in spec["features"]]], y)
    t, share, prec = threshold_for(best["oof"], y, TARGET_HEAD)
    rt, _, _ = threshold_for(_arr(H, "score"), y, TARGET_HEAD)
    res["head_raw_threshold"] = rt
    res["head"] = {"model": model, "name": best["name"], "unsure_below": t, "unsure_below_strict": expected_threshold(best["oof"], TARGET_HEAD_STRICT), "target_strict_expected_precision": TARGET_HEAD_STRICT, "target_precision": TARGET_HEAD, "dev_cv": {"sure_share": share, "sure_precision": prec}}
    # ---- low-score candidates (isotonic on the score of the candidates that sit on a missing truth head)
    Cd = [h for c in dev for h in c["cands"]]
    cs, cy = np.array([h["score"] for h in Cd]), np.array([h["right"] for h in Cd])
    iso = fit_model(dict(kind="isotonic", features=["score"]), cs[:, None], cy)
    res["cand"] = {"model": iso, "n": len(Cd), "right": int(cy.sum())}
    # ---- tips
    T = tip_rows(dev)
    ty = _arr(T, "counts_ok").astype(int)
    tg = np.array([t["crop"] for t in T])
    tcols = list(TIP_FEATURES)
    TX = _mat(T, tcols)
    tcmp = compare(TIP_SPECS, TX, tcols, ty, tg, TARGET_TIP)
    res["tip_compare"] = [{k: v for k, v in r.items() if k not in ("oof", "spec")} | {"features": r["spec"]["features"]} for r in tcmp]
    ll_best = min(r["logloss"] for r in tcmp)
    ok = [r for r in tcmp if r["logloss"] <= ll_best * 1.02 and r["threshold"] is not None] or tcmp
    tb = min(ok, key=lambda r: (round(1 - r["sure_share"], 3), r["logloss"]))
    tspec = tb["spec"]
    tmodel = fit_model(tspec, TX[:, [tcols.index(c) for c in tspec["features"]]], ty)
    tt, tshare, tprec = threshold_for(tb["oof"], ty, TARGET_TIP)
    res["tip"] = {"model": tmodel, "name": tb["name"], "unsure_below": tt, "target_precision": TARGET_TIP, "dev_cv": {"sure_share": tshare, "sure_precision": tprec}}
    # ---- grupos: the product (or minimum) of the OOF tip confs of the grupo's tips
    oof_tip = {id(t): p for t, p in zip(T, tb["oof"])}
    G, gprod, gmin = [], [], []
    for c in dev:
        for gr in c["grupos"]:
            ps = [oof_tip[id(c["tips"][j])] for j in gr["tips"] if id(c["tips"][j]) in oof_tip]
            if not ps:
                continue
            G.append(gr)
            full = gr["with_tip"] == gr["units"]  # a stem of the grupo without a tip: the counts are unknown, the grupo is unsure (conf 0)
            gprod.append(float(np.prod(ps)) if full else 0.0)
            gmin.append(float(np.min(ps)) if full else 0.0)
    gy = _arr(G, "all_lr_ok").astype(int)
    gy_seen = _arr(G, "seen_ok").astype(int)
    gres = {}
    for name, v in (("product", np.array(gprod)), ("minimum", np.array(gmin))):
        t_, sh_, pr_ = threshold_for(v, gy, TARGET_GRUPO)
        gres[name] = {"logloss": logloss(v, gy), "ece_count": ece_bins(v, gy, 10, "count")[1], "auc": auc_wrong(v, gy), "threshold": t_, "sure_share": sh_, "sure_precision": pr_,
                      "logloss_seen": logloss(v, gy_seen)}
    res["grupo_compare"] = gres
    gb = min(gres, key=lambda k: gres[k]["logloss"])
    gv = np.array(gprod if gb == "product" else gmin)
    gt, gsh, gpr = threshold_for(gv, gy, TARGET_GRUPO)
    res["grupo"] = {"combine": gb, "unsure_below": gt, "target_precision": TARGET_GRUPO, "dev_cv": {"sure_share": gsh, "sure_precision": gpr}, "n": len(G), "right": int(gy.sum())}
    res["dev_counts"] = {"heads": len(H), "wrong_heads": int(len(H) - y.sum()), "tips": len(T), "tips_wrong": int(len(T) - ty.sum()), "grupos": len(G), "grupos_wrong": int(len(G) - gy.sum())}
    calib = {"note": "fitted on DEV only (layer1_conf.py fit); head: P(right pentagrama and place), tip: P(left, right and gancho counts right), cand: P(a low-score peak is a missing head)",
             "head": res["head"], "tip": res["tip"], "grupo": res["grupo"], "cand": res["cand"], "head_raw_threshold": res["head_raw_threshold"], "head_thr": HEAD_THR, "tip_thr": TIP_THR}
    CALIB.parent.mkdir(parents=True, exist_ok=True)
    CALIB.write_text(json.dumps(calib, indent=1))
    OUT.mkdir(parents=True, exist_ok=True)
    pickle.dump({"head_oof": best["oof"], "tip_oof": tb["oof"], "grupo_oof": gv, "H_idx": len(H)}, open(OUT / "oof-dev.pkl", "wb"))
    (OUT / "fit.json").write_text(json.dumps(res, indent=1, default=float))
    for k in ("head_compare", "tip_compare"):
        print(k)
        for r in res[k]:
            print("  %-34s ll %.4f eceC %.4f eceW %.4f auc %.3f thr %s sure %.3f prec %.4f" % (r["name"], r["logloss"], r["ece_count"], r["ece_width"], r["auc"], r["threshold"], r["sure_share"], r["sure_precision"]))
    print("chosen head:", res["head"]["name"], res["head"]["unsure_below"], res["head"]["dev_cv"])
    print("chosen tip:", res["tip"]["name"], res["tip"]["unsure_below"], res["tip"]["dev_cv"])
    print("grupo:", json.dumps(res["grupo_compare"], default=float), res["grupo"])
    print(res["dev_counts"])


def _fmt_rel(rows):
    return "\n".join(["| conf range | n | mean conf | accuracy |", "|---|---|---|---|"] + ["| %.4f - %.4f | %d | %.4f | %.4f |" % (lo, hi, n, mc, acc) for lo, hi, n, mc, acc in rows])


def _sure_stats(conf, y, t):
    conf, y = np.asarray(conf, float), np.asarray(y, int)
    sure = conf >= t
    wrong = y == 0
    return {"n": int(len(y)), "wrong": int(wrong.sum()), "unsure_share": float(1 - sure.mean()) if len(y) else float("nan"),
            "sure_precision": float(y[sure].mean()) if sure.any() else float("nan"), "sure_wrong": int(wrong[sure].sum()),
            "wrong_caught_share": float((wrong & ~sure).sum() / max(wrong.sum(), 1)), "unsure_right_share": float(y[~sure].mean()) if (~sure).any() else float("nan")}


def evaluate(split, oof=None, path=CALIB):
    """Everything measured on one split with the fitted `calib.json`. `oof`: out-of-fold predictions of the dev fit (heads, accepted-crop tips) replace the fitted model's, so dev is not in-sample."""
    cal = load_calib(path)
    crops = load_table(split)
    th, tt, tg = cal["head"]["unsure_below"], cal["tip"]["unsure_below"], cal["grupo"]["unsure_below"]
    H = [h for c in crops for h in c["heads"]]
    hy = _arr(H, "right").astype(int)
    hcal = head_conf(H, path) if not oof else np.asarray(oof["head_oof"])
    hraw = _arr(H, "score")
    m = {"split": split, "crops": len(crops)}
    # ---- heads
    rows_c, ece_c = ece_bins(hcal, hy, 10, "count")
    rows_r, ece_r = ece_bins(hraw, hy, 10, "count")
    _, ece_cw = ece_bins(hcal, hy, 10, "width")
    _, ece_rw = ece_bins(hraw, hy, 10, "width")
    ts = cal["head"].get("unsure_below_strict")
    m["heads"] = {"n": len(H), "wrong": int((1 - hy).sum()), "strict_threshold": ts, "calibrated_at_strict_threshold": _sure_stats(hcal, hy, ts) if ts else None, "ece_count_bins": {"raw_score": ece_r, "calibrated": ece_c}, "ece_width_bins": {"raw_score": ece_rw, "calibrated": ece_cw},
                  "logloss": {"raw_score": logloss(hraw, hy), "calibrated": logloss(hcal, hy)}, "auc_wrong_lower": {"raw_score": auc_wrong(hraw, hy), "calibrated": auc_wrong(hcal, hy)},
                  "threshold": th, "calibrated_at_threshold": _sure_stats(hcal, hy, th), "reliability_calibrated": rows_c, "reliability_raw": rows_r}
    # the raw score with a threshold that gives the same precision on dev (set in fit.json as `raw_threshold_dev`) for comparison
    rt = cal.get("head_raw_threshold")
    if rt is not None:
        m["heads"]["raw_score_at_dev_threshold"] = _sure_stats(hraw, hy, rt) | {"threshold": rt}
    # ---- missing heads and the low-score candidates
    miss = sum(c["n_missing"] for c in crops)
    C = [h for c in crops for h in c["cands"]]
    cy = np.array([h["right"] for h in C], int)
    cs = np.array([h["score"] for h in C], float)
    bands = [(0.1, 0.2), (0.2, 0.3), (0.3, 0.4)]
    m["missing"] = {"missing_truth_heads": miss, "with_candidate_0.1_0.4": int(sum(c["missing_with_cand"] for c in crops)), "candidates": int(len(C)), "candidates_right": int(cy.sum()),
                    "candidate_precision": float(cy.mean()) if len(C) else float("nan"),
                    "by_score": {"%.1f-%.1f" % b: {"n": int(((cs >= b[0]) & (cs < b[1])).sum()), "right": int(cy[(cs >= b[0]) & (cs < b[1])].sum())} for b in bands}}
    # ---- tips (the ones matched to a truth unit; label: left, right and gancho counts right)
    for c in crops:
        for t in c["tips"]:
            t["_conf"] = None
    allT = [t for c in crops for t in c["tips"]]
    fitted = tip_conf(allT, path) if allT else np.zeros(0)
    for t, p in zip(allT, fitted):
        t["_conf"] = float(p)
    if oof:
        for t, p in zip(tip_rows(crops), np.asarray(oof["tip_oof"])):
            t["_conf"] = float(p)
    m["tips"] = {"threshold": tt}
    for name, acc_only in (("accepted_crops", True), ("all_matched", False)):
        T = tip_rows(crops, acc_only)
        ty = _arr(T, "counts_ok").astype(int)
        tc = np.array([t["_conf"] for t in T])
        raw = np.array([t["f"]["prod_p"] for t in T])
        rc, ec = ece_bins(tc, ty, 10, "count")
        rr, er = ece_bins(raw, ty, 10, "count")
        m["tips"][name] = {"n": len(T), "wrong": int((1 - ty).sum()), "ece_count_bins": {"raw_p_l_p_r_p_f": er, "calibrated": ec}, "logloss": {"raw_p_l_p_r_p_f": logloss(raw, ty), "calibrated": logloss(tc, ty)},
                           "auc_wrong_lower": {"raw": auc_wrong(raw, ty), "calibrated": auc_wrong(tc, ty)}, "calibrated_at_threshold": _sure_stats(tc, ty, tt), "reliability_calibrated": rc, "reliability_raw": rr}
    m["tips"]["unmatched_tips_in_accepted_crops"] = int(sum(1 for c in crops if c["accepted"] for t in c["tips"] if not t["matched"]))
    m["tips"]["tips_in_accepted_crops"] = int(sum(len(c["tips"]) for c in crops if c["accepted"]))
    # ---- grupos (truth grupos; confidence = product / minimum of the calibrated tips' confidences)
    comb = cal["grupo"]["combine"]
    gr = []
    for c in crops:
        for g in c["grupos"]:
            if not g["with_tip"]:
                continue
            ps = [c["tips"][j]["_conf"] for j in g["tips"]]
            full = g["with_tip"] == g["units"]
            gr.append({"crop": c["crop"], "accepted": g["accepted"], "conf": (float(np.prod(ps) if comb == "product" else np.min(ps)) if full else 0.0), "all_ok": g["all_lr_ok"], "seen_ok": g["seen_ok"], "complete": int(g["with_tip"] == g["units"])})
    m["grupos"] = {"threshold": tg, "combine": comb}
    for name, sel in (("accepted_crops", lambda g: g["accepted"]), ("all", lambda g: True)):
        gg = [g for g in gr if sel(g)]
        if not gg:
            continue
        gy = np.array([g["all_ok"] for g in gg])
        gc = np.array([g["conf"] for g in gg])
        comp = np.array([g["complete"] for g in gg]).astype(bool)
        m["grupos"][name] = {"n": len(gg), "wrong": int((1 - gy).sum()), "complete_with_all_tips": int(comp.sum()), "ece_count_bins": ece_bins(gc, gy, 10, "count")[1],
                             "logloss": logloss(gc, gy), "auc_wrong_lower": auc_wrong(gc, gy), "honest_(missing tip = wrong)": _sure_stats(gc, gy, tg),
                             "only_grupos_with_every_tip": _sure_stats(gc[comp], gy[comp], tg), "reliability": ece_bins(gc, gy, 10, "count")[0]}
    # ---- crops (3.1.5 routing): sure = every head sure and every grupo sure (the task's rule); `strict` also needs every free tip (no grupo) sure and no stem without a tip
    sure_rows = []
    k = 0
    for c in crops:
        n = len(c["heads"])
        hc = hcal[k:k + n]
        k += n
        mt = [t for t in c["tips"] if t["matched"]]
        gs = [g for g in gr if g["crop"] == c["crop"]]
        has_tips = "units_no_tip" in c
        row = {"crop": c["crop"], "accepted": c["accepted"], "has_tips": has_tips, "n_heads": n, "n_missing": c["n_missing"], "n_extra": c["n_extra"],
               "heads_sure": bool((hc >= th).all()), "heads_sure_strict": bool((hc >= (ts or th)).all()), "grupos_sure": all(g["conf"] >= tg for g in gs) and all(g["complete"] for g in gs),
               "free_sure": all(t["_conf"] >= tt for t in mt if t["grupo"] is None) and c.get("units_no_tip", 0) == 0,
               "head_err": c["n_missing"] + c["n_extra"] > 0, "grupo_err": any(not g["all_ok"] for g in gs),
               "free_err": any(t["counts_ok"] == 0 for t in mt if t["grupo"] is None)}
        row["count_err"] = row["grupo_err"] or row["free_err"] or c.get("units_no_tip", 0) > 0
        sure_rows.append(row)
    m["crops_detail"] = {}
    rules = (("heads_only", lambda r: r["heads_sure"]), ("heads_and_grupos", lambda r: r["heads_sure"] and r["grupos_sure"] and r["has_tips"]),
             ("strict_heads_grupos_free_tips", lambda r: r["heads_sure"] and r["grupos_sure"] and r["free_sure"] and r["has_tips"]),
             ("strictest_strict_head_threshold", lambda r: r["heads_sure_strict"] and r["grupos_sure"] and r["free_sure"] and r["has_tips"]))
    for name, sel in (("all", lambda r: True), ("accepted_crops", lambda r: r["accepted"])):
        R = [r for r in sure_rows if sel(r)]
        out = {"crops": len(R), "with_head_error": sum(r["head_err"] for r in R), "with_grupo_error": sum(r["grupo_err"] for r in R), "with_free_tip_error": sum(r["free_err"] for r in R),
               "with_count_error": sum(r["count_err"] for r in R), "with_either": sum(r["head_err"] or r["count_err"] for r in R)}
        for label, f in rules:
            S = [r for r in R if f(r)]
            out[label] = {"sure_crops": len(S), "sure_share": len(S) / max(len(R), 1), "sure_with_head_error": sum(r["head_err"] for r in S), "sure_with_grupo_error": sum(r["grupo_err"] for r in S),
                          "sure_with_count_error": sum(r["count_err"] for r in S), "sure_with_either": sum(r["head_err"] or r["count_err"] for r in S),
                          "unsure_crops_with_either": sum((r["head_err"] or r["count_err"]) for r in R if not f(r))}
        m["crops_detail"][name] = out
    return m


def write_summary(res, fit, cal):
    d, v = res.get("dev"), res.get("val")
    f = lambda x, n=4: ("%.*f" % (n, x)) if isinstance(x, (int, float)) and x == x else "-"
    pc = lambda x: ("%.1f %%" % (100 * x)) if isinstance(x, (int, float)) and x == x else "-"
    L = ["# 3.1.4.3 confidence per head, tip, grupo and crop (D3L)", "",
         "Calibrators fitted on DEV only (`lab/ocrs/layer1_conf.py fit`, cross-validated by crop: %d folds x %d repeats); `dev` columns below are out-of-fold, `val` is the fitted model applied once. "
         "Maps: D3L fp32 on CPU, place from `layer1_staff` (refit + ledger + foreign), heads kept at score 0.4, tips at 0.25. Files: `calib.json` (models/r3/D3L), `metrics.json`, `reliability-dev.md`, `reliability-val.md`, `fit.json`." % (FOLDS, REPS), "",
         "## 1. Heads (label: matched to a truth head with the same pentagrama and place; wrong = extra or place wrong)", ""]
    L += ["Model choice (cross-validated on dev, %d heads, %d wrong):" % (fit["dev_counts"]["heads"], fit["dev_counts"]["wrong_heads"]), "", "| calibrator | log loss | ECE (10 equal-count bins) | ECE (equal width) | AUC (wrong lower) | unsure share at sure precision >= %.3f |" % TARGET_HEAD, "|---|---|---|---|---|---|"]
    for r in fit["head_compare"]:
        L.append("| %s | %s | %s | %s | %s | %s |" % (r["name"], f(r["logloss"]), f(r["ece_count"]), f(r["ece_width"]), f(r["auc"], 3), pc(1 - r["sure_share"]) if r["threshold"] is not None else "n/a"))
    L += ["", "Kept: **%s** (features: %s). `frac` = distance of the float place to the nearest place; `frac_ledger` = frac x ledger; `n_missing_ledger` = ledger lines needed that the ink did not show; `nb_same` = best score of a peak of the same place within 1.5 sp." % (fit["head"]["name"], ", ".join(fit["head"]["model"]["features"])), ""]
    L += ["| | dev (out-of-fold) | val |", "|---|---|---|"]
    hd, hv = d["heads"], v["heads"]
    rows = [("heads / wrong", "%d / %d" % (hd["n"], hd["wrong"]), "%d / %d" % (hv["n"], hv["wrong"])),
            ("ECE raw score", f(hd["ece_count_bins"]["raw_score"]), f(hv["ece_count_bins"]["raw_score"])), ("ECE calibrated", f(hd["ece_count_bins"]["calibrated"]), f(hv["ece_count_bins"]["calibrated"])),
            ("log loss raw / calibrated", "%s / %s" % (f(hd["logloss"]["raw_score"]), f(hd["logloss"]["calibrated"])), "%s / %s" % (f(hv["logloss"]["raw_score"]), f(hv["logloss"]["calibrated"]))),
            ("AUC raw / calibrated", "%s / %s" % (f(hd["auc_wrong_lower"]["raw_score"], 3), f(hd["auc_wrong_lower"]["calibrated"], 3)), "%s / %s" % (f(hv["auc_wrong_lower"]["raw_score"], 3), f(hv["auc_wrong_lower"]["calibrated"], 3)))]
    for name, key, thr in (("unsure threshold (dev rule: sure precision >= 0.998)", "calibrated_at_threshold", hd["threshold"]), ("strict threshold (mean sure conf >= 0.999 on dev)", "calibrated_at_strict_threshold", hd.get("strict_threshold"))):
        a, b = hd[key], hv[key]
        if a is None:
            continue
        rows += [("%s: t" % name, f(thr, 4), f(thr, 4)), ("  share unsure", pc(a["unsure_share"]), pc(b["unsure_share"])), ("  precision of sure heads", f(a["sure_precision"]), f(b["sure_precision"])),
                 ("  wrong heads in the sure set", "%d of %d" % (a["sure_wrong"], a["wrong"]), "%d of %d" % (b["sure_wrong"], b["wrong"])), ("  share of wrong heads caught by unsure", pc(a["wrong_caught_share"]), pc(b["wrong_caught_share"]))]
    if "raw_score_at_dev_threshold" in hv:
        a, b = hd["raw_score_at_dev_threshold"], hv["raw_score_at_dev_threshold"]
        rows += [("raw score alone, threshold %.3f (same dev precision)" % a["threshold"], "unsure %s, sure precision %s, caught %s" % (pc(a["unsure_share"]), f(a["sure_precision"]), pc(a["wrong_caught_share"])),
                  "unsure %s, sure precision %s, caught %s" % (pc(b["unsure_share"]), f(b["sure_precision"]), pc(b["wrong_caught_share"])))]
    L += ["| %s | %s | %s |" % r for r in rows]
    L += ["", "10-bin reliability (equal-count bins): `reliability-dev.md`, `reliability-val.md`.", "",
          "### Missing heads (cannot be flagged per head): low-score candidates (score 0.1-0.4, same pentagrama and place, within 1 sp of the missing truth head)", "", "| | dev | val |", "|---|---|---|"]
    md, mv = d["missing"], v["missing"]
    L += ["| missing truth heads (at score 0.4) | %d | %d |" % (md["missing_truth_heads"], mv["missing_truth_heads"]), "| of them with a candidate | %d | %d |" % (md["with_candidate_0.1_0.4"], mv["with_candidate_0.1_0.4"]),
          "| candidates (all weak peaks 0.1-0.4 that pass the filters) | %d | %d |" % (md["candidates"], mv["candidates"]), "| candidates that are a missing head (precision) | %d (%s) | %d (%s) |" % (md["candidates_right"], pc(md["candidate_precision"]), mv["candidates_right"], pc(mv["candidate_precision"]))]
    for b in md["by_score"]:
        L.append("| precision of candidates with score %s | %d of %d | %d of %d |" % (b, md["by_score"][b]["right"], md["by_score"][b]["n"], mv["by_score"][b]["right"], mv["by_score"][b]["n"]))
    L += ["", "## 2. Tips and grupos (label: the tip's left, right and gancho counts equal the truth unit's; tips matched to a truth unit through the aligned heads, stem side up/dn, as `dense/eval.real_eval` plus the side test)", ""]
    L += ["Tip model choice (dev, accepted crops only: heads aligned exactly with the truth, %d tips, %d wrong):" % (fit["dev_counts"]["tips"], fit["dev_counts"]["tips_wrong"]), "", "| calibrator | log loss | ECE (count bins) | AUC | unsure share at sure precision >= %.3f |" % TARGET_TIP, "|---|---|---|---|---|"]
    for r in fit["tip_compare"]:
        L.append("| %s | %s | %s | %s | %s |" % (r["name"], f(r["logloss"]), f(r["ece_count"]), f(r["auc"], 3), pc(1 - r["sure_share"]) if r["threshold"] is not None else "n/a"))
    L += ["", "Kept: **%s**. Grupo = %s of the calibrated confidences of its tips; a grupo with a stem that has no tip is 0 (unsure)." % (fit["tip"]["name"], cal["grupo"]["combine"]), "", "| | dev (out-of-fold) | val |", "|---|---|---|"]
    for name, nm in (("accepted_crops", "tips, accepted crops"), ("all_matched", "tips, all matched (incl. crops whose heads do not align)")):
        a, b = d["tips"][name], v["tips"][name]
        L += ["| %s: n / wrong | %d / %d | %d / %d |" % (nm, a["n"], a["wrong"], b["n"], b["wrong"]), "|   ECE raw p_l p_r p_f / calibrated | %s / %s | %s / %s |" % (f(a["ece_count_bins"]["raw_p_l_p_r_p_f"]), f(a["ece_count_bins"]["calibrated"]), f(b["ece_count_bins"]["raw_p_l_p_r_p_f"]), f(b["ece_count_bins"]["calibrated"])),
              "|   threshold %.4f: unsure share / sure precision / wrong caught | %s / %s / %s | %s / %s / %s |" % (d["tips"]["threshold"], pc(a["calibrated_at_threshold"]["unsure_share"]), f(a["calibrated_at_threshold"]["sure_precision"]), pc(a["calibrated_at_threshold"]["wrong_caught_share"]),
                                                                                                                  pc(b["calibrated_at_threshold"]["unsure_share"]), f(b["calibrated_at_threshold"]["sure_precision"]), pc(b["calibrated_at_threshold"]["wrong_caught_share"]))]
    L += ["| tips in accepted crops matched to no truth unit | %d of %d | %d of %d |" % (d["tips"]["unmatched_tips_in_accepted_crops"], d["tips"]["tips_in_accepted_crops"], v["tips"]["unmatched_tips_in_accepted_crops"], v["tips"]["tips_in_accepted_crops"])]
    for name, nm in (("accepted_crops", "grupos, accepted crops"), ("all", "grupos, all crops")):
        a, b = d["grupos"][name], v["grupos"][name]
        ha, hb = a["honest_(missing tip = wrong)"], b["honest_(missing tip = wrong)"]
        L += ["| %s: n / wrong (counts wrong or a stem without a tip) | %d / %d | %d / %d |" % (nm, a["n"], a["wrong"], b["n"], b["wrong"]), "|   ECE (count bins) | %s | %s |" % (f(a["ece_count_bins"]), f(b["ece_count_bins"])),
              "|   threshold %.4f: share sure / precision of sure grupos / wrong caught | %s / %s / %s | %s / %s / %s |" % (d["grupos"]["threshold"], pc(1 - ha["unsure_share"]), f(ha["sure_precision"]), pc(ha["wrong_caught_share"]), pc(1 - hb["unsure_share"]), f(hb["sure_precision"]), pc(hb["wrong_caught_share"]))]
    L += ["", "## 3. Crops (for 3.1.5): sure = every head sure and every grupo sure (`heads_and_grupos`); `strict` adds every free (no grupo) tip sure and no stem without a tip", "",
          "Errors: head error = the heads measure (missing + extra at 0.4) is not 0; count error = a matched tip with wrong counts (grupo or free) or a stem unit with heads but no tip. `all` = all crops with a truth; `accepted` = crops whose heads align exactly (so they have no head error by construction).", ""]
    L += ["| rule | split | crops | sure crops | sure with a head error | sure with a count error | sure with either | unsure crops with either |", "|---|---|---|---|---|---|---|---|"]
    for rule in ("heads_only", "heads_and_grupos", "strict_heads_grupos_free_tips", "strictest_strict_head_threshold"):
        for sp, m in (("dev (oof)", d), ("val", v)):
            for sel in ("all", "accepted_crops"):
                c = m["crops_detail"][sel]
                if rule not in c:
                    continue
                x = c[rule]
                L.append("| %s | %s %s | %d | %d (%s) | %d | %d | %d | %d |" % (rule, sp, "" if sel == "all" else "accepted", c["crops"], x["sure_crops"], pc(x["sure_share"]), x["sure_with_head_error"], x["sure_with_count_error"], x["sure_with_either"], x["unsure_crops_with_either"]))
    L += ["", "Crops with an error (val, all): head %d, count %d, either %d of %d." % (v["crops_detail"]["all"]["with_head_error"], v["crops_detail"]["all"]["with_count_error"], v["crops_detail"]["all"]["with_either"], v["crops_detail"]["all"]["crops"])]
    (OUT / "summary.md").write_text("\n".join(L) + "\n")


def stage_report(a):
    cal = load_calib()
    OUT.mkdir(parents=True, exist_ok=True)
    oof = pickle.load(open(OUT / "oof-dev.pkl", "rb"))
    res = {}
    for split in a.splits.split(","):
        res[split] = evaluate(split, oof if split == "dev" else None)
    (OUT / "metrics.json").write_text(json.dumps({"calibration": {k: cal[k] for k in ("head", "tip", "grupo")}, **res}, indent=1, default=float))
    if "dev" in res and "val" in res:
        write_summary(res, json.loads((OUT / "fit.json").read_text()), cal)
    for split, m in res.items():
        with open(OUT / f"reliability-{split}.md", "w") as f:
            f.write(f"# Reliability, {split}" + (" (dev: out-of-fold)" if split == "dev" else "") + "\n\n## heads, calibrated\n\n" + _fmt_rel(m["heads"]["reliability_calibrated"]) + "\n\n## heads, raw score\n\n" + _fmt_rel(m["heads"]["reliability_raw"]) + "\n\n")
            for name in ("accepted_crops", "all_matched"):
                f.write(f"## tips ({name}), calibrated\n\n" + _fmt_rel(m["tips"][name]["reliability_calibrated"]) + f"\n\n## tips ({name}), raw p_l p_r p_f\n\n" + _fmt_rel(m["tips"][name]["reliability_raw"]) + "\n\n")
            if "accepted_crops" in m["grupos"]:
                f.write("## grupos (accepted crops), calibrated product\n\n" + _fmt_rel(m["grupos"]["accepted_crops"]["reliability"]) + "\n")
    print(json.dumps({s: {k: v for k, v in m.items() if k in ("heads",)} for s, m in res.items()}, indent=1, default=float)[:100])
    for split, m in res.items():
        print(split, json.dumps({k: m[k] for k in ("missing",)}, default=float))
        print(split, "heads", {k: m["heads"][k] for k in ("ece_count_bins", "ece_width_bins", "logloss", "calibrated_at_threshold")})
        print(split, "tips", {n: {k: m["tips"][n][k] for k in ("n", "wrong", "ece_count_bins", "calibrated_at_threshold")} for n in ("accepted_crops", "all_matched")})
        print(split, "grupos", json.dumps(m["grupos"], default=float)[:1500])
        print(split, "crops", json.dumps(m["crops_detail"], default=float))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["extract", "fit", "report"])
    ap.add_argument("--splits", default="dev,val")
    a = ap.parse_args()
    if a.stage == "extract":
        stage_extract(a)
    else:
        globals()["stage_" + a.stage](a)


if __name__ == "__main__":
    main()
