"""3.1.4 head audit: WHERE does a reader lose notes? Every missing and extra head of the dense net D2 and of the old reader e00c, on the
dev and val splits, one row each, with a cause by geometry (and, for the sample, by eye).

    cd aitu-backend && OMP_NUM_THREADS=4 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.train.audit.heads_audit \\
        --stage measure   # metrics.json, errors.csv (code causes), dets cache, per-crop JSON    (CPU only)
    ... --stage patches   # stratified sample (--n-patch 60; --keep-sample redraws the rows of sample.json) -> patches/*.png and patches/sheet-*.png, sample.json
    ... --stage report    # reads eye.json (row id -> {"cause": ..., "note": ...}) -> errors.csv (cause_checked_by_eye), summary.md
Default out: /mnt/ssd2/aimpromptu/ocr/runs/phase3.1/heads-audit. Only the dev and val splits of splits-3.1.csv are read (never test).
The truth is `dataset/samples/ann/<crop>.ann`; the method is the one of `heads/eval.py` (multiset of (pentagrama, place) per crop, the y filter
`in_region`, thr 0.4). Truth heads have no pixels: the x of a missing head is the x of its truth column, taken from the detections that matched
the other heads of the column (interpolated between columns when none did). e00c rows have no pixels at all: their x comes from the column
alignment to the truth (`x_approx`).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch
from scipy.optimize import linear_sum_assignment

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import placed_heads
from lab.train.dense.dets import decode, infer, load_net
from lab.train.heads import data as hd
from lab.ocrs import layer1_staff as L1
from lab.train.heads.eval import CROPS, SAMPLES, Tally, _ys, in_region, layout, net_heads

OUT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3.1/heads-audit")
D2 = Path("/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt")
E00C = {"val": Path("/mnt/ssd2/aimpromptu/ocr/runs/e00c-val-w4b/val/ann"), "dev": Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31-e00c-dev/dev/ann")}
SPLITS = ("dev", "val")
THRS = (0.2, 0.3, 0.4, 0.5)
SP = 24.0
KIND = ("filled", "hollow", "whole")
STAFF = None  # kwargs of `layer1_staff.build` when the place comes from that module (--staff); None = the segmenter's lines as they are
TIMES = []  # seconds per crop of the refit + place when STAFF is set
PRIORITY = ["crop_misread", "line_offset", "foreign_staff", "staff_not_read", "low_score", "pitch_misread", "place_off", "pentagrama_swapped", "crop_edge", "small_staff",
            "ledger", "unison_dup", "small_grace", "hollow_whole", "dense_chord", "non_head_object", "extra_column", "missing_column", "other"]


# ------------------------------------------------------------------ data

def crops_of(split):
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    rows = {}
    for l in open(SAMPLES / "crops.jsonl"):
        r = json.loads(l)
        rows[r["id"]] = r
    return [rows[c] for c in sorted(sp) if sp[c] == split and c in rows and (SAMPLES / "ann" / f"{c}.ann").is_file()]


def heads_of(text, names=None):
    """-> (heads [dict(staff idx, name, place, small, kind, col, line)], staff names, small staff names, source lines). `=` heads are left out."""
    ann = parse(text)
    ann = ann[0] if isinstance(ann, tuple) else ann
    st = [s.name for s in ann.staves]
    small = {s.name: s.small for s in ann.staves}
    names = names or st
    out = []
    for ph in placed_heads(ann):
        if ph.head.again or ph.place is None or ph.staff not in names:
            continue
        u = ph.unit
        out.append({"staff": names.index(ph.staff), "name": ph.staff, "place": ph.place, "small": bool(u.size or small.get(ph.staff)),
                    "kind": 2 if u.figure == 1 else 1 if u.figure == 2 else 0, "col": ph.column, "line": ph.line})
    return out, st, [n for n in st if small.get(n)]


def line_text(text, line):
    ls = text.splitlines()
    return ls[line - 1].strip() if line and 0 < line <= len(ls) else ""


def key(h):
    return (h["staff"], h["place"])


def ypos(own, si, place, x):
    ln = _ys(own[si], x)
    return ln[4] - place * (ln[4] - ln[0]) / 8


def spx(own, si, x):
    ln = _ys(own[si], x)
    return (ln[4] - ln[0]) / 4


def ink_offset(img, s, xr, span=0.5):
    """Shift (in staff spaces, + = down) that best puts the segmenter's five lines of pentagrama `s` on the ink of the crop: the centre of the shifts
    whose mean darkness along the five lines is within 1 grey level of the best, in [-span, span]. 0.0 when the staff is too short to tell."""
    xs = np.arange(max(int(s["x0"]), int(xr[0])), min(int(s["x1"]), int(xr[1])), 2)
    if len(xs) < 20:
        return 0.0
    sp = float(np.mean([_ys(s, x)[4] - _ys(s, x)[0] for x in xs[:: max(1, len(xs) // 5)]])) / 4
    L = np.array([_ys(s, x) for x in xs])  # (n, 5)
    shifts = np.arange(-span, span + 1e-9, 0.05)
    res = []
    for sh in shifts:
        yi = np.clip(np.round(L + sh * sp).astype(int), 0, img.shape[0] - 1)
        res.append((255.0 - img[yi, xs.astype(int)[:, None]]).mean())
    res = np.array(res)
    return float(shifts[res >= res.max() - 1.0].mean())


def shifted(own, offs):
    out = []
    for s, o in zip(own, offs):
        sp = (s["yl"][4] - s["yl"][0]) / 4
        out.append({**s, "yl": [v + o * sp for v in s["yl"]], "yr": [v + o * (s["yr"][4] - s["yr"][0]) / 4 for v in s["yr"]]})
    return out


# ------------------------------------------------------------------ assignment of heads of the same key

def assign(a_pos, b_pos):
    """Min-cost assignment of two lists of positions (|difference|); -> list of (i, j), min(len) pairs."""
    if not a_pos or not b_pos:
        return []
    C = np.abs(np.array(a_pos, float)[:, None] - np.array(b_pos, float)[None, :])
    r, c = linear_sum_assignment(C)
    return list(zip(r.tolist(), c.tolist()))


def match_d2(truth, dets):
    """Unambiguous keys (same count each side) pair in column order; the others by distance to the column x. -> (pairs, missing, extra, col_x)."""
    tk, dk = defaultdict(list), defaultdict(list)
    for i, t in enumerate(truth):
        tk[key(t)].append(i)
    for j, d in enumerate(dets):
        dk[(d["staff"], d["place"])].append(j)
    pairs, amb = [], []
    for k in set(tk) | set(dk):
        a = sorted(tk.get(k, []), key=lambda i: truth[i]["col"])
        b = sorted(dk.get(k, []), key=lambda j: dets[j]["x"])
        if len(a) == len(b):
            pairs += list(zip(a, b))
        elif a and b:
            amb.append((a, b))
        elif a:
            amb.append((a, []))
        else:
            amb.append(([], b))
    col_x = col_x_of(truth, dets, pairs)
    missing, extra = [], []
    for a, b in amb:
        for i, j in assign([col_x[truth[i]["col"]] or 0.0 for i in a], [dets[j]["x"] for j in b]):
            pairs.append((a[i], b[j]))
        ua, ub = {i for i, _ in pairs}, {j for _, j in pairs}
        missing += [i for i in a if i not in ua]
        extra += [j for j in b if j not in ub]
    col_x = col_x_of(truth, dets, pairs)
    return pairs, sorted(missing), sorted(extra), col_x


def col_x_of(truth, dets, pairs):
    """x (crop px) of every truth column: mean x of the detections matched in it; the other columns are interpolated by column index."""
    cols = sorted({t["col"] for t in truth})
    known = defaultdict(list)
    for i, j in pairs:
        known[truth[i]["col"]].append(dets[j]["x"])
    kx = {c: float(np.mean(v)) for c, v in known.items()}
    out = {}
    ks = sorted(kx)
    for c in cols:
        if c in kx:
            out[c] = kx[c]
        elif not ks:
            out[c] = None
        else:
            lo = [k for k in ks if k < c]
            hi = [k for k in ks if k > c]
            if lo and hi:
                a, b = lo[-1], hi[0]
                out[c] = kx[a] + (kx[b] - kx[a]) * (c - a) / (b - a)
            else:
                k = lo[-1] if lo else hi[0]
                out[c] = kx[k] + (c - k) * 40.0  # a column is ~1.7 spaces away from the next, in the mean
    out["_known"] = set(kx)
    return out


def align_columns(truth, read):
    """Monotone matching of reading columns to truth columns maximising the sum of Jaccard of their (staff, place) sets. -> {read col: truth col}."""
    tc, rc = defaultdict(set), defaultdict(set)
    for t in truth:
        tc[t["col"]].add(key(t))
    for r in read:
        rc[r["col"]].add(key(r))
    T, R = sorted(tc), sorted(rc)
    n, m = len(T), len(R)
    S = np.zeros((n + 1, m + 1))
    B = np.zeros((n + 1, m + 1), int)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            a, b = tc[T[i - 1]], rc[R[j - 1]]
            jac = len(a & b) / len(a | b)
            c = [S[i - 1, j], S[i, j - 1], S[i - 1, j - 1] + (jac if jac > 0 else -1)]
            B[i, j] = int(np.argmax(c))
            S[i, j] = c[B[i, j]]
    mp, i, j = {}, n, m
    while i > 0 and j > 0:
        if B[i, j] == 2:
            a, b = tc[T[i - 1]], rc[R[j - 1]]
            if a & b:
                mp[R[j - 1]] = T[i - 1]
            i, j = i - 1, j - 1
        elif B[i, j] == 0:
            i -= 1
        else:
            j -= 1
    return mp


def match_read(truth, read, cmap, col_x):
    """e00c: heads of the same key assigned by distance between the truth column and the (mapped) column of the reading head."""
    tk, rk = defaultdict(list), defaultdict(list)
    for i, t in enumerate(truth):
        tk[key(t)].append(i)
    for j, r in enumerate(read):
        rk[key(r)].append(j)
    pairs, missing, extra = [], [], []
    for k in set(tk) | set(rk):
        a, b = tk.get(k, []), rk.get(k, [])
        pa = [truth[i]["col"] for i in a]
        pb = [cmap.get(read[j]["col"], -100 - read[j]["col"]) for j in b]
        pr = [(a[i], b[j]) for i, j in assign(pa, pb)]
        pairs += pr
        ua, ub = {i for i, _ in pr}, {j for _, j in pr}
        missing += [i for i in a if i not in ua]
        extra += [j for j in b if j not in ub]
    return pairs, sorted(missing), sorted(extra)


# ------------------------------------------------------------------ classification

def inside_obj(d, x, y, sp):
    """What non-head object of the dense net (score >= 0.4) covers the point? -> text or ''."""
    m = 0.35 * sp
    for k, name in (("digits", None), ("signs", "accidental"), ("dots", "dot")):
        for a in d.get(k, []):
            if a["score"] < 0.4:
                continue
            x0, y0, x1, y1 = a["box"]
            if x0 - m <= x <= x1 + m and y0 - m <= y <= y1 + m:
                return name or ("tuplet digit" if a["cls"] == "tuplet_num" else "fingering")
    for k, name in (("beams", "beam"), ("clutter", "clutter (text/dynamic/slur)")):
        for a in d.get(k, []):
            poly = np.array(a["poly"], np.float32).reshape(-1, 1, 2)
            if len(poly) >= 3 and cv2.pointPolygonTest(poly, (float(x), float(y)), True) >= -m:
                return name
    return ""


def classify(rows, truth, reads, own, col_x, xr, small_staffs, same_col, d2dets=None, dense=None, e00c_cmap=None, max_dp=2):
    """Set `cause`, `tags`, `detail` on the rows of one crop for one reader. `rows` are dicts with kind missing/extra and the head it refers to
    (`truth[i]` for a missing one, `reads[j]` for an extra one). same_col(m, e, xm): is the extra head e in the column of the missing head m."""
    mis = [r for r in rows if r["kind"] == "missing"]
    ext = [r for r in rows if r["kind"] == "extra"]
    for r in rows:
        r["tags"] = set()
        r["partner"] = None
    # (a) place off / (b) pentagrama swapped: pair a missing with an extra of the same column
    cand = []
    for m in mis:
        for e in ext:
            if not same_col(m, e):
                continue
            if m["staff_i"] == e["staff_i"] and 1 <= abs(m["place"] - e["place"]) <= max_dp:
                cand.append((abs(m["place"] - e["place"]), m, e, "place_off" if abs(m["place"] - e["place"]) <= 2 else "pitch_misread", f"{e['place'] - m['place']:+d}"))
            elif m["staff_i"] != e["staff_i"]:
                x = e["x"]
                dy = abs(ypos(own, m["staff_i"], m["place"], x) - ypos(own, e["staff_i"], e["place"], x)) / spx(own, e["staff_i"], x)
                if dy <= 0.9:
                    cand.append((3 + dy, m, e, "pentagrama_swapped", f"{m['name']}->{e['name']}"))
    cand.sort(key=lambda c: c[0])
    for _, m, e, cause, det in cand:
        if m["partner"] or e["partner"]:
            continue
        m["partner"], e["partner"] = e["id"], m["id"]
        m["tags"].add(cause)
        e["tags"].add(cause)
        m["detail"] = e["detail"] = det
    for r in rows:
        if r["kind"] == "missing":
            h = truth[r["idx"]]
            x = r["x"]
            samecol = [t for t in truth if t["col"] == h["col"] and t is not h and t["staff"] == h["staff"]]
            if x is not None and (x <= xr[0] + 1.0 * SP or x >= xr[1] - 1.0 * SP):
                r["tags"].add("crop_edge")
            if h["place"] <= -2 or h["place"] >= 10:
                r["tags"].add("ledger")
            if h["name"] in small_staffs:
                r["tags"].add("small_staff")
            if sum(key(t) == key(h) for t in truth if t["col"] == h["col"]) > 1 or any(t is not h and key(t) == key(h) and abs(t["col"] - h["col"]) == 0 for t in truth):
                r["tags"].add("unison_dup")
            if h["small"]:
                r["tags"].add("small_grace")
            if h["kind"] > 0:
                r["tags"].add("hollow_whole")
            if any(abs(t["place"] - h["place"]) == 1 for t in samecol):
                r["tags"].add("dense_chord")
            if len(samecol) >= 3:
                r["tags"].add("dense_chord")
            if r.get("missing_col"):
                r["tags"].add("missing_column")
            for f in ("low_score", "staff_not_read", "crop_misread"):
                if r.get(f):
                    r["tags"].add(f)
        else:
            h = reads[r["idx"]]
            x = r["x"]
            others = [q for q in reads if q is not h and q["staff"] == h["staff"]]
            if x is not None and not r.get("x_approx") and (x <= xr[0] + 1.2 * SP or x >= xr[1] - 1.2 * SP):
                r["tags"].add("crop_edge")
            if h["place"] <= -2 or h["place"] >= 10:
                r["tags"].add("ledger")
            if h["name"] in small_staffs:
                r["tags"].add("small_staff")
            if h["small"]:
                r["tags"].add("small_grace")
            if h["kind"] > 0:
                r["tags"].add("hollow_whole")
            if r.get("dup_of"):
                r["tags"].add("unison_dup")
            if r.get("dense_nb"):
                r["tags"].add("dense_chord")
            if r.get("extra_col"):
                r["tags"].add("extra_column")
            for f in ("foreign_staff", "crop_misread"):
                if r.get(f):
                    r["tags"].add(f)
            if dense is not None and not r.get("x_approx"):
                what = inside_obj(dense, r["x"], r["y"], spx(own, r["staff_i"], r["x"]))
                if what:
                    r["tags"].add("non_head_object")
                    r["object"] = what
    for r in rows:
        r.setdefault("detail", "")
        r["cause"] = next((c for c in PRIORITY if c in r["tags"]), "other")
        r["tags"] = "|".join(c for c in PRIORITY if c in r["tags"])


# ------------------------------------------------------------------ one crop

def process_crop(split, r, net, dev, cache_dir, errors, per_crop, tallies, tallies_refit, e00c_tallies, info):
    cid = r["id"]
    text = (SAMPLES / "ann" / f"{cid}.ann").read_text()
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
    truth, names, small_staffs = heads_of(text)
    own, foreign, xr = layout(r, img.shape, len(names))
    if len(own) != len(names):
        info["skipped_staff_count"].append(cid)
        return
    # ---- D2
    cf = cache_dir / f"{cid}.json"
    if cf.is_file():
        d = json.loads(cf.read_text())
    else:
        d = decode(infer(net, hd.to12(img), dev), {"head": 0.2, "tip": 0.3, "obj": 0.3})
        d["heat"] = None
        cf.write_text(json.dumps(d))
    raw = [(p["c"][0] * 0.5, p["c"][1] * 0.5, p["score"], ("head_filled", "head_hollow", "head_whole").index(p["cls"]) + 3 * p["small"]) for p in d["heads"]]
    geo = None
    if STAFF is not None:
        t0 = time.perf_counter()
        geo = L1.build(img, own, foreign, xr, **STAFF)
        allnh = L1.net_heads(raw, geo)
        TIMES.append(time.perf_counter() - t0)
        info.setdefault("refit", []).append([round(i.shift_sp, 3) for i in geo.infos])
        own, foreign = geo.own, geo.foreign  # the rest of the audit (y of a missing head, the swap test) uses the refit lines
    else:
        allnh = net_heads(raw, own, xr, foreign=foreign)  # (si, pl, small, kind, score, x, y), score >= 0.2
    tr = [(t["staff"], t["place"], t["small"], t["kind"]) for t in truth]
    for t in THRS:
        tallies[t][split].add(tr, [h[:4] for h in allnh if h[4] >= t])
        tallies[t]["all"].add(tr, [h[:4] for h in allnh if h[4] >= t])
    if geo is None:
        offs = [ink_offset(img, st, xr) for st in own]
        own2 = shifted(own, offs)
        foreign2 = foreign
        allnh2 = net_heads(raw, own2, xr, foreign=foreign2)
    else:  # the counterfactual is the run itself: no row is "fixed by the refit" any more
        offs, allnh2 = [0.0] * len(own), allnh
    for t in THRS:
        tallies_refit[t][split].add(tr, [h[:4] for h in allnh2 if h[4] >= t])
        tallies_refit[t]["all"].add(tr, [h[:4] for h in allnh2 if h[4] >= t])
    dets2 = [{"staff": h[0], "name": names[h[0]], "place": h[1], "small": h[2], "kind": h[3], "score": h[4], "x": h[5], "y": h[6]} for h in allnh2 if h[4] >= 0.4]
    dets = [{"staff": h[0], "name": names[h[0]], "place": h[1], "small": h[2], "kind": h[3], "score": h[4], "x": h[5], "y": h[6]} for h in allnh if h[4] >= 0.4]
    ul = lambda hs: [h for h in hs if names[h[0]] in ("U", "L")]
    info["ul"][("D2", split)].add(ul(tr), ul([h[:4] for h in allnh if h[4] >= 0.4]))
    info["ul"][("D2", "all")].add(ul(tr), ul([h[:4] for h in allnh if h[4] >= 0.4]))
    pairs, missing, extra, col_x = match_d2(truth, dets)
    # ---- e00c
    rf = E00C[split] / f"{cid}.ann"
    read, rtext, rmap = None, None, None
    if geo is not None:  # the rounds of 3.1.4 measure the place of D2's heads only
        pass
    elif rf.is_file():
        try:
            rtext = rf.read_text()
            read = heads_of(rtext, names)[0]
            read = [h for h in read if h["staff"] >= 0]
        except Exception:
            read = None
            info["e00c_unreadable"].append(cid)
    else:
        info["e00c_missing"].append(cid)
    if geo is None:
        e00c_tallies["with_empty"][split].add(tr, [(h["staff"], h["place"], h["small"], h["kind"]) for h in (read or [])])
    if read is not None:
        rt = [(h["staff"], h["place"], h["small"], h["kind"]) for h in read]
        info["ul"][("e00c", split)].add(ul(tr), ul(rt))
        info["ul"][("e00c", "all")].add(ul(tr), ul(rt))
        e00c_tallies["only_present"][split].add(tr, [(h["staff"], h["place"], h["small"], h["kind"]) for h in read])
        e00c_tallies["only_present"]["all"].add(tr, [(h["staff"], h["place"], h["small"], h["kind"]) for h in read])
    if geo is None:
        e00c_tallies["with_empty"]["all"].add(tr, [(h["staff"], h["place"], h["small"], h["kind"]) for h in (read or [])])
    # truth column x for missing rows; for columns with nothing known fall back to the middle of the compases
    cx = {c: (v if v is not None else (xr[0] + xr[1]) / 2) for c, v in col_x.items() if c != "_known"}
    known = col_x["_known"]
    per_crop[cid] = {"line_offset_sp": [round(o, 2) for o in offs], "split": split, "truth": len(truth), "d2": len(dets), "d2_missing": len(missing), "d2_extra": len(extra)}
    per_crop[cid]["col_x"] = {str(c): round(v, 1) for c, v in cx.items()}
    per_crop[cid]["col_line"] = {str(t["col"]): t["line"] for t in truth}
    sp0 = float(np.mean([spx(own, i, 0) for i in range(len(own))]))
    heat = None

    def mk(reader, kind, idx, h, x, y, score, **kw):
        row = {"split": split, "reader": reader, "crop": cid, "kind": kind, "idx": idx, "staff_i": h["staff"], "name": h["name"], "place": h["place"],
               "x": x, "y": y, "score": score, "small": h["small"], "head_kind": KIND[h["kind"]], "col": h["col"] if kind == "missing" else None,
               "line": h.get("line"), "x_approx": False}
        row.update(kw)
        return row

    # ---- D2 rows
    rows = []
    for i in missing:
        t = truth[i]
        x = cx.get(t["col"], (xr[0] + xr[1]) / 2)
        y = ypos(own, t["staff"], t["place"], x)
        rows.append(mk("D2", "missing", i, t, x, y, None, x_approx=t["col"] not in known, missing_col=t["col"] not in known))
    for j in extra:
        e = dets[j]
        rows.append(mk("D2", "extra", j, e, e["x"], e["y"], round(e["score"], 3)))
        rows[-1]["dup_of"] = any(q is not e and q["staff"] == e["staff"] and q["place"] == e["place"] and abs(q["x"] - e["x"]) < 1.5 * SP for q in dets)
        rows[-1]["dense_nb"] = any(q is not e and q["staff"] == e["staff"] and abs(q["place"] - e["place"]) == 1 and abs(q["x"] - e["x"]) < 1.0 * SP for q in dets)
    # score near a missing head: best raw head score (any class, thr 0.2 list) within 0.8 sp in x and 0.6 place in y
    for row in rows:
        if row["kind"] == "missing":
            near = [h for h in allnh if abs(h[5] - row["x"]) <= 0.9 * SP and abs(h[6] - row["y"]) <= 0.6 * spx(own, row["staff_i"], row["x"])]
            row["score"] = round(max([h[4] for h in near], default=0.0), 3)
    for row in rows:
        if row["kind"] == "missing":
            row["low_score"] = any(h[0] == row["staff_i"] and h[1] == row["place"] and h[4] < 0.4 and abs(h[5] - row["x"]) <= 1.0 * SP for h in allnh)
    for n, row in enumerate(rows):
        row["id"] = f"{split}-D2-{cid}-{n}"

    def x_ok(m, e):
        if m["x"] is None:
            return False
        if m["col"] in known:
            return abs(e["x"] - m["x"]) <= 1.0 * SP
        ks = sorted(known)
        lo = [col_x_val(c, cx) for c in ks if c < m["col"]]
        hi = [col_x_val(c, cx) for c in ks if c > m["col"]]
        a = (lo[-1] if lo else xr[0]) + 0.4 * SP
        b = (hi[0] if hi else xr[1]) - 0.4 * SP
        return a <= e["x"] <= b

    classify(rows, truth, dets, own, col_x, xr, small_staffs, lambda m, e: x_ok(m, e), dense=d)
    # a burst of unpaired extras in one crop = content the truth does not hold (a footnote example, an unannotated staff)
    burst = [r for r in rows if r["kind"] == "extra" and not r["partner"]]
    if len(burst) >= 5:
        for r in burst:
            r["foreign_flag"] = True
    _, miss2, ext2, _ = match_d2(truth, dets2)
    ext2_pos = [(dets2[j]["x"], dets2[j]["y"]) for j in ext2]
    for row in rows:
        row["line_off"] = offs[row["staff_i"]]
        if row["kind"] == "missing":
            row["fixed"] = row["idx"] not in miss2
        else:
            ex = dets[row["idx"]]
            row["fixed"] = not any(abs(ex["x"] - px) < 2 and abs(ex["y"] - py) < 2 for px, py in ext2_pos)
        if row.get("foreign_flag"):
            row["tags"] = "foreign_staff|" + row["tags"] if row["tags"] else "foreign_staff"
        if row["fixed"]:
            row["tags"] = "line_offset|" + row["tags"] if row["tags"] else "line_offset"
        row["cause"] = next((c for c in PRIORITY if c in row["tags"].split("|")), "other")
    for row in rows:
        # truth detail
        row["truth_head"] = f"{row['head_kind']}{' small' if row['small'] else ''}"
    errors += rows
    # ---- e00c rows
    if read is not None:
        cmap = align_columns(truth, read)
        pairs_r, miss_r, ext_r = match_read(truth, read, cmap, cx)
        rrows = []
        tcols = {t["col"] for t in truth}
        mapped = set(cmap.values())
        for i in miss_r:
            t = truth[i]
            x = cx.get(t["col"], (xr[0] + xr[1]) / 2)
            rrows.append(mk("e00c", "missing", i, t, x, ypos(own, t["staff"], t["place"], x), None, x_approx=True, missing_col=t["col"] not in mapped))
        for j in ext_r:
            h = read[j]
            tc = cmap.get(h["col"])
            if tc is None:  # a reading column with no truth column: put it between the mapped neighbours
                lo = [cmap[c] for c in sorted(cmap) if c < h["col"]]
                hi = [cmap[c] for c in sorted(cmap) if c > h["col"]]
                a = cx.get(lo[-1], xr[0]) if lo else xr[0]
                b = cx.get(hi[0], xr[1]) if hi else xr[1]
                x = (a + b) / 2
            else:
                x = cx.get(tc, (xr[0] + xr[1]) / 2)
            row = mk("e00c", "extra", j, h, x, ypos(own, h["staff"], h["place"], x), None, x_approx=True)
            row["tcol"] = tc
            row["extra_col"] = tc is None
            row["dup_of"] = any(q is not h and q["col"] == h["col"] and key(q) == key(h) for q in read)
            row["dense_nb"] = any(q is not h and q["col"] == h["col"] and q["staff"] == h["staff"] and abs(q["place"] - h["place"]) == 1 for q in read)
            rrows.append(row)
        for n, row in enumerate(rrows):
            row["id"] = f"{split}-e00c-{cid}-{n}"

        def same_col(m, e):
            return e["tcol"] == m["col"]

        n_read_staff = Counter(h["staff"] for h in read)
        misread = len(pairs_r) < 0.5 * max(len(truth), 1)
        for row in rrows:
            row["crop_misread"] = misread
            if row["kind"] == "missing" and n_read_staff[row["staff_i"]] == 0:
                row["staff_not_read"] = True
        classify(rrows, truth, read, own, col_x, xr, small_staffs, same_col, dense=None, max_dp=8)
        for row in rrows:
            row["line_off"] = offs[row["staff_i"]]
            row["fixed"] = False
            row["cause"] = next((c for c in PRIORITY if c in row["tags"].split("|")), "other")
            row["truth_head"] = f"{row['head_kind']}{' small' if row['small'] else ''}"
        errors += rrows
        per_crop[cid].update(e00c_missing=len(miss_r), e00c_extra=len(ext_r), e00c=len(read))


def col_x_val(c, cx):
    return cx[c]


# ------------------------------------------------------------------ stages

def stage_measure(a):
    torch.set_num_threads(4)
    global STAFF, SPLITS
    SPLITS = tuple(a.splits.split(","))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = Path(a.dets) if a.dets else out / "dets"
    cache.mkdir(exist_ok=True)
    if a.staff:  # place from layer1_staff, e.g. --staff refit,slope,ledger  (options: noref, noslope, noledger, noext, foreign)
        o = set(a.staff.split(","))
        STAFF = dict(refit="noref" not in o, slope="noslope" not in o, ledger="noledger" not in o, foreign_ink="foreign" in o, extend="noext" not in o)
    net = None if a.staff else load_net(str(a.model), a.dev)
    tallies = {t: defaultdict(Tally) for t in THRS}
    tallies_refit = {t: defaultdict(Tally) for t in THRS}
    e00c_tallies = {k: defaultdict(Tally) for k in ("with_empty", "only_present")}
    errors, per_crop = [], {}
    info = {"skipped_staff_count": [], "e00c_missing": [], "e00c_unreadable": [], "ul": defaultdict(Tally)}
    n_crops = {}
    for split in SPLITS:
        cs = crops_of(split)
        n_crops[split] = len(cs)
        for k, r in enumerate(cs):
            process_crop(split, r, net, a.dev, cache, errors, per_crop, tallies, tallies_refit, e00c_tallies, info)
            if k % 40 == 0:
                print(split, k, len(cs), flush=True)
    # both readers agree on the key of the row (for the truth-error suspects)
    sig = defaultdict(set)
    for r in errors:
        sig[(r["crop"], r["kind"], r["staff_i"], r["place"])].add(r["reader"])
    for r in errors:
        r["both_readers"] = len(sig[(r["crop"], r["kind"], r["staff_i"], r["place"])]) == 2
    metrics = {"note": "heads, multiset of (pentagrama, place) per crop, y filter, D2 thr as keyed; crops = those with a truth and whose segmenter staff count equals the truth's; "
                       "D2 dev is OPTIMISTIC (D2's real training labels came from crops that are now dev); val is clean",
               "crops_with_truth": n_crops, "skipped_staff_count": info["skipped_staff_count"], "e00c_missing_reading": info["e00c_missing"], "e00c_unreadable": info["e00c_unreadable"],
               "D2": {f"thr{t}": {s: tallies[t][s].row() for s in (*SPLITS, "all")} for t in THRS},
               "only_U_L_staves_thr0.4_e00c_only_crops_with_reading": {f"{rd_}": {sp_: info["ul"][(rd_, sp_)].row() for sp_ in (*SPLITS, "all")} for rd_ in ("D2", "e00c")},
               "D2_lines_refit_to_ink": {f"thr{t}": {s: tallies_refit[t][s].row() for s in (*SPLITS, "all")} for t in THRS},
               "e00c_only_crops_with_reading": {s: e00c_tallies["only_present"][s].row() for s in (*SPLITS, "all")},
               "e00c_missing_reading_counted_as_empty": {s: e00c_tallies["with_empty"][s].row() for s in (*SPLITS, "all")}}
    if STAFF is not None:
        metrics["staff_module"] = {"options": STAFF, "ms_per_crop_refit_and_place_one_thread": {"mean": round(1000 * float(np.mean(TIMES)), 1), "max": round(1000 * float(np.max(TIMES)), 1)}, "crops": len(TIMES)}
        for sp_ in SPLITS:
            pairs_ = [r for r in errors if r["split"] == sp_ and r["kind"] == "missing" and r["partner"]]
            m_ = tallies[0.4][sp_].m
            metrics["staff_module"][f"place_accuracy_of_matched_{sp_}"] = {"matched": m_, "place_or_pentagrama_pairs": len(pairs_), "accuracy": round(m_ / max(m_ + len(pairs_), 1), 4)}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1))
    cols = ["id", "split", "reader", "crop", "kind", "name", "place", "x", "y", "x_approx", "score", "truth_head", "col", "line", "partner", "detail", "tags", "cause", "both_readers", "object"]
    for r in errors:
        r.setdefault("object", "")
    with open(out / "errors.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "split", "reader", "crop", "missing_extra", "pentagrama", "place", "x", "y", "x_approx", "score", "truth_head_or_read_head", "truth_col", "ann_line", "partner_row",
                    "detail", "tags", "cause", "both_readers_agree", "object", "line_offset_sp", "fixed_by_refit", "cause_checked_by_eye"])
        for r in errors:
            w.writerow([r["id"], r["split"], r["reader"], r["crop"], r["kind"], r["name"], r["place"], round(r["x"], 1) if r["x"] is not None else "", round(r["y"], 1) if r["y"] is not None else "",
                        int(r["x_approx"]), r["score"] if r["score"] is not None else "", r["truth_head"], r["col"] if r["col"] is not None else "", r["line"] or "", r["partner"] or "",
                        r["detail"], r["tags"], r["cause"], int(r["both_readers"]), r["object"], r["line_off"], int(r["fixed"]), ""])
    (out / "rows.json").write_text(json.dumps([{k: (sorted(v) if isinstance(v, set) else v) for k, v in r.items()} for r in errors]))
    (out / "per_crop.json").write_text(json.dumps(per_crop))
    print(json.dumps(metrics, indent=1)[:3000])
    c = Counter((r["reader"], r["split"], r["kind"], r["cause"]) for r in errors)
    for k in sorted(c):
        print(k, c[k])


def load_rows(out):
    return json.loads((Path(out) / "rows.json").read_text())


def pick_sample(rows, n):
    """Stratified: every (reader, missing/extra, cause) cell gets one row; the rest of the budget goes to the cells in proportion to sqrt(size).
    The extra row of a place_off / swap pair is not sampled apart (its missing twin is drawn with both marks)."""
    import random
    cells = defaultdict(list)
    for r in rows:
        if r["kind"] == "extra" and r["partner"]:
            continue
        cells[(r["reader"], r["kind"], r["cause"])].append(r)
    rnd = random.Random(7)
    for v in cells.values():
        rnd.shuffle(v)
    take = {k: 1 for k in cells}
    rest = n - len(cells)
    w = {k: math.sqrt(len(v)) for k, v in cells.items()}
    tot = sum(w.values())
    for _ in range(max(rest, 0)):
        k = max(cells, key=lambda k: (w[k] / tot * n) - take[k] if take[k] < len(cells[k]) else -1e9)
        take[k] += 1
    return [r for k in cells for r in cells[k][: take[k]]]


ROWS = []
_CTX = {}


def ctx_of(cid):
    if cid not in _CTX:
        rows = {}
        for l in open(SAMPLES / "crops.jsonl"):
            q = json.loads(l)
            if q["id"] == cid:
                rows = q
                break
        img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_GRAYSCALE)
        truth, names, _ = heads_of((SAMPLES / "ann" / f"{cid}.ann").read_text())
        own, foreign, xr = layout(rows, img.shape, len(names))
        pc = json.loads((OUT / "per_crop.json").read_text())[cid]
        d = json.loads((OUT / "dets" / f"{cid}.json").read_text())
        raw = [(p["c"][0] * 0.5, p["c"][1] * 0.5, p["score"], ("head_filled", "head_hollow", "head_whole").index(p["cls"]) + 3 * p["small"]) for p in d["heads"]]
        _CTX[cid] = (truth, own, net_heads(raw, own, xr, foreign=foreign), {int(c): v for c, v in pc["col_x"].items()}, names)
    return _CTX[cid]


def ticks_of(r):
    truth, own, dets, cx, names = ctx_of(r["crop"])
    if r["kind"] == "missing" and r["col"] is not None:
        col = r["col"]
    else:
        col = min(cx, key=lambda c: abs(cx[c] - r["x"])) if cx else None
    out = []
    if col is not None:
        x = cx[col]
        for t in truth:
            if t["col"] == col:
                out.append((ypos(own, t["staff"], t["place"], x), f"{t['name']}{t['place']}", "t"))
    if r["reader"] == "D2":
        for h in dets:
            if h[4] >= 0.4 and abs(h[5] - r["x"]) <= 1.0 * SP:
                out.append((h[6], f"{names[h[0]]}{h[1]}", "d"))
    return out


def draw_patch(r, out_png):
    cid = r["crop"]
    img = cv2.imread(str(CROPS / f"{cid}.png"), cv2.IMREAD_COLOR)
    z = 3
    big = cv2.resize(img, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC)
    d = json.loads((OUT / "dets" / f"{cid}.json").read_text())
    col = {"head_filled": (0, 0, 255), "head_hollow": (0, 160, 0), "head_whole": (255, 0, 0)}
    for h in d["heads"]:
        if h["score"] >= 0.4:
            cv2.circle(big, (int(h["c"][0] * z), int(h["c"][1] * z)), 9 if h["small"] else 24, col[h["cls"]], 1)
    x, y = r["x"], r["y"]
    X, Y = int(x * z), int(y * z)
    c = (255, 0, 255) if r["kind"] == "missing" else (0, 200, 255)
    if r["kind"] == "missing":
        cv2.rectangle(big, (X - 30, Y - 22), (X + 30, Y + 22), c, 3)
    else:
        cv2.line(big, (X - 30, Y - 30), (X + 30, Y + 30), c, 3)
        cv2.line(big, (X - 30, Y + 30), (X + 30, Y - 30), c, 3)
    if r.get("partner"):
        p = next((q for q in ROWS if q["id"] == r["partner"]), None)
        if p:
            PX, PY = int(p["x"] * z), int(p["y"] * z)
            if p["kind"] == "missing":
                cv2.rectangle(big, (PX - 30, PY - 22), (PX + 30, PY + 22), (255, 0, 255), 3)
            else:
                cv2.line(big, (PX - 30, PY - 30), (PX + 30, PY + 30), (0, 200, 255), 3)
                cv2.line(big, (PX - 30, PY + 30), (PX + 30, PY - 30), (0, 200, 255), 3)
    # ticks: truth places of the column (blue, left edge) and D2 detections of the column (orange, right edge), at their y
    marks = ticks_of(r)
    W, H = 150 * z, 260 * z  # +-3 spaces in x (x 6.25), +-5.4 spaces in y
    cx, cy = X, Y
    x0, y0 = max(0, min(big.shape[1] - W, cx - W // 2)), max(0, min(big.shape[0] - H, cy - H // 2))
    for (ty, label, side) in marks:
        yy = int(ty * z)
        if side == "t":
            cv2.line(big, (x0, yy), (x0 + 22, yy), (255, 0, 0), 3)
            cv2.putText(big, label, (x0 + 26, yy + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)
        else:
            cv2.line(big, (x0 + W - 22, yy), (x0 + W, yy), (0, 140, 255), 3)
            cv2.putText(big, label, (x0 + W - 58, yy + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 110, 255), 2)
    p = big[y0:y0 + H, x0:x0 + W].copy()
    if p.shape[0] < H or p.shape[1] < W:
        pad = np.full((H, W, 3), 255, np.uint8)
        pad[:p.shape[0], :p.shape[1]] = p
        p = pad
    bar = np.full((70, W, 3), 255, np.uint8)
    t1 = f"{r['id'].split('-')[0]} {r['reader']} {r['kind']} {r['name']} p{r['place']} {r['cause']}"
    t2 = f"{r['crop'][-30:]} x{r['x']:.0f}{'~' if r['x_approx'] else ''} off{r.get('line_off', 0):+.2f} fix{int(r.get('fixed', False))}"
    cv2.putText(bar, t1, (4, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    cv2.putText(bar, t2, (4, 54), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1)
    out = np.vstack([bar, p])
    cv2.imwrite(str(out_png), out)
    return out


def stage_patches(a):
    out = Path(a.out)
    rows = load_rows(out)
    ROWS.extend(rows)
    if a.keep_sample and (out / "sample.json").is_file():  # redraw the rows already looked at (their code cause may have changed)
        ids = [x["id"] for x in json.loads((out / "sample.json").read_text())]
        by = {r["id"]: r for r in rows}
        sample = [by[i] for i in ids]
    else:
        sample = pick_sample(rows, a.n_patch)
        sample.sort(key=lambda r: (r["reader"], r["kind"], r["cause"], r["crop"]))
    pd = out / "patches"
    pd.mkdir(exist_ok=True)
    imgs = []
    for k, r in enumerate(sample):
        name = f"{k:02d}_{r['id']}.png"
        imgs.append((name, draw_patch(r, pd / name)))
    for s in range(0, len(imgs), 4):
        grp = [im for _, im in imgs[s:s + 4]]
        h = max(i.shape[0] for i in grp)
        grp = [np.vstack([i, np.full((h - i.shape[0], i.shape[1], 3), 255, np.uint8)]) if i.shape[0] < h else i for i in grp]
        grp = [cv2.copyMakeBorder(i, 0, 0, 0, 6, cv2.BORDER_CONSTANT, value=(0, 0, 0)) for i in grp]
        cv2.imwrite(str(pd / f"sheet-{s // 4:02d}.png"), np.hstack(grp))
    pc = json.loads((out / "per_crop.json").read_text())
    txt = {}

    def texts(r):
        cid = r["crop"]
        t = txt.setdefault(("t", cid), (SAMPLES / "ann" / f"{cid}.ann").read_text())
        info = pc[cid]
        cols = {int(c): v for c, v in info["col_x"].items()}
        nc = min(cols, key=lambda c: abs(cols[c] - r["x"])) if cols else None
        tl = line_text(t, info["col_line"].get(str(nc))) if nc is not None else ""
        rl = ""
        if r["reader"] == "e00c" and r["kind"] == "extra":
            f = E00C[r["split"]] / f"{cid}.ann"
            rl = line_text(f.read_text(), r["line"])
        return tl, rl

    (out / "sample.json").write_text(json.dumps([{"n": k, "truth_line_near": texts(r)[0], "read_line": texts(r)[1], "partner": r["partner"], "detail": r["detail"], "score": r["score"], "truth_head": r["truth_head"], "line_off": r.get("line_off"), "fixed_by_refit": r.get("fixed"), "id": r["id"], "reader": r["reader"], "kind": r["kind"], "cause": r["cause"], "crop": r["crop"], "name": r["name"], "place": r["place"],
                                                  "tags": r["tags"], "line": r["line"], "file": f"{k:02d}_{r['id']}.png"} for k, r in enumerate(sample)], indent=1))
    print(len(sample), "patches")


def stage_report(a):
    out = Path(a.out)
    rows = load_rows(out)
    eye = json.loads((out / "eye.json").read_text()) if (out / "eye.json").is_file() else {}
    for r in rows:
        r["eye"] = eye.get(r["id"], {}).get("cause", "")
        r["final"] = r["eye"] or r["cause"]
    with open(out / "errors.csv") as f:
        rd = list(csv.reader(f))
    head, body = rd[0], rd[1:]
    byid = {r["id"]: r for r in rows}
    for b in body:
        b[-1] = byid[b[0]]["eye"]
    with open(out / "errors.csv", "w", newline="") as f:
        csv.writer(f).writerows([head] + body)
    m = json.loads((out / "metrics.json").read_text())
    pc = json.loads((out / "per_crop.json").read_text())
    L = ["# Heads audit (3.1.4): causes of the missing and extra heads", "",
         "Method of `heads/eval.py`: multiset of (pentagrama, place) per crop, the y filter, D2 thr 0.4. Truth = `dataset/samples/ann` as of 2026-12-08. Dev and val of "
         "`splits-3.1.csv` only. **D2 dev numbers are optimistic** (D2's real training labels came from crops that are now dev); val is clean. "
         "Rows: one per missing/extra head; the cause is by geometry (code); for the sampled rows it is replaced by the cause checked by eye. "
         "Cells of the tables are missing / extra. Counts are rows, so a place error (a missing + an extra) counts 2.", ""]
    L += ["## 1. Metrics", "", f"Crops with truth: {m['crops_with_truth']}; skipped (segmenter staff count differs from the truth's): {len(m['skipped_staff_count'])}; "
          f"e00c without a reading: {len(m['e00c_missing_reading'])}.", "",
          "| reader | split | truth | read | matched | P | R | F1 |", "|---|---|---|---|---|---|---|---|"]
    def mrow(name, s, x):
        return f"| {name} | {s} | {x['truth']} | {x['read']} | {x['matched']} | {x['precision']} | {x['recall']} | {x['f1']} |"
    for t in THRS:
        for s in (*SPLITS, "all"):
            L.append(mrow(f"D2 thr {t}", s, m["D2"][f"thr{t}"][s]))
    for s in (*SPLITS, "all"):
        L.append(mrow("e00c (crops with a reading)", s, m["e00c_only_crops_with_reading"][s]))
    for s in (*SPLITS, "all"):
        L.append(mrow("e00c (no reading = empty)", s, m["e00c_missing_reading_counted_as_empty"][s]))
    ul = m["only_U_L_staves_thr0.4_e00c_only_crops_with_reading"]
    for rd_ in ("D2", "e00c"):
        for s in (*SPLITS, "all"):
            L.append(mrow(f"{rd_} only staves U and L", s, ul[rd_][s]))
    for s in (*SPLITS, "all"):
        L.append(mrow("D2 thr 0.4, lines refit to the ink (counterfactual)", s, m["D2_lines_refit_to_ink"]["thr0.4"][s]))
    L.append("")
    causes = [c for c in PRIORITY if any(r["final"] == c for r in rows)] + sorted({r["final"] for r in rows} - set(PRIORITY))
    keys = [(rd_, s) for rd_ in ("D2", "e00c") for s in SPLITS]
    for basis, label in (("cause", "2. Causes by geometry (code), all rows"), ("final", "3. Causes with the checked-by-eye cause for the sampled rows")):
        L += [f"## {label}", "", "| cause | " + " | ".join(f"{rd_} {s}" for rd_, s in keys) + " | total |", "|---|" + "---|" * (len(keys) + 1)]
        for c in causes:
            cells, tm, te = [], 0, 0
            for rd_, s in keys:
                mm = sum(1 for r in rows if r["reader"] == rd_ and r["split"] == s and r["kind"] == "missing" and r[basis] == c)
                ee = sum(1 for r in rows if r["reader"] == rd_ and r["split"] == s and r["kind"] == "extra" and r[basis] == c)
                cells.append(f"{mm} / {ee}")
                tm += mm
                te += ee
            if tm + te:
                L.append(f"| {c} | " + " | ".join(cells) + f" | {tm} / {te} |")
        cells = []
        for rd_, s in keys:
            cells.append(f"{sum(1 for r in rows if r['reader'] == rd_ and r['split'] == s and r['kind'] == 'missing')} / {sum(1 for r in rows if r['reader'] == rd_ and r['split'] == s and r['kind'] == 'extra')}")
        L += ["| **all** | " + " | ".join(cells) + " | |", ""]
        if basis == "cause":
            L += ["Cause rules (first that applies): crop_misread = e00c matched < half of the crop's truth heads; line_offset = the row disappears when the segmenter's five lines are shifted to "
                  "the ink of the crop (`ink_offset`, no truth used); foreign_staff = a crop with >= 5 unpaired D2 extras (content the truth does not hold, e.g. a footnote); staff_not_read = e00c "
                  "wrote no head at all on that pentagrama; low_score = D2 has a head of the same place at 0.2-0.4; pitch_misread = e00c missing+extra in the same column and pentagrama, > 2 places apart; "
                  "place_off = a missing and an extra of the same pentagrama and column 1-2 places apart; pentagrama_swapped = same y, other pentagrama; then crop_edge, small_staff, ledger "
                  "(place <= -2 or >= 10), unison_dup, small_grace, hollow_whole, dense_chord (a head a place away in the same column), non_head_object (the extra lies on a digit, accidental, dot, "
                  "beam or clutter of the dense net), extra_column / missing_column (no column of the truth in the reading, or the reverse), other. Tags (all rules that fit) are in errors.csv.", ""]
    # share of the gap
    L += ["## 4. Share of the F1 gap per cause (checked-by-eye cause where sampled)", "",
          "F1 = 1 - (missing + extra) / (truth + read), so every row costs the same: loss of a cause = its rows / (truth + read), in F1 points.", "",
          "| reader | split | F1 | rows | " + " | ".join(causes) + " |", "|---|---|---|---|" + "---|" * len(causes)]
    for rd_ in ("D2", "e00c"):
        for s in SPLITS:
            sel = [r for r in rows if r["reader"] == rd_ and r["split"] == s]
            mm = m["D2"]["thr0.4"][s] if rd_ == "D2" else m["e00c_only_crops_with_reading"][s]
            den = mm["truth"] + mm["read"]
            L.append(f"| {rd_} | {s} | {mm['f1']} | {len(sel)} | " + " | ".join(f"{100 * sum(1 for r in sel if r['final'] == c) / max(len(sel), 1):.0f}% ({100 * sum(1 for r in sel if r['final'] == c) / den:.2f} pt)" for c in causes) + " |")
    L.append("")
    # place errors detail
    po = [r for r in rows if r["reader"] == "D2" and r["kind"] == "missing" and r["partner"]]
    L += ["## 5. D2 place errors (a missing and an extra in the same column)", "",
          f"Pairs: {len(po)} (val {sum(1 for r in po if r['split'] == 'val')}, dev {sum(1 for r in po if r['split'] == 'dev')}). By code cause: " + ", ".join(f"{c} {n}" for c, n in Counter(r["cause"] for r in po).most_common()) + ".",
          f"Place difference of the pairs: " + ", ".join(f"{d} x{n}" for d, n in Counter(r["detail"] for r in po).most_common(6)) + ".",
          f"Pairs on ledger places (place <= -2 or >= 10): {sum(1 for r in po if 'ledger' in r['tags'].split('|'))} of {len(po)}.", ""]
    offs = [o for v in pc.values() for o in v["line_offset_sp"]]
    L += [f"Measured offset between the segmenter's lines and the ink, per pentagrama ({len(offs)}): |off| >= 0.1 sp in {100 * sum(abs(o) >= 0.1 - 1e-9 for o in offs) / len(offs):.0f}%, >= 0.2 sp in {100 * sum(abs(o) >= 0.2 - 1e-9 for o in offs) / len(offs):.0f}%, "
          f"> 0.3 sp in {100 * sum(abs(o) >= 0.3 - 1e-9 for o in offs) / len(offs):.1f}% (a head is lost to a place error when its y is within the offset of a rounding boundary: half a place = 0.25 sp).", ""]
    # concentration
    L += ["## 6. Concentration in crops", "", "| reader | split | rows | crops with a row | crops of the split | top 5 crops share | top crops (rows) |", "|---|---|---|---|---|---|---|"]
    for rd_ in ("D2", "e00c"):
        for s in SPLITS:
            c = Counter(r["crop"] for r in rows if r["reader"] == rd_ and r["split"] == s)
            n = sum(c.values())
            L.append(f"| {rd_} | {s} | {n} | {len(c)} | {sum(1 for v in pc.values() if v['split'] == s)} | {100 * sum(v for _, v in c.most_common(5)) / max(n, 1):.0f}% | " + ", ".join(f"{k.replace('__', '/')[:40]} ({v})" for k, v in c.most_common(3)) + " |")
    L.append("")
    samp = json.loads((out / "sample.json").read_text()) if (out / "sample.json").is_file() else []
    for s_ in samp:
        s_["cause"] = byid[s_["id"]]["cause"] if s_["id"] in byid else s_["cause"]
    chk = [s_ for s_ in samp if s_["id"] in eye]
    ts = [s_ for s_ in chk if eye[s_["id"]]["cause"] == "truth_wrong"]
    ch = [s_ for s_ in chk if eye[s_["id"]]["cause"] != s_["cause"]]
    L += ["## 7. Visual check of the sample", "",
          f"Sampled rows: {len(samp)} (stratified by reader x missing/extra x cause; drawings in `patches/`, 4 per `sheet-NN.png`; blue ticks = truth places of the column, orange = D2 places, "
          f"magenta box = missing, yellow cross = extra). Looked at: {len(chk)}. **Truth wrong: {len(ts)} rows ({100 * len(ts) / max(len(chk), 1):.0f}%), {len({s_['crop'] for s_ in ts})} crop(s).** "
          f"Code cause changed by eye: {len(ch)}.", ""]
    L += ["| n | reader | M/E | crop | pent. place | code cause | eye cause | note |", "|---|---|---|---|---|---|---|---|"]
    for s_ in chk:
        e = eye[s_["id"]]
        L.append(f"| {s_['n']} | {s_['reader']} | {s_['kind'][:3]} | {s_['crop']} | {s_['name']} {s_['place']} | {s_['cause']} | {e['cause']} | {e.get('note', '')} |")
    L.append("")
    (out / "summary.md").write_text("\n".join(L))
    print("\n".join(L[:70]))


def stage_round(a):
    """summary.md of a round of 3.1.4 (D2 with the place from `layer1_staff`): metrics against the audit's, remaining causes, place accuracy, time. Reads the out folder."""
    out = Path(a.out)
    rows = json.loads((out / "rows.json").read_text())
    m = json.loads((out / "metrics.json").read_text())
    base = json.loads((OUT / "metrics.json").read_text())
    sm = m["staff_module"]
    splits = [s for s in ("dev", "val") if s in m["D2"]["thr0.4"]]
    L = [f"# Round {a.round}: the place of D2's heads from the ink (`lab/ocrs/layer1_staff.py`)", "",
         f"Options: {sm['options']}. Method of the audit (`heads_audit.py`): multiset of (pentagrama, place) per crop, y filter, D2 thr 0.4, cached D2 detections; D2 dev is optimistic, val is clean. "
         f"Crops measured: {m['crops_with_truth']}; skipped (segmenter staff count differs): {len(m['skipped_staff_count'])}.", "",
         "## 1. Metrics (heads)", "", "| variant | split | truth | read | matched | P | R | F1 |", "|---|---|---|---|---|---|---|---|"]
    mr = lambda n, s, x: f"| {n} | {s} | {x['truth']} | {x['read']} | {x['matched']} | {x['precision']} | {x['recall']} | {x['f1']} |"
    for s in splits:
        L.append(mr("segmenter lines (audit baseline)", s, base["D2"]["thr0.4"][s]))
        L.append(mr("audit's ink shift (counterfactual)", s, base["D2_lines_refit_to_ink"]["thr0.4"][s]))
        L.append(mr(f"**this round**", s, m["D2"]["thr0.4"][s]))
    L += ["", "Only the pentagramas U and L:", "", "| variant | split | truth | read | matched | P | R | F1 |", "|---|---|---|---|---|---|---|---|"]
    for s in splits:
        L.append(mr("segmenter lines (audit baseline)", s, base["only_U_L_staves_thr0.4_e00c_only_crops_with_reading"]["D2"][s]))
        L.append(mr("**this round**", s, m["only_U_L_staves_thr0.4_e00c_only_crops_with_reading"]["D2"][s]))
    L += ["", "## 2. Place accuracy of matched heads", "", "Heads D2 found in the right column and pentagrama region: the share with the right (pentagrama, place) = matched / (matched + missing-extra pairs of the same column that differ in place or pentagrama).", ""]
    with open(OUT / "errors.csv") as f:  # the audit's baseline: D2 missing rows with a partner (place / pentagrama pairs)
        bpairs = Counter(r["split"] for r in csv.DictReader(f) if r["reader"] == "D2" and r["missing_extra"] == "missing" and r["partner_row"])
    for s in splits:
        x = sm[f"place_accuracy_of_matched_{s}"]
        bm = base["D2"]["thr0.4"][s]["matched"]
        L.append(f"- {s}: **{x['accuracy']}** ({x['matched']} matched, {x['place_or_pentagrama_pairs']} place/pentagrama pairs); segmenter lines: {round(bm / (bm + bpairs[s]), 4)} ({bm} matched, {bpairs[s]} pairs)")
    L += ["", f"## 3. Time", "", f"Refit + ledger + place, one thread (numpy, no torch), per crop: mean {sm['ms_per_crop_refit_and_place_one_thread']['mean']} ms, max {sm['ms_per_crop_refit_and_place_one_thread']['max']} ms ({sm['crops']} crops).", "",
          "## 4. Remaining rows by cause (missing / extra)", "", "Causes by the audit's geometry rules (`classify`), `line_offset` cannot apply any more (the lines are already refit).", "",
          "| cause | " + " | ".join(splits) + " |", "|---|" + "---|" * len(splits)]
    for c in PRIORITY:
        cells = [f"{sum(1 for r in rows if r['split'] == s and r['kind'] == 'missing' and r['cause'] == c)} / {sum(1 for r in rows if r['split'] == s and r['kind'] == 'extra' and r['cause'] == c)}" for s in splits]
        if any(x != "0 / 0" for x in cells):
            L.append(f"| {c} | " + " | ".join(cells) + " |")
    L.append("| **all** | " + " | ".join(f"{sum(1 for r in rows if r['split'] == s and r['kind'] == 'missing')} / {sum(1 for r in rows if r['split'] == s and r['kind'] == 'extra')}" for s in splits) + " |")
    L += ["", "## 5. Concentration", ""]
    for s in splits:
        c = Counter(r["crop"] for r in rows if r["split"] == s)
        L.append(f"- {s}: {sum(c.values())} rows in {len(c)} crops; top: " + ", ".join(f"{k.replace('__', '/')[:42]} ({v})" for k, v in c.most_common(4)))
    (out / "summary.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["measure", "patches", "report", "round"])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--model", default=str(D2))
    ap.add_argument("--dev", default="cpu")
    ap.add_argument("--splits", default="dev,val", help="measure stage: splits to run, e.g. dev (tune) then val (once per round)")
    ap.add_argument("--dets", default=None, help="folder of cached D2 detections (default: <out>/dets)")
    ap.add_argument("--staff", default=None, help="measure with the place from lab/ocrs/layer1_staff (D2 only); comma options: noref noslope noledger noext foreign")
    ap.add_argument("--round", default="h-r1", help="round stage: name in the title")
    ap.add_argument("--n-patch", type=int, default=60)
    ap.add_argument("--keep-sample", action="store_true", help="patches stage: redraw the rows of the existing sample.json")
    a = ap.parse_args()
    {"measure": stage_measure, "patches": stage_patches, "report": stage_report, "round": stage_round}[a.stage](a)


if __name__ == "__main__":
    main()
