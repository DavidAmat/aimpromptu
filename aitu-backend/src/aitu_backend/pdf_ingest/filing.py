"""The one call point that files a written work in the classical catalog (implementation 09, Phase 5; the catalog is Phase 6's).

:func:`file_work` is called after a work's piece is written. The function it calls is
``aitu_backend.library.classical.file_work(project_id, work, source_pdf, file_hint, *, source_sha1=None)``: idempotent, it may
raise, and it reads the owner from the project row. ``source_pdf`` is the book's library path (``Chopin/nocturnes/x.pdf``), never
the job's copy. The module is imported here, when it is called, because it may be missing or unfinished: that is recorded as
``not-yet`` in the work's state file, and a resume calls it again, as it does after an error. A filed work leaves the Projects list
(``GET /projects?classical=true`` shows it).
"""

from __future__ import annotations

from typing import Any

from aitu_backend.skeleton.model import FileHint, Work

__all__ = ["NotYet", "file_work"]


class NotYet(Exception):
    """The catalog module is not there (yet): nothing was filed."""


def file_work(
    project_id: str,
    work: Work,
    pdf_path: str,
    file_hint: FileHint | None,
    sha1: str | None = None,
) -> Any:
    """File the work of ``project_id`` in the catalog; returns what the catalog says (its row id). Raises :class:`NotYet` when
    the catalog module cannot be imported, and whatever the catalog raises."""
    try:
        from aitu_backend.library import classical  # noqa: PLC0415 - Phase 6's module
    except ImportError as exc:
        raise NotYet(f"aitu_backend.library.classical is not available: {exc}") from exc
    function = getattr(classical, "file_work", None)
    if function is None:
        raise NotYet("aitu_backend.library.classical has no file_work yet")
    return function(project_id, work, pdf_path, file_hint, source_sha1=sha1)
