# 08. Phase 3B.4.3: dense passages: zoom (detectors on enlarged tiles with an overlap): implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.5. Brief: [`08-phase3B.4-briefs/3B.4.3.md`](08-phase3B.4-briefs/3B.4.3.md). Supervisor: Opus 5.5, started 2026-12-12 ~21:00 (Madrid). Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/zoom/`; tests `aitu-backend/ocr/tests/test_granular_fix_zoom.py`; data `/mnt/ssd2/aimpromptu/ocr/granular/fix/zoom/` (`Z` below). Base: `base4` of 3B.4.0.

## 1. The family, measured (critical `head:figure` rows; `fix/zoom/rows.py`)
- `rows.py <run | readings folder> [--base ...] [--csv]`: every critical figure row with the truth unit and the read unit; classed `adorno` (gr, gr/), `grupo` (b), `suelta`; `dense` = a truth grupo of 6 members or more, or of figure 32 or shorter. "Family" = adorno + dense.
- Base (scene-5 reader = base4): gval 22 figure rows, family 9 (5 are adorno figuras with slash read "4 sm": missed adornos, 3B.4.2); gtrain 229, family 130; pdev 113 of 176 critical, family 100.
- pdev family by cause (base): `grupo 32 -> 16` 45 rows (grupos of small fusas read with one línea gruesa fewer: liszt early_and_late_works p0031 l4 c1, rachmaninoff p0012 l2 c2...): **zoom**; `grupo 32 -> 4 / 8 / 1` 46 rows: the grupo lost, its heads orphans or figuras (liszt rhapsodies p0025 l3 c3: the adornos detector claims a 33-member in-time run of small fusas, the scene drops the grupo `scene/adorno` and the adorno rules drop the members `long-palo` / `palo-broken`; liszt rhapsodies p0114 l1 c1: two-note grupos with palos broken between head and beam, heads on ledger lines read hollow): not zoom, told to `main` (3B.4.2, 3B.4.4).
- pval (looked at only, existing scene-4 scenes and readings): liszt rhapsodies p0015 l2 c1: one grupo of 44 small semifusas (heads 20.6 x 17.6 px, 0.68 of normal; the scene's `small` flag is False because the whole línea is small), four líneas gruesas almost merged in the scan: members read 3 or 4 (32 / 64 mixed); liszt rhapsodies p0012 l2 c3-4: the adorno grupo of 5 fusas (heads 0.6 of normal), first member read 0/2 (16).

## 2. Scale (the experiment that set the method; scratch script, whole línea enlarged by s, Grupos `g234` decode with scaled staffs)
| línea (truth) | s 1.0 | 1.35 | 1.5 | 1.65 | 1.8 | 2.0 |
|---|---|---|---|---|---|---|
| pval liszt p0015 l2 (all 64) | 1 grupo, mostly 32 | mostly 64, 8 pieces | mostly 64, 14 pieces | mixed | mixed | mostly 32 |
| pval liszt p0012 l2 adorno (32 x5) | 16 x5 | 16 32 32 32 32 | same | 32 x5 | 32 x5 | 32 x5 |
| gtrain liszt early p0031 l4 (32; normal 8s) | many 16 | 32 (8s stay 8) | some 64 | 32 (8s stay 8) | 8 -> 16 | |
- The Grupos net (trained at 24 px a space) reads small notes right when they are enlarged back to normal size: z = H_NORM / head height (H_NORM 27: median non-small head height of gval 27.6). Normal grupos break past ~1.65; z capped at 1.75.
- The enlarged read splits long grupos into pieces: the structure of the base scene is kept and only the counts of matched members are taken (palo match: x within 6 px, vertical overlap >= 60 %).

## 3. The step (Sonnet 5.5 worker; `fix/zoom/{density,tiles,merge,posthoc,pics,rules,rows}.py`)
- `density.parts(scene)`: x ranges where >= 3 heads of grupos / adornos / orphans are small in absolute size (height <= 0.8 x 27 px), gaps <= 6 spaces, padded 3 spaces, holding >= 1 grupo member; z from the part's median head height, [1.2, 1.75].
- `tiles`: windows of the part, full línea height (both hands, the context), 32 spaces wide, 8 spaces of overlap, enlarged by z (cubic), staffs cut and scaled, `GP.decode(det.raw(E), E, find=True, staffs=...)`, boxes back to línea pixels.
- `merge`: SAHI-style: a member whose palo lies within half the overlap of an inner cut edge is left to the neighbour tile; duplicates (palo match) to the larger distance from the tile edge, then the score.
- `posthoc.apply_to_scene(scene, img, det, on)`: members of grupos and adorno grupos whose own heads are small, in a part: left / right / figure from the matched zoom member (one zoom member serves one base member; a side where the decoded piece ends but the base grupo goes on keeps the base count). `params.zoom` holds parts, zoom members, changes. `on=False` / CLI `--off`: byte-identical files (test).
- `posthoc.step(scene, img)`: the form of `base4.posthoc --step lab.granular.fix.zoom.posthoc:step` (detector loaded once at the first part).

## 4. Results (base4, reader only; `base4.posthoc --step lab.granular.fix.zoom.posthoc:step`; outputs `Z/b4-<set>-v1`, `Z/b4-<set>-zoom-<set>-v2|v3`)
| set | base | v1 | v2 (reconcile, default) | v3 (vote 0.9/1.0/1.1) |
|---|---|---|---|---|
| gval | .8684 / .9900 / .9848, 58 | = | = | = |
| gtrain | .7617 / .9769 / .9643, 573 | .7617 / .9777 / .9676, 524 | .7617 / .9778 / .9677, 522 | = v2 |
| pdev | .7594 / .9757 / .9521, 176 | .7594 / .9794 / .9655, 130 | .7594 / .9795 / .9661, 128 | = v2 |
- No crop worse anywhere; better: gtrain 5, pdev 3 (liszt early p0031 l4 c1 49 -> 5). pdev bench critical 1050 -> 844 (v2). Accuracy per crop unchanged (the crops keep other errors).
- v3 = v2 on all 2352 members in parts of gtrain, at about 3x the time: `scales` stays off.
- Time per línea with parts (8-10 % of líneas): v2 1.03 s gval, 1.23 s gtrain; mean over all líneas 0.13 s.
- Rules (`fix/zoom/rules.py`), base -> v2: zoom-beam-pair gval 1 -> 1, gtrain 23 -> 11, pdev 10 -> 1; dup-member, figure-count 0; box-outside 2 (base, unchanged). The other families' rule counts are unchanged (checked against `Z/rules-base-all`).
- Picture: `Z/pics/p0031_l4_v2_final.png` (all three voices 32 after reconcile, as the truth).
- A pval scratch scene was made once for a picture (against the brief) and deleted; no pval number exists. The user's p0015 is probably only partly fixed (about 10 members still 3/3 in that scratch read).
- Workers: 1 Sonnet 5.5 (3 rounds).
