"""The doubts of an annotation (lab/granular/checks/doubts.py): one firing and one not-firing hand-made case per kind."""

from __future__ import annotations

from fractions import Fraction

import pytest

from lab.granular.checks import doubts as D

HEAD = "ann 1\nctx U=treble L=bass key=0\n"


def ann(body: str, ctx: str = "U=treble L=bass key=0") -> str:
    return f"ann 1\nctx {ctx}\n{body.strip()}\n"


def kinds(text: str) -> set[str]:
    return {d["kind"] for d in D.doubts(text, strict=True)}


def of(text: str, kind: str) -> list[dict]:
    return [d for d in D.doubts(text, strict=True) if d["kind"] == kind]


# a 4/4 compas where both hands end together (L: a blanca then two negras)
GOOD = ann(
    """
U: C5:4 L: C3:2
U: D5:4
U: E5:4 L: E3:4
U: F5:4 L: G3:4
bar
"""
)

# the example of section 1 of the format document, and the trino example of section 8
FORMAT_1 = ann(
    """
U: G4:4 L: E2:8 up b1
L: B2,E3,G3:8 up b1
U: nA4:8. up b2 L: E2:8 up b3
L: B2,E3,G3:8 up b3
U: G4:16 up b2
bar
""",
    "U=treble L=bass key=3b",
)


def test_the_module_contract():
    assert set(D.KINDS) >= {
        "annotation", "overlap", "hands-differ", "compas-length", "grupo-beat", "number", "same-head", "far-note",
        "chord-span", "sign-key", "sign-repeat", "natural-useless", "empty-staff",
    }  # fmt: skip
    assert D.KINDS_SURE <= set(D.KINDS) and D.FIX_AUTO <= D.KINDS_SURE
    assert len(set(D.KINDS)) == len(D.KINDS)
    for k in ("annotation", "same-head", "far-note"):
        assert k in D.KINDS


def test_good_annotations_have_no_doubt():
    assert D.doubts(GOOD, strict=True) == []
    # the format example: a negra against a grupo (the second compas of the hands is complete)
    assert not kinds(FORMAT_1) & {"annotation", "overlap", "same-head", "sign-key", "sign-repeat", "natural-useless", "far-note"}


def test_doubt_fields_and_order():
    text = ann("U: C5:4 L: C3:2\nU: D5:4\nU: E5:4 L: E3:4\nU: F5:4 L: G3:8\nbar")
    ds = D.doubts(text, strict=True)
    assert ds
    for d in ds:
        assert set(d) == {"column", "pentagrama", "compas", "kind", "why", "fix", "sure"}
        assert d["kind"] in D.KINDS and isinstance(d["why"], str) and d["why"]
        assert d["sure"] is (d["kind"] in D.KINDS_SURE)
        assert d["pentagrama"] in (None, "U", "L", "X", "Y")
    assert [d["compas"] for d in ds] == sorted(d["compas"] for d in ds)


# ------------------------------------------------------------------ annotation, layer1 rules


def test_annotation_parse_error():
    ds = D.doubts("this is not an annotation\n")
    assert [d["kind"] for d in ds] == ["annotation"] and ds[0]["column"] is None
    ds = D.doubts(ann("U: C5:4 H5:4\nbar"))  # a wrong head: the parser refuses the line
    assert [d["kind"] for d in ds] == ["annotation"]


def test_annotation_validator_error():
    # a grupo whose figure and counts disagree
    text = ann("U: C5:8 up b1=1/2\nU: D5:8 up b1=1/0\nbar")
    assert "annotation" in kinds(text)
    assert "annotation" not in kinds(GOOD)


def test_annotation_warning():
    text = ann("U: C5:4 up\nU: E5:1 up\nbar")  # a redonda with a stem: a warning of the validator
    assert "annotation-warning" in kinds(text) or "annotation" in kinds(text)
    assert "annotation-warning" not in kinds(GOOD)


def test_overlap():
    # a dotted corchea against a plain grupo of corcheas: the second note starts before the first one ends
    text = ann("U: C6:8. dn b1 L: E3:8 dn b5\nU: G5:8 dn b1 L: G3:8 dn b5\nU: E5:8 dn b1 L: C4:8 dn b5\nbar")
    for kind in ("overlap", "overlap-any"):
        ds = of(text, kind)
        assert ds and ds[0]["column"] == 1 and ds[0]["pentagrama"] == "U" and ds[0]["compas"] == 0
    assert not of(GOOD, "overlap") and not of(GOOD, "overlap-any")


def test_overlap_not_under_a_printed_number_or_a_trino_or_small_notes():
    # the same compas with a printed number (a tuplet against a plain grupo: the second pass only guesses the columns)
    text = ann("U: C5:8 up b1 t1=3 L: C3:8 dn b5\nU: D5:8 up b1 t1=3 L: D3:8 dn b5\nU: E5:8 up b1 t1=3 L: E3:8 dn b5\nL: F3:8 dn b5\nbar")
    assert of(text, "overlap-any") and not of(text, "overlap")
    dotted = "U: C6:8. dn b1 L: E3:8 dn b5\nU: G5:8 dn b1 L: G3:8 dn b5\nU: E5:8 dn b1 L: C4:8 dn b5\nbar"
    assert of(ann(dotted.replace("C6:8.", "C6:8. tr")), "overlap-any") and not of(ann(dotted.replace("C6:8.", "C6:8. tr")), "overlap")


def test_empty_staff():
    text = ann("U: C5:2\nU: D5:2\nbar", "U=treble L=bass X=treble,small key=0")
    ds = of(text, "empty-staff")
    assert ds and ds[0]["column"] is None and ds[0]["compas"] is None
    ok = ann("U: C5:2 X: C4:2\nU: D5:2\nbar", "U=treble L=bass X=treble,small key=0")
    assert not of(ok, "empty-staff")


# ------------------------------------------------------------------ time: hands, compases, grupos, numbers


def test_hands_differ():
    short = ann("U: C5:4 L: C3:2\nU: D5:4\nU: E5:4 L: E3:4\nU: F5:4 L: G3:8\nbar")
    ds = of(short, "hands-differ")
    assert len(ds) == 1 and ds[0]["compas"] == 0 and "3.5" not in ds[0]["why"] and "7/2" in ds[0]["why"]
    assert not of(GOOD, "hands-differ")
    # a compas that is not closed by a bar line is not tested
    assert not of(ann("U: C5:4 L: C3:2\nU: D5:4\nU: E5:4 L: E3:4\nU: F5:4 L: G3:8"), "hands-differ")
    # a hand alone has nothing to differ from
    assert not of(ann("U: C5:4\nU: D5:4\nbar"), "hands-differ")


def test_hands_one_change():
    short = ann("U: C5:4 L: C3:2\nU: D5:4\nU: E5:4 L: E3:4\nU: F5:4 L: G3:8\nbar")
    ds = of(short, "hands-one-change")
    assert ds and ds[0]["pentagrama"] in ("U", "L") and ds[0]["column"] == 3
    assert not of(GOOD, "hands-one-change")
    # a difference that no single change of a figure or puntillo explains
    odd = ann("U: C5:4 L: C3:2\nU: D5:4\nU: E5:4 L: E3:4\nU: F5:4 L: G3:16\nbar")
    assert of(odd, "hands-differ") and not of(odd, "hands-one-change")


def test_hands_over():
    c4 = "U: C5:4 L: C3:4\nU: D5:4 L: D3:4\nU: E5:4 L: E3:4\nU: F5:4 L: F3:4\nbar\n"
    long_ = "U: C5:2 L: C3:2\nU: D5:2 L: D3:2\nU: E5:2 L: E3:1\nbar\n"  # U adds up to 6, L to 6
    text = ann(c4 + c4 + "U: C5:1 L: C3:2\nU: D5:2 L: D3:4\nbar\n")  # L 3, U 6
    ds = of(text, "hands-over")
    assert ds and ds[0]["compas"] == 2 and ds[0]["pentagrama"] == "U"
    assert not of(ann(c4 + c4 + c4), "hands-over") and long_


def test_compas_length():
    c4 = "U: C5:4 L: C3:4\nU: D5:4 L: D3:4\nU: E5:4 L: E3:4\nU: F5:4 L: F3:4\nbar\n"
    c8 = "U: C5:4 L: C3:4\nU: D5:4 L: D3:4\nU: E5:4 L: E3:4\nU: F5:4 L: F3:4\nU: G5:4 L: G3:4\nU: A5:4 L: A3:4\nU: B5:4 L: B3:4\nU: C6:4 L: C4:4\nbar\n"
    ds = of(ann(c4 + c4 + c8), "compas-length")
    assert len(ds) == 1 and ds[0]["compas"] == 2 and "twice" in ds[0]["why"]
    half = "U: C5:4 L: C3:4\nU: D5:4 L: D3:4\nbar\n"
    ds = of(ann(c4 + c4 + half), "compas-length")
    assert len(ds) == 1 and "half" in ds[0]["why"]
    assert not of(ann(c4 + c4 + c4), "compas-length")
    assert not of(ann(c4 + c8), "compas-length")  # fewer than 3 compases
    # the first compas of a linea may be short (anacrusis)
    first = "clef U treble\nclef L bass\nkey 0\n" + half
    assert not of(ann(first + c4 + c4), "compas-length")


def test_grupo_grid_and_beat():
    three16 = ann("U: C5:16 up b1\nU: D5:16 up b1\nU: E5:16 up b1\nbar")  # 3/4 negra
    assert of(three16, "grupo-grid") and of(three16, "grupo-beat")
    three8 = ann("U: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\nbar")  # 3/2: whole corcheas, not a whole beat
    assert not of(three8, "grupo-grid") and of(three8, "grupo-beat")
    four8 = ann("U: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\nU: F5:8 up b1\nbar")
    assert not of(four8, "grupo-grid") and not of(four8, "grupo-beat")
    # a printed number explains it; a grupo that goes on outside the annotation is not tested
    tres = ann("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nbar")
    assert not of(tres, "grupo-beat")
    cut = ann("U: C5:8 up b1=0/1\nU: D5:8 up b1=1/1\nU: E5:8 up b1=1/1\nbar")
    assert not of(cut, "grupo-beat")


def test_number():
    over = ann("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nU: F5:8 up b1 t1=3\nbar")
    assert of(over, "number")
    fit = ann("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nbar")
    assert not of(fit, "number") and not of(fit, "number-few")


def test_number_few():
    few = ann("U: C5:8 up b1 t1=3\nU: D5:8 up b1 t1=3\nbar")
    assert of(few, "number-few")
    # a puntillo may explain it
    dotted = ann("U: C5:8. up b1 t1=3\nU: D5:16 up b1 t1=3\nbar")
    assert not of(dotted, "number-few")


def test_number_missing():
    # three corcheas with no number against a negra: with a printed 3 the hands would end together
    text = ann("U: C5:8 up b1 L: C3:4\nU: D5:8 up b1\nU: E5:8 up b1\nbar")
    ds = of(text, "number-missing")
    assert ds and ds[0]["pentagrama"] == "U"
    ok = ann("U: C5:8 up b1 t1=3 L: C3:4\nU: D5:8 up b1 t1=3\nU: E5:8 up b1 t1=3\nbar")
    assert not of(ok, "number-missing")


# ------------------------------------------------------------------ heads


def test_same_head_in_one_column():
    text = ann("U: C5:4 up C5:8 dn\nbar")
    ds = of(text, "same-head")
    assert len(ds) == 1 and ds[0]["column"] == 0 and ds[0]["pentagrama"] == "U"
    # the shorter figure stays: the negra loses the head (the dedupe fold of lab/llmview)
    assert ds[0]["fix"] == [{"op": "remove-head", "column": 0, "pentagrama": "U", "unit": 0, "head": 0}]
    assert not of(ann("U: C5:4 up E5:8 dn\nbar"), "same-head")
    # two stems of one head on two grupos are written with `=`, never twice
    both = ann("U: E5:16 dn b1 =E5:8 up b2\nU: G5:16 dn b1\nbar")
    assert not of(both, "same-head")


def test_same_head_fix_equals_the_dedupe_fold():
    from aitu_ocr.annotation import canonical, parse, write
    from lab.llmview.dedupe import dedupe

    edits = pytest.importorskip("lab.granular.checks.edits")
    cases = [
        ann("U: C5:4 up C5:8 dn\nbar"),
        ann("U: C5:8 up b1 C5:4 dn\nU: D5:8 up b1\nbar"),  # one unit on a grupo: the other loses the head
        ann("U: C5:4 up L: C3:4\nU: E5,G5:4 up E5:2 dn\nbar"),
    ]
    for text in cases:
        ds = of(text, "same-head")
        assert ds
        for d in ds:
            assert d["fix"] is not None
        fixed = edits.apply(text, [e for d in ds for e in d["fix"]])
        want = dedupe(text)
        assert write(canonical(parse(fixed))) == write(canonical(parse(want)))


def test_same_head_keeps_the_signed_copy():
    # `#F4` is in the armadura: the copy with no sign goes, the sign stays (the dedupe fold would keep the shorter figure)
    text = ann("U: #F5:4 up F5:8 dn\nbar", "U=treble L=bass key=1#")
    assert of(text, "same-head")[0]["fix"] == [{"op": "remove-head", "column": 0, "pentagrama": "U", "unit": 1, "head": 0}]
    # a sign that makes a different note (a sharp in C major) is not a copy: abstain
    assert of(ann("U: #C5:4 up C5:8 dn\nbar"), "same-head")[0]["fix"] is None


def test_same_head_abstains_on_the_ambiguous_folds():
    # a redonda holds one copy and the other is a blanca: the format keeps the shorter figure, a reader may have it the other way
    assert of(ann("U: B3,F4:1 F4:2 up\nbar"), "same-head")[0]["fix"] is None
    # a `#` against a plain copy of the same letter in C major: two different notes, not a copy
    assert of(ann("U: #B3:8 up b1 B3:4 dn\nU: C4:8 up b1\nbar"), "same-head")[0]["fix"] is None
    # a printed sign on one copy only: the unsigned copy is the copy (the sign was in the armadura)
    sg = of(ann("U: F4,A4:2. up #F4:2 dn\nbar", "U=treble L=bass key=1#"), "same-head")[0]["fix"]
    assert sg == [{"op": "remove-head", "column": 0, "pentagrama": "U", "unit": 0, "head": 0}]  # the unsigned F4 of the chord goes
    # both stems on two grupos: the later one becomes `=`
    both = ann("U: E5:16 dn b1 E5:8 up b2\nU: G5:16 dn b1\nU: A5:8 up b2\nbar")
    assert of(both, "same-head")[0]["fix"] == [{"op": "again", "column": 0, "pentagrama": "U", "unit": 1, "head": 0}]


def test_same_head_in_one_unit_and_no_fix_cases():
    ds = of(ann("U: C5,C5:4 up\nbar"), "same-head")
    assert len(ds) == 1 and ds[0]["fix"] == [{"op": "remove-head", "column": 0, "pentagrama": "U", "unit": 0, "head": 1}]
    # a `~` that the removed copy carries and the kept one does not: no edit writes it
    ds = of(ann("U: ~C5:4 up C5:8 dn\nbar"), "same-head")
    assert ds and ds[0]["fix"] is None


def test_far_note():
    text = ann("U: C5:4\nU: C2:4\nU: C5:4\nbar")
    ds = of(text, "far-note")
    assert len(ds) == 1 and ds[0]["column"] == 1 and ds[0]["pentagrama"] == "U"
    assert not of(ann("U: C5:4\nU: C4:4\nU: C5:4\nbar"), "far-note")  # an octave is a normal leap
    assert not of(ann("U: C5:4\nU: C2:4\nbar"), "far-note")  # it must come back


def test_clef_jump():
    up = ann("L: C2:8\nL: D2:8\nL: E2:8\nL: C4:8\nL: D4:8\nL: E4:8\nbar")
    ds = of(up, "clef-jump")
    assert len(ds) == 1 and ds[0]["column"] == 3 and ds[0]["pentagrama"] == "L"
    assert not of(ann("L: C2:8\nL: D2:8\nL: E2:8\nL: F2:8\nL: G2:8\nL: A2:8\nbar"), "clef-jump")


def test_clef_order():
    swapped = ann("U: C3:4 L: C4:4\nU: D3:4 L: D4:4\nU: E3:4 L: E4:4\nU: F3:4 L: F4:4\nbar")
    ds = of(swapped, "clef-order")
    assert ds and ds[0]["pentagrama"] == "U" and ds[0]["compas"] == 0
    assert not of(GOOD, "clef-order")


def test_ledger_far():
    wrong = ann("U: C3:4 L: C6:4\nU: D3:4 L: D6:4\nbar")  # U far below, L far above their pentagramas
    ds = of(wrong, "ledger-far")
    assert {d["pentagrama"] for d in ds} == {"U", "L"}
    assert not of(GOOD, "ledger-far")


def test_chord_span_hand_span_and_heads():
    text = ann("U: C4,F5:4 up\nbar")  # 10 steps: more than a tenth
    assert of(text, "chord-span")
    assert not of(ann("U: C4,E4:4 up\nbar"), "chord-span")
    assert not of(ann("U: C4,E5:4 up\nbar"), "chord-span")  # exactly a tenth
    two = ann("L: G1:2 dn F3,B3:4 up\nbar")
    assert of(two, "hand-span") and not of(two, "chord-span")
    six = ann("L: C2,E2,G2,C3,E3,G3:4 up\nbar")
    assert of(six, "chord-heads")
    assert not of(ann("L: C2,E2,G2,C3,E3:4 up\nbar"), "chord-heads")


def test_bars():
    assert of(ann("U: C5:4\nU: D5:4"), "bar-last")
    assert not of(GOOD, "bar-last")
    assert of(ann("U: C5:4\nbar\nbar\nU: D5:4\nbar"), "bar-empty")
    assert not of(ann("U: C5:4\nbar\nU: D5:4\nbar"), "bar-empty")


# ------------------------------------------------------------------ signs


def test_sign_key():
    text = ann("U: #F4:4\nbar", "U=treble L=bass key=1#")
    assert of(text, "sign-key")
    assert not of(ann("U: F4:4\nbar", "U=treble L=bass key=1#"), "sign-key")
    # a sign that changes the letter against the armadura is normal
    assert not of(ann("U: nF4:4\nbar", "U=treble L=bass key=1#"), "sign-key")
    # a sharp again after a natural of the same letter in the compas is normal
    assert not of(ann("U: nF4:4\nU: #F4:4\nbar", "U=treble L=bass key=1#"), "sign-key")
    # key flats
    assert of(ann("L: bB2:4\nbar", "U=treble L=bass key=2b"), "sign-key")


def test_sign_repeat():
    text = ann("U: #C5:4\nU: #C5:4\nbar")
    ds = of(text, "sign-repeat")
    assert len(ds) == 1 and ds[0]["column"] == 1
    assert not of(ann("U: #C5:4\nU: nC5:4\nU: #C5:4\nbar"), "sign-repeat")
    assert not of(ann("U: #C5:4\nbar\nU: #C5:4\nbar"), "sign-repeat")  # a new compas
    assert not of(ann("U: #C5:4\nU: #C4:4\nbar"), "sign-repeat")  # another octave


def test_natural_useless():
    assert of(ann("U: nC5:4\nbar"), "natural-useless")
    assert not of(ann("U: #C5:4\nU: nC5:4\nbar"), "natural-useless")  # it cancels the sharp
    assert not of(ann("U: nF4:4\nbar", "U=treble L=bass key=1#"), "natural-useless")  # it cancels the armadura
    # a courtesy natural after a sharp of the compas before
    assert not of(ann("U: #C5:4\nbar\nU: nC5:4\nbar"), "natural-useless")


# ------------------------------------------------------------------ compases()


def test_compases():
    info = D.compases(GOOD)
    assert len(info) == 1
    c = info[0]
    assert c["compas"] == 0 and c["columns"] == (0, 3) and c["closed"] and c["length"] == 4
    assert c["fill"] == {"U": Fraction(4), "L": Fraction(4)}
    two = ann("U: C5:2 L: C3:4\nU: D5:2\nbar\nU: E5:4 L: E3:4\nbar\nU: F5:4")
    info = D.compases(two)
    assert [i["compas"] for i in info] == [0, 1, 2]
    assert [i["closed"] for i in info] == [True, True, False]
    assert info[0]["fill"]["U"] == 4 and info[0]["fill"]["L"] == 1
    assert info[1]["columns"] == (2, 2) and info[1]["length"] == 1
    assert D.compases("not an annotation") == []


# ------------------------------------------------------------------ round 2: odd compases, odd grupos, bars in grupos


def test_compas_odd_and_its_one_edit():
    odd = ann("U: C5:4\nU: D5:4\nU: E5:16\nbar")  # 9/4 negras
    ds = of(odd, "compas-odd")
    assert len(ds) == 1 and ds[0]["compas"] == 0
    assert ds[0]["fix"] is None  # a figure edit is right 1 time in 2 on the planted set: no fix
    assert not of(GOOD, "compas-odd") and not of(FORMAT_1, "compas-odd")
    # two edits repair it: abstain; the doubt stays
    two = ann("U: C5:4\nU: D5:8\nU: E5:16\nbar")  # 7/4: two edits give a plausible length
    assert of(two, "compas-odd")[0]["fix"] is None
    # a puntillo that makes it plausible is the one fix proposed
    dot = ann("U: C5:4\nU: D5:4\nU: E5:4\nU: F5:4.\nbar")  # 9/2 is plausible: nothing to say
    assert not of(dot, "compas-odd")
    dot2 = ann("U: C5:4\nU: D5:4\nU: E5:4\nU: F5:4. U: x\nbar".replace(" U: x", ""))
    assert not of(dot2, "compas-odd")
    # the first compas of a linea may be anything (anacrusis); a compas with no bar line after it is not tested
    first = ann("clef U treble\nclef L bass\nU: C5:4\nU: D5:4\nU: E5:16\nbar")
    assert not of(first, "compas-odd")
    assert not of(ann("U: C5:4\nU: D5:4\nU: E5:16"), "compas-odd")


def test_compas_fix():
    text = ann("U: C5:4 L: C3:4\nU: D5:4 L: D3:4\nU: E5:4 L: E3:4\nU: F5:4 L: F3:8\nbar")
    ds = of(text, "compas-fix")
    assert len(ds) == 1
    assert ds[0]["pentagrama"] == "L" and ds[0]["column"] == 3
    assert ds[0]["fix"] is None  # right 15 times in 100: told in the why, not proposed
    assert not of(GOOD, "compas-fix")


def test_grupo_odd_one():
    text = ann("U: C5:16 up b1\nU: D5:16 up b1\nU: E5:32 up b1\nU: F5:16 up b1\nU: G5:16 up b1\nbar")
    ds = of(text, "grupo-odd-one")
    assert len(ds) == 1 and ds[0]["column"] == 2
    assert ds[0]["fix"] == [{"op": "figure", "column": 2, "pentagrama": "U", "unit": 0, "to": 16}]
    # the odd one at an end, a grupo of two, or a puntillo in it: not
    assert not of(ann("U: C5:16 up b1\nU: D5:16 up b1\nU: E5:16 up b1\nU: F5:32 up b1\nbar"), "grupo-odd-one")
    assert not of(ann("U: C5:8 up b1\nU: D5:16 up b1\nbar"), "grupo-odd-one")
    assert not of(ann("U: C5:8. up b1\nU: D5:16 up b1\nU: E5:8 up b1\nU: F5:8 up b1\nbar"), "grupo-odd-one")
    # the example of section 1 of the format: a corchea with puntillo and a semicorchea
    assert not of(FORMAT_1, "grupo-odd-one")


def test_puntillo_odd_one():
    text = ann("U: C5:8 up b1\nU: D5:8. up b1\nU: E5:8 up b1\nU: F5:8 up b1\nbar")
    ds = of(text, "puntillo-odd-one")
    assert len(ds) == 1 and ds[0]["column"] == 1
    assert ds[0]["fix"] == [{"op": "dots", "column": 1, "pentagrama": "U", "unit": 0, "to": 0}]
    assert not of(ann("U: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\nU: F5:8 up b1\nbar"), "puntillo-odd-one")
    # two different figures (a dotted rhythm) is not tested
    assert not of(ann("U: C5:8. up b1\nU: D5:16 up b1\nU: E5:8. up b1\nU: F5:16 up b1\nbar"), "puntillo-odd-one")


def test_bar_in_grupo():
    text = ann("U: C5:8 up b1\nU: D5:8 up b1\nbar\nU: E5:8 up b1\nU: F5:8 up b1\nbar")
    ds = of(text, "bar-in-grupo")
    assert len(ds) == 1 and ds[0]["compas"] == 0
    assert ds[0]["fix"] == [{"op": "remove-mark", "line": 2}]
    ok = ann("U: C5:8 up b1\nU: D5:8 up b1\nbar\nU: E5:8 up b2\nU: F5:8 up b2\nbar")
    assert not of(ok, "bar-in-grupo")


def test_compas_odd_fix_is_a_puntillo():
    # 5/4 + one puntillo on the last note gives 5/2... build: a blanca with puntillo too long -> 6 negras is plausible; use 7: blanca. + 2 + 1 + ...
    text = ann("U: C5:2.\nU: D5:2.\nU: E5:4.\nbar")  # 3 + 3 + 3/2 = 15/2 (odd)
    ds = of(text, "compas-odd")
    assert ds and ds[0]["fix"] in (None, [{"op": "dots", "column": 2, "pentagrama": "U", "unit": 0, "to": 0}])


def test_sign_few_kinds():
    plain = ann("U: #F4:4\nbar", "U=treble L=bass key=1#")
    assert of(plain, "sign-key-few") and of(plain, "sign-key")
    busy = ann("U: #F4:4\nU: #C5:4\nU: bB4:4\nU: nE5:4\nbar", "U=treble L=bass key=1#")
    assert of(busy, "sign-key") and not of(busy, "sign-key-few")
    nat = ann("U: nC5:4\nbar")
    assert of(nat, "natural-useless-few")
    assert not of(ann("U: nC5:4\nU: #F5:4\nbar"), "natural-useless-few") and of(ann("U: nC5:4\nU: #F5:4\nbar"), "natural-useless")


def test_clef_range():
    low = ann("U: C2:4\nU: D2:4\nU: E2:4\nbar")  # U read with a treble clef, three octaves low
    ds = of(low, "clef-range")
    assert len(ds) == 1 and ds[0]["pentagrama"] == "U"
    assert of(ann("L: C6:4\nL: D6:4\nbar"), "clef-range")[0]["pentagrama"] == "L"
    assert not of(GOOD, "clef-range")
    assert not of(ann("U: C2:4\nU: D2:4\nbar", "U=bass L=bass key=0"), "clef-range")  # the clef says bass: no doubt


def test_sure_and_fix_auto_are_set_from_the_measure():
    assert D.KINDS_SURE <= set(D.KINDS) and D.FIX_AUTO <= D.KINDS_SURE | set(D.KINDS)
    for kind in ("hands-differ", "grupo-beat", "natural-useless", "sign-key"):
        assert kind not in D.KINDS_SURE  # these fire on many truth compases
    ds = D.doubts(ann("U: C5:4 up C5:8 dn\nbar"), strict=True)
    assert ds and all(d["sure"] == (d["kind"] in D.KINDS_SURE) for d in ds)


def _planted_rows(step: int):
    import json

    from lab.granular.checks import data

    path = data.OUT_DIR / "planted-train.jsonl"
    if not path.is_file():
        pytest.skip("the planted train set is not there (python -m lab.granular.checks.plant)")
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    return rows[::step]


def test_every_fix_on_the_planted_train_set_applies():
    edits = pytest.importorskip("lab.granular.checks.edits")
    n = 0
    for row in _planted_rows(3):
        ctx = D._parse(row["planted"])
        if isinstance(ctx, list):
            continue
        ds = []
        for check in (D.check_same_head, D.check_grupo_odd_one, D.check_puntillo_odd_one, D.check_bar_in_grupo):
            ds.extend(check(ctx))
        for d in ds:
            if d["fix"]:
                edits.apply(row["planted"], d["fix"])  # raises EditError when it does not apply
                n += 1
    assert n > 50


def test_every_compas_fix_on_a_sample_of_the_planted_train_set_applies():
    edits = pytest.importorskip("lab.granular.checks.edits")
    n = 0
    for row in _planted_rows(40):
        for d in D.doubts(row["planted"], strict=True):
            if d["fix"]:
                edits.apply(row["planted"], d["fix"])
                n += 1
    assert n > 5


# ------------------------------------------------------------------ round 3: octaves


RUN = "U: C4,C5:8\nU: {} :8\nU: G4,G5:8\nbar"


def test_octave_sign():
    # the sharp is printed on one head of the pair of octaves only (key 0, no earlier sign): the other head gets it
    text = ann("U: C4,C5:8\nU: #F4,F5:8\nU: G4,G5:8\nbar")
    ds = of(text, "octave-sign")
    assert len(ds) == 1 and ds[0]["column"] == 1 and ds[0]["pentagrama"] == "U"
    assert ds[0]["fix"] is None  # the sign may as well be the added one: right 16 times in 100 on the planted set
    assert not of(ann("U: C4,C5:8\nU: #F4,#F5:8\nU: G4,G5:8\nbar"), "octave-sign")
    # the armadura gives the sharp to both: nothing to say
    assert not of(ann("U: C4,C5:8\nU: F4,F5:8\nU: G4,G5:8\nbar", "U=treble L=bass key=1#"), "octave-sign")
    # an earlier sign of the same letter and octave in the compas explains it: the difference is real, no fix
    earlier = ann("U: nF5:8\nU: #F4,F5:8\nU: G4,G5:8\nbar")
    ds = of(earlier, "octave-sign")
    assert ds and ds[0]["fix"] is None
    # two printed signs that differ: no fix
    ds = of(ann("U: C4,C5:8\nU: #F4,bF5:8\nU: G4,G5:8\nbar"), "octave-sign")
    assert ds and ds[0]["fix"] is None
    # two units (voices up and down) count as well
    assert of(ann("U: C4:8 up C5:8 dn\nU: #F4:8 up F5:8 dn\nU: G4:8 up G5:8 dn\nbar"), "octave-sign")
    # no pair of octaves: not tested
    assert not of(ann("U: #F4:8\nU: F5:8\nbar"), "octave-sign")


def test_octave_place():
    run = "U: C4,C5:8\nU: C4,C5:8\nU: C4,D5:8\nU: C4,C5:8\nU: C4,C5:8"
    ds = of(ann(run + "\nbar"), "octave-place")
    assert len(ds) == 1 and ds[0]["column"] == 2
    assert ds[0]["fix"] is None
    assert not of(ann(run.replace("D5", "C5") + "\nbar"), "octave-place")
    # not in a run of octaves: a sixth is a sixth
    assert not of(ann("U: C4,A4:8\nU: C4,A4:8\nU: C4,D5:8\nbar"), "octave-place")
    # a scale in octaves with a wrong head: the line's motion does not say which head: fix null
    scale = ann("U: C4,C5:8\nU: D4,D5:8\nU: E4,F5:8\nU: F4,F5:8\nU: G4,G5:8\nbar")
    ds = of(scale, "octave-place")
    assert ds and ds[0]["fix"] is None
