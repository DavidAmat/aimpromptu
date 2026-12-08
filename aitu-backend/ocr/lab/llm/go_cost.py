"""The dollar cost of OpenCode Go calls and the guard that stops a run before a model's 5-hour limit.

OpenCode reports `cost: 0` for a subscription model (Argon reports a figure, Luna 0) and the Go meter needs a key we do not have, so the cost of a call is
computed from its tokens and the public prices (`https://opencode.ai/inference/go/v1/models`, checked 2026-12-07), reasoning tokens counted as output.

    cost = (input - cache read - cache write) * price_in + cache read * price_cache_read + cache write * price_cache_write + (output + reasoning) * price_out

Limits (per model, from the plan): the monthly allowance is $15, the 5-hour limit is 20 % of it = $3.00; a run stops at 80 % of that = $2.40, counted over
the calls of the last 5 hours of that model found in every `calls.jsonl` under `RUNS` (all runs, so a second run does not forget the first). A rate-limit or
quota error stops a run too (`error_stop`).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

RUNS = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31")
PRICES = {  # $ per million tokens: input, cache read, cache write, output
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
    "gemini-4-argon": (4.0, 0.20, 4.0, 20.0),
}
MONTHLY = {"gpt-6-luna": 15.0, "gemini-4-argon": 15.0}
FIVE_HOUR_SHARE = 0.20
STOP_SHARE = 0.80
HOURS = 5
RATE_WORDS = re.compile(r"rate.?limit|too many requests|quota|usage limit|limit reached|\b429\b|insufficient|exceeded", re.I)


def short(model: str) -> str:
    return model.split("/", 1)[-1].split("#")[0]


def cost_usd(model: str, raw_tokens: dict) -> float:
    """Dollars of one call from `raw_tokens` ({input, output, reasoning, cache_read, cache_write}: input is the uncached part); 0.0 for an unknown model."""
    p = PRICES.get(short(model))
    if not p:
        return 0.0
    pi, pr, pw, po = p
    return (raw_tokens.get("input", 0) * pi + raw_tokens.get("cache_read", 0) * pr + raw_tokens.get("cache_write", 0) * pw
            + (raw_tokens.get("output", 0) + raw_tokens.get("reasoning", 0)) * po) / 1e6


def five_hour_limit(model: str) -> float:
    return MONTHLY.get(short(model), 0.0) * FIVE_HOUR_SHARE


def stop_at(model: str) -> float:
    return five_hour_limit(model) * STOP_SHARE


def _ts(s: str) -> float | None:
    try:
        return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return None


def window_cost(model: str, runs: Path = RUNS, hours: float = HOURS, now: float | None = None) -> float:
    """Dollars spent on `model` over the calls of the last `hours` hours, from every calls.jsonl under `runs` (the cost computed from the tokens, never the reported one)."""
    now = time.time() if now is None else now
    total = 0.0
    for f in runs.rglob("calls.jsonl"):
        try:
            lines = f.read_text().splitlines()
        except OSError:
            continue
        for l in lines:
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if short(r.get("model", "")) != short(model) or "raw_tokens" not in r:
                continue
            t = _ts(r.get("ts", ""))
            if t is not None and now - t <= hours * 3600:
                total += cost_usd(model, r["raw_tokens"])
    return total


def window_stop(model: str, runs: Path = RUNS, now: float | None = None) -> str | None:
    """Why a run must stop now, or None: the last 5 hours of `model` cost at least 80 % of its 5-hour limit."""
    lim = stop_at(model)
    if lim <= 0:
        return None
    spent = window_cost(model, runs, now=now)
    if spent >= lim - 1e-9:
        return f"{short(model)}: ${spent:.3f} in the last {HOURS} hours, the stop is ${lim:.2f} (80 % of its 5-hour limit ${five_hour_limit(model):.2f})"
    return None


def error_stop(r: dict | None) -> str | None:
    """A rate-limit or quota error in a call's result (its `quota` flag, or the error text), else None."""
    if not r:
        return None
    if r.get("quota"):
        return "the call reported a quota / rate-limit error"
    errs = r.get("errors") or ([r["error"]] if r.get("error") else [])
    for e in errs:
        if RATE_WORDS.search(str(e)):
            return f"rate-limit or quota error: {str(e)[:120]}"
    return None


def total_cost(log: Path, model: str | None = None) -> float:
    """Dollars of every call in one log (optionally of one model)."""
    t = 0.0
    for l in Path(log).read_text().splitlines():
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if "raw_tokens" in r and (model is None or short(r.get("model", "")) == short(model)):
            t += cost_usd(r.get("model", ""), r["raw_tokens"])
    return t
