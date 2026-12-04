# Review 3, group `r3-pentagrama-extra`: the fourth pentagrama (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: the user on `brahms__works_1__p0174__l2__c3` ("el último pentagrama, el cuarto,
que es el segundo adicional, no lo estás poniendo. Renderízalo"), the 6 `staff-order` truths and the "ossia printed at
normal size" open point of `review2/tres-pentagramas.md`. Nothing committed, accepted or rejected.

Work dir `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-pentagrama-extra/`: `before/` (old truths), the fixed `.ann`,
`pairs0/` (old truth, old engine), `pairs1/` (fixed truth, new engine), `z/` (zooms), `before_tree/` (engine and
`aitu_ocr` before my edits), `ann_snap/` (the 1 423 accepted truths used), `regress.py`, `reg_before.tsv`,
`reg_after.tsv`, `changed.txt`, `audio_before.tsv`, `audio_after.tsv`, `rename.py`, `detect.py`, `detect.tsv`.

## 1. Per crop

**Where the fourth pentagrama was lost: the drawing.** The truth of p0174 already had `Y` (round 2 added it); the
second pass dropped it (`staff-dropped`: "the app's sheet has one pentagrama extra"), so the engine never saw it.
Now `Y` is the sheet's second pentagrama extra (staff 4) and the engine draws it (section 4).

| Crop | What was wrong | Change | State |
|---|---|---|---|
| `brahms__works_1__p0174__l2__c3` (user) | **engine**: Y (the ossia's mano izquierda) dropped | engine (section 4); truth unchanged | **fixed**. Zoomed: X and Y small under L with a brace, start line and bar line through both; Y heads checked by pixel against the print (F2 eighth, F3+C4, B3+bD4, grupo F4 D4 B3 F3 stems down with 2 ledgers on F4, grupo bD3 B2 A2 F3 stems up). Left (signs group): the engine prints a flat again on D4 in Y's grupo and on L's D4,F4 (rule 1 of `_printed_sheet_signs`: a note outside the armadura prints its sign every time; the print relies on the compás) |
| `beethoven__sonatas_32__p0406__l7__c1` | `staff-order`: `U X` for two piano pentagramas (both treble) | X→L, `ctx U=treble L=treble`, `--fix-ctx` | fixed; drawn as two staves with brace, same notes as before |
| `debussy__full_works__p0415__l4__c1` | `staff-order`: `X U L` | X→U, U→L, L→X, `ctx U=treble L=bass X=bass` (L's clef change to treble kept as `clef L treble`) | fixed; zoomed: three staves in the brace, the L→U grupo of fusas joined as printed, 8va/8vb on U/X |
| `liszt__dances_for_piano_i__p0027__l1__c2-3` | `staff-order`: top piano pentagrama (outside the brace) named X. **Reviewed "bien" today** (the user saw it drawn as an extra above) | X→U, U→L, L→X, `ctx U=treble L=treble X=bass` | fixed; three full-size staves, notes as before. The orchestrator may skip it since the user approved the old drawing |
| `liszt__dances_for_piano_i__p0031__l2__c1`, `p0032__l1__c1` | `staff-order`, same as p0027 | same | fixed |
| `liszt__rhapsodies_ii__p0063__l3__c1` | `staff-order`: `X U`, notes on the lower one | X→U, U→L, `ctx U=bass L=bass` | fixed; the run on L with 8vb, empty U |
| `liszt__early_and_late_works__p0031__l4__c1` ("ossia at normal size") | not normal: X ("Piano zu 7 Okt.") measures 15.1 px a space against 24 (`images.py lines`); the ctx missed `,small` (the truth's own comment said so), so X counted as a played third pentagrama | `ctx U=bass L=bass X=bass,small` | fixed; X drawn small apart, out of `notes.pmn` |
| `liszt__rhapsodies__p0117__l1__c1` (found by the detector) | an ossia of **two** small pentagramas above (brace), the upper one cut at the crop's top; the truth had only the lower one, as X ("# unsure: a fourth, small staff ... is not written") | ctx `X=treble,small Y=treble,small U=treble L=bass`; old X→Y; new X read by pixel: G5–A4, F5+A5–G4, E5+G5–F4, D5+F5–B4, semicorcheas stems down, each pair a grupo | fixed; drawn as two small staves with brace above U L, matches the print |
| `liszt__rhapsodies__p0034__l3__c1-2` (Y truth, redrawn) | Y was the **next línea's** ossia (its dotted line goes down to the next system, under it the next system's 8va); the user reviewed this crop when Y was not drawn | Y parts, `clef Y`, `8va Y` removed; ctx without Y | fixed; drawing = what the user approved |
| `brahms__works_1__p0185__l4__c4`, `schumman__piano_works_2__p0083__l1__c2` (Y truths, redrawn) | none: X+Y small ossias (16 and 17.4 px a space) | none | drawing now shows Y (checked against the print) |
| `liszt__rhapsodies_ii__p0066__l1__c1` (Y truth) | the línea has **five** pentagramas (small X above, U L, a two-pentagrama ossia below); the truth has four (no fifth, the format has no name for it); ctx says `Y=alto` but the comment reads Y as treble | none | open: needs a fifth name (`Z`) or a reject `#` of the ossia sample; Y now drawn |
| `schubert__sonatas_ii__p0202__l1__c1-3` (Y truth) | X+Y are not an ossia of this línea but a footnote example ("51 a", 4 compases of its own); the truth merged its columns with U/L ("# unsure") | none | open: propose removing X and Y from the truth (or reject); Y now drawn as written |
| `liszt__rhapsodies__p0032__l5__c1` | ctx names X Y (the ossia over compases 4-5 of the línea), no notes in this crop | none | unchanged drawing |

All 10 fixed files: `lab.gold check` `ok` (p0117 keeps its old `grupo-mixed-size` warning on U's b2), `--overlaps` 0.

### Accept (do not run here)

brahms p0174: no accept (truth unchanged, engine fix).

```text
D=/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-pentagrama-extra
T -m lab.samples accept beethoven__sonatas_32__p0406__l7__c1 $D/beethoven__sonatas_32__p0406__l7__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept debussy__full_works__p0415__l4__c1 $D/debussy__full_works__p0415__l4__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__dances_for_piano_i__p0027__l1__c2-3 $D/liszt__dances_for_piano_i__p0027__l1__c2-3.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__dances_for_piano_i__p0031__l2__c1 $D/liszt__dances_for_piano_i__p0031__l2__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__dances_for_piano_i__p0032__l1__c1 $D/liszt__dances_for_piano_i__p0032__l1__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__rhapsodies_ii__p0063__l3__c1 $D/liszt__rhapsodies_ii__p0063__l3__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__early_and_late_works__p0031__l4__c1 $D/liszt__early_and_late_works__p0031__l4__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__rhapsodies__p0117__l1__c1 $D/liszt__rhapsodies__p0117__l1__c1.ann --gt "user review 3 + opus fix" --fix-ctx
T -m lab.samples accept liszt__rhapsodies__p0034__l3__c1-2 $D/liszt__rhapsodies__p0034__l3__c1-2.ann --gt "user review 3 + opus fix" --fix-ctx
```

No reject. To decide: schubert p0202 (remove X/Y or reject) and liszt
p0066 (a fifth pentagrama).

## 2. Cause

- p0174: the truth was right since round 2; the second pass and the app's sheet held only one pentagrama extra, so `Y`
  was dropped with a warning nobody sees on the page.
- `staff-order` (6): the names came from the segmenter's roles (`extra:other-instrument` for a piano pentagrama
  outside the brace, `extra:ossia` for the upper of two), copied by the transcribers (round-2 cause 1).
- p0117 and early_and_late p0031: the segmenter found one pentagrama too few (a cut one) or gave no `small`; the
  Sonnet readings saw it ("# unsure") but kept the given ctx.
- p0034: the crop box holds the next línea's ossia and the segmenter gave it to this línea; the readings followed.

## 3. Prompt rule (`lab/prompts/transcriber.md`, section "Columns")

Replace the sentence "A small pentagrama (an ossia, an orchestra part) is `X`, a second one `Y`, with `,small`." by
(+33 words):

> A small pentagrama (an ossia, an orchestra part; measure it with `lines`) is `X`, a second one `Y`, with `,small`:
> write every pentagrama of the línea, also a fourth one cut by the crop's edge. A pentagrama whose dotted line goes
> down to the next línea belongs to that línea.

## 4. Format and engine change (done; printed sheets only)

Format: no change needed for `Y` (section 3 already names it). Open: a línea of five pentagramas (liszt p0066) has no
name for the fifth.

- `src/aitu_backend/sheet/sheet/data.py`: `Sheet.extra_staff2` (the second pentagrama extra, notes `staff=4`);
  `carry_extras` copies it.
- `sheet/sheet/f1.py`: hand `Y:`, `Y=` in the clefs line, line `extra Y=below,small` (old texts unchanged).
- `sheet/sheet/frames.py`: `check` accepts staff 4 with `extra_staff2` (else a problem), checks its place;
  `_printed_sheet_signs` runs on staff 4.
- `sheet/engrave/frames.py`: `_Y`, `_apart`, `_extra_of`, `_pair`, `_side`, `_pair_gap`, `_brace_at`; `_stretches`,
  `_extra_head`, `_extra_segments`, `_draw_extra`, `_extra_bars`, `_place_graces_after`, `_trill_waves` take the
  staff; `_plan` gives staff 4 its own beam groups, size and stretches (`Layout.stretches2`: those of X when both stand
  on one side); `_draw_system` places Y next to X on the same side (below: under X; above: between X and U; gap as
  between the hands at the ossia's size), else on its own side, with bar lines through both, a start line and a brace
  for a pair; `System.extra2_top/extra2_space`.
- `sheet/engrave/layout.py` (`System` fields), `sheet/engrave/svg.py` and `ocr/aitu_ocr/drawing.py` (staff-4 offset).
- `ocr/aitu_ocr/second_pass/walk.py` (`STAFF_NO["Y"] = 4`, `Walk.extra2`, `_place_of(names, name)`), `build.py`
  (`extra_staff2`, never played: out of `notes.pmn`), `README.md`.
- Tests: new `tests/test_sheet_printed_review3_extra2.py` (7: F1 round trip, check, pair below, bar line through the
  gap, pair above, one above and one below, no staff 4 without Y); `ocr/tests/test_second_pass_crops.py`: the Y test
  now asserts Y kept as staff 4 and not played, plus an unknown pentagrama still `staff-dropped`.

Not done: `part_sheet` (the app's edit tools) knows nothing of staff 4; only an OCR sheet can carry it today.

Checks. Backend logs before the first edit: only `/health`. **One slip:** my first save of `frames.py` had a syntax
error and the backend reloaded with it for about a minute (no job was running; it restarted clean after the fix).
Audio check: **222 stored sheets byte-identical**. Regression over the 1 423 accepted truths (`ann_snap`): exactly the
6 Y truths drew differently, strict overlaps 1 crop before and after (the known beethoven variations p0073 c2-3); my 10
truths 0. Engine tests (container) `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr tests/test_pdf_piece.py
tests/test_llm_models.py tests/test_paste.py`: **1 693 passed**. OCR `ocr/tests`: **702 passed, 72 skipped**.

## 5. Detector

`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-pentagrama-extra/detect.py` (`--tsv detect.tsv`): per accepted truth,
flags `four` (4+ pentagramas in the segment, or `Y` named), `ossia` (a small pentagrama), `fewer` (the truth names
fewer than the segment), `order` (`staff-order`), `img` (more five-line sets in the crop image than names:
`images.find_lines` on 8 vertical strips, the most found). Not reviewed by the user: **6 strict** (`four`, or 4+ sets in
the image): liszt rhapsodies_ii p0066 (5 pentagramas, open), schubert p0202 (open), schumann p0083 and brahms p0185
(right), liszt p0117 (fixed here), debussy p0379 l3 c3 (image noise, 3 pentagramas); plus **5** `order` (fixed here),
21 `ossia`, and 19 `img` with 3 sets on a two-pentagrama línea (mostly ledger lines and hairpins: 1 of 1 spot-checked
was noise).
