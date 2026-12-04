"""Columns of silencios (`rest <figure>`, review 3 of the dataset, group r3-silencios): the format, the metrics, their
times in the second pass and their blank space in the drawing. One negra is 500 ms.

The user: "en nuestra notación el espacio en blanco significa no tocar nada, que equivale a los silencios": a
vertical line of the print with silencios and no head is a line `rest <figure>` (its shortest silencio); it is never
drawn, and the drawing leaves the blank space a note of that length takes.
"""

from __future__ import annotations

from textwrap import dedent

import pytest

from aitu_ocr.annotation import AnnError, parse, validate, write
from aitu_ocr.drawing import draw
from aitu_ocr.metrics import compare
from aitu_ocr.second_pass import second_pass


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def column_ms(r) -> list[float]:
    out: dict[int, float] = {}
    for k, n in r.note_of.items():
        out.setdefault(k[1], n.on_ms)
    return [round(out[i], 3) for i in sorted(out)]


BEETHOVEN = ann(
    """
    U: C4:8 up L: C3:8 up
    rest 8
    rest 8
    rest 16.
    U: D4:32 up L: D3:32 up
    bar
    """,
    "U=treble L=bass key=4b",
)
CHOPIN = ann(
    """
    L: bA1:4. up
    rest 8
    U: E4:8 up L: G1:8 up
    bar
    """
)
RACHMANINOFF = ann(
    """
    U: #F3,A3:8 dn L: #F2,#C3:8 up
    rest 8
    rest 8
    rest 4
    rest 4
    L: #C4:8 dn b1 t3=3
    L: #B3:8 dn b1 t3=3
    L: C4:8 dn b1 t3=3
    clef U treble
    bar
    """,
    "U=bass L=bass key=0",
)


# ---------------------------------------------------------------- the format


def test_a_rest_line_reads_and_writes_back():
    a = parse(BEETHOVEN)
    assert [x.value for x in a.lines if getattr(x, "kind", None) == "rest"] == ["8", "8", "16."]
    assert write(a) == BEETHOVEN
    assert validate(a) == []


@pytest.mark.parametrize("line", ["rest", "rest 3", "rest U 8", "rest 8 up"])
def test_a_wrong_rest_line_says_the_form(line):
    with pytest.raises(AnnError) as e:
        parse(ann(f"U: C4:4\n{line}"))
    assert "`rest 8`" in str(e.value)


def test_a_rest_inside_a_grupo_is_a_warning():
    a = parse(ann("U: C5:8 up b1\nrest 8\nU: D5:8 up b1\nbar"))
    assert [(p.level, p.code) for p in validate(a)] == [("warning", "rest-in-grupo")]


def test_old_annotations_have_no_rest_and_stay_valid():
    a = parse(ann("U: C5:4 L: C3:4\nbar"))
    assert validate(a) == []


def test_a_missing_rest_line_is_a_missing_item(monkeypatch):
    import sys

    # the package exports the function compare, which hides the module of the same name
    monkeypatch.setattr(sys.modules["aitu_ocr.metrics.compare"], "SCORE_RESTS", True)
    items = [(i.kind, i.state) for i in compare(BEETHOVEN, BEETHOVEN.replace("rest 16.\n", "")).items]
    assert ("rest", "missing") in items
    wrong = [i for i in compare(CHOPIN, CHOPIN.replace("rest 8", "rest 4")).items if i.state != "right"]
    assert [(i.kind, i.state) for i in wrong] == [("rest", "wrong")]


def test_rest_lines_are_not_scored_while_score_rests_is_off():
    assert all(i.kind != "rest" for i in compare(BEETHOVEN, BEETHOVEN.replace("rest 16.\n", "")).items)


# ---------------------------------------------------------------- the times


def test_silencios_in_both_hands_push_the_next_column():
    r = second_pass([BEETHOVEN])
    assert column_ms(r) == [0, 937.5]  # 2/4: corchea, two silencios de corchea, one de semicorchea con puntillo
    assert [(f, ln) for f, ln in r.sheet.rests] == [(6, 250.0), (13, 250.0), (19, 187.5)]
    assert r.sheet.bar_lines[-1][0] == 25  # the compás ends at 2 negras
    assert not r.errors


def test_a_silencio_beside_a_held_note_ends_where_the_note_ends():
    # the negra rest of U at 0 stands with the bA1 (not written); the corchea rest at 1 negra ends at 1.5 negras,
    # when the bA1 ends: the run is placed back from the next column (Chopin rondó, review 3)
    r = second_pass([CHOPIN])
    assert column_ms(r) == [0, 750]
    assert r.sheet.rests == [(13, 250.0)]


def test_silencios_at_the_start_and_at_the_end_of_a_compas():
    r = second_pass([ann("rest 4\nU: C5:4 L: C3:4\nrest 4\nbar\nU: D5:4 L: D3:4\nbar")])
    assert column_ms(r) == [500, 1500]
    assert [f for f, _ in r.sheet.rests] == [0, 25]
    assert [f for f, _ in r.sheet.bar_lines] == [38, 50]


def test_a_crop_with_no_rest_keeps_its_times():
    plain = ann("U: C4:8 up L: C3:8 up\nU: D4:32 up L: D3:32 up\nbar")
    r = second_pass([plain])
    assert column_ms(r) == [0, 250] and r.sheet.rests == []


# ---------------------------------------------------------------- the drawing


@pytest.mark.parametrize("text", [BEETHOVEN, CHOPIN, RACHMANINOFF])
def test_the_blank_space_of_the_silencios_widens_the_drawing(text):
    plain = "\n".join(line for line in text.splitlines() if not line.startswith("rest")) + "\n"
    assert draw([text]).width > draw([plain]).width + 1.5
