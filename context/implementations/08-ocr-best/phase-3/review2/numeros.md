# Review round 2, group `numeros`: fingering read as a grupo number or an octava (2026-12-04)

Subagent Opus 5.5. Work files: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/numeros/` (`before/` = the truths before the change,
`<crop>.ann` = the fixed truths, `<crop>.pair.png` = crop above, drawing below; `nobeam/` = the second batch, section 5.3). Nothing in the
dataset folder, the engine, the prompts or the format was edited; no `lab.samples accept` or `reject` was run.

## 1. Per crop

| Crop | What was wrong (truth) | Change | State |
|---|---|---|---|
| `chopin__archive__fantasia-berceuse-barcarolle__p0013__l2__c3` | `15mb L start`: the "15" under the blanca is a finger change 1 to 5 (small arc above, same font as the "2" next to it and the "2", "5" of compás 1); no dashed line | `15mb L start` and its `# unsure` line removed | fixed |
| `rachmaninoff__variation_theme_paganini__p0001__l4__c2` | `t1=3` on a negra chord and a corchea with a gancho under a bracket "3": no línea gruesa | `t1=3` removed (2 units); notes unchanged | fixed (the drawing now warns `time-conflict`: the negra + corchea do not fit without the tresillo; expected, harmless) |
| `beethoven__piano_compositions_ii__p0052__l4__c6` | `t1=5` (U) and `t2=4` (L) on two grupos of 3 semicorcheas: the "5" and the "4" are fingering on the first head; heads checked at zoom (F6 B5 C6, bD4 F4 B4: right) | both `t` tags removed | fixed |
| `brahms__works_1__p0174__l2__c3` (group `tres-pentagramas`) | `t1`, `t2`, `t3` = 3 are fingering "3" (bold, upright, on single heads) | not edited (other group) | counted in section 5 |

Found by the detector (section 5), clear errors, fixed the same way:

| Crop | Reviewed | What was wrong | Change |
|---|---|---|---|
| `chopin__archive__waltzes__p0105__l4__c3` | no | `t1=3` on 2 notas de adorno: the "3" is fingering (followed by 2 3 5 4 on the next notes); the reader even wrote `# unsure: the printed 3 stands over a grace group of only two heads` | `t1=3` and the `# unsure` line removed |
| `schumman__piano_works_4__p0215__l1__c6` | no | `t1=3` on a grupo of 2 corcheas: bold upright "3" at the stem end, the same font as the 2 1 1 1 of the crop and the 3 5 / 3 of compases 5 and 7 | `t1=3` removed |
| `schubert__impromptus_moments_musicals__p0013__l3__c2` | no | `t4=3` on a grupo of 2 chords (corchea con puntillo + semicorchea): bold upright "3" like the 1 1 1 2 2 2 below and the 5, 3 2 of compás 4 | `t4=3` removed |
| `schumman__piano_works_4__p0218__l1__c4` | no | `t1=3` on a grupo of 2 corcheas (L): bold upright "3" under the first note, like the "3" over the U note; the compás is 3/4 and fits with no tresillo; the real tresillos of compás 1-2 are smaller italic "3" | `t1=3` removed; `8va U start` checked (8 + dotted line): right |
| `chopin__archive__piano_concerto_1__p0046__l2__c3` | **yes, "bien"** | `15ma L start`: the "1⌒5" over the blanca is a finger change, no dashed line | `15ma L start` removed |

All 8 fixed truths print `ok` with `lab.gold check`; each pair was drawn and looked at (zoomed on the changed places): the notes and grupos are
as before, the numbers and the octava sign are gone. Drawing faults seen but not of this group: the notas de adorno of the waltz are drawn
normal size (group `adorno-tamano`); the engine draws courtesy becuadros that are not in the print (Rachmaninoff, second pass).

**Accept** (`lab.samples accept <crop> /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/numeros/<crop>.ann --gt "user review 2 + opus fix"`, no
ctx change): the 8 crops of the two tables above (not the Brahms one).

**Reject** (the subsection shows a number or an octava that does not exist):

- `chopin__archive__fantasia-berceuse-barcarolle__p0013__l2__c3#15ma`
- `chopin__archive__piano_concerto_1__p0046__l2__c3#15ma`
- `rachmaninoff__variation_theme_paganini__p0001__l4__c2#tresillo-con-numero`

The other samples of these crops (`digitacion`, `muchas-lineas-adicionales`, `cambio-antes-del-compas`, `grupo-de-notas-de-adorno`...) stay.
After these, the dataset has no `15ma` sample left (the third, `chopin__archive__etudes__p0018__l4__c1#15ma`, was already rejected).

## 2. Cause

1. **The prompt teaches the tag, not the doubt.** `transcriber.md` says "`t<id>=<n>` on every unit the number covers (the grupo under it, or
   the units under its bracket), only when a number is printed". A digit printed at a grupo is, for the reader, "a number is printed". Fingering
   appears only once, as a word in the "Never written" list, with nothing on how it looks. So a "3" at the stem end of a grupo becomes `t=3`.
2. **The prompt asks for brackets over any notes.** "or the units under its bracket" makes a bracket "3" over negras a `t` tag. The user's rule
   (only notes joined by líneas gruesas) is new; 13 of the 42 checked `t` crops follow the old rule (section 5).
3. **No count check.** In 5 of the 6 fingering cases the tag covers fewer notes than the number (a "3" over 2, a "4" and a "5" over 3). The
   readers saw it (`# unsure: the printed 3 stands over a grace group of only two heads`) and still wrote the tag; the Sonnet check confirmed it.
   Neither the prompt nor the validator treats "units ≠ number" as a warning.
4. **Octava without its line.** The marks table names `15ma`, `15mb` but never says that an octava is a number **followed by a dashed or
   dotted line**. A "1⌒5" (finger change, printed small with an arc, under or over one head) reads as "15". Both `15ma`/`15mb` truths of
   the dataset were this (2 of 2); the first one was marked `# unsure ... no line is drawn after it` and still written.
5. **Where it happens.** Editions with fingering in a bold upright font close to the beam: Schubert, Schumann (Breitkopf), Beethoven,
   Brahms, Chopin waltzes. Editions whose tuplet numbers are italic (Paderewski Chopin, Rachmaninoff, Debussy, Liszt, Mozart) gave no fingering
   error in the sample: the readers do tell an italic "3" from an upright one when both are there.

## 3. Prompt rule (for `transcriber.md`)

**a. Replace the section "### Printed numbers"** with:

```text
### Printed numbers

`t<id>=<n>` on every unit of the grupo that a printed tuplet number `<n>` stands on (3, 5, 6, 7, 10...), **only when
the number is printed and only on notes joined by líneas gruesas** (a grupo). A number or a bracket over notes with no
línea gruesa (negras, blancas, corcheas with a gancho, silencios) gets no `t` tag. Three notes in the time of two
with no printed number get no `t` tag.

**Fingering is never a tuplet number.** Fingering digits (1 to 5) are small and upright, each stands just above or
below one head (often one per note of the passage, or two or three in a column), and the línea has more of them. A
tuplet number is italic or bold italic, centred on the línea gruesa of its grupo or on the middle of a bracket or an
arc, and repeats on the like grupos of the passage. When unsure, compare the digit with the other digits of `LINEA`:
the same font as the digits on single heads means fingering: write nothing.

**Count check.** The tag covers the units of the grupo under the number, and `<n>` normally equals their number. When
it does not (a 3 over 2 notes, a 4 or a 5 over 3), the digit is fingering, unless a silencio inside the grupo, a
puntillo, or a long bracket over whole grupos explains the difference; then write no `t` tag.
```

**b. In the Marks table**, the octava row, add at the end: `An octava is the text (8, 8va, 8vb, 15, 15ma, 8a bassa) **followed by a dashed
or dotted line** or a bracket end. A "15" or "1 5" with no line after it (often with a small arc) is fingering: a change of fingers on one
note; write nothing.`

**c. In step 4 (Zoom)**, add one bullet: `- every digit near a grupo or a head, and every 8 / 15 text: italic tuplet number or upright
fingering (Printed numbers)? does a dashed line follow the 8 or the 15?`

**d. In "Never written"**, change "fingering numbers" to: `fingering numbers (small upright digits at a head; never a `t` tag and never an
octava)`.

**e. In the check list (step 8)**, item 6: add `printed numbers (only on grupos, each one told from fingering, its count checked)`.

## 4. Format and validator changes (for the orchestrator)

- `08-annotation-format.md` section 6: "the units of the grupo under the number, or the units under the bracket" becomes "the units of the
  grupo under the number; a number or bracket over notes with no línea gruesa is not written" (the user's rule of 2026-12-01). Section 7
  (octava row): an octava needs its dashed or dotted line. Section 9: as 3d.
- Validator (`aitu_ocr/annotation`, `lab.gold check`): a **warning** when a `t` tag is on a unit with no `b` tag (refuse it once the format
  says so), and a **warning** when the units of one `t` tag differ from `<n>` ("check fingering, a silencio or a puntillo"). Both are cheap
  and would have stopped 5 of the 6 fingering cases and all the no-beam ones.
- **Open question for the user**: a bracket "6" over a negra **and** a beamed pair (`rachmaninoff__preludes__p0014__l5__c1` t1, t2, t4;
  `rachmaninoff__sonatas__p0015__l3__c3` t1; also `rachmaninoff__variation_theme_paganini__p0001__l3__c2` t2 and `schumman__piano_works_4__p0131__l1__c1`,
  not looked at): is it a `t` tag (part of the bracket is a grupo) or not? Left unchanged.

## 5. Detector and count

### 5.1 What was used

No text OCR is installed (`tesseract`, `easyocr`, `paddleocr`: none; only OpenCV and Pillow in the venv), and installing one was not cheap.
So the detector starts from the truths, as the brief allows: **`detect_numbers.py`** lists every `t` tag and every octava mark of the
accepted truths, with structural flags (no image): `t-no-grupo` (a `t` on a unit with no `b`), `t-count` (units ≠ `<n>`), `t-mixed-grupo`,
`t-odd-n` (n = 1, 2, 4), `8va-start-only` / `8va-end-only`. Then I looked at the crops (`show.py out.png crop1 crop2`: crops side by side,
plus their `t` / octava lines) and, where needed, the `.linea.png`, and wrote one verdict per item in `verdicts.csv`. `suspects.csv` =
all items with flags, review state, subsections and verdict.

Scripts: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/numeros/detect_numbers.py` (run from `aitu-backend`:
`.venv/bin/python /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/numeros/detect_numbers.py`), `show.py`, `fix_nobeam.py`.

### 5.2 Counts

| | All crops | Not reviewed by the user |
|---|---|---|
| crops with a `t` tag or an octava mark | 263 | 206 |
| crops with a `t` tag (308 items) | 150 | 118 |
| crops with an octava mark (151 items) | 138 | 108 |
| `t-no-grupo` (number over notes with no línea gruesa) | 21 | 18 |
| `t-count` | 36 | 30 |
| `t-count` on a beamed grupo (the best fingering flag) | 25 | 21 |
| octava with one end only | 68 | 51 |

Checked by eye: **52 crops, 112 items** (42 crops with `t`, 12 with an octava; 49 not reviewed by the user). Verdicts:

| Kind | Items checked | Right | Fingering | Real number, no línea gruesa (new rule) | Bracket over a negra + a grupo (open) |
|---|---|---|---|---|---|
| `t` tags, all | 98 (42 crops) | 62 | 9 (6 crops) | 23 (13 crops) | 4 (2 crops) |
| `t` tags, not reviewed | 92 (39 crops) | 62 | 4 (4 crops) | 22 (12 crops) | 4 (2 crops) |
| octava marks, all | 14 (12 crops) | 12 | 2 (2 crops: both `15ma`/`15mb`) | | |
| octava marks, not reviewed | 12 (10 crops) | 12 | 0 | | |

**Measured error rate.** The sample is biased toward the flags, so the rates are given per stratum:

- Fingering read as a number, on not-reviewed crops: **4 of 39 checked `t` crops (10 %)**, all four inside the stratum "`t-count` on a
  beamed grupo": **4 of 19 checked (21 %)**; 0 of the 20 other checked `t` crops. That stratum has 21 not-reviewed crops (2 not checked:
  `debussy__full_works__p0117__l5__c1`, `rachmaninoff__piano_concerto_no3__p0020__l7__c2`), so the remaining fingering errors in `t` tags
  of the not-reviewed crops are estimated at 0 to 2.
- Octava: every `8va`/`8vb` checked is real (12/12, all with a dashed or dotted line); **every `15ma`/`15mb` of the dataset (2/2) was
  fingering**, one of them passed the user's review.
- Under the new no-línea-gruesa rule: 13 of 42 checked `t` crops (31 %) break it; the flag `t-no-grupo` finds them all (21 crops, 18 not
  reviewed). Users' reviews alone: of the 57 reviewed crops with a `t` or an octava, 4 were marked "mal" for a number (7 %), and one more
  (concerto 1) was a fingering octava marked "bien".

### 5.3 The no-línea-gruesa batch (`nobeam/`)

`fix_nobeam.py` drops every `t` tag whose units all lack a `b` tag (the user's rule), copies the old truth to `nobeam/before/` and writes the
new one to `nobeam/<crop>.ann`; all 15 print `ok`, all 15 are drawn (`nobeam/<crop>.pair.png`, checked: `beethoven__piano-compositions-ii__p0090__l1__c1`).
12 of the 15 were looked at in the print (every dropped tag is a real italic number over negras, blancas, a corchea with a gancho or
silencios); 3 were not: `debussy__full_works__p0103__l5__c2` (reviewed "bien"), `rachmaninoff__piano_concerto_no3__p0028__l2__c2` (t4),
`rachmaninoff__piano_concerto_no3__p0033__l5__c6` (same passage as c5, which was looked at).
Crops with a mixed tag are not touched (section 4).

Accept when the orchestrator applies the user's rule to all crops (`... accept <crop> /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/numeros/nobeam/<crop>.ann --gt "user review 2 + opus fix (no-beam rule)"`):
`beethoven__piano-compositions-ii__p0090__l1__c1`, `brahms__works_2__p0061__l3__c4`, `brahms__works_2__p0063__l1__c4`,
`chopin__archive__etudes__p0069__l1__c2`, `debussy__full_works__p0079__l4__c1`, `debussy__full_works__p0099__l3__c1`,
`debussy__full_works__p0103__l5__c2`, `rachmaninoff__nocturnes__p0006__l1__c2`, `rachmaninoff__piano_concerto_no3__p0017__l5__c2`,
`rachmaninoff__piano_concerto_no3__p0028__l2__c2`, `rachmaninoff__piano_concerto_no3__p0033__l5__c5`,
`rachmaninoff__piano_concerto_no3__p0033__l5__c6`, `rachmaninoff__piano_concerto_no3__p0035__l6__c6`,
`rachmaninoff__sonatas__p0093__l3__c2-3`, `rachmaninoff__variation_theme_paganini__p0001__l3__c3`.

Then reject (no `t` tag is left in the crop): `debussy__full_works__p0099__l3__c1#numero-con-corchete`,
`debussy__full_works__p0103__l5__c2#numero-con-corchete`, `rachmaninoff__piano_concerto_no3__p0017__l5__c2#tresillo-con-numero`,
`rachmaninoff__piano_concerto_no3__p0033__l5__c5#tresillo-con-numero`, `rachmaninoff__piano_concerto_no3__p0033__l5__c5#numero-con-corchete`,
`rachmaninoff__piano_concerto_no3__p0033__l5__c6#tresillo-con-numero`, `rachmaninoff__piano_concerto_no3__p0035__l6__c6#tresillo-con-numero`.
