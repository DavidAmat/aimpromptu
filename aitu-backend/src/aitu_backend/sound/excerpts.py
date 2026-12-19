"""The excerpts of the Settings page: what the user listens to with a setting that is not saved yet (implementation 10, Phase 2).

Two lists:

* **Reference pairs** (``reference-passages/`` of the sound folder, ten of them): a real fragment of a MAESTRO recording
  (``real``), and the same fragment as the sampled piano plays the pianist's own MIDI (``ours``): his notes, key-ups and
  pedal, with the level, the equalizer and the room of the setting. The pedal and velocity controls of the setting do not
  apply, the pianist's are used. Both come out at -18 LUFS, so they play at the same loudness.
* **Chopin excerpts** (``excerpts.json``): the first 25 s or so of seven works of the master user's classical library, played
  as the Sheet tab plays a work (the pedal rule and the velocities of the setting apply). A work that is not in the library is
  left out of the list.

The audio is made when it is asked for, in the folder ``tmp/<user>/sound-preview/`` of the user, named by what makes it, so the
same setting finds the same file; the newest :data:`KEEP_FILES` stay.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass
from math import gcd
from pathlib import Path
from typing import Any

import mido
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from sqlalchemy import func, select

from aitu_backend.db import users
from aitu_backend.db.database import session
from aitu_backend.db.models import ClassicalWork, Part, Project
from aitu_backend.sound import assets, effects, engine, render, setting
from aitu_backend.storage import paths

__all__ = [
    "KEEP_FILES",
    "ChopinExcerpt",
    "Missing",
    "Reference",
    "chopin",
    "find_chopin",
    "find_reference",
    "ours_file",
    "real_file",
    "references",
]

log = logging.getLogger(__name__)

#: The file with the list of Chopin works.
EXCERPTS = Path(__file__).with_name("excerpts.json")
#: Part of every file name: raise it when the way an excerpt is cut or finished changes.
EXCERPTS_VERSION = "e1"
#: The reference pairs (real and ours) come out at this loudness; the Chopin excerpts take the fixed gain of the pieces (chain-3).
TARGET_LUFS = -18.0
#: How many preview files a user's folder keeps (the newest).
KEEP_FILES = 60
#: The fades of a reference fragment, and of the end of a Chopin excerpt, in seconds; the tail after its last bar line.
REFERENCE_FADE_S = 0.030
CHOPIN_FADE_S = 0.5
CHOPIN_TAIL_S = 2.0


class Missing(LookupError):
    """There is no such excerpt, or its files or notes are not there."""


@dataclass(frozen=True)
class Reference:
    """One real fragment and the MIDI of the pianist who played it."""

    id: str
    work: str
    year: int
    seconds: float
    texture: str
    #: The seconds of the render that come before the real fragment starts.
    warmup_s: float


@dataclass(frozen=True)
class ChopinExcerpt:
    """The start of a work of the master user's library."""

    id: str
    title: str
    genre: str
    #: The length of the audio, in seconds.
    seconds: float
    project_id: str
    part_id: str
    #: The excerpt plays the notes and bar lines before this time, in ms.
    end_ms: float


# ------------------------------------------------------------------------------------------------ the lists


def references() -> list[Reference]:
    """The reference pairs the sound folder holds, in the order of its ``index.json`` (none when there is none)."""
    index = assets.reference_dir() / "index.json"
    try:
        items = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found: list[Reference] = []
    for item in items if isinstance(items, list) else []:
        try:
            slug = str(item["slug"])
            if not (index.parent / f"{slug}-real.flac").is_file():
                continue
            found.append(
                Reference(
                    id=slug,
                    work=str(item["work"]),
                    year=int(item["maestro_year"]),
                    seconds=float(item["fragment_s"]),
                    texture=str(item.get("texture", "")),
                    warmup_s=float(item.get("warmup_s", 0.0)),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return found


def find_reference(excerpt_id: str) -> Reference | None:
    return next((item for item in references() if item.id == excerpt_id), None)


def _plain(text: str | None) -> str:
    """A genre, opus or number as it compares: lower case, no ``Op.``, ``No.`` or spaces."""
    low = (text or "").lower()
    for word in ("op.", "no.", " "):
        low = low.replace(word, "")
    return low.strip()


def _wanted() -> tuple[str, list[dict[str, Any]]]:
    data = json.loads(EXCERPTS.read_text(encoding="utf-8"))
    return str(data["composer"]), list(data["chopin"])


def chopin() -> list[ChopinExcerpt]:
    """The Chopin excerpts whose work is in the master user's classical library and has notes, in the order of the file."""
    composer, wanted = _wanted()
    master = users.master_user_id()
    with session() as db:
        found = list(
            db.execute(
                select(
                    ClassicalWork.project_id,
                    ClassicalWork.genre,
                    ClassicalWork.opus,
                    ClassicalWork.number,
                    Project.title,
                )
                .join(Project, Project.id == ClassicalWork.project_id)
                .where(ClassicalWork.owner_id == master)
                .where(func.lower(ClassicalWork.composer) == composer.lower())
                .order_by(ClassicalWork.id)
            )
        )
        first_part: dict[str, str] = {}
        for project_id, part_id in db.execute(
            select(Part.project_id, Part.id)
            .where(Part.project_id.in_([row[0] for row in found]))
            .order_by(Part.position)
        ):
            first_part.setdefault(project_id, part_id)
    out: list[ChopinExcerpt] = []
    for item in wanted:
        genre, opus, number = (
            _plain(item["genre"]),
            _plain(item["opus"]),
            _plain(item.get("number")),
        )
        for project_id, w_genre, w_opus, w_number, title in found:
            found_part = first_part.get(project_id)
            if found_part is None or (_plain(w_genre), _plain(w_opus), _plain(w_number)) != (
                genre,
                opus,
                number,
            ):
                continue
            if not _has_notes(found_part):
                continue
            end_ms = float(item["end_ms"])
            out.append(
                ChopinExcerpt(
                    id=str(item["id"]),
                    title=title,
                    genre=str(item["genre"]),
                    seconds=round(end_ms / 1000.0 + CHOPIN_TAIL_S, 3),
                    project_id=project_id,
                    part_id=found_part,
                    end_ms=end_ms,
                )
            )
            break
    return out


def _has_notes(part_id: str) -> bool:
    from aitu_backend.transcription import pipeline  # noqa: PLC0415

    try:
        return pipeline.events_path(part_id).is_file()
    except KeyError:
        return False


def find_chopin(excerpt_id: str) -> ChopinExcerpt | None:
    return next((item for item in chopin() if item.id == excerpt_id), None)


# ------------------------------------------------------------------------------------------------ the files


_make_lock = threading.Lock()


def _folder() -> Path:
    return paths.tmp_dir() / str(users.current_user_id()) / "sound-preview"


def _prune(folder: Path, keep: Path) -> None:
    files = [p for p in folder.glob("*.wav") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for old in files[KEEP_FILES:]:
        if old != keep:
            old.unlink(missing_ok=True)


def _made(path: Path, job: Any) -> Path:
    """The file ``path``, made by ``job() -> (audio, rate)`` when it is not there. One file is made at a time (the machine is
    shared), and a file asked for again is kept as new."""
    if path.is_file():
        path.touch()
        return path
    with _make_lock:
        if path.is_file():
            return path
        audio, rate = job()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        try:
            render.write_audio(tmp, audio, rate)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        _prune(path.parent, path)
    return path


def _faded(audio: np.ndarray, rate: int, *, start_s: float = 0.0, end_s: float = 0.0) -> np.ndarray:
    """The audio with a raised-cosine fade in and fade out of the given lengths."""
    out = audio.astype(np.float32, copy=True)
    for seconds, at_end in ((start_s, False), (end_s, True)):
        count = min(int(round(seconds * rate)), len(out))
        if count <= 0:
            continue
        ramp = (0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, count))).astype(np.float32)
        if at_end:
            out[len(out) - count :] *= ramp[::-1, None]
        else:
            out[:count] *= ramp[:, None]
    return out


def _slice(audio: np.ndarray, start: int, count: int) -> np.ndarray:
    """``count`` samples from ``start``, silence where the audio is shorter."""
    part = audio[start : start + count]
    if len(part) < count:
        part = np.pad(part, ((0, count - len(part)), (0, 0)))
    return part


# ------------------------------------------------------------------------------------------ reference: real


def _real_audio(ref: Reference) -> tuple[np.ndarray, int]:
    """The real fragment: stereo, 44.1 kHz, -18 LUFS."""
    flac = assets.reference_dir() / f"{ref.id}-real.flac"
    audio, rate = sf.read(str(flac), dtype="float32", always_2d=True)
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    audio = np.ascontiguousarray(audio[:, :2])
    if rate != engine.SAMPLE_RATE:
        divisor = gcd(int(rate), engine.SAMPLE_RATE)
        audio = np.ascontiguousarray(
            resample_poly(
                audio, engine.SAMPLE_RATE // divisor, int(rate) // divisor, axis=0
            ).astype(np.float32)
        )
    return effects.normalize(audio, engine.SAMPLE_RATE, TARGET_LUFS), engine.SAMPLE_RATE


def real_file(excerpt_id: str) -> Path:
    """The real fragment of a reference pair as a WAV (made once). Raises :class:`Missing`."""
    ref = find_reference(excerpt_id)
    if ref is None:
        raise Missing(f"There is no reference excerpt {excerpt_id!r}")
    flac = assets.reference_dir() / f"{ref.id}-real.flac"
    stamp = hashlib.sha256(f"{flac.stat().st_size}-{flac.stat().st_mtime_ns}".encode()).hexdigest()[
        :8
    ]
    path = _folder() / f"{ref.id}-real-{stamp}-{EXCERPTS_VERSION}{render.FORMAT_SUFFIX}"
    return _made(path, lambda: _real_audio(ref))


# ------------------------------------------------------------------------------------------ reference: ours


def read_performance(
    path: Path,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[tuple[float, int]]]:
    """The notes of a MIDI performance as the arrays ``engine.render_wav`` takes: ``(on_ms, len_ms, keys, velocities,
    pedal_events)``, a note ending at its key-up and the pedal being its CC64 values."""
    on: dict[tuple[int, int], list[tuple[float, int]]] = {}
    notes: list[tuple[float, float, int, int]] = []
    pedal: list[tuple[float, int]] = []
    now = 0.0
    for message in mido.MidiFile(str(path)):
        now += message.time
        if message.type == "note_on" and message.velocity > 0:
            on.setdefault((message.channel, message.note), []).append((now, message.velocity))
        elif message.type in ("note_off", "note_on"):
            waiting = on.get((message.channel, message.note))
            if waiting:
                start, velocity = waiting.pop(0)
                notes.append((start * 1000.0, (now - start) * 1000.0, message.note, velocity))
        elif message.type == "control_change" and message.control == 64:
            pedal.append((now * 1000.0, int(message.value)))
    for (_channel, key), waiting in on.items():  # a key still down at the end ends with the file
        for start, velocity in waiting:
            notes.append((start * 1000.0, max(20.0, (now - start) * 1000.0), key, velocity))
    notes.sort()
    on_ms = np.array([n[0] for n in notes], dtype=np.float64)
    len_ms = np.array([n[1] for n in notes], dtype=np.float64)
    keys = np.array([n[2] for n in notes], dtype=np.int64)
    levels = np.array([n[3] for n in notes], dtype=np.int64)
    return on_ms, len_ms, keys, levels, pedal


def _ours_audio(ref: Reference, sound: setting.SoundSetting) -> tuple[np.ndarray, int]:
    on_ms, len_ms, keys, velocity, pedal = read_performance(
        assets.reference_dir() / f"{ref.id}-performance.mid"
    )
    if on_ms.size == 0:
        raise Missing(f"The MIDI of {ref.id} has no notes")
    audio, rate = engine.render_wav(on_ms, len_ms, keys, velocity, pedal)
    audio = effects.equalize(effects.gain(audio, sound.level_db), rate, sound.eq_db)
    ir = render._room_ir(sound.room, rate)
    if ir is not None:
        audio = effects.add_room(audio, ir, sound.room.wet_db)
    audio = _slice(audio, int(round(ref.warmup_s * rate)), int(round(ref.seconds * rate)))
    audio = effects.normalize(audio, rate, TARGET_LUFS)
    return _faded(audio, rate, start_s=REFERENCE_FADE_S, end_s=REFERENCE_FADE_S), rate


def _tone_only(sound: setting.SoundSetting) -> setting.SoundSetting:
    """The setting with what a reference pair ignores (the label, the pedal, the velocities) at its default, so that a change
    of those finds the same file."""
    data = sound.model_dump(mode="json")
    data.update(preset="reference", pedal={}, velocity={})
    return setting.SoundSetting.model_validate(data)


# ------------------------------------------------------------------------------------------ Chopin


def _chopin_inputs(item: ChopinExcerpt) -> tuple[Any, list[float]]:
    """The notes before ``end_ms`` of the work, and its bar lines before ``end_ms``."""
    from aitu_backend.pdf_piece import sound as piece_sound  # noqa: PLC0415
    from aitu_backend.pmn import events_file  # noqa: PLC0415
    from aitu_backend.transcription import pipeline  # noqa: PLC0415

    stored = pipeline.load_note_events(item.part_id)
    if stored is None:
        raise Missing(f"The work {item.title!r} has no notes")
    notes = events_file.notes_from_events(stored.events)
    notes = notes.take(notes.on_ms < item.end_ms)
    bar_ms = [time for time in piece_sound._bar_times(item.part_id) if time < item.end_ms]
    return notes, bar_ms


def _chopin_audio(
    item: ChopinExcerpt, notes: Any, bar_ms: list[float], sound: setting.SoundSetting
) -> tuple[np.ndarray, int]:
    audio, rate = render.render(notes, bar_ms, sound)
    count = int(round((item.end_ms / 1000.0 + CHOPIN_TAIL_S) * rate))
    return _faded(_slice(audio, 0, count), rate, end_s=CHOPIN_FADE_S), rate


# ------------------------------------------------------------------------------------------ the entry


def ours_file(excerpt_id: str, sound: setting.SoundSetting) -> Path:
    """The audio of an excerpt played with ``sound`` as a WAV, made when it is not in the cache. Raises :class:`Missing`
    (no such excerpt, no notes) or the errors of the renderer (:class:`engine.EngineError`,
    :class:`assets.SoundAssetsError`)."""
    ref = find_reference(excerpt_id)
    if ref is not None:
        tone = _tone_only(sound)
        key = f"{render.setting_version(tone)}-{EXCERPTS_VERSION}"
        path = _folder() / f"{ref.id}-ours-{key}{render.FORMAT_SUFFIX}"
        return _made(path, lambda: _ours_audio(ref, tone))
    item = find_chopin(excerpt_id)
    if item is None:
        raise Missing(f"There is no excerpt {excerpt_id!r}")
    notes, bar_ms = _chopin_inputs(item)
    key = f"{render.cache_key(notes, bar_ms, sound)}-{EXCERPTS_VERSION}"
    path = _folder() / f"{item.id}-{key}{render.FORMAT_SUFFIX}"
    return _made(path, lambda: _chopin_audio(item, notes, bar_ms, sound))
