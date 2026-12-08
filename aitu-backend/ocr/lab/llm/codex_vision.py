"""Send one prompt and some images to a fixed model through the Codex CLI (`codex exec`, ChatGPT login), get the final text back.

    PYTHONPATH=ocr python -m lab.llm.codex_vision --prompt-file F --image A --image B [--model gpt-6.2-sol] [--effort low] --log calls.jsonl
    PYTHONPATH=ocr python -m lab.llm.codex_vision --meter          # the usage percentages of the ChatGPT plan (no model call)

Each call runs in a new empty working folder, read-only sandbox, no session saved, no OpenAI API key in the environment, and with the
context of the client cut away (see ``CUTS``): the model sees a one-line system text, the prompt and the images, and has no tools.
One JSON line per call is appended to the log (``calls.jsonl``); the raw JSONL events of each call go to ``<log dir>/_events/``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
BASE_INSTRUCTIONS = HERE / "base_instructions.md"
MODEL = "gpt-6.2-sol"
EFFORT = "low"
WORK_ROOT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm/_work")

# What each cut removes (tokens measured in README.md). Order = the order of the command line.
CONFIG_CUTS = {
    "skills": ["-c", "skills.include_instructions=false"],  # the list of skills (-3.4k tokens alone)
    "permissions": ["-c", "include_permissions_instructions=false"],  # sandbox / escalation text (~1k, from the bytes)
    "env_context": ["-c", "include_environment_context=false"],  # cwd, shell, date block
    "web_search": ["-c", 'web_search="disabled"'],
    "apps": ["--disable", "apps"],
    "plugins": ["--disable", "plugins"],
    "memories": ["--disable", "memories"],
    "hooks": ["--disable", "hooks"],
    "view_image": ["--disable", "view_image"],
    "sleep_tool": ["--disable", "sleep_tool"],
    "tool_suggest": ["--disable", "tool_suggest"],
    "image_generation": ["--disable", "image_generation"],
    "tools_listing": ["--disable", "incremental_tools"],  # measured: only ~7 tokens less once the catalog cut is on (the tool list was already empty)
    "deferred_tools": ["--disable", "deferred_tool_world_state"],  # the "<tools> deferred namespaces" message (same: ~0)
}
FLAG_CUTS = {"user_config": ["--ignore-user-config"], "rules": ["--ignore-rules"]}
# the model catalog entry is rewritten: short base text, no shell, no apply_patch, no sub-agents, standard tool mode
CATALOG_CUTS = {"catalog"}
PRESETS = {
    "none": [],  # the client as it is (still: empty folder, read-only, ephemeral, no API key)
    "instr": ["instr"],  # only the one-line base text, through model_instructions_file
    "config": ["user_config", "rules", *CONFIG_CUTS],  # every cut that is a plain flag or config key
    "all": ["user_config", "rules", *CONFIG_CUTS, "catalog"],  # + the rewritten model catalog (the default)
}

lock = threading.Lock()
_login_ok: bool | None = None
_catalogs: dict[tuple[str, str], Path] = {}


class BudgetUsed(Exception):
    """The call budget of ``run_many`` is used up."""


class NotChatGPT(Exception):
    """``codex login status`` does not say ChatGPT: API billing is forbidden here."""


def clean_env() -> dict[str, str]:
    """The environment without any OpenAI / Codex API key, so that only the ChatGPT login can be used."""
    bad = re.compile(r"(OPENAI|CODEX_API|AZURE_OPENAI)", re.I)
    return {k: v for k, v in os.environ.items() if not bad.search(k)}


def check_login() -> None:
    global _login_ok
    if _login_ok is None:
        r = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, env=clean_env(), stdin=subprocess.DEVNULL)
        _login_ok = "chatgpt" in (r.stdout + r.stderr).lower()
        if not _login_ok:
            raise NotChatGPT((r.stdout + r.stderr).strip())
    elif not _login_ok:
        raise NotChatGPT("not logged in with ChatGPT")


def make_catalog(model: str, dest: Path) -> Path:
    """Write a model catalog with ``model`` rewritten to carry no tools and a one-line base text (``codex debug models`` costs no call)."""
    key = (model, str(dest))
    with lock:
        if key in _catalogs:
            return _catalogs[key]
        out = subprocess.run(["codex", "debug", "models"], capture_output=True, text=True, env=clean_env(), stdin=subprocess.DEVNULL, check=True).stdout
        entry = next(m for m in json.loads(out)["models"] if m["slug"] == model)
        text = BASE_INSTRUCTIONS.read_text().strip()
        entry.update(tool_mode=None, shell_type="disabled", multi_agent_version=None, experimental_supported_tools=[],
                     apply_patch_tool_type=None, include_skills_usage_instructions=False, include_plugin_usage_instructions=False,
                     include_apps_usage_instructions=False, base_instructions=text)
        entry["model_messages"] = {**(entry.get("model_messages") or {}), "instructions_template": text}
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / f"catalog_{model}.json"
        p.write_text(json.dumps({"models": [entry]}))
        _catalogs[key] = p
        return p


def build_command(prompt_via_stdin: bool, images: list[Path], *, model: str, effort: str, work: Path, last: Path | None = None,
                  schema: Path | None = None, cuts: str | list[str] = "all", catalog: Path | None = None) -> list[str]:
    """The ``codex exec`` command line (the prompt itself goes in on stdin)."""
    names = PRESETS[cuts] if isinstance(cuts, str) else list(cuts)
    cmd = ["codex", "exec", "--json", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-C", str(work),
           "-m", model, "-c", f'model_reasoning_effort="{effort}"']
    for n in names:
        if n in FLAG_CUTS:
            cmd += FLAG_CUTS[n]
        elif n in CONFIG_CUTS:
            cmd += CONFIG_CUTS[n]
        elif n == "instr":
            cmd += ["-c", f'model_instructions_file="{BASE_INSTRUCTIONS}"']
        elif n == "catalog":
            assert catalog is not None, "the catalog cut needs make_catalog()"
            cmd += ["-c", f'model_catalog_json="{catalog}"']
        else:
            raise ValueError(f"unknown cut {n!r}")
    if last is not None:
        cmd += ["-o", str(last)]
    if schema is not None:
        cmd += ["--output-schema", str(schema)]
    for im in images:
        cmd += ["-i", str(im)]
    return cmd + ["--", "-"]  # "-": the prompt is read from stdin


def parse_events(lines: list[str]) -> dict:
    """Text, usage and errors from the ``--json`` events of one call.

    Events seen: thread.started, turn.started, item.completed (item.type agent_message with .text; other item types = tool use),
    turn.completed (.usage = input_tokens, cached_input_tokens, cache_write_input_tokens, output_tokens, reasoning_output_tokens),
    turn.failed / error (.message). No rate-limit event exists in exec: see ``usage_meter``.
    """
    texts: list[str] = []
    usage: dict[str, int] = {}
    errors: list[str] = []
    tools = 0
    turns = 0
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        t = ev.get("type")
        if t == "item.completed":
            it = ev.get("item", {})
            if it.get("type") == "agent_message":
                texts.append(it.get("text", ""))
            elif it.get("type") not in ("reasoning",):
                tools += 1
        elif t == "turn.completed":
            turns += 1
            for k, v in (ev.get("usage") or {}).items():
                if isinstance(v, int):
                    usage[k] = usage.get(k, 0) + v
        elif t in ("turn.failed", "error"):
            errors.append(str(ev.get("message") or ev.get("error") or ev))
    raw = "\n".join(lines).lower()
    quota = any(w in raw for w in ("usage limit", "rate limit", "quota", "too many requests"))
    return {"text": texts[-1] if texts else "", "usage": usage, "errors": errors, "tool_items": tools, "turns": turns, "quota": quota}


def image_info(p: Path) -> dict:
    from PIL import Image

    with Image.open(p) as im:
        w, h = im.size
    return {"path": str(p), "width": w, "height": h, "bytes": Path(p).stat().st_size}


def usage_meter(timeout: float = 20) -> dict | None:
    """The usage of the ChatGPT plan now, from ``codex app-server`` (account/rateLimits/read; no model call, no tokens used).

    Returns {"primary": {used_percent, window_minutes, resets_at}, "secondary": {...}, "plan": "plus", "credits": {...}, "at": epoch} where
    primary is the 5-hour window and secondary the weekly one; None if the server does not answer.
    """
    import select

    p = subprocess.Popen(["codex", "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, env=clean_env())
    try:
        def send(o: dict) -> None:
            p.stdin.write(json.dumps(o) + "\n")
            p.stdin.flush()

        send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "lab_llm", "version": "0"}}})
        send({"method": "initialized"})
        send({"id": 2, "method": "account/rateLimits/read"})
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not select.select([p.stdout], [], [], 1)[0]:
                continue
            line = p.stdout.readline()
            if not line:
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") == 2:
                rl = (msg.get("result") or {}).get("rateLimits")
                if not rl:
                    return None
                conv = lambda w: None if not w else {"used_percent": w.get("usedPercent"), "window_minutes": w.get("windowDurationMins"),
                                                     "resets_at": w.get("resetsAt")}
                return {"primary": conv(rl.get("primary")), "secondary": conv(rl.get("secondary")), "plan": rl.get("planType"),
                        "credits": rl.get("credits"), "reached": rl.get("rateLimitReachedType"), "at": round(time.time())}
        return None
    finally:
        p.kill()


def call(prompt: str, images: list[Path] | None = None, *, model: str = MODEL, effort: str = EFFORT, log: Path, tag: str = "",
         schema: Path | None = None, timeout: int = 420, cuts: str | list[str] = "all", meter: bool = True) -> dict:
    """One ``codex exec`` call. Returns text (final message), seconds, rc, model, effort, usage, images, ok; appends a line to ``log``."""
    check_login()
    images = [Path(i) for i in (images or [])]
    for i in images:
        if not i.is_file():
            raise FileNotFoundError(i)
    log = Path(log)
    ev_dir = log.parent / "_events"
    ev_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="w", dir=_work_root(log)))
    cid = f"{time.strftime('%H%M%S')}_{re.sub(r'[^A-Za-z0-9._-]', '_', tag)[:60]}_{work.name}"
    cmd_cuts = PRESETS[cuts] if isinstance(cuts, str) else list(cuts)
    catalog = make_catalog(model, log.parent / "_catalog") if "catalog" in cmd_cuts else None
    cmd = build_command(True, images, model=model, effort=effort, work=work, last=work / "last.txt", schema=schema, cuts=cuts, catalog=catalog)
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=work, env=clean_env())
        rc, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = -9, (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    secs = time.time() - t0
    lines = out.splitlines()
    (ev_dir / f"{cid}.jsonl").write_text(out)
    (ev_dir / f"{cid}.err").write_text(err)
    parsed = parse_events(lines)
    last = work / "last.txt"
    text = last.read_text() if last.is_file() and last.read_text().strip() else parsed["text"]
    shutil.rmtree(work, ignore_errors=True)
    rec = {"tag": tag, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(secs, 2), "rc": rc, "model": model, "effort": effort,
           "cuts": cuts if isinstance(cuts, str) else list(cuts), "usage": parsed["usage"], "images": [image_info(i) for i in images],
           "prompt_chars": len(prompt), "ok": rc == 0 and bool(text.strip()) and not parsed["errors"], "quota": parsed["quota"],
           "errors": parsed["errors"][:3], "tool_items": parsed["tool_items"], "events": f"_events/{cid}.jsonl", "cmd": cmd}
    if meter:
        try:
            rec["rate_limits"] = usage_meter()
        except Exception as e:  # the meter is a help, never a reason to lose a call
            rec["rate_limits"] = {"error": str(e)}
    with lock, open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return {"text": text, "seconds": rec["seconds"], "rc": rc, "model": model, "effort": effort, "usage": parsed["usage"], "images": rec["images"],
            "ok": rec["ok"], "quota": parsed["quota"], "rate_limits": rec.get("rate_limits")}


def _work_root(log: Path) -> Path:
    root = WORK_ROOT if WORK_ROOT.parent.exists() else Path(tempfile.gettempdir())
    root.mkdir(parents=True, exist_ok=True)
    return root


def run_many(jobs: list[dict], max_parallel: int = 3, budget: int = 50, stop=None) -> list[dict | None]:
    """Run ``call(**job)`` for every job, at most ``max_parallel`` (cap 3) at once and at most ``budget`` calls; the jobs over the budget
    give None (nothing is run for them). Results are in the order of ``jobs``. A call that raises gives {"ok": False, "error": ...}.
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
        except NotChatGPT:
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
    ap.add_argument("--effort", default=EFFORT)
    ap.add_argument("--log", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/llm/calls.jsonl"))
    ap.add_argument("--tag", default="cli")
    ap.add_argument("--schema", type=Path)
    ap.add_argument("--cuts", default="all", choices=sorted(PRESETS))
    ap.add_argument("--timeout", type=int, default=420)
    ap.add_argument("--meter", action="store_true", help="print the usage meter and exit")
    a = ap.parse_args()
    if a.meter:
        print(json.dumps(usage_meter(), indent=1))
        return
    prompt = a.prompt if a.prompt is not None else a.prompt_file.read_text()
    r = call(prompt, a.image, model=a.model, effort=a.effort, log=a.log, tag=a.tag, schema=a.schema, timeout=a.timeout, cuts=a.cuts)
    print(r["text"])
    print(json.dumps({k: v for k, v in r.items() if k != "text"}), flush=True)


if __name__ == "__main__":
    main()
