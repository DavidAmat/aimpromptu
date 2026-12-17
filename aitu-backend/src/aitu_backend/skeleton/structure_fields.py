"""The works and parts of an LLM answer as skeleton objects, fields from two readers (implementation 09, phase 3, task 3.11).

An answer of ``structure.py`` is line references. Here they become text and evidence (``llm_fields``); the heading parsers of the
decoder (``fields.analyze_heading`` and ``group_of``, run on the OCR lines at the LLM's starts) give a second reading of the same
lines; ``FIELD_SOURCE`` says which reader each field comes from. It was chosen on the 16 dev books only and frozen
(``lab/skeleton/structure_eval.py`` is the measure). Every printed field keeps an evidence entry with a box.
"""

from __future__ import annotations

import re
from typing import Sequence

from aitu_backend.skeleton.assemble import REVIEW_BELOW, _fix_lone, _is_junk, clean_lines, part_kind  # noqa: F401
from aitu_backend.skeleton.fields import analyze_heading, derived_fields, group_of
from aitu_backend.skeleton.model import Evidence, FileHint, Part, Pos, Printed, Work
from aitu_backend.skeleton.signals import BookSignals
from aitu_backend.skeleton.split import SplitResult
from aitu_backend.skeleton.structure import FIELDS, SIDE_MIN_CONF, BookInput, Line

__all__ = ["FIELD_SOURCE", "SOURCES", "llm_fields", "parser_reading", "heading_lines_at", "build_works", "disagreement", "field_text"]

FIELD_ORDER = FIELDS + ("group",)
SOURCES = ("llm", "parser", "parser_or_llm", "llm_or_parser")
# field -> source: chosen on the 16 dev books (works found exactly, normalized match), then frozen
FIELD_SOURCE: dict[str, str] = {"title": "llm_or_parser", "subtitle": "llm_or_parser", "opus": "parser_or_llm", "number": "llm", "key": "parser",
                                "composer": "parser", "other": "llm", "group": "parser_or_llm"}


def _cut(text: str, spans: dict, drop: tuple[str, ...]) -> str:
    """``text`` without the spans of the fields in ``drop`` (a line that holds opus and number and a title)."""
    rm = sorted((spans[f] for f in drop if f in spans), reverse=True)
    for a, b in rm:
        text = text[:a] + " " + text[b:]
    return re.sub(r"\s+", " ", text).strip(" ,;:-./")


_LEAD_NUM = re.compile(r"^\s*\(?(\d{1,3}[.)])\s+(?=\S)")
_TRAIL_ROMAN = re.compile(r"(?<=[^\W\d_]\s)([IVXLC]{1,6}[.]?)\s*$")


def field_text(f: str, ln: Line, claimed: set[str]) -> str:
    """The text of a printed field taken from one OCR line. A line that several fields claim is cut: the opus gets its span, the number
    its span, the other fields the rest. A line claimed by one field is used whole."""
    from aitu_backend.skeleton.heading import scan_heading

    t = ln.text.strip()
    if len(claimed) < 2:
        return t
    _, spans = scan_heading(t, slash=False)
    if "number" not in spans:  # the number forms scan_heading does not know: a leading item number "1. Title", a trailing Roman numeral "SONATA XIV."
        m = _LEAD_NUM.match(t) or _TRAIL_ROMAN.search(t)
        if m:
            spans["number"] = m.span(1)
    cat = {"catalogue": spans["catalogue"]} if "catalogue" in spans else {}
    if f == "opus":
        sp = spans.get("opus") or spans.get("catalogue")
        return t[sp[0]:sp[1]].strip(" ,;:") if sp else t
    if f == "number":
        sp = spans.get("number")
        return t[sp[0]:sp[1]].strip(" ,;:") if sp else t
    if f == "key":
        sp = spans.get("key")
        return t[sp[0]:sp[1]].strip(" ,;:") if sp else t
    drop = tuple(x for x, g in (("opus", "opus"), ("number", "number"), ("catalogue", "opus")) if g in claimed)
    cut = _cut(t, {**spans, **cat}, drop)
    return cut or t


def _claims(o: dict) -> dict[str, set[str]]:
    c: dict[str, set[str]] = {}
    for f in FIELDS:
        for lid in o[f]:
            c.setdefault(lid, set()).add(f)
    return c


def _ev(field_: str, ln: Line, text: str) -> dict:
    return {"field": field_, "page": ln.page, "box": [round(float(v), 1) for v in ln.box], "text": text, "source": "ocr", "conf": ln.conf}


def llm_fields(o: dict, inp: BookInput) -> tuple[dict, list[dict], str | None]:
    """printed, evidence, group of a clean work entry (everything from line ids)."""
    lines = inp.lines()
    claims = _claims(o)
    printed: dict = {"title": None, "subtitle": None, "opus": None, "number": None, "key": None, "composer": None, "other": []}
    ev: list[dict] = []
    for f in FIELDS:
        texts = []
        for lid in o[f]:
            ln = lines[lid]
            t = field_text(f, ln, claims[lid])
            if t:
                texts.append(t)
                ev.append(_ev(f, ln, t))
        if f == "other":
            printed["other"] = texts
        elif texts:
            printed[f] = (" " if f in ("opus", "number") else " / ").join(texts)
    group = None
    gt = []
    for lid in o["group"]:
        ln = lines[lid]
        gt.append(ln.text.strip())
        ev.append(_ev("group", ln, ln.text.strip()))
    if gt:
        group = " / ".join(gt)
    return printed, ev, group


# --------------------------------------------------------------------------------------------------------------------
# the parser reading of the same lines


def heading_lines_at(res: SplitResult, book: BookSignals, pos: tuple[int, int]) -> list[dict]:
    """The OCR lines of a start as the decoder's fields stage reads them: the strip lines above it (junk left out) and then the lines
    beside its first staff. Only what the splitter already read: no second OCR."""
    ps = book.page(pos[0])
    space, width = (ps.space, ps.width) if ps is not None else (None, None)
    side = [x for x in res.sides.get(pos, []) if x["conf"] >= SIDE_MIN_CONF]
    return clean_lines(list(res.lines.get(pos, [])), space, width) + [
        {**x, "text": _fix_lone(x["text"])} for x in side if not _is_junk(_fix_lone(x["text"]), x["conf"], False, True)]


def parser_reading(inp: BookInput, answer: dict, res: SplitResult, book: BookSignals) -> list[tuple[dict, list[dict], str | None, list[dict]]]:
    """For each work of an answer: ``(printed, evidence, group, group evidence)`` as ``fields.analyze_heading`` / ``group_of`` read the
    lines at its start (the groups follow the printed numbers through the whole book)."""
    by = inp.cand_by_id()
    an = [analyze_heading(heading_lines_at(res, book, by[o["start"]].pos)) for o in answer["works"]]
    groups = group_of(an)
    return [(a.printed, a.evidence, g["group"], g["evidence"]) for a, g in zip(an, groups)]


def _pick(source: str, llm, parser, empty) -> str:
    """Which reader a field comes from, given both values: ``llm`` / ``parser`` (their own), or the first non-empty of the pair."""
    if source == "llm":
        return "llm"
    if source == "parser":
        return "parser"
    if source == "parser_or_llm":
        return "parser" if not empty(parser) else "llm"
    return "llm" if not empty(llm) else "parser"


def _evidence(e: dict, page: int) -> Evidence:
    return Evidence(e["field"], e.get("page", page), [round(float(v), 1) for v in e["box"]], e["text"], e.get("source", "ocr"), e.get("conf"))


def combine(o: dict, inp: BookInput, parsed: tuple, source: dict[str, str], page: int) -> tuple[Printed, str | None, list[Evidence]]:
    """printed, group and evidence of a work: each field from the reader ``source`` names."""
    lp, lev, lg = llm_fields(o, inp)
    pp, pev, pg, pgev = parsed
    printed: dict = {}
    ev: list[Evidence] = []
    group = None
    for f in FIELD_ORDER:
        if f == "group":
            lv, pv, empty = lg, pg, (lambda v: not v)
        else:
            lv, pv, empty = lp[f], pp.get(f), (lambda v: not v)
        use = _pick(source.get(f, "llm"), lv, pv, empty)
        val = lv if use == "llm" else pv
        if f == "group":
            group = val
            src_ev = [e for e in lev if e["field"] == "group"] if use == "llm" else pgev
        else:
            printed[f] = val if val else ([] if f == "other" else None)
            src_ev = [e for e in lev if e["field"] == f] if use == "llm" else [e for e in pev if e["field"] == f]
        ev += [_evidence(e, page) for e in src_ev if e.get("box")]
    return Printed(**printed), group, ev


def disagreement(llm_starts: Sequence[tuple[int, int]], decoder_starts: Sequence[tuple[int, int]]) -> set[tuple[int, int]]:
    """The LLM works to review: a start the decoder does not have, and the LLM work that holds a decoder start the LLM does not have."""
    L, D = sorted(llm_starts), set(decoder_starts)
    flagged = {p for p in L if p not in D}
    for d in D:
        if d in set(L):
            continue
        before = [p for p in L if p <= d]
        if before:
            flagged.add(before[-1])
    return flagged


def build_works(inp: BookInput, answer: dict, res: SplitResult, book: BookSignals, hint: FileHint | None, folder: str, derived: dict,
                decoder_starts: Sequence[tuple[int, int]] | None = None, source: dict[str, str] | None = None) -> list[Work]:
    """The ``Work`` list of an LLM answer: spans from its starts and the book's músic líneas, parts, the printed fields from the two
    readers, the derived fields and the review flags (low sureness, a printed field against the file name, the decoder disagrees)."""
    src = FIELD_SOURCE if source is None else source
    by = inp.cand_by_id()
    ws = answer["works"]
    parsed = parser_reading(inp, answer, res, book) if any(v != "llm" for v in src.values()) else [({}, [], None, [])] * len(ws)
    starts = [by[o["start"]].pos for o in ws]
    flagged = disagreement(starts, decoder_starts) if decoder_starts is not None else set()
    works: list[Work] = []
    for i, (o, pos) in enumerate(zip(ws, starts)):
        nxt = starts[i + 1] if i + 1 < len(ws) else None
        end = inp.order[inp.order.index(nxt) - 1] if nxt else inp.order[-1]
        printed, group, ev = combine(o, inp, parsed[i], src, pos[0])
        sure = o.get("sure")
        sure = float(sure) if isinstance(sure, (int, float)) and not isinstance(sure, bool) else 0.5
        sig = ["llm"] + (["decoder_disagrees"] if pos in flagged else [])
        w = Work(i + 1, Pos(*pos), Pos(*end), printed, group, ev, sig, round(sure, 3), sure < REVIEW_BELOW or pos in flagged, [], dict(derived))
        for k, p in enumerate(o["parts"]):
            pc = by[p["start"]]
            lns = [inp.lines()[x] for x in p["heading"]]
            w.parts.append(Part(k + 1, Pos(pc.page, pc.linea), p["kind"], " / ".join(x.text.strip() for x in lns) or None,
                                [Evidence("heading", x.page, [round(float(v), 1) for v in x.box], x.text.strip(), "ocr", x.conf) for x in lns]))
        d, review = derived_fields(w, hint, folder)
        w.derived = {**w.derived, **d}
        w.review = w.review or review
        if review:
            w.signals = w.signals + ["disagrees_with_file_name"]
        works.append(w)
    if hint is not None and hint.one_work and len(works) > 1:
        for w in works:
            w.review = True
    return works
