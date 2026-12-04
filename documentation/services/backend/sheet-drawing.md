> Context: [context/frontend/rendering.md](../../../context/frontend/rendering.md) (the backend half) ·
> [aitu-backend/src/aitu_backend/sheet/README.md](../../../aitu-backend/src/aitu_backend/sheet/README.md) (sections 10 and 15) ·
> [sheet-f1.md](sheet-f1.md) (the data the drawing reads)

# How the backend draws the sheet

The backend draws the new sheet as one SVG. The page shows that SVG and places its own overlay on it. This page
tells the drawing: the routes, the modules, the layout (columns, spacing, lines), the drawn lines, the glyphs, the
frame marks, the lyrics, the SVG and the pages for paper. The data the drawing reads is in
[sheet-f1.md](sheet-f1.md). The page that shows the drawing is [sheet-page.md](../../../context/frontend/sheet-page.md).

## 1. The routes and the call

| Route (`api/sheet.py`) | What it does |
|---|---|
| `GET /sheet/{audio_uuid}?width=` | `get_sheet` → `_answer`: the part's sheet, drawn for a page `width` staff spaces wide (default `DEFAULT_WIDTH` 130; the query accepts `build.MIN_WIDTH` 60 to `build.MAX_WIDTH` 320). Answers the SVG and the other fields of the page (section 9). |
| `GET /sheet/{audio_uuid}/pages?width=&height=&first=&gap=` | `pages`: the sheet on paper (Print to PDF), dealt onto pages (section 8). |

`_answer` takes the sheet's text (the run's text while the AI writes, else the stored one) and calls
`part_sheet/build.py` `draw(text, width)`. That function clamps the width, reads the text (`sheet/sheet/f1.py`
`read`), lists the drawn notes (`drawn_notes`), and calls `engrave/frames.py` `render_frames(sheet, Options(width=width))`.
The route then adds each note's end frame.

## 2. The modules

Paths are under `aitu-backend/src/aitu_backend/sheet/engrave/`. The line counts are from the code of implementation 08, Phase 2.

| File | Lines | What it does for the new sheet |
|---|---|---|
| `frames.py` | 1,991 | The engine of the new sheet: the columns, the spacing, the line breaks, the drawing of each line, the frame marks, the lyrics, the render step (`render_frames`) and the pages (`render_pages`). Its docstring names the rules. |
| `layout.py` | 2,995 | The drawing rules of the notes, from the bars engine: chords, stems, beams, accidentals, clefs, armaduras, grace notes, ottavas, the brace. `frames.py` calls about thirty of its functions (`L._draw_chord`, `L._draw_beam_group`, `L._draw_key`, ...). Its `STYLES` set the look; `set_style` runs when the module loads, with `"verovio"` as the default. |
| `vrv.py` | 1,306 | Verovio's drawing rules: beam places and slopes, stem lengths, the ledger lines, the rests, the dots, the accidentals. Used through `layout.py` while the style is `"verovio"` (`_vrv()`). |
| `glyphs.py` | 279 | The music font as SVG paths: `box(name)` (the metrics of a glyph) and `path_d(name)` (its outline). The font is Leipzig (section 5). |
| `svg.py` | 220 | `to_svg`: the SVG text of an `Engraving`, with the colours of the diff drawing (section 8). |
| `spacing.py` | 72 | `SpacingModel` and `load()`: the measured spacing (section 3). |
| `lyric_text.py` | 69 | `text_width` and `wrap`: how wide the words of a lyrics block are and where they wrap (section 6). |
| `cursor.py` | 119 | `render_song`: the render step of the **bars** sheet (the research viewer's sheet, with compases). Not used by the app; `scripts/draw_sheet.py` calls it. |
| `__init__.py` | 31 | The package's exports: `engrave`, `engrave_frames`, `render`, `render_frames`, `set_style`, `to_svg`. |

Data files in the same folder: `leipzig.json` (the glyphs), `spacing_model.json` (the spacing), and
`lyric_fonts.json` (the widths of the lyrics fonts). They are frozen: section 10 says how each one is made.

The files the page reads in `frames.py` are `FRAME_MS` (40 ms per frame) and `LYRIC_SIZE` in `sheet/sheet/data.py`.

## 3. The layout: from the columns to the lines

`frames.plan(sheet, opts)` makes the `Layout` in these steps:

1. **Columns.** One column for each frame that holds a note. Both hands share the column: what sounds at one frame is
   on one vertical line. A grace note joins the next chord of its hand (one slot per column). A note covered by an
   ornament is not drawn. A unison is merged into one head when `Options.merge_unisons` is on (the default). A chord
   of a hand is split into its voices (`_voices`) and a chord with a hollow head takes the figure of its stem
   (`_hollow_stems`): section 5b.
2. **Signs.** The printed accidentals come from `sheet/sheet/frames.py` `printed_signs` (the courtesy sign after a
   becuadro and the reminder becuadro included). `_head` gives each head its sign, and `layout.py` places the signs
   beside the heads; the signs of the voices of one column are placed together (`L._column_accidentals_vrv`).
3. **Clef and armadura changes.** A clef change is drawn before the first column of its hand at or after the change.
   When grace notes sound before the change, the clef goes between them and their note. Changes where a hand plays
   nothing meet before its next chord: only the last one is drawn, and none when it gives back the clef in force. A
   change after the last chord of its hand is dropped, except on a printed sheet (section 5c). An
   armadura change draws the cancelling becuadros and the new armadura before its column (a printed sheet: section
   5c).
4. **Gaps.** `_gap` gives the natural gap after each column from the time to the next column in either hand. The
   reference figure is `Options.quarter_ms`, else `sheet.space_ms`, else `sheet.quarter_ms`, else 500 ms. Figures
   are not read. Some places add room: a bar line, the groups of a printed sheet, grace notes after a note (section
   5c), the strokes of an octava line (section 5d), and the clef of the pentagrama extra where a stretch starts
   (section 5e).
5. **Line breaks.** `_break_lines`, greedy, from the start of each line (section 4).

### The spacing

`SpacingModel.gap(ioi)` is `base` × `f(ioi)`, where `ioi` is the time to the next column in negras (the reference
figure). `f` reads the measured `table` (12 values, interpolated on a log scale between the points), a power law
beyond the longest point, and the `floor` below. The values in `spacing_model.json` are: `base` 2.0 (a 16th gap, in
staff spaces), `alpha` 0.377 and `alpha_low` 0.285 (the power above and below a 16th), `floor` 0.72,
`accidental` 0.296 (extra room before a column with a printed sign), `clearance` 0.3 (the least paper between two
glyphs of neighbouring columns).

Empty time is shortened. Up to a blanca (`LONG_GAP`, 2.0 negras) the gap is the measured one. Beyond it, only
`Options.silence` (0.3) of the width the extra time would add is kept.

The least gap of a column is what its glyphs need: the right side of its chords, the left side of the next column,
and `clearance`. The gap is never less than that least gap.

### The line breaks

`_break_lines` fills each line from its start. Among the columns that fill the line to at least `Options.fill`
(0.8 of the staff width), the break goes after the longest pause (the most time between two columns). It never cuts
a beam group when a free place exists. Among the candidates, the cost counts first the beam groups cut with a part of
one note, then all the groups cut; a free place at least half the width from the start is preferred when one exists.
The last line of the song is not stretched when it is under 0.8 of the width (unless `Options.justify_last`).

A line is justified by adding the same amount to every gap. `_break_lines` finds that amount by a binary search (50
steps between -10 and 60 staff spaces) so that the line is `Options.width` wide.

## 4. The drawing of one line

`draw(lay)` draws every line of the plan (or the ones named) in `_draw_system`. A line is drawn in this order:

1. The **header**: the G and F clefs of both staves (`L._draw_key` for the armadura at the start).
2. The **columns**: each chord (`L._draw_chord`), its grace notes (`L._draw_graces`), its stems (`L._draw_unbeamed_stem`
   or the beam groups `L._draw_beam_group` and `L._draw_cross_beam` across the hands), its ornaments, its fingers,
   the wavy lines of trills (`_trill_waves`) and the octava lines (`_octava_lines`, section 5d). Ledger lines and the
   brace come from `L._vrv_ledgers` and `L._vrv_brace`.
3. The **armadura and clef changes** inside the line, and `Options.key_line` (a thin double line before an
   armadura change, off by default).
4. The **frame marks** (`_frame_marks`, section 7).
5. The **lyrics** (`_lyrics`, section 6). They come after the frame marks so that the words clear the numbers.
6. The **bar lines** (`_bar_lines`, section 5c), once the space between the staves is known.

The systems are then stacked from the top. The gap between two lines is `Sheet.line_space` (when the sheet sets it)
or `Options.system_gap` (5.0). The margin of the whole drawing is 3.0 staff spaces.

`Options` (the defaults): `width` 130 (the staff width, in staff spaces), `min_staff_gap` 6.0, `system_gap` 5.0,
`silence` 0.3, `fill` 0.8, `merge_unisons` True, `quarter_ms` None (the sheet's own), `key_line` False,
`frame_numbers` True, `justify_last` False.

## 5. The glyphs and the style

- The default style is `"verovio"`: the font is **Leipzig** (`glyphs.py`, the file `leipzig.json`, SIL OFL 1.1). Its
  drawing constants are Verovio's (for example `STAFF_LINE_W` 13/180, `STEM_W` 18/180, `BEAM_T` 0.5, `DOT_GAP` 0.5).
- The glyph outlines are in font units of 250 per staff space (`UNITS`). `to_svg` writes each glyph once in `<defs>`
  and places it with one `<use>` per glyph.
- A second style, `"op62"`, exists in `layout.py` (the Leland head, the Leipzig flat, slanting beams). It is not the
  default and nothing in the app selects it. Its engraved heads are off unless its style is chosen (`set_engraved`).

## 5b. The rules of a printed sheet (implementation 07, Phase 5)

The research on printed sheets (the PDF sheet reader, `context/implementations/07-pdf-sheet-reader/`) found what the
drawing must do to show what a printed sheet holds. These rules apply to every piece. A piece made from audio has one
figure per chord and none of the marks of a printed sheet, so for it only rules 1 to 4 change the drawing.

| # | Rule | Code |
|---|---|---|
| 1 | Left of a note, from the note outwards: the head on the other side of the stem, the signs of the chord (and of the other voices of its column), the chord fingers, the arpeggio, then the grace notes, last one first, each with all its ink (flag and slash on its right, its own signs on its left) | `layout._room_of_note`, `_grace_positions`, `_grace_tail`; `_extents`; `_column_accidentals_vrv` (`Chord.column_room`) |
| 2 | A clef change inside a beam group is one more box the beam clears: the beam moves away from the notes and the stems grow with it | `layout._clef_boxes`, `_draw_vrv_beam` |
| 3 | The spelling of the whole sheet (chords by look, single black keys away from their neighbour's height) | `sheet/sheet/spelling.py` ([sheet-f1.md](sheet-f1.md) section 6) |
| 4 | The reminder becuadro after an altered note | `sheet/sheet/frames.py` `_reminder_naturals` |
| 5 | Two voices in one hand: the notes of a column with another figure and no beam group, or on another beam group, are a voice; the highest has its stems up, the others down; a second between voices puts the heads side by side | `frames._voices`, `sheet/sheet/frames.py` `voices_of`; `L._voice_shifts`, `L._column_accidentals_vrv` in `plan` |
| 6 | A hollow head (blanca, redonda) in a chord of black heads or on a beam group keeps its shape on the stem of the chord, whose figure is that of its black heads (or of its beam group) | `frames._hollow_stems`, `sheet/sheet/frames.py` `stem_figures`; `layout._draw_chord` |
| 9 | Trills: the short trill sign (`shorttrill`) where the letters "tr" would stand, the accidental above either sign (`Note.trill_acc`, 0.65 of its size), and the wavy line (`wiggleTrill`) from the letters, or from the head when there are none, to `Note.trill_end`, a column that may fall between two drawn columns (`_x_of`), on into the next lines. A line that goes on into the next line starts after its header, just above the ink under it. The lines are drawn before the frame numbers and the lyrics, which clear them | `layout._trill_marks` (called by `_ornaments`), `frames._trill_waves`, `_wiggles` |
| 10 | Small print played in time (`Note.print_small`): the head at the size of a grace note (`GRACE_SCALE`), against its stem; its stem, flags and beams keep their size in the bars engine (the frames engine makes them small too: section 5c) | `layout._draw_chord` |

Rules 7 and 8 of the research (the times of grace notes and of tuplets of a printed sheet) are part of the reader's
conversion to notes and frames (`aitu_backend.omr.app`): an audio piece has measured onsets and no tuplets.
`tests/test_sheet_drawing_fixes.py` tests each rule on made-up sheets; the app's engine draws the reader's 30 made-up
golden pages exactly as the research drew them with its patches (Phase 5 report).

## 5c. A sheet read as printed (implementation 08, Phase 2)

The OCR of printed sheets writes a frames sheet with `printed=1` and the fields of [sheet-f1.md](sheet-f1.md)
section 2. These fields are never set on another sheet, so another sheet draws as before. The spec is
`context/implementations/08-ocr-best/phase-2/f1-printed-spec.md`, section 5.

| What | How it is drawn | Code |
|---|---|---|
| Stem side (`Note.stem`) | The stem goes where the print has it, over the engine's own choice | `frames._printed_stems` |
| Voices by stem and puntillo | Notes of one hand and column with no beam group are voices apart when their stem side (`up`, `dn`) or their puntillos differ, besides their figure (section 5b, rule 5): each has its own stem and its own dots (a `B3:4.` down under a `G4:4` up: two stems, one dot). `frames.check` uses the same rule. A sheet without `printed` keeps the voices of today | `sheet/sheet/frames.py` `voices_of(printed=True)`, `frames._voices` |
| Beam lines (`Note.beam_counts`) | Between two notes next to each other, `min(right of the first, left of the second)` lines join them; the rest are short lines on their side. A group can hold stems up and down, and can cross the staves | `layout._draw_printed_beam`, `vrv.count_polygons` |
| Second stem (`Note.stem2`) | A chord of its own that draws no head: its stem starts at the head of the same pitch. It has no `data-note` | `frames._second_stems` |
| Puntillos, tuplets | The dots, and one number per tuplet group (none on a group across the staves) | `layout._vrv_dots`, `layout._tuplet_marks_vrv` |
| Double signs | The doble sostenido and the doble bemol | `layout.ACC_GLYPH` |
| Bar lines (`Sheet.bar_lines`) | Before the first column at or after their frame, through both staves. Six kinds: `normal` (thin), `double` (two thin), `final` (thin, thick), `repeat-start`, `repeat-end`, `repeat-both` (with two dots in the middle spaces of each staff). A bar line adds its width and `BAR_PAD` (1 staff space) on each side. At a line break, the line ends with the closing part and the next line starts with the repeat-start after its header. A bar line after the last column is drawn at the end. The cursor keeps one row per column, so it crosses the extra space faster | `frames._bar_places`, `_bar_lines`, `_draw_bar_line` |
| Space between groups | Before a beam group that follows another note of its hand: `GROUP_PAD` (0.4). Where the lines of a group break into sub-grupos: `SUBGROUP_PAD` (0.25) | `frames._group_pads` |
| Armadura change | Only the new armadura (no cancelling becuadros), after the bar line with no more room. A change to no signs keeps its becuadros, else nothing would show it | `frames._cancels` |
| Slashed grace notes | A group of `grace/` notes gets one slash across its first stem | `layout._draw_graces_vrv` (`Chord.grace_slash`) |
| Small notes (`Note.print_small`; every frames sheet) | A chord whose notes are all small (`Chord.small`): a stem `STEM_W` × `GRACE_SCALE` wide, its free length at the cue size (`vrv.CUE`, 0.75) and never stretched to the middle line, and the flag at `GRACE_SCALE`; the stem stands where a normal head's would. A beam group whose chords are all small: beam lines 0.75 as thick and as far apart, short lines 0.75 as long, stems at the cue length (`vrv.beam(small=True)`, `vrv.small_sizes`). A group that mixes small and normal notes keeps normal lines, each chord its own stem | `layout._stem_size`, `_draw_unbeamed_stem`, `_draw_vrv_beam`, `_draw_printed_beam`; `vrv.small_stem` |
| Grace notes after a note (`Note.grace_after`) | They go with the chord before them in their hand, not with the next one. They stand at the end of that note: before the next column of their hand, or the bar line before it. The wavy line of a trill ends before them | `frames._chords`, `_after_target`, `_place_graces_after`; `layout._draw_graces_after` |
| Grace notes with their figures (`Chord.grace_figures`, step E5) | A lone grace note has the flags of its figure: 8 one, 16 two, 32 three (the stem goes on to the top of a fusa's flag); a negra has a stem and no flag, a blanca a hollow head and a stem; the slash only on `grace/`. A group of grace notes, before a note or after one, has the beam lines of its figures, at the cue size; a group that holds a negra or a longer figure is not beamed (each note alone). A sheet without `printed` draws every grace note as a corchea, as before | `layout._grace_alone`, `_grace_flag`, `_grace_head`, `_draw_lone_grace`, `_grace_tail`, `_after_tail` |
| Clef change after the last chord of its hand (step E5) | The print shows it at the end of the compás, for the next one: it is drawn small on its staff, `CLEF_PAD` before the bar line at the end of that compás (or before the next column, or at the end of the line), with its room in the gap; grace notes after a note stand left of it. Only the last such change of a hand, and none that gives back the clef in force. A sheet without `printed` drops it, as before | `frames._tail_clefs`, `_draw_tail_clefs`, `Layout.tail_clefs` |
| Room of a column (step E6) | In a printed sheet the room of a column is what is printed in it, not the time to the next column. Each note asks, from its column to the next column of its voice (the first of its hand that starts when the note ends), a room by figure: for a note of a beam group `BEAMED_ROOM` (corchea 2.3, semicorchea 1.9, fusa 1.6 staff spaces, `BEAMED_DOT` more for each puntillo), for any other note the spacing model's gap for its length. Columns that start while the note sounds (the other hand, a second voice) take only the room of their own heads and signs (a column of the other hand needs about half a head), and the missing room is shared among the gaps in between by their time. So the notes of a grupo are equally spaced, a small grupo gives a small drawing, and the two hands line up only in the columns the annotation makes (one frame = one x). `Options.print_room=False` gives the old room by time. Sheets without `printed` are not touched | `frames._printed_gaps`, `_printed_width`, `_hand_widths` |
| Second voice next to its column (step E6) | A second voice on its own column after a column of its hand stands right after that column's head and dot (the least room the glyphs need). Its notes between the notes of a beam group do not break the group in `frames.check` when their stem side is the other one. The second pass puts a second voice that starts with the column before, inside a grupo of that column that goes on, a little (`VOICE_LAG`, 1/100 negra) after it | `sheet/sheet/frames.py` `_check_hand`, `aitu_ocr/second_pass/timing.py` `_onset` |
| Grupo across the staves with every stem on one side (step E6) | One beam outside both staves: below the lowest head when every stem is down, above the highest when every stem is up, over both pentagramas, with the stems of the usual least length (the stem of a note of the far staff is long). No room is made between the staves for it (their space stays whole steps). A grupo with stems up and down (right hand down, left hand up) keeps its beam between the staves | `layout._draw_printed_beam`, `frames._outside` |

**Review 2 of the OCR dataset (implementation 08, Phase 3, group `render-espaciado`).** On a printed sheet only
(`Sheet.printed`; the room rules also need `Options.print_room`): a note asks its room (`_printed_width`) up to the
next column of **any** hand that starts when it ends, so a grupo that goes from one hand to the other keeps one step
per note; the signs and grace notes of that column stand in the white after the note (`SIGN_WHITE` 0.3, before
grace notes `GRACE_WHITE` 1.0), and the grace notes' room (`_grace_room`) comes on top of the note's room. In one
grupo across the hands, a stem up and the stem down of the next column stand `FACING_STEMS` (1.0) apart
(`_facing_stems`). The last grace note stands `layout.PRINT_GRACE_GAP` (0.15) from its note's signs. Grace notes after
a note stand by their time (`_after_span`, `_after_room`): before the next column of any hand, with room only when the
gaps there are too short, and on the x of a column of the other hand whose line they are written on; they keep their
own octava. The first column of a line stands at least 2.2 staff spaces after the header (`PRINT_LEAD`). Small notes
(grace notes and `sm`), their signs, stems and beam lines are drawn at `PRINT_CUE` (0.6) of a normal head (`_sizes`
sets `layout.GRACE_SCALE` and `vrv.CUE` while a printed sheet is planned and drawn, under a lock); grace notes `dn`
have their stems and beam below. The second pass guesses that a voice whose note ended before the column before comes
back after a silencio of that note's figure (`timing._rested`). `aitu_ocr.drawing` draws at the natural width
(`SLACK` 0.01). Tests: `tests/test_sheet_printed_engine7.py`, `ocr/tests/test_second_pass_rest_guess.py`.

**Review 2, group `render-colisiones`.** On a printed sheet only: every sign printed before a head is drawn
(`Note.sign_printed`, set by the second pass from the annotation, F1 `C4!` in the frames view; a courtesy sign too);
the rules of `_printed_sheet_signs` only add signs to the print's. The signs of a beam group with a chord whose signs
stack (heads less than `STACK_STEPS` 6 steps apart), and of a chord with `DENSE_SIGNS` (3) signs or more, are drawn at
`SIGN_SMALL` (0.7; `Chord.sign_scale`, `vrv.place_accidentals(scale=)`, the white beside them kept whole), with
`DENSE_WHITE` (0.6) before them. The least gap keeps the ink of two notes of one staff apart also across columns of
another staff (`_staff_room`); a sign stands `LEDGER_ROOM` (0.3) further from a head on ledger lines on its side of
the staff (`_ledger_room`), and clears the ledger lines of every head of its column (`place_accidentals(ledgers=True)`).
A second stem and new heads of one unit of the print (`=D4,E4:8 up`) are one voice with one stem (`_shared_stems`; the
second stem's note draws no head). A note hanging in a grupo with its stem on the side of the grupo's note, beyond
that note's head, stands `HANG_SHIFT` (half a head) aside with its own stem (`_same_side_shifts`). For every sheet:
the upper head of a segunda on a redonda (no stem) stands on the right, as with a stem up (`layout._right_side`).
`aitu_ocr.drawing.overlaps` counts the signs, heads, stems and ledger lines that share ink (`--overlaps`, `--white`).
Tests: `tests/test_sheet_printed_engine8.py`, `ocr/tests/test_drawing_overlaps.py`.

**Review 3, group `r3-silencios`.** A printed sheet may carry its columns of silencios (`Sheet.rests`, `(frame,
len_ms)`: a vertical line of the print with silencios and no head; the annotation's `rest <figure>` lines, set by the
second pass only, not in F1). They are never drawn: the blank space means "play nothing" (`_rest_room`). The gap that
holds them is at least the room from the column before to the first one (by the time between them), then
`model.rest` of a note's room from each one to the next point; silencios after a bar line stand after it (the bar
line moves left by their room, `Layout.bar_shift`), before the first column they widen the lead (`Layout.rest_lead`),
after the last column the end of the line. Tests: `tests/test_sheet_printed_review3_rests.py`,
`ocr/tests/test_second_pass_rests.py`.

## 5d. The octava line (implementation 08, Phase 2)

The user asked for an octava line that shows exactly where the passage starts and ends. The frames engine draws it
for every piece (`frames._octava_lines`); the bars engine keeps its old line (`layout._ottavas`) and its golden files.

- A run is the columns of one staff in a row whose chords have one octava. The octava of a column of one staff is
  that of its lowest note (`Chord.ottava`, set on every voice of the column by `frames._chords`): a column with a
  voice in 8va over a voice without has no line.
- Every head stands where its column's octava puts it: written octave = sounding octave − the octava of its column,
  not of the note (`layout.pos_of(n, clef, ottava)`). A note with `8va` in a column with no line stands at its
  sounding place; a note with none under a line stands an octave lower. Grace notes follow the column of the chord
  they are drawn with, and the line starts before them. So every head reads right. The bars engine keeps the note's
  own octava.
- A stroke towards the notes stands `OCT_BEFORE` (0.6 staff spaces) left of the first ink of the run: its head, its
  sign, or its grace notes. A dashed line runs to `OCT_AFTER` (0.5) right of the last head, and a stroke stands there.
  The strokes are `OCT_STROKE` (0.7) long; the line and strokes are `OCT_W` (0.1) wide. The dash is 0.45 long; the
  gap (about 0.3) is fitted so that the line ends on a dash.
- The line stands `OCT_CLEAR` (0.9) above the ink under it, and at least `OCT_OUT` (1.5) above the staff. The number
  (`8` or `15`, at 0.75 of the glyph) stands 0.2 above the line, 0.25 right of the start stroke.
- For `8vb` and `15mb` the line is under the staff, the strokes go up, and the number is under the line.
- The spacing gives the strokes their room (`plan` adds the two lengths to the least gaps beside the run). Close to a
  neighbour, a stroke stands half way between the two.
- A run that goes on into the next line ends at the end of the line with no stroke. It goes on after the next line's
  header, with its number and no stroke. So the strokes show only where the run starts and ends.

## 5e. The pentagrama extra (implementation 08, Phase 2)

Some prints have a third pentagrama in a line: an ossia over the upper one, or (Chopin, Variations Op. 2) a smaller
one under the lower one with another left hand. The OCR writes it as `Sheet.extra_staff` (`place`, `small`, `hand`)
and its notes as `staff=3` ([sheet-f1.md](sheet-f1.md) section 2). The frames engine draws it; a sheet with no
`extra_staff` draws as before.

- **Place.** `above`: over the upper staff's ink; the frame numbers and the lyrics go over it. `between`: the space
  between the two staves holds it. `below`: under the lower staff's ink. It stands at least `EXTRA_MIN_GAP` (5.0
  staff spaces) from the next staff's lines and `EXTRA_CLEAR` (1.5) from its ink. The brace stays on the two staves.
- **Size.** `small`: `EXTRA_SMALL` (0.7) of the size: heads, stems, beam lines, signs, dots, clefs, the space and the
  width of its lines. It is drawn in its own staff spaces with the rules of the hands' staves, then scaled
  (`frames._draw_extra`, `_transform`). Its primitives are staff 3; `svg.to_svg` places them at `System.extra_top`.
- **Columns.** Its chords are in the columns of the hands: the centre of a head stands on the centre of the heads of
  its column (a small head is moved right by `HEAD_W` × 0.15, `_extra_dx`). Its room counts in the spacing, scaled.
  Its beam groups are its own (`Layout.extra_beams`), never joined to a hand's group.
- **Stretches.** It is drawn only over the whole compases that hold its notes (from `Sheet.bar_lines`); compases next
  to each other are one stretch (`_stretches`, `Layout.stretches`). Its lines start and end at the ink of the bar
  lines, and the bar lines there and inside go through it (`_extra_bars`, at the x and width of the hands' bar
  lines). A stretch over a line break ends at the end of the line and goes on from the start of the next one. With
  no bar lines, it goes on each line from its first to its last column (`EXTRA_END_PAD`, 1.0, after it).
- **Clef and armadura.** At the start of each stretch, its own clef and armadura: at the start of a line, where the
  hands have theirs; after a bar line, `EXTRA_CLEF_PAD` (0.5) after it, with room made before the notes. Its clef
  changes, armadura changes, ledger lines, grace notes, dots, tuplets, ornaments, trills and octava lines are drawn as
  on the hands' staves.
- **Joins.** A stretch at the start of a line: the system-start line goes on to it. Inside a line: a thin line from
  the staff it stands next to, at its first bar line (for `between`, the bar line already crosses it).
- **Lines without it** have their usual height and drawing. A line with it is taller by the stretch and its gap.

In the rows of `render_frames` (section 8), `staff_top` and `staff_bottom` stay the top line of the upper staff and
the bottom line of the lower one (the page draws the hands' staves from them); `top` and `bottom` take in the
pentagrama extra, and a line that draws it adds `extra_top` and `extra_bottom` (the y of its top and bottom lines).

## 6. The lyrics

A lyrics piece is drawn above the upper staff, in the line that holds its first column. Its x is the x of that column
(between two drawn columns, by time, as the cursor's rule). The pieces of one line share one baseline, above the
ink under them: `LYRIC_BASE` is the lowest, `LYRIC_CLEAR` (0.8 staff spaces) the room above the ink. `Lyric.lift`
raises a piece further. Two lines of one piece are `LYRIC_LEADING` (1.2) of its size apart.

- The default size is `LYRIC_SIZE` (1.4 staff spaces); the sizes allowed are 0.8 to 4.2 (`LYRIC_MIN`, `LYRIC_MAX`, in
  `sheet/sheet/data.py`).
- A block put by hand (`at`, `dx`, `dy`) sits where it was put. A block with a `width` is wrapped to it
  (`lyric_text.wrap`, with the advance widths of `lyric_fonts.json`, so that the page and the PDF break the lines in
  the same places). No block passes the end of its line.
- A piece whose frames cross a line break is drawn in one part per line (`lyric_parts`, `data-part`). Its words are
  shared between the parts by the width of its frames on each line.
- The fonts are Lora (serif), Geist and Montserrat (`svg.LYRIC_FAMILIES`). The text colour is `#3a3a3a`.

## 7. The frame marks

Every `FRAME_MARK_EVERY` (100) frames, from the first column on, there is a **frame mark**: a grey dashed line across
both staves and beyond them (`FRAME_LINE_BELOW`, 2.0 staff spaces under the lower staff). It sits at the x of that
frame, by the cursor's rule. It is drawn before the notes, so the notes cover it. On its top, the frame number, and
above it the time of the frame (`mm:ss`, from 40 ms per frame). The numbers of one line share one height, above the
ink of the upper staff under any of them (`FRAME_NUMBER_CLEAR`). A number that would sit too close to the one before
it is left out (`FRAME_NUMBER_ROOM`); its line stays.

The SVG classes are `frame-line` (with `data-frame`, the frame), `frame-number` and `frame-time`. The colours are
`#b4b4b4` for the line and `#8a8a8a` for the numbers. `Options(frame_numbers=False)` draws none.

## 8. The SVG and the pages

`svg.to_svg(eng, px_per_space=10.0, note_ids=True)` writes the SVG. The user unit is the staff space, and the
drawing is scaled by `px_per_space` in the page. The SVG marks:

- `<g class="system">` for each line;
- `data-note="<frame>:<midi>"` on each notehead, the grace notes too (a merged unison lists all its pitches);
- `<text class="lyric" data-lyric data-start data-end>` for each lyrics piece, with `data-base`, `data-width`,
  `data-part`, `font-weight` and `font-style` when they are set, and one `tspan` per line;
- the frame marks as in section 7;
- `class="bar-line"` on the bar lines, `class="ottava"` on the octava lines and numbers;
- the classes of the diff drawing, only when they are set: `nh <Note.mark>` and `grace <Note.mark>` on a head;
  `stem <Note.stem_mark>` on a stem (and the slash of a grace note), `flag <mark>` on a flag, `beam <mark>` on a beam
  line. When one note of a beam group has a `stem_mark`, every line of the group takes it.

`render_frames(..., colors={...})` passes a style per class to `to_svg`: `{"wrong-place": {"fill": "#000",
"stroke": "#d00", "stroke-width": 0.16}, "missing": {"fill": "#d00"}, "wrong-grupo": {"fill": "#d00"}}`. A plain
string is a fill, as before. The style goes in a `style` attribute (it wins over the drawing's own colour); a
glyph's stroke width is turned into font units. So a head can have a red outline and a black inside. With no mark
and no `colors`, the SVG is the same as before.

`render_frames` also returns the rows that the page uses (the same keys as `GET /sheet/{audio_uuid}` in section 9):
`columns` (one row for each drawn column: `system`, `frame`, `x` in SVG units with the margin, `ms` = frame × 40),
`systems` (`index`, `first` and `last` frame, `top`, `bottom`, `staff_top`, `staff_bottom`, `left`, `right`; and
`extra_top`, `extra_bottom` on a line with the pentagrama extra, section 5e), `width`,
`height`, `lines` (the systems of the whole song) and `timings` (`parse_ms`, `plan_ms`, `draw_ms`, `svg_ms`,
`cursor_ms`, `total_ms`).

`render_frames(segment=(a, b))` draws only the systems that hold a column of frames `[a, b)`, with the line breaks
of the whole song. The app's routes do not pass `segment`: they draw the whole song. Only the scripts use it.

**The pages** (`render_pages`, Print to PDF): the song is drawn once at the paper's width (`Options.width`), and then
whole lines are dealt onto pages `page_height` staff spaces high. The first page is `first_height` (under its title).
A line never splits across a page turn; a line taller than a page has a page of its own. `gap` is the space between
two lines on paper (the default is the sheet's `line_space`). The route `GET /sheet/{audio_uuid}/pages` checks its
query: `width` 40 to `MAX_WIDTH`, `height` 20 to 1000, `first` 10 to 1000, `gap` 0 to 40. Each page answers `svg`,
`width`, `height`, `first` and `last` (the frames of its first and last columns). The route also answers
`build.sheet_settings` (the titles, the lyrics and the line space of the sheet).

## 9. The answer of `GET /sheet/{audio_uuid}`

Besides the SVG, the columns and the systems (section 8), `build.draw` answers `notes` (`drawn_notes`: `ref`,
`hand`, `pitch`, `figure`, `beam`, `grace`, `fixed`, `graceRule`, `spelled`, `finger`, `ornaments`, `ottava`),
`reading` (the key, the armadura and clef changes, `reading_summary`) and the sheet's settings (`sheet_settings`:
titles, lyrics, `quarterMs`, `spaceMs`, `lineSpace`). `_answer` adds `segments`, `source`, `stale`, `llm`, `editable`,
`history`, `audioRevision` and the end frame of each note. The fields of the edits are in
[endpoints.md](endpoints.md) (and [sheet-f1.md](sheet-f1.md) for the data).

## 10. Frozen data and where it comes from

| File | Made by |
|---|---|
| `leipzig.json` | `aitu_research.engrave.glyphs.export_bundle` (the research repository, not this one); `ornamentShortTrill` and `wiggleTrill` added in implementation 07, Phase 5, from the research's table of trill glyphs (Leipzig, from Verovio's data) |
| `spacing_model.json` | `aitu_research.engrave.spacing.fit`: the refit on 31,133 clean gaps (its `source` field says so) |
| `lyric_fonts.json` | `aitu-frontend/scripts/measure-lyric-fonts.mjs`, measured in the browser with the app's own fonts |

The listing of the frozen files is in [`sheet/README.md`](../../../aitu-backend/src/aitu_backend/sheet/README.md) section 6.

## 11. Tests and scripts

- `aitu-backend/tests/test_sheet_engrave_frames.py`: each note drawn once, the two hands on one column x, the printed
  signs, the grace notes and their clefs, the clef and armadura changes, the empty time, the line breaks (beam groups
  kept whole, the width filled), one segment drawn with the whole song's breaks, the beams across the hands, the
  frame marks and their numbers.
- `aitu-backend/tests/test_sheet_drawing_fixes.py`: the rules of section 5b, each on made-up sheets (the cases of the
  research's tests).
- `aitu-backend/tests/test_sheet_printed_engine6.py`: step E6 of section 5c (a grupo across the staves with every stem
  on one side, the room of a column by what is printed, a second voice next to its column).
- `aitu-backend/tests/test_sheet_printed_engine.py` and `test_sheet_printed_engine2.py`: section 5c (stems, beam
  lines, second stems, dots, tuplets, double signs; bar lines, spaces, armadura change, grace notes), section 5d (the
  octava line) and the classes and colours of the diff drawing. `test_sheet_printed_engine3.py`: section 5e (the
  three places, the size, the stretches, a line break, no bar lines, shared columns, beam groups and a clef change,
  and a sheet without it drawn as before).
- `aitu-backend/tests/test_sheet_toolbox.py`: the lyrics blocks (the format, the wrapping, the drawing, a piece over a
  line break) and the route of the sheet's settings.
- `aitu-backend/scripts/draw_frames.py`: draws the parts of the app (or a layer) with the new engine, checks each note
  is drawn once and counts the beam groups a break cuts, and times the cold and the warm draws.
- `aitu-backend/scripts/frames_gallery.py`: the gallery of the new sheet beside the bars sheet (`render_frames` with
  `segment`).
- `aitu-backend/scripts/draw_sheet.py`: the bars sheet, through `cursor.render_song`.
