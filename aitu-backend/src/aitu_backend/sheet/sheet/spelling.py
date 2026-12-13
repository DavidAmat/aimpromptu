"""Spelling of the new sheet: the name of every note and the signs it prints (implementation 03, Phase 2; the user's
rules of 2026-11-04 and 2026-11-09 since implementation 07, Phase 5).

Without compases there is no "an accidental lasts until the end of the compás". The sheet is for a pianist, so the
name follows the key of the piano and not the harmony. **A single note** (:func:`spell`) has a name that is a pure
function of its key (the pitch) and the armadura in force:

1. every note outside the armadura carries its sign each time it appears (no memory of earlier notes);
2. a becuadro only cancels a note of the armadura;
3. no double sharps or double flats;
4. a note of the armadura keeps its name and prints no sign (also Dob with 6 bemoles, Mi# with 6 sostenidos);
5. a white key is a natural note, with a becuadro when the armadura alters that name: never Dob, Fab, Mi# or Si# as a
   printed sign (Mi mayor: the key Fa is Fa with a becuadro, not Mi#; Fa mayor: the key Si is Si, not Dob);
6. a black key outside the armadura takes the sign nearer the armadura (:func:`sign_distance`; a tie, the family of
   the armadura): with Si Mi La Re bemol, Solb (the next bemol) ties with Fa# (the first sostenido), so Solb; with
   Si bemol, Do# (the 2nd sostenido) and not Reb (the 3rd bemol);
7. with no armadura, a black key takes the name that ranks higher in the order of sostenidos or of bemoles
   (:func:`black_without_signature`): Do#, Mib, Fa#, Sib; Sol# and Lab tie, which is Lab, unless the column says
   Sol# (:func:`sharp_columns`).

**The whole sheet** (:func:`name_notes`) then looks at the notes around each one:

* a chord (the notes of one hand in one column) takes the names that look lightest (:func:`spell_chord`, the points
  of :func:`chord_cost`: signs, crowded seconds, a sostenido with a bemol, the height of the chord), every octave of a
  key with one name: Do Re# with 4 sostenidos is Si# Re#, because two heads one step apart with a sign crowd;
* a single black key never stands at the height of a neighbour that is another key (:func:`apart_heights`): Si La# Si,
  not Si Sib Si;
* a note the user spelled (``Note.spelled``) keeps its name; the other notes of its chord name around it.

``check_rules`` proves on all 15 armaduras and 12 keys that the single-note rules give one name, never a double sign,
a becuadro only on a note of the armadura and a black key with the nearer sign. The reader of PDF sheets of
implementation 07 named its notes by the same rules (the research's ``spell_note``, ``open_chords``,
``apart_heights``); the reader of implementation 08 (``aitu_backend.ocr``) writes the printed names instead.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Callable, Iterable
from functools import lru_cache

from aitu_backend.sheet.sheet.pitch import STEPS

__all__ = [
    "C_MAJOR_BLACK",
    "POINTS",
    "SIGNS",
    "STEP_PC",
    "WHITE",
    "black_without_signature",
    "check_rules",
    "chord_cost",
    "chord_look",
    "key_alter",
    "name_notes",
    "sharp_columns",
    "sign",
    "sign_distance",
    "signs_of",
    "spell",
    "spell_chord",
    "spell_pc",
]

SHARP_ORDER = "FCGDAEB"  # Fa Do Sol Re La Mi Si
FLAT_ORDER = "BEADGCF"  # Si Mi La Re Sol Do Fa
STEP_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
WHITE = {pc: step for step, pc in STEP_PC.items()}
TIE_KEY = 8  # the black key between Sol and La: Sol# and Lab rank the same
SHARP_THIRDS = {4, 11}  # Mi, Si: a chord like Mi Sol# Si
FLAT_THIRDS = {5, 0}  # Fa, Do: a chord like Fa Lab Do


def key_alter(key: int, step: str) -> int:
    """The alteration the armadura ``key`` (fifths: sostenidos > 0, bemoles < 0) gives to a step."""
    if key > 0:
        return int(step in SHARP_ORDER[:key])
    if key < 0:
        return -int(step in FLAT_ORDER[:-key])
    return 0


def sign_distance(step: str, alter: int, key: int) -> int:
    """How far a sostenido or a bemol stands from the armadura (the user, 2026-11-09): a sostenido counts its place in
    the order of sostenidos (Fa Do Sol Re La Mi Si) after the sostenidos of the armadura, a bemol its place in the
    order of bemoles (Si Mi La Re Sol Do Fa) after its bemoles; the other family counts from the start. With 4 bemoles
    Solb is 1 (the next bemol) and Fa# is 1; with 3 bemoles Solb is 2 and Fa# 1; with 1 bemol Reb is 3 and Do# 2. 0 or
    less: in the armadura."""
    if alter > 0:
        return SHARP_ORDER.index(step) + 1 - max(key, 0)
    return FLAT_ORDER.index(step) + 1 - max(-key, 0)


def black_without_signature(pc: int, *, sharp: bool = False) -> tuple[str, int]:
    """(step, alter) of a black key with no armadura (Do mayor, La menor; the user, 2026-11-04): the sostenido name
    ranked in the order of sostenidos, the bemol name in the order of bemoles, the higher rank wins: Do# (2nd) over
    Reb (4th), Mib (2nd) over Re# (4th), Fa# (1st) over Solb (5th), Sib (1st) over La# (5th). Sol# and Lab are both
    3rd: a tie, which is Lab unless ``sharp`` (:func:`sharp_columns`)."""
    up, down = WHITE[pc - 1], WHITE[(pc + 1) % 12]
    ranks = SHARP_ORDER.index(up), FLAT_ORDER.index(down)
    return (up, 1) if ranks[0] < ranks[1] or (ranks[0] == ranks[1] and sharp) else (down, -1)


#: Do mayor, black keys: pitch class -> (step, alter) (rule 7, Lab for the tie)
C_MAJOR_BLACK = {pc: black_without_signature(pc) for pc in (1, 3, 6, 8, 10)}


def _diatonic(key: int) -> dict[int, tuple[str, int]]:
    out = {}
    for step in STEPS:
        alter = key_alter(key, step)
        out[(STEP_PC[step] + alter) % 12] = (step, alter)
    return out


_DIATONIC = {k: _diatonic(k) for k in range(-7, 8)}


def spell_pc(pc: int, key: int, *, sharp: bool = False) -> tuple[str, int]:
    """(step, alter) of a pitch class in an armadura, by rules 1 to 7. ``sharp``: rule 7 writes Sol# for the tie."""
    if pc in _DIATONIC[key]:
        return _DIATONIC[key][pc]  # rule 4
    if pc in WHITE:
        return (
            WHITE[pc],
            0,
        )  # rule 5: a white key is natural (its natural name is in the armadura: a becuadro)
    if key == 0:
        return black_without_signature(pc, sharp=sharp)  # rule 7
    up, down = (WHITE[pc - 1], 1), (WHITE[(pc + 1) % 12], -1)
    return min(
        (up, down), key=lambda n: (sign_distance(*n, key), n[1] != (1 if key > 0 else -1))
    )  # rule 6


def spell(midi: int, key: int, *, sharp: bool = False) -> tuple[str, int, int]:
    """(step, alter, octave) of a key (MIDI) in an armadura: the name of a single note (rules 1 to 7)."""
    step, alter = spell_pc(midi % 12, key, sharp=sharp)
    return step, alter, (midi - STEP_PC[step] - alter) // 12 - 1


#: The printed sign of each alteration (``sign``): sostenido, bemol, becuadro, doble sostenido, doble bemol.
SIGNS = {1: "#", -1: "b", 0: "n", 2: "##", -2: "bb"}


def sign(step: str, alter: int, key: int) -> str | None:
    """The sign printed before a note (rule 1: every time): ``"#"``, ``"b"``, ``"n"`` (becuadro), ``"##"`` (doble
    sostenido), ``"bb"`` (doble bemol; the names of a printed sheet, implementation 08, Phase 2) or ``None``."""
    if alter == key_alter(key, step):
        return None
    return SIGNS.get(alter, "?")


def signs_of(pcs: list[int], key: int) -> int:
    """How many signs the notes of these pitch classes print in an armadura."""
    return sum(sign(*spell_pc(pc, key), key) is not None for pc in pcs)


# ------------------------------------------------------------------ the columns of Sol# (rule 7)


def sharp_columns(notes: Iterable[tuple[int, int]], key_of: Callable[[int], int]) -> set[int]:
    """The columns where the tie of rule 7 is Sol#; ``notes`` = (column, midi), both hands.

    The user's rules for that key with no armadura (2026-11-04): a chord like Fa Lab Do is a Lab; a chord like Mi
    Sol# Si is a Sol#, unless a bemol came before, because any bemol before means bemoles; nothing clear is a Lab. A
    chord is every note of the column, in both hands; "like" means a note a third away: Mi or Si for Sol#, Fa or Do for
    Lab. A chord with both, such as Sol Si Fa, is not clear."""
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
        flat_before = (
            flat_before
            or (tie and column not in out)
            or any(spell(60 + pc, key)[1] < 0 for pc in pcs if pc != TIE_KEY or key != 0)
        )
    return out


# ------------------------------------------------------------------ chords (the user, 2026-11-09)

RARE = {("C", -1), ("F", -1), ("E", 1), ("B", 1)}  # Dob, Fab, Mi#, Si#

#: The points of :func:`chord_cost`, in twentieths of a point so that they stay whole numbers.
POINTS = {
    "one_line": 120,
    "loud_seconds": 60,
    "naturals": 20,
    "sharp_and_flat": 120,
    "three_kinds": 60,
    "flats_by_naturals": 30,
    "height": 20,
}

Name = tuple[str, int, int]


def _names_of(pc: int) -> list[tuple[str, int]]:
    """Every name of a key with at most one alteration: Si and Dob, Sib and La#, Re alone."""
    return [
        (step, alter)
        for step in "CDEFGAB"
        for alter in (-1, 0, 1)
        if (STEP_PC[step] + alter) % 12 == pc
    ]


def _named(midi: int, step: str, alter: int) -> Name:
    return step, alter, (midi - STEP_PC[step] - alter) // 12 - 1


def chord_look(names: list[Name], key: int) -> dict[str, int]:
    """What the pianist sees of a spelling of a chord, without the names: the signs printed, the crowded places and the
    height. Two spellings with one look draw the same picture with the heads one line apart."""
    printed = [(s, a) for s, a, _ in names if a != key_alter(key, s)]
    kinds = {a for _, a in printed}
    alters = {a for _, a, _ in names if a}
    places = [o * 7 + "CDEFGAB".index(s) for s, _, o in names]
    loud = [a != key_alter(key, s) for s, a, _ in names]
    look = {
        "one_line": 0,
        "loud_seconds": 0,
        "naturals": sum(a == 0 for _, a in printed),
        "sharps_flats": sum(a != 0 for _, a in printed),
        "sharp_and_flat": int(1 in kinds and -1 in kinds),
        "three_kinds": int(1 in alters and -1 in alters and 0 in kinds),
        "flats_by_naturals": sum(a < 0 for _, a in printed) * (key > 0 and 0 in kinds),
        "height": max(places) - min(places),
    }
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            gap = abs(places[i] - places[j])
            look["one_line"] += gap == 0
            look["loud_seconds"] += gap == 1 and (loud[i] or loud[j])
    return look


def chord_cost(names: list[Name], key: int, today: list[Name] | None = None) -> tuple:
    """How heavy a spelling of a chord looks to the pianist, in points; the lightest wins (the user's choices of
    2026-11-09 in the research's gallery "Cómo nombrar un acorde": 31 chords of 2 to 4 notes and 6 chords of real
    passages, every choice reproduced). In points:

    * a becuadro 1; a sostenido or a bemol 1, and 0.2 more for each place it stands away from the armadura
      (:func:`sign_distance`); a white key written with a sign (Dob, Fab, Mi#, Si#) 1.5 more, once for all its octaves;
    * a second 3 when one of its notes prints a sign; 0 when both take their sign from the armadura;
    * two notes on one line or space 6;
    * a printed sostenido with a printed bemol 6;
    * a sostenido, a bemol and a becuadro in one chord 3, the armadura's alterations included;
    * each printed bemol beside a becuadro in a key of sostenidos 1.5;
    * the height of the chord, 1 per line or space from the lowest note to the highest.

    A tie keeps the family of the armadura, then the names of single notes (``today``), then the nearer signs.
    """
    look = chord_look(names, key)
    rank = sum(
        4 * (SHARP_ORDER if a > 0 else FLAT_ORDER).index(s)
        for s, a, _ in names
        if a and a != key_alter(key, s)
    )
    points = sum(POINTS.get(k, 0) * v for k, v in look.items()) + 20 * look["sharps_flats"] + rank
    off = sum(
        1 for s, a, _ in names if a and a != key_alter(key, s) and key and (a > 0) != (key > 0)
    )
    renamed = sum(n != t for n, t in zip(names, today)) if today else 0
    return points, off, renamed, rank


def spell_chord(
    midis: list[int],
    key: int,
    today: list[Name] | None = None,
    fixed: dict[int, tuple[str, int]] | None = None,
) -> list[Name]:
    """The names of a chord (MIDI keys of one hand in one column) by :func:`chord_cost`, every octave of a key with one
    name, so a chord never has a Do and a Si# of one key. ``today``: the names of single notes (:func:`spell`).
    ``fixed``: pitch class -> (step, alter) that the chord must keep (a note the user spelled).

    A chord leaves the names of single notes only to look lighter (the user, 2026-11-09: "in the case of chords we will
    always prioritize the rendering"). Among the spellings with the lightest look, ``today`` stays when it is one of
    them, and otherwise the signs nearest the armadura win (:func:`sign_distance`)."""
    return list(
        _spell_chord(
            tuple(midis),
            key,
            tuple(today) if today else None,
            tuple(sorted(fixed.items())) if fixed else (),
        )
    )


@lru_cache(maxsize=8192)
def _spell_chord(
    midis: tuple[int, ...],
    key: int,
    today: tuple[Name, ...] | None,
    fixed: tuple[tuple[int, tuple[str, int]], ...],
) -> tuple[Name, ...]:
    pinned = dict(fixed)
    pcs = sorted({m % 12 for m in midis})
    today_list = list(today) if today else None
    choices = [[pinned[pc]] if pc in pinned else _names_of(pc) for pc in pcs]

    def spellings():
        for choice in itertools.product(*choices):
            by_pc = dict(zip(pcs, choice))
            yield [_named(m, *by_pc[m % 12]) for m in midis]

    best: list[Name] | None = None
    best_cost = None
    for names in spellings():
        cost = chord_cost(names, key, today_list)
        if best is None or cost < best_cost:
            best, best_cost = names, cost
    if not best:
        return ()
    look = chord_look(best, key)
    if today_list and chord_look(today_list, key) == look:
        return tuple(today_list)
    same = (
        []
    )  # the spellings that draw the same picture as the lightest one: the nearest signs name it
    for names in spellings():
        if chord_look(names, key) == look:
            printed = [(s, a) for s, a, _ in names if a and a != key_alter(key, s)]
            same.append(
                (
                    sum(sign_distance(s, a, key) for s, a in printed),
                    chord_cost(names, key, today_list)[1:],
                    names,
                )
            )
    return tuple(min(same)[2])


# ------------------------------------------------------------------ the whole sheet


def _other_black_name(n) -> Name | None:
    """The other name of a black key: La# for Sib, Sib for La#. None for a white key."""
    pc = n.midi % 12
    if pc in WHITE:
        return None
    step, alter = (WHITE[pc - 1], 1) if n.alter < 0 else (WHITE[(pc + 1) % 12], -1)
    return _named(n.midi, step, alter)


def apart_heights(notes: list, key_of: Callable[[int], int]) -> None:
    """A single note does not stand at the height of a neighbour that is another key (the user, 2026-11-09).

    In Si Sib Si the heads stand at one height and only a small sign tells them apart, so the eye reads one repeated
    note. The black key takes its other name, Si La# Si, even when it costs a sostenido against an armadura of bemoles.
    Only a black key the user did not spell changes, and only when it is the one note of its hand in its column (a
    grace note too); the neighbours are the columns just before and after in that hand, chords included. The other
    name must not meet another key at its height within two columns either side. When both names meet one and there
    is no armadura, the sostenido name is written (Mi Re# Re, Do Do# Re); with an armadura the name stays.
    """
    columns: dict[int, dict[tuple[int, bool], list]] = defaultdict(lambda: defaultdict(list))
    for n in notes:
        if not n.covered and not n.stem2:
            columns[n.staff][(n.frame, not n.grace)].append(
                n
            )  # a grace note comes before the note of its column
    for by_col in columns.values():
        cols = [by_col[c] for c in sorted(by_col)]
        for i, col in enumerate(cols):
            if len(col) != 1 or col[0].spelled or (other := _other_black_name(col[0])) is None:
                continue
            n = col[0]

            def clash(name: Name, reach: int, n=n, i: int = i) -> bool:
                return any(
                    (m.step, m.octave) == (name[0], name[2]) and m.midi != n.midi
                    for j in range(i - reach, i + reach + 1)
                    if j != i and 0 <= j < len(cols)
                    for m in cols[j]
                )

            if not clash((n.step, n.alter, n.octave), 1):
                continue
            if not clash(other, 2) or (key_of(n.frame) == 0 and other[1] > 0):
                n.step, n.alter, n.octave = other


def name_notes(notes: list, key_of: Callable[[int], int]) -> None:
    """Every note of a frames sheet that the user did not spell named by the rules of the module, in place: the single
    names (with the columns of Sol#), then the chords, then the heights of single black keys. ``key_of``: the armadura
    in force at a column (``frames.key_at``). Notes without a column are left as they are. A second stem
    (``Note.stem2``) is not a head: it takes the name of its head."""
    stems = [n for n in notes if n.frame is not None and n.stem2]
    placed = [n for n in notes if n.frame is not None and not n.stem2]
    sharps = sharp_columns(((n.frame, n.midi) for n in placed if not n.covered), key_of)
    for n in placed:
        if not n.spelled:
            n.step, n.alter, n.octave = spell(n.midi, key_of(n.frame), sharp=n.frame in sharps)
    chords: dict[tuple, list] = defaultdict(list)
    for n in placed:
        chords[(n.staff, n.frame, bool(n.grace))].append(n)
    for (_, frame, _), chord in chords.items():
        free = [n for n in chord if not n.spelled]
        if not free or len({n.midi for n in chord}) < 2:
            continue
        key = key_of(frame)
        fixed = {n.midi % 12: (n.step, n.alter) for n in chord if n.spelled}
        today = [(n.step, n.alter, n.octave) for n in chord]
        for n, name in zip(chord, spell_chord([n.midi for n in chord], key, today, fixed)):
            if not n.spelled:
                n.step, n.alter, n.octave = name
    apart_heights(placed, key_of)
    heads = {(n.staff, n.frame, n.midi): n for n in placed}
    for n in stems:
        head = heads.get((n.staff, n.frame, n.midi))
        if head is not None:
            n.step, n.alter, n.octave = head.step, head.alter, head.octave


def check_rules() -> list[str]:
    """Problems of the single-note rules over every armadura and key (empty: one name each, the same sound, no double
    sign, a becuadro only on a note of the armadura, a white key natural or in the armadura, a black key outside the
    armadura with the nearer sign)."""
    problems = []
    for key in range(-7, 8):
        for pc in range(12):
            step, alter = spell_pc(pc, key)
            if (STEP_PC[step] + alter) % 12 != pc:
                problems.append(f"key {key} pc {pc}: {step}{alter} is another key")
            if abs(alter) > 1:
                problems.append(f"key {key} pc {pc}: double sign")
            s = sign(step, alter, key)
            if s == "n" and key_alter(key, step) == 0:
                problems.append(f"key {key} pc {pc}: becuadro on a note outside the armadura")
            if pc in WHITE and alter != 0 and s is not None:
                problems.append(f"key {key} pc {pc}: a white key printed as {step}{alter:+d}")
            if pc not in WHITE and s is not None and key:
                other = (WHITE[pc - 1], 1) if alter < 0 else (WHITE[(pc + 1) % 12], -1)
                mine, theirs = sign_distance(step, alter, key), sign_distance(*other, key)
                if mine > theirs or (mine == theirs and alter != (1 if key > 0 else -1)):
                    problems.append(f"key {key} pc {pc}: {step}{alter:+d} is not the nearer sign")
    return problems
