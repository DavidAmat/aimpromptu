"""The one reader path: the pages of a PDF, or the image of one page, in; a :class:`~aitu_backend.omr.reading.Reading` out (plan 02c, section 4.1).

    models = aitu_backend.omr.models.load("/path/to/the/model/folder")      # checks the fingerprints of models.json, chooses the device
    out = read_pdf("piece.pdf", [3, 4, 5], models)                    # pages from 1, as a PDF viewer shows them
    notes = app.to_notes(out.reading)                                 # notes.pmn
    frames, info = app.to_frames(out.reading)                         # the F1 frames sheet the app draws

This is the path that every measure of plans 02 and 02b read (``02-E08-notes/score_dev.read``, ``cache.py``, ``common.save_page``):

1. the page drawn at 20 px per staff space (:mod:`aitu_backend.omr.pages`), with **one staff size for the whole PDF** (:func:`aitu_backend.omr.pages.pdf_space`, as
   the measures used one staff size per book; ``space="upload"`` and ``space="page"`` are the measured alternatives, see :func:`read_pdf`);
2. the staff lines (:func:`aitu_backend.omr.staffs.find_staffs`) on the grey page, and the two networks on the grey page and the grey page without
   ledger lines (:func:`aitu_backend.omr.symnet.detect`);
3. the two images without lines made **black and white** (ink below 128), as the page cache kept them: every step after the networks saw these
   images, never the grey ones;
4. the symbols (:func:`aitu_backend.omr.symbols.read_symbols`) and the notes (:func:`aitu_backend.omr.assembly.read_page`, with ``symbols.beam_ink`` and ties).

:func:`read_maps` is steps 3 and 4 alone, for maps already found: on the page caches of the research it gives the readings of the measures.

A page goes on from the page before in :func:`read_pdf`: the clefs, the key signature and the bar length travel in ``state``.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from aitu_backend.omr import assembly, pages, staffs, symbols, symnet
from aitu_backend.omr.reading import Reading

__all__ = ["PageRead", "PageTimes", "PdfRead", "black_and_white", "detect", "read_image", "read_maps", "read_pdf"]

TILE = 1536  # px: the networks see the page in tiles of this size (the size of every measure)


@dataclass
class PageTimes:
    """Seconds of each step of one page: drawing it from the PDF (with the look at its staff space), the staff lines, the networks, the
    symbols, the notes."""

    render: float = 0.0
    lines: float = 0.0
    network: float = 0.0
    symbols: float = 0.0
    notes: float = 0.0

    @property
    def total(self) -> float:
        return self.render + self.lines + self.network + self.symbols + self.notes


@dataclass
class PageRead:
    """One page: its systems as read, the state it gives the next page, and how it was drawn (``zoom`` on the PDF's own pixels, ``space`` the staff
    space of those pixels; 0 for an image)."""

    systems: list[assembly.SystemRead]
    state: assembly.PageState
    times: PageTimes = field(default_factory=PageTimes)
    page: int = 0  # from 1; 0 for an image
    zoom: float = 0.0
    space: float = 0.0


@dataclass
class PdfRead:
    reading: Reading
    pages: list[PageRead]
    space: float  # the staff space used to draw the pages, in the PDF's own pixels (0 with ``space="page"``)


def black_and_white(gray: np.ndarray) -> np.ndarray:
    """Ink (below 128) black, the rest white: what the page cache kept of the images without lines (``common.save_page``)."""
    return np.where(gray < 128, 0, 255).astype(np.uint8)


def detect(gray: np.ndarray, model, *, device: str = "cpu", tile: int = TILE, times: PageTimes | None = None
           ) -> tuple[staffs.PageStaffs, symnet.Maps]:
    """Steps 2 and 3: the staff lines and the networks' maps of a page at 20 px per staff space; the images without lines in black and white."""
    t0 = time.perf_counter()
    ps = staffs.find_staffs(gray)
    t1 = time.perf_counter()
    maps = symnet.detect(model, gray, ps.no_ledgers, device=device, tile=tile)
    ps.no_lines, ps.no_ledgers = black_and_white(ps.no_lines), black_and_white(ps.no_ledgers)
    if times is not None:
        times.lines, times.network = t1 - t0, time.perf_counter() - t1
    return ps, maps


def read_maps(ps: staffs.PageStaffs, maps: symnet.Maps, state: assembly.PageState | None = None, *, ties: bool = True,
              times: PageTimes | None = None) -> tuple[list[assembly.SystemRead], assembly.PageState]:
    """Step 4: the symbols and the notes of a page, from its staff lines and maps (images without lines in black and white)."""
    t0 = time.perf_counter()
    ink = ps.no_ledgers < 128
    sym = symbols.read_symbols(maps, ps, ink)
    t1 = time.perf_counter()
    out = assembly.read_page(ps, sym, symbols.beam_ink(maps, ink, ps.space), maps.mask("curve"), state, ties=ties)
    if times is not None:
        times.symbols, times.notes = t1 - t0, time.perf_counter() - t1
    return out


def _model_and_device(models, device: str | None):
    """``models``: an :class:`aitu_backend.omr.models.Models` (its network pair and device), or a network (pair) with ``device``."""
    net = getattr(models, "pair", models)
    return net, device or getattr(models, "device", None) or "cpu"


def read_image(gray: np.ndarray, models, state: assembly.PageState | None = None, *, device: str | None = None, tile: int = TILE,
               ties: bool = True) -> PageRead:
    """One page at 20 px per staff space (8-bit grey, 0 = black), with the state of the page before (``None``: the first page)."""
    net, device = _model_and_device(models, device)
    times = PageTimes()
    ps, maps = detect(gray, net, device=device, tile=tile, times=times)
    systems, state = read_maps(ps, maps, state, ties=ties, times=times)
    return PageRead(systems, state, times)


def read_pdf(path: str | Path, page_numbers: list[int] | None, models, *, device: str | None = None, space: str | float = "pdf",
             tile: int = TILE, ties: bool = True, on_page=None) -> PdfRead:
    """The pages of one piece (numbers from 1; ``None``: every page), in order, as one reading.

    The staff size at which every page is drawn (plan 02c, phase 1, measured on the dev, test and held-out passages):

    * ``"pdf"`` (the default): one size for the whole PDF, the median over all its pages of each page's own size rounded to 0.1 px
      (:func:`pages.pdf_space`). It is the size of every measure of plans 02 and 02b (one size per book), and gives exactly their readings;
    * ``"upload"``: the median of the pages read (no rounding);
    * ``"page"``: each page's own size.

    The two others lost up to 11 of 1 214 notes of the dev passages and 3 of 975 of the held-out passages. ``space`` may also be a number: the
    staff size in native pixels for every page, computed before with :func:`pages.pdf_space` (it looks at every page of the PDF, 0.2 to 0.4 s
    each: an app computes it once, when the PDF is uploaded, and gives it to every reading of that PDF; plan 02c, phase 2).

    ``on_page(page, done, total)``, when given, is called after each page with its :class:`PageRead` and the count of pages read: the progress
    of a job. An exception it raises stops the reading there."""
    fixed = isinstance(space, (int, float)) and not isinstance(space, bool)
    if fixed and not space > 0:
        raise ValueError(f"a staff size must be above 0, not {space!r}")
    if not fixed and space not in ("pdf", "upload", "page"):
        raise ValueError(f"space must be 'pdf', 'upload', 'page' or a staff size, not {space!r}")
    doc = pages.open_pdf(path)
    numbers = list(page_numbers) if page_numbers is not None else list(range(1, doc.page_count + 1))
    bad = [n for n in numbers if not 1 <= n <= doc.page_count]
    if bad:
        raise ValueError(f"pages {bad} are not in a PDF of {doc.page_count} pages")
    t0 = time.perf_counter()
    whole = float(space) if fixed else pages.pdf_space(doc) if space == "pdf" else 0.0
    look_all = (time.perf_counter() - t0) / max(1, len(numbers))
    own, look = {}, {}
    for n in numbers:
        t0 = time.perf_counter()
        own[n] = pages.staff_space(doc, n - 1) if space in ("upload", "page") else 0.0
        look[n] = time.perf_counter() - t0 + look_all
    music = [s for s in own.values() if s]
    common = whole if fixed or space == "pdf" else statistics.median(music) if music and space == "upload" else 0.0
    out: list[PageRead] = []
    state = None
    for n in numbers:
        t0 = time.perf_counter()
        gray, zoom, ns = pages.normalised(doc, n - 1, native_space=(common or own[n]) or None)
        t_render = look[n] + time.perf_counter() - t0
        p = read_image(gray, models, state, device=device, tile=tile, ties=ties)
        p.times.render, p.page, p.zoom, p.space = t_render, n, zoom, ns
        out.append(p)
        state = p.state
        if on_page is not None:
            on_page(p, len(out), len(numbers))
    return PdfRead(assembly.reading_of([s for p in out for s in p.systems]), out, common)
