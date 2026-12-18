"""The sound setting of a user and the excerpts of the Settings page (implementation 10, Phase 2): the table and the fallback
chain (mine, the master user's, the default), ``/sound/setting``, the two lists of excerpts, and the audio they play with a
setting that is not saved. The piano is a fake here (the engine returns a tone, ``render.render`` is the fake of
``sound_fakes``); one test at the end uses the real renderer and samples, and is skipped when they are not there.
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import mido
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from sqlalchemy import select

import sound_fakes
from aitu_backend.auth import context
from aitu_backend.auth.context import CurrentUser
from aitu_backend.db import users
from aitu_backend.db.database import session
from aitu_backend.db.models import SoundSettingRow
from aitu_backend.main import create_app
from aitu_backend.sound import assets, effects, engine, excerpts, render, setting, store
from aitu_backend.storage import paths
from test_classical import a_work, client_of, file_one
from test_classical_opening import give, plain

pytestmark = pytest.mark.real_login


@pytest.fixture()
def people() -> dict[str, tuple[int, TestClient]]:
    """The master user and a plain user (anna), both signed in through ``/auth``."""
    master_id = users.ensure_master_user()
    users.set_password(master_id, "master-password")
    anna = users.create_user("anna", "anna-password")
    return {
        "master": (master_id, client_of("master", "master-password")),
        "anna": (anna.id, client_of("anna", "anna-password")),
    }


DRY = setting.SoundSetting(room=setting.RoomSetting(kind="none"), level_db=2.0)
LOUDER = setting.SoundSetting(room=setting.RoomSetting(kind="none"), level_db=6.0)


def encode(sound: setting.SoundSetting) -> str:
    return base64.urlsafe_b64encode(setting.canonical_json(sound).encode()).decode().rstrip("=")


def as_user(user_id: int, name: str = "x", role: str = "user"):
    return context.set_current(CurrentUser(user_id, name, role))


def stored_rows() -> dict[int, dict]:
    with session() as db:
        return {row.user_id: row.setting for row in db.scalars(select(SoundSettingRow))}


# ----------------------------------------------------------------------------------------------- the table


def test_the_fallback_chain_is_mine_then_the_masters_then_the_default(people: dict) -> None:
    master, _ = people["master"]
    anna, _ = people["anna"]
    assert store.setting_for(anna) == (setting.DEFAULT, "default")
    assert store.setting_for(master) == (setting.DEFAULT, "default")
    assert store.default_for(anna) == setting.DEFAULT

    store.save(master, DRY)
    assert store.setting_for(anna) == (DRY, "master")
    assert store.setting_for(master) == (DRY, "mine")
    assert store.default_for(anna) == DRY and store.default_for(master) == setting.DEFAULT

    store.save(anna, LOUDER)
    assert store.setting_for(anna) == (LOUDER, "mine")
    assert store.default_for(anna) == DRY  # Back to default gives the master's, never her own

    store.reset(anna)
    assert store.setting_for(anna) == (DRY, "master")
    store.reset(anna)  # no row: nothing happens
    store.reset(master)
    assert store.setting_for(anna) == (setting.DEFAULT, "default")


def test_the_current_user_is_the_one_of_the_request_and_the_master_outside_one(
    people: dict,
) -> None:
    master, _ = people["master"]
    anna, _ = people["anna"]
    store.save(master, DRY)
    store.save(anna, LOUDER)
    assert store.setting_for_current_user() == DRY and store.source_for_current_user() == "mine"
    token = as_user(anna, "anna")
    try:
        assert store.setting_for_current_user() == LOUDER
        assert store.source_for_current_user() == "mine"
        store.reset(anna)
        assert store.source_for_current_user() == "master"
    finally:
        context.reset(token)


def test_a_row_that_no_longer_passes_the_model_counts_as_none(people: dict) -> None:
    master, _ = people["master"]
    anna, _ = people["anna"]
    store.save(master, DRY)
    store.save(anna, LOUDER)
    with session() as db:
        db.get(SoundSettingRow, anna).setting = {**LOUDER.model_dump(mode="json"), "version": 7}
    assert store.setting_for(anna) == (DRY, "master")  # her old row is ignored: the master's
    with session() as db:
        db.get(SoundSettingRow, master).setting = {"level_db": 99}
    assert store.setting_for(anna) == (setting.DEFAULT, "default")
    assert store.setting_for(master) == (setting.DEFAULT, "default")


def test_saving_twice_keeps_one_row_with_the_last_setting(people: dict) -> None:
    anna, _ = people["anna"]
    store.save(anna, DRY)
    store.save(anna, LOUDER)
    assert stored_rows() == {anna: LOUDER.model_dump(mode="json")}


def test_deleting_the_user_deletes_the_row(people: dict) -> None:
    from aitu_backend.db.models import User  # noqa: PLC0415

    anna, _ = people["anna"]
    store.save(anna, DRY)
    with session() as db:
        db.delete(db.get(User, anna))
    assert stored_rows() == {}


# ----------------------------------------------------------------------------------------------- the routes


def test_the_routes_need_a_session() -> None:
    client = TestClient(create_app())
    assert client.get("/sound/setting").status_code == 401
    assert client.put("/sound/setting", json=DRY.model_dump(mode="json")).status_code == 401
    assert client.delete("/sound/setting").status_code == 401
    assert client.get("/sound/excerpts").status_code == 401
    assert client.get("/sound/excerpts/x/ours.wav").status_code == 401


def test_get_put_delete_of_the_setting(people: dict) -> None:
    _, master = people["master"]
    _, anna = people["anna"]
    first = anna.get("/sound/setting").json()
    assert first["source"] == "default" and first["setting"] == setting.DEFAULT.model_dump(
        mode="json"
    )
    assert first["default"] == first["setting"]
    assert len(first["presets"]) == 12 and set(first["presets"]) == set(setting.PRESETS)

    saved = master.put("/sound/setting", json=DRY.model_dump(mode="json"))
    assert saved.status_code == 200 and saved.json() == {
        "setting": DRY.model_dump(mode="json"),
        "source": "mine",
    }
    seen = anna.get("/sound/setting").json()
    assert seen["source"] == "master" and seen["setting"] == DRY.model_dump(mode="json")
    assert seen["default"] == DRY.model_dump(mode="json")

    assert (
        anna.put("/sound/setting", json=LOUDER.model_dump(mode="json")).json()["source"] == "mine"
    )
    assert anna.get("/sound/setting").json()["setting"] == LOUDER.model_dump(mode="json")
    assert master.get("/sound/setting").json()["setting"] == DRY.model_dump(
        mode="json"
    )  # hers is her own row
    back = anna.delete("/sound/setting")
    assert back.status_code == 200 and back.json() == {
        "setting": DRY.model_dump(mode="json"),
        "source": "master",
    }
    master_back = master.delete("/sound/setting")
    assert master_back.json() == {
        "setting": setting.DEFAULT.model_dump(mode="json"),
        "source": "default",
    }
    assert stored_rows() == {}


@pytest.mark.parametrize(
    "change",
    [
        {"level_db": 40},
        {"eq_db": [0, 0, 0]},
        {"eq_db": [0, 0, 0, 0, 0, 0, 12]},
        {"room": {"kind": "maestro", "year": 1999}},
        {"pedal": {"depth": 0}},
        {"velocity": {"base": 5}},
        {"version": 2},
        {"colour": "red"},
    ],
)
def test_an_invalid_setting_is_422_and_saves_nothing(people: dict, change: dict) -> None:
    _, anna = people["anna"]
    body = {**setting.DEFAULT.model_dump(mode="json"), **change}
    assert anna.put("/sound/setting", json=body).status_code == 422
    assert stored_rows() == {}


# ----------------------------------------------------------------------------------------------- the files


MIDI_TICKS_PER_S = 960  # 480 ticks per beat at 500000 us per beat


def write_performance(
    path: Path, notes: list[tuple[float, float, int, int]], pedal: list[tuple[float, int]]
) -> None:
    """A MIDI file of two tracks (as the reference ones): ``(on_s, off_s, key, velocity)`` and ``(time_s, CC64)``."""
    events: list[tuple[int, int, mido.Message]] = []
    for on, off, key, velocity in notes:
        events.append(
            (round(on * MIDI_TICKS_PER_S), 1, mido.Message("note_on", note=key, velocity=velocity))
        )
        events.append(
            (round(off * MIDI_TICKS_PER_S), 0, mido.Message("note_off", note=key, velocity=0))
        )
    for time, value in pedal:
        events.append(
            (
                round(time * MIDI_TICKS_PER_S),
                0,
                mido.Message("control_change", control=64, value=value),
            )
        )
    events.sort(key=lambda e: e[:2])
    track, previous = mido.MidiTrack(), 0
    for tick, _order, message in events:
        track.append(message.copy(time=tick - previous))
        previous = tick
    meta = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000, time=0)])
    midi_file = mido.MidiFile(type=1, ticks_per_beat=480)
    midi_file.tracks.extend([meta, track])
    midi_file.save(str(path))


NOTES = [(0.10, 0.50, 60, 80), (0.60, 0.90, 64, 70), (1.10, 1.60, 67, 90)]
PEDAL = [(0.0, 127), (0.55, 0), (0.58, 127)]


@pytest.fixture()
def sound_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A sound folder with two reference passages (a 1.5 s fragment after 0.5 s of warm-up) and a fake engine that records
    what it was asked to play and answers with a tone."""
    folder = tmp_path / "sound"
    reference = folder / "reference-passages"
    reference.mkdir(parents=True)
    index = [
        {
            "slug": "ref01-test",
            "work": "Test Work Op. 1",
            "maestro_year": 2011,
            "texture": "chords",
            "fragment_s": 1.5,
            "warmup_s": 0.5,
        },
        {
            "slug": "ref02-test",
            "work": "Test Work Op. 2",
            "maestro_year": 2004,
            "texture": "single",
            "fragment_s": 1.5,
            "warmup_s": 0.5,
        },
        {
            "slug": "ref03-nofile",
            "work": "Lost",
            "maestro_year": 2004,
            "texture": "single",
            "fragment_s": 1.0,
            "warmup_s": 0.0,
        },
    ]
    (reference / "index.json").write_text(json.dumps(index), encoding="utf-8")
    for slug in ("ref01-test", "ref02-test"):
        t = (
            np.arange(int(22_050 * 1.5)) / 22_050
        )  # 22.05 kHz mono: the preview has to make it 44.1 kHz stereo
        sf.write(
            str(reference / f"{slug}-real.flac"),
            0.05 * np.sin(2 * np.pi * 330 * t),
            22_050,
            format="FLAC",
        )
        write_performance(reference / f"{slug}-performance.mid", NOTES, PEDAL)
    monkeypatch.setenv("AITU_SOUND_DIR", str(folder))
    asked.clear()

    def fake_engine(on_ms, len_ms, midi_keys, velocities, pedal_events, out_dir=None):
        asked.append(
            {
                "on_ms": np.asarray(on_ms).tolist(),
                "len_ms": np.asarray(len_ms).tolist(),
                "keys": np.asarray(midi_keys).tolist(),
                "velocities": np.asarray(velocities).tolist(),
                "pedal": list(pedal_events),
            }
        )
        seconds = float(np.max(np.asarray(on_ms) + np.asarray(len_ms))) / 1000.0 + 0.5
        t = np.arange(int(seconds * 44_100)) / 44_100
        tone = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        return np.stack([tone, tone], axis=1), 44_100

    monkeypatch.setattr(engine, "render_wav", fake_engine)
    return folder


asked: list[dict] = []


def load(answer) -> tuple[np.ndarray, int]:
    """The audio of an answer: ``(float32 (n, 2), sample rate)``."""
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "audio/wav"
    audio, rate = sf.read(io.BytesIO(answer.content), dtype="float32", always_2d=True)
    return audio, rate


def lufs(audio: np.ndarray, rate: int) -> float:
    return effects.loudness_lufs(audio, rate)


def test_the_midi_of_a_pianist_becomes_the_arrays_of_the_engine(sound_dir: Path) -> None:
    on, length, keys, velocity, pedal = excerpts.read_performance(
        sound_dir / "reference-passages" / "ref01-test-performance.mid"
    )
    assert on.tolist() == pytest.approx([100.0, 600.0, 1100.0], abs=1.5)
    assert length.tolist() == pytest.approx([400.0, 300.0, 500.0], abs=1.5)
    assert keys.tolist() == [60, 64, 67] and velocity.tolist() == [80, 70, 90]
    assert [v for _t, v in pedal] == [127, 0, 127]
    assert [t for t, _v in pedal] == pytest.approx([0.0, 550.0, 580.0], abs=1.5)


def make_chopin(owner: int, bars: int = 8) -> str:
    project = file_one(owner, a_work("NOCTURNE", "Op. 9", "No. 2"))
    give(owner, project, plain(bars))
    return project


@pytest.fixture()
def short_excerpts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two Chopin excerpts that end inside the 16 s piece of ``make_chopin``; the second work is never in the library."""
    wanted = [
        {
            "id": "nocturne-op9-no2",
            "genre": "Nocturnes",
            "opus": "Op. 9",
            "number": "No. 2",
            "end_ms": 7900,
        },
        {
            "id": "ballade-op38",
            "genre": "Ballades",
            "opus": "Op. 38",
            "number": None,
            "end_ms": 5000,
        },
    ]
    monkeypatch.setattr(excerpts, "_wanted", lambda: ("Chopin", wanted))


def test_the_lists_hold_the_reference_pairs_and_the_chopin_works_the_library_has(
    people: dict, sound_dir: Path, short_excerpts: None
) -> None:
    master, client = people["master"]
    _, anna = people["anna"]
    make_chopin(master)
    for who in (client, anna):  # the library of the master user is everyone's source of excerpts
        out = who.get("/sound/excerpts").json()
        assert [r["id"] for r in out["reference"]] == [
            "ref01-test",
            "ref02-test",
        ]  # the one with no file is left out
        assert out["reference"][0] == {
            "id": "ref01-test",
            "work": "Test Work Op. 1",
            "year": 2011,
            "seconds": 1.5,
            "texture": "chords",
        }
        assert out["chopin"] == [
            {
                "id": "nocturne-op9-no2",
                "title": "Nocturne Op. 9 No. 2",
                "genre": "Nocturnes",
                "seconds": 9.9,
            }
        ]


def test_a_work_of_another_user_or_another_composer_is_not_an_excerpt(
    people: dict, sound_dir: Path, short_excerpts: None
) -> None:
    master, client = people["master"]
    anna_id, _ = people["anna"]
    make_chopin(anna_id)  # not the master's
    assert client.get("/sound/excerpts").json()["chopin"] == []
    other = file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2", composer="Field"))
    give(master, other, plain(4))
    assert client.get("/sound/excerpts").json()["chopin"] == []
    file_one(master, a_work("NOCTURNE", "Op. 9", "No. 2"))  # a Chopin work with no notes
    assert client.get("/sound/excerpts").json()["chopin"] == []


def test_the_shipped_list_names_seven_works() -> None:
    wanted = json.loads(excerpts.EXCERPTS.read_text(encoding="utf-8"))
    assert wanted["composer"] == "Chopin" and len(wanted["chopin"]) == 7
    assert {item["genre"] for item in wanted["chopin"]} == {
        "Nocturnes",
        "Ballades",
        "Études",
        "Préludes",
        "Waltzes",
        "Mazurkas",
    }
    assert len({item["id"] for item in wanted["chopin"]}) == 7


def test_the_real_fragment_is_a_stereo_44k_wav_at_minus_18_lufs(
    people: dict, sound_dir: Path
) -> None:
    _, anna = people["anna"]
    answer = anna.get("/sound/excerpts/ref01-test/real.wav")
    audio, rate = load(answer)
    assert (
        rate == 44_100 and audio.shape[1] == 2 and len(audio) / rate == pytest.approx(1.5, abs=0.01)
    )
    assert lufs(audio, rate) == pytest.approx(-18.0, abs=0.5)
    assert sf.info(io.BytesIO(answer.content)).subtype == "PCM_16"
    assert answer.headers["cache-control"] == "private, no-cache"
    assert (
        anna.get("/sound/excerpts/ref01-test/real.wav").content == answer.content
    )  # from the cache
    assert anna.get("/sound/excerpts/ref09/real.wav").status_code == 404
    assert anna.get("/sound/excerpts/ref03-nofile/real.wav").status_code == 404


def test_a_chopin_excerpt_has_no_real_audio(
    people: dict, sound_dir: Path, short_excerpts: None
) -> None:
    master, client = people["master"]
    make_chopin(master)
    assert client.get("/sound/excerpts/nocturne-op9-no2/real.wav").status_code == 404


def test_ours_plays_the_pianists_own_notes_and_pedal_with_the_tone_of_the_setting(
    people: dict, sound_dir: Path
) -> None:
    _, anna = people["anna"]
    custom = setting.SoundSetting(
        level_db=3.0,
        eq_db=(1.0, 0, 0, 0, 0, 0, -1.0),
        room=setting.RoomSetting(kind="synthetic"),
        pedal=setting.PedalSetting(on=False),
        velocity=setting.VelocitySetting(base=30),
    )
    answer = anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(custom)}")
    audio, rate = load(answer)
    assert (
        rate == 44_100 and audio.shape[1] == 2 and len(audio) / rate == pytest.approx(1.5, abs=0.01)
    )
    assert lufs(audio, rate) == pytest.approx(-18.0, abs=0.5)
    assert answer.headers["cache-control"] == "private, max-age=31536000, immutable"
    [call] = asked
    assert call["keys"] == [60, 64, 67] and call["velocities"] == [
        80,
        70,
        90,
    ]  # not the setting's velocity
    assert [v for _t, v in call["pedal"]] == [127, 0, 127]  # not the setting's pedal
    assert np.abs(audio[:50]).max() < np.abs(audio[1000:2000]).max()  # the 30 ms fade in
    assert np.abs(audio[-50:]).max() < np.abs(audio[-3000:-1500]).max()  # and out
    # the real one and ours are both at -18: the pair plays at the same loudness
    real, real_rate = load(anna.get("/sound/excerpts/ref01-test/real.wav"))
    assert lufs(real, real_rate) == pytest.approx(lufs(audio, rate), abs=0.7)


def test_the_pedal_and_velocity_of_the_setting_do_not_make_another_reference_file(
    people: dict, sound_dir: Path
) -> None:
    _, anna = people["anna"]
    plain_setting = setting.SoundSetting(room=setting.RoomSetting(kind="none"))
    other_pedal = setting.SoundSetting(
        room=setting.RoomSetting(kind="none"),
        preset="mine",
        pedal=setting.PedalSetting(on=False),
        velocity=setting.VelocitySetting(base=90),
    )
    first = anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(plain_setting)}")
    again = anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(other_pedal)}")
    assert first.content == again.content and len(asked) == 1
    anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(LOUDER)}")
    anna.get(f"/sound/excerpts/ref02-test/ours.wav?s={encode(plain_setting)}")
    assert len(asked) == 3  # another level, another excerpt: made


def test_without_s_ours_plays_the_setting_in_force_and_is_not_kept_by_the_browser(
    people: dict, sound_dir: Path
) -> None:
    _, anna = people["anna"]
    saved = setting.SoundSetting(
        room=setting.RoomSetting(kind="none"), level_db=-3.0, eq_db=(0, 0, 0, 0, 0, 0, 9.0)
    )
    anna.put("/sound/setting", json=saved.model_dump(mode="json"))
    now = anna.get("/sound/excerpts/ref02-test/ours.wav")
    assert now.headers["cache-control"] == "private, no-cache"
    same = anna.get(f"/sound/excerpts/ref02-test/ours.wav?s={encode(saved)}")
    assert now.content == same.content and len(asked) == 1
    # the padding of the base64 text is optional
    padded = base64.urlsafe_b64encode(setting.canonical_json(saved).encode()).decode()
    assert anna.get(f"/sound/excerpts/ref02-test/ours.wav?s={padded}").content == now.content


@pytest.mark.parametrize(
    "text",
    [
        "not base64 !",
        base64.urlsafe_b64encode(b"[1]").decode(),
        base64.urlsafe_b64encode(b'{"level_db": 99}').decode(),
        "",
    ],
)
def test_a_bad_s_is_422(people: dict, sound_dir: Path, text: str) -> None:
    _, anna = people["anna"]
    assert anna.get("/sound/excerpts/ref01-test/ours.wav", params={"s": text}).status_code == 422
    assert asked == []


def test_an_unknown_excerpt_is_404(people: dict, sound_dir: Path, short_excerpts: None) -> None:
    _, anna = people["anna"]
    assert anna.get("/sound/excerpts/nothing/ours.wav").status_code == 404
    assert (
        anna.get("/sound/excerpts/ballade-op38/ours.wav").status_code == 404
    )  # in the file, not in the library


def test_a_chopin_excerpt_plays_the_notes_and_bar_lines_before_its_end(
    people: dict, sound_dir: Path, short_excerpts: None
) -> None:
    master, client = people["master"]
    _, anna = people["anna"]
    make_chopin(master)
    piece = plain(8)
    pedal_off = setting.SoundSetting(
        room=setting.RoomSetting(kind="none"), pedal=setting.PedalSetting(on=False)
    )
    answer = anna.get(f"/sound/excerpts/nocturne-op9-no2/ours.wav?s={encode(pedal_off)}")
    audio, rate = load(answer)
    assert len(audio) / rate == pytest.approx(7.9 + 2.0, abs=0.01)
    [call] = sound_fakes.calls
    assert (
        call["setting"] == pedal_off
    )  # the pedal rule and the velocities of the setting apply here
    wanted = sorted(f * 0.04 * 1000.0 for _h, _p, f, _l in piece.events if f * 40 < 7900)
    assert (
        call["on_ms"] == pytest.approx(wanted)
        and call["notes"] == len(wanted)
        and max(call["on_ms"]) < 7900
    )
    assert call["bar_ms"] == [2000.0, 4000.0, 6000.0]  # the bar line at 8 s is after the end
    assert np.abs(audio[-100:]).max() < 1e-3  # faded out
    assert (
        anna.get(f"/sound/excerpts/nocturne-op9-no2/ours.wav?s={encode(pedal_off)}").content
        == answer.content
    )
    assert len(sound_fakes.calls) == 1  # from the cache
    anna.get("/sound/excerpts/nocturne-op9-no2/ours.wav?s=" + encode(setting.DEFAULT))
    assert len(sound_fakes.calls) == 2 and sound_fakes.calls[-1]["setting"] == setting.DEFAULT


def test_the_files_are_kept_in_the_folder_of_the_user_and_the_newest_sixty_stay(
    people: dict, sound_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    anna_id, anna = people["anna"]
    assert excerpts.KEEP_FILES == 60
    monkeypatch.setattr(excerpts, "KEEP_FILES", 3)
    for level in range(6):
        sound = setting.SoundSetting(room=setting.RoomSetting(kind="none"), level_db=float(level))
        assert anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(sound)}").status_code == 200
    kept = sorted((paths.tmp_dir() / str(anna_id) / "sound-preview").glob("*.wav"))
    assert len(kept) == 3 and all(p.name.startswith("ref01-test-ours-") for p in kept)
    assert not list((paths.tmp_dir() / str(anna_id) / "sound-preview").glob("*.tmp"))
    assert not (
        paths.tmp_dir() / "1" / "sound-preview"
    ).exists()  # the master user's folder is not used by anna


def test_a_missing_renderer_is_503_with_its_message(
    people: dict, sound_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, anna = people["anna"]

    def broken(*_args, **_kwargs):
        raise engine.EngineError("The piano renderer (sfizz_render) is not installed")

    monkeypatch.setattr(engine, "render_wav", broken)
    answer = anna.get(f"/sound/excerpts/ref01-test/ours.wav?s={encode(DRY)}")
    assert answer.status_code == 503 and "not installed" in answer.json()["detail"]
    assert not list((paths.tmp_dir()).rglob("*.wav"))


def test_with_no_sound_folder_the_lists_are_empty(
    people: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, anna = people["anna"]
    monkeypatch.setenv("AITU_SOUND_DIR", str(tmp_path / "nothing"))
    assert anna.get("/sound/excerpts").json()["reference"] == []
    assert anna.get("/sound/excerpts/ref01-test/real.wav").status_code == 404


# ----------------------------------------------------------------------------------------- the real piano


@pytest.mark.real_sound
@pytest.mark.skipif(
    not assets.available(), reason="no sfizz_render or piano samples (AITU_SOUND_DIR)"
)
def test_a_reference_pair_with_the_real_piano(people: dict) -> None:
    _, anna = people["anna"]
    if not (assets.reference_dir() / "index.json").is_file():
        pytest.skip("no reference passages in the sound folder")
    first = excerpts.references()[0]
    sound = setting.SoundSetting(room=setting.RoomSetting(kind="none"), eq_db=setting.DEFAULT.eq_db)
    answer = anna.get(f"/sound/excerpts/{first.id}/ours.wav?s={encode(sound)}")
    audio, rate = load(answer)
    real, real_rate = load(anna.get(f"/sound/excerpts/{first.id}/real.wav"))
    assert rate == real_rate == 44_100 and len(audio) == len(real) == pytest.approx(
        first.seconds * rate, abs=2
    )
    assert np.isfinite(audio).all() and np.abs(audio).max() < 1.0
    assert lufs(audio, rate) == pytest.approx(-18.0, abs=0.7) and lufs(real, rate) == pytest.approx(
        -18.0, abs=0.7
    )
    assert np.abs(audio[:50]).max() < np.abs(audio[-rate:]).max() + 1  # something plays
    assert render.setting_version(sound)  # the key used by the cache exists
