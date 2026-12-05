"""Data of e01: synthetic sets (images + labels/*.json) -> training samples at 12 px per staff space."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import torch

from .model import CLASSES, STRIDE

cv2.setNumThreads(1)
SCALE = 0.5  # 24 px per space in the set -> 12 px per space
KIND_OF = {"head_filled": 0, "head_hollow": 1, "head_whole": 2}


def to12(img24: np.ndarray) -> np.ndarray:
    return cv2.resize(img24, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA)


def heads_of(labels: dict) -> np.ndarray:
    """(N,6): x, y centre (12 px space), w, h, class index (0..5), in_truth."""
    rows = []
    for o in labels["objects"]:
        k = KIND_OF.get(o["cls"])
        if k is None:
            continue
        x0, y0, x1, y1 = o["box"]
        rows.append([o["c"][0] * SCALE, o["c"][1] * SCALE, (x1 - x0) * SCALE, (y1 - y0) * SCALE, k + (3 if o["small"] else 0), float(o["in_truth"])])
    return np.array(rows, np.float32).reshape(-1, 6)


def load_set(folder: str | Path, ids: list[str] | None = None):
    folder = Path(folder)
    if ids is None:
        ids = sorted(p.stem for p in (folder / "labels").glob("*.json"))
    out = []
    for i in ids:
        img = cv2.imread(str(folder / "images" / f"{i}.png"), cv2.IMREAD_GRAYSCALE)
        lab = json.loads((folder / "labels" / f"{i}.json").read_text())
        out.append((i, to12(img), heads_of(lab)))
    return out


def load_real(labels_dir: str | Path, crops_dir="/mnt/ssd2/aimpromptu/ocr/crops/dataset"):
    """Accepted real train crops of e02 (`lab.train.align`): heads with the TRUTH's class and size, plus the net's own detections
    outside the filtered region (a neighbour línea) as pseudo-labels, so they are not taught as background."""
    out = []
    for f in sorted(Path(labels_dir).glob("*.json")):
        lab = json.loads(f.read_text())
        img = cv2.imread(f"{crops_dir}/{lab['id']}.png", cv2.IMREAD_GRAYSCALE)
        rows = []
        for o in lab["objects"]:
            x0, y0, x1, y1 = o["box"]
            k = KIND_OF[o["cls"]] + (3 if o["small"] else 0)
            rows.append([o["c"][0] * SCALE, o["c"][1] * SCALE, (x1 - x0) * SCALE, (y1 - y0) * SCALE, k, 1.0])
        for x, y, c in lab.get("outside_dets", []):
            rows.append([x * SCALE, y * SCALE, 14.0, 12.0, c, 0.0])
        out.append((lab["id"], to12(img), np.array(rows, np.float32).reshape(-1, 6)))
    return out


def targets(heads: np.ndarray, h: int, w: int):
    """Heatmaps (6,h/4,w/4), offsets (2,..) and the offset mask (1,..) of a patch of size h x w (12 px space)."""
    H, W = h // STRIDE, w // STRIDE
    hm = np.zeros((len(CLASSES), H, W), np.float32)
    off = np.zeros((2, H, W), np.float32)
    mask = np.zeros((1, H, W), np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for x, y, bw, bh, c, _ in heads:
        cx, cy = x / STRIDE, y / STRIDE
        ix, iy = int(np.floor(cx)), int(np.floor(cy))
        if not (0 <= ix < W and 0 <= iy < H):
            continue
        sg = max(0.6, min(bw, bh) / STRIDE / 4)
        # gaussian around the true (float) centre position, cell centres at i + 0.5
        g = np.exp(-(((xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2) / (2 * sg * sg)))
        g[iy, ix] = 1.0
        g[g < 0.01] = 0
        hm[int(c)] = np.maximum(hm[int(c)], g)
        off[:, iy, ix] = (cx - ix, cy - iy)
        mask[0, iy, ix] = 1
    return hm, off, mask


class Train(torch.utils.data.Dataset):
    def __init__(self, items, n, patch=(256, 384), seed=0, real=None, real_frac=0.0):
        self.items, self.n, self.patch, self.seed = items, n, patch, seed
        self.real, self.real_frac = real or [], real_frac

    def __len__(self):
        return self.n

    def __getitem__(self, k):
        rng = np.random.default_rng([self.seed, k, torch.initial_seed() % 100000])
        pool = self.real if (self.real and rng.random() < self.real_frac) else self.items
        _, img, heads = pool[int(rng.integers(len(pool)))]
        ph, pw = self.patch
        s = rng.uniform(0.85, 1.15)
        ang = rng.normal(0, 0.8) if rng.random() < 0.7 else 0.0  # degrees
        ih, iw = img.shape
        # output patch centre in the source image, then an affine source->patch
        cx = rng.uniform(0, iw) if iw > pw / s else iw / 2
        cy = rng.uniform(0, ih) if ih > ph / s else ih / 2
        if iw > pw / s:
            cx = rng.uniform(pw / s / 2, iw - pw / s / 2)
        if ih > ph / s:
            cy = rng.uniform(ph / s / 2, ih - ph / s / 2)
        M = cv2.getRotationMatrix2D((cx, cy), ang, s)
        M[0, 2] += pw / 2 - cx
        M[1, 2] += ph / 2 - cy
        patch = cv2.warpAffine(img, M, (pw, ph), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=255)
        if len(heads):
            pts = np.c_[heads[:, 0], heads[:, 1], np.ones(len(heads))] @ M.T
            hh = heads.copy()
            hh[:, 0], hh[:, 1] = pts[:, 0], pts[:, 1]
            hh[:, 2:4] *= s
        else:
            hh = heads
        # contrast / brightness jitter, mild
        x = patch.astype(np.float32) / 255
        if rng.random() < 0.5:
            x = np.clip((x - 0.5) * rng.uniform(0.85, 1.15) + 0.5 + rng.uniform(-0.05, 0.05), 0, 1)
        hm, off, mask = targets(hh, ph, pw)
        return torch.from_numpy(x[None]), torch.from_numpy(hm), torch.from_numpy(off), torch.from_numpy(mask)
