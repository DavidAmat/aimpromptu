"""The sound setting, the pedal and loudness rules, and the MIDI writer."""

from __future__ import annotations

from pathlib import Path

import mido
import numpy as np
import pytest
from pydantic import ValidationError

from aitu_backend.pmn.notes import Notes
from aitu_backend.sound.midi import BIAS_TICKS, TICKS_PER_MS, note_spans, notes_from, write_midi
from aitu_backend.sound.pedal import bar_times_ms, pedal_events, velocities
from aitu_backend.sound.setting import (
    DEFAULT,
    MAESTRO_YEARS,
    PRESETS,
    PedalSetting,
    RoomSetting,
    SoundSetting,
    VelocitySetting,
    canonical_json,
    setting_hash,
)

PEDAL = PedalSetting()


# ---------------------------------------------------------------- setting


def test_default_values() -> None:
    assert DEFAULT.version == 1
    assert DEFAULT.preset == "maestro-hall"
    assert DEFAULT.eq_db == (-5.0, -3.0, 1.5, 0.0, 1.0, 1.5, 5.0)
    assert DEFAULT.room.kind == "maestro" and DEFAULT.room.year == 2011
    assert DEFAULT.room.wet_db == -18 and DEFAULT.room.rt60_s == 1.25
    assert (DEFAULT.pedal.on, DEFAULT.pedal.up_before_ms, DEFAULT.pedal.down_after_ms) == (
        True,
        10,
        80,
    )
    assert DEFAULT.pedal.depth == 127
    assert (DEFAULT.velocity.base, DEFAULT.velocity.top_accent) == (64, 0)
    assert SoundSetting().eq_db == (0.0,) * 7


@pytest.mark.parametrize(
    "data",
    [
        {"level_db": 13},
        {"eq_db": [0.0] * 6},
        {"eq_db": [0.0] * 8},
        {"eq_db": [10.0] + [0.0] * 6},
        {"room": {"wet_db": -5}},
        {"room": {"rt60_s": 3.5}},
        {"room": {"year": 2010}},
        {"room": {"kind": "cave"}},
        {"room": {"brightness": 1.5}},
        {"room": {"predelay_ms": 60}},
        {"pedal": {"depth": 0}},
        {"pedal": {"down_after_ms": 301}},
        {"pedal": {"up_before_ms": -1}},
        {"velocity": {"base": 19}},
        {"velocity": {"base": 111}},
        {"velocity": {"bar_accent": 21}},
        {"version": 2},
        {"unknown": 1},
    ],
)
def test_out_of_range_is_rejected(data: dict) -> None:
    with pytest.raises(ValidationError):
        SoundSetting.model_validate(data)


def test_models_are_frozen() -> None:
    with pytest.raises(ValidationError):
        DEFAULT.level_db = 3.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        DEFAULT.pedal.on = False  # type: ignore[misc]


def test_presets() -> None:
    assert len(PRESETS) == 12
    assert PRESETS["maestro-hall"] == DEFAULT
    assert PRESETS["dry"].room.kind == "none" and PRESETS["dry"].eq_db == (0.0,) * 7
    for year in MAESTRO_YEARS:
        preset = PRESETS[f"maestro-{year}"]
        assert preset.room.year == year and preset.eq_db == DEFAULT.eq_db
    assert len({setting_hash(p) for p in PRESETS.values()}) == 12


def test_json_round_trip() -> None:
    again = SoundSetting.model_validate_json(DEFAULT.model_dump_json())
    assert again == DEFAULT
    assert SoundSetting.model_validate({"room": {"year": 2018}}).room.year == 2018


def test_hash_is_stable_across_float_noise_and_changes_with_a_change() -> None:
    a = SoundSetting(level_db=1.0, room=RoomSetting(rt60_s=1.5))
    b = SoundSetting(level_db=1.0000001, room=RoomSetting(rt60_s=1.5000004))
    assert canonical_json(a) == canonical_json(b)
    assert setting_hash(a) == setting_hash(b)
    assert len(setting_hash(a)) == 16
    assert setting_hash(a) != setting_hash(SoundSetting(level_db=1.5))
    assert setting_hash(a) != setting_hash(SoundSetting(level_db=1.0, pedal=PedalSetting(on=False)))
    text = canonical_json(DEFAULT)
    assert " " not in text and text.index('"eq_db"') < text.index('"version"')


# ---------------------------------------------------------------- bar times


def test_bar_times_ms() -> None:
    lines = [(100, "single"), (0, "single"), (50, "double"), (100, "double"), (-3, "single")]
    assert bar_times_ms(lines, 40.0) == [2000.0, 4000.0]
    assert bar_times_ms([], 40.0) == []


# ---------------------------------------------------------------- pedal


def _ev(bars: list[float], end: float, pedal: PedalSetting = PEDAL) -> list[tuple[float, int]]:
    return pedal_events([0.0], [40], bars, end, pedal)


def test_pedal_at_bar_lines_exact_times() -> None:
    assert _ev([1000.0, 2000.0], 3000.0) == [
        (0.0, 127),
        (990.0, 0),
        (1080.0, 127),
        (1990.0, 0),
        (2080.0, 127),
        (3000.0, 0),
    ]


def test_close_bar_lines_merge() -> None:
    # 1000 -> up 990..down 1080; 1050 -> up 1040 <= 1080: merged to 990..1130
    assert _ev([1000.0, 1050.0], 3000.0) == [
        (0.0, 127),
        (990.0, 0),
        (1130.0, 127),
        (3000.0, 0),
    ]
    # exactly touching spans merge too (up == previous down)
    assert _ev([1000.0, 1090.0], 3000.0)[1:3] == [(990.0, 0), (1170.0, 127)]


def test_bar_at_the_start_does_not_lift_before_zero() -> None:
    events = _ev([5.0], 1000.0)
    assert events[0] == (0.0, 127)
    assert all(time >= 0 for time, _ in events)
    assert events == sorted(events, key=lambda e: e[0])


def test_bar_lines_after_the_end_are_ignored() -> None:
    assert _ev([1000.0, 5000.0], 3000.0) == [(0.0, 127), (990.0, 0), (1080.0, 127), (3000.0, 0)]
    # a bar exactly at the end does not lift either
    assert _ev([3000.0], 3000.0) == [(0.0, 127), (3000.0, 0)]


def test_a_down_after_the_end_is_dropped() -> None:
    events = _ev([2950.0], 3000.0)
    assert events == [(0.0, 127), (2940.0, 0), (3000.0, 0)]
    assert max(time for time, _ in events) == 3000.0


def test_pedal_end_up_and_depth() -> None:
    events = _ev([], 500.0, PedalSetting(depth=90))
    assert events == [(0.0, 90), (500.0, 0)]


def test_pedal_off() -> None:
    assert _ev([1000.0], 3000.0, PedalSetting(on=False)) == [(0.0, 0)]


def test_custom_timing() -> None:
    events = _ev([1000.0], 3000.0, PedalSetting(up_before_ms=0, down_after_ms=300))
    assert events[1:3] == [(1000.0, 0), (1300.0, 127)]


def _bass_case(chords: list[tuple[float, list[int]]]) -> list[tuple[float, int]]:
    onsets = [t for t, ks in chords for _ in ks]
    keys = [k for _, ks in chords for k in ks]
    return pedal_events(onsets, keys, [], chords[-1][0] + 500.0, PEDAL)


def test_no_bar_lines_lifts_at_bass_change() -> None:
    events = _bass_case([(0.0, [10, 40]), (1500.0, [12, 40]), (3000.0, [12, 44]), (4500.0, [8])])
    assert events == [
        (0.0, 127),
        (1490.0, 0),
        (1580.0, 127),
        (4490.0, 0),
        (4580.0, 127),
        (5000.0, 0),
    ]


def test_no_bar_lines_first_chord_never_lifts_and_chord_is_grouped() -> None:
    # onsets within 20 ms are one chord, so 10 ms later low key does not make a new bass change
    events = pedal_events([0.0, 10.0, 1500.0], [30, 5, 30], [], 2000.0, PEDAL)
    # chord 1 bass is 5; chord 2 bass is 30 -> lift at 1500
    assert events == [(0.0, 127), (1490.0, 0), (1580.0, 127), (2000.0, 0)]
    assert pedal_events([0.0], [30], [], 1000.0, PEDAL) == [(0.0, 127), (1000.0, 0)]


def test_no_bar_lines_at_most_one_lift_per_second() -> None:
    chords = [(i * 400.0, [10 + i]) for i in range(8)]
    events = _bass_case(chords)
    lifts = [time for time, value in events if value == 0 and 0 < time < events[-1][0]]
    # bass changes every 400 ms; lifts (onset times) at 400, 1600 (>=1000 later), 2800
    assert [t + 10 for t in lifts] == [400.0, 1600.0, 2800.0]
    assert all(b - a >= 1000 for a, b in zip(lifts, lifts[1:]))


def test_no_bar_lines_and_no_notes() -> None:
    assert pedal_events([], [], [], 0.0, PEDAL) == [(0.0, 127), (0.0, 0)]


# ---------------------------------------------------------------- velocities


def _vel(onsets, keys, hands, vin, bars, v) -> list[int]:
    return velocities(onsets, keys, hands, vin, bars, v).tolist()


def test_velocity_base_and_offsets() -> None:
    v = VelocitySetting(base=70)
    out = velocities([0, 100, 200], [1, 2, 3], [0, 0, 0], [64, 74, 54], [], v)
    assert out.dtype == np.uint8
    assert out.tolist() == [70, 80, 60]


def test_top_accent_only_on_highest_right_hand_note_of_a_chord() -> None:
    v = VelocitySetting(top_accent=10)
    onsets = [0, 5, 10, 15, 500, 505]
    keys = [60, 72, 80, 40, 50, 55]
    hands = [1, 1, 2, 2, 2, 2]  # chord 1: right 60 and 72, left 80 and 40; chord 2: all left
    assert _vel(onsets, keys, hands, [64] * 6, [], v) == [64, 74, 64, 64, 64, 64]
    # input not sorted by onset gives the same answer per note
    out = _vel([500, 0, 10, 5], [55, 60, 70, 72], [1, 1, 1, 1], [64] * 4, [], v)
    assert out == [74, 64, 64, 74]


def test_bar_accent() -> None:
    v = VelocitySetting(bar_accent=8)
    onsets = [0, 990, 1000, 1020, 1021, 2500]
    out = _vel(onsets, [1] * 6, [0] * 6, [64] * 6, [1000.0, 2000.0], v)
    # 990 is before the bar time; 1000 and 1020 are at and 20 ms after; 1021 is too late
    assert out == [64, 64, 72, 72, 64, 64]


def test_velocity_clipping_and_no_accent_when_zero() -> None:
    v = VelocitySetting(base=110, top_accent=20, bar_accent=20)
    out = _vel([0, 100], [60, 50], [1, 0], [127, 1], [0.0 + 100.0], v)
    assert out[0] == 127 and out[1] == 110 - 63 + 20
    low = velocities([0], [1], [0], [1], [], VelocitySetting(base=20))
    assert low.tolist() == [1]
    assert velocities([], [], [], [], [], VelocitySetting()).size == 0


# ---------------------------------------------------------------- midi


def _read(path: Path) -> list[tuple[int, mido.Message]]:
    midi = mido.MidiFile(str(path))
    assert midi.type == 0 and len(midi.tracks) == 1
    assert midi.ticks_per_beat == 500 * TICKS_PER_MS  # one tick is 1/20 ms
    tempo = [m.tempo for m in midi.tracks[0] if m.type == "set_tempo"]
    assert tempo == [500_000]
    assert midi.tracks[0][-1].type == "end_of_track"
    out, tick = [], 0
    for message in midi.tracks[0]:
        tick += message.time
        if not message.is_meta:
            # every event is BIAS_TICKS after its whole millisecond: never on a sample boundary
            assert tick % TICKS_PER_MS == BIAS_TICKS
            out.append((tick // TICKS_PER_MS, message))
    return out


def test_write_midi_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "a.mid"
    pedal = [(0.0, 127), (990.0, 0), (1080.0, 127), (2000.0, 0)]
    write_midi(path, [100.0, 500.4, 1500.6], [300.0, 10.0, 400.0], [60, 64, 67], [64, 90, 1], pedal)
    events = _read(path)
    first = [(t, m.control, m.value) for t, m in events[:4] if m.type == "control_change"]
    assert first == [(0, 20, 127), (0, 21, 127), (0, 22, 127), (0, 23, 127)]
    cc64 = [(t, m.value) for t, m in events if m.type == "control_change" and m.control == 64]
    assert cc64 == [(0, 127), (990, 0), (1080, 127), (2000, 0)]
    notes = [(t, m.type, m.note, m.velocity) for t, m in events if m.type.startswith("note")]
    assert notes == [
        (100, "note_on", 60, 64),
        (400, "note_off", 60, 0),
        (500, "note_on", 64, 90),
        (520, "note_off", 64, 0),  # 10 ms long becomes the 20 ms minimum
        (1501, "note_on", 67, 1),
        (1901, "note_off", 67, 0),
    ]


def test_write_midi_same_key_overlap(tmp_path: Path) -> None:
    path = tmp_path / "b.mid"
    write_midi(path, [0.0, 200.0, 200.0], [1000.0, 1000.0, 100.0], [60, 60, 62], [50, 60, 70], [])
    events = [(t, m.type, m.note) for t, m in _read(path) if m.type.startswith("note")]
    assert events == [
        (0, "note_on", 60),
        (199, "note_off", 60),
        (200, "note_on", 60),
        (200, "note_on", 62),
        (300, "note_off", 62),
        (1200, "note_off", 60),
    ]


def test_write_midi_order_at_the_same_tick(tmp_path: Path) -> None:
    path = tmp_path / "c.mid"
    # key 60 ends at tick 100 exactly where key 62 starts, and the pedal changes at 100 too
    write_midi(path, [0.0, 100.0], [100.0, 100.0], [60, 62], [64, 64], [(100.0, 0)])
    at_100 = [m.type for t, m in _read(path) if t == 100]
    assert at_100 == ["control_change", "note_off", "note_on"]


def test_write_midi_same_millisecond_same_key_keeps_the_later(tmp_path: Path) -> None:
    path = tmp_path / "d.mid"
    write_midi(path, [10.2, 9.8], [100.0, 100.0], [60, 60], [40, 50], [])
    notes = [
        (t, m.type, getattr(m, "velocity", None)) for t, m in _read(path) if m.type[:4] == "note"
    ]
    assert [n[1] for n in notes] == ["note_on", "note_off"]


def test_write_midi_empty(tmp_path: Path) -> None:
    path = tmp_path / "e.mid"
    write_midi(path, [], [], [], [], [(0.0, 0)])
    assert len(_read(path)) == 5


def test_notes_from() -> None:
    notes = Notes(
        id=[1, 2, 3, 4],
        key=[39, 0, 87, 10],
        on_ms=[500.0, 100.0, 100.0, 300.0],
        len_ms=[50.0, 60.0, 70.0, 80.0],
        hand=[1, 2, 0, 1],
        velocity=[64, 70, 80, 90],
        removed=[False, False, False, True],
    )
    on, length, midi, hand, vel = notes_from(notes)
    assert on.tolist() == [100.0, 100.0, 500.0]
    assert length.tolist() == [60.0, 70.0, 50.0]
    assert midi.tolist() == [21, 108, 60]
    assert hand.tolist() == [2, 0, 1]
    assert vel.tolist() == [70, 80, 64]


def test_note_spans_match_the_midi_notes(tmp_path: Path) -> None:
    """``note_spans`` is the rule that ``write_midi`` uses: a short note is 20 ms, a note ends 1 ms before the next
    one of its key, and a note that has no room left is not kept."""
    on, length, keys = (
        [0.0, 200.0, 200.0, 500.0, 500.0],
        [1000.0, 1000.0, 5.0, 90.0, 90.0],
        [60, 60, 62, 64, 64],
    )
    starts, ends, kept = note_spans(on, length, keys)
    assert starts.tolist() == [0, 200, 200, 500, 500]
    assert ends.tolist() == [199, 1200, 220, 499, 590]
    assert kept.tolist() == [
        True,
        True,
        True,
        False,
        True,
    ]  # the first of two on key 64 in one millisecond is lost
    path = tmp_path / "s.mid"
    write_midi(path, on, length, keys, [64] * 5, [])
    notes = sorted((t, m.type, m.note) for t, m in _read(path) if m.type == "note_on")
    assert [(t, k) for t, _, k in notes] == [(0, 60), (200, 60), (200, 62), (500, 64)]
