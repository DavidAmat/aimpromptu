"""A reading -> what the app stores and draws: ``notes.pmn`` and the F1 frames sheet (plan 02 section 6.2, phase 3).

No audio is heard here, so time comes from the figures and one **reference duration**: a negra lasts
:data:`QUARTER_MS` (500 ms, the user's choice of 2026-11-03; a blanca 1 000 ms, a corchea 250 ms). It is the one
setting to change to play a piece faster or slower.

``notes.pmn`` (:func:`to_notes`, :func:`pmn_body`): one note per onset of the reading.

* onset ms = time in negras x the reference duration; the k-th of n decoration notes before a note starts
  (n - k) x :data:`GRACE_MS` earlier (the rule of plan 01, ``frames_from_times``), and lasts :data:`GRACE_MS`; when the note
  before them in the same hand is nearer than n x :data:`GRACE_MS`, they share that gap in n + 1 equal parts, so a decoration
  note never sounds or is drawn before the note that comes before it (plan 02b, phase 1, P036; to port to aimpromptu);
* a plain note of the other hand inside the time of a tuplet takes the onset of the tuplet note it stands nearest to in
  the print (:func:`on_the_tuplet`): the notes of a tuplet stay equal, with no frame between two of them;
* length ms = the full written length (dots and tuplet included: a negra con punto lasts 750 ms);
* the key, and the hand = the pentagrama (1 right hand, 2 left hand);
* tied notes are not in the reading's sheet (``Reading.ties``), so they are not pressed (plan 6.5); the note that starts
  the tie holds on for their length (:func:`held_on`, the user, 2026-11-06);
* when a decoration note would start before 0 ms, every note moves later by whole 40 ms columns (``lead_ms``).

The drawing rules that the research found (the order beside a note, a beam over a clef, the reminder natural sign, two voices, hollow
heads, small print, trills) are the app's own since aimpromptu's implementation 07, Phase 5 (plan 02c, section 4.3): the app's engine draws
what this module writes, with no patch.

The **F1 frames sheet** (:func:`to_frames`) is the app's own format (``aitu_backend.sheet``): it keeps the decisions of
the reading (figures, beam groups, decoration notes, 8va / 8vb, key signature, clefs) and follows the product
rules that ``aitu_backend.sheet.sheet.frames.check`` enforces:

* column = the 40 ms frame of the onset; two different onsets never share a column (a semifusa lasts 31 ms at a
  negra of 500 ms): a later onset that would fall in the column of the one before moves to the next column
  (``info["moved"]`` counts them);
* a plain figure: the printed figure without its dots or tuplet (a negra con punto is drawn as a negra, a corchea
  of a tresillo as a corchea; the length in ``notes.pmn`` keeps the dot). A breve is drawn as a redonda. A chord held
  whole by ties takes the next plain figure that holds its length, never a dotted one and at most a blanca (a corchea
  tied to a fusa is a negra, :func:`_held_figures`);
* one figure per hand and column (the app draws one chord there): when two lines of music of one pentagrama start
  together (a corchea and a negra), the figure of the beamed notes wins and the other notes join their beam group;
  without a beam, the figure most notes have (the shorter on a tie); ``info["two_figures"]`` counts these columns;
* a hollow head stays hollow (the user, 2026-11-06, Mazurkas p. 23): a blanca or a redonda keeps its own figure in that
  chord, and in a beam group too, on the stem of the chord: it tells the pianist to hold that note longer, whatever the
  bar adds up to. :func:`stem_figures` gives the figure of the stem (the app's ``frames.stem_figures`` is the same rule),
  and the app's engine draws the hollow head on it;
* small print in time stays small (the user, 2026-11-06, Piano concerto 1 p. 15): ``Note.print_small`` goes with the note (F1 ``small``), and the
  app's engine draws its head at the size of a decoration note;
* beam groups: consecutive columns of a hand, 2 to 8 of them (the app's ``MAX_BEAM``; longer groups are cut into
  equal parts), no decoration note inside;
* the spelling of aimpromptu (:func:`spell_note`, the user's rule of 2026-11-04): a white key is a natural note, with
  a natural sign when the key signature alters it, and never Dob, Fab, Mi# or Si#; a black key outside the key
  signature takes the sign nearer the key signature (:func:`sign_distance`; a tie, its family); with no key signature, the name that
  ranks higher in the order of sharps or of flats (Sol# and Lab tie: :func:`sharp_columns`); a reminder natural sign
  after an altered note (the app's ``frames.printed_signs``); a chord takes the names that look lightest (:func:`chord_cost`: points
  for signs, crowded seconds, sharps with flats, the height of the chord); a single note
  never at the height of a neighbour that is another key, Si La# Si and not Si Sib Si (:func:`apart_heights`). The name of
  the print is not used
  (the app writes its own signs); the key is the MIDI key of the reading;
* ornaments are left out (plan section 3), except trills (plan 02b, phase 5d): ``trill`` and ``shorttrill`` go with the note, with
  ``Note.trill_acc`` (the accidental printed above the sign) and ``Note.trill_end``, the end of a wavy line as a column between the columns of the onsets
  around it, with two decimals (:func:`trill_frames`: the line ends at the same musical place, whatever the spacing); the app's engine draws them.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any

import numpy as np

from aitu_backend.pmn.columns import encode_hands
from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.sheet import data as app_data
from aitu_backend.sheet.sheet.figures import FIGURES
from aitu_backend.sheet.sheet.frames import MAX_BEAM, check, key_at
from aitu_backend.sheet.sheet.spelling import STEP_PC, WHITE, key_alter, spell
from aitu_backend.sheet.sheet.data import Note, Sheet
from aitu_backend.omr.reading import Reading, Tie, as_reading, written_quarters

__all__ = ["FRAME_MS", "GRACE_MS", "QUARTER_MS", "Converted", "apart_heights", "frames_reading", "frames_text", "pmn_body", "chord_cost", "chord_look",
           "open_chords", "spell_chord", "sharp_columns", "sign_distance", "spell_note", "stem_figures", "to_frames", "to_notes"]

QUARTER_MS = 500.0  # the reference duration: one negra (user, 2026-11-03)
GRACE_MS = 60.0  # a decoration note starts this much before the next one (plan 01 rule)
HOLLOW = 2  # the figures up to this one have a hollow head: redonda, blanca
FRAME_MS = 40.0  # the app's column


SHARP_ORDER = "FCGDAEB"  # Fa Do Sol Re La Mi Si
FLAT_ORDER = "BEADGCF"  # Si Mi La Re Sol Do Fa
TIE_KEY = 8  # the black key between Sol and La: Sol# and Lab rank the same
SHARP_THIRDS = {4, 11}  # Mi, Si
FLAT_THIRDS = {5, 0}  # Fa, Do


def black_without_signature(pc: int, *, sharp: bool = False) -> tuple[str, int]:
    """(step, alter) of a black key when there is no key signature (Do mayor, La menor; user, 2026-11-04).

    The two names of the key are ranked, the sharp name in the order of sharps and the flat name in the order of flats,
    and the higher rank wins: Do# (2nd) over Reb (4th), Mib (2nd) over Re# (4th), Fa# (1st) over Solb (5th), Sib (1st)
    over La# (5th). Sol# and Lab are both 3rd: a tie, which is Lab unless ``sharp`` (:func:`sharp_columns`).
    """
    up, down = WHITE[pc - 1], WHITE[pc + 1]
    ranks = SHARP_ORDER.index(up), FLAT_ORDER.index(down)
    return (up, 1) if ranks[0] < ranks[1] or (ranks[0] == ranks[1] and sharp) else (down, -1)


def sharp_columns(notes: Iterable[tuple[int, int]], key_of: Callable[[int], int]) -> set[int]:
    """The columns where the tie of :func:`black_without_signature` is Sol#; ``notes`` = (column, midi).

    The user's simple rules for that key with no key signature (2026-11-04): a chord like Fa Lab Do is a Lab; a chord
    like Mi Sol# Si is a Sol#, unless a flat came before, because any flat before means flats; nothing clear is a Lab.
    A chord is every note of the column, in both hands; "like" means a note a third away: Mi or Si for Sol#, Fa or Do
    for Lab. A chord with both, such as Sol Si Fa, is not clear.
    """
    columns: dict[int, set[int]] = defaultdict(set)
    for column, midi in notes:
        columns[column].add(midi % 12)
    out: set[int] = set()
    flat_before = False
    for column in sorted(columns):
        pcs, key = columns[column], key_of(column)
        tie = key == 0 and TIE_KEY in pcs
        if tie and pcs & SHARP_THIRDS and not pcs & FLAT_THIRDS and not flat_before:
            out.add(column)
        flat_before = flat_before or (tie and column not in out) or any(
            spell_note(60 + pc, key)[1] < 0 for pc in pcs if pc != TIE_KEY or key != 0)
    return out


def spell_note(midi: int, key: int, *, sharp: bool = False) -> tuple[str, int, int]:
    """(step, alter, octave) of a key in a key signature, in the aimpromptu style (user, 2026-11-04).

    The sheet is for a pianist, so the name follows the key of the piano and not the harmony:

    1. a note of the key signature keeps its name and prints no sign (also Dob with 6 flats, Mi# with 6 sharps);
    2. a white key is a natural note, with a natural sign when the key signature alters that name: never Dob, Fab,
       Mi# or Si# as a printed sign (with Si Mi La Re flat, the key Si is a Si with a natural sign, not a Dob);
    3. a black key outside the key signature takes the sign nearer the key signature (:func:`sign_distance`, the user,
       2026-11-09): with Si Mi La Re flat Solb (the next flat) ties with Fa# (the first sharp) and the family wins, a
       Solb; with Si Mi La flat Solb is the second flat, so Fa#; with Si flat, Do# (2nd sharp) and not Reb (3rd flat);
    4. with no key signature, a black key takes the name that ranks higher (:func:`black_without_signature`); ``sharp``
       settles the tie of Sol# and Lab (:func:`sharp_columns`).

    Rule 2 replaces rule 4 of the app's ``spelling.spell`` (the copy of the app is not changed): a note that differs
    from the app's rule gets ``spelled`` (the ``sp`` tag of F1), which the app keeps and ``frames.check`` accepts.
    """
    if key == 0 and midi % 12 not in WHITE:
        step, alter = black_without_signature(midi % 12, sharp=sharp)
        return step, alter, (midi - STEP_PC[step] - alter) // 12 - 1
    step, alter, octave = spell(midi, key)
    if alter and alter != key_alter(key, step) and midi % 12 in WHITE:
        return WHITE[midi % 12], 0, midi // 12 - 1
    pc = midi % 12
    if pc not in WHITE and alter != key_alter(key, step):  # a black key outside the key signature: the nearer sign
        up, down = (WHITE[pc - 1], 1), (WHITE[(pc + 1) % 12], -1)
        near = min((up, down), key=lambda n: (sign_distance(*n, key), n[1] != (1 if key > 0 else -1)))
        if near != (step, alter):
            step, alter = near
            octave = (midi - STEP_PC[step] - alter) // 12 - 1
    return step, alter, octave


def sign_distance(step: str, alter: int, key: int) -> int:
    """How far a sharp or a flat stands from the key signature (the user, 2026-11-09): a sharp counts its place in the
    order of sharps (Fa Do Sol Re La Mi Si) after the sharps of the key signature, a flat its place in the order of flats
    (Si Mi La Re Sol Do Fa) after its flats; the other family counts from the start. With 4 flats Solb is 1 (the next
    flat) and Fa# is 1; with 3 flats Solb is 2 and Fa# 1; with 1 flat Reb is 3 and Do# 2. 0 or less: in the key
    signature."""
    if alter > 0:
        return SHARP_ORDER.index(step) + 1 - max(key, 0)
    return FLAT_ORDER.index(step) + 1 - max(-key, 0)


RARE = {("C", -1), ("F", -1), ("E", 1), ("B", 1)}  # Dob, Fab, Mi#, Si#


def _names_of(pc: int) -> list[tuple[str, int]]:
    """Every name of a key with at most one alteration: Si and Dob, Sib and La#, Re alone."""
    return [(step, alter) for step in "CDEFGAB" for alter in (-1, 0, 1) if (STEP_PC[step] + alter) % 12 == pc]


def _named(midi: int, step: str, alter: int) -> tuple[str, int, int]:
    return step, alter, (midi - STEP_PC[step] - alter) // 12 - 1


def chord_look(names: list[tuple[str, int, int]], key: int) -> dict[str, int]:
    """What the pianist sees of a spelling of a chord, without the names: the signs printed, the crowded places and the
    height. Two spellings with one look draw the same picture with the heads one line apart."""
    printed = [(s, a) for s, a, _ in names if a != key_alter(key, s)]
    kinds = {a for _, a in printed}
    alters = {a for _, a, _ in names if a}
    places = [o * 7 + "CDEFGAB".index(s) for s, _, o in names]
    loud = [a != key_alter(key, s) for s, a, _ in names]
    look = {"one_line": 0, "loud_seconds": 0, "naturals": sum(a == 0 for _, a in printed),
            "sharps_flats": sum(a != 0 for _, a in printed),
            "sharp_and_flat": int(1 in kinds and -1 in kinds),
            "three_kinds": int(1 in alters and -1 in alters and 0 in kinds),
            "flats_by_naturals": sum(a < 0 for _, a in printed) * (key > 0 and 0 in kinds),
            "height": max(places) - min(places)}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            gap = abs(places[i] - places[j])
            look["one_line"] += gap == 0
            look["loud_seconds"] += gap == 1 and (loud[i] or loud[j])
    return look


#: The points of :func:`chord_cost`, in twentieths of a point so that they stay whole numbers.
POINTS = {"one_line": 120, "loud_seconds": 60, "naturals": 20, "sharp_and_flat": 120, "three_kinds": 60,
          "flats_by_naturals": 30, "height": 20}


def chord_cost(names: list[tuple[str, int, int]], key: int, today: list[tuple[str, int, int]] | None = None) -> tuple:
    """How heavy a spelling of a chord looks to the pianist, in points; the lightest wins (the user's choices of
    2026-11-09 in the gallery "Cómo nombrar un acorde": 31 chords of 2 to 4 notes and 6 chords of real passages, every
    choice reproduced). In points:

    * a natural sign 1; a sharp or a flat 1, and 0.2 more for each place it stands away from the key signature
      (:func:`sign_distance`: with 4 flats Solb is the next flat, with 3 flats the second; Fa# is always the first
      sharp); a white key written with a sign (Dob, Fab, Mi#, Si#) 1.5 more, once for all its octaves ("Do-b is a much
      stranger flat... Si-natural and Re# and Fa# are super common ones");
    * a second 3 when one of its notes prints a sign; 0 when both take their sign from the key signature, because then
      nothing crowds them (Solb Lab with 6 flats stays: "one single natural sign even if two notes are 1 tone away");
    * two notes on one line or space 6;
    * a printed sharp with a printed flat 6 ("very very hard to process a sharp and flat at the same time");
    * a sharp, a flat and a natural sign in one chord 3, the key signature's alterations included (Sol Sib Re# with 4
      sharps: "not intuitive");
    * each printed flat beside a natural sign in a key of sharps 1.5 ("select a sharp in a key signature of sharps");
    * the height of the chord, 1 per line or space from the lowest note to the highest ("shorter distance is preferred").

    A tie keeps the family of the key signature (Solb Lab with 2 flats, not Fa# Sol#), then the names of single notes
    (:func:`spell_note`), then the nearer signs.
    """
    look = chord_look(names, key)
    rank = sum(4 * (SHARP_ORDER if a > 0 else FLAT_ORDER).index(s) for s, a, _ in names if a and a != key_alter(key, s))
    points = sum(POINTS.get(k, 0) * v for k, v in look.items()) + 20 * look["sharps_flats"] + rank
    off = sum(1 for s, a, _ in names if a and a != key_alter(key, s) and key and (a > 0) != (key > 0))
    renamed = sum(n != t for n, t in zip(names, today)) if today else 0
    return points, off, renamed, rank


def spell_chord(midis: list[int], key: int, today: list[tuple[str, int, int]] | None = None) -> list[tuple[str, int, int]]:
    """The names of a chord (MIDI keys of one hand in one column) by :func:`chord_cost`, every octave of a key with one
    name, so a chord never has a Do and a Si# of one key. ``today``: the names of :func:`spell_note`.

    A chord leaves the names of single notes only to look lighter (the user, 2026-11-09: "in the case of chords we will
    always prioritize the rendering"). The points choose the look (:func:`chord_look`: the signs, the crowded places, the
    height); among the spellings with that look, ``today`` stays when it is one of them (an octave Solb with 4 flats is
    not a Fa#), and otherwise the signs nearest the key signature win (:func:`sign_distance`; a tie, the family of the
    key signature: Fa# Sol# and Solb Lab with 2 flats are 4 places each, so Solb Lab)."""
    pcs = sorted({m % 12 for m in midis})
    best: list[tuple[str, int, int]] | None = None
    for choice in itertools.product(*(_names_of(pc) for pc in pcs)):
        by_pc = dict(zip(pcs, choice))
        names = [_named(m, *by_pc[m % 12]) for m in midis]
        if best is None or chord_cost(names, key, today) < chord_cost(best, key, today):
            best = names
    if not best:
        return []
    look = chord_look(best, key)
    if today and chord_look(today, key) == look:
        return today
    same = []  # the spellings that draw the same picture as the lightest one: the nearest signs name it
    for choice in itertools.product(*(_names_of(pc) for pc in pcs)):
        by_pc = dict(zip(pcs, choice))
        names = [_named(m, *by_pc[m % 12]) for m in midis]
        if chord_look(names, key) == look:
            printed = [(s, a) for s, a, _ in names if a and a != key_alter(key, s)]
            same.append((sum(sign_distance(s, a, key) for s, a in printed), chord_cost(names, key, today)[1:], names))
    return min(same)[2]


def open_chords(notes: list[app_data.Note], key_of: Callable[[int], int]) -> None:
    """The names of every chord of the sheet by :func:`spell_chord` (user, 2026-11-09; it replaces the rule of P069,
    thirds before seconds for a white key only). A chord is the notes of one hand in one column, decoration notes apart;
    a single note keeps :func:`spell_note`."""
    chords: dict[tuple, list[app_data.Note]] = defaultdict(list)
    for n in notes:
        chords[(n.staff, n.frame, bool(n.grace))].append(n)
    for (_, frame, _), chord in chords.items():
        if len({n.midi for n in chord}) < 2:
            continue
        key = key_of(frame)
        today = [(n.step, n.alter, n.octave) for n in chord]
        for n, name in zip(chord, spell_chord([n.midi for n in chord], key, today)):
            n.step, n.alter, n.octave = name
            n.spelled = name != spell(n.midi, key)


def _other_black_name(n: app_data.Note) -> tuple[str, int, int] | None:
    """The other name of a black key: La# for Sib, Sib for La#. None for a white key."""
    pc = n.midi % 12
    if pc in WHITE:
        return None
    step, alter = (WHITE[pc - 1], 1) if n.alter < 0 else (WHITE[(pc + 1) % 12], -1)
    return _named(n.midi, step, alter)


def apart_heights(notes: list[app_data.Note], key_of: Callable[[int], int]) -> None:
    """A single note does not stand at the height of a neighbour that is another key (user, 2026-11-09).

    In Si Sib Si, or in Si Sib alone, the heads stand at one height and only a small sign tells them apart, so the
    eye reads one repeated note. The black key takes its other name, Si La# Si, because a head at another height is
    seen at once, even when it costs a sharp against a key signature of flats (or a flat against sharps) and a sign on
    the note before or after. The figures do not matter.

    The rule goes before the family of the key signature and after the chord rules (:func:`open_chords`). Its limits:
    only a black key changes, and only when it is the one note of its hand in its column (a decoration note too); the
    neighbours are the columns just before and after in that hand, chords included. The other name must not meet
    another key at its height within two columns either side (Re# Fa# Do# Do Re# stays: Reb would stand between two
    Re#). When both names meet one (Mi Mib Re, Do Do# Re) and there is no key signature, the sharp name is written:
    Mi Re# Re, Do Do# Re (the user's choice); with a key signature the name stays.
    """
    columns: dict[int, dict[tuple[int, bool], list[app_data.Note]]] = defaultdict(lambda: defaultdict(list))
    for n in notes:
        if not n.covered:
            columns[n.staff][(n.frame, not n.grace)].append(n)  # a decoration note comes before the note of its column
    for by_col in columns.values():
        cols = [by_col[c] for c in sorted(by_col)]
        for i, col in enumerate(cols):
            if len(col) != 1 or (other := _other_black_name(col[0])) is None:
                continue
            n = col[0]

            def clash(name: tuple[str, int, int], reach: int, n: app_data.Note = n, i: int = i) -> bool:
                return any((m.step, m.octave) == (name[0], name[2]) and m.midi != n.midi
                           for j in range(i - reach, i + reach + 1) if j != i and 0 <= j < len(cols) for m in cols[j])

            if not clash((n.step, n.alter, n.octave), 1):
                continue
            key = key_of(n.frame)
            if not clash(other, 2):
                n.step, n.alter, n.octave = other
            elif key == 0 and other[1] > 0:
                n.step, n.alter, n.octave = other  # both names meet a neighbour: the sharp
            n.spelled = (n.step, n.alter, n.octave) != spell(n.midi, key)


@dataclass
class Timed:
    note: Note
    on_ms: float
    len_ms: float


@dataclass
class Converted:
    notes: Notes
    timed: list[Timed]
    info: dict[str, Any] = field(default_factory=dict)


def held_on(r: Reading) -> dict[int, Fraction]:
    """``id`` of a note -> the negras its ties add: a tied note is one sounding note with its first onset (the user, 2026-11-06: Nocturnes p. 26). A tie belongs to the last onset of its key in
    its hand, so a chain of ties, and a tie that arrives from the system before, reach the first note."""
    onsets: dict[tuple[int, int], list] = defaultdict(list)
    for n in sorted((n for n in r.sheet.notes if not n.grace), key=lambda n: n.time):
        onsets[(n.staff, n.midi)].append(n)
    out: dict[int, Fraction] = defaultdict(Fraction)
    for t in r.ties:
        before = [n for n in onsets[(t.staff, t.midi)] if n.time < t.time]
        if before and t.length is not None:
            out[id(before[-1])] += t.length
    return out


def on_the_tuplet(notes: list, ties: list = ()) -> dict[tuple[int, Fraction], Fraction]:
    """(hand, time) -> the time it takes. A plain note under a tuplet of the other hand would open a frame of its own between two notes of the tuplet, and the gap shows in the drawing (the user,
    2026-11-06: Sonatas p. 23). So it joins the tuplet note nearest to it in the print: which one has no meaning for the music, and the reading keeps its exact time. Only for notes with a place on
    the page. A plain note shorter than the notes of the tuplet stays, so a faster line keeps its rhythm, and two onsets of a hand never fall on one. A tied note of the tuplet keeps its place in
    the run: a chord printed under it sounds there, before the rest of the run (the user, 2026-11-06: Nocturnes p. 26). A plain note that has a plain note of the tuplet's
    own hand on its vertical line (the same time) stays there: the vertical line decides (the user, 2026-11-15; plan 02b, phase 5b: Polonaises p. 16, Nocturnes p. 29,
    Piano concerto 2 p. 25)."""
    runs: dict[int, list] = defaultdict(list)
    for n in notes:
        if n.tuplet and not n.grace and n.tgroup is not None and getattr(n, "at", None):
            runs[n.tgroup].append(n)
    plain: dict[tuple[int, Fraction], list] = defaultdict(list)
    for n in notes:
        if not n.tuplet and not n.grace and getattr(n, "at", None):
            plain[(n.staff, n.time)].append(n)
    out: dict[tuple[int, Fraction], Fraction] = {}
    for group, g in runs.items():
        if len({n.time for n in g}) < 3:
            continue
        g = g + [t for t in ties if t.tgroup == group and t.at]
        ts = sorted({n.time for n in g})
        step = (ts[-1] - ts[0]) / (len(ts) - 1)
        # the tuplet ends where its last note ends: a tuplet of mixed figures (an 8th and 16ths of a 5:4) has a larger mean step than its last note, and that step reached
        # past the barline, so the first chord of the next bar joined the last note of the tuplet (plan 02b, phase 5b: Mazurkas p. 34, 36 drawn at 35.8)
        end = max(n.time + ((n.length or 0) if isinstance(n, Tie) else written_quarters(n)) for n in g if n.time == ts[-1])  # a tie end of the tuplet carries its written length
        hands = {n.staff for n in g}
        for (hand, t), chord in sorted(plain.items(), key=lambda kv: kv[0][1]):
            if hand in hands or not ts[0] < t < end or t in ts or min(written_quarters(n) for n in chord) < step:
                continue
            if any((h, t) in plain for h in hands):
                continue  # a plain note of the tuplet's own hand sounds at t, on the same vertical line: the note stays there (the user, 2026-11-15: Polonaises p. 16)
            x = sum(n.at[0] for n in chord) / len(chord)
            near = min(g, key=lambda n: abs(n.at[0] - x)).time
            if (hand, near) not in plain and near not in {v for k, v in out.items() if k[0] == hand}:
                out[(hand, t)] = near
    return out


def _ms_of(r: Reading, quarter_ms: float, grace_ms: float) -> list[Timed]:
    sheet, held = r.sheet, held_on(r)
    joined = on_the_tuplet(sheet.notes, r.ties)
    slots: dict[tuple[int, Fraction], int] = defaultdict(int)
    for n in sheet.notes:
        if n.grace:
            k = (n.staff, n.time)
            slots[k] = max(slots[k], n.gslot + 1)
    # a decoration note stands between the note before it and its main note (plan 02b, phase 1, P036): when the note before, in the same hand, is nearer than the
    # usual time of the decoration notes, they share that gap, so none of them sounds or is drawn before it (a 16th of a group of nine lasts 56 ms, GRACE_MS is 60)
    onsets: dict[int, list[float]] = defaultdict(list)
    for n in sheet.notes:
        if not n.grace:
            onsets[n.staff].append(float(joined.get((n.staff, n.time), n.time)) * quarter_ms)
    for v in onsets.values():
        v.sort()
    out = []
    for n in sheet.notes:
        on = float(joined.get((n.staff, n.time), n.time)) * quarter_ms
        if n.grace:
            k = slots[(n.staff, n.time)]
            step = grace_ms
            before = [t for t in onsets.get(n.staff, []) if t < on - 1e-6]
            if before and k * grace_ms >= on - before[-1]:
                step = (on - before[-1]) / (k + 1)
            on -= (k - n.gslot) * step
            length = step
        else:
            length = float(written_quarters(n) + held.get(id(n), 0)) * quarter_ms
        out.append(Timed(n, on, max(length, 1.0)))
    return out


def to_notes(x: Reading | Sheet, *, quarter_ms: float = QUARTER_MS, grace_ms: float = GRACE_MS) -> Converted:
    """The onsets of a reading as the app's ``Notes`` (key 0 = A0, ms, hand). Unisons of one hand at one onset are
    one note (the longer kept), as the app's matrix holds them."""
    timed = _ms_of(as_reading(x), quarter_ms, grace_ms)
    low = min((t.on_ms for t in timed), default=0.0)
    lead = math.ceil(-low / FRAME_MS) * FRAME_MS if low < 0 else 0.0
    for t in timed:
        t.on_ms += lead
    best: dict[tuple, Timed] = {}
    for t in timed:
        k = (t.note.midi, t.note.staff, round(t.on_ms, 6))
        if k not in best or t.len_ms > best[k].len_ms:
            best[k] = t
    kept = sorted(best.values(), key=lambda t: (t.on_ms, t.note.midi))
    kept = [t for t in kept if 21 <= t.note.midi <= 108]
    notes = Notes.build(key=[t.note.midi - 21 for t in kept], on_ms=[t.on_ms for t in kept],
                        len_ms=[t.len_ms for t in kept], hand=[t.note.staff if t.note.staff in (1, 2) else 0
                                                              for t in kept])
    return Converted(notes=notes, timed=kept, info={"lead_ms": lead, "unisons_merged": len(timed) - len(best),
                                                    "quarter_ms": quarter_ms})


def pmn_body(notes: Notes, *, title: str = "") -> dict[str, Any]:
    """The body of a ``notes.pmn`` file (version 2, the app's stored notes; ``notes_from_pmn`` reads it)."""
    end = float(np.max(notes.on_ms + notes.len_ms)) if len(notes) else 0.0

    def ms(v: float) -> float | int:
        r = round(float(v), 3)
        return int(r) if r.is_integer() else r

    return {"format": "aimpromptu-pmn", "version": 2, "lowestMidi": 21, "keys": 88, "frameMs": 10,
            "timeUnit": "ms", "durationMs": ms(end), "title": title or None,
            "id": notes.id.tolist(), "key": notes.key.tolist(), "onMs": [ms(v) for v in notes.on_ms],
            "lenMs": [ms(v) for v in notes.len_ms], "velocity": notes.velocity.tolist(),
            "hand": encode_hands(notes.hand), "removed": [], "handGuessed": []}


# ------------------------------------------------------------------ F1 frames


TRILLS = ("trill", "shorttrill")


def trill_frames(ends: list, onsets: list[tuple[Fraction, int]], quarter_ms: float = QUARTER_MS) -> None:
    """The end of each wavy line as a column of the app (``Note.trill_end`` of the frames note, rounded to two decimals as F1 writes it,
    ``~>f61.53``; 07 Phase 4 in aimpromptu): between the columns of the reading's onsets just before and just after the end's time, at the same share
    of the time between them (the user's rule of 2026-11-15: the line ends between the same two onsets as in the print, however close the app sets
    them). After the last onset: by the reference duration."""
    pts = sorted(set(onsets))
    for note, end in ends:
        before = [p for p in pts if p[0] <= end]
        after = [p for p in pts if p[0] > end]
        if not before:
            note.trill_end = float(after[0][1]) if after else None
        elif not after:
            tp, fp = before[-1]
            note.trill_end = round(fp + float(end - tp) * quarter_ms / FRAME_MS, 2)
        else:
            (tp, fp), (tn, fn) = before[-1], after[0]
            note.trill_end = round(fp + (fn - fp) * float((end - tp) / (tn - tp)), 2)


def _frame(ms: float) -> int:
    return int(math.floor(round(ms / FRAME_MS, 9) + 0.5))


def _plain(fig: int | None) -> int:
    if fig is None:
        return 4
    if fig == 0 or fig < 1:
        return 1
    return min((f for f in FIGURES if f >= fig), default=64) if fig not in FIGURES else fig


def to_frames(x: Reading | Sheet, *, quarter_ms: float = QUARTER_MS, grace_ms: float = GRACE_MS, voices: bool = True
              ) -> tuple[app_data.Sheet, dict[str, Any]]:
    """The F1 frames sheet of a reading (the app's ``Sheet``) and what the conversion had to change. ``voices``: a column keeps the voices of a hand (the app's ``frames.voices_of``); False: one chord,
    as the synthetic samples of the frames engine were drawn."""
    r = as_reading(x)
    conv = to_notes(r, quarter_ms=quarter_ms, grace_ms=grace_ms)
    sheet = r.sheet
    info: dict[str, Any] = {"lead_ms": conv.info["lead_ms"], "moved": 0, "two_figures": 0, "beams_cut": 0,
                            "beam_notes_dropped": 0}
    # columns: distinct onsets keep distinct columns, in time order
    col_of: dict[float, int] = {}
    prev = -1
    for ms in sorted({round(t.on_ms, 6) for t in conv.timed}):
        c = _frame(ms)
        if c <= prev:
            c = prev + 1
            info["moved"] += 1
        col_of[ms] = c
        prev = c
    key0 = sheet.bars[0].key if sheet.bars else (sheet.key or 0)
    key_changes: list[tuple[int, int]] = []

    def first_col(t: Fraction, staff: int | None = None) -> int:
        cands = [col_of[round(tt.on_ms, 6)] for tt in conv.timed
                 if tt.note.time >= t and (staff is None or tt.note.staff == staff)]
        return min(cands) if cands else _frame(float(t) * quarter_ms + conv.info["lead_ms"])

    k_prev = key0
    for b in sheet.bars[1:]:
        if b.key != k_prev:
            key_changes.append((first_col(b.start), b.key))
            k_prev = b.key
    clef_changes = [(first_col(t, staff), staff, c) for t, staff, c in sheet.clef_changes]
    out = app_data.Sheet(notes=[], clefs=dict(sheet.clefs) or {1: "G2", 2: "F4"},
                         clef_changes=app_data.collapse_clefs(clef_changes, dict(sheet.clefs) or {1: "G2", 2: "F4"}),
                         key=key0, key_changes=key_changes, quarter_ms=quarter_ms)
    key_of = key_at(out)
    # a unison of one hand at one onset (one head with two stems, written twice in a reading) is one note in the
    # matrix with the longer length (to_notes); the drawing takes the figure and beam of the beamed entry when there is
    # one, so the beam group it belongs to stays whole (phase 4, P070: the merged negra had dropped it)
    beamed: dict[tuple, Any] = {}
    size = Counter(n.beam for n in sheet.notes)
    for n in sheet.notes:
        if n.beam is not None and not n.grace and n.time is not None:
            k = (n.midi, n.staff, n.time)
            if voices and k in beamed and size[n.beam] > size[beamed[k].beam]:
                del beamed[k]  # a head on the beams of two voices stays on the larger group, as ``merge_unisons`` does
            beamed.setdefault(k, n)
    sharps = sharp_columns(((col_of[round(t.on_ms, 6)], t.note.midi) for t in conv.timed), key_of)
    held = held_on(r)
    grown: dict[int, int] = {}
    ends: list = []
    for t in conv.timed:
        n = t.note
        length = held.get(id(n))
        own = _plain(n.figure)
        if (n.beam is None or voices) and not n.grace and (n.midi, n.staff, n.time) in beamed and beamed[(n.midi, n.staff, n.time)] is not n:
            n = beamed[(n.midi, n.staff, n.time)]
            info["unison_beamed"] = info.get("unison_beamed", 0) + 1
        frame = col_of[round(t.on_ms, 6)]
        step, alter, octave = spell_note(n.midi, key_of(frame), sharp=frame in sharps)
        out.notes.append(app_data.Note(time=None, staff=n.staff, step=step, alter=alter, octave=octave,
                                       spelled=(step, alter, octave) != spell(n.midi, key_of(frame)),
                                       figure=(max(_plain(n.figure), 8) if n.grace else
                                               own if voices and own <= HOLLOW else _plain(n.figure)),
                                       beam=None if n.grace else n.beam, grace=n.grace, gslot=0,
                                       ottava=n.ottava, frame=frame, on_ms=t.on_ms, len_ms=t.len_ms,
                                       mark=n.mark))
        out.notes[-1].print_small = getattr(t.note, "print_small", False)
        trill = tuple(o for o in t.note.ornaments if o in TRILLS)
        if trill:
            out.notes[-1].ornaments = trill
        out.notes[-1].trill_acc = getattr(t.note, "trill_acc", None)
        if getattr(t.note, "trill_end", None) is not None and not t.note.grace:
            ends.append((out.notes[-1], t.note.trill_end))
        if length:
            grown[id(out.notes[-1])] = _figure_holding(written_quarters(t.note) + length, _plain(n.figure))
    trill_frames(ends, [(t.note.time, col_of[round(t.on_ms, 6)]) for t in conv.timed if not t.note.grace and t.note.time is not None], quarter_ms)
    open_chords(out.notes, key_of)
    apart_heights(out.notes, key_of)
    _held_figures(out.notes, grown)
    _one_figure_per_column(out.notes, info, voices)
    _beam_rules(out.notes, info)
    out.sort()
    # the check of the app knows one voice per hand and one figure per chord (plan 02, "Port to aimpromptu")
    stems = stem_figures(out.notes)
    shown = replace(out, notes=[replace(n, figure=stems.get((n.staff, n.frame), n.figure)) if not n.grace else n for n in out.notes])
    info["problems"] = [p for p in check(shown) if not (voices and ("several figures" in p or "broken by" in p))]
    return out, info


def _figure_holding(length: Fraction, printed: int) -> int:
    """The next plain figure that holds a length, never a dotted one (the user: a corchea and a fusa are a negra), never shorter than the printed figure, and at most a blanca (the user,
    2026-11-06: a long tie must not turn a corchea into a redonda): only a note printed longer stays longer."""
    return min(printed, max(HOLLOW, max((f for f in FIGURES if Fraction(4, f) >= length), default=FIGURES[0])))


def _held_figures(notes: list[app_data.Note], grown: dict[int, int]) -> None:
    """A chord held whole by ties takes the figure of its length. The app draws one figure per chord, so a chord with only some of its heads tied keeps its figure: ``len_ms`` still holds them on."""
    cols: dict[tuple[int, int], list[app_data.Note]] = defaultdict(list)
    for n in notes:
        if not n.grace:
            cols[(n.staff, n.frame)].append(n)
    for ns in cols.values():
        if all(id(n) in grown for n in ns):
            for n in ns:
                n.figure = grown[id(n)]


def _one_figure_per_column(notes: list[app_data.Note], info: dict, voices: bool = False) -> None:
    cols: dict[tuple[int, int], list[app_data.Note]] = defaultdict(list)
    for n in notes:
        if not n.grace:
            cols[(n.staff, n.frame)].append(n)
    for ns in cols.values():
        figs = {n.figure for n in ns}
        beams = [n.beam for n in ns if n.beam is not None]
        if len(figs) <= 1 and len(set(beams)) <= 1 and (not beams or len(beams) == len(ns)):
            continue
        if len(figs) > 1:
            info["two_figures"] += 1
        if voices and not (len(beams) == len(ns) and len(set(beams)) == 1):
            continue  # stems up and stems down: each voice keeps its own figure and beam
        black = ([n for n in ns if n.figure > HOLLOW] or ns) if voices else ns  # the black heads decide; a hollow head stays hollow
        beams = [n.beam for n in black if n.beam is not None]
        if beams:
            beam = Counter(beams).most_common(1)[0][0]
            fig = Counter(n.figure for n in black if n.beam == beam).most_common(1)[0][0]
        else:
            beam = None
            c = Counter(n.figure for n in black)
            top = max(c.values())
            fig = max(f for f, v in c.items() if v == top)  # the shorter figure on a tie
        for n in black:
            n.figure = fig
        for n in ns:
            n.beam = beam


def stem_figures(notes: list[app_data.Note]) -> dict[tuple[int, int], int]:
    """The figure of the stem of every chord where a hollow head stands beside black heads or on a beam, by hand and
    column: that of its black heads, else what most black heads of its beam group have, else a corchea."""
    cols: dict[tuple[int, int], list[app_data.Note]] = defaultdict(list)
    group: dict[int, Counter] = defaultdict(Counter)
    for n in notes:
        if not n.grace:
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


def _beam_rules(notes: list[app_data.Note], info: dict) -> None:
    """Beam groups as the app wants them: per hand, runs of consecutive columns of the hand, 2 to MAX_BEAM."""
    hand_cols: dict[int, list[int]] = defaultdict(list)
    for n in notes:
        if not n.grace:
            hand_cols[n.staff].append(n.frame)
    for s in hand_cols:
        hand_cols[s] = sorted(set(hand_cols[s]))
    members: dict[int, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))  # beam -> staff -> columns
    beams_at: dict[tuple[int, int], set[int | None]] = defaultdict(set)
    for n in notes:
        if n.beam is not None:
            if HOLLOW < (n.figure or 0) < 8:
                n.beam = None
                info["beam_notes_dropped"] += 1
                continue
            members[n.beam][n.staff].add(n.frame)
    for n in notes:
        if not n.grace:
            beams_at[(n.staff, n.frame)].add(n.beam)
    new_id = max((b for b in members), default=0) + 1
    assign: dict[tuple[int, int, int], int | None] = {}  # (beam, staff, column) -> new beam
    for beam, per in members.items():
        runs_per: dict[int, list[list[int]]] = {}
        for staff, cs in per.items():
            seq = hand_cols[staff]
            voices = any(beams_at[(staff, c)] - {beam} for c in cs)  # another voice stands on a column of this beam, so what stands between its stems is that voice
            runs, cur = [], []
            for c in seq:
                if c < min(cs) or c > max(cs):
                    continue
                if c in cs:
                    cur.append(c)
                elif cur and not voices:  # a column of this hand inside the group but outside it: the group is cut there
                    runs.append(cur)
                    cur = []
            if cur:
                runs.append(cur)
            parts = []
            for run in runs:
                k = math.ceil(len(run) / MAX_BEAM)
                if k > 1:
                    info["beams_cut"] += 1
                size = math.ceil(len(run) / k)
                parts += [run[i:i + size] for i in range(0, len(run), size)]
            runs_per[staff] = parts
        whole = all(len(p) == 1 for p in runs_per.values())
        for staff, parts in runs_per.items():
            for i, part in enumerate(parts):
                if len(part) < 2:
                    gid = None
                    info["beam_notes_dropped"] += len(part)
                elif whole and all(len(p[0]) >= 2 for p in runs_per.values()):
                    gid = beam  # one run in each hand: the group (cross-staff too) is kept
                else:
                    gid = new_id
                    new_id += 1
                for c in part:
                    assign[(beam, staff, c)] = gid
    for n in notes:
        if n.beam is not None:
            n.beam = assign.get((n.beam, n.staff, n.frame))


def frames_text(sheet: app_data.Sheet) -> str:
    from aitu_backend.sheet.sheet import f1 as app_f1

    return app_f1.write(sheet, mode="frames")


def frames_reading(x: Reading | Sheet, *, quarter_ms: float = QUARTER_MS) -> Reading:
    """What the app's frames engine **draws** of a reading, as a reading in onset order (time = the column in negras
    of the reference duration, so it draws and converts like any reading; key changes too): plain
    figures, beam groups as the app cuts them, no tuplets, no tied notes. The truth of a sample drawn by that engine
    (plan 6.3: those samples are scored by onset order; a dot that is not drawn can not be read)."""
    fs, info = to_frames(x, quarter_ms=quarter_ms, voices=False)
    unit = Fraction(round(FRAME_MS * 1000), round(quarter_ms * 1000))  # one column, in negras
    notes = [Note(time=n.frame * unit, staff=n.staff, step=n.step, alter=n.alter, octave=n.octave,
                      figure=n.figure, beam=n.beam, grace=n.grace, gslot=n.gslot, ottava=n.ottava)
             for n in fs.notes]
    sheet = Sheet(notes=notes, clefs=dict(fs.clefs), clef_changes=[(f * unit, s, c) for f, s, c in fs.clef_changes],
                  key=fs.key, key_changes=[(f * unit, k) for f, k in fs.key_changes]).sort()
    return Reading(sheet=sheet, source="frames view", meta={"conversion": {k: v for k, v in info.items()
                                                                           if k != "problems"}})
