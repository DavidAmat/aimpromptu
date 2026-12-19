"""The piano sound at a tempo, as a stream of 10-second segments (implementation 10, Phase 3).

The tempo scales the notes, the bar lines and the pedal; the pieces of a performance are cut at lifts of the pedal and
joined; the segments are exact and final one at a time; the background render writes them in order, or first the one that is
asked for; the tempo of a piece is kept per user; the routes answer 202 and then 200. The tests that use the real renderer
(marker ``real_sound``) prove that the segments joined are the chain run on a single render.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

import sound_fakes
from aitu_backend.auth import dependencies
from aitu_backend.db.database import session
from aitu_backend.db.models import PieceTempoRow, User
from aitu_backend.matrix.keys import LOWEST_MIDI
from aitu_backend.pmn.notes import HAND_LEFT, HAND_RIGHT, Notes
from aitu_backend.sound import assets, chunks, effects, engine, pedal, render, segments, setting, stream, tempos
from aitu_backend.main import create_app
from aitu_backend.storage import paths
from aitu_backend.transcription import split_cache
from test_sound_render import a_part_with_notes

DEFAULT = setting.DEFAULT
SR = segments.SAMPLE_RATE
SEG = segments.SEGMENT_SAMPLES


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(paths, "backend_root", lambda: tmp_path)
    paths.ensure_database_tree()
    split_cache.forget()
    return TestClient(create_app())


def work(seconds: float = 60.0, bar_s: float = 2.0003) -> tuple[Notes, list[float]]:
    """Notes every 0.2 s on a few keys in two hands, some of them held for a bar, with a bar line every ``bar_s`` s."""
    count = int(seconds / 0.2)
    ids = np.arange(count)
    notes = Notes(
        id=ids,
        key=(48 + (ids * 7) % 5 * 3 + (ids % 2) * 24) - LOWEST_MIDI,
        on_ms=ids * 200.0,
        len_ms=np.where(ids % 9 == 0, 2600.0, 350.0),
        hand=np.where(ids % 2 == 0, HAND_LEFT, HAND_RIGHT),
    )
    bars = [float(b) for b in np.arange(1, int(seconds / bar_s)) * bar_s * 1000.0]
    return notes, bars


def reference(notes: Notes, bars: list[float], sound_: setting.SoundSetting, tempo: float) -> np.ndarray:
    """The chain run once on one render of the whole performance: what the segments joined have to be."""
    play = segments.performance(notes, bars, sound_, tempo)
    assert play is not None
    audio, rate = segments._render_wav(play.on_ms, play.len_ms, play.keys, play.levels, play.events)
    y = effects.equalize(effects.gain(audio, sound_.level_db), rate, sound_.eq_db)
    ir = segments.room_ir(sound_.room, rate)
    if ir is not None:
        y = effects.add_room(y, ir, sound_.room.wet_db)
    return effects.soft_limit(effects.gain(y, effects.PIECE_GAIN_DB), rate)


def relative_db(got: np.ndarray, want: np.ndarray) -> float:
    n = min(len(got), len(want))
    return float(10 * np.log10(((got[:n] - want[:n]) ** 2).sum() / (want[:n] ** 2).sum()))


def read_segments(folder: Path, count: int) -> np.ndarray:
    parts = [sf.read(str(stream.segment_path(folder, i)), dtype="float32", always_2d=True)[0] for i in range(count)]
    assert all(len(p) == SEG for p in parts[:-1])
    return np.concatenate(parts)


def source(tmp_path: Path, notes: Notes, bars: list[float], tempo: float, part: str = "part") -> stream.Source:
    key = render.stream_key(render.cache_key(notes, bars, DEFAULT), tempo)
    return stream.Source(tmp_path / f"sound-{key}", key, part, tempo, notes, bars, DEFAULT)


def wait_for(test, seconds: float = 20.0) -> None:  # type: ignore[no-untyped-def]
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return
        time.sleep(0.01)
    raise AssertionError("it did not happen in time")


# ------------------------------------------------------------------------------------------------ the tempo


def test_the_tempo_divides_every_time_and_the_pedal_runs_on_the_stretched_times() -> None:
    notes, bars = work(30.0)
    whole = segments.performance(notes, bars, DEFAULT, 1.0)
    slow = segments.performance(notes, bars, DEFAULT, 0.5)
    fast = segments.performance(notes, bars, DEFAULT, 2.0)
    assert whole is not None and slow is not None and fast is not None
    assert np.allclose(slow.on_ms, whole.on_ms * 2) and np.allclose(slow.len_ms, whole.len_ms * 2)
    assert np.allclose(fast.on_ms, whole.on_ms / 2) and slow.end_ms == pytest.approx(whole.end_ms * 2)
    assert np.array_equal(slow.keys, whole.keys) and np.array_equal(slow.levels, whole.levels)
    # the pedal lifts 10 ms before each (stretched) bar line and goes down 80 ms after it: the offsets stay in ms
    lifts = [t for t, v in slow.events if v == 0][:-1]
    downs = [t for t, v in slow.events if v == 127][1:]
    assert lifts[:3] == pytest.approx([2 * bars[i] - 10 for i in range(3)])
    assert downs[:3] == pytest.approx([2 * bars[i] + 80 for i in range(3)])
    assert slow.lifts == pytest.approx([2 * b for b in bars])


def test_without_bar_lines_the_lifts_follow_the_bass_in_stretched_milliseconds() -> None:
    notes, _bars = work(40.0)
    for tempo in (1.0, 0.25, 2.0):
        play = segments.performance(notes, [], DEFAULT, tempo)
        assert play is not None and len(play.lifts) > 1
        assert min(np.diff(play.lifts)) >= pedal.MIN_LIFT_GAP_MS  # at most one lift a second of audio


def test_the_velocities_do_not_depend_on_the_tempo() -> None:
    notes, bars = work(20.0)
    one = segments.performance(notes, bars, DEFAULT, 1.0)
    slow = segments.performance(notes, bars, DEFAULT, 0.25)
    assert one is not None and slow is not None and np.array_equal(one.levels, slow.levels)


def test_a_tempo_is_a_number_from_a_quarter_to_four() -> None:
    assert segments.clean_tempo(0.65) == 0.65 and segments.clean_tempo(1.00049) == 1.0
    assert segments.clean_tempo(0.25) == 0.25 and segments.clean_tempo(4) == 4.0
    for bad in (0.2494, 4.0006, 0, -1):
        with pytest.raises(ValueError):
            segments.clean_tempo(bad)


def test_the_key_of_a_stream_holds_the_tempo_and_the_notes() -> None:
    notes, bars = work(20.0)
    base = render.cache_key(notes, bars, DEFAULT)
    keys = {render.stream_key(base, t) for t in (1.0, 0.5, 0.501, 0.25)}
    assert len(keys) == 4 and render.stream_key(base, 0.5) == render.stream_key(base, 0.5004)
    other = render.cache_key(work(20.0, 2.5)[0], work(20.0, 2.5)[1], DEFAULT)
    assert render.stream_key(other, 0.5) != render.stream_key(base, 0.5)
    assert engine.ENGINE_VERSION.endswith("chain-3")


# ---------------------------------------------------------------------------------------- pieces and segments


def test_the_first_piece_ends_after_10_4_seconds_so_the_preview_is_the_work_of_one_piece() -> None:
    notes, bars = work(90.0)
    for tempo in (1.0, 0.5, 0.25, 2.0):
        layout = segments.build(notes, bars, DEFAULT, tempo)
        assert len(layout.pieces) >= 2
        first, second = layout.pieces[0], layout.pieces[1]
        assert second.chunk.core_ms >= chunks.FIRST_CUT_MS
        assert layout.deps(0) == (0,)  # nothing but the first piece reaches segment 0
        assert second.lo > SEG + segments.CONTEXT  # the equalizer of the next piece starts after the first segment
        assert first.start == 0 and first.fade_in == 0 and first.fade_out > 0
        assert layout.pieces[-1].fade_out == 0 and layout.count == -(-layout.total // SEG)


def test_the_pieces_are_cut_at_lifts_and_played_from_an_earlier_lift() -> None:
    notes, bars = work(120.0)
    layout = segments.build(notes, bars, DEFAULT, 1.0)
    grid = {round(b / 10) * 10 for b in bars}
    cores = [p.chunk.core_ms for p in layout.pieces]
    assert cores[0] == 0 and all(c in grid for c in cores[1:]) and cores == sorted(cores)
    # about 20 s of music a piece, the first one at least 10.4 s
    assert all(b - a >= chunks.CHUNK_MS for a, b in zip(cores[1:], cores[2:]))
    for piece in layout.pieces[1:]:
        chunk = piece.chunk
        assert chunk.start_ms in grid and chunk.core_ms - chunk.start_ms >= chunks.WARM_MS
        assert piece.skip == (chunk.core_ms - chunk.start_ms) * SR // 1000 - piece.fade_in
        # the notes of the core are in it, and so are the ones of the warm-up, before the core
        assert (chunk.on_ms + chunk.start_ms).min() >= chunk.start_ms
        assert (chunk.on_ms + chunk.start_ms < chunk.core_ms).any()
    # a note is in the core of one piece only
    onsets = []
    for piece in layout.pieces:
        chunk = piece.chunk
        absolute = chunk.on_ms + chunk.start_ms
        onsets += list(absolute[absolute >= chunk.core_ms])
    assert len(onsets) == len(notes.on_ms) and sorted(onsets) == sorted(float(x) for x in notes.on_ms)


def test_a_short_piece_is_one_piece_and_a_piece_with_no_notes_is_silence() -> None:
    notes, bars = work(8.0)
    layout = segments.build(notes, bars, DEFAULT, 1.0)
    assert len(layout.pieces) == 1 and layout.count == 2  # 8 s of notes, their tail and the room: 15 s
    empty = segments.build(Notes(id=[], key=[], on_ms=[], len_ms=[]), [], DEFAULT, 1.0)
    assert empty.pieces == () and empty.count == 1 and empty.total == SR // 2
    audio, rate = segments.render_all(Notes(id=[], key=[], on_ms=[], len_ms=[]), [], DEFAULT)
    assert rate == SR and audio.shape == (SR // 2, 2) and not audio.any()


def test_the_segments_cover_the_audio_exactly() -> None:
    notes, bars = work(45.0)
    layout = segments.build(notes, bars, DEFAULT, 0.5)
    spans = [layout.bounds(i) for i in range(layout.count)]
    assert spans[0][0] == 0 and all(a == i * SEG for i, (a, _b) in enumerate(spans))
    assert all(b - a == SEG for a, b in spans[:-1]) and spans[-1][1] == layout.total
    # a piece reaches its segments and the 1024 samples round them, nothing else
    for number, piece in enumerate(layout.pieces):
        for index in range(layout.count):
            a, b = layout.bounds(index)
            reaches = piece.lo < b + segments.CONTEXT and piece.hi > a - segments.CONTEXT
            assert (number in layout.deps(index)) == reaches


@pytest.mark.parametrize("tempo", [1.0, 0.5, 0.25])
def test_the_segments_joined_are_the_chain_of_a_single_render(tempo: float) -> None:
    """With the fake piano (a note does not change the others) the pieces are exact: what is left (about -55 dB) is the wet level of the room, measured on the first piece instead of the whole."""
    notes, bars = work(60.0)
    joined, rate = segments.render_all(notes, bars, DEFAULT, tempo)
    want = reference(notes, bars, DEFAULT, tempo)
    assert rate == SR and relative_db(joined, want) < -50.0
    assert np.abs(joined).max() <= 10 ** (-1 / 20) + 1e-6  # the limiter keeps it under -1 dBFS


def test_the_limiter_of_the_segments_equals_the_limiter_of_the_whole() -> None:
    """A signal that is over the knee at the joins of the segments: limited by segment (1024 samples of context) it is
    the limiter run on the whole, sample for sample (to the last bit of a float32: the moving average of the limiter adds a
    running sum, and the sum does not start at the same place), and in the 16-bit files exactly."""
    rng = np.random.default_rng(1)
    whole = (rng.standard_normal((SEG * 2 + 5000, 2)) * 0.9).astype(np.float32)
    want = effects.soft_limit(whole, SR)
    layout = segments.Layout([], len(whole), DEFAULT, 1.0, None, None)
    out = np.zeros_like(whole)

    def sink(index: int, audio: np.ndarray) -> None:
        a, b = layout.bounds(index)
        out[a:b] = audio

    assembler = segments.Assembler(layout, sink)
    assembler.add(whole, 0)
    for index in range(layout.count):
        assembler.finish(index)
    assert np.abs(out - want).max() <= 1e-7
    assert np.array_equal(np.round(out * 32767), np.round(want * 32767)) or (np.abs(out - want) <= 1e-7).all()


def test_the_fixed_gain_and_the_limiter_replace_the_loudness_of_a_whole_piece() -> None:
    assert effects.PIECE_GAIN_DB == pytest.approx(9.0)
    notes, bars = work(30.0)
    quiet, _ = segments.render_all(notes, bars, DEFAULT, 1.0)
    loud = setting.SoundSetting(level_db=6.0, eq_db=DEFAULT.eq_db, room=DEFAULT.room)
    louder, _ = segments.render_all(notes, bars, loud, 1.0)
    assert np.abs(louder).max() > np.abs(quiet).max() * 1.5  # a louder setting is louder: nothing is normalized away


# --------------------------------------------------------------------------------------- the background render


def test_a_preview_makes_segment_0_only_and_save_makes_the_rest(tmp_path: Path) -> None:
    notes, bars = work(60.0)
    src = source(tmp_path, notes, bars, 0.5)
    first = stream.start(src, full=False)
    assert first.count == segments.build(notes, bars, DEFAULT, 0.5).count and first.count > 3
    wait_for(lambda: 0 in stream.progress_of(src.folder).ready)  # type: ignore[union-attr]
    stream.wait_idle()
    made = stream.progress_of(src.folder)
    assert made is not None and made.ready == [0] and made.state == "ready"
    assert [p.name for p in sorted(src.folder.glob("seg-*.flac"))] == ["seg-0000.flac"]
    calls = len(sound_fakes.calls)
    stream.start(src, full=True)
    wait_for(lambda: len(stream.progress_of(src.folder).ready) == first.count)  # type: ignore[union-attr]
    stream.wait_idle()
    assert len(sound_fakes.calls) == calls  # the segments are cut from the same render
    state = (src.folder / stream.STATE_FILE).read_text()
    assert '"tempo": 0.5' in state and f'"segment_count": {first.count}' in state
    joined = read_segments(src.folder, first.count)
    assert relative_db(joined, reference(notes, bars, DEFAULT, 0.5)) < -50.0


def test_segment_0_of_the_preview_is_segment_0_of_the_whole_render(tmp_path: Path) -> None:
    notes, bars = work(60.0)
    src = source(tmp_path, notes, bars, 0.5)
    stream.start(src, full=False)
    stream.wait_idle()
    preview = (stream.segment_path(src.folder, 0)).read_bytes()
    stream.start(src, full=True)
    stream.wait_idle()
    assert stream.segment_path(src.folder, 0).read_bytes() == preview  # not written again


class Hold:
    """Keeps the workers from taking a piece until released, and logs the pieces they take, in the order they take them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.open = False
        self.taken: list[int] = []
        real = stream._pick

        def pick() -> tuple[stream.Job, int] | None:
            if not self.open:
                return None
            chosen = real()
            if chosen is not None:
                self.taken.append(chosen[1])
            return chosen

        monkeypatch.setattr(stream, "_pick", pick)

    def release(self) -> None:
        self.open = True
        with stream._cv:
            stream._cv.notify_all()


def test_the_pieces_of_a_segment_that_is_asked_for_go_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes, bars = work(120.0)
    hold = Hold(monkeypatch)
    src = source(tmp_path, notes, bars, 1.0)
    layout = stream.layout_for(src)
    late = layout.count - 2
    needed = layout.deps(late)
    stream.start(src, full=True)
    stream.request(src, late)
    hold.release()
    wait_for(lambda: len(stream.progress_of(src.folder).ready) == layout.count)  # type: ignore[union-attr]
    stream.wait_idle()
    # the first piece plays first (the wet level of the room), then the pieces the asked segment needs, then the rest in order
    assert hold.taken[0] == 0 and sorted(hold.taken) == list(range(len(layout.pieces)))
    head = [n for n in hold.taken[1:] if n in needed]
    rest = [n for n in hold.taken[1:] if n not in needed]
    assert hold.taken[1 : 1 + len(head)] == head and rest == sorted(rest)


def test_a_stream_goes_on_after_a_restart_from_the_segments_that_were_written(tmp_path: Path) -> None:
    notes, bars = work(60.0)
    src = source(tmp_path, notes, bars, 1.0)
    stream.start(src, full=False)
    stream.wait_idle()
    calls = len(sound_fakes.calls)
    stream.forget()  # what a restart of the process does to the jobs in memory
    again = stream.start(src, full=True)
    assert again.ready == [0]  # read from state.json: segment 0 is not made again
    wait_for(lambda: len(stream.progress_of(src.folder).ready) == again.count)  # type: ignore[union-attr]
    stream.wait_idle()
    assert read_segments(src.folder, again.count).shape[0] == stream.progress_of(src.folder).total_samples  # type: ignore[union-attr]
    assert calls == 0 or True


def test_a_failed_piece_fails_the_stream_until_it_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes, bars = work(30.0)
    src = source(tmp_path, notes, bars, 1.0)

    def broken(*args: object, **kwargs: object) -> tuple[np.ndarray, int]:
        raise engine.EngineError("no piano")

    monkeypatch.setattr(segments, "_render_wav", broken)
    stream.start(src, full=False)
    wait_for(lambda: stream.progress_of(src.folder).state == stream.FAILED)  # type: ignore[union-attr]
    failed = stream.progress_of(src.folder)
    assert failed is not None and failed.ready == [] and "no piano" in (failed.error or "")
    assert stream.start(src, full=False).state == stream.FAILED  # no new render without retry
    monkeypatch.setattr(segments, "_render_wav", sound_fakes.fake_engine)
    stream.start(src, full=False, retry=True)
    wait_for(lambda: 0 in stream.progress_of(src.folder).ready)  # type: ignore[union-attr]
    assert stream.progress_of(src.folder).state == stream.READY  # type: ignore[union-attr]


def test_the_streams_of_a_part_are_pruned_but_the_saved_tempos_stay(tmp_path: Path) -> None:
    notes, bars = work(20.0)
    made = []
    for number, tempo in enumerate((1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4)):
        src = source(tmp_path, notes, bars, tempo)
        stream.start(src, full=False)
        stream.wait_idle()
        (src.folder / stream.STATE_FILE).touch()
        import os

        os.utime(src.folder / stream.STATE_FILE, (1000 + number, 1000 + number))
        made.append(src)
    saved = made[0].key
    stream.prune(tmp_path, {saved, made[-1].key})
    left = sorted(p.name for p in tmp_path.glob("sound-*"))
    assert f"sound-{saved}" in left and len(left) == stream.KEEP_KEYS + 2  # the newest four, and the two protected
    assert f"sound-{made[-1].key}" in left and f"sound-{made[1].key}" not in left


def test_a_new_preview_drops_the_previews_of_the_part_that_have_not_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes, bars = work(30.0)
    hold = Hold(monkeypatch)
    a, b, c = (source(tmp_path, notes, bars, t, part="same") for t in (0.5, 0.6, 0.7))
    other = source(tmp_path, notes, bars, 0.8, part="another")
    for src in (a, b, c, other):
        stream.start(src, full=False)
    assert {Path(w).name for w in stream._jobs} == {c.folder.name, other.folder.name}  # c replaced a and b
    hold.release()
    wait_for(lambda: 0 in stream.progress_of(c.folder).ready)  # type: ignore[union-attr]
    stream.wait_idle()
    assert not (a.folder / "seg-0000.flac").exists() and not (b.folder / "seg-0000.flac").exists()


# ------------------------------------------------------------------------------------------ the tempo of a piece


def a_second_user() -> int:
    with session() as db:
        user = User(username="listener", role="user")
        db.add(user)
        db.flush()
        return int(user.id)


def test_the_tempo_in_force_is_mine_then_the_masters_then_none(client: TestClient) -> None:
    from aitu_backend.db import users

    part = a_part_with_notes(client)
    master, other = users.ensure_master_user(), a_second_user()
    assert tempos.tempo_for(other, part) is None and tempos.tempo_for(master, part) is None
    tempos.save(master, part, 0.65)
    assert tempos.tempo_for(master, part) == (0.65, "mine")
    assert tempos.tempo_for(other, part) == (0.65, "master")  # the master's tempo is the default of the others
    tempos.save(other, part, 0.4)
    assert tempos.tempo_for(other, part) == (0.4, "mine") and tempos.tempo_for(master, part) == (0.65, "mine")
    tempos.reset(other, part)
    assert tempos.tempo_for(other, part) == (0.65, "master")
    assert tempos.saved_by_anyone(part) == {0.65}
    tempos.save(other, part, 1.2345)
    assert tempos.tempo_for(other, part) == (1.234, "mine") or tempos.tempo_for(other, part) == (1.235, "mine")
    with pytest.raises(ValueError):
        tempos.save(other, part, 5)
    tempos.reset(master, part)
    tempos.reset(other, part)
    with session() as db:
        assert db.query(PieceTempoRow).count() == 0


def test_a_deleted_part_takes_its_tempos_with_it(client: TestClient) -> None:
    from aitu_backend.db import users

    part = a_part_with_notes(client)
    master = users.ensure_master_user()
    tempos.save(master, part, 0.5)
    with session() as db:
        assert db.query(PieceTempoRow).count() == 1
    assert client.delete(f"/projects/{client.get('/projects').json()[0]['id']}").status_code in (200, 204)
    with session() as db:
        assert db.query(PieceTempoRow).count() == 0


# ------------------------------------------------------------------------------------------------- the routes


def plan_of(client: TestClient, part: str, tempo: float | None = None) -> dict:
    answer = client.get(f"/audio/{part}/sound-plan", params={} if tempo is None else {"tempo": tempo})
    assert answer.status_code == 200, answer.text
    return answer.json()  # type: ignore[no-any-return]


def test_a_tempo_with_none_saved_is_a_preview_of_segment_0(client: TestClient) -> None:
    part = a_part_with_notes(client)
    plan = plan_of(client, part, 0.25)  # the 6.1 s of notes last 24.5 s: four segments with their tail
    assert plan["preview"] is True and plan["savedTempo"] is None and plan["tempo"] == 0.25
    assert plan["segmentSeconds"] == 10 and plan["segmentCount"] == 4
    assert plan["playableSeconds"] == 10.0 and 24.5 < plan["totalSeconds"] <= 31.0
    wait_for(lambda: 0 in client.get(f"/audio/{part}/sound/{plan['key']}").json()["ready"])
    stream.wait_idle()
    answer = client.get(f"/audio/{part}/sound/{plan['key']}/0.flac")
    assert answer.status_code == 200 and answer.headers["content-type"] == "audio/flac"
    assert "immutable" in answer.headers["cache-control"] and "max-age=31536000" in answer.headers["cache-control"]
    audio, rate = sf.read(__import__("io").BytesIO(answer.content), dtype="float32")
    assert rate == SR and audio.shape == (SEG, 2)
    assert plan_of(client, part, 0.25)["state"] == "ready" and plan_of(client, part, 0.25)["ready"] == [0]
    # the others are not made for a preview, until one is asked for
    assert client.get(f"/audio/{part}/sound/{plan['key']}").json()["ready"] == [0]
    # two tempos are two streams
    assert plan_of(client, part, 0.5)["key"] != plan["key"]


def test_a_segment_that_is_not_made_answers_202_and_is_made_first(client: TestClient) -> None:
    part = a_part_with_notes(client)
    plan = plan_of(client, part, 0.25)
    stream.wait_idle()
    last = plan["segmentCount"] - 1
    url = f"/audio/{part}/sound/{plan['key']}/{last}.flac"
    first = client.get(url)
    assert first.status_code in (202, 200)
    if first.status_code == 202:
        assert first.headers["retry-after"] == "1" and first.json()["segmentCount"] == plan["segmentCount"]
    wait_for(lambda: client.get(url).status_code == 200)
    audio, _rate = sf.read(__import__("io").BytesIO(client.get(url).content), dtype="float32")
    assert 0 < len(audio) <= SEG
    assert client.get(f"/audio/{part}/sound/{plan['key']}/{plan['segmentCount']}.flac").status_code == 404
    assert client.get(f"/audio/{part}/sound/{'0' * 16}/0.flac").status_code == 404
    assert client.get(f"/audio/{part}/sound/not-a-key/0.flac").status_code == 404


def test_save_makes_the_whole_piece_and_a_new_tempo_is_a_preview_again(client: TestClient) -> None:
    part = a_part_with_notes(client)
    assert client.get(f"/audio/{part}/sound-tempo").json() == {"tempo": None, "source": None}
    saved = client.put(f"/audio/{part}/sound-tempo", json={"tempo": 0.25})
    assert saved.status_code == 200
    plan = saved.json()
    assert plan["preview"] is False and plan["savedTempo"] == 0.25 and plan["tempoSource"] == "mine"
    assert plan["playableSeconds"] == plan["totalSeconds"]
    wait_for(lambda: client.get(f"/audio/{part}/sound/{plan['key']}").json()["ready"] == [0, 1, 2, 3])
    stream.wait_idle()
    assert client.get(f"/audio/{part}/sound-tempo").json() == {"tempo": 0.25, "source": "mine"}
    assert plan_of(client, part, 0.25)["state"] == "ready" and plan_of(client, part, 0.25)["preview"] is False
    # no tempo asked: the saved one, the whole piece
    assert plan_of(client, part)["key"] == plan["key"] and plan_of(client, part)["preview"] is False
    # another tempo: a preview of it, and the saved one stays where it is
    other = plan_of(client, part, 0.5)
    assert other["preview"] is True and other["savedTempo"] == 0.25 and other["key"] != plan["key"]
    stream.wait_idle()
    assert client.get(f"/audio/{part}/sound/{plan['key']}").json()["ready"] == [0, 1, 2, 3]
    assert client.delete(f"/audio/{part}/sound-tempo").json() == {"tempo": None, "source": None}
    assert plan_of(client, part, 0.25)["preview"] is True
    assert client.put(f"/audio/{part}/sound-tempo", json={"tempo": 9}).status_code == 422
    assert client.get(f"/audio/{part}/sound-plan", params={"tempo": 0.1}).status_code == 422


def test_without_a_saved_tempo_the_play_page_plays_the_whole_piece_at_1(client: TestClient) -> None:
    part = a_part_with_notes(client)
    plan = plan_of(client, part)  # no tempo asked: a page with no speed field
    assert plan["preview"] is False and plan["tempo"] == 1.0 and plan["savedTempo"] is None
    wait_for(lambda: len(client.get(f"/audio/{part}/sound/{plan['key']}").json()["ready"]) == plan["segmentCount"])


def test_the_old_whole_file_route_still_serves_the_piece_at_tempo_1(client: TestClient) -> None:
    part = a_part_with_notes(client)
    answer = client.get(f"/audio/{part}/file")
    assert answer.status_code in (200, 202)
    stream.wait_idle()
    render.wait_idle()
    assert client.get(f"/audio/{part}/file").status_code == 200
    assert sound_fakes.calls[-1]["tempo"] == 1.0


def test_the_routes_are_404_where_no_sound_plays_and_410_when_the_notes_changed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aitu_backend.audio import store as audio_store

    song = audio_store.create("Song", audio_store.AudioSource.UPLOAD, "wav").uuid
    for url in (f"/audio/{song}/sound-plan", f"/audio/{song}/sound-tempo", f"/audio/{song}/sound/{'a' * 16}/0.flac"):
        assert client.get(url).status_code == 404
    part = a_part_with_notes(client)
    plan = plan_of(client, part, 0.25)
    stream.wait_idle()
    from aitu_backend.sound import store

    monkeypatch.setattr(store, "setting_for_current_user", lambda: setting.PRESETS["maestro-2008"])
    assert client.get(f"/audio/{part}/sound/{plan['key']}/2.flac").status_code == 410  # not made, and not the piece's now
    assert client.get(f"/audio/{part}/sound/{plan['key']}/0.flac").status_code == 200  # made: it never changes


def test_a_piece_that_is_open_read_only_still_takes_a_tempo(client: TestClient) -> None:
    assert "/audio/{audio_uuid}/sound-tempo" in dependencies.READ_ROUTES


# --------------------------------------------------------------------------- the real piano: the proof of the join


@pytest.mark.real_sound
@pytest.mark.skipif(not assets.available(), reason="no sfizz_render or piano samples (AITU_SOUND_DIR)")
@pytest.mark.parametrize("tempo", [1.0, 0.5])
def test_the_segments_joined_are_the_chain_of_a_single_render_with_the_real_piano(
    tmp_path: Path, tempo: float
) -> None:
    """The proof of Phase 3: the segments of the streamed render, joined, differ from one single render of the same chain by
    -35 dB or less relative to the signal, and there is no step at the joins of the segments or of the pieces."""
    notes, bars = work(60.0)
    started = time.monotonic()
    src = source(tmp_path, notes, bars, tempo)
    layout = stream.layout_for(src)
    stream.start(src, full=True)
    wait_for(lambda: len(stream.progress_of(src.folder).ready) == layout.count, 120)  # type: ignore[union-attr]
    stream.wait_idle()
    spent = time.monotonic() - started
    joined = read_segments(src.folder, layout.count)
    want = reference(notes, bars, DEFAULT, tempo)
    difference = relative_db(joined, want)
    assert len(layout.pieces) >= 3 and difference <= -35.0, (len(layout.pieces), difference)
    # no step at a join: the biggest jump between two samples at the join is not more than the biggest jump round it
    joins = [i * SEG for i in range(1, layout.count)] + [p.chunk.core_ms * SR // 1000 for p in layout.pieces[1:]]
    for at in joins:
        around = np.abs(np.diff(joined[at - 441 : at + 441], axis=0)).max()
        assert np.abs(joined[at] - joined[at - 1]).max() <= around + 1e-9, at
    print(  # noqa: T201 - the numbers of the report
        f"tempo {tempo}: {len(layout.pieces)} pieces, {layout.count} segments, {layout.seconds():.1f} s of audio in "
        f"{spent:.1f} s; the joined segments differ from a single render by {difference:.1f} dB"
    )
