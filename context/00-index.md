# Documentation index

Single table of contents for `context/` and `documentation/`. One line per file.

**New here?** Read [00-project-complete-overview.md](00-project-complete-overview.md) first, then
[backend/time-model.md](backend/time-model.md) — the second one is the idea every other file
assumes.

## Root

| File | Description |
|------|-------------|
| [../README.md](../README.md) | Project entry: what it does, the services, run locally, doc links |

## The app (`context/app/`)

| File | Description |
|------|-------------|
| [app/01-app-context.md](app/01-app-context.md) | **The app being built**, in the user's own words: projects, the three storage layers, the music library, playlists, Play mode. Its glossary is the vocabulary of every new page |

## Platform (`context/`)

| File | Description |
|------|-------------|
| [00-documentation-instructions.md](00-documentation-instructions.md) | Where to put new docs; the two-folder model; cross-linking rules |
| [00-index.md](00-index.md) | This file — map of all documentation |
| [00-project-complete-overview.md](00-project-complete-overview.md) | One-shot orientation for a fresh reader or LLM |
| [01-project.md](01-project.md) | The product page: what AImpromptu is (pointing at the app context), who uses it, the problem it solves, how it was built |
| [02-tech-stack.md](02-tech-stack.md) | Locked versions from lockfiles, the containers, and the standing technical decisions |
| [02b-local-setup.md](02b-local-setup.md) | The Mac mini and the Ubuntu machine; section 12: AImpromptu on Ubuntu, the browser on the Mac at `http://ubuntu:5173` (the tunnel as the fallback) |
| [03-services-overview.md](03-services-overview.md) | The two services and the renderer: roles, ports, how they connect |
| [04-local-development.md](04-local-development.md) | Run it in containers or natively, open it from the Mac, the checks, the troubleshooting table |
| [05-deployment.md](05-deployment.md) | What runs today on the one machine at home, moving it, and what a production version needs |
| *(skipped)* `06-*-infrastructure.md` | No cloud provider; POC is local-only |
| [07-database.md](07-database.md) | `.database/`: SQLite and the project bundles, the audio store by hash, what is kept and why so little, backup and check |
| [08-security.md](08-security.md) | **Security**: the users, the sign in and the session cookie, the rights table, the home network, and what this setup does not protect (implementation 02, Phase 4) |
| [09-coding-conventions.md](09-coding-conventions.md) | Style grounded in ESLint and Python/uv idioms; LLM agent config inventory |

## Backend overview (`context/backend/`)

| File | Description |
|------|-------------|
| [backend/README.md](backend/README.md) | aitu-backend entry: the packages and what each is for |
| [backend/time-model.md](backend/time-model.md) | **The wall-clock model.** What replaced tempo, the five rules, what is dead |
| [backend/piano-matrix-notation.md](backend/piano-matrix-notation.md) | The piano matrix notation: the sparse form, `events.json` with ids and header, the wire columns, every adapter (`pmn/`) |
| [backend/muscriptor.md](backend/muscriptor.md) | **The transcription engine.** MuScriptor's settings and why, the GPU queue, the live stream of notes, the lag correction |
| [backend/pieces-and-revisions.md](backend/pieces-and-revisions.md) | The steps of a piece, the revisions, what makes a step stale, the `/pieces` routes, the saved hands |
| [backend/editing.md](backend/editing.md) | Paste, Delete these frames, and Recording in Sheet: the length rule, the promotions, the undo |
| [backend/api.md](backend/api.md) | The HTTP surface: the routers, the session and rights check every route runs, and the shape of a working session |
| [backend/pdf-reader.md](backend/pdf-reader.md) | **PDF pieces.** The reader of implementation 08 in the app: the PDF job, the GPU or the CPU, the weights, the speed; a whole book made into works (09) |
| [backend/piano-sound.md](backend/piano-sound.md) | **The piano sound of a PDF piece** (implementation 10): Accurate-Salamander played by `sfizz_render`, the pedal rule, the sound setting, the effects chain, the per-piece tempo and the 10-second segments, the cache, the assets path, licences and credits |
| [notation-and-parsing.md](../documentation/deprecated/notation-and-parsing.md) | Deprecated: the text-notation MVP path, deleted in implementation 02, Phase 1 |

## The music library (`context/music-library/`)

| File | Description |
|------|-------------|
| [music-library/README.md](music-library/README.md) | The catalogue in two scopes (Private and Public Library), and the pages of this folder |
| [music-library/ontology.md](music-library/ontology.md) | The music library's entities in two scopes, a private row standing for a public one, a public song's metadata and versions, **Add to my library**, the Public Library pages (implementation 02, Phase 13) |
| [music-library/popularity.md](music-library/popularity.md) | Popularity: the formula and the weights chosen by objective criteria, the popularity of a decade, per region, inferred from YouTube views for a song no chart lists, how the pages show it (implementation 02, Phases 12, 13, 16 and 17) |
| [music-library/requests.md](music-library/requests.md) | Requests to the Public Library (version, metadata, fixed version, playlist), the review laid out like a pull request (Conversation, comments on a stretch of the sheet, Sheet) with partial acceptance, a shared Private Library (implementation 02, Phase 14) |
| [music-library/reconciliation.md](music-library/reconciliation.md) | The downloaded music library (`library.sqlite`) mapped onto the public rows: gaps, identity, re-entries, popularity, the seed list, `make public-import` (implementation 02, Phase 12) |
| [music-library/regional-sources.md](music-library/regional-sources.md) | The sources of the `spain` and `catalan` regions from the 60s to today: the charts and lists, their terms, the gaps per decade, the recommendation (implementation 02, Phase 16) |
| [music-library/genres.md](music-library/genres.md) | The genres and film tags of the public songs from Wikidata: the map onto the 13 genres, a song's own or its performer's, `make genres-import` (implementation 02, Phase 18) |
| [music-library/private-library.md](music-library/private-library.md) | **My library**: songs, artists and their names, versions; **Save to library** (the audio written again, the temporary files deleted), **Edit** through a copy, Replace, history (implementation 02, Phase 6) |

## Frontend overview (`context/frontend/`)

| File | Description |
|------|-------------|
| [frontend/README.md](frontend/README.md) | aitu-frontend entry: the sections, the tabs, the data flow |
| [frontend/projects.md](frontend/projects.md) | **Projects and the steps of a project**: the four steps from the audio to the piano sheet, the editor's gestures, the timings |
| [frontend/folders-and-metadata.md](frontend/folders-and-metadata.md) | Folders, the pills, the Filter, the metadata and the info dialog |
| [frontend/classical.md](frontend/classical.md) | **Classical**: the works read from PDF books, by composer and genre, their first bars, the rules of the titles (implementation 09) |
| [frontend/piano-sound.md](frontend/piano-sound.md) | **The piano sound in the page**: Settings (`/settings`), `SegmentPlayer` and `SegmentEngine` (Web Audio, score seconds against audio seconds, the loaded band, the preview), the Save tempo button, which pages play what |
| [frontend/recording-in-sheet.md](frontend/recording-in-sheet.md) | **Recording in Sheet**: the page of a passage, its Current and Proposal, the takes, the speed and the window, Promote |
| [frontend/playlists.md](frontend/playlists.md) | **From other projects and the playlists**: the page that makes a project of passages, the parts of a project (join, split), songs playlists |
| [frontend/play-mode.md](frontend/play-mode.md) | **Play mode**: the sheet alone, Close and Next, Play and Pause, the cursor kept in the middle, lyrics by their frames, Notes Falling as a view, how parts and songs playlists play |
| [frontend/pages.md](frontend/pages.md) | Routes, the shell, and the "position has one home" rule |
| [frontend/lab.md](frontend/lab.md) | **The Lab**: the video reader's five tabs (Video, Calibration, Detection, Notes, Examples), the example set and its score board, the modules, who may open it |
| [frontend/rendering.md](frontend/rendering.md) | How the sheet is drawn: by the backend (`GET /sheet/{uuid}`, an SVG), shown by `frames/FramesSheetPage`; the old vexflow-v2 sheet, removed in implementation 03, Phase 10 |
| [frontend/sheet-page.md](frontend/sheet-page.md) | **The Sheet page**: the header and its buttons, the floating toolbox, the zoom, the cursor and the recording, the veil and the marks the AI leaves on the sheet, the keys |
| [frontend/annotations.md](frontend/annotations.md) | **The Sheet step**: the hub of the new sheet's tools (the note, range and sheet toolboxes, undo, the AI mark); the old sheet's sections are in the archive |
| [frontend/annotations-notes.md](frontend/annotations-notes.md) | The note toolbox of the new sheet: figures, alteration, fingers, hand, beams, grace notes, duplicate, unite, marks, take off the page, the chord keyboard |
| [frontend/annotations-stretches.md](frontend/annotations-stretches.md) | The range toolbox of the new sheet (*Frames*): the frame numbers, Which staff, Key, Clef, Octave, the title bar's actions, Copy and Paste, Delete these frames |
| [frontend/annotations-sheet.md](frontend/annotations-sheet.md) | The sheet toolbox of the new sheet: Info, Key, Transpose, Lyrics, View; the keyboard panel; Print to PDF |
| [frontend/printing.md](frontend/printing.md) | The PDF export: re-wrap to the paper, never scale; the margin is the control |
| [frontend/timestamps.md](frontend/timestamps.md) | UI rule: `mm:ss.cc`, frame labelled by start only, never wraps |

## The AI (`context/ai/`)

| File | Description |
|------|-------------|
| [ai/README.md](ai/README.md) | The AI in the app: the kinds of run, the model and the cost, the AI mark |
| [ai/whole-run.md](ai/whole-run.md) | The whole run: **Write it all again**, the batches, the panel, **Stop** and **Revert** |
| [ai/stretch.md](ai/stretch.md) | A stretch of the sheet with the user's words: the hands, the batches, the checks, the stored run |
| [ai/levels.md](ai/levels.md) | Levels: the catalog of patterns, the grid, the chords of the song, the level copy |
| [ai/level-run.md](ai/level-run.md) | A level run: the plan of the song, the batches, the rules, the check and its limits per level, Strict and Suggested, the explanations, the cost |
| [ai/run-history.md](ai/run-history.md) | The history of AI runs: the log of each level run, the first batch first, an answer to the AI, a batch written again, Go on |

## Music (`context/music/`)

| File | Description |
|------|-------------|
| [music/notation-logic/02-notation-spec.md](music/notation-logic/02-notation-spec.md) | The text-notation contract, and the sparse-COO wire format every matrix still travels as |
| [music/transcription-quality.md](music/transcription-quality.md) | The four layers between audio and a printed figure; layer 4 is the one the wall clock removed |
| [music/piano_svg/01-piano-svg.md](music/piano_svg/01-piano-svg.md) | The 88-key SVG keyboard |

## Other context

| File | Description |
|------|-------------|
| [colors/color-palette.md](colors/color-palette.md) | The palette behind `ui/palette.ts` |
| [language/communication-style.md](language/communication-style.md) | How to write in this repository |
| [language/communication-implementation-plans.md](language/communication-implementation-plans.md) | How to report on an implementation plan: the walkthrough sections, the phase reports, the hand off |

## Implementations journal (`context/implementations/`)

| File | Description |
|------|-------------|
| [implementations/README.md](implementations/README.md) | **Start here.** The six groups (`01-mvp/`, `02-private-web-app/`, `03-apply-poc-research/`, `04-app-enhancements/`, `05-documentation-refresh/`, `06-copy-this-style/`), every implementation with its state, and the numbering rule |

### 06 — Copy this style — IN PROGRESS (Phases 1 and 2 done 2026-11-03)

A stretch the user edited by hand becomes the reference: the code finds the similar passages of the song, the AI checks
them and writes each again in the reference's way of writing. Also a Stop button for a transcription and the first
paste (the brief 04-4, sections 1.1 and 1.2).

| File | Description |
|---|---|
| [implementations/10-porting-research-implementation-2/README.md](implementations/10-porting-research-implementation-2/README.md) | 10, the real piano sound of a PDF piece (Settings, a tempo of its own, 10-second segments): what it is, and every file |
| [implementations/10-porting-research-implementation-2/10-plan.md](implementations/10-porting-research-implementation-2/10-plan.md) | **The plan of 10.** The rules, the decisions, six phases |
| [implementations/10-porting-research-implementation-2/10-checklist.md](implementations/10-porting-research-implementation-2/10-checklist.md) | 10: THE status lookup |
| [implementations/09-ocr-fast/README.md](implementations/09-ocr-fast/README.md) | 09, the PDF reader made fast, big PDFs split into works, a classical music section: what it is, and every file |
| [implementations/09-ocr-fast/09-plan.md](implementations/09-ocr-fast/09-plan.md) | **The plan of 09.** The measures, the models, seven phases |
| [implementations/09-ocr-fast/09-checklist.md](implementations/09-ocr-fast/09-checklist.md) | 09: THE status lookup |
| [implementations/08-ocr-best/README.md](implementations/08-ocr-best/README.md) | 08, the best OCR of piano sheets: what it is, and every file in the folder |
| [implementations/08-ocr-best/08-plan.md](implementations/08-ocr-best/08-plan.md) | **The plan of 08.** The rules, the annotation requirements, the ontology, the three metrics, five phases |
| [implementations/08-ocr-best/08-checklist.md](implementations/08-ocr-best/08-checklist.md) | 08: THE status lookup |
| [implementations/06-copy-this-style/README.md](implementations/06-copy-this-style/README.md) | What it is, and every file in the folder |
| [implementations/06-copy-this-style/06-prompt.md](implementations/06-copy-this-style/06-prompt.md) | Where the brief is (04-4), and what of it 06 does |
| [implementations/06-copy-this-style/06-plan.md](implementations/06-copy-this-style/06-plan.md) | **The plan.** The user's answers, the matcher, the dialog tab, the run, the marks copied, seven phases |
| [implementations/06-copy-this-style/06-checklist.md](implementations/06-copy-this-style/06-checklist.md) | THE status lookup |

### 05 — The documentation refresh — DONE (2026-11-01 to 02)

Every page of `context/` and `documentation/services/` checked against the app after 03, 04, 04-3 and 04-5, in 20
phases run in parallel waves, each with a join for the shared files.

| File | Description |
|------|-------------|
| [implementations/05-documentation-refresh/README.md](implementations/05-documentation-refresh/README.md) | What it is, and every file in the folder |
| [implementations/05-documentation-refresh/05-plan.md](implementations/05-documentation-refresh/05-plan.md) | **The plan.** What was stale, the new pages, how a phase works, the waves, the 20 phases, the owner of every page |
| [implementations/05-documentation-refresh/05-checklist.md](implementations/05-documentation-refresh/05-checklist.md) | THE status lookup |
| [implementations/05-documentation-refresh/05-inventory.md](implementations/05-documentation-refresh/05-inventory.md) | Every page in scope, its owner, its final state |
| `implementations/05-documentation-refresh/05-implementation-phase-N.md`, `05-implementation-join-<W>.md` | One report per phase and per join; each names the code and docs that disagree, for the user |

### 04 — App enhancements — DONE, closed (2026-10-27 to 28; 04-3 to 04-7 to 2026-11-03)

Polish after 03: on the sheet page, Command + scroll zoom, the AI mark (the new logo), the header toolbox, a cursor to
drag; in the sheet, a new decoration-note rule on every sheet, prompt version 6 (simplicity, the amateur pianist), run
on 7 Years, and the Enhance with AI dialog with Simplify left, right or both.
**04-3** (2026-10-29 to 31): folders, the pills and the metadata of projects, frame marks, the levels (the level
copy, the catalog of patterns, the level run), one model for every AI run. **04-5** (2026-10-31 to 11-01): Strict and
Suggested patterns, the rules and explanations of a run, the first batch first, the history of AI runs, the chords of
the song. **04-6** (2026-11-03): a run left after a crash, the model of the AI in one setting, Simplify removed.
**04-7** (2026-11-03): the open points of 04 (the clef rule of 5 columns with 8va in the bass clef, Hard's figures,
Stop, the backend image); 04 is closed. **04-4** is a brief only, left for a later, larger implementation plan (the
user, 2026-11-03).

| File | Description |
|------|-------------|
| [implementations/04-app-enhancements/README.md](implementations/04-app-enhancements/README.md) | What it is, and every file in the folder |
| [implementations/04-app-enhancements/04-context.md](implementations/04-app-enhancements/04-context.md) | **Read after `03-context.md` for any work on the sheet.** What implementation 04 changed, the decisions that bind, where the code is, the open points |
| [implementations/04-app-enhancements/04-1-prompt.md](implementations/04-app-enhancements/04-1-prompt.md) | The brief, in the user's own words, with the answers of the first discussion |
| [implementations/04-app-enhancements/04-2-prompt.md](implementations/04-app-enhancements/04-2-prompt.md) | The second brief: the new logo, and the logo as the AI mark |
| [implementations/04-app-enhancements/04-plan.md](implementations/04-app-enhancements/04-plan.md) | **The plan.** The decisions of 2026-10-27, the design notes, five phases, the changes each phase made |
| [implementations/04-app-enhancements/04-checklist.md](implementations/04-app-enhancements/04-checklist.md) | THE status lookup for this implementation, and the decisions |
| `implementations/04-app-enhancements/04-implementation-phase-N.md` | One report per phase (Phase 1: the sheet page; Phase 2: the decoration-note rule, and its gallery in `gallery/phase-2/`; Phase 3: prompt version 6 and 7 Years, and its gallery in `gallery/phase-3/`; Phase 4: the Enhance with AI dialog and Simplify, and its gallery in `gallery/phase-4/`; Phase 5: the documentation and closing) |
| `implementations/04-app-enhancements/04-3-prompt.md`, [04-3-plan.md](implementations/04-app-enhancements/04-3-plan.md), [04-3-checklist.md](implementations/04-app-enhancements/04-3-checklist.md), `04-3-implementation-phase-N.md` | 04-3: the brief, the plan, the status lookup and one report per phase (1, 2, 2b, 3, 4, 5; Phase 6, the documentation, done by 05) |
| [implementations/04-app-enhancements/04-7-prompt.md](implementations/04-app-enhancements/04-7-prompt.md) | 04-7: the brief of the open points of 04 (the clef of the left hand, Hard's figure check, a Stop of a level run, and others); not started |
| `implementations/04-app-enhancements/04-4-prompt.md` | 04-4: the brief "Copy this style"; not built in 04, planned as implementation 06 (2026-11-03) |
| [implementations/04-app-enhancements/04-6-prompt.md](implementations/04-app-enhancements/04-6-prompt.md), [04-6-plan.md](implementations/04-app-enhancements/04-6-plan.md), [04-6-checklist.md](implementations/04-app-enhancements/04-6-checklist.md), `04-6-implementation-phase-N.md` | 04-6: a run marked stopped when the backend stops, the model of the AI in one setting, Simplify removed; the brief, the plan, the status lookup and one report per phase (1 to 5). Done 2026-11-03 |
| `implementations/04-app-enhancements/04-5-prompt.md`, [04-5-plan.md](implementations/04-app-enhancements/04-5-plan.md), [04-5-checklist.md](implementations/04-app-enhancements/04-5-checklist.md), [04-5-implementation-phases-1-to-4.md](implementations/04-app-enhancements/04-5-implementation-phases-1-to-4.md) | 04-5: the brief, the plan, the status lookup and the report of Phases 1 to 4 |

### 03 — The new sheet (applying the research) — DONE (2026-10-23 to 27)

vexflow-v2 replaced by the chain of research plan 01 (the algorithm, the LLM step with Sonnet 5.5, the SVG engine),
with no compases, tempo, puntillos or silencios on the sheet and no Hands step. Built on the branch
`feat/migrate-new-logic`, merged into `master`.

| File | Description |
|------|-------------|
| [implementations/03-apply-poc-research/README.md](implementations/03-apply-poc-research/README.md) | What it is, and every file in the folder |
| [implementations/03-apply-poc-research/03-context.md](implementations/03-apply-poc-research/03-context.md) | **Read first for any work on the sheet.** The summary of implementation 03 for later implementations, with a link to each phase report |
| [implementations/03-apply-poc-research/03-prompt.md](implementations/03-apply-poc-research/03-prompt.md) | The brief, in the user's own words (Spanish) |
| [implementations/03-apply-poc-research/03-plan.md](implementations/03-apply-poc-research/03-plan.md) | **The plan.** The decisions of 2026-10-23, the binding rules, eleven phases from the core in the backend to vexflow-v2 removed |
| [implementations/03-apply-poc-research/03-checklist.md](implementations/03-apply-poc-research/03-checklist.md) | THE status lookup for this implementation, and the open decisions |
| `implementations/03-apply-poc-research/03-implementation-phase-N.md` | One report per phase (Phase 0: the inventory of everything that uses vexflow-v2; Phase 1: the core in the backend; Phase 2: the new sheet without compases, and its gallery in `gallery/phase-2/`; Phase 3: the engine without compases, and its gallery in `gallery/phase-3/`; Phase 4: the LLM step with Sonnet 5.5, and its gallery in `gallery/phase-4/`; Phase 5: the new Sheet step in the app; Phase 6: editing the new sheet, undo and redo, the hand tool; Phase 7: the note and range tools, Enhance with AI of a stretch, and its gallery in `gallery/phase-7/`; Phase 8: the other screens and the sheet toolbox; Phase 9: the marks of the old sheets and the migration; Phase 10: the old sheet and vexflow-v2 removed) |

### 02 — The private web app — LIVE (Phases 16 and 17 added 2026-10-18)

The app of [app/01-app-context.md](app/01-app-context.md): users, projects, the three storage layers,
the music library, playlists, Play mode, requests. Opened 2026-10-05; Phases 0 to 15 complete on
2026-10-18; Phases 16 (the `spain` and `catalan` regions) and 17 (a popularity inferred from YouTube
views) added the same day.

| File | Description |
|------|-------------|
| [implementations/02-private-web-app/README.md](implementations/02-private-web-app/README.md) | What it is, and every file in the folder |
| [implementations/02-private-web-app/02-prompt.md](implementations/02-private-web-app/02-prompt.md) | The brief, in the user's own words |
| [implementations/02-private-web-app/02-plan.md](implementations/02-private-web-app/02-plan.md) | **The plan.** The structure of the app, the design system, `.database/`, users, projects, the sheet, the music library, eighteen phases |
| [implementations/02-private-web-app/02-checklist.md](implementations/02-private-web-app/02-checklist.md) | THE status lookup for this implementation, and the decisions Q-1 to Q-8 |
| `implementations/02-private-web-app/02-implementation-phase-N.md` | One report per finished phase |
| [implementations/02-private-web-app/public-library-build/README.md](implementations/02-private-web-app/public-library-build/README.md) | 02-a, the parallel work: the data of the Public Library from `musicchartsarchive.com` |

### 01-mvp — The MVP: one audio file to one piano sheet — CLOSED

Nine implementations, all closed or complete. Their rules and frozen decisions still bind new work.

#### 01 — Epics master plan — COMPLETE 2026-09-13

| File | Description |
|------|-------------|
| [implementations/01-mvp/01-epics-master-plan/README.md](implementations/01-mvp/01-epics-master-plan/README.md) | Status in one look |
| [implementations/01-mvp/01-epics-master-plan/plan/README.md](implementations/01-mvp/01-epics-master-plan/plan/README.md) | How the plan is organised; the epic list in implementation order |
| [implementations/01-mvp/01-epics-master-plan/plan/wall-clock-rewrite.md](implementations/01-mvp/01-epics-master-plan/plan/wall-clock-rewrite.md) | **Read before planning anything new.** The five rules, the splice rule, the verdict per epic |
| [implementations/01-mvp/01-epics-master-plan/plan/checklist.md](implementations/01-mvp/01-epics-master-plan/plan/checklist.md) | The status lookup of the fourteen epics |
| [implementations/01-mvp/01-epics-master-plan/plan/system-prompt-workers.md](implementations/01-mvp/01-epics-master-plan/plan/system-prompt-workers.md) | System prompt for worker LLMs implementing tasks |
| `implementations/01-mvp/01-epics-master-plan/plan/epic-NN-*/` | 14 epic folders, each with an index, story folders and task files |
| [implementations/01-mvp/01-epics-master-plan/progress/README.md](implementations/01-mvp/01-epics-master-plan/progress/README.md) | The progress journal: one report per task |
| [implementations/01-mvp/01-epics-master-plan/progress/RETROSPECTIVE.md](implementations/01-mvp/01-epics-master-plan/progress/RETROSPECTIVE.md) | **The journal, closed.** What the fourteen epics cost, what was cancelled, what held |
| [implementations/01-mvp/01-epics-master-plan/progress/2026-08-10-time-based-concept-closed.md](implementations/01-mvp/01-epics-master-plan/progress/2026-08-10-time-based-concept-closed.md) | The wall-clock refactor from start to close |
| [implementations/01-mvp/01-epics-master-plan/progress/plan-resume/README.md](implementations/01-mvp/01-epics-master-plan/progress/plan-resume/README.md) | The work committed after the refactor closed, reported late by Epic 14 |
| [implementations/01-mvp/01-epics-master-plan/progress/user_review/README.md](implementations/01-mvp/01-epics-master-plan/progress/user_review/README.md) | What to open and click, per epic |

#### 02 — VexFlow migration — CLOSED

| File | Description |
|------|-------------|
| [implementations/01-mvp/02-vexflow-migration/README.md](implementations/01-mvp/02-vexflow-migration/README.md) | Why we built our own renderer instead of drawing with VexFlow |
| [implementations/01-mvp/02-vexflow-migration/01-system-prompt-vexflow-v2.md](implementations/01-mvp/02-vexflow-migration/01-system-prompt-vexflow-v2.md) | The brief that created `@aimpromptu/grid-notation` |

#### 03 — Time-based concept refactor — CLOSED 2026-08-10

Wall-clock matrix columns and figure-as-label rendering. Spanned **two repositories**. The folder
is history, but `decisions.md` stays binding.

| File | Description |
|------|-------------|
| [implementations/01-mvp/03-time-based-concept/CLOSURE.md](implementations/01-mvp/03-time-based-concept/CLOSURE.md) | **Start here.** Why it closed, what shipped, what was dropped, the duplicated P8 numbering |
| [implementations/01-mvp/03-time-based-concept/README.md](implementations/01-mvp/03-time-based-concept/README.md) | Navigation and the cross-repo reporting rule |
| [implementations/01-mvp/03-time-based-concept/PRD.md](implementations/01-mvp/03-time-based-concept/PRD.md) | Why, what changes, what is out of scope, success criteria |
| [implementations/01-mvp/03-time-based-concept/decisions.md](implementations/01-mvp/03-time-based-concept/decisions.md) | **D-01 … D-34, frozen and still binding.** Every task cites these |
| [implementations/01-mvp/03-time-based-concept/contract.md](implementations/01-mvp/03-time-based-concept/contract.md) | Backend ↔ `@aimpromptu/grid-notation` data contract |
| [implementations/01-mvp/03-time-based-concept/plan.md](implementations/01-mvp/03-time-based-concept/plan.md) | Phases 0–8 as planned. Historical |
| [implementations/01-mvp/03-time-based-concept/checklist.md](implementations/01-mvp/03-time-based-concept/checklist.md) | The final state of every box, with the two cancellations |
| [implementations/01-mvp/03-time-based-concept/progress/README.md](implementations/01-mvp/03-time-based-concept/progress/README.md) | Where task reports go, including `vexflow-v2` work |
| [implementations/01-mvp/03-time-based-concept/progress/issues.md](implementations/01-mvp/03-time-based-concept/progress/issues.md) | Append-only log of anything contradicting a frozen decision |
| [implementations/01-mvp/03-time-based-concept/user-reviews.md](implementations/01-mvp/03-time-based-concept/user-reviews.md) | **What to open and click to see all of it** |

#### 04 — Synthesia to notes — Phases 1 to 4 complete

Reading a piano roll video into the same `events.json` the transcription model writes. Opened
2026-09-13. 02 moves the video reader into **From source** and its development pages into Lab.

| File | Description |
|------|-------------|
| [implementations/01-mvp/04-synthesia-to-notes/README.md](implementations/01-mvp/04-synthesia-to-notes/README.md) | What it is, and every file in the folder |
| [implementations/01-mvp/04-synthesia-to-notes/04-prompt.md](implementations/01-mvp/04-synthesia-to-notes/04-prompt.md) | The brief, in the user's own words |
| [implementations/01-mvp/04-synthesia-to-notes/04-plan.md](implementations/01-mvp/04-synthesia-to-notes/04-plan.md) | **The plan.** Terminology, storage, the HTTP surface, the algorithm, the five phases |
| [implementations/01-mvp/04-synthesia-to-notes/04-decisions.md](implementations/01-mvp/04-synthesia-to-notes/04-decisions.md) | **V-01 … V-43, frozen.** V-09 is superseded by V-37 |
| [implementations/01-mvp/04-synthesia-to-notes/04-checklist.md](implementations/01-mvp/04-synthesia-to-notes/04-checklist.md) | The status lookup for this implementation |
| [implementations/01-mvp/04-synthesia-to-notes/04-phase-1-implementation.md](implementations/01-mvp/04-synthesia-to-notes/04-phase-1-implementation.md) | Phase 1: the survey, the casuistry catalogue, the five detectors, the scroll speed |
| [implementations/01-mvp/04-synthesia-to-notes/04-phase-2-implementation.md](implementations/01-mvp/04-synthesia-to-notes/04-phase-2-implementation.md) | Phase 2: the detector in the app, the annotation page, the score board |
| [implementations/01-mvp/04-synthesia-to-notes/04-phase-3-implementation.md](implementations/01-mvp/04-synthesia-to-notes/04-phase-3-implementation.md) | Phase 3: a real video downloaded, sampled, calibrated, measured and read into `frames.jsonl` |
| `implementations/01-mvp/04-synthesia-to-notes/examples/` | 24 screenshots covering how these videos draw a rectangle; the backend reads them for Lab |

#### 05 — The piano overlay, found from the black keys — COMPLETE 2026-09-14

| File | Description |
|------|-------------|
| [implementations/01-mvp/05-piano-overlay-from-black-keys/README.md](implementations/01-mvp/05-piano-overlay-from-black-keys/README.md) | What it is, what it does not touch, and the decisions it changed |
| [implementations/01-mvp/05-piano-overlay-from-black-keys/05-prompt.md](implementations/01-mvp/05-piano-overlay-from-black-keys/05-prompt.md) | The brief, in the user's own words |
| [implementations/01-mvp/05-piano-overlay-from-black-keys/05-plan.md](implementations/01-mvp/05-piano-overlay-from-black-keys/05-plan.md) | **The plan.** The model change and its cost, the finder, the two routes and their score, three phases |
| [implementations/01-mvp/05-piano-overlay-from-black-keys/05-checklist.md](implementations/01-mvp/05-piano-overlay-from-black-keys/05-checklist.md) | The status lookup for this implementation |
| `implementations/01-mvp/05-piano-overlay-from-black-keys/05-phase-N-implementation.md` | Three phase reports: the finder and the route chosen, per-key borders, the finder in the app |
| `pocs/poc-piano-overlay/` | Phase 1's spike, under `pocs/`: scripts, truth, tables in `RESULTS.md` |

#### 06 — Varied implementations — first brief COMPLETE 2026-09-16

| File | Description |
|------|-------------|
| [implementations/01-mvp/06-varied-implementations/README.md](implementations/01-mvp/06-varied-implementations/README.md) | Undo and redo on the sheet, and the slider for the space between systems |
| [implementations/01-mvp/06-varied-implementations/06-checklist.md](implementations/01-mvp/06-varied-implementations/06-checklist.md) | The status lookup |

#### 07 — Enhancing the sheet — COMPLETE

| File | Description |
|------|-------------|
| [implementations/01-mvp/07-enhancing-the-sheet/07-00-context.md](implementations/01-mvp/07-enhancing-the-sheet/07-00-context.md) | The context every task of 07 starts from |
| [implementations/01-mvp/07-enhancing-the-sheet/07-01-new-enchancements-v1.md](implementations/01-mvp/07-enhancing-the-sheet/07-01-new-enchancements-v1.md) | The brief: nine tasks on the piano sheet |
| `implementations/01-mvp/07-enhancing-the-sheet/07-0N-implementation.md` | Four reports: tasks 1 to 6, zoom and lyrics, octave brackets, task 9 |

#### 08 — MuScriptor, the live piano roll, and the move to Ubuntu — COMPLETE 2026-10-01

| File | Description |
|------|-------------|
| [implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/README.md](implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/README.md) | What it is, and every file in the folder |
| [implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-prompt.md](implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-prompt.md) | The brief, in the user's own words |
| [implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-plan.md](implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-plan.md) | **The plan.** Terminology, the format, the flow page, revisions, the move, ten phases, decisions Q-1 to Q-7 (section 11) |
| [implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-checklist.md](implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-checklist.md) | The status lookup for this implementation |
| `implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/08-implementation-phase-N.md` | Ten phase reports, 0 to 9 |
| `implementations/01-mvp/08-new-algorithm-notes-detection-muscriptor/measurements/` | Raw measurements of Phases 2 to 9 |
| `pocs/poc-muscriptor/` | Phase 1's POC: MuScriptor's output, speed, lag, against ByteDance; `RESULTS.md` |

#### 09 — Minimal UI — folded into 02

| File | Description |
|------|-------------|
| [implementations/01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md](implementations/01-mvp/09-minimal-ui/09-minimal-ui-guidelines.md) | **The rules for every screen**, and the pass of 13 checks every UI phase of 02 runs |
| [implementations/01-mvp/09-minimal-ui/09-prompt.md](implementations/01-mvp/09-minimal-ui/09-prompt.md) | The brief, absorbed by the 02 plan |

## Archive (`context/archive/`)

| File | Description |
|------|-------------|
| [archive/README.md](archive/README.md) | Historical context; pointer to the docs-migration kit |
| [archive/superseded/README.md](archive/superseded/README.md) | **Documents describing a model or screen the app no longer has**, with where each current answer lives |
| `archive/superseded/` | `01-matrix-notation-logic.md`, `03-editing-logic.md`, `app-shell.md`, `compose-panel.md`, `loaded-scores.md`, `rendering-pipeline.md` |
| [archive/old-sheet-tools/annotations-notes.md](archive/old-sheet-tools/annotations-notes.md), [archive/old-sheet-tools/annotations-stretches.md](archive/old-sheet-tools/annotations-stretches.md), [archive/old-sheet-tools/annotations-hub-old-sheet.md](archive/old-sheet-tools/annotations-hub-old-sheet.md) | The old sheet's toolbox pages (the old sheet's note and range toolboxes) and the hub's old-sheet sections: the record of the vexflow-v2 sheet (removed in implementation 03, Phase 10) |
| `archive/docs-migration/` | The completed documentation migration kit: plan, checklist, templates, deletions log |
| `archive/TODO.md`, `archive/project-features.md`, `archive/project-implementation-organization.md` | The first notes and briefs of the project, from before the MVP; they describe the old model |
| [archive/project-timings.md](archive/project-timings.md) | The measured times of a project's steps (implementations 08 and 03), moved out of `frontend/projects.md` |
| [archive/piano-transcription-python-solutions.md](archive/piano-transcription-python-solutions.md) | The engine survey that chose ByteDance before MuScriptor replaced it |

## Documentation tree (`documentation/`)

| File | Description |
|------|-------------|
| [../documentation/README.md](../documentation/README.md) | Layout of the detail tree |
| [../documentation/services/README.md](../documentation/services/README.md) | Service detail index |

### Backend detail (`documentation/services/backend/`)

| File | Description |
|------|-------------|
| [../documentation/services/backend/endpoints.md](../documentation/services/backend/endpoints.md) | The whole HTTP surface, route by route, and what each obeys |
| [../documentation/services/backend/time-matrix.md](../documentation/services/backend/time-matrix.md) | What stays of schema 2.0: the frame length, the figure names, the marks an old `sheet.json` holds |
| [../documentation/services/backend/sheet-f1.md](../documentation/services/backend/sheet-f1.md) | The new sheet: the files of a part, the F1 text, how the algorithm makes it |
| [../documentation/services/backend/piano-sound.md](../documentation/services/backend/piano-sound.md) | The piano sound in the code: the modules of `sound/`, the renderer command, the routes, the cache files and keys, `AITU_SOUND_DIR`, the image stage, the tests |
| [../documentation/services/backend/pdf-reader.md](../documentation/services/backend/pdf-reader.md) | The PDF reader in the code: the flow of a PDF piece, the copy of the lab's reader, the weights and their check, the devices, the pool and the 80 % rule, the ingest of a whole book, the tests |
| [../documentation/services/backend/sheet-drawing.md](../documentation/services/backend/sheet-drawing.md) | How the backend draws the new sheet: the routes, the layout and the lines, the glyphs, the frame marks, the lyrics, the SVG and the pages |
| [../documentation/services/backend/ai-runs.md](../documentation/services/backend/ai-runs.md) | The code of the AI runs: the model client, the job, the windows and the check, the prompt, the routes |
| [../documentation/services/backend/ai-levels.md](../documentation/services/backend/ai-levels.md) | The code of the levels: the catalog, the grid, the harmony, the hands, the chords of the song, the level copy, the level run, the history of runs (the log), the dialog |
| [../documentation/services/backend/events-to-sheet.md](../documentation/services/backend/events-to-sheet.md) | The derivation path from the stored notes to the hand split the new sheet starts from, with the reason for each ordering |
| [../documentation/services/backend/transcription-pipeline.md](../documentation/services/backend/transcription-pipeline.md) | Engines, thresholds, the artifact and leakage filters, the measurement behind each number |
| [../documentation/services/backend/hand-inference-second-pass.md](../documentation/services/backend/hand-inference-second-pass.md) | The gated repair pass over the hand split |
| [../documentation/services/backend/rhythm-and-annotations.md](../documentation/services/backend/rhythm-and-annotations.md) | `sheet.json` (once `rhythm.json`) field by field: everything a reader decided, the lyrics pieces and pool |
| [../documentation/services/backend/editing-and-compose.md](../documentation/services/backend/editing-and-compose.md) | The replacement splice, and the one place a piece may change length |
| [../documentation/services/backend/paths-and-data.md](../documentation/services/backend/paths-and-data.md) | `.database/`: every path, the bundle, the timeline, every table, backup and check |
| [../documentation/deprecated/schemas.md](../documentation/deprecated/schemas.md) | Deprecated: the models of the deleted text-notation MVP |
| [../documentation/deprecated/sequence-logic.md](../documentation/deprecated/sequence-logic.md) | Deprecated: `matrix/text_notation.py`, now only a builder of test matrices |
| [../documentation/deprecated/time-matrix.md](../documentation/deprecated/time-matrix.md) | Deprecated: the old sheet's score payload (envelope, ladder, passages, printed notes, layout hints), removed in implementation 03, Phase 10 |
| [../documentation/deprecated/grid-notation.md](../documentation/deprecated/grid-notation.md) | Deprecated: the vexflow-v2 renderer of the old sheet (`@aimpromptu/grid-notation`, `TimeScoreView`), removed in implementation 03, Phase 10 |

### Frontend detail (`documentation/services/frontend/`)

| File | Description |
|------|-------------|
| [../documentation/services/frontend/components.md](../documentation/services/frontend/components.md) | The component tree, the routes, and where each piece lives |
| [../documentation/services/frontend/score-pdf.md](../documentation/services/frontend/score-pdf.md) | The PDF writer: the backend's pages to PDF operators, the fonts, how to check a bad file |

### Other (`documentation/`)

| File | Description |
|------|-------------|
| [../documentation/issues/README.md](../documentation/issues/README.md) | Troubleshooting runbooks |
| [../documentation/issues/piano-matrix-sustains-and-phantom-onsets.md](../documentation/issues/piano-matrix-sustains-and-phantom-onsets.md) | Held chords printing short; chords with a note too many |
| [../documentation/issues/hand-split-ledger-lines.md](../documentation/issues/hand-split-ledger-lines.md) | A hand printed far outside its own staff under a pile of ledger lines |
| [../documentation/issues/rhythm-figures-and-tempo.md](../documentation/issues/rhythm-figures-and-tempo.md) | **Retired.** An evenly played passage printing as mixed figures — the bug class the wall clock removed |
| [../documentation/implementations/README.md](../documentation/implementations/README.md) | Stable topic-based how-tos |
| [../documentation/deprecated/README.md](../documentation/deprecated/README.md) | Superseded or removed features (banner required) |
| [../documentation/archive/README.md](../documentation/archive/README.md) | Historical reference |
| [../documentation/archive/vexflow-reference.md](../documentation/archive/vexflow-reference.md) | Archived VexFlow EasyScore notes (history) |

## The old renderer's own documentation

`@aimpromptu/grid-notation`, the renderer of the old sheet, is documented in the sibling checkout
`../vexflow-v2/documentation/` (seven numbered files from quick start through annotations, playback
and integration). The app no longer uses it since implementation 03, Phase 10; the new sheet's
engine is documented in `aitu-backend/src/aitu_backend/sheet/README.md`.

## Subrepo pointers

| File | Description |
|------|-------------|
| [../aitu-backend/README.md](../aitu-backend/README.md) | Backend entry → links to `context/backend/` |
| [../aitu-frontend/README.md](../aitu-frontend/README.md) | Frontend entry → links to `context/frontend/` |
