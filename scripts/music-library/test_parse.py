"""Parser, schema and popularity checks. No network."""

from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import build_library
import popularity
from common import (
    FIXTURES,
    USER_AGENT,
    DownloadProgress,
    SiteBlocked,
    VisitQueue,
    download_many,
    parse_album,
    parse_artist,
    parse_song,
    parse_week,
    raw_relative,
    read_html,
    source_from_raw,
    source_path,
)

STAYIN = "/singles/bee-gees/stayin-alive"
GIVE = "/singles/pitbull/give-me-everything"
WEEK = "/singles-chart/1978-02-11"
FOLKLORE = "/albums/taylor-swift/folklore"
FEVER = "/albums/soundtrack/saturday-night-fever"
ALBUM_WEEK = "/album-chart/1978-02-11"


def load(path: str) -> str:
    return read_html(FIXTURES / path)


class ParseTests(unittest.TestCase):
    def test_source_path_keeps_the_path_of_a_full_url(self) -> None:
        self.assertEqual(
            source_path("https://musicchartsarchive.com/albums/soundtrack/saturday-night-fever"),
            "/albums/soundtrack/saturday-night-fever",
        )

    def test_raw_path_splits_weeks_by_year(self) -> None:
        relative = raw_relative(WEEK)
        self.assertEqual(relative, Path("singles-chart/1978/1978-02-11.html"))
        root = FIXTURES
        # The fixture tree uses the same layout as raw/.
        self.assertEqual(source_from_raw(root / relative, root), WEEK)
        self.assertEqual(raw_relative("/1970s"), Path("decades/1970s.html"))
        self.assertEqual(raw_relative("/artists/bee-gees"), Path("artists/bee-gees.html"))

    def test_user_agent(self) -> None:
        self.assertEqual(USER_AGENT, "AImpromptuMusicLibrary/1.0 (personal local archive)")

    def test_stayin_alive(self) -> None:
        page = parse_song(load("singles/bee-gees/stayin-alive.html"), STAYIN)
        self.assertEqual(page.title, "Stayin' Alive")
        self.assertEqual(page.artist_paths, ("/artists/bee-gees",))
        self.assertEqual(page.album_path, FEVER)
        self.assertIsNotNone(page.lyrics)
        assert page.lyrics is not None
        self.assertIn(
            "Well, you can tell by the way I use my walk,\nI'm a woman's man: no time to talk.",
            page.lyrics,
        )
        history = {(row.chart_date, row.position) for row in page.history}
        self.assertIn(("1977-12-10", 65), history)
        self.assertIn(("1978-02-11", 1), history)
        self.assertTrue(all(row.chart_path.startswith("/singles-chart/") for row in page.history))
        self.assertEqual(page.printed_peak, 1)
        self.assertEqual(page.printed_weeks, 27)

    def test_give_me_everything_artists_are_the_links_only(self) -> None:
        page = parse_song(load("singles/pitbull/give-me-everything.html"), GIVE)
        self.assertEqual(page.title, "Give Me Everything")
        self.assertEqual(page.artist_paths, ("/artists/pitbull", "/artists/ne-yo"))
        joined = " ".join(page.artist_paths)
        self.assertNotIn("afrojack", joined)
        self.assertNotIn("nayer", joined)

    def test_art_garfunkel_row_has_one_artist_link(self) -> None:
        page = parse_week(load("singles-chart/1978/1978-02-11.html"), WEEK)
        self.assertEqual(page.kind, "singles")
        self.assertEqual(page.chart_date, "1978-02-11")
        self.assertEqual(len(page.rows), 50)
        first = page.rows[0]
        self.assertEqual(first.position, 1)
        self.assertEqual(first.entity_path, STAYIN)
        self.assertEqual(first.title, "Stayin' Alive")
        self.assertEqual(first.artist_paths, ("/artists/bee-gees",))
        self.assertEqual(first.artist_names, ("Bee Gees",))
        row = next(item for item in page.rows if item.position == 33)
        self.assertEqual(row.entity_path, "/singles/art-garfunkel/what-a-wonderful-world")
        self.assertEqual(row.artist_paths, ("/artists/art-garfunkel",))

    def test_folklore_tracks(self) -> None:
        page = parse_album(load("albums/taylor-swift/folklore.html"), FOLKLORE)
        self.assertEqual(page.title, "Folklore")
        self.assertEqual(page.release_date, "2020-07-24")
        self.assertEqual(page.artist_paths, ("/artists/taylor-swift",))
        self.assertEqual(len(page.tracks), 17)
        titles = [track.title for track in page.tracks]
        self.assertNotIn("Physical bonus track", titles)
        self.assertFalse(any("bonus" in title.lower() for title in titles))
        exile = page.tracks[3]
        self.assertEqual(exile.printed_number, 4)
        self.assertEqual(exile.title, "Exile")
        self.assertNotIn("featuring", exile.title.lower())
        self.assertEqual(exile.song_path, "/singles/taylor-swift/exile")
        lakes = page.tracks[16]
        self.assertEqual(lakes.position, 17)
        self.assertEqual(lakes.printed_number, 17)
        self.assertEqual(lakes.title, "The Lakes")
        self.assertIsNone(lakes.song_path)

    def test_saturday_night_fever_restarts_numbers(self) -> None:
        page = parse_album(load("albums/soundtrack/saturday-night-fever.html"), FEVER)
        self.assertEqual(page.title, "Saturday Night Fever")
        self.assertIsNone(page.release_date)
        self.assertEqual(page.artist_paths, ("/artists/soundtrack",))
        self.assertNotIn("/artists/yvonne-elliman", page.artist_paths)
        self.assertNotIn("/artists/bee-gees", page.artist_paths)
        numbers = [track.printed_number for track in page.tracks]
        self.assertEqual(numbers[:5], [1, 2, 3, 4, 5])
        self.assertEqual(numbers[5], 1)
        self.assertGreater(page.tracks[5].position, 5)
        first = page.tracks[0]
        self.assertEqual(first.title, "Stayin' Alive")
        self.assertEqual(first.song_path, STAYIN)
        unlinked = next(track for track in page.tracks if track.title == "A Fifth Of Beethoven")
        self.assertIsNone(unlinked.song_path)
        self.assertEqual(unlinked.printed_number, 1)

    def test_album_chart_row_uses_a_full_url(self) -> None:
        html = load("album-chart/1978/1978-02-11.html")
        self.assertIn(
            'href="https://musicchartsarchive.com/albums/soundtrack/saturday-night-fever"',
            html,
        )
        page = parse_week(html, ALBUM_WEEK)
        self.assertEqual(page.kind, "albums")
        self.assertEqual(len(page.rows), 50)
        first = page.rows[0]
        self.assertEqual(first.position, 1)
        self.assertEqual(first.entity_path, FEVER)
        self.assertEqual(first.title, "Saturday Night Fever")
        self.assertEqual(first.artist_paths, ("/artists/soundtrack",))
        self.assertEqual(first.artist_names, ("Soundtrack",))

    def test_artist_page_year_is_the_cell_beside_the_link(self) -> None:
        html = """
        <h1 id="page-title">Bee Gees</h1>
        <table class="chart-table">
          <tr>
            <td><a href="/singles/bee-gees/stayin-alive">Stayin' Alive</a></td>
            <td>#1</td>
            <td>1979</td>
          </tr>
          <tr>
            <td><a href="/singles/bee-gees/stayin-alive">Stayin' Alive</a></td>
            <td>#1</td>
            <td>1977</td>
          </tr>
          <tr><td>Not a link</td><td>#4</td><td>1975</td></tr>
        </table>
        """
        page = parse_artist(html, "/artists/bee-gees")
        self.assertEqual(page.name, "Bee Gees")
        self.assertEqual(
            [(item.entity_path, item.year) for item in page.years],
            [(STAYIN, 1979), (STAYIN, 1977)],
        )


class SchemaTests(unittest.TestCase):
    def test_empty_raw_folder_creates_the_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            raw.mkdir()
            db = root / "library.sqlite"
            self.assertEqual(build_library.build(raw, db), 0)
            self.assertEqual(build_library.build(raw, db), 0)
            connection = build_library.connect(db)
            try:
                names = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
                    )
                }
                for name in (
                    "region",
                    "artist",
                    "artist_name",
                    "song",
                    "song_artist",
                    "album",
                    "album_artist",
                    "album_track",
                    "chart",
                    "chart_week",
                    "ranking",
                    "popularity",
                    "import_note",
                    "song_decade",
                    "album_decade",
                ):
                    self.assertIn(name, names)
                self.assertFalse(any("genre" in name or "tag" in name for name in names))
                song_columns = [row[1] for row in connection.execute("PRAGMA table_info(song)")]
                self.assertNotIn("genre", song_columns)
                self.assertEqual(
                    [row[0] for row in connection.execute("SELECT code FROM region")],
                    ["worldwide"],
                )
                self.assertEqual(
                    [row[0] for row in connection.execute("SELECT kind FROM chart ORDER BY kind")],
                    ["albums", "singles"],
                )
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM song").fetchone()[0],
                    0,
                )
                region_id = connection.execute("SELECT id FROM region").fetchone()[0]
                for year, decade in (
                    (1978, "70s"),
                    (2004, "00s"),
                    (2017, "10s"),
                    (2024, "20s"),
                    (None, None),
                ):
                    connection.execute("DELETE FROM song")
                    connection.execute(
                        """
                        INSERT INTO song (source_path, title, year, region_id)
                        VALUES ('/singles/example/song', 'Song', ?, ?)
                        """,
                        (year, region_id),
                    )
                    stored = connection.execute("SELECT decade FROM song_decade").fetchone()[0]
                    self.assertEqual(stored, decade)
            finally:
                connection.close()

    def test_raw_html_fills_the_examples_and_a_second_run_does_not_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            shutil.copytree(FIXTURES, raw)
            (raw / "singles-chart" / "2011").mkdir(parents=True)
            (raw / "singles-chart" / "2011" / "2011-05-21.html").write_text(
                """
                <table class="chart-table">
                  <tr><td>1</td>
                    <td><a href="/singles/pitbull/give-me-everything">Give Me Everything</a></td>
                    <td><a href="/artists/pitbull">Pitbull</a></td><td></td></tr>
                </table>
                """,
                encoding="utf-8",
            )
            (raw / "album-chart" / "2020").mkdir(parents=True)
            (raw / "album-chart" / "2020" / "2020-08-01.html").write_text(
                """
                <table class="chart-table">
                  <tr><td>1</td>
                    <td><a href="/albums/taylor-swift/folklore">Folklore</a></td>
                    <td><a href="/artists/taylor-swift">Taylor Swift</a></td><td></td></tr>
                </table>
                """,
                encoding="utf-8",
            )
            artists = raw / "artists"
            artists.mkdir()
            (artists / "bee-gees.html").write_text(
                """
                <h1 id="page-title">Bee Gees</h1>
                <table class="chart-table">
                  <tr><td><a href="/singles/bee-gees/stayin-alive">Stayin' Alive</a></td>
                    <td>#1</td><td>1979</td></tr>
                  <tr><td><a href="/singles/bee-gees/stayin-alive">Stayin' Alive</a></td>
                    <td>#1</td><td>1977</td></tr>
                </table>
                """,
                encoding="utf-8",
            )
            (artists / "soundtrack.html").write_text(
                """
                <h1 id="page-title">Soundtrack</h1>
                <table class="chart-table">
                  <tr><td><a href="/albums/soundtrack/saturday-night-fever">Saturday Night Fever</a></td>
                    <td>#1</td><td>1977</td></tr>
                </table>
                """,
                encoding="utf-8",
            )
            (artists / "pitbull.html").write_text(
                '<h1 id="page-title">Pitbull</h1>', encoding="utf-8"
            )
            (artists / "ne-yo.html").write_text(
                '<h1 id="page-title">Ne-Yo</h1>', encoding="utf-8"
            )
            (artists / "taylor-swift.html").write_text(
                """
                <h1 id="page-title">Taylor Swift</h1>
                <table class="chart-table">
                  <tr><td><a href="/albums/taylor-swift/folklore">Folklore</a></td>
                    <td>#1</td><td>1999</td></tr>
                </table>
                """,
                encoding="utf-8",
            )
            db = Path(tmp) / "library.sqlite"
            self.assertGreater(build_library.build(raw, db), 0)
            first = _example_snapshot(db)
            self.assertEqual(first[0], (1977, "Saturday Night Fever"))
            self.assertEqual(first[1], (1977,))
            self.assertEqual([row[0] for row in first[2]], ["Pitbull", "Ne-Yo"])
            self.assertEqual(first[3], ("2020-07-24", 2020, 17))
            self.assertEqual(first[4], 1)
            self.assertIn("1977", first[6])
            self.assertIn("1979", first[6])
            self.assertIn("stored 1977", first[6])
            self.assertGreater(build_library.build(raw, db), 0)
            self.assertEqual(_example_snapshot(db), first)


def _example_snapshot(db: Path) -> tuple:
    connection = build_library.connect(db)
    try:
        stayin = connection.execute(
            """
            SELECT s.year, a.title
            FROM song AS s LEFT JOIN album AS a ON a.id = s.album_id
            WHERE s.source_path = ?
            """,
            (STAYIN,),
        ).fetchone()
        fever_year = connection.execute(
            "SELECT year FROM album WHERE source_path = ?",
            (FEVER,),
        ).fetchone()
        give = connection.execute(
            """
            SELECT n.name FROM song_artist AS link
            JOIN artist_name AS n ON n.artist_id = link.artist_id AND n.is_default = 1
            JOIN song AS s ON s.id = link.song_id
            WHERE s.source_path = ?
            ORDER BY link.position
            """,
            (GIVE,),
        ).fetchall()
        folklore = connection.execute(
            """
            SELECT release_date, year,
              (SELECT COUNT(*) FROM album_track AS t WHERE t.album_id = album.id)
            FROM album WHERE source_path = ?
            """,
            (FOLKLORE,),
        ).fetchone()
        regions = connection.execute("SELECT COUNT(*) FROM region").fetchone()[0]
        songs = connection.execute("SELECT COUNT(*) FROM song").fetchone()[0]
        note = connection.execute(
            """
            SELECT message FROM import_note
            WHERE source_path = ? AND message LIKE 'artist pages give years%'
            """,
            (STAYIN,),
        ).fetchone()
        return (stayin, fever_year, give, folklore, regions, songs, note[0] if note else None)
    finally:
        connection.close()


class PopularityTests(unittest.TestCase):
    def test_examples_from_the_plan(self) -> None:
        # The plan's section 8 says about 97, about 78 and about 46.
        # One decimal place is what the table stores.
        thirty = popularity.popularity([1] * 30)
        ten = popularity.popularity([1] * 10)
        one = popularity.popularity([1])
        self.assertEqual(thirty, 97.0)
        self.assertEqual(ten, 77.9)
        self.assertEqual(one, 45.7)
        self.assertEqual(round(thirty), 97)
        self.assertEqual(round(ten), 78)
        self.assertEqual(round(one), 46)

    def test_position_worse_than_100_adds_nothing(self) -> None:
        self.assertEqual(popularity.points(101), 0.0)
        self.assertEqual(popularity.popularity([101, 200]), 0.0)
        self.assertGreater(popularity.points(100), 0.0)
        only_outside = popularity.popularity([1, 150])
        self.assertEqual(only_outside, popularity.popularity([1]))

    def test_time_range_drops_weeks_outside_it(self) -> None:
        # A time range is not stored. Weeks outside it do not change the score.
        weeks = [("1976-12-10", 65), ("1978-02-11", 1), ("1980-01-01", 20)]
        inside = popularity.positions_in_range(weeks, "1977-01-01", "1979-12-31")
        self.assertEqual(inside, [1])
        self.assertEqual(popularity.popularity(inside), 45.7)
        all_positions = popularity.positions_in_range(weeks, None, None)
        self.assertEqual(len(all_positions), 3)
        self.assertNotEqual(
            popularity.popularity(inside), popularity.popularity(all_positions)
        )
        # A position worse than 100 is still a week. It adds nothing to the score.
        outside_top = [("1978-01-01", 101), ("1978-01-08", 1)]
        counted = popularity.positions_in_range(outside_top, None, None)
        self.assertEqual(len(counted), 2)
        self.assertEqual(min(counted), 1)
        self.assertEqual(popularity.popularity(counted), popularity.popularity([1]))

    def test_all_weeks_scores_replace_the_previous_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "library.sqlite"
            connection = build_library.connect(db)
            try:
                build_library.create_schema(connection)
                build_library.seed(connection)
                region_id = connection.execute(
                    "SELECT id FROM region WHERE code = 'worldwide'"
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO song (source_path, title, region_id) VALUES (?, ?, ?)",
                    ("/singles/example/one", "One", region_id),
                )
                connection.execute(
                    "INSERT INTO album (source_path, title, region_id) VALUES (?, ?, ?)",
                    ("/albums/example/none", "None", region_id),
                )
                song_id = connection.execute(
                    "SELECT id FROM song WHERE source_path = ?",
                    ("/singles/example/one",),
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO chart_week (chart_date) VALUES ('1978-02-11')"
                )
                week_id = connection.execute(
                    "SELECT id FROM chart_week WHERE chart_date = '1978-02-11'"
                ).fetchone()[0]
                chart_id = connection.execute(
                    "SELECT id FROM chart WHERE kind = 'singles'"
                ).fetchone()[0]
                connection.execute(
                    """
                    INSERT INTO ranking (chart_id, chart_week_id, position, song_id)
                    VALUES (?, ?, 1, ?)
                    """,
                    (chart_id, week_id, song_id),
                )
                connection.commit()
                songs, albums = popularity.write_all_weeks(connection)
                self.assertEqual((songs, albums), (1, 1))
                song_score = connection.execute(
                    "SELECT score FROM popularity WHERE entity_kind = 'song'"
                ).fetchone()[0]
                album_score = connection.execute(
                    "SELECT score FROM popularity WHERE entity_kind = 'album'"
                ).fetchone()[0]
                self.assertEqual(song_score, 45.7)
                self.assertEqual(album_score, 0.0)
                connection.execute(
                    "INSERT INTO chart_week (chart_date) VALUES ('1978-02-18')"
                )
                week2 = connection.execute(
                    "SELECT id FROM chart_week WHERE chart_date = '1978-02-18'"
                ).fetchone()[0]
                connection.execute(
                    """
                    INSERT INTO ranking (chart_id, chart_week_id, position, song_id)
                    VALUES (?, ?, 1, ?)
                    """,
                    (chart_id, week2, song_id),
                )
                connection.commit()
                popularity.write_all_weeks(connection)
                rows = connection.execute(
                    "SELECT entity_kind, score FROM popularity ORDER BY entity_kind"
                ).fetchall()
                self.assertEqual([row[0] for row in rows], ["album", "song"])
                self.assertEqual(rows[0][1], 0.0)
                self.assertGreater(rows[1][1], song_score)
                quiet = popularity.describe(
                    connection, "/singles/example/one", "1977-01-01", "1977-12-31"
                )
                self.assertEqual(quiet.score, 0.0)
                self.assertEqual(quiet.week_count, 0)
                self.assertIsNone(quiet.best_position)
                stored_after_range = connection.execute(
                    "SELECT score FROM popularity WHERE entity_kind = 'song'"
                ).fetchone()[0]
                self.assertEqual(stored_after_range, rows[1][1])
            finally:
                connection.close()
            code = popularity.main(
                [
                    "--db",
                    str(db),
                    "--from",
                    "1977-01-01",
                    "--to",
                    "1977-12-31",
                    "--show",
                    "/singles/example/one",
                ]
            )
            self.assertEqual(code, 0)
            connection = build_library.connect(db)
            try:
                still = connection.execute(
                    "SELECT score FROM popularity WHERE entity_kind = 'song'"
                ).fetchone()[0]
                self.assertEqual(still, stored_after_range)
            finally:
                connection.close()


class QueueTests(unittest.TestCase):
    def test_saved_page_is_not_fetched_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.sqlite"
            seen: list[str] = []

            def fetch(url: str):
                seen.append(url)
                return 200, b"<html>ok</html>", None

            items = [("song", "/singles/bee-gees/stayin-alive")]
            download_many(
                items,
                workers=2,
                interval=0,
                manifest_path=manifest,
                root=root,
                fetch=fetch,
                retry_waits=(),
            )
            self.assertEqual(len(seen), 1)
            saved = root / ".music-library" / "raw" / raw_relative(items[0][1])
            self.assertEqual(saved.read_bytes(), b"<html>ok</html>")
            download_many(
                items,
                workers=2,
                interval=0,
                manifest_path=manifest,
                root=root,
                fetch=fetch,
                retry_waits=(),
            )
            self.assertEqual(len(seen), 1)
            self.assertEqual(saved.read_bytes(), b"<html>ok</html>")

    def test_workers_fetch_each_url_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seen: list[str] = []
            lock = threading.Lock()

            def fetch(url: str):
                with lock:
                    seen.append(url)
                return 200, b"ok", None

            items = [("song", f"/singles/artist/song-{index}") for index in range(20)]
            download_many(
                items,
                workers=8,
                interval=0,
                manifest_path=root / "manifest.sqlite",
                root=root,
                fetch=fetch,
                retry_waits=(),
            )
            self.assertEqual(sorted(seen), sorted({url for url in seen}))
            self.assertEqual(len(seen), 20)

    def test_claimed_row_is_fetched_on_the_next_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.sqlite"
            queue = VisitQueue(manifest, root)
            try:
                queue.enqueue([("song", "/singles/artist/left-behind")], refresh=False)
                claimed = queue.claim()
                self.assertIsNotNone(claimed)
            finally:
                queue.close()
            seen: list[str] = []
            download_many(
                [("song", "/singles/artist/left-behind")],
                workers=1,
                interval=0,
                manifest_path=manifest,
                root=root,
                fetch=lambda url: seen.append(url) or (200, b"ok", None),
                retry_waits=(),
            )
            self.assertEqual(len(seen), 1)

    def test_block_stops_and_keeps_the_saved_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.sqlite"
            calls = {"n": 0}

            def fetch(url: str):
                calls["n"] += 1
                if url.endswith("/singles/artist/kept"):
                    return 200, b"kept", None
                return 429, b"", "HTTP 429"

            with self.assertRaises(SiteBlocked):
                download_many(
                    [
                        ("song", "/singles/artist/kept"),
                        ("song", "/singles/artist/blocked"),
                    ],
                    workers=1,
                    interval=0,
                    manifest_path=manifest,
                    root=root,
                    fetch=fetch,
                    retry_waits=(0, 0, 0),
                )
            kept = root / ".music-library" / "raw" / raw_relative("/singles/artist/kept")
            self.assertEqual(kept.read_bytes(), b"kept")
            blocked = root / ".music-library" / "raw" / raw_relative("/singles/artist/blocked")
            self.assertFalse(blocked.exists())
            # One saved page, then the blocked page plus three retries.
            self.assertEqual(calls["n"], 5)

    def test_progress_file_counts_a_saved_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            progress = DownloadProgress(
                root / "progress.txt",
                workers=2,
                resume_command="python3 scripts/music-library/download_entities.py --workers 30",
            )
            download_many(
                [("song", "/singles/bee-gees/stayin-alive")],
                workers=1,
                interval=0,
                manifest_path=root / "manifest.sqlite",
                root=root,
                fetch=lambda url: (200, b"ok", None),
                retry_waits=(),
                progress=progress,
                stage="songs",
            )
            text = (root / "progress.txt").read_text(encoding="utf-8")
            self.assertIn("stage: songs", text)
            self.assertIn("songs_saved: 1", text)
            self.assertIn("stage_pending: 0", text)
            self.assertIn("download_entities.py --workers 30", text)


if __name__ == "__main__":
    unittest.main()
