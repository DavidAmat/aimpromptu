# Review 3, group `r3-adorno-dos-manos`: notas de adorno from one hand to the other (Opus 5.5, 2026-12-04)

Only AI agents read this file. Brief: `review3/README.md` + `review2/README.md`; round-2 open point E3
(`review2/adorno-tamano.md`); `r3-alineacion.md` and `r3-adorno-dibujo.md` kept (their grace runs, grace grupo ids
from `second_pass/walk.py`, small sizes and stems untouched). Nothing committed, accepted or rejected.
Work folder: `/mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-adorno-dos-manos/`: `before/` (the 5 accepted `.ann`),
the 2 fixed `.ann`, `pairs0/` (before), `pairs2/` (after, final engine), `z/` (zooms with a pixel ruler, `zoom.py`),
`reg/` (other crops before/after), `before_tree/` (engine before my edits), `ann_snap/` (the 1 423 accepted `.ann`
used), `regress.py`, `reg_before.tsv`, `reg_after.tsv`, `changed.txt`, `audio_before.tsv`, `audio_after.tsv`,
`detect.py`, `scripts/notes.py` (dumps the sheet notes of an `.ann`).

## 1. Per crop

| Crop | Fault | Change | State |
|---|---|---|---|
| `debussy__full_works__p0341__l4__c1` | **engine** (E3). Truth right (L `F3 A3 bC4 E4` then U `F4 A4 bC5 E5`, fusas `gr`, one `b1`). Each grace note joined the next note of its own hand: the left-hand half stood before the L grupo b3 at the end, the beam cut in two | engine: a grupo of grace notes across the hands is one grupo before the next column of either hand | **fixed**: L fusas, then U fusas, one beam between the staves (L stems up, U down), then G5. Seen zoomed against the print: same order and shape |
| `debussy__full_works__p0341__l4__c2` | **engine**, same (truth right) | same | **fixed**, as c1 |
| `debussy__full_works__p0354__l1__c1` | **engine**. Truth right (zoomed with `lines`: L `nC4,E4,G4`, U `bD4,bG4,bB4` in treble, small). The U grace chord has no U note after it: drawn at the end after G6 with flags; the L one before its chord. "Alineamiento vertical": in the print the two small chords stand almost on one vertical, joined by a short beam | same | **fixed**: L small chord (stem up), U small chord just right of it (stem down), short beam between them, then the L chord `E4,G4,nC5`, as printed |
| `debussy__full_works__p0359__l1__c3` | **engine** (U graces with no U note: drawn as notes, `error check: f1 R: a grace note after no note`) and **truth**: the two U signs are **becuadros**, not bemoles (bitmap at scale 5: left stroke up above a small box, right stroke down below it; the L `bA2` sign is a real bemol, nothing below its belly). The L `bA2` bemol is then the courtesy after `nA2` | `U: nE3:32 dn b1 gr`, `U: nA2:32 dn b1 gr`; engine + check | **fixed**: U `nE3 nA2` (stems down), L `bA2` (stem up), one beam, then `bD2`; no check error |
| `debussy__full_works__p0103__l5__c2` | **truth**: the 11 fusas of the run (L E1 E2, U B2 E3 G3 B3, L E4 G4 B4, U E5 G5) are small (`extent`: 20 to 25 px against 35 px, 0.6 to 0.7) and out of time (D6 C6 B5 is a tresillo of negras, then B5 blanca: the compás is full). No `gr` | `gr` on the 11 units | **fixed**: the run small, one grupo across the hands in the order of the print, the two clef changes (L treble before U B3, U treble before U E5) drawn **inside** the run, the header clefs bass (the clefs of the first grace notes) |

Every fixed `.ann` passes `lab.gold check` (`ok`). All drawn pairs of `pairs2/` seen zoomed against the print
(pitches checked line by line on p0103 and p0354, clefs and ledger lines on p0103).

## 2. Cause

- **Engine (4 crops, E3).** `engrave/frames._chords` attaches each grace note to the next chord **of its own hand**
  (or after the chord before it, `grace_after`, or draws it as a note when the hand has no note at all), and each
  hand's slots get their own stems and beam. A grupo that starts in one hand and ends in the other was therefore
  split, its halves placed by different notes; the check flagged the hand with no note.
- **Truth p0103.** The run is beamed like a grupo of normal fusas and crosses the hands, so the readers took it for an
  arpeggio in time; nobody measured the heads (20 to 25 px against 35) or added up the compás (the tresillo and the
  blanca fill it). The prompt says that small notes joined by their own líneas gruesas are a grupo of their own, but not
  that this holds across the pentagramas, and the `gr` examples are all in one pentagrama.
- **Truth p0359.** At a normal zoom a becuadro with its lower stroke short looks like a bemol, and the armadura of 5
  bemoles makes a bemol on E and A look plausible. The round-2 fix (`gr` only) kept the signs.

## 3. Prompt rule (`lab/prompts/transcriber.md`)

1. Section "Inside a grupo" (after the Outside-the-crop bullet), **replace** the clause "small notes joined by their own
   líneas gruesas are a grupo of their own" by (+33 words):

   ```text
   small notes joined by their own líneas gruesas are a grupo of their own, every unit `gr`, also when it goes from
   one pentagrama to the other (a run of small fusas from the mano izquierda into the mano derecha before a chord):
   each unit in its pentagrama, in the order of the print
   ```

2. Procedure, step 4, after "becuadro, even when the box looks round;" **add** (14 words, replaces nothing):

   ```text
   a sign on a note the armadura already alters is most often a becuadro: zoom it;
   ```

## 4. Format and engine change

**Format: none needed.** A `gr` grupo with units in `U` and `L` (one column each, in the order of the print) was
already valid (`lab.gold check` ok) and already written by the round-2 fixes; the engine draws it before the first
column after it of either pentagrama. Optional sentence for `08-annotation-format.md` section 5 (orchestrator): "A
grupo of notas de adorno may go from one pentagrama to the other: one column per unit, in the order of the print; it
leans on the first column after it of either pentagrama."

**Engine (printed sheets only, `sheet.printed`; audio sheets untouched):**

- `src/aitu_backend/sheet/engrave/frames.py`:
  - `_cross_graces`: a grupo (`Note.beam`) of grace notes with notes in 2+ of the hands' staves and one staff per grace
    column (Chopin's grace notes in octaves, both hands in each column, keep the old drawing: each hand before its
    note) and a note of any hand after it; its target = the first column after it with a note of any hand; carrier =
    the staff of its last grace note if it has a note there, else the staff that has one.
  - `_attach_cross_graces`: the slots (one per frame and staff, each head in the clef of its own staff) join the
    carrier chord, sorted by frame with its own grace notes; `Chord.grace_cross` = those grupos; clef changes of a
    staff of the grupo that fall after its first grace note and at or before a grace note of that staff become
    `Chord.grace_clefs` (drawn before the first slot at or after them).
  - `_plan`: the column's `note_left` holds the run on every staff it touches (the note before it on the other hand
    keeps clear of it); those clef changes only set the clef in force (`runs`), they are not column clef changes; at
    the first column the clef in force is that of the first grace note of each staff; the line header keeps that clef
    (`_draw_system`: no override by the chord's clef on a staff with cross grace notes).
  - `_draw_system`: `L.cross_grace_need` widens the gap (and `gap2` with a third pentagrama); `L.draw_cross_graces`
    draws stems and beam once the gap is known.
- `src/aitu_backend/sheet/engrave/layout.py`: `Chord.grace_cross`, `Chord.grace_clefs`; `_grace_positions` and
  `_extents` give a clef inside the run its room (`GRACE_CLEF_PAD` 0.25 each side, `_grace_clef_room`); in
  `_draw_graces_vrv` each grace head, ledger line, sign and dot on its own staff when `grace_cross`;
  `_draw_graces_across` (clefs, single-staff runs as before, cross runs deferred), `cross_grace_runs`,
  `cross_grace_need` (`_cross_need` at grace size), `draw_cross_graces` (Verovio's mixed beam at grace size, upper
  staff stems down, the others up; a stem up stands at the right of the small head).
- `src/aitu_backend/sheet/sheet/frames.py` (`check`, `_check_hand`): a column of grace notes of a grupo across the
  hands needs no note of its own hand ("a grace note after no note" gone on p0359).
- Tests: new `tests/test_sheet_printed_review3_dos_manos.py` (6: order L then U then main notes, one beam between the
  staves with 4 stems, the check, a clef inside the run and the header clef, both hands at once keep the old drawing,
  an audio sheet has no cross run). `second_pass/walk.py` unchanged.
- Not done: no paragraph in `documentation/services/backend/sheet-drawing.md`.

**Checks.** Backend logs before the first edit: only `/health`. Regression on the 1 423 accepted crops (`ann_snap`,
`before_tree` vs new engine): strict overlaps 1 crop before and after (the known `beethoven__variations__p0073__l4__c2-3`,
2 ledger-sign); **5 drawings changed**, all grace grupos across the hands: the 4 user crops of p0341 c1, c2, p0354,
p0359 (old truth) and the unreviewed `debussy__full_works__p0364__l4__c2` (X `A1 E2` into L `A2`, a third
pentagrama: now one beam between L and X, L stem down as printed; before, split). The 2 fixed truths: 0 overlaps. Audio
check (`tres-pentagramas/engine/audio.py`, 222 stored sheets): **all 222 byte-identical** (the 4 printed ones too).
Engine tests (container) `tests/test_sheet_*.py tests/test_part_sheet.py tests/omr`: **1 616 passed**;
`test_pdf_piece.py test_llm_models.py test_paste.py`: **57 passed**. OCR tests: **683 passed, 72 skipped**.

## 5. Detector

`detect.py` (from `aitu-backend` with the usual prefix; `--all` takes the reviewed crops, `--list` lists them), over the
accepted `.ann`:

- `gr-across` (drawing): a `gr` grupo across pentagramas, one pentagrama per column (the new engine path). **Not
  reviewed: 1** (`debussy__full_works__p0364__l4__c2`, seen: right); all: 6.
- `run-across` (truth, strict): a grupo of 4+ fusas or shorter across pentagramas, no `gr`/`sm`, followed by a column of
  negras or longer. Not reviewed: **0**; all: 1 (p0103, old truth).
- `mixed-gr`: a grupo half tagged `gr`. 0.

The strict truth signal is too narrow, so a wider one: a grupo of 4+ fusas across pentagramas with no size tag and no
tuplet: **not reviewed: 18 crops**; crossed with the round-2 head-size detector (`review2/adorno-tamano/size_detector.py`,
`missing-small`): **4 strong** (`debussy__full_works__p0262__l1__c2`, `debussy__full_works__p0415__l4__c1`,
`liszt__rhapsodies_ii__p0008__l1__c1`, `rachmaninoff__piano_concerto_no3__p0026__l5__c2`), 2 `few-small`
(`debussy__full_works__p0412__l4__c2`, `liszt__rhapsodies_ii__p0048__l3__c3`). Checked one: p0262 l1 c2, run heads
20 to 24 px against 36 px: small, a true miss (not fixed here: unreviewed).

## 6. For the orchestrator

Accept (no ctx line changed, no `--fix-ctx`):

```text
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept debussy__full_works__p0103__l5__c2 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-adorno-dos-manos/debussy__full_works__p0103__l5__c2.ann --gt "user review 3 + opus fix"
PYTHONPATH=ocr:src .venv/bin/python -m lab.samples accept debussy__full_works__p0359__l1__c3 /mnt/ssd2/aimpromptu/ocr/runs/phase3/review3/r3-adorno-dos-manos/debussy__full_works__p0359__l1__c3.ann --gt "user review 3 + opus fix"
```

p0341 c1, c2 and p0354: truth unchanged (engine fix only). No reject. p0103 now has notas de adorno: its subsections may
gain `grupo-con-notas-de-adorno` (`runs/phase3/derive.py`). Unreviewed crop whose drawing changed: only
`debussy__full_works__p0364__l4__c2`.
