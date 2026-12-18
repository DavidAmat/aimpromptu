"""The piano sound of a piece read from a PDF (implementation 07, Phase 7; the sampled piano of implementation 10).

A PDF piece has no recording, and the Sheet tab plays the audio of a piece. So the backend makes a sound from the
notes of ``notes.pmn`` and the bar lines of ``sheet.f1``: the Accurate-Salamander piano played by ``sfizz_render``,
with the pedal lifted at every bar line, the equalizer and the room of the user's sound setting
(:mod:`aitu_backend.sound`). It is the file that ``GET /audio/{uuid}/file`` serves for such a piece, a change of the
project's rule "only recorded audio plays", for PDF pieces only.

The file is ``sound-<key>.flac`` (16-bit stereo 44.1 kHz FLAC) in the part's ``pdf/`` folder: its key names the notes, the bar lines and the setting
(:func:`key`), so a change of any of them is another file and the Sheet tab loads the sound again. A render takes
seconds, so it runs in the background (:func:`state`, :func:`file_if_ready`); :func:`wav_for` waits for it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.sheet.data import FRAME_MS
from aitu_backend.sound import render, setting, store
from aitu_backend.storage import paths
from aitu_backend.transcription import pipeline

__all__ = [
    "FORMAT_SUFFIX",
    "MEDIA_TYPE",
    "failure",
    "file_if_ready",
    "key",
    "plays",
    "state",
    "status_of",
    "wav_for",
]

#: The file made for a piece (FLAC: its suffix and media type are in :mod:`aitu_backend.sound.render`).
FORMAT_SUFFIX = render.PIECE_SUFFIX
MEDIA_TYPE = render.PIECE_MEDIA_TYPE

#: What :func:`state` says: the file is there, it is being made, the last render failed, there is nothing to play.
READY, PREPARING, FAILED, NONE = render.READY, render.PREPARING, render.FAILED, "none"

#: The bar lines read from a sheet, by part: ``(modification time of the file, bar times in ms)``.
_bars: dict[str, tuple[int, list[float]]] = {}
#: A bar line of the F1 text: ``f80 bar`` or ``f80 bar=double``; it stands just before its column.
_BAR = re.compile(r"\s*f(\d+)\s+bar(?:=\S+)?\s*")


@dataclass(frozen=True)
class _Plan:
    """What a render of a part needs, taken in the caller's thread (the worker has no user)."""

    notes: Notes
    bar_ms: list[float]
    sound: setting.SoundSetting
    key: str

    def path(self, part_id: str) -> Path:
        return paths.pdf_dir(part_id) / f"sound-{self.key}{FORMAT_SUFFIX}"

    def audio(self) -> tuple[np.ndarray, int]:
        return render.render(self.notes, self.bar_ms, self.sound)


def plays(part_id: str) -> bool:
    """Whether the part plays this sound: a piece read from a PDF, with no recorded audio."""
    from aitu_backend.audio import store as audio_store  # noqa: PLC0415
    from aitu_backend.schemas.metadata import AudioSource  # noqa: PLC0415
    from aitu_backend.storage import bundle  # noqa: PLC0415

    return (
        audio_store.read_metadata(part_id).source == AudioSource.PDF
        and not bundle.read_timeline(part_id).audio
    )


def _bar_times(part_id: str) -> list[float]:
    """The times in ms of the bar lines of the part's sheet; none when it has no sheet or no bar lines."""
    from aitu_backend.part_sheet import store as sheet_store  # noqa: PLC0415
    from aitu_backend.sound import pedal  # noqa: PLC0415

    stored = sheet_store.load(part_id)
    if stored is None:
        _bars.pop(part_id, None)
        return []
    known = _bars.get(part_id)
    if known is not None and known[0] == stored.stamp:
        return list(known[1])
    found = (_BAR.fullmatch(line) for line in stored.text.splitlines())
    lines = [(int(match[1]), "") for match in found if match]
    times = pedal.bar_times_ms(lines, FRAME_MS)
    _bars[part_id] = (stored.stamp, times)
    return list(times)


def _plan(part_id: str) -> _Plan | None:
    """The render of the part's notes now, ``None`` when it does not play this sound or has no notes."""
    if not plays(part_id):
        return None
    stored = pipeline.load_note_events(part_id)
    if stored is None:
        return None
    from aitu_backend.pmn import events_file  # noqa: PLC0415

    notes = events_file.notes_from_events(stored.events)
    bar_ms = _bar_times(part_id)
    chosen = store.setting_for_current_user()
    return _Plan(notes, bar_ms, chosen, render.cache_key(notes, bar_ms, chosen))


def key(part_id: str) -> str | None:
    """The hash that names the sound now (the Sheet tab loads the sound again when it changes): of the live
    notes, the bar lines and the current user's sound setting. ``None`` for a part that does not play this
    sound or has no notes."""
    plan = _plan(part_id)
    return plan.key if plan is not None else None


def status_of(part_id: str, *, retry: bool = False) -> tuple[str, str | None, Path | None]:
    """``(state, key, file)`` of the part's sound: ``"ready"`` with its file, ``"preparing"`` or ``"failed"`` with
    none, ``"none"`` for a part with nothing to play. A missing file starts its render in the background; a
    failed render starts again only with ``retry=True``."""
    plan = _plan(part_id)
    if plan is None:
        return NONE, None, None
    path = plan.path(part_id)
    chosen = render.ensure(path, plan.audio, retry=retry)
    return chosen, plan.key, path if chosen == READY else None


def state(part_id: str) -> str:
    """``"ready"``, ``"preparing"``, ``"failed"`` or ``"none"`` (see :func:`status_of`); starts the render when the
    file is missing."""
    return status_of(part_id)[0]


def failure(part_id: str) -> str | None:
    """The message of the last failed render of the part's sound, ``None`` if it did not fail."""
    plan = _plan(part_id)
    return render.failure(plan.path(part_id)) if plan is not None else None


def file_if_ready(part_id: str) -> Path | None:
    """The sound file when it is there; ``None`` otherwise, and its render starts in the background."""
    return status_of(part_id)[2]


def wav_for(part_id: str) -> Path:
    """The sound file of a PDF piece's notes now, made (and waited for) when it is missing; the files of older
    notes stay up to :data:`aitu_backend.sound.render.KEEP_FILES`. Raises ``FileNotFoundError`` when the part
    has no notes, and the error of the render when it fails."""
    plan = _plan(part_id)
    if plan is None:
        raise FileNotFoundError("This piece has no notes yet: read the pages of its PDF first.")
    return render.make_now(plan.path(part_id), plan.audio)
