"""Layout signals of a page and of a book: the evidence that a new work starts at a línea (implementation 09, 3.2).

Everything is computed by code from the page segmenter (``aitu_backend.ocr.core.segment``) and the grey image it
draws; nothing here reads text. Coordinates are PDF points of the page as displayed (origin top left), as the
segmenter; ``*_ss`` values are in staff spaces.

Per línea (``LineaSignal``), what happens just before it:

* ``prev_bar``: the kind of the last bar of the línea before (``final``, ``double``, ``repeat-end``, ``normal``,
  ``none``, ...: the kinds of the segmenter), ``prev_open``: that línea ended in the middle of a compás
  (``cont_next``); both come from the page before for the first línea of a page (book pass);
* ``prev_width_ratio``: the staff width of the línea before against the typical one of the book (short: under 0.8);
* ``gap_ss`` / ``staff_gap_ss``: the blank gap above (ink to ink) and the distance between the staves, in staff
  spaces; ``gap_rel`` against the typical one of the book (the first línea of a page against the typical top gap);
* ``indent_ss``: the left end of the staff against the other líneas of the page, ``indent_book_ss`` against the
  book (same page parity);
* ``n_staffs`` and ``staffs_changed``, ``key`` / ``key_changed``, ``time_sig`` (a time signature in the context
  zone of this línea: the first línea of a piece has one, the next ones do not);
* ``first_on_page`` and ``pages_between`` (pages without staves, title or text, between this música and the
  previous one);
* ``text``: the text boxes above it (``TextBox``).

Text boxes are lines of text-like ink found in the blank space above each línea (and on a page without staves, the
whole page), by classical CV on the page image: binarize, connected components away from the staves, group into
lines. ``recurring`` marks the boxes that sit at the same place on many pages (running heads, page numbers).
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

from aitu_backend.ocr.core.pdfs import PARTITURAS, pdf_id as _pdf_id
from aitu_backend.ocr.core.segment.model import PageSegments
from aitu_backend.ocr.core.segment.page import segment_pdf_page
from aitu_backend.ocr.core.segment.render import ink_level, open_doc, render

__all__ = ["VERSION", "TextBox", "LineaSignal", "PageSignals", "BookSignals", "page_signals", "book_signals",
           "finish_book", "resolve_pdf"]

VERSION = "sig-1"

MIN_COMP_SS = 0.45  # smallest text line height, staff spaces
FALLBACK_SPACE_FRAC = 0.008  # a page without staves: staff space ~ 0.8 % of the page width
TEXT_SPACE_PX = 11.0  # px per staff space of the image text is found on (as the segmenter's)
INK_NEAR_SS = 3.5  # a box in the ink box of a línea is an ink-region mark (tempo word, dynamics) only this close to the staff
MARGIN_TOP = 0.10  # a box above 10 % of the page height is in the top margin
MARGIN_BOTTOM = 0.92


def _r(v: float, n: int = 1) -> float:
    return round(float(v), n)


def resolve_pdf(pdf: str | Path) -> tuple[str, str]:
    """(path, pdf_id) of a PDF given as a path (absolute, or relative to the library) or a library path."""
    p = Path(str(pdf))
    if not p.is_absolute() and not p.exists():
        p = PARTITURAS / p
    p = p.resolve() if p.exists() else p
    try:
        return str(p), _pdf_id(p)
    except ValueError:
        return str(p), p.stem.lower()


# --------------------------------------------------------------------------------------------------------------------
# data


@dataclass
class TextBox:
    box: list[float]  # x0, y0, x1, y1 (points)
    h: float  # height of the line (points)
    h_ss: float | None  # in staff spaces of the page (the book's when the page has none)
    align: str  # center, left, right, full (against the printed area of the page)
    n_comp: int  # connected components (letters) in the box
    density: float  # share of the box that is ink
    region: str  # gap (blank space above a línea), ink (in the ink box of the línea, above its staff), below (under
    #   the last línea of the page), page (a page without staves)
    linea: int = 0  # the línea it is above (0: below / page)
    near_ss: float | None = None  # distance from the bottom of the box to the top staff line of its línea
    margin: str = ""  # top or bottom when the box is in the outer margin of the page
    base: float = 1.0  # share of the components on one baseline (text ~1, scattered notes and fingerings low)
    recurring: bool = False  # the same place and size on many pages of the book (running head, page number)

    def to_json(self) -> dict:
        d = {"box": [_r(v) for v in self.box], "h": _r(self.h), "h_ss": None if self.h_ss is None else _r(self.h_ss, 2),
             "align": self.align, "n_comp": self.n_comp, "density": _r(self.density, 2), "region": self.region,
             "linea": self.linea, "near_ss": None if self.near_ss is None else _r(self.near_ss, 1)}
        if self.margin:
            d["margin"] = self.margin
        d["base"] = _r(self.base, 2)
        if self.recurring:
            d["recurring"] = True
        return d

    @classmethod
    def from_json(cls, d: dict) -> "TextBox":
        return cls(list(d["box"]), d["h"], d.get("h_ss"), d["align"], d["n_comp"], d["density"], d["region"],
                   d.get("linea", 0), d.get("near_ss"), d.get("margin", ""), d.get("base", 1.0), d.get("recurring", False))


@dataclass
class LineaSignal:
    page: int
    linea: int  # the segmenter's Linea.index (from 1)
    first_on_page: bool
    n_staffs: int
    x0: float  # staff left end, points
    x1: float
    top: float  # top staff line y
    key: int | None
    time_sig: bool
    prev_bar: str | None  # kind of the last bar of the línea before; None: no línea before (start of the book) or unknown
    prev_open: bool  # the línea before ended without a bar line (the compás goes on here)
    prev_width: float | None  # staff width of the línea before, points
    prev_width_ratio: float | None  # against the typical staff width of the book (book pass; page median before)
    prev_short: bool  # prev_width_ratio < 0.8
    gap_ss: float  # blank gap above (ink bottom of the línea before, or the page top, to the ink top)
    staff_gap_ss: float  # from the staff of the línea before (or the page top) to the top staff line
    gap_rel: float | None  # staff_gap_ss against the typical one (first línea of a page: the typical top gap)
    indent_ss: float | None  # staff x0 against the median of the other líneas of the page
    indent_book_ss: float | None  # against the median of the book (pages of the same parity)
    staffs_changed: bool  # the number of staffs differs from the línea before (page before for the first línea)
    key_changed: bool
    pages_between: int = 0  # pages without staves between the previous música and this page (first línea of a page)
    text: list[TextBox] = field(default_factory=list)  # the boxes above this línea
    text_max_h_ss: float = 0.0  # the largest text height above this línea, staff spaces (recurring boxes left out)
    text_n: int = 0  # boxes above, recurring ones left out
    # internal, for the book pass
    _bar: str = ""  # kind of the last bar of this línea
    _open: bool = False

    def to_json(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if not k.startswith("_") and k != "text"}
        for k in ("x0", "x1", "top", "prev_width"):
            if d[k] is not None:
                d[k] = _r(d[k])
        for k in ("gap_ss", "staff_gap_ss", "indent_ss", "indent_book_ss", "text_max_h_ss"):
            if d[k] is not None:
                d[k] = _r(d[k], 1)
        for k in ("gap_rel", "prev_width_ratio"):
            if d[k] is not None:
                d[k] = _r(d[k], 2)
        d["last_bar"], d["open_end"] = self._bar, self._open
        d["text"] = [t.to_json() for t in self.text]
        return d

    @classmethod
    def from_json(cls, d: dict) -> "LineaSignal":
        d = dict(d)
        text = [TextBox.from_json(t) for t in d.pop("text", [])]
        bar, op = d.pop("last_bar", ""), d.pop("open_end", False)
        o = cls(**d)
        o.text, o._bar, o._open = text, bar, op
        return o


@dataclass
class PageSignals:
    pdf_id: str
    page: int
    width: float
    height: float
    space: float  # staff space of the page, points (0: no staves)
    status: str  # the segmenter's: ok, no-staff, error
    n_lineas: int = 0
    no_staff: bool = False  # title, text, contents or blank page
    top_gap_ss: float | None = None  # from the page top to the first staff line
    bottom_gap_ss: float | None = None  # from the last staff line to the page bottom
    ink_frac: float = 0.0  # share of the page that is ink (blank page: ~0)
    content: list[float] = field(default_factory=list)  # printed area: x0, x1 of the staves (or the text), points
    last_bar: str = ""  # kind of the last bar of the last línea
    last_open: bool = False
    lineas: list[LineaSignal] = field(default_factory=list)
    texts: list[TextBox] = field(default_factory=list)  # boxes not above a línea: below the last one, or a page without staves
    seconds: float = 0.0  # this module's time on the page (text boxes and signals, not the segmentation)
    version: str = VERSION

    def all_texts(self) -> list[TextBox]:
        return [t for ln in self.lineas for t in ln.text] + self.texts

    def to_json(self) -> dict:
        d = {"version": self.version, "pdf_id": self.pdf_id, "page": self.page, "size": [_r(self.width), _r(self.height)],
             "space": _r(self.space, 2), "status": self.status, "n_lineas": self.n_lineas, "no_staff": self.no_staff,
             "top_gap_ss": None if self.top_gap_ss is None else _r(self.top_gap_ss, 1),
             "bottom_gap_ss": None if self.bottom_gap_ss is None else _r(self.bottom_gap_ss, 1),
             "ink_frac": _r(self.ink_frac, 4), "content": [_r(v) for v in self.content], "last_bar": self.last_bar,
             "last_open": self.last_open, "seconds": _r(self.seconds, 4),
             "lineas": [ln.to_json() for ln in self.lineas], "texts": [t.to_json() for t in self.texts]}
        return d

    @classmethod
    def from_json(cls, d: dict) -> "PageSignals":
        return cls(d["pdf_id"], d["page"], d["size"][0], d["size"][1], d["space"], d["status"], d["n_lineas"],
                   d["no_staff"], d.get("top_gap_ss"), d.get("bottom_gap_ss"), d.get("ink_frac", 0.0), d.get("content", []),
                   d.get("last_bar", ""), d.get("last_open", False), [LineaSignal.from_json(x) for x in d["lineas"]],
                   [TextBox.from_json(t) for t in d["texts"]], d.get("seconds", 0.0), d.get("version", VERSION))


@dataclass
class BookSignals:
    pdf: str
    pdf_id: str
    n_pages: int  # pages of the PDF
    typical: dict  # space, staff width, top gap, between gap, x0 by parity (points / staff spaces)
    pages: list[PageSignals]
    timing: dict = field(default_factory=dict)
    version: str = VERSION

    def page(self, n: int) -> PageSignals | None:
        return next((p for p in self.pages if p.page == n), None)

    def to_json(self) -> dict:
        return {"version": self.version, "pdf": self.pdf, "pdf_id": self.pdf_id, "n_pages": self.n_pages,
                "typical": self.typical, "timing": self.timing, "pages": [p.to_json() for p in self.pages]}

    @classmethod
    def from_json(cls, d: dict) -> "BookSignals":
        return cls(d["pdf"], d["pdf_id"], d["n_pages"], d["typical"], [PageSignals.from_json(p) for p in d["pages"]],
                   d.get("timing", {}), d.get("version", VERSION))

    def dumps(self, indent: int | None = None) -> str:
        return json.dumps(self.to_json(), indent=indent, ensure_ascii=False)


# --------------------------------------------------------------------------------------------------------------------
# text boxes


def _merge_lines(boxes: list[list[float]]) -> list[list[float]]:
    """Merge boxes that are one text line: they overlap vertically and the gap between them is short (pairwise, then
    the connected groups). A box is [x0, y0, x1, y1]."""
    if len(boxes) < 2:
        return [list(b) for b in boxes]
    a = np.asarray(boxes, dtype=float)
    h = a[:, 3] - a[:, 1]
    hmax = np.maximum(h[:, None], h[None, :])
    hmin = np.minimum(h[:, None], h[None, :])
    v = np.minimum(a[:, 3][:, None], a[:, 3][None, :]) - np.maximum(a[:, 1][:, None], a[:, 1][None, :])
    gap = np.maximum(a[:, 0][:, None], a[:, 0][None, :]) - np.minimum(a[:, 2][:, None], a[:, 2][None, :])
    ok = (v >= 0.55 * hmin) & (gap <= 1.2 * hmax) & (hmax <= 3.0 * hmin)
    n, lab = connected_components(csr_matrix(ok), directed=False)
    out = []
    for k in range(n):
        g = a[lab == k]
        out.append([g[:, 0].min(), g[:, 1].min(), g[:, 2].max(), g[:, 3].max()])
    return out


def _has_stem(sub: np.ndarray, ss: float) -> bool:
    """The component (a boolean image) has a vertical stroke at least 1.8 staff spaces long and at most 0.3 wide."""
    run = np.zeros(sub.shape[1], dtype=np.int32)
    best = np.zeros(sub.shape[1], dtype=np.int32)
    for row in sub:
        run = (run + 1) * row
        np.maximum(best, run, out=best)
    cols = best >= 1.8 * ss
    if not cols.any():
        return False
    # widths of the groups of adjacent long columns
    d = np.diff(np.concatenate(([0], cols.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return bool(((ends - starts) <= max(2.0, 0.3 * ss)).any())


def find_text(gray: np.ndarray, level: int, ss_px: float, y0: int, y1: int, attach_y: float | None = None,
              x0: int = 0, x1: int | None = None, min_h_ss: float = MIN_COMP_SS, ink_top: float | None = None
              ) -> list[dict]:
    """Text-like lines in the rows ``y0:y1`` of a grey page image: boxes in pixels of the image with their size and
    their ink. ``attach_y``: the row of the top staff line of the línea below; ink that reaches it (stems, slurs, notes)
    is music, not text. ``ink_top``: the first row of the ink box of that línea: below it, wide thin strokes (beams,
    hairpins, 8va lines) are not text either."""
    h_img, w_img = gray.shape
    x1 = w_img if x1 is None else x1
    y0, y1 = max(0, int(y0)), min(h_img, int(y1))
    if y1 - y0 < max(3, 0.4 * ss_px):
        return []
    band = gray[y0:y1, x0:x1]
    ink = (band < level).astype(np.uint8)
    edge = max(1, int(0.012 * w_img))
    ink[:, :max(0, edge - x0)] = 0
    ink[:, max(0, w_img - edge - x0):] = 0
    if y0 == 0:
        ink[:max(1, int(0.004 * h_img))] = 0
    if y1 == h_img:
        ink[-max(1, int(0.004 * h_img)):] = 0
    n, lab, st, cen = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if n <= 1:
        return []
    ss = ss_px
    x, y, w, h, a = st[1:, 0], st[1:, 1], st[1:, 2], st[1:, 3], st[1:, 4]
    keep = a >= max(3.0, 0.03 * ss * ss)
    keep &= ~((h < 0.25 * ss) & (w > 3 * ss))  # rules and staff-line remnants
    keep &= ~((w < 0.25 * ss) & (h > 2.5 * ss))  # stems, bar lines, margins
    keep &= ~((h < 0.6 * ss) & (w > 20 * ss))
    keep &= ~((h > 14 * ss) | (w > 45 * ss))  # ornaments, scan borders, braces
    keep &= ~((h < 3.0 * ss) & (w > 3.5 * ss) & (a < 0.3 * w * h))  # slurs, ties, hairpins
    keep &= ~((w < 2.5 * ss) & (h > 6 * ss))  # braces, brackets
    if ink_top is not None:
        keep &= ~((y + h + y0 > ink_top) & (w > 3 * h) & (w > 4 * ss))  # beams, hairpins, 8va lines
    if attach_y is not None:
        keep &= (y + h + y0) < attach_y - 0.35 * ss  # reaches the staff: music
    if ink_top is not None:  # a thin vertical stroke long enough to be a stem: notes with their beams, not letters
        for k in np.flatnonzero(keep & (y + h + y0 > ink_top) & (h >= 1.8 * ss)):
            if _has_stem(lab[y[k]:y[k] + h[k], x[k]:x[k] + w[k]] == k + 1, ss):
                keep[k] = False
    if not keep.any():
        return []
    lut = np.zeros(n, dtype=np.uint8)
    lut[1:][keep] = 1
    kept = lut[lab]
    kx = max(3, int(0.9 * ss))
    dil = cv2.dilate(kept, np.ones((3, kx), np.uint8))
    n2, _, st2, _ = cv2.connectedComponentsWithStats(dil, connectivity=8)
    cx, cy = cen[1:, 0][keep], cen[1:, 1][keep]
    cb = (y + h)[keep].astype(float)  # bottoms of the kept components
    raw = []
    for k in range(1, n2):
        bx, by, bw, bh = st2[k, :4]
        # the dilation grew the box by the kernel: take the box of the ink itself
        sub = kept[by:by + bh, bx:bx + bw]
        cols = np.flatnonzero(sub.any(axis=0))
        rows = np.flatnonzero(sub.any(axis=1))
        if not len(cols):
            continue
        raw.append([bx + cols[0], by + rows[0], bx + cols[-1] + 1, by + rows[-1] + 1])
    merged = _merge_lines(raw)
    out = []
    for b in merged:
        bx0, by0, bx1, by1 = (int(v) for v in b)
        bw, bh = bx1 - bx0, by1 - by0
        if bh < min_h_ss * ss or bw < 0.3 * ss:
            continue
        inside = (cx >= bx0) & (cx < bx1) & (cy >= by0) & (cy < by1)
        nc = int(inside.sum())
        base = 1.0
        if nc >= 2:  # letters stand on one baseline, notes and fingerings do not
            bb = cb[inside] + y0
            base = float((np.abs(bb - np.median(bb)) <= 0.2 * bh + 1).mean())
        dens = float(kept[by0:by1, bx0:bx1].sum()) / max(1, bw * bh)
        if nc < 2 and bh < 1.3 * ss:
            continue  # a lone mark (a fingering, a dot)
        if nc < 4 and bh < 0.8 * ss:
            continue  # specks, scan noise
        if dens > 0.8 and nc < 3:
            continue
        if dens < 0.12 and nc <= 4:
            continue  # a slur with a mark
        if bw > 6 * bh and nc > 2.2 * bw / bh and dens < 0.14:
            continue  # a dashed line or a string of beams (an 8va line), not letters
        if nc > 30 and dens < 0.10:
            continue
        out.append({"box": [bx0 + x0, by0 + y0, bx1 + x0, by1 + y0], "n_comp": nc, "density": dens, "base": base})
    return out


def _align(x0: float, x1: float, content: tuple[float, float]) -> str:
    cl, cr = content
    cw = max(1.0, cr - cl)
    if (x1 - x0) >= 0.75 * cw:
        return "full"
    fx = ((x0 + x1) / 2 - cl) / cw
    return "center" if 0.40 <= fx <= 0.60 else ("left" if fx < 0.40 else "right")


# --------------------------------------------------------------------------------------------------------------------
# page


def _last_bar(seg_line) -> tuple[str, bool]:
    if not seg_line.compases:
        return "none", False
    c = seg_line.compases[-1]
    return c.right.kind, bool(c.cont_next)


def page_signals(pdf: str | Path, page: int, seg: PageSegments | None = None, image: np.ndarray | None = None,
                 zoom: float | None = None, space_hint: float | None = None) -> PageSignals:
    """The signals of page ``page`` (from 1) of a PDF (a path, or relative to the library). ``seg``: its segments
    (else the page is segmented here). The text is found on a render of the page of ``TEXT_SPACE_PX`` pixels a staff space,
    drawn here whether the segments were just computed or came from the cache, so that the same PDF gives the same signals
    (the segmenter's own image has another scale: the text boxes, and the starts that follow from them, would depend on the
    cache). ``image`` / ``zoom``: a grey image of the page and its pixels per point, when the caller has one. ``space_hint``:
    the staff space (points) of the book, for a page without staves."""
    path, pid = resolve_pdf(pdf)
    gray = image
    if seg is None:
        seg, _, _img = segment_pdf_page(path, pid, page)
        seg = PageSegments.from_json(seg.to_json())  # as the cache keeps it (rounded): a page segmented now and one read back are alike
    t0 = time.perf_counter()
    if gray is None or not zoom:
        doc = open_doc(path)
        w_pt = seg.width or doc[page - 1].rect.width
        zoom = (TEXT_SPACE_PX / seg.space) if seg.space > 0 else 1500.0 / w_pt
        gray = render(doc, page - 1, zoom)
    W, H = seg.width or gray.shape[1] / zoom, seg.height or gray.shape[0] / zoom
    space = seg.space if seg.space > 0 else 0.0
    sp_use = space or space_hint or FALLBACK_SPACE_FRAC * W
    ss_px = sp_use * zoom
    level = ink_level(gray)
    paper = int(np.median(gray[::7, ::7]))
    if paper < 215:  # a grey or coloured page (a cover): ink is darker than the paper by a good margin
        level = min(level, int(paper * 0.62))
    ps = PageSignals(pid, page, W, H, space, seg.status, len(seg.lineas), no_staff=not seg.lineas)
    ps.ink_frac = float((gray < level).mean())
    lineas = sorted(seg.lineas, key=lambda ln: ln.box[1])
    if lineas:
        ps.content = [min(ln.box[0] for ln in lineas), max(ln.box[2] for ln in lineas)]
    else:
        ps.content = [0.08 * W, 0.92 * W]
    content = (ps.content[0], ps.content[1])

    def boxes_in(y0_pt: float, y1_pt: float, region: str, linea: int, ln=None, x_pt: tuple[float, float] | None = None,
                 min_h: float = MIN_COMP_SS) -> list[TextBox]:
        above = ln is not None and region == "gap"
        found = find_text(gray, level, ss_px, y0_pt * zoom, y1_pt * zoom, attach_y=ln.box[1] * zoom if above else None,
                          x0=int(x_pt[0] * zoom) if x_pt else 0, x1=int(x_pt[1] * zoom) if x_pt else None, min_h_ss=min_h,
                          ink_top=ln.ink[1] * zoom if above else None)
        res = []
        for f in found:
            b = [v / zoom for v in f["box"]]
            hh = b[3] - b[1]
            reg = region
            in_ink_zone = above and b[3] > ln.ink[1] + 0.5 * sp_use
            if in_ink_zone:
                if f["n_comp"] < 2 or f["base"] < 0.75 or (f["n_comp"] < 4 and f["base"] < 0.99):
                    continue
                # text well clear of this staff is heading space even when the ink box of the línea (which grew to take it in)
                # reaches it: a title at a tight mid-page start. Tempo words and dynamics sit close to the staff.
                reg = "ink" if (ln.box[1] - b[3]) / sp_use < INK_NEAR_SS else region
            elif f["base"] < 0.45:
                continue
            tb = TextBox(b, hh, hh / space if space else (hh / space_hint if space_hint else None),
                         _align(b[0], b[2], content), f["n_comp"], f["density"], reg, linea,
                         ((ln.box[1] - b[3]) / sp_use) if above else None)
            tb.base = f["base"]
            if b[3] <= MARGIN_TOP * H:
                tb.margin = "top"
            elif b[1] >= MARGIN_BOTTOM * H:
                tb.margin = "bottom"
            res.append(tb)
        res.sort(key=lambda t: (t.box[1], t.box[0]))
        return res

    if not lineas:
        ps.texts = boxes_in(0.0, H, "page", 0)
        ps.seconds = time.perf_counter() - t0
        return ps
    ps.top_gap_ss = lineas[0].box[1] / sp_use
    ps.bottom_gap_ss = (H - lineas[-1].box[3]) / sp_use
    prev = None
    prev_bar, prev_open = "", False
    for k, ln in enumerate(lineas):
        first = prev is None
        sp = ln.pentagramas[0].space if ln.pentagramas else sp_use
        sp = space or sp
        y_from = 0.0 if first else prev.ink[3]
        gap = (ln.ink[1] - y_from) / sp
        staff_gap = (ln.box[1] - (0.0 if first else prev.box[3])) / sp
        bar, op = _last_bar(ln)
        n_staffs = len(ln.pentagramas)
        sig = LineaSignal(
            page, ln.index, first, n_staffs, ln.box[0], ln.box[2], ln.box[1], ln.key, bool(ln.time_sig),
            None if first else prev_bar, False if first else prev_open,
            None if first else prev.box[2] - prev.box[0], None, False, max(gap, 0.0), staff_gap, None, None, None,
            False if first else n_staffs != len(prev.pentagramas),
            False if first else (ln.key is not None and prev.key is not None and ln.key != prev.key))
        sig._bar, sig._open = bar, op
        sig.text = boxes_in(y_from, ln.box[1], "gap", ln.index, ln)
        # the label at the left of the staff (a variation, the number of a piece): only where there is room for it
        room = ln.box[0] - 0.012 * W - 0.4 * sp_use
        if room >= 4 * sp_use:
            side = boxes_in(ln.box[1] - 1.0 * sp_use, ln.box[3] + 1.0 * sp_use, "side", ln.index, ln,
                            x_pt=(0.0, ln.box[0] - 0.3 * sp_use), min_h=1.3)
            # (pieces of a brace or bracket cut by the staff are tall and narrow; a number or a label is not)
            sig.text += [t for t in side if t.h <= 2.5 * (t.box[2] - t.box[0]) or t.h < 3.0 * sp_use]
        ps.lineas.append(sig)
        prev, prev_bar, prev_open = ln, bar, op
    ps.last_bar, ps.last_open = prev_bar, prev_open
    ps.texts = boxes_in(lineas[-1].ink[3], H, "below", 0)
    # page-level references: the typical staff width and left end of this page
    widths = [ln.box[2] - ln.box[0] for ln in lineas]
    med_w = float(np.median(widths))
    for sig, ln in zip(ps.lineas, lineas):
        others = [o.box[0] for o in lineas if o is not ln]
        if len(others) >= 2:
            sig.indent_ss = (ln.box[0] - float(np.median(others))) / (space or sp_use)
        if sig.prev_width is not None:
            sig.prev_width_ratio = sig.prev_width / med_w if med_w else None
            sig.prev_short = bool(sig.prev_width_ratio is not None and sig.prev_width_ratio < 0.8)
        sig.text_n = len(sig.text)
        sig.text_max_h_ss = max([t.h_ss or 0.0 for t in sig.text], default=0.0)
    ps.seconds = time.perf_counter() - t0
    return ps


# --------------------------------------------------------------------------------------------------------------------
# book


def _mark_recurring(pages: list[PageSignals]) -> None:
    """Mark the boxes that sit at the same place with the same size on many pages of the same parity."""
    rows = []
    owners = []
    for p in pages:
        for t in p.all_texts():
            rows.append((p.page, p.page % 2, (t.box[1] + t.box[3]) / 2, t.h, t.box[0], t.box[2], p.width))
            owners.append(t)
    if len(rows) < 3:
        return
    a = np.array(rows, dtype=float)
    pg, par, yc, h, x0, x1, W = (a[:, i] for i in range(7))
    xc = (x0 + x1) / 2
    n_par = {0: int((np.array([p.page % 2 for p in pages]) == 0).sum()), 1: int((np.array([p.page % 2 for p in pages]) == 1).sum())}
    tol = 0.03 * W
    M = ((par[:, None] == par[None, :]) & (pg[:, None] != pg[None, :])
         & (np.abs(yc[:, None] - yc[None, :]) <= 0.3 * np.maximum(h[:, None], h[None, :]) + 0.5)
         & (np.minimum(h[:, None], h[None, :]) >= 0.6 * np.maximum(h[:, None], h[None, :]))
         & ((np.abs(x0[:, None] - x0[None, :]) <= tol[:, None]) | (np.abs(x1[:, None] - x1[None, :]) <= tol[:, None])
            | (np.abs(xc[:, None] - xc[None, :]) <= tol[:, None])))
    for i, t in enumerate(owners):
        cnt = len(set(pg[M[i]].tolist()))
        share = 0.15 if t.margin else 0.30
        need = max(2, int(np.ceil(share * n_par[int(par[i])])))
        t.recurring = cnt >= need


def finish_book(pages: list[PageSignals]) -> dict:
    """The book pass: chain the first línea of each page to the last one before, the typical values of the book,
    the ratios against them and the recurring text boxes. Returns the typical values."""
    pages = sorted(pages, key=lambda p: p.page)
    spaces = [p.space for p in pages if p.space > 0]
    space = float(statistics.median(spaces)) if spaces else 0.0
    widths, gaps, top_gaps = [], [], []
    x0_par: dict[int, list[float]] = {0: [], 1: []}
    for p in pages:
        for k, ln in enumerate(p.lineas):
            if ln._bar not in ("final", "double"):
                widths.append(ln.x1 - ln.x0)
            (top_gaps if ln.first_on_page else gaps).append(ln.staff_gap_ss)
            x0_par[p.page % 2].append(ln.x0)
    typ_w = float(np.median(widths)) if widths else 0.0
    typ_gap = float(np.median(gaps)) if gaps else 0.0
    typ_top = float(np.median(top_gaps)) if top_gaps else 0.0
    ref_x0 = {par: (float(np.median(v)) if v else None) for par, v in x0_par.items()}
    for par in (0, 1):  # a parity with no líneas takes the other
        if ref_x0[par] is None:
            ref_x0[par] = ref_x0[1 - par]
    last: tuple[PageSignals, LineaSignal] | None = None
    last_page = 0
    for p in pages:
        sp = p.space or space or FALLBACK_SPACE_FRAC * p.width
        for ln in p.lineas:
            if ln.first_on_page:
                if last is not None:
                    lp, ll = last
                    ln.prev_bar, ln.prev_open = ll._bar, ll._open
                    ln.prev_width = ll.x1 - ll.x0
                    ln.staffs_changed = ln.n_staffs != ll.n_staffs
                    ln.key_changed = bool(ln.key is not None and ll.key is not None and ln.key != ll.key)
                    ln.pages_between = max(0, p.page - lp.page - 1)
                else:
                    ln.prev_bar, ln.prev_open, ln.prev_width = None, False, None
                    ln.pages_between = p.page - 1
            if ln.prev_width is not None and typ_w:
                ln.prev_width_ratio = ln.prev_width / typ_w
                ln.prev_short = ln.prev_width_ratio < 0.8
            ref = typ_top if ln.first_on_page else typ_gap
            ln.gap_rel = ln.staff_gap_ss / ref if ref else None
            if ref_x0.get(p.page % 2) is not None:
                ln.indent_book_ss = (ln.x0 - ref_x0[p.page % 2]) / sp
            for t in ln.text:
                if t.h_ss is None:
                    t.h_ss = t.h / sp
        for t in p.texts:
            if t.h_ss is None:
                t.h_ss = t.h / sp
        if p.lineas:
            last = (p, p.lineas[-1])
    _mark_recurring(pages)
    for p in pages:
        for ln in p.lineas:
            vis = [t for t in ln.text if not t.recurring]
            ln.text_n = len(vis)
            ln.text_max_h_ss = max([t.h_ss or 0.0 for t in vis], default=0.0)
    return {"space": round(space, 2), "staff_width": round(typ_w, 1), "staff_gap_ss": round(typ_gap, 2),
            "top_gap_ss": round(typ_top, 2), "x0_even": None if ref_x0[0] is None else round(ref_x0[0], 1),
            "x0_odd": None if ref_x0[1] is None else round(ref_x0[1], 1)}


def _init_worker() -> None:
    open_doc.cache_clear()  # a MuPDF document must not be shared with the parent across a fork


def _page_count(path: str) -> int:
    import pymupdf

    with pymupdf.open(path) as d:
        return len(d)


def _job(args: tuple) -> dict:
    path, page, seg_dir, space_hint = args
    seg = None
    if seg_dir is not None:
        f = Path(seg_dir) / f"p{page:04d}.json"
        if f.exists():
            try:
                seg = PageSegments.load(f)
            except Exception:  # noqa: BLE001 (a cache file being written: segment the page)
                seg = None
    t0 = time.perf_counter()
    had = seg is not None
    ps = page_signals(path, page, seg=seg, space_hint=space_hint)
    d = ps.to_json()
    d["_total"] = time.perf_counter() - t0
    d["_cached"] = had
    return d


def book_signals(pdf: str | Path, pages: list[int] | None = None, workers: int = 1, seg_dir: str | Path | None = None,
                 space_hint: float | None = None) -> BookSignals:
    """The signals of a book (``pages``: page numbers from 1, default all). Segments the pages (or reads them from
    ``seg_dir`` when the cache has them) and adds the book-level marks."""
    path, pid = resolve_pdf(pdf)
    n = _page_count(path)
    pages = list(pages) if pages else list(range(1, n + 1))
    t0 = time.perf_counter()
    jobs = [(path, p, str(seg_dir) if seg_dir else None, space_hint) for p in pages]
    if workers > 1:
        with mp.get_context("fork").Pool(workers, initializer=_init_worker) as pool:
            res = pool.map(_job, jobs, chunksize=2)
    else:
        res = [_job(j) for j in jobs]
    totals = [r.pop("_total") for r in res]
    cached = [r.pop("_cached") for r in res]
    ps = [PageSignals.from_json(r) for r in res]
    t1 = time.perf_counter()
    typical = finish_book(ps)
    t2 = time.perf_counter()
    mine = [p.seconds for p in ps]
    timing = {"pages": len(ps), "wall_s": round(t2 - t0, 3), "book_pass_s": round(t2 - t1, 4),
              "signals_s_median": round(float(np.median(mine)), 4), "signals_s_p90": round(float(np.percentile(mine, 90)), 4),
              "with_segmentation_s_median": round(float(np.median(totals)), 4),
              "with_segmentation_s_p90": round(float(np.percentile(totals, 90)), 4), "segments_from_cache": int(sum(cached))}
    return BookSignals(path if Path(path).is_absolute() else str(pdf), pid, n, typical, sorted(ps, key=lambda p: p.page), timing)


# --------------------------------------------------------------------------------------------------------------------
# overlays

BAR_COLOURS = {"final": (0, 0, 220), "double": (0, 120, 255), "repeat-end": (200, 0, 200), "repeat-both": (200, 0, 200),
               "repeat-start": (200, 0, 200), "normal": (120, 120, 120), "none": (160, 160, 160)}


def draw_overlay(pdf: str | Path, ps: PageSignals, seg: PageSegments | None, out: str | Path, width_px: int = 1100) -> None:
    """A PNG of the page with the signals: the gap above each línea (yellow), its numbers, the kind of the last bar
    (a coloured mark at its end), the text boxes (red: in the gap, orange: in the ink box, purple: below, green: page;
    recurring ones greyed)."""
    path, _ = resolve_pdf(pdf)
    doc = open_doc(path)
    zoom = width_px / ps.width
    img = cv2.cvtColor(render(doc, ps.page - 1, zoom), cv2.COLOR_GRAY2BGR)
    ov = img.copy()
    if seg is None:
        seg = segment_pdf_page(path, ps.pdf_id, ps.page)[0]
    lineas = sorted(seg.lineas, key=lambda ln: ln.box[1])

    def P(v: float) -> int:
        return int(round(v * zoom))

    prev = None
    for ln, sg in zip(lineas, ps.lineas):
        y_from = 0.0 if prev is None else prev.ink[3]
        cv2.rectangle(ov, (0, P(y_from)), (img.shape[1], P(ln.ink[1])), (0, 235, 255), -1)
        cv2.rectangle(img, (P(ln.box[0]), P(ln.box[1])), (P(ln.box[2]), P(ln.box[3])), (255, 120, 0), 1)
        if ln.compases:
            kind = ln.compases[-1].right.kind
            x = ln.compases[-1].right.x
            cv2.circle(img, (P(x), P((ln.box[1] + ln.box[3]) / 2)), 7, BAR_COLOURS.get(kind, (0, 0, 0)), -1)
            cv2.putText(img, kind + ("*" if ln.compases[-1].cont_next else ""), (P(x) - 70, P(ln.box[3]) + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, BAR_COLOURS.get(kind, (0, 0, 0)), 1, cv2.LINE_AA)
        txt = (f"L{sg.linea} gap {sg.gap_ss:.1f}/{sg.staff_gap_ss:.1f}"
               + (f" x{sg.gap_rel:.1f}" if sg.gap_rel is not None else "")
               + f" prev={sg.prev_bar}{'*' if sg.prev_open else ''}"
               + (f" w{sg.prev_width_ratio:.2f}" if sg.prev_width_ratio is not None else "")
               + (f" ind {sg.indent_book_ss:+.1f}" if sg.indent_book_ss is not None else "")
               + f" st{sg.n_staffs}{'!' if sg.staffs_changed else ''}{' T' if sg.time_sig else ''}"
               + f" k{sg.key}{'!' if sg.key_changed else ''}")
        cv2.putText(img, txt, (4, max(12, P(ln.box[1]) - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (160, 0, 0), 1, cv2.LINE_AA)
        prev = ln
    img = cv2.addWeighted(ov, 0.25, img, 0.75, 0)
    colours = {"gap": (0, 0, 255), "side": (255, 60, 0), "ink": (0, 140, 255), "below": (200, 0, 160), "page": (0, 170, 0)}
    for t in ps.all_texts():
        col = (150, 150, 150) if t.recurring else colours.get(t.region, (0, 0, 255))
        cv2.rectangle(img, (P(t.box[0]), P(t.box[1])), (P(t.box[2]), P(t.box[3])), col, 2)
        lab = f"{t.h_ss:.1f}ss {t.align[0]}" if t.h_ss is not None else f"{t.h:.0f}pt {t.align[0]}"
        cv2.putText(img, lab + (" rec" if t.recurring else ""), (P(t.box[0]), max(10, P(t.box[1]) - 3)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1, cv2.LINE_AA)
    head = f"p{ps.page} {ps.status} space {ps.space:.1f} lineas {ps.n_lineas} top {ps.top_gap_ss} ink {ps.ink_frac:.3f}"
    cv2.putText(img, head, (4, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img)


# --------------------------------------------------------------------------------------------------------------------
# CLI


def _pages_arg(s: str | None, n: int) -> list[int] | None:
    if not s:
        return None
    out: list[int] = []
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), min(int(b), n) + 1))
        else:
            out.append(int(part))
    return [p for p in out if 1 <= p <= n]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Layout signals of a PDF (work skeleton, task 3.2)")
    ap.add_argument("pdf")
    ap.add_argument("--pages", help="for example 1-20 or 1,5,9-12 (default: all)")
    ap.add_argument("--out", help="the JSON file")
    ap.add_argument("--debug", help="folder for the overlay PNGs")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--seg-dir", help="folder of cached page segments (pNNNN.json)")
    a = ap.parse_args(argv)
    path, _ = resolve_pdf(a.pdf)
    pages = _pages_arg(a.pages, _page_count(path))
    book = book_signals(a.pdf, pages, workers=a.workers, seg_dir=a.seg_dir)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(book.dumps())
    print(json.dumps({"pdf_id": book.pdf_id, "typical": book.typical, "timing": book.timing}))
    if a.debug:
        for p in book.pages:
            seg = None
            if a.seg_dir and (Path(a.seg_dir) / f"p{p.page:04d}.json").exists():
                seg = PageSegments.load(Path(a.seg_dir) / f"p{p.page:04d}.json")
            draw_overlay(a.pdf, p, seg, Path(a.debug) / f"{book.pdf_id}_p{p.page:04d}.png")


if __name__ == "__main__":
    main()
