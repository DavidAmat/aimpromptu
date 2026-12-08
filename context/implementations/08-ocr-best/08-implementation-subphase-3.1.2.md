# 08. Phase 3.1, subphase 3.1.2: research and the route to GPT-6.2 (implementation notes)

Only AI agents read this file. Orchestrator: Opus 5.5 (Claude Code), from 2026-12-07. Plan: [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md)
section 5. Runs under `/mnt/ssd2/aimpromptu/ocr/runs/phase31/`.

## 1. Start (2026-12-07)

- Branch `feat/ocr-best`. 3.1.1 runs at the same time (it owns `aitu_ocr/metrics/`, `lab/bench.py`, `dataset/`, `splits-3.1.csv`).
- `codex` 0.174.0, `codex login status`: ChatGPT. `opencode` is not installed on this machine: the OpenCode comparison of 3.1.2.1 is
  skipped (the plan: only if the user connected ChatGPT there), and DeepSeek work falls back to Haiku (plan 2.8).
- `~/.codex/models_cache.json` lists `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6.2-astra` (and older) with image input, efforts low to max
  (ultra on Sol and Terra).
- The 07 page cache (`runs/_cache/baseline07`, the source of e00c hints) holds 249 of 261 val crops and 29 of 1 102 train crops: the dev
  crops of 3.1.2.3 need the 07 reader run on their pages first.
- Dispatched at once (Sonnet 5.5, background): the runner (3.1.2.1) and four web researchers (3.1.2.2 a to d).

## 2. 3.1.2.1 The route: `lab/llm/codex_vision.py` (Sonnet 5.5)

- `call(prompt, images, model, effort, log, tag, schema)` -> text, seconds, usage (input, cached, cache write, output, reasoning tokens
  from the `turn.completed` event of `--json`), image sizes; one line per call in a `calls.jsonl`; `run_many(..., max_parallel=3,
  budget=N)`; `usage_meter()` reads the 5-hour (`primary`) and weekly (`secondary`) meters through `codex app-server`
  (`account/rateLimits/read`), no model call, ~1 s; every log line carries `rate_limits`. `OPENAI*`/`CODEX_API*` removed from the
  environment; refuses to run unless `codex login status` says ChatGPT. 9 unit tests (no network) pass
  (`PYTHONPATH=ocr uv run pytest ocr/lab/llm/test_codex_vision.py -p no:cacheprovider`, checked by the orchestrator).
- Command (cuts `all`): `codex exec --json --ephemeral --skip-git-repo-check -s read-only -C <new empty folder> -m <model>
  -c model_reasoning_effort=<e> --ignore-user-config --ignore-rules -c skills.include_instructions=false
  -c include_permissions_instructions=false -c include_environment_context=false -c web_search="disabled" --disable apps|plugins|
  memories|hooks|view_image|sleep_tool|tool_suggest|image_generation|incremental_tools|deferred_tool_world_state
  -c model_catalog_json=<per-run catalog: no tools, no shell, one-line base instructions> -o <last.txt> -i IMG... -- -` (prompt on stdin).
- **Fixed context per call** (prompt "Reply with the word OK.", no image; log `runs/phase31/llm/calls.jsonl`):

| Cuts | input tokens | cached |
|---|---|---|
| none (client as installed) | 19 446 to 19 456 | 13 696 |
| `skills.include_instructions=false` only | 16 061 | 13 696 |
| `model_instructions_file` only | 14 075 | 7 040 |
| catalog only (no tools, one-line base text) | 9 621 | 0 |
| every flag and config cut, no catalog | 11 013 | 0 |
| **all** (the default) | **1 113** | 0 |

  Cursor carried 62 000 to 73 000 cached tokens per call. The last ~1.1k tokens have no flag (the trace shows `tools: []`,
  `instructions: null`). With the short prefix nothing is cached.
- **Image tokens** (same prompt): mozart crop 565x539 -> 418 tokens; the same at 2x -> 1 510 (3.6x); línea 1407x309 -> 581; beethoven
  crop 1232x727 -> 1 127. About 1 token per 750 to 800 px.
- **Pixel check** (3 train crops, pitches of the first 3 upper columns, ctx given): mozart p0006 l5 c4 E5/B4/A4 (truth C5/B4/A4),
  debussy p0341 l5 c4 A3/A3/B3 (right), schubert p0046 l5 c6 C5/A4,F5/C5 (right, chord and grace note): 8 of 9. Without the image the
  model answers "No image provided": it reads pixels. 4.1 to 5.2 s per call (Cursor: ~16 s), 1 585 to 1 700 input tokens.
- 20 calls used (17 in the log; 3 debug calls, their session files deleted). OpenCode: not installed, not compared.
- **The account is ChatGPT Plus, not Pro** (`plan: plus` in the meter; 3.1.1 saw `plan_type: plus` in the session files). At 21:37 CET
  the 5-hour window was full (`rate_limit_reached`, 96 %; resets 02:22 CET), weekly 16 %: mostly 3.1.1's ~30 Astra high calls
  (~1 M input tokens with the default ~13.7k fixed context). Agreed with 3.1.1: the 3.1.2.3 trials go first at 02:25, then its Astra batch,
  which now imports this runner (cuts `all`).

## 3. e00c on dev (hints of the trials; the dev reference of layer 1)

`lab.bench --ocr baseline07_segcut --split dev --dataset ocr/dataset/samples --splits ocr/dataset/samples/splits-3.1.csv --run
phase31-e00c-dev`, 07 reader on the GPU (`AITU_B07_DEVICE=cuda`, kb-compute claim 21:24 to 21:39 CET, released): 104 pages at 2.1 to
4.6 s per page (CPU: 45 to 95 s), cache `runs/_cache/baseline07`. **dev, 604 samples: 0.315 / 0.748 / 0.913** (strict metrics, before
the severity rule of 3.1.1). dev is harder than val (e00c val 0.396 / 0.795 / 0.916).

## 4. 3.1.2.2 Web research (Sonnet 5.5, one topic each)

Files: `phase-3.1/research-a-vision-llms-notation.md`, `research-b-prompting.md`, `research-c-cheap-calls.md`,
`research-d-head-detectors.md`. Every number marked by source quality; the fetch tool summarised pages, so a digit may be wrong.
- (a) No published test is like ours (per crop, with detector hints, per notehead). Whole pages: GPT-6 Astra OMR-NED 0.32-0.47 (Cecilia,
  2611.27465, quartets and Lieder), Claude last. The image is the bottleneck (MSU-Bench: 17-36 points lost from ABC text to image).
  Hints: GroundCount (2026-03): detector lines in the prompt +6 to +7.5 points; more false hints cost 1.3-16.9: precision of hints
  matters more than recall; text hints beat drawn boxes (74.9 vs 71.1, one model).
- (b) Checks from outside beat self-review (Liao et al. CVPR 2025: +7.4/+8.4 with a VLM yes/no check, intrinsic review ~0); one yes/no
  per candidate beats one multiple-choice call (71.7 vs 62.1); removing confidence numbers from hints helped 4 of 5 models; mark style
  swings accuracy up to 21 points (text size and label position most); zoom-refine +2 to +5 at ~3.5x time; nothing published on
  edit-list vs full rewrite or render-and-repair for scores.
- (c) Codex credits per 1 M tokens (input / cached / output): Sol 50 / 2.5 / 250, Terra 25 / 1.25 / 125, Luna 2.5 / 0.25 / 12.5:
  output and reasoning dominate the cost per crop. Sol low -> high on OCR 87.5 -> 89.0 % at 1.7x cost (Roboflow). No evidence on
  several crops per call for GPT-6.x. `gpt-6-luna` (image input, in the model list) is a candidate for narrow yes/no questions (3.1.5.3).
- (d) No 2024-2026 paper reports notehead F1 on real printed piano scans: 0.97 is near the literature, 0.99 has no published recipe.
  Best-supported: a verifier on small patches with an explicit "no head" class and hard negatives; ensembles as an offline teacher
  (RealScores AP25 37.9 -> 46.7); per-class Platt scaling for calibration (D-ECE 12.8 -> 0.9); touching heads are a training and decoding
  matter (smaller Gaussian, 3x3 decode, offsets, oversampled seconds). INT8 doubtful (small objects lose most); fp16 + channels_last +
  TensorRT after a profile. First step: audit the residual head errors zoomed (label noise may be the ceiling).

## 5. 3.1.2.3 The small trials: built (Sonnet 5.5), no call before the window reset

- The metric by severity of 3.1.1 landed (2026-12-07 evening): e00c on dev measured again, run `phase31-e00c-dev-m31`: **0.430 / 0.877 /
  0.835** (strict 0.315 / 0.748 / 0.913; 3 713 critical, 4 707 minor differences). New val references from 3.1.1 (`<run>-m31`): e00c
  0.479 / 0.878 / 0.854, try 2 0.682 / 0.955 / 0.947, m3 0.711 / 0.967 / 0.966 (m3 kept over try 2 by the final keep rule).
- Code: `lab/llm/trials.py` (`--variant v1..v5`, `--dry-run`, `--pick`), `trials_score.py` (the bench's own `compare`/`aggregate`/
  `metrics` on the crop list + tokens and seconds per crop from the call log), `test_trials.py`, `trials/crops20.txt`,
  `trials/run_all.sh` (22 calls per variant at most, 110 together, 3 at once; stops at 80 % of the 5-hour or weekly meter). Images are
  converted to RGB (our crops are mode L; codex refuses some grayscale PNGs). The answer is the final message; one repair call per crop
  that fails the parser and validator.
- Variants: v1 = try 2's prompt on the new route (only the tool/file sentences changed; clean crop, hint image 2x, línea image, hint text
  from e00c); v2 = v1 with everything outside the compases washed grey in the crop and the hint image (geometry: crop = compases + 1
  staff space each side; compás x from the segmenter's bar glyphs; 149 of 150 dev crops fit, `schumman piano_works_3 p0113 l4 c1` does
  not); v3 = the clean crop as one 2x tile per pentagrama (cut halfway between pentagramas, at least 2 staff spaces of margin); v4 = v1 on
  `gpt-6.1-terra` low; v5 = 4 crops per call (12 images, answers in blocks `=== <crop id>`).
- **The crops (orchestrator's decision).** The first plain random 20 (seed 20261207) held only 7 crops where e00c has a critical
  difference (dev: 73 of 150) and e00c already scored 0.679 accuracy on them: too easy to tell variants apart. The rule now: 12 crops
  drawn from the hard ones, 8 from the others, same seed (`trials.pick_crops`).
- Proof of the scorer: e00c on the 20 crops against `phase31-e00c-dev-m31/dev/samples.csv`: 69 samples, 1 380 values, 0 differences.
  29 tests pass (`pytest ocr/lab/llm`).
- Image tokens per crop (estimate from the sizes): v1 ~9.3k, of which the 2x hint image ~6k; v3 ~14.4k; v5 ~23.6k per call of 4 crops.
  The 2x hint image is the largest input cost: a lead for 3.1.3 and 3.1.5.
- The permission classifier refused the subagent the run of `run_all.sh` (it was told to stop on a refusal); the orchestrator runs it at
  02:25 CET, after the 5-hour window resets (meter at 100 % at 22:00).
- 3.1.1 fixed the `ctx` of 9 dev crops (clef changes inside the línea; 3 truths changed too). e00c on dev measured again, run
  `phase31-e00c-dev-m31b`: 0.442 / 0.877 / 0.835 (strict unchanged 0.315 / 0.748 / 0.913); exactly those 9 readings differ from `-m31`.
  Hints and the scorer now read `-m31b`; the pick rule still reads `-m31` (the 20 crops stay as picked; 1 of them, chopin etudes p0095
  l5 c1, has the new ctx). Inputs rebuilt, the proof again 0 differences on 69 samples.
- The user (2026-12-07, ~22:30): no waiting for the Codex window; try OpenCode Go models with image input, first `qwen3.8-flash`, then
  maybe GLM (plain `glm-5.3` has no image input per the Go model list; `glm-5.3-flash` has). Go has no GPT-6.2 Sol or Terra (docs and
  `https://opencode.ai/inference/go/v1/models`: GPT models are GPT-6 Luna and GPT-5.6 Luna). Go usage: `GET
  https://opencode.ai/inference/go/v1/usage` (percent of the rolling 5-hour, weekly and monthly windows); the 5-hour limit is 20 % of
  each model's monthly allowance (qwen3.8-flash $30, glm-5.3-flash $60). Go was not connected on this machine at 22:30 (`opencode auth
  list`: DeepSeek with its own key, which is direct API billing and not used, and Hugging Face): the user connects it. Runner
  `lab/llm/opencode_vision.py` being built (Sonnet 5.5), same interface as `codex_vision.py`, refuses any model outside `opencode-go/`.

## 6. OpenCode Go models: pixel check (2026-12-07, ~23:00-23:45 CET)

Go connected by the user (`opencode auth login opencode`). Runner `lab/llm/opencode_vision.py` (`opencode run --standalone --format json
--archived -m opencode-go/<id> --agent vision -f img... -- "<prompt>"`, `OPENCODE_CONFIG` = a config in `lab/llm/` with every tool
denied, one-line system text, providers other than `opencode-go` denied; session deleted after the call). Fixed context ("Reply with the
word OK."): client as installed 8 071 input tokens, permissions cut 445, all cuts **273**; 2.5 s. OpenCode reports `cost: 0` for Go;
`OPENCODE_API_KEY` is not set, so the Go meter is not read: cost = tokens x the public prices of `inference/go/v1/models`.
Pixel check (same 3 train crops and prompt as Codex; truth mozart C5/B4/A4, debussy A3/A3/B3, schubert C5/A4,F5/C5):

| Model (Go) | answers | right | output + reasoning tokens | s per call | price in/out $/M | monthly allowance |
|---|---|---|---|---|---|---|
| qwen3.8-flash | C5/A4/G4, C4/C4/D4, D5/E4,E5/D5 | 1/9 | 5 208 to 16 614 | 83 to 236 | 0.15 / 0.47 | $30 |
| glm-5.3-flash | D5/B4/A4, B3/B3/C4, B4/G4,E5/B4 | 2/9 (mostly one step off) | 1 800 to 12 460 | 38 to 192 | 0.15 / 0.50 | $60 |
| gpt-6-luna | C5/B4/A4, A3/A3/A3, C5/F5/C5 | 7/9 | 760 to 2 919 | 1.8 to 16 | 0.10 / 0.50 | $15 |
| gemini-4-argon | C5/B4/A4, A3/A3/B3, C5/A4,F5/C5 | **9/9** | 18 to 335 | ~1 | 4 / 20 | $15 |
| (Codex) gpt-6.2-sol low | E5/B4/A4, A3/A3/B3, C5/A4,F5/C5 | 8/9 | 18 to 79 | 4 to 5 | | ChatGPT Plus |

Qwen with no image does not refuse: it invents pitches (C4/C4/G4; A3/G4,B4/B4). Plain `glm-5.3` has no image input. Qwen and GLM
dropped as readers (pixels not read); the 5-hour limit of a Go model is 20 % of its monthly allowance (Luna and Argon: $3).

## 7. The user's method: the OCR's geometry as text (2026-12-07, ~23:45)

The user: besides the image with the boxes, give the model in text the coordinates of everything the OCR detects (staff lines, bars,
heads with boxes, ledgers, stems, beams with slope and endpoints, signs, dots, digits, sizes), compact, so a model weaker in vision can
check its reading against the geometry. Built (Sonnet 5.5): `lab/llm/geom.py` from three sources (the 07 record of e00c, D2 detections
on the crop, the segmenter's línea JSON), crop pixels at 1x, no confidence numbers (research b: they hurt), `unsure` where two sources
disagree; v6 = v1 + geometry text, v7 = without the hint image. Run on gpt-6-luna (v1, v6, v7) and gemini-4-argon (v1, v6), cost guard
at 80 % of the 5-hour dollar limit computed from tokens.

### 7.1 Results on the 20 dev crops (severity metrics; `runs/phase31/trials/table-go.md`, `per-crop-go.csv`)

| row | acc | intra | notas | strict acc | strict intra | notas place | critical | crops no critical | in tok | reasoning | s/crop | $/crop |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e00c | .290 | .874 | .782 | .232 | .715 | .902 | 657 | 8 | | | | |
| Luna v1 | .348 | .852 | .746 | .261 | .683 | .769 | 621 | 9 | 8 973 | 3 466 | 28.1 | .0030 |
| Luna v6 | .362 | .877 | .773 | .261 | .737 | .906 | 628 | 10 | 12 898 | 3 062 | 26.8 | .0033 |
| Luna v7 | .493 | .838 | .724 | .391 | .687 | .855 | 765 | 12 | 7 773 | 3 741 | 30.5 | .0030 |
| Argon v1 | .710 | .850 | .724 | .652 | .809 | .887 | 598 | 15 | 7 549 | 35 | 13.2 | .0381 |
| **Argon v6** | .739 | **.935** | **.834** | .594 | **.893** | **.986** | **362** | 15 | 10 921 | 38 | 13.3 | .0524 |

- One crop dominates the totals: liszt early_and_late_works p0031 l4 c1 (cadenza with an ossia staff "Piano zu 7 Okt." and 8vb; e00c
  126 critical, every reader 84 to 117). Without it, critical: e00c 37, Argon v1 47 (debussy p0412 l4 c2 alone 39), **Argon v6 7 (better
  than e00c on 10 crops, worse on 0)**, Luna v1 50, Luna v6 37, Luna v7 64. Luna copies the hints (beethoven pc_ii p0046: e00c 17, Luna
  18, Argon 0). 20 crops: a direction, not a decision.
- Geometry text: 1 106 to 9 287 characters (median ~2 900); drawn back on all 20 crops and checked zoomed on 6 (3 fixes: stem x from the
  tip, beam ends extended, key-signature signs and D2 fingering dropped). Ledger lines derived from the staff step; head boxes fixed size.
- Spent: Luna ~$0.19 (1.3 % of its month), Argon $1.83 (61 % of a 5-hour window, 12 % of its month).
- Capacity (orchestrator's arithmetic): Argon v6 $0.052 per crop -> ~57 crops per 5-hour window ($3), ~290 per month ($15): Argon cannot
  read the whole dataset (1 534 crops); it can read the hard crops. Luna v6 $0.0033 -> ~900 crops per window, ~4 500 per month.
- Next (sent at ~23:40): Argon v7 (no hint image, to cut its cost), a pitch test of Luna with three prompts (why it misreads), v6 added to
  the Codex run of 02:25 (order v1 v6 v2 v3 v5 v4).

### 7.2 Second round (2026-12-07, ~23:40): Argon v7, the Luna pitch test, MiniMax M4, the Go limit

- **Argon v7** (geometry text, no 2x hint image): stopped by the cost guard at 15 calls ($2.49 in the window); 14 crops answered. Same 14
  crops, critical without liszt p0031: e00c 33, Argon v1 44, v6 6, v7 8; better/worse than e00c 9/0 for v6 and v7; $/crop v1 .039, v6
  .049, v7 .041 (input 7.9k: the hint image is not Argon's main cost). v7 ~ v6 at 16 % less.
- **Luna pitch test** (`lab/llm/pitch_test.py`; first 3 columns of every staff of the 20 crops, 163 heads; clean crop only; 80 calls,
  $0.115): P0 pixel prompt 104/163 heads (64 %); P1 + a written method 103 (errors move to 2+ steps off); **P2 + the STAVES and HEADS
  lines of the geometry text 143 (88 %)**, reasoning 3 134 -> 1 627 tokens, 23.9 -> 13.4 s; P3 = P2 + e00c's pitch 148 (91 %). P0 errors:
  one step off 26 (10 on ledger heads), 2+ steps 20, extra head 13, missing chord head 6. So Luna's pitch errors are geometry, and the
  geometry lines fix most of them; in the full annotation (v6) Luna still copied the hints' structure, so the gain did not show there.
- **MiniMax M4** (Go, $0.8/$3.1 per M, $15/month): mozart C5/B4/A4 right, debussy B3,D4/B3,D4/C4 wrong (3 of 6); 5 153 and 14 050
  reasoning tokens, 67 and 179 s, $0.017 and $0.044 per call: dropped.
- **The Go 5-hour limit**: the third MiniMax call got `provider.go-limit` "OpenCode Go 5 hour usage limit reached" with ~$0.06 spent on
  MiniMax, while the whole account had spent ~$3 in the window (Argon $2.49, Luna ~$0.5, rest cents). So the 5-hour limit seems to be
  account-wide (~$3?), not per model: asked the user to read the console (no `OPENCODE_API_KEY` to read it ourselves).
- Codex run of 02:25: `run_all.sh` order v1 v6 v2 v3 v5 v4, 22 calls each at most, meter stop at 80 %.

### 7.3 Haiku 5.5 as the reader (v6 inputs, 20 Claude Code subagents, one crop each; the user's request)

The user stopped using Go for the mixed reader (Go meter at 41 % weekly and 21 % monthly after this evening) and asked whether Haiku
does better than Luna. 20 Haiku 5.5 subagents read the v6 inputs (the same prompt text, the three images opened with the Read tool),
answers in `runs/phase31/trials/v6-haiku-5-5/`. The user asked never to launch such a wide fan-out again without asking (memory saved).
Scored after 3.1.1's latest severity rule (`table-haiku.md`, `per-crop-haiku.csv`; the e00c row moved to 0.536 / 0.908 / 0.830):

| 20 crops | acc | intra | notas | strict acc | strict intra | notas place | critical | crops no critical | critical w/o liszt | better/worse vs e00c |
|---|---|---|---|---|---|---|---|---|---|---|
| e00c | .536 | .908 | .830 | .232 | .715 | .902 | 406 | 13 | 30 | |
| Luna v6 | .536 | .908 | .833 | .261 | .737 | .906 | 384 | 13 | 33 | 2 / 3 |
| Haiku v6 | .565 | .915 | .856 | .362 | .833 | .934 | 358 | 12 | 28 | 5 / 3 |
| **Argon v6** | **.841** | **.990** | **.997** | .594 | .893 | .986 | **23** | **17** | **6** | 6 / 0 |

Haiku ~ Luna ~ e00c on what is played: neither weak model fixes the hints. (A first count with 19 answers gave Haiku 103 critical:
the missing answer counted as all wrong.) Argon v6 is the only reader here that removes most critical errors.

### 7.4 Plan for the Codex window of 02:25 (the user, 2026-12-08)

Only Sol with coordinates (v6), one call at a time (`trials.py --jobs 1`, new option), the least reasoning: the model list of Codex has
`low` as Sol's lowest effort; a one-call probe of `minimal` first, `low` if refused (`--effort`, new option). Progressive: 3 crops, read
the meter (% of the 5-hour and weekly windows per crop), then the other 17 if the share per crop allows. The ChatGPT plan is Plus ($20),
not Pro ($100): short limits. v1-v5 on Codex are not run unless the meter shows room.

## 8. 3.1.2.3 Sol on Codex (2026-12-08, 11:42-11:53 CET): v6 and v1, one call at a time

- `minimal` effort refused by the API for gpt-6.2-sol ("Supported values are: low, medium, high, xhigh, max"): effort `low`.
- Meter before: 5-hour 3 %, weekly 20 % (plan plus). v6 (20 crops, `--jobs 1`): 5-hour 3 -> 10 %, weekly 20 -> 21 %; v1 (20 crops):
  10 -> 16 %, 21 -> 22 %. **~0.35 % of the 5-hour window and ~0.05 % of the weekly per crop.** v6: 11 412 input, 358 output, 73
  reasoning tokens, 11.5 s per call; v1: 9 551 input, 440 output, 13.3 s. No repair call, no invalid answer.
- Results (20 dev crops, the latest severity rule of 3.1.1; `runs/phase31/trials/table-sol.md`, `per-crop-sol.csv`, `table-v6.md`):

| 20 crops | acc | intra | notas | strict acc | strict intra | notas place | crops no critical | critical (sum) | better/worse vs e00c |
|---|---|---|---|---|---|---|---|---|---|
| e00c | .536 | .908 | .830 | .232 | .715 | .902 | 13 | 100 | |
| Sol v1 (try 2's prompt, new route) | .754 | .926 | .910 | .594 | .837 | .989 | 16 | 36 | 5 / 1 |
| **Sol v6 (+ geometry text)** | **.841** | **.990** | **.997** | **.623** | **.899** | **.995** | **17** | **6** | 6 / 0 |
| Argon v6 (Go) | .841 | .990 | .997 | .594 | .893 | .986 | 17 | 6 | 6 / 0 |
| Haiku v6 | .565 | .915 | .856 | .362 | .833 | .934 | 12 | 86 | 5 / 3 |
| Luna v6 (Go) | .536 | .908 | .833 | .261 | .737 | .906 | 13 | 93 | 2 / 3 |

  (Sol and Argon v6 give different answers, checked per crop and by file; liszt p0031 now 0 critical for both under the new truth, where
  the ossia staff is not played.)
- **The geometry text is the lever**: Sol v1 -> v6, critical 36 -> 6, notas .910 -> .997, intra .926 -> .990. Strong vision models
  (Sol, Argon) use it; weak ones (Luna, Haiku) do not (they stay at e00c's level).
- Capacity of Sol v6 on ChatGPT Plus: ~230 crops per 5-hour window at the 80 % stop, ~1 600 per week (weekly meter, 80 %); a 10-page
  piece (~200 crops) ~70 % of one window and ~10 % of a week. Argon v6 the same quality at $0.05 per crop on Go (~57 crops per window).
- Not run: v2 (greyed margins), v3 (tiles), v4 (Terra), v5 (4 crops per call). v6 already reaches 17 of 20 crops with no critical error
  and the user asked for a careful use of the Plus window; they stay ready (`run_all.sh`) for 3.1.3/3.1.5 if a round needs them.

## 9. Sol v6 and v1 on all of dev, then v6 once on val (2026-12-08, from 12:03; the user: spend the Plus windows)

- `lab/llm/run_until_done.py` (new): runs variants on a crop list, 3 calls at once, stops at 97 % of the 5-hour window, sleeps until
  its reset and goes on (the weekly window is not a stop, by the user's word, except at 99 %). `trials.py --hints` (new) for the val hints.
- An e00c reading with the octave `-1` (`liszt rhapsodies p0116 l1 c2`) crashed the hints: `trials.ann_text_of` now treats a reading
  that does not parse as no reading.
- D2 detections for all 150 dev and 243 val crops (CPU). e00c on val with 3.1.1's fixed ctx: run `phase31-e00c-val`, 0.571 / 0.908 /
  0.885 (strict 0.403 / 0.796 / 0.916; 695 samples).
- **Sol v6 on all of dev** (150 crops, 604 samples; 133 calls, 3 repairs; 5-hour window 16 -> 59 %, weekly 22 -> 29 %):

| dev, 150 crops | acc | intra | notas | strict acc | strict intra | notas place | critical | minor | crops no critical |
|---|---|---|---|---|---|---|---|---|---|
| e00c | .561 | .899 | .848 | .326 | .753 | .913 | 3 053 | 5 299 | 97 |
| **Sol v6** | **.720** | **.974** | **.973** | **.495** | **.889** | **.974** | **554** | **2 727** | **117** |
- **Sol v1 on all of dev** (130 + 20 crops; the 5-hour window reached 97 % at 12:21, the driver slept to 13:02 and finished): run
  `phase31-sol-v1-dev` **0.712 / 0.966 / 0.964** (strict 0.520 / 0.896 / 0.977), 733 critical. Sol v6 as a bench run
  `phase31-sol-v6-dev`: **0.720 / 0.974 / 0.973** (strict 0.495 / 0.889 / 0.974).
- **Keep rule v1 -> v6 on dev: DROP.** notas +0.92 points (73.3 % of 2 000 resamples above 0; needs 95 %), accuracy +0.83 (61.0 %),
  intra +0.75 (77.1 %); `ruido` (67 samples) loses 4 samples of accuracy. So the 20-crop result (critical 36 -> 6) was mostly the small,
  hard-weighted sample: **the geometry text helps Sol a little, not significantly**. (v6 against e00c: KEEP, 100 % of the resamples.)
- Correction of section 8 and of the ranking (item 1): the geometry text is a measured lever for weaker readers' pitches (Luna pitch test)
  and on 20 hard crops, not a proven gain for Sol on dev.
- The val run of v6 was stopped before its first call (plan 2.4: a candidate goes to val only after it wins on dev).
- The window of 13:02-18:02 goes to two dev variants against the clean dev baseline v1: v2 (greyed margins, against invented heads) and
  v3 (one 2x tile per pentagrama). The crop whose compases do not fit the geometry (schumman piano_works_3 p0113 l4 c1) gets the v1
  inputs in both. Driver log `runs/phase31/dev-run-v2v3.log`.

## 10. Sol v2 and v3 on all of dev; v3 wins, goes once to val (2026-12-08, 13:06-18:11)

- Driver `runs/phase31/dev-run-v2v3.log`. v2: 150 crops, 151 calls, 1 repair, window 4 -> 71 % (~0.45 % a crop). v3: 74 crops to 98 %
  at 13:23, slept to the reset (18:04), 76 more crops (79 calls, 3 repairs). Weekly 36 -> 50 %. Mean tokens per call (input / output /
  reasoning): v1 9 090 / 358 / 125, v6 10 786 / 318 / 86, v2 9 129 / 329 / 98, v3 11 708 / 334 / 103; ~11-12 s a call for all.
- v3 sends one 2x tile per pentagrama in place of the clean crop, and no geometry text (it is built on v1, not on v6).

| dev, 150 crops, Sol low | acc | intra | notas | strict acc | strict intra | notas place | critical | minor | crops no critical |
|---|---|---|---|---|---|---|---|---|---|
| v1 (baseline) | .712 | .966 | .964 | .520 | .896 | .977 | 733 | 2 561 | 117 |
| v6 (geometry text) | .720 | .974 | .973 | .495 | .889 | .974 | 554 | 2 727 | 117 |
| v2 (greyed margins) | .738 | .965 | .960 | .515 | .878 | .962 | 788 | 2 760 | 118 |
| **v3 (a tile per pentagrama)** | **.747** | **.976** | **.978** | **.538** | **.900** | .973 | **456** | **2 411** | **119** |

- **Keep rule against v1 (dev, 2 000 resamples):** v3 **KEEP** (notas +1.45 points, 97.4 % above 0; accuracy +3.5, 94.2 %; intra +0.98,
  94.9 %; no section of 30+ loses); v2 DROP (notas -0.36 points, 39.4 %); v6 DROP (section 9). v3 against v6: DROP (notas 72.1 %), so
  v3 is not proven better than v6, only better than v1.
- Small sections (not used by the rule): v3 octavas notas .942 -> .984, densidad .981 -> .990; v2 loses tresillos (-4.6) and octavas (-3.0).
- **v3 goes once to val** (plan 2.4), hints = e00c on val (`phase31-e00c-val`; 4 crops without a reading get none). 243 crops, started
  18:12 at 42 % of the window; the rest after the reset of 23:05. Log `runs/phase31/val-run-v3.log`, answers `trials/val-v3`.
- Per crop against v1 (critical errors): v6 better on 5 crops and worse on 6; v3 better on 7 and worse on 4; 4 of the better crops are the
  same. A few crops hold most of the critical errors. Taking the better of v3 and v6 crop by crop would give 359 critical, an upper
  bound. Open for 3.1.3 / 3.1.5: tiles and geometry text together (v3 + v6), not run.
- `trials.build_crop`: the docstring went back to the top (the v1 fallback of v2/v3 had been put above it).
- **With 3.1.3's post step** (`lab.llmview.post`: a head written twice folded, line-start clefs added; code only, no calls), applied to the
  same dev answers (runs `phase31-sol-<v>-post-dev`, answers in the session scratchpad):

| dev, Sol low + post | acc | intra | notas | strict acc | strict intra | notas place | critical | minor | crops no critical |
|---|---|---|---|---|---|---|---|---|---|
| v1 + post | .889 | .985 | .982 | .636 | .921 | .992 | 356 | 2 330 | 136 |
| v6 + post | .877 | .989 | .987 | .593 | .909 | .986 | 258 | 2 556 | 135 |
| v2 + post | .871 | .982 | .977 | .604 | .901 | .976 | 438 | 2 565 | 134 |
| **v3 + post** | **.906** | **.995** | **.996** | **.659** | **.926** | .987 | **90** | **2 180** | **138** |

  Keep rule: v3 -> v3 + post KEEP (100 % on all three); v1 + post -> v3 + post **KEEP** (notas 95.0 %, just at the line; intra 94.8 %);
  v6 + post -> v3 + post DROP (notas 91.9 %); v1 + post -> v6 + post DROP (notas 64.5 %; ruido loses). The post step changes 21-22 of
  150 crops. **v3 + post passes the target notas 0.99 on dev.** The val run of v3 gives v3 and v3 + post from the same calls.
- v8 (v3 + the geometry text, `trials.py --variant v8`; 20 v3 prompts are byte for byte the same after the change) is queued on dev after
  the val run, in the window of 23:05 (log `runs/phase31/dev-run-v8.log`).

## 11. Sol v3 once on val (2026-12-08, 18:11-23:15)

- 243 crops; 129 before the 5-hour window reached 97 % (18:3x), then the driver slept to 23:05 and did the other 114 (115 calls, 1
  repair). Weekly 57 -> 73 %. Two crops whose compases do not fit the geometry got the v1 inputs (rachmaninoff concerto 3 p0010 l6 c1,
  p0018 l3 c1). Runs `phase31-sol-v3-val` and `phase31-sol-v3-post-val` (3.1.3's post step on the same answers: 28 crops by dedupe, 9 by
  line start). Baselines with the post step made the same way: `phase31-mixed-try2-hints-val-m31-post`, `phase31-mixed-m5-judge-val-m31-post`.

| val, 243 crops, 695 samples | acc | intra | notas | strict acc | strict intra | notas place | critical | crops no critical |
|---|---|---|---|---|---|---|---|---|
| e00c | .571 | .908 | .885 | .403 | .796 | .916 | 2 229 | 142 |
| try2 (Phase 4, one call) | .757 | .972 | .964 | | | | | |
| **Sol v3** | **.816** | **.976** | **.970** | .637 | .905 | .973 | 600 | 196 |
| try2 + post | .824 | .986 | .981 | | | | 382 | |
| m5 + post (several calls and a judge) | .849 | .989 | .987 | | | | 267 | |
| **Sol v3 + post** | **.896** | **.988** | **.983** | .688 | .916 | .986 | 305 | 215 |

- Keep rule on val: try2 -> v3 KEEP (accuracy +5.9, 99.2 %; notas +0.6, 86 %); try2 + post -> v3 + post KEEP (accuracy +7.2, 100 %;
  notas +0.2, 70 %); m5 + post -> v3 + post **DROP** (notas -0.42 points; accuracy +4.8, 97.8 %); v3 -> v3 + post KEEP (100 %).
- So on val Sol v3 + post is the best single-call reader (accuracy .896), but its notas .983 does not reach 0.99 and stays under m5 + post
  (.987, several calls per crop). The dev .996 did not hold (dev 150 crops is easier and smaller than val).
- v8 started by itself after val (the queue) and was stopped at 23:15 before its first call, waiting for the user's yes.
