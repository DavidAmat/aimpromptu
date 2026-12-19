# The piano sound (code detail)

> Context: [context/backend/piano-sound.md](../../../context/backend/piano-sound.md) (what it is and why). Implementation 10.

The package is `aitu-backend/src/aitu_backend/sound/`; `pdf_piece/sound.py` is the facade the routes use.

## 1. The modules

| File | What |
|---|---|
| `setting.py` | `SoundSetting` (pydantic, frozen, `extra="forbid"`, version 1), `DEFAULT`, `PRESETS`, `canonical_json`, `setting_hash` |
| `pedal.py` | `bar_times_ms`, `lift_times`, `pedal_events`, `velocities`; `CHORD_MS = 20`, `MIN_LIFT_GAP_MS = 1000` |
| `midi.py` | `write_midi` (type 0, `TICKS_PER_MS = 20`, `BIAS_TICKS = 1`, CC20-23 at 127 at tick 0), `notes_from`, `note_spans`; `MIN_NOTE_MS = 20`, `SAME_KEY_GAP_MS = 1` |
| `engine.py` | `render_wav` (the `sfizz_render` subprocess), `EngineError`, `ENGINE_VERSION`, `SAMPLE_RATE = 44100`, `BLOCK_SIZE = 441`, `QUALITY = 2` |
| `chunks.py` | `plan_cuts`, `split_at`: the pieces of a long performance; `FIRST_CUT_MS = 10500`, `CHUNK_MS = 20000`, `WARM_MS = 3000`, `FADE_MS = 20`, `PEDAL_TAIL_MS = 6000` |
| `effects.py` | `gain`, `equalize` / `eq_fir`, `add_room` / `wet_scale`, `maestro_room_ir`, `synthetic_room_ir`, `loudness_lufs`, `soft_limit`, `normalize`, `PIECE_GAIN_DB = 9.0` |
| `segments.py` | `performance` (tempo scaling), `build` (`Layout`, `Piece`), `play`, `contribute`, `Assembler`, `render_all`, `clean_tempo`; `SEGMENT_S = 10`, `CONTEXT = 1024`, `MIN_TEMPO = 0.25`, `MAX_TEMPO = 4.0` |
| `stream.py` | The background render into `sound-<key>/seg-NNNN.flac` + `state.json`: `start`, `request`, `progress_of`, `prune`; `WORKERS = 4`, `KEEP_KEYS = 4` |
| `render.py` | `render` (the whole in memory), `cache_key`, `stream_key`, `setting_version`, `ensure` / `make_now` (the one background worker for the whole-piece file), `write_audio`; `KEEP_FILES = 4` |
| `store.py` | The setting in force: mine, then the master's, then `DEFAULT`; `save`, `reset`, `default_for` |
| `tempos.py` | The tempo in force for a piece: mine, then the master's, then none; `save`, `reset`, `saved_by_anyone` |
| `excerpts.py`, `excerpts.json` | The two lists of Settings and their audio; `KEEP_FILES = 60`, `EXCERPTS_VERSION = "e1"` |
| `assets.py`, `assets.json` | `sound_dir`, `sfizz_binary`, `sfz_path`, `room_path`, `reference_dir`, `check`, `write_manifest` |

## 2. The renderer command

```text
sfizz_render --sfz <AITU_SOUND_DIR>/accurate-salamander-6.3/sfz_live/Accurate-SalamanderGrandPiano_flat.Recommended.sfz \
             --midi performance.mid --wav performance.wav -s 44100 -q 2 -b 441
```

The renderer writes a 16-bit stereo WAV (no float option) and prints "Cannot set current thread scheduling parameters" on stderr on
every run (harmless; left out of error messages). Timeout: 30 s + 0.5 s x (seconds of music + 10). The binary is found at
`AITU_SFIZZ_RENDER`, else `sfizz_render` on the `PATH`.

## 3. The routes

All except the first block need a session (`USER_ROUTERS`). `{uuid}` is the id of a part.

### 3.1 `/audio/{uuid}` (`api/audio.py`)

| Route | Answer |
|---|---|
| `GET /sound-plan?tempo=0.25..4[&retry=true]` | 200 `{key, tempo, savedTempo, tempoSource, preview, segmentSeconds (10), segmentCount, totalSeconds, playableSeconds, ready[], state, error}`. Starts the render. A `tempo` that is not the saved one is a **preview** (`preview: true`, only segment 0 rendered, `playableSeconds` 10); the saved tempo, or no `tempo` (the saved one, else 1), is the whole piece. `state` is `ready` when what plays is made, else `preparing` / `failed`. 422 outside 0.25..4; 404 for a part with no sound or no notes |
| `GET /sound/{key}` | Cheap progress `{key, tempo, state, segmentCount, ready[], error}`; the page asks every 600 ms while it is made. 404 if the stream is not there |
| `GET /sound/{key}/{index}.flac` | 200 `audio/flac`, `Cache-Control: private, max-age=31536000, immutable`, exactly 441,000 samples (the last shorter). Not made: **202** `{progress}` + `Retry-After: 1`, and its pieces go first in the queue. 404 no such stream or segment (pruned), 410 the notes or the setting changed since the plan |
| `GET /sound-tempo` | `{tempo, source}` (`mine`, `master`, or both null) |
| `PUT /sound-tempo` `{tempo}` | Saves the user's own tempo, starts the whole piece at it, answers the plan. 422 outside 0.25..4 |
| `DELETE /sound-tempo` | Forgets the user's own tempo; answers `GET /sound-tempo`. `auth/dependencies.py` lists the three in `READ_ROUTES` (a setting of the user, so a piece open read only takes it) |
| `GET /file` | A PDF piece: the whole piece at tempo 1, `sound-<key>.flac` (`audio/flac`, `no-cache`); **202** `{state, key}` + `Retry-After: 1` while it is made (a failed render is tried again by this request); 404 with no notes |
| `GET /sound-state` | `{state: ready|preparing|failed, key[, error]}` |

`GET /sheet/{uuid}` has `soundKey` (it names the notes and the bar lines; the page plans again when it changes) and `soundState: "ready"`
where there is a key: it no longer starts a render. A piece that is a recording has `soundKey: null`.

### 3.2 `/sound` (`api/sound.py`)

| Route | Answer |
|---|---|
| `GET /sound/setting` | `{setting, source: mine|master|default, default, presets}` |
| `PUT /sound/setting` | Saves the body (a `SoundSetting`; 422 when invalid) as the user's own; answers the setting and its source |
| `DELETE /sound/setting` | Forgets the user's row; answers the setting now in force |
| `GET /sound/excerpts` | `{reference: [{id, work, year, seconds, texture}], chopin: [{id, title, genre, seconds}]}` |
| `GET /sound/excerpts/{id}/ours.wav?s=` | The excerpt as the app plays it. `s` is the base64url of the canonical JSON of a setting (unsaved ones too; `Cache-Control: immutable`, the same address always the same audio); without `s`, the setting in force (`no-cache`). 422 for a bad `s`, 404 unknown excerpt, 503 when the piano cannot play |
| `GET /sound/excerpts/{id}/real.wav` | The real fragment of a reference pair; 404 for a Chopin excerpt |

## 4. The files

```text
tmp/<owner>/<part>/pdf/
  sound-<key>.flac                     the whole piece at tempo 1 (4 newest)
  sound-<stream_key>/seg-0000.flac ...  segments of a stream (16-bit stereo 44.1 kHz FLAC, 10.000 s)
  sound-<stream_key>/state.json         version, key, tempo, rate, segment_samples, total_samples, segment_count, ready[], wet, failed
tmp/<user>/sound-preview/              excerpts of Settings (60 newest)
tmp/<user>/<part>/opening/             the opening of a Classical work (svg and wav)
```

`state.json` is written after each segment; segments go to a `.tmp` and are renamed. `key` and `stream_key`:

```text
key       = sha256( on_ms f64 | len_ms f64 | midi i64 | velocity u8 | hand i8 | bar_ms f64 | setting_hash | ENGINE_VERSION )[:16]
stream_key = sha256( f"{key}|tempo={tempo:.3f}|segments=10" )[:16]
setting_hash = sha256( canonical JSON of the setting )[:16]      # sorted keys, no spaces, floats to 3 decimals
setting_version = sha256( setting_hash + ENGINE_VERSION )[:8]    # opening versions and file URLs
```

`ENGINE_VERSION = "salamander-6.3/sfizz-1.2.3/chain-3"`. Raise it when the samples, the renderer or the chain change.

## 5. The settings of the environment

| Name | Meaning |
|---|---|
| `AITU_SOUND_DIR` | The folder of the sound assets; default `~/sound`. `compose.yaml` sets `/home/app/sound` (inside the mount of `AITU_CACHE_DIR`, host `/mnt/ssd2/aimpromptu/home`, so the host folder is `/mnt/ssd2/aimpromptu/home/sound`) |
| `AITU_SFIZZ_RENDER` | The `sfizz_render` binary; default the one on the `PATH` (the image has `/usr/local/bin/sfizz_render`). Needed by a script or a test run on the host |

The folder holds `accurate-salamander-6.3/` (the manifest covers its `48khz24bit/` and `sfz_live/`), `rooms/` (`maestro-<year>.wav`,
10 files, mono float 24 kHz, 2.0 s, and `rooms.json`) and `reference-passages/` (`index.json` and, for each of ten passages, `-real.flac`,
`-performance.mid` and `-performance.json`). `assets.json` lists 691 files, 804,228,934 bytes (`path`, `bytes`, `sha256`).

```bash
cd aitu-backend
AITU_SOUND_DIR=/mnt/ssd2/aimpromptu/home/sound uv run python -m aitu_backend.sound.assets --check
AITU_SOUND_DIR=... uv run python -m aitu_backend.sound.assets --write-manifest     # after a change of the folder
```

## 6. The tables

`sound_settings` (revision 0012: `user_id` PK, FK users CASCADE; `setting` JSON; `updated_at`) and `piece_tempos` (revision 0013:
`user_id` and `part_id` PK, FKs CASCADE; `tempo` float, three decimals; `updated_at`). Their cross-user reads are in
[context/07-database.md](../../../context/07-database.md).

## 7. The image

`aitu-backend/Dockerfile`, stage `sfizz` (`python:3.12-slim-bookworm`, `build-essential cmake ninja-build`): the sfizz 1.2.3 source
tarball, `ADD --checksum=sha256:a9339eac7620d7f0f6b44bdfe860680fab73e66efad4b5f15b21198dd9436822`, `cmake -G Ninja` with every plugin
off and `-DSFIZZ_RENDER=ON`, built with `--target sfizz_render` (`-j 4`, 29 s, a 2.7 MB binary that links only libstdc++, libm, libgcc_s
and libc). The final stage copies it to `/usr/local/bin/sfizz_render` **after** the `uv sync` layer, so a new renderer never rebuilds
the Python environment.

## 8. Tests

`tests/test_sound_settings.py` (setting, store, the `/sound` routes), `test_sound_pedal_midi.py`, `test_sound_effects.py`,
`test_sound_render.py`, `test_sound_stream.py` (tempo scaling, cuts, the joined segments against a single render, the limiter by
segments, preview and whole, priority after a seek, restart, failure, pruning, the routes), `test_database.py` (0012, 0013). The
autouse fixture of `tests/conftest.py` replaces the piano with the fake of `tests/sound_fakes.py`; a test marked **`real_sound`** uses
the real renderer and needs `AITU_SOUND_DIR` and `AITU_SFIZZ_RENDER` (it skips without them).
