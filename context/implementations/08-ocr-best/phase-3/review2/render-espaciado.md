# Review 2, group `render-espaciado` (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: the geometry of printed sheets like the print (width of grupos and columns,
notas de adorno close to their note). Also handled: the drawing faults D1 to D5 of `columnas.md` and E1 to E3 of
`adorno-tamano.md` (sent by the orchestrator). Nothing committed. Work folder:
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review2/render-espaciado/` (`measure.py`, `experiment.py` + `v1.py`, `v2.py`,
`regress.py`, `gaps.py`, `pairs.sh`; `before/` and `after/` pairs; `before*.csv`, `after*.csv`, `*.txt`).

## 1. The measure

`measure.py`: for each crop, the **print width** is the span of its compases on the page (segmentation JSON of the
page, PDF points / staff space): from the left bar line of the first compás (first compás of a línea: from the end
of the context zone, clefs, armadura and time signature) to the right bar line of the last. The **drawing width** is
what `aitu_ocr.drawing` draws (natural width + `SLACK`) less the header (clefs, armadura); `natural` is without the
slack. Ratio = drawing / print. The frozen list `crops.txt`: 150 crops (the 10 crops of `render-espaciado` and
`columnas`, the 2 crops named in the brief, then a seeded round robin over the prints). `--all` measures every
accepted crop (1 414) and gives the **within-línea spread**: the deviation of log(ratio) from the mean of its línea
(552 crops on líneas with two crops or more). It removes the stretch of each printed línea (justification), which
the drawing cannot know, and keeps the engine's own error.

| | drawn median | p10 | p90 | mean abs log | natural median | within-línea std / mean abs dev |
|---|---|---|---|---|---|---|
| 150 crops, before | 0.942 | 0.689 | 1.231 | 0.192 | 0.854 | (8 crops only) |
| 150 crops, after | 0.918 | 0.666 | 1.146 | 0.182 | 0.918 | |
| 1 414 crops, before | 0.946 | 0.687 | 1.254 | 0.199 | 0.863 | 0.121 / 0.082 |
| 1 414 crops, after | 0.922 | 0.674 | 1.192 | 0.199 | 0.921 | 0.110 / 0.073 |

Per column count (150 crops, after, drawn): 0-4 columns 0.891, 5-8 0.902, 9-13 0.902, 14-19 0.990, 20+ 1.015 (before
0.962, 0.933, 0.911, 0.991, 1.034).

- "Before" drew with `SLACK` 2.0 spread over the gaps (a short crop got up to 0.7 staff spaces more per gap); now
  the drawing is its natural width, so drawn = natural. The engine's own width went from 0.854 to 0.918 of the
  print, its spread within a línea down by 11 % (0.082 to 0.073), the p90 tail from 1.23 to 1.15.
- **Target: a median of about 0.92 to 0.95, not 1.0.** The print holds what the drawing does not draw (silencios,
  dynamics, words, fingering) and each línea is stretched to the page width (the within-línea test shows that this
  stretch is most of the spread: 0.20 mean abs log in total, 0.07 inside a línea). Scaling everything up to 1.0
  would widen the grupos, which the user says are already too wide; the room was added only where the prints show
  it (lead after the bar line, signs and grace notes, steps across the hands).
- A sweep (`experiment.py`) showed the room of beamed notes by figure (`BEAMED_ROOM`) is right (x 0.9 to 1.1 gives no
  better spread), and a regression of the print width on the parts of the engine's width gave beamed x 1.01,
  unbeamed x 0.98, and the fixed parts (lead, end, bar lines) x 1.27: hence the longer lead.
- Worst crops left: one or two columns with silencios (`scherzos p0034 l3 c5` 0.37, `liszt p0078 l5 c1` 0.47),
  very stretched líneas (`polonaises p0058 l2 c2` 0.55, `beethoven piano-compositions-i p0088 l4 c1` 0.50) and
  `schumman piano_works_2 p0156 l5 c11` 1.82 (8 staff spaces of print for 3 columns).

## 2. What changed (printed sheets only; audio sheets draw as before)

`engrave/frames.py`:
- `_printed_gaps`: a note asks its room up to the next column of **any** hand that starts when it ends (was: of its
  own hand). A grupo that goes from one hand to the other keeps one step per note (D1: liszt p0055, debussy p0096).
- The next column's signs and grace notes stand in the white after the note: `max(room + grace room, right of the note
  + white + left of the next column)`, white `SIGN_WHITE` 0.3, before grace notes `GRACE_WHITE` 1.0 (`_grace_room`).
  The note before the grace notes keeps its room; the grace notes come on top (polonaise p0058).
- `_facing_stems`, `FACING_STEMS` 1.0: in one grupo across the hands, a stem up then the stem down of the next column
  stand at least 1 staff space apart (they read as one chord across the staves otherwise; D1).
- Grace notes after a note (`_after_span`, `_after_room`, `_place_graces_after`): placed by their time, before the
  next column of any hand (or the bar line), with room only when the gaps there are short (no room added on top of
  the room of the other hand's notes under them); a grace unit written on the line of a column of the other hand
  stands on that column's x (D3, impromptus p0014: the Sol# on the Do). They keep their own octava, and the octava
  line of their chord ends before them (D4, debussy p0199: they were drawn an octave low).
- `PRINT_LEAD`: the first column of a line at least 2.2 staff spaces after the header (the prints of the dataset have
  about 2.4 from the bar line or the armadura to the first head; the old 1.2 was the short part of the regression).
- `PRINT_CUE` 0.6 and `_sizes`: small notes (grace notes, `sm`) of a printed sheet at 0.6 of a normal head (E1: the
  prints measure 0.53 to 0.65), heads, signs, flags, stems and beam lines; it sets `layout.GRACE_SCALE` and `vrv.CUE`
  while a printed sheet is planned or drawn, under an `RLock` (every sheet takes it, so an audio sheet never sees
  the printed size). `plan`/`draw` are wrappers of `_plan`/`_draw`.

`engrave/layout.py`:
- `PRINT_GRACE_GAP` 0.15 (was 0.4): the last grace note almost touches its note's signs (`_grace_positions`,
  `_extents`); order kept: grace note with its small sign, the note's sign, the note.
- `_graces_down`, `_draw_lone_grace_down`: grace notes `dn` have stems down, the flag under the stem, the beam of a
  group below (E2; beethoven p0361, nocturnes p0064).
- The sign of an `sm` note is drawn small, against its head (concerto p0034).

`engrave/vrv.py` (allowed by the orchestrator for E1/E2): `beam(cue=True)` takes a beam below when asked; the cue
stem anchor below at the cue size.

`ocr/aitu_ocr/second_pass/timing.py`: `_rested`: when the note before a unit in its voice (pentagrama and stem side)
ended at or before the column before, the voice had a silencio; the unit comes back after a silencio of that note's
figure, not when a note of another voice ends (schumann p0131: a column was put at the end of a blanca con puntillo
of the other voice, 5 staff spaces of gap; this was the "grupos de 4 demasiado grandes").

`ocr/aitu_ocr/drawing.py`: `SLACK` 2.0 to 0.01 (the slack was shared among the gaps of a one-line drawing).

Docs: `documentation/services/backend/sheet-drawing.md`, a paragraph at the end of section 5c.

## 3. Per crop (pairs in `after/`, before in `before/`)

| Crop | Before | Now | State |
|---|---|---|---|
| schumman piano_works_4 p0131 l1 c1 | ratio 1.14; a 5-space gap after the blancas con puntillo (time guess) made the grupos of 4 wide | 1.05; the grupos of 4 about the print's width | fixed |
| debussy p0382 l1 c2 | 0.49, everything packed: the signs of the U chords over the L chords | 0.75; each chord with its signs in its own step, like the print (the print línea is very open) | fixed (spacing); repeated ♭♮ on each U chord left (signs) |
| chopin polonaises p0058 l2 c2 | the L grace note right after the grupo | a white step, then the grace note close to the Sol | fixed; the U corcheas start after the blanca: truth (the first U chord is in the blanca's column in the print) |
| chopin piano_concerto_2 p0034 l4 c4 | grace far from its note; `sm` notes wide apart | grace almost touching, small notes 0.6, small becuadro; steps as the print | fixed |
| liszt rhapsodies_ii p0055 l5 c3 (D1) | L and U heads 0.95 apart, stems on one x | 1.9 to 2.7 per step, two stems 1 space apart | fixed |
| debussy p0096 l2 c1 (D1) | L note glued to the first U note | one step apart, the drawing matches the print | fixed |
| debussy p0168 l1 c2 (D2) | spacing fine | same | D2 left (structure of `=` heads, render-colisiones) |
| chopin op2_variations p0003 l1 c2 (D5) | gap gone with the truth fix | small notes 0.6 | D5 left (minor); repeated becuadro on the second E5 left (signs) |
| chopin impromptus p0014 l1 c5 (D3) | small notes after the Do with a white gap | the Sol# on the Do's x, the La after it | fixed; extra becuadro on the A5 small note left (signs) |
| debussy p0199 l1 c3 (D4) | small notes after the blanca, stems up, an octave low | before the blanca, stems down, right octave, 8va ends before them | fixed; the blanca is drawn just after the redondas because its time is guessed at the end of the redondas (no silencio written) |
| schumman piano_works_2 p0128 l1 c5 (E1) | grace and its sostenido full size | 0.6, small sostenido, order right | fixed; drawing still 1.36 of the print |
| beethoven sonatas_32 p0361 l1 c1 (E1, E2) | upper pair stems up | stems down with the beam below, small | fixed |
| chopin nocturnes p0064 l1 c2 (E2) | stems up | stems down, beam below | fixed (the L arpeggio is not drawn: not spacing) |
| debussy p0341 l4 c1, c2, p0354 l1 c1, p0359 l1 c3 (E3) | a `gr` grupo in U and L split | same | **left**: needs an engine feature (below) |

## 4. Left for `render-colisiones` (not fixed here)

- **Signs repeated** that the print does not have: ♭♮ on every U chord of debussy p0382 (the truth writes them on the
  first only), the becuadro of the second E5 in op2 p0003, a becuadro on the A5 small note in impromptus p0014. The
  sign rule of the printed sheet (`printed_signs`) seems to repeat a sign inside the compás.
- **D2** (debussy p0168): `B3,D4:16 dn b3 =D4,E4:8 up b2`: E4 is drawn half a step to the left (the voice shift of a
  second) on its own stem, and the second stem from D4 ends on a short piece of beam. Print: one x, D4+E4 on one up
  stem (E4 right of the stem) to the b2 beam.
- **D5** (op2 p0003): the blanca colgando shares the down stem of F4; the print gives it its own stem half a head left.
- **Segundas**: the side of the second follows the engine's rule, not the print (p0168 D4/E4).
- **Stems through heads**: none seen in these crops after the change (liszt and debussy p0096 had two stems on one x:
  fixed by spacing).

## 5. For the orchestrator

- **E3 (not done)**: a grupo of notas de adorno with units in U and L leading to a note of one pentagrama (debussy
  p0341 c1, c2, p0354 c1, p0359 c3). The engine hangs grace notes on the next chord **of their own pentagrama**; the L
  half has none at that column. It needs a host for grace notes on a pentagrama with no chord there (an invisible
  chord, or grace notes drawn on their staff at another staff's column), plus the cross-staff beam of the grace group
  and `place_graces` (second pass) leaning the run on the next timed column of any pentagrama. About a day of engine
  work with tests; p0359 also prints `check: a grace note after no note` (U graces with no U note in the compás).
- **Truth notes seen** (not my files): polonaise p0058 c2, the first U corchea chord belongs on the blanca's line;
  debussy p0199 c3 and schumann p0131 c1 depend on time guesses around silencios not written (the drawing is right
  for their truth).
- The review page redraws by itself; the backend reloaded with the engine edits (no AI job or transcription ran: the
  logs showed only health checks).

## 6. Tests

- Engine, in the container: `tests/test_sheet_*.py`, `tests/test_part_sheet.py`, `tests/omr`: **1 562 passed**
  (the golden and drawing tests of audio sheets unchanged). Changed: `test_sheet_printed_engine.py` (the "printed flag
  alone" test sets the new printed size and grace gap back to the style's), `test_sheet_printed_engine4.py` (one
  printed small grupo at `PRINT_CUE`), `test_sheet_printed_engine5.py` (grace sizes at `PRINT_CUE`; the stem window of
  the negra grace test). New: `tests/test_sheet_printed_engine7.py` (7 tests: white step and closeness of a grace
  note, order and small sign, the note before keeps its room, small size restored for other sheets, stems down,
  width of a grupo of semicorcheas, a grupo across the hands, grace notes after a note on a column of the other hand).
- OCR: `ocr/tests` **652 passed, 72 skipped**. Changed: `test_drawing_draw.py` (natural width bound 15 to 12). New:
  `ocr/tests/test_second_pass_rest_guess.py` (2 tests).
