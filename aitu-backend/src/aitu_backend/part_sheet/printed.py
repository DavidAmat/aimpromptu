"""A sheet read from a printed sheet, kept as printed (implementation 07, Phase 7; the user's answer of 2026-11-18).

A PDF piece's ``sheet.f1`` is the reader's ``to_frames`` (``Sheet.printed``, F1 header ``printed=1``). The app's
re-layout (:func:`.build.reapply`: the algorithm on the notes, then the rules) would write it again: on the 30
golden pages of the reader it changed 19 of them (162 figures, most of them tuplets; 20 decoration notes; 54 small
heads; 85 notes put at another column, because the print gives every distinct onset a column of its own). So a
printed sheet is laid again here instead, the same way for every edit and every draw:

* the notes of the sheet and of ``notes.pmn`` meet at the print's columns (:func:`.frames.printed_columns`) and the
  key; a note the sheet holds there is **kept whole** (its figure, decoration note, beam group, trill, small head,
  spelling), with the hand of ``notes.pmn`` (a note moved to the other hand leaves its beam group, and the clefs
  and 8va of the rule come around it, :func:`.build.fit_clefs`);
* a note the sheet does not hold (an added note, a pasted passage) takes what the algorithm gives it, at its
  print column;
* a note that is gone from ``notes.pmn`` is gone from the sheet;
* a note whose figure was given back to the rule (``set_figure(None)``) takes the algorithm's figure;
* the spelling rule runs (it gives the reader's own names back, 30 of 30 golden pages, and follows an armadura
  the user changes); a name the user chose (``sp``) stays.

Nothing else runs: an edit changes only what it changes.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.proposal.frames import propose_frames, respell
from aitu_backend.sheet.sheet.data import Note, Sheet
from aitu_backend.sheet.sheet.frames import STAFF_OF, note_columns, printed_columns

__all__ = ["NEAR", "reapply"]

#: How far (columns) a note of the sheet may be from its onset's column and still be found: an onset added before a
#: fast run moves the columns of the run by one or two.
NEAR = (-1, 1, -2, 2)


def _rule(stored: Sheet, notes: Notes) -> dict[tuple[int, int, int], Note]:
    """The algorithm's notes for ``notes``, by (drawn column, key, staff)."""
    algo = propose_frames(
        notes,
        key=stored.key or 0,
        key_changes=list(stored.key_changes),
        quarter_ms=stored.quarter_ms,
    )
    return {(n.frame, n.midi, n.staff): n for n in algo.sheet.notes}


def reapply(stored: Sheet, notes: Notes) -> Sheet:
    """``stored`` (a printed sheet) laid on the current ``notes`` and their hands, as the module says."""
    from .build import fit_clefs  # noqa: PLC0415 - build dispatches here

    live = notes.live()
    columns = printed_columns(live.on_ms)
    free: dict[tuple[int, int], list[Note]] = defaultdict(list)
    for n in stored.notes:
        if n.frame is not None:
            free[(n.frame, n.midi)].append(n)
    rule: dict[tuple[int, int, int], Note] | None = None
    drawn = None
    out: list[Note] = []
    changed: set[tuple[int, int, int]] = set()
    for i in range(len(live)):
        frame, midi = int(columns[i]), int(live.key[i]) + LOWEST_MIDI
        staff = STAFF_OF.get(int(live.hand[i]))
        kept = _take(free, frame, midi, staff)
        if kept is not None:
            moved = staff is not None and kept.staff != staff
            n = replace(
                kept,
                frame=frame,
                staff=staff if staff is not None else kept.staff,
                beam=None if moved else kept.beam,
                on_ms=float(live.on_ms[i]),
                len_ms=float(live.len_ms[i]),
            )
            if moved:
                changed.add((frame, midi, n.staff))
        else:
            if rule is None:
                rule = _rule(stored, notes)
                drawn = note_columns(live.on_ms)
            own = staff if staff is not None else (1 if midi >= 60 else 2)
            base = rule.get((int(drawn[i]), midi, own))
            if base is None:
                base = next(
                    (m for (f, k, _), m in rule.items() if f == int(drawn[i]) and k == midi), None
                )
            if base is None:
                continue  # a note the algorithm does not draw either (out of the keyboard)
            n = replace(base, frame=frame, staff=own, beam=None)
            changed.add((frame, midi, own))
        out.append(n)
    if any(n.figure is None for n in out):
        if rule is None:
            rule = _rule(stored, notes)
            drawn = note_columns(live.on_ms)
        by_place = {(f, k, st): m.figure for (f, k, st), m in rule.items()}
        place = {
            (int(columns[i]), int(live.key[i]) + LOWEST_MIDI): int(drawn[i])
            for i in range(len(live))
        }
        for n in out:
            if n.figure is None:
                n.figure = by_place.get((place.get((n.frame, n.midi), n.frame), n.midi, n.staff), 4)
                n.fixed = False
    sheet = replace(
        stored,
        notes=out,
        clefs=dict(stored.clefs),
        clef_changes=list(stored.clef_changes),
        key_changes=list(stored.key_changes),
        titles=dict(stored.titles),
        lyrics=[replace(one) for one in stored.lyrics],
        user_clefs=list(stored.user_clefs),
    )
    fit_clefs(sheet, changed)
    respell(sheet)
    for n in sheet.notes:
        n.hand_known = True
    return sheet.sort()


def _take(
    free: dict[tuple[int, int], list[Note]], frame: int, midi: int, staff: int | None
) -> Note | None:
    """The note of the sheet at ``frame`` and ``midi`` (or near it), the one of ``staff`` first; taken out of
    ``free`` so that no note is kept twice."""
    for d in (0, *NEAR):
        here = free.get((frame + d, midi))
        if not here:
            continue
        pick = next((n for n in here if n.staff == staff), here[0])
        here.remove(pick)
        return pick
    return None
