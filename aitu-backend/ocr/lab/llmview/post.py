"""The one post-processing step of every LLM reading: `dedupe` (a head written twice) then `add_line_start` (the clefs and the armadura of a línea).

    PYTHONPATH=ocr taskset -c 16-31 uv run python -m lab.llmview.post <in_dir> <out_dir>

Every `<crop>.ann` of <in_dir> goes through `post(text, crop)`; `calls.jsonl` is copied. No LLM, code only.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from lab.llmview.dedupe import dedupe
from lab.llmview.linestart import add_line_start


def post(ann_text: str, crop_id: str) -> str:
    """`dedupe`, then `add_line_start`."""
    return add_line_start(dedupe(ann_text), crop_id)


def post_dir(in_dir: Path, out_dir: Path) -> dict[str, list[str]]:
    """Every `<crop>.ann` of `in_dir` through `post` into `out_dir`. Returns the crops changed by each step: {"dedupe": [...], "linestart": [...]}."""
    in_dir, out_dir = Path(in_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    changed: dict[str, list[str]] = {"dedupe": [], "linestart": []}
    for p in sorted(in_dir.glob("*.ann")):
        text = p.read_text(encoding="utf-8")
        d = dedupe(text)
        out = add_line_start(d, p.stem)
        if d != text:
            changed["dedupe"].append(p.stem)
        if out != d:
            changed["linestart"].append(p.stem)
        (out_dir / p.name).write_text(out, encoding="utf-8")
    calls = in_dir / "calls.jsonl"
    if calls.is_file():
        shutil.copyfile(calls, out_dir / "calls.jsonl")
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.llmview.post", description=__doc__.split("\n")[0])
    ap.add_argument("in_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args(argv)
    if args.in_dir.resolve() == args.out_dir.resolve():
        print("in_dir and out_dir are the same folder: refused", file=sys.stderr)
        return 2
    changed = post_dir(args.in_dir, args.out_dir)
    print(f"{len(changed['dedupe'])} crops changed by dedupe, {len(changed['linestart'])} by linestart")
    return 0


if __name__ == "__main__":
    sys.exit(main())
