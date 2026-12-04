"""The new sheet of aimpromptu: the F1 frames view with hands, plain figures and tags (implementation 03, Phase 2).

The product sheet has no compases, no tempo, no puntillos, no tuplets and no silencios (plan section 3.1); a sheet read
"as printed" (``Sheet.printed``) may hold puntillos, tuplets and bar lines and more (implementation 08, Phase 2:
:func:`check`, :func:`printed_signs`). It is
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

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import replace

import numpy as np

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.dense import columns_of
from aitu_backend.pmn.notes import HAND_LEFT, HAND_RIGHT, Notes
from aitu_backend.sheet.sheet.data import BAR_KINDS, EXTRA_PLACES, FRAME_MS, Note, Sheet
from aitu_backend.sheet.sheet.figures import FIGURES
from aitu_backend.sheet.sheet.spelling import key_alter, name_notes, sign, spell

__all__ = [
    "GROUP_MS",
    "HOLLOW",
    "MAX_BEAM",
    "cells_of",
    "check",
    "compas_of",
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
    for n in sorted((n for n in sheet.notes if not n.stem2), key=lambda n: (n.frame, n.midi)):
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
    """The sign printed before each note, ``id(note) -> "#" | "b" | "n" | "##" | "bb"`` (notes with no sign are left
    out; a second stem, ``Note.stem2``, is not a head and has none). A sheet read "as printed" (``Sheet.printed``)
    takes the rules of :func:`_printed_sheet_signs`; the others these:

    Rule 1 (plan section 3.4, :func:`spelling.sign`): every note outside the armadura, every time. Rule 7 (the user,
    2026-10-23, a courtesy sign): when a note of the armadura got a becuadro, the first time the same note (the same
    name and octave, in the same hand) comes back to its armadura name, it prints its sostenido or bemol again, if it
    is in the same beam group as the becuadro or is the next note of the hand. The sign is redundant on purpose: it
    says that the becuadro no longer applies. Rule 8, the reminder becuadro: :func:`_reminder_naturals`."""
    if sheet.printed:
        return _printed_sheet_signs(sheet)
    at = key_at(sheet)
    out: dict[int, str] = {}
    for staff in (1, 2):
        cols: dict[int, list[Note]] = defaultdict(list)
        for n in sheet.notes:
            if n.staff == staff and not n.covered and not n.stem2:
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
            if n.staff == staff and not n.covered and not n.stem2:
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


def compas_of(sheet: Sheet):
    """The compás of a column of a frames sheet: how many bar lines (``Sheet.bar_lines``) stand at or before it (a
    bar line stands just before its column). 0 everywhere in a sheet with no bar lines."""
    starts = sorted(f for f, _ in sheet.bar_lines)
    return lambda frame: bisect_right(starts, frame)


_SIGN_OF = {1: "#", -1: "b", 0: "n", 2: "##", -2: "bb"}


def _printed_sheet_signs(sheet: Sheet) -> dict[int, str]:
    """The signs of a sheet read "as printed" (implementation 08, Phase 2; the old rules 7 and 8 do not run on it):

    1. a note whose name is outside the armadura in force prints its sign every time (:func:`spelling.sign`, also a
       doble sostenido ``"##"`` and a doble bemol ``"bb"``);
    2. a note whose name agrees with the armadura prints its sign (the sostenido or bemol of the armadura, or a
       becuadro) the first time it comes back after a note of the same letter and octave in the same staff was
       altered outside the armadura, when it comes back in the same compás or in the next one (:func:`compas_of`);
       in a sheet with no bar lines, only when it comes back in the same beam group as that note or as the next
       note (column) of the staff;
    3. a sign printed before a head (``Note.sign_printed``, a courtesy sign included: review 2 of implementation 08)
       is always drawn; rules 1 and 2 only add signs to the print's;
    4. nothing else prints a sign."""
    at = key_at(sheet)
    compas = compas_of(sheet)
    out: dict[int, str] = {}
    for staff in (1, 2, 3, 4):
        cols: dict[int, list[Note]] = defaultdict(list)
        for n in sheet.notes:
            if n.staff == staff and not n.covered and not n.stem2 and n.frame is not None:
                cols[n.frame].append(n)
        # (step, octave) -> (beam groups of the altered notes, column index, compás) of the last alteration
        altered: dict[tuple[str, int], tuple[set, int, int]] = {}
        for ci, (f, ns) in enumerate(sorted(cols.items())):
            key, bar = at(f), compas(f)
            for n in ns:
                s = sign(n.step, n.alter, key)
                if s:
                    out[id(n)] = s
                elif n.sign_printed:
                    out[id(n)] = _SIGN_OF[n.alter]
            for n in ns:
                if id(n) in out and not n.sign_printed:
                    continue
                seen = altered.pop((n.step, n.octave), None)  # only the first return counts
                if seen is None:
                    continue
                beams, cj, bar_then = seen
                near = (
                    bar - bar_then <= 1
                    if sheet.bar_lines
                    else (n.beam is not None and n.beam in beams) or ci == cj + 1
                )
                if near:
                    out[id(n)] = _SIGN_OF[n.alter]
            here: dict[tuple[str, int], set] = {}
            for n in ns:
                if n.alter != key_alter(key, n.step):
                    here.setdefault((n.step, n.octave), set()).add(n.beam)
            for k, beams in here.items():
                altered[k] = (beams - {None}, ci, bar)
    return out


def voices_of(notes: list[Note], *, printed: bool = False) -> list[list[Note]]:
    """The notes of one column of one hand, voice by voice, the highest voice first (the user's rule of 2026-11-06,
    from a printed Chopin etude; implementation 07, Phase 5). The frames sheet needs no field for voices: the notes of
    a column that do not share their figure and beam group are the voices of that column; notes on one beam group are
    one voice, with a hollow head among them (:func:`stem_figures`).

    ``printed`` (a sheet read as printed, ``Sheet.printed``; implementation 08, Phase 2): notes with no beam group are
    also apart when their stem side (``Note.stem``) or their puntillos (``Note.dots``) differ, so that each keeps its
    own stem and dots (a ``B3:4.`` with its stem down under a ``G4:4`` with its stem up: two voices)."""
    parts: dict[tuple, list[Note]] = {}
    for n in notes:
        if n.beam is not None:
            key: tuple = (n.beam, 0)
        elif printed:
            key = (None, n.figure or 4, n.stem or 0, n.dots)
        else:
            key = (None, n.figure or 4)
        parts.setdefault(key, []).append(n)
    return sorted(parts.values(), key=lambda p: -max(n.midi for n in p))


def stem_figures(notes: list[Note]) -> dict[tuple[int, int], int]:
    """The figure of the stem of every chord where a hollow head (a blanca or a redonda) stands beside black heads or
    on a beam group, by (hand, column): that of its black heads, else what most black heads of its beam group have,
    else a corchea (the user, 2026-11-06, from a printed Chopin mazurka: a hollow head keeps its shape, it tells the
    pianist to hold that note longer; implementation 07, Phase 5)."""
    cols: dict[tuple[int, int], list[Note]] = defaultdict(list)
    group: dict[int, Counter] = defaultdict(Counter)
    for n in notes:
        if not n.grace and not n.covered and not n.stem2 and n.figure is not None:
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
    """What breaks the rules of the product sheet (empty: a valid sheet). Each problem names its column.

    A sheet read "as printed" (``Sheet.printed``; implementation 08, Phase 2) keeps what the print says: puntillos,
    tuplets, beam groups of any length, bar lines, the pentagramas extra (staff 3 and 4, ``Sheet.extra_staff``, ``extra_staff2``), the stem
    side, the beam lines of each stem, second stems and grace notes after their note, and its printed names (they are
    not compared with the spelling rules). :func:`_check_printed` lists what it asks of them. In any other sheet each of
    these is a problem."""
    problems: list[str] = []
    printed = sheet.printed
    if sheet.bars:
        problems.append("the new sheet has no compases (bars)")
    if printed:
        problems += _check_sheet_printed(sheet)
    else:
        if sheet.bar_lines:
            problems.append("bar lines in a sheet that is not printed")
        if sheet.extra_staff is not None or sheet.extra_staff2 is not None:
            problems.append("a pentagrama extra in a sheet that is not printed")
    key = key_at(sheet)
    names = {} if printed else rule_names(sheet)
    heads = {(n.staff, n.frame, n.midi) for n in sheet.notes if not n.stem2}
    staffs = (1, 2)
    if printed and sheet.extra_staff is not None:
        staffs = (1, 2, 3, 4) if sheet.extra_staff2 is not None else (1, 2, 3)
    by_hand: dict[int, list[Note]] = defaultdict(list)
    for n in sheet.notes:
        where = f"f{n.frame}"
        if n.time is not None or n.frame is None:
            problems.append(f"{where}: a note without a column")
            continue
        if printed and n.staff == 3 and sheet.extra_staff is None:
            problems.append(f"{where}: {n.step}{n.octave} is on the pentagrama extra, and the sheet has none")
            continue
        if printed and n.staff == 4 and sheet.extra_staff2 is None:
            problems.append(f"{where}: {n.step}{n.octave} is on the second pentagrama extra, and the sheet has none")
            continue
        if n.staff not in staffs:
            problems.append(f"{where}: {n.step}{n.octave} has no hand")
            continue
        if n.figure not in FIGURES:
            problems.append(f"{where}: {n.step}{n.octave} has no plain figure ({n.figure})")
        if printed:
            problems += _check_printed(n, where, heads)
        else:
            if n.dots:
                problems.append(f"{where}: puntillo on {n.step}{n.octave}")
            if n.tuplet:
                problems.append(f"{where}: tuplet on {n.step}{n.octave}")
            problems += _check_not_printed(n, where)
        if not printed and not n.spelled and (n.step, n.alter, n.octave) != names.get(id(n)):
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
    # a printed sheet's beam group may cross the pentagramas with one stem on one of them: its stems are counted over
    # every staff (a second stem, ``stem2``, is a stem of its own group)
    stems = _beam_stems(sheet.notes) if printed else None
    # a printed sheet (review 3): a grupo of grace notes that goes from one hand to the other leads to the next note
    # of either hand (the engine draws it before that note), not to the next note of each hand
    staves_of: dict[int, set[int]] = defaultdict(set)
    for n in sheet.notes:
        if printed and n.grace and n.beam is not None:
            staves_of[n.beam].add(n.staff)
    across = {b for b, st in staves_of.items() if len(st) > 1}
    for staff, ns in by_hand.items():
        problems += _check_hand(staff, ns, printed=printed, stems=stems, across=across)
    return problems


def _beam_stems(notes: list[Note]) -> Counter:
    """How many stems each beam group has over every staff: one per hand and column (and one per second stem)."""
    seen = {(n.beam, n.staff, n.frame, n.stem2) for n in notes if n.beam is not None and n.frame is not None}
    return Counter(b for b, *_ in seen)


def _check_sheet_printed(sheet: Sheet) -> list[str]:
    """The bar lines and the pentagrama extra of a printed sheet."""
    problems = [
        f"f{f}: a bar line of an unknown kind {kind!r}" for f, kind in sheet.bar_lines if kind not in BAR_KINDS
    ]
    for extra in (sheet.extra_staff, sheet.extra_staff2):
        if extra is not None and (extra.place not in EXTRA_PLACES or extra.hand not in (1, 2)):
            problems.append(f"a pentagrama extra at {extra.place!r} for the hand {extra.hand!r}")
    if sheet.extra_staff2 is not None and sheet.extra_staff is None:
        problems.append("a second pentagrama extra with no first one")
    return problems


def _check_printed(n: Note, where: str, heads: set) -> list[str]:
    """The stems and beam lines of a note of a printed sheet: a second stem stands on a head of its pitch, staff and
    column; beam lines only on a note of a beam group, as many as its figure has (``max(left, right)``: 1 a corchea,
    2 a semicorchea...); a grace note after its note is a grace note."""
    problems = []
    name = f"{n.step}{n.octave}"
    if n.stem2 and (n.staff, n.frame, n.midi) not in heads:
        problems.append(f"{where}: a second stem with no head {name}")
    if n.stem not in (None, 1, -1):
        problems.append(f"{where}: stem {n.stem!r} on {name}")
    if n.beam_counts is not None:
        if n.beam is None:
            problems.append(f"{where}: beam lines on {name}, which has no beam group")
        lines = max(n.beam_counts)
        if min(n.beam_counts) < 0 or n.figure != 4 * 2**lines:
            problems.append(f"{where}: a {n.figure} on {name} with beam lines {n.beam_counts[0]}/{n.beam_counts[1]}")
    if n.grace_after and not n.grace:
        problems.append(f"{where}: 'after' on {name}, which is not a grace note")
    return problems


def _check_not_printed(n: Note, where: str) -> list[str]:
    """What only a printed sheet may say of a note."""
    name = f"{n.step}{n.octave}"
    marks = [
        ("the stem side", n.stem is not None),
        ("beam lines", n.beam_counts is not None),
        ("a second stem", n.stem2),
        ("'after'", n.grace_after),
    ]
    return [f"{where}: {what} on {name} in a sheet that is not printed" for what, on in marks if on]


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
    clef = sheet.clefs.get(staff, "F4" if staff == 2 else "G2")
    for f, st, c in sorted(sheet.clef_changes, key=lambda c: c[0]):
        if st == staff and f <= frame:
            clef = c
    return clef


def _check_hand(
    staff: int,
    notes: list[Note],
    *,
    printed: bool = False,
    stems: Counter | None = None,
    across: set[int] | None = None,
) -> list[str]:
    """Beam groups, grace notes and ornament onsets of one hand (or of the pentagrama extra, ``X``).

    A column may hold two voices (:func:`voices_of`, implementation 07, Phase 5): notes with another figure and no
    beam group, or on another beam group, are a voice of their own, so only the black heads of one beam group must
    share their figure. A hollow head may stand on a beam group (:func:`stem_figures`), and the notes of another voice
    may stand between the notes of a beam group that shares a column with it. A printed sheet's beam groups may be
    of any length, and a column of grace notes drawn after their note (``Note.grace_after``) needs a note before it.
    ``stems`` (a printed sheet, :func:`_beam_stems`): the stems of each beam group over every staff; a group is "of one
    note" only when the whole group has one stem. ``across`` (a printed sheet): the grupos of grace notes that go from
    one hand to the other; a column of them needs no note of its own hand around it."""
    problems = []
    cols: dict[int, list[Note]] = defaultdict(list)
    for n in notes:
        cols[n.frame].append(n)
    frames = sorted(cols)
    hand = {1: "R", 2: "L", 3: "X", 4: "Y"}.get(staff, "?")
    for f in frames:
        for voice in voices_of([n for n in cols[f] if not n.grace and not n.covered], printed=printed):
            figs = {n.figure for n in voice if n.figure is None or n.figure > HOLLOW}
            if len(figs) > 1:
                problems.append(
                    f"f{f} {hand}: one chord, several figures {sorted(figs, key=lambda x: x or 0)}"
                )
    # beams: consecutive columns of this hand, no column of the hand inside left out. A printed sheet: a grupo of
    # grace notes only is the beam of those grace notes (review 3 of implementation 08), not a beam group of notes
    grace_only = (
        {n.beam for n in notes if n.grace and n.beam is not None}
        - {n.beam for n in notes if not n.grace and n.beam is not None}
        if printed
        else set()
    )
    members: dict[int, list[int]] = defaultdict(list)
    for i, f in enumerate(frames):
        for b in {n.beam for n in cols[f] if n.beam is not None and n.beam not in grace_only}:
            members[b].append(i)
    for b, idx in members.items():
        if (len(idx) if stems is None else stems[b]) < 2:
            problems.append(f"f{frames[idx[0]]} {hand}: beam group of one note")
        if len(idx) > MAX_BEAM and not printed:
            problems.append(
                f"f{frames[idx[0]]} {hand}: beam group of {len(idx)} notes (at most {MAX_BEAM})"
            )
        inside = range(idx[0], idx[-1] + 1)
        sides = {n.stem for i in idx for n in cols[frames[i]] if n.beam == b and n.stem}

        def other_voice(i: int) -> bool:  # a printed sheet: only notes with the other stem side stand there
            return printed and all(n.grace or (n.stem and n.stem not in sides) for n in cols[frames[i]])

        gaps = [
            i
            for i in inside
            if i not in idx and any(not n.grace for n in cols[frames[i]]) and not other_voice(i)
        ]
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
        if across and all(n.grace and n.beam in across for n in cols[f]):
            pass  # grace notes across the hands (``across``): their note may be in the other hand
        elif all(n.grace for n in cols[f]):
            if printed and all(n.grace_after for n in cols[f]):
                if not any(not all(n.grace for n in cols[g]) for g in frames[:i]):
                    problems.append(f"f{f} {hand}: a grace note after no note")
            elif next((g for g in frames[i + 1 :] if not all(n.grace for n in cols[g])), None) is None:
                problems.append(f"f{f} {hand}: a grace note with no note after it")
        if any(n.covered for n in cols[f]):
            before = [g for g in frames[:i] if not all(n.covered for n in cols[g])]
            if not before or not any(n.ornaments for n in cols[before[-1]]):
                problems.append(f"f{f} {hand}: 'orn' with no ornament before it")
    return problems
