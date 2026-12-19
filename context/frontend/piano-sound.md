# The piano sound in the page: Settings, the segment player and Save

Implementation 10. The sound itself, the pedal and the effects are made by the backend
([../backend/piano-sound.md](../backend/piano-sound.md)); this page is what the user sees and does.

## 1. Settings (`/settings`)

`pages/settings/` (`SettingsPage`, `ExcerptLists`, `SoundControls`, `useExcerptPlayer`, `words`); route `ROUTES.settings`; the sidebar item
**Settings** sits last, just above the user menu, for **every signed-in user** (not only the master user). It is where the user tunes
the piano sound by ear and saves it; every PDF piece the user plays afterwards uses it.

- **Two lists of excerpts**, both playing with the setting that is on the page, saved or not:
  - **Real against ours**: ten real MAESTRO fragments, each with **Real** and **Ours** buttons (the same performance as the app plays
    it, with the pianist's own pedal and velocities, so only the tone of the setting counts). Both at -18 LUFS. **Ours** after **Real**
    of the same row starts where **Real** was, to compare by ear. A **Use the room of** (the year) button on a row sets the room to the hall of that fragment's recording.
  - **How the app plays Chopin**: seven excerpts of about 25 s of Chopin works of the master user's Classical library, played as the Sheet
    tab plays them (pedal rule and velocities of the setting apply). Read by every user: a work that is not in that library is left out.
- **The controls** (`SoundControls`, one plain line under each title): Preset (12), Level, Equalizer (7 bands), Room (MAESTRO hall, Made
  room, None; year, room level; rings for, brightness and delay for a made room), Pedal (on or off, lifted before the bar line, down
  again after, depth), Notes (base velocity, top voice accent, bar accent). The controls change only the setting held by the page, so
  nothing is saved by moving them, and the audio of a new setting shows **Preparing…** on the button until it plays.
- **Save as my sound** keeps the setting (`PUT /sound/setting`), **Back to default** forgets it (`DELETE`): the user then plays with the
  master user's saved setting, or the app's default. The page says which one it is ("Your saved sound" or "The default sound") and shows
  **Not saved** when the controls differ from it.
- **The credit** is a small line at the bottom: "Piano samples: Accurate-Salamander Grand Piano 6.3 (Accurate-Salamander Project, from the
  Salamander Grand Piano V3 by Alexander Holm), CC-BY 3.0. Rooms learned by DDSP-Piano on MAESTRO recordings (non-commercial)." The
  project name and the licence are links. CC-BY 3.0 asks for this credit; keep it when the page changes.

## 2. Who plays what

| Page | Plays | Speed field |
|---|---|---|
| The Sheet tab of a **PDF piece** (`frames/FramesSheetPage.tsx`, `sheet.soundKey` is a string) | `SegmentPlayer` | Yes: it is the piece's **tempo**, rendered; with **Save** |
| Play mode and the page of a passage showing a PDF piece (the same `FramesSheetPage`, with `playView` or `passageView`) | `SegmentPlayer`, headless in Play mode | No: it plays the whole piece at the saved tempo, or 1 when none is saved (a preview there would be a dead end: nothing to press Save with) |
| The Sheet tab of a **recording** (`soundKey === null`) | `ScorePlayer` (`components/time/ScorePlayer.tsx`), an `<audio>` element | Yes: `playbackRate` (the pitch stays), as in [sheet-page.md](sheet-page.md) section 8 |

`ScorePlayer` is untouched; `SegmentPlayer` has its props and its `ScorePlayerControls` handle (`controlsRef`), so the page, Play mode and the
cursor do not know which one is under them. The old poll hook (it polled "Preparing the sound…" for the old single file) is gone.

## 3. SegmentPlayer and SegmentEngine

`components/time/SegmentPlayer.tsx` plans, polls and draws; `playback/SegmentEngine.ts` plays.

- **The plan.** On opening, and when the tempo or the saved tempo changes, the player asks `GET /audio/{uuid}/sound-plan?tempo=` and gets
  the key, the segment count and whether it is a **preview**. It then asks the cheap progress route every 600 ms while segments are
  being made.
- **The engine** (Web Audio): an `AudioContext({sampleRate: 44100})`, so nothing is resampled. Each 10-second FLAC segment is fetched and
  decoded, and started with an `AudioBufferSourceNode` at an exact context time (segment `k` at `start + 10 k`): gapless and as exact as
  the sample clock. The position comes from `getOutputTimestamp` (the sample leaving the speakers now, latency included), never from a
  timer. One segment behind and three ahead stay decoded; the others come back from the browser's cache (the address holds the key and the
  backend answers `immutable`). A segment that is not made answers 202: the engine asks again every 400 ms, the backend renders it first,
  and the playhead waits (**Loading…**) and goes on when it arrives. No `AudioContext` is made, and the backend is asked nothing, until
  the first play when `preload` is `"metadata"` (Play mode draws many parts).
- **Score seconds against audio seconds.** The page, the cursor, `onTime`, `seek` and `stopAt` are in **seconds of the score**. The
  audio is the score's seconds **divided by the tempo**, so a 112 s nocturne is a bar of 4:00 at tempo 0.5 (224.48 s). The timestamps
  of the bar (00:04, 00:08, ...) expand with the tempo. The cursor stays within 20 ms of the audio clock after a seek at the start, the
  middle and the end (measured: 0.2 to 0.5 ms; while playing it trails by one animation frame, 3 to 15 ms).
- **The loaded band.** `ProgressBar` has an optional `bufferedRanges`: a lighter band, as in a video player, over the stretches the backend
  has made. In a preview it is exactly 10 s; after **Save** it grows ahead of the playhead (10, 80, 110, 180 ... of 224.5 s) and, measured,
  never less than 8 s ahead of it.
- **Preview mode.** With a tempo that is not saved, the player plays only the first 10 s of audio, then stops (no stall); a click on the
  bar past 10 s is refused; the line "Preview: plays the first 10 s. Save plays the whole piece." is shown. Changing the field stops the
  sound and goes back to 0 with a new preview (ready in about 1.4 s from Enter). A new key (a paste or its undo) keeps the place in the
  score.
- **States:** **Preparing the sound…** until the first segment is made; **Loading…** while the playhead waits; **The sound could not be
  made** with **Try again** after a failed render; a warning when the browser refuses to start.

## 4. The Save tempo button

`pages/piece/sheet/frames/SaveTempoButton.tsx` beside the speed field (the header and the floating bar), only for a PDF piece that is not
on a passage page. `useSavedTempo.ts` reads the saved tempo when the Sheet tab opens (the field starts at it) and saves it.

1. The user types a speed (0.25 to 4: `0.7`, `0.65`, `1`, `0.25`). That tempo is **rendered**, not stretched: the notes last twice as long at 0.5.
2. Only the first 10 s are made (a **preview**), so trying another number costs about a second.
3. **Save** keeps that tempo for the piece (`PUT /audio/{uuid}/sound-tempo`) and the whole piece is rendered in 10-second segments that play
   while they are made. The button reads **Saved** (disabled, with a check) while the field equals the saved tempo, **Saving…** while it
   works. The decision is the user's own; a user with none for that piece gets the master user's, else a preview.
4. Segments are cached on the backend, so coming back to the piece at that tempo is immediate: after a reload it plays within 0.5 s and
   the browser asks the network for nothing.

## 5. Checks

`npm run check:piano-sound`, `check:settings` and `check:tempo` ([../04-local-development.md](../04-local-development.md) section 5);
`check:play` and `check:frames-page` follow the player.

## Where to look deeper

- The backend of all this: [../backend/piano-sound.md](../backend/piano-sound.md)
- The Sheet page, its header and the speed field of a recording: [sheet-page.md](sheet-page.md)
- Play mode: [play-mode.md](play-mode.md); the routes of the shell: [pages.md](pages.md)
- The numbers of the tempo phase: [../implementations/10-porting-research-implementation-2/10-implementation-phase-3-tempo.md](../implementations/10-porting-research-implementation-2/10-implementation-phase-3-tempo.md)
