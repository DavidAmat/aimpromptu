"""A performance rendered a piece at a time and delivered in segments of ten seconds (implementation 10, Phase 3).

A long work is not rendered whole before it is played: the player asks for **segments**, exact 10.000 s stretches of the
audio (441,000 samples at 44.1 kHz, the last one shorter), and each is final as soon as every piece of the performance
that can reach it has been played.

* **The tempo.** At tempo ``t`` every onset, every length and every bar time is divided by ``t`` (``t = 0.5``: the notes last
  twice as long), and the pedal rule of :mod:`.pedal` runs on those times; its own offsets (10 ms before a bar line, 80 ms
  after, one lift a second without bar lines) stay in milliseconds. The velocities and accents are decided on the score's
  times (a chord is a chord at any speed), then they follow their notes.
* **The pieces** (:class:`Piece`, made by :mod:`.chunks`) are cut at lifts of the pedal; the first at the first lift at or
  after 10.5 s of audio, so the first segment is the work of that piece alone. Each carries the pedal of the whole and is
  played by one renderer process, from a lift 3 s before its cut so the sound at the cut is what it is in the whole; the
  pieces are joined with a 20 ms cross-fade that ends at each cut.
* **The effects are linear** (level, equalizer, room, a fixed gain), so each piece is finished on its own and added where it
  belongs (:func:`contribute`): the equalizer reaches back 0.37 s before the piece and the room runs 2 s after it. The wet
  level of the room is measured on the first piece and kept for all (:func:`contribute`). The one thing that is not
  linear, the soft limiter with its 5 ms look-ahead, runs on each segment with 1024 samples of its neighbours on both
  sides (:class:`Assembler`), so the segments joined are the limiter run on the whole.
* **A segment is final** when every piece that reaches its window (:meth:`Layout.deps`) has been added.

:func:`render_all` plays the whole performance in memory (the file of a whole piece, the excerpts, the openings).
:mod:`.stream` plays it in the background and writes the segments.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from typing import Any
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from aitu_backend.pmn.notes import Notes
from aitu_backend.sound import assets, chunks, effects, engine, midi, pedal, setting

__all__ = [
    "CONTEXT",
    "MAX_TEMPO",
    "MIN_TEMPO",
    "PARALLEL",
    "SEGMENT_S",
    "SEGMENT_SAMPLES",
    "Assembler",
    "Layout",
    "Piece",
    "build",
    "clean_tempo",
    "contribute",
    "play",
    "render_all",
    "room_ir",
]

#: The segments of the stream are this many seconds of audio, and this many samples.
SEGMENT_S = 10
SAMPLE_RATE = engine.SAMPLE_RATE
SEGMENT_SAMPLES = SEGMENT_S * SAMPLE_RATE
#: Each segment is limited with this many samples of its neighbours on each side (the limiter reaches 441 samples).
CONTEXT = 1024
#: The audio of the last piece is cut to this long after its last note end or pedal event (the renderer's own tail is about
#: 2.5 s), so what a piece can reach is known before it is played.
SFIZZ_TAIL_S = 3.0
#: A piece with no notes is this much silence.
SILENCE_S = 0.5
#: The tempos a piece may be rendered at.
MIN_TEMPO = 0.25
MAX_TEMPO = 4.0
#: How many pieces play together in :func:`render_all` (the machine is shared).
PARALLEL = 4


def clean_tempo(value: float) -> float:
    """The tempo kept to three decimals; raises ``ValueError`` outside :data:`MIN_TEMPO` to :data:`MAX_TEMPO`."""
    tempo = round(float(value), 3)
    if not (MIN_TEMPO <= tempo <= MAX_TEMPO):
        raise ValueError(f"The tempo is a number from {MIN_TEMPO} to {MAX_TEMPO}, not {value}.")
    return tempo


# ------------------------------------------------------------------------------------------------------- rooms

_rooms: dict[tuple, np.ndarray] = {}
_rooms_lock = threading.Lock()


def room_ir(room: setting.RoomSetting, sr: int) -> np.ndarray | None:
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


# ------------------------------------------------------------------------------------------------------ layout


@dataclass(frozen=True)
class Piece:
    """One piece of the performance, placed in the output: where its audio starts (``start``: its fade in begins there, and
    ends at its cut), how many samples of the renderer's audio come before that (``skip``: the warm-up), how many samples
    it has (``length``, with a fade in of ``fade_in`` samples and a fade out of ``fade_out`` at its ends, the fade out ending
    at the cut of the next piece), and the stretch ``[lo, hi)`` of the output that it can reach once finished (the
    equalizer reaches back, the room runs on)."""

    chunk: chunks.Chunk
    start: int
    skip: int
    length: int
    fade_in: int
    fade_out: int
    lo: int
    hi: int


class Layout:
    """Where everything of a render is, known before anything is played: the pieces, the total length, the segments.

    ``pieces`` are in time order; the first one is where the wet level of the room is measured."""

    def __init__(
        self,
        pieces: list[Piece],
        total: int,
        sound: setting.SoundSetting,
        tempo: float,
        eq: tuple[np.ndarray, int] | None,
        room: np.ndarray | None,
    ) -> None:
        self.pieces = tuple(pieces)
        self.total = total
        self.count = max(1, math.ceil(total / SEGMENT_SAMPLES))
        self.sound = sound
        self.tempo = tempo
        self.eq = eq
        self.room = room
        self._deps: dict[int, tuple[int, ...]] = {}

    def bounds(self, index: int) -> tuple[int, int]:
        """The samples ``[a, b)`` of segment ``index`` (the last one is shorter)."""
        return index * SEGMENT_SAMPLES, min((index + 1) * SEGMENT_SAMPLES, self.total)

    def deps(self, index: int) -> tuple[int, ...]:
        """The pieces (by index) that can reach segment ``index`` or the 1024 samples round it that its limiter needs."""
        found = self._deps.get(index)
        if found is None:
            a, b = self.bounds(index)
            found = tuple(
                number
                for number, piece in enumerate(self.pieces)
                if piece.lo < b + CONTEXT and piece.hi > a - CONTEXT
            )
            self._deps[index] = found
        return found

    def seconds(self) -> float:
        return self.total / SAMPLE_RATE


@dataclass(frozen=True)
class Performance:
    """The notes of a work as the renderer plays them at a tempo: times in ms of audio."""

    on_ms: np.ndarray
    len_ms: np.ndarray
    keys: np.ndarray
    levels: np.ndarray
    events: list[tuple[float, int]]
    lifts: list[float]
    end_ms: float


def performance(
    notes: Notes, bar_ms: list[float], sound: setting.SoundSetting, tempo: float
) -> Performance | None:
    """The notes at ``tempo``, with the pedal of the setting; ``None`` for a piece with no notes."""
    on_ms, len_ms, keys, hands, velocity = midi.notes_from(notes)
    if on_ms.size == 0:
        return None
    levels = pedal.velocities(on_ms, keys, hands, velocity, bar_ms, sound.velocity)
    on = on_ms / tempo
    length = len_ms / tempo
    bars = [bar / tempo for bar in bar_ms]
    end_ms = float(np.max(on + length))
    return Performance(
        on_ms=on,
        len_ms=length,
        keys=keys,
        levels=levels,
        events=pedal.pedal_events(on, keys, bars, end_ms, sound.pedal),
        lifts=pedal.lift_times(on, keys, bars),
        end_ms=end_ms,
    )


def build(
    notes: Notes,
    bar_ms: list[float],
    sound: setting.SoundSetting,
    tempo: float = 1.0,
    *,
    first_ms: float = chunks.FIRST_CUT_MS,
    step_ms: float = chunks.CHUNK_MS,
    warm_ms: int = chunks.WARM_MS,
) -> Layout:
    """The layout of the render of ``notes`` at ``tempo``: pieces cut at lifts of the pedal, and where each one lands."""
    tempo = clean_tempo(tempo)
    play_it = performance(notes, bar_ms, sound, tempo)
    if play_it is None:
        return Layout([], int(SILENCE_S * SAMPLE_RATE), sound, tempo, None, None)
    eq = effects.eq_fir(SAMPLE_RATE, sound.eq_db)
    room = room_ir(sound.room, SAMPLE_RATE)
    cuts = chunks.plan_cuts(play_it.lifts, play_it.end_ms, first_ms, step_ms)
    parts = chunks.split_at(
        play_it.on_ms,
        play_it.len_ms,
        play_it.keys,
        play_it.levels,
        play_it.events,
        cuts,
        play_it.lifts,
        warm_ms,
    )
    half = eq[1] if eq is not None else 0
    room_extra = len(room) - 1 if room is not None else 0
    fade = int(round(chunks.FADE_MS * SAMPLE_RATE / 1000.0))
    pieces: list[Piece] = []
    for part in parts:
        fade_in = fade if part.core_ms > 0 else 0
        start = part.core_offset(SAMPLE_RATE) - fade_in
        skip = start - part.offset(SAMPLE_RATE)
        if part.end_ms is not None:  # to the core of the next piece
            length = part.end_ms * SAMPLE_RATE // 1000 - start
        else:  # to the end of the sound
            stop_ms = part.start_ms + part.last_ms() + SFIZZ_TAIL_S * 1000.0
            length = int(round(stop_ms * SAMPLE_RATE / 1000.0)) - start
        lo = start - half
        eq_length = length + 2 * half - 1 if half else length
        pieces.append(
            Piece(
                part,
                start,
                skip,
                length,
                fade_in,
                fade if part.end_ms is not None else 0,
                lo,
                lo + eq_length + room_extra,
            )
        )
    total = max(piece.hi for piece in pieces)
    return Layout(pieces, total, sound, tempo, eq, room)


# ------------------------------------------------------------------------------------------------- playing


def _render_wav(*args: Any, **kwargs: Any) -> tuple[np.ndarray, int]:
    """The renderer (a function of its own: the tests put a fast fake piano in its place)."""
    return engine.render_wav(*args, **kwargs)


def play(piece: Piece) -> np.ndarray:
    """The dry audio of a piece from its core on: the renderer plays it, the warm-up before the core is dropped, and the
    audio is cut or padded with silence to its planned length and faded at its ends: float32 (n, 2)."""
    chunk = piece.chunk
    audio, rate = _render_wav(chunk.on_ms, chunk.len_ms, chunk.keys, chunk.velocities, chunk.pedal)
    if rate != SAMPLE_RATE:
        raise engine.EngineError(f"The renderer played at {rate} Hz, not {SAMPLE_RATE} Hz.")
    audio = audio[piece.skip : piece.skip + piece.length]
    out = np.zeros((piece.length, 2), dtype=np.float32)
    out[: len(audio)] = audio
    for count, rising in ((piece.fade_in, True), (piece.fade_out, False)):
        if count:
            ramp = (0.5 - 0.5 * np.cos(np.pi * (np.arange(count) + 0.5) / count)).astype(np.float32)
            if rising:
                out[:count] *= ramp[:, None]
            else:
                out[len(out) - count :] *= (1.0 - ramp)[:, None]
    return out


def contribute(
    layout: Layout, piece: Piece, audio: np.ndarray, wet: float | None
) -> tuple[np.ndarray, float | None]:
    """What a piece adds to the output, from its dry audio: ``(audio, wet level)``; the audio starts at ``piece.lo``.

    The level, the equalizer (the whole of its FIR, so it reaches back ``half`` samples before the piece), the room at
    the wet level ``wet`` (measured here when ``None``, on the piece's own samples, as :func:`effects.add_room` does on a
    whole piece) and the fixed gain of a piece. ``wet`` is ``None`` back when the setting has no room."""
    sound = layout.sound
    y = effects.gain(audio, sound.level_db)
    half = 0
    if layout.eq is not None:
        ir, half = layout.eq
        y = effects.convolve_long(y, ir)
    if layout.room is not None:
        wet_signal = effects.convolve_long(y, layout.room)
        if wet is None:
            dry = slice(half, half + piece.length)
            wet = effects.wet_scale(y[dry], wet_signal[dry], sound.room.wet_db)
        wet_signal *= np.float32(wet)
        wet_signal[: len(y)] += y
        y = wet_signal
    return effects.gain(y, effects.PIECE_GAIN_DB), wet


class Assembler:
    """The pieces added up into the segments, and each segment finished when it is final.

    :meth:`add` puts a finished piece into the windows of the segments it reaches; :meth:`finish` limits a segment (with its
    1024 samples of context on each side) and hands it to ``sink(index, audio)``. A segment that is in ``skip`` (made
    before) is not collected."""

    def __init__(
        self,
        layout: Layout,
        sink: Callable[[int, np.ndarray], None],
        skip: set[int] | None = None,
    ) -> None:
        self.layout = layout
        self.sink = sink
        self.skip = skip if skip is not None else set()
        self.windows: dict[int, np.ndarray] = {}
        self.finished: set[int] = set()

    def add(self, audio: np.ndarray, lo: int) -> None:
        """Add the output of one piece, starting at sample ``lo``, to every segment window it reaches."""
        hi = lo + len(audio)
        first = max(0, (lo - CONTEXT) // SEGMENT_SAMPLES)
        last = min(self.layout.count - 1, (hi + CONTEXT - 1) // SEGMENT_SAMPLES)
        for index in range(first, last + 1):
            if index in self.skip or index in self.finished:
                continue
            origin = index * SEGMENT_SAMPLES - CONTEXT
            start = max(lo, origin, 0)
            stop = min(hi, origin + SEGMENT_SAMPLES + 2 * CONTEXT, self.layout.total)
            if stop <= start:
                continue
            window = self.windows.get(index)
            if window is None:
                window = np.zeros((SEGMENT_SAMPLES + 2 * CONTEXT, 2), dtype=np.float32)
                self.windows[index] = window
            window[start - origin : stop - origin] += audio[start - lo : stop - lo]

    def finish(self, index: int) -> np.ndarray:
        """Limit segment ``index`` and give it to the sink; the audio (float32 (n, 2)) is also returned."""
        a, b = self.layout.bounds(index)
        origin = index * SEGMENT_SAMPLES - CONTEXT
        window = self.windows.pop(index, None)
        if window is None:
            window = np.zeros((SEGMENT_SAMPLES + 2 * CONTEXT, 2), dtype=np.float32)
        start, stop = max(0, origin), min(self.layout.total, b + CONTEXT)
        limited = effects.soft_limit(window[start - origin : stop - origin], SAMPLE_RATE)
        out = np.ascontiguousarray(limited[a - start : b - start])
        self.finished.add(index)
        self.sink(index, out)
        return out


# ---------------------------------------------------------------------------------------- the whole, in memory


def render_all(
    notes: Notes, bar_ms: list[float], sound: setting.SoundSetting, tempo: float = 1.0
) -> tuple[np.ndarray, int]:
    """The whole audio of ``notes`` at ``tempo`` as ``(float32 (n, 2), sample rate)``: every piece played (up to
    :data:`PARALLEL` renderer processes together), finished, added and limited, the segments joined."""
    layout = build(notes, bar_ms, sound, tempo)
    if not layout.pieces:
        return np.zeros((layout.total, 2), dtype=np.float32), SAMPLE_RATE
    out = np.zeros((layout.total, 2), dtype=np.float32)

    def sink(index: int, audio: np.ndarray) -> None:
        a, b = layout.bounds(index)
        out[a:b] = audio

    assembler = Assembler(layout, sink)
    done: set[int] = set()
    wet: float | None = None
    with ThreadPoolExecutor(max_workers=min(PARALLEL, len(layout.pieces))) as pool:
        played = pool.map(play, layout.pieces)
        for number, (piece, audio) in enumerate(zip(layout.pieces, played)):
            added, wet = contribute(layout, piece, audio, wet)
            assembler.add(added, piece.lo)
            done.add(number)
            for index in range(layout.count):
                if index not in assembler.finished and set(layout.deps(index)) <= done:
                    assembler.finish(index)
    for index in range(layout.count):
        if index not in assembler.finished:
            assembler.finish(index)
    return out, SAMPLE_RATE
