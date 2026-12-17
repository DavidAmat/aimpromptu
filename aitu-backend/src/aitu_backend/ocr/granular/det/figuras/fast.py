# Copied from aitu-backend/ocr/lab/granular/det/figuras/fast.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Compiled kernels of the figuras ink helpers (09 Phase 2): ``Ink.ledger_response`` without ``scipy.ndimage.map_coordinates`` (its order 1 interpolation inside the image written as a loop, the same float32 bytes).

The interpolation of scipy (order 1, mode nearest) is, for a point inside the image: floor, weights (1 - t, t) in double, the four corners summed in the order (y0 x0), (y0 x1), (y1 x0), (y1 x1) as
``(value * wy) * wx`` in double (found by trying the orders of the sum and of the products against 1.5 million random points: 0 differ), the result cast to float32. A point outside the image is treated differently by scipy (the last bits differ in 1 % of them): the caller then
runs scipy itself (``side`` returns None). ``SHADOW = True`` runs both and raises on any difference.
"""

from __future__ import annotations

import math

import numpy as np
from numba import njit

SHADOW = False


@njit(cache=True)
def _bil(a, y, x):
    H, W = a.shape
    fy = math.floor(y)
    fx = math.floor(x)
    ty = y - fy
    tx = x - fx
    y0 = np.int64(fy)
    x0 = np.int64(fx)
    y1 = min(y0 + 1, H - 1)
    x1 = min(x0 + 1, W - 1)
    wy0 = 1.0 - ty
    wy1 = ty
    wx0 = 1.0 - tx
    wx1 = tx
    t = 0.0
    t += (np.float64(a[y0, x0]) * wy0) * wx0
    t += (np.float64(a[y0, x1]) * wy0) * wx1
    t += (np.float64(a[y1, x0]) * wy1) * wx0
    t += (np.float64(a[y1, x1]) * wy1) * wx1
    return np.float32(t)


@njit(cache=True)
def _mean_row(a, y, xs):
    """``map_coordinates(a, [y repeated, xs], order=1, mode="nearest").mean(1)`` of one row: the float32 sum of the interpolated values from the left (fewer than 8 values), divided by their number"""
    s = np.float32(0.0)
    for q in range(xs.shape[0]):
        s = s + _bil(a, y, xs[q])
    return s / np.float32(xs.shape[0])


@njit(cache=True)
def _side(a, xs, ys, ext):
    H, W = a.shape
    n = ys.shape[0]
    out = np.empty(n, np.float32)
    for i in range(n):
        y = ys[i]
        ym = y - ext
        yp = y + ext
        if ym < 0.0 or yp > H - 1.0 or y < 0.0 or y > H - 1.0 or ym > H - 1.0 or yp < 0.0:
            return out, False
        s0 = _mean_row(a, y, xs)
        s1 = _mean_row(a, ym, xs)
        s2 = _mean_row(a, yp, xs)
        out[i] = s0 - np.float32(0.5) * (s1 + s2)
    for q in range(xs.shape[0]):
        if xs[q] < 0.0 or xs[q] > W - 1.0:
            return out, False
    return out, True


def side(inkf: np.ndarray, xs: np.ndarray, ys: np.ndarray, ext: float):
    """``S(ys) - 0.5 * (S(ys - ext) + S(ys + ext))`` of ``ledger_response`` for one side (float32 (len(ys),)), or None when a point lies outside the image (or the arrays are not what the loop takes)."""
    if inkf.dtype != np.float32 or inkf.ndim != 2 or len(xs) == 0 or len(xs) >= 8 or len(ys) == 0:
        return None
    r, ok = _side(inkf, np.ascontiguousarray(xs.astype(np.float32).astype(np.float64)), np.ascontiguousarray(ys, dtype=np.float64), float(ext))
    return r if ok else None
