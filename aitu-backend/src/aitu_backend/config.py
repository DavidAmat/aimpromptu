"""The backend's settings, read from the environment (implementation 08, plan section 9.1).

Every value has a default that is the behaviour the backend had before the variable existed, so a
plain ``make serve`` on a laptop needs nothing set. The container sets what differs
(``compose.yaml``), and ``.env.example`` at the repository root lists every name.

=====================  ==================================  =========================================
Variable               Default                             Meaning
=====================  ==================================  =========================================
``AITU_DATABASE_DIR``  ``<repository>/.database``           Every record and every file of the app
                                                           (implementation 02, plan section 8)
``AITU_MASTER_         ``master``                          The username of the master user, made on
USERNAME``                                                 the first start (plan section 9.1)
``AITU_MASTER_         empty                               Its password, set while it has none
PASSWORD``
``AITU_DEVICE``        ``cpu``                             ``cpu``, ``cuda`` or ``auto`` (``cuda``
                                                           when torch sees a GPU, else ``cpu``)
``AITU_HOST``          ``127.0.0.1``                       Where ``python -m aitu_backend.main``
``AITU_PORT``          ``8765``                            listens
``AITU_MUSCRIPTOR_     ``large``                           MuScriptor's size: ``small``, ``medium``
MODEL``                                                    or ``large`` (Phase 1: ``large``)
``AITU_MUSCRIPTOR_     ``float16``                         Its weight type: ``float32``, ``float16``
DTYPE``                                                    or ``bfloat16`` (Phase 1: ``float16``)
``AITU_PRELOAD_        empty (nothing is preloaded)        An engine to load when the server starts,
ENGINE``                                                   for example ``muscriptor-large``
``AITU_LLM_MODEL``     :data:`DEFAULT_LLM_MODEL`           The model of the LLM of every AI run when
                                                           the user chooses none (implementation
                                                           04-6; ``llm_models`` has the choices)
``AITU_OMR_MODELS``    empty (no PDF reader)               The folder of the PDF sheet reader's
                                                           weights: their ``ocr08`` subfolder
                                                           (implementation 08; ``/home/app/omr`` in
                                                           the container)
``AITU_OMR_CPU_        :data:`DEFAULT_OMR_CPU_THREADS`     The torch threads of a PDF reading on the
THREADS``                                                  CPU (implementation 07, decision 6)
``AITU_OMR_CPU_        :data:`DEFAULT_OMR_CPU_CORES`       The cores of a PDF reading on the CPU,
CORES``                                                    as ``16-31`` or ``0,2,4-7``
``AITU_OMR_GPU_        :data:`DEFAULT_OMR_GPU_WORKERS`     The most reader processes of a PDF reading
WORKERS``                                                  on the GPU (implementation 09, Phase 2): each
                                                           has one thread and about 2 GB of the card
``AITU_MACHINE_MAX_    ``80``                              The most of the whole machine (CPU, RAM, GPU
PERCENT``                                                  memory, everybody included) that may be in use
                                                           when a PDF is read (``pdf_piece.room``)
``AITU_OMR_CPU_        ``1``                               The reader processes of a PDF reading on the
WORKERS``                                                  CPU, each with ``AITU_OMR_CPU_THREADS`` threads
``AITU_NUMBA_CACHE_    ``numba-cache`` beside the OMR      Where the compiled decoders of the PDF reader
DIR``                  models folder                       keep their cache (a writable, lasting folder)
=====================  ==================================  =========================================

Read on every call, not once at import: a test sets a variable with ``monkeypatch.setenv`` and the
next call sees it, and nothing here imports torch unless ``auto`` has to be answered.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

DEVICES = ("cpu", "cuda", "auto")

MUSCRIPTOR_SIZES = ("small", "medium", "large")
MUSCRIPTOR_DTYPES = ("float32", "float16", "bfloat16")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def database_dir_override() -> Path | None:
    """``AITU_DATABASE_DIR`` as a path, or ``None`` when it is unset or empty."""
    value = os.environ.get("AITU_DATABASE_DIR", "").strip()
    return Path(value).expanduser().resolve() if value else None


DEFAULT_MASTER_USERNAME = "master"


def master_username() -> str:
    """The username the master user is created with when the database has none."""
    return os.environ.get("AITU_MASTER_USERNAME", "").strip() or DEFAULT_MASTER_USERNAME


def master_password() -> str | None:
    """The master user's first password, or ``None``. Read only while the user has no password."""
    value = os.environ.get("AITU_MASTER_PASSWORD", "")
    return value or None


def device() -> str:
    """The torch device the transcription engines run on: ``cpu`` or ``cuda``.

    ``cuda`` is returned as asked, even when no GPU is visible: a job that was told to use the GPU
    must fail loudly rather than run ten times slower on the CPU without saying so
    (``context/02b-local-setup.md``: "Do not silently fall back to CPU for GPU jobs").
    """
    value = os.environ.get("AITU_DEVICE", "cpu").strip().lower() or "cpu"
    if value not in DEVICES:
        raise ValueError(f"AITU_DEVICE must be one of {', '.join(DEVICES)}; got {value!r}")
    if value == "auto":
        return "cuda" if _cuda_available() else "cpu"
    return value


@cache
def _cuda_available() -> bool:
    try:
        import torch  # noqa: PLC0415
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def host() -> str:
    return os.environ.get("AITU_HOST", "").strip() or DEFAULT_HOST


def port() -> int:
    value = os.environ.get("AITU_PORT", "").strip()
    return int(value) if value else DEFAULT_PORT


def muscriptor_model() -> str:
    """The MuScriptor size. Phase 1 chose ``large``: the smaller ones give a different transcription."""
    value = os.environ.get("AITU_MUSCRIPTOR_MODEL", "").strip().lower() or "large"
    if value not in MUSCRIPTOR_SIZES:
        raise ValueError(
            f"AITU_MUSCRIPTOR_MODEL must be one of {', '.join(MUSCRIPTOR_SIZES)}; got {value!r}"
        )
    return value


def muscriptor_dtype() -> str:
    """The MuScriptor weight type. Phase 1: ``float16`` gives the same notes, 2.2 times faster."""
    value = os.environ.get("AITU_MUSCRIPTOR_DTYPE", "").strip().lower() or "float16"
    if value not in MUSCRIPTOR_DTYPES:
        raise ValueError(
            f"AITU_MUSCRIPTOR_DTYPE must be one of {', '.join(MUSCRIPTOR_DTYPES)}; got {value!r}"
        )
    return value


#: The model of the LLM when ``AITU_LLM_MODEL`` is unset: the one place of the code that names it (implementation
#: 04-6). Every other place asks :func:`llm_model`.
DEFAULT_LLM_MODEL = "gpt-6.1-terra"


def llm_model() -> str:
    """The model of the LLM of every AI run the user starts without choosing one (``AITU_LLM_MODEL``)."""
    return os.environ.get("AITU_LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL


def omr_models_dir() -> Path | None:
    """``AITU_OMR_MODELS`` as a path: the folder of the PDF sheet reader's networks, or ``None``.

    The files are outside git (implementation 07, Phase 3); :mod:`aitu_backend.pdf_piece.networks`
    checks their fingerprints before it loads them.
    """
    value = os.environ.get("AITU_OMR_MODELS", "").strip()
    return Path(value).expanduser() if value else None


#: The torch threads and the cores of a PDF reading on the CPU when ``AITU_OMR_CPU_THREADS`` and
#: ``AITU_OMR_CPU_CORES`` are unset. The user's choice (implementation 07, decision 6, 2026-11-18): 4 threads
#: on the efficiency cores 16-31 of this machine's i9-14900KF. Torch's own choice (24 threads on every core),
#: and even 4 threads on the fast cores, reach 100 °C in seconds (Phase 6 report, section 5.3). On a machine
#: without these cores the reading uses the cores it has.
DEFAULT_OMR_CPU_THREADS = 4
DEFAULT_OMR_CPU_CORES = "16-31"


def omr_cpu_threads() -> int:
    """How many torch threads a PDF reading on the CPU uses (1 to 64)."""
    value = os.environ.get("AITU_OMR_CPU_THREADS", "").strip()
    if not value:
        return DEFAULT_OMR_CPU_THREADS
    try:
        threads = int(value)
    except ValueError:
        threads = 0
    if not 1 <= threads <= 64:
        raise ValueError(f"AITU_OMR_CPU_THREADS must be a whole number from 1 to 64; got {value!r}")
    return threads


def omr_cpu_cores() -> set[int]:
    """The cores of a PDF reading on the CPU: ``AITU_OMR_CPU_CORES`` (``16-31``, ``0,2,4-7``)."""
    value = os.environ.get("AITU_OMR_CPU_CORES", "").strip() or DEFAULT_OMR_CPU_CORES
    cores: set[int] = set()
    try:
        for part in value.split(","):
            first, _, last = part.strip().partition("-")
            low, high = int(first), int(last or first)
            if not 0 <= low <= high:
                raise ValueError
            cores.update(range(low, high + 1))
    except ValueError:
        raise ValueError(
            f"AITU_OMR_CPU_CORES must be cores and ranges such as 16-31 or 0,2,4-7; got {value!r}"
        ) from None
    return cores


#: The reader processes of a PDF reading on the GPU (the most; ``networks.gpu_workers`` lowers it to what the free memory
#: of the card and the cores allow). Each one has one torch thread. Speed bench, one reader per core of the efficiency cores 16-31
#: spread over their clusters, started 2 s apart, on a quiet machine (implementation 09, Phase 5): 4 readers 3.56 s a page, 8: 2.28 (3 of 3 runs
#: ended, 89-91 C at most), 10: 2.23 (2 of 3 runs passed 95 C). More than 8 gives nothing. ``pdf_piece.room`` lowers it to what the machine has free.
DEFAULT_OMR_GPU_WORKERS = 8
DEFAULT_OMR_CPU_WORKERS = 1


def _workers(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        workers = int(value)
    except ValueError:
        workers = 0
    if not 1 <= workers <= 64:
        raise ValueError(f"{name} must be a whole number from 1 to 64; got {value!r}")
    return workers


#: The user's rule (2026-12-16): 20 % of the machine is always free for the user.
DEFAULT_MACHINE_MAX_PERCENT = 80


def machine_max_percent() -> int:
    """The most of the whole machine that may be in use when a PDF is read (``AITU_MACHINE_MAX_PERCENT``, 10 to 100)."""
    value = os.environ.get("AITU_MACHINE_MAX_PERCENT", "").strip()
    if not value:
        return DEFAULT_MACHINE_MAX_PERCENT
    try:
        percent = int(value)
    except ValueError:
        percent = 0
    if not 10 <= percent <= 100:
        raise ValueError(
            f"AITU_MACHINE_MAX_PERCENT must be a whole number from 10 to 100; got {value!r}"
        )
    return percent


def omr_gpu_workers() -> int:
    """The most reader processes of a PDF reading on the GPU (``AITU_OMR_GPU_WORKERS``, 1 to 64)."""
    return _workers("AITU_OMR_GPU_WORKERS", DEFAULT_OMR_GPU_WORKERS)


#: How the reader processes of a GPU reading start and take their cores (implementation 09, Phase 5 load test; the p5/load runs of the
#: speed bench): the efficiency cores come in clusters of 4 that share one cache, and 8 readers on 16-23 (two full clusters) reached
#: 94-100 °C where the same 8 spread over the four clusters did 92-95; with the readers started 2 s apart (not all at once: 10 loading
#: together stop at 98 °C in the first seconds) and one more línea handed over every 0.5 s at the start, 10 and 12 readers ran at 2.04 and
#: 1.92 s a page (8: 2.15-2.24) with a mean of 73-76 °C.
DEFAULT_OMR_CORE_CLUSTER = 4
DEFAULT_OMR_STAGGER_S = 2.0
DEFAULT_OMR_RAMP_S = 0.5


def _seconds(name: str, default: float) -> float:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        seconds = float(value)
    except ValueError:
        seconds = -1.0
    if not 0.0 <= seconds <= 60.0:
        raise ValueError(f"{name} must be a number of seconds from 0 to 60; got {value!r}")
    return seconds


def omr_core_cluster() -> int:
    """The cores that share a cache (``AITU_OMR_CORE_CLUSTER``, 4 on the efficiency cores): the readers take the cores one cluster after the other
    instead of the next core; 0 or 1 turns it off."""
    return int(_seconds("AITU_OMR_CORE_CLUSTER", DEFAULT_OMR_CORE_CLUSTER))


def omr_stagger_s() -> float:
    """Seconds between the starts of two reader processes (``AITU_OMR_STAGGER_S``); 0 starts them all at once."""
    return _seconds("AITU_OMR_STAGGER_S", DEFAULT_OMR_STAGGER_S)


def omr_ramp_s() -> float:
    """Seconds between one more línea in flight at the start of a reading (``AITU_OMR_RAMP_S``); 0 hands them all over at once."""
    return _seconds("AITU_OMR_RAMP_S", DEFAULT_OMR_RAMP_S)


def omr_cpu_workers() -> int:
    """The reader processes of a PDF reading on the CPU (``AITU_OMR_CPU_WORKERS``, 1 to 64): 1 is one process of
    :func:`omr_cpu_threads` threads, as before implementation 09."""
    return _workers("AITU_OMR_CPU_WORKERS", DEFAULT_OMR_CPU_WORKERS)


def numba_cache_dir() -> Path | None:
    """The folder where the compiled decoders of the PDF reader keep their cache, or ``None`` for numba's own.

    Numba writes it beside the source file by default, keyed on the file's path and time: in a container the source
    folder may be read-only and a new image changes the time, so every start would compile again (about 8 s a worker).
    ``AITU_NUMBA_CACHE_DIR`` names a folder; unset, it is ``numba-cache`` beside the OMR models folder
    (``/home/app/numba-cache`` in the container: the data volume, outside the image). ``None`` when neither is set, or
    when the folder cannot be made or written (the reading then compiles in numba's own place, as it always did).
    """
    value = os.environ.get("AITU_NUMBA_CACHE_DIR", "").strip()
    where = Path(value).expanduser() if value else None
    if where is None:
        models = omr_models_dir()
        if models is None:
            return None
        where = models.expanduser().resolve().parent / "numba-cache"
    try:
        where.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return where if os.access(where, os.W_OK | os.X_OK) else None


def preload_engine() -> str | None:
    """The engine to load at startup (``muscriptor-large``), or ``None`` to load on first use.

    ``none`` (or ``off``) is ``None`` too, so the container's default can be turned off in ``.env``.
    """
    value = os.environ.get("AITU_PRELOAD_ENGINE", "").strip().lower()
    return None if value in ("", "none", "off") else value
