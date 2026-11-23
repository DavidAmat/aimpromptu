"""Saving a project to the Private Library, and changing a version through a copy (implementation
02, plan sections 8.5, 10.2 and 10.6).

**Save to library** moves a project of the Personal Vault into the Private Library, under a song
and a version name. On the way (section 8.5, Q-3):

* each audio file the project uses only in part is written again with only the ranges in use
  (:mod:`aitu_backend.audio.compact`), and the old file is deleted once no project uses it;
* the temporary files go: the video and its frames, the open edit sessions, and the history of
  the parts, whose earlier states point at the audio that was just written again.

**A version is changed through a copy.** **Edit** copies the library project into the Personal
Vault with ``basedOn`` pointing at it (no audio bytes copied); the library project does not change.
In the vault, **Save to library** then either **replaces the version** (the library project gets
the copy's content and keeps its ids; its previous content goes to its history) or **saves a new
version**. Deleting the copy discards the changes. A version's history can be restored: the state
it replaces goes to the history first, so nothing is lost.

**A version of the library always has its piano sheet** (the user's rule of 2026-10-16): every
part's Sheet step is ready. **Save to library** (a new version or **Replace**) refuses a project
whose sheet is not saved, and **Restore** refuses an earlier state that had none (the 30 songs the
Phase 3 migration filed had no hands and no sheet; their state before they got one stays in their
history, but cannot come back). ``make db-check`` reports a version that breaks the rule.

The history of a version is ``.database/history/<projectId>/v<N>/``: ``project.json``,
``snapshot.json`` (when and why) and each part's files. Its audio stays in the store because
``audio_refs`` counts the files a history names.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update

from aitu_backend.audio import compact, piece_audio
from aitu_backend.db.database import session
from aitu_backend.db.models import Part, PrivateVersion, Project, Song
from aitu_backend.library import folders, metadata, rows
from aitu_backend.pieces import status as piece_status
from aitu_backend.storage import audio_files, bundle, locate, paths
from aitu_backend.storage.bundle import ProjectFile
from aitu_backend.transcription import jobs, split_cache

__all__ = [
    "Refused",
    "Saved",
    "delete_song",
    "delete_version",
    "history",
    "open_edit",
    "restore",
    "save",
    "snapshot",
]

#: The files of a part that a version carries (the history of the part, ``music-version.json``,
#: stays with the part).
VERSION_FILES = (
    "notes.pmn",
    "sheet.json",
    "sheet.f1",
    "timeline.json",
    "needs-rederivation.json",
    "audio-mismatches.json",
)
#: The derived files worth carrying with a part's content: writing them again costs ffmpeg time.
CACHE_FILES = ("normalized.wav",)

#: What the history says about a saved state.
REASONS = {"replaced": "Replaced by an edit", "restored": "Replaced by a restore"}


class Refused(ValueError):
    """The project cannot be saved or edited now, in words for the page: the routes answer 409."""


@dataclass(frozen=True)
class Saved:
    song_id: int
    version_id: int
    project_id: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------- checks


def sheet_ready(project: ProjectFile) -> bool:
    """Every part's Sheet step is ready: what a version of the library must have."""
    return all(
        piece_status.piece_status(entry.id).step("sheet").state == "ready"
        for entry in project.parts
    )


def _check_ready(project: ProjectFile) -> None:
    for entry in project.parts:
        if (
            jobs.active(f"transcribe:{entry.id}")
            or jobs.active(f"video-read:{entry.id}")
            or jobs.active(f"pdf-read:{entry.id}")
        ):
            raise Refused("The notes are being written: save to the library when they are done")
    if not sheet_ready(project):
        raise Refused("Save the piano sheet first")


def _compact(project: ProjectFile) -> list[compact.Plan]:
    plans: list[compact.Plan] = []
    try:
        for entry in project.parts:
            plan = compact.prepare(entry.id, project)
            if plan is not None:
                plans.append(plan)
    except Exception:
        for plan in plans:
            compact.discard(plan)
        raise
    return plans


def _apply(plans: list[compact.Plan]) -> list[str]:
    replaced: list[str] = []
    for plan in plans:
        compact.apply(plan)
        replaced.extend(plan.replaced)
    return replaced


def _drop_temporary(project_id: str, owner: int, part_ids: list[str]) -> None:
    """The video and its frames, the open edit sessions, the passages open on it (Phase 9), and
    the history of the parts."""
    for other in bundle.dependents(project_id):
        bundle.delete_project(other)
    for part_id in part_ids:
        shutil.rmtree(paths.tmp_dir() / str(owner) / part_id, ignore_errors=True)
    shutil.rmtree(paths.project_dir(project_id) / "staging", ignore_errors=True)
    shutil.rmtree(paths.saved_versions_dir(project_id) / "parts", ignore_errors=True)


# ----------------------------------------------------------------------- save


def save(
    project_id: str,
    *,
    owner: int,
    version_name: str,
    song_id: int | None = None,
    song_title: str | None = None,
    artist: str | None = None,
    replace: bool = False,
    public_song_id: int | None = None,
    public_artist_id: int | None = None,
) -> Saved:
    """Save a project of the Personal Vault to the Private Library (section 10.2).

    The song is ``song_id``, or the owner's song called ``song_title`` by ``artist``, made when it
    does not exist. ``replace`` saves an edit copy over the version it was made from (section
    10.6); the song and the version name are then that version's.

    A public song or artist chosen in the dialog (Phase 13) is the owner's song or artist that
    stands for it, found or made by :mod:`aitu_backend.library.pull` and linked to it
    (``public_id``), so the Private Library and the Public Library name the same song.
    """
    # pull imports this module (for its refusals), so it is imported here.
    from aitu_backend.library import pull  # noqa: PLC0415

    where = locate.project(project_id)
    if where.layer != "vault" or where.owner_id != owner:
        raise Refused("Only a project of your Projects can be saved to the library")
    with bundle.project_lock(project_id):
        project = bundle.read_project(project_id)
        _check_ready(project)
        if replace:
            return _replace(project, owner)

        with session() as db:
            title = None
            found: Song | None
            if song_id is not None:
                found = rows.song(db, owner, song_id)
            elif public_song_id is not None:
                found = pull.find_private_song(db, owner, public_song_id)
            else:
                title = rows.clean(song_title, "A song's title")
                found = rows.find_song(db, owner, title, artist)
            if found is not None:
                name = rows.check_version_name(db, found.id, version_name)
                known_song = found.id
            else:
                name = rows.clean(version_name, "A version name", rows.VERSION_LIMIT)
                known_song = None
            if artist is not None and artist.strip():
                rows.clean(artist, "An artist's name")
            # An edit copy has its song's metadata (implementation 04-3); read before the move
            # below makes it an ordinary version.
            edited_song = metadata.edited_songs(db, [project_id]).get(project_id)

        part_ids = [entry.id for entry in project.parts]
        plans = _compact(project)
        source = paths.project_dir_at(project_id, owner, "vault")
        target = paths.project_dir_at(project_id, owner, "private")
        if target.exists():
            for plan in plans:
                compact.discard(plan)
            raise Refused("The library already has a project with this id")
        target.parent.mkdir(parents=True, exist_ok=True)
        # A page that plays the piece may be writing its joined audio into the folder being moved.
        with piece_audio.held(part_ids):
            shutil.move(str(source), str(target))
            with session() as db:
                row = db.get(Project, project_id)
                assert row is not None
                row.layer = "private"
                row.based_on = None
                row.level_of = None
            locate.forget(project_id)

        replaced = _apply(plans)
        project = bundle.read_project(project_id)
        if project.based_on is not None or project.level_of is not None:
            # A copy saved as a new version stops being a copy (an edit copy, or a level copy).
            bundle.write_project(
                project.model_copy(update={"based_on": None, "level_of": None}), touch=False
            )
        _drop_temporary(project_id, owner, part_ids)
        bundle.sync_audio_refs(project_id)
        audio_files.delete_unused(replaced)

        with session() as db:
            if public_song_id is not None:
                song = pull.private_song_for(db, owner, public_song_id)
            elif known_song is not None:
                song = rows.song(db, owner, known_song)
            else:
                if public_artist_id is not None:
                    artist = pull.private_artist_for(db, owner, public_artist_id).name
                song = rows.make_song(db, owner, title or "", artist)
            version = PrivateVersion(song_id=song.id, version_name=name, project_id=project_id)
            db.add(version)
            db.flush()
            # Implementation 04-3, Phase 1: the song gets the project's metadata, and the project
            # leaves the folders of My projects (the folders of My Library are another tree).
            metadata.add_project_tags_to_song(db, owner, project_id, song.id)
            if edited_song is not None:
                metadata.add_song_tags_to_song(db, owner, edited_song, song.id)
            folders.drop_project_folders(db, project_id)
            return Saved(song_id=song.id, version_id=version.id, project_id=project_id)


def _replace(copy: ProjectFile, owner: int) -> Saved:
    """The edit copy's content becomes the version's; the copy is deleted (section 10.6)."""
    library_id = copy.based_on
    if not library_id:
        raise Refused("This project is not a copy of a version of your library")
    try:
        where = locate.project(library_id)
    except locate.NotFound:
        raise Refused(
            "The version this project edits was deleted: save it as a new version"
        ) from None
    if where.layer != "private" or where.owner_id != owner:
        raise Refused("This project is not a copy of a version of your library")
    with session() as db:
        version = rows.version_of_project(db, library_id)
        if version is None:
            raise Refused("The version this project edits was deleted: save it as a new version")
        saved = Saved(song_id=version.song_id, version_id=version.id, project_id=library_id)
        # The copy's own metadata rows, if any are left, go to the song (implementation 04-3).
        metadata.add_project_tags_to_song(db, owner, copy.id, version.song_id)

    with bundle.project_lock(library_id):
        replaced = _apply(_compact(copy))
        copy = bundle.read_project(copy.id)
        snapshot(library_id, "replaced")
        _write_into(
            library_id,
            copy,
            [paths.part_dir(entry.id) for entry in copy.parts],
            [paths.part_cache_dir(entry.id) for entry in copy.parts],
        )
        bundle.sync_audio_refs(library_id)
    # A page that plays the copy may be writing its joined audio into the folder being deleted.
    with piece_audio.held(bundle.part_ids_of(copy.id)):
        bundle.delete_project(copy.id)
    audio_files.delete_unused(replaced)
    return saved


def _write_into(
    library_id: str,
    source: ProjectFile,
    part_dirs: list[Path],
    cache_dirs: list[Path | None],
) -> None:
    """The content of ``source`` (its ``project.json`` and the files of its parts) becomes the
    library project's. The library project keeps its id and its parts' ids, in order."""
    library = bundle.read_project(library_id)
    old_ids = [entry.id for entry in library.parts]
    entries = [
        entry.model_copy(update={"id": old_ids[index] if index < len(old_ids) else bundle.new_id()})
        for index, entry in enumerate(source.parts)
    ]
    gone = old_ids[len(entries) :]
    with session() as db:
        for part_id in gone:
            row = db.get(Part, part_id)
            if row is not None:
                db.delete(row)
        db.flush()
        for index, entry in enumerate(entries):
            if db.get(Part, entry.id) is None:
                db.add(Part(id=entry.id, project_id=library_id, position=index))
    locate.forget(library_id)

    root = paths.project_dir(library_id)
    for part_id in gone:
        shutil.rmtree(root / "parts" / part_id, ignore_errors=True)
        shutil.rmtree(root / "cache" / part_id, ignore_errors=True)
    for index, entry in enumerate(entries):
        folder = root / "parts" / entry.id
        folder.mkdir(parents=True, exist_ok=True)
        for name in VERSION_FILES:
            origin = part_dirs[index] / name
            if origin.is_file():
                # A copy with a new time: the caches keyed by a file's time see a new file.
                shutil.copyfile(origin, folder / name)
            else:
                (folder / name).unlink(missing_ok=True)
        cache = root / "cache" / entry.id
        shutil.rmtree(cache, ignore_errors=True)
        cache.mkdir(parents=True)
        from_cache = cache_dirs[index]
        if from_cache is not None and from_cache.is_dir():
            for path in [
                *(from_cache / name for name in CACHE_FILES),
                *from_cache.glob("src-*.wav"),
            ]:
                if path.is_file():
                    shutil.copyfile(path, cache / path.name)
        split_cache.forget(entry.id)
    bundle.write_project(
        source.model_copy(
            update={
                "id": library_id,
                "owner_id": library.owner_id,
                "created_at": library.created_at,
                "origin": library.origin,
                "based_on": None,
                "revision": library.revision + 1,
                "parts": entries,
            }
        )
    )
    for entry in entries:
        bundle.step_changed(entry.id)


# ------------------------------------------------------------------- history


def _numbers(project_id: str) -> list[int]:
    root = paths.saved_versions_dir(project_id)
    if not root.is_dir():
        return []
    return sorted(
        int(path.name[1:])
        for path in root.iterdir()
        if path.is_dir() and path.name.startswith("v") and path.name[1:].isdigit()
    )


def snapshot(project_id: str, reason: str) -> int:
    """Keep the current state of a library project in its history. Returns its number."""
    number = (_numbers(project_id) or [0])[-1] + 1
    target = paths.saved_version_dir(project_id, number)
    temporary = target.with_name(f".{target.name}.tmp")
    shutil.rmtree(temporary, ignore_errors=True)
    temporary.mkdir(parents=True)
    root = paths.project_dir(project_id)
    project = bundle.read_project(project_id)
    shutil.copyfile(root / "project.json", temporary / "project.json")
    for entry in project.parts:
        folder = temporary / "parts" / entry.id
        folder.mkdir(parents=True)
        for name in VERSION_FILES:
            if (root / "parts" / entry.id / name).is_file():
                shutil.copy2(root / "parts" / entry.id / name, folder / name)
    (temporary / "snapshot.json").write_text(
        json.dumps({"version": number, "savedAt": _now().isoformat(), "reason": reason}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    temporary.rename(target)
    return number


@dataclass(frozen=True)
class Earlier:
    number: int
    saved_at: datetime
    reason: str


def history(project_id: str) -> list[Earlier]:
    """The earlier states of a library project, the newest first."""
    out: list[Earlier] = []
    for number in reversed(_numbers(project_id)):
        path = paths.saved_version_dir(project_id, number) / "snapshot.json"
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
            moment = datetime.fromisoformat(body["savedAt"])
            reason = REASONS.get(body.get("reason", ""), body.get("reason", ""))
        except (OSError, ValueError, KeyError):
            continue
        out.append(Earlier(number=number, saved_at=moment, reason=reason))
    return out


def restore(project_id: str, number: int) -> None:
    """Make an earlier state the version's content again; the current one goes to the history."""
    folder = paths.saved_version_dir(project_id, number)
    if not (folder / "project.json").is_file():
        raise rows.NotFound(f"No earlier state {number}")
    with bundle.project_lock(project_id):
        source = ProjectFile.model_validate_json((folder / "project.json").read_text("utf-8"))
        kept = snapshot(project_id, "restored")
        _write_state(project_id, folder, source)
        if not sheet_ready(bundle.read_project(project_id)):
            # Put back the state it replaced, and forget that copy of it: nothing changed.
            kept_folder = paths.saved_version_dir(project_id, kept)
            _write_state(
                project_id,
                kept_folder,
                ProjectFile.model_validate_json((kept_folder / "project.json").read_text("utf-8")),
            )
            shutil.rmtree(kept_folder)
            bundle.sync_audio_refs(project_id)
            raise Refused(
                "This earlier state has no piano sheet, and a version of the library must have one"
            )
        bundle.sync_audio_refs(project_id)


def _write_state(project_id: str, folder: Path, source: ProjectFile) -> None:
    """The state kept in ``folder`` (one of the history) becomes the library project's."""
    _write_into(
        project_id,
        source,
        [folder / "parts" / entry.id for entry in source.parts],
        [None] * len(source.parts),
    )


# ----------------------------------------------------------------- edit copies


def open_edit(library_id: str, *, owner: int) -> str:
    """The vault copy that edits a version: the one already open, or a new one (section 10.6)."""
    where = locate.project(library_id)
    if where.layer != "private" or where.owner_id != owner:
        raise Refused("Only a version of your own library can be edited")
    with session() as db:
        existing = rows.edit_copies(db, owner, [library_id]).get(library_id)
    if existing is not None:
        return existing
    library = bundle.read_project(library_id)
    copy = bundle.duplicate_project(library_id, owner_id=owner, layer="vault", title=library.title)
    bundle.write_project(
        copy.model_copy(update={"based_on": library_id, "origin": {"editOf": library_id}}),
        touch=False,
    )
    # The copy has no metadata of its own: it shows and changes its song's (implementation 04-3).
    return copy.id


def _forget_edits_of(owner: int, library_id: str, song_id: int) -> None:
    """The edit copies of a deleted version become ordinary projects of the vault, with the song's
    metadata as their own (implementation 04-3)."""
    with session() as db:
        copies = list(
            db.scalars(
                select(Project.id).where(Project.owner_id == owner, Project.based_on == library_id)
            )
        )
        for copy_id in copies:
            metadata.copy_song_tags(db, owner, song_id, copy_id)
        db.execute(update(Project).where(Project.id.in_(copies)).values(based_on=None))
    for copy_id in copies:
        with bundle.project_lock(copy_id):
            project = bundle.read_project(copy_id)
            bundle.write_project(project.model_copy(update={"based_on": None}), touch=False)


def level_copy(project_id: str, *, owner: int, title: str) -> tuple[str, dict[str, str]]:
    """A new project of My projects for a level of the whole sheet (implementation 04-3, Phase 4, plan section
    5.8): a copy of the project (a project of My projects, or a version of the owner's My Library) named ``title``,
    with ``level_of`` the project it was written from (the original of a level copy, so a level of a level shares the
    same song). It is not an edit copy (no ``based_on``): **Edit** keeps opening the user's own copy. It shares the
    song's metadata (:func:`metadata.homes`); a copy of a project of My projects goes into its folders, as
    **Duplicate** does. Returns the copy's id and the map of the part ids."""
    where = locate.project(project_id)
    if where.owner_id != owner or where.layer not in ("vault", "private"):
        raise Refused("Only a project or a version of your own can have a level")
    source = bundle.read_project(project_id)
    original = source.level_of or project_id
    copy = bundle.duplicate_project(project_id, owner_id=owner, layer="vault", title=title)
    copy = bundle.write_project(
        copy.model_copy(
            update={"based_on": None, "level_of": original, "origin": {"levelOf": project_id}}
        ),
        touch=False,
    )
    if where.layer == "vault":
        with session() as db:
            folders.copy_project_folders(db, project_id, copy.id)
    parts = {old.id: new.id for old, new in zip(source.parts, copy.parts)}
    return copy.id, parts


def release_levels(owner: int, project_id: str) -> None:
    """Before a project is deleted: its level copies keep its metadata as their own and stop
    pointing at it (implementation 04-3, Phase 4)."""
    with session() as db:
        copies = metadata.release_levels(db, owner, project_id)
    for copy_id in copies:
        with bundle.project_lock(copy_id):
            project = bundle.read_project(copy_id)
            bundle.write_project(project.model_copy(update={"level_of": None}), touch=False)


def delete_version(version_id: int, *, owner: int) -> None:
    """Delete a version and its project, its history, and the audio no other project uses."""
    with session() as db:
        version = rows.version(db, owner, version_id)
        project_id = version.project_id
    release_levels(owner, project_id)
    with session() as db:
        version = rows.version(db, owner, version_id)
        song_id = version.song_id
        db.delete(version)
    _forget_edits_of(owner, project_id, song_id)
    bundle.delete_project(project_id)


def delete_song(song_id: int, *, owner: int) -> None:
    """Delete a song with every version it has."""
    with session() as db:
        song = rows.song(db, owner, song_id)
        version_ids = [one.id for one in rows.versions_of(db, [song.id])[song.id]]
    for version_id in version_ids:
        delete_version(version_id, owner=owner)
    with session() as db:
        db.delete(rows.song(db, owner, song_id))
