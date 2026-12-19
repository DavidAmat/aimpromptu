"""The piano sound of a piece read from a PDF (implementation 07, Phase 7; the sampled piano of implementation 10).

A PDF piece has no recording, and the Sheet tab plays the audio of a piece. So the backend makes a sound from the
notes of ``notes.pmn`` and the bar lines of ``sheet.f1``: the Accurate-Salamander piano played by ``sfizz_render``,
with the pedal lifted at every bar line, the equalizer and the room of the user's sound setting
(:mod:`aitu_backend.sound`). It is the file that ``GET /audio/{uuid}/file`` serves for such a piece, a change of the
project's rule "only recorded audio plays", for PDF pieces only.

The file is ``sound-<key>.flac`` (16-bit stereo 44.1 kHz FLAC) in the part's ``pdf/`` folder: its key names the notes, the bar lines and the setting
(:func:`key`), so a change of any of them is another file and the Sheet tab loads the sound again. A render takes
seconds, so it runs in the background (:func:`state`, :func:`file_if_ready`); :func:`wav_for` waits for it.

**The Sheet tab does not play that file.** It plays the piece as a stream of 10-second segments at the tempo the user
chose (implementation 10, Phase 3, :mod:`aitu_backend.sound.stream`): :func:`plan` says what the stream of a tempo is and
starts it (a preview of segment 0, or the whole piece when the tempo is the saved one), :func:`segment` gives a segment,
or asks for it first when it is not made, :func:`progress` says which are made. The tempo a user saved for a piece is in
:mod:`aitu_backend.sound.tempos`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from aitu_backend.pmn.notes import Notes
from aitu_backend.sheet.sheet.data import FRAME_MS
from aitu_backend.sound import render, segments, setting, store, stream, tempos
from aitu_backend.storage import paths
from aitu_backend.transcription import pipeline

__all__ = [
    "FORMAT_SUFFIX",
    "MEDIA_TYPE",
    "NoSegment",
    "StreamGone",
    "failure",
    "file_if_ready",
    "key",
    "plan",
    "plays",
    "progress",
    "reset_tempo",
    "save_tempo",
    "segment",
    "state",
    "status_of",
    "tempo_state",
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


# ------------------------------------------------------------------------------------- the stream, by tempo


class NoSegment(LookupError):
    """There is no such stream or segment (it was never made, or it was pruned): ask for the plan again."""


class StreamGone(LookupError):
    """The notes, the bar lines or the sound setting changed since the plan: the key is not the piece's any more."""


_KEY = re.compile(r"[0-9a-f]{16}")


def _folder(part_id: str, stream_key: str) -> Path:
    return paths.pdf_dir(part_id) / f"sound-{stream_key}"


def _source(part_id: str, plan_: _Plan, tempo: float) -> stream.Source:
    key_ = render.stream_key(plan_.key, tempo)
    return stream.Source(
        folder=_folder(part_id, key_),
        key=key_,
        part_id=part_id,
        tempo=tempo,
        notes=plan_.notes,
        bar_ms=plan_.bar_ms,
        sound=plan_.sound,
    )


def tempo_state(part_id: str) -> dict[str, object]:
    """``{"tempo", "source"}``: the tempo in force for the user and where it comes from (``"mine"`` or ``"master"``),
    both ``None`` when none was saved."""
    found = tempos.tempo_for_current_user(part_id)
    return {"tempo": found[0] if found else None, "source": found[1] if found else None}


def save_tempo(part_id: str, tempo: float) -> dict[str, object] | None:
    """Keep ``tempo`` as the user's own for the piece and start the whole piece at it; the plan of that tempo.

    ``ValueError`` outside 0.25 to 4. ``None`` when the piece has no sound."""
    from aitu_backend.db import users  # noqa: PLC0415

    chosen = tempos.save(users.current_user_id(), part_id, tempo)
    return plan(part_id, chosen)


def reset_tempo(part_id: str) -> dict[str, object]:
    """Forget the user's own tempo for the piece (the master's, or none, is in force again)."""
    from aitu_backend.db import users  # noqa: PLC0415

    tempos.reset(users.current_user_id(), part_id)
    return tempo_state(part_id)


def _answer(prog: stream.Progress, *, saved: tuple[float, str] | None, full: bool) -> dict[str, object]:
    """The plan as the pages read it (see :func:`plan`)."""
    ready = set(prog.ready)
    done = len(ready) == prog.count if full else 0 in ready
    state = stream.FAILED if prog.state == stream.FAILED else stream.READY if done else stream.PREPARING
    seconds = prog.total_samples / segments.SAMPLE_RATE
    return {
        "key": prog.key,
        "tempo": prog.tempo,
        "savedTempo": saved[0] if saved else None,
        "tempoSource": saved[1] if saved else None,
        "preview": not full,
        "segmentSeconds": segments.SEGMENT_S,
        "segmentCount": prog.count,
        "totalSeconds": seconds,
        "playableSeconds": seconds if full else min(float(segments.SEGMENT_S), seconds),
        "ready": prog.ready,
        "state": state,
        "error": prog.error if state == stream.FAILED else None,
    }


def plan(part_id: str, tempo: float | None = None, *, retry: bool = False) -> dict[str, object] | None:
    """What the stream of the piece at ``tempo`` is, and its render started: a dict (``key``, ``tempo``, ``savedTempo``,
    ``preview``, ``segmentCount``, ``totalSeconds``, ``ready``, ``state``...), ``None`` for a part with no sound.

    With no ``tempo``, the tempo in force (saved) or 1: the whole piece plays (the Play page and the passages have no
    speed field). With a ``tempo``, the whole piece plays at the saved tempo only; any other is a **preview**: segment 0,
    the first 10 s. ``ValueError`` when ``tempo`` is outside 0.25 to 4. A failed render starts again with ``retry``."""
    base = _plan(part_id)
    if base is None:
        return None
    saved = tempos.tempo_for_current_user(part_id)
    if tempo is None:
        chosen, full = (saved[0] if saved else 1.0), True
    else:
        chosen = segments.clean_tempo(tempo)
        full = saved is not None and abs(saved[0] - chosen) < 0.0005
    src = _source(part_id, base, chosen)
    prog = stream.start(src, full=full, retry=retry)
    protect = {render.stream_key(base.key, t) for t in tempos.saved_by_anyone(part_id)} | {src.key}
    stream.prune(paths.pdf_dir(part_id), protect)
    return _answer(prog, saved=saved, full=full)


def _progress_dict(prog: stream.Progress) -> dict[str, object]:
    return {
        "key": prog.key,
        "tempo": prog.tempo,
        "state": prog.state,
        "segmentCount": prog.count,
        "ready": prog.ready,
        "error": prog.error,
    }


def progress(part_id: str, stream_key: str) -> dict[str, object]:
    """Which segments of the stream are made: ``{"key", "tempo", "state", "segmentCount", "ready", "error"}``. Raises
    :class:`NoSegment` for a stream that is not there."""
    if not _KEY.fullmatch(stream_key):
        raise NoSegment(stream_key)
    prog = stream.progress_of(_folder(part_id, stream_key))
    if prog is None:
        raise NoSegment(stream_key)
    return _progress_dict(prog)


def segment(part_id: str, stream_key: str, index: int) -> Path | dict[str, object]:
    """The file of a segment of a stream when it is made. Otherwise its render goes first in the line and the answer is
    the progress (see :func:`progress`). Raises :class:`NoSegment` (no such stream or segment) or
    :class:`StreamGone` (the notes or the setting changed: ask for the plan again)."""
    if not _KEY.fullmatch(stream_key):
        raise NoSegment(stream_key)
    folder = _folder(part_id, stream_key)
    path = stream.segment_path(folder, index)
    if index >= 0 and path.is_file():
        return path
    known = stream.progress_of(folder)
    if known is None or not 0 <= index < known.count:
        raise NoSegment(f"{stream_key}/{index}")
    base = _plan(part_id)
    if base is None or render.stream_key(base.key, known.tempo) != stream_key:
        raise StreamGone(stream_key)
    return _progress_dict(stream.request(_source(part_id, base, known.tempo), index))
