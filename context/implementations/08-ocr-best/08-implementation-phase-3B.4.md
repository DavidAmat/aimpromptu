# 08. Phase 3B.4: the faults of G4, and a rendering that keeps the original's spacing: notes of the orchestrator

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7. Prompt: [`08-phase3B.4-prompt.md`](08-phase3B.4-prompt.md). Orchestrator: Opus 5.5, started 2026-12-12 20:50 (Madrid). Only AI agents read this file.

## 1. State at the start
- GPU: a kb-compute claim of project `aimpromptu` is active until 2026-12-12 20:13 UTC, made by another session (aitu-research, OCR of a whole PDF); about 11.5 of 24.5 GB in use. Renew under the same project; never release while another session works.
- G4 server (port 8104, PID 26162) and the granular review server (port 8103) are running.
- Subagents can start subagents (Agent tool present in a subagent, checked 2026-12-12): the supervisors start their Sonnet 5.5 workers themselves.

## 2. Supervisors
| Subphase | Notes file | Status |
|---|---|---|
| 3B.4.0 | this file, section 3 | done 2026-12-12 ~21:25; supervisors told the base is final |
| 3B.4.1 | `08-implementation-phase-3B.4.1.md` | started |
| 3B.4.2 | `08-implementation-phase-3B.4.2.md` | done 2026-12-12 ~22:45 (`fix.adornos.chain:apply` ready) |
| 3B.4.3 | `08-implementation-phase-3B.4.3.md` | started |
| 3B.4.4 | `08-implementation-phase-3B.4.4.md` | first report 2026-12-12 ~23:00 (`fix.grupos.step:step` ready); sent back for the debussy p0351 kind |
| 3B.4.5 | `08-implementation-phase-3B.4.5.md` | done 2026-12-12 ~22:00 (parity step ready to promote; checker guard for 3B.4.7) |
| 3B.4.6 | `08-implementation-phase-3B.4.6.md` | started |

- Briefs: `08-phase3B.4-briefs/3B.4.N.md` (one per subphase; the six supervisor briefs share one common part). Started 2026-12-12 ~20:55 Madrid: 3B.4.0 Sonnet 5.5 worker `adf1b16a8f9925507`; supervisors (Opus 5.5) 3B.4.1 `a46c8b63ebb55aa9f`, 3B.4.2 `af489403f954430e6`, 3B.4.3 `aed6c8d0aa917c186`, 3B.4.4 `af4e5a8650adbf985`, 3B.4.5 `a0092108caf7b68c2`, 3B.4.6 `a2c10558158d223fc` (each at most 2 Sonnet 5.5 workers at a time).

## 3. The shared base (3B.4.0)
- Worker report 2026-12-12 ~21:10; numbers checked by the orchestrator in `/mnt/ssd2/aimpromptu/ocr/granular/base4/measure.md` (gval = 0.8684 / 0.9900 / 0.9848, the 3B.3.5 `scene-5` trial number).
- Sets: gval 190 crops (169 líneas), gtrain 642 (473), pdev 150 (127; 4 of 154 have no truth); scenes `scene-5` (gval, gtrain copied from the trials; pdev run now, 269 s, 2.1 s a línea, 0 problems).
- Reader only, per crop: gval 0.8684 / 0.9900 / 0.9848 (58 critical); gtrain 0.7617 / 0.9769 / 0.9643 (573); pdev 0.7533 / 0.9744 / 0.9519 (194). pdev bench (604 samples): 0.6606 / 0.9652 / 0.9425 (1 133 critical). Critical kinds: figure first everywhere (gval 22, gtrain 229, pdev 124).
- **Every pdev crop is also a granular crop**: 108 gtrain, 25 gval, 17 gtest. The 17 gtest crops are dropped from pdev (orchestrator, 2026-12-12: granular test is not opened for tuning); their base4 files were deleted (list `base4/pdev/gtest-crops.txt`; orchestrator checked: 0 of 17 left in `pdev/reader`). pdev 133 crops: per crop 0.7594 / 0.9757 / 0.9521 (176 critical); bench 554 samples 0.6733 / 0.9673 / 0.9428 (1 050); unseen 25 crops 0.8400 / 0.9816 / 0.9760. So pdev mostly repeats gtrain crops: its own value is the bench (one row a sample, pasajes subsections).
- Tools: `lab.granular.base4.posthoc --set X --step module:function --name N --out DIR [--rules]` (a post hoc step -> scenes, readings, measure with deltas; identity step = base byte for byte, tested); `lab.granular.rules.run --set X` (imports every `fix/<family>/rules.py`; contract in `rules/README.md`: the crop scene plus the línea scene under `scene["_linea"]`, the `.ann` text, the boxes).
- Open: `scene/run.py` sends `pdev` through the write-once guard; `base4/scene_pdev.py` registers pdev as free before calling it. 3B.4.5 (owner of `scene/`) may add `pdev` to `once.SPLIT_SET` later.

## 4. Decisions during the work
- 2026-12-12 ~21:10: 3B.4.6 asked to edit `src/aitu_backend/sheet/engrave/` (grace positions per chord, off by default). The app backend runs (docker `aimpromptu-backend-1`, uvicorn `--reload` on `src`), but its logs show only `/health` for 3 hours: allowed, with a log check before each edit, few saves, engrave only, no migration, a health check after.
- 2026-12-12 ~21:40, from 3B.4.4: (1) liszt rhapsodies p0025 l3: the adornos detector claims 5 in-time small 32nds of a cross-staff grupo, and `build_scene` drops the whole grupo (22 orphans, 27 critical rows). Over base4, grupos dropped as adorno: gtrain 121, pdev 19, gval 25. Routed: 3B.4.4 puts them back post hoc in `fix/grupos/` (drop only when most heads are adorno); 3B.4.2 told of the detector side. (2) pval beethoven p0092 l2: staff 0 has role `extra` and ends at x 1545 of 2822, so the right hand of compás 2 is read as `L:`, which is most of its 46 rows. Routed to 3B.4.1. 3B.4.4's first post hoc step: critical gval 58 -> 55, gtrain 573 -> 547, pdev 176 -> 171, 0 crops worse.
- 2026-12-12, from 3B.4.5: (1) gtrain beethoven p0406 l7: staff 1 is `extra`, x1 979 of about 2796, so 37 heads go to pentagrama 0 (37 of 40 gtrain "pentagrama" place rows); same fault as pval p0092. Routed to 3B.4.1, with 3B.4.5's rule `place-staff-cut-short` (35 heads in that crop, 0 elsewhere). (2) All 9 place rows inside the staff are head-box faults: merged seconds, a chord found as 3 boxes (to 3B.4.4, low priority), small partial boxes (to 3B.4.2). (3) Reader: a head in boxes.json but not in the text (liszt p0034 l3), left to 3B.4.5 (its folder).

## 5. Reports of the supervisors
### 3B.4.5 (place), 2026-12-12 ~22:00
- The user's chopin ballades p0021 l1 c5: the reader read C3 right; the Sonnet checker (best-v2) changed it to E3 with a `place` correction (looked at on stored pval files only). Of the checker's 10 `place` corrections on pval: 3 fix, 2 break, 5 change nothing.
- Causes of wrong-place rows (reader, base4; gval / gtrain / pdev): ledger zone 4 / 25 / 8 (a head just beyond the last printed ledger line put one step too far), head box 2 / 7 / 0, wrong pentagrama 0 / 40 / 0 (37 in beethoven p0406 l7, staff cut short: 3B.4.1). Clave, armadura, octava, reader logic: 0.
- **Parity step** `lab.granular.fix.place.parity:apply_to_scene` (post hoc, 56 ms a línea; gate 0.3 half-space calibrated on train): gval 0.8684 / 0.9900 / 0.9848 (58) -> 0.8737 / 0.9905 / 0.9866 (52), 3 better / 0 worse; gtrain 573 -> 531 critical (15 / 2); pdev bench 0.6733 -> 0.6841 (1 050 -> 989; 3 / 1). Orchestrator checked `fix/place/b4-parity-gval/measure.md` and looked at `examples/debussy__full_works__p0119__l6_h94.png` zoomed: the head hangs above the last ledger line, 14 -> 13 is right.
- **Checker guard** `fix/place/guard.py` (for 3B.4.7): refuses a checker `place` correction when the scene's place is sure; gval4 0 of 8 refused; on pval (a look) it refuses both breaks and one fix.
- Rules `fix/place/rules.py`: `place-phantom-ledger` (gval 3 -> 0, gtrain 30 -> 0, pdev 8 -> 0), `place-staff-cut-short` (35 in p0406), `place-text-vs-scene`. Note: the "Rule violations base -> new" lines of `base4.posthoc` compare against a base rules run made before other families wrote their `rules.py`; run every rule on the base again in 3B.4.7.
- Left: odd-to-even ledger cases (gval 1, gtrain 5), ledger lines on one side only; reader `boxes.json` not updated when `_repair` drops a head (1 crop of 965, text right). 1 Sonnet worker.
- 2026-12-12 ~22:10, from 3B.4.2: grupos dropped as adorno vs perfect scenes (judgeable ones): gval 12 of 12 real adornos, gtrain 63 of 64 (only liszt p0025 l3 is a normal run). The adorno detector fires on that run because the 27-head cross-staff grupo is not taken as one unit and the in_time guard (more than 8 small heads in a chain) counts per pentagrama. 3B.4.4 told: restore strictly, dissolve the adorno figuras of a restored grupo. **Order in 3B.4.7: grupos restore before the adornos step** (3B.4.2's step gives heads back only to grupos still in the scene). Small head boxes: `fix/adornos/place.py` refits boxes thinner than 0.45 space.
- 2026-12-12 ~22:20, from 3B.4.3 (zoom step v1 on base4: gval 58 -> 58 critical, gtrain 573 -> 524, pdev 176 -> 130, pdev bench 1 050 -> 852, no crop worse): liszt p0025 l3 again (handled by 3B.4.4's restore); pdev liszt p0114 l1 c1, a worn print with faint palos and hollow-read heads on ledger lines, to 3B.4.4; slashed adorno figuras read as small "4" (gval rachmaninoff p0008 l5 c4, 5 rows; pdev 5 rows), to 3B.4.2.
- 2026-12-12 ~22:35, from 3B.4.2: the slashed adornos of rachmaninoff pc3 p0008 l5 c4 are a grace chord of 5 small heads; one head was kept as adorno, 4 became orphans written as "4" units. Rule `chord` of `fix/adornos/step.py` joins them (crop critical 12 -> 8). Final step: `lab.granular.fix.adornos.chain:apply` (trials `fix/adornos/trials/final-<set>`).

### 3B.4.2 (adornos), 2026-12-12 ~22:45
- Main cause of invented adornos: a mark on another note's palo (a beam stub, a fingering "3", a slur end) read as a small head; the user's beethoven p0357 l8 is a third-beam stub of a fusa (orchestrator looked at `fix/adornos/pics/p0357-a0.png`: right). None of the 304 printed adornos of gval+gtrain shares a palo with a normal note, so the test is clean.
- **Silencios de fusa are not the cause**: 0 adorno heads on a known or predicted silencio in gval, gtrain or pdev.
- Small notes (schumman p0175 l3): a small chord head left out of its chord, so its puntillo went to a unit of its own; a big and a small head side by side taken as one note printed twice.
- Step `lab.granular.fix.adornos.chain:apply` (post hoc, rules `palo`, `nopalo`, `chord`, `same_note` + `place.py` refit of small boxes thinner than 0.45 space; 0.012 s a línea; switches off = identity on 169 gval líneas): gval 58 -> 54 critical, gtrain 573 -> 563, pdev 176 -> 172, 0 crops worse (orchestrator checked `trials/final-<set>/measure.md`). pdev bench unseen 120 -> 88.
- Rules `fix/adornos/rules.py`: `adorno-on-palo` gtrain 6 -> 0, pdev 1 -> 0; `adorno-small-head` gtrain 4 -> 3, pdev 4 -> 1 (one false alarm, mozart h30); `puntillo-over-head` 2 -> 2; the user's pval cases are caught (looked at in memory).
- Open: chopin p0095 h32; rachmaninoff p0008 h132 place and its sharp; small in-time runs written `gr` instead of `sm` (minor). Order: after 3B.4.4's restore. 2 Sonnet workers.

### 3B.4.4 (grupos), 2026-12-12 ~23:00
- Causes (critical figure rows, base4, gval / gtrain / pdev): a head out of its grupo for a faint palo 4 / 58 / 30; a chord head out of its member 2 / 30 / 18; the beam past the last found member 2 / 3 / 2; the in-time grupo dropped as adorno (liszt p0025 l3) 27 in gtrain and pdev; wrong beam count (tight small beams) 6 / 93 / 47, not fixed (43 in liszt early p0031 l4).
- Step `lab.granular.fix.grupos.step:step` = `restore` (a grupo dropped as adorno comes back when its orphans outnumber its adorno heads; fires on 1 línea) then `posthoc.apply` (`join`, `chord`, `extend`; about 17 ms a línea): gval 58 -> 53 critical (0.8684 -> 0.8789), gtrain 573 -> 512, pdev 176 -> 137 (0.7594 -> 0.7669; bench 1 050 -> 802), 0 crops worse (orchestrator checked `fix/grupos/fg4-<set>/measure.md`; looked at `examples/pval-beethoven-p0092-l2-join.png`: the faint-palo heads h15, h21, h22, h28 join their grupos, right).
- Rules: `grupo-faint-palo` gval 2 -> 0, gtrain 17 -> 0, pdev 5 -> 0; `grupo-chord-split` 1 -> 0, 8 -> 0, 2 -> 0; older grupo rules a-e unchanged.
- Assumed: `NEAR_SP` 2.5 spaces across pentagramas (because of the staff fault); `STEAL_FIGURAS` on in restore. Left: tight small beam counts; liszt p0114 l1 worn print; **the user's debussy p0351 kind** (a chord's second palo with its own beam to the next chord): sent back to 3B.4.4. Head boxes come from the Grupos network's `cabezas` refined by `det/figuras` `refine_head`. 3 Sonnet workers.
