"""The strict audit of the granular dataset (Phase 3B.1, gate G2): measures every fault of the boxes of palos, líneas gruesas, grupos and signs (A1-A7).

It reads a ``samples.jsonl`` and the crop images, and trusts nothing of the code that made the boxes: the ink is measured here, on the RAW
grey image (staff lines kept). Only ``lab/granular/systems.py`` (the band of the crop's own system) is shared.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 .venv/bin/python -m lab.granular.audit [--samples PATH] [--name NAME] [--jobs 5]
    ... --draw CHECK N       a contact sheet of N random faults of CHECK (tile 2x, boxes drawn, the fault box in yellow, the sample id); for A1..A7 each
                             sign box in a window of 80 x 128 px drawn 4x (its box red); CHECK ``Aok``: N random sign boxes with no A fault at all; --seed S

Output: one line per check (faulty boxes / boxes checked / samples with a fault, then the same by categoría; ``u`` = unique boxes of the crop,
a box that shows in several tiles counted once), ``/mnt/ssd2/aimpromptu/ocr/granular/audit/<name>.jsonl`` (one row per fault: check, id, label,
box in tile pixels, n, extra) and the contact sheets ``<name>-<check>.png`` in the same folder. All boxes of a sample are checked, main or not.

Checks (a box is x0, y0, x1, y1 with x1, y1 exclusive):

  P1   palo with white rows: rows of the box with no ink at all. Ink = grey below a LENIENT level: paper level minus 12 % of the span from
       paper to the darkest ink (about 225 on a white scan), so a faint grey stem is not called white while a bleed-through (under 8 %) is.
       One white row, anywhere in the box, is a fault (the user's rule; orchestrator, 2026-12-09).
  P1b  palo with no 8-connected ink path from its top row to its bottom row inside the box (a slur or a beam bridging a white gap).
  P2   palo ink just outside its box: on the rows where the palo is thin (a run of at most 10 px), the run sticks out of the box by more than
       1 px on the left or right on more than 30 % of those rows (at least 5 thin rows; 20 % in the first draft, too many false alarms).
  P2b  the box is wider than the median thin run + 4 px.     P2c  the box centre is off the median centre of the thin run by more than 2 px.
  P3   palo touching no cabeza box of its sample (within 2 px); a not-main palo within 24 px of the tile's border is not judged (its head is outside the tile).
  P4   palo cut short (a tip on the tile's border is not judged): beyond its tip, thin ink goes on straight for 10 rows or more (0.4 staff spaces).
  P4b  palo ends on nothing: of its last 7 rows (0.3 spaces) fewer than 3 are stem-like and either 4 or more are white, or the ink around the
       tip is no thicker than a slur (no vertical run of 9 px or more in its columns: not a beam, a head or a flag).
  S1   palo / S2 linea-gruesa / S3 cabeza and grupo box outside the band of the crop's own system (``systems.py``, tolerance 2 px).
  G1   linea-gruesa box holding a thick beam-like piece of ink that touches none of the palos of that grupo.
  G2   a thick beam-like piece that touches the grupo's palos near their tips and goes out of the red box by more than 3 px.
  G3   a palo of the grupo whose tip is more than 3 px from the red box.
  G4   number of palos of the grupo different from its members (fields).
  G5   two red boxes for one grupo, or a grupo sample with no red box.
  G6   a red box with white space in the middle (the user's hard rule, 2026-12-09): a band of more than 14 rows with no thick ink inside the box,
       or two beams more than 18 px apart in one column: the sample's own beam shapes (``polys``), each of them at least 85 % ink; with no
       ``polys``, two thick runs on 15 % of the columns. ``n`` = rows of the gap (over 100: percent of white of a shape that is not on ink).
  H1   head with no palo (no palo box within 2 px), by reason: redonda (figure 1), hollow (a white inside: a redonda or a blanca), shares (a palo
       within 14 px on the same rows: a chord's), far (place < -4 or > 12, a head on ledger lines); only ``none`` is a fault.

P* and H1 run on figuras-sueltas, grupos and notas-de-adorno; G* on grupos and the grupos of notas-de-adorno (their main boxes).

The boxes of the signs (Phase 3B.1, 3B): A1..A7 run on EVERY ``alteracion`` box (main or not; alteraciones, notas-de-adorno) and on every
``signo-armadura``. They share the sign's own ink: the LENIENT ink (see P1) with the staff lines taken out (a horizontal run of 31 px or more, one row
wider each side; a stroke that crosses a line keeps its pixels: a vertical run of 11 px or more), then the heads (the OCR json's heads and the
cabeza boxes of the sample, as ellipses), stems and palo boxes taken out. The sign is the largest piece of that ink inside the box, with the pieces of
40 % of it (the second flat of a bb, an arm of an x); the staff lines join the pieces they cut. Every constant is ``A_*`` at the top of the signs
section. The OCR json (heads, stems, staffs) is /mnt/ssd2/aimpromptu/ocr/granular/ocr/<crop>.json or .../runs/ocrview/crops/<crop>.json. Also written:
``<name>-signs.jsonl`` (one record per sign box with its faults, kind and source) and, after the check lines, the boxes with at least one fault by kind
(#, b, bb, n, x; arm#, armb, armn, arm? for the signo-armadura) and by source (alt-main, alt-secondary, adorno, armadura).

  A1   the sign is cut: along one side of the box, at 3 or more positions, ink (not a head, stem or palo, nor in another sign's box) that begins on the
       box's edge row/column goes on for 4 px or more outside it (a tip that sticks out 1-2 px is not seen by the eye). ``n`` = positions of the worst side.
  A2   white margin: between a side and the sign's own ink (the box's sign pieces, speckle under 12 px and heads, stems, palos taken out) there are more than
       2 px of white; ``n`` = the widest margin. A top (bottom) margin is not judged when a staff line stands in it (the line takes the end of the stroke).
  A3   what is not the sign counts as the sign, by reason: ``share`` (more than 20 % of the box's ink is a head, a palo or a stem), ``head`` (more than 30 %
       of a head's core, the ellipse of half its size, is inside the box), ``overlap`` (another sign's box over the smaller box: more than 30 %; a chord's
       signs interlock up to about 20 %), ``pieces`` (other pieces of ink of 40 px or more, not joined to the sign, holding 10 % of the box's ink: a slur, a
       flag, the next sign). ``n`` = the largest value.
  A4   width or height more than 15 % (at least 2 px) from the median of the same sign (kind #, b, bb, n, x; arm#, armb, armn), size class (normal /
       pequena / adorno) and PDF (the first two parts of the crop id), with at least 4 boxes. The medians come from the whole file and only from the boxes
       that pass A1, A2, A3 and A7 (a first pass of ``run``), so the wrong boxes of today do not set the size. ``n`` = the largest relative distance.
  A5   the sign's anchor (the middle of the box for #, n, x: the middle of the opening or the crossing; 0.31 of the height above the bottom for b, bb: the
       middle of the bowl) more than 0.3 staff spaces (7.2 px) from its head's height: from the box's pentagrama and place and the OCR json's staff lines
       (place 0 = the bottom line, half a space a place), else from the cabeza box of the sample with the same name. signo-armadura: the n-th sign of its key
       (# F C G D A E B, b B E A D G C F; bass 2 places lower, an octave up or down allowed) with half a space more of slack (the box's n is not reliable);
       none for the cancelling becuadros. ``n`` = the distance in spaces.
  A6   a becuadro (n; armn) without its strokes, in the sign's own ink: ``upper`` (none of the left 40 % reaches the box's top 3 rows), ``lower`` (none of
       the right 40 % reaches the bottom 3 rows), ``extra-top`` (over 20 % ink in the right 40 % of the top 15 % rows: not a stroke, a neighbour), ``extra-bottom``
       (the same, left 40 % of the bottom 15 %). A stroke is not judged at an end where a staff line stands.
  A7   the size of a search window: a width or height that is exactly the same odd size in many boxes of the label (at least 30 boxes, 3 times the median
       of the 3 sizes on each side, in 5 PDFs: today 44 wide, 73 tall = the 1.8 x 3.0 spaces window), unless the box is tight on it (ink within 3 px of
       both ends, nothing crossing them): a becuadro is 73 px tall in some PDFs.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

cv2.setNumThreads(1)

OCR_ROOT = Path(__file__).resolve().parents[2]
LIVE = OCR_ROOT / "dataset" / "granular" / "samples.jsonl"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/granular/audit")
CROPS = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset")

SP = 24
THIN = 10  # px: the widest run that still counts as a palo (0.4 spaces)
LENIENT_K = 0.12
TIP_BEYOND = 10  # rows (0.4 spaces)
TIP_LAST = 7  # rows (0.3 spaces)
TOUCH = 2
P2_FRAC = 0.3  # the spec says 20 %; at 20 % a quarter of the faults were a box exactly on the stem (anti-aliasing, a leaning stem)
G_TOL = 3
THICK_W, THICK_H = 9, 8  # the opening that keeps a beam (and a head) and drops a stem, a staff line and most slurs
SIGN_CHECKS = ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]
CHECKS = ["P1", "P1b", "P2", "P2b", "P2c", "P3", "P4", "P4b", "S1", "S2", "S3", "G1", "G2", "G3", "G4", "G5", "G6", "H1"] + SIGN_CHECKS
META_DIRS = (Path("/mnt/ssd2/aimpromptu/ocr/granular/ocr"), Path("/mnt/ssd2/aimpromptu/ocr/runs/ocrview/crops"))
PALO_CATS = ("figuras-sueltas", "grupos", "notas-de-adorno")


def is_grupo(s: dict) -> bool:
    return s["categoria"] == "grupos" or (s["categoria"] == "notas-de-adorno" and s.get("subgrupo") == "grupos")


# ------------------------------------------------------------------------------------------------ the image


class Ctx:
    """A crop's raw grey image with its lenient ink, its strict ink and, when known, the band of its own system."""

    def __init__(self, img: np.ndarray, band=None):
        self.img = img
        self.H, self.W = img.shape
        bg = float(np.percentile(img, 80))
        dark = float(np.percentile(img, 1))
        self.lenient_thr = bg - LENIENT_K * max(bg - dark, 1.0)
        self.L = img < self.lenient_thr
        thr = int(np.clip(cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0], 128, 180))
        self.S = img < thr
        self.band = band
        self._runs = {}

    def runs(self, kind: str = "L"):
        """(start, end) of the horizontal run of ink at every pixel (start = x where the run begins, end = last x); valid on ink pixels.
        kind "L": lenient ink, "S": strict ink (the edge of a stem without its anti-aliasing)."""
        if kind not in self._runs:
            m = self.L if kind == "L" else self.S
            H, W = m.shape
            idx = np.broadcast_to(np.arange(W, dtype=np.int32), (H, W))
            white = ~m
            start = np.maximum.accumulate(np.where(white, idx, -1), axis=1) + 1
            end = np.minimum.accumulate(np.where(white, idx, W)[:, ::-1], axis=1)[:, ::-1] - 1
            self._runs[kind] = (start.astype(np.int16), end.astype(np.int16))
        return self._runs[kind]


def _ibox(b, W, H):
    x0, y0, x1, y1 = (int(round(v)) for v in b)
    return max(0, x0), max(0, y0), min(W, x1), min(H, y1)


def _gap(a, b) -> float:
    """Distance (px, 0 when they touch or overlap) between two boxes (Chebyshev: the larger of the x and y gaps)."""
    dx = max(0, a[0] - b[2], b[0] - a[2])
    dy = max(0, a[1] - b[3], b[1] - a[3])
    return max(dx, dy)


# ------------------------------------------------------------------------------------------------ palo measures


def palo_rows(ctx: Ctx, box, kind: str = "L") -> dict | None:
    """Per row of the box: has ink in the box columns, the run that holds it (start, end)."""
    x0, y0, x1, y1 = _ibox(box, ctx.W, ctx.H)
    if x1 <= x0 or y1 <= y0:
        return None
    start, end = ctx.runs(kind)
    ink = (ctx.L if kind == "L" else ctx.S)[y0:y1, x0:x1]
    has = ink.any(1)
    st = np.where(ink, start[y0:y1, x0:x1], 10 ** 6).min(1)
    en = np.where(ink, end[y0:y1, x0:x1], -1).max(1)
    width = en - st + 1
    thin = has & (width <= THIN)
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "has": has, "start": st, "end": en, "width": width, "thin": thin, "ink": ink}


def stem_rows_at(ctx: Ctx, xc: float, ys, half: int = 3):
    """For rows ys (array): is there a thin run (<= THIN) overlapping the columns xc-half..xc+half and centred within 3 px of xc."""
    start, end = ctx.runs()
    xa, xb = int(max(0, np.floor(xc - half))), int(min(ctx.W, np.ceil(xc + half) + 1))
    out = np.zeros(len(ys), bool)
    for i, y in enumerate(ys):
        if not (0 <= y < ctx.H):
            continue
        row = ctx.L[y, xa:xb]
        if not row.any():
            continue
        s = int(start[y, xa:xb][row].min())
        e = int(end[y, xa:xb][row].max())
        out[i] = (e - s + 1) <= THIN and abs(0.5 * (s + e + 1) - xc) <= 3
    return out


def tip_side(box, heads) -> str | None:
    """'top' when the palo's tip (the end away from its heads) is the top, 'bottom' when it is the bottom; None without a head. The heads are
    those touching the box (a chord has several; the nearest one when none touches): their mean height against the middle of the box."""
    if not heads:
        return None
    x0, y0, x1, y1 = box
    touch = [h for h in heads if _gap(box, h) <= TOUCH + 1]
    if not touch:
        touch = [min(heads, key=lambda h: _gap(box, h))]
    hc = float(np.mean([0.5 * (h[1] + h[3]) for h in touch]))
    return "bottom" if hc < 0.5 * (y0 + y1) else "top"


def check_palo(ctx: Ctx, box, heads, bounds=None) -> dict:
    """The P1..P4b measures of one palo box (crop pixels). ``bounds``: the tile in crop pixels; a tip on the tile's edge is not judged (the palo goes
    on outside the tile, it is another element's). -> {check: number}"""
    out = {}
    r = palo_rows(ctx, box)
    if r is None:
        return {"P1": 1}
    n_white = int((~r["has"]).sum())
    if n_white >= 1:  # the user's rule: no white row at all
        out["P1"] = n_white
    sub = ctx.L[r["y0"]:r["y1"], r["x0"]:r["x1"]].astype(np.uint8)
    n, lab = cv2.connectedComponents(sub, connectivity=8)
    top, bot = set(np.unique(lab[0])) - {0}, set(np.unique(lab[-1])) - {0}
    if not (top & bot):
        out["P1b"] = 1
    rs = palo_rows(ctx, box, "S")  # the thin runs are measured on the strict ink: the lenient one widens every edge by its anti-aliasing
    thin = rs["thin"]
    nt = int(thin.sum())
    if nt >= 5:
        sl = rs["x0"] - rs["start"][thin]
        sr = (rs["end"][thin] + 1) - rs["x1"]
        frac = float(((sl > 1) | (sr > 1)).mean())
        if frac > P2_FRAC:
            out["P2"] = round(frac, 2)
        med_w = float(np.median(rs["width"][thin]))
        bw = rs["x1"] - rs["x0"]
        if bw > med_w + 4:
            out["P2b"] = round(bw - med_w, 1)
        med_c = float(np.median(0.5 * (rs["start"][thin] + rs["end"][thin] + 1)))
        off = abs(0.5 * (rs["x0"] + rs["x1"]) - med_c)
        if off > 2:
            out["P2c"] = round(off, 1)
    thin = r["thin"]
    nt = int(thin.sum())
    side = tip_side((r["x0"], r["y0"], r["x1"], r["y1"]), heads)
    if side is not None and bounds is not None and ((side == "top" and r["y0"] <= bounds[1] + 3) or (side == "bottom" and r["y1"] >= bounds[3] - 3)):
        side = None
    if side is not None and nt >= 5:
        xc = float(np.median(0.5 * (r["start"][thin] + r["end"][thin] + 1)))
        if side == "top":
            beyond = np.arange(r["y0"] - 1, r["y0"] - 1 - 2 * SP, -1)
            last = np.arange(r["y0"], min(r["y0"] + TIP_LAST, r["y1"]))
        else:
            beyond = np.arange(r["y1"], r["y1"] + 2 * SP)
            last = np.arange(r["y1"] - 1, max(r["y1"] - 1 - TIP_LAST, r["y0"] - 1), -1)
        ok = stem_rows_at(ctx, xc, beyond)
        run = 0
        for v in ok:
            if not v:
                break
            run += 1
        if run >= TIP_BEYOND:
            out["P4"] = int(run)
        stem_like = stem_rows_at(ctx, xc, last)
        if stem_like.sum() < 3:
            xa, xb = int(max(0, xc - 3)), int(min(ctx.W, xc + 4))
            n_white_last = int((~ctx.L[last[0]:last[-1] + 1, xa:xb].any(1)).sum()) if last[0] <= last[-1] else int((~ctx.L[last[-1]:last[0] + 1, xa:xb].any(1)).sum())
            # the longest vertical run of strict ink around the tip: a beam or a head is 9 px or more, a slur at most about 7
            ya, yb = int(min(last)) - 8, int(max(last)) + 9
            col = ctx.S[max(0, ya):max(0, yb), xa:xb]
            run = 0
            if col.size:
                for c in range(col.shape[1]):
                    v = np.concatenate([[0], col[:, c].astype(np.int8), [0]])
                    d = np.diff(v)
                    st, en = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
                    if len(st):
                        run = max(run, int((en - st).max()))
            if n_white_last >= 4:
                out["P4b"] = n_white_last
            elif run < 9:
                out["P4b"] = int(TIP_LAST - stem_like.sum())
    return out


# ------------------------------------------------------------------------------------------------ grupo measures


def thick_pieces(ctx: Ctx, win, blank) -> list:
    """Beam-like pieces of thick ink in a window (x0, y0, x1, y1): [(mask in window, bbox x0, y0, x1, y1 in crop px, area)].
    ``blank`` boxes (heads of the sample) are taken out first."""
    x0, y0, x1, y1 = _ibox(win, ctx.W, ctx.H)
    m = ctx.S[y0:y1, x0:x1].copy()
    for b in blank:
        bx0, by0, bx1, by1 = int(b[0]) - x0 - 1, int(b[1]) - y0 - 1, int(b[2]) - x0 + 1, int(b[3]) - y0 + 1
        m[max(0, by0):max(0, by1), max(0, bx0):max(0, bx1)] = False
    o = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((THICK_H, THICK_W), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(o, connectivity=8)
    out = []
    for k in range(1, n):
        cx, cy, cw, ch, area = stats[k]
        if area < 60:
            continue
        pts = np.column_stack(np.nonzero(lab == k))[:, ::-1].astype(np.float32)
        (_, _), (rw, rh), _a = cv2.minAreaRect(pts)
        longest, shortest = max(rw, rh), max(min(rw, rh), 1)
        # a beam is long and thin; a stub (a semicorchea's short second bar) is a short, full rectangle; a head (an ellipse) is neither
        fill = area / (longest * shortest)
        # a beam is straight: it fills its rectangle (a slur, a hairpin, a rest do not)
        beam_like = longest >= 16 and fill >= 0.78 and (longest / shortest >= 1.8 or (fill >= 0.85 and shortest <= 20))
        if not beam_like:
            continue
        out.append((lab == k, (cx + x0, cy + y0, cx + x0 + cw, cy + y0 + ch), int(area), (x0, y0), float(longest)))
    return out


def _dilate_box(b, r):
    return (b[0] - r, b[1] - r, b[2] + r, b[3] + r)


def check_grupo(ctx: Ctx, s: dict, boxes: list) -> list:
    """G1..G5 of one grupo sample. ``boxes``: [(label, main, (x0, y0, x1, y1) crop px)]. -> [(check, box, n, extra)]"""
    out = []
    lgs = [b for b in boxes if b[0] == "linea-gruesa" and b[1]]
    palos = [b for b in boxes if b[0] == "palo" and b[1]]
    heads_all = [b[2] for b in boxes if b[0] == "cabeza"]
    heads_main = [b[2] for b in boxes if b[0] == "cabeza" and b[1]]
    members = s.get("fields", {}).get("members")
    if len(lgs) != 1:
        out.append(("G5", None, len(lgs), "no red box" if not lgs else "two red boxes"))
    if members is not None and len(palos) != members:
        out.append(("G4", None, len(palos), f"{len(palos)} palos for {members} members"))
    if not lgs:
        return out
    for lg in lgs:
        red = lg[2]
        polys = [[(q[0] + s["tile_box"][0], q[1] + s["tile_box"][1]) for q in pl["points"]]
                 for b in s["boxes"] if b["label"] == "linea-gruesa" and b.get("main") for pl in b.get("polys", [])]
        gap = red_gap(ctx, red, heads_all, polys)
        if gap:
            out.append(("G6", red, gap, "white space in the middle of the red box"))
        tips_bad = []
        for p in palos:
            side = tip_side(p[2], heads_main) or tip_side(p[2], heads_all)
            if side is None:
                continue
            tx, ty = 0.5 * (p[2][0] + p[2][2]), (p[2][1] if side == "top" else p[2][3])
            d = max(0, red[0] - tx, tx - red[2], red[1] - ty, ty - red[3])
            if d > G_TOL:
                out.append(("G3", p[2], round(float(d), 1), "palo tip off the red box"))
                tips_bad.append(p)
        win = _dilate_box(red, 60)
        palo_zones = [_dilate_box(p[2], 4) for p in palos]
        # the connected ink of the window without its staff lines (the vertical runs shorter than 7 px are lines, slurs): a piece belongs to the
        # grupo when its ink is connected to the ink of one of the grupo's palos (a beam level that a gap splits in the opening still is)
        wx0, wy0, wx1, wy1 = _ibox(win, ctx.W, ctx.H)
        solid = cv2.morphologyEx(ctx.S[wy0:wy1, wx0:wx1].astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 1), np.uint8))
        _n, comp = cv2.connectedComponents(solid, connectivity=8)
        zone_labels = set()
        for z in palo_zones:
            za, zb, zc, zd = max(wx0, int(z[0])) - wx0, max(wy0, int(z[1])) - wy0, int(z[2]) - wx0, int(z[3]) - wy0
            if zc > za and zd > zb:
                zone_labels |= set(np.unique(comp[max(zb, 0):max(zd, 0), max(za, 0):max(zc, 0)])) - {0}
        for mask, bb, area, (wx, wy), length in thick_pieces(ctx, win, heads_all):
            ys, xs = np.nonzero(mask)
            gx, gy = xs + wx, ys + wy
            inside = ((gx >= red[0]) & (gx < red[2]) & (gy >= red[1]) & (gy < red[3])).sum()
            if inside < 30 and _gap(bb, red) > 16:  # neither in the red box nor next to it (a level just under it)
                continue
            # touches a palo (dilated palo box meets the piece)
            touch = False
            near_tip = False
            for p, z in zip(palos, palo_zones):
                hit = ((gx >= z[0]) & (gx < z[2]) & (gy >= z[1]) & (gy < z[3]))
                if hit.any():
                    touch = True
                    side = tip_side(p[2], heads_main) or tip_side(p[2], heads_all)
                    if side is None:
                        near_tip = True
                    else:
                        ty = p[2][1] if side == "top" else p[2][3]
                        if (np.abs(gy[hit] - ty) <= 1.5 * SP).any():
                            near_tip = True
            piece_labels = set(np.unique(comp[(gy - wy0).clip(0, comp.shape[0] - 1), (gx - wx0).clip(0, comp.shape[1] - 1)])) - {0}
            if not touch and piece_labels & zone_labels:
                touch = True
            if not touch and inside >= 100 and area >= 200 and length >= 40 and area / length >= 9.5:  # a staff line (a heavy scan's too) or a slur is thinner
                out.append(("G1", bb, int(area), "thick piece inside the red box touching no palo"))
            elif near_tip and (bb[0] < red[0] - G_TOL or bb[1] < red[1] - G_TOL or bb[2] > red[2] + G_TOL or bb[3] > red[3] + G_TOL):
                out.append(("G2", bb, int(max(red[0] - bb[0], red[1] - bb[1], bb[2] - red[2], bb[3] - red[3])), "thick piece leaves the red box"))
    return out


# ------------------------------------------------------------------------------------------------ heads


def poly_gap(ctx: Ctx, polys) -> int:
    """G6 on the beam shapes (``polys``, crop pixels): the widest white between two shapes in one column when it is over 18 px, or 100 + the
    percent of white of a shape that is under 85 % ink (a shape that does not lie on a beam). 0 = fine."""
    x0 = int(min(q[0] for p in polys for q in p)) - 1
    y0 = int(min(q[1] for p in polys for q in p)) - 1
    w = int(max(q[0] for p in polys for q in p)) - x0 + 3
    h = int(max(q[1] for p in polys for q in p)) - y0 + 3
    allm = np.zeros((h, w), np.uint8)
    for p in polys:
        m = np.zeros((h, w), np.uint8)
        cv2.fillPoly(m, [np.round(np.array(p) - [x0, y0]).astype(np.int32)], 1)
        ys, xs = np.nonzero(m)
        gy, gx = ys + y0, xs + x0
        ok = (gy >= 0) & (gy < ctx.H) & (gx >= 0) & (gx < ctx.W)
        ink = ctx.L[gy[ok], gx[ok]]
        if ink.size and ink.mean() < 0.85:
            return 100 + int(100 * (1 - ink.mean()))
        allm |= m
    gaps = []
    for c in range(w):
        r = np.flatnonzero(allm[:, c])
        gaps.append(int(np.diff(r).max()) - 1 if r.size > 1 else 0)
    g = np.array(gaps)
    return int(g.max()) if (g > 18).sum() > 3 else 0


def red_gap(ctx: Ctx, red, heads, polys=None) -> int:
    """G6: the rows of white in the middle of a red box (0 = fine). Thick ink = an opening of 7 x 5 px, the heads blanked."""
    x0, y0, x1, y1 = _ibox(red, ctx.W, ctx.H)
    if x1 - x0 < 8 or y1 - y0 < 5:
        return 0
    px0, py0 = max(0, x0 - 4), max(0, y0 - 4)
    sub = ctx.S[py0:y1 + 4, px0:x1 + 4].astype(np.uint8)
    thick = np.zeros_like(sub)
    for slope in (0.0, 0.35, 0.8, 1.4, -0.35, -0.8, -1.4):  # a steep beam too: a slanted kernel, 7 px wide and 5 px thick
        off = [int(round(slope * (c - 3))) for c in range(7)]
        k = np.zeros((5 + max(off) - min(off), 7), np.uint8)
        for c, o in enumerate(off):
            k[o - min(off):o - min(off) + 5, c] = 1
        thick |= cv2.morphologyEx(sub, cv2.MORPH_OPEN, k)
    for h in heads:
        a, b, c, d = _ibox(h, ctx.W, ctx.H)
        thick[max(0, b - py0):max(0, d - py0), max(0, a - px0):max(0, c - px0)] = 0
    thick = thick[y0 - py0:y0 - py0 + (y1 - y0), x0 - px0:x0 - px0 + (x1 - x0)] > 0
    rows = np.flatnonzero(thick.any(axis=1))
    if rows.size == 0:
        return int(y1 - y0)
    worst = int(max(np.diff(np.r_[-1, rows, thick.shape[0]]).max() - 1, 0))
    if worst > 14:
        return worst
    if polys:
        return poly_gap(ctx, polys)
    gaps = []
    for c in range(thick.shape[1]):
        r = np.flatnonzero(thick[:, c])
        gaps.append(int(np.diff(r).max()) - 1 if r.size > 1 else 0)
    g = np.array(gaps)
    return int(np.percentile(g, 95)) if (g > 18).mean() > 0.15 else 0


def check_heads(ctx: Ctx, s: dict, boxes: list) -> list:
    """H1: heads with no palo. -> [(reason, box, extra)] for every head with no palo box within TOUCH px."""
    palos = [b[2] for b in boxes if b[0] == "palo"]
    out = []
    for lab, main, box, extra in boxes:
        if lab != "cabeza":
            continue
        if any(_gap(box, p) <= TOUCH for p in palos):
            continue
        place = extra.get("place")
        if main and s.get("fields", {}).get("figure") == 1:
            out.append(("redonda", box))
            continue
        if place is not None and (place < -4 or place > 12):
            out.append(("far", box))
            continue
        x0, y0, x1, y1 = _ibox(box, ctx.W, ctx.H)
        if any(p[1] - 2 < y1 and p[3] + 2 > y0 and (p[0] - x1 <= 14) and (x0 - p[2] <= 14) for p in palos):
            out.append(("shares", box))
            continue
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        core = ctx.S[int(cy - 3):int(cy + 4), int(cx - 5):int(cx + 6)]
        if core.size and core.mean() < 0.3:
            out.append(("hollow", box))
            continue
        out.append(("none", box))
    return out


# ------------------------------------------------------------------------------------------------ the boxes of the signs (A1..A7)

A_LINE_K = 31  # px: a horizontal run of ink this long is a staff line, a ledger line or a beam, never part of a sign (a sign is 24 px wide at most)
A_VERT_K = 11  # px: a vertical run this long that crosses a staff line is a stroke of the sign (or a stem), kept when the line is taken out
A_MIN_AREA = 12  # px: a piece of ink smaller than this is speckle, not the sign
A_MARGIN = 2  # px of white that may stand between a side of the box and the sign's own ink (the user's rule: 1 or 2 px)
A_CUT_DEPTH = 4  # A1: ink that goes on for this many px outside the box edge is a cut (a tip that sticks out by 1-2 px is not seen by the eye)
A_CUT_PX = 3  # A1: positions along a side where it does so
A_HEAD_PAD = 3  # A1: a head's ink within this many px of its ellipse is the head's, not a cut of the sign (a sign that touches its head)
A_SHARE = 0.20  # A3: share of the ink in the box that belongs to a head, a palo or a stem
A_CORE = 0.5  # A3: the core of a head is the ellipse of this fraction of its size ...
A_CORE_IN = 0.30  # ... and a box that holds more than this fraction of the core holds the head
A_OVERLAP = 0.30  # A3: overlap with another sign's box, over the smaller box (a chord's signs interlock a little: up to about 0.2)
A_MAIN_FRAC = 0.4  # the sign is the largest piece of ink of the box and the pieces at least this fraction of its area (the second flat of a bb, an arm of an x) ...
A_FOREIGN_MIN = 40  # ... and A3: any other piece of this many px or more (not connected to the sign, not a head or a stem: a slur, a flag, another sign) is a neighbour's ...
A_FOREIGN_SHARE = 0.10  # ... when the pieces hold this share of the ink of the box (a few specks of the next sign at an edge are not)
A_SIZE = 0.15  # A4: relative distance of the width / height from the median of the same sign, size and PDF
A_SIZE_FLOOR = 2.0  # px: ... but never less than this (a 15 % of 14 px is under the scan's noise)
A_SIZE_MIN_N = 4  # signs of the same kind, size and PDF needed to have a median
A_ANCHOR = 0.3 * SP  # A5: px between the sign's anchor and the height of its head
A_KEY_SLACK = SP / 2  # A5, signo-armadura: the n-th sign of its key may stand one place (half a space) off (the box's ``n`` order is not reliable)
A_FLAT_ANCHOR = 0.31  # A5: the bowl of a flat is this fraction of the box height above its bottom (measured on 80 boxes that pass A1, A2, A3 and A7: median 0.31, 10-90 % 0.26-0.37)
A_SPIKE_MIN = 30  # A7: boxes of one label with exactly this width (height) ...
A_SPIKE_RATIO = 3.0  # ... and this many times the median of the counts of the 3 sizes on each side: a size that repeats is a search window ...
A_SPIKE_PDFS = 5  # ... when it shows in this many PDFs (a glyph's own size repeats inside one PDF only). A box of that size that is tight on it (a becuadro
#                   is 73 px tall in some PDFs) is not a fault: the ink stands within A_MARGIN + 1 of both ends and nothing crosses them
A_STROKE_COLS = 0.4  # A6: the stroke of a becuadro is looked for in this fraction of the width (the left one at the top, the right one at the bottom)
A_STROKE_ROWS = 3  # A6: the stroke must reach one of the top (bottom) rows of the box, up to this many rows from the edge ...
A_STROKE_MIN = 2  # ... with at least this many ink pixels in those columns
A_EXTRA_ROWS = 0.15  # A6: the other half, in this fraction of the height at the same end, must have less ink than ...
A_EXTRA_FRAC = 0.20  # ... this fraction of its pixels
KEY_PLACES = {"#": [8, 5, 9, 6, 3, 7, 4], "b": [4, 7, 3, 6, 2, 5, 1]}  # place of the n-th sign of a key signature on a treble staff (bass: 2 lower)


def sign_kind(s: dict, b: dict) -> str | None:
    """'#', 'b', 'bb', 'n', 'x' of an alteracion box; 'arm#', 'armb', 'armn' (a becuadro of an armadura), 'arm?' for a signo-armadura box."""
    if b["label"] == "signo-armadura":
        if b.get("natural"):
            return "armn"
        return {"sostenidos": "arm#", "bemoles": "armb"}.get(s.get("subgrupo"), "arm?")
    return b.get("sign")


def sign_source(s: dict, b: dict) -> str:
    if b["label"] == "signo-armadura":
        return "armadura"
    if s["categoria"] == "notas-de-adorno":
        return "adorno"
    return "alt-main" if b.get("main") else "alt-secondary"


def sign_size(s: dict) -> str:
    return "pequena" if "pequena" in s.get("rasgos", []) else "adorno" if s["categoria"] == "notas-de-adorno" else "normal"


def pdf_of(cid: str) -> str:
    return "__".join(cid.split("__")[:2])


def is_sign(b: dict) -> bool:
    return b["label"] in ("alteracion", "signo-armadura")


def build_ref(samples) -> dict:
    """The reference of the whole file for A4 and A7: {"med": {(pdf, kind, size): (median w, median h, n)}, "spike": {label: {"w": set, "h": set}}}.
    Medians are robust (the median itself); the spike sizes are the widths / heights that repeat far more than their neighbours (a search window)."""
    groups = defaultdict(list)
    hist = defaultdict(lambda: {"w": Counter(), "h": Counter()})
    pdfs = defaultdict(set)
    for s in samples:
        for b in s["boxes"]:
            if not is_sign(b):
                continue
            w, h = b["x1"] - b["x0"], b["y1"] - b["y0"]
            kind, pdf = sign_kind(s, b), pdf_of(s["crop"])
            groups[(pdf, kind, sign_size(s))].append((w, h))
            for dim, v in (("w", w), ("h", h)):
                hist[b["label"]][dim][v] += 1
                pdfs[(b["label"], dim, v)].add(pdf)
    med = {k: (float(np.median([x[0] for x in v])), float(np.median([x[1] for x in v])), len(v)) for k, v in groups.items()}
    spike = {}
    for lab, d in hist.items():
        spike[lab] = {}
        for dim, cnt in d.items():
            sp = set()
            for v, n in cnt.items():
                near = [cnt.get(v + o, 0) for o in (-3, -2, -1, 1, 2, 3)]
                if n >= A_SPIKE_MIN and n >= A_SPIKE_RATIO * max(float(np.median(near)), 1.0) and len(pdfs[(lab, dim, v)]) >= A_SPIKE_PDFS:
                    sp.add(v)
            spike[lab][dim] = sp
    return {"med": med, "spike": spike}


def refine_ref(ref: dict, sign_rows) -> dict:
    """The medians of A4 from the boxes that pass A1, A2, A3 and A7 (the "SB" records of a first pass): the wrong boxes of today's set (a third of them
    are search windows) must not set the size a right box is judged by. A kind of sign of a PDF with fewer than A_SIZE_MIN_N such boxes has no median."""
    groups = defaultdict(list)
    for r in sign_rows:
        e = r["extra"]
        if not set(e["faults"]) & {"A1", "A2", "A3", "A7"}:
            groups[(e["pdf"], e["kind"], e["size"])].append((e["w"], e["h"]))
    med = {k: (float(np.median([x[0] for x in v])), float(np.median([x[1] for x in v])), len(v)) for k, v in groups.items() if len(v) >= A_SIZE_MIN_N}
    return {"med": med, "spike": ref["spike"]}


def line_bands(ctx: Ctx):
    """(band, kept): ``band`` = lenient ink of the horizontal runs of A_LINE_K px or more, one row wider on each side (the staff lines, ledger lines,
    bar of a beam); ``kept`` = the pixels of the band that lie on a vertical run of A_VERT_K px or more (a stroke of the sign crossing the line)."""
    if getattr(ctx, "_bands", None) is None:
        m = ctx.L.astype(np.uint8)
        hl = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, A_LINE_K), np.uint8))
        band = cv2.dilate(hl, np.ones((3, 1), np.uint8)) > 0
        vert = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((A_VERT_K, 1), np.uint8))
        kept = cv2.dilate(vert, np.ones((1, 3), np.uint8)) > 0
        ctx._bands = (band, band & kept)
    return ctx._bands


def sign_ink(ctx: Ctx) -> np.ndarray:
    """The lenient ink of the crop without its staff lines (a stroke that crosses a line keeps its pixels there)."""
    if getattr(ctx, "_sink", None) is None:
        band, kept = line_bands(ctx)
        ctx._sink = ctx.L & ~(band & ~kept)
    return ctx._sink


def _win(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int, fill=False) -> np.ndarray:
    """arr[y0:y1, x0:x1] with ``fill`` outside the array (so a box on the crop's border has a ring)."""
    H, W = arr.shape
    out = np.full((y1 - y0, x1 - x0), fill, arr.dtype)
    a0, b0, a1, b1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if a1 > a0 and b1 > b0:
        out[b0 - y0:b1 - y0, a0 - x0:a1 - x0] = arr[b0:b1, a0:a1]
    return out


def _paint(m: np.ndarray, win, x0, y0, x1, y1, v=1):
    wx, wy = win[0], win[1]
    a, b = max(int(np.floor(x0)) - wx, 0), max(int(np.floor(y0)) - wy, 0)
    c, d = max(int(np.ceil(x1)) - wx, 0), max(int(np.ceil(y1)) - wy, 0)
    if c > a and d > b:
        m[b:d, a:c] = v


def foreign_mask(win, heads, stems, rects, ellipses=(), pad=1) -> np.ndarray:
    """What is not the sign in a window win = (x0, y0, x1, y1): the heads (OCR heads (cx, cy, w, h) and the cabeza boxes, as ellipses), the stems
    (x, y0, y1; 3 px each side) and the palo boxes. Crop pixels."""
    x0, y0, x1, y1 = win
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    for cx, cy, w, h in list(heads) + list(ellipses):
        cv2.ellipse(m, (int(round(cx - x0)), int(round(cy - y0))), (int(round(w / 2 + pad)), int(round(h / 2 + pad))), 0, 0, 360, 1, -1)
    for x, ya, yb in stems:
        _paint(m, win, x - 3, ya, x + 4, yb + 1)
    for r in rects:
        _paint(m, win, r[0] - 1, r[1], r[2] + 1, r[3])
    return m > 0


def sign_geometry(ctx: Ctx, box, fg: dict, others=()):
    """The arrays the A checks share, box = (x0, y0, x1, y1) in crop pixels, all on the window ``win`` (the box and a ring of R px around it): ``raw`` (the
    ink without the staff lines), ``f`` / ``f_cut`` (what is a head, a stem or a palo, tight and wide), ``own`` (raw without f), ``main`` (the ink of the
    box that is the sign: its largest piece and the pieces of 40 % of it) and ``foreign`` (the other pieces of 40 px or more)."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    R = A_CUT_DEPTH + 1
    win = (x0 - R, y0 - R, x1 + R, y1 + R)
    raw = _win(sign_ink(ctx), *win)
    f = foreign_mask(win, fg.get("heads", ()), fg.get("stems", ()), fg.get("rects", ()), fg.get("ellipses", ()))
    f_cut = foreign_mask(win, fg.get("heads", ()), fg.get("stems", ()), fg.get("rects", ()), fg.get("ellipses", ()), pad=A_HEAD_PAD)
    own = raw & ~f
    inside = np.zeros_like(own)
    inside[R:R + (y1 - y0), R:R + (x1 - x0)] = True
    band, _kept = line_bands(ctx)
    g = {"win": win, "R": R, "raw": raw, "f": f, "f_cut": f_cut, "own": own, "inside": inside, "box": (x0, y0, x1, y1), "band": _win(band, *win)}
    # the pieces of the box's own ink; a staff line that crosses the box took a slice out of the sign, so the pieces on its two sides are joined through it
    inb = own & inside
    joined = inb | (g["band"] & inside & ~f)
    n_lab, lab = cv2.connectedComponents(joined.astype(np.uint8), connectivity=8)
    areas = {k: int((inb & (lab == k)).sum()) for k in range(1, n_lab)}
    big = max(areas.values(), default=0)
    main = [k for k, a in areas.items() if a >= A_MAIN_FRAC * big and a >= A_MIN_AREA]
    g["main"] = inb & np.isin(lab, main)
    g["foreign"] = [(a, k) for k, a in areas.items() if k not in main and a >= A_FOREIGN_MIN]
    g["foreign_share"] = sum(a for a, _k in g["foreign"]) / max(sum(areas.values()), 1)
    return g


def sign_margins(g, ctx: Ctx):
    """A2: the white margins (left, top, right, bottom, px) between the box and the sign's own ink (None when there is no ink). A top (bottom)
    margin is not judged when a staff line stands in it (the line takes the end of the sign's stroke with it) -> (margins, empty)."""
    x0, y0, x1, y1 = g["box"]
    R = g["R"]
    keep = g["main"][R:R + (y1 - y0), R:R + (x1 - x0)]
    if not keep.any():
        return None
    ys, xs = np.nonzero(keep)
    m = [int(xs.min()), int(ys.min()), int(x1 - x0 - 1 - xs.max()), int(y1 - y0 - 1 - ys.max())]
    band, _kept = line_bands(ctx)
    bw = _win(band, x0, y0, x1, y1)
    line_rows = np.flatnonzero(bw.mean(1) >= 0.4)
    if m[1] > A_MARGIN and np.any(line_rows <= m[1] + 1):
        m[1] = 0
    if m[3] > A_MARGIN and np.any(line_rows >= (y1 - y0) - 1 - m[3] - 1):
        m[3] = 0
    return m


def sign_cut(g, others) -> dict:
    """A1: per side, the positions along it where the sign's ink crosses the box edge and goes on for 2 px outside (not heads, stems, palos, nor the
    box of another sign). -> {side: count}"""
    x0, y0, x1, y1 = g["box"]
    R = g["R"]
    ink = g["raw"] & ~g["f_cut"]
    for o in others:  # the ink in another sign's box is that sign's
        om = np.zeros(ink.shape, bool)
        _paint(om, g["win"], o[0], o[1], o[2], o[3], True)
        ink = ink & ~om | (ink & g["inside"] & om)
    h, w = y1 - y0, x1 - x0

    D = A_CUT_DEPTH

    def run(edge, outside):
        """positions along the edge where the edge pixel and the D pixels outside it (outside: list of D arrays, nearest first) are all ink"""
        m = edge.copy()
        for o in outside:
            m &= o
        return int(m.sum())

    left = run(ink[R:R + h, R], [ink[R:R + h, R - k] for k in range(1, D + 1)])
    right = run(ink[R:R + h, R + w - 1], [ink[R:R + h, R + w - 1 + k] for k in range(1, D + 1)])
    top = run(ink[R, R:R + w], [ink[R - k, R:R + w] for k in range(1, D + 1)])
    bottom = run(ink[R + h - 1, R:R + w], [ink[R + h - 1 + k, R:R + w] for k in range(1, D + 1)])
    return {"left": left, "top": top, "right": right, "bottom": bottom}


def sign_neighbours(ctx: Ctx, g, fg: dict, others):
    """A3: -> list of (reason, number): "share" (the share of the box's ink that is head / palo / stem), "head" (the fraction of a head's core inside),
    "overlap" (another sign's box over the smaller box), "pieces" (the share of the box's ink in pieces that are not the sign)."""
    x0, y0, x1, y1 = g["box"]
    R = g["R"]
    out = []
    h, w = y1 - y0, x1 - x0
    inb = g["inside"]
    raw_in = g["raw"] & inb
    tot = int(raw_in.sum())
    if tot:
        share = float((raw_in & g["f"]).sum()) / tot
        if share > A_SHARE:
            out.append(("share", round(share, 2)))
    cores = []
    for cx, cy, hw, hh in list(fg.get("heads", ())) + list(fg.get("ellipses", ())):
        c = np.zeros(g["f"].shape, np.uint8)
        cv2.ellipse(c, (int(round(cx - g["win"][0])), int(round(cy - g["win"][1]))), (max(int(round(hw / 2 * A_CORE)), 1), max(int(round(hh / 2 * A_CORE)), 1)), 0, 0, 360, 1, -1)
        a = int(c.sum())
        if a:
            cores.append(float((c.astype(bool) & inb).sum()) / a)
    if cores and max(cores) > A_CORE_IN:
        out.append(("head", round(max(cores), 2)))
    ov = 0.0
    for o in others:
        ix = min(x1, o[2]) - max(x0, o[0])
        iy = min(y1, o[3]) - max(y0, o[1])
        if ix > 0 and iy > 0:
            ov = max(ov, ix * iy / max(min(w * h, (o[2] - o[0]) * (o[3] - o[1])), 1))
    if ov > A_OVERLAP:
        out.append(("overlap", round(ov, 2)))
    if g["foreign"] and g["foreign_share"] >= A_FOREIGN_SHARE:
        out.append(("pieces", round(g["foreign_share"], 2)))
    return out


def sign_strokes(ctx: Ctx, g):
    """A6 (a becuadro): -> list of faults among "upper" (no stroke reaching the box's top at the left), "lower" (none reaching its bottom at the right),
    "extra-top" (ink in the right of the top end), "extra-bottom" (ink in the left of the bottom end)."""
    x0, y0, x1, y1 = g["box"]
    R = g["R"]
    h, w = y1 - y0, x1 - x0
    own = g["own"][R:R + h, R:R + w]
    band, _k = line_bands(ctx)
    bw = _win(band, x0, y0, x1, y1)
    line_rows = set(np.flatnonzero(bw.mean(1) >= 0.4).tolist())
    cols = max(int(round(w * A_STROKE_COLS)), 2)
    out = []
    top_rows = range(0, min(A_STROKE_ROWS, h))
    bot_rows = range(max(h - A_STROKE_ROWS, 0), h)
    if not (line_rows & set(range(0, A_STROKE_ROWS + 2))) and own[list(top_rows)][:, :cols].sum() < A_STROKE_MIN:
        out.append("upper")
    if not (line_rows & set(range(h - A_STROKE_ROWS - 2, h))) and own[list(bot_rows)][:, w - cols:].sum() < A_STROKE_MIN:
        out.append("lower")
    n = max(int(round(h * A_EXTRA_ROWS)), 2)
    if own[:n, w - cols:].mean() > A_EXTRA_FRAC:
        out.append("extra-top")
    if own[h - n:, :cols].mean() > A_EXTRA_FRAC:
        out.append("extra-bottom")
    return out


def anchor_y(kind: str, box) -> float:
    """The height (crop px) of the sign's anchor: the middle of the opening of a # and of a n, the crossing of an x (the middle of the box of a tight
    box), the middle of the bowl of a b and of a bb (A_FLAT_ANCHOR of the height above the box's bottom)."""
    y0, y1 = box[1], box[3]
    if kind in ("b", "bb", "armb"):
        return y1 - A_FLAT_ANCHOR * (y1 - y0)
    return 0.5 * (y0 + y1)


def _line_y(line, x):
    x0, y0, x1, y1 = line
    return y0 + (y1 - y0) * (x - x0) / max(x1 - x0, 1e-6)


def head_y(b: dict, s: dict, meta: dict | None, boxes_crop: list) -> float | None:
    """The height of the sign's own head (crop px): from its staff and place when the box has them (the staff lines of the OCR json: the bottom line
    is place 0, a place is half a staff space), else from the cabeza box of the sample with the same name (the nearest on the right of the sign)."""
    cx = 0.5 * (b["x0"] + b["x1"])
    if meta and b.get("pentagrama") is not None and b.get("place") is not None:
        for st in meta.get("staffs", []):
            if st["name"] == b["pentagrama"] and len(st["lines"]) == 5:
                yb, yt = _line_y(st["lines"][-1], cx), _line_y(st["lines"][0], cx)
                return yb - b["place"] * (yb - yt) / 8.0
    if b.get("name"):
        hs = [h for h in boxes_crop if h["label"] == "cabeza" and h.get("name") == b["name"]]
        if hs:
            hs.sort(key=lambda h: (h["x0"] < b["x1"] - 4, abs(h["x0"] - b["x1"])))
            return 0.5 * (hs[0]["y0"] + hs[0]["y1"])
    return None


def key_head_y(b: dict, s: dict, meta: dict | None, kind: str) -> list | None:
    """For a signo-armadura box: the heights where its sign may stand (the n-th sign of its key on its staff, or an octave up or down)."""
    if not meta or kind not in ("arm#", "armb") or not b.get("n") or not 1 <= b["n"] <= 7:
        return None
    for st in meta.get("staffs", []):
        if st["name"] == b.get("pentagrama") and len(st["lines"]) == 5:
            cx = 0.5 * (b["x0"] + b["x1"])
            yb, yt = _line_y(st["lines"][-1], cx), _line_y(st["lines"][0], cx)
            if st.get("clef") not in ("treble", "bass"):
                return None
            pl = KEY_PLACES[kind[3]][b["n"] - 1] - (2 if st.get("clef") == "bass" else 0)
            return [yb - (pl + o) * (yb - yt) / 8.0 for o in (0, 7, -7)]
    return None


def check_sign(ctx: Ctx, s: dict, b: dict, boxes_crop: list, meta: dict | None, ref: dict | None) -> dict:
    """The A1..A7 measures of one sign box of sample s (b = its box dict in tile px; boxes_crop = all boxes of the sample in crop px, dicts).
    -> {check: (number, detail)}"""
    ox, oy = s["tile_box"][0], s["tile_box"][1]
    box = (b["x0"] + ox, b["y0"] + oy, b["x1"] + ox, b["y1"] + oy)
    kind = sign_kind(s, b)
    others = [(o["x0"], o["y0"], o["x1"], o["y1"]) for o in boxes_crop if is_sign(o) and (o["x0"], o["y0"], o["x1"], o["y1"]) != box]
    fg = {"heads": [(h["x"], h["y"], 0.9 * h["w"], h["h"]) for h in (meta or {}).get("heads", []) if box[0] - 40 < h["x"] < box[2] + 40 and box[1] - 40 < h["y"] < box[3] + 40],
          "stems": [(st["x"], st["y0"], st["y1"]) for st in (meta or {}).get("stems", []) if box[0] - 10 < st["x"] < box[2] + 10 and st["y1"] > box[1] and st["y0"] < box[3]],
          "ellipses": [(0.5 * (o["x0"] + o["x1"]), 0.5 * (o["y0"] + o["y1"]), o["x1"] - o["x0"], o["y1"] - o["y0"]) for o in boxes_crop if o["label"] == "cabeza"],
          "rects": [(o["x0"], o["y0"], o["x1"], o["y1"]) for o in boxes_crop if o["label"] == "palo"]}
    out = {}
    g = sign_geometry(ctx, box, fg, others)
    # A1
    cut = sign_cut(g, others)
    side, n = max(cut.items(), key=lambda kv: kv[1])
    if n >= A_CUT_PX:
        out["A1"] = (n, f"{side} {n}px" + "".join(f", {k} {v}" for k, v in cut.items() if k != side and v >= A_CUT_PX))
    # A2
    m = sign_margins(g, ctx)
    if m is None:
        out["A2"] = (99, "no ink of the sign in the box")
    elif max(m) > A_MARGIN:
        out["A2"] = (max(m), "white margins l%d t%d r%d b%d" % tuple(m))
    # A3
    nb = sign_neighbours(ctx, g, fg, others)
    if nb:
        out["A3"] = (max(v for _r, v in nb), ", ".join(f"{r} {v}" for r, v in nb))
    # A4
    w, h = box[2] - box[0], box[3] - box[1]
    md = (ref or {}).get("med", {}).get((pdf_of(s["crop"]), kind, sign_size(s)))
    if md and md[2] >= A_SIZE_MIN_N:
        bad = []
        if abs(w - md[0]) > max(A_SIZE * md[0], A_SIZE_FLOOR):
            bad.append(f"w {w} vs {md[0]:g}")
        if abs(h - md[1]) > max(A_SIZE * md[1], A_SIZE_FLOOR):
            bad.append(f"h {h} vs {md[1]:g}")
        if bad:
            out["A4"] = (round(max(abs(w - md[0]) / md[0], abs(h - md[1]) / md[1]), 2), ", ".join(bad) + f" (n {md[2]})")
    # A5
    ay = anchor_y(kind, box)
    cand = key_head_y(b, s, meta, kind) if b["label"] == "signo-armadura" else None
    if cand is None:
        hy = head_y(b, s, meta, [dict(o) for o in boxes_crop]) if b["label"] == "alteracion" else None
        cand = None if hy is None else [hy]
    if cand:
        d = min(abs(ay - c) for c in cand)
        if d > A_ANCHOR + (A_KEY_SLACK if b["label"] == "signo-armadura" else 0):
            out["A5"] = (round(d / SP, 2), f"anchor {d:.1f} px ({d / SP:.2f} sp) from the head")
    # A6
    if kind in ("n", "armn"):
        st = sign_strokes(ctx, g)
        if st:
            out["A6"] = (len(st), ", ".join(st))
    # A7: a width or height that is a search window's, unless the box is tight on that dimension anyway (ink within A_MARGIN of both ends, none crossing)
    sp = (ref or {}).get("spike", {}).get(b["label"], {})
    bad = []
    if w in sp.get("w", ()) and not (m is not None and max(m[0], m[2]) <= A_MARGIN + 1 and max(cut["left"], cut["right"]) < A_CUT_PX):
        bad.append(f"width {w}")
    if h in sp.get("h", ()) and not (m is not None and max(m[1], m[3]) <= A_MARGIN + 1 and max(cut["top"], cut["bottom"]) < A_CUT_PX):
        bad.append(f"height {h}")
    if bad:
        out["A7"] = (1, "the size of a search window: " + ", ".join(bad))
    return out


def audit_signs(ctx: Ctx, s: dict, ref: dict | None):
    """The A checks of every sign box of a sample, main or not. -> (faults, checked) in the format of audit_sample, plus "SB" info rows (one per
    sign box: kind, source, the list of faults) that run() writes to its own file."""
    tb = s["tile_box"]
    ox, oy = tb[0], tb[1]
    boxes_crop = [dict(b, x0=b["x0"] + ox, y0=b["y0"] + oy, x1=b["x1"] + ox, y1=b["y1"] + oy) for b in s["boxes"]]
    meta = getattr(ctx, "meta", None)
    faults, checked = [], []
    for b, bc in zip(s["boxes"], boxes_crop):
        if not is_sign(b):
            continue
        kind, src = sign_kind(s, b), sign_source(s, b)
        res = check_sign(ctx, s, b, boxes_crop, meta, ref)
        box = [b["x0"], b["y0"], b["x1"], b["y1"]]
        crop_box = (bc["x0"], bc["y0"], bc["x1"], bc["y1"])
        for c in SIGN_CHECKS:
            checked.append((c, b["label"], crop_box))
        checked.append(("K:" + str(kind), b["label"], crop_box))
        checked.append(("S:" + src, b["label"], crop_box))
        for c, (n, detail) in res.items():
            faults.append((c, b["label"], box, n, {"kind": kind, "source": src, "detail": detail}))
        faults.append(("SB", b["label"], box, 0, {"kind": kind, "source": src, "faults": sorted(res), "pdf": pdf_of(s["crop"]), "size": sign_size(s),
                                                  "w": b["x1"] - b["x0"], "h": b["y1"] - b["y0"]}))
    return faults, checked


# ------------------------------------------------------------------------------------------------ one sample


def audit_sample(ctx: Ctx, s: dict, use_band: bool = True, ref: dict | None = None) -> tuple[list, list]:
    """-> (faults, checked): faults [(check, label, box in tile px, n, extra)], checked [(check, label, box crop px)] (one per box measured)."""
    tb = s["tile_box"]
    ox, oy = tb[0], tb[1]
    boxes = []
    for b in s["boxes"]:
        boxes.append((b["label"], bool(b.get("main")), (b["x0"] + ox, b["y0"] + oy, b["x1"] + ox, b["y1"] + oy), b))

    def tile(box):
        return [round(box[0] - ox, 1), round(box[1] - oy, 1), round(box[2] - ox, 1), round(box[3] - oy, 1)] if box is not None else None

    def on_edge(box, m=SP):  # a non-main element near the tile's border: its head or its palo lies outside the tile (m px from the border)
        return box[0] <= tb[0] + m or box[1] <= tb[1] + m or box[2] >= tb[2] - m or box[3] >= tb[3] - m

    faults, checked = [], []
    cat = s["categoria"]
    heads_all = [b[2] for b in boxes if b[0] == "cabeza"]
    if cat in PALO_CATS:
        for lab, main, box, _b in boxes:
            if lab != "palo":
                continue
            for c in ("P1", "P1b", "P2", "P2b", "P2c", "P3", "P4", "P4b"):
                checked.append((c, lab, box))
            res = check_palo(ctx, box, heads_all, tuple(tb))
            if not any(_gap(box, h) <= TOUCH for h in heads_all) and (main or not on_edge(box, SP)):
                res["P3"] = 1
            for c, v in res.items():
                faults.append((c, lab, tile(box), v, ""))
        hb = [(lab, main, box, b) for lab, main, box, b in boxes]
        for lab, main, box, _b in boxes:
            if lab == "cabeza":
                checked.append(("H1", lab, box))
        for reason, box in check_heads(ctx, s, [(lab, main, box, b) for lab, main, box, b in boxes]):
            if any(box == bx and not mn and on_edge(bx, 12) for lb, mn, bx, _b in boxes):
                continue
            if reason == "none":
                faults.append(("H1", "cabeza", tile(box), 1, "none"))
            else:
                faults.append(("H1ok", "cabeza", tile(box), 1, reason))
    if use_band and ctx.band is not None:
        for lab, main, box, _b in boxes:
            c = {"palo": "S1", "linea-gruesa": "S2", "cabeza": "S3", "grupo": "S3"}.get(lab)
            if c is None:
                continue
            checked.append((c, lab, box))
            up, down = ctx.band.overflow(box)
            fpx = ctx.band.foreign_px(box)
            if max(up, down) > 2 or fpx > 15:
                faults.append((c, lab, tile(box), int(max(up, down, fpx / 10)), f"above {up}" if up > down else f"below {down}" if down else f"foreign ink {fpx}px"))
    if is_grupo(s):
        checked.append(("G4", "grupo", tuple(s["tile_box"])))
        checked.append(("G5", "grupo", tuple(s["tile_box"])))
        for lab, main, box, _b in boxes:
            if lab == "linea-gruesa" and main:
                checked.append(("G1", lab, box))
                checked.append(("G2", lab, box))
                checked.append(("G6", lab, box))
            if lab == "palo" and main:
                checked.append(("G3", lab, box))
        for c, box, n, extra in check_grupo(ctx, s, [(lab, main, box, ) + () for lab, main, box, _b in boxes]):
            faults.append((c, "linea-gruesa" if box is None else ("palo" if c == "G3" else "linea-gruesa"), tile(box), n, extra))
    if any(is_sign(b) for b in s["boxes"]):
        f2, c2 = audit_signs(ctx, s, ref)
        faults += f2
        checked += c2
    return faults, checked


# ------------------------------------------------------------------------------------------------ the run


def load_meta(cid: str) -> dict | None:
    """The OCR json of a crop (heads, stems, staffs): the granular run's, else the OCR viewer's. None when there is none."""
    for d in META_DIRS:
        p = d / (cid + ".json")
        if p.is_file():
            try:
                return json.load(open(p))
            except Exception as e:  # noqa: BLE001
                sys.stderr.write(f"meta {cid}: {e!r}\n")
    return None


def _worker(args):
    cid, samples, use_band = args[:3]
    ref = args[3] if len(args) > 3 else None
    signs_only = len(args) > 4 and args[4]
    img = cv2.imread(str(CROPS / (cid + ".png")), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return cid, [], [], f"no image {cid}"
    band = None
    if use_band:
        try:
            from lab.granular import systems

            band = systems.band(cid)
            systems.band.cache_clear()
        except Exception as e:  # noqa: BLE001
            band = None
            sys.stderr.write(f"band {cid}: {e!r}\n")
    ctx = Ctx(img, band)
    ctx.meta = load_meta(cid) if any(is_sign(b) for s in samples for b in s["boxes"]) else None
    rows, checked = [], []
    for s in samples:
        if signs_only:  # the first pass of run(): only the sign boxes, to find the medians of the good ones
            f, c = audit_signs(ctx, s, ref) if any(is_sign(b) for b in s["boxes"]) else ([], [])
        else:
            f, c = audit_sample(ctx, s, use_band, ref)
        cat = s["categoria"] if s["categoria"] != "notas-de-adorno" else "notas-de-adorno"
        for chk, lab, box, n, extra in f:
            rows.append({"check": chk, "id": s["id"], "cat": cat, "label": lab, "box": box, "n": n, "extra": extra, "crop": cid,
                         "key": [round(v) for v in ((box[0] + s["tile_box"][0], box[1] + s["tile_box"][1], box[2] + s["tile_box"][0], box[3] + s["tile_box"][1]) if box else ())]})
        for chk, lab, box in c:
            checked.append((chk, cat, s["id"], tuple(int(round(v)) for v in box)))
    return cid, rows, checked, None


def load(path: Path) -> list[dict]:
    return [json.loads(l) for l in open(path) if l.strip()]


def run(samples_path: Path, name: str, jobs: int = 5, use_band: bool = True, quiet: bool = False):
    samples = load(samples_path)
    by = defaultdict(list)
    for s in samples:
        by[s["crop"]].append(s)
    t0 = time.time()
    ref = build_ref(samples)
    rows, checked, errs = [], [], []
    with Pool(jobs) as pool:
        sign_tasks = [(c, v, False, ref, True) for c, v in by.items() if any(is_sign(b) for s in v for b in s["boxes"])]
        first = [r for _cid, rr, _c, _e in pool.imap_unordered(_worker, sign_tasks, chunksize=8) for r in rr if r["check"] == "SB"]
        ref = refine_ref(ref, first)
        tasks = [(c, v, use_band, ref) for c, v in by.items()]
        for cid, r, c, e in pool.imap_unordered(_worker, tasks, chunksize=8):
            rows += r
            checked += c
            if e:
                errs.append(e)
    OUT.mkdir(parents=True, exist_ok=True)
    sb = [r for r in rows if r["check"] == "SB"]  # one record per sign box (its faults): its own file, for the clean-box sheet and the by-kind table
    rows = [r for r in rows if r["check"] != "SB"]
    with open(OUT / f"{name}-signs.jsonl", "w") as fh:
        for r in sb:
            fh.write(json.dumps(r, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")
    with open(OUT / f"{name}.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")
    lines = summarize(rows, checked, len(samples), time.time() - t0)
    if not quiet:
        print("\n".join(lines))
        for e in errs[:5]:
            print("WARNING", e)
    return rows, checked, lines


def summarize_signs(rows, chk_u) -> list[str]:
    """One line per kind of sign (#, b, n, x, bb, armadura's) and per source (alteraciones main / secondary, notas-de-adorno, armadura): the unique
    boxes with at least one A fault over the unique boxes checked, and the same for each check."""
    kinds, sources = defaultdict(set), defaultdict(set)
    for r in rows:
        if r["check"] in SIGN_CHECKS:
            key = (r["crop"], tuple(r["key"]))
            kinds[r["extra"]["kind"]].add(key)
            sources[r["extra"]["source"]].add(key)
    lines = []
    for title, prefix, faulty in (("kind", "K:", kinds), ("source", "S:", sources)):
        for k in sorted({c[2:] for c in chk_u if c.startswith(prefix)}):
            tot = len(chk_u[prefix + k])
            lines.append(f"A* by {title} {k:<14} {len(faulty.get(k, ())):>5}/{tot:<5} boxes with at least one A fault")
    return lines


def summarize(rows, checked, n_samples, secs=0.0) -> list[str]:
    chk_n = Counter()
    chk_u = defaultdict(set)
    chk_cat = defaultdict(Counter)
    for chk, cat, sid, key in checked:
        chk_n[chk] += 1
        chk_u[chk].add((sid.split("#")[0], chk, key))
        chk_cat[chk][cat] += 1
    f_n = Counter()
    f_u = defaultdict(set)
    f_s = defaultdict(set)
    f_cat = defaultdict(Counter)
    for r in rows:
        if r["check"] == "H1ok":
            continue
        c = r["check"]
        f_n[c] += 1
        f_u[c].add((r["crop"], tuple(r["key"])))
        f_s[c].add(r["id"])
        f_cat[c][r["cat"]] += 1
    short = {"figuras-sueltas": "fig", "grupos": "grp", "notas-de-adorno": "adorno", "alteraciones": "alt", "armadura": "arm"}
    lines = [f"audit: {n_samples} samples, {secs:.0f} s", "check  faulty/checked  (samples)  unique faulty  | by categoria: faulty/checked"]
    for c in CHECKS:
        if c not in chk_n:
            continue
        # unique checked: boxes of a crop counted once
        uc = len(chk_u[c])
        cats = " ".join(f"{short.get(k, k)} {f_cat[c][k]}/{v}" for k, v in sorted(chk_cat[c].items()))
        lines.append(f"{c:<4} {f_n[c]:>6}/{chk_n[c]:<6} ({len(f_s[c]):>5} samples)  u {len(f_u[c]):>5}/{uc:<6} | {cats}")
    lines += summarize_signs(rows, chk_u)
    reasons = Counter(r["extra"] for r in rows if r["check"] == "H1ok")
    if reasons or f_n.get("H1"):
        lines.append("H1 reasons: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())) + f", none {f_n.get('H1', 0)}")
    return lines


# ------------------------------------------------------------------------------------------------ contact sheet


ZOOM = 4  # the sheets of the A checks: a window of 80 x 128 crop px around the sign box, drawn 4 times larger
ZW, ZH = 80, 128


def draw_signs(samples_path: Path, name: str, check: str, n: int, seed: int = 7, cols: int = 5) -> Path | None:
    """The sheet of the sign checks: N random faults of CHECK (A1..A7), or of the boxes with no fault at all (CHECK = ``Aok``, from ``<name>-signs.jsonl``),
    each box in a window of ZW x ZH crop px drawn ZOOM times larger: the sign's box red, the other signs' boxes blue, heads orange, palos green."""
    if check == "Aok":
        rows = [r for r in (json.loads(l) for l in open(OUT / f"{name}-signs.jsonl")) if not r["extra"]["faults"]]
    else:
        rows = [r for r in (json.loads(l) for l in open(OUT / f"{name}.jsonl")) if r["check"] == check]
    if not rows:
        print(f"no faults of {check}")
        return None
    rnd = random.Random(seed)
    pick = rnd.sample(rows, min(n, len(rows)))
    want = {r["id"] for r in pick}
    sm = {}
    for l in open(samples_path):
        if l.startswith('{"id": "'):
            d = json.loads(l)
            if d["id"] in want:
                sm[d["id"]] = d
    cells = []
    for r in pick:
        s = sm[r["id"]]
        img = cv2.imread(str(CROPS / (s["crop"] + ".png")), cv2.IMREAD_GRAYSCALE)
        ox, oy = s["tile_box"][0], s["tile_box"][1]
        bx = r["box"]
        cx, cy = ox + 0.5 * (bx[0] + bx[2]), oy + 0.5 * (bx[1] + bx[3])
        x0, y0 = int(round(cx - ZW / 2)), int(round(cy - ZH / 2))
        win = _win(img, x0, y0, x0 + ZW, y0 + ZH, 255)
        t = cv2.resize(cv2.cvtColor(win, cv2.COLOR_GRAY2BGR), None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_NEAREST)
        for b in s["boxes"]:
            if b["label"] not in ("alteracion", "signo-armadura", "cabeza", "palo"):
                continue
            mine = [b["x0"], b["y0"], b["x1"], b["y1"]] == list(bx[:4]) if bx else False
            col = (0, 0, 255) if mine else {"cabeza": (230, 120, 30), "palo": (60, 160, 60)}.get(b["label"], (200, 60, 0))
            p0 = (int((b["x0"] + ox - x0) * ZOOM), int((b["y0"] + oy - y0) * ZOOM))
            p1 = (int((b["x1"] + ox - x0) * ZOOM) - 1, int((b["y1"] + oy - y0) * ZOOM) - 1)
            cv2.rectangle(t, p0, p1, col, 2 if mine else 1)
        k = r["extra"].get("kind") if isinstance(r["extra"], dict) else ""
        detail = r["extra"].get("detail", "") if isinstance(r["extra"], dict) else ""
        cell = np.full((t.shape[0] + 34, t.shape[1], 3), 255, np.uint8)
        cell[34:] = t
        cv2.putText(cell, f"{s['id'][-34:]}", (3, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(cell, f"{k} {check} {detail}"[:52], (3, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 160), 1, cv2.LINE_AA)
        cv2.rectangle(cell, (0, 0), (cell.shape[1] - 1, cell.shape[0] - 1), (120, 120, 120), 1)
        cells.append(cell)
    while len(cells) % cols:
        cells.append(np.full_like(cells[0], 255))
    sheet = np.vstack([np.hstack(cells[i:i + cols]) for i in range(0, len(cells), cols)])
    out = OUT / f"{name}-{check}.png"
    cv2.imwrite(str(out), sheet)
    return out


def draw_sheet(samples_path: Path, name: str, check: str, n: int, seed: int = 7, cols: int = 4) -> Path:
    if check in SIGN_CHECKS or check == "Aok":
        return draw_signs(samples_path, name, check, n, seed)
    rows = [json.loads(l) for l in open(OUT / f"{name}.jsonl")]
    rows = [r for r in rows if r["check"] == check]
    if not rows:
        print(f"no faults of {check}")
        return None
    rnd = random.Random(seed)
    pick = rnd.sample(rows, min(n, len(rows)))
    want = {r["id"] for r in pick}
    sm = {}
    for l in open(samples_path):
        if l.startswith('{"id": "') and json.loads(l)["id"] in want:
            s = json.loads(l)
            sm[s["id"]] = s
    colors = {"palo": (60, 160, 60), "cabeza": (230, 90, 30), "linea-gruesa": (40, 40, 220), "grupo": (200, 60, 150), "gancho": (0, 140, 200),
              "puntillo": (150, 150, 0), "alteracion": (120, 60, 160)}
    cells = []
    CW, CH = 340, 400  # window in tile px (drawn at 2x)
    for r in pick:
        s = sm[r["id"]]
        img = cv2.imread(str(CROPS / (s["crop"] + ".png")), cv2.IMREAD_GRAYSCALE)
        tb = s["tile_box"]
        t = cv2.cvtColor(img[tb[1]:tb[3], tb[0]:tb[2]], cv2.COLOR_GRAY2BGR)
        t = cv2.resize(t, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
        for b in s["boxes"]:
            col = colors.get(b["label"], (0, 0, 0))
            cv2.rectangle(t, (int(b["x0"] * 2), int(b["y0"] * 2)), (int(b["x1"] * 2) - 1, int(b["y1"] * 2) - 1), col, 2 if b.get("main") else 1)
        if r["box"] is not None:
            bx = r["box"]
            cv2.rectangle(t, (int(bx[0] * 2) - 3, int(bx[1] * 2) - 3), (int(bx[2] * 2) + 2, int(bx[3] * 2) + 2), (0, 230, 255), 2)
            cx, cy = (bx[0] + bx[2]) * 1.0, (bx[1] + bx[3]) * 1.0
        else:
            cx, cy = t.shape[1] / 2, t.shape[0] / 2
        w, h = CW * 2, CH * 2
        x0 = int(min(max(cx - w / 2, 0), max(0, t.shape[1] - w)))
        y0 = int(min(max(cy - h / 2, 0), max(0, t.shape[0] - h)))
        cell = np.full((h + 22, w, 3), 255, np.uint8)
        part = t[y0:y0 + h, x0:x0 + w]
        cell[22:22 + part.shape[0], :part.shape[1]] = part
        cv2.rectangle(cell, (0, 0), (w - 1, h + 21), (120, 120, 120), 1)
        cv2.putText(cell, f"{r['id'][-44:]}  n={r['n']}", (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        cells.append(cell)
    while len(cells) % cols:
        cells.append(np.full_like(cells[0], 255))
    sheet = np.vstack([np.hstack(cells[i:i + cols]) for i in range(0, len(cells), cols)])
    out = OUT / f"{name}-{check}.png"
    cv2.imwrite(str(out), sheet)
    return out


def default_name(path: Path) -> str:
    return "live" if path.resolve() == LIVE.resolve() else path.parent.name if path.stem == "samples" else path.stem


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--samples", default=str(LIVE))
    ap.add_argument("--name", default=None)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--no-band", action="store_true", help="skip the S checks")
    ap.add_argument("--seed", type=int, default=7, help="the random pick of --draw")
    ap.add_argument("--draw", nargs=2, metavar=("CHECK", "N"), help="draw N random faults of CHECK from the last run of this name (no new run)")
    a = ap.parse_args(argv)
    path = Path(a.samples)
    name = a.name or default_name(path)
    if a.draw:
        out = draw_sheet(path, name, a.draw[0], int(a.draw[1]), a.seed)
        print(out)
        return 0
    run(path, name, a.jobs, not a.no_band)
    return 0


if __name__ == "__main__":
    sys.exit(main())
