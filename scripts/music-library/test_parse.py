"""Parser, schema and popularity checks. No network."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import build_library
import popularity
from common import (
    FIXTURES,
    USER_AGENT,
    parse_album,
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
        self.assertEqual(first.artist_paths, ("/artists/bee-gees",))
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
        self.assertEqual(first.artist_paths, ("/artists/soundtrack",))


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


if __name__ == "__main__":
    unittest.main()
