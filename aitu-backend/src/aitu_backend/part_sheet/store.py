"""``sheet.f1``: the new piano sheet of a part, as it was last written (implementation 03, Phase 5).

The file is the F1 frames text of the sheet (``aitu_backend.sheet``, plan section 3.1), with one comment line on top
that says how it was written::

    # aitu-sheet {"source": "llm", "handsRevision": 4, "windows": [[177, 512, "llm"], ...], ...}
    F1 frames frameMs=40 quarterMs=480
    key=2b clefs: R=treble L=bass
    ...

The F1 reader skips ``#`` lines, so the file is also a plain F1 text. The hands are written in ``notes.pmn`` too (the
numeric truth, plan section 3.7): the file is only the reading of the notes, rule 1 of the time model.

The record (:class:`Record`):

* ``source``: ``llm`` (every window by the LLM), ``mixed`` (some windows kept the algorithm), ``algorithm`` (none);
* ``handsRevision``: the ``handsRevision`` of ``notes.pmn`` the sheet was written for. Another value means the
  notes or the hands changed since: the sheet is then laid again on the current notes (:mod:`.build`);
* ``windows``: the segments of the piece-by-piece view, ``[first frame, end frame, "llm" | "algorithm"]``;
* ``quarterMs`` and ``reference`` (who chose the reference figure), ``model``, ``prompt``, ``usd``, ``requests``,
  ``written`` (UTC), and ``note`` when the requests stopped (no credits, no network);
* ``runs``: how many AI runs wrote this sheet. A sheet whose ``source`` is ``llm`` or ``mixed`` was **enhanced with
  AI**, and stays marked so through every later change of the notes or the hands (the user's rule of 2026-10-25:
  running it again is at the user's own risk of the same result). Only a new transcription (new notes) forgets it.
* ``edited``: the user changed the reading (Phase 7: a figure, a finger, a beam, a clef, ...). An ``algorithm``
  sheet is then kept and laid again on new notes, as the AI's is, instead of being computed again.
* ``stretches``: the stretches the AI wrote again with the user's words (Phase 7), ``[first frame, end frame,
  words, usd, written]``, oldest first. Their cost is in ``usd`` and ``requests`` too.
* ``key``: the armadura the algorithm writes this sheet with (fifths), when something other than the notes chose it:
  the song's, on the sheets of a passage of it (Record in Sheet, Phase 8B, with ``reference: song``).
* ``added`` and ``leftOut``: how many notes the last whole AI run added to the notes and left out of them, for the
  rules of simplicity (implementation 04, Phase 3, prompt 6); written only when not 0.
* ``simplified``: the Simplify runs of the AI (implementation 04, Phase 4), ``[hand, added, left out, usd,
  written, changes]``, oldest first (``hand``: ``right``, ``left`` or ``both``; ``changes``: one line per note, where
  and why, ``- f4556 add D1 (L): D2 alone in a run of D1+D2 octaves``); written only when there is one. Their cost
  is in ``usd`` and ``requests`` too. The app no longer runs Simplify (implementation 04-6): the field is kept, read
  and written again, for the sheets that hold it.
* ``styles``: the Copy this style runs (implementation 06, Phase 2): each the hand, the reference's frames, the
  user's words, the prompt version, the run's id, the passages (``[first frame, end frame, status, why]``: ``ok``,
  ``failed`` or ``dropped`` by the check), the marks the code copied, and the cost; written only when there is one.
* ``printed``: the PDF reader wrote it (implementation 07, Phase 7): a reading of the print, kept as printed
  (``Sheet.printed``; :mod:`.printed`), never computed again; the AI does not write it.
* ``legacy``: what the migration of Phase 9 (``scripts/migrate_sheets.py``) carried from the old ``sheet.json``, by
  kind (``{"lyrics": 2, "figures": 6}``); a sheet that has it is not migrated again.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aitu_backend.sheet.sheet import f1
from aitu_backend.storage import bundle, locate, paths

__all__ = [
    "MARK",
    "Record",
    "Stored",
    "ask_ai",
    "asked",
    "clear",
    "enhanced",
    "forget_titles",
    "keep_titles",
    "load",
    "save",
    "taken",
    "with_titles",
]

#: The first word of the comment line that holds the record.
MARK = "# aitu-sheet "


@dataclass
class Record:
    source: str = "algorithm"
    hands_revision: int | None = None
    windows: list[list[Any]] = field(default_factory=list)
    quarter_ms: float | None = None
    reference: str | None = None
    model: str | None = None
    prompt: str | None = None
    usd: float = 0.0
    requests: int = 0
    written: str | None = None
    note: str | None = None
    runs: int = 0
    edited: bool = False
    stretches: list[list[Any]] = field(default_factory=list)
    key: int | None = None
    legacy: dict[str, int] | None = None
    added: int = 0
    left_out: int = 0
    simplified: list[list[Any]] = field(default_factory=list)
    #: The level runs (implementation 04-3, Phase 4): each the level of each hand, the hands, the frames, the
    #: patterns, the plan, the declared lines, the prompt version and the cost.
    levels: list[dict[str, Any]] = field(default_factory=list)
    #: The Copy this style runs (implementation 06, Phase 2).
    styles: list[dict[str, Any]] = field(default_factory=list)
    #: Read from a printed sheet (implementation 07, Phase 7): the PDF reader wrote it (``Sheet.printed``).
    printed: bool = False

    @property
    def enhanced(self) -> bool:
        """The AI wrote this sheet, or part of it."""
        return self.source in ("llm", "mixed")

    @property
    def decided(self) -> bool:
        """The stored reading holds decisions (the AI's or the user's): laid again on new notes, never computed
        again. A plain ``algorithm`` sheet (an AI run that wrote no window) is only the rule's result.
        """
        return self.enhanced or self.edited or self.printed

    def to_json(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "handsRevision": self.hands_revision,
            "windows": self.windows,
            "quarterMs": self.quarter_ms,
            "reference": self.reference,
            "model": self.model,
            "prompt": self.prompt,
            "usd": round(self.usd, 4),
            "requests": self.requests,
            "written": self.written,
            "note": self.note,
            "runs": self.runs,
            "edited": self.edited,
            "stretches": self.stretches,
            **({"key": self.key} if self.key is not None else {}),
            **({"legacy": self.legacy} if self.legacy is not None else {}),
            **({"added": self.added} if self.added else {}),
            **({"leftOut": self.left_out} if self.left_out else {}),
            **({"simplified": self.simplified} if self.simplified else {}),
            **({"levels": self.levels} if self.levels else {}),
            **({"styles": self.styles} if self.styles else {}),
            **({"printed": True} if self.printed else {}),
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "Record":
        return cls(
            source=str(payload.get("source") or "algorithm"),
            hands_revision=payload.get("handsRevision"),
            windows=list(payload.get("windows") or []),
            quarter_ms=payload.get("quarterMs"),
            reference=payload.get("reference"),
            model=payload.get("model"),
            prompt=payload.get("prompt"),
            usd=float(payload.get("usd") or 0.0),
            requests=int(payload.get("requests") or 0),
            written=payload.get("written"),
            note=payload.get("note"),
            # A record written before the count existed: one run if the AI wrote it.
            runs=int(
                payload.get("runs") or (1 if payload.get("source") in ("llm", "mixed") else 0)
            ),
            edited=bool(payload.get("edited")),
            stretches=list(payload.get("stretches") or []),
            key=payload.get("key"),
            legacy=payload.get("legacy"),
            added=int(payload.get("added") or 0),
            left_out=int(payload.get("leftOut") or 0),
            simplified=list(payload.get("simplified") or []),
            levels=list(payload.get("levels") or []),
            styles=list(payload.get("styles") or []),
            printed=bool(payload.get("printed")),
        )


@dataclass
class Stored:
    text: str  # the F1 frames text, without the record line
    record: Record
    stamp: int  # the file's modification time (ns): the cache key of what is drawn from it


def load(part_id: str) -> Stored | None:
    """The stored sheet of a part, or ``None`` (never written, or unreadable: the algorithm draws it then)."""
    try:
        path = paths.part_frames_path(part_id)
    except locate.NotFound:
        return None
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        stamp = path.stat().st_mtime_ns
    except OSError:
        return None
    record = Record()
    lines = raw.splitlines(keepends=True)
    if lines and lines[0].startswith(MARK):
        try:
            record = Record.from_json(json.loads(lines[0][len(MARK) :]))
        except (ValueError, TypeError):
            pass
        lines = lines[1:]
    return Stored(text="".join(lines), record=record, stamp=stamp)


def enhanced(part_id: str) -> bool:
    """Whether the AI wrote the stored sheet of a part (or part of it), from the record line alone: the list of
    projects asks it for every part."""
    try:
        path = paths.part_frames_path(part_id)
    except locate.NotFound:
        return False
    try:
        with path.open(encoding="utf-8") as handle:
            first = handle.readline()
    except OSError:
        return False
    if not first.startswith(MARK):
        return False
    try:
        return Record.from_json(json.loads(first[len(MARK) :])).enhanced
    except (ValueError, TypeError):
        return False


#: The titles written while the AI writes a part's sheet (the user, 2026-10-30): the title, subtitle and artist stay
#: editable during a run, and every save of the run keeps them (:func:`save`), so its end does not take them back.
_titles_meanwhile: dict[str, dict[str, str]] = {}
_titles_lock = threading.Lock()


def keep_titles(part_id: str, titles: dict[str, str]) -> None:
    """The user wrote ``titles`` while the AI writes the part's sheet: the run's saves keep them."""
    with _titles_lock:
        _titles_meanwhile[part_id] = dict(titles)


def forget_titles(part_id: str) -> None:
    """The run ended (or none is going): the sheet's own titles hold again."""
    with _titles_lock:
        _titles_meanwhile.pop(part_id, None)


def with_titles(part_id: str, text: str) -> str:
    """``text`` (F1 frames) with the titles written during the run, when there are some."""
    with _titles_lock:
        titles = _titles_meanwhile.get(part_id)
    return text if titles is None else f1.with_titles(text, titles)


def save(part_id: str, text: str, record: Record) -> None:
    text = with_titles(part_id, text)
    path = paths.part_frames_path(part_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = MARK + json.dumps(record.to_json(), separators=(",", ":")) + "\n" + text
    tmp = path.with_suffix(".f1.tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(path)
    bundle.step_changed(part_id)


def ask_ai(part_id: str) -> None:
    """A whole new set of notes (a transcription, a video read): the Sheet step starts the LLM by itself. Parts that
    existed before Phase 5 never carry the mark, so they keep their sheet until the user asks (the user's answer).
    """
    path = paths.part_frames_pending_path(part_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"asked": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n"
    )


def asked(part_id: str) -> bool:
    try:
        return paths.part_frames_pending_path(part_id).is_file()
    except locate.NotFound:
        return False


def taken(part_id: str) -> None:
    """The LLM started on the part: the mark is used."""
    try:
        paths.part_frames_pending_path(part_id).unlink(missing_ok=True)
    except locate.NotFound:
        pass


def clear(part_id: str) -> None:
    """Forget the sheet (a new transcription: its columns would point at other notes)."""
    try:
        path = paths.part_frames_path(part_id)
    except locate.NotFound:
        return
    if path.is_file():
        path.unlink()
        bundle.step_changed(part_id)
    # The steps of undo and redo name notes and lines that are gone (``edits``).
    paths.part_frames_edits_path(part_id).unlink(missing_ok=True)
