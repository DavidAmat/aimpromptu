# Copied from aitu-backend/ocr/aitu_ocr/segment/context.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The línea context zone: the clefs, the armadura and, when there is one, the time signature at the start of a línea.

**Glyphs.** For each hand pentagrama the ink near the start of the línea is straightened (``strokes.band``, from
``ABOVE_SS`` over the top line to ``BELOW_SS`` under the bottom line, ``LOOK_SS`` wide). The lines of a neighbour
pentagrama and the system line (the first full column at the start) are taken out. The five lines are taken out in
two ways: ``strict`` keeps a line pixel only where ink goes on above and below it (a stem, a sharp; sizes are measured
here), ``loose`` also where ink touches it from one side (the bowl of a flat stays joined to its stem; the cut is made
here, after a small dilation, ``GROW_X`` x ``GROW_Y`` px, that joins pieces of a sign broken by a thin scan). The
connected components are **glyphs**; pieces of one sign (a bowl beside its stem, a stem cut in two) and stacked
digits are joined (``_merge``). A glyph wider than ``SPLIT_W_SS`` (signs joined by a slur, a clef touching a sign) is
also cut again without its thin ink (a vertical run of a line thickness) and keeps these ``parts``, used when the whole
glyph is not a clef or signs. Positions are in staff spaces: x from the start of the lines, y from the top line (down).
For each glyph: its longest vertical run (a stem is long), the width of its ink in its top and bottom 30 % (a flat is a
stem over a bowl, a sharp is as wide at the top as at the bottom) and its stems.

1. **Start and clef.** The system line and a brace are skipped; the clef is the first glyph at least ``CLEF_MIN_W``
   wide and ``CLEF_MIN_H`` tall within ``CLEF_FROM_SS`` of the start, with the pieces that share its columns and the
   dots of a bass clef. Its height gives the clef: a treble clef goes past both outer lines, a bass clef stays in the
   upper part. A clef cut by the left edge of a scan can be narrow.
2. **Armadura.** An armadura of ``n`` sharps or flats has its signs at fixed staff positions (``STEPS``: treble
   sharps F C G D A E B at steps 0 3 -1 2 5 1 4 from the top line, flats B E A D G C F at 4 1 5 2 6 3 7; a bass clef
   two steps lower). The glyphs after the clef are matched to these places in order (``_fits``): a sharp is centred on
   its place, the bowl of a flat (the bottom of the glyph less half a staff space) is on it, within ``POS_TOL_SS``;
   each sign has the size and shape of its kind and follows the one before within ``SIGN_GAP_SS`` (the first within
   ``FIRST_GAP_SS`` of the clef). Signs that touch (a dense print) are one glyph: it counts for ``k`` signs when its
   width, ink, stems, top and bottom fit them.
3. **Both hands, línea before.** The armadura is printed in both hands at the same x: the count is the number of signs
   at the same x in every hand. When one hand reads more, the armadura of the línea before on the page (``_Prior``)
   decides when it lies between the two; one hand alone decides when it reads ``ONE_HAND_N`` signs or more and the other
   two fewer (signs broken or joined to a slur there). When sharps and flats both fit, the línea before decides, else
   the better seen kind.
   Signs that touch count as many as their long strokes (``TALL_SS``: a flat has one stem, a sharp two strokes
   close together, ``SHARP_PAIR_SS``; the stems of flats are ``FLAT_GAP_SS`` apart at least).
   **Faint prints** (an old lithograph: ``FAINT_RATIO`` more light ink than ink near the start): when the hands read
   fewer signs than the línea before, or differ, they are read again on the light ink (``light_t``, half way to the
   paper) with looser sizes and places and no shape asked; the hands must then agree, on at most the count of the
   línea before (or of the hand that reads more).
4. **First note.** An accidental of the first note can sit at the next place of the armadura: a last sign followed
   within ``NOTE_GAP_SS`` by a glyph that is not a sign (its head) in every hand is dropped, unless the línea before
   had that many signs.
5. **Time signature.** After the armadura (or the clef), within ``TS_GAP_SS``: two digits stacked on the middle
   line (ink on both sides of it, ``TS_HALF``), a ``C`` or a cut ``C`` centred on it with its back at the left
   (``TS_C_*``: two eighth rests or a note are not), the pieces in its first columns taken together and a glyph that
   reaches out of the staff (a tempo word touching a C) read inside it, shown by both hands at the same x.

The zone ends ``END_PAD_SS`` after the last part kept, and never before the end of the clef. A hand whose clef glyph is
joined to a slur or notes (wider than ``CLEF_JOINED_W``) is left to the other hand. When no clef is found in any hand,
an armadura read from the start of the lines is kept (a scan that cut the clef), else the zone is ``FALLBACK_SS`` wide.
``analyse(ink_t, mains, x_start, others, prior, light_t)`` returns a ``Context``: ``end`` (px), ``key`` (sharps > 0,
flats < 0, 0 none), ``clefs`` (one per hand: treble, bass, alto or ""), ``time`` (a time signature), ``found`` (a clef
was found). ``prior``: the key of the línea before on the page; ``light_t``: the light ink (``render.light_level``),
needed for faint prints. ``context_end`` keeps the línea before itself (``_Prior``, a fallback for callers that do
not pass ``prior``).
"""

from __future__ import annotations

import weakref
from dataclasses import dataclass, field

import cv2
import numpy as np

from aitu_backend.ocr.core.segment.staffs import Pentagrama
from aitu_backend.ocr.core.segment.strokes import band

__all__ = ["Context", "analyse", "context_end", "reset"]

ABOVE_SS = 3.0  # the band read over the top line and under the bottom line
BELOW_SS = 3.2
LOOK_SS = 24.0  # how far from the start the ink is read
CLEF_MIN_W = 0.9
CLEF_MIN_H = 2.4
CLEF_FROM_SS = 5.0
CLEF_MAX_W = 3.6  # a clef and its pieces are not wider
CLEF_PIECE_GAP_SS = 0.5  # a piece of a broken clef is this close to it in height
CLEF_OUT = 0.06  # share of the ink of the clef's columns out of the staff (over, under) for a treble clef
CLEF_STROKE_SS = 5.0
CLEF_W_SS = 2.9  # the width of a clef glyph that is joined to something else
CLEF_JOINED_W = 5.0  # a clef glyph this wide is joined to a slur or notes (one sign that touches it is less)
START_W_SS = 0.6  # a start line (or a brace piece) is thinner and starts in the first START_FROM_SS
START_FROM_SS = 1.6
START_RUN_SS = 3.8
DOT_SS = 0.8  # a bass clef dot is smaller than this and within DOT_NEAR_SS after the clef
DOT_NEAR_SS = 1.0
FIRST_GAP_SS = 3.2  # clef -> first sign (edge to edge)
SIGN_GAP_SS = 1.2  # sign -> sign
POS_TOL_SS = 0.55  # a sign is this close to its place
WEAK_TOL_SS = 0.7  # in a faint print
FAINT_RATIO = 1.3  # a faint print has this much light ink for each ink pixel (near the start of a línea)
MULTI_TOL_SS = 0.65  # the top and bottom of a glyph of several signs
SHARP_W = (0.45, 1.5)
SHARP_H = (1.6, 3.9)
SHARP_HALF = 1.3  # a sharp reaches this far over and under its place
FLAT_UP = 1.7  # the stem of a flat reaches this far over its place
FLAT_W = (0.4, 1.45)
FLAT_H = (1.5, 3.4)
FLAT_BOT_W = 0.45  # the bowl of a flat is wide
FLAT_TOP_W = 0.55  # share of the width: the ink in the top of a flat (its stem) is narrow
SHARP_TOP_W = 0.45  # the top and bottom of a sharp are wide
MULTI_W = {"sharp": 0.8, "flat": 0.5}  # the least width of each sign in a glyph of several
MULTI_SHARP_W = 0.3
SHARP_PAIR_SS = 0.58
MULTI_SHARP_TOP = 0.5
PAIR_RATIO = 1.5
SIGNS_H_SS = 5.0
SHAPE_H_SS = 5.9  # a taller glyph is not measured as signs (it is cut in parts instead)
FLAT_GAP_SS = 0.58  # the stems of joined flats are this far apart at least
MULTI_AREA = {"sharp": 2.2, "flat": 1.8}  # square staff spaces of ink per sign at most
SIGN_RUN_SS = (3.9, 3.7)  # no vertical stroke of one sign, of a glyph of several signs, is longer (a note stem is)
TALL_SS = 1.5  # a stroke this long is the stem of a flat or a stroke of a sharp (not the side of a bowl)
STEM_SS = 0.9  # a vertical run this long is a stem of a sign
NOTE_GAP_SS = 0.45  # an accidental is this close to its note head
TS_GAP_SS = 3.0  # the time signature begins this close after the armadura
TS_W = (0.8, 3.4)
TS_RUN_SS = 3.4  # a longer vertical stroke is a stem (or the stroke of a cut C)
TS_DIGITS_AREA = 1.1  # two digits have this much ink at least
TS_FILL = 0.25  # and fill this share of their box
TS_HALF = 0.3  # two digits: at least this share of the ink on each side of the middle line
TS_C_MIN_W = 1.3  # a C is wider than a flat
TS_C_LEFT = 0.75  # a C: share of its rows with ink in its left third (its back)
TS_C_TOP = 0.74  # at most this share of its ink over the middle line
TS_C_CY = 1.7  # the mean y of its ink at least (staff spaces from the top line; the middle line is 2)
MORE_GAP_SS = 1.0  # signs that _fits did not read: this close after the one before
MORE_W_SS = 3.6
MORE_MIN_H_SS = 1.6
MORE_RUN_SS = 3.0
KEY_SPREAD_SS = 0.8
FRAG_GAP_SS = 0.7  # broken signs of a faint print: pieces this close
FRAG_MORE_SS = 0.5
FRAG_PITCH_SS = 1.0
RUN_MIN_H_SS = 0.6
SIGN_PITCH_SS = 0.95  # a glyph of signs that touch: one sign for about this width
KEY_PAD_SS = 0.3
ONE_HAND_N = 3  # signs of one hand that make the armadura when the other hand shows fewer
ALIGN_SS = 1.0  # signs of the two hands at the same x
END_PAD_SS = 0.3  # the zone ends this far after the last part kept
PIECE_GAP_SS = 0.3  # pieces of one sign (the stem and the bowl of a flat) this close are joined
PIECE_W_SS = 1.35
DIGIT_H_SS = 2.6
GROW_X = 1  # px: the dilation before the cut into glyphs
GROW_Y = 2
SPLIT_W_SS = 3.4  # a wider glyph is cut again without its thin ink (a slur joining signs, a clef touching a sign)
SPLIT_FROM_SS = 12.0
FLAT_GLYPH_H = 0.45  # a flatter glyph (a piece of a slur, a ledger line) is not in the chain
FALLBACK_SS = 3.0

# staff steps from the top line (0 = top line, 1 = first space, ...; -1 above) of a treble clef armadura
STEPS = {"sharp": (0, 3, -1, 2, 5, 1, 4), "flat": (4, 1, 5, 2, 6, 3, 7)}
CLEF_SHIFT = {"treble": 0, "bass": 2, "alto": 1}


@dataclass
class Glyph:
    x0: float  # staff spaces from the start of the lines
    x1: float
    y0: float  # staff spaces from the top line (down)
    y1: float
    run: float = 0.0  # longest vertical run of ink, staff spaces (a stem is long)
    run_x: float = 0.0  # x of that run
    area: float = 0.0  # ink, square staff spaces
    top_w: float = -1.0  # width of the ink in the top 30 % of the rows, share of the glyph width (-1: not measured)
    bot_w: float = -1.0  # the same in the bottom 30 %
    labels: list = field(default_factory=list, repr=False)  # the component labels of the band (for its shape)
    edge: bool = False  # touches the left edge of the page (a scan cut there)
    parts: list = field(default_factory=list, repr=False)  # a wide glyph cut again without thin ink (see _glyphs)
    stem_x: list = field(default_factory=list, repr=False)  # x of each stem
    tall: int = -1  # vertical strokes of TALL_SS or more
    paired: bool = False  # its long strokes come in close pairs (sharps that touch)
    tall_gap: float = -1.0  # the least distance between two of them (the two strokes of a sharp are close)
    stems: int = -1  # vertical strokes of STEM_SS or more (-1: not measured)

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0


@dataclass
class Hand:
    """The context of one pentagrama, in staff spaces from the start of its lines."""
    glyphs: list[Glyph]
    clef: Glyph | None = None
    clef_kind: str = ""  # treble | bass | alto | "" (unknown)
    after: int = 0  # index of the first glyph after the clef (and its dots)
    signs: dict[str, list[tuple]] = field(default_factory=dict)  # kind -> (x0, x1, error, sure) per sign
    time: Glyph | None = None
    joined: bool = False  # the clef glyph is joined to a slur or notes: the other hand decides
    px: dict = field(default_factory=dict, repr=False)  # the band: strict ink, Band, staff space, x of the start
    pent: Pentagrama | None = field(default=None, repr=False)


@dataclass
class Context:
    end: float  # px
    key: int = 0  # sharps (> 0) or flats (< 0)
    clefs: list[str] = field(default_factory=list)
    time: bool = False
    found: bool = False  # a clef was found
    hands: list = field(default_factory=list, repr=False)  # the Hand of each pentagrama (for the overlays and tests)


class _Prior:
    """The armadura of the línea before on the same page (``context_end`` is called top to bottom)."""
    ref = None
    key: int | None = None


def reset() -> None:
    _Prior.ref, _Prior.key = None, None


def _prior(ink_t: np.ndarray) -> int | None:
    if _Prior.ref is None or _Prior.ref() is not ink_t:
        _Prior.ref, _Prior.key = weakref.ref(ink_t), None
    return _Prior.key


def _glyphs(ink_t: np.ndarray, p: Pentagrama, x_start: float, others: list[Pentagrama] = (), px: dict | None = None
            ) -> list[Glyph]:
    """The glyphs of the start of a pentagrama (see the module text). ``px`` receives the band and its ink."""
    s = p.space
    above, below = ABOVE_SS * s, BELOW_SS * s
    b = band(ink_t, p, int(x_start - 0.5 * s), int(x_start + LOOK_SS * s), above, below)
    if len(b.xs) < 2:
        return []
    img = b.img.copy()
    n, rows = img.shape
    cols = np.arange(n)
    xm = b.xs + 0.5

    def lines(q: Pentagrama):
        half = q.thickness / 2 + 0.8
        for k in range(5):
            yk = np.interp(xm, q.xs, q.ys[k]) - b.base
            yield np.ceil(yk - half - 0.5).astype(int), np.floor(yk + half - 0.5).astype(int)

    def clear(im: np.ndarray, lo: np.ndarray, hi: np.ndarray, keep: np.ndarray) -> None:
        for d in range(int(np.max(hi - lo)) + 1):
            rr = lo + d
            ok = (rr >= 0) & (rr < rows) & (rr <= hi) & ~keep
            im[cols[ok], rr[ok]] = False

    y_lo, y_hi = float(np.min(b.base)), float(np.max(b.base)) + rows
    for q in others:  # the lines of a neighbour pentagrama (an ossia close above) are not glyphs
        if q is p or q.x1 < b.xs[0] or q.x0 > b.xs[-1] or float(np.max(q.ys[4])) < y_lo \
                or float(np.min(q.ys[0])) > y_hi:
            continue
        for lo, hi in lines(q):
            clear(img, lo, hi, np.zeros(n, bool))
    # the five lines: ``strict`` keeps a line pixel where ink goes on above and below it (a stem, a sharp: the sizes
    # are measured here); ``loose`` also where ink touches it from one side (the bowl of a flat stays joined to its
    # stem: the glyphs are cut here)
    strict, loose = img.copy(), img
    for lo, hi in lines(p):
        up = img[cols, np.clip(lo - 1, 0, rows - 1)] & (lo > 0)
        dn = img[cols, np.clip(hi + 1, 0, rows - 1)] & (hi < rows - 1)
        clear(strict, lo, hi, up & dn)
        clear(loose, lo, hi, up | dn)
    # the system line: full columns at the start, taken out (else a brace, the clef and a bar number touch through it)
    reach = 0.3 if b.xs[0] == 0 else 1.6  # (a scan cut at the left edge has lost its system line: not the clef)
    near = (b.xs >= x_start - 0.6 * s) & (b.xs <= x_start + reach * s)
    full = np.flatnonzero(near & (strict[:, max(0, b.top):b.bottom + 1].mean(axis=1) >= 0.75))
    if len(full):  # the first run of full columns only (a clef close to the line has a full stroke too)
        e = int(np.argmax(np.r_[np.diff(full), 2] > 1))
        if full[e] - full[0] < 0.6 * s:
            strict[full[0]:full[e] + 1] = False
            loose[full[0]:full[e] + 1] = False
    if px is not None:
        px.update(strict=strict, b=b, s=s, x_ref=float(x_start))
    # a small dilation joins the pieces of a sign broken by a thin scan (a flat's bowl and stem, a stem cut at a line)
    grown = cv2.dilate(loose.T.astype(np.uint8), np.ones((2 * GROW_Y + 1, 2 * GROW_X + 1), np.uint8))
    num, lab, _, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
    if num <= 1:
        return []
    lab = lab.T.astype(np.int32)  # (cols, rows) as the band
    x_ref = float(x_start)
    merged = _merge(_make(lab, strict, num, b, s, x_ref))
    # a wide glyph can be signs joined by a slur or a clef touching a sign: cut again, without the thin ink (a
    # vertical run of a line thickness: slurs, ties) and without the dilation
    out: list[Glyph] = []
    nxt = num
    labp = None
    thin = max(2, int(round(p.thickness + 0.5)))
    for g in merged:
        if g.w <= SPLIT_W_SS or g.x0 > SPLIT_FROM_SS:
            out.append(g)
            continue
        a0 = max(0, int(np.floor(g.x0 * s + x_ref - b.xs[0])))
        a1 = min(n, int(np.ceil(g.x1 * s + x_ref - b.xs[0])))
        reg = strict[a0:a1] & np.isin(lab[a0:a1], g.labels)
        rl = _runs(reg)
        thick = reg & (rl > thin)
        k2, lab2 = cv2.connectedComponents(cv2.dilate(thick.T.astype(np.uint8), np.ones((2 * GROW_Y + 1, 1), np.uint8)),
                                          connectivity=8)
        lab2 = lab2.T.astype(np.int32)
        if k2 <= 2:
            out.append(g)
            continue
        if labp is None:
            labp = lab.copy()  # the labels of the parts (the glyphs keep theirs)
        labp[a0:a1] = np.where(reg & (lab2 > 0), lab2 + nxt - 1, np.where(reg, -1, labp[a0:a1]))
        loc = np.zeros_like(strict)
        loc[a0:a1] = reg & (lab2 > 0)
        parts = _merge(_make(labp, loc, nxt + k2 - 1, b, s, x_ref, first=nxt))
        nxt += k2 - 1
        if len(parts) > 1:
            g.parts = parts
            for q in parts:
                _shape(q, strict, labp, b, s, x_ref)
        out.append(g)
    out.sort(key=lambda g: g.x0)
    for g in out:
        _shape(g, strict, lab, b, s, x_ref)
    return out


def _runs(m: np.ndarray) -> np.ndarray:
    """The length of the vertical run of each pixel of ``m`` (cols, rows), 0 off the ink."""
    n, rows = m.shape
    d = np.diff(np.c_[np.zeros((n, 1), np.int8), m.astype(np.int8), np.zeros((n, 1), np.int8)], axis=1)
    ci, rs = np.nonzero(d == 1)
    _, re = np.nonzero(d == -1)
    out = np.zeros((n, rows + 1), np.int32)
    np.add.at(out, (ci, rs), re - rs)
    np.add.at(out, (ci, re), -(re - rs))
    return np.cumsum(out, axis=1)[:, :rows] * m


def _make(lab: np.ndarray, strict: np.ndarray, num: int, b, s: float, x_ref: float, first: int = 1) -> list[Glyph]:
    """Glyphs from the labels ``first .. num - 1`` of ``lab``, measured on the ``strict`` ink."""
    pc, pr = np.nonzero(strict)
    pl = lab[pc, pr]
    keep = pl >= first
    pc, pr, pl = pc[keep], pr[keep], pl[keep]
    if not len(pc):
        return []
    cnt = np.bincount(pl, minlength=num)
    big = 10 ** 9
    c0 = np.full(num, big); c1 = np.full(num, -1); r0 = np.full(num, big); r1 = np.full(num, -1)
    np.minimum.at(c0, pl, pc); np.maximum.at(c1, pl, pc); np.minimum.at(r0, pl, pr); np.maximum.at(r1, pl, pr)
    rl = _runs(strict)  # longest vertical run of ink per component
    best = np.zeros(num)
    np.maximum.at(best, pl, rl[pc, pr])
    out: list[Glyph] = []
    for i in range(first, num):
        if cnt[i] < max(3, 0.02 * s * s):
            continue
        g = Glyph((float(b.xs[c0[i]]) - x_ref) / s, (float(b.xs[c1[i]] + 1) - x_ref) / s, (r0[i] - b.top) / s,
                  (r1[i] + 1 - b.top) / s, float(best[i]) / s, 0.0, cnt[i] / (s * s))
        g.labels = [i]
        g.edge = bool(b.xs[0] == 0 and c0[i] <= 0.5 * s)  # at the left edge of the page
        if best[i] >= 2.0 * s:
            sel = np.flatnonzero(pl == i)
            g.run_x = (float(b.xs[pc[sel[int(np.argmax(rl[pc[sel], pr[sel]]))]]]) - x_ref) / s
        out.append(g)
    out.sort(key=lambda g: g.x0)
    return out


def _merge(out: list[Glyph]) -> list[Glyph]:
    """Pieces of one sign (the bowl of a flat beside its stem, a stem cut in two) and stacked digits are one glyph."""
    merged: list[Glyph] = []
    for g in out:
        for m in merged[-3:]:
            ov = min(m.x1, g.x1) - max(m.x0, g.x0)
            small, large = (m, g) if m.h < g.h else (g, m)
            inside = small.y0 >= large.y0 - 0.4 and small.y1 <= large.y1 + 0.4
            wide = max(m.x1, g.x1) - min(m.x0, g.x0)
            piece = inside and ov >= -PIECE_GAP_SS and wide <= max(PIECE_W_SS, large.w + 0.1)
            stacked = min(m.y1, g.y1) - max(m.y0, g.y0) <= 0.3 and ov >= 0.6 * max(m.w, g.w) \
                and max(m.h, g.h) <= DIGIT_H_SS and min(m.y0, g.y0) >= -0.7 and max(m.y1, g.y1) <= 4.7  # two digits
            # (inside the staff: a bar number or a note over a clef is not a digit of it)
            thin, other = (m, g) if m.w < g.w else (g, m)
            vgap = max(thin.y0 - other.y1, other.y0 - thin.y1)
            stem = thin.w <= 0.45 and ov >= 0.5 * thin.w and vgap <= 0.6  # a stem cut in two (a thin scan)
            if piece or stacked or stem:
                if m.run < g.run:
                    m.run, m.run_x = g.run, g.run_x
                m.x0, m.x1, m.y0, m.y1 = min(m.x0, g.x0), max(m.x1, g.x1), min(m.y0, g.y0), max(m.y1, g.y1)
                m.area += g.area
                m.labels += g.labels
                m.edge = m.edge or g.edge
                break
        else:
            merged.append(g)
    merged.sort(key=lambda g: g.x0)
    return merged


def _shape(g: Glyph, strict: np.ndarray, lab: np.ndarray, b, s: float, x_ref: float) -> None:
    """The shape of a sign: how wide its ink is in the top and in the bottom part (a flat: a stem over a bowl), and
    its stems (groups of columns with a vertical run of STEM_SS: a flat has one, a sharp two, a digit at most one)."""
    n, rows = strict.shape
    if not (0.3 <= g.w <= 8.0 and 1.2 <= g.h <= SHAPE_H_SS):
        return
    a0 = max(0, int(round(g.x0 * s + x_ref - b.xs[0])))
    a1 = min(n, int(round(g.x1 * s + x_ref - b.xs[0])))
    b0 = max(0, int(round(g.y0 * s + b.top)))
    b1 = min(rows, int(round(g.y1 * s + b.top)))
    if a1 - a0 < 2 or b1 - b0 < 4:
        return
    sub = strict[a0:a1, b0:b1] & np.isin(lab[a0:a1, b0:b1], g.labels)
    q = max(1, int(round(0.3 * (b1 - b0))))
    for part, name in ((sub[:, :q], "top_w"), (sub[:, -q:], "bot_w")):
        on = np.flatnonzero(part.any(axis=1))
        setattr(g, name, float(on[-1] + 1 - on[0]) / (a1 - a0) if len(on) else 0.0)
    colrun = _runs(sub).max(axis=1)
    tall = colrun >= STEM_SS * s
    edges = np.flatnonzero(np.diff(np.r_[0, tall.astype(np.int8), 0]))
    g.stems = len(edges) // 2
    g.stem_x = [g.x0 + 0.5 * (a + e) / s for a, e in zip(edges[0::2], edges[1::2])]
    long_ = np.r_[0, (colrun >= TALL_SS * s).astype(np.int8), 0]  # the stems of flats, the strokes of sharps (the
    le = np.flatnonzero(np.diff(long_))
    g.tall = len(le) // 2  # right side of a flat's bowl is shorter)
    tx = [0.5 * (a + e) / s for a, e in zip(le[0::2], le[1::2])]
    g.tall_gap = float(min(np.diff(tx))) if len(tx) >= 2 else -1.0
    gaps = np.diff(tx)  # the strokes of sharps come in close pairs: short and long gaps alternate
    g.paired = bool(len(gaps) >= 3 and len(tx) % 2 == 0 and np.max(gaps[0::2]) * PAIR_RATIO < np.min(gaps[1::2]))


def _clef(h: Hand) -> None:
    gl = h.glyphs
    i = 0
    for k, g in enumerate(gl):  # start strokes and a brace (tall, thin or at the very start)
        if g.x0 > START_FROM_SS:
            break
        line = ((g.run >= START_RUN_SS and g.run_x <= 1.6) or (g.run >= 2.0 and g.run_x <= 0.5 and g.x0 <= 0.2)) \
            and g.x1 - g.run_x <= 1.0  # the system line and a brace that touches it (a clef that touches it: no)
        line = line or (g.x0 < -0.2 and g.x1 <= 1.0 and (g.y0 < -2.4 or g.y1 > 6.4))
        if g.y0 <= 0.5 and g.y1 >= 3.5 and (g.w <= START_W_SS or g.x1 <= 0.6 or line):
            i = k + 1
    while i < len(gl) and gl[i].x0 <= CLEF_FROM_SS:
        g = gl[i]
        inside = g.y1 > 0.3 and g.y0 < 3.7
        tall = (g.h >= CLEF_MIN_H or (g.edge and g.h >= 1.2)) and inside and (g.x0 >= -0.25 or g.edge)
        if tall and (g.w >= CLEF_MIN_W or (g.edge and g.w >= 0.35)):  # (a brace starts left of the lines; a clef
            # cut by the left edge of the scan can be small)
            if not (g.w <= START_W_SS and g.y0 <= 0.2 and g.y1 >= 3.8 and g.run >= 3.6):  # not a stroke
                if g.w > CLEF_MAX_W and g.parts:  # the clef joined to a sign or a slur: its parts
                    gl[i:i + 1] = g.parts
                    continue
                h.clef = g
                break
        i += 1
    if h.clef is None:
        h.after = i if i < len(gl) else 0
        return
    c = h.clef = Glyph(gl[i].x0, gl[i].x1, gl[i].y0, gl[i].y1, gl[i].run, gl[i].run_x, gl[i].area)
    if c.w > CLEF_JOINED_W:  # joined to a slur or notes: this hand is not read (the clef is as wide as a clef)
        c.x1 = c.x0 + CLEF_W_SS
        h.joined = True
    j = i + 1
    while j < len(gl):  # the pieces of a broken clef (a thin stroke lost in the scan) share its columns
        g = gl[j]
        far = g.y0 > 6.3 or g.y1 < -2.7  # text over or under the staff (a bar number)
        if far and g.x0 < c.x1 + DOT_NEAR_SS:
            j += 1
            continue
        vgap = max(g.y0 - c.y1, c.y0 - g.y1)  # (a bar number over the clef shares its columns, not its rows)
        if far or not (g.x0 < c.x1 - 0.1 and max(c.x1, g.x1) - c.x0 <= CLEF_MAX_W):
            break
        if vgap > CLEF_PIECE_GAP_SS:
            j += 1
            continue
        if g.x1 > c.x1 + 0.3 and 0.4 <= g.w <= 1.35 and 1.5 <= g.h <= 3.9 and g.y0 >= -2.0 and g.y1 <= 5.2:
            break  # a sign of the armadura under the curl of the clef
        c.x1, c.y0, c.y1, c.area = max(c.x1, g.x1), min(c.y0, g.y0), max(c.y1, g.y1), c.area + g.area
        j += 1
    dots = 0
    while j < len(gl):
        g = gl[j]
        if (g.y1 < -0.2 or g.y0 > 4.2) and g.x0 < c.x1 + DOT_NEAR_SS:  # text over or under the staff
            j += 1
            continue
        dot = g.x0 <= c.x1 + DOT_NEAR_SS and g.w <= DOT_SS and -0.4 <= g.y0 and g.y1 <= 2.8 \
            and (g.h <= DOT_SS or (g.h <= 1.9 and g.area <= 0.6))  # the dots of a bass clef (one glyph when they touch)
        if not dot:
            break
        c.x1 = max(c.x1, g.x1)
        dots += 1
        j += 1
    h.after = j
    # the kind from the height: a treble clef goes past both outer lines; a bass clef stays in the upper part (its
    # two dots right of it in the upper spaces); an alto clef is rare in piano music: a tall bracket centred on the
    # middle line, without dots
    mid = 0.5 * (c.y0 + c.y1)
    shape = _clef_shape(h, c)
    if shape is not None:  # the ink in the clef's columns over and under the staff, a long stroke (the system line,
        above, below = shape  # a stem) left out: a treble clef has both, a bass clef neither
        if above >= CLEF_OUT and below >= CLEF_OUT:
            h.clef_kind = "treble"
            return
        if above < CLEF_OUT and below < CLEF_OUT and (dots or (c.h >= 2.0 and min(c.y1, 4.4) - max(c.y0, -0.6) >= 2.0)):
            h.clef_kind = "bass"
            return
    if c.y0 < -0.7 and c.y1 > 4.6:
        h.clef_kind = "treble"
    elif (c.y0 > -0.9 and c.y1 < 4.0 and c.h >= 2.0) or (dots and c.y1 < 4.4 and mid < 2.2):
        h.clef_kind = "bass"
    elif c.y0 > -0.8 and c.y1 < 4.8 and c.h >= 3.6 and abs(mid - 2.0) <= 0.5 and not dots:
        h.clef_kind = "alto"


def _clef_shape(h: Hand, c: Glyph) -> tuple[float, float] | None:
    """Shares of the ink in the clef's columns (all its rows of the band) above -0.6 and below 4.4 staff spaces from
    the top line; columns with a long vertical stroke (the system line, a stem) are left out."""
    if not h.px:
        return None
    strict, b, s, x_ref = h.px["strict"], h.px["b"], h.px["s"], h.px["x_ref"]
    a0 = max(0, int(round(c.x0 * s + x_ref - b.xs[0])))
    a1 = min(strict.shape[0], int(round(min(c.x1, c.x0 + CLEF_W_SS) * s + x_ref - b.xs[0])))
    if a1 - a0 < 2:
        return None
    m = strict[a0:a1]
    long_ = _runs(m).max(axis=1) >= CLEF_STROKE_SS * s
    m = m[~long_]
    if not m.any():
        return None
    ys = (np.arange(m.shape[1]) + 0.5 - b.top) / s
    rows = m.sum(axis=0).astype(float)
    tot = float(rows.sum())
    return float(rows[ys < -0.6].sum()) / tot, float(rows[ys > 4.4].sum()) / tot


def _fits(g: Glyph, kind: str, places: list[float], weak: bool = False) -> float | None:
    """``g`` is ``len(places)`` signs of ``kind`` that touch, with the given places (y of each, staff spaces): the
    error of the fit (staff spaces), or None. ``weak``: a faint or broken print (strokes lost): no shape and stems are
    asked, the size and place are looser."""
    k = len(places)
    tol, mtol = (WEAK_TOL_SS, WEAK_TOL_SS + 0.2) if weak else (POS_TOL_SS, MULTI_TOL_SS)
    if kind == "sharp":
        (wa, wb), (ha, hb) = SHARP_W, SHARP_H
        tops = [y - SHARP_HALF for y in places]
        bots = [y + SHARP_HALF for y in places]
    else:
        (wa, wb), (ha, hb) = FLAT_W, FLAT_H
        tops = [y - FLAT_UP for y in places]
        bots = [y + 0.5 for y in places]
    if weak:
        wa, ha = 0.3, 1.0
    if not (k * wa <= g.w <= k * wb + (k - 1) * 0.5):
        return None
    if k > 1 and (g.w < k * MULTI_W[kind] or g.area > k * MULTI_AREA[kind]):  # signs that touch: wider than one sign,
        return None  # and not as much ink as note heads
    if not weak and ((k > 1 and g.stems < 0)
                     or (g.stems >= 0 and g.stems < (k - (k >= 3) if kind == "flat" else 2 * k - 1))):
        return None  # a flat has a stem, a sharp two (a glyph of several signs is measured)
    if g.run > (SIGN_RUN_SS[0] if k == 1 else SIGN_RUN_SS[1]):
        return None
    if k > 1 and g.top_w >= 0 and kind == "sharp" and min(g.top_w, g.bot_w) < MULTI_SHARP_W:
        return None  # the top of joined flats is one stem; joined sharps are wide at the top and at the bottom
    if k > 1 and kind == "sharp" and len(g.stem_x) >= 2 and g.stem_x[1] - g.stem_x[0] > SHARP_PAIR_SS:
        return None  # the two strokes of a sharp are close; the stems of joined flats are a sign apart
    if k > 1 and kind == "flat" and g.top_w >= MULTI_SHARP_TOP and (0 <= g.tall_gap < FLAT_GAP_SS or g.paired):
        return None  # (joined sharps: their strokes in close pairs, wide at the top)
    if k == 1:
        if not ha <= g.h <= hb:
            return None
        if g.top_w >= 0 and not weak:  # a flat is a stem over a bowl; a sharp is as wide at the top as at the bottom
            if kind == "flat" and not (g.top_w <= FLAT_TOP_W and g.bot_w >= FLAT_BOT_W):
                return None
            if kind == "sharp" and not (g.top_w >= 0.6 or (g.top_w >= SHARP_TOP_W and g.bot_w >= SHARP_TOP_W)):
                return None
        y = 0.5 * (g.y0 + g.y1) if kind == "sharp" else g.y1 - 0.5
        e = abs(y - places[0])
        return e if e <= tol else None
    e0, e1 = abs(g.y0 - min(tops)), abs(g.y1 - max(bots))
    return 0.5 * (e0 + e1) if e0 <= mtol and e1 <= mtol else None


def _signs(h: Hand, kind: str, shift: int, start: float, weak: bool = False) -> list[tuple[float, float, float]]:
    """The signs of an armadura of ``kind`` after ``start``: (x0, x1, fit error) of each, in order."""
    places = [0.5 * (st + shift) for st in STEPS[kind]]
    out: list[tuple[float, float, float]] = []
    last = start
    prev: tuple[Glyph, int, list[int]] | None = None  # the glyph before: its first sign, the other counts that fit it

    def fit(g: Glyph, n0: int) -> list[tuple[int, float]]:
        """The counts of signs (from sign ``n0``) that fit ``g``, the fewest first, with their errors."""
        return [(k, e) for k in range(1, 8 - n0) if (e := _fits(g, kind, places[n0:n0 + k], weak)) is not None]

    def put(g: Glyph, n0: int, k: int, e: float) -> None:
        del out[n0:]
        sure = k == 1 or g.tall == (k if kind == "flat" else 2 * k)  # (joined signs, each with its long strokes)
        out.extend((g.x0 + g.w * m / k, g.x0 + g.w * (m + 1) / k, e, sure, g.h) for m in range(k))

    todo = list(reversed(h.glyphs[h.after:]))
    while todo:
        g = todo.pop()
        if g.y1 < -0.2 or g.y0 > 4.2 or g.h < FLAT_GLYPH_H:  # outside the staff (text, a high note), a piece of a
            continue  # slur: not part of the chain
        if g.x1 <= last + 0.05:
            continue
        if g.x0 - last > (FIRST_GAP_SS if not out else SIGN_GAP_SS) or len(out) >= 7:
            break
        if weak and _is_time(g, h):  # (a faint read could take a digit for a sign)
            break
        ks = fit(g, len(out))
        if not ks and prev is not None:  # the glyph before can hold more signs (the same top and bottom): try that
            pg, n0, more = prev
            for k in more:
                alt = fit(g, n0 + k)
                if alt:
                    put(pg, n0, k, _fits(pg, kind, places[n0:n0 + k], weak))
                    ks = alt
                    break
        if ks and g.parts and max(k2 for k2, _ in ks) > 1:  # signs that touch: their parts, read one by one, can
            n_parts = _chain_parts(g.parts, kind, places, len(out), weak)  # show more of them
            if n_parts > max(k2 for k2, _ in ks):
                ks = []
        if ks:
            k, e = ks[0]
            if len(ks) > 1 and g.tall > 0:  # signs that touch: as many as their long strokes (a flat has one,
                k_t = g.tall if kind == "flat" else int(g.tall / 2 + 0.5)  # a sharp two)
                k, e = next(((k2, e2) for k2, e2 in ks if k2 == k_t), (k, e))
            k_w = min(7 - len(out), int((g.w + 0.15) / SIGN_PITCH_SS + 0.5))  # a wide glyph of many signs whose
            if kind == "sharp" and k > 1 and k_w > k and (g.w + 0.15) / SIGN_PITCH_SS - k > 1.0 \
                    and g.stems >= 2 * k_w - 1:  # (sharps that touch: top and bottom fit fewer; width and stems tell)
                k, e = k_w, POS_TOL_SS
            n0 = len(out)
            put(g, n0, k, e)
            prev = (g, n0, [k2 for k2, _ in ks[1:]])
            last = g.x1
        elif g.parts:  # signs joined by a slur: try its parts
            todo += list(reversed(g.parts))
        else:
            break
    return out


def _ink(h: Hand, g: Glyph) -> np.ndarray | None:
    """The ink (strict: the lines out) in the box of ``g``, (columns, rows), or None."""
    if not h.px:
        return None
    strict, b, s, x_ref = h.px["strict"], h.px["b"], h.px["s"], h.px["x_ref"]
    a0 = max(0, int(round(g.x0 * s + x_ref - b.xs[0])))
    a1 = min(strict.shape[0], int(round(g.x1 * s + x_ref - b.xs[0])))
    r0 = max(0, int(round(g.y0 * s + b.top)))
    r1 = min(strict.shape[1], int(round(g.y1 * s + b.top)))
    if a1 - a0 < 3 or r1 - r0 < 4:
        return None
    return strict[a0:a1, r0:r1]


def _chain_parts(parts: list[Glyph], kind: str, places: list[float], n0: int, weak: bool) -> int:
    """How many signs the parts of a glyph show, read in order (each part one sign or a few that touch)."""
    n = n0
    for q in parts:
        if q.y1 < -0.2 or q.y0 > 4.2 or q.h < FLAT_GLYPH_H:
            continue
        k = next((k for k in range(1, 8 - n) if _fits(q, kind, places[n:n + k], weak) is not None), 0)
        if not k:
            break
        n += k
    return n - n0


def _is_time(g: Glyph, h: Hand | None = None) -> bool:
    """``g`` is a time signature: two digits stacked on the middle line, a C or a cut C centred on it. With ``h`` the
    ink of the box is looked at too (see ``_time_shape``)."""
    if not (TS_W[0] <= g.w <= TS_W[1]) or g.y0 < -1.0 or g.y1 > 5.0:
        return False
    middle = abs(g.run_x - 0.5 * (g.x0 + g.x1)) <= 0.2 * g.w
    side = g.run >= 2.5 and min(g.run_x - g.x0, g.x1 - g.run_x) <= 0.12 * g.w  # a stem at the side of a note
    digits = -0.7 <= g.y0 <= 0.7 and 3.3 <= g.y1 <= 4.4 and g.area >= TS_DIGITS_AREA and not side \
        and g.area >= TS_FILL * g.w * g.h  # two digits fill the staff (a rest, a note and its flag are thinner)
    if g.run > TS_RUN_SS and not (middle and g.w <= 2.2) and not (digits and g.run <= 4.4):
        return False  # a stem (a cut C has its stroke in the middle, two digits can touch through the middle line)
    common = 0.3 <= g.y0 <= 1.4 and 2.6 <= g.y1 <= 3.8 and TS_C_MIN_W <= g.w <= 2.2 and g.area >= 0.6
    cut = g.run > TS_RUN_SS and middle and g.y0 <= 0.3 and g.y1 >= 3.7 and 1.0 <= g.w <= 2.2
    if h is None or not (digits or common or cut):
        return digits or common or cut
    shape = _time_shape(h, g)
    if shape is None:
        return digits or common or cut
    top, left, cy = shape
    if digits and TS_HALF <= top <= 1 - TS_HALF:  # ink above and below the middle line: two digits
        return True
    # a C: its back (the left third) covers most rows, its ink is centred on the middle line (an eighth rest has its
    # ink high, a flag at the left top only)
    return (common or cut) and left >= TS_C_LEFT and top <= TS_C_TOP and cy >= TS_C_CY


def _clip(h: Hand, g: Glyph, y0: float = -0.8, y1: float = 4.8) -> Glyph | None:
    """``g`` cut to the rows from ``y0`` to ``y1`` (staff spaces from the top line), measured again, or None."""
    if not h.px:
        return None
    s, b = h.px["s"], h.px["b"]
    m = _ink(h, Glyph(g.x0, g.x1, max(g.y0, y0), min(g.y1, y1)))
    if m is None or not m.any():
        return None
    cols, rows = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
    r0 = max(0, int(round(max(g.y0, y0) * s + b.top)))
    a0 = max(0, int(round(g.x0 * s + h.px["x_ref"] - b.xs[0])))
    rl = _runs(m)
    k = np.unravel_index(int(np.argmax(rl)), rl.shape)
    x = lambda c: (float(b.xs[min(len(b.xs) - 1, a0 + c)]) - h.px["x_ref"]) / s  # noqa: E731
    return Glyph(x(cols[0]), x(cols[-1]) + 1 / s, (r0 + rows[0] - b.top) / s, (r0 + rows[-1] + 1 - b.top) / s,
                 float(rl.max()) / s, x(k[0]), float(m.sum()) / (s * s))


def _time_shape(h: Hand, g: Glyph) -> tuple[float, float, float] | None:
    """(share of the ink over the middle line, share of the rows with ink in the left third, mean y of the ink)."""
    m = _ink(h, g)
    if m is None or not m.any():
        return None
    s, b = h.px["s"], h.px["b"]
    r0 = max(0, int(round(g.y0 * s + b.top)))
    ys = (np.arange(m.shape[1]) + r0 + 0.5 - b.top) / s
    rows = m.sum(axis=0).astype(float)
    tot = float(rows.sum())
    left = float(m[:max(1, m.shape[0] // 3)].any(axis=0).mean())
    return float(rows[ys < 2.0].sum()) / tot, left, float((rows * ys).sum()) / tot


def _time(h: Hand, start: float) -> Glyph | None:
    """The time signature after ``start`` (staff spaces): the glyphs (or the parts of a wide glyph) that begin in its
    first columns, taken together (a digit or a C broken in pieces)."""
    gl: list[Glyph] = []
    for g in h.glyphs[h.after:]:
        if g.x1 <= start + 0.05 or g.y1 < -0.2 or g.y0 > 4.2 or g.x0 < start - 0.3:  # (begun before: the armadura)
            continue
        if g.x0 - start > TS_GAP_SS + 2.5:
            break
        gl += [q for q in g.parts if q.x1 > start + 0.05] if g.parts and g.w > TS_W[1] else [g]
    # a glyph that reaches far over or under the staff (a tempo word over a C) is read inside the staff only
    gl = [g if -1.0 <= g.y0 and g.y1 <= 5.0 else _clip(h, g) for g in gl]
    gl = sorted((g for g in gl if g is not None and g.h >= FLAT_GLYPH_H and g.x0 >= start - 0.3),
                key=lambda g: g.x0)  # (a glyph that began before: the rest of the armadura)
    big = [g for g in gl if g.h >= 1.0 or g.area >= 0.35]  # not a speck
    if not big or big[0].x0 - start > TS_GAP_SS:
        return None
    first = big[0]
    group = [g for g in gl if g is not first and first.x0 - 0.6 <= g.x0 < first.x1 + 0.6 and g.w <= TS_W[1]]
    for u in ([first] + group, [first] + [g for g in group if g.x0 >= first.x0], [first]):  # all its pieces, or alone
        if any(g.y0 < -1.0 or g.y1 > 5.0 for g in u):
            continue
        r = max(u, key=lambda g: g.run)
        cand = Glyph(min(g.x0 for g in u), max(g.x1 for g in u), min(g.y0 for g in u), max(g.y1 for g in u), r.run,
                     r.run_x, sum(g.area for g in u))
        if _is_time(cand, h):
            return cand
    return None


def _shifts(h: Hand) -> list[int]:
    if h.clef_kind:
        return [CLEF_SHIFT[h.clef_kind]]
    return [0, 2, 1]


def analyse(ink_t: np.ndarray, mains: list[Pentagrama], x_start: float, others: list[Pentagrama] = (),
            prior: int | None = None, light_t: np.ndarray | None = None) -> Context:
    """The context zone of a línea (see the module text). ``prior``: the armadura of the línea before (sharps > 0,
    flats < 0), or None."""
    s = float(np.median([p.space for p in mains]))
    hands = []
    for p in mains:
        px: dict = {}
        hands.append(Hand(_glyphs(ink_t, p, x_start, others, px), px=px, pent=p))
    for h in hands:
        _clef(h)
    with_clef = [h for h in hands if h.clef is not None and not h.joined] or [h for h in hands if h.clef is not None]
    found = bool(with_clef)
    use = with_clef or hands
    # the armadura of each hand, for each kind (sharps, flats)
    for h in use:
        start = h.clef.x1 if h.clef is not None else 0.0
        for kind in ("sharp", "flat"):
            h.signs[kind] = max((_signs(h, kind, sh, start) for sh in _shifts(h)), key=len)
    if not found and not any(h.signs["sharp"] or h.signs["flat"] for h in use):
        return Context(x_start + FALLBACK_SS * s, 0, [], False, False)

    def count(kind: str, lists: list | None = None) -> tuple[int, int]:
        """(signs at the same x in every hand, the most signs of one hand)"""
        lists = lists if lists is not None else [h.signs[kind] for h in use]
        lo = min(len(x) for x in lists)
        hi = max(len(x) for x in lists)
        k = 0
        mid = [[0.5 * (a + b) for a, b, *_ in x] for x in lists]
        while k < lo and all(abs(m[k] - mid[0][k]) <= ALIGN_SS for m in mid):
            k += 1
        return k, hi

    light: dict[int, Hand] = {}
    faint = light_t is not None and _faint(ink_t, light_t, mains, x_start)

    def light_hand(h: Hand) -> Hand:
        """The hand cut from the light ink (``light_t``: a faint print keeps its strokes there), after its clef."""
        if light_t is None or h.pent is None:
            return h
        if id(h) not in light:
            px: dict = {}
            lh = Hand(_glyphs(light_t, h.pent, x_start, others, px), clef=h.clef, clef_kind=h.clef_kind, px=px,
                      pent=h.pent)
            start = h.clef.x1 - 0.05 if h.clef is not None else 0.0
            lh.after = next((i for i, g in enumerate(lh.glyphs) if g.x0 >= start), len(lh.glyphs))
            light[id(h)] = lh
        return light[id(h)]

    def weak_read(kind: str) -> list:
        """The signs of each hand read as a faint print (see ``_fits``), on the light ink when there is one."""
        out = []
        for h in use:
            start = h.clef.x1 if h.clef is not None else 0.0
            lh = light_hand(h)
            out.append(max((_signs(x, kind, sh, start, weak=True) for x in {id(h): h, id(lh): lh}.values()
                            for sh in _shifts(h)), key=len))
        return out

    pick = {}
    for kind, sign in (("sharp", 1), ("flat", -1)):
        lo, hi = count(kind)
        if len(use) > 1 and lo == 0 and hi == 1 and prior is None:  # a clef read wrong in the hand that reads fewer: try
            alt = [max((_signs(h, kind, sh, h.clef.x1 if h.clef is not None else 0.0) for sh in (0, 1, 2)), key=len)
                   if len(h.signs[kind]) < hi else h.signs[kind] for h in use]  # the other clefs' places
            if count(kind, alt)[0] > lo:
                for h, a in zip(use, alt):
                    h.signs[kind] = a
                lo, hi = count(kind)
        n = lo
        if len(use) > 1 and lo >= 1 and hi == lo + 1 and (prior is None or not prior) \
                and all(_run_count(h, kind) >= hi for h in use):
            n = lo = hi  # one sign more in a hand, and the others show a sign there too (broken, of another shape)
        want = abs(prior) if prior is not None and prior * sign > 0 else 0
        other = "flat" if kind == "sharp" else "sharp"
        # the faint read is for the kind of the línea before, or (no armadura before) the kind both hands began to read
        weak_ok = faint and (want > 0 or (not prior and (lo > 0 or hi >= 2) and not any(h.signs[other] for h in use)))
        weak_n = 0
        if len(use) > 1 and weak_ok and (want > lo or hi > lo):
            # fewer signs than the línea before, or the hands differ: read again as a faint print; the hands must
            # then agree, on at most the count of the línea before (or of the hand that reads more)
            weak = weak_read(kind)
            lo_w, _ = count(kind, weak)
            weak_n = min(lo_w, max(want, hi))
            if weak_n > lo:
                for h, w in zip(use, weak):
                    if len(h.signs[kind]) < weak_n <= len(w):  # (a hand that read them already keeps its read)
                        h.signs[kind] = w[:weak_n]
            else:
                weak_n = 0
        if hi >= ONE_HAND_N + 1 and lo == 0 and (prior is None or prior * sign <= 0 or abs(prior) < hi) \
                and any(_alone(h.signs[kind]) >= hi - 1 or (len(h.signs[kind]) == hi
                                                             and max(x[4] for x in h.signs[kind]) <= SIGNS_H_SS)
                        for h in use):  # (signs read for sure, or of the height of signs: not a chord of notes)
            n = hi  # four signs or more in one hand, none read in the other (joined to something there)
        elif prior is not None and prior * sign > 0 and lo < abs(prior) <= hi:
            n = abs(prior)
        elif hi >= ONE_HAND_N and lo <= hi - 2 and max(_alone(h.signs[kind]) for h in use) >= ONE_HAND_N:
            n = max(_alone(h.signs[kind]) for h in use)  # this many signs read for sure in one hand are an armadura
            # (the other hand's are broken or joined to something)
        elif len(use) == 1 and prior is not None and prior * sign > 0 and abs(prior) < n:
            n = abs(prior) if _note_after(use, kind, abs(prior)) else n
        # a last sign followed at once by a head is the accidental of the first note
        while n > 0 and n > max(want, weak_n) and _note_after(use, kind, n):
            n -= 1
        pick[kind] = max(n, weak_n)
    if pick["sharp"] and pick["flat"]:
        if prior is not None and prior < 0:
            pick["sharp"] = 0
        elif prior is not None and prior > 0:
            pick["flat"] = 0
        elif _single(use, "sharp", pick["sharp"]) >= _single(use, "flat", pick["flat"]):
            pick["flat"] = 0
        else:
            pick["sharp"] = 0
    kind = "sharp" if pick["sharp"] else "flat"
    n = pick[kind]
    key = n if kind == "sharp" else -n
    forced: list[float] = []
    agree = n > 0 and count(kind)[0] >= n and (abs(key - prior) >= 2 if prior and key * prior > 0 else True)
    held = bool(prior and key * prior > 0 and n < abs(prior) and all(_run_count(h, kind) >= abs(prior) for h in use))
    if held:  # fewer signs read than the línea before, but the run of signs after the clefs holds them all
        agree = False
    force = False
    if prior and key != prior and not agree and (held or not _sure_change(use, kind, n, prior)):
        pk = "sharp" if prior > 0 else "flat"
        if key * prior > 0:  # the same kind, a sign more or less: the línea before
            force = True
        elif key == 0:  # nothing read: the línea before when every hand shows signs of its kind (faint, broken)
            force = all(len(w) >= 1 for w in weak_read(pk))
    if force:
        # the armadura of the línea before: a read that differs from it without being sure (a sign lost in a faint
        # print, the accidental of a first note, a sign joined to something) gives way to it
        if key * prior > 0 and n == abs(prior) + 1:  # one sign more: the zone of the read is kept (a zone a sign
            forced.extend(h.signs[kind][n - 1][1] for h in use if len(h.signs[kind]) >= n)  # too long cuts nothing)
        kind, n, key = ("sharp" if prior > 0 else "flat"), abs(prior), prior
        weak = weak_read(kind) if any(len(h.signs[kind]) < n for h in use) else [[] for _ in use]
        for h, w in zip(use, weak):
            if len(h.signs[kind]) >= n:
                continue
            if len(w) >= n:
                h.signs[kind] = w[:n]
            else:
                forced.append(_extent(h, kind, n))
    # a faint print whose signs are broken in pieces too small to read: the pieces after the clefs, aligned in the
    # hands, are the armadura (its count from the línea before, or from their width)
    frag_end = None
    sure = n > 0 and count(kind)[0] >= n and all(_alone(h.signs[kind][:n]) >= n for h in use) \
        and not (prior and key * prior > 0 and n < abs(prior))  # (fewer than the línea before: look further)
    if faint and not sure and len(use) > 1 and all(h.clef is not None for h in use) \
            and not all(_time(h, h.clef.x1) is not None for h in use):
        fr = [_fragments(h) for h in use]
        if all(f is not None for f in fr) and max(f[1] for f in fr) - min(f[1] for f in fr) <= ALIGN_SS:
            read_end = max([h.signs[kind][n - 1][1] for h in use if n and len(h.signs[kind]) >= n] + forced
                           + [h.clef.x1 for h in use])
            f_end = max(f[1] for f in fr)
            if f_end > read_end + FRAG_MORE_SS:
                frag_end = f_end
                width = float(np.median([f[1] - f[0] for f in fr]))
                if prior and (n == 0 or key * prior > 0):
                    kind, n, key = ("sharp" if prior > 0 else "flat"), abs(prior), prior
                else:
                    if n == 0:  # the kind from the place of the first piece: a flat's bowl on the middle line
                        votes = [f[2] - 0.5 * CLEF_SHIFT.get(h.clef_kind, 0) for f, h in zip(fr, use) if h.clef_kind]
                        kind = "flat" if votes and float(np.median(votes)) > 1.3 else "sharp"
                    n = max(n, min(7, int((width + 0.2) / FRAG_PITCH_SS + 0.5)))
                    key = n if kind == "sharp" else -n
    # where each hand ends, then the time signature
    key_ends = [h.signs[kind][n - 1][1] for h in use if n and len(h.signs[kind]) >= n]
    exact = [h.signs[kind][n - 1][1] for h in use if n and len(h.signs[kind]) == n]
    key_end = max(key_ends, default=0.0)
    if len(key_ends) > 1 and key_end - min(key_ends) > KEY_SPREAD_SS:  # the armaduras are aligned: a hand that
        if exact and len(exact) < len(key_ends) and max(exact) > min(key_ends) + KEY_PAD_SS:  # read more signs
            key_end = max(exact)  # split a glyph wrong; one that read exactly n signs has their end
        else:  # ends much later took in a note (its sign joined to the last one)
            key_end = min(key_ends) + KEY_PAD_SS
    key_end = max([key_end] + forced + ([frag_end] if frag_end is not None else []))
    key_end, more = _more_signs(use, max([key_end] + [h.clef.x1 for h in use if h.clef is not None]))
    if more and n == 0:  # signs in the zone that no reading counted: the kind
        kind = _kind_guess(use)  # the hands read more of, or by the place of the first sign (not the línea before:
        # a new armadura after a double bar can be of the other kind)
    if more and not (prior and abs(key) >= abs(prior) and key * prior > 0):  # signs read after the armadura
        n = min(7, n + more)  # (not past the count of the línea before)
        if prior and key * prior > 0:
            n = min(n, abs(prior))
        key = n if kind == "sharp" else -n
    ends = [max(h.clef.x1 if h.clef is not None else 0.0, key_end) for h in use]  # the armaduras are aligned
    times = [_time(h, e) for h, e in zip(use, ends)]
    has_time = all(t is not None for t in times)
    if has_time and len(use) > 1:
        cx = [0.5 * (t.x0 + t.x1) for t in times]
        has_time = max(cx) - min(cx) <= ALIGN_SS
    if has_time:
        ends = [max(e, t.x1) for e, t in zip(ends, times)]
        for h, t in zip(use, times):
            h.time = t
    end = max(ends)
    return Context(x_start + (end + END_PAD_SS) * s, key, [h.clef_kind for h in hands], has_time, found, hands)


def _faint(ink_t: np.ndarray, light_t: np.ndarray, mains: list[Pentagrama], x_start: float) -> bool:
    """A faint print (an old lithograph): much of the ink near the start of the línea is light (grey) only."""
    ink = light = 0
    for p in mains:
        s = p.space
        a, b = max(0, int(x_start)), int(x_start + 15 * s)
        r0, r1 = max(0, int(np.min(p.ys[0]) - 2 * s)), int(np.max(p.ys[4]) + 2 * s)
        ink += int(ink_t[a:b, r0:r1].sum())
        light += int(light_t[a:b, r0:r1].sum())
    return ink > 0 and light >= FAINT_RATIO * ink


def _sign_like(g: Glyph) -> bool:
    """The size of one or two signs of an armadura, without a stem."""
    return 0.4 <= g.w <= MORE_W_SS and 1.2 <= g.h <= 4.6 and g.run <= MORE_RUN_SS and g.y0 >= -2.3 and g.y1 <= 5.3


def _more_signs(use: list[Hand], end: float) -> tuple[float, int]:
    """Glyphs of the size of signs that go on after ``end`` in every hand at the same x, each close to the one
    before and not followed at once by a note head: signs that a faint or broken print did not let ``_fits`` read
    (a flat whose stem is lost). Returns the new end and how many such signs."""
    more = 0
    if len(use) < 2:
        return end, more
    while True:
        if all(_time(h, end) is not None for h in use):  # a time signature (maybe in pieces) comes next
            return end, more
        nxt = []
        for h in use:
            gl = [g for g in h.glyphs[h.after:] if g.x1 > end + 0.05 and not (g.y1 < -0.2 or g.y0 > 4.2)
                  and g.h >= FLAT_GLYPH_H]
            if not gl or gl[0].x0 - end > MORE_GAP_SS or not _sign_like(gl[0]):
                return end, more
            head = [q for q in gl[1:] if q.h >= 1.2 or q.run >= 1.2]  # (a piece of a slur is not a head)
            if head and head[0].x0 - gl[0].x1 <= NOTE_GAP_SS and not _sign_like(head[0]):
                return end, more  # the accidental of the first note
            nxt.append(gl[0])
        if max(g.x0 for g in nxt) > min(g.x1 for g in nxt) or all(_is_time(g) for g in nxt):
            return end, more  # not at the same x in the hands, or a time signature
        end = max(g.x1 for g in nxt)
        if min(g.h for g in nxt) >= MORE_MIN_H_SS:  # (only glyphs of a sign's height count as signs of the key)
            more += max(1, min(int(g.w / SIGN_PITCH_SS + 0.5) for g in nxt))


def _kind_guess(use: list[Hand]) -> str:
    """Sharps or flats for signs no reading counted: the kind more of them were read as, else from the place of the
    first glyph after the clef (the first flat's bowl on the middle line, the first sharp on the top line)."""
    sharps = sum(len(h.signs.get("sharp", [])) for h in use)
    flats = sum(len(h.signs.get("flat", [])) for h in use)
    if sharps != flats:
        return "sharp" if sharps > flats else "flat"
    votes = []
    for h in use:
        start = h.clef.x1 if h.clef is not None else 0.0
        g = next((g for g in h.glyphs[h.after:] if g.x1 > start + 0.05 and g.h >= FLAT_GLYPH_H
                  and not (g.y1 < -0.2 or g.y0 > 4.2)), None)
        if g is not None:
            votes.append(0.5 * (g.y0 + g.y1) - 0.5 * CLEF_SHIFT.get(h.clef_kind, 0))
    return "flat" if votes and float(np.median(votes)) > 1.0 else "sharp"


def _sure_change(use: list[Hand], kind: str, n: int, prior: int) -> bool:
    """A key other than the línea before's is read for sure: every hand shows its ``n`` signs, each one alone or with
    all its long strokes, at the same x (a new armadura after a double bar); or no sign at all follows the clefs."""
    if n == 0:  # no armadura: nothing of the size of a sign after the clefs in any hand
        for h in use:
            start = h.clef.x1 if h.clef is not None else 0.0
            gl = [g for g in h.glyphs[h.after:] if g.x1 > start + 0.05 and not (g.y1 < -0.2 or g.y0 > 4.2)
                  and g.h >= FLAT_GLYPH_H]
            if gl and gl[0].x0 - start <= FIRST_GAP_SS and _sign_like(gl[0]) and not _is_time(gl[0], h):
                return False
        return True
    if len(use) < 2:
        return all(_alone(h.signs[kind][:n]) >= n for h in use)
    return all(len(h.signs[kind]) >= n and _alone(h.signs[kind][:n]) >= n for h in use)


def _fragments(h: Hand) -> tuple[float, float, float] | None:
    """(x0, x1, y of the middle of the first piece) of the small pieces of ink right after the clef (broken signs of a faint print): at least two, each
    smaller than a sign and without a stem, each close to the one before; or None."""
    x = h.clef.x1
    x0 = None
    k = 0
    for g in h.glyphs[h.after:]:
        if g.x1 <= x + 0.05 or g.y1 < -1.5 or g.y0 > 5.5 or g.h < 0.25:
            continue
        if g.x0 - x > (FIRST_GAP_SS if x0 is None else FRAG_GAP_SS):
            break
        if g.h > 3.6 or g.run > 2.6 or g.area > 1.2 or _is_time(g, h):
            break
        if x0 is None:
            x0, y_first = g.x0, 0.5 * (g.y0 + g.y1)
        x = max(x, g.x1)
        k += 1
    return (x0, x, y_first) if k >= 2 else None


def _run_count(h: Hand, kind: str) -> int:
    """About how many signs the run of sign-sized glyphs right after the clef holds (see ``_extent``)."""
    x = h.clef.x1 if h.clef is not None else 0.0
    count = 0
    for g in h.glyphs[h.after:]:
        if g.x1 <= x + 0.05 or g.y1 < -0.2 or g.y0 > 4.2 or g.h < FLAT_GLYPH_H:
            continue
        size = RUN_MIN_H_SS <= g.h <= 6.5 and g.run <= MORE_RUN_SS + 0.4  # (a broken sign can be small)
        if g.x0 - x > (FIRST_GAP_SS if count == 0 else SIGN_GAP_SS) or not size or _is_time(g, h):
            break
        est = max(1, int(g.w / SIGN_PITCH_SS + 0.5))
        if g.tall > 0:
            est = max(est, g.tall if kind == "flat" else int(g.tall / 2 + 0.5))
        count += est
        x = g.x1
    return count


def _extent(h: Hand, kind: str, n: int) -> float:
    """Where ``n`` signs end in a hand whose signs are not read one by one (faint, broken, joined): the glyphs of the
    size of signs after the clef, counted by their long strokes (or their width)."""
    x = h.clef.x1 if h.clef is not None else 0.0
    count = 0.0
    for g in h.glyphs[h.after:]:
        if g.x1 <= x + 0.05 or g.y1 < -0.2 or g.y0 > 4.2 or g.h < FLAT_GLYPH_H:
            continue
        size = RUN_MIN_H_SS <= g.h <= 6.5 and g.run <= MORE_RUN_SS + 0.4 and g.w <= 1.3 * (n - count) + 0.6
        if g.x0 - x > (FIRST_GAP_SS if count == 0 else SIGN_GAP_SS) or not size or _is_time(g, h):
            break
        est = max(1, int(g.w / SIGN_PITCH_SS + 0.5))
        if g.tall > 0:
            est = max(est, g.tall if kind == "flat" else int(g.tall / 2 + 0.5))
        if count + est >= n:
            return g.x0 + g.w * (n - count) / est
        count += est
        x = g.x1
    return x


def _alone(sg: list[tuple]) -> int:
    """Signs read for sure: a glyph of their own, or signs that touch with all their long strokes."""
    return sum(1 for x in sg if x[3])


def _single(use: list[Hand], kind: str, n: int) -> float:
    """How well ``n`` signs of ``kind`` are seen: a sign alone counts 1, a sign in a glyph of several 0.5 (the
    fewest of the hands)."""
    out = []
    for h in use:
        sg = h.signs[kind][:n]
        alone = _alone(sg)
        err = sum(x[2] for x in sg) / max(1, len(sg))
        out.append(alone + 0.5 * (len(sg) - alone) - 0.5 * err)  # the fit error breaks a tie
    return min(out) if out else 0.0


def _note_after(use: list[Hand], kind: str, n: int) -> bool:
    """In every hand, sign ``n`` (from 1) is followed within ``NOTE_GAP_SS`` by a glyph that is not a sign: its note."""
    for h in use:
        sg = h.signs[kind]
        if len(sg) < n:
            return False
        x1 = sg[n - 1][1]
        nxt = None
        for g in h.glyphs[h.after:]:
            if g.x0 >= x1 - 0.05 and not (g.y1 < -0.2 or g.y0 > 4.2):
                nxt = g
                break
        if nxt is None or nxt.x0 - x1 > NOTE_GAP_SS:
            return False
        if len(sg) > n and abs(sg[n][0] - nxt.x0) < 0.05:
            return False  # the next glyph is the next sign
        if _is_time(nxt):
            return False
    return True


def context_end(ink_t: np.ndarray, mains: list[Pentagrama], x_start: float, others: list[Pentagrama] = (),
                light_t: np.ndarray | None = None) -> float:
    """x (px) where the context zone of a línea ends. ``others``: every pentagrama of the page (their lines are left
    out of the glyphs). Calls for the líneas of one page, top to bottom, share the armadura of the línea before."""
    prior = _prior(ink_t)
    c = analyse(ink_t, mains, x_start, others, prior, light_t)
    if c.found:
        _Prior.key = c.key
    return c.end
