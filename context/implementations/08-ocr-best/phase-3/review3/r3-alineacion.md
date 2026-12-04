# Review 3, group `r3-alineacion`: notes close but not aligned (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: `review3/README.md` + `review2/README.md`. Nothing committed, accepted or rejected.
Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-alineacion/`: `before/` (accepted `.ann` before), the
fixed `.ann`, `pairs0/` (before), `pairs1/` (truth fixed, old engine), `pairs2/` (truth fixed, new engine), `z/` (zooms
with a pixel ruler, `zoom.py`), `reg/before|after/` (pairs of every crop the engine change redraws), `ann_snap/` (the
1 423 accepted `.ann` the regression used), `before_tree/` (the engine without my edit), `regress.py`, `survey.py` +
`classify.py` (every two-voice column of the dataset and its shift), `detect_alineacion.py`, `detect_unreviewed.txt`.

## 1. Per crop

Measures in crop pixels (24 px per staff space, a head about 30 px wide).

| Crop | Fault | Change | State |
|---|---|---|---|
| `liszt__rhapsodies_ii__p0021__l5__c3-4` | **truth**: compás 2, the hollow D6 (stem up, the trill voice) [260, 296] touches the dotted negra C6 (stem down) [300, 334], a second: one column by rule 1. Written `U: D6:1` as a column of its own (and as a redonda; the stem is printed) | `U: D6:2 up C6:4. dn L: A4,C6:4. dn` | fixed: D6 and C6 side by side, stems facing in the middle as in the print |
| `brahms__works_2__p0061__l3__c4` | **truth** (U): the negra D4 (dn) [298, 325] overlaps the blanca chord's A3 [305, 340] by 0.74 head: one column by rule 2; written as two columns. **Engine** (L, first chord): the blanca E3 (up) stands 10 px (0.33 head) right of the octave nA2,nA3 (dn) in the print; drawn a whole head right | `U: D4:4 dn bA3,B3,B4:2 up L: B2,F3:4 dn` + engine rule `crossed` | fixed: D4 on the L chord's vertical, the blanca chord 0.35 head right; the L blanca 0.35 head right of the octave |
| `schubert__klavierstucke_i__p0131__l3__c2` | **truth**: B4 negra (up) [503, 535] touches D5 (dn, b3) [474, 507], centres 29 px apart; the next column is 150 px away. A nota colgando (rule 3): D5's column. Written as a column between D5 and C#5 | `U: D5:8. dn b3 B4:4 up L: B2:8. dn b4` + engine rule `crossed` (heads side by side) | fixed: B4 right beside D5, D5's puntillo above B4 as in the print |
| `chopin__archive__ballades__p0010__l1__c3` | **engine**: A2 blanca (up) under F3 (up, b1) on one vertical in the print with a short stem; `_same_side_shifts` put it half a head right | none (truth right) + engine rule `short` | fixed: A2 aligned under F3, stem ends 0.75 space under F3's centre (print about the same) |

Seen zoomed in each drawing (`pairs2/`, `z/*_after.png`) against the print. Left, minor: **liszt** the U C6 stands one
head right of the L C6 (the engine moves the stem-down note of a second right; this print keeps the stem-down note on
the column and puts the stem-up D6 left of it; another print, liszt dances p0006, does the opposite, so the engine
cannot choose from the `.ann`) and the trill's wavy line crosses the D6 stem (the print ends the stem at the wavy
line). Neither was the user's complaint.

## 2. Cause

- Truth (3 of 4): the four column rules already said one column (rule 1 second, rule 2 overlap > half, rule 3 nota
  colgando). Sonnet read the two voices as two onsets: the heads are side by side, the stems point opposite ways and
  the rhythm (a held note beside moving notes, a tresillo in brahms) made a second column look right. In liszt it also
  took the stemmed hollow head for a redonda.
- Engine (2 of 4, and the drawing of the fixed truths): `layout._voice_shifts` moves a voice a whole head (two with a
  head beside the stem) whenever the voices' heads interleave, also when no head collides; `_same_side_shifts`
  (review 2, D5) always moved a hanging note half a head. The prints keep crossed voices 0.2 to 0.6 head apart
  (measured: brahms p0061 0.33, brahms p0042 0.5 to 0.6, rach p0109 about 0.2, mozart concerto 9 p0008 about 0.1 to
  0.2, chopin sonata p0059 about 0.3) and an aligned note with a short stem when there is room (ballade).

## 3. Prompt rule (`transcriber.md`, section "Columns", after the nota colgando bullet; 47 words, replaces nothing)

```text
- **Two voices printed close.** A note of one voice that touches, or stands just beside, a note of the other voice
  of its pentagrama (a blanca or negra held beside moving notes, stems pointing opposite ways) is in that note's
  column, not a column of its own between two columns.
```

Check list item 2, add at its end: `two voices of one pentagrama that touch share the column.`

## 4. Format and engine change

**Format: none needed.** The format already says how to write these notes (one column, two units); the small offset
is inferred by the engine from the heads and stems, so no "a little left/right" mark was added.

**Engine (printed sheets only; `sheet.printed`, audio sheets untouched):**

- `engrave/frames.py`: `_crossed_shifts` (new, called before `_same_side_shifts`): two voices of a column with opposite
  stems whose stems face each other's heads (the stem-down voice has a head above the lowest head of the stem-up
  voice) and no head a second or less apart: the stem-down voice keeps the column's x, the stem-up voice stands
  `CROSS_SHIFT` 0.35 head right when one voice's heads stand around the other's (an octave around a note), a whole head
  right when every head of the stem-down voice is above (schubert). Seconds and unisons keep `_voice_shifts`.
- `_same_side_shifts`: a negra or longer whose heads are `SHORT_STEM_GAP` 5 staff steps or more from the grupo note's
  heads, with no third voice a third or less from it, keeps the column's x with `stem_stop` (its stem ends
  `SHORT_STEM_CLEAR` 0.75 space before that head). Closer (op2 p0003, rach p0098: the print shifts) it stays half a head
  aside as before.
- `engrave/layout.py`: `Chord.stem_stop` (default None) and the cap in `_draw_unbeamed_stem` (both paths).
- Tests: `tests/test_sheet_printed_review3.py` (7: octave around a note, chord around a note, note under a note side by
  side, a second keeps a whole head, short stem, close voice still half a head, audio sheet keeps the old shift).

**Checks.** Backend logs before the first edit: only `/health`. Regression on all 1 423 accepted crops (one `.ann`
snapshot, old engine in `before_tree/` vs new): strict overlaps 1 crop before and after (the known ledger-sign of
beethoven variations p0073 c2-3); my 3 fixed truths + the ballade: 0 overlaps. 14 drawings changed, all expected:
brahms p0061, the ballade, and 12 crossed-voice crops (beethoven variations p0085, brahms 1 p0074, brahms 2 p0042,
polonaises p0124, sonatas p0059, debussy p0358, debussy p0412, mozart concerto 9 p0008 c1 and c1-2, rach preludes
p0062, p0109, rach sonatas p0039); 6 of them checked zoomed against the print (all closer to it than before).
Audio check (`tres-pentagramas/engine/audio.py`, 222 stored sheets): the 218 audio sheets and 3 of the 4 printed
(`printed=1`, PDF-reference) sheets byte-identical; 1 printed sheet (`vault/58e4c6e9-.../sheet.f1`) changes in 3
columns, all by the crossed rule (expected for a printed-only rule). Engine tests (container) `tests/test_sheet_*.py
tests/test_part_sheet.py tests/omr`: **1 601 passed**; `test_pdf_piece.py test_llm_models.py test_paste.py`: **57
passed**. OCR tests: **683 passed, 72 skipped**.

## 5. Detector

`detect_alineacion.py` (run from `aitu-backend` with the usual prefix; `--all`, `--list`, `--drawn`). Over the
accepted `.ann`:

- `apart` (truth): a column with one unit only (one pentagrama, no grupo, no nota de adorno) holding a longer figure
  than a unit of the same pentagrama in the column before or after (same compás), with the other stem side and heads
  that interleave or stand a third or less apart. It flags the 3 truth faults of this group (old truths). **Not
  reviewed: 19 crops, 27 places** (all: 27 crops). Precision is low: of 4 checked zoomed (brahms 2 p0092, schumann 1
  p0128, schubert p0023, plus chopin minor works p0034 l2 c5 already found wrong by `columnas`), 1 wrong; the false
  ones are a held note followed by another chord. The `.ann` cannot tell the x of the heads: each hit needs the zoom.
- `drawn` (engine, for the user's eye): columns where the new `crossed` rule acts. Not reviewed: 6 crops, 12 columns
  (all: 14 crops, 24 columns).

## 6. For the orchestrator

Accept (the ctx line did not change; `--gt "user review 3 + opus fix"`):

```text
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept liszt__rhapsodies_ii__p0021__l5__c3-4 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-alineacion/liszt__rhapsodies_ii__p0021__l5__c3-4.ann --gt "user review 3 + opus fix"
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept brahms__works_2__p0061__l3__c4 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-alineacion/brahms__works_2__p0061__l3__c4.ann --gt "user review 3 + opus fix"
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept schubert__klavierstucke_i__p0131__l3__c2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-alineacion/schubert__klavierstucke_i__p0131__l3__c2.ann --gt "user review 3 + opus fix"
```

All three print `ok` in `lab.gold check`. The ballade keeps its truth (engine fix only). No reject.
