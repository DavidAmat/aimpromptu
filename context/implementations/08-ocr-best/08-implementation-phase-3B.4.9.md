# 08. Phase 3B.4.9: notas de adorno with zoom: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.10. Brief: [`08-phase3B.4-briefs/3B.4.9.md`](08-phase3B.4-briefs/3B.4.9.md). Supervisor: Opus 5.5, 2026-12-13 ~00:40-02:00 (Madrid). Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/adornos/` (`zoom.py` the step, `zrun.py` the runner against scene-6, `zoomfam.py` the family counter, `rules.py` + rule `adorno-gancho`), `det/adornos/predict.py`
(`build(..., force_small=None)`, `Detector.detect(..., force_small=None)`: None = the old code path). Tests: `ocr/tests/test_granular_fix_adornozoom.py` (22), `test_granular_fix_adornozoom_run.py`.
Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/adornozoom/` (`Z`). Base: scene-6 reader (`/mnt/ssd2/aimpromptu/ocr/granular/scene6/<set>/`). Workers: 2 Sonnet 5.5 (W1 the step + tests, W2 runner + rule + tests).

## 1. The family, measured (`zoomfam.py`, critical rows whose truth or read head is an adorno; scene-6 reader)
- Note first: `aitu_ocr.metrics.compare` makes the figure of two adornos minor ("adorno-figure"); a figure row is critical only when the adorno is read as a normal or `sm` note. So the critical family is small.
- scene-6: gval 9 rows (6 crops), gtrain 19 (15), pdev 8 (6) of 43 / 322 / 75. By cause (`Z/fam-scene6-<set>.json`):
  - `head-column` 3 / 6 / 1: the head is read, but written in the column of a normal note of the other pentagrama printed at the same x (mozart sonatas p0075 l5 c1: G5 x 346.7-365.3, L chord x 340.6-374.6). Reader (3B.4.10's folder): told to `main`; truths also share such columns (30 of 500 adorno columns), so it needs a measure.
  - `not-adorno` 2 / 3 / 3: a printed adorno not made an adorno: chopin variations p0010 l3 c2 (h30 orphan: the detector's size test 0.8-0.9 of normal and psmall low, so not "small"), chopin sonatas p0072 l5 c5 (two small 16ths: one head a normal figura 4, the other an adorno figura 8; the 1.35 read sees no grupo), liszt rhapsodies p0114 l1 c1 and rhapsodies_ii p0012 l5 c1 (orphans "net-small"), debussy p0103 l5 c2 (a run of 12 read `sm` in time: not zoom).
  - `head-place` 1 / 3 / 1 + `head-extra` 1 / 3 / 1 (the same heads a step off), `sign` 1 / 3 / 1, `head-missing` 1 / 1 / 1 (liszt rhapsodies_ii p0014 l6 c9: the C4 of the grace chord on a ledger line, no network finds it; debussy p0236: no seed at all).
  - minor `adorno-figure` (hard rule 9 and the drawing): 0 / 11 / 1 (mozart pc9 p0008 l5 8 -> should be 16, schumman pw4 p0163 l6 4 -> 8, liszt p0079 l3 32 read 16...).

## 2. What the zoom does (the diagnostic `Z/zdiag2.py`: the adornos detector on a tile around the small heads, scales 1.35 / 1.7 / 2.0 / 2.3)
- On a tile (not the whole línea) the read already differs: mozart pc9 p0008 grupo 16,16 at every scale (línea read 8,8). p0072: only 2.0 gives the grupo of two 16ths. liszt p0114 / p0012: nothing at 1.35, adorno 8 with slash at 1.7. p0010: only with `force_small` (the scene's small heads given to the detector) -> adorno 8 with slash at every scale.
- Higher scales also add noise (spurious grupos at 2.0-2.3, `in_time` flags flip). So: three reads (1.35, 1.7, 2.0), one chosen per part by how many seeds its adornos hold (ties 1.7, 2.0, 1.35), conservative rules to apply it.

## 3. The step `lab.granular.fix.adornos.zoom:step` (module doc has the whole method; `CFG` keys are switches)
- Seeds = small or adorno heads; parts by x (gap 3 spaces), tile = part +- 4 spaces, full height; the detector with `scale` = 1.35 / 1.7 / 2.0 and `force_small`; zoom heads matched to scene heads (7 px).
- Changes: `figure` (an adorno with the same heads and members gets the new figure, ganchos, left / right; slash for a figura), `merge` (2+ units -> one adorno grupo), `convert` (an orphan or a small figura -> adorno figura), `fill` (ink, below), `place` (off).
- Guards added by the supervisor after looking at the v1 changes (each with the case that set it): `convert_up` (gval schumman pw2 p0149 l1 h7, a small cue note with a palo down; truths: 3 of 158 adorno figuras have a palo down); `cue_sp` 5 spaces (gval schumman pw2 p0138 l5 "Tutti": small in-time corcheas made adornos); `figure_votes` 2 and `figure_up_only` (gtrain liszt p0079 l3 64 -> 32; gval mozart sonatas p0066 l7 and debussy p0103 l5 32 -> 16 on merged beam blobs: the zoom only adds what 1x misses); `gancho_native` 1.35 (gtrain schubert sonatas p0190 l4, impromptus p0046 l1: at 1.7 / 2.0 the tip network reads one gancho's loop as two, 8 -> 16).
- `fill` (a different method, since no network finds the head): an adorno member with 2+ heads, a free place 2+ places from its heads, a filled ellipse of the chord's head size on its column, ink >= 0.85 -> new small head. Probe on all scene-6 scenes (`Z/fillprobe.py`): liszt p0014 C4 0.91; every other candidate is next to a head or < 0.85 (best 0.76, a staff line crossed by a palo, gtrain debussy p0212 l3); with the rule: 1 fill on gval, 0 on gtrain, 0 on pdev.
- Run: `cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m lab.granular.fix.adornos.zrun --set gval|gtrain|pdev --name N --step lab.granular.fix.adornos.zoom:step --rules` (GPU, 4 GB cap; `ADORNOZOOM_DEVICE=cpu` works; `ADORNOZOOM_CFG='{"place": true}'` for a variant). In the chain: after scene-6's parity (it reads the scene-6 scene).

## 4. Numbers (final = v6, `Z/trials/<set>/v6/measure.md`; reader only; against scene-6; 0 crops worse everywhere)
| set | scene-6 acc / intra / notas, critical | v6 acc / intra / notas, critical | crops better / worse | family critical (minor adorno-figure) | s a línea |
|---|---|---|---|---|---|
| gval | 0.8842 / 0.9917 / 0.9891, 43 | 0.8895 / 0.9922 / 0.9897, 41 | 2 / 0 | 9 -> 7 (0 -> 0) | 0.74 |
| gtrain | 0.7913 / 0.9838 / 0.9809, 322 | 0.7928 / 0.9839 / 0.9810, 319 | 3 / 0 | 19 -> 15 (11 -> 3) | 0.62 |
| pdev | 0.7820 / 0.9868 / 0.9807, 75 | 0.7895 / 0.9876 / 0.9813, 73 | 2 / 0 | 8 -> 6 (1 -> 0) | 1.14 |
- pdev bench (554 samples): 0.7112 / 0.9824 / 0.9745, 485 -> 0.7274 / 0.9840 / 0.9756, 467; unseen pages unchanged (70).
- Changes of v6 (parts): gval 106 parts, convert 4, fill 1, figure 1; pdev 77, convert 3, merge 2, figure 1; gtrain 280, figure 8, convert 2, merge 2. Skips: member-without-head 15 / 5 / 15, cue-context 3 / 5 / 7, grupo-head 1 / 3 / 6.
- Minor rows added on gtrain (rowdiff `Z/rowdiff.py`): 5 (chopin pc1 p0027 l4 c1 column / grupo 3, mozart sonatas p0111 l2 c1 slash 1); removed 24.
- Time: three reads of the adornos detector per part on the GPU (0.15-0.3 s each); the step costs about 3 to 5 times the whole scene-6 chain (133-316 ms a línea). Two scales would cut a third; not measured.
- Earlier trials (same runner): v1 (no guards): gval 42, pdev 73, 0 worse, but 8 converts on gval of which the schumman cue notes are wrong (outside crops); v2 (cue + palo up) gtrain 319; v4 (+ figure votes + fill) gval 41, pdev 73; v5 (+ up only) gtrain 319, adorno-figure 11 -> 5; v6 (+ gancho native) adorno-figure 11 -> 3.

## 5. Rule checks
- v6 runs every family's rules on the new readings (`Z/trials/<set>/v6/rules/`): no count changes against scene-6 on gval and pdev; gtrain `rendering-position` 30 -> 31 (schumman pw4 p0163 l6 c4: the adorno now a corchea as the truth, drawn wider by the engine; a drawing limit, not a reading fault). `adorno-gancho` gval 0, gtrain 2 -> 1 (left: mozart sonatas p0247 l2 c3, the zoom reads 4 at every scale), pdev 0.
- New `adorno-gancho` (hard rule 9; `fix/adornos/rules.py`): a reading unit `gr` / `gr/`, no grupo, with a stem and figure <= 4 (truths: 1 of 527 adorno units is a negra). scene-6: gval 0, gtrain 2 (mozart sonatas p0247 l2 c3, schumman pw4 p0163 l6 c4), pdev 0 (`Z/rules/scene6-<set>/`).

## 6. The user's G5 crops now (reader, v6)
- gval chopin variations p0010 l3 c2: `A4:8 up gr/` (scene-6 `A4:4 sm`; truth `A4:8 up gr/`): the orphan converted, gancho and slash read at every scale. Picture `Z/pics/examples/2-...png`.
- gval liszt rhapsodies_ii p0014 l6 c9: `A3,C4,F4,A4:8 up gr/` = the truth (scene-6 missed the C4 on a ledger line; `fill`, ink 0.89). The gancho was already read in scene-6. `Z/pics/examples/3-...png`.
- pdev / gtrain chopin sonatas p0072 l5 c5: `L: xG1:16 up b1 gr`, `L: A1:16 up b1 gr` = the truth (scene-6 `xG1:4 up sm`, `A1:8 up gr/`): merged into one adorno grupo with two líneas gruesas, read at 2.0. `Z/pics/examples/1-...png` (also `Z/pics/p0072-w1.png`).
- Also: pdev liszt rhapsodies p0114 l1 c1 `E5:8 up gr/` (was `4 sm`) `Z/pics/examples/4-...png`; gtrain liszt rhapsodies_ii p0012 l5 c1 `B5:8 gr/` (was `4 sm`; its sharp still missing); rachmaninoff pc3 p0008 l5 two grace chords made adornos (outside the measured crop; looked at, right).

## 7. Proof
- Tests: `test_granular_fix_adornozoom.py` 22 pass, `test_granular_fix_adornozoom_run.py` pass, `test_granular_det_adornos.py` pass (CPU).
- Switch off: the step with `on=False` (`zoom:step_off`) through the runner on gval -> 380 of 380 reading files byte for byte scene-6's, every delta 0 (`Z/trials/gval/off/measure.md`). The identity runner on gval: 380 of 380 files equal.
- `force_small=None` (default) takes the old code path of `det/adornos/predict.py` (one added `if force_small and ...`).

## 8. Left, assumed, failed
- Left: `head-column` (reader, told to `main`), `sign` rows of adornos (3 / 3 / 1 rows: the small sign's head), debussy p0103 l5 c2 (a run of 12 small notes read `sm` in time; the zoom's beam counts there are not trusted: merged blobs), debussy p0236 l5 c1 (#D6 never seen), mozart sonatas p0247 C5 4 gr/ (one gancho the tip network misses at every scale).
- Assumed: `cue_sp` 5 spaces and the other guards are set from single cases each (named in section 3); the fill threshold from one positive case and the probe of all scene-6 scenes.
- `place` switch (v7, `ADORNOZOOM_CFG='{"place": true}'`): gval 41 -> 40 (rachmaninoff p0008 l5 #D4 placed right), pdev 73 -> 74 with 1 crop worse against scene-6: stays off; gtrain not run (the CPU reached 97 C once; jobs paused while it was over 84 C).
- Failed: v1's converts in cue passages (fixed by the guards); figure changes at 1.7 / 2.0 on merged beams and on gancho loops (fixed by votes, up only, native scale).
