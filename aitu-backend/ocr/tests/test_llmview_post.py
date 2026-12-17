"""Tests of `lab.llmview.linestart` (the clef and key marks of a línea start) and `lab.llmview.post` (dedupe then linestart). No model call."""

from pathlib import Path

import pytest

from aitu_ocr.annotation import canonical, parse_all, write
from lab.llmview.linestart import add_line_start, starts_line
from lab.llmview.post import main, post, post_dir

C1 = "x__p0001__l1__c1"
CTX = "ctx U=treble L=bass key=3b"


def ann(*lines, ctx=CTX):
    return "\n".join(["ann 1", ctx, *lines]) + "\n"


COL = "U: C5:4 up L: C3:4 dn"


def test_starts_line():
    assert starts_line("a__l1__c1") and starts_line("a__l1__c1-2") and starts_line("a__l1__c1-12.ann")
    assert not starts_line("a__l1__c2") and not starts_line("a__l1__c10") and not starts_line("a__l1__c1x") and not starts_line("a__l1__c11-2")


def test_adds_everything():
    out = add_line_start(ann(COL, "bar"), C1)
    assert out == ann("clef U treble", "clef L bass", "key 3b", COL, "bar")


def test_no_key_mark_when_key_0():
    out = add_line_start(ann(COL, ctx="ctx U=bass L=bass key=0"), C1)
    assert out == ann("clef U bass", "clef L bass", COL, ctx="ctx U=bass L=bass key=0")


def test_not_for_other_crops():
    t = ann(COL)
    assert add_line_start(t, "x__p0001__l1__c2") == t and add_line_start(t, "x__p0001__l1__c10") == t


def test_keeps_the_readers_marks_and_order():
    # clef L and key written; clef U missing -> goes first. The reader's own value is kept.
    out = add_line_start(ann("clef L treble", "key 3b", COL), C1)
    assert out == ann("clef U treble", "clef L treble", "key 3b", COL)
    # nothing missing: byte for byte
    t = ann("clef U treble", "clef L bass", "key 3b", COL)
    assert add_line_start(t, C1) == t


def test_only_the_missing_key():
    t = ann("clef U treble", "clef L bass", COL)
    assert add_line_start(t, C1) == ann("clef U treble", "clef L bass", "key 3b", COL)


def test_after_the_first_column_is_left_alone():
    t = ann(COL, "clef U treble", "clef L bass", "key 3b", COL, "bar")
    assert add_line_start(t, C1) == t


def test_a_change_in_the_middle_does_not_stop_the_opening_mark():
    t = ann(COL, COL, "clef U bass", COL, "bar")
    out = add_line_start(t, C1)
    assert out.splitlines()[2:5] == ["clef U treble", "clef L bass", "key 3b"] and "clef U bass" in out


def test_extra_pentagrama_clef_keeps_ctx_order():
    ctx = "ctx U=treble L=bass X=bass key=0"
    out = add_line_start(ann("clef X bass", "X: C2:4 up U: C5:4 up", ctx=ctx), C1)
    assert out == ann("clef U treble", "clef L bass", "clef X bass", "X: C2:4 up U: C5:4 up", ctx=ctx)
    # X without a clef mark: none is invented
    out = add_line_start(ann("X: C2:4 up U: C5:4 up", ctx=ctx), C1)
    assert out == ann("clef U treble", "clef L bass", "X: C2:4 up U: C5:4 up", ctx=ctx)


def test_comments_and_unreadable_text():
    t = ann("# a comment", COL)
    out = add_line_start(t, C1)
    assert out == ann("clef U treble", "clef L bass", "key 3b", "# a comment", COL)
    assert parse_all(out)[1] == []
    for bad in ("", "nonsense ((\n", "ann 1\n"):
        assert add_line_start(bad, C1) == bad


def test_output_is_valid_and_canonical_equal_to_truth_form():
    truth = ann("clef U treble", "clef L bass", "key 3b", COL, "bar")
    stripped = ann(COL, "bar")
    a, e = parse_all(add_line_start(stripped, C1))
    b, _ = parse_all(truth)
    assert not e and write(canonical(a)) == write(canonical(b))


def test_post_dedupes_then_adds():
    t = ann("U: A4,C5,bF5:4 up A4:8 dn b2", "U: C5:8 dn b2")
    out = post(t, C1)
    assert out.splitlines()[2:5] == ["clef U treble", "clef L bass", "key 3b"]
    assert "U: C5,bF5:4 up A4:8 dn b2" in out
    # another crop: dedupe only
    assert post(t, "x__l1__c3").splitlines()[2] == "U: C5,bF5:4 up A4:8 dn b2"
    assert post("garbage ((", C1) == "garbage (("


def test_post_dir_and_cli(tmp_path):
    src, dst = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    (src / f"{C1}.ann").write_text(ann(COL))
    (src / "x__l1__c2.ann").write_text(ann(COL))
    (src / "calls.jsonl").write_text('{"tag": "t"}\n')
    changed = post_dir(src, dst)
    assert changed == {"dedupe": [], "linestart": [C1]}
    assert (dst / f"{C1}.ann").read_text().startswith("ann 1\nctx U=treble L=bass key=3b\nclef U treble")
    assert (dst / "x__l1__c2.ann").read_text() == ann(COL) and (dst / "calls.jsonl").is_file()
    assert main([str(src), str(src)]) == 2
    assert main([str(src), str(tmp_path / "out2")]) == 0
