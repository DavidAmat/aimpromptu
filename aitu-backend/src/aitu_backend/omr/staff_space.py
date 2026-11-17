"""The staff space of a page from a quick look, before the page is drawn at 20 px per staff space (``pages.staff_space``).

Moved from ``aitu_research.scans.systems`` (plan 02c, phase 1), which imports these functions from here: one copy of each.
"""

from __future__ import annotations

import numpy as np

__all__ = ["N_STRIPS", "binarize", "horizontal_runs", "line_source", "otsu_threshold", "quick_staff_space", "staff_space_estimate"]

N_STRIPS = 16


def otsu_threshold(gray: np.ndarray) -> int:
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = total - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (m0[-1] / total * w0 - m0) ** 2 / (w0 * w1)
    between[~np.isfinite(between)] = 0
    return int(np.argmax(between))


def binarize(gray: np.ndarray) -> np.ndarray:
    """True = ink."""
    return gray <= otsu_threshold(gray)


def line_source(ink: np.ndarray, gap: int = 4) -> np.ndarray:
    """Ink prepared for staff line detection: each row is merged with its neighbours (a thin
    line on a scan wavers between two pixel rows) and horizontal breaks up to `gap` px are
    filled (printing and JPEG breaks in light lines)."""
    v = ink.copy()
    v[1:] |= ink[:-1]
    v[:-1] |= ink[1:]
    h, w = v.shape
    # fill a white run of length <= gap that has ink on both sides
    c = np.zeros((h, w + 1), dtype=np.int32)
    np.cumsum(v, axis=1, out=c[:, 1:])
    out = v.copy()
    for g in range(1, gap + 1):
        # ink at x-1 and at x+g, white between: fill x..x+g-1 when the window x-1..x+g has 2 ink pixels at its ends
        left = v[:, : w - g - 1]
        right = v[:, g + 1 :]
        both = left & right
        for k in range(1, g + 1):
            out[:, k : w - g - 1 + k] |= both
    return out


def horizontal_runs(ink: np.ndarray, length: int) -> np.ndarray:
    """Morphological opening with a 1 x `length` line: keep runs of ink >= length."""
    h, w = ink.shape
    if length <= 1 or length > w:
        return ink.copy()
    c = np.zeros((h, w + 1), dtype=np.int32)
    np.cumsum(ink, axis=1, out=c[:, 1:])
    full = (c[:, length:] - c[:, :-length]) == length  # window [j, j+length) is all ink
    # pixel x is kept if a full window starts in [x - length + 1, x]
    f = np.zeros((h, full.shape[1] + 1), dtype=np.int32)
    np.cumsum(full, axis=1, out=f[:, 1:])
    idx = np.arange(w)
    lo = np.clip(idx - length + 1, 0, full.shape[1])
    hi = np.clip(idx + 1, 0, full.shape[1])
    return (f[:, hi] - f[:, lo]) > 0


def _peaks(profile: np.ndarray, threshold: float) -> list[tuple[float, int]]:
    """Runs of rows above threshold -> (weighted centre, thickness)."""
    above = np.concatenate([[False], profile >= threshold, [False]])
    edges = np.flatnonzero(np.diff(above.astype(np.int8)))
    out = []
    for y0, y1 in zip(edges[::2], edges[1::2]):
        wts = profile[y0:y1].astype(np.float64)
        # a staff line touching a beam gives one thick run; the line is the plateau where
        # the strip is (almost) fully covered, the beam covers less
        top = wts >= 0.9 * wts.max()
        rows = np.arange(y0, y1)[top]
        out.append((float((rows * wts[top]).sum() / wts[top].sum()), int(top.sum())))
    return out


def staff_space_estimate(strip_peaks: list[list[tuple[float, int]]]) -> float:
    """Most common gap between neighbouring line rows (staff space), 0 if none."""
    diffs = np.concatenate([np.diff([p[0] for p in pk]) for pk in strip_peaks if len(pk) > 1] or [[]])
    diffs = np.round(diffs[(diffs >= 5) & (diffs <= 80)]).astype(int)
    if len(diffs) < 8:
        return 0.0
    hist = np.bincount(diffs)
    smooth = hist + np.r_[0, hist[:-1]] + np.r_[hist[1:], 0]
    mode = int(np.argmax(smooth))
    sel = diffs[np.abs(diffs - mode) <= 1]
    return float(sel.mean())


def quick_staff_space(gray: np.ndarray) -> float:
    """Staff space estimate without the full analysis (0 when no staff lines)."""
    ink = binarize(gray)
    h, w = ink.shape
    lines_img = horizontal_runs(line_source(ink), max(15, w // 40))
    strip_w = w // N_STRIPS
    return staff_space_estimate(
        [_peaks(lines_img[:, k * strip_w : (k + 1) * strip_w].sum(axis=1), 0.5 * strip_w) for k in range(N_STRIPS)]
    )
