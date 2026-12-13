# Copied from aitu-backend/ocr/lab/granular/fix/subgrupos/ink.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The líneas gruesas that a member's own palo reaches, counted in the ink (3B.4.8, hard rule 8 of round 2).

A member's figure comes from the líneas gruesas that touch its own palo on each side (full beams, partial beams, stubs), never from the rest of its grupo; a staff line is never a línea gruesa.
``side_count`` looks at a few columns just beside the palo (``DS`` staff spaces away, on the side asked, never past ``NEAR`` of the way to the neighbour's palo), takes the dark runs from the beam's outer
edge inward (``fix.grupos.geom.beam_runs``), drops the runs thinner than ``THIN`` of the grupo's own beam thickness (a staff line, a speck), and counts each remaining run as
``round((L + gap) / (t + gap))`` beams (two or three beams that the print merged into one dark run). The count is given only when every column agrees.

    from aitu_backend.ocr.granular.fix.subgrupos import ink
    t, gap = ink.beam_metrics(img, g)
    n, cols = ink.side_count(img, g, m, "left", t, gap)
"""

from __future__ import annotations

import numpy as np

from ..grupos import geom as G

SP = 24.0
DS = (0.35, 0.55, 0.75)  # SP from the palo's centre: the columns looked at (a stub is about a head wide, 1.1 to 1.3 SP)
NEAR = 0.45  # a column at most this part of the way to the neighbour's palo
THIN = 0.6  # a run thinner than this part of the grupo's beam thickness is no línea gruesa (staff lines are 0.1 to 0.25 of a beam)
RUN_MIN = 0.2  # SP: the runs ``beam_runs`` returns at all (thin ones are dropped later, relative to the grupo's beam)
XNEAR = 0.4  # SP: a poly counts for the inner edge at x when it lies this close to x
CLIP = 0.5  # a run that starts farther than this part of a beam beyond the inner edge of the polys is no beam of the grupo
INK = G.INK
SMARGIN = 0.3  # a run no thicker than the staff lines of the línea (``staff_thickness``) plus this part of a beam, whose centre lies within STOL SP of a staff line and that no full beam of the net covers, is that staff line
STOL = 0.25
GAPF = 3.0  # a run farther than GAPF * (the grupo's white gap between beams), at least GAPMIN of a beam, from the last beam counted is no beam of the pack (a notehead, another voice) even when a staff line bridges the white
GAPMIN = 0.5
T_DEFAULT = 0.5 * SP
GAP_DEFAULT = 0.25 * SP


def outer_y(g: dict, m: dict, x: float) -> float:
    """the beam's outer edge at x for member ``m`` (its tip side): from the grupo's non-stub polys, else the palo's tip end"""
    up = bool(m["up"])
    b = G.beam_at(g, x)
    if b is not None:
        return b[3] if up else b[4]
    return float(m["palo"][1] if up else m["palo"][3])


def pack_inner(g: dict, m: dict, x: float) -> float | None:
    """the y of the inner edge of the beams of grupo ``g`` at x, stubs included (the polys that hold x, or lie within ``XNEAR`` SP of it): the bottom of the lowest poly for palos up, the top of the highest for palos down; None without a poly"""
    up = bool(m["up"])
    v = []
    for p in g.get("polys", []):
        pts = p["points"]
        xs = [q[0] for q in pts]
        lo, hi = min(xs), max(xs)
        if lo - XNEAR * SP <= x <= hi + XNEAR * SP:
            r = G._y_at(pts, min(max(x, lo), hi))
            if r is not None:
                v.append(r[1] if up else r[0])
    if not v:
        return None
    return max(v) if up else min(v)


def beam_spans(g: dict, x: float) -> list:
    """[(y top, y bottom)] of the full beams (no stubs) of grupo ``g`` that hold the column x: what the net says is a beam there"""
    out = []
    for p in g.get("polys", []):
        if p.get("stub"):
            continue
        pts = p["points"]
        xs = [q[0] for q in pts]
        if min(xs) - 0.5 <= x <= max(xs) + 0.5:
            r = G._y_at(pts, min(max(x, min(xs)), max(xs)))
            if r is not None:
                out.append(r)
    return out


def runs_at(img, g: dict, m: dict, x: float, clip: float | None = None, t: float | None = None) -> list:
    """the beam runs at x (``geom.beam_runs``); with ``clip`` and ``t`` the runs that start farther than ``clip`` * t beyond the inner edge of the grupo's polys (stubs included) are dropped: a notehead, a stem, a second voice"""
    rs = G.beam_runs(img, x, outer_y(g, m, x), bool(m["up"]), SP, RUN_MIN)
    if clip is None or t is None:
        return rs
    inner = pack_inner(g, m, x)
    if inner is None:
        return rs
    if m["up"]:
        return [r for r in rs if r[0] <= inner + clip * t]
    return [r for r in rs if r[1] >= inner - clip * t]


def beam_metrics(img, g: dict) -> tuple[float, float]:
    """(beam thickness, white gap between beams) of grupo ``g`` in px: medians over the middle columns between neighbouring members where the ink shows as many separate runs as the polys have levels;
    the defaults (``T_DEFAULT``, ``GAP_DEFAULT``) when no column could be measured (``beam_metrics_n`` tells how many samples)"""
    return beam_metrics_n(img, g)[:2]


def beam_metrics_n(img, g: dict) -> tuple[float, float, int]:
    """``beam_metrics`` and the number of columns it was measured on (0 = the defaults)"""
    ms = sorted(g["members"], key=G.palo_x)
    th, gaps = [], []
    for a, b in zip(ms, ms[1:]):
        xa, xb = G.palo_x(a), G.palo_x(b)
        if xb - xa < 1.0 * SP:
            continue
        for f in (0.4, 0.5, 0.6):
            x = xa + f * (xb - xa)
            bt = G.beam_at(g, x)
            if bt is None:
                continue
            rs = runs_at(img, g, a, x)
            if not rs or len(rs) != bt[0]:
                continue
            th += [r[1] - r[0] for r in rs]
            gaps += [abs(rs[i + 1][0] - rs[i][1]) if rs[i + 1][0] >= rs[i][1] else abs(rs[i][0] - rs[i + 1][1]) for i in range(len(rs) - 1)]
    t = float(np.median(th)) if th else T_DEFAULT
    gp = float(np.median(gaps)) if gaps else GAP_DEFAULT
    return t, gp, len(th)


class Staff:
    """the staff lines of a línea scene with their thickness in the ink: ``at(x)`` -> [(y, w)] for every staff line near x (the samples of ``scene["staffs"][k]["lines"]``, linear between them; w = the median
    thickness in px of the dark run on that line over the samples within ``WIN`` SP of x: scans print staff lines from 3 to 9 px at 24 px per space, notes and stems only make a few of the samples long)"""

    WIN = 4.0
    STEP = 8.0

    def __init__(self, scene: dict, img):
        H, W = img.shape[:2]
        dark = img < INK
        self.lines = []  # (x samples, y of the line at them, thickness there)
        for s in scene.get("staffs", []):
            r = np.asarray(s.get("lines") or [], float)
            if len(r) < 2:
                continue
            xs = np.arange(max(0.0, r[0, 0]), min(W - 1.0, r[-1, 0]), self.STEP)
            for k in range(r.shape[1] - 1):
                ys = np.interp(xs, r[:, 0], r[:, 1 + k])
                th = np.array([self._run(dark, int(x), int(round(y)), H) for x, y in zip(xs, ys)], float)
                self.lines.append((r[0, 0], r[-1, 0], xs, ys, th))

    @staticmethod
    def _run(dark, x: int, y: int, H: int) -> float:
        if not (3 <= y < H - 3):
            return np.nan
        col = dark[:, x]
        if not col[y - 3 : y + 4].any():
            return np.nan
        c = y - 3 + int(np.argmax(col[y - 3 : y + 4]))
        a = b = c
        while a > 0 and col[a - 1]:
            a -= 1
        while b < H - 1 and col[b + 1]:
            b += 1
        return float(b - a + 1)

    def at(self, x: float) -> list:
        out = []
        for x0, x1, xs, ys, th in self.lines:
            if not (x0 - SP <= x <= x1 + SP):
                continue
            near = np.abs(xs - x) <= self.WIN * SP
            v = th[near]
            v = v[~np.isnan(v)]
            out.append((float(np.interp(x, xs, ys)), float(np.median(v)) if len(v) else np.nan))
        return out


def count_runs(rs: list, t: float, gap: float, thin: float | None = None, gapf: float | None = None, lines: list | None = None, stol: float | None = None, spans: list | None = None, smargin: float | None = None) -> int:
    return sum(c for _a, _b, c in kept_runs(rs, t, gap, thin, gapf, lines, stol, spans, smargin))


def kept_runs(rs: list, t: float, gap: float, thin: float | None = None, gapf: float | None = None, lines: list | None = None, stol: float | None = None, spans: list | None = None, smargin: float | None = None) -> list:
    """[(a, b, beams)] the runs of ``rs`` that count as líneas gruesas, from the outer beam inward, with the number of beams each holds (merged ones are divided)"""
    thin = THIN if thin is None else thin
    gapf = GAPF if gapf is None else gapf
    smargin = SMARGIN if smargin is None else smargin
    stol = STOL if stol is None else stol
    far = max(gapf * gap, GAPMIN * t)
    out, last = [], None
    for a, b in rs:
        L = b - a
        if L < thin * t:
            continue
        c = 0.5 * (a + b)
        if lines and any(abs(c - y) <= stol * SP and L <= w + smargin * t for y, w in lines) and not any(lo - 0.1 * t <= c <= hi + 0.1 * t for lo, hi in spans or []):
            continue  # a staff line (a little thickened by the print) lying on a line of the pentagrama: never a línea gruesa
        if last is not None and max(a - last[1], last[0] - b) > far:
            break  # white (or a thin staff line only) between this run and the last beam: not the pack
        last = (a, b)
        out.append((a, b, max(1, int(round((L + gap) / (t + gap))))))
    return out


def beam_intervals(img, g: dict, m: dict, x: float, t: float, gap: float, thin: float | None = None, gapf: float | None = None, clip: float | None = -1, staff=None, stol: float | None = None, smargin: float | None = None) -> list:
    """[(y top, y bottom)] of every beam the ink shows at the column x beside member ``m``'s palo, from the outer beam inward (a merged run is cut in equal beams): the levels ``side_count`` counts"""
    ks = kept_runs(runs_at(img, g, m, x, CLIP if clip == -1 else clip, t), t, gap, thin, gapf, staff.at(x) if staff else None, stol, None, smargin)
    out = []
    for a, b, c in ks:
        h = (b - a) / c
        out += [(a + k * h, a + (k + 1) * h) for k in range(c)]
    return out


def side_count(img, g: dict, m: dict, side: str, t: float, gap: float, ds=DS, thin: float | None = None, gapf: float | None = None, clip: float | None = -1, staff=None, stol: float | None = None, smargin: float | None = None, protect: bool = False) -> tuple[int | None, list]:
    """(count, per-column counts) of the líneas gruesas touching member ``m``'s palo on ``side`` ("left" | "right"); count None when the columns disagree or none can be looked at"""
    ms = sorted(g["members"], key=G.palo_x)
    i = next(k for k, q in enumerate(ms) if q is m)
    nb = (ms[i - 1] if i > 0 else None) if side == "left" else (ms[i + 1] if i + 1 < len(ms) else None)
    px = G.palo_x(m)
    room = abs(G.palo_x(nb) - px) / SP if nb is not None else None
    cols = []
    for d in ds:
        if room is not None and d > NEAR * room:
            continue
        x = px - d * SP if side == "left" else px + d * SP
        if not (0 <= x < img.shape[1]):
            continue
        cols.append(count_runs(runs_at(img, g, m, x, CLIP if clip == -1 else clip, t), t, gap, thin, gapf, staff.at(x) if staff else None, stol, beam_spans(g, x) if protect else None, smargin))
    if not cols or len(set(cols)) != 1:
        return None, cols
    return cols[0], cols
