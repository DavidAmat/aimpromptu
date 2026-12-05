"""Small against normal heads by the head widths of the línea (``baseline07_segcut`` option ``size``).

The page is drawn again at the reader's scale (the record's ``pt_px``), the width of each head is measured on the image, the normal width
of each system (the línea) is the median of its larger population of heads, and each unit is set small (ratio <= ``SMALL_AT``) or normal
(ratio >= ``NORMAL_AT``); between the two the reader's choice stays. The tag of a unit turned small is chosen by ``assign_tags``.
"""

from __future__ import annotations

import sys

import numpy as np
from scipy import ndimage as ndi

SMALL_AT = 0.75
NORMAL_AT = 0.85
COL_MIN_SS = 0.35  # a column belongs to a head when its ink run (gaps of a hollow head closed) is this tall
GAP_SS = 0.3  # vertical gaps this small are closed, then the enclosed holes are filled (the hollow of a half or whole note)
HALF_H_SS = 0.85  # (hollow heads: half and whole notes) the window looks this far above and below the head's centre
HALF_H_FILLED_SS = 0.6
HALF_W_SS = 1.6
HOLE_AREA_SS = 0.55  # a hollow head's hole: at most this area (staff spaces squared) ...
HOLE_H_SS = 1.0  # ... this tall and this wide
HOLE_W_SS = 0.8
NEIGHBOUR_DX_SS = 1.6  # a head with another head of the pentagrama this close (and within NEIGHBOUR_DY_SS) is not measured (a second, a chord)
NEIGHBOUR_DY_SS = 1.3
HOLLOW_ONLY_CONFIRMS = True
MAX_RATIO = 1.3
MIN_SS = 0.4  # a narrower run is no head
MIN_HEADS = 4  # fewer measured heads in a system: no normal width, nothing changes
WHOLE_RATIO = 1.35  # a whole note is judged against this times the normal width of the other heads when its system has too few of them
MAX_RUN = 8  # a run of more small columns than this is ``sm``

_page: dict = {}
_vert = np.array([[0, 1, 0], [0, 1, 0], [0, 1, 0]])


def page_ink(pdf: str, page: int, record: dict) -> np.ndarray:
    """The page as a boolean ink image at the record's scale (kept: one page at a time)."""
    key = (pdf, page)
    if _page.get("key") != key:
        from aitu_backend.omr import pages

        from lab.ocrs import baseline07

        doc = pages.open_pdf(baseline07.find_pdf(pdf))
        z = record["pt_px"] / pages._native_zoom(doc[page - 1])
        g = pages.render(doc, page - 1, z)
        thr = min(160.0, float(np.percentile(g, 50)) - 40)
        _page.clear()
        _page["key"], _page["ink"] = key, g < thr
    return _page["ink"]


def head_width(ink: np.ndarray, x: float, y: float, sp: float, hollow: bool = False) -> float | None:
    """The width in pixels of the head centred at (x, y): the run of columns around x whose ink run is as tall as a head."""
    hx, hy = int(round(x)), int(round(y))
    rh, rw = int((HALF_H_SS if hollow else HALF_H_FILLED_SS) * sp), int(HALF_W_SS * sp)
    y0, y1, x0, x1 = max(hy - rh, 0), min(hy + rh + 1, ink.shape[0]), max(hx - rw, 0), min(hx + rw + 1, ink.shape[1])
    sub = ink[y0:y1, x0:x1]
    if sub.size == 0:
        return None
    gap = max(int(GAP_SS * sp), 1)
    closed = ndi.binary_closing(np.pad(sub, ((gap, gap), (0, 0))), structure=np.ones((gap + 1, 1)))[gap:-gap]
    if hollow:  # a ring broken by the print is closed first
        closed = ndi.binary_closing(closed, structure=np.ones((3, 3)))
    if hollow:  # fill the holes the size of a head's hollow (not the loops a stem, a staff line and a head make)
        holes, nh = ndi.label(ndi.binary_fill_holes(closed) & ~closed)
        filled = 0
        for k, sl in enumerate(ndi.find_objects(holes), 1):
            if sl is None:
                continue
            area = int((holes[sl] == k).sum())
            if area <= HOLE_AREA_SS * sp * sp and sl[0].stop - sl[0].start <= HOLE_H_SS * sp and sl[1].stop - sl[1].start <= HOLE_W_SS * sp:
                closed[sl] |= holes[sl] == k
                filled += 1
        if not filled:  # no hollow found: the ring is open, the width means nothing
            return None
    lab, n = ndi.label(closed, structure=_vert)
    if not n:
        return None
    sizes = np.concatenate([[0], ndi.sum(closed, lab, index=np.arange(1, n + 1))])
    run = sizes[lab].max(axis=0)
    ok = run >= COL_MIN_SS * sp
    c = min(max(hx - x0, 0), len(ok) - 1)
    if not ok[c]:
        near = [j for j in range(len(ok)) if ok[j] and abs(j - c) <= 0.4 * sp]
        if not near:
            return None
        c = min(near, key=lambda j: abs(j - c))
    a = b = c
    while a > 0 and ok[a - 1]:
        a -= 1
    while b < len(ok) - 1 and ok[b + 1]:
        b += 1
    w = float(b - a + 1)
    return w if w >= MIN_SS * sp else None


def measure_system(record: dict, ink: np.ndarray, system: int) -> dict[int, float]:
    """id(unit) -> the width of its heads in staff spaces, for the measurable units of ``system`` (a unit with every head near another head
    is left out)."""
    sp = record["space"]
    units = [u for u in record["units"] if u["system"] == system]
    pts = [(u["pentagrama"], h["x"], h["y"]) for u in units for h in u["heads"]]
    out: dict[int, float] = {}
    for u in units:
        ws = []
        for h in u["heads"]:
            if any(p == u["pentagrama"] and (x, y) != (h["x"], h["y"]) and 0.5 * sp <= abs(x - h["x"]) < NEIGHBOUR_DX_SS * sp and abs(y - h["y"]) < NEIGHBOUR_DY_SS * sp for p, x, y in pts):
                continue
            w = head_width(ink, h["x"], h["y"], sp, u["figure"] is not None and u["figure"] <= 2)
            if w is not None:
                ws.append(w / sp)
        if ws:
            out[id(u)] = float(np.median(ws))
    return out


def normal_width(widths: list[float]) -> float | None:
    """The median of the larger population of ``widths``: the 2-means on the log widths when the two centres differ by more than the small
    threshold, else all of them."""
    if len(widths) < MIN_HEADS:
        return None
    w = np.sort(np.log(np.array(widths)))
    lo, hi = w[0], w[-1]
    for _ in range(20):
        mid = (lo + hi) / 2
        a, b = w[w <= mid], w[w > mid]
        if not len(a) or not len(b):
            break
        lo, hi = a.mean(), b.mean()
    if np.exp(hi - lo) > 1 / 0.85 and len(a) and len(b):
        pick = a if len(a) > len(b) else b
        return float(np.exp(np.median(pick)))
    return float(np.exp(np.median(w)))


_meas: dict = {}


def _system_measures(record: dict, pdf: str, page: int, system: int):
    key = (pdf, page, system, id(record))
    if key not in _meas:
        ink = page_ink(pdf, page, record)
        meas = measure_system(record, ink, system)
        small_pent = {i for i, p in enumerate(record["pentagramas"]) if p["small"]}
        units = {id(u): u for u in record["units"] if u["system"] == system}
        pool = [w for i, w in meas.items() if units[i]["pentagrama"] not in small_pent and units[i]["figure"] != 1]
        pool_whole = [w for i, w in meas.items() if units[i]["pentagrama"] not in small_pent and units[i]["figure"] == 1]
        _meas[key] = (meas, units, pool, pool_whole)
    return _meas[key]


def decide(record: dict, pdf: str, page: int, system: int) -> dict[int, tuple[str | None, float | None]]:
    """id(unit) -> ("small" | "normal" | None, ratio) for the units of ``system`` (None: no measure or a ratio between the thresholds)."""
    meas, units, pool, pool_whole = _system_measures(record, pdf, page, system)
    nw = normal_width(pool)
    nwhole = normal_width(pool_whole) if len(pool_whole) >= MIN_HEADS else None
    res: dict[int, tuple[str | None, float | None]] = {}
    for i, u in units.items():
        w = meas.get(i)
        ref = nwhole if u["figure"] == 1 and nwhole else None if nw is None else nw * (WHOLE_RATIO if u["figure"] == 1 else 1.0)
        if w is None or ref is None:
            res[i] = (None, None)
            continue
        r = w / ref
        if r > MAX_RATIO:  # wider than a head: merged with a neighbour, no measure
            res[i] = (None, r)
            continue
        st = "small" if r <= SMALL_AT else "normal" if r >= NORMAL_AT else None
        if st == "small" and HOLLOW_ONLY_CONFIRMS and u["figure"] is not None and u["figure"] <= 2 and not (u["small"] or u["grace"]):
            st = None  # the width of a hollow head is too uncertain to turn a normal one small (it can only confirm or turn normal)
        res[i] = (st, r)
    return res


def apply(ann, small_staves: set[str], state: dict[int, tuple[str | None, float | None]]) -> None:
    """Set the size of the units of ``ann`` (each must carry ``_src``, its reader's unit): normal removes the tag, small keeps the reader's
    tag or takes the one ``assign_tags`` chooses; units of a small pentagrama take none."""
    from aitu_ocr.annotation import Column

    cols = [c for c in ann.lines if isinstance(c, Column)]
    need: list[tuple[int, object]] = []
    for ci, col in enumerate(cols):
        for staff, units in col.parts.items():
            for un in units:
                if staff in small_staves:
                    un.size = None
                    continue
                src = getattr(un, "_src", None)
                st = state.get(id(src), (None, None))[0] if src is not None else None
                if st == "normal":
                    un.size = None
                elif st == "small" and un.size is None:
                    need.append((ci, un))
    # runs of consecutive columns that hold a small unit
    small_col = [any(un.size is not None for us in c.parts.values() for un in us) or any(ci == k for k, _ in need) for ci, c in enumerate(cols)]
    run_len: dict[int, int] = {}
    ci = 0
    while ci < len(cols):
        if small_col[ci]:
            cj = ci
            while cj < len(cols) and small_col[cj]:
                cj += 1
            for k in range(ci, cj):
                run_len[k] = cj - ci
            ci = cj
        else:
            ci += 1
    for ci, un in need:
        col = cols[ci]
        mixed = any(u2.size is None and u2 is not un and not any(u2 is n for _, n in need) for us in col.parts.values() for u2 in us)
        un.size = "sm" if run_len.get(ci, 1) > MAX_RUN or mixed else "gr"
