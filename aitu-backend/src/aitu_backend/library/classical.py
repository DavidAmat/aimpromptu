"""The classical music section (implementation 09, Phase 6, section 3 of the notes): composer -> genre -> works.

A work read from a sheet-music PDF stays a normal project of the Personal Vault (it opens, plays, prints and is deleted
as any other) and gets one row of ``classical_works``. The tree is worked out from the rows. **The title is not a
column**: it is the project's title, so a rename on the piece page shows in the section.

* :func:`file_work` is the joint with the PDF ingest (``pdf_ingest`` calls it after a work's piece is written): it
  files or re-files a project, is idempotent, may raise (the caller records the error and may call again), and runs in
  a worker thread outside a request (the owner is read from the project row). It never opens, resolves or hashes the
  PDF: ``source_pdf`` is stored as given (a path relative to the corpus folder, which may not exist where this runs)
  and ``source_sha1`` comes from the caller.
* :func:`display_title` is the title the ingest gives the project; :func:`composer_name` and :func:`genre_name` are the
  rules for the other two fields.
* :func:`works_of` lists the rows of a user in the order of the page; :func:`edit` is the save of **Edit details**.

This module must stay light: it imports no OCR, no torch and not even the ``skeleton`` package (which loads the OCR) at
module level; a ``Work`` and a ``FileHint`` are read by their attributes. ``derived_fields`` of the skeleton is used
only, and lazily, for a work that comes without ``derived``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from aitu_backend.db.database import session
from aitu_backend.db.models import ClassicalWork, Part, Project, utc_now
from aitu_backend.library import rows

if TYPE_CHECKING:  # pragma: no cover - the skeleton package loads the OCR
    from pathlib import Path

    from aitu_backend.skeleton.model import FileHint, Work

__all__ = [
    "EDITABLE",
    "FIELD_OF_ATTRIBUTE",
    "Entry",
    "OTHER",
    "UNKNOWN_COMPOSER",
    "composer_name",
    "display_title",
    "edit",
    "file_work",
    "genre_name",
    "SINGULAR",
    "rename",
    "standard_title",
    "filed_ids",
    "copies_of",
    "groups_of",
    "hidden_ids",
    "shown_of",
    "title_key",
    "works_of",
]

OTHER = "Other"
UNKNOWN_COMPOSER = "Unknown composer"
TITLE_LIMIT = 300
#: The highest number of a piece in a set; a larger "number" is the page number printed above the heading.
MAX_NUMBER = 99
#: The fields **Edit details** changes, by their name on the wire.
EDITABLE = ("title", "composer", "genre", "opus", "number", "musicalKey", "catalogue")
#: The attribute of the request body -> the wire name of the field.
FIELD_OF_ATTRIBUTE = {
    "title": "title", "composer": "composer", "genre": "genre", "opus": "opus", "number": "number",
    "musical_key": "musicalKey", "catalogue": "catalogue",
}  # fmt: skip
#: Put in ``edited`` by a save: a second filing then does not raise the review mark again.
REVIEWED = "reviewed"
#: Put in ``edited`` when the ontology review (:mod:`aitu_backend.library.ontology`) named the work: a second filing keeps every field.
NAMED = "named"
_GENRE_SOURCES = ("title", "group", "filename", "folder", "none", "user")


# --------------------------------------------------------------------------------------------------------- text helpers


def _plain(text: str) -> str:
    """Lowercase, no accents: the form a name is looked up in."""
    folded = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in folded if not unicodedata.combining(c)).lower().replace("ß", "ss").replace("ł", "l")


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace(" ", " ")).strip()


def _is_caps(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text)


_SMALL = {
    "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "by", "with", "from", "de", "du", "des", "la", "le", "les",
    "un", "une", "et", "en", "sur", "sous", "pour", "di", "da", "del", "della", "e", "il", "lo", "von", "van", "zu", "im", "am",
    "aus", "den", "der", "die", "das", "dem", "und", "fur", "für", "mit", "ein", "eine", "per", "para", "y", "el", "los", "las", "al",
}  # fmt: skip
_ROMAN = re.compile(r"^(?=[IVXL])(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})$")
_KEY_FOLLOWERS = {"major", "minor", "dur", "moll", "flat", "sharp"}
_CAPS_PIECE = re.compile(r"(['’\-])")
_CLITIC = {"s", "t", "ll", "re", "ve", "d", "m"}


def _cap_word(core: str) -> str:
    pieces = _CAPS_PIECE.split(core)
    out: list[str] = []
    for index, piece in enumerate(pieces):
        if not piece or piece in "'’-":
            out.append(piece)
        elif index >= 2 and pieces[index - 1] in "'’" and piece.lower() in _CLITIC and len(pieces[index - 2]) > 1:
            out.append(piece.lower())
        else:
            out.append(piece[0].upper() + piece[1:].lower())
    return "".join(out)


def _title_case(text: str) -> str:
    """An all-capitals text in title case: small words in lower case, Roman numerals and key letters ("in C") kept."""
    tokens = text.split()
    out: list[str] = []
    for index, token in enumerate(tokens):
        match = re.match(r"^([^\w]*)(.*?)([^\w]*)$", token)
        assert match is not None
        lead, core, tail = match.groups()
        if not core:
            out.append(token)
            continue
        low = core.lower()
        following = re.sub(r"\W", "", tokens[index + 1]).lower() if index + 1 < len(tokens) else ""
        previous = re.sub(r"\W", "", tokens[index - 1]).lower() if index else ""
        if _ROMAN.match(core.upper()) and (len(core) > 1 or core.upper() in "IVX"):
            word = core.upper()
        elif len(core) == 1 and core.upper() in "ABCDEFGH" and (previous == "in" or following in _KEY_FOLLOWERS):
            word = core.upper()
        elif index and low in _SMALL and not out[-1].endswith((":", "—", "–")):
            word = low
        else:
            word = _cap_word(core)
        out.append(lead + word + tail)
    return " ".join(out)


_EDGE = re.compile(r"^[^\w(«„“\"'‘]+|[^\w)!?»”“\"'’]+$")
_OPENING, _CLOSING = "«„“\"", "»”“\""
_ITEM_NUMBER = re.compile(r"^\d{1,3}\s*[.)]\s*(?=[^\W\d_]{2})")


def _nice(text: str) -> str:
    """A printed text with its junk at both ends taken off (the dot, a degree sign, a stray quote), the item number
    before it ("22.Ouvertüre") dropped, and in title case when it was printed in capitals."""
    text = _squash(text)
    for _ in range(2):
        text = _EDGE.sub("", text).strip()
        if text and text[0] in _OPENING and not any(c in text[1:] for c in _CLOSING):
            text = text[1:].lstrip()  # an opening quote nothing closes
        if text and text[-1] in _CLOSING and not any(c in text[:-1] for c in _OPENING):
            text = text[:-1].rstrip()  # a closing quote nothing opened
        text = _ITEM_NUMBER.sub("", text)
    return _title_case(text) if _is_caps(text) else text


# ------------------------------------------------------------------------------------------------------------ composers

#: ``display name: aliases`` (surnames in the spelling a file or a print may use; accents and case are ignored).
_COMPOSERS: dict[str, tuple[str, ...]] = {
    "Albéniz": ("albeniz",), "Alkan": (), "Arensky": ("arenski",), "Bach": (), "Balakirev": ("balakireff",),
    "Barber": (), "Bartók": ("bartok",), "Beethoven": (), "Bizet": (), "Borodin": (), "Brahms": (), "Bruckner": (),
    "Busoni": (), "Buxtehude": (), "Byrd": (), "Chabrier": (), "Chaminade": (), "Chopin": (), "Clementi": (),
    "Copland": (), "Corelli": (), "Couperin": (), "Cramer": (), "Czerny": (), "Debussy": (), "Diabelli": (),
    "Dukas": (), "Dussek": (), "Dvořák": ("dvorak",), "Falla": ("de falla",), "Fauré": ("faure",), "Field": (),
    "Franck": (), "Frescobaldi": (), "Gade": (), "Gershwin": (), "Ginastera": (), "Glazunov": ("glasunov",),
    "Glinka": (), "Godowsky": (), "Gottschalk": (), "Gounod": (), "Granados": (), "Grechaninov": (), "Grieg": (),
    "Handel": ("haendel", "händel", "hendel"), "Haydn": (), "Heller": (), "Hensel": (), "Henselt": (), "Hummel": (),
    "Ives": (), "Janáček": ("janacek",), "Joplin": (), "Kabalevsky": ("kabalevski",), "Khachaturian": ("chatschaturian",),
    "Kodály": ("kodaly",), "Kuhlau": (), "Lecuona": (), "Liadov": ("lyadov", "ljadov"), "Liszt": (),
    "Lyapunov": ("liapunov",), "MacDowell": ("macdowell",), "Mahler": (), "Medtner": ("metner",), "Mendelssohn": (
        "mendelssohn-bartholdy", "mendelsohn"), "Messiaen": (), "Milhaud": (), "Mompou": (), "Moscheles": (),
    "Moszkowski": (), "Mozart": (), "Mussorgsky": ("moussorgsky", "mussorgski", "moussorgski", "musorgsky"),
    "Paderewski": (), "Paganini": (), "Poulenc": (), "Prokofiev": ("prokofieff", "prokofjew", "prokofyev"),
    "Purcell": (), "Rachmaninoff": ("rachmaninov", "rachmaninow", "rakhmaninov", "rachmaninof"), "Rameau": (),
    "Ravel": (), "Reger": (), "Reinecke": (), "Rimsky-Korsakov": ("rimsky korsakov", "korsakov", "rimski-korsakov"),
    "Rubinstein": (), "Saint-Saëns": ("saint-saens", "saint saens", "saintsaens"), "Satie": (), "Scarlatti": (),
    "Schoenberg": ("schonberg", "schönberg"), "Schubert": (), "Schumann": ("schumman", "schuman"), "Scriabin": (
        "skriabin", "scriabine", "skrjabin", "scrjabin"), "Shostakovich": ("schostakowitsch", "shostakovitch", "chostakovitch"),
    "Sibelius": (), "Smetana": (), "Soler": (), "Strauss": (), "Stravinsky": ("strawinsky", "stravinski", "strawinski"),
    "Szymanowski": (), "Tchaikovsky": ("tschaikowsky", "tchaikovski", "tschaikowski", "tchaikowsky", "chaikovsky", "tchaikowski"),
    "Telemann": (), "Thalberg": (), "Turina": (), "Villa-Lobos": ("villa lobos", "villalobos"), "Vivaldi": (),
    "Wagner": (), "Weber": (),
}  # fmt: skip
_ALIASES: dict[str, str] = {}
for _display, _aliases in _COMPOSERS.items():
    for _name in (_display, *_aliases):
        _ALIASES[_plain(_name)] = _display
# a given name that is also a surname must not be taken for the composer ("Johann Strauss" is Strauss, "Carl Czerny" Czerny)
_NOT_ALONE = {"korsakov"}


def _known_composer(text: str) -> str | None:
    """The first composer of the table named in a text (by position; two words joined: "Villa Lobos")."""
    tokens = [t for t in re.split(r"[\s,.;/()\[\]:_]+", _plain(text)) if t]
    for index, token in enumerate(tokens):
        if index + 1 < len(tokens):
            for joiner in ("-", " "):
                found = _ALIASES.get(token + joiner + tokens[index + 1])
                if found:
                    return found
        found = _ALIASES.get(token)
        if found:
            return found
    return None


def _clean_person(text: str) -> str:
    text = re.sub(r"\([^)]*\)?", " ", text)
    text = re.sub(r"(?i)^\s*(?:sonata\b.*?)?\bby\b", " ", text)
    text = re.sub(r"_+", " ", text)
    text = re.sub(r"[\s,.;]*\d+[\s,.;]*$", "", text)  # a stray page number after the name ("Brahms, . 853")
    text = re.sub(r"\s*[,;]\s*(?:[,;]\s*)*", ", ", _squash(text))
    text = text.strip(" ,;.-/\"'")
    return text


def composer_name(text: str | None) -> str | None:
    """The composer of a folder name or of a printed line, in the usual spelling of the surname ("F. CHOPIN" -> "Chopin",
    "Schumman" -> "Schumann", "Rachmaninow" -> "Rachmaninoff"). A name that is not in the table stays as printed, in
    title case when it was all capitals or all lower case. ``None`` when nothing is left."""
    found = _known_composer(text or "")
    if found:
        return found
    cleaned = _clean_person(text or "")
    if _letters(cleaned) < 2:
        return None
    if _is_caps(cleaned) or cleaned == cleaned.lower():
        cleaned = _title_case(cleaned)
    return cleaned[:200]


# ----------------------------------------------------------------------------------------- opus, number, catalogue, key

_OP_FIX = re.compile(r"(?<![A-Za-z0-9])[09]p(?=[.\s,]*\d)")  # "0p.57", "9p72": the reader takes the O for a zero or a nine
_OPUS = re.compile(r"(?<![A-Za-z0-9])op(?:us|\.)?[\s.]*(?:post[a-z]*\.?\s*)?(\d{1,3})(?-i:([a-z]))?(?![A-Za-z0-9])", re.I)
_POSTH = re.compile(r"(?<![A-Za-z])(?:post|posth)[a-z]*\.?", re.I)
_KOCHEL = re.compile(
    r"(?:k[^\W\d]{0,2}chel|(?<![A-Za-z])kv(?![A-Za-z])|(?<![A-Za-z])k\.)\W*(?:verz\w*\W*)?(anh\w*\.?\s*)?(\d+(?:\s\d+)?\s?[a-z]?)(?![A-Za-z\d])",
    re.I,
)
_BWV = re.compile(r"(?<![A-Za-z])bwv\.?\s*(\d+[a-z]?)(?![A-Za-z\d])", re.I)
_DEUTSCH = re.compile(r"(?<![A-Za-z])D\.?\s*(\d+\s?[A-Za-z]?)(?![A-Za-z\d])")
_OTHER_CAT = re.compile(r"^\W*(Hob\.?\s*[IVX]+\W*\d+|RV\s*\d+|WoO\s*\d+|Anh\.\s*\d+|B\.\s*\d+|S\.\s*\d+|L\.\s*\d+)\W*$")


def _opus_of(text: str | None) -> str | None:
    """``Op. 9`` / ``Op. posth. 145`` from a printed text ("0p.57", "= Op. 34. s——", "op. post. 145", "Opus 68.")."""
    if not text:
        return None
    fixed = _OP_FIX.sub("Op", text)
    found = _OPUS.search(fixed)
    if not found:
        return None
    number = found.group(1) + (found.group(2) or "")
    posth = _POSTH.search(fixed) is not None
    return f"Op. posth. {number}" if posth else f"Op. {number}"


def _catalogue_of(text: str | None) -> str | None:
    """``K. 315c``, ``BWV 846``, ``D. 899`` from a printed text; ``None`` when it holds none."""
    if not text:
        return None
    found = _KOCHEL.search(text)
    if found:
        return "K. " + ("Anh. " if found.group(1) else "") + re.sub(r"\s", "", found.group(2))
    found = _BWV.search(text)
    if found:
        return "BWV " + found.group(1)
    found = _DEUTSCH.search(text)
    if found:
        return "D. " + re.sub(r"\s", "", found.group(1)).upper()
    if len(text) <= 14:
        found = _OTHER_CAT.match(text)
        if found:
            return _squash(found.group(1))
    return None


_NUMBER_MARK = re.compile(r"(?<![A-Za-z])(?:n[°º˚o0e]|nri?|no|xe)\.?\s*(\d{1,3})(?!\d)", re.I)
_NUMBER_LEAD = re.compile(r"^\W*(\d{1,3})(?!\d)")
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10}
_NUMBER_ROMAN = re.compile(r"^(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})$")  # up to XXXIX; "L" is an OCR "1" more often than 50


def _roman(text: str) -> int | None:
    if not text or not _NUMBER_ROMAN.match(text):
        return None
    total = 0
    for index, letter in enumerate(text):
        value = _ROMAN_VALUES[letter]
        total += -value if index + 1 < len(text) and _ROMAN_VALUES[text[index + 1]] > value else value
    return total


def _number_of(text: str | None) -> str | None:
    """``No. 2`` from what is printed ("Nr 2", "N° 2 3", "2.", "IX.", "Sergei Rachmaninoff, Op. 23, N° 2"); ``None`` for
    what is no number ("A.", "2459", a title)."""
    if not text:
        return None
    found = _NUMBER_MARK.search(text) or _NUMBER_LEAD.match(text)
    if found:
        digits = int(found.group(1))
        return f"No. {digits}" if 0 < digits <= MAX_NUMBER else None  # 122, 134, 164: the page number printed above
    letters = re.sub(r"[\W_]", "", text).upper()
    value = _roman(letters) if len(letters) <= 6 else None
    return f"No. {value}" if value else None


_KEY_NOTE = r"(?P<note>[A-Ha-h])(?:[- ]?(?P<acc>(?i:sharp|flat|is|es|s|#|♯|♭|b)))?(?:[\s-]?(?P<mode>(?i:major|minor|dur|moll|maj|min)))?"
_KEY_FULL = re.compile(rf"^\W*(?:in\s*)?{_KEY_NOTE}\W*$")
_KEY_TAIL = re.compile(rf"(?<![A-Za-z])in\s*{_KEY_NOTE}\W*$")


def _key_of(text: str | None) -> str | None:
    """``C minor``, ``B-flat major`` from a printed key ("c-moll", "B-flat Major", "SONATA XXXII, inC minor", "Walzer in As");
    ``None`` when no key can be read (the field often holds a heading)."""
    if not text:
        return None
    found = _KEY_FULL.match(text) or _KEY_TAIL.search(text)
    if not found:
        return None
    note, acc, mode = found.group("note"), (found.group("acc") or "").lower(), (found.group("mode") or "").lower()
    letter = "B" if note.upper() == "H" else note.upper()
    suffix = ""
    if acc in ("sharp", "is", "#", "♯"):
        suffix = "-sharp"
    elif acc in ("flat", "es", "s", "♭", "b"):
        suffix = "-flat"
        if acc in ("es", "s") and letter not in "ADEG":
            return None  # "Bs"/"Cs" are no German keys
    if mode in ("minor", "moll", "min"):
        kind = "minor"
    elif mode:
        kind = "major"
    else:
        kind = "minor" if note.islower() else "major"
    return f"{letter}{suffix} {kind}"


# ---------------------------------------------------------------------------------------------------------- group, genre

_GROUP_STOP = re.compile(
    r"(?i)\bop(?:us|\.)|\bop\s?\d|componirt|komponiert|composed|compos[ée]e?\b|zugeeignet|zugceignet|gewidmet|dedicated|d[ée]di[ée]|"
    r"^\s*(?:pour|for|f[uü]r|fiir|per|para)\s+(?:le\s+|das\s+)?(?:piano|klavier|clavier|orgel|organ)|^\s*piano\s*(?:solo)?\W*$|"
    r"\b(?:abtheilung|abteilung|heft|band)\b|\bm(?:me|lle|onsieur|adame|iss)\b|\b(?:frau|herrn?|fr[äa]ulein|fr[äa]ul)\b"
)
_PERSON = re.compile(r"^(?:[A-ZÀ-Ý]\.\s*)+[A-ZÀ-Ý][\w'’-]+$")
_COUNT = re.compile(r"^\W*\d+\b")
_SECTION = re.compile(r"^[A-H]\.?\s+(?=[A-ZÀ-ÝÄÖÜ]{2})")


def _group_name(group: str | None) -> str | None:
    """The name of a group without its opus, count, dedication and date: "Kinderscenen. / Leichte Stiicke. / Opus 15." ->
    "Kinderscenen"; "Bunte / Blatter. / 14 Stücke. / Opus 99." -> "Bunte Blatter"; "16 / Opus 2." -> ``None``."""
    if not group:
        return None
    name: list[str] = []
    for segment in group.split("/"):
        segment = _squash(segment)
        if not segment or _letters(segment) < 2 and not name:
            continue
        stop = _GROUP_STOP.search(segment)
        if stop:
            before = segment[: stop.start()].strip(" ,.;:-(")
            if not name and _letters(before) >= 3 and not _PERSON.match(before):
                name.append(before)  # the name and the opus on one line: "Kinderszenen Op. 15"
            break
        if not name and _PERSON.match(segment):
            continue
        if name and _COUNT.match(segment):
            break
        if not name and re.fullmatch(r"[\d\W]+", segment):
            continue
        name.append(segment)
        if segment.endswith("."):
            break
    text = _squash(" ".join(name))
    if text and _is_caps(text):
        text = _SECTION.sub("", text)
    text = _nice(text)
    return text[:200] if _letters(text) >= 3 else None


def _group_opus(group: str | None) -> tuple[str | None, str | None]:
    """The opus and the catalogue number a group names ("Opus post. 142 - D 935")."""
    if not group:
        return None, None
    text = group.replace("/", " ")
    return _opus_of(text), _catalogue_of(text)


def genre_name(work: Any, derived: dict | None = None) -> tuple[str, str]:
    """``(genre, source)``: the genre of the skeleton (``derived``, a folder name of the library such as "Nocturnes"); when
    it is ``other`` and the work has a printed group, the name of the group without its opus ("Kinderszenen", source
    ``group``); else "Other", source ``none``."""
    derived = dict(derived if derived is not None else getattr(work, "derived", None) or {})
    genre = _squash(str(derived.get("genre") or ""))
    source = str(derived.get("genre_source") or "none")
    if genre and genre.lower() != "other":
        return genre[:200], source if source in _GENRE_SOURCES else "none"
    named = _group_name(getattr(work, "group", None))
    if named:
        return named, "group"
    return OTHER, "none"


# ---------------------------------------------------------------------------------------------------------------- title

_HAS_OPUS = re.compile(r"(?<![A-Za-z])op(?:us|\.)?\s*(?:post[a-z]*\.?\s*)?\d|(?<![A-Za-z])0p\.?\s*\d", re.I)
_HAS_NUMBER = re.compile(r"(?<![A-Za-z])(?:n[°º˚]|no\b|nr\b|nr\.|no\.)\s*\d|(?<![A-Za-z])n[°º˚]", re.I)


def _printed(work: Any, name: str) -> str | None:
    value = getattr(getattr(work, "printed", None), name, None)
    value = _squash(value) if isinstance(value, str) else None
    return value or None


def _printed_title(work: Any) -> str | None:
    title = _printed(work, "title")
    if not title:
        return None
    title = title.replace(" / ", " ").replace("/", " ")
    by = re.search(r"[\s,]+\bby\s+(.+)$", title, re.I)
    if by and _known_composer(by.group(1)):
        title = title[: by.start()]  # "Sonata , by Wolfgang Amadeus Mozart": the composer line was read with the title
    title = _nice(title)
    if title.startswith("(") and title.endswith(")") and title.count("(") == 1:
        return None  # "(Version d'après le manuscrit, publiée par E. Ganche)": a note on the edition, not a title
    return title if _letters(title) >= 3 else None


def _hint(file_hint: Any, name: str) -> Any:
    return getattr(file_hint, name, None) if file_hint is not None else None


def _contradicted(work: Any, file_hint: Any) -> bool:
    """Whether a file that names one work ("etude_op25_no5") says another genre than the printed title ("Leggiero"): on the
    corpus such a title is nearly always a tempo, a dedication or a bad reading, and the file name is the better source."""
    title = _printed_title(work)
    if title is None or not _hint(file_hint, "one_work"):
        return False
    from aitu_backend.skeleton.fields import genre_of  # noqa: PLC0415 - loads the skeleton package (and the OCR)

    genre = genre_of(str(_hint(file_hint, "genre") or "").replace("_", " "))
    return genre is not None and all(genre_of(word) != genre for word in re.split(r"[\W_]+", title) if word)


def _unsure_title(work: Any, file_hint: Any) -> bool:
    """Whether the user should look at the title: the print and the file name disagree, or nothing names the work whole (no
    printed title, and neither a file of one work nor a name with a number: "Album für die Jugend Op. 68", "Works 1, p. 152")."""
    if _contradicted(work, file_hint):
        return True
    if _printed_title(work) is not None or _hint(file_hint, "one_work"):
        return False
    named = _group_name(getattr(work, "group", None)) or _stem_title(str(_hint(file_hint, "stem") or "")).strip()
    return not (named and _resolved_numbers(work, file_hint)[1])


def _resolved_numbers(work: Any, file_hint: Any) -> tuple[str | None, str | None, str | None]:
    """``(opus, number, catalogue)`` of a work: from its print (the opus field, else the group), and the catalogue number
    from the file name too. The opus and the number of a file that names one work win over the print."""
    printed_opus = _printed(work, "opus")
    opus = _opus_of(printed_opus)
    catalogue = _catalogue_of(printed_opus)
    group_opus, group_catalogue = _group_opus(getattr(work, "group", None))
    opus = opus or group_opus
    catalogue = catalogue or group_catalogue
    number = _number_of(_printed(work, "number"))
    one_work = bool(_hint(file_hint, "one_work"))
    if one_work and _hint(file_hint, "opus"):
        # "scherzo_op54.pdf": the name of a file of one work says which work it is, the print often the number of the edition
        # ("Scherzo No. 4", a plate number), so the opus and the number (or no number) of the file name are the work's.
        digits = re.match(r"\d+[a-z]?", str(_hint(file_hint, "opus")))
        if digits:
            opus, number = (opus if opus and opus.endswith(f" {digits.group()}") else f"Op. {digits.group()}"), None
    elif one_work and _hint(file_hint, "catalogue"):
        number = None  # "mazurka_b140.pdf", printed "42": the number of the piece in that edition
    if one_work and _hint(file_hint, "number"):
        digits = re.match(r"\d+", str(_hint(file_hint, "number")))
        number = f"No. {int(digits.group())}" if digits else number
    if not catalogue and one_work and _hint(file_hint, "catalogue"):
        catalogue = re.sub(r"^([A-Za-z]+?)\.?\s*(?=\d)", lambda m: m.group(1) + ("" if m.group(1).upper() == "BWV" else ".") + " ",
                           _squash(str(_hint(file_hint, "catalogue"))))
    return opus, number, catalogue


def _stem_title(stem: str) -> str:
    """A file name as a title: "nocturne_op9_no2" -> "Nocturne Op. 9 No. 2"."""
    words: list[str] = []
    for word in re.split(r"[\s_]+|(?<=[a-z])-(?=[a-z])", stem):
        low = word.lower()
        found = re.fullmatch(r"(op|no|nr|bwv|k|kv|d|b)\.?(\d+[a-z]?)", low)
        if found:
            label = {"op": "Op.", "no": "No.", "nr": "No.", "bwv": "BWV", "k": "K.", "kv": "K.", "d": "D.", "b": "B."}[found.group(1)]
            words.append(f"{label} {found.group(2)}")
        elif word:
            words.append(word if word.isupper() else word[0].upper() + word[1:])
    return " ".join(words)


#: The genre folders of the section and the name of one piece of each: the standard first word of every title in it.
SINGULAR = {
    "Arabesques": "Arabesque", "Bagatelles": "Bagatelle", "Ballades": "Ballade", "Capriccios": "Capriccio", "Concertos": "Concerto",
    "Écossaises": "Écossaise", "Études": "Étude", "Fantasies": "Fantaisie", "Fugues": "Fugue", "German Dances": "German Dance",
    "Impromptus": "Impromptu", "Intermezzi": "Intermezzo", "Ländler": "Ländler", "Marches": "March", "Mazurkas": "Mazurka",
    "Minuets": "Minuet", "Moments musicaux": "Moment musical", "Nocturnes": "Nocturne", "Polonaises": "Polonaise",
    "Préludes": "Prélude", "Rhapsodies": "Rhapsody", "Romances": "Romance", "Rondos": "Rondo", "Scherzos": "Scherzo",
    "Sonatas": "Sonata", "Suites": "Suite", "Toccatas": "Toccata", "Variations": "Variations", "Waltzes": "Waltz",
}  # fmt: skip
#: How many pieces the print holds ("Trois Nocturnes", "13 Préludes"): about the book, not about the piece.
_COUNTS = set(
    "deux trois quatre cinq six sept huit neuf dix onze douze quinze seize vingt zwei drei vier funf sechs sieben acht neun zehn "
    "zwolf zwanzig two three four five seven eight nine ten twelve twenty due tre quattro cinque sei dodici dwa trzy cztery".split()
)
#: What may follow the genre word in a plain title: an opus, a number, a key, "bis".
_PLAIN_TAIL = re.compile(
    r"(?i)(?:op\.?|posth?\.?|no\.?|nr\.?|b\.?|k\.?|kv|d\.?|bwv|woo|anh\.?|bis|ter|in|[a-h](?:-?(?:flat|sharp)|is|es|s)?|flat|sharp|major|minor|dur|moll|"
    r"\d+[a-z]?\.?)"
)


def standard_title(title: str, genre: str) -> str:
    """A plain title of a genre folder in the standard of the folder, so that its titles read alike: "Trois Nocturnes Op. 9 No. 1"
    and "Nocturne Op. 9 No. 2" both start with "Nocturne", "Etudes" and "Etude" with "Étude", "Valse" with "Waltz". A title
    that says more than its genre ("Grande valse brillante", "Piano Concerto No. 7") is left for the title review
    (:mod:`aitu_backend.library.ontology`)."""
    singular = SINGULAR.get(genre)
    if singular is None:
        return title
    from aitu_backend.skeleton.fields import genre_of  # noqa: PLC0415 - loads the skeleton package (and the OCR)

    words = title.split()
    while words and (_plain(words[0]).strip(".") in _COUNTS or re.fullmatch(r"\d+\.?", words[0])):
        words.pop(0)
    size = next((n for n in (1, 2) if genre_of(" ".join(words[:n])) == genre), 0) if words else 0
    if not size or not all(_PLAIN_TAIL.fullmatch(word.strip(",()")) for word in words[size:]):
        return title
    return " ".join([singular, *words[size:]])


def display_title(work: Work, file_hint: FileHint | None = None) -> str:
    """The title a work's project gets: :func:`_own_title` in the standard of its genre folder (:func:`standard_title`)."""
    return standard_title(_own_title(work, file_hint), genre_name(work)[0])[:TITLE_LIMIT]


def _own_title(work: Work, file_hint: FileHint | None = None) -> str:
    """The title of a work by itself: the printed title (an all-capitals title in title case, other text untouched), then
    its opus and number when the title does not already hold them ("Impromptu Op. 29", "Nocturne Op. 9 No. 2"); a work with
    no opus gets its catalogue number instead ("Mazurka B. 16 No. 2", "Sonata K. 457"). No printed title: the group's name
    plus the same; else the file name when it names one work (also when that name contradicts the printed title), else the file name and the page of the book. At most 300
    characters, " / " line breaks become spaces. Nothing is invented: a work with nothing to name it is "Untitled work"."""
    opus, number, catalogue = _resolved_numbers(work, file_hint)
    contradicted = _contradicted(work, file_hint)
    base = None if contradicted else _printed_title(work)
    if base is None and not contradicted:
        base = _group_name(getattr(work, "group", None))
    if base is None:
        stem = _stem_title(str(_hint(file_hint, "stem") or "")).strip()
        if stem and _hint(file_hint, "one_work"):
            return stem[:TITLE_LIMIT]  # the name already has its opus and number
        base = stem or "Untitled work"
        if not (opus or number or catalogue):  # a book names none of its works: its page does
            page = getattr(getattr(work, "start", None), "page", None)
            return (f"{base}, p. {page}" if page else base)[:TITLE_LIMIT]
    extra: list[str] = []
    if opus and not _HAS_OPUS.search(base):
        extra.append(opus)
    elif not opus and catalogue and _catalogue_of(base) is None:
        extra.append(catalogue)
    if number and not _HAS_NUMBER.search(base):
        extra.append(number)
    text = _squash(" ".join([base, *extra]))
    return text[:TITLE_LIMIT].rstrip()


# ----------------------------------------------------------------------------------------------------------- the fields


@dataclass(frozen=True)
class Fields:
    """What the catalog says about a work, worked out from its skeleton."""

    composer: str
    composer_source: str
    genre: str
    genre_source: str
    opus: str | None
    number: str | None
    musical_key: str | None
    catalogue: str | None
    review: bool


def _derived(work: Any, file_hint: Any, source_pdf: str | Path) -> dict:
    """``work.derived``, completed by the skeleton's own rule when the work came without it (an old skeleton file)."""
    derived = dict(getattr(work, "derived", None) or {})
    if "genre" in derived and "composer" in derived:
        return derived
    from aitu_backend.skeleton.fields import derived_fields  # noqa: PLC0415 - loads the skeleton package (and the OCR)

    text = str(source_pdf).replace("\\", "/")
    folder = "" if text.startswith("/") else str(PurePosixPath(text).parent)
    computed, _ = derived_fields(work, file_hint, folder)
    return {**computed, **derived}


def fields_of(work: Any, file_hint: Any, source_pdf: str | Path) -> Fields:
    derived = _derived(work, file_hint, source_pdf)
    composer = composer_name(derived.get("composer"))
    source = str(derived.get("composer_source") or "printed")
    if composer is None and _printed(work, "composer"):
        composer, source = composer_name(_printed(work, "composer")), "printed"
    if composer is None:
        composer, source = UNKNOWN_COMPOSER, "none"
    elif source not in ("folder", "printed"):
        source = "printed"
    genre, genre_source = genre_name(work, derived)
    opus, number, catalogue = _resolved_numbers(work, file_hint)
    review = bool(getattr(work, "review", False)) or _unsure_title(work, file_hint)
    return Fields(composer, source, genre, genre_source, opus, number, _key_of(_printed(work, "key")), catalogue, review)


def _movements(work: Any) -> list[dict]:
    return [
        {
            "index": part.index,
            "kind": part.kind,
            "heading": part.heading,
            "page": part.start.page,
            "linea": part.start.linea,
        }
        for part in getattr(work, "parts", None) or []
    ]


def _printed_json(work: Any) -> dict:
    printed = getattr(work, "printed", None)
    return {"printed": printed.to_json() if printed is not None else {}, "group": getattr(work, "group", None)}


# ------------------------------------------------------------------------------------------------------------- filing

_COLUMN = {"composer": "composer", "genre": "genre", "opus": "opus", "number": "number", "musicalKey": "musical_key", "catalogue": "catalogue"}


def file_work(
    project_id: str,
    work: Work,
    source_pdf: str | Path,
    file_hint: FileHint | None = None,
    *,
    source_sha1: str | None = None,
) -> int:
    """File a project as a work of the classical section, or file it again; returns the id of its row.

    Idempotent: a second call with the same arguments changes nothing, and a field the user changed (``edited``) is never
    overwritten. The owner is read from the project row, so it works in a worker thread outside a request. ``source_pdf``
    is stored as given and never opened. Raises ``LookupError`` for an unknown project and ``ValueError`` for a project
    that is not in the vault layer."""
    found = fields_of(work, file_hint, source_pdf)
    pdf = str(source_pdf)[:500]
    sha1 = source_sha1[:40] if source_sha1 else None
    for attempt in (1, 2):
        try:
            with session() as db:
                project = db.get(Project, project_id)
                if project is None:
                    raise LookupError(f"No project with id '{project_id}'")
                if project.layer != "vault":
                    raise ValueError(f"The project {project_id} is not in the Personal Vault")
                row = db.scalar(select(ClassicalWork).where(ClassicalWork.project_id == project_id))
                made = row is None
                if row is None:
                    row = ClassicalWork(project_id=project_id, owner_id=project.owner_id, edited=[])
                    db.add(row)
                row.owner_id = project.owner_id
                kept = set(row.edited or [])
                if NAMED in kept:
                    kept |= {*EDITABLE, REVIEWED}
                    found = replace(found, review=bool(row.review))
                if "composer" not in kept:
                    row.composer, row.composer_source = found.composer, found.composer_source
                if "genre" not in kept:
                    row.genre, row.genre_source = found.genre, found.genre_source
                for wire, column in _COLUMN.items():
                    if wire in ("composer", "genre") or wire in kept:
                        continue
                    setattr(row, column, getattr(found, column))
                row.printed = _printed_json(work)
                row.movements = _movements(work)
                row.source_pdf = pdf
                if sha1 is not None or made:
                    row.source_sha1 = sha1
                row.first_page, row.first_linea = work.start.page, work.start.linea
                row.last_page, row.last_linea = work.end.page, work.end.linea
                row.review = found.review and (REVIEWED not in kept or NAMED in kept)
                row.updated_at = utc_now()
                db.flush()
                return row.id
        except IntegrityError:
            if attempt == 2:  # two filings of the same project at once: the second finds the row of the first
                raise
    raise AssertionError("unreachable")  # pragma: no cover


# ---------------------------------------------------------------------------------------------------------------- order


def _first_int(text: str | None) -> int | None:
    found = re.search(r"\d+", text or "")
    return int(found.group()) if found else None


def _opus_key(opus: str | None) -> tuple[int, int, str]:
    """Numbered opuses first ("Op. 9" before "Op. 10"), then "posth.", then the works with none."""
    if not opus:
        return (2, 0, "")
    number = _first_int(opus)
    suffix = re.sub(r"^.*?\d+", "", opus).strip().lower()
    if re.search(r"post", opus, re.I):
        return (1, number or 0, suffix)
    return (0, number or 0, suffix)


def _name_key(name: str) -> str:
    return _plain(rows.same(name))


def _sort_key(entry: "Entry") -> tuple:
    row = entry.row
    return (
        row.composer == UNKNOWN_COMPOSER,
        _name_key(row.composer),
        row.genre == OTHER,
        _name_key(row.genre),
        _opus_key(row.opus),
        # no opus: the catalogue number is in its place ("L. 117 No. 12" before "L. 123 No. 1"), the works with none last
        (_first_int(row.catalogue) or 1 << 30) if not row.opus and row.catalogue else (1 << 31 if not row.opus else 0),
        _first_int(row.number) if _first_int(row.number) is not None else 1 << 30,
        _first_int(row.catalogue) if _first_int(row.catalogue) is not None else 1 << 30,
        row.source_pdf,
        row.first_page,
        row.first_linea,
        _name_key(entry.title),
        row.project_id,
    )


@dataclass(frozen=True)
class Entry:
    """One row of the section: the catalog row, the title of its project, and the id of its first part."""

    row: ClassicalWork
    title: str
    part_id: str | None


def filed_ids(db: Any, project_ids: list[str]) -> set[str]:
    """Of these projects, the ones filed as classical works (one query)."""
    found: set[str] = set()
    for start in range(0, len(project_ids), 500):
        chunk = project_ids[start : start + 500]
        found.update(db.scalars(select(ClassicalWork.project_id).where(ClassicalWork.project_id.in_(chunk))))
    return found


def _entries(owner: int, project_id: str | None = None) -> list[Entry]:
    with session() as db:
        wanted = [ClassicalWork.owner_id == owner]
        if project_id is not None:
            wanted.append(ClassicalWork.project_id == project_id)
        found = list(
            db.execute(
                select(ClassicalWork, Project.title)
                .join(Project, Project.id == ClassicalWork.project_id)
                .where(*wanted)
            )
        )
        first: dict[str, str] = {}
        for project_id_, part_id in db.execute(
            select(Part.project_id, Part.id)
            .join(ClassicalWork, ClassicalWork.project_id == Part.project_id)
            .where(*wanted)
            .order_by(Part.position)
        ):
            first.setdefault(project_id_, part_id)
        for row, _title in found:
            db.expunge(row)
    entries = [Entry(row, title, first.get(row.project_id)) for row, title in found]
    entries.sort(key=_sort_key)
    return entries


def works_of(owner: int) -> list[Entry]:
    """Every work of a user, in the order of the page: composers and genres by name ("Unknown composer" and "Other" last),
    then by opus number, number, catalogue number, source file and first page."""
    return _entries(owner)


#: A file name with the opus or the catalogue number of its work: "Chopin/waltzes/waltz_op18.pdf".
_OF_ONE_WORK = re.compile(r"(?i)[^/]*_(?:op|b|bwv|k|d)\d+[^/]*$")
_TITLE_JUNK = re.compile(r"[\W_]+")


def title_key(title: str) -> str:
    """A title as it sounds: no capitals, accents or marks, the numbers without zeros. Two works of a composer never share it."""
    return " ".join(str(int(w)) if w.isdecimal() else w for w in _TITLE_JUNK.split(_plain(title)) if w)


def _work_ids(row: ClassicalWork) -> tuple[str, str] | None:
    """What names the work in every book: its opus and number, else its catalogue number."""
    name = row.opus or row.catalogue
    return (title_key(name), title_key(row.number or "")) if name else None


def groups_of(entries: list[Entry]) -> list[list[Entry]]:
    """The entries by work: the same work read from several books is one group, the copy to show first.

    Two rows are one work when their titles sound the same, or when their opus and number (or catalogue number) are the same and
    they come from different books; inside one book the same number under two names is a misread number, so both stay. The copy
    to show has a sheet, then comes from a file of its own, then is sure, then is the longest."""
    from aitu_backend.library import opening  # noqa: PLC0415 - it imports the sheet code

    above = list(range(len(entries)))

    def root(i: int) -> int:
        while above[i] != i:
            i = above[i]
        return i

    by_title: dict[tuple[str, str], int] = {}
    by_ids: dict[tuple[str, tuple[str, str]], list[int]] = {}
    for i, entry in enumerate(entries):
        composer = entry.row.composer
        first = by_title.setdefault((composer, title_key(entry.title)), i)
        if first != i:
            above[root(i)] = root(first)
        ids = _work_ids(entry.row)
        if ids is None:
            continue
        same = by_ids.setdefault((composer, ids), [])
        for other in same:
            if root(other) == root(i):
                break
            books = {entries[k].row.source_pdf for k in same if root(k) == root(other)}
            if entry.row.source_pdf not in books:
                above[root(i)] = root(other)
                break
        same.append(i)
    groups: dict[int, list[Entry]] = {}
    for i, entry in enumerate(entries):
        groups.setdefault(root(i), []).append(entry)
    several = [entry for group in groups.values() if len(group) > 1 for entry in group]
    sheets = opening.versions([(entry.row.owner_id, entry.row.project_id, entry.part_id) for entry in several])
    files: dict[str, int] = {}
    for entry in entries:
        files[entry.row.source_pdf] = files.get(entry.row.source_pdf, 0) + 1

    def rank(entry: Entry) -> tuple[bool, bool, bool, int, int]:
        row = entry.row
        return (
            not sheets.get(row.project_id), files[row.source_pdf] > 1 or not _OF_ONE_WORK.search(row.source_pdf), bool(row.review), row.first_page - row.last_page, row.id,
        )  # fmt: skip

    return [sorted(group, key=rank) for group in groups.values()]


def shown_of(owner: int) -> list[Entry]:
    """The works of the page, each once (:func:`groups_of`), in the order of :func:`works_of`."""
    shown = [group[0] for group in groups_of(works_of(owner))]
    shown.sort(key=_sort_key)
    return shown


def hidden_ids(owner: int) -> set[str]:
    """The projects that are another copy of a work of the page."""
    return {entry.row.project_id for group in groups_of(works_of(owner)) for entry in group[1:]}


def copies_of(owner: int, project_id: str) -> list[str]:
    """The projects of the same work, the asked one first."""
    for group in groups_of(works_of(owner)):
        ids = [entry.row.project_id for entry in group]
        if project_id in ids:
            return [project_id, *(one for one in ids if one != project_id)]
    return [project_id]


def entry_of(owner: int, project_id: str) -> Entry | None:
    """The row of one project of the owner, or ``None``."""
    found = _entries(owner, project_id)
    return found[0] if found else None


# --------------------------------------------------------------------------------------------------------------- edit


def edit(owner: int, project_id: str, changes: dict[str, str | None]) -> Entry:
    """**Edit details**: ``changes`` has the fields to set, by their wire names (``title``, ``composer``, ``genre``, ``opus``,
    ``number``, ``musicalKey``, ``catalogue``); an empty optional field clears it. A changed field goes in ``edited`` and a
    changed composer or genre gets the source ``user``; ``review`` becomes false on any save, also with no change. The
    title goes to the project. Raises :class:`~aitu_backend.library.rows.NotFound` for a project that is not a work of the
    owner and ``ValueError`` for an empty title, composer or genre."""
    from aitu_backend.storage import bundle  # noqa: PLC0415 - kept out of the import of this module

    clean: dict[str, str | None] = {}
    for name, value in changes.items():
        if name not in EDITABLE:
            raise ValueError(f"No field {name!r} to change")
        text = _squash(value) if value is not None else ""
        if name in ("title", "composer", "genre") and not text:
            raise ValueError(f"The {name} cannot be empty")
        clean[name] = text or None
    with session() as db:
        project = db.get(Project, project_id)
        row = db.scalar(select(ClassicalWork).where(ClassicalWork.project_id == project_id))
        if project is None or row is None or row.owner_id != owner or project.owner_id != owner:
            raise rows.NotFound(f"No classical work with id '{project_id}'")
        edited = list(row.edited or [])
        title = clean.get("title")
        if title is not None and title != project.title and "title" not in edited:
            edited.append("title")
        for name in ("composer", "genre"):  # the composer first: the genres looked at are those of the composer asked for
            value = clean.get(name)
            if value is not None and value != getattr(row, name):
                within = None if name == "composer" else clean.get("composer") or row.composer
                clean[name] = _existing_spelling(db, owner, value, composer=within, leave="")
        for name, value in clean.items():
            if name == "title":
                continue
            column = _COLUMN[name]
            if getattr(row, column) != value:
                setattr(row, column, value)
                if name in ("composer", "genre"):
                    setattr(row, f"{column}_source", "user")
                if name not in edited:
                    edited.append(name)
        if REVIEWED not in edited:
            edited.append(REVIEWED)
        row.edited = edited
        row.review = False
        row.updated_at = utc_now()
        old_title = project.title
    if title is not None and title != old_title:
        with bundle.project_lock(project_id):
            project_file = bundle.read_project(project_id)
            bundle.write_project(project_file.model_copy(update={"title": title}))
    entry = entry_of(owner, project_id)
    if entry is None:  # pragma: no cover - deleted while saving
        raise rows.NotFound(f"No classical work with id '{project_id}'")
    return entry


def _existing_spelling(db: Any, owner: int, name: str, *, composer: str | None, leave: str) -> str:
    """The folder of that name the owner already has, in other capitals or not ("nocturnes" -> "Nocturnes"), so that one folder
    never becomes two; else the name. ``composer``: the genres of that composer (``None``: the composers); ``leave``: the
    folder being renamed, whose own capitals may change."""
    column = ClassicalWork.composer if composer is None else ClassicalWork.genre
    asked = select(column).distinct().where(ClassicalWork.owner_id == owner)
    if composer is not None:
        asked = asked.where(ClassicalWork.composer == composer)
    known = sorted(value for value in db.scalars(asked) if value != leave)
    if name in known:
        return name
    return next((value for value in known if value.casefold() == name.casefold()), name)


def rename(owner: int, composer: str, genre: str | None, name: str) -> int:
    """**Rename** of a folder of the tree: a composer (``genre`` is ``None``) or one genre of a composer, for all its works at
    once; a name that exists joins the two. It counts as the user's edit of that field on each work (a second filing keeps
    it), and leaves the review mark, which is about the title. Returns how many works it changed. Raises ``ValueError`` for
    an empty name and :class:`~aitu_backend.library.rows.NotFound` when the owner has no such folder."""
    text = _squash(name)
    if not text:
        raise ValueError("The name cannot be empty")
    field = "composer" if genre is None else "genre"
    wanted = [ClassicalWork.owner_id == owner, ClassicalWork.composer == composer]
    if genre is not None:
        wanted.append(ClassicalWork.genre == genre)
    with session() as db:
        found = list(db.scalars(select(ClassicalWork).where(*wanted)))
        if not found:
            raise rows.NotFound(f"No {field} named '{composer if genre is None else genre}'")
        old = composer if genre is None else genre
        text = _existing_spelling(db, owner, text, composer=None if genre is None else composer, leave=old)
        if text == old:
            return 0
        for row in found:
            setattr(row, field, text)
            setattr(row, f"{field}_source", "user")
            if field not in (row.edited or []):
                row.edited = [*(row.edited or []), field]
            row.updated_at = utc_now()
        return len(found)
