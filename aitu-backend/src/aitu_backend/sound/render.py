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
from aitu_backend.sound import assets, chunks, effects, engine, midi, pedal, setting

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
#: A piece with no notes has this much silence.
SILENCE_S = 0.5

READY = "ready"
PREPARING = "preparing"
FAILED = "failed"


# ------------------------------------------------------------------------------------------ the chain


_rooms: dict[tuple, np.ndarray] = {}
_rooms_lock = threading.Lock()


def _room_ir(room: setting.RoomSetting, sr: int) -> np.ndarray | None:
    """The impulse response of the room of the setting (kept in memory), ``None`` for no room."""
    if room.kind == "none":
        return None
    if room.kind == "maestro":
        key: tuple = ("maestro", room.year, sr)
    else:
        key = ("synthetic", room.rt60_s, room.predelay_ms, room.brightness, sr)
    with _rooms_lock:
        found = _rooms.get(key)
    if found is not None:
        return found
    if room.kind == "maestro":
        assets.check()
        ir = effects.maestro_room_ir(assets.room_path(room.year), sr)
    else:
        ir = effects.synthetic_room_ir(sr, room.rt60_s, room.predelay_ms, room.brightness)
    with _rooms_lock:
        _rooms[key] = ir
    return ir


def _dry_audio(
    on_ms: np.ndarray,
    len_ms: np.ndarray,
    keys: np.ndarray,
    levels: np.ndarray,
    events: list[tuple[float, int]],
    bar_ms: list[float],
    end_ms: float,
) -> tuple[np.ndarray, int]:
    """The piano's audio of the performance, before any effect.

    A performance of more than a minute with bar lines is cut at bar lines into up to four pieces
    (:mod:`.chunks`) that are played by that many renderer processes together and added at their
    offsets; any other performance is played whole by one process.
    """
    count = chunks.count_for(end_ms)
    pieces = chunks.split(on_ms, len_ms, keys, levels, events, bar_ms, count) if count > 1 else []
    if len(pieces) < 2:
        return engine.render_wav(on_ms, len_ms, keys, levels, events)

    def play(piece: chunks.Chunk) -> tuple[np.ndarray, int]:
        return engine.render_wav(
            piece.on_ms, piece.len_ms, piece.keys, piece.velocities, piece.pedal
        )

    with ThreadPoolExecutor(max_workers=len(pieces), thread_name_prefix="piano-chunk") as pool:
        played = list(pool.map(play, pieces))
    rate = played[0][1]
    return chunks.mix([(p.offset(rate), audio) for p, (audio, _) in zip(pieces, played)]), rate


def render(
    notes: Notes, bar_ms: list[float], sound: setting.SoundSetting
) -> tuple[np.ndarray, int]:
    """The audio of the live notes with the bar lines at ``bar_ms``: ``(float32 (n, 2), sample rate)``.

    A piece with no notes is half a second of silence. Raises :class:`engine.EngineError` or
    :class:`assets.SoundAssetsError` when the piano cannot play.
    """
    on_ms, len_ms, keys, hands, velocity = midi.notes_from(notes)
    if on_ms.size == 0:
        return (
            np.zeros((int(SILENCE_S * engine.SAMPLE_RATE), 2), dtype=np.float32),
            engine.SAMPLE_RATE,
        )
    levels = pedal.velocities(on_ms, keys, hands, velocity, bar_ms, sound.velocity)
    end_ms = float(np.max(on_ms + len_ms))
    events = pedal.pedal_events(on_ms, keys, bar_ms, end_ms, sound.pedal)
    audio, sr = _dry_audio(on_ms, len_ms, keys, levels, events, bar_ms, end_ms)
    out = effects.chain(
        audio,
        sr,
        level_db=sound.level_db,
        eq_db=sound.eq_db,
        ir=_room_ir(sound.room, sr),
        wet_db=sound.room.wet_db,
    )
    return out, sr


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
