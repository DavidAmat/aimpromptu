# Review round 2, group `columnas` (vertical alignment): report

Only AI agents read this file. Agent: Opus 5.5 subagent of the round 2 orchestrator. Brief: README.md of this folder.
Work files: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/columnas/` (`before/` = the truths and drawings before, `final/` = the drawings
at the end of the work, `check/` = the zooms of the detector check, `detect_columnas.py` = the detector). Nothing accepted or rejected
(the orchestrator runs `lab.samples accept`). No commit.

Measures: `images.py extent` (left and right x of one head, crop pixels, 24 px per staff space; a touching stem adds 1 to 3 px).

## 1. Per crop

| Crop | Problem | Truth | Drawing | State |
|---|---|---|---|---|
| `liszt__rhapsodies_ii__p0055__l5__c3` | alternating octaves L, U, L, U in one grupo | right (10 columns, L before U) | fault D1 | drawing fault for render |
| `debussy__full_works__p0096__l2__c1` | the first L note stands alone | right (L alone, then U) | fault D1 | drawing fault for render |
| `debussy__full_works__p0168__l1__c2` | `=D4,E4` drawn as a separate grupo | right | fault D2 | drawing fault for render |
| `chopin__archive__chopin_op2_variations__p0003__l1__c2` | blanca colgando inside two grupos | **fixed** | gap gone with the fix (D5 minor) | accept |
| `chopin__archive__impromptus__p0014__l1__c5` | first nota de adorno on the vertical of the L Do | **fixed** | fault D3 | accept + drawing fault for render |
| `debussy__full_works__p0199__l1__c3` | notas de adorno a little before the L blanca | right | fault D4 | drawing fault for render |

**liszt p0055 c3.** Print: L chord heads [70, 99], U chord heads [133, 164] (a gap of 34 px), L stem (up) at x 100, U stem (down) at
x 133, next L stem at x 202: stem to stem 33 px L to U and 69 px U to L; a column step of about 52 px (2.2 staff spaces) per
semicorchea. The truth has the 10 columns in the print's order (L, U, L, U ...; grupo b1 from the compás before, b2 = the last pair).
No change.

**debussy p0096 c1.** Print: L #D4 head about x 280 to 308 (stem up at about 308), first U head C5 [348, 380], stem down at about 360:
the L note is a whole semicorchea step (about 55 px) before the U note and overlaps nothing. The truth already has `L: #D4:16 up b1`
alone, then `U: C5:16 dn b1` (the same in the 4 grupos). No change.

**debussy p0168 c2.** Measured beams: b2 has 2 líneas gruesas between its first and second stem (x 470 to 520) and 1 between its second and
third (x 560 to 610); b3 (below) has 2. The third stem of b2 (x 620, up) holds D4 (left of the stem) and E4 (right of it, a second); the stem
down at x 596 holds B3 and D4 and goes to b3; G3 (stem down at x 684) closes b3. The truth `U: B3,D4:16 dn b3=0/2 =D4,E4:8 up b2=1/0`
then `U: G3:16 dn b3=2/0 L: A2:16 up` says exactly that (section 5.4 of the format: a head on two grupos). No change.

**chopin op2 p0003 c2 (fixed).** Print: first notes of the two parallel grupos E5 [144, 168] and G4 [143, 167] (centres 156); second notes
F5 [210, 233] and F4 [207, 232] (centres 221, 220); the blanca B4 [192, 213] (centre 202.5, stem down on its left). The blanca overlaps the
second notes by 6 px of a 21 px head (0.29 head): by the written rule (more than half) it was a column of its own between the two, and the
drawing gave it its own time slot (the white space the user saw). Its centre is 17 to 19 px (0.8 head) from the second notes and 47 px
(2 heads) from the first ones: by the user's rule it goes to the second notes. Change: `U: B4:2. dn sm` moved into
`U: F5:16 up b1 sm B4:2. dn sm F4:16 dn b2 sm`. Validated `ok`; the drawing now has the blanca on the vertical of the second notes and the
grupo is no wider than its neighbours (the time-conflict warning of the old truth is gone).

**chopin impromptus p0014 c5 (fixed).** Print: the first small note of the last grupo of adorno, #G5, head [352, 372] (centre 362); the L Do
C4 head about [348, 372] (centre about 360, the ledger line makes the box 345 to 374): the same vertical. The second small note A5 [378, 392]
is right of it. The written rule (a nota de adorno over a head of the other pentagrama gets its column after that column) put it after
the Do. Change: `U: #G5:16 up b2 gr L: C4:4 up`, then `U: A5:16 up b2 gr`. Validated `ok`. The drawing does not use this yet (D3).

**debussy p0199 c3.** Print: the notas de adorno B5 [321, 341] and B4 [354, 372] (stems down, a double línea gruesa below), the blanca of
the middle pentagrama (L) [373, 410]: the second small note ends where the blanca starts, no overlap. The 8va line of U ends (its hook) at
about x 190, before the notas de adorno. The truth (grace, grace, then `L: B4:2 dn`, `8va U end` after the redondas) is right. No change.

## 2. The drawing faults (for the render group; the engine was not touched)

The drawings were made again at the end (`final/`): identical to the drawings at the start (the engine had not changed).

- **D1, facing stems become one stem** (liszt p0055 c3, debussy p0096 c1). A column with one unit stem up (its stem on the right of its
  head) followed in the same grupo by a column of the other pentagrama with a unit stem down (its stem on the left of its head). The
  engine steps a semicorchea by about one head width (about 1.25 staff spaces), so the up stem of the L chord and the down stem of the
  next U chord fall on the same x: it reads as one chord through both pentagramas (liszt: 5 apparent stems instead of 10; debussy: the L
  note looks played with the first U note). Print: L stem to U stem 33 px (1.4 spaces) and U stem to next L stem 69 px (2.9 spaces) in
  liszt, a whole step of about 55 px (2.3 spaces) in debussy. Needed: a minimum gap between the stems of two consecutive columns (about 1
  staff space) when the first stem is on the right of its head and the next on the left, and in general the print's step for
  semicorcheas of a grupo between the manos (about 2.2 spaces).
- **D2, a head on two grupos with new heads** (debussy p0168 c2, `U: B3,D4:16 dn b3=0/2 =D4,E4:8 up b2=1/0`). Drawn: E4 alone, half a
  step before the B3-D4 chord, on its own stem that ends on the línea gruesa of b2; and a second stem up from D4 (at the chord's x) that ends
  on a short separate piece of línea gruesa: it looks like an isolated grupo. Print: one x for everything: B3 and D4 on the stem down to b3,
  D4 and E4 (E4 to the right of the stem, a second) on the stem up that reaches the single línea gruesa of b2. Needed: the `=` head and the
  new heads of that unit are one chord on one up stem at the column's x, and that stem joins the b2 línea gruesa (no stub).
- **D3, a nota de adorno that shares a column with a note of the other pentagrama** (impromptus p0014 c5 after the fix,
  `U: #G5:16 up b2 gr L: C4:4 up`). Drawn: the L Do at x about 600 of the drawing, then a white gap, then both small notes at about 690
  to 740 (after it, `grace_after` because no U note follows in the compás). Print: #G5 on the vertical of the Do, A5 just right of it,
  then the bar line. Needed: a grace unit in a timed column is drawn at that column's x; the next small notes of its grupo follow at the
  small step. (Small extra: the drawing adds a becuadro to the A5 small note; the print has no sign there.)
- **D4, notas de adorno before a note of another pentagrama drawn after** (debussy p0199 c3). Drawn: the two small notes after the L blanca
  (x about 420 to 470, the blanca at 300), with stems up (the truth says `dn`, the print has them down with the líneas gruesas below), and
  under the 8va bracket, which the drawing stretches over them, so they are drawn an octave low (on B4 and B3 instead of B5 and B4). Print:
  small notes at x 331 and 363, the blanca at 391, the 8va hook at 190. Cause in the second pass: `place_graces` (`ocr/aitu_ocr/second_pass/timing.py`)
  sets `grace_after` when no note of the same pentagrama follows in the compás, even when a column of another pentagrama follows; it should
  lean them on the next timed column of any pentagrama, and the `8va U end` mark (written before the graces) should end the bracket before them.
- **D5 (minor), op2 p0003 c2 after the fix.** The blanca B4 and the semicorchea F4 both have stems down in one column and the drawing gives
  them one stem; the print has the blanca's own stem about half a head to the left. Acceptable; noted only.

## 3. Cause

- Two of the six were truth errors, and in both Sonnet **followed the written rule**: `transcriber.md` and section 4 of the format say "more
  than half of the narrower head" for a column (the op2 blanca overlaps 0.29 head, so it got a column of its own between the grupo
  columns) and say that a nota de adorno that overlaps a head of the other pentagrama gets its column **after** that column (impromptus).
  The rules give no answer for a head that stands between two columns (a nota colgando), and the adorno rule is the opposite of the user's.
- Four of the six were drawing faults that look like truth faults: the truth had the right columns.
- In the detector check (section 5) one more cause showed: heads a second apart printed side by side were split into two columns (the
  existing rule says one column), so the "second" rule is also missed at times.

## 4. Prompt rule (for `transcriber.md`, section "### Columns")

Replace the first bullet ("Two heads of different pentagramas ...") by:

> - Two heads of different pentagramas, or of two voices, are one **column** when they overlap sideways by **more than half of the
>   narrower head** (width without the stem). Half or less: two columns, left to right. Decide on the image, not from the rhythm; measure
>   with `extent` (step 4) when it is close. **A note alone stays alone**: a head with a clear gap to every head of the other pentagrama is
>   a column of its own, also when the other hand plays just after it (a note of the mano izquierda one stem before the mano derecha is
>   not in the column of the mano derecha).
> - **A nota colgando** (a head with its own stem that is not on the grupo, printed between two columns of a grupo: a blanca or a negra held
>   inside a grupo of corcheas) does not get a column of its own when it touches or overlaps a neighbouring column. Measure the centre x of
>   its head and of the heads of the column before and after it (`extent`), and put it in the **nearer** column when that distance is at
>   most **one head width**. Only when both are farther than one head width does it keep a column of its own.

Replace the bullet "A nota de adorno has a column of its own ..." by:

> - A nota de adorno has a column of its own, just before the note it leans on (after it at the end of a trino), also when it stands on
>   the vertical line of a note of its own pentagrama. Against **another pentagrama** it follows the column rule: when its head overlaps a
>   head of the other pentagrama by more than half of the narrower head (often the first small note of a grupo of adorno printed over a
>   note of the mano izquierda), write it in that column (`U: #G5:16 up b2 gr L: C4:4 up`); otherwise it is a column of its own, left to
>   right.

Check list item 2 becomes:

> 2. One line per vertical line of heads; two pentagramas share a column only when the heads overlap by more than half; a nota colgando
>    goes to the nearer column (centres at most one head apart); a nota de adorno over a note of the other pentagrama shares its column;
>    a note with a clear gap stays alone.

## 5. Format and engine changes

- **Format, section 4** ("The same vertical line" and the nota de adorno bullet): the same two changes as the prompt (the nota colgando goes
  to the nearer column within one head width; a nota de adorno that overlaps a head of another pentagrama by more than half is in that
  column, instead of "its column then comes after that column"). The parser and the validator already accept a `gr` unit in a column with
  timed units (`gold.py check` prints ok); `timing.py` already has a branch for it.
- **Engine / second pass**: D1 to D4 above.

## 6. Detector

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/columnas/detect_columnas.py` (`--all` = also reviewed crops, `--list K`). It reads
only the `.ann` (accepted truths) and flags, per compás:

| Pattern | Risk | What it flags | Not reviewed (1 184 crops) | All (1 425) |
|---|---|---|---|---|
| `colgando` | truth | a column without grupo units standing inside the span of a grupo of the same pentagrama | **14 crops**, 21 places | 18 crops |
| `adorno-otra` | truth | the first column of a run of notas de adorno right after a column with notes only in another pentagrama | **48 crops**, 68 places | 61 crops |
| `adorno-sin-nota` | drawing (D4) | notas de adorno with no later note of their pentagrama in the compás but a later column of another one | 7 crops, 9 places | 8 crops |
| `palos-encontrados` | drawing (D1) | two consecutive single-unit columns of one grupo, different pentagramas, stem up then stem down | 47 crops, 140 places | 58 crops |

On the six crops of this group (old truths) it flags op2 (`colgando`), impromptus (`adorno-otra`), p0199 (`adorno-sin-nota`), liszt and
p0096 (`palos-encontrados`); p0168 is not flagged (its fault is the `=` drawing). The list of every hit: `detect_unreviewed.txt`.

**Check at zoom of 6 not reviewed hits** (zooms in `check/`):

| Crop | Pattern | At zoom | Wrong? |
|---|---|---|---|
| `chopin__archive__minor_works__p0034__l2__c5` line 5 | colgando | the negra A4 [140, 170] touches the corchea B4 [115, 138], a second side by side: same column as B4 (written apart) | yes |
| `schubert__klavierstucke_i__p0133__l4__c3` line 4 | colgando | the negra E5 [131, 163] touches the corchea E4 [161, 193] (centres 30 px, one head); 52 px from the first column | yes (new rule) |
| `schumman__piano_works_4__p0218__l1__c4` line 9 | colgando | the blanca E5 side by side with the corchea E5 (the user's "one note" rule), and the L chord stands under the blanca, not under the first corchea | yes |
| `chopin__archive__nocturnes__p0092__l1__c2` line 15 | adorno-otra | the small C5 stands about one head right of the L chord, no overlap | no |
| `mozart__sonatas__p0075__l5__c1` line 9 | adorno-otra | the small G5 [348, 365] on the vertical of the L chord [344, 374] | yes (new rule) |
| `chopin__preludes__prelude_op28_no21__p0001__l2__c2` line 6 | adorno-otra | the second small note F5 [170, 188] on the vertical of the L chord [170, 198] | yes (new rule) |

Estimate: `colgando` 3 of 3 wrong (about 10 to 14 of the 14 crops); `adorno-otra` 2 of 3 wrong (about 25 to 40 of the 48 crops). The
sample is small; most of these are wrong only by the new rules, so they are expected until the prompt and the format change. A crop of
these two patterns needs the zoom check (the `.ann` alone cannot tell the x of the heads).

## 7. Crops to accept

| Crop | File |
|---|---|
| `chopin__archive__chopin_op2_variations__p0003__l1__c2` | `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/columnas/chopin__archive__chopin_op2_variations__p0003__l1__c2.ann` |
| `chopin__archive__impromptus__p0014__l1__c5` | `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/columnas/chopin__archive__impromptus__p0014__l1__c5.ann` |

Command (orchestrator): `PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept <crop> <ann> --gt "user review 2 + opus fix"` (the ctx
line did not change). The other four crops keep their truth; they wait for the render fixes D1, D2 and D4.
