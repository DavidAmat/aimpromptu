"""Put the corrections of several answer runs together (Phase 3B.3.4): the checker as a pipeline of steps.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.combine --set real \
        --runs sonnetver-v2 sonnetdoubt-v2:-add --out best-v2

Each ``--runs`` item is a run name, optionally ``:-op1,-op2`` to drop the corrections of those ops from that run (``add``, ``sign``...).
The corrections go in the order of the runs; on one head (``head``, or ``beside`` + ``where`` + ``staff`` for ``add``) the first wins.
The calls of every run are summed (a run that holds another one's calls, as ``sonnetver`` holds ``sonnet``'s, is counted once per file:
pass runs whose calls do not overlap, or read the cost from ``calls.jsonl``).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/checker")


def head_of(c: dict) -> tuple:
    if c.get("op") == "add":
        return ("add", str(c.get("beside")).lower(), c.get("where"), c.get("staff"), str(c.get("note")))
    return ("head", str(c.get("head")).lower())


def parse_run(spec: str) -> tuple[str, set[str]]:
    name, _, drop = spec.partition(":")
    return name, {d.lstrip("-") for d in drop.split(",") if d}


def combine(lists: list[list[dict]]) -> list[dict]:
    out, seen = [], set()
    for cs in lists:
        for c in cs:
            if not isinstance(c, dict):
                continue
            k = head_of(c)
            if k in seen:
                continue
            seen.add(k)
            out.append(c)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    runs = [parse_run(s) for s in a.runs]
    base = ROOT / "answers" / a.set
    out = base / a.out
    out.mkdir(parents=True, exist_ok=True)
    crops = sorted({p.stem for name, _ in runs for p in (base / name).glob("*.json")})
    n = 0
    for crop in crops:
        lists, calls = [], []
        for name, drop in runs:
            p = base / name / f"{crop}.json"
            if not p.is_file():
                continue
            r = json.loads(p.read_text())
            lists.append([c for c in ((r.get("answer") or {}).get("corrections") or []) if isinstance(c, dict) and c.get("op") not in drop])
            calls += list(r.get("calls") or [])
        kept = combine(lists)
        n += len(kept)
        rec = {"crop": crop, "model": a.out.split("-")[0], "variant": a.out.split("-", 1)[1], "text": "", "answer": {"corrections": kept},
               "calls": calls, "repair": False, "combined_of": a.runs}
        (out / f"{crop}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
    print(f"{a.set}: {len(crops)} crops, {n} corrections -> {out}")


if __name__ == "__main__":
    main()
