"""The weights of the PDF sheet reader, as the app checks them (implementation 08, Phase 5).

The reader is :mod:`aitu_backend.ocr` (the scene-9 reader of implementation 08). Its weight files (about 150 MB, the
detectors of Phase 3B) live outside git, in ``<AITU_OMR_MODELS>/ocr08/`` (:mod:`aitu_backend.ocr.weights`). Before a
reading, :func:`check` compares each file's size and SHA-256 with ``ocr/models.json``: the reader's measured
readings hold only for those files.

**The device of a reading** (:func:`device`). With ``AITU_DEVICE=cpu`` (a laptop, the tests) the reader runs on the
CPU. Otherwise it runs on the GPU when the GPU has :data:`GPU_ROOM_GB` of free memory at the start of the reading, and
on the CPU when it has not (the transcription model, another project). It gives the same readings on both, only slower
on the CPU. Either way the reading runs in a child process (:mod:`aitu_backend.pdf_piece.reading`): the reader caps
the GPU memory of its process, and the backend's other models must keep theirs.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from aitu_backend import config

__all__ = ["GPU_ROOM_GB", "NetworksError", "check", "choose_device", "device", "folder"]

log = logging.getLogger(__name__)

#: The GPU is "free" for a reading when it has this much memory free: the reader holds at most 4 GB (the cap of its
#: detectors, ``Scene.GPU_BYTES``), plus the CUDA context.
GPU_ROOM_GB = 5.0

_lock = threading.Lock()
_checked: set[tuple] = set()


class NetworksError(RuntimeError):
    """The weights cannot be used. The message says what to do, in plain words."""


def folder() -> Path:
    """The folder of the weights; :class:`NetworksError` when ``AITU_OMR_MODELS`` is not set."""
    from aitu_backend.ocr import weights  # noqa: PLC0415

    where = weights.folder()
    if where is None:
        raise NetworksError(
            "The PDF reader has no weights: set AITU_OMR_MODELS to their folder (compose.yaml sets "
            "/home/app/omr). ocr/lab/export_app.py weights places them in its ocr08 folder."
        )
    return where


def check() -> Path:
    """The folder of the weights once every file matches ``ocr/models.json`` (the hashes once per file state)."""
    from aitu_backend.ocr import weights  # noqa: PLC0415

    where = folder()
    try:
        files = weights.check(where, hashes=False)  # sizes first: fast, and a missing file is said here
        key = (str(where), *((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in files))
        with _lock:
            if key not in _checked:
                weights.check(where, hashes=True)
                _checked.add(key)
    except weights.ModelError as exc:
        raise NetworksError(str(exc)) from exc
    return where


def choose_device(room_gb: float = GPU_ROOM_GB) -> str:
    """``"cuda"`` when a GPU is there and has ``room_gb`` of free memory, else ``"cpu"``."""
    try:
        import torch  # noqa: PLC0415
    except ImportError:
        return "cpu"
    if not torch.cuda.is_available():
        return "cpu"
    try:
        free, _ = torch.cuda.mem_get_info()
    except RuntimeError:
        return "cpu"
    return "cuda" if free >= room_gb * 2**30 else "cpu"


def device() -> str:
    """``cpu`` when ``AITU_DEVICE`` is ``cpu``; otherwise ``cuda`` when the GPU has room, else ``cpu``."""
    if config.device() == "cpu":
        return "cpu"
    return choose_device()
