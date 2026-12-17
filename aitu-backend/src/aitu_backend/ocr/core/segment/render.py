# Copied from aitu-backend/ocr/aitu_ocr/segment/render.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""PDF page -> grey image at the analysis scale of the segmenter.

The segmenter measures everything in staff spaces, so it only needs a page image where one staff space is between
``MIN_SPACE`` and ``MAX_SPACE`` pixels: large enough to see a thin bar line, a double bar and repeat dots, small
enough to be fast (the cost grows with the area). The prints of the library put about 0.0075 to 0.0085 staff spaces
per unit of page width, so a first render ``PROBE_WIDTH`` px wide (a probe) usually already has a staff space of
10 to 14 px. The staff space of the probe comes from the vertical runs of ink (the most common pair of a black run
and the white run after it: a line and a space). When it is outside the range, the page is drawn once more at
``TARGET_SPACE`` px per staff space (MuPDF keeps the decoded image in its store, so the second render is cheap).

Coordinates: the image is the page as displayed (PyMuPDF ``page.rect``, rotation applied), drawn with ``zoom``
pixels per PDF point, so a pixel x is ``x / zoom`` points from the left edge of the page. Every coordinate of the
segment JSON is in these points.

A page that is one JPEG or JPEG 2000 image over the whole page (the Augener Beethoven), or a layered scan (Schumann: a
background image under a foreground image through a mask), is decoded by Pillow at a reduced size (``_fast_render``):
MuPDF decodes these at full size and draws an invisible text layer, 2 to 8 times slower. Where the images go is read
from the page content (``_drawn``). Every other page is drawn by MuPDF (JBIG2 and fax scans: Pillow cannot decode
them).

PyMuPDF documents are cached per process (``open_doc``): the CLI segments many pages of one PDF in a row.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from aitu_backend.ocr.core.segment.staffs import sizes, vertical_runs

__all__ = ["PageImage", "MAX_SPACE", "MIN_SPACE", "TARGET_SPACE", "open_doc", "page_image", "render", "ink_level"]

PROBE_WIDTH = 1500  # px: width of the first render
TARGET_SPACE = 12.0  # px per staff space when the probe is outside the range
MIN_SPACE = 9.5
MAX_SPACE = 16.0
NO_STAFF_ZOOM = 150 / 72  # a page where the probe finds no staff space is kept at 150 dpi


@dataclass
class PageImage:
    gray: np.ndarray  # uint8, 0 = black
    zoom: float  # pixels per PDF point
    width_pt: float
    height_pt: float
    space_px: float  # staff space measured on the image (0: none found)
    thickness_px: float  # staff line thickness on the image
    renders: int  # 1 or 2


@lru_cache(maxsize=4)
def open_doc(path: str) -> pymupdf.Document:
    return pymupdf.open(path)


_TOKEN = re.compile(rb"\((?:\\.|[^\\)])*\)|<<|>>|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]()<>{}%]*|[-+]?(?:\d+\.?\d*|\.\d+)"
                    rb"|[A-Za-z'\"*]+|%[^\n]*")


def _drawn(doc: pymupdf.Document, page: pymupdf.Page) -> list[tuple[str, pymupdf.Matrix]] | None:
    """The XObjects the page content draws, in order: (name, matrix in PDF space), from its ``q``, ``Q`` and ``cm``
    operators; None when the content is not plain enough to read here (an inline image, a nested string). Much faster
    than ``get_image_bbox`` or ``get_image_rects``, which run a device over the page (0.03 to 0.35 s on these scans)."""
    data = b"\n".join(doc.xref_stream(x) or b"" for x in page.get_contents())
    if re.search(rb"\((?:[^()\\]|\\.)*\(", data):
        return None
    stack, ctm, args, out = [], pymupdf.Matrix(1, 0, 0, 1, 0, 0), [], []
    for t in _TOKEN.findall(data):
        c = t[:1]
        if c in b"0123456789+-./([<]" or t in (b"<<", b">>"):
            args.append(t)
            continue
        if c == b"%":
            continue
        if t == b"q":
            stack.append(ctm)
        elif t == b"Q":
            if not stack:
                return None
            ctm = stack.pop()
        elif t == b"cm":
            try:
                ctm = pymupdf.Matrix(*[float(v) for v in args[-6:]]) * ctm
            except (TypeError, ValueError):
                return None
        elif t == b"Do":
            if not args or not args[-1].startswith(b"/"):
                return None
            out.append((args[-1][1:].decode("latin-1"), pymupdf.Matrix(ctm)))
        elif t in (b"BI", b"ID", b"EI"):
            return None
        args = []
    return out


def _covers(page: pymupdf.Page, m: pymupdf.Matrix) -> bool:
    """An image drawn with PDF matrix ``m`` is upright and covers the whole page."""
    if abs(m.b) > 1e-6 or abs(m.c) > 1e-6 or m.a <= 0 or m.d <= 0:
        return False
    r = pymupdf.Rect(0, 0, 1, 1) * (m * page.transformation_matrix)
    pr = page.rect
    return max(abs(r.x0 - pr.x0), abs(r.y0 - pr.y0), abs(r.x1 - pr.x1), abs(r.y1 - pr.y1)) <= 1.0


def _whole_page_images(doc: pymupdf.Document, index: int) -> dict | None:
    """The pages Pillow decodes (see ``_fast_render``): {"image": (xref, kind)} for one JPEG or JPEG 2000 image over
    the whole unrotated page; {"image": ..., "mask": xref, "back": (xref, kind)} for a layered scan (Schumann): a
    background image without mask under a foreground image with a soft mask (the ink), both over the whole page.
    None for any other page."""
    page = doc[index]
    if page.rotation:
        return None
    imgs = page.get_images(full=True)
    kinds = {"DCTDecode": "jpeg", "JPXDecode": "jpx"}
    if not 1 <= len(imgs) <= 2 or any(x[8] not in kinds or x[9] for x in imgs):
        return None
    drawn = _drawn(doc, page)
    by_name = {x[7]: x for x in imgs}
    if drawn is None or len(drawn) != len(imgs) or [n for n, _ in drawn if n in by_name] != [n for n, _ in drawn]:
        return None
    order = [by_name[n] for n, _ in drawn]
    if len({x[0] for x in order}) != len(order) or not all(_covers(page, m) for _, m in drawn):
        return None
    if len(order) == 1:
        return {"image": (order[0][0], kinds[order[0][8]])}
    back, fore = order
    if back[1] or not fore[1]:  # (the mask samples come from MuPDF with its /Decode applied)
        return None
    return {"image": (fore[0], kinds[fore[8]]), "mask": fore[1], "back": (back[0], kinds[back[8]])}


def _decode(raw: bytes, kind: str, w: int, h: int) -> np.ndarray:
    """A JPEG / JPEG 2000 image decoded by Pillow at the smallest size still at least ``w`` x ``h`` (JPEG ``draft``,
    JPEG 2000 ``reduce``; a JPEG 2000 file with fewer levels is decoded at the next larger size), as grey ``w`` x
    ``h``."""
    from io import BytesIO

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None  # the user's own scans
    im = Image.open(BytesIO(raw))
    factor = 0
    while im.width / 2 ** (factor + 1) >= w and im.height / 2 ** (factor + 1) >= h and factor < 5:
        factor += 1
    if kind == "jpeg":
        im.draft("L", (w, h))
        gray = np.asarray(im.convert("L"), dtype=np.uint8)
    else:
        for f in range(factor, -1, -1):
            try:
                im = Image.open(BytesIO(raw))
                im.reduce = f
                gray = np.asarray(im.convert("L"), dtype=np.uint8)
                break
            except OSError:
                if f == 0:
                    raise
    return cv2.resize(gray, (w, h), interpolation=cv2.INTER_AREA if gray.shape[1] > w else cv2.INTER_LINEAR)


def _fast_render(doc: pymupdf.Document, index: int, zoom: float) -> np.ndarray | None:
    """The page from its JPEG / JPEG 2000 images, decoded by Pillow at a reduced size: 2 to 8 times faster than
    MuPDF on these pages (the Augener Beethoven, Schumann), which decodes them at full size and draws an invisible
    text layer. A layered scan is the background under the foreground through its mask (MuPDF decodes the mask;
    the foreground, the colour of the ink, is decoded at the smallest size). None when the page is not such a
    page."""
    found = _whole_page_images(doc, index)
    if found is None:
        return None
    page = doc[index]
    w, h = max(1, round(page.rect.width * zoom)), max(1, round(page.rect.height * zoom))
    try:
        xref, kind = found["image"]
        if "mask" not in found:
            return _decode(doc.extract_image(xref)["image"], kind, w, h)
        pm = pymupdf.Pixmap(doc, found["mask"])
        if pm.n != 1:
            return None
        a = np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.height, pm.stride)[:, :pm.width]
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA).astype(np.uint16)
        back = _decode(doc.extract_image(found["back"][0])["image"], found["back"][1], w, h).astype(np.uint16)
        fore = _decode(doc.extract_image(xref)["image"], kind, max(1, w // 8), max(1, h // 8))
        fore = cv2.resize(fore, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.uint16)
        return ((back * (255 - a) + fore * a + 127) // 255).astype(np.uint8)
    except Exception:  # noqa: BLE001 (MuPDF draws it)
        return None


def render(doc: pymupdf.Document, index: int, zoom: float) -> np.ndarray:
    """Page ``index`` (from 0) as 8-bit grey at ``zoom`` pixels per point."""
    fast = _fast_render(doc, index, zoom)
    if fast is not None:
        return fast
    page = doc[index]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()


def ink_level(gray: np.ndarray) -> int:
    """The grey level below which a pixel is ink: Otsu, but never below 140 (a thin line drawn at a small scale is grey)."""
    hist = cv2.calcHist([gray], [0], None, [256], [0, 256]).ravel().astype(np.float64)
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    m0 = np.cumsum(hist * levels)
    w1 = hist.sum() - w0
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (m0[-1] / hist.sum() * w0 - m0) ** 2 / (w0 * w1)
    between[~np.isfinite(between)] = 0
    return int(min(200, max(140, int(np.argmax(between)))))


def light_level(gray: np.ndarray, level: int) -> int:
    """The grey level below which a pixel is light ink: half way from the ink level to the paper (the median grey).
    A bar line thinner than a pixel of the analysis image is drawn grey (Liszt, Rhapsodies II): strokes are measured
    on this ink."""
    paper = int(np.median(gray[::7, ::7]))
    return int(max(level, min(225, (level + paper) // 2 + 6)))


_LAST_RUNS: dict = {}  # the runs of the last image measured (find_pentagramas takes them again, not to count twice)


def measure_space(gray: np.ndarray) -> tuple[float, float]:
    """(staff space, line thickness) in px from the vertical runs of ink; (0, 0) when there are too few runs. When the
    runs show two staff spaces (``staffs.sizes``), the larger one: a page drawn for the larger keeps the smaller one
    above ``MIN_SPACE`` times 0.6, still readable."""
    level = ink_level(gray)
    ink_t = np.ascontiguousarray((gray < level).T)
    rl, black, white = vertical_runs(ink_t)
    _LAST_RUNS.clear()
    _LAST_RUNS.update(gray=gray, level=level, runs=(ink_t, rl, black, white))
    space, thick, alt = sizes(black, white, alt=True)
    return (alt or space), thick  # the larger staff space when there are two (the pentagramas decide later)


def page_image(pdf: str | Path, index: int) -> PageImage:
    """The page drawn for the segmenter (see the module text)."""
    doc = open_doc(str(pdf))
    rect = doc[index].rect
    zoom = PROBE_WIDTH / rect.width
    gray = render(doc, index, zoom)
    space, thick = measure_space(gray)
    renders = 1
    if not space:
        if abs(zoom - NO_STAFF_ZOOM) / NO_STAFF_ZOOM > 0.2:
            zoom = NO_STAFF_ZOOM
            gray = render(doc, index, zoom)
            space, thick = measure_space(gray)
            renders = 2
    elif not MIN_SPACE <= space <= MAX_SPACE:
        zoom = zoom * TARGET_SPACE / space
        gray = render(doc, index, zoom)
        space, thick = measure_space(gray)
        renders = 2
    return PageImage(gray, zoom, float(rect.width), float(rect.height), space, thick, renders)


def cached_runs(gray: np.ndarray, level: int):
    """(ink_t, rl, black, white) of this image at this level when ``measure_space`` just counted them, else None."""
    if _LAST_RUNS.get("gray") is gray and _LAST_RUNS.get("level") == level:
        return _LAST_RUNS["runs"]
    return None
