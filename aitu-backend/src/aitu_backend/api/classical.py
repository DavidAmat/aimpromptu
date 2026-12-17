"""``/classical``: the classical music section (implementation 09, Phase 6, section 3.3 of the notes).

A work is a normal project of the Personal Vault with one row of ``classical_works`` (:mod:`aitu_backend.library.classical`).
Every route sees only the signed-in user's rows. The title of a row is the title of its project. A work read from several books is
one row: the same work is never there twice (:func:`~aitu_backend.library.classical.groups_of`).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from aitu_backend.db.users import current_user_id
from aitu_backend.library import classical, flow, opening, rows
from aitu_backend.storage import bundle

router = APIRouter(prefix="/classical", tags=["classical"])


class _Camel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class WorkRow(_Camel):
    """One work, as the page lists it."""

    project_id: str = Field(..., alias="projectId")
    #: The first part of the project: the id the piece page opens.
    part_id: str | None = Field(None, alias="partId")
    title: str
    composer: str
    composer_source: str = Field(..., alias="composerSource")
    genre: str
    genre_source: str = Field(..., alias="genreSource")
    opus: str | None = None
    number: str | None = None
    musical_key: str | None = Field(None, alias="musicalKey")
    catalogue: str | None = None
    review: bool = False
    #: The file name only, never the folder.
    source_file: str = Field(..., alias="sourceFile")
    first_page: int = Field(..., alias="firstPage")
    last_page: int = Field(..., alias="lastPage")
    #: The version of the opening of the work (its first right-hand bars drawn small, and played): it changes when the
    #: sheet of the part changes; ``null`` when the part has no sheet. The picture and the sound are
    #: ``/classical/works/{projectId}/opening.svg?v=<opening>`` and ``opening.wav?v=<opening>``.
    opening: str | None = None


class WorksOut(_Camel):
    works: list[WorkRow]


class WorkIn(_Camel):
    """**Edit details**: any of the fields; an empty optional field clears it. An empty title, composer or genre is 422."""

    title: str | None = Field(None, max_length=300)
    composer: str | None = Field(None, max_length=200)
    genre: str | None = Field(None, max_length=200)
    opus: str | None = Field(None, max_length=100)
    number: str | None = Field(None, max_length=100)
    musical_key: str | None = Field(None, alias="musicalKey", max_length=100)
    catalogue: str | None = Field(None, max_length=100)


def _source_file(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def work_row(entry: classical.Entry, versions: dict[str, str | None] | None = None) -> WorkRow:
    row = entry.row
    if versions is None:
        versions = opening.versions([(row.owner_id, row.project_id, entry.part_id)])
    return WorkRow(
        project_id=row.project_id,
        part_id=entry.part_id,
        title=entry.title,
        composer=row.composer,
        composer_source=row.composer_source,
        genre=row.genre,
        genre_source=row.genre_source,
        opus=row.opus,
        number=row.number,
        musical_key=row.musical_key,
        catalogue=row.catalogue,
        review=bool(row.review),
        source_file=_source_file(row.source_pdf),
        first_page=row.first_page,
        last_page=row.last_page,
        opening=versions.get(row.project_id),
    )


@router.get("/works", response_model=WorksOut, response_model_by_alias=True)
def list_works() -> WorksOut:
    """The works of the current user, already in the order of the page: composers and genres by name ("Other" last), works by
    opus number, number, catalogue number, source file and first page. A work read from several books is one row."""
    entries = classical.shown_of(current_user_id())
    versions = opening.versions([(entry.row.owner_id, entry.row.project_id, entry.part_id) for entry in entries])
    return WorksOut(works=[work_row(entry, versions) for entry in entries])


def _own_work(project_id: str) -> classical.Entry:
    entry = classical.entry_of(current_user_id(), project_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"No classical work with id '{project_id}'")
    return entry


def _cache(asked: str | None, now: str) -> dict[str, str]:
    """A file of the version the page asked for never changes (the version is in the address); any other waits."""
    if asked == now:
        return {"Cache-Control": "private, max-age=31536000, immutable"}
    return {"Cache-Control": "private, no-cache"}


@router.get("/works/{project_id}/opening.svg")
def opening_picture(project_id: str, v: str | None = None) -> Response:
    """The first bars of the right hand of a work on one staff, drawn by the app's engine (404: another user's work, or a
    part with no sheet)."""
    entry = _own_work(project_id)
    try:
        found, path = opening.svg_file(entry.row.owner_id, project_id, entry.part_id or "")
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="This work has no sheet to draw") from exc
    return Response(path.read_bytes(), media_type="image/svg+xml", headers=_cache(v, found))


@router.get("/works/{project_id}/opening.wav")
def opening_sound(project_id: str, v: str | None = None) -> Response:
    """The same stretch, both hands, played (404: another user's work, or a part with no sheet)."""
    entry = _own_work(project_id)
    try:
        found, path = opening.wav_file(entry.row.owner_id, project_id, entry.part_id or "")
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="This work has no sheet to play") from exc
    return FileResponse(path, media_type="audio/wav", headers=_cache(v, found))


@router.patch("/works/{project_id}", response_model=WorkRow, response_model_by_alias=True)
def change_work(project_id: str, body: WorkIn) -> WorkRow:
    """Edit the details of a work. A changed field is kept by a later filing of the same work; ``review`` becomes false on any
    save. The title goes to the project."""
    changes = {name: getattr(body, name) for name in body.model_fields_set if name in classical.FIELD_OF_ATTRIBUTE}
    changes = {classical.FIELD_OF_ATTRIBUTE[name]: value for name, value in changes.items()}
    try:
        # the other copies of the work take the same details, so that they stay one work
        for copy in classical.copies_of(current_user_id(), project_id)[1:]:
            classical.edit(current_user_id(), copy, changes)
        entry = classical.edit(current_user_id(), project_id, changes)
    except rows.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return work_row(entry)


class DeletedOut(_Camel):
    #: The projects deleted: the work and its copies from other books.
    projects: int


@router.delete("/works/{project_id}", response_model=DeletedOut, response_model_by_alias=True)
def delete_work(project_id: str) -> DeletedOut:
    """Delete a work: its project and those of its copies from other books (else one of them would take its place)."""
    _own_work(project_id)
    copies = classical.copies_of(current_user_id(), project_id)
    for copy in copies:
        flow.release_levels(current_user_id(), copy)
        bundle.delete_project(copy)
    return DeletedOut(projects=len(copies))


class RenameIn(_Camel):
    """A composer (no ``genre``) or one genre of that composer, and its new name."""

    composer: str
    genre: str | None = None
    name: str = Field(..., max_length=200)


class RenamedOut(_Camel):
    works: int


@router.post("/rename", response_model=RenamedOut, response_model_by_alias=True)
def rename_folder(body: RenameIn) -> RenamedOut:
    """Rename a composer or a genre for all its works; a name that exists joins the two."""
    try:
        return RenamedOut(works=classical.rename(current_user_id(), body.composer, body.genre, body.name))
    except rows.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
