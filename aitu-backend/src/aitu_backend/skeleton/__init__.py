"""The work skeleton of a big music PDF (implementation 09, Phase 3): where each work starts and ends.

``signals`` (task 3.2) computes, by code, from the page segmenter, the layout evidence that a new work starts at a línea and the
boxes of the text that sits in those places only. ``split`` (task 3.4) shortlists the líneas where a start is likely and, when a text
reader is plugged in, reads the strip above each and the label at the left of its staff; ``decoder`` (task 3.7) labels every candidate
(none, work, part) for the whole book at once, from the layout scores, the print (``labels``) and the numbering so far (an optional
table of contents nominates pages). ``assemble`` and ``fields`` give each work its printed fields. ``model`` is the skeleton file.

    python -m aitu_backend.skeleton PDF --out skeleton.json [--seg-dir DIR] [--workers 8]
"""

from __future__ import annotations

import argparse
import dataclasses
import time
from dataclasses import dataclass, field
from pathlib import Path

from aitu_backend.skeleton.assemble import REVIEW_BELOW, build_works, part_kind
from aitu_backend.skeleton.model import (Evidence, FileHint, Part, Pos, Printed, Skeleton, VERSION, Work, derive_from_path,
                                         file_sha1, parse_file_hint)
from aitu_backend.skeleton.split import (BoxRef, NullTextReader, SplitModel, SplitResult, TextReader, default_model, split_book,
                                         text_features)
from aitu_backend.skeleton.structure import build_input
from aitu_backend.skeleton.structure_fields import build_works as structure_works
from aitu_backend.skeleton.structure_reader import OpenCodeReader, StructureFailed, StructureReader, read_structure

__all__ = ["build_skeleton", "decoder_stage", "refine_skeleton", "Stage", "skeleton_from_split", "Skeleton", "Work", "Part", "Pos", "Printed", "Evidence", "FileHint",
           "VERSION", "TextReader", "BoxRef", "NullTextReader", "parse_file_hint", "main", "REVIEW_BELOW"]


def skeleton_from_split(res: SplitResult, pdf: str, pdf_id: str, n_pages: int, sha1: str = "", hint: FileHint | None = None,
                        derived: dict | None = None, timing: dict | None = None, book=None, reader=None, folder: str = "") -> Skeleton:
    """The skeleton file from a split result: a work runs from its start to the last música línea before the next work start
    (or the last música línea of the book); the part starts between two work starts are its parts. With ``book`` (the signals)
    the printed fields, the groups, the evidence and the review flags are filled from the OCR lines the split kept (and
    ``reader``, which reads the numeral at the side of each work's first staff)."""
    works = build_works(res, book, reader, hint, folder, derived)
    return Skeleton(pdf, pdf_id, sha1, n_pages, dict(res.page_kinds), works, hint, timing or {})


@dataclass
class Stage:
    """The decoder's skeleton and what it was made from (the signals, the split result with its OCR lines, the file facts), kept so that
    ``refine_skeleton`` can read the structure with an LLM later: no second segmentation, no second OCR."""

    skeleton: Skeleton
    book: object  # signals.BookSignals
    res: SplitResult
    hint: FileHint
    rel: str  # the path in the library (the model's file hint)
    folder: str
    derived: dict
    text_reader: object | None = None
    timing: dict = field(default_factory=dict)


def decoder_stage(pdf_path: str | Path, seg_dir: str | Path | None = None, workers: int = 4, text_reader: TextReader | None = None,
                  model: SplitModel | None = None, contents=None, rel: str | Path | None = None) -> Stage:
    """The decoder's skeleton of a PDF (what ``build_skeleton`` returns without a structure reader) and its stage: signals (segmenting
    the pages, or reading ``seg_dir``), the text read where a start is likely, the splitter, then the printed fields. ``rel``: the
    path of the book in the library (``Chopin/nocturnes/nocturne_op9.pdf``) when ``pdf_path`` is a copy of it somewhere else (the
    ingest job's own copy): the file name hint, the composer and the genre come from it, as from the real path. Default: from ``pdf_path``."""
    from aitu_backend.ocr.core.pdfs import PARTITURAS
    from aitu_backend.skeleton.signals import book_signals, resolve_pdf

    t0 = time.perf_counter()
    path, pid = resolve_pdf(pdf_path)
    book = book_signals(path, workers=workers, seg_dir=seg_dir)
    t1 = time.perf_counter()
    hint = parse_file_hint(path if rel is None else rel)
    if text_reader is not None and hasattr(text_reader, "set_path"):
        text_reader.set_path(pid, path)  # the reader reads this very file, whatever its id says
    timed = _Timed(text_reader) if text_reader is not None else None
    res = split_book(book, timed, model, hint, contents=contents)
    t2 = time.perf_counter()
    ocr_split = timed.seconds if timed else 0.0
    if rel is not None:
        rel_path = Path(str(rel))
    else:
        try:
            rel_path = Path(path).relative_to(PARTITURAS)
        except ValueError:
            rel_path = Path(Path(path).name)
    derived = derive_from_path(rel_path)
    folder = str(rel_path.parent) if str(rel_path.parent) != "." else ""
    works = build_works(res, book, timed, hint, folder, derived) if timed else build_works(res, None, None, hint, folder, derived)
    t3 = time.perf_counter()
    ocr_all = timed.seconds if timed else 0.0
    # (the segmentation and the signals run together page by page: the segmentation share is an estimate from the medians)
    seg_s = max(book.timing.get("with_segmentation_s_median", 0.0) - book.timing.get("signals_s_median", 0.0), 0.0)
    timing = {"segment": round(seg_s * book.timing.get("pages", 0) / max(workers, 1), 3) if seg_dir is None else 0.0,
              "signals": round(t1 - t0, 3), "ocr": round(ocr_all, 3), "split": round(t2 - t1 - ocr_split, 3),
              "fields": round(t3 - t2 - (ocr_all - ocr_split), 3), "total": round(t3 - t0, 3)}
    sk = Skeleton(str(rel_path) if str(rel_path) != Path(path).name else str(path), pid, file_sha1(path), book.n_pages, dict(res.page_kinds), works,
                  hint, timing)
    return Stage(sk, book, res, hint, str(rel_path), folder, derived, timed, timing)


def refine_skeleton(stage: Stage, structure: StructureReader, field_source: dict | None = None) -> Skeleton:
    """The skeleton with the starts and parts read by the LLM (``structure``) from the stage's own signals and OCR lines. Any failure
    (the reader cannot be run, a timeout, a tool used, an answer invalid twice) gives the decoder's skeleton, with the reason in
    ``structure["failure"]``. ``splitter`` says which of the two made the file."""
    t0 = time.perf_counter()
    base = stage.skeleton
    info: dict = {"model": getattr(structure, "model", None)}

    def done(sk: Skeleton, **kw) -> Skeleton:
        info.update(kw)
        info["seconds"] = round(time.perf_counter() - t0, 3)
        timing = dict(base.timing_s, structure=info["seconds"])
        return dataclasses.replace(sk, timing_s=timing, structure=info)

    if not stage.res.lines:
        return done(base, failure="no OCR text: the decoder ran without a text reader")
    inp = build_input(stage.book, stage.res, stage.rel)
    try:
        run = read_structure(inp, structure)
    except StructureFailed as e:
        return done(base, failure=e.reason, candidates=len(inp.cands))
    works = structure_works(inp, run.answer, stage.res, stage.book, stage.hint, stage.folder, stage.derived,
                            [(w.start.page, w.start.linea) for w in base.works], field_source)
    for k in ("tool_events", "calls", "in_tokens", "out_tokens"):
        if hasattr(structure, k):
            info[k] = getattr(structure, k)
    sk = dataclasses.replace(base, works=works, splitter="llm")
    return done(sk, windows=run.windows, retries=run.retries, repairs=run.repairs, candidates=len(inp.cands), decoder_works=len(base.works))


def build_skeleton(pdf_path: str | Path, seg_dir: str | Path | None = None, workers: int = 4,
                   text_reader: TextReader | None = None, model: SplitModel | None = None, contents=None,
                   structure: StructureReader | None = None) -> Skeleton:
    """The skeleton of a PDF: signals (segmenting the pages, or reading ``seg_dir``), the text read where a start is likely, the
    splitter, then the printed fields. ``text_reader``: the text hook (None: layout alone, no printed fields). ``contents``: the
    entries of the printed table of contents (``decoder.ContentsEntry``; None: the book has none or it was not read). ``structure``: a
    ``StructureReader`` (None, the default: the decoder's skeleton as it always was); with one, the LLM reads the starts and parts
    from the same signals and OCR, and on any failure the decoder's skeleton comes back with the reason in the file."""
    stage = decoder_stage(pdf_path, seg_dir, workers, text_reader, model, contents)
    return stage.skeleton if structure is None else refine_skeleton(stage, structure)


class _Timed:
    """A reader that adds up the seconds it spends (``read`` and ``read_boxes``)."""

    def __init__(self, inner: TextReader):
        self.inner, self.seconds = inner, 0.0
        if hasattr(inner, "read_boxes"):
            self.read_boxes = self._read_boxes
        for k in ("min_conf", "min_alnum"):
            if hasattr(inner, k):
                setattr(self, k, getattr(inner, k))
        if hasattr(inner, "set_path"):
            self.set_path = inner.set_path

    def read(self, boxes):
        t = time.perf_counter()
        out = self.inner.read(boxes)
        self.seconds += time.perf_counter() - t
        return out

    def _read_boxes(self, boxes):
        t = time.perf_counter()
        out = self.inner.read_boxes(boxes)
        self.seconds += time.perf_counter() - t
        return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m aitu_backend.skeleton", description="The work skeleton of a PDF")
    ap.add_argument("pdf", help="a path, or relative to the library")
    ap.add_argument("--out", help="the skeleton JSON file (default: print a summary only)")
    ap.add_argument("--seg-dir", help="folder of cached page segments (pNNNN.json)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-ocr", action="store_true", help="layout only: no text, no printed fields")
    ap.add_argument("--structure", choices=["opencode"], help="refine the starts and parts with an LLM (needs the text): the decoder's "
                    "skeleton is kept, with the reason in the file, when the model cannot be used")
    ap.add_argument("--structure-model", default=None, help="the model name of the reader (default: the OpenCode DeepSeek Flash)")
    ap.add_argument("--structure-timeout", type=float, default=1800, help="seconds for one model call")
    ap.add_argument("--structure-events", help="folder where the event log of every model call is kept")
    ap.add_argument("--decoder-out", help="with --structure: write the decoder's skeleton here first, before the model is asked")
    a = ap.parse_args(argv)
    reader = None
    if not a.no_ocr:
        from aitu_backend.skeleton.text import TesseractReader

        reader = TesseractReader(threads=a.workers)
    stage = decoder_stage(a.pdf, a.seg_dir, a.workers, reader)
    if reader is not None:
        reader.close()
    sk = stage.skeleton
    if a.structure:
        if a.decoder_out:
            sk.save(a.decoder_out)
        from aitu_backend.skeleton.structure_reader import DEFAULT_MODEL

        sk = refine_skeleton(stage, OpenCodeReader(a.structure_model or DEFAULT_MODEL, a.structure_timeout, events_dir=a.structure_events))
    if a.out:
        sk.save(a.out)
    parts = sum(len(w.parts) for w in sk.works)
    print(f"{sk.pdf_id}: {sk.pages} pages, {len(sk.works)} works, {parts} parts, {sk.timing_s}")
    if sk.structure is not None:
        print(f"  splitter: {sk.splitter}; structure: {sk.structure}")
    for w in sk.works:
        pr = w.printed
        print(f"  {w.index:3d} ({w.start.page},{w.start.linea}) - ({w.end.page},{w.end.linea}) conf {w.confidence:.2f}"
              f"{' REVIEW' if w.review else ''} parts {len(w.parts)} | {pr.title!r} {pr.opus!r} {pr.number!r} {pr.key!r}"
              f" | {' '.join(w.signals[:4])}")
