"""Where the weights of the PDF reader's detectors are, and the check of each file (implementation 08, Phase 5).

The files live outside git, in ``<AITU_OMR_MODELS>/ocr08/`` (``compose.yaml`` sets ``AITU_OMR_MODELS=/home/app/omr``;
``ocr/lab/export_app.py weights --to <folder>/ocr08`` places them). ``AITU_OCR_MODELS`` names another folder (the lab's
``/mnt/ssd2/aimpromptu/ocr/models`` in a test on the host). :func:`check` compares each file's size and SHA-256 with
``models.json``: the reader's measured readings hold only for those files.

The copied detector modules ask :func:`det` for their folders when they are imported, so the folder is fixed by the
environment of the process at that moment.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

__all__ = ["ModelError", "check", "det", "folder", "SUBFOLDER"]

SUBFOLDER = "ocr08"
FINGERPRINTS = Path(__file__).with_name("models.json")
#: A folder that does not exist: a module that asks for its weights before the folder is set fails with a clear message.
_NOWHERE = Path("/nonexistent/aitu-ocr-models")


class ModelError(RuntimeError):
    """The weights cannot be used. The message says what to do, in plain words."""


def folder() -> Path | None:
    """The folder of the weights, or ``None`` when neither ``AITU_OCR_MODELS`` nor ``AITU_OMR_MODELS`` is set."""
    own = os.environ.get("AITU_OCR_MODELS", "").strip()
    if own:
        return Path(own).expanduser()
    omr = os.environ.get("AITU_OMR_MODELS", "").strip()
    return Path(omr).expanduser() / SUBFOLDER if omr else None


def det(sub: str = "") -> Path:
    """``<folder>/det/<sub>``: the folder of one detector's runs (``sub`` = ``figuras``, ``grupos``...)."""
    root = folder() or _NOWHERE
    return root / "det" / sub if sub else root / "det"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check(where: Path | None = None, *, hashes: bool = True) -> list[Path]:
    """Every file of ``models.json`` in ``where`` (default :func:`folder`) with its size and SHA-256; :class:`ModelError` else."""
    where = where or folder()
    if where is None:
        raise ModelError("The PDF reader has no weights: set AITU_OMR_MODELS (compose.yaml sets /home/app/omr).")
    files = json.loads(FINGERPRINTS.read_text(encoding="utf-8"))["files"]
    out = []
    for f in files:
        p = Path(where) / f["path"]
        if not p.is_file():
            raise ModelError(f"The PDF reader's weight file {p} is missing: copy them with ocr/lab/export_app.py weights.")
        if p.stat().st_size != f["bytes"] or (hashes and _sha256(p) != f["sha256"]):
            raise ModelError(f"The PDF reader's weight file {p} is not the expected file: copy it again with ocr/lab/export_app.py weights.")
        out.append(p)
    return out
