"""Tests of the LLM view (3.1.3): `to_view`, `from_view`, the edit form and `ctx_after`. No model call."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from aitu_ocr.annotation import parse, validate
from aitu_ocr.metrics import compare
from lab.llmview.ctx import ctx_after
from lab.llmview.edits import EditError, apply, number
from lab.llmview.view import ViewError, from_view, to_view

CTX = "ctx U=treble L=bass key=0"


def ann(*lines, ctx=CTX):
    return "\n".join(["ann 1", ctx, *lines]) + "\n"


def lines_of(text):
    return text.strip().splitlines()


def errors(text):
    return [p for p in validate(parse(text)) if p.level == "error"]


# ------------------------------------------------------------------------------------------------ to_view


def test_to_view_drops_what_code_writes():
    full = ann(
        "U: G4:4 up L: E2:8 up b1 sm",
        "L: B2:8 up b1",
        "U: C5:8 up b2 t1=3 tr# @x=1",
        "U: D5:8 up b2 t1=3",
        "U: E5:8 up b2 t1=3",
        "zzend U",
        "rest 8",
        "bar double @y=2",
    )
    assert lines_of(to_view(full)) == [
        "U: G4:4 L: E2:8 b1",
        "L: B2:8 b1",
        "U: C5:8 b2",
        "U: D5:8 b2",
        "U: E5:8 b2",
        "bar",
    ]


def test_to_view_keeps_marks_and_gr_and_ties():
    full = ann("clef U bass", "key 2#", "8va U start", "U: ~#F4:4. dn gr/ L: C3:2", "8va U end", "bar")
    assert lines_of(to_view(full)) == [
        "clef U bass", "key 2#", "8va U start", "U: ~#F4:4. gr/ L: C3:2", "8va U end", "bar",
    ]


def test_to_view_keeps_only_counts_that_differ_from_the_short_form():
    # 3 + 3 sub-grupo: the counts of the two middle units stay
    full = ann(*[f"U: {n}5:16 up b1" + c for n, c in zip("CDEFGA", ["", "", "=2/1", "=1/2", "", ""])])
    assert lines_of(to_view(full)) == [
        "U: C5:16 b1", "U: D5:16 b1", "U: E5:16 b1=2/1", "U: F5:16 b1=1/2", "U: G5:16 b1", "U: A5:16 b1",
    ]
    # 8-16-8: the short beam on the left is the default of from_view, so it is dropped; on the right it stays
    left = ann("U: C5:8 up b1", "U: D5:16 up b1=2/1", "U: E5:8 up b1")
    right = ann("U: C5:8 up b1", "U: D5:16 up b1=1/2", "U: E5:8 up b1")
    assert lines_of(to_view(left)) == ["U: C5:8 b1", "U: D5:16 b1", "U: E5:8 b1"]
    assert lines_of(to_view(right))[1] == "U: D5:16 b1=1/2"
    # a grupo that goes on outside the crop keeps its counts
    out = ann("U: C5:8 up b1=1/1", "U: D5:8 up b1=1/1")
    assert lines_of(to_view(out)) == ["U: C5:8 b1=1/1", "U: D5:8 b1=1/1"]


def test_to_view_empty_crop():
    assert to_view(ann()) == ""


# ------------------------------------------------------------------------------------------------ from_view


def test_from_view_plain_grupo_mean_place_rule():
    low = from_view("U: C4:8 b1\nU: D4:8 b1\nbar\n", CTX)  # places -2, -1: below the middle line -> up
    assert lines_of(low) == ["ann 1", CTX, "U: C4:8 up b1", "U: D4:8 up b1", "bar"]
    high = from_view("U: C6:8 b1\nU: D6:8 b1\n", CTX)  # above -> dn
    assert "U: C6:8 dn b1" in high and "U: D6:8 dn b1" in high
    on = from_view("U: B4:8 b1\nU: B4:8 b1\n", CTX)  # on the middle line (place 4) -> dn
    assert "dn b1" in on


def test_from_view_middle_short_beam_on_the_left():
    out = from_view("U: C5:8 b1\nU: D5:16 b1\nU: E5:8 b1\n", CTX)
    assert "U: D5:16 dn b1=2/1" in out
    assert "U: C5:8 dn b1" in out and not errors(out)


def test_from_view_subgrupo_counts_kept():
    view = "\n".join(f"U: {n}5:16 b1" + c for n, c in zip("CDEFGA", ["", "", "=2/1", "=1/2", "", ""]))
    out = from_view(view, CTX)
    assert "U: E5:16 dn b1=2/1" in out and "U: F5:16 dn b1=1/2" in out and "U: C5:16 dn b1\n" in out


def test_from_view_second_stem_is_the_other_side():
    view = "U: E4:16 b1 =E4:8 b2\nU: G4:16 b1\nU: C5:16 b1 =C5:8 b2\nU: G4:16 b1\n"
    out = from_view(view, CTX)
    assert "U: E4:16 up b1 =E4:8 dn b2" in out
    assert not errors(out)


def test_from_view_two_voices_keep_units_without_stems():
    out = from_view("U: C5:2 E4:8 b1\nU: D4:8 b1\n", CTX)
    assert lines_of(out)[2] == "U: C5:2 E4:8 up b1"  # the blanca has no grupo: no stem written
    assert not errors(out)


def test_from_view_cross_staff_grupo_one_side():
    out = from_view("U: C5:8 b1 L: C3:8 b1\nU: D5:8 b1 L: D3:8 b1\n", CTX)
    p = parse(out)
    stems = {u.stem for c in p.columns for us in c.parts.values() for u in us}
    assert len(stems) == 1 and not errors(out)


def test_from_view_reads_the_clef_change_of_the_view():
    view = "clef U bass\nU: B3:8 b1\nU: C4:8 b1\n"
    out = from_view(view, CTX)  # bass: B3 is place 9 -> dn (treble: -3 -> up)
    assert "U: B3:8 dn b1" in out
    assert "U: B3:8 up b1" in from_view("U: B3:8 b1\nU: C4:8 b1\n", CTX)


def test_from_view_gr_and_written_stems():
    out = from_view("U: C5:16 b1 gr\nU: D5:16 b1 gr\nU: E4:4 dn\nU: F4:8 up b2\nU: G4:8 b2\n", CTX)
    assert "U: C5:16 dn b1 gr" in out and "U: E4:4 dn" in out
    assert "U: F4:8 up b2" in out  # a stem the LLM wrote is kept
    assert not errors(out)


def test_from_view_drops_header_fences_and_noise():
    view = "```text\nann 1\nctx U=bass L=bass key=7b\n\nU: C6:8 b1\n\nU: D6:8 b1\nbar\n```\n"
    out = from_view(view, "U=treble L=bass key=3b")  # the ctx may come without the word
    assert lines_of(out)[:2] == ["ann 1", "ctx U=treble L=bass key=3b"]
    assert len(lines_of(out)) == 5


def test_from_view_bar_kinds():
    out = from_view("U: C4:4\nbar\nU: D4:4\nbar\nbar double\n", CTX, bar_kinds=["final", None, "repeat-end"])
    marks = [l for l in lines_of(out) if l.startswith("bar")]
    assert marks == ["bar final", "bar", "bar double"]  # a kind the LLM wrote is kept


def test_from_view_errors_carry_the_view_line():
    with pytest.raises(ViewError) as e:
        from_view("U: C5:8 b1\nU: D5:8 b1\nU: F#5:8\n", CTX)
    assert e.value.messages[0].startswith("line 3:") and "sign goes before the letter" in e.value.messages[0]
    with pytest.raises(ViewError) as e:  # a grupo of one unit: a validator error
        from_view("U: C5:8 b1\nbar\n", CTX)
    assert "grupo-single" in e.value.messages[0] and e.value.messages[0].startswith("line 1:")
    with pytest.raises(ViewError):
        from_view("U: C5:8 b1\nU: D5:8 b1\nU: C5:8 b1=0/0\n", CTX)


def test_from_view_geometry_gives_stems_and_sm():
    heads = [
        SimpleNamespace(k=1, staff="U", x=100.0, pitch="C5", stem_up=None, size="normal"),
        SimpleNamespace(k=2, staff="U", x=200.0, pitch="#D5?", stem_up=True, size="small"),
        SimpleNamespace(k=3, staff="U", x=300.0, pitch="E5", stem_up=None, size="grace"),
    ]
    geo = SimpleNamespace(heads=heads, stems=[dict(heads=[1], up=True)], sp=24.0)
    out = from_view("U: C5:8 b1\nU: #D5:8 b1\nU: E5:4\n", CTX, geo=geo)
    assert "U: C5:8 up b1" in out  # the mean rule would say dn
    assert "U: #D5:8 up b1 sm" in out  # the record's stem; a small head
    assert "U: E5:4\n" in out + "\n"  # a grace head is not `sm`
    # a small pentagrama keeps no sm
    geo2 = SimpleNamespace(heads=[SimpleNamespace(k=1, staff="X", x=1.0, pitch="C5", stem_up=None, size="small")], stems=[], sp=24.0)
    out2 = from_view("X: C5:4\n", "ctx U=treble L=bass X=treble,small key=0", geo=geo2)
    assert "X: C5:4 sm" not in out2 and "X: C5:4" in out2


def test_from_view_output_is_valid_and_round_trips_a_hand_crop():
    full = ann(
        "clef U treble", "clef L bass", "key 3b",
        "U: G4:4 up L: E2:8 up b1", "L: B2,E3,G3:8 up b1", "U: nA4:8. up b2 L: E2:8 up b3", "L: B2,E3,G3:8 up b3",
        "U: G4:16 up b2", "bar", ctx="ctx U=treble L=bass key=3b",
    )
    out = from_view(to_view(full), "ctx U=treble L=bass key=3b")
    assert not errors(out)
    assert compare(full, out).n_critical == 0


TRUTHS = Path(__file__).resolve().parents[1] / "dataset" / "samples" / "ann"


@pytest.mark.skipif(not TRUTHS.is_dir(), reason="no truths")
def test_round_trip_on_real_truths_has_no_critical_difference():
    files = sorted(TRUTHS.glob("*.ann"))[::10]
    assert files
    for f in files:
        t = f.read_text()
        ctx = next(l for l in t.splitlines() if l.startswith("ctx"))
        read = from_view(to_view(t), ctx)
        assert compare(t, read).n_critical == 0, f.name


# ------------------------------------------------------------------------------------------------ edits

BASE = "U: C5:8 b1\nU: D5:8 b1\nbar\nU: E5:4\n"


def test_number():
    assert number(BASE) == "1 U: C5:8 b1\n2 U: D5:8 b1\n3 bar\n4 U: E5:4\n"


def test_edit_ok_and_fences():
    assert apply(BASE, "ok") == BASE
    assert apply(BASE, "```\nok\n```\n") == BASE
    assert apply(BASE, "\n  ok \n\n") == BASE


def test_edit_each_kind_with_base_numbers():
    out = apply(BASE, "2 = U: E5:8 b1\n3 -\n4 + U: F5:4\n0 + clef U treble\n1 + U: #C5:8 b1\n")
    assert lines_of(out) == ["clef U treble", "U: C5:8 b1", "U: #C5:8 b1", "U: E5:8 b1", "U: E5:4", "U: F5:4"]


def test_edit_numbers_do_not_shift_and_inserts_keep_order():
    out = apply(BASE, "1 -\n2 + U: A4:8 b1\n2 + U: B4:8 b1\n3 = bar double\n```\n")
    assert lines_of(out) == ["U: D5:8 b1", "U: A4:8 b1", "U: B4:8 b1", "bar double", "U: E5:4"]
    out = apply(BASE, "0 + U: G4:4\n0 + U: A4:4\n")
    assert lines_of(out)[:3] == ["U: G4:4", "U: A4:4", "U: C5:8 b1"]


def test_edit_replace_then_from_view():
    out = apply(BASE, "4 = U: #E5:4\n")
    assert lines_of(out)[-1] == "U: #E5:4"
    assert "U: #E5:4" in from_view(out, CTX)


@pytest.mark.parametrize(
    "answer, word",
    [
        ("9 = U: C4:4", "no line 9"),
        ("0 = U: C4:4", "no line 0"),
        ("9 -", "no line 9"),
        ("5 + U: C4:4", "no line 5"),
        ("2 -\n2 = U: C4:4", "twice"),
        ("2 =", "needs its line"),
        ("2 + ", "needs its line"),
        ("ok\n1 -", "only line"),
        ("remove the bar", "not an edit"),
        ("1 = U: F#5:8 b1", "sign goes before the letter"),
        ("", "empty"),
    ],
)
def test_edit_errors(answer, word):
    with pytest.raises(EditError) as e:
        apply(BASE, answer)
    assert word in str(e.value)


def test_edit_errors_are_collected():
    with pytest.raises(EditError) as e:
        apply(BASE, "9 -\nnonsense\n")
    assert len(e.value.messages) == 2


# ------------------------------------------------------------------------------------------------ ctx_after


def test_ctx_after_without_marks_is_the_ctx():
    assert ctx_after(ann("U: C4:4")) == CTX
    assert ctx_after(ann("U: C4:4", ctx="ctx U=treble L=bass key=2#")) == "ctx U=treble L=bass key=2#"


def test_ctx_after_clef_change():
    t = ann("U: C5:8", "clef U bass", "U: C3:8", "clef L treble", "clef L alto", "bar")
    assert ctx_after(t) == "ctx U=bass L=alto key=0"
    # a clef at the start of a línea that is in the ctx already changes nothing
    assert ctx_after(ann("clef U treble", "clef L bass", "key 3b", "U: C5:4", ctx="ctx U=treble L=bass key=3b")) == "ctx U=treble L=bass key=3b"


def test_ctx_after_key_change():
    assert ctx_after(ann("U: C4:4", "bar double", "key 4b", "U: C4:4")) == "ctx U=treble L=bass key=4b"
    assert ctx_after(ann("key 0", "U: C4:4", ctx="ctx U=treble L=bass key=3#")) == "ctx U=treble L=bass key=0"
    assert ctx_after(ann("key 1#", "U: C4:4", "key 2b")) == "ctx U=treble L=bass key=2b"


def test_ctx_after_small_staff_keeps_its_name():
    t = ann("X: C4:4", "clef X treble", "key 1b", ctx="ctx U=treble L=bass X=bass,small key=0")
    assert ctx_after(t) == "ctx U=treble L=bass X=treble,small key=1b"
    three = ann("clef X treble", "U: C4:4", ctx="ctx U=treble L=bass X=bass key=0")
    assert ctx_after(three) == "ctx U=treble L=bass X=treble key=0"
