"""Task 3.1 of implementation 09: contact sheets and crops for the readers of the truth.

    cd aitu-backend && OMP_NUM_THREADS=1 PYTHONPATH=ocr:src taskset -c 16-23 .venv/bin/python -m lab.skeleton.sheets \
        sheet --pdf-id X [--layout 3x2] [--pages 1-30]
    ... -m lab.skeleton.sheets crop --pdf-id X --page P --above L     (the space above línea L, about 3x)
    ... -m lab.skeleton.sheets crop --pdf-id X --page P               (the whole page, medium resolution)
    ... -m lab.skeleton.sheets crop --pdf-id X --page P --above L --with-line   (also the línea itself)

A sheet shows several pages in page order. Each page carries its number, big, on a blue band at its top left; each línea of the
cached segmentation (``SEGMENTS/<pdf_id>/pNNNN.json``) is numbered at the left margin in red and a thin red line marks its top. A
page with no línea says "no staffs". The long side of a sheet is at most 1568 px (what a vision model keeps).

Outputs: ``SCRATCH/sheets/<pdf_id>/sheet_NNN.png`` (+ ``sheets.json``, the pages of each sheet) and ``.../crops/``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from aitu_backend.ocr.core.pdfs import PARTITURAS, all_pdfs, pdf_id
from aitu_backend.ocr.core.segment.model import PageSegments

SCRATCH = Path("/mnt/ssd2/aimpromptu/ocr/skeleton")
SEGMENTS = SCRATCH / "segments"
SHEETS = SCRATCH / "sheets"
LONG_SIDE = 1568  # what a vision model keeps
DEFAULT_LAYOUT = "3x2"
RED = (214, 20, 20)
BLUE = (20, 60, 160)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
CROP_ZOOM = 3.0  # pixels per point of a heading crop (capped so that the width stays under LONG_SIDE... see crop_zoom)
CROP_MIN_SPACES = 4.0  # a crop above a línea is at least this many staff spaces high


def font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(FONT, max(8, int(px)))
    except OSError:
        return ImageFont.load_default(max(8, int(px)))


def book_path(pid: str) -> Path:
    for p in all_pdfs():
        if pdf_id(p) == pid:
            return p
    raise SystemExit(f"no PDF with id {pid!r}")


def load_seg(pid: str, path: Path, doc: pymupdf.Document, page: int) -> PageSegments:
    """The cached segmentation of a page (the live app segmenter when the cache has none)."""
    f = SEGMENTS / pid / f"p{page:04d}.json"
    if f.exists():
        return PageSegments.load(f)
    from aitu_backend.ocr.core.segment import segment_page
    return segment_page(str(path), page)


def render(doc: pymupdf.Document, page: int, zoom: float, clip: pymupdf.Rect | None = None) -> Image.Image:
    pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def draw_page(doc: pymupdf.Document, seg: PageSegments, page: int, cell_w: int, cell_h: int) -> Image.Image:
    """One page fitted in a cell (cell_w x cell_h), with its number and its numbered líneas."""
    pw, ph = doc[page - 1].rect.width, doc[page - 1].rect.height
    zoom = min(cell_w / pw, cell_h / ph)
    img = render(doc, page, zoom)
    d = ImageDraw.Draw(img, "RGBA")
    fl = font(max(11, round(img.height * 0.021)))
    for ln in seg.lineas:
        y = round(ln.ink[1] * zoom)
        d.line([(0, y), (img.width, y)], fill=RED + (150,), width=1)
        txt = str(ln.index)
        bb = d.textbbox((0, 0), txt, font=fl)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        y0 = min(max(0, y + 1), img.height - th - 4)
        d.rectangle([0, y0, tw + 5, y0 + th + 4], fill=(255, 255, 255, 235))
        d.text((2 - bb[0], y0 + 1 - bb[1]), txt, fill=RED, font=fl)
    fp = font(max(14, round(img.height * 0.045)))
    label = f"p{page}"
    bb = d.textbbox((0, 0), label, font=fp)
    d.rectangle([0, 0, bb[2] - bb[0] + 14, bb[3] - bb[1] + 10], fill=BLUE + (235,))
    d.text((7 - bb[0], 5 - bb[1]), label, fill=(255, 255, 255), font=fp)
    if not seg.lineas:
        fn = font(max(12, round(img.height * 0.03)))
        d.text((bb[2] - bb[0] + 26, 5 - bb[1]), "no staffs", fill=BLUE, font=fn)
    d.rectangle([0, 0, img.width - 1, img.height - 1], outline=(120, 120, 120), width=1)
    return img


def grid_size(cols: int, rows: int, aspect: float, gap: int = 8) -> tuple[int, int]:
    """The largest cell (w, h) of pages of height/width ``aspect`` so that the sheet has a long side of LONG_SIDE at most."""
    best = (100, int(100 * aspect))
    for cw in range(100, LONG_SIDE):
        ch = round(cw * aspect)
        w, h = cols * cw + (cols + 1) * gap, rows * ch + (rows + 1) * gap
        if max(w, h) > LONG_SIDE:
            break
        best = (cw, ch)
    return best


def make_sheets(pid: str, layout: str = DEFAULT_LAYOUT, pages: tuple[int, int] | None = None) -> list[Path]:
    cols, rows = (int(x) for x in layout.lower().split("x"))
    path = book_path(pid)
    doc = pymupdf.open(path)
    n = len(doc)
    first, last = pages or (1, n)
    aspects = sorted(doc[i].rect.height / doc[i].rect.width for i in range(first - 1, last))
    aspect = aspects[len(aspects) // 2]
    cw, ch = grid_size(cols, rows, aspect)
    gap = 8
    W, H = cols * cw + (cols + 1) * gap, rows * ch + (rows + 1) * gap
    out_dir = SHEETS / pid
    out_dir.mkdir(parents=True, exist_ok=True)
    per = cols * rows
    outs, index = [], []
    for s, start in enumerate(range(first, last + 1, per), 1):
        sheet = Image.new("RGB", (W, H), (235, 235, 235))
        ps = list(range(start, min(start + per, last + 1)))
        for k, p in enumerate(ps):
            seg = load_seg(pid, path, doc, p)
            im = draw_page(doc, seg, p, cw, ch)
            x, y = gap + (k % cols) * (cw + gap), gap + (k // cols) * (ch + gap)
            sheet.paste(im, (x, y))
        f = out_dir / f"sheet_{s:03d}.png"
        sheet.save(f, optimize=True)
        outs.append(f)
        index.append({"sheet": f.name, "pages": ps})
    (out_dir / "sheets.json").write_text(json.dumps({"pdf_id": pid, "layout": layout, "size": [W, H], "pages": n, "sheets": index}, indent=1))
    return outs


def crop_zoom(width_pt: float) -> float:
    """About 3 px per point, but the full-width crop stays within a vision model's long side."""
    return min(CROP_ZOOM, (LONG_SIDE - 8) / width_pt)


def crop(pid: str, page: int, above: int | None = None, with_line: bool = False) -> Path:
    path = book_path(pid)
    doc = pymupdf.open(path)
    out_dir = SHEETS / pid / "crops"
    out_dir.mkdir(parents=True, exist_ok=True)
    pg = doc[page - 1]
    pw, ph = pg.rect.width, pg.rect.height
    if above is None:
        zoom = min(LONG_SIDE / max(pw, ph), 2.0)
        img = render(doc, page, zoom)
        f = out_dir / f"p{page:04d}.png"
        img.save(f, optimize=True)
        return f
    seg = load_seg(pid, path, doc, page)
    lin = {ln.index: ln for ln in seg.lineas}
    if above not in lin:
        raise SystemExit(f"page {page} has no línea {above} (it has {sorted(lin)})")
    L = lin[above]
    space = seg.space or 5.0
    # down to the top staff line (a sliver of it, so that the reader sees where the music starts): the composer name and the
    # tempo word sit between the red line of a sheet (the top of the ink) and the staff, and belong to what the reader must see
    y1 = min(ph, L.box[1] + 0.4 * space)
    prev = lin.get(above - 1)
    y0 = prev.ink[3] if prev else 0.0
    if y1 - y0 < CROP_MIN_SPACES * space:
        y0 = max(0.0, y1 - CROP_MIN_SPACES * space)
    if with_line:  # also the línea itself: a number printed at the start of its staff (a piece number) is not above it
        y1 = min(ph, L.ink[3])
    zoom = crop_zoom(pw)
    img = render(doc, page, zoom, pymupdf.Rect(0, y0, pw, y1))
    f = out_dir / f"p{page:04d}_above{above:02d}{'_line' if with_line else ''}.png"
    img.save(f, optimize=True)
    return f


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--pdf-id", required=True)
    s.add_argument("--layout", default=DEFAULT_LAYOUT, help="COLSxROWS pages per sheet (default 3x2)")
    s.add_argument("--pages", help="A-B: only these pages (default all)")
    c = sub.add_parser("crop")
    c.add_argument("--pdf-id", required=True)
    c.add_argument("--page", type=int, required=True)
    c.add_argument("--above", type=int, help="línea: the space above it (high resolution); without: the whole page")
    c.add_argument("--with-line", action="store_true", help="with --above: down to the bottom of the línea too (a number at its staff)")
    a = ap.parse_args()
    if a.cmd == "sheet":
        pr = tuple(int(x) for x in a.pages.split("-")) if a.pages else None
        outs = make_sheets(a.pdf_id, a.layout, pr)
        print(f"{len(outs)} sheets in {outs[0].parent}")
    else:
        print(crop(a.pdf_id, a.page, a.above, a.with_line))


if __name__ == "__main__":
    sys.exit(main())
