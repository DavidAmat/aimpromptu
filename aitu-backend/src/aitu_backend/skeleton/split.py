"""The splitter of a big music PDF: where each work and each part starts (implementation 09, phase 3, task 3.4).

From the layout signals of ``signals.py`` (one ``BookSignals``) and, optionally, the text read in the places where a start is
likely (a ``TextReader``), it gives the starts of the works and of their parts, and the kind of each page. It is a small,
explainable model: logistic regressions and a log-linear decoder (numpy only, weights in a JSON next to this file) on named features.

How it works, in order:

1. **Page kinds** (``page_kinds``): a page with staves is ``music``, unless its staves are short against the book's (a page of
   incipits: ``contents``); a page without staves is ``blank`` (no ink), ``contents`` (the text says so), ``title`` (big text, few
   lines) or ``text``.
2. **Candidates**: every línea of a ``music`` page. The first música línea of the book is always a work start.
3. **Layout stage**: two regressions on the layout features of the línea (final bar before, indent, time signature, key change, the
   gap above, the text boxes in it, ...): ``work`` (this línea starts a work) and ``part`` (it starts a movement or a variation). Their
   scores are evidence, and they shortlist the líneas worth reading (the score that keeps 99 % of the true starts).
4. **Text** (only with a reader): for each shortlisted línea the strip above it and the boxes at the left of its first staff are read
   (``read_texts``, ``read_sides``) and parsed (``labels.py``: a heading, a label such as "Var. XVIII." or "TEMA.", a piece number).
5. **Decoder** (``decoder.py``): the label of every candidate (none, work, part) is decided for the whole book at once from the layout
   scores, the print and the numbering so far (the form of the open work, item numbers, Roman numerals, variation numbers,
   catalogue numbers, the typography of the last headings), a beam search over the book with weights learned on the dev books. An
   optional table of contents nominates pages. Without a reader the layout stage decides alone, by thresholds; the file-name hint
   (a name that names one work) is a strong prior against more work starts.

The layout thresholds and the shortlist score are chosen by an inner leave-one-book-out on the training books, not on the training fit.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from aitu_backend.skeleton.model import FileHint
from aitu_backend.skeleton.signals import BookSignals, LineaSignal, PageSignals, TextBox
from aitu_backend.skeleton.words import TEXT_NAMES, norm_text as _norm, text_features

__all__ = ["BoxRef", "TextReader", "NullTextReader", "Start", "SplitResult", "SplitModel", "TrainBook", "page_kinds",
           "split_book", "fit_model", "default_model", "layout_features", "LAYOUT_NAMES", "TEXT_NAMES", "text_features",
           "ONEWORK_LOGIT", "WEIGHTS_FILE", "candidates_of", "read_texts", "read_sides", "strip_ref", "side_refs", "page_refs",
           "build_items"]

WEIGHTS_FILE = Path(__file__).with_name("splitter-weights.json")
ONEWORK_LOGIT = -4.0  # added to the work score of a file whose name names one work
CONTENTS_WIDTH = 0.85  # a page whose median staff width is under this share of the book's is a page of incipits
CLIP_Z = 6.0  # standardised features are clipped to this many spreads (a rare feature must not dominate)
FAKE_TOP_GAP_SS = 60.0  # a page of 1-2 staves whose first staff is further down than this is not a music page
BLANK_INK = 0.0015
TITLE_BIG_SS = 5.5
TITLE_MAX_BOXES = 50
TITLE_MAX_INK = 0.16  # a page this inked (a portrait, a facsimile) is not a title page
DECOR_MAX_BOXES = 400  # a decorated title page: its border is read as staves and as hundreds of tiny text boxes
DECOR_MAX_INK = 0.10
DECOR_BOXES = 60  # one or two "staves" and more text boxes than this: an ornate page, not a page of music


# --------------------------------------------------------------------------------------------------------------------
# the text hook


@dataclass
class BoxRef:
    """A text box to read: where it is (points, page as displayed) and what the signals know about it."""

    pdf_id: str
    page: int
    linea: int  # the línea it is above or beside (0: a page-level box)
    box: list[float]
    region: str  # gap, side, ink, below, page
    h_ss: float | None = None
    align: str = ""
    path: str | None = None  # the file to read (a reader sets it from its own map of the ids; None: the reader looks the id up)


class TextReader(Protocol):
    """The text hook: the text printed in each box (one string per box, same order), "" when nothing is read."""

    def read(self, boxes: Sequence[BoxRef]) -> list[str]: ...


class NullTextReader:
    """No text: the splitter works on layout alone."""

    def read(self, boxes: Sequence[BoxRef]) -> list[str]:
        return ["" for _ in boxes]


# --------------------------------------------------------------------------------------------------------------------
# page kinds

_CONTENTS_WORDS = re.compile(r"\b(contents?|inhalt|inhaltsverzeichnis|index|table|sommaire|indice|índice|contenido|inhoud|obsah|tabla)\b",
                             re.I)


def _nonrec(boxes: Sequence[TextBox]) -> list[TextBox]:
    return [t for t in boxes if not t.recurring]


def _layout_kinds(book: BookSignals) -> tuple[dict[int, str], dict[int, list[TextBox]]]:
    """The kinds decided by layout alone, and the pages left to decide (no staves: blank, contents, title or text) with their
    text boxes."""
    typ = float(book.typical.get("staff_width") or 0.0)
    kinds: dict[int, str] = {}
    space = float(book.typical.get("space") or 0.0)
    for p in book.pages:
        if p.lineas:
            w = np.median([ln.x1 - ln.x0 for ln in p.lineas])
            ratio = p.space / space if space and p.space else 1.0
            big_art = any((t.h_ss or 0.0) >= TITLE_BIG_SS for t in _nonrec(p.all_texts()))
            if len(p.lineas) <= 2 and ((p.top_gap_ss or 0.0) > FAKE_TOP_GAP_SS or not (0.55 <= ratio <= 1.8) or big_art
                                       or len(_nonrec(p.all_texts())) > DECOR_BOXES):
                pass  # an ornate title page: a "staff" found in the art (far down the page, an odd spacing, a title-size lettering or a
                # crowd of boxes beside one or two "staves"): the kind is decided below by the text
            elif typ and len(p.lineas) >= 2 and w / typ < CONTENTS_WIDTH:
                kinds[p.page] = "contents"
            else:
                kinds[p.page] = "music"
    pending: dict[int, list[TextBox]] = {}
    for p in book.pages:
        if p.page in kinds:
            continue
        boxes = _nonrec(p.all_texts())
        if p.ink_frac < BLANK_INK and not boxes:
            kinds[p.page] = "blank"
        else:
            pending[p.page] = boxes
    return kinds, pending


def page_refs(book: BookSignals) -> list[BoxRef]:
    """The boxes ``page_kinds`` asks a reader about: the four biggest of each page that layout alone cannot place."""
    _, pending = _layout_kinds(book)
    return [r for refs in _page_boxes(book, pending).values() for r in refs]


def _page_boxes(book: BookSignals, pending: dict[int, list[TextBox]]) -> dict[int, list[BoxRef]]:
    out = {}
    for p in book.pages:
        boxes = pending.get(p.page)
        if boxes:
            top = sorted(boxes, key=lambda t: -(t.h_ss or 0.0))[:4]
            out[p.page] = [BoxRef(p.pdf_id, p.page, 0, t.box, t.region, t.h_ss, t.align) for t in top]
    return out


def page_kinds(book: BookSignals, reader: TextReader | None = None) -> dict[int, str]:
    """The kind of every page: music, title, text, contents, blank (rules in the module doc). One reader call for the whole book."""
    kinds, pending = _layout_kinds(book)
    contents: set[int] = set()
    if reader is not None and not isinstance(reader, NullTextReader):
        refs = _page_boxes(book, pending)
        flat = [r for p in refs for r in refs[p]]
        if flat:
            texts = reader.read(flat)
            i = 0
            for pg, rs in refs.items():
                if any(_CONTENTS_WORDS.search(t or "") for t in texts[i:i + len(rs)]):
                    contents.add(pg)
                i += len(rs)
    for pg, boxes in pending.items():
        if pg in contents:
            kinds[pg] = "contents"
            continue
        big = max([t.h_ss or 0.0 for t in boxes], default=0.0)
        ink = float(book.page(pg).ink_frac or 0.0)
        decor = bool(book.page(pg).lineas)  # "staves" were found: a decorated page, its border read as staves and a crowd of boxes
        title = big >= TITLE_BIG_SS and ((len(boxes) <= TITLE_MAX_BOXES and ink <= TITLE_MAX_INK) or
                                         (decor and len(boxes) <= DECOR_MAX_BOXES and ink <= DECOR_MAX_INK))
        kinds[pg] = "title" if title else "text"
    return kinds


# --------------------------------------------------------------------------------------------------------------------
# features



def _clip(v: float | None, lo: float, hi: float, default: float = 0.0) -> float:
    if v is None:
        return default
    return float(min(max(v, lo), hi))


LAYOUT_NAMES = [
    "final_before", "double_before", "repeat_before", "plain_before", "open_before", "prev_short", "prev_width",
    "gap_rel_log", "gap_ss", "staff_gap", "first_on_page", "pages_between", "indent_book", "indent_pos", "indent_page",
    "time_sig", "key_changed", "n_gap_boxes", "max_gap_h", "gap_center", "gap_big", "n_side", "side_small",
    "n_ink_boxes", "max_ink_h", "pos_on_page", "n_lineas", "last_on_page", "final_x_time", "final_x_gapbox", "final_x_keych",
    "final_x_indent", "mid_final", "mid_time", "mid_gapbox", "mid_indent", "mid_gaprel", "mid_keych", "mid_big",
]


def layout_features(ps: PageSignals, ln: LineaSignal, idx: int) -> list[float]:
    """The layout feature vector of one línea (names: ``LAYOUT_NAMES``)."""
    bar = ln.prev_bar
    final = float(bar == "final")
    double = float(bar == "double")
    repeat = float(bool(bar) and bar.startswith("repeat"))
    plain = float(bar in ("normal", "none", "dashed", "unknown"))
    boxes = _nonrec(ln.text)
    gap = [t for t in boxes if t.region == "gap"]
    side = [t for t in boxes if t.region == "side"]
    ink = [t for t in boxes if t.region == "ink"]
    gap_h = max([t.h_ss or 0.0 for t in gap], default=0.0)
    gap_big = float(any((t.h_ss or 0.0) >= 1.6 for t in gap))
    gap_center = float(any(t.align in ("center", "full") for t in gap))
    side_small = float(any((t.box[2] - t.box[0]) <= 3.5 * t.h for t in side))
    first = float(ln.first_on_page)
    mid = 1.0 - first
    indent = _clip(ln.indent_book_ss, -4, 12) / 4.0
    indent_pos = float((ln.indent_book_ss or 0.0) > 2.5)
    gap_rel = float(np.log(_clip(ln.gap_rel, 0.2, 6.0, 1.0)))
    nl = len(ps.lineas)
    ng = min(len(gap), 5) / 5.0
    gapbox = float(len(gap) > 0)
    f = [
        final, double, repeat, plain, float(ln.prev_open), float(ln.prev_short), _clip(ln.prev_width_ratio, 0.0, 1.3, 1.0),
        gap_rel, _clip(ln.gap_ss, 0, 30) / 10.0, _clip(ln.staff_gap_ss, 0, 40) / 10.0, first,
        min(ln.pages_between, 3) / 3.0, indent, indent_pos, _clip(ln.indent_ss, -4, 12) / 4.0,
        float(ln.time_sig), float(ln.key_changed), ng, min(gap_h, 8.0) / 4.0, gap_center, gap_big,
        min(len(side), 3) / 3.0, side_small, min(len(ink), 5) / 5.0, min(max([t.h_ss or 0.0 for t in ink], default=0.0), 6.0) / 3.0,
        idx / max(nl, 1), min(nl, 8) / 8.0, float(idx == nl - 1),
        final * float(ln.time_sig), final * gapbox, final * float(ln.key_changed), final * indent_pos,
        mid * final, mid * float(ln.time_sig), mid * gapbox, mid * indent_pos, mid * gap_rel, mid * float(ln.key_changed),
        mid * gap_big,
    ]
    assert len(f) == len(LAYOUT_NAMES)
    return f


@dataclass
class Cand:
    page: int
    linea: int
    ps: PageSignals
    ln: LineaSignal
    idx: int  # position on the page, from 0

    @property
    def pos(self) -> tuple[int, int]:
        return (self.page, self.linea)

    def boxes_to_read(self) -> list[TextBox]:
        return sorted([t for t in _nonrec(self.ln.text) if t.region in ("gap", "side", "ink")], key=lambda t: (t.box[1], t.box[0]))


def candidates_of(book: BookSignals, kinds: dict[int, str]) -> list[Cand]:
    out = []
    for p in book.pages:
        if kinds.get(p.page) != "music":
            continue
        for i, ln in enumerate(p.lineas):
            out.append(Cand(p.page, ln.linea, p, ln, i))
    return out


STRIP_TRIM_SS = 0.5  # staff spaces cut off the two ends of a strip: the staff lines themselves are junk
MIN_CONF = 0.5  # OCR lines of lower confidence (0-1) are junk (staff lines read as dashes, notes as letters)
MIN_ALNUM = 2  # a line needs at least this many letters or digits


def strip_ref(ps: PageSignals, ln: LineaSignal, trim_ss: float = STRIP_TRIM_SS) -> BoxRef:
    """The ``BoxRef`` of the strip above a línea: from the staff of the línea before (or the page top) to the top staff line, the whole
    page width, ``trim_ss`` staff spaces cut off each end (the staff lines are junk for an OCR). From the signals alone."""
    space = ps.space or 5.0
    top = ln.top
    y0 = top - ln.staff_gap_ss * space
    first = y0 <= 0.5 or ln.first_on_page
    y1 = top - trim_ss * space
    y0 = max(0.0, y0) if first else y0 + trim_ss * space
    if y1 - y0 < 8.0:
        y0 = max(0.0, y1 - 8.0)
    return BoxRef(ps.pdf_id, ps.page, ln.linea, [0.0, y0, ps.width, y1], "strip", None, "full")


def side_refs(c: Cand) -> list[BoxRef]:
    """The boxes at the left of a línea (a piece number printed beside the first staff)."""
    return [BoxRef(c.ps.pdf_id, c.page, c.linea, t.box, t.region, t.h_ss, t.align) for t in c.boxes_to_read() if t.region == "side"]


_LONE_MARK = re.compile(r"^[\(\[]?(?:\d{1,3}|[IVXLC]{1,5})[\)\]]?[.\-]?$")


def _keep(line, min_conf: float, min_alnum: int) -> bool:
    """A line of the strip worth keeping: confident enough and with letters or digits; a lone piece number or Roman numeral ("2.",
    "I") has only one, and is kept."""
    if line.conf < min_conf:
        return False
    return sum(ch.isalnum() for ch in line.text) >= min_alnum or bool(_LONE_MARK.match(line.text.strip()))


def read_texts(book: BookSignals, cands: Sequence[Cand], reader: TextReader
               ) -> tuple[dict[tuple[int, int], str], dict[tuple[int, int], list[dict]]]:
    """The text above each candidate: ``(texts, lines)``. A reader with ``read_boxes`` (Tesseract, a cache) reads the strip of each
    línea (the band above it) and gives the lines with their boxes (``lines``: dicts text/box/conf/page, junk left out); any other
    reader gets the signals' boxes above the línea (``lines`` is then empty). ``texts``: the lines joined with " / "."""
    texts: dict[tuple[int, int], str] = {}
    lines: dict[tuple[int, int], list[dict]] = {}
    if hasattr(reader, "read_boxes"):
        refs = [strip_ref(c.ps, c.ln) for c in cands]
        mc, ma = getattr(reader, "min_conf", MIN_CONF), getattr(reader, "min_alnum", MIN_ALNUM)
        for c, res in zip(cands, reader.read_boxes(refs) if refs else []):
            keep = [{"text": _norm(x.text), "box": [round(float(v), 1) for v in x.box], "conf": float(x.conf), "page": c.page}
                    for x in res.lines if _keep(x, mc, ma)]
            if keep:
                lines[c.pos] = keep
                texts[c.pos] = " / ".join(k["text"] for k in keep)
        return texts, lines
    refs: list[BoxRef] = []
    owner: list[tuple[int, int]] = []
    for c in cands:
        for t in c.boxes_to_read():
            refs.append(BoxRef(book.pdf_id, c.page, c.linea, t.box, t.region, t.h_ss, t.align))
            owner.append(c.pos)
    out: dict[tuple[int, int], list[str]] = {}
    if refs:
        for pos, s in zip(owner, reader.read(refs)):
            if s and s.strip():
                out.setdefault(pos, []).append(_norm(s))
    return {k: " / ".join(v) for k, v in out.items()}, lines


# --------------------------------------------------------------------------------------------------------------------
# logistic regression (numpy)


@dataclass
class LR:
    mean: np.ndarray
    std: np.ndarray
    w: np.ndarray
    b: float

    def logit(self, X: np.ndarray, offset: np.ndarray | float = 0.0) -> np.ndarray:
        return np.clip((X - self.mean) / self.std, -CLIP_Z, CLIP_Z) @ self.w + self.b + offset

    def prob(self, X: np.ndarray, offset: np.ndarray | float = 0.0) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(self.logit(X, offset), -30, 30)))

    def to_json(self) -> dict:
        return {"mean": self.mean.round(5).tolist(), "std": self.std.round(5).tolist(), "w": self.w.round(5).tolist(),
                "b": round(float(self.b), 5)}

    @classmethod
    def from_json(cls, d: dict) -> "LR":
        return cls(np.array(d["mean"]), np.array(d["std"]), np.array(d["w"]), float(d["b"]))


def fit_lr(X: np.ndarray, y: np.ndarray, sw: np.ndarray | None = None, l2: float = 3.0, iters: int = 60,
           offset: np.ndarray | None = None) -> LR:
    """L2-regularised logistic regression by damped Newton steps (IRLS with a line search); the features are standardised first
    (a rare feature does not get a huge scale: the spread has a floor)."""
    n, d = X.shape
    if n == 0:  # nothing to learn from: a model that says "never"
        return LR(np.zeros(d), np.ones(d), np.zeros(d), -12.0)
    mean = X.mean(0)
    std = np.maximum(X.std(0), 0.05)
    Z = np.clip((X - mean) / std, -CLIP_Z, CLIP_Z)
    sw = np.ones(n) if sw is None else sw
    off = np.zeros(n) if offset is None else offset

    def loss(w: np.ndarray, b: float) -> float:
        t = Z @ w + b + off
        return float((sw * (np.logaddexp(0, t) - y * t)).sum() + 0.5 * l2 * (w @ w))

    w = np.zeros(d)
    b = float(np.log((sw * y).sum() / max((sw * (1 - y)).sum(), 1e-9) + 1e-9)) if offset is None else 0.0
    cur = loss(w, b)
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(Z @ w + b + off, -30, 30)))
        g = np.concatenate([Z.T @ (sw * (p - y)) + l2 * w, [float((sw * (p - y)).sum())]])
        r = sw * p * (1 - p) + 1e-9
        K = np.zeros((d + 1, d + 1))
        K[:d, :d] = (Z * r[:, None]).T @ Z + l2 * np.eye(d)
        K[:d, d] = K[d, :d] = (Z * r[:, None]).sum(0)
        K[d, d] = float(r.sum()) + 1e-6
        step = np.linalg.solve(K, g)
        t = 1.0
        while t > 1e-4:
            nw, nb = w - t * step[:d], b - t * step[d]
            new = loss(nw, nb)
            if new <= cur + 1e-12:
                break
            t *= 0.5
        else:
            break
        w, b, done = nw, nb, abs(cur - new) < 1e-7 * max(1.0, abs(cur))
        cur = new
        if done:
            break
    return LR(mean, std, w, b)


# --------------------------------------------------------------------------------------------------------------------
# the model


@dataclass
class TrainBook:
    """A book to learn from: its signals, the true work and part starts ((page, linea)), a text reader (or None)."""

    book: BookSignals
    works: set[tuple[int, int]]
    parts: set[tuple[int, int]]
    reader: TextReader | None = None
    hint: FileHint | None = None
    onework: bool = False  # all the non-first lineas are negatives; its parts are unknown (not used for the part model)
    group: int | None = None  # books of one group are held out together in the inner leave-one-out (default: each alone)
    contents: list | None = None  # ContentsEntry list (the contents hook; None: the book has none)
    memo: dict = field(default_factory=dict)  # the evidence read and parsed for each línea (it does not depend on the fold)


@dataclass
class _Rows:
    cands: list[Cand]
    XL: np.ndarray
    y_work: np.ndarray
    y_part: np.ndarray
    forced: np.ndarray  # the first música línea of the book


@dataclass
class SplitModel:
    layout: dict[str, LR]  # work, part
    dec: "DecoderWeights | None"  # the whole-book decoder (None: layout only)
    low: float  # layout score under which a línea is not read (and never a start)
    th: dict[str, dict[str, float]]  # th["layout"]["work"|"part"]: the thresholds of the layout-only stage
    info: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"layout_names": LAYOUT_NAMES, "layout": {k: v.to_json() for k, v in self.layout.items()},
                "decoder": None if self.dec is None else self.dec.to_json(), "low": self.low, "th": self.th, "info": self.info}

    @classmethod
    def from_json(cls, d: dict) -> "SplitModel":
        from aitu_backend.skeleton.decoder import DecoderWeights

        if d["layout_names"] != LAYOUT_NAMES:
            raise ValueError("the weights file was trained with other features")
        return cls({k: LR.from_json(v) for k, v in d["layout"].items()},
                   None if d.get("decoder") is None else DecoderWeights.from_json(d["decoder"]), d["low"], d["th"], d.get("info", {}))

    def save(self, path: str | Path = WEIGHTS_FILE) -> None:
        Path(path).write_text(json.dumps(self.to_json(), indent=0))

    @classmethod
    def load(cls, path: str | Path = WEIGHTS_FILE) -> "SplitModel":
        return cls.from_json(json.loads(Path(path).read_text()))


_DEFAULT: SplitModel | None = None


def default_model() -> SplitModel:
    """The model shipped next to this file (trained on the dev books)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = SplitModel.load()
    return _DEFAULT


def _build_rows(tb: TrainBook, kinds: dict[int, str] | None = None) -> _Rows:
    kinds = kinds or page_kinds(tb.book, tb.reader)
    cands = candidates_of(tb.book, kinds)
    XL = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float).reshape(len(cands), len(LAYOUT_NAMES))
    yw = np.array([float(c.pos in tb.works) for c in cands])
    yp = np.array([float(c.pos in tb.parts and c.pos not in tb.works) for c in cands])
    forced = np.zeros(len(cands), dtype=bool)
    if cands:
        forced[0] = True
    return _Rows(cands, XL, yw, yp, forced)


OFFSET_CLIP = 6.0  # a layout score enters the decoder as a logit within +-6


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.clip(np.log(p / (1 - p)), -OFFSET_CLIP, OFFSET_CLIP)


def _best_f1_threshold(p: np.ndarray, y: np.ndarray, grid: np.ndarray | None = None) -> float:
    grid = np.linspace(0.05, 0.95, 91) if grid is None else grid
    best, best_t = -1.0, 0.5
    n_pos = float(y.sum())
    for t in grid:
        sel = p >= t
        tp = float((y[sel] > 0).sum())
        prec = tp / max(sel.sum(), 1)
        rec = tp / max(n_pos, 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        if f1 > best + 1e-9:
            best, best_t = f1, float(t)
    return best_t


def _fit_pair(Xs: list[np.ndarray], yw: list[np.ndarray], yp: list[np.ndarray], keep: list[np.ndarray], ow: list[bool],
              l2: float, pos_w: float, ow_w: float) -> dict[str, LR]:
    """Fit the work and the part regression on a list of books. ``keep``: rows that train (the forced first línea and the
    non-candidates are out); one-work books train only the work model (their parts are not labelled)."""
    X = np.vstack([x[k] for x, k in zip(Xs, keep)])
    w_y = np.concatenate([a[k] for a, k in zip(yw, keep)])
    w_sw = np.concatenate([np.where(a[k] > 0, pos_w, ow_w if o else 1.0) for a, k, o in zip(yw, keep, ow)])
    out = {"work": fit_lr(X, w_y, w_sw, l2)}
    sel = [k & ~(a > 0) for k, a in zip(keep, yw)]
    Xp = np.vstack([x[k] for x, k, o in zip(Xs, sel, ow) if not o])
    p_y = np.concatenate([b[k] for b, k, o in zip(yp, sel, ow) if not o])
    p_sw = np.where(p_y > 0, pos_w, 1.0)
    out["part"] = fit_lr(Xp, p_y, p_sw, l2)
    return out


def fit_layout(train: Sequence[TrainBook], l2: float = 3.0, pos_w: float = 4.0, ow_w: float = 0.5, recall_low: float = 0.99):
    """The layout stage: the two regressions, their out-of-fold scores on the training books (an inner leave-one-book-out, books of one
    ``group`` held out together), the layout thresholds and ``low`` (the score that keeps ``recall_low`` of the starts: the shortlist).
    Returns ``(model without a decoder, rows, oof)``."""
    rows = [_build_rows(tb) for tb in train]
    keep = [~r.forced for r in rows]
    XL = [r.XL for r in rows]
    yw = [r.y_work for r in rows]
    yp = [r.y_part for r in rows]
    ow = [tb.onework for tb in train]
    n = len(train)
    gid = [tb.group if tb.group is not None else -1 - j for j, tb in enumerate(train)]
    res: dict[int, dict[str, np.ndarray]] = {}
    for g in sorted(set(gid)):
        tr = [j for j in range(n) if gid[j] != g] or list(range(n))  # a single book: no hold-out is possible, fit on it
        m = _fit_pair([XL[j] for j in tr], [yw[j] for j in tr], [yp[j] for j in tr], [keep[j] for j in tr], [ow[j] for j in tr],
                      l2, pos_w, ow_w)
        for hold in (j for j in range(n) if gid[j] == g):
            res[hold] = {k: v.prob(XL[hold]) for k, v in m.items()}
    lay_final = _fit_pair(XL, yw, yp, keep, ow, l2, pos_w, ow_w)
    lab_idx = [j for j in range(n) if not ow[j]]
    th_layout = {}
    for k, y, use in (("work", yw, list(range(n))), ("part", yp, lab_idx)):
        p = np.concatenate([res[j][k][keep[j]] for j in use])
        yy = np.concatenate([y[j][keep[j]] for j in use])
        th_layout[k] = _best_f1_threshold(p, yy)
    sc = np.concatenate([np.maximum(res[j]["work"], res[j]["part"])[keep[j]] for j in lab_idx])
    pos = np.concatenate([(yw[j] + yp[j])[keep[j]] > 0 for j in lab_idx])
    low = float(np.quantile(sc[pos], 1.0 - recall_low)) if pos.any() else 0.0
    low = max(min(low, min(th_layout.values())), 0.0)
    model = SplitModel(lay_final, None, low, {"layout": th_layout},
                       {"books": [tb.book.pdf_id for tb in train], "l2": l2, "pos_w": pos_w, "ow_w": ow_w})
    return model, rows, res


def read_sides(cands: Sequence[Cand], reader) -> dict[tuple[int, int], list[dict]]:
    """The OCR lines of the boxes at the left of each candidate's first staff (the label of a variation, the number of a piece), one
    read of the small boxes at 300 dpi; {} when the reader cannot give boxes."""
    if reader is None or not hasattr(reader, "read_boxes"):
        return {}
    refs, owner = [], []
    for c in cands:
        for r in side_refs(c):
            refs.append(r)
            owner.append(c.pos)
    out: dict[tuple[int, int], list[dict]] = {}
    for pos, res in zip(owner, reader.read_boxes(refs) if refs else []):
        for x in res.lines:
            if x.text.strip():
                out.setdefault(pos, []).append({"text": x.text.strip(), "box": [round(float(v), 1) for v in x.box], "conf": float(x.conf),
                                                "page": pos[0]})
    return out


def evidence_of(book: BookSignals, cands: Sequence[Cand], reader, memo: dict | None = None):
    """The ``CandEv`` of each candidate: the strip text and lines, the lines at the left of the staff, and what they say."""
    from aitu_backend.skeleton.decoder import build_cand_ev

    memo = {} if memo is None else memo
    todo = [c for c in cands if c.pos not in memo]
    if todo:
        texts, lines = read_texts(book, todo, reader)
        sides = read_sides(todo, reader)
        for c in todo:
            memo[c.pos] = build_cand_ev(c, texts.get(c.pos, ""), lines.get(c.pos, []), sides.get(c.pos, []))
    return {c.pos: memo[c.pos] for c in cands}


def build_items(cands: Sequence[Cand], evs: dict, lw: np.ndarray, lp: np.ndarray, short: np.ndarray, gold: dict | None = None,
                hint_one: bool = False, contents=None) -> list:
    """The decoder's items of a book: one for each shortlisted candidate (and the first música línea), in order, with the
    state-independent features. ``gold``: the true label of a position (training)."""
    from aitu_backend.skeleton.decoder import Item, ev_features

    items, last = [], -2
    for i, c in enumerate(cands):
        if not (short[i] or i == 0):
            continue
        ev = evs[c.pos]
        ev.idx = i
        ev.lw, ev.lp = float(lw[i]), float(lp[i])
        ef = ev_features(ev, float(lw[i]), float(lp[i]), hint_one, contents)
        items.append(Item(ev, ef, i == 0, (gold or {}).get(c.pos, "none") if i else "work", i != last + 1))
        last = i
    return items


def fit_model(train: Sequence[TrainBook], with_text: bool = False, l2: float = 3.0, pos_w: float = 4.0, ow_w: float = 0.5,
              recall_low: float = 0.99, epochs: int = 10, margin: float | None = None, use_contents: bool = False,
              verbose: bool = False, method: str = "ml", dec_l2: float = 1.0, passes: int = 1, dec_pos_w: float = 1.0) -> SplitModel:
    """Learn the layout stage (and, with ``with_text``, the whole-book decoder with each book's own reader) from the training books.
    The layout scores the decoder trains on are out-of-fold (an inner leave-one-book-out), as the held-out book's will be."""
    model, rows, oof = fit_layout(train, l2, pos_w, ow_w, recall_low)
    if not with_text:
        return model
    from aitu_backend.skeleton.decoder import MARGIN, fit_decoder, fit_decoder_ml

    books = []
    for j, (tb, r) in enumerate(zip(train, rows)):
        if tb.reader is None:
            raise ValueError("with_text needs a reader for every training book")
        lw, lp = _logit(oof[j]["work"]), _logit(oof[j]["part"])
        sl = (np.maximum(oof[j]["work"], oof[j]["part"]) >= model.low) | r.forced
        contents = tb.contents if use_contents else None
        if contents:
            pages = _contents_pages(contents)
            sl = sl | np.array([c.page in pages for c in r.cands])
        evs = evidence_of(tb.book, [c for c, s_ in zip(r.cands, sl) if s_], tb.reader, tb.memo)
        gold = {c.pos: ("work" if c.pos in tb.works else "part" if c.pos in tb.parts else "none") for c in r.cands}
        books.append(build_items(r.cands, evs, lw, lp, sl, gold, bool(tb.hint is not None and tb.hint.one_work and tb.onework), contents))
    if method == "ml":
        model.dec = fit_decoder_ml(books, l2=dec_l2, pos_w=dec_pos_w, passes=passes)
        model.info["decoder"] = f"softmax on the gold paths (+{passes - 1} passes on the search's own states), l2 {dec_l2}, contents={use_contents}"
    else:
        model.dec = fit_decoder(books, epochs=epochs, margin=MARGIN if margin is None else margin, verbose=verbose)
        model.info["decoder"] = f"perceptron, {epochs} epochs, contents={use_contents}"
    return model


# --------------------------------------------------------------------------------------------------------------------
# splitting a book


@dataclass
class Start:
    page: int
    linea: int
    type: str  # work, part
    p: float
    signals: list[str] = field(default_factory=list)
    text: str = ""
    boxes: list[list[float]] = field(default_factory=list)  # the text boxes above it that were read
    lines: list[dict] = field(default_factory=list)  # the OCR lines of its strip: text, box (points), conf, page
    form: str = "none"  # the form of the work that was open when it was decided (context)
    side: str = ""  # what was read at the left of its first staff ("Var. II.", "TEMA.", "5.")
    is_set: bool = False  # a work start that opens a SET of Roman-numeral pieces (truth rule 16): its parts are pieces

    @property
    def pos(self) -> tuple[int, int]:
        return (self.page, self.linea)


@dataclass
class SplitResult:
    page_kinds: dict[int, str]
    starts: list[Start]  # in order; the first is a work
    last: tuple[int, int] | None  # the last música línea of the book
    texts: dict[tuple[int, int], str] = field(default_factory=dict)
    scores: dict[tuple[int, int], tuple[float, float]] = field(default_factory=dict)  # (work p, part p) of the layout stage, every línea
    lines: dict[tuple[int, int], list[dict]] = field(default_factory=dict)  # the OCR lines of every strip read
    sides: dict[tuple[int, int], list[dict]] = field(default_factory=dict)  # the OCR lines at the left of every first staff read
    margins: dict[tuple[int, int], float] = field(default_factory=dict)  # decoder: score gap to the best other labelling, by start
    short: set[tuple[int, int]] = field(default_factory=set)  # the líneas that were read (the layout shortlist)

    def works(self) -> list[Start]:
        return [s for s in self.starts if s.type == "work"]

    def spans(self, cands_order: Sequence[tuple[int, int]]) -> list[tuple[Start, tuple[int, int], tuple[int, int]]]:
        """(work start, first línea, last línea) for each work, from the ordered list of música líneas."""
        order = list(cands_order)
        ws = self.works()
        out = []
        for i, w in enumerate(ws):
            a = order.index(w.pos)
            b = order.index(ws[i + 1].pos) - 1 if i + 1 < len(ws) else len(order) - 1
            out.append((w, order[a], order[b]))
        return out


def _why(c: Cand, ev=None, st=None, label: str = "work") -> list[str]:
    ln = c.ln
    s = []
    if ln.prev_bar in ("final", "double"):
        s.append("final_bar_before")
    if ln.gap_rel is not None and ln.gap_rel >= 1.25:
        s.append("gap_above")
    if any(t.region == "gap" and not t.recurring for t in ln.text):
        s.append("heading_above")
    if any(t.region == "side" and not t.recurring for t in ln.text):
        s.append("label_at_side")
    if (ln.indent_book_ss or 0.0) > 2.5:
        s.append("indent")
    if ln.time_sig:
        s.append("time_signature")
    if ln.key_changed:
        s.append("key_change")
    if ln.pages_between:
        s.append("after_non_music_pages")
    if ev is not None:
        i, h = ev.info, ev.info.head
        if not i.empty:
            if h.title_like and not h.tempo_only:
                s.append("title_text")
            if st is not None and i.opus and i.opus != st.opus:
                s.append("new_opus")
            if st is not None and i.item is not None and st.num is not None and i.item == st.num + 1:
                s.append("next_in_sequence")
        if not ev.side.empty and ev.side.kind in ("var", "thema", "roman", "num", "finale"):
            s.append(f"side_{ev.side.kind}")
        if st is not None and st.form in ("multi", "coll"):
            s.append(f"{st.form}_open")
    return s


def _contents_pages(contents) -> set[int]:
    from aitu_backend.skeleton.decoder import contents_pages

    return contents_pages(contents)


def split_book(book: BookSignals, reader: TextReader | None = None, model: SplitModel | None = None,
               hint: FileHint | None = None, kinds: dict[int, str] | None = None, contents=None) -> SplitResult:
    """The starts of the works and parts of a book. ``reader``: the text hook (None: layout alone). ``hint``: the file
    name's hint (a name that names one work is a strong prior against more work starts). ``contents``: the entries of the printed
    table of contents (``decoder.ContentsEntry``), optional.

    Layout alone: two regressions and their thresholds. With a reader: the layout scores shortlist the líneas worth reading (the strip
    above each and the label at the left of its staff are read), and the whole-book decoder labels every candidate (none, work, part)
    from the layout scores, the print and the numbering of the book so far, the best labelling of the whole book at once."""
    from aitu_backend.skeleton.decoder import advance_state, INIT_STATE, decode

    model = model or default_model()
    kinds = kinds or page_kinds(book, reader)
    cands = candidates_of(book, kinds)
    if not cands:
        return SplitResult(kinds, [], None)
    XL = np.array([layout_features(c.ps, c.ln, c.idx) for c in cands], dtype=float)
    pw = model.layout["work"].prob(XL)
    pp = model.layout["part"].prob(XL)
    use_text = reader is not None and model.dec is not None and not isinstance(reader, NullTextReader)
    scores = {c.pos: (float(pw[i]), float(pp[i])) for i, c in enumerate(cands)}
    one = hint is not None and hint.one_work
    if use_text:
        sl = np.maximum(pw, pp) >= model.low
        sl[0] = True
        cpages = _contents_pages(contents)
        if cpages:
            sl |= np.array([c.page in cpages for c in cands])
        short = [c for c, s_ in zip(cands, sl) if s_]
        evs = evidence_of(book, short, reader)
        items = build_items(cands, evs, _logit(pw), _logit(pp), sl, None, one, contents)
        dec = decode(items, model.dec)[0]
        starts: list[Start] = []
        st = INIT_STATE
        texts = {c.pos: evs[c.pos].text for c in short if evs[c.pos].text}
        lines = {c.pos: evs[c.pos].lines for c in short if evs[c.pos].lines}
        sides = {c.pos: evs[c.pos].side_lines for c in short if evs[c.pos].side_lines}
        margins = {}
        by_pos = {c.pos: c for c in cands}
        for it, lab, mg, loc in zip(items, dec.labels, dec.margins, dec.local):
            if it.skipped_before and st.prev_start:
                from dataclasses import replace

                st = replace(st, prev_start=False)
            if lab != "none":
                c = by_pos[it.ev.pos]
                p = 1.0 if it.forced else min(loc, 1.0 / (1.0 + math.exp(-mg)))  # how sure: the model's own probability, and the beam's margin
                s = it.ev.side
                starts.append(Start(c.page, c.linea, lab, p, (["first_music"] if it.forced else []) + _why(c, it.ev, st, lab), it.ev.text,
                                    [list(t.box) for t in c.boxes_to_read()], it.ev.lines, st.form,
                                    s.text if not s.empty else "", lab == "work" and advance_state(st, lab, it.ev).setf))
                margins[c.pos] = mg
            st = advance_state(st, lab, it.ev)
        return SplitResult(kinds, starts, cands[-1].pos, texts, scores, lines, sides, margins, {c.pos for c in short})
    if one:
        pw = 1.0 / (1.0 + np.exp(-(_logit(pw) + ONEWORK_LOGIT)))
        scores = {c.pos: (float(pw[i]), float(pp[i])) for i, c in enumerate(cands)}
    th = model.th["layout"]
    starts = []
    for i, c in enumerate(cands):
        pw_i, pp_i = float(pw[i]), float(pp[i])
        if i == 0:
            kind, p = "work", 1.0
        elif pw_i >= th["work"]:
            kind, p = "work", pw_i
        elif pp_i >= th["part"]:
            kind, p = "part", pp_i
        else:
            continue
        sig = (["first_music"] if i == 0 else []) + _why(c)
        starts.append(Start(c.page, c.linea, kind, p, sig, "", [list(t.box) for t in c.boxes_to_read()], [], "none"))
    return SplitResult(kinds, starts, cands[-1].pos, {}, scores, {})
