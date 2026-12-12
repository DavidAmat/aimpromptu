# 08. Phase 3B.4.5: a head at a wrong place on a clean print (family E): implementation notes

Plan: `08-plan-phase-3B.md` section 7.7. Brief: `08-phase3B.4-briefs/3B.4.5.md`. Supervisor: Opus 5.5, 2026-12-12. Only AI agents read this file. Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/place/` (`F` below).

## 1. The user's example (pasajes val, looked at only, nothing measured or re-run)
- chopin archive ballades p0021 l1 c5: the **reader read it right** (`full/pval/reader`: L `C3,A3:8`). The **Sonnet checker** (`checker/answers/pval/best-v2`, also `sonnet-v2`) wrote `place h6 -> E3`
  ("the space between D3 and F3"). The head sits in the C3 space: `geo` 3.07 on the staff lines. Cause: the checker.
- The 10 `place` corrections of best-v2 on pval: 3 fix a head, 2 break a right one (ballades p0021 C3->E3, nocturnes p0079 C4->B3), 5 change no row
  (`F/guard-pval-look.json`; reader vs final per crop). On gval4 all 8 are fixes or neutral (`F/guard-gval4.json`).

## 2. Trace of every wrong-place row (`fix/place/trace.py`; reader only, no checker)
A place pair is a truth head with no partner plus a critical extra read head in the aligned column of the same pentagrama. A pentagrama pair is the same with the extra head in another pentagrama.
Cause = the step where the place goes wrong (scene place, clef in force, staff vs ledger zone, checker). Results: `F/trace/b4-{base,parity}-{gval,gtrain,pdev}/rows.csv`.

| set (base4) | pairs | scene-ledger | scene-staff (head box) | pentagrama | clave | checker |
|---|---|---|---|---|---|---|
| gval | 6 (5 crops) | 4 | 2 | 0 | 0 | (final readings: checker fixed all 6) |
| gtrain | 72 (24 crops) | 25 | 7 | 40 | 0 | - |
| pdev | 8 (3 crops) | 8 | 0 | 0 | 0 | - |

- **scene-ledger** (the main cause): a head beyond the staff placed **on a phantom ledger line** (even place, one step too far). The head hangs under or over the last real line. The ink's float place
  is 0.3 to 0.7 off the even place, and `Ink.place`'s LOCAL step or the detector's kept place rounds it onto a line that is not printed. 21 of the 25 gtrain rows are this "even, truth odd" case.
- **scene-staff**: all are **head-box faults** of the detectors: seconds merged in one box, 4 hollow chord heads found as 3 boxes, a small head's box half its size. Not a place logic fault: reported to main.
- **pentagrama**: 37 of the 40 rows are one crop (beethoven sonatas_32 p0406 l7 c1). The segmenter's staff 1 ends at x 979 of 2796, so its heads go to staff 0 (reported to main, 3B.4.1).
  The other 3 rows: mozart pc3 p0011 l6 c3 (2, the known coincident lattices) and mozart pc3 p0003 l7 c3 (1).
- Clef in force, armadura, octava and reader: 0 rows.

## 3. The fix: the parity step (`fix/place/parity.py`, Sonnet 5.5 worker 1)
- Post hoc scene step: `apply_to_scene(scene, img) -> (scene, moves)`. The candidates are heads with an even place beyond the staff (<= -2 or >= 10). The step looks at the strips just left and right of the head box,
  at rows within +-0.2 space of its centre. A real ledger line runs on **both** sides: `max contrast >= 40 and min raw ink >= 60`. With no such line, and with the ink's float place (`Ink.place_in`) at least `D_MIN` 0.3
  from the even place, the head moves one step to the odd place nearest the float (a tie goes toward the staff). The moves are recorded in `params.place_parity`.
- Run: `python -m lab.granular.base4.posthoc --set gval|gtrain|pdev --step lab.granular.fix.place.parity:apply_to_scene --name parity-b --out <dir> [--rules]`, or the CLI
  `python -m lab.granular.fix.place.parity --split val --src <root> --out <dir>`. 9.4 s for the 169 gval líneas (~56 ms a línea, with I/O). The base is not changed (the step is the switch).
- Calibration on train (worker; 4 settings; `F/trial-parity-{a,b,c,d}`). Without the 0.3 gate: val critical 58 -> 100, train 573 -> 667 (71 of 75 broken heads had a float within 0.3 of
  the even place). Kept b (`d_min` 0.3). c (0.2) and d (0.4) are worse on train.

| set (base4, reader only) | base acc / intra / notas, critical | parity-b | crops better / worse | place rows |
|---|---|---|---|---|
| gval | 0.8684 / 0.9900 / 0.9848, 58 | **0.8737 / 0.9905 / 0.9866, 52** | 3 / 0 | 6 -> 3 |
| gtrain | 0.7617 / 0.9769 / 0.9643, 573 | **0.7726 / 0.9789 / 0.9671, 531** | 15 / 2 | 72 -> 53 (ledger 25 -> 6) |
| pdev per crop (133) | 0.7594 / 0.9757 / 0.9521, 176 | seen 0.7500 / 0.9754 / 0.9489 (153), unseen 0.8400 / 0.9829 / 0.9794 (16) | 3 / 1 | 8 -> 4 |
| pdev bench (554 samples) | 0.6733 / 0.9673 / 0.9428, 1050 | **0.6841 / 0.9692 / 0.9462, 989** | | |

- Worse: liszt rhapsodies p0025 l3 c3 (36 -> 38, pdev and gtrain) and liszt rhapsodies p0109 l2 c2 (0 -> 2, gtrain). Both heads sit on a dashed or broken ledger line seen on one side only
  (`F/trial-parity-b/view/`). liszt p0114 l1 h73 was moved wrongly (13, truth 14); its crop is better overall (34 -> 29).
- Left: odd scene place with even truth (1 gval, 5 gtrain); head-box faults; the cut staff.

## 4. The guard on the checker (`fix/place/guard.py`; for 3B.4.7, the checker's code untouched)
- `guard(corrections, ids, boxes, linea_scene, img) -> (kept, refused)` refuses a `place` correction of a head whose scene place is **sure**. A head is sure inside the staff when |geo - place| <= 0.3. It is sure
  on a ledger line when a line runs through it on both sides (`parity.line_through`) and the ink float is within 0.3.
- gval4 best-v2: 0 of 8 refused, so the gval measure is unchanged. pval look (not a measure, not tuned): 3 of 10 refused. Those are the 2 breaks (ballades p0021 h6, nocturnes p0079 h5) and 1 fix
  (liszt_ii p0057 h60 F3->E3, geo 5.74 is 0.26 from 6). `SURE_D` = parity's 0.3, not tuned: there are no checker answers on gtrain.
- CLI: `python -m lab.granular.fix.place.guard --answers ... --inputs ... --boxes ... --scene-root ... --split ... --out ...`.

## 5. Rule checks (`fix/place/rules.py`; runner `lab.granular.rules.run --families place`)

| rule | gval base -> parity | gtrain base -> parity | pdev base -> parity | gval4 final (checker) |
|---|---|---|---|---|
| place-phantom-ledger | 3 -> 0 | 30 -> 0 | 8 -> 0 | 3 |
| place-staff-cut-short | 0 -> 0 | 35 -> 35 (1 crop, p0406) | 0 -> 0 | 0 |
| place-text-vs-scene | 0 -> 0 | 4 -> 4 (1 crop: the reader's boxes.json keeps a place -26 head the text drops) | 0 -> 0 | 10 (7 crops: the checker's place changes) |

Outputs `F/rules-{base,parity}-{gval,gtrain,pdev}/`, `F/rules-gval4-final/`. Note: `rules.run --set gval` was run once. It rewrote `base4/gval/rules/` on the base readings, which is the runner's job.

## 6. Proof and tests
- `ocr/tests/test_granular_fix_place_parity.py` (8, worker) and `test_granular_fix_place_guard.py` (5) pass, with the scene and reader tests: 181 passed (CPU).
- With the step off nothing changes: the scenes, the reader and its defaults are not edited, and `posthoc` with the identity step gives the base byte for byte (3B.4.0).
- Pictures looked at: `F/trace/gtrain-reader5/view/*` (the ledger cases, the p0406 línea, mozart p0005 chord), `F/examples/*.png` (base | parity), `F/trial-parity-b/view/*`,
  the checker image `checker/inputs/pval/v2/chopin__archive__ballades__p0021__l1__c5/img2.png`.
- Sonnet 5.5 workers: 1.

## 7. The reader's box file against its text (main asked: fix or list)
- Cause: `reader/read.py` `_repair` drops what the validator refuses (here a head at place -26, name `B-2`: octave out of 0..9, unit dropped), but it does not update `boxes["heads"]`. Box and text then
  disagree from that unit on. Count over the base readings: 1 crop of 965 (gtrain liszt rhapsodies p0034 l3 c1-2: 63 heads in the text, 71 boxes); gval 0, pdev 0. The text (and so every measure) is right.
  **Listed, not fixed**: a fix would change the reader's default box output for one crop, and the place -26 head itself is a pentagrama fault (a head 13 spaces from its staff).
