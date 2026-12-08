"""Send one prompt and some images to a fixed OpenCode Go model through the OpenCode CLI (`opencode run`), get the final text back.
Same interface as `codex_vision` (call, run_many, usage_meter, one line per call in `calls.jsonl`).

    PYTHONPATH=ocr python -m lab.llm.opencode_vision --prompt-file F --image A --image B [--model opencode-go/qwen3.8-flash] --log calls.jsonl
    PYTHONPATH=ocr python -m lab.llm.opencode_vision --meter     # the Go usage percentages (no model call; needs OPENCODE_API_KEY)
    PYTHONPATH=ocr python -m lab.llm.opencode_vision --check     # is the model listed once the Go account is connected? (no model call)

Only models of the OpenCode Go subscription are allowed: the model id must start with ``opencode-go/`` (anything else is refused before a process
starts), and the config also denies every provider but ``opencode-go`` (a policy), so the stored DeepSeek key (API billing) cannot be reached.
Each call runs in a new empty working folder, through a private server (``--standalone``: it inherits the environment, the shared background
service would not), with a custom agent that has every tool denied and a one-line system prompt, no project instructions, no sharing, an archived
session that is deleted afterwards. The raw ``--format json`` events of each call go to ``<log dir>/_events/``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lab.llm.codex_vision import image_info  # plain PIL helper, no codex process involved

HERE = Path(__file__).parent
OPENCODE = os.environ.get("OPENCODE_BIN", "/home/david/.opencode/bin/opencode")  # not on the PATH of a non-login shell
MODEL = "opencode-go/qwen3.8-flash"
EFFORT = ""  # no variant: the model as it is (a value is appended as "#<variant>")
WORK_ROOT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm-opencode/_work")
USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
AGENT = "vision"
MAX_PROMPT_CHARS = 100_000  # the prompt is one argument of the command line (Linux: 128 KiB per argument)

# Each preset is a config file under lab/llm/ (passed through OPENCODE_CONFIG; the user's global config is not edited, it only loads first).
#   none   the client as it is (agent `build`, every tool, its own system prompt, project files looked up) + only the provider guard
#   perms  agent `vision` with every tool denied, the provider's own system prompt
#   all    + one-line system prompt, no snapshots / lsp / formatter / mcp / plugins / websearch / automations / warming / sharing (default)
PRESETS = {"none": HERE / "opencode_config_none.json", "perms": HERE / "opencode_config_perms.json", "all": HERE / "opencode_config.json"}
# environment switches that remove client context (only for the presets that cut): CLAUDE.md fallback, project config, file watcher, updates
CUT_ENV = {"OPENCODE_DISABLE_PROJECT_CONFIG": "1", "OPENCODE_DISABLE_CLAUDE_CODE": "1", "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1",
           "OPENCODE_DISABLE_FILEWATCHER": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1"}
GO_ID = re.compile(r"^opencode-go/[A-Za-z0-9._-]+(#[A-Za-z0-9._-]+)?$")

lock = threading.Lock()
_connected: dict[str, bool] = {}


class BudgetUsed(Exception):
    """The call budget of ``run_many`` is used up."""


class NotGoModel(Exception):
    """The model id does not start with ``opencode-go/``: no other provider (API billing) is allowed here."""


class NotConnected(Exception):
    """The OpenCode Go account is not connected (the model is not in ``opencode models``)."""


def check_model(model: str) -> str:
    """The model id if it is an OpenCode Go one (``opencode-go/<id>[#variant]``), else NotGoModel."""
    if not isinstance(model, str) or not GO_ID.match(model):
        raise NotGoModel(f"model {model!r}: only 'opencode-go/<model>' is allowed (no API-billing provider)")
    return model


def clean_env(cuts: str = "all", extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for the client: no API key of any other provider (only OPENCODE_API_KEY stays), the config of the preset, the cut switches."""
    keep = {"OPENCODE_API_KEY"}
    bad = re.compile(r"(_API_KEY|_TOKEN|_SECRET|_PASSWORD)$|^(HF_|HUGGING|DEEPSEEK|OPENAI|ANTHROPIC|CODEX_API|AZURE_OPENAI)", re.I)
    env = {k: v for k, v in os.environ.items() if k in keep or not bad.search(k)}
    env["OPENCODE_CONFIG"] = str(PRESETS[cuts])
    if cuts != "none":
        env.update(CUT_ENV)
    env.update(extra or {})
    return env


def check_connected(model: str = MODEL, cuts: str = "all") -> None:
    """Refuse unless the model is listed by ``opencode models`` under the guard config (which only lets ``opencode-go`` through). No model call."""
    check_model(model)
    key = f"{model.split('#')[0]}|{cuts}"
    with lock:
        ok = _connected.get(key)
    if ok is None:
        r = subprocess.run([OPENCODE, "models", "--standalone"], capture_output=True, text=True, env=clean_env(cuts), stdin=subprocess.DEVNULL,
                           cwd=tempfile.gettempdir(), timeout=120)
        listed = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        ok = model.split("#")[0] in listed
        with lock:
            _connected[key] = ok
        if not ok:
            go = [m for m in listed if m.startswith("opencode-go/")]
            raise NotConnected(f"{model} is not listed by `opencode models` (opencode-go models seen: {len(go)}): connect OpenCode Go with /connect")
    elif not ok:
        raise NotConnected(f"{model} is not listed by `opencode models`")


def build_command(images: list[Path], prompt: str, *, model: str, effort: str = "", title: str = "lab", cuts: str = "all") -> list[str]:
    """The ``opencode run`` command line (the prompt is the last argument, after ``--``; the images are repeated ``-f``)."""
    check_model(model)
    if cuts not in PRESETS:
        raise ValueError(f"unknown cut preset {cuts!r}")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError(f"prompt of {len(prompt)} characters is too long for a command-line argument")
    if effort and "#" in model:
        raise ValueError("the model id already has a #variant")
    m = f"{model}#{effort}" if effort else model
    cmd = [OPENCODE, "run", "--standalone", "--format", "json", "--archived", "--title", title, "-m", m]
    if cuts != "none":
        cmd += ["--agent", AGENT]
    for im in images:
        cmd += ["-f", str(im)]
    return cmd + ["--", prompt]


def _find_numbers(o, key: str, out: list) -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                out.append(v)
            else:
                _find_numbers(v, key, out)
    elif isinstance(o, list):
        for v in o:
            _find_numbers(v, key, out)


def parse_events(lines: list[str]) -> dict:
    """Text, usage and errors from the ``--format json`` events of one call (``opencode run``, v2).

    Events (from the client source, one JSON object per line, all with type, timestamp, sessionID): ``step_start``; ``text`` (.part.text, the text of one
    assistant text block, emitted when it ends); ``reasoning`` (only with --thinking); ``tool_use`` (.part.tool; must not happen: every tool is denied);
    ``step_finish`` (.part.reason, .part.cost, .part.tokens = {input, output, reasoning, cache: {read, write}}); ``retry`` (.attempt, .error);
    ``error`` (.error.message); ``background_wait``. ``usage`` is summed over the steps, in the key names of `codex_vision`: input_tokens is the whole
    prompt (input + cache read + cache write), cached_input_tokens = cache read, output_tokens and reasoning_output_tokens as reported (ASSUMED
    disjoint). ``allowance`` collects any ``allowance`` value found in the events (Go says it reports what each request counted; not seen in the source).
    """
    by_msg: dict[str, list[str]] = {}
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "cache_write_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0}
    raw_tokens = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    errors: list[str] = []
    allowance: list = []
    cost = 0.0
    tools = steps = retries = 0
    session = ""
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        t = ev.get("type")
        session = session or ev.get("sessionID") or ""
        _find_numbers(ev, "allowance", allowance)
        part = ev.get("part") or {}
        if t == "text":
            by_msg.setdefault(part.get("messageID", ""), []).append(part.get("text", ""))
        elif t == "tool_use":
            tools += 1
        elif t == "step_finish":
            steps += 1
            tk = part.get("tokens") or {}
            cache = tk.get("cache") or {}
            i, o, r, cr, cw = (int(tk.get("input") or 0), int(tk.get("output") or 0), int(tk.get("reasoning") or 0),
                               int(cache.get("read") or 0), int(cache.get("write") or 0))
            for k, v in zip(raw_tokens, (i, o, r, cr, cw)):
                raw_tokens[k] += v
            usage["input_tokens"] += i + cr + cw
            usage["cached_input_tokens"] += cr
            usage["cache_write_input_tokens"] += cw
            usage["output_tokens"] += o
            usage["reasoning_output_tokens"] += r
            cost += float(part.get("cost") or 0)
        elif t == "retry":
            retries += 1
            errors.append("retry: " + str((ev.get("error") or {}).get("message", ev.get("error"))))
        elif t == "error":
            e = ev.get("error")
            errors.append(str(e.get("message", e) if isinstance(e, dict) else e))
    raw = "\n".join(lines).lower()
    quota = any(w in raw for w in ("usage limit", "rate limit", "rate-limited", "quota", "too many requests", "limit reached", "allowance"))
    quota = quota and bool(errors)  # "allowance" may also be a normal field: it counts only with an error
    msgs = [m for m, texts in by_msg.items() if "".join(texts).strip()]
    text = "".join(by_msg[msgs[-1]]) if msgs else ""
    return {"text": text, "usage": usage, "raw_tokens": raw_tokens, "cost": cost, "errors": errors, "tool_items": tools, "steps": steps, "retries": retries,
            "quota": quota, "allowance": allowance, "session": session}


def usage_meter(timeout: float = 20, key: str | None = None) -> dict | None:
    """The OpenCode Go usage now (``GET /inference/go/v1/usage``; no model call, no tokens). None without OPENCODE_API_KEY (the key is never logged).

    Returns {"rolling": {status, percent, resets_at}, "weekly": ..., "monthly": ..., "primary": {...}, "secondary": {...}, "at": epoch} where primary /
    secondary are rolling (5 hours) / weekly in the shape of `codex_vision.usage_meter` ({used_percent, window_minutes, resets_at}) so that the code that
    reads that one (`trials.result_stop`) reads this one; {"error": "HTTP 401", "at": ...} when the endpoint refuses or fails.
    """
    key = key or os.environ.get("OPENCODE_API_KEY")
    if not key:
        return None
    req = urllib.request.Request(USAGE_URL, headers={"Authorization": f"Bearer {key}", "User-Agent": "lab-llm-opencode/1.0", "Accept": "application/json"})
    at = round(time.time())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}", "at": at}
    except Exception as e:  # the message of a URLError holds no header, but only the class is kept anyway
        return {"error": type(e).__name__, "at": at}
    u = data.get("usage") or {}
    out: dict = {"at": at}
    for name, minutes in (("rolling", 300), ("weekly", 10080), ("monthly", None)):
        w = u.get(name)
        if isinstance(w, dict):
            out[name] = {"status": w.get("status"), "percent": w.get("percent"), "resets_at": w.get("resetsAt")}
    conv = lambda n, m: None if n not in out else {"used_percent": 100 if out[n].get("status") == "rate-limited" else out[n].get("percent"),
                                                  "window_minutes": m, "resets_at": out[n].get("resets_at")}
    out["primary"], out["secondary"] = conv("rolling", 300), conv("weekly", 10080)
    return out


def _work_root() -> Path:
    root = WORK_ROOT if WORK_ROOT.parent.exists() else Path(tempfile.gettempdir())
    root.mkdir(parents=True, exist_ok=True)
    return root


def _run(cmd: list[str], env: dict, cwd: Path, timeout: int) -> tuple[int, str, str]:
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd, env=env, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)  # the private server dies with the client
        out, err = p.communicate()
        return -9, out or "", "timeout"


def delete_session(session: str, env: dict, cwd: Path) -> bool:
    """Delete one session (the images of the call are stored in it); only an id of the shape ``ses_...`` is passed on."""
    if not re.fullmatch(r"ses_[A-Za-z0-9]+", session or ""):
        return False
    try:
        r = subprocess.run([OPENCODE, "session", "delete", "--standalone", session], capture_output=True, text=True, env=env, cwd=cwd,
                           stdin=subprocess.DEVNULL, timeout=60)
        return r.returncode == 0
    except Exception:
        return False


def call(prompt: str, images: list[Path] | None = None, *, model: str = MODEL, effort: str = EFFORT, log: Path, tag: str = "",
         schema: Path | None = None, timeout: int = 420, cuts: str = "all", meter: bool = True, keep_session: bool = False, check: bool = True) -> dict:
    """One ``opencode run`` call. Returns text (final message), seconds, rc, model, effort, usage, images, ok, quota, rate_limits; appends a line to ``log``."""
    check_model(model)
    if schema is not None:
        raise ValueError("opencode_vision has no output-schema option")
    if check:
        check_connected(model, cuts)
    images = [Path(i) for i in (images or [])]
    for i in images:
        if not i.is_file():
            raise FileNotFoundError(i)
    log = Path(log)
    ev_dir = log.parent / "_events"
    ev_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="w", dir=_work_root()))
    cid = f"{time.strftime('%H%M%S')}_{re.sub(r'[^A-Za-z0-9._-]', '_', tag)[:60]}_{work.name}"
    cmd = build_command(images, prompt, model=model, effort=effort, title=f"lab {work.name}", cuts=cuts)
    env = clean_env(cuts)
    t0 = time.time()
    rc, out, err = _run(cmd, env, work, timeout)
    secs = time.time() - t0
    (ev_dir / f"{cid}.jsonl").write_text(out)
    (ev_dir / f"{cid}.err").write_text(err)
    parsed = parse_events(out.splitlines())
    deleted = False if keep_session else delete_session(parsed["session"], env, work)
    shutil.rmtree(work, ignore_errors=True)
    text = parsed["text"]
    safe_cmd = [c if c != prompt else f"<prompt, {len(prompt)} chars>" for c in cmd]
    from lab.llm.go_cost import cost_usd  # OpenCode reports 0 for a subscription model: the dollars come from the tokens and the public prices

    cusd = round(cost_usd(model, parsed["raw_tokens"]), 6)
    rec = {"tag": tag, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(secs, 2), "rc": rc, "model": model, "effort": effort,
           "cuts": cuts, "usage": parsed["usage"], "raw_tokens": parsed["raw_tokens"], "cost": parsed["cost"], "cost_usd": cusd, "allowance": parsed["allowance"],
           "images": [image_info(i) for i in images], "prompt_chars": len(prompt),
           "ok": rc == 0 and bool(text.strip()) and not parsed["errors"] and parsed["tool_items"] == 0, "quota": parsed["quota"],
           "errors": parsed["errors"][:3], "tool_items": parsed["tool_items"], "steps": parsed["steps"], "retries": parsed["retries"],
           "session_deleted": deleted, "events": f"_events/{cid}.jsonl", "cmd": safe_cmd}
    if meter:
        try:
            rec["rate_limits"] = usage_meter()
        except Exception as e:  # the meter is a help, never a reason to lose a call
            rec["rate_limits"] = {"error": type(e).__name__}
    with lock, open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return {"text": text, "seconds": rec["seconds"], "rc": rc, "model": model, "effort": effort, "usage": parsed["usage"], "images": rec["images"],
            "ok": rec["ok"], "quota": parsed["quota"], "rate_limits": rec.get("rate_limits"), "cost_usd": cusd, "errors": parsed["errors"][:3]}


def run_many(jobs: list[dict], max_parallel: int = 3, budget: int = 50, stop=None) -> list[dict | None]:
    """Run ``call(**job)`` for every job, at most ``max_parallel`` (cap 3) at once and at most ``budget`` calls; the jobs over the budget
    give None (nothing is run for them). Results are in the order of ``jobs``. A call that raises gives {"ok": False, "error": ...}, except a
    model that is not a Go one or an account that is not connected (those stop everything).
    ``stop(result) -> bool`` is called after every call; once it says True no new call starts (the jobs not started give None)."""
    made = 0
    stopped = False

    def one(job: dict) -> dict | None:
        nonlocal made, stopped
        with lock:
            if made >= budget or stopped:
                return None
            made += 1
        try:
            r = call(**job)
        except (NotGoModel, NotConnected):
            raise
        except Exception as e:
            r = {"ok": False, "error": repr(e), "text": ""}
        if stop is not None and stop(r):
            stopped = True
        return r

    with ThreadPoolExecutor(max(1, min(max_parallel, 3))) as ex:
        return list(ex.map(one, jobs))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompt-file", type=Path)
    ap.add_argument("--prompt")
    ap.add_argument("--image", type=Path, action="append", default=[])
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--effort", default=EFFORT, help="a model variant (appended as #variant); empty = none")
    ap.add_argument("--log", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm-opencode/calls.jsonl"))
    ap.add_argument("--tag", default="cli")
    ap.add_argument("--cuts", default="all", choices=sorted(PRESETS))
    ap.add_argument("--timeout", type=int, default=420)
    ap.add_argument("--meter", action="store_true", help="print the Go usage meter and exit")
    ap.add_argument("--check", action="store_true", help="say whether the model is available (Go connected) and exit")
    a = ap.parse_args()
    if a.meter:
        print(json.dumps(usage_meter(), indent=1))
        return
    if a.check:
        check_connected(a.model, a.cuts)
        print(f"{a.model}: listed")
        return
    prompt = a.prompt if a.prompt is not None else a.prompt_file.read_text()
    r = call(prompt, a.image, model=a.model, effort=a.effort, log=a.log, tag=a.tag, timeout=a.timeout, cuts=a.cuts)
    print(r["text"])
    print(json.dumps({k: v for k, v in r.items() if k != "text"}), flush=True)


if __name__ == "__main__":
    main()
