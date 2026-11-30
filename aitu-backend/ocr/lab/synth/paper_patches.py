"""Harvest blank paper patches from the real crops and línea images (08, Phase 4, task 4.4).

A patch is a window of the real scan with no ink of music (margins, gaps between líneas): only paper, its grain and its
specks. `noise.py` blends one into a synthetic image (keeping the darker pixel). Never from a PDF of
`dataset/test-pdfs.csv`. Output: `/mnt/ssd2/aimpromptu/ocr/synth/paper/*.png` and `index.jsonl` (`file`, `print_id`,
`pdf_id`, `kind` bit1|grey|vector, `source`, `size`, `ink_frac`, `paper_level`, `noise`).

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.synth.paper_patches [--size 160] [--per-print 40]
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from lab.synth.measure_looks import CROPS_DIR, real_crops, _kind

PAPER_DIR = Path("/mnt/ssd2/aimpromptu/ocr/synth/paper")
SPECK_MAX = 25  # px: ink blobs up to this area are specks of the paper, they stay; larger ink is music


def blank_windows(gray: np.ndarray, size: int, stride: int) -> list[tuple[int, int, float]]:
    """(x, y, ink fraction) of the windows with no music ink: no ink blob larger than SPECK_MAX px and no staff line."""
    b = (gray < 128).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    big = np.isin(lab, np.nonzero(st[:, cv2.CC_STAT_AREA] > SPECK_MAX)[0]) & (lab > 0)
    # a grey wash near ink (the ramp of an edge) also counts as music: dilate by 4 px
    big = cv2.dilate(big.astype(np.uint8), np.ones((9, 9), np.uint8))
    integral = cv2.integral(big)
    h, w = gray.shape
    out = []
    for y in range(0, h - size + 1, stride):
        for x in range(0, w - size + 1, stride):
            s = integral[y + size, x + size] - integral[y, x + size] - integral[y + size, x] + integral[y, x]
            if s == 0 and gray[y:y + size, x:x + size].mean() > 200:
                out.append((x, y, float(b[y:y + size, x:x + size].mean())))
    return out


def harvest(size: int = 160, per_print: int = 40, per_source: int = 3) -> int:
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    rows = defaultdict(list)
    for r, p in real_crops():
        rows[p["print_id"]].append((r, p))
    index, rng = [], np.random.default_rng(0)
    for pid, lst in sorted(rows.items()):
        got = 0
        for r, p in lst:
            if got >= per_print:
                break
            for key in ("image", "linea_image"):
                f = r.get(key)
                if not f or not (CROPS_DIR / f).exists():
                    continue
                g = np.asarray(Image.open(CROPS_DIR / f).convert("L"))
                wins = blank_windows(g, size, size // 2)
                if not wins:
                    continue
                pick = rng.permutation(len(wins))[:per_source]
                for j, k in enumerate(pick):
                    x, y, ink = wins[k]
                    patch = g[y:y + size, x:x + size]
                    name = f"{r['id']}.{key[:3]}{j}.png"
                    Image.fromarray(patch).save(PAPER_DIR / name)
                    far = patch[patch > 200]
                    index.append({"file": name, "print_id": pid, "pdf_id": r["pdf_id"], "kind": _kind(p, 0), "source": f,
                                  "size": size, "ink_frac": round(ink, 5), "paper_level": float(np.median(patch)),
                                  "noise": round(float(far.std()), 3) if len(far) else 0.0})
                    got += 1
    (PAPER_DIR / "index.jsonl").write_text("\n".join(json.dumps(i) for i in index) + "\n")
    return len(index)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=160)
    ap.add_argument("--per-print", type=int, default=40)
    a = ap.parse_args()
    n = harvest(a.size, a.per_print)
    print("patches:", n, "->", PAPER_DIR)
