# 10. Piano sound: checklist

## Phase 0: Install and prove (Opus 5.5 orchestrator)
- [x] 0.1 Unzip and check the bundle (96 files, 10 passages, samples 766 MB; no rooms in the bundle)
- [x] 0.2 Extract the 10 MAESTRO rooms (10 IRs, 24 kHz, 2 s; mostly an 8 ms FIR: the room uses the part after 10 ms)
- [x] 0.3 The `sfizz` stage of the backend image (built, 2.7 MB binary, full image built)
- [x] 0.4 The sound assets under `/mnt/ssd2/aimpromptu/home/sound/` (samples, rooms, reference passages; manifest comes with 1.3)
- [x] 0.5 The 10 reference renders pass length, clipping, onset and level checks (offset 0.25 ms: none applied; 0 clips; level -6.2 LUFS; EQ default measured)

## Phase 1: The engine in the backend (Opus 5.5 orchestrator)
- [x] 1.1 Setting, pedal and MIDI modules with tests (46 tests)
- [x] 1.2 Effects chain with tests (EQ error at most 0.38 dB, wet level exact, LUFS within 0.003)
- [x] 1.3 Assets, engine, render, cache, facade; callers and old tests (manifest 691 files; 202 while preparing)
- [x] 1.4 File format chosen by the timing rule; "Preparing the sound" state (FLAC; seek error 0.0 ms in the Sheet tab)
- [x] 1.5 Speed targets and the full test suite (13.5-min Ballade in 11.2 s, 25 s in 1.6 s; suite green but 1 failure from 09: the reader copy differs from the lab)

## Phase 2: Settings: storage, API and page (Opus 5.5 orchestrator)
- [x] 2.1 Table `sound_settings` and the sound API with tests (revision 0012 live, 0 rows; 34 tests)
- [x] 2.2 The Chopin excerpts (7 works, about 25 s each)
- [x] 2.3 The Settings page (check:settings green)
- [x] 2.4 Browser check: save, Sheet tab with the saved setting, reference pairs (check:piano-sound green on a copy; setting row removed after)

## Phase 3: The user's listening gate (Opus 5.5 orchestrator)
- [x] 3.1 The user listened and said yes on 2026-12-19: "suena bien, sin huecos" (the only fix asked was the per-piece tempo, 3.2)
- [x] 3.2 Per-piece tempo, rendered in 10-second segments (at the user's request): table `piece_tempos` (0013), segments in the backend, `SegmentPlayer`, Save, loaded band (preview in 1.0-1.5 s; Ballade No. 1 whole in 20.9 s at t=1, 35.3 s at t=0.5; join -36.6 / -38.6 dB on the Nocturne, -32.5 dB on the Ballade; backend 2234 passed; `check:tempo` 36 green; notes in `10-implementation-phase-3-tempo.md`)

## Phase 4: Docs and closure (Opus 5.5 orchestrator)
- [x] 4.1 Backend, frontend and platform docs (`backend/piano-sound.md`, `frontend/piano-sound.md`, `documentation/services/backend/piano-sound.md`; `07-database.md` 0012, 0013 and the three cross-user reads; `02-tech-stack.md` sfizz stage and licences; `04-local-development.md` checks and assets; `soundfile` declared; links on the Settings credit)
- [x] 4.2 Implementation README, checklist, index (`README.md` of 10, row in `implementations/README.md`, `00-index.md`; link check 0 broken)
- [ ] 4.3 Question about Phase 5 asked

## Phase 5: Transkun in the app (only with the user's yes)
- [ ] 5.1 Planned with the user's yes
