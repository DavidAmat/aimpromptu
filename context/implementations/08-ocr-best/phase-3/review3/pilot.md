# Review round 3: Sonnet 5.5 pilot on 5 high-risk crops (Opus 5.5 supervisor, 2026-12-04)

Only AI agents read this file. Question: does Sonnet 5.5 with the merged `transcriber.md` (rounds 2 and 3) read well enough to re-run
the risky part of the dataset, or is Opus 5.5 needed? Nothing committed, no accepted `.ann`, no engine file and no prompt touched.

Files (all under `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/pilot/`): `crops.txt`, readings `read/{a,b}/`, the readers' zooms
`work/{a,b}/`, my annotations `supervisor/<crop>.ann` (all `lab.gold check` ok), my zooms `supervisor/work/<crop>/`, drawings
`supervisor/draw/` (`sup__*` = mine; `truth__*`, `a__*`, `b__*` = the wrong ones), verdicts for the user `verdicts.json` (Spanish).

## 1. Result

| Crop | Risk class | Truth | A | B |
|---|---|---|---|---|
| `chopin__archive__fantasia-berceuse-barcarolle__p0027__l4__c1` | `columnas:adorno-otra` | **wrong** (risk class) | right | right |
| `chopin__archive__preludes__p0052__l5__c3` | `adorno-tamano:missing-small-4+` | **wrong** (risk class) | right | right |
| `debussy__full_works__p0397__l2__c4` | `notas-duplicadas:B` | right | **wrong** (sign) | right |
| `schubert__klavierstucke_i__p0023__l6__c4` | `columnas:colgando` | right | **wrong** (ledger) | **wrong** (ledger) |
| `schubert__klavierstucke_i__p0072__l2__c4` | `acordes:cluster` | right (Opus fix of today) | right | **wrong** (risk class) |
| **Right** | | **3 / 5** (2 / 4 of the Sonnet round-1 truths) | **3 / 5** | **3 / 5** |

Sonnet readings right: **6 of 10**. Readings that made the error of the crop's risk class: **1 of 10** (B on the cluster). The new
round-2/3 rules work: both readings fixed the two truth errors (column of a nota de adorno over the other hand; a run of small notes).
The 4 wrong readings fail on basic reading, not on the risk class.

## 2. Per crop

### chopin fantasia p0027 (adorno-otra)
Print: 6#, first compás of the línea; nota de adorno chords `D4,F4,A4`, `B4,G5`, `A4,F5` (gr/, heads 15-21 px against 28); the third
sits over the L `B3:16` (centres x 949.5 and 948, full overlap).
- **Truth**: `L: B3:16` in its own column, then `U: A4,F5:8 up gr/` in the next. Format test 4 ("over a head of another pentagrama (more
  than half) it shares that column") says one column. Error of the risk class. The truth predates the round-2 ordered tests. **The drawing
  is pixel-identical** to the right one (the engine puts the nota de adorno just before its main note either way): the error is only in
  the text, so the user will not see it on the page.
- A, B: right (B's plain `b4` counts equal A's explicit `0/2 2/1 1/1 1/0`).

### chopin prelude p0052 (missing-small-4+)
Print: a free run of 13 corcheas under one línea gruesa, heads 19-21 px against 26-27 (0.75), clef change to bass inside the run.
- **Truth**: no `sm` on the 13 units. Error of the risk class; the rule ("every clearly small head ... also in a run beamed like normal
  notes", "a free run of more than 8" = `sm`) came in round 3.
- A, B: right (`sm` on all 13; columns with the L E2/C3/A3 decided by overlap, same as the truth).

### debussy p0397 (notas-duplicadas:B)
Print: three pentagramas; U two voices `#C5:4 up` and `#C4:4 dn`, then repeated C5 / C4 corcheas; L `#F3,C4:8 dn` then `F3,C4:2.`
(the L C4 is natural, a D7 under the U C#). The class flags U C4 and L C4 in one column; they are two notes (C# and C), not one printed
twice, and no reading merged them.
- Truth: right. B: right (adds `dn`, allowed).
- **A**: `#F3,#C4:8 dn`. One sharp only, 72 px tall, its two bars at y 387 and 410, centre 399 = F3 (C4 is at 350, above the sign's
  top at 361). Rule present but not followed: "A sign belongs to the head at the height of its centre ... even when the music suggests
  another note". Likely pulled by the U `#C4` in the same column. Not the risk class.

### schubert p0023 (colgando)
Print: U `D5:2 up` + `G4:8. dn`/`A4:16`, `B4:4.`, `D5:8. up`/`#C5:16`, colgando `G4:8 dn` (65 px from the left column, 80 from the
right: its own column); L `E4:2 up` + `A3:2. dn`, then `D4:8. up` / `E4:16 up`.
- Truth: right.
- **A and B** (the same error): last L semicorchea `D4` instead of `E4`. The head (centre y 372.5) sits on the 2nd ledger line above
  the bass pentagrama (E4 = 369.5); a filled head hides that ledger line except two short stubs at its sides, and the C4 ledger runs
  under it. Both readers zoomed on the pair (`work/a/.../z2.png`, `work/b/.../z2.png`) with a box that **cut off the pentagrama**, saw
  "one ledger line under each head" and read both heads as D4. Rules present but not followed: "count the ledger lines from the
  pentagrama outwards", "A head's place is decided by its centre y against these numbers"; unclear: "a ledger line through its middle =
  on that line" does not say that under a filled head the line shows only as stubs. Not the risk class (both readings put the colgando
  right). Two readings agreeing on a wrong head: a two-Sonnet consensus would have accepted it.

### schubert p0072 (cluster)
Print: U hollow chord `C4,E4,A4:2 up` in a blurred scan: the white of E4 and of C4 is cut in two by the line through them (5 white
pieces for 3 heads); L 16ths A1 to E3 plus `A3:8 dn`, all right in the three files.
- Truth (Opus fix) and A: right.
- **B**: `C4,D4,E4,F4,A4:2. up`: the two split heads counted as four (seconds on one side of a stem) and a puntillo that is not printed
  (probably to fill the compás). Rules present but not followed: "in a blurred scan its white shows as two small pieces ... one head, not
  two", "Seconds on one side mean an oval counted twice", check list 3 "no two heads of one unit a second apart". B zoomed five times on
  the chord (`work/b/.../z1,z4,z5`) and still counted the pieces. The validator says `ok` to a unit with three adjacent seconds. Error of
  the risk class.

## 3. Errors by cause

| Error | Readings | Rule in `transcriber.md` | Risk class? |
|---|---|---|---|
| Head on the 2nd ledger line read one step lower | A, B (p0023) | present, not followed (zoom box without the pentagrama; centre y not checked); unclear for a filled head hiding its ledger line | no |
| One sharp given to two heads | A (debussy) | present, not followed ("even when the music suggests another note") | no |
| Split hollow heads counted twice + invented puntillo | B (p0072) | present, not followed (three sentences say it); the validator does not catch it; "the figures fill the compás" may invite the puntillo | yes |
| Nota de adorno not sharing the other hand's column | truth (fantasia) | present now (test 4); the truth is older | yes |
| Run of 13 small heads not `sm` | truth (prelude) | present now (round 3); the truth is older | yes |

## 4. Sonnet 5.5 or Opus 5.5 for the re-run

Facts:
- This pilot (hard crops, new prompt): Sonnet 5.5 high **4 of 10 readings wrong (40 %)**; the risk-class rules followed in 9 of 10.
  Two Sonnet readings agreed on 3 crops, **1 of the 3 agreements wrong** (p0023). Truth (round-1 Sonnet, old prompt) against a new
  reading: their errors did not overlap on any crop (every truth error was fixed by both readings; every reading error was absent from
  the truth).
- Phase 3 pilot (60 ordinary crops): fully right Opus high 50/60, Sonnet high 44/60 (error 17 % vs 27 %); wrong agreements Sonnet +
  Opus 0 of 39, Sonnet + Sonnet 4 of 34. Batch 1 judges: 54 differences for Sonnet, 68 for Opus. Phase 2 early data: exact samples Opus
  0.737 vs Sonnet 0.500, heads equal (0.98 / 0.99), Sonnet loses on `gr`/`sm` and hard grupos.
- Risk summary: tier A 99 crops (p >= 0.5, about 77 wrong), tier B 23, tier C 346 (about 26 wrong).

Estimate of the error rate per crop of one high reading with the current prompt: **Sonnet 5.5 about 35 % on tier-A crops (this pilot
40 %, n = 10) and 25 % on ordinary ones; Opus 5.5 about 20 % on tier A and 15 % on ordinary ones** (pilot 17 %, and the Phase-2 fact
that two Opus readings of 8 hard crops agreed fully in only 2). Neither is safe alone; what makes the truth safe is two readings with
uncorrelated errors plus an Opus judge on the differences.

Recommendation:
- **Tier A (99 crops) and tier B (23)**: one new **Sonnet 5.5 high** reading per crop, `gold.py diff` against the **current truth**
  (its errors are the risk class, the new reading's errors are basic slips: uncorrelated in this pilot), and an **Opus 5.5 judge** on
  every difference (zoom 6-8, diff list, no base). Opus only judges (median 37 k tokens), pool of 2. If the user accepts more Opus, the
  stronger option is Sonnet + Opus readings with an Opus judge (0 wrong agreements of 39 in the pilot); two Sonnet readings with no
  Opus is not enough (wrong agreements 1 of 3 here, 4 of 34 in the pilot).
- **Tier C (346)**: the same protocol (one Sonnet reading against the truth, Opus judge on the differences) when there is quota; else
  leave it for now (about 26 wrong expected, 8 %).
- Before the run: the three prompt changes below and the validator warning; then 5 more crops as a check.

## 5. Prompt changes (proposed, not applied)

1. **Ledger lines** (step 4, first bullet). Replace "every head on or near a ledger line: count the ledger lines from the pentagrama
   outwards, down or up to the edge of the crop (a head on the 3rd or 4th ledger line is still a note of that pentagrama);" with:
   "every head on or near a ledger line: the zoom box includes the outer line of the pentagrama; count the ledger lines from it
   outwards (a head on the 3rd or 4th is still a note of that pentagrama). A filled head hides the ledger line through it: only two
   short stubs show, left and right, at its mid-height: it is on that line. Then check its centre y: one ledger line every space beyond
   the outer line given by `lines`."
2. **One sign, one head** (step 4, sign bullet). Replace "**A sign belongs to the head at the height of its centre**" with "**A sign
   belongs to one head only, the one at the height of its centre**" and "even when the music suggests another note" with "even when the
   music or the other pentagrama suggests another note".
3. **Split hollow heads and invented dots** (step 4, chord bullet). After "one head, not two." add: "Pair each white piece just above a
   line with the one just below it before you count." Check list 5: replace "The figures of each pentagrama fill the compás." with "The
   figures of each pentagrama fill the compás; when they do not, look again, but never add a head, puntillo or línea gruesa you did not
   see."

Tool proposals (outside the prompt): `lab.gold check` warning `chord-seconds` when one unit holds three or more heads with two adjacent
seconds (B's cluster passed `ok`); `images.py lines` prints the y of ledger lines 1 to 4 above and below each pentagrama with their
note names, so a ledger head is read from numbers like the others.
