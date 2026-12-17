"""The text reader of the work skeleton (implementation 09, Phase 3, task 3.3): a ``TextReader`` for ``split.py`` made of Tesseract.

It reads the printed headings above the first línea of a work or a part (title, opus, number, key, "Var. III", "II. Adagio"). The
engine is Tesseract 5 in-process through ``tesserocr`` (``pip install tesserocr``: its Linux wheel carries Tesseract 5.5 and
Leptonica; the language data come from the system, ``apt install tesseract-ocr-eng tesseract-ocr-deu ...``), or, when
``tesserocr`` is not importable, the ``tesseract`` command line.

Where the engine is found, in order:

1. ``tesserocr`` on ``sys.path``, or in the folder named by ``AITU_TESSEROCR_PATH`` (lab: a ``pip install --target`` of the wheel);
2. the ``tesseract`` executable: ``AITU_TESSERACT_BIN``, else the first one on ``PATH``.

The language data: ``AITU_TESSDATA`` (a folder with ``eng.traineddata`` ...), else ``TESSDATA_PREFIX``, else the usual system
folders. A missing engine or missing language data raises ``TextEngineMissing`` with the exact fix; nothing else in the package
needs this module.

What it reads (the lab comparison on the real headings of the dev books: ``ocr/lab/skeleton/ocrcmp``): a *strip* (the band of the page
from the staff of the línea before to the top staff line of the línea, whole page width, 150 dpi, page segmentation mode 11 "sparse
text") finds the headings far better than the boxes of ``signals.py`` alone, because the boxes miss lines. So ``read_boxes`` takes
any ``BoxRef`` as a rectangle of a page, and ``strip_ref`` makes the strip ``BoxRef`` of a línea from the signals. Lines under
``min_conf`` (the staff and the notes give junk lines of low confidence) are dropped.

``TesseractReader.read`` is the adapter of ``split.TextReader`` (one string per box). ``read_boxes`` gives the richer result
(lines with their box in PDF points and their confidence).
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from aitu_backend.skeleton.signals import LineaSignal, PageSignals
from aitu_backend.skeleton.split import BoxRef, STRIP_TRIM_SS, strip_ref

__all__ = ["TextEngineMissing", "OcrLine", "OcrResult", "TesseractReader", "strip_ref", "STRIP_TRIM_SS", "CachedReader", "save_cache",
           "load_cache", "ref_key", "tesseract_available", "DEFAULT_LANGS"]

DEFAULT_LANGS = "eng+deu+fra+ita+pol"  # English first: the language order of the model set, all five run on every crop
DEFAULT_DPI = 150.0
DEFAULT_PSM = 11  # sparse text: finds text lines scattered over a page with notes in it
MIN_CONF = 0.5  # lines of lower confidence (0-1) are junk (staff lines read as dashes, notes as letters)
MIN_ALNUM = 2  # a line needs at least this many letters or digits
SIDE_DPI = 300.0  # the box of a piece number is tiny: render it larger and read it as a single line
SIDE_PSM = 7
BORDER_PX = 14  # white border added to every crop (Tesseract wants a margin)
BOX_MARGIN_PT = 3.0  # around a box that is not a strip

TESSDATA_DIRS = ("/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata", "/usr/share/tessdata",
                 "/usr/local/share/tessdata", "/opt/homebrew/share/tessdata", "/usr/local/share/tesseract-ocr/5/tessdata")


class TextEngineMissing(RuntimeError):
    """The OCR engine (or its language data) is not installed; the message says what to install."""


# --------------------------------------------------------------------------------------------------------------------
# results


@dataclass(frozen=True)
class OcrLine:
    text: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1: PDF points of the page when read from a PDF region, else pixels
    conf: float  # 0-1


@dataclass
class OcrResult:
    ref: BoxRef | None
    lines: list[OcrLine] = field(default_factory=list)
    seconds: float = 0.0
    error: str = ""

    def text(self, min_conf: float = MIN_CONF, min_alnum: int = MIN_ALNUM, sep: str = " / ") -> str:
        """The lines worth keeping (confidence and letters) joined top to bottom."""
        keep = [ln.text for ln in self.lines if ln.conf >= min_conf and sum(c.isalnum() for c in ln.text) >= min_alnum]
        return sep.join(keep)


# --------------------------------------------------------------------------------------------------------------------
# finding the engine


def _try_tesserocr():
    """The ``tesserocr`` module, or None. ``AITU_TESSEROCR_PATH`` adds a folder to ``sys.path`` first."""
    extra = os.environ.get("AITU_TESSEROCR_PATH")
    if extra and extra not in sys.path:
        sys.path.append(extra)
    try:
        import tesserocr  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001 (not installed, or a broken library: both mean "not here")
        return None
    return tesserocr


def _tesseract_bin() -> str | None:
    b = os.environ.get("AITU_TESSERACT_BIN")
    if b:
        return b if Path(b).exists() else None
    return shutil.which("tesseract")


def _tessdata_dir(langs: str) -> str | None:
    """The folder that holds the first language's data (None: let Tesseract look in its own default)."""
    first = langs.split("+")[0] + ".traineddata"
    cands = [os.environ.get("AITU_TESSDATA"), os.environ.get("TESSDATA_PREFIX"), *TESSDATA_DIRS]
    b = _tesseract_bin()
    if b:  # the conda layout: <prefix>/bin/tesseract and <prefix>/share/tessdata
        cands.append(str(Path(b).resolve().parent.parent / "share" / "tessdata"))
    for c in cands:
        if c and (Path(c) / first).exists():
            return c
        if c and (Path(c) / "tessdata" / first).exists():
            return str(Path(c) / "tessdata")
    return None


def tesseract_available(langs: str = DEFAULT_LANGS) -> bool:
    """True when an engine and the data of every language are found (what ``TesseractReader`` needs)."""
    if _try_tesserocr() is None and _tesseract_bin() is None:
        return False
    d = _tessdata_dir(langs)
    return d is not None and all((Path(d) / f"{lg}.traineddata").exists() for lg in langs.split("+"))


_FIX = ("install the engine: `apt-get install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-fra tesseract-ocr-ita "
        "tesseract-ocr-pol` and `uv add tesserocr` (for the lab, set AITU_TESSEROCR_PATH, AITU_TESSDATA and/or AITU_TESSERACT_BIN)")


# --------------------------------------------------------------------------------------------------------------------
# the reader


class TesseractReader:
    """Tesseract on rectangles of the PDF pages. Cheap to build: the engine loads at the first read.

    ``threads`` crops are read at the same time, in that many worker processes (Tesseract does not speed up inside one process: 4 threads
    in it are as slow as 1, and rendering holds the GIL; ``threads=1`` reads in the calling process). ``dpi`` is the
    render resolution of a crop; ``psm`` the page segmentation mode; ``min_conf`` / ``min_alnum`` filter the lines that ``read`` returns.
    ``pdf_path`` maps the ``pdf_id`` of a ``BoxRef`` to a file (default: the library of the app, ``ocr.core.pdfs.pdf_path``).
    """

    engine = "tesseract"

    def __init__(self, langs: str = DEFAULT_LANGS, threads: int = 4, dpi: float = DEFAULT_DPI, psm: int = DEFAULT_PSM,
                 min_conf: float = MIN_CONF, min_alnum: int = MIN_ALNUM, tessdata: str | None = None,
                 pdf_path: Callable[[str], str | Path] | None = None):
        self.langs, self.threads, self.dpi, self.psm = langs, max(1, int(threads)), float(dpi), int(psm)
        self.min_conf, self.min_alnum = min_conf, min_alnum
        self._tessdata = tessdata
        self._pdf_path = pdf_path
        self._explicit: dict[str, str] = {}  # pdf_id -> path set by the caller (a PDF that is not in the library)
        self._docs = threading.local()
        self._local = threading.local()
        self._lock = threading.Lock()
        self._tr = None  # the tesserocr module once loaded
        self._mode = ""  # "tesserocr" or "cli"
        self._data: str | None = None
        self._pool: ProcessPoolExecutor | None = None

    # -- engine -------------------------------------------------------------------------------------------------------

    def _load(self) -> None:
        with self._lock:
            if self._mode:
                return
            os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # one thread inside each Tesseract; the parallelism is across crops
            tr = _try_tesserocr()
            binary = _tesseract_bin()
            if tr is None and binary is None:
                raise TextEngineMissing(f"no Tesseract found: {_FIX}")
            data = self._tessdata or _tessdata_dir(self.langs)
            if data is None:
                raise TextEngineMissing(f"no tessdata folder with {self.langs.split('+')[0]}.traineddata: {_FIX}")
            missing = [lg for lg in self.langs.split("+") if not (Path(data) / f"{lg}.traineddata").exists()]
            if missing:
                raise TextEngineMissing(f"tessdata {data} lacks {', '.join(missing)}: apt-get install "
                                        + " ".join(f"tesseract-ocr-{m}" for m in missing))
            self._data = data
            self._tr, self._mode = (tr, "tesserocr") if tr is not None else (None, "cli")
            self._binary = binary

    def _api(self):
        api = getattr(self._local, "api", None)
        if api is None:
            tr = self._tr
            api = tr.PyTessBaseAPI(path=self._data, lang=self.langs, psm=tr.PSM.SPARSE_TEXT, oem=tr.OEM.LSTM_ONLY)
            self._local.api = api
        return api

    @property
    def mode(self) -> str:
        self._load()
        return self._mode

    # -- reading an image -----------------------------------------------------------------------------------------------

    def read_image(self, image, psm: int | None = None) -> list[OcrLine]:
        """Text lines of a grey or RGB image (PIL image or numpy array): box in pixels, confidence 0-1, top to bottom. ``psm``: the
        page segmentation mode of this read (default: the reader's)."""
        from PIL import Image

        self._load()
        im = image if isinstance(image, Image.Image) else Image.fromarray(np.asarray(image))
        im = im.convert("L")
        return self._read_tesserocr(im, psm or self.psm) if self._mode == "tesserocr" else self._read_cli([im], psm or self.psm)[0]

    def _read_tesserocr(self, im, psm: int) -> list[OcrLine]:
        tr = self._tr
        api = self._api()
        api.SetPageSegMode({3: tr.PSM.AUTO, 4: tr.PSM.SINGLE_COLUMN, 6: tr.PSM.SINGLE_BLOCK, 7: tr.PSM.SINGLE_LINE,
                            8: tr.PSM.SINGLE_WORD, 11: tr.PSM.SPARSE_TEXT, 12: tr.PSM.SPARSE_TEXT_OSD}.get(psm, tr.PSM.SPARSE_TEXT))
        api.SetImage(im)
        api.Recognize()
        out: list[OcrLine] = []
        it = api.GetIterator()
        if it is None:
            return out
        level = tr.RIL.TEXTLINE
        while True:
            txt = (it.GetUTF8Text(level) or "").strip()
            if txt:
                bb = it.BoundingBox(level) or (0, 0, 0, 0)
                out.append(OcrLine(txt, (float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3])), round(it.Confidence(level) / 100.0, 4)))
            if not it.Next(level):
                break
        out.sort(key=lambda ln: (ln.box[1] // 10, ln.box[0]))
        return out

    def _read_cli(self, ims: Sequence, psm: int | None = None) -> list[list[OcrLine]]:
        """The command line on a list of images in one process (a file of paths): one TSV, page by page."""
        with tempfile.TemporaryDirectory(prefix="aitu-ocr-") as td:
            paths = []
            for i, im in enumerate(ims):
                p = Path(td) / f"{i:04d}.png"
                im.save(p)
                paths.append(str(p))
            lst = Path(td) / "list.txt"
            lst.write_text("\n".join(paths) + "\n")
            env = dict(os.environ, OMP_THREAD_LIMIT="1", TESSDATA_PREFIX=str(self._data))
            r = subprocess.run([self._binary, str(lst), "stdout", "-l", self.langs, "--psm", str(psm or self.psm), "--tessdata-dir",
                                str(self._data), "tsv"], capture_output=True, text=True, env=env, timeout=600)
        if r.returncode != 0:
            raise TextEngineMissing(f"tesseract failed ({r.returncode}): {r.stderr.strip()[:300]}")
        pages: dict[int, dict[tuple, list]] = {}
        for row in r.stdout.splitlines()[1:]:
            c = row.split("\t")
            if len(c) < 12 or c[0] != "5":  # level 5: words
                continue
            pg = int(c[1])
            pages.setdefault(pg, {}).setdefault((c[2], c[3], c[4]), []).append(c)
        out: list[list[OcrLine]] = []
        for i in range(len(ims)):
            lines = []
            for words in pages.get(i + 1, {}).values():
                words = [w for w in words if w[11].strip()]
                if not words:
                    continue
                x0 = min(int(w[6]) for w in words)
                y0 = min(int(w[7]) for w in words)
                x1 = max(int(w[6]) + int(w[8]) for w in words)
                y1 = max(int(w[7]) + int(w[9]) for w in words)
                conf = [max(float(w[10]), 0.0) / 100.0 for w in words]
                lines.append(OcrLine(" ".join(w[11] for w in words), (float(x0), float(y0), float(x1), float(y1)), round(sum(conf) / len(conf), 4)))
            lines.sort(key=lambda ln: (ln.box[1] // 10, ln.box[0]))
            out.append(lines)
        return out

    # -- reading rectangles of PDF pages ------------------------------------------------------------------------------

    def set_path(self, pdf_id: str, path: str | Path) -> None:
        """Say which file a ``pdf_id`` is (a PDF that is not in the library, or two files whose ids collide)."""
        self._explicit[pdf_id] = str(path)

    def _path_of(self, pdf_id: str) -> str:
        """The file of a ``pdf_id``, looked up each time: never remembered, so a file that was renamed or whose id now names another
        one is not read from a stale answer."""
        p = self._explicit.get(pdf_id)
        if p is None:
            if self._pdf_path is not None:
                p = str(self._pdf_path(pdf_id))
            else:
                from aitu_backend.ocr.core.pdfs import pdf_path

                p = str(pdf_path(pdf_id))
        return p

    def _doc(self, path: str):
        """The open document of a file. Kept by the file itself (path, size, modification time), not by its id: a reader that lives
        across books and across edits of a file always reads the file as it is now."""
        import pymupdf

        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime_ns)
        docs = getattr(self._docs, "d", None)
        if docs is None:
            docs = self._docs.d = {}
        d = docs.get(key)
        if d is None:
            for k in [k for k in docs if k[0] == path]:  # an older state of the same file
                docs.pop(k).close()
            d = docs[key] = pymupdf.open(path)
        return d

    def render(self, ref: BoxRef, dpi: float | None = None):
        """The grey crop of a ``BoxRef`` (PIL image, white border, ``dpi``) and its zoom (pixels per point). A ``strip`` is cut as it is,
        any other box gets ``BOX_MARGIN_PT`` around it."""
        import pymupdf
        from PIL import Image, ImageOps

        m = 0.0 if ref.region == "strip" else BOX_MARGIN_PT
        x0, y0, x1, y1 = ref.box
        z = (dpi or self.dpi) / 72.0
        page = self._doc(ref.path or self._path_of(ref.pdf_id))[ref.page - 1]
        clip = pymupdf.Rect(x0 - m, y0 - m, x1 + m, y1 + m) & page.rect
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
        im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        return ImageOps.expand(im, border=BORDER_PX, fill=255), z, (clip.x0, clip.y0)

    def read_one(self, ref: BoxRef) -> OcrResult:
        t0 = time.perf_counter()
        try:
            small = ref.region == "side"  # a piece number at the side of a staff: one to three characters, read as one line, larger
            im, z, (ox, oy) = self.render(ref, SIDE_DPI if small else None)
            lines = self.read_image(im, SIDE_PSM if small else None)
        except TextEngineMissing:
            raise
        except Exception as e:  # noqa: BLE001 (one bad box must not stop a book: it reads as "no text")
            return OcrResult(ref, [], time.perf_counter() - t0, f"{type(e).__name__}: {e}")
        pts = [OcrLine(ln.text, ((ln.box[0] - BORDER_PX) / z + ox, (ln.box[1] - BORDER_PX) / z + oy, (ln.box[2] - BORDER_PX) / z + ox,
                                 (ln.box[3] - BORDER_PX) / z + oy), ln.conf) for ln in lines]
        return OcrResult(ref, pts, time.perf_counter() - t0)

    def read_boxes(self, boxes: Sequence[BoxRef]) -> list[OcrResult]:
        """One ``OcrResult`` per box, same order (the boxes are read ``threads`` at a time)."""
        self._load()
        if not boxes:
            return []
        ids = {b.pdf_id for b in boxes if not b.path}  # the file of each book is looked up once per call, and sent with the box
        if ids:
            where = {i: self._path_of(i) for i in ids}
            boxes = [b if b.path else dataclasses.replace(b, path=where[b.pdf_id]) for b in boxes]
        if self.threads == 1 or len(boxes) < 3:
            return [self.read_one(b) for b in boxes]
        if self._pool is None:
            cfg = {"langs": self.langs, "dpi": self.dpi, "psm": self.psm, "min_conf": self.min_conf, "min_alnum": self.min_alnum,
                   "tessdata": self._tessdata, "pdf_path": self._pdf_path}
            self._pool = ProcessPoolExecutor(self.threads, mp_context=multiprocessing.get_context("spawn"), initializer=_worker_init,
                                             initargs=(cfg,))
        return list(self._pool.map(_worker_read, boxes, chunksize=max(1, len(boxes) // (self.threads * 4))))

    def read(self, boxes: Sequence[BoxRef]) -> list[str]:
        """The ``split.TextReader`` adapter: the text of each box (its lines joined with " / ", the junk lines left out)."""
        return [r.text(self.min_conf, self.min_alnum) for r in self.read_boxes(boxes)]

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            self._pool = None


_WORKER: TesseractReader | None = None


def _worker_init(cfg: dict) -> None:
    global _WORKER
    _WORKER = TesseractReader(threads=1, **cfg)


def _worker_read(ref: BoxRef) -> OcrResult:
    assert _WORKER is not None
    return _WORKER.read_one(ref)


# --------------------------------------------------------------------------------------------------------------------
# a cache of what was read (the lab trains and tests on the same text the app would read, without reading it again)


def ref_key(ref: BoxRef) -> str:
    """The cache key of a read: page, línea, region and the box to a tenth of a point."""
    return f"{ref.page}|{ref.linea}|{ref.region}|" + ",".join(f"{v:.1f}" for v in ref.box)


class CachedReader:
    """A ``TextReader`` that answers from a dict ``{ref_key: [OcrLine]}`` of one book (a box that is not in it reads as no text;
    ``misses`` counts them). It has the same ``read_boxes`` / ``read`` as ``TesseractReader``, so ``split`` uses its strips."""

    engine = "cache"

    def __init__(self, entries: dict[str, list[OcrLine]], min_conf: float = MIN_CONF, min_alnum: int = MIN_ALNUM):
        self.entries, self.min_conf, self.min_alnum = entries, min_conf, min_alnum
        self.misses = 0

    def read_boxes(self, boxes: Sequence[BoxRef]) -> list[OcrResult]:
        out = []
        for b in boxes:
            lines = self.entries.get(ref_key(b))
            if lines is None:
                self.misses += 1
            out.append(OcrResult(b, list(lines or [])))
        return out

    def read(self, boxes: Sequence[BoxRef]) -> list[str]:
        return [r.text(self.min_conf, self.min_alnum) for r in self.read_boxes(boxes)]


def save_cache(path: str | Path, entries: dict[str, list[OcrLine]]) -> None:
    import json

    rows = {k: [[ln.text, [round(v, 1) for v in ln.box], ln.conf] for ln in v] for k, v in entries.items()}
    Path(path).write_text(json.dumps(rows, ensure_ascii=False))


def load_cache(path: str | Path) -> dict[str, list[OcrLine]]:
    import json

    rows = json.loads(Path(path).read_text())
    return {k: [OcrLine(t, tuple(b), c) for t, b, c in v] for k, v in rows.items()}
