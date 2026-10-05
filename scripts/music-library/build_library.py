"""Create library.sqlite from the plan's section 7.2.

Phase 1 creates the tables and the decade views. An empty raw folder is valid:
the reference rows (worldwide, singles, albums) are written, and the entity
tables stay empty. Filling those tables from raw HTML is Phase 4. A second run
deletes the previous rows and writes the same reference rows again.
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from common import LIBRARY_DB, RAW

SCHEMA = """
CREATE TABLE IF NOT EXISTS region (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS artist (
    id INTEGER PRIMARY KEY,
    source_path TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS artist_name (
    id INTEGER PRIMARY KEY,
    artist_id INTEGER NOT NULL REFERENCES artist(id),
    name TEXT NOT NULL,
    is_default INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS album (
    id INTEGER PRIMARY KEY,
    source_path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    release_date TEXT,
    year INTEGER,
    region_id INTEGER NOT NULL REFERENCES region(id)
);

CREATE TABLE IF NOT EXISTS album_artist (
    album_id INTEGER NOT NULL REFERENCES album(id),
    artist_id INTEGER NOT NULL REFERENCES artist(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (album_id, artist_id)
);

CREATE TABLE IF NOT EXISTS song (
    id INTEGER PRIMARY KEY,
    source_path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    year INTEGER,
    lyrics TEXT,
    album_id INTEGER REFERENCES album(id),
    region_id INTEGER NOT NULL REFERENCES region(id)
);

CREATE TABLE IF NOT EXISTS song_artist (
    song_id INTEGER NOT NULL REFERENCES song(id),
    artist_id INTEGER NOT NULL REFERENCES artist(id),
    position INTEGER NOT NULL,
    PRIMARY KEY (song_id, artist_id)
);

CREATE TABLE IF NOT EXISTS album_track (
    album_id INTEGER NOT NULL REFERENCES album(id),
    position INTEGER NOT NULL,
    printed_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    song_id INTEGER REFERENCES song(id),
    PRIMARY KEY (album_id, position)
);

CREATE TABLE IF NOT EXISTS chart (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS chart_week (
    id INTEGER PRIMARY KEY,
    chart_date TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS ranking (
    id INTEGER PRIMARY KEY,
    chart_id INTEGER NOT NULL REFERENCES chart(id),
    chart_week_id INTEGER NOT NULL REFERENCES chart_week(id),
    position INTEGER NOT NULL,
    song_id INTEGER REFERENCES song(id),
    album_id INTEGER REFERENCES album(id),
    CHECK (
        (song_id IS NOT NULL AND album_id IS NULL)
        OR (song_id IS NULL AND album_id IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS popularity (
    entity_kind TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL REFERENCES region(id),
    score REAL NOT NULL,
    PRIMARY KEY (entity_kind, entity_id, region_id),
    CHECK (entity_kind IN ('song', 'album'))
);

CREATE TABLE IF NOT EXISTS import_note (
    id INTEGER PRIMARY KEY,
    entity_kind TEXT NOT NULL,
    source_path TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ranking_song_week
    ON ranking(chart_id, chart_week_id, song_id) WHERE song_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ranking_album_week
    ON ranking(chart_id, chart_week_id, album_id) WHERE album_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ranking_song_lookup ON ranking(song_id, chart_week_id);
CREATE INDEX IF NOT EXISTS ranking_album_lookup ON ranking(album_id, chart_week_id);
CREATE INDEX IF NOT EXISTS song_title ON song(title);
CREATE INDEX IF NOT EXISTS artist_name_name ON artist_name(name);

CREATE VIEW IF NOT EXISTS song_decade AS
SELECT
    id AS song_id,
    year,
    CASE
        WHEN year IS NULL THEN NULL
        ELSE printf('%02ds', ((year % 100) / 10) * 10)
    END AS decade
FROM song;

CREATE VIEW IF NOT EXISTS album_decade AS
SELECT
    id AS album_id,
    year,
    CASE
        WHEN year IS NULL THEN NULL
        ELSE printf('%02ds', ((year % 100) / 10) * 10)
    END AS decade
FROM album;
"""

TABLES = (
    "ranking",
    "popularity",
    "album_track",
    "song_artist",
    "album_artist",
    "import_note",
    "song",
    "album",
    "artist_name",
    "artist",
    "chart_week",
    "chart",
    "region",
)


def connect(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)


def clear_rows(connection: sqlite3.Connection) -> None:
    for table in TABLES:
        connection.execute(f"DELETE FROM {table}")


def seed(connection: sqlite3.Connection) -> None:
    connection.execute("INSERT INTO region (code) VALUES ('worldwide')")
    connection.execute("INSERT INTO chart (kind) VALUES ('singles')")
    connection.execute("INSERT INTO chart (kind) VALUES ('albums')")


def build(raw: Path, db: Path) -> int:
    """Create the schema. Return how many HTML files were left for Phase 4."""
    connection = connect(db)
    try:
        create_schema(connection)
        clear_rows(connection)
        seed(connection)
        connection.commit()
    finally:
        connection.close()
    if not raw.exists():
        return 0
    return sum(1 for _path in raw.rglob("*.html"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the music library database.")
    parser.add_argument("--raw", type=Path, default=RAW)
    parser.add_argument("--db", type=Path, default=LIBRARY_DB)
    args = parser.parse_args()
    html_files = build(args.raw, args.db)
    if html_files:
        print(
            f"Schema is ready. {html_files} HTML files are on disk. "
            "Writing rows is Phase 4."
        )
    else:
        print("Schema is ready. The raw folder has no HTML, so the tables are empty.")


if __name__ == "__main__":
    main()
