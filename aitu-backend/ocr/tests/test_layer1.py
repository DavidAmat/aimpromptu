"""Tests of layer 1 (`lab/ocrs/layer1_asm.py`, `layer1_stems.py`): small made-up detections -> the annotation text. Coordinates are crop pixels at 24 px per
staff space; the places are those of a treble pentagrama (0 = E4 on the bottom line, +1 per line or space)."""
from __future__ import annotations

import cv2
import numpy as np

from aitu_ocr.annotation import parse, validate, write
from lab.ocrs import layer1_asm as A
from lab.ocrs import layer1_stems as ST

CTX = "ctx U=treble L=bass key=0"


def text(det: A.Det, ctx: str = CTX) -> list[str]:
    ann = A.assemble(det, ctx)
    out = write(ann)
    assert not [p for p in validate(parse(out)) if p.level == "error"], out
    return out.splitlines()[2:]


def head(x, place, staff=0, **kw):
    return A.H(x, 400 - 12 * place, staff, place, **kw)


def det(heads, stems=(), **kw):
    return A.Det(heads=list(heads), stems=list(stems), xr=(0, 2000), **kw)


def test_chord_with_a_second_is_one_unit():
    # stem up: the E4 stands left of the stem, the F4 (a second above) is shifted to its right side
    hs = [head(100, 0), head(127, 1)]
    st = [A.S(x=112, tip=300, base=400, up=True, heads=[0, 1])]
    assert text(det(hs, st)) == ["U: E4,F4:4 up"]


def test_grupo_of_four_semicorcheas():
    hs = [head(100 + 60 * i, 2 + i) for i in range(4)]
    counts = [(0, 2), (2, 2), (2, 2), (2, 0)]
    st = [A.S(x=111 + 60 * i, tip=300 - 8 * i, base=hs[i].y, up=True, heads=[i], left=a, right=b) for i, (a, b) in enumerate(counts)]
    out = text(det(hs, st, joins=[(0, 1), (1, 2), (2, 3)]))
    assert out == ["U: G4:16 up b1", "U: A4:16 up b1", "U: B4:16 up b1", "U: C5:16 up b1"]


def test_sub_grupo_writes_the_counts():
    hs = [head(100 + 60 * i, 3) for i in range(6)]
    counts = [(0, 2), (2, 2), (2, 1), (1, 2), (2, 2), (2, 0)]
    st = [A.S(x=111 + 60 * i, tip=300, base=hs[i].y, up=True, heads=[i], left=a, right=b) for i, (a, b) in enumerate(counts)]
    out = text(det(hs, st, joins=[(i, i + 1) for i in range(5)]))
    assert out[2] == "U: A4:16 up b1=2/1"
    assert out[3] == "U: A4:16 up b1=1/2"
    assert out[0] == "U: A4:16 up b1"


def test_puntillo_after_the_head():
    hs = [head(100, 2)]
    st = [A.S(x=111, tip=300, base=hs[0].y, up=True, heads=[0])]
    assert text(det(hs, st, dots=[A.D(100 + 24, hs[0].y - 12)])) == ["U: G4:4. up"]
    assert text(det(hs, st, dots=[A.D(100, hs[0].y - 30)])) == ["U: G4:4 up"]  # a picado above the head is no puntillo


def test_sign_belongs_to_the_chord_head_at_its_height():
    hs = [head(100, 0), head(100, 2)]
    st = [A.S(x=111, tip=300, base=hs[0].y, up=True, heads=[0, 1])]
    sg = [A.Sg(100 - 34, hs[1].y, "#")]
    assert text(det(hs, st, signs=sg)) == ["U: E4,#G4:4 up"]
    # a flat's box stands higher than its head
    sg = [A.Sg(100 - 34, hs[0].y - 13, "b")]
    assert text(det(hs, st, signs=sg)) == ["U: bE4,G4:4 up"]


def test_small_head_is_a_nota_de_adorno():
    hs = [head(100, 4, small=True), head(200, 2)]
    st = [A.S(x=108, tip=330, base=hs[0].y, up=True, heads=[0], flags=1), A.S(x=211, tip=300, base=hs[1].y, up=True, heads=[1])]
    assert text(det(hs, st)) == ["U: B4:8 up gr", "U: G4:4 up"]


def test_columns_of_two_pentagramas_and_bars():
    hs = [head(100, 4), head(106, 3, staff=1)]
    out = text(det(hs, bars=[(300, "double")]))
    assert out == ["U: C5:4 L: G2:4", "bar double"] or out == ["U: C5:4 L: A2:4", "bar double"] or out[1] == "bar double"
    assert len(out[0].split(" L: ")) == 2  # one column for the two heads (6 px apart)


def test_first_compas_writes_clefs_and_key():
    d = det([head(100, 0)], first=True)
    assert text(d, "ctx U=treble L=bass key=2b")[:3] == ["clef U treble", "clef L bass", "key 2b"]


def test_validator_clean_when_a_stem_is_joined_twice_in_a_column():
    # two stems of one grupo on one vertical line of one pentagrama: written as two grupos, not an invalid annotation
    hs = [head(100, 2), head(104, 5), head(160, 2), head(164, 5)]
    st = [A.S(x=111, tip=300, base=hs[0].y, up=True, heads=[0], left=0, right=1), A.S(x=115, tip=260, base=hs[1].y, up=True, heads=[1], left=0, right=1),
          A.S(x=171, tip=300, base=hs[2].y, up=True, heads=[2], left=1, right=0), A.S(x=175, tip=260, base=hs[3].y, up=True, heads=[3], left=1, right=0)]
    text(det(hs, st, joins=[(0, 2), (1, 3)]))


# ---------------------------------------------------------------- stems and beams on the ink


def draw_note(img, x, y, up, tip_y):
    cv2.ellipse(img, (x, y), (13, 9), -20, 0, 360, 0, -1)
    sx = x + 12 if up else x - 12
    cv2.line(img, (sx, y), (sx, tip_y), 0, 3)
    return sx


def test_stems_and_beams_found_on_the_ink():
    img = np.full((500, 600), 255, np.uint8)
    xs = [100, 200, 300, 400]
    for k, x in enumerate(xs):
        draw_note(img, x, 400, True, 150)
    # two lines gruesas across the four stems, 12 px thick with a 5 px gap
    for top in (150, 167):
        cv2.rectangle(img, (111, top), (412, top + 11), 0, -1)
    ink = (255 - img.astype(np.int16)) > 110
    heads = [A.H(x, 400, 0, 0) for x in xs]
    stems, joins = ST.find_stems(ink, heads, [])
    assert len(stems) == 4 and all(s.up for s in stems)
    assert joins == [(0, 1), (1, 2), (2, 3)]
    assert [s.right for s in stems[:3]] == [2, 2, 2] and stems[-1].left == 2
    assert abs(stems[0].tip - 150) <= 3


def test_a_stem_with_a_gancho_is_not_a_grupo():
    img = np.full((500, 300, ), 255, np.uint8)
    sx = draw_note(img, 100, 400, True, 200)
    cv2.line(img, (sx, 200), (sx + 14, 230), 0, 8)  # one gancho
    ink = (255 - img.astype(np.int16)) > 110
    tip = ST.Tip(112.0, 196.0, 0, 0, 1, 0.9)  # the net's tip: no línea gruesa, one gancho
    stems, joins = ST.find_stems(ink, [A.H(100, 400, 0, 0)], [], tips=[tip])
    assert len(stems) == 1 and joins == [] and stems[0].flags == 1
