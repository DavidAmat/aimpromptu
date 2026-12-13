# 08. Phase 3B.4.13 (round 3): puntillos and alteraciones: notes of the supervisor

Brief: `08-phase3B.4-briefs/3B.4.13.md`. Plan: `08-plan-phase-3B.md` 7.11. Base: scene-7, reader only (`/mnt/ssd2/aimpromptu/ocr/granular/scene7/<set>/`).
Code: `aitu-backend/ocr/lab/granular/fix/signs/` (trace, draw, rules), `fix/puntillos/` (step, rules), `reader/read.py` (switches). Data: `/mnt/ssd2/aimpromptu/ocr/granular/fix/signs/`.

## 1. The trace (2026-12-13)

`python -m lab.granular.fix.signs.trace --set X` (critical `head:sign` / `head:puntillos` rows of scene-7's readings, `reader.causes.Causes` against the perfect scene, and a sub-cause from the
línea scene around the read head) -> `fix/signs/trace/<set>.json`; `python -m lab.granular.fix.signs.draw --set X` -> `fix/signs/pics/<set>/NNN-<kind>-<crop>.png` (3x, heads green / the row's head red,
alteraciones blue with kind, head and score, puntillos magenta with their head, dropped items grey). Counts equal scene-7's `measure.json`: gval 5 / 7, gtrain 52 / 50, pdev 7 / 15 (puntillo / sign).
Every picture was looked at (sheets of 4 to 6); the sub-cause below is mine from the picture, checked against the scene items. pdev and gtrain share crops (pdev seen pages): the same row can be in both.

### 1.1 Puntillos (critical rows gval / gtrain / pdev = 5 / 52 / 7)

| Sub-cause | gval | gtrain | pdev | Crops (examples) | Where |
|---|---|---|---|---|---|
| P1 dot of the ignored stem: a head of a grupo member with a second plain stem (a negra / blanca of another voice, often hollow); the dot is that stem's, the format does not write it (format 4.1), the reader gives it to the grupo unit | 3 | 16 | 5 | chopin nocturnes p0088 l1 c4, p0092 l1 c2 / l3 c1, variations p0032 l3 c4, p0016 l1 c2, rachmaninoff preludes p0094 l2 (L), p0107 l6 c1, etudes p0044, liszt p0022 | reader (scene's dot is right; its owner unit is wrong) |
| P2 the dotted head is put in another unit (another voice's head merged into a chord, or a chord split) | 1 | 17 | 0 | rachmaninoff preludes p0094 l2 c1 / c1-2 (X: the upper voice A4:8. merged into the 16th chord, 15 rows), debussy p0297, mozart p0083, liszt p0035 | units (3B.4.12's family) |
| P3 dot of a repeat bar taken as a puntillo | 0 | 2 | 1 | mozart klavierstucke p0105 l5 c1, chopin waltzes p0073 l1 c6 | detector (its `repeat-dots` rule missed them) |
| P4 dot printed far right (Debussy's print, 1.5-2 spaces) missed / dropped `no-head` | 0 | 11 | 0 | debussy p0196 l1 c2 (9), p0193, p0218 | detector |
| P5 a speck or a piece of a small head taken for a dot | 1 | 3 | 0 | liszt rhapsodies p0007 l3 c2, p0006 l1 c3 (2), beethoven p0173 | detector |
| P6 double dot with no head (dots 0.85 space under the head's height) | 0 | 1 | 0 | rachmaninoff concerto 3 p0012 l2 c2 | reader (DOT_DY_SS) + order |
| P7 / P8 head not matched (estimated), other | 0 | 2 | 1 | preludes op28 no20 p0001 l3 c1, schumann p0103 l2 c3 | - |

### 1.2 Alteraciones (critical rows gval / gtrain / pdev = 7 / 50 / 15)

| Sub-cause | gval | gtrain | pdev | Crops (examples) | Where |
|---|---|---|---|---|---|
| A sign printed and not detected (dense chord, broken or faint print, touching a stem / slur / ledger lines, small naturals of a run) | 2 | 18 | 3 | beethoven p0239, p0058, p0173; liszt p0013, p0031, p0114; liszt_ii p0021 c7 (3); mozart p0076; rachmaninoff c3 p0025, p0027, p0028; schumann p0083, p0103, p0101 | detector |
| B sign of a small note detected and dropped by the size rule (`det/alteraciones/rules.py` SIZE is the normal-size range) | 1 | 6 | 4 | liszt rhapsodies p0025 l3 c3 (2), p0109, p0114 (2), liszt_ii p0012, p0007 | detector rule |
| C sign and head in different pentagramas (head on ledger lines between the staffs; the sign has no `head`): the reader only looks in the sign's pentagrama | 0 | 2 | 1 | brahms works_2 p0036 l5 c3, liszt early p0031 l4 c1 | reader |
| D sign given to the wrong head of a dense chord or a second (staggered signs; a flat's box overlapping the left head; the scene's `head` is the neighbour) | 2 | 12 | 6 | rachmaninoff c3 p0008 l5 c4 (2), p0028 l2 c2 (2); debussy p0077, p0201 (2), p0412; brahms p0122; paganini p0001 (2); beethoven p0349; mozart p0076 | reader |
| E extra sign: a piece of an arpegio (3), a fingering "2" read as x (1), a far sign across a bar line or past another sign (2), a sign by an ornament (1) | 1 | 7 | 1 | liszt_ii p0021 c3-4 (2), p0081; mozart sonatas p0170; beethoven p0361; rachmaninoff c3 p0021; debussy p0236; schumann p0049 | detector / reader |
| F wrong kind (natural read as sharp, flat as natural) | 1 | 2 | 0 | debussy p0125, liszt p0005, rachmaninoff c3 p0025 | detector |
| G no sign visible where the truth has one, or a sign above the note (truth suspect) | 0 | 3 | 0 | mozart klavierstucke p0028 l5 c4 (an editorial "(b)" above the note: not "before" it), beethoven p0406, debussy p0207 | truth? |

### 1.3 What to fix (largest general causes first)
1. P1 (24 rows): the format's rule as a post hoc step on the dots (a puntillo of a grupo member's head that has a second plain stem goes with that stem when the grupo's beams do not need it: no neighbour member with more líneas gruesas).
2. D + C + E-across-bar (about 20 rows): the reader's sign assignment (another pentagrama; never across a bar line; a sign overlapping a head is not that head's).
3. B (11 rows): small signs dropped by the size rule.
4. E arpegio (3), P3 repeat dots (3).
A (detector misses, 23 rows) and P4 (Debussy's far dots, 11) need a detector change: after the above.

### 1.4 Truth rows I think wrong (never edited)
- P1 against the format (format 4.1: a puntillo of the ignored stem is not written; "a puntillo of the grupo itself ... the next note then has a short línea gruesa"): the truth writes the other voice's dot on the grupo unit where no neighbour has a short línea gruesa: gval beethoven sonatas_32 p0216 l9 c1 `#F4:16.` (grupo 16. 16 16), p0218 l2 c3 `G3:16.` (16. 16), chopin piano_concerto_1 p0011 l1 c3 `nA2:8.` (a hollow head: the dot is the blanca's; grupo of six 8ths); gtrain brahms works_2 p0072 l2 c2 `B4:16.` (16. 16 16). Other truths of the same case do not write it (chopin nocturnes p0088 l1 c4 says so in a comment).
- mozart klavierstucke p0028 l5 c4 `bA5`: the flat is printed in parentheses above the note (editorial), not before it.

## 2. What was changed (3 Sonnet 5.5 workers, checked by the supervisor with the trial's measure.md and a picture each)

| Change | Path | Switch | Cause |
|---|---|---|---|
| Dot of the ignored stem dropped (grupo member's head with a second plain stem, no neighbour member with more líneas gruesas) | `fix/puntillos/step.py` (`Cfg.p1`) | `ON`, `Cfg` | P1 |
| Repeat-bar dots dropped (a pair in the two middle spaces by a bar; a third dot or two heads of their own keep them) | `fix/puntillos/step.py` (`Cfg.p3`) | `ON`, `Cfg` | P3 |
| Small signs dropped by the size rule: kind by the alteraciones network on enlarged tiles (1.35 / 1.7 / 2.0, best >= 0.6, 2 zooms >= 0.3), small size range (height 0.5, width 0.8 of the normal minimum) | `fix/signs/small.py` | `ON`, `Cfg.on` | B |
| Arpegio as a solid wavy column or a long run (score <= 0.65) | `fix/ornament/step.py` `Cfg.c_tall` (default False), `fix/ornament/arpegio2.py` | `c_tall` | E |
| Reader: a sign takes a head of the neighbouring pentagrama (gap <= 1.0, dy <= 0.5) when none in its own | `reader/read.py` | `SIGN_OTHER_PENT` | C |
| Reader: a sign with no scene head farther than 2 spaces needs a chain of staggered signs to the head (a key-signature flat left in the alteraciones takes no head) | `reader/read.py` | `SIGN_NOHEAD_FAR` | E |
| Reader: a sign overlapping a head's box by more than 0.2 space is not that head's | `reader/read.py` | `SIGN_OVERLAP`, `SIGN_OVERLAP_MIN_SS=-0.2` | D |
| Reader (asked by 3B.4.14 via the orchestrator): the left-edge bar of a crop that starts the línea is written when it is repeat-start / repeat-both after a clef or the armadura | `reader/read.py` `repeat_start()` | `BAR_REPEAT_START` | bar |
| Tried and left off: `SIGN_NO_BAR` (no sign crosses a bar in scene-7: no effect), `FLAT_BOWL` (no effect), `SIGN_GAP_COST` (breaks rachmaninoff sonatas p0107 at w >= 0.2), `SIGN_TOUCH` (gtrain sign rows 50 -> 99), `p1_ink` (gtrain 294 -> 297: breaks debussy p0196, schumann p0103), `p1_hollow` (adds nothing) | | off | |

All in one chain: `fix/signs/chain.py:apply` (puntillos -> small -> arpegio) + the reader flags (`chain.FLAGS`, `chain.set_reader_flags()`); command in its docstring. Every switch off = scene-7 byte for byte
(`trials/<set>/ident`: `diff -rq` of `.ann` + `.boxes.json` against `scene7/<set>/reader`: 0 on the three sets). Tests: `test_granular_fix_signs_{puntillos,small,reader}.py` + reader / ornament tests: 179 passed (CPU).

## 3. Numbers against scene-7 (`trials/<set>/all/measure.md`; accuracy / intra / notas, critical, crops better / worse)

| Set | scene-7 | all | puntillo rows | sign rows | bar:missing |
|---|---|---|---|---|---|
| gval | 0.9000 / 0.9930 / 0.9916, 35 | 0.8947 / 0.9927 / 0.9919, **34** (3 / 3) | 5 -> 5 | 7 -> 6 | 2 -> 2 |
| gtrain | 0.8022 / 0.9850 / 0.9818, 308 | 0.8224 / 0.9864 / 0.9838, **277** (21 / 1) | 52 -> 36 | 50 -> 37 | 8 -> 6 |
| pdev | 0.8045 / 0.9890 / 0.9821, 70 | 0.8571 / 0.9910 / 0.9848, **59** (9 / 0); bench 451 -> 392 | 7 -> 1 | 15 -> 11 | 2 -> 1 |

Worse crops: gval beethoven p0216 l9 c1, p0218 l2 c3, chopin piano_concerto_1 p0011 l1 c3; gtrain brahms works_2 p0072 l2 c2: all four are the truths of 1.4 that write the ignored stem's dot (against the format).
Per part (worker trials `p-p1`, `p-p3`, `small3`, `all3`, `arp7`, `rep`): P1 gtrain -14 / pdev -5; P3 gtrain -2 / pdev -1; small signs gval -1 / gtrain -4 / pdev -3 (7 restored, all right); reader sign switches gtrain -6 / pdev -1; arpegio gtrain -3; repeat-start gtrain -2 / pdev -1.
Time: the steps change 8 / 18 / 9 líneas (gval / gtrain / pdev); the network runs only on a línea with a small-sign candidate (0.1-0.4 s, 1 s to load), else under 1 ms; whole gval trial 62.8 s with reading and rules.

## 4. Rule checks (all outputs, `--rules`; scene-7 -> all)
`puntillos/puntillo-ignored-stem` gval 6 -> 0, gtrain 17 -> 0, pdev 5 -> 0; `puntillos/puntillo-repeat-dots` 0 / 2 / 1 -> 0; `signs/sign-across-bar` 0 -> 0; `signs/sign-on-overlapped-head` gtrain 1 -> 0; `signs/sign-without-ink` 0 -> 0;
hard rule 4 (`adornos/puntillo-pentagrama`, `puntillo-size`, `puntillo-over-head`) unchanged (gtrain puntillo-over-head 2 -> 2); `ornament/alteracion-of-ornament` 0 -> 0.

## 5. Left
A (signs printed and not detected: 23 rows, dense chords, broken prints, signs touching stems / slurs) and P4 (Debussy's far dots, 11 rows) need a detector change; D (dense chords / seconds) is ambiguous
with the scene's items (the same geometry has opposite answers: rachmaninoff c3 p0008, paganini p0001, debussy p0412); P2 (17 rows) belongs to the units (3B.4.12). `SIGN_NO_BAR`, `FLAT_BOWL` stay off.
