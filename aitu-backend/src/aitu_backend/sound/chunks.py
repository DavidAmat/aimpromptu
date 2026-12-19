"""A long performance cut at lifts of the pedal into pieces that the piano renders side by side.

``sfizz_render`` plays a performance on one core, so a work of twelve minutes takes half a minute alone. The pedal is
lifted at every bar line, or at the changes of the bass when there are none (:mod:`.pedal`), and a lift ends every
sustained note, so a performance can be cut at a lift. :func:`plan_cuts` says where to cut and :func:`split_at` makes
the pieces; :mod:`.segments` joins their audio.

Each piece is the part of the performance from its **cut** (its core) to the next cut, but it is *played* from an earlier
lift, :data:`WARM_MS` before the cut: the sampled piano is not linear (a note that starts while the dying sound of another
is still there is not the same as when it starts alone), so the notes of the last bar before the cut are played again to
bring it to the state it has in the whole, and their audio is dropped. The pieces are joined with a 20 ms cross-fade that
ends at the cut (a note that starts at the cut, a bar line, is the first sound of the next piece, so it is not faded),
over sound that is nearly the same on both sides. Measured on a work of two minutes, the join of two pieces
differs from a single render by -35 dB, against -32 dB with no warm-up.

The cuts are at multiples of :data:`GRID_MS` milliseconds, so a piece starts on a whole number of
samples at 44.1 kHz and the times of its notes round to the same millisecond ticks as in the whole.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from aitu_backend.sound import midi

__all__ = [
    "CHUNK_MS",
    "FIRST_CUT_MS",
    "FADE_MS",
    "GRID_MS",
    "WARM_MS",
    "Chunk",
    "plan_cuts",
    "split_at",
]

#: The cuts are on this grid, in milliseconds (a multiple of 10 ms is a whole number of samples at 44.1 kHz).
GRID_MS = 10
#: The pieces of a streamed render (:mod:`.segments`): the first ends at the first lift of the pedal after
#: :data:`FIRST_CUT_MS`, so the first 10 seconds of audio (the preview) are the work of that piece alone: the
#: equalizer of the next piece reaches back 0.37 s, its fade 20 ms and the limiter of the first segment looks 23 ms past
#: it, so the next piece reaches the first segment only before 10.42 s. The next pieces are about :data:`CHUNK_MS` long
#: (each start of the renderer costs about 0.4 s).
FIRST_CUT_MS = 10_500
CHUNK_MS = 20_000
#: A piece is played from the last lift at least this long before its cut, and joined to the one before with a fade of
#: this length (ms) that ends at the cut.
WARM_MS = 3_000
FADE_MS = 20
#: The last piece carries the pedal of the whole for this long after its last note ends: the sampled piano lets a note that
#: is dying away ring on again when the pedal goes down again, so what the pedal does next still shapes the tail.
PEDAL_TAIL_MS = 6000


@dataclass(frozen=True)
class Chunk:
    """One piece of a performance: its notes and pedal, with the times counted from ``start_ms`` (where it is played
    from). The piece is the part of the performance from ``core_ms`` to ``end_ms`` (``None``: to the end)."""

    start_ms: int
    core_ms: int
    end_ms: int | None
    on_ms: npt.NDArray[np.float64]
    len_ms: npt.NDArray[np.float64]
    keys: npt.NDArray[np.int64]
    velocities: npt.NDArray[np.int64]
    pedal: list[tuple[float, int]]

    def last_ms(self) -> float:
        """The time (ms, from the start of the piece) of its last note end or pedal event."""
        ends = float(np.max(self.on_ms + self.len_ms)) if self.on_ms.size else 0.0
        return max(ends, self.pedal[-1][0] if self.pedal else 0.0)

    def offset(self, sample_rate: int) -> int:
        """Where the audio of the piece starts in the audio of the whole, in samples."""
        return int(round(self.start_ms * sample_rate / 1000.0))

    def core_offset(self, sample_rate: int) -> int:
        """Where the core of the piece starts in the audio of the whole, in samples."""
        return int(round(self.core_ms * sample_rate / 1000.0))


def _pedal_for(
    events: list[tuple[float, int]], start: int, until: int, *, finish: bool
) -> list[tuple[float, int]]:
    """The pedal events of the piece that is played from tick ``start``, up to tick ``until``.

    They begin with the state of the pedal at ``start``. With ``finish`` (the last piece) they go on to the first lift after
    ``until`` (the pedal that is down when the sound is over is lifted before the piece stops), so every note is let go of,
    and rings on, as it does in the whole; without it they stop at ``until``, for the audio after that is not used.
    """
    ticks = [max(0, int(round(float(time)))) for time, _value in events]
    state = 0
    for tick, (_time, value) in zip(ticks, events):
        if tick <= start:
            state = value
    out: list[tuple[float, int]] = [(0.0, state)]
    for tick, (_time, value) in zip(ticks, events):
        if tick <= start:
            continue
        if tick > until:
            if not finish or state == 0:
                break  # the pedal is already up when the last note ends
            out.append((float(tick - start), value))
            state = value
            if value == 0:
                break
        else:
            out.append((float(tick - start), value))
            state = value
    return out


def plan_cuts(
    lift_ms: list[float],
    duration_ms: float,
    first_ms: float = FIRST_CUT_MS,
    step_ms: float = CHUNK_MS,
) -> list[int]:
    """The cut times (ms, ascending, on the grid) of a streamed render: the first lift of the pedal (``lift_ms``) at or
    after ``first_ms``, and then the first lift at or after ``step_ms`` past each cut, up to ``duration_ms``. None when
    no lift is that late (the performance is played whole)."""
    grid = np.unique(np.round(np.asarray(lift_ms, dtype=np.float64) / GRID_MS) * GRID_MS)
    grid = grid[(grid > 0) & (grid < duration_ms)]
    cuts: list[int] = []
    want = float(first_ms)
    while True:
        later = grid[grid >= want]
        if later.size == 0:
            return cuts
        cuts.append(int(later[0]))
        want = float(later[0]) + step_ms


def split_at(
    on_ms: npt.ArrayLike,
    len_ms: npt.ArrayLike,
    keys: npt.ArrayLike,
    velocities: npt.ArrayLike,
    events: list[tuple[float, int]],
    cuts: list[int],
    lifts: list[float] | None = None,
    warm_ms: int = WARM_MS,
) -> list[Chunk]:
    """The pieces of the performance cut at the times ``cuts`` (ms, ascending); without cuts one piece holds the whole.

    A note is in the piece whose core holds its onset, and in the next piece too when that is played from before it (the
    warm-up: ``lifts``, the times of the lifts of the pedal, say where a piece may start; with none each piece starts at
    its cut). The notes are the ones that :func:`aitu_backend.sound.midi.note_spans` keeps, with their ends as they
    are in the whole, so a note ends where it ends in a single render even when the next note of its key is in the next
    piece. A piece with no note in its core is left out.
    """
    onsets = np.asarray(on_ms, dtype=np.float64)
    pitches = np.asarray(keys, dtype=np.int64)
    levels = np.asarray(velocities, dtype=np.int64)
    starts, ends, kept = midi.note_spans(onsets, len_ms, pitches)
    grid = (
        np.unique(np.round(np.asarray(lifts, dtype=np.float64) / GRID_MS) * GRID_MS)
        if lifts is not None and len(lifts)
        else np.empty(0)
    )
    edges: list[int | None] = [0, *cuts, None]
    pieces: list[Chunk] = []
    for t0, t1 in zip(edges[:-1], edges[1:]):
        assert t0 is not None
        core = kept & (starts >= t0)
        if t1 is not None:
            core &= starts < t1
        if not core.any():
            continue
        early = grid[grid <= t0 - warm_ms]
        if t0 == 0 or grid.size == 0:
            play_from = t0
        else:
            play_from = int(early[-1]) if early.size else 0
        member = kept & (starts >= play_from)
        if t1 is not None:
            member &= starts < t1
        until = int(ends[member].max()) + PEDAL_TAIL_MS if t1 is None else t1 + FADE_MS + GRID_MS
        pieces.append(
            Chunk(
                start_ms=play_from,
                core_ms=int(t0),
                end_ms=t1,
                on_ms=(starts[member] - play_from).astype(np.float64),
                len_ms=(ends[member] - starts[member]).astype(np.float64),
                keys=pitches[member],
                velocities=levels[member],
                pedal=_pedal_for(events, play_from, until, finish=t1 is None),
            )
        )
    return pieces
