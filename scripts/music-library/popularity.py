"""Popularity from chart positions.

The formula is copied from the app plan, section 15.6. The library plan, section 8,
keeps the same weights and sets N to 100. A position worse than N adds nothing.
The score is rounded to one decimal place.

Running this file writes the all-weeks score of every song and every album into
the popularity table, for the region worldwide. A time range is printed and is
not stored. build_library.py deletes the popularity rows, so this command runs
again after a build.
"""

from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from common import LIBRARY_DB

N = 100
SUM_WEIGHT = 0.6
PEAK_WEIGHT = 0.4
SATURATION = 10.0


def points(position: int, n: int = N) -> float:
    """The points of one week at this position. Zero when the position is outside 1..N."""
    if position < 1 or position > n:
        return 0.0
    return ((n + 1 - position) / n) ** 2


def popularity(positions: list[int], n: int = N) -> float:
    """P for these positions, rounded to one decimal place.

    positions are the chart positions inside the chosen time range. The caller
    drops the weeks that are outside the range before calling this function.
    """
    counted = [position for position in positions if 1 <= position <= n]
    if not counted:
        return 0.0
    total = sum(points(position, n) for position in counted)
    best = min(counted)
    peak = ((n + 1 - best) / n) ** 3
    score = 100.0 * (
        SUM_WEIGHT * (1.0 - math.exp(-total / SATURATION)) + PEAK_WEIGHT * peak
    )
    return round(score, 1)


def positions_in_range(
    weeks: list[tuple[str, int]],
    start: str | None = None,
    end: str | None = None,
) -> list[int]:
    """Positions whose chart date is inside the inclusive range.

    A missing start or end leaves that side open. The date is YYYY-MM-DD, so
    text order is date order.
    """
    chosen: list[int] = []
    for chart_date, position in weeks:
        if start is not None and chart_date < start:
            continue
        if end is not None and chart_date > end:
            continue
        chosen.append(position)
    return chosen


def _date(value: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use a real date, YYYY-MM-DD.") from error
    return value


@dataclass(frozen=True)
class Summary:
    title: str
    source_path: str
    entity_kind: str
    score: float
    best_position: int | None
    week_count: int
    range_label: str


def range_label(start: str | None, end: str | None) -> str:
    if start is None and end is None:
        return "all weeks"
    left = start if start is not None else "the first week"
    right = end if end is not None else "the last week"
    return f"{left} to {right}"


def _weeks_for(connection: sqlite3.Connection, entity_kind: str, entity_id: int) -> list[tuple[str, int]]:
    if entity_kind == "song":
        column = "r.song_id"
        chart_kind = "singles"
    else:
        column = "r.album_id"
        chart_kind = "albums"
    rows = connection.execute(
        f"""
        SELECT w.chart_date, r.position
        FROM ranking AS r
        JOIN chart_week AS w ON w.id = r.chart_week_id
        JOIN chart AS c ON c.id = r.chart_id
        WHERE {column} = ? AND c.kind = ?
        ORDER BY w.chart_date
        """,
        (entity_id, chart_kind),
    )
    return [(str(chart_date), int(position)) for chart_date, position in rows]


def _all_weeks(connection: sqlite3.Connection, entity_kind: str) -> dict[int, list[tuple[str, int]]]:
    """Every song or album, including one with no ranking."""
    if entity_kind == "song":
        table = "song"
        column = "r.song_id"
        chart_kind = "singles"
    else:
        table = "album"
        column = "r.album_id"
        chart_kind = "albums"
    weeks: dict[int, list[tuple[str, int]]] = {
        int(row[0]): [] for row in connection.execute(f"SELECT id FROM {table}")
    }
    rows = connection.execute(
        f"""
        SELECT {column}, w.chart_date, r.position
        FROM ranking AS r
        JOIN chart_week AS w ON w.id = r.chart_week_id
        JOIN chart AS c ON c.id = r.chart_id
        WHERE {column} IS NOT NULL AND c.kind = ?
        ORDER BY w.chart_date
        """,
        (chart_kind,),
    )
    for entity_id, chart_date, position in rows:
        weeks.setdefault(int(entity_id), []).append((str(chart_date), int(position)))
    return weeks


def _summary_from_weeks(
    title: str,
    source_path: str,
    entity_kind: str,
    weeks: list[tuple[str, int]],
    start: str | None,
    end: str | None,
) -> Summary:
    positions = positions_in_range(weeks, start, end)
    best = min(positions) if positions else None
    return Summary(
        title=title,
        source_path=source_path,
        entity_kind=entity_kind,
        score=popularity(positions),
        best_position=best,
        week_count=len(positions),
        range_label=range_label(start, end),
    )


def describe(
    connection: sqlite3.Connection,
    source_path: str,
    start: str | None = None,
    end: str | None = None,
) -> Summary:
    """Score, best position and week count for one source path. Does not write."""
    if source_path.startswith("/singles/"):
        entity_kind = "song"
        table = "song"
    elif source_path.startswith("/albums/"):
        entity_kind = "album"
        table = "album"
    else:
        raise ValueError(f"A source path starts with /singles/ or /albums/: {source_path}")
    row = connection.execute(
        f"SELECT id, title FROM {table} WHERE source_path = ?",
        (source_path,),
    ).fetchone()
    if row is None:
        raise ValueError(f"No {entity_kind} at {source_path}")
    entity_id, title = int(row[0]), str(row[1])
    return _summary_from_weeks(
        title,
        source_path,
        entity_kind,
        _weeks_for(connection, entity_kind, entity_id),
        start,
        end,
    )


def stored_score(
    connection: sqlite3.Connection, entity_kind: str, source_path: str
) -> float | None:
    table = "song" if entity_kind == "song" else "album"
    row = connection.execute(
        f"""
        SELECT p.score
        FROM popularity AS p
        JOIN {table} AS e ON e.id = p.entity_id
        JOIN region AS g ON g.id = p.region_id
        WHERE p.entity_kind = ? AND e.source_path = ? AND g.code = 'worldwide'
        """,
        (entity_kind, source_path),
    ).fetchone()
    if row is None:
        return None
    return round(float(row[0]), 1)


def write_all_weeks(connection: sqlite3.Connection) -> tuple[int, int]:
    """Replace the popularity rows with the all-weeks score of every song and album.

    A song uses the singles rankings. An album uses the album rankings. The
    region is worldwide. An entity with no ranking inside 1..100 is stored as 0.
    """
    region = connection.execute("SELECT id FROM region WHERE code = 'worldwide'").fetchone()
    if region is None:
        raise ValueError("The region worldwide is missing.")
    region_id = int(region[0])
    rows: list[tuple[str, int, int, float]] = []
    for entity_kind in ("song", "album"):
        for entity_id, weeks in _all_weeks(connection, entity_kind).items():
            rows.append(
                (entity_kind, entity_id, region_id, popularity(positions_in_range(weeks)))
            )
    connection.execute("DELETE FROM popularity")
    connection.executemany(
        """
        INSERT INTO popularity (entity_kind, entity_id, region_id, score)
        VALUES (?, ?, ?, ?)
        """,
        rows,
    )
    connection.commit()
    songs = sum(1 for kind, _entity_id, _region_id, _score in rows if kind == "song")
    albums = len(rows) - songs
    return songs, albums


def format_summary(summary: Summary, stored: float | None) -> str:
    best = "none" if summary.best_position is None else str(summary.best_position)
    lines = [
        summary.title,
        f"source path: {summary.source_path}",
        f"range: {summary.range_label}",
        f"score: {summary.score}",
        f"best position: {best}",
        f"week count: {summary.week_count}",
    ]
    if summary.range_label == "all weeks":
        if stored is None:
            lines.append("stored: not written")
        else:
            lines.append(f"stored: {stored}")
    else:
        lines.append("stored: no (a time range is not written)")
    return "\n".join(lines)


def _print_range(
    connection: sqlite3.Connection, start: str | None, end: str | None
) -> None:
    """Print every song and album that has a week inside the range. Does not write."""
    print(f"time range {range_label(start, end)}: not stored")
    printed = 0
    lines: list[tuple[float, str, str]] = []
    for entity_kind, table in (("song", "song"), ("album", "album")):
        titles = {
            int(row[0]): (str(row[1]), str(row[2]))
            for row in connection.execute(f"SELECT id, source_path, title FROM {table}")
        }
        for entity_id, weeks in _all_weeks(connection, entity_kind).items():
            source_path, title = titles[entity_id]
            summary = _summary_from_weeks(title, source_path, entity_kind, weeks, start, end)
            if summary.week_count == 0:
                continue
            best = "none" if summary.best_position is None else str(summary.best_position)
            lines.append(
                (
                    summary.score,
                    source_path,
                    f"{summary.score}\t{best}\t{summary.week_count}\t{source_path}\t{title}",
                )
            )
    lines.sort(key=lambda item: (-item[0], item[1]))
    print("score\tbest position\tweek count\tsource path\ttitle")
    for _score, _path, line in lines:
        print(line)
        printed += 1
    print(f"printed: {printed}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write all-weeks popularity, or print a time range."
    )
    parser.add_argument("--db", type=Path, default=LIBRARY_DB)
    parser.add_argument("--from", dest="start", type=_date, default=None)
    parser.add_argument("--to", dest="end", type=_date, default=None)
    parser.add_argument(
        "--show",
        action="append",
        default=[],
        metavar="SOURCE_PATH",
        help="Print this song or album. Repeat for more than one.",
    )
    args = parser.parse_args(argv)
    if args.start is not None and args.end is not None and args.start > args.end:
        print("--from is after --to.", file=sys.stderr)
        return 1
    if not args.db.is_file():
        print(f"No database at {args.db}.", file=sys.stderr)
        return 1

    ranged = args.start is not None or args.end is not None
    connection = sqlite3.connect(args.db)
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        if not ranged:
            songs, albums = write_all_weeks(connection)
            print(f"Wrote all-weeks popularity: {songs} songs, {albums} albums, region worldwide.")
        if args.show:
            blocks: list[str] = []
            for source_path in args.show:
                summary = describe(connection, source_path, args.start, args.end)
                stored = None
                if summary.range_label == "all weeks":
                    stored = stored_score(connection, summary.entity_kind, source_path)
                    if stored is None or stored != summary.score:
                        print(
                            f"{source_path}: stored {stored}, calculated {summary.score}.",
                            file=sys.stderr,
                        )
                        return 1
                blocks.append(format_summary(summary, stored))
            print("\n\n".join(blocks))
        elif ranged:
            _print_range(connection, args.start, args.end)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
