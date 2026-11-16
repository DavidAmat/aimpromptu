# 07, Phase 4: F1, the new marks

Date: 2026-11-16. Audience: the agents of Phases 5 to 10 and of the research step before Phase 6 (technical). Status: **done**.
Plan: [`07-plan.md`](07-plan.md) section 5; checklist: [`07-checklist.md`](07-checklist.md), Phase 4. Branch `feat/07-pdf-sheet-reader`.
The phase before: [`07-implementation-phase-3.md`](07-implementation-phase-3.md).

# 1. Summary

- **The trill tags** of research plan 02b are in the app's F1, from the draft `phase-4-draft/f1-trills.patch`, with
  three changes (section 2): the frames end of a wavy line is a column with at most two decimals, the bars ends wait
  for the last bar in a list of each `read` call (the draft kept them in a module list, shared by threads), and an
  error in an end names the bar of its note.
- **Small print played in time**: `Note.print_small`, F1 tag `small` (section 3). The reader sets an attribute of that
  name already, so the reader needs no change to write it.
- **`frames.check`** already accepted every ornament and field; it now also asks two things of the new marks: an
  accidental above a trill needs a trill sign, and a wavy line ends after its note (section 4).
- `data.to_frames_sheet` turns a bars trill end (quarters) into a column, as it does for the clefs.
- **Tests**: `tests/test_sheet_f1_marks.py`, 30 tests: the research's 10 trill tests on the app's names, and 20 new
  ones. The plan named it `tests/test_f1_trills.py`; the app names its sheet tests `test_sheet_*.py`, and the file
  also holds the small mark.
- **Every old sheet the same**: the 218 `sheet.f1` of the database and the 129 F1 files of the app's golden folder
  (355 086 notes) give the same written text and the same `check` problems with the code before and after the phase.
- **The backend suite on the CPU**: 1 422 passed, 1 skipped (1 392 before, plus the 30 new tests).
- **The reader with this F1** (a scratch copy of aimpromptu, `copy_code.py --code` from research `6a08a4c`): 956 of
  958 tests pass; the 2 that fail are the 2 golden pages of small print, whose `reading.f1` and `frames.f1` now carry
  `small` and differ by nothing else (section 5). The research must make these 4 files again before Phase 6 copies
  the reader (section 6).
- Docs: `documentation/services/backend/sheet-f1.md` (sections 2, 4, 9) and the core README
  (`aitu_backend/sheet/README.md`, the F1 additions and `frames.check`).

# 2. The trill tags (task 4.1)

The draft applied as it was (`git apply`), then:

| change | why |
|---|---|
| **Frames end with decimals**: `~>f61.53`; a whole column stays `~>f30`; at most two decimals, no trailing zeros (`_col_text`); more decimals, `~>f61.`, `~>f.5` are errors | open point 1 of `07-context.md` section 5.4. The reader's `trill_frames` puts the end between the columns of the two onsets around it, at the share of the print (the user's rule of 2026-11-15). A whole column cannot do that when the two onsets are one column apart, which is common for the fast closing notes of a trill. The engine's `frames._x_of` already places a decimal column (it interpolates by frame between drawn columns), so the drawing of Phase 5 needs nothing more. Two decimals are 0.4 ms. |
| The bars ends in a list of each `read` call, given to `_read_hands` | the draft's module list `_ENDS` was shared by every thread of the backend, and a text that failed after a `~>` left its note in the list, so the next `read` failed on a bar it does not have (`test_a_failed_read_leaves_nothing_for_the_next_one` fails with the draft) |
| An error in a bars end names the bar of the note (`bar 249: trill end in an unknown bar '251'`) | the ends are read after the last line, so the line number is not known any more |
| The module docstring of `f1.py` lists the new tags in their own sentence ("What a printed sheet holds") | the old sentence mixed them into the list of ornaments |

Unchanged from the draft: `Note.trill_end` and `Note.trill_acc`, `ORN_NAMES["shorttrill"] = "trs"`, the accidental
suffixes `tr#`, `trb`, `trn`, `tr##`, `trbb` (also after `trs`), the bars end `~>2+5/6` or `~>250:1+1/2`, and the new
fields in `_attrs` (a chord with another end or accidental is written as two groups).

# 3. Small print played in time (task 4.2)

- `Note.print_small: bool = False`, part of the note's content (it counts in `==`, as `spelled` does).
- F1 tag `small`, after `grace` and before the ornaments: `C5:16 b1 small`. Both views. In `_attrs`, so a small head
  and a big head of one column are two groups.
- The reader (`aitu_omr`) sets `print_small` on the notes of a reading and on the frames notes of `to_frames` as an
  attribute today; with the field, the same line sets the field, and F1 writes it. No change of the reader.
- The name `small` is plain; MusicXML calls these notes "cue" notes, but a cue note is usually not played, and these
  are.

# 4. `frames.check` and the old sheets (task 4.3)

`check` did not look at ornament names or unknown fields, so it accepted the new marks already. `_check_trill` adds:

- `trill accidental 3 on C5`: `trill_acc` outside -2..2 (F1 has no text for it);
- `an accidental above no trill sign on C5`: F1 writes the accidental on the sign's tag, so with no sign it would be
  lost;
- `the wavy line of C5 ends at f4, not after its note`: `trill_end <= frame`.

A line with no sign (`C5:4 ~>f6`) is allowed: the print has lines with no letters (the research draws them from the
head).

**Old sheets.** `scratchpad/dump_sheets.py` (not kept) read every `*.f1` under the database (mounted read-only:
218 texts, `vault`, `library`, `history`) and under `aitu-backend/tests/golden` (129), wrote each again in its view and
ran `check` on the frames ones, once with the code of `HEAD` (`git archive`) and once with the new code, in two
throwaway containers of `aimpromptu-backend:dev`. The 347 results are equal. 18 versions under `database/history/`
fail to read or write with both codes alike (`TypeError: '<' not supported between 'NoneType' and 'int'`): older
history files, not a matter of this phase.

The engine reads none of the new fields yet (Phase 5), and old sheets read into the same notes, so their drawing is
the same; `test_sheet_core_golden.py` (120 engraved passages) passes unchanged.

# 5. The reader with this F1 (scratch copy)

The research's `copy_code.py --code --app <scratch copy>` (research `6a08a4c`) accepted the app (its `Note` has
`trill_end`). In a throwaway container of the image, CPU, `AITU_OMR_MODELS` set: **956 passed, 2 failed**:
`test_golden_page_reads_as_stored[golden-28-beams-bars-small]` and `[golden-29-beams-frames-small]`.

| page | file | result |
|---|---|---|
| golden-28-beams-bars-small | `reading.f1` | differs only by ` small` (59 tags) |
| | `frames.f1` | differs only by ` small` (59 tags) |
| | `reading.json`, `notes.pmn` | equal |
| golden-29-beams-frames-small | `reading.f1` | differs only by ` small` (40 tags) |
| | `frames.f1` | differs only by ` small` (40 tags) |
| | `reading.json`, `notes.pmn` | equal |

This is the change `07-context.md` section 5.3 expected. The 4 new texts, made by the copied reader on the CPU, are
kept in [`phase-4-golden/`](phase-4-golden/): the research's new golden files must equal them.

No golden page holds a wavy line, so none shows `~>`.

# 6. Needed before Phase 6: a research step

`copy_code.py --code` copies the research's golden files, and two of them now fail; and `to_frames` still keeps the
end of a wavy line in an attribute that F1 does not write (`trill_end_frame`). So before Phase 6 copies the reader,
the research does these (in the research, commit on main, its rules of plan section 6.1). Added to the checklist as
task 6.0:

1. Copy the app's sheet again into the research from the commit of this phase
   (`experiments/02-E00-setup/copy_app_sheet.py --commit <sha> --force`). The app's F1 now has the trill tags and
   `small`, so the package can take `Note` and F1 from `aitu_app_sheet` only and stop using `aitu_notation.sheet`
   (plan section 4.1: "until Phase 4 brings the trill tags to the app").
2. `app.trill_frames` sets `note.trill_end = round(<column>, 2)` on the frames note (it may keep `trill_end_frame`
   for the research's drawing patch until Phase 11).
3. Make the golden files again: the only change must be the 4 files of section 5, equal to `phase-4-golden/`.
4. The research's checks (plan 02b section 5.2) and its test suite. The F1 frames text of a reading now writes `trs`,
   `tr#` and `small` where the old copy of the app's sheet wrote nothing or the raw name; the research report names
   every measure that changes and why.

This moves part of Phase 11 (the research copies the app's sheet again) to before Phase 6. Phase 11 still copies it
again from the merged commit.

# 7. Notes for the next phases

**Phase 5 (the drawing).**

- Fix 9 reads `Note.trill_end` (a frames column, maybe decimal) through `frames._x_of`, `Note.trill_acc` and the
  ornament `shorttrill`; fix 10 reads `Note.print_small`. The research's patches read the attribute
  `trill_end_frame`; the app's engine must read `trill_end`.
- The toolbox of the sheet knows only `trill` (`part_sheet/reading.py`: `SPANS`, `set_ornament`,
  `unwrap_ornament`). When the user takes a trill off a note, its `trill_acc` and `trill_end` stay, so the line would
  still be drawn once fix 9 draws it. `unwrap_ornament` should clear them, and should know `shorttrill`.
  `build.drawn_notes` sends `shorttrill` in a note's `ornaments` to the page; this phase did not check how the note
  toolbox (`FramesNoteToolbox.tsx`) shows a kind it does not know.

**Phase 7 (the PDF piece).**

- The AI prompts write F1 frames text. `levels._bare` drops the ornaments (so the trill accidentals) but not
  `trill_end` or `print_small`: a PDF piece would show `~>f...` and `small` in a prompt. `llm.frames._strip_marks`
  and `style.py` (Copy this style, the whole sheet) keep them too. A new AI run writes its own notes, and
  `build.user_marks` / `with_marks` carry only the user's marks, so the trills and small heads of a stretch the AI
  writes again are lost. Phase 7 chooses what an AI run does with a PDF piece.

# 8. Checks

| check | result |
|---|---|
| `tests/test_sheet_f1_marks.py` | 30 passed |
| the backend suite on the CPU | **1 422 passed, 1 skipped**, 141 s |
| old sheets (database and golden F1), code before and after | 347 of 347 equal (text and `check`) |
| the reader's 958 tests in a scratch copy with this F1 | 956 passed; the 2 small-print golden pages differ only by `small` (section 5) |
| `scripts/docs/check-links.py` | 579 files, 0 broken links |
| `scripts/docs/check-names.py` | 3 names in `documentation/services/frontend/` pages, the same before this phase |

# 9. Files

- `aitu-backend/src/aitu_backend/sheet/sheet/data.py` (`trill_end`, `trill_acc`, `print_small`; `to_frames_sheet`),
  `common.py` (`trs`), `f1.py` (the tags), `frames.py` (`_check_trill`).
- `aitu-backend/tests/test_sheet_f1_marks.py`.
- `documentation/services/backend/sheet-f1.md`, `aitu-backend/src/aitu_backend/sheet/README.md`.
- `context/implementations/07-pdf-sheet-reader/`: this report, `phase-4-golden/` (4 files), the plan (section 10) and
  the checklist.
