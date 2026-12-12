"""lab.granular.checks.edits: every op on a small hand-made annotation, and the refusals."""

import pytest
from aitu_ocr.annotation import canonical, parse, write

from lab.granular.checks.edits import OPS, EditError, apply

BASE = """ann 1
ctx U=treble L=bass key=0
U: C5:8 up b1 L: C3:4 up
U: E5,G5:8 up b1
bar
clef L treble
U: C5:4 dn L: C3,E3:4 up
"""
# lines: 0 col, 1 col, 2 bar, 3 clef L treble, 4 col


def lines(text):
    return [x for x in text.strip().split("\n")[2:]]


def same(a, b):
    return canonical(parse(a)) == canonical(parse(b))


def ed(op, **kw):
    return {"op": op, **kw}


def test_every_op_has_a_case():
    assert set(OPS) == {"place", "sign", "figure", "dots", "add-head", "remove-head", "again", "add-unit", "add-column", "remove-mark", "add-mark", "clef"}


def test_place_keeps_sign_tie():
    t = "ann 1\nctx U=treble L=bass key=0\nU: ~#C5:4\n"
    out = apply(t, [ed("place", column=0, pentagrama="U", unit=0, head=0, to="D5")])
    assert lines(out) == ["U: ~#D5:4"]


def test_sign():
    out = apply(BASE, [ed("sign", column=1, pentagrama="U", unit=0, head=1, to="#")])
    assert lines(out)[1] == "U: E5,#G5:8 up b1"
    out2 = apply(out, [ed("sign", column=1, pentagrama="U", unit=0, head=1, to=None)])
    assert same(out2, BASE)


def test_dots_and_figure_and_both_on_one_unit():
    out = apply(BASE, [ed("dots", column=2, pentagrama="U", unit=0, to=1)])
    assert lines(out)[-1].startswith("U: C5:4. dn")
    out = apply(BASE, [ed("figure", column=2, pentagrama="U", unit=0, to=2), ed("dots", column=2, pentagrama="U", unit=0, to=1)])
    assert lines(out)[-1].startswith("U: C5:2. dn")


def test_place_and_sign_on_one_head_allowed():
    out = apply(BASE, [ed("place", column=2, pentagrama="U", unit=0, head=0, to="D5"), ed("sign", column=2, pentagrama="U", unit=0, head=0, to="b")])
    assert lines(out)[-1].startswith("U: bD5:4 dn")


def test_figure_on_grupo_short_form():
    out = apply(BASE, [ed("figure", column=0, pentagrama="U", unit=0, to=16), ed("figure", column=1, pentagrama="U", unit=0, to=16)])
    assert lines(out)[:2] == ["U: C5:16 up b1 L: C3:4 up", "U: E5,G5:16 up b1"]
    assert "=" not in out.split("b1")[1][:2]


def test_figure_on_grupo_written_counts_follow():
    t = "ann 1\nctx U=treble L=bass key=0\nU: C5:16 up b1=2/2\nU: E5:8 up b1=1/0\n"
    out = apply(t, [ed("figure", column=0, pentagrama="U", unit=0, to=8)])
    assert lines(out)[0] == "U: C5:8 up b1=1/1"
    out = apply(t, [ed("figure", column=0, pentagrama="U", unit=0, to=32)])
    assert lines(out)[0] == "U: C5:32 up b1=3/3"


def test_figure_on_grupo_middle_needs_counts():
    t = "ann 1\nctx U=treble L=bass key=0\nU: C5:8 up b1\nU: D5:8 up b1\nU: E5:8 up b1\n"
    out = apply(t, [ed("figure", column=1, pentagrama="U", unit=0, to=16)])
    ann = parse(out)
    assert ann.columns[1].parts["U"][0].counts == (2, 2)
    back = apply(out, [ed("figure", column=1, pentagrama="U", unit=0, to=8)])
    assert same(back, t)
    assert lines(back)[1] == "U: D5:8 up b1"


def test_figure_on_grupo_to_non_beam_figure_refused():
    with pytest.raises(EditError):
        apply(BASE, [ed("figure", column=0, pentagrama="U", unit=0, to=4)])


def test_add_head_in_order():
    out = apply(BASE, [ed("add-head", column=1, pentagrama="U", unit=0, head="#F5")])
    assert lines(out)[1] == "U: E5,#F5,G5:8 up b1"
    out = apply(BASE, [ed("add-head", column=1, pentagrama="U", unit=0, head="C5")])
    assert lines(out)[1] == "U: C5,E5,G5:8 up b1"
    out = apply(BASE, [ed("add-head", column=1, pentagrama="U", unit=0, head="B5")])
    assert lines(out)[1] == "U: E5,G5,B5:8 up b1"


def test_remove_head_unit_and_column_go():
    out = apply(BASE, [ed("remove-head", column=1, pentagrama="U", unit=0, head=0)])
    assert lines(out)[1] == "U: G5:8 up b1"
    t = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:4\nU: D5:4\nbar\nL: C3:4\n"
    out = apply(t, [ed("remove-head", column=0, pentagrama="L", unit=0, head=0)])
    assert lines(out)[0] == "U: C5:4"
    out = apply(t, [ed("remove-head", column=1, pentagrama="U", unit=0, head=0)])
    assert lines(out) == ["U: C5:4 L: C3:4", "bar", "L: C3:4"]


def test_add_unit_makes_part_in_order():
    t = "ann 1\nctx U=treble L=bass key=0\nL: C3:4\n"
    out = apply(t, [ed("add-unit", column=0, pentagrama="U", unit="E4:8 up b1=0/1")])
    assert lines(out) == ["U: E4:8 up b1=0/1 L: C3:4"]
    out = apply(t, [ed("add-unit", column=0, pentagrama="L", unit="E3:4 dn")])
    assert lines(out) == ["L: C3:4 E3:4 dn"]


def test_add_column_and_add_mark_positions():
    out = apply(BASE, [ed("add-column", before=2, text="U: A4:4")])
    assert lines(out)[2:5] == ["bar", "clef L treble", "U: A4:4"]
    out = apply(BASE, [ed("add-column", before=3, text="U: A4:4")])
    assert lines(out)[-1] == "U: A4:4"
    out = apply(BASE, [ed("add-mark", before=2, text="key 2#")])
    assert lines(out)[2:5] == ["bar", "clef L treble", "key 2#"]
    out = apply(BASE, [ed("add-mark", before=3, text="bar")])
    assert lines(out)[-1] == "bar"
    out = apply(BASE, [ed("add-mark", before=1, text="bar")])
    assert lines(out)[1:3] == ["bar", "U: E5,G5:8 up b1"]


def test_two_marks_into_one_gap_keep_the_list_order():
    out = apply(BASE, [ed("add-mark", before=2, text="bar"), ed("add-mark", before=2, text="key 2#")])
    assert lines(out)[2:6] == ["bar", "clef L treble", "bar", "key 2#"]


def test_remove_mark():
    out = apply(BASE, [ed("remove-mark", line=2)])
    assert "bar" not in lines(out)


def test_clef_ctx_and_mark_keep_places():
    t = "ann 1\nctx U=treble L=bass key=0\nU: E4:4 L: G2:4\nclef L treble\nL: E4,#F4:4\nclef L bass\nL: G2:4\n"
    out = apply(t, [ed("clef", pentagrama="L", at="ctx", to="treble")])
    assert lines(out) == ["U: E4:4 L: E4:4", "clef L treble", "L: E4,#F4:4", "clef L bass", "L: G2:4"]
    assert parse(out).staves[1].clef == "treble"
    out = apply(t, [ed("clef", pentagrama="L", at=1, to="bass")])
    assert lines(out) == ["U: E4:4 L: G2:4", "clef L bass", "L: G2,#A2:4", "clef L bass", "L: G2:4"]
    out = apply(t, [ed("clef", pentagrama="U", at="ctx", to="bass")])
    assert lines(out)[0] == "U: G2:4 L: G2:4"


def test_clef_out_of_octaves_refused():
    t = "ann 1\nctx U=treble L=bass key=0\nU: C0:4\n"
    with pytest.raises(EditError):
        apply(t, [ed("clef", pentagrama="U", at="ctx", to="tenor")])


def test_addresses_refer_to_the_given_annotation_in_any_order():
    edits = [
        ed("remove-head", column=2, pentagrama="L", unit=0, head=1),
        ed("place", column=2, pentagrama="U", unit=0, head=0, to="D5"),
        ed("add-head", column=1, pentagrama="U", unit=0, head="B5"),
    ]
    a = apply(BASE, edits)
    b = apply(BASE, list(reversed(edits)))
    assert same(a, b)


@pytest.mark.parametrize(
    "edit",
    [
        {"op": "nope"},
        {"op": "place", "column": 0, "pentagrama": "U", "unit": 0, "head": 0},  # no `to`
        {"op": "place", "column": 9, "pentagrama": "U", "unit": 0, "head": 0, "to": "D5"},
        {"op": "place", "column": 0, "pentagrama": "X", "unit": 0, "head": 0, "to": "D5"},
        {"op": "place", "column": 0, "pentagrama": "U", "unit": 3, "head": 0, "to": "D5"},
        {"op": "place", "column": 0, "pentagrama": "U", "unit": 0, "head": 2, "to": "D5"},
        {"op": "place", "column": 0, "pentagrama": "U", "unit": 0, "head": 0, "to": "H5"},
        {"op": "place", "column": "0", "pentagrama": "U", "unit": 0, "head": 0, "to": "D5"},
        {"op": "sign", "column": 0, "pentagrama": "U", "unit": 0, "head": 0, "to": "##"},
        {"op": "figure", "column": 0, "pentagrama": "U", "unit": 0, "to": 3},
        {"op": "dots", "column": 2, "pentagrama": "U", "unit": 0, "to": 3},
        {"op": "add-head", "column": 1, "pentagrama": "U", "unit": 0, "head": "Z9"},
        {"op": "add-unit", "column": 0, "pentagrama": "Q", "unit": "C4:4"},
        {"op": "add-unit", "column": 0, "pentagrama": "U", "unit": "C4:4 D4:4"},
        {"op": "add-unit", "column": 0, "pentagrama": "U", "unit": "C4"},
        {"op": "add-column", "before": 9, "text": "U: C4:4"},
        {"op": "add-column", "before": 0, "text": "bar"},
        {"op": "add-mark", "before": 0, "text": "U: C4:4"},
        {"op": "add-mark", "before": 0, "text": "clef Q treble"},
        {"op": "remove-mark", "line": 0},
        {"op": "remove-mark", "line": 99},
        {"op": "clef", "pentagrama": "L", "at": 0, "to": "bass"},
        {"op": "clef", "pentagrama": "U", "at": 3, "to": "bass"},
        {"op": "clef", "pentagrama": "L", "at": "ctx", "to": "violin"},
    ],
)
def test_refusals(edit):
    with pytest.raises(EditError):
        apply(BASE, [edit])


def test_refuses_a_text_that_does_not_parse_and_a_result_the_validator_refuses():
    with pytest.raises(EditError):
        apply("nonsense", [])
    # a grupo of one unit: grupo-single error
    with pytest.raises(EditError):
        apply(BASE, [ed("remove-head", column=1, pentagrama="U", unit=0, head=0), ed("remove-head", column=1, pentagrama="U", unit=0, head=1)])


def test_same_field_twice_refused():
    one = dict(column=2, pentagrama="U", unit=0)
    with pytest.raises(EditError):
        apply(BASE, [ed("figure", **one, to=2), ed("figure", **one, to=8)])
    with pytest.raises(EditError):
        apply(BASE, [ed("place", **one, head=0, to="D5"), ed("place", **one, head=0, to="E5")])
    with pytest.raises(EditError):
        apply(BASE, [ed("sign", **one, head=0, to="#"), ed("sign", **one, head=0, to=None)])
    with pytest.raises(EditError):
        apply(BASE, [ed("dots", **one, to=1), ed("dots", **one, to=0)])
    with pytest.raises(EditError):
        apply(BASE, [ed("remove-mark", line=2), ed("remove-mark", line=2)])


def test_edit_of_what_another_edit_removes_refused():
    one = dict(column=2, pentagrama="L", unit=0)
    with pytest.raises(EditError):
        apply(BASE, [ed("remove-head", **one, head=0), ed("sign", **one, head=0, to="#")])
    with pytest.raises(EditError):
        apply(BASE, [ed("remove-head", **one, head=0), ed("remove-head", **one, head=1), ed("dots", **one, to=1)])
    with pytest.raises(EditError):
        apply(BASE, [ed("remove-mark", line=3), ed("clef", pentagrama="L", at=3, to="bass")])
    # removing one head of a chord and editing the other is fine
    apply(BASE, [ed("remove-head", **one, head=0), ed("sign", **one, head=1, to="#"), ed("dots", **one, to=1)])


def test_apply_keeps_the_text_valid_and_does_not_change_the_input():
    before = BASE
    out = apply(BASE, [])
    assert same(out, before)
    assert write(parse(out), counts="keep") == out


def test_again_is_the_fold_of_two_grupos():
    t = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 E5:8 up b2\nU: F5:16 dn b1 G5:8 up b2\n"
    out = apply(t, [ed("again", column=0, pentagrama="U", unit=1, head=0)])
    assert lines(out)[0] == "U: E5:16 dn b1 =E5:8 up b2"
    # the sign and the tie move to the earlier head when it has none
    t = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 ~#E5:8 up b2\nU: F5:16 dn b1 G5:8 up b2\n"
    out = apply(t, [ed("again", column=0, pentagrama="U", unit=1, head=0)])
    assert lines(out)[0] == "U: ~#E5:16 dn b1 =E5:8 up b2"
    # a chord: only that head
    t = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 C5,E5:8 up b2\nU: F5:16 dn b1 G5:8 up b2\n"
    out = apply(t, [ed("again", column=0, pentagrama="U", unit=1, head=1)])
    assert lines(out)[0] == "U: E5:16 dn b1 C5,=E5:8 up b2"


def test_again_refusals():
    t = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 D5:8 up b2\nU: F5:16 dn b1 G5:8 up b2\n"
    with pytest.raises(EditError):  # no earlier head of that place
        apply(t, [ed("again", column=0, pentagrama="U", unit=1, head=0)])
    with pytest.raises(EditError):  # the first unit has no earlier unit
        apply(t, [ed("again", column=0, pentagrama="U", unit=0, head=0)])
    with pytest.raises(EditError):  # the unit has no grupo: the validator refuses `=`
        apply("ann 1\nctx U=treble L=bass key=0\nU: E5:4 up E5:4 dn\n", [ed("again", column=0, pentagrama="U", unit=1, head=0)])
    two = "ann 1\nctx U=treble L=bass key=0\nU: E5:16 dn b1 E5:8 up b2\nU: F5:16 dn b1 G5:8 up b2\n"
    with pytest.raises(EditError):  # an edit of a head that another edit removes
        apply(two, [ed("again", column=0, pentagrama="U", unit=1, head=0), ed("remove-head", column=0, pentagrama="U", unit=1, head=0)])
