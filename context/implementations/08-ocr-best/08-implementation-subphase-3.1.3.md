# 08. Subphase 3.1.3: an annotation the LLM reads well (implementation notes)

Only AI agents read this file. Plan: [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md), section 6. Orchestrator: Opus 5.5, started
2026-12-08 ~12:05 (branch `feat/ocr-best`). Files of this subphase: `aitu-backend/ocr/lab/llmview/` (code), `lab/mixed/prompts/` (prompt
texts), runs under `/mnt/ssd2/aimpromptu/ocr/runs/phase31/llmview/`.

## 1. Start

- 3.1.1 and 3.1.2 done (commits f81dafd7, 69971979). 3.1.4 not started at 12:05.
- **Running outside this subphase** (the 3.1.2 session, resumed at 12:03): `lab.llm.run_until_done --variants v6 v1 --crops
  runs/phase31/dev150.txt --jobs 3 --limit 97` = Sol low v6 and v1 on the whole dev split (150 crops with a truth), outputs
  `runs/phase31/trials/v6/` and `v1/`, log `runs/phase31/dev-run.log`. It fills the Codex 5-hour window (~0.35 % per crop, ~280 calls ->
  about one window and a half) and about 14 points of the weekly meter (22 % at 12:03). **Its v6 on full dev is the dev reference of this
  subphase**; no call of 3.1.3 runs on Codex until it ends. It also edited `lab/llm/trials.py` (a reading that does not parse gives no
  hints): 3.1.3 does not edit `lab/llm/`.
- Facts that shape the design (3.1.2, section 8 of its notes): v6 = 11 412 input tokens per crop (1 113 fixed, ~9k the three images: the
  clean crop, the 2x hint image ~6k, the línea), 358 output + 73 reasoning. Codex credits per 1 M tokens for Sol: input 50, output 250. So
  per crop input ~570k credit-units against output ~108k: **the images are the cost; the output form is a small part of it.** The edit form
  is worth it only if it helps accuracy or the drawing, not for cost alone.
- Under the severity rule of 3.1.1 the parts of `.ann` that the plan calls hard for an LLM (beam counts per side, stem sides, `sm`, the
  column rule, `~`, tuplet numbers, trinos, bar kinds) are all **minor**. Critical: heads missing or extra, sign, figure, puntillos, clef,
  armadura, octava kind, bar missing/extra/moved, ctx. The view keeps the LLM on the critical part and lets code write the rest.

## 2. Decisions (orchestrator, 2026-12-08)

### 2.1 The LLM view (`view 1`), task 3.1.3.2

The LLM writes a reduced `.ann`; code (`lab/llmview/view.py`) turns it into a valid `.ann`.

- **No header.** The LLM writes no `ann 1` and no `ctx` line: code puts `ann 1` and the GIVEN ctx (a reader that changes the ctx loses
  the sample). A first line `ann 1` or `ctx ...` in an answer is dropped by the converter.
- **Columns and units** as in `.ann`: `U: <units> L: <units>`, heads lowest to highest, `<heads>:<figure><puntillos>`, signs before the
  letter, `=` for a second stem (rare, kept).
- **Tags the LLM writes**: `b<id>` (grupo membership, short form) and, only when the print differs from the short form,
  `b<id>=<l>/<r>`; `gr` (nota de adorno; `gr/` accepted). Optional, accepted when written: `~` before a head, `t<id>=<n>`, trino tags.
- **Tags code writes**: `up`/`dn` on every unit of a grupo (from the geometry stem that holds the unit's heads when a geometry is given;
  else one side per grupo by the mean place of its heads against the middle line: above or on it -> `dn`, below -> `up`); explicit counts
  where the short form is invalid (a middle unit shorter than both neighbours: the short beam on the LEFT, `b<id>=<n>/<n-1>`); `sm` from the
  geometry's small heads when a geometry is given (else none).
- **Marks the LLM writes**: `bar` (kind optional), `clef <staff> <clef>`, `key <k>`, octava `8va|8vb|15ma|15mb <staff> start|end`. Not asked
  (accepted and kept if written): `rest`, `zzend`. Code may set bar kinds from the segmenter (the e00c rule) when given.
- Round trip (the converter's proof): every train truth (and dev, val) `.ann` -> `to_view` -> `from_view` (no geometry) -> `.ann`,
  compared with `aitu_ocr.metrics` against the original: **0 critical differences required**; minor ones counted by kind (stem sides,
  `sm`, tuplet numbers, trinos, bar kinds, rests). Any critical change is a converter bug or a case listed in the notes.

### 2.2 The edit form (`edit 1`), task 3.1.3.3

The prompt gives layer 1's reading (e00c) in the view, one numbered line each (`3 U: C5:8 b1`). The answer is a list of edits, one per line:

| Edit | Meaning |
|---|---|
| `ok` | no change (the only line) |
| `<n> = <line>` | replace base line n |
| `<n> -` | delete base line n |
| `<n> + <line>` | insert a new line after base line n (`0 + ...` at the start; several inserts after one n keep their order) |

Line numbers always refer to the base listing (they do not shift). Code (`lab/llmview/edits.py`) applies them, then `from_view`. An edit
that names a line that does not exist, or a line that does not parse, is an error for the repair call.

### 2.3 One image per call (task 3.1.3.6)

- Inputs: the clean crop only (no hint image, no línea image), scaled to S px per staff space (the crops are at 24); the geometry text of
  v6 with every coordinate scaled the same; the hint list without the "numbers on the hint image" sentence (v7's `HINT_NO_IMAGE`); the
  given ctx as text; the normal head width of the línea in px at the image scale (from `lab/ocrs/_size.py`), one line.
- The ctx chain of the plan (each crop's ctx from the previous crop's reading): dataset crops are not consecutive, so the dev and val
  runs use the given ctx (checked in 3.1.1). The chain itself is code, `ctx_after(ann, ctx) -> ctx`, proved on the adjacent truth pairs of
  one línea (3.1.1 notes, section 7); its use is 3.1.5's and Phase 5's.

### 2.4 Rounds and budget (Sol low, `codex exec`, one call at a time unless the meter shows room)

- **dev60**: 40 dev crops where e00c has a critical difference + 20 without (seed 20261208, from `phase31-e00c-dev-m31b`); the v6 rows of
  the full-dev run on the same crops are the reference (no new call).
- Round 1: **B24** (one image at 24 px/space) and **B16** (16 px/space). Choose the scale: the smaller one if no loss on critical errors.
- Round 2 (at the chosen scale): **C** view, **D** edit; then C/D + the list of the 5 most common errors of 3.1.3.1 as text (at most 4
  variants in a round).
- Round 3: the winner on the other 90 dev crops -> full dev against v6 (keep rule of 3.1.1, `--split dev`), then **once on val** against
  try2 and m5 (needs D2 detections on val: CPU, `lab/llm/geom_dets.py --dev cpu`).
- Meter read before every batch of more than 50 calls; stop and tell the user at 80 % weekly (plan 2.9).

## 3. The view, the edit form and the ctx chain: built (Sonnet 5.5; tasks 3.1.3.2, 3.1.3.3 code, 3.1.3.6 chain)

- Code `lab/llmview/`: `view.py` (`to_view`, `from_view(view_text, ctx, geo=None, bar_kinds=None)`, `ViewError.messages` with line
  numbers), `edits.py` (`number`, `apply`, `EditError`), `ctx.py` (`ctx_after`), `ctx_pairs.py`, `roundtrip.py`; tests
  `tests/test_llmview.py` (39 passed, checked by the orchestrator; annotation and metrics tests unchanged).
- **Round trip** (`python -m lab.llmview.roundtrip`, report `runs/phase31/llmview/roundtrip.md`): 1 421 truths (train 870, dev 150, val
  243, test 158): **0 critical differences, 0 converter errors** (checked). Minor: stem sides 4 941 in 532 crops (the mean-place rule is
  wrong on 26 % of 16 416 grupo units with no geometry; with D2 geometry on 40 dev truths, fewer), `sm` dropped 558 heads in 21 crops,
  tuplet numbers 257, trinos 174, bar kinds 135, zzend 5; rests are not scored.
- Size: the view is 67 % of the `.ann` (median 162 against 246 characters): **about 29 output tokens per crop**, under 5 % of a v6 call's
  credit. As expected (section 1), the view is not a cost lever; it is kept only if it lowers critical errors.
- Resolutions of the coder, accepted: a one-unit grupo keeps its counts; 8-16-8 default `b1=2/1`; an `=` head's second stem takes the
  side opposite to its first grupo; a side the LLM writes is kept; geometry heads matched by letter and octave in column order; a kind
  the LLM writes on a bar wins over `bar_kinds`.
- **ctx chain** (`python -m lab.llmview.ctx_pairs`, `ctx_pairs.md`): 130 adjacent pairs of one línea with a truth, 17 with a clef change
  inside the first crop: **0 mismatches**. The 4 suspect pairs of 3.1.1 are fine now.
- D2 detections on the 243 val crops (Haiku, CPU, 72 s): `runs/phase31/trials/dets-d2/` now 150 dev + 243 val; list
  `runs/phase31/llmview/val243-dets.txt`.
- Format clarifications (task 3.1.3.5, part): `08-annotation-format.md` sections 3, 6, 7 got the three edges of 3.1.1 (staff names top to
  bottom; the user's number rule over a silencio and two grupos; courtesy armadura at the end of a línea), dated 2026-12-08. The truths
  already follow them (fixed in 3.1.1); no truth changed.

## 4. The runner, the one-image inputs and the dev reference

- Built (Sonnet 5.5): `lab/llmview/inputs.py`, `lab/llmview/run.py` (`--variant B<S>|C<S>|D<S>`, `--errors <file>`, `--split`,
  `--jobs`, `--limit-percent 80`, one repair call, rerun skips answered crops; scorable by `lab.llm.trials_score --root <parent>`),
  prompts `lab/mixed/prompts/ann_v6_one_image.md`, `view.md`, `edit.md`; tests `tests/test_llmview_inputs.py` (15) and
  `test_llmview_run.py` (5, a fake model). Lists `runs/phase31/llmview/dev60.txt` (40 crops with an e00c critical difference + 20
  without, seed 20261208) and `val243.txt`. At S=24 the geometry text is byte-equal to v6's; at S=16 every number is scaled (orchestrator
  checked the debug drawing `llmview/dry/B16/_debug_schubert...png`: every head box and staff line on the print).
- Dry run on dev60 (medians per crop): image tokens (px/780) v6 4 980 (3 images), B24 826, B16 367; prompt characters ~12.5k in all.
  **Correction of section 1**: a fit on the 150 v6 calls gives input tokens ~ 219 + 0.43 per prompt character + 0.92 per (px/780): the
  text (mostly the geometry listing) is ~6k tokens, the images ~4.9k. Predicted input per crop: v6 ~11.0k, B24 ~6.8k, B16 ~6.4k. The
  geometry listing is the next cost lever after the images.
- **v6 on the whole dev split** (the 3.1.2 session's run, ended 12:12; 130 new crops took 43 points of the 5-hour window and 7 of the
  weekly: 0.33 % and 0.054 % per crop), scored here (`llmview/ref-v6-dev150.md`, `ref-v6-dev60.md`):

| crops | reader | accuracy | intra | notas | strict acc | strict intra | notas place | critical (sample rows) | crops with no critical | in tok | out | reasoning |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev150 | e00c | .561 | .899 | .848 | .326 | .753 | .913 | 3 053 | 97 | | | |
| dev150 | **v6** | **.720** | **.974** | **.973** | .495 | .889 | .974 | 554 | 117 | 11 002 | 325 | 88 |
| dev60 | e00c | .391 | .874 | .829 | .144 | .666 | .886 | 1 479 | 29 | | | |
| dev60 | v6 | .728 | .986 | .986 | .395 | .867 | .974 | 126 | 47 | 11 221 | 366 | 103 |

  The 0.997 of the 20 crops does not hold on the whole split: notas 0.973. Per crop, 102 critical differences in 33 crops; one crop
  holds 34 (`debussy__full_works__p0007__l4__c2`: v6 reads every 16th of two tresillo grupos as 32nd, e00c had 0); then
  `brahms__works_2__p0107__l6__c1` 6, `rachmaninoff__nocturnes__p0009__l1__c1` 5 (a head with two stems written as two heads,
  `A4:16 up b1 A4:8 dn b2`, where the format asks `A4:8 dn b2 =A4:16 up b1`: an extra head, critical, from rule 5.4).

## 5. Task 3.1.3.1: the format rules ranked by critical errors (Sonnet 5.5)

`lab/llmview/rules_rank.py` (8 tests), out `runs/phase31/llmview/rules/` (`<run>.rows.csv`, `ranking.md`, `check.md`). One row per
critical difference as `Comparison.n_critical` counts it (rows = n_critical in every run, `unknown` 0), on the current truths and metric
(not the older anatomy tables). Runs: try2 val 264 rows in 65 crops, m3 val 243 / 57, Sol v6 dev 102 / 33 (v1 dev only 20 answers then).
Hand check 15 rows (seed 20261208): 13/15 at first, 15/15 after two fixes (heads of an X pentagrama read under the wrong clef); a
second draw 14/15.

| # | Rule (format section) | rows (try2 + m3 val + v6 dev) | events |
|---|---|---|---|
| 1 | 4.1 a head on a grupo with a second plain stem or gancho: the ignored stem written as a second unit (head twice) | 106 | 106 |
| 2 | 3/7 heads read under a wrong clef (cascade) | 72 | 49 |
| 3 | 5.4 two grupos: `=` not used, the head written twice | 59 | 59 |
| 4 | 5.4 the second stem lost or added (longest figure differs) | 48 | 32 |
| 5 | 4.1 ledger lines | 36 | 18 |
| 6 | 5.1 counts of líneas gruesas (figure) | 35 | 33 |
| 7 | 3 ctx clef | 28 | 28 |
| 8 | 3 ctx staff names | 28 | 14 |
| 9 | 7 clef marks at the start of a línea | 24 | 13 |
| 10 | 4.1 pitch 1-2 steps off inside the pentagrama | 20 | 10 |

Next: a sign on the wrong head of a chord 17, the same note printed twice 16, column 12, printed sign missed 12, sign kind 10, the
repeat-start bar after the clefs 10, the armadura at the start of a línea 10.
- **Rules 1 + 3 + 4 (one head with two stems) are 213 of 608 rows (35 %), in every run.** The reader writes what is printed (a head
  with two stems as two units); the format folds it (4.1 table, 5.4). Two equal readings of the print: the case of task 3.1.3.5. Decided:
  a code step `lab/llmview/dedupe.py` folds them after any answer (both on grupos -> `=`; one on a grupo -> the head stays in the grupo
  unit; neither -> the shorter figure), proved on every truth (no change) and measured on the stored readings (section 6).
- The clef and ctx families (2, 7, 8, 9) sit in a few crops of the val runs, which read the OLD given ctx (fixed in 3.1.1); they are
  absent from v6 dev, which reads the fixed ctx.
- v6 dev alone: ignored stem 30, beam counts 29 (24 in debussy p0007), `=` not used 13, second stem lost 6, clef at line start 6, ledger 4.

## 6. The fold of a head with two stems: `lab/llmview/dedupe.py` (task 3.1.3.5; Sonnet 5.5) — KEPT

- `dedupe(text)`, CLI `python -m lab.llmview.dedupe <in_dir> <out_dir>` (copies calls.jsonl). In one column and pentagrama, a head (letter
  + octave) in two units: both on grupos -> the later one becomes `=<head>`; one on a grupo -> removed from the other unit (dropped if
  empty, its puntillo with it, as format 4.1); neither -> kept in the unit with the shorter figure (equal: the first). Printed sign and
  `~` kept on the plain head. Left alone (counted, 0 in every run): different printed signs, two on one grupo, an `=` already there, a
  fold that breaks the validator. Only changed column lines are rewritten. Tests `tests/test_llmview_dedupe.py` (15).
- **Proof: all 1 421 truths unchanged** (orchestrator: `diff -rq` empty). No format change and no truth change are needed: the reader's
  reading of the print is folded into the format's form by code. This closes task 3.1.3.5 (the rule is the cause; code, not the format,
  is the fix).
- Measured on the stored readings (`runs/phase31/llmview/dedupe/report.md`, `table.md`, keep rule `keep_rule_val.txt`, `_dev.txt`):

| run | accuracy / intra / notas before | after | critical (per crop) | crops with no critical | keep rule |
|---|---|---|---|---|---|
| Sol v6 dev150 | .720 / .974 / .973 | **.877 / .987 / .987** (checked) | 102 -> 52 | 117 -> 135 | KEEP (100 %, 100 %) |
| try2 val | .757 / .972 / .964 | **.824 / .983 / .981** | 264 -> 173 | 178 -> 194 | KEEP |
| m3 val | .787 / .975 / .967 | .852 / .985 / .981 | 243 -> 170 | 186 -> 200 | KEEP |
| m5 val | .790 / .977 / .971 | **.849 / .987 / .987** | 217 -> 135 | 185 -> 198 | KEEP |
| e00c val | .560 / .908 / .885 | .567 / .908 / .885 | 759 -> 756 | 136 -> 138 | DROP (no gain, no loss) |

  Every changed crop has fewer critical differences; none worse; no section of 30+ samples loses. One limit seen: a head wrong in one
  unit becomes `=` (debussy p0168): the extra head (critical) goes, a minor stems difference stays.
- From now on every LLM reading of 3.1.3 is scored after dedupe, and the references are the deduped ones: **v6 dev150 .877 / .987 /
  .987; try2 val .824 / .983 / .981; m5 val .849 / .987 / .987.** The "top errors" list for the prompts leaves out the folded families.

## 7. Round 1 (dev60, Sol low, 2026-12-08 13:04-13:18): one image, B24 against B16 — S = 16 chosen

`runs/phase31/llmview/r1/<B24|B16>/` (120 answers, 2 repair calls, 0 invalid), scored after dedupe (`r1dd/`, table
`llmview/r1-table.md`); v6 = the same 60 crops of the full-dev run, deduped.

| dev60 | accuracy | intra | notas | strict acc | critical (sample rows) | crops no critical | input tok/call | out + reasoning | credit-units/call (50 in, 250 out per M) | s/crop |
|---|---|---|---|---|---|---|---|---|---|---|
| e00c | .391 | .874 | .829 | .144 | 1 479 | 29 | | | | |
| v6 (3 images) | .877 | .996 | .996 | .457 | 46 | 54 | 11 037 | 461 | 667k | 11.9 |
| B24 | .835 | .993 | .993 | .506 | 69 | 52 | 6 920 | 514 | 475k (-29 %) | 12.6 |
| B16 | .811 | .991 | .996 | .461 | 82 | 51 | 6 252 | 467 | **429k (-36 %)** | 11.1 |

- Per crop (critical count v6 / B24 / B16): 6 crops hold the same errors in all three (persistent hard cases, not the image size).
  B24 adds mozart concerto_21 p0008 (a chord's figure 4 -> 8, 2), nocturnes p0088 (1), debussy p0412 (+1). B16 adds mozart sonatas
  p0133 l2 c1 and fantasia p0025 l1 c1 (3 each: **the clef and key marks of the first compás of the línea left out**) and ballades p0010 (1).
- The line-start marks are fixed by code (435 of 439 c1 truths start with exactly the ctx's clefs U, L and the key; the 4 others are X/Y
  pentagramas): `lab/llmview/linestart.py`, applied with dedupe in `lab/llmview/post.py` after every answer (being built, section 8).
- **Decision: S = 16 px per staff space.** With the line-start fix, B16 is within one critical difference of v6 on 60 crops, its notas
  equal, at 36 % less per call. 
- **The meter**: from 13:06 the 3.1.2 session runs `run_until_done --variants v2 v3` on the 150 dev crops (3 at once) in the same
  Codex window, so the meter moves cannot be split by run: cost is measured from tokens. Weekly meter 35 % (13:04) -> 46 % (13:18).

## 8. The post step: `lab/llmview/linestart.py` + `post.py` (Sonnet 5.5) — KEPT, in the runner

- `add_line_start(ann, crop_id)`: a crop that starts a línea (`__c1`, `__c1-<n>`) gets `clef U`, `clef L` (ctx values) and `key <k>`
  (k != 0) right after the ctx when the reader left them out; marks the reader wrote are kept as written; X/Y clefs never invented.
  Proofs: 0 of 1 421 truths change; the 439 c1 truths with their leading marks removed come back canonically equal (439/439).
- `post(ann, crop_id)` = dedupe, then add_line_start. `run.py` writes `<out>/_pre/<crop>.ann` (converted answer) and `<out>/<crop>.ann`
  (after post); `--no-post` turns it off. Tests: 97 passed over all llmview test files (orchestrator ran them).
- Measured (`runs/phase31/llmview/post/table.md`):

| run | raw | dedupe | post (dedupe + line start) | crops no critical raw -> post |
|---|---|---|---|---|
| v6 dev150 | .720 / .974 / .973 | .877 / .987 / .987 | .877 / .989 / .987 | 117 -> 135 |
| B24 dev60 | .658 / .975 / .974 | .835 / .993 / .993 | .835 / .993 / .993 | 44 -> 52 |
| B16 dev60 | .638 / .973 / .977 | .811 / .991 / .996 | **.852 / .995 / .996** | 43 -> 53 |
| try2 val | .757 / .972 / .964 | .824 / .983 / .981 | .824 / .986 / .981 | 178 -> 194 |
| m5 val | .790 / .977 / .971 | .849 / .987 / .987 | .849 / .989 / .987 | 185 -> 198 |

  New references after post: **try2 val .824 / .986 / .981, m5 val .849 / .989 / .987, v6 dev150 .877 / .989 / .987.**

## 9. Round 2 (dev60): C16 (view), D16 (edit), B16e (B16 + `lab/mixed/prompts/errors5.md`) — all three DROP against B16

Launcher `runs/phase31/llmview/r2/go.sh` (log `go.log`), started 13:30; it waits for the 5-hour window, filled (93 %) by the 3.1.2
session's `run_until_done --variants v2 v3` on dev150 (v2 done 13:17, 150/150; v3 = 2x tiles, the costliest variant, running). Weekly
49 % at 13:30. The errors list holds the families code does not fix (beam counts, a second stem, ledger lines, the repeat-start bar,
signs in chords); the folded families and the line-start marks are left out.

Ran 18:04-18:17 and 23:06-23:10 (B16e stopped at 19/60 on the 5-hour window, finished after its reset); 180 answers, 0 repair calls,
0 invalid. All answers after post. Table `runs/phase31/llmview/r2-table.md` (folder `r2score/`), keep rule against B16 on the same 60 crops
(`r2bench/keep_<v>.txt`; bench runs filtered to the dev60 crops, `r2bench/<v>-60/dev/samples.csv`).

| dev60, after post | accuracy | intra | notas | strict acc | critical (sample rows) | crops no critical | out tok | reasoning | credit-units/call | keep rule vs B16 |
|---|---|---|---|---|---|---|---|---|---|---|
| v6 (3 images) | .877 | .996 | .996 | .457 | 46 | 54 | 366 | 103 | 667k | (reference) |
| **B16** | .852 | .995 | .996 | .461 | 52 | 53 | 361 | 105 | **429k** | |
| B16e (errors list) | .864 | .978 | .976 | **.580** | 207 | 53 | 374 | 119 | 422k | DROP: notas -2.0 points, grupos -3.3 |
| C16 (view) | .823 | .985 | .979 | .226 | 177 | 53 | 280 | 70 | 380k | DROP: notas -1.7, alteraciones -2.4 |
| D16 (edits) | .280 | .952 | .976 | .053 | 370 | 13 | 181 | 97 | 354k | (a prompt bug, below) |
| D16 without the left bar | .745 | .981 | .976 | .152 | 248 | 48 | | | | DROP: notas -2.1 (significantly down) |

- **B16e** (the five frequent errors as warnings): one crop ruins it, liszt rhapsodies p0046 l5 c1, a run of 30 fusas read as semifusas
  (`b1=4/1` for `3/1`: one beam too many, the family warning 1 is about); without it B16e is as good or better than B16 crop by crop
  (it fixes rachmaninoff concerto_3 p0008, 3 -> 0) and its strict accuracy is the best (.580). Not kept: one beam miscounted over a long
  run costs more than the list wins, and the keep rule sees no real gain.
- **C16** (the LLM view): one crop holds most of the loss, nocturnes p0092 l3 c1 (two sextuplet runs of fusas read as semifusas, again one
  beam); it also drops the trill marks and tuplet numbers the view does not ask (minor). It saves 22 % of the output and 33 % of the
  reasoning tokens, but the output is ~6 % of a call's credit (input ~6.2k tokens x 50 vs output ~0.45k x 250): **-11 % per call, not
  worth a notas loss**. The view stays a tool (converter and round trip, section 3), not the reading form.
- **D16** (edits to e00c's reading): the model added `0 + bar` (the bar line at the left edge) in 39 of 60 crops: `edit.md` did not say
  that bar is never written (the other prompts do); fixed in `edit.md` after the run. Re-converted from the stored answers without that
  insertion (an answer left empty = `ok`): still the worst, 248 critical, 48/60 crops right: a correction of e00c keeps more of e00c's
  errors than a fresh reading. Edit form not kept (task 3.1.3.3).
- **The winner of 3.1.3.4 is B16**: one clean image at 16 px per staff space, the v6 prompt (OCR hints and geometry as text), the full
  `.ann` answer, then `post`. Against v6 on dev60: notas equal (.996), 6 more critical rows, 36 % less per call. Against try2's form:
  try2 sends two images (the crop and a 2x hint image, ~9.3k image tokens in Sol's v1) and no geometry; B16 sends ~6.25k input tokens in all.

## 10. The val pass (3.1.3.4): ready, not started — the weekly meter

- B16 on the 90 other dev crops is skipped: B16 is a cost change at equal quality, not a quality change, so the decision rests on val.
- Inputs built for the 243 val crops (dry run: 243 of 243, median image 274 tokens). Launcher `runs/phase31/llmview/val/go.sh`
  (`--variant B16 --split val --limit-percent 80`, waits for the 5-hour window, stops at weekly 80 %). **Not started.**
- Cost, calibrated on round 2 (C16 alone in the window 18:04-18:10: 60 calls, 22.8M credit-units, weekly 50 -> 56 %, so ~4M per weekly
  point): B16 on val243 = 243 x 429k ~ 104M ~ **23 to 27 weekly points**. Weekly at 23:14 = **72 %**, with the 3.1.2 session's v3 on val243
  running (129/243 at 23:06, 2x tiles, the costliest variant). The val pass cannot fit under the 80 % stop this week, with or without v3;
  the weekly window resets **2026-12-14 15:59**.
- Compared after it: B16 val against try2 val after post (.824 / .986 / .981) and m5 val after post (.849 / .989 / .987), keep rule.

- For scale, the 3.1.2 session's v3 (a 2x tile per pentagrama, ~14k image tokens per call) with this post step: val **.896 / .988 / .983**
  (KEEP vs try2 + post on accuracy, DROP vs m5 + post on notas), dev150 .906 / .995 / .996 (log row t312-v3-val).
