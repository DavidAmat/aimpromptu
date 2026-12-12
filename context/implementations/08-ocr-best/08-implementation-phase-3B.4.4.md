# 08. Phase 3B.4.4: grupos and palos (faint palos, chords in a grupo): implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.6 (rules 5 and 6 of 7.1). Supervisor: Opus 5.5, 2026-12-12. Workers: 3 Sonnet 5.5. Only AI agents read this file.
Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/grupos/`. Base: `base4` (scene-5, reader without the LLM checker).

## 1. Causes (rows = critical `head:figure` rows, classified at the unit level by the scratch tool `famrows.py`: the truth unit is in a grupo, the read unit is not)
| cause | gval (base4) | gtrain | pdev | example |
|---|---|---|---|---|
| head left out of its grupo, its palo faint or not found (rule 5): orphan `en-grupo` or a figura with a short palo between two members | 4 rows / 3 crops | 58 / 15 | 30 / 3 | pval beethoven sonatas_32 p0092 l2 (h15, h21, h22, h28) |
| chord head left out of the member of its column (rule 6) | 2 / 2 | 30 / 8 | 18 / 3 | gtrain liszt rhapsodies p0052 l1 (octaves) |
| the beam goes on past the last member found by the Grupos detector (members missing at the end) | 2 / 1 | 3 / 2 | 2 / 1 | gval mozart klavierstucke p0092 l4, gtrain chopin fantasia p0025 l1 |
| a whole in-time grupo dropped by the scene as "adorno" (the adorno detector claimed 5 of its 32 heads) | 0 | 27 / 1 | 27 / 1 | liszt rhapsodies p0025 l3 c3 (gtrain and pdev) |
| beam count wrong (16 for 32; tight small beams merged into one poly) | 6 / 4 | 93 / 29 (43 in liszt early p0031 l4) | 47 / 4 (43 the same crop) | not fixed (3B.4.3 zoom overlap) |
- pval p0092 l2 (46 critical): most rows come from the pentagrama fault (staff 0 is `extra`, ends at x 1545: compás 2's right hand goes to `L:`), passed to 3B.4.1 by the orchestrator; 4 heads there are faint palos (fixed in memory, see 3).
- debussy p0351 l3 c1 (rule 6, pval): the first chord's second palo (down) and its single beam to the second chord are not found by the Grupos detector; plus h0 of the chord is an orphan (fixed by `chord`). The two-palo chord with a second beam is not fixed.

## 2. What was written (no change of shared code; switches)
- `aitu-backend/ocr/lab/granular/fix/grupos/geom.py`: geometry (beam at x from the polys, neighbours, candidate units, `join_target`, `chord_target`, `path_free`, `follow_beam`, `ink_beams`, `extend_target`).
- `fix/grupos/posthoc.py` `apply(scene, img)`: `ON = {"join", "chord", "extend"}` (all True; `--off`). chord -> (join, extend) until stable -> chord. A new member: palo inferred from the beam and the head (`inferred: "join"|"extend"`), counts = min(L.right, R.left) (join) or the ink (`ink_beams`, extend); figuras that join leave `figuras`; numeros remapped; `params.fix_grupos`.
  Join: a unit (orphan, or filled figura 4/8 with no palo or a palo of the grupo's direction) between two members in its pentagrama (or 2.5 SP of a member head: `NEAR_SP`), beams between them, heads' side, only that grupo at that x, the palo path free of other heads (added after debussy p0297 l2: a lower chord under a shared grupo was taken).
  Extend: the beam followed in the ink past the end member; the unit's stem column >= 60 % ink.
- `fix/grupos/restore.py` `restore(scene, img)` (`ON`, `STEAL_FIGURAS`): a grupo dropped as adorno whose box holds >= 3 orphans and more orphans than adorno heads: the Grupos detector is read again on that línea (CPU, lazy), the grupo of IoU >= 0.7 is put back, the adornos and one-head figuras whose heads it holds are dissolved. Fires on 1 línea (liszt p0025 l3) of gval+gtrain+pdev; 0 real adorno grupos.
- `fix/grupos/step.py` `step(scene, img)` = restore then apply (the one to run: `python -m lab.granular.base4.posthoc --set X --step lab.granular.fix.grupos.step:step --name N --out DIR --rules`). Order in 3B.4.7: before the adorno step of 3B.4.2.
- `fix/grupos/rules.py`: `grupo-faint-palo` (rule 5), `grupo-chord-split` (rule 6), and the older rules via `det/check_grupos.check_grupo` on the scene's grupos: `grupo-poly-no-palo` (a), `grupo-white-gap` (b), `grupo-palo-no-poly` (c), `grupo-other-pentagrama` (d), `grupo-too-tall` (e); inferred palos checked by box (painted in a copy of the ink).
- Tests: `ocr/tests/test_granular_fix_grupos_{posthoc,rules,restore}.py`; with the scene tests 104 passed (CPU). Switch off: `--off join,chord` on all gval scenes = the source byte for byte (169 líneas, 190 crops, PNGs); restore off returns the input (test).

## 3. Numbers (reader without checker, per crop; `fg4-<set>/measure.md`)
| set | base | fix (`step`) | critical | crops better / worse |
|---|---|---|---|---|
| gval | 0.8684 / 0.9900 / 0.9848 | 0.8789 / 0.9909 / 0.9863 | 58 -> 53 | 4 / 0 |
| gtrain | 0.7617 / 0.9769 / 0.9643 | 0.7710 / 0.9791 / 0.9683 | 573 -> 512 | 12 / 0 |
| pdev (133) | 0.7594 / 0.9757 / 0.9521 | 0.7669 / 0.9811 / 0.9629 | 176 -> 137 | 4 / 0 |
| pdev unseen (25) | 0.8400 / 0.9816 / 0.9760 | 0.8400 / 0.9834 / 0.9777 | 18 -> 17 | |
| pdev bench (554 samples) | 0.6733 / 0.9673 / 0.9428, 1050 | 0.6895 / 0.9751 / 0.9565, 802 | | |
- All the critical gain is in "figure". Steps alone: posthoc only (fg3) gval 53, gtrain 544, pdev 169; restore only (rs2) gtrain 541, pdev 144 (liszt p0025 l3 c3 36 -> 4).
- Heads moved (fg3): gval join 8, extend 5, chord 1 (10 líneas); gtrain 34 / 4 / 25 (23); pdev 5 / 3 / 5 (6). Time: posthoc ~17 ms a línea; restore 12.8 s on the one línea it reads (CPU).
- pval p0092 l2 in memory (no file, no measure): joins g3 h15, g5 h21 + h22, g6 h28: the 4 faint palos.

## 4. Rule checks (all families' rules, same code, base4 readings vs fix; `rules-all-base-<set>`, `fg4-<set>/rules-all`)
grupo-faint-palo gval 2 -> 0, gtrain 17 -> 0, pdev 5 -> 0; grupo-chord-split 1 -> 0, 8 -> 0, 2 -> 0; rendering-position gtrain 33 -> 32, pdev 13 -> 12; every other rule of every family unchanged
(grupo-too-tall 2 on gval, grupo-palo-no-poly 3 and grupo-other-pentagrama 1 on gtrain are in the base). `base4/<set>/rules/` is stale (counted before the rules.py files): compare only same-moment runs.

## 5. Pictures looked at (supervisor, zoomed)
Base and fix (top / bottom, red line between) in `/mnt/ssd2/aimpromptu/ocr/granular/fix/grupos/examples/`: `pval-beethoven-p0092-l2-join.png`, `gval-mozart-klav-p0092-l4-extend.png`, `gtrain-liszt-p0052-l1-join-chord.png`,
`gtrain-liszt-p0025-l3-restore.png`, `gtrain-chopin-fbb-p0025-l1-extend.png`: right in each. Also debussy p0297 l2 (the wrong join, fixed by `path_free`), brahms p0075 l5 (other voices kept), debussy p0351 l3, liszt early p0031 l4.

## 6. Left
- Beam counts of tight small beams (liszt early p0031 l4: 43 rows; one poly for three beams): an ink count of the stack or the zoom of 3B.4.3.
- liszt p0114 l1 (pdev/gtrain, 30 rows): worn print, small heads on ledger lines read hollow; two-member grupos found only by the zoomed read (3B.4.3).
- debussy p0351 type: a chord's second palo with its own beam to the next chord.
- Head boxes (3B.4.5's question): the boxes come from the Grupos network's `cabezas` (`det/grupos/predict.decode`), refined by `det/figuras/rules.refine_head`; the merged seconds / 4 hollow heads as 3 were not studied.

## 7. Follow-up: a chord on two palos of two grupos (the user's debussy p0351 l3 c1, rule 6)
- Pattern (truth units all `=`, in a grupo): gval 7 in 3 crops, gtrain 39 in 14, pdev 17 in 6; base4 reads none. The metric scores them as minor (`head:stems`, `head:grupo`).
- Causes: (a) the second palo is found but its member has `heads: []` (one owner per head; dropped `head-ref`): members with no heads gval 37, gtrain 108, pdev 41; (b) the second palo is not found at all (debussy: chord's down palo + one beam to the next chord's palo; 3 times on that línea).
- Rules (`posthoc.ON["share"]`, `["bridge"]`, default True): share = the empty member takes the heads its palo serves (owner kept, `shared_heads`; the reader writes `=`); bridge = a second palo in the ink at the chord's other edge (>= 2.5 SP, >= 70 % ink, not inside an alteración's box) ending in a beam (>= 0.35 SP) traced to the palo of a member N -> a new member in N's grupo (`inferred: "bridge"`). Checks `grupo-shared-palo-no-head`, `grupo-chord-second-palo`.
- The supervisor removed one wrong bridge (gtrain rachmaninoff pc3 p0027 l5: the left stroke and bar of a sostenido) with the alteración test (+1 test; 111 tests pass).
- fg6 (= step with share + bridge): gval 53 critical (= fg4), gtrain 505 (fg4 512), pdev 136 (fg4 137), 0 crops worse against base and against fg4; minor `head:stems`+`head:grupo` gval 135 -> 120 (fg4) -> 93, gtrain 940 -> 896 -> 786, pdev 336 -> 332 -> 275. Shares: gval 29, gtrain 80, pdev 34; bridges: gtrain 3 (debussy p0212 l3), none in gval/pdev.
- Rules (base -> fg5/fg6): shared-palo-no-head 7/34/17 -> 0; chord-second-palo 0 -> 0; older rules unchanged (too-tall 2 gval, palo-no-poly 3 and other-pentagrama 1 gtrain: in the base).
- debussy p0351 l3 in memory: 3 bridges; the reading of c1 now writes `L: G3,B3,D4:32 up b1 t1=6 =G3,=B3,=D4:8 dn b2` (truth `... =G3,=B3,=D4:8 dn b2=0/1`). Picture: `/mnt/ssd2/aimpromptu/ocr/granular/fix/grupos/examples/pval-debussy-p0351-l3-bridge.png` (looked at zoomed: right). Share case looked at: gtrain schumman pw3 p0103 l1 (h11 in g2.0 down and g3.0 up: right).
