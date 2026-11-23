"""PDF page -> grey image, at the scan's native resolution or at a normalised size (plan 02, phase 0).

The Chopin PDFs are scans: each page is one embedded image (often 1-bit, fax compressed) placed over the whole page.
The PDF page size says nothing reliable about the print size (the PDFs use different page sizes for the same
edition), so sizes here are pixels of the embedded image, and the normalised image is defined by the staff space:

* ``native(doc, i)``: the page at the pixel size of its image (zoom 1);
* ``normalised(doc, i, space=20)``: the page resized so that one staff space is ``space`` px (plan 01 used ≈ 20 px;
  the later phases measure in staff spaces, so any print size gives the same image scale);
* ``page_info(doc, i)``: what the page holds (image size, bits per pixel, compression, text layer).

PyMuPDF renders straight at the wanted scale (0.03-0.09 s per page at 20 px per staff space); the staff space comes
from a first render about 2 400 px wide (``staff_space.quick_staff_space``, about 0.2 s).

CLI: ``uv run python -I -m aitu_backend.omr.pages <pdf> <page> [--out DIR]`` writes ``<stem>-p<page>-native.png``
and ``<stem>-p<page>-s20.png`` (page numbers from 1, as a PDF viewer shows them).
"""

from __future__ import annotations

import argparse
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

from aitu_backend.omr.staff_space import quick_staff_space

TARGET_SPACE = 20.0  # px per staff space of the normalised image
QUICK_WIDTH = 2400  # px: width of the image used for the first staff space estimate
DEFAULT_DPI = 300  # a page without an embedded image is rendered as if scanned at this resolution

__all__ = ["PageInfo", "native", "normalised", "open_pdf", "page_info", "pdf_space", "render", "save_png", "staff_space"]


@dataclass
class PageInfo:
    pdf: str
    page: int  # from 0
    width_pt: float
    height_pt: float
    img_w: int  # pixels of the largest embedded image (0: none)
    img_h: int
    bpc: int  # bits per pixel component (1 = black and white)
    colorspace: str
    compression: str  # PDF filter of the image: CCITTFaxDecode, FlateDecode, DCTDecode, JBIG2Decode ...
    n_images: int
    text_chars: int  # characters of a text layer (0 for a pure scan)
    nominal_dpi: float  # image px / page inches: only a property of the PDF, not of the print

    def to_dict(self) -> dict:
        return asdict(self)


def open_pdf(path: str | Path) -> pymupdf.Document:
    return pymupdf.open(path)


def _main_image(page: pymupdf.Page) -> dict | None:
    """The largest image of the page. ``page.get_images`` reads the image dictionaries only (``get_image_info``
    with xrefs hashes every image: 0.5 s on a Nocturnes page). The image is assumed to cover the page."""
    imgs = page.get_images(full=True)
    if not imgs:
        return None
    xref, _, w, h, bpc, cs, _, _, filt, _ = max(imgs, key=lambda t: t[2] * t[3])
    return {"xref": xref, "width": w, "height": h, "bpc": bpc, "cs-name": cs, "filter": filt}


def page_info(doc: pymupdf.Document, i: int) -> PageInfo:
    page = doc[i]
    im = _main_image(page)
    w_pt, h_pt = page.rect.width, page.rect.height
    if im is None:
        return PageInfo(Path(doc.name).name, i, w_pt, h_pt, 0, 0, 0, "", "", 0, len(page.get_text().strip()), 0.0)
    filt = im["filter"]
    return PageInfo(
        pdf=Path(doc.name).name,
        page=i,
        width_pt=round(w_pt, 1),
        height_pt=round(h_pt, 1),
        img_w=im["width"],
        img_h=im["height"],
        bpc=im["bpc"],
        colorspace=im["cs-name"],
        compression=filt.strip("[]/").replace("/", "+"),
        n_images=len(page.get_images()),
        text_chars=len(page.get_text().strip()),
        nominal_dpi=round(im["width"] / (w_pt / 72), 1),
    )


def _native_zoom(page: pymupdf.Page) -> float:
    """PDF points -> native pixels."""
    im = _main_image(page)
    return im["width"] / page.rect.width if im else DEFAULT_DPI / 72


def render(doc: pymupdf.Document, i: int, zoom: float = 1.0) -> np.ndarray:
    """The page as 8-bit grey (0 = black) at ``zoom`` x its native pixel size."""
    page = doc[i]
    z = zoom * _native_zoom(page)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()


def native(doc: pymupdf.Document, i: int) -> np.ndarray:
    return render(doc, i, 1.0)


def staff_space(doc: pymupdf.Document, i: int) -> float:
    """Staff space of the page in native pixels (0 when no staff lines are found)."""
    page = doc[i]
    nat_w = _native_zoom(page) * page.rect.width
    zoom = min(1.0, QUICK_WIDTH / nat_w)
    small = render(doc, i, zoom)
    space = quick_staff_space(small)
    return space / zoom if space else 0.0


def pdf_space(doc: pymupdf.Document, numbers: list[int] | None = None) -> float:
    """The staff space of a print, in native pixels: the median over the pages that have staff lines (``numbers`` from 1; ``None``: every page) of each
    page's own staff space rounded to 0.1 px, as ``inventory/pdfs.csv`` gives one size per book (plan 02, phase 0). Title and text pages, where the
    quick look finds a wrong staff, do not move a median. 0 when no page has staff lines."""
    import statistics

    numbers = list(numbers) if numbers is not None else list(range(1, doc.page_count + 1))
    spaces = [round(s, 1) for s in (staff_space(doc, n - 1) for n in numbers) if s]
    return float(statistics.median(spaces)) if spaces else 0.0


def normalised(
    doc: pymupdf.Document, i: int, space: float = TARGET_SPACE, native_space: float | None = None
) -> tuple[np.ndarray, float, float]:
    """(image, zoom applied to the native size, native staff space). A page without staff lines is returned at
    the zoom that gives a 300 dpi page (zoom = 300 / nominal dpi) and native space 0."""
    ns = staff_space(doc, i) if native_space is None else native_space
    if ns:
        zoom = space / ns
    else:
        zoom = DEFAULT_DPI / 72 / _native_zoom(doc[i])
    return render(doc, i, zoom), zoom, ns


def save_png(gray: np.ndarray, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(gray).save(path, optimize=False)
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("page", type=int, help="page number from 1")
    ap.add_argument("--out", type=Path, default=Path("."))
    ap.add_argument("--space", type=float, default=TARGET_SPACE)
    args = ap.parse_args()
    doc = open_pdf(args.pdf)
    i = args.page - 1
    print(page_info(doc, i))
    t = time.perf_counter()
    nat = native(doc, i)
    t_nat = time.perf_counter() - t
    t = time.perf_counter()
    norm, zoom, ns = normalised(doc, i, args.space)
    t_norm = time.perf_counter() - t
    stem = f"{args.pdf.stem}-p{args.page:03d}"
    a = save_png(nat, args.out / f"{stem}-native.png")
    b = save_png(norm, args.out / f"{stem}-s{args.space:g}.png")
    print(f"native {nat.shape[1]}x{nat.shape[0]} in {t_nat:.2f} s -> {a}")
    print(f"staff space {ns:.1f} native px; zoom {zoom:.3f}; {norm.shape[1]}x{norm.shape[0]} in {t_norm:.2f} s -> {b}")


if __name__ == "__main__":
    main()
