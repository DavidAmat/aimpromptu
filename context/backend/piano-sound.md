# The piano sound of a PDF piece

A piece read from a PDF has no recording, so the app plays it with a sampled grand piano (implementation 10, 2026-12-18 and 19):
the notes and bar lines become a MIDI performance, a sampler plays it, and an equalizer and a room finish it. The code is
`aitu_backend/sound/` and its facade `pdf_piece/sound.py`; before implementation 10 the sound was an additive synthesis (mono,
22,050 Hz, no pedal). A piece that is a recording still plays its own audio. The page that plays it is
[../frontend/piano-sound.md](../frontend/piano-sound.md); exact routes, flags and files are in
[../../documentation/services/backend/piano-sound.md](../../documentation/services/backend/piano-sound.md).

## 1. The engine

- **Accurate-Salamander Grand Piano 6.3** (a remastered Yamaha C5, `sfz_live/Accurate-SalamanderGrandPiano_flat.Recommended.sfz`)
  played by **`sfizz_render` 1.2.3**, run as a **subprocess** for each piece of a performance (`sound/engine.py`). One call writes the
  MIDI in a temporary folder, runs `sfizz_render --sfz ... --midi ... --wav ... -s 44100 -q 2 -b 441` and reads the 16-bit stereo WAV.
  Block 441 samples (10 ms) makes a note sound the same wherever it sits in a piece; quality 2; a timeout of 30 s plus 0.5 s per
  second of audio. The renderer is on time to 0.25 ms (measured), so no offset is applied.
- **The MIDI** (`sound/midi.py`) is type 0, 20 ticks to the millisecond, with every event 0.05 ms late so that none falls on a sample
  boundary. At time 0 it switches on four switches of the sample set, off by default: CC20 sampled release, CC21 hammer noise, CC22
  pedal noise, CC23 pedal resonance. A note is at least 20 ms long and ends 1 ms before the next note of its key.
- **A long piece is played in pieces, side by side** (`sound/chunks.py`, `sound/segments.py`): up to 4 renderer processes at once
  (the machine is shared). Pieces are cut at lifts of the pedal, because a lift ends every sustained note. Each is *played* from a lift
  3 s before its cut (the sampled piano is not linear), the warm-up audio is dropped, and the pieces are joined with a 20 ms
  cross-fade that ends at the cut. Speed (Ballade No. 1, 13.5 minutes of music, whole, 4 processes): 11 s.

## 2. The pedal and the loudness of the notes

A printed score has no pedal marks the OCR reads, so the pedal follows one rule (`sound/pedal.py`, decision D2 of the research):

- It goes **down at 0**, **up 10 ms before every bar line** and **down again 80 ms after it**; lifts that overlap are one longer lift;
  it goes up at the end. Depth 127 (CC64).
- A sheet with **no bar lines** lifts it at each change of the bass (the lowest note of a chord; notes within 20 ms are one chord), at
  most once a second.
- **Velocity** of a note is `base + (v - 64)` (base 64 unless the setting says otherwise). The highest **right-hand** note of each chord
  (`hand == 1`; `Notes` has no voice field) gets `top_accent` more, every note that starts within 20 ms after a bar line gets
  `bar_accent` more. Both accents are 0 by default.

## 3. The tempo and the segments

The speed field of the Sheet tab is a **tempo that is rendered, never stretched** by the browser (the research found artifacts at 0.3).
At tempo `t` (0.25 to 4, three decimals) every onset, length and bar time is divided by `t`, and the pedal rule runs on those times;
velocities and accents are decided on the score's times (a chord is a chord at any speed).

The sound is delivered as **segments of exactly 10 s** (441,000 samples at 44.1 kHz, FLAC; the last one shorter), made in the
background by `sound/stream.py` and played by the browser while the rest is still being made:

- A tempo that is **not saved** for the piece is a **preview**: only segment 0 is made (the first piece ends at the first lift at or
  after 10.5 s, so segment 0 is the work of that piece alone). It is ready in about 1 to 1.5 s, so the right tempo is found quickly.
- **Save** (`PUT .../sound-tempo`) keeps the tempo and renders the **whole piece**, piece by piece (about 20 s of audio each).
  Ballade No. 1: 815 s of audio, 82 segments, the last at 20.9 s from the request at tempo 1, 35.3 s at 0.5 (1,624 s of audio); the render
  stays at least 8 s ahead of a playback that starts at once.
- A segment that is asked for while it is not made answers `202`, and the pieces it needs go first in the queue (a jump forward).
- The effects are linear, so each piece is finished on its own and added where it belongs; the soft limiter, which is not linear,
  runs on each segment with 1,024 samples of its neighbours, so the segments joined are the limiter run on the whole. Joined against a
  single render, the difference is -36.6 dB (Nocturne Op. 9 No. 2), -38.6 dB at 0.5, and -32.5 dB on the dense Ballade (not -35); no
  click or step at any join.

The tempo of a piece is the user's own, else the master user's, else none ([../07-database.md](../07-database.md), table `piece_tempos`).

## 4. The effects chain

Order, applied to each piece (`sound/effects.py`, `sound/segments.py`):

1. **Level** (`level_db`, -12 to +12 dB).
2. **Equalizer**, 7 bands (below 125 Hz, 125-250, 250-500, 500-1k, 1k-2k, 2k-4k, above 4k), -9 to +9 dB each; a zero-phase FIR with
   16,384 taps on each side (it reaches 0.37 s back).
3. **Room**, added to the dry sound at a wet level `wet_db` (-30 to -6 dB, re the dry RMS), measured on the **first piece** and kept for
   the whole stream. A **MAESTRO hall** is the impulse response of one of ten real recordings' rooms, **from 10 ms on** (the first 8 ms are
   a coloured FIR that the equalizer does the work of); the right channel is decorrelated by an all-pass. A **made room** is a
   three-band decaying noise (`rt60_s` 0.3 to 3, `predelay_ms`, `brightness`). Or none. A 2 s tail follows the last note.
4. **A fixed gain of +9.0 dB** (`effects.PIECE_GAIN_DB`), calibrated so that the median of the seven Chopin excerpts at the default
   setting is -18 LUFS (measured -27.02 LUFS before the gain; after it -16.1 to -19.8 LUFS, median -18.02).
5. **A soft limiter** at -1 dBFS (knee 3 dB, 5 ms look-ahead).

The gain is fixed, not a per-piece loudness normalization, because a piece played in segments cannot know its whole loudness; a quiet
nocturne now sounds quieter than a loud ballade, as with real recordings. **Loudness matching to -18 LUFS (BS.1770) is used only for
the reference pairs of Settings** (a real fragment and the same one played by the app), so the two are heard at the same level.

## 5. The sound setting

One small JSON (`sound/setting.py`, version 1, frozen; an unknown field is an error): `preset`, `level_db`, `eq_db` (7), `room`
(`kind` maestro/synthetic/none, `year`, `wet_db`, `rt60_s`, `predelay_ms`, `brightness`), `pedal` (`on`, `up_before_ms`, `down_after_ms`,
`depth`), `velocity` (`base`, `top_accent`, `bar_accent`). Its **hash** is the SHA-256 of the canonical JSON (sorted keys, floats to 3
decimals), 16 hex, and it is part of every cache key.

- **Default: "MAESTRO hall"** (`DEFAULT`): level 0, EQ (-5, -3, +1.5, 0, +1, +1.5, +5) dB, room MAESTRO 2011 at -18 dB, pedal on (10 ms,
  80 ms, 127), velocity base 64. The EQ is the measured median difference between the app's piano and the 10 real MAESTRO fragments of
  the reference pairs (Phase 0), with the lowest band softened from -7.5 because most of that excess is below 27.5 Hz.
- **Presets** (12): `maestro-hall`, `dry` (no room), and `maestro-<year>` for the ten years 2004, 2006, 2008, 2009, 2011, 2013, 2014, 2015,
  2017 and 2018.
- **Which setting plays** (`sound/store.py`): the user's own row, else **the master user's row** (the default its owner chose), else
  `DEFAULT`. **Back to default** deletes the user's row, so the user falls back to the master's. A row that no longer passes the model
  counts as none. The master's row is read by other users: a cross-user read, written in [../07-database.md](../07-database.md).
- A **Chopin excerpt** of Settings uses the whole setting (pedal and velocity too); a **reference pair** uses the pianist's own pedal and
  velocities and only the tone (level, EQ, room).

## 6. The cache

All files are derived and safe to delete; nothing is stored in the database but the setting and the tempos.

| What | Where | Name |
|---|---|---|
| Whole piece at tempo 1 (`GET /audio/{uuid}/file`) | `tmp/<owner>/<part>/pdf/` | `sound-<key>.flac`; the 4 newest kept |
| Segments of a stream | the same folder | `sound-<stream_key>/seg-NNNN.flac` and `state.json`; the 4 newest unsaved streams kept, plus the saved tempos of any user (never pruned); a new preview drops the previews that have not started |
| Excerpts of Settings | `tmp/<user>/sound-preview/` | named by the excerpt and the setting; the 60 newest |
| Opening of a Classical work | `tmp/<user>/<part>/opening/` | its version carries 8 hex of the setting and engine version |

- **`key`** = first 16 hex of SHA-256 over the live notes (onset, length, key, velocity, hand), the bar times, the setting hash and
  **`ENGINE_VERSION`** = `salamander-6.3/sfizz-1.2.3/chain-3`. **`stream_key`** = 16 hex of `key | tempo (3 decimals) | segment length`.
  A segment of a key never changes, so the browser keeps it for good (`immutable`).
- **Raise `ENGINE_VERSION` when the chain changes** (the samples, the renderer, any effect): every cached sound is then made again.
  `chain-2` was the per-piece loudness; `chain-3` is the fixed gain and the segments.
- Segments are written to a `.tmp` and renamed; a restart goes on from the written ones. A change of the notes, the bar lines or the
  setting makes another key: the old stream answers `410` and the page plans again.

## 7. The routes

Under `/audio/{uuid}`: `sound-plan`, `sound/{key}`, `sound/{key}/{index}.flac`, `sound-tempo` (GET, PUT, DELETE), `file` and
`sound-state`; under `/sound`: `setting` (GET, PUT, DELETE) and `excerpts`. The `/audio` ones answer 404 for a part that plays no piano sound. The tempo routes are in `READ_ROUTES`: a tempo is a
setting of the user, not an edit of the piece, so a piece open read only takes it. All in
[the detail page](../../documentation/services/backend/piano-sound.md).

## 8. The assets, outside git

The samples (766 MB), the 10 rooms (1.9 MB) and the 10 reference passages (5.1 MB) are big and live in one folder, **`AITU_SOUND_DIR`**
(default `~/sound`): `/home/app/sound` in the container (compose sets it; it is inside the mount of `AITU_CACHE_DIR`), and
`/mnt/ssd2/aimpromptu/home/sound` on this machine. `sound/assets.json` lists **691 files, 804,228,934 bytes**, each with its size and
SHA-256; `assets.check()` compares sizes first and the SHA-256 once per file state (0.78 s cold, 0.006 s after) and says in plain words
what to copy again. `python -m aitu_backend.sound.assets --check` runs it; `--write-manifest` writes the list from the folder.

The renderer is a binary of the backend image (`/usr/local/bin/sfizz_render`). **`AITU_SFIZZ_RENDER`** names another one for a script
or a test on the host (here `/mnt/ssd2/aitu-research/handoff/02-sound/bin/sfizz_render`). Without the samples or the renderer the
real-engine tests skip, and a render fails with a message that says which is missing.

## 9. Licences and credits

- **Accurate-Salamander 6.3 is CC-BY 3.0** (its `README.txt`; the research's report said 4.0 from archive metadata, which is wrong). It
  must be **credited**: the Settings page shows "Piano samples: Accurate-Salamander Grand Piano 6.3 (Accurate-Salamander Project, from the
  Salamander Grand Piano V3 by Alexander Holm), CC-BY 3.0", with links, and this page says so. The samples are not in git.
- The **MAESTRO-derived fragments** (the 10 reference passages) and the **learned rooms** (extracted from the DDSP-Piano v2 checkpoint
  trained on MAESTRO) are CC BY-NC-SA 4.0: fine in this private, non-commercial app, **never redistributed and never in git**.
- **sfizz** is BSD-2, built from source into the image ([../02-tech-stack.md](../02-tech-stack.md)).

## Where to look deeper

- The page, the player and the Save button: [../frontend/piano-sound.md](../frontend/piano-sound.md)
- Routes, flags, files, key formulas: [../../documentation/services/backend/piano-sound.md](../../documentation/services/backend/piano-sound.md)
- The tables `sound_settings` and `piece_tempos`: [../07-database.md](../07-database.md)
- The PDF reader that makes the notes: [pdf-reader.md](pdf-reader.md)
- The plan and the numbers of each phase: [../implementations/10-porting-research-implementation-2/README.md](../implementations/10-porting-research-implementation-2/README.md)
