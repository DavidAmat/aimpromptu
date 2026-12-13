# Copied from aitu-backend/ocr/aitu_ocr/segment/page.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""One page: image -> pentagramas -> líneas -> context zones -> compases -> ``PageSegments`` in PDF points.

The steps are the modules of this package (each says its method): ``render`` (the image), ``staffs`` (pentagramas,
from 07), ``strokes`` (vertical strokes across each pentagrama), ``lineas`` (the systems and the roles),
``context`` (clefs, armadura and time signature: ``analyse``, given the armadura of
the línea before on the page), ``bars`` (bar lines, kinds, compases). This module adds the boxes:

* the **staff box** of a línea: from the left end of its pentagramas to the right end, from the top line of the
  highest to the bottom line of the lowest;
* the **ink box**: the staff box grown up and down over the rows with ink (in the x range of the línea, a brace
  included) until a blank stretch of ``BLANK_SS`` or half the way to the neighbour línea (the first and the last
  línea of a page stop at ``FREE_SS`` from their lines); left and right, the ink of these rows (a brace, the label
  of a variation), at most ``SIDE_SS`` out;
* a **compás box**: from its left bar line to its right one (the middle of each), over the rows of the staff box.
"""

from __future__ import annotations

import time
import traceback

import numpy as np

from aitu_backend.ocr.core.segment import bars as bars_mod
from aitu_backend.ocr.core.segment import context as context_mod
from aitu_backend.ocr.core.segment import lineas as lineas_mod
from aitu_backend.ocr.core.segment.model import Bar, Compas, Linea, PageSegments, PentagramaSeg
from aitu_backend.ocr.core.segment.render import PageImage, cached_runs, ink_level, light_level, page_image
from aitu_backend.ocr.core.segment.staffs import Pentagrama, find_pentagramas
from aitu_backend.ocr.core.segment.strokes import Stroke, find_strokes, hatching, line_continuity, refine_ends

__all__ = ["segment_image", "segment_pdf_page"]

BLANK_SS = 1.2
FREE_SS = 8.0
SIDE_SS = 6.0
MIN_CONTINUITY = 0.88  # share of the columns where the lines of a pentagrama have light ink (median of the 5)
END_BAR_SS = 1.0  # a clean stroke of one hand this close to the end of the lines is the end bar line
HANDS_X0_SS = 3.0  # the start of a hand moves to the start of the other one when closer than this
HANDS_X1_SS = 10.0  # and its end to the end of the other one
CURVE_SS = 0.15  # lines that leave the straight line between their ends by more than this get a curve


def _pent_seg(p: Pentagrama, role: str, kind: str | None, z: float) -> PentagramaSeg:
    yl = [float(p.y(k, p.x0)) / z for k in range(5)]
    yr = [float(p.y(k, p.x1)) / z for k in range(5)]
    xs = np.linspace(p.x0, p.x1, 9)
    top = np.array([p.y(0, x) for x in xs])
    bot = np.array([p.y(4, x) for x in xs])
    lin_t = np.interp(xs, [p.x0, p.x1], [top[0], top[-1]])
    lin_b = np.interp(xs, [p.x0, p.x1], [bot[0], bot[-1]])
    curve = None
    if max(np.abs(top - lin_t).max(), np.abs(bot - lin_b).max()) > CURVE_SS * p.space:
        curve = [[float(x) / z, float(t) / z, float(b) / z] for x, t, b in zip(xs, top, bot)]
    return PentagramaSeg(role, kind, p.x0 / z, p.x1 / z, yl, yr, p.space / z, p.small, curve)


def _ink_rows(ink_t: np.ndarray, xa: int, xb: int, y_from: int, y_to: int, step: int, blank: int, min_px: int) -> int:
    """From row ``y_from`` towards ``y_to`` (step -1 or +1): the last row with ink before ``blank`` empty rows."""
    w, h = ink_t.shape
    lo, hi = (y_to, y_from) if step < 0 else (y_from, y_to)
    lo, hi = max(0, lo), min(h, hi)
    if hi <= lo:
        return y_from
    rows = ink_t[max(0, xa):min(w, xb), lo:hi].sum(axis=0) >= min_px
    if step < 0:
        rows = rows[::-1]
    last = -1
    run = 0
    for k, v in enumerate(rows):
        if v:
            last, run = k, 0
        else:
            run += 1
            if run >= blank:
                break
    return y_from + step * (last + 1)


def segment_image(img: PageImage, pdf_id: str, page: int) -> tuple[PageSegments, dict]:
    """Segment a page image. Returns the result (points) and a debug dict (pixels) for the overlays."""
    z = img.zoom
    level = ink_level(img.gray)
    ps = find_pentagramas(img.gray, level, cached_runs(img.gray, level))
    out = PageSegments(pdf_id, page, img.width_pt, img.height_pt, 0.0, "no-staff", zoom=z)
    debug: dict = {"pentagramas": ps.pentagramas, "strokes": [], "bars": [], "joins": {}, "zoom": z}
    light_t = np.ascontiguousarray((img.gray < light_level(img.gray, level)).T)
    # lines of text can look like five lines (Liszt, Rhapsodies p. 3): the lines of a pentagrama have light ink
    # almost all along, the baselines of text do not; and some stroke (a clef, a stem, a bar line) crosses a
    # pentagrama, no letter crosses five lines of text
    for p in ps.pentagramas:
        refine_ends(light_t, p)
    ps.pentagramas = [p for p in ps.pentagramas if not hatching(ps.ink_t, p) and (
        line_continuity(light_t, p) >= MIN_CONTINUITY or find_strokes(ps.ink_t, ps.rl, p, ps.pentagramas, light_t))]
    debug["pentagramas"] = ps.pentagramas
    staffs = ps.pentagramas
    if not staffs:
        out.message = ",".join(ps.flags) or "no_pentagramas"
        return out, debug
    ink_t = ps.ink_t
    space = float(np.median([p.space for p in staffs if not p.small] or [p.space for p in staffs]))
    out.space = space / z
    strokes = [find_strokes(ink_t, ps.rl, p, staffs, light_t) for p in staffs]
    clean = [[st for st in sts if bars_mod.is_bar(st, p, staffs)] for sts, p in zip(strokes, staffs)]
    debug["strokes"], debug["bars"] = strokes, clean
    plans, joins = lineas_mod.group(ink_t, staffs, strokes, clean)
    debug["joins"] = joins
    # the hands of a línea start and end together: a hand whose lines were cut short (faint or broken lines, beams
    # over the line ends) takes the ends of the other; its strokes are measured again over the new stretch
    for pl in plans:
        mains = [i for i in pl.main]
        if len(mains) < 2:
            continue
        s_ = float(np.median([staffs[i].space for i in mains]))
        lined = [staffs[i].x0 for i in mains if staffs[i].left_line]
        x0 = min(lined) if lined else min(staffs[i].x0 for i in mains)
        x1 = max(staffs[i].x1 for i in mains)
        for i in mains:
            p = staffs[i]
            new0 = x0 if abs(p.x0 - x0) <= HANDS_X0_SS * s_ else p.x0
            new1 = x1 if 0 < x1 - p.x1 <= HANDS_X1_SS * s_ else p.x1
            if abs(new0 - p.x0) > 0.3 * s_ or abs(new1 - p.x1) > 0.3 * s_:
                p.x0, p.x1 = new0, new1
                strokes[i] = find_strokes(ink_t, ps.rl, p, staffs, light_t)
                clean[i] = [st for st in strokes[i] if bars_mod.is_bar(st, p, staffs)]
    tilt = lineas_mod._tilt(staffs)
    w, h = ink_t.shape

    boxes = []
    for pl in plans:
        ps_ = [staffs[i] for i in pl.staffs]
        x0 = min(p.x0 for p in ps_)
        x1 = max(p.x1 for p in ps_)
        top = min(float(np.min(p.ys[0])) for p in ps_)
        bot = max(float(np.max(p.ys[4])) for p in ps_)
        boxes.append((x0, top, x1, bot))
    out.status = "ok"
    prior: int | None = None  # the armadura of the línea before on the page (context.analyse)
    for k, (pl, (x0, top, x1, bot)) in enumerate(zip(plans, boxes)):
        main_idx = pl.main
        mains = [staffs[i] for i in main_idx]
        s = float(np.median([p.space for p in mains]))
        x_start = min(p.x0 for p in mains)
        x_end = max(p.x1 for p in mains)
        # ink box: neighbours are the líneas above and below that overlap in x
        ups = [b[3] for m, b in enumerate(boxes) if m != k and b[3] <= top and min(b[2], x1) > max(b[0], x0)]
        downs = [b[1] for m, b in enumerate(boxes) if m != k and b[1] >= bot and min(b[2], x1) > max(b[0], x0)]
        lim_up = 0.5 * (max(ups) + top) if ups else max(0.0, top - FREE_SS * s)
        lim_dn = 0.5 * (min(downs) + bot) if downs else min(float(h), bot + FREE_SS * s)
        xa, xb = int(x0 - 3 * s), int(x1 + 1 * s)
        blank = max(2, int(BLANK_SS * s))
        min_px = max(2, int(0.15 * s))
        iy0 = max(lim_up, _ink_rows(ink_t, xa, xb, int(top), int(lim_up), -1, blank, min_px))
        iy1 = min(lim_dn, _ink_rows(ink_t, xa, xb, int(bot) + 1, int(np.ceil(lim_dn)), 1, blank, min_px))
        cols = np.flatnonzero(ink_t[max(0, int(x0 - SIDE_SS * s)):min(w, int(x1 + SIDE_SS * s)), max(0, int(top)):int(bot) + 1]
                              .sum(axis=1) >= min_px)
        ix0 = max(0, int(x0 - SIDE_SS * s)) + cols[0] if len(cols) else x0
        ix1 = max(0, int(x0 - SIDE_SS * s)) + cols[-1] + 1 if len(cols) else x1
        ix0, ix1 = min(ix0, x0), max(ix1, x1)

        ctx_flag = None
        ctx = None
        try:
            ctx = context_mod.analyse(ink_t, mains, x_start, staffs, prior, light_t)
            ctx_end = ctx.end
        except Exception as e:  # noqa: BLE001 (a failure of the context zone must not lose the compases of the page)
            ctx_end, ctx_flag = x_start + 3.0 * s, f"context-error: {type(e).__name__}"
        key, clefs = None, {}
        if ctx is not None:
            if ctx.found or ctx.key:
                key = int(ctx.key)
            if ctx.found:
                prior = key  # the armadura of the línea before, for the next línea of the page
            clefs = {i: (c or None) for i, c in zip(main_idx, ctx.clefs)}
        line = bars_mod.line_bars(ink_t, mains, [strokes[i] for i in main_idx], staffs, tilt)
        # the end bar line: a clean stroke of one hand at the end of the lines is enough (the other part is faint or
        # broken), and so is the bar line that closes the lines (strokes.refine_ends)
        if not any(t[0].x >= x_end - END_BAR_SS * s for t in line):
            ends = [st for i in main_idx for st in strokes[i] if st.x >= x_end - END_BAR_SS * s and bars_mod.is_bar(st, staffs[i], staffs)]
            if ends:
                st = max(ends, key=lambda q: q.x)
                line.append(tuple(st for _ in mains))
            elif any(staffs[i].right_line for i in main_idx):
                st = Stroke(x_end - 2.0, x_end, 0.0, 0.0, mains[0].top, mains[-1].bottom, False, False, 1.0)
                line.append(tuple(st for _ in mains))
        comps = bars_mod.compases(ink_t, mains, line, ctx_end, x_start, x_end,
                                  start_line=any(staffs[i].left_line for i in main_idx))
        ln = Linea(k + 1, None, pl.system, (x0 / z, top / z, x1 / z, bot / z), (ix0 / z, iy0 / z, ix1 / z, iy1 / z),
                   (x_start / z, top / z, min(ctx_end, x_end) / z, bot / z), joined_by=pl.joined_by,
                   key=key, clefs=[clefs.get(i) for i in pl.staffs], time_sig=bool(ctx and ctx.time))
        for i in pl.staffs:
            ln.pentagramas.append(_pent_seg(staffs[i], pl.roles[i], pl.kinds.get(i), z))
        for n, c in enumerate(comps, 1):
            lb = Bar(c.x0 / z, c.left_kind, (c.left.x0 if c.left else c.x0) / z, (c.left.x1 if c.left else c.x0) / z,
                     bool(c.left and c.left.joined))
            rb = Bar(c.x1 / z, c.right_kind, (c.right.x0 if c.right else c.x1) / z, (c.right.x1 if c.right else c.x1) / z,
                     bool(c.right and c.right.joined))
            ln.compases.append(Compas(n, None, (c.x0 / z, top / z, c.x1 / z, bot / z), lb, rb, c.cont_prev, c.cont_next))
        if len(line) == 0:
            ln.flags.append("no-bar-lines")
        if ctx_flag:
            ln.flags.append(ctx_flag)
        out.lineas.append(ln)
    # a línea that ends without a bar line goes on in the next línea of the page; a page in columns prints incipits
    # (an index): each one stands alone
    if any(pl.column for pl in plans):
        for ln in out.lineas:
            for c in ln.compases:
                c.cont_prev = c.cont_next = False
    for a, b in zip(out.lineas, out.lineas[1:]):
        if a.compases and a.compases[-1].cont_next and b.compases:
            b.compases[0].cont_prev = True
    return out, debug


def segment_pdf_page(pdf: str, pdf_id: str, page: int) -> tuple[PageSegments, dict, PageImage | None]:
    """Render and segment page ``page`` (from 1). Never raises: an exception gives status ``error``."""
    t0 = time.perf_counter()
    img = None
    try:
        img = page_image(pdf, page - 1)
        seg, debug = segment_image(img, pdf_id, page)
    except Exception as e:  # noqa: BLE001 (the CLI goes on with the next page)
        seg = PageSegments(pdf_id, page, img.width_pt if img else 0.0, img.height_pt if img else 0.0, 0.0, "error",
                           f"{type(e).__name__}: {e} | {traceback.format_exc(limit=3)[-400:]}")
        debug = {}
    seg.seconds = time.perf_counter() - t0
    return seg, debug, img
