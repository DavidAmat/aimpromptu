"""The system of a crop (Phase 3B.1, the rework of palos and grupos): which ink is the crop's own, and where its system ends.

A crop is one or more compases of ONE system (two staves, the hands, sometimes three). Its box also shows ink of the system above or below
(a stem or a beam that hangs from the staves of another passage, a whole staff at the edge). That ink is never ours: a palo, a beam box or a
grupo must not touch it. This module draws the line between the two, per column:

    b = systems.band(cid)            # cached per process; a ``Band``
    b.top, b.bottom                  # (W,) float32: our rows are top[x] <= y < bottom[x]; 0 / H where no other system is near
    b.has_top, b.has_bottom          # (W,) bool: a foreign system is near at that column (the line is a real seam, not the crop's edge)
    b.inside(box, tol=2)             # box = (x0, y0, x1, y1) in crop pixels (x1, y1 exclusive); True when it stays in the band (up to tol px)
    b.overflow(box)                  # (px above the top line, px below the bottom line), worst column of the box
    b.own_mask(), systems.own_mask(cid)   # (H, W) bool: True where a pixel belongs to our system (inside the band, not foreign ink)
    b.foreign_ink                    # (H, W) bool: ink that belongs to another system

Method (no learned part, ~20 ms a crop):

1. ink = grey < Otsu (clipped to 128..180). Seeds: our staff bands (the ink between the first and the last line of each of our staves), our
   ledger lines and our heads (the OCR's) are ours; the ink in the band of a foreign staff (the OCR's ``foreign`` and every other staff of the
   page the segmenter found, also those outside the crop: their lines are extrapolated) is foreign. A multi-source breadth-first search over the
   8-connected ink gives every pixel the label of its nearest seed (ties: ours), so a connected ink of both systems (a stem that links two beams)
   is split at the middle of the link, and ink that touches one of our seeds is never labelled foreign.
2. Free ink (touches no seed: a slur, a beam at the edge of the crop whose staff lies outside it, a text) goes with the nearest staff by the
   vertical gap of its box; a big piece (a beam, a stem: 1.7 staff spaces or more) that touches the crop's top (bottom) edge with a foreign staff on that side goes with it.
3. The seam: for the side where a foreign staff is near, a minimum-cost path from left to right (dynamic programming, steps of up to 8 px per
   column, 0.3 per px of step) in the corridor between the foreign staff's last line and our first line. A pixel costs 100 000 on our ink (never
   cut), 8 on foreign ink, and a small pull (0.05 per row) that keeps the seam 4 px above our highest ink of the neighbourhood, so it runs
   through white between the systems and hugs ours; it goes around a foreign piece where that is cheaper than a cut through it.
"""

from __future__ import annotations

import json
import os
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from numba import njit  # noqa: E402

cv2.setNumThreads(1)
warnings.filterwarnings("ignore", message="All-NaN")
from scipy.ndimage import minimum_filter1d  # noqa: E402

OCR_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = OCR_ROOT / "dataset" / "samples"
SEGS = OCR_ROOT / "dataset" / "segments"
GRAN = Path("/mnt/ssd2/aimpromptu/ocr/granular")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
OCR_DIRS = (GRAN / "ocr", Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/crops"))

SP = 24.0
NEAR_SP = 12.0  # a foreign staff whose last line is closer than this to the crop (or inside it) can have ink in it
BIG = 1.0e5  # cost of cutting our ink (more than the whole pull of a seam along a crop)
FOREIGN_COST = 8.0  # cost of cutting a foreign piece
PULL = 0.05  # per row, towards our ink
MARGIN = 4  # the seam stays this far from our ink
STEP = 8  # max rows the seam moves between two columns
LAM = 0.3  # cost per row of a step
WINDOW = 15  # columns of the neighbourhood in which our highest ink sets the pull

OWN, FOREIGN = 1, 2


# ------------------------------------------------------------------------------------------------ numba kernels


@njit(cache=True)
def _bfs(ink, lab):
    """Multi-source BFS over the 8-connected ink: ``lab`` holds 1 (ours) / 2 (foreign) at the seeds, 0 elsewhere; every ink pixel reached takes the
    label of the seed that reaches it first (ours first on a tie)."""
    H, W = ink.shape
    qy = np.empty(H * W, np.int32)
    qx = np.empty(H * W, np.int32)
    n = 0
    for want in (1, 2):
        for y in range(H):
            for x in range(W):
                if lab[y, x] == want:
                    qy[n] = y
                    qx[n] = x
                    n += 1
    i = 0
    while i < n:
        y, x = qy[i], qx[i]
        i += 1
        v = lab[y, x]
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yy, xx = y + dy, x + dx
                if 0 <= yy < H and 0 <= xx < W and ink[yy, xx] and lab[yy, xx] == 0:
                    lab[yy, xx] = v
                    qy[n] = yy
                    qx[n] = xx
                    n += 1


@njit(cache=True)
def _dp(cost, step, lam):
    """Min-cost left-to-right path through ``cost`` (rows, cols), a move of at most ``step`` rows per column at ``lam`` per row -> row per column."""
    R, C = cost.shape
    D = np.empty((R, C), np.float64)
    P = np.zeros((R, C), np.int32)
    for y in range(R):
        D[y, 0] = cost[y, 0]
    for x in range(1, C):
        for y in range(R):
            best = 1e30
            by = y
            lo = max(0, y - step)
            hi = min(R - 1, y + step)
            for yy in range(lo, hi + 1):
                v = D[yy, x - 1] + lam * abs(yy - y)
                if v < best:
                    best = v
                    by = yy
            D[y, x] = best + cost[y, x]
            P[y, x] = by
    path = np.empty(C, np.int32)
    y = 0
    best = 1e30
    for yy in range(R):
        if D[yy, C - 1] < best:
            best = D[yy, C - 1]
            y = yy
    path[C - 1] = y
    for x in range(C - 1, 0, -1):
        y = P[y, x]
        path[x - 1] = y
    return path, best


# ------------------------------------------------------------------------------------------------ staves


def staff_ys(lines, W: int) -> np.ndarray:
    """(5, W) y of the five lines at every column from lines [x0, y0, x1, y1]; nan outside the line's x range (2 px slack); a line may lie
    outside the crop (negative or beyond the height): it is extrapolated."""
    xs = np.arange(W, dtype=np.float32)
    out = np.full((5, W), np.nan, np.float32)
    for k, (x0, y0, x1, y1) in enumerate(lines):
        if x1 - x0 < 1:
            continue
        t = (xs - x0) / (x1 - x0)
        col = y0 + (y1 - y0) * np.clip(t, 0, 1)
        col[(xs < x0 - 2) | (xs > x1 + 2)] = np.nan
        out[k] = col
    return out


def _page_staves(row: dict, shape, n_own: int) -> list[list]:
    """Every pentagrama of the segmenter's page that is not one of the crop's own ones, as five lines [x0, y, x1, y] in crop pixels (the
    ``layout`` of ``lab/train/heads/eval.py``, with the other pentagramas of the crop's línea included)."""
    p = SEGS / row["pdf_id"] / f"p{row['page']:04d}.json"
    if not p.is_file():
        return []
    d = json.loads(p.read_text())
    bx0, by0, bx1, by1 = row["box_pt"]
    H, W = shape
    sx, sy = W / (bx1 - bx0), H / (by1 - by0)

    def conv(q):
        x0, x1 = (q["x"][0] - bx0) * sx, (q["x"][1] - bx0) * sx
        return [[x0, (a - by0) * sy, x1, (b - by0) * sy] for a, b in zip(q["y_left"], q["y_right"])]

    out = []
    for li in d["lineas"]:
        ps = li["pentagramas"]
        if li["index"] == row["linea"]:
            ne = [q for q in ps if q.get("role") != "extra"]
            pick = ne[:n_own] if n_own <= len(ne) else ps[:n_own]
            out += [conv(q) for q in ps if not any(q is r for r in pick)]
        else:
            out += [conv(q) for q in ps]
    return out


def _same_staff(a: np.ndarray, b: np.ndarray, tol: float) -> bool:
    ok = ~np.isnan(a[0]) & ~np.isnan(b[0])
    if not ok.any():
        return False
    xm = np.nonzero(ok)[0][ok.sum() // 2]
    return abs(float(a[0, xm]) - float(b[0, xm])) <= tol


# ------------------------------------------------------------------------------------------------ the band


@dataclass
class Band:
    top: np.ndarray  # (W,) float32, first row of our territory
    bottom: np.ndarray  # (W,) float32, one past the last row of our territory
    has_top: np.ndarray  # (W,) bool
    has_bottom: np.ndarray  # (W,) bool
    label: np.ndarray  # (H, W) uint8: 0 no ink / free, 1 ours, 2 foreign (ink pixels)
    shape: tuple
    cost_top: float = 0.0  # the seam's total cost (pull + cuts)
    cost_bottom: float = 0.0
    n_foreign_px: int = 0
    cuts_top: int = 0  # columns where the seam had to cut our ink (doubtful when more than 2)
    cuts_bottom: int = 0
    _mask: np.ndarray | None = field(default=None, repr=False)

    @property
    def foreign_ink(self) -> np.ndarray:
        return self.label == FOREIGN

    @property
    def doubtful(self) -> bool:
        return self.cuts_top > 2 or self.cuts_bottom > 2

    def overflow(self, box) -> tuple[int, int]:
        """(rows of the box above the top line, rows below the bottom line). Across the box's columns the seam follows our ink, so a box may span
        white where the seam lies lower: only the highest point of the top seam (the lowest of the bottom one) counts, the part of the box
        that no column of its own can hold."""
        H, W = self.shape
        x0, y0, x1, y1 = box
        xa, xb = int(max(0, np.floor(x0))), int(min(W, np.ceil(x1)))
        if xb <= xa:
            xa = int(min(max(x0, 0), W - 1))
            xb = xa + 1
        up = float(self.top[xa:xb].min()) - y0
        down = y1 - float(self.bottom[xa:xb].max())
        return int(np.ceil(max(up, 0))), int(np.ceil(max(down, 0)))

    def foreign_px(self, box) -> int:
        """Pixels of foreign ink inside the box."""
        H, W = self.shape
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        return int((self.label[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] == FOREIGN).sum())

    def inside(self, box, tol: float = 2, max_foreign_px: int = 15) -> bool:
        """The box stays in our band (up to tol px) and holds at most max_foreign_px pixels of foreign ink."""
        up, down = self.overflow(box)
        return up <= tol and down <= tol and self.foreign_px(box) <= max_foreign_px

    def own_mask(self) -> np.ndarray:
        if self._mask is None:
            H, W = self.shape
            ys = np.arange(H, dtype=np.float32)[:, None]
            m = (ys >= self.top[None, :]) & (ys < self.bottom[None, :])
            f = self.label == FOREIGN
            if f.any():
                m &= ~(cv2.dilate(f.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
            self._mask = m
        return self._mask


def _ink_of(img: np.ndarray) -> np.ndarray:
    thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
    return img < thr


def _band_rows(ys: np.ndarray, pad: int, H: int, W: int) -> np.ndarray:
    """Bool (H, W): the rows from the first line to the last (plus pad) of a staff, at the columns it covers."""
    m = np.zeros((H, W), bool)
    xs = np.nonzero(~np.isnan(ys[0]) & ~np.isnan(ys[4]))[0]
    if xs.size == 0:
        return m
    a = np.clip(np.round(ys[0, xs]).astype(int) - pad, 0, H)
    b = np.clip(np.round(ys[4, xs]).astype(int) + pad + 1, 0, H)
    ok = b > a
    for x, y0, y1 in zip(xs[ok], a[ok], b[ok]):
        m[y0:y1, x] = True
    return m


def _gap(y0: float, y1: float, lo: float, hi: float) -> float:
    return max(0.0, lo - y1, y0 - hi)


def compute_band(img: np.ndarray, own, foreign, heads=(), ledgers=()) -> Band:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # nanmin of a column no staff covers
        return _compute_band(img, own, foreign, heads, ledgers)


def _compute_band(img, own, foreign, heads=(), ledgers=()) -> Band:
    """The band of a crop from its grey image and its staves.

    ``own``, ``foreign``: lists of (5, W) line arrays (``staff_ys``); ``heads``: iterable of (x, y, w, h) of our heads (crop pixels);
    ``ledgers``: iterable of (x0, x1, y) of our ledger lines.
    """
    H, W = img.shape
    ink = _ink_of(img)
    top = np.zeros(W, np.float32)
    bottom = np.full(W, H, np.float32)
    has_top = np.zeros(W, bool)
    has_bottom = np.zeros(W, bool)
    label = np.zeros((H, W), np.uint8)
    own = [s for s in own if not np.isnan(s[0]).all()]
    if not own or not foreign:
        return Band(top, bottom, has_top, has_bottom, label, (H, W))
    own_top = np.nanmin(np.stack([s[0] for s in own]), axis=0)  # first line of the upper staff, per column
    own_bot = np.nanmax(np.stack([s[4] for s in own]), axis=0)
    own_top = _fill(own_top)
    own_bot = _fill(own_bot)
    # the foreign staves that matter: not ours, a last line (above) or a first line (below) within NEAR_SP of the crop
    near = NEAR_SP * SP
    fa, fb = [], []
    for f in foreign:
        if any(_same_staff(f, s, 0.6 * SP) for s in own):
            continue
        ok = ~np.isnan(f[0])
        if not ok.any():
            continue
        if np.nanmax(f[4]) < np.nanmin(own_top) and np.nanmax(f[4]) > -near:
            fa.append(f)
        elif np.nanmin(f[0]) > np.nanmax(own_bot) and np.nanmin(f[0]) < H + near:
            fb.append(f)
    if not fa and not fb:
        return Band(top, bottom, has_top, has_bottom, label, (H, W))

    # 1. seeds and the BFS
    lab = np.zeros((H, W), np.uint8)
    for s in own:
        lab[_band_rows(s, 2, H, W) & ink] = OWN
    for x0, x1, y in ledgers:
        ya, yb = int(max(0, round(y) - 3)), int(min(H, round(y) + 4))
        xa, xb = int(max(0, x0 - 1)), int(min(W, x1 + 1))
        if yb > ya and xb > xa:
            lab[ya:yb, xa:xb][ink[ya:yb, xa:xb]] = OWN
    for x, y, w, h in heads:
        xa, xb = int(max(0, x - 0.3 * w)), int(min(W, x + 0.3 * w))
        ya, yb = int(max(0, y - 0.3 * h)), int(min(H, y + 0.3 * h))
        if yb > ya and xb > xa:
            lab[ya:yb, xa:xb][ink[ya:yb, xa:xb]] = OWN
    for f in fa + fb:
        m = _band_rows(f, 2, H, W) & ink
        lab[m & (lab == 0)] = FOREIGN
    _bfs(ink, lab)

    # 2. the free ink
    free = ink & (lab == 0)
    if free.any():
        n, cc, stats, _ = cv2.connectedComponentsWithStats(free.astype(np.uint8), connectivity=8)
        for k in range(1, n):
            x0, y0, w, h, _a = stats[k]
            y1 = y0 + h - 1
            xa, xb = x0, x0 + w
            ot = float(np.nanmin(own_top[xa:xb])) if not np.isnan(own_top[xa:xb]).all() else float(np.nanmin(own_top))
            ob = float(np.nanmax(own_bot[xa:xb])) if not np.isnan(own_bot[xa:xb]).all() else float(np.nanmax(own_bot))
            g_own = _gap(y0, y1, ot, ob)
            g_for = 1e9
            for stf, side in [(f, "a") for f in fa] + [(f, "b") for f in fb]:
                seg0, seg4 = stf[0, xa:xb], stf[4, xa:xb]
                if np.isnan(seg0).all():
                    continue
                lo, hi = float(np.nanmin(seg0)), float(np.nanmax(seg4))
                ya, yb = float(y0), float(y1)
                big = max(w, h) >= 1.7 * SP  # a beam, a stem: not a digit or a dot clipped by the edge
                if side == "a" and y0 == 0 and big:
                    ya = -1e9
                if side == "b" and y1 == H - 1 and big:
                    yb = 1e9
                g_for = min(g_for, _gap(ya, yb, lo, hi))
            lab[cc == k] = OWN if g_own <= g_for else FOREIGN
    label = lab

    # 3. the seams
    foreign_px = int((label == FOREIGN).sum())
    cost_t = cost_b = 0.0
    cuts_t = cuts_b = 0
    if fa:
        y_edge = _fill(np.nanmax(np.stack([f[4] for f in fa]), axis=0), nan_ok=True)
        t, ht, cuts_t, cost_t = _seam(label, own_top, y_edge, H, W)
        top, has_top = t.astype(np.float32), ht
    if fb:
        # mirror the image: rows y -> H-1-y
        lab_f = label[::-1]
        ot = (H - 1) - own_bot
        ye = _fill(np.nanmin(np.stack([f[0] for f in fb]), axis=0), nan_ok=True)
        ye = (H - 1) - ye
        t, hb, cuts_b, cost_b = _seam(lab_f, ot, ye, H, W)
        bottom = ((H - 1) - t + 1).astype(np.float32)  # mirrored first own row t -> own rows up to (H-1-t), exclusive end H-t
        has_bottom = hb
        bottom = np.where(hb, bottom, H).astype(np.float32)
    return Band(top, bottom, has_top, has_bottom, label, (H, W), cost_t, cost_b, foreign_px, cuts_t, cuts_b)


def _fill(a: np.ndarray, nan_ok: bool = False) -> np.ndarray:
    """Replace nan by the nearest finite value of the row (a staff that does not cover a column); all nan stays nan."""
    a = a.astype(np.float32).copy()
    ok = ~np.isnan(a)
    if nan_ok:
        return a
    if ok.all() or not ok.any():
        return a
    idx = np.where(ok, np.arange(a.size), -1)
    np.maximum.accumulate(idx, out=idx)
    first = int(np.argmax(ok))
    idx[idx < 0] = first
    return a[idx]


def _seam(label: np.ndarray, own_edge: np.ndarray, f_edge: np.ndarray, H: int, W: int):
    """The top seam. ``label`` (H, W); ``own_edge`` (W,) y of our first line per column; ``f_edge`` (W,) y of the foreign staff's last line per
    column (nan where there is none). -> (first own row per column, has seam per column, columns where the seam cuts our ink, cost of the path)."""
    top = np.zeros(W, np.float32)
    has = ~np.isnan(f_edge)
    if not has.any():
        return top, has, 0, 0.0
    # one white row above the crop, so that our ink touching the top edge is not cut by a seam on row 0
    label = np.pad(label, ((1, 0), (0, 0)))
    H += 1
    own_edge = own_edge + 1
    f_edge = f_edge + 1
    # corridor rows: from just under the foreign line to our first line (clipped to the crop)
    lo = np.clip(np.where(has, np.nan_to_num(f_edge, nan=0.0) + 3, 0), 0, H - 1)
    hi = np.clip(np.nan_to_num(own_edge, nan=H - 1.0) - 2, 0, H - 1)
    hi = np.maximum(hi, lo + 1)
    r0, r1 = int(lo[has].min()), int(min(H - 1, hi[has].max()))
    R = r1 - r0 + 1
    # our highest ink per column, over a window, sets where the seam wants to be
    own_ink = label == OWN
    rows = np.arange(H, dtype=np.float32)[:, None]
    first_own = np.where(own_ink.any(0), np.argmax(own_ink, 0), H).astype(np.float32)
    first_own = np.minimum(first_own, own_edge)
    win = minimum_filter1d(first_own, size=2 * WINDOW + 1, mode="nearest")
    target = win - MARGIN
    ys = np.arange(r0, r1 + 1, dtype=np.float32)[:, None]
    cost = PULL * np.abs(ys - target[None, :])
    lab_c = label[r0:r1 + 1]
    cost = np.where(lab_c == OWN, BIG, np.where(lab_c == FOREIGN, FOREIGN_COST, cost)).astype(np.float64)
    # outside the corridor of a column: forbidden
    inside = (ys >= lo[None, :]) & (ys <= hi[None, :])
    cost = np.where(inside, cost, 5 * BIG)
    # columns without a foreign staff above: no seam (split into runs)
    seam = np.zeros(W, np.int32)
    total = 0.0
    xs = np.nonzero(has)[0]
    runs = np.split(xs, np.nonzero(np.diff(xs) > 1)[0] + 1)
    for run in runs:
        if run.size == 0:
            continue
        a, b = int(run[0]), int(run[-1]) + 1
        path, c = _dp(np.ascontiguousarray(cost[:, a:b]), STEP, float(LAM))
        seam[a:b] = path + r0
        total += float(c)
    cuts = 0
    own_l = label == OWN
    for x in xs:
        if own_l[seam[x], x]:  # the seam's own cell is on our ink (a move between two columns is not counted: it slides along the ink's edge)
            cuts += 1
    first = np.where(has, seam + 1 - 1, 0).astype(np.float32)  # +1 for the row after the seam, -1 for the padding row
    return first, has, cuts, total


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
    for d in OCR_DIRS:
        p = d / f"{cid}.json"
        if p.is_file():
            return json.loads(p.read_text())
    return None


def _unit_heads(cid: str):
    """Heads that truly belong to the crop (the matcher's ``cabeza`` boxes): (x, y, w, h) in crop pixels."""
    p = GRAN / "match" / "units" / f"{cid}.json"
    if not p.is_file():
        return []
    out = []
    for rec in json.loads(p.read_text()):
        for part in rec.get("parts", []):
            if part.get("label") == "cabeza":
                x0, y0, x1, y1 = part["box"]
                out.append((0.5 * (x0 + x1), 0.5 * (y0 + y1), x1 - x0, y1 - y0))
    return out


@lru_cache(maxsize=96)
def band(cid: str) -> Band:
    """The band of a crop of the dataset (cached)."""
    row = _crop_rows()[cid]
    img = cv2.imread(str(CROPS / row["image"]), cv2.IMREAD_GRAYSCALE)
    o = load_ocr(cid)
    if img is None or o is None or o.get("fail") or "staffs" not in o:
        H, W = (img.shape if img is not None else (row.get("H", 1), row.get("W", 1)))
        return Band(np.zeros(W, np.float32), np.full(W, H, np.float32), np.zeros(W, bool), np.zeros(W, bool), np.zeros((H, W), np.uint8), (H, W))
    H, W = img.shape
    own = [staff_ys(s["lines"], W) for s in o["staffs"]]
    foreign = [staff_ys(f, W) for f in o.get("foreign", [])]
    foreign += [staff_ys(f, W) for f in _page_staves(row, (H, W), len(o["staffs"]))]
    heads = [(h["x"], h["y"], h.get("w", 30), h.get("h", 24)) for h in o.get("heads", [])] + _unit_heads(cid)
    ledgers = [(g["x0"], g["x1"], g["y"]) for g in o.get("ledgers", []) if g.get("found", True)]
    return compute_band(img, own, foreign, heads, ledgers)


def own_mask(cid: str) -> np.ndarray:
    return band(cid).own_mask()


def inside(cid: str, box, tol: float = 2) -> bool:
    return band(cid).inside(box, tol)
