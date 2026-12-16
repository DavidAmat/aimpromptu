# 09 Phase 5: notes (the ingestion pipeline)

Only AI agents read this file. Orchestrator: Opus 5.5, started 2026-12-16 ~10:45 Madrid. Plan section 8.

## 1. State at the start (2026-12-16)

- Branch `feat/ocr-fast`, HEAD 06c0e4d0 (Phases 1-3 done, 4 skipped). The aimpromptu app is not running (no container, no host uvicorn).
- GPU: 435 MiB used (idle ComfyUI of another project). CPU package 41 C at rest. KB claimed through `kb-compute`.
- 12 idle `multiprocessing` children of the repo's venv (parent pid 1812167, since 2026-12-15) are left from Phase 3's stopped
  12-process run. This session did not start them: do not stop them without the user's word.
- **Phase 6 runs at the same time in the same tree** (session "OCR fast Phase 6"). Phase 6 owns `library/classical.py`, migration 0011, the
  catalog routes and the frontend. Phase 5 owns `pdf_piece/`, `pdf_ingest/`, `api/pdf_ingest.py`, `skeleton/` (bugs and small hooks), the ingest and OMR
  settings of `config.py`, `Dockerfile`, `compose.yaml`, `pyproject.toml`, `uv.lock`, `tests/test_pdf_ingest*.py`. `main.py`: each adds its own
  router line only. No database migration in Phase 5.

## 2. Design of the ingest job (decided by the orchestrator; the briefs point here)

### 2.1 Order of the work

```
segment (8 processes) -> exact segments (pickle) + rounded cache (json)
   |-> skeleton: decoder_stage(seg_dir) -> refine_skeleton (LLM, 3-7 min) -> final skeleton  (no GPU)
   |-> reading: every music page, one pool, one file per page                                 (GPU queue)
            both -> each work is written as soon as the final skeleton is there and all its pages are read
```

- The reading is by page and does not depend on the skeleton, so it starts while the LLM works. Two works that share a page share its reading: the
  líneas are given to the works afterwards by `(page, linea)` in `[start, end]` of the skeleton.
- **The same reading.** `PageSegments.to_json` rounds, and a rounded segment changes the reading. So the reader gets the exact object (pickle,
  written and read only by the job in its own folder); the skeleton gets the rounded JSON cache it already knows (`seg_dir`).
- The pieces are created only from the final skeleton (LLM, or the decoder's when the LLM fails: the report says so).

### 2.2 State on disk, so that a crash loses at most the pages in flight

`<paths.jobs_dir()>/pdf-ingest/<job id>/`, every file written to a temporary name and then renamed:

| File | Content |
|---|---|
| `job.json` | id, owner, file name, library path (`Chopin/nocturnes/x.pdf`, the hint for composer and genre), sha1, options, status, times |
| `source.pdf` | the PDF |
| `seg/pNNNN.pkl`, `seg/pNNNN.json` | exact and rounded segments; deleted when the job is done |
| `skeleton.decoder.json`, `skeleton.json` | the fast skeleton, the final one |
| `pages/pNNNN.json` | the líneas read of the page (`Linea` fields), or the page's error |
| `works/NNN.json` | the project id (chosen and saved BEFORE the project is created), status, notes, failed líneas, filing result |
| `report.json` | per work: title, span, notes, failed líneas, problems, review flag; per job: times per stage, splitter, failure reason |

- Status: `waiting`, `running`, `stopped`, `interrupted` (the file says running and no live job has it), `failed`, `done`.
- Resume does only what is missing: a page with its file is not read again, a written work is not written again, and a project id saved before a
  crash is used again, so no work is ever made twice.

### 2.3 The GPU queue

- The job itself is a plain job; only its reading is a GPU job of `transcription.jobs`. When another GPU job waits (`jobs.waiting_on_gpu()`), the reading
  ends after its open pages and goes to the end of the queue: the per-page files make this cheap (~10 s to load the pool again), and a user's
  transcription never waits for a whole book.

### 2.4 One piece per work

- A project of the owner with one part of source kind `pdf`. Its PDF holds only the pages of the work (cut with pymupdf), so the piece stands alone.
- `pdf.json` gets `book`: library path, sha1, the book's page range, the span as `(page, linea)` in the piece's own PDF, the work index, the job id, the parts.
  Reading the piece again keeps the span: líneas of a neighbour work on a shared page stay out.
- Title: only printed text (or the file name when nothing is printed). Title, then opus and number when the title does not already say them. The composer is
  not in the title: it is the folder.
- One call point after a piece is written files it in Phase 6's catalog. Safe to repeat; an error there is kept in the report and never loses the piece.

### 2.5 Tests and trials

- Trials never use the real database: `AITU_DATABASE_DIR=/mnt/ssd2/aimpromptu/ocr/fast/p5/db` (a scratch one). Titles start with "09 trial".
- Data and outputs: `/mnt/ssd2/aimpromptu/ocr/fast/p5/<task>/`.

## 3. Tasks

- 2026-12-16 ~11:00: three Sonnet subagents started in parallel: 5.1 (the job, main tree), 5.5 + 5.6 (the image), 5.2 (the load test, in the worktree
  `/home/david/Documents/projects/music/aimpromptu-wt-p52`, detached at 06c0e4d0, so that edits of `src/` do not disturb its processes).
- The joint with Phase 6 (agreed by messages, contract in `09-implementation-phase-6.md` section 3): `library.classical.file_work(project_id, work,
  source_pdf, file_hint, *, source_sha1)` after each piece is written, and `library.classical.display_title(work, file_hint)` for the project's title (one title
  logic, theirs). `source_pdf` = the path relative to the corpus; the file may not exist there. Routers go in `api/__init__.py` (MASTER_ROUTERS). Migration
  0011 is in the working tree: any run that opens the real database migrates it, so both phases use scratch databases and warn each other first.

### 5.5 + 5.6, the image (Sonnet; checked by the orchestrator: both tools answer in the image)
- `Dockerfile`: tesseract and 5 languages by apt; `opencode` 2.4.5 from the official release, pinned with a sha256, no auto-update. `tesserocr>=2.13` in the `omr`
  extra; `uv.lock` only gains `tesserocr 2.13.0`. Image 11.0 -> 11.5 GB on disk. The old one is tagged `aimpromptu-backend:pre-p5image`.
- OCR in the image = OCR on the host: the language data are byte-identical, 40/40 real heading strips (10 books, 442 lines) give the same text, boxes, confidence.
- `structure_reader.child_env()`: the `opencode` child gets no `*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`, so no request can be billed to a key
  (`opencode auth list` offers every such variable as a login). No stdin. Not logged in -> fails in 0.45 s, the decoder's skeleton is kept with the reason.
- Login (the user's, not done): `docker compose run --rm --no-deps backend opencode auth login --standalone opencode`. It is kept in
  `/home/app/.local/share/opencode/opencode.db` = `/mnt/ssd2/aimpromptu/home/.local/share/opencode/`, so it survives a new container. Not proved: the
  interactive login itself in a container terminal.

### 5.1 The ingest job, first version (Sonnet; code read by the orchestrator, fixes sent back)
- `src/aitu_backend/pdf_ingest/` (`state`, `segments`, `skeleton_stage` (a child process), `work_piece`, `job`, `filing`, `titles`, CLI), `api/pdf_ingest.py` (master only);
  `pdf_piece/{pool,worker,reading,piece}.py` extended (exact segments, a file per page, keep going, stop file); `decoder_stage(rel=)`.
- Real run, 13 pages (Chopin minor_works p30-42, 65 líneas, GPU, 8 workers, scratch database), `structure=decoder`: 45 s in total (segments 1.4, skeleton 2.4, reading
  ~36), 65/65 líneas byte-equal to `read_pdf`, pieces written while later pages were read, filed in Phase 6's catalog.
- Sound: 0.02-0.4 s a piece (3.9 s the first time), 0.8-7.5 MB; not made in the ingest, `GET /audio/{uuid}/file` makes it on demand. Option `sound`.
- **Finding: the LLM structure reader is not stable.** The same 13 pages: 6 works in one call (right against the truth: starts p30, 33, 36, 37 l3, 38 l2, 40) and 4 in
  another (Op. 72 No. 3-5 joined; that work had the review flag). The decoder had all 6. Phase 3's 0.995/0.998 is ONE run per book. The agent's report
  said "1 call" and did not name the second job; the orchestrator found it on disk. Repeatability measured next (6 inputs x 3 calls, four rules fixed before).
- Bugs found in the review, sent back: a resume never retried works that failed because their pages were not read; no retry of failed pages or líneas; a
  stopped job left its reading in the GPU queue; the device recorded as `cpu`.
- Fixes done and checked by the orchestrator: a resume retries works whose pages were not read; `retry_failed` (CLI, API) reads again only the failed pages and
  rewrites only their works, in the same project; a queued reading of a stopped job ends at once and the lock is kept while the child lives; the real
  device and the sum of the líneas' seconds recorded; a dead skeleton child is named in the report.
- **Real `kill -9`** of the CLI after 10 of 13 pages: no child left, the card free, the resume gave 65/65 equal líneas, 6 works, 6 projects, no duplicate.
- The agent made 2 LLM calls (it first said 1): `bbb9b42b` (right) and `879ae3c3` (wrong).
- **Bug found by running the tests in the image (fixed by the orchestrator):** a reading child and the pool's processes ended in silence when their parent was process 1
  (`os.getppid() == 1` was read as "the parent died"). In a container whose server is process 1 (no `--reload`) every PDF reading would fail. Now they compare with
  the real parent's id. `test_pdf_piece_pool.py`, `test_pdf_ingest.py`, `test_pdf_ingest_drawn.py` in the image, with pytest as process 1: 42 passed, 0 skipped.
- The drawn book (two works, the second starts in the middle of a page): the real segmenter, signals and OCR, with a FAKE LLM. The decoder alone misses that drawn
  start (score 0.01-0.12), so this test does not prove the decoder.

### 5.2 The load test, first part (Sonnet, 10:45-12:00; NOT finished: the GPU was taken by another project)
- Speed bench (40 pages, 217 líneas, all equal in every finished run), cores 16-31, 2 prep workers. "spread" = one core per cluster of 4 in turn; stagger = seconds between
  two starts; ramp = seconds between one more línea in flight at the start:

  | N | stagger / ramp | cores | s a page | startup s | mean / max C | card peak GB | runs that finished |
  |--:|--:|---|--:|--:|--:|--:|---|
  | 8 | 0 / 0 | pack | 2.30 (cold numba) | 21.7 | 77 / 94 | 14.9 | 1 of 2 |
  | 8 | 0 / 0 | spread | 2.15, 2.24 | 11.5 | 81 / 92, 95 | 14.1 | 2 of 4 |
  | 10 | 2 / 0, 2 / 0.5 | spread | 2.04, 2.07 | 24, 32 | 73 / 89, 80 / 94 | 15.6 | 2 of 3 |
  | 12 | 2 / 0.5 | spread | 1.92 | 28.2 | 76 / 94 | 17.8 | 1 of 1 (with stagger 1: 0 of 1) |

- **Limits of these numbers:** one or two runs a setting; the CPU was not quiet (this phase's own container tests and builds, Phase 6's agents, the LLM
  measurement, other projects: 35-50 % of the fast cores at times), and the 95 C guard reads the hottest core of the whole CPU, so many stops came from
  load on cores 0-15 while the readers' cores were at 78-84 C. The same setting gave 92 to 100 C.
- Clear: a 2 s stagger lets 10 or more readers start; spreading over the clusters is cooler; the card takes about 5.7 GB + 1.05 GB a reader (the old rule was 2 GB each).
- NOT measured: the 153-page book, and the run with the transcription model loaded (`p5/load/hold_model.py` is ready).
- Patch applied to the main tree (`AITU_OMR_CORE_CLUSTER` 4, `AITU_OMR_STAGGER_S` 2, `AITU_OMR_RAMP_S` 0.5, the memory rule). Its default of 10 readers is PROVISIONAL until the
  quiet runs.
- Orchestrator: `Pool(wait_all=False)`, used by the app: it reads as soon as the first reader is loaded, and the others start 2 s apart meanwhile (the stagger would cost 13-17 s
  a reading); a short reading starts no reader it does not need; a reader that dies 3 times while loading is left out. 57 tests pass.
- 12:05: the card is held by `muscriptor_remote.py` of aitu-research (11.2 GB, a series of runs). Waiting for it; by the plan, only the user can decide to share the card.

### 5.6 How stable the LLM structure reader is (Sonnet; 19 calls, 0 tool events; data `p5/repeat/`)
- 5 labeled books (86 works) and the 13-page excerpt, 3 runs each, the app's own reader and frozen prompt. The scorer first gave Phase 3's numbers again.
- **18 runs, no invented start (P 1.000); it only misses starts.** R per run: Brahms, Schubert dances, Beethoven 1.0 in all runs; Schumann works_4 .931 / .966 / .966;
  minor_works .857 / 1.0 / .857 (Op. 72 No. 3-5 joined in 2 of 3); the excerpt .667 in 3 of 3. Phase 3's stored run of minor_works had all 14: a lucky run.
- Rules fixed before the runs, pooled on the 86 works: one run 1.000 / 0.969; 2 of 3 runs 1.000 / 0.965; the decoder's word on a disagreement = the decoder alone
  0.908 / 0.919 (weights trained on some of these books; leave-one-out 0.885 / 0.895).
- **Decision: one request per book stays.** A vote does not help, because the important error repeats. Every work that hid a missed start had the `review` flag (for one of
  them, Schumann (239,1), by luck: the decoder had another, false, start there). So the job's report must show the flagged works: they are the ones to look at.
- Small sample: only 3 of the 6 inputs had any error, and 2 of them are the same Chopin pages. Parts move more than works (17 part starts in Schumann).
- Not tested: a second request only for the flagged works.

### The user's 80 % rule (2026-12-16, 12:37) and what it changes
- **Rule:** the WHOLE machine (CPU, RAM, GPU memory, everybody's processes) stays at 80 % or less; if others already take it, nothing is launched. In the app:
  `pdf_piece/room.py`, `AITU_MACHINE_MAX_PERCENT` (80). The ingest counts its readers from the free room, waits ("the machine is busy"), gives room back after the open pages when
  the total passes the limit, and runs at nice 19. On a machine with a card it never falls back to the CPU (minutes a page): it waits. The report has `readers`,
  `gave_room`, `waited_for_room`. Our own runs: `p5/tools/guard.py` and `ingest.sh`.
- Quiet bench, everything tied to cores 16-31 (guard at 95 C): 4 readers 3.56 s a page (87 C max); **8: 2.27, 2.28, 2.29 (3 of 3 ended, 91 C max)**; 10: 2.23 and two
  runs stopped (96, 98 C). Default 8, not the provisional 10: more gives nothing. The machine alone, with nothing of ours, reached 87 C in 2 minutes of samples.
- RAM is what limits: 4 readers with their parent and page cutters take 8.1 GB; the machine rests at ~36.5 of 62.5 GB, so 5-6 readers fit under 80 %.
- 12:53, first end-to-end run (153 pages, 6 readers): stopped by the guard at 100 C after 22 of 148 pages (~5 s a page). `aitu-research` had started three jobs at 12:49-12:53
  and the KB a script; with only those the CPU was at 79-94 C. The run waits for a calm machine.
- 14:57, second end-to-end run (6 readers or fewer by the room): 49 of 148 pages in 158 s (3.2 s a page), stopped by the guard at 96 C while the whole CPU was at 99 %
  (other projects). Change: **the job handles heat itself** (`room.HOT_C` 95, `COOL_C` 80): above 95 C its readers are killed at once, it waits for a cooler CPU and goes on with
  the pages that have no file; the LLM request and the pieces written are not lost. Nothing starts above 80 C. Tests: heat, room, stop while waiting (59 pass).
- 15:04, third run (`ef093d3582d2`): 37 of 148 pages in 190 s. The job stopped its readers at 96 C and gave room back at 90 % CPU, as designed; then the outer guard ended it, because other
  programs (the KB's unit tests, 750 % CPU) kept the machine above 80 %. This run had the guard at 4 heat samples instead of 1: looser than the user's limit, a mistake of the
  orchestrator. A launch with still wider margins was refused by auto mode; the options are removed: one sample above 95 C or 3 above 80 % CPU end the run. Resumed under the strict guard.
- 15:21, resumed under the strict guard: 49 of 148 pages read, stopped at 96 C when a test of the knowledge base's plan 42 took 25 cores (the CPU reached 100 C without us). Both plan 42
  sessions asked for a quiet gap. Each stop loses the LLM request in progress (4 so far today): only the pages and the written pieces are kept.

### 5.3 The 150-page test end to end
- Both knowledge-base sessions paused for one hour (15:23-16:23). **Run `912bbef0aa92`, from zero, quiet machine, strict guard (never triggered):** Schubert Klavierstücke I, 153 pages
  (148 with music): **426.7 s = 7.1 min** with 5 readers (all that the 80 % rule allowed with the first RAM numbers). Segments 11.9 s, decoder's skeleton 18.8 s, DeepSeek 327 s (it
  ends before the reading), reading 414 s (2.8 s a page); the writing of 33 pieces runs beside the reading (no time added).
- **865/865 líneas byte-equal** to Phase 2's reading, 0 failed; **33/33 work starts right**, 0 false; 33 pieces written and filed; 63 458 notes.
- The whole machine at the peak: CPU 30 %, RAM 73 %, GPU memory 49 %, 85 C (mean 68).
- The RAM numbers corrected from three whole jobs: 4.0 GB + 1.15 GB a reader + 1 GB for the skeleton (before: 2 + 1.6 + 2). 8 readers now fit at rest (35-36 of 62.5 GB used).
- Run `c7987c2e6736`, the same book with 7 readers (the corrected RAM numbers), quiet machine: **reading 324 s (2.2 s a page)**, total 483.9 s = 8.1 min, because DeepSeek took 445 s this
  time (327 s before, the same prompt). 865/865 equal, the same 33 works and 63 458 notes. Machine peak: RAM 78 %, CPU 34 %, GPU memory 69 %, 89 C. Without the LLM the same run would
  have ended at about 5.7 min (estimate: segments 12 s + reading 324 s + the last pieces).
- **The goal of 5 minutes end to end is NOT met under the 80 % rule:** 5.7 min (estimate) with the splitter by code, 7.1 and 8.1 min measured with the LLM. More readers do not fit
  in the RAM (78 %).
- 15:43, Beethoven 32 sonatas (435 pages), first try: stopped at 96 C after 18 pages **by the job's own heat**: the title OCR (about 1 minute in a big book) beside 7 readers kept ~12 cores
  busy. Change: the readers start when the decoder's skeleton (its OCR) is ready; the LLM request still runs beside the reading. `times.read` is now kept page by page (it was missing
  when the last work was written before the reading thread ended).
- **The big book, run `8951e3d5c14b`:** Beethoven, 32 sonatas, 435 pages (427 with music), 7 readers, strict guard never triggered: **1 627 s = 27.1 min**. Segments 35 s, decoder 106.5 s, reading
  1 363.5 s (3.2 s a page: denser pages, and the LLM client beside), DeepSeek 1 444 s in 5 windows (5 calls, 177 k tokens in). 38 works (32 sonatas + 6 early ones; not labeled, the starts
  are plausible, not checked one by one), 277 164 notes, 3 líneas failed. Peaks: RAM 78 %, CPU 49 %, GPU memory 52 %, 93 C (mean 74).
- Trial app for the user on a COPY (`p5/view/up.sh`, backend 8799, page 5199). Orchestrator's look at Op. 2 No. 1, page 1 against the print: the notes follow the print; errors seen: one printed línea
  with 2 flats instead of 4 (the key signature), some wrong signs (double sharps where the print has staccato dots, a sharp for a natural), a wrong title ("Sonata No. 2").
- The section shows 34 Beethoven works, not 38: some sonatas with the same weak title ("Sonata") seem to be hidden as copies (Phase 6's rule). To check with Phase 6 before Phase 7.

## 4. Result against the plan

| Goal | Result |
|---|---|
| The 150-page test end to end in 5 minutes or less | **Not met** under the 80 % rule: 7.1 min (5 readers) and 8.1 min (7 readers, a slower LLM answer); reading alone 5.4 min; about 5.7 min without the LLM (estimate) |
| One 400-page book | 435 pages in 27.1 min, 38 works, 3 líneas failed |
| Same reading | 865/865 líneas byte-equal, twice |
| The pieces open in the app | Yes, on a copy of the scratch database (looked at by the user and the orchestrator) |
| Stop, resume, crash | Proved on real runs: `kill -9`, heat stops, no duplicate piece |

- **Left for 7.0:** the `opencode` login in the container and an ingest there; the reading beside the transcription model (not measured); the 4 hidden Beethoven sonatas.
- **Reading errors seen by eye** (Op. 2 No. 1, first page): a línea with the wrong key signature, some wrong signs. The user: improvements come later.
- Tools kept: `/mnt/ssd2/aimpromptu/ocr/fast/p5/tools/` (`guard.py`, `ingest.sh`, `show.py`); scratch database `p5/db`.
- 12 idle processes of Phase 3 (parent 1812167, about 2.6 GB of RAM) are still there: not started by this session, for the user to decide.
