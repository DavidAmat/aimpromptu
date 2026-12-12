"""Corrections two independent runs agree on (Phase 3B.3.4): self-consistency against the breaks of one call.

    cd aitu-backend && PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.agree --set real --runs sonnet-v2 sonnet-v2b \
        --out sonnetagree-v2

A correction of the first run is kept when the second run has the same one: the same op, the same head (``head`` or ``beside``) and the
same value (``to``; for ``add``: ``where``, ``note``, ``staff``, ``figure``). The ``why`` does not count. The output answer file has the
corrections kept (the first run's order) and the calls of both runs, so that the score counts the cost of both.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path("/mnt/ssd2/aimpromptu/ocr/granular/checker")
KEY_FIELDS = ("op", "head", "beside", "to", "where", "note", "staff", "figure")


def key(c: dict) -> tuple:
    def norm(v):
        return str(v).strip().lower() if v is not None else None

    return tuple(norm(c.get(f)) for f in KEY_FIELDS)


def corrections_of(path: Path) -> tuple[list[dict], list]:
    if not path.is_file():
        return [], []
    a = json.loads(path.read_text())
    ans = a.get("answer") or {}
    return list(ans.get("corrections") or []), list(a.get("calls") or [])


def agree(first: list[dict], second: list[dict]) -> list[dict]:
    keys = {key(c) for c in second if isinstance(c, dict)}
    return [c for c in first if isinstance(c, dict) and key(c) in keys]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True)
    ap.add_argument("--runs", nargs=2, required=True, help="two answer runs, e.g. sonnet-v2 sonnet-v2b")
    ap.add_argument("--out", required=True, help="the run name to write, e.g. sonnetagree-v2")
    a = ap.parse_args()
    d1, d2 = (ROOT / "answers" / a.set / r for r in a.runs)
    out = ROOT / "answers" / a.set / a.out
    out.mkdir(parents=True, exist_ok=True)
    n1 = n2 = nk = 0
    for p in sorted(d1.glob("*.json")):
        c1, calls1 = corrections_of(p)
        c2, calls2 = corrections_of(d2 / p.name)
        kept = agree(c1, c2)
        n1, n2, nk = n1 + len(c1), n2 + len(c2), nk + len(kept)
        rec = {"crop": p.stem, "model": a.out.split("-")[0], "variant": a.out.split("-", 1)[1], "text": "",
               "answer": {"corrections": kept}, "calls": calls1 + calls2, "repair": False, "agree_of": list(a.runs)}
        (out / p.name).write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
    print(f"{a.set}: corrections {a.runs[0]} {n1}, {a.runs[1]} {n2}, agreed {nk} -> {out}")


if __name__ == "__main__":
    main()
