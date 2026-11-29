"""Read library.sqlite and print the comparisons from the plan's section 9.

This does not change rows. A difference between the printed peak and the best
stored position is a sample, not a failure of the build. Missing example rows
are a failure, because Phase 4 is finished only when those examples hold.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from common import LIBRARY_DB, RAW, parse_album, parse_song, read_html, source_from_raw

STAYIN = "/singles/bee-gees/stayin-alive"
GIVE = "/singles/pitbull/give-me-everything"
FOLKLORE = "/albums/taylor-swift/folklore"


def check(db: Path, raw: Path) -> tuple[str, bool]:
    if not db.is_file():
        return f"No database at {db}.", False
    connection = sqlite3.connect(db)
    connection.row_factory = sqlite3.Row
    try:
        lines: list[str] = []
        ok = True
        ok = _counts(connection, lines) and ok
        ok = _schema(connection, lines) and ok
        ok = _regions(connection, lines) and ok
        ok = _stayin(connection, lines) and ok
        ok = _give(connection, lines) and ok
        ok = _folklore(connection, lines) and ok
        _notes(connection, lines)
        _peaks(connection, raw, lines)
    finally:
        connection.close()
    return "\n".join(lines), ok


def _counts(connection: sqlite3.Connection, lines: list[str]) -> bool:
    def count(sql: str) -> int:
        return int(connection.execute(sql).fetchone()[0])

    lines.append(f"artists: {count('SELECT COUNT(*) FROM artist')}")
    lines.append(f"songs: {count('SELECT COUNT(*) FROM song')}")
    lines.append(f"albums: {count('SELECT COUNT(*) FROM album')}")
    lines.append(f"weeks: {count('SELECT COUNT(*) FROM chart_week')}")
    lines.append(f"rankings: {count('SELECT COUNT(*) FROM ranking')}")
    lines.append(
        "songs with lyrics: "
        + str(count("SELECT COUNT(*) FROM song WHERE lyrics IS NOT NULL AND lyrics != ''"))
    )
    lines.append(f"songs with a year: {count('SELECT COUNT(*) FROM song WHERE year IS NOT NULL')}")
    lines.append(
        f"songs with an album: {count('SELECT COUNT(*) FROM song WHERE album_id IS NOT NULL')}"
    )
    lines.append(
        "albums with a release date: "
        + str(count("SELECT COUNT(*) FROM album WHERE release_date IS NOT NULL"))
    )
    return True


def _schema(connection: sqlite3.Connection, lines: list[str]) -> bool:
    names = [
        row[0]
        for row in connection.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type IN ('table', 'view')
              AND (lower(name) LIKE '%genre%' OR lower(name) LIKE '%tag%')
            """
        )
    ]
    columns = [row[1] for row in connection.execute("PRAGMA table_info(song)")]
    ok = not names and "genre" not in columns
    lines.append(
        "schema: no genre column and no tag table"
        if ok
        else f"schema: unexpected genre or tag objects: {names or columns}"
    )
    return ok


def _regions(connection: sqlite3.Connection, lines: list[str]) -> bool:
    songs = connection.execute(
        """
        SELECT COUNT(*) FROM song AS s
        JOIN region AS r ON r.id = s.region_id
        WHERE r.code != 'worldwide'
        """
    ).fetchone()[0]
    albums = connection.execute(
        """
        SELECT COUNT(*) FROM album AS a
        JOIN region AS r ON r.id = a.region_id
        WHERE r.code != 'worldwide'
        """
    ).fetchone()[0]
    ok = songs == 0 and albums == 0
    lines.append(
        "region: worldwide on every song and album"
        if ok
        else f"region: {songs} songs and {albums} albums are not worldwide"
    )
    return ok


def _stayin(connection: sqlite3.Connection, lines: list[str]) -> bool:
    row = connection.execute(
        """
        SELECT s.id, s.year, s.lyrics, a.title AS album_title
        FROM song AS s
        LEFT JOIN album AS a ON a.id = s.album_id
        WHERE s.source_path = ?
        """,
        (STAYIN,),
    ).fetchone()
    if row is None:
        lines.append("Stayin' Alive: missing")
        return False
    artists = _names(connection, "song", row["id"])
    ranks = {
        item["chart_date"]: item["position"]
        for item in connection.execute(
            """
            SELECT w.chart_date, r.position
            FROM ranking AS r
            JOIN chart_week AS w ON w.id = r.chart_week_id
            JOIN chart AS c ON c.id = r.chart_id
            WHERE r.song_id = ? AND c.kind = 'singles'
            """,
            (row["id"],),
        )
    }
    problems = []
    if row["year"] != 1977:
        problems.append(f"year {row['year']}")
    if artists != ["Bee Gees"]:
        problems.append(f"artists {artists}")
    if row["album_title"] != "Saturday Night Fever":
        problems.append(f"album {row['album_title']}")
    if ranks.get("1977-12-10") != 65:
        problems.append(f"1977-12-10 is {ranks.get('1977-12-10')}")
    if ranks.get("1978-02-11") != 1:
        problems.append(f"1978-02-11 is {ranks.get('1978-02-11')}")
    if not row["lyrics"]:
        problems.append("lyrics empty")
    lines.append(
        "Stayin' Alive: ok" if not problems else "Stayin' Alive: " + "; ".join(problems)
    )
    return not problems


def _give(connection: sqlite3.Connection, lines: list[str]) -> bool:
    row = connection.execute(
        "SELECT id FROM song WHERE source_path = ?",
        (GIVE,),
    ).fetchone()
    if row is None:
        lines.append("Give Me Everything: missing")
        return False
    artists = _names(connection, "song", row["id"])
    ok = artists == ["Pitbull", "Ne-Yo"]
    lines.append(
        "Give Me Everything: Pitbull, Ne-Yo"
        if ok
        else f"Give Me Everything: artists {artists}"
    )
    return ok


def _folklore(connection: sqlite3.Connection, lines: list[str]) -> bool:
    row = connection.execute(
        "SELECT id, release_date, year FROM album WHERE source_path = ?",
        (FOLKLORE,),
    ).fetchone()
    if row is None:
        lines.append("Folklore: missing")
        return False
    tracks = connection.execute(
        """
        SELECT position, title, song_id
        FROM album_track
        WHERE album_id = ?
        ORDER BY position
        """,
        (row["id"],),
    ).fetchall()
    last = tracks[-1] if tracks else None
    bonus = [track["title"] for track in tracks if "physical bonus" in track["title"].lower()]
    problems = []
    if row["release_date"] != "2020-07-24":
        problems.append(f"release date {row['release_date']}")
    if row["year"] != 2020:
        problems.append(f"year {row['year']}")
    if len(tracks) != 17:
        problems.append(f"{len(tracks)} tracks")
    if last is None or last["position"] != 17 or last["title"] != "The Lakes" or last["song_id"] is not None:
        problems.append(f"last track {tuple(last) if last else None}")
    if bonus:
        problems.append(f"bonus kept {bonus}")
    lines.append("Folklore: ok" if not problems else "Folklore: " + "; ".join(problems))
    return not problems


def _names(connection: sqlite3.Connection, kind: str, entity_id: int) -> list[str]:
    table = "song_artist" if kind == "song" else "album_artist"
    column = "song_id" if kind == "song" else "album_id"
    rows = connection.execute(
        f"""
        SELECT n.name
        FROM {table} AS link
        JOIN artist_name AS n ON n.artist_id = link.artist_id AND n.is_default = 1
        WHERE link.{column} = ?
        ORDER BY link.position
        """,
        (entity_id,),
    ).fetchall()
    return [row["name"] for row in rows]


def _notes(connection: sqlite3.Connection, lines: list[str]) -> None:
    count = connection.execute("SELECT COUNT(*) FROM import_note").fetchone()[0]
    lines.append(f"import_note: {count}")


def _peaks(connection: sqlite3.Connection, raw: Path, lines: list[str]) -> None:
    """The first differences between a printed peak and the best stored position."""
    differences: list[str] = []
    # singles/{artist}/{song}.html and albums/{artist}/{album}.html
    files = list(raw.glob("singles/*/*.html")) if raw.exists() else []
    files.extend(raw.glob("albums/*/*.html") if raw.exists() else [])
    for file_path in sorted(files):
        if len(differences) >= 10:
            break
        path = source_from_raw(file_path, raw)
        html = read_html(file_path)
        if path.startswith("/singles/"):
            page = parse_song(html, path)
            kind = "song"
        else:
            page = parse_album(html, path)
            kind = "album"
        if page.printed_peak is None:
            continue
        best = _best_position(connection, kind, path)
        if best is None or best == page.printed_peak:
            continue
        differences.append(f"{path}: printed {page.printed_peak}, stored best {best}")
    if differences:
        lines.append("printed peak differences (sample, not a failure):")
        lines.extend(differences)
    else:
        lines.append("printed peak differences: none")


def _best_position(connection: sqlite3.Connection, kind: str, path: str) -> int | None:
    if kind == "song":
        sql = """
            SELECT MIN(r.position)
            FROM ranking AS r
            JOIN song AS s ON s.id = r.song_id
            WHERE s.source_path = ?
        """
    else:
        sql = """
            SELECT MIN(r.position)
            FROM ranking AS r
            JOIN album AS a ON a.id = r.album_id
            WHERE a.source_path = ?
        """
    row = connection.execute(sql, (path,)).fetchone()
    if row is None or row[0] is None:
        return None
    return int(row[0])


def main() -> None:
    parser = argparse.ArgumentParser(description="Check the music library database.")
    parser.add_argument("--db", type=Path, default=LIBRARY_DB)
    parser.add_argument("--raw", type=Path, default=RAW)
    args = parser.parse_args()
    report, ok = check(args.db, args.raw)
    print(report)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
