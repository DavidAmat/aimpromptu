"""`/pdf-ingest`: a big music PDF becomes one piece per work (implementation 09, Phase 5). The master user only.

* ``POST /pdf-ingest`` (multipart ``file``; optional ``libraryPath``, ``structure`` ``llm``|``decoder``, ``titlePrefix``): the PDF is
  checked as ``/pdf/upload`` checks it and the job starts (202: ``ingestId``, ``jobId``).
* ``GET /pdf-ingest``: every job, newest first, with its status (``interrupted`` for a job the file says is running and nobody holds).
* ``GET /pdf-ingest/{id}``: the job, its works (state files) and its report.
* ``POST /pdf-ingest/{id}/stop`` and ``/resume`` (body ``{"retryFailed": true}``: read again the failed pages and líneas and write again
  the works they touch, also on a done job that has failures).
* ``GET /pdf-ingest/{id}/progress``: the SSE stream of the running job (stages ``segment``, ``skeleton``, ``read``, ``write``),
  ending with ``event: done``.

The job runs on a thread of :mod:`aitu_backend.transcription.jobs`; its reading is a GPU job that gives way to others.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from aitu_backend.pdf_ingest import job as ingest
from aitu_backend.pdf_ingest import state
from aitu_backend.pdf_piece import piece
from aitu_backend.storage import paths
from aitu_backend.transcription import jobs

router = APIRouter(prefix="/pdf-ingest", tags=["pdf-ingest"])


def _key(ingest_id: str) -> str:
    return f"pdf-ingest:{ingest_id}"


def _job_or_404(ingest_id: str) -> state.JobDir:
    job = state.JobDir(ingest_id)
    if not job.exists():
        raise HTTPException(status_code=404, detail=f"No ingest job '{ingest_id}'")
    return job


def _start(ingest_id: str, retry_failed: bool = False) -> jobs.Job:
    return jobs.submit(
        lambda reporter: ingest.run_job(ingest_id, reporter, retry_failed=retry_failed),
        key=_key(ingest_id),
    )


@router.post("", status_code=202)
def upload(
    file: Annotated[UploadFile, File()],
    library_path: Annotated[str | None, Form(alias="libraryPath")] = None,
    structure: Annotated[str, Form()] = "llm",
    title_prefix: Annotated[str, Form(alias="titlePrefix")] = "",
) -> dict[str, Any]:
    name = (file.filename or "").rsplit("/", 1)[-1]
    if not name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=422, detail=f"'{name or 'The file'}' is not a PDF file (.pdf)."
        )
    if structure not in ("llm", "decoder"):
        raise HTTPException(status_code=422, detail="structure is 'llm' or 'decoder'.")
    folder = paths.tmp_dir()
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / f".ingest-{uuid.uuid4().hex}.pdf"
    try:
        size = 0
        with temporary.open("wb") as handle:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > piece.MAX_BYTES:
                    raise piece.NotAPdf(
                        f"This PDF is larger than {piece.MAX_BYTES // (1024 * 1024)} MB."
                    )
                handle.write(chunk)
        ingest_id = ingest.create(
            temporary,
            library_path=(library_path or name).strip() or name,
            structure=structure,
            title_prefix=title_prefix,
        )
    except piece.NotAPdf as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        temporary.unlink(missing_ok=True)
    started = _start(ingest_id)
    return {"ingestId": ingest_id, "jobId": started.id}


@router.get("")
def list_jobs() -> dict[str, Any]:
    return {"jobs": state.list_jobs()}


@router.get("/{ingest_id}")
def get_job(ingest_id: str) -> dict[str, Any]:
    job = _job_or_404(ingest_id)
    body = job.read()
    body["status"] = job.status()
    live = jobs.active(_key(ingest_id))
    return {
        **body,
        "jobId": live.id if live is not None else None,
        "works": job.work_states(),
        "report": ingest.report(ingest_id),
    }


@router.post("/{ingest_id}/stop", status_code=202)
def stop_job(ingest_id: str) -> dict[str, bool]:
    _job_or_404(ingest_id)
    return {"stopping": ingest.stop(ingest_id)}


class ResumeBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    #: Also read again the pages and líneas that failed, and write again the works they touch (a done job allowed).
    retry_failed: bool = Field(default=False, alias="retryFailed")


@router.post("/{ingest_id}/resume", status_code=202)
def resume_job(ingest_id: str, body: ResumeBody | None = None) -> dict[str, Any]:
    job = _job_or_404(ingest_id)
    retry = bool(body and body.retry_failed)
    status = job.status()
    live = jobs.active(_key(ingest_id))
    if live is not None or status == "running":
        raise HTTPException(status_code=409, detail="This job is running.")
    if status == "done" and not (retry and any(ingest.failures(ingest_id).values())):
        raise HTTPException(
            status_code=409,
            detail=(
                "This job is done." if not retry else "This job has no failed page, línea or work."
            ),
        )
    return {"ingestId": ingest_id, "jobId": _start(ingest_id, retry).id}


@router.get("/{ingest_id}/progress")
def progress(ingest_id: str) -> StreamingResponse:
    _job_or_404(ingest_id)
    live = jobs.active(_key(ingest_id))
    if live is None:
        raise HTTPException(status_code=409, detail="This job is not running.")
    return StreamingResponse(
        jobs.stream(live.id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
