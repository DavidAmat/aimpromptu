# 08 Phase 4 (W4b): the prompt of the new session

Only AI agents read this file. Written on 2026-12-05 by the session `Fase 4` that did the early tasks (W4a), for a new session that starts
with no context and does the whole of Phase 4.

## 1. Your role

You are the orchestrator of Phase 4 of implementation 08, "The OCR and the feedback loop": build a new OCR of printed piano sheets, measure every
change on the dataset, and stop when it stops improving. W4b is ready (`08-handoffs.md` section 2b, 2026-12-05): Phase 3 is done and the user
gave their word on the review page. Work on the branch `feat/ocr-best` (check it); never create a branch; commit only the files of Phase 4;
push or merge only when the user asks.

## 2. Read first, in this order (and nothing else until a task needs it)

1. [`08-plan.md`](08-plan.md): sections 1, 2 (the rules of every phase), 3 (the user's decisions) and 7 (Phase 4). Tasks 4.1 to 4.8 and the
   stop rule of 4.8 are there.
2. [`08-implementation-phase-4.md`](08-implementation-phase-4.md): what W4a did. Section 3 (state of the art, ranked), 4 (the draft of the
   design and the first experiments e00b to e05), 5 (the first error map, on 60 pilot crops), 6 (the generator of synthetic crops), 7 (open
   points), 8 (what W4b starts with).
3. [`08-implementation-phase-3.md`](08-implementation-phase-3.md): sections 1 and 8 only, and the paragraph "Splits (task 3.7)" of section 3.
4. [`08-annotation-format.md`](08-annotation-format.md) sections 1 to 11 (the contract: the ground truth and the OCR's output are both this text).
5. [`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md), [`guideline-parallel-agents.md`](../../guidelines/guideline-parallel-agents.md),
   [`guideline-communication-style.md`](../../guidelines/guideline-communication-style.md).

Every subagent brief starts from [`phase-4/brief-context.md`](phase-4/brief-context.md). Update its sections 2 and 3 first with the numbers of
section 3 below (it still holds the numbers of the pilot).

## 3. Where things stand

**Done in W4a** (commit `222aabac`): the state of the art (`phase-4/sota-*.md`, ranking in the notes, section 3); the generator of synthetic
crops (`aitu-backend/ocr/aitu_ocr/synth/`, `aitu-backend/ocr/lab/synth/`, 8 test files `ocr/tests/test_synth_*.py`, all passing on
2026-12-05; set `/mnt/ssd2/aimpromptu/ocr/synth/set-a1`, 3 000 images); a first error map of the 07 reader on the 60 pilot crops; a draft of
the design. Not done: 4.1 on val, the final 4.3, the pixel labels on real crops (part of 4.4), 4.5 to 4.8.

**The dataset after Phase 3** (`aitu-backend/ocr/dataset/samples/`): 1 534 crops, 1 421 with a truth (`ann/`), 3 795 accepted samples;
`splits.csv` frozen: train 1 102, val 261, test 171 crops. **Never read test** before task 4.8 (no tool, prompt, training or look).

**The baseline on val** (`--run baseline07-val-final`): accuracy 0.329, intra-muestra 0.786, notas 0.910 (695 samples, 243 crops; 4
unreadable, 10 invalid). Report: `http://192.168.0.112:8099/08/runs/baseline07-val-final/val/report.html`; readings in
`/mnt/ssd2/aimpromptu/ocr/runs/baseline07-val-final/`. On the pilot it was 0.464 / 0.874 / 0.968: the full dataset is much harder.

**What changed in Phase 3 after W4a, and what it means for you:**

- **The annotation format grew** (the user's three review rounds). New or changed: a **column of silencios** (`rest 8` lines, section 7);
  a línea of **three pentagramas of one size** (`U L X`, all played, grupos across them; `X` is no longer always small); **the same note
  printed twice** is one note with the shorter figure; a **nota colgando** goes to the nearer column; a nota de adorno over a head of the
  other pentagrama shares its column; small heads are **measured** (0.75 of a normal head or less); a tuplet number only over notes joined by
  líneas gruesas, and fingering is never a tuplet number; a change of armadura at the start of a crop keeps the old `key=` in `ctx` and
  starts with a `key` mark. Read `git diff 222aabac HEAD -- context/implementations/08-ocr-best/08-annotation-format.md`.
- **The generator does not know these changes yet.** Its tests pass, but `mei.py` skips `rest` lines (one edit of Phase 3), never draws a
  three-pentagrama línea with a normal `X`, and its composer and mutations write none of the new cases. Before a set trains anything, bring the
  generator to the format of today (one Sonnet agent with the diff and G1's README; check it against 20 real truths that hold each case).
- **The runner**: it counts the rejected samples of crops that have a truth (41 in val), and `compare.SCORE_RESTS = False` (truths read
  before round 3 hold no `rest` line). Measure every OCR with the same runner settings as the baseline, and say so with every number.
- **31 subsections are below their minimum** (416 samples missing): synthetic samples in train only, never in val or test.
- 113 crops have every sample rejected and no truth: the runner skips them.

## 4. The rules the user set for this phase

- **Models** (the user, 2026-12-05; near the limit of the subscription). Code: **DeepSeek V4.1 Flash through the Cursor SDK**
  (`cursor-agent`) for mechanical code and runs; **Sonnet 5.5** for code that needs more skill (a new module, a training script, a hard
  fix); **Haiku 5.5** for agents that only run commands and report. **Opus 5.5 is the auditor**: one audit at a time, at points you choose,
  never a fan-out. Sonnet agents get narrow tasks (one crop or one question each, a forced answer): measured in Phase 3, Sonnet agrees with
  Opus on 96-99 % of narrow answers but finds only 70 % of the errors on whole-page checks. **If the loop is blocked and the metrics stop
  going up, tell the user** (one short message with the numbers) before you spend more.
- **Machine.** CPU jobs on cores 16-31 (`taskset -c 16-31`), 4 to 6 threads (the machine reaches 100 °C). GPU: claim it with kb-compute
  (`kb_compute_claim`, project `aimpromptu`) before training and always release it; write the holder in `08-handoffs.md` section 4. The
  backend keeps about 11 GB of the 24 GB; torch 2.13 with CUDA works in the backend's venv.
- **Lab tools.** Verovio only as `uv run --with verovio==6.4.1`, never in `pyproject.toml`. Nothing in `aitu-backend/src` before Phase 5. No
  image of a scan in git.
- **The user.** Messages in Spanish, short, in the communication style. The user wants no questions on method, models or OCR design: decide,
  and list the choice in DECISIONS TAKEN. Ask only for what is the user's (a cost above the limits, a real risk). Every drawing shown to the
  user is checked zoomed in first and given as an `http://192.168.0.112:8099/...` link, never a file path.

## 5. The method: networks, and a mixed reader

The user agrees with the networks of the draft (notes, section 4). The user also asks to try a **mixed method** (2026-12-05), between the two
extremes measured so far (the 07 reader alone, and Opus 5.5 reading the raw crop: 50 of 60 pilot crops fully right, 3.5 min and about 72 000
tokens per compás):

- The OCR is **not** the source of truth: it gives **hints**. The crop goes to a cheaper vision LLM with the OCR's findings drawn on it (the
  bounding boxes of heads, stems, líneas gruesas, signs, numbered so the text can refer to them) and, beside it, the OCR's annotation and a
  list of what to look at (low-confidence boxes, the places where the OCR is often wrong: the categories of the error map) and what to ignore
  (fingering, text, ligaduras). The LLM writes the final annotation in our format.
- First candidate: **GPT-6.2 Sol, reasoning low**, through the Cursor SDK. Others if it fails: DeepSeek V4.1 Flash, Sonnet 5.5.
- **Check first that the model sees the pixels.** In Phase 3 (task 3.2, `aitu-backend/ocr/lab/pilot/cursor-vision.md`) DeepSeek and Grok
  through the `cursor-agent` CLI got a text description of the image, not the image: their pitches were wrong in every answer. Try 3 crops
  with GPT-6.2 Sol through the SDK (also in the form the CLI needs) before anything else; if it does not see pixels there, find a way that does,
  or report it to the user.
- It is an OCR of the benchmark like any other (a plug-in in `lab/ocrs/`, measured on val with the same runner), with its cost and time per
  page measured: it is kept only if it beats the networks alone on val, and the user decides whether an LLM call may run in the app (the plan
  says "programmatic"; `phase-4/brief-context.md` section 5 says "no LLM call": change that line to name this experiment).
- Cursor pools: the plan caps this implementation at 30 points of "Other models" and 10 of "Cursor models"; say which pool GPT-6.2 Sol uses
  and ask the user for the percentage before a run on all of val.

## 6. The order of work

1. **4.1 The error map on val**: the readings of `baseline07-val-final` against the truths, with the categories of
   [`phase-4/error-map-categories.md`](phase-4/error-map-categories.md) (add `rest` and the three-pentagrama cases to it). Sonnet agents, 20
   crops each, `lab.gold diff` for the items, the crop enlarged for the cause; rows added by a script; one Opus audit of 20 rows. Compare with
   the pilot map (notes, section 5): is the structure after the heads still where the errors are?
2. **e00b**: the 07 reader cut by the segmenter's boxes instead of its own bar lines (no edit of `lab/ocrs/baseline07*.py`: a new plug-in in
   `lab/ocrs/`). It is the true starting point of the loop.
3. **The mixed reader, first try** (section 5) on 20 val crops with the hints of e00b: the vision check, then the three metrics against e00b.
   It is cheap to try and tells early whether the hints carry most of the gain.
4. **The generator to today's format** (section 3), then **e01** (a head network trained on damaged synthetic crops, measured on real val)
   and **e02** (pixel labels on real train crops by aligning the truth's columns onto x; kept only when the reading equals the truth).
5. **4.3 the final design**, decided from 1 to 4 and written in the notes: the networks, the mixed reader, or both (better networks give
   better hints). Then the loop 4.5 (one hypothesis per round, `lab/experiments/log.md`, the 0.5 point rule of the plan), with 4.6 and 4.7 as
   the plan says, and the stop of 4.8 (test read once, the report and the diff drawings for the user).

## 7. At the end

Tick the checklist, write the notes, set Phase 4 to done in the status table of `08-plan.md`, then set **W5b** to ready in `08-handoffs.md`
section 2b and send "W5b ready, read 08-handoffs.md" to the session `Fase 5` (`ListAgents` shows it; if it is not listed, tell the user).
