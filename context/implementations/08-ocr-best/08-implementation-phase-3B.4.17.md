# 08. Phase 3B.4.17: alignment and the symmetry of grupos: implementation notes

Brief `08-phase3B.4-briefs/3B.4.17.md`; plan `08-plan-phase-3B.md` 7.12. Supervisor Opus 5.5, 2026-12-13, cores 26-29. Only AI agents read this file.
Data: `F = /mnt/ssd2/aimpromptu/ocr/granular/fix/columns/`. Base: scene-8 (`scene8/<set>/final/`).

## 1. Tools (`lab/granular/fix/columns/`)
- `count.py`: per crop the minor `head:column` rows (truth vs reading), `pos` (`fix.spacing.measure.crop_stats` of the layout drawing), the symmetry check
  (`symmetry`: three members in a row of one grupo whose printed gaps are equal, within 12 % and 0.25 ss; broken when the drawn gaps differ by > `SYM_DRAW` 0.35 ss;
  gval scene-8: printed difference p50 0.075 / p99 0.235, drawn difference p50 0.093 / p90 0.375). `--set-flag` as run8. Out `F/count/<name>/<set>/`.
- `geom.py` (stem side of a unit), `look.py` (boxes on the original), `pictures.py` (original / scene-8 / new, one scale, x window), `flags.py` (`set_flags`, `FLAG_ARGS`), `rules.py`.

## 2. Table of causes (scene-8; column rows gval / pdev / gtrain = 6 / 11 / 63 in 4 / 7 / 31 crops)
| cause | rows (crops) gval / pdev / gtrain | fixed |
|---|---|---|
| A. a second's displaced head places the chord (the user's p0016 l3 c1: F4 right of the up stem overlaps G5 0.745, C4/E4 overlap A5 0.64; largest overlap wins; the double sharp plays no part: no head box holds it, removing the sign changes nothing) | 0 / 2 (1) / 2 (1) | yes |
| B. two voices of one pentagrama printed shifted (overlap 0.24-0.43 < 0.5; truth one column) | 2 (1) / 1 (1) / ~16 (9) | 4 crops (VOICES); the rest are side by side (overlap <= 0) or up-left/dn-right at 1.3 head: no clean rule (negatives at the same geometry) |
| C. a unit not linked to the other head of a second blocks the merge (redonda + blanca + dotted blanca, chopin sonatas p0072 l5 c5; D3 left as its own unit beside its chord, schubert sonatas_ii p0215 l4 c1) | 0 / 4 (2) / 4 (2) | yes (SECOND_CHAIN) |
| D. nota de adorno vs a note of the other hand (truth writes the adorno apart, format 4.4 says one column) | 3 (2) / 1 (1) / ~10 (9) | no: truths inconsistent (3B.4.10 section 6; `ADORNO_OWN_COLUMN` on, trial `F/trials/<set>/adown`: crops fixed / broken gval 2 / 0, pdev 1 / 1, gtrain 4 / 4) |
| E. detector / other families: two stems merged in one unit (mozart klavierstucke p0092 l4 c2), dense small notes (chopin etudes p0095 l5 c1), places, staves X/Y (rachmaninoff p0094, schubert p0202, debussy p0415, beethoven p0037, p0157) | 1 / 2 / ~20 | no (3B.4.16 / figuras) |
Drawing (symmetry broken triples, gval+pdev+gtrain 373 on `vc-units`): no sign / no interleave / no mixed column 160 (mostly 0.36-0.45 ss, near the tolerance), a sign in the span 103, a column whose units of two hands stand apart in print 109, other-staff columns between members 79. Sub-causes looked at: the tucking opens a gap for a sign that touches the ledger line of the note before (beethoven sonatas_32 p0363 l5 c4, print tucks the sharp under E4); a column's x is the median of all its heads (a 3-head chord outvotes the grupo note above); octava marks take room in the engine (p0016: without the `8va` marks the crop mean error 0.45 -> 0.17 and the #D6 column +0.5 -> +0.36 ss: `src` engine, not mine).

## 3. What changed (all off by default; `fix/columns/flags.py` turns them on)
- `reader/read.py`: `COLUMNS_STEM = False` + 3 lines at the top of `_Reader.columns` (agreed with main). `reader/columns.py`: `columns(reader)`, a copy of `_Reader.columns` where
  (1) rule (b) links come in two tiers: stem-side heads of both units first, then links that need a displaced head (a displaced head places its chord only where the stem side found no partner;
  scene-8 columns: 26 of 196 down-stem and 16 of 185 up-stem chords with a second align by the displaced head, e.g. schubert sonatas p0132 l3 c3); (2) `VOICES` (on): opposite-stem units of one
  pentagrama, stem-side overlap in (0.2, 0.5] -> one column (truth one column at 0.24-0.43, two columns at <= 0.12); (3) `SECOND_CHAIN` (on): a unit linked by an overlap (not a shared head) to one head of a
  touching second is linked to the other; (4) nota colgando distance and column order from stem-side centres.
- `fix/spacing/layout.py`: `STEM_X` (displaced heads of a second leave the column x), `COLUMN_X` "heads" | "units" | "grupo" (+ `GRUPO_MIN` 3): "grupo" = the units in a grupo of >= 3 members give the x, else the median of units.
- `aitu_ocr/drawing.py`: `TUCK_SIGN_LEDGER` (`_tuck_hits`: a ledger-sign overlap opens no tucked gap).
- Run: `run8 --set <set> --name final --rules --set-flag lab.granular.reader.read:COLUMNS_STEM=True --set-flag lab.granular.fix.spacing.layout:STEM_X=True --set-flag lab.granular.fix.spacing.layout:COLUMN_X=grupo --set-flag aitu_ocr.drawing:TUCK_SIGN_LEDGER=True` (`F/trials/<set>/final/`); count: `fix.columns.count --set <set> --readings F/trials/<set>/final/reader` + the 3 drawing flags.

## 4. Proof
- Off: `run8 --name off` readings = scene-8 byte for byte on gval and pdev (diff -rq, only `summary.json`); drawing + layout with switches off = HEAD on 50 pdev crops (SVG and layout JSON hashes, `F/proof/hashes.json`, Sonnet worker 2).
- Tests: `ocr/tests/test_granular_fix_columns.py` (20) + `test_granular_fix_columns_rules.py` (15) pass; reader / spacing / drawing tests 160 passed as before.

## 5. Numbers against scene-8 (critical unchanged everywhere: gval 21, pdev 43, gtrain 170; 0 better / 0 worse; every other family's rule unchanged)
| | gval | pdev | gtrain |
|---|---|---|---|
| column rows (crops) | 6 (4) -> 4 (3) | 11 (7) -> 4 (3) | 63 (31) -> 55 (26) |
| crops with a changed reading | 1, all better | 4, all better | 5, all better (no other diff row changes) |
| pos mean of crop means | 0.0818 -> 0.0831 | 0.2375 -> 0.2309 | 0.1351 -> 0.1290 |
| pos mean of crop max | 0.3053 -> 0.3039 | 0.7351 -> 0.7219 | 0.4486 -> 0.4283 |
| crops pos better / worse (> 0.05) | 2 / 3 | 8 / 3 | 32 / 9 |
| rendering-position | 5 -> 5 | 10 -> 9 | 32 -> 29 |
| rendering-order | 0 -> 0 | 1 -> 0 | 1 -> 0 |
| symmetry broken / printed-equal triples | 44 / 395 -> 36 | 77 / 461 -> 58 | 293 / 1966 -> 243 |
- Worse pos crops: the voices now in one column are drawn on one x where the print shifts them (rachmaninoff sonatas p0039 l1 c2 0.22 -> 0.34, chopin sonatas p0072 l5 c5 0.27 -> 0.44, prelude no20 p0001 l3 c1 0.03 -> 0.10: the reading is right now, the engine draws one column on one vertical); COLUMN_X grupo moves a few columns to their grupo member (beethoven p0213 l5 c3 0.04 -> 0.10).
- chopin variations p0016 l3 c1: reading `U: A5 ... L: C4,E4,xF4` in one column (column rows 2 -> 0, minor 6 -> 3); drawing: A5, G5, F#5 at the print's x (zoom `F/look/final-zoom/p0016_side.png`), pos mean 0.49 -> 0.45, max 2.08 -> 1.87 (the first column after the key, engine room for the octava start). Left: the L b6 chords still drawn unequal (the #D6 / G3,G4 column +0.5 ss: octava end mark room, engine).

## 6. Rules (`fix/columns/rules.py`; before = scene-8 readings, switches off, `F/rules/before/`; after = final, `F/trials/<set>/final/rules/`)
| rule | gval | pdev | gtrain |
|---|---|---|---|
| column-other-hand (reading) | 0 -> 0 | 2 -> 1 | 6 -> 5 |
| second-moves-column (layout x moved by a displaced head > 0.25 ss) | 1 -> 0 | 3 -> 0 | 29 -> 0 |
| alteracion-moves-column (signed column drawn > 0.5 ss off its neighbours) | 16 -> 18 | 28 -> 25 | 113 -> 90 |
| grupo-symmetry | 44 -> 36 | 77 -> 58 | 293 -> 243 |
| chord-off-other-hand (aligned in print, drawn > 0.5 ss apart) | 1 -> 1 | 5 -> 4 | 28 -> 28 |

## 7. Pictures looked at
`F/look/p0016_boxes.png` (boxes: the double sharp outside every head box), `F/look/vc-zoom/`, `F/look/final-zoom/p0016_side.png` (grupo A5 G5 F#5 at the print's gaps, chord under A5), `F/look/sym/debussy__full_works__p0390__l1__c1.png`
(the drawing is close; the broken triples come from interleaved staves and sign room), `F/look/final/p0363_lower.png` (sharp of A3 tucked under E4 as printed), `F/look/examples/` (the 4 examples).

## 8. Left, and truths I doubt
- Adorno columns (cause D): truths inconsistent; a decision of format 4.4 for the user. Voices side by side (cause B, overlap <= 0): no geometry separates them.
- Engine (`src`, not mine): octava start / end marks take room between columns (p0016); a run tighter than the engine draws is centred (isotonic), so a sign's room moves neighbours.
- `alteracion-moves-column` gval 16 -> 18: the grupo x rule moves two signed columns to their grupo member.
- Workers: 2 Sonnet 5.5 (rules + tests; tests + off proof).
