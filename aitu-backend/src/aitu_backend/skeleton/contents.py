"""The printed table of contents of a big music PDF (implementation 09, Phase 3, task 3.7).

Many collected volumes print a table of contents (Inhalt, Contents, Table, Index, Sommaire): the works with their titles, catalogue
numbers and the printed page numbers. Mapped to PDF pages it is evidence, independent of the layout, of where the works start. This
module finds the contents pages, reads them, parses the entries and maps the printed pages to PDF pages. It is optional evidence for
the decoder: a book without contents gives an empty list.

    entries = read_contents(pdf_path, book_signals, reader)          # list[ContentsEntry]
    nums = page_numbers(pdf_path, book_signals, reader)              # {pdf_page: PageNumber}: the printed number of the music pages
    res = read_contents_full(pdf_path, book_signals, reader)         # ContentsResult: pages, entries, numbers, offset segments, seconds

How it works:

1. **Which pages**: the pages of kind ``contents`` (``split.page_kinds``: short staves, or a contents word in the big boxes) and the other
   pages without staves that carry many lines of text; each is read and *checked* (``ContentsPage``): enough lines that end with a page
   number, mostly in order, or a contents word at the top.
2. **Reading** (Tesseract, ``reader.read_image``): *tabular* pages whole, 200 dpi, page segmentation mode 3 (blocks and columns:
   a row of the table stays a line, a two-column table stays two columns), with the staff lines erased first so that incipits do not
   make junk lines. Pages of *incipits* (Chopin editions: a short staff for each piece, the title above it, the page number at its right
   end, no text line holds both) are read by the pieces of the page: the staff blocks are found in the image (long horizontal runs),
   and the strip at the right of each is read as the page number, the strip at the left as the number of the piece, the band above as the
   title and the opus.
3. **Parsing** (``parse_contents_line``): ``"Op. 9. Variationen über ein Thema ....... 104"`` -> title, opus / catalogue (``heading.parse_heading``),
   key, printed page. Dot leaders, ``Pag.`` / ``Seite`` marks, a list number at the start (``3. Allegro``), a line wrapped over two rows,
   a header with no page (``Op. 10. Balladen``, whose page is the page of its first sub-entry) and the level (a sub-entry is indented
   or starts with ``N°``) are handled. A page number that breaks the order between two neighbours that agree is dropped.
4. **Printed page of every music page** (``page_numbers``): the small boxes of the page margins (``PageSignals``: ``margin``, a few letters,
   recurring ones first) are read as one line each (``reader.read_boxes``, 300 dpi, mode 7); a box that reads as 1-3 digits is the number.
5. **Offset** (``fit_offsets``): ``pdf_page - printed`` is constant inside a stretch of the volume. A Viterbi pass over the reads, with
   a price for a change of offset, gives the stretches (monotone, piecewise constant) and throws the misreads out. ``map_printed`` maps an
   entry's printed page to a PDF page with them (inside a stretch, in the gap between two, before the first or after the last). With no
   number read at all, the offset is *guessed*: the first entry is on the first music page (``evidence.mapping == "guess"``, low
   confidence).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from aitu_backend.skeleton.heading import parse_heading, roman_to_int, strip_accents
from aitu_backend.skeleton.signals import BookSignals, PageSignals, TextBox
from aitu_backend.skeleton.split import BoxRef, page_kinds

__all__ = ["ContentsEntry", "ContentsPage", "PageNumber", "Segment", "ContentsResult", "read_contents", "read_contents_full",
           "page_numbers", "parse_contents_line", "parse_rows", "fit_offsets", "map_printed", "find_contents_pages",
           "candidate_pages", "number_candidates"]

PAGE_DPI = 200.0  # tabular pages (text 8-12 pt: 28-30 px an x-height is plenty for Tesseract)
INCIPIT_DPI = 300.0  # the strips around the incipits: small numbers
PAGE_PSM = 3  # blocks, columns: a row of the table stays a line (psm 11 splits the number from its title, psm 4 joins two columns)
MIN_LINE_CONF = 0.35
MAX_PAGES = 24  # contents candidates read in one book
CHANGE_PRICE = 3.0  # Viterbi price of a change of offset against one misread
MIN_SEGMENT = 2  # a stretch needs this many reads, or its reads are misreads
GUESS_CONF = 0.25

_CONTENTS_WORDS = re.compile(r"\b(contents?|inhalt|inhaltsverzeichnis|index|table|sommaire|indice|índice|contenido|inhoud|obsah|tabla|"
                             r"table\s+des\s+mati[eè]res|verzeichnis)\b", re.I)
_PAGE_WORDS = re.compile(r"^(pag|page|seite|pagina|página|s)\.?$", re.I)


# --------------------------------------------------------------------------------------------------------------------
# data


@dataclass
class ContentsEntry:
    title: str  # the printed text of the entry, enumerator and leaders cut
    opus: str | None  # "9", "28a", "21" (``heading.parse_heading``); None when none is printed
    number: str | None  # "No. 2" -> "2"; else the list number at the start of the line ("3. Allegro" -> "3")
    printed_page: int | None  # the printed page number of the entry (None: a header with no page, or a page dropped as a misread)
    pdf_page: int | None  # the PDF page it maps to (None: not mapped)
    level: int  # 0 a work (or a header), 1 an indented sub-entry (a numbered piece under a header, a movement)
    conf: float  # 0-1: the OCR confidence of the line, lowered by an unsure mapping
    evidence: dict = field(default_factory=dict)  # {"page", "box", "text", "source", "mapping", "offset", ...}
    catalogue: str | None = None  # "K 331", "D 899", "BWV 846" ...
    key: str | None = None

    def to_json(self) -> dict:
        return {"title": self.title, "opus": self.opus, "number": self.number, "printed_page": self.printed_page,
                "pdf_page": self.pdf_page, "level": self.level, "conf": round(self.conf, 3), "evidence": self.evidence,
                "catalogue": self.catalogue, "key": self.key}


@dataclass
class ContentsPage:
    page: int  # PDF page
    kind: str  # tabular, incipit
    score: float  # how contents-like (0-1)
    is_contents: bool
    n_rows: int = 0  # rows with a page number
    has_word: bool = False
    seconds: float = 0.0
    entries: list[ContentsEntry] = field(default_factory=list)


@dataclass
class PageNumber:
    page: int  # PDF page
    value: int | None  # the printed number read (None: nothing read)
    text: str = ""
    conf: float = 0.0
    box: list[float] = field(default_factory=list)
    outlier: bool = False  # set by ``read_contents_full``: the read disagrees with the offset of its stretch
    alts: list[int] = field(default_factory=list)  # every number the candidate boxes of the page read as (``value`` is the best of them)


@dataclass
class Segment:
    offset: int  # pdf_page - printed
    pdf0: int  # first / last PDF page with a read in the stretch
    pdf1: int
    p0: int  # smallest / largest printed number read in it
    p1: int
    n: int  # reads that agree


@dataclass
class ContentsResult:
    pages: list[ContentsPage]
    entries: list[ContentsEntry]
    numbers: dict[int, PageNumber]
    segments: list[Segment]
    seconds: dict[str, float]


# --------------------------------------------------------------------------------------------------------------------
# parsing a line of the table

_LEAD = r"[\s.·…_\-–—,:;'‘’`\"“”„‚|~•*]"
_TAIL = re.compile(r"^(?P<head>.*?)(?P<lead>" + _LEAD + r"*)(?P<mark>(?:pag|page|seite|pagina|s|p|pp)\.?\s*)?(?P<dit>[„”\"“,.]*)\s*"
                   r"(?P<num>\d{1,3}|[0-9OIl]{1,3})\s*$", re.I)
_ROMAN_TAIL = re.compile(r"^(?P<head>.*?)(?P<lead>" + _LEAD + r"{2,})(?P<num>[ivxlcdm]{1,7})\.?\s*$", re.I)
_ENUM = re.compile(r"^\s*(?P<n>\d{1,3})\s*[.)]\s*(?=\S)")
_ITEM = re.compile(r"^\s*(?:\d{1,3}\s*[.)]|N\s*[°º˚o0]\s*\.?\s*\d|N[°º˚]|No\.?\s*\d|Nr\.?\s*\d|Op\.?\s*\d|[IVX]{1,5}\s*[.)]\s|[a-z]\)\s)", re.I)
_NO_ITEM = re.compile(r"^\s*(?:N\s*[°º˚o0]|N[°º˚]|No\b|Nr\b)\s*\.?\s*[\dIVX]", re.I)
_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


def _clean_head(h: str) -> str:
    h = re.sub(r"\s*[.·…_]{2,}\s*$", "", h.strip())
    h = re.sub(r"[\s.·…_\-–—,:;|~•*]+$", "", h)
    h = re.sub(r"^[\s|~•*_]+", "", h)
    return re.sub(r"\s{2,}", " ", h)


def parse_contents_line(text: str) -> dict | None:
    """One row of a table of contents: ``{"head", "page", "strong", "enum"}`` or None.

    ``page`` is the trailing printed page number (an int; None for a Roman page of the front matter), ``head`` the text before it
    (leaders cut), ``strong`` is True when the number follows dot leaders or a ``Pag.`` / ``Seite`` mark (a number that ends a title by
    chance, ``Op. 10 N° 2``, has no leaders), ``enum`` the list number at the start of the line ("3. Allegro" -> "3") or None. A row
    with no trailing number returns the head only: ``{"head", "page": None, "strong": False, "enum", "pageless": True}``.
    """
    t = (text or "").replace(" ", " ").strip()
    if not t:
        return None
    t = re.sub(r"\s*\|\s*$", "", t)
    m = _TAIL.match(t)
    page: int | None = None
    strong = False
    head = t
    if m and any(c.isalpha() for c in m.group("head")):
        raw = m.group("num")
        digits = raw.translate(_DIGIT_FIX) if (not raw.isdigit() and any(c.isdigit() for c in raw)) else raw
        if digits.isdigit() and 0 < int(digits) < 1000:
            lead = m.group("lead") or ""
            leaders = len(re.findall(r"[.·…_]", lead)) >= 2 or "…" in lead
            mark = bool(m.group("mark")) or bool(m.group("dit"))
            wide = len(lead) >= 2 and not lead.isspace() or len(lead) >= 3
            page, head, strong = int(digits), m.group("head"), bool(leaders or mark or wide)
    if page is None:
        mr = _ROMAN_TAIL.match(t)
        if mr and any(c.isalpha() for c in mr.group("head")) and roman_to_int(mr.group("num")):
            return {"head": _clean_head(mr.group("head")), "page": None, "strong": True, "enum": None, "roman": True}
    head = _clean_head(head)
    em = _ENUM.match(head)
    enum = em.group("n") if em else None
    out = {"head": head, "page": page, "strong": strong, "enum": enum}
    if page is None:
        out["pageless"] = True
    return out


def _entry_fields(head: str) -> tuple[str, dict, str | None]:
    """(title, heading fields, list number) of the head of a row."""
    em = _ENUM.match(head)
    enum = em.group("n") if em else None
    title = head[em.end():] if em else head
    return title.strip(), parse_heading(head), enum


# --------------------------------------------------------------------------------------------------------------------
# rows -> entries


@dataclass
class _Row:
    text: str
    box: tuple[float, float, float, float]  # points
    conf: float


def _split_columns(rows: Sequence[_Row]) -> list[_Row]:
    """Tesseract joins the two columns of a table that sit close together with " | " (or not at all): cut at the bar."""
    out: list[_Row] = []
    for r in rows:
        if " | " in r.text:
            parts = [p.strip() for p in r.text.split(" | ") if p.strip()]
            n = sum(len(p) for p in parts) or 1
            x0, y0, x1, y1 = r.box
            acc = 0
            for p in parts:
                a, b = x0 + (x1 - x0) * acc / n, x0 + (x1 - x0) * (acc + len(p)) / n
                out.append(_Row(p, (a, y0, b, y1), r.conf))
                acc += len(p)
        else:
            out.append(r)
    return out


def _order_rows(rows: Sequence[_Row], width: float) -> list[tuple[_Row, str]]:
    """Reading order of a table, as ``(row, group)``: a row that crosses the middle of the page (a title, a one-column list) is read in
    its place; a run of rows that sit wholly in the left or the right half is one two-column band, read left column top to bottom, then
    the right one. ``group`` names the column the row is in (rows of one group share a left margin: the level is the indent in it)."""
    mid = width / 2.0
    tol = 0.03 * width
    out: list[tuple[_Row, str]] = []
    band, run = 0, []

    def flush():
        nonlocal band, run
        if run:
            # columns: the connected stretches of x that the rows cover (a gap that no row crosses separates two columns)
            iv = sorted((r.box[0], r.box[2]) for r in run)
            comps: list[list[float]] = []
            for a, b in iv:
                if comps and a <= comps[-1][1] + 0.015 * width:
                    comps[-1][1] = max(comps[-1][1], b)
                else:
                    comps.append([a, b])
            def col_of(r):
                c = (r.box[0] + r.box[2]) / 2
                return next((i for i, (a, b) in enumerate(comps) if a <= c <= b), 0)
            for ci in range(len(comps)):
                col = sorted([r for r in run if col_of(r) == ci], key=lambda r: r.box[1])
                out.extend((r, f"b{band}C{ci}") for r in col)
            band += 1
            run = []

    for r in sorted(rows, key=lambda r: (r.box[1], r.box[0])):
        w = r.box[2] - r.box[0]
        if r.box[0] < mid - tol and r.box[2] > mid + tol and (w >= 0.5 * width or (abs((r.box[0] + r.box[2]) / 2 - mid) <= 0.1 * width and not re.search(r"\d\s*$", r.text))):
            flush()
            out.append((r, f"w{band}"))
        else:
            run.append(r)
    flush()
    return out


def parse_rows(rows: Sequence[tuple[str, tuple[float, float, float, float], float]] | Sequence[_Row], width: float = 600.0,
               page: int = 0, strict: bool = False) -> list[ContentsEntry]:
    """Entries from the OCR rows of one contents page: ``(text, box in points, confidence)`` top to bottom (the module reorders
    two columns). Page numbers are not mapped here (``pdf_page`` None)."""
    rs = [r if isinstance(r, _Row) else _Row(r[0], tuple(r[1]), float(r[2])) for r in rows]
    ordered = _order_rows(_split_columns([r for r in rs if r.conf >= MIN_LINE_CONF or any(c.isdigit() for c in r.text)]), width)
    parsed = []
    for r, grp in ordered:
        p = parse_contents_line(r.text)
        if p is not None:
            parsed.append((r, p, grp))
    if not parsed:
        return []
    n_strong = sum(1 for _, p, _ in parsed if p.get("page") is not None and p["strong"])
    n_page = sum(1 for _, p, _ in parsed if p.get("page") is not None)
    lenient = not strict and n_strong < 0.3 * max(n_page, 1)  # no leaders on this page (a Henle table): a bare trailing number counts
    base: dict[str, float] = {}
    for r, _, grp in parsed:
        base[grp] = min(base.get(grp, 1e9), r.box[0])
    entries: list[ContentsEntry] = []
    pending: list[tuple[_Row, dict]] = []
    last_header: tuple[_Row, dict] | None = None
    for r, p, grp in parsed:
        indent = (r.box[0] - base.get(grp, r.box[0])) / max(width, 1.0)
        head = re.sub(r"(?:^|\s)(?:pag|page|seite)\b[.,]?", " ", p["head"], flags=re.I).strip()
        head = _clean_head(head)
        p = dict(p, head=head)
        if p.get("roman") or not re.search(r"[^\W\d_]{3}", head):
            continue
        has_page = p.get("page") is not None and (p["strong"] or lenient)
        if not has_page:
            if pending and min(pending[-1][0].box[3], r.box[3]) - max(pending[-1][0].box[1], r.box[1]) > 0.5 * (r.box[3] - r.box[1]):
                pr_, pp_ = pending.pop()  # the same line in two pieces ("Op. 116." and "Phantasien")
                r = _Row(pr_.text + " " + r.text, (min(pr_.box[0], r.box[0]), min(pr_.box[1], r.box[1]), max(pr_.box[2], r.box[2]),
                                                  max(pr_.box[3], r.box[3])), min(pr_.conf, r.conf))
                head = _clean_head(pp_["head"] + " " + head)
                indent = pp_["indent"]
                p = dict(p, head=head)
            if len(pending) >= 3:
                pending.pop(0)
            pending.append((r, p | {"indent": indent}))
            continue
        extra_children = None
        pr = pending[-1] if pending else None
        wrap = False
        if pr is not None and pr[0].box[3] > r.box[1] - 2.6 * max(r.box[3] - r.box[1], 1.0):
            if _ENUM.match(pr[1]["head"]) and not _ENUM.match(head) and not re.match(r"^\s*Op", head, re.I):
                wrap = True
        if wrap:
            head = (pr[1]["head"] + " " + head).strip()
            box = (min(pr[0].box[0], r.box[0]), pr[0].box[1], max(pr[0].box[2], r.box[2]), r.box[3])
            indent = pr[1]["indent"]
            pending.pop()
        else:
            box = r.box
        # a header with no page of its own right above: its page is this row's (the first sub-entry)
        header = None
        if pending:
            hd = pending[-1]
            if hd[0].box[3] > r.box[1] - 3.5 * max(r.box[3] - r.box[1], 1.0) and (re.match(r"^\s*Op", hd[1]["head"], re.I)
                                                                                    or _NO_ITEM.match(head) or indent > hd[1]["indent"] + 0.02):
                header = hd
        pending.clear()
        if header is not None:
            t, hf, en = _entry_fields(header[1]["head"])
            entries.append(ContentsEntry(t, _opus(hf), _num(hf, en), p["page"], None, 0, header[0].conf * 0.9,
                                         {"page": page, "box": [round(v, 1) for v in header[0].box], "text": header[0].text,
                                          "source": "ocr", "header": True, "page_from": "first sub-entry"},
                                         hf.get("catalogue"), hf.get("key")))
            last_header = header
        t, hf, en = _entry_fields(head)
        level = 1 if (indent > 0.025 and last_header is not None) or (header is not None) or (_NO_ITEM.match(head) and last_header) else 0
        if indent <= 0.012 and not _NO_ITEM.match(head) and header is None:
            last_header = None
        entries.append(ContentsEntry(t, _opus(hf), _num(hf, en), p["page"], None, level, r.conf,
                                     {"page": page, "box": [round(v, 1) for v in box], "text": r.text if not wrap else pr[0].text + " / " + r.text,
                                      "source": "ocr", "strong": bool(p["strong"])},
                                     hf.get("catalogue"), hf.get("key")))
    _drop_outliers(entries)
    return entries


def _opus(hf: dict) -> str | None:
    return hf.get("opus")


def _num(hf: dict, enum: str | None) -> str | None:
    return hf.get("number") or enum


_CONFUSED = {("1", "4"), ("1", "7"), ("3", "8"), ("5", "6"), ("0", "8"), ("6", "8"), ("3", "5"), ("4", "9"), ("2", "7"), ("1", "2"), ("0", "6")}


def _repair(v: int, lo: int, hi: int) -> int | None:
    """A page number that is out of order, read again as the one number between ``lo`` and ``hi`` that differs from it by one confusable
    digit (400 between 73 and 135 -> 100); None when there is not exactly one."""
    sv = str(v)
    found = set()
    for i, ch in enumerate(sv):
        for d in "0123456789":
            if d != ch and ((ch, d) in _CONFUSED or (d, ch) in _CONFUSED):
                t = sv[:i] + d + sv[i + 1:]
                if t[0] != "0" and lo <= int(t) <= hi:
                    found.add(int(t))
    return found.pop() if len(found) == 1 else None


def _drop_outliers(entries: list[ContentsEntry]) -> None:
    """A page number that is between neither of its two neighbours although they are in order is a misread: its page is dropped."""
    idx = [i for i, e in enumerate(entries) if e.printed_page is not None and not e.evidence.get("header")]
    vals = [entries[i].printed_page for i in idx]
    for k in range(1, len(idx) - 1):
        a, v, b = vals[k - 1], vals[k], vals[k + 1]
        if a is not None and b is not None and v is not None and a <= b and not (a <= v <= b):
            e = entries[idx[k]]
            e.evidence["printed_read"] = v
            fix = _repair(v, a, b)
            if fix is not None:
                e.evidence["repaired"] = f"page {v} read again as {fix} (between {a} and {b})"
                e.printed_page = fix
                e.conf *= 0.7
                vals[k] = fix
            else:
                e.evidence["dropped"] = f"page {v} between {a} and {b}"
                e.printed_page = None
                e.conf *= 0.3
    # the first / last entry against its single neighbour: a jump of more than 150 pages backwards inside a stretch
    if len(idx) >= 2:
        for k in (0, len(idx) - 1):
            j = 1 if k == 0 else len(idx) - 2
            v, w = entries[idx[k]].printed_page, entries[idx[j]].printed_page
            if v is not None and w is not None and abs(v - w) > 400:
                e = entries[idx[k]]
                e.evidence["dropped"] = f"page {v} far from {w}"
                e.printed_page = None
                e.conf *= 0.3


# --------------------------------------------------------------------------------------------------------------------
# images


def _gray(doc, page: int, dpi: float) -> np.ndarray:
    import pymupdf

    z = dpi / 72.0
    pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(z, z), colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def _staff_blocks(gray: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int, int, int]], float]:
    """(staff line mask, staff blocks (x0, y0, x1, y1) in pixels, staff space in pixels). The long horizontal runs of the page are
    the staff lines (broken lines of a scan closed first); runs at the spacing of a staff make a staff, staves a few spaces apart a
    system (a grand staff is one block), and a system is cut at the gaps of its column profile (two columns of incipits)."""
    import cv2

    h, w = gray.shape
    raw = (gray < 175).astype(np.uint8)
    bw = cv2.dilate(raw, np.ones((3, 1), np.uint8))
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(5, int(0.012 * w)), 1)))
    k = max(24, int(0.045 * w))
    lines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    prof = lines.sum(axis=1).astype(float)
    big = prof[prof > 0.8 * k]
    thr = max(0.8 * k, 0.45 * float(np.percentile(big, 90))) if len(big) else 0.8 * k  # staff lines are the longest runs; beams, ties are shorter
    on = prof > thr
    runs: list[float] = []
    y = 0
    while y < h:
        if on[y]:
            y1 = y
            while y1 + 1 < h and on[y1 + 1]:
                y1 += 1
            cols = np.nonzero(lines[y:y1 + 1].any(axis=0))[0]
            fill = float(raw[y:y1 + 1].any(axis=0)[cols].mean()) if len(cols) else 0.0
            if fill >= 0.5:  # a solid line, not a row of dot leaders (their gaps closed above)
                runs.append((y + y1) / 2.0)
            else:
                lines[y:y1 + 1] = 0
            y = y1 + 1
        else:
            y += 1
    if len(runs) < 4:
        return lines, [], 0.0
    gaps = np.diff(runs)
    lo, hi = 4.0, 0.02 * h
    g = np.round(gaps[(gaps >= lo) & (gaps <= hi)]).astype(int)
    if len(g) < 3:
        return lines, [], 0.0
    hist = np.bincount(g)
    sm = np.convolve(hist, np.ones(3), mode="same")
    sp = float(np.argmax(sm))
    if sp < lo or not (0.0025 * h <= sp <= 0.008 * h):  # a staff space is a quarter to four fifths of a percent of the page height
        return lines, [], 0.0
    staves: list[list[float]] = []
    cur = [runs[0]]
    for a_, b_ in zip(runs[:-1], runs[1:]):
        if b_ - a_ <= 1.5 * sp:
            cur.append(b_)
        else:
            staves.append(cur)
            cur = [b_]
    staves.append(cur)
    staves = [s_ for s_ in staves if 4 <= len(s_) <= 9 and np.std(np.diff(s_)) <= 0.4 * np.mean(np.diff(s_))]
    systems: list[tuple[float, float]] = []
    for s_ in staves:
        if systems and s_[0] - systems[-1][1] <= 8 * sp:
            systems[-1] = (systems[-1][0], s_[-1])
        else:
            systems.append((s_[0], s_[-1]))
    blocks: list[tuple[int, int, int, int]] = []
    for y0, y1 in systems:
        ya, yb = max(0, int(y0)), min(h, int(y1) + 1)
        col = lines[ya:yb].any(axis=0)
        xs = np.nonzero(col)[0]
        if len(xs) == 0:
            continue
        start = prev = int(xs[0])
        segs_ = []
        for x in xs[1:]:
            x = int(x)
            if x - prev > 0.025 * w:
                segs_.append((start, prev))
                start = x
            prev = x
        segs_.append((start, prev))
        for xa, xb in segs_:
            if xb - xa >= k:
                blocks.append((xa, ya, xb, yb - 1))
    blocks.sort(key=lambda b_: (b_[1], b_[0]))
    return lines, blocks, sp


def _erase(gray: np.ndarray, lines: np.ndarray) -> np.ndarray:
    import cv2

    if not lines.any():
        return gray
    m = cv2.dilate(lines, np.ones((3, 1), np.uint8))
    out = gray.copy()
    out[m > 0] = 255
    return out


def _pil(a: np.ndarray):
    from PIL import Image, ImageOps

    return ImageOps.expand(Image.fromarray(a), border=14, fill=255)


# --------------------------------------------------------------------------------------------------------------------
# reading one page


def _ocr(reader, image, psm: int):
    """``reader.read_image`` that gives no lines (not an error) for a crop with no text in it."""
    try:
        return reader.read_image(image, psm)
    except RuntimeError:  # tesserocr: "No text returned" on an empty crop
        return []


def _read_rows(reader, gray: np.ndarray, dpi: float, psm: int = PAGE_PSM, offset: tuple[float, float] = (0.0, 0.0)) -> list[_Row]:
    """OCR rows of an image (positions in points of the page)."""
    z = dpi / 72.0
    out = []
    for ln in _ocr(reader, _pil(gray), psm):
        x0, y0, x1, y1 = ((v - 14) / z for v in ln.box)
        out.append(_Row(ln.text.strip(), (x0 + offset[0], y0 + offset[1], x1 + offset[0], y1 + offset[1]), float(ln.conf)))
    return out


def _merge_sparse(rows: Sequence[_Row], width: float) -> list[_Row]:
    """Rows from sparse-text tokens (psm 11: every word group a line): tokens on one text line are joined left to right; a wide gap before
    the last token (the page number, set apart without leaders) becomes " .... " and a lone number at the left is a list number ("2.")."""
    toks = [r for r in rows if r.conf >= 0.45 or (r.conf >= 0.3 and any(c.isdigit() for c in r.text))]
    toks.sort(key=lambda r: (r.box[1] + r.box[3]) / 2)
    groups: list[list[_Row]] = []
    for t in toks:
        h = t.box[3] - t.box[1]
        for g in reversed(groups[-3:]):
            y0, y1 = min(x.box[1] for x in g), max(x.box[3] for x in g)
            if min(y1, t.box[3]) - max(y0, t.box[1]) > 0.5 * min(h, y1 - y0):
                g.append(t)
                break
        else:
            groups.append([t])
    out: list[_Row] = []
    segs: list[list[_Row]] = []
    for g in groups:
        g.sort(key=lambda r: r.box[0])
        cur = [g[0]]
        for t in g[1:]:
            prev = cur[-1]
            gap = t.box[0] - prev.box[2]
            ends_page = bool(re.fullmatch(r"[^\w]*\d{1,3}[^\w]*", prev.text)) or bool(re.search(r"\b(?:pag|page|seite)\b\W*$", prev.text, re.I))
            is_page_expr = bool(re.fullmatch(r"\W*(?:(?:pag|page|seite|s|p)\.?\s*)?\W*\d{1,3}\W*", t.text, re.I))
            if gap > 0.05 * width and ends_page and len(cur) > 1 and not is_page_expr:
                segs.append(cur)  # the page number ended an entry: what follows is the next column
                cur = [t]
            else:
                cur.append(t)
        segs.append(cur)
    for g in segs:
        parts: list[str] = []
        for i, t in enumerate(g):
            txt = t.text
            if i == 0 and len(g) > 1 and re.fullmatch(r"[^\w]*\d{1,3}[.,]?", txt) and g[1].box[0] - t.box[2] > 0.01 * width:
                txt = re.sub(r"\D", "", txt) + "."
            if i > 0:
                gap = t.box[0] - g[i - 1].box[2]
                parts.append(" .... " if (i == len(g) - 1 and gap > 0.05 * width and re.fullmatch(r"[^\w]*\d{1,3}[^\w]*", txt)) else " ")
            parts.append(txt)
        out.append(_Row("".join(parts), (min(t.box[0] for t in g), min(t.box[1] for t in g), max(t.box[2] for t in g), max(t.box[3] for t in g)),
                        float(np.mean([t.conf for t in g]))))
    return out


_NUM_ONLY = re.compile(r"^[^A-Za-z0-9]{0,3}(\d{1,3})[^A-Za-z0-9]{0,3}$")


def _digits_of(text: str) -> int | None:
    """A printed page number read as one short line: 1-3 digits with at most a little noise around them."""
    t = (text or "").strip()
    if not t:
        return None
    if len(t) <= 4 and not t.isdigit():
        t2 = t.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8", "g": "9", "Z": "2"}))
        m = _NUM_ONLY.match(t2)
        if m and any(c.isdigit() for c in t):
            return int(m.group(1))
    m = _NUM_ONLY.match(t)
    if m:
        return int(m.group(1))
    # a number beside a short running head or imprint: "76 Edition Peters." / "SCHUBERT 12" (letters of 4 or more, no other digits)
    m = re.match(r"^[^\w]*(\d{1,3})\s+([^\W\d_][\w. ,'’-]{3,40})$", t) or re.match(r"^([^\W\d_][\w. ,'’-]{3,40}?)\s+(\d{1,3})[^\w]*$", t)
    if m:
        a, b = m.group(1), m.group(2)
        num, word = (a, b) if a.isdigit() else (b, a)
        if not any(c.isdigit() for c in word) and sum(c.isalpha() for c in word) >= 4:
            return int(num)
    return None


def _signal_blocks(ps: PageSignals, z: float) -> list[tuple[int, int, int, int]]:
    """Staff blocks (pixels at ``z`` pixels a point) from the segmenter's líneas of the page: x0, x1, the top line, and a bottom from the
    number of staves (four spaces each, five between staves of a system)."""
    out = []
    for ln in ps.lineas:
        sp = ps.space or 3.5
        n = max(ln.n_staffs, 1)
        h = (n * 4 + (n - 1) * 5) * sp
        out.append((int(ln.x0 * z), int(ln.top * z), int(ln.x1 * z), int((ln.top + h) * z)))
    return sorted(out, key=lambda b: (b[1], b[0]))


def _incipit_entries(reader, doc, page: int, width_pt: float, height_pt: float, ps: PageSignals | None = None) -> tuple[list[ContentsEntry], float]:
    """Entries of a page of incipits: a staff block each, the page number at its right, the title above (module doc, step 2). The blocks
    are the segmenter's líneas of the page (``ps``) or, when it found fewer than the image does, the staff blocks found in the image."""
    t0 = time.perf_counter()
    gray = _gray(doc, page, INCIPIT_DPI)
    lines, blocks, sp = _staff_blocks(gray)
    z = INCIPIT_DPI / 72.0
    H, W = gray.shape
    if ps is not None and len(ps.lineas) > len(blocks):
        blocks = _signal_blocks(ps, z)
        sp = (ps.space or 3.5) * z
    entries: list[ContentsEntry] = []
    if not blocks:
        return entries, time.perf_counter() - t0
    clean = _erase(gray, lines)
    pad = int(1.0 * sp)
    # the page numbers: the strip right of every block, as far as the next block of the same row, at most 9 % of the width
    def row_mates(b):
        return [o for o in blocks if o is not b and not (o[3] < b[1] - sp or o[1] > b[3] + sp)]

    items = []
    for b in blocks:
        x0, y0, x1, y1 = b
        mates = row_mates(b)
        right_lim = min([o[0] for o in mates if o[0] > x1] + [W])
        left_lim = max([o[2] for o in mates if o[2] < x0] + [0])
        below = [o[1] for o in blocks if o[1] > y1 and not (o[2] < x0 or o[0] > x1)]
        ry1 = min([y1 + int(12 * sp)] + [yb - int(2 * sp) for yb in below] + [H])
        rx1 = min(x1 + int(0.09 * W), right_lim - 2)
        rs = (x1 + 2, max(y0 - int(2 * sp), 0), rx1, max(ry1, y0 + 4))
        ls = (max(left_lim + 2, x0 - int(0.09 * W)), max(y0 - pad, 0), x0 - 2, min(y1 + pad, H))
        above = [o for o in blocks if o[3] < y0 and not (o[2] < x0 or o[0] > x1)]
        ty0 = max([o[3] + int(3 * sp) for o in above] + [int(0.02 * H)])
        ts = (max(x0 - int(0.06 * W), (left_lim + 2) if mates and left_lim else 0), ty0,
              min(x1 + int(0.10 * W), right_lim - 2 if right_lim < W else W), max(y0 - 1, ty0 + 2))
        items.append((b, rs, ls, ts))
    def crop(s):
        x0, y0, x1, y1 = s
        if x1 - x0 < 6 or y1 - y0 < 6:
            return None
        return clean[y0:y1, x0:x1]

    reads = []
    for b, rs, ls, ts in items:
        r_txt, r_conf = "", 0.0
        c = crop(rs)
        if c is not None:
            ls_ = _ocr(reader, _pil(c), 6)
            ls_ = [ln for ln in ls_ if ln.conf >= 0.3]
            r_txt = " ".join(ln.text for ln in ls_)
            r_conf = max([ln.conf for ln in ls_] or [0.0])
        reads.append((r_txt, r_conf))
    for (b, rs, ls, ts), (r_txt, r_conf) in zip(items, reads):
        # the page number: a line of the strip that is 1-3 digits (a strip also holds "Op. 19" above it)
        page_no = None
        for tok in reversed(r_txt.split()):
            v = _digits_of(tok)
            if v is not None:
                page_no = v
                break
        if page_no is None:
            continue
        title_lines: list[tuple[str, float, float]] = []
        c = crop(ts)
        if c is not None:
            for ln in _ocr(reader, _pil(c), 6):
                alpha = sum(ch.isalpha() for ch in ln.text)
                if ln.conf >= 0.6 and alpha >= 3 and alpha >= 0.6 * len(ln.text.replace(" ", "")):
                    title_lines.append((ln.text.strip(), ln.conf, (ln.box[3] - ln.box[1]) / z))
        num_txt = ""
        c = crop(ls)
        if c is not None:
            lt = [ln.text for ln in _ocr(reader, _pil(c), 7) if ln.conf >= 0.4]
            num_txt = " ".join(lt)
        left_no = _digits_of(num_txt)
        right_txt = r_txt
        info = " ".join(t for t, _, _ in title_lines) + " " + right_txt
        hf = parse_heading(info)
        # the title: the tallest line with letters that is not a tempo / opus line (a line that is only "Op. 19" is not)
        cand = [(h, t, cf) for t, cf, h in title_lines if sum(ch.isalpha() for ch in t) >= 3 and not re.match(r"^\s*(op\.?|n[°o]\.?)\s*\d", t, re.I)]
        title = max(cand, key=lambda x: (x[0] + (4 if x[1].isupper() else 0)))[1] if cand else ""
        conf = float(np.mean([cf for _, cf, _ in title_lines] + [r_conf])) if title_lines else r_conf
        entries.append(ContentsEntry(title, hf.get("opus"), hf.get("number") or (str(left_no) if left_no else None), page_no, None, 0, conf,
                                     {"page": page, "box": [round(v / z, 1) for v in (b[0], b[1], b[2], b[3])], "text": " / ".join(t for t, _, _ in title_lines),
                                      "source": "ocr-incipit", "right": right_txt, "left": num_txt},
                                     hf.get("catalogue"), hf.get("key")))
    # reading order: the left column top to bottom, then the right one (the page numbers of a two-column page run that way)
    entries.sort(key=lambda e: (0 if (e.evidence["box"][0] + e.evidence["box"][2]) / 2 < width_pt / 2 else 1, e.evidence["box"][1]))
    _drop_outliers(entries)
    # the title of a staff with no title above it (the second piece of a set): level 1 under the previous entry
    for e in entries:
        if not e.title:
            e.level = 1
    return entries, time.perf_counter() - t0


def _page_score(entries: list[ContentsEntry], rows: Sequence[_Row], has_word: bool) -> tuple[float, int]:
    """(score 0-1, number of entries with a page number): enough rows that end with a number, in order, or a contents word."""
    pages = [e.printed_page for e in entries if e.printed_page is not None and not e.evidence.get("header")]
    n = len(pages)
    mono = 1.0
    if n >= 2:
        ok = sum(1 for a, b in zip(pages[:-1], pages[1:]) if b >= a)
        mono = ok / (n - 1)
    s = min(1.0, n / 6.0) * (0.35 + 0.65 * mono)
    if has_word:
        s = min(1.0, s + 0.3 * min(1.0, n / 3.0) + 0.1)
    return s, n


def _decide(score: float, n: int, has_word: bool, layout_contents: bool) -> bool:
    if layout_contents:
        return n >= 2 and score >= 0.25
    if has_word:
        return n >= 2 and score >= 0.3
    return n >= 6 and score >= 0.6


# --------------------------------------------------------------------------------------------------------------------
# which pages


def candidate_pages(book: BookSignals, kinds: dict[int, str], max_pages: int = MAX_PAGES) -> list[int]:
    """The pages to read as contents candidates: the pages of kind ``contents``, then the other pages without staves that carry
    many lines of text (a contents page is a table: its text boxes are rows), at most ``max_pages``."""
    first, rest = [], []
    for p in book.pages:
        k = kinds.get(p.page)
        if k == "contents":
            first.append(p.page)
        elif k in ("text", "title") and p.no_staff:
            boxes = [t for t in p.all_texts() if not t.recurring]
            if len(boxes) >= 5:
                rest.append(p.page)
    return (first + rest)[:max_pages]


def _is_incipit_page(p: PageSignals, kind: str) -> bool:
    return kind == "contents" and bool(p.lineas)


def _scan(pdf_path: str, book: BookSignals, reader, kinds: dict[int, str], pages: Sequence[int] | None = None) -> list[ContentsPage]:
    import pymupdf

    doc = pymupdf.open(pdf_path)
    out: list[ContentsPage] = []
    try:
        for pg in (pages if pages is not None else candidate_pages(book, kinds)):
            ps = book.page(pg)
            if ps is None:
                continue
            t0 = time.perf_counter()
            kind = kinds.get(pg, "text")
            gray = _gray(doc, pg, PAGE_DPI)
            lines, blocks, sp = _staff_blocks(gray)
            clean = _erase(gray, lines) if blocks else gray
            z = PAGE_DPI / 72.0

            def junk_free(rs):
                if not blocks:
                    return rs
                return [r for r in rs if not any(r.box[1] * z < b[3] and r.box[3] * z > b[1] and r.box[0] * z < b[2] and r.box[2] * z > b[0]
                                                 and (r.box[3] - r.box[1]) * z > 0.5 * (b[3] - b[1]) / 4 for b in blocks)]

            # sparse text first (cheap: ~0.6 s; every number a clean token), then, when the page is a table, blocks and columns (psm 3)
            rows = _merge_sparse(junk_free(_read_rows(reader, clean, PAGE_DPI, 11)), ps.width)
            strict = bool(blocks)  # incipit pages: only a row with leaders or a page mark is an entry (tempo words end in numbers)
            entries = parse_rows(rows, ps.width, pg, strict)
            has_word = any(_CONTENTS_WORDS.search(r.text) for r in rows[:12])
            n_c = sum(1 for e in entries if e.printed_page is not None)
            if n_c >= 3 or has_word:
                rows_a = junk_free(_read_rows(reader, clean, PAGE_DPI, PAGE_PSM))
                ent_a = parse_rows(rows_a, ps.width, pg, strict)
                n_a = sum(1 for e in ent_a if e.printed_page is not None)
                if (n_a, sum(e.conf for e in ent_a)) > (n_c, sum(e.conf for e in entries)):
                    rows, entries = rows_a, ent_a
                has_word = has_word or any(_CONTENTS_WORDS.search(r.text) for r in rows_a[:12])
            kind_page = "tabular"
            score, n = _page_score(entries, rows, has_word)
            if blocks or kind == "contents":
                inc, _ = _incipit_entries(reader, doc, pg, ps.width, ps.height, ps)
                n_tab = sum(1 for e in entries if e.printed_page is not None)
                if len(inc) >= 2 or not entries:
                    # incipit pages: the staff blocks give the entries; the text rows too only when the page also holds a real table (Mozart)
                    entries = entries + inc if n_tab >= 8 else inc
                    kind_page = "incipit" if len(inc) >= n_tab else "tabular"
                    score, n = _page_score(entries, rows, has_word)
            ok = _decide(score, n, has_word, kind == "contents")
            out.append(ContentsPage(pg, kind_page, round(score, 3), ok, n, has_word, time.perf_counter() - t0, entries if ok else []))
    finally:
        doc.close()
    return out


def find_contents_pages(pdf_path: str, book: BookSignals, reader, kinds: dict[int, str] | None = None) -> list[int]:
    """The PDF pages that are tables of contents (read and checked: see the module text)."""
    kinds = kinds or page_kinds(book, reader)
    return [c.page for c in _scan(str(pdf_path), book, reader, kinds) if c.is_contents]


# --------------------------------------------------------------------------------------------------------------------
# the printed page numbers of the music pages


def number_candidates(ps: PageSignals, max_n: int = 2) -> list[TextBox]:
    """The boxes of a page that may be its printed number: small boxes in the top or bottom margin, a few letters wide, the recurring
    ones first, then the ones at an outer corner."""
    W = ps.width or 600.0
    Hh = ps.height or 800.0
    c = [t for t in ps.all_texts() if t.margin and t.h <= 0.03 * Hh + 6 and ((t.n_comp <= 5 and (t.box[2] - t.box[0]) <= 0.12 * W)
                                                                         or (t.n_comp <= 25 and (t.box[2] - t.box[0]) <= 0.3 * W))]

    def key(t: TextBox):
        outer = t.box[2] <= 0.3 * W or t.box[0] >= 0.7 * W
        small = t.n_comp <= 5 and (t.box[2] - t.box[0]) <= 0.12 * W
        return (not small, not t.recurring, not outer, t.box[1])

    return sorted(c, key=key)[:max_n]


def _corner_refs(ps: PageSignals) -> list[BoxRef]:
    """The four places a printed number sits when the signals found no box there: the top and bottom bands, left and right corners."""
    W, H = ps.width or 600.0, ps.height or 800.0
    out = []
    for y0, y1 in ((0.012, 0.085), (0.93, 0.985)):
        for x0, x1 in ((0.02, 0.30), (0.70, 0.98)):
            out.append(BoxRef(ps.pdf_id, ps.page, 0, [x0 * W, y0 * H, x1 * W, y1 * H], "side", None, ""))
    return out


def _collect(reader, refs: list[BoxRef], owner: list[int], out: dict[int, PageNumber]) -> None:
    res = reader.read_boxes(refs) if refs else []
    for pg, r in zip(owner, res):
        txt = " ".join(ln.text for ln in r.lines if ln.conf >= 0.3)
        v = _digits_of(txt)
        if v is None:
            continue
        if out[pg].value is None:
            out[pg] = PageNumber(pg, v, txt, max([ln.conf for ln in r.lines] or [0.0]), [round(x, 1) for x in r.ref.box] if r.ref else [])
        if v not in out[pg].alts:
            out[pg].alts.append(v)


def page_numbers(pdf_path: str, book: BookSignals, reader, pages: Sequence[int] | None = None, kinds: dict[int, str] | None = None,
                 max_per_page: int = 3, adaptive: bool = False) -> dict[int, PageNumber]:
    """The printed number of each music page (``pages`` default: every page of kind ``music``): the margin boxes of the signals read as one
    line each (several per page: ``alts``; ``value`` is the first, ``read_contents_full`` keeps the one that fits the offset). A page whose
    boxes read as no number has ``value`` None. ``adaptive`` (off by default: it reads the four
    corner bands of every page, about 0.8 s a page, when the offset fit is poor): a volume whose pages carry two numberings (the volume's,
    and the one of the original editions: Schumann, Peters) or a number the signals did not box. Measured on Schumann: 144 s for 189 pages
    and the stretches did not become one."""
    kinds = kinds or page_kinds(book, reader)
    want = [p for p in book.pages if (p.page in pages if pages is not None else kinds.get(p.page) == "music")]
    refs: list[BoxRef] = []
    owner: list[int] = []
    for p in want:
        for t in number_candidates(p, max_per_page):
            refs.append(BoxRef(p.pdf_id, p.page, 0, list(t.box), "side", t.h_ss, t.align))
            owner.append(p.page)
    out = {p.page: PageNumber(p.page, None) for p in want}
    _collect(reader, refs, owner, out)
    if adaptive and want:
        segs = fit_offsets([(n.page, n.alts or [n.value]) for n in out.values() if n.value is not None])
        read = sum(1 for n in out.values() if n.value is not None)
        if len(segs) > 1 or read < 0.9 * len(want):
            refs, owner = [], []
            for p in want:
                for r in _corner_refs(p):
                    refs.append(r)
                    owner.append(p.page)
            _collect(reader, refs, owner, out)
    return out


# --------------------------------------------------------------------------------------------------------------------
# the offset


def fit_offsets(obs: Sequence[tuple[int, int | Sequence[int]]], price: float = CHANGE_PRICE, min_support: int = MIN_SEGMENT) -> list[Segment]:
    """Stretches of constant ``pdf_page - printed`` from ``(pdf_page, printed)`` reads: a Viterbi pass over the reads in PDF order, a
    mismatch costing 1 and a change of offset ``price``; stretches with fewer than ``min_support`` agreeing reads are misreads and go.
    Piecewise constant, in PDF order; the printed numbers inside a stretch are increasing. ``printed`` may be several readings of the
    page (the box nearest to the corner, a running head ...): the one that fits the stretch counts."""
    o = sorted((int(a), [int(x) for x in (b if isinstance(b, (list, tuple)) else [b])]) for a, b in obs)
    o = [(a, sorted(set(bs))) for a, bs in o if bs]
    if not o:
        return []
    ds = [{a - b for b in bs} for a, bs in o]
    counts: dict[int, int] = {}
    for dset in ds:
        for c in dset:
            counts[c] = counts.get(c, 0) + 1
    cands = sorted(c for c, n in counts.items() if n >= min_support) or sorted(counts)
    K, N = len(cands), len(o)
    cost = np.zeros((N, K))
    back = np.zeros((N, K), dtype=int)
    for i in range(N):
        mis = np.array([0.0 if c in ds[i] else 1.0 for c in cands])
        if i == 0:
            cost[i] = mis
            continue
        prev = cost[i - 1]
        j = int(np.argmin(prev))
        switch = prev[j] + price
        for k in range(K):
            if prev[k] <= switch:
                cost[i, k] = prev[k] + mis[k]
                back[i, k] = k
            else:
                cost[i, k] = switch + mis[k]
                back[i, k] = j
    state = [0] * N
    state[-1] = int(np.argmin(cost[-1]))
    for i in range(N - 1, 0, -1):
        state[i - 1] = int(back[i, state[i]])
    segs: list[Segment] = []
    for (pdf, bs), s_ in zip(o, state):
        off = cands[s_]
        if off not in {pdf - b for b in bs}:
            continue  # a misread
        pr = pdf - off
        if segs and segs[-1].offset == off:
            g = segs[-1]
            g.pdf1, g.p1, g.n = pdf, pr, g.n + 1
        else:
            segs.append(Segment(off, pdf, pdf, pr, pr, 1))
    segs = [s_ for s_ in segs if s_.n >= min_support] or segs
    # adjacent stretches with the same offset (a misread run between them was thrown out) are one
    merged: list[Segment] = []
    for s_ in segs:
        if merged and merged[-1].offset == s_.offset:
            g = merged[-1]
            g.pdf1, g.p1, g.n = s_.pdf1, s_.p1, g.n + s_.n
        else:
            merged.append(s_)
    return merged


def map_printed(segs: Sequence[Segment], printed: int, n_pages: int, after: int = 0) -> tuple[int | None, str]:
    """The PDF page of a printed page: ``(pdf_page, how)`` with ``how`` in ``fit`` (inside a stretch), ``gap`` (between two stretches),
    ``extrapolate`` (before the first or after the last), ``none``. ``after``: the PDF page of the entry before; a page numbered again from
    1 in a later stretch is placed after it."""
    if not segs:
        return None, "none"
    cands: list[tuple[int, str]] = []
    for s in segs:
        if s.p0 <= printed <= s.p1:
            cands.append((printed + s.offset, "fit"))
    if not cands:
        for a, b in zip(segs[:-1], segs[1:]):
            if a.p1 < printed < b.p0 or (printed > a.p1 and printed + b.offset <= b.pdf0):
                for off in (a.offset, b.offset):
                    pdf = printed + off
                    if a.pdf1 < pdf < b.pdf0:
                        cands.append((pdf, "gap"))
        if not cands and printed < segs[0].p0:
            cands.append((printed + segs[0].offset, "extrapolate"))
        if not cands and printed > segs[-1].p1:
            cands.append((printed + segs[-1].offset, "extrapolate"))
    cands = [c for c in cands if 1 <= c[0] <= n_pages]
    if not cands:
        return None, "none"
    later = [c for c in cands if c[0] >= after]
    pick = min(later or cands, key=lambda c: c[0])
    return pick


# --------------------------------------------------------------------------------------------------------------------
# the whole thing


def _mark_restarts(entries: list[ContentsEntry]) -> None:
    """A table that lists the pages of a whole edition (Band I, then Band II numbered from 1 again) holds entries of volumes this PDF may
    not be: an entry whose page falls under half of the highest so far, followed by at least three more in order and under it, starts
    such a restart. The entries of a restart get ``evidence["restart"]`` and half the confidence (a second table inside the PDF, whose
    numbering has its own stretch of the offset, maps fine and is the case that keeps its pages)."""
    hi = 0
    k = 0
    while k < len(entries):
        e = entries[k]
        v = e.printed_page
        if v is None:
            k += 1
            continue
        if hi >= 20 and v < 0.5 * hi:
            nxt = [x.printed_page for x in entries[k + 1:k + 6] if x.printed_page is not None][:4]
            if len(nxt) >= 3 and all(a <= b for a, b in zip([v] + nxt[:-1], nxt)) and max(nxt) < hi:
                j = k
                while j < len(entries) and (entries[j].printed_page is None or entries[j].printed_page < hi):
                    entries[j].evidence["restart"] = True
                    entries[j].conf *= 0.5
                    j += 1
                k = j
                continue
        hi = max(hi, v)
        k += 1


def read_contents_full(pdf_path: str, book: BookSignals, reader, kinds: dict[int, str] | None = None,
                       numbers: dict[int, PageNumber] | None = None, pages: Sequence[int] | None = None) -> ContentsResult:
    """Find, read and map the contents of a book. ``kinds``: the page kinds (default ``split.page_kinds(book, reader)``); ``numbers``: the
    printed numbers already read (default: read here, only when contents pages were found)."""
    t0 = time.perf_counter()
    kinds = kinds or page_kinds(book, reader)
    t1 = time.perf_counter()
    scans = _scan(str(pdf_path), book, reader, kinds, pages)
    t2 = time.perf_counter()
    cp = [c for c in scans if c.is_contents]
    entries = [e for c in cp for e in c.entries]
    nums: dict[int, PageNumber] = numbers if numbers is not None else {}
    segs: list[Segment] = []
    if entries and numbers is None:
        nums = page_numbers(str(pdf_path), book, reader, kinds=kinds)
    t3 = time.perf_counter()
    if nums:
        segs = fit_offsets([(p.page, p.alts or [p.value]) for p in nums.values() if p.value is not None])
        for p in nums.values():  # the reading that fits the stretch is the number of the page
            seg = next((g for g in segs if g.pdf0 <= p.page <= g.pdf1), None)
            if seg is not None and p.value is not None:
                fit = [v for v in (p.alts or [p.value]) if p.page - v == seg.offset]
                if fit:
                    p.value = fit[0]
    _mark_restarts(entries)
    if entries:
        music = sorted(pg for pg, k in kinds.items() if k == "music")
        after = 0
        for e in entries:
            if e.printed_page is None:
                continue
            pdf, how = map_printed(segs, e.printed_page, book.n_pages, after)
            if pdf is not None:
                e.pdf_page = pdf
                e.evidence["mapping"] = how
                e.evidence["offset"] = pdf - e.printed_page
                if how != "fit":
                    e.conf *= 0.8
                if kinds.get(pdf) != "music":
                    e.conf *= 0.5
                    e.evidence["not_music"] = kinds.get(pdf)
                if not e.evidence.get("header"):
                    after = pdf
        if not segs and music:
            # no number read: the first entry is on the first music page (a guess)
            first = next((e for e in entries if e.printed_page is not None), None)
            if first is not None:
                off = music[0] - first.printed_page
                for e in entries:
                    if e.printed_page is not None and 1 <= e.printed_page + off <= book.n_pages:
                        e.pdf_page = e.printed_page + off
                        e.evidence["mapping"] = "guess"
                        e.evidence["offset"] = off
                        e.conf = min(e.conf, GUESS_CONF)
    t4 = time.perf_counter()
    for p in nums.values():  # mark the reads that disagree with the stretches
        if p.value is not None and segs:
            s = next((s for s in segs if s.pdf0 <= p.page <= s.pdf1), None)
            p.outlier = s is None or all(p.page - v != s.offset for v in (p.alts or [p.value]))
    return ContentsResult(scans, entries, nums, segs, {"kinds": round(t1 - t0, 3), "pages": round(t2 - t1, 3), "numbers": round(t3 - t2, 3),
                                                    "map": round(t4 - t3, 3), "total": round(t4 - t0, 3)})


def read_contents(pdf_path: str, book: BookSignals, reader, kinds: dict[int, str] | None = None) -> list[ContentsEntry]:
    """The entries of the table of contents of a book, with the PDF page of each (an empty list when the book prints none)."""
    return read_contents_full(pdf_path, book, reader, kinds).entries
