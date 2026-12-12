"""Tests of lab/granular/checker/corrections.py and score.py (no network, no images).

The parts that need ``lab.granular.checks.edits`` (3B.3.3) run on a small fake (only ``place``) and, when the real module exists,
on the real one too (``edits_mod`` fixture, parameter "real", skipped when the module is missing).
"""

from __future__ import annotations

import types

import pytest

from aitu_ocr.annotation import parse, write
from lab.granular.checker import corrections as C
from lab.granular.checker import score as S

TRUTH = """ann 1
ctx U=treble L=bass key=0
U: C5:4 L: C3:4
U: E5:4
U: G5:4
bar
"""

# the reading has D5 where the truth has E5 (one planted error: a place one step down)
PROPOSED = TRUTH.replace("U: E5:4", "U: D5:4")

IDS = {
    "h1": {"column": 0, "pentagrama": "U", "unit": 0, "head": 0, "line": 2},
    "h2": {"column": 0, "pentagrama": "L", "unit": 0, "head": 0, "line": 2},
    "h3": {"column": 1, "pentagrama": "U", "unit": 0, "head": 0, "line": 3},
    "h4": {"column": 2, "pentagrama": "U", "unit": 0, "head": 0, "line": 4},
}


# ---------------------------------------------------------------------------------------------------- a fake edits module


class _EditError(Exception):
    pass


def _fake_apply(text, edits):
    """Only ``place`` (and a ``boom`` flag that always fails); two edits on one address are refused."""
    ann = parse(text)
    seen = set()
    for e in edits:
        if e.get("boom") or e["op"] != "place":
            raise _EditError(f"fake edits cannot do {e['op']}")
        key = (e["column"], e["pentagrama"], e["unit"], e["head"])
        if key in seen:
            raise _EditError("two edits of one head")
        seen.add(key)
        h = ann.columns[e["column"]].parts[e["pentagrama"]][e["unit"]].heads[e["head"]]
        h.letter, h.octave = e["to"][0], int(e["to"][1:])
    return write(ann)


FAKE = types.SimpleNamespace(apply=_fake_apply, EditError=_EditError)


@pytest.fixture(params=["fake", "real"])
def edits_mod(request, monkeypatch):
    if request.param == "real":
        mod = pytest.importorskip("lab.granular.checks.edits")
    else:
        mod = FAKE
    monkeypatch.setattr(C, "_load_edits", lambda: mod)
    return mod


# ---------------------------------------------------------------------------------------- the mapping (no edits needed)

WHERE = {"column": 1, "pentagrama": "U", "unit": 0}


def test_place():
    assert C.to_edits(PROPOSED, IDS, {"op": "place", "head": "h3", "to": "E5", "why": "x"}) == [
        {"op": "place", **WHERE, "head": 0, "to": "E5"}]


def test_sign():
    assert C.to_edits(PROPOSED, IDS, {"op": "sign", "head": "h3", "to": "#"}) == [
        {"op": "sign", **WHERE, "head": 0, "to": "#"}]
    assert C.to_edits(PROPOSED, IDS, {"op": "sign", "head": "h3", "to": "bb"})[0]["to"] == "bb"
    text = PROPOSED.replace("U: D5:4", "U: #D5:4")
    assert C.to_edits(text, IDS, {"op": "sign", "head": "h3", "to": "none"}) == [
        {"op": "sign", **WHERE, "head": 0, "to": None}]
    assert C.to_edits(text, IDS, {"op": "sign", "head": "h3", "to": None})[0]["to"] is None


def test_figure_only_what_changes():
    assert C.to_edits(PROPOSED, IDS, {"op": "figure", "head": "h3", "to": "8."}) == [
        {"op": "figure", **WHERE, "to": 8}, {"op": "dots", **WHERE, "to": 1}]
    assert C.to_edits(PROPOSED, IDS, {"op": "figure", "head": "h3", "to": "4."}) == [{"op": "dots", **WHERE, "to": 1}]
    assert C.to_edits(PROPOSED, IDS, {"op": "figure", "head": "h3", "to": 16}) == [{"op": "figure", **WHERE, "to": 16}]
    dotted = PROPOSED.replace("U: D5:4", "U: D5:4.")
    assert C.to_edits(dotted, IDS, {"op": "figure", "head": "h3", "to": "4"}) == [{"op": "dots", **WHERE, "to": 0}]
    assert C.to_edits(dotted, IDS, {"op": "figure", "head": "h3", "to": "2.."}) == [
        {"op": "figure", **WHERE, "to": 2}, {"op": "dots", **WHERE, "to": 2}]


def test_remove():
    assert C.to_edits(PROPOSED, IDS, {"op": "remove", "head": "h2"}) == [
        {"op": "remove-head", "column": 0, "pentagrama": "L", "unit": 0, "head": 0}]


def test_add_chord_column_after():
    assert C.to_edits(PROPOSED, IDS, {"op": "add", "beside": "h3", "where": "chord", "note": "#F4"}) == [
        {"op": "add-head", **WHERE, "head": "#F4"}]
    assert C.to_edits(PROPOSED, IDS, {"op": "add", "beside": "h3", "where": "column", "staff": "L", "note": "bbB3",
                                      "figure": "8"}) == [
        {"op": "add-unit", "column": 1, "pentagrama": "L", "unit": "bbB3:8"}]
    assert C.to_edits(PROPOSED, IDS, {"op": "add", "beside": "h3", "where": "after", "staff": "U", "note": "C5",
                                      "figure": "4."}) == [{"op": "add-column", "before": 2, "text": "U: C5:4."}]
    # after the last column: before = the number of columns
    assert C.to_edits(PROPOSED, IDS, {"op": "add", "beside": "h4", "where": "after", "staff": "L", "note": "C3",
                                      "figure": 4})[0]["before"] == 3


@pytest.mark.parametrize("corr, word", [
    ("not a dict", "object"),
    ({"op": "shift", "head": "h1"}, "unknown op"),
    ({}, "unknown op"),
    ({"op": "place", "head": "h9", "to": "D5"}, "unknown id"),
    ({"op": "place", "to": "D5"}, "missing"),
    ({"op": "place", "head": "h3", "to": "F#4"}, "letter and an octave"),
    ({"op": "place", "head": "h3", "to": "#E5"}, "letter and an octave"),
    ({"op": "place", "head": "h3", "to": "H5"}, "letter and an octave"),
    ({"op": "place", "head": "h3", "to": "D5"}, "no change"),
    ({"op": "sign", "head": "h3", "to": "sharp"}, "not one of"),
    ({"op": "sign", "head": "h3", "to": "none"}, "no change"),
    ({"op": "figure", "head": "h3", "to": "3"}, "must be one of"),
    ({"op": "figure", "head": "h3", "to": "128"}, "must be one of"),
    ({"op": "figure", "head": "h3", "to": "8..."}, "not a figure"),
    ({"op": "figure", "head": "h3", "to": "quarter"}, "not a figure"),
    ({"op": "figure", "head": "h3", "to": "4"}, "no change"),
    ({"op": "add", "beside": "h3", "where": "chord", "note": "F#4"}, "note name"),
    ({"op": "add", "beside": "h3", "where": "chord"}, "note name"),
    ({"op": "add", "beside": "h3", "where": "below", "note": "C4"}, "'where'"),
    ({"op": "add", "beside": "h3", "where": "column", "staff": "Z", "note": "C4", "figure": "4"}, "'staff'"),
    ({"op": "add", "beside": "h3", "where": "column", "note": "C4", "figure": "4"}, "'staff'"),
    ({"op": "add", "beside": "h3", "where": "after", "staff": "U", "note": "C4"}, "figure"),
    ({"op": "add", "beside": "h3", "where": "after", "staff": "U", "note": "C4", "figure": "5"}, "must be one of"),
    ({"op": "add", "beside": "h8", "where": "chord", "note": "C4"}, "unknown id"),
])
def test_refused_values(corr, word):
    with pytest.raises(C.CorrectionError) as e:
        C.to_edits(PROPOSED, IDS, corr)
    assert word in str(e.value)


def test_id_not_in_the_text():
    ids = {"h1": {"column": 7, "pentagrama": "U", "unit": 0, "head": 0, "line": 2}}
    with pytest.raises(C.CorrectionError, match="not in the text"):
        C.to_edits(PROPOSED, ids, {"op": "remove", "head": "h1"})
    ids = {"h1": {"column": 0, "pentagrama": "U", "unit": 0, "head": 3, "line": 2}}
    with pytest.raises(C.CorrectionError, match="not in the text"):
        C.to_edits(PROPOSED, ids, {"op": "remove", "head": "h1"})


def test_note_names_accepted():
    for n in ("#F4", "bbB3", "bB3", "nE4", "xF4", "C5", "A0"):
        assert C._note(n) == n


def test_proposed_text_that_does_not_parse():
    with pytest.raises(C.CorrectionError, match="does not parse"):
        C.to_edits("nonsense", IDS, {"op": "remove", "head": "h1"})


# ------------------------------------------------------------------------------------------------------- apply (edits)


def test_check_one_alone(edits_mod):
    edits, reason = C.check(PROPOSED, IDS, {"op": "place", "head": "h3", "to": "E5"})
    assert reason is None and edits[0]["op"] == "place"
    edits, reason = C.check(PROPOSED, IDS, {"op": "place", "head": "h3", "to": "nope"})
    assert edits is None and "letter and an octave" in reason


def test_apply_fixes(edits_mod):
    new, applied, refused = C.apply(PROPOSED, IDS, [{"op": "place", "head": "h3", "to": "E5", "why": "ledger"}])
    assert not refused and len(applied) == 1 and applied[0]["index"] == 0
    assert applied[0]["edits"][0]["to"] == "E5"
    assert S.compare(TRUTH, new).n_critical == 0


def test_apply_two_on_one_head_first_wins(edits_mod):
    new, applied, refused = C.apply(PROPOSED, IDS, [
        {"op": "place", "head": "h3", "to": "E5"}, {"op": "place", "head": "h3", "to": "F5"}])
    assert [a["index"] for a in applied] == [0]
    assert [r["index"] for r in refused] == [1] and "already corrected" in refused[0]["reason"]
    assert S.compare(TRUTH, new).n_critical == 0


def test_apply_refused_first_does_not_block_the_second(edits_mod):
    new, applied, refused = C.apply(PROPOSED, IDS, [
        {"op": "place", "head": "h3", "to": "junk"}, {"op": "place", "head": "H3", "to": "E5"}])
    assert [a["index"] for a in applied] == [1]
    assert [r["index"] for r in refused] == [0]


def test_apply_unknown_things_keep_the_correction(edits_mod):
    bad = [{"op": "shift", "head": "h1"}, {"op": "remove", "head": "h77"}, "x"]
    new, applied, refused = C.apply(PROPOSED, IDS, bad)
    assert new == PROPOSED and not applied
    assert [r["correction"] for r in refused] == bad and all(r["reason"] for r in refused)


def test_apply_nothing(edits_mod):
    assert C.apply(PROPOSED, IDS, []) == (PROPOSED, [], [])
    assert C.apply(PROPOSED, IDS, None) == (PROPOSED, [], [])


def test_figure_and_dots_go_in_two_calls(monkeypatch):
    """edits.apply refuses two edits of one unit, so the dots of "8." go first, alone; the rest after."""
    calls = []

    def apply(text, edits):
        calls.append([e["op"] for e in edits])
        units = [(e["column"], e["pentagrama"], e["unit"]) for e in edits if e["op"] in ("figure", "dots")]
        if len(units) != len(set(units)):
            raise _EditError("two edits of the same unit")
        return text + f"# call {len(calls)}\n"

    monkeypatch.setattr(C, "_load_edits", lambda: types.SimpleNamespace(apply=apply, EditError=_EditError))
    new, applied, refused = C.apply(PROPOSED, IDS, [
        {"op": "figure", "head": "h3", "to": "8."}, {"op": "place", "head": "h4", "to": "A5"}])
    assert not refused and len(applied) == 2
    assert calls[-2:] == [["dots"], ["figure", "place"]]
    # two corrections on one unit are still refused by edits.apply (here: the fake), the second is left out
    calls.clear()
    _, applied, refused = C.apply(PROPOSED, IDS, [{"op": "figure", "head": "h3", "to": "8"},
                                                  {"op": "figure", "head": "h3", "to": "16"}])
    assert [r["index"] for r in refused] == [1]


def test_apply_fallback_keeps_what_applies_together(monkeypatch):
    # a fake that refuses the joint apply of columns 0 and 1 together but each alone
    def apply(text, edits):
        if {e["column"] for e in edits} >= {0, 1}:
            raise _EditError("conflict")
        return _fake_apply(text, edits)

    monkeypatch.setattr(C, "_load_edits", lambda: types.SimpleNamespace(apply=apply, EditError=_EditError))
    corr = [{"op": "place", "head": "h1", "to": "D5"},   # column 0: kept
            {"op": "place", "head": "h3", "to": "E5"},   # column 1: conflicts with the kept one
            {"op": "place", "head": "h2", "to": "D3"}]   # column 0: still applies with the first
    new, applied, refused = C.apply(PROPOSED, IDS, corr)
    assert [a["index"] for a in applied] == [0, 2]
    assert [r["index"] for r in refused] == [1] and "together" in refused[0]["reason"]
    assert "U: D5:4 L: D3:4" in new


# --------------------------------------------------------------------------------------------------------------- score


def test_score_crop_fix_break_none(edits_mod):
    corr = [
        {"op": "place", "head": "h3", "to": "E5"},   # fixes the planted error
        {"op": "place", "head": "h1", "to": "D5"},   # breaks a right head
        {"op": "place", "head": "h3", "to": "F5"},   # still wrong: no change in the count
        {"op": "place", "head": "h9", "to": "F5"},   # refused
    ]
    r = S.score_crop(TRUTH, PROPOSED, IDS, corr)
    assert r["before"] > 0
    assert [c["effect"] for c in r["corrections"]] == ["fix", "break", "none", "refused"]
    assert "unknown id" in r["corrections"][3]["reason"]
    # together: the second on h3 is refused (same head), h1 breaks: the crop has the planted error fixed and one new one
    assert r["n_applied"] == 2 and r["n_refused"] == 2
    assert r["after"] == 2  # the fix removes 2 critical differences (missing + extra head), the break adds 2


def test_score_crop_numbers(edits_mod):
    only_fix = S.score_crop(TRUTH, PROPOSED, IDS, [{"op": "place", "head": "h3", "to": "E5"}])
    assert (only_fix["before"], only_fix["after"]) == (2, 0)
    assert only_fix["metrics_before"][S.ACCURACY] == 0 and only_fix["metrics_after"][S.ACCURACY] == 1
    assert only_fix["metrics_after"][S.NOTAS] == 1.0 and only_fix["metrics_before"][S.NOTAS] < 1.0
    only_break = S.score_crop(TRUTH, PROPOSED, IDS, [{"op": "place", "head": "h1", "to": "D5"}])
    assert (only_break["before"], only_break["after"]) == (2, 4)
    nothing = S.score_crop(TRUTH, PROPOSED, IDS, [])
    assert nothing["before"] == nothing["after"] == 2 and nothing["corrections"] == []
    assert nothing["new_text"] == PROPOSED


def test_score_crop_clean_reading_broken(edits_mod):
    r = S.score_crop(TRUTH, TRUTH, IDS, [{"op": "place", "head": "h3", "to": "F5"}])
    assert (r["before"], r["after"]) == (0, 2)
    assert r["corrections"][0]["effect"] == "break"


def test_score_crop_unreadable_proposed(edits_mod):
    r = S.score_crop(TRUTH, "garbage", IDS, [{"op": "place", "head": "h3", "to": "E5"}])
    assert r["before"] > 0 and r["corrections"][0]["effect"] == "refused"
    assert r["after"] == r["before"]


def test_score_set(edits_mod):
    fix = S.score_crop(TRUTH, PROPOSED, IDS, [{"op": "place", "head": "h3", "to": "E5"}])
    brk = S.score_crop(TRUTH, TRUTH, IDS, [{"op": "place", "head": "h1", "to": "D5"}])
    none = S.score_crop(TRUTH, PROPOSED, IDS, [])
    fix["usage"] = {"calls": 1, "seconds": 3.5, "tokens": {"input_tokens": 100, "output_tokens": 10}}
    none["usage"] = {"calls": 2, "seconds": 1.0, "tokens": {"input_tokens": 50, "output_tokens": 5}}
    s = S.score_set([fix, brk, none])
    assert s["crops"] == 3 and s["with_errors"] == 2 and s["fixed"] == 1 and s["broken_clean"] == 1
    assert s["by_effect"] == {"fix": 1, "break": 1, "none": 0, "refused": 0}
    assert (s["better"], s["worse"], s["same"]) == (1, 1, 1)
    assert s["critical_before"] == 4 and s["critical_after"] == 4
    assert s["calls"] == 3 and s["seconds"] == 4.5 and s["tokens"] == {"input_tokens": 150, "output_tokens": 15}
    assert s["metrics_before"][S.ACCURACY] == pytest.approx(1 / 3)  # only the clean crop is right before ...
    assert s["metrics_after"][S.ACCURACY] == pytest.approx(1 / 3)   # ... and only the fixed one after (the clean one is broken)
    only_fix = S.score_set([fix, none])
    assert only_fix["metrics_before"][S.ACCURACY] == 0 and only_fix["metrics_after"][S.ACCURACY] == 0.5
    assert s["kept"] is False  # one fix, one break
    md = S.markdown({"run": s})
    assert "planted errors fixed" in md and "run" in md and "0.000 -> 0.500" in S.markdown({"run": only_fix})
    import json
    json.dumps(s)  # no Comparison objects left


def test_usage_of():
    u = S._usage_of([{"usage": {"input_tokens": 3, "output_tokens": 1, "x": "y"}, "seconds": 2},
                     {"usage": {"input_tokens": 4}, "seconds": 1}, "junk"])
    assert u == {"calls": 2, "seconds": 3.0, "tokens": {"input_tokens": 7, "output_tokens": 1}}
    assert S._usage_of(None) == {"calls": 0, "seconds": 0.0, "tokens": {}}


def test_answer_corrections():
    assert S._answer_corrections(None) == []
    assert S._answer_corrections({"answer": None}) == []
    assert S._answer_corrections({"answer": {"corrections": [{"op": "remove", "head": "h1"}]}}) == [
        {"op": "remove", "head": "h1"}]
    assert S._answer_corrections({"answer": '{"corrections": []}'}) == []
    assert S._answer_corrections({"answer": {"corrections": "no"}}) == []


# ----------------------------------------------------------------------------------------- the real edits, all the ops


def test_real_edits_every_op():
    edits = pytest.importorskip("lab.granular.checks.edits")
    ann = TRUTH.replace("U: E5:4", "U: E5:4 L: C3:4")
    ids = {**IDS, "h5": {"column": 1, "pentagrama": "L", "unit": 0, "head": 0, "line": 3}}
    cases = [
        {"op": "place", "head": "h3", "to": "F5"},
        {"op": "sign", "head": "h3", "to": "#"},
        {"op": "figure", "head": "h3", "to": "8."},
        {"op": "remove", "head": "h5"},
        {"op": "add", "beside": "h3", "where": "chord", "note": "G5"},
        {"op": "add", "beside": "h4", "where": "column", "staff": "L", "note": "C3", "figure": "4"},
        {"op": "add", "beside": "h4", "where": "after", "staff": "U", "note": "A5", "figure": "4"},
    ]
    for c in cases:
        e, reason = C.check(ann, ids, c)
        assert reason is None, (c, reason)
        new, applied, refused = C.apply(ann, ids, [c])
        assert applied and not refused and new != ann, (c, refused)
    # all together on different heads and units, one joint apply (the figure + dots pair included)
    together = [cases[0], cases[3], {"op": "add", "beside": "h4", "where": "chord", "note": "B5"}, cases[5], cases[6],
                {"op": "figure", "head": "h1", "to": "8."}]
    new, applied, refused = C.apply(ann, ids, together)
    assert len(applied) == 6 and not refused, refused
    parse(new)
    assert "U: C5:8. L: C3:4" in new and "U: A5:4" in new and "U: G5,B5:4 L: C3:4" in new and "U: F5:4" in new


def test_add_after_snaps_to_the_only_column_of_the_other_hand():
    # L has heads in columns 0 and 2; a missed L note "after" h2 can only stand on the vertical line of column 1 (a U note): add-unit there
    text = "ann 1\nctx U=treble L=bass key=0\nU: C5:4 L: C3:4\nU: E5:4\nU: G5:4 L: G2:4\nbar\n"
    ids = {"h1": {"column": 0, "pentagrama": "U", "unit": 0, "head": 0, "line": 2},
           "h2": {"column": 0, "pentagrama": "L", "unit": 0, "head": 0, "line": 2}}
    assert C.to_edits(text, ids, {"op": "add", "beside": "h2", "where": "after", "staff": "L", "note": "E3", "figure": "4"}) == [
        {"op": "add-unit", "column": 1, "pentagrama": "L", "unit": "E3:4"}]
    # two columns between (PROPOSED: L only in column 0): a new column, as before
    assert C.to_edits(PROPOSED, IDS, {"op": "add", "beside": "h2", "where": "after", "staff": "L", "note": "E3", "figure": "4"}) == [
        {"op": "add-column", "before": 1, "text": "L: E3:4"}]
