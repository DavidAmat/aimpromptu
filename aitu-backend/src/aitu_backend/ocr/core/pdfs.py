# Copied from aitu-backend/ocr/aitu_ocr/pdfs.py by ocr/lab/export_app.py (lab commit a74a27a5a610). Do not edit: change the lab and copy again.
"""Where the PDFs and the data of implementation 08 are, and the id of each PDF (08-plan section 2.1).

The id of a PDF is its path below ``PARTITURAS``, lowercased, without ``.pdf``, with ``/`` turned into ``__`` and
every character outside ``[a-z0-9_-]`` turned into ``-``. Example:
``Chopin/archive/chopin_op2_variations.pdf`` -> ``chopin__archive__chopin_op2_variations``.
Every file of the dataset names a PDF by this id, so never change the rule.
"""

from __future__ import annotations

import re
from pathlib import Path

DATA = Path("/mnt/ssd2/aimpromptu/ocr")
PARTITURAS = DATA / "partituras"  # the PDFs of the user (not in git)
PAGES = DATA / "pages"  # page images rebuilt from the PDFs
CROPS = DATA / "crops"
RENDERS = DATA / "renders"
MODELS = DATA / "models"
RUNS = DATA / "runs"

OCR_ROOT = Path(__file__).resolve().parents[1]  # aitu-backend/ocr
DATASET = OCR_ROOT / "dataset"  # text of the dataset (in git)
GALLERY = OCR_ROOT.parents[1] / "context/implementations/08-ocr-best/gallery"  # served as http://192.168.0.112:8099/08/
GALLERY_URL = "http://192.168.0.112:8099/08"


def pdf_id(path: str | Path) -> str:
    """The id of a PDF from its path (absolute below PARTITURAS, or relative to it)."""
    p = Path(path)
    if p.is_absolute():
        p = p.relative_to(PARTITURAS)
    s = str(p.with_suffix("")).lower().replace("/", "__")
    return re.sub(r"[^a-z0-9_-]", "-", s)


def all_pdfs() -> list[Path]:
    """Every PDF below PARTITURAS, sorted by path (hidden files such as .DS_Store are left out)."""
    return sorted(p for p in PARTITURAS.rglob("*.pdf") if not any(part.startswith(".") for part in p.parts))


def pdf_path(pid: str) -> Path:
    """The path of a PDF from its id."""
    for p in all_pdfs():
        if pdf_id(p) == pid:
            return p
    raise KeyError(f"no PDF with id {pid!r} below {PARTITURAS}")
