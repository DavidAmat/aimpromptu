"""Make or remove four classical works for the browser checks of the classical music section (implementation 09, Phase 6).

``check:classical`` needs pieces in the section without reading a book: ``add`` makes four vault projects of the master user,
with a few written notes and (but for the last one) their sheet, so that the piece page opens on them, and files each with :func:`aitu_backend.library.classical.file_work`.
Their titles start with "09 trial", the composer is "09 trial composer"; two genres (Nocturnes: Op. 9 No. 2 and Op. 27 No. 1;
Mazurkas: Op. 7 No. 1 and Op. 17 No. 4); the last one has the review mark. Nothing else of the library is touched::

    python -m aitu_backend.library.classical_fixture add
    python -m aitu_backend.library.classical_fixture remove

``add`` first removes what an earlier run left, then prints a JSON object: ``{"ids": [project ids, in the order of the page],
"works": [{"id", "partId", "title", "genre", "opus", "number", "review"}]}`` (a project made by this app has the id of its first
part). ``remove`` deletes only the projects whose title starts with "09 trial" **and** that have a classical row with that
composer, and prints ``{"removed": [ids]}``. Both run on the host, like ``make db-*``, with ``AITU_DATABASE_DIR`` set.
"""

from __future__ import annotations

import argparse
import io
import json
import sys

PREFIX = "09 trial"
COMPOSER = "09 trial composer"
#: ``(printed title, opus, number, genre, review)``; the genre is the folder of the library the skeleton would have given.
WORKS = (
    ("NOCTURNE", "Op. 9", "No. 2", "Nocturnes", False),
    ("NOCTURNE", "Op. 27", "No. 1", "Nocturnes", False),
    ("MAZURKA", "Op. 7", "No. 1", "Mazurkas", False),
    ("MAZURKA", "Op. 17", "No. 4", "Mazurkas", True),
)


def _fixture_ids() -> list[str]:
    """The projects that are this fixture's: title starts with "09 trial" and a classical row of the fixture's composer."""
    from sqlalchemy import select  # noqa: PLC0415

    from aitu_backend.db.database import session  # noqa: PLC0415
    from aitu_backend.db.models import ClassicalWork, Project  # noqa: PLC0415

    with session() as db:
        return list(
            db.scalars(
                select(Project.id)
                .join(ClassicalWork, ClassicalWork.project_id == Project.id)
                .where(Project.title.startswith(PREFIX), ClassicalWork.composer == COMPOSER)
            )
        )


def remove() -> list[str]:
    from aitu_backend.storage import bundle  # noqa: PLC0415

    found = _fixture_ids()
    for project_id in found:
        bundle.delete_project(project_id)
    return found


def _work(index: int, title: str, opus: str, number: str, genre: str, review: bool):  # noqa: ANN202
    from aitu_backend.skeleton.model import Pos, Printed, Work  # noqa: PLC0415 - loads the skeleton package

    return Work(
        index=index,
        start=Pos(10 + index * 4, 1),
        end=Pos(13 + index * 4, 4),
        printed=Printed(title=title, opus=opus, number=number, composer=COMPOSER),
        review=review,
        derived={"composer": COMPOSER, "composer_source": "folder", "genre": genre, "genre_source": "title"},
    )


def _pdf(title: str) -> bytes:
    import pymupdf  # noqa: PLC0415

    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), title)
        return doc.tobytes()


#: The keys of the right hand, and their names in the sheet.
KEYS, NAMES = (72, 76, 79, 84), ("C5", "E5", "G5", "C6")


def _sheet(index: int) -> str:
    """The sheet of the written notes, as F1 text (40 ms a frame: a quarter is 12 frames)."""
    rows = ["F1 frames frameMs=40 quarterMs=480 printed=1", "key=0 clefs: R=treble L=bass"]
    for step in range(16):
        frame = step * 12
        if step % 4 == 0 and step:
            rows.append(f"f{frame} bar")
        left = "L: G2:1  " if step % 4 == 0 else ""
        rows.append(f"f{frame}  {left}R: {NAMES[(index + step) % 4]}:4")
    return "\n".join([*rows, "f192 bar"]) + "\n"


def add() -> dict:
    from aitu_backend.db import users  # noqa: PLC0415 - after the arguments
    from aitu_backend.db.database import session  # noqa: PLC0415
    from aitu_backend.db.models import ClassicalWork  # noqa: PLC0415
    from aitu_backend.library import classical  # noqa: PLC0415
    from aitu_backend.part_sheet import store  # noqa: PLC0415
    from aitu_backend.pdf_piece import piece  # noqa: PLC0415
    from aitu_backend.transcription import pipeline  # noqa: PLC0415
    from aitu_backend.transcription.engine import NoteEvent  # noqa: PLC0415

    remove()
    owner = users.ensure_master_user()
    made: list[dict] = []
    for index, (title, opus, number, genre, review) in enumerate(WORKS, start=1):
        work = _work(index, title, opus, number, genre, review)
        name = f"{PREFIX} {classical.display_title(work)}"
        # A real upload (a one-page PDF with no music), so that the Source step opens as for a work read from a book.
        made_piece = piece.ingest(io.BytesIO(_pdf(name)), f"{PREFIX}-{index}.pdf", owner_id=owner, title=name)
        project_id, part_id = made_piece.project_id, made_piece.part_id
        # Four bars: the right hand plays four notes a bar over one long note of the left. The last work has no sheet, so the
        # page shows it without its opening.
        events = [
            NoteEvent(midi_note=KEYS[(index + step) % 4], start=step * 0.48, end=step * 0.48 + 0.4, hand="right") for step in range(16)
        ]
        events += [NoteEvent(midi_note=43, start=bar * 1.92, end=bar * 1.92 + 1.8, hand="left") for bar in range(4)]
        pipeline.save_note_events(part_id, events, 8.0, name)
        if index < len(WORKS):
            store.save(part_id, _sheet(index), store.Record(source="algorithm", hands_revision=1, quarter_ms=480.0, printed=True))
        row_id = classical.file_work(project_id, work, f"{PREFIX}/{COMPOSER}/{genre.lower()}-{index}.pdf")
        with session() as db:  # the folder name is kept as written: a name is title-cased only when it is read from print
            row = db.get(ClassicalWork, row_id)
            if row is not None:
                row.composer = COMPOSER
        made.append(
            {
                "id": project_id,
                "partId": part_id,
                "title": name,
                "genre": genre,
                "opus": opus,
                "number": number,
                "review": review,
            }
        )
    order = {entry.row.project_id: place for place, entry in enumerate(classical.works_of(owner))}
    made.sort(key=lambda one: order.get(one["id"], 0))
    return {"ids": [one["id"] for one in made], "works": made}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add")
    commands.add_parser("remove")
    args = parser.parse_args(argv)
    if args.command == "add":
        print(json.dumps(add()))
    else:
        print(json.dumps({"removed": remove()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
