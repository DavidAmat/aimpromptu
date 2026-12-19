"""Every table of ``.database/aitu.sqlite`` (implementation 02, plan section 8.6).

The bundles on disk hold the music: notes, piano sheet, audio timeline. These tables hold who owns
what, where each project is, the music library in its two scopes, and the requests. Phase 3 makes
all of them, so the later phases fill tables instead of adding migrations.

Two additions to the list of section 8.6, both needed by what the section already says:

* ``parts``: the routes keyed by a uuid work on a part (P-6), so a part must find its project.
* ``song_genres``: a song has one or two genres, and that needs a link between the two tables.

Phase 12 (revision ``0003``) adds what the downloaded music library gives and section 8.6 had no
place for (``context/music-library/reconciliation.md``): ``song_lyrics``, ``album_artists``,
``album_chart_entries``, and ``albums.release_date`` and ``albums.popularity``.

Implementation 04-3, Phase 1 (revision ``0008``) adds the folders of My projects and My Library and the private
metadata of a song or a project: ``folders``, ``folder_projects``, ``folder_songs``, ``private_tag_values``,
``project_tags`` and ``private_song_tags``.

The column names are snake_case here and camelCase on the wire. Times are UTC.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """A time stored in UTC and read back in UTC.

    SQLite keeps no zone: a time written as 14:58 UTC came back as a plain 14:58, which a browser
    then read as its own local time (two hours off in Barcelona). Every time column uses this type,
    so a time always leaves the database with its zone.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    pass


#: The three storage layers (plan section 8.2), and ``request``: the copy of a project sent with a
#: request, which its author and the master user read (Phase 14, revision ``0004``).
LAYERS = ("vault", "private", "public", "request")
#: The two scopes of the music library (plan section 15.1).
SCOPES = ("private", "public")
ROLES = ("master", "user")
#: ``passage``: a passage being re-recorded and its takes (Phase 9), hidden from every list.
PROJECT_KINDS = ("song", "integratedPlaylist", "passage")
#: ``hands`` is no longer written (implementation 03, Phase 5: the Hands step was removed); it stays in the check of
#: the column, and a row that still holds it is worked out again when it is listed.
STEPS = ("source", "audio", "notes", "hands", "sheet")
#: ``playlist`` was added in Phase 14 (revision ``0004``): a songs playlist made public.
REQUEST_KINDS = ("metadata", "userVersion", "fixedVersion", "playlist")
REQUEST_STATUSES = (
    "open",
    "changesAsked",
    "accepted",
    "partlyAccepted",
    "refused",
    "withdrawn",
)
ITEM_DECISIONS = ("accepted", "refused", "changesAsked")


def _one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    listed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({listed})", name=f"{column}_allowed")


# ----------------------------------------------------------------------- users


class User(Base):
    __tablename__ = "users"
    __table_args__ = (_one_of("role", ROLES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    #: Argon2, from Phase 4. Empty until a password is set.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class Session(Base):
    """A login (Phase 4). Only the hash of the token is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


# -------------------------------------------------------------------- projects


class Project(Base):
    """Where a project bundle is and who owns it. The content is in the bundle (section 8.3)."""

    __tablename__ = "projects"
    __table_args__ = (
        _one_of("layer", LAYERS),
        _one_of("kind", PROJECT_KINDS),
        Index("ix_projects_owner_layer", "owner_id", "layer"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    layer: Mapped[str] = mapped_column(String(16), default="vault")
    kind: Mapped[str] = mapped_column(String(32), default="song")
    title: Mapped[str] = mapped_column(String(300), default="")
    #: The library project a vault project edits (section 10.6). Not a foreign key: the library
    #: project may be deleted while the copy is still open.
    based_on: Mapped[str | None] = mapped_column(String(36))
    #: The project a level copy was written from (implementation 04-3, Phase 4): it shares that project's song and
    #: metadata. Not ``based_on`` (a level copy is not an edit copy) and not a foreign key.
    level_of: Mapped[str | None] = mapped_column(String(36))
    #: The public project a private copy was pulled from (section 15.1).
    public_source_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    #: The lowest step reached by the parts (section 10.5), for the list of projects.
    step: Mapped[str | None] = mapped_column(String(16))


class Part(Base):
    """One ``.pmn`` of a project (section 8.4). Its id is the uuid of today's routes (P-6)."""

    __tablename__ = "parts"
    __table_args__ = (UniqueConstraint("project_id", "position"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)


class AudioFile(Base):
    """One file of ``.database/audio/``, stored once and named by its content (P-3)."""

    __tablename__ = "audio_files"

    hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    #: The file extension, which is also its container: ``mp3``, ``wav``, ``flac``.
    format: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class AudioRef(Base):
    """A project uses an audio file: in a timeline of its parts, or in their history."""

    __tablename__ = "audio_refs"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    hash: Mapped[str] = mapped_column(ForeignKey("audio_files.hash"), primary_key=True, index=True)


# --------------------------------------------------------------- music library


class Artist(Base):
    __tablename__ = "artists"
    __table_args__ = (_one_of("scope", SCOPES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(16))
    #: Empty for a public row.
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    #: A private row pulled from the Public Library keeps the public id (section 15.1).
    public_id: Mapped[int | None] = mapped_column(ForeignKey("artists.id"))
    #: The id of the source the public row was imported from (Phase 12), so a new run of the
    #: import finds the same row.
    external_key: Mapped[str | None] = mapped_column(String(300), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class ArtistName(Base):
    """One name of an artist. "The Jackson 5" and "Jackson Five" are two rows of one artist."""

    __tablename__ = "artist_names"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    artist_id: Mapped[int] = mapped_column(ForeignKey("artists.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300), index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class Album(Base):
    __tablename__ = "albums"
    __table_args__ = (_one_of("scope", SCOPES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(16))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    public_id: Mapped[int | None] = mapped_column(ForeignKey("albums.id"))
    external_key: Mapped[str | None] = mapped_column(String(300), index=True)
    title: Mapped[str] = mapped_column(String(300))
    year: Mapped[int | None] = mapped_column(Integer)
    #: The day the album came out, when the source gives it (Phase 12).
    release_date: Mapped[date | None] = mapped_column(Date)
    #: 0 to 100 from the album charts, worldwide, all time (section 15.6, Phase 12).
    popularity: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class AlbumArtist(Base):
    """An album points to an **artist name**, as a song does (Phase 12)."""

    __tablename__ = "album_artists"

    album_id: Mapped[int] = mapped_column(
        ForeignKey("albums.id", ondelete="CASCADE"), primary_key=True
    )
    artist_name_id: Mapped[int] = mapped_column(
        ForeignKey("artist_names.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)


class Song(Base):
    __tablename__ = "songs"
    __table_args__ = (_one_of("scope", SCOPES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(16))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    public_id: Mapped[int | None] = mapped_column(ForeignKey("songs.id"))
    external_key: Mapped[str | None] = mapped_column(String(300), index=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    #: The decade is computed from the year, not stored (section 8.6).
    year: Mapped[int | None] = mapped_column(Integer)
    #: 0 to 100, worldwide, all time (section 15.6). Other ranges are computed on request.
    popularity: Mapped[float | None] = mapped_column(Float)
    #: The fixed version Default points at: Hard unless the master user changes it.
    default_version: Mapped[str] = mapped_column(String(24), default="hard")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class SongArtist(Base):
    """A song points to an **artist name**, which points to its artist (app context)."""

    __tablename__ = "song_artists"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    artist_name_id: Mapped[int] = mapped_column(
        ForeignKey("artist_names.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)


class SongAlbum(Base):
    __tablename__ = "song_albums"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    album_id: Mapped[int] = mapped_column(
        ForeignKey("albums.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    track_number: Mapped[int | None] = mapped_column(Integer)


class SongLyrics(Base):
    """The words of a song, as plain lines (Phase 12): the text the Lyrics tab can start from."""

    __tablename__ = "song_lyrics"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    text: Mapped[str] = mapped_column(Text)


# -------------------------------------------------------------------- versions


class SongVersion(Base):
    """A fixed version of a public song: Hard, Medium, Easy or an accepted custom name."""

    __tablename__ = "song_versions"
    __table_args__ = (UniqueConstraint("song_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(24))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    #: The user whose project this is, shown as the creator of the version (Phase 14).
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class UserVersion(Base):
    """``user_versions/<user>/<version name>/``: one project per song, user and name."""

    __tablename__ = "user_versions"
    __table_args__ = (UniqueConstraint("song_id", "user_id", "version_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    version_name: Mapped[str] = mapped_column(String(24))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class PrivateVersion(Base):
    """A version of a private song: free text, renamable, pointing to a Private Library project."""

    __tablename__ = "private_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    version_name: Mapped[str] = mapped_column(String(200))
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


# ------------------------------------------------------- metadata of a public song


class Genre(Base):
    """The fixed list of section 15.3. A song has at most two."""

    __tablename__ = "genres"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)


class SongGenre(Base):
    __tablename__ = "song_genres"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    genre_id: Mapped[int] = mapped_column(ForeignKey("genres.id"), primary_key=True)


class TagCategory(Base):
    """Fixed: films, video_games, tv_shows, adverts."""

    __tablename__ = "tag_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)


class TagValue(Base):
    """A value inside a category, such as "Shrek" in films. Added by request."""

    __tablename__ = "tag_values"
    __table_args__ = (UniqueConstraint("category_id", "value"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("tag_categories.id"))
    value: Mapped[str] = mapped_column(String(200))


class SongTag(Base):
    __tablename__ = "song_tags"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    tag_value_id: Mapped[int] = mapped_column(
        ForeignKey("tag_values.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Region(Base):
    """Where a song was popular: ``worldwide`` by default; more by request (Q-5)."""

    __tablename__ = "regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(100))


class SongRegion(Base):
    __tablename__ = "song_regions"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id"), primary_key=True)


class ChartSource(Base):
    """One chart: its size ``N`` and its weight in the popularity (section 15.6)."""

    __tablename__ = "chart_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id"))
    size: Mapped[int] = mapped_column(Integer, default=100)
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class ChartEntry(Base):
    """A song at a rank of a chart in one week."""

    __tablename__ = "chart_entries"
    __table_args__ = (UniqueConstraint("song_id", "chart_source_id", "week"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)
    chart_source_id: Mapped[int] = mapped_column(ForeignKey("chart_sources.id"))
    week: Mapped[date] = mapped_column(Date, index=True)
    rank: Mapped[int] = mapped_column(Integer)


class AlbumChartEntry(Base):
    """An album at a rank of an album chart in one week (Phase 12)."""

    __tablename__ = "album_chart_entries"
    __table_args__ = (UniqueConstraint("album_id", "chart_source_id", "week"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    album_id: Mapped[int] = mapped_column(ForeignKey("albums.id", ondelete="CASCADE"), index=True)
    chart_source_id: Mapped[int] = mapped_column(ForeignKey("chart_sources.id"))
    week: Mapped[date] = mapped_column(Date, index=True)
    rank: Mapped[int] = mapped_column(Integer)


#: What a region's popularity rests on (Phase 16): ``weeks``, a chart's weekly (or monthly) places;
#: ``number_ones``, a list of each week's number one only; ``estimated``, a source of totals (the
#: weeks, the peak) with no week by week places; ``inferred`` (Phase 17), from the views of the
#: song's official video (and its streams) for a song no chart of the region lists.
POPULARITY_BASES = ("weeks", "number_ones", "estimated", "inferred")


class SongRegionPopularity(Base):
    """The all-time popularity of a song in a region other than ``worldwide`` (Phase 16).

    ``songs.popularity`` stays the worldwide one. A region's value is the largest of its charts'
    scores (the charts overlap), kept with what it rests on."""

    __tablename__ = "song_region_popularity"
    __table_args__ = (_one_of("basis", POPULARITY_BASES),)

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id"), primary_key=True)
    popularity: Mapped[float] = mapped_column(Float)
    basis: Mapped[str] = mapped_column(String(16))
    #: The chart the value comes from.
    chart_source_id: Mapped[int | None] = mapped_column(ForeignKey("chart_sources.id"))
    #: The day an ``inferred`` value was worked out (Phase 17); None for a chart's.
    inferred_on: Mapped[date | None] = mapped_column(Date)


class SongSignal(Base):
    """What a public song has outside the charts (Phase 17): its official video on YouTube and its
    all-time Spotify streams (kworb.net), with the day they were read. The views are read again
    within 30 days, as the YouTube API Developer Policies ask."""

    __tablename__ = "song_signals"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    video_id: Mapped[str | None] = mapped_column(String(16))
    #: Where the video id came from: ``los40``, ``wikidata``, ``enderrock`` or ``search``.
    found_by: Mapped[str | None] = mapped_column(String(16))
    #: ``artist``, ``topic``, ``vevo`` or ``label`` (``library/signals.channel_kind``).
    channel: Mapped[str | None] = mapped_column(String(8))
    published_on: Mapped[date | None] = mapped_column(Date)
    views: Mapped[int | None] = mapped_column(BigInteger)
    streams: Mapped[int | None] = mapped_column(BigInteger)
    read_on: Mapped[date] = mapped_column(Date)


class SongKey(Base):
    """One more identity of a public song in a downloaded source (Phase 16): a song found on four
    regional lists has four keys, beside its own ``external_key``. A later import finds it by any.
    """

    __tablename__ = "song_keys"

    key: Mapped[str] = mapped_column(String(400), primary_key=True)
    song_id: Mapped[int] = mapped_column(ForeignKey("songs.id", ondelete="CASCADE"), index=True)


class ArtistKey(Base):
    """One more identity of a public artist in a downloaded source (Phase 16)."""

    __tablename__ = "artist_keys"

    key: Mapped[str] = mapped_column(String(400), primary_key=True)
    artist_id: Mapped[int] = mapped_column(ForeignKey("artists.id", ondelete="CASCADE"), index=True)


# ------------------------------------------------------------------- playlists


class Playlist(Base):
    """A songs playlist (section 14.2). An integrated playlist is a project, not a row here.

    A public playlist's ``owner_id`` is the user whose request made it (Phase 14), shown as its
    creator; only the master user changes it."""

    __tablename__ = "playlists"
    __table_args__ = (_one_of("scope", SCOPES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    scope: Mapped[str] = mapped_column(String(16))
    public_id: Mapped[int | None] = mapped_column(ForeignKey("playlists.id"))
    title: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class PlaylistItem(Base):
    __tablename__ = "playlist_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    playlist_id: Mapped[int] = mapped_column(
        ForeignKey("playlists.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    song_id: Mapped[int | None] = mapped_column(ForeignKey("songs.id", ondelete="SET NULL"))
    #: The version chosen for the song.
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    #: An optional range of the song, in ms of its part.
    from_ms: Mapped[int | None] = mapped_column(Integer)
    to_ms: Mapped[int | None] = mapped_column(Integer)


# ---------------------------------------------------------------------- social


class Like(Base):
    __tablename__ = "likes"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class LibraryShare(Base):
    """The owner shares their whole Private Library, read only (section 15.4)."""

    __tablename__ = "library_shares"

    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    shared_with_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


# ------------------------------------------------------ folders and metadata of a user


#: The two trees of folders a user has (implementation 04-3, Phase 1, revision ``0008``): one for My projects
#: (the Personal Vault) and one for My Library (the private songs). They are independent.
FOLDER_AREAS = ("projects", "library")


class Folder(Base):
    """A folder of My projects or of My Library, inside another folder or at the top.

    A song or a project points at the folder's id, never at a path: moving a folder, or making a parent folder on
    top of it, changes this one row. Deleting a folder deletes its child folders (the table does it) and the links
    of their items, never an item."""

    __tablename__ = "folders"
    __table_args__ = (
        _one_of("area", FOLDER_AREAS),
        Index("ix_folders_owner_area", "owner_id", "area"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    area: Mapped[str] = mapped_column(String(16))
    #: ``None`` at the top of the tree.
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class FolderProject(Base):
    """A project of My projects in a folder. A project can be in several folders."""

    __tablename__ = "folder_projects"

    folder_id: Mapped[int] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class FolderSong(Base):
    """A song of My Library in a folder. A song can be in several folders."""

    __tablename__ = "folder_songs"

    folder_id: Mapped[int] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), primary_key=True
    )
    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class PrivateTagValue(Base):
    """A secondary key of one user inside a primary key (``tag_categories``), such as "The Lord of the Rings" in
    films. Its own table, so that a value a user types is never shown in the Public Library."""

    __tablename__ = "private_tag_values"
    __table_args__ = (UniqueConstraint("owner_id", "category_id", "value"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("tag_categories.id"))
    value: Mapped[str] = mapped_column(String(200))


class ProjectTag(Base):
    """A metadata row of a project of My projects."""

    __tablename__ = "project_tags"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    tag_value_id: Mapped[int] = mapped_column(
        ForeignKey("private_tag_values.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class PrivateSongTag(Base):
    """A metadata row of a song of My Library."""

    __tablename__ = "private_song_tags"

    song_id: Mapped[int] = mapped_column(
        ForeignKey("songs.id", ondelete="CASCADE"), primary_key=True
    )
    tag_value_id: Mapped[int] = mapped_column(
        ForeignKey("private_tag_values.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class ClassicalWork(Base):
    """A piece of the classical music section (implementation 09, Phase 6, revision ``0011``): the catalog row of a
    vault project that was read from a work of a sheet-music PDF.

    The work stays a normal project (it opens, plays, prints and is deleted as any other); this row only says who it
    is: composer, genre, opus, where it sits in its book. **The title is not here**: it is the project's title, so a
    rename on the piece page shows in the section. The tree composer -> genre is worked out from these rows, so no
    folder rows have to be kept in step. Deleting the project deletes the row."""

    __tablename__ = "classical_works"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    composer: Mapped[str] = mapped_column(String(200))
    #: ``folder``, ``printed``, ``user`` or ``none``.
    composer_source: Mapped[str] = mapped_column(String(16))
    genre: Mapped[str] = mapped_column(String(200))
    #: ``title``, ``group``, ``filename``, ``folder``, ``none`` or ``user``.
    genre_source: Mapped[str] = mapped_column(String(16))
    opus: Mapped[str | None] = mapped_column(String(100))
    number: Mapped[str | None] = mapped_column(String(100))
    musical_key: Mapped[str | None] = mapped_column(String(100))
    #: BWV, K., D., B.: from the print, or from the file name.
    catalogue: Mapped[str | None] = mapped_column(String(100))
    #: The whole ``Work.printed`` and ``Work.group`` of the skeleton, never changed by an edit.
    printed: Mapped[dict] = mapped_column(JSON, default=dict)
    #: ``Work.parts``: index, kind, heading, page, linea.
    movements: Mapped[list] = mapped_column(JSON, default=list)
    #: The file in the corpus, as the caller gave it (a path relative to the corpus folder; never opened here).
    source_pdf: Mapped[str] = mapped_column(String(500))
    source_sha1: Mapped[str | None] = mapped_column(String(40))
    first_page: Mapped[int] = mapped_column(Integer)
    first_linea: Mapped[int] = mapped_column(Integer)
    last_page: Mapped[int] = mapped_column(Integer)
    last_linea: Mapped[int] = mapped_column(Integer)
    #: The skeleton was unsure, or the title is (``library.classical._unsure_title``); a save of the user clears it.
    review: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The fields the user changed (``title``, ``composer``, ``genre``, ``opus``, ``number``, ``musicalKey``,
    #: ``catalogue``); a second filing never overwrites them. ``reviewed``: the user saved the row once.
    edited: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


# -------------------------------------------------------------------- sound


class SoundSettingRow(Base):
    """The piano sound setting a user saved (implementation 10, Phase 2, revision ``0012``): one row per user.

    ``setting`` is the JSON of :class:`aitu_backend.sound.setting.SoundSetting`; it is checked when it is read, and a row
    that no longer passes (an older version) counts as none. A user with no row plays with the master user's row, and with
    none either, with the default of the code. Deleting the user deletes the row."""

    __tablename__ = "sound_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    setting: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class PieceTempoRow(Base):
    """The tempo a user chose for a piece read from a PDF (implementation 10, Phase 3, revision ``0013``): one row per
    user and piece.

    The sound of the piece is rendered at this tempo (1 is the score's own speed, 0.5 twice as slow). The tempo in force is
    the user's own row, else the master user's row for that piece, else none (the piece plays a preview of 10 seconds
    until a tempo is saved). Deleting the user or the piece deletes the row."""

    __tablename__ = "piece_tempos"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    part_id: Mapped[str] = mapped_column(
        ForeignKey("parts.id", ondelete="CASCADE"), primary_key=True
    )
    tempo: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


# -------------------------------------------------------------------- requests


class Request(Base):
    """A request to publish into the Public Library (section 16)."""

    __tablename__ = "requests"
    __table_args__ = (_one_of("kind", REQUEST_KINDS), _one_of("status", REQUEST_STATUSES))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="open")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class RequestItem(Base):
    """One proposed change of a request, with its own decision: what makes partial acceptance."""

    __tablename__ = "request_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("requests.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    #: ``newArtist``, ``newSong``, ``metadata``, ``project``, ``versionPointer``, ``playlist``.
    kind: Mapped[str] = mapped_column(String(32))
    #: The proposed change, as JSON text; once accepted, also what it made (``made``).
    payload: Mapped[str] = mapped_column(Text, default="{}")
    decision: Mapped[str | None] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text)


#: What a line of a request's conversation is (Phase 14, revision ``0005``): a comment (on the
#: request, or on a stretch of its sheet), or an event of its timeline.
COMMENT_KINDS = ("comment", "review", "sentAgain", "withdrawn")


class RequestComment(Base):
    """One line of a request's conversation, like a pull request's (Phase 14).

    ``comment``: a note of the author or of the master user; on a stretch of the proposed sheet
    when ``details`` says which (``partId``, ``fromMs``, ``toMs``, and ``excerpt``: a project of
    just that stretch, drawn beside the comment). ``parent_id``: a reply to a comment. The events:
    ``review`` (the master user's decision, each item's in ``details``), ``sentAgain``,
    ``withdrawn``."""

    __tablename__ = "request_comments"
    __table_args__ = (_one_of("kind", COMMENT_KINDS),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("requests.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    kind: Mapped[str] = mapped_column(String(16), default="comment", server_default="comment")
    #: The item a comment is about (a piano sheet), if any.
    item_id: Mapped[int | None] = mapped_column(ForeignKey("request_items.id", ondelete="SET NULL"))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("request_comments.id", ondelete="CASCADE"), index=True
    )
    #: JSON: the stretch of a comment, or the decisions of a review.
    details: Mapped[str | None] = mapped_column(Text)


#: The fixed lists written by the first migration (section 15.3).
GENRES = (
    "pop",
    "rock",
    "hip hop",
    "r&b and soul",
    "electronic and dance",
    "latin",
    "indie",
    "folk and singer-songwriter",
    "country",
    "jazz and blues",
    "classical",
    "soundtrack",
    "metal",
)
TAG_CATEGORIES = ("films", "video_games", "tv_shows", "adverts")
#: The region of the first migration; ``spain`` and ``catalan`` are written by revision 0006 (Phase 16,
#: Q-9): :data:`REGIONAL`.
REGIONS = (("worldwide", "Worldwide"),)
REGIONAL = (("spain", "Spain"), ("catalan", "Catalan"))
