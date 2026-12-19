"""From the notes of a piece to its piano audio, and the files and background renders around it.

:func:`render` is the whole chain: the notes and the bar times become a MIDI performance (the
velocities and the pedal of :mod:`.pedal`), the sampled piano plays it (:mod:`.engine`), and the
effects of the setting finish it (:mod:`.effects`). :func:`cache_key` names the audio that the same
inputs make, so a file of that name is never made twice.

A render of a long piece takes seconds, so the audio is made by one background worker for the whole
process (:func:`ensure`), and the caller learns whether the file is ``ready``, ``preparing`` or
``failed``. :func:`make_now` is the blocking form for jobs and tests.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

from aitu_backend.pmn.notes import Notes
from aitu_backend.sound import engine, midi, segments, setting

__all__ = [
    "FAILED",
    "FORMAT_SUFFIX",
    "KEEP_FILES",
    "MEDIA_TYPE",
    "PIECE_MEDIA_TYPE",
    "PIECE_SUFFIX",
    "PREPARING",
    "READY",
    "cache_key",
    "ensure",
    "failure",
    "make_now",
    "render",
    "setting_version",
    "stream_key",
    "wait_idle",
    "write_audio",
]

log = logging.getLogger(__name__)

#: The short files (the opening of the Classical page, the previews of Settings): WAV.
FORMAT_SUFFIX = ".wav"
MEDIA_TYPE = "audio/wav"
#: The sound file of a PDF piece (long: 49 MB against 127 MB for 12 minutes, and as exact a seek as WAV
#: in Chromium): FLAC. The name suffix of a file says its format (see :func:`write_audio`).
PIECE_SUFFIX = ".flac"
PIECE_MEDIA_TYPE = "audio/flac"
#: The soundfile format and subtype of each file suffix.
_FORMATS = {FORMAT_SUFFIX: ("WAV", "PCM_16"), PIECE_SUFFIX: ("FLAC", "PCM_16")}
#: How many ``sound-*`` files a folder keeps (the newest ones).
KEEP_FILES = 4

READY = "ready"
PREPARING = "preparing"
FAILED = "failed"


# ------------------------------------------------------------------------------------------ the chain

#: The room of a setting (kept in memory), for the callers that finish audio themselves (the Settings excerpts).
_room_ir = segments.room_ir


def render(
    notes: Notes, bar_ms: list[float], sound: setting.SoundSetting, tempo: float = 1.0
) -> tuple[np.ndarray, int]:
    """The audio of the live notes with the bar lines at ``bar_ms``, at ``tempo``: ``(float32 (n, 2), sample rate)``.

    The whole performance is played a piece at a time and finished as the streamed segments are
    (:mod:`.segments`): level, equalizer, room, the fixed gain of a piece and the soft limiter. A piece with no notes
    is half a second of silence. Raises :class:`engine.EngineError` or :class:`assets.SoundAssetsError` when the
    piano cannot play.
    """
    return segments.render_all(notes, bar_ms, sound, tempo)


def cache_key(notes: Notes, bar_ms: list[float], sound: setting.SoundSetting) -> str:
    """16 hex characters that name the audio of these inputs.

    They come from the live notes (onset, length, key, velocity, hand), the bar times, the hash of
    the setting and :data:`engine.ENGINE_VERSION`: any change of one makes another name.
    """
    on_ms, len_ms, keys, hands, velocity = midi.notes_from(notes)
    digest = hashlib.sha256()
    for column, kind in (
        (on_ms, np.float64),
        (len_ms, np.float64),
        (keys, np.int64),
        (velocity, np.uint8),
        (hands, np.int8),
        (np.asarray(bar_ms), np.float64),
    ):
        digest.update(np.ascontiguousarray(column, dtype=kind).tobytes())
        digest.update(b"|")  # a column that is empty and one that is not do not look alike
    digest.update(setting.setting_hash(sound).encode("ascii"))
    digest.update(engine.ENGINE_VERSION.encode("ascii"))
    return digest.hexdigest()[:16]


def stream_key(key: str, tempo: float) -> str:
    """16 hex characters that name the segments of the audio ``key`` at ``tempo`` (see :func:`cache_key`): they are the
    name of the folder that holds them."""
    text = f"{key}|tempo={segments.clean_tempo(tempo):.3f}|segments={segments.SEGMENT_S}"
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:16]


def setting_version(sound: setting.SoundSetting) -> str:
    """8 hex characters that change with the setting and the engine version: the part of a file name or of a
    URL version that makes the sound of a piece new when the user changes the setting."""
    text = setting.setting_hash(sound) + engine.ENGINE_VERSION
    return hashlib.sha256(text.encode("ascii")).hexdigest()[:8]


def write_audio(path: Path, audio: np.ndarray, sr: int, *, suffix: str = FORMAT_SUFFIX) -> None:
    """Write the audio as a stereo 16-bit file of the format of ``suffix`` (:data:`FORMAT_SUFFIX`, WAV, or
    :data:`PIECE_SUFFIX`, FLAC). The name of ``path`` may end in anything (a ``.tmp``): the format is named
    by ``suffix``, not by the name."""
    kind, subtype = _FORMATS[suffix]
    sf.write(str(path), audio, sr, format=kind, subtype=subtype)


# ------------------------------------------------------------------------------- background renders


_lock = threading.Lock()
#: One worker for the process: renders wait in line and never run together.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="piano-sound")
#: The renders that are queued or running, by file; and the message of the last failure of a file.
_futures: dict[str, Future] = {}
_failed: dict[str, str] = {}


def _prune(path: Path) -> None:
    """Keep the newest :data:`KEEP_FILES` sound files of the folder, and always ``path``."""
    files = [
        p
        for p in path.parent.glob("sound-*")
        if p.suffix in _FORMATS and p.is_file()  # a ``.tmp`` of a render under way is not one
    ]
    files.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    keep = {path, *files[:KEEP_FILES]}
    for old in files:
        if old not in keep:
            old.unlink(missing_ok=True)


def _run(path: Path, job: Callable[[], tuple[np.ndarray, int]]) -> None:
    """Make the file: the audio goes to ``<file>.tmp`` and then takes its name (never half a file)."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        audio, sr = job()
        path.parent.mkdir(parents=True, exist_ok=True)
        write_audio(tmp, audio, sr, suffix=path.suffix if path.suffix in _FORMATS else FORMAT_SUFFIX)
        tmp.replace(path)
        _prune(path)
    except BaseException as exc:
        tmp.unlink(missing_ok=True)
        with _lock:
            _failed[str(path)] = str(exc) or type(exc).__name__
            _futures.pop(str(path), None)
        log.warning("sound %s: render failed: %s", path.name, exc)
        raise
    with _lock:
        _failed.pop(str(path), None)
        _futures.pop(str(path), None)


def _start(
    path: Path, job: Callable[[], tuple[np.ndarray, int]], retry: bool
) -> tuple[str, Future | None]:
    """The state of the file, and its render when one is queued or running."""
    where = str(path)
    with _lock:
        if path.is_file():
            _failed.pop(where, None)
            return READY, None
        future = _futures.get(where)
        if future is not None:
            return PREPARING, future
        if where in _failed and not retry:
            return FAILED, None
        _failed.pop(where, None)
        future = _pool.submit(_run, path, job)
        _futures[where] = future
        return PREPARING, future


def ensure(path: Path, job: Callable[[], tuple[np.ndarray, int]], *, retry: bool = False) -> str:
    """The state of the sound file ``path``: ``"ready"`` (it exists), ``"preparing"`` (its render is
    queued or running; one is queued when there was none) or ``"failed"``.

    ``job`` returns the audio and its sample rate; it runs on the background worker, so it must
    not depend on the user of the request. After a failure the state stays ``"failed"`` (see
    :func:`failure` for the message) until a call with ``retry=True`` queues the render again.
    """
    return _start(path, job, retry)[0]


def wait_idle() -> None:
    """Return when every render queued so far has ended (the tests wait for the worker with it)."""
    _pool.submit(lambda: None).result()


def failure(path: Path) -> str | None:
    """The message of the last failed render of ``path``, ``None`` if it did not fail."""
    with _lock:
        return _failed.get(str(path))


def make_now(path: Path, job: Callable[[], tuple[np.ndarray, int]]) -> Path:
    """The sound file ``path``, made now (and waited for) when it is not there. Raises the error of
    the render when it fails."""
    state, future = _start(path, job, True)
    if state != READY and future is not None:
        future.result()
    return path
