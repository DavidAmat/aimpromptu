"""``python -m aitu_ocr.second_pass a.ann [b.ann ...] [--f1 out.f1] [--pmn out.pmn] [--svg out.svg] [--width N]``

The annotations are consecutive crops in reading order. Prints the problems; exit code 1 when one is an error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import second_pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aitu_ocr.second_pass", description=__doc__.split("\n\n")[1]
    )
    ap.add_argument("ann", nargs="+", type=Path)
    ap.add_argument("--f1", type=Path, help="write the F1 frames text of the sheet")
    ap.add_argument("--pmn", type=Path, help="write the body of notes.pmn (JSON)")
    ap.add_argument("--svg", type=Path, help="draw the sheet with the app's engine")
    ap.add_argument(
        "--width", type=float, default=130.0, help="staff width in staff spaces (default 130)"
    )
    ap.add_argument("--quarter-ms", type=float, default=500.0)
    args = ap.parse_args(argv)
    result = second_pass(
        [p.read_text(encoding="utf-8") for p in args.ann], quarter_ms=args.quarter_ms
    )
    for p in result.problems:
        name = args.ann[p.ann].name if p.ann is not None else "-"
        line = f":{p.line}" if p.line is not None else ""
        print(f"{p.level:7} {p.kind:16} {name}{line}  {p.message}")
    if args.f1:
        args.f1.write_text(result.f1_text, encoding="utf-8")
    if args.pmn:
        args.pmn.write_text(json.dumps(result.pmn, indent=1) + "\n", encoding="utf-8")
    failed = False
    if args.svg:
        try:
            from aitu_backend.sheet.engrave.frames import Options, render_frames

            args.svg.write_text(
                render_frames(result.sheet, Options(width=args.width)).svg, encoding="utf-8"
            )
        except Exception as exc:  # the engine is being changed: report, do not work around
            print(f"drawing failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            failed = True
    heads = len(result.sounding)
    print(
        f"{len(args.ann)} annotations, {heads} sounding heads, {len(result.sheet.notes)} sheet notes, "
        f"{len(result.problems)} problems ({len(result.errors)} errors)"
    )
    return 1 if result.errors or failed else 0


if __name__ == "__main__":
    sys.exit(main())
