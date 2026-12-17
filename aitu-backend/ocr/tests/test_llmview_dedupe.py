"""Tests of `lab.llmview.dedupe`: a head written twice in one column folded to the canonical form. No model call."""

import json

from aitu_ocr.annotation import parse_all, validate
from aitu_ocr.metrics import compare
from lab.llmview.dedupe import dedupe, dedupe_dir, dedupe_stats, main

CTX = "ctx U=treble L=bass key=0"


def ann(*lines, ctx=CTX):
    return "\n".join(["ann 1", ctx, *lines]) + "\n"


def lines_of(text):
    return text.strip().splitlines()[2:]


def errors(text):
    a, errs = parse_all(text)
    assert a is not None and not errs
    return [str(p) for p in validate(a) if p.level == "error"]


def test_ignored_stem_written_as_a_second_unit():
    # case 1: a head on a grupo and on a plain stem: written once, in the grupo; the other heads of the plain stem keep it
    text = ann("U: A4,C5,bF5:4 up A4:8 dn b2", "U: C5:8 dn b2")
    out = dedupe(text)
    assert lines_of(out) == ["U: C5,bF5:4 up A4:8 dn b2", "U: C5:8 dn b2"]
    assert errors(out) == []


def test_ignored_stem_unit_dropped_with_its_puntillo():
    text = ann("U: bG4:8 up b1 G4:4.", "U: A4:8 up b1")
    out = dedupe(text)
    assert lines_of(out) == ["U: bG4:8 up b1", "U: A4:8 up b1"]
    assert errors(out) == []


def test_equals_not_used():
    # case 2: the head is on two grupos: the later occurrence becomes `=`
    text = ann("U: A3:16 up b1 A3:8 dn b2", "U: B3:16 up b1", "U: C4:8 dn b2")
    out = dedupe(text)
    assert lines_of(out)[0] == "U: A3:16 up b1 =A3:8 dn b2"
    assert errors(out) == []
    # the written order of the two stems is kept
    assert lines_of(dedupe(ann("U: A3:8 dn b2 A3:16 up b1", "U: B3:16 up b1", "U: C4:8 dn b2")))[0] == "U: A3:8 dn b2 =A3:16 up b1"


def test_two_stems_none_on_a_grupo_keep_the_shorter_figure():
    # case 3: a negra and a blanca on one head: one note, the shorter figure, its own puntillo
    out = dedupe(ann("U: ~E5:4 dn L: ~E4:2 up E4:4 dn"))
    assert lines_of(out) == ["U: ~E5:4 dn L: ~E4:4 dn"]
    out = dedupe(ann("U: C5:2. up C5:4 dn"))
    assert lines_of(out) == ["U: C5:4 dn"]
    assert errors(out) == []


def test_equal_figures_keep_the_first_unit():
    assert lines_of(dedupe(ann("U: E5,G5:2 up E5:2 dn"))) == ["U: E5,G5:2 up"]


def test_chord_with_a_shared_head():
    # only the shared head is folded; the other heads of both units stay
    text = ann("U: C4,E4,G4:8 up b1 E4,A4:16 dn b2", "U: D4:8 up b1", "U: B3:16 dn b2")
    out = dedupe(text)
    assert lines_of(out)[0] == "U: C4,E4,G4:8 up b1 =E4,A4:16 dn b2"
    assert errors(out) == []
    # the chord of a plain stem that holds two heads of a grupo keeps the head it does not share
    out = dedupe(ann("U: C4,F4,A4:4 up F4,A4:8 dn b1", "U: G4:8 dn b1"))
    assert lines_of(out)[0] == "U: C4:4 up F4,A4:8 dn b1"


def test_sign_and_tie_are_kept_from_either_occurrence():
    out = dedupe(ann("U: A3:16 up b1 #A3:8 dn b2", "U: B3:16 up b1", "U: C4:8 dn b2"))
    assert lines_of(out)[0] == "U: #A3:16 up b1 =A3:8 dn b2"
    out = dedupe(ann("U: bB4:8 up b1 ~B4:4 dn", "U: C5:8 up b1"))
    assert lines_of(out)[0] == "U: ~bB4:8 up b1"
    assert errors(out) == []


def test_no_duplicate_no_change_byte_for_byte():
    text = ann(
        "# a comment is kept when nothing changes",
        "U: C4,E4:4 up",
        "U: A3:8 dn b5 =A3:16 up b4 L: C2:2",
        "bar",
        "U: C5:8 up b1 C4:8 dn b2",
        "U: D5:8 up b1",
        "U: E4:8 dn b2",
    )
    assert dedupe(text) == text
    out, st = dedupe_stats(text)
    assert st.columns == 0 and st.skipped_conflict == 0


def test_two_voices_with_different_heads_untouched():
    text = ann("U: C5:2 up E4:8 dn b1", "U: F4:8 dn b1", "U: C5,E5:4 up G4,B4:4 dn L: C3:2 up C2:2 dn")
    assert dedupe(text) == text


def test_only_the_changed_line_is_rewritten():
    text = ann("# keep me", "U: C4:8 up b1=0/1 D4:4", "U: C4:8 up b1 C4:4.", "bar   double", "U: E4:8 up b1")
    out = dedupe(text)
    assert out.split("\n") == [*text.split("\n")[:4], "U: C4:8 up b1", *text.split("\n")[5:]]


def test_conflicting_signs_are_left_alone():
    text = ann("U: #F4:8 up b1 bF4:4 dn", "U: G4:8 up b1")
    out, st = dedupe_stats(text)
    assert out == text and st.skipped_conflict == 1


def test_a_fold_that_makes_the_annotation_invalid_is_left_alone(monkeypatch):
    import lab.llmview.dedupe as mod

    text = ann("U: A3:16 up b1 A3:8 dn b2", "U: B3:16 up b1", "U: C4:8 dn b2")
    calls = {"n": 0}
    real = mod._error_codes

    def fake(a):
        calls["n"] += 1
        return real(a) if calls["n"] == 1 else mod.Counter({"made-up": 1})

    monkeypatch.setattr(mod, "_error_codes", fake)
    out, st = dedupe_stats(text)
    assert out == text and st.skipped_invalid == 1 and st.columns == 0


def test_unreadable_text_is_returned_as_it_is():
    assert dedupe("not an annotation") == "not an annotation"
    assert dedupe("") == ""


def test_idempotent_and_the_metric_stops_counting_an_extra_head():
    truth = ann("U: C5,bF5:4 up A4:8 dn b1", "U: C5:8 dn b1")
    read = ann("U: A4,C5,bF5:4 up A4:8 dn b1", "U: C5:8 dn b1")
    assert compare(truth, read).n_critical > 0
    out = dedupe(read)
    assert compare(truth, out).n_critical == 0
    assert dedupe(out) == out


def test_cli_folds_every_ann_and_copies_the_calls(tmp_path):
    src, dst = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    (src / "a.ann").write_text(ann("U: A3:16 up b1 A3:8 dn b2", "U: B3:16 up b1", "U: C4:8 dn b2"))
    (src / "b.ann").write_text(ann("U: C4:4"))
    (src / "calls.jsonl").write_text(json.dumps({"tag": "x:a"}) + "\n")
    assert main([str(src), str(dst)]) == 0
    assert "=A3:8 dn b2" in (dst / "a.ann").read_text()
    assert (dst / "b.ann").read_text() == (src / "b.ann").read_text()
    assert (dst / "calls.jsonl").read_text() == (src / "calls.jsonl").read_text()
    total, changed = dedupe_dir(src, tmp_path / "again")
    assert changed == ["a"] and total.case_grupo_both == 1
    assert main([str(src), str(src)]) == 2
