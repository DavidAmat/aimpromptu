"""Download decade pages, year pages, and dated week pages.

Workers take URLs from the visit queue. A saved file with HTTP 200 is skipped.
The 10 second delay is shared, so 10 workers means 1 second between requests.
This is the Phase 2 command. It does not download song, artist or album pages.
"""

from __future__ import annotations

import argparse
import sys

from common import (
    DELAY_SECONDS,
    RAW,
    WORKERS,
    SiteBlocked,
    anchor_paths,
    is_album,
    is_artist,
    is_song,
    is_week,
    is_year,
    parse_week,
    raw_relative,
    read_html,
    source_from_raw,
    unique,
    download_many,
)

DECADES = ("/1970s", "/1980s", "/1990s", "/2000s", "/2010s", "/2020s")


def decade_items() -> list[tuple[str, str]]:
    return [("decade", path) for path in DECADES]


def paths_from(paths: list[str], html: str, keep) -> list[str]:
    found = [path for path in anchor_paths(html) if keep(path)]
    return unique(paths + found)


def saved_html(path: str) -> str | None:
    file_path = RAW / raw_relative(path)
    if not file_path.is_file():
        return None
    return read_html(file_path)


def collect_years() -> list[str]:
    years: list[str] = []
    for path in DECADES:
        html = saved_html(path)
        if html is None:
            continue
        years = paths_from(years, html, is_year)
    return years


def collect_weeks(years: list[str]) -> list[str]:
    weeks: list[str] = []
    for path in years:
        html = saved_html(path)
        if html is None:
            continue
        weeks = paths_from(weeks, html, is_week)
    return weeks


def print_counts() -> None:
    """The Phase 2 count. Hours use the week-page entities only, at 10 seconds each."""
    songs: set[str] = set()
    artists: set[str] = set()
    albums: set[str] = set()
    singles = 0
    album_weeks = 0
    for file_path in sorted(RAW.glob("singles-chart/*/*.html")):
        singles += 1
        _collect_week(file_path, songs, artists, albums)
    for file_path in sorted(RAW.glob("album-chart/*/*.html")):
        album_weeks += 1
        _collect_week(file_path, songs, artists, albums)
    pages = len(songs) + len(artists) + len(albums)
    pace = DELAY_SECONDS / WORKERS
    print(f"singles weeks: {singles}")
    print(f"album weeks: {album_weeks}")
    print(f"unique song paths: {len(songs)}")
    print(f"unique artist paths: {len(artists)}")
    print(f"unique album paths: {len(albums)}")
    print(
        f"Phase 3 estimate from week pages: {pages} pages, "
        f"{pages * DELAY_SECONDS / 3600:.1f} hours at {DELAY_SECONDS} seconds per page, "
        f"{pages * pace / 3600:.1f} hours with {WORKERS} workers"
    )
    print(
        "Song and album pages can add album and artist links that are not on a week page. "
        "Those extra pages are counted when Phase 3 reads the saved HTML."
    )


def _collect_week(file_path, songs: set[str], artists: set[str], albums: set[str]) -> None:
    page = parse_week(read_html(file_path), source_from_raw(file_path))
    for row in page.rows:
        if is_song(row.entity_path):
            songs.add(row.entity_path)
        elif is_album(row.entity_path):
            albums.add(row.entity_path)
        for artist in row.artist_paths:
            if is_artist(artist):
                artists.add(artist)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the chart weeks.")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Download a page again even when a status 200 file is already saved.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=WORKERS,
        help="How many pages to fetch at once. The 10 second delay is shared.",
    )
    args = parser.parse_args()
    try:
        download_many(decade_items(), refresh=args.refresh, workers=args.workers)
        years = collect_years()
        download_many([("year", path) for path in years], refresh=args.refresh, workers=args.workers)
        weeks = collect_weeks(years)
        download_many([("week", path) for path in weeks], refresh=args.refresh, workers=args.workers)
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
    print_counts()


if __name__ == "__main__":
    main()
