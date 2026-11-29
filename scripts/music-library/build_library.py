"""Create library.sqlite from the saved HTML.

An empty raw folder still creates the tables and the decade views. The reference
rows (worldwide, singles, albums) are written, and the entity tables stay empty.
When raw HTML is present, the rows of plan section 7.2 are filled from it.
A second run deletes the previous rows and writes them again.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from common import (
    LIBRARY_DB,
    RAW,
    is_album,
    is_artist,
    is_song,
    parse_album,
    parse_artist,
    parse_song,
    parse_week,
    raw_relative,
    read_html,
    source_from_raw,
)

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


class _Entity:
    def __init__(self, title: str, artists: list[str]) -> None:
        self.title = title
        self.artists = artists
        self.lyrics: str | None = None
        self.album: str | None = None
        self.release_date: str | None = None
        self.year: int | None = None
        self.tracks: tuple = ()
        self.from_page = False


class _Library:
    def __init__(self) -> None:
        self.artists: dict[str, str] = {}
        self.songs: dict[str, _Entity] = {}
        self.albums: dict[str, _Entity] = {}
        self.history: dict[tuple[str, str, str], int] = {}
        self.weeks: list[tuple[str, str, str, int, str]] = []
        self.years: dict[tuple[str, str], set[int]] = {}
        self.notes: list[tuple[str, str, str]] = []

    def artist(self, path: str, label: str | None) -> None:
        if not is_artist(path):
            return
        current = self.artists.get(path)
        if current is None:
            self.artists[path] = label or ""
        elif label and not current:
            self.artists[path] = label

    def _add(self, table: dict[str, _Entity], path: str, title: str, artists: list[str]) -> _Entity:
        row = table.get(path)
        if row is None:
            row = _Entity(title, artists)
            table[path] = row
            return row
        if title and not row.title:
            row.title = title
        if artists and not row.artists and not row.from_page:
            row.artists = artists
        return row

    def song_from_week(self, path: str, title: str, artists: list[tuple[str, str]]) -> None:
        if not is_song(path):
            return
        self._add(self.songs, path, title, self._remember_artists(artists))

    def album_from_week(self, path: str, title: str, artists: list[tuple[str, str]]) -> None:
        if not is_album(path):
            return
        self._add(self.albums, path, title, self._remember_artists(artists))

    def _remember_artists(self, artists: list[tuple[str, str]]) -> list[str]:
        ordered: list[str] = []
        for artist_path, name in artists:
            self.artist(artist_path, name)
            if artist_path not in ordered:
                ordered.append(artist_path)
        return ordered

    def note(self, kind: str, path: str, message: str) -> None:
        self.notes.append((kind, path, message))

    def add_history(self, kind: str, path: str, chart_date: str, position: int) -> None:
        key = (kind, chart_date, path)
        previous = self.history.get(key)
        if previous is None:
            self.history[key] = position
            return
        if previous != position:
            self.note(
                "song" if kind == "singles" else "album",
                path,
                f"chart history lists {chart_date} at {previous} and at {position}; "
                f"stored {previous}",
            )

    def add_year(self, kind: str, path: str, year: int) -> None:
        self.years.setdefault((kind, path), set()).add(year)


def _pairs(paths: tuple[str, ...], names: tuple[str, ...]) -> list[tuple[str, str]]:
    paired: list[tuple[str, str]] = []
    for index, path in enumerate(paths):
        name = names[index] if index < len(names) else ""
        paired.append((path, name))
    return paired


def _read_weeks(library: _Library, raw: Path) -> int:
    files = sorted(raw.glob("singles-chart/*/*.html"))
    files.extend(sorted(raw.glob("album-chart/*/*.html")))
    total = len(files)
    for index, file_path in enumerate(files, start=1):
        source = source_from_raw(file_path, raw)
        try:
            page = parse_week(read_html(file_path), source)
        except (OSError, ValueError) as exc:
            library.note("week", source, f"week page was not read: {exc}")
            continue
        for row in page.rows:
            people = _pairs(row.artist_paths, row.artist_names)
            if is_song(row.entity_path):
                library.song_from_week(row.entity_path, row.title, people)
            elif is_album(row.entity_path):
                library.album_from_week(row.entity_path, row.title, people)
            library.weeks.append(
                (page.kind, page.chart_date, row.entity_path, row.position, page.source_path)
            )
        if index == total or index % 500 == 0:
            _progress(f"week pages {index} of {total}")
    return total


def _read_songs(library: _Library, raw: Path) -> int:
    paths = sorted(library.songs)
    total = len(paths)
    read = 0
    for index, path in enumerate(paths, start=1):
        file_path = raw / _relative(path)
        if not file_path.is_file():
            continue
        try:
            page = parse_song(read_html(file_path), path)
        except OSError as exc:
            library.note("song", path, f"song page was not read: {exc}")
            continue
        read += 1
        song = library.songs[path]
        if page.title:
            song.title = page.title
        song.lyrics = page.lyrics
        song.from_page = True
        song.artists = []
        for artist_path, name in _pairs(page.artist_paths, page.artist_names):
            library.artist(artist_path, name)
            if artist_path not in song.artists:
                song.artists.append(artist_path)
        if page.album_path and is_album(page.album_path):
            library.album_from_week(page.album_path, page.album_title or "", [])
            song.album = page.album_path
        for row in page.history:
            if row.chart_path.startswith("/singles-chart/"):
                library.add_history("singles", path, row.chart_date, row.position)
        if index == total or index % 500 == 0:
            _progress(f"song pages {index} of {total}")
    return read


def _read_albums(library: _Library, raw: Path) -> int:
    paths = sorted(library.albums)
    total = len(paths)
    read = 0
    for index, path in enumerate(paths, start=1):
        file_path = raw / _relative(path)
        if not file_path.is_file():
            continue
        try:
            page = parse_album(read_html(file_path), path)
        except OSError as exc:
            library.note("album", path, f"album page was not read: {exc}")
            continue
        read += 1
        album = library.albums[path]
        if page.title:
            album.title = page.title
        album.release_date = page.release_date
        album.tracks = page.tracks
        album.from_page = True
        album.artists = []
        for artist_path, name in _pairs(page.artist_paths, page.artist_names):
            library.artist(artist_path, name)
            if artist_path not in album.artists:
                album.artists.append(artist_path)
        if page.release_date and len(page.release_date) >= 4 and page.release_date[:4].isdigit():
            album.year = int(page.release_date[:4])
        for row in page.history:
            if row.chart_path.startswith("/album-chart/"):
                library.add_history("albums", path, row.chart_date, row.position)
        if index == total or index % 500 == 0:
            _progress(f"album pages {index} of {total}")
    return read


def _read_artists(library: _Library, raw: Path) -> int:
    paths = sorted(library.artists)
    total = len(paths)
    read = 0
    for index, path in enumerate(paths, start=1):
        file_path = raw / _relative(path)
        if not file_path.is_file():
            continue
        try:
            page = parse_artist(read_html(file_path), path)
        except OSError as exc:
            library.note("artist", path, f"artist page was not read: {exc}")
            continue
        read += 1
        if page.name:
            library.artists[path] = page.name
        for item in page.years:
            if is_song(item.entity_path) and item.entity_path in library.songs:
                library.add_year("song", item.entity_path, item.year)
            elif is_album(item.entity_path) and item.entity_path in library.albums:
                library.add_year("album", item.entity_path, item.year)
        if index == total or index % 500 == 0:
            _progress(f"artist pages {index} of {total}")
    return read


def _apply_years(library: _Library) -> None:
    for (kind, path), years in library.years.items():
        if kind == "song":
            entity = library.songs.get(path)
        else:
            entity = library.albums.get(path)
            if entity is not None and entity.year is not None:
                continue
        if entity is None or not years:
            continue
        chosen = min(years)
        entity.year = chosen
        if len(years) > 1:
            listed = ", ".join(str(year) for year in sorted(years))
            library.note(
                kind,
                path,
                f"artist pages give years {listed}; stored {chosen}",
            )


def _apply_weeks(library: _Library) -> None:
    for kind, chart_date, path, position, week_path in library.weeks:
        if kind == "singles":
            if path not in library.songs:
                continue
            entity_kind = "song"
        else:
            if path not in library.albums:
                continue
            entity_kind = "album"
        key = (kind, chart_date, path)
        history_position = library.history.get(key)
        if history_position is None:
            library.history[key] = position
            library.note(
                entity_kind,
                path,
                f"chart history has no row for {chart_date}; "
                f"week page {week_path} position {position} was stored",
            )
        elif history_position != position:
            library.note(
                entity_kind,
                path,
                f"week page {week_path} position {position} differs from "
                f"chart history position {history_position}; history was kept",
            )


def _relative(source: str) -> Path:
    return raw_relative(source)


def _progress(line: str) -> None:
    print(line, flush=True)


def _insert(connection: sqlite3.Connection, library: _Library) -> None:
    region_id = connection.execute("SELECT id FROM region").fetchone()[0]
    charts = {kind: chart_id for kind, chart_id in connection.execute("SELECT kind, id FROM chart")}
    artist_ids = {path: index for index, path in enumerate(sorted(library.artists), start=1)}
    album_ids = {path: index for index, path in enumerate(sorted(library.albums), start=1)}
    song_ids = {path: index for index, path in enumerate(sorted(library.songs), start=1)}

    connection.executemany(
        "INSERT INTO artist (id, source_path) VALUES (?, ?)",
        [(artist_id, path) for path, artist_id in sorted(artist_ids.items(), key=lambda item: item[1])],
    )
    connection.executemany(
        """
        INSERT INTO artist_name (artist_id, name, is_default)
        VALUES (?, ?, 1)
        """,
        [
            (artist_ids[path], library.artists[path] or _fallback_name(path),  )
            for path in sorted(artist_ids)
        ],
    )
    for path, name in library.artists.items():
        if not name:
            library.note("artist", path, "no artist page heading; the name is the path")

    connection.executemany(
        """
        INSERT INTO album (id, source_path, title, release_date, year, region_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                album_ids[path],
                path,
                album.title or _fallback_name(path),
                album.release_date,
                album.year,
                region_id,
            )
            for path, album in sorted(library.albums.items())
        ],
    )
    for path, album in library.albums.items():
        if not album.title:
            library.note("album", path, "no page heading; the title is the path")
    connection.executemany(
        "INSERT INTO album_artist (album_id, artist_id, position) VALUES (?, ?, ?)",
        [
            (album_ids[path], artist_ids[artist_path], position)
            for path, album in library.albums.items()
            for position, artist_path in enumerate(album.artists, start=1)
            if artist_path in artist_ids
        ],
    )
    connection.executemany(
        """
        INSERT INTO song (id, source_path, title, year, lyrics, album_id, region_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                song_ids[path],
                path,
                song.title or _fallback_name(path),
                song.year,
                song.lyrics,
                album_ids.get(song.album) if song.album else None,
                region_id,
            )
            for path, song in sorted(library.songs.items())
        ],
    )
    for path, song in library.songs.items():
        if not song.title:
            library.note("song", path, "no page heading; the title is the path")
    connection.executemany(
        "INSERT INTO song_artist (song_id, artist_id, position) VALUES (?, ?, ?)",
        [
            (song_ids[path], artist_ids[artist_path], position)
            for path, song in library.songs.items()
            for position, artist_path in enumerate(song.artists, start=1)
            if artist_path in artist_ids
        ],
    )
    connection.executemany(
        """
        INSERT INTO album_track (album_id, position, printed_number, title, song_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                album_ids[path],
                track.position,
                track.printed_number,
                track.title,
                song_ids.get(track.song_path) if track.song_path else None,
            )
            for path, album in library.albums.items()
            for track in album.tracks
        ],
    )

    dates = sorted({chart_date for _kind, chart_date, _path in library.history})
    week_ids = {chart_date: index for index, chart_date in enumerate(dates, start=1)}
    connection.executemany(
        "INSERT INTO chart_week (id, chart_date) VALUES (?, ?)",
        [(week_id, chart_date) for chart_date, week_id in week_ids.items()],
    )
    ranking_rows = []
    for (kind, chart_date, path), position in sorted(library.history.items()):
        if kind == "singles":
            song_id = song_ids.get(path)
            album_id = None
            if song_id is None:
                continue
        else:
            song_id = None
            album_id = album_ids.get(path)
            if album_id is None:
                continue
        ranking_rows.append(
            (charts[kind], week_ids[chart_date], position, song_id, album_id)
        )
    connection.executemany(
        """
        INSERT INTO ranking (chart_id, chart_week_id, position, song_id, album_id)
        VALUES (?, ?, ?, ?, ?)
        """,
        ranking_rows,
    )
    connection.executemany(
        "INSERT INTO import_note (entity_kind, source_path, message) VALUES (?, ?, ?)",
        sorted(set(library.notes)),
    )


def _fallback_name(path: str) -> str:
    slug = path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
    return slug or path


def fill(connection: sqlite3.Connection, raw: Path) -> None:
    """Read raw HTML into the empty tables. The caller commits."""
    library = _Library()
    weeks = _read_weeks(library, raw)
    songs = _read_songs(library, raw)
    albums = _read_albums(library, raw)
    artists = _read_artists(library, raw)
    _apply_years(library)
    _apply_weeks(library)
    _progress("writing rows")
    _insert(connection, library)
    _progress(
        f"weeks read {weeks}; song pages {songs}; album pages {albums}; "
        f"artist pages {artists}; songs {len(library.songs)}; "
        f"albums {len(library.albums)}; artists {len(library.artists)}; "
        f"rankings {len(library.history)}; import_note {len(set(library.notes))}"
    )


def build(raw: Path, db: Path) -> int:
    """Create the schema and fill it. Return how many HTML files were read."""
    connection = connect(db)
    try:
        connection.execute("PRAGMA synchronous = OFF")
        create_schema(connection)
        clear_rows(connection)
        seed(connection)
        html_files = 0
        if raw.exists():
            html_files = sum(1 for _path in raw.rglob("*.html"))
        if html_files:
            fill(connection, raw)
        connection.commit()
    finally:
        connection.close()
    return html_files


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the music library database.")
    parser.add_argument("--raw", type=Path, default=RAW)
    parser.add_argument("--db", type=Path, default=LIBRARY_DB)
    args = parser.parse_args()
    html_files = build(args.raw, args.db)
    if html_files:
        print(f"Wrote {args.db} from {html_files} HTML files.")
    else:
        print("Schema is ready. The raw folder has no HTML, so the tables are empty.")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
