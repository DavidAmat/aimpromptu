# Review 3, group `r3-lineas-gruesas`: líneas gruesas that cross a head (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: `review3/README.md` + `review2/README.md`; built on `review2/render-colisiones.md`
(the overlap check), `review2/tres-pentagramas.md` (cross beams, `_lift`, `tops`) and the four round-3 render groups
(`r3-alineacion`, `r3-adorno-dibujo`, `r3-adorno-dos-manos`, `r3-silencios`: nothing of theirs touched). Nothing
committed, accepted or rejected. Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-lineas-gruesas/`:
`before/` (the accepted `.ann` of the user's crop, unchanged, and the before pairs), `after/` (pairs after),
`before_tree/` (engine and `aitu_ocr` before my edits), `ann_snap/` (the 1 423 accepted `.ann` measured),
`measure.py` (the check over every accepted crop, 6 processes), `before.tsv`, `after2.tsv` (final), `after.tsv`
(an intermediate version, heads only), `changed2.txt` (the 23 crops drawn differently), `reg/before|after/` (pairs),
`reg/tri/` (print, drawing before, drawing after, cut to the change), `z/` (zooms), `mark.py`, `zoom.py`,
`triple.py`, `fits.py` (which grupos moved, and how), `detect.py`, `audio_before.tsv`, `audio_after.tsv`, `vault/`
(the one printed sheet of the database that changed, before and after).

## 1. Per crop

The truths are right; every fault was the drawing. No `.ann` changed: nothing to accept or reject.

| Crop | Fault | Now | State |
|---|---|---|---|
| `debussy__full_works__p0415__l4__c2` (the user's) | third grupo (U `D5 C5 B4 G4 C4` stems down, L `B3 D3 C3 B2` stems up, four líneas gruesas between the pentagramas): the lines ran over the U Do (C4, ledger line under U) | the lines 0.95 staff spaces lower; the Do's stem keeps 0.5 of white to the lines, the print leaves about 0.5 (zoomed, `z/p0415_g3_after.png` against `z/p0415_g3_print.png`); the L stems shorter, still ~1.5; grupos 1 and 2 unchanged | **fixed** |
| `debussy__full_works__p0414__l3__c3` (reviewed, same piece) | second grupo, the U D4 under the lines | lines 1.0 lower, as printed | fixed |
| `schumman__piano_works_4__p0143__l5__c2` | the corcheas' línea gruesa (stems up) over the B5 of the other voice | line 0.34 higher, over the B5 as printed | fixed |
| `brahms__works_2__p0107__l6__c1` | the line of `=C4,=E4:8.` (up) / `=D4,=F4:16` (dn) flat, through both chords | steep (slope 1.0) from above the C/E chord down to under D/F, as printed; clear of the puntillos and the G4 of the other voice; normal thickness | fixed |
| `debussy__full_works__p0297__l2__c2-3` | the B3/C4 grupos (one stem from L to U) through the chords of the other voice (G4..G5), 3 times; the print does the same (its lines run behind the chords) | lines above the chords (stems 3.5 to 4.6 longer); the third one also over the A5 chord's flag. No room under the G4 (1 staff space, two lines + stems) | fixed by the rule; **the print differs** (lines behind the chords) |

Other drawings that changed (lines 0.1 to 0.6 off a sign, a puntillo, a grace head or within 0.25 of a head; all seen
in `reg/tri/`, zoomed where the change was small): chopin polonaises p0124 l5 c2, op2 variations p0024 l1 c1, rondeaus
p0092 l5 c1, debussy p0129 l1 c1 (no visible change), p0208 l2 c1, p0410 l1 c1, p0419 l4 c1, liszt rhapsodies p0025
l3 c3, rhapsodies_ii p0055 l5 c1-3, mozart concerto 9 p0001 l4 c5 (clear of a grace head), rachmaninoff concerto 2
p0004 l6 c2, concerto 3 p0025 l6 c3, p0027 l4 c1, l4 c2 (off a flat, as printed), preludes p0062 l1 c3 (stub off a
hollow head and its puntillo), brahms works_2 p0075 l5 c2 (off a flat, as printed), schumann works_2 p0146 l4 c1,
works_4 p0101 l5 c2. Truth note seen in passing (not this group): p0414 c3, the first U note also has a corchea flag
up (two voices); p0415/p0414 print five líneas gruesas, written 64 (format limit, already noted in the truth).

## 2. Cause

Engine only. (1) A beam across the pentagramas (`_draw_cross_beam_vrv`, `_draw_printed_beam` mixed or outside) is
placed by Verovio's mixed-beam centre (`vrv.mixed_beam`: half way between the highest stem-up and the lowest stem-down
need, then shifted by the lines stacked on one side): with four or five lines the stack reaches a low head of the upper
pentagrama. Nothing looked at heads. (2) One-staff printed beams (`_draw_printed_beam`) were called with no `others`,
so Verovio's own clearance of the other voice (`_beam_obstacles`) never ran on printed sheets. (3) A mixed one-staff
beam kept Verovio's flat slant even when the print's notes need a steep one. (4) The overlap check had no línea gruesa.

## 3. Prompt rule

None: the four truths are right.

## 4. Format and engine change (printed sheets only; done)

- `src/aitu_backend/sheet/engrave/layout.py`: `CLEAR_HEADS` (module flag), `BeamFit`, `_poly_span`, `_beam_heads`,
  `_fit_beam`, `_fit_coords`, constants `BEAM_HEAD_WHITE` 0.25, `BEAM_DOT_WHITE` 0.1, `BEAM_OWN_WHITE` 0.5,
  `BEAM_STEM_KEEP` 1.25, `BEAM_FIT_SLOPES`, `BEAM_FIT_SIZES`, `BEAM_FIT_TILT`, `_FIT_LOG` (tests). Each línea gruesa
  is a polygon, each head (ellipse in its box), puntillo, sign and flag already drawn is a box. Heads of the grupo must
  stay on their side (their stem keeps `min(what it had, 1.25)`, at least 0.5); any other head may be passed on either
  side. `_fit_beam` finds the move nearest to none: first the lines move up or down (the stems grow with them), then
  their slant changes (41 slopes, -1 to 1), and only when nothing fits they get thinner and closer (0.8, 0.65, 0.5 of
  their size and spacing, costed as 3, 4.5, 6 staff spaces of moving). Nothing fits at all: drawn as before. Called in
  `_draw_printed_beam`, `_draw_vrv_beam` and `_draw_cross_beam_vrv` before the lines and stems are drawn (stem ends,
  `y_beam`, slope, so tuplet numbers follow).
- `src/aitu_backend/sheet/engrave/frames.py` `_sizes`: `L.CLEAR_HEADS = True` while a printed sheet is planned or
  drawn (saved and restored with `GRACE_SCALE`, `vrv.CUE`).
- `ocr/aitu_ocr/drawing.py`: the check has the kind `beam-head` (a línea gruesa, `p` prims of class `beam`, as its
  convex polygon; shared ink >= 0.02). Not done: grace notes' beams (drawn by `_beam_graces`, not moved): 3 crops keep a
  grace sign touching a grace beam (liszt early_and_late p0013 l6 c1, rhapsodies p0078 l2 c1, schubert p0064 l3 c3).
- Format: none.

**Proof.** Measured with the same 1 423 accepted `.ann` (`ann_snap/`), before = `before_tree` with the new check:

| | before | after |
|---|---|---|
| crops with a línea gruesa over a head (all) | 5 (8 overlaps) | **0** |
| other strict overlaps (white 0) | 1 crop (beethoven variations p0073 l4 c2-3, 2 ledger-sign, old) | same 1 crop |
| líneas gruesas touching a sign (info) | 13 crops | 3 (grace beams, above) |
| drawings changed | | 23 crops |

The 150 crops of the regression set are inside the 1 423. Audio check (`review2/tres-pentagramas/engine/audio.py`, 222
stored sheets): the **218 audio sheets byte-identical**; 4 stored sheets are printed (`printed=1`, PDF imports in the
user's vault), 3 identical, 1 changed as the rule wants (`users/1/vault/58e4c6e9…/sheet.f1`: one grupo moved off a
natural sign, `vault/diff.png`). Tests: container `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr
tests/test_pdf_piece.py tests/test_llm_models.py tests/test_paste.py` **1 686 passed**; OCR `ocr/tests` **701
passed, 67 skipped**. New: `tests/test_sheet_printed_review3_beams.py` (7: a line moved off the other voice's head with
and without printed counts, and crossing it without the rule; an audio sheet draws the same; the flag is on only while
a printed sheet is drawn; with no room the lines get thinner and clear both heads; clear lines stay; with room they only
move) and 2 in `ocr/tests/test_drawing_overlaps.py` (`beam-head` kind; the user's grupo has none, it had one before).
Backend logs before the first edit and after: only health checks and the reloads.

## 5. Detector

`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-lineas-gruesas/detect.py` (from `aitu-backend`, `PYTHONPATH=ocr:src`):
the `beam-head` kind of `aitu_ocr.drawing --overlaps` over every accepted crop (`measure.py`, about 2 s on 6 cores),
split by reviewed / not reviewed.

| | reviewed (361) | not reviewed (1 062) |
|---|---|---|
| before | 2 crops (p0414 l3 c3, p0415 l4 c2) | **3 crops**, 6 overlaps (brahms p0107 l6 c1, debussy p0297 l2 c2-3, schumann p0143 l5 c2) |
| after | 0 | **0** |

For the orchestrator: the review page should show p0297 l2 c2-3 to the user (the rule puts the lines over the chords
where the print keeps them behind); a sign or flag under a grace beam is not cleared yet.
