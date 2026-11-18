# 07, Phase 7: The PDF piece in the backend

Date: 2026-11-18. Audience: the agents of Phases 8 to 10 (technical). Status: **done**; decision point 7 taken with the
user (2026-11-18, section 2). Plan: [`07-plan.md`](07-plan.md) section 4.4; checklist: [`07-checklist.md`](07-checklist.md),
Phase 7. Branch `feat/07-pdf-sheet-reader`. The phase before: [`07-implementation-phase-6.md`](07-implementation-phase-6.md).

# 1. Summary

- **A PDF piece** is a project of the Personal Vault with one part of source kind `pdf` (new value of `AudioSource`), no
  recorded audio, the PDF kept as a temporary file of the part (`tmp/<uid>/<part>/pdf/source.pdf`, as a video is). Its
  status is the one of From scratch (only the Sheet step); before its pages are read it opens on the Source step.
- **Routes** (`api/pdf.py`): `POST /pdf/upload`, `GET /pdf/{uuid}`, `GET /pdf/{uuid}/pages/{n}.png?width=`,
  `POST /pdf/{uuid}/read {"pages": "1-3, 5"}` (the job `pdf-read:<uuid>`), `POST /pdf/{uuid}/read/stop`,
  `GET /pdf/progress/{jobId}` (SSE: `measure`, `read` one tick per page, `write`).
- **The job** (`pdf_piece/piece.py`) writes `notes.pmn` (`omr.app.to_notes`, negra = 500 ms, the reader's hands saved as
  a whole, engine `pdf-reader`), `sheet.f1` (`omr.app.to_frames`, marked `printed`, for the same `handsRevision`), the
  piano sound, and `pdf.json` (what was read). It goes through the GPU queue when the reader will use the GPU.
- **Kept as printed** (the user's choice, section 2): the app's re-layout (`build.reapply`, on every draw and every
  edit) changed 19 of the 30 golden reader sheets (section 3). A new F1 header word `printed=1` (`Sheet.printed`) and a
  record field (`Record.printed`) send a printed sheet to `part_sheet/printed.py`: every note it can match is kept
  whole, only the notes an edit brings take the rules. On the 30 golden pages and the research's 169 real pages
  (61 086 notes) a printed sheet laid again on its notes is itself.
- **The AI does not write a printed sheet** (the user's choice): 409 on the 7 AI routes; `llm.canRun` and
  `llm.available` are false; the sheet answer carries `printed: true`.
- **A synthesized piano** (the user's choice; a change of the project's rule "only recorded audio plays"):
  `GET /audio/{uuid}/file` of a PDF piece serves a WAV made from its notes (`pdf_piece/sound.py`), made again when the
  notes change.
- **Tests**: `tests/test_pdf_piece.py`, 30 (one reads a made-up two-page PDF with the real networks on the CPU, from the
  upload to `sheet.f1`). The backend suite on the CPU: **2 449 passed, 1 skipped** (2 419 before + 30).

# 2. The study (task 7.1) and decision point 7

**A piece with no audio** (Phase 3 report, section 4.1, confirmed): From scratch is one (`source.kind = "composed"`, no
audio, `scratch` status: only the Sheet step). A PDF piece is stored the same way, with its own kind `pdf`, so the
code settles the storage. Two product questions it could not settle, asked on 2026-11-18:

1. **Editing a PDF piece's sheet.** Every draw and every edit lays a stored sheet again with the app's rules (section 3).
   The user chose **Keep as printed**: drawn as stored; a toolbox edit changes only what it changes; notes added later
   take the rules; Enhance with AI and Copy this style are not offered on a PDF piece for now. (Not taken: read-only for
   now; the rules after the first edit.)
2. **The sound.** The Sheet tab's player plays only the audio file, and the frontend has no synthesizer
   (`context/01-project.md`: "A synthesized sound from the notes: only recorded audio plays"). The user chose a
   **synthesized piano** made by the backend from the notes, made again when the notes change. (Not taken: a silent
   line, as a MIDI take with no microphone; no Play for now.)

The other near cases read: a MIDI take writes a silent WAV (`editing/passages.py` `_silence`); the video reader writes
its notes with `save_edit(new_notes=True)`; a transcription writes the header itself (`pipeline.transcribe_audio`). The
PDF job writes like a transcription (a whole new set of notes, the old ones to the history), with the hands saved.

# 3. What the re-layout does to a reader's sheet, and the printed mode

**Measured** (scratch script, the 30 golden pages: `frames.f1` and `notes.pmn` of the reader): `build.reapply` changed
19 of 30 pages: 162 figures (most of them tuplets: `golden-19` 40 of 47 notes, `golden-20` 34 of 53), 20 decoration
notes, 54 small heads, 3 octava marks, 18 beam marks, and 85 notes put at another column.

**Why the columns.** The reader's `to_frames` gives every distinct onset a column of its own, in time order
(`max(round(ms / 40), column before + 1)`): a fast run is spread over more columns and plays at its own times. The
app matches a sheet note with its note in `notes.pmn` by the column of its onset group (D-04, `drawn_columns`): 85 of
the 896 golden notes are not at that column. The same matching serves `hands_of_sheet` (a hand move) and
`edits._notes_at` (a notehead to its note ids: hand moves, take off, add, the keyboard panel's note ends).

**The printed mode** (`part_sheet/printed.py`, `sheet/sheet/frames.py` `printed_columns`, `note_columns`):

| where | what changed |
|---|---|
| `Sheet.printed`, F1 header `printed=1` (`data.py`, `f1.py`) | the mark travels with the text: undo and redo (they patch lines), a copy of the project, an export; `carry_extras` copies it |
| `store.Record.printed` | a printed sheet is `decided` (stored after every edit, never computed again) |
| `build.reapply` | a printed sheet goes to `printed.reapply` |
| `printed.reapply(stored, notes)` | the notes of `notes.pmn` at their print columns (`printed_columns`, the reader's rule) meet the sheet's notes at the same column and key (or one or two columns away); a matched note is kept whole with the hand of `notes.pmn` (a note moved to the other hand leaves its beam group, `fit_clefs` around it); an unmatched note takes the algorithm's note at its print column; a gone note is gone; a figure given back to the rule takes the algorithm's figure; then `respell` (it gives the reader's own names back on 30 of 30 pages, and follows an armadura the user changes; `sp` stays) |
| `build._compute` | a current printed sheet is drawn as stored |
| `build.hands_of_sheet`, `edits._notes_at`, `note_ends`, `_ids_of`, `add_note` | the print columns for a printed sheet (`build.is_printed(text)` reads the header line only) |

**The job lays the reader's sheet on the notes as stored.** `notes.pmn` keeps the times to 0.1 ms (31.25 ms is
stored 31.2), so an onset at the border of two cells could change column. The job saves the notes first, then stores
`printed.reapply(sheet, stored notes)`. On the 169 real pages this moved 0 notes; it is a safety, not a change.

**Checked on the research's 169 real pages** (GPU readings `experiments/02c-E01-package/out/read-gpu-book.jsonl`, read
only, in a throwaway container): 61 086 notes, 0 moved by the rounding, 169 of 169 sheets stable under the re-layout,
every note found by `hands_of_sheet`, every page drawn by the engine (0.02 s), the sound 0.03 s a page. `frames.check`
finds 11 problems on 3 pages, all "a grace note with no note after it" at the last two columns of a page
(`piano_concerto_2.pdf-025`, `polonaises-086`, `variations-009`): a decoration note whose main note is on the next
page, because those readings are of one page each. In a PDF piece it happens only on its last page. **For the
research** (plan section 4.5): `to_frames` could drop or mark a decoration note left with no main note at the end
of a reading.

**What the edits do on a printed sheet** (tests, section 7): a figure edit changes that note only, and undo gives
the stored text back byte for byte; a hand move changes that note only; a note taken off and a note added keep every
other note; transposing the notes, taking a stretch out, an armadura change and a paste keep the print's figures,
decoration notes, small heads, trills and staffs of the notes outside the edit.

# 4. The upload, the pages, the job (tasks 7.2 and 7.3)

**`pdf_piece/piece.py`**:

| function | what |
|---|---|
| `ingest(stream, filename, owner_id, title)` | a `.pdf` name, at most `MAX_BYTES` (300 MB, streamed to `tmp/.upload-*`), starts with `%PDF`, opens with pymupdf, no password, at least one page; then `bundle.create_project(source=PartSource(kind="pdf", format="pdf", original_filename=...))`, the PDF moved to `paths.pdf_source_path`, `pdf.json` (`fileName`, `pages`, `sizeBytes`, `uploaded`). Title: the given one, else the file name without `.pdf` |
| `picture(part, page, width)` | a grey PNG of a page, 80 to 1 600 px wide, cached in `pdf/pages/p<n>-w<width>.png` |
| `pages_of(text or list, count)` | `"1-3, 5"` or `[1, 2, 3, 5]`: sorted, each once, inside the PDF, at most `MAX_PAGES_READ` (60, about 40 min on the CPU) |
| `read_and_write(part, pages, reporter)` | the job: `measure` (`omr.pages.pdf_space` of the whole PDF, once: 0.13 to 0.23 s a page, Phase 6), `read` (`pdf_piece.reading.read_pdf` with `space` and `on_page`), `write` |
| `arm`, `stop` | a stop flag per part, set before the job is submitted (so Stop works while it waits in the GPU queue); `on_page` raises `Stopped`: on the CPU the child is killed at once, on the GPU after the page in progress; nothing is written |
| `write(part, reading, pages, device, seconds)` | under the part's lock: the old notes to the history when there were some (`snapshot_notes`), `notes.pmn` (engine `pdf-reader`, `notesRevision` + 1, `handsNotesRevision` = `notesRevision`: the hands are saved, velocity 64), `clear_rhythm`, `store.clear`, `edits.forget`, `sheet.f1` (record `source="algorithm"`, `printed`, `reference="pdf"`, `quarterMs=500`, the `handsRevision` just written), the sound, `pdf.json` `read` (pages, notes, device, seconds, the changes of `to_frames`, the problems of `frames.check`, the reader's research commit). Not `pipeline.clear_new_sheet`: it would ask the AI for the sheet |

**The GPU queue** (Phase 6 report, section 7): the route asks `networks.device()` first; `cuda` submits the job with
`gpu=True` (one GPU job at a time, behind a transcription), `cpu` without (one CPU reading at a time inside
`read_on_cpu`). Inside a GPU job `read_pdf` asks again, and reads on the CPU when another project took the GPU.

**Other code that knows the new kind**: `pieces/status.py` (`scratch` for `pdf`; `_pdf_unread` before the pages are
read: Source ready, Notes running while the job runs, Sheet closed; the job key `pdf-read:` counts as running),
`api/projects.py` `_running` (`reading`), `library/flow.py` (no save to the library while it reads),
`pipeline.filters_for` (engine `pdf-reader`: no artifact or leakage filter, as `midi`), `api/__init__.py` (the router).

**What a PDF piece does elsewhere** (read, not changed): a copy of the project, Save to library and an export carry
`notes.pmn` and `sheet.f1` (with `printed`), not the PDF (a temporary file, like a video); a copy plays its sound
(made in its own `pdf/` folder) but `GET /pdf/{copy}` answers 404. A paste into a PDF piece adds no recorded audio (it
stays a sound-only piece).

# 5. The sound

`pdf_piece/sound.py`: mono, 22 050 Hz, 16 bits. The tone of a key: up to 20 harmonics below 0.45 of the sample rate,
slightly stretched (`0.0004 (f / 261.6)^0.5`), each decaying faster than the one below (`tau / (1 + 0.5 (k - 1))`, a
fast part and a slow part), a low key about 8 s, a high one under 1 s, a 4 ms attack; made once per key and kept in
memory. A note plays its key's tone for its length, then a 120 ms damper fade; level `0.22 (velocity / 64)^0.8`; the
peak of the whole kept under 0.9. `wav_for(part)` names the file with a hash of the live notes (`sound-<hash>.wav` in
`pdf/`), so it is made again after a notes edit and the old one removed. 0.03 s per real page of notes.

`GET /audio/{uuid}/file` serves it for a part of kind `pdf` with no recorded audio (404 before the pages are read).
A listening page of made-up music (3 golden pages and a keyboard sweep): [`gallery/phase-7/`](gallery/phase-7/index.html),
served at `http://192.168.0.112:8099/07/phase-7/`. The user hears a real piece in Phase 9.

# 6. Notes for the next phases

**Phase 8 (the screen).**

- The sheet answer has `printed`; `llm.canRun` and `llm.available` are false on it: hide Enhance with AI, Copy this
  style and the levels there (the routes answer 409 anyway).
- The status of an unread PDF piece: `resume: "source"`, `scratch: true`, Source `ready`, Notes `running` with
  `details.jobId` during the job (`pieces/status.py` `_pdf_unread`). After the reading: `resume: "sheet"`, `scratch`.
  `PiecePage` hides the step tabs for `scratch`: the page choice and the progress need their own place (the Source
  step of the piece, or the New project screen).
- `GET /pdf/{uuid}` gives `pages`, `fileName` and `jobId` (a reading going), and `read` after one. The progress:
  `GET /pdf/progress/{jobId}` (the `useProgress` of `VideoStep.tsx`), stages `measure`, `read` (message `page <n>`),
  `write`; the `done` frame has `notes`, `pages`, `device`, `seconds`, `problems`. On the CPU a page takes about 43 s:
  the page should say so (`device` in the answer of `POST /pdf/{uuid}/read`).
- `ScorePlayer` loads `/audio/{uuid}/file?v=<openedAtRevision>.<loads>`: after a notes edit on a PDF piece the sound
  changes, so the page should load it again (as after a paste: `audioRevision` does not move for a PDF piece).
- Errors in plain words are in the 422, 400 and 503 details (`NotAPdf`, `pages_of`, `NetworksError`).
- The note toolbox shows a short trill as *tr*; there is no control for the accidental above a sign or the end of
  a wavy line (Phase 5 report, section 10).

**Phase 9.** The 11 problems of section 3 (a decoration note at the end of a page) may show on a last page.

**Phase 10.** `documentation/services/backend/pdf-reader.md` should hold sections 3 to 5 of this report; this phase
already updated `sheet-f1.md` (`printed=1`) and `context/01-project.md` (the sound rule).

**Implementation 06 (resumed after 07).** Its generic `jobs.stop` (06 plan section 4.6) should reuse `piece.arm` and
`piece.stop` (Phase 3 report, section 4.2). Copy this style is refused on a printed sheet.

# 7. Tests

`tests/test_pdf_piece.py` (30):

| group | tests |
|---|---|
| the reader's sheet and the rules (pure) | the golden readings give their golden files (the loader); `printed_columns` puts every note at the reader's column (30 of 30); a printed sheet laid again on its notes is itself (30 of 30); the `printed` mark written, read, carried; `hands_of_sheet` finds every note; a new note takes the rule and the others stay |
| the upload | a PDF project with no notes, its status, the list of projects; a page picture; 3 refusals (not a PDF, a broken PDF, an `.mp3`), no upload file left; the size limit; the pages a user chooses; a piece not made from a PDF |
| the job (a reader that answers a golden reading) | upload to `notes.pmn` and `sheet.f1` (stages, hands saved, the record, the status, the drawing, `printed`, the AI not offered, `pdf.json`); a second reading replaces the first; a stopped reading writes nothing; no networks: 503 in plain words; a page outside the PDF: 400 |
| the Sheet tab | a figure edit and its undo; a hand move; a note taken off and one added; transposing (2 pages); taking a stretch out; an armadura change; a paste; the AI refused on 7 routes |
| the sound | the WAV of the notes (length, silence before the first note, level); served for a PDF piece, made again after a notes edit |
| with the networks (`AITU_OMR_MODELS`) | a made-up PDF of two golden pages read on the CPU in the child process, from the upload to `sheet.f1`, the sheet stable under the re-layout, the sound served |

# 8. Checks

| check | result |
|---|---|
| `tests/test_pdf_piece.py` on the CPU, container | 30 passed (the real reader on the CPU included) |
| the backend suite on the CPU | **2 449 passed, 1 skipped**, 226 s |
| the 169 real pages of the research (throwaway container, read only) | 0 notes moved, 169 stable, every note matched, 11 `check` problems on 3 pages (section 3) |
| black (`-l 100`) on the new files and on the changed files that were clean before | clean; the other changed files keep their 120-column lines |
| `scripts/docs/check-links.py`, `check-names.py` | 0 broken links; the same 3 findings as before the phase |
| a reading on the GPU through the running app | not run (no GPU claim this phase); `read_on_gpu` was measured in Phase 6, the GPU queue is the transcription's |

# 9. Files

- New: `aitu-backend/src/aitu_backend/api/pdf.py`, `part_sheet/printed.py`, `pdf_piece/piece.py`, `pdf_piece/sound.py`;
  `aitu-backend/tests/test_pdf_piece.py`.
- Changed: `api/__init__.py`, `api/audio.py`, `api/projects.py`, `api/sheet.py`, `library/flow.py`,
  `part_sheet/build.py`, `part_sheet/edits.py`, `part_sheet/store.py`, `pieces/status.py`, `schemas/metadata.py`,
  `sheet/sheet/data.py`, `sheet/sheet/f1.py`, `sheet/sheet/frames.py`, `storage/paths.py`, `transcription/pipeline.py`.
- Docs: `documentation/services/backend/sheet-f1.md`, `context/01-project.md`; this report, the checklist, the plan
  (section 10), the README.
