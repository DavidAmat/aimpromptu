"""Word features of the text read above a línea (implementation 09, phase 3, task 3.4): is it a part heading (``Var. II``,
``Thema``, a Roman numeral, a tempo word alone) or a work heading (a title, ``Op.``, ``No.``, a piece number on its own line).

Pure functions of a string, shared by the splitter (``split.py``) and its context rules (``context.py``)."""

from __future__ import annotations

import re
import unicodedata

__all__ = ["TEXT_NAMES", "text_features", "norm_text", "tokens", "roman_value"]

_ROMAN = re.compile(r"^[\(\[]?[IVXLC]{1,5}[\)\]]?[.\-]?$")
_NUM = re.compile(r"^[\(\[]?\d{1,3}[a-z]?[\)\]]?[.\-]?$")
_PART = re.compile(r"\b(var[.,]|var\s+[ivx\d]|variat\w*\s+[ivx\d]+|thema|th[eè]me|tema|finale|fuga|fuge|fugue|cadenza|introduzione|coda)", re.I)
_TRIO = re.compile(r"\b(trio|coda|minore|maggiore|alternativo|alternativos)\b", re.I)  # sections that are not parts (rule 8)
_OPUS = re.compile(r"(\bop\.?\s*\d|\bopus\b|\bno\.?\s*\d|\bn[ºo°r]\.?\s*\d|№|\bk\.?\s*v\.?\s*\d|k[oö]chel|\bbwv\b|\bwoo\b|\bhob\b|\banh\b|"
                   r"\bd\.?\s*\d{2,3}\b|\b\d{4}\b|\bs\.\s*\d)", re.I)
_GENRE = re.compile(r"(sonat|concert|konzert|nocturn|pr[eé]lude|[eé]tude|ballad|mazurka|waltz|valse|walzer|polonais|impromptu|"
                    r"fantas|fantais|rondo|rondeau|variation|suite|intermezzo|romance|rhapsod|capric|berceuse|barcarolle|bolero|"
                    r"tarantell|march|marsch|menuett|minuet|consolation|liebestraum|lied|klavierst|moment|musical|bagatell|"
                    r"scherzo|toccata|partita|gavotte|gigue|arabesque|st[uü]ck|piece|dance|tanz|danse|sinfonia|album|duo|trio)",
                    re.I)
_DEDIC = re.compile(r"(zugeeignet|gewidmet|dedicated|compos|komponiert|\bà\b|\ba\s+(mon|son|ma|mademoiselle|madame|monsieur|mlle|mme)|"
                    r"edited|fingered|herausgegeben|bearbeitet|arrang|\bfr\.|\bf\.\s*chopin|\bfranz\b|\bjohannes\b|\bwolfgang\b)", re.I)
_TEMPO = set("""allegro allegretto allegrissimo andante andantino adagio adagietto largo larghetto larghissimo lento grave presto prestissimo
vivace vivo moderato maestoso scherzo scherzando tempo con molto ma non troppo poco piu pi meno mosso espressivo e di assai
sostenuto agitato cantabile sempre rubato giusto risoluto energico fuoco brio spirito animato tranquillo appassionato
alla marcia marziale commodo comodo sostenuto sotto voce dolce legato leggiero leggero con anima amabile affettuoso vivacissimo
allegro assai mesto semplice patetico pathetique brillante deciso feroce fiero gracioso grazioso lugubre pesante piacevole
scherzoso serioso tenero tempestoso sehr schnell langsam lebhaft mäßig massig ziemlich bewegt rasch kräftig innig zart etwas
doppio movimento l istesso istesso minuetto menuetto menuett rondo finale intermezzo trio coda""".split())


# Roman numerals read by an OCR: I looks like l, L, 1, |, !, T ("IT." is "II."); numbers up to 39 only (nothing in a set is numbered 50 or
# more, and a lone L is a misread I).
_ROMAN_OK = re.compile(r"^(?:X{0,3})(?:IX|IV|V?I{0,3})$")
_ROMAN_MAP = str.maketrans({"l": "I", "L": "I", "1": "I", "|": "I", "!": "I", "T": "I", "i": "I", "v": "V", "x": "X", "t": "I"})
_RV = {"I": 1, "V": 5, "X": 10}


def roman_value(s: str) -> int | None:
    """``"XVIL"`` -> 17, ``"IT"`` -> 2, ``"Ill"`` -> 3; None when it is not a numeral up to 39."""
    t = (s or "").strip().strip("()[].:;,-'\"` ")
    if not t or len(t) > 8:
        return None
    t = t.translate(_ROMAN_MAP)
    if not _ROMAN_OK.match(t):
        return None
    v = 0
    for i, ch in enumerate(t):
        x = _RV[ch]
        v += -x if i + 1 < len(t) and _RV[t[i + 1]] > x else x
    return v or None


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    return " ".join(s.split())


def tokens(s: str) -> list[str]:
    return [w for w in re.split(r"[^a-zà-ÿ]+", unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()) if w]


TEXT_NAMES = ["t_has", "t_multi", "t_partlike", "t_roman_only", "t_roman_tempo", "t_numline", "t_tempo_only", "t_opus", "t_genre",
              "t_title_like", "t_long", "t_roman_x_final", "t_roman_x_double", "t_tempo_x_final", "t_trio"]


def text_features(text: str) -> list[float]:
    """Word features of the text read above a línea (all 0 when nothing was read): is it a part heading (``Var. II``, ``Thema``,
    a Roman numeral, a tempo word alone), or a work heading (a title, ``Op.``, ``No.``, a piece number on its own line)."""
    s = norm_text(text)
    if not s:
        return [0.0] * len(TEXT_NAMES)
    lines = [x.strip() for x in s.split(" / ") if x.strip()]
    toks = tokens(s)
    letters = sum(c.isalpha() for c in s)
    roman = bool(lines) and all(_ROMAN.match(x) for x in lines)
    numline = any(_NUM.match(x) for x in lines) or bool(re.search(r"\b(no|nr|n[ºo°])\.?\s*\d", s, re.I))
    tempo_only = bool(toks) and all(w in _TEMPO for w in toks)
    part = bool(_PART.search(s))
    title_like = any(sum(c.isalpha() for c in x) >= 4 and not all(w in _TEMPO for w in tokens(x)) and not _PART.search(x)
                     and not _ROMAN.match(x) for x in lines)
    roman_tempo = bool(lines) and bool(_ROMAN.match(lines[0].split(" ")[0])) and any(w in _TEMPO for w in toks)
    return [1.0, float(len(lines) >= 2), float(part), float(roman), float(roman_tempo), float(numline), float(tempo_only),
            float(bool(_OPUS.search(s))), float(bool(_GENRE.search(s))), float(title_like), float(letters >= 40), 0.0, 0.0, 0.0, float(bool(_TRIO.search(s)))]
