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
* the name of every note taken from the sheet is the print's and stays (implementation 08, Phase 5, decision 2:
  the printed name is the truth of a printed sheet, ``F##`` stays ``F##``, also after an armadura change); the
  spelling rule names only the notes the sheet did not hold (an added note) and the notes an edit renamed
  (``renamed``: a note moved a semitone, a note given back the spelling of the key), with the names kept around
  them; a name the user chose (``sp``) stays;
* a second stem (``Note.stem2``, not a head) goes with its head: it follows it to its column and hand, and goes
  when its head goes; it is never taken for a head (implementation 08, Phase 5, decision 3);
* a note of the pentagrama extra (``staff=3``: an ossia, not in ``notes.pmn``) stays as it is, never taken for a
  note of a hand.

Nothing else runs: an edit changes only what it changes.

:func:`passages` and :func:`extra_staff` say where the pentagrama extra stands, for the page and for the edit
**Keep this staff** (``edits.main_staff``).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from typing import Any

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.proposal.frames import propose_frames, respell
from aitu_backend.sheet.sheet.data import Note, Sheet
from aitu_backend.sheet.sheet.frames import STAFF_OF, note_columns, printed_columns

__all__ = ["NEAR", "extra_staff", "mend_groups", "names", "passages", "reapply", "renamed"]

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


def reapply(
    stored: Sheet, notes: Notes, renamed: set[tuple[int, int, int]] | frozenset = frozenset()
) -> Sheet:
    """``stored`` (a printed sheet) laid on the current ``notes`` and their hands, as the module says. ``renamed``:
    the notes of ``stored``, ``(frame, midi, staff)``, whose name the spelling rule gives (:func:`renamed`)."""
    from .build import fit_clefs  # noqa: PLC0415 - build dispatches here

    live = notes.live()
    columns = printed_columns(live.on_ms)
    free: dict[tuple[int, int], list[Note]] = defaultdict(list)
    # The second stems of each head, by the head's place: they go where their head goes.
    stems: dict[tuple[int, int, int], list[Note]] = defaultdict(list)
    extra: list[Note] = []
    for n in stored.notes:
        if n.frame is None:
            continue
        if n.staff == 3:
            extra.append(n)
        elif n.stem2:
            stems[(n.staff, n.frame, n.midi)].append(n)
        else:
            free[(n.frame, n.midi)].append(n)
    rule: dict[tuple[int, int, int], Note] | None = None
    drawn = None
    out: list[Note] = []
    held: list[Note] = []
    changed: set[tuple[int, int, int]] = set()
    touched: set[int | None] = set()  # the beam groups that lost a note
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
                beam_counts=None if moved else kept.beam_counts,
                on_ms=float(live.on_ms[i]),
                len_ms=float(live.len_ms[i]),
            )
            if moved:
                changed.add((frame, midi, n.staff))
                touched.add(kept.beam)
            if (kept.frame, kept.midi, kept.staff) not in renamed:
                held.append(n)
            for s in stems.pop((kept.staff, kept.frame, kept.midi), ()):
                if moved:
                    touched.add(s.beam)
                out.append(
                    replace(
                        s,
                        frame=frame,
                        staff=n.staff,
                        beam=None if moved else s.beam,
                        beam_counts=None if moved else s.beam_counts,
                        on_ms=n.on_ms,
                        len_ms=n.len_ms,
                    )
                )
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
    touched |= {n.beam for ns in free.values() for n in ns}  # heads gone from notes.pmn
    touched |= {n.beam for ns in stems.values() for n in ns}  # the second stems of those heads
    mend_groups(out, touched - {None})
    for n in extra:
        kept = replace(n)
        out.append(kept)
        if not n.stem2 and (n.frame, n.midi, n.staff) not in renamed:
            held.append(kept)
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
        bar_lines=list(stored.bar_lines),
        extra_staff=replace(stored.extra_staff) if stored.extra_staff else None,
    )
    fit_clefs(sheet, changed)
    # The print's names stay: the rule names the other notes around them (a chord keeps the names it holds).
    fresh = [n for n in held if not n.spelled]
    for n in fresh:
        n.spelled = True
    respell(sheet)
    for n in fresh:
        n.spelled = False
    for n in sheet.notes:
        n.hand_known = True
    return sheet.sort()


def mend_groups(notes: list[Note], touched: set[int | None]) -> None:
    """The beam groups of a printed sheet that lost a note (gone, or moved to the other hand): their lines are drawn
    from the figures again (no ``beam_counts``: the print's counts were for the group as it was), and a group left
    with one column is no group."""
    if not touched:
        return
    stems: dict[int, set[tuple]] = defaultdict(set)  # the stems of each group, as ``frames.check`` counts them
    for n in notes:
        if n.beam in touched:
            stems[n.beam].add((n.frame, n.staff, n.stem2))
    for n in notes:
        if n.beam in touched:
            n.beam_counts = None
            if len(stems.get(n.beam, ())) < 2:
                n.beam = None


def names(sheet: Sheet) -> list[tuple[str, int, int, bool]]:
    """The name of every note of ``sheet``, in order, and whether the user chose it: what :func:`renamed` compares."""
    return [(n.step, n.alter, n.octave, n.spelled) for n in sheet.notes]


def renamed(sheet: Sheet, before: list[tuple[str, int, int, bool]]) -> set[tuple[int, int, int]]:
    """The notes an edit renamed in place (``before``: :func:`names` of the same sheet before the edit), as
    ``(frame, midi, staff)``: a name changed (a note moved a semitone: its key is another), or a name the user chose
    given back to the rule (``sp`` taken off). The spelling rule names them (:func:`reapply`)."""
    if len(before) != len(sheet.notes):
        return set()
    return {
        (n.frame, n.midi, n.staff)
        for n, (step, alter, octave, spelled) in zip(sheet.notes, before)
        if not n.spelled and ((n.step, n.alter, n.octave) != (step, alter, octave) or spelled)
    }


# ------------------------------------------------------------------ the pentagrama extra


def passages(sheet: Sheet) -> list[tuple[int, int]]:
    """Where the pentagrama extra stands (implementation 08, Phase 5, decision 6): each maximal run of consecutive
    compases (from ``Sheet.bar_lines``; a sheet with no bar lines is one compás) that hold notes of staff 3, as
    frames ``(start, end)``, ``end`` included: the first frame of the run's first compás (``0`` for the first
    compás) and the last frame of its last compás (the frame before the next bar line, or the sheet's last frame)."""
    frames = [n.frame for n in sheet.notes if n.frame is not None]
    extra = sorted({n.frame for n in sheet.notes if n.staff == 3 and n.frame is not None})
    if not extra:
        return []
    last = max(frames)
    cuts = sorted({f for f, _ in sheet.bar_lines if f > 0})

    def compas(frame: int) -> tuple[int, int]:
        start = max((c for c in cuts if c <= frame), default=0)
        after = min((c for c in cuts if c > frame), default=None)
        return start, (after - 1 if after is not None else max(last, frame))

    out: list[tuple[int, int]] = []
    for f in extra:
        a, b = compas(f)
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def extra_place(sheet: Sheet) -> tuple[str, str]:
    """The words of the two staves of the hand of the pentagrama extra: ``(the extra's, the hand's own)``, each
    ``"upper"`` or ``"lower"``."""
    extra = sheet.extra_staff
    upper = extra is not None and (extra.place == "above" or (extra.place == "between" and extra.hand == 2))
    return ("upper", "lower") if upper else ("lower", "upper")


def extra_staff(sheet: Sheet) -> dict[str, Any] | None:
    """The pentagrama extra for the page (decision 7 of implementation 08, Phase 5): ``None``, or its hand
    (``"right"``, ``"left"``: the hand it is an alternative of), its place and its passages
    (``{"start", "end"}`` frames, ``end`` included)."""
    extra = sheet.extra_staff
    if extra is None:
        return None
    return {
        "hand": "right" if extra.hand == 1 else "left",
        "place": extra.place,
        "passages": [{"start": a, "end": b} for a, b in passages(sheet)],
    }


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
