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

**How many readers** (:func:`workers_for`, implementation 09, Phase 2). A reading runs a pool of reader processes
(:mod:`aitu_backend.pdf_piece.pool`): on the GPU ``AITU_OMR_GPU_WORKERS`` (8) of one thread each, fewer when the free
memory of the card (5.8 GB for the pool and about 1.1 GB each) or the cores are fewer; on the CPU ``AITU_OMR_CPU_WORKERS`` (1) of
``AITU_OMR_CPU_THREADS`` threads. Every worker reads exactly as the one process did.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from aitu_backend import config

__all__ = [
    "GPU_BASE_GB",
    "GPU_HEADROOM_GB",
    "GPU_ROOM_GB",
    "GPU_WORKER_GB",
    "NetworksError",
    "check",
    "choose_device",
    "device",
    "folder",
    "gpu_free_gb",
    "readers_that_fit",
    "threads_for",
    "workers_for",
]

log = logging.getLogger(__name__)

#: The GPU is "free" for a reading when it has this much memory free: the reader holds at most 4 GB (the cap of its
#: detectors, ``Scene.GPU_BYTES``), plus the CUDA context.
GPU_ROOM_GB = 5.0

#: What N reader processes take of the card, measured on the speed bench (implementation 09, Phase 5): the whole card peaked at
#: 14.1 GB with 8 readers, 15.6-16.0 with 10 and 18.3 with 12 (a straight line: about 5.7 GB + 1.05 GB a reader). The 5.7 is the big
#: passes, which take the lock one at a time (a reader's torch peak is 3.4-3.8 GB), and the base of the pool; each reader adds its CUDA
#: context and its small networks. The card's other users keep ``GPU_HEADROOM_GB`` free besides.
GPU_BASE_GB = 5.8
GPU_WORKER_GB = 1.1
GPU_HEADROOM_GB = 1.5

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
        files = weights.check(
            where, hashes=False
        )  # sizes first: fast, and a missing file is said here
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


def gpu_free_gb() -> float | None:
    """The free memory of the GPU in GB, or ``None`` when there is no GPU to ask."""
    try:
        import torch  # noqa: PLC0415

        if not torch.cuda.is_available():
            return None
        return torch.cuda.mem_get_info()[0] / 2**30
    except (ImportError, RuntimeError):
        return None


def threads_for(on: str) -> int:
    """The torch threads of each reader process: 1 on the GPU (more workers is the way to speed), else ``AITU_OMR_CPU_THREADS``."""
    return 1 if on == "cuda" else config.omr_cpu_threads()


def workers_for(on: str, *, free_gb: float | None = None, cores: int | None = None) -> int:
    """How many reader processes a reading on ``on`` starts (at least 1).

    On the GPU: ``AITU_OMR_GPU_WORKERS`` (default 8), lowered to what the free memory of the card allows
    (:data:`GPU_BASE_GB` for the pool, :data:`GPU_WORKER_GB` each, :data:`GPU_HEADROOM_GB` left over; ``free_gb`` is asked from the card when ``None``) and
    to the number of cores the reading may use (one thread each). On the CPU: ``AITU_OMR_CPU_WORKERS`` (default 1),
    each with its :func:`threads_for` threads on its own cores.
    """
    if cores is None:
        from aitu_backend.pdf_piece.worker import (
            cores_for,
        )  # noqa: PLC0415 - only the standard library

        cores = len(cores_for(sorted(config.omr_cpu_cores()), os.sched_getaffinity(0)))
    if on == "cpu":
        return max(1, min(config.omr_cpu_workers(), cores // threads_for(on)))
    asked = config.omr_gpu_workers()
    if free_gb is None:
        free_gb = gpu_free_gb()
    by_memory = (
        asked
        if free_gb is None
        else int((free_gb - GPU_BASE_GB - GPU_HEADROOM_GB) // GPU_WORKER_GB)
    )
    return max(1, min(asked, by_memory, cores))


def readers_that_fit(on: str, reserve_ram_gb: float = 0.0) -> int:
    """How many readers the whole machine has room for now under ``AITU_MACHINE_MAX_PERCENT`` (:mod:`.room`); 0: none.
    ``reserve_ram_gb``: RAM that another step of the same job is about to take."""
    from dataclasses import replace  # noqa: PLC0415

    from aitu_backend.pdf_piece import room  # noqa: PLC0415

    now = room.use()
    now = replace(now, ram_gb=now.ram_gb + reserve_ram_gb)
    return room.readers(
        now, on_gpu=on == "cuda", gpu_base_gb=GPU_BASE_GB, gpu_reader_gb=GPU_WORKER_GB
    )
