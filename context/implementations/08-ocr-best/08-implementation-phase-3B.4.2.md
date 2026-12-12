# 08. Phase 3B.4.2: invented notas de adorno, small notes, silencios de fusa: implementation notes

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.4. Brief: `08-phase3B.4-briefs/3B.4.2.md`. Supervisor: Opus 5.5, 2026-12-12. Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/adornos/`. Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/adornos/`. Sonnet 5.5 workers: 2 (W1 the step, W2 the place refit).

## 1. Tools (supervisor)
- `view.py`: zoomed drawing of a línea scene around a box (adorno heads magenta, silencios blue, alteraciones orange, puntillos red).
- `family.py`: the family measure on a folder of readings against the truths (`aitu_ocr.metrics.compare`): adorno heads read / in the truth, `adorno_extra` (invented: a read
  `gr` head with no truth partner), `adorno_not_adorno` (a `gr` head on a normal note), `adorno_missing`, `adorno_place` (a missing truth adorno head and an extra read adorno head of the same
  pentagrama in the aligned column), `puntillo_rows` (critical puntillo rows), `puntillo_adorno`.
- `inventory.py`: every adorno head of the línea scenes of gval / gtrain matched to the perfect scene of its crop (`adorno`, `normal`, `none`) with features (palo shared with a normal unit, on a beam,
  on a silencio...). `cases.py`: one zoomed PNG per case of `family.py`.
- `silfusa.py`: the silencio detector on fusa-or-shorter silencios, read from the scenes, against `det/silencios/known.py`; adorno heads on a known or predicted silencio.

## 2. Causes (base4, scene-5, reader only)
- **Invented adorno heads.** The family counts on the base (gval / gtrain / pdev 150 crops): extra 1 / 10 / 3, place 0 / 7 / 2, not_adorno 0 / 11 / 10, puntillo rows 5 / 52 / 7.
  Inventory: 304 adorno heads of gval+gtrain match a printed nota de adorno, 4 + 10 do not (`none`), 11 are normal notes (`normal`).
  - **A normal note's palo** (beam stub, digit, slur end on a stem): the adorno's palo is the palo of a grupo member or of a normal figura. 0 of the 304 real ones share such a palo. Cases: gtrain
    debussy p0341 l4 h9 (the square end of a beam stub), schumman piano_works_4 p0163 l6 h83 (a fingering "3"), schubert klavierstucke_i p0133 l4 h39 (inside a chord on its stem); the user's
    beethoven sonatas_32 p0357 l8 (pval) h6 and h87: the stub of the third beam of a 32nd (b2=0/3) read as a small head. Same test, but a normal head whose grupo member lost it to the adorno:
    gtrain chopin etudes p0095 l5 h7, debussy p0415 l4 h12, liszt rhapsodies p0034 l3 h0 (ossia).
  - **Wrong place** (head box not tight on the small head: mozart pc9 p0008 l5 h30, schubert impromptus p0046 l1 h74): small heads 3/143 (gval) and 12/720 (gtrain) places differ from the
    perfect scenes, normal heads 4/3049 and 33/13888. Several of the rest are within 1-2 px of a rounding limit or a truth box off the ink (liszt p0114 l1: 5 heads).
  - **Silencios de fusa** (the user's guess): no adorno head lies on a known or a predicted silencio on gval, gtrain, pdev. The silencio detector on fusa-or-shorter (`silfusa.py`; known
    silencios only, the labels are incomplete): gval found 13 / 14, precision 13 / 13 on known; gtrain (seen in training) 10 / 10; pdev 1 / 3 (2 missed: chopin rondeaus p0068 l1 c1,
    liszt rhapsodies_ii p0008 l1 c1). On the user's beethoven p0357 l8 the left-hand 16th rest at x 1603 is missed (score 0.28 < 0.4): not the cause of the invented adornos there.
- **Small notes read wrong** (the user's schumman piano_works_2 p0175 l3, pval, `sm` notes): (1) the small A3 of the left-hand small chord is an orphan (`chord-neighbour`: a big head under it)
  with the chord's puntillo, so the reader writes `A3:4. sm` and `C4:4 up sm` (the dot split from its chord, drawn over the big F3); (2) the big A4 figura is flagged `same_note` with the small A4
  beside it, so the reader drops the small A4. Same kind elsewhere: small orphans of grace chords (gval rachmaninoff pc3 p0008 l5 h128-h131: a grace chord of 5 heads read as 4 orphans + 1 adorno).
- **Grupos dropped as adorno** (fact of 3B.4.4): of the grupos the scene drops with why `adorno` wholly inside a crop with a truth, gval 12 / 12 and gtrain 63 / 64 are real adornos; the one
  normal run (liszt rhapsodies p0025 l3) is a cross-staff in-time run: the in_time guard of `det/adornos/predict.py` counts the chain of small heads per pentagrama (> 8), and the run alternates
  pentagramas. Told to the orchestrator (3B.4.4 restores such grupos; my step runs after it).

## 3. What changed (all post hoc, scene JSON in -> out; no shared module touched; detectors unchanged)
- `fix/adornos/step.py` (W1, supervisor edits), `apply(scene, img)`, switches `step.ON`:
  - `palo`: an adorno figura whose palo is a normal unit's palo (centres <= 6 px, y overlap > 0.3): (a) a grupo member with no head and the adorno head >= 0.8 of the grupo's head width ->
    the head goes back to the member; (b) a unit with heads: the adorno head inside its chord span (± 0.5 space) or on the free part of its palo with >= 1 space of palo beyond it -> dropped.
  - `nopalo` (supervisor): an adorno figura with no palo at the head end (± 0.75 space) of a headless grupo member's palo, >= 0.8 of the grupo's head width -> back to the member.
  - `chord`: a small orphan head joins the all-small unit whose palo serves it (palo at its edge, ± 0.5 space) or on whose head it is stacked (|dx| <= 0.6 w, |dy| <= 1.6 space: a fourth; or a second
    beside it), repeated to a chain; never a normal unit. (1.3 -> 1.6 space by the supervisor: gval rachmaninoff p0008 l5 h128, C4 under F4 of a grace chord.)
  - `same_note`: a figura keeps `same_note` only when a partner of the same size stands beside it (big + small is not the same note twice).
- `fix/adornos/place.py` (W2): the place of a SMALL head whose box is thinner than 0.45 space: the head refit on the ink (distance-transform peak of the opened ink blob, a speck group left out,
  height capped at 1.15 x the línea's small heads), place again with `Ink.place`, same pentagrama required. A refit of every small head was worse (dt 7 right->wrong / 3 wrong->right; blob 33/2;
  template 25/2 on 639 matched small heads): the base boxes are within 0.8 px of the truth on average; only the thin boxes are wrong.
- `fix/adornos/chain.py`: `step.apply` then `place.apply`. Run: `cd aitu-backend && OMP_NUM_THREADS=3 PYTHONPATH=ocr taskset -c 20-21 .venv/bin/python -m lab.granular.base4.posthoc --set <gval|gtrain|pdev>
  --step lab.granular.fix.adornos.chain:apply --name <n> --out <dir> --rules`. 0.012 s a línea (gval, CPU).
- `fix/adornos/rules.py`: `adorno-small-head`, `adorno-on-palo`, `adorno-on-silencio` (rule 3); `puntillo-pentagrama`, `puntillo-size`, `puntillo-over-head`, `puntillo-split-unit` (rule 4).
- Tests: `ocr/tests/test_granular_fix_adornos_step.py` (30) + `test_granular_fix_adornos_place.py` (7): 37 pass (CPU). All switches off: 169 / 169 gval línea scenes equal to the input
  (also W1: gtrain 473/473, pdev 112/112 for the step alone).

## 4. Numbers (trials `/mnt/ssd2/aimpromptu/ocr/granular/fix/adornos/trials/final-<set>/measure.md`, base = base4, reader only)

| set | base acc / intra / notas, critical | chain acc / intra / notas, critical | crops better / worse |
|---|---|---|---|
| gval | 0.8684 / 0.9900 / 0.9848, 58 | 0.8684 / 0.9903 / 0.9857, 54 | 1 / 0 (rachmaninoff pc3 p0008 l5 c4 12 -> 8) |
| gtrain | 0.7617 / 0.9769 / 0.9643, 573 | 0.7648 / 0.9773 / 0.9650, 563 | 7 / 0 (2 crops fixed) |
| pdev (133) | 0.7594 / 0.9757 / 0.9521, 176 | 0.7594 / 0.9762 / 0.9530, 172 | 1 / 0 |

- pdev bench, unseen crops: 0.7403 / 0.9658 / 0.9568, 120 critical -> 0.7403 / 0.9714 / 0.9675, 88.
- Family (`family-base-<set>.json` -> `family-final-<set>.json`; extra / not_adorno / missing / place / puntillo rows): gval 1/0/2/0/5 -> 1/0/2/1/5 (the grace chord now read whole; its
  #D4 is read #C4,E4: the h132 place and the sign's head, not changed here); gtrain 10/11/8/7/52 -> 4/6/5/4/52; pdev 2/10/3/1/7 -> 2/6/3/2/7.
- Each rule alone (W1, `trials/<set>-<rule>`): palo gtrain 573 -> 569 (4 crops better); chord gval 58 -> 55, pdev 176 -> 173; same_note no change on the three sets (it matters on the user's
  schumman p0175 l3: f4 unflagged keeps the small A4); place gtrain 573 -> 567 (mozart pc9 p0008 l5 c1, c1-2, schubert p0046 l1 c4).
- Rule checks (`/mnt/ssd2/aimpromptu/ocr/granular/fix/adornos/rules/{base,final}-<set>/counts.md`): gtrain adorno-on-palo 6 -> 0, adorno-small-head 4 -> 3, puntillo-over-head 2 -> 2;
  pdev adorno-on-palo 1 -> 0, adorno-small-head 4 -> 1; gval 0 everywhere; the others 0. Left: chopin etudes p0095 l5 h32 (a normal note read as adorno, no palo, not at a palo end); mozart pc9 p0008 l5 h30
  (a real adorno, width 0.92 of the normal heads after the refit: the width check is a false positive there); puntillo-over-head liszt p0006 l1 c3, schumman piano_works_4 p0119 l4 c4 (not looked at).
- On the user's pval examples (scenes read, nothing written; the rule check run in memory on the existing readings): beethoven p0357 l8 h6, h87 would be dropped (adorno-on-palo); schumman p0175 l3
  h35 joins f8 with its dot, f4 unflagged (W1); the existing reading of schumman shows `puntillo-split-unit`.

## 5. Pictures (looked at)
- `/mnt/ssd2/aimpromptu/ocr/granular/fix/adornos/pics/`: `p0357-a0.png`, `p0357-a1.png` (beam stubs), `schum-a.png` (small chord with dots), `shared/grid.png` (the 7 shared-palo cases),
  `place/grid.png` (thin boxes), `rach8-a.png`, `rach94.png` (a real dot the truth does not write: rachmaninoff preludes p0094 l2).
- Before | after for the user (base scene | chain), `pics/examples/`: `debussy__full_works__p0341__l4.png` (beam stub gone), `schumman__piano_works_4__p0163__l6.png` (fingering "3" gone),
  `chopin__archive__etudes__p0095__l5.png` (normal note given back), `rachmaninoff__piano_concerto_no3__p0008__l5.png` (grace chord whole); `pics/place-worker/ba2_mozart__piano_concerto_no9__p0008__l5_h30.png`.

## 6. Left
- Puntillo rows (52 on gtrain) are mostly dots on normal notes (rachmaninoff preludes p0094: 21 rows, a real dot the truth does not write); none on adornos in gval/gtrain/pdev.
- gr vs sm (`not_adorno`, minor): runs of small in-time notes read as adornos (liszt dances p0014 style); the cross-staff in-time run (liszt rhapsodies p0025 l3) is 3B.4.4's restore.
- A wrong place inside a grace chord (rachmaninoff p0008 l5 h132, a second offset right) and the sign of that chord.
- The silencio detector misses a 16th rest of 0.28 on beethoven p0357 l8: not a cause of an adorno; threshold not changed.
