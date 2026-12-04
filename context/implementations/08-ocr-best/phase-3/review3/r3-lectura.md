# Review round 3, group `r3-lectura` (Opus 5.5, 2026-12-04)

Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-lectura/` (`before/` = the accepted `.ann` before the change,
`<crop>.ann` = the fixed truth, `<crop>.pair.png` = crop above, new drawing below; zooms `*.z*.png`, `*.m*.png` (zoom with the
note name of each line and space at the right edge, made by `marks.py`); `transpose_part.py` (moves the heads of one pentagrama
by n steps, for a clef fix); detector `detect.py`, output `flags.jsonl`). Nothing in the dataset folder, the engine, the prompts or
the format was edited; no `accept`/`reject` was run.

## 1. Per crop

### The user's four crops

| Crop | What was wrong | Change | State |
|---|---|---|---|
| `chopin__archive__nocturnes__p0035__l4__c1` | **Truth.** Mano izquierda, first grupo: the Si# is a corchea (one línea gruesa). The staff line F3 meets the Si# stem just under the línea gruesa and leaves a white wedge between them that looks like a short second línea gruesa. The Mi# under it is a blanca con puntillo (stem down) also held as the first corchea of the grupo (stem up): by the format (section 4.1) its puntillo belongs to the ignored stem and is not written. The old truth gave the puntillo to the corchea (`8.`) and then "paid" for it with a semicorchea. | `L: #E2:8. up b1` → `L: #E2:8 up b1`; `L: #B2:16 up b1=2/1` → `L: #B2:8 up b1` | fixed |
| `rachmaninoff__piano_concerto_no3__p0028__l2__c2` | **Truth.** The first chord of the mano derecha is four hollow heads, all on lines: La (2nd ledger line), Do♭ (1st ledger line, bemol printed), Mi (bottom line; Mi♭ by the armadura), Sol (2nd line). Two stems: up from the Sol (to the tenuto), down from the Mi (to y 310), so two units of blancas. The old truth read every head one step low (Sol Si Re Fa, all in spaces) and as negras. The scan is a 3× upsampled low-resolution image: the white of each hollow head is only two small pieces, one above and one below the line that crosses it. | `U: G3,B3,D4,F4:4 up L: F1,F2:16 up b1` → `U: G4:2 up A3,bC4,E4:2 dn L: F1,F2:16 up b1`; the `# unsure` comment shortened (the chord part removed) | fixed |
| `debussy__full_works__p0205__l3__c1` | **Truth.** Mano izquierda (pentagrama X), first grupo of fusas, third note: a doble sostenido before the Sol (Sol𝄪), left out. The sign touches the start of the ligadura and the top staff line, so it looks like the thick end of the ligadura. | `L: C4:32 dn b1 X: G3:32 dn b4` (the first one) → `... X: xG3:32 dn b4` | fixed. **Drawing fault**: the drawing prints 𝄪 before every later Sol of the compás (12 of them); the print and the truth have it on the first only (the later `G3` take it from the compás). Left for the render group |
| `liszt__rhapsodies__p0079__l3__c1` | **Drawing only.** The truth already has the three grupos of notas de adorno after the trino: `b1` (Fa Sol), `b2` (Si La Sol), `b3` (La Sol. Fa). The drawing beams all eight notes as one grupo. Cause: `ocr/aitu_ocr/second_pass/walk.py` line ~300 gives a unit its beam only when it is not a nota de adorno (`... and not grace`), so the grupo ids of notas de adorno are lost and the engine (`engrave/layout.py` / `frames.py`) beams every run of notas de adorno before one main note together. Seen also on `liszt__rhapsodies__p0023__l3__c5` (a single nota de adorno with a gancho beamed into the next grupo). | none | unchanged (truth right); drawing fault for the render group |

### The 6 sure chord errors of round 2 (`review2/acordes/list-sure.txt`, not reviewed by the user)

All read again at zoom (line names marked on the image); each confirms the round-2 finding.

| Crop | What the print shows | Change | State |
|---|---|---|---|
| `schubert__klavierstucke_ii__p0046__l7__c10` | Upper unit Re Fa La Re (D5 on a line, F5 on a line, A5 on its ledger line, D6 above the C6 ledger line): each head on a line shows its white in two pieces, above and below the line, which were counted as two heads | `U: C5,D5,E5,F5,G5,A5,D6:2 up D4,F4,A4:2 dn` → `U: D5,F5,A5,D6:2 up D4,F4,A4:2 dn` | fixed |
| `schubert__klavierstucke_i__p0072__l2__c4` | Do Mi La (C4 ledger line, E4 line, A4 space) | `U: B3,C4,D4,E4,A4:2 up` → `U: C4,E4,A4:2 up` | fixed |
| `schubert__impromptus_moments_musicals__p0009__l6__c3` | Sol Do Mi Sol (G3 below the 2nd ledger line, C4, E4, G4 on lines) | `U: G3,C4,D4,E4,F4,G4,A4:2 up` → `U: G3,C4,E4,G4:2 up` | fixed |
| `debussy__full_works__p0374__l4__c2` | Do Mi blancas con puntillo (C4 ledger line, E4 line; dots in D4 and F4) | `U: B3,C4,D4,E4:2. up` → `U: C4,E4:2. up` | fixed |
| `chopin__archive__etudes__p0052__l5__c2` | The mano izquierda changes to clave de fa in compás 1 (LINEA); the crop is compás 2. Every L head moved 12 steps down (treble place → bass name): Re Re Si Sol♭ Sol♭ Si / Re Fa Do♭ La La Do(♭) (Sol♭ major, then Re♭7) | ctx `L=treble` → `L=bass`; the 12 L heads renamed (`B4`→`D3`, `B5`→`D4`, `G5`→`B3`, `bE5`→`bG3`, `bE6`→`bG4`, `D6`→`F4`, `bA5`→`bC4`, `F5`→`A3`, `F6`→`A4`, `A5`→`C4`) | fixed, **`--fix-ctx`** |
| `liszt__dances_for_piano_i__p0014__l3__c2-4` | The mano derecha changes to clave de fa in compás 1; compases 2-4 are in clave de fa: chords Mi La Do Mi, Re# La Do Re#, Do Mi La | ctx `U=treble` → `U=bass`; every U head 12 steps down (`C4,F4,A4,C5`→`E2,A2,C3,E3`, `#B3,F4,A4,#B4`→`#D2,A2,C3,#D3`, `A3,C4,F4`→`C2,E2,A2`) | fixed, **`--fix-ctx`** |

Every fixed `.ann` prints `ok` with `lab.gold check`. The `time-conflict` warnings of the drawing on the nocturne, the Debussy
p0374 and the Schubert p0009 were there before the change (the nocturne's L is three grupos of three corcheas in 3/4, tresillos
with no printed number, so no `t` tag).

**What I saw in the drawings (zoomed in, against the print).** Nocturne: the first L grupo now has one línea gruesa over three
corcheas like the print (the engine adds ♮ to the later Re of the compás, a known fault of round 2: signs not as printed).
Rachmaninoff: the first chord is four hollow heads La Do Mi Sol, ♭ before the Do, stem up from the Sol and down from the Mi, as
printed. Debussy p0205: 𝄪 before the first Sol of X, but also before every later Sol (drawing fault above). Etude and Liszt
dances: every head now stands on the same line or space as in the print; the clave de fa is drawn. The four chords: same heads,
same lines as the print. Liszt rhapsody: unchanged; the three grupos are still drawn as one (drawing fault).

## 2. Accept / reject commands (for the orchestrator)

`T` = `PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python`, from `aitu-backend`; `D` = `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-lectura`.

```text
T -m lab.samples accept chopin__archive__nocturnes__p0035__l4__c1 D/chopin__archive__nocturnes__p0035__l4__c1.ann --gt "user review 3 + opus fix"
T -m lab.samples accept rachmaninoff__piano_concerto_no3__p0028__l2__c2 D/rachmaninoff__piano_concerto_no3__p0028__l2__c2.ann --gt "user review 3 + opus fix"
T -m lab.samples accept debussy__full_works__p0205__l3__c1 D/debussy__full_works__p0205__l3__c1.ann --gt "user review 3 + opus fix"
T -m lab.samples accept schubert__klavierstucke_ii__p0046__l7__c10 D/schubert__klavierstucke_ii__p0046__l7__c10.ann --gt "opus fix (round-2 acordes detector)"
T -m lab.samples accept schubert__klavierstucke_i__p0072__l2__c4 D/schubert__klavierstucke_i__p0072__l2__c4.ann --gt "opus fix (round-2 acordes detector)"
T -m lab.samples accept schubert__impromptus_moments_musicals__p0009__l6__c3 D/schubert__impromptus_moments_musicals__p0009__l6__c3.ann --gt "opus fix (round-2 acordes detector)"
T -m lab.samples accept debussy__full_works__p0374__l4__c2 D/debussy__full_works__p0374__l4__c2.ann --gt "opus fix (round-2 acordes detector)"
T -m lab.samples accept chopin__archive__etudes__p0052__l5__c2 D/chopin__archive__etudes__p0052__l5__c2.ann --gt "opus fix (round-2 acordes detector)" --fix-ctx
T -m lab.samples accept liszt__dances_for_piano_i__p0014__l3__c2-4 D/liszt__dances_for_piano_i__p0014__l3__c2-4.ann --gt "opus fix (round-2 acordes detector)" --fix-ctx
```

No reject. `liszt__rhapsodies__p0079__l3__c1`: nothing to accept (truth unchanged; the render group fixes the drawing).

## 3. Cause (two Sonnet readings + a Sonnet check)

| Crop | Readings | Why |
|---|---|---|
| nocturne p0035 | a: `#E2:8. ` + `#B2:16 =2/1`; b: `#E2:8` + `#B2:8` (right); the check took a | Two things together. (1) The dot right of the held Mi# (a blanca con puntillo) was given to the corchea of the grupo, although the prompt says an ignored stem drops its puntillo. (2) Once the corchea had a puntillo, the next note "had to" be a semicorchea, and a staff line (F3) meeting the Si# stem just under the slanted línea gruesa left a thin white wedge between them: the line, thin and horizontal, was taken for a short second línea gruesa. The check preferred the reading that "adds up" (8. + 16) without testing the thickness and slope of the second "línea gruesa". |
| rachmaninoff p0028 | a: `G3,B3,D4,F4,A4:4 up`; b: `A3,C4,G4,D5:4 up` (3 heads right, 1 invented); the check kept a, with 4 heads | A 3× upsampled low-resolution scan, an arpeggio wavy line just left of the chord and stacked signs: the hollow heads are black blobs with two small white pieces each (above and below the line through the head). Each white piece was read as a head in a space, one step below the real head on the line, and the black blobs as filled heads (negras). The two stems (up from the top head, down from the second) were not seen as two units. |
| debussy p0205 | both readings: no sign | The 𝄪 touches the start of the ligadura and the top line of X: it reads as the thick end of the ligadura. Nobody zoomed on that head for a sign; in a key of 6 sostenidos the readers expected no sign there. |
| liszt p0079 | (truth right) | Drawing fault (section 1). |
| the 4 chords (Schubert ×3, Debussy p0374) | (round 2) | Hollow heads on lines in a zigzag: the white of each head is split by the line through it into two pieces, each counted as one head; 2 to 3 heads invented per chord. The round-2 chord rule (now in `transcriber.md` step 4) targets exactly this; these truths are older than the rule. |
| etude p0052, Liszt dances p0014 | (round 2) | A clef change in compás 1 of the línea that the ctx missed; the round-2 rule (clefs from `LINEA`) is in `transcriber.md`; these truths are older. |

## 4. Prompt rules (for `lab/prompts/transcriber.md`; not edited)

1. **Staff line read as a short línea gruesa** (nocturne). In step 4, grupo bullet, extend the last sentence "A línea gruesa along a
   staff line looks double at one end (...); a staff line across ganchos is not a gancho;" with:
   > A staff line meeting a stem just under a línea gruesa is not a short one: a short línea gruesa is as thick as the others and
   > slanted like them; a staff line is thin, level, and goes on past the stem.

2. **Puntillo of a held note** (nocturne). Extend "An ignored stem drops only the stem (and its puntillo)" (after the figure table) with:
   > ... and the next note of the grupo keeps its figure: never invent a short línea gruesa to pay for that puntillo.

3. **Hollow heads in a poor scan** (Rachmaninoff; also the four Schubert/Debussy chords). Extend the chord bullet's sentence "Hollow
   heads a third apart touch in a zigzag; a head on a line has the line through its middle." with:
   > In a blurred or blocky scan the white of a hollow head on a line shows as two small pieces, above and below that line: one head
   > on the line, not two heads in spaces. Any white inside an oval makes it hollow (blanca or redonda).

4. **A sign that touches a ligadura** (Debussy p0205). In the bullet "every alteración, clef, ...", after "measured against the
   `lines` numbers, even when the music suggests another note.", add:
   > Look left of every head for its own sign, also where a ligadura starts or a staff line runs: a doble sostenido is a small
   > thick `x` (`xG3`), often touching the ligadura.

(About 95 words. No rule for the Liszt rhapsody: the truth was right.)

## 5. Format or engine change (for the render group)

- **Grupos of notas de adorno**: carry the grupo id of `gr`/`gr/` units to the sheet (`second_pass/walk.py`, the `not grace`
  condition on the beam) and beam each grupo of notas de adorno by itself; a single nota de adorno with a gancho keeps its gancho.
  Affected: the 8 unreviewed crops of `grace-grupos` below, plus `liszt__rhapsodies__p0079__l3__c1`.
- **𝄪 repeated on every later note of the compás** (Debussy p0205, 12 signs drawn for 1 printed). The engine rule `_accidentals`
  (`engrave/layout.py`) should keep the alter 2 in its state; the bug is somewhere between the second pass and that rule (not
  traced further). The round-2 proposal "draw exactly the printed signs of the `.ann`" would fix it as well.
- Format: none.

## 6. Detector

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-lectura/detect.py` (from `aitu-backend` with the usual prefix;
`--all` also takes the reviewed crops; about 30 s). On the old truths with `--all` it flags all four crops of this group (the nocturne
`dot-16`+`dot-16-pedal`+`reads-dot-16`, Rachmaninoff `lowres-hollow`, Debussy p0205 `sharp-key`, Liszt `grace-grupos`).
Counts over the **1 062 crops not reviewed by the user** (`flags.jsonl`, 130 crops flagged):

| Signal | What | Crops | Checked at zoom | Errors found |
|---|---|---|---|---|
| `dot-16` | a grupo of corcheas with one `8.` followed by its only `16` | 22 | - | - |
| `dot-16-pedal` | the same, the `8.` first and a fifth or more from the next head | 2 | 2 (Rachmaninoff preludes p0103, p0110) | 0 (real dotted rhythms) |
| `reads-dot-16` | the readings differ exactly there (8 8 against 8. 16) | 0 | - | - |
| `lowres` / `lowres-hollow` | upsampled low-resolution scan and a chord of 3+ heads / with figure ≤ negra | 21 / 16 | 1 (Rachmaninoff 3 p0027 l4 c1) | 0 |
| `sharp-key` | 5+ sostenidos or bemoles and no `x`/`bb` in the truth | 84 | - | - (population at risk) |
| `reads-x` | a reading has an `x`/`bb` the truth has not | 4 | 2 (Debussy p0383: two bemoles side by side for a second, not a `bb`; Schubert p0019: ♮♭) | 0 |
| `grace-grupos` | 2+ grupos of notas de adorno in a row (drawing fault) | 8 | 1 (Liszt p0023 l3 c5) | drawing fault confirmed |

The 6 crops of `list-sure.txt` are fixed above, so the round-2 sure signals (`cluster`, `ctx-clef`) have no known crop left among
the unreviewed ones. **Estimate.** The four misreadings of this round are rare (4 of 205 crops reviewed in round 3, 2 %) and no
cheap signal finds them with good precision: 0 of 5 flagged crops checked held one. Most at risk are the 16 `lowres-hollow` crops
(nearly all from the Rachmaninoff concerto 3 scan, where the same blurred hollow-head chords come back); recommended: one Opus
check of those 16 with the rule of section 4.3. `sharp-key` (84) is a population, not a list; a doble sostenido left out cannot be
seen in the `.ann`, only on the image.
