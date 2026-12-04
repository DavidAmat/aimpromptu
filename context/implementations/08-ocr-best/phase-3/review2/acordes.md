# Review round 2, group `acordes` (Opus 5.5, 2026-12-04)

Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/` (fixed `.ann`, `before/` = the old truths, `<crop>.pair.png` =
crop above, new drawing below; zooms `*.z*.png`; detector `detect.py`, its output `flags.jsonl`, `list-sure.txt`, `list-check.txt`;
the checked sample crops in `sample/`). Nothing in the dataset folder, the engine, the prompts or the format was edited.

## 1. Per crop

| Crop | What was wrong (truth) | Fixed truth (changed lines) | State |
|---|---|---|---|
| `beethoven__sonatas_32__p0058__l5__c4` | The mano izquierda notes below the bass pentagrama were left out: the blanca chord Sol-Sol (G1 on the 3rd ledger space, G2 on the bottom line, stem down) under the first column, and the negra chord Fa# Fa# at the end of the compás (#F1 on the 4th ledger line, #F2 on the 1st ledger space, stem down; a stem with no gancho, seen on a larger crop) | `U: G4:8. up b1 L: G1,G2:2 dn F3,B3:4 up` and a new column `L: #F1,#F2:4 dn` before `bar` | fixed |
| `beethoven__sonatas_32__p0308__l7__c3` | **The ctx was wrong**: the mano izquierda changes to clave de sol in compás 2 and goes back to clave de fa only after the first chord of compás 4, so compás 3 is `L=treble`. Read in bass every L head was a wrong note. The first L chord has **3** hollow heads (D4, G4 on a line, B4 on a line), not 4: the touching hollow heads in thirds were counted as four (C5 A4 F4 D4 places); its signs are a bemol on D4 and a becuadro on G4 (Eb7 with the right hand Eb G Bb Eb). Second chord: bC4, F4, A4 | `ctx U=treble L=treble key=3b`; `L: bD4,nG4,B4:2. up`; `L: bC4,F4,A4:4 up` | fixed; accept with `--fix-ctx` |
| `brahms__works_2__p0019__l5__c4` | Every head of the mano derecha a third high (`#E4,nG4` for `#C4,nE4`, ...). The staff-lines tool placed the pentagrama one line low (see Cause) | the reading `roundA/read/sonnet-a` (it was right): `#C4,nE4`, `D4,F4`, `D4,F4`, `bC4,bA4`, `C4,A4`, `B3,bG4`, `B3,G4`, `bG3,bE4`; L unchanged | fixed |
| `chopin__archive__polonaises__p0091__l5__c8` | The final chord of the mano izquierda has 4 hollow heads C4 E4 A4 C5 (all on one side of the stem, 4 puntillos); the truth had 6 with invented D4 and F4 ("a cluster of seconds") | `L: C4,E4,A4,C5:2. up` | fixed |
| `chopin__archive__nocturnes__p0035__l4__c1` | The first chord of the mano derecha is one column of two units: negras C4 C5 with the stem up (puntillo) and blancas G4 B4 (both on lines, puntillo) with the stem down. The truth split it into two columns and read the blancas as F4 A4 C5 | `U: C4,C5:4. up G4,B4:2. dn L: #E2:8. up b1` (the column `U: F4,A4,C5:2. dn` removed) | fixed |
| `debussy__full_works__p0196__l1__c2` | At the start of each of the 4 grupos of semicorcheas the corchea with stem up (C6, G5) and the first semicorchea (B5, F5) are a second printed side by side on one vertical line (upper head left, lower head right): one column, two units. The truth wrote two columns | the reading `roundB/read/sonnet-a`: `U: C6:8 up B5:16 dn b1 X: F1:2. dn`, `U: G5:8 up F5:16 dn b2 L: ... X: ...` (4 places) | fixed. The sample's label `gancho-y-grupo-en-la-misma-nota` is wrong (two heads, not one head with two stems): reject that sample, or relabel |

Every fixed `.ann` prints `ok` with `lab.gold check`; every pair was checked zoomed in against the crop (head places, counts, columns).

**Crops to accept** (the orchestrator runs it; no `accept`/`reject` was run here):

```text
T -m lab.samples accept beethoven__sonatas_32__p0058__l5__c4 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/beethoven__sonatas_32__p0058__l5__c4.ann --gt "user review 2 + opus fix"
T -m lab.samples accept beethoven__sonatas_32__p0308__l7__c3 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/beethoven__sonatas_32__p0308__l7__c3.ann --gt "user review 2 + opus fix" --fix-ctx
T -m lab.samples accept brahms__works_2__p0019__l5__c4 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/brahms__works_2__p0019__l5__c4.ann --gt "user review 2 + opus fix"
T -m lab.samples accept chopin__archive__polonaises__p0091__l5__c8 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/chopin__archive__polonaises__p0091__l5__c8.ann --gt "user review 2 + opus fix"
T -m lab.samples accept chopin__archive__nocturnes__p0035__l4__c1 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/chopin__archive__nocturnes__p0035__l4__c1.ann --gt "user review 2 + opus fix"
T -m lab.samples accept debussy__full_works__p0196__l1__c2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/debussy__full_works__p0196__l1__c2.ann --gt "user review 2 + opus fix"
T -m lab.samples reject "debussy__full_works__p0196__l1__c2#gancho-y-grupo-en-la-misma-nota" --why "two heads a second apart (two voices, two stems), not one head with a gancho and a grupo"   # optional: the crop then has no sample
```

**Drawing faults for the render group** (not edited here):

1. **Printed signs are not drawn as printed.** The engine prints signs by its own rule (`engrave/layout.py` `_accidentals`, rule spell.10)
   instead of the signs of the `.ann`. It drops courtesy signs: `nC4` in key 0 (beethoven p0058), `nG5`/`nG4` in key 3b and, in the old
   truth, `bE2` in key 3b (beethoven p0308). It adds signs the print does not have: brahms p0019 draws ♭ on the 5th and 7th chords, the
   nocturne p0035 draws ♮ on every later D3. 08-handoffs (G4) says this is on purpose, but the user takes it for a truth error: "te has
   dejado el b del Do de abajo" (p0308) was a ♭ in the truth that the drawing left out. Proposal: on a printed sheet, draw exactly the signs
   of the `.ann`, no more, no fewer.
2. **A grupo across two pentagramas drawn as two beams** (debussy p0196, grupos `b5` and `b6`: one beam above the middle pentagrama with
   stems down to the third one in the print; the drawing gives the L units and the X units a beam each).
3. Small: in debussy p0196 the gancho of the corchea C6 (stem up) touches the B5 head of the second under it; the print keeps a gap. The
   side of the two heads of the second (upper left, lower right) is already right.

## 2. Cause (two Sonnet readings + a Sonnet check)

| Crop | Readings | Why |
|---|---|---|
| beethoven p0058 | a: no low notes; b: the Sol-Sol blanca right, no Fa#; check took a | Heads 3 or 4 ledger lines below the pentagrama, near the bottom edge of the crop, next to `fp` text: taken for the línea below or left out. `lines` gives nothing below the five lines, and no step of the prompt asks to count the ledger lines under the bottom pentagrama to the crop edge. |
| beethoven p0308 | both read in clave de fa; a 4-head chord, signs placed by guess (both wrote `# unsure`) | The prompt says CTX "wins over CONTEXT", and CTX missed the clef change of compás 2 (the finder's ctx). Neither reading looked at LINEA for a clef before the crop. Then the hollow heads in thirds (low-resolution print, slanted ovals that touch) were counted as 4; three puntillos for "four heads" did not raise a doubt. `lines` also found only the lower pentagrama (the top line of the upper one was too faint), so the readers counted by eye. |
| brahms p0019 | a right, b a third high; check took b | **The staff-lines tool again.** `find_lines` takes rows with more than 45 % dark pixels: the top line (139.5) merged with the two líneas gruesas above it into one thick run (124 to 158) and was dropped; the row of C4 ledger lines under 7 of the 8 chords (261, 58 % dark) was taken as the fifth line. The pentagrama came out as 163.5 to 261, one line low, and every head was named a third high. Reading b and the check trusted the numbers. The crop was in the staff re-check of round 1 (`staffcheck/todo.txt`), and the Sonnet re-check passed it as right. The `warnings` of the tool did not exist yet at reading time; today the tool warns ("a line at y 142.5 is one space beyond"). |
| polonaise p0091 | a: B3 D4 F4 A4 C5 (5 heads); b: C4 D4 E4 F4 A4 C5 with `# unsure: a tight cluster of seconds`; check took b | Five or six touching hollow slanted ovals look like a zigzag whose strokes can be counted as more heads. Neither used the rule that settles it: heads on one side of a stem are never a second apart (a second puts one head on the other side). b even wrote "cluster of seconds" with all heads on one side. The same error as round 1 ("a chord of 5 heads that has 3"), as the user says. |
| nocturne p0035 | a: two columns, blancas F4 A4 C5; b: one column, blancas G4 B4 right, negra D4 for C4; check took a | One column with filled heads on the left of a stem up and hollow heads on the right of a stem down (the two stems close together): reading a took the hollow heads, which stand further right, for the next column, and counted three hollow heads where two touching heads on lines stand (each crossed by a line through its middle). |
| debussy p0196 | a: one column (right); b: two columns; check took b | The two heads of a second overlap sideways by less than half a head (they stand on a diagonal), so the "half of the narrower head" rule, which the prompt states first, says two columns; the exception for seconds comes after it and does not say it wins. The finder had even labelled the crop "one head with a gancho and a grupo". |

Pattern: in 5 of 6 crops the two readings disagreed exactly on the error and the Sonnet check chose the wrong one 4 times (p0058, brahms,
polonaise, debussy). The checker does not apply a structural test (seconds on one side of a stem, puntillo count, the five long lines);
it seems to prefer the reading with more heads or the one that agrees with the tool's numbers.

## 3. Prompt rule (for `transcriber.md`)

In **Input**, after the `CTX` bullet:

> Before you start, look at `LINEA` from its left edge to the green frame: a clef printed on a pentagrama there (also a small clef at the
> end of a compás) is in force in the crop unless another clef cancels it. When `CTX` disagrees with what `LINEA` shows, write the clef
> that `LINEA` shows in line 2 and add a comment line `# ctx: L=treble from LINEA (clef in compás 2)`.

In **step 2** (Measure the lines), after "never by counting lines by eye":

> Check the numbers before you use them: the five lines of a pentagrama cross the whole crop, also at the left and right edges where no
> note stands. A row of ledger lines under many heads, or a línea gruesa next to the pentagrama, is not a line. If one of the five numbers
> is a row that stops between the notes, or a long line one space beyond is missing from the five, the numbers are shifted by one line and
> every head would be read a third off: zoom on the left edge and count the five lines yourself.

In **step 4** (Zoom), a new bullet after the ledger-line bullet:

> - **every chord** (scale 4 to 6): count its heads one by one, top to bottom, and name each from the lines of its own pentagrama
>   (count lines and spaces from the nearest of the five; count ledger lines outwards one by one, down to the edge of the crop: a head on
>   the 3rd or 4th ledger line below is still a note of that pentagrama). Heads on the same side of a stem are always a third or more
>   apart: a **segunda** (Re and Mi) always puts one head on the other side of the stem. So a column of heads all on one side of the stem
>   holds no seconds; if your list has seconds there, you counted one oval twice: count again by the thick edges of the ovals. Hollow
>   heads a third apart touch and form a zigzag; a head on a line has the line through its middle.

In **Columns**, replace the second bullet ("Heads a second apart ...") by:

> - Heads a **segunda** apart (Re and Mi) printed side by side, touching, are **one column**, also when they overlap by less than half a
>   head (they stand on a diagonal): this rule comes before the rule of half a head. One unit when they share a stem; two units when each
>   has its own stem (one up, one down, on the same vertical line): `U: C6:8 up B5:16 dn b1`.
> - Filled heads and hollow heads printed together on two stems of one vertical line (negras with the stem up, blancas with the stem down,
>   heads on either side of the stems) are **one column** with two units: `U: C4,C5:4. up G4,B4:2. dn`, not two columns.

In the **Check list**, a new item after 3:

> 4. For each chord: the number of heads you wrote is the number of ovals you counted at zoom; no two heads of one unit a second apart
>    unless the print puts one on the other side of the stem; with puntillos, every head has its dot (a head in a space at its height, a
>    head on a line in the space above) and no dot is left without a head; every head below or above the pentagrama has its ledger lines.

For the **Sonnet check** prompt (the comprobador): "When the two readings differ on a chord, decide with the structural tests above
(seconds on one side of a stem, puntillos, the five long lines, the clef in LINEA), not by the number of heads or by the `lines` numbers."

## 4. Format or engine change

- Format: none. (Section 4 already puts the rule of seconds before "In every other case"; only the prompt's short form lost that order.)
- **Tool** (`lab/prompts/images.py` `find_lines`, not edited here): take the staff lines from rows dark over at least 80 % of the width
  (the peak of each run), not from runs over a 45 % threshold, which merge a línea gruesa with the top line and accept a row of ledger lines
  as a line. `strict_lines` in `detect.py` does this and gives the right pentagrama on brahms p0019. The tool also finds fewer pentagramas
  than the ctx names on 305 of 1 423 crops (no names given then).
- Engine: the two drawing faults of section 1 (signs as printed, a grupo across two pentagramas).

## 5. Detector

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/acordes/detect.py` (run from `aitu-backend` with
`PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python <path>/detect.py [--all] [--out flags.jsonl]`, about 1 minute).
Signals over the truths, the two readings of each crop (`runs/phase3/{roundA,roundB,test,testB,batch1,pilot}/read/`) and the crop images:

| Signal | What | Unreviewed crops flagged (of 1 184) | Checked by hand | Real errors |
|---|---|---|---|---|
| `cluster` | a unit with 2 or more seconds, or 3 heads by step | 4 | 4 | **4** |
| `ctx-clef` | the crop before it in the same línea ends with a clef that differs from this crop's ctx | 2 | 2 | **2** |
| `reads-shift` | the two readings give one pentagrama the same heads a second or a third apart | 4 | 2 | 0 |
| `lines-shift` | `find_lines` differs from the strict search (≥ 80 % dark rows) by ≥ 0.4 space | 48 | 2 (+2 with reads-shift) | 0 |
| `split-voices` | consecutive columns, opposite stems, heads within a second or inside the unit before, at most one on a grupo | 59 | 2 | 0 |
| `reads-count` | the two readings differ in the head count of a chord | 22 | - | - |
| `reads-split` | the two readings differ in the number of columns | 30 | - | - |
| `lines-warn`, `lines-missing` | the tool's warning / fewer pentagramas than the ctx | 106 / 255 | - | (weak) |

On the 6 crops of this group (old truths, `--all`): polonaise `cluster`+`reads-count`, brahms `lines-shift`+`lines-warn`+`reads-shift`,
nocturne and debussy `split-voices`+`reads-split`; p0308 only `lines-missing` (its compás 2 is not in the dataset, so `ctx-clef` cannot
see the clef change); p0058 nothing.

**Real errors found among the unreviewed crops** (`list-sure.txt`; read at zoom, not fixed here, for the next round of fixes):

| Crop | Truth | What the print shows |
|---|---|---|
| `schubert__klavierstucke_ii__p0046__l7__c10` | `U: C5,D5,E5,F5,G5,A5,D6:2 up D4,F4,A4:2 dn` | upper unit D5 F5 A5 D6 (C5, E5, G5 invented) |
| `schubert__klavierstucke_i__p0072__l2__c4` | `U: B3,C4,D4,E4,A4:2 up` | C4 E4 A4 (B3, D4 invented) |
| `schubert__impromptus_moments_musicals__p0009__l6__c3` | `U: G3,C4,D4,E4,F4,G4,A4:2 up` | G3 C4 E4 G4 (D4, F4, A4 invented) |
| `debussy__full_works__p0374__l4__c2` | `U: B3,C4,D4,E4:2. up` | C4 E4 (B3, D4 invented) |
| `chopin__archive__etudes__p0052__l5__c2` | `ctx ... L=treble` | L changed to clave de fa in compás 1: every L head of the crop misnamed |
| `liszt__dances_for_piano_i__p0014__l3__c2-4` | `ctx U=treble ...` | U changed to clave de fa in compás 1: every U head of the crop misnamed |

**Estimate.** 12 unreviewed crops checked at zoom: 6 real errors, all in `cluster` and `ctx-clef` (6 of 6); 0 of 6 in `reads-shift`,
`lines-shift` and `split-voices` (the readings or the round-1 staff re-check had already resolved those). In the user's review this kind of
error was 6 of about 241 reviewed crops (2.5 %, plus 1 in round 1). So about **2 % of the unreviewed crops (20 to 30 of 1 184)** likely hold
a chord or pitch error of this kind; the sure signals give 6 of them; the rest hide mostly in the 106 crops of `reads-count`, `reads-split`
and `split-voices` (`list-check.txt` holds the 146 crops with any of the medium signals), at a low precision (my guess 10 %). Recommended:
fix the 6 of `list-sure.txt` now (one Opus agent), and send `reads-count` + `reads-split` + `split-voices` (106 crops) to the Opus
render-and-compare check with the structural tests of section 3.
