"""The driver of pval once with the chain of round 2 (``lab/granular/pval7/``): the hard stop on calls, the write-once claims, the split name, the crops. CPU, no LLM call, no truth."""
import json

import pytest

from lab.granular.full import once, sets
from lab.granular.pval7 import REASON, budget as B, register_split, scene6, scene7, scenes5


@pytest.fixture
def tmp_count(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "COUNT", tmp_path / "calls-count.json")
    return tmp_path


def test_hard_stop_refuses_the_next_call(tmp_count):
    made = []
    ask = B.make_ask(3, real=lambda model, prompt, images, tag, log: made.append(tag) or {"ok": True, "text": "x"})
    for i in range(3):
        assert ask("sonnet", "p", [], f"t{i}", None)["ok"]
    with pytest.raises(B.BudgetExceeded):
        ask("sonnet", "p", [], "t3", None)
    assert made == ["t0", "t1", "t2"] and B.count() == 3  # the refused call never reached the CLI
    assert json.loads(B.COUNT.read_text())["tags"] == ["t0", "t1", "t2"]


def test_count_survives_a_new_asker(tmp_count):
    B.make_ask(5, real=lambda *a: {"ok": False})("sonnet", "p", [], "a", None)  # a failed call counts too
    ask2 = B.make_ask(2, real=lambda *a: {"ok": True})
    ask2("sonnet", "p", [], "b", None)
    with pytest.raises(B.BudgetExceeded):
        ask2("sonnet", "p", [], "c", None)


def test_audit_counts_the_log_by_tag(tmp_count):
    log = tmp_count / "calls.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in ({"tag": "pval7/sonnet-v2/a", "ok": True, "seconds": 2, "cost_usd": 0.1}, {"tag": "doubt/pval7/a/0", "ok": False, "seconds": 1},
                                                          {"tag": "f4-gval/x", "ok": True})))
    a = B.audit(log)
    assert a["logged"] == 2 and a["failed"] == 1 and a["call_seconds"] == 3.0


def test_once_guard_second_claim_needs_the_reason(tmp_path, monkeypatch):
    monkeypatch.setenv("AITU_FULL_ONCE", str(tmp_path / "once.json"))
    assert once.claim("pval", "read", REASON) == "first"
    with pytest.raises(once.OnceRefused):
        once.claim("pval", "read", "")
    assert once.claim("pval", "read", REASON) == "again"


def test_split_name_registered_in_process():
    from lab.granular.base4 import SCENE_SPLIT

    register_split()
    assert SCENE_SPLIT["pval"] == "pval"


def test_roots_are_under_pval7_and_never_the_shared_ones():
    for p in (scenes5(), scene6(), scene7()):
        assert "granular/pval7/" in str(p)


def test_pval_crops_are_243_and_none_is_a_granular_test_crop():
    p, g = set(sets.crops_of("pval")), set(sets.crops_of("gtest"))
    assert len(p) == 243 and not (p & g)


def test_bad_crops_in_pval_are_left_out_of_the_measure():
    from lab.granular.fix.crops.filter import bad_crops

    assert sorted(set(sets.crops_of("pval")) & bad_crops()) == ["liszt__rhapsodies_ii__p0057__l1__c1", "liszt__rhapsodies_ii__p0057__l1__c1-2"]


def test_a_crop_that_was_not_asked_goes_reader_to_samehead():
    from lab.granular.final5.stages import crop_texts
    from lab.granular.full.final import samehead

    text = "head: x\n"
    ct = crop_texts(text, {"heads": []}, None, {}, None)
    assert ct["stale"] == "no inputs" and ct["final-on"] == samehead(text)[0] and ct["checker"] == text
