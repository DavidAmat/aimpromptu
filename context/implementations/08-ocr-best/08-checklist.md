# 08. The best OCR of piano sheets: checklist

Plan: [`08-plan.md`](08-plan.md). One box per task; a box is ticked only when the task is verified.

## Before Phase 1
- [x] 0.1 The PDFs of the Mac's `~/Desktop/partituras/` copied to `/mnt/ssd2/aimpromptu/ocr/partituras/` (the user; 271 PDFs, 980 MB, 9 composers, 2026-11-29)

## Phase 1: Pages, lines and compases (Opus 5.5)
- [x] 1.1 PDFs checked; `aitu-backend/ocr/`, data folders and the gallery link `08` created
- [x] 1.2 Inventory of PDFs and pages; prints grouped
  - 44 prints; 1 297 pages of single Chopin pieces repeat pages of the `Chopin/archive/` books (`pages.csv` column `same_as`): 6 867 unique pages
- [x] 1.3 The segmenter: líneas, pentagramas extra, compases, boxes, línea context zone, order; `crop()`
  - JSON per línea also holds `key`, `clefs`, `time_sig` (for the transcribers of Phase 3); footnote staves are left out of every línea
- [x] 1.4 Visual check on 200 pages: 99.5 % líneas and 98 % compases right
  - Passed on round-c (200 pages never tuned on, seg-4): líneas 99.54 % (1092/1097), compases 99.33 % (5174/5209); after round-a (seg-1: 98.62 / 98.08) and round-b (seg-3: 97.04 / 97.96). 60 Opus checkers in all; Sonnet and Haiku were too weak as checkers
- [x] 1.5 Segmenter run on every page; time per page; counts by print
  - seg-5 on 8 164 pages: 7 889 with líneas, 275 no-staff, 0 errors; 44 747 líneas, 202 507 compases (unique pages: 37 906 and 173 188); median 0.50 s per page with 6 processes (0.47 s on one core). `counts-by-print.csv`; 19 title, photo, autograph or orchestral pages in `suspect-pages.csv`
- [x] 1.6 Tests on made-up pages; overlay gallery
  - 25 tests in `test_segment.py` and 44 in `test_segment_context.py` on made-up pages; 30 pages of round-c at http://192.168.0.112:8099/08/segmenter/index.html

## Phase 2: Annotation, drawing and metrics (Fable 5.2)
- [x] 2.1 Study of F1, `frames.check`, the engine and the printed sheet against sections 2.3 and 2.4
- [x] 2.2 `08-annotation-format.md`, parser, writer, validator, 20 examples; the test of an agent with no memory
  - 23 examples, each read twice (the second time blind, from sections 1 to 11 alone) and judged; the blind test added 15 sentences to the document; the pitch sign goes before the letter (`#F5`), unlike F1
- [x] 2.3 The second pass: sounding notes, grupos across bar lines, `notes.pmn`, F1 printed sheet
  - The notes of a pentagrama extra are in the sheet and not in `notes.pmn`; time where every pentagrama rests is lost (silencios are not annotated)
- [x] 2.4 F1 and the engine: bar lines, puntillo, tresillo número, sub-grupos, a note in two grupos, cross-pentagrama grupos, hollow heads filled, pentagramas extra, printed names and sign rules, new octava line, diff colors
  - Done in five steps (A, E1 to E4); every addition is for `printed=1` sheets, except the new octava line and the place of heads under it (every piece: 375 heads moved in 12 stored sheets, they were drawn an octave low); hollow heads on a grupo need no engine change (the second pass writes the figure of the grupo)
- [x] 2.5 The three metrics and the diff drawing; proof on itself and on 30 mutations
  - Only the two reds of the brief are drawn (a head at a wrong place, the stems and líneas gruesas of a wrong grupo) plus the missing heads; wrong signs, figures and marks are listed in words on the runner's page
- [x] 2.6 The benchmark runner and its HTML page
- [x] 2.7 The baseline adapter (the reader of 07 to annotations)
  - The 07 reader can never give: the kind of a bar line, the `~`, the pentagrama extra, the notas de adorno that close a trino (notes, section 2d)
- [x] 2.8 Backend suite, golden files explained, gallery of the octava line and of 20 annotated crops
  - Suite in the container: 2573 passed, 1 skipped; no golden file changed. Octava page: 154 runs checked, all right after step E4. Examples: 23 instead of 20, each checked by Opus 5.5 against its final drawing (no difference left)

## Phase 3: The dataset (Opus 5.5)
- [x] 3.1 Prompts of the pattern finder and of the transcriber
  - `lab/prompts/` (prompts, `images.py` with zoom, `check_proposals.py`); `AITU_SEGMENTS_DIR` freezes one segmenter version per batch
- [x] 3.2 DeepSeek V4.1 Flash and Grok 4.7 tried on images through `cursor-agent`
  - Not used: through `cursor-agent` they get a text description of the image, not the pixels; pitches and bar lines wrong in every answer (`lab/pilot/cursor-vision.md`)
- [x] 3.3 The pilot: models × sections, effort levels, transcriber and pattern finder chosen per section
  - No model reached 19 of 20 (Opus high 50/60 crops, Sonnet high 44/60): one Sonnet high + one Opus high reading per crop, Opus judge on disagreement, Opus render check; finder Sonnet 5.5; Haiku and effort low out. 60 pilot crops accepted (223 samples)
- [x] 3.4 About 3 000 líneas selected over every print
  - 2 625 líneas of every print (pilot, batch 1, round A 1 200, test 300, round B 651 aimed at rare cases, test B 204); `lab/select_lineas.py`, `runs/phase3/pick_roundB.py`
- [x] 3.5 Pattern finders run; subsections filled
  - Sonnet finders, 6 líneas per call; plus subsections derived from the truths (`runs/phase3/derive.py`, `samples.py tag`). 70 of 100 subsections at their minimum; 30 short (407 samples, rare cases the PDFs barely hold) left for synthetic samples
- [x] 3.6 Transcribers run; every sample through agreement, decision, render and compare, audits
  - The user's choice (2026-11-30): Sonnet only (two readings, judge, render check-and-fix); the Opus audits are replaced by the user's review, and Opus fixes only the crops marked "mal". 1 533 crops, 3 807 accepted samples (171 test crops)
- [x] 3.7 Splits frozen; baseline of 07 measured on val
  - `dataset/samples/splits.csv` by `lab/make_splits.py` (test = test PDFs; train/val by page group with `same_as`, hash, ~80/20): train 1 102, val 261, test 171 crops. Baseline07 on val: accuracy 0.316, intra-muestra 0.775, notas 0.905 (692 samples)
  - Final (2026-12-05, every truth after the reviews): splits unchanged; baseline07 on val 0.329 / 0.786 / 0.910 (695 samples, 243 crops)
- [x] 3.8 Review page for the user; every mark fixed with its cause (HUMAN INTERVENTION)
  - The user reviewed rounds 1 to 3 and the 104 truths changed by the Opus re-reading of the 479 risky crops; 229 "mal" marks fixed or rejected; crops the user found too hard removed. Dataset: 3 795 accepted samples; 31 subsections short (one more than in 3.5: `numero-con-corchete`, by the user's rule on numbers)

## Phase 3.1: A critical second look (Opus 5.5, one orchestrator per subphase; plan [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md))
### Subphase 3.1.1: The truth and the metrics
- [x] 3.1.1.1 The anatomy of the red: kinds of difference, critical or not, share from the cascade
  - Done by code on all 243 val crops (`lab/truth_audit/anatomy.py`), not by Sonnet readers on 60: try2 151 right / 16 minor only / 76 critical; about half of the red rows are minor, the cascade is 9 % of the head rows
- [x] 3.1.1.2 The truth audit: 80 val crops read blind by Opus 5.5 and GPT-6.2 Astra; share of wrong truths
  - 35 crops read by both (Opus and Astra), 45 + 15 by the user on the review page (the user's choice: cheaper); try2-critical crops: 29 % wrong truths (23 % critical), the rest 0 of 15; Codex quota (Plus) stopped Astra at 31 readings
- [x] 3.1.1.3 Wrong truths fixed; same check on crops of the same kind
  - 11 val truths fixed (+7 dev/train/test); main cause the finder's ctx (clef changes in the línea): ctx checked on every val and dev crop, 46 given ctx lines fixed; 5 val crops left with open sign doubts
- [x] 3.1.1.4 Severity table coded (no cascade; red critical, orange minor), with tests
- [x] 3.1.1.5 "notas" checked against the user's goal (head and figure)
  - notas now asks place, sign, figure, puntillos and adorno-or-not: it goes down on every run (try2 0.965 -> 0.947)
- [x] 3.1.1.6 Keep rule checked with a bootstrap and written as final
  - Final rule leads on notas (`lab/experiments/keep_rule.py`); on the fixed truths and the user's severity: try2 0.757 / 0.972 / 0.964; m5 kept over try2 (0.790 / 0.977 / 0.971), m3 dropped
- [x] 3.1.1.7 dev split; every earlier val run measured again
- [x] 3.1.1.8 Check of 10 diffs by an Opus agent with no memory
  - Done by a Sonnet agent (the user's cost rule) on 16 crops: no wrong color; grace-note figures made minor; mark items (clef, key, bar) are listed in words, not drawn
### Subphase 3.1.2: Research and the route to GPT-6.2
- [x] 3.1.2.1 `codex exec` runner: pixel check, token log, fixed context cut
  - Fixed context 19 450 -> 1 113 input tokens per call (Cursor: 62 000 to 73 000); 4 to 5 s per short call; 8 of 9 pitches right; the meter read with no call. The account is ChatGPT Plus, not Pro: a 5-hour window was filled on 2026-12-07
- [x] 3.1.2.2 Web research: vision LLMs on notation, prompting, cheap calls, fast head detectors
- [x] 3.1.2.3 Small trials on 20 dev crops (prompt, greyed margins, tiles, Terra, 4 crops per call)
  - Widened by the user to OpenCode Go models, Haiku and the OCR's geometry as text (v6): Sol v6 critical 36 -> 6, notas .910 -> .997 against Sol v1; Argon v6 equal; Luna, Haiku, Qwen, GLM, MiniMax dropped as readers. v2 to v5 built, not run (v6 leaves 3 of 20 crops with a critical error; Plus window kept)
- [x] 3.1.2.4 `phase-3.1/research-ranking.md`
### Subphase 3.1.3: An annotation the LLM reads well
- [x] 3.1.3.1 Format rules ranked by the LLM errors they cause
  - Done by code on every critical difference (`lab/llmview/rules_rank.py`): one head with two stems written twice (4.1 ignored stem, 5.4 `=`) is 35 % of Sol's critical rows in every run
- [x] 3.1.3.2 The LLM view and its converter, round trip on every train truth
  - Round trip on all 1 421 truths: 0 critical; the view saves only ~29 output tokens per crop (images and geometry text are the cost)
- [x] 3.1.3.3 The edit form (a list of edits on layer 1's reading)
  - D16 on dev60: 0.745 / 0.981 / 0.976 (left-bar insertions removed), 248 critical against B16's 52: DROP; a correction of e00c keeps e00c's errors.
- [ ] 3.1.3.4 Prompts compared on dev; the best once on val
  - Dev done (rounds 1-2): B16 wins (one image, 16 px per staff space, full `.ann`, post); val243 pass ready (`runs/phase31/llmview/val/go.sh`), waits for the weekly Codex window (72 %, reset 2026-12-14).
- [x] 3.1.3.5 Format change, only if a rule of the format is the cause
  - No format change: code folds the reader's form (`dedupe.py`: try2 val notas .964 -> .981, m5 .971 -> .987, no truth changes) and adds the line-start clefs (`linestart.py`); three format edges written in `08-annotation-format.md`
- [x] 3.1.3.6 One image per call: líneas read in order, the ctx in force as text, smaller images (the user, 2026-12-08)
  - One clean image at 16 px per staff space: -36 % credit per call, same notas on dev60; the ctx chain (`ctx_after`) proved on 130 pairs; dev and val use the given ctx (crops are not consecutive)
### Subphase 3.1.4: Layer 1: every notehead, fast
- [x] 3.1.4.1 Where the heads are lost, by cause
  - About 80 % of D2's val gap is the place (the segmenter's lines off the ink, ledger heads +-1), not the detection: lines shifted onto the ink give F1 0.972 -> 0.984; real misses under 5 % of the rows
- [x] 3.1.4.2 Heads F1 0.99 on val
  - D3L + `layer1_staff`: val 0.991 (D2 with the segmenter's lines 0.972): staff lines refit on the ink, ledger lines counted, labels re-aligned and snapped to the staff lattice; the detection was never the problem
- [x] 3.1.4.3 Calibrated confidence per head and per grupo
  - Logistic per head and per tip, fitted on dev: val ECE 0.085 -> 0.005; strict head threshold: 6.8 % unsure, sure heads 0.997 precise; routing rule: 48 % of val crops sure, 4 of them with an error
- [x] 3.1.4.4 The duration check (second pass and time signature)
  - The segmenter gives only a flag for the time signature, not its value: fail / unknown / ok; try2 val fail recall 6 % (40 % with unknown), e00c 21 % at 4 % false alarms; a router signal for 3.1.5, not a proof
- [x] 3.1.4.5 Layer 1 without the 07 reader
  - Built (`lab/ocrs/layer1.py`), not kept: val 0.384 / 0.892 / 0.880 against e00c + e04 0.560 / 0.908 / 0.885 (lone-stem figures, clef changes, octavas, trinos); the hybrid (07 structure + D3L heads) gains notas +2.35 but fails the section rule (`adorno`); layer 1's annotation stays e00c + e04
- [x] 3.1.4.6 Speed and size: a page in 2 s on the GPU; CPU time and memory measured
  - Network path 0.87 s GPU / 4.4 s CPU per page (36-160 MB GPU); the kept layer 1 needs the 07 reader (3.6-8.5 s GPU, 44 s CPU): 2 s only with the 07-free path, which loses accuracy
### Subphase 3.1.5: The mixed reader: robust and cheap
- [ ] 3.1.5.1 Hints of the new layer 1, unsure items marked
- [ ] 3.1.5.2 Routing: sure crops skip the LLM; repair call on a failed check
- [ ] 3.1.5.3 Narrow questions on disagreements
- [ ] 3.1.5.4 Tokens per crop; the cheapest model that keeps the metrics
- [ ] 3.1.5.5 The loop and its stop; the reader frozen
- [ ] 3.1.5.6 Check of 15 val crops by an Opus agent
### Subphase 3.1.6: The final predictions and Phase 5's start
- [ ] 3.1.6.1 The user's OK for the final run (HUMAN INTERVENTION)
- [ ] 3.1.6.2 The frozen reader on train, dev, val and test (test read once)
- [ ] 3.1.6.3 The final report and the review page for the user
- [ ] 3.1.6.4 Phase 4 closed as replaced; W5b ready

## Phase 3B: A granular dataset and one detector per casuística (Opus 5.5; plan [`08-plan-phase-3B.md`](08-plan-phase-3B.md))

### 3B.1 The granular dataset
- [x] 3B.1.1 categories.yaml and the sample format, with a validator and tests
  - `lab/granular/schema.py` (validator + CLI), 21 tests; the sample rules in `dataset/granular/README.md`; label `picado` added
- [x] 3B.1.2 the OCR of today on every pasajes train and dev crop
  - `lab/granular/run_ocr.py`: 1 020 crops with a truth in 385 s (0.38 s a crop, net 0.25 s), 1 failure; same JSON as the viewer on dev (checked)
- [x] 3B.1.3 the matcher of truth and OCR boxes
  - `match.py` + `marks.py`, 42 + 19 tests; train: grupos 2 276 full / 205 failed, claves 686, armadura 432; silencio candidates 995 (about 88 % real by a code filter), not 1 900
- [x] 3B.1.4 the Haiku pilot on 25 grupos (gate G1)
  - Haiku 10/25 -> dropped (the user); GPT-6.2 Sol low 23/25 on the same tiles; the user's G1 review: one línea-gruesa box per grupo, every head has a palo
- [x] 3B.1.5 the Haiku labels at scale (failed grupos, silencios)
  - Done by Sol (low) instead of Haiku: 995 silencio candidates -> 930 silencios, 43 ligaduras, 22 other; grupo failures left out (no head or no palo in the ink: Sol cannot place them)
- [x] 3B.1.6 tiles, boxes on the ink, rasgos, splits
  - `lab/granular/tiles.py`: 5 769 samples (4 378 / 696 / 695) from 12 102 full records, 0 validator errors; silencios added in 3B.1.5; `muy-juntas` off (gap not measured on real tiles)
- [x] 3B.1.7 the review page (grid of 3 columns, port 8103)
  - `lab/granular/review.py` + `review_static/`, 9 tests; sets `main` and `pilots/<name>`; marks per set in `reviews.jsonl`
- [x] 3B.1.8 the orchestrator's check and the user's review (gate G2); granular 1 frozen
  - G2 first pass (2026-12-09): palos and grupos rejected by the user; rework in notes section 5
  - [x] systems.py (the band of the crop's own system), with tests
  - [x] palos strict (Opus 5.5 subagent A + Sonnet workers): code checks at 0, the user's marks fixed
    - Palos with a white row 1 057 -> 0; a broken print is rejected, never bridged (395 units lost)
  - [x] grupos and the red box (Opus 5.5 subagent B + Sonnet workers): code checks at 0, the user's marks fixed
    - Beams as parallelograms (`polys`), white in a red box 182 -> 0; 2 969 -> 2 673 grupos in the pool
  - [x] `texto` label, the whole `tr`, the octava pack
  - [x] rebuild, contact sheets checked, G2 again
    - 6 506 samples; the user likes all but the alteraciones (2026-12-10)
  - [x] alteraciones: every box whole, centred and tight on its sign ([`08-phase3B.1-alteraciones-prompt.md`](08-phase3B.1-alteraciones-prompt.md)), G2 again for them
    - Done 2026-12-10 by a segmentation network of our own (`lab/granular/alteraciones.py`), the armaduras' signs too; the user's OK
  - Granular 1 frozen: 6 431 samples (train 4 855, val 777, test 799)

### 3B.2 One detector per casuística
- [x] 3B.2.1 to 3B.2.5 Grupos (gate G3)
  - Detector done, granular test 232 of 236 (whole crops 404 of 440); the user's OK at G3 (2026-12-10); the viewer layer done in 3B.3.1.4
- [x] 3B.2.1 to 3B.2.5 Silencios (gate G3)
  - Detector done, granular test 103 of 104, reviewed by the user (2026-12-10); the viewer layer done in 3B.3.1.4
- [x] 3B.2.1 to 3B.2.5 Claves and Armadura (gate G3)
  - Detector done, granular test 182 of 187 whole crops (the 5 misses are wrong truths); the user's OK (2026-12-10, one miss fixed); the viewer layer done in 3B.3.1.4
- [x] 3B.2.1 to 3B.2.5 Octavas (gate G3)
  - Detector done, granular test 10 of 11 (the other is a wrong truth); the viewer layer done in 3B.3.1.4; the user's OK (2026-12-12)
- [x] 3B.2.1 to 3B.2.5 Alteraciones and Puntillos y números (gate G3)
  - Puntillos y números: detector done, granular test puntillos 144 of 146, numbers 11 of 22 (corrected after: 99 of 138 in folds over the train PDFs, no fingering); the user's OK (2026-12-11; a number only when it is sure: 88 of 138 in the folds, no fingering); the viewer layer done in 3B.3.1.4
  - Alteraciones: detector done, granular test 497 of 498 signs found (488 with the place right); the viewer layer done in 3B.3.1.4; the user's OK (2026-12-12). Puntillos y números: the second session
- [x] 3B.2.1 to 3B.2.5 Figuras sueltas (gate G3)
  - Detector done, granular test 120 of 125 (whole crops 495 of 505); the user's OK at G3 (2026-12-11); the viewer layer done in 3B.3.1.4 (notes: `08-implementation-phase-3B.2-b.md`)
- [x] 3B.2.1 to 3B.2.5 Notas de adorno and Otros (gate G3)
  - Notas de adorno: detector done, granular test 27 of 28 (whole crops). Otros (trinos): detector done, granular test 19 of 19. The user's OK on both (2026-12-11); the viewer layers done in 3B.3.1.4

### 3B.3 The reader from the detectors, and the LLM as a checker (3B.3.1 to 3B.3.4 at the same time)
- [x] 3B.3.1 One pass of all the detectors (the scene)
  - `scene-4` on granular val and train; the reader on val 0.8632 / 0.9896 / 0.9842 (first scenes 0.8316 / 0.9807 / 0.9730), 1.21 s a línea
  - [x] 3B.3.1.0 Phase 3B.2 committed
    - The user's review of Octavas (`octavas-nuevas`) and of Alteraciones (`alteraciones-nuevas`) done after: all good (2026-12-12)
  - [x] 3B.3.1.1 The first scenes, in the first hour
    - Contract `lab/granular/scene/README.md` adopted by 3B.3.2; val written (169 líneas, 190 crops, `scene-2`), train running; the segmenter's bar lines 199 of 203 right on val
  - [x] 3B.3.1.2 Conflicts between detectors
    - `scene/conflicts.py`: one owner per mark, orphans with their reason (66 on val, nearly all real notes with a missed palo), heads outside the pentagramas out; reader on val 0.8316 / 0.9807 / 0.9730 -> 0.8368 / 0.9822 / 0.9752
  - [x] 3B.3.1.3 Speed: 1.5 s a línea or less
    - 1.21 s a línea on all val (169 líneas in 204 s; pages in parallel, the enlarged Grupos read shared, `find_grupo` 5.8x faster with the same output); was 5.9 s
  - [x] 3B.3.1.4 The viewer layers
    - `lab/ocrview/scene_layers.py`: one layer per detector + orphans + dropped, the 190 granular val crops (165 added), http://192.168.0.112:8099/08/runs/ocrview/index.html#gv=1
- [x] 3B.3.2 The reader: scene to annotation
  - [x] 3B.3.2.1 The measure and the perfect scenes
    - 832 perfect scenes (val 190, 123 complete; train 642); 40 of 3 214 val heads estimated; the measure gives 1.0 on the truth against itself
  - [x] 3B.3.2.2 The reader
    - val perfect scenes (never tuned on): 0.984 / 0.9975 / 0.9975; of 9 critical rows 8 are faults of the perfect scenes, 1 the reader's (the order of grace notes after a trino)
  - [x] 3B.3.2.3 The real scenes of granular val
    - scene-1 of 3B.3.1: 0.8316 / 0.9809 / 0.9733 (complete crops 0.9024 / 0.9915 / 0.9879); critical rows: 78 the scene's (listed to 3B.3.1), 7 the reader's (none a general rule), 15 of estimated perfect boxes
- [x] 3B.3.3 The musical checks
  - [x] 3B.3.3.1 The planted errors (`checks/plant.py`) and the fixes (`checks/edits.py`), first: 3B.3.4 uses them
    - 8 kinds (the 7 of the plan + `bar`), 6 573 cases on train + val truths, `apply(planted, fix)` = truth in all; 3B.3.4 uses them
  - [x] 3B.3.3.2 The checks: annotation -> doubts
    - `checks/doubts.py`: 37 kinds in 3 rounds (octave pairs proposed by 3B.3.4), 23 sure; 1.4 ms a crop
  - [x] 3B.3.3.3 Measured on the truths of granular train + val: false alarms per compás, what each check finds, fixes right 99 of 100
    - Sure kinds find 25.2 % (train) / 24.7 % (val) of planted errors, FREQ-weighted (any kind 43-44 %); their union fires on 13.8 / 11.9 % of right compases; only the `same-head` fix is applied with no LLM (208/1 train, 54/0 val); place, a chord head and a missed sign stay for the LLM
- [x] 3B.3.4 The LLM as a checker
  - Kept: Sonnet 5.5, full pass + a second look at signs and adds + one call per sure doubt; real readings of granular val .832 / .981 / .973 -> .858 / .986 / .984 (critical 101 -> 65)
  - [x] 3B.3.4.1 The inputs (crop, a patch per compás and pentagrama with the heads boxed and numbered, the listing), the closed list of corrections, the runner, the score
  - [x] 3B.3.4.2 Pilot on 30 val crops with planted errors + 10 clean: errors fixed, right things broken (GPT-6.2 Sol low against Sonnet 5.5)
    - Sonnet v2: 27 of 30 fixed, 1 clean crop broken; Sol low broke right notes ~5 times as often and was throttled (429)
  - [x] 3B.3.4.3 One full compás against one doubt at a time (the doubts of 3B.3.3)
    - Doubts inside the full prompt: DROP (right figures changed); one call per sure doubt: kept (real 12 fix / 1 break)
  - [x] 3B.3.4.4 On the reader's real annotations of granular val
- [x] 3B.3.5 All together, pasajes val once (gate G4)
  - G4 reviewed (2026-12-12): not accepted; the user's faults go to Phase 3B.4 (`08-phase3B.4-prompt.md`). Measured: pasajes val once 0.751 / 0.968 / 0.948 (bench; GPT-6.2 Sol v3 + post 0.896 / 0.988 / 0.983): not beaten. Granular val 0.895 / 0.992 / 0.992, granular test once 0.824 / 0.978 / 0.971 (per crop). 872 Sonnet 5.5 calls
  - A head between the two staves goes to the staff its ledger lines reach (`scene-5`, the user's look at G4): granular val 0.8632 -> 0.8684 (reader); not in the once-measures

### 3B.4 The faults of G4, and a rendering that keeps the original's spacing (plan section 7; supervisors at the same time)
- [x] 3B.4.0 The shared base: scene-5 on granular val and train, pasajes dev scenes and readings, the runner of the rule checks
  - gval 0.8684 / 0.9900 / 0.9848, gtrain 0.7617, pdev (133 crops, the 17 granular test crops removed) 0.7594 / 0.9757 / 0.9521 (reader, per crop); `base4.posthoc` and `rules.run`
- [x] 3B.4.1 Pentagramas (a detector of five parallel lines) and the crops made wrong (listed, out of the measures)
  - A staff cut short by the segmenter is extended, footnote and ossia staffs added (gtrain critical 573 -> 497); 3 crops cut by the segmenter's línea box, out of the measures
- [x] 3B.4.2 Invented notas de adorno, small notes, silencios de fusa, puntillos on small notes
  - Invented adornos are marks on another note's palo (beam stubs, fingering, slur ends), not silencios de fusa (0 cases); post hoc step: gval critical 58 -> 54, gtrain 573 -> 563, pdev 176 -> 172, 0 crops worse
- [x] 3B.4.3 Dense passages: detectors on enlarged tiles with an overlap
  - Grupos detector on enlarged tiles (zoom from the small head size, overlap merged by palo) where small notes crowd: gtrain critical 573 -> 522, pdev 176 -> 128, gval unchanged, 0 crops worse; figuras and adornos not yet on tiles
- [x] 3B.4.4 Grupos and palos: faint palos inside a grupo, chords joined by a grupo
  - Post hoc step (restore, join, chord, extend, share, bridge): gval critical 58 -> 53, gtrain 573 -> 505, pdev 176 -> 136, no crop worse; the user's debussy p0351 chords joined
- [x] 3B.4.5 A head at a wrong place on a clean print: the cause traced step by step
  - The user's chopin crop was broken by the LLM checker, not the reader (a guard for 3B.4.7); main reader cause: a head beyond the last ledger line put one step too far (parity step: gval critical 58 -> 52, gtrain 573 -> 531, pdev bench 1 050 -> 989)
- [x] 3B.4.6 The spacing of the rendering: the original's x carried into the drawing, checked by our OCR on our rendering
  - Engine options off by default (the app unchanged): head x error gval 1.08 -> 0.08 staff spaces, pdev 1.68 -> 0.23; our heads network on our rendering agrees (gval 0.10)
- [x] 3B.4.7 All together (scene-6, checker), every rule check, gate G5 (reviewed 2026-12-13: "muy bien"; round 2 from its marks)
  - scene-6 + checker (no sign corrections, place guard) + same-head: gval critical 58 -> 40, pdev 176 -> 56 (bench 1 050 -> 374); G5 reviewed 2026-12-13: "muy bien", round 2 below; the 3 bad crops confirmed
- [x] 3B.4.8 Grupos and subgrupos (members of different figures in one grupo; staff lines are no líneas gruesas)
  - The user's 4 crops were read right by the reader and broken by the LLM checker: a guard refuses figure corrections the member's own ink contradicts (gval final 40 -> 33 critical, offline); ink step for member beam counts: gval 43 -> 40, gtrain 322 -> 315, 0 crops worse
- [x] 3B.4.9 Notas de adorno with zoom (ganchos, thin líneas gruesas of small grupos)
  - The adornos detector on enlarged tiles around every small head: the user's 3 crops equal the truth; gval 43 -> 41, gtrain 322 -> 319, pdev 75 -> 73, 0 crops worse
- [x] 3B.4.10 Smaller cases (fused seconds in chords, alteraciones of ornaments, spacing of the last notes)
- [x] 3B.4.11 All together again (scene-7), gate G6, pasajes val once with at most about 50 checker calls
- [x] 3B.4.12 Figuras: the wrong figures left (grupos and loose notes; one figure per palo)
  - voices, palos, ganchos, sub2, counts: gval 35 -> 33, gtrain 308 -> 253, pdev 70 -> 63, 0 crops worse
- [x] 3B.4.13 Puntillos and alteraciones (detectors, owners, the reader's rules of signs)
  - dot of an ignored stem, repeat dots, small signs, arpegio pieces, 4 reader switches: gval 35 -> 34, gtrain 308 -> 277, pdev 70 -> 59; 4 worse crops are truths against format 4.1
- [x] 3B.4.14 Heads missing or extra, and the frame (octavas, bar lines, claves, armaduras)
  - sameside, gap, keys, claves, octavas: gval 35 -> 29, gtrain 308 -> 275, pdev 70 -> 62, 0 crops worse
- [x] 3B.4.15 All together (scene-8), every rule check, gate G7
  - scene-8: gval 35 -> 26, gtrain 308 -> 190, pdev 70 -> 44 (bench 451 -> 287); G7 reviewed 2026-12-13: new measure rules, round 4
- [x] 3B.4.16a The measure after G7: no ligadura, a puntillo minor, a hollow head in a grupo = the grupo's figure
  - scene-7 -> scene-8 with the new measure: gval 30 -> 21, gtrain 256 -> 170, pdev 63 -> 43
- [x] 3B.4.16 Small notes and dense passages (Opus specialist): `fix/small/chain.py:step`; critical gval 21 -> 20, gtrain 170 -> 140, pdev 43 -> 22, no crop worse; liszt p0114 19 -> 3; notes `08-implementation-phase-3B.4.16.md`
- [x] 3B.4.17 Alignment and the symmetry of grupos (Opus specialist): stem-side columns (`COLUMNS_STEM`, off by default), critical rows unchanged (gval 21, pdev 43, gtrain 170), column rows 6/11/63 -> 4/4/55, symmetry broken 44/77/293 -> 36/58/243; p0016 chord back under La; notes `08-implementation-phase-3B.4.17.md`
- [x] 3B.4.18 All together (scene-9), the G8 page, gate G8 (approved 2026-12-13: "1 mal de las 10 primeras, me parece bien"). Done: scene-9 (critical gval 21 -> 20, gtrain 170 -> 140, pdev 43 -> 22, no crop worse), G8 page http://192.168.0.112:8104/g8-final/ (`lab/granular/scene9/page.py`)

## Phase 4: The OCR and the feedback loop (Fable 5.2; stopped 2026-12-07, replaced by Phase 3.1)
- [x] 4.1 Error map of the baseline on val
  - 2026-12-05: 370 rows on 156 of 157 wrong val crops (8 Sonnet readers), Opus audit of 20 rows (good enough to count by step) and 11 truth doubts (5 truths fixed). Structure after the heads is still the main error; new on val: normal runs read small, three-pentagrama líneas, the adapter's `~` and bar kinds (32 crops wrong only by them)
  - A first map on the 60 pilot crops (W4a; notes, section 5): accuracy 0.464, intra-muestra 0.874, notas 0.968; most errors come after the heads (líneas gruesas, the cut of the compás, figures on a grupo, tuplet numbers)
- [x] 4.2 State of the art report
  - Five reports in `phase-4/` (detectors, assembly, end-to-end, tools, training data) and the ranking in the notes, section 3; nobody reads the exact beam structure from the image, so that part is ours to build
- [x] 4.3 Design of the new OCR
  - 2026-12-05: two layers: the programmatic OCR (networks replace the 07 parts one by one) and the mixed reader (GPT-6.2 Sol with the OCR's findings drawn on the crop); the user allows the mixed reader in the app with the OCR as fallback (notes 9.13)
  - First draft in the notes, section 4 (W4a); final after the error map on val
- [ ] 4.4 Training data: synthetic pages, pseudo-labels, public sets
  - The generator of synthetic crops is built and measured (W4a; notes, section 6; set-a1 of 3 000 images); pixel labels on real crops and the public sets are not done
  - Moved to Phase 3.1, subphase 3.1.4 (2026-12-07)
- [ ] 4.5 The loop, with its log
  - Moved to Phase 3.1, subphase 3.1.4 and 3.1.5 (2026-12-07)
- [ ] 4.6 The dataset grows where the OCR fails (train and val only)
  - Moved to Phase 3.1, subphase 3.1.5 (2026-12-07)
- [ ] 4.7 Speed: a page in 2 s on the GPU; CPU time measured
  - Moved to Phase 3.1, subphase 3.1.4 (2026-12-07)
- [ ] 4.8 The stop; test read once; report and diff drawings for the user
  - Moved to Phase 3.1, subphase 3.1.6 (2026-12-07)

## Phase 5: The new OCR in the app (Opus 5.5)
- [x] 5.1 Study of the PDF job, printed sheet, note toolbox, cursor
  - `phase-5/5.1-study.md`; the cursor already crosses the extra space faster; `part_sheet/` loses `stem2`, staff 3 and the printed names at the first edit (fixed in 5.3)
- [x] 5.2 The new OCR in the backend; the old reader and its tie logic removed
  - Scene-9 as a copy of the lab in `aitu_backend/ocr/` (test: the copy equals the lab); app copy against the lab 4 of 4 líneas equal; a child process on the GPU or the CPU (cores 16-31); `omr/` and `tests/omr/` removed
- [x] 5.3 Bar line and grupo space with the cursor; name suggestions on click; choice of the main pentagrama
  - Tried on printed sheets made by the second pass from ground-truth annotations (`npm run check:printed-sheet`, 36 checks); on real OCR output in 5.5. `part_sheet/` now keeps `stem2`, staff 3 and the printed names through every edit
- [x] 5.4 The PDF choice visible
  - For every user (`state/pdfImport.ts` removed); the AI stays refused on a printed sheet
- [x] 5.5 Op. 2 and two other PDFs in the app; gallery (HUMAN INTERVENTION)
  - 7 pages read (Op. 2 p9-11, Nocturne Op. 9/2 p1-2, Schubert p6-7): 0 failed líneas, about 30 s a page on the GPU; gallery `gallery/phase5/real/`; the user looked at the three pieces in the app: "all good" (2026-12-13)
- [x] 5.6 Documentation; links check; merge at the user's word
  - `documentation/services/backend/pdf-reader.md`, `context/backend/pdf-reader.md`, the 07 README closed; links check clean for these files; merged into `master` at the user's word (2026-12-13)
