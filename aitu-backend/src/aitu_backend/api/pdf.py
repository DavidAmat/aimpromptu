"""`/pdf` — the PDF of a printed piano sheet becomes a piece (implementation 07, Phase 7; plan section 4.4).

* ``POST /pdf/upload``: the PDF (multipart ``file``, optional ``title``) becomes a new project of the Personal
  Vault, with one part of source kind ``pdf`` and no notes yet (201: the ids, the title, the page count).
* ``GET /pdf/{uuid}``: what the part knows of its PDF (``pdf_piece.piece.info``) and whether a reading is going.
* ``GET /pdf/{uuid}/pages/{page}.png?width=``: a small picture of a page, for the page choice.
* ``POST /pdf/{uuid}/read`` ``{"pages": "1-3, 5"}`` (or a list): the job ``pdf-read:<uuid>`` reads those pages and
  writes ``notes.pmn``, ``sheet.f1`` and the piano sound (202: follow ``GET /pdf/progress/{jobId}``). It goes
  through the GPU queue, one GPU job at a time as a transcription, when the reader will use the GPU; on the CPU
  it does not wait (one CPU reading at a time inside ``pdf_piece.reading``). A second press while it runs joins it.
* ``POST /pdf/{uuid}/read/stop``: stops the reading (on the CPU at once, on the GPU after the page in progress).
* ``GET /pdf/progress/{jobId}``: the SSE stream of the job, stages ``measure``, ``read`` (one tick per page),
  ``write``; it ends with ``event: done``.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from aitu_backend.audio import store as audio_store
from aitu_backend.db.users import current_user_id
from aitu_backend.auth.dependencies import require_job
from aitu_backend.pdf_piece import networks, piece
from aitu_backend.schemas.metadata import AudioSource
from aitu_backend.transcription import jobs

router = APIRouter(prefix="/pdf", tags=["pdf"])


class UploadOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    project_id: str = Field(alias="projectId")
    part_id: str = Field(alias="partId")
    title: str
    pages: int


class ReadRequest(BaseModel):
    #: The pages of the piece, from 1: ``"1-3, 5"`` or ``[1, 2, 3, 5]``.
    pages: str | list[int]


class ReadOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str = Field(alias="jobId")
    status: str
    pages: list[int]
    #: Where the networks will run: ``cuda`` (the GPU had room, about 30 s a page) or ``cpu`` (about 2.5 min a page).
    device: str


def _pdf_part_or_404(audio_uuid: str) -> dict[str, Any]:
    try:
        metadata = audio_store.read_metadata(audio_uuid)
    except audio_store.AudioNotFound as exc:
        raise HTTPException(status_code=404, detail=f"No piece with id '{audio_uuid}'") from exc
    if metadata.source != AudioSource.PDF:
        raise HTTPException(status_code=404, detail="This piece was not made from a PDF.")
    try:
        return piece.info(audio_uuid)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/upload", response_model=UploadOut, response_model_by_alias=True, status_code=201)
def upload_pdf(
    file: Annotated[UploadFile, File()], title: Annotated[str | None, Form()] = None
) -> UploadOut:
    """A PDF from the user's disk becomes a new project (no notes until its pages are read)."""
    try:
        made = piece.ingest(file.file, file.filename or "", owner_id=current_user_id(), title=title)
    except piece.NotAPdf as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return UploadOut(
        project_id=made.project_id, part_id=made.part_id, title=made.title, pages=made.pages
    )


@router.get("/progress/{job_id}")
def pdf_progress(job_id: str) -> StreamingResponse:
    """SSE stream of a reading, ending with a named `done`."""
    found = jobs.get(job_id)
    if found is not None:
        require_job(found.owner_id, job_id)
    return StreamingResponse(
        jobs.stream(job_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{audio_uuid}")
def get_pdf(audio_uuid: str) -> dict[str, Any]:
    """The PDF of a piece: its file name, page count, size, when it was uploaded, the last reading, and the job
    reading it now (``jobId``, or ``None``)."""
    payload = _pdf_part_or_404(audio_uuid)
    running = jobs.active(f"pdf-read:{audio_uuid}")
    return {**payload, "jobId": running.id if running is not None else None}


@router.get("/{audio_uuid}/pages/{page}.png")
def get_page(
    audio_uuid: str,
    page: int,
    width: Annotated[int, Query(ge=piece.PICTURE_MIN, le=piece.PICTURE_MAX)] = 240,
) -> FileResponse:
    """A picture of one page (from 1), ``width`` pixels wide."""
    _pdf_part_or_404(audio_uuid)
    try:
        path = piece.picture(audio_uuid, page, width)
    except IndexError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@router.post(
    "/{audio_uuid}/read", response_model=ReadOut, response_model_by_alias=True, status_code=202
)
def read_pdf(audio_uuid: str, body: ReadRequest) -> ReadOut:
    """Read the chosen pages into the piece, in the background (module docstring)."""
    payload = _pdf_part_or_404(audio_uuid)
    try:
        # the limit is for a user's choice: a work cut from a book by the ingest reads all its pages
        limit = None if payload.get("book") else piece.MAX_PAGES_READ
        pages = piece.pages_of(body.pages, int(payload["pages"]), limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    running = jobs.active(f"pdf-read:{audio_uuid}")
    if running is not None:
        return ReadOut(job_id=running.id, status=running.status, pages=pages, device="")
    try:
        networks.check()
        device = networks.device()
    except networks.NetworksError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    def work(reporter: Any) -> Any:
        return piece.read_and_write(audio_uuid, pages, reporter=reporter)

    def describe(written: Any) -> dict[str, Any]:
        return {
            "notes": written.notes,
            "pages": written.pages,
            "device": written.device,
            "seconds": written.seconds,
            "problems": len(written.problems),
        }

    piece.arm(audio_uuid)
    started = jobs.submit(
        work, gpu=device == "cuda", key=f"pdf-read:{audio_uuid}", describe=describe
    )
    return ReadOut(job_id=started.id, status=started.status, pages=pages, device=device)


@router.post("/{audio_uuid}/read/stop", status_code=202)
def stop_reading(audio_uuid: str) -> dict[str, bool]:
    """Stop the reading of the piece; ``stopped`` says whether one was going."""
    _pdf_part_or_404(audio_uuid)
    return {"stopped": piece.stop(audio_uuid)}
