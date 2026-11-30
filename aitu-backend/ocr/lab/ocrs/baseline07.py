"""The OCR of today, the reader of implementation 07 (``aitu_backend.omr``), as an OCR of the benchmark: the baseline (plan task 2.7).

For each page that holds crops, the reader reads the page once (``reader.read_pdf`` on that page alone, ``ties=False``, the staff size of
the whole PDF as in the app), and what it found is kept in ``<cache>/<pdf>/p<page>.json`` (``baseline07_page``; ``p<page>.f1`` is its
reading in the F1 bars view, to look at). A second run reads no page again. Each crop is then cut out of the page record and written as an
annotation (``baseline07_ann``). A crop whose page fails, or whose box holds no pentagrama of the reader, is left out (the runner counts it).

A page is read alone, with no state from the page before (the clefs, the key and the bar length the reader carries in ``read_pdf``): that is
the reader's behaviour on one page. With the state, a page that starts with no clef or key printed would start from the key and clefs of the
page before instead of treble, bass and no key, and the bar length vote would start from the page before.

Options (keyword arguments, or the environment for the runner, which passes none): ``device`` (``AITU_B07_DEVICE``, default ``cpu``),
``threads`` (``AITU_B07_THREADS``, torch threads, default 4), ``models`` (``AITU_OMR_MODELS``, default ``/mnt/ssd2/aimpromptu/home/omr``),
``cache`` (``AITU_B07_CACHE``, default ``/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07``), ``use_levels`` (``AITU_B07_LEVELS``, default 1:
the líneas gruesas the reader measured at each stem tip, when they agree with its figure; 0: the short form of its figures only).
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

from aitu_ocr.dataset import Crop
from lab.ocrs import baseline07_ann, baseline07_page

MODELS = Path("/mnt/ssd2/aimpromptu/home/omr")
CACHE = Path("/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07")
PDF_DIRS = [
    Path("/home/david/Documents/projects/music/chopin"),
    Path("/mnt/ssd2/aimpromptu/ocr/partituras/Chopin/archive"),
    Path("/mnt/ssd2/aimpromptu/ocr/partituras"),
]


def find_pdf(name: str) -> Path:
    """The PDF of a crop's ``pdf`` (a file name, a path below ``partituras``, or a ``pdf_id`` of the inventory): the Chopin folders first, then any file of that name."""
    for d in PDF_DIRS:
        if (d / name).is_file():
            return d / name
    hits = sorted(PDF_DIRS[-1].rglob(Path(name).name))
    if hits:
        return hits[0]
    row = _inventory().get(name)
    if row and (PDF_DIRS[-1] / row).is_file():
        return PDF_DIRS[-1] / row
    raise FileNotFoundError(f"no PDF {name} in {', '.join(map(str, PDF_DIRS))}, and it is not a pdf_id of the inventory")


def _inventory() -> dict[str, str]:
    """``pdf_id`` -> path below ``partituras``, from the inventory of the dataset (empty when it is missing)."""
    import csv

    f = Path(__file__).resolve().parents[2] / "dataset" / "inventory" / "pdfs.csv"
    if not f.is_file():
        return {}
    with open(f, newline="") as fh:
        return {r["pdf_id"]: r["path"] for r in csv.DictReader(fh)}


def cache_folder(cache: Path, pdf: str) -> Path:
    return cache / pdf.replace("/", "__")


class _Models:
    """The networks, loaded at the first page that is not in the cache."""

    def __init__(self, folder: Path, device: str, threads: int):
        self.folder, self.device, self.threads, self._m = folder, device, threads, None

    def get(self):
        if self._m is None:
            import torch

            from aitu_backend.omr import models

            torch.set_num_threads(self.threads)
            self._m = models.load(self.folder, device=self.device)
        return self._m


def page_record(pdf: str, page: int, nets: _Models, cache: Path, log=print) -> dict:
    """The record of one page: from the cache, or read now and kept."""
    folder = cache_folder(cache, pdf)
    stem = folder / f"p{page}"
    path = stem.with_suffix(".json")
    if path.is_file():
        record = json.loads(path.read_text())
        if record.get("version") == baseline07_page.RECORD_VERSION:
            return record
    source = find_pdf(pdf)
    space = baseline07_page.pdf_space(source, folder)
    t0 = time.perf_counter()
    record, reading = baseline07_page.read_page(source, page, nets.get(), space, device=nets.device)
    baseline07_page.save(record, reading, stem)
    log(f"baseline07: {pdf} p{page} read in {time.perf_counter() - t0:.1f} s ({nets.device})")
    return record


def read(
    crops: list[Crop],
    images_root: Path,
    device: str | None = None,
    threads: int | None = None,
    models: Path | None = None,
    cache: Path | None = None,
    use_levels: bool | None = None,
    **options,
) -> dict[str, str]:
    env = os.environ.get
    device = device or env("AITU_B07_DEVICE", "cpu")
    threads = int(threads or env("AITU_B07_THREADS", "4"))
    cache = Path(cache or env("AITU_B07_CACHE", str(CACHE)))
    if use_levels is None:
        use_levels = env("AITU_B07_LEVELS", "1") != "0"
    nets = _Models(Path(models or env("AITU_OMR_MODELS", str(MODELS))), device, threads)
    log = lambda m: print(m, file=sys.stderr, flush=True)  # noqa: E731
    by_page: dict[tuple[str, int], list[Crop]] = {}
    for c in crops:
        by_page.setdefault((c.pdf, c.page), []).append(c)
    out: dict[str, str] = {}
    for (pdf, page), cs in by_page.items():
        try:
            record = page_record(pdf, page, nets, cache, log)
        except Exception as exc:
            log(f"baseline07: {pdf} p{page} failed: {exc!r}")
            folder = cache_folder(cache, pdf)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"p{page}.error.txt").write_text(traceback.format_exc())
            continue
        for c in cs:
            try:
                text = baseline07_ann.annotation_text(record, c, use_levels)
            except Exception as exc:
                log(f"baseline07: crop {c.id} failed: {exc!r}")
                continue
            if text is not None:
                out[c.id] = text
    return out
