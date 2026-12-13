"""final5/choose.py and budget.py: the need of a crop from doubts, rule violations and detector scores; the choice by need; the budget's composition (hand-made data, no truth, no data of /mnt/ssd2)."""

from lab.granular.final5 import budget as B
from lab.granular.final5 import choose as C


def test_low_scores_and_rules():
    scene = {"heads": [{"id": "h1", "score": 0.4}, {"id": "h2", "score": 0.9}, {"id": "h3", "score": 0.2}],
             "grupos": [{"id": "g0", "members": [{"heads": ["h2"], "score": 0.55}, {"heads": ["h3"], "score": 0.3}]}]}
    boxes = {"heads": [{"id": "h1"}, {"id": "h2"}]}  # h3 is not in the reading
    low = C.low_scores(boxes, scene)
    assert sorted(w for w, _ in low) == ["g0 member h2", "head h1"]
    v = [{"rule": "rendering-position"}, {"rule": "grupo-too-tall"}]
    assert [x["rule"] for x in C.critical_rules(v)] == ["grupo-too-tall"]  # a drawing rule is no reading fault


def test_need(monkeypatch):
    monkeypatch.setattr(C, "find_doubts", lambda t: [{"sure": True, "column": 1, "kind": "overlap"}, {"sure": False, "column": 2, "kind": "x"}, {"sure": True, "column": None, "kind": "y"}])
    r = C.need("t", {"heads": [{"id": "h1"}] * 3}, {"heads": [{"id": "h1", "score": 0.45}], "grupos": []}, [{"rule": "zoom-beam-pair"}, {"rule": "rendering-order"}])
    assert r["doubts"] == ["overlap"] and r["rules"] == ["zoom-beam-pair"] and len(r["low"]) == 1
    assert r["facts"] == C.W_DOUBT + C.W_RULE + C.W_LOW + C.W_LOW2 and r["need"] > r["facts"] and "sure doubt" in r["reason"]
    monkeypatch.setattr(C, "find_doubts", lambda t: [])
    z = C.need("t", {"heads": [{"id": "h1"}]}, {"heads": [], "grupos": []}, [])
    assert z["facts"] == 0 and z["need"] == 0 and z["reason"] == "no need"  # size alone never makes a need


def test_choose():
    rows = {"a": {"need": 5.0, "facts": 5.0, "doubts": ["d", "d"]}, "b": {"need": 9.0, "facts": 9.0, "doubts": []}, "c": {"need": 0, "facts": 0, "doubts": []}, "d": {"need": 5.0, "facts": 5.0, "doubts": []}}
    assert C.choose(rows, 10) == ["b", "a", "d"]  # no need is never chosen; ties by id
    assert C.choose(rows, 2) == ["b", "a"]
    assert C.choose(rows, 10, max_calls=1.5 + 0.1) == ["b"]  # a (3 calls) does not fit, d (1.06) would not either after b
    assert C.choose(rows, 10, max_calls=2.3) == ["b", "d"]


def test_budget_compose(tmp_path):
    base = tmp_path / "run"
    for stage, txt in (("nochecker", "N"), ("final", "F")):
        (base / stage).mkdir(parents=True)
        for c in ("x", "y"):
            (base / stage / f"{c}.ann").write_text(txt + c)
    B.compose(base, {"y"}, tmp_path / "out", ["x", "y"])
    assert (tmp_path / "out" / "x.ann").read_text() == "Nx" and (tmp_path / "out" / "y.ann").read_text() == "Fy"
    st = {"per_crop": {"x": {"corrections": [{"kept_op": True, "place_refused": False, "sub_refused": False, "effect": "fix"}, {"kept_op": False, "place_refused": False, "sub_refused": False, "effect": "break"},
                                             {"kept_op": True, "place_refused": True, "sub_refused": False, "effect": "fix"}]}}}
    assert B.applied_effects(st)["x"] == {"fix": 1, "break": 0, "none": 0}
