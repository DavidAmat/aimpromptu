# Review 2, group `adorno-tamano`: small notes against normal notes (2026-12-04)

Opus 5.5 subagent. 11 crops: the 10 of the group in `review2.csv` and the small notes of `chopin__archive__waltzes__p0073__l1__c1`
(group `armaduras`). Work files: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/` (`before/` holds the old `.ann`,
`<crop>.ann` the fixed one, `<crop>.pair.png` the new drawing, `<crop>.before.pair.png` the old one).

Head widths were measured with `images.py extent` on the crop (24 px per staff space). Normal filled heads are 25 to 34 px wide,
small heads 12 to 20 px wide (0.53 to 0.65 of the normal heads). The difference is always clear once it is measured.

## 1. Per crop

| Crop | What was wrong | Change | State |
|---|---|---|---|
| `schumman__piano_works_2__p0128__l1__c5` | The truth is right (`E6 F6:16 gr`, `#C4:8 gr/`). The drawing is the fault: the print's grace heads are 16 px against 30 px (0.53); the engine draws them at 0.75 with long stems and a full-size sostenido | none | drawing fault (E1) |
| `beethoven__sonatas_32__p0361__l1__c1` | The truth is right (the two pairs of fusas after the trinos are `gr`). The drawing is the fault: the print's heads are 18 px against 30 px (0.6); the engine draws 0.75, and it draws the upper pair with the stems up although the truth and the print say `dn` | none | drawing fault (E1, E2) |
| `chopin__archive__nocturnes__p0064__l1__c2` | The three beamed corcheas B4 B4 #D5 before the chord are notas de adorno (17 to 20 px against 27 to 28 px), written as normal notes | `gr` on the 3 units | fixed. Drawing: the grace stems are drawn up, the print and the truth say `dn` (E2) |
| `chopin__archive__polonaises__p0082__l1__c3` | The last grupo of 12 corcheas of the mano derecha is a free run of small notes (13 to 18 px against 25 to 30 px), written as normal | `sm` on the 12 units | fixed, drawn small. Drawing: the printed `nC6` of the 4th tresillo is drawn with no becuadro (E4) |
| `debussy__full_works__p0341__l4__c1` | The rising arpeggio of 8 fusas (L then U, one grupo) is printed small (16 to 19 px against 33 px) and is outside the 2/4 (the two dotted grupos fill it): notas de adorno | `gr` on the 8 units | fixed truth. Drawing fault: the grace grupo across both pentagramas is split (E3) |
| `debussy__full_works__p0341__l4__c2` | Same arpeggio, small, out of time. Also the joint of its two halves has one línea gruesa (as in c1), the truth had three | `gr` on the 8 units; `L: F4:32 up b1=3/1 gr`, `U: G4:32 dn b1=1/3 gr` | fixed truth. Drawing fault (E3) |
| `debussy__full_works__p0354__l1__c1` | "Notas pequeñas mal en el final del compás": the two chords joined by a short beam (`L: nC4,E4,G4:32`, `U: bD4,bG4,bB4:32`) are small (12 to 17 px against 27 to 28 px), before the normal chord `E4,G4,nC5:8` | `gr` on both units | fixed truth. Drawing fault: the upper chord is drawn at the end of the compás with flags, not beamed to the lower one (E3) |
| `debussy__full_works__p0359__l1__c3` | The three fusas (bE3, bA2 in U, bA2 in L, one grupo) are small (19 to 20 px against 30 to 35 px), outside the 2/4 | `gr` on the 3 units | fixed truth. Drawing fault: drawn unbeamed with flags, the engine prints `error check: f1 R: a grace note after no note` (E3) |
| `chopin__archive__mazurkas__p0009__l3__c4` | The two `gr/` (C3, E3) are a **silencio de semicorchea** (a slanted stroke with two hooks). The corchea after it is a semicorchea (short línea gruesa on its left; 1/8 + 1/16 rest + 1/16 + 2 negras = 3/4) | removed the 2 graces; `B2:16 up b1` | fixed |
| `beethoven__sonatas_32__p0427__l8__c1` | The two `E5,G5:4 gr` are a **becuadro** (2nd pair) and a **sostenido** (4th pair) before the Fa. Also the G2 negra has a hollow head of the same note beside it: by the user's rule (two heads of the same note side by side: one note, the lower value) it is one negra | `nF5:8`, `#F5:8`; `L: G2:1` removed | fixed. Drawing: the becuadro of `nF5` is not drawn (key 0) (E4) |
| `chopin__archive__waltzes__p0073__l1__c1` | The run of 13 corcheas under the 13 is small (12 to 16 px against 24 to 28 px): more than 8, `sm` | `sm` on the 13 units (`t1=13` kept) | small notes fixed. **The armadura is still the old `key=3b`** (the print has 4 bemoles): the notes are written on the current ctx/key lines; the group `armaduras` fixes the key (and, with it, the meaning of `D5` / `nD5` in the run) |

All fixed files pass `lab.gold check`; every pair was drawn and checked zoomed in.

### To accept (the orchestrator runs it; no ctx line changed in any of them, no `--fix-ctx`)

```
chopin__archive__nocturnes__p0064__l1__c2       /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/chopin__archive__nocturnes__p0064__l1__c2.ann
chopin__archive__polonaises__p0082__l1__c3      /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/chopin__archive__polonaises__p0082__l1__c3.ann
debussy__full_works__p0341__l4__c1              /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/debussy__full_works__p0341__l4__c1.ann
debussy__full_works__p0341__l4__c2              /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/debussy__full_works__p0341__l4__c2.ann
debussy__full_works__p0354__l1__c1              /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/debussy__full_works__p0354__l1__c1.ann
debussy__full_works__p0359__l1__c3              /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/debussy__full_works__p0359__l1__c3.ann
chopin__archive__mazurkas__p0009__l3__c4        /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/chopin__archive__mazurkas__p0009__l3__c4.ann
beethoven__sonatas_32__p0427__l8__c1            /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/beethoven__sonatas_32__p0427__l8__c1.ann
chopin__archive__waltzes__p0073__l1__c1         /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/chopin__archive__waltzes__p0073__l1__c1.ann   (merge with the armaduras fix: that group's file must keep these 13 `sm` tags)
```

Schumann p0128 c5 and Beethoven p0361 c1: no truth change.

### To reject

- `chopin__archive__mazurkas__p0009__l3__c4#grupo-con-notas-de-adorno`: the crop has no nota de adorno (a silencio was read as two).
- `beethoven__sonatas_32__p0427__l8__c1#grupo-con-notas-de-adorno`: the crop has no nota de adorno (a becuadro and a sostenido were read as two).

Both crops are then left with no accepted sample. `runs/phase3/derive.py` on the fixed files gives `figuras/negras` for both
(`derive.py <ann> | lab.samples tag`). Note: `derive.py` maps every `sm` to `adorno/notas-pequenas-de-orquesta`; for the polonaise and
the waltz (free runs, not orchestra) the right subsection is `adorno/carrera-de-notas-pequenas` (it derives that too for the polonaise).

## 2. Cause

- **No measure, only an impression.** Step 5 of `transcriber.md` says "compare every head with the normal heads of the whole línea ... a
  small one is clearly less (about two thirds)", but it asks for no tool. Sonnet measures positions (`lines`) and overlaps (`extent`),
  never sizes. In the images Sonnet reads (the crop at about 1 000 px, the línea at 13 px per staff space), a 17 px head beside a 28 px
  head inside a grupo with stems and beams does not look "clearly" smaller; at zoom 3 it does. Where the small notes are the whole grupo
  (polonaise, waltz, Debussy arpeggios) there is no normal neighbour inside the zoom box to compare with.
- **No time check.** The Debussy arpeggios (8 fusas) and the p0354 / p0359 chords make the compás longer than the 2/4 the other notes
  already fill. Nothing in the prompt says that notes left over after the compás is full are notas de adorno.
- **A small pentagrama is mixed up with small notes.** One reading (Liszt p0031, found by the detector) wrote "X pentagrama is printed
  small but the ctx does not say small: no sm tags": the prompt's sentence "Notes of a small pentagrama extra get no tag (the ctx says
  `small`)" was read as "no `small` in the ctx, so no tag".
- **The opposite error: silencios and signs are not looked at.** The prompt says silencios are never written, so the readings never
  identify them. A silencio de semicorchea (two round hooks on a slanted stroke) looks like two small heads with a slash, and was written
  `gr/` twice (mazurka). A becuadro (two small dark blocks) and a sostenido before a Fa were written as a small chord `E5,G5:4 gr`
  (Beethoven p0427): no check that a "small head" is an ellipse with a stem. The `# unsure` line of the mazurka shows the reading itself
  doubted it ("a flag is not clearly visible") and still wrote it.

## 3. Prompt rule (for `transcriber.md`)

**Replace step 5 of the Procedure** ("Sizes") by:

> 5. **Sizes, measured.** Measure two or three normal filled heads with `RUN -m lab.prompts.images extent CROP x0 y0 x1 y1` (a normal
>    filled head is 25 to 34 px wide at 24 px per staff space; when the crop has none, take them from the same pentagrama in `LINEA`).
>    Then measure every head that may be small: each head of a run of many notes, of an arpeggio or grupo squeezed before a note, of a
>    pair after a trino, every head that looks lighter or closer to its neighbours. A head of 0.75 of the normal width or less (about
>    20 px or less) is a small head; 0.85 or more is normal. Small heads take `gr` or `gr/` (at most 8, before or after a normal note,
>    outside the time of the compás) or `sm` (they keep the time, or a run of more than 8). Then add up the figures of each pentagrama:
>    notes left over when the normal notes already fill the compás are notas de adorno; measure them again. A head printed small is
>    small also when the ctx names no `small` pentagrama.

**Add to step 3** (List), after "every sign, dot, small head, ...":

> Also list every silencio (with its kind: corchea, semicorchea...). Silencios are not written, but you must know where they are, so
> that none is read as a note.

**Add to step 4** (Zoom), as a new bullet:

> - **every head you are about to tag `gr` or `gr/`** (scale 4): it must be a dark ellipse with its own stem. A silencio de corchea or
>   semicorchea (a slanted stroke with one or two round hooks at its upper left), a becuadro (two short vertical strokes and two thick
>   bars), a sostenido or a bemol is not a head. When it is not clearly a small elliptic head, do not write it.

**Check list for a transcriber, item 5**, becomes: "Small heads: measured with `extent` against the normal heads; `gr`, `gr/` or `sm`;
no silencio or alteración written as a nota de adorno."

The same sentences can go to section 4.1 of `08-annotation-format.md` (after the paragraph "`gr`, `gr/` and `sm` all mean that the heads
are small"): "Measure, do not guess: a small head is 0.75 of the width of the normal heads or less."

## 4. Engine changes for the render group (no change made here)

- **E1. Small notes too big.** `src/aitu_backend/sheet/engrave/vrv.py` `CUE = 0.75` (Verovio's graceFactor) is used for `gr` and `sm`
  heads, stems and beams. The prints measure 0.53 to 0.65 (Schumann p0128 c5 16/30 px, Beethoven p0361 c1 18/30, nocturne p0064 c2
  17-20/27, Debussy p0341 16-19/33, waltz p0073 12-16/24-28). At 0.75 the user reads them as normal notes ("renderizadas como normales").
  Proposal: 0.6 for the heads, stems and beams of `gr`/`gr/`/`sm`, and the alteraciones of these units at the same cue size (the sharp of
  the Schumann `#C4 gr/`, the becuadros and sostenido of the waltz run and of the nocturne graces are drawn full size).
- **E2. Grace stems always up.** The engine ignores `dn` on `gr` units (`grace_stem`: "always up"). The print and the truth say `dn` in
  nocturne p0064 c2 (B4 B4 #D5) and Beethoven p0361 c1 (D5 E5). It should follow the `up`/`dn` of the truth.
- **E3. A grupo of notas de adorno across both pentagramas is split.** When the units of one `gr` grupo are in U and L, each part is
  attached to the next note of its own pentagrama: Debussy p0341 c1/c2 (the lower half of the arpeggio is drawn before the last lower
  grupo, the upper half before the G5/A5, the beam is cut), p0354 c1 (the upper chord drawn at the end of the compás with flags), p0359 c3
  (drawn unbeamed with flags; `error check: f1 R: a grace note after no note`). It should be drawn as one grupo with a beam between the
  pentagramas, placed just before the next column of either pentagrama.
- **E4. Printed courtesy alteraciones dropped.** A sign written in the truth is not drawn when the key already gives that note: `nF5` in
  Beethoven p0427 c1 (key 0), the `nC6` of the 4th tresillo of the polonaise p0082 c3. The nocturne p0064 c2 gets a sostenido on the D5 of
  the chord that the print does not show. A written sign should be drawn as printed, and only written signs.

No format change is needed.

## 5. Detector

Script: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/adorno-tamano/size_detector.py` (whole dataset in 7 s; output
`detector_all.jsonl`, list `missing_small_unreviewed.txt`, overlay viewer `overlay.py <crop> <out.png>`).

It finds the filled heads of each crop image (thin stems removed, solid compact blobs that touch a stem on the right going up or on the
left going down, so bemoles, becuadros and gancho tips are left out), keeps those near a found pentagrama that is not `small` in the ctx
and, when the pentagramas match the ctx, at the height of a head of the truth; skips the clef and armadura area of a first compás. A head
is small when its width is 0.72 or less of the median normal width of the crop. Flags: `missing-small` (2 or more small heads, the truth
has no `gr`/`sm`), `few-small`, `no-small-found` (truth has `gr`/`sm`, none found).

On this group's 11 crops (old truths): `missing-small` on 6 of the 7 crops with missing small notes (missed Debussy p0359, 3 heads),
`no-small-found` on both opposite errors (mazurka, Beethoven p0427).

**Count over the crops not reviewed by the user (1 184 of 1 425 truths): `missing-small` 72** (21 with 4 or more small heads, 51 with 2
or 3); `few-small` 10; `no-small-found` 32.

Checked at zoom, 8 random `missing-small` crops not reviewed: 3 really wrong — `chopin__archive__etudes__p0068__l1__c2` (Op. 25 no. 1:
the arpeggios in small notes, only the melody normal), `brahms__works_1__p0059__l1__c5` (a rising arpeggio of 8 small fusas before the
chord), `liszt__rhapsodies__p0010__l5__c1` (a cadenza in small notes) — and 5 false (chord heads cut by the stem removal, beam pieces,
uniform prints). Also seen true in an earlier sample: `liszt__early_and_late_works__p0031__l4__c1` (the cadenza of all three
pentagramas printed small, no `sm`), `mozart__piano_concerto_no9__p0006__l4__c1` (Eingang run in small semifusas). The true ones were all
in the band of 4 or more small heads (3 of 4 there), none in the band of 2 or 3 (0 of 4).
**Estimate: about 20 of the 72 really miss small notes** (about 15 of the 21 with 4 or more, about 5 of the 51 others). A cheap next
step: a Sonnet check, crop by crop, on the 21 of the strong band with the new rule of section 3.

`no-small-found` is weak: 3 of 3 checked are real graces that the detector misses (isolated small heads with a slash or at the edge), so
it does not count opposite errors. For those (a silencio or a sign taken for a nota de adorno), the rule of section 3 (zoom on every
`gr` before writing it) is the guard.
