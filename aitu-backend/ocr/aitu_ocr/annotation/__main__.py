"""`python -m aitu_ocr.annotation check <file.ann ...>` and `python -m aitu_ocr.annotation canon <file.ann>`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import AnnError, canonical, parse, parse_all, validate, write


def _check(paths: list[str]) -> int:
    failed = False
    for path in paths:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"{path}: error read: {exc}")
            failed = True
            continue
        ann, errors = parse_all(text)
        for exc in errors:
            print(f"{path}:{exc.line}: error parse: {exc}")
        if errors:
            failed = True
            if ann is not None:
                print(f"{path}: validator not run: fix the lines above first")
            continue
        assert ann is not None
        for p in validate(ann):
            print(
                f"{path}:{p.line if p.line is not None else '?'}: {p.level} {p.code}: {p.message}"
            )
            failed = failed or p.level == "error"
    return 1 if failed else 0


def _canon(path: str) -> int:
    try:
        ann = parse(Path(path).read_text(encoding="utf-8"))
    except AnnError as exc:
        print(f"{path}:{exc.line}: error parse: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(write(canonical(ann)))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aitu_ocr.annotation", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="print the problems; exit code 1 when there is an error")
    check.add_argument("files", nargs="+")
    canon = sub.add_parser("canon", help="print the canonical text")
    canon.add_argument("file")
    args = ap.parse_args(argv)
    if args.command == "check":
        return _check(args.files)
    return _canon(args.file)


if __name__ == "__main__":
    sys.exit(main())
