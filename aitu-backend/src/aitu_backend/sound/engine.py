"""The piano renderer: ``sfizz_render`` playing the Accurate-Salamander samples.

One call writes the MIDI of the performance in a temporary folder, runs the renderer on it and reads
the WAV it writes (16-bit stereo, 44.1 kHz, up to the end of the sound of the last note). Nothing
is kept: the temporary folder is removed. The renderer is on time to a quarter of a millisecond
(measured in Phase 0), so no offset is applied to the audio.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf

from aitu_backend.sound import assets, midi

__all__ = ["ENGINE_VERSION", "SAMPLE_RATE", "EngineError", "render_wav"]

#: Part of every cache key: raise it when the samples, the renderer or the effects chain change.
ENGINE_VERSION = "salamander-6.3/sfizz-1.2.3/chain-3"
SAMPLE_RATE = 44_100
#: The renderer's block size and quality. The block is 10 ms: the pieces of a long performance start on a multiple
#: of 10 ms (:mod:`.chunks`), a whole number of blocks, so a note is rendered exactly the same in a piece and in
#: the whole (with a block of 1024 samples it is not: the notes that fall at another place of the block differ by
#: about -30 dB). The speed and the onset times are the same as with 1024 (measured).
BLOCK_SIZE = 441
QUALITY = 2
#: The renderer may run this long: a fixed part, and a part for each second of music.
TIMEOUT_BASE_S = 30.0
TIMEOUT_PER_AUDIO_S = 0.5
#: Written by the renderer on every run, and harmless: left out of an error message.
_HARMLESS = "Cannot set current thread scheduling parameters"
#: The sound dies out after the last note: the rest the timeout counts on.
_TAIL_S = 10.0


class EngineError(RuntimeError):
    """The renderer could not make the audio. The message says why, with the end of its own messages."""


def _stderr_tail(text: str, lines: int = 8) -> str:
    kept = [line for line in text.splitlines() if line.strip() and _HARMLESS not in line]
    return "\n".join(kept[-lines:])


def render_wav(
    on_ms: npt.ArrayLike,
    len_ms: npt.ArrayLike,
    midi_keys: npt.ArrayLike,
    velocities: npt.ArrayLike,
    pedal_events: list[tuple[float, int]],
    out_dir: str | Path | None = None,
) -> tuple[np.ndarray, int]:
    """The audio of the performance as ``(float32 array (n, 2), sample rate)``.

    ``out_dir`` is the folder the temporary files are made in (the system's when ``None``).
    Raises :class:`EngineError` when the renderer is missing, fails or is too slow.
    """
    binary = assets.sfizz_binary()
    if binary is None or not binary.is_file():
        raise EngineError(
            "The piano renderer (sfizz_render) is not installed: set AITU_SFIZZ_RENDER to it, or use "
            "the backend image, which holds it."
        )
    sfz = assets.sfz_path()
    if not sfz.is_file():
        raise EngineError(f"The piano samples are not there: {sfz} is missing (AITU_SOUND_DIR).")
    on = np.asarray(on_ms, dtype=np.float64)
    length = np.asarray(len_ms, dtype=np.float64)
    seconds = float(np.max(on + length)) / 1000.0 if on.size else 0.0
    timeout = TIMEOUT_BASE_S + TIMEOUT_PER_AUDIO_S * (seconds + _TAIL_S)
    if out_dir is not None:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sound-", dir=out_dir) as temp:
        mid, wav = Path(temp) / "performance.mid", Path(temp) / "performance.wav"
        midi.write_midi(mid, on_ms, len_ms, midi_keys, velocities, pedal_events)
        command = [
            str(binary),
            "--sfz",
            str(sfz),
            "--midi",
            str(mid),
            "--wav",
            str(wav),
            "-s",
            str(SAMPLE_RATE),
            "-q",
            str(QUALITY),
            "-b",
            str(BLOCK_SIZE),
        ]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise EngineError(
                f"The piano renderer took more than {timeout:.0f} s: stopped."
            ) from exc
        except OSError as exc:
            raise EngineError(f"The piano renderer could not start: {exc}") from exc
        if done.returncode != 0 or not wav.is_file():
            raise EngineError(
                f"The piano renderer failed (exit {done.returncode}): "
                f"{_stderr_tail(done.stderr + done.stdout) or 'no message'}"
            )
        try:
            audio, rate = sf.read(str(wav), dtype="float32", always_2d=True)
        except (OSError, RuntimeError) as exc:
            raise EngineError(f"The audio of the piano renderer cannot be read: {exc}") from exc
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    return np.ascontiguousarray(audio[:, :2]), int(rate)
