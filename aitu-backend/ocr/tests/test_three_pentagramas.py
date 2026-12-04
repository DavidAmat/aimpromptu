"""A línea of three pentagramas of the piano (format section 3, review round 2 of Phase 3): `U`, `L`, `X` of one size
from top to bottom, grupos across any of them; the validator's `staff-order` and `grupo-ossia`, and the second pass
(staff 3 below, one beam per grupo, the notes of X in notes.pmn)."""

from __future__ import annotations

from textwrap import dedent

import pytest

from aitu_backend.sheet.sheet import frames

from aitu_ocr.annotation import parse, validate
from aitu_ocr.annotation.validate import third_staff
from aitu_ocr.second_pass import second_pass
from aitu_ocr.second_pass.build import played_extra


def ann(body: str, ctx: str) -> str:
    return f"ann 1\nctx {ctx}\n" + dedent(body).strip() + "\n"


def codes(text: str) -> list[tuple[int | None, str, str]]:
    return [(p.line, p.level, p.code) for p in validate(parse(text))]


# Debussy, three pentagramas (p0415 l4 c2 in short): a grupo of U and L, then one of L and X, then one of U, L and X
# and a grupo of U and X that skips L.
THREE = ann(
    """
    U: D6:16 dn b1 X: E1:4.
    U: C6:16 dn b1
    L: B5:16 up b1
    L: D5:16 up b1
    L: C4:16 dn b2
    X: G3:16 up b2
    U: C5:16 dn b3
    L: G4:16 dn b3
    X: D3:16 up b3
    U: E5:8 dn b4
    X: B2:8 up b4
    bar
    """,
    "U=treble L=treble X=bass key=0",
)


def test_three_pentagramas_with_grupos_across_them_have_no_problem():
    a = parse(THREE)
    assert third_staff(a)
    assert codes(THREE) == []


@pytest.mark.parametrize(
    "ctx",
    [
        "X=treble U=bass L=bass key=0",  # the top one named X: the finder's ctx of p0415
        "X=treble U=bass key=0",  # two pentagramas named X and U: p0092 (an invented pentagrama extra)
        "U=treble X=treble L=bass key=0",
        "L=bass U=treble X=bass key=0",
        "U=treble X=bass key=0",  # two pentagramas named U and X (beethoven p0406)
        "X=treble,small U=treble L=bass Y=treble key=0",  # the third pentagrama of the piano named Y (mozart p0220)
    ],
)
def test_staff_order_warns_on_a_normal_x_that_is_not_the_third(ctx):
    got = codes(ann("U: C5:4", ctx))
    assert (2, "warning", "staff-order") in got, got
    assert all(level == "warning" for _, level, _ in got)


@pytest.mark.parametrize(
    "ctx",
    [
        "U=treble L=bass key=0",
        "U=treble L=bass X=bass key=0",
        "U=treble L=bass X=treble,small Y=bass,small key=2b",  # Brahms, an ossia of two pentagramas below
        "X=treble,small U=treble L=bass key=0",  # an ossia above
        "U=treble X=treble,small L=bass key=0",
        "Y=treble,small U=treble L=bass X=bass key=0",  # an ossia above three pentagramas of the piano
        "U=treble key=0",  # one pentagrama
    ],
)
def test_staff_order_is_quiet_on_the_named_forms(ctx):
    assert codes(ann("U: C5:4", ctx)) == []


def test_a_grupo_that_joins_an_ossia_to_the_piano_warns():
    text = ann("U: C5:8 up b1 X: C5:8 dn b2\nX: D5:8 up b1\nX: E5:8 dn b2", "U=treble L=bass X=treble,small key=0")
    assert codes(text) == [(3, "warning", "grupo-ossia")]


def test_the_second_pass_draws_x_below_and_plays_it():
    r = second_pass([THREE])
    assert [p.level for p in r.problems if p.level != "info"] == []
    assert "extra-not-in-pmn" not in [p.kind for p in r.problems]
    extra = r.sheet.extra_staff
    assert (extra.place, extra.small, extra.hand) == ("below", False, 2)
    assert played_extra(extra)
    # every grupo is one beam group, whatever pentagramas it joins
    beams: dict[int, set[int]] = {}
    for n in r.sheet.notes:
        if n.beam is not None:
            beams.setdefault(n.beam, set()).add(n.staff)
    assert sorted(sorted(s) for s in beams.values()) == [[1, 2], [1, 2, 3], [1, 3], [2, 3]]
    # the 12 heads sound; the heads of X are the mano izquierda's
    assert len(r.sounding) == 12 and len(r.pmn["key"]) == 12
    x_keys = {n.midi - 21 for n in r.sheet.notes if n.staff == 3}
    hands = dict(zip(r.pmn["key"], r.pmn["hand"]))
    assert x_keys and all(k in hands for k in x_keys)
    assert frames.check(r.sheet) == []


def test_a_small_or_misplaced_x_stays_out_of_notes_pmn():
    small = second_pass([ann("U: C5:4 L: C3:4 X: E3:4\nbar", "U=treble L=bass X=bass,small key=0")])
    above = second_pass([ann("X: C6:4 U: C5:4 L: C3:4\nbar", "X=treble U=treble L=bass key=0")])
    for r in (small, above):
        assert len(r.pmn["key"]) == 2
        assert "extra-not-in-pmn" in [p.kind for p in r.problems]
    assert "annotation" in [p.kind for p in above.problems]  # staff-order
