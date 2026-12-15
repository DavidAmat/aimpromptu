"""The structure of a book read by an LLM: one call per book over the candidate starts (implementation 09, phase 3, task 3.11).

The decoder (``decoder.py``) answers at once; this module is the second reader that refines it. From what the splitter already
computed (``SplitResult``: the shortlisted candidates, the OCR lines of the strip above each and of the label beside its staff) it
builds ONE prompt per book (more only when the book is long: see ``make_windows``), reads the answer as JSON and checks it. The
answer holds works and parts as references to OCR line ids: nothing is typed by the model, so nothing can be invented. Code turns the
ids into text and evidence boxes (``structure_fields.py``); ``structure_reader.py`` asks a model.

The prompt text ``PROMPT_TASK`` is frozen (the trial of the lab, ``test_skeleton_structure.py`` holds its sha1). No other module of
this package imports a lab file and this one imports no model client.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Sequence

from aitu_backend.skeleton.signals import BookSignals
from aitu_backend.skeleton.split import SplitResult, candidates_of

__all__ = ["Line", "Cand", "BookInput", "Window", "Invalid", "PROMPT_TASK", "MAX_PROMPT_TOKENS", "build_input", "build_prompt",
           "window_prompt", "make_windows", "est_tokens", "parse_json", "validate", "merge_windows", "retry_prompt", "PART_KINDS",
           "FIELDS"]

MAX_PROMPT_TOKENS = 25_000  # a book whose prompt is over this is split into windows (see ``make_windows``)
CONTEXT_CANDS = 14  # candidates of the previous section shown again (already decided) at the top of the next one
HEADER_TOKENS = 3600
SIDE_MIN_CONF = 0.4  # the label beside the staff is one or two characters: a lower bar than the strips'
FIELDS = ("title", "subtitle", "opus", "number", "key", "composer", "other")
PART_KINDS = ("movement", "variation", "theme", "finale", "piece")


# --------------------------------------------------------------------------------------------------------------------
# the input


@dataclass
class Line:
    id: str  # "12.1" (strip line 1 of candidate 12) or "12.s1" (a line beside the staff)
    text: str
    box: list[float]
    conf: float
    page: int
    h_ss: float  # height in staff spaces
    align: str  # center, left, right
    side: bool = False


@dataclass
class Cand:
    id: int  # 1.. in book order
    page: int
    linea: int
    cues: dict
    lines: list[Line] = field(default_factory=list)

    @property
    def pos(self) -> tuple[int, int]:
        return (self.page, self.linea)


@dataclass
class BookInput:
    pdf_id: str
    pdf: str
    n_pages: int
    non_music: dict[int, str]  # page -> kind, for the pages that are not music
    first_music: int
    last_music: int
    cands: list[Cand]
    order: list[tuple[int, int]]  # every música línea of the book (the shortlist is a subset)
    page_kinds: dict[int, str] = field(default_factory=dict)
    hint: str = ""
    n_short: int = 0

    def lines(self) -> dict[str, Line]:
        if not hasattr(self, "_lines"):
            self._lines = {ln.id: ln for c in self.cands for ln in c.lines}
        return self._lines

    def cand_by_id(self) -> dict[int, Cand]:
        return {c.id: c for c in self.cands}

    def to_json(self) -> dict:
        return {"pdf_id": self.pdf_id, "pdf": self.pdf, "n_pages": self.n_pages, "non_music": {str(k): v for k, v in self.non_music.items()},
                "first_music": self.first_music, "last_music": self.last_music, "order": self.order, "hint": self.hint,
                "page_kinds": {str(k): v for k, v in self.page_kinds.items()},
                "cands": [{"id": c.id, "page": c.page, "linea": c.linea, "cues": c.cues, "lines": [ln.__dict__ for ln in c.lines]}
                          for c in self.cands]}

    @classmethod
    def from_json(cls, m: dict) -> "BookInput":
        cands = [Cand(c["id"], c["page"], c["linea"], c["cues"], [Line(**ln) for ln in c["lines"]]) for c in m["cands"]]
        return cls(m["pdf_id"], m["pdf"], m["n_pages"], {int(k): v for k, v in m["non_music"].items()}, m["first_music"], m["last_music"],
                   cands, [tuple(p) for p in m["order"]], {int(k): v for k, v in m.get("page_kinds", {}).items()}, m["hint"], len(cands))


def _bar(prev_bar: str | None) -> str:
    b = prev_bar or ""
    if b in ("final", "double"):
        return b
    return "repeat" if b.startswith("repeat") else "none"


def _align(box: Sequence[float], width: float) -> str:
    cx = (box[0] + box[2]) / 2.0
    if abs(cx - width / 2.0) <= 0.07 * width:
        return "center"
    return "left" if cx < width / 2.0 else "right"


def build_input(book: BookSignals, res: SplitResult, hint: str) -> BookInput:
    """The input of a book from what the splitter already read: the shortlisted candidates (``res.short``) in book order, each with the
    OCR lines of its strip (``res.lines``) and of the label beside its staff (``res.sides``), and the layout cues of its signals.
    No second OCR and no second segmentation. ``hint``: the file path (a hint for the model only)."""
    cands = candidates_of(book, res.page_kinds)
    out: list[Cand] = []
    for c in cands:
        if c.pos not in res.short:
            continue
        ps, ln = c.ps, c.ln
        space = ps.space or 5.0
        cues = {"bar": _bar(ln.prev_bar), "gap": round(float(ln.gap_rel), 1) if ln.gap_rel is not None else None,
                "indent": round(float(ln.indent_book_ss), 0) if ln.indent_book_ss is not None else None,
                "time": bool(ln.time_sig), "key": bool(ln.key_changed), "first": bool(ln.first_on_page),
                "skipped": int(ln.pages_between or 0)}
        cd = Cand(len(out) + 1, c.page, c.linea, cues)
        for k, x in enumerate(res.lines.get(c.pos, []), 1):
            cd.lines.append(Line(f"{cd.id}.{k}", x["text"], x["box"], round(x["conf"], 3), c.page, round((x["box"][3] - x["box"][1]) / space, 1),
                                 _align(x["box"], ps.width)))
        k = 0
        for x in res.sides.get(c.pos, []):
            if x["conf"] < SIDE_MIN_CONF:
                continue
            k += 1
            cd.lines.append(Line(f"{cd.id}.s{k}", x["text"], x["box"], round(x["conf"], 3), c.page, round((x["box"][3] - x["box"][1]) / space, 1),
                                 _align(x["box"], ps.width), True))
        out.append(cd)
    non = {p: k for p, k in sorted(res.page_kinds.items()) if k != "music"}
    music = [p for p, k in res.page_kinds.items() if k == "music"]
    return BookInput(book.pdf_id, str(book.pdf), book.n_pages, non, min(music) if music else 0, max(music) if music else 0, out,
                     [c.pos for c in cands], dict(res.page_kinds), hint, len(out))


# --------------------------------------------------------------------------------------------------------------------
# the prompt (frozen text)

PROMPT_TASK = """You read the headings of a printed piano-music PDF (OCR text and layout cues) and say where each WORK and each PART of a work starts, and what is printed in the heading of each. You answer with one JSON object.

## What you get
- The file path (a hint only: it may name one work, a collection, or a whole volume) and the pages that carry no music.
- CANDIDATES, in book order: the staves (lines of music) where a work or a part may start. A start is always one of them. Most candidates are NOT starts (an ordinary new staff, a tempo change, a Trio, a Coda).
  Format of a candidate:  #12 p5.l2 | bar:final gap:1.8 ind:+9 ts key first   then its text lines.
  - `p5.l2` = page 5, staff 2 of that page. `bar` = the last bar line of the staff before: final (end of a piece), double, repeat (omitted when there is none). `gap` = the blank space above relative to the usual one (1.0 normal; above 1.3 large). `ind` = how far the staff is indented against the book's usual margin, in staff spaces. `ts` = a time signature is printed at this staff. `key` = the key signature changed. `first` = first staff of its page. `skip` = pages without music lie between it and the music before.
  - Text lines: `12.1 "SONATA" h=3.0 center`. The id is candidate number + line number. `h` = letter height in staff spaces (normal text 1.0-1.6; titles are bigger). `center|left|right` = where it sits on the page. Lines with `s` (12.s1) are printed at the left of the first staff (a piece number, "Var. II.", a numeral).
  - The text above a candidate is everything OCR read between the staff before and this staff. It also holds junk: tempo words, metronome marks, dynamics, fingering, page numbers, running heads, publisher and credit lines, plate numbers, notes of the staff before read as letters. The OCR also makes errors (a Roman numeral II read as "IL" or "1.", "0p." for "Op.", "fiir" for "für").
- Candidate #1 is the first music staff of the book: it always starts the first work.

## Definitions (apply them exactly)
WORK: a piece that is played on its own and printed with its own heading: a standalone titled piece, a numbered piece of an opus ("Op. 6 No. 1"), a sonata, a concerto, a set of variations, a fantasy. A numbered or titled piece inside a collection or cycle (Mazurkas Op. 6, Kinderszenen, Preludes Op. 28, Moments musicaux, Papillons) is a work of its own; the collection heading is its GROUP.
A work starts at its first music staff. Its heading is all the text printed in the space above that staff that belongs to it: title, subtitle, opus, number, key, dedication ("A son ami ..."), editor line, dates ("September 1815"), composer name; also a piece number printed at the left of the first staff. NOT heading: the tempo word and the metronome mark at the first staff, running heads, page numbers, publisher and plate lines, fingering, credit lines and URLs, an explanatory legend of abbreviations. Poem verses printed above a piece are not heading (the poem title and its author are `other`).
PART (a child of its work): a movement of a sonata, concerto, sonatina, suite or partita; a variation of a set of variations, its theme and its finale; a movement with a title inside a multi-movement work. A section headed only by a tempo word, a Roman numeral, "Var. N", "Thema"/"Tema", "Finale". A printed "Fuge/Fuga" inside a work is a part (kind movement). NOT parts: a Trio, a Coda, an Introduction, a tempo change inside a piece, the sections of a rondo or a fantasy that only carry a tempo word (exception: the last section of a set of variations that comes after the last numbered variation, e.g. the closing fugue, is its finale). A movement of a sonata starts a part, not a new work, even after a final bar line and a new time signature, unless it prints its own work heading (own title and number).
A work is NOT started by: the second, third ... movement of a multi-movement work; a variation; a section with a tempo word only; a repeat of the running head.
SET OF ROMAN-NUMERAL PIECES: a set of pieces that the print numbers ONLY with Roman numerals under one set heading (for example a set of waltzes numbered I-XXXVI under "Sechsunddreissig Walzer / D 365", "Drei Klavierstucke / D 459 A" I-III, "Eleven New Bagatelles Op. 119" I-XI, Consolations I-VI, Liebestraume Notturno I-III) is ONE work, starting at its first piece; each piece is a part of kind `piece` (its heading_lines: its numeral and title). Section words inside such a set ("Walzer", "Landler") are part headings. A piece that has its own Arabic number or its own No./opus/catalogue number (Preludes Op. 28 No. 4, Moments musicaux 1-6, Impromptus Op. 90 No. 1-4, Rachmaninoff Op. 23 No. 1, Papillons 1-12, Ecossaises Op. 72 No. 3) stays a work with a group. A sonata "SONATA XIV." is not a set piece (the numeral is its number; there is no set heading). A piece of a set stays in the set even when it prints its own catalogue number (D 366/6): the number stays in its part heading. A second version printed with its own heading ("II. / Zweite Fassung") is its own work.
GROUP: the heading of the collection a work belongs to, printed at the start of the collection (title, subtitle, opus lines, for example "PRELUDES / Op. 28"; a section title above the first piece such as "A. DIE ERSTEN STUCKE" is the group of every work of that section). Every work of the collection carries the same group lines (also the works with no group text above them); a standalone work between collections has none. A title printed only on the cover or in a contents page is not a group. "Heft 1" is heading, not group.
FIELDS of a work heading (all as line ids, nothing typed by you):
- title_lines: the title lines ("NOCTURNE", "Sonata", a titled piece, "Variationen"). subtitle_lines: lines that qualify the title ("uber ein Thema von ...", "(with fugue)").
- opus_lines: only the opus ("Op. 23"). number_lines: the number that goes with it ("No. 1", "No 5", "3." or the Roman numeral of a numbered sonata; the number printed at the left of the first staff). A catalogue number (D, K., KV, BWV, WoO, Hob., S., B.) goes to opus_lines when the heading has no opus; with both, the opus goes to opus_lines and the catalogue number to other_lines.
- key_lines: a line (or the line holding) the key ("in A minor"). composer_lines: the composer name.
- other_lines: dedication and editor lines, dates, poem title and author, a running volume number printed beside the staff when the heading has its own number.
- If ONE line holds several fields ("Nocturne Op. 9 No. 2", "F. CHOPIN Op. 9"), list that line under each field it holds; the code cuts the text.
- group_lines: the line ids of the group heading (they usually belong to an earlier candidate than the work's own start).
Use only lines that exist. Do not invent, correct or complete any text: you only point to lines. If a field is not printed, give an empty list.

## Answer
Return ONLY this JSON (no markdown fence, no comments):
{"works": [{"start": <candidate number>, "title_lines": ["12.1"], "subtitle_lines": [], "opus_lines": [], "number_lines": [], "key_lines": [], "composer_lines": [], "other_lines": [], "group_lines": [],
  "parts": [{"start": <candidate number>, "kind": "movement|variation|theme|finale|piece", "heading_lines": ["15.1"]}], "sure": 0.9}]}
- Works in book order; `start` strictly increasing; candidate 1 starts the first work. Parts in order, each part start strictly after its work's start and before the next work's start; a part never starts at a candidate that starts a work.
- `kind`: movement (sonata/concerto/suite movement, a section headed by a tempo word or a Roman numeral inside a multi-movement work, a Fuge), variation, theme (Thema/Tema/Theme), finale (a set's closing section), piece (a Roman-numeral piece of a set).
- A part's heading_lines: its heading text including its tempo word ("Var. I / L'istesso tempo").
- `sure`: how sure you are that this is a work start (0 to 1).
- Read the whole list first: context decides ("Andante con moto" with a tempo word only, after a sonata title, is movement II of that sonata, not a new work).
"""


def _fmt_cand(c: Cand) -> str:
    q = c.cues
    bits = []
    if q["bar"] != "none":
        bits.append(f"bar:{q['bar']}")
    if q.get("gap") is not None:
        bits.append(f"gap:{q['gap']:g}")
    if q.get("indent") is not None and abs(q["indent"]) >= 1:
        bits.append(f"ind:{int(q['indent']):+d}")
    if q.get("time"):
        bits.append("ts")
    if q.get("key"):
        bits.append("key")
    if q.get("first"):
        bits.append("first")
    if q.get("skipped"):
        bits.append(f"skip:{q['skipped']}")
    head = f"#{c.id} p{c.page}.l{c.linea} | " + " ".join(bits)
    if not c.lines:
        return head + " | (no text)"
    out = [head]
    for ln in c.lines:
        t = ln.text.replace('"', "'")
        out.append(f'  {ln.id} "{t}" h={ln.h_ss:g} {ln.align}')
    return "\n".join(out)


def _page_ranges(non_music: dict[int, str]) -> str:
    if not non_music:
        return "none"
    runs: list[list] = []
    for p, k in sorted(non_music.items()):
        if runs and runs[-1][2] == k and runs[-1][1] == p - 1:
            runs[-1][1] = p
        else:
            runs.append([p, p, k])
    return ", ".join(f"p{a}{'-p' + str(b) if b != a else ''} {k}" for a, b, k in runs)


def build_prompt(inp: BookInput, cands: list[Cand] | None = None, note: str = "") -> str:
    cands = inp.cands if cands is None else cands
    head = [PROMPT_TASK, "## The book", f"File: {inp.hint}", f"Pages: {inp.n_pages}; music on p{inp.first_music}-p{inp.last_music}.",
            f"Pages that are not music (guessed by code): {_page_ranges(inp.non_music)}.",
            f"Candidates: {len(cands)}{note}", "", "## Candidates"]
    return "\n".join(head) + "\n" + "\n".join(_fmt_cand(c) for c in cands) + "\n\nAnswer with the JSON now.\n"


def est_tokens(s: str) -> int:
    return int(len(s) / 3.3)


# --------------------------------------------------------------------------------------------------------------------
# windows (long books)

@dataclass
class Window:
    k: int
    n: int
    lo: int  # first candidate id decided in this window
    hi: int  # last candidate id decided in this window


def make_windows(inp: BookInput, max_tokens: int = MAX_PROMPT_TOKENS) -> list[Window]:
    """One window when the input fits in ``max_tokens``; else equal-mass windows whose boundaries sit at safe places: a candidate that
    begins a page after a final bar (a work start is very likely there), else after a final bar, else a page start."""
    cost = [est_tokens(_fmt_cand(c)) + 1 for c in inp.cands]
    total = sum(cost)
    budget = max_tokens - HEADER_TOKENS
    if total + HEADER_TOKENS <= max_tokens or len(inp.cands) < 40:
        return [Window(1, 1, 1, len(inp.cands))]
    n = -(-total // (budget - CONTEXT_CANDS * 70))
    # cumulative mass targets
    cum, acc = [], 0
    for c in cost:
        acc += c
        cum.append(acc)
    bounds = [0]  # index of the first candidate of each window
    for j in range(1, n):
        target = total * j / n
        i0 = next(i for i, v in enumerate(cum) if v >= target)
        span = range(max(bounds[-1] + 20, i0 - len(cost) // (n * 8)), min(len(cost) - 5, i0 + len(cost) // (n * 8)))

        def safety(i: int) -> tuple:
            q = inp.cands[i].cues
            return (q["first"] and q["bar"] == "final", q["bar"] == "final", q["first"], -abs(i - i0))

        bounds.append(max(span, key=safety) if len(span) else i0)
    bounds.append(len(cost))
    return [Window(k + 1, n, bounds[k] + 1, bounds[k + 1]) for k in range(n)]


def window_prompt(inp: BookInput, w: Window, prev: dict | None = None) -> str:
    if w.n == 1:
        return build_prompt(inp)
    cands = [c for c in inp.cands if w.lo <= c.id <= w.hi]
    if w.k == 1:
        note = (f"\nThis book is long: you get it in {w.n} sections. This is section 1 of {w.n}: candidates #{w.lo}-#{w.hi}. "
                f"The next section continues after #{w.hi}.")
        return build_prompt(inp, cands, note)
    ctx = [c for c in inp.cands if w.lo - CONTEXT_CANDS <= c.id < w.lo]
    open_ = prev or {}
    note = (f"\nThis book is long: you get it in {w.n} sections. This is section {w.k} of {w.n}: you decide candidates #{w.lo}-#{w.hi}. "
            f"The {len(ctx)} candidates just before (#{ctx[0].id if ctx else w.lo}-#{w.lo - 1}) are shown again as CONTEXT; they were decided in the "
            f"previous section, do not list their starts again. The work open at the end of the previous section starts at candidate "
            f"#{open_.get('start')}" + (f" (title: {open_.get('title')!r})" if open_.get("title") else "") +
            f". If #{w.lo} or the next candidates are parts of that open work, give ONE entry with \"start\": {open_.get('start')} and "
            f"all fields empty, listing only the new parts in `parts`. Any other work in your answer starts at a candidate in #{w.lo}-#{w.hi}. "
            f"The rule \"candidate #1 starts the first work\" does not apply to this section.")
    text = PROMPT_TASK.replace("- Candidate #1 is the first music staff of the book: it always starts the first work.", "")
    text = text.replace("candidate 1 starts the first work.", "")
    head = [text, "## The book", f"File: {inp.hint}", f"Pages: {inp.n_pages}; music on p{inp.first_music}-p{inp.last_music}.",
            f"Pages that are not music (guessed by code): {_page_ranges(inp.non_music)}.", f"Candidates in this section: {len(cands)}{note}",
            "", "## Candidates"]
    body = "\n".join(head)
    if ctx:
        body += "\n\n(CONTEXT, already decided)\n" + "\n".join(_fmt_cand(c) for c in ctx) + "\n\n(DECIDE FROM HERE)"
    return body + "\n" + "\n".join(_fmt_cand(c) for c in cands) + "\n\nAnswer with the JSON now.\n"


# --------------------------------------------------------------------------------------------------------------------
# the answer


class Invalid(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:8]))
        self.errors = errors


def parse_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a:
        raise Invalid(["no JSON object in the answer"])
    try:
        return json.loads(t[a:b + 1])
    except json.JSONDecodeError as e:
        raise Invalid([f"the JSON does not parse: {e}"])


def _ids(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, (str, int, float)):
        v = [v]
    return [str(x).strip() for x in v if str(x).strip()]


def _cid(v) -> int | None:
    try:
        if isinstance(v, bool):
            return None
        f = float(v)
        return int(f) if f == int(f) else None
    except (TypeError, ValueError):
        return None


def validate(ans: dict, inp: BookInput, w: Window | None = None, open_start: int | None = None) -> tuple[dict, list[str]]:
    """Check an answer against the input; returns ``(clean answer, repairs)`` or raises ``Invalid``. Checks: every candidate and line id
    exists, work starts strictly increase, a part lies between its work's start and the next work's start. Repairs (kept in the
    list): the first candidate added as the first work's start, a part at its work's own start dropped, an unknown part kind
    made ``movement``."""
    errs: list[str] = []
    repairs: list[str] = []
    lines = inp.lines()
    cids = set(c.id for c in inp.cands)
    lo, hi = (w.lo, w.hi) if w else (1, len(inp.cands))
    works = ans.get("works")
    if not isinstance(works, list) or not works:
        raise Invalid(['"works" is missing or empty'])
    out_works = []
    last = (open_start - 1) if open_start else 0
    first = True
    for i, wk in enumerate(works):
        if not isinstance(wk, dict):
            errs.append(f"work {i} is not an object")
            continue
        s = _cid(wk.get("start"))
        cont = bool(w and w.k > 1 and first and s is not None and s == open_start)
        if s is None or s not in cids:
            errs.append(f"work {i}: start {wk.get('start')!r} is not a candidate")
            continue
        if not cont and not lo <= s <= hi:
            errs.append(f"work {i}: start {s} is outside the section {lo}-{hi}")
            continue
        if not cont and s <= last:
            errs.append(f"work {i}: start {s} does not increase (previous {last})")
            continue
        first = False
        o = {"start": s, "cont": cont, "sure": wk.get("sure")}
        for f in ("title", "subtitle", "opus", "number", "key", "composer", "other", "group"):
            ids = _ids(wk.get(f + "_lines"))
            bad = [x for x in ids if x not in lines]
            if bad:
                errs.append(f"work {i} ({s}): {f}_lines has unknown ids {bad[:4]}")
            o[f] = [x for x in ids if x in lines]
        o["parts"] = []
        out_works.append(o)
        if not cont:
            last = s
    if errs:
        raise Invalid(errs)
    starts = [o["start"] for o in out_works if not o["cont"]]
    if not starts and not any(o["cont"] for o in out_works):
        raise Invalid(["no work in the section"])
    if (w is None or w.k == 1) and starts and starts[0] != 1:
        out_works.insert(0, {"start": 1, "cont": False, "sure": 0.0, **{f: [] for f in FIELDS + ("group",)}, "parts": []})
        repairs.append("work 1 added at candidate 1")
    # parts
    raw_by_start: dict = {}
    for wk in works:
        if isinstance(wk, dict):
            raw_by_start.setdefault(_cid(wk.get("start")), wk)
    for j, o in enumerate(out_works):
        wk = raw_by_start.get(o["start"]) or {}
        nxt = next((x["start"] for x in out_works[j + 1:] if not x["cont"]), hi + 1)
        plast = o["start"] if not o["cont"] else lo - 1
        parts = wk.get("parts") or []
        if not isinstance(parts, list):
            errs.append(f"work {o['start']}: parts is not a list")
            continue
        for k, p in enumerate(parts):
            if not isinstance(p, dict):
                errs.append(f"work {o['start']}: part {k} is not an object")
                continue
            ps = _cid(p.get("start"))
            if ps is None or ps not in cids:
                errs.append(f"work {o['start']}: part start {p.get('start')!r} is not a candidate")
                continue
            if ps == o["start"] and not o["cont"]:
                repairs.append(f"part at its work's own start {ps} dropped")
                continue
            if not (plast < ps < nxt):
                errs.append(f"work {o['start']}: part start {ps} is not between {plast} and {nxt}")
                continue
            if o["cont"] and ps < lo:
                errs.append(f"continuation: part start {ps} is before the section")
                continue
            kind = str(p.get("kind") or "").strip().lower()
            if kind not in PART_KINDS:
                repairs.append(f"part kind {kind!r} -> movement")
                kind = "movement"
            ids = _ids(p.get("heading_lines"))
            bad = [x for x in ids if x not in lines]
            if bad:
                errs.append(f"part {ps}: heading_lines has unknown ids {bad[:4]}")
                continue
            o["parts"].append({"start": ps, "kind": kind, "heading": ids})
            plast = ps
    if errs:
        raise Invalid(errs)
    return {"works": out_works}, repairs


def merge_windows(parts_: list[dict]) -> dict:
    """Join the clean answers of the windows: a ``cont`` entry adds its parts to the last work of the answers before."""
    works: list[dict] = []
    for a in parts_:
        for o in a["works"]:
            if o["cont"]:
                if works:
                    works[-1]["parts"] += o["parts"]
                continue
            works.append(o)
    return {"works": works}


def retry_prompt(base: str, errors: Sequence[str]) -> str:
    """The prompt of the one retry: the same text and the problems the checker found."""
    return (base + "\n\n## Your previous answer was INVALID\nProblems found by the checker:\n- " + "\n- ".join(list(errors)[:12]) +
            "\nAnswer again with the complete corrected JSON object only.\n")
