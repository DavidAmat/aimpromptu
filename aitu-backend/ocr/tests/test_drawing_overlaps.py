"""Review 2 (group render-colisiones): the overlap check of a drawing (`aitu_ocr.drawing.overlaps`), and the printed
signs that the second pass hands to the sheet (`Note.sign_printed`)."""

from __future__ import annotations

from textwrap import dedent

from aitu_backend.sheet.engrave.layout import Prim, System

from aitu_ocr import drawing as D
from aitu_ocr.second_pass import second_pass


class _Eng:
    margin = 3.0

    def __init__(self, prims):
        self.systems = [System([], 40.0, 5.0, prims)]


def kinds(prims, white: float = 0.0) -> list[str]:
    return sorted(o[0] for o in D.overlaps(_Eng(prims), white))


def test_a_sign_on_a_head_overlaps():
    head = Prim("g", 1, ("noteheadBlack", 10.0, 2.0, 1.0, 0.0))
    sign = Prim("g", 1, ("accidentalSharp", 10.3, 2.0, 1.0, 0.0))
    assert kinds([head, sign]) == ["head-sign"]


def test_a_sign_beside_its_head_does_not():
    head = Prim("g", 1, ("noteheadBlack", 10.0, 2.0, 1.0, 0.0))
    sign = Prim("g", 1, ("accidentalSharp", 8.9, 2.0, 1.0, 0.0))
    assert kinds([head, sign]) == []
    # 0.31 of white between them: closer than a white of 0.45
    assert kinds([head, sign], 0.45) == ["head-sign"]


def test_a_stem_through_a_head_and_a_stem_on_its_side():
    head = Prim("g", 1, ("noteheadBlack", 10.0, 2.0, 1.0, 0.0))
    through = Prim("l", 1, (10.6, 0.0, 10.6, 4.0, 0.12, None))
    side = Prim("l", 1, (11.2, -1.5, 11.2, 2.0, 0.12, None))
    assert kinds([head, through]) == ["head-stem"]
    assert kinds([head, side]) == []


def test_two_signs_and_a_ledger_line():
    a = Prim("g", 1, ("accidentalFlat", 10.0, 2.0, 1.0, 0.0))
    b = Prim("g", 1, ("accidentalFlat", 10.2, 2.5, 1.0, 0.0))
    ledger = Prim("l", 1, (9.6, 2.0, 11.0, 2.0, 0.16, None))
    assert kinds([a, b]) == ["sign-sign"]
    assert "ledger-sign" in kinds([a, ledger])


def ann(body: str, ctx: str = "U=treble L=bass key=3b") -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def test_the_printed_signs_reach_the_sheet():
    r = second_pass([ann("""
        U: E5,nG5:4 dn L: bD3:4 up
        U: G5:4 dn
        bar
    """)])
    signed = sorted((n.step, n.octave) for n in r.sheet.notes if n.sign_printed)
    assert signed == [("D", 3), ("G", 5)]
    d = D.draw(ann("""
        U: E5,nG5:4 dn L: bD3:4 up
        U: G5:4 dn
        bar
    """))
    assert d.error is None and d.svg.count("accidentalNatural") >= 1


def test_a_drawing_of_signs_in_a_grupo_has_no_overlap():
    d = D.draw(ann("""
        U: C6,E6:16 dn b1
        L: D2:8 dn b2
        U: bC6,bbE6:16 dn b1
        U: C6,E6:16 dn b1
        U: bB5,D6:16 dn b1 L: A3:8 dn b2
        bar
    """, "U=treble L=bass key=5b"))
    assert d.error is None
    assert D.overlaps(D.engraving(d.sheet, d.width)) == []


# ------------------------------------------------------------------ líneas gruesas over heads (review 3, r3-lineas-gruesas)


def test_a_línea_gruesa_over_a_head_overlaps():
    head = Prim("g", 1, ("noteheadBlack", 10.0, 2.0, 1.0, 0.0))
    over = Prim("p", 1, ((9.0, 1.8), (13.0, 2.1), (13.0, 2.6), (9.0, 2.3)), "beam")
    under = Prim("p", 1, ((9.0, 3.2), (13.0, 3.5), (13.0, 4.0), (9.0, 3.7)), "beam b1")
    assert kinds([head, over]) == ["beam-head"]
    assert kinds([head, under]) == []
    # a white grows the signs only: a línea gruesa near a head is not a sign
    assert kinds([head, under], 0.45) == []


def test_the_semifusas_of_three_pentagramas_pass_under_the_do():
    """The user's crop (debussy, full works, p0415 l4 c2): the U Do (C4, ledger line under the pentagrama) of the third
    grupo, its líneas gruesas between the U and the L pentagramas."""
    body = """
        key 6#
        U: D5:64 dn b3 t1=3
        U: C5:64 dn b3 t1=3
        U: B4:64 dn b3 t1=3
        clef L bass
        U: G4:64 dn b3 t1=3
        U: C4:64 dn b3 t1=3
        L: B3:64 up b3 t1=3
        L: D3:64 up b3 t1=3
        L: C3:64 up b3 t1=3
        L: B2:64 up b3 t1=3
        L: C4:32 up
        U: G4,G5:4 dn X: B1:8 up
        clef L treble
        bar
    """
    d = D.draw(ann(body, "U=treble L=treble X=bass key=0"))
    assert d.error is None
    found = D.overlaps(D.engraving(d.sheet, d.width))
    assert [o for o in found if o[0] == "beam-head"] == []
