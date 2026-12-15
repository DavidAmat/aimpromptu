"""From the starts to the skeleton file: spans, printed fields with evidence, groups, parts, derived fields, review flags
(implementation 09, phase 3, task 3.5).

``split.split_book`` says where each work and part starts and keeps the OCR lines of the strip above each start. Here the lines of
a work start (plus the numeral printed at the left of its first staff, read once more) go through ``fields.analyze_heading``; the
groups come from the whole book (``group_of``); ``derived_fields`` adds what only the folder and the file name say, and whether
a printed opus or number disagrees with the file name (``review``).
"""

from __future__ import annotations

import re
from typing import Sequence

from aitu_backend.skeleton.context import BIG_TEMPO_SS, CENTER_TOL, head_of
from aitu_backend.skeleton.fields import _CREDIT, analyze_heading, derived_fields, group_of
from aitu_backend.skeleton.heading import scan_heading
from aitu_backend.skeleton.model import Evidence, FileHint, Part, Pos, Printed, Work
from aitu_backend.skeleton.signals import BookSignals
from aitu_backend.skeleton.split import Cand, SplitResult, side_refs
from aitu_backend.skeleton.words import _ROMAN, _TEMPO, tokens

__all__ = ["build_works", "side_lines", "REVIEW_BELOW", "part_kind", "clean_lines"]

REVIEW_BELOW = 0.75  # a work whose start is less sure than this is marked for review
SIDE_MIN_CONF = 0.4  # the numeral at the side of a staff is one or two characters: a lower bar than the strips'


def part_kind(text: str) -> str:
    low = (text or "").lower().lstrip("([ ")
    if low.startswith(("var", "variat")):
        return "variation"
    if low.startswith(("thema", "thème", "theme", "tema")):
        return "theme"
    if low.startswith(("finale", "fuge", "fuga", "fugue")):
        return "finale" if low.startswith("finale") else "movement"
    return "movement"


def _cand(book: BookSignals, pos: tuple[int, int]) -> Cand | None:
    ps = book.page(pos[0])
    if ps is None or not 1 <= pos[1] <= len(ps.lineas):
        return None
    return Cand(pos[0], pos[1], ps, ps.lineas[pos[1] - 1], pos[1] - 1)


def side_lines(book: BookSignals, positions: Sequence[tuple[int, int]], reader) -> dict[tuple[int, int], list[dict]]:
    """The text printed at the left of the first staff of each position (a piece number), one OCR read of the small boxes; {} when
    the reader cannot give boxes."""
    if reader is None or not hasattr(reader, "read_boxes"):
        return {}
    refs, owner = [], []
    for pos in positions:
        c = _cand(book, pos)
        if c is not None:
            for r in side_refs(c):
                refs.append(r)
                owner.append(pos)
    out: dict[tuple[int, int], list[dict]] = {}
    for pos, res in zip(owner, reader.read_boxes(refs) if refs else []):
        for x in res.lines:
            if x.text.strip() and x.conf >= SIDE_MIN_CONF:
                out.setdefault(pos, []).append({"text": x.text.strip(), "box": [round(float(v), 1) for v in x.box], "conf": float(x.conf),
                                                "page": pos[0]})
    return out


# --------------------------------------------------------------------------------------------------------------------
# the lines above a work start are mixed with what is printed around the first staff: the tempo word and its metronome mark,
# dynamics, fingering, pedal marks, the notes of the staff before read as letters. Heading lines are kept; those are not.

TEXT_MIN_CONF = 0.75  # a line of plain text is junk below this (titles read at 0.8-0.97; staff noise lower)
_EXPR = set("""legato espressivo dolce pesante sempre marcato staccato cresc crescendo dim diminuendo rit ritard ritardando accel
accelerando ped senza con sord sordino tre corde una pp ff mf mp sfz fp subito poco a tempo primo quasi simile segue volti
attacca dal segno fine piu meno morendo smorzando perdendosi un una il la di da del al alla ed ma non tanto molto abbandonandosi
affrettando calando lontano vivo energico grazioso giocoso scherzoso lamentoso religioso semplice dolcissimo cantando
tenuto portato misterioso leggierissimo leggiero""".split())
_GERMAN_TEMPO = set("""nicht sehr schnell langsam lebhaft munter frisch mässig massig maessig ausdruck zu spielen etwas ziemlich bewegt rasch innig
kräftig kraftig zart leise gebunden getragen ruhig feurig einfach heiter lustig mit und ein eine im in der die das den dem
schneller langsamer lebhafter ruhiger leicht schwer fröhlich froh sanft stark kräftiger markiert gehalten gesangvoll
singend zierlich munterer doch zu viel zeit tempo hurtig kräftigem ton klagenden lebendig ganz gleich egal immer wieder
krattig mäßig bisschen wenig noch schleppend""".split())
_PARTWORD_LINE = re.compile(r"^[\(\[]?(thema|tema|th[eè]me|theme|aria|introduzione|introduction)[\)\]]?[.:\"'”’“]*$", re.I)
_METRO = re.compile(r"[=\u2669\u266a\u266b]\s*\d{2,3}|\b[jJd]\s*[.=\-]\s*\d{2,3}|\bM\.?\s?M\.?\s*[=\-]", re.I)
_LONE_NUM = re.compile(r"^[\(\[]?(?:\d{1,3}|[IVXLC]{1,5})[\)\]]?[.:,;]?$")


def _wordlike(tok: str) -> bool:
    """A letters-only token that reads as a word: a vowel, a plain case pattern (aaa, AAA, Aaa), no run of 5 consonants."""
    if len(tok) < 3 or not (tok.islower() or tok.isupper() or (tok[0].isupper() and tok[1:].islower())):
        return False
    low = tok.lower()
    return bool(re.search(r"[aeiouyáéíóúàèìòùäöüâêîôûæœ]", low)) and not re.search(r"[bcdfghjklmnpqrstvwxz]{5}", low)


_LEAD_TITLE = re.compile(r"^\(?\d{1,3}\s*[.)]\s*(?=[^\W\d_]{3})(?!(?:jan|feb|m[äa]rz|apr|mai|jun|jul|aug|sep|okt|oct|nov|dez|dec)[a-z]*\.?\s*\d{0,2},?\s*(?:1[5-9]|20)\d\d)")


def _is_junk(text: str, conf: float, big_centered: bool, side: bool = False) -> bool:
    """``side``: a box at the left of the staff (a lone number there is the number of the piece)."""
    t = text.strip()
    if not t or _CREDIT.search(t):  # a credit line, a URL, a licence: no part of a heading
        return True
    if _LEAD_TITLE.match(t) and re.search(r"[^\W\d_]{3}", t[3:]):  # "11. Menuett in A": an item number and its title, never a tempo direction
        return conf < 0.5
    if _LONE_NUM.match(t):
        if conf < 0.4:
            return True
        # above the staff a bare number is a page number or a fingering; "3." and Roman numerals are piece numbers
        return not (side or t[-1] in ".)" or re.match(r"^[\(\[]?[IVXLC]{2,5}", t))
    scan, _ = scan_heading(t, slash=False)
    if scan["opus"] or scan["catalogue"] or scan["key"] or re.search(r"\b(?:no|nr|n[ºo°])\.?\s*\d", t, re.I):
        return conf < 0.5
    if _METRO.search(t) or _PARTWORD_LINE.match(t):
        return True
    tk = tokens(t)
    if tk and len(tk) >= 2 and all(w in _TEMPO or w in _EXPR or w in _GERMAN_TEMPO for w in tk):
        return True  # a tempo direction in words ("Nicht schnell.", "Frisch und munter.")
    if tk and all(w in _TEMPO or w in _EXPR for w in tk):
        return not big_centered  # the tempo word at the staff is no heading, unless it is printed as a title (LARGO, CANTABILE)
    if conf < TEXT_MIN_CONF:
        return True
    words = re.findall(r"[^\W\d_]+", t)
    good = [w for w in words if _wordlike(w)]
    return not any(len(w) >= 4 for w in good) or len(good) * 2 < len([w for w in words if len(w) >= 2])


_KOCHEL = re.compile(r"\bK[oóòôö]\s?chel\s*-?\s*Verz\.?\s*", re.I)


def _fix_lone(text: str) -> str:
    """A piece number read with a comma for its dot ("2,"), a Roman numeral read with an L for its I ("IL"), a Köchel catalogue
    line with its umlaut read as an accent ("Kóchel -Verz.3 15c")."""
    t = text.strip()
    if _KOCHEL.search(t):
        return _KOCHEL.sub("Köchel-Verz. ", t).replace("Verz. 3 ", "Verz. ³").strip()
    if re.match(r"^\d{1,3}[,;:]$", t):
        return t[:-1] + "."
    if re.match(r"^[IVX]*L\.?$", t) and len(t) > 1:
        return t.replace("L", "I")
    return text


def clean_lines(lines: Sequence[dict], space: float | None = None, width: float | None = None) -> list[dict]:
    """The lines of a heading without the junk around it (see above). ``space`` and ``width`` of the page tell a tempo word printed
    as a title (centred, tall) from the one at the first staff."""
    out = []
    for ln in lines:
        big = False
        if space and width and ln.get("box"):
            b = ln["box"]
            big = (b[3] - b[1]) >= BIG_TEMPO_SS * space and abs((b[0] + b[2]) / 2.0 - width / 2.0) <= CENTER_TOL * width
        fixed = _fix_lone(ln["text"])
        if not _is_junk(fixed, float(ln.get("conf", 1.0)), big):
            out.append({**ln, "text": fixed})
    return out


def heading_lines(res: SplitResult, book: BookSignals, reader) -> dict[tuple[int, int], list[dict]]:
    """For every work start: the strip lines above it (top to bottom) and then the lines at the side of its staff."""
    ws = res.works()
    if res.sides:  # the split read the boxes at the left of every shortlisted staff already
        side = {w.pos: [x for x in res.sides[w.pos] if x["conf"] >= SIDE_MIN_CONF] for w in ws if w.pos in res.sides}
    else:
        side = side_lines(book, [w.pos for w in ws], reader)
    out = {}
    for w in ws:
        ps = book.page(w.page)
        space, width = (ps.space, ps.width) if ps is not None else (None, None)
        out[w.pos] = clean_lines(list(w.lines), space, width) + [{**x, "text": _fix_lone(x["text"])} for x in side.get(w.pos, []) if not _is_junk(_fix_lone(x["text"]), x["conf"], False, True)]
    return out


def _digits(op: str | None) -> str | None:
    m = re.search(r"\d+", op or "")
    return m.group() if m else None


def soft_groups(an: list, ws: Sequence, base: list[dict]) -> list[dict]:
    """``fields.group_of`` follows a collection only through a chain of printed numbers; one number the OCR misses breaks it. The
    splitter knows more: its context says when a collection is open (``Start.form`` is ``coll``: the heading before it was a
    collection, no new opus since). So a work with no group of its own, that starts while a collection is open and prints no
    collection heading of its own, joins the group before it; and a work whose heading is a collective one (plural genre, a count,
    a section title) that opens a collection is its head."""
    out = [dict(g) for g in base]
    n = len(an)
    for i in range(n):
        if out[i]["group"]:
            continue
        a, h = an[i], head_of(ws[i].text)
        own = h.coll or h.section or a.group_style == "section"
        new_op = bool(out[i - 1].get("opus")) and bool(_digits(a.opus)) and _digits(a.opus) != out[i - 1]["opus"] if i else False
        if i and out[i - 1]["group"] and ws[i].form == "coll" and not own and not new_op:
            out[i] = {"group": out[i - 1]["group"], "evidence": out[i - 1]["evidence"], "head": False, "opus": out[i - 1].get("opus")}
        elif a.group_lines and (h.coll or h.section) and i + 1 < n and ws[i + 1].form == "coll":
            lns = a.group_lines
            boxes = [ln.box for ln in lns if ln.box]
            ev = [{"field": "group", "page": ln.page, "box": ln.box, "text": ln.text, "source": "ocr", "conf": ln.conf} for ln in lns if ln.box]
            out[i] = {"group": " / ".join(ln.text for ln in lns), "evidence": ev, "head": True, "opus": _digits(a.opus)} if boxes else out[i]
    return out


def build_works(res: SplitResult, book: BookSignals | None = None, reader=None, hint: FileHint | None = None, folder: str = "",
                derived: dict | None = None) -> list[Work]:
    """The ``Work`` list of a split result: spans, parts, and (when ``book`` is given) the printed fields and the rest."""
    order = sorted(res.scores)  # the música líneas in order (the split scored every one)
    ws = res.works()
    works: list[Work] = []
    for i, w in enumerate(ws):
        b = (order.index(ws[i + 1].pos) - 1) if i + 1 < len(ws) else len(order) - 1
        works.append(Work(i + 1, Pos(*w.pos), Pos(*order[b]), Printed(), None, [], list(w.signals), round(w.p, 3),
                          w.p < REVIEW_BELOW, [], dict(derived or {})))
    cur = 0
    sets: set[int] = set()  # the works that are a set of Roman-numeral pieces (rule 16): their parts are pieces
    for s in res.starts:
        if s.type == "work":
            cur = next(k for k, x in enumerate(works) if x.start == Pos(*s.pos))
            if s.is_set:
                sets.add(cur)
        elif works:
            w = works[cur]
            heading = s.text or None
            ev = [Evidence("heading", s.page, ln["box"], ln["text"], "ocr", round(ln["conf"], 4)) for ln in s.lines]
            w.parts.append(Part(len(w.parts) + 1, Pos(*s.pos), "piece" if cur in sets else part_kind(s.text), heading, ev))
    if works and book is not None:
        lines = heading_lines(res, book, reader)
        an = [analyze_heading(lines[w.pos]) for w in ws]
        groups = soft_groups(an, ws, group_of(an))
        for k, (a, st) in enumerate(zip(an, ws)):
            if st.is_set and a.group_lines and not groups[k]["group"]:  # a set is its own collection: the group is its heading block
                lns = [ln for ln in a.group_lines if ln.box]
                if lns:
                    groups[k] = {"group": " / ".join(ln.text for ln in a.group_lines), "head": True, "opus": _digits(a.opus),
                                 "evidence": [{"field": "group", "page": ln.page, "box": ln.box, "text": ln.text, "source": "ocr", "conf": ln.conf}
                                              for ln in lns]}
        for w, a, g, st in zip(works, an, groups, ws):
            w.printed = Printed(**a.printed)
            w.group = g["group"]
            w.evidence = [Evidence(e["field"], e.get("page", w.start.page), e["box"], e["text"], e["source"], e["conf"])
                          for e in a.evidence + g["evidence"] if e["box"]]
            d, review = derived_fields(w, hint, folder)
            w.derived = {**w.derived, **d}
            w.review = w.review or review
            if review:
                w.signals = w.signals + ["disagrees_with_file_name"]
    if hint is not None and hint.one_work and len(works) > 1:
        for w in works:
            w.review = True
    return works
