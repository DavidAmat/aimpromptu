"""The drawing fixes of implementation 07, Phase 5: what the research on printed sheets found that the drawing of every
piece must do (``07-plan.md`` section 4.3). The sheets are made-up music. The research tested the same rules as patches
of its copy of the engine (``test_omr_note_sides.py``, ``test_omr_figura_research.py``, ``test_omr_fig5_research.py``,
``test_omr_reading_research.py``, ``test_omr_trills_research.py``, the spelling tests of ``test_omr_reading.py``); the
cases and the expected drawing are theirs.

1. the order of the symbols beside a note (a grace note left of the signs of its note); 2. a beam clears a clef change
inside its group; 3. the spelling; 4. the reminder becuadro; 5. two voices in one hand; 6. a hollow head in a chord or
on a beam; 9. trills (the short trill, the accidental above the sign, the wavy line); 10. small print played in time.
Fixes 7 and 8 (the times of grace notes and tuplets of a printed sheet) belong to the reader of PDF sheets.
"""

from __future__ import annotations

from aitu_backend.sheet.engrave import layout as L
from aitu_backend.sheet.engrave.frames import Options, draw, plan
from aitu_backend.sheet.engrave.glyphs import box
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as rules
from aitu_backend.sheet.sheet.data import Note, Sheet

# ------------------------------------------------------------------ helpers


def n(staff: int, frame: int, step: str, alter: int, octave: int, figure: int = 4, **kw) -> Note:
    return Note(
        time=None,
        staff=staff,
        step=step,
        alter=alter,
        octave=octave,
        figure=figure,
        frame=frame,
        **kw,
    )


def sheet(notes: list[Note], key: int = 0, clef_changes=()) -> Sheet:
    return Sheet(
        notes=notes,
        clefs={1: "G2", 2: "F4"},
        clef_changes=list(clef_changes),
        key=key,
        quarter_ms=500.0,
    ).sort()


def engraving(s: Sheet, width: float = 60.0):
    return draw(plan(s, Options(width=width, frame_numbers=False)))


def glyphs(e, start: str) -> list:
    return [p for s in e.systems for p in s.prims if p.kind == "g" and p.data[0].startswith(start)]


def x_range(p) -> tuple[float, float]:
    name, x, _, scale, _ = p.data
    return x + box(name).left * scale, x + box(name).right * scale


def heads_by_ref(s: Sheet, width: float = 60.0) -> dict[str, tuple]:
    """Note ref -> the data of its head glyph (name, x, y, scale, rotation)."""
    e = engraving(s, width)
    return {p.ref: p.data for st in e.systems for p in st.prims if p.kind == "g" and p.ref}


def ref(note: Note) -> str:
    return f"{note.frame}:{note.midi}"


# ------------------------------------------------------------------ fix 1: the order beside a note


def grace_case() -> Sheet:
    return sheet(
        [
            n(1, 8, "D", 0, 5, 8, grace="acc"),
            n(1, 12, "F", 1, 5),
            n(2, 12, "C", 0, 3),
            n(1, 20, "C", 1, 5, 16, grace="unacc"),
            n(1, 21, "E", -1, 5, 16, grace="unacc"),
            n(1, 25, "B", 0, 4),
            n(1, 30, "G", 0, 5, 8, grace="acc"),
            n(1, 31, "A", 0, 5, 8, grace="acc"),
            n(1, 33, "B", -1, 5, ornaments=("arpeggio",)),
            n(1, 33, "D", 0, 6, ornaments=("arpeggio",)),
            n(2, 33, "G", 0, 2),
        ]
    )


def test_a_grace_note_stands_left_of_the_sign_of_its_note() -> None:
    """The flag of a grace note ran into the sign of its note (the user, 2026-11-04, from a printed Chopin passage)."""
    e = engraving(grace_case())
    flag = next(p for p in glyphs(e, "flag") if p.data[3] < 1)  # the only grace note with a flag
    sharp = next(p for p in glyphs(e, "accidentalSharp") if p.data[3] == 1)  # F#5, a sign of a note
    assert x_range(flag)[1] < x_range(sharp)[0]


def test_every_grace_note_ends_before_the_ink_of_its_note() -> None:
    """Each grace note takes all its ink: its head and flag stand left of the signs, the arpeggio and the head of its
    note (the engines placed a grace note by its head only)."""
    e = engraving(grace_case())
    prims = [p for st in e.systems for p in st.prims if p.staff == 1 and p.kind == "g"]
    graces = [p for p in prims if p.data[3] < 1 and p.data[0].startswith(("notehead", "flag"))]
    mains = [p for p in prims if p.data[3] == 1 and p.data[0].startswith("notehead")]
    ink = [
        p
        for p in prims
        if p.data[3] == 1 and p.data[0].startswith(("accidental", "notehead", "wiggleArpeggiato"))
    ]
    assert len([g for g in graces if g.data[0].startswith("notehead")]) == 5
    for g in graces:
        right = L._prim_xrange(g)[1]
        head = min(
            L._prim_xrange(p)[0] for p in mains if p.data[1] > g.data[1]
        )  # the head of its note
        near = [
            L._prim_xrange(p)[0]
            for p in ink
            if L._prim_xrange(p)[1] > g.data[1] and L._prim_xrange(p)[0] <= head
        ]
        assert right < min(near), (g.ref or g.data[0], right, min(near))


# ------------------------------------------------------------------ fix 2: a beam over a clef


def test_a_beam_passes_over_a_clef_change_inside_its_group() -> None:
    """A clef change inside a beam group is one more box the beam must clear (the user, 2026-11-04): the beam moves
    away from the notes until it passes the clef. Before the fix this beam crossed the clef by 2.3 staff spaces.
    """
    s = sheet(
        [
            n(2, 0, "C", 0, 4, 8, beam=1),
            n(2, 6, "D", 0, 4, 8, beam=1),
            n(2, 12, "C", 0, 5, 8, beam=1),
            n(2, 18, "A", 0, 4, 8, beam=1),
            n(1, 0, "G", 0, 5),
            n(1, 12, "E", 0, 5),
        ],
        clef_changes=[(12, 2, "G2")],
    )
    e = engraving(s)
    clef = glyphs(e, "gClefChange")[0]
    left, right = x_range(clef)
    top = clef.data[2] - box("gClefChange").top
    bottom = clef.data[2] - box("gClefChange").bottom
    beams = [
        p
        for st in e.systems
        for p in st.prims
        if p.kind == "p" and p.staff == clef.staff and p.cls == "beam"
    ]
    crossed = 0
    for b in beams:
        (xa, ya), (xb, yb), (_, yb2), (_, ya2) = b.data[:4]
        lo, hi = max(left, min(xa, xb)), min(right, max(xa, xb))
        if lo >= hi:
            continue
        crossed += 1
        ys = [
            y1 + (y2 - y1) * (x - xa) / (xb - xa)
            for x in (lo, hi)
            for y1, y2 in ((ya, yb), (ya2, yb2))
        ]
        assert max(ys) < top or min(ys) > bottom  # the beam over the clef, at the clef's own width
    assert crossed


# ------------------------------------------------------------------ fix 3: the spelling


def built(key: int, *columns: str) -> Sheet:
    """A sheet named by the rules: each argument is a column, ``"R: C4,E4 L: G2"``, 12 frames apart. The names given
    only choose the keys; the rules name them (:func:`spelling.name_notes`)."""
    from aitu_backend.sheet.sheet.spelling import name_notes

    notes = []
    for k, column in enumerate(columns):
        staff = 1
        for part in column.split():
            if part in ("R:", "L:"):
                staff = 1 if part == "R:" else 2
                continue
            for text in part.split(","):
                alter = {"#": 1, "b": -1}.get(text[1], 0)
                notes.append(n(staff, 12 * k, text[0], alter, int(text.lstrip("ABCDEFG#b"))))
    s = sheet(notes, key)
    name_notes(s.notes, rules.key_at(s))
    return s


SIGN = {1: "#", -1: "b", 0: ""}


def named(key: int, *columns: str) -> list[str]:
    s = built(key, *columns)
    return [
        f"{m.step}{SIGN[m.alter]}{m.octave}"
        for m in sorted(s.notes, key=lambda m: (m.frame, m.staff, m.midi))
    ]


def test_a_chord_takes_the_names_that_look_lightest() -> None:
    """The user's choices of 2026-11-09 (the research's gallery "Cómo nombrar un acorde")."""
    assert named(4, "R: C4,D#4,G#4") == ["B#3", "D#4", "G#4"]  # Do Re# collide, Si# Re# do not
    assert named(4, "R: C4,D#4,G#4,C5") == [
        "B#3",
        "D#4",
        "G#4",
        "B#4",
    ]  # both octaves take the name
    assert named(1, "R: F4,G4,C5") == ["E#4", "G4", "C5"]
    assert named(-2, "R: E4,F4,A4") == ["E4", "F4", "A4"]  # Fab would stand on the line of Fa
    assert named(-2, "R: Db4,E4,A4") == ["C#4", "E4", "A4"]  # a third with Do#, not the rare Fab
    assert named(0, "R: Eb4,F#4,A4") == ["D#4", "F#4", "A4"]  # thirds before the family
    assert named(-2, "R: F#4,G#4") == [
        "Gb4",
        "Ab4",
    ]  # never a printed sostenido with a printed bemol
    assert named(0, "R: C5,C#5") == ["C5", "Db5"]  # a second before two notes on one line
    assert named(-4, "R: Gb4,Gb5") == ["Gb4", "Gb5"]  # an octave keeps the family
    assert named(4, "R: C4,E4,G#4") == ["C4", "E4", "G#4"]  # a third: the becuadro stays


def test_sol_sharp_or_la_flat_with_no_armadura() -> None:
    """The user, 2026-11-04: the chord decides (both hands), then any bemol before; nothing clear is Lab."""
    assert named(0, "R: F4,Ab4,C5") == ["F4", "Ab4", "C5"]
    assert named(0, "R: E4,G#4,B4") == ["E4", "G#4", "B4"]
    assert named(0, "L: E3 R: G#4") == ["G#4", "E3"]  # the two hands are one chord
    assert named(0, "R: Bb4", "R: G#4") == ["Bb4", "Ab4"]  # a bemol came before
    assert named(0, "R: G#4") == ["Ab4"]  # nothing clear


def test_a_single_black_key_leaves_the_height_of_its_neighbour() -> None:
    """The user, 2026-11-09: Si Sib Si reads as one repeated note; Si La# Si shows two heights."""
    assert named(-1, "R: B4", "R: Bb4", "R: B4") == ["B4", "A#4", "B4"]
    assert named(0, "R: F4", "R: F#4", "R: F4") == ["F4", "Gb4", "F4"]
    assert named(2, "R: D5", "R: D#5", "R: D5") == ["D5", "Eb5", "D5"]
    assert named(-1, "R: E4", "R: Eb4", "R: D4") == [
        "E4",
        "Eb4",
        "D4",
    ]  # Re# would stand on the line of Re
    assert named(0, "R: E4", "R: Eb4", "R: D4") == [
        "E4",
        "D#4",
        "D4",
    ]  # both meet one, no armadura: sostenido
    assert named(-1, "R: B4", "L: Bb3") == ["B4", "Bb3"]  # the other hand


def test_a_note_the_user_spelled_keeps_its_name_and_the_check_takes_the_rules() -> None:
    from aitu_backend.sheet.sheet.spelling import name_notes

    s = sheet([n(1, 0, "C", 0, 4), n(1, 0, "D", 1, 4), n(1, 0, "G", 1, 4)], key=4)
    assert [p for p in rules.check(s)] == [
        "f0: C+04 is written B+13 in the armadura 4"
    ]  # Si# Re# Sol#
    name_notes(s.notes, rules.key_at(s))
    assert rules.check(s) == []
    user = sheet([n(1, 0, "C", 0, 4, spelled=True), n(1, 0, "D", 1, 4), n(1, 0, "G", 1, 4)], key=4)
    name_notes(user.notes, rules.key_at(user))
    assert [(m.step, m.alter) for m in user.notes] == [("C", 0), ("D", 1), ("G", 1)]
    assert rules.check(user) == []
    text = f1.write(user, mode="frames")
    assert " sp" in text and rules.check(f1.read(text)) == []


# ------------------------------------------------------------------ fix 4: the reminder becuadro


def signs(key: int, *columns: str) -> list[tuple[str, str | None]]:
    """The names and the signs printed (``frames.printed_signs``), by column and key."""
    s = built(key, *columns)
    printed = rules.printed_signs(s)
    return [
        (f"{m.step}{m.octave}", printed.get(id(m)))
        for m in sorted(s.notes, key=lambda m: (m.frame, m.midi))
    ]


def test_a_reminder_becuadro_after_an_altered_note() -> None:
    """The user, 2026-11-04: Mib then Mi; a single note leaves the height of its neighbour first, so the becuadro is
    left for the notes where the other name is blocked (Re Mib Mi)."""
    assert signs(0, "R: D#5", "R: E5") == [("D5", "#"), ("E5", None)]
    assert signs(-1, "R: D5", "R: D#5", "R: E5") == [("D5", None), ("E5", "b"), ("E5", "n")]
    assert signs(-4, "R: F4", "R: Gb4", "R: G4") == [("F4", None), ("G4", "b"), ("G4", "n")]
    assert signs(0, "R: G4", "R: F#4", "R: F4") == [("G4", None), ("F4", "#"), ("F4", "n")]


def test_a_reminder_becuadro_inside_a_chord() -> None:
    assert signs(0, "R: F#4,A4", "R: C4,F4,A4") == [
        ("F4", "#"),
        ("A4", None),
        ("C4", None),
        ("F4", "n"),
        ("A4", None),
    ]


def test_no_reminder_becuadro_when_the_rule_does_not_apply() -> None:
    assert signs(0, "R: F#4", "R: G4", "R: F4")[2] == ("F4", None)  # not the next column
    assert signs(0, "R: F#4", "R: F5")[1] == ("F5", None)  # another octave
    assert signs(0, "R: F#4", "L: F4")[1] == ("F4", None)  # the other hand
    assert signs(0, "R: F#4", "R: F4", "R: F4")[2] == ("F4", None)  # one reminder only
    assert signs(-1, "R: B4", "R: Bb4", "R: B4") == [
        ("B4", "n"),
        ("A4", "#"),
        ("B4", "n"),
    ]  # another height
    # the first note is in the armadura: nothing to remind; the becuadro comes from the armadura itself
    assert signs(1, "R: G4", "R: F#4", "R: F4") == [("G4", None), ("F4", None), ("F4", "n")]


def test_the_engine_draws_the_reminder_becuadro() -> None:
    s = sheet([n(1, 0, "G", 0, 4), n(1, 12, "F", 1, 4), n(1, 24, "F", 0, 4)])
    acc = [h.acc for col in plan(s).columns for c in col.chords for h in c.heads]
    assert acc == [None, 1, 0]


# ------------------------------------------------------------------ fixes 5 and 6: two voices, hollow heads


def planned(s: Sheet) -> list:
    return [c for col in plan(s, Options(frame_numbers=False)).columns for c in col.chords]


def one(s: Sheet, step: str, octave: int = 5) -> Note:
    return next(m for m in s.notes if m.step == step and m.octave == octave)


def test_notes_on_one_beam_are_one_voice_with_a_hollow_head_among_them() -> None:
    a, b = n(1, 0, "C", 0, 5, 2, beam=1), n(1, 0, "E", 0, 5, 8, beam=1)
    assert len(rules.voices_of([a, b])) == 1
    c, d = n(1, 0, "C", 0, 5, 2), n(1, 0, "E", 0, 5, 4)
    assert rules.voices_of([c, d]) == [[d], [c]]  # by figure, the highest first
    assert len(rules.voices_of([c, n(1, 0, "G", 0, 5, 2)])) == 1


def test_a_hollow_voice_keeps_its_own_figure_and_the_black_voice_its_beam() -> None:
    s = sheet([n(1, 0, "C", 0, 5, 2), n(1, 0, "E", 0, 5, 8, beam=1), n(1, 6, "F", 0, 5, 8, beam=1)])
    c, e = one(s, "C"), one(s, "E")
    hollow = next(x for x in planned(s) if x.notes == [c])
    black = next(x for x in planned(s) if x.notes == [e])
    assert hollow.figure == 2 and hollow.beam is None and hollow.stem == -1
    assert black.figure == 8 and black.beam == e.beam and black.stem == 1
    assert rules.check(s) == []  # two figures in one column: two voices


def test_the_head_on_the_stem_of_a_beam_is_drawn_hollow() -> None:
    s = sheet(
        [
            n(1, 0, "C", 0, 5, 16, beam=1),
            n(1, 3, "D", 0, 5, 2, beam=1),
            n(1, 6, "E", 0, 5, 16, beam=1),
            n(1, 9, "F", 0, 5, 8, beam=1),
        ]
    )
    d = one(s, "D")
    chord = next(c for c in planned(s) if c.notes == [d])
    assert chord.figure == 16 and chord.beam == d.beam
    drawn = heads_by_ref(s)
    assert drawn[ref(d)][0] == "noteheadHalf" and drawn[ref(one(s, "C"))][0] == "noteheadBlack"
    assert rules.check(s) == []  # a blanca in a beam group: a hollow head on the group's stem


def test_a_blanca_and_a_black_head_on_one_stem_of_a_beam_keep_their_heads() -> None:
    s = sheet(
        [
            n(1, 0, "C", 0, 5, 2, beam=1),
            n(1, 0, "E", 0, 5, 8, beam=1),
            n(1, 6, "F", 0, 5, 8, beam=1),
        ]
    )
    c, e = one(s, "C"), one(s, "E")
    assert rules.stem_figures(s.notes) == {(1, 0): 8}
    drawn = heads_by_ref(s)
    assert drawn[ref(c)][0] == "noteheadHalf" and drawn[ref(e)][0] == "noteheadBlack"
    assert rules.check(s) == []


def test_a_voice_with_a_hollow_head_takes_the_figure_of_its_own_black_heads() -> None:
    s = sheet(
        [
            n(1, 0, "C", 0, 5, 2, beam=1),
            n(1, 0, "E", 0, 5, 8, beam=1),
            n(1, 6, "F", 0, 5, 8, beam=1),
            n(1, 0, "G", 0, 4, 16, beam=2),
            n(1, 3, "A", 0, 4, 16, beam=2),
        ]
    )
    c = one(s, "C")
    voice = next(x for x in planned(s) if c in x.notes)
    assert voice.figure == 8 and voice.beam == c.beam
    assert (
        rules.check(s) == []
    )  # the group of 16ths has the other voice's columns between its notes


def test_the_check_still_refuses_what_no_voice_explains() -> None:
    beamed = sheet(
        [
            n(1, 0, "C", 0, 5, 8, beam=1),
            n(1, 0, "E", 0, 5, 16, beam=1),
            n(1, 6, "F", 0, 5, 8, beam=1),
        ]
    )
    assert any("several figures" in p for p in rules.check(beamed))  # two black figures on one beam
    negra = sheet([n(1, 0, "C", 0, 5, 4, beam=1), n(1, 6, "F", 0, 5, 8, beam=1)])
    assert any("a 4 in a beam group" in p for p in rules.check(negra))
    broken = sheet(
        [n(1, 0, "C", 0, 5, 8, beam=1), n(1, 3, "D", 0, 5, 8), n(1, 6, "F", 0, 5, 8, beam=1)]
    )
    assert any("broken by" in p for p in rules.check(broken))


def test_one_voice_draws_as_before() -> None:
    """A column with one figure and one beam group is one chord: nothing of fixes 5 and 6 applies."""
    s = sheet(
        [
            n(1, 0, "C", 0, 5, 8, beam=1),
            n(1, 0, "E", 0, 5, 8, beam=1),
            n(1, 6, "F", 0, 5, 8, beam=1),
        ]
    )
    chords = planned(s)
    assert len(chords) == 2 and all(c.nvoices == 1 and c.figure == 8 for c in chords)


# ------------------------------------------------------------------ fix 9: trills


def trill_case() -> Sheet:
    notes = [
        n(
            1, 0, "C", 0, 5, ornaments=("trill",), trill_end=20.0
        ),  # the wavy line ends between the 2nd and 3rd onset
        n(1, 12, "D", 0, 5),
        n(1, 25, "E", 0, 5, ornaments=("shorttrill",), trill_acc=0),
        n(1, 37, "F", 0, 5),
    ]
    notes += [n(2, f, "C", 0, 3) for f in (0, 12, 25, 37)]
    return sheet(notes)


def test_the_short_trill_the_accidental_above_and_the_wave_to_its_end() -> None:
    e = engraving(trill_case())
    prims = [p for s in e.systems for p in s.prims if p.kind == "g"]
    names = {p.data[0] for p in prims}
    assert {"ornamentTrill", "ornamentShortTrill", "accidentalNatural"} <= names
    natural = next(p for p in prims if p.data[0] == "accidentalNatural")
    short = next(p for p in prims if p.data[0] == "ornamentShortTrill")
    assert (
        natural.data[3] == L.TRILL_ACC_SCALE and natural.data[2] < short.data[2]
    )  # small, above the sign
    wig = [p.data[1] for p in prims if p.data[0] == "wiggleTrill"]
    xs = sorted(
        {round(p.data[1], 2) for p in prims if p.data[0] == "noteheadBlack" and p.staff == 1}
    )
    assert wig and min(wig) > xs[0] and xs[1] < max(wig) + 0.8 < xs[2]


def test_a_wavy_line_goes_on_into_the_next_line() -> None:
    notes = [n(1, 0, "C", 0, 5, 1, ornaments=("trill",), trill_end=330.25)]
    notes += [n(2, f, "C", 0, 3) for f in range(0, 400, 12)] + [n(1, 340, "D", 0, 5)]
    e = engraving(sheet(notes))
    per_line = [
        sum(1 for p in s.prims if p.kind == "g" and p.data[0] == "wiggleTrill") for s in e.systems
    ]
    assert len(per_line) >= 2 and per_line[0] > 0 and per_line[1] > 0 and per_line[-1] == 0


def test_a_trill_with_no_wavy_line_draws_its_letters_only() -> None:
    s = sheet([n(1, 0, "C", 0, 5, ornaments=("trill",)), n(1, 12, "D", 0, 5)])
    e = engraving(s)
    assert glyphs(e, "ornamentTrill") and not glyphs(e, "wiggleTrill")


def test_the_trill_marks_read_from_f1() -> None:
    text = f1.write(trill_case(), mode="frames")
    assert "~>f20" in text and "trsn" in text
    e = engraving(f1.read(text))
    assert glyphs(e, "wiggleTrill") and glyphs(e, "ornamentShortTrill")


# ------------------------------------------------------------------ fix 10: small print in time


def test_a_note_of_small_print_is_drawn_small_and_a_big_one_big() -> None:
    small, big = n(1, 0, "C", 0, 5, print_small=True), n(1, 13, "C", 0, 5)
    drawn = heads_by_ref(sheet([small, big]))
    assert drawn[ref(small)][3] == L.GRACE_SCALE and drawn[ref(big)][3] == 1.0


def stems_of_small(octave: int) -> tuple[tuple, tuple]:
    """The same head big and small, on a stem up (a low note) or on a stem down."""
    out = []
    for small in (False, True):
        note = n(1, 0, "C", 0, octave, print_small=small)
        out.append(heads_by_ref(sheet([note]))[ref(note)])
    return out[0], out[1]


def test_a_small_head_on_a_stem_up_stays_against_its_stem() -> None:
    big, small = stems_of_small(4)
    assert abs(small[1] - big[1] - (1 - L.GRACE_SCALE) * box(big[0]).width) < 1e-9


def test_a_small_head_on_a_stem_down_stays_against_its_stem() -> None:
    big, small = stems_of_small(6)
    assert small[1] == big[1]


# ------------------------------------------------------------------ the toolbox and the printed trills


def test_the_toolbox_takes_a_printed_short_trill_as_a_trill() -> None:
    from aitu_backend.part_sheet import reading

    s = trill_case()
    e = one(s, "E")
    reading.set_ornament(
        s, [ref(e)], "trill"
    )  # pressed on a note with a short trill: the trill goes
    assert e.ornaments == () and e.trill_acc is None
    c = one(s, "C")
    assert reading.unwrap_ornament(s, [ref(c)]) == 1
    assert c.ornaments == () and c.trill_end is None and c.trill_acc is None
