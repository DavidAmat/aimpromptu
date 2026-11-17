"""Trills (plan 02b, phase 5d): the signs on the page, the note each belongs to, and where a wavy line ends.

The print has four forms: the letters "tr" alone over a note; "tr" followed by a wavy line, whose span is how long the trill lasts; the wavy line alone;
and the short trill sign (two waves, no vertical stroke) over one note. The reading writes the trilled note once, with its sign (the user, 2026-11-10 and
2026-11-15): never the notes of the trill, and never the small notes that end it.

**Symbols** (:func:`find`). The network has no trill class: it paints the letters and the short sign as ``text`` and the wavy line as ``curve`` (the mask
of ties and slurs).

* Wavy lines: parts of the ``curve`` mask whose middle line turns at least :data:`SEED_TURNS` times, at most :data:`SEED_HIGH_SS` high, with at most
  :data:`SEED_TWO` of their columns holding two strokes (a hairpin holds two), are followed on the ink column by column (:func:`follow`); a line is kept
  when its top edge repeats with a period of 0.3 to 1.2 staff spaces (:func:`is_wave`, autocorrelation at least :data:`WAVE_PEAK`), which a slur does not.
* Letters: around each ``text`` component of the size of a few letters, the "tr" templates (cut from the print of 10 editions, ``trill_templates.npz``)
  are matched; a match of :data:`TR_FLOOR` or more whose ink is text to the network (:data:`TEXT_SHARE`) and not a head (:data:`HEAD_SHARE`) is "tr"
  when a wavy line starts right after it, or when no template of the letters it is confused with (300 cut from the same prints: "p", "f", "te",
  digits ...) matches it better.
* The short sign: one template; a match of :data:`SHORT_FLOOR` or more, text to the network, that is not a piece of a wavy line.
* An accidental printed above a sign (the reader's sharp, flat or natural within :data:`ACC_ABOVE_SS` above it) is the accidental of the upper note.

**Link** (:func:`link`, for each page after its systems have their times). A sign belongs to the onset of the nearest pentagrama whose middle stands
nearest its anchor (within :data:`NOTE_REACH_SS`); above the pentagrama's middle line it takes the upper voice (the stem with the highest head), below
it the lower voice. The end of a line is a **musical place** (the user, 2026-11-15): the onsets of both hands just before and just after its right end on
the print, and the place between them as a quarter, half or three quarters of the time between them (:func:`end_time`). The app draws the line to that
time between its own columns, however it spaces them. A line that reaches the end of its system goes on at the start of the next one (a wavy line with
no letters there); its end is read there. The small notes that end a trill (the lower neighbour and the trilled note, printed small after it and before
the next note of its hand) are dropped (:func:`closing_notes`). A wavy line with no letters counts only where it goes on from the system before: on the
136 real pages every such line does (3 of 3), and the only others found were slurs that touch stems (02b-E05d log).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from statistics import median

import cv2
import numpy as np
from scipy import ndimage as ndi

__all__ = ["Sign", "find", "link", "follow", "is_wave", "end_time", "closing_notes"]

TEMPLATES = Path(__file__).with_name("trill_templates.npz")

SEED_TURNS, SEED_HIGH_SS, SEED_TWO = 3, 1.0, 0.15  # a part of the curve mask that may be a wave (02b-E05d log, section 2)
REACH_SS, THICK_SS, GAP_SS = 0.55, 0.65, 0.5  # following a wave: its stroke near the line's middle, at most this thick, gaps up to this
WAVE_PEAK = 0.2  # the top edge of a wave repeats: autocorrelation at a period of 0.3 to 1.2 staff spaces (real lines 0.24 to 0.9, slurs 0.17 at most)
WAVE_MIN_SS = 1.0  # a wavy line is at least this long
TR_FLOOR = 0.6  # a "tr" template matches at least this well (step 1: every "tr" at a line start matched 0.60 or more)
SHORT_FLOOR = 0.6  # the short sign's template (step 1: real signs 0.60 to 1.0)
TEXT_SHARE, HEAD_SHARE = 0.3, 0.2  # the matched ink is text to the network, and not a head
LETTERS_SS = (0.4, 4.5, 0.4, 3.0)  # a text component of a few letters: width and height ranges, staff spaces
TR_HIGH_SS = 0.9  # a part of "tr" is at least this tall: the "r" alone about 1.0, the "t" 1.3 to 1.8 (step 1); lower text (digits, dots) is not looked at
SHORT_HIGH_SS = 1.3  # the short sign is 0.5 to 1.0 tall
TR_TALL_SS = 2.5  # the box of a "tr" template, staff spaces
COARSE = 0.45  # the first pass at half size: a window is matched in full only from this score (real signs match 0.6 or more in full)
NOTE_REACH_SS = 2.5  # a sign stands over its note: the note's middle within this of the sign's anchor
ACC_ABOVE_SS = 2.5  # an accidental above a sign: its centre within this above the sign's top
LINE_START_SS = 1.0  # a line starts within this of the letters' right edge
QUARTERS = (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4))  # where between two onsets a line ends
RIGHT = 0.5  # the right half of a "tr" template holds the "r": the letter that tells "tr" from "te", "tu" ...
TR_MARGIN = -0.03  # "tr" when (whole + right half) of the best "tr" template is at most this below that of the best confused letters (02b-E05d log)
NEG_GROW_SS = 0.4  # the confused letters are matched within this of the "tr" match (labels of step 1, leave one PDF out: 113 of 125 "tr" kept, 3 of 1 530 others)


@dataclass
class Sign:
    kind: str  # "tr" (the letters, with or without a line), "short", "line" (a wavy line with no letters)
    box: tuple[float, float, float, float]  # the letters or the short sign; a line alone: its first staff space
    line: tuple[float, float, float] | None = None  # x0, y, x1 of the wavy line
    acc: int | None = None  # accidental printed above: 1 sharp, -1 flat, 0 natural, 2, -2
    used: bool = False  # a line alone that continues the line of the system before
    notes: list | None = None  # the notes it was put on (:func:`link`); not part of the reading, for the measures
    end: Fraction | None = None  # the time where its line ends
    dropped: list | None = None  # the small notes that ended it, removed from the reading (for the measures)

    @property
    def anchor(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.box
        if self.kind == "line":
            return x0, (y0 + y1) / 2
        return x0 + 0.35 * (x1 - x0) if self.kind == "tr" else (x0 + x1) / 2, (y0 + y1) / 2


# ------------------------------------------------------------------ symbols


@lru_cache(maxsize=1)
def templates() -> dict[str, list[tuple[float, np.ndarray]]]:
    d = np.load(TEMPLATES)
    out: dict[str, list] = {"tr": [], "not": [], "short": []}
    for k in d.files:
        if k.endswith("_sp"):
            continue
        out[k.split("_")[0]].append((float(d[k + "_sp"]), d[k].astype(np.float32)))
    return out


def _scaled(t: np.ndarray, tsp: float, sp: float) -> np.ndarray:
    f = sp / tsp
    return cv2.resize(t, (max(3, round(t.shape[1] * f)), max(3, round(t.shape[0] * f))), interpolation=cv2.INTER_AREA)


@lru_cache(maxsize=24)
def _set(kind: str, right: bool, sp: float) -> list[np.ndarray]:
    """The templates of ``kind`` scaled to a page's staff space (``right``: their right half), once per page size."""
    out = []
    for tsp, t in templates()[kind]:
        if right:
            t = t[:, int(t.shape[1] * RIGHT):]
        out.append(_scaled(t, tsp, sp))
    return out


def _best(win: np.ndarray, kind: str, sp: float, right: bool = False) -> tuple[float, tuple[int, int, int, int] | None]:
    """The best match of templates ``kind`` in ``win``: score and box (in the window). ``right``: only the right half of each template (the second
    letter)."""
    top, where = -1.0, None
    for tt in _set(kind, right, round(sp, 2)):
        if tt.shape[0] > win.shape[0] or tt.shape[1] > win.shape[1]:
            continue
        r = cv2.matchTemplate(win, tt, cv2.TM_CCOEFF_NORMED)
        _, sc, _, (x, y) = cv2.minMaxLoc(r)
        if sc > top:
            top, where = float(sc), (x, y, x + tt.shape[1], y + tt.shape[0])
    return top, where


@lru_cache(maxsize=24)
def _set_half(kind: str, sp: float) -> list[np.ndarray]:
    return [cv2.resize(t, (max(3, t.shape[1] // 2), max(3, t.shape[0] // 2)), interpolation=cv2.INTER_AREA) for t in _set(kind, False, sp)]


def _coarse(win: np.ndarray, kind: str, sp: float) -> float:
    """The best match of templates ``kind`` in ``win`` at half size: a cheap first pass (about 16 times fewer operations)."""
    if win.shape[0] < 6 or win.shape[1] < 6:
        return -1.0
    w = cv2.resize(win, (win.shape[1] // 2, win.shape[0] // 2), interpolation=cv2.INTER_AREA)
    top = -1.0
    for t in _set_half(kind, sp):
        if t.shape[0] <= w.shape[0] and t.shape[1] <= w.shape[1]:
            top = max(top, float(cv2.minMaxLoc(cv2.matchTemplate(w, t, cv2.TM_CCOEFF_NORMED))[1]))
    return top


def _components(mask: np.ndarray, half: bool = False) -> list[tuple[int, int, int, int, int]]:
    """Connected parts of a mask grown by one pixel: the label image and (label, x0, y0, x1, y1). ``half``: on the mask at half size (boxes only, faster;
    the label image is then None)."""
    m = mask.astype(np.uint8)
    if half:  # each pixel of the half-size mask is the maximum of its 2 x 2 block
        h, w = (m.shape[0] // 2) * 2, (m.shape[1] // 2) * 2
        grown = m[:h, :w].reshape(h // 2, 2, w // 2, 2).max(axis=(1, 3))
    else:  # grown by one pixel with a cross, joined by sides: the parts of ``scipy.ndimage.label(binary_dilation(mask))``
        grown = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=4)
    k = 2 if half else 1
    return (None if half else lab), [(i, k * int(stats[i, 0]), k * int(stats[i, 1]), k * int(stats[i, 0] + stats[i, 2]), k * int(stats[i, 1] + stats[i, 3]))
                                     for i in range(1, n)]


def _runs(col: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.concatenate(([0], col.astype(np.int8), [0])))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def follow(ink: np.ndarray, x: int, ym: float, sp: float, step: int) -> list[tuple[int, int, int]]:
    """Columns ``(x, top, bottom)`` of a wavy line from ``x`` in direction ``step``: in each column the stroke nearest the line's middle within
    :data:`REACH_SS`, at most :data:`THICK_SS` thick; a longer stroke (a barline, a stem across the line) or none is a gap, and a gap wider than
    :data:`GAP_SS` ends the line."""
    h, w = ink.shape
    out, gap, mids = [], 0, [ym]
    while 0 <= x < w:
        a, b = int(max(0, ym - REACH_SS * sp)), int(min(h, ym + REACH_SS * sp + 1))
        best = None
        for s, e in _runs(ink[a:b, x]):
            if e - s > THICK_SS * sp:
                continue
            c = a + (s + e) / 2
            if best is None or abs(c - ym) < abs(best[0] - ym):
                best = (c, a + s, a + e)
        if best is None:
            gap += 1
            if gap > GAP_SS * sp:
                break
        else:
            gap = 0
            out.append((x, int(best[1]), int(best[2])))
            mids.append(best[0])
            ym = float(np.mean(mids[-max(1, int(sp)):]))
        x += step
    return out


def is_wave(trace: list[tuple[int, int, int]], sp: float) -> bool:
    """A wavy line: at least :data:`WAVE_MIN_SS` long, and its top edge repeats with a period of 0.3 to 1.2 staff spaces (a slur bends once)."""
    if len(trace) < 4 or (trace[-1][0] - trace[0][0]) < WAVE_MIN_SS * sp:
        return False
    xs = np.array([t[0] for t in trace], float)
    top = np.array([t[1] for t in trace], float)
    grid = np.arange(xs[0], xs[-1] + 1)
    g = np.interp(grid, xs, top)
    k = max(3, int(round(0.9 * sp)) | 1)
    e = g - np.convolve(np.pad(g, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    e -= e.mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    lo, hi = int(0.3 * sp), int(1.2 * sp)
    if ac[0] <= 0 or hi >= len(ac):
        return False
    return float(ac[lo:hi].max() / ac[0]) >= WAVE_PEAK


def _turns(mid: np.ndarray, sp: float) -> int:
    """Turns of a middle line against its own smooth course: local extremes at least 0.06 staff spaces from it, up and down in turn."""
    k = max(3, int(round(0.9 * sp)) | 1)
    d = mid - np.convolve(np.pad(mid, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    n, last = 0, 0.0
    for i in range(1, len(d) - 1):
        if ((d[i] >= d[i - 1] and d[i] > d[i + 1]) or (d[i] <= d[i - 1] and d[i] < d[i + 1])) and abs(d[i]) >= 0.06 * sp and np.sign(d[i]) != last:
            n, last = n + 1, np.sign(d[i])
    return n


def _waviness(m: np.ndarray, sp: float) -> int:
    cols = np.where(m.any(0))[0]
    if len(cols) < 4:
        return 0
    ys = np.arange(m.shape[0])[:, None]
    mid = np.array([(ys[m[:, c]]).mean() for c in cols], float)
    k = max(3, int(round(0.9 * sp)) | 1)
    d = mid - np.convolve(np.pad(mid, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    n, last = 0, 0.0
    for i in range(1, len(d) - 1):
        if ((d[i] >= d[i - 1] and d[i] > d[i + 1]) or (d[i] <= d[i - 1] and d[i] < d[i + 1])) and abs(d[i]) >= 0.08 * sp and np.sign(d[i]) != last:
            n, last = n + 1, np.sign(d[i])
    return n


def _line_from(ink: np.ndarray, x: float, ym: float, sp: float, right: bool = False) -> tuple[float, float, float] | None:
    """The wavy line through ``(x, ym)``, both ways; ``right``: only from ``x`` to the right (after the letters "tr", so as not to walk into them)."""
    tr = ([] if right else follow(ink, int(x), ym, sp, -1)[::-1]) + follow(ink, int(x) + 1, ym, sp, 1)
    if not is_wave(tr, sp):
        return None
    return float(tr[0][0]), float(np.median([(t + b) / 2 for _, t, b in tr])), float(tr[-1][0])


def _lines(curve: np.ndarray, ink: np.ndarray, sp: float) -> list[tuple[float, float, float]]:
    lab, comps = _components(curve)
    found: list[tuple[float, float, float]] = []
    for i, x0, y0, x1, y1 in comps:
        if (x1 - x0) < 0.8 * sp or (y1 - y0) > SEED_HIGH_SS * sp:
            continue
        ys, xs = slice(y0, y1), slice(x0, x1)
        sl = (ys, xs)
        m = (lab[sl] == i) & ink[sl]
        if not m.any():
            continue
        cols = m[:, m.any(0)]
        runs = (np.diff(cols.astype(np.int8), axis=0) == 1).sum(0) + cols[0]
        if float((runs >= 2).mean()) > SEED_TWO or _waviness(m, sp) < SEED_TURNS:
            continue
        xm, ym = (xs.start + xs.stop) / 2, (ys.start + ys.stop) / 2
        if any(a <= xm <= c and abs(ym - y) <= sp for a, y, c in found):
            continue
        ln = _line_from(ink, xm, ym, sp)
        if ln is not None and not any(abs(ln[1] - y) <= sp and ln[0] < c and a < ln[2] for a, y, c in found):
            found.append(ln)
    return found


def _share(mask: np.ndarray, ink: np.ndarray, box) -> float:
    x0, y0, x1, y1 = (int(v) for v in box)
    k = ink[y0:y1, x0:x1]
    n = int(k.sum())
    return float((mask[y0:y1, x0:x1] & k).sum() / n) if n else 0.0


ACC = {"acc_sharp": 1, "acc_flat": -1, "acc_natural": 0, "acc_dsharp": 2, "acc_dflat": -2}


def _letters(inkf: np.ndarray, text, head, ink, box, sp: float, kind: str = "tr", coarse: bool = False):
    """The best match of ``kind`` in the window ``box`` (page pixels), if it is text to the network and not a head: (score, box) or None."""
    X0, Y0, X1, Y1 = (int(max(0, v)) for v in box)
    win = inkf[Y0:Y1, X0:X1]
    if win.size == 0 or (coarse and _coarse(win, kind, sp) < COARSE):
        return None
    s, b = _best(win, kind, sp)
    if b is None:
        return None
    found = (X0 + b[0], Y0 + b[1], X0 + b[2], Y0 + b[3])
    if _share(text, ink, found) < TEXT_SHARE or _share(head, ink, found) >= HEAD_SHARE:
        return None
    return s, found


def find(maps, staffs, marks=()) -> list[Sign]:
    """Every trill sign of a page. ``maps``: the network's maps; ``staffs``: the pentagramas (with ``no_lines``); ``marks``: the reader's signs.

    First the wavy lines, and the letters at the start of each (a window from 2.5 staff spaces before the line's start to 1 after it); then, around the
    other ``text`` components of the size of a few letters, "tr" alone (it must match a "tr" template better than any template of the letters it is
    confused with), with the wavy line that may follow it to the right, and the short sign."""
    if not TEMPLATES.exists():
        return []
    sp = staffs.space
    ink = staffs.no_lines < 128
    text, head, curve = maps.mask("text"), maps.mask("head"), maps.mask("curve")
    inkf = ink.astype(np.float32)
    lines = _lines(curve, ink, sp)
    signs: list[Sign] = []
    for ln in lines:
        x0, y, x1 = ln
        # the line may start inside the letters (the wave and the "r" touch), so the window reaches past its start
        got = _letters(inkf, text, head, ink, (x0 - 3.2 * sp, y - 2.2 * sp, x0 + 2.6 * sp, y + 1.2 * sp), sp)
        if got and got[0] >= TR_FLOOR and got[1][0] <= x0 + 1.0 * sp:
            signs.append(Sign("tr", got[1], (max(x0, got[1][2]), y, x1)))
        else:
            signs.append(Sign("line", (x0, y - 0.4 * sp, x0 + sp, y + 0.4 * sp), ln))

    def taken(box) -> bool:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for g in signs:
            b = g.box
            if b[0] - 0.6 * sp <= cx <= b[2] + 0.6 * sp and b[1] - 0.6 * sp <= cy <= b[3] + 0.6 * sp:
                return True
            if g.line and g.line[0] - 0.5 * sp <= cx <= g.line[2] + 0.5 * sp and abs(g.line[1] - cy) <= sp:
                return True  # a piece of a wavy line
        return False

    _, comps = _components(text)
    either = text | curve
    w0, w1, h0, h1 = LETTERS_SS
    mx, my = 1.5 * sp, 1.0 * sp  # the network may cut a sign in two: the window reaches its other part on either side (the short sign is 2.75 wide)
    for _, x0, y0, x1, y1 in comps:
        w, h = (x1 - x0) / sp, (y1 - y0) / sp
        if not (w0 <= w <= w1 and h0 <= h <= h1):
            continue
        dy = max(my, (TR_TALL_SS * sp - (y1 - y0)) / 2 + 0.2 * sp)  # the window holds the whole letters' box (2.5 tall) around a lower part
        win = (x0 - mx, y0 - dy, x1 + mx, y1 + dy)
        got = _letters(inkf, text, head, ink, win, sp, coarse=True) if h >= TR_HIGH_SS else None
        if got and got[0] >= TR_FLOOR and not taken(got[1]):
            s, box = got
            g = NEG_GROW_SS * sp
            whole = inkf[max(0, int(box[1] - g)):int(box[3] + g), max(0, int(box[0] - g)):int(box[2] + g)]
            half = inkf[max(0, int(box[1] - g)):int(box[3] + g), max(0, int(box[0] + (box[2] - box[0]) * RIGHT - g)):int(box[2] + g)]
            n = _best(whole, "not", sp)[0] + _best(half, "not", sp, True)[0]
            if s + _best(half, "tr", sp, True)[0] - n > TR_MARGIN:
                ln = _line_from(ink, box[2] + 0.2 * sp, box[1] + 1.7 * (box[3] - box[1]) / 2.5, sp, right=True)  # the wave stands at 1.7 of 2.5 of the box
                if ln is not None and ln[0] > box[2] + LINE_START_SS * sp:
                    ln = None
                signs.append(Sign("tr", box, ln))
                continue
        if h > SHORT_HIGH_SS:
            continue
        got = _letters(inkf, either, head, ink, win, sp, "short", coarse=True)  # the network paints the short sign as text, or partly as a curve (P048)
        if got and got[0] >= SHORT_FLOOR and not taken(got[1]):
            box = got[1]
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            tr = follow(ink, int(cx), cy, sp, -1)[::-1] + follow(ink, int(cx) + 1, cy, sp, 1)
            outside = ([t for t in tr if t[0] < box[0] - 0.2 * sp], [t for t in tr if t[0] > box[2] + 0.2 * sp])
            if any(is_wave(part, sp) for part in outside):
                continue  # the waves go on past the sign: a piece of a wavy line (a slur that touches the sign does not wave)
            signs.append(Sign("short", box))
    for g in signs:
        if g.kind == "line":
            continue
        x0, y0, x1, y1 = g.box
        above = [mk for mk in marks if mk.cls in ACC and x0 - 0.3 * sp <= mk.x <= x1 + 0.3 * sp and y0 - ACC_ABOVE_SS * sp <= mk.y <= y0 + 0.3 * sp]
        if above:
            g.acc = ACC[max(above, key=lambda mk: mk.y).cls]
    return signs


# ------------------------------------------------------------------ link


def _onsets(notes) -> list[tuple[Fraction, float]]:
    """(time, x) of every onset of a system, both hands: the median x of the heads struck at that time."""
    by: dict[Fraction, list[float]] = {}
    for n in notes:
        if not n.grace and n.time is not None and getattr(n, "at", None):
            by.setdefault(n.time, []).append(n.at[0])
    return sorted((t, float(median(xs))) for t, xs in by.items())


def end_time(onsets: list[tuple[Fraction, float]], start: Fraction, x_end: float, last: tuple[Fraction, float]) -> Fraction:
    """The time where a line ends: between the last onset at or before ``x_end`` (after the trilled note) and the first onset after it, at the nearest of
    a quarter, a half or three quarters of the time between them. ``last``: the end of the system (its time and x), when no onset follows."""
    after = [(t, x) for t, x in onsets if t > start]
    prev = max([(t, x) for t, x in after if x <= x_end], default=None)
    if prev is None:
        prev = (start, max([x for t, x in onsets if t == start], default=x_end))
    nxt = min([(t, x) for t, x in after if x > x_end and t > prev[0]], default=last)
    if nxt[0] <= prev[0] or nxt[1] <= prev[1]:
        return prev[0]
    f = (x_end - prev[1]) / (nxt[1] - prev[1])
    q = min(QUARTERS, key=lambda v: abs(float(v) - f))
    return prev[0] + q * (nxt[0] - prev[0])


def closing_notes(notes, trilled) -> list:
    """The small notes that end a trill: decoration notes of the trilled note's hand that belong to its next onset (they are timed at it), each within a
    whole tone of the trilled note, the last one the trilled note or a step from it (the lower neighbour, then the trilled note: P031, P075)."""
    n0 = trilled[0]
    nxt = min((n.time for n in notes if not n.grace and n.staff == n0.staff and n.time is not None and n.time > n0.time), default=None)
    if nxt is None:
        return []
    small = sorted((n for n in notes if n.grace and n.staff == n0.staff and n.time == nxt), key=lambda n: n.gslot)
    top = max(n.midi for n in trilled)
    if not small or len(small) > 3 or any(abs(n.midi - top) > 2 for n in small):
        return []
    if abs(small[-1].midi - top) > 2 or getattr(small[0], "at", (0,))[0] < getattr(n0, "at", (0,))[0]:
        return []
    return small


def link(signs: list[Sign], systems, reads, ps) -> None:
    """Puts each sign on its note in ``reads`` (the systems' notes with their times); ``systems``: the systems as the reader built them (``index``,
    ``staffs``, ``x0``, ``x1``)."""
    if not signs or not reads:
        return
    sp = ps.space
    order = sorted(range(len(systems)), key=lambda i: min(ps.pentagramas[q].top for q in systems[i].staffs))
    band = {i: (min(ps.pentagramas[q].top for q in systems[i].staffs), max(ps.pentagramas[q].bottom for q in systems[i].staffs)) for i in order}

    def gap(g: Sign, i: int) -> float:
        y, (a, b) = g.anchor[1], band[i]
        return 0.0 if a <= y <= b else min(abs(y - a), abs(y - b))

    home = {id(g): min(order, key=lambda i: gap(g, i)) for g in signs}
    pend: dict[int, list] = {}  # system -> notes whose line goes on into it
    for k, i in enumerate(order):
        s, r = systems[i], reads[i]
        pents = [ps.pentagramas[q] for q in s.staffs]
        mine = [g for g in signs if home[id(g)] == i and s.x0 - sp <= g.anchor[0] <= s.x1 + sp and gap(g, i) <= 8 * sp]
        onsets = _onsets(r.notes)
        end_bar = r.bars[-1].start + r.bars[-1].dur if r.bars else (onsets[-1][0] if onsets else Fraction(0))
        last = (end_bar, float(s.x1))
        drop: list = []
        # lines that go on from the system before: a line alone near the start of this system
        for notes in pend.get(i, []):
            cont = [g for g in mine if g.kind == "line" and onsets and g.line[0] <= onsets[0][1] + 2 * sp]
            if cont:
                g = min(cont, key=lambda g: g.line[0])
                g.used = True
                t = end_time(onsets, onsets[0][0] - Fraction(1, 1000), g.line[2], last)
                g.end = t
                for n in notes:
                    n.trill_end = t
        for g in mine:
            if g.used or g.kind == "line":
                continue  # a wavy line with no letters only goes on from the system before (3 of 3 on the 136 pages; the 2 others were slurs)
            ax, ay = g.anchor
            hand = min(range(len(pents)), key=lambda q: min(abs(ay - pents[q].top), abs(ay - pents[q].bottom)))
            p = pents[hand]
            above = ay < (p.top + p.bottom) / 2
            cand = [n for n in r.notes if not n.grace and n.staff == hand + 1 and getattr(n, "at", None) and n.time is not None]
            near = [n for n in cand if abs(n.at[0] - ax) <= NOTE_REACH_SS * sp]
            if not near:
                continue
            t = min(near, key=lambda n: abs(n.at[0] - ax)).time
            same = [n for n in cand if n.time == t]
            stems: dict = {}
            for n in same:
                stems.setdefault(getattr(n, "stem", None), []).append(n)
            if above:  # the upper voice: the stem with the highest head
                group = min(stems.values(), key=lambda ns: min(n.at[1] for n in ns))
            else:  # the lower voice
                group = max(stems.values(), key=lambda ns: max(n.at[1] for n in ns))
            kind = "shorttrill" if g.kind == "short" else "trill"
            end = None
            if g.line is not None:
                end = end_time(onsets, t, g.line[2], last)
                if g.line[2] >= s.x1 - 1.5 * sp and k + 1 < len(order):
                    pend.setdefault(order[k + 1], []).append(group)
            g.notes, g.end = group, end
            for n in group:
                if kind:
                    n.ornaments = tuple(sorted(set(n.ornaments) | {kind}))
                if g.acc is not None:
                    n.trill_acc = g.acc
                if end is not None:
                    n.trill_end = end
            g.dropped = closing_notes(r.notes, group)
            drop += g.dropped
        if drop:
            ids = {id(n) for n in drop}
            r.notes[:] = [n for n in r.notes if id(n) not in ids]
            r.checks["small notes that end a trill"] += len(ids)
