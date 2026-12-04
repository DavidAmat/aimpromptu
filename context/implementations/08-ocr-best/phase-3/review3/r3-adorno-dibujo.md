# Review 3, group `r3-adorno-dibujo`: how notas de adorno and small notes are drawn (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: `review3/README.md` + `review2/README.md`; round-2 reports `render-espaciado.md`,
`adorno-tamano.md`; `r3-alineacion.md` kept (its `_crossed_shifts`, `_same_side_shifts`, `stem_stop` untouched).
Nothing committed, accepted or rejected. Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-adorno-dibujo/`:
`before_tree/` (engine before my edits), `ann_snap/` (the 1 423 accepted `.ann` used), `pairs0/` (before) and `pairs2/`
(after) of the 12 crops of the brief, `reg/tri/<crop>.png` (print, drawing after, drawing before) of every crop whose
drawing changed, `z/` (zooms with a pixel ruler, `zoom.py`), `regress.py`, `reg_before.tsv`, `reg_after.tsv`,
`changed.txt`, `changed_class.tsv`, `measure.py` (render-espaciado's, path fixed), `measure_before.csv`,
`measure_after.csv`, `gaps.py`, `tri.py`, `detect.py`, `detect.tsv`, `detect_all.tsv`, `audio_before.tsv`, `audio_after.tsv`.

## 1. Per crop

The four truths are right; every fault was the drawing. Widths in staff spaces, from the first to the last stem of the
grupo (print: crop pixels / 24; drawing: pair pixels / 24.5).

| Crop | Fault | Change | State |
|---|---|---|---|
| `chopin__archive__polonaises__p0082__l1__c3` | 12 small corcheas (`sm`) spaced as normal ones (2.3 per step): run 25.9 against 15.0 in the print; ledger lines of normal length (1.7) under 0.7-wide heads (print: 1.3) | small room, small ledger lines | **fixed**: run 17.3 (the first step stays 2.3: the L corchea under it asks its room); ledger lines 1.15, the becuadros small and against their heads. Whole crop ratio 1.33 -> 1.12 |
| `chopin__archive__waltzes__p0073__l1__c1` | 13 small corcheas at normal spacing: 27.9 against 15.9; signs planned at full size | small room, small signs placed at their size | **fixed**: 18.4; becuadros and sostenido small. Crop ratio 1.39 -> 1.04 |
| `chopin__archive__polonaises__p0058__l2__c2` | the low grace `G1:8` (three ledger lines): stem of the cue length (2.1) ending under the staff, flag among the ledger lines | lone grace stems pass their ledger lines | **fixed**: stem 5.0 (print 5.0) to staff step 3, flag ends at the bottom line as printed; position unchanged |
| `liszt__rhapsodies__p0079__l3__c1` | three grupos `b1 b2 b3` drawn as one beam of 8 (grupo ids of graces dropped in the second pass); the puntillo of `G5:16.` not drawn | grace grupos carried and drawn one by one; grace puntillos | **fixed**: three beams as printed (2, 3, 3 notes), dot drawn; span 8.6 (print 10.1, before 7.8) |
| `liszt__rhapsodies__p0023__l3__c5` (found by r3-lectura) | the lone `D5:8 gr` beamed into the next grupo | same | **fixed**: D5 with its flag, then D5 G5 beamed |

The 7 other unreviewed `grace-grupos` crops of r3-lectura (beethoven pc-i p0133, pc-ii p0071, concerto_1 p0043, p0053,
liszt dances p0030, mozart concerto 3 p0002): one grupo per hand, drawn byte-identical before and after (seen: same as
the print). `liszt__rhapsodies__p0007__l3__c2`: two voices of graces (`b1` up, `b2` dn, same slots) were one beam;
now each voice has its own beam, up and down, as printed; its two small runs of fusas went 54 -> 49.6 (print 45).

Seen zoomed against the print: all 12 crops of the brief, and the 36 crops whose drawing changed (`reg/tri/`). Left,
minor: in the polonaise p0082 the step from the first small note is 2.3 (the L corchea's room; print 1.2); in liszt
p0079 the ledger lines of B5 and A5 merge into one short dash (Verovio's rule); the small-note crop
`liszt__rhapsodies__p0116__l1__c2` was already narrower than its print (0.53) and is now 0.46 (64ths at `SMALL_MIN`).

## 2. Cause

Engine only (the transcriptions were right):

- `second_pass/walk.py` gave a unit its beam only when it was not a grace (`... and not grace`), so every run of
  graces before a note was beamed as one (`layout._draw_graces_vrv`), and a lone grace with a gancho lost it.
- `frames._printed_width` gave a small note (`Chord.small`) the room of a normal one; its least gap counted a normal
  head; its signs were planned at full size and drawn small right-aligned (the white of a full sign stayed); a run
  of small notes also made room for the signs of the other hand.
- `layout._vrv_ledgers` used a normal head's width for small heads.
- `vrv.grace_stem` / `small_stem`: the cue length, "never extended to the middle line".

## 3. Prompt rule

None: the truth side was right in all four crops (grupo ids of notas de adorno were already written).

## 4. Engine change (printed sheets only; audio sheets byte-identical)

- `ocr/aitu_ocr/second_pass/walk.py`: `Walk.grace_gmap`: each grupo of `gr`/`gr/` units of a crop gets its own beam
  number, set on the grace notes (`Note.beam`).
- `src/aitu_backend/sheet/sheet/frames.py` (`_check_hand`): a printed sheet's beam of grace notes only is not a
  beam group of notes (no "a grace note in a beam group"); a grace on a beam of main notes is still a problem.
- `src/aitu_backend/sheet/engrave/layout.py`:
  - `_grace_runs`, `_slot_beam`, `_run_gaps`, `_beam_graces` (split out of `_draw_graces_vrv`): grace slots in
    runs by grupo; a run of one, or a slot with no grupo between grupos, is drawn alone with its flag; room for that
    flag before the next grace (`_grace_positions`, `_after_positions`, `_extents`); `_lone_tail` looks at the last run.
    No grupo on any grace (every older truth of one grupo per note): one run, as before.
  - `_grace_voices`: two voices of graces in the same slots (each slot has notes of each grupo): a beam per voice.
  - `_past_ledgers`, `LEDGER_STEM_REACH = 3`: a lone grace on ledger lines away from its stem end has its stem to
    staff step 3 (5 for a stem down).
  - grace puntillos (`GRACE_DOT_GAP`), printed sheets.
  - `_small_dx`, `_small_w`: signs of small heads planned against the small head (it stands against its stem);
    ledger lines of a small black head as wide as the head plus the normal extension (print: 1.29 against 1.92).
- `src/aitu_backend/sheet/engrave/frames.py`:
  - `SMALL_ROOM = 0.6`, `SMALL_MIN = 1.2`, `SMALL_FREE = 1.7`: room of a small chord = max(normal room x 0.6,
    min(normal, 1.2 in a grupo / 1.7 alone)). Measured: small corcheas 1.32-1.36 per step (polonaise, waltz), small
    fusas 1.2 (Schubert p0034), small negras of a cadenza 1.75 (polonaise p0074).
  - `_sign_scales`: signs of a small chord at `GRACE_SCALE` (0.6); `_small_signs` leaves them out of the dense-sign
    white.
  - `Column.blank`, `_left_ink`: the white left of small stem-up heads and right of small stem-down heads counts as
    room; the floor of a gap between small notes is a small head.
  - `_printed_gaps`: a small note makes room only for its own hand's signs and graces.
- Tests: new `tests/test_sheet_printed_review3_adorno.py` (9); `ocr/tests/test_second_pass_sheet.py` (2 asserts) and
  `test_second_pass_time.py` (1 assert): grace notes now carry their grupo's beam.
- Not done: `documentation/services/backend/sheet-drawing.md` (no paragraph added; the orchestrator may add one).

**Measures** (`measure.py`, drawing width / print width of the whole crop, the 36 changed crops):

| Kind | Crops | Median ratio before -> after | Mean abs log before -> after |
|---|---|---|---|
| small notes (`sm`) | 13 | 1.191 -> 0.989 | 0.247 -> 0.183 |
| `sm` + grace grupos | 3 | 1.161 -> 0.998 | 0.129 -> 0.112 |
| grace grupos | 8 | 0.972 -> 0.995 | 0.205 -> 0.208 |
| low lone grace stems | 12 | unchanged | unchanged |

Grace grupos were not too wide (liszt p0079: 1.1 to 1.2 per grace, print 1.3 to 1.6), so their spacing is kept; the
"half" of the user is the small-note runs.

**Checks.** Backend logs before the first edit: only `/health` (later only the reloads of my edits). Regression on the
1 423 accepted crops (`ann_snap`, `before_tree` vs the new engine): strict overlaps 1 crop before and after (the known
`beethoven__variations__p0073__l4__c2-3`, 2 ledger-sign, unchanged); 36 drawings changed, all with small notes, grace
grupos or a low lone grace (`changed_class.tsv`). Audio check (222 stored sheets): 218 audio and 3 of the 4 printed
byte-identical; the printed `vault/58e4c6e9-.../sheet.f1` changes (small notes / graces of a PDF sheet: expected).
Engine tests (container) `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr`: **1 610 passed**;
`test_pdf_piece.py test_llm_models.py test_paste.py`: **57 passed**. OCR tests: **683 passed, 72 skipped**.

## 5. Detector

`detect.py` (from `aitu-backend` with the usual prefix; `--all` takes the reviewed crops too): plans each accepted
`.ann` with the engine and flags `sm-grupo` (a chord of small notes), `grace-grupos` (graces of one note in 2+ grupos,
or a lone flagged one beside a grupo), `grace-voices`, `grace-ledger` (a lone flagged grace on ledger lines away from its
stem end), `grace-dot`. **Not reviewed: 1 062 crops, 21 flagged** (sm-grupo 10, grace-ledger 9, grace-grupos 2,
grace-voices 1). All crops: 38 flagged; against the regression, 35 of the 38 changed and 35 of the 36 changed are
flagged (missed: debussy p0359, a grace grupo across the hands). It finds drawings to look at, not truth errors.

**Unreviewed crops whose drawing changed (20)**: small notes: `chopin__archive__preludes__p0053__l5__c2`,
`liszt__rhapsodies__p0116__l1__c2`, `liszt__rhapsodies__p0117__l1__c1`, `liszt__rhapsodies_ii__p0021__l5__c7`,
`schubert__klavierstucke_i__p0034__l5__c1`, `schubert__klavierstucke_ii__p0115__l5__c2`,
`schumman__piano_works_2__p0175__l3__c3-4`; small notes + grace grupos: `liszt__rhapsodies__p0006__l1__c3`,
`liszt__rhapsodies__p0007__l3__c2`, `liszt__rhapsodies__p0060__l4__c2`; grace grupos:
`chopin__archive__nocturnes__p0092__l3__c1`, `liszt__rhapsodies__p0023__l3__c5`; low grace stems:
`chopin__archive__feuille_d_album__p0001__l4__c4`, `liszt__rhapsodies_ii__p0048__l3__c3`,
`mozart__piano_concerto_no3__p0005__l5__c1`, `mozart__piano_concerto_no9__p0001__l4__c5`,
`rachmaninoff__preludes__p0115__l4__c1`, `rachmaninoff__preludes__p0115__l4__c2`, `rachmaninoff__sonatas__p0126__l2__c2`,
`schumman__piano_works_4__p0032__l6__c1`.

## 6. For the orchestrator

No `.ann` changed: nothing to accept or reject.
