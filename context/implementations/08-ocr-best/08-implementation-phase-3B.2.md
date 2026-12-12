# 08. Phase 3B.2: one detector per casuística: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 5. Orchestrator: Opus 5.5. Started 2026-12-10. Only AI agents read this file.

## 1. Decisions of the orchestrator
- The contract of every detector (rules, output, measure) is one file: `aitu-backend/ocr/lab/granular/det/README.md`.
- No detector starts from D3L weights: D3L saw the truth of crops that are now granular val and test.
- Training on whole pasajes crops of the granular-train page groups, with every full record of the pool (2 610 grupos, not the 1 888 capped
  samples) and an ignore mask over what no record explains; granular val / test tiles only measure.
- The measure is written by another agent than the detector, and proven on the truth and on mutations before any result.

## 2. Grupos
- 2026-12-10 12:06 local: kb-compute claim of `aimpromptu` (4 h). Two Sonnet 5.5 subagents: the detector (`lab/granular/det/grupos/`), the
  measure and the baseline of the OCR of today (`lab/granular/det/measure_grupos*.py`, `baseline_grupos.py`, `review_set.py`).
- 2026-12-10 (measure agent's report; claims not yet checked by the orchestrator): tools `measure_grupos.py`, `measure_grupos_crops.py`,
  `baseline_grupos.py`, `review_set.py`, 44 tests, truth-as-prediction 100 %. **Baseline = the OCR of today**: granular val 187 of 237 main grupos
  right (78.9 %), precision 80.6 %; whole pasajes crops (granular-val page groups or no granular group, 190 crops) 296 of 442 grupos exact
  (67.0 %), 11 failures caused by a head and 135 by the grupo. Main cause: missing palos (26 of 50 wrong on val); a wrong figure only 1 of 50.
  Review server on 8103 must be restarted before G3 (it has the old `review.py`, without `order`).
- 2026-12-10 15:33, first version done (Sonnet 5.5; code `lab/granular/det/grupos/`, weights `models/det/grupos/g234` = the mean of the maps of g2, g3, g4; a
  U-Net of 3.1 M parameters each: beam and palo masks, heads, tips with left / right counts, links to the previous and next tip; the counts proven on the ink by
  `grupos.find_grupo`). The orchestrator ran the measures again, same numbers (score threshold 0.5):

  | | OCR of today | detector |
  |---|---|---|
  | granular val, 237 main grupos right (members + figures) | 187 (78.9 %) | **236 (99.6 %)**, precision 100 % |
  | whole pasajes crops, 442 grupos exact | 296 (67.0 %) | **415 (93.9 %)**, precision 92.2 % |

  The ensemble, the score and the decode were chosen on val: optimistic. The one miss on val is a right grupo with score 0.22. Test not read yet.
- Round 2, the 27 whole-crop failures (9 drawn and looked at by the orchestrator): about 15 have the right palos and figures but a wrong or missing HEAD on one member
  (a member whose head is plainly printed gets no head; a chord's far head); 5 are fusas grupos of 4 to 29 notes split; 3 a count one off; 2 a palo that the print
  broke. Two drawn ones look right (truth or ledger place in doubt).
- 2026-12-10 15:45: two Sonnet 5.5 subagents: round 2 of Grupos (heads of a member, long grupos, a training without 4 PDFs); the detectors on full líneas
  (`lab/granular/det/lineas.py`).
- 2026-12-10 17:05, round 2 (Sonnet 5.5; decode only, weights still g234): heads of a member looked for along the whole palo, two tips on one stem = one palo, weak tips
  inside a chain, score threshold 0.05. A retraining with 168 more grupos (r2m) gave no gain and is not used. The orchestrator ran val again: **tiles 237 of 237,
  whole crops 427 of 442 (96.6 %; palos and figures right whatever the heads 432, 97.7 %)**. Not checked by the orchestrator: PDFs never seen (model u2, 4 PDFs
  left out): 211 of 211 tiles, whole crops 346 of 359 (the same 13 fail with the models that saw those PDFs).
- **Granular test, read once (g234, threshold 0.05)**: tiles **232 of 236 (98.3 %)**, precision 98.3 %; whole crops (187) **404 of 440 (91.8 %)**; palos and figures
  whatever the heads 423 (96.1 %). Val was optimistic (100 % and 96.6 %). Weak: fusas y semifusas, 26 of 29 tiles and 39 of 55 on whole crops; 8 of the 16 come
  from one page (debussy full_works p0205, tremolos of fusas that cross the hands). The target of 0.99 per subgrupo is met on val, not on test for fusas and 2-corcheas (29/30).
- Open doubt in the measure (agent's claim, not checked): `measure_grupos_crops.head_place` gives a predicted head the OCR head's place, wrong in about 4 ledger heads.
- G3 sets: `grupos-fallos` (34 wrong grupos of the whole test crops, `lab/granular/det/review_crops.py`) and `grupos-aciertos` (30 right at random, 3 per subgrupo).
  Do not tune on them: test is spent. GPU claim released 17:04.
- 2026-12-10 17:10, the user's G3 review: `grupos-aciertos` 0 marks; `grupos-fallos` 7 marks: 6 the same fault, "inaceptable": the red box takes líneas gruesas of
  another pentagrama; the 7th (debussy p0414 l3 c3 -902) is "está bien", the crop cuts the grupo. Cause (looked at): when `grupos.find_grupo` refuses, the polys come from
  `polys_from_mask`, which takes every beam in the x range of the grupo at any height; the palos are right. **About 9 % of the predicted grupos on whole crops have it**
  (white of more than 1.5 spaces between líneas gruesas: val 44 of 467, test 43 of 461, all with `refused`). The measures did not see it: tiles rarely fall back (the
  reported línea gruesa P 100 % is of tiles), and the crops measure does not look at the polys. Rule: det/README.md section 2.1. Sent to a Sonnet 5.5 subagent.
- The user's sign of a shared grupo (palos up and down) against the pool: 117 of 138 shared grupos have it, 21 do not (a long palo of one hand reaches the other
  hand's líneas gruesas): so "a palo of both pentagramas comes out of the same líneas gruesas" is the rule, up and down its usual sign.
- 2026-12-10 17:45, the red box fixed (Sonnet 5.5): in `predict.py`, a grupo that `find_grupo` refuses is tried again with white gaps of up to 4 rows closed in the ink, else
  only the pieces of the beam mask that its own palos reach (`palo_polys`); the pentagramas (`staffs`) are an optional input; `det/check_grupos.py` checks README 2.1 on
  every grupo. Refusals were mostly (56 of 76) palos with white rows in the print. **The orchestrator's own check** (`fix-polys/orchestrator_check.py`, other code): white in a red
  box or a línea gruesa with no palo: val crops 48 of 467 -> 1 of 460 (a 14 px step of a real shared grupo, rachmaninoff concerto 3 p0008), test crops 44 of 461 -> 0.
  Official numbers unchanged (tiles 237 of 237, crops 427 of 442). Predictions: `det/grupos/fix-polys/`.
- The orchestrator looked at all 44 test grupos that had the fault, corrected: each red box holds only líneas gruesas of its own palos. Minor, left: a bar that runs up to 20 px past the
  last palo where the print goes on; 2 pieces of a grupo cut by the bottom edge of the crop (schubert sonatas_ii p0021 l3, maybe the línea below).
- Agent's claim, not checked: 3 shared grupos predicted on val that the truth lacks (debussy p0103 l5 c2, p0359 l1 c3, p0364 l4 c2).
- Set `grupos-corregidos` (44) given to the user: waiting for the OK of Grupos (G3).
- 2026-12-10, **the user's OK for Grupos (G3)**: "all good... I think that you solved it correctly" (each image of `grupos-corregidos` shows one grupo of the several in it).
- The user (2026-12-10): the reader will run on whole líneas (both hands), all líneas and pages in parallel: every detector must also be tried on
  full líneas and on PDFs it never saw (granular splits are by page group, so val shares PDFs with train).

## 3. Silencios
- 2026-12-10 13:25: started in parallel with Grupos (the user's order, an exception to "one at a time"). One Sonnet 5.5 subagent.
- 2026-12-10 14:40, first version done (Sonnet 5.5; code `lab/granular/det/silencios/`): three small U-Nets (r3, r5, r6; mean of the probabilities, 2.2 M
  parameters each), five heat maps + box distances at stride 4, threshold 0.4 (ensemble and threshold chosen on val). Trained on real silencios pasted on real crops;
  blobs with no label ignored. The orchestrator ran the measure again: **granular val 91 of 92 right** (redonda-o-blanca 16/16, negra 29/29, corchea 30/30,
  semicorchea 14/14, fusa 2/3), 0 errors. Whole val crops (190): 91 right, 0 errors counted, 68 on labelled silencios with no final box, **91 unknown**.
- Agent's claims, not checked: PDFs never seen (4 PDFs left out, the recipe before round 3) recall 91/91, precision 92/93 on tiles, 3 errors + 25 unknown on whole
  crops; GPU 31 ms and CPU 0.95 s per stitched línea of 2 100 px. A real full línea is not measured.
- Sol not used: `sol.py` stops at 85 % of the weekly Codex window (it is at 91 %, reset 2026-12-14); the limit was left as it is. The unknowns go to the user
  instead: review set `silencios-nuevos` (91 tiles, `review_unknowns.py`). The orchestrator looked at the 10 least sure: 9 real silencios, 1 slur piece read as redonda.
- Restart of the review server (8103) refused by the permission check: sets work, only the `order` field (errors first) is not respected until it is restarted.
- Open: the user's look at the 91 -> real precision on val; then granular test once -> G3. Puntillos of silencios: not predicted (always null).
- 2026-12-10 15:22, the user's review of `silencios-nuevos`: 2 of 91 wrong (both ligaduras read as redonda; "casos muy menores, en general MUY BUEN TRABAJO"). Applied:
  `apply_review.py` -> `/mnt/ssd2/aimpromptu/ocr/granular/det/silencios/user-labels.jsonl` (read by `known.py`; val crops, so never trained on). Whole val crops now:
  180 right, 2 wrong, 0 unknown (precision 98.9 %). Recall on the whole crops is not known: most labels there come from the detector itself.
- **Granular test, read once (2026-12-10)**: 103 of 104 right (redonda-o-blanca 18/18, negra 28/29, corchea 30/30, semicorchea 27/27, no fusa), 0 wrong. Whole test crops
  (187): 102 right, 1 wrong, 65 unknown (not looked at). Looked at by the orchestrator: 2 negras missed high above the staff in one crop (scores 0.25 and 0.39), 1 grace
  flag with its slash read as corchea (0.45); the 4th row ("missed" redonda, schubert klavierstucke_i p0012) is a fault of the measure: it is found with 0.98.
- The user's praise is taken as G3 for the val page; the box of the checklist stays open until 3B.2.2 on full líneas and the viewer layer (3B.2.5) are done.

## 4. Full líneas (2026-12-10, Sonnet 5.5; `lab/granular/det/lineas.py`, `lineas_measure.py`; outputs `/mnt/ssd2/aimpromptu/ocr/granular/det/lineas/`)
- Same result on the full línea as on the crop alone: grupos 415 of 442 exact (2 gained, 2 lost, all borderline), silencios 180 right, 2 wrong, 1 missed (+1 real
  one found that has no label). 415 is with no score threshold; with 0.5 it is 411 both ways.
- Time (10 pages of 10 PDFs, 5.3 líneas a page, GPU shared with a training and another job): all líneas of a page in parallel 2.5 s a page (median 1.75), one by one
  5.8 s; pages in a chain 32 pages a minute. CPU alone, 1 page, one línea after the other: 63 s. The slow part is the decode of Grupos (`grupos.find_grupo`, pure Python).
- MuPDF draws a scan a little differently whole and through a clip (and caches it): `cut_page` empties the cache before each draw.

## 5. Claves and Armadura
- 2026-12-10: started after the user's OK of Grupos. One Sonnet 5.5 subagent.
- **The detector** (`lab/granular/det/claves/`): own CenterNet U-Net (2.9 M parameters), two networks averaged (r3 + r4), threshold 0.4, trained on granular-train pages with
  pasted claves and armaduras; then code groups the signs into armaduras. Pentagramas from the OCR (crops) or the Phase 1 segmenter (full líneas). 0.064 s a línea on the GPU.
- **The orchestrator's round** (no training, rules only): the measure ran again and gave the agent's numbers, but the agent's saved crop folder was an older run (11 white borders;
  0 after predicting again). Drawing what the rules threw away showed **real changes of armadura lost**, which the measure cannot see (1 val sample of them). Fixed in `rules.py` / `predict.py`:
  a clave has a fixed place and size (the brace read as sol and the corchea silencio read as fa are out); the fa box holds its two dots; becuadros may cancel any part of the old armadura, stand
  after the new signs, or stand at the end of the línea when both pentagramas show them; an armadura in the middle of a línea that only one pentagrama shows is out.
- Predictions: `/mnt/ssd2/aimpromptu/ocr/granular/det/claves/final/` (unseen PDFs: `h2-final/`).

| | clave de sol | clave de fa | sostenidos | bemoles | cambio con becuadros |
|---|---|---|---|---|---|
| val, whole crops, found | 61/64 | 57/59 | 28/28 | 30/30 | 1/1 |
| **test, whole crops, found (read once)** | 63/65 | 59/62 | 29/29 | 30/30 | 1/1 |
| test, tiles | 29/30 | 28/30 | 27/29 | 30/30 | 1/1 |

- Every miss drawn and looked at: on test crops all 5 are **wrong truths** (the box on half a clave, on a stem, on a parenthesis); on val 4 of 5 are, the 5th is real (a big clave de sol in the
  middle of a línea, liszt dances p0006 l6, score 0.36).
- Start of the línea, clave + armadura with its count, per pentagrama: val 87/87; PDFs not seen in training 111/113 (one real error: 4 bemoles glued, read as 3; the other is an empty pentagrama).
- Every armadura in the middle or at the end of the 169 val líneas (17 places) looked at: all real; 2 have a wrong count in one hand only.
- **For 3B.3**: both hands always carry the same armadura; when the counts differ, the reader can correct one with the other.
- Wrong truths found (dataset frozen, not fixed): `det/claves/truth-suspect.txt` + test crops beethoven p0052 l4 c6, sonatas p0127 l1 c5, debussy p0188 l5 c1, p0414 l3 c3, mozart sonatas p0033 l6 c1.
- Review set `claves-armadura` (37 tiles, `review_set.py`) -> G3 with the user.

## 6. Octavas
- 2026-12-10: started while the user reviews Claves and Armadura. One Sonnet 5.5 subagent.
- **The detector** (`lab/granular/det/octavas/`): own U-Net (1.4 M, maps of dashes, of the 8 and of the 15) trained on real train crops with drawn octavas; code joins the dashes into one octava. Weights
  `/mnt/ssd2/aimpromptu/ocr/models/det/octavas/final`, predictions `/mnt/ssd2/aimpromptu/ocr/granular/det/octavas/final/`. 0.14 s a línea on the GPU. Plain image code alone: 6 of 12, 121 wrong.
- **The orchestrator's round**: (1) some lines stopped before their last dash: `finish.py` follows the ink to the last one; (2) the hook has a box of its own and the line's box is thin, as the truth's;
  (3) what the rules threw away, drawn: one real octava (liszt dances p0006 l6, a faint 8); a faint 8 now counts before a line of 4 spaces or more. Nothing else real in it.
- The dataset knows few octavas (12 on the val crops) and some of its boxes are wrong, so the measure reads low; every octava found was looked at instead:
  - **val, 169 full líneas: 36 found, 36 real**; one 8 is boxed by half (debussy p0385 l3). The measure says 9 of 12 right: of the other three, one truth box holds the fingering 5, one covers part of the
    line, one is a 66 px stub beside the real octava.
  - **test, read once (before (3) and before "a hook ends the octava")**: 10 of 11 right by the measure, the 11th a wrong truth end; 28 found, 27 real by eye, 1 doubtful (a strip cut by the bottom of the image,
    chopin polonaises p0009 l4).
- Agent's claim, not checked: on 89 líneas of 4 PDFs left out of a training, 20 found, 20 real. A missed octava that the rules did not even see is not measured. No real 15ma or 15mb exists in train: untested.
- Review set `octavas-nuevas` (36 tiles) -> G3 with the user.

### 5.1 Claves and Armadura: the user's review (2026-12-10, `claves-armadura`)
- "En general, está bien". Two remarks: a "clave de sol" that does not exist (a wrong truth, no box: right) and **a clear clave de sol missed** (liszt dances p0006 l6 c8), to be found.
- Cause, by erasing the neighbours one at a time: not the claves de fa (no change), but the becuadro and the chords pressed against it. Its score at 75 % of the size is 0.94, at 100 % 0.36.
- Two trainings did not fix it (r5: claves of every size, 0.09; r6: claves squeezed between notes of real measures, 0.42): not used. **Fixed without training**: the claves are also looked for at
  75 % of the size, counted from a score of 0.6 (`predict.SMALL`). It is found with 0.92; over the 169 val líneas it is the only new clave and none is lost. GPU 0.10 s a línea (was 0.064).
- The granular test was not read again: its numbers above are from before this change.

## 7. Alteraciones
- 2026-12-10 19:50: started on the user's word, while Octavas is being built. One Sonnet 5.5 subagent. Puntillos y números (the other half of this item of the plan) come after it.
- **The detector** (`lab/granular/det/alteraciones/`): own CenterNet U-Net (2.9 M, run r2), trained only on granular-train pages with real signs pasted in crowded places; code gives the pentagrama and the
  place, and the Claves and Armadura detector says which signs belong to an armadura. GPU about 0.16 s a línea with it. Outputs `/mnt/ssd2/aimpromptu/ocr/granular/det/alteraciones/final/`.
- **The orchestrator's round**: the agent's numbers hold. The network labelled a diagonal stack of becuadros before an acorde as signs of an armadura and they were lost in silence (3 in rachmaninoff
  sonatas p0127): now only the Claves and Armadura detector can take a sign out. 3 fixed on the crops, 2 on the tiles, no new error.

| whole crops | sostenido | bemol | becuadro | doble sostenido | doble bemol | all |
|---|---|---|---|---|---|---|
| val: found with its box and kind | 176/176 | 107/108 | 187/187 | 10/10 | 1/1 | **481/482** |
| val: and the place right too | 165 | 105 | 183 | 10 | 1 | 464 (96.3 %) |
| **test (read once)**: found with its box and kind | 180/180 | 106/107 | 201/201 | 9/9 | 1/1 | **497/498** |
| test: and the place right too | 174 | 103 | 201 | 9 | 1 | 488 (98.0 %) |

- The place is wrong by one step in 17 val signs, most on ledger lines: the agent's claim is that the truth's own boxes give 96 % too. **For 3B.3**: the note of a sign is its nearest head in pixels, not
  a place computed from the pentagrama.
- Extras on test, 13 looked at: 4 real errors (two fingering digits and the slash of a nota de adorno read as doble sostenido; half a sostenido read as becuadro); the others are real signs that the
  dataset lacks, one wrong kind in the truth, and a sign cut by the crop's edge. val: 6 extras, looked at: signs at the crop's right edge.
- Full val líneas: 459/482 with place (22 wrong places), 4 other errors. Agent's claim, not checked: on 4 PDFs left out of a training, 0.958 recall and 0.953 precision, the same as with them.
- Review set `alteraciones-nuevas` (36 tiles) -> G3 with the user.
