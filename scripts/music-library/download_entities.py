"""Download the song, artist and album pages named by decision D-7.

Week pages supply the first list. Saved song pages then add the album link and
any artist link that was not on the week page. Saved album pages add artist
links. A track link to a song that is not already in the list is not downloaded.
See Also is not followed. This is the Phase 3 command.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

from common import (
    LIBRARY,
    MANIFEST_PATH,
    RAW,
    DownloadProgress,
    SiteBlocked,
    is_album,
    is_artist,
    is_song,
    parse_album,
    parse_song,
    parse_week,
    raw_relative,
    read_html,
    source_from_raw,
    download_many,
)

ENTITY_WORKERS = 30
PROGRESS_PATH = LIBRARY / "phase3-progress.txt"
PID_PATH = LIBRARY / "phase3-download.pid"
RESUME = "python3 scripts/music-library/download_entities.py --workers 30"


def week_entities(progress: DownloadProgress | None = None) -> tuple[set[str], set[str], set[str]]:
    songs: set[str] = set()
    artists: set[str] = set()
    albums: set[str] = set()
    files = list(RAW.glob("singles-chart/*/*.html"))
    files.extend(RAW.glob("album-chart/*/*.html"))
    total = len(files)
    for index, file_path in enumerate(files, start=1):
        page = parse_week(read_html(file_path), source_from_raw(file_path))
        for row in page.rows:
            if is_song(row.entity_path):
                songs.add(row.entity_path)
            elif is_album(row.entity_path):
                albums.add(row.entity_path)
            artists.update(path for path in row.artist_paths if is_artist(path))
        if progress is not None and (index == total or index % 500 == 0):
            progress.note_line(
                "reading week pages",
                f"{index} of {total} week pages, "
                f"{len(songs)} songs, {len(albums)} albums, {len(artists)} artists",
            )
    return songs, artists, albums


def song_extras(songs: set[str]) -> tuple[set[str], set[str], int]:
    """Album paths, artist paths, and how many saved song pages have lyrics."""
    albums: set[str] = set()
    artists: set[str] = set()
    with_lyrics = 0
    for path in sorted(songs):
        file_path = RAW / raw_relative(path)
        if not file_path.is_file():
            continue
        page = parse_song(read_html(file_path), path)
        if page.album_path and is_album(page.album_path):
            albums.add(page.album_path)
        artists.update(artist for artist in page.artist_paths if is_artist(artist))
        if page.lyrics:
            with_lyrics += 1
    return albums, artists, with_lyrics


def album_artists(albums: set[str]) -> set[str]:
    found: set[str] = set()
    for path in sorted(albums):
        file_path = RAW / raw_relative(path)
        if not file_path.is_file():
            continue
        page = parse_album(read_html(file_path), path)
        found.update(artist for artist in page.artist_paths if is_artist(artist))
    return found


def saved_counts() -> dict[str, int]:
    if not MANIFEST_PATH.is_file():
        return {"song": 0, "artist": 0, "album": 0}
    connection = sqlite3.connect(MANIFEST_PATH)
    try:
        rows = connection.execute(
            """
            SELECT kind, COUNT(*)
            FROM manifest
            WHERE http_status = 200 AND kind IN ('song', 'artist', 'album')
            GROUP BY kind
            """
        ).fetchall()
    finally:
        connection.close()
    counts = {"song": 0, "artist": 0, "album": 0}
    for kind, count in rows:
        counts[kind] = count
    return counts


def pairs(kind: str, paths: set[str]) -> list[tuple[str, str]]:
    return [(kind, path) for path in sorted(paths)]


def running_pid() -> int | None:
    """The pid of a download that is still alive, or None."""
    if not PID_PATH.is_file():
        return None
    text = PID_PATH.read_text(encoding="utf-8").strip()
    if not text.isdigit():
        return None
    pid = int(text)
    if pid == os.getpid():
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    cmdline = Path(f"/proc/{pid}/cmdline")
    if not cmdline.is_file():
        return None
    if b"download_entities.py" not in cmdline.read_bytes():
        return None
    return pid


def print_status() -> None:
    """The progress file, then the counts in the manifest. Safe while a download runs."""
    alive = running_pid()
    if PROGRESS_PATH.is_file():
        print(PROGRESS_PATH.read_text(encoding="utf-8"), end="")
    else:
        print("No progress file yet.")
    if alive:
        print(f"process: running (pid {alive})")
    else:
        print("process: not running")
    counts = saved_counts()
    print(
        f"manifest: songs {counts['song']}, artists {counts['artist']}, albums {counts['album']}"
    )
    print(f"resume: {RESUME}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download songs, artists and albums.")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        default=ENTITY_WORKERS,
        help="How many pages to fetch at once. The 10 second delay is shared.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print the progress file and the saved counts. Does not download.",
    )
    args = parser.parse_args()
    if args.status:
        print_status()
        return
    alive = running_pid()
    if alive:
        print(f"Already running (pid {alive}).", file=sys.stderr)
        print(f"Progress: {PROGRESS_PATH}", file=sys.stderr)
        sys.exit(1)
    LIBRARY.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(f"{os.getpid()}\n", encoding="utf-8")
    progress = DownloadProgress(
        PROGRESS_PATH,
        workers=args.workers,
        resume_command=RESUME,
    )
    progress.set_counts(saved_counts())
    songs: set[str] = set()
    week_artists: set[str] = set()
    week_albums: set[str] = set()
    new_albums: set[str] = set()
    new_artists: set[str] = set()
    with_lyrics = 0
    try:
        songs, week_artists, week_albums = week_entities(progress)
        download_many(
            pairs("song", songs),
            refresh=args.refresh,
            workers=args.workers,
            progress=progress,
            stage="songs",
        )
        download_many(
            pairs("album", week_albums),
            refresh=args.refresh,
            workers=args.workers,
            progress=progress,
            stage="albums from weeks",
        )
        download_many(
            pairs("artist", week_artists),
            refresh=args.refresh,
            workers=args.workers,
            progress=progress,
            stage="artists from weeks",
        )
        progress.note_line("reading song pages", "looking for extra album and artist links")
        extra_albums, song_artists, with_lyrics = song_extras(songs)
        new_albums = extra_albums - week_albums
        download_many(
            pairs("album", new_albums),
            refresh=args.refresh,
            workers=args.workers,
            progress=progress,
            stage="extra albums",
        )
        progress.note_line("reading album pages", "looking for extra artist links")
        extra_artists = song_artists | album_artists(week_albums | extra_albums)
        new_artists = extra_artists - week_artists
        download_many(
            pairs("artist", new_artists),
            refresh=args.refresh,
            workers=args.workers,
            progress=progress,
            stage="extra artists",
        )
    except SiteBlocked as blocked:
        progress.blocked(blocked.url, blocked.status)
        print(
            f"Stopped. The site returned HTTP {blocked.status} for {blocked.url}.",
            file=sys.stderr,
        )
        print(
            "Saved files stay on disk. The same command continues from the pages that are missing.",
            file=sys.stderr,
        )
        print(f"Progress: {PROGRESS_PATH}", file=sys.stderr)
        print(f"Resume: {RESUME}", file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        progress.failed(f"{exc.__class__.__name__}: {exc}")
        raise
    counts = saved_counts()
    summary = (
        f"song pages saved: {counts['song']}; "
        f"artist pages saved: {counts['artist']}; "
        f"album pages saved: {counts['album']}; "
        f"song pages with lyrics: {with_lyrics}; "
        f"extra album links: {len(new_albums)}; "
        f"extra artist links: {len(new_artists)}"
    )
    progress.set_counts(counts)
    progress.finished(summary)
    print(summary.replace("; ", "\n"))


if __name__ == "__main__":
    main()
