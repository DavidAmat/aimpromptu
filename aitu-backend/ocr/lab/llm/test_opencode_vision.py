"""Tests of the OpenCode Go runner that need no network and no model call: the event parser, the command line, the refusal of other providers, the
configs, the usage meter (urlopen replaced), the budget, the environment."""

import json
from pathlib import Path

import pytest

from lab.llm import opencode_vision as ov

DATA = Path(__file__).parent / "testdata"


def test_parse_events_usage_and_text():
    p = ov.parse_events((DATA / "opencode_events_ok.jsonl").read_text().splitlines())
    assert p["text"] == "1: A3\n2: A3\n3: B3"
    assert p["usage"] == {"input_tokens": 1850, "cached_input_tokens": 300, "cache_write_input_tokens": 50, "output_tokens": 21,
                          "reasoning_output_tokens": 4}
    assert p["raw_tokens"]["input"] == 1500 and p["cost"] == pytest.approx(0.0012)
    assert p["steps"] == 1 and p["tool_items"] == 0 and p["errors"] == [] and not p["quota"] and p["session"] == "ses_test0001"


def test_parse_events_error_retry_and_garbage():
    p = ov.parse_events(["not json", "[1]", *(DATA / "opencode_events_error.jsonl").read_text().splitlines()])
    assert p["text"] == "" and p["usage"]["input_tokens"] == 0
    assert len(p["errors"]) == 2 and p["retries"] == 1 and p["quota"]


def test_parse_events_last_text_message_wins_and_tools_are_counted():
    ev = [{"type": "text", "part": {"messageID": "a", "text": "first"}},
          {"type": "tool_use", "part": {"messageID": "a", "tool": "read"}},
          {"type": "text", "part": {"messageID": "b", "text": "fi"}}, {"type": "text", "part": {"messageID": "b", "text": "nal"}},
          {"type": "step_finish", "part": {"tokens": {"input": 10, "output": 2, "reasoning": 0, "cache": {"read": 0, "write": 0}}}},
          {"type": "step_finish", "part": {"tokens": {"input": 5, "output": 1, "cache": {"read": 4}}, "cost": 0.5}}]
    p = ov.parse_events([json.dumps(e) for e in ev])
    assert p["text"] == "final" and p["tool_items"] == 1 and p["steps"] == 2
    assert p["usage"]["input_tokens"] == 19 and p["usage"]["cached_input_tokens"] == 4 and p["usage"]["output_tokens"] == 3


def test_parse_events_allowance_is_collected_but_is_not_a_quota_error():
    p = ov.parse_events([json.dumps({"type": "step_finish", "part": {"tokens": {"input": 1}, "meta": {"opencode": {"allowance": 0.01}}}})])
    assert p["allowance"] == [0.01] and not p["quota"]


def test_command_images_and_prompt_last():
    cmd = ov.build_command([Path("/a.png"), Path("/b.png")], "Reply with the word OK.", model="opencode-go/qwen3.8-flash", cuts="all")
    assert cmd[1:3] == ["run", "--standalone"] and cmd[0].endswith("opencode")
    for flag in ("--archived",):
        assert flag in cmd
    assert cmd[cmd.index("--format") + 1] == "json" and cmd[cmd.index("--agent") + 1] == "vision"
    assert cmd[cmd.index("-m") + 1] == "opencode-go/qwen3.8-flash"
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "-f"] == ["/a.png", "/b.png"]
    assert cmd[-2:] == ["--", "Reply with the word OK."]  # after "--" so that a prompt starting with "-" is not read as a flag


def test_command_variant_none_preset_and_limits():
    cmd = ov.build_command([], "x", model="opencode-go/glm-5.3-flash", effort="high", cuts="none")
    assert cmd[cmd.index("-m") + 1] == "opencode-go/glm-5.3-flash#high" and "--agent" not in cmd
    with pytest.raises(ValueError):
        ov.build_command([], "x", model="opencode-go/m#high", effort="low")
    with pytest.raises(ValueError):
        ov.build_command([], "x", model="opencode-go/m", cuts="nope")
    with pytest.raises(ValueError):
        ov.build_command([], "x" * (ov.MAX_PROMPT_CHARS + 1), model="opencode-go/m")


@pytest.mark.parametrize("model", ["deepseek/deepseek-flash", "opencode/big-pickle", "huggingface/x/y", "qwen3.8-flash", "opencode-go/", "opencode-go/a b",
                                   "opencode-go/a/b", "OPENCODE-GO/x", " opencode-go/x", "opencode-gox/y", "", None])
def test_refuses_models_that_are_not_go(model):
    with pytest.raises(ov.NotGoModel):
        ov.check_model(model)
    with pytest.raises(ov.NotGoModel):
        ov.build_command([], "x", model=model)


def test_call_refuses_before_any_process(monkeypatch, tmp_path):
    monkeypatch.setattr(ov.subprocess, "Popen", lambda *a, **k: pytest.fail("a process started"))
    monkeypatch.setattr(ov.subprocess, "run", lambda *a, **k: pytest.fail("a process started"))
    with pytest.raises(ov.NotGoModel):
        ov.call("x", model="deepseek/deepseek-flash", log=tmp_path / "c.jsonl")
    with pytest.raises(ov.NotGoModel):
        ov.call("x", model="deepseek/deepseek-flash", log=tmp_path / "c.jsonl", check=False)


def test_not_connected_is_refused(monkeypatch, tmp_path):
    class R:
        stdout = "deepseek/deepseek-flash\nhuggingface/a/b\n"

    monkeypatch.setattr(ov, "_connected", {})
    monkeypatch.setattr(ov.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(ov.subprocess, "Popen", lambda *a, **k: pytest.fail("a model call was made"))
    with pytest.raises(ov.NotConnected):
        ov.check_connected("opencode-go/qwen3.8-flash")
    with pytest.raises(ov.NotConnected):  # the second time from the cache, same answer
        ov.call("x", log=tmp_path / "c.jsonl")


def test_connected_when_listed(monkeypatch):
    class R:
        stdout = "opencode-go/glm-5.3\nopencode-go/qwen3.8-flash\n"

    monkeypatch.setattr(ov, "_connected", {})
    monkeypatch.setattr(ov.subprocess, "run", lambda *a, **k: R())
    ov.check_connected("opencode-go/qwen3.8-flash#high")
    with pytest.raises(ov.NotConnected):
        ov.check_connected("opencode-go/glm-5.3-flash")


def test_configs_are_valid_and_guard_the_provider():
    for name, path in ov.PRESETS.items():
        cfg = json.loads(path.read_text())
        pol = [(p["action"], p["resource"], p["effect"]) for p in cfg["policies"]]
        assert pol[:2] == [("provider.use", "*", "deny"), ("provider.use", "opencode-go", "allow")], name  # only Go survives, in every preset
        assert "model" not in cfg and "providers" not in cfg, name
    full = json.loads(ov.PRESETS["all"].read_text())
    a = full["agents"][ov.AGENT]
    assert a["permissions"][-1] == {"action": "*", "resource": "*", "effect": "deny"} and a["system"]
    assert full["default_agent"] == ov.AGENT and full["share"] == "disabled" and full["lsp"] is False and full["plugins"] == []
    perms = json.loads(ov.PRESETS["perms"].read_text())
    assert "system" not in perms["agents"][ov.AGENT] and perms["agents"][ov.AGENT]["permissions"] == a["permissions"]
    assert "agents" not in json.loads(ov.PRESETS["none"].read_text())


def test_clean_env_drops_other_keys_and_sets_config(monkeypatch):
    for k in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "HF_TOKEN", "ANTHROPIC_API_KEY", "SOME_TOKEN"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setenv("OPENCODE_API_KEY", "go-key")
    monkeypatch.setenv("KEEP_ME", "1")
    env = ov.clean_env("all")
    for k in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "HF_TOKEN", "ANTHROPIC_API_KEY", "SOME_TOKEN"):
        assert k not in env
    assert env["OPENCODE_API_KEY"] == "go-key" and env["KEEP_ME"] == "1"
    assert env["OPENCODE_CONFIG"] == str(ov.PRESETS["all"]) and env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert "OPENCODE_DISABLE_PROJECT_CONFIG" not in ov.clean_env("none") and ov.clean_env("none")["OPENCODE_CONFIG"] == str(ov.PRESETS["none"])


class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return json.dumps(self.body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_usage_meter_none_without_key(monkeypatch):
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    monkeypatch.setattr(ov.urllib.request, "urlopen", lambda *a, **k: pytest.fail("a request was made without a key"))
    assert ov.usage_meter() is None


def test_usage_meter_shape_and_key_in_header_only(monkeypatch):
    seen = {}
    body = {"usage": {"rolling": {"status": "ok", "percent": 30, "resetsAt": "2026-11-21T15:00:00.000Z"},
                      "weekly": {"status": "rate-limited", "percent": 100, "resetsAt": "2026-11-23T00:00:00.000Z"},
                      "monthly": {"status": "ok", "percent": 50, "resetsAt": "2026-12-01T00:00:00.000Z"}}}

    def fake(req, timeout=0):
        seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
        return _Resp(body)

    monkeypatch.setenv("OPENCODE_API_KEY", "go-key")
    monkeypatch.setattr(ov.urllib.request, "urlopen", fake)
    m = ov.usage_meter()
    assert seen == {"url": ov.USAGE_URL, "auth": "Bearer go-key"}
    assert m["rolling"]["percent"] == 30 and m["monthly"]["percent"] == 50
    assert m["primary"]["used_percent"] == 30 and m["primary"]["window_minutes"] == 300 and m["secondary"]["used_percent"] == 100
    assert "go-key" not in json.dumps(m)


def test_usage_meter_errors_do_not_leak_the_key(monkeypatch):
    import urllib.error

    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "forbidden", {}, None)

    monkeypatch.setenv("OPENCODE_API_KEY", "go-key")
    monkeypatch.setattr(ov.urllib.request, "urlopen", boom)
    assert ov.usage_meter()["error"] == "HTTP 403"
    monkeypatch.setattr(ov.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("slow go-key")))
    m = ov.usage_meter()
    assert m["error"] == "TimeoutError" and "go-key" not in json.dumps(m)


def test_call_end_to_end_with_a_fake_client(monkeypatch, tmp_path):
    img = tmp_path / "a.png"
    from PIL import Image

    Image.new("RGB", (10, 20)).save(img)
    seen = {}

    def fake_run(cmd, env, cwd, timeout):
        seen["cmd"], seen["cwd"] = cmd, cwd
        return 0, (DATA / "opencode_events_ok.jsonl").read_text(), ""

    monkeypatch.setattr(ov, "WORK_ROOT", tmp_path / "work")
    monkeypatch.setattr(ov, "_run", fake_run)
    monkeypatch.setattr(ov, "delete_session", lambda s, env, cwd: s == "ses_test0001")
    monkeypatch.setattr(ov, "usage_meter", lambda: {"primary": {"used_percent": 1}})
    log = tmp_path / "out" / "calls.jsonl"
    r = ov.call("PROMPT TEXT", [img], log=log, tag="t", check=False)
    assert r["ok"] and r["text"].startswith("1: A3") and r["usage"]["input_tokens"] == 1850 and r["rate_limits"] == {"primary": {"used_percent": 1}}
    rec = json.loads(log.read_text())
    assert rec["session_deleted"] and "PROMPT TEXT" not in json.dumps(rec["cmd"]) and rec["images"][0]["width"] == 10
    assert (log.parent / rec["events"]).is_file() and not seen["cwd"].exists()  # the working folder is gone


def test_run_many_budget(monkeypatch):
    seen = []
    monkeypatch.setattr(ov, "call", lambda **job: seen.append(job["tag"]) or {"ok": True, "text": job["tag"]})
    out = ov.run_many([{"tag": str(i)} for i in range(5)], max_parallel=3, budget=3)
    assert len(seen) == 3
    assert [o["text"] for o in out[:3]] == ["0", "1", "2"] and out[3:] == [None, None]


def test_run_many_failure_stop_and_refusals(monkeypatch):
    def fake(**job):
        if job["tag"] == "1":
            raise RuntimeError("boom")
        return {"ok": True, "text": job["tag"], "quota": job["tag"] == "3"}

    monkeypatch.setattr(ov, "call", fake)
    out = ov.run_many([{"tag": str(i)} for i in range(3)], budget=10)
    assert [o["ok"] for o in out] == [True, False, True] and "boom" in out[1]["error"]
    out = ov.run_many([{"tag": str(i)} for i in range(6)], max_parallel=1, budget=10, stop=lambda r: r.get("quota"))
    assert [o and o["text"] for o in out] == ["0", "", "2", "3", None, None]

    def refuse(**job):
        raise ov.NotGoModel("x")

    monkeypatch.setattr(ov, "call", refuse)
    with pytest.raises(ov.NotGoModel):
        ov.run_many([{"tag": "a"}])


def test_checks_budget_and_files():
    from lab.llm import opencode_checks as oc

    a, b = oc.jobs_a(ov.MODEL, Path("/x/calls.jsonl")), oc.jobs_b(ov.MODEL, Path("/x/calls.jsonl"))
    assert len(a) + len(b) <= 12 and [j["cuts"] for j in a] == ["none", "perms", "all"] and all(j["images"] == [] for j in a)
    assert sum(1 for j in b if j["images"]) == 3 and sum(1 for j in b if not j["images"]) == 3 and {j["prompt"] for j in b} == {oc.PIXEL_PROMPT}
    for j in b:
        assert all(Path(i).is_file() for i in j["images"]) or not Path("/mnt/ssd2").exists()
    for k, cid in oc.CROPS.items():  # the truth is the first three columns of the upper staff of the .ann
        assert (oc.ANN / f"{cid}.ann").is_file() and len(oc.TRUTH[k]) == 3
