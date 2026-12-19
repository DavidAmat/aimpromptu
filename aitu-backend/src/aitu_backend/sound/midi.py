"""The MIDI file of a performance: notes, the sustain pedal and the switches of the sample set.

The file is type 0 (one track) and one tick is a twentieth of a millisecond (10 000 ticks per beat at
500 000 microseconds per beat), so the times of the notes need no tempo map. The performance is in whole
milliseconds, and every event is put :data:`BIAS_TICKS` after its millisecond: the renderer turns a time into a
sample by rounding down, and a millisecond that is a multiple of 10 is a whole number of samples (44.1 per
millisecond), where a tiny error of the arithmetic would make a note start a sample early or late at random. With
the bias no time is ever on a sample boundary, so the same note is rendered the same wherever it is in the piece
(a piece cut in two renders as the whole does). At time 0 it sets
four switches of the sampled piano, all off by default in the sample set: CC20 sampled release,
CC21 hammer noise, CC22 pedal noise and CC23 pedal resonance.
"""

from __future__ import annotations

from pathlib import Path

import mido
import numpy as np
import numpy.typing as npt

from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.notes import Notes

__all__ = [
    "BIAS_TICKS",
    "MIN_NOTE_MS",
    "SAME_KEY_GAP_MS",
    "SWITCH_CCS",
    "TICKS_PER_MS",
    "note_spans",
    "notes_from",
    "write_midi",
]

#: One tick of the file is 1/TICKS_PER_MS of a millisecond.
TICKS_PER_MS = 20
TICKS_PER_BEAT = 500 * TICKS_PER_MS
#: Every event of the file is this many ticks after its millisecond (0.05 ms: two samples).
BIAS_TICKS = 1
TEMPO = 500_000
#: The switches of the sample set that are turned on at time 0.
SWITCH_CCS = (20, 21, 22, 23)
#: A note is at least this long.
MIN_NOTE_MS = 20
#: A note ends this long before the next note of the same key.
SAME_KEY_GAP_MS = 1

# The order of events at the same tick: controllers, then note-off, then note-on.
_CC, _OFF, _ON = 0, 1, 2


def notes_from(
    notes: Notes,
) -> tuple[npt.NDArray, npt.NDArray, npt.NDArray, npt.NDArray, npt.NDArray]:
    """The live notes as ``(on_ms, len_ms, midi, hand, velocity)`` arrays, sorted by onset."""
    live = notes.live()
    order = np.lexsort((live.key, live.on_ms))
    return (
        live.on_ms[order],
        live.len_ms[order],
        live.key[order].astype(np.int64) + LOWEST_MIDI,
        live.hand[order],
        live.velocity[order],
    )


def _ticks(ms: float) -> int:
    return max(0, int(round(float(ms))))


def note_spans(
    on_ms: npt.ArrayLike, len_ms: npt.ArrayLike, midi_keys: npt.ArrayLike
) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64], npt.NDArray[np.bool_]]:
    """The ticks (milliseconds) of each note, in the order of the inputs: ``(start, end, kept)``.

    A note ends at ``on + len`` (at least 20 ms long), or 1 ms before the next note of the same key
    if that is sooner. A note that has no room left (the next note of its key starts in the same
    millisecond) is not ``kept``: it is not played.
    """
    onsets = np.asarray(on_ms, dtype=np.float64)
    lengths = np.asarray(len_ms, dtype=np.float64)
    pitches = np.asarray(midi_keys, dtype=np.int64)
    starts = np.zeros(onsets.size, dtype=np.int64)
    ends = np.zeros(onsets.size, dtype=np.int64)
    kept = np.zeros(onsets.size, dtype=bool)
    next_on: dict[int, int] = {}
    # Walk backwards so each note knows when the next note of its key starts.
    for index in np.lexsort((np.arange(onsets.size), onsets))[::-1]:
        key = int(pitches[index])
        start = _ticks(onsets[index])
        end = start + max(_ticks(lengths[index]), MIN_NOTE_MS)
        following = next_on.get(key)
        if following is not None:
            end = min(end, following - SAME_KEY_GAP_MS)
        starts[index], ends[index] = start, end
        if end > start:
            kept[index] = True
            next_on[key] = start
    return starts, ends, kept


def write_midi(
    path: str | Path,
    on_ms: npt.ArrayLike,
    len_ms: npt.ArrayLike,
    midi_keys: npt.ArrayLike,
    velocities: npt.ArrayLike,
    pedal: list[tuple[float, int]],
) -> None:
    """Write the performance as a type-0 MIDI file with one tick per millisecond.

    At time 0 come CC20..CC23 at 127, then the pedal events as CC64, then the notes. A note ends
    at ``on + len`` (at least 20 ms long), or 1 ms before the next note of the same key if that is
    sooner. If two notes of the same key start in the same millisecond, only the later one is kept.
    """
    onsets = np.asarray(on_ms, dtype=np.float64)
    lengths = np.asarray(len_ms, dtype=np.float64)
    pitches = np.asarray(midi_keys, dtype=np.int64)
    levels = np.clip(np.asarray(velocities, dtype=np.int64), 1, 127)

    # (tick, kind, key, sequence, message): sorted at the end; the key orders notes of one tick
    # and the sequence keeps the input order of the controllers.
    events: list[tuple[int, int, int, int, mido.Message]] = []
    for cc in SWITCH_CCS:
        events.append(
            (0, _CC, 0, len(events), mido.Message("control_change", control=cc, value=127))
        )
    for time, value in pedal:
        message = mido.Message("control_change", control=64, value=int(min(max(value, 0), 127)))
        events.append((_ticks(time), _CC, 0, len(events), message))

    starts, ends, kept = note_spans(onsets, lengths, pitches)
    for index in np.flatnonzero(kept):
        key = int(pitches[index])
        start, end = int(starts[index]), int(ends[index])
        on = mido.Message("note_on", note=key, velocity=int(levels[index]))
        off = mido.Message("note_off", note=key, velocity=0)
        events.append((start, _ON, key, len(events), on))
        events.append((end, _OFF, key, len(events), off))

    events.sort(key=lambda event: event[:4])
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("set_tempo", tempo=TEMPO, time=0))
    previous = 0
    for tick, _kind, _key, _sequence, message in events:
        file_tick = tick * TICKS_PER_MS + BIAS_TICKS
        track.append(message.copy(time=file_tick - previous))
        previous = file_tick
    track.append(mido.MetaMessage("end_of_track", time=0))
    midi_file = mido.MidiFile(type=0, ticks_per_beat=TICKS_PER_BEAT)
    midi_file.tracks.append(track)
    midi_file.save(str(path))
