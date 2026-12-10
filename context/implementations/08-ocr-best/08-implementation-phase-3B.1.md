# 08. Phase 3B.1: the granular dataset: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 4. Orchestrator: Opus 5.5. Started 2026-12-08. Only AI agents read this file.

## 1. Decisions of the orchestrator

- The sample rules are one file that every script applies: `aitu-backend/ocr/dataset/granular/README.md` (slugs, label set per categoría,
  which element is one sample, match rules, silencio candidates, the element record, the tile). Changes go through the orchestrator.
- `picado` added as a box label (the plan's list in section 2.4 has no label for the subgrupo `picado`).
- `misma-nota-dos-lados` read as: the same pitch in two units of one column and pentagrama (a head with `=`, or one head with two stems, or
  two heads side by side, one per voice). To be confirmed by the user at G2.
- A grupo whose heads and stems match but whose OCR join differs from the truth is still `auto`: the truth says which units form the grupo;
  the OCR gives only where. Haiku is needed only where heads or stems cannot be matched (plan 3B.1.3 says "where the match fails").
- A tile also holds every other known box of its label set (`main: false`), and counts the unknown ones (`unknown_inside`), so that a detector
  of 3B.2 does not learn a visible object as background.
- D3L maps of the train crops go to a new cache (`/mnt/ssd2/aimpromptu/ocr/granular/maps/`), not into `runs/l1-cache/D3L/`, so that the viewer
  of `lab/ocrview/` keeps its crop list (it globs that folder).

## 2. Facts found at the start

- Train and dev crops in `splits-3.1.csv`: 948 + 154; about 80 of them have no `.ann` (crops removed in Phase 3.8 reviews): skipped.
- D3L maps cached for dev (154) and val (261) only; train needs the net (CPU).
- The 07 reader's page cache (`runs/_cache/baseline07/`) is missing for 921 of the 1 102 train and dev crops: the matcher cannot rely on the
  07 marks (octavas, trinos, clefs); it uses the truth and the ink.
- The format writes a `rest N` mark for a column of silencios (no head in any pentagrama): a partial truth for silencios.

## 3. Tasks

### 3B.1.1 categories and validator
- `dataset/granular/categories.yaml`, `lab/granular/schema.py` (`validate_sample`, `validate_file`, CLI), `tests/test_granular_schema.py`: 21 passed
  (run by the orchestrator). `linea-gruesa` level checked only when present.

### 3B.1.2 the OCR of today
- `lab/granular/run_ocr.py` (+ optional `maps`, `out` parameters of `lab/ocrview/build.py::one`, defaults unchanged). Full run 2026-12-08:
  1 020 crops (train + dev with a `.ann`), 385 s, 0.38 s a crop (net 0.25 s on the 865 train crops without cache), 1 failure
  (`liszt__rhapsodies__p0117__l1__c1`, segmenter and ctx disagree). Identity with the viewer's JSON on 2 dev crops (7 keys); D3L maps run
  again on the CPU differ from the cache by <= 0.001.

### 3B.1.3 the matcher
- `lab/granular/match.py` (notes, grupos, alteraciones, puntillos, números, adorno, trinos), 42 tests; `lab/granular/marks.py` (claves,
  armadura, octavas, silencio candidates), 15 tests.
- First full run (2026-12-09), train 870 crops (logs `/mnt/ssd2/aimpromptu/ocr/granular/match-*-{train,dev}.log`):
  - units train: grupos 2 276 full / 205 failures (91.7 %), alteraciones 2 870 / 64, figuras sueltas see log, puntillos-y-números 702 / 43,
    notas de adorno 135 / 28, trinos 88 / 3. Failure reasons: stem-missing 166 (grupos 124, mostly fusas), head-missing 126, dot-missing 49.
  - units dev: 1 781 full, 83 failures.
  - marks train: claves 647 / 57, armadura 384 / 78, octavas 84 / 19; silencio candidates 1 896 (dev 390), about 15 % real (an estimate of
    the subagent on 58 candidates of 7 dev crops): too many for the Haiku cap -> sent back for a stricter shape filter (target >= 60 % real,
    < 500 in all), and the train `clef-not-found` (53 vs 4 on dev).
- Matcher choices kept: head matching by (pentagrama, place) with a small DP over x; a grupo is full when every member's heads and stem
  match, whatever the OCR join (`fields.ocr_grupo` joined 323 / split 103 / merged 44 on dev); `linea-gruesa` and `gancho` boxes are
  estimates (`est`) re-measured in `tiles.py`; numbers found by OCR digit or an ink blob (`located: ink-blob`, 10 of 37 on dev); trinos from
  the 07 cache or an estimated window (`located: estimated`, must be confirmed on the ink by `tiles.py`).
- marks.py second round (2026-12-09): silencio candidates 1 896 + 390 -> 881 + 114 (shape rules `classify_rest`, `kind_guess` per
  candidate). Measured by the Sonnet subagent's eye (a check of the filter, not labels): before the filter about 50-57 % real (the first
  "15 %" was wrong); after it precision 88 % on 60 held-out kept candidates, recall about 75-85 % on 48 held-out rejected ones; `kind_guess`
  right on 47 of 48 real ones. `--pick` lists 350 train + 100 dev candidates spread over kinds and PDFs
  (`match/silencio-pick-<split>.jsonl`). claves clef-not-found train 53 -> 14 (full 647 -> 686), armadura clef-not-found 45 -> 6,
  key-count 29 -> 20 (full 384 -> 432); no truth error found among 9 key-count failures. Octavas unchanged (train 84 full / 19 failures).

### 3B.1.4 the Haiku pilot on grupos
- `lab/granular/pilot.py` (prepare, score, selftest), prompt `lab/granular/pilot_prompt_grupos.md`, picks `dataset/granular/pilots/grupos-picks.md`
  (25 train grupos, 24 PDFs: 12 matcher failures, 13 full hard cases), tiles `/mnt/ssd2/aimpromptu/ocr/granular/pilots/grupos/`. `match.py`
  failures now carry `parts` and `region` (full records unchanged: logs and `match/units` identical, 42 tests pass).
- `compare` added to the validator's optional fields (orchestrator).
- 3 Haiku 5.5 subagents (8-9 tiles each). Score: **10/25 right** (members 12, figures 10); failures 2/12, full 8/13. G1 rule (9 of 10) not met:
  the failed grupos go to the user's review as `to-review`, not to Haiku. Main errors: beam count on fusas and wedges, the main grupo
  confused with a neighbour, stems the OCR did not number. Table: `/mnt/ssd2/aimpromptu/ocr/granular/pilots/grupos/score.md`.

### 3B.1.6 tiles, boxes on the ink, rasgos, splits
- `lab/granular/tiles.py` (CLI `--draw`, `--only`, `--limit`), 18 tests. Full run 15 s (5 processes). Deterministic (two runs, same md5).
- Pool 12 102 full records -> 5 769 samples (train 4 378, val 696, test 695); `dataset/granular/splits.csv` 704 page groups (377 / 162 /
  165), page groups merged through `same_as`; cap 200 / 30 / 30 per subgrupo applied inside each split, rare-rasgo samples kept first.
- Under 30 in all: doble-bemol 19, cambio-con-becuadros 11, fusa-o-semifusa (suelta) 8, 8vb 17, trino-zigzag 27, doble-puntillo 21,
  picado 3. No `misma-nota-dos-lados` (the matcher found none on train or dev), no `entre-parentesis`, no silencios yet (they wait for 3B.1.5).
- Parts not confirmed on the ink (pool): cabeza 126 / 19 340, palo 113 / 13 405, linea-gruesa 94 / 13 218, grupo 146 / 2 823; 37 trinos
  dropped (window with no ink). Status `to-review`: 319 in the pool.
- Orchestrator changes after the check: `muy-juntas` off (`GAP_THR_SP = -1`): the measured gap between levels is 0 for 847 of 930 grupos on
  real tiles (levels split by thickness), so the rasgo marked almost every grupo; the gap is right on made-up arrays (test kept without the
  threshold). Picados -> `to-review` (the rule took dots of a dotted line).

### 3B.1.8 the orchestrator's check (first pass, before silencios)
- Contact sheets of 5 random tiles per subgrupo with the boxes drawn (`/tmp/claude-1000/s/703767768754/scratchpad/check/`), every categoría.
- Right: claves (10/10), figuras sueltas (heads, stems, ganchos, puntillos), alteraciones (signs boxed; one blurry scan off), armadura (the
  whole box right; per-sign boxes overlap a little on sharps), puntillos, números and their corchetes, grupos (heads, stems and beam levels
  follow the ink; dense fusas grupos are crowded but right).
- Wrong or weak: trinos found by the window search take fingering digits (2 of 10 seen; they are `to-review`); 2 of 3 picados on a dotted
  line (-> `to-review`); 8vb tiles clipped at the crop's bottom edge, `bassa` boxed as `octava-numero` when the 8 is outside the crop; one
  `alteracion` of a nota de adorno on a thick bar.

### 3B.1.5 labels by GPT-6.2 Sol (low) instead of Haiku (the user, after G1)
- Sol pilot on the same 25 grupo tiles (3 calls of 8-9 tile pairs): **23/25** (members 25/25, figures 23/25; failures 12/12, full 11/13);
  Haiku 10/25. Both misses are figures (a fusa, a corchea) that Haiku missed too. Rule 9 of 10 met.
- Sol pilot on 30 silencio candidates: 28 called silencio, 27 agree with the code's `kind_guess`; the 3 disagreements were checked by the
  subagent and the user: Sol right (one negra, two slur pieces). The user: slur pieces get a label of their own, `ligadura` (otros), ignored.
- All 995 silencio candidates (train + dev) labelled by Sol (`lab/granular/sol.py all-run`, 10 tiles a call, 3 at a time; 107 calls,
  454 k input tokens, about 10 s a call): que silencio 930, ligadura 43, otro 22; status auto 948 (905 silencio with kind = kind_guess +
  43 ligadura), to-review 25, rejected 22. Labels corchea 466, negra 243, semicorchea 123, redonda-o-blanca 83, fusa-o-mas-corta 15.
  Meter: 5-hour window 4 % -> 20 %, weekly 73 % -> 76 %. File `/mnt/ssd2/aimpromptu/ocr/granular/match/silencio-labels.jsonl`.

### The user's review of the grupo pilot (G1, 2026-12-09) and the fixes
- 14 marks, all on the pilot set: missing palos (8) and several red boxes per grupo instead of one (6). User decisions: one `linea-gruesa`
  box per grupo (all levels and stubs); every head has a palo (except redonda, a chord's shared palo, far ledger heads).
- Fix (`match.py`, `tiles.py`, `pilot.py rebox`): palos searched on the ink when the OCR has none, on the side the truth says (366 found,
  100 % on the expected side; 46 chord stems replaced by an ink stem through every head). Failures train: stem-missing 166 -> 30,
  stem-partial 29 -> 2, stem-direction 30 -> 6; dev 41 -> 16, 6 -> 1, 5 -> 2; head-missing 126 -> 130 (grupos reach the head check now).
  218 new full records. One `linea-gruesa` box per grupo (levels in `fields.beam_levels`, stubs `fields.beam_stubs`): stubs seen 409 of 443
  expected; 27 selected grupos with a missing stub -> to-review. Samples 5 769 -> 5 826; heads without a palo in the samples: 1. Pilot picks:
  11 of the 14 the user marked fixed; 3 still fail (no OCR head, or no stem in the ink): not in granular.
- Orchestrator: the remaining grupo failures (no head, or no stem in the ink) stay out of granular 1; Sol cannot give a location the OCR and
  the ink lack, and the label is the truth's already. Sol is kept for the silencios.

## 4. Haiku subagents used

3 of 60 (grupo pilot). Haiku dropped as a labeller after its pilot (the user).

## 5. Gate G2, first pass (2026-12-09): the user's review, and the rework for the next session

The user's words: [`08-phase3B.1-g2-prompt.md`](08-phase3B.1-g2-prompt.md) (verbatim, with two images). The user's marks on single tiles:
`aitu-backend/ocr/dataset/granular/reviews.jsonl`, set `main` (9 marks, 16:50 to 16:57), and sets `grupos` / `silencios` (the pilots). The
session that built granular 1 was handed off here because its context was full of old iterations. **Granular 1 is not frozen.**

### 5.1 State when handed off
- `dataset/granular/samples.jsonl`: 6 584 samples, 0 validator errors, 286 `to-review`; splits train 4 963, val 804, test 817; 118 granular
  tests pass. Tiles `/mnt/ssd2/aimpromptu/ocr/granular/tiles/`, drawings `tiles-draw/`. Review server running on port 8103 (`lab/granular/review.py`,
  log `/mnt/ssd2/aimpromptu/ocr/granular/review.log`; URL filters `categoria`, `subgrupo`, `rasgo`, `source`, `status`, `split`, `marked=1`).
- Code: `aitu-backend/ocr/lab/granular/` (`match.py` units and stems, `tiles.py` tiles and ink boxes, `marks.py`, `sol.py`, `pilot.py`,
  `review.py`); rules `aitu-backend/ocr/dataset/granular/README.md` and `categories.yaml`. Nothing of 3B.1 is committed yet.
- Silencios are right (the user). Keep them as they are.

### 5.2 What the user found, as rules (they go into `dataset/granular/README.md` section 7)
1. **One línea, never another.** A palo, a `linea-gruesa` box or a grupo never leaves the system of its own compás. The two pentagramas of one
   system (the hands) may share a grupo; a línea above or below (another passage) never does. 5 of the 9 `main` marks are this.
2. **A palo is strict.** It starts at its head (upper right or lower left corner, or in the middle for a chord with heads on both sides) and it
   is one unbroken vertical run of ink: every row of the palo box has ink in the palo's column; a white row ends it. It ends at its beam, its
   flag or where the ink ends. It never jumps white to reach a slur, a beam or a línea. Its box is centred on the palo's ink and as wide as it
   (no palo ink just outside the box). Today `match.py` allows `STEM_GAP = 15` and `STEM_GAP_BEAM = 22` white rows: that is the cause of both
   images.
   - Pixel check (the user, 2026-12-09, second message): every few rows of the palo box, aggregated, must hold at least one black pixel, so
     that no all-white stretch passes. Done on EVERY row, both when the palo is built and in `audit.py` (check P1).
   - Idea of the user, optional, the palos agent decides with the state of the art: given a head, a probability for each place where its palo
     can be (up right, up left, down left, down right), as an extra signal.
3. **Grupos.** One red box per grupo with every línea gruesa of that grupo inside (second levels and stubs too: mark on the chopin
   fantasia-berceuse tile), and nothing of another grupo or línea. A grupo is a grupo only when its notes are joined by its own líneas gruesas.
   **Hard rule (the user, 2026-12-09, "no quiero volver a ver este tipo de comportamientos"):** a red box never holds a big white space in the
   middle with líneas gruesas only at its top and its bottom: those are two grupos. Enforced when the box is built and by `audit.py` check G6.
4. **Notas de adorno** have the same faults: rules 1 to 3 apply to them.
5. **Text is not a sign.** Fingering digits, tuplet numbers and any other text get one label, `texto`: found only so that nothing else is
   taken for them, and ignored after. Entities stay as signs: `tr` (the whole `tr`, both letters: mark on the schubert p0034 tile) and the
   trino zigzag. Octavas: only the pack of a number (8, 8va, 8vb, 15, 15ma) **and** the dashed line beside it is an octava; a number alone is not.
   This moves the números out of `puntillos-y-numeros` (it keeps the puntillos): show the user the new layout at the next look.

### 5.3 How the next session works (the user, 2026-12-09)
- Orchestrator Opus 5.5. **Two Opus 5.5 subagents**, at the same time, each with its own files (the user asked for Opus here, explicitly):
  - **A, palos** (palos of grupos, figuras sueltas and notas de adorno): rules 1 and 2.
  - **B, grupos** (which notes form a grupo, the red `linea-gruesa` box, hands of one system vs other líneas, notas de adorno grupos): rules 1, 3, 4.
  - Rule 1 is shared: before A and B start, one Sonnet 5.5 worker writes `lab/granular/systems.py` (the vertical band of the crop's own
    system from its staff lines, both hands together; everything outside is another línea) with tests; A and B use it and do not edit it.
- Each Opus subagent: searches the web for better methods first (OMR stem and beam detection: staff removal and run-length coding,
  line-adjacency graphs, Audiveris-style stem seeds, connected components, learned detectors on DeepScores-like data), then gives the trials
  to a pool of Sonnet 5.5 workers (at most 3 at a time each, so at most 6 Sonnet at once), keeps the best, and checks its result with its own
  eyes on 3 or 4 drawn tiles per round, not only on numbers.
- One Sonnet 5.5 worker does rule 5 (categories, labels, the `tr` box, the octava pack) in parallel: it touches only `categories.yaml`,
  `marks.py` and the README's text section.
- No Haiku, no OpenCode, no Sol needed (Sol only if a label needs a reader, within the 5-hour window). CPU only (cores 16-31, 4-6 threads).
  Never touch pasajes val and test, or `aitu-backend/src`.

### 5.4 Proof before the user looks again (the user: "no tienes garantía de que estén bien... sé más estricto")
- Code checks over **every** sample, reported before and after: palo boxes with a white row in the palo column (target 0); palo boxes with
  ink of the palo just outside (0); palos, `linea-gruesa` boxes or grupo members outside the system band (0); `linea-gruesa` boxes holding
  ink of another grupo (0); heads with no palo that are not redonda, chord-shared or far on ledgers (count, each one looked at).
- Every `wrong` mark in `reviews.jsonl` (28 today: `main` 9, `grupos` pilot 17, `silencios` 2 already done) fixed or the sample rejected,
  each looked at by an Opus subagent on the drawn tile.
- The orchestrator looks at contact sheets of 5 tiles per subgrupo (grupos, figuras sueltas, notas de adorno, otros, octavas) before
  calling the user.
- Then rebuild the tiles, validator 0 errors, tests pass, and give the user G2 again: links with a filter, one line each on what to look at
  and what to ignore (visual only).

### 5.5 The rework session (started 2026-12-09, 17:05)
- Backup of the first pass: `/mnt/ssd2/aimpromptu/ocr/granular/backup-g2-first-pass/` (code, dataset, match records, tests).
- First two Sonnet 5.5 workers: `systems.py` + `audit.py` (the checks of 5.4, written by an agent that does not write the fix, and proven on
  the user's marks first); the text, `tr` and octava rule (`texto.py`). Then the two Opus 5.5 subagents.
- Decisions of the orchestrator: the categoría `puntillos-y-numeros` becomes `puntillos`; numbers become `otros/texto`; an octava sample is
  one pack (number + line) in one tile, so the end-only samples go.
- Finding (looked at by the orchestrator): the four "otra línea" marks are a palo that jumps white and lands on the OTHER HAND's grupo of the
  same system; isolating the system alone does not cure them. The cure: strict palos + beams tied by ink + G6.
- Strict audit baseline (`/mnt/ssd2/aimpromptu/ocr/granular/audit/before-strict.txt`, 6 584 samples): P1 1 057 / 9 786 palos with a white row
  (P1 made zero-tolerance by the orchestrator), G2 443 / 2 062, G6 182 / 2 062 (about 9 of 12 real by eye; steep three-level beams are the
  false ones), G3 177, H1 402, S1-S3 15.
- The user (2026-12-09, third message): beams are a problem of object SEGMENTATION too; do not stop at upright boxes (an inclined grupo fits a
  rectangle badly); explore other ways. Given to the grupos agent: one parallelogram per beam (`polys`, optional field of the `linea-gruesa`
  box), a pack of parallel beams = one grupo, the rectangle only the bounding box of the polygons.
- Text, trinos, octavas DONE by the Sonnet worker (report, not yet checked by the orchestrator's eye): `texto.py`, `texto_rapid.py` (RapidOCR in
  `/mnt/ssd2/aimpromptu/ocr/tools/rapid-venv`, only to label), cache `match/texto/`. `otros/texto` 260 (97 of 100 right by the worker's eye; small
  fingering digits are often missed), `puntillos` 284, `trino-tr` 40, `trino-zigzag` 27, octavas 8va 56 / 8vb 9 (83 candidates looked at). 6 604
  samples, validator 0 errors, 124 tests. Silencios, claves, armadura, alteraciones: 2 603 samples equal to the backup but for `texto` boxes.
- Palos (Opus A) and grupos (Opus B) DONE: `palos.py` (row-by-row trace on the raw ink, first white row ends it; notes `phase-3B/palos-notes.md`),
  `grupos.py` (one straight bar searched through all the palos, levels as bands, parallelograms in `polys`; notes `phase-3B/grupos-notes.md`).
  Live set rebuilt by the orchestrator (2026-12-09): 6 506 samples, validator 0 errors, all granular tests pass. Strict audit before -> after
  (`audit/before-strict.txt`, `audit/after.txt`): P1 1 057 -> 0, P1b 1 074 -> 0, P2 122 -> 34, P2b 432 -> 1, P4b 119 -> 1, S1 2 -> 0, G2 443 -> 38,
  G3 177 -> 0, G6 182 -> 0, H1 402 -> 2, S2 5 -> 3, S3 8 -> 4, G1 3 -> 5. `audit.py` G6 measures the polys (changed by the orchestrator after
  22 of 22 looked at were false). Silencios, claves, armadura, alteraciones: main boxes identical to the first pass.
- The orchestrator's eyes: 50 random grupos 0 wrong; all 39 tiles of G1/G2/S2/S3 and 25 of 37 of P2/P2b/P4b/H1: no real fault. Found wrong and
  sent to a Sonnet worker: `gancho` only the top of the flag, hollow `cabeza` cut at a staff line, `alteracion` of notas de adorno over the
  head, `octava-linea` short.
- Cost of being strict: grupos in the pool 2 969 -> 2 673 (fusas -20 %, broken prints); rejected, never bridged.
- Review page redone for the user (3 columns, equal frames, 3 px lines, tags, one line of text, comment under the image).
- Flags, hollow heads, adorno signs, octava lines fixed by a Sonnet worker (`lab/granular/box_checks.py`, `tests/test_granular_fix4.py`): gancho ink
  outside its box 785 -> 64 of 912 (mostly slurs that touch the flag), hollow heads cut 42 -> 2, signs over a head 24 -> 7 (to-review), short
  octava lines 5 -> 0. The orchestrator looked at 45 tiles: figuras sueltas right (a fusa flag with a slur is loose), notas de adorno still
  imprecise in some signs and flags (2 or 3 of 10).
- Two new user marks on silencios (18:52): a semicorchea box that cuts a hook; a puntillo box in an empty place. Both are patterns (28
  to-review, about 25 dotted): sent to a Sonnet worker. The 9 old `main` marks (16:50 to 16:57) cleared in `reviews.jsonl` after looking at
  each: 6 fixed, 3 rejected samples.
- **G2 given to the user again** for the other categorías.
- Silencios fixed (Sonnet worker; `rest_grow`, `rest_dot_on_ink`, `rest_fits` in `tiles.py`): empty puntillo boxes about 17 -> 0 (the orchestrator
  measured the ink of all 734 puntillo boxes of the set: none under 40 % ink); `to-review` 28 -> 23. The orchestrator looked at 35: both user
  marks fixed (cleared); still cut, grey scans: beethoven-ii p0167 l5 c1 #silencios-1, sonatas_32 p0356 l8 c6 #silencios-1 and -4, p0406 l7 c1
  #silencios-1 (its hook). Reject them before the freeze unless won back.
- Audit `after3.txt` equal to `after.txt`. **State: waiting for the user's G2 marks on 6 506 samples.** Next: apply the marks (pattern -> fix in
  code -> rebuild), reject what stays `to-review`, freeze granular 1, tick 3B.1.8, commit.

## 6. Gate G2, second pass (2026-12-10): everything liked but the alteraciones

- The user: "en general, está todo muy bien"; the segmentation of the beams above all. **Only the alteraciones are to be redone**, in a new
  session: [`08-phase3B.1-alteraciones-prompt.md`](08-phase3B.1-alteraciones-prompt.md) (the user's words, the causes, the rules, the proof).
- 28 new `main` marks: 27 alteraciones, 1 silencio (`mozart__piano_concerto_no3__p0004__l2__c3#silencios-1`, not a silencio: reject).
- Cause found by the orchestrator: `tiles.py::_sign` returns its own search window when the sign touches other ink: 270 of 884 boxes are as wide or
  as tall as the window (43 x 72 px); of 24 random others looked at, about 8 wrong too. Pool to draw from: 3 536 alteraciones.
- Lesson of the user: when a method does not work, do not go on tuning it; look at the whole problem (computer vision) and search the web for other
  families of methods. The G2 rework worked because of that (beams as shapes, not as rectangles).

### 6.1 The alteraciones redone (session of 2026-12-10, Opus 5.5)
- Backup: `/mnt/ssd2/aimpromptu/ocr/granular/backup-before-alteraciones/`. Trials, bench and sheets: `/mnt/ssd2/aimpromptu/ocr/granular/alteraciones-trial/`
  (`bench.jsonl`: 505 synthetic signs of set-a1 with a known box + 216 real; `eval.py METHOD --sheets`; `look.py`, `faults.py`, `ds.py` draw sheets).
- Web research: accidentals by a detector anchored on the head (Choi, GREC 2017 / ICDAR 2019), instance segmentation (arXiv 2408.15002), copy-paste
  training (arXiv 2012.07177), SAM 2.1 / SAM 3.
- Three families on the same bench (worst of the four sides, synthetic):

  | family | <= 2 px | <= 3 px | real, by eye |
  |---|---|---|---|
  | own segmentation network (kept) | 93 % | 97 % | 2 of 216 clearly wrong, both with a low confidence |
  | the shape as a template, one per PDF and kind, fitted on the ink (Sonnet) | 77 % | 92 % | about 10 of 142 random and 8 of 18 doble bemol wrong; its score does not tell |
  | Segment Anything: SAM 2.1 B+ / HQ-SAM 2 L, prompted by points or a box (Sonnet) | 28 % / 32 % | 37 % / 41 % | about 16 to 18 of the 27 marks right; merges touching ink, drops thin strokes |

- **Method** (`lab/granular/alteraciones.py`, `lab/granular/signnet/`): a U-Net (160 x 128 px of raw ink, staff lines in; also told the KIND of the sign and the
  ROW of its head) gives the sign's ink mask and its four sides as distributions over the columns and rows. Trained on copy-paste: 388 clean real signs
  (the ones of 40 prints whose ink touches nothing, `signnet/harvest.py`) resized, stretched and worn, pasted left of real heads of real crops, over lines,
  palos, slurs and other signs; 8 % Verovio crops. 14 000 steps, 12 minutes on the GPU (kb-compute). Weights `models/signnet/all.pt`; `hold.pt` was trained
  without 5 prints: on those, worst side <= 2 px in 93 % of 600 hard composites (median 1 px).
- The answer is the median of nine shifted looks, kept in `match/alteraciones/<crop>.json`; `tiles.py` only reads it. `verdict` rejects a sign that is not sure
  (sides not sharp, nine looks or two networks apart, mask apart, size, not at its head's height): **sure 3 300 of 3 536 signs of the pool** (x 85 of 85,
  b 740 of 765, # 1 175 of 1 249, n 1 283 of 1 418, bb 17 of 19 + 2 seen right by the orchestrator, `SEEN_RIGHT`). Run again with
  `-m lab.granular.alteraciones --device cuda` (3 minutes; CPU about 1 s a sign) whenever `match.py` changes.
- `signo-armadura` also goes through it (the new checks found real faults there: cut sharps, two flats in one box): kind and height from the key and the clef;
  an armadura with a sign not sure is dropped (pool 532 -> 476; samples 484 -> 454).
- A tile of alteraciones or notas de adorno grows so that a neighbour sign at its border is whole in it (`with_whole_signs`).
- `dataset/granular/rejected.jsonl`: samples rejected by eye (the silencio of mozart p0004).
- **Checks** (`audit.py` A1 to A7, written by a Sonnet worker that did not see the method; 27 of 27 marks caught on the old set). Old -> new set: A1 cut 884 -> 401,
  A2 white margin 259 -> 26, A3 neighbour 370 -> 18, A4 size 896 -> 120, A5 off its head 283 -> 63, A6 becuadro stroke 152 -> 40, A7 window 159 -> 0.
  All 274 signs of alteraciones and notas de adorno with a fault left were looked at zoomed: no wrong box but 3 that the tile's border cut (fixed by
  `with_whole_signs`); the rest is the checks' noise (a tip on a staff line, grey scans, speckle).
- **Eyes** (orchestrator): the 27 marks (23 right, 4 rejected), all 85 doble sostenido and 17 doble bemol, 54 random of each of sostenido, bemol, becuadro,
  36 armaduras, 36 notas de adorno: 0 wrong.
- Other categorías: 0 main boxes moved, 0 samples changed split; out: 3 notas de adorno and 1 silencio. 6 472 samples, validator 0 errors, all granular tests pass.
- The user's 28 marks cleared. **G2 given to the user again, only for the alteraciones.** After the OK: reject what is `to-review` and the 4 cut silencios of
  section 5.5, freeze, close 3B.1, commit.

### 6.2 The user's OK and granular 1 frozen (2026-12-10)
- The user: "ok, está muy bien. Felicidades. Buen trabajo!". 3B.1 closed.
- Frozen: `dataset/granular/samples.jsonl`, **6 431 samples** (train 4 855, val 777, test 799), all `auto`, validator 0 errors; tests pass. Out at the freeze: 44 samples, the
  `to-review` ones (`tiles.py::run` drops them after the selection, nothing takes their place) and the 4 cut silencios (`rejected.jsonl`; 3 others of
  the same subgrupo came in). The 3 picados are out: the subgrupo `picado` is empty.
- For 3B.2: the method of the alteraciones (real clean symbols pasted on real crops, box known by construction; two networks that must agree; the answer not
  sure is rejected) converged in minutes and reached 1 px; try it first for any symbol with clean isolated examples.
