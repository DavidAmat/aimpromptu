# 08 Phase 3, review round 2: group `figuras-y-alteraciones` (Opus 5.5 subagent, 2026-12-04)

Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/figuras-y-alteraciones/` (`before/` = the truth before the change,
`<crop>.ann` = the fixed truth, `<crop>.pair.png` = crop above, drawing below, `detect.py`, `suspects.csv`, `check/` = pairs of
the crops checked for the detector). Nothing in the dataset folder was changed; nothing was accepted or rejected.

## 1. Per crop

| Crop | What was wrong | Change | State |
|---|---|---|---|
| `debussy__full_works__p0142__l4__c3` | Truth: L, second grupo, first chord: the sign before B3 is a becuadro (left stroke up, box, right stroke down into the `#` of D4 and the top staff line), read as a bemol. The "propagation" to the later grupos is the drawing: it carries the bemol through the compás. | `#E3,bB3:8 dn b6` → `#E3,nB3:8 dn b6` | fixed. Drawing fault left: the becuadro (and the printed `nD4` of the third grupo in U) is not drawn, because B and D are natural in 1# (see section 4) |
| `chopin__archive__rondeaus__p0038__l4__c1` | Truth: U grupo E5 + A4: the short second línea gruesa on the left of the A4 stem end (at the height of D4) was written as a head (`D4,A4:8`). | `U: D4,A4:8 dn b1` → `U: A4:16 dn b1` (plain form: 2/0, short línea gruesa on its left) | fixed. Drawing left: the courtesy becuadro of `nD4` in L is not drawn (section 4) |
| `chopin__archive__mazurkas__p0059__l3__c1` | Truth: U grupo F5 E5 nC5 written 16, 16, 8 (`b1=0/2`, `2/1`, `1/0`). One línea gruesa only; it crosses the bottom staff line at a slight slope, so its left end looks double. | three `:8 dn b1` (3/4: negra con puntillo + 3 corcheas; the time-conflict warning is gone) | fixed. Drawing left: the printed `nC5` (natural in 5b) is not drawn, and a becuadro that is not printed is drawn on the second L chord (carried from `nA3`) |
| `chopin__archive__impromptus__p0032__l5__c1` | Truth: L, last grupo: the head before the middle chord is a normal head with a stem up, held under the grupo (the ligadura from the La of the chord before ends on it), on the vertical line of the first Re; it was written as a nota de adorno `L: A3:4 up gr`. The bemol on the Do was in the truth (`bC4`) but is not drawn: Cb is in the 6b armadura (drawing fault). | `L: D3:8 dn b3` + `L: A3:4 up gr` → one column `... L: D3:8 dn b3 A3:4 up` | fixed (truth). Drawing fault left: `bC4` not drawn (section 4). Note: the user calls the held head "Fa"; it sits on the top line of the clave de fa (y 452, line A3 at 454), and the ligadura comes from the A3 of the chord before, so it is La (Lab by the armadura), kept `A3` |
| `schumman__piano_works_2__p0146__l4__c1` (found by the detector, not reviewed) | Truth: L grupo, first chord: the becuadro before G2 (3#) was left out. | `L: G2,D3:8 dn b3` → `L: nG2,D3:8 dn b3` | fixed |

All five fixed files print `ok` with `lab.gold check`; each drawing was checked zoomed against its crop.

**To accept** (`--gt "user review 2 + opus fix"`, no ctx change):

- `debussy__full_works__p0142__l4__c3`
- `chopin__archive__rondeaus__p0038__l4__c1`
- `chopin__archive__mazurkas__p0059__l3__c1`
- `chopin__archive__impromptus__p0032__l5__c1`
- `schumman__piano_works_2__p0146__l4__c1` (gt: "opus detector check, review 2")

**To reject**: `chopin__archive__impromptus__p0032__l5__c1#grupo-con-notas-de-adorno --why "the held La was not a nota de adorno: no nota de adorno between the notes of a grupo"`.
Every other sample of these crops still shows its case.

## 2. Cause

Where each error came from (the readings and the work files are in `runs/phase3/roundA`, `roundB`, `testB`):

| Crop | Reading A | Reading B | Judge (Sonnet) | Check (Sonnet + fixer) |
|---|---|---|---|---|
| debussy p0142 (b for n) | `bB3` | `bB3` | kept the agreement | passed: the drawing shows a bemol, like the blob in the print |
| rondeau p0038 (short línea gruesa as a head) | right (`A4:16`) | right (`A4:16`) | **made the error** (the readings differed elsewhere; when it "checked the líneas gruesas counts" it turned the short one into a D4 head) | passed |
| mazurka p0059 (16 for 8) | right | wrong | picked B | passed; the second pass warned `time-conflict`, nobody looked |
| impromptu p0032 (held note as `gr`) | `A3:4 up gr` | `A3:4 up gr/` | (agreed) | passed |
| debussy p0311 (round 1, b for n) | `bG5` | no sign | right (`nG5`) | **the fixer changed it to `bG5`** |
| beethoven p0137 (round 1, 64 for 32) | 64 | 32 | picked A | passed |

Why the eye fails: all six are a **stroke merged with another stroke** in a thick, binarised scan, and the reader named the blob
instead of following the strokes:

- **Becuadro read as bemol** (2 cases): the right stroke of the becuadro, which goes down below its box, runs into a staff line
  (p0311) or into the next sign of the stack (p0142, a `#` right after it). What is left visible is a left stroke going up and a
  closed box: the outline of a bemol. The readers zoomed there (reading B of p0142 has a scale 6 zoom of that very sign) but
  did not look for the descending right stroke.
- **Short línea gruesa read as a head**: a short thick bar at the end of a stem, at a staff position (D4), is about as tall as a head
  in this print. Nothing in the prompt says what a head looks like against a línea gruesa.
- **One línea gruesa read as two**: a línea gruesa lying along a staff line looks doubled at one end.
- **Three ganchos read as four**: a staff line crosses the stack of ganchos.
- **Held head read as a nota de adorno**: a normal head, slanted, half covered by the end of a ligadura, printed just left of a chord
  and on its own vertical line. The prompt says what makes a note small but not that a nota de adorno must be **clearly** small; a
  head in an odd place is taken for one.

Why the pipeline let them through: (1) the judge rereads every point and can make new errors where both readings agree (rondeau) or
pick the wrong side when the error is a matter of seeing a stroke (mazurka, p0137); (2) the check compares the print with a drawing
of the same truth, which repeats its error, and the check prompt says signs are drawn "by another rule" so sign differences are
discounted; (3) the drawing drops printed courtesy signs (section 4), so even a right truth looks wrong to the user (impromptu
`bC4`), and a wrong sign is hard to see; (4) `time-conflict` warnings of the second pass are not used.

## 3. Prompt rule (for `transcriber.md`)

In **Procedure, step 4 (Zoom)**, after the bullet "every alteración, clef, trino sign...", add:

```text
   - **Tell the signs apart by their strokes** (scale 6 to 8), never by the outline of the blob: a bemol `b` has one
     vertical stroke, on its left, and a round belly at its bottom; nothing goes below the belly. A becuadro `n` has two
     vertical strokes: the left one goes up above a small square box, the right one goes down below it. A sostenido `#`
     has two vertical strokes that go above and below two thick slanted bars. Where a stroke runs into a staff line, a
     ledger line or the next sign, follow it across: a right stroke that goes on below the box makes a becuadro, also
     when the box looks closed and round.
```

In **step 4**, after the bullet "every grupo, at each stem end...", add:

```text
   - **A short línea gruesa is not a head.** A head is an ellipse on a line or a space, with the stem on its side; a short
     línea gruesa is a thick straight bar at the free end of a stem, level with the other líneas gruesas of the grupo and
     slanted like them. It makes its unit one figure shorter (a corchea becomes a semicorchea); it never adds a head.
     Count the líneas gruesas of each stem at its end, at scale 4, on both sides of the stem. A línea gruesa that lies
     along a staff line looks double at one end: two líneas gruesas run parallel, with white between them, over the whole
     space between two stems. Count ganchos the same way: a staff line that crosses them is not one more gancho.
```

In **Procedure, step 5 (Sizes)**, add:

```text
   A nota de adorno is **clearly** small: its head is about two thirds of a normal head (measure both with `extent`). A
   head of normal size is never `gr`, also when it is slanted, half hidden by a ligadura, or printed just left of a
   chord: with its own stem near the vertical line of a note of its pentagrama, it is a second voice of that column
   (`L: D3:8 dn b3 A3:4 up`); a ligadura that ends on it from a head of the same height says it is a held note.
```

In the **Check list (step 8)**, item 4, add: "Every grupo: do the figures fill the compás like the other pentagrama? A
semicorchea in a grupo of corcheas needs a short línea gruesa you saw at zoom."

For the judge and fixer prompts of the workflow (`lab/pilot/sonnet.workflow.js`, `finish.workflow.js`), not `transcriber.md`:
"Where both readings agree, change the text only when a zoom at scale 6 to 8 shows the error beyond doubt; write in `hard` what
you saw. Never change a sign without naming the stroke that decides it (the descending right stroke of a becuadro, the belly
of a bemol)." And the check prompt should stop discounting sign differences once the drawing shows the printed signs (section 4).

## 4. Format or engine change

**The drawing must show the printed signs of the `.ann`, exactly.** Today the engine (`engrave/layout.py`, `_accidentals`, rule
`spell.10`) prints a sign only when the pitch differs from the armadura or from the last alter in the compás, so:

- a printed courtesy sign is not drawn: `nB3` and `nD4` in 1# (debussy p0142, rondeau `nD4`), `nC5` in 5b (mazurka), `bC4` in 6b
  (impromptu: the user's "te has olvidado el bemol" is this);
- a sign that is not printed is drawn (mazurka, the second L chord gets a becuadro carried from `nA3`; debussy p0142 before the fix:
  the bemol carried to the next grupos).

Proposal for the render group: carry the printed sign of each head from the second pass to the sheet (a per-head `printed_acc`,
`None` = none) and let the drawing of an annotation use it instead of `spell.10`; the app's own sheets keep `spell.10`. No change
to the format.

## 5. Detector

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/figuras-y-alteraciones/detect.py` (run from `aitu-backend` with the usual
prefix; about 1 s). It writes `suspects.csv` (crop, rule, where, detail, reviewed, checked; a rerun rewrites the file without the
`checked` column). It finds all four crops of this group. Over the **1 184 crops with a truth not yet reviewed** (of 1 425):

| Rule | What | Crops not reviewed |
|---|---|---|
| D1a | bemol on a letter the armadura sharpens | 5 |
| D1b | courtesy bemol (the armadura already flattens it, no sign before in the compás) | 88 |
| D1c | bemol on a chord head inside a grupo | 76 |
| D2a | chord in a grupo whose head at the stem end is a fifth+ from the next head and a fifth+ beyond the grupo | 42 |
| D2b | one-head unit a seventh+ beyond the other heads of its grupo, on its stem side | 51 |
| D3a | grupo of 3+ units with one odd figure, no puntillo, and a `time-conflict` in the crop | 18 |
| D3b | fusa or semifusa with ganchos | 6 |
| D4a | nota de adorno with no gancho and no grupo (1, 2, 4) | 0 |
| D4b | nota de adorno between units of one grupo | 20 |
| D4c | nota de adorno repeating a head of the two columns before | 72 |
| any | | 296 |

**Checked at zoom: 9 crops** (D1a ×2, D3a ×2, D2a ×3, D4b, D3b). The targeted error was in **none** of them (real bemoles in a
chromatic Debussy run and an enharmonic Schubert passage; right figures with a silencio or a stopped second línea gruesa; real
chords; real small notes; 2 and 3 ganchos alternating). One of the nine had another sign error: Schumann p0146, a becuadro left out
(fixed above). Estimate: the rules point at the right places but with low precision, the targeted error rate in flagged crops is
under about 10 % (0 of 9; with so few, the upper bound is near 30 %). From the user's review (4 such errors in about 241 reviewed
crops in this round, 6 with round 1, so 2 to 2.5 %), about 25 to 30 crops of the 1 184 likely carry one of these four errors, and
sign errors of any kind (left out or wrong) look more frequent than the four kinds together (1 in 9 checked).

A rule on the `.ann` alone cannot tell a bemol from a becuadro; the cheap next step is an image check: for every printed `b` (and
every head with no sign in a chord with signs), cut a box of 2 × 3 staff spaces left of the head and ask one cheap vision call
"bemol, becuadro, sostenido or none?" at scale 6; disagreements go to Opus. The same box at the stem end of the units of D2a/D2b
("head or bar?") covers the short línea gruesa.
