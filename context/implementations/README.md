# context/implementations

Every piece of planned work this project has run. The work is in six groups, and each group is a
numbered folder:

- **`01-mvp/`** holds the nine implementations that built the MVP: one audio file to one piano
  sheet, for one person. All of them are closed or complete. Their decisions and rules still bind
  new work.
- **`02-private-web-app/`** built the app of
  [`../app/01-app-context.md`](../app/01-app-context.md), with users, projects, the three storage
  layers, the music library, requests and Play mode. Phases 0 to 15 are complete (2026-10-18);
  Phases 16 and 17 were added the same day.
- **`03-apply-poc-research/`** replaces the sheet's renderer, vexflow-v2, with the chain built by the
  research folder `poc-aitu-research` (an algorithm, an LLM step with Sonnet 5.5, an SVG engine), on a
  sheet with no compases, tempo, puntillos or silencios. Opened 2026-10-23, done 2026-10-27.
- **`04-app-enhancements/`** polishes the sheet page and the sheet the AI writes, after 03. Opened
  2026-10-27, done 2026-10-28; then 04-3 (folders, metadata, the levels; done 2026-10-31) and 04-5 (the patterns
  Strict and Suggested, the history of AI runs; done 2026-11-01), and 04-6 (a run left after a crash, the model in one
  setting, Simplify removed; done 2026-11-03), and 04-7 (the open points of 04: the clef rule of 5 columns with 8va in
  the bass clef, Hard's figures, the backend image; done 2026-11-03). **04 is closed** (2026-11-03).
- **`05-documentation-refresh/`** brings every page of `context/` and `documentation/services/` up to date after 03
  and 04. Opened 2026-11-01, done 2026-11-02.
- **`06-copy-this-style/`** builds **Copy this style** (the brief 04-4): a stretch the user edited by hand becomes the
  reference for every similar passage of the song; also a Stop button for a transcription and a paste that works the
  first time. Planned 2026-11-03.

**Open a folder's own `README.md` first**, when it has one. It says whether that work is live or
closed.

## 01-mvp: the MVP

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 01 | [`01-epics-master-plan/`](01-mvp/01-epics-master-plan/README.md) | The whole product, cut into 14 epics: skeleton, matrix engine, audio, transcription, artifacts, the Playground tabs, notation, library, range editing, annotations, live composing, documentation | 2026-07-27 | **Complete 2026-09-13.** All 14 epics built. [`plan/checklist.md`](01-mvp/01-epics-master-plan/plan/checklist.md) is the status lookup; [`progress/RETROSPECTIVE.md`](01-mvp/01-epics-master-plan/progress/RETROSPECTIVE.md) closes the journal |
| 02 | [`02-vexflow-migration/`](01-mvp/02-vexflow-migration/README.md) | The brief that created our own notation renderer, `@aimpromptu/grid-notation`, in a separate repository (`vexflow-v2`), instead of drawing with VexFlow | 2026-07-28 | **Closed.** The package exists and draws every sheet the app shows |
| 03 | [`03-time-based-concept/`](01-mvp/03-time-based-concept/CLOSURE.md) | The wall-clock refactor: a column became a slice of real time, the note figure became a label you choose, and tempo left the product entirely | 2026-08-08 | **Closed 2026-08-10.** [`CLOSURE.md`](01-mvp/03-time-based-concept/CLOSURE.md) says what shipped and what was dropped |
| 04 | [`04-synthesia-to-notes/`](01-mvp/04-synthesia-to-notes/README.md) | Reading a piano roll video (the Synthesia kind, where rectangles fall onto a keyboard) into the same `events.json` the transcription model writes | 2026-09-13 | **Phases 1 to 4 complete; Phase 5 (the piano sheet) not started.** 02 moves the video reader into **New project → From source** and its development pages into Lab (decision Q-4). [`04-checklist.md`](01-mvp/04-synthesia-to-notes/04-checklist.md) is the status lookup |
| 05 | [`05-piano-overlay-from-black-keys/`](01-mvp/05-piano-overlay-from-black-keys/README.md) | Fitting the piano overlay onto a keyboard the camera is not square to: one rotatable rectangle, the black keys found inside it, the white keys derived from them | 2026-09-14 | **Complete 2026-09-14.** Replaced Story 2.1 of 04; V-09 superseded by V-37. [`05-checklist.md`](01-mvp/05-piano-overlay-from-black-keys/05-checklist.md) is the status lookup |
| 06 | [`06-varied-implementations/`](01-mvp/06-varied-implementations/README.md) | Smaller pieces of work asked for on top of the finished product, one brief at a time. The first: undo and redo on the sheet, and a slider for the space between one set of staves and the next | 2026-09-16 | **First brief complete 2026-09-16.** [`06-checklist.md`](01-mvp/06-varied-implementations/06-checklist.md) is the status lookup |
| 07 | [`07-enhancing-the-sheet/`](01-mvp/07-enhancing-the-sheet/07-00-context.md) | Enhancements of the piano sheet in four reports: the first six tasks, zoom and lyrics, octave brackets, and a last set of tools | 2026-09 | **Complete.** No checklist: [`07-00-context.md`](01-mvp/07-enhancing-the-sheet/07-00-context.md) is the context, [`07-01-new-enchancements-v1.md`](01-mvp/07-enhancing-the-sheet/07-01-new-enchancements-v1.md) the brief, and `07-01` to `07-04-implementation.md` the reports |
| 08 | [`08-new-algorithm-notes-detection-muscriptor/`](01-mvp/08-new-algorithm-notes-detection-muscriptor/README.md) | MuScriptor as the only transcription engine, the live piano roll and its editor, the hand split as a visible step, one flow page from audio to piano sheet, and the move to the Ubuntu machine with containers and one SSH tunnel | 2026-09-28 | **Complete 2026-10-01.** Ten phases. [`08-checklist.md`](01-mvp/08-new-algorithm-notes-detection-muscriptor/08-checklist.md) is the status lookup |
| 09 | [`09-minimal-ui/`](01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md) | The rules for a minimal UI, and a brief to clean every page | 2026-10-04 | **Folded into 02.** The brief was never built on its own; 02 Phase 1 and every later UI phase apply [`09-minimal-ui-guidelines.md`](01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md) and its pass of 13 checks |

## 02-private-web-app: the private web app

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 02 | [`02-private-web-app/`](02-private-web-app/README.md) | The app of the app context: the design system and the sidebar shell, `.database/`, users and login on the home network, projects and the Personal Vault, the Private and Public Libraries, the sheet toolbox, copy and paste, Recording in Sheet, playlists, Play mode, requests and the Admin panel | 2026-10-05 | **Live again.** Phases 0 to 15 complete 2026-10-18 (Phase 15 walked the whole journey with two users); Phases 16 and 17, added the same day at the user's ask, complete 2026-10-19: the `spain` and `catalan` regions, and a popularity inferred from YouTube views. **Phase 18** (genres and tags from Wikidata), added the same day, complete 2026-10-19. [`02-checklist.md`](02-private-web-app/02-checklist.md) is the status lookup |
| 02-a | [`02-private-web-app/public-library-build/`](02-private-web-app/public-library-build/README.md) | A parallel piece of work: the data of the Public Library, downloaded from `musicchartsarchive.com` into `data/music-library/` (next to the repository) | 2026-10-05 | **Done**: the download is in `data/music-library/`; 02 Phase 12 reconciled it and Phase 13 imported it |

## 03-apply-poc-research: the new sheet

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 03 | [`03-apply-poc-research/`](03-apply-poc-research/README.md) | vexflow-v2 replaced by the chain of research plan 01: the core in the backend, the sheet without compases, the new engine, Sonnet 5.5 in the background, every editing tool and screen moved, the saved data migrated, vexflow-v2 removed. One branch, `feat/migrate-new-logic` | 2026-10-23 | **Done** (2026-10-27). Phases 0 to 4 done (2026-10-23 to 25); Phase 5 done and merged into `master` (2026-10-25); Phase 6 done and merged into `master` (2026-10-25); Phase 7 done and merged into `master` (2026-10-26); Phase 8 done and merged into `master` (2026-10-26); Phase 9 done and merged into `master` (2026-10-27); Phase 10 done and merged into `master` (2026-10-27). [`03-checklist.md`](03-apply-poc-research/03-checklist.md) is the status lookup |

## 04-app-enhancements: polish after the new sheet

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 04 | [`04-app-enhancements/`](04-app-enhancements/README.md) | The sheet page (Command + scroll zoom, the AI symbol, the header toolbox, a cursor to drag, the hidden floating toolbox back) and the AI's sheet (a new decoration-note rule on every sheet, prompt version 6 with simplicity and the amateur pianist rule, run on 7 Years; the Enhance with AI dialog with Simplify left / right / both). One branch per phase, `feat/04-phase-N` | 2026-10-27 | **Done** (2026-10-28). Phases 1 to 5 done, each merged into `master` after the user's check; the new logo (`04-2-prompt.md`) on `feat/04-logo`. **04-3** (folders and metadata, frame marks, the levels, one model for every run) done 2026-10-31; **04-5** (Strict and Suggested, the rules and explanations of a run, the first batch first, the history of AI runs, the chords of the song) done and merged 2026-11-01; their documentation by 05. **04-4** is a brief only, left for a later, larger implementation plan (the user, 2026-11-03). **04-6** (a run left after a crash, the model of the AI in one setting, Simplify removed) done 2026-11-03. **04-7** (the open points of 04: the clef rule, Hard's figures, Stop, the copies, the image, the Transkun tests) done 2026-11-03: **04 is closed**. [`04-context.md`](04-app-enhancements/04-context.md) is the summary for later work, [`04-checklist.md`](04-app-enhancements/04-checklist.md) the status lookup |

## 05-documentation-refresh: the documentation brought up to date

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 05 | [`05-documentation-refresh/`](05-documentation-refresh/README.md) | Every page of `context/` and `documentation/services/` checked against the app after 03, 04, 04-3 and 04-5, in 20 small phases for small AI models, run in parallel waves. Branch `feat/05-docs-refresh` | 2026-11-01 | **Done** (2026-11-02), merged into `master`. New: `context/ai/`, `sheet-page.md`, `folders-and-metadata.md`, `lab.md`, the three toolbox pages, `sheet-f1.md`, `sheet-drawing.md`, `ai-runs.md`, `ai-levels.md`. [`05-checklist.md`](05-documentation-refresh/05-checklist.md) is the status lookup; the reports name what disagrees with the code |

## 06-copy-this-style: Copy this style

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 06 | [`06-copy-this-style/`](06-copy-this-style/README.md) | **Copy this style** (the brief [`04-4-prompt.md`](04-app-enhancements/04-4-prompt.md)): the code finds the passages similar to a reference the user edited, the AI checks them and writes each again in the reference's way of writing, the first passage first; a Stop button for a transcription; the first paste. Branch `feat/06-copy-this-style` | 2026-11-03 | **Paused during Phase 4** (2026-11-16): Phases 1 to 3 done; merged into `master` as it was so that 07 could start; resumes after 07 on `feat/06-copy-this-style-resume`. [`06-plan.md`](06-copy-this-style/06-plan.md) is the plan, [`06-checklist.md`](06-copy-this-style/06-checklist.md) the status lookup |

## 07-pdf-sheet-reader: the PDF sheet reader

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 07 | [`07-pdf-sheet-reader/`](07-pdf-sheet-reader/README.md) | A piece from the PDF of a printed piano sheet: the user uploads the PDF and chooses the pages, the research's reader (`aitu_backend/omr/`, copied from `poc-aitu-research`) finds the notes, and the piece opens in the Sheet tab; also ten fixes of the drawing for every piece and the F1 marks of trills and of small print in time. Phases 1 and 2 ran in the research. Branch `feat/07-pdf-sheet-reader` | 2026-11-16 | **Closed 2026-12-13, replaced by 08**: its reader `aitu_backend/omr/` is removed, the PDF job reads with the reader of 08. Paused in Phase 9 (2026-11-23: the reader made many errors on a new print, [`07-next-plan-starting-point.md`](07-pdf-sheet-reader/07-next-plan-starting-point.md)); merged into `master` with the PDF choice hidden. Phases 1 and 2 in the research, Phases 3 to 8 done (the Phase 5 gallery accepted, 2026-11-17; Phase 7, the PDF piece in the backend, 2026-11-18; Phase 8, the screen, 2026-11-19). [`07-plan.md`](07-pdf-sheet-reader/07-plan.md) is the plan, [`07-checklist.md`](07-pdf-sheet-reader/07-checklist.md) the status lookup |

## 08-ocr-best: the best OCR of piano sheets

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 08 | [`08-ocr-best/`](08-ocr-best/README.md) | The OCR of printed piano sheets made reliable on every print of the user's PDFs: a dataset of real passages by casuística with a ground truth written by LLMs and checked, a benchmark with three metrics, a feedback loop that improves the OCR, then the new OCR in the app (it replaces the reader of 07). Branch `feat/ocr-best` | 2026-11-29 | **Done 2026-12-13**, merged into `master`: the reader scene-9 of Phase 3B in the app, the PDF choice visible for every user; the user accepted the pieces read in the app. [`08-plan.md`](08-ocr-best/08-plan.md) is the plan, [`08-checklist.md`](08-ocr-best/08-checklist.md) the status lookup |

## 09-ocr-fast: the PDF reader made fast, and a classical music section

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 09 | [`09-ocr-fast/`](09-ocr-fast/README.md) | The reader of 08 made fast (a page in 2-3 s, a 150-page PDF in 5 minutes), big PDFs split into works by a text OCR, and a classical music section (composer, genre, works). Branch `feat/ocr-fast` | 2026-12-14 | **Complete 2026-12-17.** Phases 1 to 7 done (4 skipped); all of Chopin we hold in Classical; the other composers left for later (plan, section 10b). [`09-plan.md`](09-ocr-fast/09-plan.md) is the plan, [`09-checklist.md`](09-ocr-fast/09-checklist.md) the status lookup |

## 10-porting-research-implementation-2: the real piano sound

| # | Folder | What it is | Opened | State |
|---|---|---|---|---|
| 10 | [`10-porting-research-implementation-2/`](10-porting-research-implementation-2/README.md) | The real piano sound of a PDF piece, migrated from research plan 02: the Accurate-Salamander samples played by `sfizz_render` in the backend image, the pedal lifted at every bar line, an equalizer and a room, a **Settings** page where the user tunes the sound by ear, and (at the user's request) a tempo of its own for each piece, rendered in 10-second segments. Branch `feat/piano-sound` | 2026-12-18 | **Phases 0 to 4 done 2026-12-19**, on its branch, not merged into `master` yet; the user listened and said it sounds good with no gaps. Phase 5 (Transkun in the app) only with the user's yes. [`10-plan.md`](10-porting-research-implementation-2/10-plan.md) is the plan, [`10-checklist.md`](10-porting-research-implementation-2/10-checklist.md) the status lookup |

## How to read this folder

- **"What is being built now?"** → nothing; the last one, implementation 10, **the real piano sound** (Settings, a tempo of its own for each PDF piece), is done on its branch (2026-12-19, [`10-plan.md`](10-porting-research-implementation-2/10-plan.md)); Phase 5 (Transkun) waits for the user's yes. Before it, implementation 09, **the PDF reader made fast**, is done (2026-12-17):
  [`09-ocr-fast/09-plan.md`](09-ocr-fast/09-plan.md). Before it, implementation 08, **the best OCR of piano sheets**, is done (2026-12-13):
  [`08-ocr-best/08-plan.md`](08-ocr-best/08-plan.md); it replaced implementation 07, closed. Implementation 06, **Copy this style**, is paused during its Phase 4 and
  can resume from `master`: [`06-copy-this-style/06-plan.md`](06-copy-this-style/06-plan.md). Before it, Implementation 04 is done (2026-10-28): read
  [`04-app-enhancements/04-context.md`](04-app-enhancements/04-context.md) (what it changed, its open points), its
  plan [`04-plan.md`](04-app-enhancements/04-plan.md) and checklist
  [`04-checklist.md`](04-app-enhancements/04-checklist.md). For any work on the sheet, read
  [`03-apply-poc-research/03-context.md`](03-apply-poc-research/03-context.md) first, then `04-context.md`.
  Implementation 03 is done (2026-10-27); its plan is
  [`03-apply-poc-research/03-plan.md`](03-apply-poc-research/03-plan.md), its checklist
  [`03-checklist.md`](03-apply-poc-research/03-checklist.md), and its notes for later are in
  [`03-implementation-phase-10.md`](03-apply-poc-research/03-implementation-phase-10.md). Implementation 02 is done (Phase 18, the
  last one); its open points are in
  [`02-implementation-phase-15.md`](02-private-web-app/02-implementation-phase-15.md) section 7.
- **"What must a new task respect?"** →
  [`01-mvp/01-epics-master-plan/plan/wall-clock-rewrite.md`](01-mvp/01-epics-master-plan/plan/wall-clock-rewrite.md)
  (five rules, written after the refactor),
  [`01-mvp/03-time-based-concept/decisions.md`](01-mvp/03-time-based-concept/decisions.md)
  (D-01 … D-34, frozen and still binding), and section 11 of
  [`01-mvp/08-new-algorithm-notes-detection-muscriptor/08-plan.md`](01-mvp/08-new-algorithm-notes-detection-muscriptor/08-plan.md).
  Section 4 of the 02 plan checks them one by one and says which three it changes.
- **"How did the MVP get here, and what did it teach us?"** →
  [`01-mvp/01-epics-master-plan/progress/RETROSPECTIVE.md`](01-mvp/01-epics-master-plan/progress/RETROSPECTIVE.md)
  and [`01-mvp/03-time-based-concept/CLOSURE.md`](01-mvp/03-time-based-concept/CLOSURE.md).
- **"How should a screen look?"** →
  [`01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md`](01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md).
- **"What to open and click to see the MVP?"** →
  [`01-mvp/03-time-based-concept/user-reviews.md`](01-mvp/03-time-based-concept/user-reviews.md).

## The numbering rule

A path here is `NN-group/NN-implementation/`.

- **A group** is a large stage of the product. It gets the next free number at this level:
  `01-mvp/`, `02-private-web-app/`, `03-apply-poc-research/`, then `04-<short-title>/`. A group is closed when its work is
  complete; it is not reopened (02 is the one exception: the user added Phases 16 and 17 on
  2026-10-18, after its Phase 15).
- **An implementation** inside a group gets the next free number in that group. `01-mvp/` holds
  `01` to `09`. When a group is one implementation, as `02-private-web-app/` is, its files sit at the
  top of the group folder.
- **A parallel piece of work** inside an implementation takes the number of its parent and a letter,
  in its own subfolder: `02-a` is `02-private-web-app/public-library-build/`.
- **The files of an implementation** start with its number: `NN-prompt.md` (the brief, in the
  user's words), `NN-plan.md`, `NN-checklist.md` (the status lookup), and one report per phase,
  `NN-implementation-phase-N.md`. Each folder also has a `README.md` that says its state.

Do not add loose files at this level, and do not reuse another implementation's number. 03 explains
why in [`CLOSURE.md`](01-mvp/03-time-based-concept/CLOSURE.md): a duplicated "P8" had to be
untangled by hand.
