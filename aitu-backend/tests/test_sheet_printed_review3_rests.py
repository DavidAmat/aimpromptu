"""The frames engine, review 3 of the OCR dataset (implementation 08, Phase 3, group ``r3-silencios``).

The user: "en nuestra notación el espacio en blanco significa no tocar nada, que equivale a los silencios". The
silencios are not drawn; a column of silencios of a printed sheet (``Sheet.rests``: a point of time with no head)
leaves the blank space of a note of its length.

1. Silencios between two columns widen their gap by their room (the room to them, then a rest's room each).
2. Silencios after a bar line stand after it: the bar line keeps near the column before.
3. Silencios before the first column widen the lead; after the last column, the end of the line.
4. A sheet that is not printed ignores them.
"""

from __future__ import annotations

import pytest

from aitu_backend.sheet.engrave import frames as engine
from aitu_backend.sheet.engrave.spacing import load
from aitu_backend.sheet.sheet import f1

PRINTED = "F1 frames frameMs=40 quarterMs=500 printed=1\nkey=0 clefs: R=treble L=bass\n"
AUDIO = "F1 frames frameMs=40 quarterMs=500\nkey=0 clefs: R=treble L=bass\n"


def layout(text: str, rests=(), bars=()):
    sheet = f1.read(text)
    sheet.rests = list(rests)
    sheet.bar_lines = list(bars)
    lay = engine.plan(sheet, engine.Options(width=10_000.0, frame_numbers=False))
    engine.draw(lay)
    return lay


def gap_room(quarters: float) -> float:
    return engine._gap(load(), quarters, engine.Options().silence)


# a corchea in each hand, then a fusa at 15/8 negras (Beethoven, review 3: three silencios between them)
TWO = PRINTED + "f0       R: C4:8 L: C3:8\nf23      R: D4:32 L: D3:32\n"
RESTS = [(6, 250.0), (13, 250.0), (19, 187.5)]


def test_silencios_between_two_columns_leave_their_room():
    plain, rested = layout(TWO), layout(TWO, RESTS)
    gap = rested.columns[1].x - rested.columns[0].x
    pts = [0, 6, 13, 19, 23]  # frames of 40 ms: the corcheas, the three silencios, the fusas
    q = [(b - a) * 40 / 500 for a, b in zip(pts, pts[1:])]
    want = gap_room(q[0]) + load().rest * sum(gap_room(x) for x in q[1:])
    assert gap > plain.columns[1].x - plain.columns[0].x + 5.0
    assert gap == pytest.approx(want, abs=0.3)


def test_the_room_grows_with_the_length_of_the_silencio():
    # a silencio de corchea, then one of blanca, after the corcheas (the next column comes when it ends)
    short = layout(PRINTED + "f0       R: C4:8 L: C3:8\nf13      R: D4:32 L: D3:32\n", [(6, 250.0)])
    long = layout(PRINTED + "f0       R: C4:8 L: C3:8\nf31      R: D4:32 L: D3:32\n", [(6, 1000.0)])
    assert long.columns[1].x - long.columns[0].x > short.columns[1].x - short.columns[0].x + 1.0


def test_silencios_after_a_bar_line_stand_after_it():
    text = PRINTED + "f0       R: C5:4 L: C3:4\nf38      R: E5:4 L: E3:4\n"
    bars = [(13, "normal")]
    plain = layout(text, bars=bars)
    rested = layout(text, [(13, 1000.0)], bars)
    (_, x_plain), = [s for s in engine._bar_spots(plain, 0, 0.0, 100.0) if s[0] == "normal"]
    (_, x_rest), = [s for s in engine._bar_spots(rested, 0, 0.0, 100.0) if s[0] == "normal"]
    # the bar line keeps its distance from the column before; the blank is between it and the next column
    assert x_rest - rested.columns[0].x == pytest.approx(x_plain - plain.columns[0].x, abs=0.3)
    assert rested.columns[1].x - x_rest > plain.columns[1].x - x_plain + 2.0


def test_silencios_before_the_first_column_widen_the_lead():
    text = PRINTED + "f13      R: E5:4 L: E3:4\nf25      R: F5:4 L: F3:4\n"
    plain, rested = layout(text), layout(text, [(0, 500.0)])
    assert rested.rest_lead == pytest.approx(load().rest * gap_room(13 * 40 / 500))  # to the first column
    assert rested.columns[0].x == pytest.approx(plain.columns[0].x + rested.rest_lead)


def test_silencios_after_the_last_column_widen_the_end():
    text = PRINTED + "f0       R: C5:4 L: C3:4\n"
    plain, rested = layout(text), layout(text, [(13, 1000.0)])
    assert rested.ends[-1][0] > plain.ends[-1][0] + 3.0


def test_a_sheet_that_is_not_printed_ignores_them():
    text = AUDIO + "f0       R: C4:8 L: C3:8\nf23      R: D4:32 L: D3:32\n"
    plain, rested = layout(text), layout(text, RESTS)
    assert [c.x for c in rested.columns] == [c.x for c in plain.columns]
    assert rested.rest_lead == 0.0 and not rested.bar_shift
