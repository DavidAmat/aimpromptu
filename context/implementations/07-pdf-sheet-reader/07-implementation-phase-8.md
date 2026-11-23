# 07, Phase 8: The screen

Date: 2026-11-19. Audience: the agents of Phases 9 and 10 (technical). Status: **done**; no decision of the user was
needed. Plan: [`07-plan.md`](07-plan.md) sections 4.4 and 5; checklist: [`07-checklist.md`](07-checklist.md), Phase 8.
Branch `feat/07-pdf-sheet-reader`. The phase before: [`07-implementation-phase-7.md`](07-implementation-phase-7.md).

# 1. Summary

- **From source takes a PDF.** The drop zone of `/projects/new` takes `.pdf` beside audio and video ("Drop an audio,
  video or PDF file"); the New project menu says "An audio, a video, a PDF or a YouTube link". A PDF goes to
  `POST /pdf/upload` and the new project opens on its Source step.
- **The page choice** (`pages/piece/PdfSource.tsx`): a picture of every page with a box to tick, the field **Pages**
  (`1-3, 5`) holding the same choice as text, **All**, **None**, a page seen large (arrow keys). **Read N pages**
  starts the job; the bar says the page being read and about how long is left; **Stop**. At the end the piece opens
  on its Sheet step.
- **Read other pages**: the project's `⋯` menu offers it on a PDF piece that keeps its PDF; the pages read last time
  are ticked, and a new reading asks first ("Read 3 pages again?", **Replace the sheet**).
- **The Sheet tab** of a PDF piece: Enhance with AI and the History of AI runs were already hidden by `llm.canRun`
  false (Phase 7). New: the player loads the piano sound again after a notes edit (`soundKey` in the sheet answer).
- **A fault of the reader found** (section 5): it fails on a page with no staves (a title page). The job now names
  the page in plain words ("Page 1 could not be read. If it holds no music ..."); the fix belongs to the research.
- **Checks**: `npx tsc -b` and ESLint clean; the new `npm run check:pdf-import` **34 of 34**; `check:projects` and
  `check:paste` pass; `tests/test_pdf_piece.py` 32; the backend suite on the CPU **2 451 passed, 1 skipped**.
- **Screens**: [`gallery/phase-8/`](gallery/phase-8/index.html), served at `http://192.168.0.112:8099/07/phase-8/`.

# 2. The study (task 8.1) and the choices it settled

What the code had (Phase 3 report section 4.4, Phase 7 report section 6, read again on this branch):

- `SourceTab.tsx` `NewSource`: one drop zone (audio to `POST /audio/upload`, video to `POST /video/upload`) and the
  YouTube field. `SourceTab` shows `SourceFiles` for a piece with audio, `SourceOfVideo` for a video piece.
- `PiecePage.tsx` hides the step tabs when `status.scratch` (a PDF piece always is, read or not), and redirects a
  step that is not enabled to `status.resume`. An unread PDF piece resumes on `source`; a read one on `sheet`, and
  its Source step stays enabled (state `missing`, `enabled` true).
- `VideoStep.tsx` is the model of a job on a page: `useProgress` on the SSE stream, the running job found again in
  `status.steps.notes.details.jobId` after a reload, `refresh()` then navigate at the end.
- `FramesSheetPage.tsx` offers the AI only when `llm.canRun` (or `viaEdit`): false on a printed sheet, so nothing
  to change there. The player's address carries `<openedAtRevision>.<loads>`, and `loads` moved only when
  `audioRevision` moved, which a notes edit of a PDF piece does not do.

The choices, each settled by the code or the UI guidelines (no product question for the user):

| Question | Choice | Why |
|---|---|---|
| Where the PDF enters | the same drop zone of From source, no new control | one drop zone for every file is the screen's own pattern; the plan's "a new choice **PDF**" is the file type it now takes (Phase 3 report section 4.4 named the drop zone as the place) |
| Where the page choice lives | the Source step of the new piece (`/projects/<id>/source`) | the piece exists as soon as the PDF is uploaded (Phase 7); a reload or a link opens the same choice; the step tabs are hidden for a scratch piece, so it needs its own place (Phase 7 report section 6) |
| The pages ticked at first | every page when the PDF has at most 60 (the most one reading takes); none above; the pages read last time on a piece already read | one piece per upload (the user's answer 1): most uploads are the piece itself |
| The way back after a reading | **Read other pages** in the project's `⋯` (only while the PDF is kept: a copy answers 404 on `GET /pdf/{uuid}`) and **Open the sheet** beside Read | the step tabs are hidden; the menu is where the project's other actions are |
| Reading again | a confirm, `danger`, **Replace the sheet** | the job replaces the notes and the sheet with the user's edits (Phase 7: a second reading replaces the first) |
| The time it takes | "about N s/min left" from the device the read route answered (`cuda` 2 s, `cpu` 45 s a page, `PDF_SECONDS_PER_PAGE`) | Phase 7 report section 6: on the CPU a page takes about 43 s and the page should say so. After a reload the device is not known: the bar shows the page only |
| The sound after a notes edit | `soundKey` in the sheet answer (section 4.1), part of the key that makes the player load again | the same path a paste uses; nothing new in the player |

# 3. The screen

## 3.1 Files

| File | What |
|---|---|
| `src/api/pdf.ts` (new) | `pdfApi`: `upload`, `get`, `pageUrl(uuid, page, width)`, `read(uuid, pages)`, `stop`, `progressUrl`; `MAX_PDF_PAGES_READ` (60), `PDF_SECONDS_PER_PAGE` |
| `src/pages/piece/PdfSource.tsx` (new) | the page choice, the reading, Stop, the confirm, the large page; a copy with no PDF says "This copy does not keep the PDF its notes were read from." with **Open the sheet** |
| `src/pages/piece/pdfPages.ts` (new) | `pagesText([1,2,3,5])` = `1-3, 5`; `parsePages(text, count)` with the backend's rules (`pdf_piece.piece.pages_of`) and an error in words |
| `src/pages/piece/SourceTab.tsx` | the drop zone takes `.pdf` (`NEW_SOURCE_SUFFIXES`), its label and the file input's `aria-label` name the PDF; `audio.source === "pdf"` shows `PdfSource` |
| `src/pages/piece/PiecePage.tsx` | `⋯` **Read other pages** (`PdfIcon`), when `GET /pdf/{uuid}` answers for this piece, not read only, not on the Source step |
| `src/pages/ProjectsPage.tsx` | From source's second line; the row's spinner says "Reading the PDF" for a PDF piece (it said "Reading the video") |
| `src/pages/piece/sheet/frames/FramesSheetPage.tsx` | the player's reload key is `<audioRevision>:<soundKey>` (was `audioRevision`) |
| `src/api/audio.ts`, `src/api/sheet.ts`, `src/api/index.ts`, `SourceFiles.tsx` | the source kind `pdf`; `printed` and `soundKey` in `FramesSheet`; the exports; "PDF" in the kinds of a file row |

## 3.2 States of the page choice

| State | What it shows |
|---|---|
| loading | a skeleton of the field and four pages; each picture keeps its place (A4 shape) while it loads, `loading="lazy"` |
| ready | the field, All, None, **Read N pages** (beside them, not at the far right: the guidelines' "far-away control"), one status line ("3 pages · 2 chosen · pages 2-3 read, 83 notes") |
| nothing chosen | **Read pages**, disabled |
| a wrong field | the error on the field ("“3-1” goes backwards", "The PDF has pages 1 to 12"), the choice kept; more than 60: "One piece reads at most 60 pages" and Read disabled |
| reading | the field and the boxes disabled, **Stop**, a bar: "Starting", "Measuring the pages", "Reading page 2 of 5 · about 2 min left", "Writing the sheet" |
| stopped | back to the choice, no message (the job's error "The reading was stopped." is not shown), the piece as it was |
| failed | an alert with the job's words (section 5), the choice kept |
| done | the Sheet step |

## 3.3 The UI guidelines pass (`09-minimal-ui-guidelines.md` section 13)

- One job: choose the pages and read them. Words above the first content: "Pages", "All", "None", "Read 3 pages".
- No lecture, no caveat shown every time; the only time words are the estimate while reading.
- Buttons say what happens (**Read 2 pages**, **Stop**, **Replace the sheet**, **Open the sheet**).
- Wide (1440 px): the controls sit at the left above the pages. Narrow (390 px): two pages a row, no sideways
  scroll (checked).
- Keyboard: every box is a real checkbox with a label ("Page 3"); the large view has buttons and arrow keys.
- Images: the pictures are 180 px wide on screen, asked at 360 px; **See the page large** gives 1 400 px.
- No internal name on the screen (no `cuda`, no job id).

# 4. Backend changes

## 4.1 `soundKey`

`pdf_piece/sound.py` gains `plays(part)` (a part of source kind `pdf` with no recorded audio: the condition
`GET /audio/{uuid}/file` used inline, now shared) and `key(part)` (the hash of the live notes that names the WAV,
`None` for any other part or before the reading). `GET /sheet/{uuid}` and every answer built by `api/sheet._answer`
carry `"soundKey"`; the empty answer (no notes) carries `None`. A figure edit leaves it; a note taken off changes it
(test). `api/audio.py` uses `sound.plays` (its unused `bundle` import removed).

## 4.2 A failed page in plain words

`pdf_piece/piece.read_and_write` wraps the reading: `Stopped` and `networks.NetworksError` pass as they were; any
other exception is logged with its trace (`log.exception`) and becomes `PageNotRead(page)`: "Page 3 could not be
read. If it holds no music (a title page, a page of text), leave it out and read again." The page is the first of
the chosen pages that `on_page` did not report. Before, the job's error was the reader's own (on the GPU a numpy
message; on the CPU `ReadingError` with the tail of the child's trace), shown as it was. The reader itself is not
changed (plan section 6.2).

# 5. A fault of the reader, for the research (plan section 4.5)

**A page with no staves stops the reading.** Reading the title page of the made-up PDF (text only):

```
reader.read_pdf -> read_image -> detect (reader.py 87) -> symnet.detect (symnet.py 288)
    n = torch.from_numpy(np.array(no_lines)).to(device)
TypeError: can't convert np.ndarray of type numpy.object_ ...
```

`ps.no_ledgers` is not an image when `staffs` finds no staff, so `symnet.detect` fails. It happens on the GPU and on
the CPU, alone (`[1]`) or with music pages (`[1, 2]`): one page with no music stops the whole reading. Reproduce in
the container (CPU):

```bash
docker exec -e CUDA_VISIBLE_DEVICES= -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -c "
from aitu_backend.omr import models, pages, reader
p = '/work/aimpromptu/aitu-frontend/scripts/fixtures/check-pdf-import.pdf'
reader.read_pdf(p, [1], models.load('/home/app/omr'), space=pages.pdf_space(pages.open_pdf(p)))"
```

What the research could do: give a page with no staves an empty reading (no notes, the state of the page before
kept), so a title page in the chosen pages costs nothing. Real PDFs of one piece often start with a title page, and
every page is ticked at first, so Phase 9 may meet it. Until then the app names the page (section 4.2) and the user
leaves it out. `check:pdf-import` accepts both outcomes for that step (an alert naming page 1, or the sheet).

# 6. The browser check `npm run check:pdf-import`

`aitu-frontend/scripts/check-pdf-import.mjs`, on `scripts/fixtures/check-pdf-import.pdf` (71 KB: a title page and
the golden pages `golden-09-graces-bars` and `golden-28-beams-bars-small`, made-up music, drawn into a PDF at 300 dpi
in the backend container with pymupdf). It deletes the project it made, whatever happens. 34 checks:

- the menu names the PDF; a `.txt` and a broken `.pdf` refused in plain words, the screen kept;
- the page choice: three pages, no step tabs, all ticked, the title is the file name, the pictures load; the field
  `2-3`, a wrong range (`3-1`) refused with the choice kept, a tick rewrites the field; a page seen large, the arrow
  key; 390 px with no sideways scroll;
- **Read 2 pages**: the progress, the Projects row `running: "reading"`, the Sheet step; 83 notes, the pages read
  `[2, 3]`; the sheet printed with a `soundKey`; no Enhance with AI and no History of AI runs; the sound served; a
  note taken off makes the player ask for the sound at a new address (`?v=0.1`), and undo gives the note back;
- **Read other pages**: the pages read ticked, the status line; reading page 1 again asks first, then names page 1
  in plain words with the piece kept; **Stop** of a new reading of 2-3 goes back to the choice with no message and
  the piece kept (on the GPU two small pages take under a second, so the step accepts a reading that ended first);
- the Projects row at Sheet; nothing left.

It ran 8 times while it was written; the last 4 runs passed every check (the failures before were faults of the check: a width in pixels, a menu name found twice, Stop pressed after the end; and the first run missed the error of section 5, which it now checks). On this machine the app read on the GPU (13 GB
free; 0.3 to 0.8 s for the two pages), the app's own choice (`networks.device()`), as for any user.

# 7. Checks

| check | result |
|---|---|
| `npx tsc -b`, ESLint on `src/` and the new script | clean |
| `npm run check:pdf-import` | 34 of 34 |
| `npm run check:projects` | all passed (its two strings of the drop zone updated) |
| `npm run check:paste` | all passed (the player's reload after a paste, `?v=1.1`, unchanged) |
| `tests/test_pdf_piece.py` on the CPU | 32 passed (+2: `soundKey`; a failed page named) |
| the backend suite on the CPU | **2 451 passed, 1 skipped** (2 449 + 2) |
| black `-l 100` on `piece.py`, `sound.py`, `test_pdf_piece.py` | clean |
| `scripts/docs/check-links.py`, `check-names.py` | 0 broken links; 164 names missing before and after the phase (none new) |
| `check:flow` | not run: it transcribes live (its one changed string is the drop zone's label, the same as in `check:projects`) |

# 8. Notes for the next phases

**Phase 9 (the real test).**

- The user's PDFs go through From source. A first page with a title or text will stop the reading (section 5) until
  the research fixes it: untick it.
- When the GPU is busy (a transcription, the knowledge base), a page takes about 45 s on the CPU; the bar says
  about how long. A reading waits behind a transcription on the GPU queue: the bar says "Starting" meanwhile.
- A PDF of more than 60 pages opens with no page ticked: the field takes a range.
- The pages are read on the GPU in the backend's process; Phase 6 measured 4.84 GB at most.

**Phase 10 (documentation).** `documentation/services/backend/pdf-reader.md` should add `soundKey` and
`PageNotRead` (section 4); `documentation/services/backend/endpoints.md` has no `/pdf` section yet. This phase
updated `documentation/services/frontend/components.md` (SourceTab, PdfSource, PiecePage, `api/pdf.ts`, the check),
`context/frontend/projects.md` (From source) and `context/04-local-development.md` (the check).

**The research (Phase 11, or before Phase 9 if the user wants).** The fault of section 5.

# 9. Files

- New: `aitu-frontend/src/api/pdf.ts`, `src/pages/piece/PdfSource.tsx`, `src/pages/piece/pdfPages.ts`,
  `scripts/check-pdf-import.mjs`, `scripts/fixtures/check-pdf-import.pdf`; `gallery/phase-8/`.
- Changed (frontend): `package.json`, `scripts/check-flow.mjs`, `scripts/check-projects.mjs`, `src/api/audio.ts`,
  `src/api/index.ts`, `src/api/sheet.ts`, `src/pages/ProjectsPage.tsx`, `src/pages/piece/PiecePage.tsx`,
  `src/pages/piece/SourceFiles.tsx`, `src/pages/piece/SourceTab.tsx`,
  `src/pages/piece/sheet/frames/FramesSheetPage.tsx`.
- Changed (backend): `api/audio.py`, `api/sheet.py`, `pdf_piece/piece.py`, `pdf_piece/sound.py`;
  `tests/test_pdf_piece.py`.
- Docs: `documentation/services/frontend/components.md`, `context/frontend/projects.md`,
  `context/04-local-development.md`; this report, the checklist, the plan (section 10), the README.
