"""Data of e05: label dicts of the synthetic sets (24 px/space) -> objects at 12 px/space -> augmented patches with all targets."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import torch

from ..heads import data as hd
from ..heads.model import STRIDE
from .model import CH, N2

cv2.setNumThreads(1)
SC = hd.SCALE
SIGN_IDX = {"accid_sharp": 0, "accid_flat": 1, "accid_natural": 2, "accid_dsharp": 3, "accid_dflat": 4}
CLUTTER_BOX = ("rest", "dynamic", "text", "pedal", "fermata", "timesig", "accent", "staccato", "arpeggio", "brace", "paren", "tuplet_bracket", "hairpin")
SP = 24.0  # px per space in the sets


def beam_counts(tip, polys, tol=0.35 * SP, near=3.6 * SP):
    """Left and right counts of the beams at a stem tip (24 px): beam pieces that cover the stem's x and reach beyond it."""
    tx, ty = tip
    left = right = 0
    for p in polys:
        x0, x1 = p[:, 0].min(), p[:, 0].max()
        if not (x0 - 6 <= tx <= x1 + 6):
            continue
        xc = min(max(tx, x0), x1)
        ys = []
        n = len(p)
        for i in range(n):
            a, b = p[i], p[(i + 1) % n]
            if (a[0] - xc) * (b[0] - xc) <= 0 and a[0] != b[0]:
                ys.append(a[1] + (b[1] - a[1]) * (xc - a[0]) / (b[0] - a[0]))
        if not ys:
            ys = [p[:, 1].min(), p[:, 1].max()]
        lo, hi = min(ys), max(ys)
        d = max(lo - ty, ty - hi, 0)
        if d > near:
            continue
        left += x0 < tx - tol
        right += x1 > tx + tol
    return min(left, 4), min(right, 4)


def objects_of(lab: dict) -> dict:
    """The targets' objects, coordinates at 12 px/space."""
    objs = lab["objects"]
    polys = [np.array(o["poly"], np.float32) for o in objs if o["cls"] == "beam" and o.get("poly")]
    flags = [o for o in objs if o["cls"] == "flag"]
    stems, signs, dots, digits, clutter = [], [], [], [], []
    for o in objs:
        c = o["cls"]
        x0, y0, x1, y1 = o["box"]
        if c == "stem" and o.get("tip"):
            tx, ty = o["tip"]
            by = y1 if abs(ty - y0) < abs(ty - y1) else y0
            fc = 0
            best = 1e9
            for f in flags:
                fx0, fy0, fx1, fy1 = f["box"]
                d = max(fx0 - tx, tx - fx1, 0) ** 2 + max(fy0 - ty, ty - fy1, 0) ** 2
                if d < best and d < (0.5 * SP) ** 2:
                    best, fc = d, min(int(f.get("count", 1)), 4)
            l, r = beam_counts((tx, ty), polys)
            stems.append([o["c"][0] * SC, by * SC, tx * SC, ty * SC, l, r, fc, float(o["small"])])
        elif c in SIGN_IDX:
            signs.append([o["c"][0] * SC, o["c"][1] * SC, (x1 - x0) * SC, (y1 - y0) * SC, SIGN_IDX[c] + 5 * int(o["small"])])
        elif c == "dot":
            dots.append([o["c"][0] * SC, o["c"][1] * SC, (x1 - x0) * SC, (y1 - y0) * SC, 0])
        elif c in ("tuplet_num", "fingering"):
            digits.append([o["c"][0] * SC, o["c"][1] * SC, (x1 - x0) * SC, (y1 - y0) * SC, 0 if c == "tuplet_num" else 1])
        elif c in CLUTTER_BOX:
            clutter.append([x0 * SC, y0 * SC, x1 * SC, y1 * SC])
    f = lambda a, n: np.array(a, np.float32).reshape(-1, n)
    return {"heads": hd.heads_of(lab), "stems": f(stems, 8), "beams": [p * SC for p in polys], "signs": f(signs, 5), "dots": f(dots, 5),
            "digits": f(digits, 5), "clutter": f(clutter, 4)}


def load_set(folder, ids=None):
    folder = Path(folder)
    if ids is None:
        ids = sorted(p.stem for p in (folder / "labels").glob("*.json"))
    out = []
    for i in ids:
        img = cv2.imread(str(folder / "images" / f"{i}.png"), cv2.IMREAD_GRAYSCALE)
        out.append((i, hd.to12(img), objects_of(json.loads((folder / "labels" / f"{i}.json").read_text()))))
    return out


def load_real(labels_dir, crops_dir="/mnt/ssd2/aimpromptu/ocr/crops/dataset", tips_dir=None):
    """Real crops (heads only). With `tips_dir` (e05b real_labels): `rtips` (x, y 12 px, left, right, flag) and `rdigits` (x, y 12 px, class 0 tuplet / 1 fingering)."""
    empty = {"stems": np.zeros((0, 8), np.float32), "beams": [], "signs": np.zeros((0, 5), np.float32), "dots": np.zeros((0, 5), np.float32),
             "digits": np.zeros((0, 5), np.float32), "clutter": np.zeros((0, 4), np.float32), "real": True}
    out = []
    for i, img, h in hd.load_real(labels_dir, crops_dir):
        o = {**empty, "heads": h, "rtips": np.zeros((0, 5), np.float32), "rdigits": np.zeros((0, 3), np.float32)}
        if tips_dir and (Path(tips_dir) / f"{i}.json").is_file():
            r = json.loads((Path(tips_dir) / f"{i}.json").read_text())
            o["rtips"] = np.array([[t["c"][0] * SC, t["c"][1] * SC, t["left"], t["right"], t["flag"]] for t in r["tips"]], np.float32).reshape(-1, 5)
            o["rdigits"] = np.array([[t["c"][0] * SC, t["c"][1] * SC, 0 if t["cls"] == "tuplet_num" else 1] for t in r["digits"]], np.float32).reshape(-1, 3)
        out.append((i, img, o))
    return out


def gauss_into(hm, x, y, bw, bh):
    """Max-in a gaussian around (x, y) (12 px coordinates) into hm (H,W); returns the centre cell or None."""
    H, W = hm.shape
    cx, cy = x / STRIDE, y / STRIDE
    ix, iy = int(np.floor(cx)), int(np.floor(cy))
    if not (0 <= ix < W and 0 <= iy < H):
        return None
    sg = max(0.6, min(bw, bh) / STRIDE / 4)
    x0, x1, y0, y1 = max(ix - 4, 0), min(ix + 5, W), max(iy - 4, 0), min(iy + 5, H)
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    g = np.exp(-(((xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2) / (2 * sg * sg)))
    g[iy - y0, ix - x0] = 1.0
    g[g < 0.01] = 0
    hm[y0:y1, x0:x1] = np.maximum(hm[y0:y1, x0:x1], g)
    return ix, iy, cx - ix, cy - iy


def pool(m):
    H, W = m.shape
    return m.reshape(H // STRIDE, STRIDE, W // STRIDE, STRIDE).max((1, 3))


def dense_targets(o, ph, pw):
    """Targets of the out2 branch for objects already in patch coordinates: (N2 maps as dict of arrays, count labels, masks)."""
    H, W = ph // STRIDE, pw // STRIDE
    T = np.zeros((N2, H, W), np.float32)
    cnt = np.full((3, H, W), -1, np.int64)  # left, right, flag (-1 = no label)
    # masks
    st, bm, cl = np.zeros((ph, pw), np.uint8), np.zeros((ph, pw), np.uint8), np.zeros((ph, pw), np.uint8)
    for sx, sy, tx, ty, l, r, f, sm in o["stems"]:
        cv2.line(st, (int(round(tx)), int(round(ty))), (int(round(sx)), int(round(sy))), 1, 1)
    for p in o["beams"]:
        cv2.fillPoly(bm, [np.round(p).astype(np.int32)], 1)
    for x0, y0, x1, y1 in o["clutter"]:
        cv2.rectangle(cl, (int(round(x0)), int(round(y0))), (int(round(x1)), int(round(y1))), 1, -1)
    T[CH["stem"][0]], T[CH["beam"][0]], T[CH["clutter"][0]] = pool(st), pool(bm), pool(cl)
    for sx, sy, tx, ty, l, r, f, sm in o["stems"]:
        g = gauss_into(T[CH["tip"][0]], tx, ty, 14, 14)
        if g:
            ix, iy, ox, oy = g
            T[CH["tip_off"][0]:CH["tip_off"][0] + 2, iy, ix] = (ox, oy)
            cnt[:, iy, ix] = (int(l), int(r), int(f))
    off_m = np.zeros((H, W), np.float32)
    for key, ch in (("signs", None), ("dots", "dot"), ("digits", None)):
        for x, y, bw, bh, c in o[key]:
            s = CH[ch][0] if ch else CH["sign"][0] + int(c) if key == "signs" else CH["tuplet"][0] + int(c)
            g = gauss_into(T[s], x, y, bw, bh)
            if g:
                ix, iy, ox, oy = g
                T[CH["obj_off"][0]:CH["obj_off"][0] + 2, iy, ix] = (ox, oy)
                T[CH["obj_size"][0]:CH["obj_size"][0] + 2, iy, ix] = (bw / SP * 2, bh / SP * 2)  # in staff spaces at 12 px: w / 12
                off_m[iy, ix] = 1
    return T, cnt, off_m


class Train(torch.utils.data.Dataset):
    def __init__(self, items, n, patch=(256, 384), seed=0, real=None, real_frac=0.3):
        self.items, self.n, self.patch, self.seed = items, n, patch, seed
        self.real, self.real_frac = real or [], real_frac

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        rng = np.random.default_rng([self.seed, k, torch.initial_seed() % 100000])
        pool_ = self.real if (self.real and rng.random() < self.real_frac) else self.items
        _, img, o = pool_[int(rng.integers(len(pool_)))]
        ph, pw = self.patch
        s = rng.uniform(0.85, 1.15)
        ang = rng.normal(0, 0.8) if rng.random() < 0.7 else 0.0
        ih, iw = img.shape
        cx, cy = iw / 2, ih / 2
        if iw > pw / s:
            cx = rng.uniform(pw / s / 2, iw - pw / s / 2)
        if ih > ph / s:
            cy = rng.uniform(ph / s / 2, ih - ph / s / 2)
        M = cv2.getRotationMatrix2D((cx, cy), ang, s)
        M[0, 2] += pw / 2 - cx
        M[1, 2] += ph / 2 - cy
        patch = cv2.warpAffine(img, M, (pw, ph), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=255)

        def tf(a, cols=(0, 1), sized=()):
            a = a.copy()
            if len(a):
                pts = np.c_[a[:, cols[0]], a[:, cols[1]], np.ones(len(a))] @ M.T
                a[:, cols[0]], a[:, cols[1]] = pts[:, 0], pts[:, 1]
                for c in sized:
                    a[:, c] *= s
            return a

        hh = tf(o["heads"], sized=(2, 3))
        real = bool(o.get("real"))
        x = patch.astype(np.float32) / 255
        if rng.random() < 0.5:
            x = np.clip((x - 0.5) * rng.uniform(0.85, 1.15) + 0.5 + rng.uniform(-0.05, 0.05), 0, 1)
        hm, off, mask = hd.targets(hh, ph, pw)
        if real:
            H4, W4 = ph // STRIDE, pw // STRIDE
            T = np.zeros((N2, H4, W4), np.float32)
            cnt = np.full((3, H4, W4), -1, np.int64)
            om = np.zeros((H4, W4), np.float32)
            dcls = np.full((2, H4, W4), -1, np.int8)  # tuplet, fingering channel targets at labelled digit cells (-1 = no label)
            for x_, y_, l_, r_, f_ in tf(o["rtips"]) if len(o.get("rtips", [])) else []:
                ix, iy = int(np.floor(x_ / STRIDE)), int(np.floor(y_ / STRIDE))
                if 0 <= ix < W4 and 0 <= iy < H4:
                    cnt[:, iy, ix] = (int(l_), int(r_), int(f_))
            for x_, y_, c_ in tf(o["rdigits"]) if len(o.get("rdigits", [])) else []:
                ix, iy = int(np.floor(x_ / STRIDE)), int(np.floor(y_ / STRIDE))
                if 0 <= ix < W4 and 0 <= iy < H4:
                    dcls[:, iy, ix] = (1, 0) if c_ == 0 else (0, 1)
            T = np.concatenate([T, dcls.astype(np.float32)], 0)
        else:
            q = {"stems": tf(tf(o["stems"], (0, 1)), (2, 3)),
                 "beams": [(np.c_[p, np.ones(len(p))] @ M.T).astype(np.float32) for p in o["beams"]],
                 "signs": tf(o["signs"], sized=(2, 3)), "dots": tf(o["dots"], sized=(2, 3)), "digits": tf(o["digits"], sized=(2, 3)),
                 "clutter": o["clutter"].copy()}
            if len(q["clutter"]):
                c = q["clutter"]
                p0 = np.c_[c[:, 0], c[:, 1], np.ones(len(c))] @ M.T
                p1 = np.c_[c[:, 2], c[:, 3], np.ones(len(c))] @ M.T
                q["clutter"] = np.c_[p0, p1].astype(np.float32)
            T, cnt, om = dense_targets(q, ph, pw)
            T = np.concatenate([T, np.full((2,) + T.shape[1:], -1, np.float32)], 0)
        return (torch.from_numpy(x[None]), torch.from_numpy(hm), torch.from_numpy(off), torch.from_numpy(mask), torch.from_numpy(T),
                torch.from_numpy(cnt), torch.from_numpy(om[None]), torch.tensor(0.0 if real else 1.0))
