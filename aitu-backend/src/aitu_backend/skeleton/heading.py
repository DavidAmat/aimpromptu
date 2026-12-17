"""Parse the text of a printed heading: opus, number, key, catalogue number and the title words (pure Python).

``parse_heading(text)`` reads the forms found above the first línea of a work::

    "Nocturne Op. 9 No. 2"      -> opus "9", number "2"
    "Op.9, N°2", "Opus 32 Nr. 1", "No. III"  -> opus / number (Roman numerals become Arabic)
    "K. 331", "KV 331", "D. 899", "BWV 846", "WoO 80", "S. 244", "Hob. XVI:52"  -> catalogue ("K 331", ..., "Hob XVI:52")
    "in Es-dur", "en ut mineur", "in E-flat major", "B-moll", "Mi bemolle maggiore"  -> key ("Eb major", "C minor", "Bb minor")

The result is ``{"opus", "number", "key", "catalogue", "title_words"}``; a field not found is ``None`` (``title_words`` is a
list). The opus and the number are strings of Arabic digits (an opus may keep a letter: "28a"); a catalogue is one string
with the first catalogue found. ``title_words`` are the other words (lowercase, accents stripped, letters only, at least 3
letters, no stop word), in order, without repeats. Also ``norm_words`` and ``roman_to_int`` for the scorer.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["parse_heading", "scan_heading", "norm_words", "roman_to_int", "strip_accents"]

_ROMAN = re.compile(r"^(?=[ivxlc]+$)(?:c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$", re.I)
_NUM = r"(\d{1,3}|[IVXivx]{1,6})"  # an Arabic or a Roman number

STOP = {"the", "and", "for", "von", "van", "der", "die", "das", "dem", "des", "und", "fur", "für", "per", "dans", "pour", "les",
        "une", "del", "dei", "delle", "della", "con", "sur", "aus", "from", "avec", "par", "mit", "zum", "zur", "pub", "ed",
        "edition", "edit", "opus", "major", "minor", "dur", "moll", "mineur", "majeur", "maggiore", "minore", "flat", "sharp",
        "piano", "pianoforte", "klavier", "clavier"}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def roman_to_int(s: str) -> int | None:
    """``"XIV"`` -> 14; ``None`` when ``s`` is not a Roman numeral (up to 399)."""
    s = s.strip().upper()
    if not s or not _ROMAN.match(s):
        return None
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total = 0
    for i, ch in enumerate(s):
        v = vals[ch]
        total += -v if i + 1 < len(s) and vals[s[i + 1]] > v else v
    return total


def _num(tok: str) -> str | None:
    tok = tok.strip()
    if tok.isdigit():
        return str(int(tok))
    r = roman_to_int(tok)
    return str(r) if r else None


def norm_words(text: str, min_len: int = 3) -> list[str]:
    """Words of ``text``: lowercase, accents stripped, letters only (ligatures opened), ``min_len`` letters or more."""
    t = strip_accents(text).lower().replace("ß", "ss").replace("ł", "l").replace("œ", "oe").replace("æ", "ae")
    return [w for w in re.findall(r"[a-z]+", t) if len(w) >= min_len]


# ---------------------------------------------------------------------------------------------------------------- catalogues

_CAT = [
    ("K", re.compile(r"\b(?:K\.?\s*V\.?|K[öo]chel|K\.)\s*(?:No\.?\s*)?(\d{1,3}[a-z]?)\b", re.I)),
    ("BWV", re.compile(r"\bBWV\.?\s*(?:Anh\.?\s*)?(\d{1,4}[a-z]?)\b", re.I)),
    ("D", re.compile(r"(?<![A-Za-z])D\.?\s*(\d{1,3}(?:\s?[A-Za-z](?![A-Za-z0-9]))?)(?!\s*[-–]?\s*(?:dur|moll))(?![A-Za-z0-9])")),  # Deutsch (Schubert); "D 899", "D. 899", "D 459 A", "D71B"
    ("WoO", re.compile(r"\bWoO\.?\s*(\d{1,3})\b", re.I)),
    ("S", re.compile(r"(?<![A-Za-z])S\.\s*(\d{1,3}[a-z]?)\b")),  # Searle (Liszt): "S. 244"
    ("Hob", re.compile(r"\bHob\.?\s*([IVX]+\s*[:/]\s*\d{1,3}[a-z]?)", re.I)),
    ("Hess", re.compile(r"\bHess\.?\s*(\d{1,3})\b", re.I)),
    ("B", re.compile(r"(?<![A-Za-z])B\.\s*(\d{1,3})\b")),  # Brown (Chopin): "B. 130"
    ("L", re.compile(r"(?<![A-Za-z])L\.\s*(\d{1,3})\b")),  # Lesure (Debussy)
    ("RV", re.compile(r"\bRV\.?\s*(\d{1,3})\b", re.I)),
]

# ---------------------------------------------------------------------------------------------------------------- opus / number

_OPUS = re.compile(r"(?<![A-Za-z])[O0]p(?:us|\.)?[\s.:,;]*(posth(?:umous|ume|\.)?\.?|post(?:h)?\.?)?\s*([0-9][0-9lIO]{0,3}|[lI][0-9]{1,2})\s*([a-c])?(?![0-9A-Za-z])", re.I)
_OPUS_ALT = re.compile(r"(?<![A-Za-z])[Oo]euvre\s+(\d{1,3})\b")
_NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:N[o°º˚]|N\.|Nr|Nro|Num|Nm|Nummer|Numero|Numéro|N)\s*\.?\s*[°º˚]?\s*\.?\s*" + _NUM + r"(?![A-Za-z0-9])", re.I)
_NUMBER_BARE = re.compile(r"(?<![A-Za-z0-9])[nN]\.\s*" + _NUM + r"(?![A-Za-z0-9])")  # Italian "n. 3"
_NUMBER_SIGN = re.compile(r"(?:^|\s)#\s*(\d{1,3})\b")
_ROMAN_ALONE = re.compile(r"^\s*([IVX]{1,6})\s*[\.\)]?\s*$")


def _fix_digits(tok: str) -> str:
    return tok.translate(str.maketrans({"l": "1", "I": "1", "O": "0", "o": "0"}))


# ---------------------------------------------------------------------------------------------------------------- keys

_SOLFEGE = {"ut": "C", "do": "C", "re": "D", "ré": "D", "mi": "E", "fa": "F", "sol": "G", "la": "A", "si": "B"}
_MODE = {"major": "major", "maj": "major", "majeur": "major", "majeure": "major", "maggiore": "major", "mayor": "major",
         "minor": "minor", "min": "minor", "mineur": "minor", "mineure": "minor", "minore": "minor", "menor": "minor",
         "dur": "major", "moll": "minor"}

_KEY_EN = re.compile(r"(?<![A-Za-z])([A-G])\s*[- ]?\s*(flat|sharp|♭|♯|b|#)?\s*[- ]?\s*(major|minor|maj\.?|min\.?)(?![A-Za-z])", re.I)
_KEY_DE = re.compile(r"(?<![A-Za-z])([A-Ha-h])(is|es|s)?\s*[- ]?\s*(dur|moll)(?![A-Za-z])", re.I)
_KEY_LAT = re.compile(r"(?<![A-Za-z])(ut|do|r[eé]|mi|fa|sol|la|si)\s*[- ]?\s*(b[eé]mol(?:le)?|di[eè]se|diesis|sostenido|♭|♯|b|#)?\s*[- ]?\s*"
                      r"(major[e]?|majeur[e]?|mineur[e]?|minore|maggiore|mayor|menor)(?![A-Za-z])", re.I)
_KEY_LAT_SHORT = re.compile(r"(?<![A-Za-z])(ut|do|r[eé]|mi|fa|sol|la|si)\s*(♭|♯|b|#)?\s*(maj\.?|min\.?)(?![A-Za-z])", re.I)


def _acc(tok: str | None) -> str:
    """"flat" / "bémol" / "bemolle" / "♭" / "b" -> "b"; "sharp" / "dièse" / "diesis" / "♯" / "#" -> "#"; else ""."""
    t = (tok or "").lower()
    if not t:
        return ""
    if t.startswith(("fl", "b", "♭")):
        return "b"
    return "#"


def _key_en(m: re.Match) -> str:
    return f"{m.group(1).upper()}{_acc(m.group(2))} {_MODE[m.group(3).lower().rstrip('.')]}"


def _key_de(m: re.Match) -> str:
    letter, suf, mode = m.group(1).upper(), (m.group(2) or "").lower(), m.group(3).lower()
    if letter == "H":
        name = "B"
    elif letter == "B" and not suf:
        name = "Bb"
    elif suf == "is":
        name = f"{letter}#"
    elif suf in ("es", "s"):
        name = f"{letter}b"
    else:
        name = letter
    if letter == "H" and suf:  # "His" / "Hes": rare; keep the letter reading
        name = "B#" if suf == "is" else "Bb"
    return f"{name} {_MODE[mode]}"


def _key_lat(m: re.Match) -> str:
    mode = m.group(3).lower().rstrip(".")
    mode = _MODE.get(mode) or ("major" if mode.startswith(("maj", "magg")) else "minor")
    return f"{_SOLFEGE[m.group(1).lower()]}{_acc(m.group(2))} {mode}"


def _find_key(text: str) -> tuple[str | None, tuple[int, int] | None]:
    for rx, fn in ((_KEY_LAT, _key_lat), (_KEY_LAT_SHORT, _key_lat), (_KEY_DE, _key_de), (_KEY_EN, _key_en)):
        m = rx.search(text)
        if m:
            try:
                return fn(m), m.span()
            except (KeyError, IndexError):
                continue
    return None, None


# ---------------------------------------------------------------------------------------------------------------- main

def _blank(text: str, span: tuple[int, int]) -> str:
    return text[: span[0]] + " " * (span[1] - span[0]) + text[span[1]:]


def _prep(text: str, slash: bool) -> str:
    t = unicodedata.normalize("NFC", text or "").replace("’", "'").replace("–", "-").replace("—", "-")
    if slash:
        t = re.sub(r"\s*/\s*", " / ", t)  # line joiner of the truth
    return t


def scan_heading(text: str, slash: bool = True) -> tuple[dict, dict]:
    """``parse_heading`` with positions: ``(result, spans)``; ``spans`` maps ``"opus"``, ``"number"``, ``"key"``, ``"catalogue"``
    to ``(start, end)`` in the text read (the text itself when ``slash`` is False and the text is NFC with no ``’ – —``: the
    positions are then those of ``text``)."""
    t = _prep(text, slash)
    out: dict = {"opus": None, "number": None, "key": None, "catalogue": None, "title_words": []}
    spans: dict = {}
    work = t

    # catalogues first (their numbers must not be read as a number)
    for name, rx in _CAT:
        m = rx.search(work)
        if m:
            val = re.sub(r"\s+", "", m.group(1)).upper()
            if name in ("D", "S", "B", "L") and not (val.isdigit() or val[:-1].isdigit()):
                continue
            out["catalogue"] = f"{name} {val}"
            spans["catalogue"] = m.span()
            work = _blank(work, m.span())
            break

    m = _OPUS.search(work)
    if m:
        digits = _fix_digits(m.group(2))
        if digits.isdigit() and int(digits) > 0:
            suffix = (m.group(3) or "").lower()
            posth = "posth" if (m.group(1) or "").lower().startswith("post") else ""
            out["opus"] = f"{int(digits)}{suffix}"
            if posth:
                out["opus"] += " posth"
            spans["opus"] = m.span()
            work = _blank(work, m.span())
    else:
        m = _OPUS_ALT.search(work)
        if m:
            out["opus"] = str(int(m.group(1)))
            spans["opus"] = m.span()
            work = _blank(work, m.span())

    for rx in (_NUMBER, _NUMBER_BARE):
        m = rx.search(work)
        if m:
            v = _num(m.group(1))
            if v:
                out["number"] = v
                spans["number"] = m.span()
                work = _blank(work, m.span())
                break
    else:
        m = _NUMBER_SIGN.search(work)
        if m:
            out["number"] = str(int(m.group(1)))
            spans["number"] = m.span()
            work = _blank(work, m.span())
    if out["number"] is None:
        # a Roman numeral alone on a line ("II.") is read as a number only when the text has several lines
        for line in re.split(r"\s/\s|\n", work):
            m = _ROMAN_ALONE.match(line)
            if m and roman_to_int(m.group(1)) and len(m.group(1)) > 1:  # a lone "I" / "V" / "X" is too ambiguous
                out["number"] = str(roman_to_int(m.group(1)))
                k = work.index(line)
                spans["number"] = (k + m.start(1), k + m.end(1))
                work = work.replace(line, " " * len(line), 1)
                break

    key, span = _find_key(work)
    if key:
        out["key"] = key
        spans["key"] = span
        work = _blank(work, span)

    seen: list[str] = []
    for w in norm_words(work):
        if w not in STOP and w not in seen and w not in ("opus", "nummer", "numero", "number", "nro"):
            seen.append(w)
    out["title_words"] = seen
    return out, spans


def parse_heading(text: str) -> dict:
    """Read the opus, number, key, catalogue and title words of a heading text (see the module text)."""
    return scan_heading(text)[0]
