"""Trial printed pieces for the app (implementation 08, task 5.3): annotations -> second pass -> a PDF-kind piece of
the master user, stored as the PDF job stores it (notes.pmn, sheet.f1 with ``printed=1``, a Record ``reference="pdf"``).

Run from ``aitu-backend`` (the repository ``.env`` is loaded unless ``--database DIR`` is given)::

    PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python ocr/lab/app_piece.py create A.ann [B.ann ...] --name "08 trial x"
    ... app_piece.py list
    ... app_piece.py delete <uuid>|--all        (only pieces whose title starts with "08 trial")

``create``: the annotations, in the order given, are the consecutive crops of one piece. The PDF the piece needs is a
blank one-page PDF. It prints the project uuid, the part uuid and the app URL. ``printed.reapply`` is not called: the
second pass's F1 text is stored as it is, after ``frames.check``.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

PREFIX = "08 trial"
FRONTEND_PORT = 5173
HOST = "192.168.0.112"
REPO = Path(__file__).resolve().parents[3]


def load_env() -> None:
    """The repository ``.env`` into the environment (what is already set wins)."""
    path = REPO / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def blank_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    data = doc.tobytes()
    doc.close()
    return data


def url_of(project_id: str) -> str:
    return f"http://{HOST}:{FRONTEND_PORT}/projects/{project_id}/sheet"


def create(ann_files: list[str], name: str, *, quarter_ms: float = 500.0) -> dict:
    """One piece from the annotation files. Returns ``project``, ``part``, ``url``, ``problems``, ``notes``."""
    from aitu_ocr.second_pass import second_pass

    if not name.startswith(PREFIX):
        raise SystemExit(f'error: the name must start with "{PREFIX}"')
    texts = [Path(p).read_text(encoding="utf-8") for p in ann_files]
    result = second_pass(texts, quarter_ms=quarter_ms)
    errors = [p for p in result.problems if p.level == "error"]
    if errors:
        raise SystemExit("error: the second pass has errors: " + "; ".join(f"{p.kind}: {p.message}" for p in errors))

    from aitu_backend.db.users import master_user_id
    from aitu_backend.matrix.keys import LOWEST_MIDI
    from aitu_backend.part_sheet import build, edits, store
    from aitu_backend.pdf_piece import piece, sound
    from aitu_backend.pmn import events_file
    from aitu_backend.sheet.sheet import frames
    from aitu_backend.storage import bundle
    from aitu_backend.transcription import pipeline
    from aitu_backend.transcription.engine import NoteEvent

    made = piece.ingest(io.BytesIO(blank_pdf()), "blank.pdf", owner_id=master_user_id(), title=name)
    part_id = made.part_id
    try:
        events = [
            NoteEvent(
                midi_note=int(k) + LOWEST_MIDI,
                start=float(on) / 1000.0,
                end=(float(on) + float(ln)) / 1000.0,
                velocity=piece.VELOCITY,
                hand={"r": "right", "l": "left"}.get(h),
            )
            for k, on, ln, h in zip(*_columns(result.pmn))
        ]
        events.sort(key=lambda e: (e.start, e.midi_note))
        duration = max((e.end for e in events), default=0.0) + 0.5
        sheet = result.sheet
        sheet.printed = True
        with pipeline.piece_lock(part_id):
            before = events_file.read_header(pipeline.events_path(part_id))
            header = replace(
                before,
                engine=piece.ENGINE,
                notes_revision=before.notes_revision + 1,
                hands_revision=before.hands_revision + 1,
                hands_notes_revision=before.notes_revision + 1,
                lag_correction_ms=0.0,
            )
            pipeline.save_note_events(part_id, events, duration, name, header=header)
            written = events_file.read_header(pipeline.events_path(part_id))
            check = frames.check(sheet)
            if check:
                raise SystemExit(f"error: frames.check: {check}")
            from aitu_backend.sheet.sheet import f1

            text = f1.write(sheet, mode="frames")
            pipeline.clear_rhythm(part_id)
            pipeline.clear_needs_rederivation(part_id)
            store.clear(part_id)
            edits.forget(part_id)
            store.save(
                part_id,
                text,
                store.Record(
                    source="algorithm",
                    hands_revision=written.hands_revision,
                    quarter_ms=sheet.quarter_ms,
                    reference="pdf",
                    written=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    printed=True,
                ),
            )
            build.forget(part_id)
        sound.wav_for(part_id)
    except BaseException:
        bundle.delete_project(made.project_id)
        raise
    return {
        "project": made.project_id,
        "part": part_id,
        "url": url_of(made.project_id),
        "notes": len(events),
        "problems": [(p.kind, p.level, p.message) for p in result.problems],
    }


def _columns(body: dict):
    return body["key"], body["onMs"], body["lenMs"], body["hand"]


def trial_pieces() -> list[dict]:
    from aitu_backend.db.database import session
    from aitu_backend.db.models import Part, Project
    from sqlalchemy import select

    with session() as db:
        rows = db.execute(
            select(Project.id, Project.title, Part.id)
            .join(Part, Part.project_id == Project.id)
            .where(Project.title.like(f"{PREFIX}%"))
            .order_by(Project.title)
        ).all()
    return [{"project": p, "title": t, "part": part, "url": url_of(p)} for p, t, part in rows]


def delete(target: str | None, *, everything: bool = False) -> list[str]:
    from aitu_backend.storage import bundle

    found = trial_pieces()
    chosen = found if everything else [f for f in found if target in (f["project"], f["part"])]
    if not everything and not chosen:
        raise SystemExit(f'error: no trial piece "{target}" (only titles starting with "{PREFIX}" are deleted)')
    for f in chosen:
        bundle.delete_project(f["project"])
    return [f["project"] for f in chosen]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--database", help="the database folder (default: AITU_DATABASE_DIR of the repository .env)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("ann", nargs="+")
    c.add_argument("--name", required=True)
    c.add_argument("--quarter-ms", type=float, default=500.0)
    sub.add_parser("list")
    d = sub.add_parser("delete")
    d.add_argument("uuid", nargs="?")
    d.add_argument("--all", action="store_true")
    args = ap.parse_args(argv)
    if args.database:
        os.environ["AITU_DATABASE_DIR"] = args.database
    else:
        load_env()
    if not os.environ.get("AITU_DATABASE_DIR"):
        print("error: AITU_DATABASE_DIR is not set (no .env?)", file=sys.stderr)
        return 1
    if args.cmd == "create":
        r = create(args.ann, args.name, quarter_ms=args.quarter_ms)
        print(f"project {r['project']}\npart {r['part']}\nurl {r['url']}\nnotes {r['notes']}")
        for kind, level, message in r["problems"]:
            print(f"problem {level} {kind}: {message}")
    elif args.cmd == "list":
        for f in trial_pieces():
            print(f"{f['project']}  {f['title']}  {f['url']}")
    else:
        if not args.all and not args.uuid:
            print("error: give a uuid or --all", file=sys.stderr)
            return 1
        for u in delete(args.uuid, everything=args.all):
            print(f"deleted {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
