# 08. Phase 3B.3.5: all together (scene -> reader -> checks -> checker), measured once on granular test and pasajes val: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 6.5. Orchestrator: Opus 5.5, started 2026-12-12 (19:00 local). Only AI agents read this file.

## 1. Decisions of the orchestrator (2026-12-12)

- **Sets.** `gval` = granular val (190 crops, 169 líneas: tune and measure here); `gtest` = granular test (187 crops); `pval` = pasajes val (`splits-3.1.csv` val:
  261 crops, 243 with samples, 695 samples: what the bench measures). `gtest` and `pval` scenes are written once each, by this subphase, with a guard in code.
- **Pipeline** (each step measured on `gval`: the three metrics, critical rows, time, calls): scene `scene-4` (`lab.granular.scene.run --workers 1 --pages-in-flight 3
  --helpers 5`) -> reader (`reader/read.py` on the línea scene, cut to the crop) -> checker of 3B.3.4 (Sonnet 5.5, prompt v2: full pass, `verify.py` on sign and add,
  `doubt_ask.py` on the sure doubts of 3B.3.3 without add, `combine.py`) -> the `same-head` fix of 3B.3.3 (`FIX_AUTO`, no LLM) on the final text, last (before the
  checker it would change the line numbers of the box file).
- **The checker's patches** keep the staff lines and bar lines of the OCR of today (`granular/ocr/<crop>.json`), as 3B.3.4 tuned them; for `pval` that JSON is
  made once by `run_ocr.py` (D3L; never trained on pasajes val).
- **Metric.** Granular sets: the reader's measure (one row per crop, `aitu_ocr.metrics.aggregate`), comparable with 3B.3.1 to 3B.3.4. `pval`: the bench
  (`lab.bench --ocr folder --split val --splits splits-3.1.csv`: one row per sample), the measure of the number to beat (0.896 / 0.988 / 0.983, GPT-6.2 Sol v3 +
  post, run `phase31-sol-v3-post-val`: 243 crops, 695 samples); that run's stored answers are scored again with today's truths for a fair baseline.
- 3B.3.5 owns every 3B.3 folder; new code goes to `lab/granular/full/` (the driver of the whole chain), tests `ocr/tests/test_granular_full*.py`.
- GPU: no claim was active at the start; this session claimed `aimpromptu` 2026-12-12 18:10 UTC (until 21:10 UTC) for the gtest and pval scenes; released at the end.

## 2. The G4 page (Sonnet 5.5; `lab/granular/full/g4.py`, `tests/test_granular_full_g4.py`)
- `python -m lab.granular.full.g4 --readings <dir of .ann> [--crops <file>] --out /mnt/ssd2/aimpromptu/ocr/runs/<name>/g4 --title "..."`: static page, grid of 3 columns, per crop
  the image and `aitu_ocr.diff_drawing.draw` of the reading (critical red, minor orange, missed heads drawn), errors first; a click: the línea (crop outlined), both large, the
  differences in Spanish (the bench's helpers) and the differing lines. Numbers on top per crop (`aggregate`).
- Checked on the `scene-4` readings of gval: 0.8632 / 0.9896 / 0.9842, 60 critical (= run `final-val`); http://192.168.0.112:8099/08/runs/g4-gval-reader/g4/index.html; screenshots
  looked at by the orchestrator (grid and dialog: right). 2.6 MB for 190 crops.

## 3. The driver (Sonnet 5.5; `lab/granular/full/{once,sets,read,final,measure,run}.py`, tests `test_granular_full_{once,sets,final,measure}.py`)
- Sets: gval 190, gtest 187, pval 243 crops (261 in the split, 18 with no truth: the bench skips them too); disjoint (test from ids and split files only).
- Write-once guard `full/once.py` (record `/mnt/ssd2/aimpromptu/ocr/granular/full/once.json`): on gtest and pval the steps `scene`, `ocr`, `read`, `checker`, `measure` run once;
  a second run needs `--again "<reason>"` (logged). `scene.run` and `run_ocr` call the guard themselves. `measure` is the only step that opens the truths: all stages in one call.
- Small edits: `scene/crop.py` (`EXTRA_SPLITS = ("test", "pval")`), `scene/run.py` (`--crops-file`, `--again`), `run_ocr.py` (`--split val` through the guard), `checker/sets.py`
  (`build_real(variant, name, source)`, CLI `--set <name> --source <dir>`).
- `full.run --set S --steps scene,ocr,read,inputs,final,measure [--inputs-name N] [--run best-v2]`; the checker calls (run, verify, doubt_ask, combine) are run by the orchestrator
  between `inputs` and `final`. Stages written: `reader`, `reader+samehead`, `checker`, `final` (checker + same-head) in `/mnt/ssd2/aimpromptu/ocr/granular/full/<set>/`.
- Proofs on gval (run by the worker): `full/read.py` = `reader/real` byte for byte (380 files); stage `reader` 0.8632 / 0.9896 / 0.9842, 60 critical (= `final-val`); same-head
  fires on 0 of the 190 readings (the reader never writes a head twice: the fix can only matter after the checker's adds).
- **The number to beat, scored again with today's truths** (run `phase31-sol-v3-post-val-rescore-3b35`, bench, the stored answers of GPT-6.2 Sol v3 + post): **0.8964 / 0.9878 /
  0.9828**, 305 critical, 695 samples, 243 crops = the stored numbers.
- Tests: full + scene + reader + checker: 305 passed (CPU).
- Marks and comments (Sonnet 5.5; `full/g4_server.py`, port 8104, PID in `logs/g4_server.log`): serves every `runs/*/g4/`; "mal" + "comentario" per crop, saved at once to
  `/mnt/ssd2/aimpromptu/ocr/granular/full/g4-reviews.jsonl`; filter "marcados"; the static 8099 page unchanged. The user asked (2026-12-12) for Spanish messages with more context
  and a clear "what to review, compare, where to comment".

## 4. The scenes of gtest and pval (written once; GPU claim 18:10-18:23 UTC, released)
- gtest: 169 líneas, 187 of 187 crops, 0 problems, **1.25 s a línea** (212 s; fast mode, cores 16-22, one other project holding 11 GB of the card); read 187, 0 errors.
- pval: 197 líneas, 243 crops; one línea (debussy full_works p0195 l3) ran out of GPU memory with 3 pages in flight (the known case of 3B.3.1): run again alone with
  `--pages-in-flight 1 --worker-gpu-mb 6000 --resume --again "<reason>"` (the other 196 líneas kept), then `read --again`: 243 of 243. 336 s for 196 líneas (1.7 s a línea).
- pval OCR of today (`run_ocr --split val`, for the checker's patches only): 243 crops in 33 s, 2 with a fail flag.

## 5. Every step on gval (`scene-4`; checker inputs `gval4` from the `scene-4` readings; `full/gval/measure.md`)

| stage | accuracy | intra-muestra | notas | critical | crops right / with critical | calls (Sonnet 5.5) | call-seconds |
|---|---|---|---|---|---|---|---|
| reader (scene + reader) | 0.8632 | 0.9896 | 0.9842 | 60 | 164 / 26 | 0 | 0 |
| reader + same-head | = | = | = | 60 | (0 fires) | 0 | 0 |
| checker: full pass only (`sonnet-v2`) | 0.884 | 0.990 | 0.990 | 39 | | 190 | 2 760 |
| checker: + verify sign / add (`sonnetver-v2`) | 0.889 | 0.991 | 0.991 | 38 | | +12 | +91 |
| checker: doubt calls alone (`sonnetdoubt-v2`) | 0.868 | 0.990 | 0.986 | 55 | | 51 | 599 |
| **checker (`best-v2`)** | **0.8895** | **0.9911** | **0.9913** | **36** | 169 / 21 | 253 | 3 450 |
| **final (checker + same-head)** | **0.8947** | **0.9917** | **0.9919** | **34** | 170 / 20 | 253 | 3 450 |

- best-v2: 23 corrections fix, 6 break, 1 none, 2 refused; crops 16 better / 5 worse (5 right crops broken). Same-head after the checker: 2 fixes in 1 crop (heads the checker added twice).
- Cost: 1.33 Sonnet calls a crop, ~18 s a call (3 at once: ~6 s a crop of wall time); 1.0M cached input + 0.40M output tokens for 190 crops. Scene 1.21 s a línea, reader 3 ms a crop.
- Against 3B.3.4 (scene-2 readings): reader .8316 -> checker .8579 then; now scene-4 .8632 -> .8947: the scene and the checker add up (the checker still gains +0.026 on the better readings).
- The 6 breaking corrections of best-v2 on gval (not tuned: the checker is frozen before gtest and pval): `sign -> b` on a becuadro twice (beethoven pc_ii p0292 l5 c3 h2,
  debussy p0359 l1 c3 h2: the same blind spot as 3B.3.4), a figure with a puntillo twice (beethoven pc_ii p0075 l5 c4 h3 "4.", chopin rondeaus p0113 l2 c2 h2 "8."), two `add column`
  of an A2 blanca in schubert sonatas_ii p0115 l3 c3 (verifier accepted both; not looked at).

## 6. A head between the two staves (the user's G4 look, liszt rhapsodies_ii p0014 l5 c5; Sonnet 5.5; `scene/ledger.py`, `scene/ledger_posthoc.py`, assembly `scene-5`)
- Fault: a head's pentagrama was the nearest staff. The upper A4 of a left-hand octave (palo down to the L beam) lies 1.5 spaces under U and 3.5 over L: read U B3 + L A4 missing.
  "One palo, one staff" is wrong in general (Debussy writes one-palo chords over both staffs: truth of debussy p0079 l4 c1).
- Rule: a head in the gap between two staffs goes to the staff whose ledger lines, all present in the ink in a row from that staff's edge, reach it; both or neither: the staff of its
  palo mates when all are in one; else the nearest. Ledger test: a thin line that stands out of the rows above and below (a beam edge is no ledger). Switch `ledger.ON`.
- gval (post hoc on the `scene-4` línea scenes + PNG, trial `scene/trial-ledger`, run `ledger-val`): 9 heads moved (liszt p0014 l5, l6; chopin minor_works p0019 l1), reader
  0.8632 / 0.9896 / 0.9842 -> **0.8684 / 0.9900 / 0.9848**, critical 60 -> 58, no row worse. Train (trial `trial-ledger-train`, runs `ledger-train` vs `ledger-train-base`): 19 heads
  in 8 líneas, 0.7570 -> 0.7617, critical 588 -> 573, no new critical row; the 7 Debussy/Mozart split chords unchanged; mozart pc3 p0011 l6 c3 stays wrong (the two ledger lattices coincide).
- Drawings looked at by the orchestrator (liszt zoom, chopin p0019): right. 8 tests (`test_granular_scene_ledger.py`); scene tests 65 pass.
- **Not in the once-measures**: gtest and pval scenes are `scene-4` (written before the rule); `scene-5` is the next version (the user told; a second pval measure only on the user's word).

## 7. Granular test, once (scene-4 + reader + checker best-v2 + same-head; `full/gtest/measure.md`; nothing tuned on it, nothing looked at but the counts below)

| stage | accuracy | intra-muestra | notas | critical | crops right / with critical |
|---|---|---|---|---|---|
| reader | 0.7754 | 0.9715 | 0.9622 | 138 | 145 / 42 |
| reader + same-head | = | = | = | 138 | (0 fires) |
| checker (best-v2) | 0.8235 | 0.9775 | 0.9710 | 108 | 154 / 33 |
| final | 0.8235 | 0.9775 | 0.9710 | 108 | 154 / 33 |

- Checker calls on gtest: 187 full pass + 1 verify + 53 doubt calls = 241 (2 780 + 4 + ~570 call-seconds); 31 corrections applied, 2 refused.
- Gap to gval (final 0.8947 / 0.9917 / 0.9919): gval was the tuning set of 3B.3.1 (scene-2 .8316 -> scene-4 .8632 there), so gval is optimistic. Critical kinds after the checker
  (107 items): figure 29, extra note 18, missing note 20, puntillo 9, sign 7, bar 4; **one crop holds 40** (liszt rhapsodies_ii p0063 l3 c1), the next 9 (liszt rhapsodies p0116 l1 c2).
  Without that crop the test would be ~67 critical in 186 crops.

## 8. Pasajes val, once (scene-4 + reader + checker best-v2 + same-head; `full/pval/measure.md`; bench runs `full-pval-<stage>`)

| stage (bench, one row a sample, 695 samples, 243 crops) | accuracy | intra-muestra | notas | critical |
|---|---|---|---|---|
| reader | 0.7424 | 0.9627 | 0.9421 | 1 079 |
| reader + same-head | 0.7424 | 0.9626 | 0.9419 | 1 082 |
| checker (best-v2) | 0.7482 | 0.9675 | 0.9478 | 972 |
| **final** | **0.7511** | **0.9676** | **0.9477** | 973 |
| GPT-6.2 Sol v3 + post (3.1.2; scored again today) | **0.8964** | **0.9878** | **0.9828** | 305 |

- Per crop (the granular measure): reader 0.7366 / 0.9639 / 0.9404 (350 critical, 179 of 243 crops right) -> final 0.7531 / 0.9697 / 0.9473 (309, 183 right).
- **The new OCR does not beat the number** (accuracy -0.145, notas -0.035). The checker gains little here (+0.009 accuracy on the bench), less than on gval (+0.032) and gtest (+0.048).
- Checker calls on pval: 242 full pass (one crop had no inputs) + 20 verify + 116 doubt calls = 378; 61 corrections applied, 8 refused.
- Critical kinds (per crop measure, 307 items): figure 127, extra note 74, missing note 63, sign 14, puntillo 8, bar 6, armadura 5, clef 3, octava 4. **10 crops hold 68 %**:
  beethoven sonatas_32 p0092 l2 c1-2 (46: two compases of long grupos of fusas below the staff), liszt rhapsodies_ii p0057 l1 c1 (32: two small extra pentagramas `X`, `Y`
  above the piano, an ossia: the scene reads only the piano pentagramas, so all their notes are missing), liszt rhapsodies p0015 l2 c1 (30), beethoven p0357 l8 c1 (27), mozart
  sonatas p0218 l5 c1 (20).
- By section (bench, accuracy ours / Sol v3): grupos 0.695 / 0.868 (151 samples), adorno 0.667 / 0.922, octavas 0.630 / 0.889, lineas-adicionales 0.778 / 0.972, claves 0.750 /
  0.867, tresillos 0.588 / 0.765, pentagramas-extra 0.375 / 0.750, manos 0.700 / 1.0; no section where ours is better (densidad 0.636 / 0.682 is the closest).
- Why val, test and pval differ so much (gval 0.895, gtest 0.824, pval 0.753 per crop): gval was the tuning set of the scene; gtest and gval are granular crops (pasajes train/dev
  pages, the same PDFs and prints the detectors trained on, other pages); pval comes from other pages of the same PDFs but its crops were picked for the hard subsections, which
  the granular sets hold less of (assumption: not measured).
- Sonnet 5.5 calls of the subphase: gval 253 + gtest 241 + pval 378 = **872**; no Haiku, no GPT-6.2 Sol, no OpenCode.
- G4 page: http://192.168.0.112:8104/g4-pval-final/ (marks to `granular/full/g4-reviews.jsonl`).

## 9. Gate G4 (2026-12-12): the user's review
- The user looked at the pasajes val page and did not accept the result: 6 marks / comments and a message (pentagramas missed, invented notas de adorno, dense passages need zoom,
  grupos with faint palos, a wrong place on a clean print, bad crops, and the rendering must keep the original's spacing). All of it, verbatim, in
  [`08-phase3B.4-prompt.md`](08-phase3B.4-prompt.md), the prompt of the next phase (a new session: Opus 5.5 orchestrator, Opus 5.5 supervisors per family of faults, Sonnet 5.5 workers).
- G4 server (port 8104) left running for the next session.
