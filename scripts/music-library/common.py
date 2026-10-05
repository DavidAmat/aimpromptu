"""Paths, the delay, the HTTP client, and the HTML parser.

The plan is context/implementations/02-private-web-app/public-library-build/.
These scripts use the Python standard library only. They do not import the app.
"""

from __future__ import annotations

import re
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LIBRARY = REPO / ".music-library"
RAW = LIBRARY / "raw"
MANIFEST_PATH = LIBRARY / "manifest.sqlite"
LIBRARY_DB = LIBRARY / "library.sqlite"
FIXTURES = HERE / "fixtures"

BASE = "https://musicchartsarchive.com"
USER_AGENT = "AImpromptuMusicLibrary/1.0 (personal local archive)"
DELAY_SECONDS = 10
RETRY_STATUSES = frozenset({403, 429, 503})
RETRY_WAITS = (60, 120, 240)

SONG_ARTIST = "field-name-field-song-artist"
SONG_ALBUM = "field-name-field-song-album"
SONG_LYRICS = "field-name-field-song-lyrics"
ALBUM_ARTIST = "field-name-field-album-artist"
ALBUM_RELEASE = "field-name-field-album-release"
ALBUM_TRACKS = "field-name-field-album-tracks"

_SITE_PREFIXES = (
    "https://musicchartsarchive.com",
    "http://musicchartsarchive.com",
)
_WEEK_PATH = re.compile(r"^/(singles-chart|album-chart)/(\d{4}-\d{2}-\d{2})$")
_YEAR_PATH = re.compile(r"^/(singles-charts|album-charts)/\d{4}$")
_DECADE_PATH = re.compile(r"^/(?:19|20)\d0s$")
_TRACK_NUMBER = re.compile(r"^\s*(\d+)\s*\.\s*(.*)$", re.DOTALL)
_PERFORMED = re.compile(r"\s*\((?:performed by|featuring)\b.*?\)\s*", re.IGNORECASE)
_PEAK = re.compile(
    r"Peak Position:\s*#(\d+).*?(?:Number of Weeks on Chart|Number of Weeks in Top 50):\s*(\d+)",
    re.DOTALL,
)
_DATE_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})")


class SiteBlocked(Exception):
    """The site answered 403, 429 or 503 after the retries. The download stops."""

    def __init__(self, url: str, status: int):
        self.url = url
        self.status = status
        super().__init__(f"HTTP {status} for {url}")


@dataclass(frozen=True)
class HistoryRow:
    chart_path: str
    chart_date: str
    position: int


@dataclass(frozen=True)
class TrackLine:
    position: int
    printed_number: int
    title: str
    song_path: str | None


@dataclass(frozen=True)
class WeekRow:
    position: int
    entity_path: str
    artist_paths: tuple[str, ...]


@dataclass(frozen=True)
class SongPage:
    source_path: str
    title: str
    artist_paths: tuple[str, ...]
    album_path: str | None
    lyrics: str | None
    history: tuple[HistoryRow, ...]
    printed_peak: int | None
    printed_weeks: int | None


@dataclass(frozen=True)
class AlbumPage:
    source_path: str
    title: str
    artist_paths: tuple[str, ...]
    release_date: str | None
    tracks: tuple[TrackLine, ...]
    history: tuple[HistoryRow, ...]
    printed_peak: int | None
    printed_weeks: int | None


@dataclass(frozen=True)
class WeekPage:
    source_path: str
    kind: str
    chart_date: str
    rows: tuple[WeekRow, ...]


def source_path(href: str | None) -> str | None:
    """A full URL or a relative link, as the path only, starting with /."""
    if not href:
        return None
    text = href.strip()
    for prefix in _SITE_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    if not text.startswith("/"):
        return None
    path = text.split("#", 1)[0].split("?", 1)[0]
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return path or None


def is_song(path: str) -> bool:
    return path.startswith("/singles/")


def is_album(path: str) -> bool:
    return path.startswith("/albums/")


def is_artist(path: str) -> bool:
    return path.startswith("/artists/")


def is_week(path: str) -> bool:
    return _WEEK_PATH.match(path) is not None


def is_year(path: str) -> bool:
    return _YEAR_PATH.match(path) is not None


def is_decade(path: str) -> bool:
    return _DECADE_PATH.match(path) is not None


def week_kind(path: str) -> str:
    """The chart kind stored in the database: singles or albums."""
    if path.startswith("/album-chart/"):
        return "albums"
    return "singles"


def chart_date(path: str) -> str:
    match = _WEEK_PATH.match(path)
    if not match:
        raise ValueError(f"not a week path: {path}")
    return match.group(2)


def raw_relative(path: str) -> Path:
    """The file under raw/ for a source path. Week files sit in the year folder."""
    body = path[1:] if path.startswith("/") else path
    if _DECADE_PATH.match("/" + body):
        return Path("decades") / f"{body}.html"
    match = _WEEK_PATH.match("/" + body)
    if match:
        kind, date = match.groups()
        return Path(kind) / date[:4] / f"{date}.html"
    return Path(body + ".html")


def source_from_raw(path: Path, raw_root: Path = RAW) -> str:
    """The site path for a file saved by raw_relative."""
    relative = path.resolve().relative_to(raw_root.resolve())
    parts = relative.parts
    if parts[0] == "decades":
        return "/" + Path(parts[-1]).stem
    if parts[0] in ("singles-chart", "album-chart"):
        return f"/{parts[0]}/{Path(parts[-1]).stem}"
    return "/" + relative.with_suffix("").as_posix()


def url_for(path: str) -> str:
    return BASE + path


def unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def anchor_paths(html: str) -> list[str]:
    """Every site path linked from the page, in order, without duplicates."""
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    return unique(parser.anchors)


def parse_song(html: str, path: str) -> SongPage:
    parser = _feed(html)
    artists = _paths(parser.field_links.get(SONG_ARTIST, []), is_artist)
    albums = _paths(parser.field_links.get(SONG_ALBUM, []), is_album)
    peak, weeks = printed_peak(html)
    return SongPage(
        source_path=path,
        title=parser.title,
        artist_paths=artists,
        album_path=albums[0] if albums else None,
        lyrics=parser.lyrics(),
        history=tuple(parser.history),
        printed_peak=peak,
        printed_weeks=weeks,
    )


def parse_album(html: str, path: str) -> AlbumPage:
    parser = _feed(html)
    artists = _paths(parser.field_links.get(ALBUM_ARTIST, []), is_artist)
    peak, weeks = printed_peak(html)
    return AlbumPage(
        source_path=path,
        title=parser.title,
        artist_paths=artists,
        release_date=parser.release_date(),
        tracks=tuple(parser.tracks()),
        history=tuple(parser.history),
        printed_peak=peak,
        printed_weeks=weeks,
    )


def parse_week(html: str, path: str) -> WeekPage:
    parser = _feed(html)
    return WeekPage(
        source_path=path,
        kind=week_kind(path),
        chart_date=chart_date(path),
        rows=tuple(parser.week_rows),
    )


def printed_peak(html: str) -> tuple[int | None, int | None]:
    """The peak and the week count printed on the page. They are not stored."""
    match = _PEAK.search(html)
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))


def read_html(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def connect_manifest(path: Path = MANIFEST_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS manifest (
            url TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            source_path TEXT NOT NULL,
            file_path TEXT,
            http_status INTEGER,
            fetched_at TEXT,
            error TEXT
        )
        """
    )
    connection.commit()
    return connection


def download_many(items: list[tuple[str, str]], *, refresh: bool = False) -> None:
    """Download (kind, source path) pairs, one at a time.

    A file already saved with HTTP 200 is skipped, unless refresh is set.
    On 403, 429 or 503 the URL is tried again after 60, 120 and 240 seconds.
    If it still fails, SiteBlocked is raised and earlier rows stay in the manifest.
    """
    connection = connect_manifest()
    pending: list[tuple[str, str]] = []
    try:
        for kind, path in items:
            if not refresh and _saved(connection, url_for(path)):
                continue
            pending.append((kind, path))
        for index, (kind, path) in enumerate(pending):
            _download_one(connection, kind, path)
            if index + 1 < len(pending):
                time.sleep(DELAY_SECONDS)
    finally:
        connection.close()


def _saved(connection: sqlite3.Connection, url: str) -> bool:
    row = connection.execute(
        "SELECT http_status, file_path FROM manifest WHERE url = ?",
        (url,),
    ).fetchone()
    if row is None or row[0] != 200 or not row[1]:
        return False
    return (REPO / row[1]).is_file()


def _download_one(connection: sqlite3.Connection, kind: str, path: str) -> None:
    url = url_for(path)
    status, body, error = _fetch_with_retry(url)
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    relative = Path(".music-library") / "raw" / raw_relative(path)
    file_path = None
    if status == 200:
        dest = REPO / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        file_path = relative.as_posix()
        error = None
    _record(connection, url, kind, path, file_path, status, fetched_at, error)
    print(f"{status} {kind} {path}", flush=True)
    if status in RETRY_STATUSES:
        raise SiteBlocked(url, status)


def _fetch_with_retry(url: str) -> tuple[int, bytes, str | None]:
    status, body, error = _fetch(url)
    if status not in RETRY_STATUSES:
        return status, body, error
    for wait in RETRY_WAITS:
        time.sleep(wait)
        status, body, error = _fetch(url)
        if status not in RETRY_STATUSES:
            return status, body, error
    return status, body, error or f"HTTP {status}"


def _fetch(url: str) -> tuple[int, bytes, str | None]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(), None
    except urllib.error.HTTPError as error:
        body = error.read() if error.fp else b""
        return error.code, body, f"HTTP {error.code}"
    except urllib.error.URLError as error:
        return 0, b"", str(error.reason)


def _record(
    connection: sqlite3.Connection,
    url: str,
    kind: str,
    path: str,
    file_path: str | None,
    status: int,
    fetched_at: str,
    error: str | None,
) -> None:
    connection.execute(
        """
        INSERT INTO manifest (url, kind, source_path, file_path, http_status, fetched_at, error)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            kind = excluded.kind,
            source_path = excluded.source_path,
            file_path = excluded.file_path,
            http_status = excluded.http_status,
            fetched_at = excluded.fetched_at,
            error = excluded.error
        """,
        (url, kind, path, file_path, status, fetched_at, error),
    )
    connection.commit()


def _feed(html: str) -> _PageParser:
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    parser.finish()
    return parser


def _paths(links: list[tuple[str, str]], keep) -> tuple[str, ...]:
    return tuple(path for path, _text in links if keep(path))


def clean_title(text: str) -> str:
    """The title text, with the site's quotes and the line's extra spaces removed."""
    collapsed = (
        text.replace("\u00a0", " ")
        .replace("\u2009", "")
        .replace("\u200a", "")
        .strip()
    )
    if len(collapsed) >= 2 and collapsed[0] in "\"“”" and collapsed[-1] in "\"“”":
        collapsed = collapsed[1:-1].strip()
    return " ".join(collapsed.split())


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[dict] = []
        self.anchors: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False
        self.field_links: dict[str, list[tuple[str, str]]] = {}
        self.history: list[HistoryRow] = []
        self.week_rows: list[WeekRow] = []
        self.release_content: str | None = None
        self._lyrics: list[str] = []
        self._line_parts: list[str] = []
        self._line_links: list[tuple[str, str]] = []
        self._track_lines: list[tuple[str, list[tuple[str, str]]]] = []
        self._cells: list[dict] | None = None
        self._cell: dict | None = None
        self._chart_tables = 0
        self._history_tables = 0
        self._link_href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        classes = attr.get("class", "").split()
        self.stack.append({"tag": tag, "class": classes, "id": attr.get("id", "")})
        if tag in ("script", "style"):
            return
        if self._hidden():
            return
        if tag == "h1" and attr.get("id") == "page-title":
            self.in_title = True
        if tag == "a":
            self._link_href = attr.get("href")
            self._link_text = []
        if tag == "table" and "chart-table" in classes:
            self._chart_tables += 1
        if tag == "table" and "history-table" in classes:
            self._history_tables += 1
        if tag == "tr" and (self._chart_tables or self._history_tables):
            self._cells = []
        if tag == "td" and self._cells is not None:
            self._cell = {"text": [], "links": []}
        if tag == "br":
            if self._inside(SONG_LYRICS, item=True):
                self._lyrics.append("\n")
            if self._inside(ALBUM_TRACKS, item=True):
                self._flush_track_line()
        if self._inside(ALBUM_RELEASE) and attr.get("content"):
            self.release_content = attr["content"]

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._link_href is not None and not self._hidden():
            self._close_link()
        if tag == "td" and self._cell is not None and self._cells is not None:
            self._cells.append(self._cell)
            self._cell = None
        if tag == "tr" and self._cells is not None:
            self._finish_row()
            self._cells = None
        if tag == "table":
            if self._chart_tables and self._top_is("table"):
                self._chart_tables -= 1
            elif self._history_tables and self._top_is("table"):
                self._history_tables -= 1
        if tag == "h1" and self.in_title:
            self.in_title = False
        if tag == "p" and self._inside(SONG_LYRICS, item=True):
            if not self._lyrics or not self._lyrics[-1].endswith("\n"):
                self._lyrics.append("\n")
        self._pop(tag)

    def handle_data(self, data: str) -> None:
        if self._hidden():
            return
        if self.in_title:
            self.title_parts.append(data)
        if self._link_href is not None:
            self._link_text.append(data)
        if self._cell is not None:
            self._cell["text"].append(data)
        if self._inside(SONG_LYRICS, item=True):
            self._lyrics.append(data.replace("\r", "").replace("\n", ""))
        if self._inside(ALBUM_TRACKS, item=True):
            self._line_parts.append(data.replace("\r", "").replace("\n", ""))

    def finish(self) -> None:
        self._flush_track_line()

    @property
    def title(self) -> str:
        return " ".join("".join(self.title_parts).split())

    def lyrics(self) -> str | None:
        lines = [line.rstrip() for line in "".join(self._lyrics).split("\n")]
        while lines and lines[0] == "":
            lines.pop(0)
        while lines and lines[-1] == "":
            lines.pop()
        if not any(line.strip() for line in lines):
            return None
        return "\n".join(lines)

    def release_date(self) -> str | None:
        if not self.release_content:
            return None
        match = _DATE_PREFIX.match(self.release_content)
        return match.group(1) if match else None

    def tracks(self) -> list[TrackLine]:
        parsed: list[TrackLine] = []
        for visible, links in self._track_lines:
            match = _TRACK_NUMBER.match(visible)
            if not match:
                continue
            song = next((path for path, _text in links if is_song(path)), None)
            if song:
                title = clean_title(next(text for path, text in links if path == song))
            else:
                rest = _PERFORMED.sub(" ", match.group(2))
                title = clean_title(rest)
            parsed.append(
                TrackLine(
                    position=len(parsed) + 1,
                    printed_number=int(match.group(1)),
                    title=title,
                    song_path=song,
                )
            )
        return parsed

    def _close_link(self) -> None:
        path = source_path(self._link_href)
        text = " ".join("".join(self._link_text).split())
        self._link_href = None
        self._link_text = []
        if not path:
            return
        self.anchors.append(path)
        if self._cell is not None:
            self._cell["links"].append((path, text))
        for name in self._field_names():
            self.field_links.setdefault(name, []).append((path, text))
        if self._inside(ALBUM_TRACKS, item=True):
            self._line_links.append((path, text))

    def _finish_row(self) -> None:
        cells = self._cells or []
        if self._history_tables:
            self._finish_history(cells)
        elif self._chart_tables:
            self._finish_week(cells)

    def _finish_history(self, cells: list[dict]) -> None:
        chart_path = None
        for cell in cells:
            for path, _text in cell["links"]:
                if is_week(path):
                    chart_path = path
                    break
        if not chart_path:
            return
        position = _lone_number(cells)
        if position is None:
            return
        self.history.append(HistoryRow(chart_path, chart_date(chart_path), position))

    def _finish_week(self, cells: list[dict]) -> None:
        if len(cells) < 3:
            return
        position = _lone_number(cells[:1])
        if position is None:
            return
        entity = next(
            (path for path, _text in cells[1]["links"] if is_song(path) or is_album(path)),
            None,
        )
        if not entity:
            return
        artists = tuple(path for path, _text in cells[2]["links"] if is_artist(path))
        self.week_rows.append(WeekRow(position, entity, artists))

    def _flush_track_line(self) -> None:
        if not self._line_parts and not self._line_links:
            return
        self._track_lines.append(("".join(self._line_parts), list(self._line_links)))
        self._line_parts = []
        self._line_links = []

    def _field_names(self) -> list[str]:
        names: list[str] = []
        for node in self.stack:
            for name in node["class"]:
                if name.startswith("field-name-") and name not in names:
                    names.append(name)
        return names

    def _inside(self, field_class: str, *, item: bool = False) -> bool:
        seen_field = False
        for node in self.stack:
            if field_class in node["class"]:
                seen_field = True
            if item and seen_field and "field-item" in node["class"]:
                return True
        return seen_field and not item

    def _hidden(self) -> bool:
        return any(node["tag"] in ("script", "style") for node in self.stack)

    def _top_is(self, tag: str) -> bool:
        return bool(self.stack) and self.stack[-1]["tag"] == tag

    def _pop(self, tag: str) -> None:
        if self.stack and self.stack[-1]["tag"] == tag:
            self.stack.pop()
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return


def _lone_number(cells: list[dict]) -> int | None:
    for cell in cells:
        raw = "".join(cell["text"]).strip()
        if re.fullmatch(r"\d+", raw):
            return int(raw)
    return None
