"""Tests of `rules_rank.classify` on small annotations (no run folders needed).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m pytest ocr/lab/llmview/test_rules_rank.py -q
"""

from lab.llmview.rules_rank import RULES, WARNINGS, classify

CTX = "ann 1\nctx U=treble L=bass key=0\n"


def rules(truth: str, read: str) -> list[str]:
    return [d.rule for d in classify(truth, read)]


def test_identical_has_no_rows():
    t = CTX + "U: C5:8 up b1\nU: D5:8 up b1\nbar\n"
    assert classify(t, t) == []


def test_head_written_twice_with_a_plain_stem():
    t = CTX + "U: C5:8 up b1\nU: D5:8 up b1\nbar\n"
    r = CTX + "U: C5:8 up b1 C5:4 dn\nU: D5:8 up b1\nbar\n"
    assert rules(t, r) == ["4.1 stem to a grupo + another stem: ignored stem written"]


def test_sign_from_the_armadura():
    t = "ann 1\nctx U=treble L=bass key=2#\nU: F5:4\nbar\n"
    r = "ann 1\nctx U=treble L=bass key=2#\nU: #F5:4\nbar\n"
    assert rules(t, r) == ["4.1 sign: armadura given as printed"]


def test_sign_on_the_wrong_head_of_a_chord():
    t = CTX + "U: C4,#G4:4\nbar\n"
    r = CTX + "U: #C4,G4:4\nbar\n"
    assert set(rules(t, r)) == {"4.1 sign: sign on the wrong head of the chord"}


def test_line_start_marks_missing_are_one_event():
    t = CTX.replace("key=0", "key=3b") + "clef U treble\nclef L bass\nkey 3b\nU: C5:4\nbar\n"
    r = CTX.replace("key=0", "key=3b") + "U: C5:4\nbar\n"
    d = classify(t, r)
    assert {x.rule for x in d} == {"7 clef: clef at the start of the line", "7 key: armadura at the start of the line"}
    assert len({x.event for x in d}) == 1


def test_beam_count():
    t = CTX + "U: C5:16 up b1\nU: D5:16 up b1\nbar\n"
    r = CTX + "U: C5:32 up b1\nU: D5:32 up b1\nbar\n"
    assert set(rules(t, r)) == {"5.1 figure: counts of lineas gruesas"}


def test_wrong_height_is_one_event_of_two_rows():
    t = CTX + "U: C5:4\nbar\n"
    r = CTX + "U: D5:4\nbar\n"
    d = classify(t, r)
    assert [x.kind for x in sorted(d, key=lambda x: x.kind)] == ["head-extra", "head-missing"]
    assert len({x.event for x in d}) == 1


def test_every_rule_used_is_in_the_catalog():
    t = CTX + "U: C5:8 up b1\nbar\n"
    for read in (CTX + "U: C5:4\nbar\n", CTX + "U: C5:8 up b1\n", CTX + "bar\n"):
        assert all(d.rule in RULES for d in classify(t, read))
    assert set(WARNINGS) <= set(RULES)
