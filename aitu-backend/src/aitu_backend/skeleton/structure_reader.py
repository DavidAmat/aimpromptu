"""The model client of the structure reader (implementation 09, phase 3, task 3.11).

``StructureReader.ask(prompt) -> str`` is the whole interface: a prompt in, the model's text out. ``OpenCodeReader`` is the one
implementation: ``opencode run`` (DeepSeek through the user's OpenCode subscription) with every tool turned off, in a fresh temporary
folder that is deleted afterwards, on a private server (``--standalone``, so the user's background service and global configuration
stay as they are). The events the client wrote are checked after each call: any tool event rejects the answer. No API key route: the
child's environment loses every variable named ``*_API_KEY``, ``*_TOKEN``, ``*_SECRET`` or ``*_PASSWORD`` (the backend's own holds
``OPENAI_API_KEY`` and ``ANTHROPIC_API_KEY``), so no request can be billed to a key, and its input is closed so it never waits for a
person. Not logged in, ``opencode`` exits in under a second with an error event ("Model unavailable"); the reader turns that into a
``ReaderError`` that says to log in, and the caller keeps the decoder's skeleton.

``read_structure`` runs the whole book: the prompt (windows for a long book), one retry for an invalid answer, the merge of the windows.
Any failure raises ``StructureFailed`` with the reason; the caller then keeps the decoder's skeleton.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from aitu_backend.skeleton.structure import (BookInput, Invalid, MAX_PROMPT_TOKENS, make_windows, merge_windows, parse_json, retry_prompt,
                                             validate, window_prompt)

__all__ = ["StructureReader", "OpenCodeReader", "ReaderError", "ToolUse", "StructureFailed", "StructureRun", "read_structure",
           "tool_events", "CLEAN_CONFIG", "DEFAULT_MODEL", "child_env", "error_events"]

DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash"
DEFAULT_TIMEOUT = 1800
SECRET_SUFFIXES = ("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD")
LOGIN_HINT = "not logged in? run `opencode auth login --standalone opencode` in the backend container"
TOOLS_OFF = ("bash", "edit", "write", "read", "glob", "grep", "list", "webfetch", "websearch", "task", "todowrite", "todoread", "patch", "skill")

# the opencode.json of the temporary folder: every permission denied, every tool off, an agent that has none
CLEAN_CONFIG = {
    "$schema": "https://opencode.ai/config.json",
    "model": DEFAULT_MODEL,
    "permission": {"*": "deny", "bash": "deny", "edit": "deny", "read": "deny", "glob": "deny", "grep": "deny", "list": "deny",
                   "webfetch": "deny", "websearch": "deny", "task": "deny", "external_directory": "deny"},
    "tools": {k: False for k in TOOLS_OFF},
    "agent": {"reader": {
        "mode": "primary", "description": "Answers from the message only",
        "prompt": "You answer from the text of the message only. You have no tools. Reply with the requested JSON object only.",
        "tools": {"*": False}, "permission": {"*": "deny"}}},
}


class ReaderError(Exception):
    """The model could not be asked or gave nothing usable: binary missing, not logged in, timeout, empty answer."""


class ToolUse(ReaderError):
    """The client used a tool: the answer is rejected (the structure must come from the prompt text alone)."""

    def __init__(self, tools: list[str]):
        super().__init__("tool events: " + ", ".join(tools[:6]))
        self.tools = tools


class StructureFailed(Exception):
    """The structure could not be read; ``reason`` goes into the skeleton file."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class StructureReader(Protocol):
    def ask(self, prompt: str) -> str:
        """The model's text for ``prompt``. Raises ``ReaderError`` (or a subclass) when there is none."""
        ...


def tool_events(events_text: str) -> list[str]:
    """The names of the tool calls in an ``opencode run --format json`` event log (empty: the run used no tool)."""
    out = []
    for ln in events_text.splitlines():
        try:
            e = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if not isinstance(e, dict):
            continue
        t = str(e.get("type", ""))
        part = e.get("part") or {}
        if t.startswith("tool") or part.get("type") in ("tool", "tool-call", "tool_use") or part.get("tool"):
            out.append(str(part.get("tool") or t))
    return out


def child_env(env: dict[str, str] | None = None) -> dict[str, str]:
    """A copy of ``env`` (default ``os.environ``) without any variable whose name ends in ``_API_KEY``, ``_TOKEN``, ``_SECRET`` or
    ``_PASSWORD`` (any case): the model client must use the user's subscription login and never a key of the backend."""
    return {k: v for k, v in (os.environ if env is None else env).items() if not k.upper().endswith(SECRET_SUFFIXES)}


def error_events(events_text: str) -> list[str]:
    """The ``type: message`` of the error events of an ``opencode run --format json`` log (``Model unavailable`` when not logged in)."""
    out = []
    for ln in events_text.splitlines():
        try:
            e = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if isinstance(e, dict) and e.get("type") == "error":
            err = e.get("error")
            err = err if isinstance(err, dict) else {"message": str(err)}
            out.append(f"{err.get('type', 'error')}: {str(err.get('message', ''))[:200]}".strip())
    return out


def parse_events(out: str) -> tuple[str, int, int, int]:
    """(text, input tokens, output + reasoning tokens, steps) of an ``opencode run --format json`` log."""
    text, tin, tout, steps = [], 0, 0, 0
    for ln in out.splitlines():
        try:
            e = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") == "text":
            text.append((e.get("part") or {}).get("text", ""))
        elif e.get("type") == "step_finish":
            t = (e.get("part") or {}).get("tokens", {})
            tin += int(t.get("input", 0)) + int((t.get("cache") or {}).get("read", 0)) + int((t.get("cache") or {}).get("write", 0))
            tout += int(t.get("output", 0)) + int(t.get("reasoning", 0))
            steps += 1
    return "".join(text), tin, tout, steps


class OpenCodeReader:
    """``opencode run`` with no tools. ``model`` and ``timeout`` (seconds) are parameters; ``events_dir``: where to keep the event log of
    every call (named ``<n>.events.jsonl``); ``calls`` / ``seconds`` / ``in_tokens`` / ``out_tokens`` / ``tool_events`` add up."""

    def __init__(self, model: str = DEFAULT_MODEL, timeout: float = DEFAULT_TIMEOUT, binary: str = "opencode",
                 events_dir: str | Path | None = None):
        self.model, self.timeout, self.binary = model, float(timeout), binary
        self.events_dir = Path(events_dir) if events_dir else None
        self.calls = 0
        self.seconds = 0.0
        self.in_tokens = 0
        self.out_tokens = 0
        self.tool_events = 0

    def ask(self, prompt: str) -> str:
        exe = shutil.which(self.binary)
        if exe is None:
            raise ReaderError(f"{self.binary} is not installed (not on the PATH)")
        cfg = dict(CLEAN_CONFIG, model=self.model)
        work = Path(tempfile.mkdtemp(prefix="ocode_clean_"))
        t0 = time.perf_counter()
        events = ""
        try:
            (work / "opencode.json").write_text(json.dumps(cfg, indent=1))
            cmd = [exe, "run", "--model", self.model, "--format", "json", "--standalone", "--agent", "reader", prompt]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, cwd=work, timeout=self.timeout, env=child_env(),
                                   stdin=subprocess.DEVNULL)
                events = p.stdout
            except subprocess.TimeoutExpired as e:
                events = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
                raise ReaderError(f"timeout after {self.timeout:.0f} s") from e
            except OSError as e:
                raise ReaderError(f"cannot run {self.binary}: {e}") from e
        finally:
            shutil.rmtree(work, ignore_errors=True)
            self.calls += 1
            self.seconds += time.perf_counter() - t0
            if self.events_dir is not None:
                self.events_dir.mkdir(parents=True, exist_ok=True)
                (self.events_dir / f"{self.calls:03d}.events.jsonl").write_text(events)
        text, tin, tout, _ = parse_events(events)
        self.in_tokens += tin
        self.out_tokens += tout
        tools = tool_events(events)
        if tools:
            self.tool_events += len(tools)
            raise ToolUse(tools)
        if not text.strip():
            errs = error_events(events)
            if errs or p.returncode != 0:
                no_route = any(x.startswith(("provider.no-route", "provider.auth")) for x in errs)
                why = "; ".join(errs[:2]) or (p.stderr or "")[-300:].strip()
                raise ReaderError(f"{self.binary} failed (exit {p.returncode}{', ' + LOGIN_HINT if no_route or not errs else ''}): {why}")
        if not text.strip():
            raise ReaderError("the model gave no text")
        return text


@dataclass
class StructureRun:
    """What ``read_structure`` found: the merged clean answer and how it was got."""

    answer: dict
    windows: int = 1
    calls: int = 0
    retries: int = 0
    repairs: list[str] = field(default_factory=list)
    seconds: float = 0.0


def read_structure(inp: BookInput, reader: StructureReader, max_tokens: int = MAX_PROMPT_TOKENS) -> StructureRun:
    """The structure of a book: one prompt per window, one retry for an invalid answer, the windows merged. Raises ``StructureFailed``
    (binary missing, not logged in, timeout, tool use, invalid twice) with the reason."""
    wins = make_windows(inp, max_tokens)
    run = StructureRun({}, len(wins))
    answers, prev = [], None
    t0 = time.perf_counter()
    for w in wins:
        base = window_prompt(inp, w, prev)
        prompt, errors, ans = base, [], None
        for attempt in (1, 2):
            if attempt == 2:
                prompt = retry_prompt(base, errors)
                run.retries += 1
            try:
                text = reader.ask(prompt)
            except ReaderError as e:
                raise StructureFailed(str(e)) from e
            run.calls += 1
            try:
                ans, repairs = validate(parse_json(text), inp, w, prev["start"] if prev else None)
                run.repairs += repairs
                break
            except Invalid as e:
                errors = e.errors
        if ans is None:
            raise StructureFailed("invalid answer twice: " + "; ".join(errors[:3]))
        answers.append(ans)
        last = ans["works"][-1]
        lines = inp.lines()
        prev = {"start": last["start"] if not last["cont"] else (prev or {}).get("start"),
                "title": " / ".join(lines[x].text for x in last["title"]) if last["title"] else ""}
    run.answer = merge_windows(answers)
    run.seconds = time.perf_counter() - t0
    return run
