# Review 2, group `notas-duplicadas`: the same note printed twice side by side

Only AI agents read this file. Subagent Opus 5.5, 2026-12-04. Brief: [README.md](README.md), section 2 (the user's rule). Work folder:
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/notas-duplicadas/` (fixed truths `<crop>.ann`, old copies `before/`, drawings `img/<crop>.pair.png`,
detector `detect.py`, verdicts `annotate.py`, list `suspects.csv`). Nothing was accepted or rejected in the dataset; the orchestrator runs it.

**The rule (user).** Two heads of the same note side by side (often a blanca or redonda beside a negra or semicorchea), not a grupo of their
own: **one note**, with the figure of **lower value**. Two close heads that both belong to a grupo of corcheas or semicorcheas are not merged.

## 1. Per crop

| Crop | What was wrong (truth) | Change | State |
|---|---|---|---|
| `schumman__piano_works_2__p0030__l1__c4` | U: a negra Mi (stem down) and a blanca con puntillo Mi (stem up) touching, on the 2nd ledger line, written as two columns `U: E4:4 dn` / `U: E4:2. up L: C3:2 up` | `U: E4:4 dn L: C3:2 up` (one note, the negra; the puntillo belonged to the blanca; the L blanca under the pair shares its column) | fixed |
| `beethoven__variations__p0139__l5__c1` | L, first note: a redonda Fa and a negra Fa side by side, written `L: ~F3:1` then `L: F3:4 up` | `U: nB4:16 dn b1 L: ~F3:4 up` (the negra; the `~` of the old truth moved to the kept head) | fixed |
| `debussy__full_works__p0022__l4__c1` | L, first note: a semicorchea Fa (first of the grupo) and a redonda Fa beside it; the redonda was put in the column of the 2nd note of the grupo (`L: F2:1 C3:16 up b1`), so it was drawn under the Do | `L: C3:16 up b1` (the redonda goes; the Fa semicorchea stays in its grupo) | fixed |

Drawings checked zoomed in: one head each, right place, the L blanca of Schumann in the same column. Two render faults seen, not of this
group (for the render group): the engine draws an alteración that the print does not repeat inside the compás (Debussy p0022: a bemol on the last
La of the upper grupo, the print has none after `bA3` earlier; Rachmaninoff concerto 2 p0044: a bemol on every Si). Unverified, left as it was:
the `~` of Beethoven p0139 (an arc under the pentagrama at the left edge; two readings and the check wrote it).

### Clear errors found by the detector (fixed truths in the folder, checked zoomed in, drawn)

| Crop | Duplicate in the print | Change |
|---|---|---|
| `beethoven__piano-compositions-ii__p0182__l5__c1` | L: blanca Mi (up) and negra Mi (down) touching | `L: ~E4:2 up E4:4 dn` → `L: ~E4:4 dn` |
| `rachmaninoff__piano_concerto_no2__p0044__l3__c3` | L: redonda Do and negra Do touching on the ledger line | `L: C4:1 C4:4 dn` → `L: C4:4 dn` |
| `schumman__piano_works_3__p0095__l5__c2` | L: negra Mi (up) and blanca Mi (down) touching | `L: E3:4 up E3:2 dn` → `L: E3:4 up` |
| `schubert__sonatas_ii__p0115__l3__c3` | L, twice: corchea La (first of a grupo) and blanca La touching | the two `L: A2:2 dn` lines removed |
| `schubert__klavierstucke_i__p0015__l4__c3` | U: blanca Re (up) and blanca con puntillo Re (down) touching | `U: D5:2. dn` removed (`U: D5:2 up` stays) |
| `schumman__piano_works_4__p0218__l1__c4` | U: corchea Mi (first of grupo 2) and blanca Mi touching | `U: E5:2 dn` removed |
| `schumman__piano_works_3__p0106__l4__c1` | U: blanca Do (up) and fusa Do (first of a grupo, down) touching | `U: C5:2 up` removed |
| `schubert__sonatas__p0123__l6__c5` | L: semicorchea Si (first of a grupo) and blanca con puntillo Si touching | `L: B2:2. dn` removed |
| `debussy__full_works__p0329__l2__c4` | U: corchea Mi (first of grupo 2, up) and negra Mi (down) touching. The user marked this crop "bien" before the rule existed | `U: E4:4 dn` removed |
| `debussy__full_works__p0412__l1__c1` | X: fusa Sol (first of a grupo) and blanca Sol touching | `X: G1:2 dn G2:32 up b2` → `X: G2:32 up b2` |
| `liszt__rhapsodies_ii__p0021__l5__c3-4` | U: redonda Re with a trino and a negra Re touching (a trino held while the negras repeat the note). **Borderline**: the rule covers it, but the trino note is a voice of its own | `U: D6:1 trzz` + `U: D6:4 dn ...` → `U: D6:4 dn trzz L: B4,D6:4 dn` (the trino moves to the kept note; the wavy line and `zzend` stay) |

All 14 files print `ok` in `lab.gold check`. The second pass gives the same or fewer warnings than before (Schumann 4 p0218: 2 time-conflicts
→ 1). `beethoven__sonatas_32__p0427__l8__c1` (redonda + negra Sol) is also a case; the `adorno-tamano` agent has already accepted its fix.

### For the orchestrator

Accept (no ctx change; `--gt "user review 2 + opus fix"`), from `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/notas-duplicadas/<crop>.ann`:

```text
schumman__piano_works_2__p0030__l1__c4
beethoven__variations__p0139__l5__c1
debussy__full_works__p0022__l4__c1
beethoven__piano-compositions-ii__p0182__l5__c1
rachmaninoff__piano_concerto_no2__p0044__l3__c3
schumman__piano_works_3__p0095__l5__c2
schubert__sonatas_ii__p0115__l3__c3
schubert__klavierstucke_i__p0015__l4__c3
schumman__piano_works_4__p0218__l1__c4
schumman__piano_works_3__p0106__l4__c1
schubert__sonatas__p0123__l6__c5
debussy__full_works__p0329__l2__c4
debussy__full_works__p0412__l1__c1
liszt__rhapsodies_ii__p0021__l5__c3-4      # borderline (trino); accept with the others or skip
```

Reject (the subsection existed only because of the duplicate):

```text
rachmaninoff__piano_concerto_no2__p0044__l3__c3#redondas    # the only redonda was the duplicate
schubert__sonatas__p0123__l6__c5#puntillo                   # the only puntillo was on the dropped blanca
schubert__sonatas__p0123__l6__c5#dos-voces                  # the second voice was the dropped blanca
```

Kept: `schubert__sonatas_ii__p0115__l3__c3#dos-voces` (two voices in U), `schubert__klavierstucke_i__p0015__l4__c3#dos-voces` (stems up and
down remain), `#blancas` of Schumann 2 p0030 and Schumann 3 p0095 (other blancas remain). None of the crops had a `cabeza-compartida` sample.

## 2. Cause

The format and the prompt **told** the readers to write two notes: `08-annotation-format.md` section 5.4, last line, and `transcriber.md`
("A head in two grupos"): "Two heads printed side by side at the same height are two heads: two units, no `=`." Both Sonnet readings followed
it and agreed, so the judge never saw a difference and the check confirmed it. The column rule ("decide on the image", overlap of more than half
a head) then put the second head in a column of its own (Schumann p0030, Beethoven p0139, Debussy p0022), which gave it a later onset and a
separate drawn note. Only the case of **one** head with two stems was merged ("written once, with the shorter figure").

## 3. Prompt rule

In `transcriber.md`, section "Columns", after the bullet "Heads a second apart (Re and Mi) ...", add:

```text
- **The same note printed twice.** Two heads at the same height side by side, touching or almost (often a redonda or
  blanca beside a negra, corchea or semicorchea), are **one note**: write it once, with the **shorter** figure (a negra
  over a blanca or redonda; the note of a grupo over a note that is not in one). Keep the stem side, the grupo, the `~`
  and the trino of the heads; a puntillo of the longer one is dropped. The pair is one column: a head of the other
  pentagrama under either head of the pair is in that column. Not merged: two heads that are both in a grupo (repeated
  notes), and two heads with a gap between them (a note and a later one, often joined by a ligadura).
```

In the same file, "A head in two grupos", replace the last sentence ("Two heads printed side by side at the same height are two heads: two
units, no `=`.") with: `Two heads of one note printed side by side are one note (see Columns), never written with =.`

In the figure table, the row "two stems, none on a grupo (two voices share one head)" becomes "two stems, none on a grupo (two voices share
one head), or two heads of one note side by side | written once, the shorter figure".

Check list (step 8), add: `8. Two heads at the same height side by side, not both in a grupo: one note, the shorter figure.`

## 4. Format and engine change

- **Format** (`08-annotation-format.md`): the same bullet in section 4 after "Heads on neighbouring places ..."; replace the last line of
  section 5.4 as above; the figure table row as above. Ontology: the def of `cabeza-compartida` may add "or two heads of one note side by side".
- **Truth or code: both, but the truth first.** The truths must be right (the OCR learns from them), and the cause is a written rule, so the
  prompt and format change above is the fix. In code, one safe net in the second pass: **merge two units of one pentagrama in the same
  column that share a head** (letter and octave): keep the shorter figure, its stem and grupo, carry `~` and the trino. This is exact (3 of 3
  same-column cases in the dataset are real duplicates) and also cleans OCR output. Do **not** merge adjacent columns in code: the detector's
  adjacent pairs are right only about 80 % of the time, and its false ones are real notes played one after the other (merging them would delete
  notes); give them a warning (`duplicate-head`) instead. No engine change: with the truth fixed the drawing is right.

## 5. Detector

`detect.py` (run from `aitu-backend` with the usual prefix; then `python3 annotate.py` to put the verdicts back in `suspects.csv`). Over every
`.ann` of `dataset/samples/ann`: two heads of one pentagrama with the same letter and octave (not `=`), in two units, either in the **same
column** or in **two columns that follow each other** with no bar line between; skipped when both units are in grupos or one is a nota de
adorno. Tiers: **A** same column; **B** adjacent, different figures, different stems (or one is a redonda), and one unit holds only this head;
**C** the other adjacent pairs with different figures (or overlapping in the second pass).

| Tier | Crops (all 1 425 truths) | Not reviewed by the user | Checked zoomed in | Real duplicates |
|---|---|---|---|---|
| A | 3 | 3 | 3 | 3 |
| B | 42 (+ p0427 already fixed) | 31 | 15 (my 3, p0427 and 11 others) | 12 |
| C | 181 | 145 | 2 | 0 (a tied note, a negra then a tresillo) |

Error rate of A + B: 3 false of 18 checked (**17 %**, precision 83 %); the false ones are two notes one after the other a few spaces apart
(Beethoven p0146, Chopin prelude 20, Rachmaninoff sonata p0115). Tier C is repeated notes and chords, not worth a review. Left to check: 28
crops of tier B (21 not reviewed; about 22 real duplicates expected at 80 %), listed in `suspects.csv` with an empty `checked` column.
