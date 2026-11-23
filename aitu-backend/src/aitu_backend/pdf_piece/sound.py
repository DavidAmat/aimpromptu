"""The piano sound of a piece read from a PDF (implementation 07, Phase 7; the user's answer of 2026-11-18).

A PDF piece has no recording, and the Sheet tab plays the audio of a piece. So the backend makes a sound from the
notes of ``notes.pmn``: a simple synthesized piano (no sound font, no new library), the WAV that
``GET /audio/{uuid}/file`` serves for such a piece. It is a change of the project's rule "only recorded audio
plays", for PDF pieces only.

The tone of a key (:func:`tone`) is a sum of its harmonics, slightly stretched as a piano string's are, each
decaying faster than the one below it, with a fast and a slow part of the decay; a low key sounds longer than a
high one. A note plays the start of its key's tone for its length, then a damper fade (:data:`RELEASE_S`). The
WAV is mono, 22 050 Hz, 16 bits. It is made again when the notes change (:func:`wav_for`: the file's name holds a
hash of the notes).
"""

from __future__ import annotations

import hashlib
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.notes import Notes
from aitu_backend.storage import paths
from aitu_backend.transcription import pipeline

__all__ = ["RATE", "RELEASE_S", "key", "plays", "synthesize", "tone", "wav_for"]

RATE = 22_050
#: The longest tone kept per key: the slow decay has gone far below hearing after it.
TONE_S = 6.0
#: The damper: how long a note fades after its end.
RELEASE_S = 0.12
#: The quiet end after the last note.
TAIL_S = 0.6
ATTACK_S = 0.004
#: The level of one note at velocity 64 (the peak of the whole is kept under 0.9).
GAIN = 0.22


@lru_cache(maxsize=128)
def tone(midi: int) -> np.ndarray:
    """The tone of a key, :data:`TONE_S` long, its peak 1 (float32)."""
    f0 = 440.0 * 2.0 ** ((midi - 69) / 12.0)
    n = int(TONE_S * RATE)
    t = np.arange(n, dtype=np.float64) / RATE
    # A low string sounds about 8 s, a high one well under 1 s.
    tau = float(np.clip(5.0 * (261.6 / f0) ** 0.7, 0.35, 9.0))
    stretch = 0.0004 * (f0 / 261.6) ** 0.5  # the inharmonicity of a string
    out = np.zeros(n, dtype=np.float64)
    top = min(20, int(0.45 * RATE / f0))
    for k in range(1, max(top, 1) + 1):
        fk = k * f0 * np.sqrt(1.0 + stretch * k * k)
        if fk >= 0.45 * RATE:
            break
        amp = 1.0 / k**1.3 if f0 > 150 else 1.0 / k**0.9  # a bass tone is rich in harmonics
        decay = tau / (1.0 + 0.5 * (k - 1))
        envelope = 0.65 * np.exp(-t / decay) + 0.35 * np.exp(-t / (decay * 0.12))
        out += amp * envelope * np.sin(2.0 * np.pi * fk * t + 0.3 * k)
    attack = int(ATTACK_S * RATE)
    out[:attack] *= np.linspace(0.0, 1.0, attack, endpoint=False)
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak).astype(np.float32)


def synthesize(notes: Notes) -> np.ndarray:
    """The sound of the live notes (int16, :data:`RATE`)."""
    live = notes.live()
    if len(live) == 0:
        return np.zeros(int(TAIL_S * RATE), dtype=np.int16)
    end_s = float(np.max(live.on_ms + live.len_ms)) / 1000.0 + RELEASE_S + TAIL_S
    out = np.zeros(int(end_s * RATE) + 1, dtype=np.float32)
    release = int(RELEASE_S * RATE)
    fade = (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, release))).astype(np.float32)
    for on, length, key, velocity in zip(live.on_ms, live.len_ms, live.key, live.velocity):
        start = int(round(float(on) / 1000.0 * RATE))
        held = max(int(round(float(length) / 1000.0 * RATE)), int(0.03 * RATE))
        sound = tone(int(key) + LOWEST_MIDI)
        size = min(held + release, len(sound), len(out) - start)
        if size <= 0:
            continue
        piece = sound[:size].copy()
        if held < size:
            piece[held:] *= fade[: size - held]
        level = GAIN * (max(int(velocity), 1) / 64.0) ** 0.8
        out[start : start + size] += level * piece
    peak = float(np.max(np.abs(out)))
    if peak > 0.9:
        out *= 0.9 / peak
    return (out * 32767.0).astype(np.int16)


def _digest(notes: Notes) -> str:
    live = notes.live()
    h = hashlib.sha1()
    for column in (live.on_ms, live.len_ms, live.key, live.velocity):
        h.update(np.ascontiguousarray(column).tobytes())
    return h.hexdigest()[:16]


_lock = threading.Lock()


def plays(part_id: str) -> bool:
    """Whether the part plays this sound: a piece read from a PDF, with no recorded audio."""
    from aitu_backend.audio import store  # noqa: PLC0415
    from aitu_backend.schemas.metadata import AudioSource  # noqa: PLC0415
    from aitu_backend.storage import bundle  # noqa: PLC0415

    return (
        store.read_metadata(part_id).source == AudioSource.PDF
        and not bundle.read_timeline(part_id).audio
    )


def key(part_id: str) -> str | None:
    """The hash of the notes that names the sound now (Phase 8: the Sheet tab loads the sound again when it
    changes); ``None`` for a part that does not play this sound or has no notes."""
    if not plays(part_id):
        return None
    stored = pipeline.load_note_events(part_id)
    if stored is None:
        return None
    from aitu_backend.pmn import events_file  # noqa: PLC0415

    return _digest(events_file.notes_from_events(stored.events))


def wav_for(part_id: str) -> Path:
    """The WAV of a PDF piece's notes now, made when its notes changed since the last one (the older one is
    removed). Raises ``FileNotFoundError`` when the part has no notes."""
    stored = pipeline.load_note_events(part_id)
    if stored is None:
        raise FileNotFoundError("This piece has no notes yet: read the pages of its PDF first.")
    from aitu_backend.pmn import events_file  # noqa: PLC0415

    notes = events_file.notes_from_events(stored.events)
    folder = paths.pdf_dir(part_id)
    path = folder / f"sound-{_digest(notes)}.wav"
    with _lock:
        if path.is_file():
            return path
        folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("wb") as handle:
            wavfile.write(handle, RATE, synthesize(notes))
        tmp.replace(path)
        for old in folder.glob("sound-*.wav"):
            if old != path:
                old.unlink(missing_ok=True)
    return path
