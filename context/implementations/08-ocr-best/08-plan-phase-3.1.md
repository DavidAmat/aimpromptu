# 08. Phase 3.1: a critical second look at the truth, the metrics and the reader: implementation plan

The user is not happy with the numbers (prompt: [`08-phase3.1-prompt.md`](08-phase3.1-prompt.md)). Phase 3.1 finds why the reports show so much
red, makes the metrics count what matters, makes the ground truth trustworthy, and then makes the reader reach **notas of 0.99 or more** at a
lower cost. It **replaces the rest of Phase 4 (W4b)** and carries every learning of it (section 3). It ends with the final predictions of the
whole dataset, after the user's word; then only Phase 5 is left.

Branch: `feat/ocr-best`. Main plan: [`08-plan.md`](08-plan.md) (its sections 2.1 to 2.9 still apply, except where this file changes them).

## 0. Status

| Subphase | Title | Model | Status |
|---|---|---|---|
| 3.1.1 | The truth and the metrics | Opus 5.5 (orchestrator) | done |
| 3.1.2 | Research and the route to GPT-6.2 | Opus 5.5 (orchestrator) | done |
| 3.1.3 | An annotation the LLM reads well | Opus 5.5 (orchestrator) | in progress |
| 3.1.4 | Layer 1: every notehead, fast | Opus 5.5 (orchestrator) | done |
| 3.1.5 | The mixed reader: robust and cheap | Opus 5.5 (orchestrator) | not started |
| 3.1.6 | The final predictions and Phase 5's start | Opus 5.5 (orchestrator) | not started |

Order: 3.1.1 + 3.1.2, then 3.1.3 + 3.1.4, then 3.1.5, then 3.1.6. (3.1.4 may start as soon as 3.1.1 is done; 3.1.3 needs 3.1.1 and 3.1.2.)

## 1. How this plan works

- One subphase, one AI session. Read this plan, [`08-checklist.md`](08-checklist.md) (section "Phase 3.1") and the **Read first** list of your
  subphase. Read nothing else until a task needs it. Do only the tasks of your subphase.
- Each session is the **orchestrator of its subphase** ([`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md)): it splits
  the work, gives it to subagents or external workers with the model this plan names, checks their reports and **takes the decisions itself**.
  The user wants almost no questions (section 2.10).
- Work only in the branch `feat/ocr-best`. Check it before you start. Never create a branch. At the end, commit only the files of your
  subphase. Push or merge only when the user asks.
- If a subphase that yours depends on is not fully ticked, stop and tell the user.
- Tick a box in the checklist only when the task is verified. If the result changed the plan, add one line under the box.
- Write `08-implementation-subphase-3.1.X.md` while you work (X = 1 to 6). Only AI agents read it: technical, every number with its run name.
- If the plan is wrong, edit your subphase or a later one, and add a row to the change log (section 10). Do not edit a subphase that is done.
  Never edit `08-prompt.md` or `08-phase3.1-prompt.md`.
- Two subphases run at the same time: read a shared file (this plan, the checklist, `lab/experiments/log.md`, `08-handoffs.md`) again just
  before you edit it, and edit only your rows.
- At the start, set your subphase to "in progress" in section 0. At the end: notes, checklist, section 0, final message (section 2.10).
- When the subphase is done, read section 0 again. Hand off only a subphase that is not started and whose dependencies are done. If there is
  none, name the running subphase to wait for. Do not wait for the user to confirm.

## 2. Rules for every subphase

### 2.1 What we optimise, in this order

1. **Accuracy of what is played**: the right noteheads (pitch, pentagrama, printed sign, figure, nota de adorno or not). The user's goal:
   **accuracy (notas) of 0.99 or more** on val.
2. **Accuracy of the drawing**: grupos exact, sizes, stem sides, bar kinds.
3. **Cost**: tokens and calls per crop, then time per page, then GPU memory and CPU.

A change that lowers 1 to win 3 is dropped. Cost is measured on every run anyway (section 2.6).

### 2.2 The facts that start this phase (measured by the planner on 2026-12-07, val, 243 crops with a truth)

| Reader | accuracy | intra-muestra | notas | crops fully right | crops wrong only by fields that do not change the sound (grupo, size, stem, tie, bar kind) |
|---|---|---|---|---|---|
| baseline07 | 0.329 | 0.786 | 0.910 | | |
| e00c (07 cut by the segmenter, bar kinds) | 0.396 | 0.795 | 0.916 | 98 | 36 |
| mixed try 2 (GPT-6.2 Sol low, hints from e00c) | 0.624 | 0.907 | 0.965 | 151 | 28 |
| m3 (the same, Sol medium; dropped by the section rule) | 0.655 | 0.917 | 0.974 | | |

- **Cascade.** A head's `grupo` field is wrong when any unit of its grupo is wrong (`aitu_ocr/metrics/compare.py`). One wrong beam count turns a
  whole grupo red. In e00c, 445 of 5 231 truth heads are wrong **only** by `grupo`. In the subsection `fusas-y-semifusas` (15 samples, 29
  items each) baseline07 has notas 0.949 but intra-muestra 0.588 and accuracy 0.133: the heads are right, the red is the grupo cascade.
- **Strictness.** A sample is right only when every item is right. With the rough split of the table above, 179 of 243 crops (74 %) of try 2
  have no error that changes the sound, against 151 (62 %) strictly right.
- **The truth is not clean.** The Phase 4 audit of 11 doubtful truths found 6 wrong (5 fixed). The pilot of Phase 3: Opus 5.5 read 50 of 60
  crops fully right; the truths were made by two Sonnet 5.5 readings that agree, a Sonnet judge and the user's review of part of them. No
  number says how many val truths are wrong today. **A wrong truth caps every metric**, and every tuning round fits it.
- **The keep rule is noisy.** "No section down by more than 0.5 points" dropped m3 (+3.1 accuracy, +0.9 notas) for claves -1.0 on 60
  samples, and m5 for a section of 8 samples. With 243 crops, one crop moves a small section by several points.
- **Over-tuning on val.** Every round of Phase 4 was chosen on the same 243 val crops.

### 2.3 What Phase 4 (W4b) learnt, which this phase keeps

- **Layer 1** (programmatic OCR) today is e00c + e04 (size by head widths of the línea): 0.396 / 0.796 / 0.916. It still calls the 07 reader:
  45 to 95 s per page on the CPU. Networks trained here: HeadNet B1 (heads F1 0.968 on real val, 07: 0.959; reads normal runs as small) and
  DenseNet D2 (`/mnt/ssd2/aimpromptu/ocr/models/e05b/D2/last.pt`: heads F1 0.970, beam counts right on both sides 0.890, false tuplet digit in
  9 of 223 crops; its fingering class is not reliable). Synthetic crops transfer for heads; real labels come from the alignment e02 (785 of
  1 020 train crops, 14 919 heads).
- **Layer 2** (mixed reader, `lab/mixed/`): try 2 is the best kept reader. **65 % of its errors copy a wrong hint**; 35 % are its own, mostly
  extra heads (112 of 291). Hints help (+15 points of accuracy against no hints). Dense hints with D1's worse counts (m4) and a judge (m5) did
  not help. The model follows what it is shown, so a hint must be right or marked as unsure.
- **Dropped**: the `~` by an image rule (e00d: a slur that ends on a head looks like a tie).
- **Route**: Cursor is gone (spent, not renewed). Through Cursor, each call carried 62 000 to 73 000 cached input tokens of the agent's own
  context, for about 485 output tokens and 16 s.
- Plan tasks 4.4 to 4.8 move here: 4.4 (training data) and 4.7 (speed) to 3.1.4, 4.5 and 4.6 (the loop, the dataset grows) to 3.1.4 and 3.1.5,
  4.8 (the stop, test read once, the report) to 3.1.6.

### 2.4 Splits for this phase

- **dev**: 3.1.1 carves about 150 crops from train (whole page groups, stratified by section, hard sections first) into a `dev` split in a
  new file `dataset/samples/splits-3.1.csv` (`splits.csv` stays frozen). Every prompt, hint and threshold is tuned on dev.
- **val** decides: a candidate goes to val only after it wins on dev, at most one val run per candidate.
- **test** is read once, in 3.1.6, after the user's word. Networks train on train minus dev.

### 2.5 How a change is kept

3.1.1 writes the final rule in its notes; until then: a change is kept when, on val, (a) accuracy (notas) does not go down, (b) the
accuracy of section 2.7 goes up with a paired bootstrap on crops (95 % of 2 000 resamples above 0), and (c) no section of at least 30 samples
loses more than 2 points. Sections under 30 samples are reported, not used to drop. Every round is one line of `lab/experiments/log.md`:
hypothesis, change, metrics before and after, tokens and time per crop, kept or dropped.

### 2.6 Cost is always measured

Every LLM run writes, per call: input tokens (cached and not), output tokens, seconds, model and effort. Every layer 1 run writes seconds per
page on the GPU and on the CPU (cores 16-31, 4 to 6 threads) and the peak memory.

### 2.7 The metrics after 3.1.1

The three metrics keep their names (accuracy, accuracy (intra-muestra), accuracy (notas)). 3.1.1 adds a **severity** to every kind of
difference, and the three metrics count only the **critical** ones; the strict numbers stay in the notes and in `metrics.json`. The starting
proposal, which 3.1.1 checks on real diffs and then fixes:

| Severity | Kinds |
|---|---|
| critical (changes what is played) | a missing or extra notehead; a wrong place or pentagrama; a wrong printed sign; a wrong figure or puntillo (the duration); a nota de adorno read as a normal note or the reverse; a wrong clef, armadura or octava line; a wrong tuplet number when it changes the durations |
| minor (changes only the drawing) | beam counts and grupo members when every duration stays the same; stem side; `sm` against normal size; bar line kind; a `rest` column; the `~`; a column split or merged when the order of the notes does not change |

- **No cascade**: an error counts once, on the unit where it is, not on every head of its grupo.
- The diff drawing marks critical errors in red and minor ones in orange.
- All earlier runs are measured again with the new rule, so every number of this phase is comparable.

### 2.8 Models and routes

| Work | Model | Route |
|---|---|---|
| Orchestrator of each subphase | Opus 5.5 | Claude Code session |
| Hard code (a new module, training, a converter) | Sonnet 5.5 | Claude subagent |
| Fixed steps, runs, file checks | Haiku 5.5 | Claude subagent |
| Mechanical code, bulk reading of text | DeepSeek V4.1 Flash | OpenCode Go only (`opencode run`; check the model id and the Go billing with `opencode models` first). It does not see images. If Go is not connected, use Haiku |
| The mixed reader and LLM experiments on images | GPT-6.2 Sol (low first), GPT-6.1 Terra (cheaper try) | ChatGPT Pro subscription, `codex exec` (installed v0.174, login mode `chatgpt`, lists `gpt-6.2-sol` with image input). OpenCode only if the user connects ChatGPT there |
| Independent truth reader, point audits | Opus 5.5 (one at a time) and GPT-6.2 Astra high | Claude subagent; `codex exec` |

- The user's message of 2026-12-07 lifts the rule "no agent runs `codex`" of `guideline-parallel-agents.md` for this phase: agents run
  `codex exec` for GPT-6 models, one prompt and one output file each, never with API billing.
- Never a wide Opus fan-out (the user, 2026-11-30). At most one Opus subagent at a time.
- **Never Gemini Carbon** through OpenCode (Go subscription), for any task of any subphase (the user, 2026-12-08).

### 2.9 Usage and machine

- Before any run of more than 50 LLM calls, read the meter of that subscription (Codex: `codex` `/status` or the usage page; Claude: the
  usage page). **Stop and tell the user** when the ChatGPT weekly meter passes 80 % or the Claude weekly meter passes 85 %.
- Run a full val pass of the mixed reader at most once per kept candidate (section 2.4).
- Machine, GPU claims, CPU cores, `aitu-backend/src` untouched, no scan images in git: section 2.9 of the main plan.

### 2.10 Messages to the user

- In Spanish, in the communication style ([`guideline-communication-style.md`](../../guidelines/guideline-communication-style.md)). AI and
  data terms in English, music words in the user's Spanish.
- The user does not decide method, models or design. Ask only for: a cost above section 2.9, a real risk to data, or the final OK of 3.1.6.
- **The final message of each subphase** starts with one bullet per line of research, in this form (one or two short sentences each):
  "**<línea>:** qué intenta, cómo, el resultado (números de antes y después), si se queda, se descarta o abre una línea nueva." Then the usual
  sections (CRITICAL ISSUES, DECISIONS TAKEN, HAND OFF) only when they have content.

### 2.11 Files

| Owner | Files |
|---|---|
| 3.1.1 | `aitu_ocr/metrics/` (severity, no cascade), `lab/bench.py` and its report, `dataset/samples/ann/` (truth fixes), `dataset/samples/splits-3.1.csv`, `lab/truth_audit/` |
| 3.1.2 | `phase-3.1/research-*.md`, `lab/llm/` (the `codex exec` runner and its token log) |
| 3.1.3 | `lab/llmview/` (the LLM view and its converter), `lab/mixed/prompts/` |
| 3.1.4 | `lab/train/`, `lab/ocrs/layer1*.py`, `aitu_ocr/synth/`, `lab/synth/` |
| 3.1.5 | `lab/mixed/` (except `prompts/` of 3.1.3, which it may copy) |
| 3.1.6 | `runs/final-*`, the report, `08-handoffs.md` W5b |

Paths are under `aitu-backend/ocr/` unless they start with `phase-3.1/` (in this folder) or `runs/` (`/mnt/ssd2/aimpromptu/ocr/runs/`).

## 3. Decisions of the user

| Date | Decision | Reason |
|---|---|---|
| 2026-12-07 | Phase 3.1 replaces the rest of Phase 4 (W4b) and carries its learnings; after it, only Phase 5 is left | The user, message 2 of the prompt |
| 2026-12-07 | The metrics give room to errors that are not critical; what matters is judged by what is played | "Hay cosas que no son críticas, hay cosas que sí que son críticas" (prompt) |
| 2026-12-07 | Goal: accuracy (notas) of 0.99 or more. Accuracy first, then cost (tokens), then time, GPU and CPU | The prompt |
| 2026-12-07 | Try GPT-6.2 Sol low (and other mid models) for the mixed reader and for help on the dataset, with low usage | The prompt |
| 2026-12-07 | The orchestrator of each subphase decides; the user is asked only in critical cases. Each final message says per line of research: what, how, result, kept or dropped, new line | The prompt |
| 2026-12-07 | The final predictions of the whole dataset and the final metrics run only after the user's OK | Message 2 of the prompt |
| 2026-12-08 | Severity by the user's priorities: notes, figure values, alteraciones, claves, bar lines are critical; small against normal heads, octava length, head fill, trinos, tuplet numbers, an ambiguous tremolo are not | The user after the directed review (notes of 3.1.1, section 16) |
| 2026-12-08 | Gemini Carbon is never used through OpenCode (Go subscription) | The user after 3.1.1 |
| 2026-12-07 | Opus 5.5 no longer annotates or re-reads datasets (too expensive); small sets of crops (tens, up to ~100) go to the user on the review page instead of AI readers | The user during 3.1.1 |

## 4. Subphase 3.1.1: The truth and the metrics

**Model:** Opus 5.5 (orchestrator). **Depends on:** nothing. **Can run at the same time as:** 3.1.2.

**Why.** Today nobody knows how much of the red is a wrong reading, a wrong truth, or a detail that does not change the music. Every later
choice depends on that answer.

**Read first:** this plan; [`08-annotation-format.md`](08-annotation-format.md) sections 1 to 11; `aitu_ocr/metrics/README.md` and
`compare.py`; [`08-implementation-phase-3.md`](08-implementation-phase-3.md) sections 1 and 8; [`08-implementation-phase-4.md`](08-implementation-phase-4.md)
sections 9.4, 9.7, 9.16; the report `runs/baseline07-val-final/val/report.html` (section `grupos`, subsection `fusas-y-semifusas`).

**Tasks:**
- **3.1.1.1** The anatomy of the red: on 30 val crops of try 2 and 30 of e00c (the worst subsections first), list each difference with its
  kind and say whether it changes what is played. Result: a table of kinds with counts, and the share of red that comes from the cascade.
  (subagent: Sonnet 5.5, narrow: one crop per answer; the orchestrator checks 5 itself, zoomed in)
- **3.1.1.2** The truth audit: 80 val crops (stratified by section; all 64 crops that try 2 gets critically wrong are inside) read again
  **blind** by two readers of different families: Opus 5.5 high (one subagent at a time, batches of 10 crops) and GPT-6.2 Astra high
  (`codex exec`). Where a reader disagrees with the truth, the orchestrator looks at the crop zoomed in and decides. Result: the share of wrong
  truths, by section and by kind, with a 95 % interval. (parallel: the two readers)
- **3.1.1.3** Fix the truths: every wrong truth found is fixed (the validator passes). If the share of wrong truths is above 3 %, find the
  cause (a format rule, a kind of crop, the Sonnet readings) and run the same check on every other val crop of that kind; list the train crops
  of that kind for 3.1.4 and 3.1.5.
- **3.1.1.4** The severity table (section 2.7) fixed from 3.1.1.1: each kind of difference critical or minor, with one line of reason. Code it
  in `aitu_ocr/metrics/` (no cascade, severity per item, the strict numbers kept beside), with tests: the 30 mutations of Phase 2 give the
  expected counts, and the truth against itself gives 1.000. The diff drawing: red critical, orange minor. (subagent: Sonnet 5.5)
- **3.1.1.5** Is "notas" the right measure for the user's goal? Check what the user asks ("las blancas, las redondas, las negras, las
  corcheas": the head and its figure). Decide whether notas also counts the head kind and the figure, write the reason, and code it.
- **3.1.1.6** The keep rule of section 2.5 checked (bootstrap on the earlier runs: would m3 be kept?) and written as final.
- **3.1.1.7** The dev split (section 2.4) in `splits-3.1.csv`. Every run of `runs/` on val measured again with the new metrics; a table old
  against new in the notes and in `lab/experiments/log.md`.
- **3.1.1.8** Check (subagent: Opus 5.5, no memory of the work): 10 random diffs drawn with the new colors, against the crop; is each red a
  real critical error, and each orange a real minor one?

**Done when:** the share of wrong val truths is measured and the wrong ones are fixed; the three metrics count only critical errors, with no
cascade, proved by tests; every earlier run has new numbers; the dev split exists.

## 5. Subphase 3.1.2: Research and the route to GPT-6.2

**Model:** Opus 5.5 (orchestrator). **Depends on:** nothing. **Can run at the same time as:** 3.1.1.

**Why.** Phase 4 searched the state of the art for programmatic readers only. Vision LLMs, their prompting and their cost moved fast in
2026, and the route through Cursor is gone.

**Read first:** this plan; [`08-implementation-phase-4.md`](08-implementation-phase-4.md) sections 3 and 9.3 to 9.18;
`phase-4/sota-3-end-to-end.md`, `phase-4/sota-4-tools.md`; `lab/mixed/prompt.md`, `hints.py`, `run.py`;
[`guideline-my-ai-subscriptions.md`](../../guidelines/guideline-my-ai-subscriptions.md).

**Tasks:**
- **3.1.2.1** The route: a runner `lab/llm/codex_vision.py` that calls `codex exec` with one or more images, a fixed model and effort, in an
  empty working folder (no `AGENTS.md`, no MCP servers, no tools it does not need), and logs the tokens of each call (`--json` events). Pixel
  check on 3 dev crops (pitches of the first columns), as in Phase 4 section 9.3. Measure the fixed context per call and cut it as far as the
  client allows. Compare with OpenCode only if the user has connected ChatGPT there. (subagent: Sonnet 5.5)
- **3.1.2.2** Web research (parallel; subagents: Sonnet 5.5 with web search, one topic each, sources marked as in Phase 4):
  (a) vision LLMs on music notation and on dense small symbols in 2025-2026: results, which models, which prompts;
  (b) prompting methods for visual reading: numbered marks on the image (set-of-mark), zoomed tiles, a structured output schema, asking for an
  edit of a draft instead of a full text, narrow yes/no questions on a patch, self-consistency only where readers disagree, verification by a
  check that code can run;
  (c) cheap ways to call a vision model: image size against tokens, several crops per call, caching of the fixed prompt, mid models (Sol low,
  Terra, others in the subscriptions) and their image price;
  (d) notehead detection near 100 % on printed scores, and small fast detectors (quantization, ONNX, fp16) for 3.1.4.
- **3.1.2.3** The small trials on dev (GPT-6.2 Sol low, at most 120 calls): the same 20 dev crops with (1) today's prompt, (2) the crop with
  the area outside the compás greyed out (try 2's own errors are mostly extra heads), (3) the crop as two zoomed tiles, one per pentagrama,
  (4) GPT-6.1 Terra low, (5) four crops in one call. The three metrics (new rule if 3.1.1 has it, strict if not), tokens and seconds per crop.
- **3.1.2.4** The report `phase-3.1/research-ranking.md`: the ideas ranked by expected gain on our errors and by cost, with which subphase
  takes each one.

**Done when:** `codex exec` reads pixels with a logged token count per call; the ranking exists; the small trials have numbers.

## 6. Subphase 3.1.3: An annotation the LLM reads well

**Model:** Opus 5.5 (orchestrator). **Depends on:** 3.1.1, 3.1.2. **Can run at the same time as:** 3.1.4.

**Why.** The `.ann` format is exact for code but asks an LLM for things it does it badly: beam counts on each side of a stem, the column rule
of half a head width, small against normal by a 0.75 ratio, stem sides on every unit. An LLM may read the music right and still write it
wrong.

**Read first:** this plan; `phase-3.1/research-ranking.md`; `08-implementation-subphase-3.1.1.md`, `08-implementation-subphase-3.1.2.md`;
[`08-annotation-format.md`](08-annotation-format.md) sections 1 to 11; `lab/mixed/prompt.md`; `aitu_ocr/annotation/`.

**Tasks:**
- **3.1.3.1** Which rules of the format cause LLM errors: the diffs of try 2 and m3 on val, and of 3.1.2.3 on dev, grouped by rule of the
  format. Result: the rules ranked by critical errors caused. (subagent: Sonnet 5.5)
- **3.1.3.2** The LLM view: a simpler text that the LLM writes, which code turns into `.ann` with no loss of what the format needs. Candidates:
  durations per note with beams derived by code where they are standard (the LLM marks only the exceptions: sub-grupo, short beam, beam across
  the compás); stem side and column computed by code from the hints; sizes as "small" or "normal" against the other heads of the crop. The
  converter has tests; every train truth goes `.ann` -> view -> `.ann` with no change (or the cases that change are listed and are minor).
  (subagent: Sonnet 5.5)
- **3.1.3.3** The edit form: the LLM receives layer 1's reading in the view, with numbered marks on the image, and answers only a list of edits
  ("head 7: remove", "grupo 2: 3+3", "add D5 in column 4"). Fewer output tokens, and the model keeps what is right.
- **3.1.3.4** Prompts compared on dev (GPT-6.2 Sol low; at most 4 variants per round, the same dev crops): full `.ann` (today), full view,
  edit form; with or without a short list of the 5 most common errors and their pictures as text. The best one goes once to val.
- **3.1.3.5** If a rule of the format itself is the cause (for example two equal readings of the print), propose the change of the format,
  apply it to the truths by a script, and write it in `08-annotation-format.md` with the date. The drawing and the second pass must still
  accept every truth.

- **3.1.3.6** (the user, 2026-12-08) One image per call: each línea read in order, the ctx in force passed as one text line from the previous crop (no línea or context image), the head size of the línea as text; images at the lowest legible staff space. Measure tokens and the metrics on dev (notes of 3.1.1, section 20).

**Done when:** a prompt and an output form beat try 2 on val with the rule of section 2.5, with fewer output tokens per crop, or the notes
show by numbers why the format stays.

## 7. Subphase 3.1.4: Layer 1: every notehead, fast

**Model:** Opus 5.5 (orchestrator). **Depends on:** 3.1.1. **Can run at the same time as:** 3.1.3.

**Why.** notas of 0.99 needs the heads right before any LLM: the LLM copies a wrong hint 65 % of the time, and a head it never sees in the
hints it often misses. Layer 1 is also the fallback with no LLM, and today it calls the 07 reader at 45 to 95 s per page.

**Read first:** this plan; `08-implementation-subphase-3.1.1.md`; `phase-3.1/research-ranking.md` if it exists (part d);
[`08-implementation-phase-4.md`](08-implementation-phase-4.md) sections 4, 6, 9.10, 9.11, 9.14, 9.15, 9.19; `lab/train/heads/`,
`lab/train/dense/`, `lab/train/align/`, `lab/ocrs/baseline07_segcut.py`, `lab/ocrs/_size.py`.

**Tasks:**
- **3.1.4.1** Where the heads are lost: the missing and extra heads of D2 and of e00c on dev and val, by cause (dense chords, seconds, ledger
  lines, heads on a line of text, heads of the neighbour línea, small heads). Result: a table of causes with counts. (subagent: Sonnet 5.5)
- **3.1.4.2** A head layer that reaches **heads F1 0.99** on val: D2 trained further with real labels (the e02 alignment on train minus dev, and
  the truths fixed in 3.1.1), real negatives (text, fingering, slurs, the neighbour línea), the y filter, and a second look per uncertain
  candidate (a small classifier on a patch). Each change one round of the log. (subagent: Sonnet 5.5; GPU with kb-compute)
- **3.1.4.3** A confidence per head and per grupo, calibrated on dev (the share right at each confidence level), so that layer 2 can be told
  where to look and the hints can mark what is unsure.
- **3.1.4.4** The free check: the second pass already lists where the figures and the columns disagree; add the time signature of the línea
  (from the segmenter) as a check of the durations per pentagrama. Result: for each crop, "durations agree" or the columns that do not.
  Measure how many critical errors of try 2 it would catch.
- **3.1.4.5** Layer 1 without the 07 reader: the networks for heads, stems, beams, signs and digits, plus the rules of section 9.13 of the Phase 4
  notes, write the full annotation. Kept only if it beats e00c + e04 on val (section 2.5).
- **3.1.4.6** Speed and size (task 4.7 of the main plan): a page in 2 s or less on the GPU (all its compases in one batch), the CPU time per page
  on cores 16-31 measured, peak GPU memory; try fp16 and an exported model (ONNX) where it keeps the metrics.

**Done when:** layer 1 has heads F1 of 0.99 or more on val (or the notes show by numbers the cause that stops it), a calibrated confidence, the
duration check, and a measured time per page on GPU and CPU.

## 8. Subphase 3.1.5: The mixed reader: robust and cheap

**Model:** Opus 5.5 (orchestrator). **Depends on:** 3.1.3, 3.1.4. **Can run at the same time as:** nothing.

**Why.** Today one LLM call per crop of about 70 000 tokens reads every crop the same way, and follows wrong hints. A robust reader spends
calls where layer 1 is unsure and checks the answer with code.

**Read first:** this plan; `08-implementation-subphase-3.1.3.md`, `08-implementation-subphase-3.1.4.md`; `phase-3.1/research-ranking.md`;
`lab/mixed/`; `lab/llm/`.

**Tasks:**
- **3.1.5.1** The hints of the new layer 1, in the form that won in 3.1.3, with unsure items marked as unsure (3.1.4.3). Measured on dev.
- **3.1.5.2** Routing: crops where layer 1 is sure and the duration check passes skip the LLM; the share of crops skipped and their errors
  measured. Unsure crops get one call; a crop whose answer fails the parser or the duration check gets one repair call with the reason.
- **3.1.5.3** Disagreement only: where the LLM and layer 1 disagree on a head, one narrow question on a zoomed patch ("is there a notehead
  at mark 7?"), possibly to a cheaper model. Measure on dev whether it beats a second full reading.
- **3.1.5.4** Cost: tokens per crop of the whole reader (runner context, image size, crops per call), the cheapest model that keeps the
  metrics (Terra low against Sol low; Sol medium only on the hardest crops if it pays).
- **3.1.5.5** The loop (tasks 4.5 and 4.6 of the main plan): one hypothesis per round on dev, the winner once on val, the rule of section
  2.5. When a case has too few samples, add samples to train and dev (never test). Stop when three rounds in a row keep nothing, or when val
  reaches notas 0.99 and the accuracy of section 2.7 no longer goes up.
- **3.1.5.6** Check (subagent: Opus 5.5, once): 15 val crops of the final reader, drawn, against the crop: are the remaining errors real?

**Done when:** the loop stopped as 3.1.5.5 says; the final reader is frozen (layer 1 version, prompt, model, effort, routing) with its val
numbers, its tokens and seconds per crop, and its time per page.

## 9. Subphase 3.1.6: The final predictions and Phase 5's start

**Model:** Opus 5.5 (orchestrator). **Depends on:** 3.1.5. **Can run at the same time as:** nothing.

**Why.** The user validates once, on the whole dataset, and then Phase 5 takes the reader to the app.

**Read first:** this plan; `08-implementation-subphase-3.1.5.md`; `08-implementation-subphase-3.1.1.md` (the metrics);
[`08-handoffs.md`](08-handoffs.md) section 2b.

**Tasks:**
- **3.1.6.1** HUMAN INTERVENTION, the user's OK: one short message with the val numbers (before Phase 3.1 and now), the cost of the full run
  (calls, tokens, hours) and the question "¿Genero otra vez las predicciones de todo el dataset y las métricas finales?". Wait for the answer.
- **3.1.6.2** The run: the frozen reader on train, dev, val and test (test read for the first and only time); layer 1 alone on the same
  crops, as the fallback number. Train numbers are optimistic (the networks trained on it) and are said so.
- **3.1.6.3** The report for the user: the three metrics on val and on test, global and for the 5 weakest sections, beside baseline07 and
  try 2; the review page of the diff drawings (red critical, orange minor) of the weakest subsections, checked zoomed in, as an
  `http://192.168.0.112:8099/08/...` link; what the reader still fails and why; the cost per page.
- **3.1.6.4** Phase 4 closed as replaced in `08-plan.md`; W5b set to ready in `08-handoffs.md` with the frozen reader's paths; the hand off of
  Phase 5.

**Done when:** the user has the final report on val and test, and W5b is ready.

## 10. Change log

| Date | Subphase | Change |
|---|---|---|
| 2026-12-07 | plan | Written from `08-phase3.1-prompt.md`; replaces tasks 4.4 to 4.8 of the main plan (Phase 4, W4b) |
| 2026-12-07 | 3.1.1 | 3.1.1.1 done by code on every val crop (`lab/truth_audit/anatomy.py`) instead of Sonnet readers on 60 crops; 3.1.1.2: try2 has 76 critical crops (not 64), so `audit80.txt` = 76 + 4; the Opus reader reads 5 crops per subagent (not 10, so each reading keeps a small context); the Astra reader has no tools (`codex exec` cannot start its sandboxed shell inside the Claude Code sandbox) |
| 2026-12-08 | 3.1.1 | Severity table changed by the user's priorities (adorno, octava length, trinos, tuplet numbers, tremolo: minor); the truth audit's second half reviewed by the user on the review page instead of Astra and Opus (Codex quota: the account is Plus, one 5 h window holds about 30 Astra readings) |
| 2026-12-08 | 3.1.2 | 3.1.2.3 widened by the user: OpenCode Go models (Qwen3.8 Flash, GLM-5.3 Flash, GPT-6 Luna, Gemini 4 Argon, MiniMax M4), Haiku 5.5 subagents and the OCR's geometry as text (v6, the user's method); the crops are 12 where e00c has a critical error + 8 without (a plain random 20 held only 7 hard ones); Sol runs one call at a time at effort low (`minimal` is refused); v2 to v5 built but not run. The ChatGPT account is Plus, not Pro: later subphases plan Codex runs by the meter (~0.35 % of a 5-hour window per crop); OpenCode Go is not for bulk (the user) |
| 2026-12-08 | plan | Section 2.8: Gemini Carbon through OpenCode Go forbidden (the user) |
| 2026-12-08 | 3.1.3 | 3.1.3.5 answered by code, not a format change: `lab/llmview/post.py` (fold of a head written twice + line-start clefs) after every LLM answer, no truth changes (try2 val .757/.972/.964 -> .824/.986/.981, m5 -> .849/.989/.987); 3.1.3.6: one image at 16 px per staff space (-36 % per call); the val run of 3.1.3.4 compares against the post-processed try2 and m5; Sol v6 on all dev: notas .973 raw, .987 after post (the .997 of 20 crops did not hold) |
| 2026-12-08 | 3.1.4 | 3.1.4.1 done by code on all val and dev heads; 3.1.4.2 reached by the place (staff lines refit on the ink, ledger lines counted, labels snapped to the lattice), not by real negatives; 3.1.4.5 widened by a hybrid (the 07 structure with D3L's heads), not kept by the section rule; 3.1.5 takes D3L heads + `layer1_conf` and the hybrid as hint sources to test on dev |
