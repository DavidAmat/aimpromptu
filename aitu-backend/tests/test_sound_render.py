"""The piano sound of a piece (implementation 10, Phase 1.3): the cache key, the chain with a fake renderer, the
background renders and their states, the files kept, the routes that answer while a sound is made, and one end to end
test with the real renderer and samples (skipped when they are not there).

The other tests of the backend play a fast fake piano (``tests/sound_fakes.py``); the ones here that need the real
``render.render`` are marked ``real_sound``.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import sound_fakes
from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pdf_piece import piece, sound
from aitu_backend.pmn.notes import HAND_LEFT, HAND_RIGHT, Notes
from aitu_backend.sound import assets, chunks, effects, engine, midi, pedal, render, setting
from aitu_backend.main import create_app
from aitu_backend.storage import paths
from aitu_backend.transcription import split_cache
from test_pdf_piece import lineas_of, upload

DEFAULT = setting.DEFAULT


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(paths, "backend_root", lambda: tmp_path)
    paths.ensure_database_tree()
    split_cache.forget()
    return TestClient(create_app())


def some_notes(count: int = 6, shift: int = 0) -> Notes:
    """``count`` notes a quarter of a second apart, the right hand above the left."""
    ids = np.arange(count)
    return Notes(
        id=ids,
        key=40 + ids * 3 + shift,
        on_ms=ids * 250.0,
        len_ms=np.full(count, 400.0),
        hand=np.where(ids % 2 == 0, HAND_RIGHT, HAND_LEFT),
    )


# ----------------------------------------------------------------------------------------------- the key


def test_the_same_inputs_make_the_same_key() -> None:
    key = render.cache_key(some_notes(), [500.0, 1000.0], DEFAULT)
    assert key == render.cache_key(some_notes(), [500.0, 1000.0], DEFAULT)
    assert len(key) == 16 and int(key, 16) >= 0


def test_the_key_changes_with_the_notes_the_bar_lines_and_the_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = render.cache_key(some_notes(), [500.0, 1000.0], DEFAULT)
    other = {
        "a note moved": render.cache_key(some_notes(shift=1), [500.0, 1000.0], DEFAULT),
        "a bar line moved": render.cache_key(some_notes(), [500.0, 1040.0], DEFAULT),
        "a bar line more": render.cache_key(some_notes(), [500.0, 1000.0, 1500.0], DEFAULT),
        "no bar line": render.cache_key(some_notes(), [], DEFAULT),
        "another eq": render.cache_key(
            some_notes(), [500.0, 1000.0], setting.SoundSetting(eq_db=(0.0,) * 6 + (6.0,))
        ),
        "another room": render.cache_key(
            some_notes(),
            [500.0, 1000.0],
            setting.SoundSetting(eq_db=DEFAULT.eq_db, room=setting.RoomSetting(year=2008)),
        ),
    }
    monkeypatch.setattr(engine, "ENGINE_VERSION", "another-version")
    other["another engine"] = render.cache_key(some_notes(), [500.0, 1000.0], DEFAULT)
    assert base not in other.values() and len(set(other.values())) == len(other), other


def test_a_removed_note_is_not_in_the_key() -> None:
    notes = some_notes()
    gone = Notes(
        id=np.append(notes.id, 99),
        key=np.append(notes.key, 70),
        on_ms=np.append(notes.on_ms, 5000.0),
        len_ms=np.append(notes.len_ms, 300.0),
        hand=np.append(notes.hand, HAND_RIGHT),
        removed=np.append(notes.removed, True),
    )
    assert render.cache_key(gone, [], DEFAULT) == render.cache_key(notes, [], DEFAULT)


# ------------------------------------------------------------------------------- the chain, a fake renderer


@pytest.mark.real_sound
def test_the_chain_asks_the_renderer_for_the_notes_the_pedal_and_the_velocities(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[tuple] = []

    def fake_engine(on_ms, len_ms, midi_keys, velocities, pedal_events, out_dir=None):  # type: ignore[no-untyped-def]
        asked.append(
            (np.asarray(on_ms), np.asarray(midi_keys), np.asarray(velocities), pedal_events)
        )
        seconds = float(np.max(np.asarray(on_ms) + np.asarray(len_ms))) / 1000 + 0.5
        t = np.arange(int(seconds * engine.SAMPLE_RATE)) / engine.SAMPLE_RATE
        wave = 0.2 * np.sin(2 * np.pi * 220 * t).astype(np.float32)
        return np.stack([wave, wave], axis=1), engine.SAMPLE_RATE

    monkeypatch.setattr(engine, "render_wav", fake_engine)
    dry = setting.SoundSetting(eq_db=DEFAULT.eq_db, room=setting.RoomSetting(kind="none"))
    notes = some_notes()
    audio, sr = render.render(notes, [500.0, 1000.0], dry)
    assert sr == engine.SAMPLE_RATE and audio.dtype == np.float32 and audio.shape[1] == 2
    assert np.isfinite(audio).all() and float(np.abs(audio).max()) <= 10 ** (-1 / 20) + 1e-3
    on, keys, levels, events = asked[0]
    assert list(keys) == [int(k) + LOWEST_MIDI for k in notes.key] and set(levels) == {64}
    # the pedal is down at the start, up around each bar line, and up at the end of the last note
    assert events[0] == (0.0, 127) and [time for time, value in events if value == 0][:2] == [
        490.0,
        990.0,
    ]
    assert events[-1] == (1650.0, 0)
    # the room makes the sound longer by its tail
    roomy = setting.SoundSetting(eq_db=DEFAULT.eq_db, room=setting.RoomSetting(kind="synthetic"))
    assert len(render.render(notes, [500.0], roomy)[0]) > len(audio)


@pytest.mark.real_sound
def test_a_piece_with_no_notes_is_a_little_silence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "render_wav", lambda *a, **k: pytest.fail("no notes, no render"))
    audio, sr = render.render(Notes(id=[], key=[], on_ms=[], len_ms=[]), [], DEFAULT)
    assert sr == engine.SAMPLE_RATE and audio.shape == (int(0.5 * sr), 2) and not audio.any()


# ----------------------------------------------------------------------------------- the assets and the engine


def small_sound_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A sound folder with a few tiny files, and the manifest written for it in the temporary folder."""
    where = tmp_path / "sound"
    for name, text in {
        "accurate-salamander-6.3/48khz24bit/021_A0v01.flac": "a",
        "accurate-salamander-6.3/sfz_live/Accurate-SalamanderGrandPiano_flat.Recommended.sfz": "sfz",
        "rooms/maestro-2011.wav": "room",
        "reference-passages/index.json": "{}",
    }.items():
        (where / name).parent.mkdir(parents=True, exist_ok=True)
        (where / name).write_text(text)
    monkeypatch.setattr(assets, "MANIFEST", tmp_path / "assets.json")
    monkeypatch.setenv("AITU_SOUND_DIR", str(where))
    assert assets.write_manifest() == 4
    return where


def test_the_manifest_catches_a_missing_a_short_and_a_changed_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = small_sound_folder(tmp_path, monkeypatch)
    assert assets.check() == where and assets.sfz_path().is_file()
    assert assets.room_path(2011) == where / "rooms" / "maestro-2011.wav"
    assert assets.reference_dir() == where / "reference-passages"
    flac = where / "accurate-salamander-6.3/48khz24bit/021_A0v01.flac"
    flac.write_text("b")  # the same size, other content: only the SHA-256 sees it
    assert assets.check(hashes=False) == where
    with pytest.raises(assets.SoundAssetsError, match="content differs"):
        assets.check()
    flac.write_text("bb")
    with pytest.raises(assets.SoundAssetsError, match="size differs"):
        assets.check()
    flac.unlink()
    with pytest.raises(assets.SoundAssetsError, match="missing"):
        assets.check()
    monkeypatch.setenv("AITU_SOUND_DIR", str(tmp_path / "nowhere"))
    with pytest.raises(assets.SoundAssetsError, match="AITU_SOUND_DIR"):
        assets.check()
    assert not assets.available()


def test_the_real_manifest_lists_the_samples_the_rooms_and_the_passages() -> None:
    files = assets._listed()
    names = {entry["path"] for entry in files}
    assert assets.SFZ in names and "rooms/maestro-2011.wav" in names
    assert len(files) > 600 and all(len(entry["sha256"]) == 64 for entry in files)
    assert {f"rooms/maestro-{year}.wav" for year in setting.MAESTRO_YEARS} <= names


def test_the_engine_says_why_it_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    where = small_sound_folder(tmp_path, monkeypatch)
    fake = tmp_path / "sfizz_render"
    fake.write_text(
        "#!/bin/sh\necho 'Cannot set current thread scheduling parameters' >&2\n"
        "echo 'the sfz could not be parsed' >&2\nexit 3\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("AITU_SFIZZ_RENDER", str(fake))
    assert assets.available()
    notes = ([0.0], [500.0], [60], [64], [(0.0, 127), (500.0, 0)])
    with pytest.raises(engine.EngineError, match="exit 3") as failed:
        engine.render_wav(*notes, out_dir=tmp_path / "work")
    assert "could not be parsed" in str(failed.value) and "scheduling" not in str(failed.value)
    assert list((tmp_path / "work").iterdir()) == []  # the temporary files are gone
    monkeypatch.setenv("AITU_SFIZZ_RENDER", str(tmp_path / "missing"))
    with pytest.raises(engine.EngineError, match="not installed"):
        engine.render_wav(*notes)
    assert where.is_dir()


# ----------------------------------------------------------------------- the background worker and its states


def audio_job(gate: threading.Event | None = None, fail: bool = False):  # type: ignore[no-untyped-def]
    def job() -> tuple[np.ndarray, int]:
        if gate is not None:
            assert gate.wait(10)
        if fail:
            raise engine.EngineError("the piano is broken")
        return np.full((4410, 2), 0.1, dtype=np.float32), 44_100

    return job


def until(path: Path, job) -> str:  # type: ignore[no-untyped-def]
    for _ in range(500):
        found = render.ensure(path, job)
        if found != render.PREPARING:
            return found
        time.sleep(0.01)
    return found


def test_a_missing_file_is_preparing_and_then_ready(tmp_path: Path) -> None:
    path = tmp_path / "pdf" / "sound-aaaa.wav"
    gate = threading.Event()
    job = audio_job(gate)
    assert render.ensure(path, job) == render.PREPARING
    assert render.ensure(path, job) == render.PREPARING  # asked again: still the one render
    assert not path.exists()
    gate.set()
    assert until(path, job) == render.READY
    assert not path.with_name(path.name + ".tmp").exists()
    data, rate = sf.read(str(path))
    assert rate == 44_100 and data.shape == (4410, 2) and sf.info(str(path)).subtype == "PCM_16"
    assert (
        render.ensure(path, audio_job(fail=True)) == render.READY
    )  # a file there is never made again


def test_a_failed_render_stays_failed_until_it_is_asked_again(tmp_path: Path) -> None:
    path = tmp_path / "pdf" / "sound-bbbb.wav"
    assert until(path, audio_job(fail=True)) == render.FAILED
    assert "the piano is broken" in (render.failure(path) or "")
    assert render.ensure(path, audio_job()) == render.FAILED  # a state call does not start it again
    assert not path.exists()
    assert render.ensure(path, audio_job(), retry=True) == render.PREPARING
    assert until(path, audio_job()) == render.READY
    assert render.failure(path) is None


def test_make_now_waits_for_the_file_and_raises_the_failure(tmp_path: Path) -> None:
    path = tmp_path / "pdf" / "sound-cccc.wav"
    with pytest.raises(engine.EngineError, match="broken"):
        render.make_now(path, audio_job(fail=True))
    assert render.make_now(path, audio_job()) == path and path.is_file()


def test_a_folder_keeps_at_most_four_sound_files(tmp_path: Path) -> None:
    folder = tmp_path / "pdf"
    for number in range(7):
        render.make_now(folder / f"sound-{number:04d}.wav", audio_job())
        os.utime(folder / f"sound-{number:04d}.wav", (1_000 + number, 1_000 + number))
    names = sorted(p.name for p in folder.glob("sound-*"))
    assert len(names) == render.KEEP_FILES and names[-1] == "sound-0006.wav"
    # the file just made is kept even when it is the oldest of the folder
    old = folder / "sound-0099.wav"
    render.make_now(old, audio_job())
    os.utime(old, (1, 1))
    render.make_now(folder / "sound-0100.wav", audio_job())
    assert (folder / "sound-0100.wav").is_file() and len(list(folder.glob("sound-*.wav"))) <= 4


def test_a_piece_file_is_flac_and_the_prune_covers_both_formats(tmp_path: Path) -> None:
    folder = tmp_path / "pdf"
    flac = render.make_now(folder / "sound-aaaa.flac", audio_job())
    assert flac.read_bytes()[:4] == b"fLaC"
    info = sf.info(str(flac))
    assert (info.format, info.subtype, info.samplerate, info.channels) == (
        "FLAC",
        "PCM_16",
        44_100,
        2,
    )
    assert render.PIECE_SUFFIX == ".flac" and render.PIECE_MEDIA_TYPE == "audio/flac"
    old = folder / "sound-0001.wav"  # a file of the older format
    render.make_now(old, audio_job())
    assert sf.info(str(old)).format == "WAV"
    os.utime(old, (1, 1))
    os.utime(flac, (2, 2))
    for number in range(2, 8):
        render.make_now(folder / f"sound-{number:04d}.flac", audio_job())
        os.utime(folder / f"sound-{number:04d}.flac", (1_000 + number, 1_000 + number))
    names = sorted(p.name for p in folder.glob("sound-*"))
    assert len(names) == render.KEEP_FILES and "sound-0001.wav" not in names
    assert "sound-aaaa.flac" not in names and names[-1] == "sound-0007.flac"


# ------------------------------------------------------------------------------------------- the facade, the routes


def a_part_with_notes(client: TestClient) -> str:
    part = upload(client)["partId"]
    piece.write(part, lineas_of("bars"), pages=[1], sound_too=False)
    return part


def test_a_pdf_piece_answers_202_while_its_sound_is_made(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    part = a_part_with_notes(client)
    gate = threading.Event()

    def slow(notes, bar_ms, chosen):  # type: ignore[no-untyped-def]
        assert gate.wait(10)
        return sound_fakes.fake_render(notes, bar_ms, chosen)

    monkeypatch.setattr(render, "render", slow)
    key = sound.key(part)
    assert key and sound.file_if_ready(part) is None  # asking starts the render
    answer = client.get(f"/audio/{part}/file")
    assert answer.status_code == 202 and answer.headers["retry-after"] == "1"
    assert answer.json() == {"state": "preparing", "key": key}
    assert client.get(f"/audio/{part}/sound-state").json() == {"state": "preparing", "key": key}
    assert client.get(f"/sheet/{part}", params={"width": 120}).json()["soundState"] == "preparing"
    gate.set()
    render.wait_idle()
    assert client.get(f"/audio/{part}/sound-state").json() == {"state": "ready", "key": key}
    assert client.get(f"/audio/{part}/file").status_code == 200
    assert sound.state(part) == "ready" and sound.file_if_ready(part) == sound.wav_for(part)


def test_a_failed_render_is_said_and_asked_again_by_the_file_route(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    part = a_part_with_notes(client)
    monkeypatch.setattr(
        render, "render", lambda *a: (_ for _ in ()).throw(engine.EngineError("no piano"))
    )
    assert sound.state(part) == "preparing"
    render.wait_idle()
    answer = client.get(f"/audio/{part}/sound-state").json()
    assert answer["state"] == "failed" and "no piano" in answer["error"] and answer["key"]
    assert client.get(f"/sheet/{part}", params={"width": 120}).json()["soundState"] == "failed"
    monkeypatch.setattr(render, "render", sound_fakes.fake_render)
    assert client.get(f"/audio/{part}/file").status_code == 202  # the request starts it again
    render.wait_idle()
    assert client.get(f"/audio/{part}/file").status_code == 200


def test_the_state_route_is_404_where_no_sound_plays(client: TestClient) -> None:
    from aitu_backend.audio import store as audio_store

    song = audio_store.create("Song", audio_store.AudioSource.UPLOAD, "wav").uuid
    assert client.get(f"/audio/{song}/sound-state").status_code == 404
    empty = upload(client)["partId"]  # a PDF piece not read yet: no notes
    assert client.get(f"/audio/{empty}/sound-state").status_code == 404
    assert client.get(f"/audio/{empty}/file").status_code == 404
    assert sound.state(empty) == "none" and sound.file_if_ready(empty) is None
    assert client.get("/audio/nonexistent/sound-state").status_code == 404


def test_the_sound_key_holds_the_bar_lines_and_the_setting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aitu_backend.part_sheet import store as sheet_store
    from aitu_backend.sound import store

    part = a_part_with_notes(client)
    key = sound.key(part)
    assert key == sound.key(part)
    stored = sheet_store.load(part)
    assert "bar" in stored.text  # the print has bar lines: they are the pedal lifts
    sound.status_of(part)
    render.wait_idle()
    assert sound_fakes.calls[-1]["bar_ms"] and sound_fakes.calls[-1]["bar_ms"] == sorted(
        sound_fakes.calls[-1]["bar_ms"]
    )
    monkeypatch.setattr(store, "setting_for_current_user", lambda: setting.PRESETS["maestro-2008"])
    assert sound.key(part) != key


# ------------------------------------------------------------------------- the real renderer, end to end


def loudness_and_peak(audio: np.ndarray, sr: int) -> tuple[float, float]:
    peak = 20 * np.log10(float(np.abs(audio).max()))
    return effects.loudness_lufs(audio, sr), peak


@pytest.mark.real_sound
@pytest.mark.skipif(
    not assets.available(), reason="no sfizz_render or piano samples (AITU_SOUND_DIR)"
)
def test_a_two_hand_score_renders_with_the_real_piano() -> None:
    """About 6 s of music in two hands with two bar lines: stereo 44.1 kHz, as long as the notes, no NaN, the peak
    under -1 dBFS and the loudness at -18 LUFS within 1 LU."""
    started = time.monotonic()
    assets.check()
    checked = time.monotonic() - started
    right = [
        72,
        74,
        76,
        77,
        79,
        77,
        76,
        74,
        72,
        71,
        72,
        74,
    ]  # a run of the right hand, 0.45 s apart
    left = [48, 55, 52, 55, 48, 55, 52, 55]  # a broken chord of the left hand, 0.7 s apart
    key = [k - LOWEST_MIDI for k in right + left]
    on = [i * 450.0 for i in range(len(right))] + [i * 700.0 for i in range(len(left))]
    length = [600.0] * len(right) + [900.0] * len(left)
    hand = [HAND_RIGHT] * len(right) + [HAND_LEFT] * len(left)
    notes = Notes(id=np.arange(len(key)), key=key, on_ms=on, len_ms=length, hand=hand)
    end_ms = max(o + n for o, n in zip(on, length))
    assert 5000 < end_ms < 7000
    started = time.monotonic()
    audio, sr = render.render(notes, [2000.0, 4000.0], DEFAULT)
    seconds = time.monotonic() - started
    assert sr == 44_100 and audio.ndim == 2 and audio.shape[1] == 2 and audio.dtype == np.float32
    assert len(audio) / sr >= end_ms / 1000
    assert np.isfinite(audio).all()
    lufs, peak = loudness_and_peak(audio, sr)
    assert peak <= -1.0 + 1e-6 and abs(lufs + 18.0) <= 1.0, (lufs, peak)
    print(  # noqa: T201 - the numbers of the report
        f"real piano: check {checked:.2f} s, render {seconds:.2f} s for {len(audio) / sr:.1f} s of audio, "
        f"{lufs:.2f} LUFS, peak {peak:.2f} dBFS"
    )


# ------------------------------------------------------------------- a long piece in pieces, side by side


def long_performance(seconds: float = 200.0, bar_s: float = 2.0003):
    """Notes every 0.25 s on a few keys (some of them the same key a moment apart), long ones too, with bar lines every
    ``bar_s`` seconds (not on the 10 ms grid) and the pedal of the setting: the arguments of the renderer.
    """
    count = int(seconds / 0.25)
    on = np.arange(count) * 250.0
    keys = 48 + (np.arange(count) * 7) % 5 * 3  # five keys, so a key comes back every 1.25 s
    length = np.where(np.arange(count) % 9 == 0, 4300.0, 400.0)
    levels = np.full(count, 64)
    bars = [float(b) for b in np.arange(1, int(seconds / bar_s)) * bar_s * 1000.0]
    end = float(np.max(on + length))
    events = pedal.pedal_events(on, keys, bars, end, DEFAULT.pedal)
    return on, length, keys, levels, events, bars, end


def test_a_long_piece_is_cut_at_bar_lines_and_every_note_is_in_one_piece() -> None:
    on, length, keys, levels, events, bars, _end = long_performance()
    pieces = chunks.split(on, length, keys, levels, events, bars, 4)
    assert len(pieces) == 4 and pieces[0].start_ms == 0
    starts = [p.start_ms for p in pieces]
    assert starts == sorted(set(starts)) and all(s % chunks.GRID_MS == 0 for s in starts)
    # every cut is the bar line nearest to a quarter of the piece (on the grid): the pieces are about as long
    grid = {round(b / chunks.GRID_MS) * chunks.GRID_MS for b in bars}
    assert all(s in grid for s in starts[1:])
    # a note in the piece that holds its onset, counted from the start of the piece; none twice, none lost
    want, got = midi.note_spans(on, length, keys), []
    for one, stop in zip(pieces, [*starts[1:], None]):
        assert (one.on_ms >= 0).all() and (stop is None or (one.on_ms < stop - one.start_ms).all())
        got += list(zip((one.on_ms + one.start_ms).astype(int), one.keys))
    assert sorted(got) == sorted(zip(want[0][want[2]], keys[want[2]]))
    # a note ends where it ends in the whole, also when the next note of its key is in the next piece
    ends = sorted(
        int(one.on_ms[i] + one.start_ms + one.len_ms[i])
        for one in pieces
        for i in range(len(one.on_ms))
    )
    assert ends == sorted(int(e) for e in want[1][want[2]])


def test_the_pedal_of_a_piece_starts_with_its_state_and_ends_after_its_last_note() -> None:
    on, length, keys, levels, events, bars, _end = long_performance()
    pieces = chunks.split(on, length, keys, levels, events, bars, 4)
    whole = [(int(round(t)), v) for t, v in events]
    for one in pieces:
        t0 = one.start_ms
        first_time, first_value = one.pedal[0]
        assert first_time == 0.0
        assert (
            first_value == [v for t, v in whole if t <= t0][-1]
        )  # the state of the pedal at the cut
        # the other events are events of the whole, moved by the start of the piece, in order
        later = [(int(t) + t0, v) for t, v in one.pedal[1:]]
        assert later == sorted(later)
        assert all(e in whole for e in later)
        # every note is let go of (the last event is a lift) and the pedal is that of the whole for a while after
        last_off = max(int(one.on_ms[i] + one.len_ms[i]) for i in range(len(one.on_ms))) + t0
        assert one.pedal[-1][1] == 0
        expected = [e for e in whole if t0 < e[0] <= last_off + chunks.PEDAL_TAIL_MS]
        assert later[: len(expected)] == expected


def test_a_piece_starts_on_a_whole_number_of_samples_and_pieces_add_up() -> None:
    on, length, keys, levels, events, bars, _end = long_performance()
    pieces = chunks.split(on, length, keys, levels, events, bars, 4)
    for one in pieces:
        assert one.offset(44_100) == one.start_ms * 441 // 10  # 44.1 samples a millisecond, exactly
    parts = [(3, np.ones((5, 2), np.float32)), (6, np.full((4, 2), 2.0, np.float32))]
    out = chunks.mix(parts)
    assert out.shape == (10, 2) and out.dtype == np.float32
    assert out[:, 0].tolist() == [0, 0, 0, 1, 1, 1, 3, 3, 2, 2]


def test_how_many_pieces_and_where_the_cuts_are() -> None:
    assert [chunks.count_for(s * 1000.0) for s in (0, 30, 60, 61, 125, 190, 12 * 60, 3600)] == [
        1,
        1,
        1,
        2,
        3,
        4,
        4,
        4,
    ]
    assert chunks.cut_points([], 100_000.0, 4) == []  # no bar lines: no cut
    assert chunks.cut_points([1000.0, 50_000.0, 52_000.0, 99_000.0], 100_000.0, 2) == [50_000]
    assert chunks.cut_points([1000.0, 2000.0], 100_000.0, 4) == [
        2000
    ]  # the same bar line twice is one cut
    assert chunks.cut_points([1000.0], 100_000.0, 1) == []


class CountingEngine:
    """A fake renderer: a burst at each note, a tone that goes on until the note ends, so the pieces added up must be
    the whole. It counts how many calls run together."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, list]] = []
        self.running = 0
        self.most_running = 0
        self._lock = threading.Lock()

    def __call__(self, on_ms, len_ms, keys, velocities, events, out_dir=None):
        with self._lock:
            self.running += 1
            self.most_running = max(self.most_running, self.running)
            self.calls.append((len(on_ms), list(events)))
        try:
            time.sleep(0.02)
            on = np.asarray(on_ms, dtype=np.float64)
            ends = on + np.asarray(len_ms, dtype=np.float64)
            out = np.zeros((int(np.max(ends) * 44.1) + 4410, 2), dtype=np.float32)
            for start, end, key in zip(on, ends, keys):
                a, b = int(round(start * 44.1)), int(round(end * 44.1))
                out[a:b, 0] += 0.001 * (int(key) % 12 + 1)
                out[a : a + 20, 1] += 0.01
            return out, 44_100
        finally:
            with self._lock:
                self.running -= 1


def test_the_pieces_are_played_together_and_added_into_the_sound_of_the_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    on, length, keys, levels, events, bars, end = long_performance(200.0)
    fake = CountingEngine()
    monkeypatch.setattr(engine, "render_wav", fake)
    mixed, sr = render._dry_audio(on, length, keys, levels, events, bars, end)
    assert sr == 44_100 and len(fake.calls) == 4 and 2 <= fake.most_running <= chunks.MAX_CHUNKS
    assert sum(n for n, _ in fake.calls) == len(on)  # every note was played once
    whole = CountingEngine()
    monkeypatch.setattr(engine, "render_wav", whole)
    # the whole in one call: the same notes (those that the MIDI keeps), with the same ends
    starts, ends, kept = midi.note_spans(on, length, keys)
    single, _ = whole(
        starts[kept].astype(float), (ends - starts)[kept].astype(float), keys[kept], levels, events
    )
    n = min(len(single), len(mixed))
    assert abs(len(single) - len(mixed)) <= 4410 + 1
    assert np.allclose(mixed[:n], single[:n], atol=1e-6)


def test_a_short_piece_or_one_with_no_bar_lines_is_one_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    on, length, keys, levels, events, bars, end = long_performance(40.0)
    fake = CountingEngine()
    monkeypatch.setattr(engine, "render_wav", fake)
    render._dry_audio(on, length, keys, levels, events, bars, end)
    assert len(fake.calls) == 1 and fake.calls[0][0] == len(
        on
    )  # under a minute: the arguments as they come
    on, length, keys, levels, events, _bars, end = long_performance(200.0)
    fake.calls.clear()
    render._dry_audio(on, length, keys, levels, events, [], end)  # long, but no bar line to cut at
    assert len(fake.calls) == 1 and fake.calls[0][0] == len(on)


def test_a_failed_piece_fails_the_render(monkeypatch: pytest.MonkeyPatch) -> None:
    on, length, keys, levels, events, bars, end = long_performance(200.0)

    def broken(*args, **kwargs):
        raise engine.EngineError("a piece failed")

    monkeypatch.setattr(engine, "render_wav", broken)
    with pytest.raises(engine.EngineError, match="a piece failed"):
        render._dry_audio(on, length, keys, levels, events, bars, end)
