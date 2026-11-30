# 08. Phase 5 notes: the new OCR in the app

Notes of the orchestrator (Opus 5.5). Only AI agents read this file. Plan: [`08-plan.md`](08-plan.md), section 8.

## 1. State

| Task | State | Who |
|---|---|---|
| 5.1 study | done: [`phase-5/5.1-study.md`](phase-5/5.1-study.md) | Sonnet 5.5 |
| 5.3 drawing in the app | done (W5a, 2026-11-30): steps 5.3-A, 5.3-B, 5.3-C below | Opus 5.5, Sonnet 5.5 |
| 5.2, 5.4, 5.5, 5.6 | wait for W5b (Phase 4 done) | |

## 2. Decisions for task 5.3 (the orchestrator, 2026-11-30)

From the study and the brief (`08-prompt.md` lines 51, 101, 105). None was asked (the brief says: no questions on method).

1. **(a) The extra space and the cursor need no new code.** The engine adds the space of bar lines and grupos to the gap after a column, and
   every cursor row keeps `ms = frame * 40` (`engrave/frames.py:700-723`; test `test_sheet_printed_engine2.py:87`); `placeAt` interpolates
   linearly, so the cursor already crosses the extra space faster. 5.3 adds a test for the grupo pads and a line with the pentagrama extra,
   and checks it in the browser on a printed sheet. `columnEdges` bands start mid-gap: cosmetic, left as is.
2. **The printed names survive every edit.** `printed.reapply` keeps the name of every note it takes from the stored sheet (the print's
   name) and runs the key rules only on notes the stored sheet does not hold (a new or moved note). Reason: the printed name is the
   truth on a printed sheet; this does not depend on the second pass setting `sp`.
3. **`stem2` entries and staff-3 notes survive every edit.** `printed.reapply`, `drawn_notes`, `_usable`, `_rewrite`, `reading._drawn` and the
   other `(frame, midi)` selections of the study (section 2 table) treat a `stem2` entry as part of its head (it follows its head, it goes
   when its head goes, it is never a pick) and a staff-3 note as its own note (never taken for a hand note).
4. **Ids of staff 3.** A head of the pentagrama extra has `data-note = "<frame>:<midi>:3"` (the frame stays the first number, so the
   frontend helpers that read the frame keep working); a hand head keeps `"<frame>:<midi>"`.
5. **(b) Other names on click, printed sheets only.** The Alteration row of the note toolbox is shown for **every** note of a printed sheet
   (natural notes too), and each button shows the other name it writes (for example G5 offers F𝄪5 and A𝄫5; B♯ is offered on C). The backend
   edit is the existing `reading.set_alter` (undoable). Audio sheets keep today's row. The brief's other idea (change the armadura of a
   passage with many signs, line 51) is not in the plan: not done.
6. **(c) The main pentagrama.** A **passage** is a maximal run of consecutive compases that hold notes of the pentagrama extra (across
   lines and pages). On a pick of a staff-3 head, or of a head of the hand of the extra staff (`ExtraStaff.hand`) inside a passage, the toolbox
   shows a row **Staff** with one button **Keep this staff** (tooltip: "Remove the other staff of this hand here"). It acts on the whole passage
   of the picked note:
   - kept the hand's staff: the staff-3 notes of the passage go from the sheet (sheet only);
   - kept the extra staff: the hand's notes of the passage go from `notes.pmn` and from the sheet, the staff-3 notes become live notes of that
     hand in `notes.pmn` and notes of the hand's staff in the sheet (normal size, their stems, grupos and names kept);
   - one undoable step (`_Step` with `removed` both ways and the sheet patch), as `add_note` and `remove_notes`; when no staff-3 note is left,
     `extra_staff` and `clefs[3]` go too.
   Route: `POST /sheet/{uuid}/main-staff` `{"notes": [refs]}`, answers the redrawn sheet like the other edits; history label
   "Keep the lower staff of the left hand" (upper / lower / extra wording from the place).
7. **Contract for the frontend.** `drawn_notes` lists staff-3 heads with `"staff": 3`, `"ref": "<frame>:<midi>:3"`, `"hand"` = the hand of
   the extra staff; every drawn note gets `"staff"` (1, 2 or 3). The sheet answer gets `"extraStaff": null` or
   `{"hand": "right" | "left", "place": "above" | "between" | "below", "passages": [{"start": <frame>, "end": <frame>}]}` (`end` inclusive, the
   last frame of the passage's last compás). A staff-3 note opens the toolbox with the Staff row only (it is not in `notes.pmn`).
8. **Trial pieces.** Printed sheets for the trials come from the ground-truth annotations through the second pass, stored as temporary
   PDF-kind pieces of the test user (`ocr/lab/app_piece.py`, step 5.3-C), named `08 trial ...`, deleted at the end. Never a real library piece.

## 3. Steps of 5.3

| Step | What | Files | Agent |
|---|---|---|---|
| 5.3-A | Backend: decisions 2, 3, 4, 6, 7; `shift_notes` / `change_notes` with `printed=`; tests | `aitu-backend/src/aitu_backend/part_sheet/`, `api/sheet.py`, `sheet/engrave/svg.py` + `frames.py` (ids only), `aitu-backend/tests/test_sheet_printed_app.py` (new) | Opus 5.5 |
| 5.3-B | Frontend: decisions 4, 5, 6, 7 | `aitu-frontend/src/` (toolbox, sheet view, api types) | Opus 5.5 |
| 5.3-C | Trial pieces from annotations; then the browser check of a, b, c | `aitu-backend/ocr/lab/app_piece.py`, `aitu-frontend/scripts/check-printed-sheet.mjs` (new) | Sonnet 5.5, then Opus 5.5 for the check |

## 4. Log
- **5.3-C, part 1 done (Sonnet 5.5).** `ocr/lab/app_piece.py` (`create <ann...> --name "08 trial x"`, `list`, `delete <uuid>|--all`; run from
  `aitu-backend` with `env PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python ocr/lab/app_piece.py ...`; it reads `.env`),
  its test `ocr/tests/test_app_piece.py` (3 pass, temporary storage), `ocr/lab/trial_ann/accidentals-one-bar.ann`. Owner: the user `master`
  (the browser scripts' user). It stores the second pass's F1 as it is (no `printed.reapply`). Pieces (URL `http://192.168.0.112:5173/projects/<uuid>/sheet`):
  `36d04a7f-1d8e-4acc-a0ba-620de3aaa205` "08 trial bars and grupos" (examples 07, 13, 19: normal, double, repeat-end, final bars, armadura
  changes, a sub-grupo); `80af411c-f36e-4674-a3ab-5b513f1a12fc` "08 trial pentagrama extra" (example 14, 11 heads on staff 3);
  `d8081940-60b6-491c-89f9-b8236b08ab63` "08 trial accidentals" (4#: F𝄪5, B♯4, G4, E♯5). All three draw (`GET /sheet` 200). Delete them at the end.
- **5.3-B done in code (Opus 5.5), not yet seen in a browser.** `api/sheet.ts` (`staff`, `ExtraStaff`, `extraStaff`, `extra_top/bottom`,
  `sheetApi.mainStaff`), `readingTools.ts` (`onExtraStaff`, `passageAt`; staff-3 notes out of `chordOf`/`handColumns`), `FramesNoteToolbox.tsx`
  (Alteration row with the names on the buttons for every note of a printed sheet; Staff row "Keep this staff", `data-testid="keep-staff"`),
  `FramesSheetPage.tsx` (`handNotes`, `keepStaff()`), `FramesSheetView.tsx` + `geometry.ts` (`staffSpan`: the cursor line also covers the extra
  staff). A staff-3 ref `f:m:3` is filtered out of every hand edit; a staff-3 pick shows the Staff row only; a mixed pick shows no Staff row.
  Build and lint pass. To verify with the backend: `extraStaff.hand` is "right"/"left"; `extra_top/bottom` are absolute y like `staff_top`.
- **5.3-A done (Opus 5.5).** `printed.reapply` keeps staff-3 notes, moves `stem2` with its head, keeps every printed name (the key rules name
  only new notes and notes an edit renamed: `renamed()`/`names()`), `mend_groups` drops the counts of a beam group that lost a note;
  `passages()`, `extra_staff()`. `drawn_notes` skips `stem2`, lists staff-3 heads, gives `staff`; `draw` returns `extraStaff`.
  `reading._drawn` skips `stem2` (an edit of a head changes the head's own stem only). `shift_notes`/`change_notes` pass `printed=`.
  `edits.main_staff` + `POST /sheet/{uuid}/main-staff` (409 on: not printed, outside a passage, other hand, unknown ref, two staves, empty);
  labels "Keep the lower/upper staff of the left hand"; keeping the extra staff carries its clef onto the hand over the passage. Engine: only
  `frames._extra_ref` (ids). Measured: `extraStaff` = `{"hand": "left", "place": "below", "passages": [{"start": 24, "end": 71}]}`.
  Tests: `tests/test_sheet_printed_app.py` 20 (rerun by the orchestrator: 20 pass); sheet + pdf 615; full suite 2593 passed, 1 skipped; no
  golden file changed; one line of Phase 2's `test_sheet_printed_engine3.py` (ref `60:50` → `60:50:3`). Not done: paste and take-out
  (`lengths.py`) do not move `bar_lines` or staff-3 clefs (older than 5.3). A printed name also stays through an armadura change; "Back to the
  spelling of the key" gives the rule's name.
- Phase 2 (05:00 to about 05:50) edits grace-note functions of `engrave/layout.py`, `_chords` and the clef change of `engrave/frames.py`, for
  Phase 3. Told them Phase 5's only engine lines are `_extra_ref` and its two lines in `plan`.
- **5.3-C, part 2 done (Opus 5.5): the browser check passes.** `aitu-frontend/scripts/check-printed-sheet.mjs` (`npm run check:printed-sheet`,
  `--out`, `--keep`): it makes its own "08 trial check ..." pieces and deletes them; 36 checks, no console or HTTP error, no fix needed.
  (a) Cursor monotonic, never off the straight line between two columns (max 0.023 staff spaces, rounding); at the same gap time bar gaps
  are 1.8 to 2.4 times faster than inside a compás, grupo gaps a little faster (`GROUP_PAD` 0.4). (b) G4 offers "Fa-## 4", "La-bb 4"; renamed
  F##4 survives a figure edit; two undos give G4; B#4 offers "Do 5", "Re-bb 5". (c) Staff-3 pick shows only the Staff row; keeping it: staff 3
  gone, 11 notes on the left hand at normal size (29.2 px heads against 20.7 before), in `notes.pmn`, sound key changed; undo and redo exact;
  keeping the left hand removes staff 3 and changes nothing else. The orchestrator looked at `c1-extra-staff-before.png` and
  `c3-kept-extra-staff.png`: the ossia's chords and corchea now on the left hand, same grupo, same ledger lines. Screenshots:
  `http://192.168.0.112:8099/08/phase5/` (a1, b2, b3, c2, c3, c6). Not checked: the cursor across a line change, a passage shorter than the
  piece, a mixed pick.

## 5. Open after W5a (for W5b)

1. Nothing of 5.3 is committed (plan: commit at the end of the phase). Phase 5's files: `aitu-backend/src/aitu_backend/part_sheet/`
   (`printed.py`, `build.py`, `reading.py`, `edits.py`), `api/sheet.py`, `tests/test_sheet_printed_app.py`, `aitu-frontend/src/` (api/sheet.ts,
   api/index.ts, readingTools.ts, FramesNoteToolbox.tsx, FramesSheetPage.tsx, FramesSheetView.tsx, geometry.ts),
   `aitu-frontend/scripts/check-printed-sheet.mjs`, `aitu-frontend/package.json`, `aitu-backend/ocr/lab/app_piece.py`, `ocr/lab/trial_ann/`,
   `ocr/tests/test_app_piece.py`, `context/implementations/08-ocr-best/phase-5/`, this file.
2. The three "08 trial ..." pieces of the user `master` stay for W5b; delete them at the end (`app_piece.py delete --all`).
3. 5.2 must give the PDF job the second pass's sheet with `printed=1`; the names need no `sp` any more (decision 2).
4. Paste and take-out (`lengths.py`) do not move `bar_lines` or staff-3 clefs.
5. Not done (not in the plan): the brief's idea of changing the armadura of a passage with many signs, as a suggestion (`08-prompt.md` line 51).
6. The `_extra_ref` lines of `sheet/engrave/frames.py` and the one-line change of `tests/test_sheet_printed_engine3.py` are already committed
   by Phase 2 (ba5f2a0, 2026-11-30 06:05, because the sessions share these files). After that commit, `test_sheet_printed_app.py` and
   `test_pdf_piece.py` still pass (rerun by the orchestrator).
