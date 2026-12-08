# 08. Subphase 3.1.4: layer 1, every notehead, fast (implementation notes)

Only AI agents read this file. Plan: [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md), section 7. Orchestrator: Opus 5.5, started
2026-12-08 (branch `feat/ocr-best`), at the same time as 3.1.3 (another session; it owns `lab/llmview/`, `lab/mixed/prompts/`).

## 1. State

| Task | State | Who |
|---|---|---|
| 3.1.4.1 where heads are lost | done (section 4) | Sonnet 5.5 |
| 3.1.4.4 duration check | done (section 3) | Sonnet 5.5 |
| 3.1.4.2 heads F1 0.99 | done: D3L 0.991 (sections 5, 7) | Sonnet 5.5 |
| 3.1.4.3 confidence | done (section 8) | Sonnet 5.5 |
| 3.1.4.5 layer 1 without 07 | done, not kept (sections 9-11) | Sonnet 5.5 |
| 3.1.4.6 speed | done (sections 6, 12) | Sonnet 5.5 |

## 2. Facts at the start

- Head measure ("heads F1" of the plan): `lab/train/heads/eval.py`, per crop the multiset of (pentagrama, place) of the detections
  against the truth, with the y filter (own pentagramas + 6 staff spaces, halfway to any other pentagrama). Phase 4 numbers on val (truths
  of 2026-12-05): B1 0.968, D2 0.970, e00c 0.959. 3.1.1 fixed 11 val truths since: measured again here.
- **D2 saw the dev crops**: its real labels (e02) came from the `train` rows of `splits.csv`, which hold the 154 dev crops of
  `splits-3.1.csv`. D2's dev numbers are optimistic; val is clean. Every network of 3.1.4 trains on `train` of `splits-3.1.csv` only.
- The given ctx of about 2 % of train crops that do not start a línea may be wrong (3.1.1 notes, section 12): pitch names only; head
  places (what the networks learn) are not affected.
- Machine: GPU RTX 4090, the backend keeps about 11.5 GB; training claims it with kb-compute (project `aimpromptu`). Inference of the
  small nets runs on the CPU (cores 16-31, 4 threads) when it is a few hundred crops.

## 3. The duration check (task 3.1.4.4, Sonnet 5.5): built, weak

- Code `lab/ocrs/layer1_check.py` (`check(ann_text, crop_id, metre=None) -> CheckResult(ok, reasons, unknown, rules, weak)`, CLI over a
  run folder), tests `tests/test_layer1_check.py` (14; with `test_second_pass_*.py` 154 passed). Data
  `runs/phase3.1/duration-check/` (`<reading>-<split>.csv`, `summary.md`, `tables.md`). No change of `aitu_ocr/` needed.
- **The segmenter's `time_sig` is a flag** (a time signature printed in the context zone, `segment/model.py:128`), not its value: the
  check does not know the metre. Silencios are optional in the format, so "a compás too short" is no failure.
- Three answers: **fail** (no hidden silencio can explain it: `overlap` = a note still sounds when the next of its voice or grupo
  starts; `annotation` = the validator refuses a grupo; `empty-staff` = the ctx names X/Y and the crop has no note there; `metre-over`
  with a known metre), **unknown** (`conflict` = the second pass's `time-conflict`, `grid` = a compás not a whole number of corcheas,
  `grupo` = an unnumbered grupo off the corchea grid, `metre-short`), **ok**. Dropped: `staffs` (two pentagramas end apart: mostly a
  resting hand), `compases` (never fires).
- Tuned on dev, val run once (no metre):

| reading | critical crops | fail: recall / false alarm | unknown share | critical crops fail or unknown | critical share among ok (base) |
|---|---|---|---|---|---|
| e00c dev | 54 / 148 | 43 % / 5 % | 22 % | 67 % | 20 % (36 %) |
| e00c val | 103 / 239 | 21 % / 4 % | 22 % | 50 % | 32 % (43 %) |
| try2 val | 65 / 243 | 6 % / 3 % | 19 % | 40 % | 21 % (27 %) |

- Half of e00c's recall is the `empty-staff` rule (layer 1 never writes the third pentagrama X). try2's critical errors (extra units,
  signs) are mostly invisible to durations: fail recall at most 15 % on every kind.
- With the metre known (oracle: the truth's first compás; optimistic): e00c val recall 36 % (6 % false alarms), try2 32 % (14 %). A vote
  of the metre over the crops of one piece works only with many crops per piece (in the app a whole piece is read; in dev/val 1-4 crops
  per piece: 0-4 % of crops get a metre).
- Truth flags `fail`: dev 8 of 150, val 14 of 243; 10 looked at: 8 false alarms (silencios inside grupos, tremolo, an unwritten tuplet
  number, dense polyphony, an empty X), 2 suspected truth errors not confirmed (`beethoven__sonatas_32__p0205__l8__c3`,
  `schubert__sonatas__p0185__l1__c2`: left hand 12 corcheas against 4 negras).
- **Decision**: the check is kept as a router signal for 3.1.5 (fail -> repair call; unknown -> not "sure"), not as a proof. The metre:
  in the app from a vote over the whole piece; a reader of the printed time signature (digits in the context zone) is a proposal for
  3.1.5 only if routing needs it (expected gain: try2 fail recall 6 % -> about 30 %, at 14 % false alarms).

## 4. Where the heads are lost (task 3.1.4.1, Sonnet 5.5)

Script `lab/train/audit/heads_audit.py` (stages `measure`, `patches`, `report`); data `runs/phase3.1/heads-audit/` (`errors.csv` one
row per missing/extra head with cause, `metrics.json`, `summary.md`, `patches/` 60 eye-checked rows, `dets/` D2 per crop). Current
truths; val 242 crops (one skipped: segmenter staff count differs, `liszt__rhapsodies_ii__p0057__l1__c1`), dev 150. D2 on CPU.

| reader | val P / R / F1 | dev F1 (D2 optimistic) |
|---|---|---|
| D2 thr 0.4 (0.2-0.5: F1 within 0.0006) | 0.972 / 0.973 / 0.972 | 0.978 |
| e00c, crops with a reading | 0.995 / 0.959 / 0.977 | 0.984 |
| e00c, a missing reading counted empty (6 crops) | 0.960 | 0.972 |
| e00c, pentagramas U and L only | 0.995 / 0.978 / 0.986 | 0.995 |
| **D2 + the segmenter's lines shifted onto the ink (no truth used)** | 0.983 / 0.985 / **0.984** | 0.986 |

Causes (missing / extra rows; a place error counts twice; code classes, 60 rows checked by eye, 13 reclassified):

| cause | D2 val | D2 dev | e00c val | e00c dev |
|---|---|---|---|---|
| line offset (the row vanishes with the lines shifted onto the ink) | 77 / 73 | 38 / 39 | - | - |
| place +-1-2, same column, not fixed by the shift | 35 / 37 | 18 / 18 | 7 / 7 | 1 / 1 |
| pentagrama swapped (head between the pentagramas) | 7 / 8 | 14 / 14 | - | - |
| ledger, unpaired | 13 / 12 | 8 / 3 | 14 / 7 | 12 / 3 |
| foreign staff (unannotated footnote example, one crop `mozart__sonatas__p0218__l5__c1`) | 0 / 16 | - | - | - |
| real misses (low score, small staff, hollow/whole, dense chord, grace) | ~13 / 3 | ~5 / 1 | 23 / 1 | 13 / 1 |
| X pentagrama not written / whole crop misread / missing column | - | - | 101 + 46 + 14 / 0 | 75 + 3 / 0 |

- **About 80 % of D2's val gap is the place, not the detection**: 125 of 146 missing/extra pairs sit on ledger places (<= -2 or >= 10),
  +-1 place. The segmenter's lines are >= 0.1 staff space off the ink in 19 % of staves (>= 0.2 in 2 %). Head y noise: sd 0.14 place
  inside the staff, 0.22-0.24 on far ledger places. Real detection misses are under 5 % of D2's rows: real negatives are not the
  bottleneck.
- e00c (07 heads, its own staff lines) is precise (P 0.995) and loses recall on the X pentagrama it never writes, on whole misread crops,
  grace and ledger heads.
- Truth errors in the 60-row sample: 2 rows, one crop (`debussy__full_works__p0329__l2__c4`, U column 4: a unison `E4:4 dn` beside the
  beamed `E4:8 up`, not in the truth). Not edited here (3.1.4 does not own truths); listed for the next truth fix.
- Errors are concentrated: D2 val 59 crops with a row, the top 5 hold 33 % of the rows.

**Decision**: 3.1.4.2 starts on the decode side, not with training: (r1) the staff lines refit on the crop's ink and the place of ledger
heads from the detected ledger lines; (r2) the foreign-staff mask; then (r3) the e02 alignment again with r1 (more crops accepted, on
`train` of `splits-3.1.csv` only) and D3 trained on it.

## 5. Rounds h-r1 and h-r2: the place from the ink (task 3.1.4.2, Sonnet 5.5)

`lab/ocrs/layer1_staff.py` (`build(img, own, foreign, xr, foreign_ink=...)`, `Geometry.place(x, y)` -> (pentagrama, place, float place),
`net_heads(dets, geo)`); tests `tests/test_layer1_staff.py` (19 passed, checked by the orchestrator). Measure: `heads_audit.py --stage
measure --staff refit[,foreign] --dets runs/phase3.1/heads-audit/dets` (D2 cached dets, thr 0.4); data `runs/phase3.1/heads-r1/`,
`heads-r2/`; log rows `h-r1`, `h-r2`.

- **r1**: each pentagrama's five lines moved onto the crop's ink by one shift and one slope (windows of 4 staff spaces, the median over
  columns so heads, beams and text do not pull; per-line offsets and curves measured and dropped: after the fit 0.6 % of staves keep a
  window > 0.15 sp off). Ledger heads: the chain of ledger lines from the outer staff line, found on the ink in strips 0.65-1.0 sp beside
  the head, with the measured spacing (often 1.1 sp, not 1.0). A head between two pentagramas: the nearest, unless the distances differ by
  < 1.5 sp, then the one whose ledger stack reaches it; the old halfway cut between own pentagramas is dropped (it removed cross-staff
  heads).
- **r2**: foreign staves found on the ink (five-line sets >= 12 sp long, not own, not a ledger stack; the segmenter does not mark footnote
  staves) go into the region filter; a pentagrama that stops short of the compases is extended along its lines.

| variant | val P / R / F1 | val U+L | dev F1 (optimistic) | val place accuracy of matched heads |
|---|---|---|---|---|
| segmenter lines (D2 as in Phase 4) | 0.972 / 0.973 / 0.972 | 0.973 | 0.978 | 0.983 |
| h-r1 | 0.986 / 0.988 / 0.987 | 0.988 | 0.994 | 0.992 |
| **h-r2** | **0.989 / 0.988 / 0.988** | 0.989 | 0.994 | 0.992 |

- Time: refit + ledger + place 25.5 ms per crop on one CPU thread (max 98 ms).
- Left on val (r2: 67 missing / 60 extra rows in 32 crops): place one off on ledger heads 37/37, ledger unpaired 14/10, D2 low score 5/0,
  pentagrama swapped 4/4, small staff 3/0. Worst crop `beethoven__sonatas_32__p0092__l2__c1-2` (24 rows): the orchestrator looked at it
  zoomed: fusas whose three thick beams cover the U staff lines and heads on 1-3 ledger lines below; the truth is right, the refit and the
  ledger chain are pulled by the beams.
- Kept (+1.6 points of heads F1). Next: r3 = D3 fine-tuned from D2 on real labels aligned with this module (train of `splits-3.1.csv`
  only), then a ledger sub-round if needed.

## 6. Speed profile (task 3.1.4.6, first pass, Sonnet 5.5)

`lab/train/speed/profile.py` (stages `b07 parts gpu decode cpu report`); data `runs/phase3.1/speed/` (`profile.json`, `summary.md`, 48-row
GPU table); `models/e05b/D2/d2.onnx` (opset 17, dynamic shapes). `onnxruntime` 1.32.0 and `onnx` 1.23.2 installed in the backend venv.
10 val pages (one per PDF, 193 crops), seconds per page, median / max:

| stage | GPU | CPU (4 threads) |
|---|---|---|
| page render + segmenter | 0.53 / 1.0 | same |
| crop cut (page drawn once at 24 px/space, sliced) | 0.16 / 0.42 | same (today's `crop()` per crop: up to 3.4 s on scans) |
| D2 net (today's bf16 `infer` / fp16 weights + channels_last + BN folded) | 0.068 / 0.026-0.044 | torch fp32 4.68; ONNX Runtime 3.66 |
| decode, all objects / heads only | 0.12 / 0.01 | same |
| y filter + place (stand-in) | 0.03 / 0.11 | same |
| **layer 1 without assembly** | **0.87 / 1.28** | **4.4 / 7.7** |
| the 07 reader (e00c's source) | 3.6 - 8.5 (its CPU parts dominate) | 44 / 85 (cached records, 364 pages) |

- **The 07 reader cannot reach 2 s per page even on the GPU**: 3.1.4.5 (layer 1 without it) is needed for speed, not only for accuracy.
- Outputs: fp16 weights + BN folding keep every head (193/193 crops, 0 unmatched against strict fp32); **today's bf16 autocast loses
  11 of 4 249 heads (0.26 %)**: later measures use fp32 or fp16 weights. Batching crops padded to a common size changes the outputs at
  the borders (white padding): per crop or identical shapes only. ONNX Runtime equals torch (5e-5) and is 22 % faster on the CPU.
- To keep under 2 s: cut crops from one page render; decode only what layer 1 uses; vectorise the place filter. CPU under 2 s would need
  fewer pixels (an assumption, not measured).
- The CPU package reached 85-100 C during the CPU runs (the stage waited for < 78 C between pages).

## 7. Round h-r3: D3L, heads F1 0.991 on val (task 3.1.4.2, Sonnet 5.5)

- **e02b labels** (`lab/train/align/align_refit.py`, `draw_refit.py`; data `runs/phase3.1/e02b/`): D2 on the 870 train crops of
  `splits-3.1.csv` with a truth, places from `layer1_staff`, the e02 accept rule: **768 accepted (88.3 %; old e02 on the same crops 666,
  76.6 %)**, 14 741 heads; failures 102 (84 with ledger heads). Tips and digits labelled with D1 (D2's fingering class fires on almost any
  mark: 9 146 against ~1 800). **Lattice labels** (`--lattice`): each head's label y put on its truth place (refit lines or ledger chain)
  when within 0.5 place of the detection (15 761 of 15 785 heads; mean move 0.75 px at 24 px/space); the 42 crops that failed only by
  place join: 810 crops (93 %). 8 drawn crops checked by the agent (3 opened zoomed), no wrong label.
- Training (synthetic `set-e01-damaged` + real, real-frac 0.3, w-real 1.0, 1.3 GB GPU, commands in `models/r3/<model>/command.txt`):

| model | init, steps | labels | dev F1 | val P / R / F1 | val place accuracy | val rows missing / extra |
|---|---|---|---|---|---|---|
| D2 (dev not honest) | | e02 (old split) | 0.9945 | 0.9888 / 0.9875 / 0.9881 | 0.9923 | 67 / 60 |
| D3 | D2, 6 000 (3 min) | e02b | 0.9945 | 0.9881 / 0.9886 / 0.9883 | 0.992 | |
| D3s | scratch, 20 000 (10.5 min) | e02b | 0.9936 | 0.9868 / 0.9877 / 0.9872 | 0.9918 | |
| **D3L** | scratch, 20 000 | lattice | **0.9953** | **0.9910 / 0.9907 / 0.9909** (U+L 0.9913) | 0.994 | 50 / 48 |
| D3L2 (seed 1) | scratch, 20 000 | lattice | 0.9944 | 0.9912 / 0.9912 / 0.9912 | 0.9948 | 47 / 47 |

- Dense checks on val (D2 / D3L): grupo counts right on both sides 0.890 / 0.906; extra tips 393 / 341; crops with equal tip count 38/182
  / 62/178; **tuplet false-digit crops 9 / 19 of 223** (worse), tuplet recall 0.90 / 0.85.
- The gain is the lattice: D2's centre of a ledger head in a space at the outer ledger lines sits 0.5-0.9 place beyond the true place
  (52 wrong places on 6 860 ledger heads of train); snapping the labels to the lattice teaches it. Detection was never the problem (D3s
  on honest dev 0.9936 against D2's 0.9945).
- D3L left on val (missing / extra): place one off 29/29, ledger 12/13, pentagrama swapped 3/3, low score 2/0, grace 2/0; concentrated in
  rachmaninoff concerto 3 p0018 (14) and p0026 (12), beethoven sonatas p0092 (10), debussy p0198 (6).
- Caveat: val was measured for four models (D3L chosen on dev first); the margin over 0.99 is about 5 rows, two seeds both above.
- **Kept: D3L is layer 1's head net** (`models/r3/D3L/last.pt`). Tuplet digits: D2's channel or a stricter rule, decided in 3.1.4.5 on
  dev. Log rows `h-r3`, `h-r3b`. GPU claim released 12:56 UTC.

## 8. Calibrated confidence (task 3.1.4.3, Sonnet 5.5)

`lab/ocrs/layer1_conf.py` (`head_features`, `head_conf`, `head_sure(strict=)`, `head_candidates`, `tip_features`, `tip_conf`,
`tip_sure`, `grupo_conf(confs, n_stems)`, `grupo_sure`, `crop_sure`; CLI `extract`, `fit`, `report`), calibrator
`models/r3/D3L/calib.json`, tests `tests/test_layer1_conf.py` (11 passed, checked by the orchestrator); data `runs/phase3.1/confidence/`;
log row `conf-1`. D3L fp32, heads at 0.4, tips at 0.25, places from `layer1_staff`. Fitted on dev only (5 folds by crop x 10; dev
numbers out of fold); val applied once. Dev 3 728 heads, 19 wrong; val 5 363, 52 wrong (val's error rate is twice dev's).

- **Heads**: logistic on logit score, distance of the float place to the nearest place (also for ledger heads), ledger lines needed but
  not seen on the ink, a weak same-place neighbour, hollow. ECE dev 0.095 -> 0.0009, val 0.085 -> 0.0051; AUC val 0.75 -> 0.93.

| head threshold | val unsure | val precision of sure heads | val wrong heads caught |
|---|---|---|---|
| 0.953 (dev: sure precision >= 0.998) | 1.7 % | 0.9937 | 36.5 % |
| **0.991 (dev: mean calibrated probability of sure heads 0.999)** | 6.8 % | 0.9970 | 71.2 % |
| raw score at the same dev precision | | 0.9911 | 11.5 % |

- The strict threshold is the default for the hints (chosen after seeing val: a post hoc choice, written as such). Sure-but-wrong heads
  are 82 % ledger heads.
- Missing heads: weak candidates (score 0.1-0.4 at the place) are right 2 of 77 on val: not offered as unsure extras. Most misses are
  wrong places, not undetected heads.
- **Tips and grupos**: logistic on the count softmaxes + tip score, counts, beams >= 3, a neighbour mismatch; tip ECE val 0.039 -> 0.016.
  Tip threshold 0.9857: val 31 % unsure, sure precision 0.9925, 90 % of wrong tips caught. A grupo = the minimum of its tips (a stem
  without a tip: 0); threshold 0.867: val 82.6 % of grupos sure, precision 0.966. Tip matching now uses the truth's stem side (about 18 %
  of tips had matched the wrong end in the Phase 4 measure); 514 of 3 412 tips in val accepted crops match no truth unit (left out).
- **Per crop (for 3.1.5 routing)**, val 242 crops (82 with a head or count error):

| rule | sure crops | sure crops with an error |
|---|---|---|
| heads + grupos sure | 159 (65.7 %) | 17 |
| **+ every free tip sure, no stem without a tip** | **116 (47.9 %)** | **4** (1 head, 3 count) |
| the same with the strict head threshold | 83 (34.3 %) | 4 |

  Dev: 56 % sure with 5 errors, 38 % with 2. The second rule is the recommended router signal for 3.1.5 (with the duration check of
  section 3). The grupos here are the truth's; the assembler's own grupos go through `grupo_conf`.

## 9. Layer 1 without the 07 reader (task 3.1.4.5, Sonnet 5.5): dropped as the reader

Code `lab/ocrs/layer1.py` (OCR `layer1`; net by `AITU_L1_NET`, D3L default; `AITU_L1_DIGIT_MAPS` = D2's tuplet channel), helpers
`layer1_asm.py` (assembly by rules), `layer1_stems.py` (stems, beams, joins on the ink), `layer1_net.py` (maps cache
`runs/l1-cache/`), `layer1_marks.py` (clef-blob option, off), `layer1_anatomy.py`, `layer1_hybrid.py` (measure only); tests
`tests/test_layer1.py` (11; with `test_layer1_staff.py` 30 passed). Summary `runs/phase3.1/layer1/summary.md`; log rows `l1-v1`..`l1-v4`.
Every output passes the validator (1 invalid on val).

- v1 (D2): heads + places from `layer1_staff`, stems found on the ink, beam counts from the net's tips plus the ink under its beam
  mask, joins along the tip line; units, columns, grupos, signs, puntillos, size from the net's small classes, bars from the segmenter,
  the ctx. v2: counts of a joined pair from the ink between the stems, `t` from a tuplet digit (value = stems covered), D3L. v3: the beam
  cluster from the first mask beam beyond the head. v4: a lone stem's ganchos from the net only; tip threshold 0.15.

| run | dev accuracy / intra / notas | val accuracy / intra / notas | keep rule vs e04 (val) |
|---|---|---|---|
| e00c + e04 (layer 1 today; dev re-run `l1-base-e04-dev`) | 0.561 / 0.899 / 0.848 | 0.560 / 0.908 / 0.885 | |
| v1 (D2) | 0.267 / 0.900 / 0.869 | | |
| v4 (D3L) | 0.311 / 0.914 / 0.899 | 0.384 / 0.892 / 0.880 | **DROP** (notas -0.47; accuracy -17.6) |
| v4 + e00c's marks (clef, key, octava, trinos) | 0.445 / 0.930 / 0.899 | 0.471 / 0.905 / 0.879 | DROP (accuracy -8.9) |

- Critical rows / crops on val, e04 against v4: **ours wins** head missing 236/38 -> 53/21, size 134/10 -> 50/14, sign 50/18 -> 30/18;
  **ours loses** figure 183/47 -> 509/90 (a lone stem's ganchos: negra as corchea 74, corchea as negra 50; grupos not joined in dense
  crops), clef missing 34/24 -> 71/49, puntillos 27/14 -> 55/24 (a double dot counted once), head extra 28/15 -> 50/25, trino missing
  0 -> 26/23, octava missing 0 -> 24/22. About a third of the accuracy gap is the marks the net has no class for, the rest is figures.
- val was run also for v2, v3 (0.378 / 0.890 / 0.879): not used for tuning, except that the v4 gancho change was prompted by the val
  breakdown and decided on dev.
- Time per crop on the CPU (torch fp32, 3 threads): 0.42 s, of which the net 0.38 s and everything else 0.06 s (place 0.028, stems 0.029,
  assembly < 0.001). On the GPU with the profile of section 6: about 1.5-2 s per page (estimate).
- **Decision**: layer 1 without the 07 reader is not the reader yet (it loses the keep rule); its parts that win (heads, places, size,
  signs) go into the 07 structure: round `l1-h2` = e00c + e04 with D3L's heads, places and size, and our units on the X pentagrama.
  What a 07-free layer 1 still needs, for a later round: net classes for clef changes, octava lines and trinos; gancho counts on lone
  stems learnt from real labels; double puntillos.

## 10. The hybrid: e00c's structure with D3L's heads (round `l1-h2`, Sonnet 5.5)

`lab/ocrs/layer1_hybrid2.py`: the e00c+e04 annotation (cached runs; the 07 reader not run) and ours aligned by column (Jaccard of
(pentagrama, place) sets). h2a: **add** a sure head of ours (`head_sure(strict=True)`) into the old unit that shares a head with ours,
else the old unit of nearest place, else a new unit with our figure; **move** an old head onto our sure head within 2 places; **size**
ours where units share a head; **X/Y** units from our v4 assembly; fallbacks to the old text (invalid merge) or ours (no old reading).
h2b/h2c: + our signs and our size only where the old has none (+ drop of old heads with no net peak >= 0.05): worse (our sign overwrote
right old signs; added heads made units the truth lacks).

| run | dev accuracy / intra / notas | val accuracy / intra / notas | keep rule (val vs e04) |
|---|---|---|---|
| e00c + e04 | 0.561 / 0.899 / 0.848 | 0.560 / 0.908 / 0.885 | |
| h2a | 0.530 / 0.918 / 0.872 | **0.567 / 0.933 / 0.912** | DROP by one section: notas +2.75 (99.5 % of resamples above 0), intra +2.5 (99.8 %), accuracy +0.7 (62 %); `grupos` (151 samples) accuracy 0.536 -> 0.503 (5 samples, limit 2) |
| h2b / h2c | 0.508 / 0.920 / 0.876, 0.513 / 0.921 / 0.876 | | DROP on dev (accuracy -5) |

- val kinds e04 -> h2a (rows / crops): head missing 236/38 -> 96/22, size 134/10 -> 112/16, sign, clef and puntillos equal; **figure
  183/47 -> 302/56, head extra 28/15 -> 92/34**: an added head that was missing before now carries our figure (our assembly's figures are
  weak), so a head-missing row becomes a figure row.
- Next: `l1-h2d` = an added head takes the figure, puntillos and grupo of the old unit of its column and pentagrama; a new unit only where
  the old column has none (a new candidate: one val run).
- Time: the merge 0.086 s per crop (cached maps); the 07 reader it needs adds 3.6-8.5 s per page on the GPU: this hybrid is not a
  "layer 1 without the 07 reader", it is the most accurate layer 1 for the hints.

## 11. Round `l1-h2d`: the hybrid's last round, and the end of 3.1.4.5

- h2d (an added sure head joins the old unit of its column and pentagrama and takes its figure, puntillos and grupo; a new unit only
  where the old column has no unit there) = h2a exactly on dev: the units that hurt came from columns of ours added where e00c has none.
  h2d2 = h2d + `nocol` (heads added only into existing old columns). `AITU_L1H2=add,move,size,x,join,nocol`.

| run | dev accuracy / intra / notas | val accuracy / intra / notas | keep rule (val vs e04) |
|---|---|---|---|
| e00c + e04 | 0.561 / 0.899 / 0.848 | 0.560 / 0.908 / 0.885 | |
| h2d2 | 0.558 / 0.918 / 0.876 | **0.573 / 0.930 / 0.908** | **DROP by one section**: notas +2.35 (99.6 % above 0), intra +2.3 (99.9 %), accuracy +1.3 (79 %); `adorno` (51 samples) accuracy 0.529 -> 0.471 (3 samples, limit 2; its notas 0.903 -> 0.915). `grupos` now level (0.536, notas 0.852 -> 0.883) |

- val kinds e04 -> h2d2: head missing 236/38 -> 138/28, size 134/10 -> 106/15; figure 183/47 -> 290/53, head extra 28/15 -> 71/25; sign,
  clef, puntillos equal.
- **Verdict, by the rule of 3.1.1 (not bent)**: no hybrid is kept as THE layer-1 annotation; layer 1's annotation stays e00c + e04. The
  line is closed here: val has now been read by two hybrid candidates; another variant tuned on the `adorno` loss would fit val.
- What stays for 3.1.5 (each measured there on dev first, as a hint source, not as the reader): D3L heads + `layer1_staff` places +
  `layer1_conf` sure/unsure (heads F1 0.991, the geometry text of `lab/llm/geom.py` can take them directly); h2d2 as the hint annotation
  (its notas gain is significant on val; whether the LLM reads better from it is a 3.1.5 question).

## 12. End of 3.1.4 (2026-12-08)

| Goal of the plan | Result |
|---|---|
| heads F1 >= 0.99 on val | **0.991** (D3L + `layer1_staff`; D2 with the segmenter's lines 0.972) |
| calibrated confidence per head and grupo | `layer1_conf.py`: val ECE 0.085 -> 0.005; routing rule 48 % of val crops sure, 4 of them with an error |
| the duration check | `layer1_check.py`: fail / unknown / ok, a router signal (the segmenter does not give the metre) |
| layer 1 without the 07 reader | built (`layer1.py`), **not kept**: val 0.384 / 0.892 / 0.880 against 0.560 / 0.908 / 0.885 (figures of lone stems, clef changes, octavas, trinos); the hybrid with the 07 structure gains notas +2.35 but fails the section rule |
| time per page | network path 0.87 s GPU / 4.4 s CPU (ONNX on the CPU 22 % faster than torch); the kept layer 1 needs the 07 reader: 3.6-8.5 s GPU, 44 s CPU. **2 s per page is reached only by the 07-free path (~1.5-2 s estimated), which loses accuracy** |

- Open for later (not widened here): a 07-free layer 1 needs net classes for clef changes, octava lines and trinos (the synthetic labels
  have `clef` and `octave` objects), gancho counts on lone stems from real labels, double puntillos. Speed changes: crops cut from one page
  render, heads-only decode, a vectorised place filter, fp16 weights (not bf16 autocast).
- Truth error found, not fixed (3.1.4 owns no truth): `debussy__full_works__p0329__l2__c4` U column 4 lacks a unison `E4:4 dn`. Suspected
  by the duration check, not confirmed: `beethoven__sonatas_32__p0205__l8__c3`, `schubert__sonatas__p0185__l1__c2`.
- Tests: whole `ocr/tests` on the CPU: 942 passed, 72 skipped.
- Environment: `onnxruntime` 1.32.0 and `onnx` 1.23.2 installed into the backend venv by `uv pip install` (not in `pyproject.toml`).
