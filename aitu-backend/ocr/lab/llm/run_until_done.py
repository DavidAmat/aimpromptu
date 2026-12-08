"""Run trial variants on a crop list until every crop has an answer, waiting for the Codex 5-hour window when it is full.

    PYTHONPATH=ocr python -m lab.llm.run_until_done --variants v6 v1 --crops <list> --jobs 3 --limit 97

For each variant in turn: read the meter; if the 5-hour window is at ``--limit`` % or more (or a run stops on the meter or a quota
error), sleep until the window's reset time (+90 s) and run again; a rerun skips the crops that have their answer. A run that makes
no progress twice with the meter under the limit ends that variant (persistent failures are reported, not retried forever).
The weekly window is not a stop (the user, 2026-12-08), except at 99 %.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from lab.llm.codex_vision import usage_meter

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/runs/phase31/trials")


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def answered(out: Path, ids: list[str]) -> int:
    return sum(1 for i in ids if (out / f"{i}.ann").is_file() and (out / f"{i}.ann").stat().st_size > 0)


def wait_for_window(limit: float) -> None:
    while True:
        m = usage_meter() or {}
        p, w = m.get("primary") or {}, m.get("secondary") or {}
        used, wk = p.get("used_percent", 0), w.get("used_percent", 0)
        if wk >= 99:
            log(f"weekly window at {wk} %: stop")
            sys.exit(2)
        if used < limit and m.get("reached") is None:
            log(f"meter 5h {used} %, weekly {wk} %")
            return
        reset = p.get("resets_at") or (time.time() + 600)
        delay = max(60, reset - time.time() + 90)
        log(f"5h window at {used} % (weekly {wk} %): sleeping {delay / 60:.0f} min until the reset")
        time.sleep(delay)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", required=True)
    ap.add_argument("--crops", type=Path, required=True)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--limit", type=float, default=97)
    ap.add_argument("--effort", default="low")
    ap.add_argument("--prefix", default="", help="answers in <trials>/<prefix><variant>/ (e.g. val-)")
    ap.add_argument("--hints", type=Path, help="e00c answers used as hints (passed to lab.llm.trials)")
    a = ap.parse_args()
    ids = [l.strip() for l in a.crops.read_text().splitlines() if l.strip()]
    for v in a.variants:
        out = ROOT / f"{a.prefix}{v}"
        stalls = 0
        while (n := answered(out, ids)) < len(ids):
            wait_for_window(a.limit)
            log(f"{v}: {n}/{len(ids)} answered, running")
            subprocess.run([sys.executable, "-m", "lab.llm.trials", "--variant", v, "--out", str(out), "--crops", str(a.crops),
                            "--jobs", str(a.jobs), "--effort", a.effort, "--budget", str(2 * len(ids)),
                            "--limit-percent", str(a.limit)] + (["--hints", str(a.hints)] if a.hints else []), check=False)
            m = answered(out, ids)
            stalls = stalls + 1 if m == n else 0
            if stalls >= 2:
                log(f"{v}: no progress twice ({m}/{len(ids)}): leaving the rest")
                break
        log(f"{v}: done, {answered(out, ids)}/{len(ids)} answered")


if __name__ == "__main__":
    main()
