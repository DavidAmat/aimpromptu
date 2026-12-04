"""The frames engine, step E4 (implementation 08, Phase 2): three faults found by comparing drawings with the print.

1. In a printed sheet, notes of one hand and column with no beam group are voices apart when their stem side or their
   puntillos differ (``frames.voices_of(printed=True)``): each keeps its own stem and dots. Other sheets as before.
2. Small notes played in time (``Note.print_small``): a chord of small notes only has a thinner, shorter stem and a
   smaller flag; a beam group of small notes only has thinner and closer beam lines (the grace notes' proportions).
3. The octava of a column of one staff is that of its lowest note, and every head of the column (and the grace notes
   drawn with its chord) stands where that octava puts it: a line, or none, and every head reads right. The bars
   engine is not changed.
"""

from __future__ import annotations

import hashlib

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout, vrv
from aitu_backend.sheet.engrave.cursor import render_song
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as rules

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\n"
PLAIN = "F1 frames frameMs=40 quarterMs=500\n"


def drawing(t: str, width: float = 60.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def stems(sysm, staff: int) -> list:
    """The stems of a staff, left to right: vertical lines with no class (no stem marks in these texts)."""
    out = [
        p
        for p in sysm.prims
        if p.staff == staff and p.kind == "l" and p.cls == "" and p.data[0] == p.data[2]
    ]
    return sorted(out, key=lambda p: p.data[0])


def beams(sysm, staff: int = 1) -> list:
    return [p for p in sysm.prims if p.staff == staff and p.kind == "p" and p.cls == "beam"]


def thickness(poly) -> float:
    return abs(poly.data[3][1] - poly.data[0][1])


def head_y(sysm, ref: str) -> float:
    return next(p.data[2] for p in sysm.prims if p.kind == "g" and p.ref == ref)


def chords_at(lay, frame: int, staff: int) -> list:
    col = next(c for c in lay.columns if c.frame == frame)
    return [c for c in col.chords if c.staff == staff]


# ------------------------------------------------------------------ 1. two voices by stem side and puntillo

VOICES = (
    "key=1# clefs: R=treble L=bass\n"
    + "f0       R: G4,E5:4 dn  L: B3:4. dn G4:4 up\n"
    + "f18      R: D5:4  L: D3:4\n"
)


def test_printed_voices_by_stem_side_and_dots():
    lay, sysm = drawing(PRINTED + VOICES)
    cs = chords_at(lay, 0, 2)
    assert len(cs) == 2  # the Si and the Sol: two voices
    by_name = {c.notes[0].step: c for c in cs}
    assert by_name["G"].stem == 1 and by_name["B"].stem == -1
    assert by_name["B"].dots == 1 and by_name["G"].dots == 0
    # two stems at the column (and one at f18), one dot only, beside the dotted head
    assert len(stems(sysm, 2)) == 3
    dots = [p for p in sysm.prims if p.staff == 2 and p.kind == "e"]
    assert len(dots) == 1
    assert abs(dots[0].data[1] - head_y(sysm, "0:59")) <= 0.5
    assert rules.check(f1.read(PRINTED + VOICES)) == []


def test_voices_of_splits_only_a_printed_sheet():
    s = f1.read(PRINTED + VOICES)
    col = [n for n in s.notes if n.frame == 0 and n.staff == 2]
    assert len(rules.voices_of(col)) == 1  # as before
    assert [[n.step for n in v] for v in rules.voices_of(col, printed=True)] == [["G"], ["B"]]
    # one stem side and one dot count: one chord, as before
    same = f1.read(PRINTED + "key=0 clefs: R=treble L=bass\nf0       L: B3,G4:4. dn\n")
    assert len(rules.voices_of(same.notes, printed=True)) == 1


def test_the_same_text_without_printed_draws_as_before():
    lay, sysm = drawing(PLAIN + VOICES)
    assert len(chords_at(lay, 0, 2)) == 1  # one chord, one stem, a dot on each head (the rule of today)
    assert len(stems(sysm, 2)) == 2
    assert len([p for p in sysm.prims if p.staff == 2 and p.kind == "e"]) == 2


# ------------------------------------------------------------------ 2. small notes: stems, flags, beam lines


def test_small_chord_has_a_thinner_shorter_stem_and_a_smaller_flag():
    t = PLAIN + "key=0 clefs: R=treble L=bass\nf0       R: C5:8 small\nf12      R: C5:8\n"
    lay, sysm = drawing(t)
    assert [c.small for col in lay.columns for c in col.chords] == [True, False]
    small, normal = stems(sysm, 1)
    assert small.data[4] == layout.STEM_W * layout.GRACE_SCALE and normal.data[4] == layout.STEM_W
    length = lambda p: abs(p.data[3] - p.data[1])  # noqa: E731
    assert 0.6 * length(normal) < length(small) < 0.85 * length(normal)
    flags = sorted((p for p in sysm.prims if p.kind == "g" and p.data[0].startswith("flag")), key=lambda p: p.data[1])
    assert [p.data[3] for p in flags] == [layout.GRACE_SCALE, 1.0]


GROUPS = (
    "key=0 clefs: R=treble L=bass\n"
    + "f0       R: C5:16 b1 small\nf6       R: D5:16 b1 small\nf12      R: E5:16 b1 small\n"
    + "f24      R: C5:16 b2\nf30      R: D5:16 b2\nf36      R: E5:16 b2\n"
    + "f48      R: C5:16 b3 small\nf54      R: D5:16 b3\nf60      R: E5:16 b3 small\n"
)


def test_small_beam_group_has_thinner_closer_lines_and_shorter_stems():
    _, sysm = drawing(PLAIN + GROUPS, width=80)
    polys = sorted(beams(sysm), key=lambda p: p.data[0][0])
    # each group: the first line, then the second in two pieces (one per pair of notes)
    small, normal, mixed = polys[0:3], polys[3:6], polys[6:9]
    k = vrv.VU
    assert all(abs(thickness(p) - int(90 * vrv.CUE) / k) < 1e-9 for p in small)
    assert all(abs(thickness(p) - 90 / k) < 1e-9 for p in normal + mixed)  # a mixed group keeps normal lines
    gap = lambda ps: abs(ps[1].data[0][1] - ps[0].data[0][1])  # noqa: E731
    assert abs(gap(small) - (int(90 * vrv.CUE) + int(45 * vrv.CUE)) / k) < 1e-9
    assert abs(gap(normal) - 135 / k) < 1e-9
    st = stems(sysm, 1)
    widths = [p.data[4] for p in st]
    thin, full = layout.STEM_W * layout.GRACE_SCALE, layout.STEM_W
    assert widths == [thin] * 3 + [full] * 3 + [thin, full, thin]  # each chord of a mixed group keeps its own look
    length = lambda p: abs(p.data[3] - p.data[1])  # noqa: E731
    assert sum(map(length, st[0:3])) < 0.9 * sum(map(length, st[3:6]))


def test_small_printed_group_with_beam_counts():
    t = (
        PRINTED
        + "key=0 clefs: R=treble L=bass\n"
        + "f0       R: C5:16 b1=0/2 up small\nf6       R: D5:16 b1=2/0 up small\n"
        + "f12      R: C5:16 b2=0/2 up\nf18      R: D5:16 b2=2/0 up\n"
    )
    _, sysm = drawing(t)
    polys = sorted(beams(sysm), key=lambda p: p.data[0][0])
    assert len(polys) == 4
    assert all(abs(thickness(p) - int(90 * engine.PRINT_CUE) / vrv.VU) < 1e-9 for p in polys[:2])
    assert all(abs(thickness(p) - 90 / vrv.VU) < 1e-9 for p in polys[2:])


def test_a_sheet_without_small_notes_keeps_its_stems():
    _, sysm = drawing(PLAIN + "key=0 clefs: R=treble L=bass\nf0       R: C5:8\nf12      R: C5:16 b1\nf18      R: D5:16 b1\n")
    assert {p.data[4] for p in stems(sysm, 1)} == {layout.STEM_W}
    assert all(abs(thickness(p) - 0.5) < 1e-9 for p in beams(sysm))


# ------------------------------------------------------------------ 3. the octava of a column and the place of a head

CLEFS = "key=0 clefs: R=treble L=bass\n"
# the treble staff (y down, 0 = the top line): G5 at -0.5, B5 at -1.5, C5 at 1.5, A4 at 2.5, B4 at 2.0


def test_two_voices_of_different_octavas_get_no_line_and_read_right():
    t = PLAIN + CLEFS + "f0       R: D5:8 b1 B5:4 8va  L: C3:4\nf6       R: E5:8 b1\nf24      R: C5:4  L: C3:4\n"
    lay, sysm = drawing(t)
    assert {c.ottava for c in chords_at(lay, 0, 1)} == {0}  # the lowest note (D5) has none
    assert not [p for p in sysm.prims if p.cls == "ottava"]
    assert head_y(sysm, "0:83") == -1.5  # B5 with 8va, in a column with no line: at its sounding place


def test_a_head_without_octava_under_a_line_stands_an_octave_lower():
    t = PLAIN + CLEFS + "f0       R: C5:4  L: C3:4\nf10      R: A5:8 grace/\nf12      R: C6:4 8va G6:4  L: G2:4\nf24      R: C5:4  L: C3:4\n"
    lay, sysm = drawing(t)
    assert [c.ottava for c in chords_at(lay, 12, 1)] == [1]
    assert [p for p in sysm.prims if p.cls == "ottava"]  # the column has its line
    assert head_y(sysm, "12:84") == 1.5  # C6 8va: written C5
    assert head_y(sysm, "12:91") == -0.5  # G6, no 8va of its own: under the line, written G5
    assert head_y(sysm, "10:81") == 2.5  # the grace note A5 follows its chord's column: written A4
    # the line starts left of the grace note
    line = min(p.data[0] for p in sysm.prims if p.cls == "ottava" and p.kind == "l")
    grace_x = next(p.data[1] for p in sysm.prims if p.kind == "g" and p.ref == "10:81")
    assert line < grace_x


def test_a_grace_note_with_octava_before_a_chord_without_one():
    t = PLAIN + CLEFS + "f0       R: C5:4\nf10      R: B5:8 grace/ 8va\nf12      R: C5:4\n"
    _, sysm = drawing(t)
    assert not [p for p in sysm.prims if p.cls == "ottava"]
    assert head_y(sysm, "10:83") == -1.5  # at its sounding place, as its chord's column has no line


BARS = """F1 bars
clefs: R=treble L=bass
bar 0 meter=4/4 key=0 len=1
1 f0         L: C3:4  R: D5:8 b1 B5:4 8va
1+1/2 f6     R: E5:8 b1
2 f12        L: G2:4  R: C6:4 8va G6:4
3 f24        L: C3:4  R: C5:8 b2 small
3+1/2 f30    R: D5:8 b2 small
4 f36        L: C3:4  R: C5:4 small E5:4
"""


def test_the_bars_engine_is_not_changed():
    # the hash of this drawing made with the code before step E4
    svg = render_song(BARS).svg
    assert hashlib.sha256(svg.encode()).hexdigest() == (
        "5d156118d51ae107ebfe3942676c6ce8a38b71d75bc2f18681a70b8643a8fd20"
    )
