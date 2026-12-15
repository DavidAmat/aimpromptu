"""The skeleton file of a big music PDF (implementation 09, phase 3, section 2 of the notes): works, parts, page kinds.

One JSON per PDF. Coordinates are PDF points of the page as displayed (origin top left); pages from 1; ``linea`` is the
segmenter's ``Linea.index`` (from 1). ``printed`` holds only text that is printed in the PDF (the OCR fills it; the
splitter leaves it empty); what is guessed from the file name or the folder goes to ``derived`` and ``file_hint``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["VERSION", "Pos", "Evidence", "Printed", "Part", "Work", "FileHint", "Skeleton", "parse_file_hint",
           "derive_from_path", "file_sha1", "PAGE_KINDS"]

VERSION = "skel-1"
PAGE_KINDS = ("music", "title", "text", "contents", "blank")
PRINTED_FIELDS = ("title", "subtitle", "opus", "number", "key", "composer")


@dataclass(order=True)
class Pos:
    page: int
    linea: int

    def to_json(self) -> dict:
        return {"page": self.page, "linea": self.linea}

    @classmethod
    def from_json(cls, d: dict) -> "Pos":
        return cls(int(d["page"]), int(d["linea"]))


@dataclass
class Evidence:
    field: str
    page: int
    box: list[float]
    text: str
    source: str  # ocr, text-layer
    conf: float | None = None

    def to_json(self) -> dict:
        return {"field": self.field, "page": self.page, "box": [round(v, 1) for v in self.box], "text": self.text,
                "source": self.source, "conf": self.conf}

    @classmethod
    def from_json(cls, d: dict) -> "Evidence":
        return cls(d["field"], d["page"], list(d["box"]), d["text"], d["source"], d.get("conf"))


@dataclass
class Printed:
    title: str | None = None
    subtitle: str | None = None
    opus: str | None = None
    number: str | None = None
    key: str | None = None
    composer: str | None = None
    other: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"title": self.title, "subtitle": self.subtitle, "opus": self.opus, "number": self.number, "key": self.key,
                "composer": self.composer, "other": list(self.other)}

    @classmethod
    def from_json(cls, d: dict | None) -> "Printed":
        d = d or {}
        return cls(*(d.get(k) for k in PRINTED_FIELDS), other=list(d.get("other") or []))


@dataclass
class Part:
    index: int
    start: Pos
    kind: str  # movement, variation, theme, finale, piece (a piece of a set numbered with Roman numerals only), other
    heading: str | None = None
    evidence: list[Evidence] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"index": self.index, "start": self.start.to_json(), "kind": self.kind, "heading": self.heading,
                "evidence": [e.to_json() for e in self.evidence]}

    @classmethod
    def from_json(cls, d: dict) -> "Part":
        return cls(d["index"], Pos.from_json(d["start"]), d["kind"], d.get("heading"),
                   [Evidence.from_json(e) for e in d.get("evidence", [])])


@dataclass
class Work:
    index: int
    start: Pos
    end: Pos
    printed: Printed = field(default_factory=Printed)
    group: str | None = None
    evidence: list[Evidence] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    confidence: float = 1.0
    review: bool = False
    parts: list[Part] = field(default_factory=list)
    derived: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"index": self.index, "start": self.start.to_json(), "end": self.end.to_json(), "printed": self.printed.to_json(),
                "group": self.group, "evidence": [e.to_json() for e in self.evidence], "signals": list(self.signals),
                "confidence": round(self.confidence, 3), "review": self.review, "parts": [p.to_json() for p in self.parts],
                "derived": dict(self.derived)}

    @classmethod
    def from_json(cls, d: dict) -> "Work":
        return cls(d["index"], Pos.from_json(d["start"]), Pos.from_json(d["end"]), Printed.from_json(d.get("printed")),
                   d.get("group"), [Evidence.from_json(e) for e in d.get("evidence", [])], list(d.get("signals", [])),
                   d.get("confidence", 1.0), d.get("review", False), [Part.from_json(p) for p in d.get("parts", [])],
                   dict(d.get("derived", {})))


@dataclass
class FileHint:
    """What the file name says (never printed text): ``one_work`` when the name names exactly one work."""

    stem: str
    genre: str | None = None
    opus: str | None = None
    number: str | None = None
    catalogue: str | None = None
    one_work: bool = False

    def to_json(self) -> dict:
        return {"stem": self.stem, "genre": self.genre, "opus": self.opus, "number": self.number,
                "catalogue": self.catalogue, "one_work": self.one_work}

    @classmethod
    def from_json(cls, d: dict | None) -> "FileHint | None":
        if d is None:
            return None
        return cls(d["stem"], d.get("genre"), d.get("opus"), d.get("number"), d.get("catalogue"), d.get("one_work", False))


@dataclass
class Skeleton:
    pdf: str
    pdf_id: str
    sha1: str
    pages: int
    page_kinds: dict[int, str]
    works: list[Work]
    file_hint: FileHint | None = None
    timing_s: dict = field(default_factory=dict)
    version: str = VERSION
    splitter: str = "decoder"  # decoder, llm: who decided the starts (phase 3, task 3.11)
    structure: dict | None = None  # the LLM reading: model, calls, seconds, and ``failure`` (the reason) when the decoder's skeleton was kept

    def to_json(self) -> dict:
        d = {"version": self.version, "pdf": self.pdf, "pdf_id": self.pdf_id, "sha1": self.sha1, "pages": self.pages,
             "page_kinds": {str(k): v for k, v in sorted(self.page_kinds.items())},
             "works": [w.to_json() for w in self.works],
             "file_hint": None if self.file_hint is None else self.file_hint.to_json(), "timing_s": dict(self.timing_s)}
        if self.structure is not None:  # a file made without the LLM reader is byte-for-byte what it was before
            d["splitter"], d["structure"] = self.splitter, dict(self.structure)
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Skeleton":
        if d.get("version") != VERSION:
            raise ValueError(f"skeleton version {d.get('version')!r}, expected {VERSION!r}")
        return cls(d["pdf"], d["pdf_id"], d.get("sha1", ""), d["pages"], {int(k): v for k, v in d["page_kinds"].items()},
                   [Work.from_json(w) for w in d["works"]], FileHint.from_json(d.get("file_hint")), d.get("timing_s", {}),
                   d["version"], d.get("splitter", "decoder"), d.get("structure"))

    def dumps(self, indent: int | None = 1) -> str:
        return json.dumps(self.to_json(), indent=indent, ensure_ascii=False)

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.dumps())

    @classmethod
    def load(cls, path: str | Path) -> "Skeleton":
        return cls.from_json(json.loads(Path(path).read_text()))


# --------------------------------------------------------------------------------------------------------------------
# what the file name and the folder say

# singular words that name one piece; a plural ("preludes", "nocturnes") names a collection
GENRES = ("nocturne", "ballade", "etude", "waltz", "mazurka", "polonaise", "prelude", "scherzo", "impromptu", "sonata", "sonatina",
          "variations", "rondo", "fantasy", "fantasia", "fantaisie", "berceuse", "barcarolle", "bolero", "tarantella", "fugue",
          "march", "dance", "piece", "concerto", "allegro_de_concert", "intermezzo", "capriccio", "romance", "rhapsody",
          "ballad", "toccata", "partita", "suite", "bagatelle", "gavotte", "minuet", "menuett", "gigue", "aria", "lied",
          "consolation", "liebestraum", "arabesque", "nocturno", "prelude_and_fugue")
_ID = re.compile(r"(?:^|_)(?:op(?P<opus>\d+[a-z]?)|b(?P<cat_b>\d+)|bwv(?P<bwv>\d+)|k(?P<k>\d+[a-z]?)|d(?P<d>\d+[a-z]?)|"
                 r"no(?P<number>\d+)|nr(?P<nr>\d+))(?=_|$)")


def parse_file_hint(pdf: str | Path) -> FileHint:
    """The hint of a file name (``nocturne_op9_no2.pdf``: genre nocturne, opus 9, number 2). ``one_work``: a singular genre
    word and an identifier (opus, catalogue number or number), as the one-work Chopin files; "preludes.pdf", "op28.pdf" and
    "works_1.pdf" name no single work."""
    stem = Path(str(pdf)).name
    while stem.lower().endswith(".pdf"):
        stem = stem[:-4]
    low = stem.lower()
    words = [w for w in re.split(r"[^a-z0-9]+", low) if w]
    norm = "_".join(words)
    opus = number = cat = None
    for m in _ID.finditer(norm):
        if m.group("opus"):
            opus = opus or m.group("opus")
        if m.group("number") or m.group("nr"):
            number = number or m.group("number") or m.group("nr")
        for key, label in (("cat_b", "B."), ("bwv", "BWV "), ("k", "K."), ("d", "D.")):
            if m.group(key) and cat is None:
                cat = label + m.group(key)
    genre = None
    for g in sorted(GENRES, key=len, reverse=True):
        if re.search(rf"(?:^|_){g}(?:_|$)", norm):
            genre = g
            break
    one = bool(genre and (opus or number or cat))
    return FileHint(stem, genre, opus, number, cat, one)


def derive_from_path(pdf: str | Path, library: str | Path | None = None) -> dict:
    """``derived`` values from the corpus folder (the first folder below the library) and the file hint: the composer
    (source ``folder``) and the genre (source ``filename``)."""
    p = Path(str(pdf))
    if library is not None and p.is_absolute():
        try:
            p = p.relative_to(library)
        except ValueError:
            pass
    d: dict = {}
    parts = [x for x in p.parts if x not in ("/", "")]
    if not p.is_absolute() and len(parts) >= 2:
        d["composer"] = parts[0].replace("_", " ").title() if parts[0].islower() else parts[0]
        d["composer_source"] = "folder"
    hint = parse_file_hint(p)
    if hint.genre:
        d["genre"] = hint.genre
        d["genre_source"] = "filename"
    return d


def file_sha1(path: str | Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()
