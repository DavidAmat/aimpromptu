"""The frames engine, review 3 of the OCR dataset (implementation 08, Phase 3, group ``r3-alineacion``).

The user: notes close but not aligned keep the print's small offset; notes aligned in the print stay aligned, with a
shorter stem.

1. Two voices of a column whose stems face each other's heads (an octave down around a note up) stand a little
   apart (``CROSS_SHIFT`` of a head, the stem-up voice on the right); heads side by side when the stem-down voice is
   all above the stem-up voice; a second between the voices keeps the whole head.
2. A voice under a note of a grupo with its stem on the same side keeps the column's x and gets a short stem, when
   their heads are far enough apart; closer, it stands half a head aside as before.
3. A sheet that is not printed keeps the old shifts.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave import layout
from aitu_backend.sheet.sheet import f1

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"
AUDIO = "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\n"


def first_column(t: str):
    lay = engine.plan(f1.read(t), engine.Options(width=80.0))
    engine.draw(lay)
    return lay.columns[0]


def up_down(col, staff: int = 1):
    cs = [c for c in col.chords if c.staff == staff]
    return next(c for c in cs if c.stem > 0), next(c for c in cs if c.stem < 0)


def test_an_octave_down_around_a_note_up_stands_a_little_apart():
    col = first_column(PRINTED + "f0       R: C4,C5:4 dn G4:2 up\n")
    up, dn = up_down(col)
    assert dn.shift == 0
    assert up.shift == pytest.approx(engine.CROSS_SHIFT * dn.head_w)


def test_a_chord_up_around_a_note_down_stands_a_little_right_of_it():
    col = first_column(PRINTED + "f0       R: D4:4 dn A3,B3,B4:2 up\n")
    up, dn = up_down(col)
    assert dn.shift == 0
    assert up.shift == pytest.approx(engine.CROSS_SHIFT * dn.head_w)


def test_a_note_up_under_a_note_down_stands_beside_it():
    t = PRINTED + "f0       R: D5:8. b1 dn B4:4 up\nf9       R: C5:16 b1 dn\n"
    up, dn = up_down(first_column(t))
    assert dn.shift == 0
    assert up.shift == pytest.approx(dn.head_w)


def test_a_second_between_the_voices_keeps_a_whole_head():
    up, dn = up_down(first_column(PRINTED + "f0       R: D6:2 up C6:4. dn\n"))
    assert up.shift == 0
    assert dn.shift == pytest.approx(up.head_w)


def test_a_voice_far_under_a_grupo_note_keeps_its_x_with_a_short_stem():
    t = PRINTED + "f0       L: F3:8 b1 up A2:2 up\nf6       L: C4:8 b1 up\n"
    col = first_column(t)
    blanca = next(c for c in col.chords if c.staff == 2 and c.figure == 2)
    corchea = next(c for c in col.chords if c.staff == 2 and c.figure == 8)
    assert blanca.shift == 0 and corchea.shift == 0
    f3 = layout.y_of(corchea.heads[0].pos)
    assert blanca.stem_stop == pytest.approx(f3 + engine.SHORT_STEM_CLEAR)
    assert blanca.stem_end == pytest.approx(blanca.stem_stop)  # the drawn stem ends below the F3 head
    assert blanca.stem_end > f3 + 0.5


def test_a_voice_close_under_a_grupo_note_stands_half_a_head_aside():
    t = PRINTED + "f0       R: G4:16 b2=0/2 dn B4:2. dn\nf3       R: F4:16 b2=2/0 dn\n"
    col = first_column(t)
    blanca = next(c for c in col.chords if c.figure == 2)
    assert blanca.shift == pytest.approx(-engine.HANG_SHIFT * layout.HEAD_W)
    assert blanca.stem_stop is None


def test_an_audio_sheet_keeps_the_old_shift():
    cs = [c for c in first_column(AUDIO + "f0       R: C4,C5:4 G4:2\n").chords if c.staff == 1]
    assert len(cs) == 2
    octave = next(c for c in cs if len(c.heads) == 2)
    note = next(c for c in cs if len(c.heads) == 1)
    assert octave.shift == 0 and note.shift == pytest.approx(octave.head_w)
    assert all(c.stem_stop is None for c in cs)
