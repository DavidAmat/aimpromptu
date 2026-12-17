"""The words above a línea, read for the decoder (implementation 09, phase 3, tasks 3.4 and 3.7): ``head_of(text, lines)`` reads a heading
into a ``Head``: a form with movements (Sonate, Concerto, Variationen, "... mit Trios"), a collection (a plural genre, a counted title, an
album, a section title), an opus, a catalogue number, a dedication, capitals, a tempo word alone, a Roman numeral, "No. 3", "Var. IV",
"Thema". Plain rules over words, with no book in it. What the headings before a línea say about it (the open form, the numbering) is the
state of ``decoder.py``; the splitter of 3.4 part 2 (a ``State`` through the book, a fixed guard) is kept in ``lab/skeleton/oldsplit.py``
as the baseline of 3.7.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from aitu_backend.skeleton.heading import roman_to_int
from aitu_backend.skeleton.words import _DEDIC, _GENRE, _PART, _ROMAN, _TEMPO, norm_text, roman_value, tokens

__all__ = ["Head", "head_of", "form_words", "BIG_TEMPO_SS", "CENTER_TOL"]

BIG_TEMPO_SS = 3.2  # a tempo word printed as a title (LARGO, CANTABILE): its OCR line is at least this many staff spaces high
CENTER_TOL = 0.2  # ... and its centre is within this share of the page width of the page centre

_MULTI = re.compile(
    r"(?<!einer )(?<!eines )(?<!of a )(?<!d'une )\b(sonat(?:e|a|en|as|ine|ina|ines|inen|inas)|concert(?:o|i|os|ino)|konzert\w*|concierto|"
    r"variation(?:en|s|es)?|ver[aä]nderungen|variazion[ie]|variacion(?:es)?|variatie[s]?|suite|suiten|partita|partiten|symphon\w*|sinfoni[ae]|"
    r"quartett?|quintett?)\b"
    r"|\bmit\s+(?:den\s+)?trios?\b|\b(?:with|avec|con)\s+trios?\b|\b(?:mit|und|and|et|e)\s+(?:einer\s+|ein\s+)?fug(?:e|a|ue)\b"
    r"|\bsonatensatz\s+und\b|\bfantasie\s+mit\b|\btheme\s+(?:and|et|con)\s+var\w*|\bthema\s+(?:mit|con)\s+var\w*", re.I)
_COUNT = (r"zwei|drei|vier|f[uü]nf|sechs|sieben|acht|neun|zehn|elf|zw[oö]lf|two|three|four|five|six|seven|eight|nine|ten|twelve|"
          r"deux|trois|quatre|cinq|sept|huit|neuf|dix|douze|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|dodici|trzy|\d{1,2}")
_PLURAL = (r"pr[eé]lud(?:es|ien|i)|[eé]tudes|[eé]tuden|nocturnes|notturni|nokturny|mazurk(?:as|en|i)|mazurek|valses|walzer|waltzes|"
           r"polonaises|polonaisen|polonezy|impromptus|ballades|balladen|scherzi|scherzos|bagatell(?:es|en)|intermezzi|capricci|"
           r"capriccios|lieder|t[aä]nze|danses|dances|danze|st[uü]cke|stuecke|klavierst\w+|pieces|pi[eè]ces|consolations|"
           r"liebestr[aä]ume|romances|romanzen|rhapsod(?:ies|ien)|fantasien|fantaisies|menuette|menuetten|minuets|menuets|"
           r"moments\s+musicaux|musical\s+moments|albumbl[aä]tter|albumbl\w+|kinderszenen|kinderscenen|kinderst\w+|"
           r"fantasiest[uü]cke|nachtst[uü]cke|novelletten|humoresken|arabesken|gesänge|gesaenge|songs")
_COLL = re.compile(rf"\b(?:{_PLURAL})\b|\b(?:{_COUNT})\s+(?:[\wäöüéèê'-]+\s+){{0,2}}(?:{_PLURAL})\b|\balbum\b|\bsammlung\b", re.I)
_SECTION = re.compile(r"(?:^|/\s*)\s*[A-ZÄÖÜ]\.\s+[A-ZÄÖÜ][A-ZÄÖÜ ,\-0-9]{5,}", re.U)
_ROMAN_LEAD = re.compile(r"^[\(\[]?([IVXLlT|!]{1,6})(?:[\)\]]|[.\-])(?:\s|$)")  # (an OCR reads the I of a numeral as l, |, !, T)
_ROMAN_LONE = re.compile(r"^[\(\[]?([IVXLlT|!]{1,6})[\)\]]?[.\-]?$")
_NOT_PIECE_WORD = {"op", "opus", "no", "nr", "nº", "heft", "band", "vol", "volume", "teil", "part", "book", "livre", "cahier", "tome", "acte", "akt", "act", "scene", "szene", "page", "seite", "tempo", "chapter"}
_ROMAN_AFTER = re.compile(r"^[^\W\d_]{4,}\.?\s+([IVX]{1,4})[.\-]?$")  # "Notturno II": a numeral after a piece word
_NUM_WORD = re.compile(r"\b(?:no|nr|n[ºo°]|№|num)\.?\s*(\d{1,3})\b", re.I)
_NUM_LONE = re.compile(r"^(?:[\(\[](\d{1,3})[\)\]][.\-]?|(\d{1,3})[\)\]]?[.\-])$")  # "3." and "(3)": never a bare page number
_VAR = re.compile(r"\bvar(?:[.,]|iation|iazione|iaci[oó]n)?\s*([ivxlc]+|\d{1,2})\b|^([ivxlc]+|\d{1,2})\.?\s+var\b", re.I)
_THEMA = re.compile(r"\b(?:thema|th[eè]me|tema|theme)\b", re.I)
_OPUS_NO = re.compile(r"\b(?:op(?:us)?\.?|oeuv\w*|werk)\s*(?:post\.?\s*)?(\d{1,3})\b", re.I)
_CAT = re.compile(r"(k[oö]chel[\w.\-]*\s*(?:verz\.?)?\s*(?:anh\.?\s*)?([\d]+\w?)|\bk\.?\s*v?\.?\s*(\d{2,3}\w?)\b|\bbwv\.?\s*(\d+)|\bwoo\.?\s*(\d+)|\bhob\.?\s*([\w:]+)|"
                  r"\bd\.?\s*(\d{2,3})\b|\banh\.?\s*(\d+))", re.I)
_PARTWORD = re.compile(r"\b(thema|th[eè]me|tema|finale|fuga|fuge|fugue|var\.|variation\s+[ivx\d]|cadenza)\b", re.I)


def form_words(text: str) -> tuple[bool, bool, bool]:
    """``(multi, coll, section)``: the heading names a form with movements, a collection (plural genre, counted title, album), or
    a section title ("A. DIE ERSTEN STÜCKE")."""
    t = unicodedata.normalize("NFKC", text or "")
    return bool(_MULTI.search(t)), bool(_COLL.search(t)), bool(_SECTION.search(t))


@dataclass
class Head:
    """The words above a línea, read for context."""

    text: str = ""
    multi: bool = False  # names a form with movements
    coll: bool = False  # names a collection
    section: bool = False  # a section title
    genre1: bool = False  # a genre word of one piece (and no form word)
    roman: int | None = None  # a Roman numeral that numbers a movement or a piece ("II.", "II. Adagio")
    num: int | None = None  # "No. 3", "Nº 3", "3."
    var: int | None = None  # "Var. IV" -> 4, "Thema" -> 0
    opus: str | None = None
    cat: str | None = None  # a catalogue number (Köchel, BWV, WoO, D, Hob.)
    caps: bool = False  # a title printed in capitals (SOUVENIR DE PAGANINI)
    ded: bool = False  # a dedication or composition line ("zugeeignet", "Komponiert ...", "à Madame ...")
    tempo_only: bool = False  # only tempo words (and numbers, marks)
    partlike: bool = False  # Var. / Thema / Finale / Fuge / Cadenza
    title_like: bool = False  # a line of words that is no tempo, Roman numeral or part word
    big_tempo: bool = False  # a tempo word printed in title size, centred
    empty: bool = True

    @property
    def loud(self) -> bool:
        """The text carries what only the start of a work prints: a form or genre word, a catalogue or opus number, a dedication, a title in capitals."""
        return bool(self.multi or self.coll or self.section or self.genre1 or self.opus or self.cat or self.ded or self.caps)


def head_of(text: str, lines: list[dict] | None = None, space: float | None = None, width: float | None = None) -> Head:
    """Read the text above a línea (lines joined with " / "). ``lines`` (the OCR lines with boxes, points) and the page's staff
    ``space`` and ``width`` give the size and place of a tempo word."""
    s = norm_text(text)
    if not s:
        return Head()
    ls = [x.strip() for x in s.split(" / ") if x.strip()]
    toks = tokens(s)
    multi, coll, section = form_words(s)
    roman = num = var = None
    for x in ls:
        m = _ROMAN_LONE.match(x) or _ROMAN_LEAD.match(x)
        if m and roman is None:
            roman = roman_value(m.group(1)) if len(m.group(1)) >= 2 or m.group(1) in ("I", "V", "X") else None
        if roman is None and (m := _ROMAN_AFTER.match(x)) and not _MULTI.search(x) and not _COLL.search(x) and x.split()[0].lower().rstrip(".") not in _NOT_PIECE_WORD:
            roman = roman_value(m.group(1)) if len(m.group(1)) >= 2 or m.group(1) in ("I", "V", "X") else None
        m = _NUM_WORD.search(x)
        if m and num is None:
            num = int(m.group(1))
        elif num is None and (m := _NUM_LONE.match(x)):
            num = int(m.group(1) or m.group(2))
        m = _VAR.search(x)
        if m and var is None:
            v = m.group(1) or m.group(2)
            var = int(v) if v.isdigit() else roman_value(v)
    if var is None and _THEMA.search(s):
        var = 0
    mo = _OPUS_NO.search(s)
    mc = _CAT.search(s)

    def bare(x: str) -> str:  # the line without its Roman numeral prefix, opus and number
        x = _ROMAN_LEAD.sub("", x) if _ROMAN_LEAD.match(x) else x
        return _NUM_WORD.sub("", _OPUS_NO.sub("", x))

    bare_ls = [bare(x) for x in ls]
    btoks = [w for x in bare_ls for w in tokens(x)]
    title_like = any(sum(c.isalpha() for c in x) >= 4 and not all(w in _TEMPO for w in tokens(x)) and not _PART.search(x)
                     and not _ROMAN.match(x) for x in bare_ls)
    caps = any(sum(c.isalpha() for c in x) >= 6 and sum(c.isupper() for c in x) >= 0.9 * sum(c.isalpha() for c in x)
               and not all(w in _TEMPO for w in tokens(x)) and not _ROMAN.match(x) for x in bare_ls)
    big = False
    if lines and space and width:
        for ln in lines:
            tk = tokens(ln["text"])
            if tk and all(w in _TEMPO for w in tk) and sum(c.isalpha() for c in ln["text"]) >= 4:
                b = ln["box"]
                if (b[3] - b[1]) >= BIG_TEMPO_SS * space and abs((b[0] + b[2]) / 2.0 - width / 2.0) <= CENTER_TOL * width:
                    big = True
    return Head(s, multi, coll, section,
                bool(any(_GENRE.search(x) and not all(w in _TEMPO for w in tokens(x)) for x in bare_ls)) and not (multi or coll or section), roman, num, var,
                mo.group(1) if mo else None, "".join(g for g in mc.groups()[1:] if g) if mc else None, caps, bool(_DEDIC.search(s)), bool(btoks) and all(w in _TEMPO for w in btoks), bool(_PARTWORD.search(s)) or var is not None,
                title_like, big, False)
