# 10. Piano sound: checklist

## Phase 0: Install and prove (Opus 5.5 orchestrator)
- [x] 0.1 Unzip and check the bundle (96 files, 10 passages, samples 766 MB; no rooms in the bundle)
- [x] 0.2 Extract the 10 MAESTRO rooms (10 IRs, 24 kHz, 2 s; mostly an 8 ms FIR: the room uses the part after 10 ms)
- [x] 0.3 The `sfizz` stage of the backend image (built, 2.7 MB binary, full image built)
- [x] 0.4 The sound assets under `/mnt/ssd2/aimpromptu/home/sound/` (samples, rooms, reference passages; manifest comes with 1.3)
- [x] 0.5 The 10 reference renders pass length, clipping, onset and level checks (offset 0.25 ms: none applied; 0 clips; level -6.2 LUFS; EQ default measured)

## Phase 1: The engine in the backend (Opus 5.5 orchestrator)
- [ ] 1.1 Setting, pedal and MIDI modules with tests
- [ ] 1.2 Effects chain with tests
- [ ] 1.3 Assets, engine, render, cache, facade; callers and old tests
- [ ] 1.4 File format chosen by the timing rule; "Preparing the sound" state
- [ ] 1.5 Speed targets and the full test suite

## Phase 2: Settings: storage, API and page (Opus 5.5 orchestrator)
- [ ] 2.1 Table `sound_settings` and the sound API with tests
- [ ] 2.2 The Chopin excerpts
- [ ] 2.3 The Settings page
- [ ] 2.4 Browser check: save, Sheet tab with the saved setting, reference pairs

## Phase 3: The user's listening gate (Opus 5.5 orchestrator)
- [ ] 3.1 The user listened and said yes (fixes listed below)

## Phase 4: Docs and closure (Opus 5.5 orchestrator)
- [ ] 4.1 Backend, frontend and platform docs
- [ ] 4.2 Implementation README, checklist, index
- [ ] 4.3 Question about Phase 5 asked

## Phase 5: Transkun in the app (only with the user's yes)
- [ ] 5.1 Planned with the user's yes
