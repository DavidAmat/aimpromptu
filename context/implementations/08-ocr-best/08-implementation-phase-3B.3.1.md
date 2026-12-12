# 08. Phase 3B.3.1: one pass of all the detectors (the scene): implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 6.1. Orchestrator: Opus 5.5. Started 2026-12-12 (13:50 local). Only AI agents read this file.
Contract of the scene: `aitu-backend/ocr/lab/granular/scene/README.md`.

## 1. Decisions of the orchestrator
- 3B.3.1.0: Phase 3B.2 committed alone (`69390dcf`): `lab/granular/det/`, its tests (198 pass on CPU), the review sets (`dataset/granular/pilots/`), `reviews.jsonl`,
  `review.py` (field `order`), the 3B.2 notes, the plan and the checklist. Left out on purpose (not of 3B.2): the 3.1.3 work (`lab/llmview/`, `lab/mixed/prompts/`,
  `test_llmview*`, `lab/experiments/log.md`, `08-annotation-format.md`, `08-plan-phase-3.1.md`, `08-implementation-subphase-3.1.3.md`), the guideline moves, galleries,
  the loose `aitu-backend/*.png`.
- At the end, commit the shared `08-checklist.md` and `08-plan-phase-3B.md` whole: they hold the uncommitted lines of 3B.3.4 (its own commit 6078ba0b) too.
- **Left from 3B.2: the user's review of Octavas (`octavas-nuevas`) and of Alteraciones (`alteraciones-nuevas`).** Done 2026-12-12: all good.
- The scene is per **línea**; a crop scene is cut from it (never the detectors run on a crop). The reader (3B.3.2) adopted the contract as it is (2026-12-12) and
  reads the línea scene, cutting the compases of a crop itself: the index gives each crop's box in línea pixels.
- The scene holds decisions, not candidates: each detector's own final threshold.
- GPU: kb-compute claim `aimpromptu` taken 2026-12-12 12:59 UTC until 16:59 UTC, shared by the 3B.3 sessions; renewed by this session, never released while one works.

## 2. 3B.3.1.1 The first scenes
- One Sonnet 5.5 subagent: `scene/scene.py`, `run.py`, `crop_scene`, tests; val first, then train.
- One Sonnet 5.5 subagent: `scene/bars_measure.py`: the segmenter's bar lines against the truth's `bar` marks (val and train crops).

### 2.1 The bar lines of the segmenter (`scene/bars_measure.py`, `/mnt/ssd2/aimpromptu/ocr/granular/scene/bars-<split>.json`; numbers checked in the JSON by the orchestrator)
- Method: the truth's `bar` marks in order against the bars the format writes for the crop's compases (inner, the right one of the last compás, a left `repeat-start`; none
  for a `cont_next`), matched by the cheapest edit alignment. Proven: the truth against itself 0 errors; one bar removed, one kind changed, one bar added are each counted in every crop.
  Limit: a missing and an extra bar in the same crop cancel out (the truth has no x).

  | | crops | truth bars | right | wrong kind | missing | extra |
  |---|---|---|---|---|---|---|
  | granular val | 190 | 203 | 199 (0.980) | 2 (normal->repeat-start, final->double) | 2 | 0 |
  | granular train | 642 | 714 | 704 (0.986) | 4 | 6 | 0 |

- Missing on train: 2 real merged compases (beethoven sonatas_32 p0406 l7 c1, debussy p0383 l3 c1) and 4 in schubert sonatas_ii p0202 l1, where the segmenter's línea holds two
  stacked systems (a línea error). Val: the 2 missing are two `bar` marks with no column between (a double bar written twice?; mozart sonatas p0122 l5: `repeat-end`, `key`, `repeat-start`).
- So a bar-line detector is not needed now: about 1 bar in 100 is wrong; the reader takes the segmenter's bars. The truth is not consistent on a `repeat-start` that closes a compás.

### 2.2 The first scenes (format checked by the orchestrator on one val línea: every key of the contract, ids resolve, owners)
- The first val pass: 6.1 s a línea on the GPU (one línea after the other; a beethoven línea of 2 762 px: grupos 1.13 s, adornos 1.77, figuras 0.70, puntillos 0.23, the rest under
  0.14). Runs and thresholds in each file's `params`.
- Added to the contract on the reader's request (2026-12-12): `left` / `right` of the members of an adorno grupo; `members` / `heads` of a número.
- 3B.3.1.4 sent to a Sonnet 5.5 subagent (viewer layers from the crop scenes; granular val crops added to the viewer; no scene layer on pasajes val).

## 3. 3B.3.1.4 The viewer layers (Sonnet 5.5; `lab/ocrview/scene_layers.py`, `index.html`, `tests/test_granular_scene_view.py`, 7 tests)
- `cd aitu-backend && OMP_NUM_THREADS=2 PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.ocrview.scene_layers [--splits val,train]` (2 s, no detector run) writes `scene.json` + `extra.json`
  beside the built viewer; `all.json` untouched (an old `build.py` run overwrites it: run `scene_layers` again after). Link: http://192.168.0.112:8099/08/runs/ocrview/index.html#gv=1
- One layer per detector + huérfanas (magenta, on) + descartadas (off); filter "granular val (con escena nueva)": 190 crops (25 were in the viewer as pasajes dev, 165 added from pasajes train with
  their OCR of today from `granular/ocr/`). Pasajes val / test refused in code. Screenshot looked at by the orchestrator (chopin variations p0010 l3 c2): both layers on one crop, boxes on the ink.
- Seen there, for 3B.3.1.2: an orphan that is a real head of a grupo (a second beside the head of the same palo).

## 4. What the reader (3B.3.2) sees on the first real val scenes (its run `reader/runs/real-val-r1`, notas 0.963 against 0.998 on perfect scenes)
- Detector rows by kind: head:grupo 109 (18 crops; 56 in two crops), head:sign 45 (17 crops), head:size 39 (3 crops), head:figure 34 (13 crops).
- Looked at by the orchestrator: mozart piano_concerto_no9 p0006 l4 c1 (28 grupo rows): the scene is right except the FIRST member of a 29-note grupo of 64ths, counted with 3 líneas
  gruesas (32): the reader marks every head of the grupo, so one count = 28 rows; and 3 heads of that normal run marked `small`. chopin preludes p0055 l6 c3 (24 size rows): the heads ARE small
  (22-24 px wide against 30-32 on the same línea): the truth lacks `sm`; not a scene fault.
- The reader's measure is the scene's end measure on val (3B.3.2's numbers, its run `real-val-r5`): real scenes 0.8316 / 0.9809 / 0.9733 (complete crops 0.9024 / 0.9915 / 0.9879), perfect scenes
  0.9947 / 0.9983 / 0.9981. Critical rows of the scene 78 (head figure 34, head sign 18, head missing 10, head extra 7, puntillos 5, octava 3, key 1), of the reader 7. Minor of the scene: grupo
  membership 109, size 39, stems 6, number missing 5. Command (0.5 s): `cd aitu-backend && PYTHONPATH=ocr taskset -c 16-22 .venv/bin/python -m lab.granular.reader.measure --split val --scenes real --name <run>`;
  rows `/mnt/ssd2/aimpromptu/ocr/granular/reader/runs/<run>/causes.csv`. Every change of the scene is judged by it (and by the detectors' own measures).

## 5. The second round (2026-12-12, three Sonnet 5.5 subagents at once, each in its own files and trial folder under `granular/scene/trial-*`)
- Measure for every trial: `lab.granular.scene.measure_reader --root <trial folder> --name <run>` (the reader's measure with its `--scene-root`, 3B.3.2 commit 4441cbc8). Baseline `scene-2`:
  0.8316 / 0.9807 / 0.9730, 84 critical scene rows (`reader/runs/scene2-orch`). The shared folder changes only when the orchestrator promotes a trial.
- Patterns named by the orchestrator from drawings of the worst crops: P1 redondas of a chord read as blancas (a thin vertical line beside them taken as their palo; it does not even pass the outer
  head); P2 a count one too low at an end (first member of a run of 64ths: 3 líneas gruesas; 3 tremolo strokes on a palo read as 2 ganchos); P3 tiny alteraciones of a run in small print missed
  (liszt rhapsodies p0007 l3 c2); P4 heads of a footnote example printed under the línea, outside every pentagrama, read as notes at A0 (mozart sonatas p0129 l6 c1).
- (A) conflicts and orphans (`scene/assemble.py`, `conflicts.py`, `crop.py`, a detector cache `cache.py`; P4 there); (B) speed (`scene/scene.py`, `run.py`, the sharing arguments of
  `det/adornos/predict.py` and `det/figuras/predict.py`; output must equal `scene-2`); (C) detector faults P1-P3 and the rest of the 84 rows (`lab/granular/det/` except those two files).
- GPU claim renewed 2026-12-12 13:48 UTC until 19:48 UTC.

### 5.1 (A) Conflicts and orphans: done, promoted as `scene-3` (numbers run again by the orchestrator, run `conflicts-orch` / `scene3-shared`)
- `scene/conflicts.py` (rules switchable in `conflicts.ON`), `scene/cache.py` (the detectors' outputs of the 169 val líneas in `granular/scene/cache-val/`, GPU 18 min once; a rebuild of every
  val scene with the current assembly in 17 s), `assemble.py` version `scene-3`; 21 tests (`test_granular_scene_conflicts.py`).
- Reader measure: `scene-2` 0.8316 / 0.9807 / 0.9730 (84 critical scene rows) -> **`scene-3` 0.8368 / 0.9822 / 0.9752 (79)**; complete crops 0.9106 / 0.9937 / 0.9909. Most of the gain is
  `outside-pentagramas` (5 heads + 1 grupo of a footnote example, mozart sonatas p0129 l6; drawn by the agent). A first version that made every dropped head an orphan lost 0.01 of
  accuracy: its 7 new orphans were a slur end, dots, "Ped.", a metronome mark: `small-no-unit` and `no-palo` stay proofs of "not a note".
- Overlap audit on the 169 líneas: only 2 pairs of different detectors overlap and both are two real marks; rules added: a dot on the stroke of a natural is the sign's, a head inside a
  silencio is the silencio's, a head on a sign of an armadura is dropped; an orphan second stacked on a chord head joins it; an `en-grupo` orphan joins the palo that stands within 7 px.
- Orphans 58 -> 66 (3 adopted, 11 new `chord-neighbour`: real small chord heads that were dropped before): en-grupo 27, no-unit 16, small 12, chord-neighbour 11. Nearly all are real notes
  whose palo or línea gruesa was missed: a detector fault, sent to (C).
- The shared val folder now holds `scene-3` (`scene-2` kept in `granular/scene/archive/scene-2/`); viewer layers rebuilt from it.

### 5.2 (C) Detector faults: done in `lab/granular/det/` (numbers run again by the orchestrator, run `det-orch` on `granular/scene/trial-det`, `scene-3` assembly)
- Reader measure: `scene-3` 0.8368 / 0.9822 / 0.9752 (79 critical scene rows) -> **0.8474 / 0.9869 / 0.9804 (60)**: figure 36 -> 25, sign 19 -> 13, octava wrong 2 -> 0; the rest unchanged.
- P1 (`figuras/assemble.hairline`, `figuras/ink.line_weight`): a palo of a chord of hollow heads 36 px wide or more whose ink weighs under 0.55 of a staff line is a barline: dropped
  (`hairline-barline`), the heads one chord of redondas (liszt_ii p0014 l6 c9: 8 rows -> 0; checked by the orchestrator: two acordes of 4 redondas). The 2.5-space rule of the orchestrator could
  not tell it (the hairline runs 3 to 3.5 spaces past the head); weight alone hit 3 real faint blancas (heads 32-35 px). Figuras val crops 491/500 -> 494/500 (precision 494/501).
- P2 (`figuras/readnet.NetReader.recount`, `read.stroke_count`): 2 ganchos read, 3 strokes on the ink beside the free end over 2.7 spaces -> 3; changes 1 figura on val (the target).
- P3 (`alteraciones/predict.second_pass`): a second pass at 1.35x for small signs (replace small first-pass ones, add where nothing was seen; a normal sign of the first pass keeps the say);
  79 signs kept by it on val; the detector's own val measure unchanged (459/482, place 0.954); rule check 0 violations on 401 items.
- Open octavas (`octavas/predict.open_ends`): a line that runs into the end of its staff (1.3 spaces, 6 px with a hook) has `has_end: false` (11 of 36 val octavas); own measure unchanged.
- Not fixed: the FIRST member of a long grupo counted one línea gruesa too low (Grupos network count; a consistency rule between neighbours picked consistent wrong counts on debussy p0125 and
  beethoven p0213: reverted): needs a count from the ink or a training. debussy p0125 l1 (thick print), rachmaninoff pc3 p0008 l5 c4 (a dense grace chord), the second list of orphans.
- Wrong or odd truths: chopin variations p0032 l3 c4 (a dot the truth leaves out), beethoven p0264 l7 c6 (two signs one place off). 10 tests `test_granular_det_3b31.py`.
- Proposed, for the scene assembly (after the speed work, to keep its equality check): Grupos threshold 0.05 -> 0.005 (4 grupos of val under 0.05 only because one count got a probability
  near 0; alone on `scene-3`: 0.8368 / 0.9831 / 0.9767, 72 critical, = the 16 `no-unit` orphans); an alteración's head chosen by place before nearest x (chopin etudes p0057 l5 c2).

### 5.3 (B) Speed (agent's numbers; the equality checked by its own tool `scene/speed_compare.py`)
- Profile (20 val líneas, cProfile): `lab/granular/grupos.find_grupo` is ~60 % of all CPU (about 300 calls a línea: the count hypotheses tried again on the closed image), called from
  `det/grupos/predict.decode`. Cool machine, one línea after the other: 4.2 s a línea (Grupos 0.85, Figuras 0.60 + Adornos 2.0 with two more Grupos reads of the 1.35x image, network passes 0.70).
- Changed: the 1.35x Grupos read made once and shared by Adornos (G1) and Figuras (`more_heads`, new optional `enlarged_heads`); one `Ink`; the Grupos decode in other processes while the
  other detectors run; `run.py` fast mode `--workers 1 --pages-in-flight 3 --helpers 5` (3 pages in threads on the GPU, 5 CPU processes for the decode, drawing and files), OOM retry,
  GPU 1.5-3.5 GB. `det/adornos/predict.detect(F0=)` optional. No batching of líneas (it would change the white padding). 9 tests `test_granular_scene_speed.py`.
- Equality: with sharing off and on, all 359 val scenes: 0 structural differences, 16 of 455 206 numbers moved (0.1 px, 0.004 of score). Reader measure the same to the digit.
- **Time: 2.11 s a línea in parallel on all val (0.47 líneas a second); the old path in the same pipeline 2.38 s.** The target 1.5 is NOT met: 2-3 other jobs on cores 16-22 and the package at
  73-88 C (throttling) inflated the CPU 2.3 times; the decode alone is 4.7 core-seconds a línea. Next: `find_grupo` faster (share `_lines` across the count hypotheses; no full `find` on
  enlarged-image grupos that are not small-head candidates). CPU only, one línea: 116 s (Otros 84 s of it: its networks on the CPU).
- The train scenes (`scene-2`, the first code): 472 líneas, 641 of 642 crops (1 GPU out of memory); to be written again with the final version.

### 5.4 The first member of a long grupo (Sonnet 5.5; `det/grupos/predict.find_raised`, `grupos.Grupo.more`, 6 tests `test_granular_det_grupos_raise.py`)
- The orchestrator's idea (count the líneas gruesas from the polys) cannot work: in every grupo `find_grupo` accepts, the polys agree with the network's count by construction (1 561 of 1 561);
  the fault lives only in refused grupos (109 of 1 815 on val), whose polys come merged from `palo_polys`.
- Rule: when `find_grupo` refuses with "N bands for n" at a pair of palos and the network already says N on one side, the other side is raised to N and tried again (both sides low = two
  grupos stacked or a slur: not touched). On val it changes ONE member (mozart pc9 p0006 l4: 32 -> 64, right; drawn): reader 0.8368 / 0.9822 / 0.9752 -> 0.8421 / 0.9823 / 0.9755 on the cache
  (critical 96 -> 95, 29 minor rows gone). Detector's own measures unchanged (tiles 236/237 at 0.5, crops 427/442), hard rule 2.1 0 failures. The other named crops are not count faults.

### 5.5 Two assembly changes by the orchestrator (`assemble.py`, version `scene-4`; measured on the cache of `scene-3` detectors, runs `orch-alt`, `orch-alt-thr2`)
- `alt_head`: an alteración's head is the nearest head to its right, but in a staggered chord the head at the sign's own place in the same first column (1.5 spaces) wins. 92 of 1 914 val
  signs change head; 0 new critical rows, 3 gone: 0.8368 / 0.9822 / 0.9752 (79) -> 0.8474 / 0.9837 / 0.9764 (73). 4 tests `test_granular_scene_assemble.py`.
- Grupos threshold 0.05 -> 0.005 (the proposal of (C)): -> **0.8474 / 0.9848 / 0.9786 (66 critical scene rows)** on the old detectors' cache. The final run puts it with the detector fixes.

### 5.6 `find_grupo` faster (Sonnet 5.5; only `lab/granular/grupos.py`)
- Every `find_grupo` call of the Grupos decode on all 169 val líneas (both reads, the closed-image retries included: 37 762 calls) recorded and replayed with the old and the new module:
  **0 differences** (every field, floats with ==). Time of those calls 598 s -> 103 s (**3.54 -> 0.61 s a línea, 5.8x**; package 66 C before, 47 C after; a back-to-back subset 5.5 s -> 1.8 s).
- How: the ink work of one grupo shared by its count hypotheses (`BeamImage._memo`, `_grid`: line hits per geometry, the turn sweep, the hole / band checks), `Straight.at` on a padded image,
  `_fit_edges` and `white` vectorised. Replay tools in the scratchpad (`gp/record.py`, `gp/replay.py`). Next target if needed: `BeamImage` / `PaloImage` construction (30-40 ms, 3 times a línea).

## 6. Final: `scene-4` (2026-12-12; every number run by the orchestrator)
- Shared folder `/mnt/ssd2/aimpromptu/ocr/granular/scene/`: val 169 líneas / 190 crops, train 473 líneas / 642 crops, all `scene-4`, 0 scenes with problems (`check_scene`); `scene-2` and `scene-3`
  kept in `archive/`. Trials `trial-*` may be deleted. Viewer: 832 crops with the scene layers (`scene_layers --splits val,train`).
- **Reader measure on granular val** (run `final-val`, `lab.granular.scene.measure_reader`):

  | scene | accuracy | intra-muestra | notas | critical rows of the scene |
  |---|---|---|---|---|
  | `scene-2` (the first one) | 0.8316 | 0.9807 | 0.9730 | 84 |
  | `scene-3` (conflicts) | 0.8368 | 0.9822 | 0.9752 | 79 |
  | **`scene-4`** (+ detector fixes, grupo counts, alteración head by place, Grupos threshold 0.005) | **0.8632** | **0.9896** | **0.9842** | **46** |

  Complete crops: 0.9268 / 0.9952 / 0.9929. Perfect scenes give 0.9947 / 0.9983 / 0.9981: the gap left is the detectors'.
- **Time**: val 169 líneas in 204 s = **1.21 s a línea** (fast mode `--workers 1 --pages-in-flight 3 --helpers 5`, cores 16-22, package 41-54 C, one other project holding 11 GB of the GPU);
  train 473 líneas in 12 min. 4 big líneas of train ran out of the 3.2 GB cap of a worker with 3 pages in flight (9 GB were free on the card): run again with `--pages-in-flight 1
  --worker-gpu-mb 6000 --resume`. Open: the OOM retry could drop to one page in flight by itself.
- Tests: all 869 granular tests pass (5 skipped), CPU.
- Left for later (not blocking 3B.3.5): the 46 critical rows of run `final-val` (head figure 17, extra 8, missing 7, sign 7, puntillos 5, octava extra 1, key missing 1), the orphans of a missed palo
  (thick print: debussy p0125, p0158), a dense grace chord (rachmaninoff pc3 p0008 l5); the user's review of Octavas and Alteraciones (3B.2) is done (all good, 2026-12-12).
