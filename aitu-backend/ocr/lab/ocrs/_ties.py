"""The ``~`` (a ligadura that comes into a head across the bar line before it) found on the crop image (``baseline07_segcut`` option ``ties``).

The page record of the 07 reader keeps no curves, so the tie is looked for on the crop image: for each head of the first column of a
pentagrama in a compás, a thin, flat stroke that ends just left of the head, at its height, and starts at the bar line (or the left end of
the window) after staff lines and bar lines are taken off.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

CROPS_IMAGES = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")
FIRST_COLUMN_SS = 0.6  # units this close (in x) to the first unit of a pentagrama in a compás are in its first column

# detector parameters (staff spaces)
P = dict(
    win=4.0,  # the window left of the head
    right=0.45,  # the window ends this far left of the head centre
    band=2.3,  # half height of the window around the head
    minw=1.5,  # the stroke is at least this wide
    maxh=1.4,  # and at most this high
    reach=1.3,  # its right end is this near the head
    thr=140,
    linelen=2.5,  # a flat run this long (staff spaces) at a staff line is the line
    thick=0.6,  # mean vertical thickness of the stroke (staff spaces)
    cross=1.0,  # a stroke that comes in across a bar line starts at most this far right of it
    grow=0.1,  # the cleaned ink grows by this much (staff spaces) so that a stroke cut by a staff line is one piece
    yend=0.8,  # the stroke ends this near the head height
    margin=1.0,  # the window starts this far left of the compás start (the crop margin)
)


def ink(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L")) < P["thr"]


def clean(img: np.ndarray, staff_rows: list[tuple[float, float]], sp: float, bars: list[float] = ()) -> np.ndarray:
    """Take off the staff lines (thin horizontal runs at the lines of each pentagrama) and bridge the bar lines (the columns of a bar line
    are kept only where ink stands on both sides, so an arc that crosses a bar line stays whole and the bar line is gone)."""
    from scipy import ndimage

    out = img.copy()
    h, w = img.shape
    maxrun = max(3, int(0.3 * sp))
    # staff lines: the long straight horizontal runs (an opening with a flat kernel) at the lines of each pentagrama
    flat = ndimage.binary_opening(img, structure=np.ones((1, max(3, int(P["linelen"] * sp)))))
    band = np.zeros_like(img)
    for top, bottom in staff_rows:
        for k in range(5):
            y = int(round(top + (bottom - top) * k / 4))
            band[max(0, y - int(0.2 * sp)) : max(0, y + int(0.2 * sp) + 1)] = True
    out &= ~ndimage.binary_dilation(flat & band, structure=np.ones((3, 1)))
    # bar lines
    half = max(2, int(0.2 * sp))
    for bx in bars:
        x0, x1 = int(bx) - half, int(bx) + half + 1
        if x0 < 1 or x1 >= w - 1:
            continue
        left = ndimage.binary_dilation(out[:, x0 - 1 : x0], iterations=3, structure=np.ones((3, 1)))[:, 0]
        right = ndimage.binary_dilation(out[:, x1 : x1 + 1], iterations=3, structure=np.ones((3, 1)))[:, 0]
        both = left & right
        out[:, x0:x1] = both[:, None]
    return out


def unit_x(u: dict) -> float:
    xs = sorted(h["x"] for h in u["heads"])
    if u.get("stem") is not None and u.get("up") is True:
        return xs[0]
    if u.get("stem") is not None and u.get("up") is False:
        return xs[-1]
    return xs[len(xs) // 2]


def candidates(record: dict, region: dict, recorded: list) -> list:
    """The heads of the first column of each pentagrama in each compás of the crop: ``recorded`` = [(Head, unit, reader head)] ->
    [(Head, unit, reader head, compás start x)]."""
    starts = [region["lo"]] + list(region["bars"][:-1])
    ends = list(region["bars"]) if region["bars"] else [region["hi"]]
    ends[-1] = region["hi"]
    sp = record["space"]
    out = []
    for a, b in zip(starts, ends):
        by_pent: dict[int, list] = {}
        for rec in recorded:
            u = rec[1]
            if u["grace"] and False:
                continue
            if a < unit_x(u) < b:
                by_pent.setdefault(u["pentagrama"], []).append(rec)
        for recs in by_pent.values():
            x0 = min(unit_x(r[1]) for r in recs)
            for r in recs:
                if unit_x(r[1]) - x0 <= FIRST_COLUMN_SS * sp:
                    out.append((*r, a))
    return out


def stroke_score(img: np.ndarray, hx: float, hy: float, left: float, sp: float, bar: float | None = None) -> float:
    """``img`` is cleaned; head centre (hx, hy) in image px, ``left`` the left limit of the window, ``sp`` px per space.
    Returns the width (in spaces) of the best flat stroke that ends near the head, 0 when none."""
    from scipy import ndimage

    x1 = int(hx - P["right"] * sp)
    x0 = int(max(left, hx - P["win"] * sp))
    y0, y1 = int(hy - P["band"] * sp), int(hy + P["band"] * sp)
    h, w = img.shape
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    if x1 - x0 < 0.5 * sp or y1 <= y0:
        return 0.0
    sub0 = img[y0:y1, x0:x1]
    sub = sub0
    k = max(1, int(round(P['grow'] * sp)))
    sub = ndimage.binary_dilation(sub, structure=np.ones((3, 3)), iterations=k)
    lab, n = ndimage.label(sub, structure=np.ones((3, 3)))
    best = 0.0
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        ys, xs = sl
        cw, ch = (xs.stop - xs.start) / sp, (ys.stop - ys.start) / sp
        if cw < P["minw"] or ch > P["maxh"]:
            continue
        if (x1 - xs.stop) / sp > P["reach"]:
            continue
        if bar is not None and x0 + xs.start - k > bar + P["cross"] * sp:
            continue  # the stroke starts after the bar line: not a ligadura that comes in across it
        inside = (lab[sl] == i) & sub0[sl]
        if inside.sum() / max(1, xs.stop - xs.start) / sp > P["thick"]:
            continue  # too heavy for a stroke: a head, a flat, a stem, a beam
        m = lab[:, max(0, xs.stop - max(2, int(0.4 * sp))) : xs.stop] == i
        yy = np.nonzero(m.any(axis=1))[0]
        yend = y0 + yy.mean()
        if abs(yend - hy) / sp > P["yend"]:
            continue
        best = max(best, cw)
    return best


def annotate_with_ties(record: dict, crop, use_levels: bool, region_fn, images_root: Path, debug: list | None = None):
    """``baseline07_ann.annotate`` with ``tie`` set on the heads where a tie comes in. The heads made by the annotator are recorded with
    the unit and the reader head they come from (read from the caller's frame), then the crop image is searched."""
    from aitu_ocr.annotation import Head
    from lab.ocrs import baseline07_ann

    recorded: list = []

    def make(*a, **k):
        f = sys._getframe(1).f_locals
        head = Head(*a, **k)
        if "u" in f and "h" in f and not k.get("again"):
            recorded.append((head, f["u"], f["h"]))
        return head

    original = baseline07_ann.Head
    baseline07_ann.Head = make
    try:
        ann = baseline07_ann.annotate(record, crop, use_levels)
    finally:
        baseline07_ann.Head = original
    if ann is None or not recorded:
        return ann
    region = region_fn.last
    path = next((q for q in (images_root / crop.image, images_root / "dataset" / crop.image, CROPS_IMAGES / crop.image) if q.is_file()), None)
    if path is None:
        return ann
    f = region["f"]
    sp_img = record["space"] / f
    raw = ink(path)
    bars_img = [x / f - crop.box[0] for x in [region["lo"]] + list(region["bars"])]
    img = clean(raw, [(p["top"] / f - crop.box[1], p["bottom"] / f - crop.box[1]) for p in record["pentagramas"]
                      if p["bottom"] / f - crop.box[1] > 0 and p["top"] / f - crop.box[1] < raw.shape[0]], sp_img, bars_img)
    for head, u, h, start in candidates(record, region, recorded):
        hx, hy = h["x"] / f - crop.box[0], h["y"] / f - crop.box[1]
        bar_x = start / f - crop.box[0]
        first = start <= region["lo"] + 0.5 and (crop.compases and min(crop.compases) == 1)
        s = stroke_score(img, hx, hy, bar_x - P["margin"] * sp_img, sp_img, None if first else bar_x)
        if debug is not None:
            debug.append((crop.id, head, s))
        if s > 0:
            head.tie = True
    return ann
