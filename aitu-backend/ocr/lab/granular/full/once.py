"""The write-once guard of the full chain (Phase 3B.3.5).

``gtest`` (granular test) and ``pval`` (pasajes val) are read exactly once: a guarded step on one of them runs a first time, and a second
time only with an explicit reason (``--again "<reason>"``), which is logged. ``gval`` is free.

    claim(set_name, step, again="")      # raises OnceRefused; records the first run, or the reason of a later one
    python -m lab.granular.full.once status
    python -m lab.granular.full.once claim <set> <step> [--again "<reason>"]     # for the steps that run elsewhere (the checker calls)

The record is ``/mnt/ssd2/aimpromptu/ocr/granular/full/once.json`` (env ``AITU_FULL_ONCE`` replaces it: the tests).
Guarded steps: ``scene``, ``ocr``, ``read``, ``checker`` (the LLM calls: claimed by hand with the CLI above), ``measure`` (the only step that opens the truths).
``inputs`` and ``final`` are pure functions of what is on disk and stay free.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/full")
ONCE = ROOT / "once.json"
GUARDED_SETS = ("gtest", "pval")
GUARDED_STEPS = ("scene", "ocr", "read", "checker", "measure")
SPLIT_SET = {"test": "gtest", "pval": "pval"}  # the split name of the scene root -> the set


class OnceRefused(RuntimeError):
    """A guarded step that already ran, asked to run again with no reason."""


def path() -> Path:
    return Path(os.environ.get("AITU_FULL_ONCE") or ONCE)


def load(p: Path | None = None) -> dict:
    p = p or path()
    return json.loads(p.read_text()) if p.is_file() else {}


def _save(rec: dict, p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    tmp.replace(p)


def guarded(set_name: str, step: str) -> bool:
    return set_name in GUARDED_SETS and step in GUARDED_STEPS


def claim(set_name: str, step: str, again: str = "") -> str:
    """Record that `step` starts on `set_name`. Returns "free" (not guarded), "first" or "again"; raises OnceRefused for a second run with no reason."""
    if not guarded(set_name, step):
        return "free"
    p = path()
    rec = load(p)
    key = f"{set_name}:{step}"
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    if key not in rec:
        rec[key] = {"first": now, "again": []}
        _save(rec, p)
        return "first"
    if not (again or "").strip():
        raise OnceRefused(f"{key} already ran at {rec[key]['first']} ({len(rec[key]['again'])} more since); pass --again \"<reason>\" to run it a second time")
    rec[key]["again"].append({"at": now, "reason": again.strip()})
    _save(rec, p)
    return "again"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    c = sub.add_parser("claim")
    c.add_argument("set_name", choices=GUARDED_SETS + ("gval",))
    c.add_argument("step")
    c.add_argument("--again", default="")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(load(), indent=1, ensure_ascii=False))
        return 0
    try:
        print(claim(a.set_name, a.step, a.again))
    except OnceRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
