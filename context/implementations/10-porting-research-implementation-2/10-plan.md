# 10. Piano sound: implementation plan

A PDF piece of AImpromptu plays today an additive synthesis (mono, 22,050 Hz, no pedal). This plan gives it the real piano of
research plan 02 (repository `poc-research-aitu`): the Accurate-Salamander samples played by `sfizz_render`, the pedal lifted at every
bar line, an equalizer and a room, and a **Settings** page where the user tunes the sound by ear. The task is in
[`10-prompt.md`](10-prompt.md); the brief of the research is `HANDOFF.md` of `/mnt/ssd2/aitu-research/handoff/02-sound/02-sound-handoff.zip`
(unzipped at `/mnt/ssd2/aitu-research/handoff/02-sound/unzipped/`).

Branch: `feat/piano-sound` (the name the hand-off proposes).

## 0. Status

| Phase | Title | Model | Status |
|---|---|---|---|
| 0 | Install and prove | Opus 5.5 (orchestrator) | done |
| 1 | The engine in the backend | Opus 5.5 (orchestrator) | done |
| 2 | Settings: storage, API and page | Opus 5.5 (orchestrator) | done |
| 3 | The user's listening gate | Opus 5.5 (orchestrator) | done |
| 4 | Docs and closure | Opus 5.5 (orchestrator) | done |
| 5 | Transkun in the app (only with the user's yes) | Opus 5.5 (orchestrator) | not started |

Order: 0, then 1, then 2, then 3, then 4; 5 only if the user says yes at the end of 4.

## 1. How this plan works

- One orchestrator session (Opus 5.5) runs every phase, through subagents in the same session (the user's rule, `10-prompt.md`):
  Sonnet 5.5 for closed coding briefs (port a file, write a module with its tests, build an image stage), Haiku 5.5 for fixed
  commands. The orchestrator decides, checks every report with one command of its own, and is the only one who talks to the user.
- Every message to the user follows [`guideline-communication-style.md`](../../guidelines/guideline-communication-style.md), in Spanish
  with the technical terms in English. A brief to a subagent that writes text for the user cites that file by path and says to read it
  in full. Files stay in English.
- Also followed: [`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md),
  [`guideline-implementation-plans.md`](../../guidelines/guideline-implementation-plans.md),
  [`guideline-minimal-ui.md`](../../guidelines/guideline-minimal-ui.md) (the Settings page).
- Work only in `feat/piano-sound`. Commit at the end of each phase, only the files of the plan. Push or merge only when the user asks.
- Tick a box in `10-checklist.md` only when the task is verified. Notes go to `10-implementation-phase-X.md` (AI readers only).
- The user is asked only at the gate of Phase 3, for a decision that is truly the user's, or for an action only a person can do.

## 2. Rules for every phase

### 2.1 The machine and the running app

- The machine is shared: the whole machine stays at 80 % CPU, memory and GPU or less; heavy jobs one at a time, on cores 16-31
  (`taskset -c 16-31`), 4 threads; stop a job above 95 C.
- The app runs from this working tree (`aimpromptu-backend-1`, `uvicorn --reload`): **every edit under `aitu-backend/src` reloads the
  user's backend at once, and a new migration runs at once on the real database.** So: before a migration file enters `src`, run
  `make db-backup`; before the backend container is recreated (new image), check that no job runs (`docker logs --since 10m`, the job
  tables). No src edit while a browser check runs.
- Browser checks and clicks only on a temporary copy of a piece, never on a real library piece.

### 2.2 Words

- **Engine**: `sfizz_render` 1.2.3 playing `sfz_live/Accurate-SalamanderGrandPiano_flat.Recommended.sfz`.
- **Sound setting** (the "setting"): a small JSON with a `version`, the controls of D7 (preset, level, 7 EQ bands, room, pedal,
  velocity). Its hash (SHA-256 of the canonical JSON, 16 hex) is part of every cache key.
- **Render**: notes + bar lines + setting -> MIDI -> engine -> effects chain (D3) -> audio file.
- **Engine version**: a constant string in the sound module (`ENGINE_VERSION`), part of every cache key; raise it when the chain changes.
- **Sound assets**: under `AITU_CACHE_DIR` (host `/mnt/ssd2/aimpromptu/home`, container `/home/app`), folder `sound/`:
  `sound/accurate-salamander-6.3/` (the samples), `sound/rooms/` (the 10 MAESTRO IRs and `rooms.json`),
  `sound/reference-passages/` (the 10 real Chopin fragments and their MIDI). A manifest in the repo (`aitu_backend/sound/assets.json`:
  path, bytes, sha256) is checked at first use, as `pdf_piece/networks.check` does for the OCR weights. Nothing of this is in git.

### 2.3 Definitions of done shared by phases

- **Timing rule (D6)**: in the browser, the cursor stays within 20 ms of the audio at the start, the middle and the end of a piece
  (seek tests).
- **Speed targets (D6)** on the Ubuntu CPU, cores 16-31: a 30 s excerpt in 3 s or less; a 12-minute work in 60 s or less.

## 3. Decisions of the user

The decisions D1 to D8 of `HANDOFF.md` section 5 hold as written there; the user was told them in one line each on 2026-12-18 and may
change any. Decisions the orchestrator took inside them (the user may change them):

| Date | Decision | Reason |
|---|---|---|
| 2026-12-18 | D5: a new table `sound_settings` (one row per user: setting JSON, updated_at), Alembic revision 0012. The listener's own setting is used; a user with none gets the **master user's** saved setting; with none either, the app default in code. | The hand-off asks the master's setting to be the default when the app's rules allow it; the only cross-user read is this fallback, written in `07-database.md`. |
| 2026-12-18 | The pedal and accents read the right hand (`hand == 1`) as the "top voice": the highest right-hand note of each onset. | `Notes` has no voice field; PDF pieces mark hands 1 and 2. |
| 2026-12-18 | The rooms are extracted from the DDSP-Piano v2 checkpoint (not in the bundle) in a throwaway venv, then the venv is deleted. | HANDOFF section 6, Phase 0. |

## 4. Phase 0: Install and prove

**Why.** Prove that the engine runs in the image and on the samples before any app code depends on it.
**Read first:** HANDOFF.md sections 4-6; `reference-code/sfizz-build-notes.txt`, `5_1_2_sfizz.py`, `accurate_salamander.py`.
**Tasks:**
- **0.1** Unzip the bundle outside the repo and check it: 10 reference passages (FLAC + MIDI + JSON), samples 765 MB.
- **0.2** Extract the 10 MAESTRO rooms (throwaway venv; Haiku).
- **0.3** Add the `sfizz` stage to `aitu-backend/Dockerfile` and build `sfizz_render` (Sonnet).
- **0.4** Place the sound assets under `/mnt/ssd2/aimpromptu/home/sound/` and write the manifest `assets.json` (Haiku for the copy;
  the manifest file is written in Phase 1 with the module).
- **0.5** Render the 10 reference passages with no effects; check the length, no clipping, the onsets where the MIDI says (within
  10 ms after one fixed offset), the level against the real fragment (Sonnet writes the check script; outputs in
  `/mnt/ssd2/aitu-research/handoff/02-sound/phase0/`).
**Done when:** the 10 renders pass the four checks, the fixed offset of the engine is known, the rooms and samples are in place.

## 5. Phase 1: The engine in the backend

**Model:** Opus 5.5 orchestrator; Sonnet subagents. **Depends on:** 0.
**Why.** Every caller of `pdf_piece/sound.py` gets the new sound with little change.
**Read first:** `10-implementation-phase-0.md`; `pdf_piece/sound.py` and its callers (`api/audio.py:581-607`, `api/sheet.py:228,267`,
`pdf_piece/piece.py:427-507`, `library/opening.py:335-393`); `sheet/sheet/data.py:202-257` (bar lines), `pmn/notes.py`; the
reference code `performance.py`, `ddsp_eq.py`, `atlas_env.py`.
**Tasks:**
- **1.1** `aitu_backend/sound/setting.py` (the setting model, defaults, presets "MAESTRO hall" and the 10 rooms, the hash) and
  `sound/pedal.py` + `sound/midi.py` (notes + bar lines + setting -> a MIDI file with velocities, CC64 by D2, CC20-23 at 127 at time
  0), with unit tests: pedal at bar lines, with no bar lines (bass change, at most once per second), at the end; velocities and
  accents (parallel with 1.2; Sonnet).
- **1.2** `sound/effects.py`: level, the 7-band smooth zero-phase EQ (port of `ddsp_eq.py`), the room (the IR scaled to a wet level in
  dB RMS re the dry, port of `atlas_env.py` for the synthetic room), loudness normalization to -18 LUFS integrated with a soft limiter
  under -1 dBFS; tests: a known IR and EQ give the expected level per band within 0.5 dB (parallel with 1.1; Sonnet).
- **1.3** `sound/assets.py` (paths, manifest check), `sound/engine.py` (the `sfizz_render` subprocess, the fixed offset of Phase 0),
  `sound/render.py` (the chain, the cache keyed by notes, bar lines, setting hash and engine version, background renders with a
  "preparing" state), and `pdf_piece/sound.py` reduced to a facade that keeps `plays`, `key`, `wav_for` for its callers; `key` changes
  with the setting. `library/opening.py` uses the new render. Old tests updated (Sonnet).
- **1.4** The file format: measure WAV, FLAC and a compressed format (size, encode time, seek accuracy in Chromium at start, middle
  and end of a 10-minute work); choose by the timing rule (2.3). The frontend shows "Preparing the sound" while a render runs (Sonnet).
- **1.5** Speed on the targets of 2.3 and the end-to-end render of a short score; the full backend test suite on CPU (Haiku).
**Done when:** a Chopin work opened in the Sheet tab plays the new sound with the pedal, its cursor within 20 ms, and the tests pass.

## 6. Phase 2: Settings: storage, API and page

**Model:** Opus 5.5 orchestrator; Sonnet subagents. **Depends on:** 1.
**Read first:** `10-implementation-phase-1.md`; `db/models.py`, `db/migrations/versions/0011_*`, `context/07-database.md`;
`FE/layout/AppLayout.tsx`, `FE/layout/routes.ts`, `FE/App.tsx`, `FE/ui/`; `guideline-minimal-ui.md`.
**Tasks:**
- **2.1** The table `sound_settings` (revision 0012, after `make db-backup`), and the API: `GET /sound/setting`, `PUT /sound/setting`,
  `DELETE /sound/setting` (back to default), `POST /sound/preview` (an excerpt with an unsaved setting -> audio), `GET /sound/excerpts`
  (the two lists of D7), and the reference audio (`GET /sound/reference/{slug}/real`). Tests (Sonnet).
- **2.2** Choose 6 to 8 Chopin excerpts of 20 to 30 s from the library of the master user (a nocturne, a ballade, an étude, a prelude,
  a waltz, a mazurka): a file `sound/excerpts.json` with project, start and end bar (orchestrator decides; a Haiku lists candidates).
- **2.3** The page Settings (sidebar item, route `/settings`): the two lists, the controls of D7 with one plain line per term, **Save
  as my sound**, **Back to default**, the credit line of the samples (Sonnet).
- **2.4** Browser check on a copy: saving changes the setting; the Sheet tab of a Chopin work then plays with the saved setting; the
  reference pairs play at the same loudness (Sonnet, `npm run check:*` style script).
**Done when:** 2.4 passes and the page shows no error in the browser console.

## 7. Phase 3: The user's listening gate

**Depends on:** 2. The user opens Settings, listens, moves the controls, saves, then plays one or two whole Chopin works. The one
question: "does it sound like a real piano, with no gaps, and is anything wrong?". Fix what the user marks. **Done when** the user says
yes.

## 8. Phase 4: Docs and closure

**Depends on:** 3. Backend and frontend docs (engine, pedal rule, setting, cache, assets path, licences and credits), `07-database.md`
(revision 0012), `02-tech-stack.md` (the `sfizz` stage), the implementation README and checklist, the index of `context/implementations/`.
Then ask the user about Phase 5. **Done when** the docs have 0 broken links and the final message is sent.

## 9. Phase 5: Transkun in the app

Only with the user's yes at the end of Phase 4 (HANDOFF section 6). Planned then, with its own gate.

## 10. Change log

| Date | Phase | Change |
|---|---|---|
| 2026-12-18 | - | Plan written. |
| 2026-12-18 | 1 | Chunked parallel rendering added (`sound/chunks.py`): one process missed the 60 s target (83.5 s for 13.5 min). Format FLAC. |
| 2026-12-18 | 2 | The reference pairs use the pianist's own pedal and velocities; the setting's pedal and velocity controls apply only to the Chopin excerpts. Excerpts of the master's library are read by every user (second cross-user read, to write in `07-database.md` in Phase 4). |
| 2026-12-19 | 3 | Phase 3: per-piece tempo, rendered in 10-second segments, at the user's request: the speed field is a tempo that is rendered (never stretched), a preview of the first 10 s until **Save**, then the whole piece in 10-second segments that play while they are made, a loaded band on the bar, all cached. Table `piece_tempos` (revision 0013), a fixed gain of +9.0 dB and the limiter replace the per-piece loudness, `chain-3`. See [`10-implementation-phase-3-tempo.md`](10-implementation-phase-3-tempo.md). |
| 2026-12-19 | 4 | Docs written: the backend and frontend pages `piano-sound.md`, the code detail in `documentation/`, `07-database.md`, `02-tech-stack.md`, `04-local-development.md`, the README of 10 and its row in `implementations/README.md`. `soundfile` declared in `pyproject.toml`; the credit of Settings got its links. The question about Phase 5 is the orchestrator's. |
