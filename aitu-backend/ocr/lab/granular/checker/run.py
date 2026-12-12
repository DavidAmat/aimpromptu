"""Phase 3B.3.4: run the checker prompts of `inputs.py` through GPT-6.2 Sol or Claude Sonnet 5.5 and save the answers.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.run --set p30 --model sol --variant v1 [--jobs 3] [--limit N] [--crops FILE]
    ... run --smoke sol|sonnet        one tiny call (a train crop, "how many noteheads?") to see seconds, tokens and the fixed context

Reads  <ROOT>/inputs/<set>/<variant>/<crop>/{prompt.txt, images.json, ids.json}   (made by inputs.py)
Writes <ROOT>/answers/<set>/<model>-<variant>/<crop>.json = {crop, model, variant, text, answer, calls, repair}
and one line per model call in <ROOT>/calls.jsonl.

Two routes with the same shape, `ask(model, prompt, images, tag, log) -> {text, seconds, usage, ok, error}`:
- `sol`: `lab.llm.codex_vision.call` (effort low), the meter read before the batch (`lab.granular.sol.meter_over`), `sol.stop_fn` after each call:
  once it says stop no new Sol call starts (the crops not started are not answered; rerun later, answered crops are skipped).
- `sonnet`: the Claude Code CLI, headless, with only the Read tool, the image paths listed at the top of the prompt (see `sonnet_command`).
At most 3 calls at once per route. One repair call per crop, never more.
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

from lab.granular import sol as solmod
from lab.llm import codex_vision as cv

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/checker")
LOG = ROOT / "calls.jsonl"
WORK = ROOT / "_work"
SOL_MODEL = cv.MODEL  # gpt-6.2-sol
SONNET_MODEL = "claude-sonnet-5-5"
SOL_EFFORT = "low"
MAX_PARALLEL = 3
SONNET_TIMEOUT = 900
SMOKE_IMAGE = Path("/mnt/ssd2/aimpromptu/ocr/crops/dataset/beethoven__piano-compositions-i__p0050__l5__c5.png")
SMOKE_PROMPT = 'How many noteheads do you see? Answer with JSON {"n": <number>}'
SONNET_SYSTEM = "You are a careful reader of printed piano scores. Use the Read tool only to look at the image files you are given."

_log_lock = threading.Lock()


# ------------------------------------------------------------------------------------------------ the two routes


def sonnet_env() -> dict[str, str]:
    """The environment of the child `claude`: no API key (the subscription login is used) and no marker of the parent Claude Code session."""
    bad = re.compile(r"^(ANTHROPIC_|CLAUDE_|CLAUDECODE|AI_AGENT|CODEX_)")
    return {k: v for k, v in os.environ.items() if not bad.match(k)}


def sonnet_command(image_dirs: list[str], model: str = SONNET_MODEL, effort: str | None = None) -> list[str]:
    """`claude -p` with the smallest fixed context that still works with the subscription login.

    --safe-mode: no CLAUDE.md, skills, plugins, hooks, MCP servers, custom commands/agents (auth and built-in tools work as usual); --bare would
    be smaller but it never reads the OAuth login (it fails with api_error, 0 tokens). --tools Read: the only tool definition sent.
    --system-prompt: one line instead of the default text. --add-dir: the folders of the images (Read is confined to the work folder + these).
    """
    cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--safe-mode", "--tools", "Read", "--allowedTools", "Read",
           "--permission-mode", "dontAsk", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--disable-slash-commands",
           "--no-session-persistence", "--system-prompt", SONNET_SYSTEM]
    if effort:
        cmd += ["--effort", effort]
    return cmd + ["--add-dir", *image_dirs]  # variadic: last


def with_image_list(prompt: str, images: list[Path]) -> str:
    """The prompt of the Sonnet route: the images are files to Read, listed in order at the top."""
    if not images:
        return prompt
    lines = ["First look at these images with the Read tool, in this order:"] + [f"{i}. {p}" for i, p in enumerate(images, 1)]
    return "\n".join(lines) + "\n\n" + prompt


def _append_log(log: Path, rec: dict) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with _log_lock, open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")


def ask_sonnet(prompt: str, images: list[Path], tag: str, log: Path, effort: str | None = None) -> dict:
    images = [Path(i).resolve() for i in images]
    for i in images:
        if not i.is_file():
            raise FileNotFoundError(i)
    WORK.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="w", dir=WORK))  # empty, outside the repo: no project CLAUDE.md, memory or skills
    dirs = sorted({str(i.parent) for i in images})
    cmd = sonnet_command(dirs, effort=effort)
    full = with_image_list(prompt, images)
    t0 = time.time()
    try:
        r = subprocess.run(cmd, input=full, capture_output=True, text=True, timeout=SONNET_TIMEOUT, cwd=work, env=sonnet_env())
        rc, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        rc, out, err = -9, "", "timeout"
    secs = time.time() - t0
    shutil.rmtree(work, ignore_errors=True)
    data: dict = {}
    try:
        data = json.loads(out)
        if isinstance(data, list):  # some versions give the list of events: the last one is the result
            data = next((d for d in reversed(data) if isinstance(d, dict) and d.get("type") == "result"), {})
    except ValueError:
        data = {}
    text = data.get("result") if isinstance(data.get("result"), str) else ""
    usage = {k: v for k, v in (data.get("usage") or {}).items() if isinstance(v, int)}
    errors = []
    if data.get("is_error"):
        errors.append(str(data.get("result") or data.get("subtype") or "is_error"))
    if rc != 0 and not errors:
        errors.append((err or out)[-300:].strip() or f"rc {rc}")
    ok = rc == 0 and bool(text.strip()) and not data.get("is_error")
    quota = any(w in (out + err).lower() for w in ("usage limit", "rate limit", "quota", "too many requests"))
    rec = {"tag": tag, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(secs, 2), "rc": rc, "model": "sonnet", "cli_model": SONNET_MODEL,
           "usage": usage, "cost_usd": data.get("total_cost_usd"), "num_turns": data.get("num_turns"), "api_ms": data.get("duration_api_ms"),
           "images": [str(i) for i in images], "prompt_chars": len(full), "ok": ok, "quota": quota, "errors": errors[:3], "cmd": cmd}
    _append_log(log, rec)
    return {"text": text, "seconds": rec["seconds"], "usage": usage, "ok": ok, "error": "; ".join(errors) or None, "cost_usd": rec["cost_usd"],
            "num_turns": rec["num_turns"], "quota": quota}


def ask_sol(prompt: str, images: list[Path], tag: str, log: Path) -> dict:
    r = cv.call(prompt, images, model=SOL_MODEL, effort=SOL_EFFORT, log=log, tag=tag)
    err = None if r["ok"] else ("quota" if r.get("quota") else f"rc {r.get('rc')}")
    return {"text": r["text"], "seconds": r["seconds"], "usage": r["usage"], "ok": r["ok"], "error": err, "quota": r.get("quota"),
            "rate_limits": r.get("rate_limits")}


def ask(model: str, prompt: str, images: list[Path], tag: str, log: Path = LOG) -> dict:
    """One model call. -> {text, seconds, usage, ok, error} (plus route extras: quota, rate_limits, cost_usd)."""
    try:
        if model == "sol":
            return ask_sol(prompt, images, tag, log)
        if model == "sonnet":
            return ask_sonnet(prompt, images, tag, log)
        raise ValueError(f"unknown model {model!r}")
    except cv.NotChatGPT:
        raise
    except Exception as e:  # a failed call is an answer with ok False, not a crash of the batch
        return {"text": "", "seconds": 0.0, "usage": {}, "ok": False, "error": repr(e)}


# ------------------------------------------------------------------------------------------------ answers


def parse(text: str):
    """The JSON of an answer (a ```json fence is accepted), or None."""
    try:
        return solmod._loads(text or "")
    except ValueError:
        return None


def has_corrections(ans) -> bool:
    return isinstance(ans, dict) and isinstance(ans.get("corrections"), list) and all(isinstance(c, dict) for c in ans["corrections"])


def problem(ans, ids: dict) -> str:
    """'' when the answer is JSON with a list `corrections` that names only known ids, else the line sent back in the repair call."""
    if ans is None:
        return "Your answer was not JSON"
    if not has_corrections(ans):
        return 'Your answer was not a JSON object {"corrections": [...]} with a list of corrections'
    bad: list[str] = []
    for c in ans["corrections"]:
        for k in ("head", "beside"):
            v = c.get(k)
            if v is not None and v not in ids and v not in bad:
                bad.append(str(v))
    return ("These ids do not exist: " + ", ".join(bad)) if bad else ""


def repair_prompt(prompt: str, text: str, why: str) -> str:
    return (f"{prompt}\n\n---\nYour answer was:\n{text}\n\n{why}. Answer again, with JSON only, no other text: "
            '{"corrections": [...]} (an empty list when the reading is right).')


def add_usage(total: dict, usage: dict) -> None:
    for k, v in (usage or {}).items():
        if isinstance(v, int):
            total[k] = total.get(k, 0) + v


def answer_path(root: Path, set_: str, model: str, variant: str, crop: str) -> Path:
    return root / "answers" / set_ / f"{model}-{variant}" / f"{crop}.json"


def is_answered(path: Path) -> bool:
    try:
        return json.loads(path.read_text()).get("answer") is not None
    except (OSError, ValueError):
        return False


def load_input(root: Path, set_: str, variant: str, crop: str) -> tuple[str, list[Path], dict]:
    d = root / "inputs" / set_ / variant / crop
    return (d / "prompt.txt").read_text(), [Path(p) for p in json.loads((d / "images.json").read_text())], json.loads((d / "ids.json").read_text())


class Runner:
    """The calls of one batch: the cap on parallel calls, the Sol stop, the totals."""

    def __init__(self, model: str, root: Path = ROOT, jobs: int = MAX_PARALLEL, log: Path | None = None):
        self.model, self.root, self.log = model, root, log or root / "calls.jsonl"
        self.jobs = max(1, min(jobs, MAX_PARALLEL))
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.calls = 0
        self.seconds = 0.0
        self.usage: dict = {}

    def call(self, prompt: str, images: list[Path], tag: str) -> dict | None:
        """One model call, or None when the Sol stop is on (no new Sol call starts)."""
        if self.stopped.is_set():
            return None
        r = ask(self.model, prompt, images, tag, self.log)
        with self.lock:
            self.calls += 1
            self.seconds += r.get("seconds") or 0.0
            add_usage(self.usage, r.get("usage") or {})
        if self.model == "sol" and (solmod.stop_fn(r) or r.get("quota")):
            self.stopped.set()
        return r

    def crop(self, set_: str, variant: str, crop: str) -> dict | None:
        """Ask one crop (and repair once); write the answer file. None when the stop came before any call."""
        prompt, images, ids = load_input(self.root, set_, variant, crop)
        tag = f"{set_}/{self.model}-{variant}/{crop}"
        calls: list[dict] = []
        texts: list[str] = []
        answers: list = []
        r = self.call(prompt, images, tag)
        if r is None:
            return None
        calls.append(_call_rec(r))
        texts.append(r.get("text") or "")
        answers.append(parse(texts[-1]))
        why = problem(answers[-1], ids)
        repair = False
        if why:
            r2 = self.call(repair_prompt(prompt, texts[0], why), images, tag + "#repair")
            if r2 is not None:
                repair = True
                calls.append(_call_rec(r2))
                texts.append(r2.get("text") or "")
                answers.append(parse(texts[-1]))
        # the last answer that is JSON with a list of corrections (unknown ids stay in it: corrections.apply refuses them)
        k = max((i for i, a in enumerate(answers) if has_corrections(a)), default=None)
        out = {"crop": crop, "model": self.model, "variant": variant, "text": texts[k if k is not None else -1],
               "answer": answers[k] if k is not None else None, "calls": calls, "repair": repair}
        p = answer_path(self.root, set_, self.model, variant, crop)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        return out


def _call_rec(r: dict) -> dict:
    rec = {"seconds": r.get("seconds"), "usage": r.get("usage") or {}, "ok": bool(r.get("ok"))}
    if r.get("error"):
        rec["error"] = r["error"]
    return rec


def pending_crops(root: Path, set_: str, model: str, variant: str, crops: list[str] | None = None, limit: int | None = None) -> tuple[list[str], int]:
    """(crops to run, crops skipped because answered). All the crops of the inputs folder unless `crops` is given."""
    if crops is None:
        crops = sorted(p.name for p in (root / "inputs" / set_ / variant).iterdir() if (p / "prompt.txt").is_file())
    todo = [c for c in crops if not is_answered(answer_path(root, set_, model, variant, c))]
    skipped = len(crops) - len(todo)
    return (todo[:limit] if limit else todo), skipped


def run_set(set_: str, model: str, variant: str, jobs: int = MAX_PARALLEL, limit: int | None = None, crops: list[str] | None = None,
            root: Path = ROOT, say=print) -> dict:
    """Run a whole set. Returns {answered, skipped, not_started, calls, seconds, usage, results}."""
    todo, skipped = pending_crops(root, set_, model, variant, crops, limit)
    runner = Runner(model, root, jobs)
    meter_before = meter_after = None
    if model == "sol":
        meter_before = cv.usage_meter()
        say("meter before:", json.dumps(meter_before))
        why = solmod.meter_over(meter_before)
        if why:
            raise SystemExit("not starting: " + why)
    t0 = time.time()

    def one(crop: str):
        r = runner.crop(set_, variant, crop)
        if r is None:
            say(f"{crop}\tnot started (Sol stop)")
        else:
            secs = sum(c["seconds"] or 0 for c in r["calls"])
            n = len(r["answer"]["corrections"]) if r["answer"] else "no answer"
            say(f"{crop}\t{secs:.1f}s\t{n} corrections\t{'repair' if r['repair'] else '-'}")
        return r

    with ThreadPoolExecutor(runner.jobs) as ex:
        results = list(ex.map(one, todo))
    if model == "sol":
        meter_after = cv.usage_meter()
    answered = sum(1 for r in results if r and r["answer"] is not None)
    out = {"answered": answered, "skipped": skipped, "not_started": sum(1 for r in results if r is None), "calls": runner.calls,
           "seconds": round(runner.seconds, 1), "wall": round(time.time() - t0, 1), "usage": runner.usage, "results": results,
           "meter_before": meter_before, "meter_after": meter_after}
    say(f"TOTAL crops {len(todo)} (answered {answered}, already answered {skipped}, not started {out['not_started']}); calls {runner.calls}; "
        f"call-seconds {out['seconds']}; wall {out['wall']}s; tokens {json.dumps(runner.usage)}")
    if model == "sol":
        say("meter after:", json.dumps(meter_after))
    return out


def smoke(model: str, log: Path = LOG) -> dict:
    if model == "sol":
        why = solmod.meter_over(cv.usage_meter())
        if why:
            raise SystemExit("not starting: " + why)
    r = ask(model, SMOKE_PROMPT, [SMOKE_IMAGE], "smoke", log)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set")
    ap.add_argument("--model", choices=("sol", "sonnet"))
    ap.add_argument("--variant", default="v1")
    ap.add_argument("--jobs", type=int, default=MAX_PARALLEL, help="parallel calls, capped at 3")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--crops", type=Path, help="a file with one crop name per line")
    ap.add_argument("--smoke", choices=("sol", "sonnet"), help="one tiny call to this route and exit")
    a = ap.parse_args()
    if a.smoke:
        smoke(a.smoke)
        return
    if not (a.set and a.model):
        ap.error("--set and --model are needed")
    crops = None
    if a.crops:
        crops = [ln.strip() for ln in a.crops.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    run_set(a.set, a.model, a.variant, a.jobs, a.limit, crops)


if __name__ == "__main__":
    main()
