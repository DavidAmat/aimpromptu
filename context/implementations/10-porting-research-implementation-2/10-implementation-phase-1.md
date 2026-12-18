# Phase 1: The engine in the backend

## Result

Package `aitu-backend/src/aitu_backend/sound/`:

| File | What it does |
|---|---|
| `setting.py` | `SoundSetting` (pydantic, frozen, version 1): level_db, eq_db (7-tuple), room {kind maestro/synthetic/none, year, wet_db, rt60_s, predelay_ms, brightness}, pedal {on, up_before_ms, down_after_ms, depth}, velocity {base, top_accent, bar_accent}. `DEFAULT` ("MAESTRO hall": EQ (-5, -3, 1.5, 0, 1, 1.5, 5), room maestro 2011, wet -18). `PRESETS` (12: maestro-hall, dry, maestro-<year> x10). `canonical_json`, `setting_hash` (16 hex). |
| `pedal.py` | `bar_times_ms`, `pedal_events` (D2: down at 0; up 10 ms before each bar line, down 80 ms after; close lifts merged; with no bar lines a lift at each bass change, at most once per 1000 ms; up at the end), `velocities` (base + (v-64), top accent on the highest right-hand note of each chord, bar accent). |
| `midi.py` | `write_midi` (type 0, `TICKS_PER_MS` 20, +0.05 ms bias so events never fall on a block edge; CC20-23=127 at tick 0, CC64, notes; same-key overlaps cut), `notes_from`. |
| `engine.py` | `render_wav` (subprocess `sfizz_render -s 44100 -q 2 -b 441`), `EngineError`, `ENGINE_VERSION = "salamander-6.3/sfizz-1.2.3/chain-2"`. |
| `chunks.py` | Splits a performance > 60 s with bar lines into at most 4 chunks at bar lines; each chunk carries the pedal events until 6 s after its last note-off; chunks render in parallel and are summed at sample-exact offsets. |
| `effects.py` | gain -> 7-band zero-phase EQ (32768-tap FIR) -> room (MAESTRO IR from 10 ms on, decorrelated right channel by an all-pass; or the synthetic three-band room) at a measured wet level -> loudness normalize to -18 LUFS (BS.1770) with a soft limiter at -1 dBFS. |
| `render.py` | `render(notes, bar_ms, setting)`, `cache_key` (notes, bar lines, setting hash, ENGINE_VERSION), one background worker, states ready/preparing/failed, at most 4 sound files per part folder. |
| `assets.py`, `assets.json` | `AITU_SOUND_DIR` (default `~/sound`; compose sets `/home/app/sound`), `AITU_SFIZZ_RENDER`; manifest of 691 files, 804,228,934 bytes; `check()` 0.78 s cold, 0.006 s cached; CLI `--write-manifest`, `--check`. |
| `store.py` | (Phase 2) the setting in force: mine -> master's -> DEFAULT. |

`pdf_piece/sound.py` is a facade (`plays`, `key`, `state`, `status_of`, `failure`, `file_if_ready`, `wav_for`); the additive synth is gone.
HTTP: `GET /audio/{uuid}/file` 200 when ready, else 202 `{"state","key"}` + `Retry-After: 1`; `GET /audio/{uuid}/sound-state`;
`GET /sheet/{uuid}` has `soundKey` and `soundState`. `library/opening.py` renders the 8 s opening through the same chain (stereo
44.1 kHz WAV); its `?v=` carries 8 hex of the setting hash and engine version. `pdf_piece/piece.py`: a failed sound render is logged and
no longer fails a reading job. Frontend: `useSoundReady.ts` (poll every 1 s, "Preparing the sound…", "Try again" on failure, the old
sound stays until the new one is ready; Play mode waits at most 10 s).

## Verification

- Tests: tests/test_sound_*.py, test_pdf_piece.py, test_sheet_printed_app.py, test_classical_opening.py green on the host (with
  `AITU_SOUND_DIR` and `AITU_SFIZZ_RENDER` set; without them the real-engine tests skip). The autouse fake render lives in
  `tests/sound_fakes.py` (marker `real_sound` for the real one). Full suite (1.3): 2161 passed, 20 skipped, 1 failed:
  `test_pdf_piece_networks.py::test_the_copy_of_the_reader_is_the_lab_s` (the app copy of `fix/figuras/palos.py` and
  `fix/small/size.py` differs from the lab's: comes from 09's last commit, not from this plan).
- End-to-end (real binary): 6.2 s two-hand score -> 10.1 s audio in 0.68 s, -18.00 LUFS, peak -7.0 dBFS.
- Backend container recreated with the new image on 2026-12-18 (`sfizz_render` at /usr/local/bin, `AITU_SOUND_DIR=/home/app/sound`).

## Speed (1.5)

Profile before (Ballade No. 1, 813.8 s of audio, container): sfizz 29.2 s, EQ 16.4, room 12.9, loudness 4.2, limiter 5.0 (about 68 s;
83.5 s measured by the orchestrator on a busier machine). After: effects 1.8 s, sampler 9.0 s in 4 chunks.

| Case | Time (measured, container) |
|---|---|
| Ballade No. 1, whole, 813.7 s of audio | 11.0-11.2 s (target: 12 min in 60 s) |
| Nocturne Op. 9 No. 2, first 25.24 s | 1.6 s (target: 30 s in 3 s) |
| Nocturne Op. 9 No. 2, whole, 117.3 s | 3.5 s |

Chunked vs single dry render, difference RMS relative to the single render: Ballade -34.9 dB (near cuts -37.2), Étude Op. 10 No. 1
-37.2 (-32.8), Nocturne Op. 9 No. 2 -38.1 (-33.9); no clicks at cuts. The block size went 1024 -> 441 (with 1024 even a whole-piece
shift by 1000 ms changed the audio by -31 dB; with 441 a shifted render is bit-identical).

## The file format (1.4)

Test in Chromium 153 and Chrome 146 (12 min stereo with clicks at 10, 360, 700 s; seek 0.5 s before each; error vs WAV): FLAC
+0.1/-0.1/0 ms, AAC 192k m4a -1.8/0/0 (encoder pre-echo), Opus webm -0.7, Opus ogg -1.7. Sizes for 12 min: WAV 127 MB, FLAC 49 MB
(noise test signal; piano is smaller), AAC 17 MB, Opus 9.5 MB. **Decision (orchestrator): FLAC** (lossless, timing exact, Safari
macOS 13+ plays it). Scripts: `/tmp/claude-1000/s/604762833713/scratchpad/format-test/`.

## Findings

- `sfizz_render` writes 16-bit WAV only. Its time offset is 0.25 ms (none applied).
- `soundfile` is only a transitive dependency of the optional extras; the image has it. Add it to `pyproject.toml` if a base install
  without extras must start (not done).
