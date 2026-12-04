"""The frames engine, review 2 of the OCR dataset (implementation 08, Phase 3, group ``render-colisiones``).

1. Every sign printed before a head (``Note.sign_printed``, F1 ``C4!``) is drawn on a printed sheet, a courtesy sign
   too; the rules of the printed sheet only add signs. Other sheets do not read the mark.
2. Signs that collide: the signs of a grupo with a chord whose signs stack (two columns), and of a chord with three
   signs or more, are small (an octave's signs keep their size); the signs of a note stay clear of the note before it in its staff, also across a column of the other hand
   and past a ledger line.
3. The upper head of a segunda stands right of the lower one, also on a redonda (no stem).
4. A second stem and new heads of one unit (``=D4,E4:8 up``) are one stem; two voices with their stems on one side
   each have a stem.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.engrave.glyphs import box
from aitu_backend.sheet.sheet import f1
from aitu_backend.sheet.sheet import frames as frames_mod

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey={key} clefs: R=treble L=bass\n"


def drawing(t: str, width: float = 80.0):
    lay = engine.plan(f1.read(t), engine.Options(width=width))
    return lay, engine.draw(lay).systems[0]


def glyphs(sysm, staff: int, prefix: str) -> list:
    return sorted(
        (p for p in sysm.prims if p.kind == "g" and p.staff == staff and p.data[0].startswith(prefix)),
        key=lambda p: p.data[1],
    )


def scale(p) -> float:
    return p.data[3] if len(p.data) > 3 and p.data[3] is not None else 1.0


# ------------------------------------------------------------------ 1. printed signs


COURTESY = PRINTED.format(key="3b") + "f0       R: G4!:4 up\nf12      R: G4:4 up\n"


def test_a_printed_courtesy_sign_is_drawn():
    sheet = f1.read(COURTESY)
    first, second = sorted(sheet.notes, key=lambda n: n.frame)
    assert first.sign_printed and not second.sign_printed
    signs = frames_mod.printed_signs(sheet)
    assert signs.get(id(first)) == "n" and id(second) not in signs
    _, sysm = drawing(COURTESY)
    heads = glyphs(sysm, 1, "notehead")
    drawn = [p.data[0] for p in glyphs(sysm, 1, "accidental") if p.data[1] > heads[0].data[1] - 2.0]
    assert drawn == ["accidentalNatural"]


def test_the_printed_sign_goes_through_f1():
    sheet = f1.read(COURTESY)
    text = f1.write(sheet, mode="frames")
    assert "G4!" in text and text.count("!") == 1
    again = f1.read(text)
    assert [n.sign_printed for n in sorted(again.notes, key=lambda n: n.frame)] == [True, False]


def test_the_rules_still_add_signs_to_the_printed_ones():
    # a Fa# outside the armadura: its sign every time, printed or not
    t = PRINTED.format(key="0") + "f0       R: F#4!:4 up\nf12      R: F#4:4 up\n"
    sheet = f1.read(t)
    assert sorted(frames_mod.printed_signs(sheet).values()) == ["#", "#"]


def test_a_sheet_not_printed_does_not_read_the_mark():
    sheet = f1.read(COURTESY.replace(" printed=1", "").replace("!", ""))
    for n in sheet.notes:
        n.sign_printed = True
    assert frames_mod.printed_signs(sheet) == {}


# ------------------------------------------------------------------ 2. signs that collide


def test_the_signs_of_a_grupo_with_chords_are_small():
    t = PRINTED.format(key="0") + (
        "f0       R: C5,E5:16 b1=0/2 dn\nf6       R: Cb5,Ebb5:16 b1=2/2 dn\n"
        "f12      R: C5,E5:16 b1=2/2 dn\nf18      R: Bb4,D5:16 b1=2/0 dn\n"
    )
    _, sysm = drawing(t)
    signs = glyphs(sysm, 1, "accidental")
    assert signs and all(scale(p) == pytest.approx(engine.SIGN_SMALL) for p in signs)
    heads = glyphs(sysm, 1, "notehead")
    # no sign reaches the heads of the column before it
    for p in signs:
        before = [h for h in heads if h.data[1] < p.data[1]]
        if before:
            assert p.data[1] >= max(h.data[1] for h in before) + layout.HEAD_W


def test_the_signs_of_an_octave_keep_their_size():
    t = PRINTED.format(key="0") + "f0       R: C#4,C#5:8 b1=0/1 up\nf6       R: D4,D5:8 b1=1/0 up\n"
    _, sysm = drawing(t)
    signs = glyphs(sysm, 1, "accidental")
    assert len(signs) == 2 and all(scale(p) == 1.0 for p in signs)


def test_a_lone_sign_keeps_its_size():
    t = PRINTED.format(key="0") + "f0       R: C5:8 b1=0/1 up\nf6       R: C#5:8 b1=1/0 up\n"
    _, sysm = drawing(t)
    (sign,) = glyphs(sysm, 1, "accidental")
    assert scale(sign) == 1.0


def test_signs_stay_clear_of_the_note_before_over_a_column_of_the_other_hand():
    # the left hand's column stands between the two chords of the right hand: the signs of the second chord must not
    # reach the first chord's heads
    t = PRINTED.format(key="0") + (
        "f0       R: C6,E6:16 b1=0/2 dn\nf3       L: D2:8 dn\n"
        "f6       R: Cb6,Ebb6:16 b1=2/0 dn\n"
    )
    _, sysm = drawing(t)
    heads = glyphs(sysm, 1, "notehead")
    first = min(h.data[1] for h in heads)
    left = min(p.data[1] for p in glyphs(sysm, 1, "accidental"))
    assert left >= first + layout.HEAD_W + 0.2


def test_a_sign_stands_clear_of_the_ledger_line_before_it():
    t = PRINTED.format(key="0") + "f0       R: A5:32 b1=0/3 up\nf3       R: Bb5:32 b1=3/0 up\n"
    _, sysm = drawing(t)
    (a, _) = glyphs(sysm, 1, "notehead")
    (sign,) = glyphs(sysm, 1, "accidental")
    assert sign.data[1] - (a.data[1] + layout.HEAD_W) >= engine.SIGN_WHITE + engine.LEDGER_ROOM - 0.05


# ------------------------------------------------------------------ 3. segundas


@pytest.mark.parametrize("figure", ["1", "2"])
def test_the_upper_head_of_a_segunda_is_on_the_right(figure):
    t = PRINTED.format(key="0") + f"f0       R: C4,D4,G4:{figure}\n"
    _, sysm = drawing(t)
    heads = {round(-p.data[2] * 2): p.data[1] for p in glyphs(sysm, 1, "notehead")}
    c4, d4 = heads[min(heads)], heads[min(heads) + 1]  # C4 is the lowest (largest y, smallest key)
    assert d4 > c4


# ------------------------------------------------------------------ 4. stems


def test_a_second_stem_and_its_new_head_share_one_stem():
    t = PRINTED.format(key="0") + (
        "f0       R: C5:8 b2=0/1 up\n"
        "f6       R: B3,D4:16 b3=0/2 dn E4:8 b2=1/0 up D4:8 b2=1/0 up stem2\n"
        "f9       R: G3:16 b3=2/0 dn\n"
    )
    lay, sysm = drawing(t)
    assert len(glyphs(sysm, 1, "notehead")) == 5  # C5, B3, D4 (once), E4, G3
    col = next(c for c in lay.columns if c.frame == 6)
    up = [c for c in col.chords if c.stem > 0]
    assert len(up) == 1 and sorted(n.step for n in up[0].notes) == ["D", "E"]
    assert next(h for h in up[0].heads if h.note.step == "E").side == 1  # right of the stem, above the shared D4
    down = [c for c in col.chords if c.stem < 0]
    assert down and all(c.shift == 0 for c in down + up)


def test_two_voices_with_stems_down_have_two_stems():
    t = PRINTED.format(key="0") + (
        "f0       R: G4:16 b2=0/2 dn B4:2. dn\nf3       R: F4:16 b2=2/0 dn\n"
    )
    lay, _ = drawing(t)
    col = lay.columns[0]
    blanca = next(c for c in col.chords if c.figure == 2)
    corchea = next(c for c in col.chords if c.figure == 16)
    assert blanca.shift == pytest.approx(-engine.HANG_SHIFT * layout.HEAD_W)
    assert corchea.shift == 0


def test_an_audio_sheet_draws_no_small_sign():
    t = "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\nf0       R: C#5,E#5,G#5:4\n"
    _, sysm = drawing(t)
    assert all(scale(p) == 1.0 for p in glyphs(sysm, 1, "accidental"))
    assert box("accidentalSharp").width > 0
