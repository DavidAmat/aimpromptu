"""lab.granular.checks.measure: the counting logic (new / found / pinned / fix right / break) on hand cases."""

import random

import pytest

from lab.granular.checks import data
from lab.granular.checks import measure as M
from lab.granular.checks.plant import plant

T = """ann 1
ctx U=treble L=bass key=0
U: C5:4 up L: C3:4 up
U: E5,G5:4 up L: G2:4 up
U: C5:4 up L: C3:4 up
U: E5:4 up L: G2:4 up
bar
U: C5:4. dn L: C3,E3:4 up
U: E5:8 up
U: G5:2 up L: C3:2 up
bar
U: A4:4
"""
T2 = """ann 1
ctx U=treble L=bass key=0
U: C5:4 up L: C3:4 up
U: D5:4 up L: C3:4 up
U: E5:4 up L: C3:4 up
U: F5:4 up L: C3:4 up
bar
"""


def d(kind, compas, column=None, pentagrama=None, fix=None):
    return {"kind": kind, "compas": compas, "column": column, "pentagrama": pentagrama, "fix": fix, "why": "", "sure": False}


def kc(ds):
    return {(x["kind"], x["compas"]) for x in ds}


def planted(kind, seed, text=T):
    out = plant(text, kind, random.Random(seed))
    assert out is not None
    return out


def test_truth_has_one_known_doubt():
    # the truth T: the last compas has no closing bar; T2 is clean
    assert kc(M.run_doubts(T)[0]) == {("bar-last", 2)}
    assert M.run_doubts(T)[1] is None
    assert M.run_doubts(T2)[0] == []


def test_twice_is_found_and_pinned_and_its_fix_is_right():
    text, rec = planted("extra-note", 1)
    assert rec["variant"] == "twice" and rec["compas"] == 0 and rec["column"] == 1 and rec["pentagrama"] == "U"
    truth_d, plant_d = M.run_doubts(T)[0], M.run_doubts(text)[0]
    sc = M.score_case(truth_d, plant_d, rec)
    assert sc["found"] == {"same-head"}  # bar-last is old: not counted
    assert sc["pinned"] == {"same-head"}
    same = [x for x in plant_d if x["kind"] == "same-head"][0]
    assert M.fix_result(text, same["fix"], M.canon(T)) == "right"
    # the same fix applied on the truth (where it is a doubt that should not be) does not give the truth back
    assert M.fix_result(T, same["fix"], M.canon(T)) != "right" or M.fix_result(T, same["fix"], None) in ("refused", "same")


def test_lost_bar_moves_the_old_doubts():
    text, rec = planted("bar", 0)
    assert rec["variant"] == "lost" and rec["compas"] == 0
    truth_d, plant_d = M.run_doubts(T)[0], M.run_doubts(text)[0]
    bl = lambda ds: {x for x in kc(ds) if x[0] == "bar-last"}  # noqa: E731 (other kinds, e.g. compas-odd, may find the lost bar)
    assert bl(truth_d) == {("bar-last", 2)} and bl(plant_d) == {("bar-last", 1)}  # same doubt, one compas earlier
    sc = M.score_case(truth_d, plant_d, rec)
    assert "bar-last" not in sc["found"] and "bar-last" not in sc["pinned"]  # the old doubt, renumbered, is not new


def test_added_bar_zone_is_the_compas_and_the_next_one():
    text, rec = planted("bar", 1)
    assert rec["variant"] == "added" and rec["compas"] == 1
    truth_d, plant_d = M.run_doubts(T)[0], M.run_doubts(text)[0]
    sc = M.score_case(truth_d, plant_d, rec)
    assert kc(plant_d) >= {("hands-differ", 1), ("bar-last", 3)}
    assert "hands-differ" in sc["found"] and "bar-last" not in sc["found"]  # bar-last 3 is the old bar-last 2 moved up
    # a doubt two compases away is not found; one in k + 1 is
    assert M.score_case([], [d("x", 3)], rec)["found"] == set()
    assert M.score_case([], [d("x", 2)], rec)["found"] == {"x"}


def test_score_case_pinned_and_null_compas():
    rec = {"kind": "figure", "variant": "x", "compas": 1, "column": 4, "pentagrama": "U"}
    ds = [d("a", 1, 4, "U"), d("b", 1, 5, "U"), d("c", 1, 6, "U"), d("e", 1, 4, "L"), d("f", 1), d("g", None), d("h", 2, 4, "U")]
    sc = M.score_case([], ds, rec)
    assert sc["found"] == {"a", "b", "c", "e", "f", "g"}  # h is in another compas; g has no compas: anywhere
    assert sc["pinned"] == {"a", "b"}  # c: 2 columns away, e: other pentagrama, f and g: no address
    # new: the truth's doubt of the same kind and compas does not count, the same kind in another compas does
    assert M.score_case([d("a", 1)], [d("a", 1, 4, "U")], rec)["found"] == set()
    assert M.score_case([d("a", 0)], [d("a", 1, 4, "U")], rec)["found"] == {"a"}
    assert M.score_case([d("g", None)], [d("g", None)], rec)["found"] == set()
    # a record with no column or pentagrama (a bar, a clef ctx) pins whatever has the compas
    rec2 = {"kind": "clave", "variant": "ctx", "compas": 0, "column": None, "pentagrama": None}
    assert M.score_case([], [d("a", 0, 7, "L")], rec2) == {"found": {"a"}, "pinned": {"a"}}


def test_fix_results():
    truth_c = M.canon(T2)
    text, rec = planted("figure", 3, T2)
    assert M.fix_result(text, rec["fix"], truth_c) == "right"
    wrong = [{"op": "figure", "column": 0, "pentagrama": "U", "unit": 0, "to": 16}]
    assert M.fix_result(text, wrong, truth_c) == "wrong"
    assert M.fix_result(text, [{"op": "figure", "column": 99, "pentagrama": "U", "unit": 0, "to": 4}], truth_c) == "refused"
    # on a truth (truth canonical None): a fix that changes the canonical form is a break ("wrong"), one that does not is "same"
    assert M.fix_result(T2, [{"op": "figure", "column": 0, "pentagrama": "U", "unit": 0, "to": 8}], None) == "wrong"
    assert M.fix_result(T2, [{"op": "figure", "column": 0, "pentagrama": "U", "unit": 0, "to": 4}], None) == "same"


def test_doubts_crash_is_counted_not_hidden(monkeypatch):
    from lab.granular.checks import doubts as dmod

    def boom(ctx):
        raise KeyError("x")

    monkeypatch.setattr(dmod, "CHECKS", (boom,) + tuple(dmod.CHECKS[1:]))
    monkeypatch.setattr(M, "_CHECK_NAMES", {"boom"})
    ds, crash = M.run_doubts(T2)
    assert crash == {"check": "boom", "error": "KeyError: 'x'"}
    assert isinstance(ds, list)


def test_measure_smoke():
    if not (data.OUT_DIR / "planted-val.jsonl").exists():
        pytest.skip("no planted set")
    m = M.measure("val", limit=6, sure={"same-head"})
    assert m["crops"] == 6 and m["compases"] > 0
    assert set(m["false_alarm"]) >= {"same-head", "hands-differ"}
    allr = m["recall"]["planted"]["_all"]
    assert 0 <= allr["any"] <= 1 and allr["sure"] <= allr["any"] and allr["pinned_any"] <= allr["any"]
    md = M.report(m)
    assert "## 1. False alarms" in md and "FREQ-weighted" in md
