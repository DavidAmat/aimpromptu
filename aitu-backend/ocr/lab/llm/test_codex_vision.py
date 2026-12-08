"""Tests of the Codex runner that need no network and no model call: the event parser, the command line, the budget, the environment."""

from pathlib import Path

import pytest

from lab.llm import codex_vision as cv

DATA = Path(__file__).parent / "testdata"


def test_parse_events_usage_and_text():
    p = cv.parse_events((DATA / "events_ok.jsonl").read_text().splitlines())
    assert p["text"].strip().startswith("1: A3")
    assert p["usage"]["input_tokens"] == 1632
    assert p["usage"]["cached_input_tokens"] == 0
    assert p["usage"]["output_tokens"] == 79
    assert p["usage"]["reasoning_output_tokens"] == 59
    assert p["turns"] == 1 and p["tool_items"] == 0 and p["errors"] == [] and not p["quota"]


def test_parse_events_quota_and_garbage():
    p = cv.parse_events(["not json", *(DATA / "events_quota.jsonl").read_text().splitlines()])
    assert p["text"] == "" and p["usage"] == {}
    assert p["quota"] and len(p["errors"]) == 2


def test_command_images_and_prompt_on_stdin():
    cmd = cv.build_command(True, [Path("/a.png"), Path("/b.png")], model="gpt-6.2-sol", effort="low", work=Path("/w"), cuts="none")
    assert cmd[:2] == ["codex", "exec"]
    for flag in ("--json", "--ephemeral", "--skip-git-repo-check"):
        assert flag in cmd
    assert cmd[cmd.index("-s") + 1] == "read-only" and cmd[cmd.index("-C") + 1] == "/w"
    assert cmd[cmd.index("-m") + 1] == "gpt-6.2-sol" and 'model_reasoning_effort="low"' in cmd
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "-i"] == ["/a.png", "/b.png"]
    assert cmd[-2:] == ["--", "-"]  # the prompt comes on stdin, after "--", so that the variadic -i does not eat it
    assert "--ignore-user-config" not in cmd


def test_command_all_cuts_and_schema():
    cmd = cv.build_command(True, [], model="gpt-6.2-sol", effort="low", work=Path("/w"), cuts="all", catalog=Path("/c.json"),
                           last=Path("/l.txt"), schema=Path("/s.json"))
    for flag in ("--ignore-user-config", "--ignore-rules"):
        assert flag in cmd
    assert "skills.include_instructions=false" in cmd and 'model_catalog_json="/c.json"' in cmd
    assert cmd[cmd.index("-o") + 1] == "/l.txt" and cmd[cmd.index("--output-schema") + 1] == "/s.json"
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "--disable"].count("apps") == 1


def test_command_unknown_cut_and_missing_catalog():
    with pytest.raises(ValueError):
        cv.build_command(True, [], model="m", effort="low", work=Path("/w"), cuts=["nope"])
    with pytest.raises(AssertionError):
        cv.build_command(True, [], model="m", effort="low", work=Path("/w"), cuts="all")


def test_clean_env_drops_api_keys(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("OPENAI_BASE_URL", "x")
    monkeypatch.setenv("CODEX_API_KEY", "x")
    monkeypatch.setenv("KEEP_ME", "1")
    env = cv.clean_env()
    assert "OPENAI_API_KEY" not in env and "OPENAI_BASE_URL" not in env and "CODEX_API_KEY" not in env
    assert env["KEEP_ME"] == "1"


def test_refuses_without_chatgpt_login(monkeypatch):
    class R:
        stdout, stderr = "Logged in using an API key", ""

    monkeypatch.setattr(cv, "_login_ok", None)
    monkeypatch.setattr(cv.subprocess, "run", lambda *a, **k: R())
    with pytest.raises(cv.NotChatGPT):
        cv.check_login()
    monkeypatch.setattr(cv, "_login_ok", None)


def test_run_many_budget(monkeypatch):
    seen = []
    monkeypatch.setattr(cv, "call", lambda **job: seen.append(job["tag"]) or {"ok": True, "text": job["tag"]})
    out = cv.run_many([{"tag": str(i)} for i in range(5)], max_parallel=3, budget=3)
    assert len(seen) == 3
    assert [o["text"] for o in out[:3]] == ["0", "1", "2"] and out[3:] == [None, None]


def test_run_many_a_failing_call_does_not_stop_the_others(monkeypatch):
    def fake(**job):
        if job["tag"] == "1":
            raise RuntimeError("boom")
        return {"ok": True, "text": job["tag"]}

    monkeypatch.setattr(cv, "call", fake)
    out = cv.run_many([{"tag": str(i)} for i in range(3)], budget=10)
    assert [o["ok"] for o in out] == [True, False, True] and "boom" in out[1]["error"]


def test_run_many_stop_callback(monkeypatch):
    monkeypatch.setattr(cv, "call", lambda **job: {"ok": True, "text": job["tag"], "quota": job["tag"] == "1"})
    out = cv.run_many([{"tag": str(i)} for i in range(5)], max_parallel=1, budget=10, stop=lambda r: r.get("quota"))
    assert [o and o["text"] for o in out] == ["0", "1", None, None, None]
