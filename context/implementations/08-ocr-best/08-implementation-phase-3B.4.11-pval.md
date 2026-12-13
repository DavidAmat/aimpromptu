# 08. Phase 3B.4.11: pasajes val once with the chain of round 2 (notes of the Sonnet 5.5 worker; only AI agents read this)

Brief: `08-phase3B.4-briefs/3B.4.11-pval.md`. Code `aitu-backend/ocr/lab/granular/pval7/` (`scenes.py`, `pipeline.py`, `checker.py`, `budget.py`), test `ocr/tests/test_granular_pval7.py`. Data `/mnt/ssd2/aimpromptu/ocr/granular/pval7/`.
Every guarded step was claimed in `full/once.json` with the reason "3B.4.11 round 2: scene-7 chain, the user's word of 2026-12-13" (`pval scene`, `pval read`, `pval checker`, `pval measure`).

## 1. Scenes (2026-12-13 ~10:50)
- pval's scenes of 3B.3.5 are scene-4 (before the ledger rule), so scene-5 was made fresh as `base4/scene_pdev.py` did for pdev: `scene.run --split pval --crops-file pval7/crops.txt --out pval7/scenes-5` (fast mode, workers 1, 3 pages in flight, 3 helpers, cores 18-21).
  196 líneas in 344 s; 2 líneas (debussy full_works p0195 l3, p0198 l2) ran out of GPU memory (the other project holds 11 GB): resumed with `--pages-in-flight 1 --worker-gpu-mb 6000 --resume` under its own `--again` reason: 197 líneas, 243 of 243 crops.
- pentagramas step (`pval7.scenes pent`, `fix.pentagramas.run.process/reread`, GPU): 3 líneas with an added staff, read again (beethoven sonatas_32 p0092 l2, mozart sonatas p0126 l6, p0218 l5), 58 s.
- scene-6 chain (grupos, zoom, adornos, parity; `base4.posthoc.apply_step` with the split name `pval` registered in the process): 52 s, 52 líneas changed. scene-7 chain (subgrupos, adornozoom, heads, ornament): 129 s, 75 líneas changed (adorno zoom 621 ms a línea).
- Reader (`pval read`, claimed): 243 of 243 crops read, 0 errors, 0 missing scenes, 0.6 s. No pval crop is a granular test crop (ids compared: 0). 2 pval crops are in `bad_crops()` (liszt rhapsodies_ii p0057 l1 c1 and c1-2; the third bad crop is a pdev one): read, left out of the choice and of every measure.

## 2. Choice (before any call)
- The rule checks looked up each línea's grey image by name under fixed roots of the tuning sets: for pval `place-phantom-ledger` answered "no image: not checked" for every crop (242 "violations", +4 need each). The driver adds pval's scene-7 root to the `ROOTS` of the place / ornament / subgrupos rules, `BASE` of the grupos rules and `ROOTS` of the pentagramas rules in its own process (`pipeline.point_rules_at_pval`; no `fix/*` file edited). The first choice (with the bogus rows) and the second chose the same 16 crops.
- `final5.choose` (`--n 50 --max-calls 50`, scene-7 readings, rules on the readings, no truth): **16 crops of 241** (92 crops have some need; the 50-call cap stops the list).
- **Calls this choice makes: full pass 16 + doubt calls 33 = 49 certain; verify (sign / add corrections of the full answers) about 1 and repairs unknown; expected 50; hard stop 55.** (`choose/calls-planned.json`, `choose/choose-50.md`.)

## 3. The calls (`pval checker` claimed; cores 18-21; every call through `pval7/budget.py`, hard stop 55)
- **50 `claude -p` calls (Sonnet 5.5), 0 failed, 0 repairs**: full pass 16 (one a crop of the 16 chosen, 549 call-seconds), verify 1 (the only sign / add correction: `sign h36` of beethoven sonatas_32 p0357 l8 c1, rejected), doubt calls 33 (124 s wall for 33). Total 881 call-seconds, $2.48 by the CLI's count; wall about 6 minutes. `calls-count.json` (50) = the lines of `checker/calls.jsonl` tagged `pval7` (50).
- Answers `checker/answers/pval7/{sonnet-v2,sonnetver-v2,sonnetdoubt-v2,sonnetplus-v2,best-v2}`; combined 28 corrections (figure 22, place 4, remove 1, sign 1); policy c drops `sign`; place guard refused 0; subgrupos guard refused 1 (rachmaninoff concerto 3 p0026 l5 c1 h8 -> 32, a right correction).
- Not chosen (225 crops): reader -> same-head. `final/stages.json`.

## 4. Measure once (`pval measure` claimed, 2026-12-13 11:22; `measure.{md,json}`)
241 crops (243 minus the 2 bad crops; 0 granular test crops among them); 3B.3.5's stages measured again on the same 241. Critical rows: per crop / bench (693 samples).

| stage | accuracy | intra | notas | critical | bench acc / intra / notas | bench critical |
|---|---|---|---|---|---|---|
| 3B.3.5 reader | 0.7427 | 0.9661 | 0.9456 | 312 | 0.7446 / 0.9634 / 0.9437 | 1041 |
| 3B.3.5 final | 0.7593 | 0.9716 | 0.9517 | 276 | 0.7532 / 0.9683 / 0.9491 | 940 |
| scene-7 reader | 0.7635 | 0.9772 | 0.9691 | 183 | 0.7590 / 0.9775 / 0.9699 | 571 |
| checker (c + place guard) | 0.7635 | 0.9788 | 0.9730 | 161 | 0.7590 / 0.9787 / 0.9725 | 523 |
| final (+ subgrupos guard + same-head) | 0.7635 | 0.9786 | 0.9726 | 163 | 0.7590 / 0.9785 / 0.9721 | 529 |

- The 3B.3.5 published numbers (243 crops, 695 samples): final 0.7531 / 0.9697 / 0.9473, 309; bench 0.7511 / 0.9676 / 0.9477, 973.
- Final against 3B.3.5's final: 18 crops better, 12 worse; reader against reader: 18 / 2. Final against the scene-7 reader: 7 / 2.
- The 16 asked crops: critical reader 94 -> checker 72 -> final 74 (3B.3.5 final 149); the 225 others: 89, unchanged by the checker.
- Corrections alone against the truth: applied figure 18 fix / 1 break / 2 none, place 3 / 0 / 1, remove 1 / 0 / 0; refused by the subgrupos guard figure 1 fix; sign (dropped) 1 break.
- Critical by kind, 3B.3.5 final -> final: extra note 60 -> 15, figure 130 -> 75, missing 46 -> 21, puntillo 8 -> 14 (worse), sign 16 -> 22 (worse), armadura 5, bar 6, clef 1, octava 4 (same).
- Crops worse than the reader: rachmaninoff preludes p0114 l3 c1 (1 -> 4: the figure correction h47 -> "8." breaks a chord that shares a dotted eighth's stem), schumman piano_works_4 p0104 l5 c4 (5 -> 6: the same-head fix; the checker's two figure corrections there change nothing).
- Worse than 3B.3.5's final and not asked: liszt dances p0014 l3 c1 0 -> 3, liszt rhapsodies p0023 l3 c2 0 -> 2, chopin nocturnes p0035 l4 c1 1 -> 3, p0075 l5 c2-3 1 -> 3, and 8 more by 1 (list in `measure.md`).

## 5. Rules on the final (`rules.md`, scene-7 scenes, CLEF_PLACE on)
1 (staff cut short) 2; 2 (bad crops) 2 in pval; 3 (adornos) 0; 4 (puntillo) 6 (puntillo-pentagrama 1, rendering-puntillo-over-head 1 -> 5: the checker's corrections in debussy p0195 l3 c1); 5 and 6 (grupos) 0; 7 (rendering-position) 13, rendering-order 0. Also grupo-white-gap 7, zoom-beam-pair 8, zoom-box-outside 2, zoom-dup-member 1, grupo-other-pentagrama 1. Reader -> final: 36 -> 40 rows.

## 6. Time and tests
Scenes 5.7 min + 2 min resume, pentagramas 1 min, scene-6 52 s, scene-7 129 s (adorno zoom 621 ms a línea), reader 1 s, choose 1 min, checker 6 min, rules 100 s, measure 7 s. Tests (CPU): `test_granular_pval7.py` 9 + final5 choose / stages, scene7, full_once: 30 passed.

## 7. What looked wrong
- Harness: the rule modules find a línea's image by name under tuning-set roots only; for pval they gave 242 false `place-phantom-ledger` rows (the choice came out the same 16 crops). Patched in the driver's process (no `fix/*` edit); the modules should learn a root list.
- 92 of 241 crops have some need; the 50-call cap takes 16, so the checker leaves most pval errors (puntillo, sign: worse than 3B.3.5's all-crops checker) untouched.
- The subgrupos guard refused a right correction (+1); the same-head fix cost +1 on one crop.
