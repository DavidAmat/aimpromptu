"""The hard stop on ``claude -p`` calls (Phase 3B.4.11, pval): a counter on disk and an ``ask`` that refuses to start call number ``HARD_STOP + 1``.

``counted_ask`` has the signature of ``checker.run.ask``; every call that starts (answered or failed) is added to ``calls-count.json`` first, under a lock, so a crash or a rerun keeps the count.
``audit()`` counts the lines of ``checker/calls.jsonl`` whose tag holds ``pval7`` (what the CLI really ran): the two counts must agree.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from ..checker import run as runmod
from . import HARD_STOP, INPUTS_NAME, ROOT

COUNT = ROOT / "calls-count.json"
_lock = threading.Lock()


class BudgetExceeded(RuntimeError):
    pass


def count() -> int:
    return json.loads(COUNT.read_text())["calls"] if COUNT.is_file() else 0


def _bump(tag: str, stop: int) -> int:
    with _lock:
        rec = json.loads(COUNT.read_text()) if COUNT.is_file() else {"calls": 0, "tags": []}
        if rec["calls"] >= stop:
            raise BudgetExceeded(f"{rec['calls']} calls made: the hard stop is {stop} (next: {tag})")
        rec["calls"] += 1
        rec["tags"].append(tag)
        COUNT.parent.mkdir(parents=True, exist_ok=True)
        COUNT.write_text(json.dumps(rec, indent=1))
        return rec["calls"]


def make_ask(stop: int = HARD_STOP, real=None):
    """an ``ask(model, prompt, images, tag, log)`` that counts first and refuses beyond ``stop``; ``real`` replaces ``checker.run.ask`` (tests)"""
    real = real or runmod.ask

    def counted_ask(model, prompt, images, tag, log=runmod.LOG):
        _bump(tag, stop)
        return real(model, prompt, images, tag, log)

    return counted_ask


def audit(log: Path = runmod.LOG) -> dict:
    n = 0
    secs = 0.0
    cost = 0.0
    failed = 0
    if Path(log).is_file():
        for line in open(log):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if INPUTS_NAME in str(r.get("tag", "")):
                n += 1
                secs += r.get("seconds") or 0.0
                cost += r.get("cost_usd") or 0.0
                failed += not r.get("ok")
    return {"logged": n, "counted": count(), "failed": failed, "call_seconds": round(secs, 1), "cost_usd": round(cost, 2)}
