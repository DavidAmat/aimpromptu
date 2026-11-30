"""Editing the new sheet of a part, with undo and redo (implementation 03, Phase 6; plan section 3.7).

An edit never changes a drawing. It changes the stored truth, under the part's lock, and the page draws the sheet
again (``build.current``):

* the **hands** in ``notes.pmn``, the numeric truth of plan section 3.7: one hand per note, by note id. A part whose
  hands were never saved as a whole first gets the hand the sheet draws for every note, so that the notes the user
  did not touch keep their place;
* the **stored sheet** ``sheet.f1`` (the reading: beam groups, clefs, 8va, ornaments, armaduras) is laid again on the
  new hands in the same write (``build.reapply``) and stored for them, so it stays current and keeps its record (the
  **Enhanced with AI** mark). A sheet the algorithm wrote is not stored: it is a function of the notes and their
  hands (``propose_frames``).

Every edit is one **step** of the part's log, ``sheet.edits.json``: the hand of each note it changed, before and
after, and the lines of ``sheet.f1`` it changed, both ways. Undo puts a step's before back, redo its after. A step
touches only what is still as it left it: a note whose hand something else changed since keeps that hand, and a
``sheet.f1`` that changed since is not patched (it is laid again on the hands, case 2 of :mod:`.build`). The log is
a file, so it survives a reload and another page; it keeps :data:`LIMIT` steps. An AI run that writes the sheet
again and a new transcription start it again (:func:`forget`). It is not copied with the part (duplicate, export,
Save to library): a copy starts without steps.

Phase 7 adds the other edits, each one step:

* **reading edits** (:func:`edit_reading`, the functions of :mod:`.reading`: figures, fingers, beams, the grace
  note switch, ornaments, the armadura, clefs and 8va of a stretch): the sheet drawn now is changed, laid again on
  the notes (``build.reapply``, so the rules run and keep the decisions), checked to still hold what was asked, and
  stored. A sheet the algorithm wrote is then stored too, marked ``edited`` (``store.Record``);
* **notes taken off the page** (:func:`remove_notes`): marked removed in ``notes.pmn``, as the Notes step does; the
  step keeps which notes, and undo puts them back;
* **a stretch the AI wrote again** with the user's words (:func:`apply_stretch`, from ``job.start_stretch``): its
  hands and its sheet, as one step.

Implementation 04-3, Phase 4 adds **a level** (:func:`apply_level`, from ``job.start_level``), stored the way a
stretch is (:func:`_store_written`).

**The steps after every AI change of notes** (a whole run in ``job.commit``, a stretch, a level), in this
order and under the part's lock, so that the notation always follows the notes (the user, 2026-10-30):

1. *The notes*: the notes left out marked removed and the new ones added in ``notes.pmn`` (:func:`change_notes`),
   the one numeric truth.
2. *The hands*: every note the sheet draws gets in ``notes.pmn`` the hand of its staff, notes moved to the other hand
   too (``build.hands_of_sheet``), so the Notes tab shows the change.
3. *The notation laid again* on the new notes (``build.reapply``): figures, spelling, decoration notes by the rule,
   the clefs and 8va around a changed note, the beam groups of the rule for a note new to the reading or moved
   (``build._beam_as_rule``); the decisions of the AI and of the user stay where their note is. A level's answer is
   drawn by the app before (``levels.drawn``): the AI writes only notes, hands and figures.
4. *The AI's figures* kept as set by hand (a stretch, a level), except on a decoration note.
5. *Stored* with the run in the record, as one step of undo.

Implementation 08, Phase 5 adds **Keep this staff** (:func:`main_staff`) on a printed sheet with a pentagrama extra:
the notes of one of the two staves of a hand over a passage, the other staff's taken out (both ways one step).

Phase 8B adds **a paste** (:func:`paste_passage`): a copied passage put in at a frame, or over a marked stretch, with
its notes, its sheet and its audio, everything after it moved (``editing.paste``). The paste keeps the part as it was
as a snapshot of its history, so its step holds two versions, not changes: undo puts the snapshot back (which keeps
the pasted state as the next one), redo puts that one back. The steps before it stay valid after its undo.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Callable

import numpy as np

from aitu_backend.editing import history as part_history
from aitu_backend.editing import paste
from aitu_backend.matrix.keys import KEY_COUNT, LOWEST_MIDI
from aitu_backend.pmn import events_file
from aitu_backend.sheet.proposal.frames import short_clefs
from aitu_backend.sheet.sheet import f1, frames
from aitu_backend.sheet.sheet.data import FRAME_MS, GRACE_MS, Sheet, collapse_clefs
from aitu_backend.sheet.sheet.figures import FIGURES, NAMES, nominal_ms
from aitu_backend.transcription.engine import NoteEvent
from aitu_backend.sheet.sheet.frames import note_columns
from aitu_backend.storage import locate, paths
from aitu_backend.transcription import pipeline, saved_hands

from . import build, reading, store
from . import printed as printed_sheet

__all__ = [
    "LIMIT",
    "Moved",
    "Pasted",
    "Transposed",
    "add_note",
    "apply_level",
    "apply_stretch",
    "change_notes",
    "edit_reading",
    "forget",
    "history",
    "main_staff",
    "move_hands",
    "note_ends",
    "paste_passage",
    "preview_reading",
    "record_run",
    "record_version",
    "redo",
    "remove_notes",
    "shift_notes",
    "transpose_notes",
    "revert_run",
    "snapshot_before_run",
    "undo",
]

#: The highest key of the piano (MIDI).
HIGHEST_MIDI = LOWEST_MIDI + KEY_COUNT - 1

#: Steps kept in the log: far more than anyone walks back (the old sheet keeps 100 in the page).
LIMIT = 50

HANDS = ("right", "left")

#: The step of the notes a whole AI run added and left out (implementation 04, Phase 3).
RUN_LABEL = "Notes the AI added and left out"


@dataclass(frozen=True)
class Moved:
    #: Notes whose hand changed.
    moved: int
    #: Notes asked for that the sheet does not hold (a ``frame:midi`` with no live note at that column and key).
    unmatched: int


@dataclass
class _Step:
    label: str
    #: ``note id -> (hand before, guessed before, hand after, guessed after)``.
    hands: dict[int, tuple[str | None, bool, str | None, bool]] = field(default_factory=dict)
    #: The change of ``sheet.f1``: the hash of the text before and after, and the line patches both ways.
    sheet: dict[str, Any] | None = None
    #: ``note id -> (removed before, removed after)``: notes taken off the page (Phase 7).
    removed: dict[int, tuple[bool, bool]] = field(default_factory=dict)
    #: ``note id -> (key before, key after)`` (MIDI): notes transposed (Phase 8).
    keys: dict[int, tuple[int, int]] = field(default_factory=dict)
    #: A paste (Phase 8B): ``[the snapshot undo puts back, the one redo puts back]`` of the part's history (the
    #: second is known after the first undo). Each walk puts one back and keeps the other state as a new snapshot.
    versions: list[int] | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "hands": [[i, *change] for i, change in self.hands.items()],
            "sheet": self.sheet,
            "removed": [[i, *change] for i, change in self.removed.items()],
            "keys": [[i, *change] for i, change in self.keys.items()],
            "versions": self.versions,
        }

    @classmethod
    def from_json(cls, payload: dict[str, Any]) -> "_Step":
        return cls(
            label=str(payload.get("label") or "Edit"),
            hands={
                int(row[0]): (row[1], bool(row[2]), row[3], bool(row[4]))
                for row in payload.get("hands") or []
            },
            sheet=payload.get("sheet"),
            removed={
                int(row[0]): (bool(row[1]), bool(row[2])) for row in payload.get("removed") or []
            },
            keys={int(row[0]): (int(row[1]), int(row[2])) for row in payload.get("keys") or []},
            versions=[int(v) for v in payload["versions"]] if payload.get("versions") else None,
        )


@dataclass
class _Log:
    done: list[_Step] = field(default_factory=list)
    undone: list[_Step] = field(default_factory=list)


# ------------------------------------------------------------------ the log


def _path(part_id: str):
    return paths.part_frames_edits_path(part_id)


def _load(part_id: str) -> _Log:
    try:
        raw = json.loads(_path(part_id).read_text(encoding="utf-8"))
    except (locate.NotFound, OSError, ValueError):
        return _Log()
    return _Log(
        done=[_Step.from_json(s) for s in raw.get("done") or []],
        undone=[_Step.from_json(s) for s in raw.get("undone") or []],
    )


def _save(part_id: str, log: _Log) -> None:
    path = _path(part_id)
    body = {
        "done": [s.to_json() for s in log.done[-LIMIT:]],
        "undone": [s.to_json() for s in log.undone[-LIMIT:]],
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(body, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def forget(part_id: str) -> None:
    """Start the log again: the AI wrote the sheet again, or new notes replaced the old ones."""
    try:
        _path(part_id).unlink(missing_ok=True)
    except locate.NotFound:
        pass


def history(part_id: str) -> dict[str, str | None]:
    """What the next undo and the next redo are about, for the two buttons to say (``None``: nothing)."""
    log = _load(part_id)
    return {
        "undo": log.done[-1].label if log.done else None,
        "redo": log.undone[-1].label if log.undone else None,
    }


# ------------------------------------------------------------------ the patches of sheet.f1


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _patch(before: list[str], after: list[str]) -> list[list[Any]]:
    """The replacements that turn ``before`` into ``after``: ``[first line, end line, new lines]``. An edit changes
    one stretch of the sheet, so the lines the two texts share at the start and at the end are left out and the rest
    is one replacement (a full diff took 30 ms on a song)."""
    head = 0
    while head < min(len(before), len(after)) and before[head] == after[head]:
        head += 1
    if head == len(before) == len(after):
        return []
    tail = 0
    while (
        tail < min(len(before), len(after)) - head
        and before[len(before) - 1 - tail] == after[len(after) - 1 - tail]
    ):
        tail += 1
    return [[head, len(before) - tail, after[head : len(after) - tail]]]


def _apply(lines: list[str], ops: list[list[Any]]) -> list[str]:
    out = list(lines)
    for i1, i2, new in reversed(ops):
        out[i1:i2] = new
    return out


def _sheet_change(before: str, after: str) -> dict[str, Any] | None:
    if before == after:
        return None
    a, b = before.splitlines(keepends=True), after.splitlines(keepends=True)
    return {
        "before": _hash(before),
        "after": _hash(after),
        "forward": _patch(a, b),
        "back": _patch(b, a),
    }


# ------------------------------------------------------------------ the edits


def _notes_at(events: list, *, printed: bool = False) -> dict[tuple[int, int], list[int]]:
    """The live note ids at each drawn column and sounding key: what a notehead's ``data-note="<frame>:<midi>"``
    names (the column of its group of onsets, D-04, as ``build.hands_of_sheet`` reads it; the print's column in a
    sheet read from a print, implementation 07, Phase 7)."""
    live = events_file.notes_from_events(events).live()
    if len(live) == 0:
        return {}
    column = note_columns(live.on_ms, printed=printed)
    at: dict[tuple[int, int], list[int]] = {}
    for i in range(len(live)):
        at.setdefault((int(column[i]), int(live.key[i]) + LOWEST_MIDI), []).append(int(live.id[i]))
    return at


def note_ends(events: list, *, printed: bool = False) -> dict[str, int]:
    """The frame each drawn note stops sounding at, by its notehead's ref ``"<frame>:<midi>"`` (the keyboard panel of
    Phase 8 lights the keys still held under the cursor); two notes of one key and column: the longer.
    """
    at = _notes_at(events, printed=printed)
    by_id = {event.id: event for event in events if event.id is not None}
    return {
        f"{frame}:{midi}": int(round(max(by_id[i].end for i in ids) * 1000 / FRAME_MS))
        for (frame, midi), ids in at.items()
    }


def _ref(ref: str) -> tuple[int, int] | None:
    try:
        frame, midi = ref.split(":")
        return int(frame), int(midi)
    except ValueError:
        return None


def _write_hands(
    part_id: str, stored: Any, *, before: Any, hands: bool = True, notes: bool = False
) -> Any:
    return pipeline.save_edit(
        part_id,
        stored.events,
        stored.duration_seconds,
        stored.title,
        before=before,
        notes_changed=notes,
        hands_changed=hands,
        # The old sheet (vexflow-v2) draws from the same hands: a hand moved here does not make it stale, as a hand
        # moved there does not (``PUT /time/{uuid}/hands``).
        sheet_follows=True,
    )


def _record(step: _Step, part_id: str) -> None:
    log = _load(part_id)
    log.done.append(step)
    log.undone.clear()
    _save(part_id, log)


def _ids_of(events: list, refs: list[str], *, printed: bool = False) -> tuple[set[int], int]:
    """The live note ids that ``refs`` name, and how many refs named none."""
    at = _notes_at(events, printed=printed)
    wanted: set[int] = set()
    unmatched = 0
    for ref in refs:
        place = _ref(ref)
        ids = at.get(place) if place is not None else None
        if not ids:
            unmatched += 1
            continue
        wanted.update(ids)
    return wanted, unmatched


def move_hands(part_id: str, refs: list[str], hand: str) -> Moved:
    """Give the notes ``refs`` (``"<frame>:<midi>"``, as the noteheads name them) to ``hand``: one step."""
    if hand not in HANDS:
        raise ValueError(f"No hand {hand!r}")
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        wanted, unmatched = _ids_of(stored.events, refs, printed=build.is_printed(drawn.text))

        by_id = {event.id: event for event in stored.events if event.id is not None}
        was = {i: (e.hand, e.hand_guessed) for i, e in by_id.items()}
        if wanted and not saved_hands.hands_complete(stored.events):
            # The hands were never saved as a whole: every note first keeps the hand the sheet draws now.
            notes = events_file.notes_from_events(stored.events)
            for note_id, side in build.hands_of_sheet(f1.read(drawn.text), notes).items():
                event = by_id.get(note_id)
                if event is not None and (event.hand is None or event.hand_guessed):
                    event.hand, event.hand_guessed = side, False
        moved = 0
        for note_id in wanted:
            event = by_id[note_id]
            if event.hand != hand or event.hand_guessed:
                event.hand, event.hand_guessed = hand, False
                moved += 1
        if moved == 0:
            return Moved(0, unmatched)
        changes = {
            i: (*was[i], e.hand, e.hand_guessed)
            for i, e in by_id.items()
            if (e.hand, e.hand_guessed) != was[i]
        }
        saved = _write_hands(part_id, stored, before=stored.header)

        sheet_change = None
        kept = store.load(part_id)
        if kept is not None and kept.record.decided:
            # The reading the user sees now, laid on the new hands and stored for them: the moved notes leave their
            # beam groups, the figures of their neighbours follow the new hands (``build.reapply``).
            after = f1.write(
                build.reapply(f1.read(drawn.text), pipeline.starting_hands(part_id)), mode="frames"
            )
            kept.record.hands_revision = saved.header.hands_revision
            store.save(part_id, after, kept.record)
            build.mark_settled(part_id, after)
            sheet_change = _sheet_change(drawn.text, after)
        build.forget(part_id)

        label = f"Move {'a note' if moved == 1 else f'{moved} notes'} to the {hand} hand"
        _record(_Step(label, changes, sheet_change), part_id)
        return Moved(moved, unmatched)


def remove_notes(part_id: str, refs: list[str]) -> Moved:
    """Take the notes ``refs`` off the page: marked removed in ``notes.pmn`` (a transcriber's note made of a pedal
    blur, for example), as the Notes step does; one step, which puts them back. ``Moved.moved`` counts them.
    """
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        wanted, unmatched = _ids_of(stored.events, refs, printed=build.is_printed(drawn.text))
        by_id = {event.id: event for event in stored.events if event.id is not None}
        gone = {i: (False, True) for i in wanted if not by_id[i].removed}
        if not gone:
            return Moved(0, unmatched)
        for i in gone:
            by_id[i].removed = True
        saved = _write_hands(part_id, stored, before=stored.header, hands=False, notes=True)
        sheet_change = None
        kept = store.load(part_id)
        if kept is not None and kept.record.decided:
            after = f1.write(
                build.reapply(f1.read(drawn.text), pipeline.starting_hands(part_id)), mode="frames"
            )
            kept.record.hands_revision = saved.header.hands_revision
            store.save(part_id, after, kept.record)
            build.mark_settled(part_id, after)
            sheet_change = _sheet_change(drawn.text, after)
        build.forget(part_id)
        k = len(gone)
        label = f"Take {'a note' if k == 1 else f'{k} notes'} off the page"
        _record(_Step(label, {}, sheet_change, gone), part_id)
        return Moved(k, unmatched)


def edit_reading(
    part_id: str,
    change: Callable[[Sheet], str],
    holds: Callable[[Sheet], str | None] | None = None,
) -> str | None:
    """One reading edit (Phase 7): ``change`` changes the sheet drawn now and returns the step's label (or raises
    ``reading.Refused``). The result is laid again on the notes, so the rules run with the new decision, and
    ``holds`` says why the settled sheet does not hold what was asked (``None``: it does); then it is stored, the
    record marked ``edited``, and the step written. Returns the label, or ``None`` when nothing changed.
    """
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn, label, settled, after = _settled(part_id, change, holds)
        if after == drawn.text:
            return None
        kept = store.load(part_id)
        record = (
            kept.record
            if kept is not None
            else store.Record(source="algorithm", quarter_ms=drawn.quarter_ms)
        )
        record.edited = True
        record.hands_revision = stored.header.hands_revision
        if settled.quarter_ms != drawn.quarter_ms:
            # Transpose figures (Phase 8): the user named the reference figure; a new AI run keeps it.
            record.quarter_ms, record.reference = settled.quarter_ms, "user"
        store.save(part_id, after, record)
        build.mark_settled(part_id, after)
        build.forget(part_id)
        _record(_Step(label, {}, _sheet_change(drawn.text, after)), part_id)
        return label


def preview_reading(
    part_id: str,
    change: Callable[[Sheet], str],
    holds: Callable[[Sheet], str | None] | None = None,
) -> tuple[str, str]:
    """What :func:`edit_reading` would store, without storing it (the preview of Transpose figures, Phase 8): the
    step's label and the sheet's text."""
    _, label, _, after = _settled(part_id, change, holds)
    return label, after


def _settled(
    part_id: str, change: Callable[[Sheet], str], holds: Callable[[Sheet], str | None] | None
) -> tuple[Any, str, Sheet, str]:
    drawn = build.current(part_id)
    sheet = f1.read(drawn.text)
    known = set(frames.check(sheet))
    names = printed_sheet.names(sheet)
    label = change(sheet)
    settled = build.reapply(
        sheet, pipeline.starting_hands(part_id), renamed=printed_sheet.renamed(sheet, names)
    )
    why = holds(settled) if holds is not None else None
    if why:
        raise reading.Refused(why)
    # A safety net: an edit never leaves the sheet breaking a rule of the product it did not break before.
    broken = [p for p in frames.check(settled) if p not in known]
    if broken:
        raise reading.Refused(f"The sheet would break one of its rules: {broken[0]}.")
    return drawn, label, settled, f1.write(settled, mode="frames")


def apply_stretch(
    part_id: str,
    spliced: Sheet,
    *,
    notes_revision: int,
    start: int,
    end: int,
    words: str,
    usd: float,
    requests: int,
    model: str | None,
    staff: int | None = None,
) -> bool:
    """Store a stretch the AI wrote again (Phase 7, ``job.start_stretch``): the hands of ``spliced`` into
    ``notes.pmn``, the notes of the stretch it left out taken off the page (removed in ``notes.pmn``, as
    :func:`remove_notes` does: the user asked for it, for example single notes instead of octaves), and the sheet,
    settled on them, into ``sheet.f1``, as one step. A sheet the algorithm wrote becomes ``mixed`` (the AI wrote part
    of it: **Enhanced with AI**). Returns ``False`` without writing when the notes changed while the AI worked.
    ``staff`` (1 or 2): a stretch of that hand only (implementation 04, Phase 4); the other hand's figures are not
    the AI's.
    """

    def note(record: store.Record, written: str) -> None:
        record.stretches.append([start, end, words, round(usd, 4), written])

    return _store_written(
        part_id,
        spliced,
        notes_revision=notes_revision,
        start=start,
        end=end,
        usd=usd,
        requests=requests,
        model=model,
        staff=staff,
        label="Enhance a stretch with AI",
        note=note,
    )


def apply_level(
    part_id: str,
    spliced: Sheet,
    *,
    notes_revision: int,
    start: int,
    end: int,
    staff: int | None,
    wrote: list[Any],
    usd: float,
    requests: int,
    model: str | None,
    label: str,
    entry: dict[str, Any],
) -> bool:
    """Store a level run (implementation 04-3, Phase 4, ``job.start_level``): ``spliced`` is the sheet with the notes
    of the hands rewritten replaced, inside the batches accepted, by the AI's (``wrote``). As a stretch: the notes
    left out marked removed and the new ones added in ``notes.pmn`` (:func:`change_notes`), each note in the hand the
    sheet draws it in (notes moved from one hand to the other too), the sheet settled on them with the AI's figures,
    one step of undo (``label``). ``entry`` goes into the record's ``levels`` (the level of each hand, the patterns,
    the plan, the declared lines, the cost). Returns ``False`` without writing when the notes changed meanwhile."""

    def note(record: store.Record, written: str) -> None:
        record.levels.append({**entry, "usd": round(usd, 4), "requests": requests, "written": written})

    return _store_written(
        part_id,
        spliced,
        notes_revision=notes_revision,
        start=start,
        end=end,
        usd=usd,
        requests=requests,
        model=model,
        staff=staff,
        label=label,
        note=note,
        wrote=wrote,
    )


def apply_style(
    part_id: str,
    spliced: Sheet,
    *,
    notes_revision: int,
    start: int,
    end: int,
    staff: int | None,
    wrote: list[Any],
    usd: float,
    requests: int,
    model: str | None,
    label: str,
    entry: dict[str, Any],
) -> bool:
    """Store a Copy this style run (implementation 06, ``job.start_style``) as a level run is stored
    (:func:`apply_level`): ``spliced`` holds the passages accepted, with the marks the code copied; ``start`` and
    ``end`` cover them (the sheet between them is as it was); the AI's figures (``wrote``) printed as set by hand; one
    step of undo (``label``). ``entry`` goes into the record's ``styles``."""

    def note(record: store.Record, written: str) -> None:
        record.styles.append({**entry, "usd": round(usd, 4), "requests": requests, "written": written})

    return _store_written(
        part_id,
        spliced,
        notes_revision=notes_revision,
        start=start,
        end=end,
        usd=usd,
        requests=requests,
        model=model,
        staff=staff,
        label=label,
        note=note,
        wrote=wrote,
    )


def _store_written(
    part_id: str,
    spliced: Sheet,
    *,
    notes_revision: int,
    start: int,
    end: int,
    usd: float,
    requests: int,
    model: str | None,
    staff: int | None,
    label: str,
    note: Callable[[store.Record, str], None],
    wrote: list[Any] | None = None,
) -> bool:
    """The storing of :func:`apply_stretch` and :func:`apply_level`: ``wrote``, the notes whose figures are the AI's
    (by default every note of ``spliced`` in ``[start, end)`` of ``staff``, or of both hands)."""
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None or stored.header.notes_revision != notes_revision:
            return False
        drawn = build.current(part_id)
        kept_places = {(n.frame, n.midi) for n in spliced.notes if start <= n.frame < end}
        shown = {
            (n.frame, n.midi): n.figure for n in f1.read(drawn.text).notes if start <= n.frame < end
        }
        now_places = set(shown)
        quarter = spliced.quarter_ms or drawn.quarter_ms or 500.0
        added = [
            n
            for n in spliced.notes
            if start <= n.frame < end and (n.frame, n.midi) not in now_places
        ]
        gone = change_notes(
            stored, now_places - kept_places, added, quarter, printed=build.is_printed(drawn.text)
        )
        by_id = {event.id: event for event in stored.events if event.id is not None}
        notes = events_file.notes_from_events(stored.events)
        hands = build.hands_of_sheet(spliced, notes)
        was = {i: (e.hand, e.hand_guessed) for i, e in by_id.items()}
        complete = saved_hands.hands_complete(stored.events)
        for note_id, side in hands.items():
            event = by_id.get(note_id)
            if event is None:
                continue
            # Every note the sheet holds gets its hand when the hands were never saved as a whole; else the
            # changed ones.
            if not complete or event.hand != side or event.hand_guessed:
                event.hand, event.hand_guessed = side, False
        changes = {
            i: (*was[i], e.hand, e.hand_guessed)
            for i, e in by_id.items()
            if (e.hand, e.hand_guessed) != was[i]
        }
        revision = stored.header.hands_revision
        if changes or gone:
            revision = _write_hands(
                part_id, stored, before=stored.header, hands=bool(changes), notes=bool(gone)
            ).header.hands_revision
        notes_now = pipeline.starting_hands(part_id)
        settled = build.reapply(spliced, notes_now)
        # The figures the AI wrote are the ones the sheet prints, as set by hand, where the rule now gives another
        # one: the notes may have changed under them (a chord without its octave is shorter), and the user's words
        # may ask to keep the figures or to set others. A note the AI wrote that the rule makes a grace note is
        # written as the AI wrote it, unless it was a grace note already. Notes are found a frame or two away too
        # (the drawn column of a chord moves when its first note is taken off).
        wrote_figures = {
            (n.frame, n.midi): n.figure
            for n in (
                wrote
                if wrote is not None
                else [n for n in spliced.notes if start <= n.frame < end and staff in (None, n.staff)]
            )
            if n.figure in FIGURES
        }
        graces = {
            (n.frame, n.midi)
            for n in f1.read(drawn.text).notes
            if n.grace and start <= n.frame < end
        }

        def written(place: tuple[int, int]) -> tuple[int | None, tuple[int, int]]:
            for d in (0, -1, -2, 1, 2):
                near = (place[0] + d, place[1])
                if near in wrote_figures:
                    return wrote_figures[near], near
            return None, place

        fixed = 0
        for n in settled.notes:
            if n.covered or n.frame is None:
                continue
            figure, place = written((n.frame, n.midi))
            if figure is None or (n.grace and place in graces):
                continue
            if n.grace or n.figure != figure:
                n.figure, n.fixed, n.grace_rule = figure, True, None
                fixed += 1
        if fixed:
            settled = build.reapply(settled, notes_now)
        after = f1.write(settled, mode="frames")
        kept = store.load(part_id)
        record = (
            kept.record
            if kept is not None
            else store.Record(source="algorithm", quarter_ms=drawn.quarter_ms)
        )
        if record.source == "algorithm":
            record.source = "mixed"
        record.edited = record.edited or fixed > 0
        record.usd += usd
        record.requests += requests
        record.model = model or record.model
        note(record, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        record.hands_revision = revision
        store.save(part_id, after, record)
        build.forget(part_id)
        _record(_Step(label, changes, _sheet_change(drawn.text, after), gone), part_id)
        return True


def change_notes(
    stored: Any,
    left: set[tuple[int, int]],
    added: list[Any],
    quarter_ms: float,
    *,
    printed: bool = False,
) -> dict[int, tuple[bool, bool]]:
    """Notes the AI left out and added (a stretch, Phase 7; the rules of simplicity of a whole run, implementation 04,
    Phase 3), changed in ``stored.events`` (not written): the live notes at the drawn columns and keys ``left``
    marked removed, as :func:`remove_notes` does; each note of ``added`` (sheet notes) a new note at the onset of the
    column it joins (or of its frame), as long as its measured length or its figure, in the hand of its staff, as
    loud as the notes of its column. Returns the step's ``note id -> (removed before, removed after)``: undo takes
    the added notes off again and puts the others back. ``printed``: the columns are the print's (a sheet read from a
    print, as :func:`_notes_at`)."""
    by_id = {event.id: event for event in stored.events if event.id is not None}
    at = _notes_at(stored.events, printed=printed)
    gone = {i: (False, True) for place in left for i in at.get(place, []) if not by_id[i].removed}
    for i in gone:
        by_id[i].removed = True
    onset: dict[int, float] = {}
    loud: dict[int, list[int]] = {}
    for (column, _), ids in at.items():
        onset[column] = min([onset.get(column, float("inf"))] + [by_id[i].start for i in ids])
        loud.setdefault(column, []).extend(by_id[i].velocity for i in ids)
    every = [e.velocity for e in stored.events if not e.removed]
    next_id = max([stored.header.next_id, *(i + 1 for i in by_id)])
    for n in sorted(added, key=lambda n: (n.frame, n.midi)):
        begin = onset.get(n.frame, n.frame * FRAME_MS / 1000)
        length = n.len_ms or nominal_ms(n.figure if n.figure in FIGURES else 8, quarter_ms)
        velocity = loud.get(n.frame) or every
        stored.events.append(
            NoteEvent(
                id=next_id,
                midi_note=n.midi,
                start=begin,
                end=begin + length / 1000,
                velocity=int(np.median(velocity)) if velocity else 64,
                hand="right" if n.staff == 1 else "left",
            )
        )
        gone[next_id] = (True, False)
        next_id += 1
    stored.events.sort(key=lambda event: (event.start, event.midi_note))
    return gone


def record_run(part_id: str, gone: dict[int, tuple[bool, bool]], plain: str, after: str) -> None:
    """The steps start again after a whole AI run (it wrote the hands and the sheet again), with one step when the
    run left out or added notes (implementation 04, Phase 3): its undo puts those notes back as they were, and the
    sheet back to ``plain`` (the AI's sheet laid on the notes without its changes); redo makes them again.
    """
    forget(part_id)
    if gone:
        _record(_Step(RUN_LABEL, {}, _sheet_change(plain, after), gone), part_id)


@dataclass(frozen=True)
class Transposed:
    label: str
    #: Notes moved, and notes that would leave the 88 keys (taken off the page).
    moved: int
    outside: int
    #: The sheet as it is (or would be, for a preview) after the move.
    text: str


def transpose_notes(part_id: str, semitones: int, *, preview: bool = False) -> Transposed:
    """Transpose notes (Phase 8, the sheet toolbox): every note of the part ``semitones`` higher, in ``notes.pmn``,
    and the stored sheet with it (its armaduras moved, the decisions kept on their notes, the clefs fitted where a
    note reads four ledger lines or more from its staff). No time moves and each note keeps its hand. A note that
    would leave the 88 keys is taken off the page. One step; ``preview`` writes nothing."""
    if not semitones:
        raise reading.Refused("Choose two different keys.")
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        keys: dict[int, tuple[int, int]] = {}
        gone: dict[int, tuple[bool, bool]] = {}
        moved = 0
        for event in stored.events:
            if event.id is None:
                continue
            target = event.midi_note + semitones
            if LOWEST_MIDI <= target <= HIGHEST_MIDI:
                keys[event.id] = (event.midi_note, target)
                event.midi_note = target
                moved += not event.removed
            elif not event.removed:
                gone[event.id] = (False, True)
                event.removed = True
        sheet = f1.read(drawn.text)
        names = printed_sheet.names(sheet)
        reading.transpose_sheet(sheet, semitones)
        notes = events_file.notes_from_events(stored.events)
        settled = build.reapply(
            sheet, starting(part_id, notes), renamed=printed_sheet.renamed(sheet, names)
        )
        build.fit_clefs(settled, reading.far_notes(settled))
        short_clefs(settled)  # the shortest stretch of a clef, also where the far notes were fitted (04-7)
        after = f1.write(settled, mode="frames")
        steps = abs(semitones)
        label = f"Transpose {steps} semitone{'' if steps == 1 else 's'} {'up' if semitones > 0 else 'down'}"
        if preview:
            return Transposed(label, moved, len(gone), after)
        saved = _write_hands(part_id, stored, before=stored.header, hands=False, notes=True)
        kept = store.load(part_id)
        record = (
            kept.record
            if kept is not None
            else store.Record(source="algorithm", quarter_ms=drawn.quarter_ms)
        )
        record.edited = True
        record.hands_revision = saved.header.hands_revision
        store.save(part_id, after, record)
        build.forget(part_id)
        _record(_Step(label, {}, _sheet_change(drawn.text, after), gone, keys), part_id)
        return Transposed(label, moved, len(gone), after)


@dataclass(frozen=True)
class Shifted:
    label: str
    moved: int
    #: The refs of the moved notes after the move (``"<frame>:<midi>"``), so the page keeps them picked.
    refs: list[str]


def _steps_words(semitones: int) -> str:
    size = abs(semitones)
    if size % 2 == 0:
        words = "a tone" if size == 2 else f"{size // 2} tones"
    else:
        words = "a semitone" if size == 1 else f"{size} semitones"
    return f"{words} {'up' if semitones > 0 else 'down'}"


def shift_notes(part_id: str, refs: list[str], semitones: int) -> Shifted:
    """The picked notes ``semitones`` higher (the note toolbox's +1 and -1 of a semitone or a tone, the user's
    request of 2026-10-30): their keys in ``notes.pmn``, each in its hand, and the stored sheet with them (the
    decisions stay on their notes, the spelling and the clefs by the rule). No time moves and no other note. Refused
    when a note would leave the 88 keys. One step; undo puts the keys back."""
    if not semitones:
        raise reading.Refused("Choose how far to move the notes.")
    places = {place for place in (_ref(ref) for ref in refs) if place is not None}
    if not places:
        raise reading.Refused("Pick notes first.")
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        is_printed = build.is_printed(drawn.text)
        at = _notes_at(stored.events, printed=is_printed)
        ids = {i for place in places for i in at.get(place, [])}
        if not ids:
            raise reading.Refused("These notes are not on the sheet any more.")
        by_id = {event.id: event for event in stored.events if event.id is not None}
        if any(not LOWEST_MIDI <= by_id[i].midi_note + semitones <= HIGHEST_MIDI for i in ids):
            raise reading.Refused("A note would leave the 88 keys.")
        keys: dict[int, tuple[int, int]] = {}
        for i in ids:
            keys[i] = (by_id[i].midi_note, by_id[i].midi_note + semitones)
            by_id[i].midi_note += semitones
        sheet = f1.read(drawn.text)
        names = printed_sheet.names(sheet)
        reading.transpose_sheet(sheet, semitones, places)
        notes = events_file.notes_from_events(stored.events)
        # The moved notes take the spelling rule; on a printed sheet the others keep the print's names.
        settled = build.reapply(
            sheet, starting(part_id, notes), renamed=printed_sheet.renamed(sheet, names)
        )
        build.fit_clefs(settled, reading.far_notes(settled))
        after = f1.write(settled, mode="frames")
        saved = _write_hands(part_id, stored, before=stored.header, hands=False, notes=True)
        kept = store.load(part_id)
        record = (
            kept.record
            if kept is not None
            else store.Record(source="algorithm", quarter_ms=drawn.quarter_ms)
        )
        record.edited = True
        record.hands_revision = saved.header.hands_revision
        store.save(part_id, after, record)
        build.forget(part_id)
        count = len(ids)
        label = f"Move {'the note' if count == 1 else f'{count} notes'} {_steps_words(semitones)}"
        _record(_Step(label, {}, _sheet_change(drawn.text, after), {}, keys), part_id)
        now = _notes_at(stored.events, printed=is_printed)
        moved = sorted(f"{frame}:{midi}" for (frame, midi), found in now.items() if ids & set(found))
        return Shifted(label, count, moved)


def starting(part_id: str, notes: Any) -> Any:
    """The starting hands of the part (the saved hands, the hand split for the rest) for ``notes`` not yet saved:
    the same ids, so the hands of the notes as they are now are laid on them."""
    now = pipeline.starting_hands(part_id)
    by_id = {int(i): h for i, h in zip(now.id, now.hand)}
    notes.hand = np.array(
        [by_id.get(int(i), h) for i, h in zip(notes.id, notes.hand)], dtype=np.int8
    )
    return notes.live()


def add_note(part_id: str, frame: int, midi: int, hand: str, length_ms: float | None) -> str:
    """A note added on the keyboard panel (Phase 8): into ``notes.pmn`` at the onset of the drawn column ``frame``
    (or at the frame itself when no column is there), in ``hand``, ``length_ms`` long (``None``: a negra of the
    reference figure). One step; undo takes it off again."""
    if hand not in HANDS:
        raise ValueError(f"No hand {hand!r}")
    if not LOWEST_MIDI <= midi <= HIGHEST_MIDI:
        raise reading.Refused("That key is not on the piano.")
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        at = _notes_at(stored.events, printed=build.is_printed(drawn.text))
        by_id = {event.id: event for event in stored.events if event.id is not None}
        if at.get((frame, midi)):
            raise reading.Refused("That key is already struck there.")
        column = [by_id[i].start for (f, _), ids in at.items() if f == frame for i in ids]
        begin = min(column) if column else frame * FRAME_MS / 1000
        quarter = drawn.quarter_ms or 500.0
        length = (length_ms if length_ms and length_ms > 0 else quarter) / 1000
        inside = [e.velocity for e in stored.events if not e.removed and abs(e.start - begin) < 4.0]
        next_id = max([stored.header.next_id, *(i + 1 for i in by_id)])
        stored.events.append(
            NoteEvent(
                id=next_id,
                midi_note=midi,
                start=begin,
                end=begin + length,
                velocity=int(np.median(inside)) if inside else 64,
                hand=hand,
            )
        )
        stored.events.sort(key=lambda event: (event.start, event.midi_note))
        saved = _write_hands(part_id, stored, before=stored.header, hands=True, notes=True)
        sheet_change = None
        kept = store.load(part_id)
        if kept is not None and kept.record.decided:
            after = f1.write(
                build.reapply(f1.read(drawn.text), pipeline.starting_hands(part_id)), mode="frames"
            )
            kept.record.hands_revision = saved.header.hands_revision
            store.save(part_id, after, kept.record)
            build.mark_settled(part_id, after)
            sheet_change = _sheet_change(drawn.text, after)
        build.forget(part_id)
        label = "Add a note"
        _record(_Step(label, {}, sheet_change, {next_id: (True, False)}), part_id)
        return label


# ------------------------------------------------------------------ the main pentagrama (implementation 08, Phase 5)


def _clef_in(sheet: Sheet, staff: int, frame: int) -> str:
    """The clef of ``staff`` in force at ``frame`` (the pentagrama extra: its own, else the clef of its hand)."""
    if staff == 3:
        hand = sheet.extra_staff.hand if sheet.extra_staff is not None else 2
        clef = sheet.clefs.get(3) or reading.OWN_CLEF.get(hand or 2, "F4")
    else:
        clef = sheet.clefs.get(staff, reading.OWN_CLEF[staff])
    for f, st, c in sorted(sheet.clef_changes, key=lambda c: c[0]):
        if st == staff and f <= frame:
            clef = c
    return clef


def _sounding_ms(n: Any, quarter_ms: float) -> float:
    """How long a printed note sounds: its figure, with its puntillos and its tuplet (a grace note: ``GRACE_MS``)."""
    if n.grace:
        return GRACE_MS
    figure = n.figure if n.figure in FIGURES and n.figure else 4
    length = nominal_ms(figure, quarter_ms) * (2 - 0.5**n.dots)
    if n.tuplet:
        try:
            played, time = (int(v) for v in str(n.tuplet).split("/"))
            length *= time / played
        except ValueError:
            pass
    return length


def _picked_staff(sheet: Sheet, refs: list[str], hand: int) -> tuple[bool, list[int]]:
    """What a pick of **Keep this staff** keeps: ``True`` the pentagrama extra (heads ``"<frame>:<midi>:3"``),
    ``False`` the hand's own staff (heads of ``hand``), and the frames picked."""
    extra = {(n.frame, n.midi) for n in sheet.notes if n.staff == 3 and not n.stem2}
    heads = {(n.frame, n.midi, n.staff) for n in sheet.notes if n.staff in (1, 2) and not n.stem2}
    kinds: set[bool] = set()
    frames_picked: list[int] = []
    for ref in refs:
        parts = ref.split(":")
        try:
            frame, midi = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            raise reading.Refused("Pick a note of one of the two staves.") from None
        if len(parts) == 3 and parts[2] == "3" and (frame, midi) in extra:
            kinds.add(True)
        elif len(parts) == 2 and (frame, midi, hand) in heads:
            kinds.add(False)
        else:
            raise reading.Refused("Pick a note of one of the two staves of this hand.")
        frames_picked.append(frame)
    if not kinds:
        raise reading.Refused("Pick a note of the staff to keep.")
    if len(kinds) > 1:
        raise reading.Refused("Pick the notes of one staff.")
    return kinds.pop(), frames_picked


def main_staff(part_id: str, refs: list[str]) -> str:
    """**Keep this staff** (implementation 08, Phase 5, decision 6): of the two staves of the hand of the pentagrama
    extra (``Sheet.extra_staff.hand``), the one of the picked notes is kept over the whole passage of each pick
    (:func:`.printed.passages`: the consecutive compases that hold notes of the pentagrama extra), and the other one
    goes:

    * the hand's own staff kept: the notes of the pentagrama extra of the passage go from the sheet (they never
      sounded: ``notes.pmn`` does not change);
    * the pentagrama extra kept: the hand's notes of the passage go from ``notes.pmn`` and from the sheet, and the
      notes of the pentagrama extra become live notes of that hand in ``notes.pmn`` (at the onset of their column,
      as long as their figure) and notes of the hand's staff in the sheet: their figures, stems, beam groups and
      names as printed, and the clefs they were printed in.

    When no note of the pentagrama extra is left, the sheet has none (``extra_staff`` and its clef go). One step
    (the notes removed and added, and the sheet), which undo takes back whole. Refused (``reading.Refused``) on a
    sheet not read from a print, or a pick outside a passage."""
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        sheet = f1.read(drawn.text)
        if not sheet.printed:
            raise reading.Refused("Only a sheet read from a PDF has another staff to keep.")
        if sheet.extra_staff is None or not any(n.staff == 3 for n in sheet.notes):
            raise reading.Refused("This sheet has no other staff.")
        hand = sheet.extra_staff.hand or 2
        side = "right" if hand == 1 else "left"
        keep_extra, picked = _picked_staff(sheet, refs, hand)
        spans = printed_sheet.passages(sheet)
        chosen = [(a, b) for a, b in spans if any(a <= f <= b for f in picked)]
        if any(not any(a <= f <= b for a, b in spans) for f in picked):
            raise reading.Refused("This note is not in a passage with another staff.")

        def inside(frame: int | None) -> bool:
            return frame is not None and any(a <= frame <= b for a, b in chosen)

        known = set(frames.check(sheet))
        gone: dict[int, tuple[bool, bool]] = {}
        if keep_extra:
            notes = events_file.notes_from_events(stored.events)
            live = notes.live()
            column = note_columns(live.on_ms, printed=True)
            drawn_hand = build.hands_of_sheet(sheet, notes)
            by_id = {event.id: event for event in stored.events if event.id is not None}
            onset: dict[int, float] = {}
            loud: dict[int, list[int]] = {}
            for i in range(len(live)):
                note_id, col = int(live.id[i]), int(column[i])
                onset[col] = min(onset.get(col, float("inf")), by_id[note_id].start)
                loud.setdefault(col, []).append(by_id[note_id].velocity)
                if inside(col) and drawn_hand.get(note_id) == side and not by_id[note_id].removed:
                    gone[note_id] = (False, True)
            for note_id in gone:
                by_id[note_id].removed = True
            every = [e.velocity for e in stored.events if not e.removed]
            quarter = sheet.quarter_ms or drawn.quarter_ms or 500.0
            next_id = max([stored.header.next_id, *(i + 1 for i in by_id)])
            seen: set[tuple[int, int]] = set()
            for n in sorted(
                (n for n in sheet.notes if n.staff == 3 and not n.stem2 and inside(n.frame)),
                key=lambda n: (n.frame, n.midi),
            ):
                if (n.frame, n.midi) in seen:
                    continue
                seen.add((n.frame, n.midi))
                begin = onset.get(n.frame, n.frame * FRAME_MS / 1000)
                velocity = loud.get(n.frame) or every
                stored.events.append(
                    NoteEvent(
                        id=next_id,
                        midi_note=n.midi,
                        start=begin,
                        end=begin + _sounding_ms(n, quarter) / 1000,
                        velocity=int(np.median(velocity)) if velocity else 64,
                        hand=side,
                    )
                )
                gone[next_id] = (True, False)
                next_id += 1
            stored.events.sort(key=lambda event: (event.start, event.midi_note))
            # The sheet: the hand's notes of the passage go, the extra's become the hand's, in the clefs they were
            # printed in (the hand's own clef again after the passage).
            changes = list(sheet.clef_changes)
            start = min((n.frame for n in sheet.notes if n.frame is not None), default=0)
            for a, b in chosen:
                mine = sorted(n.frame for n in sheet.notes if n.staff == 3 and inside(n.frame) and a <= n.frame <= b)
                after = sorted(n.frame for n in sheet.notes if n.staff == hand and n.frame > b)
                if not mine:
                    continue
                first = mine[0]
                back = _clef_in(sheet, hand, after[0]) if after else None
                changes = [c for c in changes if not (c[1] == hand and a <= c[0] <= b)]
                changes = [
                    (c[0], hand, c[2]) if c[1] == 3 and a <= c[0] <= b else c for c in changes
                ]
                if first <= start:  # the passage starts the sheet: the extra's clef is the hand's first one
                    sheet.clefs[hand] = _clef_in(sheet, 3, first)
                else:
                    changes.append((first, hand, _clef_in(sheet, 3, first)))
                if back is not None and not any(c[1] == hand and c[0] == after[0] for c in changes):
                    changes.append((after[0], hand, back))
            sheet.clef_changes = [c for c in changes if c[1] != hand] + collapse_clefs(
                [c for c in changes if c[1] == hand],
                {hand: sheet.clefs.get(hand, reading.OWN_CLEF[hand])},
            )
            sheet.notes = [
                replace(n, staff=hand) if n.staff == 3 and inside(n.frame) else n
                for n in sheet.notes
                if not (n.staff == hand and inside(n.frame))
            ]
        else:
            sheet.notes = [n for n in sheet.notes if not (n.staff == 3 and inside(n.frame))]
            sheet.clef_changes = [
                c for c in sheet.clef_changes if not (c[1] == 3 and inside(c[0]))
            ]
        if not any(n.staff == 3 for n in sheet.notes):
            sheet.extra_staff = None
            sheet.clefs.pop(3, None)
            sheet.clef_changes = [c for c in sheet.clef_changes if c[1] != 3]
        # Laid on the notes as they will be, and checked, before anything is written.
        settled = build.reapply(sheet, starting(part_id, events_file.notes_from_events(stored.events)))
        broken = [p for p in frames.check(settled) if p not in known]
        if broken:  # pragma: no cover - a safety net, as the reading edits have
            raise reading.Refused(f"The sheet would break one of its rules: {broken[0]}.")
        revision = stored.header.hands_revision
        if gone:
            revision = _write_hands(
                part_id, stored, before=stored.header, hands=True, notes=True
            ).header.hands_revision
        after_text = f1.write(settled, mode="frames")
        kept = store.load(part_id)
        record = (
            kept.record
            if kept is not None
            else store.Record(source="algorithm", quarter_ms=drawn.quarter_ms, printed=True)
        )
        record.edited = True
        record.hands_revision = revision
        store.save(part_id, after_text, record)
        build.mark_settled(part_id, after_text)
        build.forget(part_id)
        word = printed_sheet.extra_place(f1.read(drawn.text))[0 if keep_extra else 1]
        label = f"Keep the {word} staff of the {side} hand"
        _record(_Step(label, {}, _sheet_change(drawn.text, after_text), gone), part_id)
        return label


#: The most copies one note may become (a negra into eight fusas, a redonda into sixteen semicorcheas).
MOST_COPIES = 16


def _places(refs: list[str]) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for ref in refs:
        try:
            frame, midi = ref.split(":")
            out.add((int(frame), int(midi)))
        except ValueError:
            continue
    return out


Plan = Callable[[Sheet, float], tuple[set[tuple[int, int]], list[Any], int, str, list[set[tuple[int, int]]]]]


def _rewrite(part_id: str, plan: Plan) -> str:
    """A change of notes of the note toolbox (Duplicate, Unite): ``plan(sheet, quarter_ms)`` returns the drawn notes
    taken off, the notes written instead (sheet notes with their figure and length), their figure, the step's label,
    and the beam groups to make (the copies of one note, joined: the user, 2026-10-30). The notes go into ``notes.pmn`` (the piano matrix notation) through :func:`change_notes`, in the hand of
    their staff, as loud as their column; the sheet prints the new notes with ``figure`` set by hand. One step."""
    with pipeline.piece_lock(part_id):
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        drawn = build.current(part_id)
        sheet = f1.read(drawn.text)
        quarter = drawn.quarter_ms or sheet.quarter_ms or 500.0
        places, added, figure, label, groups = plan(sheet, quarter)
        gone = change_notes(stored, places, added, quarter, printed=build.is_printed(drawn.text))
        saved = _write_hands(part_id, stored, before=stored.header, hands=True, notes=True)
        sheet_change = None
        kept = store.load(part_id)
        if kept is not None and kept.record.decided:
            # The notes taken off leave the stored reading first, so a new note at the same frame and key does not
            # keep the old figure; every new note then prints the figure asked, as set by hand. A second stem goes
            # with its head; a note of the pentagrama extra at the same place is not a note of a hand: it stays.
            without = replace(
                sheet,
                notes=[
                    n
                    for n in sheet.notes
                    if (n.frame, n.midi) not in places or n.staff not in (1, 2)
                ],
            )
            laid = build.reapply(without, pipeline.starting_hands(part_id))
            mine = {(n.frame, n.midi) for n in added}
            fresh = max((n.beam for n in laid.notes if n.beam is not None), default=0) + 1
            beam_of: dict[tuple[int, int], int] = {}
            for k, group in enumerate(g for g in groups if len({f for f, _ in g}) > 1 and figure >= 8):
                for place in group:
                    beam_of[place] = fresh + k
            laid = replace(
                laid,
                notes=[
                    replace(n, figure=figure, fixed=True, beam=beam_of.get((n.frame, n.midi), n.beam))
                    if (n.frame, n.midi) in mine
                    else n
                    for n in laid.notes
                ],
            )
            after = f1.write(laid, mode="frames")
            kept.record.hands_revision = saved.header.hands_revision
            store.save(part_id, after, kept.record)
            build.mark_settled(part_id, after)
            sheet_change = _sheet_change(drawn.text, after)
        build.forget(part_id)
        _record(_Step(label, {}, sheet_change, gone), part_id)
        return label


def _usable(sheet: Sheet, refs: list[str]) -> list[Any]:
    """The picked heads of the hands (not a second stem, not the pentagrama extra), not grace, not covered."""
    picked = _places(refs)
    return [
        n
        for n in sheet.notes
        if (n.frame, n.midi) in picked
        and n.staff in (1, 2)
        and not n.stem2
        and not n.grace
        and not n.covered
    ]


def duplicate_notes(part_id: str, refs: list[str], figure: int) -> str:
    """**Duplicate** (the user, 2026-10-30): each picked note becomes the same key played again and again at the
    shorter ``figure``, filling the time of its own figure (a negra into two corcheas, four semicorcheas, eight
    fusas). One step; undo puts the note back."""
    if figure not in FIGURES:
        raise ValueError(f"No figure {figure!r}")

    def plan(sheet: Sheet, quarter: float) -> tuple[set[tuple[int, int]], list[Any], int, str, list[set[tuple[int, int]]]]:
        notes = _usable(sheet, refs)
        if not notes:
            raise reading.Refused("Pick the notes to duplicate first.")
        added, copies = [], 0
        # The copies of one chord (a hand at a column) are one beam group.
        groups: dict[tuple[int, int], set[tuple[int, int]]] = {}
        for n in notes:
            if not n.figure or figure <= n.figure:
                raise reading.Refused("Duplicate into a figure shorter than the note's own.")
            copies = figure // n.figure
            if copies > MOST_COPIES:
                raise reading.Refused(f"At most {MOST_COPIES} copies of one note.")
            length = nominal_ms(figure, quarter)
            for k in range(copies):
                at = n.frame + round(k * length / FRAME_MS)
                added.append(replace(n, frame=at, figure=figure, len_ms=length, beam=None, fixed=True))
                groups.setdefault((n.staff, n.frame), set()).add((at, n.midi))
        what = "a note" if len(notes) == 1 else f"{len(notes)} notes"
        label = f"Duplicate {what} into {copies} {NAMES[figure]}s"
        return {(n.frame, n.midi) for n in notes}, added, figure, label, list(groups.values())

    return _rewrite(part_id, plan)


def united_figure(written: float, measured: float) -> int:
    """The figure of united chords: ``written`` is the sum of their figures in negras, ``measured`` the time they fill
    in the recording, in negras. The sum when it is a figure (0.5 + 0.5: a negra); else the figure just below or just
    above it that is nearer to the measured time (0.5 + 1 played as 1.1 negras: a negra; as 1.6: a blanca)."""
    exact = [f for f in FIGURES if abs(4 / f - written) < 1e-6]
    if exact:
        return exact[0]
    below = [f for f in FIGURES if 4 / f < written]
    above = [f for f in FIGURES if 4 / f > written]
    near = [f for f in (min(below, default=None), max(above, default=None)) if f is not None]
    return min(near, key=lambda f: abs(math.log2(4 / f) - math.log2(max(measured, 1e-6))))


def unite_notes(part_id: str, refs: list[str]) -> str:
    """**Unite** (the user, 2026-10-30), the opposite of Duplicate: the picked notes are consecutive chords of one
    staff with the same keys (two semicorcheas of Mi4, or a corchea and a negra); they become one chord at the first
    one's place, of the figure that fills their time. Any figures and any number of chords (the user, 2026-10-30: a
    figure is never a reason to refuse): the sum of their figures when it is a figure (two corcheas: a negra), or else
    the figure just below or just above that sum that is nearer to the time the chords fill in the recording (from
    the first one to the next note of the hand). The sheet has no puntillos. One step."""

    def plan(sheet: Sheet, quarter: float) -> tuple[set[tuple[int, int]], list[Any], int, str, list[set[tuple[int, int]]]]:
        notes = _usable(sheet, refs)
        staffs = {n.staff for n in notes}
        if len(staffs) != 1:
            raise reading.Refused("Pick notes of one hand to unite.")
        columns: dict[int, list[Any]] = {}
        for n in notes:
            columns.setdefault(n.frame, []).append(n)
        frames = sorted(columns)
        if len(frames) < 2:
            raise reading.Refused("Pick two or more notes that follow one another to unite them.")
        keys = {tuple(sorted(n.midi for n in columns[f])) for f in frames}
        if len(keys) != 1:
            raise reading.Refused("The notes to unite must be the same keys.")
        staff = next(iter(staffs))
        hand = sorted({n.frame for n in sheet.notes if n.staff == staff and not n.grace})
        between = {f for f in hand if frames[0] < f < frames[-1]}
        if between - set(frames):
            raise reading.Refused("The notes to unite must follow one another, with no other note between them.")
        # The time the chords fill in the recording: from the first one to the next note of the hand.
        after = next((f for f in hand if f > frames[-1]), None)
        last = max((n.figure or 4) for n in columns[frames[-1]])
        span = (frames[-1] - frames[0]) * FRAME_MS + (
            (after - frames[-1]) * FRAME_MS if after is not None else nominal_ms(last, quarter)
        )
        # The sum of the written figures, in negras (a chord's longest figure); a chord without one, its own time.
        written = 0.0
        for k, f in enumerate(frames):
            figure = min((n.figure for n in columns[f] if n.figure), default=None)
            if figure is not None:
                written += 4 / figure
            else:
                end = frames[k + 1] if k + 1 < len(frames) else (after if after is not None else f + 1)
                written += (end - f) * FRAME_MS / quarter
        united = united_figure(written, span / quarter)
        length = nominal_ms(united, quarter)
        added = [replace(n, figure=united, len_ms=length, beam=None, fixed=True) for n in columns[frames[0]]]
        label = f"Unite {len(frames)} chords into a {NAMES[united]}"
        return {(n.frame, n.midi) for n in notes}, added, united, label, []

    return _rewrite(part_id, plan)


def _saved(hand: str | None, guessed: bool) -> str | None:
    """The hand a person or the AI decided, or ``None``: a guessed hand (``save_edit``'s quick rule fills the notes
    without one once the hands were saved as a whole) is no decision, the split decides it."""
    return None if guessed else hand


def _walk(part_id: str, to: str) -> str | None:
    back = to == "undo"
    with pipeline.piece_lock(part_id):
        log = _load(part_id)
        steps = log.done if back else log.undone
        if not steps:
            return None
        step = steps.pop()
        if step.versions is not None:
            # A paste: the snapshot of the other side put back; the state left is kept as the next one.
            undo_to, redo_to = step.versions
            kept = part_history.restore(part_id, undo_to if back else redo_to)
            step.versions = [undo_to, kept] if back else [kept, redo_to]
            build.forget(part_id)
            (log.undone if back else log.done).append(step)
            _save(part_id, log)
            return step.label
        stored = pipeline.load_note_events(part_id)
        if stored is None:
            raise FileNotFoundError("This part has no notes.")
        header = stored.header
        by_id = {event.id: event for event in stored.events if event.id is not None}
        changed = False
        for note_id, (hand_before, guessed_before, hand_after, guessed_after) in step.hands.items():
            event = by_id.get(note_id)
            now = (hand_after, guessed_after) if back else (hand_before, guessed_before)
            then = (hand_before, guessed_before) if back else (hand_after, guessed_after)
            # Only a note still as the step left it: a hand changed by something else since stays.
            if event is None or _saved(event.hand, event.hand_guessed) != _saved(*now):
                continue
            event.hand, event.hand_guessed = then
            changed = True
        put_back = False
        for note_id, (key_before, key_after) in step.keys.items():
            event = by_id.get(note_id)
            if event is None or event.midi_note != (key_after if back else key_before):
                continue
            event.midi_note = key_before if back else key_after
            put_back = True
        for note_id, (removed_before, removed_after) in step.removed.items():
            event = by_id.get(note_id)
            now_removed = removed_after if back else removed_before
            if event is None or bool(event.removed) != now_removed:
                continue
            event.removed = removed_before if back else removed_after
            put_back = True
        revision = header.hands_revision
        if changed or put_back:
            revision = _write_hands(
                part_id, stored, before=header, hands=changed, notes=put_back
            ).header.hands_revision

        kept = store.load(part_id)
        change = step.sheet
        if (
            change is not None
            and kept is not None
            and kept.record.hands_revision == header.hands_revision
        ):
            # Patched only when sheet.f1 is the one the step left, for the hands it left: otherwise it is laid again
            # on the hands when drawn.
            expected, wanted, ops = (
                (change["after"], change["before"], change["back"])
                if back
                else (change["before"], change["after"], change["forward"])
            )
            if _hash(kept.text) == expected:
                text = "".join(_apply(kept.text.splitlines(keepends=True), ops))
                if _hash(text) == wanted:
                    kept.record.hands_revision = revision
                    store.save(part_id, text, kept.record)
        build.forget(part_id)
        (log.undone if back else log.done).append(step)
        _save(part_id, log)
        return step.label


@dataclass(frozen=True)
class Pasted:
    label: str
    #: Where the passage went and how long it is, in ms of the part.
    at_ms: float
    length_ms: float
    #: The notes it put in, the notes after it that moved, the notes of a stretch pasted over that went.
    notes_in: int = 0
    notes_moved: int = 0
    notes_removed: int = 0


def paste_passage(
    part_id: str,
    source: str,
    from_ms: float,
    to_ms: float,
    *,
    at_ms: float,
    replace_to_ms: float | None = None,
) -> Pasted:
    """Paste ``[from_ms, to_ms)`` of the part ``source`` into this part at ``at_ms`` (or over ``[at_ms,
    replace_to_ms)``): one step, whose undo puts the part back as it was. Raises ``paste.PasteError``.
    """
    passage = paste.read_passage(source, from_ms, to_ms)
    done = paste.paste(part_id, passage, at_ms=at_ms, replace_to_ms=replace_to_ms)
    build.forget(part_id)
    seconds = done.length_ms / 1000
    length = f"{seconds:.1f} s" if seconds < 10 else f"{round(seconds)} s"
    label = f"Paste {length} over a stretch" if replace_to_ms is not None else f"Paste {length}"
    record_version(part_id, label, done.before_version)
    return Pasted(
        label, done.at_ms, done.length_ms, done.notes_in, done.notes_moved, done.notes_removed
    )


def take_out(part_id: str, start: int, end: int) -> tuple[str, int]:
    """**Delete the frames** of the range toolbox (the user, 2026-10-30): the columns ``[start, end)`` taken out of
    the part as if that stretch had never been recorded nor transcribed: its notes go from ``notes.pmn``, its audio
    becomes cuts (the Audio step can restore them), and everything after moves earlier (:func:`paste.cut`, the cut a
    part split makes). One step, whose undo puts the part back as it was. Returns the label and the notes taken out.
    Raises ``paste.PasteError``."""
    if end <= start:
        raise paste.PasteError("Mark a stretch first.")
    done = paste.cut(part_id, start * FRAME_MS, end * FRAME_MS)
    build.forget(part_id)
    seconds = (done.to_ms - done.from_ms) / 1000
    length = f"{seconds:.1f} s" if seconds < 10 else f"{round(seconds)} s"
    label = f"Take out {length}"
    record_version(part_id, label, done.before_version)
    return label, done.notes_removed


def record_version(part_id: str, label: str, before_version: int) -> None:
    """One step for a change that kept the part as it was as a snapshot of its history (a paste, a promotion of
    Record in Sheet): its undo puts that snapshot back."""
    with pipeline.piece_lock(part_id):
        _record(_Step(label, versions=[before_version, 0]), part_id)


#: The step of **Revert** in the panel of an AI run (the user, 2026-10-30).
REVERT_LABEL = "Revert the AI run"


def snapshot_before_run(part_id: str) -> int:
    """The part as it is before an AI run, kept as a snapshot of its history (notes, sheet, audio timeline): the
    number :func:`revert_run` puts back (the user, 2026-10-30: every change of a run can be taken back at once)."""
    with pipeline.piece_lock(part_id):
        version = part_history.current_version(part_id)
        part_history.snapshot_current(part_id)
        return version


def revert_run(part_id: str, version: int) -> str:
    """**Revert** an AI run: the part as it was before it (:func:`snapshot_before_run`), whatever the run changed
    (notes, hands, the sheet; a whole run too, whose steps start again). One step, whose undo puts the run's result
    back. Raises ``part_history.NoSuchVersion``."""
    with pipeline.piece_lock(part_id):
        kept = part_history.restore(part_id, version)
        build.forget(part_id)
        _record(_Step(REVERT_LABEL, versions=[kept, 0]), part_id)
    return REVERT_LABEL


def undo(part_id: str) -> str | None:
    """Take the last step back; its label, or ``None`` when there is none."""
    return _walk(part_id, "undo")


def redo(part_id: str) -> str | None:
    """Put the last step taken back again; its label, or ``None``."""
    return _walk(part_id, "redo")
