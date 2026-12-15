"""What the print says at a línea, read as data (implementation 09, phase 3, task 3.7): the label at the left of the first staff and
the parts of the heading above it, parsed once and handed to the whole-book decoder (``decoder.py``).

* ``parse_side(lines)``: the box at the left of the first staff ("Var. XVIII.", "TEMA.", "II.", "5.", "FINALE", "A due.") -> a ``Side``
  with its kind, its value and the position of its box. It tells "Var. XVIII." (a variation) from a bare number (a piece number, a
  page or volume number): only a ``Var.`` word makes a variation, a bare number is a ``num`` the numbering levels judge.
* ``parse_info(text, lines, ...)``: the strip above the línea as an ``Info``: the words (``context.Head``) and what the numbered
  catalogue headings print ("2. Andante in C / D 29 / 9. September 1812": a leading item number, a title with a key, a catalogue
  number with a letter, a date), the typography of its main line (size, place, case).

Pure functions of strings and boxes: no book, no weights.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from aitu_backend.skeleton.context import BIG_TEMPO_SS, Head, head_of
from aitu_backend.skeleton.words import _TEMPO, _TRIO, norm_text, roman_value, tokens

__all__ = ["Side", "Info", "parse_side", "parse_info", "roman_value", "typo_sim", "cat_of", "fuzzy_word", "line_sig", "SIDE_PRIORITY"]

# --------------------------------------------------------------------------------------------------------------------
# (roman_value: see words.py)

# ----------------------------------------------------------------------------------------------------------------
# the label at the left of the first staff

_S_VAR = re.compile(r"^[\(\[]?\s*(?:var|far|vor|var\.)[a-zA-Z]{0,6}\.?\s*([IVXLCltT1|!]{1,7}|\d{1,2})\b", re.I)
_S_VAR_LOOSE = re.compile(r"^[\(\[]?\s*(?:var|variation|variazione|variatio)[a-z]{0,5}\.?\s*([IVXLCltT1|!]{1,7}|\d{1,2})\b", re.I)
_S_THEMA = re.compile(r"^[\(\[]?\s*(?:th[eè]ma|th[eè]me|tema|theme|arietta|aria)\b", re.I)
_S_FINALE = re.compile(r"^[\(\[]?\s*(?:finale|alla\s+fuga|fuga|fuge|fughetta|coda)\b", re.I)
_S_ROMAN = re.compile(r"^[\(\[]?([IVXLlT1|!]{1,6})[\)\]]?[.\-:,]?$")
_S_NUM = re.compile(r"^[\(\[]?(\d{1,3})[\)\]]?[.\-:,]?$")
_S_NO = re.compile(r"\b(?:no|nr|n[ºo°]|№|num)\.?\s*(\d{1,3})\b", re.I)

SIDE_PRIORITY = {"var": 6, "thema": 6, "finale": 5, "roman": 4, "num": 3, "tempo": 2, "text": 1, "": 0}


@dataclass(frozen=True)
class Side:
    """The label at the left of the first staff of a línea (or the strongest of several)."""

    kind: str = ""  # var, thema, finale, roman, num, tempo, text, ""
    value: int | None = None  # Var. N -> N, TEMA -> 0, II. -> 2, 5. -> 5
    text: str = ""
    conf: float = 0.0
    dot: bool = False  # the number or numeral ends with a dot or a bracket (a piece number; a bare number is a page or volume number)
    x0: float = 0.0  # box (points)
    y0: float = 0.0
    n: int = 0  # lines read there

    @property
    def empty(self) -> bool:
        return not self.kind


def _clean_side(t: str) -> str:
    t = unicodedata.normalize("NFKC", t or "").strip()
    return t.strip("\\/'`´‘’\"“” _—–=~*").strip()


def parse_side(lines: list[dict]) -> Side:
    """The strongest label among the OCR lines of the boxes at the left of a staff (dicts text/box/conf). A ``Var.`` word makes a
    variation whatever the confidence of the OCR (the word is specific); a bare number or numeral is kept as such."""
    best = Side(n=len(lines or []))
    for ln in lines or []:
        t = _clean_side(ln.get("text", ""))
        if not t:
            continue
        conf = float(ln.get("conf", 0.0))
        box = ln.get("box") or [0.0, 0.0, 0.0, 0.0]
        kind, val, dot = "", None, False
        m = _S_VAR.match(t) or _S_VAR_LOOSE.match(t)
        if m:
            g = m.group(1)
            v = int(g) if g.isdigit() else roman_value(g)
            if v is not None:
                kind, val, dot = "var", v, True
        if not kind and _S_THEMA.match(t):
            kind, val = "thema", 0
        if not kind and _S_FINALE.match(t):
            kind, val = "finale", None
        if not kind:
            m = _S_ROMAN.match(t)
            if m and roman_value(m.group(1)) is not None and (len(m.group(1)) >= 2 or m.group(1) in ("I", "V", "X")):
                kind, val, dot = "roman", roman_value(m.group(1)), t[-1] in ".)]"
        if not kind:
            m = _S_NUM.match(t)
            if m:
                kind, val, dot = "num", int(m.group(1)), t[-1] in ".)]"
        if not kind:
            m = _S_NO.search(t)
            if m:
                kind, val, dot = "num", int(m.group(1)), True
        if not kind:
            tk = tokens(t)
            if tk and all(w in _TEMPO for w in tk) and sum(c.isalpha() for c in t) >= 3:
                kind = "tempo"
            elif sum(c.isalpha() for c in t) >= 4 and conf >= 0.5:
                kind = "text"
        if not kind:
            continue
        cand = Side(kind, val, t, conf, dot, float(box[0]), float(box[1]), len(lines))
        if SIDE_PRIORITY[kind] > SIDE_PRIORITY[best.kind] or (SIDE_PRIORITY[kind] == SIDE_PRIORITY[best.kind] and conf > best.conf):
            best = cand
    return best


# --------------------------------------------------------------------------------------------------------------------
# the heading above a línea

_MONTH = (r"jan(?:uar|uary|vier)?|feb(?:ruar|ruary)?|f[ée]vrier|m[äa]rz|march|mars|apr(?:il)?|mai|may|juni?|june|juin|juli?|july|juillet|"
          r"aug(?:ust)?|ao[uû]t|sep(?:t|tember)?|okt(?:ober)?|oct(?:ober)?|oktober|nov(?:ember)?|dez(?:ember)?|dec(?:ember)?|d[ée]cembre|"
          r"fr[uü]hjahr|sommer|herbst|winter|anfang|ende|mitte|vor|nach|zwischen|um")
_LEAD = re.compile(r"^[\(\[]?(\d{1,3})\s*[.\)]\s*(?=\S)(.*)$")
_DATE_LINE = re.compile(rf"(?:\b(?:{_MONTH})\b.*\b1[5-9]\d\d\b|\b1[5-9]\d\d\b\s*(?:[-–—/]|oder|und|bis)\s*(?:1[5-9])?\d{{2,4}}\b|\b1[5-9]\d\d\b\s*\(\??\)|\(\?\)|^\(?\s*1[5-9]\d\d\s*\)?$)", re.I)
_DATE_START = re.compile(rf"^(?:{_MONTH})\b", re.I)
_IN_KEY = re.compile(r"\b[^\W\d_]{3,}\s+in\s?(?:[A-Ha-h](?:[-\s]?(?:is|es|s|sharp|flat|dur|moll|major|minor))?|[A-H][b#])\b(?!\w)", re.U)
_COUNT_WORD = re.compile(r"^(?:\d+\.\s*)?(?:zwei|drei|vier|f[uü]nf|sechs|sieben|acht|neun|zehn|elf|zw[oö]lf|drei[sß]ig|dreizehn|vierzehn|f[uü]nfzehn|"
                         r"two|three|four|five|six|seven|eight|nine|ten|twelve|deux|trois|quatre|cinq|sept|huit|neuf|dix|douze|"
                         r"due|tre|quattro|cinque|sei|sette|otto|nove|dieci|dodici|\d{1,2})\s+[^\W\d_]{4,}", re.I | re.U)
_CAT_RX = re.compile(
    r"(?:k[oö]chel[\w.\-]*\s*(?:verz\.?)?\s*(?:anh\.?\s*)?(\d+\w?)|\bk\.?\s*v?\.?\s*(\d{2,3}\w?)\b|\bbwv\.?\s*(\d+\w?)|\bwoo\.?\s*(\d+)|"
    r"\bhob\.?\s*([\w:]+)|\bd\.?\s*(\d{1,3})\s?([A-Za-z]\b)?|\bd\s+(deest)|\banh\.?\s*(\d+)|\bop\.?\s*post\.?\s*(\d+))", re.I)
_OPUS_RX = re.compile(r"\b(?:op(?:us)?\.?|oeuv\w*|werk)\s*(?:post\.?\s*)?(\d{1,3})\b", re.I)
_MULTI_FUZZY = ("variationen", "variations", "variazioni", "veranderungen", "sonate", "sonata", "concerto", "konzert", "suite",
                "partita", "sinfonie", "symphonie", "quartett", "quintett", "fantasie")
_VARIATION_WORD = re.compile(r"\b(?:ver[aä]nderungen|variationen|variations|variazioni|variaciones|variaties)\b", re.I)


_TRIO_WORDS = {"trio", "minore", "maggiore", "coda", "alternativo", "alternativos", "alternativ"}


def _trio_line(x: str) -> bool:
    """A line that names a section of a piece: "Trio", "Trio. Più tardo", "Minore", "Coda" (the first word, the others tempo words)."""
    tk = tokens(x)
    return bool(tk) and tk[0] in _TRIO_WORDS and all(w in _TEMPO or w in _TRIO_WORDS or w in ("piu", "tardo", "tempo", "primo", "i", "ii") for w in tk[1:])


def cat_of(text: str) -> str | None:
    """The catalogue number of a heading ("D 24 B" -> "24b", "D 346" -> "346", "Köchel-Verz. 315g" -> "315g"), keeping the letter."""
    t = unicodedata.normalize("NFKC", text or "")
    m = _CAT_RX.search(t)
    if not m:
        return None
    g = [x for x in m.groups() if x]
    return "".join(g).lower().replace(" ", "") if g else None


def fuzzy_word(text: str, vocab=_MULTI_FUZZY) -> bool:
    """A word of the text within an edit of a form word, tolerating the first letters dropped by a letter-spaced title ("ariationen"
    for "Variationen")."""
    for w in tokens(text):
        if len(w) < 6:
            continue
        for v in vocab:
            if w == v or (len(w) >= len(v) - 3 and v.endswith(w)):
                return True
            if abs(len(w) - len(v)) <= 1 and difflib.SequenceMatcher(None, w, v).ratio() >= 0.86:
                return True
    return False


@dataclass(frozen=True)
class Line:
    text: str
    h_ss: float
    align: str  # left, center, right
    caps: bool


@dataclass
class Info:
    """The strip above a línea read for the decoder: the ``Head`` words plus what numbered catalogue headings print."""

    head: Head = field(default_factory=Head)  # the words of the heading: the lines left after the junk around it (tempo word, notes read as letters)
    raw: Head = field(default_factory=Head)  # the words of everything the OCR read in the strip (the tempo word, a lone numeral)
    lead: int | None = None  # the item number before the title: "2. Andante in C" -> 2
    item: int | None = None  # the piece number: the leading one, else "No. 3", "3."
    in_key: bool = False  # "Fuge in G", "Menuett in cis"
    date: bool = False  # a date line
    counted: bool = False  # "Vier Fugenentwürfe", "Drei Klavierstücke": a count and a plural
    variation_word: bool = False  # "Veränderungen", "Variationen"
    cat2: str | None = None  # the catalogue number with its letter
    opus: str | None = None
    trio: bool = False  # Trio / Coda / Minore: a section of a piece (read in everything the strip says, tempo words included)
    fmt: tuple = (False, False, False, False, False)  # the form of the heading: (item number before the title, catalogue number, date, "in <key>", opus)
    hard: bool = False  # the heading carries what only the start of a work prints: an opus, a catalogue number, a dedication, a form or collection word, a count, capitals
    n_lines: int = 0
    title_h: float = 0.0  # height of the main line in staff spaces
    sig: tuple | None = None  # typography of the main line: (size class, align, caps)
    title: str = ""

    @property
    def empty(self) -> bool:
        """No heading text (nothing is left of the strip once its junk is out)."""
        return self.head.empty

    @property
    def raw_empty(self) -> bool:
        return self.raw.empty


def line_sig(h_ss: float, align: str, caps: bool) -> tuple:
    return (min(int(h_ss * 2.0), 8), align, bool(caps))


def typo_sim(a: tuple | None, b: tuple | None) -> float:
    """How alike two typographies are (size class within one step, same place, same case), 0-1; 0 when one is unknown."""
    if a is None or b is None:
        return 0.0
    return 0.45 * (abs(a[0] - b[0]) <= 1) + 0.3 * (a[1] == b[1]) + 0.25 * (a[2] == b[2])


def _main_line(lines: list[dict], space: float | None, width: float | None) -> Line | None:
    """The main line of a heading: the tallest line with words in it that is not a tempo word, a number or a date."""
    best = None
    for ln in lines or []:
        t = norm_text(ln.get("text", ""))
        b = ln.get("box")
        if not t or not b or not space or not width:
            continue
        letters = sum(c.isalpha() for c in t)
        if letters < 4 or (tokens(t) and all(w in _TEMPO for w in tokens(t))) or _DATE_LINE.search(t):
            continue
        h = (b[3] - b[1]) / space
        cx = (b[0] + b[2]) / 2.0
        align = "center" if abs(cx - width / 2.0) <= 0.12 * width else ("left" if b[0] < 0.3 * width else "right")
        caps = sum(c.isupper() for c in t if c.isalpha()) >= 0.9 * letters
        if best is None or h > best.h_ss:
            best = Line(t, h, align, caps)
    return best


def parse_info(text: str, lines: list[dict] | None = None, space: float | None = None, width: float | None = None) -> Info:
    """Read the strip text (lines joined with " / ") and its OCR lines (dicts text/box/conf) of a línea. The heading is what is left
    of the lines once the junk around the first staff is out (``assemble.clean_lines``: tempo words, dynamics, notes read as letters,
    page numbers); ``raw`` keeps the words of everything read (the tempo word alone is what a movement prints)."""
    from aitu_backend.skeleton.assemble import clean_lines

    raw_s = norm_text(text)
    if not raw_s:
        return Info()
    raw = head_of(raw_s, lines, space, width)
    trio = any(_trio_line(x) for x in raw_s.split(" / "))
    if lines:
        clean = clean_lines(lines, space, width)
        s = " / ".join(norm_text(x["text"]) for x in clean if norm_text(x["text"]))
        cl = clean
    else:
        s, cl = raw_s, None
    if not s:
        return Info(Head(), raw, trio=trio)
    head = head_of(s, cl, space, width)
    ls = [x.strip() for x in s.split(" / ") if x.strip()]
    lead = None
    for x in ls:
        m = _LEAD.match(x)
        if m and not _DATE_START.match(m.group(2).strip()) and sum(c.isalpha() for c in m.group(2)) >= 3 and int(m.group(1)) < 200:
            lead = int(m.group(1))
            break
    item = lead if lead is not None else head.num
    date = any(_DATE_LINE.search(x) or (_DATE_START.match(x) and re.search(r"\b1[5-9]\d\d\b", x)) for x in ls)
    in_key = any(_IN_KEY.search(x) for x in ls)
    counted = any(_COUNT_WORD.match(x) for x in ls)
    var_word = bool(_VARIATION_WORD.search(s)) or fuzzy_word(s, ("variationen", "veranderungen", "variations", "variazioni"))
    mo = _OPUS_RX.search(s)
    ml = _main_line(cl or [], space, width)
    # a heading that names a form with movements, read through an OCR slip ("ariationen"): the form words of the context, fuzzily
    if not head.multi and (var_word or fuzzy_word(s)):
        head = _with(head, multi=True)
    cat2 = cat_of(s)
    hard = bool(head.multi or head.coll or head.section or head.opus or head.cat or head.ded or head.caps or counted or cat2)
    return Info(head, raw, lead, item, in_key, date, counted, var_word, cat2, mo.group(1) if mo else head.opus, trio,
                (lead is not None, bool(cat2), date, in_key, bool(mo or head.opus)), hard,
                len(ls), ml.h_ss if ml else 0.0, line_sig(ml.h_ss, ml.align, ml.caps) if ml else None, ml.text if ml else "")


def _with(h: Head, **kw) -> Head:
    from dataclasses import replace

    return replace(h, **kw)
