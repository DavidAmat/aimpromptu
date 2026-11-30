# F1 and the engine for printed sheets: the decided additions (Phase 2, tasks 2.3 and 2.4)

Decided by the orchestrator (2026-11-29) from [`2.1-study.md`](2.1-study.md). Every agent of tasks 2.3 and 2.4 reads this file and applies it.
Paths: `SS/` = `aitu-backend/src/aitu_backend/sheet/sheet/`, `SE/` = `aitu-backend/src/aitu_backend/sheet/engrave/`.

**The rule above all:** a sheet that uses none of the additions reads, checks, writes and draws exactly as before (the one exception is the new
octava line of the frames engine). The additions are for a frames sheet with `printed=1` (`Sheet.printed`), written by the second pass of the OCR.

## 1. Data (`SS/data.py`)

| Field | Type, default | Meaning |
|---|---|---|
| `Note.stem` | `int | None`, `None` | `1` stem up, `-1` stem down, as printed. `None`: the engine decides, as today |
| `Note.beam_counts` | `tuple[int, int] | None`, `None` | The líneas gruesas that touch this note's stem on its left and on its right (a short one counts on the side where it points). `None`: the engine derives the beam lines from the figures, as today |
| `Note.stem2` | `bool`, `False` | This entry is **not a head**. It is a second stem on the head of the note with the same pitch, staff and frame: its own `figure`, `beam`, `beam_counts`, `stem`. It never sounds: every count of notes, every conversion to the matrix or to `notes.pmn`, `drawn_notes` and the `data-note` ids skip it |
| `Note.grace_after` | `bool`, `False` | A grace note drawn **after** the note before it in its hand (the end of a trino), not before the next one |
| `Note.stem_mark` | `str | None`, `None`, `compare=False` | A CSS class for the stem, the flag and the beam lines that this note owns (the diff drawing). Like `Note.mark` (the head), it is never written in F1 |
| `Note.staff` | also `3` | The pentagrama extra `X` (section 3) |
| `Sheet.bar_lines` | `list[tuple[int, str]]`, empty | `(frame, kind)`: a bar line stands just before the column `frame` (the first column of the next compás; for the last bar line of a piece, a frame after the last note). Kinds: `normal`, `double`, `final`, `repeat-start`, `repeat-end`, `repeat-both` |
| `Sheet.extra_staff` | `ExtraStaff | None`, `None` | The pentagrama extra: `place` (`above`: over the upper pentagrama; `between`; `below`: under the lower one), `small` (bool), `hand` (1 or 2: the hand it is an alternative of; default 1 for `above`, else 2) |

`Note.dots`, `Note.tuplet`, `Note.tgroup` exist already. A tuplet is set only when the print shows a number.

The hand of a printed note is its pentagrama (`staff` 1 right, 2 left), as today. A note of the right hand printed in the lower pentagrama is
`staff=2` (the user can change hands in the app later).

## 2. F1 text, frames view (`SS/f1.py`)

| Text | Field |
|---|---|
| tags `up`, `dn` | `Note.stem` |
| `b3=2/1` (beside the plain `b3`) | `Note.beam` and `Note.beam_counts` |
| tag `stem2` | `Note.stem2` |
| tag `after` (only with `grace` or `grace/`) | `Note.grace_after` |
| `C5:4.`, `t3`, `(t3`, `t5:4` | exist: dots and tuplets |
| a line `f<column> bar` or `f<column> bar=<kind>` | `Sheet.bar_lines` (`bar` alone is `normal`) |
| a hand `X:` in a column line; `X=<clef>` in the clefs line; a line `extra X=<place>[,small][,hand=R|L]` after the clefs line; `clef=` changes inside `X:` | `staff=3`, `Sheet.clefs[3]`, `Sheet.extra_staff`, `Sheet.clef_changes` |

The writer writes the new text only when the field is set, so the text of an old sheet does not change. Notes that differ in one of the new
fields are not joined in one chord token. The bars view is not changed.

## 3. `frames.check` (`SS/frames.py`)

For a sheet with `printed`:

- accepts puntillos, tuplets, beam groups of any length, `bar_lines`, the staff 3 when `extra_staff` is set, `stem`, `beam_counts`, `stem2`,
  `grace_after`;
- does not compare the names with the spelling rules (a printed sheet keeps the printed names);
- new problems: a `stem2` entry with no head of the same pitch, staff and frame; `beam_counts` on a note with no `beam`; a figure that does not agree
  with the counts (`max(left, right)` beam lines: 1 corchea, 2 semicorchea...); a bar line of an unknown kind; a note of staff 3 with no
  `extra_staff`; `grace_after` on a note that is not a grace note.

For a sheet without `printed` nothing changes: every new field is a problem there (the product rules of an audio piece stay).

## 4. The signs of a printed sheet (`SS/frames.py` `printed_signs`, `SS/spelling.py`)

For a sheet with `printed` (plan section 2.3; the old rules 7 and 8 do not run on it):

1. A note whose name is outside the armadura in force prints its sign **every time** (also a doble sostenido and a doble bemol: `sign` gives them,
   and the engine draws them; today they crash it).
2. A note whose name agrees with the armadura prints its sign (the sostenido or bemol of the armadura, or a becuadro) the **first time it comes
   back** after a note of the same letter and octave in the same staff was altered outside the armadura, when it comes back in the same compás or
   in the next one (compases from `Sheet.bar_lines`; a sheet with no bar lines: only when it comes back within the same beam group or as the next
   note, as the old rule).
3. Nothing else prints a sign.

A sheet without `printed` keeps the rules of today.

## 5. The engine (`SE/frames.py`, `SE/layout.py`, `SE/vrv.py`, `SE/svg.py`)

1. **Stems and beams as given.** `Note.stem` decides the side of a chord's stem. `Note.beam_counts` decides the beam lines: between two notes next
   to each other in a group, `min(right of the first, left of the second)` lines join them; the rest of each side are short lines (stubs) on that
   side. A group may hold stems up and stems down around its lines. A group across the two pentagramas keeps working, with counts.
2. **Two stems on one head.** A `stem2` entry draws no head: its stem starts at the head of its note and goes to its own group or flag. A unison is
   not merged when one of the two is a `stem2` entry.
3. **Puntillos and tuplet numbers** are drawn (`L._vrv_dots`, `L._tuplet_marks_vrv` exist for the bars engine).
4. **Doble sostenido and doble bemol** are drawn.
5. **Bar lines**: the four shapes (thin; two thin; thin and thick; with the two dots of a repetition), through all the pentagramas of the line. A
   bar line adds a small extra space (about 1 staff space on each side). The cursor's rule does not change: a column keeps its time, so the cursor
   crosses the extra space faster.
6. **Space between groups**: in a printed sheet, a little extra space (about 0.4 staff spaces) before the first note of a beam group that follows
   another note of its hand, and (about 0.25) where the beam lines of a group break into sub-grupos (a gap where fewer lines join than the two notes
   have).
7. **Armadura change** of a printed sheet: only the new armadura is drawn (no cancelling becuadros). Other sheets keep them.
8. **The octava line, for every piece** (frames engine only; the bars engine and its golden files keep the old one): a short stroke down a little
   before the first note of the run (about 0.6 staff spaces left of its head, or of its sign), a dashed line to a little after the last head of
   the run, a short stroke down there, and the number (`8` or `15`) above the line near its start. For `8vb` and `15mb` the line is under the
   pentagrama, the strokes go up, and the number is under the line.
9. **Grace notes**: a group of slashed grace notes gets its slash on the first stem; a `grace_after` note is drawn after the chord before it.
10. **Classes for the diff drawing**: every stem, flag and beam polygon carries the class of `Note.stem_mark` when it is set; `render_frames`
    takes a `colors` map (class to a style: `fill`, `stroke`, `stroke-width`) that `to_svg` applies to heads (`Note.mark`), stems, flags and beam
    polygons. A head can have a red outline and a black inside (a stroke on its glyph).
11. **The pentagrama extra** (`staff=3`): drawn at its place (`above`, `between`, `below`), with its clef, at 0.7 of the size when `small`,
    joined to the line by the system-start line; only over the compases that hold notes of it (whole compases, from `bar_lines`; joined when they
    are next to each other). Columns are shared with the other pentagramas.
12. **Hollow heads on a group** need no change: the second pass writes the figure of the group on the note.

## 6. Who edits what

| Step | Files | Agent |
|---|---|---|
| A. data, text, check, signs | `SS/data.py`, `SS/f1.py`, `SS/frames.py`, `SS/spelling.py`, `SS/common.py`, their tests, `documentation/services/backend/sheet-f1.md` | one Opus 5.5 |
| E1. engine: items 1 to 4 | `SE/*`, tests of the engine | one Opus 5.5, after A |
| E2. engine: items 5 to 10 | `SE/*`, tests of the engine | one Opus 5.5, after E1 |
| E3. engine: item 11 | `SE/*`, tests of the engine | one Opus 5.5, after E2 |
| second pass (task 2.3) | `aitu-backend/ocr/aitu_ocr/second_pass/` only | one Opus 5.5, after A |

Not in Phase 2 (Phase 5 does it): `part_sheet/` (edits, `printed.reapply`, hands), the PDF job, `omr/`.
