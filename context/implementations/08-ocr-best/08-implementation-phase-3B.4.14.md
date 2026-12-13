# 08. Phase 3B.4.14: heads missing or extra, and the frame (octavas, bar lines, claves, armaduras): implementation notes

Plan: `08-plan-phase-3B.md` section 7.11. Brief: `08-phase3B.4-briefs/3B.4.14.md`. Supervisor: Opus 5.5, 2026-12-13. Only AI agents read this file.
Data: `F = /mnt/ssd2/aimpromptu/ocr/granular/fix/frame/`. Base: scene-7 reader only (`/mnt/ssd2/aimpromptu/ocr/granular/scene7/<set>/`): gval 35, gtrain 308, pdev 70 critical.
Code: `aitu-backend/ocr/lab/granular/fix/frame/`.

## 1. Tools
- `fix/frame/causes.py --set X`: every critical row of the family (head:missing, head:extra, octava, bar, clef, key, ctx) of scene-7's readings, with `reader/causes.py`'s cause against the perfect scene, plus the facts of the
  head (pentagrama, place, the real head matched, its place, heads within 1 space in any pentagrama). Out `F/causes/<set>.jsonl`. Counts equal scene-7's measure (gval 14, pdev 28, gtrain 106 rows of the family).
- `fix/frame/view.py --set X [--kinds ...]`: one zoomed drawing a row (staff lines blue, real heads green with their place, the row's head red, the perfect head magenta dashed, bars magenta ticks). Out `F/look/<set>/`.
- `fix/frame/heads_table.py --set X`: every real head of the crop scenes with its score, overlap, owner, matched to the perfect scene or not. Out `F/heads/<set>.jsonl`.

## 2. Table of causes (scene-7, critical rows; gval / gtrain / pdev)
Traced with `causes.py`, every head case looked at in `F/look/<set>/` (zoomed).

### 2.1 Heads (gval 7, gtrain 68, pdev 20)
| sub-cause | gval | gtrain | pdev | crops (rows) | what the print shows |
|---|---|---|---|---|---|
| P1 place one step off (a head detected, a missing + an extra row) | 6 | 26 | 14 | gval liszt rhapsodies p0007 l3 c2, liszt p0088 l3 c4, rach pc3 p0008 l5 c4; pdev chopin etudes p0095 l5 c1 (6), liszt early p0031 l4 c1 (2), liszt rhapsodies p0114 l1 c1 (4), rach p0008 (2); gtrain the same pdev crops + beethoven p0270, chopin pc1 p0043, mozart pc3 p0003 l7 c3 (F6), rach pc3 p0009, p0012, schubert impromptus p0046, schubert sonatas_ii p0202 | borderline heads: the float place 0.4-0.7 from the integer (small heads hanging from a line, ledger zone, heavy print), and **two heads of one stem a second apart on the same side** (fused stacked heads: liszt p0088, rach p0008, liszt p0114 h25, schubert p0202) |
| P1a of which: a second on the same side of one stem (format 4: impossible) | 4 | 4 (+1 duplicate box) | 4 | the 4 crops above + rach pc3 p0033 l5 c6 (a duplicate box between two heads) | every such pair in scene-7 has one wrong head (8 pairs in the 3 sets, 0 with both right) |
| P2 gap head in the wrong pentagrama | 0 | 14 | 0 | mozart pc3 p0003 l7 c2 (4), c3 (6), mozart pc3 p0011 l6 c3 (4) | a head between the staffs with a ledger line of each staff equally near ("coincident lattices"); `scene/ledger.py` finds a reach for both or neither, the palo has no other head, so it stays in U; the rest of its grupo is in L |
| M1 stacked hollow chord, a head with no box or boxes shifted | 1 | 10 | 1 | debussy p0103 l5 c2 (B4 of E4,G4,B4 redondas: 2 boxes for 3 rings), mozart pc3 p0005 l5 c4 (4 hollow heads as 3 boxes a step off, a chord with no box) | heavy rings of thirds |
| M2 small or worn heads with no box | 0 | 4 | 4 | liszt rhapsodies p0114 l1 c1 (3, worn small print), debussy p0236 l5 c1 (an adorno head beside a sharp) | detector |
| M3 a head far on ledger lines, no box | 0 | 3 | 0 | rach pc3 p0021 l5 c1 (B1), p0033 l5 c5 (B1, F2 redondas) | detector |
| E1 extra: not a note | 0 | 4 | 0 | chopin etudes p0069 (a blanca in a tempo text "(d = 1..)"), chopin minor p0012 (the dot of a clave de fa), mozart sonatas p0260 (a turn), beethoven pc_ii p0035 (a redonda between the staffs the truth does not write) | |
| E2 extra: a duplicate box in a chord | 0 | 2 | 0 | rach p0033 l5 c6 (G4, score 0.32), schumman pw4 p0163 l6 c4 (E4, 0.48) | |
| reader (the real head is there) | 0 | 3 | 0 | mozart klavierstucke p0144 l6 c1-2, c2 (D4), rach p0028 (F4) | |
| other | 0 | 2 | 1 | liszt p0031 (A3 extra in U), schubert sonatas_ii p0058 (an extra head with no box) | |

- The scene's place is right on 3 167 of 3 170 matched gval heads (pdev 3 380 / 3 385, gtrain 14 483 / 14 492); the place of the box centre on the staff lines alone is worse (43 / 30 / 246 wrong): no rule on the
  geometry alone helps (`|geo - place| >= 1` trusts geo: pdev 3 right / 0 wrong, gtrain 2 / 8).
- A head's detector score does not tell an extra head: of the heads under 0.5, 140 of 146 are true heads (`F/heads/`).

### 2.2 The frame (gval 7, gtrain 38, pdev 8)
| kind | sub-cause | gval | gtrain | pdev | crops |
|---|---|---|---|---|---|
| octava missing | the line found, dropped by the rule `no-number-mid-linea` or `text-like` (the "8" not found: at the top edge of the línea image, touching a fingering digit, or "8" + dots) | 0 | 8 | 3 | chopin fantasia p0025 l2, chopin variations p0016 l3, liszt dances p0047 l4, liszt early p0003 l5, p0013 l6, chopin polonaises p0032 l2, mozart pc3 p0011 l3 (2 crops) |
| octava missing | the line dropped as `short` (dashes broken) or not found | 2 | 5 | 0 | gval chopin sonatas p0081 l5 (8va L), debussy p0406 l5 (8vb X); gtrain debussy p0199, p0212 (8va U), beethoven pc_ii p0239, rach pc3 p0014 (8vb L), liszt rhapsodies p0094 (an end) |
| octava extra / wrong | | 1 | 6 | 1 | rach p0008 l5 c4 (8vb L), beethoven p0406 (the cut staff), chopin pc1 p0021, liszt dances p0027, liszt rhapsodies_ii p0012; wrong: debussy p0378, liszt_ii p0082 |
| bar missing | a repeat-start bar: after a change of armadura (segmenter misses it) or the first bar of a línea after clefs and key (the reader does not write the bar at `lo`) | 1 | 2 | 1 | mozart sonatas p0122 l5 c4-5; schubert klavierstucke_ii p0099 l5 c1 (gtrain, pdev), mozart klavierstucke p0099 l1 c1 |
| bar missing | others | 1 | 6 | 1 | debussy p0103 l5 c2 (truth `bar` twice, one bar printed: truth), schubert sonatas_ii p0202 (4, small staffs X Y), beethoven p0406 (cut staff), debussy p0383 |
| key missing | a change of armadura is `cambio-con-becuadros` in the scene (naturals then the new signs, one item): the reader reads only `sostenidos`, `bemoles`, `becuadros` | 1 | 3 | 1 | beethoven sonatas_32 p0363 l5 c4 (2# -> 1#), beethoven pc_ii p0146 l2 (4b -> 0), chopin waltzes p0069 l4 (4# -> 4b), liszt dances p0027 l1 (4# -> 4b) |
| key missing / wrong | the count off by one (2b for 1b: the clef's tail; 5b for 4b), or the key at the línea start dropped `unanchored` (its clef dropped) | 0 | 3 | 0 | beethoven p0361 l1, rach p0003 l6, rach p0021 l5 |
| clef missing | the línea-start clefs dropped `before-the-pentagrama` (the staff's x0 is right of the clef's left edge) | 0 | 4 | 0 | rach pc3 p0003 l6 c1, p0021 l5 c1 |
| clef missing | a clef printed before the crop's left bar line, written by the truth in this crop ("unsure" in the truth) | 1 | 1 | 1 | schubert sonatas p0072 l3 c3-4, mozart sonatas p0207 l1 c2 |

## 3. Plan of the fixes (largest and most general first)
1. Same-side seconds (P1a): a post hoc step that moves one head of a same-side second by its float place, or drops a middle duplicate box (rule of notation, format section 4). Expected gval -4, pdev -4, gtrain -5.
2. Gap heads (P2): the doubt of `scene/ledger.py` decided by the pentagrama of the other heads of its grupo. Expected gtrain up to -14.
3. Octavas (2.2 first row): a dropped line with a digit-sized blob at its start becomes an octava. Expected gtrain -8, pdev -3.
4. Key changes: `cambio-con-becuadros` -> the new armadura. Expected gval -1, pdev -1, gtrain -3.
5. Línea-start clefs and keys dropped (`before-the-pentagrama`, `unanchored`): gtrain -5.

## 4. What changed (all post hoc steps after the scene-7 chain, each with a switch; `fix/frame/`)
- `sameside.py` (Sonnet worker 2): two heads of one unit, one pentagrama, boxes overlapping in x by half the narrower head, places one apart -> one head moves one step away from the other, the one whose float place
  (`Ink.place(...)[4]`, as `fix/heads/step.py`) fits better (cost gap 0.1, else left); a head between two same-side heads at place +-1 overlapping both is a duplicate box and is dropped (never the only head of a unit).
  Switches `ON`, `DUP`, `PAIR`. Changes checked against the truth: seconds 6 right / 0 wrong (4 in heads no crop covers), duplicates 1 right / 0 wrong (11 not covered: fused stacks, looked plausible).
- `gap.py` (worker 2): `scene/ledger.decide` again on every gap head; a doubt whose palo gives no answer takes the pentagrama of the other non-doubt heads of its unit / grupo when they all stand in one staff of the pair;
  the place is counted there (`ledger.place_in_staff`). 6 right / 1 wrong (mozart pc3 p0003 l7 h58: right staff, place 12 for 11: its box sits half a space high).
- `keys.py` (supervisor): a `cambio-con-becuadros` armadura is split by its signs into a `becuadros` item (the cancellation) and a `sostenidos` / `bemoles` item of the new signs (only naturals: `becuadros` = key 0). 5 / 5 right.
- `claves.py` (worker 3) + `det/claves/rules.py` switch `BEFORE_RIGHT = None` (off = today byte for byte): on a línea whose clave was dropped only as `before-the-pentagrama` and reaches 1.5 spaces over the staff's x0
  (a brace does not), the claves network (`r3,r4`, CPU) runs again with the rule relaxed and the claves and the armaduras over the dropped signs are merged in. 3 líneas (rach pc3 p0021 l5, p0013 l7, p0003 l6), all right; braces stay dropped.
- `octavas.py` (worker 1): a dropped octava line (`no-number-mid-linea`, `text-like`, `short-no-number`, `short`, `inside-staff`) followed left dash by dash; an "8" (two holes, 0.9-2.3 spaces tall; a worn one with one hole if
  >= 1.5 tall; cut by the image top allowed), "15" as "1"+"5", then 0-3 small letters; words, slurs and short lines refused. True / partial / false rescues: gtrain 7 / 1 / 0, gval 1 / 1 / 0, pdev 3 / 0 / 0.
- `chain.py`: sameside -> gap -> keys -> claves -> octavas (`STEPS`, `ON`). `rules.py` (supervisor): the family's rule checks. Run: `run7 --step lab.granular.fix.frame.chain:apply`.

## 5. Numbers (reader only, against scene-7; `F/trials/<set>/frame-1/measure.md`)
| set | scene-7 acc / intra / notas, critical | frame chain | better / worse |
|---|---|---|---|
| gval | 0.9000 / 0.9930 / 0.9916, 35 | 0.9105 / 0.9947 / 0.9928, **29** | 4 / 0 |
| gtrain | 0.8022 / 0.9850 / 0.9818, 308 | 0.8162 / 0.9866 / 0.9830, **275** | 19 / 0 |
| pdev | 0.8045 / 0.9890 / 0.9821, 70 (bench 451) | 0.8271 / 0.9906 / 0.9833, **62** (bench 0.7653 / 0.9873 / 0.9784, 397) | 6 / 0 |

- Each step alone (critical): sameside gval 31, gtrain 303, pdev 66; gap gtrain 296 (0 elsewhere); keys gval 34, gtrain 305, pdev 69; claves gtrain 303 (0 elsewhere); octavas gval 34, gtrain 300, pdev 67. They add up exactly.
- Family rows scene-7 -> chain: gval 14 -> 8 (head extra 3->1, missing 4->2, key 1->0, octava missing 2->1); gtrain 106 -> 74 (extra 31->22, missing 37->29, clef 5->2, key missing 4->0, octava missing 13->5); pdev 28 -> 20
  (extra 8->6, missing 12->10, key 1->0, octava missing 3->0). gtrain also sign -1 (an alteración that was a key sign).
- Time a línea (gval, 169 líneas, CPU): sameside 2.1 ms, gap 78 ms, keys 0.1, claves 0.3 (the network only on the few líneas with a drop: seconds each), octavas 4.6; 85 ms in all.

## 6. Proof
- `chain.ON=false` through run7 on gval: readings equal scene-7's byte for byte (`diff -rq`: only `summary.json`, paths), scenes equal. Each step: switch off returns the input (tests). `det/claves/rules.py` default unchanged.
- Tests (CPU): `test_granular_fix_frame_{keys_rules,heads,octavas,claves}.py` with `test_granular_rules.py`, `test_granular_scene7.py`, `test_granular_fix_small_heads.py`: 51 passed.

## 7. Rules (`fix/frame/rules.py`; before = scene-7 readings `F/rules-s7/<set>/`, after = `F/trials/<set>/frame-1/rules/`)
| rule | gval | gtrain | pdev |
|---|---|---|---|
| second-same-side | 2 -> 0 | 4 -> 0 | 2 -> 0 |
| key-change-unread | 2 -> 0 | 7 -> 0 | 2 -> 0 |
| clef-dropped-start | 0 -> 0 | 3 -> 0 | 0 -> 0 |
| gap-head-alone | 4 -> 4 | 11 -> 9 | 1 -> 1 |
- `gap-head-alone` is a weak signal: the 14 left are mostly cross-staff grupos read right (11 of their crops have 0 critical rows); the image (ledger lines) would be needed to make it a hard rule.
- Other families against run7's own scene-7 rules run (`trials/<set>/base-none`): unchanged but `spacing/rendering-position` +1 (gtrain, pdev: chopin variations p0016 l3 c1, the rescued octava; mean 0.49 against 0.5; its critical rows 1 -> 0) and `signs/sign-on-overlapped-head` gtrain 1 -> 0.

## 8. Pictures looked at
`F/look/<set>/*` (every row of the family), `F/octavas/look/ba_berceuse.png` (the "8" touching a fingering 5: rescued), `F/heads/pics/ss_rach_p0008_h170.png` (14 -> 15, right), `F/heads/pics/gap_mozart_p0003_h62.png`
(U -4 -> L 11, right; h58 L 12, truth 11), `F/claves/pics/ba_0021__l5.png` (two clefs and the 1b restored).

## 9. Left, and truths I doubt
- Heads: borderline places (small heads hanging from a line, ledger zones: chopin etudes p0095, liszt early p0031, liszt p0114, schubert impromptus p0046, rach p0009 / p0012), stacked hollow chords with a missing box (debussy p0103 B4,
  mozart pc3 p0005), small or worn heads with no box (liszt p0114, debussy p0236), far ledger heads (rach p0021 B1, p0033), non-notes taken as heads (a tempo text, a clave de fa dot, a turn), 3 reader rows (mozart klavierstucke p0144, rach p0028).
- Frame: repeat-start bars (the reader drops the bar at `lo`: sent to main for 3B.4.13; mozart sonatas p0122 the segmenter misses it after a key change), schubert sonatas_ii p0202 bars (4), octava extras (5) and 5 missing
  (4 perfect-est, rach p0014 never detected), key count off by one (beethoven p0361, rach p0003: a spurious flat), rach p0003 U clef cut by the image edge.
- Truths I doubt: debussy full_works p0103 l5 c2 (`bar` written twice; one bar printed); schubert sonatas p0072 l3 c3-4 and mozart sonatas p0207 l1 c2 (a clef printed before the crop's left bar line written in the crop, the truth itself says "unsure");
  beethoven piano_compositions_ii p0035 l1 c4 (a redonda printed between the staffs that the truth does not write).
- Sonnet 5.5 workers: 3 (octavas; sameside + gap; claves).
