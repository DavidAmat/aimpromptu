"""Paths, the delay, the HTTP client, and the HTML parser.

The plan is context/implementations/02-private-web-app/public-library-build/.
These scripts use the Python standard library only. They do not import the app.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
# Outside the repository, so an editor opened on the project does not watch these files.
LIBRARY = Path(
    os.environ.get("MUSIC_LIBRARY_DIR", "")
).expanduser() if os.environ.get("MUSIC_LIBRARY_DIR", "").strip() else REPO.parent / "data" / "music-library"
RAW = LIBRARY / "raw"
MANIFEST_PATH = LIBRARY / "manifest.sqlite"
LIBRARY_DB = LIBRARY / "library.sqlite"
FIXTURES = HERE / "fixtures"

BASE = "https://musicchartsarchive.com"
USER_AGENT = "AImpromptuMusicLibrary/1.0 (personal local archive)"
DELAY_SECONDS = 10
WORKERS = 10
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
    title: str = ""
    artist_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class ArtistYear:
    entity_path: str
    year: int


@dataclass(frozen=True)
class ArtistPage:
    source_path: str
    name: str
    years: tuple[ArtistYear, ...]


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
    artist_names: tuple[str, ...] = ()
    album_title: str | None = None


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
    artist_names: tuple[str, ...] = ()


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
    artists = _labeled(parser.field_links.get(SONG_ARTIST, []), is_artist)
    albums = _labeled(parser.field_links.get(SONG_ALBUM, []), is_album)
    peak, weeks = printed_peak(html)
    return SongPage(
        source_path=path,
        title=parser.title,
        artist_paths=tuple(item[0] for item in artists),
        album_path=albums[0][0] if albums else None,
        lyrics=parser.lyrics(),
        history=tuple(parser.history),
        printed_peak=peak,
        printed_weeks=weeks,
        artist_names=tuple(item[1] for item in artists),
        album_title=albums[0][1] if albums else None,
    )


def parse_album(html: str, path: str) -> AlbumPage:
    parser = _feed(html)
    artists = _labeled(parser.field_links.get(ALBUM_ARTIST, []), is_artist)
    peak, weeks = printed_peak(html)
    return AlbumPage(
        source_path=path,
        title=parser.title,
        artist_paths=tuple(item[0] for item in artists),
        release_date=parser.release_date(),
        tracks=tuple(parser.tracks()),
        history=tuple(parser.history),
        printed_peak=peak,
        printed_weeks=weeks,
        artist_names=tuple(item[1] for item in artists),
    )


def parse_artist(html: str, path: str) -> ArtistPage:
    """The heading, and the year beside each song or album link."""
    parser = _feed(html)
    years: list[ArtistYear] = []
    seen: set[tuple[str, int]] = set()
    for entity_path, year in parser.catalog:
        key = (entity_path, year)
        if key in seen:
            continue
        seen.add(key)
        years.append(ArtistYear(entity_path, year))
    return ArtistPage(source_path=path, name=parser.title, years=tuple(years))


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
    connection = sqlite3.connect(path, timeout=30, check_same_thread=False)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")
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
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS visit_queue (
            url TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            source_path TEXT NOT NULL,
            state TEXT NOT NULL,
            enqueued_at TEXT NOT NULL,
            claimed_at TEXT
        )
        """
    )
    connection.commit()
    return connection


class VisitQueue:
    """URLs still to fetch. Adding a page means inserting a row here.

    state is pending, claimed, or done. A claimed row is put back to pending
    when a run starts, so a stopped run can continue.
    """

    def __init__(self, manifest_path: Path = MANIFEST_PATH, root: Path = REPO):
        self.root = root
        self.connection = connect_manifest(manifest_path)
        self.lock = threading.Lock()

    def close(self) -> None:
        self.connection.close()

    def recover(self) -> None:
        with self.lock:
            self.connection.execute(
                """
                UPDATE visit_queue
                SET state = 'pending', claimed_at = NULL
                WHERE state = 'claimed'
                """
            )
            self.connection.commit()

    def enqueue(self, items: list[tuple[str, str]], *, refresh: bool) -> tuple[int, int]:
        """Return (pending, already saved). Saved HTTP 200 files stay pending=0."""
        pending = 0
        saved = 0
        now = _stamp()
        with self.lock:
            for kind, path in items:
                url = url_for(path)
                if not refresh and self._saved_locked(url):
                    self._upsert_locked(url, kind, path, "done", now)
                    saved += 1
                    continue
                self._upsert_locked(url, kind, path, "pending", now)
                pending += 1
            self.connection.commit()
        return pending, saved

    def claim(self) -> tuple[str, str, str] | None:
        with self.lock:
            row = self.connection.execute(
                """
                SELECT url, kind, source_path
                FROM visit_queue
                WHERE state = 'pending'
                ORDER BY rowid
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None
            self.connection.execute(
                """
                UPDATE visit_queue
                SET state = 'claimed', claimed_at = ?
                WHERE url = ?
                """,
                (_stamp(), row[0]),
            )
            self.connection.commit()
            return row[0], row[1], row[2]

    def saved(self, url: str) -> bool:
        with self.lock:
            return self._saved_locked(url)

    def requeue(self, url: str) -> None:
        with self.lock:
            self.connection.execute(
                """
                UPDATE visit_queue
                SET state = 'pending', claimed_at = NULL
                WHERE url = ?
                """,
                (url,),
            )
            self.connection.commit()

    def mark_done(self, url: str) -> None:
        """The file is already on disk. Do not write it again."""
        with self.lock:
            self.connection.execute(
                """
                UPDATE visit_queue
                SET state = 'done', claimed_at = NULL
                WHERE url = ?
                """,
                (url,),
            )
            self.connection.commit()

    def finish(self, url: str, kind: str, path: str, status: int, body: bytes, error: str | None) -> None:
        file_path = None
        if status == 200:
            file_path = _store_html(self.root, path, body)
            error = None
        with self.lock:
            _record(self.connection, url, kind, path, file_path, status, _stamp(), error)
            self.connection.execute(
                """
                UPDATE visit_queue
                SET state = 'done', claimed_at = NULL
                WHERE url = ?
                """,
                (url,),
            )
            self.connection.commit()

    def _saved_locked(self, url: str) -> bool:
        row = self.connection.execute(
            "SELECT http_status, file_path FROM manifest WHERE url = ?",
            (url,),
        ).fetchone()
        if row is None or row[0] != 200 or not row[1]:
            return False
        return (self.root / row[1]).is_file()

    def _upsert_locked(self, url: str, kind: str, path: str, state: str, now: str) -> None:
        self.connection.execute(
            """
            INSERT INTO visit_queue (url, kind, source_path, state, enqueued_at, claimed_at)
            VALUES (?, ?, ?, ?, ?, NULL)
            ON CONFLICT(url) DO UPDATE SET
                kind = excluded.kind,
                source_path = excluded.source_path,
                state = excluded.state,
                claimed_at = NULL
            """,
            (url, kind, path, state, now),
        )


class _Gate:
    """One shared clock for every worker, plus a pause when the site blocks."""

    def __init__(self, interval: float):
        self.interval = interval
        self.error: BaseException | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._next = 0.0
        self._pause_until = 0.0
        self._blocking = False

    def stopped(self) -> bool:
        return self._stop.is_set()

    def stop(self, error: BaseException) -> None:
        with self._lock:
            if self.error is None:
                self.error = error
        self._stop.set()

    def begin_block(self) -> bool:
        with self._lock:
            if self._blocking or self._stop.is_set():
                return False
            self._blocking = True
            return True

    def end_block(self) -> None:
        with self._lock:
            self._blocking = False
            self._pause_until = 0.0

    def pause(self, seconds: float) -> None:
        with self._lock:
            until = time.monotonic() + seconds
            if until > self._pause_until:
                self._pause_until = until
            if self._next < self._pause_until:
                self._next = self._pause_until

    def wait_turn(self) -> bool:
        """True when this worker may send one request. False when the run is stopping."""
        while not self._stop.is_set():
            with self._lock:
                now = time.monotonic()
                earliest = max(self._next, self._pause_until)
                if now >= earliest:
                    self._next = now + self.interval
                    return True
                delay = earliest - now
            if self._stop.wait(delay):
                return False
        return False

    def wait_until_open(self) -> bool:
        """Wait until the block pause is over. False when the run is stopping."""
        while not self._stop.is_set():
            with self._lock:
                if not self._blocking and time.monotonic() >= self._pause_until:
                    return True
                delay = max(0.05, self._pause_until - time.monotonic())
            if self._stop.wait(min(delay, 0.5)):
                return False
        return False


class DownloadProgress:
    """A short status file, rewritten while a download runs.

    ``cat`` this file to see the stage, how many pages are left, and the ETA.
    It does not depend on the terminal. A stopped run leaves the last picture,
    including a block from the site, and the command that continues it.
    """

    def __init__(self, path: Path, *, workers: int, resume_command: str):
        self.path = path
        self.workers = workers
        self.resume_command = resume_command
        self.started = time.monotonic()
        self.started_at = _stamp()
        self.stage = "starting"
        self.state = "running"
        self.stage_pending = 0
        self.stage_saved = 0
        self.stage_total = 0
        self.fetched = 0
        self.last = ""
        self.note = ""
        self.counts = {"song": 0, "artist": 0, "album": 0}
        self._lock = threading.Lock()
        self._last_write = 0.0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write(force=True)

    def set_counts(self, counts: dict[str, int]) -> None:
        with self._lock:
            self.counts.update(counts)
            self._write(force=True)

    def note_line(self, stage: str, note: str) -> None:
        with self._lock:
            self.stage = stage
            self.note = note
            self._write(force=True)

    def begin_stage(self, name: str, pending: int, saved: int) -> None:
        with self._lock:
            self.stage = name
            self.state = "running"
            self.stage_pending = pending
            self.stage_saved = saved
            self.stage_total = pending + saved
            self.note = ""
            self._write(force=True)

    def page_done(self, status: int, kind: str, path: str) -> None:
        with self._lock:
            self.fetched += 1
            self.stage_pending = max(0, self.stage_pending - 1)
            self.stage_saved += 1
            if status == 200 and kind in self.counts:
                self.counts[kind] += 1
            self.last = f"{status} {kind} {path}"
            self._write(force=False)

    def page_skipped(self) -> None:
        with self._lock:
            self.stage_pending = max(0, self.stage_pending - 1)
            self.stage_saved += 1
            self._write(force=False)

    def blocked(self, url: str, status: int) -> None:
        with self._lock:
            self.state = "blocked"
            self.last = f"HTTP {status} {url}"
            self.note = (
                "The site blocked the download. Saved pages stay. "
                "Wait, then run the resume command."
            )
            self._write(force=True)

    def finished(self, summary: str) -> None:
        with self._lock:
            self.state = "done"
            self.stage = "done"
            self.note = summary
            self._write(force=True)

    def flush(self) -> None:
        with self._lock:
            self._write(force=True)

    def failed(self, message: str) -> None:
        with self._lock:
            self.state = "stopped"
            self.note = message
            self._write(force=True)

    def _write(self, force: bool) -> None:
        now = time.monotonic()
        if not force and now - self._last_write < 1:
            return
        self._last_write = now
        elapsed = max(now - self.started, 0.001)
        if self.fetched:
            eta_s = self.stage_pending * (elapsed / self.fetched)
        else:
            eta_s = self.stage_pending * (DELAY_SECONDS / max(self.workers, 1))
        lines = [
            f"state: {self.state}",
            f"stage: {self.stage}",
            f"pid: {os.getpid()}",
            f"workers: {self.workers}",
            f"started: {self.started_at}",
            f"updated: {_stamp()}",
            f"stage_saved: {self.stage_saved}",
            f"stage_pending: {self.stage_pending}",
            f"stage_total: {self.stage_total}",
            f"fetched_this_run: {self.fetched}",
            f"eta: {_eta(eta_s) if self.state == 'running' and self.stage_pending else '-'}",
            f"songs_saved: {self.counts['song']}",
            f"artists_saved: {self.counts['artist']}",
            f"albums_saved: {self.counts['album']}",
            f"last: {self.last or '-'}",
            f"note: {self.note or '-'}",
            f"resume: {self.resume_command}",
            "",
        ]
        temporary = self.path.with_suffix(self.path.suffix + ".part")
        temporary.write_text("\n".join(lines), encoding="utf-8")
        temporary.replace(self.path)


def _eta(seconds: float) -> str:
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def download_many(
    items: list[tuple[str, str]],
    *,
    refresh: bool = False,
    workers: int = WORKERS,
    interval: float | None = None,
    manifest_path: Path = MANIFEST_PATH,
    root: Path = REPO,
    fetch=None,
    retry_waits: tuple[float, ...] = RETRY_WAITS,
    progress: DownloadProgress | None = None,
    stage: str | None = None,
) -> None:
    """Fetch the queued pages with a fixed number of workers.

    A file already saved with HTTP 200 is not requested again, unless refresh
    is set. The workers share one clock: the gap between requests is
    DELAY_SECONDS / workers (10 seconds with one worker, 1 second with ten).
    On 403, 429 or 503 every worker waits, and that URL is tried again after
    60, 120 and 240 seconds. If it still fails, SiteBlocked is raised.
    Earlier files stay on disk.
    """
    workers = max(1, workers)
    if interval is None:
        interval = DELAY_SECONDS / workers
    fetch_page = fetch or _fetch
    queue = VisitQueue(manifest_path, root)
    try:
        queue.recover()
        pending, saved = queue.enqueue(items, refresh=refresh)
        if progress is not None and stage:
            progress.begin_stage(stage, pending, saved)
        _log(
            f"queue: {pending} to fetch, {saved} already saved, "
            f"{workers} workers, {interval:g}s between requests"
        )
        if pending == 0:
            return
        gate = _Gate(interval)
        threads = [
            threading.Thread(
                target=_visit_worker,
                name=f"visit-{index}",
                args=(queue, gate, refresh, fetch_page, retry_waits, progress),
            )
            for index in range(workers)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        queue.recover()
        if progress is not None:
            progress.flush()
        if gate.error:
            raise gate.error
    finally:
        queue.close()


def _visit_worker(
    queue: VisitQueue,
    gate: _Gate,
    refresh: bool,
    fetch,
    retry_waits,
    progress: DownloadProgress | None,
) -> None:
    while not gate.stopped():
        item = queue.claim()
        if item is None:
            return
        url, kind, path = item
        try:
            held = _visit_one(queue, gate, refresh, fetch, retry_waits, url, kind, path, progress)
        except Exception as exc:
            queue.requeue(url)
            gate.stop(exc)
            return
        if held == "wait":
            if not gate.wait_until_open():
                return


def _visit_one(
    queue: VisitQueue,
    gate: _Gate,
    refresh: bool,
    fetch,
    retry_waits: tuple[float, ...],
    url: str,
    kind: str,
    path: str,
    progress: DownloadProgress | None,
) -> str:
    """Fetch one claimed URL. Return 'wait' when another worker is handling a block."""
    if not refresh and queue.saved(url):
        queue.mark_done(url)
        if progress is not None:
            progress.page_skipped()
        return "next"
    if not gate.wait_turn():
        queue.requeue(url)
        return "next"
    status, body, error = fetch(url)
    if status in RETRY_STATUSES:
        if not gate.begin_block():
            queue.requeue(url)
            return "wait"
        try:
            gave_up = True
            for wait in retry_waits:
                gate.pause(wait)
                if not gate.wait_turn():
                    queue.requeue(url)
                    return "next"
                status, body, error = fetch(url)
                if status not in RETRY_STATUSES:
                    gave_up = False
                    break
            if gave_up:
                queue.finish(url, kind, path, status, body, error or f"HTTP {status}")
                queue.requeue(url)
                gate.stop(SiteBlocked(url, status))
                return "next"
        finally:
            gate.end_block()
    queue.finish(url, kind, path, status, body, error)
    _log(f"{status} {kind} {path}")
    if progress is not None:
        progress.page_done(status, kind, path)
    return "next"


def _store_html(root: Path, path: str, body: bytes) -> str:
    relative = Path(".music-library") / "raw" / raw_relative(path)
    dest = root / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_suffix(dest.suffix + ".part")
    temporary.write_bytes(body)
    temporary.replace(dest)
    return relative.as_posix()


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(line: str) -> None:
    with _PRINT_LOCK:
        print(line, flush=True)


_PRINT_LOCK = threading.Lock()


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


def _labeled(links: list[tuple[str, str]], keep) -> tuple[tuple[str, str], ...]:
    return tuple((path, clean_title(text)) for path, text in links if keep(path))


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
        self.catalog: list[tuple[str, int]] = []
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
            self._finish_catalog(cells)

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
        title = ""
        artists: list[str] = []
        names: list[str] = []
        for path, text in cells[1]["links"]:
            if path == entity:
                title = clean_title(text)
                break
        for path, text in cells[2]["links"]:
            if is_artist(path):
                artists.append(path)
                names.append(clean_title(text))
        self.week_rows.append(WeekRow(position, entity, tuple(artists), title, tuple(names)))

    def _finish_catalog(self, cells: list[dict]) -> None:
        """A year on an artist page sits in its own cell, beside the song or album link."""
        year = None
        entity = None
        for cell in cells:
            raw = " ".join("".join(cell["text"]).split())
            link = next(
                (path for path, _text in cell["links"] if is_song(path) or is_album(path)),
                None,
            )
            if link is not None and entity is None:
                entity = link
            elif link is None and re.fullmatch(r"\d{4}", raw):
                year = int(raw)
        if year is not None and entity is not None:
            self.catalog.append((entity, year))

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
