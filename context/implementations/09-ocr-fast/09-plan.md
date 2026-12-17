# 09. OCR fast: implementation plan

The PDF reader of implementation 08 (scene-9) reads a page in about 30 s on the GPU. This plan makes it read a page in 2 to 3 s at most
(a 150-page PDF in 5 minutes or less), splits big PDFs into their works with a text OCR, and fills a first classical music section of the
app, composer by composer and genre by genre. The task is in [`09-prompt.md`](09-prompt.md).

Branch: `feat/ocr-fast`

## 0. Status

| Phase | Title | Model | Status |
|---|---|---|---|
| 1 | Measure: the speed bench and the accuracy gate | Opus 5.5 (orchestrator) | done |
| 2 | Free speed: the same readings, faster | Opus 5.5 (orchestrator) | done |
| 3 | The work skeleton: where each work starts and ends, and its title | Opus 5.5 (orchestrator) | done |
| 4 | Cheaper networks: small losses for big gains | Opus 5.5 (orchestrator) | skipped (user, 2026-12-14) |
| 5 | The ingestion pipeline: many PDFs, the whole machine | Opus 5.5 (orchestrator) | done (5-minute target not met under the 80 % rule) |
| 6 | The classical music section in the app | Opus 5.5 (orchestrator) | done |
| 6b | The section, second round: one standard for titles, the opening notes of each work | Opus 5.5 (orchestrator) | done |
| 7 | The readings that exist go into the app, documentation and merge | Opus 5.5 (orchestrator) | done (2026-12-17, merged into `master`) |

Order: 1, then 2 + 3, then 5 + 6, then 6b, then 7. Phase 3 needs only Phase 1's page set, so it runs beside Phase 2. Phase 4 is skipped (section 3).

## 1. How this plan works

- One phase, one AI session: an **orchestrator** (Opus 5.5) that runs the phase with subagents in the same session. Read this plan, the
  checklist and the **Read first** list of your phase. Read nothing else until a task needs it. Do only the tasks of your phase.
- Every orchestrator follows these guidelines of `context/guidelines/`:
  - [`guideline-communication-style.md`](../../guidelines/guideline-communication-style.md): every message to the user (in Spanish;
    technical terms stay in English; each report opens with 1 or 2 sentences of context).
  - [`guideline-my-ai-subscriptions.md`](../../guidelines/guideline-my-ai-subscriptions.md): which model runs where, and on which bill.
  - [`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md): the orchestrator does not do the tasks itself; it writes
    briefs, checks the reports and talks to the user.
  - [`guideline-parallel-agents.md`](../../guidelines/guideline-parallel-agents.md): the orchestrator starts its subagents inside its own
    session (section 2.3 of this plan overrides its old rules on Cursor and `codex`).
  - [`guideline-implementation-plans.md`](../../guidelines/guideline-implementation-plans.md): one plan; each phase is one session where
    the orchestrator starts several parallel agents, or DeepSeek coding agents through the OpenCode subscription (cheaper).
- Work only in the branch `feat/ocr-fast`. Check it before you start. Never create a branch for a phase. At the end of your phase,
  commit only the files of your phase. Push or merge only when the user asks.
- If a phase that yours depends on is not fully ticked, stop and tell the user.
- Tick a box in `09-checklist.md` only when the task is verified. If the result changed the plan, add one line under the box.
- Write `09-implementation-phase-X.md` while you work. Only AI agents read it.
- If the plan is wrong, edit your phase or a later phase, and add a row to the change log. Do not edit a phase that is done: add a new
  phase. Never edit `09-prompt.md`.
- Ask the user only for a decision that is the user's, or an action only a person can do. Do everything else yourself (the user, 2026-12-13:
  fewer reviews; decide alone and move forward).
- When other sessions run at the same time, read a shared file again just before you edit it, and edit only the rows of your phase.
- At the start, set your phase to "in progress" in the status table. At the end: notes, checklist, status table, final message
  (SUMMARY, and only when they have content CRITICAL ISSUES, DECISIONS TAKEN, DECISIONS NEEDED, HUMAN INTERVENTION, HAND OFF as one
  line). Hand off only a phase that is not started and whose dependencies are done.

## 2. Rules for every phase

### 2.1 Words and measures

- **Page time**: the wall time of reading a set of pages divided by the number of pages, from the PDF to the annotations of every línea
  (the second pass and the writing of the piece are not inside; they are measured apart). **Warm**: the models are already loaded (a
  long-lived worker); **cold**: the load is inside. The goal is the warm page time, but the cold one is always reported too.
- **The speed bench**: the fixed set of pages that Phase 1 chooses (`09-speed-bench.json`): about 40 pages from at least 8 prints and
  every composer, dense and light pages, with Op. 2 p9-11, Nocturne Op. 9/2 p1-2 and Schubert Impromptus p6-7. Every speed number of
  this plan is on it, with the device, the number of workers and the cores.
- **The 150-page test**: one real PDF of about 150 pages (Phase 1 chooses it), read whole; the goal of the plan is 5 minutes or less.
- **The accuracy gate**: the full chain run from the PDF on the 08 benchmark sets gval, pdev and gtrain (08
  `08-implementation-phase-3B.4.md` section 9.3), scored with the format 4.1 rules of 08 gate G7. Scene-9 today: critical rows gval 20,
  gtrain 140, pdev 22; notas gval 0.9953, gtrain 0.9919, pdev 0.9944.
- **Same reading**: on the gate's crops and on the speed bench, every línea's annotation is equal to scene-9's (or its notes are equal
  when only float noise moves a box). Phase 2 must keep the same reading.
- **Small loss** (Phase 4 may accept it): critical rows at most +10 % on each set (gval at most 22, pdev at most 24, gtrain at most 154),
  notas at most 0.002 lower, and no new kind of critical error that did not exist before (for example a whole grupo lost). Anything
  above needs the user's decision, with the numbers and the speed it buys.

### 2.2 The machine

- **Heat.** The i9 reaches 100 C fast. CPU jobs on cores 16-31 by default; a phase may try more cores and more threads, but it watches
  the temperature (`sensors`) and stops a test above 95 C. Keep the machine below about 90 C in long runs.
- **The GPU is shared.** Claim it with the `kb-compute` MCP tools (project `aimpromptu`) before any GPU measurement, and release it at the
  end, also on failure. Before a claim, look at `nvidia-smi`: when another project's process holds the GPU (for example
  `muscriptor_remote.py`), ask the user before you use it. The app's backend holds about 11 GB when it runs.
- **The app may be running.** Before a change in `aitu-backend/src/`, look at the processes: both services reload on a change of `src/`,
  and a reload kills a running AI job. Never act on a real library piece: use pieces whose title starts with "09 trial".
- **Host scripts load `.env`** (else they open an empty database).

### 2.3 Models and subscriptions

| Role | Model | Where |
|---|---|---|
| Orchestrator of a phase | Opus 5.5 | the Claude Code session |
| Point opinions, hard efficiency design (quantization, serving, kernels) | GPT-6.2 Astra high | `codex exec -m gpt-6.2-astra`, one prompt and one output file each |
| Deep opinion when the user agrees to start it | GPT-6.3 Astra | the ChatGPT app only (Codex refuses it with a ChatGPT account): the orchestrator writes the prompt file, the user pastes it and saves the answer |
| Efficiency code with a clear goal (export, batching, a faster decoder) | GPT-6.2 Sol, or Sonnet 5.5 | `codex exec -m gpt-6.2-sol`; Claude subagent |
| Mechanical code, many small files, docs | DeepSeek V4.1 Flash | OpenCode Go: `opencode run --model opencode-go/deepseek-v4.1-flash` |
| Fixed steps, runs, listings | Haiku 5.5 | Claude subagent |
| Reading many pages of text, summaries | DeepSeek V4.1 Flash, Haiku 5.5 | as above |

- Never a wide Opus fan-out: at most one Opus subagent at a time. Ask the user before more than about 6 subagents at once, of any model.
- `codex exec` is allowed in this plan (the user, 2026-12-14). Never with API billing. Run it read-only (`-s read-only`) for opinions; a
  coding run writes only the files of its brief.
- LLM calls inside a pipeline (for example a vision model that reads a title) are counted: a few dozen in a phase, cases chosen by code.

### 2.4 What is never done

- No change of the reading in Phase 2. No accuracy loss above section 2.1's "small loss" without the user's decision.
- The lab stays the source: a change of a detector or of the chain is made in the lab and copied to the app with
  `aitu-backend/ocr/lab/export_app.py`; the copy tests must pass (`tests/test_pdf_piece_networks.py`, `tests/test_pdf_piece_reading.py`).
  New run-time code that is not the lab's (the worker pool, the skeleton, the catalog) lives in `aitu-backend/src/aitu_backend/`.
- A title or a work name is only what is printed in the PDF or written in its file name. Nothing is invented; a catalog entry that is
  not printed (for example a genre folder chosen from the title) is marked as derived.

## 3. Decisions of the user

| Date | Decision | Reason |
|---|---|---|
| 2026-12-14 | A page in 2-3 s at most; a 150-page PDF in 5 minutes or less | The user's goal for a library of thousands of pages |
| 2026-12-14 | Small accuracy losses are acceptable when they are few and not critical, for a dramatic gain | The user |
| 2026-12-14 | GPT Astra may be consulted, and may do efficiency tasks | The user |
| 2026-12-14 | Big PDFs are split into works by text signals and the file name; each work becomes a piece with its printed title | The user: to give the works to several workers, and to catalog them |
| 2026-12-14 | A classical music section: composer, then genre folders (Mazurkas, Polonaises, Nocturnes, Waltzes, Concertos, Variations...), then the works | The user |
| 2026-12-14 | Every phase is one orchestrator session with parallel subagents, or DeepSeek coding agents through OpenCode | The user: cheaper |
| 2026-12-14 | Phase 4 is skipped: no cheaper networks, no accuracy loss | The app always runs on this machine with its GPU, where Phase 2 already meets the goal with the same reading; the CPU path does not matter. Phase 4 can be taken up again if a machine without a GPU is ever needed |
| 2026-12-15 | A set of short pieces numbered only with Roman numerals (Schubert's "36 Walzer D 365" I-XXXVI) is one work, its pieces are parts (markers); a piece with its own Arabic number (Op. 28 No. 4) stays a work | The user, after the blind test of 3.8 (66 of 72 misses were such dances) |
| 2026-12-16 | The whole computer (CPU, RAM, GPU memory, everybody's programs) stays at 80 % or less; if it is already there, nothing is launched | The user could not work for 2 hours: 20 % is always the user's |
| 2026-12-16 | The titles of one folder follow one standard (never "Trois Nocturnes" beside "Nocturne", nor "Etudes" beside "Etude"); an agent reviews each folder. Each work shows its first right-hand notes beside its title and can play them | The user, after looking at the section: the name alone is not always enough to choose a work |
| 2026-12-16 | The section lists works, not scans: a work found in several books is shown once, no two titles of a composer sound the same, titles never depend on the book, each folder goes by opus and then number | The user, after seeing "Fantaisie Op. 49" twice |
| 2026-12-16 | Phase 7 is short: only the books already read (Beethoven's sonatas, Schubert's Klavierstücke I, 6 pieces of Chopin) go into the app, with no new reading. Reading all of Chopin is pending for later | The user: the phase must be quick |

## 4. Phase 1: Measure: the speed bench and the accuracy gate

**Model:** Opus 5.5 orchestrator; subagents Sonnet 5.5 (tools), Haiku 5.5 (runs), GPT-6.2 Astra (one review). **Depends on:** none.
**Can run at the same time as:** none.

**Why.** Every later phase needs the same two rulers: where the 30 s of a page go, and whether a change keeps the reading. Astra's first
advice (`09-astra-consultation-1.md`): measure before changing anything, and measure one page's latency apart from a whole book's
throughput.

**Read first:** `09-prompt.md` section 2; `09-astra-consultation-1.md`; `documentation/services/backend/pdf-reader.md`;
`aitu-backend/src/aitu_backend/ocr/reader.py`, `ocr/granular/scene9/linea.py`, `ocr/granular/scene/scene.py`;
`aitu-backend/ocr/lab/granular/scene/{run.py,speed_compare.py,README.md}`; 08 `08-implementation-phase-3B.4.md` section 9.3 (the scene-9
numbers and the `run8` command).

**Tasks:**
- **1.1** The speed bench (`09-speed-bench.json`, section 2.1) and the 150-page test PDF, chosen by code across prints and composers
  (subagent: Sonnet 5.5).
- **1.2** The profiler: one command that reads a set of pages and writes, per page and per línea, the time of rendering and
  segmentation, each detector's GPU forward (CUDA events), the device-to-host copies, the CPU decoding, each staff re-read, each fix of
  scenes 6 to 9, the text reader, the second pass, and the writing of the piece; plus batch shapes, zoom tiles, peak GPU memory and GPU
  idle time. Warm and cold. (parallel with 1.3; subagent: Sonnet 5.5)
- **1.3** The accuracy gate: one command that runs the full chain from the PDF on gval, pdev and gtrain and gives critical rows, notas and
  the crops better or worse, against scene-9. **Prove the ruler first:** today's chain must give exactly section 2.1's numbers.
  (parallel with 1.2; subagent: Sonnet 5.5)
- **1.4** The baseline: the profile of the speed bench on the GPU (1 worker) and on the CPU (cores 16-31), and the 150-page test on the
  GPU, with the GPU's other users written down (subagent: Haiku 5.5 runs; the orchestrator reads the summary).
- **1.5** Astra's review of the profile: GPT-6.2 Astra high reads the baseline summary and ranks the work of Phases 2 and 4 with expected
  gains; the orchestrator writes the ranked list into the notes and edits Phases 2 and 4 when the numbers say so.

**Done when:** `09-speed-bench.json`, the profiler and the gate exist with their tests; the gate reproduces scene-9's numbers; the
baseline table (page time per stage, GPU and CPU, warm and cold; the 150-page time) is in `09-implementation-phase-1.md`.

## 5. Phase 2: Free speed: the same readings, faster

**Model:** Opus 5.5 orchestrator; subagents GPT-6.2 Sol or Sonnet 5.5 (code), DeepSeek V4.1 Flash (mechanical code), Haiku 5.5 (runs).
**Depends on:** 1. **Can run at the same time as:** 3.

**Why.** Much of the time is waiting, not computing: the GPU waits for the CPU's decoding, the ensembles copy each member's maps to the
CPU, a línea is read again when a staff is extended, and the app reads líneas one after another in a new process. None of this needs a
change of the reading.

**Read first:** `09-implementation-phase-1.md` (the profile and Astra's ranking); the files named there; `aitu-backend/ocr/lab/export_app.py`;
`aitu-backend/src/aitu_backend/pdf_piece/{reading,worker,piece}.py`.

**Tasks (in the order of the profile of Phase 1; each one measured on the speed bench and checked "same reading" before the next):**
- **2.1** A long-lived reader worker that keeps the models loaded, with several líneas and pages in flight and CPU helpers for the decoding
  on cores 16-31 (the lab runner's asynchronous decoders, adapted to scene-9); the reading order restored before the second pass. First two
  full chains x 4 threads (cheap), then one GPU owner + 4-6 single-thread CPU helpers; queues bounded by bytes. **No línea lost by out of
  memory:** the 4 GB GPU cap of `Scene` (and of the zoom loader) made 3 of ~970 measured líneas fail; the worker gets a measured larger cap or a
  retry at a larger cap (this changes only the líneas that fail today).
- **2.4** `grupos.decode` compiled (Numba or Cython on array loops, no fast math): 37 % of the page time today. First replay saved maps and
  compare the intermediate candidates; keep the traversal order, ties, rounding and thresholds. Then the next CPU decoders by the profile
  (puntillos, `pentagramas.find_all`, adornos, octavas), sampled inside before compiling.
- **2.2** The grupos ensemble averaged on the GPU in the same member order and FP32 sum, copied once (151 GB of copies on the bench today);
  the same detector batched across líneas only when the reading stays byte-equal.
- **2.3** No repeated work: the scene7 zoom keeps the native-scale grupos read of a tile across its scales; the staff re-read reuses the
  image maps when only the staffs change; the JSON round trips replaced by objects in memory (the same values).
- **2.5** On the GPU: CUDA graphs on fixed shapes first (no new kernels), then `channels_last` / `torch.compile`, kept only when the reading
  stays byte-equal. (AltNet of the signs on the GPU changes floats: it goes to Phase 4 unless it is byte-equal.)
- **2.6** Several workers: the best mix of GPU processes and CPU workers for a whole book, within the heat limit (section 2.2; at most ~12
  busy cores: 2 processes x 4 threads plus a GPU run already reached 96 C).
- **2.7** The changes made in the lab and copied to the app with `export_app.py`; the copy tests and the backend suite pass.

Parallel: 2.1 and 2.4 at the same time (different files); 2.2 and 2.3 after 2.1. Each code task: one subagent; its first result is
checked by the orchestrator with the gate (`python -m lab.fast.gate`, stored segments; `gate same` on the speed bench annotations of
`python -m lab.fast.profile`).

**Done when:** same reading on the gate and on the speed bench; the warm page time, the cold one and the 150-page time are measured and
written, with the gain per task. Expected (Astra, from the profile): 2-3 s a page sustained on a book, 5 to 7.5 minutes for the 150-page test
(today 19.3 s a page, 49.3 minutes).

## 6. Phase 3: The work skeleton: where each work starts and ends, and its title

**Model:** Opus 5.5 orchestrator; subagents Sonnet 5.5 (code, labels), Haiku 5.5 (runs), DeepSeek V4.1 Flash (bulk), GPT-6.2 Astra
(one review). **Depends on:** 1 (the page set). **Can run at the same time as:** 2, 4.

**Why.** A big PDF (collected works, up to 463 pages) must become one piece per work, with its printed title, so that the works go to
different workers and can be filed by composer and genre.

**Read first:** `09-prompt.md`; `09-astra-consultation-1.md` section B; `aitu-backend/src/aitu_backend/ocr/core/segment/` (the segmenter:
staffs, líneas, the final and double bars); `aitu-backend/src/aitu_backend/pdf_piece/piece.py` (`ingest`, the title today = the file name).

**Tasks:**
- **3.1** The truth: 15 to 20 complete books across editions (single works, collections, concertos, a new work starting in the middle of
  a page), plus the Chopin files that hold one work each (their file names are a free truth). For each work: its first and last
  `(page, línea)` and the printed heading. Labeled from contact sheets by Sonnet 5.5 subagents (two readers, a judge on disagreement), then
  checked by code (spans that do not overlap, every page covered). Whole books are kept apart for the test.
- **3.2** The signals, by code from the segmenter: the final double bar, a short last línea, a large blank gap, a page with no staffs, the
  space above the first línea of a page; the text boxes in those places only (not over the music).
- **3.3** The text OCR, compared on the headings of 3.1 (parallel; subagents Sonnet 5.5): PaddleOCR PP-OCRv5 mobile, Tesseract (the cheap
  baseline), docTR; a small vision model (Florence-2 or Qwen2.5-VL-3B) only for ambiguous crops, and only fields with visible evidence.
  Measure exact opus/number and title match, and the time per page.
- **3.4** The splitter: strong evidence (a heading above the next línea together with a final bar or a gap before it) and weak evidence
  (tempo words, Roman numerals, variation titles, repeats); running heads, page numbers, publisher lines and contents pages ignored.
  Movements and variations stay children of their work. The file name is a hint (`nocturne_op32_no2.pdf`).
- **3.5** The skeleton file per PDF (shape in section 2 of the notes, written once): works with their span, printed fields, evidence boxes,
  confidence, and the derived fields kept apart (composer from the folder, genre from the title or the folder, marked derived).
- **3.6** Measured on the held-out books: boundary precision and recall, false splits per book, missed works, title exact match, share
  sent to review. GPT-6.2 Astra high reviews the errors once.
- **3.7** (added 2026-12-15 after 3.6: held-out P 0.79 / R 0.74, dev overfit by hand rules; `09-astra-consultation-3.md`) Second
  round, general fixes only, the 16 labeled books are all dev now: the label beside the staff ("Var. N", a piece number) read and used in the
  split decision; a whole-book decoder (the open work or collection, numbering at each level, later headings resolve earlier ones) in place
  of the two independent regressions and the hand guard; the printed table of contents as optional evidence; field fixes (leading number,
  title and date apart; "0p.", "Ne" in context); the reader-reuse difference checked.
- **3.8** A fresh blind test: 5 new books chosen by code before any prediction is seen (mixed anthologies, a variation set, sonatas, a simple
  collection; no sister volume of a labeled book), labeled by two readers and a judge under the same rules; code, weights and scoring
  frozen before the run; reported per book and pooled, with shortlist recall and end-to-end works (start and title both right).
- **3.9** (added 2026-12-15, the user's decision on sets) Rule 16 in the truth (sets of Roman-numeral pieces -> one work with parts) on
  all 21 books; the decoder retrained; general fixes seen in 3.8 (the title rule that picks the tempo line, the numeral kept in a
  title, a credit URL as title, a decorated cover read as music, a sonata movement after a final bar taken as a work, the group text);
  measured by LOBO on the 16 dev books and on the 5 books of 3.8, which are now SEEN (reported as such, not as blind).
- **3.10** (added 2026-12-15: the decoder plateaued at ~0.9 on unseen books; the errors need reading the context) Trial: one LLM call per
  book that reads the heading candidates in order (OCR text, side label, layout cues) and returns the works, parts and fields as
  references to OCR lines (evidence kept, nothing invented); a fixed prompt, no tuning on the labeled books; DeepSeek V4.1 Flash and Haiku 5.5
  compared, at most ~60 calls (raised to 72: 9 DeepSeek runs had used tools and are repeated without them); scored on the 21 books against the decoder; kept as the splitter only if it clearly wins (cost per book
  and an offline fallback to the decoder written down).
- **3.11** (added 2026-12-15: the trial won) The LLM structure reader in `src/aitu_backend/skeleton/`: one DeepSeek request per book through
  OpenCode with every tool off, opus and key from the parsers, the decoder's skeleton first and as the fallback, a review flag where
  both disagree.

**Done when:** on the held-out books, boundary recall and precision are 0.95 or more and every printed field saved has its evidence; the
skeleton of a 400-page book takes under a minute; the numbers are in `09-implementation-phase-3.md`.

## 7. Phase 4: Cheaper networks: small losses for big gains

**Model:** Opus 5.5 orchestrator; GPT-6.2 Astra high (design of each trial); GPT-6.2 Sol or Sonnet 5.5 (code, training); Haiku 5.5 (runs).
**Depends on:** 2 (the free speed is in, so the gains here are measured on the real remaining cost). **Can run at the same time as:** 3.

**Why.** If, after Phase 2, the networks themselves still take more than the 2 s a page, they must cost less: fewer nets, fewer passes,
lower precision. Each trial is accepted only inside section 2.1's "small loss".

**After Phase 2 (2026-12-14):** the GPU goal is met with the same reading on a free card (speed bench 2.18 s a page, the 150-page test 4.98
min, 8 workers). What is left for this phase: the CPU path (~150 s a page, the networks are ~89 % of it) and a GPU shared with the backend's
transcription model (~5 workers fit, ~3 s a page estimated).

**Skipped (user, 2026-12-14):** everything runs on this machine with its GPU, so the phase is not run (section 3). Its tasks stay here
in case a machine without a GPU is ever needed.

**Read first:** `09-implementation-phase-1.md` and `09-implementation-phase-2.md`; `09-astra-consultation-1.md` section A rows 4-6 and `09-astra-consultation-2.md` (Phase 4 ranked); the
detector folders the profile names (`aitu-backend/ocr/lab/granular/det/<name>/`); the training data of 08 under
`/mnt/ssd2/aimpromptu/ocr/granular/`.

**Tasks (one row of the notes per trial: gain in page time, gate numbers, kept or not):**
- **4.1** Selective zoom first (the biggest lossy gain by the profile): a trigger for the full-línea enlarged grupos read (25 % of the page
  time today) and fewer scene7 adorno-zoom scales; then the other fixes measured one by one (time and the errors each one removes), the
  expensive re-reads only where their own signals ask (candidate regions, small heads, uncertain staffs); AltNet of the signs on the GPU.
- **4.2** The ensembles: the best single member at both scales; if it loses, a student distilled from the three-member teacher (grupos,
  then silencios, otros, figuras). The second grupos scale only on the tiles that need it.
- **4.3** Lower precision: INT8 (static, calibrated) and ONNX Runtime **for the CPU path** first (the networks are 86 % of a CPU línea); FP16
  against BF16 on the GPU only if the GPU becomes the bottleneck (all GPU forwards are ~1 s a page today).
- **4.4** Serving: one hot detector exported to ONNX Runtime CUDA with I/O binding; TensorRT only if its build matches CUDA 13 here.
- **4.5** Resolution: fewer pixels per staff space only as the last trial (it threatens dots, accidentals and small notes).
- **4.6** The kept trials together, checked once more on the gate; new weights in a new folder (`<AITU_OMR_MODELS>/ocr09/`) with their
  fingerprints; the lab copied to the app.

**Done when:** the warm page time on the GPU is 2 s or less on the speed bench (or the notes show why not, with the best number reached
and its cost in errors), and the gate is inside "small loss". **Noise floor** (Phase 1): a 0.1 % change of the línea's scale alone moves gval
from 20 to 24 critical rows (2 crops better, 4 worse); a trial's loss is judged against this noise, measured on all three sets in
`09-implementation-phase-1.md`.

## 8. Phase 5: The ingestion pipeline: many PDFs, the whole machine

**Model:** Opus 5.5 orchestrator; subagents Sonnet 5.5 or GPT-6.2 Sol (code), DeepSeek V4.1 Flash (tests, docs), Haiku 5.5 (runs).
**Depends on:** 2, 3. **Can run at the same time as:** 6.

**Why.** A library of thousands of pages needs a queue: a PDF becomes its works (Phase 3), the works go to the readers (Phase 2),
and each work becomes a piece, while the machine stays cool and the GPU is shared.

**Read first:** `09-implementation-phase-2.md`, `-3.md`; `aitu-backend/src/aitu_backend/pdf_piece/`;
`aitu-backend/src/aitu_backend/transcription/jobs.py` (the GPU queue); `context/backend/pdf-reader.md`.

**Tasks:**
- **5.1** The ingest job: a PDF -> skeleton -> one reading per work on the shared reader workers -> one piece per work (notes, printed
  sheet, sound), with its printed title; for the master user; a stop, a resume after a crash, and a report of failed líneas per work.
- **5.2** The load test: the best number of GPU workers and CPU workers, pages in flight and threads; temperature and GPU memory logged;
  the settings written as defaults (with the KB paused and with another GPU user present). Phase 4 is skipped, so the shared GPU is
  handled here without loss: with the backend's transcription model loaded (11 GB) about 5 workers fit (~3 s a page); measure it, and
  read big jobs when that model is not loaded where possible.
- **5.3** The 150-page test end to end (skeleton + reading + writing) in 5 minutes or less; then one 400-page book.
- **5.4** Tests: a small drawn PDF with two works and a known split goes through the ingest job; the existing PDF piece tests pass.
- **5.5** (from Phase 3) The text OCR in the app: the skeleton reads one Tesseract strip a línea (`skeleton/text.py`). Add to the
  backend Dockerfile's apt line `tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-fra tesseract-ocr-ita tesseract-ocr-pol`
  and to `pyproject.toml` `"tesserocr>=2.13"` (+ `uv lock`); rebuild the image; `tests/test_skeleton_text.py` must run, not skip.
  The skeleton shares the reading's segmentation (Phase 3 measured 43.5 s for 463 pages with 8 workers without a cache, 22 s with it;
  a denser book of 435 pages took 91 s; more than 8 processes overheat the CPU).
- **5.6** (from Phase 3) The LLM structure reader in the app: `opencode` in the backend image and its login (the user's OpenCode
  subscription, never an API key; ask the user for the login). The app shows the decoder's skeleton first and refines it in the background
  (`refine_skeleton`, 3-7 min a big book, one request); a failure keeps the decoder's. Create the pieces after the refinement. The first
  new book is the blind check of the reader: look at its starts.

**Done when:** the 150-page test runs in 5 minutes or less end to end on the GPU, the pieces open in the app, and the load settings and
the temperature log are in the notes.

## 9. Phase 6: The classical music section in the app

**Model:** Opus 5.5 orchestrator; subagents Sonnet 5.5 (backend and frontend code), Haiku 5.5 (study, runs). **Depends on:** 3 (the
skeleton fields). **Can run at the same time as:** 5.

**Why.** The ingested works need a home: a section of classical music with composers, their genre folders and their works.

**Read first:** `context/frontend/folders-and-metadata.md`; `aitu-backend/src/aitu_backend/library/{public,catalogue,genres,folders,public_import}.py`;
`context/guidelines/guideline-minimal-ui.md`; `09-implementation-phase-3.md` (the skeleton fields).

**Tasks:**
- **6.1** Study (subagent: Haiku 5.5, read only): how the Public Library stores artists, songs, folders and genres today, and what a work of
  a PDF needs that it lacks (opus, number, key, the source PDF and its pages).
- **6.2** The catalog: composer -> genre folder (Mazurkas, Polonaises, Nocturnes, Waltzes, Concertos, Variations, Sonatas, Études,
  Préludes, Impromptus, other) -> works, built from the skeleton; the genre comes from the printed title, then the file name, then the
  corpus folder, and is marked derived when it is not printed.
- **6.3** The page: the section in the app, following the minimal UI guideline; a work opens its piece.
- **6.4** Tried on "09 trial" items only; the frontend build, lint and the browser check pass.

**Done when:** a trial composer with two genres and four works shows as a tree in the app, opens each piece, and the tests pass.

## 9b. Phase 6b: The section, second round

**Model:** Opus 5.5 orchestrator; subagents Sonnet 5.5 (code); DeepSeek V4.1 Flash (the title agent, one request per composer). **Depends on:** 6.
**Can run at the same time as:** 5.

**Why.** The user looked at the section (2026-12-16): in one folder "Trois Nocturnes Op. 9 No. 1" sits beside "Nocturne Op. 9 No. 2", and a
name alone does not say which work it is.

**Read first:** `09-implementation-phase-6.md` sections 3 and 8.

**Tasks:**
- **6b.1** One standard for the titles of a folder: by code when a work is filed, then an agent that reviews each folder.
- **6b.2** The opening of each work (the first notes of the right hand) drawn small beside its title, and a button that plays it.
- **6b.3** The tree further to the left, with less indentation, so that the opening has room.
- **6b.4** Trial works with real music (Chopin's nocturnes and études) in the trial app; the user looks at it there.

**Done when:** every title of a folder follows one standard, a work with music shows and plays its opening, and the checks pass.

## 10. Phase 7: The readings that exist go into the app, documentation and merge

**Model:** Opus 5.5 orchestrator, alone or with one Sonnet 5.5 subagent for the docs. **Depends on:** 5, 6, 6b.

**Why.** The user wants a short phase (2026-12-16): no new reading. Only what is already read goes into the real library; the rest waits (section 10b).

**Read first:** `09-implementation-phase-5.md` sections 2 and 4, `09-implementation-phase-6.md` sections 8.3 and 9.

**What exists** (`/mnt/ssd2/aimpromptu/ocr/fast/p5/db`, in its jobs folder `pdf-ingest/`; never delete it): three finished jobs, about 590 pages.

| Job | Book | Works |
|---|---|---|
| `8951e3d5c14b` | `Beethoven/sonatas_32.pdf` (435 pages) | 38 |
| `912bbef0aa92` (or its twin `c7987c2e6736`) | `Schubert/Klavierstucke_i.pdf` (153 pages) | 33 |
| `3c297c3624b0` (or a twin) | `Chopin/archive/minor_works.pdf`, pages 30-42 | 6 |

**Tasks:**
- **7.1** Proved on a copy first: a copy of the real database, and of one folder of each book without its `works/` and `report.json`, with an empty title prefix; then
  `python -m aitu_backend.pdf_ingest resume <job>`. The pages are there, so nothing is read and the GPU is not used (a resume of the Chopin job took 19 s). Every
  piece opens, plays and has its opening; no title starts with "09 trial".
- **7.2** `python -m aitu_backend.library.ontology --apply` on the copy (a few DeepSeek requests, on the host, where `opencode` is logged in). `faults` is empty. Phase 5
  saw 34 of the 38 Beethoven sonatas, because weak titles ("Sonata") were taken as copies: count them again after the ontology, and look at the first line of
  music of each one that the print only numbers.
- **7.3** The same on the real library: the app stopped, a backup of `aitu.sqlite` first, then the migration to 0011, the three jobs, the ontology. Only new rows:
  the 82 projects of the user are the same before and after.
- **7.4** HUMAN INTERVENTION: the user looks at the section in the app.
- **7.5** Documentation, short: `documentation/services/backend/pdf-reader.md` (speed, workers, the ingest job), `endpoints.md`, `paths-and-data.md`,
  `context/07-database.md`, one page on Classical in `context/frontend/`, `context/implementations/README.md`, `context/00-index.md`; `scripts/docs/check-links.py` passes.
- **7.6** Merge into `master` only at the user's word.

**Done when:** the works of the three books are in the classical section of the real app, the user has looked at it, and the docs are in.

## 10b. Pending, not in this plan's phases (the user, 2026-12-16: "in the future, not now")

- **Chopin: done in the night of 2026-12-17.** 202 works read into the real library (201 one-work files and the Op. 2 variations of `archive/`), 207 shown with the 5 of
  Phase 7, 0 failed líneas; the files of `archive/` are the same prints as the one-work files. Second versions of a work (11 files) and works already there were not read. Queue, table of works and
  logs: `/mnt/ssd2/aimpromptu/ocr/fast/chopin/` (`queue.py`, `names/ontology_chopin.py`: titles from a table, no LLM; the key read in each sheet agrees with it). The job
  folders are kept. Backup before: `/mnt/ssd2/aimpromptu/backups/database-2026-12-17-before-chopin/`. A host script needs `AITU_DEVICE=cuda`, or it reads on the CPU.
  Two crashes of the reader fixed (`fix/small/size.py`: an orphan head on no staff; `fix/figuras/palos.py`: a head with no score).
- Then the other composers: 272 PDFs and 8,167 pages in all, about 9 to 10 hours (estimate).
- From Phase 5: the `opencode` login in the container and an ingest there (`docker compose run --rm --no-deps backend opencode auth login --standalone opencode`);
  a reading beside the loaded transcription model (11 GB: start the backend with `AITU_PRELOAD_ENGINE=none` for a big ingestion).
- Reading errors seen: notes far above the staff that are not in the print (Chopin Op. 10 No. 2, 4, 6, 8), a wrong key signature and signs (Beethoven Op. 2 No. 1).

## 11. Change log

| Date | Phase | Change |
|---|---|---|
| 2026-12-14 | plan | Written from `09-prompt.md` and the first Astra consultation (`09-astra-consultation-1.md`) |
| 2026-12-14 | 2, 4 | Phase 1's profile (GPU idle 95 %, `grupos.decode` 37 %) and Astra's second consultation (`09-astra-consultation-2.md`): Phase 2 reordered (workers and the compiled grupos decoder first, the 4 GB GPU cap fixed, AltNet on the GPU moved to Phase 4), its expected result written; Phase 4 starts with selective zoom, puts INT8/ONNX on the CPU path, and judges losses against the measured noise floor |
| 2026-12-14 | 2, 4 | Phase 2 done: the reader pool (8 workers), compiled decoders, the ensemble mean on the GPU and the reuse gave 2.18 s a page and the 150-page test in 4.98 min with the same reading; 2.5 measured and not done (CPU-bound); the pool moved to `src/aitu_backend/pdf_piece/pool.py`. Phase 4's GPU goal is met: a note added to its Why; its scope waits for the user |
| 2026-12-14 | 4, 5 | The user skipped Phase 4 (everything runs on this machine with its GPU): status skipped, decision in section 3; Phase 5 depends on 2 and 3, and handles the shared GPU in 5.2 |
| 2026-12-14 | 5 | Phase 3: task 5.5 added (Tesseract and `tesserocr` in the app image for the skeleton's text reader) |
| 2026-12-15 | 3 | Held-out 3.6 missed the target (P 0.79, R 0.74; dev 1.00 was overfit): tasks 3.7 (general fixes from Astra's review) and 3.8 (a fresh blind test of 5 books) added |
| 2026-12-15 | 3 | Blind 3.8: P 0.953 / R 0.757 (66 of 72 misses = Roman-numeral dances); the user decided a set is one work: task 3.9 added |
| 2026-12-15 | 3 | 3.9 (sets as one work): seen books 0.892/0.914, the decoder plateaus; task 3.10 added (one LLM call per book as the structure reader) |
| 2026-12-15 | 3, 5 | 3.10: the LLM reader wins (works 0.995/0.998 on 21 books, no tools); 3.11 added and done; Phase 3 done, its speed goal met only in part (46 s and 91 s for two books of more than 400 pages); task 5.6 added |
| 2026-12-16 | 6 | Phase 6 done: the catalog is its own table on top of normal projects (revision 0011), not folders nor public songs; added to the plan's scope: the rename of a whole composer or genre, and the "Check" mark on doubtful titles |
| 2026-12-16 | 6b | Phase 6b added after the user looked at the section: one standard for the titles of a folder (code, then an agent per folder), the opening notes of each work drawn and played in its row, less indentation |
| 2026-12-16 | 6b, 7 | 6b.1 became an ontology of works (`library/ontology.py`). Phase 7 runs it after the ingestion; its `faults` must be empty before the user looks |
| 2026-12-16 | 5, 7 | Phase 5 done and closed by the user: the ingest job (`pdf_ingest/`), the image, the load test. The user's rule: the whole machine at 80 % or less (`AITU_MACHINE_MAX_PERCENT`), which leaves 7-8 readers; the 5-minute target is not met (7.1-8.1 min with the LLM). Task 7.0 added with what is left |
| 2026-12-16 | 7 | Phase 7 cut to what is already read (the user); section 10b added with what stays pending, Chopin first |
| 2026-12-16 | 7 | 7.1 to 7.3 and 7.5 done. The answers of the ontology on the copy were stored and applied to the real library, instead of asking again; two rules added to `library/ontology.py` |
| 2026-12-17 | 10b | All of Chopin we hold read into the real library (the user, in the night) |
| 2026-12-17 | 7 | The user looked at the section and accepted it; 09 done, merged into `master`. Section 10b stays for later (the other composers) |
