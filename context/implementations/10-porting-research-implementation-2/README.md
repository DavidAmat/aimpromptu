# 10-porting-research-implementation-2

**State (2026-12-19): Phases 0 to 4 done on the branch `feat/piano-sound`, not merged into `master` yet. Phase 5 (Transkun in the app) is planned only with the user's yes.** The real piano sound of
the app, migrated from research plan 02 (`poc-research-aitu`, hand-off HANDOFF.md): a piece read from a PDF no longer plays an additive
synthesis (mono, 22,050 Hz, no pedal) but the **Accurate-Salamander** grand piano played by `sfizz_render`, with the pedal lifted at every
bar line, an equalizer and a room, a **Settings** page where the user tunes the sound by ear, and (at the user's request, in Phase 3) a
**tempo of its own for each piece**, rendered and never stretched, delivered in 10-second segments that play while they are made.

## What it did

- **The engine** (Phase 0, 1): `sfizz_render` 1.2.3 built from source in a stage of the backend image; `aitu_backend/sound/` (setting, pedal
  rule, MIDI, renderer subprocess, effects chain, cache, assets with a manifest of 691 files). Rendered the ten reference passages: the engine
  is on time to 0.25 ms, no clipped sample, onsets within 10 ms in 86 % of cases. The default equalizer of "MAESTRO hall" is the
  measured difference between the app's piano and the real fragments. A 13.5-minute Ballade renders in 11 s (target 60 s); a 25 s excerpt in
  1.6 s (target 3 s). The sound file is FLAC (seek error 0.0 ms in the Sheet tab).
- **Settings** (Phase 2): table `sound_settings` (revision 0012), the `/sound` API, and the page `/settings` for every user: ten real
  recordings against the same performance by the app, seven Chopin excerpts, the controls, **Save as my sound**, **Back to default**, and the
  credit that the CC-BY 3.0 samples ask for. The saved setting is used by the Sheet tab, Play mode and the openings of Classical.
- **The listening gate** (Phase 3): the user listened on 2026-12-19 and said "suena bien, sin huecos". The one thing asked was the tempo.
- **A tempo of its own** (Phase 3): the speed field of a PDF piece is a tempo rendered by the backend (notes last twice as long at 0.5),
  a **preview** of the first 10 s until **Save**, then the whole piece in 10-second segments (table `piece_tempos`, revision 0013), a loaded
  band on the bar like a video player, all cached. Ballade No. 1 at tempo 1: segment 0 in 1.3 s, the whole piece (815 s of audio) in
  20.9 s; at 0.5 (1,624 s) in 35.3 s. Joined against a single render: -36.6 dB (Nocturne), -32.5 dB (the dense Ballade). Browser check
  `check:tempo`: 36 checks green, 0 stalls at the joins, cursor within 20 ms of the audio clock.
- **Docs and closure** (Phase 4): [`context/backend/piano-sound.md`](../../backend/piano-sound.md),
  [`context/frontend/piano-sound.md`](../../frontend/piano-sound.md), the code detail
  [`documentation/services/backend/piano-sound.md`](../../../documentation/services/backend/piano-sound.md), the two tables and the three
  reads of the master user's data in [`07-database.md`](../../07-database.md), the `sfizz` stage and the licences in
  [`02-tech-stack.md`](../../02-tech-stack.md), the new checks and the assets in [`04-local-development.md`](../../04-local-development.md);
  `soundfile` declared in `pyproject.toml`; links on the credit of the Settings page.

Tests at the end: backend 2,234 passed, 20 skipped, 1 failed (`test_pdf_piece_networks.py::test_the_copy_of_the_reader_is_the_lab_s`, from
09's last commit, not from this plan); `npm run build` and `npm run lint` clean; browser checks `check:piano-sound` 18, `check:settings` 24,
`check:tempo` 36, `check:play` 31 green.

## Left open

- **Phase 5, Transkun in the app**, only with the user's yes.
- The dense Ballade joins at -32.5 dB, not -35 dB (no click or step at any join); longer pieces would be better and slower to a seek.
- The loudness of whole works against the excerpts' -18 LUFS median is not measured; the gain of +9.0 dB is calibrated on seven excerpts.
- The branch `feat/piano-sound` is merged into `master` and pushed only after the user's OK.

## Files

| File | What it is |
|---|---|
| [`10-prompt.md`](10-prompt.md) | The user's request |
| [`10-plan.md`](10-plan.md) | **The plan**: the rules, the decisions of the user, the phases and the change log |
| [`10-checklist.md`](10-checklist.md) | THE status lookup |
| [`10-implementation-phase-0.md`](10-implementation-phase-0.md) | Phase 0 notes: the rooms, the renderer in the image, the proof, the default equalizer |
| [`10-implementation-phase-1.md`](10-implementation-phase-1.md) | Phase 1 notes: the modules of `sound/`, the speed, the file format |
| [`10-implementation-phase-2.md`](10-implementation-phase-2.md) | Phase 2 notes: the Chopin excerpts, the table, the API, the page |
| [`10-implementation-phase-3-tempo.md`](10-implementation-phase-3-tempo.md) | Phase 3 notes: the per-piece tempo and the segments: the HTTP contract, the decisions, the numbers |
