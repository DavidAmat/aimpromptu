# Copied from aitu-backend/ocr/aitu_ocr/segment/__init__.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""The segmenter of implementation 08 (task 1.3): a page of a piano PDF -> líneas and compases, with boxes and order.

Public API::

    from aitu_backend.ocr.core.segment import segment_page, crop, load_page

    seg = segment_page("chopin__archive__chopin_op2_variations", 9)   # PageSegments (PDF points); never raises
    img = crop(seg, linea=2, compases=3, margin=1.0)                  # grey image of compás 3 of línea 2
    img = crop(seg, 2, (3, 4))                                        # compases 3 to 4 (a pack)
    img = crop(seg, 2, "all")                                         # the whole línea
    img = crop(seg, 2, "context")                                     # its context zone (clefs, armadura)
    seg = load_page("chopin__archive__chopin_op2_variations", 9)      # the JSON of dataset/segments, else segment

The JSON of a page is specified in ``README.md`` of this folder. The method is in the module texts: ``render``,
``staffs`` (from the 07 reader), ``strokes``, ``lineas``, ``context``, ``bars``, ``page``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf

from aitu_backend.ocr.core.pdfs import DATASET, pdf_id as _pdf_id, pdf_path
from aitu_backend.ocr.core.segment.model import VERSION, Bar, Compas, Linea, PageSegments, PentagramaSeg
from aitu_backend.ocr.core.segment.page import segment_pdf_page
from aitu_backend.ocr.core.segment.render import open_doc

__all__ = ["VERSION", "Bar", "Compas", "Linea", "PageSegments", "PentagramaSeg", "crop", "crop_box", "load_page",
           "segment_page"]

SEGMENTS = DATASET / "segments"


def _resolve(pdf: str | Path) -> tuple[str, str]:
    """(path, pdf_id) from a PDF id or a path."""
    p = Path(str(pdf))
    if p.suffix.lower() == ".pdf" and p.exists():
        try:
            return str(p), _pdf_id(p.resolve())
        except ValueError:
            return str(p), p.stem.lower()
    return str(pdf_path(str(pdf))), str(pdf)


def segment_page(pdf: str | Path, page: int) -> PageSegments:
    """Segment page ``page`` (from 1) of a PDF (its id, or a path). Running numbers stay null (see ``lab/segment.py``)."""
    path, pid = _resolve(pdf)
    seg, _, _ = segment_pdf_page(path, pid, page)
    return seg


def load_page(pdf: str | Path, page: int) -> PageSegments:
    """The stored JSON of a page when it exists, else ``segment_page``."""
    _, pid = _resolve(pdf)
    f = SEGMENTS / pid / f"p{page:04d}.json"
    return PageSegments.load(f) if f.exists() else segment_page(pdf, page)


def crop_box(seg: PageSegments, linea: int, compases: int | tuple[int, int] | str = "all", margin: float = 1.0
             ) -> tuple[float, float, float, float]:
    """The box (PDF points) of a crop: ``compases`` is one compás index (from 1), a range ``(a, b)`` (both included),
    ``"all"`` (the whole línea) or ``"context"`` (the context zone). Horizontally from the left bar line of the first
    compás to the right bar line of the last, vertically the ink box of the línea, all grown by ``margin`` staff
    spaces and kept inside the page."""
    ln = next(x for x in seg.lineas if x.index == linea)
    m = margin * (seg.space or 5.0)
    if compases == "context":
        x0, x1 = ln.context[0], ln.context[2]
    elif compases == "all":
        x0, x1 = ln.ink[0], ln.ink[2]
    else:
        a, b = (compases, compases) if isinstance(compases, int) else compases
        cs = [c for c in ln.compases if a <= c.index <= b]
        if not cs:
            raise IndexError(f"línea {linea} has no compás {compases} (it has {len(ln.compases)})")
        x0, x1 = cs[0].box[0], cs[-1].box[2]
    y0, y1 = ln.ink[1], ln.ink[3]
    return max(0.0, x0 - m), max(0.0, y0 - m), min(seg.width, x1 + m), min(seg.height, y1 + m)


def crop(seg: PageSegments | tuple[str | Path, int], linea: int, compases: int | tuple[int, int] | str = "all",
         margin: float = 1.0, space_px: float = 20.0, pdf: str | Path | None = None) -> np.ndarray:
    """A grey image (uint8, 0 = black) of a crop (see ``crop_box``), drawn from the PDF at ``space_px`` pixels per
    staff space. ``seg`` is a ``PageSegments`` or ``(pdf, page)`` (then the stored JSON is used, or the page is
    segmented). ``pdf`` overrides the PDF path of ``seg.pdf_id``."""
    if not isinstance(seg, PageSegments):
        seg = load_page(*seg)
    box = crop_box(seg, linea, compases, margin)
    path = str(pdf) if pdf is not None else str(pdf_path(seg.pdf_id))
    zoom = space_px / seg.space if seg.space else 2.0
    page = open_doc(path)[seg.page - 1]
    clip = pymupdf.Rect(*box)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()
