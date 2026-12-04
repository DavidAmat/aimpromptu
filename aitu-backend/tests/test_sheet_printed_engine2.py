"""The frames engine on a sheet read as printed, step E2 (implementation 08, Phase 2, spec section 5, items 5 to 10).

Bar lines (``Sheet.bar_lines``) and their extra space, the space between beam groups and sub-grupos of a printed
sheet, the armadura change of a printed sheet (only the new armadura), the octava line of the frames engine (every
piece), the slash on a group of slashed grace notes and the grace notes after a note (``Note.grace_after``), and the
classes and colours of the diff drawing (``Note.mark``, ``Note.stem_mark``, ``render_frames(colors=...)``).
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"
PLAIN = "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\n"


def drawing(text: str, width: float = 40.0):
    lay = engine.plan(f1.read(text), engine.Options(width=width))
    return lay, engine.draw(lay)


def prims(eng, kind: str | None = None, cls: str | None = None, system: int | None = None) -> list:
    return [
        p
        for si, s in enumerate(eng.systems)
        if system is None or si == system
        for p in s.prims
        if (kind is None or p.kind == kind) and (cls is None or cls in p.cls.split())
    ]


def glyphs(eng, name: str) -> list:
    return [p for p in prims(eng, "g") if p.data[0] == name]


def heads(eng, staff: int = 1) -> list[tuple[float, float]]:
    """(left x, y) of each notehead of a staff, left to right."""
    return sorted(
        (p.data[1], p.data[2])
        for p in prims(eng, "g")
        if p.staff == staff and p.data[0].startswith("notehead") and p.cls.split()[0] == "nh"
    )


# ------------------------------------------------------------------ 5. bar lines


def bars_text(kind: str) -> str:
    return (
        PRINTED
        + "f0       R: C5:4  L: C3:4\nf12      R: E5:4\n"
        + f"f24 bar={kind}\n"
        + "f24      R: D5:4  L: G2:4\nf36      R: F5:4\n"
    )


@pytest.mark.parametrize(
    "kind, thin, thick, dots",
    [
        ("normal", 1, 0, 0),
        ("double", 2, 0, 0),
        ("final", 1, 1, 0),
        ("repeat-start", 1, 1, 4),
        ("repeat-end", 1, 1, 4),
        ("repeat-both", 2, 1, 8),
    ],
)
def test_each_kind_of_bar_line_through_both_staves(kind, thin, thick, dots):
    lay, eng = drawing(bars_text(kind))
    lines = prims(eng, "l", "bar-line")
    widths = sorted(round(p.data[4], 2) for p in lines)
    assert widths.count(round(engine.BAR_THIN, 2)) == thin
    assert widths.count(engine.BAR_THICK) == thick
    assert len(prims(eng, "e", "bar-line")) == dots  # two per staff on each side with dots
    bottom = 4 + eng.systems[0].gap + 4
    assert all(p.staff == 0 and p.data[1] == 0.0 and p.data[3] == bottom for p in lines)
    # between the two columns it separates, clear of both
    xs = [p.data[0] for p in lines]
    col = lay.columns[2]
    assert lay.columns[1].x + layout.HEAD_W < min(xs) and max(xs) < col.x - engine.BAR_PAD + 0.01


def test_a_bar_line_adds_its_space_and_keeps_one_cursor_row_per_column():
    text = bars_text("normal")
    plain = engine.plan(f1.read(text.replace("f24 bar=normal\n", "")), engine.Options(width=40))
    lay = engine.plan(f1.read(text), engine.Options(width=40))
    extra = engine._bar_width("normal") + 2 * engine.BAR_PAD
    assert lay.nat[1] == pytest.approx(plain.nat[1] + extra)
    assert [k for k in range(4) if lay.nat[k] != plain.nat[k]] == [1]
    rendered = engine.render_frames(text, engine.Options(width=40))
    assert [r["frame"] for r in rendered.columns] == [0, 12, 24, 36]
    assert [r["ms"] for r in rendered.columns] == [0.0, 480.0, 960.0, 1440.0]


def test_a_bar_line_after_the_last_column_is_drawn_at_the_end():
    text = PRINTED + "f0       R: C5:4  L: C3:4\nf12      R: E5:4\nf24 bar=final\n"
    lay, eng = drawing(text)
    assert lay.end_bar == "final" and not lay.bar_at
    lines = prims(eng, "l", "bar-line")
    right = max(p.data[0] + p.data[4] / 2 for p in lines)
    assert right == pytest.approx(eng.systems[0].width + layout.BAR_W / 2)
    assert len(lines) == 2


def test_a_bar_line_inside_a_beam_group_leaves_the_group_whole():
    text = (
        PRINTED
        + "f0       R: D5:8 b1\nf6       R: E5:8 b1\nf12 bar\nf12      R: F5:8 b1\nf18      R: G5:8 b1\n"
    )
    lay, eng = drawing(text)
    beam = [p for p in prims(eng, "p", "beam")]
    assert len(beam) == 1
    (bar,) = prims(eng, "l", "bar-line")
    xs = [x for x, _ in beam[0].data]
    assert min(xs) < bar.data[0] < max(xs)
    assert lay.columns[1].x < bar.data[0] < lay.columns[2].x


def test_bar_lines_at_a_line_break():
    """A repetition on both sides at a line break: the line ends with the closing part at its end, the next line
    starts with the repeat-start after its header."""
    frames = [0, 12, 24, 36, 48, 60, 90, 102, 114, 126]
    cols = "".join(f"f{f}       R: C5:4  L: C3:4\n" for f in frames)
    lay, eng = drawing(PRINTED + cols + "f90 bar=repeat-both\n", width=30)
    assert [lay.columns[i].frame for i, _, _ in lay.lines] == [
        0,
        90,
    ]  # the break falls on the bar line
    end = prims(eng, "l", "bar-line", system=0)
    assert sorted(round(p.data[4], 2) for p in end) == [round(engine.BAR_THIN, 2), engine.BAR_THICK]
    assert max(p.data[0] for p in end) < eng.systems[0].width + layout.BAR_W
    assert len(prims(eng, "e", "bar-line", system=0)) == 4  # the closing dots
    start = prims(eng, "e", "bar-line", system=1)
    assert len(start) == 4 and all(p.data[0] < lay.columns[6].x for p in start)
    assert len(prims(eng, "l", "bar-line", system=1)) == 2  # thick and thin


def test_a_repeat_start_at_a_line_start():
    text = PRINTED + "f0 bar=repeat-start\n" + "f0       R: C5:4  L: C3:4\nf12      R: E5:4\n"
    lay, eng = drawing(text)
    dots = prims(eng, "e", "bar-line")
    assert len(dots) == 4
    header = engine._header(lay, 0)
    assert all(header < p.data[0] < lay.columns[0].x for p in dots)
    assert engine._lead(lay, 0) > engine._first_lead(lay.columns[0])


def test_no_bar_lines_no_change():
    text = PRINTED + "f0       R: C5:4  L: C3:4\nf12      R: E5:4\n"
    _, eng = drawing(text)
    assert not prims(eng, cls="bar-line")


# ------------------------------------------------------------------ 6. the space between groups


GROUPS = (
    "".join(f"f{3 * i}       R: {p}:16 b1\n" for i, p in enumerate(["C5", "D5", "E5", "F5"]))
    + "".join(f"f{12 + 3 * i}       R: {p}:16 b2\n" for i, p in enumerate(["G5", "F5", "E5", "D5"]))
    + "".join(
        f"f{24 + 3 * i}       R: {p}:16 b3={c} up\n"
        for i, (p, c) in enumerate(
            zip(["C5", "D5", "E5", "F5", "G5", "A5"], ["0/2", "2/2", "2/1", "1/2", "2/2", "2/0"])
        )
    )
    + "f42      R: B5:4\n"
)


def test_space_before_a_group_and_between_sub_grupos_in_a_printed_sheet():
    printed = engine.plan(f1.read(PRINTED + GROUPS), engine.Options(width=60))
    plain = engine.plan(
        f1.read(
            PLAIN
            + GROUPS.replace(" up", "")
            .replace("=0/2", "")
            .replace("=2/2", "")
            .replace("=2/1", "")
            .replace("=1/2", "")
            .replace("=2/0", "")
        ),
        engine.Options(width=60),
    )
    # the room of a column is by its figure (a compact corchea or semicorchea room), the same all along the run
    base = printed.nat[0]
    assert base == pytest.approx(engine.BEAMED_ROOM[16])
    extra = [round(a - base, 3) for a in printed.nat[:-1]]
    # gap 3: before group 2; gap 7: before group 3; gap 10: the break of group 3 into 3 + 3
    want = [0.0] * len(extra)
    want[3], want[7], want[10] = engine.GROUP_PAD, engine.GROUP_PAD, engine.SUBGROUP_PAD
    assert extra == want
    assert printed.mins[10] - plain.mins[10] == pytest.approx(engine.SUBGROUP_PAD)


def test_the_first_group_of_a_hand_takes_no_space():
    lay = engine.plan(
        f1.read(PRINTED + "f0       L: C3:4\nf12      R: C5:8 b1\nf18      R: D5:8 b1\n")
    )
    assert engine._group_pads(lay.columns, lay.beams) == {}


# ------------------------------------------------------------------ 7. armadura change


KEYS = "f0       R: F#5:4  L: D3:4\nf12      R: A5:4\nf24 key=1b\nf24      R: Bb4:4  L: F3:4\nf36      R: D5:4\n"


def test_a_printed_armadura_change_draws_only_the_new_armadura():
    _, eng = drawing(PRINTED.replace("key=0", "key=3#") + KEYS)
    assert not glyphs(eng, "accidentalNatural")
    assert (
        len(glyphs(eng, "accidentalFlat")) == 2
    )  # one flat on each staff (the Bb4 is in the armadura)


def test_other_sheets_keep_the_cancelling_naturals():
    _, eng = drawing(PLAIN.replace("key=0", "key=3#") + KEYS)
    assert len(glyphs(eng, "accidentalNatural")) == 6


def test_a_printed_change_to_no_signs_keeps_its_naturals():
    _, eng = drawing(
        PRINTED.replace("key=0", "key=3#") + KEYS.replace("key=1b", "key=0").replace("Bb4", "B4")
    )
    assert len(glyphs(eng, "accidentalNatural")) == 6


def test_an_armadura_change_after_a_bar_line_takes_the_bar_lines_room():
    text = PRINTED.replace("key=0", "key=3#") + KEYS.replace(
        "f24 key=1b\n", "f24 key=1b\nf24 bar\n"
    )
    lay, eng = drawing(text)
    col = lay.columns[2]
    assert col.key_pad == 0.0
    (bar,) = prims(eng, "l", "bar-line")
    flat = min(p.data[1] for p in glyphs(eng, "accidentalFlat"))
    assert flat - bar.data[0] == pytest.approx(engine.BAR_PAD + engine.BAR_THIN / 2, abs=0.01)


# ------------------------------------------------------------------ 8. the octava line


def octava(eng, system: int | None = None):
    """(horizontal line, strokes, numbers) of the octava lines."""
    lines = prims(eng, "l", "ottava", system)
    flat = [p for p in lines if p.data[1] == p.data[3]]
    strokes = [p for p in lines if p.data[0] == p.data[2]]
    numbers = [p for p in prims(eng, "g", "ottava", system)]
    return flat, strokes, numbers


EIGHT_VA = (
    PLAIN
    + "f0       R: C5:4  L: C3:4\nf12      R: E6:8 b1 8va\nf18      R: F#6:8 b1 8va\nf24      R: G6:4 8va  L: G2:4\n"
    + "f36      R: A6:4 8va\nf48      R: C6:4  L: C3:4\n"
)


def test_an_8va_line_shows_where_the_run_starts_and_ends():
    lay, eng = drawing(EIGHT_VA)
    (line,), strokes, (number,) = octava(eng)
    assert line.data[5] is not None  # dashed
    x0, y, x1 = line.data[0], line.data[1], line.data[2]
    first, last, after = (
        lay.columns[1].chords[0],
        lay.columns[4].chords[0],
        lay.columns[5].chords[0],
    )
    # a little before the first head, a little after the last one, clear of the notes outside the run
    assert first.x - 0.7 < x0 < first.x - 0.4
    assert last.x + layout.HEAD_W < x1 < after.x
    assert x0 > lay.columns[0].x + layout.HEAD_W
    assert sorted(round(p.data[0], 2) for p in strokes) == [
        round(x0 + engine.OCT_W / 2, 2),
        round(x1 - engine.OCT_W / 2, 2),
    ]
    assert all(p.data[3] > p.data[1] for p in strokes)  # down, towards the notes
    # above the staff and the ink, the number above the line near its start
    assert y <= -engine.OCT_OUT
    lo, hi = layout._prim_yrange(number)
    assert hi < y and x0 < number.data[1] < x0 + 0.5
    assert number.data[0] == "ottava"


def test_an_8va_line_starts_before_the_sign_of_its_first_note():
    _, eng = drawing(
        PLAIN
        + "f0       R: C5:8 b1\nf6       R: D5:8 b1\nf12      R: C#7:4 8va\nf24      R: E5:4\n"
    )
    (line,), strokes, _ = octava(eng)
    (sharp,) = glyphs(eng, "accidentalSharp")
    assert sharp.data[1] - 0.7 < line.data[0] < sharp.data[1] - 0.4
    assert len(strokes) == 2  # a run of one note: both strokes


def test_an_8vb_line_in_the_left_hand_is_under_the_staff():
    text = (
        PLAIN
        + "f0       R: E5:4  L: C3:4\nf12      L: C2:8 b1 8vb\nf18      L: G1:8 b1 8vb\nf24      R: D5:4  L: E1:4 8vb\n"
        + "f36      L: C1:4 8vb\nf48      R: C5:4  L: C3:4\n"
    )
    _, eng = drawing(text)
    (line,), strokes, (number,) = octava(eng)
    assert line.staff == 2 and line.data[1] >= 4 + engine.OCT_OUT
    assert all(p.data[3] < p.data[1] for p in strokes)  # up, towards the notes
    lo, _ = layout._prim_yrange(number)
    assert lo > line.data[1]


def test_a_15ma_line_has_its_number():
    text = (
        PLAIN
        + "f0       R: C5:4\nf12      R: C7:4 15ma\nf24      R: E7:8 b1 15ma\nf30      R: G7:8 b1 15ma\nf36      R: C6:4\n"
    )
    _, eng = drawing(text)
    _, strokes, (number,) = octava(eng)
    assert number.data[0] == "quindicesima" and len(strokes) == 2


def test_an_octava_line_across_a_line_break_has_strokes_only_where_it_starts_and_ends():
    pitches = ["C6", "D6", "E6", "F6", "G6", "A6", "B6", "C7", "D7", "E7"]
    text = (
        PLAIN
        + "".join(f"f{12 * i}       R: {p}:4 8va  L: C3:4\n" for i, p in enumerate(pitches))
        + "f120      R: C5:4  L: C3:4\n"
    )
    lay, eng = drawing(text, width=30)
    assert len(lay.lines) == 2
    (l0,), s0, n0 = octava(eng, 0)
    (l1,), s1, n1 = octava(eng, 1)
    assert len(s0) == 1 and s0[0].data[0] == pytest.approx(
        l0.data[0] + engine.OCT_W / 2
    )  # the start only
    assert l0.data[2] == pytest.approx(eng.systems[0].width)  # on to the end of the line
    assert len(s1) == 1 and s1[0].data[0] == pytest.approx(
        l1.data[2] - engine.OCT_W / 2
    )  # the end only
    assert l1.data[0] < lay.columns[lay.lines[1][0]].x and len(n0) == len(n1) == 1


def test_an_octava_line_starts_before_the_grace_notes_of_its_run():
    text = (
        PLAIN
        + "f0       R: C5:4\nf10      R: Bb6:16 grace/ 8va\nf12      R: C7:4 8va\nf24      R: D7:4 8va\nf36      R: C5:4\n"
    )
    _, eng = drawing(text)
    (line,), _, _ = octava(eng)
    grace = min(p.data[1] for p in prims(eng, "g", "grace"))
    flat = min(p.data[1] for p in glyphs(eng, "accidentalFlat"))
    assert line.data[0] < min(grace, flat) - 0.4


def test_the_bars_engine_keeps_its_octava():
    """``layout._ottavas`` is the bars engine's (its golden files pin it); the frames engine draws its own line."""
    _, eng = drawing(EIGHT_VA)
    assert not [p for p in prims(eng, "l") if p.data[5] == (54 / 180, 54 / 180)]


# ------------------------------------------------------------------ 9. grace notes


SLASHED = "f0       R: C5:4\nf10      R: D5:16 grace/\nf11      R: E5:16 grace/\nf12      R: F5:16 grace/\nf13      R: G5:4\n"


def slashes(eng) -> list:
    return [
        p
        for p in prims(eng, "l")
        if p.data[0] != p.data[2] and p.data[1] != p.data[3] and abs(p.data[4] - 21 / 180) < 1e-9
    ]


def test_a_group_of_slashed_grace_notes_gets_its_slash_on_the_first_stem():
    _, eng = drawing(PRINTED + SLASHED)
    (slash,) = slashes(eng)
    grace_stems = sorted(
        p.data[0]
        for p in prims(eng, "l")
        if p.data[0] == p.data[2] and p.staff == 1 and p.data[4] == layout.STEM_W
    )
    first = grace_stems[1]  # the C5 stem is the first, the grace notes follow
    assert slash.data[0] < first < slash.data[2]
    assert slash.data[1] > slash.data[3]  # up to the right


def test_a_slashed_group_of_another_sheet_draws_as_before():
    _, eng = drawing(PLAIN + SLASHED)
    assert not slashes(eng)


AFTER = (
    PRINTED
    + "f0       R: D5:4 tr  L: G3:4\nf10      R: C5:16 grace after\nf11      R: D5:16 grace after\nf12      R: E5:4  L: C3:4\n"
)


def test_grace_notes_after_a_note_are_drawn_after_it():
    lay, eng = drawing(AFTER)
    assert [c.frame for c in lay.columns] == [0, 12]  # their columns join the chord before them
    d5 = next(c for c in lay.columns[0].chords if c.staff == 1)
    assert [[n.midi for n in slot] for slot in d5.graces_after] == [[72], [74]]
    xs = sorted(p.data[1] for p in prims(eng, "g", "grace"))
    assert len(xs) == 2
    assert d5.x + layout.HEAD_W < xs[0] < xs[1] < lay.columns[1].x - 0.3
    assert len(prims(eng, "p", "beam")) >= 1  # two of them: a beam
    refs = {p.ref for p in prims(eng, "g", "grace")}
    assert refs == {"10:72", "11:74"}


TRILL = (
    PRINTED
    + "f0       R: C#5:2 tr ~>f45.5  L: G2:8\nf6       L: E3,B3,E4:4\nf18      L: E3,B3,E4:8\n"
    + "f24      L: G2:8\nf30      L: E3,B3,E4:4\nf42      L: E3,B3,E4:8\n"
    + "f47      R: B#4:16 grace after\nf48      R: C#5:16 grace after\nf48 bar\n"
)


def test_grace_notes_after_a_trill_stand_at_the_end_of_the_note_and_the_wave_reaches_its_end():
    """The end of a trill (the coordinator's real case, Nocturne Op. 62): the wavy line runs to ``trill_end``; the
    grace notes after the note stand at its end, before the bar line, not beside the head (the left hand's columns
    in between do not stop them)."""
    lay, eng = drawing(TRILL)
    (bar,) = prims(eng, "l", "bar-line")
    graces = sorted(p.data[1] for p in prims(eng, "g", "grace"))
    last_left = max(c.x for col in lay.columns for c in col.chords if c.staff == 2)
    assert last_left < graces[0] < graces[1] < bar.data[0] - engine.BAR_PAD + 0.01
    waves = [p.data[1] for p in prims(eng, "g") if p.data[0] == "wiggleTrill"]
    head = lay.columns[0].chords[0]
    assert len(waves) > 3 and head.x < min(waves)
    assert max(waves) + layout.WIGGLE_STEP < graces[0]


def test_a_grace_note_after_with_no_note_before_it_goes_with_the_next_one():
    lay, _ = drawing(PRINTED + "f0       R: C5:16 grace after\nf2       R: E5:4\n")
    (col,) = lay.columns
    assert col.chords[0].graces and not col.chords[0].graces_after


# ------------------------------------------------------------------ 10. classes and colours of the diff drawing


DIFF = (
    PRINTED
    + "f0       R: C5:8 b1 up\nf6       R: E5:8 b1 up\n"
    + "f12      R: G5:16 b2 dn\nf15      R: F5:16 b2 dn\nf18      R: E5:16 b2 dn\nf21      R: D5:16 b2 dn\n"
    + "f24      R: C5:4\nf36      R: A4:8 up\n"
)
COLORS = {
    "wrong-place": {"fill": "#000", "stroke": "#d00", "stroke-width": 0.16},
    "missing": {"fill": "#d00"},
    "wrong-grupo": {"fill": "#d00"},
}


def marked():
    s = f1.read(DIFF)
    for n in s.notes:
        if n.frame == 6:
            n.mark = "wrong-place"
        if n.frame == 24:
            n.mark = "missing"
        if n.frame in (18, 36):
            n.stem_mark = "wrong-grupo"
    return s


def test_marks_reach_the_svg_as_classes():
    svg = engine.render_frames(marked()).svg
    assert svg.count('class="nh wrong-place"') == 1 and svg.count('class="nh missing"') == 1
    assert (
        svg.count('class="stem wrong-grupo"') == 2
    )  # one stem of the group, the stem of the corchea
    assert svg.count('class="flag wrong-grupo"') == 1
    # one note of the group has the mark: every beam line of the group takes it, none of the other group
    lay = engine.plan(marked())
    eng = engine.draw(lay)
    group = [p for p in prims(eng, "p", "beam")]
    marked_lines = [p for p in group if "wrong-grupo" in p.cls]
    assert len(marked_lines) >= 2 and len(group) - len(marked_lines) == 1


def test_the_three_looks_of_the_diff_drawing():
    svg = engine.render_frames(marked(), colors=COLORS).svg
    # a red outline and a black inside (the stroke width of a glyph is in font units: 0.16 staff spaces = 40)
    assert (
        'class="nh wrong-place" style="fill:#000;stroke:#d00;stroke-width:40;stroke-linejoin:round"'
        in svg
    )
    # a whole red head
    assert 'class="nh missing" fill="#d00"' in svg
    # red stem, flag and beam lines; the heads stay black
    assert 'class="stem wrong-grupo" style="stroke:#d00;stroke-linejoin:round"' in svg
    assert 'class="flag wrong-grupo" fill="#d00"' in svg
    assert 'class="beam wrong-grupo" style="fill:#d00"' in svg


def test_no_marks_and_no_colors_change_nothing():
    plain = engine.render_frames(DIFF).svg
    assert engine.render_frames(f1.read(DIFF), colors=COLORS).svg == plain
    assert 'class="stem' not in plain and 'class="flag' not in plain and "style=" not in plain


def test_a_plain_string_colour_is_a_fill_as_before():
    svg = engine.render_frames(marked(), colors={"missing": "#c00"}).svg
    assert 'class="nh missing" fill="#c00"' in svg
