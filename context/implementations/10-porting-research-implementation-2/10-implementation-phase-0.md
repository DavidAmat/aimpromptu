# Phase 0: Install and prove

## Result

- Bundle unzipped at `/mnt/ssd2/aitu-research/handoff/02-sound/unzipped/` (96 files). 10 reference passages (FLAC + MIDI + JSON,
  `index.json`). `assets/rooms/` was NOT in the bundle, so the rooms were extracted (0.2).
- Rooms: `/mnt/ssd2/aitu-research/handoff/02-sound/rooms/` (`maestro-<year>.wav` x10, mono float 24 kHz, 48,000 samples = 2.0 s;
  `rooms.json`). The throwaway venv was deleted. Extra packages that the extraction needed: cloudml-hypertune, google-cloud-storage,
  tensorflow-datasets, with pins protobuf<4.24, googleapis-common-protos==1.63.0, google-api-core<2.19 (TF 2.15 stays).
- Sound assets placed (2026-12-18) in `/mnt/ssd2/aimpromptu/home/sound/` (container `/home/app/sound/`):
  `accurate-salamander-6.3/` (766 MB), `rooms/` (1.9 MB), `reference-passages/` (31 files, 5.1 MB). Owner david (uid 1000), as `omr/`.

## Findings

- **The learned rooms are mostly colour, not reverb.** Measured on the 10 IRs (energy decay curve): -20 dB is reached at 7-8 ms in
  every room (the 200-tap early FIR at 24 kHz = 8.3 ms); the energy after 50 ms is -22.7 (2018) to -44.1 dB (2017) under the total.
  Decay to -40 dB: about 1.6-1.9 s for 2008, 2009, 2011, 2014, 2018; 0.3-0.6 s for 2004, 2006, 2013, 2015; 2017 has almost no tail.
  `rooms.json` RT60 values (0.008-0.33 s) measure the FIR, not the room. This agrees with consult 07 ("most of what that room adds
  is colour").
- **Decision (orchestrator):** a MAESTRO room preset uses the IR **from 10 ms on** (its late part) as the room, scaled to the wet
  level by measurement (the rule of `atlas_env.py`); the colour of the early FIR is the job of our equalizer. With the whole IR, the
  FIR would take the whole wet level and the tail would stay 20-40 dB under it, so no room would be heard. The RT60 shown on the page
  is measured on the late part (T30, extrapolated).

## The renderer (0.3)

- `aitu-backend/Dockerfile`: stage `sfizz` (python:3.12-slim-bookworm, build-essential cmake ninja-build; tarball pinned with
  `ADD --checksum=sha256:a9339eac7620d7f0f6b44bdfe860680fab73e66efad4b5f15b21198dd9436822`; only target `sfizz_render`, `-j 4`).
  No source edit was needed on Linux x86-64 with gcc. Compile 29 s. Binary 2.7 MB, links only libstdc++/libm/libgcc_s/libc.
- The final stage copies it to `/usr/local/bin/sfizz_render` **after** the `uv sync` layer (the orchestrator moved the COPY so a new
  renderer never rebuilds the Python environment). `docker compose build backend` passed; the new image has `sfizz_render` and
  ffmpeg encoders flac, aac, libopus, libmp3lame. The running container was NOT recreated in Phase 0.
- A copy of the binary runs on the host: `/mnt/ssd2/aitu-research/handoff/02-sound/bin/sfizz_render` (host tests may use it).
- `sfizz_render` writes **16-bit** stereo WAV (no option for float), and prints "Cannot set current thread scheduling parameters"
  on stderr (harmless).

## The proof (0.5)

Outputs: `/mnt/ssd2/aitu-research/handoff/02-sound/phase0/` (`report.json`, `offset.json`, `render-info.json`, renders, MIDI copies
with CC20-23); scripts in `phase0-scripts/`.
- The reference MIDIs have no CC20-23: the app's MIDI writer adds them (done in `sound/midi.py`).
- **Fixed offset:** 9 probe notes, attack minus MIDI time -0.02 to +0.91 ms, median 0.25 ms. **Decision: no offset correction.**
- 10 passages: render 2.0-3.6 s for 30-43 s of audio (about 0.07-0.08 s per audio second, one process); 0 clipped samples;
  peaks -5.4 to -21.0 dBFS.
- Onsets: render vs real with the same detector, median |diff| 5.6 ms, 86 % within 10 ms; render vs MIDI (backtracked detector)
  4.3 ms, real vs MIDI 7.3 ms. The engine is in time.
- Level: render minus real, median -6.2 LUFS (-3.8 to -10.7): the loudness normalization of the chain handles it.
- Tone, render minus real after loudness match, median of 10, dB: <125 +7.6, 125-250 +2.9, 250-500 -1.3, 500-1k -0.2, 1k-2k -1.2,
  2k-4k -1.4, >4k -5.1 (4k-8k -4.5, 8k-16k -9.0). The <125 band is +9.5 below 27.5 Hz (inaudible), +3.6 at 27-60, +7.5 at 60-125;
  the spread between passages is large there (IQR 8.4 dB).
- **Decision (orchestrator): the default EQ of "MAESTRO hall" is [-5.0, -3.0, +1.5, 0.0, +1.0, +1.5, +5.0]** (minus the medians,
  first band softened from -7.5 to -5 because most of that excess is under 27.5 Hz). Residual per passage: 2.2 dB with the measured
  EQ, 2.7 with the research's guess, 4.1 with none.
