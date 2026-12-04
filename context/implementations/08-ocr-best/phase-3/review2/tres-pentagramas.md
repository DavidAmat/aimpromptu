# Review round 2, group `tres-pentagramas` (2026-12-04)

Only AI agents read this file. Agent: Opus 5.5 subagent of the orchestrator. Brief: README section 5 and the user's decision
"3 líneas de pentagramas: lo vamos a permitir y vamos a permitir intersecciones cruzadas".

Work files: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/` (`before/` = the old truths and their pairs,
`<crop>.ann` = the fixed truths, `<crop>.pair.png` = crop above, drawing below, `z/` = zooms, `sample5/` = the 5 crops checked
for the estimate, `detect.py`, `detect.tsv`, `grupo_staves.py`, `staff_order_all.py`).

## 0. What fails today for a línea of three pentagramas

Tried with the 7 truths and with a hand-written annotation (`THREE` in `ocr/tests/test_three_pentagramas.py`: grupos of U+L,
L+X, U+L+X and U+X).

| Step | Today |
|---|---|
| Format | Allows `X` as "an ossia or a third pentagrama" and grupos "between the two manos", but says nothing about how to **name** three pentagramas of one size, whether `X` is played, or whether a grupo may hold units of `X`. Finders named the top one `X` (p0415: `X U L`), or a two-pentagrama línea `X U` (p0092). |
| Validator, `lab.gold check` | Accept everything (a grupo across `X` and `U`/`L` validates `ok`). No rule on the names. |
| Second pass | Works: `X` → staff 3, place from the ctx order, **one** `beam` id per grupo across staves, times right. But the notes of `X` were never in `notes.pmn` (`extra-not-in-pmn`, "an ossia would sound twice"), so a third piano pentagrama did not sound. A ctx `X U` (no `L`) made an empty `L` pentagrama in the drawing (p0092: "un pentagrama inventado"). |
| Engine (`sheet/engrave/frames.py`) | **The fault the user sees.** `_plan` puts staff-3 chords in `extra_by` and computes their beam groups apart (`L._stems(extra_by)`): a grupo of U/L and X is drawn as two groups (the U/L part with short stubs, the X part alone). Staff 3 is drawn by `_draw_extra` in its own pen, only over the compases that hold its notes, not inside the brace, bar lines and system line only partly through it. |
| `aitu_ocr/drawing.py`, review page `/errores` | Use the engine: same fault. |

A grupo between `U` and `L` (staves 1-2) is already drawn joined (e.g. p0212 b3); only grupos that touch `X` are split.

## 1. Per crop

| Crop | What was wrong | Change | State |
|---|---|---|---|
| debussy p0415 l4 c2 | ctx `X=treble U=bass L=bass key=4#` from the segmenter's role (top pentagrama `extra:other-instrument`); the truth kept the top as `X` (drawn as an ossia above, grupos split). Notes, the 8va end, the `t1=3` bracket and the three grupos across the first two pentagramas were read right (zoomed: D6 C6 B5 G5 C5 / B5 D5 C5 B4, E1 with 4 ledger lines, B1). The grupos have **5** líneas gruesas (128th, the format stops at 64; written 64, comment kept). | ctx `U=treble L=treble X=bass key=0` (L treble: the clef change of compás 1; no armadura at the línea start, `key 6#` printed here); parts renamed X→U, U→L, L→X. | **Fixed.** With the current engine the three grupos are now drawn joined between U and L as in the print (checked zoomed). Left for the engine: X (bass, 2 notes) outside the brace. |
| beethoven sonatas_32 p0092 l2 c1-2 | Two pentagramas only; the segmenter labelled the upper one `extra:ossia` and the lower `single`, the finder wrote `X=treble U=bass`, the second pass drew an empty third pentagrama. Also compás 2: the lower voice is two grupos of 3 **corcheas** (one línea gruesa, zoom ×4), each first head with a second plain stem down (a dotted negra) whose puntillo the truth gave to the grupo (`bG1:16. b11=0/2`). | ctx `U=treble L=bass key=0`, parts X→U, U→L; `bG1:8 up b11`, `B1:8 up b11`, `bG2:8 up b12`, `B2:8 up b12`. | **Fixed**, drawing checked: two pentagramas, same notes. Engine fault left (other group): it prints the flat again on G3 later in the compás. |
| brahms works_1 p0174 l2 c3 | Two main pentagramas and **two** small ones below ("Ossia più facile", 16.2 px against 24 px per space). The segmenter found only 3 pentagramas, so the ctx had only `X=treble,small`; the ossia's mano izquierda was missing. All three "3" are fingering (over single notes of grupos of 4 semicorcheas, compás of 4 negras): the truth had `t1`, `t2`, `t3`. | ctx `U=treble L=bass X=treble,small Y=bass,small key=2b`; Y units added (F2:8, F3,C4:4, B3,bD4:4, grupo F4 D4 B3 F3 dn, grupo bD3 B2 A2 F3 up), every `t` removed. Zoomed every head of the 4 pentagramas. | **Fixed truth.** Drawing: no tresillo now; Y is dropped (`staff-dropped`: the app's sheet has one pentagrama extra), so the drawing shows only the X ossia. |
| debussy p0195 l3 c1 | Truth right (zoomed the grupos b3, b4 across U, L, X: nC4 nG3, B3 under the C4 ledger, nF3, nG3, nD3). | none | **Drawing fault left for the engine** (b3/b4 split at X, X outside the brace). Other engine faults seen: becuadros drawn again inside the compás. |
| debussy p0208 l2 c1 | Grupos b1, b2 join X and L (right). The last grupo b4 (U: #A5 B5 #C6 D6) has 3 líneas gruesas, not 2 (zoom ×4: two white gaps, as b3). | `b4` units `:16` → `:32`. | **Fixed truth**; the X+L grupos stay split until the engine change. Engine: the printed `nB3` is not drawn. |
| debussy p0351 l3 c1 | Truth right (U `bD4 bB3 bA3 bG3 bE3`, L chord G3,B3,D4 with two stems, X `D3 G2 D2 G2 D3`; b2 = L chord + X grupo with `t2=6`). | none | **Drawing fault left for the engine** (b2, b4, b6 split at X). Engine: flats drawn again in grupos 2 and 3. |
| debussy p0352 l4 c1 ("ya explicado") | The same three-pentagrama problem as p0351 (X chords with two stems: up to the L grupos of fusas, down to one corchea beam; the drawing split them and gave the X chords flags). Not small notes: every head has the normal size. One error of the truth: the held F3 of U (3 ledger lines, zoom ×5) is a **hollow** head with a stem: a blanca. | `U: ~F3:4 up` → `U: ~F3:2 up`. | **Fixed truth**; drawing fault left for the engine. |

All 7 files: `gold check` prints `ok` (no warning). Old p0415 and p0092 now give the new warning `staff-order`.

### To accept (do not run here; the orchestrator runs it)

```text
T -m lab.samples accept debussy__full_works__p0415__l4__c2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/debussy__full_works__p0415__l4__c2.ann --gt "user review 2 + opus fix" --fix-ctx
T -m lab.samples accept beethoven__sonatas_32__p0092__l2__c1-2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/beethoven__sonatas_32__p0092__l2__c1-2.ann --gt "user review 2 + opus fix" --fix-ctx
T -m lab.samples accept brahms__works_1__p0174__l2__c3 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/brahms__works_1__p0174__l2__c3.ann --gt "user review 2 + opus fix" --fix-ctx
T -m lab.samples accept debussy__full_works__p0208__l2__c1 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/debussy__full_works__p0208__l2__c1.ann --gt "user review 2 + opus fix"
T -m lab.samples accept debussy__full_works__p0352__l4__c1 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/debussy__full_works__p0352__l4__c1.ann --gt "user review 2 + opus fix"
```

p0195 and p0351: truth unchanged (no accept). No sample to reject. The sample `beethoven…p0092…#barra-de-compas` says "X and U"
in its `shows` text (only text). p0415 c2 could get the subsections `linea-de-tres-pentagramas` and `grupo-entre-las-dos-manos`.

## 2. Cause

1. **The names came from the segmenter, not from the print.** `lab/prompts/images.py` `pentagrama_names` names every pentagrama
   with role `extra` `X` wherever it stands, and `check_ctx` forces the finder's ctx to those names. The segmenter (Phase 1) gave
   the top piano pentagrama of p0415 the role `extra:other-instrument`, the upper pentagrama of p0092 `extra:ossia` (and the lower
   `single`), and found only 3 of the 4 pentagramas of the Brahms ossia. The Sonnet transcribers copy `CTX` (the prompt says it
   wins), and the Sonnet check did not question it.
2. **The format could not say it.** Nothing said that three pentagramas of one size are the piano, how to name them, or that a
   grupo may hold units of `X`; so the readings followed the given names.
3. **The drawing could not show it.** Grupos touching `X` are split by the engine, so the user saw "no grupo" even where the truth
   had it (p0195, p0208, p0351, p0352, and p0415 once renamed).
4. **Classic readings errors**, unrelated to three pentagramas: fingering "3" read as a tresillo (Brahms, three times, in both
   readings and the check); the puntillo of an ignored stem kept and one línea gruesa read as two (p0092); 3 líneas gruesas read as
   2 (p0208); a hollow head on 3 ledger lines read as filled (p0352).

## 3. Prompt rule

**`transcriber.md`**, section "### Columns", replace its first paragraph by (and the same names in the check list item 1):

> `U: <units> L: <units>`: one part per pentagrama with a head in this column, in the order of the ctx line. **Count the five-line
> sets of `LINEA` first**: a línea gruesa far below a pentagrama, a row of ledger lines or a slur is never a pentagrama. The
> pentagramas of the piano (normal size) are `U`, `L` and, when the línea has three, `X`, **from top to bottom, whatever their
> clefs**: two claves de fa or two claves de sol do not make a pentagrama extra (Debussy writes the piano on three pentagramas:
> treble, treble, bass or treble, bass, bass). A small pentagrama (an ossia, "Ossia", "più facile", an orchestra part) is `X`,
> a second one `Y`, with `,small`. If `CTX` names them otherwise (the validator warns `staff-order`), write the ctx line with the
> right names and the clefs in force, keep its armadura, and add `# ctx fixed: <what the línea shows>`. A pentagrama with no head
> in this column is left out; silencios are never written.

Section "### Grupos", first sentence, replace by:

> Every unit of a grupo has the same `b<id>`. A grupo may join notes of any two or all three pentagramas of the piano (`U`, `L`,
> `X`): each unit is written in the part of the pentagrama its head is on, with its own stem side (a grupo whose stems come down
> from `U` and up from `L` to one línea gruesa between them is `U: D6:64 dn b1` … `L: B5:64 up b1`). A small pentagrama has its
> own grupos.

Section "### Printed numbers", add: **A "3" printed over one head, or with no bracket and no grupo under it, is fingering: no `t`
tag.** (The `fingering` group may already propose this; one sentence is enough.)

**`pattern_finder.md`**, after line 19 (the línea id and its pentagramas):

> The pentagramas given are a guess of the segmenter. Name them from the image: the piano's pentagramas (normal size) are `U L`,
> or `U L X` when there are three, top to bottom, whatever their clefs; a small one (ossia) is `X` (then `Y`) with `,small`. Count
> the five-line sets; never name a línea gruesa or a row of ledger lines.

**Code for the same rule (not mine, for the owner of `lab/prompts/images.py`)**: `pentagrama_names` should name the pentagramas
that are not `small` `U`, `L`, `X` top to bottom whatever their role, and only the small ones `X`/`Y`; then `check_ctx` and the
finder agree with the format. p0092 shows that a role `single` with an `extra` of the same size is a two-pentagrama línea.

## 4. Format and engine change

### Format (proposed text, `08-annotation-format.md`)

Section 3, replace the sentence "`U` is the main pentagrama … `X` (a second one, `Y`): an ossia or a third pentagrama." by:

> `U` is the main pentagrama of the mano derecha, `L` the main pentagrama of the mano izquierda. A línea of **three pentagramas of
> one size** (the piano on three pentagramas, as Debussy writes it) names them `U`, `L`, `X` from top to bottom, whatever their
> clefs; all three are played, and a column or a grupo may hold units of any of them. A **small** pentagrama is an ossia or the
> part of another instrument, `X` (a second one, `Y`), above or below; it is not played and has its own grupos.

Section 5, first paragraph: "A grupo may hold units of two or three pentagramas (a grupo between the two manos, or across the
three pentagramas of section 3) and units with `up` and with `dn`."

Open point: an alternative printed at **normal** size over a few compases ("Piano zu 7 Okt.", liszt early_and_late p0031 l4 c1,
segmenter role `extra:ossia`) is named `X` today and would be played by the new rule. Proposal: write it `,small` (not played),
or add a flag `,ossia` to the ctx later if more such crops appear (1 found).

### Done now (validator and second pass, with tests)

- `aitu_ocr/annotation/validate.py`: `third_staff(ann)` (the pentagramas of normal size begin `U L X`); warning **`staff-order`**
  (line 2) when the pentagramas of normal size are not `U`, `U L` or `U L X` in that order (`X U L`, `X U`, `U X`, `U L Y`…);
  warning **`grupo-ossia`** when a grupo joins a small pentagrama to a normal one. Warnings, not errors: the ctx is given with the
  crop, and `lab.samples accept` only prints warnings.
- `aitu_ocr/second_pass/build.py`: `played_extra(extra)` (not small, below `L`) and `pmn_of(..., extra_staff)`: the notes of a
  third piano pentagrama are in `notes.pmn` with `ExtraStaff.hand` (2, the mano izquierda); a small or misplaced `X` stays out
  (`extra-not-in-pmn`). `__init__.py` passes `walk.extra`; `README.md` says it.
- Tests: new `ocr/tests/test_three_pentagramas.py` (17: the hand-written U L X annotation with grupos U+L, L+X, U+L+X, U+X has no
  problem; `staff-order` on 6 wrong namings and quiet on 7 right ones; `grupo-ossia`; the second pass gives X `below`, not small,
  hand 2, one beam id per grupo over staves {1,2}, {2,3}, {1,2,3}, {1,3}, all 12 heads in `notes.pmn`, `frames.check` clean; a small
  or above `X` stays out of `notes.pmn`). Changed `test_second_pass_crops.py::test_a_second_pentagrama_extra_is_left_out_and_listed`
  (its `Y` is now `,small`; the normal `X` below is played). OCR suite: **656 passed, 72 skipped**.

### Engine plan (for when the engine is free; `aitu-backend/src/aitu_backend/sheet/`)

Condition everywhere: `third = sheet.printed and sheet.extra_staff is not None and not sheet.extra_staff.small and
sheet.extra_staff.place == "below"` (the same rule as `second_pass.build.played_extra`; a helper `frames._third_staff(sheet)`).
Old sheets and an ossia (small, or above/between) draw as today.

1. **Beam groups across the three staves** (`engrave/frames.py` `_plan`, ~line 648): when `third`, put staff-3 chords in
   `by_staff[(0, 3)]` (not `extra_by`), so `L._stems(by_staff)` makes **one** group per beam id; in `layout._stems` (~line 770)
   mark a group cross when `len(staves) >= 2` (today `== 2`) and keep the printed `Note.stem` (do not force staff 1 down, staff 2
   up when the sheet is printed: `_printed_stems` already sets the sides). `extra_beams` stays empty; `_group_pads` gets one dict.
2. **Staff 3 as a staff of the system, at full size, over the whole línea** (`frames._draw_system`, ~1215-1380): `k3 = 1`; no
   `_extra_segments` stretches (its lines from 0 to `end_x`); its header clef and armadura with the other two
   (`for staff in _staves(sheet)` instead of `(1, 2)` in the header, the key changes and the clef changes loops); its chords in
   `sys_chords` (drop the `c.staff != 3` filter and the `_draw_extra` call); a second gap `gap2` between staff 2 and 3 computed as
   `gap` (ink of staff 2 below, of staff 3 above, `opts.min_staff_gap`, and `_cross_need` for groups that join 2 and 3), and
   `x_top = 4 + gap + 4 + gap2`; `sysm.extra_top = x_top`, `sysm.extra_space = 1.0` (so `svg.py` offsets staff 3 and the row has
   `extra_top`/`extra_bottom`); `ymin`/`ymax` with staff 3.
3. **Cross beams with a top per staff**: `layout._draw_printed_beam(pen, members, bass_top=…)` and `_cross_need`,
   `_draw_cross_beam`, `_outside` take `tops = {1: 0.0, 2: 4 + gap, 3: x_top}` instead of one `bass_top`; each stem runs from its
   head (its staff's y + top) to the beam line; a grupo of U and X passes over L (the beam between the stems, as printed: p0415's
   beams stand between U and L; a U+X grupo is rare). Members are system-y; the beam is drawn after both gaps are known (move the
   cross-group drawing after `gap2`). No tuplet number on a cross group, as today (p0415's bracket "3" is not drawn: open).
4. **The system**: `L._vrv_brace(pen, bottom)` and the system-start line from staff 1 to the bottom of staff 3 (`x_top + 4`);
   `_bar_lines(...)` through the three staves (pass the bottom of staff 3; `_extra_bars` not used); frame lines to the new
   bottom; key lines (`opts.key_line`) to the new bottom.
5. **Tests and checks**: new `tests/test_sheet_printed_engine6.py`: a sheet U L X (third) with grupos {1,2}, {2,3}, {1,2,3},
   {1,3}: one beam polygon set per group, every stem of a group ends on it, staff 3 lines span the whole line, brace and bar lines
   reach staff 3, `extra_top` in the row; an `X=small` sheet and the 88 golden sheets draw the same. Then redraw the 7 pairs of
   this group and the 17 not-reviewed crops of section 5 with grupos that touch `X`, zoomed, against their crops.

Not in this plan: a second pentagrama extra (`Y`, Brahms: dropped, `staff-dropped`); 5 líneas gruesas (128th, p0415, the format
stops at 64). Engine faults seen in passing, for the group of signs: signs drawn again on notes altered earlier in the same compás
(p0092 G3, p0174 bD4, p0195, p0212 bB1, p0351 grupos 2-3) and a printed courtesy `nB3` not drawn (p0208).

## 5. Detector and count

`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/detect.py` (run from `aitu-backend` with `T`; `--tsv detect.tsv`):
every crop of `crops.jsonl` whose línea has 3 or more pentagramas in the stored segment JSON, with their sizes (`n`/`s`, small
below 0.85 of the largest space), roles, the crop's ctx and the truth's ctx, and the new warnings. `grupo_staves.py` lists the
pentagramas each grupo of the truth joins. `staff_order_all.py` runs the new warnings over **every** truth (also two-pentagrama
crops).

| | reviewed | not reviewed |
|---|---|---|
| crops with 3+ pentagramas | 22 | 91 |
| of them three of one size (piano on three) | 19 (17 with a truth) | 66 (57 with a truth) |
| of them a small ossia | 3 | 25 |
| truths with grupos that join `X` to `U`/`L` (drawn split today, drawn right after the engine change) | 7 | **17** |
| truths with `staff-order` (wrong names; the truth needs a new ctx) | 2 (p0092, p0415 c2: fixed here) | **6**: debussy p0415 l4 c1; liszt dances_for_piano_i p0027 l1 c2-3, p0031 l2 c1, p0032 l1 c1 (a piano pentagrama above the brace, named `X`); beethoven sonatas_32 p0406 l7 c1 and liszt rhapsodies_ii p0063 l3 c1 (two pentagramas named `U X` / `X U`) |

**Estimate of truths that need a change once the support exists**: the 6 above for sure (a rename of the parts and `--fix-ctx`,
mechanical, as p0415 c2 and p0092 here). Five not-reviewed three-pentagrama crops checked zoomed against the crop (p0374 l4 c2,
p0393 l4 c1, p0362 l2 c2, schumman_1 p0181 l5 c2, p0212 l3 c1; pairs in `sample5/`): **0 of 5** need a change for the
three-pentagrama support (their grupos across pentagramas are already written; the drawing is what fails). So about **4 of the
57** not-reviewed three-pentagrama truths need an edit (plus the 2 two-pentagrama ones: 6 in all), and 17 will draw differently
after the engine change. One more to decide: liszt early_and_late p0031 l4 c1 (an ossia of normal size, see section 4).

## 6. Engine (done)

The engine plan of section 4 is in, on top of `render-espaciado` and `render-colisiones` (their `sign_printed`,
`_printed_sheet_signs`, `_shared_stems`, `_same_side_shifts`, small notes at 0.6, `--overlaps` and `_sign_printed` in
`second_pass/build.py` are kept). Nothing committed. Work folder:
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/tres-pentagramas/engine/` (`before_tree/` the code before the change,
`ann/` the 174 truths drawn, `snap.py`, `audio.py`, `before_svg/` and `after_svg/`, `pairs/`, `changed.txt`).

**The rule.** `frames._third(sheet)`: a printed sheet whose pentagrama extra is `below` and not `small` has a third
pentagrama of the piano (the second pass makes `X` of `U L X` such a staff; it is played, section 4). A small or an
`above`/`between` extra is drawn as before (its own stretches and beam groups).

**What changed** (`src/aitu_backend/sheet/`):

- `engrave/frames.py`. `_APART` (3, or 0 for a third pentagrama; set with the sizes under the sheet lock) names the
  staff drawn apart; the filters of the extra (`_grace_room`, `_after_room`, grace notes after a note, trills, tail
  clefs) read it. `_plan`: the chords of staff 3 join the hands' beam groups, no stretches. `_draw_system`: staff 3
  drawn as the hands' staves are (header clef and armadura, armadura and clef changes, octava lines, its chords with
  the hands'), `extra_top = bass_top + 4 + gap2` (`gap2` by the ink between the lower staff and it, as `gap`, and the
  need of groups across them), the bar lines (repeat dots on the three), the start line, the key lines and the brace
  reach its bottom line. `_printed_group` reads the upper staff of the group. Module docstring.
- `engrave/layout.py`. `_stems`: a group across 2 or 3 staves is a cross group (default stems: the upper staff's down,
  the others up; the print's sides win). `_draw_printed_beam`, `_draw_cross_beam`, `_draw_cross_beam_vrv` take
  `tops` (system y of each staff's top line); a group is placed in the y of its upper staff and moved by its top line
  (`_lift`; without it a group of `L`+`X` with stems up was pulled to the middle line of `U`, seen on p0383). `_cross_need`
  takes the two staves. Old sheets: same numbers (`_lift` keeps `-v` when the base is 0).
- `sheet/data.py`: the `ExtraStaff` docstring says what a below, normal-size extra is.

**Proof.**

- The 222 stored audio sheets of the database (`.f1` under `.database/`, library history and lab; the frames engine,
  `Options(width=60)`): SVG sha256 before and after **identical** (`audio_before.tsv`, `audio_after.tsv`). The golden
  tests of the bars engine pass (in the suite below).
- `--overlaps` (strict, white 0) on the 150 crops of `render-espaciado/crops.txt` plus my 7 and the 17: **0 crops with
  overlaps** before and after (174 crops, 0 errors). 24 drawings changed, all crops with three pentagramas of one size
  (the 7, the 17 less p0415 l4 c1, and p0199 l1 c3, p0205 l3 c2, p0382 l1 c2 of the 150).
- Pairs (`engine/pairs/<crop>.png`, crop over drawing) checked zoomed against the print, per crop below.

**Per crop** (the 7 of this group, then the 17 not reviewed with grupos joining `X`):

| crop | state |
|---|---|
| debussy p0415 l4 c2 | three staves, brace and bar lines through them; grupos U+L as printed |
| beethoven p0092 l2 c1-2 | two pentagramas (fixed ctx): drawing unchanged |
| brahms p0174 l2 c3 | `Y` small ossia: drawing unchanged (an ossia stays apart) |
| debussy p0195 l3 c1 | the U+L+X grupo is one beam over the three staves, as printed |
| debussy p0208 l2 c1 | the L+X grupos joined, as printed (no `5`: no tuplet number on a group across staves, as before) |
| debussy p0351 l3 c1 | L+X and L+U grupos with the shared stems, as printed |
| debussy p0352 l4 c1 | X chords' stems up to the L beam, as printed |
| debussy p0364 l4 c2, p0365 l2 c2, p0381 l1 c1, c2, p0390 l1 c1, p0399 l2 c4-5, p0402 l3 c1, p0406 l5 c1, p0410 l1 c1, p0411 l2 c1, p0412 l1 c1, l3 c2, l4 c1, l4 c2, p0418 l3 c1-2 | grupos joining X drawn as one beam, as printed; X's 8vb lines drawn (p0418) |
| debussy p0383 l3 c1 | L+X grupos with stems up: beam over the L heads, as printed (after the `_lift` fix) |
| debussy p0415 l4 c1 | unchanged: its truth names the top pentagrama `X` (`staff-order`), it stays an extra above until renamed |

Truth notes seen (not engine): p0412 l1 c1 has no low blanca under the first X note; repeated signs (the
`_printed_sheet_signs` rule) on p0352, p0381, p0383 as before; rests not written in several truths.

**Tests.** New `tests/test_sheet_printed_engine9.py` (13: which sheets have a third pentagrama, full-size staff over the
line with header clef, bar lines, start line, brace and repeat dots reaching it, key change, clef change and 8vb on it,
groups across 3 and 2 staves with the print's stems, each stem from its head to the beam, an all-up L+X group over the
middle staff, a mixed L+X group between them, a small extra below keeps its own groups). Changed:
`test_sheet_printed_engine3.py::test_a_sheet_with_no_bar_lines...` now uses `extra X=below,small` (a normal-size one is a
third pentagrama now). Container: `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr tests/test_pdf_piece.py
tests/test_llm_models.py tests/test_paste.py` **1 651 passed**. OCR: `ocr/tests` **682 passed, 72 skipped**.

**E3 of `render-espaciado.md` (a `gr` grupo in U and L at a column where one pentagrama has no note): not done.** It needs
a host for grace notes on a staff with no chord at that column, a cross-staff grace beam and a change of `place_graces`
in the second pass; the time went to the three-pentagrama work and its proofs. The crops (debussy p0341 l4 c1, c2,
p0354 l1 c1, p0359 l1 c3) draw as before.

The backend reloaded with the edits; the logs showed only health checks before the first edit.
