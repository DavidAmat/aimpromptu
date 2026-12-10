"""Phase 3B.1.3 (part 2): the matcher of the marks of a crop: claves, armadura, octavas and the silencio candidates.

The label (the clef, the key, the kind of octava) comes from the truth ``.ann``; the position from the OCR of today and from the ink.
Rules: ``dataset/granular/README.md`` sections 2, 3, 5, 6.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.marks [--split dev|train] [--only SUBSTR]

Output (``/mnt/ssd2/aimpromptu/ocr/granular/match/``): ``marks/<crop>.json`` (a list of element records, README 6) and
``failures-marks.jsonl`` (rewritten on a full run). ``match_marks(crop_id) -> (records, failures)``.

Choices where the README is not exact (also in the report of the subagent):
- The truth's clef marks that come before the first column of a crop that starts its línea (and before any bar) are the line-start clefs (the
  same ones as the ctx); every other clef mark is a change (``medio-de-linea``). A line-start clef with no truth mark is made from the ctx.
- A ``key`` mark at the start of a línea crop equal to the ctx key is the line-start armadura; any other ``key`` mark is a change. A change
  expects ``n_new`` signs, or ``n_new + n_naturals`` (the becuadros that cancel the old signs) when it has them: subgrupo
  ``cambio-con-becuadros``, the becuadros are ``signo-armadura`` parts with ``fields.naturals``.
- Octavas: one record per start and one per end; one ``linea-entera`` record when start and end are both in the crop and the line is at most
  ``WHOLE_SP`` staff spaces long (the start record keeps the number and the first ``PIECE_SP`` of the line, the end record the last
  ``PIECE_SP`` with its hook).
- Silencio candidates start at the first OCR head (``x >= x`` of the first head) and end at the last bar (the crop's right edge when it has none);
  width 0.35 to 3 staff spaces and area at least 0.08 space^2 on top of the README's height 0.4 to 4.5 spaces.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "4")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from aitu_ocr.annotation import parse  # noqa: E402
from aitu_ocr.annotation.model import Column  # noqa: E402
from aitu_ocr.annotation.places import placed_heads  # noqa: E402

OCR_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = OCR_ROOT / "dataset" / "samples"
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
OCR_DIRS = (GRAN / "ocr", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/crops"))
MASK_DIRS = (GRAN / "ocr" / "masks", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/masks"))
IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
OUT = GRAN / "match"

SP = 24.0
INK_THR = 128
WHOLE_SP = 20.0  # an octava line at most this long (staff spaces) is one linea-entera record
GAP_KEY = 2.0  # the largest gap (spaces) between two stroke clusters of one armadura
PIECE_SP = 8.0  # the part of a long octava line kept in its start or end record

SIGN_KIND = {"#": "sostenidos", "b": "bemoles"}
OCTAVA_SUB = {"8va": "8va", "8vb": "8vb", "15ma": "15ma-o-15mb", "15mb": "15ma-o-15mb"}


# ------------------------------------------------------------------ loading

@lru_cache(maxsize=1)
def _rows() -> dict:
    rows = {}
    for line in open(SAMPLES / "crops.jsonl"):
        if line.strip():
            r = json.loads(line)
            rows[r["id"]] = r
    return rows


def load_ocr(crop: str) -> tuple[dict | None, Path | None]:
    """The OCR JSON of a crop (granular first, then the viewer's) and the path of its beam mask PNG."""
    for d in OCR_DIRS:
        p = d / f"{crop}.json"
        if p.is_file():
            data = json.loads(p.read_text())
            bm = data.get("beam_mask")
            if bm and Path(bm).is_file():
                return data, Path(bm)
            for md in MASK_DIRS:
                if (md / f"{crop}.beam.png").is_file():
                    return data, md / f"{crop}.beam.png"
            return data, None
    return None, None


class Crop:
    """Everything one crop needs: image, ink, truth, OCR."""

    def __init__(self, crop: str):
        self.id = crop
        self.row = _rows()[crop]
        self.d, beam_path = load_ocr(crop)
        if self.d is None:
            raise FileNotFoundError("no OCR json")
        if self.d.get("fail") or "staffs" not in self.d:
            raise ValueError("ocr-fail")
        img = cv2.imread(str(IMAGES / self.row["image"]), cv2.IMREAD_GRAYSCALE)
        self.H, self.W = img.shape
        self.ink = img < INK_THR
        text = (SAMPLES / "ann" / f"{crop}.ann").read_text()
        self.text_lines = text.splitlines()
        self.ann = parse(text)
        self.names = [s["name"] for s in self.d["staffs"]]
        self.beam = np.zeros((self.H, self.W), bool)
        if beam_path is not None:
            m = cv2.imread(str(beam_path), cv2.IMREAD_UNCHANGED)
            if m is not None and m.ndim == 3 and m.shape[2] == 4:
                self.beam = m[..., 3] > 0
            elif m is not None:
                self.beam = m > 0
        self.line_cols = [self._staff_ys(s["lines"]) for s in self.d["staffs"]]
        self.foreign_cols = [self._staff_ys(f) for f in self.d.get("foreign", [])]
        self.nl = remove_lines(self.ink, self.line_cols + self.foreign_cols)
        xz = (self.d.get("ctxzone") or [0, 0, 0, 0])[2] if self.d.get("ctxzone") else None
        self.xctx = xz  # None when the crop does not start its línea
        bk = sorted((b["x"], b.get("kind")) for b in self.d.get("bars", []))
        self.bars = [x for x, _ in bk]
        self.bar_after = [0.15 * SP if k in (None, "normal") else 0.9 * SP for _, k in bk]  # a double or thick bar is wider: leave room after it
        self.first_x = min([h["x"] for h in self.d["heads"]], default=None)

    def _staff_ys(self, lines) -> np.ndarray:
        """(5, W) y of the five lines for every column x (clamped to the line's x range)."""
        xs = np.arange(self.W, dtype=np.float32)
        out = np.full((5, self.W), np.nan, np.float32)
        for k, (x0, y0, x1, y1) in enumerate(lines):
            if x1 - x0 < 1:
                continue
            t = np.clip((xs - x0) / (x1 - x0), 0, 1)
            col = y0 + (y1 - y0) * t
            col[(xs < x0 - 2) | (xs > x1 + 2)] = np.nan
            out[k] = col
        return out

    def sp_at(self, si: int, x: float) -> float:
        ys = self.line_cols[si][:, int(min(max(x, 0), self.W - 1))]
        return float((ys[4] - ys[0]) / 4) if not np.isnan(ys).any() else SP

    def band(self, si: int, x: float, pad: float = 0.0) -> tuple[float, float]:
        ys = self.line_cols[si][:, int(min(max(x, 0), self.W - 1))]
        if np.isnan(ys).any():
            ln = self.d["staffs"][si]["lines"]
            ys = np.array([(l[1] + l[3]) / 2 for l in ln])
        sp = (ys[4] - ys[0]) / 4
        return float(ys[0] - pad * sp), float(ys[4] + pad * sp)

    def top_bottom_global(self, si: int) -> tuple[float, float]:
        ln = self.d["staffs"][si]["lines"]
        return min(ln[0][1], ln[0][3]), max(ln[4][1], ln[4][3])


def line_thickness(ink: np.ndarray, staves: list) -> int:
    """The median vertical thickness of the staff lines on the ink (px)."""
    H, W = ink.shape
    runs = []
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


def remove_lines(ink: np.ndarray, staves: list) -> np.ndarray:
    """The ink with the staff lines taken out and the gaps that they leave in a symbol closed again.

    A line pixel goes when its vertical ink run is about as thick as a line; a longer run is a symbol that stands on or crosses the line
    (a half rest, a clef, a head) and stays whole.
    """
    H, W = ink.shape
    lw = line_thickness(ink, staves)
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
    # a line pixel stays when a symbol touches the band right above or below it (a flat's bowl hangs from its stem by the line only)
    off = ink & ~rows
    touch = cv2.dilate(off.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * (half + 2) + 1))) > 0
    nl = ink & ~(rows & ~thick & ~touch)
    nl8 = nl.astype(np.uint8) * 255
    nl8 = cv2.morphologyEx(nl8, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh)))
    return nl8 > 0


# ------------------------------------------------------------------ blobs

def blobs_of(mask: np.ndarray, box: tuple[int, int, int, int], min_area: int = 6) -> list[dict]:
    """Connected blobs (8-connectivity) of ``mask`` clipped to ``box`` = (x0, y0, x1, y1); boxes in the full image."""
    H, W = mask.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return []
    sub = mask[y0:y1, x0:x1].astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, a = st[k]
        if a < min_area:
            continue
        out.append({"x0": x0 + int(x), "y0": y0 + int(y), "x1": x0 + int(x + w), "y1": y0 + int(y + h), "area": int(a)})
    out.sort(key=lambda b: (b["x0"], b["y0"]))
    return out


def union(bs: list[dict]) -> list[float]:
    return [float(min(b["x0"] for b in bs)), float(min(b["y0"] for b in bs)), float(max(b["x1"] for b in bs)), float(max(b["y1"] for b in bs))]


def bbox_of(b: dict) -> list[float]:
    return [float(b["x0"]), float(b["y0"]), float(b["x1"]), float(b["y1"])]


# ------------------------------------------------------------------ truth: marks with their place between the columns

def column_xs(c: Crop) -> dict[int, tuple[float, float]]:
    """column index of the truth -> (x left, x right) of its heads on the ink, from the OCR heads (the k-th head of a (staff, place) in order
    against the k-th detection; the columns that go back in x are dropped)."""
    ph = [p for p in placed_heads(c.ann) if not p.head.again and p.place is not None and p.staff in c.names]
    tk, dk = defaultdict(list), defaultdict(list)
    for p in ph:
        tk[(p.staff, p.place)].append(p.column)
    for h in c.d["heads"]:
        dk[(h["staff"], h["place"])].append(h)
    cx: dict[int, list] = defaultdict(list)
    for key, cols in tk.items():
        ds = sorted(dk.get(key, []), key=lambda h: h["x"])
        cols = sorted(cols)
        for col, h in zip(cols, ds):
            cx[col].append(h)
    med = {col: float(np.median([h["x"] for h in hs])) for col, hs in cx.items()}
    # longest non-decreasing subsequence of the column medians (a shifted match is dropped)
    order = sorted(med)
    best = []  # DP O(n^2)
    L = [1] * len(order)
    prev = [-1] * len(order)
    for i in range(len(order)):
        for j in range(i):
            if med[order[j]] <= med[order[i]] + 12 and L[j] + 1 > L[i]:
                L[i], prev[i] = L[j] + 1, j
    if order:
        i = max(range(len(order)), key=lambda k: L[k])
        while i >= 0:
            best.append(order[i])
            i = prev[i]
    out = {}
    for col in best:
        hs = cx[col]
        out[col] = (min(h["x"] - h["w"] / 2 for h in hs), max(h["x"] + h["w"] / 2 for h in hs))
    return out


def mark_context(c: Crop) -> list[dict]:
    """Every non-bar mark of the truth (clef, key, octava lines, rest) with the columns and bars around it, in x terms.

    -> [{"mark": Mark, "lo": x, "hi": x, "b": {staff: (lo, hi)}, "ncol_before": int, "nbar_before": int, "i": line index}]
    ``lo`` / ``hi`` come from the neighbour columns of the file (any pentagrama), ``b[staff]`` from the neighbour columns that have a unit in that
    pentagrama (a clef or an octava line stands between the columns of its own pentagrama, not of the file)."""
    cols = column_xs(c)
    bars = c.bars
    truth_bars = sum(1 for m in c.ann.lines if not isinstance(m, Column) and m.kind == "bar")
    use_bars = truth_bars == len(bars)
    out = []
    ncol = nbar = 0
    seq = c.ann.lines
    col_idx_of = {}
    ci = -1
    for i, line in enumerate(seq):
        if isinstance(line, Column):
            ci += 1
            col_idx_of[i] = ci

    def bounds(i: int, staff: str | None, nbar: int) -> tuple[float, float]:
        lo, hi = 0.0, float(c.W)
        k = i - 1
        while k >= 0:
            if isinstance(seq[k], Column) and col_idx_of[k] in cols and (staff is None or staff in seq[k].parts):
                lo = cols[col_idx_of[k]][1]
                break
            k -= 1
        k = i + 1
        while k < len(seq):
            if isinstance(seq[k], Column) and col_idx_of[k] in cols and (staff is None or staff in seq[k].parts):
                hi = cols[col_idx_of[k]][0]
                break
            k += 1
        if use_bars:  # a bar counts only when it agrees with the columns
            if nbar > 0 and bars[nbar - 1] + c.bar_after[nbar - 1] <= hi:
                lo = max(lo, bars[nbar - 1] + c.bar_after[nbar - 1])
            if nbar < len(bars) and bars[nbar] - 0.15 * SP >= lo:
                hi = min(hi, bars[nbar] - 0.15 * SP)
        return lo, hi

    for i, line in enumerate(seq):
        if isinstance(line, Column):
            ncol += 1
            continue
        if line.kind == "bar":
            nbar += 1
            continue
        lo, hi = bounds(i, None, nbar)
        out.append({"mark": line, "lo": lo, "hi": hi, "b": {n: bounds(i, n, nbar) for n in c.names}, "ncol_before": ncol,
                    "nbar_before": nbar, "i": i, "x_known": bool(cols) or bool(use_bars and bars)})
    return out


def mark_text(c: Crop, m) -> str:
    if m.line is not None and 1 <= m.line <= len(c.text_lines):
        return c.text_lines[m.line - 1].strip()
    return f"{m.kind} {m.staff or ''} {m.value or ''}".strip()


# ------------------------------------------------------------------ clefs

def clef_kind_ok(kind: str, h_sp: float, w_sp: float) -> bool:
    if kind == "treble":
        return 2.6 <= h_sp <= 8.5 and 0.8 <= w_sp <= 3.5
    if kind == "bass":
        return 1.4 <= h_sp <= 4.7 and 0.8 <= w_sp <= 3.5
    return 1.4 <= h_sp <= 6.0 and 0.8 <= w_sp <= 3.5  # alto / tenor (never used: failure clef-other)


def clutter_free(c: Crop, x0: float, x1: float) -> np.ndarray:
    """The ink without lines, heads, stems and bars of the OCR (for the marks that stand between columns)."""
    m = c.nl.copy()
    for h in c.d["heads"]:
        if x0 - 40 <= h["x"] <= x1 + 40:
            hw, hh = h["w"] / 2 + 1, h["h"] / 2 + 1
            m[max(int(h["y"] - hh), 0):int(h["y"] + hh) + 1, max(int(h["x"] - hw), 0):int(h["x"] + hw) + 1] = False
    for s in c.d["stems"]:
        if x0 - 10 <= s["x"] <= x1 + 10:
            m[max(int(s["y0"]), 0):int(s["y1"]) + 1, max(int(s["x"]) - 3, 0):int(s["x"]) + 4] = False
    for bx in c.bars:
        m[:, max(int(bx) - 3, 0):int(bx) + 4] = False
    return m


def add_bass_dots(c: Crop, si: int, b: dict) -> dict:
    """The two dots of a clave de fa stand right of its body: add the small ink blobs that sit there."""
    sp = c.sp_at(si, b["x0"])
    h = b["y1"] - b["y0"]
    box = (b["x1"] - 2, b["y0"] - 0.3 * sp, b["x1"] + 0.9 * sp, b["y1"] + 0.3 * sp)
    small = [d for d in blobs_of(c.nl, box, 4) if (d["x1"] - d["x0"]) <= 0.55 * sp and (d["y1"] - d["y0"]) <= 0.55 * sp and d["y0"] >= b["y0"] - 0.3 * sp and d["x0"] - b["x1"] <= 0.7 * sp]
    if len(small) > 2:
        small = sorted(small, key=lambda d: d["x0"])[:2]
    _ = h
    return {"x0": b["x0"], "y0": min([b["y0"]] + [d["y0"] for d in small]), "x1": max([b["x1"]] + [d["x1"] for d in small]), "y1": max([b["y1"]] + [d["y1"] for d in small]), "area": b["area"]}


def locate_clef(c: Crop, si: int, kind: str, x0: float, x1: float, line_start: bool, prefer: tuple[float, float] | None = None) -> tuple[dict | None, str, int | None]:
    """The ink blob of a clef of pentagrama ``si`` between x0 and x1 -> (blob, source, OCR clef index)."""
    ys = c.band(si, (x0 + x1) / 2)
    sp = c.sp_at(si, (x0 + x1) / 2)
    mask = c.nl if line_start else clutter_free(c, x0, x1)
    # the strokes of a clef cut by the staff lines (the ball of a bass clef from its body) are joined again by a 2 px dilation
    mask = cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if line_start:  # text left of the staff (a name, a number) is no clef
        x0 = max(x0, min(l[0] for l in c.d["staffs"][si]["lines"]) - 0.5 * sp)
    lo_y, hi_y = ys[0] - 2.2 * sp, ys[1] + 2.2 * sp
    # the neighbour staff's band must not be taken: clip at half way
    for sj in range(len(c.names)):
        if sj == si:
            continue
        t, b = c.top_bottom_global(sj)
        if b < ys[0]:
            lo_y = max(lo_y, (b + ys[0]) / 2)
        if t > ys[1]:
            hi_y = min(hi_y, (ys[1] + t) / 2)
    if line_start:
        return _line_start_clef(c, si, kind, x0, x1, ys, sp, lo_y, hi_y)
    cands = []
    for b in blobs_of(mask, (x0, lo_y, x1, hi_y), min_area=int(0.15 * sp * sp)):
        w, h = (b["x1"] - b["x0"]) / sp, (b["y1"] - b["y0"]) / sp
        cy = (b["y0"] + b["y1"]) / 2
        if not (ys[0] - 0.6 * sp <= cy <= ys[1] + 0.6 * sp):
            continue
        if h > 8.5 or w < 0.7:
            continue
        if line_start and h >= 4.6 and w < 1.0:  # a bar line or the brace
            continue
        if clef_kind_ok(kind, h, w):
            cands.append({"x0": b["x0"] + 2, "y0": b["y0"] + 2, "x1": b["x1"] - 2, "y1": b["y1"] - 2, "area": b["area"]})
    if not cands:
        return None, "", None
    if line_start:  # the clef is the leftmost big blob of the zone (the armadura and the metre come after it)
        amax = max(b["area"] for b in cands)
        cands = [min((b for b in cands if b["area"] >= 0.35 * amax), key=lambda b: b["x0"])]
    ocr_idx = None
    best = None
    for b in cands:
        score = float(b["area"])
        if any(o["staff"] == c.names[si] and b["x0"] - 2 <= o["x"] <= b["x1"] + 2 for o in c.d.get("clefs", [])):
            score *= 3
        if prefer is not None:  # the blob that stands where the columns of the file say, then the biggest
            cx = (b["x0"] + b["x1"]) / 2
            d = max(prefer[0] - cx, cx - prefer[1], 0.0) / SP
            score /= 1.0 + 2.0 * d
        if best is None or score > best[0]:
            best = (score, b)
    b = best[1]
    src = "ink"
    for i, o in enumerate(c.d.get("clefs", [])):
        if o["staff"] == c.names[si] and b["x0"] - 2 <= o["x"] <= b["x1"] + 2:
            src, ocr_idx = "ocr+ink", i
    if kind == "bass":
        b = add_bass_dots(c, si, b)
    return b, src, ocr_idx


def _line_start_clef(c: Crop, si: int, kind: str, x0: float, x1: float, ys, sp: float, lo_y: float, hi_y: float):
    """The clef of the line start: the first run of ink columns (gaps up to 0.33 space joined) in the staff band of the context zone that has
    the size of a clef, with the brace and the bar lines left out. -> (blob, source, None)"""
    bs = blobs_of(c.nl, (x0, lo_y, x1, hi_y), min_area=int(0.05 * sp * sp))
    keep = []
    for b in bs:
        w, h = (b["x1"] - b["x0"]) / sp, (b["y1"] - b["y0"]) / sp
        cy = (b["y0"] + b["y1"]) / 2
        if (h >= 3.0 and w < 0.45) or (h >= 4.6 and w < 1.2):  # a bar line, the brace
            continue
        if not (ys[0] - 0.6 * sp <= cy <= ys[1] + 0.6 * sp):
            continue
        keep.append(b)
    keep.sort(key=lambda b: b["x0"])
    max_w = (3.1 if kind == "treble" else 3.3) * sp  # a clef next to the first sign of the armadura would join it: stop at a clef's width
    runs, cur, xr = [], [], -1e9
    for b in keep:
        if cur and (b["x0"] - xr > 0.33 * sp or b["x1"] - cur[0]["x0"] > max_w):
            runs.append(cur)
            cur = []
        cur.append(b)
        xr = max(xr, b["x1"]) if len(cur) > 1 else b["x1"]
    if cur:
        runs.append(cur)
    for run in runs:
        blob = {"x0": min(b["x0"] for b in run), "y0": min(b["y0"] for b in run), "x1": max(b["x1"] for b in run), "y1": max(b["y1"] for b in run),
                "area": sum(b["area"] for b in run)}
        w, h = (blob["x1"] - blob["x0"]) / sp, (blob["y1"] - blob["y0"]) / sp
        if clef_kind_ok(kind, h, w):
            return blob, "ink", None
    return None, "", None


def rec_base(c: Crop, key: str, categoria: str, subgrupo, rasgos, match, staves, parts, fields, truth) -> dict:
    return {"crop": c.id, "key": key, "categoria": categoria, "subgrupo": subgrupo, "rasgos": rasgos, "match": match, "staves": staves,
            "parts": parts, "fields": fields, "truth": truth}


def fail(c: Crop, key: str, categoria: str, subgrupo, reason: str, detail: str = "") -> dict:
    return {"crop": c.id, "key": key, "categoria": categoria, "subgrupo": subgrupo, "reason": reason, "detail": detail}


def match_clefs_and_keys(c: Crop, mctx: list[dict], recs: list, fails: list) -> None:
    """Claves (line start + changes) and armadura (line start + changes) in the order of the truth."""
    ann = c.ann
    start = c.xctx is not None
    zone_ok = start and c.xctx > 1.0 * SP
    start_clef_done: dict[str, dict] = {}  # staff -> clef blob record of the line start
    cur_key = ann.key
    # the line-start clefs and key of the ctx come first
    first_col_i = next((i for i, l in enumerate(ann.lines) if isinstance(l, Column)), len(ann.lines))
    first_bar_i = next((i for i, l in enumerate(ann.lines) if not isinstance(l, Column) and l.kind == "bar"), len(ann.lines))
    pre_end = min(first_col_i, first_bar_i)
    truth_text = {}
    for e in mctx:
        m = e["mark"]
        if start and e["i"] < pre_end:
            if m.kind == "clef" and m.staff not in truth_text:
                truth_text[m.staff] = mark_text(c, m)
            if m.kind == "key" and "key" not in truth_text:
                truth_text["key"] = mark_text(c, m)
    if start:
        zone_x1 = c.xctx
        key_zone = zone_x1
        for si, name in enumerate(c.names):
            kind = next(s.clef for s in ann.staves if s.name == name)
            key = f"claves:{name}:ctx"
            if kind not in ("treble", "bass"):
                fails.append(fail(c, key, "claves", None, "clef-other", kind))
                continue
            if not zone_ok:
                fails.append(fail(c, key, "claves", None, "ctx-outside-crop", f"xctx={zone_x1:.0f}"))
                continue
            b, src, oi = locate_clef(c, si, kind, 0.0, zone_x1, True)
            if b is None and c.first_x:  # the segmenter's context zone may stop short of the clef: look up to the first note
                ext = min(c.first_x - 0.5 * SP, zone_x1 + 12 * SP)
                if ext > zone_x1:
                    b, src, oi = locate_clef(c, si, kind, 0.0, ext, True)
                    if b is not None:
                        src += "-beyond-ctxzone"
                        key_zone = max(key_zone, ext)
            if b is None:
                fails.append(fail(c, key, "claves", None, "clef-not-found", "context zone"))
                continue
            start_clef_done[name] = {"blob": b, "kind": kind, "si": si}
            hs = (b["y1"] - b["y0"]) / c.sp_at(si, b["x0"])
            recs.append(rec_base(c, key, "claves", "clave-de-sol" if kind == "treble" else "clave-de-fa", ["inicio-de-linea"], "full", [name],
                                 [{"label": "clave", "box": bbox_of(b), "ocr": ["clefs", oi] if oi is not None else None, "staff": name}],
                                 {"clef": kind, "source": src, "height_sp": round(hs, 2), "line_start": True},
                                 [truth_text.get(name, f"ctx {name}={kind}")]))
        # the line-start armadura
        n_key = key_count(ann.key)
        if n_key > 0:
            records_key(c, "ctx", ann.key, "0", 0.0, key_zone, start_clef_done, recs, fails, truth_text.get("key", f"ctx key={ann.key}"), zone_ok)
    skipped_clef: set[str] = set()
    skipped_key = False
    for e in mctx:
        m = e["mark"]
        if m.kind not in ("clef", "key"):
            continue
        in_pre = start and e["i"] < pre_end
        if in_pre and m.kind == "clef" and m.staff in c.names and m.staff not in skipped_clef:
            skipped_clef.add(m.staff)  # the line-start clef: made above from the ctx
            continue
        if in_pre and m.kind == "key" and m.value == ann.key and not skipped_key:
            skipped_key = True
            continue
        # a change inside the crop
        if m.kind == "clef":
            if m.staff not in c.names:
                continue
            si = c.names.index(m.staff)
            key = f"claves:{m.staff}:m{m.line}"
            if m.value not in ("treble", "bass"):
                fails.append(fail(c, key, "claves", None, "clef-other", f"{m.value}"))
                continue
            lo_s, hi_s = e["b"][m.staff]
            b, src, oi = locate_clef(c, si, m.value, lo_s, hi_s, False, prefer=(e["lo"] - 1.5 * SP, e["hi"] + 1.5 * SP))
            if b is None:
                fails.append(fail(c, key, "claves", None, "clef-not-found", f"x {lo_s:.0f}-{hi_s:.0f}"))
                continue
            sp = c.sp_at(si, b["x0"])
            hs = (b["y1"] - b["y0"]) / sp
            ref = start_clef_done.get(m.staff)
            small = hs < (5.5 if m.value == "treble" else 2.6)
            if ref and ref["kind"] == m.value:
                small = small or hs < 0.8 * ((ref["blob"]["y1"] - ref["blob"]["y0"]) / sp)
            recs.append(rec_base(c, key, "claves", "clave-de-sol" if m.value == "treble" else "clave-de-fa",
                                 ["medio-de-linea"] + (["pequena"] if small else []), "full", [m.staff],
                                 [{"label": "clave", "box": bbox_of(b), "ocr": ["clefs", oi] if oi is not None else None, "staff": m.staff}],
                                 {"clef": m.value, "source": src, "height_sp": round(hs, 2), "line_start": False}, [mark_text(c, m)]))
            e["right"] = b["x1"]
        else:  # a key change inside the crop
            key_lo, key_hi = e["lo"], e["hi"]
            # the clefs located just before (same run of marks) push the left edge
            for e2 in mctx:
                if e2["i"] < e["i"] and e2["mark"].kind == "clef" and e2.get("right") and e2["ncol_before"] == e["ncol_before"] and e2["nbar_before"] == e["nbar_before"]:
                    key_lo = max(key_lo, e2["right"] + 0.1 * SP)
            records_key(c, f"m{m.line}", m.value, cur_key, key_lo, key_hi, None, recs, fails, mark_text(c, m), True)
            cur_key = m.value


def key_count(k: str) -> int:
    return 0 if k == "0" else int(k[:-1])


def key_type(k: str) -> str | None:
    return None if k == "0" else k[-1]


def naturals_expected(old: str, new: str) -> int:
    no, nn = key_count(old), key_count(new)
    if no == 0:
        return 0
    if key_type(old) == key_type(new) and nn >= no:
        return 0
    if key_type(old) == key_type(new):
        return no - nn
    return no


def stem_clusters(c: Crop, si: int, mask: np.ndarray, lo: float, hi: float, sp: float) -> list[tuple[int, int]]:
    """The vertical strokes (a flat's stem, the two bars of a sharp or a becuadro) in the region: clusters of columns whose ink run is at least
    1.5 spaces tall. -> [(x0, x1)] left to right."""
    ys = c.band(si, (lo + hi) / 2)
    y0, y1 = int(max(ys[0] - 1.6 * sp, 0)), int(min(ys[1] + 1.6 * sp, c.H))
    xa, xb = int(max(lo, 0)), int(min(hi, c.W))
    if xb - xa < 3 or y1 - y0 < 3:
        return []
    sub = mask[y0:y1, xa:xb]
    run = np.zeros(sub.shape[1], int)
    for x in range(sub.shape[1]):
        best = cur = 0
        for v in sub[:, x]:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        run[x] = best
    on = (run >= 1.3 * sp) & (run <= 3.85 * sp)  # a bar line or a brace is longer than any sign's stroke
    out = []
    x = 0
    while x < len(on):
        if on[x]:
            z = x
            while z + 1 < len(on) and (on[z + 1] or (z + 2 < len(on) and on[z + 2])):
                z += 1
            out.append((xa + x, xa + z + 1))
            x = z + 1
        else:
            x += 1
    return out


def key_units(clusters: list[tuple[int, int]], n_nat: int, n_new: int, kind: str | None, sp: float):
    """Group the stroke clusters into signs: the first ``n_nat`` are becuadros, then ``n_new`` signs. A flat has one stem; a sharp and a becuadro
    two bars, but a thick print may merge them, so a sign has one or two clusters; the nearest clusters are paired (smallest gaps). Clusters after
    the last sign (a metre, a note) are dropped. -> (units: list of cluster lists, n clusters not used) or None when there are too few."""
    U = n_nat + n_new
    if U == 0:
        return None
    # the key is the first run of clusters with gaps up to GAP_KEY spaces
    m = 1
    while m < len(clusters) and (clusters[m][0] - clusters[m - 1][1]) / sp <= GAP_KEY:
        m += 1
    if not clusters:
        return None
    spu_max = [2 if (k < n_nat or kind != "b") else 1 for k in range(U)]
    m = min(m, sum(spu_max))
    if m < U:
        return None
    gap = lambda i: (clusters[i][0] - clusters[i - 1][1]) / sp  # noqa: E731  gap before cluster i
    INF = 1e9
    # f[i][k]: the best cost to put the first i clusters into the first k units
    f = [[INF] * (U + 1) for _ in range(m + 1)]
    back = [[0] * (U + 1) for _ in range(m + 1)]
    f[0][0] = 0.0
    for i in range(m + 1):
        for k in range(U):
            if f[i][k] >= INF:
                continue
            for sz in (1, 2):
                if sz > spu_max[k] or i + sz > m:
                    continue
                cost = 0.5 if sz == 1 else gap(i + 1)
                if f[i][k] + cost < f[i + sz][k + 1]:
                    f[i + sz][k + 1] = f[i][k] + cost
                    back[i + sz][k + 1] = sz
    if f[m][U] >= INF:
        # more clusters than the units can hold were cut above, so this means too few for U units
        return None
    units, i, k = [], m, U
    while k > 0:
        sz = back[i][k]
        units.append(clusters[i - sz:i])
        i -= sz
        k -= 1
    units.reverse()
    return units, len(clusters) - m


def records_key(c: Crop, tag: str, new: str, old: str, x_lo: float, x_hi: float, clefs: dict | None, recs: list, fails: list, truth: str, zone_ok: bool) -> None:
    """One armadura record per pentagrama of the crop in the region [x_lo, x_hi]: the signs are counted on the ink by their vertical strokes."""
    n_new = key_count(new)
    n_nat = 0 if tag == "ctx" else naturals_expected(old, new)
    line_start = tag == "ctx"
    for si, name in enumerate(c.names):
        key = f"armadura:{name}:{tag}"
        if not zone_ok:
            fails.append(fail(c, key, "armadura", None, "ctx-outside-crop", f"xctx={x_hi:.0f}"))
            continue
        lo = x_lo
        if line_start:
            cl = (clefs or {}).get(name)
            if cl is None:
                fails.append(fail(c, key, "armadura", None, "clef-not-found", "no clef to start from"))
                continue
            lo = cl["blob"]["x1"] + 0.1 * SP
        sp = c.sp_at(si, lo)
        ys = c.band(si, lo)
        mask = c.nl if line_start else clutter_free(c, x_lo, x_hi)
        clusters = stem_clusters(c, si, mask, lo, x_hi, sp)
        res = key_units(clusters, n_nat, n_new, key_type(new), sp)
        x_end = x_hi
        if res is None and line_start and c.first_x and c.first_x - 0.5 * SP > x_hi:
            # the segmenter's context zone can stop inside the armadura: look on up to the first note
            x_end = min(c.first_x - 0.5 * SP, x_hi + 12 * SP)
            clusters = stem_clusters(c, si, mask, lo, x_end, sp)
            res = key_units(clusters, n_nat, n_new, key_type(new), sp)
        n_use_nat = n_nat
        if res is None and n_nat:  # a change that prints no becuadros
            res = key_units(clusters, 0, n_new, key_type(new), sp)
            n_use_nat = 0
        if res is None:
            reason = "key-count"
            fails.append(fail(c, key, "armadura", None, reason,
                              f"expected {n_new}" + (f" (+{n_nat} becuadros)" if n_nat else "") + f", {len(clusters)} vertical strokes found"))
            continue
        units, extras = res
        sub = "cambio-con-becuadros" if n_use_nat > 0 else SIGN_KIND.get(key_type(new) or "", None)
        if sub is None:
            fails.append(fail(c, key, "armadura", None, "key-count", "key 0 with no signs"))
            continue
        # a box per sign: the ink in the columns of its strokes (a flat's bowl hangs right of its stem)
        y0, y1 = int(max(ys[0] - 1.6 * sp, 0)), int(min(ys[1] + 1.6 * sp, c.H))
        boxes = []
        for k, u in enumerate(units):
            xa = max(u[0][0] - 2, 0)
            nxt = units[k + 1][0][0] - 2 if k + 1 < len(units) else x_end
            xb = int(min(u[-1][1] + (0.85 * sp if len(u) == 1 else 2), nxt - 1, x_end))
            sub_m = mask[y0:y1, xa:xb]
            ysx, xsx = np.nonzero(sub_m.any(1))[0], np.nonzero(sub_m.any(0))[0]
            if len(ysx) == 0:
                boxes = []
                break
            boxes.append([float(xa + xsx[0]), float(y0 + ysx[0]), float(xa + xsx[-1] + 1), float(y0 + ysx[-1] + 1)])
        if not boxes:
            fails.append(fail(c, key, "armadura", None, "key-count", "no ink under the strokes"))
            continue
        pp = [{"label": "armadura", "box": [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)],
               "ocr": None, "staff": name}]
        for i, b in enumerate(boxes):
            pp.append({"label": "signo-armadura", "box": b, "ocr": None, "staff": name, "n": i + 1, **({"natural": True} if i < n_use_nat else {})})
        recs.append(rec_base(c, key, "armadura", sub, [], "full", [name], pp,
                             {"key": new, "old_key": old, "n_signs": n_new, "n_naturals": n_use_nat, "line_start": line_start, "extra_strokes": extras},
                             [truth]))


def nearest_staff(c: Crop, y: float, x: float) -> int:
    best, bd = 0, 1e9
    for si in range(len(c.names)):
        t, b = c.band(si, x)
        d = 0.0 if t <= y <= b else min(abs(y - t), abs(y - b))
        if d < bd:
            best, bd = si, d
    return best


# ------------------------------------------------------------------ octavas

def octava_window(c: Crop, si: int, above: bool) -> tuple[float, float]:
    t, b = c.top_bottom_global(si)
    sp = c.sp_at(si, c.W / 2)
    if above:
        y0, y1 = t - 10.0 * sp, t - 0.6 * sp
        for sj in range(len(c.names)):
            if sj != si:
                tj, bj = c.top_bottom_global(sj)
                if bj < t:
                    y0 = max(y0, bj + 0.8 * sp)
        return max(y0, 0), y1
    y0, y1 = b + 0.6 * sp, b + 10.0 * sp
    for sj in range(len(c.names)):
        if sj != si:
            tj, bj = c.top_bottom_global(sj)
            if tj > b:
                y1 = min(y1, tj - 0.8 * sp)
    return y0, min(y1, c.H)


def octava_masked_ink(c: Crop, y0: float, y1: float) -> np.ndarray:
    """The raw ink of the window with the heads, stems, beams, signs, digits, dots, bars, clefs and ledger lines of the OCR taken out."""
    m = c.ink.copy()
    m[c.beam] = False
    for h in c.d["heads"]:
        hw, hh = h["w"] / 2 + 2, h["h"] / 2 + 2
        m[max(int(h["y"] - hh), 0):int(h["y"] + hh) + 1, max(int(h["x"] - hw), 0):int(h["x"] + hw) + 1] = False
    for s in c.d["stems"]:
        m[max(int(s["y0"]) - 2, 0):int(s["y1"]) + 3, max(int(s["x"]) - 3, 0):int(s["x"]) + 4] = False
    for b in c.d.get("bars", []):
        m[:, max(int(b["x"]) - 3, 0):int(b["x"]) + 4] = False
    for g in c.d.get("ledgers", []):
        m[max(int(g["y"]) - 3, 0):int(g["y"]) + 4, max(int(g["x0"]) - 6, 0):int(g["x1"]) + 7] = False
    for g in c.d.get("signs", []):
        m[max(int(g["y"] - 1.5 * SP), 0):int(g["y"] + 1.5 * SP), max(int(g["x"] - 0.8 * SP), 0):int(g["x"] + 0.8 * SP)] = False
    for g in c.d.get("clefs", []):
        m[max(int(g["y0"]), 0):int(g["y1"]), max(int(g["x"] - 1.6 * SP), 0):int(g["x"] + 1.6 * SP)] = False
    m[:int(y0)] = False
    m[int(y1) + 1:] = False
    return m


def trim_number(m: np.ndarray, b: dict, sp: float) -> dict | None:
    sub = m[b["y0"]:b["y1"], b["x0"]:b["x1"]]
    hts = sub.sum(0)
    ok = np.nonzero(hts >= 0.45 * sp)[0]
    if len(ok) == 0:
        return None
    x1 = b["x0"] + int(ok[-1]) + 1
    sub2 = sub[:, :int(ok[-1]) + 1]
    ys = np.nonzero(sub2.any(1))[0]
    return {"x0": b["x0"], "x1": x1, "y0": b["y0"] + int(ys[0]), "y1": b["y0"] + int(ys[-1]) + 1, "area": int(sub2.sum())}


def octava_chains(c: Crop, si: int, above: bool) -> list[dict]:
    """The dashed or dotted lines (with their number at the left end and their hook at the right) on the ink above / below a pentagrama."""
    sp = c.sp_at(si, c.W / 2)
    y0, y1 = octava_window(c, si, above)
    if y1 - y0 < 1.0 * sp:
        return []
    m = octava_masked_ink(c, y0, y1)
    bs = blobs_of(m, (0, y0, c.W, y1), min_area=4)
    dashes = [b for b in bs if (b["y1"] - b["y0"]) <= 0.36 * sp and 0.06 * sp <= (b["x1"] - b["x0"]) <= 1.7 * sp]
    used: set[int] = set()
    chains = []
    order = sorted(range(len(dashes)), key=lambda i: dashes[i]["x0"])
    cyd = [(d["y0"] + d["y1"]) / 2 for d in dashes]
    for seed in order:
        if seed in used:
            continue
        chain = [seed]
        last = seed
        for i in order:  # follow the line: the next dash is within 3 px of the previous one in y (a scan may be slightly rotated)
            if i in used or i == seed or dashes[i]["x0"] <= dashes[last]["x1"]:
                continue
            if dashes[i]["x0"] - dashes[last]["x1"] <= 1.9 * sp and abs(cyd[i] - cyd[last]) <= 3.0:
                chain.append(i)
                last = i
        if len(chain) >= 3:
            for i in chain:
                used.add(i)
            xs = [dashes[i] for i in chain]
            chains.append({"dashes": xs, "x0": min(d["x0"] for d in xs), "x1": max(d["x1"] for d in xs), "y": float(np.mean([cyd[i] for i in chain]))})
    out = []
    for ch in chains:
        dsh_ids = {id(d) for d in ch["dashes"]}
        # number: blobs left of the first dash (and above / below the line level), not dashes of the chain
        nums = []
        for b in bs:
            if id(b) in dsh_ids:
                continue
            h, w = (b["y1"] - b["y0"]) / sp, (b["x1"] - b["x0"]) / sp
            cy = (b["y0"] + b["y1"]) / 2
            if ch["x0"] - 3.6 * sp <= b["x0"] <= ch["x0"] + 0.4 * sp and abs(cy - ch["y"]) <= 1.6 * sp and 0.25 <= h <= 2.4 and w <= 4.0 and b["x1"] - b["x0"] >= 3:
                if b["x1"] > ch["x0"] - 0.1 * sp:  # the number touches the first dash: cut the blob where its height falls to a dash's
                    b = trim_number(m, b, sp)
                    if b is None:
                        continue
                nums.append(b)
        # the hook: a short stroke at the right end
        hook = []
        for b in bs:
            if id(b) in dsh_ids or b in nums:
                continue
            h = (b["y1"] - b["y0"]) / sp
            if ch["x1"] - 0.5 * sp <= b["x0"] <= ch["x1"] + 1.0 * sp and 0.35 <= h <= 1.8 and b["y0"] - 4 <= ch["y"] <= b["y1"] + 4 and (b["x1"] - b["x0"]) <= 0.9 * sp:
                hook.append(b)
        # chain y band: the line's thickness
        ly0 = min(d["y0"] for d in ch["dashes"])
        ly1 = max(d["y1"] for d in ch["dashes"])
        lines_box = [float(ch["x0"]), float(ly0), float(ch["x1"]), float(ly1)]
        if hook:
            hb = union(hook)
            lines_box = [lines_box[0], min(lines_box[1], hb[1]), max(lines_box[2], hb[2]), max(lines_box[3], hb[3])]
        if len(nums) > 1:
            # the number is the blob nearest to the line's level, with the blobs that go with it in the same word (the 5 of 15, the va of 8va):
            # a fingering digit above or below it, or another sign left of it, is not part of it (the user, 2026-12-09)
            seed = min(nums, key=lambda b: (abs((b["y0"] + b["y1"]) / 2 - ch["y"]) / sp + 0.5 * abs(ch["x0"] - b["x1"]) / sp))
            hs = seed["y1"] - seed["y0"]
            grp = [seed]
            grew = True
            while grew:
                grew = False
                gb = union(grp)
                for b in nums:
                    if b in grp:
                        continue
                    hb = b["y1"] - b["y0"]
                    gap = max(b["x0"] - gb[2], gb[0] - b["x1"])
                    if gap <= 0.45 * sp and abs((b["y0"] + b["y1"]) / 2 - (seed["y0"] + seed["y1"]) / 2) <= 0.3 * hs and 0.4 <= hb / hs <= 1.7:
                        grp.append(b)
                        grew = True
            nums = grp
        num_box = union(nums) if nums else None
        out.append({"x0": ch["x0"], "x1": max(ch["x1"], lines_box[2]), "y": ch["y"], "num_box": num_box, "line_box": lines_box,
                    "n_dashes": len(ch["dashes"]), "hook": bool(hook)})
    out.sort(key=lambda o: o["x0"])
    return out


def match_octavas(c: Crop, mctx: list[dict], recs: list, fails: list) -> None:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in mctx:
        m = e["mark"]
        if m.kind in ("8va", "8vb", "15ma", "15mb") and m.staff in c.names:
            groups[(m.staff, m.kind)].append(e)
    for (staff, kind), es in groups.items():
        si = c.names.index(staff)
        above = kind in ("8va", "15ma")
        chains = octava_chains(c, si, above)
        # the intervals of the truth: start..end pairs in order
        ivs = []
        cur = None
        for e in sorted(es, key=lambda e: e["i"]):
            if e["mark"].value == "start":
                if cur is not None:
                    ivs.append(cur)
                cur = {"start": e, "end": None}
            else:
                if cur is not None and cur["end"] is None:
                    cur["end"] = e
                    ivs.append(cur)
                    cur = None
                else:
                    ivs.append({"start": None, "end": e})
        if cur is not None:
            ivs.append(cur)
        taken: set[int] = set()
        sp = c.sp_at(si, c.W / 2)
        for n, iv in enumerate(ivs, 1):
            s, e_ = iv["start"], iv["end"]
            lo = (s["b"][staff][1] - 4.0 * sp) if s is not None else 0.0  # the line starts at the next column of its pentagrama
            hi = (e_["b"][staff][0] + 1.5 * sp) if e_ is not None else float(c.W)  # and ends after the previous one
            if s is not None and not s["x_known"]:
                lo = 0.0
            if e_ is not None and not e_["x_known"]:
                hi = float(c.W)
            best, bo = None, 0.0
            for j, ch in enumerate(chains):
                if j in taken:
                    continue
                ov = min(hi, ch["x1"]) - max(lo, ch["x0"])
                if ov > bo:
                    best, bo = j, ov
            tag = f"octavas:{staff}:{kind}-{n}"
            tr = [mark_text(c, x["mark"]) for x in (s, e_) if x is not None]
            sub = OCTAVA_SUB[kind]
            if best is None or bo < 1.0 * sp:
                for part in ("inicio" if s is not None else None, "fin" if e_ is not None else None):
                    if part:
                        fails.append(fail(c, f"{tag}-{part}", "octavas", sub, "octava-line-missing", f"x {lo:.0f}-{hi:.0f}"))
                continue
            taken.add(best)
            ch = chains[best]
            lb = ch["line_box"]
            length_sp = (lb[2] - lb[0]) / sp
            fields = {"kind": kind, "n_dashes": ch["n_dashes"], "line_sp": round(length_sp, 1), "hook": ch["hook"], "has_number": ch["num_box"] is not None,
                      "has_start": s is not None, "has_end": e_ is not None}
            if s is not None and ch["num_box"] is None:
                fails.append(fail(c, f"{tag}-inicio", "octavas", sub, "octava-number-missing", "no number left of the line"))
                s_ok = False
            else:
                s_ok = s is not None
            # the user (2026-12-09): an octava is the pack of its number AND the dashed line beside it; a number alone, or a line alone (the end of
            # a line whose number is in another crop), is no octava and gets no record. One record per pack, the WHOLE line (to its hook, or to
            # the crop's edge when the line goes on).
            if not s_ok:
                if e_ is not None:
                    fails.append(fail(c, f"{tag}-fin", "octavas", sub, "octava-no-number", "a line end with no number in the crop: no pack"))
                continue
            ends = e_ is not None and (ch["hook"] or ch["x1"] < c.W - 3 * sp)
            parts = [{"label": "octava-numero", "box": ch["num_box"], "ocr": None, "staff": staff},
                     {"label": "octava-linea", "box": lb, "ocr": None, "staff": staff}]
            fields["has_end"] = bool(ends)
            recs.append(rec_base(c, f"{tag}-pack", "octavas", sub, ["linea-entera"] if ends else ["llega-al-borde"], "full", [staff], parts, fields, tr))


# ------------------------------------------------------------------ silencio candidates

def overlap(a, b, pad: float = 1.0) -> bool:
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


SHAPE_FILTER = True
MERGE_PIECES = False


def classify_rest(sub: np.ndarray, w: float, h: float) -> tuple[bool, str | None, dict]:
    """Does this blob (staff lines removed; ``w``, ``h`` in staff spaces) have the shape of a silencio? -> (keep, kind_guess, features).

    Measured on 220 candidates looked at by eye (the check set of the report): a silencio is a solid, dark symbol with a body thicker than a
    stroke (a slur, a hairpin, a flag and a digit are thin or small); stacked digits and chords of whole notes are too dense or too tall.
    - ``redonda-o-blanca``: a filled block about 1 to 1.6 spaces wide, at most 1.15 tall and wider than tall;
    - the others are 1.7 to 4.05 spaces tall: the bottom third holds a hook (ink fill at least 0.38) for a ``negra``; otherwise a thin diagonal
      stem hangs under the flags: ``corchea`` (under 2.5 spaces tall), ``semicorchea`` (2.5 to 3.4), ``fusa-o-mas-corta`` (3.4 and more);
    """
    hh, ww = sub.shape
    area = float(sub.sum()) / (SP * SP)
    fill = float(sub.sum()) / max(sub.size, 1)
    core = float(cv2.erode(sub.astype(np.uint8), np.ones((5, 5), np.uint8)).sum()) / (SP * SP)
    third = sub[2 * hh // 3:]
    bfill = float(third.sum()) / max(third.size, 1)
    feat = {"fill": round(fill, 2), "core_sp2": round(core, 2), "bottom_fill": round(bfill, 2)}
    if w >= 0.9 and h <= 1.15 and fill >= 0.68 and w / max(h, 1e-6) >= 1.2:
        return True, "redonda-o-blanca", feat
    if fill > 0.67 or area > 3.0 or h > 4.05:
        return False, None, feat
    if h >= 1.7 and 0.65 <= w <= 1.6 and core >= 0.2:
        if bfill >= 0.38:  # a negra is 0.73 to 1.6 wide (an arpeggio sign is narrower) and at least 2.15 tall (not a word or a digit)
            return (True, "negra", feat) if (w >= 0.73 and h >= 2.15) else (False, None, feat)
        return True, "corchea" if h < 2.5 else "semicorchea" if h < 3.4 else "fusa-o-mas-corta", feat
    return False, None, feat


def silencio_candidates(c: Crop, mctx: list[dict], known: list[list[float]] | None = None) -> list[dict]:
    if c.first_x is None:
        return []
    x_from = c.first_x
    x_to = c.bars[-1] if c.bars else float(c.W)
    # the other OCR things, as boxes
    boxes = []
    for h in c.d["heads"]:
        boxes.append((h["x"] - h["w"] / 2, h["y"] - h["h"] / 2, h["x"] + h["w"] / 2, h["y"] + h["h"] / 2))
    for s in c.d["stems"]:
        boxes.append((s["x"] - 2, s["y0"], s["x"] + 2, s["y1"]))
    for g in c.d.get("signs", []):
        r = 0.4 if g.get("small") else 0.6
        boxes.append((g["x"] - r * SP, g["y"] - 1.2 * r * SP * 1.6, g["x"] + r * SP, g["y"] + 1.2 * r * SP * 1.6))
    for g in c.d.get("dots", []):
        boxes.append((g["x"] - 0.25 * SP, g["y"] - 0.25 * SP, g["x"] + 0.25 * SP, g["y"] + 0.25 * SP))
    for g in c.d.get("digits", []):
        boxes.append((g["x"] - 0.5 * SP, g["y"] - 0.7 * SP, g["x"] + 0.5 * SP, g["y"] + 0.7 * SP))
    for g in c.d.get("clefs", []):
        boxes.append((g["x"] - 1.2 * SP, g["y0"], g["x"] + 1.2 * SP, g["y1"]))
    for b in c.d.get("bars", []):
        boxes.append((b["x"] - 3, 0, b["x"] + 3, c.H))
    if c.xctx:
        boxes.append((0, 0, c.xctx, c.H))
    for kb in known or []:  # the clefs, armaduras and octava lines found by this module
        boxes.append((kb[0] - 1, kb[1] - 1, kb[2] + 1, kb[3] + 1))
    boxes_a = np.array(boxes, np.float32) if boxes else np.zeros((0, 4), np.float32)
    cols = column_xs(c)
    rest_marks = []
    for e in mctx:
        if e["mark"].kind == "rest":
            rest_marks.append(e)
    out = []
    n_blobs = 0
    bands = []
    for si in range(len(c.names)):
        bands.append(c.top_bottom_global(si))
    # a silencio broken by the line removal (a quarter rest in two halves) is joined again by a 1 px dilation; boxes shrink back by 1 px
    cand_mask = cv2.dilate(c.nl.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0 if MERGE_PIECES else c.nl
    for b in blobs_of(cand_mask, (x_from, 0, x_to, c.H), min_area=int(0.08 * SP * SP)):
        if MERGE_PIECES:
            b = {"x0": b["x0"] + 1, "y0": b["y0"] + 1, "x1": b["x1"] - 1, "y1": b["y1"] - 1, "area": b["area"]}
        n_blobs += 1
        w, h = (b["x1"] - b["x0"]) / SP, (b["y1"] - b["y0"]) / SP
        if not (0.4 <= h <= 4.5) or not (0.35 <= w <= 3.0):
            continue
        shape = classify_rest(c.nl[b["y0"]:b["y1"], b["x0"]:b["x1"]], w, h) if SHAPE_FILTER else (True, None, {})
        if not shape[0]:
            continue
        cx, cy = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
        if cx < x_from:
            continue
        si = None
        for k, (t, bt) in enumerate(bands):
            if t - SP <= cy <= bt + SP:
                si = k if si is None or abs(cy - (t + bt) / 2) < abs(cy - (bands[si][0] + bands[si][1]) / 2) else si
        if si is None:
            continue
        bb = (b["x0"], b["y0"], b["x1"], b["y1"])
        if len(boxes_a):
            hit = (boxes_a[:, 0] < bb[2] + 1) & (boxes_a[:, 2] > bb[0] - 1) & (boxes_a[:, 1] < bb[3] + 1) & (boxes_a[:, 3] > bb[1] - 1)
            if hit.any():
                continue
        if c.beam[b["y0"]:b["y1"], b["x0"]:b["x1"]].any():
            continue
        out.append({"b": b, "si": si, "w": w, "h": h, "cx": cx, "kind": shape[1], "shape": shape[2]})
    recs = []
    for n, o in enumerate(out, 1):
        b = o["b"]
        hint = [mark_text(c, e["mark"]) for e in rest_marks if e["lo"] - 0.3 * SP <= o["cx"] <= e["hi"] + 0.3 * SP and e["x_known"]]
        name = c.names[o["si"]]
        recs.append(rec_base(c, f"silencios:{name}:c{n}", "silencios", None, [], "candidate", [name],
                             [{"label": "silencio", "box": bbox_of(b), "ocr": None, "staff": name}],
                             {"truth_rest": hint, "height_sp": round(o["h"], 2), "width_sp": round(o["w"], 2), "kind_guess": o["kind"], **o["shape"]}, []))
    return recs


# ------------------------------------------------------------------ main

def match_marks(crop_id: str) -> tuple[list[dict], list[dict]]:
    c = Crop(crop_id)
    mctx = mark_context(c)
    recs: list[dict] = []
    fails: list[dict] = []
    match_clefs_and_keys(c, mctx, recs, fails)
    match_octavas(c, mctx, recs, fails)
    known = [p["box"] for r in recs for p in r["parts"]]
    recs += silencio_candidates(c, mctx, known)
    return recs, fails


def rematch_octavas(split: str, only: str = "") -> None:
    """Rebuild ONLY the octava records of ``match/marks`` (the claves, the armadura and the silencio candidates stay as they are): the packs of
    README section 3. The octava rows of ``failures-marks.jsonl`` are replaced too."""
    ids = dev_crops(split, only)
    new_fails: list[dict] = []
    cnt: Counter = Counter()
    for cid in ids:
        path = OUT / "marks" / f"{cid}.json"
        if not path.is_file():
            continue
        old = json.loads(path.read_text())
        c = Crop(cid)
        mctx = mark_context(c)
        recs: list[dict] = []
        fails: list[dict] = []
        match_octavas(c, mctx, recs, fails)
        keep = [r for r in old if r["categoria"] != "octavas"]
        at = next((i for i, r in enumerate(keep) if r["categoria"] == "silencios"), len(keep))
        path.write_text(json.dumps(keep[:at] + recs + keep[at:], separators=(",", ":")))
        new_fails += fails
        for r in recs:
            cnt[(r["subgrupo"], tuple(r["rasgos"]))] += 1
    fp = OUT / "failures-marks.jsonl"
    rows = [json.loads(x) for x in fp.read_text().splitlines() if x.strip()] if fp.is_file() else []
    done = set(ids)
    rows = [r for r in rows if not (r["categoria"] == "octavas" and r["crop"] in done)] + new_fails
    fp.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"octavas rebuilt on {len(ids)} crops:", dict(cnt), "failures:", dict(Counter(f["reason"] for f in new_fails)))


def pick_silencios(cands: list[dict], n: int) -> list[dict]:
    """A varied subset of the silencio candidates: round robin over the kinds (the rare ones first), inside a kind over the PDFs, inside a PDF
    over the crops (the same silencio repeats bar after bar, so the first of each crop is worth more than the tenth)."""
    kinds: dict[str, dict[str, dict[str, list]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in cands:
        kinds[str(r["fields"]["kind_guess"])][r["crop"].split("__p")[0]][r["crop"]].append(r)
    seqs = []
    for kind, pdfs in kinds.items():
        per_pdf = []
        for pdf in sorted(pdfs):
            crops = [pdfs[pdf][c] for c in sorted(pdfs[pdf])]
            per_pdf.append([x for rnd in zip_longest_lists(crops) for x in rnd])
        seqs.append([x for rnd in zip_longest_lists(per_pdf) for x in rnd])
    seqs.sort(key=len)
    out: list[dict] = []
    i = 0
    while len(out) < n and any(i < len(sq) for sq in seqs):
        for sq in seqs:
            if i < len(sq) and len(out) < n:
                out.append(sq[i])
        i += 1
    return out


def zip_longest_lists(lists: list[list]) -> list[list]:
    """[[a1, a2], [b1]] -> [[a1, b1], [a2]]: the k-th elements of every list, for k = 0, 1, ..."""
    k = max((len(x) for x in lists), default=0)
    return [[x[j] for x in lists if j < len(x)] for j in range(k)]


def dev_crops(split: str, only: str = "") -> list[str]:
    sp = {r["crop"]: r["split"] for r in csv.DictReader(open(SAMPLES / "splits-3.1.csv"))}
    ids = [k for k, v in sp.items() if v == split and (SAMPLES / "ann" / f"{k}.ann").is_file()]
    return sorted(i for i in ids if only in i)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "train"])
    ap.add_argument("--only", default="")
    ap.add_argument("--octavas-only", action="store_true", help="rebuild only the octava records of match/marks (no other record changes)")
    ap.add_argument("--pick", type=int, default=-1, help="silencio candidates to pick for labelling (default 350 on train, 100 on dev; 0 = no file)")
    a = ap.parse_args()
    if a.octavas_only:
        rematch_octavas(a.split, a.only)
        return
    pick_n = a.pick if a.pick >= 0 else (350 if a.split == "train" else 100)
    (OUT / "marks").mkdir(parents=True, exist_ok=True)
    ids = dev_crops(a.split, a.only)
    t0 = time.time()
    all_fails = []
    cnt = Counter()
    full = Counter()
    reasons = Counter()
    n_cand = 0
    cands = []
    errors = []
    for n, cid in enumerate(ids):
        try:
            recs, fails = match_marks(cid)
        except Exception as e:  # noqa: BLE001
            errors.append((cid, repr(e)))
            print(f"{cid}: {e!r}", file=sys.stderr)
            continue
        (OUT / "marks" / f"{cid}.json").write_text(json.dumps(recs, separators=(",", ":")))
        all_fails += fails
        for r in recs:
            if r["categoria"] == "silencios":
                n_cand += 1
                cands.append(r)
                continue
            cnt[(r["categoria"], r["subgrupo"])] += 1
            full[r["categoria"]] += 1
        for f in fails:
            reasons[(f["categoria"], f["reason"])] += 1
            cnt[(f["categoria"], "FAIL")] += 1
        if n % 25 == 0:
            print(f"{n}/{len(ids)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    if not a.only:
        with open(OUT / "failures-marks.jsonl", "w") as f:
            for r in all_fails:
                f.write(json.dumps(r) + "\n")
    print(f"crops {len(ids)} ({len(errors)} errors) in {time.time() - t0:.0f}s")
    for (cat, sub), n in sorted(cnt.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        print(f"  {cat:12s} {str(sub):24s} {n}")
    for cat in ("claves", "armadura", "octavas"):
        fl = sum(n for (k, s), n in cnt.items() if k == cat and s == "FAIL")
        print(f"{cat}: full {full[cat]}, failures {fl}")
    for (cat, reason), n in sorted(reasons.items()):
        print(f"  failure {cat} {reason}: {n}")
    print(f"silencio candidates: {n_cand}; kind_guess: {dict(Counter(r['fields']['kind_guess'] for r in cands))}")
    if pick_n and not a.only:
        picked = pick_silencios(cands, pick_n)
        with open(OUT / f"silencio-pick-{a.split}.jsonl", "w") as f:
            for rank, r in enumerate(picked):
                f.write(json.dumps({"rank": rank, "crop": r["crop"], "key": r["key"], "kind_guess": r["fields"]["kind_guess"]}) + "\n")
        print(f"picked {len(picked)} of {n_cand} for labelling: {dict(Counter(r['fields']['kind_guess'] for r in picked))}")
    for cid, e in errors:
        print("ERROR", cid, e)


if __name__ == "__main__":
    main()
