"""The new sheet of aimpromptu: the F1 frames view with hands, plain figures and tags (implementation 03, Phase 2).

The product sheet has no compases, no tempo, no puntillos, no tuplets and no silencios (plan section 3.1). It is
the F1 frames view (``f1.write(sheet, mode="frames")``): one line per drawn column, both hands on the line, every
note with its hand and its plain figure, and the tags of beam groups, grace notes, ornaments, clef changes, 8va
and armadura changes.

**Drawn column.** Notes struck together are one chord even when they fall one column apart: the notes are grouped
on their raw onsets, 40 ms from the first onset of a group, without chaining, across both hands (D-04, the rule of
:mod:`aitu_backend.transcription.grouping`), and a group is drawn at the column of its first onset. A note is
therefore drawn at its own onset cell or one column before it. The stored truth stays ``notes.pmn`` (rule 1: a
column never moves); :func:`cells_of` maps the notes of a sheet back to their onset cells, which is the round trip
with the matrix.

:func:`check` lists what breaks the rules of the product sheet; the LLM step (Phase 4) uses it as its checker.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace

import numpy as np

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.dense import columns_of
from aitu_backend.pmn.notes import HAND_LEFT, HAND_RIGHT, Notes
from aitu_backend.sheet.sheet.data import FRAME_MS, Note, Sheet
from aitu_backend.sheet.sheet.figures import FIGURES
from aitu_backend.sheet.sheet.spelling import key_alter, name_notes, sign, spell

__all__ = [
    "GROUP_MS",
    "HOLLOW",
    "MAX_BEAM",
    "cells_of",
    "check",
    "drawn_columns",
    "from_notes",
    "key_at",
    "matrix_cells",
    "note_columns",
    "printed_columns",
    "printed_signs",
    "rule_names",
    "stem_figures",
    "voices_of",
]

GROUP_MS = 40.0  # D-04
MAX_BEAM = 8  # plan section 3.11: a beam group never has more than 8 notes (elements)
HOLLOW = 2  # the figures up to this one have a hollow head: redonda, blanca
STAFF_OF = {HAND_RIGHT: 1, HAND_LEFT: 2}


def drawn_columns(on_ms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The group of each onset (D-04: 40 ms from the group's first onset, no chaining) and the start (ms) of its
    group. Ties are read in the given order."""
    order = np.argsort(on_ms, kind="stable")
    group = np.empty(len(on_ms), dtype=np.int64)
    start = np.empty(len(on_ms), dtype=float)
    g, first = -1, -np.inf
    for i in order:
        if on_ms[i] - first > GROUP_MS:
            g, first = g + 1, float(on_ms[i])
        group[i], start[i] = g, first
    return group, start


def printed_columns(on_ms: np.ndarray) -> np.ndarray:
    """The column of each onset in a sheet read from a print (implementation 07, Phase 7; ``Sheet.printed``): the
    rule of the PDF reader's ``to_frames``. Every distinct onset has a column of its own, in time order: its own
    40 ms cell, or the column after the onset before it when that cell is taken (a fast run of the print is
    spread over more columns, and plays at its own times). Equal onsets share a column; no grouping (D-04 is
    for played notes)."""
    on = np.round(np.asarray(on_ms, dtype=float), 6)
    out = np.empty(len(on), dtype=np.int64)
    prev = -1
    for value in np.unique(on):
        column = int(np.floor(round(float(value) / FRAME_MS, 9) + 0.5))
        if column <= prev:
            column = prev + 1
        out[on == value] = column
        prev = column
    return out


def note_columns(on_ms: np.ndarray, *, printed: bool = False) -> np.ndarray:
    """The drawn column of each onset: the group's (D-04, :func:`drawn_columns`), or the print's
    (:func:`printed_columns`) for a sheet read from a print. What a notehead's ``"<frame>:<midi>"`` names."""
    if printed:
        return printed_columns(on_ms)
    if len(on_ms) == 0:
        return np.empty(0, dtype=np.int64)
    _, start = drawn_columns(on_ms)
    return np.floor(np.round(start / FRAME_MS, 9) + 0.5).astype(np.int64)


def from_notes(notes: Notes, *, key: int = 0) -> Sheet:
    """The notes as a frames sheet: one note per onset cell of each hand (two notes of one key, hand and cell are
    one, the longer kept, as the matrix does), drawn at the column of its group, with its measured onset (the
    group's) and length (to its own release), spelled in ``key``. A note without a hand takes one by middle C (the
    caller gives every note a hand first: the saved hands and the hand split). No figure yet."""
    live = notes.live()
    hand = live.hand.astype(np.int64).copy()
    none = hand == 0
    hand[none] = np.where(live.key[none] + LOWEST_MIDI >= 60, HAND_RIGHT, HAND_LEFT)
    cell, _ = columns_of(live, FRAME_MS)
    group, start = drawn_columns(live.on_ms)
    keep: dict[tuple[int, int, int], int] = {}
    for i in range(len(live)):
        k = (int(hand[i]), int(live.key[i]), int(cell[i]))
        if k not in keep or live.len_ms[i] > live.len_ms[keep[k]]:
            keep[k] = i
    out = []
    for i in sorted(keep.values()):
        midi = int(live.key[i]) + LOWEST_MIDI
        step, alter, octave = spell(midi, key)
        end = float(live.on_ms[i] + live.len_ms[i])
        out.append(
            Note(
                time=None,
                staff=STAFF_OF[int(hand[i])],
                step=step,
                alter=alter,
                octave=octave,
                frame=int(np.floor(round(start[i] / FRAME_MS, 9) + 0.5)),
                on_ms=float(start[i]),
                len_ms=max(end - float(start[i]), 1.0),
            )
        )
    return Sheet(notes=out, clefs={1: "G2", 2: "F4"}, key=key).sort()


def matrix_cells(notes: Notes, hands: np.ndarray | None = None) -> Counter:
    """The onset cells (staff, midi, column) of the live notes, one per hand, key and column: what the matrix of each
    hand holds. ``hands`` replaces the notes' own hands (same order as ``notes.live()``)."""
    live = notes.live()
    hand = live.hand if hands is None else np.asarray(hands)
    cell, _ = columns_of(live, FRAME_MS)
    return Counter(
        {
            (STAFF_OF.get(int(h), 0), int(k) + LOWEST_MIDI, int(c)): 1
            for h, k, c in zip(hand, live.key, cell)
        }
    )


def cells_of(sheet: Sheet, notes: Notes) -> tuple[Counter, int]:
    """The onset cell of each note of a frames sheet: the cell of its key in ``notes`` at its drawn column or the next
    one (a note is drawn at most one column before its cell), the earliest free one, each cell used once. Returns the
    cells (staff of the sheet, midi, column) and how many notes found no cell."""
    live = notes.live()
    cell, _ = columns_of(live, FRAME_MS)
    free: dict[int, list[int]] = defaultdict(list)
    for k, c in zip(live.key, cell):
        free[int(k) + LOWEST_MIDI].append(int(c))
    for v in free.values():
        v.sort()
    got: Counter = Counter()
    lost = 0
    for n in sorted(sheet.notes, key=lambda n: (n.frame, n.midi)):
        cands = free.get(n.midi, [])
        pick = next((c for c in cands if n.frame <= c <= n.frame + 1), None)
        if pick is None:
            lost += 1
            continue
        cands.remove(pick)
        got[(n.staff, n.midi, pick)] += 1
    return got, lost


def key_at(sheet: Sheet):
    """The armadura in force at a column of a frames sheet."""
    changes = sorted(sheet.key_changes)

    def at(frame: int) -> int:
        k = sheet.key or 0
        for f, kk in changes:
            if f <= frame:
                k = kk
        return k

    return at


def printed_signs(sheet: Sheet) -> dict[int, str]:
    """The sign printed before each note, ``id(note) -> "#" | "b" | "n"`` (notes with no sign are left out).

    Rule 1 (plan section 3.4, :func:`spelling.sign`): every note outside the armadura, every time. Rule 7 (the user,
    2026-10-23, a courtesy sign): when a note of the armadura got a becuadro, the first time the same note (the same
    name and octave, in the same hand) comes back to its armadura name, it prints its sostenido or bemol again, if it
    is in the same beam group as the becuadro or is the next note of the hand. The sign is redundant on purpose: it
    says that the becuadro no longer applies. Rule 8, the reminder becuadro: :func:`_reminder_naturals`."""
    at = key_at(sheet)
    out: dict[int, str] = {}
    for staff in (1, 2):
        cols: dict[int, list[Note]] = defaultdict(list)
        for n in sheet.notes:
            if n.staff == staff and not n.covered:
                cols[n.frame].append(n)
        becuadro: dict[tuple[str, int], tuple[int | None, int]] = (
            {}
        )  # (step, octave) -> (beam, column index)
        for ci, (f, ns) in enumerate(sorted(cols.items())):
            key = at(f)
            for n in ns:
                s = sign(n.step, n.alter, key)
                if s:
                    out[id(n)] = s
            for n in ns:
                if out.get(id(n)) == "n":
                    continue
                seen = becuadro.pop((n.step, n.octave), None)  # only the first return counts
                back = n.alter != 0 and n.alter == key_alter(key, n.step)
                if (
                    seen
                    and back
                    and ((seen[0] is not None and seen[0] == n.beam) or ci == seen[1] + 1)
                ):
                    out[id(n)] = "#" if n.alter > 0 else "b"
            for n in ns:
                if out.get(id(n)) == "n":
                    becuadro[(n.step, n.octave)] = (n.beam, ci)
    _reminder_naturals(sheet, at, out)
    return out


def _reminder_naturals(sheet: Sheet, at, out: dict[int, str]) -> None:
    """Rule 8 (the user, 2026-11-04, from a printed Chopin passage; implementation 07, Phase 5): the reminder
    becuadro. The sheet prints a note's sign every time and nothing on a natural note, so a plain Mi right after a Mib
    looks as if the bemol could still apply. When a note has an alteration that is not in the armadura, and the next
    column of that hand holds the same note (same name and octave, alone or in a chord) with no alteration, that note
    prints a becuadro. Only the next column counts: a note further ahead prints nothing."""
    for staff in (1, 2):
        cols: dict[int, list[Note]] = defaultdict(list)
        for n in sheet.notes:
            if n.staff == staff and not n.covered:
                cols[n.frame].append(n)
        altered: set[tuple[str, int]] = set()
        for frame, notes in sorted(cols.items()):
            for n in notes:
                if n.alter == 0 and id(n) not in out and (n.step, n.octave) in altered:
                    out[id(n)] = "n"
            altered = {
                (n.step, n.octave)
                for n in notes
                if n.alter and n.alter != key_alter(at(frame), n.step)
            }


def voices_of(notes: list[Note]) -> list[list[Note]]:
    """The notes of one column of one hand, voice by voice, the highest voice first (the user's rule of 2026-11-06,
    from a printed Chopin etude; implementation 07, Phase 5). The frames sheet needs no field for voices: the notes of
    a column that do not share their figure and beam group are the voices of that column; notes on one beam group are
    one voice, with a hollow head among them (:func:`stem_figures`)."""
    parts: dict[tuple, list[Note]] = {}
    for n in notes:
        parts.setdefault((n.beam, n.figure or 4) if n.beam is None else (n.beam, 0), []).append(n)
    return sorted(parts.values(), key=lambda p: -max(n.midi for n in p))


def stem_figures(notes: list[Note]) -> dict[tuple[int, int], int]:
    """The figure of the stem of every chord where a hollow head (a blanca or a redonda) stands beside black heads or
    on a beam group, by (hand, column): that of its black heads, else what most black heads of its beam group have,
    else a corchea (the user, 2026-11-06, from a printed Chopin mazurka: a hollow head keeps its shape, it tells the
    pianist to hold that note longer; implementation 07, Phase 5)."""
    cols: dict[tuple[int, int], list[Note]] = defaultdict(list)
    group: dict[int, Counter] = defaultdict(Counter)
    for n in notes:
        if not n.grace and not n.covered and n.figure is not None:
            cols[(n.staff, n.frame)].append(n)
            if n.beam is not None and n.figure > HOLLOW:
                group[n.beam][n.figure] += 1
    out = {}
    for k, ns in cols.items():
        black = [n.figure for n in ns if n.figure > HOLLOW]
        beam = next((n.beam for n in ns if n.beam is not None), None)
        if len(black) < len(ns) and (black or beam is not None):
            out[k] = black[0] if black else (group[beam].most_common(1) or [(8, 0)])[0][0]
    return out


def rule_names(sheet: Sheet) -> dict[int, tuple[str, int, int]]:
    """``id(note)`` -> the name the spelling rules give it (:func:`spelling.name_notes`), for every note with a column
    that the user did not spell. The sheet is not changed."""
    placed = [n for n in sheet.notes if n.frame is not None]
    copies = [replace(n) for n in placed]
    name_notes(copies, key_at(sheet))
    return {
        id(n): (c.step, c.alter, c.octave) for n, c in zip(placed, copies) if not n.spelled
    }


def check(sheet: Sheet) -> list[str]:
    """What breaks the rules of the product sheet (empty: a valid sheet). Each problem names its column."""
    problems: list[str] = []
    if sheet.bars:
        problems.append("the new sheet has no compases (bars)")
    key = key_at(sheet)
    names = rule_names(sheet)
    by_hand: dict[int, list[Note]] = defaultdict(list)
    for n in sheet.notes:
        where = f"f{n.frame}"
        if n.time is not None or n.frame is None:
            problems.append(f"{where}: a note without a column")
            continue
        if n.staff not in (1, 2):
            problems.append(f"{where}: {n.step}{n.octave} has no hand")
            continue
        if n.figure not in FIGURES:
            problems.append(f"{where}: {n.step}{n.octave} has no plain figure ({n.figure})")
        if n.dots:
            problems.append(f"{where}: puntillo on {n.step}{n.octave}")
        if n.tuplet:
            problems.append(f"{where}: tuplet on {n.step}{n.octave}")
        if not n.spelled and (n.step, n.alter, n.octave) != names.get(id(n)):
            step, alter, octave = names[id(n)]
            problems.append(
                f"{where}: {n.step}{n.alter:+d}{n.octave} is written {step}{alter:+d}{octave} "
                f"in the armadura {key(n.frame)}"
            )
        # The clef rules: an 8va in the bass clef is allowed since implementation 04-7 (a short high stretch of the
        # left hand stays in the bass clef under the line; the rule of 03 "never 8va in the bass clef" ended, the
        # user, 2026-11-03); a 15ma there is not. An 8vb under very low notes is allowed (03, Phase 7).
        if n.ottava > 1 and _clef_at(sheet, n.staff, n.frame) == "F4":
            problems.append(f"{where}: 15ma in the bass clef")
        problems += _check_trill(n, where)
        by_hand[n.staff].append(n)
    for staff, ns in by_hand.items():
        problems += _check_hand(staff, ns)
    return problems


TRILL_SIGNS = ("trill", "shorttrill")
TRILL_ACCS = (-2, -1, 0, 1, 2)


def _check_trill(n: Note, where: str) -> list[str]:
    """The marks of a printed trill (implementation 07, Phase 4): the accidental above the sign needs a sign (F1
    writes it on the sign's tag, ``tr#``), and the wavy line ends after its note. A line with no sign is allowed:
    the print has lines with no letters."""
    problems = []
    if n.trill_acc is not None:
        if n.trill_acc not in TRILL_ACCS:
            problems.append(f"{where}: trill accidental {n.trill_acc} on {n.step}{n.octave}")
        elif not any(o in TRILL_SIGNS for o in n.ornaments):
            problems.append(f"{where}: an accidental above no trill sign on {n.step}{n.octave}")
    if n.trill_end is not None and n.trill_end <= n.frame:
        problems.append(f"{where}: the wavy line of {n.step}{n.octave} ends at f{n.trill_end}, not after its note")
    return problems


def _clef_at(sheet: Sheet, staff: int, frame: int) -> str:
    clef = sheet.clefs.get(staff, "G2" if staff == 1 else "F4")
    for f, st, c in sorted(sheet.clef_changes, key=lambda c: c[0]):
        if st == staff and f <= frame:
            clef = c
    return clef


def _check_hand(staff: int, notes: list[Note]) -> list[str]:
    """Beam groups, grace notes and ornament onsets of one hand.

    A column may hold two voices (:func:`voices_of`, implementation 07, Phase 5): notes with another figure and no
    beam group, or on another beam group, are a voice of their own, so only the black heads of one beam group must
    share their figure. A hollow head may stand on a beam group (:func:`stem_figures`), and the notes of another voice
    may stand between the notes of a beam group that shares a column with it."""
    problems = []
    cols: dict[int, list[Note]] = defaultdict(list)
    for n in notes:
        cols[n.frame].append(n)
    frames = sorted(cols)
    hand = "R" if staff == 1 else "L"
    for f in frames:
        for voice in voices_of([n for n in cols[f] if not n.grace and not n.covered]):
            figs = {n.figure for n in voice if n.figure is None or n.figure > HOLLOW}
            if len(figs) > 1:
                problems.append(
                    f"f{f} {hand}: one chord, several figures {sorted(figs, key=lambda x: x or 0)}"
                )
    # beams: consecutive columns of this hand, no column of the hand inside left out
    members: dict[int, list[int]] = defaultdict(list)
    for i, f in enumerate(frames):
        for b in {n.beam for n in cols[f] if n.beam is not None}:
            members[b].append(i)
    for b, idx in members.items():
        if len(idx) < 2:
            problems.append(f"f{frames[idx[0]]} {hand}: beam group of one note")
        if len(idx) > MAX_BEAM:
            problems.append(
                f"f{frames[idx[0]]} {hand}: beam group of {len(idx)} notes (at most {MAX_BEAM})"
            )
        inside = range(idx[0], idx[-1] + 1)
        gaps = [i for i in inside if i not in idx and any(not n.grace for n in cols[frames[i]])]
        # another voice stands on a column of this group: what stands between its stems is that voice
        voices = any(
            n.beam != b and not n.grace and not n.covered for i in idx for n in cols[frames[i]]
        )
        if gaps and not voices:
            problems.append(f"f{frames[idx[0]]} {hand}: beam group broken by f{frames[gaps[0]]}")
        for i in idx:
            for n in cols[frames[i]]:
                if n.beam == b and (n.figure or 0) < 8 and not 0 < (n.figure or 0) <= HOLLOW:
                    problems.append(f"f{frames[i]} {hand}: a {n.figure} in a beam group")
                if n.beam == b and n.grace:
                    problems.append(f"f{frames[i]} {hand}: a grace note in a beam group")
    # graces need a main note after them; ornament onsets need an ornament before them
    for i, f in enumerate(frames):
        if all(n.grace for n in cols[f]):
            nxt = next((g for g in frames[i + 1 :] if not all(n.grace for n in cols[g])), None)
            if nxt is None:
                problems.append(f"f{f} {hand}: a grace note with no note after it")
        if any(n.covered for n in cols[f]):
            before = [g for g in frames[:i] if not all(n.covered for n in cols[g])]
            if not before or not any(n.ornaments for n in cols[before[-1]]):
                problems.append(f"f{f} {hand}: 'orn' with no ornament before it")
    return problems
