"""The title of a work's project (implementation 09, Phase 5; the one title of the app is Phase 6's).

The title logic lives in :func:`aitu_backend.library.classical.display_title` (printed text only; opus and number when the title
does not hold them; the group when the title says nothing; else the file name), so the app has one title and not two. This module
is that function imported when the project is made (the module may be absent while Phase 6 is being written), the ``title_prefix``
of the trials, and a minimal fallback for a module that is missing or raises: the printed title, else the file name.
"""

from __future__ import annotations

import re
from typing import Any

from aitu_backend.skeleton.model import FileHint, Work

__all__ = ["fallback_title", "title_of"]

_MAX = 300


def fallback_title(work: Work, file_hint: FileHint | None = None) -> str:
    """The printed title (cleaned), else the file name's words; never empty."""
    printed = re.sub(r"[|_~]+", " ", work.printed.title or "")
    printed = re.sub(r"\s+", " ", printed.replace("\n", " ")).strip(" .,;:-–—\"'“”’‚")
    if len(re.findall(r"[^\W\d_]", printed)) >= 3:
        return printed[:_MAX]
    stem = (file_hint.stem if file_hint else "").replace("_", " ").strip()
    words = f"{stem} {work.index}" if stem else f"Work {work.index}"
    return words[:_MAX]


def title_of(work: Work, file_hint: FileHint | None = None, prefix: str = "") -> str:
    """``prefix`` + the app's display title of the work (:func:`display_title`), or the fallback."""
    title = ""
    try:
        from aitu_backend.library import (
            classical,
        )  # noqa: PLC0415 - Phase 6's module, loaded when used

        title = str(classical.display_title(work, file_hint)).strip()
    except Exception:  # noqa: BLE001 - missing, unfinished or failing: the fallback is a title too
        title = ""
    return f"{prefix}{title or fallback_title(work, file_hint)}"[: _MAX + len(prefix)]


def describe(work: Work) -> dict[str, Any]:
    """The printed fields of a work, for the report."""
    return work.printed.to_json()
