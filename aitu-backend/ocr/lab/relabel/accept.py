"""Accept the `changed` finals of the relabel job serially into the dataset, after a copy of each old truth.

Run from ``aitu-backend``::

    PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python ocr/lab/relabel/accept.py [--base DIR] [--dry]

For every row of ``decisions.jsonl`` with result ``changed``: copy ``ocr/dataset/samples/ann/<crop>.ann`` to
``<base>/before/`` (once), then ``lab.samples accept <crop> <base>/final/<crop>.ann --gt "opus relabel (night run,
effort <x>)"``, again with ``--fix-ctx`` when accept warns that the ctx line changed. Writes ``<base>/accepted.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
ANN = HERE / "dataset" / "samples" / "ann"


def accept(crop: str, final: Path, gt: str, fix_ctx: bool) -> str:
    cmd = [sys.executable, "-m", "lab.samples", "accept", crop, str(final), "--gt", gt] + (["--fix-ctx"] if fix_ctx else [])
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"{crop}: {(out.stdout + out.stderr).strip()}")
    return out.stdout


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, default=Path("/mnt/ssd2/aimpromptu/ocr/runs/phase3/relabel"))
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.base / "decisions.jsonl")]
    changed = [r for r in rows if r.get("result") == "changed"]
    (a.base / "before").mkdir(exist_ok=True)
    log = open(a.base / "accepted.jsonl", "a")
    for r in changed:
        crop = r["crop"]
        final = a.base / "final" / f"{crop}.ann"
        old = ANN / f"{crop}.ann"
        if not final.is_file() or not old.is_file():
            print(f"skip {crop}: missing {'final' if not final.is_file() else 'truth'}")
            continue
        if old.read_text(encoding="utf-8") == final.read_text(encoding="utf-8"):
            print(f"same {crop}")
            continue
        if a.dry:
            print(f"would accept {crop}")
            continue
        before = a.base / "before" / f"{crop}.ann"
        if not before.exists():
            shutil.copy2(old, before)
        gt = f"opus relabel (night run, effort {r.get('effort', 'high')})"
        out = accept(crop, final, gt, False)
        fixed = "use --fix-ctx" in out
        if fixed:
            out = accept(crop, final, gt, True)
        print(out.strip().splitlines()[-1] + (" (ctx fixed)" if fixed else ""))
        log.write(json.dumps({"crop": crop, "tier": r.get("tier"), "gt": gt, "fix_ctx": fixed}) + "\n")
        log.flush()


if __name__ == "__main__":
    main()
