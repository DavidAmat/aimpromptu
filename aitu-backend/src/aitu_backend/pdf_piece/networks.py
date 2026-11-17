"""The networks of the PDF sheet reader, as the app uses them (implementation 07, Phase 6).

The three files (two image networks and a text detector) live outside git, in the folder that
``AITU_OMR_MODELS`` names (:func:`aitu_backend.config.omr_models_dir`). Before they are loaded,
:func:`aitu_backend.omr.models.check` compares each file's size and SHA-256 with
``omr/models.json``: the reader's measured readings hold only for those files.

**The device of a reading.** With ``AITU_DEVICE=cpu`` (a laptop, the tests) the reader runs on the
CPU. Otherwise it runs on the GPU when the GPU has :data:`~aitu_backend.omr.models.GPU_ROOM_GB` of
free memory at the start of the reading, and on the CPU when it has not (the transcription model,
another project). Unlike the transcription, the reader falls back to the CPU on purpose (plan
section 4.1): it gives the same notes there (Phase 1 of the research: 104 of 106 pages identical),
only slower.

The loaded networks are kept for the life of the process, one set per device (about 28 MB of
weights each). The GPU memory a page needs (up to 4.25 GB) is held by torch's cache after the page;
:func:`release` gives it back, and a reading on the GPU calls it when it ends.

    nets = networks.load()           # device chosen now
    try:
        out = reader.read_pdf(path, pages, nets, ...)
    finally:
        networks.release(nets)
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from aitu_backend import config
from aitu_backend.omr import models as omr_models

__all__ = ["NetworksError", "check", "device", "folder", "load", "loaded", "release"]

log = logging.getLogger(__name__)

_lock = threading.Lock()
_loaded: dict[tuple[str, str], omr_models.Models] = {}


class NetworksError(RuntimeError):
    """The networks cannot be used. The message says what to do, in plain words."""


def folder() -> Path:
    """The folder of the networks; :class:`NetworksError` when ``AITU_OMR_MODELS`` is not set."""
    value = config.omr_models_dir()
    if value is None:
        raise NetworksError(
            "The PDF reader has no networks: set AITU_OMR_MODELS to their folder (compose.yaml sets "
            "/home/app/omr). The research's copy_code.py --models places them there."
        )
    return value


def check() -> dict[str, Path]:
    """The path of each network once its size and SHA-256 match ``omr/models.json``."""
    where = folder()
    try:
        return omr_models.check(where)
    except omr_models.ModelError as exc:
        raise NetworksError(
            f"The PDF reader's networks in {where} are missing or not the expected files ({exc}). "
            "Copy them again with the research's copy_code.py --models."
        ) from exc


def device() -> str:
    """``cpu`` when ``AITU_DEVICE`` is ``cpu``; otherwise ``cuda`` when the GPU has room, else ``cpu``."""
    if config.device() == "cpu":
        return "cpu"
    return omr_models.choose_device()


def load(on: str | None = None) -> omr_models.Models:
    """The networks on ``on`` (``None``: :func:`device`), checked and loaded once per device."""
    on = on or device()
    where = folder()
    key = (str(where), on)
    with _lock:
        nets = _loaded.get(key)
        if nets is None:
            try:
                nets = omr_models.load(where, device=on)
            except omr_models.ModelError as exc:
                raise NetworksError(
                    f"The PDF reader's networks in {where} are missing or not the expected files "
                    f"({exc}). Copy them again with the research's copy_code.py --models."
                ) from exc
            _loaded[key] = nets
            log.info("Loaded the PDF reader's networks from %s on %s", where, on)
    return nets


def release(nets: omr_models.Models) -> None:
    """Give the GPU memory of a reading back (torch keeps it cached otherwise). Nothing on the CPU."""
    if nets.device != "cuda":
        return
    import torch  # noqa: PLC0415

    torch.cuda.empty_cache()


def loaded() -> list[str]:
    """What is loaded: ``pdf-reader (cuda)``."""
    with _lock:
        return [f"pdf-reader ({on})" for _, on in _loaded]
