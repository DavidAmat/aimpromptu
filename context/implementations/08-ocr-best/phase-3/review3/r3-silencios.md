# Review 3, group `r3-silencios`: silencios in both hands leave blank space (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: `review3/README.md` + `review2/README.md`; built on `review2/render-espaciado.md`
and the three round-3 render reports (`r3-alineacion`, `r3-adorno-dibujo`, `r3-adorno-dos-manos`: their rules are
untouched). Nothing committed, accepted or rejected. Work folder:
`/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-silencios/`: `before/` (the 3 accepted `.ann`), the 3 fixed `.ann`,
`pairs0/` (before), `pairs1/` (after), `z/` (drawings at x2), `spot/` (detector spot checks), `before_tree/` (engine
and second pass before my edits), `ann_snap/` (the 1 423 accepted `.ann` used), `regress.py`, `reg_before.tsv`,
`reg_after.tsv`, `audio_before.tsv`, `audio_after.tsv`, `detect.py`, `detect_all.txt`, `detect_unreviewed.txt`.

## 0. Can the engine infer the gap? No: the truth must say it

- The `.ann` has no silencio and no meter (time signatures are not written). The second pass puts a column where
  the notes before it end. Beethoven p0137: `C4:8` / `D4:32`, nothing else: the fusas are put at 1/2 negra, the
  print has them at 15/8 (2/4: corchea, two silencios de corchea, one de semicorchea con puntillo). Rachmaninoff
  p0006: the tresillo of the mano izquierda comes after three silencios in both hands; nothing in the `.ann` says so.
  A compás shorter than the meter of its página (from the other crops) shows that time is missing, but not where
  (start, middle or end): not computable.
- Chopin rondó p0092 has the right times already (the L `bA1:4.` ends at 1.5 negras, where `E4`/`G1` stand), but the
  print has a column at 1 negra with only the U silencio de corchea; the room comes from that point of time
  (a negra, then a corchea), which no figure written today gives.

So the smallest right solution is a **format addition**: one line for a vertical line of the print where silencios
stand and no head, with its length. Old `.ann` stay valid and draw byte-identical.

## 1. Per crop

Gap between the two note columns, staff spaces (print: crop px / 24; drawing: engine x).

| Crop | Fault | Change | Print | Before | After | State |
|---|---|---|---|---|---|---|
| `beethoven__piano-compositions-i__p0137__l3__c3` | the three columns of silencios of both hands (8, 8, 16.) not in the truth: corcheas and fusas drawn together | `rest 8`, `rest 8`, `rest 16.` between the two columns | 13.7 | 2.6 | 9.8 | **fixed** |
| `chopin__archive__rondeaus__p0092__l2__c4` | the column of the U silencio de corchea (L holds `bA1:4.`) not in the truth | `rest 8` before `E4`/`G1` | 18 | 3.8 | 5.9 | **fixed** (the print's línea is justified very wide: 3 columns in 27 staff spaces; the drawing follows the measured spacing model, 0.95 of a note's room per silencio) |
| `rachmaninoff__nocturnes__p0006__l1__c2` | four columns of silencios of both hands (8 8 under the tresillo bracket, then a negra in both; then U blanca + L negra) not in the truth | `rest 8`, `rest 8`, `rest 4`, `rest 4` before the L tresillo | 16.7 | 4.1 | 14.4 | **fixed** |

Every fixed `.ann` passes `lab.gold check` (`ok`), the second pass gives 0 problems, `--overlaps` 0. Seen zoomed
(`pairs1/`, `z/`) against the print: the heads, signs and flags are as before, the blank is where the print's
silencios are, and nothing is drawn for them. Times now: Beethoven fusas at 15/8 negras and the compás ends at 2
(2/4); Chopin unchanged (the run is placed back from the next column: 1 to 1.5); Rachmaninoff tresillo at 7/2 (the
silencios under the bracket count as plain corcheas: no `t` tag, a small error of time, not of order).

## 2. Cause

Not a Sonnet error: the format said "silencios are never written", and the engine draws a printed sheet by what is
written ("never the time between columns"), so a point of time with only silencios had no place at all. Review 2
added the rule that silencios are recognised (then ignored); this group makes the column of silencios a line.

## 3. Prompt rule (`lab/prompts/transcriber.md`, +52 words)

1. Section "Columns", end of the first paragraph: **replace** "silencios are never written." by:
   ```text
   a silencio beside a head is not written; a vertical line with silencios and no head is a `rest` line (Marks).
   ```
2. Section "Marks", table, **add** a row:
   ```text
   | `rest 8` | a column of silencios: a vertical line with silencios and no head in any pentagrama (both manos rest, or one rests beside a held note); the figure and puntillos of its shortest silencio (`rest 16.`); not inside a grupo |
   ```
3. Section "Never written": "Silencios;" **becomes** "Silencios (except a column of silencios: `rest`);".
4. Procedure step 3: "(silencios are not written)" **becomes** "(only a column of silencios with no head is written,
   `rest`)".

## 4. Format and engine change

### Text for `08-annotation-format.md` (the orchestrator merges it)

- Section 4, first bullet: "A hand that rests gives no line: silencios are never written." **becomes** "A hand that
  rests gives no line: a silencio is not written, except a column of silencios (section 7, `rest`)."
- Section 7, table, **new row**: `rest 8` | A **column of silencios**: a vertical line of the print where silencios
  stand and no head of any pentagrama (both manos rest there, or one rests while the other holds a note). The value
  is the figure of its shortest silencio with its puntillos: `rest 8`, `rest 16.`, `rest 2`. It is drawn as blank
  space, the room a note of that figure takes.
- Section 7, **new bullet** after the table:
  > - **Columns of silencios.** One `rest` line per vertical line of silencios with no head, at its place between
  >   the column lines (after a `bar` when it starts the compás, before it when it ends the compás). A silencio on the
  >   vertical line of a head (of any pentagrama) is not written, and a silencio inside a grupo is not written
  >   (section 5.3). Silencios of two pentagramas on one vertical line are one line with the shorter figure; a
  >   silencio under a tresillo bracket keeps its printed figure (no `t` tag).
  >
  > ```text
  > U: C4:8 up L: C3:8 up
  > rest 8
  > rest 8
  > rest 16.
  > U: D4:32 up L: D3:32 up
  > bar
  > ```
- Section 9: "Silencios;" **becomes** "Silencios (except the columns of silencios of section 7);".
- Section 10, item 7: after "wavy lines;" **add** "columns of silencios with no head (`rest`);".
- Section 11, "Items": after "a printed number of section 6 (...)" **add** "and a column of silencios (`rest`: its
  figure, in its gap, like a bar line)".

### Code (old `.ann` parse, validate and draw as before)

- `ocr/aitu_ocr/annotation/model.py`, `parse.py`, `validate.py`: mark kind `rest` (`Mark("rest", None, "16.")`);
  parse errors say the form; `bad-value` check; new warning `rest-in-grupo` (a `rest` between two units of one
  grupo). `write` and `canonical` need no change.
- `ocr/aitu_ocr/metrics/compare.py` (+ README): a `rest` line is an item like `bar` (figure, gap). **Choice for the
  orchestrator:** until the flagged truths (section 5) are read again, a reading that writes `rest` against an old
  truth gets "extra" items; to avoid it, drop `"rest"` from that tuple (one word) until the truths are done.
- `ocr/aitu_ocr/synth/mei.py`: a `rest` mark is skipped (MEI had raised `Unsupported`; the clutter draws rests).
- Second pass: `model.py` (`ColRec.rest`; a column of silencios is never a grace column), `walk.py` (a `rest` line is a
  column with no units, `rest_length`), `timing.py` (`_place_rests`: a run starts at the earliest time a pentagrama of
  the compás is free after the column before, or later so that it ends where the next column's notes put it; the next
  column starts at its end or later; at a compás start / end it starts there / extends the compás; grace runs lean on
  the next column with notes), `build.py` (`Sheet.rests = [(frame, len_ms)]`), README "Time".
- Engine (printed sheets only): `sheet/sheet/data.py` `Sheet.rests` (default empty, not in F1: a sheet the app
  stores from the OCR keeps the times, not the rest points); `engrave/frames.py` `_rest_room`: the gap holding
  silencios is at least the room to the first one (by time) plus `model.rest` (0.953, measured) of a note's room from
  each to the next point; silencios after a bar line stand after it (`Layout.bar_shift`, used by `_bar_spots`),
  before the first column they widen the lead (`Layout.rest_lead`, `_lead`), after the last column the end.
  Doc: `documentation/services/backend/sheet-drawing.md`, section 5c, paragraph "Review 3, group `r3-silencios`".

### Checks

- Backend logs before the first engine edit: only `/health`.
- Regression, all 1 423 accepted crops (one `ann_snap/`, `before_tree/` vs now): **1 423 drawings byte-identical**
  (no truth has a `rest` yet); strict overlaps 1 crop before and after (the known `ledger-sign` of beethoven
  variations p0073 c2-3); my 3 fixed truths: 0 overlaps.
- Audio check (`tres-pentagramas/engine/audio.py`): **222 stored sheets byte-identical**.
- Engine tests (container) `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr`: **1 622 passed**;
  `test_pdf_piece.py test_llm_models.py test_paste.py`: **57 passed**. New `tests/test_sheet_printed_review3_rests.py`
  (6: gap by the silencios, room grows with length, after a bar line, lead, end, audio sheet ignores them).
- OCR tests `ocr/tests`: **698 passed, 72 skipped**. New `ocr/tests/test_second_pass_rests.py` (15: parse/write,
  wrong forms, `rest-in-grupo`, old files valid, metrics item, the three crops' times, start and end of a compás, a
  crop with no rest unchanged, wider drawing).

## 5. Detector

`detect.py` (from `aitu-backend` with `PYTHONPATH=ocr:src`; `--all`, `--list`). The meter of a página is the most
common length of the closed compases of the accepted crops of that página (else of the páginas within 3; at least 3
compases, the mode at least half). Per closed compás of a truth with no `rest` line:

- `both`: the compás is shorter than the meter (time with no note in any pentagrama);
- `held`: the compás is full and a pentagrama with notes is silent for more than a negra with no onset of another
  pentagrama inside (the Chopin case).

Over the crops **not reviewed** by the user: a meter is known for 506 of 1 062; **71 crops flagged** (62 `both`, 9
`held`) (all accepted: 91 of 669 measured). Spot check of 7 zoomed (`spot/`): 4 right (chopin waltzes p0022 l5 c2,
mozart concerto 3 p0008 l6 c4, rachmaninoff nocturnes p0010 l4 c3, liszt rhapsodies p0086 l6 c4), 3 wrong (a pickup
compás, schubert dances p0020 l2 c1; a compás with a meter mismatch, beethoven pc-ii p0040 l2 c2; a third pentagrama
holding under the rests, liszt rhapsodies_ii p0081 l2 c1). The three fixed crops are not flagged (two have too few
compases on their páginas for a meter; Chopin is flagged `held`).

**Unreviewed truths that need a new reading if the format changes:** about 40 of the 71 flagged (precision about 0.6),
and, at the same rate over the 556 unreviewed crops with no meter, about 45 more: **about 85 to 90 crops (8 %)**.
They stay valid as they are (no `rest` = today's drawing); a re-read only adds `rest` lines. A cheap way: re-read only
the 71 flagged crops (Sonnet, the new rule, `rest` lines only), then the rest by an image detector of silencios.

## 6. For the orchestrator

Accept (the ctx line did not change; no `--fix-ctx`):

```text
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept beethoven__piano-compositions-i__p0137__l3__c3 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-silencios/beethoven__piano-compositions-i__p0137__l3__c3.ann --gt "user review 3 + opus fix"
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept chopin__archive__rondeaus__p0092__l2__c4 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-silencios/chopin__archive__rondeaus__p0092__l2__c4.ann --gt "user review 3 + opus fix"
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept rachmaninoff__nocturnes__p0006__l1__c2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-silencios/rachmaninoff__nocturnes__p0006__l1__c2.ann --gt "user review 3 + opus fix"
```

No reject. Merge the format text of section 4 into `08-annotation-format.md` and the prompt rule of section 3 into
`transcriber.md` before the next Sonnet reading. Possible later: a `t` tag on a `rest` under a tresillo bracket
(exact times), and `rest` in F1 (`Sheet.rests` is not stored by the app today).
