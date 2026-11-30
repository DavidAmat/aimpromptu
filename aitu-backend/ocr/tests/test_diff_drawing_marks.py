"""The diff drawing (`aitu_ocr.diff_drawing`): which parts are red, on mutations of the metrics tests.

Counted in the SVG text: heads with a red outline (`nh wrong-place`), heads drawn from the truth (`nh missing`) and
stems in red because their grupo or figure is wrong (`stem wrong-grupo`).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_metrics_compare import B, S, sub  # noqa: E402

from aitu_ocr import drawing  # noqa: E402
from aitu_ocr.diff_drawing import diff, draw, drawing_error  # noqa: E402
from aitu_ocr.metrics import compare  # noqa: E402


def red(svg: str) -> tuple[int, int, int]:
    return (
        svg.count('class="nh wrong-place"'),
        svg.count('class="nh missing"'),
        svg.count('class="stem wrong-grupo"'),
    )


def frames_of(d, staff: int) -> dict[str, int]:
    return {
        f"{n.step}{n.octave}": n.frame for n in d.sheet.notes if n.staff == staff and not n.stem2
    }


def test_a_head_moved_one_step():
    """F5 read as G5: G5 has a red outline; F5 is drawn red (the two columns share no head, so they are not
    aligned: F5 goes between the reading columns around it); the grupo of both units is wrong."""
    d = diff(compare(B, sub(B, "U: F5:8 up b1", "U: G5:8 up b1")))
    assert d.error is None
    assert red(d.svg) == (1, 1, 2)


def test_an_extra_head_in_a_column():
    d = diff(compare(B, sub(B, "U: G5:4 L: E3:4", "U: D4:4 G5:4 L: E3:4")))
    assert red(d.svg) == (1, 0, 0)


def test_a_missing_head_inside_a_column_is_drawn_in_that_column():
    d = diff(compare(B, sub(B, "U: G5:4 L: E3:4", "U: G5:4")))
    assert red(d.svg) == (0, 1, 0)
    missing = [n for n in d.sheet.notes if n.mark == "missing"]
    assert [(n.step, n.octave, n.staff, n.figure, n.beam) for n in missing] == [
        ("E", 3, 2, 4, None)
    ]
    g5 = next(
        n for n in d.sheet.notes if (n.step, n.octave, n.staff) == ("G", 5, 1) and n.figure == 4
    )
    assert missing[0].frame == g5.frame


def test_a_missing_column_gets_a_frame_of_its_own_between_its_neighbours():
    d = diff(compare(B, sub(B, "U: A5:16 dn b2\n", "")))
    assert red(d.svg) == (0, 1, 1)  # ~G5 is now a grupo of one stem: its stem is red too
    u = sorted((n.frame, f"{n.step}{n.octave}", n.mark) for n in d.sheet.notes if n.staff == 1)
    i = next(k for k, x in enumerate(u) if x[2] == "missing")
    assert u[i][1] == "A5" and u[i - 1][1] == "G5" and u[i + 1][1] == "F5"
    assert u[i - 1][0] < u[i][0] < u[i + 1][0]


def test_a_missing_column_with_no_free_frame_moves_what_follows():
    truth = "ann 1\nctx U=treble L=bass key=0\nU: C5:64 up b1\nU: D5:64 up b1\nU: E5:64 up b1\nU: F5:64 up b1\nbar\n"
    read = sub(truth, "U: D5:64 up b1\n", "")
    plain = drawing.draw(read)
    assert sorted(frames_of(plain, 1).values()) == [0, 1, 2]
    d = diff(compare(truth, read))
    assert frames_of(d, 1) == {"C5": 0, "D5": 1, "E5": 2, "F5": 3}
    assert [n.mark for n in d.sheet.notes if (n.step, n.octave) == ("D", 5)] == ["missing"]
    assert d.sheet.bar_lines == [(f + 1, k) for f, k in plain.sheet.bar_lines]


def test_a_sub_grupo_broken():
    d = diff(compare(S, S.replace("b1=2/1", "b1").replace("b1=1/2", "b1")))
    assert red(d.svg) == (0, 0, 6)
    assert 'class="beam wrong-grupo"' in d.svg


def test_a_grupo_split_in_two():
    read = (
        S.replace("U: F5:16 up b1=1/2", "U: F5:16 up b2")
        .replace("G5:16 up b1", "G5:16 up b2")
        .replace("A5:16 up b1", "A5:16 up b2")
        .replace("E5:16 up b1=2/1", "E5:16 up b1")
    )
    assert red(diff(compare(S, read)).svg) == (0, 0, 6)


def test_a_stem_side_wrong_in_a_grupo():
    d = diff(compare(B, sub(B, "U: F5:8 up b1", "U: F5:8 dn b1")))
    assert red(d.svg) == (0, 0, 2)


def test_a_head_with_only_a_wrong_sign_gets_no_colour():
    d = diff(compare(B, sub(B, "#F5", "bF5")))
    assert red(d.svg) == (0, 0, 0)


def test_an_unreadable_reading_draws_the_truth_all_missing():
    c = compare(B, "this is not an annotation")
    assert c.unreadable
    d = diff(c)
    assert red(d.svg) == (0, 11, 0)
    assert 'class="nh"' not in d.svg


def test_the_truth_against_itself_is_the_plain_drawing():
    c = compare(B, B)
    svg = draw(c)
    assert svg is not None and drawing_error() is None
    assert red(svg) == (0, 0, 0) and "wrong-" not in svg and "missing" not in svg
    assert svg == drawing.draw(c.read).svg


def test_draw_never_raises_and_reports_its_error():
    assert draw(object()) is None  # type: ignore[arg-type]
    assert drawing_error() is not None


def test_the_png_keeps_the_red_outline_of_a_wrong_place_head():
    import io

    import numpy as np
    from PIL import Image

    d = diff(compare(B, sub(B, "U: G5:4 L: E3:4", "U: D4:4 G5:4 L: E3:4")))
    px = np.asarray(Image.open(io.BytesIO(drawing.to_png(d.svg))).convert("RGB")).astype(int)
    assert ((px[..., 0] > 150) & (px[..., 1] < 80)).sum() > 50
