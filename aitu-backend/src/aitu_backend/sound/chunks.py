"""A long performance cut at bar lines into pieces that the piano renders side by side.

``sfizz_render`` plays a performance on one core, so a work of twelve minutes takes half a minute
alone. The pedal is lifted at every bar line (:mod:`.pedal`), and a lift ends every sustained note,
so a performance can be cut at a bar line: each piece holds the notes that start inside it, plays them
with the pedal as it is in the whole performance and ends when its last note has died, and the
audio of the pieces added at their offsets is the audio of the whole. :func:`split` makes the pieces,
:func:`mix` adds their audio.

The cuts are at multiples of :data:`GRID_MS` milliseconds, so a piece starts on a whole number of
samples at 44.1 kHz and the times of its notes round to the same millisecond ticks as in the whole.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from aitu_backend.sound import midi

__all__ = ["GRID_MS", "MAX_CHUNKS", "PIECE_S", "Chunk", "count_for", "cut_points", "mix", "split"]

#: A piece is at least about this long (a shorter work is not cut), and at most this many pieces are made.
PIECE_S = 60.0
MAX_CHUNKS = 4
#: The cuts are on this grid, in milliseconds (a multiple of 10 ms is a whole number of samples at 44.1 kHz).
GRID_MS = 10
#: A piece carries the pedal of the whole for this long after its last note ends: the sampled piano lets a note that
#: is dying away ring on again when the pedal goes down again, so what the pedal does next still shapes the tail.
PEDAL_TAIL_MS = 6000


@dataclass(frozen=True)
class Chunk:
    """One piece of a performance: its notes and pedal, with the times counted from ``start_ms``."""

    start_ms: int
    on_ms: npt.NDArray[np.float64]
    len_ms: npt.NDArray[np.float64]
    keys: npt.NDArray[np.int64]
    velocities: npt.NDArray[np.int64]
    pedal: list[tuple[float, int]]

    def offset(self, sample_rate: int) -> int:
        """Where the audio of the piece starts in the audio of the whole, in samples."""
        return int(round(self.start_ms * sample_rate / 1000.0))


def count_for(duration_ms: float) -> int:
    """How many pieces a performance of this length is cut into: one for each :data:`PIECE_S`, up to :data:`MAX_CHUNKS`."""
    return int(max(1, min(MAX_CHUNKS, math.ceil(duration_ms / 1000.0 / PIECE_S))))


def cut_points(bar_ms: list[float], duration_ms: float, count: int) -> list[int]:
    """Up to ``count - 1`` cut times (ms, ascending, on the grid): the bar lines nearest to the equal fractions of the duration."""
    if count < 2 or not len(bar_ms):
        return []
    grid = np.unique(np.round(np.asarray(bar_ms, dtype=np.float64) / GRID_MS) * GRID_MS)
    grid = grid[(grid > 0) & (grid < duration_ms)]
    if grid.size == 0:
        return []
    cuts = {int(grid[np.argmin(np.abs(grid - duration_ms * k / count))]) for k in range(1, count)}
    return sorted(cuts)


def _pedal_for(
    events: list[tuple[float, int]], start: int, tail_end: int
) -> list[tuple[float, int]]:
    """The pedal events of the piece that starts at tick ``start`` and has its last note off at ``tail_end``.

    They begin with the state of the pedal at ``start`` and go on until :data:`PEDAL_TAIL_MS` after ``tail_end``, and
    then to the first lift (the pedal that is down when the sound is over is lifted before the piece stops), so every
    note is let go of, and rings on, as it does in the whole.
    """
    tail_end += PEDAL_TAIL_MS
    ticks = [max(0, int(round(float(time)))) for time, _value in events]
    state = 0
    for tick, (_time, value) in zip(ticks, events):
        if tick <= start:
            state = value
    out: list[tuple[float, int]] = [(0.0, state)]
    for tick, (_time, value) in zip(ticks, events):
        if tick <= start:
            continue
        if tick > tail_end:
            if state == 0:
                break  # the pedal is already up when the last note ends
            out.append((float(tick - start), value))
            state = value
            if value == 0:
                break
        else:
            out.append((float(tick - start), value))
            state = value
    return out


def split(
    on_ms: npt.ArrayLike,
    len_ms: npt.ArrayLike,
    keys: npt.ArrayLike,
    velocities: npt.ArrayLike,
    events: list[tuple[float, int]],
    bar_ms: list[float],
    count: int,
) -> list[Chunk]:
    """The pieces of the performance (``count`` at most; one with the whole when it cannot be cut).

    A note is in the piece whose time span holds its onset. The notes are the ones that
    :func:`aitu_backend.sound.midi.note_spans` keeps, with their ends as they are in the whole, so a note ends
    where it ends in a single render even when the next note of its key is in the next piece. A piece with no note
    is left out.
    """
    onsets = np.asarray(on_ms, dtype=np.float64)
    pitches = np.asarray(keys, dtype=np.int64)
    levels = np.asarray(velocities, dtype=np.int64)
    starts, ends, kept = midi.note_spans(onsets, len_ms, pitches)
    duration = float(ends[kept].max()) if kept.any() else 0.0
    edges = [0, *cut_points(bar_ms, duration, count), None]
    pieces: list[Chunk] = []
    for t0, t1 in zip(edges[:-1], edges[1:]):
        assert t0 is not None
        member = kept & (starts >= t0)
        if t1 is not None:
            member &= starts < t1
        if not member.any():
            continue
        pieces.append(
            Chunk(
                start_ms=int(t0),
                on_ms=(starts[member] - t0).astype(np.float64),
                len_ms=(ends[member] - starts[member]).astype(np.float64),
                keys=pitches[member],
                velocities=levels[member],
                pedal=_pedal_for(events, int(t0), int(ends[member].max())),
            )
        )
    return pieces


def mix(parts: list[tuple[int, np.ndarray]]) -> np.ndarray:
    """The audio (float32 (n, 2)) of ``(offset in samples, audio)`` parts added where they belong."""
    size = max(offset + len(audio) for offset, audio in parts)
    out = np.zeros((size, 2), dtype=np.float32)
    for offset, audio in parts:
        out[offset : offset + len(audio)] += audio
    return out
