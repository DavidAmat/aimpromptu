# 08. Phase 3B.4.1: pentagramas, and crops made wrong: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.3. Brief: `08-phase3B.4-briefs/3B.4.1.md`. Supervisor: Opus 5.5, 2026-12-12. Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/pentagramas/`, `fix/crops/`; tests `ocr/tests/test_granular_fix_pentagramas*.py`, `test_granular_fix_crops*.py`; data `/mnt/ssd2/aimpromptu/ocr/granular/fix/{pentagramas,crops}/` (`F` below).

## 1. The study (supervisor, before any code)
- Every pasajes crop was cut by `lab/samples.py add` -> `lab/prompts/images.py cmd_crop` -> `aitu_ocr.segment.crop(seg, linea, compases, margin=1.0)`: y = the Phase 1 segmenter's línea `ink` box
  + 1 staff space, x = the segmenter's compás boxes (bar lines) + 1 space. `box` y = `linea_box` y within 1 px on all 1534 rows of `dataset/samples/crops.jsonl` (1182 equal, 352 at 1 px): no crop was
  made or edited by hand. A top/bottom cut is the segmenter's línea box; a left/right cut, its bar lines.
- The segmenter already finds the extra pentagramas that the truths name: the count of scene staffs over the crop = the count of ctx names on gval 190/190 (11 crops with 3 staffs), gtrain 641/642
  (54 with 3-4), pval 242/243 (look only). The faults are elsewhere:
  1. **Footnote staffs** (segmenter README "Footnotes": by design in no línea, but their ink is inside the línea image): pval mozart sonatas p0218 l5 c1 (the user's mark): the footnote "a)" heads
     read as L notes B0, C1 ... (the reader's `.ann` in `full/pval/reader/`); the truth has `# footnote example "a)" ... not written`.
  2. **A staff cut by the línea's top edge**: pval liszt rhapsodies_ii p0057 l1: segmenter `seg-5` p0057 línea 1 has only the lower ossia (small, y 116.8-130 pt); the upper ossia (treble) at
     ~72-86 pt is missed, and the ink box stops 8 spaces above the first staff found (78.9 pt): the crop box (y from 74.1 pt) cuts it. Its truth names X=treble,small Y=bass,small, so the one small
     staff of the scene is named X (treble) though it is the bass ossia: every ossia note is wrong (32 critical).
  3. **A hand staff cut short and called `extra`** (orchestrator's message, from 3B.4.4 and 3B.4.5): pval beethoven sonatas_32 p0092 l2 (segmenter: `extra ossia` x 45.3-282.2 pt, the other hand
     `single`), gtrain beethoven sonatas_32 p0406 l7 (`extra third` x 47.8-194.8 pt). The segmenter loses the lines under dense beams of fusas (its README "Limits") and its width rule names the partial
     staff `extra`; every head right of the cut goes to the other staff. Count of normal-size staffs shorter than the widest of the línea by > 4 spaces on the base scenes: gval 1, gtrain 4, pdev 0,
     pval 1 (look only); of these only p0406 l7 (gtrain) and p0092 l2 (pval) are this fault.


## 2. What was built (2 Sonnet 5.5 workers)
- `fix/pentagramas/detect.py` `find_pentagramas(img)`, `find_all(img) -> (items, cut)`: five evenly spaced thin long lines, spacing 10-32 px, per 40 px block, tracked and extended,
  >= 12 spaces long; `cut` = 3-4 lines leaving the top/bottom edge. 0.19 s a línea (cores 18-19).
- `fix/pentagramas/staffs.py` (`ON = True`; off or nothing new = the same objects): `complete(img, staffs, meta)` adds a found staff no given one covers (role extra, kind
  ossia / footnote / third / unknown, slope within 0.012 of the given ones), and **extends a given staff** along the found lines (pieces at the same lines joined) when they pass its
  ends by > 2 spaces; a normal-size `extra` staff that then spans >= 90 % of the widest becomes a hand (upper / lower / single), `role_was` and `extended` in its meta. `staffs_from_scene`.
- `run.py --set X --scene` (scene run again on the GPU only for changed líneas, 3.5 s a línea; CPU 122 s), `measure.py`, `draw.py`, `rules.py` (`five-lines-pentagrama`, `staff-cut-short`).
- `fix/crops/{edges,flag,filter,page}.py`, `fix/crops/bad-crops.csv` (crop, split, what, edge, confidence, who, evidence, default_filter). `filter.bad_crops()` default: pentagrama-top/bottom,
  medium or high; `kinds="all"` every kind. Page `/mnt/ssd2/aimpromptu/ocr/granular/fix/crops/page/index.html` (not served: no `granular` entry on 8099; the orchestrator shows it in 3B.4.7).
- Tests: `test_granular_fix_pentagramas.py`, `_scene.py`, `test_granular_fix_crops.py`: 26 passed (CPU).

## 3. Numbers (base4.posthoc --scenes, reader only, against base4)
| set | changed líneas | accuracy | intra | notas | critical | better / worse |
|---|---|---|---|---|---|---|
| gval | 1 (mozart sonatas p0129 l6: footnote added) | 0.8684 = | 0.9900 = | 0.9848 = | 58 = | 0 / 0 |
| gtrain | 2 (p0406 l7 extended + role lower; liszt rhapsodies p0034 l3 staff 3 extended left) | 0.7617 -> 0.7632 | 0.9769 -> 0.9777 | 0.9643 -> 0.9693 | 573 -> 497 | 2 / 0 |
| pdev | 0 | = | = | = | 176 = | 0 / 0 |
- gtrain: beethoven sonatas_32 p0406 l7 c1 78 -> 3 critical (extra note -38, missing note -37); liszt rhapsodies p0034 l3 c1-2 1 -> 0.
- Rules, base -> new: five-lines-pentagrama gval 1 -> 0; staff-cut-short gtrain 2 -> 0; 3B.4.5's place-staff-cut-short gtrain 35 -> 0, place-text-vs-scene 4 -> 0; nothing else moved.
- pval (look only, no scene written): p0092 l2 staff 0 extended 58 -> full width, role upper (`F/pentagramas/pval-examples/beethoven__sonatas_32__p0092__l2.png`, checked by eye);
  mozart p0218 l5 footnote found (small, x 240-1259); liszt p0057 l1 top ossia = `cut` (4 lines inside), not given to the scene.

## 4. Bad crops (`fix/crops/bad-crops.csv`, 41 rows, 36 crops of 1534)
- Default filter (3): liszt rhapsodies_ii p0057 l1 c1 and c1-2 (val, high), liszt rhapsodies p0116 l1 c2 (dev, medium). All 3 checked by eye: real cuts. Who: segmenter línea ink box (seg-5), cut
  by the crop tool. None of the 3 is in gval, gtrain or the 133 crops of `crops_of("pdev")` (p0116 l1 c2 is in the dev split but not in that set): the filter changes no base number.
- To decide (38): grupo-cruza-barra 20 (beams across a printed bar line: a musical case), grupo-vecino 7, footnote-cortado 3, pentagrama-top low 2 (one line), grupo-top/bottom 3 (2 real
  cuts, 1 stem tip), cabeza 3 (~1 of 3 real). By split (all rows): train 29, val 9, dev 2, test 1. Unflagged: 27 random crops looked at, no missed cut.
- 0 grupos cut by a false bar line (`grupo-cortado`).
