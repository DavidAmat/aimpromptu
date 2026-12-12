"""Data of the Grupos detector (granular/det/grupos): labels of the real crops, labels of the synthetic set, augmented windows with every target.

Build the label cache of the real crops (train and val page groups of ``dataset/granular/splits.csv``; test crops are never read), 5 minutes at most:

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.det.grupos.data build [--jobs 5]

It writes ``/mnt/ssd2/aimpromptu/ocr/granular/det/grupos/cache/{labels.json, img.bin, ign.bin}`` (images and ignore maps as one memory map each) and
prints what was ignored. ``python -m lab.granular.det.grupos.data draw`` writes a contact sheet of the labels of some windows (``cache/draw-*.png``).

What a label is (the detector never reads these at inference):

- grupo: members (tip, base = both ends of the palo, up, left / right count of líneas gruesas, figure) and the polys of its líneas gruesas, as
  ``tiles.py`` measures them (the records of ``match/units`` of the FULL matches that became a sample);
- lone: a palo of a figura suelta (counts 0 / 0, kind lone);
- heads: the measured boxes of the heads of those records + the sure heads of the OCR of today;
- ignore image (loss weight 0): regions of failed records (``failures-units.jsonl``), records that did not become a sample (rejected by eye,
  head off its palo, ...), notas de adorno, the OCR's stems that no record explains, and the OCR's beam ink that no record's poly covers.
"""

from __future__ import annotations

import csv
import glob
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

cv2.setNumThreads(1)

SP = 24.0
STRIDE = 2  # the output grid: 12 cells per staff space
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CACHE = GRAN / "det" / "grupos" / "cache"
SYNTH = Path("/mnt/ssd2/aimpromptu/ocr/synth/set-e01-damaged")
SPLITS = Path(__file__).resolve().parents[4] / "dataset" / "granular" / "splits.csv"
NCOUNT = 5  # counts 0..4


# ------------------------------------------------------------------------------------------------------------- the cache of the real crops


def pdf_of(cid: str) -> str:
    """The PDF name of a crop id (``liszt__rhapsodies_ii__p0058__l4__c3`` -> ``liszt__rhapsodies_ii``)."""
    return re.match(r"(.*)__p\d+__l", cid).group(1)


def crop_splits() -> dict[str, str]:
    from lab.granular import tiles as t

    sp = {r["group"]: r["split"] for r in csv.DictReader(open(SPLITS))}
    out = {}
    for f in sorted(glob.glob(str(GRAN / "match" / "units" / "*.json"))):
        cid = Path(f).stem
        m = re.match(r"(.*)__p0*(\d+)__l", cid)
        out[cid] = sp.get(t.group_of(m.group(1), int(m.group(2))), "none")
    return out


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _palo(p: dict) -> dict:
    st = p["stem"]
    x0, y0, x1, y1 = p["box"]
    up = bool(st["up"])
    x = 0.5 * (x0 + x1)
    return {"tip": [x, float(y0 if up else y1)], "base": [x, float(y1 if up else y0)], "up": up, "box": [float(v) for v in p["box"]]}


def build_crop(cid: str):
    """(labels dict, grey image, ignore image) of one crop, or None when it has no usable OCR."""
    from lab.granular import tiles as t

    try:
        cr = t.Crop(cid)
    except Exception:  # noqa: BLE001
        return None
    res = t.crop_candidates(cid)
    if res["error"]:
        return None
    H, W = cr.H, cr.W
    recs = []
    for sub in ("units", "marks"):
        p = t.match_dir(sub) / f"{cid}.json"
        if p.is_file():
            recs += json.loads(p.read_text())
    recs = t.apply_silencio_labels(cid, recs)
    recs = t.normalise_records(recs) + t.texto_records(cid)
    by_id = {s["id"]: s for s in res["samples"]}
    nby = Counter()
    ign = np.zeros((H, W), np.uint8)
    info = Counter()

    def ignore(box, pad=6):
        x0, y0, x1, y1 = box
        ign[max(0, int(y0 - pad)):min(H, int(y1 + pad) + 1), max(0, int(x0 - pad)):min(W, int(x1 + pad) + 1)] = 1

    grupos, lones, heads, known_palos = [], [], [], []
    for rec in recs:
        if rec.get("match") != "full":
            continue
        cat = rec["categoria"]
        nby[cat] += 1
        if cat not in ("grupos", "figuras-sueltas", "notas-de-adorno"):
            continue
        parts = rec["parts"]
        boxes = [q["box"] for q in parts if q["label"] in ("cabeza", "palo", "linea-gruesa")]
        for q in parts:
            if q["label"] == "palo":
                known_palos.append(q["box"])
        if cat == "notas-de-adorno":
            ignore(_union(boxes), 8)
            info["ignored: nota de adorno"] += 1
            continue
        s = by_id.get(f"{cid}#{cat}-{nby[cat]}")
        if s is None:
            ignore(_union(boxes), 8)
            info[f"ignored: {cat} record that is no sample"] += 1
            continue
        ox, oy = s["tile_box"][0], s["tile_box"][1]
        meas = [[b["x0"] + ox, b["y0"] + oy, b["x1"] + ox, b["y1"] + oy] for b in s["boxes"] if b["main"] and b["label"] == "cabeza"]
        hs = []
        for q in parts:
            if q["label"] != "cabeza":
                continue
            c = (0.5 * (q["box"][0] + q["box"][2]), 0.5 * (q["box"][1] + q["box"][3]))
            best = min(meas, key=lambda m: math.hypot(0.5 * (m[0] + m[2]) - c[0], 0.5 * (m[1] + m[3]) - c[1]), default=None)
            b = best if best is not None and math.hypot(0.5 * (best[0] + best[2]) - c[0], 0.5 * (best[1] + best[3]) - c[1]) < 14 else q["box"]
            hs.append([float(v) for v in b])
        heads += hs
        palos = [_palo(q) for q in parts if q["label"] == "palo"]
        if cat == "figuras-sueltas":
            lones += palos
            continue
        cnt, fig = rec["fields"].get("counts"), rec["fields"].get("figures")
        bm = next((q for q in parts if q["label"] == "linea-gruesa"), None)
        if not cnt or not fig or len(cnt) != len(palos) or len(fig) != len(palos) or bm is None:
            ignore(_union(boxes), 8)
            info["ignored: grupo record with no counts"] += 1
            continue
        for m, c, f in zip(palos, cnt, fig):
            l, r = (int(v) for v in c.split("/"))
            m.update(left=min(l, 4), right=min(r, 4), figure=int(f))
        rare = bool(set(s.get("rasgos", [])) & {"entre-manos", "palos-arriba-y-abajo", "con-silencio", "cruza-la-barra"}) or s["subgrupo"] in ("fusas-y-semifusas", "otros") or len(palos) >= 6
        grupos.append({"id": s["id"], "sub": s["subgrupo"], "rare": rare, "members": palos, "polys": [b["points"] for b in bm["polys"]], "heads": hs})
    # failed records
    for line in open(GRAN / "match" / "failures-units.jsonl"):
        if cid in line:
            d = json.loads(line)
            if d["crop"] == cid and d.get("region"):
                ignore(d["region"], 8)
                info["ignored: failed record"] += 1
                for q in d.get("parts", []):
                    if q["label"] == "palo":
                        known_palos.append(q["box"])
    # the OCR's stems that no record explains
    for st in cr.stems:
        xs, y0, y1 = st["x"], st["y0"], st["y1"]
        ok = any(abs(0.5 * (b[0] + b[2]) - xs) <= 7 and min(b[3], y1) - max(b[1], y0) > 0.3 * min(b[3] - b[1], y1 - y0) for b in known_palos)
        if not ok:
            ignore([xs - 4, y0 - 4, xs + 4, y1 + 4], 6)
            info["ignored: OCR stem no record explains"] += 1
    # the OCR's beam ink that no poly covers
    cov = np.zeros((H, W), np.uint8)
    for g in grupos:
        for pl in g["polys"]:
            cv2.fillPoly(cov, [np.round(np.array(pl)).astype(np.int32)], 1)
    cov = cv2.dilate(cov, np.ones((9, 9), np.uint8))
    free = (cr.core & (cov == 0)).astype(np.uint8)
    if free.any():
        n, lab, stt, _ = cv2.connectedComponentsWithStats(free, connectivity=8)
        keep = np.isin(lab, [i for i in range(1, n) if stt[i, cv2.CC_STAT_AREA] >= 12])
        info["ignored: OCR beam ink (px)"] += int(keep.sum())
        ign |= cv2.dilate(keep.astype(np.uint8), np.ones((13, 13), np.uint8))
    # heads: the OCR's sure heads that no record head covers; the other OCR heads are ignored
    for h in cr.heads:
        c = (h["x"], h["y"])
        if any(abs(0.5 * (b[0] + b[2]) - c[0]) < 10 and abs(0.5 * (b[1] + b[3]) - c[1]) < 10 for b in heads):
            continue
        b = [h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2]
        if h.get("sure"):
            heads.append(b)
            info["heads: OCR sure, no record"] += 1
        else:
            ignore(b, 4)
            info["ignored: OCR head not sure"] += 1
    lab = {"id": cid, "W": W, "H": H, "grupos": grupos, "lones": lones, "heads": heads, "info": dict(info), "n_failed_heads": 0}
    return lab, cr.img, ign


def _job(cid):
    r = build_crop(cid)
    return cid, r


def build(jobs: int = 5):
    import multiprocessing as mp

    sp = crop_splits()
    cids = [c for c, s in sp.items() if s in ("train", "val")]
    CACHE.mkdir(parents=True, exist_ok=True)
    labels, off = {}, 0
    t0 = time.time()
    tot = Counter()
    with open(CACHE / "img.bin", "wb") as fi, open(CACHE / "ign.bin", "wb") as fg, mp.get_context("fork").Pool(jobs) as pool:
        for k, (cid, r) in enumerate(pool.imap(_job, cids, chunksize=4)):
            if r is None:
                tot["crop with no usable OCR"] += 1
                continue
            lab, img, ign = r
            lab["split"], lab["offset"] = sp[cid], off
            fi.write(img.tobytes())
            fg.write(ign.tobytes())
            off += img.size
            labels[cid] = lab
            tot.update(lab["info"])
            tot[f"grupos ({sp[cid]})"] += len(lab["grupos"])
            tot[f"lones ({sp[cid]})"] += len(lab["lones"])
            tot[f"heads ({sp[cid]})"] += len(lab["heads"])
            if k % 100 == 0:
                print(k, len(cids), f"{time.time() - t0:.0f}s", flush=True)
    (CACHE / "labels.json").write_text(json.dumps(labels))
    (CACHE / "build_info.json").write_text(json.dumps(dict(tot), indent=1))
    print(json.dumps(dict(tot), indent=1))


class Cache:
    """The real crops: labels + memory maps of the images and ignore maps."""

    def __init__(self, split: str | None = "train", root: Path = CACHE):
        L = json.loads((root / "labels.json").read_text())
        self.L = {k: v for k, v in L.items() if split is None or v["split"] == split}
        self.ids = sorted(self.L)
        self.img = np.memmap(root / "img.bin", np.uint8, "r")
        self.ign = np.memmap(root / "ign.bin", np.uint8, "r")

    def get(self, cid: str):
        lab = self.L[cid]
        n = lab["H"] * lab["W"]
        o = lab["offset"]
        return np.asarray(self.img[o:o + n]).reshape(lab["H"], lab["W"]), np.asarray(self.ign[o:o + n]).reshape(lab["H"], lab["W"]), lab


def real_geom(lab: dict) -> dict:
    """Geometry (crop pixels) of a label dict: tips table, heads, polys."""
    tips = []  # tipx, tipy, basex, basey, left, right, kind, prev, next
    polys, pg, rare = [], [], []
    for gi, g in enumerate(lab["grupos"]):
        base = len(tips)
        if g.get("rare"):
            rare.append(np.mean([m["tip"] for m in g["members"]], 0))
        n = len(g["members"])
        order = sorted(range(n), key=lambda i: g["members"][i]["tip"][0])
        for rank, i in enumerate(order):
            m = g["members"][i]
            prev = base + order[rank - 1] if rank > 0 else -1
            nxt = base + order[rank + 1] if rank + 1 < n else -1
            tips.append([*m["tip"], *m["base"], m["left"], m["right"], 0, prev, nxt])
        polys += g["polys"]
        pg += [gi] * len(g["polys"])
    for m in lab["lones"]:
        tips.append([*m["tip"], *m["base"], 0, 0, 1, -1, -1])
    hs = np.array([[0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]), b[2] - b[0], b[3] - b[1]] for b in lab["heads"]], np.float32).reshape(-1, 4)
    return {"tips": np.array(tips, np.float32).reshape(-1, 9), "heads": hs, "polys": [np.array(p, np.float32) for p in polys], "pgroup": pg, "rare": np.array(rare, np.float32).reshape(-1, 2)}


# ------------------------------------------------------------------------------------------------------------- the synthetic set


def beam_counts_group(tx, polys, tol=0.35 * SP):
    left = right = 0
    for p in polys:
        x0, x1 = p[:, 0].min(), p[:, 0].max()
        if not (x0 - 6 <= tx <= x1 + 6):
            continue
        left += x0 < tx - tol
        right += x1 > tx + tol
    return min(left, 4), min(right, 4)


def synth_geom(lab: dict) -> tuple[dict, list]:
    """(geometry, ignore boxes) of a label file of ``set-e01-damaged``: every stem with its tip, base, counts of ITS grupo's beams, links."""
    objs = lab["objects"]
    key = lambda a: (a["line"], a["part"], a["unit"])
    beams = [o for o in objs if o["cls"] == "beam" and o.get("poly")]
    groups: dict = {}
    for b in beams:
        g = groups.setdefault(b["grupo"], {"polys": [], "units": set()})
        g["polys"].append(np.array(b["poly"], np.float32))
        for u in b["units"]:
            g["units"].add(key(u))
    unit_group = {}
    for gid, g in groups.items():
        for u in g["units"]:
            unit_group[u] = gid
    tips = []
    members: dict = {}
    for o in objs:
        if o["cls"] != "stem" or not o.get("tip") or not o.get("ann"):
            continue
        tx, ty = o["tip"]
        x0, y0, x1, y1 = o["box"]
        by = y1 if abs(ty - y0) < abs(ty - y1) else y0
        u = key(o["ann"])
        gid = unit_group.get(u)
        if gid is None:
            tips.append([tx, ty, tx, by, 0, 0, 1, -1, -1])
        else:
            l, r = beam_counts_group(tx, groups[gid]["polys"])
            members.setdefault(gid, []).append(len(tips))
            tips.append([tx, ty, tx, by, l, r, 0, -1, -1])
    for gid, idx in members.items():
        idx.sort(key=lambda i: tips[i][0])
        for a, b in zip(idx, idx[1:]):
            tips[a][8], tips[b][7] = b, a
    hs = []
    for o in objs:
        if o["cls"].startswith("head_"):
            x0, y0, x1, y1 = o["box"]
            hs.append([o["c"][0], o["c"][1], x1 - x0, y1 - y0])
    ign = [o["box"] for o in objs if not o.get("in_truth", True) and o["cls"] in ("stem", "beam", "head_filled", "head_hollow", "head_whole", "flag")]
    geom = {"tips": np.array(tips, np.float32).reshape(-1, 9), "heads": np.array(hs, np.float32).reshape(-1, 4), "polys": [p for g in groups.values() for p in g["polys"]],
            "pgroup": [gi for gi, g in enumerate(groups.values()) for _ in g["polys"]]}
    return geom, ign


# ------------------------------------------------------------------------------------------------------------- one window with all targets


def gauss_into(hm, cx, cy, sg):
    """Max-in a gaussian around (cx, cy) in cell units (cell i covers [i, i + 1)); the centre cell is exactly 1."""
    H, W = hm.shape
    ix, iy = int(math.floor(cx)), int(math.floor(cy))
    if not (0 <= ix < W and 0 <= iy < H):
        return None
    r = int(math.ceil(3 * sg))
    x0, x1, y0, y1 = max(ix - r, 0), min(ix + r + 1, W), max(iy - r, 0), min(iy + r + 1, H)
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    g = np.exp(-(((xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2) / (2 * sg * sg)))
    g[iy - y0, ix - x0] = 1.0
    g[g < 0.01] = 0
    hm[y0:y1, x0:x1] = np.maximum(hm[y0:y1, x0:x1], g)
    return ix, iy


def depth_map(geom: dict, H: int, W: int) -> np.ndarray:
    """(H, W) long: on the cells of a grupo's líneas gruesas (its polys, one cell wider), the number of polys (levels and stubs) of that grupo that cover the
    cell's column; -1 elsewhere. The left count of a palo is this number just left of it, the right count just right of it."""
    out = np.full((H, W), -1, np.int64)
    polys, pg = geom["polys"], geom.get("pgroup") or list(range(len(geom["polys"])))
    cols = (np.arange(W) + 0.5) * STRIDE
    for g in sorted(set(pg)):
        ps = [p for p, q in zip(polys, pg) if q == g]
        cnt = np.zeros(W, np.int64)
        m = np.zeros((H, W), np.uint8)
        for p in ps:
            cnt += (cols >= p[:, 0].min() - 1) & (cols <= p[:, 0].max() + 1)
            cv2.fillPoly(m, [np.round(p / STRIDE).astype(np.int32)], 1)
        m = cv2.dilate(m, np.ones((3, 3), np.uint8)) > 0
        d = np.minimum(np.broadcast_to(cnt[None], (H, W)), 4)
        out = np.where(m, np.maximum(out, d), out)
    return out




def render(geom: dict, ign_img: np.ndarray, ph: int, pw: int):
    """Targets of a window whose geometry is already in window pixels. ``ign_img`` (ph, pw) 0/1 (full resolution).

    Returns a dict of arrays at the output grid (H2 = ph / 2): beam, palo (soft masks), head (heat), tip (heat), head_reg (4: dx, dy in spaces from the
    cell centre, w, h in spaces) + head_m, tip_reg (4: dx, dy to the tip from the cell centre, tip->base vector, in spaces) + tip_m,
    link (4: vector to the previous and to the next tip, in spaces) + link_m (2), cls (4, long: left, right, kind, depth; -1 = no label), w (the loss weight)."""
    H, W = ph // STRIDE, pw // STRIDE
    full_b = np.zeros((ph, pw), np.uint8)
    full_p = np.zeros((ph, pw), np.uint8)
    for p in geom["polys"]:
        cv2.fillPoly(full_b, [np.round(p).astype(np.int32)], 1)
    tips = geom["tips"]
    for t in tips:
        cv2.line(full_p, (int(round(t[0])), int(round(t[1]))), (int(round(t[2])), int(round(t[3]))), 1, 3)
    beam = cv2.resize(full_b.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
    palo = cv2.resize(full_p.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
    ign = cv2.resize(ign_img.astype(np.float32), (W, H), interpolation=cv2.INTER_AREA)
    w = (ign < 0.3).astype(np.float32)
    head = np.zeros((H, W), np.float32)
    tip = np.zeros((H, W), np.float32)
    head_reg = np.zeros((4, H, W), np.float32)
    head_m = np.zeros((H, W), np.float32)
    tip_reg = np.zeros((4, H, W), np.float32)
    tip_m = np.zeros((H, W), np.float32)
    link = np.zeros((4, H, W), np.float32)
    link_m = np.zeros((2, H, W), np.float32)
    cls = np.full((4, H, W), -1, np.int64)
    cls[3] = depth_map(geom, H, W)
    cls[3][w < 0.5] = -1
    for cx, cy, bw, bh in geom["heads"]:
        gx, gy = cx / STRIDE, cy / STRIDE
        c = gauss_into(head, gx, gy, max(1.0, min(bw, bh) / 16))
        if c:
            ix, iy = c
            head_reg[:, iy, ix] = ((gx - ix - 0.5) * STRIDE / SP, (gy - iy - 0.5) * STRIDE / SP, bw / SP, bh / SP)
            head_m[iy, ix] = 1
            w[iy, ix] = 1.0
    for i, (tx, ty, bx, by, l, r, kind, prev, nxt) in enumerate(tips):
        gx, gy = tx / STRIDE, ty / STRIDE
        c = gauss_into(tip, gx, gy, 1.2)
        if not c:
            continue
        ix, iy = c
        w[max(iy - 1, 0):iy + 2, max(ix - 1, 0):ix + 2] = 1.0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                jx, jy = ix + dx, iy + dy
                if not (0 <= jx < W and 0 <= jy < H):
                    continue
                cc = ((jx + 0.5) * STRIDE, (jy + 0.5) * STRIDE)
                tip_reg[:, jy, jx] = ((tx - cc[0]) / SP, (ty - cc[1]) / SP, (bx - tx) / SP, (by - ty) / SP)
                tip_m[jy, jx] = 1
                cls[:3, jy, jx] = (int(l), int(r), int(kind))
                if prev >= 0:
                    link[0:2, jy, jx] = ((tips[int(prev)][0] - tx) / SP, (tips[int(prev)][1] - ty) / SP)
                    link_m[0, jy, jx] = 1
                if nxt >= 0:
                    link[2:4, jy, jx] = ((tips[int(nxt)][0] - tx) / SP, (tips[int(nxt)][1] - ty) / SP)
                    link_m[1, jy, jx] = 1
    return {"beam": beam, "palo": palo, "head": head, "tip": tip, "head_reg": head_reg, "head_m": head_m, "tip_reg": tip_reg, "tip_m": tip_m, "link": link,
            "link_m": link_m, "cls": cls, "w": w}


def _tf(geom: dict, M: np.ndarray, s: float) -> dict:
    t = geom["tips"].copy()
    if len(t):
        for a, b in ((0, 1), (2, 3)):
            p = np.c_[t[:, a], t[:, b], np.ones(len(t))] @ M.T
            t[:, a], t[:, b] = p[:, 0], p[:, 1]
    h = geom["heads"].copy()
    if len(h):
        p = np.c_[h[:, 0], h[:, 1], np.ones(len(h))] @ M.T
        h[:, 0], h[:, 1] = p[:, 0], p[:, 1]
        h[:, 2:] *= s
    return {"tips": t, "heads": h, "polys": [(np.c_[p, np.ones(len(p))] @ M.T).astype(np.float32) for p in geom["polys"]], "pgroup": geom.get("pgroup")}


def damage(x: np.ndarray, rng) -> np.ndarray:
    """Photometric augmentation of a float image in [0, 1] (ink dark)."""
    if rng.random() < 0.4:
        x = cv2.GaussianBlur(x, (0, 0), rng.uniform(0.4, 1.5))
    r = rng.random()
    if r < 0.15:
        x = cv2.dilate(x, np.ones((2, 2), np.uint8))  # erodes the ink (dark = low)
    elif r < 0.30:
        x = cv2.erode(x, np.ones((2, 2), np.uint8))  # dilates the ink
    if rng.random() < 0.2:  # broken ink: white specks and short white strokes on the ink
        n = int(rng.integers(20, 120))
        for _ in range(n):
            px, py = int(rng.integers(x.shape[1])), int(rng.integers(x.shape[0]))
            if x[py, px] < 0.6:
                cv2.circle(x, (px, py), int(rng.integers(1, 3)), 1.0, -1)
    if rng.random() < 0.5:
        x = np.clip((x - 0.5) * rng.uniform(0.7, 1.2) + 0.5 + rng.uniform(-0.1, 0.05), 0, 1)
    if rng.random() < 0.3:
        x = np.clip(x + rng.normal(0, rng.uniform(0.01, 0.06), x.shape).astype(np.float32), 0, 1)
    if rng.random() < 0.15:  # low resolution scan
        f = rng.uniform(0.4, 0.75)
        h, w = x.shape
        x = cv2.resize(cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_LINEAR)
    return x


def window(img: np.ndarray, ign: np.ndarray, geom: dict, rng, ph: int, pw: int, aug: bool = True, focus: float = 0.75, sloppy=()):
    """One random window with its targets. Scale 0.85 to 1.15, rotation about 0.8 degrees, photometric damage."""
    ih, iw = img.shape
    s = rng.uniform(0.85, 1.15) if aug else 1.0
    ang = rng.normal(0, 1.0) if aug and rng.random() < 0.8 else 0.0
    cx, cy = iw / 2, ih / 2
    pts = np.r_[geom["tips"][:, 0:2], geom["tips"][:, 2:4], geom["heads"][:, :2]] if len(geom["tips"]) else geom["heads"][:, :2]
    rare = geom.get("rare")
    if rare is not None and len(rare) and rng.random() < 0.3:
        px, py = rare[int(rng.integers(len(rare)))]
        cx, cy = px + rng.uniform(-0.3, 0.3) * pw / s, py + rng.uniform(-0.3, 0.3) * ph / s
    elif len(pts) and rng.random() < focus:
        px, py = pts[int(rng.integers(len(pts)))]
        cx, cy = px + rng.uniform(-0.35, 0.35) * pw / s, py + rng.uniform(-0.35, 0.35) * ph / s
    else:
        cx, cy = rng.uniform(0, iw), rng.uniform(0, ih)
    M = cv2.getRotationMatrix2D((cx, cy), ang, s)
    M[0, 2] += pw / 2 - cx
    M[1, 2] += ph / 2 - cy
    x = cv2.warpAffine(img, M, (pw, ph), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=255).astype(np.float32) / 255
    ig = cv2.warpAffine(ign, M, (pw, ph), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    for b in sloppy:  # boxes (source pixels) that are ignored too
        q = np.round(np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]) @ M[:, :2].T + M[:, 2]).astype(np.int32)
        cv2.fillPoly(ig, [q], 1)
    if aug:
        x = damage(x, rng)
    T = render(_tf(geom, M, s), ig, ph, pw)
    return x, T


class Windows(__import__("torch").utils.data.Dataset):
    """Training windows: real crops (labels cache) and the synthetic set, mixed. ``n`` windows per epoch (the data is infinite: random each time)."""

    def __init__(self, cache: Cache, synth_ids: list[str], n: int, ph=448, pw=704, synth_frac=0.4, seed=0, aug=True):
        self.c, self.sy, self.n, self.ph, self.pw, self.frac, self.seed, self.aug = cache, synth_ids, n, ph, pw, synth_frac, seed, aug
        self.geoms: dict = {}
        w = np.array([max(1, sum(1 + 2 * bool(g.get("rare")) for g in cache.L[i]["grupos"])) + 0.3 * len(cache.L[i]["lones"]) for i in cache.ids], np.float64)
        self.pw_ = w / w.sum()

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        import torch

        rng = np.random.default_rng([self.seed, k, torch.initial_seed() % 100000])
        sloppy = ()
        if self.sy and rng.random() < self.frac:
            sid = self.sy[int(rng.integers(len(self.sy)))]
            img = cv2.imread(str(SYNTH / "images" / f"{sid}.png"), cv2.IMREAD_GRAYSCALE)
            geom, boxes = synth_geom(json.loads((SYNTH / "labels" / f"{sid}.json").read_text()))
            ign = np.zeros_like(img)
            sloppy = [[b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4] for b in boxes]
        else:
            cid = self.c.ids[int(rng.choice(len(self.c.ids), p=self.pw_))]
            img, ign, lab = self.c.get(cid)
            if cid not in self.geoms:
                self.geoms[cid] = real_geom(lab)
            geom = self.geoms[cid]
        x, T = window(img, ign, geom, rng, self.ph, self.pw, self.aug, sloppy=sloppy)
        out = {k: torch.from_numpy(v) for k, v in T.items()}
        out["x"] = torch.from_numpy(x[None])
        return out


def synth_split(hold: int = 300):
    ids = sorted(p.stem for p in (SYNTH / "labels").glob("*.json"))
    return ids[:-hold], ids[-hold:]


# ------------------------------------------------------------------------------------------------------------- a picture of the labels


def draw(n: int = 12, seed: int = 1):
    """Contact sheet of windows with their targets drawn on the image: beam polys blue, palo mask red, tips green with counts, heads yellow, ignore grey."""
    cache = Cache("train")
    sy, _ = synth_split()
    ds = Windows(cache, sy, n, aug=False, seed=seed)
    rows = []
    for k in range(n):
        d = ds[k]
        x = (d["x"][0].numpy() * 255).astype(np.uint8)
        im = cv2.cvtColor(x, cv2.COLOR_GRAY2BGR)
        up = lambda a: cv2.resize(a, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_NEAREST)
        bm, pm, w = up(d["beam"].numpy()), up(d["palo"].numpy()), up(d["w"].numpy())
        im[bm > 0.5] = im[bm > 0.5] * 0.5 + np.array([127, 0, 0])
        im[pm > 0.5] = im[pm > 0.5] * 0.5 + np.array([0, 0, 127])
        im[w < 0.5] = im[w < 0.5] * 0.6 + np.array([60, 60, 60])
        tm = d["tip_m"].numpy()
        cl = d["cls"].numpy()
        tp = d["tip"].numpy()
        for iy, ix in zip(*np.nonzero(tp == 1)):
            cv2.circle(im, (ix * 2 + 1, iy * 2 + 1), 5, (0, 200, 0) if cl[2, iy, ix] == 0 else (0, 160, 255), 1)
            cv2.putText(im, f"{cl[0, iy, ix]}/{cl[1, iy, ix]}", (ix * 2 - 10, iy * 2 - 8), 0, 0.5, (0, 120, 0), 1)
            nx = d["link"].numpy()[2:4, iy, ix] * SP
            if d["link_m"][1, iy, ix] > 0:
                cv2.arrowedLine(im, (ix * 2 + 1, iy * 2 + 1), (int(ix * 2 + 1 + nx[0]), int(iy * 2 + 1 + nx[1])), (0, 0, 255), 1)
        for iy, ix in zip(*np.nonzero(d["head"].numpy() == 1)):
            cv2.circle(im, (ix * 2 + 1, iy * 2 + 1), 4, (0, 220, 220), 1)
        rows.append(cv2.copyMakeBorder(im, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
    cols = 2
    sheet = np.vstack([np.hstack(rows[i:i + cols]) for i in range(0, len(rows) - cols + 1, cols)])
    p = CACHE / "draw-windows.png"
    cv2.imwrite(str(p), sheet)
    print(p)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    sys.path.insert(0, "ocr")
    if cmd == "build":
        build(int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 5)
    elif cmd == "draw":
        draw()
