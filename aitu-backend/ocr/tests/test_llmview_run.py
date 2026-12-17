"""`lab.llmview.run` with a FAKE model (codex_vision.run_many replaced): the answers are converted, one repair call is made for a bad answer, the folder is scorable
by `lab.llm.trials_score`. No model is called."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lab.llmview import inputs as I
from lab.llmview import run as R

CROPS = ["beethoven__piano-compositions-i__p0095__l1__c8", "beethoven__piano_compositions_ii__p0046__l4__c2"]
pytestmark = pytest.mark.skipif(not I.DETS_DIR.is_dir() or not I.E00C_ANN["dev"].is_dir(), reason="the OCR runs folder is not mounted")


def fake_run_many(answer_of, log_calls):
    def run_many(jobs, max_parallel=1, budget=50, stop=None):
        out = []
        for j in jobs[:budget]:
            log_calls.append(j["tag"])
            out.append({"ok": True, "text": answer_of(j), "quota": False, "rate_limits": None})
        return out + [None] * (len(jobs) - len(out))

    return run_many


@pytest.mark.parametrize("variant", ["B16", "C16", "D16"])
def test_run_with_fake_model(tmp_path, monkeypatch, variant):
    pytest.importorskip("lab.llmview.view")
    from lab.llm import codex_vision
    from lab.llmview.view import to_view

    calls: list[str] = []
    e00c = {c: I.e00c_text(c, "dev") for c in CROPS}

    def answer(job):
        cid = job["tag"].split(":")[1]
        if job["tag"].endswith(":repair"):
            return {"B": e00c[cid], "C": to_view(e00c[cid]), "D": "ok"}[variant[0]]
        if cid == CROPS[1]:
            return "this is not valid at all ((("  # fails every form: one repair call
        return {"B": e00c[cid], "C": to_view(e00c[cid]), "D": "ok"}[variant[0]]

    monkeypatch.setattr(codex_vision, "run_many", fake_run_many(answer, calls))
    s = R.run_variant(variant, CROPS, tmp_path / variant, 10, "dev", None, None, None)
    assert s["calls"] == 3 and s["repair_calls"] == 1 and s["still_invalid"] == [] and not s["stopped"], s
    assert calls == [f"{variant}:{CROPS[0]}", f"{variant}:{CROPS[1]}", f"{variant}:{CROPS[1]}:repair"]
    for c in CROPS:
        ann = (tmp_path / variant / f"{c}.ann").read_text()
        assert ann.startswith("ann 1\n") and ann.splitlines()[1] == I.e00c_text(c, "dev").splitlines()[1]
        assert (tmp_path / variant / "_raw" / f"{c}.txt").is_file() and (tmp_path / variant / "_first" / f"{c}.ann").is_file()
    first = (tmp_path / variant / "_first" / f"{CROPS[1]}.ann").read_text()  # the first answer was bad: B keeps its text, C/D have no converted annotation
    assert first == ("this is not valid at all (((\n" if variant[0] == "B" else "")
    # a rerun skips the crops that are done
    calls.clear()
    s2 = R.run_variant(variant, CROPS, tmp_path / variant, 10, "dev", None, None, None)
    assert calls == [] and s2["crops"] == 0
    # trials_score reads the folder
    from lab.llm import trials_score as TS

    ev = TS.evaluate(tmp_path / variant, CROPS)
    assert set(ev["comps"]) == set(CROPS)


def test_repair_prompt_forms():
    for k, word in (("B", "annotation"), ("C", "view"), ("D", "list of edits")):
        p = R.repair_prompt(k, "PROMPT", ["line 3: error x"], "bad")
        assert p.startswith("PROMPT") and f"not a valid {word}" in p and "line 3: error x" in p and "bad" in p


def test_convert_edit_errors():
    pytest.importorskip("lab.llmview.edits")
    inp = {"row": {"ctx": "ctx U=treble L=bass key=0"}, "geo": None, "bar_kinds": [], "base_view": "U: C4:4\nbar\n"}
    ann, errs = R.convert("D", "9 -", inp)
    assert ann == "" and errs and "edit" in errs[0]
    ann, errs = R.convert("D", "ok", inp)
    assert ann.startswith("ann 1") and not errs


def _c1_crop():
    lst = I.LLMVIEW / "dev60.txt"
    if not lst.is_file():
        pytest.skip("no dev60 list")
    c1 = [c for c in I.read_list(lst) if c.endswith("__c1")]
    if not c1:
        pytest.skip("no c1 crop")
    return c1[0]


@pytest.mark.parametrize("do_post", [True, False])
def test_run_post(tmp_path, monkeypatch, do_post):
    """The answers go through `post` (the line start marks are added) and the converted answer is kept in `_pre`; `do_post=False` writes it as it is."""
    from lab.llm import codex_vision

    cid = _c1_crop()
    e00c = I.e00c_text(cid, "dev")
    lines = [l for l in e00c.splitlines() if not l.startswith(("clef ", "key "))]
    answer = "\n".join(lines) + "\n"  # a reading without the clef and key marks
    monkeypatch.setattr(codex_vision, "run_many", fake_run_many(lambda j: answer, []))
    s = R.run_variant("B16", [cid], tmp_path / "o", 10, "dev", None, None, None, do_post=do_post)
    assert not s["still_invalid"]
    final = (tmp_path / "o" / f"{cid}.ann").read_text()
    if do_post:
        assert (tmp_path / "o" / "_pre" / f"{cid}.ann").read_text() == answer
        assert final != answer and "clef U" in final
    else:
        assert final == answer and not (tmp_path / "o" / "_pre").exists()
