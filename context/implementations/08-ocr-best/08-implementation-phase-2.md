# 08. Phase 2 notes: annotation, drawing and metrics

Notes of the orchestrator (Fable 5.2). Only AI agents read this file. Plan: [`08-plan.md`](08-plan.md), section 5.

## 1. State

Started 2026-11-29. Phase 1 runs at the same time in the same working tree (it owns `aitu_ocr/segment/`, `aitu_ocr/pdfs.py`, `lab/inventory.py`,
`dataset/inventory/`, `dataset/segments/`).

| Task | State | Who |
|---|---|---|
| 2.1 study | done: `phase-2/2.1-study.md` | Sonnet 5.5 |
| 2.2 format | done: [`08-annotation-format.md`](08-annotation-format.md) (sections 1 to 11 the rules, section 12 the 23 examples), `aitu_ocr/annotation/`, `dataset/examples/` | Fable 5.2, Opus 5.5, Sonnet 5.5 |
| 2.3 second pass | done: `aitu_ocr/second_pass/` | Opus 5.5 |
| 2.4 F1 and the engine | done in steps A, E1, E2, E3, E4: [`phase-2/f1-printed-spec.md`](phase-2/f1-printed-spec.md) | Opus 5.5 |
| 2.5 metrics and diff drawing | done: `aitu_ocr/metrics/`, `aitu_ocr/diff_drawing.py` | Opus 5.5 |
| 2.6 runner | done: `lab/bench.py`, `lab/ocrs/`, `aitu_ocr/dataset.py` | Opus 5.5 |
| 2.7 baseline adapter | done: `lab/ocrs/baseline07*.py` | Opus 5.5 |
| 2.8 checks and galleries | done: suite 2573 passed; `aitu_ocr/drawing.py`, `lab/examples_gallery.py`; octava page; `lab/vision_check_pilot.py` | Opus 5.5 |

Phase 2 ended 2026-11-30, 04:20. Pages: examples `http://192.168.0.112:8099/08/renders/examples/index.html`; octava line before and after
`http://192.168.0.112:8099/08/renders/phase2-engine/octava/index.html`; the 07 reader on the examples
`http://192.168.0.112:8099/08/runs/baseline07/all/report.html`.

## 1b. Instructions of the user in the middle (2026-11-30, 00:10)

- The weekly limit of the Claude subscription renews at 07:00; until then use more parallel agents, make the dataset more complete and its
  annotations better checked, and try smaller models (Sonnet 5.5, Haiku 5.5) as visual checkers. **Never Fable 5.2 as a subagent.**
- A few minutes later the plan changed (the session that keeps the plan, by the user): **Phase 3 runs now at the same time** (`08-handoffs.md`).
  So the dataset fan-out is Phase 3's. Phase 2 does not build a dataset beyond its 23 examples; it opens its gates as early as it can (G1 format,
  G4 engine, G5 diff drawing and runner, G6 baseline, G7 done) and runs its own remaining tasks in parallel where files allow.
- What the orchestrator had started for a bigger "gold set" before it knew: `dataset/ontology.yaml` (version 0) and the tool `lab/gold.py`
  (strips of a page with numbered compases, `cut`, `merge`, `check`, `diff`, `score`, `zoom`). Both were offered to Phase 3 (message of 00:35);
  the ontology is Phase 3's file from now.

- **At the end of Phase 2** (message of the plan's session, 00:50): set gate G7 and the wake-up W5a to `ready (date)` in `08-handoffs.md`
  (sections 2 and 2b), then SendMessage to `Fase 3` and to `Fase 5` ("W5a ready, read 08-handoffs.md"). Phase 5 then starts tasks 5.1 and 5.3 in
  `aitu-backend/src`; before that it touches no engine file.

- **After the reset of the weekly limit (the user, 2026-11-30, later that day):** the limit ran out during the night. From now: no heavy
  parallel work with Opus 5.5; prefer Sonnet 5.5, Haiku 5.5, or DeepSeek V4.1 Flash through Cursor. For any later request to Phase 2: one agent
  at a time, Sonnet 5.5 when a finished example exists, Opus 5.5 only for a change of the engine with no example. What the pilots of this phase
  measured on images stays true: Haiku 5.5 failed as a transcriber and as a checker, Sonnet 5.5 misses 1 planted error in 4 as a checker.

## 2. Decisions of the format (the orchestrator, 2026-11-29)

Each with its reason. The user may change them; none was asked (brief: no questions on method).

1. **As printed, not as sounding.** A head is written as read with the clef in force, with only the sign printed before it. The armadura, the
   octava lines and the ties are applied by the second pass. Reason: the brief's two passes (a compás alone cannot know the armadura).
2. **The sign goes before the letter** (`#F5`, `bB3`, `nE4`, `xF4`, `bbB3`), unlike F1 (`F#5`). Reason: an LLM writes `Bb4` by habit for a
   sounding Si bemol. With the F1 form, a sign taken from the armadura cannot be told from a printed one; with the prefix form the habit is a
   syntax error that the parser reports with the rule.
3. **A unit is one stem** (F1's chord). Two voices in a column are two units. One head with two stems is written once and then again with `=`.
4. **The head shape is not a field.** It follows from the figure (1 and 2 hollow, the rest filled). A hollow head on a grupo has the figure of
   the grupo and is drawn filled (brief). So the "head" of plan section 2.6 is never wrong alone.
5. **Grupos: counts of líneas gruesas on the left and right of each stem** (`b1=2/1`), with a short form (`b1`) whose counts follow from the
   figures. The counts make sub-grupos, short líneas gruesas and a grupo that goes on outside the crop exact. The figure is kept beside the counts
   as a check (the validator refuses a mismatch).
6. **Stem side** (`up`, `dn`) is needed on units of a grupo only, and compared only there (plan section 2.6 does not list it for single notes).
7. **Small notes: three tags.** `gr`, `gr/` (nota de adorno, no time) and `sm` (small, in time: orchestra, long small runs). The brief treats
   orchestra notes "as notas de adorno": all three are small heads; the split keeps the columns of small notes that are played in time.
8. **Tie-in** is a mark on the head (`~`), written only for a ligadura that crosses a bar line into the head. It is compared as a field of the
   head (the orchestrator's addition to the list of plan section 2.6, because the second pass needs it for the carried alteración).
9. **Marks are lines in the left to right order**, so a clef inside a grupo, the start and end of an octava line and the end of a wavy line need
   no column numbers. A compás owns the bar line that closes it.
10. **Trinos**: `tr`, `zz`, `trzz`, with the alteración above as a suffix, and `zzend` for the end of the wavy line. Mordents with a stroke are
    `zz`; grupetos are ignored (the brief names only trinos and zigzags).
11. **Silencios are never written**, also inside a grupo. Consequence for the second pass: time where every pentagrama rests cannot be known
    from the annotation.
12. **Extra fields** start with `@` (the OCR's x and y); the validator and the metrics ignore them.
13. **A grupo's rightness is of the whole grupo**: one wrong count makes every head of that grupo wrong for accuracy (intra-muestra), as in the
    brief's example (7 of 10 notes in a wrong grupo: 3 of 10 right).

14. **After the 23 examples (2026-11-30).** From the findings of the agent that wrote them:
    - **The same vertical line** = two heads that overlap sideways by more than half a head. An objective rule that the OCR can apply too.
    - **`=` is only for two grupos.** A head on a grupo that also has a gancho stem or a plain stem (a held negra or blanca) is written once, with
      the figure of the grupo (brief: "a note never has two figures... it can have one in its upper grupo and another in its lower grupo"). Two
      stems with no grupo: one head, the shorter figure. The validator has the error `again-no-grupo`.
    - **`gr` / `gr/` is at most 8 small notes** squeezed before or after a normal note; a longer free run is `sm`.
    - **An accent `>` above a short stem is not a gancho or a crossing line.** The agent read the user's own case (concerto 1, the Sol that hangs
      above the lower pentagrama) as a crossed nota de adorno, and its second hanging note as Sol. The orchestrator looked at the crop enlarged:
      Sol negra with an accent, in one column with the Si con puntillo (the user's "acorde"), then Fa corchea. Fixed by hand in
      `dataset/examples/ann/10-*.ann`. Lesson for Phase 3: Opus 5.5 alone is not a safe ground truth on ledger-line notes at 20 px per staff
      space; the two transcriptions, the render-and-compare and enlarged pieces of the crop are needed.
    - Mordentes are `zz`. The notes of a small pentagrama extra get no `sm`. Brackets of first and second endings are never written.
    - Not found in the 17 Chopin PDFs within the budget: sub-grupos 3 + 3 with a continuous first línea gruesa (the document has a made-up
      example; Phase 3 finds real ones in the 271 PDFs).

15. **The blind test of the document (2026-11-30).** An Opus 5.5 agent with no memory transcribed 8 hard crops from sections 1 to 11 alone
    (no examples). Against the first agent's annotations (`accuracy (intra-muestra)` / `accuracy (notas)`): crop 10: 1.00 / 1.00 (against the
    orchestrator's fix: it also read the Sol as a negra with an accent and the next note as Fa); 17: 1.00 / 1.00; 05: 0.95 / 0.94; 23: 0.84 / 0.94;
    18: 0.74 / 0.89; 20: 0.74 / 0.83; 21: 0.66 / 0.95; 03: 0.62 / 0.85. So 2 of 8 fully equal. The differences are columns (which heads share a
    vertical line), the heads of a chord with two stems, and the old use of `=`. Five rules were added to the document for its questions (heads a
    second apart side by side are one column; a puntillo of an ignored stem is dropped; heads that only the ignored stem holds keep it; `~` at
    the start of a línea; one `=` per head). A third Opus 5.5 agent judges the 6 crops with enlarged pieces of the image.
    **For Phase 3:** two Opus 5.5 transcriptions of a hard crop agree fully in about 1 of 4 cases, so the decision step and the render-and-compare
    will carry much of the load on the `grupos` sections; the heads' places agree much more often (0.83 to 1.00) than the grupos.

16. **All 23 examples read twice and judged (2026-11-30, 01:50).** A workflow of 22 agents: blind second Opus 5.5 readings of the 15 crops that
    had one reading, a judge per batch, and blind Sonnet 5.5 and Haiku 5.5 readings of all 23. Of the 15: 10 unchanged, 5 changed (04, 07, 11, 14,
    22), every change towards the second reading. Seven sentences added to the document (grace column, redonda in a chord, `~` for long arcs and
    its head, `sm` against the línea, ledger lines, `zzend`).
    **Model table on the 38 samples** (blind, sections 1 to 11 only; accuracy / accuracy (intra-muestra) / accuracy (notas)): Opus 5.5 0.737 /
    0.957 / 0.981 (biased upwards: the judges saw this reading); Sonnet 5.5 0.500 / 0.857 / 0.991; Haiku 5.5 0.026 / 0.121 / 0.197 (18 of 23 files
    written). Sonnet's heads are at the right places as often as Opus; it loses on `sm` / `gr` and on the structure of hard grupos. Sent to
    Phase 3. Files: `/mnt/ssd2/aimpromptu/ocr/phase2-tmp/blind2/`.

17. **The pilot of render-and-compare checkers (2026-11-30, 03:20).** 69 pairs (crop above, drawing below): 23 with the right annotation, 46
    with one planted error of 15 kinds (`lab/vision_check_pilot.py`). Planted errors found / flagged for another reason / missed, of 46:
    **Opus 5.5 43 / 2 / 1; Sonnet 5.5 32 / 3 / 11; Haiku 5.5 19 / 5 / 22.** Right pairs flagged, of 23: Opus 5, Sonnet 4, Haiku 4.
    Of Opus's 5: three are the engine fault "two voices drawn as one chord" (step E4), one is the rule of the ignored second stem, and one was a
    **real error of the ground truth** (example 03: a grupo of six corcheas that is two grupos of three), which two Opus readings and the judge had
    missed. Fixed. So the check by Opus is worth its cost even when two readings agree; Sonnet misses about 1 planted error in 4. The plan's
    section 2.8 names Sonnet 5.5 for this check: Phase 3 was told to use Opus 5.5. Files: `/mnt/ssd2/aimpromptu/ocr/renders/vision-pilot/`.

18. **Last check of the 23 examples (2026-11-30, 04:00).** After engine step E4, eight Opus 5.5 checkers compared each crop with the final
    drawing of its ground truth, enlarged, with the annotation text: 23 of 23 "same", no difference left. Pairs:
    `/mnt/ssd2/aimpromptu/ocr/renders/vision-pilot-final/pairs/<id>__ok.pair.png`; gallery
    `http://192.168.0.112:8099/08/renders/examples/index.html`. The 07 reader on the final examples (38 samples): accuracy 0.263,
    accuracy (intra-muestra) 0.868, accuracy (notas) 0.930 (`http://192.168.0.112:8099/08/runs/baseline07/all/report.html`).

## 2b. Decisions of F1 and the engine (the orchestrator, 2026-11-29)

The full text is [`phase-2/f1-printed-spec.md`](phase-2/f1-printed-spec.md), written from the study [`phase-2/2.1-study.md`](phase-2/2.1-study.md)
(22 items: 3 supported, 13 partly, 6 missing). The choices behind it:

1. **Every addition is for `printed=1` sheets only.** An audio piece keeps its product rules in `frames.check` and its drawing. The one change for
   every piece is the new octava line, in the frames engine only (the bars engine and its 21 golden files with an octava line keep the old one).
2. **Beam structure** = `Note.beam_counts` (left, right) + `Note.stem`; **two stems on one head** = a second entry with `stem2` (no head, never
   sounds). The same idea as `.ann` (`b1=2/1`, `up`/`dn`, `=`).
3. **Hollow heads on a grupo**: no engine change. The second pass writes the figure of the grupo on the note (rule 6 of 07 stays for old sheets).
4. **Printed names**: `frames.check` does not compare names on a printed sheet. `part_sheet/printed.reapply` still runs `respell` (it renames
   notes without `sp`); Phase 5 must stop that when it puts the new OCR in the app. Until then the second pass can set `sp` on every note.
5. **The sign that comes back**: a note of the armadura prints its sign the first time it comes back after it was altered, **in the same compás or
   the next one**, not later. The brief says "the next time", the plan says "also in the next compás"; a sign 10 compases later is noise. The user
   may want no limit.
6. **Armadura change without cancelling becuadros: printed sheets only** (the plan says old sheets draw the same). The brief says "our notation"
   does not cancel, so the user may want it for every piece.
7. **The hand of a printed note is its pentagrama.** `.ann` has no hand, F1 has no "hand apart from staff". A note of the mano derecha printed in
   the lower pentagrama is a left-hand note in `notes.pmn`; the user changes it in the app.
8. **Pentagrama extra**: one per sheet (`staff=3`, `Sheet.extra_staff`), drawn only over the compases that hold its notes. Its notes are in the
   F1 sheet and **not in `notes.pmn`** in Phase 2 (an ossia would sound twice); Phase 5 decides with the choice of the main pentagrama.
9. **Two octava lines that touch** (one ends, the next starts at the next note) are drawn as one: F1 keeps the octava per note. Not fixed.
10. **Engine work is sequential** (one owner per file): A (data, text, check, signs) → E1 (stems, beams, two stems, puntillos, numbers, double
    signs) → E2 (bar lines, spaces, armadura, octava line, grace notes, classes for the diff) → E3 (pentagrama extra).

## 2c. The second pass (2026-11-30)

Package `aitu-backend/ocr/aitu_ocr/second_pass/` (its `README.md` has the timing rule with two examples). `second_pass(annotations) -> Result(sheet,
f1_text, sounding, pmn, problems, note_of)`; command `python -m aitu_ocr.second_pass a.ann [--f1] [--pmn] [--svg]`.

- **Time**: a compás starts where the one before ends. A column takes the end of the stem before it in its grupo, else of the note before it in
  its voice (same stem side, then same pentagrama). The written order of the columns always wins; a disagreement is listed as `time-conflict`.
  Tresillos with no printed number give `time-conflict` (the figures say corcheas, the columns say otherwise): expected, the drawing keeps the columns.
- **Known limits**: notas de adorno get no `beam` (the app's `check` refuses a grace note in a beam group; the engine joins two or more grace notes
  by its own rule), so the counts of a grupo of grace notes are lost in the sheet. Time where every pentagrama rests is lost. One pentagrama extra.
- **Choices of the agent, accepted**: a sign counts for every head of that letter and octave in its column; a printed number that is a power of two
  is read as 2:3, 4:3; a head with a `=` stem sounds as long as its longer stem; `grace_after` when no note of the pentagrama follows in the compás.

## 2d. The baseline adapter (2026-11-30)

`aitu-backend/ocr/lab/ocrs/baseline07.py` (+ `baseline07_page.py`, `baseline07_ann.py`): reads the page of a crop with the 07 reader (`ties=False`,
no state from the page before), keeps a page record in `/mnt/ssd2/aimpromptu/ocr/runs/_cache/baseline07/`, cuts it to the crop and writes the
annotation from the reader's **places** (so a wrong clef of the reader does not move its heads). 42 s per page on the CPU (4 threads); the GPU
is an option (`AITU_B07_DEVICE`).

- **Fields the 07 reader can never give** (Phase 4 must not read them as reading errors of one sample; they are limits of the baseline): the kind
  of a bar line (double, final, repeat), the `~`, the pentagrama extra, the notas de adorno that close a trino. **Partly**: counts of a grupo, `=`,
  the printed number (it sees a mark, not the digit), `sm`, trinos, clefs (treble and bass only), octava ends.
- First run on the 23 examples (38 samples), before the 6 judged crops were replaced: accuracy 0.289, accuracy (intra-muestra) 0.840,
  accuracy (notas) 0.922. These crops are the Paderewski scans that the 07 reader was tuned on (and one Brahms, one Op. 2), so this is not a
  measure of new prints. Page: `http://192.168.0.112:8099/08/runs/baseline07/all/report.html`.

## 2e. Engine step E2 and the drawing helper (2026-11-30)

- **E2 done** (35 tests in `tests/test_sheet_printed_engine2.py`; 525 sheet tests pass; 73 of 88 old sheets draw the same, the 15 others hold
  an octava run). Bar lines of 6 kinds with 1.0 staff space of room on each side; +0.4 before a beam group and +0.25 at a sub-grupo break, printed
  sheets only; a printed armadura change draws only the new armadura (a change to no armadura keeps its becuadros, else nothing would show it:
  E2's choice, accepted); `grace_after` notes stand at the end of their note; a slash on a group of slashed grace notes.
- **The octava line as drawn** (frames engine, every piece): start stroke 0.6 staff spaces left of the first ink of the run, dashed line to 0.5
  past the last head, strokes 0.7 long, the number at 0.75 size above the line near its start; under the pentagrama for `8vb` / `15mb`. The
  orchestrator looked at `renders/phase2-engine/e2/octava-8va.png`: as the user described. 13 stored sheets of the library draw it now.
- **Classes for the diff**: `render_frames(sheet, colors={"wrong-place": {"fill": "#000", "stroke": "#d00", "stroke-width": 0.16}, "missing":
  {"fill": "#d00"}, "wrong-grupo": {"fill": "#d00"}})`, `Note.mark` (head), `Note.stem_mark` (stem, flag, beam lines).
- **`aitu_ocr/drawing.py`**: `draw(annotations, width=None, colors=None)`, `to_png`, `pair(crop, svg)`; `lab/examples_gallery.py`; the page
  `http://192.168.0.112:8099/08/renders/examples/index.html`. PNGs with dashes need headless Chrome (PyMuPDF draws no dashes).
- **Open after E2**: small notes in time (`print_small`) keep full-size stems and beam lines; a chord where only the upper notes carry an octava
  draws no line (as before).

## 2f. The check of the new octava line on the library (2026-11-30, 02:40; after step E4 at 04:15: 154 runs, all right, the faults below are fixed)

Page for the user: `http://192.168.0.112:8099/08/renders/phase2-engine/octava/index.html` (10 pieces, 23 before and after pairs). An Opus 5.5
agent checked 154 runs enlarged: **147 right, 7 wrong**. The library holds only `8va` (no `8vb`, `15ma`); those were tried on a copy and draw right.

- **Old fault, now seen (not made by Phase 2): 263 heads in 6 pieces carry `8va` in a chord whose lowest note has none.** No line is drawn (the
  octava of a chord is that of its lowest note), and the head is still drawn an octave low, so a Sol 5 + Sol 6 reads as two Sol 5. Fix planned in
  engine step E4: the place of a head follows the line that its column really has, so every head of a column reads right.
- **New fault from tonight** (1 run, the stored printed sheet of Op. 2): a column with two voices of different octavas counts as `8va`, so the
  line covers notes that have none. Before, the line ended before that column. E4 restores the old rule (the lowest note of the hand in the column).
- Grace chords with mixed octavas before or inside a run (5 runs): data of the old AI sheets; same E4 rule.

## 2g. Engine steps E3 and E4 (2026-11-30)

- **E3, the pentagrama extra** (14 tests, `tests/test_sheet_printed_engine3.py`; 88 of 88 old sheets draw the same): places `above`, `between`,
  `below`; 0.7 of the size when small; drawn only over the compases that hold its notes, with its clef and armadura at the start of each stretch;
  `render_frames` adds `extra_top` and `extra_bottom` to the row of a line that draws it. The orchestrator compared example 14 (Op. 2) with its
  crop: the same notes. Open: the `data-note` id of a head of staff 3 can equal the id of a hand's note at the same frame and key (Phase 5).
- **E4** (11 tests, `tests/test_sheet_printed_engine4.py`; 550 sheet tests and 958 reader tests pass; no golden file changed):
  1. two voices of one column also split by stem side and puntillo, printed sheets only (`voices_of(notes, printed=True)`): example 10 now
     shows the Si con puntillo with its stem down and the Sol with its own stem up, as the print;
  2. a chord or beam group where every note is `print_small` has shorter, thinner stems and thinner, closer beam lines;
  3. the octava of a column is that of the lowest note of the hand in it (as before tonight), and **every head is placed by the line its
     column really has**. This moved 375 heads in 12 stored sheets of the library (heads with `8va` in a column with no line were drawn an octave
     low). Left: a run that goes on into a line whose first column has grace notes starts after them (4 runs, an old fault).
- For one moment during E4 the backend failed to start (a `NameError` between two saves); the next save fixed it. No job was running.

## 2h. After the end: two requests of other phases (2026-11-30, 05:00 to 06:00)

- **Phase 3 (false alarms of its render-and-compare check on 60 pilot crops): engine step E5**, printed sheets only
  (`tests/test_sheet_printed_engine5.py`, 22 tests; 592 sheet tests pass; every sheet without `printed` draws the same): a clef change with no
  note after it is drawn small before the bar line (`frames._tail_clefs`); a single nota de adorno is drawn with its own figure (corchea one
  gancho, semicorchea two, fusa three, negra a stem and no gancho, blanca a small hollow head; the slash only for `gr/`); small negras in a row
  are not joined. A grupo of notas de adorno was already drawn small: that alarm was not a fault of the drawing. Left: a clef printed before a bar
  line with notes of that hand after it is drawn after the bar line.
- **Phase 4**: `lab/ocrs/baseline07.py` `find_pdf` also resolves a `pdf_id` through `dataset/inventory/pdfs.csv` (the dataset of Phase 3 writes
  ids, the examples write file names).
- Phase 5 edits `aitu-backend/src` since 04:20 (`part_sheet/`, `api/sheet.py`, and in `sheet/engrave/frames.py` only `_extra_ref` and two
  lines of `plan`: the id of a head of the pentagrama extra is now `<frame>:<midi>:3`). The second commit of Phase 2 holds those lines of
  `frames.py` and Phase 5's one-line change of `tests/test_sheet_printed_engine3.py`, because the two sessions share the files.

## 3. Commands

- Tests of the package: `cd aitu-backend && PYTHONPATH=ocr taskset -c 16-31 uv run python -m pytest ocr/tests -q`
- Crops of the examples: `/mnt/ssd2/aimpromptu/ocr/crops/phase2-examples/`, manifest `aitu-backend/ocr/dataset/examples/manifest.json`,
  rebuilt by `aitu-backend/ocr/lab/examples_crops.py`.

## 4. Open points (for Phase 5, which puts the new OCR in the app)

1. `part_sheet/` does not know the new fields: `printed.reapply` would take a `stem2` entry as a note (`free[(frame, midi)]`, `_take`), loses
   staff 3 (hands come from `notes.pmn`), and runs `respell` (it renames every note without `sp`: printed names are lost at the first edit);
   `build.drawn_notes`, `build.hands_of_sheet` and `edits.py` (lines near 1015, 1044, 1115) select notes by `(frame, midi)` with no `stem2`
   filter. Phase 2 did not touch `part_sheet/` on purpose.
2. The `data-note` id of a head of the pentagrama extra is `frame:midi`, the same as a hand's note at that frame and key.
3. The notes of the pentagrama extra are in the sheet and not in `notes.pmn`. The hand of a printed note is its pentagrama.
4. Time: silencios are not annotated, so time where every pentagrama rests is lost, and tresillos with no printed number give a
   `time-conflict` (the columns win). Fine for the drawing; the playback of a PDF piece will be short at those places.
5. The one stored printed sheet of the library (the Op. 2 piece read by the 07 reader) draws differently now: the sign rule of a printed
   sheet (22 more becuadros), two voices by stem side, small notes, the octava places. It is a test piece of 07.
6. A grupo of notas de adorno keeps no `beam` in the sheet (the app's `check` refuses a grace note in a beam group); the engine joins grace
   notes by its own rule, so their counts of líneas gruesas are not drawn as annotated.
7. Two octava lines that touch are drawn as one. A run that goes on into a line whose first column has grace notes starts after them.
8. A beam group across the two hands with a pentagrama extra `between` them would cross it. One pentagrama extra per sheet.
9. Phase 1's `ocr/tests/test_segment.py` had 3 failing tests at 01:50 (its files, in progress); not Phase 2's.

## 5. Verification at the end (2026-11-30)

- Backend suite on the CPU in the container (plan section 2.9): **2573 passed, 1 skipped** in 6 min 24 s. No golden file changed
  (`git status aitu-backend/tests` shows only the 5 new test files `test_sheet_printed_*.py`).
- `aitu-backend/ocr/tests` (annotation, metrics, bench, second pass, drawing, diff drawing, baseline, gold tool, vision pilot): pass
  (`PYTHONPATH=ocr:src .venv/bin/python -m pytest ocr/tests -o addopts="" -q`), except Phase 1's own `test_segment*.py` while it works.
- `scripts/docs/check-links.py`: no broken link in the files of Phase 2 (20 broken links in older plans come from the renamed guidelines).
