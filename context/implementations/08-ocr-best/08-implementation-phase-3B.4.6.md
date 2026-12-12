# 08. Phase 3B.4.6: the spacing of the rendering (the original's horizontal proportions kept in the drawing): implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.8 (rule 7 of 7.1). Brief: `08-phase3B.4-briefs/3B.4.6.md`. Supervisor: Opus 5.5, 2026-12-12. Workers: 3 Sonnet 5.5
(measure + rules + tests; G4 page; OCR check). Only AI agents read this file. Data: `F = /mnt/ssd2/aimpromptu/ocr/granular/fix/spacing/`.

## 1. Causes (looked at: `F/look/`, `F/pictures/`)
- The engine (`src/aitu_backend/sheet/engrave/frames.py`, printed sheets) spaces each column by what is printed in it (`_printed_room`, `_printed_gaps`), never by the print's x:
  today's drawing differs from the original by **1.08 staff spaces a head on gval** (mean of crop means; median crop 0.75; 38 % of crops within 0.5), **1.68 on pdev** (median 1.12;
  25 %), 1.42 on gtrain; on the truths the same (truth-gval 1.09, truth-gtrain 1.42): a right reading is drawn as far off. Spans: today's median span ratio drawn / print 0.958 gval,
  0.878 pdev (compressed and spread passages alike: liszt rhapsodies_ii p0084 l1 c3-5 drawn at half the width, error 8.3).
- Notas de adorno: drawn at fixed steps right against their note (`layout._grace_positions`), wherever the print has them: gval 1.43, pdev 2.38 a head (26 / 23 crops with adornos).
  The user's p0012 l2 c3 (gap between the last adorno and the negra lost) and p0023 l3 c5 (adorno grupos of both hands) are this.
- Bar lines: drawn against the next column (`col.x - col.left - BAR_PAD`), not where printed.
- Dense runs: the engine's least gap is horizontal (`need = rights + left ink of the next column` at any height): a scale with alteraciones, where the print tucks each sign
  under the head before it, is drawn wider (pdev chopin etudes p0095 l5 c1, gval mozart concerto9 p0006 l4 c1).
- Not spacing (other families, listed): small notes read as normal size (`sm` missing: mozart p0006, liszt rhapsodies p0114 l1 c1: drawn 1.2x wider because the heads are
  bigger); a column split in two lines by the reader (chopin sonatas p0072 l5 c5: the only `rendering-order` violation); key change not read (liszt p0012 l2 c3).

## 2. What changed (all off by default)
- **Engine** (`src/aitu_backend/sheet/engrave/`, three writes, each after `docker logs` showed only health calls; each reload clean, container healthy):
  - `frames.Options.place` {column frame: x}, `grace_place` {(grace frame, staff): x}, `bar_place` {bar frame: x}, `place_need` {column frame: least gap}; `_placed_gaps` (the columns
    fitted to the print's x with the least gaps kept: `layout.fit_places`, weighted isotonic regression (pool adjacent violators) of target minus running sum of least gaps: a run
    printed tighter than it can be drawn is centred on its own middle, the user's "middle of the grupo"); bar lines moved left to their printed x (`bar_shift`, never into the
    column before); the line end at the printed closing bar; `_grace_targets` + `layout._placed_graces` / `grace_extra` (each grace slot at its printed x relative to its note,
    never nearer the note than today, steps at least today's; the room it adds goes into the chord's `left`); `Chord.grace_target`.
  - Proof: 148 SVGs (50 truths, 50 gval readings, 48 diff drawings) byte for byte equal before / after every edit (`F/golden/{before,after,after2}/hashes.json`, `F/golden/make.py`);
    engine + drawing + second-pass tests 624 passed before and after (663 with the new tests, final run).
- **`ocr/aitu_ocr/drawing.py`**: `draw(..., layout=)`, `render(..., places=)`, `places_of` (layout -> engine targets: a column's x = median centre of its non-adorno heads less half
  a head; adorno slot per pentagrama; bar marks; several crops: offsets `CROP_GAP`), `Places` (3-tuple + `.need`), `head_xs`, `PLACE_CLEARANCE = 0.05` (the engine's 0.3 only when
  placing: gval mean 0.165 -> 0.096, no new overlap), `tucked_needs` (draw, find the ink that overlaps with `overlaps(more=True)` + signs within `TUCK_WHITE` 0.05, open that
  gap by `TUCK_STEP` 0.15, at most 16 rounds; start from the printed gap, floor 0.5: gval 0.096 -> 0.083, pdev 0.262 -> 0.228), `overlaps(more=True)` (puntillos and flags),
  `_one_line_width` (worker: the line breaker broke a placed line that fits). `ocr/aitu_ocr/diff_drawing.py`: `draw/diff(..., layout=)`.
- **`lab/granular/fix/spacing/`**: `layout.py` (`<crop>.layout.json` from `.ann` + `.boxes.json` [+ scene]: columns, adornos per pentagrama, bars, grupos, adornos, silencios),
  `measure.py` (today vs layout per crop, overlaps, subsets), `rules.py`, `ocrcheck.py` (the user's idea: our head detector on our own rendering), `pictures.py` (original / hoy / nuevo).
- **`lab/granular/full/g4.py`**: `--layout`, `--original-above` (original above the drawing, one scale, first columns aligned).
- How to run: `draw(ann_text, layout=lab.granular.fix.spacing.layout.load(path))`; G4: `python -m lab.granular.full.g4 ... --layout --original-above`.

## 3. Numbers (staff spaces; mean of crop means / median / crops with mean <= 0.5 / crops with max <= 1; `F/measure/<set>/summary.md`; reader measure unchanged: rendering only)
| set | today | layout (final: clearance 0.05 + tucking) |
|---|---|---|
| gval (190) | 1.078 / 0.751 / 38.4 % / 34.2 % | **0.083 / 0.036 / 97.9 % / 92.1 %** |
| pdev (133) | 1.680 / 1.121 / 24.8 % / 18.0 % | **0.228 / 0.042 / 95.5 % / 85.7 %** |
| pdev seen 108 / unseen 25 | 1.756 / 1.351 | 0.249 / 0.140 |
| gtrain (637 drawn) | 1.416 / 0.929 / 26.2 % / 19.6 % | 0.134 / 0.042 / 96.4 % / 90.1 % |
| truth-gval (189) | 1.088 / 0.730 / 38.1 % / 34.4 % | 0.081 / 0.037 / 97.9 % / 93.1 % |
| truth-gtrain (636) | 1.417 / 0.939 / 25.8 % / 19.7 % | 0.142 / 0.040 / 95.8 % / 90.4 % |
- Notas de adorno: gval 1.425 -> 0.329, pdev 2.377 -> 0.542, gtrain 1.886 -> 0.329. Crops better / worse (> 0.05 of mean): gval 172 / 1 (debussy p0103 l5 c2, adornos), pdev 127 / 0,
  gtrain 616 / 0, truth-gval 170 / 1, truth-gtrain 613 / 0. Span ratio median 0.998-0.999. Drawing time ~0.01-0.02 s a crop (tucking included).
- Overlaps (`overlaps`, the engine's own kinds): 0 today, 0 layout on gval and pdev; gtrain 0 -> 1, truth-gtrain 0 -> 1 (rachmaninoff concerto3 p0021 l5 c1). With puntillos and
  flags: gval 37 -> 37, pdev 19 -> 19, gtrain 152 -> 153 (pre-existing in the engine).
- **OCR check** (`F/ocrcheck/`; Grupos net g2+g3+g4 heads on the rendering PNG at 24 px a space, CPU 1.8-2.6 s a crop; run before tucking): engine x vs detected x 0.015 mean, 0.068 max
  (the engine's x is what an OCR sees); detected vs original: gval 1.077 -> 0.097, pdev 1.680 -> 0.264 (= the engine measure at that time); 1 head of 3405 not found on pdev.

## 4. Rule checks (`fix/spacing/rules.py`, runner `lab.granular.rules.run --families spacing`, `F/rules/<set>/`)
- `rendering-order` (rule 7: a column drawn out of the print's x order): 0 / 1 / 1 (gval / pdev / gtrain; the one is the reader's column split above).
- `rendering-position` (rule 7: mean > `LIMIT_MEAN` 0.5 or max > `LIMIT_MAX` 2.0 staff spaces with the layout; limits from the base: 97.9 % of truth-gval crops within 0.5):
  today's drawing fails it on at least 62 % of gval crops (mean > 0.5); with the layout 6 / 11 / 31 (dense runs of small notes read normal size, polyphony).
- `rendering-puntillo-over-head` (rule 4, the drawing part): 1 / 0 / 3 (liszt dances_i p0006 l4 c1: the dot of a dotted F#4 on the E4 of a second voice; engine, today too).

## 5. Pictures
- G4 pages (original above, new drawing below, same scale): http://192.168.0.112:8104/spacing-gval/ and http://192.168.0.112:8104/spacing-pdev/ (`/mnt/ssd2/aimpromptu/ocr/runs/spacing-*/g4/`).
- Original / hoy / nuevo: `F/pictures/pval-user/liszt__rhapsodies__p0023__l3__c5.png`, `...p0012__l2__c3-4.png` (the user's crops, drawn from the existing pval readings only),
  `F/pictures/gval/liszt__rhapsodies_ii__p0084__l1__c3-5.png`, `mozart__sonatas__p0075__l5__c1.png`, `beethoven__piano_compositions_ii__p0285__l6__c4.png`,
  `F/pictures/pdev/chopin__archive__etudes__p0095__l5__c1.png`.

## 6. Left / known
- The engine raises `StopIteration` in `frames._chords` (`next(f for f in order if f > g)`) on the truth reading of chopin piano_concerto_1 p0043 l4 c3 (adornos, then `nD6:2`): today too;
  not fixed (default path).
- Glyph widths: a run still drawn wider where the engine's heads are normal and the print's are small (`sm`), and accidentals wider than the print's.
- Clef changes are not placed at their printed x (drawn before the next column of their hand).
- Not promoted: the G5 page should use `--layout --original-above`; the layout is built from `boxes.json` at draw time (no file needed); `layout.py` CLI writes the files.
