"""The sustain pedal and the loudness of the notes of a printed score.

A piano score has no pedal marks that the OCR reads, so the pedal follows a simple rule that
works for most music: it is down, and it is lifted for a moment at every bar line so the sound of
one bar does not run into the next. A sheet with no bar lines lifts it where the bass changes.

All times are milliseconds from the start of the piece. The pedal is a list of ``(time, value)``
pairs of controller 64, sorted by time, as :func:`aitu_backend.sound.midi.write_midi` takes it.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from aitu_backend.sound.setting import PedalSetting, VelocitySetting

__all__ = [
    "CHORD_MS",
    "MIN_LIFT_GAP_MS",
    "bar_times_ms",
    "lift_times",
    "pedal_events",
    "velocities",
]

#: Onsets this close together (from the first of them) are one chord.
CHORD_MS = 20.0
#: With no bar lines, two lifts at a change of the bass are at least this far apart.
MIN_LIFT_GAP_MS = 1000.0


def bar_times_ms(bar_lines: list[tuple[int, str]], frame_ms: float) -> list[float]:
    """The time of each bar line: its frame times ``frame_ms``, sorted, with no repeats.

    ``bar_lines`` are ``(frame, kind)`` pairs. A time of 0 or less (the start of the piece is not
    a lift) is left out.
    """
    times = {frame * frame_ms for frame, _kind in bar_lines}
    return sorted(time for time in times if time > 0)


def _chord_starts(onsets: npt.NDArray[np.floating]) -> npt.NDArray[np.int64]:
    """For onsets in ascending order, the index of the first onset of the chord of each one."""
    first = np.zeros(onsets.size, dtype=np.int64)
    start = 0
    for index in range(onsets.size):
        if onsets[index] - onsets[start] > CHORD_MS:
            start = index
        first[index] = start
    return first


def _bass_change_times(onsets_ms: npt.ArrayLike, keys: npt.ArrayLike) -> list[float]:
    """The onsets where the bass changes, at least a second apart: the lifts for a sheet without bars."""
    onsets = np.asarray(onsets_ms, dtype=np.float64)
    pitches = np.asarray(keys)
    if onsets.size == 0:
        return []
    order = np.argsort(onsets, kind="stable")
    onsets, pitches = onsets[order], pitches[order]
    first = _chord_starts(onsets)
    times: list[float] = []
    previous_bass: int | None = None
    last_lift = -np.inf
    for start in np.unique(first):
        members = first == start
        bass = int(pitches[members].min())
        time = float(onsets[start])
        if (
            previous_bass is not None
            and bass != previous_bass
            and time - last_lift >= MIN_LIFT_GAP_MS
        ):
            times.append(time)
            last_lift = time
        previous_bass = bass
    return times


def lift_times(
    onsets_ms: npt.ArrayLike, keys: npt.ArrayLike, bar_ms: list[float]
) -> list[float]:
    """The times (ms, ascending) where the pedal is lifted: the bar times, or with no bar times the changes of the
    bass. The rule of :func:`pedal_events` and the places where a long performance may be cut (:mod:`.chunks`)."""
    return sorted(bar_ms) if len(bar_ms) else _bass_change_times(onsets_ms, keys)


def pedal_events(
    onsets_ms: npt.ArrayLike,
    keys: npt.ArrayLike,
    bar_ms: list[float],
    end_ms: float,
    pedal: PedalSetting,
) -> list[tuple[float, int]]:
    """The ``(time_ms, cc64_value)`` events of the pedal, sorted by time.

    The pedal goes down at 0, goes up ``up_before_ms`` before each bar time and down again
    ``down_after_ms`` after it. Lifts that would overlap are one longer lift. With no bar times the
    lifts are at the changes of the bass (:func:`_bass_change_times`). The pedal goes up at
    ``end_ms`` and nothing comes after it.
    """
    if not pedal.on:
        return [(0.0, 0)]
    spans: list[list[float]] = []
    for time in lift_times(onsets_ms, keys, bar_ms):
        if not 0 < time < end_ms:
            continue
        up = max(time - pedal.up_before_ms, 0.0)
        down = time + pedal.down_after_ms
        if spans and up <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], down)
        else:
            spans.append([up, down])
    events: list[tuple[float, int]] = [(0.0, pedal.depth)]
    for up, down in spans:
        events.append((up, 0))
        if down < end_ms:
            events.append((down, pedal.depth))
    events.append((float(end_ms), 0))
    return events


def velocities(
    onsets_ms: npt.ArrayLike,
    keys: npt.ArrayLike,
    hands: npt.ArrayLike,
    velocities_in: npt.ArrayLike,
    bar_ms: list[float],
    v: VelocitySetting,
) -> npt.NDArray[np.uint8]:
    """The MIDI velocity of each note (in the order of the inputs), from 1 to 127.

    A note gets ``base`` plus how far its own velocity is from 64, so a note at 64 gets the base.
    The highest right-hand note of each chord gets ``top_accent`` more, and every note that starts
    at a bar time (up to 20 ms after it) gets ``bar_accent`` more.
    """
    onsets = np.asarray(onsets_ms, dtype=np.float64)
    pitches = np.asarray(keys, dtype=np.int64)
    hand = np.asarray(hands)
    out = v.base + (np.asarray(velocities_in, dtype=np.int64) - 64)
    if onsets.size == 0:
        return np.clip(out, 1, 127).astype(np.uint8)
    if v.top_accent:
        order = np.argsort(onsets, kind="stable")
        first = _chord_starts(onsets[order])
        for start in np.unique(first):
            members = order[first == start]
            right = members[hand[members] == 1]
            if right.size:
                out[right[np.argmax(pitches[right])]] += v.top_accent
    if v.bar_accent and len(bar_ms):
        bars = np.sort(np.asarray(bar_ms, dtype=np.float64))
        index = np.searchsorted(bars, onsets, side="right") - 1
        since = onsets - bars[np.maximum(index, 0)]
        out[(index >= 0) & (since <= CHORD_MS)] += v.bar_accent
    return np.clip(out, 1, 127).astype(np.uint8)
