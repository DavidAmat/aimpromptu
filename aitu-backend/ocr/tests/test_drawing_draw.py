"""The drawing of an annotation (`aitu_ocr.drawing`): draw, to_png, pair and the one-line width rule."""

from __future__ import annotations

import io
from textwrap import dedent

from PIL import Image

from aitu_ocr.drawing import MAX_WIDTH, draw, pair, staff_space, to_png
import numpy as np


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


PLAIN = ann("U: C5:4 L: C3:2\nU: D5:4\nbar")
GRUPO = ann("""
    U: C5:16 up b1 L: C3:8 dn b2
    U: D5:16 up b1
    U: E5:16 up b1=2/1 L: E3:8 dn b2
    U: F5:16 up b1=1/2
    U: G5:16 up b1 L: G3:8 dn b2
    U: A5:16 up b1
    bar
""")
TRINO = ann(
    """
    8va U start
    U: E5:2 trzz# L: A2:8 up b1
    L: E3:8 up b1
    8va U end
    L: A3:8 up b1
    L: E3:8 up b1
    zzend U
    U: D5:16 up b2 gr
    U: E5:16 up b2 gr
    bar final
""",
    "U=treble L=bass key=2b",
)


def systems(svg: str) -> int:
    """How many lines the drawing has: one clave de sol per line (the upper pentagrama)."""
    return svg.count('href="#gClef"')


def test_draw_gives_an_svg_and_no_error():
    for text in (PLAIN, GRUPO, TRINO):
        d = draw(text)
        assert d.error is None
        assert d.svg.startswith("<svg") and "noteheadBlack" in d.svg
        assert [p for p in d.problems if p.level == "error"] == []


def test_draw_takes_a_list_of_crops():
    d = draw([PLAIN, PLAIN])
    assert d.error is None and systems(d.svg) == 1


def test_a_broken_annotation_gives_problems_and_no_exception():
    d = draw("ann 1\nctx U=treble L=bass key=0\nU: F#4:4\n")
    assert [p.kind for p in d.problems] == ["parse"]
    d = draw(["not an annotation at all", 42])  # type: ignore[list-item]
    assert d.error is not None or d.problems


def test_to_png_gives_png_bytes():
    png = to_png(draw(PLAIN).svg)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    im = Image.open(io.BytesIO(png))
    assert im.width > 100 and im.height > 100


def test_pair_puts_the_crop_above_the_drawing(tmp_path):
    # a made-up crop: two pentagramas of 5 lines, 20 px apart, on white
    crop = np.full((300, 400), 255, dtype=np.uint8)
    for top in (40, 180):
        for k in range(5):
            crop[top + 20 * k : top + 20 * k + 2, 10:390] = 0
    path = tmp_path / "crop.png"
    Image.fromarray(crop).save(path)
    assert abs(staff_space(crop) - 20) < 0.01
    out = Image.open(io.BytesIO(pair(path, draw(GRUPO).svg)))
    assert out.height > 300 and out.width >= 400
    assert out.getpixel((5, 5)) == (255, 255, 255)
    small = Image.open(io.BytesIO(pair(path, draw(GRUPO).svg, height=200)))
    assert small.height == 200


def test_a_short_crop_is_drawn_on_one_line_at_its_natural_width():
    d = draw(PLAIN)
    assert systems(d.svg) == 1
    assert 12 < d.width < 60  # the natural width, no slack shared among the gaps (review 2)


def test_a_long_crop_is_one_line_and_wider():
    long = ann(
        "\n".join(
            [f"U: {n}5:16 up b{k}" for k in range(1, 5) for n in "CDEF"]
            + ["bar"]
            + [f"U: {n}5:16 up b{k}" for k in range(5, 9) for n in "GABC"]
            + ["bar"]
        )
    )
    d = draw(long)
    assert systems(d.svg) == 1
    assert d.width > draw(PLAIN).width + 20


def test_a_passage_too_long_for_one_line_breaks_at_the_largest_width():
    many = ann("\n".join(f"U: {n}5:16 up b{k}" for k in range(1, 60) for n in "CDEF"))
    d = draw(many)
    assert d.width == MAX_WIDTH and systems(d.svg) > 1


def test_an_explicit_width_is_kept():
    d = draw(GRUPO, width=25)
    assert d.width == 25 and d.error is None


def _line_svg(extra: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="20" viewBox="0 0 10 2">'
        '<rect width="100%" height="100%" fill="#fff"/>'
        f'<g stroke="#000"><line x1="0" y1="1" x2="10" y2="1" stroke-width="0.5"{extra}/></g></svg>'
    )


def test_a_dashed_line_is_drawn_with_dashes_and_gaps():
    png = to_png(_line_svg(' stroke-dasharray="1 1"'), scale=1)
    row = np.asarray(Image.open(io.BytesIO(png)).convert("L"))[10]
    dark = (row < 128).mean()
    assert 0.4 < dark < 0.6
    assert (row >= 128).any()
    # the same, set in the style
    png2 = to_png(_line_svg(' style="stroke-dasharray:1 1"'), scale=1)
    assert png2 == png


def test_an_svg_without_dash_is_unchanged():
    from aitu_ocr.drawing import dashes_to_pieces

    svg = _line_svg("")
    assert dashes_to_pieces(svg) == svg
    row = np.asarray(Image.open(io.BytesIO(to_png(svg, scale=1))).convert("L"))[10]
    assert (row < 128).all()
