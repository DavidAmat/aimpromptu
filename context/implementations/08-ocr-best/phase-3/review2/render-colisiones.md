# Review 2, group `render-colisiones` (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: printed signs drawn, signs that collide, stems that cut heads, segundas on the
diagonal of the print, D2 and D5 of `render-espaciado.md`, E3 if time allows. Built on `render-espaciado` (nothing of
it reverted). Nothing committed. Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/render-colisiones/`:
`before/` and `after/` pairs of the 21 crops (`pairs.sh`), `triples/` (crop, drawing before, drawing after) of the 89
changed crops of the 164 measured, `count.py` (the overlap count), `mark.py` (a drawing with a red circle on each
overlap), `zoom.py`, `triple.py`, `svgdiff.py`, `ann/` (snapshot of the 164 `.ann` measured), `ann_all/` (snapshot of
all 1 425 accepted `.ann`), `before_tree/` (a copy of the engine and second pass without my edits, checked
pixel-equal to the before pairs: the "before" of every count), `*.csv`, `counts.txt`, `mine.txt`, `all.txt`,
`every.txt`, `changed.txt`.

## 1. What changed

**Task 1, printed signs drawn (printed sheets only).**
- `sheet/sheet/data.py`: `Note.sign_printed` (the print has a sign before this head).
- `sheet/sheet/frames.py` `_printed_sheet_signs`: a head with `sign_printed` always shows its sign (`_SIGN_OF`, the
  doubles too); it also counts as the "first return" of rule 2, so no second courtesy sign follows. Rules 1 and 2
  only add signs. The non-printed path does not read the field (audio sheets unchanged).
- `sheet/sheet/f1.py` + `common.parse_spn`: F1 frames view writes `G4!` for a printed sign and reads it back
  (`parse_spn` reads past a `!`, so the LLM-side parsers that call it do not break). Only written when set.
- **Second pass, the one edit in a file of `tres-pentagramas`: `ocr/aitu_ocr/second_pass/build.py`**: one keyword in
  the `Note(...)` of `build_sheet` (`sign_printed=_sign_printed(r)`) and a new function `_sign_printed(r)` (a head
  with `head.sign`, not a `=` second stem). Nothing else in `second_pass/` or `annotation/` touched.

**Task 2, signs that collide (printed sheets only; `engrave/frames.py`, `layout.py`, `vrv.py`).**
- `_sign_scales`: the signs of a beam group with a chord whose signs stack (two signed heads under `STACK_STEPS` 6
  staff steps apart, i.e. two sign columns), and of any chord with `DENSE_SIGNS` 3 signs or more, are drawn at
  `SIGN_SMALL` 0.7 (`Chord.sign_scale`). An octave's signs (one column) keep their size. One size per column of
  voices.
- `vrv.place_accidentals(scale=, ledgers=)`: Verovio's placement with scaled boxes and cut-outs (the white beside a
  small sign stays the full `ACC_MARGIN`: a scaled margin put signs against their own stem); with `ledgers` (printed)
  the ledger lines of every head of the column are boxes the signs clear (Verovio only clears a head's own ledgers).
- `_staff_room`: the least gap keeps two notes of one staff apart across columns of another staff (the fantasia
  case: a L column between two R chords let the R signs run onto the R heads before).
- `_ledger_room` (`LEDGER_ROOM` 0.3): signs of the next note stand further from a head on ledger lines on their side
  of the staff (in `mins`, in `_staff_room` and in the spans of `_printed_gaps`).
- `DENSE_WHITE` 0.6 (was `SIGN_WHITE` 0.3) before a column with small signs: the user's "un poquito más de espacio".

**Task 3, stems that cut heads.** The overlap check counts a stem through a head (`head-stem`): **0** before and
after on all 1 425 accepted crops. ballades p0010 c3 was already fixed by `render-espaciado` (one step per note across
the hands, `FACING_STEMS`): the F3 stem stands 2.5 heads left of the next C4 now. A first version of the D5 rule
(below) made 5 stem cuts (schumann p0149, p0215, p0218, mozart p0133): caught by the check and fixed.

**Task 4, segundas.** Cause: a redonda has `stem == 0`; `_sides` orders its heads as for a stem up (upper head of the
second on the other side) but `_head_dx`, `_draw_chord` and `_extents` placed "the other side" by `stem > 0`, so a
stemless second went up-left. Fix: `layout._right_side(c)` (stem up or no stem) in those places. Every sheet (an
engraving fix; no golden test changed). Stems up and down were already right.

**Task 5.** D2 (`_shared_stems` in `frames._voices`): a `stem2` voice and a voice of heads of its column with the same
stem side, beam, figure, dots and beam lines are one unit of the print: one voice, one stem from the shared head; the
stem2 note draws no head (`layout._draw_chord` skips it) and `_voice_shifts` does not push the other voice aside for
it. D5 (`_same_side_shifts`): a note with no beam in a column where a beamed note of its staff has the stem on the same
side, with its head beyond that note's head (above it for stems down, below for up), stands `HANG_SHIFT` half a head
aside on its stem's side (a whole head within a second). Two unbeamed voices keep one x (schumann p0149: the print
joins their stems). Repeated signs: see section 4.

**Task 6 (E3): not done** (grace grupos across U and L with no host chord; `render-espaciado.md` section 5 has the plan).

**The check.** `ocr/aitu_ocr/drawing.py`: `engraving(sheet, width)`, `overlaps(eng, white=0.0)` and CLI
`--overlaps [--white W]`. Each drawn element is a box: a sign with Verovio's cut-out corners, a head's ellipse, a
stem, a ledger line. Kinds: sign-sign, head-sign, sign-stem, ledger-sign (shared ink), head-stem (a stem more than 0.2
inside a head's sides), head-head. `white` grows the signs: a sign closer than `white` to a head, stem or ledger
counts (own-chord distances count too, so a white of 0.2 also counts Verovio's own 0.25 margins at small sizes).

## 2. Overlap counts (before = `before_tree`, after = now; same snapshot `.ann`)

| Set | white | before | after |
|---|---|---|---|
| 150 crops (`render-espaciado/crops.txt`) | 0 (shared ink) | 0 | 0 |
| | 0.1 | 22 in 11 crops (all ledger-sign) | 11 in 6 crops (ledger-sign) |
| | 0.2 | 129 in 44 crops (107 ledger, 17 head, 5 stem) | 46 in 19 crops (22 ledger, 18 head, 6 stem) |
| my 21 crops | 0 | 9 in 2 crops (4 head-sign, 4 ledger, 1 stem) | **0** |
| | 0.1 | 15 in 6 | 5 in 3 (ledger) |
| | 0.2 | 48 in 8 | 21 in 5 |
| all 1 425 accepted crops | 0 | 25 in 6 crops (7 head-sign, 15 ledger, 3 stem) | **2 in 1** (ledger-sign of a grace note's sign, beethoven variations p0073 c2-3) |
| | 0.1 | 118 in 61 | 42 in 30 (all ledger) |
| | 0.2 | 1 023 in 352 | 257 in 124 |

head-stem and head-head: 0 before and after everywhere. The ledger close calls left are mostly a sign touching a
ledger line of its own chord at 0.1 (mozart concerto 9 p0005: a natural under the ledger of the head above it; grace
notes are placed by the old `_plan_accidentals`, without ledgers). Of the 164 measured crops 89 draw differently (most
by a printed courtesy sign now drawn); widths grew 0 to 1.5 staff spaces (ledger room, dense white), the fantasia
716 to 782 px (65.2 staff spaces).

## 3. Per crop (pairs in `after/`, before in `before/`)

| Crop | Before | Now | State |
|---|---|---|---|
| beethoven sonatas_32 p0308 l7 c3 | nG5, nG4 printed, not drawn | both becuadros drawn | fixed |
| beethoven sonatas_32 p0058 l5 c4 | nC4 not drawn | drawn | fixed |
| debussy p0142 l4 c3 | nB3, nD5 not drawn | drawn (the L chord signs small: stacked in a grupo) | fixed |
| chopin impromptus p0032 l5 c1 | bC4 not drawn | drawn | fixed (repeated ♮C5 of the U grupo: rule 1, section 4) |
| beethoven sonatas_32 p0427 l8 c1 | nF5 not drawn | drawn | fixed |
| chopin polonaises p0082 l1 c3 | nC6 (twice) not drawn | both drawn | fixed |
| chopin concerto_2 p0034 l4 c4 | the main note's ♮ not drawn | drawn, small (sm note) | fixed |
| chopin fantasia p0023 l3 c1 | ♭♭ and ♭ of a chord over the heads of the chord before (8 overlaps) | small signs in two columns, clear of the heads; nC4 of L drawn | fixed; chords 3, 6, 9... repeat ♭/♭♭ the print does not (rule 1); the lone L D2 column is a truth question (print: under the first U chord) |
| debussy p0077 l3 c1 | 41 signs packed, a ledger overlap | small signs, a little more white | fixed as far as rule 1 allows: every chord repeats its ♮ (print: first only), so the drawing stays denser than the print |
| debussy p0193 l3 c2 | flats against the ledger lines of the X notes before | small signs in the X chords, ledger room | fixed |
| chopin ballades p0010 l1 c3 | (stem cut fixed by render-espaciado) | no stem through a head | fixed |
| chopin impromptus p0041 l6 c4 | G3 left of F3 (redondas) | up-right | fixed |
| debussy p0025 l2 c5 | D4 left of C4 (redondas) | up-right | fixed |
| debussy p0168 l1 c2 (D2) | E4 on its own stem half a step left, a beam stub | one x: B3+D4 down to b3, D4+E4 up to b2, E4 right of the stem | fixed |
| chopin op2 p0003 l1 c2 (D5) | blanca B4 on the stem of F4 | half a head left, its own stem | fixed; ♮ on the 2nd E5 is rule 1 |
| debussy p0382 l1 c2 | ♭♮ on every U chord | same (rule 1) + the printed nE6, ♮ and ♭ of the L chords now drawn | signs: rule 1 (section 4) |
| chopin impromptus p0014 l1 c5 | ♮ on the last A5 grace | same (rule 1: A natural in 4b after the trill note) | rule 1 |
| debussy p0341 l4 c1, c2, p0354 l1 c1, p0359 l1 c3 (E3) | grace grupo split | same | **left** (E3 not done) |

## 4. For the orchestrator

- **Rule 1 repeats signs the print does not have.** Every "repeated sign" seen (fantasia, debussy p0077 and p0382,
  op2 p0003, impromptus p0014 and p0032) is plan 2.3 rule 1: "the sign every time a note is outside the armadura".
  The print writes it once per compás. Under the decision of this round (printed signs always, the rule only adds)
  they stay. If the user wants the drawing to match the print here, rule 1 should become "once per compás per note
  (letter and octave), and again after another alteración of it", i.e. print-like; then `sign_printed` alone plus the
  courtesy rule would draw almost exactly the `.ann`. One line in `_printed_sheet_signs`; I did not change it.
- **F1**: frames view `C4!` = a printed sign (proposal for `documentation/.../sheet-f1.md` section 2, not my file).
- The second pass README (`second_pass/README.md`, `tres-pentagramas`' file) could mention `Note.sign_printed`.
- Backend reloaded with the engine edits; the logs showed only health checks before the first edit and later.
- Detector of crops at risk: `count.py` with `ANN_DIR` (over every accepted crop, about 15 s); after the change 1
  crop has a strict overlap and 30 have a sign within 0.1 of a ledger line.

## 5. Tests

- Engine, container: `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr` **1 581 passed** (the golden and
  drawing tests of audio sheets unchanged); `tests/test_pdf_piece.py test_llm_models.py test_paste.py` 57 passed. New:
  `tests/test_sheet_printed_engine8.py` (14 tests: courtesy sign drawn, F1 round trip, rules still add, audio sheet
  ignores the mark, small signs in a grupo, octave and lone sign keep their size, signs clear across a column of the
  other hand, ledger room, segunda right on redonda and blanca, shared stem, two stems down, audio sheet no small
  sign).
- OCR: `ocr/tests` **682 passed, 72 skipped**. New: `ocr/tests/test_drawing_overlaps.py` (6 tests: the check's kinds,
  the white, the printed signs reach the sheet, a grupo of signs with no overlap).
