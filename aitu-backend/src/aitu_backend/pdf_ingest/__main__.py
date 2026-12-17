"""``python -m aitu_backend.pdf_ingest``: the ingest job from a terminal (implementation 09, Phase 5).

    run <pdf> [--library-path Chopin/nocturnes/x.pdf] [--structure llm|decoder] [--title-prefix "09 trial "]
    resume <job id> [--retry-failed] | stop <job id> | list | report <job id>

A host script reads the repository's ``.env`` (the app's folder, the keys) before anything else, but a variable already in the
environment wins, so ``AITU_DATABASE_DIR=... python -m aitu_backend.pdf_ingest run ...`` works on a scratch database.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


def load_env(path: Path) -> None:
    """``KEY=VALUE`` lines of ``path`` into the environment, never over a variable that is already set."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip("'\"")
        if key.strip() and key.strip() not in os.environ:
            os.environ[key.strip()] = value


def _printer() -> Any:
    from aitu_backend.progress import BaseProgress, ProgressEvent  # noqa: PLC0415

    class Printer(BaseProgress):
        def __init__(self) -> None:
            self.last: dict[str, float] = {}

        def emit(self, event: ProgressEvent) -> None:
            t = time.monotonic()
            if event.current < event.total and t - self.last.get(event.stage, 0) < 5:
                return
            self.last[event.stage] = t
            print(
                f"[{time.strftime('%H:%M:%S')}] {event.stage} {event.current}/{event.total} {event.message}",
                flush=True,
            )

    return Printer()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aitu_backend.pdf_ingest",
        description="One big music PDF becomes one piece per work",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="make a job for a PDF and run it")
    run.add_argument("pdf")
    run.add_argument(
        "--library-path",
        help="the book's path in the library (the hint for composer, genre, file name)",
    )
    run.add_argument("--structure", choices=["llm", "decoder"], default="llm")
    run.add_argument("--title-prefix", default="")
    run.add_argument(
        "--sound",
        action="store_true",
        help="make the piano sound of each piece now (default: on demand)",
    )
    again = sub.add_parser("resume")
    again.add_argument("job")
    again.add_argument(
        "--retry-failed",
        action="store_true",
        help="also read again the pages and líneas that failed, and write again the works they touch (allowed on a done job)",
    )
    for name in ("stop", "report"):
        sub.add_parser(name).add_argument("job")
    sub.add_parser("list")
    args = ap.parse_args(argv)

    from aitu_backend.storage import paths  # noqa: PLC0415

    load_env(paths.repo_root() / ".env")
    from aitu_backend.pdf_ingest import job as ingest  # noqa: PLC0415
    from aitu_backend.pdf_ingest import state  # noqa: PLC0415
    from aitu_backend.storage.paths import ensure_database_tree  # noqa: PLC0415

    ensure_database_tree()
    if args.cmd in ("run", "resume"):
        from aitu_backend.db.users import ensure_master_user  # noqa: PLC0415

        ensure_master_user()
    if args.cmd == "run":
        job_id = ingest.create(
            args.pdf,
            library_path=args.library_path,
            structure=args.structure,
            title_prefix=args.title_prefix,
            sound=args.sound,
        )
        print(f"job {job_id}", flush=True)
        print(f"{ingest.run_job(job_id, _printer())} {job_id}")
        return 0
    if args.cmd == "resume":
        print(f"{ingest.resume(args.job, _printer(), retry_failed=args.retry_failed)} {args.job}")
        return 0
    if args.cmd == "stop":
        print("stop asked" if ingest.stop(args.job) else "that job is not running")
        return 0
    if args.cmd == "list":
        for j in state.list_jobs():
            print(
                f"{j['id']}  {j['status']:11s} {j['pages']:4d} pages {j['works']:3d} works  {j['library_path']}"
            )
        return 0
    print(json.dumps(ingest.report(args.job), indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
