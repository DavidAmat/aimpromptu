"""Download the song, artist and album pages named by decision D-7.

Week pages supply the first list. Saved song pages then add the album link and
any artist link that was not on the week page. Saved album pages add artist
links. A track link to a song that is not already in the list is not downloaded.
See Also is not followed. This is the Phase 3 command.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys

from common import (
    MANIFEST_PATH,
    RAW,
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


def week_entities() -> tuple[set[str], set[str], set[str]]:
    songs: set[str] = set()
    artists: set[str] = set()
    albums: set[str] = set()
    files = list(RAW.glob("singles-chart/*/*.html"))
    files.extend(RAW.glob("album-chart/*/*.html"))
    for file_path in files:
        page = parse_week(read_html(file_path), source_from_raw(file_path))
        for row in page.rows:
            if is_song(row.entity_path):
                songs.add(row.entity_path)
            elif is_album(row.entity_path):
                albums.add(row.entity_path)
            artists.update(path for path in row.artist_paths if is_artist(path))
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Download songs, artists and albums.")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    songs, week_artists, week_albums = week_entities()
    try:
        download_many(pairs("song", songs), refresh=args.refresh)
        download_many(pairs("album", week_albums), refresh=args.refresh)
        download_many(pairs("artist", week_artists), refresh=args.refresh)
        extra_albums, song_artists, with_lyrics = song_extras(songs)
        new_albums = extra_albums - week_albums
        download_many(pairs("album", new_albums), refresh=args.refresh)
        extra_artists = song_artists | album_artists(week_albums | extra_albums)
        new_artists = extra_artists - week_artists
        download_many(pairs("artist", new_artists), refresh=args.refresh)
    except SiteBlocked as blocked:
        print(
            f"Stopped. The site returned HTTP {blocked.status} for {blocked.url}.",
            file=sys.stderr,
        )
        print(
            "Saved files stay on disk. The same command continues from the pages that are missing.",
            file=sys.stderr,
        )
        print(
            "Q-1: the recommended next step is a longer delay, then the same command.",
            file=sys.stderr,
        )
        sys.exit(2)
    counts = saved_counts()
    print(f"song pages saved: {counts['song']}")
    print(f"artist pages saved: {counts['artist']}")
    print(f"album pages saved: {counts['album']}")
    print(f"song pages with lyrics: {with_lyrics}")
    print(f"extra album links: {len(new_albums)}")
    print(f"extra artist links: {len(new_artists)}")


if __name__ == "__main__":
    main()
