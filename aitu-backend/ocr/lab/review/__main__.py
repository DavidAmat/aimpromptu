"""``python -m lab.review --dataset [name=]folder:images [--dataset ...] [--host H] [--port P]``

Serves the review page of the dataset's ground truth. Run from ``aitu-backend`` with ``PYTHONPATH=ocr``; see
README.md in this folder (and ``run.sh`` to start it detached).
"""

from __future__ import annotations

import argparse
import atexit
import sys
from pathlib import Path

from . import data
from .data import Dataset


def parse_dataset(value: str) -> Dataset:
    name, eq, rest = value.partition("=")
    if not eq:
        name, rest = "", value
    folder, colon, images = rest.partition(":")
    if not colon or not folder or not images:
        raise argparse.ArgumentTypeError(f"{value!r}: use [name=]folder:images")
    folder_path = Path(folder).resolve()
    if not (folder_path / "samples.jsonl").is_file():
        raise argparse.ArgumentTypeError(f"{folder_path}: no samples.jsonl")
    return Dataset(name or folder_path.name, folder_path, Path(images).resolve())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lab.review", description="The review page of the dataset")
    ap.add_argument("--dataset", action="append", type=parse_dataset, required=True,
                    help="[name=]folder:images (repeat for several datasets)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--reviews", type=Path, default=data.REVIEWS, help="the verdicts file (JSON lines)")
    ap.add_argument("--backup", type=Path, default=data.BACKUP, help="a copy of every verdict line (appended)")
    ap.add_argument("--cache", type=Path, default=data.RUNS / "cache", help="the drawings cache")
    args = ap.parse_args(argv)
    names = [d.name for d in args.dataset]
    if len(set(names)) != len(names):
        ap.error(f"two datasets with one name: {names}")

    import uvicorn

    from .server import App, create

    app_data = App(args.dataset, args.reviews.resolve(), args.cache, args.backup.resolve())
    atexit.register(app_data.drawer.close)
    uvicorn.run(create(app_data), host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
