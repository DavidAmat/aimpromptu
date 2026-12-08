"""The ctx fixer (lab/truth_audit/fix_ctx.py): the heads are renamed when a clef of the ctx changes; the key mark."""

import json

import pytest

from aitu_ocr.annotation import parse
from aitu_ocr.annotation.places import placed_heads
from lab.truth_audit import fix_ctx
from lab.truth_audit.fix_ctx import FixError, fix_truth_text, rename_head

BASS_TEXT = """ann 1
ctx U=bass L=bass X=bass,small key=0
# a comment stays
U: C3:4 up E2,F2:8 dn b1 L: E3:8 dn X: C3:4 up
U: nE2,G2:8 dn b1 # trailing comment
U: ~A3:4 up L: G2,B2,D3:4 up
U: E3:16 dn b1 =E3:8 up b2
U: G3:16 dn b1
clef U treble
U: C4:4 up L: C3:4 up
bar
"""


def test_rename_head_keeps_the_place_and_the_prefixes():
    assert rename_head("C3", "bass", "treble") == ("A4", 3)  # the same place (3) in both clefs
    assert rename_head("nE2", "bass", "treble") == ("nC4", -2)
    assert rename_head("~bB3", "bass", "treble")[0] == "~bG5"
    assert rename_head("=E5", "treble", "bass")[0] == "=G3"
    assert rename_head("A4", "treble", "alto")[0] == "B3"  # place 3 above the bottom line F3
    with pytest.raises(FixError):
        rename_head("C0", "treble", "bass")


def test_bass_to_treble_renames_up_to_the_clef_mark_only():
    res = fix_truth_text(BASS_TEXT, "ctx U=treble L=bass X=bass,small key=0", first_compas=False)
    assert res["changed"] and res["what"] == "clef"
    lines = res["text"].split("\n")
    assert lines[1] == "ctx U=treble L=bass X=bass,small key=0"
    assert lines[2] == "# a comment stays"
    assert lines[3] == "U: A4:4 up C4,D4:8 dn b1 L: E3:8 dn X: C3:4 up"  # chord, L and X untouched
    assert lines[4] == "U: nC4,E4:8 dn b1 # trailing comment"  # a sign, the comment kept
    assert lines[5] == "U: ~F5:4 up L: G2,B2,D3:4 up"  # a tie
    assert lines[6] == "U: C5:16 dn b1 =C5:8 up b2"  # the `=` head renamed with its head
    assert lines[7] == "U: E5:16 dn b1"
    assert lines[8] == "clef U treble"
    assert lines[9] == "U: C4:4 up L: C3:4 up"  # after the clef mark nothing changes
    assert lines[10:] == ["bar", ""]
    assert res["renamed"] == 9  # 3 + 2 + 1 + 2 + 1 heads of U before the clef mark
    assert res["clef_changes"] == {"U": ["bass", "treble"]}
    parse(res["text"])


def test_places_stay_before_the_clef_mark():
    res = fix_truth_text(BASS_TEXT, "ctx U=treble L=bass X=bass,small key=0", first_compas=False)
    old, new = placed_heads(parse(BASS_TEXT)), placed_heads(parse(res["text"]))
    before_mark = [(a.staff, a.place, b.place) for a, b in zip(old, new) if a.line < 9 and b.line < 9]
    assert before_mark and all(p == q for _, p, q in before_mark)
    after = [(a.head.name, b.head.name) for a, b in zip(old, new) if a.line >= 10]
    assert all(x == y for x, y in after)


def test_treble_to_bass_and_back_is_the_identity():
    text = "ann 1\nctx U=treble L=treble key=2#\nU: #F5,A5:4 up L: ~C4:2 up\nU: G4:8 dn b1\nbar\n"
    res = fix_truth_text(text, "ctx U=treble L=bass key=2#", first_compas=False)
    assert res["text"].split("\n")[2] == "U: #F5,A5:4 up L: ~E2:2 up"
    back = fix_truth_text(res["text"], "ctx U=treble L=treble key=2#", first_compas=False)
    assert back["text"] == text


def test_small_staff_clef_changes_keep_the_small_tag_of_the_ctx():
    text = "ann 1\nctx U=treble L=bass X=treble,small key=0\nX: C5:4 up U: E4:4 up\nbar\n"
    res = fix_truth_text(text, "ctx U=treble L=bass X=bass,small key=0", first_compas=False)
    assert res["text"].split("\n")[1] == "ctx U=treble L=bass X=bass,small key=0"
    assert res["text"].split("\n")[2] == "X: E3:4 up U: E4:4 up"


def test_a_comment_line_before_the_ctx_and_equal_ctx():
    text = "ann 1\n# note\nctx U=treble L=bass key=0\nU: C4:4\n"
    assert fix_truth_text(text, "ctx U=treble L=bass key=0", False) == {
        "changed": False, "old_ctx": "ctx U=treble L=bass key=0", "new_ctx": "ctx U=treble L=bass key=0"}
    res = fix_truth_text(text, "ctx U=treble L=bass key=0 ".strip().replace("L=bass", "L=treble"), False)
    assert res["text"].split("\n")[2] == "ctx U=treble L=treble key=0"
    assert res["text"].split("\n")[3] == "U: C4:4"  # an L change does not touch U


def test_a_different_set_of_staves_is_refused():
    with pytest.raises(FixError):
        fix_truth_text("ann 1\nctx U=treble L=bass key=0\nbar\n", "ctx U=treble L=bass X=bass key=0", False)


KEY_TEXT = "ann 1\nctx U=treble L=bass key=0\nclef U treble\nclef L bass\nU: C5:4 up L: C3:4 up\nbar\n"


def test_key_only_in_the_first_compas_adds_the_mark_after_the_clefs():
    res = fix_truth_text(KEY_TEXT, "ctx U=treble L=bass key=1b", first_compas=True)
    assert res["what"] == "key" and res["renamed"] == 0
    assert res["text"] == (
        "ann 1\nctx U=treble L=bass key=1b\nclef U treble\nclef L bass\nkey 1b\nU: C5:4 up L: C3:4 up\nbar\n")


def test_key_only_in_the_first_compas_fixes_an_existing_mark_and_drops_it_for_key_0():
    text = KEY_TEXT.replace("clef L bass\n", "clef L bass\nkey 2#\n").replace("key=0", "key=2#")
    res = fix_truth_text(text, "ctx U=treble L=bass key=3#", first_compas=True)
    assert res["text"].count("key 3#") == 1 and "key 2#" not in res["text"]
    res = fix_truth_text(text, "ctx U=treble L=bass key=0", first_compas=True)
    assert "\nkey " not in res["text"]


def test_key_only_in_a_later_compas_has_no_mark_and_changes_nothing_else():
    res = fix_truth_text(KEY_TEXT, "ctx U=treble L=bass key=1b", first_compas=False)
    assert res["text"] == KEY_TEXT.replace("key=0", "key=1b")


def test_key_0_in_the_first_compas_adds_no_mark():
    text = KEY_TEXT.replace("key=0", "key=3b")
    res = fix_truth_text(text, "ctx U=treble L=bass key=0", first_compas=True)
    assert res["text"] == KEY_TEXT


def test_run_on_a_made_up_dataset_writes_backup_and_log(tmp_path):
    samples, audit = tmp_path / "samples", tmp_path / "audit"
    (samples / "ann").mkdir(parents=True)
    crop = {"id": "x__p0001__l1__c1", "compases": [1], "ctx": "ctx U=bass L=bass key=0", "other": "é"}
    other = {"id": "y__p0001__l1__c2", "compases": [2], "ctx": "ctx U=treble L=bass key=0"}
    (samples / "crops.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in (crop, other)) + "\n", encoding="utf-8")
    truth = "ann 1\nctx U=bass L=bass key=0\nU: C3:4 up\nbar\n"
    (samples / "ann" / "x__p0001__l1__c1.ann").write_text(truth, encoding="utf-8")
    (samples / "ann" / "y__p0001__l1__c2.ann").write_text("ann 1\nctx U=treble L=bass key=0\nU: C5:4\nbar\n")
    decisions = [("x__p0001__l1__c1", "ctx U=treble L=bass key=0"), ("y__p0001__l1__c2", "ctx U=treble L=bass key=0")]
    s = fix_ctx.run(decisions, samples=samples, audit=audit, dry_run=True)
    assert s["truth_clef"] == 1 and s["renamed"] == 1 and not (audit / "fixes.jsonl").exists()
    s = fix_ctx.run(decisions, samples=samples, audit=audit)
    assert s["crops_ctx"] == 1 and s["truth_clef"] == 1
    assert (samples / "ann" / "x__p0001__l1__c1.ann").read_text() == (
        "ann 1\nctx U=treble L=bass key=0\nU: A4:4 up\nbar\n")
    assert (audit / "backup" / "ann" / "x__p0001__l1__c1.ann").read_text() == truth
    assert json.loads((audit / "backup" / "crops.jsonl").read_text().split("\n")[0])["ctx"] == crop["ctx"]
    new = [json.loads(x) for x in (samples / "crops.jsonl").read_text().split("\n") if x]
    assert new[0] == {**crop, "ctx": "ctx U=treble L=bass key=0"} and new[1] == other
    log = [json.loads(x) for x in (audit / "fixes.jsonl").read_text().split("\n") if x]
    rec = [r for r in log if r["crop"] == "x__p0001__l1__c1"][0]
    assert rec["heads_renamed"] == 1 and rec["lines"][1] == {"line": 3, "old": ["U: C3:4 up"], "new": ["U: A4:4 up"]}
    # a second run changes nothing
    s = fix_ctx.run(decisions, samples=samples, audit=audit)
    assert s["crops_ctx"] == 0 and s["truth_clef"] == 0
