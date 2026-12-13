# 08. Phase 3B.4.16 (round 4): small notes and dense passages: notes of the supervisor

Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md) section 7.12. Brief: `08-phase3B.4-briefs/3B.4.16.md`. Supervisor: Opus 5.5, 2026-12-13. Only AI agents read this file.
Code: `aitu-backend/ocr/lab/granular/fix/small/`. Tests: `aitu-backend/ocr/tests/test_granular_fix_small_{size,chords,signs,chordheads,place,chain}.py`. Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/small/` (`D` below; earlier subfolders `look/` of 3B.4.10 share the folder name, they are not mine except the files named here).
Base: scene-8 reader (`/mnt/ssd2/aimpromptu/ocr/granular/scene8/<set>/final/`): critical gval 21, gtrain 170, pdev 43. Sonnet 5.5 workers: 5 (A size, B chords, C signs, E heads, F tests), never more than 2 at once.

## 1. The family and its causes (scene-8)
- Tools: `trace.py` (every crop whose truth has `sm`, `gr`, `gr/` or a figure 32 / 64; its critical rows and size rows `head:size` / `head:adorno`, each with `reader.causes.Causes` and the owners of the real head; `D/trace/scene8-<set>.jsonl`), `sizedata.py` (every real head matched to its perfect head, box features, the truth size; `D/size/data-<set>.jsonl`).
- Family crops: gval 51, gtrain 161, pdev 48. Critical rows in them: gval 14 (6 crops), gtrain 75 (32), pdev 33 (7). Size rows: gval 26, gtrain 210, pdev 219.

| cause (my name, from the rows and the pictures) | gval rows / crops | gtrain | pdev | fixed by |
|---|---|---|---|---|
| A. a filled small chord head cut from its stem (an orphan or a palo-less figura, often flagged hollow: read `A5:1`, `G5:4`) | 0 | 11 / 1 | 11 / 1 | `chords` (join) |
| B. a small head no detector found (a chord head on a ledger line) | 1 / 1 | 8 / 5 | 5 / 2 | `heads` (3 heads of liszt p0114), `place` (pairs with C) |
| C. a small head at another place (ledger lines miscounted beside a small head; extra + missing pairs) | 1 / 1 | 8 / 7 | 3 / 2 | `place` (ledger zone only) |
| D. a sign of a small note not detected (worn or small sharps / naturals) | 4 / 2 | 8 / 4 | 5 / 2 | `signs` |
| D2. a sign of a normal head in a dense crop | 1 / 1 | 8 / 7 | 3 / 3 | not this family (3B.4.13's A) |
| F. beam counts / grupo lost in a dense run of normal heads (rachmaninoff pc3 p0025 l6 6 rows, liszt p0051, debussy p0381) | 3 / 2 | 18 / 9 | 1 / 1 | not fixed (3B.4.12's D: the ink count equals the net's) |
| G. frame rows in these crops (bar, octava, key) and other figures | 3 / 3 | 9 / 8 | 3 / 3 | not this family |
- liszt rhapsodies p0114 l1 c1 (pdev; also in gtrain, a seen page) alone: 19 critical: 10 figure (A), 4 missing (B: B5 x2, D6; E6 read D6 = C), 3 signs (D: #F4, #D5, #A5), 1 extra (C), 1 more figure (G5,B5 orphans). Its perfect scene is mostly estimated (`perfect-est`), so `Causes` cannot tell; the causes above come from the pictures (`D/look/pdev-liszt__rhapsodies__p0114__l1__c1.png`, scratch crops of the línea).
- Size rows: truth `sm` read normal: gval 0, gtrain 97, pdev 94, all but 3 in liszt p0114 (no head of the run flagged small: `det/adornos/sizes.py` takes the p75 of the línea's widths as the normal size, and most heads of that línea are small). Truth normal read `sm`: gval 39, gtrain 109, pdev 116 (the scene's own small flags on in-time runs).

## 2. The size measure (`size.py`), checked on the truth
- `w24 = width * 24 / staff space of its pentagrama`; reference = median `w24` of the línea's heads with `w24 >= 24.5` (at least 3, else 29.0: the lower half of the usual normal widths, for a línea printed all small); small when `w24 / ref <= 0.78` and `w24 <= 24`. Heads on a small staff (space < 0.85 of the línea's largest, or `small`) are left out (their notes get no `sm`, format 4.1). Vote: the heads of a unit, then of a grupo, take the majority.
- Per head against the truth (sizedata, heads not on small staffs): gval TP 109 / FN 4 / FP 57, pdev 172 / 3 / 150, gtrain 451 / 14 / 215 (truth small heads: w24 p5-p95 16-23; normal 22.5-34).
- The "FP" are, crop by crop, runs of small notes that the truth writes normal (looked at each picture: `D/look/`): pdev chopin etudes p0095 l5 c1 (the user's crop: "small notes are still not detected"; the left-hand run of 57 is clearly small, 18-22 px against 27 px), liszt rhapsodies p0025 l3 c3 (a cadenza of 33 small fusas), liszt early p0031 l4 c1 (U and L runs, 22 px against the 30 px trills), debussy p0262 l1 c2 (12 small fusas), gval mozart piano_concerto_no9 p0006 l4 c1 (semifusa cadenza), chopin preludes p0055 l6 c3 (the prelude 24 run, the format's own example 12.23 writes such a run `sm`), gtrain chopin etudes p0068 l1 c2 (op. 25 no. 1: the arpeggio small, the melody normal), rachmaninoff pc3 p0012 l2 c2. With these truths as wrong, the measure has no real FP that I found. FN: debussy p0103 l5 (adornos of 24 px), chopin variations p0010 l3 h30 (0.8-0.9 of normal, 3B.4.9 knew it), preludes p0052 l5 c3.

## 3. What was written (all post hoc after scene-8, `scene JSON in -> scene JSON out`; `fix/small/chain.py:step` = size -> chords -> place -> signs -> heads; env `SMALL_STEPS`; `chain.off` = scene-8)
| step | what | switch | from whom |
|---|---|---|---|
| `size.py` | the measure of section 2 sets `small` (reader writes `sm`); `unset` (off) would clear a scene small flag of a clearly normal head: it clears none on pdev | `ON`, `CFG` | worker A |
| `chords.py` | `join`: a filled head (not hollow, or dark share >= 0.9 in its central half) that is an orphan or a palo-less figura's head and stands at the head end of a grupo member's palo (its left edge on a stem-down palo, its right edge on a stem-up one, its centre x within half a head of the chord's, at most 4 spaces past the end head, no head between) joins that member; joined heads lose `hollow`. `fill` (a solid head flagged hollow -> filled) and `palos` (3B.4.12's palos again after fill) are OFF: fill alone made liszt p0114 19 -> 21 (`G5,B5:2` -> `:4` against `:32 b2`), palos found no ink palo there | `ON = {"fill": False, "join": True, "palos": False}`, `Cfg.to_figuras` off (no gain) | worker B, defaults by me |
| `place.py` | the place of a SMALL head off the staff from the five lines alone (`geo`) when within 0.2 of a whole place and different from the scene's, and the deepest ledger line the new place needs sticks out of the head in the ink (dark share >= 0.5 within 5 px, 0.3 space beside the head). On matched heads of the three sets: small heads 6 fixed / 0 broken of 418 (margin up to 0.3: same; 0.35 breaks 2); NORMAL heads 0 fixed / 35 broken: small heads only. The ink test came from pdev chopin feuille_d_album p0001 l4 h53 (a small G3 hanging well below the 2nd ledger line, geo -5.82, no 3rd line: F3 refused) | `ON`, `Cfg` | me |
| `signs.py` | for small heads with no sign: the alteraciones network on enlarged tiles of the zone (zooms 1.35 / 1.7 / 2.0, `fix.signs.small`'s reading, kind vote, its rules but size); `votes=1` (adds liszt rhapsodies_ii p0012 l5 c1 #B5, no wrong sign on the three sets, same time as 2) | `ON`, `CFG` | worker C, default by me |
| `heads.py` | a small chord head no detector found: in the column of a member's small heads, at the head end (and, `far`, beyond the end head on the stem side), up to 4 spaces; staff and ledger lines removed; a blob of the unit's head size, solid, NCC >= 0.65 with the mean of the staff's small heads (real small heads: p5 0.66-0.70, median 0.88-0.91; 350 refused peaks all < 0.6, one 0.63 refused by size); place by `geo` (0.4) + ledger ink | `ON`, `Cfg` | worker E |
| `rules.py` | section 5 | | A, B, me |
- Run: `cd aitu-backend && OMP_NUM_THREADS=3 CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr taskset -c 22-25 .venv/bin/python -m lab.granular.scene8.run8 --set <gval|gtrain|pdev> --step lab.granular.fix.small.chain:step --name final --out /mnt/ssd2/aimpromptu/ocr/granular/fix/small/trials/<set>/final --rules`. CPU only (the signs network on CPU, 0.12 s a línea with candidates); the whole chain 0.5 s a línea on average (gval 96 s for 169 líneas with reading and rules).
- Tried and left: zoomed Grupos reads to add the missing up grupos of liszt p0114's interlaced pairs (scratch `gz.py`: at 1.35 the first up grupo appears, but 1.35-1.7 also give beams with no heads and three-member grupos that mix the two voices: noisy, not built); ink-hollow fill (above).

## 4. Numbers (reader only, against scene-8; `D/trials/<set>/final/measure.md`)
| set | scene-8 acc / intra / notas, critical | final | better / worse |
|---|---|---|---|
| gval | 0.9316 / 0.9962 / 0.9950, 21 | 0.9316 / 0.9963 / 0.9953, **20** | 1 / 0 (liszt rhapsodies p0007 l3 c2 4 -> 3: its nF2) |
| gtrain | 0.8692 / 0.9905 / 0.9899, 170 | 0.8754 / 0.9912 / 0.9919, **140** | 9 / 0 |
| pdev | 0.9173 / 0.9942 / 0.9883, 43 | 0.9173 / 0.9958 / 0.9944, **22** | 3 / 0; bench 279 -> 118 (0.8989 / 0.9926 / 0.9846 -> 0.8989 / 0.9953 / 0.9940) |
- Better on gtrain: liszt p0114 l1 c1 19 -> 3, chopin etudes p0095 l5 c1 6 -> 3, liszt early p0031 l4 c1 4 -> 2, liszt rhapsodies_ii p0021 l5 c7 3 -> 0 (three naturals), p0012 l5 c1 2 -> 1, beethoven sonatas_32 p0270 l6 c2 2 -> 0 (the #C4 of an adorno: place), mozart klavierstucke p0144 l6 c1-2 and c2 1 -> 0 (join), rachmaninoff pc3 p0020 l7 c3 2 -> 1. Critical by group gtrain: extra -5, figure -10, missing -10, sign -5; pdev: extra -4, figure -9, missing -7, sign -1.
- Each step alone (pdev / gval / gtrain critical): size 44 (chopin p0095 6 -> 7: the metric pairs a head differently, the text of its heads unchanged) / 21 / 171; chords join 34 / 21 / (default chain of B 160); place 41 (before the ink test; with it and size 36) / 21; signs 41 / 20 / 165; heads 40 / 21 / 167. In the chain the gains add (pdev 43 -> 25 without heads, 22 with).
- Identity: `chain.off` on gval 21, `diff -rq` of the .ann against scene-8: none (`D/trials/gval/chainoff`); each step's `step_off` too (workers).
- Size rows over ALL crops (scene-8 -> final; truth small read normal / truth normal read small): gval 0 / 39 -> 0 / 65 (mozart pc9 p0006 l4 c1 3 -> 29), gtrain 97 / 109 -> 0 / 244 (chopin p0095 4 -> 57, chopin etudes p0068 l1 c2 0 -> 48, rachmaninoff pc3 p0012 l2 c2 0 -> 33), pdev 94 / 116 -> 0 / 170. Every small note the truth writes small is now read small; the rows that grew are the runs of section 2 the truth writes normal.

## 5. Rule checks (`fix/small/rules.py`; scene-8 counts `D/rules/scene8all-<set>/`, final `D/trials/<set>/final/rules/`)
| rule | gval | gtrain | pdev |
|---|---|---|---|
| `small-head-read-normal` (a head clearly small in the print, ratio <= 0.75 and <= 23 px of 24, written with no sm / gr / gr/) | 6 -> 0 | 152 -> 1 | 90 -> 0 |
| `chord-head-cut` (a filled palo-less head at the head end of a member's palo) | 0 -> 0 | 12 -> 0 | 9 -> 0 |
| `filled-read-hollow` (a head written 1 or 2 whose centre is solid ink) | 0 -> 0 | 12 -> 3 | 11 -> 2 (liszt p0114 `G5,B5:2 up`: fill is off) |
| `small-run-out-of-grupo` (a small head written in no grupo while its palo's ink reaches a línea gruesa of a grupo of its pentagrama) | 0 -> 0 | 0 -> 0 | 0 -> 0 (weak: on liszt p0114 the missing up grupo has no beam polygon in the scene; tested on synthetic cases) |
- Other families (fresh scene-8 run of every rule, same code): all equal but gval columns/grupo-symmetry 44 -> 43; gtrain adornos/adorno-small-head 3 -> 2, columns/alteracion-moves-column 113 -> 112, columns/chord-off-other-hand 28 -> 27, spacing/rendering-position 32 -> 31; pdev adornos/adorno-small-head 1 -> 0, columns/alteracion-moves-column 28 -> 26, columns/chord-off-other-hand 5 -> 4. No count rose. (A first chain run raised figuras/figura-hollow-in-beamed 0 -> 9 on liszt p0114: joined heads kept `hollow`; fixed in `chords._move`, now 0.)

## 6. The user's crops, row by row (critical; truth -> reading)
- liszt rhapsodies p0114 l1 c1 (pdev): 19 -> 3. Fixed: the 10 chord heads cut into whole notes / negras (`A5:1`, `E5:1`, `#A5:1`, `F5,A5` etc.: join), E6 read D6 (place), B5 x2 and D6 missing (heads), #F4 and #A5 (signs), the extra D6 (place). Left: `G5:4 B5:4` (two orphans whose stem-up palo has no ink and whose up grupo the Grupos net does not see: 2 rows), #D5 (a worn sharp: the network scores it 0.09-0.16 at every zoom 1.0-3.0). The first `G5,B5:2 up` is no critical row in the new measure but is still wrong (the up grupo missing); `E5,B5` of the first pair is still in the stem-down grupo (minor rows). All its heads are now `sm` (94 size rows -> 0). Picture `D/examples/1-liszt-p0114-l1-c1.png` (original, scene-8, final).
- chopin etudes p0095 l5 c1 (pdev): 6 -> 3. The left-hand run of 57 small corcheas is read `sm` (the user's complaint; the truth writes it normal: 57 orange rows against the truth). Fixed: B1 read C2 and nG1 read nF1 (place: geo -4.82 and -7.0 with their ledger lines). Left: nC4 read nB3 (+ the sign row of bB3 that the metric pairs with it): a small head inside the staff a step low (the geometric rule is for ledger heads only). Picture `D/examples/2-chopin-etudes-p0095-l5-c1.png`.

## 7. Pictures looked at
`D/look/pdev-liszt__rhapsodies__p0114__l1__c1.png`, `pdev-chopin__archive__etudes__p0095__l5__c1.png`, `pdev-liszt__rhapsodies__p0025__l3__c3.png`, `pdev-debussy__full_works__p0262__l1__c2.png`, `pdev-liszt__early_and_late_works__p0031__l4__c1.png`, `gval-mozart__piano_concerto_no9__p0006__l4__c1.png`, `gval-chopin__archive__preludes__p0055__l6__c3.png`, `gtrain-chopin__archive__etudes__p0068__l1__c2.png`, `gtrain-rachmaninoff__piano_concerto_no3__p0012__l2__c2.png` (the size of the runs); scratch crops of liszt p0114 (worn stems, the broken sharps, the missing ledger heads), the four small-head places of gtrain (beethoven p0270, chopin pc1 p0043, rachmaninoff p0012, schubert p0046), chopin feuille p0001 l4 h53 (the ink test); workers' `D/look/signs-liszt.png` (the #F4 and #A5 boxed, right) and `D/look/heads-added-pdev.png` (3 heads, each on its dome over the ledger line, right).

## 8. Truth rows I think wrong (never edited)
- Runs of small notes written without `sm` (section 2): chopin etudes p0095 l5 c1, chopin etudes p0068 l1 c2, liszt rhapsodies p0025 l3 c3, liszt early p0031 l4 c1 (U and L), debussy p0262 l1 c2, mozart pc9 p0006 l4 c1, chopin preludes p0055 l6 c3, rachmaninoff pc3 p0012 l2 c2 (looked at; the user said so of the first).
- The ignored-stem dots of 3B.4.13 (beethoven p0216 l9 c1, p0218 l2 c3, chopin pc1 p0011 l1 c3): not touched here; the user's low-priority puntillo request was not taken (no cheap method found in the time).

## 9. Left
- liszt p0114: the interlaced up grupos the Grupos net misses on a worn print (2 rows + minor grupo rows), the worn #D5.
- Small heads inside the staff a step off (chopin p0095 nC4, chopin pc1 p0043 C6 at geo 12.32 just past the 0.3 margin, schubert p0046 F5 for E5 at geo 7.5): the geometry cannot tell; a local ink test (white above / below the head against the two lines, the user's idea) is the next method to try.
- Signs placed on the wrong head of a small grace chord (rachmaninoff pc3 p0008 l5 c4, 2 rows), dense beam counts of normal heads (F), debussy p0236 #D6 (a grace note never seen).

## 10. Examples for the user (original on top, scene-8 drawn in the middle, final drawn below; red critical, orange minor; `fix/small/examples.py`)
`D/examples/1-liszt-p0114-l1-c1.png` (19 -> 3), `2-chopin-etudes-p0095-l5-c1.png` (6 -> 3; the run now `sm`, orange only because the truth writes it normal), `3-liszt-ii-p0021-l5-c7-signs.png` (3 naturals of a small run, 3 -> 0), `4-liszt-early-p0031-l4-c1-place.png` (a small head on ledger lines placed from the staff, 4 -> 2).

## 11. Proof
Tests (CPU): `test_granular_fix_small_{size,chords,signs,chordheads,place,chain}.py` 82 passed (90 with 3B.4.10's `test_granular_fix_small_heads.py`, which worker E had overwritten by mistake: restored with `git checkout`, the new tests moved to `..._chordheads.py`). Identity: `chain.off` and each `step_off` on gval = scene-8 (.ann byte for byte). No shared file edited; `reader/` untouched.
