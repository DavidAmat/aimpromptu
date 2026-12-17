"""The ontology of the classical music section (implementation 09, Phase 6b): which work each piece is, whatever the book says.

The user's rule (2026-12-16): the section lists **works**, not scans. A work has one title, the same whatever books it was read from;
no two titles of a composer sound the same; the count of pieces of a book ("Trois Nocturnes") is never in a title.

What each side does:

* **the model** (DeepSeek through :class:`~aitu_backend.skeleton.structure_reader.OpenCodeReader`: the user's subscription, no tools) says
  which work each piece is, from its print, its place in the book and what is known of the composer: folder, opus, number inside the
  opus, catalogue number, proper name. It never writes a title;
* **this module** checks each value and **composes the title** (:func:`compose`), so every title of a folder has one form: "Nocturne
  Op. 9 No. 1", "Waltz Op. 18, Grande valse brillante", "Träumerei Op. 15 No. 7". The numbers of a file that holds one work
  (``nocturne_op9_no1.pdf``) win over the model;
* :func:`classical.groups_of` shows each work once. :func:`faults` is the check of the user's rules on the result.

Each piece is asked twice, apart (:func:`_agreed`): a number that is not printed stays only when both answers give it. One request holds up to :data:`CHUNK` pieces of one book (the files of one work together), because the order of a book says a lot. It
runs after a whole ingestion, not after each PDF, and a file of a work that is already named takes its names without a request. A field the user edited is never changed, and a piece already named is not asked again.

``python -m aitu_backend.library.ontology [--composer Chopin] [--again] [--apply]``
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from aitu_backend.library import classical
from aitu_backend.library.classical import NAMED, OTHER, SINGULAR, Entry, _plain, title_key

__all__ = ["Named", "Review", "apply", "chunks", "compose", "faults", "read_answer", "review"]

#: The most pieces of one request, and the requests at once.
CHUNK = 36
AT_ONCE = 4

PROMPT = """You are a music librarian. The pieces below were read by a machine from printed piano music of {composer}. Say WHICH WORK each piece is, in the
standard catalogue of the composer. The same work may appear in several books: give it the same identity every time, whatever the book prints.

The text was read from old prints: letters and numbers may be misread ("No. 1" for "No. 7", "fiir" for "für"), a "title" may be a tempo, a dedication or the
name of the whole set, and a "number" may be the number of the piece in that book and not in its opus. The pieces are in the order of the book, so
their neighbours help: pieces 1 to 24 of a book of Préludes Op. 28 are No. 1 to No. 24. Use what you know of the composer's works.
"opening notes", when given, are the first notes of the right hand as the machine read them (pitch:figure) and the key signature: the surest evidence of which
work it is. A piece printed only as "SONATA IX." is the ninth of that edition, and editions differ: without its notes, say "sure": false and give no number.

For every piece give:
- "folder": the genre, exactly one of: {folders}.
  Or the name of the set, when the work is a set of character pieces with their own names (Kinderszenen, Waldszenen, Album für die Jugend, Carnaval,
  Children's Corner, Estampes...) or a suite with its own name (Suite bergamasque, Pour le piano): its usual name in its own language, rightly spelled, with
  no opus and no count. A set of one genre (four Impromptus, 36 waltzes) goes in the genre.
  "{other}" only when nothing fits (Berceuse, Barcarolle, Boléro, Tarentelle...).
- "opus": "Op. 9", "Op. 10", "Op. posth. 142", or null. Only the real opus of the work.
- "number": the number INSIDE that opus or catalogue entry (an integer), or null when the opus is one single work. Never the number of the piece in the book,
  never "Sonata No. 8" or "Impromptu No. 2" (the order inside the genre) when there is an opus or a catalogue number.
- "catalogue": the standard catalogue number when the work has no opus, or is better known by it: "K. 331", "D. 899", "B. 49", "WoO 80", "L. 117", "S. 541", "BWV 846"; or null.
- "name": the proper name of this piece, or null. Right spelling and capitals in its own language ("Grande valse brillante", "Träumerei", "La fille aux cheveux
  de lin"). Never the genre itself, never the count of pieces ("Trois Nocturnes"), never a tempo, a dedication, an editor, an opus or a number. In a set and in
  "{other}" it is required; in a set, a heading such as "Walzer", "Marsch", "Scherzo" or "Canon" is the name of the piece. Null only for a piece of a set that has none.
- "sure": false when you are not certain which work it is. Do not guess a number: give null and "sure": false.

When two different pieces of one book would get the same identity, one of them is wrong: use the order of the book to correct it. Only when the print has no
opus, no number and no name and you cannot know the work, put in "name" what tells it from the others (its key, "in C minor", or its tempo) with "sure": false.

PIECES (JSON): {data}

Answer with ONE JSON object and nothing else, with every id exactly once:
{{"works": [{{"id": 1, "folder": "Nocturnes", "opus": "Op. 9", "number": 1, "catalogue": null, "name": null, "sure": true}}]}}"""


class Reader(Protocol):
    def ask(self, prompt: str) -> str: ...


@dataclass
class Named:
    """One piece named: what goes in its row, and its title."""

    project_id: str
    before: str
    title: str
    folder: str
    opus: str | None
    number: str | None
    catalogue: str | None
    name: str | None
    sure: bool
    #: What the model said against the row: "Op. 15 No. 1 -> Op. 15 No. 7".
    renumbered: str | None = None


@dataclass
class Review:
    composer: str
    named: list[Named] = field(default_factory=list)
    #: ``(title now, why)``: the pieces left as they are, marked to check.
    refused: list[tuple[str, str]] = field(default_factory=list)
    #: The requests that gave nothing usable.
    failed: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------------------------ the title

_OPUS = re.compile(r"Op\. (?:posth\. )?\d{1,3}[a-z]?")
_CATALOGUE = re.compile(r"(?:K\. (?:Anh\. )?|D\. |B\. |L\. |S\. |BWV |WoO |Hob\. [IVX]+:|RV |CD |TN |KK )\d{1,4}[A-Za-z]{0,2}(?:/\d+)?(?: No\. \d+)?")
#: The words that go on from the genre with no comma: "Variations Op. 2 on ...", "Rondo Op. 5 à la mazur", "Mazurka in A minor".
_JOINS = {"in", "on", "sur", "uber", "a", "en", "pour", "fur", "for"}
_IN_NAME = re.compile(r"(?i)\b(?:op\.?\s*\d|opus|no\.?\s*\d|nr\.?\s*\d|bwv\s*\d|woo\s*\d)")


def compose(folder: str, opus: str | None, number: str | None, catalogue: str | None, name: str | None) -> str:
    """The one form of a title. A genre folder: the genre, the opus (else the catalogue number), the number, then the proper name
    after a comma. A set or "Other": the name, then the opus and the number."""
    numbers = [one for one in (opus or catalogue, number) if one]
    genre = SINGULAR.get(folder)
    if genre is None:
        return " ".join([name or folder, *numbers])
    title = " ".join([genre, *numbers])
    if not name or title_key(name) in (title_key(genre), title_key(folder)):
        return title
    words = name.split()
    if title_key(words[0]).rstrip("s") == title_key(genre).rstrip("s") and _plain(words[1]) in _JOINS:
        name = " ".join(words[1:])  # "Variations on ...": the genre is not said twice
    first = name.split()[0]  # "in A minor", "sur un air"; but "Pour les tierces" is a name
    return f"{title} {name}" if first.islower() and _plain(first) in _JOINS else f"{title}, {name}"


def _clean_name(value: Any, folder: str) -> str | None:
    if not isinstance(value, str):
        return None
    name = classical._nice(classical._squash(value)).strip(" ,;")
    words = name.split()
    if words and (classical._plain(words[0]) in classical._COUNTS or words[0].isdigit()):
        if folder in SINGULAR:
            return None  # "Trois Nocturnes": the print counts its pieces
        if folder == OTHER and len(words) > 1:
            words = words[1:]  # "Drei Klavierstücke"
            name = " ".join(words)
    if classical._letters(name) < 3 or len(name) > 120 or _IN_NAME.search(name):
        return None
    singular = SINGULAR.get(folder)
    if singular:
        # the genre again, in another language or with its key: "Arabeske", "Walzer in As"
        plain = classical.standard_title(name, folder)
        alike = len(words) == 1 and difflib.SequenceMatcher(None, title_key(name), title_key(singular)).ratio() > 0.8
        if alike or (plain.startswith(singular) and (plain != name or name == singular)):
            return None
    return name


def _only_an_ordinal(row: Any) -> bool:
    """The print names the piece only by its genre and its place in the book ("SONATA IX."): no opus, catalogue number, key, name or
    heading line that would tell the work."""
    stored = row.printed or {}
    printed = stored.get("printed") or {}
    if row.opus or row.catalogue or not row.number or any(printed.get(x) for x in ("opus", "key", "other")):
        return False
    subtitle = printed.get("subtitle") or ""
    if classical._letters(subtitle) >= 4 and not re.match(r"(?i)abbrev|abk", subtitle):
        return False
    title = classical.standard_title(classical._nice(printed.get("title") or ""), row.genre)
    return row.genre in SINGULAR and title.startswith(SINGULAR[row.genre]) and len(title.split()) <= 2


def _only_a_genre(row: Any) -> bool:
    """The print says only a genre ("NOCTURNE"), with no number, key, set or other line: the answer is the model's memory alone."""
    stored = row.printed or {}
    printed = stored.get("printed") or {}
    if row.opus or row.catalogue or row.number or stored.get("group") or any(printed.get(x) for x in ("subtitle", "opus", "number", "key", "other")):
        return False
    title = classical.standard_title(classical._nice(printed.get("title") or ""), row.genre)
    return row.genre in SINGULAR and title == SINGULAR[row.genre]


def _sheet_of(entry: Entry) -> str | None:
    """The opening of the piece as it was read, for the request: the key signature and the first notes of the right hand ("key: 3
    flats; G4:4 C5:8. D5:16 Eb5:8. ..."). ``None`` when the piece has no sheet."""
    from aitu_backend.storage import paths  # noqa: PLC0415

    if entry.part_id is None:
        return None
    path = paths.layer_dir(entry.row.owner_id, "vault") / entry.row.project_id / "parts" / entry.part_id / "sheet.f1"
    try:
        with path.open(encoding="utf-8") as handle:
            text = handle.read(12_000)
    except OSError:
        return None
    key = re.search(r"(?m)^key=(\d*)([#b]?)", text)
    notes = re.findall(r"R: ([A-G][^ ]*:[\d.]+)", text)[:24]
    if not notes:
        return None
    signs = f"{key.group(1) or 0} {'flats' if key.group(2) == 'b' else 'sharps'}" if key else "?"
    return f"key signature: {signs}; right hand: {' '.join(notes)}"


class _PrintedOf:
    """The stored print of a row, read as a ``Work`` (``.printed.title``)."""

    def __init__(self, row: Any) -> None:
        from types import SimpleNamespace  # noqa: PLC0415

        self.printed = SimpleNamespace(**{"title": None, **((row.printed or {}).get("printed") or {})})


def _check(one: dict[str, Any], entry: Entry, own_file: bool) -> Named | str:
    """The values of one answer checked; or why they are refused."""
    row = entry.row
    folder = classical._squash(str(one.get("folder") or ""))
    if folder not in SINGULAR and folder != OTHER:
        if not 3 <= len(folder) <= 60 or re.search(r"\d", folder):
            return f"no such folder: {folder!r}"
    opus, catalogue, number = one.get("opus"), one.get("catalogue"), one.get("number")
    if opus is not None and not (isinstance(opus, str) and _OPUS.fullmatch(opus)):
        return f"not an opus: {opus!r}"
    if catalogue is not None and not (isinstance(catalogue, str) and _CATALOGUE.fullmatch(catalogue)):
        catalogue = None
    if number is not None and not (isinstance(number, int) and 0 < number <= 200):
        return f"not a number: {number!r}"
    numbered = f"No. {number}" if number else None
    if own_file:  # nocturne_op9_no1.pdf
        opus, numbered, catalogue = _file_ids(entry, catalogue)
    name = _clean_name(one.get("name"), folder)
    if name is None and folder == OTHER and (opus or catalogue):  # "Andante in C", D. 29: the heading is all the name it has
        name = _clean_name(classical._printed_title(_PrintedOf(row)), folder)
        if name and title_key(name.split()[0]) in {title_key(genre) for genre in SINGULAR.values()}:
            name = None  # "Nocturne" under "Other": the folder is wrong
    if name is None and (folder == OTHER or (folder not in SINGULAR and not (opus or catalogue))):
        return "no name"
    sure = one.get("sure") is not False
    if not own_file and (opus or catalogue) and _only_an_ordinal(row):
        # "SONATA IX." is the ninth of that edition: no print says which work it is, and the model's memory of an edition's order
        # fails as a whole (19 sonatas of Mozart, two equal answers, all wrong). With its opening notes the answer has a ground, but
        # the user looks at it; without them the number of the book stays.
        if not _sheet_of(entry):
            opus, catalogue, numbered, name = None, None, row.number, None
        sure = False
    if not own_file and (opus or catalogue) and _only_a_genre(row):
        sure = False  # a posthumous nocturne in C minor was answered as "Op. 55 No. 2", twice
    was = " ".join(x for x in (row.opus or row.catalogue, row.number) if x)
    now = " ".join(x for x in (opus or catalogue, numbered) if x)
    return Named(
        row.project_id, entry.title, compose(folder, opus, numbered, catalogue, name)[: classical.TITLE_LIMIT], folder, opus, numbered,
        catalogue, name, sure, f"{was or '-'} -> {now or '-'}" if was != now else None,
    )  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------- the requests


def _own_file(entry: Entry) -> bool:
    """The file name names this one work by its opus or catalogue number ("nocturne_op9_no1.pdf"; not "piano_concerto_no2.pdf")."""
    from aitu_backend.skeleton.model import parse_file_hint  # noqa: PLC0415 - loads the skeleton package

    hint = parse_file_hint(entry.row.source_pdf)
    return bool(hint.one_work and (hint.opus or hint.catalogue))


def _file_ids(entry: Entry, catalogue: str | None) -> tuple[str | None, str | None, str | None]:
    """The opus, number and catalogue number of a file that names its one work."""
    from aitu_backend.skeleton.model import Printed, Work, parse_file_hint  # noqa: PLC0415

    row = entry.row
    bare = Work(1, None, None, printed=Printed(opus=row.opus))  # type: ignore[arg-type] - the opus of the print for "Op. posth."
    opus, number, named = classical._resolved_numbers(bare, parse_file_hint(row.source_pdf))
    return opus, number, named or catalogue


def chunks(entries: list[Entry]) -> list[list[Entry]]:
    """The pieces of each request: a book in its order, in parts of :data:`CHUNK`; the files of one work together."""
    books: dict[str, list[Entry]] = {}
    for entry in entries:
        books.setdefault(entry.row.source_pdf, []).append(entry)
    singles = sorted((book[0] for book in books.values() if len(book) == 1), key=lambda e: classical._name_key(e.row.source_pdf))
    out = []
    for book in [*(book for book in books.values() if len(book) > 1), singles]:
        book = book if book is singles else sorted(book, key=lambda e: (e.row.first_page, e.row.first_linea))
        parts = max(1, -(-len(book) // CHUNK))
        size = -(-len(book) // parts) if book else 1
        out += [book[i : i + size] for i in range(0, len(book), size)]
    return out


def prompt_for(entries: list[Entry]) -> str:
    pieces = []
    for number, entry in enumerate(entries, start=1):
        row = entry.row
        stored = row.printed or {}
        printed = stored.get("printed") or {}
        one: dict[str, Any] = {"id": number, "file": row.source_pdf.split("/", 1)[-1], "pages": f"{row.first_page}-{row.last_page}"}
        for name, value in (
            ("printed title", printed.get("title")),
            ("printed subtitle", (printed.get("subtitle") or "")[:100]),
            ("printed opus", printed.get("opus")),
            ("printed number", printed.get("number")),
            ("printed key", printed.get("key")),
            ("heading of its set", (stored.get("group") or "")[:100]),
            ("other lines", " / ".join(printed.get("other") or [])[:160]),
            ("parts", len(row.movements) if row.movements and len(row.movements) > 1 else None),
            ("read as", " ".join(x for x in (row.opus, row.number, row.catalogue) if x)),
            ("folder now", row.genre),
            ("opening notes", _sheet_of(entry)),
        ):
            if value:
                one[name] = value
        pieces.append(one)
    return PROMPT.format(
        composer=entries[0].row.composer, folders=", ".join(SINGULAR), other=OTHER, data=json.dumps(pieces, ensure_ascii=False)
    )


def read_answer(text: str, entries: list[Entry]) -> tuple[list[Named], list[tuple[str, str]]]:
    """``(named, refused)`` of one answer. Raises ``ValueError`` when it is not the JSON asked for, or leaves pieces out."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object")
    answer = json.loads(text[start : end + 1])
    works = answer.get("works") if isinstance(answer, dict) else None
    by_id = {one["id"]: one for one in works or [] if isinstance(one, dict) and isinstance(one.get("id"), int)}
    missing = [n for n in range(1, len(entries) + 1) if n not in by_id]
    if missing:
        raise ValueError(f"ids missing: {missing[:10]}")
    named: list[Named] = []
    refused: list[tuple[str, str]] = []
    for number, entry in enumerate(entries, start=1):
        found = _check(by_id[number], entry, _own_file(entry))
        if isinstance(found, str):
            refused.append((entry.title, found))
        else:
            named.append(found)
    return named, refused


def _agreed(first: Named, second: Named | None, entry: Entry) -> Named:
    """Two answers asked apart. A number that is not in the print comes from the model's memory, and memory fails now and then: it
    stays only when both answers give it. Where they differ, the print's own value stays, else none, and the piece is to check."""
    if second is None:
        return first
    row = entry.row
    for wire in ("opus", "number", "catalogue"):
        one, two, was = getattr(first, wire), getattr(second, wire), getattr(row, wire)
        if one == two:
            continue
        if wire == "catalogue" and first.opus and first.opus == second.opus:
            setattr(first, wire, was)  # beside an opus the catalogue number is only extra
            continue
        setattr(first, wire, was if was in (one, two) else None)
        first.sure = False
    if not (first.opus or first.catalogue) and (second.opus or second.catalogue or first.number):
        first.number = first.number if first.number == row.number else None
    first.sure = first.sure and second.sure
    return first


def review(owner: int, composer: str, make_reader: Callable[[], Reader] | None = None, *, again: bool = False) -> Review:
    """Every piece of a composer not named yet (``again``: all of them) asked; nothing is changed (:func:`apply`)."""
    every = [e for e in classical.works_of(owner) if e.row.composer == composer]
    entries = [e for e in every if again or NAMED not in (e.row.edited or [])]
    known = {} if again else _known(entries, [e for e in every if NAMED in (e.row.edited or [])])
    entries = [e for e in entries if e.row.project_id not in known]
    if make_reader is None:
        from aitu_backend.skeleton.structure_reader import OpenCodeReader  # noqa: PLC0415 - loads the skeleton package

        def make_reader() -> Reader:
            return OpenCodeReader(timeout=1200)

    def ask(part: list[Entry]) -> tuple[list[Named], list[tuple[str, str]]] | str:
        prompt = prompt_for(part)
        why = ""
        for _ in range(2):
            try:
                return read_answer(make_reader().ask(prompt + why), part)
            except ValueError as exc:
                why = f"\n\nYour last answer could not be used ({exc}). Answer with the whole JSON object only."
            except Exception as exc:  # noqa: BLE001 - the reader's own error: the other requests go on
                return str(exc)
        return why.strip()

    out = Review(composer)
    parts = chunks(entries)
    by_id = {e.row.project_id: e for e in entries}
    with ThreadPoolExecutor(max_workers=AT_ONCE) as pool:
        answers = list(pool.map(ask, [part for part in parts for _ in range(2)]))
    for part, one, two in zip(parts, answers[::2], answers[1::2]):
        if isinstance(one, str):
            one, two = two, one
        if isinstance(one, str):
            out.failed.append(f"{part[0].row.source_pdf} ({len(part)} pieces): {one}")
            continue
        others = {} if isinstance(two, str) else {n.project_id: n for n in two[0]}
        for named in one[0]:
            if isinstance(two, str):
                named.sure = named.sure and named.renumbered is None  # one answer only
            out.named.append(_agreed(named, others.get(named.project_id), by_id[named.project_id]))
        out.refused += one[1]
    finish(out, by_id)
    out.named += known.values()  # their titles are whole already
    return out


def _known(entries: list[Entry], named: list[Entry]) -> dict[str, Named]:
    """The files of one work ("waltz_op18.pdf") whose work is already named: they take its names, and the model is not asked."""
    works = {}
    for entry in named:
        ids = classical._work_ids(entry.row)
        if ids is not None and not entry.row.review:
            works.setdefault(ids, entry)
    out = {}
    for entry in entries:
        ids = classical._work_ids(entry.row)
        same = works.get(ids) if ids is not None and _own_file(entry) else None
        if same is not None:
            row = same.row
            out[entry.row.project_id] = Named(
                entry.row.project_id, entry.title, same.title, row.genre, row.opus, row.number, row.catalogue, None, True)
    return out


def finish(found: Review, entries: dict[str, Entry]) -> None:
    """The rules that need all the answers of a composer: the folders, one spelling, and no two works with one title."""
    _folders(found)
    _same_name(found)
    _one_spelling(found)
    _printed_apart(found, entries)
    _apart(found, entries)


def _same_name(found: Review) -> None:
    """A piece with a proper name and no number is the work of that name that has one; a genre with no number at all is to check."""
    known: dict[tuple[str, str], Named] = {}
    for one in found.named:
        if one.name and (one.opus or one.catalogue):
            known.setdefault((one.folder, _bare(one.name)), one)
    for one in found.named:
        if one.opus or one.catalogue:
            continue
        same = known.get((one.folder, _bare(one.name))) if one.name else None
        if same is not None:
            one.opus, one.number, one.catalogue, one.name = same.opus, same.number, same.catalogue, same.name
        elif one.folder in SINGULAR:
            one.sure = False


def _bare(name: str) -> str:
    """A name without its genre word: "Variation sur la marche" and "Variations sur la marche" are one name."""
    key = title_key(name).split()
    genres = {title_key(singular).rstrip("s") for singular in SINGULAR.values()}
    return " ".join(key[1:] if len(key) > 2 and key[0].rstrip("s") in genres else key)


def _folders(found: Review) -> None:
    """A folder for one piece is no set: "Prélude Op. 3 No. 2" of the Morceaux de fantaisie goes with the préludes, a whole set read
    as one piece ("Consolations") with the others."""
    from aitu_backend.skeleton.fields import genre_of  # noqa: PLC0415 - loads the skeleton package

    pieces: dict[str, set[tuple]] = {}
    for one in found.named:
        pieces.setdefault(title_key(one.folder), set()).add((one.opus or one.catalogue, one.number, title_key(one.name or "")))
    genres = {title_key(singular): folder for folder, singular in SINGULAR.items()}
    for one in found.named:
        if one.folder in SINGULAR or one.folder == OTHER or len(pieces[title_key(one.folder)]) > 1:
            continue
        one.name = one.name or one.folder
        genre = genres.get(title_key(one.name)) or (genre_of(one.name) if len(one.name.split()) == 1 else None)
        one.folder = genre if genre in SINGULAR else OTHER


def _one_spelling(found: Review) -> None:
    """One spelling for the folder of a set, and one name for a work named in several books: the most frequent."""
    folders: dict[str, Counter[str]] = {}
    names: dict[tuple, Counter[str]] = {}
    for one in found.named:
        folders.setdefault(title_key(one.folder), Counter())[one.folder] += 1
        if one.name and (one.opus or one.catalogue):
            names.setdefault((one.opus or one.catalogue, one.number, title_key(one.name)), Counter())[one.name] += 1
    for one in found.named:
        one.folder = folders[title_key(one.folder)].most_common(1)[0][0]
        if one.name and (one.opus or one.catalogue):
            one.name = names[(one.opus or one.catalogue, one.number, title_key(one.name))].most_common(1)[0][0]
        one.title = compose(one.folder, one.opus, one.number, one.catalogue, one.name)[: classical.TITLE_LIMIT]


def _printed_apart(found: Review, entries: dict[str, Entry]) -> None:
    """Pieces of one book that got one title, but whose prints have different numbers ("Op. 72 No. 3", "No. 4", "No. 5", all answered
    as No. 3), are different works, and the page would hide all but one: each takes back its printed number, and all are to check."""
    alike: dict[tuple[str, str], list[Named]] = {}
    for one in found.named:
        alike.setdefault((entries[one.project_id].row.source_pdf, title_key(one.title)), []).append(one)
    for same in alike.values():
        if len({entries[one.project_id].row.number for one in same} - {None}) < 2:
            continue
        for one in same:
            row = entries[one.project_id].row
            one.sure = False
            if row.number:
                one.opus, one.number = row.opus or one.opus, row.number
                one.title = compose(one.folder, one.opus, one.number, one.catalogue, one.name)[: classical.TITLE_LIMIT]


def _apart(found: Review, entries: dict[str, Entry]) -> None:
    """Two pieces of one book with one title. With a whole identity (a catalogue number, or an opus that is sure) they are one work, in
    two versions or cut in two, and the page shows one. Without it they are two works that nothing names: the later ones say their page,
    and all are to check. Two books with one title are always two copies of one work."""
    seen: dict[tuple[str, str], Named] = {}
    for one in found.named:
        row = entries[one.project_id].row
        first = seen.setdefault((row.source_pdf, title_key(one.title)), one)
        if first is one or _own_file(entries[one.project_id]) or ((one.number or one.catalogue) and one.sure and first.sure):
            continue
        one.title = f"{one.title}, p. {row.first_page}"
        first.sure = one.sure = False


# ------------------------------------------------------------------------------------------------------------------ the result


def apply(owner: int, found: Review) -> int:
    """Write a review: the fields of each row and the title of its project, but for what the user edited. Returns how many rows."""
    from sqlalchemy import select  # noqa: PLC0415

    from aitu_backend.db.database import session  # noqa: PLC0415
    from aitu_backend.db.models import ClassicalWork, Project, utc_now  # noqa: PLC0415
    from aitu_backend.storage import bundle  # noqa: PLC0415

    by_id = {one.project_id: one for one in found.named}
    titles: dict[str, str] = {}
    written = 0
    with session() as db:
        asked = select(ClassicalWork, Project.title).join(Project, Project.id == ClassicalWork.project_id)
        for row, title in db.execute(asked.where(ClassicalWork.owner_id == owner, ClassicalWork.composer == found.composer)):
            one = by_id.get(row.project_id)
            if one is None:
                continue
            edited = list(row.edited or [])
            if "genre" not in edited and row.genre != one.folder:
                row.genre, row.genre_source = one.folder, "ontology"
            for wire, value in (("opus", one.opus), ("number", one.number), ("catalogue", one.catalogue)):
                if wire not in edited:
                    setattr(row, wire, value)
            if "title" not in edited and title != one.title:
                titles[row.project_id] = one.title
            if classical.REVIEWED not in edited:
                row.review = not one.sure
            if NAMED not in edited:
                row.edited = [*edited, NAMED]
            row.updated_at = utc_now()
            written += 1
    for project_id, title in titles.items():
        with bundle.project_lock(project_id):
            project = bundle.read_project(project_id)
            bundle.write_project(project.model_copy(update={"title": title}), touch=False)
    return written


def faults(owner: int) -> list[str]:
    """The user's rules checked on the page as it is: no two titles of a composer sound the same, no count of pieces in a title of a
    genre, every title of a genre folder starts with the genre, each folder in the order of its opus and number."""
    out: list[str] = []
    shown = classical.shown_of(owner)
    seen: dict[tuple[str, str], Entry] = {}
    last: dict[tuple[str, str], tuple] = {}
    for entry in shown:
        row = entry.row
        first = seen.setdefault((row.composer, title_key(entry.title)), entry)
        if first is not entry:
            out.append(f"twice: {row.composer} / {entry.title}")
        singular = SINGULAR.get(row.genre)
        mine = "title" not in (row.edited or [])
        if singular and mine and not entry.title.startswith(singular):
            out.append(f"not the standard of {row.genre}: {entry.title}")
        if mine and classical._plain(entry.title.split()[0]) in classical._COUNTS:
            out.append(f"counts its pieces: {entry.title}")
        order = (
            classical._opus_key(row.opus), 0 if row.opus else classical._first_int(row.catalogue) or 1 << 30,
            classical._first_int(row.number) or 1 << 30,
        )  # fmt: skip
        if last.get((row.composer, row.genre), order) > order:
            out.append(f"out of order: {row.genre} / {entry.title}")
        last[(row.composer, row.genre)] = order
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--composer", action="append", help="one composer (more than once for several); all when left out")
    parser.add_argument("--again", action="store_true", help="also the pieces already named")
    parser.add_argument("--apply", action="store_true", help="write the result (without it, it is only printed)")
    args = parser.parse_args(argv)
    from aitu_backend.db import users  # noqa: PLC0415

    owner = users.ensure_master_user()
    failed = 0
    for composer in args.composer or list(dict.fromkeys(e.row.composer for e in classical.works_of(owner))):
        found = review(owner, composer, again=args.again)
        failed += len(found.failed)
        written = apply(owner, found) if args.apply else 0
        print(json.dumps({**asdict(found), "written": written}, ensure_ascii=False), flush=True)
    print(json.dumps({"faults": faults(owner)}, ensure_ascii=False, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
