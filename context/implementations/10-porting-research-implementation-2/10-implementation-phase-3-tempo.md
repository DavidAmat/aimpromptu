# Phase 3 (at the user's request): per-piece tempo, rendered in 10-second segments

The user asked (2026-12-19): the speed field of the Sheet tab only set `playbackRate`, so at 0.3x the browser's time-stretch made
artifacts. Classical works each have their own tempo, so the speed must be **rendered**, not stretched; deciding it must be cheap
(a preview of the first 10 s), and once decided the whole piece must be rendered in 10-second segments that play like a streaming
player, with a YouTube-like loaded band on the bar, all kept in cache. Branch `feat/piano-sound`.

## What changed

**Backend** (`aitu-backend/src/aitu_backend/`)

| File | What |
|---|---|
| `sound/segments.py` (new) | Tempo scaling (`performance`), layout of pieces and segments (`build`, `Layout`, `Piece`), `play`, `contribute` (level, EQ, room, fixed gain of one piece), `Assembler` (adds pieces into segments, limits each segment with 1024 samples of context), `render_all` (the whole in memory), `clean_tempo` |
| `sound/stream.py` (new) | The background render into `sound-<key>/seg-NNNN.flac` + `state.json`: jobs, a priority queue for 4 worker threads (one renderer process each), `start`/`request`/`progress_of`/`prune` |
| `sound/tempos.py` (new) | `piece_tempos` store: mine, then the master's, then none |
| `sound/chunks.py` | `plan_cuts`, `split_at` (cut at lifts; warm-up; cross-fade); the old `split`/`mix`/`count_for`/`cut_points` are gone |
| `sound/pedal.py` | `lift_times` (the bar times, or the bass changes), shared by the pedal rule and the cuts |
| `sound/effects.py` | `eq_fir`, `wet_scale`, `PIECE_GAIN_DB = 9.0` |
| `sound/render.py` | `render(notes, bars, setting, tempo=1.0)` is `segments.render_all`; `stream_key`; `ENGINE_VERSION` ends in `chain-3` |
| `pdf_piece/sound.py` | `plan`, `segment`, `progress`, `tempo_state`, `save_tempo`, `reset_tempo` (the facade for the routes) |
| `api/audio.py` | The routes below; `auth/dependencies.py` lists the tempo route in `READ_ROUTES` |
| `api/sheet.py` | The sheet names the sound (`soundKey`) and says `soundState: "ready"`; it no longer starts a render |
| `db/` | Table `piece_tempos` (user_id, part_id, tempo, updated_at; both foreign keys `ON DELETE CASCADE`), revision `0013` after `0012_sound_settings`, `HEAD_REVISION = "0013"` |

**Frontend** (`aitu-frontend/src/`)

| File | What |
|---|---|
| `playback/SegmentEngine.ts` (new) | Web Audio player of segments: `AudioContext({sampleRate: 44100})`, each segment decoded and started at an exact context time, clock from `getOutputTimestamp`, 1 behind / 3 ahead decoded, waits at a segment that is not made |
| `components/time/SegmentPlayer.tsx` (new) | Same props and `ScorePlayerControls` as `ScorePlayer` (score seconds), plans, polls progress, bar with the loaded band, the preview line, the status lines |
| `pages/piece/sheet/frames/SaveTempoButton.tsx`, `useSavedTempo.ts` (new) | The **Save** button beside the speed field; the saved tempo of the piece |
| `playback/ProgressBar.tsx` | Optional `bufferedRanges` |
| `pages/piece/sheet/frames/FramesSheetPage.tsx` | PDF pieces use `SegmentPlayer` (the speed field is their tempo); recordings keep `ScorePlayer` and `playbackRate`. `useSoundReady.ts` is deleted (the HTMLAudio path of PDF pieces is gone) |
| `api/audio.ts` | `soundPlan`, `soundProgress`, `soundTempo`, `saveSoundTempo`, `resetSoundTempo`, `soundSegmentUrl` |
| `scripts/check-tempo.mjs` (new), `check-piano-sound.mjs`, `check-printed-sheet.mjs` | The browser check of this phase; the two others follow the new player |

## The HTTP contract (all under `/audio/{uuid}`, USER_ROUTERS)

| Route | Answer |
|---|---|
| `GET /sound-plan?tempo=0.25..4[&retry=true]` | 200 `{key, tempo, savedTempo, tempoSource, preview, segmentSeconds (10), segmentCount, totalSeconds, playableSeconds, ready[], state, error}`. Starts the render. A `tempo` that is not the saved one is a **preview** (`preview: true`, only segment 0 is rendered, `playableSeconds` 10); the saved tempo, or no `tempo` at all (a page with no speed field: the saved tempo, else 1), is the whole piece. `state` is `ready` when what plays is made (segment 0 of a preview, all of a whole piece), else `preparing` / `failed`. 422 outside 0.25..4, 404 for a part with no sound or no notes |
| `GET /sound/{key}` | Cheap progress `{key, tempo, state, segmentCount, ready[], error}` (the page asks every 600 ms while it is made); 404 if the stream is not there |
| `GET /sound/{key}/{index}.flac` | 200 `audio/flac`, `Cache-Control: private, max-age=31536000, immutable` (exactly 441,000 samples; the last one shorter). When not made: **202** `{progress}` + `Retry-After: 1`, and its pieces go first in the queue. 404 no such stream or segment, 410 the notes or the setting changed since the plan |
| `GET /sound-tempo` | `{tempo, source}` (`mine`, `master`, or both null) |
| `PUT /sound-tempo` `{tempo}` | Saves the user's own tempo and starts the whole piece at it; answers the plan. 422 outside 0.25..4 |
| `DELETE /sound-tempo` | Forgets the user's own tempo; answers `GET /sound-tempo` |
| `GET /file` | Unchanged: the whole piece at tempo 1 in score time (`sound-<key>.flac`), now with the new chain |

The tempo route is in `READ_ROUTES` (a setting of the user, not an edit of the piece): a piece that is open read only, as the
Private Library's are, takes it.

## Decisions (the brief's, with what they came to)

1. **Storage.** `piece_tempos`, one row per (user, part); the tempo in force is mine, else the master's, else none. Tempos are kept
   to three decimals (0.65, 0.654). The part id is the key (the id the sound already uses). Revision 0013 ran on the real database
   when it landed in `src/` (backup taken before; 0 rows).
2. **Loudness.** A fixed gain of **+9.0 dB** after the room, then the existing soft limiter at -1 dBFS (`effects.PIECE_GAIN_DB`).
   Calibration: the integrated loudness of the Chopin excerpts of `sound/excerpts.json` at the default setting without any
   normalization. The file holds **7** excerpts (the brief said 17: that is the 7 plus the 10 reference pairs, which keep loudness
   matching against the real recording): nocturne Op. 9 No. 2 -26.64 LUFS, nocturne Op. 27 No. 2 -25.84, ballade Op. 38 -27.02,
   étude Op. 10 No. 3 -25.08, prélude Op. 28 No. 4 -27.74, waltz Op. 64 No. 2 -28.84, mazurka Op. 7 No. 1 -28.52: median
   **-27.02**, mean -27.10, spread 3.76 LU. Gain 9.02 dB, set to 9.0: after it the seven are -17.64, -16.84, -18.02, -16.08, -18.74,
   -19.84, -19.52 LUFS (median **-18.02**; peaks -3.95 to -2.02 dBFS: the étude is touched by the limiter). A quiet nocturne is
   now quieter than a loud ballade, as with real recordings. `ENGINE_VERSION` = `salamander-6.3/sfizz-1.2.3/chain-3`.
3. **Tempo scaling.** Every onset, length and bar time is divided by the tempo; `pedal_events` and `lift_times` then run on the
   stretched times, with their own offsets in ms (10 ms before and 80 ms after a bar line; at most one lift a second without bar
   lines: tested). **The velocities and accents are decided on the score's times** (a chord is a chord at any speed: the 20 ms
   chord window would otherwise split chords at 0.5), then follow their notes.
4. **Pieces and segments.** Render pieces are cut at the lifts of the pedal; the output is cut in exact 441,000-sample segments.
   Level, EQ (zero-phase FIR, 16,384 half taps) and room are linear and applied per piece, which is added where it belongs; a
   segment is final, and written, when every piece that reaches it (`Layout.deps`, including 1024 samples of context for the
   limiter) has been added. The soft limiter runs on each segment with 1024 samples of its neighbours: the segments joined are the
   limiter on the whole to the last bit of a float32 (one-ULP differences of the moving average), and exactly in the 16-bit files
   (test). The first piece ends at the first lift at or after **10.5 s** (the brief said 10.4: the next piece reaches back 0.37 s
   with the EQ, 20 ms with its fade and the limiter of segment 0 looks 23 ms past it, so 10.42 s is the least; tested: segment 0
   depends on piece 0 alone), later pieces about 20 s, at most 4 renderer processes together (`stream.WORKERS`); the effects of one
   piece at a time.
5. **Two things the brief did not have.** (a) **Warm-up and cross-fade.** The sampled piano is not linear (sympathetic resonance, a
   note that starts while the sound of another still dies away): chunks cut at lifts and added had a difference of -32.5 dB
   to a single render, below the -35 dB target. A piece is now *played* from the last lift at least 3 s before its cut, its
   warm-up audio is dropped, and it is joined to the piece before with a 20 ms cross-fade that **ends** at the cut (a bar line
   starts a chord: the fade must not soften its attack). The Nocturne went from -33.6 to -36.6 dB at t=1. (b) **The wet level of the
   room** (`wet_db` re the dry RMS) was measured on the whole piece; a stream cannot, so it is measured on the first piece (the
   same definition, `effects.wet_scale`), kept in `state.json`, and the other pieces wait for it (the first piece is always the
   first in the queue).
6. **Files.** `sound-<key>/seg-0000.flac`, ... and `state.json` (version, key, tempo, rate, segment samples, total samples, segment
   count, ready list, wet level, failure) in the part's `pdf/` folder; the key is `render.stream_key(cache_key, tempo)`, so it
   holds the notes, the bar lines, the setting hash, the engine version and the tempo. Segments are written to a `.tmp` and
   renamed; a restart goes on from the written ones. At most `KEEP_KEYS` = 4 unsaved streams are kept per part (newest first) plus
   the saved tempos of any user, never pruned. A new preview of a part drops the previews of that part that have not started.
7. **Queue.** Urgent (a segment asked for while it is not made: a jump forward) before the first piece of any stream and previews,
   before the whole pieces in the order they were asked for, each in time order.
8. **Player.** As the brief; plus: the Play page and the passage pages have no speed field, so they play the whole piece at the
   saved tempo, or at 1 when none is saved (a preview there would be a dead end: nothing to press Save with). `preload: "metadata"`
   (the Play page draws many parts) asks the backend nothing, and creates no `AudioContext`, until the first play. A tempo change
   in preview mode stops the sound and goes back to 0; a new key (a paste, its undo) keeps the place in the score. The cursor,
   `onTime`, `seek` and `stopAt` are in score seconds (audio times the tempo); the bar shows audio seconds (`scoreSeconds / tempo`).
9. **Sheet answer.** `soundKey` stays (it names the notes, so the player plans again when it changes); `soundState` is `"ready"`
   where there is a key: the sheet no longer starts a whole-piece render.
10. **For the checks.** With `window.__aituDebug` set, the engine is `window.__aituEngine` (`debug()`: mode, position on the audio
    clock, what is scheduled and when, stalls).

## Verification

- Backend, CPU, with the real renderer for the `real_sound` tests (cores 16-31): `CUDA_VISIBLE_DEVICES="" uv run pytest -q`:
  2234 passed, 20 skipped, 1 failed (the real-renderer tests run: the 20 skips are the same as before this phase). The one failure is the old `test_pdf_piece_networks.py::test_the_copy_of_the_reader_is_the_lab_s` (left as it was).
  New: `tests/test_sound_stream.py` (tempo scaling of notes, bars and pedal; cuts, warm-up, `Layout.deps`; the joined segments
  against the chain of a single render with a fake piano and with the real one; the limiter by segments; preview vs whole;
  priority after a seek; restart; failure and retry; pruning; the store with the master's fallback; the routes: 202 then 200,
  immutable, 404/410/422), the 0013 test in `test_database.py`, the updated old tests.
- Frontend: `npm run build` and `npm run lint` clean.
- Browser, on a temporary copy of Nocturne Op. 9 No. 2: `npm run check:tempo` 36 checks green; `check:piano-sound` 18 green;
  `check:settings` 24, `check:play` 31, `check:frames-page` and `check:printed-sheet` (with the sound variables for its host script)
  green. The copy and its tempo rows are deleted (0 rows before and after).

### The numbers

Join proof (segments joined against one single render of the same chain, relative RMS of the difference; a join is no step when
the jump between two samples at the join is not above the biggest jump round it):

| Piece | t | Pieces / segments | Difference | Biggest jump at a join / round it |
|---|---|---|---|---|
| Nocturne Op. 9 No. 2 (118 s) | 1 | 6 / 12 | **-36.6 dB** | 0.0197 / 0.0395 |
| Nocturne Op. 9 No. 2 | 0.5 (231 s) | 10 / 24 | **-38.6 dB** | 0.0082 / 0.0358 |
| Ballade No. 1 Op. 23 (815 s) | 1 | 39 / 82 | **-32.5 dB (not -35)** | 0.0187 / 0.0442 |
| pytest, two hands, 60 s, real piano | 1 | 4 / 7 | -41.4 dB | no step at any join |
| pytest, the same | 0.5 | 7 / 13 | -38.3 dB | no step at any join |

The dense Ballade does not reach -35 dB: its 39 cuts each leave a residue of the piano's non-linearity (dry audio of the pieces
against a single render: -34.4 dB with 3 s of warm-up, -34.9 with 6 s or with pieces of 40 s; the old four-piece cut had -34.9), and
the wet level taken from the first 10 s costs about 2 dB more. No click or step at any join. Longer pieces would be better and slower
to a seek; left for the user to decide with the sound.

Speed (host, cores 16-31, 4 renderer processes):

| What | Time |
|---|---|
| Preview (segment 0) of the Nocturne at t=1 / 0.5 / 0.25, from the request | 1.51 s / 1.29 s / 0.99 s (plus about 1 s the first time a process checks the sound assets) |
| In the browser: from Enter in the speed field to a playable preview at 0.5 | 1.4 s |
| In the browser: from the address to an enabled Play (no saved tempo) | 0.9 to 2.7 s |
| Ballade No. 1, t=1: 815 s of audio, 82 segments | segment 0 at 1.34 s, the last at **20.9 s** (the old whole render: 11 s; the target for 12 minutes: 60 s) |
| Ballade No. 1, t=0.5: 1624 s of audio, 163 segments | segment 0 at 1.05 s, the last at **35.3 s** |
| The render's lead over a playback that starts at once (the least of `10 k - ready_k`) | 8.2 s at t=1, 8.4 s at t=0.5 |
| A jump to 90 % right after Save at 0.25 (456 s, 46 segments), to playing there | 3.1 s |

Browser (`check:tempo`): no saved tempo: the preview line and a lighter band of exactly 10 s; the bar's total is the score's length
(112.24 s) and doubles at 0.5 (224.48 s); playback stops at 10.000 s of audio with 0 stalls; a click at 80 % of the bar is refused;
Save: the band grows 10 -> 80 -> 110 -> 180 -> 210 -> 224.5 s while it plays, never less than 8.3 s ahead of the playhead; the
joins at 10 s and 20 s are crossed with 0 stalls, the segments are scheduled exactly 10 s apart on the audio clock, and the position
advances as the wall clock does (worst difference 0.10 s between two samples); after seeks to 10, 50 and 93 % the
cursor is within 20 ms of the audio clock (gap -0.3, 0.2 and -0.2 ms there; -0.2, 0.5 and 0.4 ms in `check:piano-sound`: the line
is put where the sound stopped when it is paused); a reload plays within 0.5 s and the four segments it asks for are transferred 0 bytes (browser cache).
While it plays, the cursor trails the clock by 3 to 15 ms (one animation frame).

## Not done / for the user

- The Ballade's -32.5 dB (above). The loudness of whole works against the excerpts' -18 LUFS median is not measured (the
  calibration is the 7 excerpts, as the brief says).
- Listening: nothing here was heard by a person; the numbers say the pieces join as one render does. The warm-up and cross-fade
  (decision 5) and the 20 s pieces are the knobs if a join is audible.
- The "Loading…" line while the playhead waits at a segment is drawn but not seen in a check (the render stays ahead of the
  playback); the jump test passes through the waiting path.
- Docs of Phase 4 (`07-database.md`: revision 0013; the master's tempo is a third cross-user read) are not written.
