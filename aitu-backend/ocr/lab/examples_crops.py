"""Rebuild the crops of the 20 worked examples of the annotation format (implementation 08, Phase 2) from the PDFs.

Reads ``ocr/dataset/examples/crops.jsonl`` (one crop per line). For every crop it renders the page of the PDF as grey at the crop's ``dpi``
(PyMuPDF, ``get_pixmap(dpi=..., colorspace=GRAY)``) and writes two PNG files into ``--out``:

* ``image`` (``<id>.png``): the crop, pixels ``box`` = [x0, y0, x1, y1] of the page at that dpi (x1 and y1 excluded);
* ``linea_image`` (``<id>.linea.png``): the whole línea that holds the crop, pixels ``linea_box``.

The images never go into git; this script makes them again. With ``--check`` it writes nothing and compares the pixels with the files that
are already in ``--out`` (exit code 1 when one is missing or differs).

A PDF is looked up by its ``pdf`` name in the ``--pdf-dir`` folders, in order: the 17 Chopin volumes, the archive that holds Op. 2, then the
``partituras`` folder for the names of other composers (``Brahms/works_2.pdf``).

Run (from ``aitu-backend``)::

    taskset -c 16-31 uv run python ocr/lab/examples_crops.py
    taskset -c 16-31 uv run python ocr/lab/examples_crops.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

HERE = Path(__file__).resolve().parent
CROPS = HERE.parent / "dataset" / "examples" / "crops.jsonl"
OUT = Path("/mnt/ssd2/aimpromptu/ocr/crops/phase2-examples")
PDF_DIRS = [
    Path("/home/david/Documents/projects/music/chopin"),
    Path("/mnt/ssd2/aimpromptu/ocr/partituras/Chopin/archive"),
    Path("/mnt/ssd2/aimpromptu/ocr/partituras"),  # names like "Brahms/works_2.pdf"
]


def find_pdf(name: str, dirs: list[Path]) -> Path:
    for d in dirs:
        p = d / name
        if p.is_file():
            return p
    raise FileNotFoundError(f"{name} is in none of {', '.join(str(d) for d in dirs)}")


def render_page(pdf: Path, page: int, dpi: int) -> np.ndarray:
    """Grey page as uint8 array (rows, columns); page counted from 1."""
    with pymupdf.open(pdf) as doc:
        pix = doc[page - 1].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()


def cut(page_img: np.ndarray, box: list[int]) -> np.ndarray:
    x0, y0, x1, y1 = box
    h, w = page_img.shape
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise ValueError(f"box {box} is outside the page ({w} x {h})")
    return page_img[y0:y1, x0:x1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--crops", type=Path, default=CROPS)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--pdf-dir", type=Path, action="append", help="folder with the PDFs (repeatable; default: the Chopin folders)")
    ap.add_argument("--check", action="store_true", help="compare with the images in --out instead of writing them")
    args = ap.parse_args()
    dirs = args.pdf_dir or PDF_DIRS

    examples = [json.loads(line) for line in args.crops.read_text().splitlines() if line.strip()]
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    cache: dict[tuple[str, int, int], np.ndarray] = {}
    bad = 0
    for ex in examples:
        key = (ex["pdf"], ex["page"], ex["dpi"])
        if key not in cache:
            cache[key] = render_page(find_pdf(ex["pdf"], dirs), ex["page"], ex["dpi"])
        page_img = cache[key]
        for name, box in ((ex["image"], ex["box"]), (ex["linea_image"], ex["linea_box"])):
            img = cut(page_img, box)
            path = args.out / name
            if args.check:
                if not path.is_file():
                    print(f"MISSING {path}")
                    bad += 1
                    continue
                old = np.array(Image.open(path).convert("L"))
                if old.shape != img.shape or not np.array_equal(old, img):
                    print(f"DIFFERS {path}")
                    bad += 1
            else:
                Image.fromarray(img).save(path)
        print(f"{'checked' if args.check else 'wrote'} {ex['id']}")
    print(f"{len(examples)} crops, {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
