# Copied from aitu-backend/ocr/lab/granular/tiles.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Phase 3B.1.6: the tile cutter of the granular dataset.

Takes the element records of the matchers (``match/units`` and ``match/marks``, approximate boxes), measures every box on the ink, sets the
rasgos that need the image, picks the samples per subgrupo, cuts the splits by page group and writes ``dataset/granular/samples.jsonl``,
``dataset/granular/splits.csv`` and the tile PNGs. Rules: ``dataset/granular/README.md`` sections 3, 6 and 7; plan 08-plan-phase-3B.md 2.4, 2.5.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m aitu_backend.ocr.granular.tiles [--only SUBSTR] [--limit N] [--draw] [--jobs 5]

A run with ``--only`` or ``--limit`` is a partial run: it writes to ``/mnt/ssd2/aimpromptu/ocr/granular/tiles-partial/`` and never touches
``samples.jsonl`` / ``splits.csv``.

Choices where the README was not exact:

- ink = grey < 128; the "ink without lines" (``nl``) is ``marks.remove_lines`` (copied here so a change of marks.py does not break a run);
- a box is the tight box of the ink of the symbol inside a search window around the matcher's box; ``ink: false`` = the ink did not confirm
  it and the matcher's box is kept; a sample with any part not confirmed is ``to-review``;
- signs (``alteracion``, ``signo-armadura``): the box segmented by ``alteraciones.py``; a sign it is not sure of drops the record;
- palos: the box of ``palos.py`` (measured on the raw ink, in the matcher's record) as it is; a head touching a palo ends at its outer edge;
- líneas gruesas: ONE box per grupo (the user, 2026-12-09), the bounding box of its bars and stubs; the bars are measured on the ink as shapes by
  ``grupos.py`` (``polys`` of the box: level, stub, 4 points in tile px) and nothing moves them here; ``fields.beam_levels`` keeps one row per shape;
  a grupo whose ink does not show the bars of the truth is no record (``match/failures-units.jsonl``, reasons ``grupo-*``);
- ``inclinadas-arriba`` / ``-abajo``: slope of the outer line (all level-1 segments, length weighted) beyond 0.15; ``muy-juntas``: the
  median gap (perpendicular) between two consecutive levels under 0.35 sp in some segment;
- ``texto`` (the user, 2026-12-09): fingering digits, tuplet numbers (with or without a bracket: the bracket is no box), dynamics, words. The boxes
  are those of ``texto.py`` (``match/texto/<crop>.json``); each is an ``otros/texto`` sample and a ``texto`` box with ``main: false`` in the tile
  of every other element that holds it; they are only found so that nothing else is taken for them;
- ``entre-parentesis`` (alteraciones): two thin arcs, one at each side of the sign, bowing outwards;
- ``pequena`` of a clave: measured height under 0.8 of the line's start clef of the same kind (the crops of the same línea of the PDF page), or
  under 5.5 sp (sol) / 2.6 sp (fa); of an alteración: height under 0.75 of the median of its sign in that línea (page, then PDF, when the
  línea has fewer than 3) or the OCR's ``small`` flag;
- splits: page groups = (pdf, page) merged through ``same_as``; greedy, the subgrupos with fewest samples first, to minimise the distance
  to the 70 / 15 / 15 targets; the selection of 200 / 30 / 30 per subgrupo is made inside each split (rare rasgos first, then a round robin
  over PDFs and pages); seed 20260612.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import sys
import time
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

cv2.setNumThreads(1)

OCR_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = OCR_ROOT / "dataset" / "samples"
GRAN_DS = OCR_ROOT / "dataset" / "granular"
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
OCR_DIRS = (GRAN / "ocr", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/crops"))
MASK_DIRS = (GRAN / "ocr" / "masks", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/masks"))
TILES = GRAN / "tiles"
TILES_DRAW = GRAN / "tiles-draw"
PARTIAL = GRAN / "tiles-partial"
OUT_ROOT: Path | None = None  # ``--out-root``: a trial folder; the units are read from its match/units and everything is written under it

SP = 24.0
INK_THR = 128
SEED = 20260612
CAP = {"train": 200, "val": 30, "test": 30}
CAP_TOTAL = 260
RARE = 30
TARGET = {"train": 0.70, "val": 0.15, "test": 0.15}
SLOPE_THR = 0.15
GAP_THR_SP = -1.0  # orchestrator 2026-12-09: muy-juntas off; min_gap_sp is 0 for 847 of 930 grupos (levels split by thickness), not a measure
SIGN_PEQUENA = 0.75
CLEF_PEQUENA = 0.8
CLEF_MIN_SP = {"clave-de-sol": 5.5, "clave-de-fa": 2.6}


# ------------------------------------------------------------------------------------------------ small helpers


def _clip_box(b, W, H):
    x0, y0, x1, y1 = b
    return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _iou(a, b):
    i = _inter(a, b)
    u = _area(a) + _area(b) - i
    return i / u if u > 0 else 0.0


def _runs(v: np.ndarray, gap: int = 0):
    """[(start, end_inclusive)] of the runs of True in a 1-D bool array (runs closer than ``gap`` + 1 are joined)."""
    idx = np.nonzero(v)[0]
    if idx.size == 0:
        return []
    out, s, p = [], int(idx[0]), int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i - p > gap + 1:
            out.append((s, p))
            s = i
        p = i
    out.append((s, p))
    return out


def _ibox(b, W=None, H=None):
    """Integer pixel box (floor, ceil) of a float box."""
    x0, y0, x1, y1 = int(math.floor(b[0])), int(math.floor(b[1])), int(math.ceil(b[2])), int(math.ceil(b[3]))
    if W is not None:
        x0, x1 = max(0, x0), min(W, x1)
        y0, y1 = max(0, y0), min(H, y1)
    return [x0, y0, x1, y1]


# ------------------------------------------------------------------------------------------------ lines out of the ink (a variant of marks.remove_lines)


FAST = True  # ``line_thickness`` with the compiled walk of ``det/grupos/fast.py``; False: the python loops


def line_thickness(ink: np.ndarray, staves: list) -> int:
    """The median vertical thickness of the staff lines on the ink (px)."""
    H, W = ink.shape
    runs = []
    if FAST and ink.dtype == np.bool_:  # the walks along the lines compiled (``det/grupos/fast.py``): the same runs, the same median
        from aitu_backend.ocr.granular.det.grupos import fast as FX

        parts = [FX.thickness_runs(ink, cols[k]) for cols in staves for k in range(5)]
        runs = np.concatenate(parts) if parts else np.zeros(0, np.int64)
        runs = runs[runs <= 16]
        return int(np.median(runs)) if len(runs) >= 10 else 3
    for cols in staves:
        for k in range(5):
            y = cols[k]
            xs = np.nonzero(~np.isnan(y))[0][::7]
            for x in xs:
                yc = int(round(y[x]))
                if not (6 <= yc < H - 6) or not ink[yc - 3:yc + 4, x].any():
                    continue
                col = ink[:, x]
                y0 = yc
                while y0 > 0 and col[y0 - 1]:
                    y0 -= 1
                y1 = yc
                while y1 < H - 1 and col[y1 + 1]:
                    y1 += 1
                if col[yc]:
                    runs.append(y1 - y0 + 1)
    runs = [r for r in runs if r <= 16]
    return int(np.median(runs)) if len(runs) >= 10 else 3


def remove_lines_soft(ink: np.ndarray, staves: list, lw: int | None = None) -> np.ndarray:
    """``marks.remove_lines`` (copied): the staff lines taken out, but a line pixel stays where a symbol touches the band right above or below
    it, so a beam or a stem that merges with a line keeps its edge (a head touching a line comes out wider: heads use ``remove_lines``)."""
    H, W = ink.shape
    lw = lw or line_thickness(ink, staves)
    kh = int(round(1.7 * lw)) + 2
    m8 = ink.astype(np.uint8) * 255
    thick = cv2.morphologyEx(m8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh))) > 0
    rows = np.zeros((H, W), bool)
    half = lw // 2 + 3
    for cols in staves:
        for k in range(5):
            y = cols[k]
            ok = ~np.isnan(y)
            xs = np.nonzero(ok)[0]
            yc = np.round(y[xs]).astype(int)
            for dy in range(-half, half + 1):
                yy = yc + dy
                v = (yy >= 0) & (yy < H)
                rows[yy[v], xs[v]] = True
    off = ink & ~rows
    touch = cv2.dilate(off.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * (half + 2) + 1))) > 0
    nl = ink & ~(rows & ~thick & ~touch)
    nl8 = nl.astype(np.uint8) * 255
    nl8 = cv2.morphologyEx(nl8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh)))
    return nl8 > 0


def remove_lines(ink: np.ndarray, staves: list, lw: int | None = None, ledgers=()) -> np.ndarray:
    """The ink with the staff lines (and the ledger lines found by the OCR) taken out.

    Unlike ``marks.remove_lines`` every pixel of a line's band goes, so a symbol that touches a line is not widened by the line; the pixels of
    the band that have ink right above and right below (a head, a stem, a beam crossing the band) come back (a vertical closing limited to the
    band). A symbol's edge inside a band loses up to about a line's half thickness.
    """
    H, W = ink.shape
    lw = lw or line_thickness(ink, staves)
    half = lw // 2 + 2
    rows = np.zeros((H, W), bool)
    for cols in staves:
        for k in range(5):
            y = cols[k]
            xs = np.nonzero(~np.isnan(y))[0]
            yc = np.round(y[xs]).astype(int)
            for dy in range(-half, half + 1):
                yy = yc + dy
                v = (yy >= 0) & (yy < H)
                rows[yy[v], xs[v]] = True
    for lg in ledgers:
        if not lg.get("found", True):
            continue
        xa, xb = int(max(0, lg["x0"] - 1)), int(min(W, lg["x1"] + 1))
        ya, yb = int(max(0, round(lg["y"]) - half)), int(min(H, round(lg["y"]) + half + 1))
        if xb > xa and yb > ya:
            rows[ya:yb, xa:xb] = True
    cut = ink & ~rows
    kh = 2 * half + 3
    closed = cv2.morphologyEx(cut.astype(np.uint8) * 255, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh))) > 0
    return cut | (ink & rows & closed)


# ------------------------------------------------------------------------------------------------ the crop


@lru_cache(maxsize=None)
def _crop_rows() -> dict:
    rows = {}
    for line in open(SAMPLES / "crops.jsonl"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    return rows


def load_ocr(cid: str):
    """(OCR dict, beam mask path) of a crop: the granular run first, then the viewer's."""
    for d in OCR_DIRS:
        p = d / f"{cid}.json"
        if p.is_file():
            data = json.loads(p.read_text())
            bm = data.get("beam_mask")
            if bm and Path(bm).is_file():
                return data, Path(bm)
            for md in MASK_DIRS:
                if (md / f"{cid}.beam.png").is_file():
                    return data, md / f"{cid}.beam.png"
            return data, None
    return None, None


def staff_columns(lines, W) -> np.ndarray:
    """(5, W) y of the five lines for every column x (nan outside the line's x range)."""
    xs = np.arange(W, dtype=np.float32)
    out = np.full((5, W), np.nan, np.float32)
    for k, (x0, y0, x1, y1) in enumerate(lines):
        if x1 - x0 < 1:
            continue
        t = np.clip((xs - x0) / (x1 - x0), 0, 1)
        col = y0 + (y1 - y0) * t
        col[(xs < x0 - 2) | (xs > x1 + 2)] = np.nan
        out[k] = col
    return out


class Crop:
    """The image, the ink without staff lines, the beam mask and the OCR of one crop."""

    def __init__(self, cid: str):
        self.id = cid
        self.row = _crop_rows()[cid]
        self.o, bpath = load_ocr(cid)
        if self.o is None or self.o.get("fail") or "staffs" not in self.o:
            raise ValueError("no usable OCR")
        img = cv2.imread(str(CROPS / self.row["image"]), cv2.IMREAD_GRAYSCALE)
        self.img = img
        self.H, self.W = img.shape
        self.thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], INK_THR, 180))  # a faint scan has a higher Otsu level
        self.ink = img < self.thr
        self.thr_loose = min(205, self.thr + 40)  # thin faint strokes (stems) need a looser level
        self.names = [s["name"] for s in self.o["staffs"]]
        self.lines = [staff_columns(s["lines"], self.W) for s in self.o["staffs"]]
        foreign = [staff_columns(f, self.W) for f in self.o.get("foreign", [])]
        self.lw = line_thickness(self.ink, self.lines + foreign)
        self.nl = remove_lines(self.ink, self.lines + foreign, self.lw, self.o.get("ledgers", []))
        self.nls = remove_lines_soft(self.ink, self.lines + foreign, self.lw)
        self.nls_loose = remove_lines_soft(img < self.thr_loose, self.lines + foreign, self.lw)
        self.nl_loose = remove_lines(img < self.thr_loose, self.lines + foreign, self.lw, self.o.get("ledgers", []))
        self.core = np.zeros((self.H, self.W), bool)
        if bpath is not None:
            m = cv2.imread(str(bpath), cv2.IMREAD_UNCHANGED)
            if m is not None and m.ndim == 3 and m.shape[2] == 4 and m.shape[:2] == (self.H, self.W):
                self.core = m[..., 3] > 0
        self.zone = cv2.dilate(self.core.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0 if self.core.any() else None
        self.heads = self.o.get("heads", [])
        self.stems = self.o.get("stems", [])

    def bands_at(self, x: float) -> list[tuple[int, int]]:
        """Row ranges (start, end exclusive) that ``remove_lines`` takes out around x: the staff lines and the OCR's ledger lines."""
        half = self.lw // 2 + 2
        xi = int(min(max(x, 0), self.W - 1))
        out = []
        for cols in self.lines:
            for k in range(5):
                y = cols[k, xi]
                if not np.isnan(y):
                    out.append((int(round(y)) - half, int(round(y)) + half + 1))
        for lg in self.o.get("ledgers", []):
            if lg.get("found", True) and lg["x0"] - 1 <= x <= lg["x1"] + 1:
                out.append((int(round(lg["y"])) - half, int(round(lg["y"])) + half + 1))
        return out

    def staff_band(self, name: str, x0: float, x1: float) -> tuple[float, float]:
        """(top line y, bottom line y) of a pentagrama over an x range (the extreme ones)."""
        si = self.names.index(name)
        xa, xb = int(max(0, min(self.W - 1, x0))), int(max(0, min(self.W - 1, x1)))
        top = self.lines[si][0, [xa, xb]]
        bot = self.lines[si][4, [xa, xb]]
        if np.isnan(top).all() or np.isnan(bot).all():
            ln = self.o["staffs"][si]["lines"]
            return min(ln[0][1], ln[0][3]), max(ln[4][1], ln[4][3])
        return float(np.nanmin(top)), float(np.nanmax(bot))


# ------------------------------------------------------------------------------------------------ blobs


def comps(mask: np.ndarray, box, min_area: int = 3):
    """Connected components (8) of ``mask`` inside box (x0, y0, x1, y1 ints): [{x0,y0,x1,y1,area,lab}] in image coords, and the label image."""
    H, W = mask.shape
    x0, y0, x1, y1 = int(max(0, box[0])), int(max(0, box[1])), int(min(W, box[2])), int(min(H, box[3]))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return [], None, (x0, y0)
    sub = mask[y0:y1, x0:x1].astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if a >= min_area:
            out.append({"x0": x0 + int(x), "y0": y0 + int(y), "x1": x0 + int(x + w), "y1": y0 + int(y + h), "area": int(a), "lab": k})
    return out, lab, (x0, y0)


def _bbox(cs):
    return [min(c["x0"] for c in cs), min(c["y0"] for c in cs), max(c["x1"] for c in cs), max(c["y1"] for c in cs)]


# ------------------------------------------------------------------------------------------------ boxes on the ink: stems, heads, flags, beams


def head_on_ink(nl: np.ndarray, box, stem=None, lw: int = 3, sp: float = SP, bands=(), hollow: bool = False, bridge: bool = False):
    """The head blob inside a window around the matcher's box: [x0, y0, x1, y1] or None.

    ``stem`` = (x0, x1) of the stem measured on the ink: a head left of it ends at its outer edge (a head right of it starts at it).
    Columns count when their ink is thicker than a staff or ledger line, so a ledger line that sticks out does not widen the box.
    """
    H, W = nl.shape
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    padx, pady = int(0.25 * sp), int(0.2 * sp)
    wx0, wx1 = int(math.floor(x0)) - padx, int(math.ceil(x1)) + padx
    wy0, wy1 = int(math.floor(y0)) - pady, int(math.ceil(y1)) + pady
    wx0, wy0, wx1, wy1 = max(0, wx0), max(0, wy0), min(W, wx1), min(H, wy1)
    if stem is not None:
        s0, s1 = stem
        if (s0 + s1) / 2 > cx:
            wx1 = min(wx1, int(s1))
        else:
            wx0 = max(wx0, int(s0))
    if wx1 - wx0 < 4 or wy1 - wy0 < 4:
        return None
    sub = nl[wy0:wy1, wx0:wx1]
    thick = sub.sum(0)
    ok = thick >= (lw + 1 if hollow else lw + 3)
    rr = _runs(ok, gap=int(0.6 * sp) if hollow else 1)  # a hollow head's top and bottom arcs may be lost in line bands: join its sides
    if not rr:
        return None
    c = int(round(cx)) - wx0
    best = min(rr, key=lambda ab: 0 if ab[0] <= c <= ab[1] else min(abs(ab[0] - c), abs(ab[1] - c)))
    xa, xb = best
    cols = sub[:, xa:xb + 1].copy()
    if stem is not None:
        s0, s1 = int(stem[0]) - wx0 - xa, int(stem[1]) - wx0 - xa
        cols[:, max(0, s0):max(0, s1)] = False
    rows = cols.sum(1) >= 3
    # a staff or ledger line through the head took its rows out (the arc of a hollow head that lies along it): ink on both sides of the band joins them
    for b0, b1 in bands if (hollow and bridge) else ():
        a0, a1 = b0 - wy0, b1 - wy0
        if a0 >= 2 and a1 <= rows.shape[0] - 2 and rows[a0 - 2:a0].any() and rows[a1:a1 + 2].any():
            rows[a0:a1] = True
    rr = _runs(rows, gap=1)
    if not rr:
        return None
    r = int(round(cy)) - wy0
    ya, yb = min(rr, key=lambda ab: 0 if ab[0] <= r <= ab[1] else min(abs(ab[0] - r), abs(ab[1] - r)))
    y0m, y1m = wy0 + ya, wy0 + yb + 1
    # an edge that stops at a staff or ledger line band lost its last rows with the line: the OCR's edge or the mirror of the other edge about its centre
    y0o, y1o = y0m, y1m
    for b0, b1 in bands:
        if abs(y1o - b0) <= 2:
            y1m = int(min(max(2 * cy - y0o, y1o, y1), b1))
        if abs(y0o - b1) <= 2:
            y0m = int(max(min(2 * cy - y1o, y0o, y0), b0))
    return [wx0 + xa, y0m, wx0 + xb + 1, y1m]


def dot_on_ink(ink: np.ndarray, nl: np.ndarray, cx: float, cy: float, lw: int = 3, sp: float = SP, seed_r: float = 0.5, max_d: float = 0.8):
    """A dot near a point: the blob left by an opening of the ink (staff lines and thin strokes go) with a disc a little thicker than a line;
    else the blob of the ink without lines. [x0, y0, x1, y1] or None."""
    H, W = ink.shape
    r = int(0.8 * sp)
    x0, y0, x1, y1 = int(max(0, cx - r)), int(max(0, cy - r)), int(min(W, cx + r)), int(min(H, cy + r))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    k = max(5, lw + 2) | 1
    sub = ink[y0:y1, x0:x1].astype(np.uint8)
    op = cv2.morphologyEx(sub, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    for mask in (op, nl[y0:y1, x0:x1]):
        n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        best = None
        for i in range(1, n):
            x, y, w, h, a = st[i]
            if a < 12 or w > max_d * sp or h > max_d * sp:
                continue
            bx0, by0, bx1, by1 = x0 + x, y0 + y, x0 + x + w, y0 + y + h
            d = math.hypot(max(bx0 - cx, 0, cx - bx1), max(by0 - cy, 0, cy - by1))
            if d <= seed_r * sp and (best is None or d < best[0]):
                best = (d, [bx0, by0, bx1, by1])
        if best:
            return best[1]
    return None


# ------------------------------------------------------------------------------------------------ silencios: the whole symbol and its dot

REST_FIT = {  # the height of the silencio box in staff spaces (lo, hi) that fits the labelled kind (the data: corchea 2, semicorchea 3, fusa 4, negra 3, block 0.5)
    "redonda-o-blanca": (0.35, 1.3), "negra": (2.4, 3.9), "corchea": (1.7, 2.7), "semicorchea": (2.6, 3.7), "fusa-o-mas-corta": (2.8, 4.6)}
REST_FULL = {"redonda-o-blanca": 0.35, "negra": 2.7, "corchea": 1.9, "semicorchea": 2.8, "fusa-o-mas-corta": 3.2}  # a box at least this tall is the whole symbol (the usual height less a tenth)
REST_DOT_Y = {"redonda-o-blanca": None, "negra": 1.0, "corchea": 0.5, "semicorchea": 0.5, "fusa-o-mas-corta": 0.5}  # the dot's y from the box top (sp): the space of the top hook


def rest_fits(box, kind: str | None, sp: float = SP) -> bool:
    if kind not in REST_FIT or box is None:
        return True
    lo, hi = REST_FIT[kind]
    h = (box[3] - box[1]) / sp
    return lo <= h <= hi


def rest_grow(cr: "Crop", m: np.ndarray, b0, kind: str | None, sp: float = SP, vertical: bool = True):
    """The silencio box ``b0`` grown to the pieces of the same symbol that the line removal (or a thin stroke) cut off: the components of the ink mask
    ``m`` (staff lines out) that lie over the box's columns and come within a staff line's band (gap of a line's thickness + 4 px) of the group,
    or overlap it; a piece that touches the box's left side and lies inside its rows (the left hook of a semicorchea, cut off by a line) always. Never
    taller than the kind allows. ``vertical`` False: only those side pieces. [x0, y0, x1, y1]."""
    H, W = m.shape
    hi = REST_FIT[kind][1] * sp if kind in REST_FIT else 4.6 * sp
    wx0, wx1 = max(0, int(b0[0] - 0.5 * sp)), min(W, int(b0[2] + 0.5 * sp))
    wy0, wy1 = max(0, int(b0[1] - 1.6 * sp)), min(H, int(b0[3] + 1.6 * sp))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m[wy0:wy1, wx0:wx1].astype(np.uint8), connectivity=8)
    cs = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        cs.append({"i": i, "x0": wx0 + x, "y0": wy0 + y, "x1": wx0 + x + w, "y1": wy0 + y + h, "a": int(a)})
    cb = [int(b0[0]), int(b0[1]), int(math.ceil(b0[2])), int(math.ceil(b0[3]))]
    group = []
    for c in cs:
        k = int(((lab[c["y0"] - wy0:c["y1"] - wy0, c["x0"] - wx0:c["x1"] - wx0] == c["i"])[max(0, cb[1] - c["y0"]):max(0, cb[3] - c["y0"]), max(0, cb[0] - c["x0"]):max(0, cb[2] - c["x0"])]).sum())
        if k >= 6:
            group.append(c)
    if not group:
        return list(b0)
    gap_max = cr.lw + 4
    own = [int(b0[0]), int(b0[1]), int(math.ceil(b0[2])), int(math.ceil(b0[3]))]  # the seed's own ink (a soft line removal leaves line pieces on it: not its bbox)
    # the seed comps' ink above and below the candidate's window (a hook it cut off; the lines are out of ``m``), when the whole is no bigger than a silencio
    sm = np.isin(lab, [c["i"] for c in group])
    ys_, xs_ = np.nonzero(sm)
    ys_, xs_ = ys_ + wy0, xs_ + wx0
    # the left hook of a semicorchea or a fusa that the candidate's window cut: a blob (the ink opened by a square thicker than a line), left of the box
    if kind in ("semicorchea", "fusa-o-mas-corta"):
        ko = cr.lw + 3
        so = cv2.morphologyEx(sm.astype(np.uint8), cv2.MORPH_OPEN, np.ones((ko, ko), np.uint8)) > 0
        oy_, ox_ = np.nonzero(so)
        oy_, ox_ = oy_ + wy0, ox_ + wx0
        left = (ox_ < own[0]) & (oy_ >= own[1]) & (oy_ < own[3])
        if left.any() and own[0] - int(ox_[left].min()) <= 0.6 * sp and own[2] - int(ox_[left].min()) <= 2.2 * sp:
            own[0] = int(ox_[left].min())
    out_ = (ys_ < own[1]) | (ys_ >= own[3])
    if vertical and out_.any():
        ex = [int(xs_[out_].min()), int(ys_[out_].min()), int(xs_[out_].max()) + 1, int(ys_[out_].max()) + 1]
        nb = [min(own[0], ex[0]), min(own[1], ex[1]), max(own[2], ex[2]), max(own[3], ex[3])]
        if nb[3] - nb[1] <= hi and nb[2] - nb[0] <= 2.2 * sp and ex[0] >= own[0] - 0.4 * sp and ex[2] <= own[2] + 0.4 * sp:
            own = nb
    added = []
    changed = True
    while changed:
        changed = False
        gb = _bbox([{"x0": own[0], "y0": own[1], "x1": own[2], "y1": own[3]}] + added)
        cand = []
        for c in cs:
            if c in group or c["a"] < 15 or c["x1"] - c["x0"] > 2.2 * sp or c["y1"] - c["y0"] > 3.5 * sp:
                continue
            if c["x0"] <= wx0 or c["x1"] >= wx1 or c["y0"] <= wy0 or c["y1"] >= wy1:
                continue  # a piece that goes on outside the window is another symbol (a beam, a line, a neighbour)
            if c["y1"] - c["y0"] <= cr.lw + 2 and c["x1"] - c["x0"] >= 0.8 * sp:
                continue  # a staff line's leftover
            oy = min(c["y1"], gb[3]) - max(c["y0"], gb[1])
            if oy >= 0.9 * (c["y1"] - c["y0"]) and c["a"] >= 40 and c["x0"] < gb[0] - 1 and c["x1"] >= gb[0] - 3 and c["x1"] - gb[0] <= 0.9 * sp:
                nb = _bbox([{"x0": own[0], "y0": own[1], "x1": own[2], "y1": own[3]}] + added + [c])
                if nb[2] - nb[0] <= 2.2 * sp:
                    cand.append((-1, c))
                continue
            if not vertical:
                continue
            ox = min(c["x1"], gb[2] + 0.2 * sp) - max(c["x0"], gb[0] - 0.2 * sp)
            if ox < 0.3 * (c["x1"] - c["x0"]):
                continue
            gy = max(c["y0"] - gb[3], gb[1] - c["y1"])
            if gy > gap_max or -gy > 0.35 * (c["y1"] - c["y0"]):  # a piece above or below, not one beside (a dot)
                continue
            if gy > 0:  # the gap must be a staff or ledger line's band
                ym = (gb[3] + c["y0"]) / 2 if c["y0"] > gb[3] else (c["y1"] + gb[1]) / 2
                xm = (max(c["x0"], gb[0]) + min(c["x1"], gb[2])) / 2
                if not any(b0_ - 2 <= ym <= b1_ + 2 for b0_, b1_ in cr.bands_at(xm)):
                    continue
            nb = _bbox([{"x0": own[0], "y0": own[1], "x1": own[2], "y1": own[3]}] + added + [c])
            if nb[3] - nb[1] > hi:
                continue
            cand.append((gy, c))
        if cand:
            cand.sort(key=lambda t: t[0])
            group.append(cand[0][1])
            added.append(cand[0][1])
            changed = True
    return list(_bbox([{"x0": own[0], "y0": own[1], "x1": own[2], "y1": own[3]}] + added))


def rest_dot_on_ink(cr: "Crop", sbox, kind: str | None, sp: float = SP):
    """The augmentation dot of a silencio, really on the ink: a round blob of 0.25 to 0.75 sp (the ink opened by a disc thicker than a staff line, so a
    line's piece is no dot) right of the symbol (up to 1.8 sp from its right edge), from 0.7 sp above its top to 0.5 sp below its bottom; the one
    nearest to the dot's usual place (the space of the top hook). [x0, y0, x1, y1] or None."""
    H, W = cr.ink.shape
    x0, x1 = int(max(0, sbox[2] - 0.3 * sp)), int(min(W, sbox[2] + 1.8 * sp))
    y0, y1 = int(max(0, sbox[1] - 0.7 * sp)), int(min(H, sbox[3] + 0.5 * sp))
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    k = max(5, cr.lw + 2) | 1
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    dy = REST_DOT_Y.get(kind)
    ay = sbox[1] + dy * sp if dy is not None else (sbox[1] + sbox[3]) / 2 - 0.5 * sp
    ax = sbox[2] + 0.7 * sp
    best = None
    # the blobs of the ink without lines (a dot that touches a staff line keeps its round shape there), then of the ink opened by a disc thicker
    # than a line (a dot the line removal ate a side of)
    layers = [("nl", cr.nl), ("nls", cr.nls), ("open", cr.ink), ("open", cr.img < cr.thr_loose)]
    for kind_m, ink in layers:
        sub = ink[y0:y1, x0:x1].astype(np.uint8)
        op = cv2.morphologyEx(sub, cv2.MORPH_OPEN, se) if kind_m == "open" else sub
        n, lab, st, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
        for i in range(1, n):
            x, y, w, h, a = st[i]
            if not (0.25 * sp <= w <= 0.75 * sp and 0.25 * sp <= h <= 0.75 * sp) or a < 0.55 * w * h or not (0.6 <= w / h <= 1.6):
                continue
            if kind_m == "open":  # the opened blob grown by 2 px, kept inside the ink
                full = cv2.dilate((lab == i).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))) > 0
                ys, xs = np.nonzero(full & (sub > 0))
                bx = [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]
            else:
                bx = [x0 + int(x), y0 + int(y), x0 + int(x + w), y0 + int(y + h)]
            if bx[2] - bx[0] > 0.85 * sp or bx[3] - bx[1] > 0.85 * sp:
                continue
            cx_, cy_ = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            if cx_ < sbox[2] - 0.1 * sp:
                continue
            if cx_ > sbox[2] + 1.5 * sp or (dy is not None and abs(cy_ - ay) > 1.0 * sp):
                continue
            d = math.hypot(cx_ - ax, 1.4 * (cy_ - ay))
            if best is None or d < best[0]:
                best = (d, bx)
        if best:
            return best[1]
    return None



def _stem_right_edge(ink: np.ndarray, stem: dict):
    """x of the stem's right edge as a function of the row: a line fitted to the right edge of the thin ink runs (12 px or less) on the stem's rows."""
    H, W = ink.shape
    cxs = (stem["x0"] + stem["x1"]) / 2
    ys, es = [], []
    for y in range(max(0, int(stem["y0"])), min(H, int(stem["y1"]))):
        c = int(round(cxs))
        row = ink[y]
        if not (0 <= c < W):
            continue
        if not row[c]:
            ok = [c + d for d in (-1, 1, -2, 2) if 0 <= c + d < W and row[c + d]]
            if not ok:
                continue
            c = ok[0]
        a = c
        while a > 0 and row[a - 1]:
            a -= 1
        b = c
        while b < W - 1 and row[b + 1]:
            b += 1
        if b - a + 1 <= 12:
            ys.append(y)
            es.append(b + 1)
    if len(ys) >= 8:
        ys, es = np.array(ys, float), np.array(es, float)
        ka, mb = np.polyfit(ys, es, 1)
        if np.median(np.abs(es - (ka * ys + mb))) <= 1.5 and abs(ka) < 0.12:
            return lambda y: ka * y + mb
        med = float(np.median(es))
        return lambda y: med
    x1 = float(stem["x1"])
    return lambda y: x1


def flag_on_ink(cr, stem, up: bool, n_beams: int, avoid=(), sp: float = SP, small: bool = False):
    """The WHOLE flag of a palo (every flag of it, from where it leaves the palo to the end of the tail): [x0, y0, x1, y1] or None.

    ``stem`` = {x0, x1, y0, y1} (the palo box, never moved). The ink without staff lines (soft removal, loose level) right of the palo's edge
    (the edge is fitted on the palo's own rows, so a leaning palo is taken out whole), inside a window from the tip toward the head, without
    the heads (``avoid`` boxes and the OCR heads), without thin flat strokes (staff line leftovers, the flat of a slur). A thin tail that crosses
    a staff line is joined across the line's band. The flag = the pieces that touch the palo; a flag that comes down to its head stops at it.
    """
    nl = cr.nls_loose
    H, W = nl.shape
    n = max(1, n_beams)
    k = 0.85 if small else 1.0  # a grace note's flag is smaller
    L = k * (4.2 + 0.8 * (n - 1)) * sp
    ink = cr.img < cr.thr_loose
    edge = _stem_right_edge(ink, stem)
    x1s = stem["x1"]
    wx1 = int(min(W, x1s + k * (1.3 + 0.2 * (n - 1)) * sp))
    tip = stem["y0"] if up else stem["y1"]
    wy0, wy1 = (int(tip - 0.3 * sp), int(tip + L)) if up else (int(tip - L), int(tip + 0.3 * sp))
    wy0, wy1 = max(0, wy0), min(H, wy1)
    if up:  # a flag never goes past the end of its palo at the heads
        wy1 = min(wy1, int(stem["y1"]))
    else:
        wy0 = max(wy0, int(stem["y0"]))
    if wy1 - wy0 < 4:
        return None
    wx0 = int(max(0, min(edge(wy0), edge(wy1)) - 2))
    if wx1 - wx0 < 4:
        return None
    sub = nl[wy0:wy1, wx0:wx1].copy()
    for y in range(wy0, wy1):
        sub[y - wy0, :max(0, int(math.ceil(edge(y))) + 2 - wx0)] = False
    lw = cr.lw
    s8 = sub.astype(np.uint8)
    hz = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.7 * sp)), 1))) > 0
    vt = cv2.morphologyEx(s8, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, lw + 3))) > 0
    sub &= ~(hz & ~vt)
    pad = int(0.15 * sp)
    hb = [[h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2] for h in cr.heads] + [list(b) for b in avoid]
    for a0, b0, a1, b1 in hb:
        sub[max(0, int(b0) - pad - wy0):max(0, int(b1) + pad - wy0), max(0, int(a0) - pad - wx0):max(0, int(a1) + pad - wx0)] = False
    bm = np.zeros(sub.shape, bool)
    for b0, b1 in cr.bands_at(x1s + 0.5 * sp):
        bm[max(0, b0 - wy0):max(0, b1 - wy0), :] = True
    s8 = sub.astype(np.uint8)
    d_gap = cv2.dilate(s8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) > 0  # a thin tail with a hole of a few px
    d_band = cv2.dilate(s8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0  # a tail that crosses a staff line (its band is cut out)
    cnt, lab = cv2.connectedComponents((d_gap | (d_band & bm)).astype(np.uint8), connectivity=8)
    keep = []
    for k in range(1, cnt):
        ys_, xs_ = np.nonzero((lab == k) & sub)
        if len(ys_) < 8:
            continue
        if any(xx + wx0 - edge(yy + wy0) <= 5 for yy, xx in zip(ys_, xs_)):
            keep.append(k)
    if not keep:
        return None
    ys_, xs_ = np.nonzero(np.isin(lab, keep) & sub)
    return [int(max(0, edge(wy0 + ys_.min()))), wy0 + int(ys_.min()), wx0 + int(xs_.max()) + 1, wy0 + int(ys_.max()) + 1]


def blob_near(nl: np.ndarray, cx: float, cy: float, win, max_w: float, max_h: float, min_area: int = 5, seed_r: float = 0.5 * SP, grow: float = 0.0,
              min_h: float = 0.0, min_w: float = 0.0, grow_y: float = 0.0, filt: bool = False):
    """The blob(s) of the symbol around a point: [x0, y0, x1, y1] or None.

    Seeds: components of the window whose box comes within ``seed_r`` of (cx, cy); they are joined with components that come within ``grow`` px
    horizontally (a double flat, a two-digit number) or ``grow_y`` px vertically (a digit cut by a staff line). None when the result is bigger
    than max_w x max_h or smaller than min_h x min_w.
    """
    cs, _, _ = comps(nl, win, min_area=min_area)
    if not cs:
        return None

    def dist(c):
        dx = max(c["x0"] - cx, 0, cx - c["x1"])
        dy = max(c["y0"] - cy, 0, cy - c["y1"])
        return math.hypot(dx, dy)

    seeds = [c for c in cs if dist(c) <= seed_r]
    if not seeds:
        return None
    seeds.sort(key=dist)
    group = [seeds[0]]
    if grow > 0 or grow_y > 0:
        changed = True
        while changed:
            changed = False
            for c in cs:
                if c in group:
                    continue
                gb = _bbox(group)
                gx = max(c["x0"] - gb[2], gb[0] - c["x1"])
                gy = max(c["y0"] - gb[3], gb[1] - c["y1"])
                ox = min(c["x1"], gb[2]) - max(c["x0"], gb[0])
                oy = min(c["y1"], gb[3]) - max(c["y0"], gb[1])
                ch, cw = c["y1"] - c["y0"], c["x1"] - c["x0"]
                sh = seeds[0]["y1"] - seeds[0]["y0"]
                # a sign next to a sign of a similar height; a piece above / below that sits over the group's columns (a digit cut by a staff line)
                side = grow > 0 and gx <= grow and oy > 0 and ch >= (0.6 * sh if filt else 0)
                stack = (grow_y > 0 and gy <= grow_y and ox >= (0.5 * min(cw, gb[2] - gb[0]) if filt else 0) and ox > 0
                         and (cw <= 1.0 * (gb[2] - gb[0]) + 2 if filt else True))
                if side or stack:
                    group.append(c)
                    changed = True
    b = _bbox(group)
    if b[2] - b[0] > max_w or b[3] - b[1] > max_h or b[3] - b[1] < min_h or b[2] - b[0] < min_w:
        return None
    return b


def trino_on_ink(nl: np.ndarray, hx: float, y_top: float, y_bot: float, erase=(), kind: str = "tr", sp: float = SP):
    """The trill sign near a note: [x0, y0, x1, y1] or None.

    ``hx``: the x of the note; the sign lies above ``y_bot`` (the top of the head or of the pentagrama) and at most 5 sp higher than it
    (``y_top`` = the top of the search), within 1.6 sp of hx. The ink of heads, stems, signs, digits and beams (``erase`` boxes) is taken out
    first. Components 0.3 to 2.4 sp high are chained left to right (gap under 0.45 sp: the letters, then the wavy line); a ``tr`` chain starts with
    letters of 0.8 sp or more, a zigzag chain is a wavy line (under 1 sp high, at least 0.8 sp wide). The nearest chain to hx wins.
    """
    H, W = nl.shape
    m = _erase(nl, erase, 1) if erase else nl
    win = _ibox([hx - 2.0 * sp, y_top, hx + 9 * sp, y_bot])
    cs, _, _ = comps(m, win, min_area=12)
    cs = [c for c in cs if 0.3 * sp <= c["y1"] - c["y0"] <= 2.4 * sp and c["x1"] - c["x0"] <= 14 * sp and c["x1"] >= hx - 1.6 * sp and c["x0"] <= hx + 1.6 * sp
          and c["y1"] <= y_bot + 2]
    best = None
    for seed in cs:
        chain = [seed]
        changed = True
        while changed:
            changed = False
            gb = _bbox(chain)
            for c in cs:
                if c in chain:
                    continue
                if max(c["x0"] - gb[2], gb[0] - c["x1"]) <= 0.45 * sp and min(c["y1"], gb[3]) - max(c["y0"], gb[1]) > -0.2 * sp:
                    chain.append(c)
                    changed = True
        ub = _bbox(chain)
        h, w = ub[3] - ub[1], ub[2] - ub[0]
        ink_in = sum(c["area"] for c in chain)
        if h > 2.6 * sp or ink_in < 40 or w < 0.7 * sp:
            continue
        if kind == "tr" and h < 0.7 * sp:
            continue
        if kind == "zz" and (h > 1.2 * sp or w < 0.8 * sp):
            continue
        d = abs((ub[0] + ub[2]) / 2 - hx) if (ub[0] + ub[2]) / 2 > hx else abs(ub[0] - hx)
        key = (d, -ink_in)
        if best is None or key < best[0]:
            best = (key, ub)
    return best[1] if best else None


def clip_ink_box(nl: np.ndarray, box, pad: int = 1, min_area: int = 4):
    """Tight box of the ink of ``nl`` inside the matcher's box (clipped to it, padded by ``pad`` px): None when there is none."""
    H, W = nl.shape
    b = _ibox(box)
    b = [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]
    cs, _, _ = comps(nl, b, min_area=min_area)
    if not cs:
        return None
    ub = _bbox(cs)
    return ub


def octava_line_to_its_end(cr, box, sp: float = SP):
    """The dashed line of an octava to its real end: the box of ``marks.py`` ends at the last dash its chain found; the dashes that follow on the
    raw ink (blobs under 0.4 sp tall on the line's level, each within 2 sp of the one before and 3.5 px of its level) belong to the line, up to the
    crop's edge. Returns the box grown to them."""
    H, W = cr.ink.shape
    x0, y0, x1, y1 = box
    ly = (y0 + y1) / 2
    win = [int(x1) - 2, int(ly - 14), W, int(ly + 14)]
    cs, _, _ = comps(cr.ink, win, min_area=3)
    ds = [c for c in cs if c["y1"] - c["y0"] <= 0.4 * sp and c["x1"] - c["x0"] <= 1.8 * sp and abs((c["y0"] + c["y1"]) / 2 - ly) <= 4 and c["x0"] >= x1 + 1]
    ds.sort(key=lambda c: c["x0"])
    last, yl = x1, ly
    out = list(box)
    for d in ds:
        if d["x0"] - last <= 2.0 * sp and abs((d["y0"] + d["y1"]) / 2 - yl) <= 3.5:
            last = max(last, d["x1"])
            yl = (d["y0"] + d["y1"]) / 2
            out = [out[0], min(out[1], d["y0"]), max(out[2], d["x1"]), max(out[3], d["y1"])]
    return out


# ------------------------------------------------------------------------------------------------ parentheses


def parentheses_around(nl: np.ndarray, sbox, lw: int, sp: float = SP) -> bool:
    """Two thin arcs, one at each side of a sign (box ``sbox``), bowing outwards."""
    x0, y0, x1, y1 = sbox
    win = [int(x0 - 0.9 * sp), int(y0 - 0.9 * sp), int(x1 + 0.9 * sp), int(y1 + 0.9 * sp)]
    cs, lab, (ox, oy) = comps(nl, win, min_area=8)

    def arc(c, side):
        h, w = c["y1"] - c["y0"], c["x1"] - c["x0"]
        if not (1.2 * sp <= h <= 4.0 * sp and 0.15 * sp <= w <= 0.6 * sp):
            return False
        if side == "L" and not (c["x1"] <= x0 + 2 and x0 - c["x1"] <= 0.7 * sp):
            return False
        if side == "R" and not (c["x0"] >= x1 - 2 and c["x0"] - x1 <= 0.7 * sp):
            return False
        sub = (lab[c["y0"] - oy:c["y1"] - oy, c["x0"] - ox:c["x1"] - ox] == c["lab"])
        mid = sub[sub.shape[0] // 3: 2 * sub.shape[0] // 3]
        ends = np.concatenate([sub[:max(2, sub.shape[0] // 6)], sub[-max(2, sub.shape[0] // 6):]])
        def cx(m):
            xs = np.nonzero(m)[1]
            return float(xs.mean()) if xs.size else None
        cm, ce = cx(mid), cx(ends)
        if cm is None or ce is None:
            return False
        return (cm < ce - 1.0) if side == "L" else (cm > ce + 1.0)

    return any(arc(c, "L") for c in cs) and any(arc(c, "R") for c in cs)


# ------------------------------------------------------------------------------------------------ measuring one record

BEAMS = {8: 1, 16: 2, 32: 3, 64: 4}


def _erase(nl: np.ndarray, boxes, pad: int = 1) -> np.ndarray:
    out = nl.copy()
    H, W = out.shape
    for b in boxes:
        x0, y0, x1, y1 = int(max(0, b[0] - pad)), int(max(0, b[1] - pad)), int(min(W, b[2] + pad)), int(min(H, b[3] + pad))
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = False
    return out


class Measurer:
    """Measures the parts of the records of one crop (caches the stems)."""

    def __init__(self, cr: Crop):
        self.cr = cr
        self.stem_cache: dict[int, dict | None] = {}
        self.ink_cache: dict[tuple, dict | None] = {}  # the palos measured by palos.py (match.py's parts): keyed by (x, tip)
        self.counts = Counter()  # ink confirmation counters: (label, ok/no)

    def ink_stem(self, sd: dict):
        """The palo of a part or of a beam segment (``box`` from ``palos.py``, never moved) as {x0, x1, y0, y1}."""
        key = (round(sd["x"], 1), round(sd["tip"], 1))
        if key not in self.ink_cache:
            b = sd.get("box")
            self.ink_cache[key] = {"x0": int(b[0]), "y0": int(b[1]), "x1": int(b[2]), "y1": int(b[3])} if b else None
        return self.ink_cache[key]

    # -- the record
    def measure(self, rec: dict) -> dict:
        cr, nl = self.cr, self.cr.nl
        cat, parts = rec["categoria"], rec["parts"]
        out = [None] * len(parts)
        info = {"extra_levels": 0, "stubs_expected": 0, "stubs_missing": 0, "beam_levels": [], "slope": None, "min_gap_sp": None, "dropped": None, "add_rasgos": [], "del_rasgos": [], "sub": None, "bracket": False}
        ink_stems = []  # the palos of the record (palos.py)
        for i, p in enumerate(parts):
            if p["label"] == "palo":
                st = self.ink_stem(p["stem"])
                ink_stems.append(st)
                out[i] = self._mk(p, [st["x0"], st["y0"], st["x1"], st["y1"]])

        for i, p in enumerate(parts):
            lab = p["label"]
            if out[i] is not None:
                continue
            b = p["box"]
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            if lab == "cabeza":
                st = None
                if p.get("ocr") and ink_stems:
                    hw = cr.heads[p["ocr"][1]]
                    near = [t for t in ink_stems if abs((t["x0"] + t["x1"]) / 2 - hw["x"]) <= 0.9 * hw["w"] and t["y0"] - hw["h"] <= hw["y"] <= t["y1"] + hw["h"]]
                    st = min(near, key=lambda t: abs((t["x0"] + t["x1"]) / 2 - hw["x"])) if near else None
                hollow = cr.heads[p["ocr"][1]].get("kind") != "filled" if p.get("ocr") else False
                w0, h0 = b[2] - b[0], b[3] - b[1]
                hb = head_on_ink(nl, b, (st["x0"], st["x1"]) if st else None, cr.lw, bands=cr.bands_at(cx), hollow=hollow, bridge=cat != "grupos")
                if hb is not None and hb[2] - hb[0] < 0.75 * w0:  # the lines taken out ate a side of the head: the ink with the soft line removal
                    hs = head_on_ink(cr.nls, b, (st["x0"], st["x1"]) if st else None, cr.lw, bands=cr.bands_at(cx), hollow=hollow, bridge=cat != "grupos")
                    if hs is not None and hb[2] - hb[0] < hs[2] - hs[0] <= 1.2 * w0:
                        hb = [hs[0], hb[1], hs[2], hb[3]]
                if hb is not None:
                    if not (0.5 * w0 <= hb[2] - hb[0] <= 1.7 * w0 and 0.5 * h0 <= hb[3] - hb[1] <= 1.7 * h0):
                        hb = None
                out[i] = self._mk(p, hb)
            elif lab == "gancho":
                st, up = self.ink_stem(p["stem"]), p["stem"]["up"]
                fb = None
                if st is not None:
                    n = BEAMS.get(rec["fields"].get("figure"), 1)
                    avoid = [q["box"] for q in out if q is not None and q["label"] == "cabeza"] + [pp["box"] for pp in parts if pp["label"] == "cabeza"]
                    fb = flag_on_ink(cr, st, up, n, avoid, small=rec["categoria"] == "notas-de-adorno")
                out[i] = self._mk(p, fb)
            elif lab in ("puntillo", "picado") and cat == "silencios":
                rb = next((q["box"] for q in out if q is not None and q["label"] == "silencio"), None)
                db = rest_dot_on_ink(cr, rb, rec.get("subgrupo")) if rb is not None else None
                out[i] = self._mk(p, db)
                if db is None:  # no dot on the ink: no puntillo box and no con-puntillo (the user, 2026-12-09)
                    out[i]["drop"] = True
                    info["del_rasgos"].append("con-puntillo")
            elif lab in ("puntillo", "picado"):
                out[i] = self._mk(p, dot_on_ink(cr.ink, nl, cx, cy, cr.lw))
            elif lab == "alteracion":
                out[i] = self._mk(p, self._sign(p, f'{p.get("sign")}:{p["ocr"][1]}', info))
            elif lab == "signo-armadura":
                out[i] = self._mk(p, self._sign(p, f'{rec["key"]}:{p["n"]}', info))
            elif lab == "texto":
                out[i] = self._mk(p, p["box"])  # the box of ``texto.py`` is already measured on the ink
            elif lab in ("silencio", "ligadura"):
                kind = rec.get("subgrupo") if cat == "silencios" else None
                rb = self._rest(p, kind)
                out[i] = self._mk(p, rb)
                if kind is not None and rb is not None and not rest_fits(rb, kind):
                    info["review"] = f"silencio box does not fit its kind ({kind}): {(rb[3] - rb[1]) / SP:.1f} sp high"
            elif lab in ("clave", "octava-numero", "octava-linea"):
                ob = clip_ink_box(cr.nls, b, pad=1, min_area=4)
                if lab == "octava-linea" and ob is not None:
                    ob = octava_line_to_its_end(cr, ob)
                out[i] = self._mk(p, ob)
            elif lab == "trino":
                out[i] = self._trino(rec, p)
            elif lab not in ("grupo", "armadura", "linea-gruesa"):
                out[i] = self._mk(p, clip_ink_box(cr.nls, b, pad=1, min_area=4))
            # grupo / armadura / linea-gruesa: below

        if cat in ("grupos", "notas-de-adorno"):
            self._beams(rec, parts, out, info)
        for i, p in enumerate(parts):
            if p["label"] == "armadura":
                mem = [q for q in out if q and q["label"] == "signo-armadura"]
                conf = [q for q in mem if q["ink"]]
                out[i] = self._mk(p, _union([q["box"] for q in conf]) if conf else None, ink_ok=len(conf) == len(mem) and bool(mem))
        for i, p in enumerate(parts):
            if p["label"] == "grupo":
                mem = [q for q in out if q and q["label"] in ("cabeza", "palo", "linea-gruesa")]
                conf = [q for q in mem if q["ink"]]
                out[i] = self._mk(p, _union([q["box"] for q in mem]) if mem else None, ink_ok=len(conf) == len(mem) and bool(mem))
        out = [q if q is not None else self._mk(parts[i], None) for i, q in enumerate(out)]
        out = [q for q in out if not q.pop("drop", False)]
        if cat != "silencios":  # a puntillo or picado box the ink did not confirm holds nothing: no box (README 7); an element made of it is no sample
            info["dots_unconfirmed"] = sum(1 for q in out if q["label"] in ("puntillo", "picado") and not q["ink"])
            out = [q for q in out if q["label"] not in ("puntillo", "picado") or q["ink"]]
        for q in out:
            self.counts[(q["label"], "ok" if q["ink"] else "no")] += 1
        if cat == "alteraciones":
            q = out[0]
            if q["ink"] and parentheses_around(nl, q["box"], cr.lw):
                info["add_rasgos"].append("entre-parentesis")
        return {"parts": out, "info": info}

    def _mk(self, p: dict, box, ink_ok: bool | None = None) -> dict:
        q = {k: v for k, v in p.items() if k in ("label", "name", "place", "staff", "sign", "n", "natural", "level")}
        if box is None:
            q["box"] = _ibox(p["box"])
            q["ink"] = False
        else:
            q["box"] = [int(round(v)) for v in box]
            q["ink"] = True if ink_ok is None else ink_ok
        q["_matcher_box"] = p["box"]
        if "ocr" in p:
            q["_ocr"] = p["ocr"]
        return q

    def _rest_blobs(self, nl: np.ndarray, b, pad: float = 0.15 * SP):
        """Every blob of the ink ``nl`` (staff lines out) inside the candidate's box + ``pad`` that overlaps the candidate, so a rest cut in two by a
        staff line is ONE box. The blobs are joined across a gap of up to 4 px (the width of a line taken out) before they are taken; only the ink
        inside the window counts."""
        H, W = nl.shape
        x0, y0, x1, y1 = int(max(0, b[0] - pad)), int(max(0, b[1] - pad)), int(min(W, b[2] + pad)), int(min(H, b[3] + pad))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return None
        sub = nl[y0:y1, x0:x1].astype(np.uint8)
        n, lab = cv2.connectedComponents(cv2.dilate(sub, np.ones((5, 3), np.uint8)), connectivity=8)
        cb = [int(b[0]) - x0, int(b[1]) - y0, int(math.ceil(b[2])) - x0, int(math.ceil(b[3])) - y0]
        core = np.zeros(sub.shape, bool)
        core[max(0, cb[1]):max(0, cb[3]), max(0, cb[0]):max(0, cb[2])] = True
        keep = [k for k in range(1, n) if int(((lab == k) & (sub > 0) & core).sum()) >= 8]
        if not keep:
            return None
        m = np.isin(lab, keep) & (sub > 0)
        ys, xs = np.nonzero(m)
        return [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]

    def _rest(self, p: dict, kind: str | None = None):
        """The box of a silencio (or of a slur piece that looks like one) on the ink: the symbol WHOLE (every hook, the whole tail), nothing of another
        symbol. First the blobs of the candidate (``_rest_blobs``), then the pieces the line removal cut off (``rest_grow``) on the soft and on the loose
        ink (a grey scan's thin tail); the first box whose height fits the labelled ``kind`` (``REST_FIT``) wins, else the one nearest to the range
        (the sample goes to review)."""
        cr = self.cr
        b = p["box"]
        base = self._rest_blobs(cr.nls, b)
        if kind is None or kind not in REST_FIT:
            return base
        lo, hi = REST_FIT[kind]
        full = base is not None and REST_FULL[kind] <= (base[3] - base[1]) / SP <= hi  # as tall as the kind usually is: the ink is the whole symbol (but a hook)
        cands = []
        for m0, m in ((cr.nls, cr.nl),) if full else ((cr.nls, cr.nl), (cr.nls_loose, cr.nl_loose)):
            b0 = self._rest_blobs(m0, b) or base
            if b0 is None:
                continue
            cands.append(rest_grow(cr, m, b0, kind, vertical=not full))
        if full:
            return cands[0] if cands else base
        if base is not None:
            cands.append(base)
        if not cands:
            return None

        def dist(bx):
            h = (bx[3] - bx[1]) / SP
            return 0.0 if lo <= h <= hi else min(abs(h - lo), abs(h - hi))

        # the first (the soft ink, grown) that fits keeps; else the nearest to the range
        for bx in cands:
            if dist(bx) == 0.0:
                return bx
        return min(cands, key=dist)

    def _sign(self, p: dict, key: str, info: dict):
        """The box of a sign (an alteración, or one sign of an armadura) as ``alteraciones.py`` segmented it on the ink; a sign it is not sure of has
        no box, and its record is dropped (``info["sign_rejected"]``): never an approximate box (the user, 2026-12-10)."""
        from aitu_backend.ocr.granular import alteraciones

        box, why = alteraciones.box(self.cr.id, key)
        if why:
            info["sign_rejected"] = why
        return box

    def _trino(self, rec: dict, p: dict):
        """The box of a trino (the whole ``tr``, both letters, with its wavy line for a ``trzz``; the zigzag alone for a ``zz``) as ``texto.py``
        found and read it (``match/trino/<crop>.json``, the recogniser read the letters of every ``tr``). No box there = not a trino: the record
        is dropped (a fingering digit, a dynamic or a slur taken for a sign must never become a sample)."""
        from aitu_backend.ocr.granular import texto

        box = texto.load_trinos(self.cr.id).get(rec["key"])
        if box is None or (self.cr.id, rec["key"]) in texto.TRINO_DROP:
            return self._mk(p, None)
        return self._mk(p, box)

    def _beams(self, rec, parts, out, info):
        """The ONE ``linea-gruesa`` box of the grupo and its shapes, exactly as ``grupos.py`` measured them on the ink (``match.py``)."""
        for i, p in enumerate(parts):
            if p["label"] != "linea-gruesa":
                continue
            out[i] = self._mk(p, p["box"])
            out[i]["polys"] = p["polys"]
            for b in p["polys"]:
                xs, ys = [q[0] for q in b["points"]], [q[1] for q in b["points"]]
                (xa, ya), (xb, yb) = b["points"][0], b["points"][1]
                info["beam_levels"].append({"level": b["level"], "box": [min(xs), min(ys), max(xs), max(ys)], "slope": round((yb - ya) / max(xb - xa, 1e-6), 3),
                                            **({"stub": True} if b["stub"] else {})})
            info["slope"] = p["slope"]
            if p["gap"] is not None:
                info["min_gap_sp"] = round(p["gap"] / SP, 3)
            info["foreign_beams"] = p.get("foreign", 0)
            info["review"] = p.get("review")
            info["stubs_expected"] = sum(1 for b in p["polys"] if b["stub"])


# ------------------------------------------------------------------------------------------------ one crop: tiles, boxes, rasgos

ADD_LABELS = {  # OCR detections of a crop that a box label explains: label -> (OCR key, box labels that explain it)
    "cabeza": ("heads", ("cabeza",)),
    "palo": ("stems", ("palo",)),
    "puntillo": ("dots", ("puntillo", "picado")),
    "alteracion": ("signs", ("alteracion",)),
    "clave": ("clefs", ("clave",)),
    "texto": ("digits", ("texto",)),
}


@lru_cache(maxsize=1)
def categories():
    from aitu_backend.ocr.granular.schema import load_categories
    return load_categories()


def _ocr_box(key: str, d: dict):
    if key == "heads":
        return [d["x"] - d["w"] / 2, d["y"] - d["h"] / 2, d["x"] + d["w"] / 2, d["y"] + d["h"] / 2]
    if key == "stems":
        return [d["x"] - 2, d["y0"], d["x"] + 2, d["y1"]]
    if key == "dots":
        return [d["x"] - 0.15 * SP, d["y"] - 0.15 * SP, d["x"] + 0.15 * SP, d["y"] + 0.15 * SP]
    if key == "signs":
        return [d["x"] - 0.4 * SP, d["y"] - 0.9 * SP, d["x"] + 0.4 * SP, d["y"] + 0.9 * SP]
    if key == "digits":
        return [d["x"] - 0.3 * SP, d["y"] - 0.4 * SP, d["x"] + 0.3 * SP, d["y"] + 0.4 * SP]
    if key == "clefs":
        return [d["x"] - 1.2 * SP, d["y0"], d["x"] + 1.2 * SP, d["y1"]]
    return None


def tile_box_of(cr: Crop, rec: dict, boxes: list) -> list[int]:
    """The tile of a record (README 7): union of the part boxes + 1.5 sp, widened in y to the five lines of every pentagrama (+ 0.5 sp)."""
    u = _union(boxes)
    x0, y0, x1, y1 = u[0] - 1.5 * SP, u[1] - 1.5 * SP, u[2] + 1.5 * SP, u[3] + 1.5 * SP
    for name in rec.get("staves", []):
        if name in cr.names:
            top, bot = cr.staff_band(name, x0, x1)
            y0, y1 = min(y0, top - 0.5 * SP), max(y1, bot + 0.5 * SP)
    x0, y0, x1, y1 = math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1)
    return [max(0, x0), max(0, y0), min(cr.W, x1), min(cr.H, y1)]


def with_whole_signs(cr: Crop, tb: list, signs: list) -> list[int]:
    """The tile made bigger so that a sign at its border, at least 30 % inside, is whole in it (a sign's box is never cut: the user, 2026-12-10)."""
    out = list(tb)
    for _ in range(len(signs) + 1):  # a bigger tile can reach one more sign
        cut = [b for b in signs if 0.3 * _area(b) <= _inter(b, out) < _area(b)]
        if not cut:
            break
        out = _clip_box(_union([out] + [[b[0] - 6, b[1] - 6, b[2] + 6, b[3] + 6] for b in cut]), cr.W, cr.H)
    return _ibox(_clip_box(out, cr.W, cr.H))


SIL_LABELS = GRAN / "match" / "silencio-labels.jsonl"
LABELLED_BY = "gpt-6.2-sol low"


@lru_cache(maxsize=1)
def rejected() -> set:
    """The ids of the samples seen wrong by eye (the user's or the orchestrator's) and not fixed: ``dataset/granular/rejected.jsonl``."""
    p = GRAN_DS / "rejected.jsonl"
    return {json.loads(x)["id"] for x in open(p, encoding="utf-8") if x.strip()} if p.is_file() else set()


@lru_cache(maxsize=1)
def silencio_labels() -> dict:
    """crop -> {key: labels row} of the silencio candidates labelled by the LLM (``silencio-labels.jsonl``); {} when the file is not there."""
    out: dict[str, dict] = defaultdict(dict)
    if SIL_LABELS.is_file():
        for line in open(SIL_LABELS, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                out[r["crop"]][r["key"]] = r
    return dict(out)


def apply_silencio_labels(cid: str, recs: list, labels: dict | None = None) -> list:
    """The records of a crop with its silencio candidates turned into what the labels say (README section 2, orchestrator 2026-12-09).

    ``que`` = silencio: a full record of ``silencios`` with the label as subgrupo (status of the labels file: auto / to-review), source
    ``haiku`` (the schema's generic LLM value; ``fields.labelled_by`` names the model), ``fields.kind_guess``; ``con-puntillo`` (and a
    ``puntillo`` box) only when the labeller said puntillo. ``que`` = ligadura: a full record of ``otros/ligadura``, the part labelled
    ``ligadura``, status auto. ``que`` = otro: no record. A candidate with no label stays a candidate (no sample)."""
    lab = (labels if labels is not None else silencio_labels()).get(cid, {})
    out = []
    for r in recs:
        if r.get("categoria") != "silencios" or r.get("match") != "candidate":
            out.append(r)
            continue
        row = lab.get(r["key"])
        if row is None or row["que"] == "otro":
            continue
        r = json.loads(json.dumps(r))
        r["source"] = "haiku"
        r["fields"]["labelled_by"] = LABELLED_BY
        r["fields"]["kind_guess"] = row["kind_guess"]
        r["match"] = "full"
        if row["que"] == "ligadura":
            r["categoria"], r["subgrupo"], r["rasgos"], r["status"] = "otros", "ligadura", [], "auto"
            for q in r["parts"]:
                q["label"] = "ligadura"
        elif row["que"] == "silencio":
            r["subgrupo"], r["status"] = row["label"], row["status"] if row["status"] in ("auto", "to-review") else "to-review"
            if row.get("sol", {}).get("puntillo"):
                b = r["parts"][0]["box"]
                ym = (b[1] + b[3]) / 2
                r["rasgos"] = ["con-puntillo"]
                r["parts"].append({"label": "puntillo", "box": [b[2] + 2, ym - 0.4 * SP, b[2] + 2 + 0.9 * SP, ym + 0.4 * SP], "ocr": None, "est": "right of the rest"})
        else:
            continue
        out.append(r)
    return out


def rests_in_grupo(rec: dict, parts: list, rests: list) -> bool:
    """README 3 ``con-silencio``: a confirmed silencio whose box lies inside the grupo's x range (first to last stem), in a pentagrama of the
    grupo, and between the beam line and the far side of the heads. ``parts``: the measured parts of the grupo (crop px); ``rests``: [(staff,
    box)] of the confirmed silencios of the crop."""
    stems = sorted((q["box"][0] + q["box"][2]) / 2 for q in parts if q["label"] == "palo")
    heads = [q["box"] for q in parts if q["label"] == "cabeza"]
    segs = [sg for q in rec["parts"] if q["label"] == "linea-gruesa" for sg in q.get("segments", [])]
    if len(stems) < 2 or not heads or not segs:
        return False
    xa, xb = stems[0], stems[-1]
    tips = sorted({(e["x"], e["tip"]) for sg in segs for e in (sg["a"], sg["b"])})
    for staff, b in rests:
        if staff not in rec["staves"]:
            continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not (xa <= cx <= xb):
            continue
        ty = float(np.interp(cx, [t[0] for t in tips], [t[1] for t in tips]))
        lo, hi = min(ty, min(h[1] for h in heads)), max(ty, max(h[3] for h in heads))
        if lo <= cy <= hi:
            return True
    return False


def normalise_records(recs: list) -> list:
    """The matcher's records in the layout of README section 2 (the old files say ``puntillos-y-numeros``): a tuplet number is no record here (the
    text boxes come from ``texto.py``, which locates the truth's numbers itself), the rest of ``puntillos-y-numeros`` is ``puntillos``."""
    from aitu_backend.ocr.granular import texto

    out = []
    for r in recs:
        if r.get("categoria") == "octavas" and not texto.octava_ok(r["crop"], r["key"]):
            continue  # the number of the pack was not read as an octava number: no octava
        if r.get("categoria") == "puntillos-y-numeros":
            if r.get("subgrupo") in ("numero-de-tresillo", "numero-con-corchete"):
                continue
            r = dict(r, categoria="puntillos")
        elif r.get("categoria") == "otros" and r.get("subgrupo") == "texto":
            continue
        out.append(r)
    return out


def texto_records(cid: str) -> list:
    """One ``otros/texto`` record per text box of ``match/texto/<crop>.json`` (they come after every record of the matchers: the sample numbers
    of the other ``otros`` do not move)."""
    from aitu_backend.ocr.granular import texto

    return [{"crop": cid, "key": f"otros:texto:{i}", "categoria": "otros", "subgrupo": "texto", "rasgos": [], "match": "full", "staves": [],
             "parts": [{"label": "texto", "box": t["box"], "ocr": None}], "fields": {"text": t["text"], "conf": t["conf"], "source": t["source"]}, "truth": []}
            for i, t in enumerate(texto.load(cid))]


def _tile_polys(polys: list, tx: int, ty: int) -> list:
    """The shapes of a ``linea-gruesa`` box (crop pixels) in tile pixels."""
    return [{"level": b["level"], "stub": b["stub"], "points": [[round(x - tx, 1), round(y - ty, 1)] for x, y in b["points"]]} for b in polys]


def line_key(cid: str) -> str:
    """The pdf page and línea of a crop (crop ids end in __p0050__l5__c5)."""
    return cid.rsplit("__c", 1)[0]


def _touch(a, b, tol: float = 2) -> bool:
    return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3]) <= tol


def _loose_heads(parts: list) -> bool:
    """A palo that touches no head of its record, or a head that touches no palo (nor a head that does: a chord with heads on both sides)."""
    palos = [q["box"] for q in parts if q["label"] == "palo"]
    heads = [q["box"] for q in parts if q["label"] == "cabeza"]
    if not palos or not heads:
        return False
    on = [any(_touch(h, p) for p in palos) for h in heads]
    if any(not any(_touch(h, p) for h in heads) for p in palos):
        return True
    return any(not o and not any(o2 and _touch(h, h2) and any(_touch(h, p, 14) for p in palos) for o2, h2 in zip(on, heads)) for o, h in zip(on, heads))


def _palo_of_head_inside(palo: dict, parts: list, tb) -> bool:
    """The palo shows 0.4 spaces or more inside the tile, and the box of one of its heads is in the tile."""
    b = palo["box"]
    y0, y1 = max(b[1], tb[1]), min(b[3], tb[3])
    if y1 - y0 < 0.4 * SP or b[0] < tb[0] or b[2] > tb[2]:
        return False
    for h in parts:
        hb = h["box"]
        if h["label"] == "cabeza" and _inter(hb, tb) >= 0.7 * _area(hb) and max(hb[0] - b[2], b[0] - hb[2]) <= 4 and max(hb[1] - y1, y0 - hb[3]) <= 4:
            return True
    return False


def match_dir(sub: str) -> Path:
    """``match/units`` or ``match/marks``: the one of the trial folder (``--out-root``) when it has it, else the live one."""
    if OUT_ROOT is not None and (OUT_ROOT / "match" / sub).is_dir():
        return OUT_ROOT / "match" / sub
    return GRAN / "match" / sub


def crop_candidates(cid: str, recs: list | None = None) -> dict:
    """Measure every full record of a crop and build its candidate samples (no split, no selection yet).

    ``recs``: the records to use instead of the matchers' files (the silencios that Haiku labelled will come this way)."""
    res = {"crop": cid, "samples": [], "counts": Counter(), "dropped": Counter(), "error": None}
    try:
        cr = Crop(cid)
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
        return res
    row = cr.row
    if recs is None:
        recs = []
        for sub in ("units", "marks"):
            p = match_dir(sub) / f"{cid}.json"
            if p.is_file():
                recs += json.loads(p.read_text())
        recs = apply_silencio_labels(cid, recs)
    recs = normalise_records(recs) + texto_records(cid)
    cats = categories()["categorias"]
    m = Measurer(cr)
    nbycat = Counter()
    items = []
    for rec in recs:
        if rec.get("match") != "full":
            continue
        nbycat[rec["categoria"]] += 1
        n = nbycat[rec["categoria"]]
        if f"{cid}#{rec['categoria']}-{n}" in rejected():
            res["dropped"][(rec["categoria"], "rejected-by-eye")] += 1
            continue
        r = m.measure(rec)
        if r["info"].get("sign_rejected"):
            res["dropped"][(rec["categoria"], "sign: " + r["info"]["sign_rejected"])] += 1
            continue
        items.append((n, rec, r))
    # the confirmed silencios of the crop (for the rasgo con-silencio of the grupos)
    rests = [(rec["staves"][0], q["box"]) for n_, rec, r in items if rec["categoria"] == "silencios" for q in r["parts"] if q["label"] == "silencio" and q["ink"]]
    # the trinos that the ink and the recogniser did not confirm are dropped (2026-12-09: whatever the matcher located them by)
    keep = []
    for n, rec, r in items:
        if rec["categoria"] == "otros" and str(rec.get("subgrupo", "")).startswith("trino") and not all(q["ink"] for q in r["parts"]):
            res["dropped"][("otros", "trino-not-confirmed")] += 1
            continue
        keep.append((n, rec, r))
    # a head that stands on no palo, or a palo with no head: no sample (README 7, every head has a palo)
    items, keep = keep, []
    for n, rec, r in items:
        if rec["categoria"] in ("figuras-sueltas", "grupos", "notas-de-adorno") and _loose_heads(r["parts"]):
            res["dropped"][(rec["categoria"], "head-off-its-palo")] += 1
            continue
        keep.append((n, rec, r))
    items, keep = keep, []
    for n, rec, r in items:
        if r["info"].get("dots_unconfirmed") and rec["categoria"] in ("figuras-sueltas", "puntillos"):
            res["dropped"][(rec["categoria"], "puntillo-not-on-the-ink")] += 1
            continue
        keep.append((n, rec, r))
    for n, rec, r in keep:
        cat = rec["categoria"]
        catd = cats[cat]
        parts = r["parts"]
        sub = r["info"]["sub"] or rec["subgrupo"]
        if sub not in catd["subgrupos"]:
            res["dropped"][(cat, "unknown-subgrupo")] += 1
            continue
        rasgos = [x for x in rec.get("rasgos", []) if x in catd["rasgos"] and not (cat == "claves" and x == "pequena")]
        rasgos = [x for x in rasgos if x not in ("inclinadas-arriba", "inclinadas-abajo", "muy-juntas")]
        for x in r["info"]["add_rasgos"]:
            if x in catd["rasgos"] and x not in rasgos:
                rasgos.append(x)
        rasgos = [x for x in rasgos if x not in r["info"]["del_rasgos"]]
        inf = r["info"]
        fields = dict(rec.get("fields", {}))
        if cat in ("grupos",):
            sl, gp = inf["slope"], inf["min_gap_sp"]
            if sl is not None:
                fields["slope"] = sl
                if "inclinadas-arriba" in catd["rasgos"] and sl < -SLOPE_THR:
                    rasgos.append("inclinadas-arriba")
                if "inclinadas-abajo" in catd["rasgos"] and sl > SLOPE_THR:
                    rasgos.append("inclinadas-abajo")
            if gp is not None:
                fields["min_gap_sp"] = gp
                if gp < GAP_THR_SP:
                    rasgos.append("muy-juntas")
        elif cat == "notas-de-adorno" and inf["slope"] is not None:
            fields["slope"] = inf["slope"]
        if cat == "grupos" and "con-silencio" in catd["rasgos"] and rests and rests_in_grupo(rec, parts, rests):
            rasgos.append("con-silencio")
        fields["pentagramas"] = list(rec.get("staves", []))
        main_boxes = [q["box"] for q in parts]
        tb = tile_box_of(cr, rec, main_boxes)
        if "alteracion" in catd["labels"]:
            tb = with_whole_signs(cr, tb, [q["box"] for n2, rec2, r2 in keep if rec2 is not rec for q in r2["parts"] if q["label"] == "alteracion"])
        tx, ty = tb[0], tb[1]
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        if inf["beam_levels"]:
            # the per-level measures of the one línea-gruesa box (tile px; ``stub``: a bar that hangs from one stem)
            fields["beam_levels"] = []
            for lv in inf["beam_levels"]:
                b = lv["box"]
                d = {"level": lv["level"], "x0": round(b[0] - tx, 1), "y0": round(b[1] - ty, 1), "x1": round(b[2] - tx, 1), "y1": round(b[3] - ty, 1), "slope": lv["slope"]}
                if lv.get("stub"):
                    d["stub"] = True
                fields["beam_levels"].append(d)
        if inf.get("foreign_beams"):
            fields["foreign_beams"] = inf["foreign_beams"]
        if inf["stubs_expected"]:
            fields["beam_stubs"] = {"expected": inf["stubs_expected"], "seen": inf["stubs_expected"] - inf["stubs_missing"]}
        out_boxes = []
        for q in parts:
            b = _clip_box(q["box"], tb[2], tb[3])
            x0, y0, x1, y1 = q["box"][0] - tx, q["box"][1] - ty, q["box"][2] - tx, q["box"][3] - ty
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(tw, x1), min(th, y1)
            if x1 <= x0 or y1 <= y0:
                continue
            d = {"label": q["label"], "x0": int(x0), "y0": int(y0), "x1": int(x1), "y1": int(y1), "main": True, "ink": q["ink"]}
            for k_src, k_dst in (("level", "level"), ("slope", "slope"), ("staff", "pentagrama"), ("name", "name"), ("place", "place"), ("sign", "sign"),
                                 ("n", "n"), ("natural", "natural")):
                if k_src in q:
                    d[k_dst] = q[k_src]
            if "polys" in q:
                d["polys"] = _tile_polys(q["polys"], tx, ty)
            out_boxes.append(d)
        labels = set(catd["labels"])
        # the boxes of other records of the crop that lie in the tile
        for n2, rec2, r2 in keep:
            if rec2 is rec:
                continue
            for q in r2["parts"]:
                if q["label"] not in labels:
                    continue
                qb = q["box"]
                a = _area(qb)
                if q["label"] == "palo" and (qb[0] < tb[0] or qb[2] > tb[2]):
                    continue  # a palo cut along its length by the tile's side
                if a <= 0 or _inter(qb, tb) < 0.7 * a:
                    # (a head of the tile whose palo goes on outside it: the part of the palo inside the tile is a palo box)
                    if a <= 0 or q["label"] != "palo" or not _palo_of_head_inside(q, r2["parts"], tb):
                        continue
                x0, y0 = max(qb[0], tb[0]) - tx, max(qb[1], tb[1]) - ty
                x1, y1 = min(qb[2], tb[2]) - tx, min(qb[3], tb[3]) - ty
                if x1 <= x0 or y1 <= y0:
                    continue
                nb = [x0, y0, x1, y1]
                if any(o["label"] == q["label"] and _iou(nb, [o["x0"], o["y0"], o["x1"], o["y1"]]) >= 0.6 for o in out_boxes):
                    continue
                if q["label"] == "texto" and any(o["label"] != "texto" and _inter(nb, [o["x0"], o["y0"], o["x1"], o["y1"]]) > 0.1 * _area(nb) for o in out_boxes):
                    continue  # a text that covers a box of the sample is not trusted: better a text missed than a note called text
                d = {"label": q["label"], "x0": int(x0), "y0": int(y0), "x1": int(x1), "y1": int(y1), "main": False, "ink": q["ink"]}
                for k_src, k_dst in (("level", "level"), ("slope", "slope"), ("staff", "pentagrama"), ("name", "name"), ("place", "place"), ("sign", "sign"),
                                     ("n", "n"), ("natural", "natural")):
                    if k_src in q:
                        d[k_dst] = q[k_src]
                if "polys" in q:
                    d["polys"] = _tile_polys(q["polys"], tx, ty)
                out_boxes.append(d)
        # OCR detections inside the tile that no box explains
        unknown = Counter()
        tbox = [tb[0], tb[1], tb[2], tb[3]]
        for lab, (key, expl) in ADD_LABELS.items():
            if lab not in labels or (lab == "texto" and cat not in ("puntillos", "otros")):
                continue  # (a digit the OCR sees and no text box explains is counted only where the number was counted before)
            ebs = [[o["x0"] + tx, o["y0"] + ty, o["x1"] + tx, o["y1"] + ty] for o in out_boxes if o["label"] in expl]
            for d in cr.o.get(key, []):
                ob = _ocr_box(key, d)
                if ob is None or _area(ob) <= 0:
                    continue
                if _inter(ob, tbox) < 0.5 * _area(ob):
                    continue
                if any(_inter(ob, eb) >= 0.5 * _area(ob) for eb in ebs):
                    continue
                unknown[lab] += 1
        sample = {
            "id": f"{cid}#{cat}-{n}", "categoria": cat, "subgrupo": sub, "rasgos": rasgos, "crop": cid, "tile": f"{cid}#{cat}-{n}.png", "tile_box": tb,
            "boxes": out_boxes, "source": rec.get("source", "auto"), "status": rec.get("status", "auto"), "split": None, "fields": fields,
            "unknown_inside": dict(unknown),
        }
        bad = [q["label"] for q in parts if not q["ink"]]
        if sub == "picado" and sample["status"] == "auto":
            # orchestrator 2026-12-09: the picado rule took dots of dotted lines (check of 3B.1.8): the user checks every one
            sample["status"] = "to-review"
            sample["note"] = "picado found by a rule on the OCR dots"
        if bad:
            if sample["status"] == "auto":
                sample["status"] = "to-review"
            sample["note"] = "ink did not confirm: " + ", ".join(sorted(set(bad)))
        if inf.get("review"):
            if sample["status"] == "auto":
                sample["status"] = "to-review"
            sample["note"] = (sample.get("note", "") + "; " if sample.get("note") else "") + inf["review"]
        if inf["stubs_missing"]:
            # the truth counts ask for a bar that hangs from a stem and the ink did not show it: the box lacks it, the user checks
            if sample["status"] == "auto":
                sample["status"] = "to-review"
            sample["note"] = (sample.get("note", "") + "; " if sample.get("note") else "") + f"beam stub not seen on the ink ({inf['stubs_missing']} of {inf['stubs_expected']})"
        for lab in bad:
            res["counts"][("unconfirmed", lab)] += 1
        for q in parts:
            res["counts"][("part", q["label"])] += 1
        if inf["extra_levels"]:
            res["counts"][("extra-levels", "")] += inf["extra_levels"]
        if inf["stubs_expected"]:
            res["counts"][("stubs", "expected")] += inf["stubs_expected"]
            res["counts"][("stubs", "seen")] += inf["stubs_expected"] - inf["stubs_missing"]
            res["counts"][("stubs-grupos", "expected")] += 1
            if inf["stubs_missing"]:
                res["counts"][("stubs-grupos", "missing")] += 1
        # internals for the global steps
        meta = {"pdf": row["pdf"], "page": row["page"], "line": line_key(cid)}
        if cat == "alteraciones":
            q = parts[0]
            meta["h_px"] = q["box"][3] - q["box"][1]
            meta["sign"] = q.get("sign")
            meta["ocr_small"] = "pequena" in rasgos
        if cat == "claves":
            q = parts[0]
            meta["h_px"] = q["box"][3] - q["box"][1]
            meta["line_start"] = bool(rec["fields"].get("line_start"))
        sample["_meta"] = meta
        res["samples"].append(sample)
    for k, v in m.counts.items():
        res["counts"][("beam-why", k[1]) if k[0] == "beam-why" else ("ink", k[0], k[1])] += v
    return res


# ------------------------------------------------------------------------------------------------ rasgos that need all the crops of a línea


def set_pequena(samples: list[dict]) -> None:
    """``pequena`` of the claves and the alteraciones (README 3), from the measured heights, in place."""
    ref_clef = defaultdict(list)
    for s in samples:
        if s["categoria"] == "claves" and s["_meta"]["line_start"] and all(b["ink"] for b in s["boxes"] if b["main"]):
            ref_clef[(s["_meta"]["line"], s["subgrupo"])].append(s["_meta"]["h_px"])
    by_sign = defaultdict(list)
    for s in samples:
        if s["categoria"] == "alteraciones" and s["boxes"][0]["ink"]:
            m = s["_meta"]
            for lvl in (("l", m["line"]), ("p", m["pdf"], m["page"]), ("f", m["pdf"])):
                by_sign[lvl + (m["sign"],)].append(m["h_px"])
    for s in samples:
        m = s["_meta"]
        mains = [b for b in s["boxes"] if b["main"]]
        if s["categoria"] == "claves":
            ok = all(b["ink"] for b in mains)
            small = False
            if ok:
                h = m["h_px"]
                refs = ref_clef.get((m["line"], s["subgrupo"]))
                small = h < CLEF_MIN_SP[s["subgrupo"]] * SP or (bool(refs) and h < CLEF_PEQUENA * float(np.median(refs)))
            _toggle(s, "pequena", small)
        elif s["categoria"] == "alteraciones":
            small = m["ocr_small"]
            if mains and mains[0]["ink"]:
                for lvl in (("l", m["line"]), ("p", m["pdf"], m["page"]), ("f", m["pdf"])):
                    v = by_sign.get(lvl + (m["sign"],), [])
                    if len(v) >= 3:
                        small = small or m["h_px"] < SIGN_PEQUENA * float(np.median(v))
                        break
            _toggle(s, "pequena", small)


def _toggle(s: dict, rasgo: str, on: bool) -> None:
    if rasgo not in categories()["categorias"][s["categoria"]]["rasgos"]:
        return
    if on and rasgo not in s["rasgos"]:
        s["rasgos"].append(rasgo)
    if not on and rasgo in s["rasgos"]:
        s["rasgos"].remove(rasgo)


# ------------------------------------------------------------------------------------------------ page groups, splits, selection


def _h(*parts) -> int:
    return int(hashlib.sha256(("|".join(str(p) for p in parts)).encode()).hexdigest()[:12], 16)


@lru_cache(maxsize=1)
def page_group_map() -> dict[str, str]:
    """'pdf:page' -> group name (the smallest 'pdf:page' of the pages joined by ``same_as``)."""
    parent: dict[str, str] = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for r in csv.DictReader(open(OCR_ROOT / "dataset" / "inventory" / "pages.csv")):
        a = f"{r['pdf_id']}:{int(r['page'])}"
        find(a)
        if r.get("same_as"):
            pdf, pg = r["same_as"].rsplit(":", 1)
            b = f"{pdf}:{int(pg)}"
            ra, rb = find(a), find(b)
            if ra != rb:
                lo, hi = sorted((ra, rb))
                parent[hi] = lo
    return {k: find(k) for k in list(parent)}


def group_of(pdf: str, page: int) -> str:
    g = page_group_map()
    k = f"{pdf}:{int(page)}"
    return g.get(k, k)


def assign_splits(counts: dict, seed: int = SEED, fixed: dict | None = None) -> dict[str, str]:
    """Whole page groups to train / val / test, 70 / 15 / 15, stratified by subgrupo (greedy).

    ``counts``: {group: {subgrupo key: n samples}}. The groups that hold the biggest share of some subgrupo go first (the subgrupos with fewest
    samples are the most constrained); each group goes to the split that leaves the smallest sum, over the subgrupos, of the squared distances
    (relative to the subgrupo's size) between its counts per split and the 70 / 15 / 15 targets. Deterministic.

    ``fixed``: {group: split} already decided (they count in the totals and in the running counts and keep their split; only the other groups
    are assigned): how the silencios and ligaduras join a split that was cut before them without moving any older sample.
    """
    totals = Counter()
    for cs in counts.values():
        for s, n in cs.items():
            totals[s] += n

    def priority(g):
        return max(n / totals[s] for s, n in counts[g].items()) if counts[g] else 0.0

    order = sorted(counts, key=lambda g: (-priority(g), _h(seed, g)))
    cur = defaultdict(Counter)  # subgrupo -> split -> n
    assigned: dict[str, str] = {}
    for g, sp in (fixed or {}).items():
        if g in counts:
            assigned[g] = sp
            for s, n in counts[g].items():
                cur[s][sp] += n
    for g in order:
        if g in assigned:
            continue
        best, best_loss = None, None
        for sp in TARGET:
            loss = 0.0
            for s, n in counts[g].items():
                tot = totals[s]
                for sp2, t in TARGET.items():
                    got = cur[s][sp2] + (n if sp2 == sp else 0)
                    loss += ((got - t * tot) / tot) ** 2
            if best_loss is None or loss < best_loss - 1e-12:
                best, best_loss = sp, loss
        assigned[g] = best
        for s, n in counts[g].items():
            cur[s][best] += n
    return assigned


def _spread(pool: list[dict], k: int, seed, key) -> list[dict]:
    """k samples of the pool spread over PDFs, then pages (round robin), deterministic."""
    if k >= len(pool):
        return list(pool)
    tree = defaultdict(lambda: defaultdict(list))
    for s in pool:
        m = s["_meta"]
        tree[m["pdf"]][m["page"]].append(s)
    for pdf in tree:
        for pg in tree[pdf]:
            tree[pdf][pg].sort(key=lambda s: _h(seed, key, s["id"]))
    pdfs = sorted(tree, key=lambda p: _h(seed, key, p))
    pages = {p: sorted(tree[p], key=lambda pg: _h(seed, key, p, pg)) for p in pdfs}
    out = []
    ptr = Counter()
    while len(out) < k:
        moved = False
        for p in pdfs:
            if len(out) >= k:
                break
            # the next page of this pdf in its own round robin
            pgs = [pg for pg in pages[p] if tree[p][pg]]
            if not pgs:
                continue
            pg = pgs[ptr[p] % len(pgs)]
            ptr[p] += 1
            out.append(tree[p][pg].pop(0))
            moved = True
        if not moved:
            break
    return out


def select(samples: list[dict], seed: int = SEED):
    """Per subgrupo: at most CAP per split (200 / 30 / 30), every sample with a rare rasgo kept. Returns (selected, info)."""
    by_sub = defaultdict(list)
    for s in samples:
        by_sub[(s["categoria"], s["subgrupo"])].append(s)
    selected, info = [], {}
    for key in sorted(by_sub):
        pool = by_sub[key]
        rc = Counter(r for s in pool for r in s["rasgos"])
        rare = {r for r, n in rc.items() if n < RARE}
        chosen = []
        for sp in ("train", "val", "test"):
            p = [s for s in pool if s["split"] == sp]
            rs = [s for s in p if any(r in rare for r in s["rasgos"])]
            others = [s for s in p if s not in rs]
            take = rs + _spread(others, max(0, CAP[sp] - len(rs)), seed, (key, sp))
            chosen += take
        trimmed = 0
        if len(chosen) > CAP_TOTAL:
            order = sorted(chosen, key=lambda s: (-min([rc[r] for r in s["rasgos"] if r in rare] or [10 ** 6]), _h(seed, key, s["id"])))
            # drop the least rare first
            drop = {id(s) for s in order[:len(chosen) - CAP_TOTAL]}
            chosen = [s for s in chosen if id(s) not in drop]
            trimmed = len(drop)
        selected += chosen
        info[key] = {"pool": len(pool), "kept": len(chosen), "rare": sorted(rare), "trimmed": trimmed}
    return selected, info


# ------------------------------------------------------------------------------------------------ tiles and drawings


def draw_sample(img: np.ndarray, s: dict, scale: int = 2) -> np.ndarray:
    """The tile with its boxes in the label colours (main: thick line, others: thin)."""
    cols = categories()["label_colors"]
    tb = s["tile_box"]
    t = cv2.cvtColor(img[tb[1]:tb[3], tb[0]:tb[2]], cv2.COLOR_GRAY2BGR)
    t = cv2.resize(t, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    over = t.copy()
    for b in s["boxes"]:  # the líneas gruesas as shapes: filled, half transparent
        for q in b.get("polys", []):
            h = cols.get(b["label"], "#000000").lstrip("#")
            cv2.fillPoly(over, [np.rint(np.array(q["points"]) * scale).astype(np.int32)], (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)))
    t = cv2.addWeighted(over, 0.5, t, 0.5, 0)
    for b in s["boxes"]:
        hexc = cols.get(b["label"], "#000000").lstrip("#")
        rgb = tuple(int(hexc[i:i + 2], 16) for i in (0, 2, 4))
        bgr = (rgb[2], rgb[1], rgb[0])
        p0, p1 = (int(b["x0"] * scale), int(b["y0"] * scale)), (int(b["x1"] * scale) - 1, int(b["y1"] * scale) - 1)
        cv2.rectangle(t, p0, p1, bgr, 2 if b["main"] and "polys" not in b else 1)
        txt = b["label"][:4] + (str(b["level"]) if "level" in b else "") + ("" if b.get("ink", True) else "?")
        cv2.putText(t, txt, (p0[0], max(8, p0[1] - 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.35, bgr, 1, cv2.LINE_AA)
    return t


def write_tiles(args) -> int:
    cid, samples, draw, out_dir, draw_dir = args
    row = _crop_rows()[cid]
    img = cv2.imread(str(CROPS / row["image"]), cv2.IMREAD_GRAYSCALE)
    n = 0
    for s in samples:
        tb = s["tile_box"]
        cv2.imwrite(str(out_dir / s["tile"]), img[tb[1]:tb[3], tb[0]:tb[2]])
        if draw:
            cv2.imwrite(str(draw_dir / s["tile"]), draw_sample(img, s))
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ main


def crops_to_run(only: str, limit: int | None) -> list[str]:
    split = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    ids = set()
    for sub in ("units", "marks"):
        for p in match_dir(sub).glob("*.json"):
            ids.add(p.stem)
    ids = sorted(c for c in ids if split.get(c) in ("train", "dev") and c in _crop_rows() and (only in c))
    return ids[:limit] if limit else ids


def clean(s: dict) -> dict:
    d = {k: v for k, v in s.items() if not k.startswith("_")}
    return d


def run(only: str = "", limit: int | None = None, draw: bool = False, jobs: int = 5, quiet: bool = False) -> dict:
    t0 = time.time()
    partial = bool(only) or bool(limit)
    ids = crops_to_run(only, limit)
    from multiprocessing import Pool
    results = []
    if jobs > 1 and len(ids) > 4:
        with Pool(jobs) as pool:
            for r in pool.imap(crop_candidates, ids, chunksize=4):
                results.append(r)
    else:
        results = [crop_candidates(c) for c in ids]
    samples = [s for r in results for s in r["samples"]]
    counts, dropped, errors = Counter(), Counter(), {}
    for r in results:
        counts.update(r["counts"])
        dropped.update(r["dropped"])
        if r["error"]:
            errors[r["crop"]] = r["error"]
    set_pequena(samples)
    # splits by page group
    gc = defaultdict(Counter)
    for s in samples:
        m = s["_meta"]
        m["group"] = group_of(m["pdf"], m["page"])
        gc[m["group"]][f"{s['categoria']}/{s['subgrupo']}"] += 1
    # the splits are cut first on what was there before the silencios and the ligaduras (so no older sample moves), then the groups that
    # only hold silencios / ligaduras are placed with those counted too
    is_new = lambda k: k.startswith("silencios/") or k == "otros/ligadura"  # noqa: E731
    gc_old = {g: Counter({k: v for k, v in c.items() if not is_new(k)}) for g, c in gc.items()}
    gc_old = {g: c for g, c in gc_old.items() if c}
    split_old = assign_splits(gc_old)
    # the page groups keep the split they have in ``splits.csv`` (a new kind of sample, as the texto, must not move any older sample)
    prev = {}
    if (GRAN_DS / "splits.csv").is_file():
        prev = {r["group"]: r["split"] for r in csv.DictReader(open(GRAN_DS / "splits.csv"))}
    split_of = assign_splits(gc, fixed={**split_old, **{g: sp for g, sp in prev.items() if g in gc}})
    for s in samples:
        s["split"] = split_of[s["_meta"]["group"]]
    selected, sel_info = select(samples)
    # granular 1 (frozen 2026-12-10): what nobody confirmed (``to-review``) is out, and nothing takes its place
    selected = sorted((s for s in selected if s["status"] != "to-review"), key=lambda s: s["id"])
    # outputs
    out_dir = PARTIAL if partial else GRAN
    tiles_dir = TILES if not partial else PARTIAL / "tiles"
    draw_dir = TILES_DRAW if not partial else PARTIAL / "tiles-draw"
    ds_dir = GRAN_DS
    if OUT_ROOT is not None:  # a trial: nothing live is written (``pool.jsonl``: every sample, before the selection of 260 per subgrupo)
        out_dir = ds_dir = OUT_ROOT
        tiles_dir, draw_dir = OUT_ROOT / "tiles", OUT_ROOT / "tiles-draw"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    if draw:
        draw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    if OUT_ROOT is not None:
        with open(out_dir / "pool.jsonl", "w", encoding="utf-8") as f:
            for s in samples:
                f.write(json.dumps(clean(s), ensure_ascii=False) + "\n")
    sp = (ds_dir / "samples.jsonl") if not partial else out_dir / "samples.jsonl"
    with open(sp, "w", encoding="utf-8") as f:
        for s in selected:
            f.write(json.dumps(clean(s), ensure_ascii=False) + "\n")
    if not partial:
        with open(ds_dir / "splits.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["group", "split"])
            for g in sorted(split_of):
                w.writerow([g, split_of[g]])
    by_crop = defaultdict(list)
    for s in selected:
        by_crop[s["crop"]].append(s)
    jobs_args = [(c, v, draw, tiles_dir, draw_dir) for c, v in sorted(by_crop.items())]
    if jobs > 1 and len(jobs_args) > 4:
        with Pool(jobs) as pool:
            list(pool.imap(write_tiles, jobs_args, chunksize=8))
    else:
        for a in jobs_args:
            write_tiles(a)
    if not partial:
        keep = {s["tile"] for s in selected}
        for d in (tiles_dir, draw_dir) if draw else (tiles_dir,):
            for p in d.glob("*.png"):
                if p.name not in keep:
                    p.unlink()
    rep = {"n_crops": len(ids), "pool": len(samples), "selected": len(selected), "counts": counts, "dropped": dropped, "errors": errors, "sel_info": sel_info,
           "samples": selected, "pool_samples": samples, "split_of": split_of, "seconds": time.time() - t0, "out": str(sp)}
    return rep


def report(rep: dict) -> None:
    sel = rep["samples"]
    print(f"{rep['n_crops']} crops, pool {rep['pool']} samples, selected {rep['selected']}, {rep['seconds']:.0f} s -> {rep['out']}")
    tab = defaultdict(Counter)
    for s in sel:
        tab[(s["categoria"], s["subgrupo"])][s["split"]] += 1
    pool = Counter((s["categoria"], s["subgrupo"]) for s in rep["pool_samples"])
    print("\ncategoria/subgrupo  pool  train val test  total")
    last = None
    for k in sorted(tab):
        if k[0] != last:
            print(k[0])
            last = k[0]
        c = tab[k]
        print(f"  {k[1]:<26}{pool[k]:>6} {c['train']:>6} {c['val']:>4} {c['test']:>4} {sum(c.values()):>6}")
    small = [(k, sum(c.values())) for k, c in sorted(tab.items()) if sum(c.values()) < 30]
    print("\nsubgrupos under 30 samples:", ", ".join(f"{k[0]}/{k[1]}={n}" for k, n in small) or "none")
    rc = Counter()
    for s in sel:
        for r in s["rasgos"]:
            rc[(s["categoria"], r)] += 1
    print("\nrasgos (selected):", ", ".join(f"{c}/{r}={n}" for (c, r), n in sorted(rc.items())))
    c = rep["counts"]
    print("\nparts not confirmed by the ink (pool):", {k[1]: v for k, v in sorted(c.items()) if k[0] == "unconfirmed"})
    print("parts measured (pool):", {k[1]: v for k, v in sorted(c.items()) if k[0] == "part"})
    print("extra levels:", c.get(("extra-levels", ""), 0))
    print("beam stubs expected / seen:", c.get(("stubs", "expected"), 0), "/", c.get(("stubs", "seen"), 0),
          "; grupos with a stub expected / with a stub not seen:", c.get(("stubs-grupos", "expected"), 0), "/", c.get(("stubs-grupos", "missing"), 0))
    print("beam segments not fully measured:", {k[1]: v for k, v in sorted(c.items()) if k[0] == "beam-why"})
    st = Counter(s["status"] for s in rep["pool_samples"])
    print("status (pool):", dict(st), "dropped:", dict(rep["dropped"]), "errors:", len(rep["errors"]))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--draw", action="store_true")
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--out-root", default="", help="read match/units from this folder and write samples.jsonl, splits.csv and tiles there (a trial)")
    a = ap.parse_args(argv)
    if a.out_root:
        global OUT_ROOT
        OUT_ROOT = Path(a.out_root)
    rep = run(a.only, a.limit, a.draw, min(a.jobs, 6))
    report(rep)
    for c, e in list(rep["errors"].items())[:10]:
        print("ERROR", c, e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
