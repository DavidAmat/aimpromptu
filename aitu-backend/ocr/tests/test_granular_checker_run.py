"""The batch runner of the checker (lab/granular/checker/run.py), with a fake model: no model call is made here."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from lab.granular.checker import run

IDS = {"h1": [0, "U", 0, 0], "h2": [0, "U", 1, 0]}
GOOD = json.dumps({"corrections": [{"op": "remove", "head": "h1"}]})


def make_inputs(root: Path, crops: list[str], set_: str = "s", variant: str = "v1") -> None:
    for c in crops:
        d = root / "inputs" / set_ / variant / c
        d.mkdir(parents=True)
        (d / "prompt.txt").write_text(f"PROMPT {c}")
        (d / "images.json").write_text(json.dumps(["/x/a.png", "/x/b.png"]))
        (d / "ids.json").write_text(json.dumps(IDS))


class Fake:
    """A fake `ask`: texts[crop] = list of the texts returned by the successive calls for that crop."""

    def __init__(self, texts: dict[str, list[str]] | None = None, default: str = GOOD, delay: float = 0.0, extra: dict | None = None):
        self.texts, self.default, self.delay, self.extra = texts or {}, default, delay, extra or {}
        self.calls: list[tuple[str, str, str]] = []
        self.lock = threading.Lock()
        self.now = 0
        self.peak = 0

    def __call__(self, model, prompt, images, tag, log=None):
        crop = tag.split("/")[-1].split("#")[0]
        with self.lock:
            self.calls.append((model, tag, prompt))
            n = sum(1 for _, t, _ in self.calls if t.split("/")[-1].split("#")[0] == crop)
            self.now += 1
            self.peak = max(self.peak, self.now)
        time.sleep(self.delay)
        with self.lock:
            self.now -= 1
        seq = self.texts.get(crop)
        text = seq[min(n - 1, len(seq) - 1)] if seq else self.default
        return {"text": text, "seconds": 1.5, "usage": {"input_tokens": 10, "output_tokens": 5}, "ok": True, "error": None, **self.extra}


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(run.cv, "usage_meter", lambda *a, **k: {"primary": {"used_percent": 1}, "secondary": {"used_percent": 1}})


def go(root, model="sonnet", **kw):
    return run.run_set("s", model, "v1", root=root, say=lambda *a: None, **kw)


def test_answer_file_and_skip_of_answered(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a", "b"])
    fake = Fake()
    monkeypatch.setattr(run, "ask", fake)
    out = go(tmp_path)
    assert out["answered"] == 2 and len(fake.calls) == 2
    ans = json.loads(run.answer_path(tmp_path, "s", "sonnet", "v1", "a").read_text())
    assert ans["crop"] == "a" and ans["model"] == "sonnet" and ans["variant"] == "v1" and ans["repair"] is False
    assert ans["answer"] == {"corrections": [{"op": "remove", "head": "h1"}]} and ans["text"] == GOOD
    assert ans["calls"] == [{"seconds": 1.5, "usage": {"input_tokens": 10, "output_tokens": 5}, "ok": True}]
    again = go(tmp_path)  # a rerun skips what is answered
    assert again["skipped"] == 2 and again["calls"] == 0 and len(fake.calls) == 2


def test_unanswered_crop_is_run_again_and_limit_and_crops(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a", "b", "c"])
    fake = Fake({"a": ["no json at all", "still not json"]})
    monkeypatch.setattr(run, "ask", fake)
    go(tmp_path, crops=["a"])
    assert json.loads(run.answer_path(tmp_path, "s", "sonnet", "v1", "a").read_text())["answer"] is None
    assert len(fake.calls) == 2  # first call + one repair
    fake.texts = {}
    out = go(tmp_path, limit=2)  # a (answer null) is run again, then b; c waits
    assert out["answered"] == 2 and not run.answer_path(tmp_path, "s", "sonnet", "v1", "c").exists()


def test_repair_on_bad_json(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a"])
    fake = Fake({"a": ["I think it is fine.", f"```json\n{GOOD}\n```"]})
    monkeypatch.setattr(run, "ask", fake)
    go(tmp_path)
    ans = json.loads(run.answer_path(tmp_path, "s", "sonnet", "v1", "a").read_text())
    assert ans["repair"] is True and len(ans["calls"]) == 2 and ans["answer"]["corrections"][0]["head"] == "h1"
    first, second = fake.calls[0][2], fake.calls[1][2]
    assert first == "PROMPT a" and second.startswith("PROMPT a") and "I think it is fine." in second and "Your answer was not JSON" in second
    assert fake.calls[1][1].endswith("#repair")


def test_repair_on_unknown_id_and_never_more_than_one(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a", "b"])
    bad = json.dumps({"corrections": [{"op": "place", "head": "h9", "to": "C5"}, {"op": "add", "beside": "h8", "where": "chord", "note": "E5"}]})
    fake = Fake({"a": [bad, GOOD], "b": [bad, bad, GOOD]})
    monkeypatch.setattr(run, "ask", fake)
    go(tmp_path)
    a = json.loads(run.answer_path(tmp_path, "s", "sonnet", "v1", "a").read_text())
    assert a["repair"] and len(a["calls"]) == 2 and a["answer"]["corrections"][0]["head"] == "h1"
    assert "These ids do not exist: h9, h8" in [c for c in fake.calls if c[1].endswith("a#repair")][0][2]
    b = json.loads(run.answer_path(tmp_path, "s", "sonnet", "v1", "b").read_text())
    assert len(b["calls"]) == 2 and b["repair"]  # one repair only, never a third call
    assert b["answer"]["corrections"][0]["head"] == "h9"  # still parsed JSON: kept, corrections.apply refuses the unknown ids
    assert len([c for c in fake.calls if c[1].split("/")[-1].startswith("b")]) == 2


def test_no_repair_on_good_answers(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a", "b"])
    fake = Fake({"a": ['{"corrections": []}'], "b": [json.dumps({"corrections": [{"op": "add", "beside": "h2", "where": "chord", "note": "E5"}]})]})
    monkeypatch.setattr(run, "ask", fake)
    out = go(tmp_path)
    assert len(fake.calls) == 2 and all(not r["repair"] for r in out["results"])


def test_problem_cases():
    assert run.problem(None, IDS).startswith("Your answer was not JSON")
    assert "corrections" in run.problem({"x": 1}, IDS)
    assert "corrections" in run.problem({"corrections": ["h1"]}, IDS)
    assert run.problem({"corrections": []}, IDS) == ""
    assert run.problem({"corrections": [{"op": "remove", "head": "h2"}]}, IDS) == ""


def test_cap_of_three_calls(tmp_path, monkeypatch):
    make_inputs(tmp_path, [f"c{i}" for i in range(12)])
    fake = Fake(delay=0.05)
    monkeypatch.setattr(run, "ask", fake)
    go(tmp_path, jobs=10)  # asked for 10: capped at 3
    assert fake.peak == 3 and len(fake.calls) == 12
    make_inputs(tmp_path, ["d0", "d1", "d2", "d3"], variant="v2")
    fake2 = Fake(delay=0.05)
    monkeypatch.setattr(run, "ask", fake2)
    run.run_set("s", "sonnet", "v2", jobs=1, root=tmp_path, say=lambda *a: None)
    assert fake2.peak == 1


def test_sol_stop_no_new_call_starts(tmp_path, monkeypatch, quiet):
    make_inputs(tmp_path, [f"c{i}" for i in range(6)])
    over = {"rate_limits": {"primary": {"used_percent": 61}, "secondary": {"used_percent": 3}}}
    fake = Fake(extra=over)
    monkeypatch.setattr(run, "ask", fake)
    out = go(tmp_path, model="sol", jobs=1)
    assert len(fake.calls) == 1 and out["not_started"] == 5 and out["answered"] == 1  # the first call said stop
    # the repair call of the crop that said stop does not start either
    make_inputs(tmp_path, ["r0"], variant="v3")
    fake = Fake({"r0": ["not json", GOOD]}, extra=over)
    monkeypatch.setattr(run, "ask", fake)
    out = run.run_set("s", "sol", "v3", jobs=1, root=tmp_path, say=lambda *a: None)
    assert len(fake.calls) == 1
    assert json.loads(run.answer_path(tmp_path, "s", "sol", "v3", "r0").read_text())["repair"] is False


def test_sol_quota_flag_stops_and_sonnet_is_not_stopped_by_the_meter(tmp_path, monkeypatch, quiet):
    make_inputs(tmp_path, [f"c{i}" for i in range(4)])
    fake = Fake(extra={"quota": True})
    monkeypatch.setattr(run, "ask", fake)
    out = go(tmp_path, model="sol", jobs=1)
    assert len(fake.calls) == 1 and out["not_started"] == 3
    make_inputs(tmp_path, [f"c{i}" for i in range(4)], variant="v4")
    fake = Fake(extra={"rate_limits": {"primary": {"used_percent": 99}, "secondary": {"used_percent": 99}}})
    monkeypatch.setattr(run, "ask", fake)
    out = run.run_set("s", "sonnet", "v4", jobs=1, root=tmp_path, say=lambda *a: None)
    assert len(fake.calls) == 4 and out["not_started"] == 0


def test_sol_does_not_start_when_the_meter_is_over(tmp_path, monkeypatch):
    make_inputs(tmp_path, ["a"])
    monkeypatch.setattr(run.cv, "usage_meter", lambda *a, **k: {"primary": {"used_percent": 70}, "secondary": {"used_percent": 1}})
    fake = Fake()
    monkeypatch.setattr(run, "ask", fake)
    with pytest.raises(SystemExit):
        go(tmp_path, model="sol")
    assert fake.calls == []


def test_totals_and_meter(tmp_path, monkeypatch, quiet):
    make_inputs(tmp_path, ["a", "b"])
    monkeypatch.setattr(run, "ask", Fake())
    out = go(tmp_path, model="sol")
    assert out["calls"] == 2 and out["usage"] == {"input_tokens": 20, "output_tokens": 10} and out["seconds"] == 3.0
    assert out["meter_before"]["primary"]["used_percent"] == 1 and out["meter_after"] is not None


def test_sonnet_command_and_prompt():
    cmd = run.sonnet_command(["/d1", "/d2"])
    assert cmd[:2] == ["claude", "-p"] and cmd[cmd.index("--model") + 1] == "claude-sonnet-5-5"
    assert cmd[cmd.index("--tools") + 1] == "Read" and cmd[cmd.index("--output-format") + 1] == "json"
    assert cmd[-3:] == ["--add-dir", "/d1", "/d2"] and "--safe-mode" in cmd
    p = run.with_image_list("Q", [Path("/d1/a.png"), Path("/d2/b.png")])
    assert p.startswith("First look at these images with the Read tool, in this order:\n1. /d1/a.png\n2. /d2/b.png\n\nQ")
    env = run.sonnet_env()
    assert not any(k.startswith(("ANTHROPIC_", "CLAUDE_")) or k == "CLAUDECODE" for k in env)
