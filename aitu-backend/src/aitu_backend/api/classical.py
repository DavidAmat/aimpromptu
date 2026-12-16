"""``/classical``: the classical music section (implementation 09, Phase 6, section 3.3 of the notes).

A work is a normal project of the Personal Vault with one row of ``classical_works`` (:mod:`aitu_backend.library.classical`).
Every route sees only the signed-in user's rows. The title of a row is the title of its project; to delete a work the page
calls ``DELETE /projects/{id}``.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from aitu_backend.db.users import current_user_id
from aitu_backend.library import classical, rows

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


def work_row(entry: classical.Entry) -> WorkRow:
    row = entry.row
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
    )


@router.get("/works", response_model=WorksOut, response_model_by_alias=True)
def list_works() -> WorksOut:
    """The works of the current user, already in the order of the page: composers and genres by name ("Other" last), works by
    opus number, number, catalogue number, source file and first page."""
    return WorksOut(works=[work_row(entry) for entry in classical.works_of(current_user_id())])


@router.patch("/works/{project_id}", response_model=WorkRow, response_model_by_alias=True)
def change_work(project_id: str, body: WorkIn) -> WorkRow:
    """Edit the details of a work. A changed field is kept by a later filing of the same work; ``review`` becomes false on any
    save. The title goes to the project."""
    changes = {name: getattr(body, name) for name in body.model_fields_set if name in classical.FIELD_OF_ATTRIBUTE}
    changes = {classical.FIELD_OF_ATTRIBUTE[name]: value for name, value in changes.items()}
    try:
        entry = classical.edit(current_user_id(), project_id, changes)
    except rows.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return work_row(entry)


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
