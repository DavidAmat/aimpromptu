"""The frames engine, review 3 of the OCR dataset (implementation 08, Phase 3, group ``r3-adorno-dibujo``).

The user: a grupo of small notes takes the width it has in the print (about half of a normal grupo's); its signs
are small; the ledger lines of a small head are short, in proportion to it; a low grace note with a flag has a stem
long enough to pass its ledger lines and end in its flag; each grupo of notas de adorno keeps its own beam, and a
lone grace note with a flag keeps its flag.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as sheet_frames

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"


def drawing(t: str, width: float = 80.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def glyphs(sysm, staff: int, prefix: str) -> list:
    return sorted(
        (p for p in sysm.prims if p.kind == "g" and p.staff == staff and p.data[0].startswith(prefix)),
        key=lambda p: p.data[1],
    )


STEP = {8: 6, 16: 3, 32: 2}  # frames of 40 ms between the notes of a grupo, by figure


def run(figure: int, small: bool, n: int = 4, pitch: str = "C5") -> str:
    tag = " small" if small else ""
    lines = []
    for i in range(n):
        counts = "0/1" if i == 0 else "1/0" if i == n - 1 else "1/1"
        lines.append(f"f{STEP[figure] * i:<8d}R: {pitch}:{figure} b1={counts} dn{tag}")
    return PRINTED + "\n".join(lines) + f"\nf{STEP[figure] * n:<8d}R: C5:4 up\n"


def steps(lay) -> list[float]:
    xs = [col.x for col in lay.columns]
    return [b - a for a, b in zip(xs, xs[1:])]


# ------------------------------------------------------------------ 1. the width of a grupo of small notes


def test_a_grupo_of_small_corcheas_takes_about_half_the_width():
    normal = steps(drawing(run(8, False))[0])[:3]
    small = steps(drawing(run(8, True))[0])[:3]
    assert normal == pytest.approx([engine.BEAMED_ROOM[8]] * 3, abs=0.01)
    assert small == pytest.approx([engine.BEAMED_ROOM[8] * engine.SMALL_ROOM] * 3, abs=0.01)


def test_small_fusas_keep_the_least_step_of_the_prints():
    small = steps(drawing(run(32, True))[0])[:3]
    assert small == pytest.approx([engine.SMALL_MIN] * 3, abs=0.01)


def test_the_signs_of_small_notes_are_small_and_close_to_their_head():
    t = PRINTED + (
        "f0       R: C5:8 b1=0/1 dn small\nf3       R: D#5:8 b1=1/1 dn small\nf6       R: E5:8 b1=1/0 dn small\n"
        "f9       R: C5:4 up\n"
    )
    lay, sysm = drawing(t)
    (sharp,) = glyphs(sysm, 1, "accidental")
    assert sharp.data[3] == pytest.approx(engine.PRINT_CUE)
    assert steps(lay)[1] < engine.BEAMED_ROOM[8]  # the small sign fits in the small step


# ------------------------------------------------------------------ 2. ledger lines


def ledgers(sysm, staff: int = 1) -> list[float]:
    return [
        abs(p.data[2] - p.data[0])
        for p in sysm.prims
        if p.kind == "l" and p.staff == staff and abs(p.data[1] - p.data[3]) < 1e-6 and abs(p.data[2] - p.data[0]) < 3
    ]


def test_the_ledger_lines_of_a_small_head_are_short():
    normal = ledgers(drawing(run(8, False, pitch="D6"))[1])
    small = ledgers(drawing(run(8, True, pitch="D6"))[1])
    assert normal and small
    assert max(small) < min(normal) - 0.3
    assert max(small) <= layout.HEAD_W * engine.PRINT_CUE + 2 * layout.LEDGER_EXT + 0.01


# ------------------------------------------------------------------ 3. a low grace note with a flag


def test_a_low_grace_note_has_its_stem_past_its_ledger_lines():
    _, sysm = drawing(PRINTED + "f0       L: G1:8 grace up\nf2       L: G2:2 up\n")
    (head,) = [g for g in glyphs(sysm, 2, "notehead") if g.cls.split()[:1] == ["grace"]]
    stems = [p for p in sysm.prims if p.kind == "l" and p.staff == 2 and abs(p.data[0] - p.data[2]) < 1e-6]
    stem = min(stems, key=lambda p: abs(p.data[0] - head.data[1]))
    top = min(stem.data[1], stem.data[3])
    assert top <= layout.y_of(layout.LEDGER_STEM_REACH) + 1e-6  # into the staff, not under it
    assert glyphs(sysm, 2, "flag")


# ------------------------------------------------------------------ 4. grupos of notas de adorno


def beams(sysm, staff: int = 1) -> list[tuple[float, float]]:
    """The x extent of every beam line of a staff, as (left, right)."""
    out = []
    for p in sysm.prims:
        if p.kind == "p" and p.staff == staff:
            xs = [x for x, _ in p.data]
            out.append((round(min(xs), 2), round(max(xs), 2)))
    return out


def test_each_grupo_of_notas_de_adorno_keeps_its_own_beam():
    one = PRINTED + (
        "f0       R: E5:16 grace b1\nf1       R: F5:16 grace b1\nf2       R: G5:16 grace b1\n"
        "f3       R: A5:16 grace b1\nf5       R: G5:4 up\n"
    )
    two = one.replace("f2       R: G5:16 grace b1\nf3       R: A5:16 grace b1", "f2       R: G5:16 grace b2\nf3       R: A5:16 grace b2")
    a, b = beams(drawing(one)[1]), beams(drawing(two)[1])
    left, right = min(x for x, _ in a), max(x for _, x in a)
    assert (left, right) in a  # one grupo: a beam line over all four stems
    assert (left, right) not in b
    first = [x for x in b if x[1] < (left + right) / 2]
    second = [x for x in b if x[0] > (left + right) / 2]
    assert first and second and len(first) + len(second) == len(b)  # two grupos: each its own lines, apart


def test_a_lone_grace_note_before_a_grupo_keeps_its_flag():
    _, sysm = drawing(PRINTED + (
        "f0       R: D5:8 grace\nf1       R: D5:16 grace b1\nf2       R: G5:16 grace b1\nf4       R: G5:4 up\n"
    ))
    flag = glyphs(sysm, 1, "flag8th")
    assert len(flag) == 1
    assert beams(sysm) and all(left > flag[0].data[1] for left, _ in beams(sysm))  # the beam only after it


def test_two_voices_of_grace_notes_have_a_beam_each():
    _, sysm = drawing(PRINTED + (
        "f0       L: E3:16 grace up b1 E2:16 grace dn b2\nf1       L: F3:16 grace up b1 F2:16 grace dn b2\n"
        "f3       L: F2,F3:1\n"
    ))
    lines = beams(sysm, 2)
    assert len(lines) >= 4  # a beam (two lines) per voice
    tops = sorted({min(y for _, y in p.data) for p in sysm.prims if p.kind == "p" and p.staff == 2})
    assert tops[-1] - tops[0] > 3  # one above the heads, one below


def test_a_grupo_of_grace_notes_is_no_problem_of_a_printed_sheet():
    sheet = f1.read(PRINTED + "f0       R: E5:16 grace b1\nf1       R: F5:16 grace b1\nf3       R: G5:4 up\n")
    assert not [p for p in sheet_frames.check(sheet) if "beam" in p]
