# 08. Phase 3B.4.8: grupos and subgrupos (members of different figures in one grupo): implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.10 (hard rule 8). Brief: [`08-phase3B.4-briefs/3B.4.8.md`](08-phase3B.4-briefs/3B.4.8.md). Supervisor: Opus 5.5, 2026-12-13. Workers: 2 Sonnet 5.5. Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/subgrupos/`; tests `aitu-backend/ocr/tests/test_granular_fix_subgrupos{,_guard}.py`; data `/mnt/ssd2/aimpromptu/ocr/granular/fix/subgrupos/` (`D` below). Base: scene-6 reader (`scene6/<set>/reader`), and for the checker the stored best-v2 answers of `final4`.

## 1. The user's four G5 crops: the reader was right, the LLM checker broke them
The G5 page shows `final4/<set>/final` (reader + checker "c + guard" + same-head). In scene-6 (reader only) all four crops have every grupo figure right; each wrong figure is a checker `figure` correction (`final4/<set>/stages.json`, `per_crop[...].corrections`):
| crop (set) | checker correction (its "why") | effect alone |
|---|---|---|
| beethoven sonatas_32 p0213 l5 c1 (gval) | h8 E5 16 -> 32 ("starts the same three-beam group as h10-h15") | break |
| chopin piano_concerto_1 p0039 l3 c4 (gval) | h10 E5 8 -> 16 ("sits under a double beam shared with h14 and h17") | break |
| rachmaninoff nocturnes p0009 l1 c1 (gval) | h1, h8, h12, h15, h26: the 16th stem of five shared heads -> 8 ("single beam at bottom") | none (metric: longest stem equal), wrong on the drawing |
| chopin preludes p0041 l2 c1 (pdev) | h11, h12 A5 32 -> 64 ("run beams look like four"; the staff line under the 3 beams) | break |
The checker reasons from the rest of the grupo, exactly the user's complaint. Figure corrections alone: gval 25 = 8 fix / 12 break / 5 none, pdev 11 = 8 / 3 / 0.

## 2. Mixed grupos in the reader (scene-6; `fix/subgrupos/rows.py`, truth grupos whose units have more than one figure)
| set | mixed grupos | mixed heads | critical figure rows in them | non-mixed grupo figure rows |
|---|---|---|---|---|
| gval | 76 | 321 | 7 (5 crops) | 1 |
| gtrain | 374 | 1 675 | 33 (17 crops) | 42 |
| pdev | 83 | 428 | 0 | 17 |
On the final4 readings (checker): gval 11, pdev 0. Causes of the 40 reader rows (gval + gtrain, looked at zoomed with polys and counts, `look.py`): the Grupos net's per-side count of a two-member "8. 16" / "16 8." grupo: (a) a staff line next to a short stub drawn as an extra level (16 -> 32: mozart klavierstucke p0069 l7 c2, mozart sonatas p0006 l5 c3, beethoven p0058 l5 c4, debussy p0341, p0418), (b) a stub given to the neighbour (8 -> 16: polonaises p0074), (c) a stub missed (16 -> 8, 32 -> 16: schumman pw4 p0134, pw2 p0083, liszt rii p0039, debussy p0381, rachmaninoff pc3 p0014), (d) a member lost or read 4 (faint print: debussy p0297, rachmaninoff p0020; not this step).

## 3. What was written
- `ink.py` (supervisor; filters added by worker 1): the líneas gruesas touching a member's own palo on one side, counted in 3 columns 0.35 / 0.55 / 0.75 SP beside the palo (`geom.beam_runs` from the beam's outer edge inward); runs thinner than 0.6 of the grupo's measured beam thickness dropped (staff lines), merged runs divided (`round((L + gap) / (t + gap))`), runs farther than 3 gaps from the last beam or beyond the polys' pack + 0.5 t dropped. Defined only when the columns agree.
- `step.py` (`ON`, `CFG`; `apply(scene, img) -> (scene, info)`, `step` for `base4.posthoc`): an inner side of a member takes the ink count n when n >= 1, |n - net| = 1, >= 2 columns, beam thickness measured (0.2-0.9 SP), and every other defined inner side of the grupo agrees with the net (>= 1). Outer sides never change. Changes in `params.subgrupos`, `figure` rewritten. `Cfg.polys` (on): the polys made to agree with a changed side (an ink beam with no poly -> a stub poly; a facing pair beyond the smaller count -> stubs on the member with more; a poly the ink does not show -> `scene["dropped"]`, `detector: subgrupos`, why `staff-line` | `no-ink`). Real data: stubs added gval 7, gtrain 12, pdev 1; no removal (the false staff-line levels were never separate polys).
- `trial.py` (`--set --name [--off] [--rules]`: step on the scene-6 scenes -> `D/trials/<set>-<name>/`, measure against the scene-6 reader, mixed rows, rules), `rows.py`, `rules.py`, `pics.py`.
- `guard.py` (`guard(corrections, ids, boxes, scene, img, text=None) -> (kept, refused)`): a checker `figure` correction of a grupo member's head is refused when the member's own ink backs the scene's count (a defined side equals max(left, right), none higher), or when it gives a shared head's stem the other stem's figure. `guard_measure.py`: offline on the stored answers (no LLM call), `D/guard/measure.md`.

## 4. Numbers
### 4.1 The step, reader only, against scene-6 (`D/trials/<set>-final3/measure.md`; run `python -m lab.granular.fix.subgrupos.trial --set X --name N --full --rules`)
| set | scene-6 acc / intra / notas, critical | step | crops better / worse | mixed figure rows | changes |
|---|---|---|---|---|---|
| gval | .8842 / .9917 / .9891, 43 | .8895 / .9922 / .9901, 40 | 2 / 0 | 7 -> 4 | 9 |
| gtrain | .7913 / .9838 / .9809, 322 | .7960 / .9843 / .9814, 315 | 6 / 0 | 33 -> 26 | 18 |
| pdev | .7820 / .9868 / .9807, 75 (bench 485) | identical (bench 485) | 0 / 0 | 0 -> 0 | 2 |
Better: gval debussy p0125 l1 c1-2, mozart klavierstucke p0069 l7 c2; gtrain beethoven p0058 l5 c4, debussy p0341 l4 c1, p0418 l3 c1-2, mozart sonatas p0006 l5 c3, schumman pw2 p0083 l1 c2, pw4 p0134 l4 c1. 8.8-9.4 ms a línea (CPU). Variants (worker 1): first rule without filters gtrain 324 with 8 worse; share 0.8 / 0.6 2-3 worse; min_others 0 many worse; one column 1 worse (a thick staff line); a staff-line run test 1-15 worse (off). Switch off: 169 gval línea JSONs byte-identical, 190 readings identical (`D/trials/gval-off-full`).
### 4.2 The figure guard on the checker, offline (`D/guard/measure.md`, `python -m lab.granular.fix.subgrupos.guard_measure`, 18 s)
Refused figure corrections (effect alone fix / break / none): gval 12 of 25 (0 / 7 / 5), pdev 2 of 11 (0 / 2 / 0); no fix refused. Policy "c + guard" (today's final) -> "+ figure guard": gval .8684 / .9896 / .9897, 40 critical -> .8842 / .9927 / .9919, 33 (worse vs reader 7 -> 4; mixed rows 11 -> 4); pdev .7970 / .9893 / .9862, 56 -> .8045 / .9895 / .9868, 54 (bench .7256, 374 -> .7383, 360). The four user crops: every wrong correction refused; the guarded readings equal the scene-6 reader (right). Kept breaks: 5 gval, 1 pdev (heads not in a grupo member in the scene, or dot/hollow corrections). Not measured: the guard on top of the step (the stored answers were made on the scene-6 readings).

## 5. Rule checks (fresh base `D/rules-scene6-<set>/` -> step `final3`)
`subgrupo-own-beams` gval 2 -> 0, gtrain 8 -> 0, pdev 0 -> 0; `subgrupo-staff-line-beam` 0 -> 0 everywhere (finds the synthetic case; the one real staff-line poly seen, rachmaninoff pc3 p0012 g11, is thicker than the median line: weak check); `zoom-beam-pair` 1 / 11 / 1 unchanged (it rose to 17 on gtrain before the poly update); every other rule unchanged (`ornament/alteracion-of-ornament` gtrain 3, pdev 2 in the base already, `D/rules-scene6-<set>-ornament/`).

## 6. Pictures (looked at zoomed, compared with the truth)
`D/pics/guard-<crop>.png` (the four user crops: red = G5 final, green = now; all right), `D/pics/step-mozart__klavierstucke__p0069__l7__c2.png` (32 -> 16: the 4th staff line was a level), `step-schumman__piano_works_4__p0134__l4__c1.png` (16 -> 32: a third stub), `step-debussy__full_works__p0418__l3__c1-2.png`; supervisor drawings with polys: scratch `m69g6.png`, `abcd.png`; worker 1: `/tmp/claude-1000/s/847299105861/scratchpad/sg/ba_*.png`.

## 7. Left
gtrain 26 mixed rows: net counts wrong on both sides of a gap (the local test does not fire), members lost on faint prints (debussy p0297, rachmaninoff pc3 p0020), liszt rii p0039 l1 c2 (no stub visible in the ink). The figure guard needs the orchestrator to put it into the checker stage (`final4.stages` / the 3B.4.11 chain): `fix.subgrupos.guard.guard(corrections, ids, boxes, linea_scene, img, text=proposed)` after the place guard.
