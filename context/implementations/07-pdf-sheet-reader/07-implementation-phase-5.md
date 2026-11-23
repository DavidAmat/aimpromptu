# 07, Phase 5: The drawing fixes

Date: 2026-11-16. Audience: the agents of Phases 6 to 10 and of the research step before Phase 6 (technical). Status:
**complete**: the user looked at the gallery and accepted it as it is, spelling included (2026-11-17).
Plan: [`07-plan.md`](07-plan.md) sections 4.3 and 5; checklist: [`07-checklist.md`](07-checklist.md), Phase 5. Branch
`feat/07-pdf-sheet-reader`. The phase before: [`07-implementation-phase-4.md`](07-implementation-phase-4.md).

# 1. Summary

- **Fixes 1, 2, 4, 5, 6, 9 and 10** are in the app's engine and sheet rules as plain code (no patching), with the
  geometry of the research's patches (`aitu_research.omr.app.drawing_rules`, `omr.note_sides`, `omr.two_voices`).
  The app's engine draws the reader's 30 made-up golden pages and 11 hand-made sheets **exactly** as the research draws
  them with its patches: every primitive equal (section 5.1).
- **Fix 3, the spelling**: the user's rules (single note, chords, heights of single black keys, the columns of Sol#)
  are the app's own `sheet/sheet/spelling.py` now, run on the whole sheet by `proposal.frames.respell`; `frames.check`
  compares with them. They give exactly the reader's names (0 differences on every key and armadura, 20 000 random
  chords, 3 000 random sheets; section 5.2).
- **Fixes 7 and 8 (task 5.1)**: not needed by audio pieces. They convert written times of a printed sheet to ms (grace
  notes, tuplets); an audio piece has measured onsets and no tuplets. They stay in the reader (`aitu_omr.app`).
- **The toolbox**: a printed short trill counts as a trill, and taking a trill off clears `trill_acc` and `trill_end`
  (the Phase 4 note), backend and the page's button.
- **Every piece**: on the 20 library songs, 99 of 23 278 notes are renamed (10 songs), 6 reminder becuadros appear,
  grace notes stand clear (overlapping glyph pairs 1 452 -> 1 320, no new collision), no column has two voices, no
  check problem before or after, laying a sheet again costs 0.01 to 0.03 s more (section 6).
- **Golden files**: 8 of the 120 bars drawings of `test_sheet_core_golden.py` change (4 by fix 1, 4 by fix 2; section
  7). Three tests of `test_sheet_frames.py` that wrote the old spelling rule are rewritten to the new rules.
- **Tests**: `tests/test_sheet_drawing_fixes.py`, 26 tests on made-up sheets (the cases of the research's tests); 22
  fail on the code before this phase, 4 check what must not change. The backend suite: **1 448 passed, 1 skipped**.
- **The gallery** (task 5.4): `http://192.168.0.112:8099/07/phase-5/` (section 8). **The user accepted it** (2026-11-17).
- **The reader against this sheet** (scratch copy, as Phase 4): 951 of 958 pass; the 7 that fail change only `sp`
  and `small` marks (section 9). **Task 6.0 changes**: the research copies the app's sheet from the Phase 5 commit,
  not the Phase 4 one, and takes out its drawing patches first (they would draw the fixes twice).

# 2. The study (task 5.1)

- The research's copy of the engine (`src/aitu_app_sheet/`, from app commit `fec0c94`) equals the app's engine of
  `master` except the rewritten imports: `git diff fec0c94 ba1015c -- sheet/engrave sheet/sheet` is empty. So the
  research's patches apply to this engine as they are, and a parity check of the drawings is meaningful (section 5.1).
- **How a fix reaches a stored piece.** `build.current` lays every stored sheet again with today's code (`reapply` ->
  `propose_frames` and `llm.frames.assemble`, which calls `proposal.frames.respell`; the module docstring of
  `part_sheet/build.py`, case 1). The drawing reads the result. So a new rule reaches every piece the next time it is
  drawn, with no migration of the stored files. Nothing is written back.
- **Fixes 7 and 8 for audio pieces.** The app never turns written time into ms: a grace note of an audio piece has its
  own measured onset and column (`proposal.pipeline` decides which onsets are grace notes; `find_graces`), and the
  frames sheet has no tuplets (plan 03 section 3.1). Fix 7 (`GRACE_MS`, the gap shared before the note) and fix 8
  (`on_the_tuplet`) are conversions of a printed sheet's times; they stay in `aitu_omr.app` (`_ms_of`, `to_notes`,
  `to_frames`). Answer for plan section 4.3: the proposal for audio pieces does not need them.
- **Fixes 5 and 6 for audio pieces.** `assemble` gives every note the rule's figure (one figure per chord) unless the
  user fixed it, so an audio piece never has two voices in a column or a hollow head on a beam (measured: 0 such
  columns on the 20 library songs). Relaxing `frames.check` for them changes nothing for the AI: its answers are
  checked by `llm.frames.check_answer`, and `assemble` writes the figures again.
- **The bars engine** (`layout.engrave`, `cursor.render_song`) draws nothing of the product; only the 120 golden
  drawings of `test_sheet_core_golden.py`. It shares `_extents`, `_draw_graces`, `_column_accidentals_vrv`,
  `_draw_beam_group`, `_draw_chord` and `_ornaments` with the frames engine. The research patched both its engines
  (`note_sides.ENGINES`), so the fixes apply to both here too.

# 3. The fixes (task 5.2)

| # | Where | What (the research's reference) |
|---|---|---|
| 1 | `engrave/layout.py`: `_room_of_note`, `_grace_tail`, `_grace_positions` (new), `_extents` (+ the tail of a lone grace note), `_draw_graces` (the positions), `_column_accidentals_vrv` (`Chord.column_room`: the grace notes of a voice stand left of the signs of every voice of its column) | `omr.note_sides.grace_positions`, `room_of_note`, `tail_of_grace`, `_rules` |
| 2 | `engrave/layout.py`: `_clef_boxes` (new), `_draw_vrv_beam` adds them to the obstacles | `note_sides.clef_boxes` (the research added them to `members[0].grace_boxes`; here they are passed as obstacles, the same boxes, no change of the chord) |
| 3 | `sheet/sheet/spelling.py` (rewritten: `spell(midi, key, sharp=False)`, `sign_distance`, `black_without_signature`, `sharp_columns`, `chord_look`, `chord_cost`, `spell_chord` (cached), `apart_heights`, `name_notes`, `check_rules`); `sheet/sheet/frames.py` `rule_names` and `check`; `proposal/frames.py` `respell` -> `name_notes` | `aitu_omr.app.spell_note`, `sharp_columns`, `open_chords`, `spell_chord`, `chord_cost`, `apart_heights` |
| 4 | `sheet/sheet/frames.py` `_reminder_naturals`, called by `printed_signs` (rule 8) | `aitu_research.omr.app.printed_signs` |
| 5 | `sheet/sheet/frames.py` `voices_of`; `engrave/frames.py` `_voices` (in `_chords`), `plan` calls `L._voice_shifts` and `L._column_accidentals_vrv` for the voices of a column; `frames.check` (one figure per voice; another voice may stand between the notes of a beam group) | `omr.two_voices` |
| 6 | `sheet/sheet/frames.py` `stem_figures`, `HOLLOW`; `engrave/frames.py` `_hollow_stems`; `layout._draw_chord` (the hollow glyph, centred); `frames.check` accepts a blanca or redonda in a beam group | `aitu_research.omr.app.hollow_heads`, `aitu_omr.app.stem_figures` |
| 9 | `engrave/layout.py` `_trill_marks` (called at the end of `_ornaments`, both styles: the short trill, the accidental above, `Chord.trill_wave`), `WIGGLE_STEP`, `SHORT_SCALE`, `TRILL_ACC_SCALE`; `engrave/frames.py` `_trill_waves`, `_wiggles`; `leipzig.json` and `glyphs.G`: `ornamentShortTrill` (E56C), `wiggleTrill` (EAA4) | `aitu_research.omr.app.trill_marks`, `TRILL_GLYPHS` |
| 10 | `engrave/layout.py` `_draw_chord`: a head of `Note.print_small` at `GRACE_SCALE`, against its stem | `aitu_research.omr.app.small_heads` |
| toolbox | `part_sheet/reading.py`: `PRINTED_TRILLS`, `_spans_of`; `set_ornament` and `unwrap_ornament` take `shorttrill` as a trill and clear `trill_acc`, `trill_end`; `FramesNoteToolbox.tsx` `hasMark("trill")` is on for a `shorttrill` | Phase 4 report section 7 |

**Where the app differs from the research's patches** (each on purpose; none shows in the parity check):

- **The wavy line that goes on into the next line** starts after that line's header at a height of its own: just
  above the ink of that line under it (`_ink_edge - 0.25 + bottom of "tr" - 0.12`, the height the letters would
  have). The research kept the height of the start, which can cross higher notes of the next line, and needed the
  line before to be drawn in the same call: `render_frames(segment=...)` draws only some lines. Where the ink is the
  same the two agree (`case-trill-long` is equal).
- **The wavy lines are drawn before the frame numbers and the lyrics** (right after the ornaments of the line), so
  the numbers and the words clear them. The research drew them last and has no frame numbers.
- `Note.trill_end` (Phase 4: a frames column with at most two decimals) replaces the research's attribute
  `trill_end_frame`. In the bars engine `trill_end` is in negras; the bars engine draws no wavy line.
- A note with no figure counts as a negra in the hollow rule (the research's notes always had one); `stem_figures`
  leaves out covered notes (`orn`).
- `Options.align` grace positions (research comparisons only) still win over the new positions.
- **Spelling and the user's names**: a note the user spelled keeps its name; the chord rule names the other notes
  around it (`spell_chord(..., fixed=)`: the user's pitch class has one name), and `apart_heights` never renames it.
  The research has no user names.

# 4. Tests

`tests/test_sheet_drawing_fixes.py`, 26 tests:

| fix | tests |
|---|---|
| 1 | a grace note left of the sign of its note; every grace head and flag left of the ink of its note (signs, arpeggio, head) |
| 2 | a beam over a clef change inside its group, measured at the clef's own width (the old code crosses it by 2.3 staff spaces) |
| 3 | the chord rule (the user's cards), Sol# or Lab with no armadura, single black keys and their neighbours' height, a note the user spelled and `check` |
| 4 | the reminder becuadro after a note, inside a chord, when it does not apply, and in the engine |
| 5, 6 | `voices_of`, a hollow voice and a black voice, the hollow head on a beam's stem, a blanca and a black head on one stem, a voice with a hollow head, what `check` still refuses (two black figures on one beam, a negra in a beam group, a broken group with no other voice), one voice draws as before |
| 9 | the short trill, the accidental above, the wave to its end; a wave into the next line; letters only; the marks read from F1 |
| 10 | small and big heads; against the stem up and down |
| toolbox | a printed short trill taken as a trill; `unwrap_ornament` clears the marks |

Run on the code before this phase (a `git archive` of `HEAD`, a throwaway container): 22 fail, 4 pass (the 4 that
check what must not change: `check` still refuses, one voice as before, letters only, the small head on a stem down).

`tests/test_sheet_frames.py`: `test_the_users_spelling_examples` (now the user's rules 3 to 7 and `check_rules`),
`test_the_frames_text_reads_back_with_every_tag` (its grace note Mi#5 in Mi mayor is Fa5 now) and
`test_check_lists_what_breaks_the_rules` (the wrong name is now a Mi# that must be Fa) wrote the old rule 4.

# 5. Proofs

## 5.1 The drawing equals the research's

Scratch scripts (not kept): the research side, in its venv, builds each sheet (the reader's `to_frames` of the 30
golden pages from their `reading.f1` and `reading.json`; 11 hand-made sheets: grace notes with signs and an arpeggio,
a clef inside a beam group, reminders, two and three voices with signs, the four hollow cases of the research's tests,
the trill test, a wave into the next line, small heads), stores it as JSON and draws it with `drawing_rules()`; the
app side builds the same sheets with the app's `Note` and draws them with the new engine in a throwaway container.
**41 of 41 equal**, every primitive (kind, staff, data to 3 decimals, class, ref). Run again after the formatting.

## 5.2 The spelling equals the reader's

The new `spelling.py` (its `STEPS` import replaced) against `aitu_omr.app` in the research's venv: `spell` against
`spell_note` on every key 21 to 108 and armadura -7 to 7, both values of `sharp`: 0 differences; `spell_chord` on
20 000 random chords of 2 to 5 keys: 0; `name_notes` against `sharp_columns` + `spell_note` + `open_chords` +
`apart_heights` on 3 000 random two-hand sheets: 0. `check_rules()` is empty. 216 of the 1 320 single names (15
armaduras x 88 keys) differ from the old app rule.

# 6. Every piece: the 20 library songs

Each song's stored `sheet.f1` laid again by `build.current` with the code before and after (throwaway containers, the
database mounted read-only, `locate` filled from the folder names so the database file is not opened):

| measure | result |
|---|---|
| notes renamed | 99 of 23 278, in 10 songs (Poker Face 19, the two My Way 14 each, Hips Don't Lie 14, La Playa 11, Halleluyah 10, 99 Red Balloons 8, ...) |
| reminder becuadros | 6 |
| columns with two voices, chords with a hollow stem | 0, 0 |
| `frames.check` problems | 0 before, 0 after |
| overlapping glyph pairs (whole songs, width 110) | 1 452 before, 1 320 after: 132 fewer, nearly all grace flags on heads; the 5 "new" ones are a hollow third (Lab Do, before Sol# Do) and two becuadros of one column placed by Verovio's rule, both checked zoomed in: no ink touches |
| time of `build.current` | 0.02 to 0.13 s per song, 0.01 to 0.03 s more than before |

Places that read oddly, by the user's rules applied literally (shown first in the gallery):

- 99 Red Balloons f316 (Mi mayor): La#1 Sol#2 La#2 -> Sib1 Sol#2 Sib2 (the chord rule avoids the crowded second); the
  Si of the next chord then takes reminder becuadros.
- Poker Face f990 (Si mayor): Re#5 Re5 Re#5 Mi5 -> Mib5 Re5 Re#5 Mi5 (only the first Re# can leave the Re's height).
- La Playa f1637 (La mayor): Mi#2 Fa#2 -> Fa♮2 Solb2.
- Halleluyah f2381, My Way f551 (Do mayor): Sol# -> Lab (a bemol earlier in the song, or Fa in the chord).

# 7. Golden files (task 5.3)

`tests/golden/sheet/engrave/` (bars engine, `render_song`), drawn again with the new code, each looked at zoomed in
before and after (gallery section "Golden drawings"):

| file | fix | what moves |
|---|---|---|
| `passages/hand-7`, `passages/spell-5`, `passages/sym-5`, `songs/b80e6f5a` | 1 | the grace notes stand left of the signs and heads of their notes; the columns after them move |
| `clefs/H1-user`, `clefs/H2-new2`, `clefs/W2-new3`, `passages/clef-3` | 2 | the beams of groups with a clef change inside move away from the notes; only beams and stems (H1-user also its 8va line, clef-3 the brace height) |

Same primitives in each (count and kinds), only positions. `H1-user` and `H2-new2` keep their `cursor.json`. The
other 112 drawings, the proposal, checker and chain golden files are unchanged.

# 8. The gallery (task 5.4)

`gallery/phase-5/index.html`, served at `http://192.168.0.112:8099/07/phase-5/`:

- the numbers of section 6;
- **places to judge first** (section 6 list), each with the rule that gives it;
- 60 places of 17 library songs (every renamed note, sign change, reminder, up to 4 grace notes per song, the 2 clef
  changes inside beam groups), each a zoomed picture before / after, the changed names listed, and the whole line
  before and after as SVG;
- 16 made-up sheets for what an audio piece never has (two voices, hollow heads, trills, small print; plus fixes 1,
  2, 4), before / after, with their F1 text;
- the 7 small bars golden drawings that changed.

The pictures were made with Playwright's Chromium (`aitu-frontend/node_modules`). The library songs' places were
checked zoomed in one by one where they draw differently, and all songs by the overlap count of section 6. Made by
scratch scripts (not kept): `library_sheets.py` (the songs laid again), `render_jobs.py`, `crops.mjs`, `stack.mjs`,
`gallery.py`.

# 9. The reader against this sheet, and task 6.0

Scratch copy of `aitu-backend` with this phase's sheet, `copy_code.py --code` from research `6a08a4c`, a throwaway
container, CPU, `AITU_OMR_MODELS` set: **951 passed, 7 failed**.

| test | why | expected text |
|---|---|---|
| golden-08-chords-bars, golden-12-clefs-bars, golden-13-clefs-verovio, golden-14-alterations-verovio (`frames.f1`) | only `sp` tags: the reader marks `spelled` where its name differs from the app's `spell`, and the app's `spell` is now the user's rule (12, 13: 4 -> 0 tags; 14: 8 -> 6; 08: 0 -> 1, a Fab of the chord rule). Every note equal otherwise (read with the app's F1) | [`phase-5-golden/`](phase-5-golden/) |
| golden-28-beams-bars-small, golden-29-beams-frames-small (`reading.f1`, `frames.f1`) | `small` (Phase 4) | [`phase-4-golden/`](phase-4-golden/) (equal again with this phase's code) |
| `test_omr_reading.py::test_natural_sign_is_drawn_and_kept_by_the_app` | it asserts `spelled` and an `sp` tag for Si and Mi with 4 bemoles; those are now the app's own names (no `sp`); the signs (becuadros) and `check` are the same | - |

**Task 6.0, changed** (in the research, before Phase 6 copies the reader; plan section 10):

1. Copy the app's sheet from **the commit of this phase** (not of Phase 4): `copy_app_sheet.py --commit <sha> --force`.
2. **Take out the research's drawing patches first** (`drawing_rules`: `reminder_naturals`, `no_overlaps` on the app
   copy, `two_voices`, `hollow_heads`, `small_heads`, `trill_marks`): the copied engine has them, and the patches on
   top would draw them twice (the tail of a lone grace note added twice to `left`, small heads scaled twice, the short
   trill and its accidental drawn twice). This is task 11.2 for the app's copy; the research decides what stays for
   its own core engine (`note_sides` also patches `aitu_notation`).
3. `trill_frames` sets `note.trill_end = round(column, 2)` (Phase 4 report section 6).
4. The golden files made again: only the 8 files of the table above change, equal to `phase-5-golden/` and
   `phase-4-golden/`; `test_natural_sign_is_drawn_and_kept_by_the_app` asserts the app's names (no `sp`).
5. The research's checks; the names of the reader do not change (only the `sp` marks).

Optional for the research: `to_frames` no longer needs to leave "several figures" and "broken by" out of
`info["problems"]` (the app's `check` accepts the voices now); the reader keeps its own copy of the spelling and
`stem_figures`, equal to the app's (section 5.2).

# 10. Notes for the next phases

**Phase 7 (the PDF piece).** A stored sheet is laid again on every draw (`build.reapply` -> `assemble`). `assemble`
writes the rule's figures (one per chord, unless `fixed`), and its notes come from the algorithm with only the stored
decisions it copies: `trill_end`, `trill_acc` and `print_small` are lost, and so are two voices and hollow heads. A
PDF piece must not be laid again that way (for example a source of its own that `build.current` draws as stored, or
the reader's figures kept as `fixed`). Phase 4's note on the AI prompts still holds.

**Phase 8 (the screen).** The note toolbox shows a short trill as *tr* (`FramesNoteToolbox.tsx`); `drawn_notes` sends
`shorttrill` in `ornaments`. The page has no control for the accidental above a sign or the end of a wavy line.

**Phase 11.** The app's engine now holds fixes 1, 2, 4, 5, 6, 9, 10; the research's patches of its app copy go in
task 6.0 (above). The research's patch of its own core engine (`aitu_notation`) is the research's choice.

# 11. Checks

| check | result |
|---|---|
| `tests/test_sheet_drawing_fixes.py` | 26 passed (22 fail on the code before) |
| the backend suite on the CPU | **1 448 passed, 1 skipped**, 141 s |
| drawing parity with the research's patches | 41 of 41 sheets equal |
| spelling parity with the reader | 0 differences (2 640 single names, 20 000 chords, 3 000 sheets) |
| library songs before / after | 99 names, 6 reminders, 0 voices, 0 check problems, 132 fewer overlaps |
| the reader's tests in a scratch copy | 951 passed, 7 failed (only `sp` and `small`, section 9) |
| `npx tsc -b`, `eslint` (the toolbox file) | pass |
| black (`-l 100`) | the files that were black-clean before this phase are clean; the others keep their old state (only the new code lines wrapped) |
| `scripts/docs/check-links.py` | 0 broken links |
| `scripts/docs/check-names.py` | 171 findings, the same as before this phase |

# 12. Files

- `aitu-backend/src/aitu_backend/sheet/sheet/spelling.py`, `sheet/frames.py`; `sheet/engrave/layout.py`,
  `engrave/frames.py`, `engrave/glyphs.py`, `engrave/leipzig.json`; `sheet/proposal/frames.py`;
  `part_sheet/reading.py`; `aitu-frontend/src/pages/piece/sheet/frames/FramesNoteToolbox.tsx`.
- `aitu-backend/tests/test_sheet_drawing_fixes.py` (new), `tests/test_sheet_frames.py`, 14 files under
  `tests/golden/sheet/engrave/` (8 drawings).
- `documentation/services/backend/sheet-drawing.md` (section 5b and the rest), `sheet-f1.md` (section 6, tests),
  `aitu-backend/src/aitu_backend/sheet/README.md`, `context/frontend/annotations-notes.md`.
- `context/implementations/07-pdf-sheet-reader/`: this report, `phase-5-golden/` (4 files), `gallery/phase-5/`, the
  plan (section 10), the checklist, the README.
