# Copied from aitu-backend/ocr/lab/granular/det/grupos/predict.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Predict grupos (beamed groups) with the trained network: the granular tiles of a split, a list of crops, or images. One model load for many images.

    cd aitu-backend && PYTHONPATH=ocr CUDA_VISIBLE_DEVICES=0 .venv/bin/python -m aitu_backend.ocr.granular.det.grupos.predict --run g234 --tiles val
        # -> /mnt/ssd2/aimpromptu/ocr/granular/det/grupos/g234/val/pred/<sample id>.json  (+ timing.json)   (the tiles of the categoria grupos; --cats all for every tile)
    ... predict --run g234 --crops crops.txt --out /some/dir          # one crop id per line (images in /mnt/ssd2/aimpromptu/ocr/crops/dataset)
    ... predict --run g234 --images a.png b.png --out /some/dir       # any grey image at 24 px per staff space
    ... --device cpu --threads 4                                    # on CPU: ``taskset -c 16-31`` and at most 6 threads

Runs (weights in /mnt/ssd2/aimpromptu/ocr/models/det/grupos/<run>/): g2, g3, g4 are single models (3.1 M parameters, trained with ``train.py``: different
windows, steps and seeds); ``g234`` is the delivered model, the average of the maps of g2, g3 and g4 (``g234/ensemble.json``).

The JSON of one image is the contract of ``lab/granular/det/README.md`` section 2 (pixels of that image) plus doubt fields (``refused``, ``link``,
``counts``). Python: ``Detector(weights, device).predict(grey_image) -> dict``.

Decode: tip peaks (palo ends) -> palos (the tip and the vector to the other end) -> heads of each palo (the detected heads next to it) -> links (the tip i
joins j when i's "next" vector lands within 0.6 spaces of j and j's "previous" vector lands on i, both sides have a count > 0) -> chains = grupos ->
the líneas gruesas by ``lab/granular/grupos.py`` from the palos and the counts. Its refusal is a doubt (the score is lowered) and is repaired in two steps (``finish``): the same
try on the ink with its white gaps of up to 4 rows closed (a stem broken from its beam by the print), then the bars its own palos come out of (``palo_polys``: the beam-mask
pieces that the ink of a palo of the grupo reaches, one parallelogram each; a grupo whose palos no bar joins is cut there). Never the beams of another pentagrama in the same x range
(README section 2.1). Optional ``staffs=`` (``staffs.Staffs``, the five lines of each pentagrama): a bar inside a pentagrama where the grupo has no head is not kept; without it the palo rule alone. The score of a grupo is the lowest of the tip scores, count confidences and link scores of its members.

Round 2 (heads and long chains): the direction of a palo is checked on the palo mask (a hanging beam: the regressed base can point to the wrong side); two tips on
one stem are one palo; a weak tip (peak 0.12 to 0.25) counts only inside a chain (a faint stem between two sure ones, so the long grupos of fusas do not split);
the heads of a palo are looked for along its whole length and beyond its end when the ink of the stem runs on to the head (a long palo, a chord's far head), a lone
second tip on the stem does not steal the heads of a grupo's palo, and a head shared by two voices is shared more widely.
"""

from __future__ import annotations
from aitu_backend.ocr.weights import det as _weights  # noqa: E402

import argparse
import json
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

from . import fast as FX
from .model import GruposNet, split

FAST = True  # the compiled kernels of ``fast.py`` (the same output, byte for byte); False: the python and numpy code alone (the old decode, the oracle of the replay)
GPU_MEAN = True  # ``Detector.raw``: the members of the ensemble are summed and divided on the GPU and each map is copied to the CPU once (the same float32 adds in the same order, a true float32 division: the same bytes); False: each member's maps are copied and averaged in numpy
SP = 24.0
STRIDE = 2
WEIGHTS = _weights("grupos")
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/det/grupos")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
FIG = {1: 8, 2: 16, 3: 32, 4: 64}
SCORE_THR = 0.05  # chosen on granular val: tiles 237 of 237 right at 0.05 to 0.2 (236 at 0.3 to 0.5); whole crops 427 of 442 exact at 0.05 to 0.3 (422 at 0.5), palos-only 435 at 0.05 (434 at 0.1 to 0.2): keep the grupos at or above it


def peaks(m: np.ndarray, thr: float):
    if FAST:
        return FX.peaks(m, thr)
    t = torch.from_numpy(m)[None, None]
    pk = (t == torch.nn.functional.max_pool2d(t, 3, 1, 1)) & (t >= thr)
    ys, xs = torch.nonzero(pk[0, 0], as_tuple=True)
    return list(zip(ys.tolist(), xs.tolist()))


class Detector:
    """One model or an ensemble: ``weights`` is a path or a list of paths; the maps of the models are averaged before the decode."""

    def __init__(self, weights, device: str = "cuda"):
        self.dev = device
        ws = weights if isinstance(weights, (list, tuple)) else [weights]
        self.nets = []
        for w in ws:
            net = GruposNet().to(device)
            net.load_state_dict(torch.load(w, map_location=device))
            self.nets.append(net.eval())
        self.use_find = True

    @torch.no_grad()
    def raw(self, img: np.ndarray) -> dict:
        """The network(s) on one grey image (any size): the maps at stride 2 (numpy), cropped to the image."""
        h, w = img.shape
        H, W = -(-h // 16) * 16, -(-w // 16) * 16
        pad = np.full((H, W), 255, np.uint8)
        pad[:h, :w] = img
        x = torch.from_numpy(pad).float().div(255)[None, None].to(self.dev)
        cut = (-(-h // STRIDE), -(-w // STRIDE))
        if GPU_MEAN and self.dev == "cuda":
            return self._raw_gpu(x, cut, (h, w))
        g = lambda t: t[0, ..., :cut[0], :cut[1]].cpu().numpy()
        acc = None
        for net in self.nets:
            with torch.autocast(self.dev, dtype=torch.bfloat16, enabled=self.dev == "cuda"):
                y = net(x)
            o = split(y.float())
            r = {"beam": g(torch.sigmoid(o["beam"]))[0], "palo": g(torch.sigmoid(o["palo"]))[0], "head": g(torch.sigmoid(o["head"]))[0], "head_reg": g(o["head_reg"]),
                 "tip": g(torch.sigmoid(o["tip"]))[0], "tip_reg": g(o["tip_reg"]), "left": g(torch.softmax(o["left"], 1)), "right": g(torch.softmax(o["right"], 1)),
                 "kind": g(torch.softmax(o["kind"], 1)), "link": g(o["link"]), "depth": g(torch.softmax(o["depth"], 1))}
            acc = r if acc is None else {k: acc[k] + r[k] for k in r}
        out = {k: v / len(self.nets) for k, v in acc.items()}
        out["shape"] = (h, w)
        return out

    def _raw_gpu(self, x, cut, shape) -> dict:
        """``raw`` with the ensemble mean on the GPU: the maps of each member (sigmoid / softmax as before) are added in the member order in float32 and divided by the number of members with a true
        division (a 0-d tensor on the card as divisor: a python scalar would be multiplied by its reciprocal), then copied once."""
        g = lambda t: t[0, ..., :cut[0], :cut[1]]
        acc = None
        for net in self.nets:
            with torch.autocast(self.dev, dtype=torch.bfloat16, enabled=self.dev == "cuda"):
                y = net(x)
            o = split(y.float())
            r = {"beam": g(torch.sigmoid(o["beam"]))[0], "palo": g(torch.sigmoid(o["palo"]))[0], "head": g(torch.sigmoid(o["head"]))[0], "head_reg": g(o["head_reg"]),
                 "tip": g(torch.sigmoid(o["tip"]))[0], "tip_reg": g(o["tip_reg"]), "left": g(torch.softmax(o["left"], 1)), "right": g(torch.softmax(o["right"], 1)),
                 "kind": g(torch.softmax(o["kind"], 1)), "link": g(o["link"]), "depth": g(torch.softmax(o["depth"], 1))}
            if acc is None:
                acc = {k: v.clone() for k, v in r.items()}  # (a copy of the cropped view: the members' buffers are freed as the loop goes on)
            else:
                for k in acc:
                    acc[k] += r[k]  # in place: the same float32 sum as ``acc + r``
            del y, o, r
        n = torch.tensor(float(len(self.nets)), dtype=torch.float32, device=self.dev)
        out = {k: (v / n).cpu().numpy() for k, v in acc.items()}
        out["shape"] = shape
        return out

    def predict(self, img: np.ndarray, staffs=None, **kw) -> dict:
        """``staffs``: optional, the pentagramas of the image (``staffs.Staffs``); without them the palos alone decide which líneas gruesas belong to a grupo."""
        return decode(self.raw(img), img, find=self.use_find, staffs=staffs, **kw)


def decode(m: dict, img: np.ndarray, thr_tip: float = 0.25, thr_head: float = 0.3, find: bool = True, link_tol: float = 0.6, max_hyp: int = 24, use_depth: bool = True,
           weak_tip: float = 0.12, staffs=None, repair: bool = True) -> dict:
    h, w = m["shape"]
    # heads
    heads = []
    for iy, ix in peaks(m["head"], thr_head):
        dx, dy, bw, bh = m["head_reg"][:, iy, ix]
        cx, cy = (ix + 0.5) * STRIDE + dx * SP, (iy + 0.5) * STRIDE + dy * SP
        bw, bh = max(bw, 0.3) * SP, max(bh, 0.3) * SP
        heads.append({"box": [round(float(v), 1) for v in (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)], "score": round(float(m["head"][iy, ix]), 3), "c": (cx, cy)})
    # tips -> palos
    T = []
    weak_peaks = {(iy, ix) for iy, ix in peaks(m["tip"], min(weak_tip, thr_tip))} - {(iy, ix) for iy, ix in peaks(m["tip"], thr_tip)}
    for iy, ix in peaks(m["tip"], min(weak_tip, thr_tip)):
        dx, dy, bx, by = m["tip_reg"][:, iy, ix]
        tx, ty = (ix + 0.5) * STRIDE + dx * SP, (iy + 0.5) * STRIDE + dy * SP
        bxp, byp = tx + bx * SP, ty + by * SP
        byp = fix_direction(m, tx, ty, byp)
        lp, rp = m["left"][:, iy, ix], m["right"][:, iy, ix]
        if use_depth and "depth" in m:
            lp, rp = (fuse(lp, depth_at(m, tx, ty, bxp, byp, -1)), fuse(rp, depth_at(m, tx, ty, bxp, byp, 1)))
        T.append({"tip": np.array([tx, ty]), "base": np.array([bxp, byp]), "score": float(m["tip"][iy, ix]), "member": float(m["kind"][0, iy, ix]), "lp": lp, "rp": rp,
                  "prev": np.array(m["link"][0:2, iy, ix]) * SP, "next": np.array(m["link"][2:4, iy, ix]) * SP, "cell": (iy, ix), "weak": (iy, ix) in weak_peaks})
    # one palo is one tip: of two peaks on the same column less than a space apart (a second peak on the beam or on a second beam, or on the stem) the one
    # farther from the heads stays (the palo ends at the outer edge of the beam); equal length: the stronger
    T.sort(key=lambda t: (t["weak"], t["tip"][0]))  # the strong peaks first: a weak peak never replaces a strong one
    keep = []
    for t in T:
        dup = next((k for k in keep if abs(t["tip"][0] - k["tip"][0]) < 5 and (abs(t["tip"][1] - k["tip"][1]) < 0.9 * SP or same_stem(t, k))), None)
        if dup is None:
            keep.append(t)
        elif t["weak"]:
            continue
        else:
            lt, ld = abs(t["base"][1] - t["tip"][1]), abs(dup["base"][1] - dup["tip"][1])
            if (lt > ld) if abs(lt - ld) > 4 else (t["score"] > dup["score"]):
                keep[next(q for q, k in enumerate(keep) if k is dup)] = t
    T = keep
    T.sort(key=lambda t: t["tip"][0])
    n = len(T)
    # links: pairs (i, j), j to the right of i. The vectors are good to a few percent of their length, so the tolerance grows with it; the beam mask must be
    # continuous along the segment; a pair that skips a tip lying on the same beam is penalised.
    cand = []
    for i in range(n):
        for j in range(n):
            dxj = T[j]["tip"][0] - T[i]["tip"][0]
            if i == j or dxj < 0.5 * SP or dxj > 16 * SP:
                continue
            pr = 1 - float(T[i]["rp"][0])
            pl = 1 - float(T[j]["lp"][0])
            if pr * pl < 0.05:
                continue
            tol_i = link_tol * SP + 0.12 * np.linalg.norm(T[i]["next"])
            tol_j = link_tol * SP + 0.12 * np.linalg.norm(T[j]["prev"])
            e1 = np.linalg.norm(T[i]["tip"] + T[i]["next"] - T[j]["tip"]) / tol_i
            e2 = np.linalg.norm(T[j]["tip"] + T[j]["prev"] - T[i]["tip"]) / tol_j
            if max(e1, e2) > 3.0 or (max(e1, e2) > 2.0 and min(e1, e2) > 0.7):  # one of the two vectors may skip a weak tip: the other still lands on it
                continue
            bs = beam_support(m["beam"], T[i]["tip"], T[j]["tip"], T[i]["base"][1] - T[i]["tip"][1])
            if bs < 0.4:
                continue
            s_ = math.exp(-0.5 * (e1 * e1 + e2 * e2) / 1.5) * (0.3 + 0.7 * bs) * (pr * pl) ** 0.5
            for k in range(n):  # a tip between them, on the segment
                if k in (i, j) or not (T[i]["tip"][0] + 0.3 * SP < T[k]["tip"][0] < T[j]["tip"][0] - 0.3 * SP):
                    continue
                f = (T[k]["tip"][0] - T[i]["tip"][0]) / dxj
                yl = T[i]["tip"][1] + f * (T[j]["tip"][1] - T[i]["tip"][1])
                if abs(T[k]["tip"][1] - yl) < 0.6 * SP and T[k]["member"] > 0.5:
                    s_ *= 0.25
                    break
            cand.append((s_, i, j, s_, bs))
    cand.sort(reverse=True)
    nxt, prv, lk = {}, {}, {}
    for sc, i, j, s_, bs in cand:
        if i in nxt or j in prv or sc < 0.1:
            continue
        nxt[i], prv[j], lk[(i, j)] = j, i, (sc, bs)
    chains = []
    for i in range(n):
        if i in prv:
            continue
        c = [i]
        while c[-1] in nxt:
            c.append(nxt[c[-1]])
        if len(c) >= 2:
            chains.append(c)
    # a weak tip (peak below ``thr_tip``) counts only inside a chain (a faint stem between two sure ones); a chain begins and ends with a sure tip
    for c in chains:
        while c and T[c[0]]["weak"]:
            c.pop(0)
        while c and T[c[-1]]["weak"]:
            c.pop()
    chains = [c for c in chains if len(c) >= 2]
    # one palo is one tip: of two peaks on the same column less than a space apart (a second peak on the beam, on a second beam or on the stem) the one in a
    # grupo stays, else the stronger
    inchain = {k for c in chains for k in c}
    drop = {k for k in range(n) if T[k]["weak"] and k not in inchain}
    for i in range(n):
        for j in range(i + 1, n):
            if i in drop or j in drop:
                continue
            if abs(T[i]["tip"][0] - T[j]["tip"][0]) < 5 and (abs(T[i]["tip"][1] - T[j]["tip"][1]) < 0.9 * SP or same_stem(T[i], T[j])):
                if i in inchain and j in inchain:
                    continue
                lose = j if (i in inchain, T[i]["score"]) > (j in inchain, T[j]["score"]) else i
                drop.add(lose)
    # palos
    palos = []
    for k, t in enumerate(T):
        x = float(t["tip"][0])
        y0, y1 = sorted((float(t["tip"][1]), float(t["base"][1])))
        palos.append({"box": [round(x - 2.0, 1), round(y0, 1), round(x + 2.0, 1), round(y1, 1)], "score": round(t["score"], 3), "up": bool(t["tip"][1] < t["base"][1])})
    # palos cut by the border of the image: the palo mask has a thin tall piece with no tip (its tip is outside the image)
    pm = (m["palo"] >= 0.5).astype(np.uint8)
    nc, lab, st, _ = cv2.connectedComponentsWithStats(pm, connectivity=8)
    for i in range(1, nc):
        x0_, y0_, cw, ch, _a = st[i]
        if ch * STRIDE < 1.2 * SP or cw * STRIDE > 14 or not (y0_ == 0 or y0_ + ch >= pm.shape[0] or x0_ == 0 or x0_ + cw >= pm.shape[1]):
            continue
        xc = (x0_ + cw / 2) * STRIDE
        if any(abs(xc - float(t["tip"][0])) < 6 and min(y0_ * STRIDE + ch * STRIDE, max(t["tip"][1], t["base"][1])) - max(y0_ * STRIDE, min(t["tip"][1], t["base"][1])) > 0 for t in T):
            continue
        sc_ = float(m["palo"][lab == i].mean())
        palos.append({"box": [round(xc - 2.0, 1), float(y0_ * STRIDE), round(xc + 2.0, 1), float((y0_ + ch) * STRIDE)], "score": round(sc_, 3), "up": None, "cut": True})
    # heads: a head touches its palo (its centre half a head width away, on the side away from the tip's direction: the heads of an up palo are on its left, of a down
    # palo on its right); the best palo owns it, and another palo of the opposite direction that it touches as well too (one head with two palos: the same
    # note in two voices). A palo of a grupo wins a tie against a lone tip (a second tip on the same stem). A head farther from the palo's end than the usual
    # 14 px belongs to it when the ink of the stem runs on to the head (a long palo, a faint print).
    ext = [palo_end(m, T[k]) for k in range(n)]  # where the palo mask ends, going from the tip towards the heads
    inchain = {k for c in chains for k in c}
    tipx = [float(T[k]["tip"][0]) for k in range(n)]
    isup = [bool(T[k]["tip"][1] < T[k]["base"][1]) for k in range(n)]
    span = []
    for k in range(n):
        ys_ = (float(T[k]["tip"][1]), float(T[k]["base"][1]), ext[k])
        span.append((min(ys_), max(ys_)))

    def head_cost(hd, k, reach=3.0, lo=0.3, ink=0.6):
        dx = tipx[k] - hd["c"][0]  # > 0: the palo is on the right of the head
        hw = (hd["box"][2] - hd["box"][0]) / 2
        if not (lo * hw <= abs(dx) <= hw + 6):
            return None
        ylo, yhi = span[k]
        cy_ = hd["c"][1]
        gap = 0.0
        if not (ylo - 14 <= cy_ <= yhi + 14):
            if isup[k] and cy_ > yhi + 14 and cy_ - yhi <= reach * SP:  # the heads of an up palo are below its end
                a_, b_ = yhi, cy_ - (hd["box"][3] - hd["box"][1]) / 2
            elif not isup[k] and cy_ < ylo - 14 and ylo - cy_ <= reach * SP:
                a_, b_ = cy_ + (hd["box"][3] - hd["box"][1]) / 2, ylo
            else:
                return None
            if ink_run(img, stem_col(img, tipx[k], yhi if isup[k] else ylo, isup[k]), a_, b_) < ink:
                return None
            gap = abs(cy_ - (yhi if isup[k] else ylo)) / SP
        wrong_side = (dx < 0) if isup[k] else (dx > 0)  # an up palo has its head on its left
        return abs(abs(dx) - hw) + (6 if wrong_side else 0) + (0 if k in inchain else 2.5) + 2.0 * gap

    mine = {k: [] for k in range(n)}
    for hi, hd in enumerate(heads):
        costs = []
        for bridge in (0.0, 3.0):  # a head that touches the span of some palo is not bridged to another palo by ink (a second interval between two voices)
            for k in range(n):
                if k in drop:
                    continue
                c = head_cost(hd, k, reach=bridge)
                if c is not None:
                    costs.append((c, k, isup[k]))
            if costs:
                break
        if not costs:
            continue
        costs.sort()
        mine[costs[0][1]].append(hi)
        for c, k, up in costs[1:]:
            inside = span[k][0] - 4 <= hd["c"][1] <= span[k][1] + 4
            on_end = span[k][0] - 14 <= hd["c"][1] <= span[k][1] + 14  # a shared head touches the palo's span: no stem-ink bridge
            if up != costs[0][2] and on_end and (c <= 3.5 or (c <= 7.0 and inside)):
                mine[k].append(hi)
    for k in range(n):  # the heads of a chord stack up beyond the end of the palo's regressed base: follow them, a step (half a space) at a time
        if k in drop:
            continue
        t = T[k]
        up = isup[k]
        have = {hi for k2 in mine for hi in mine[k2]}
        for _ in range(8):
            cys = [heads[hi]["c"][1] for hi in mine[k]]
            if not cys:
                break
            far = max(cys) if up else min(cys)
            nxt_ = []
            for hi, hd in enumerate(heads):
                if hi in mine[k] or hi in have:
                    continue
                d_ = (hd["c"][1] - far) if up else (far - hd["c"][1])
                w_ = hd["box"][2] - hd["box"][0]
                if not (0 < d_ <= 27 and 0.5 * w_ / 2 <= abs(float(t["tip"][0]) - hd["c"][0]) <= w_ / 2 + 6):
                    continue
                if d_ > 16 and ink_run(img, stem_col(img, float(t["tip"][0]), far, up), far, hd["c"][1]) < 0.85:
                    continue
                nxt_.append(hi)
            if not nxt_:
                break
            mine[k] += nxt_
            have |= set(nxt_)
    # a member of a grupo with no head is always suspect: take the one head that nobody owns within 3 spaces beyond the end of its palo (no ink needed: faint print)
    owned_ = {hi for k2 in mine for hi in mine[k2]}
    for c in chains:
        for k in c:
            if mine[k]:
                continue
            best = None
            for hi, hd in enumerate(heads):
                if hi in owned_:
                    continue
                hw_ = (hd["box"][2] - hd["box"][0]) / 2
                if not (0.2 * hw_ <= abs(tipx[k] - hd["c"][0]) <= hw_ + 8):
                    continue
                beyond = (hd["c"][1] - span[k][1]) if isup[k] else (span[k][0] - hd["c"][1])  # > 0: past the end of the palo, on the side of the heads
                if -14 <= beyond <= 3 * SP and (best is None or abs(beyond) < best[0]):
                    best = (abs(beyond), hi)
            if best:
                mine[k].append(best[1])
                owned_.add(best[1])
    for k in range(n):  # the palo ends at the centre of its farthest head (a chord's palo runs through all its heads)
        if mine[k]:
            cys = [heads[hi]["c"][1] for hi in mine[k]]
            far = max(cys) if T[k]["tip"][1] < T[k]["base"][1] else min(cys)
            if abs(far - T[k]["base"][1]) < 3 * SP:
                T[k]["base"][1] = far = float(far)
                b = palos[k]["box"]
                palos[k]["box"] = [b[0], round(min(float(T[k]["tip"][1]), far), 1), b[2], round(max(float(T[k]["tip"][1]), far), 1)]
    grupos = []
    for c in chains:
        mem = []
        for pos, k in enumerate(c):
            t = T[k]
            l = int(np.argmax(t["lp"][1:]) + 1) if pos > 0 else int(np.argmax(t["lp"]))
            r = int(np.argmax(t["rp"][1:]) + 1) if pos < len(c) - 1 else int(np.argmax(t["rp"]))
            cf = float(min(t["lp"][l], t["rp"][r]))
            up = bool(t["tip"][1] < t["base"][1])
            hb = [heads[hi]["box"] for hi in mine[k]]
            mem.append({"k": k, "left": l, "right": r, "conf": cf, "up": up, "heads": hb, "score": t["score"] * t["member"]})
        # a heat peak of 0.4 is a sure tip (focal loss: the peaks of true tips are 0.5 to 0.9); the counts and the links are probabilities
        sc = min(min(1.0, min(mm["score"] for mm in mem) / 0.4), min(mm["conf"] for mm in mem))
        sc = min([sc] + [lk[(a, b)][0] for a, b in zip(c, c[1:])])
        g = {"idx": c, "members": mem, "score": sc, "refused": "",
             "parts": {"tip": min(mm["score"] for mm in mem), "link": min(lk[(a, b)][0] for a, b in zip(c, c[1:])), "beam": min(lk[(a, b)][1] for a, b in zip(c, c[1:]))}}
        grupos.append(g)
    out = finish(grupos, palos, T, heads, m, img, find, max_hyp, staffs, repair)
    out["palos"] = [p for k, p in enumerate(palos) if k not in drop]
    return out


def palo_end(m, t, gap: int = 2) -> float:
    """The y where the palo mask ends, walking from the tip of ``t`` towards its base along the palo's column (a gap of ``gap`` cells is crossed)."""
    pm = m["palo"]
    H, W = pm.shape
    cx = int(t["tip"][0] / STRIDE)
    cols = slice(max(cx - 1, 0), min(cx + 2, W))
    step = 1 if t["base"][1] > t["tip"][1] else -1
    y = int(t["tip"][1] / STRIDE)
    if FAST and pm.dtype == np.float32 and max(cx - 1, 0) < min(cx + 2, W):  # (an empty slice raises below: the python code keeps doing so)
        last = FX.walk(pm, max(cx - 1, 0), min(cx + 2, W), y, y, step, gap, np.float32(0.3))
        return float((last + 0.5) * STRIDE)
    last, miss = y, 0
    while 0 <= y < H:
        if pm[y, cols].max() >= 0.3:
            last, miss = y, 0
        else:
            miss += 1
            if miss > gap:
                break
        y += step
    return float((last + (0.5 if step > 0 else 0.5)) * STRIDE)


def same_stem(a, b) -> bool:
    """Two tips on one stem: same direction and their palos (tip to base) overlap by more than half of the shorter."""
    ya, yb = sorted((a["tip"][1], a["base"][1])), sorted((b["tip"][1], b["base"][1]))
    if (a["tip"][1] < a["base"][1]) != (b["tip"][1] < b["base"][1]):
        return False
    ov = min(ya[1], yb[1]) - max(ya[0], yb[0])
    return ov > 0.5 * max(min(ya[1] - ya[0], yb[1] - yb[0]), 1.0)


def stem_run(m, x: float, y: float, sign: float, gap: int = 2) -> float:
    """Length in px of the palo mask walking from (x, y) in the direction ``sign`` (+1 down, -1 up) along the column; a gap of ``gap`` cells is crossed."""
    pm = m["palo"]
    H, W = pm.shape
    cx = int(x / STRIDE)
    cols = slice(max(cx - 1, 0), min(cx + 2, W))
    yy = int(y / STRIDE)
    last, miss, step = yy, 0, int(sign)
    yy += step * 2  # the tip cell itself lies on the beam
    if FAST and pm.dtype == np.float32 and max(cx - 1, 0) < min(cx + 2, W):
        last = FX.walk(pm, max(cx - 1, 0), min(cx + 2, W), yy, last, step, gap, np.float32(0.3))
        return abs(last - int(y / STRIDE)) * STRIDE
    while 0 <= yy < H:
        if pm[yy, cols].max() >= 0.3:
            last, miss = yy, 0
        else:
            miss += 1
            if miss > gap:
                break
        yy += step
    return abs(last - int(y / STRIDE)) * STRIDE


def fix_direction(m, tx: float, ty: float, by: float) -> float:
    """The regressed base of a tip points to the wrong side (the stem hangs on the other side of the beam): the palo mask tells. Returns the base y."""
    sign = 1.0 if by > ty else -1.0
    fwd = stem_run(m, tx, ty, sign)  # a hanging beam is itself a palo-mask run of up to a space
    if fwd > 1.5 * SP:
        return by
    back = stem_run(m, tx, ty, -sign)
    if back >= fwd + SP and back >= 1.5 * SP:
        return ty - sign * back
    return by


def stem_col(img: np.ndarray, x: float, y_end: float, up: bool, thr: int = 140) -> float:
    """The column of the stem near the regressed x (a few px off): the darkest single column over the 30 px of the palo next to its end ``y_end`` (the heads' side)."""
    H, W = img.shape
    ya, yb = (y_end - 30, y_end) if up else (y_end, y_end + 30)
    ya, yb = max(int(ya), 0), min(int(yb), H)
    cols = range(max(int(x) - 4, 0), min(int(x) + 5, W))
    if yb - ya < 2:
        return x
    sc = [(float((img[ya:yb, c] < thr).mean()), -abs(c - x), c) for c in cols]
    return float(max(sc)[2])


def ink_run(img: np.ndarray, x: float, ya: float, yb: float, thr: int = 140) -> float:
    """Fraction of the rows between ya and yb where the ink is dark in the column of x (1 px either side): a stem is one continuous line between a palo's end and its head."""
    H, W = img.shape
    ya, yb = int(round(min(ya, yb))), int(round(max(ya, yb)))
    ya, yb = max(ya, 0), min(yb, H)
    x0, x1 = max(int(x) - 1, 0), min(int(x) + 2, W)
    if yb - ya < 1 or x1 <= x0:
        return 1.0
    return float((img[ya:yb, x0:x1].min(1) < thr).mean())


def depth_at(m, tx, ty, bx, by, side, reach=9.0, depth=2.3 * SP):
    """The distribution of the count on one side of a palo from the depth map: the cells of the beam mask just beside the palo (``reach`` px), from the tip
    to ``depth`` px towards the heads. None when the beam mask is not there (the grupo ends at this palo)."""
    dm, bm = m["depth"], m["beam"]
    H, W = bm.shape
    sgn = 1.0 if by > ty else -1.0
    cx = int((tx + side * reach) / STRIDE)
    x0, x1 = max(cx - 1, 0), min(cx + 2, W)
    y0, y1 = sorted((int(ty / STRIDE), int((ty + sgn * depth) / STRIDE)))
    y0, y1 = max(y0 - 1, 0), min(y1 + 1, H)
    if x1 <= x0 or y1 <= y0:
        return None
    sel = bm[y0:y1, x0:x1] >= 0.5
    if sel.sum() < 2:
        return None
    return dm[:, y0:y1, x0:x1][:, sel].mean(1)


def fuse(p, q):
    """The count distribution of the tip and the one of the depth map: the normalised geometric mean (the tip's alone when the depth map has no beam there)."""
    if q is None:
        return p
    r = np.sqrt(np.maximum(p, 1e-6) * np.maximum(q, 1e-6))
    return r / r.sum()


def count_hypotheses(g, T, limit):
    """The (left, right) counts of the members of a grupo, most probable first (best-first over the product of the per-count distributions), at most ``limit``;
    a side that is linked to a neighbour has at least one beam. Yields (list of (left, right), log probability)."""
    import heapq

    slots = []
    n = len(g["idx"])
    for pos, k in enumerate(g["idx"]):
        for side, key in (("l", "lp"), ("r", "rp")):
            p = T[k][key]
            lo = 1 if (side == "l" and pos > 0) or (side == "r" and pos < n - 1) else 0
            cl = [c for c in np.argsort(-p) if c >= lo]
            slots.append([(int(c), float(math.log(max(p[c], 2e-3)))) for c in cl])
    start = (0,) * len(slots)
    heap = [(-sum(sl[0][1] for sl in slots), start)]
    seen = {start}
    out = 0
    while heap and out < limit:
        nl, idx = heapq.heappop(heap)
        out += 1
        vals = [slots[i][j][0] for i, j in enumerate(idx)]
        yield [(vals[2 * q], vals[2 * q + 1]) for q in range(n)], -nl
        for i in range(len(slots)):
            if idx[i] + 1 < len(slots[i]):
                nid = idx[:i] + (idx[i] + 1,) + idx[i + 1:]
                if nid not in seen:
                    seen.add(nid)
                    heapq.heappush(heap, (-(-nl + slots[i][idx[i] + 1][1] - slots[i][idx[i]][1]), nid))


def beam_support(beam: np.ndarray, a, b, stem_len) -> float:
    """Mean beam probability along the segment from tip a to tip b, looking up to 8 px towards the heads (the tips lie on the beam's outer edge)."""
    H, W = beam.shape
    n = max(int(abs(b[0] - a[0]) / STRIDE), 2)
    best = 0.0
    sgn = 1.0 if stem_len > 0 else -1.0  # towards the base (the heads)
    for off in (0, 3, 6, 9):
        xs = np.linspace(a[0], b[0], n) / STRIDE
        ys = (np.linspace(a[1], b[1], n) + sgn * off) / STRIDE
        xi, yi = np.clip(xs.astype(int), 0, W - 1), np.clip(ys.astype(int), 0, H - 1)
        best = max(best, float(beam[yi, xi].mean()))
    return best


CLOSE_ROWS = 5  # px (odd: an even kernel shifts the result): the second try of ``find_grupo`` reads the ink with its white gaps of up to 4 rows closed (a print break between a stem and its beam, two bars 1 to 3 px apart)
EXT = 20  # px: a bar of the fallback may go on this far past the first and the last palo that touch it (the dataset's rule: 0.75 spaces)
STUB = 2.0 * SP  # px: the longest piece that hangs from one palo


def _closed(img: np.ndarray, rows: int = CLOSE_ROWS) -> np.ndarray:
    """The grey image with the white gaps of up to ``rows - 1`` rows closed (a grey opening with a column removes the bright features thinner than ``rows``)."""
    return cv2.morphologyEx(img, cv2.MORPH_OPEN, np.ones((rows, 1), np.uint8))


MAX_LEVEL = 4  # the most líneas gruesas a side can have (64ths)


def find_raised(GR, bi, members, ink=None):
    """``GR.find_grupo`` with the counts, and where the ink shows more bars between two neighbours than the counts say (the refusal "levels: N bands for n", N > n, N <= 4) and the net has N on
    one side of that pair (the palo on the left has right = N or the palo on the right has left = N) the other side raised to N; then once more, until no pair is left.
    Both sides below N (two grupos stacked, a slur beside the pack) are not touched: the ink alone is not believed against both counts.
    A count taken from the net can be one low for a whole pair (the first palo of a long grupo of 64ths, 0/3 with 4 bars printed), the ink between two palos cannot be. Only an accepted
    result counts (all pairs agree with the ink, the hard rule of ``det/README.md`` section 2.1 holds). -> (the result of ``find_grupo``, members with the counts that were accepted
    or tried last, the list of (member position, side) raised). ``ink``: a dict that gets {(member position, side): the ink's count} for every raise, also when no result is accepted in the end (a
    grupo whose palo is broken by the print is refused whatever the counts: the bars that were counted stay as the best count)."""
    raised = []
    ms = list(members)
    for _ in range(len(ms)):
        r = GR.find_grupo(bi, ms)
        if r.ok or getattr(r, "more", None) is None:
            break
        k, N, n = r.more
        if not (n < N <= MAX_LEVEL):
            break
        a, b = ms[k], ms[k + 1]
        if max(a.right, b.left) != N:  # the net and the ink must agree on one side of the pair: the net has N on the palo's other side, so only this side of the pair is one low
            break
        na, nb = (max(a.right, N), max(b.left, N))
        if (na, nb) == (a.right, b.left):
            break
        if na != a.right:
            raised.append((k, "right"))
        if nb != b.left:
            raised.append((k + 1, "left"))
        if ink is not None:
            ink[(k, "right")], ink[(k + 1, "left")] = max(N, ink.get((k, "right"), 0)), max(N, ink.get((k + 1, "left"), 0))
        ms[k], ms[k + 1] = GR.Member(a.box, a.up, a.y_edge, a.left, na), GR.Member(b.box, b.up, b.y_edge, nb, b.right)
    return r, ms, raised


def _search(GR, bi, g, ms, T, palos, max_hyp):
    """The count hypotheses of a grupo, most probable first, against the ink ``bi`` with ``find_grupo`` (and ``find_raised``): (polys, red, pbox, refused, hypothesis number).
    On success the members' counts are those of the hypothesis that agreed with the ink; ``mm["raised"]`` lists the sides whose count the ink raised."""
    polys, red, refused, pbox, hyp = [], None, "", {}, 0
    tried = 0
    first_reason = ""
    for h_, lp in count_hypotheses(g, T, max_hyp):
        for mm, (l, r) in zip(ms, h_):
            mm["left"], mm["right"] = l, r
        members = [GR.Member(tuple(int(round(v)) for v in palos[mm["k"]]["box"]), mm["up"], int(round(mm["y_edge"])), mm["left"], mm["right"]) for mm in ms]
        tried += 1
        raised = []
        try:
            r, members, raised = find_raised(GR, bi, members, g.setdefault("ink", {}))
        except Exception as e:  # noqa: BLE001
            r = None
            refused = f"error: {type(e).__name__}"
        if r is not None and r.ok:
            for pos, (mm, q) in enumerate(zip(ms, members)):
                mm["left"], mm["right"] = q.left, q.right
                mm["raised"] = [s_ for k_, s_ in raised if k_ == pos]
            polys = [{"level": b.level, "stub": bool(b.stub), "points": [[round(float(x), 1), round(float(y), 1)] for x, y in b.poly]} for b in r.bars]
            red = [float(v) for v in r.red]
            pbox = {mm["k"]: [float(v) for v in pb] for mm, pb in zip(ms, r.palos)}
            return polys, red, pbox, "", tried
        if tried == 1:
            first_reason = r.reason if r is not None else refused
        refused = first_reason
    return polys, red, pbox, refused, hyp


def _beam_full(m: dict) -> np.ndarray:
    """The beam mask at the pixels of the image (uint8)."""
    h, w = m["shape"]
    b = cv2.resize(m["beam"], (m["beam"].shape[1] * STRIDE, m["beam"].shape[0] * STRIDE), interpolation=cv2.INTER_LINEAR)
    return (b[:h, :w] >= 0.5).astype(np.uint8)


def _fit_edge(x: np.ndarray, y: np.ndarray, tol: float = 1.6):
    """A straight line through the points (robust: it drops what lies more than ``tol`` px off, four rounds); None when too few points agree."""
    keep = np.ones(len(x), bool)
    f = None
    for _ in range(4):
        if keep.sum() < 6 or np.ptp(x[keep]) < 6:
            return None
        f = np.polyfit(x[keep], y[keep], 1)
        keep = np.abs(y - np.polyval(f, x)) <= tol
    return f if keep.sum() >= max(6, 0.5 * len(x)) else None


def palo_polys(bm: np.ndarray, ms: list, T, head_st=None, staffs=None) -> list:
    """The líneas gruesas of a grupo from its own palos (the fallback when ``find_grupo`` refuses): [(set of member positions it joins, poly dict)].

    A bar belongs to the grupo only when a palo of it comes out of it: the beam mask (``bm``, at the pixels of the image) between the first and the last palo (``EXT`` px more
    at the ends) is cut into connected pieces; a piece is kept when the ink of some palo reaches it (the 7 px band of the palo, from 6 px outside its tip to 3.6 spaces towards its
    heads), and it is a bar when two or more palos reach it or a stub (one palo, at most ``STUB`` px wide). With ``staffs``: a piece that lies inside the five lines of a pentagrama
    where no head of the grupo is, is not kept. Each piece becomes one parallelogram with vertical sides (its top and its bottom edge fitted on its own ink, as ``grupos.py`` does): one
    per bar, or one for a whole merged pack of bars."""
    H, W = bm.shape
    xs = [float(T[mm["k"]]["tip"][0]) for mm in ms]
    xa, xb = max(int(min(xs)) - 3 - EXT, 0), min(int(max(xs)) + 4 + EXT, W)
    if xb - xa < 4:
        return []
    n, lab, st, cen = cv2.connectedComponentsWithStats(bm[:, xa:xb], connectivity=8)
    touch = []
    for mm, x in zip(ms, xs):
        t = T[mm["k"]]
        ty, by = float(t["tip"][1]), float(t["base"][1])
        up = ty < by
        depth = min(abs(by - ty), 3.6 * SP)
        ya, yb = (ty - 6, ty + depth) if up else (ty - depth, ty + 6)
        c0 = int(round(x - xa))
        reg = lab[max(int(ya), 0):max(int(yb), 0) + 1, max(c0 - 3, 0):max(c0 + 4, 0)]
        touch.append({int(l) for l in np.unique(reg) if l > 0 and st[l, cv2.CC_STAT_AREA] >= 30})
    hs = set()
    if staffs is not None and head_st is not None:
        for mm in ms:
            hs |= {s for s in head_st(mm["heads"]) if s is not None}
    out = []
    for l in sorted(set().union(*touch) if touch else set()):
        own = [i for i in range(len(ms)) if l in touch[i]]
        x0c, y0c, wc, hc = (int(v) for v in st[l, :4])
        if len(own) == 1 and wc > STUB:
            continue
        if hs:
            bad = [s for s in staffs.inside(xa + cen[l][0], cen[l][1]) if s not in hs]
            if bad:
                continue
        ox0, ox1 = min(xs[i] for i in own) - 2, max(xs[i] for i in own) + 2  # the palo boxes (4 px wide)
        ext = EXT if len(own) > 1 else STUB
        xl, xr = ox0 - min(ext, max(0.0, ox0 - (xa + x0c))), ox1 + min(ext, max(0.0, xa + x0c + wc - ox1))
        if xr - xl < 4:
            continue
        sub = lab[:, int(xl) - xa:int(xr) - xa] == l
        cols = np.flatnonzero(sub.any(0))
        if cols.size < 4:
            continue
        top = np.argmax(sub, 0)[cols].astype(float)
        bot = (H - np.argmax(sub[::-1], 0))[cols].astype(float)
        xx = cols + int(xl) + 0.5
        ft, fb = _fit_edge(xx, top), _fit_edge(xx, bot)
        if ft is None or fb is None:
            pts = (np.column_stack(np.nonzero(sub)[::-1]) + [int(xl), 0]).astype(np.float32)
            box = cv2.boxPoints(cv2.minAreaRect(pts))
            pts4 = [[round(float(x), 1), round(float(y), 1)] for x, y in box]
        else:
            pts4 = [[xl, float(np.polyval(ft, xl))], [xr, float(np.polyval(ft, xr))], [xr, float(np.polyval(fb, xr))], [xl, float(np.polyval(fb, xl))]]
            pts4 = [[round(float(x), 1), round(float(y), 1)] for x, y in pts4]
        out.append((set(own), {"level": 0, "stub": len(own) == 1, "points": pts4}))
    # the level of a bar: its rank from the tips of its palos inwards
    for q, (own, p) in enumerate(out):
        cy = float(np.mean([pt[1] for pt in p["points"]]))
        d = np.mean([abs(cy - float(T[ms[i]["k"]]["tip"][1])) for i in own])
        p["_d"] = float(d)
    for q, (own, p) in enumerate(out):
        p["level"] = 1 + sum(1 for o2, p2 in out if o2 & own and p2["_d"] < p["_d"] - 4)
    for own, p in out:
        del p["_d"]
    return out


def split_by_polys(n_members: int, bars: list) -> list:
    """The groups of member positions that are joined by a bar they share (a bar touched by two palos joins them): [[positions]] with two or more members, left to right."""
    par = list(range(n_members))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    for own, _ in bars:
        o = sorted(own)
        for a, b in zip(o, o[1:]):
            par[find(a)] = find(b)
    groups = {}
    for i in range(n_members):
        groups.setdefault(find(i), []).append(i)
    return [sorted(v) for v in groups.values() if len(v) >= 2 and any(len(o) >= 2 and o & set(v) for o, _ in bars)]


def finish(grupos, palos, T, heads, m, img, find, max_hyp=24, staffs=None, repair=True):
    """The grupos of the decode with their polys. ``repair``: a grupo that ``find_grupo`` refuses is tried again on the ink with its small white gaps closed, and then gets the líneas gruesas
    its own palos come out of (``palo_polys``; a grupo whose palos are not joined by one bar is cut where they are not); without it (the old decode) the polys are the beam mask between
    the first and the last palo, whatever the height. ``staffs``: the optional pentagramas (``staffs.Staffs``)."""
    from aitu_backend.ocr.granular import grupos as GR

    if FAST:
        GR = FX.GRF
    bi = GR.image(img) if find and grupos else None
    lazy = {}

    def head_st(hb):
        return [staffs.of_point(0.5 * (h[0] + h[2]), 0.5 * (h[1] + h[3])) for h in hb]

    out = []
    for g in grupos:
        ms = []
        for mm in g["members"]:
            t, p = T[mm["k"]], palos[mm["k"]]
            hb = mm["heads"]
            up = mm["up"]
            if hb:
                y_edge = min(b[1] for b in hb) if up else max(b[3] for b in hb)
            else:
                y_edge = float(t["base"][1])
            mm["y_edge"] = y_edge
            ms.append(mm)
        polys, red, refused, pbox = [], None, "", {}
        if find:
            polys, red, pbox, refused, hyp = _search(GR, bi, g, ms, T, palos, max_hyp)
            if polys:
                g["hyp"] = hyp
            elif repair:
                if "closed" not in lazy:
                    lazy["closed"] = GR.BeamImage(_closed(img)) if not FAST else FX.beam_image(_closed(img))
                polys, red, pbox, _r, hyp = _search(GR, lazy["closed"], g, ms, T, palos, max_hyp)
                if polys:
                    g["hyp"], g["repaired"] = hyp, "closed"
                    refused = ""
            if not polys:  # no hypothesis agrees with the ink: keep the most probable counts
                hyp_, lp = next(count_hypotheses(g, T, 1))
                for mm, (l, r) in zip(ms, hyp_):
                    mm["left"], mm["right"] = l, r
                for (pos, side), N in g.get("ink", {}).items():  # the bars the ink showed between two palos (find_raised): never fewer than those
                    if ms[pos][side] < N:
                        ms[pos][side] = N
                        ms[pos].setdefault("raised", []).append(side)
                g["raised"] = [[pos, side] for pos, mm in enumerate(ms) for side in mm.get("raised", ())]
            else:
                for mm in ms:
                    t = T[mm["k"]]
                    lc, rc = float(t["lp"][mm["left"]]), float(t["rp"][mm["right"]])
                    if "left" in mm.get("raised", ()):  # the ink counted it, the net did not: the count is as sure as the ink
                        lc = max(lc, 0.5)
                    if "right" in mm.get("raised", ()):
                        rc = max(rc, 0.5)
                    mm["conf"] = min(lc, rc)
                g["score"] = min([g["score"]] + [mm["conf"] for mm in ms])
                g["raised"] = [[pos, side] for pos, mm in enumerate(ms) for side in mm.get("raised", ())]
        units = [(ms, polys, red, pbox)]
        if not polys:
            if repair:
                if "bm" not in lazy:
                    lazy["bm"] = _beam_full(m)
                bars = palo_polys(lazy["bm"], ms, T, head_st if staffs is not None else None, staffs)
                units = []
                for pos in split_by_polys(len(ms), bars):
                    ps = set(pos)
                    units.append(([ms[i] for i in pos], [p for own, p in bars if own & ps], None, {}))
                g["cut"] = len(units) != 1 or len(units[0][0]) != len(ms)
            else:
                polys = polys_from_mask(m["beam"], [T[mm["k"]]["tip"][0] for mm in ms])
                units = [(ms, polys, red, pbox)]
            if refused:
                g["score"] = g["score"] * 0.8
        for ms_, polys_, red_, pbox_ in units:
            members = []
            for mm in ms_:
                p = palos[mm["k"]]
                box = pbox_.get(mm["k"], p["box"])
                if box[3] <= 0 or box[1] >= m["shape"][0] or box[2] <= 0 or box[0] >= m["shape"][1]:  # a palo that find_grupo put outside the image (a grupo cut by its border)
                    box = p["box"]
                mx = max(mm["left"], mm["right"])
                members.append({"palo": [round(v, 1) for v in box], "tip": [round(float(T[mm["k"]]["tip"][0]), 1), round(float(T[mm["k"]]["tip"][1]), 1)], "up": mm["up"], "heads": mm["heads"],
                                "left": mm["left"], "right": mm["right"], "figure": FIG.get(mx, 8), "score": round(float(min(mm["score"], mm["conf"])), 3)})
            allb = [b for q in members for b in (q["palo"], *q["heads"])]
            if red_ is not None:
                allb.append(red_)
            for pl in polys_:
                xs_ = [pt[0] for pt in pl["points"]]
                ys_ = [pt[1] for pt in pl["points"]]
                allb.append([min(xs_), min(ys_), max(xs_), max(ys_)])
            box = [round(min(b[0] for b in allb), 1), round(min(b[1] for b in allb), 1), round(max(b[2] for b in allb), 1), round(max(b[3] for b in allb), 1)]
            parts = dict(g["parts"])
            parts["count"] = min(mm["conf"] for mm in ms_)
            rec = {"score": round(float(max(g["score"], 0.0) ** 0.5), 3), "box": box, "members": members, "polys": polys_, "refused": refused, "hyp": g.get("hyp", 0),
                   "parts": {k: round(float(v), 3) for k, v in parts.items()}}
            if g.get("repaired"):
                rec["repaired"] = g["repaired"]
            if g.get("raised") and not g.get("cut"):
                rec["raised"] = g["raised"]  # [member position, side]: the ink showed one more bar between two palos than the net's count
            if g.get("cut"):
                rec["cut"] = True
            out.append(rec)
    return {"grupos": out, "cabezas": [{"box": hd["box"], "score": hd["score"]} for hd in heads], "palos": palos}


def polys_from_mask(beam: np.ndarray, xs) -> list:
    """Fallback polys: the rotated rectangle of the beam-mask component(s) between the first and the last palo."""
    x0, x1 = min(xs) / STRIDE, max(xs) / STRIDE
    sub = (beam >= 0.5).astype(np.uint8)
    sub[:, :max(int(x0) - 2, 0)] = 0
    sub[:, int(x1) + 3:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    out = []
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < 20:
            continue
        pts = np.column_stack(np.nonzero(lab == i)[::-1]).astype(np.float32)
        box = cv2.boxPoints(cv2.minAreaRect(pts)) * STRIDE
        out.append({"level": 1, "stub": False, "points": [[round(float(x), 1), round(float(y), 1)] for x, y in box]})
    return out


# ------------------------------------------------------------------------------------------------------------- the command line


def weights_of(run: str, explicit=None):
    """The weights of a run name: ``models/det/grupos/<run>/last.pt``; a run folder with an ``ensemble.json`` (a list of run names) is an ensemble; ``g2,g3`` too."""
    if explicit:
        return explicit
    names = run.split(",")
    if len(names) == 1 and (WEIGHTS / run / "ensemble.json").is_file():
        names = json.loads((WEIGHTS / run / "ensemble.json").read_text())
    return [WEIGHTS / n / "last.pt" for n in names]


def tiles_of(split: str, cats=("grupos",)):
    rows = []
    for line in open(Path(__file__).resolve().parents[4] / "dataset" / "granular" / "samples.jsonl"):
        s = json.loads(line)
        if s["split"] == split and (cats == "all" or s["categoria"] in cats):
            rows.append(s)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="the run name (weights in models/det/grupos/<run>/last.pt); an ensemble: a folder with ensemble.json, or names joined by commas")
    ap.add_argument("--weights", default=None)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tiles", metavar="SPLIT")
    g.add_argument("--crops", metavar="FILE")
    g.add_argument("--images", nargs="+")
    ap.add_argument("--cats", default="grupos", help="tiles: comma list of categorias or 'all'")
    ap.add_argument("--out", default=None)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--no-find", action="store_true", help="no call to grupos.py (polys from the beam mask only)")
    ap.add_argument("--thr-tip", type=float, default=0.25)
    ap.add_argument("--no-depth", action="store_true", help="counts from the tip classifier only (not fused with the depth map)")
    ap.add_argument("--max-hyp", type=int, default=24, help="count hypotheses tried against the ink per grupo")
    ap.add_argument("--no-staffs", action="store_true", help="the image alone: the pentagramas of ``granular/ocr/<crop>.json`` are not read (crops and tiles)")
    ap.add_argument("--no-repair", action="store_true", help="the old decode: polys from the beam mask whenever find_grupo refuses")
    ap.add_argument("--tag", default="")
    ap.add_argument("--pdfs", default=None, help="only the tiles / crops of these PDFs (comma list of names: a crop id up to __p<page>)")
    ap.add_argument("--read-test-once", action="store_true", help="the orchestrator only: allows the granular test split (tiles or crops)")
    ap.add_argument("--raw-cache", default=None, help="pickle of the raw maps: loaded when it exists, else written (to tune the decode without the network)")
    a = ap.parse_args(argv)
    torch.set_num_threads(a.threads)
    cv2.setNumThreads(min(a.threads, 4))
    if a.tiles == "test" and not a.read_test_once:
        raise SystemExit("granular test is read once, by the orchestrator (--read-test-once)")
    if a.crops and not a.read_test_once:
        from . import data as D

        sp = D.crop_splits()
        bad = [c.strip() for c in open(a.crops) if c.strip() and sp.get(c.strip(), "none") == "test"]
        if bad:
            raise SystemExit(f"{len(bad)} crops are of the granular test split (read once, by the orchestrator): {bad[:3]}")
    det = Detector(weights_of(a.run, a.weights), a.device)
    det.use_find = not a.no_find
    if a.tiles:
        cats = "all" if a.cats == "all" else tuple(a.cats.split(","))
        items = [(s["id"], GRAN / "tiles" / s["tile"]) for s in tiles_of(a.tiles, cats)]
        out = Path(a.out) if a.out else OUT / a.run.replace(",", "+") / (a.tiles + a.tag)
    elif a.crops:
        items = [(c.strip(), CROPS / f"{c.strip()}.png") for c in open(a.crops) if c.strip()]
        out = Path(a.out) if a.out else OUT / a.run.replace(",", "+") / "crops"
    else:
        items = [(Path(p).stem, Path(p)) for p in a.images]
        out = Path(a.out) if a.out else OUT / a.run.replace(",", "+") / "images"
    if a.pdfs:
        import re

        keep = set(a.pdfs.split(","))
        items = [(n, p) for n, p in items if re.match(r"(.*)__p\d+__l", n.split("#")[0]).group(1) in keep]
    (out / "pred").mkdir(parents=True, exist_ok=True)
    times = []
    import pickle

    rc = pickle.load(open(a.raw_cache, "rb")) if a.raw_cache and Path(a.raw_cache).is_file() else {}
    fresh = not rc
    for k, (name, path) in enumerate(items):
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        st = None
        if not a.no_staffs and (a.tiles or a.crops):
            from .staffs import item_inputs

            st = item_inputs(name)[1]
        kw = dict(find=det.use_find, thr_tip=a.thr_tip, use_depth=not a.no_depth, max_hyp=a.max_hyp, staffs=st, repair=not a.no_repair)
        t0 = time.time()
        if name in rc:
            pred = decode(rc[name], img, **kw)
        else:
            rc[name] = det.raw(img)
            pred = decode(rc[name], img, **kw)
        if a.device == "cuda":
            torch.cuda.synchronize()
        times.append(time.time() - t0)
        pred["image"] = name
        pred["time_gpu" if a.device == "cuda" else "time_cpu"] = round(times[-1], 4)
        (out / "pred" / f"{name}.json").write_text(json.dumps(pred))
    if a.raw_cache and fresh:
        pickle.dump(rc, open(a.raw_cache, "wb"))
    ts = np.array(times[3:] if len(times) > 6 else times)
    info = {"images": len(items), "device": a.device, "threads": a.threads, "seconds_per_image_mean": float(ts.mean()), "median": float(np.median(ts)), "p95": float(np.percentile(ts, 95))}
    (out / "timing.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info), "->", out / "pred")


if __name__ == "__main__":
    sys.path.insert(0, "ocr")
    main()
