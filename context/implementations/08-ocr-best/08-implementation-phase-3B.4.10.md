# 08. Phase 3B.4.10: smaller cases (fused seconds, alteraciones of ornament signs, spacing of the last notes): implementation notes

Plan: `08-plan-phase-3B.md` section 7.10 (hard rules 10, 11). Brief: `08-phase3B.4-briefs/3B.4.10.md`. Supervisor: Opus 5.5, 2026-12-13. Only AI agents read this file.
Data: `F = /mnt/ssd2/aimpromptu/ocr/granular/fix/small/`. Base: scene-6 reader only (`/mnt/ssd2/aimpromptu/ocr/granular/scene6/<set>/`): gval 43, gtrain 322, pdev 75 critical.
Workers: 4 Sonnet 5.5 (spacing, ornament, heads, reader head-column), at most 2 at a time.

## 0. Tool: measure a step against scene-6
`lab/granular/fix/heads/run6.py` (`python -m lab.granular.fix.heads.run6 --set X --step mod:fn --name N [--rules] [--set-flag mod:ATTR=v]`): scene-6 scenes -> step -> reader -> measure against `scene6/<set>/reader`, crops better / worse, rules (all families). Output `F/trials/<set>/<name>/`.
Identity step = scene-6's readings byte for byte (checked: `diff -rq F/trials/gval/identity/reader scene6/gval/reader` empty).

## 1. Causes (looked at: `F/look/`)
- **Fused seconds** (rachmaninoff sonatas p0107 l3 c3): both heads of the second HAVE boxes (h75, h76 of línea `..._l3`); the fault is the place. `Ink.place` gives h75 the float 9.04, but the ledger chain found no line beside h75, so the
  `LOCAL` step (`det/figuras/ink.local_place`) looked in strips beside the head, one of which lands in the neighbour h76 with its ledger line, and returned 10. Two heads at place 10 in one unit -> the reader writes C4 once: B3 and its sharp lost.
  gval/pdev rachmaninoff pc3 p0008 l5 c4: the displaced head of a small grace second (h132) at place 0 instead of -1.
  Missed chord heads on scene-6 readings (critical `head:missing` in a truth unit of 2+ heads; `F/look/seconds.txt`): gval 6 (2 seconds), pdev 8 (1 second), gtrain 22 (0 seconds). The rest: no box at all (heavy print mozart pc3 p0005 l5 c4: 4 stacked
  hollow heads as 3 boxes and a chord with no box), worn print (liszt p0114 l1 c1), misaligned columns. No head box in scene-6 is taller than 1.54 spaces: no "two heads in one box" left to split.
- **Alteraciones of ornament signs** (beethoven piano_compositions_ii p0046 l5 c2): turns and arpegios have no detector; the reader's `signs()` gives a sign to a head of its height up to 4 spaces to its right. A small becuadro under a turn
  went to D6 2.8 spaces away. Critical sign rows on scene-6: gval 7, pdev 16, gtrain 54 (`F/look/signs.jsonl`); of the family: the turn cases (p0046, chopin piano_concerto_1 p0025 l5 c3, chopin polonaises p0124), "(b) tr" with the flat inside the
  trino box (mozart klavierstucke p0028 l5 c4), a piece of an arpegio wave read as a sharp (beethoven sonatas_32 p0356 l8 c6), a natural beside a `trzz` (chopin waltzes p0067). Not this family: debussy p0236 (an adorno's sharp), beethoven p0361 (an armadura read as alteraciones).
- **Spacing of the last notes** (chopin sonatas p0072 l3 c2): a clef change of L printed at the same x as the last column (heads only in U): the engine draws the clef as a frame before that column and pushes the column and the line end right by ~2 spaces.
  The engine places a clef before the next chord of its own hand; only a "tail" clef (no later chord of its hand) lands on the frame it falls on, so moving it in the text matters only there. Overlap cases: gval 5, pdev 6, gtrain 22 (24 clefs).

## 2. What changed (all off by default or post hoc)
- `lab/granular/fix/heads/step.py` (post hoc, `SAME_PLACE`, `SECOND_OFF` switches; worker 3): pairs of heads of one unit (grupo member, figura, adorno member) in one pentagrama, 0.5-1.8 spaces apart in x with the palo between them, 0.7-1.35 half-spaces apart in y
  (4 400 such pairs in scene-6: places differ by 1 in 99.9 %); when their places are equal (`SAME_PLACE`) or two apart (`SECOND_OFF`), one head moves one step to the cheaper pair by each head's float place without the LOCAL step (`Ink.place(...)[4]`);
  ties under 0.15 and a place already held in the unit are left. The head's alteración follows. `split` not done (nothing to split, see 1). `fix/heads/draw.py` before / after viewer.
- `lab/granular/fix/ornament/step.py` (post hoc, `ON`, `Cfg`; worker 2): (A) an alteración inside a wide trino box (>= 2.8 spaces; "tr" alone is 1.4-2.7) or directly over / under a trino (overlap >= half its width, gap <= 1 space, no head within 1.5 spaces) becomes the trino's `alteracion`
  (a weak one, score < 0.6, or a duplicate is dropped); (B) an ink blob 0.9-2.6 x 0.3-1.6 spaces (fill >= 0.2) directly over / under it (gap <= 0.8), not a head, palo, beam or sign, and no head within 1.5 spaces at its height (p95 of the gap of
  8 900 alteraciones to their head: 1.4) and no other alteración between: dropped (`why: ornament-sign`); (C) a thin sign (<= 0.65 space) in a column of thin fragments spanning >= 5 spaces and >= 2 beyond its box: dropped (`why: arpegio`). Moves in `params.ornament`.
- `lab/granular/fix/heads/chain.py`: heads -> ornament in one step (the run measured below).
- `aitu_ocr/drawing.py` `CLEF_PLACE = False`, `CLEF_SHARE = 0.0`, `clefs_placed(anns, layout)`, `draw(..., clef_place=None)` (worker 1): with a layout and the switch on, a clef mark goes after every following column with no unit of its pentagrama whose left edge is left of the clef's
  right edge (any x overlap); it never crosses a column with a unit of its pentagrama, a mark or a column without printed x; the opposite move is implemented (0 cases). `fix/spacing/layout.py`: new key `clefs` [{line, staff, x0, x1}] (other keys unchanged);
  `measure.py --clef-place --clef-share`, `rules.py` honour it; `fix/spacing/clefs.py` (counts, on/off per crop); `pictures.py --clef`. `diff_drawing.py` (not mine) does not use the switch. To promote: `drawing.CLEF_PLACE = True` (or `clef_place=True` in `full/g4.py`).
- `lab/granular/reader/read.py` `ADORNO_OWN_COLUMN = False`, `ADORNO_OWN_FIGURE = 16` (worker 4, the orchestrator's head-column request): **not recommended, leave off** (section 5).

## 3. Numbers (reader only, against scene-6; `F/trials/<set>/<name>/measure.md`)
| set | step | accuracy / intra / notas | critical | crops better / worse |
|---|---|---|---|---|
| gval | scene-6 | 0.8842 / 0.9917 / 0.9891 | 43 | |
| gval | heads alone (`h1`) | 0.8895 / 0.9920 / 0.9901 | 40 | 2 / 0 |
| gval | ornament alone (`ornament4`) | unchanged | 43 | 0 / 0 |
| gval | **heads + ornament (`small`)** | 0.8895 / 0.9920 / 0.9901 | **40** | 2 / 0 |
| pdev | scene-6 | 0.7820 / 0.9868 / 0.9807 (bench 485) | 75 | |
| pdev | heads alone | 0.7820 / 0.9870 / 0.9810 | 74 | 1 / 0 |
| pdev | ornament alone | 0.7970 / 0.9881 / 0.9813 (bench 477) | 73 | 2 / 0 |
| pdev | **heads + ornament** | 0.7970 / 0.9883 / 0.9816 (bench 469) | **72** | 3 / 0 |
| gtrain | scene-6 | 0.7913 / 0.9838 / 0.9809 | 322 | |
| gtrain | heads alone | unchanged | 322 | 0 / 0 |
| gtrain | ornament alone | 0.7960 / 0.9844 / 0.9812 | 318 | 4 / 0 |
| gtrain | **heads + ornament** | 0.7960 / 0.9844 / 0.9812 | **318** | 4 / 0 |

- Missed chord heads (heads step): gval 6 -> 4 (seconds 2 -> 0), pdev 8 -> 7 (1 -> 0), gtrain 22 -> 22. Heads changed: gval 2 (h75 10 -> 9, h132 0 -> -1), pdev 1, gtrain 3 líneas (debussy p0049 l2, p0201 l2, rachmaninoff sonatas p0025 l2; not in gtrain crops); all looked at, 0 false.
- Ornament moves: gval 0, pdev 3, gtrain 11 (all looked at by the worker; 0 false in the final version; a first version took a piece of a "t" of `tr#`, fixed). Sign rows pdev 16 -> 14, gtrain 54 -> 50.
- Time a línea (60 gval líneas, CPU): heads 0.1 ms, ornament 7.2 ms.
- Spacing (position error, staff spaces, mean of crop means, layout, `F/spacing/measure/`): gval 0.0824 -> 0.0797 (2 better / 0 worse, 2 crops changed), pdev 0.2290 -> 0.2261 (2 / 0, 3), gtrain 0.1329 -> 0.1310 (6 / 0, 8). Overlaps 0 -> 0;
  with puntillos and flags 36 / 16 / 146 unchanged. The drawn clef moves 2-4 spaces from its print (it sits at the line end).

## 4. Proof
- Switches off: heads and ornament steps return the input unchanged (tests); `CLEF_PLACE` off: the 148 golden SVGs of 3B.4.6 equal `fix/spacing/golden/after3/hashes.json` (`F/spacing/golden/after-clef/`) and the layout SVGs of 50 gval + 50 pdev readings equal before / after
  (`F/spacing/golden/layout-before.json`, `layout-final.json`); `ADORNO_OWN_COLUMN` off: `.ann` and `.boxes.json` equal scene-6 on gval, gtrain, pdev.
- Tests (CPU): `ocr/tests/test_granular_fix_small_{spacing,ornament,heads,reader}.py` (10 + 21 + 8 + 7) with `test_drawing_draw.py`, `test_granular_fix_spacing.py`, `test_granular_reader_read.py`: 161 passed (supervisor's run). Workers also ran `test_drawing*`, `test_diff_drawing*`, `test_granular_fix_spacing*` (83 passed) and `test_granular_reader_*`.

## 5. Rules (`fix/heads/rules.py`, `fix/ornament/rules.py`; `fix/spacing/rules.py` with the switch)
| rule | gval scene-6 -> small | pdev | gtrain |
|---|---|---|---|
| heads/second-one-place (rule 10) | 1 -> 0 | 0 -> 0 | 0 -> 0 |
| heads/second-wrong-step | 1 -> 0 | 1 -> 0 | 0 -> 0 |
| heads/head-box-two-heads | 0 -> 0 | 0 -> 0 | 0 -> 0 |
| ornament/alteracion-of-ornament (rule 11) | 0 -> 0 | 2 -> 0 | 4 -> 0 |
| spacing/rendering-position (clef switch) | 5 -> 5 | 9 -> 6 | 30 -> 25 |
Every other family's rule is unchanged by `small` on all three sets (the run6 table shows 0 on the left for rules scene-6's run did not know: `subgrupos/subgrupo-own-beams` gval 2, gtrain 8 and `adornos/adorno-gancho` gtrain 2 are the same on scene-6, `F/rules-s6/`).

## 6. The orchestrator's head-column request (reader, worker 4)
The "head-column" adorno rows are not critical in `aitu_ocr.metrics` (compare pairs them as a column shift, minor); only `fix/adornos/zoomfam.py` counts them critical (`h.read is None`). 40 adorno / other-part pairs: 17 own-column rows (8 units) vs 23 shared (26 units);
geometry and onsets do not separate them; the best feature (the other note's figure) errs 8 / 40, the best pair of thresholds 5 / 40: the truths are inconsistent. Switch on (`ADORNO_OWN_FIGURE` 16): critical unchanged on all sets; zoomfam head-column gval 3 -> 0,
gtrain 6 -> 5, pdev 1 -> 1; any-difference crops gtrain 4 better / 4 worse, pdev 1 / 1. Left off; it may be removed.

## 7. Pictures
- Fused seconds: `F/heads/pics/h1/gval/rachmaninoff__sonatas__p0107__l3.h75.png` (before / after; the supervisor looked: the left head of the second now 9 = B3, the reading line is the truth's), `.../rachmaninoff__piano_concerto_no3__p0008__l5.h132.png`, `F/heads/pics/h1/gtrain/rachmaninoff__sonatas__p0025__l2.h86.png`.
- Ornament: `F/ornament/pics/p0046-turn-natural.png` (`nD6` -> `D6`), `p0356-arpegio-sharp.png`, `chopin-p0025-turn-sharp.png`, `mozart-p0028-flat-tr.png` (`bG5 tr` -> `G5 trb`; the supervisor looked).
- Spacing: `F/spacing/pictures/g5/chopin__archive__sonatas__p0072__l3__c2.png` (original / without / with the switch; the supervisor looked: the last four right-hand columns under the original), `pdev/chopin__archive__variations__p0016__l3__c2.png`, `gtrain/mozart__sonatas__p0106__l1__c4.png`.

## 8. Left
- Chord heads with no box (heavy or worn prints: mozart pc3 p0005, liszt p0114): a detector fault, not a split; a rule for head-sized ink without a box beside a chord found mostly accents and ornaments (dropped).
- A turn whose ink touches its alteración (one component) is not handled; few cases (14 moves in 3 sets), thresholds set on them.
- `diff_drawing.py` does not use `CLEF_PLACE`.
