# 07 (research plan 02c): context for the phases in aimpromptu

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-context.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. This is a copy for reference. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

Date: 2026-11-16 (plan 02c, Phase 2). Audience: the agents of Phases 3 to 10, who work in aimpromptu and never saw the research (technical).
The plan is [`07-plan.md`](07-plan.md); the reports of the research phases are [`07-implementation-phase-1.md`](07-implementation-phase-1.md)
and [`07-implementation-phase-2.md`](07-implementation-phase-2.md). Every path below that starts with `src/`, `tests/`, `experiments/`, `reports/`
or `data/` is a path of the research repository, `/home/david/Documents/projects/music/poc-aitu-research`, which stays on the machine.

# 1. Context

The research built a reader that turns the PDF of a printed piano sheet into the notes that aimpromptu draws and plays. It was built in plans 02
and 02b, measured there, and gathered in Phase 1 into one package, `aitu_omr`. Phase 2 made the scripts that copy that package, its tests and its
networks into aimpromptu. The agents of Phases 3 to 10 work in aimpromptu only. They need to know what the reader does, how good it is, what it
expects from the app's sheet, which tests travel with it, and what the research found that the app's drawing must change. This document holds
that, so that no agent has to read the research.

# 2. The reader in short

**What goes in:** a PDF (a scan or a file made by notation software) and the numbers of the pages of one piece, or the grey image of one page.

**What comes out:** a `Reading`: a sheet in bars (the research's F1 bars view) with every note's key, onset in negras, figure, dots, tuplet, beam
group, hand (pentagrama 1 = right hand, 2 = left hand), decoration notes, octava lines, clefs and clef changes, key signature, trills, plus ties
(`Reading.ties`) and the boxes of the print. `app.to_notes` turns it into the notes of `notes.pmn` (onset and length in ms with the reference
duration negra = 500 ms, key, hand), and `app.to_frames` into the app's F1 frames sheet (40 ms columns, plain figures, beam groups, the app's
spelling).

**How it reads a page** (the one reader path, `reader.py`):

1. the page is drawn from the PDF at 20 px per staff space, with one staff size for the whole PDF (`pages.pdf_space`: the median over all its
   pages of each page's own size, rounded to 0.1 px);
2. the staff lines are found on the grey page (`staffs`), then two small image networks (`symnet-a4.pt`, `symnet-a6.pt`, 3.5 M parameters each,
   run as one pair) give maps of note heads, signs, stems, beams and curves (`symnet`); the only step on the GPU;
3. the images without staff lines are made black and white (ink below 128);
4. the symbols are read from the maps and the ink (`symbols`; a text detector, `ppocr-v6-det-small.onnx` run by OpenCV, keeps letters from
   becoming note heads; `trills` finds trill signs), then the notes and their times, system by system (`assembly`, `rhythm`). The clefs, key
   signature, bar length and the last chord of each hand go on from one page to the next (`state`).

**Speed** (research machine): 1.51 s per page on the GPU (lines 0.38 s, networks 0.28 s, symbols 0.67 s, notes 0.18 s); on the CPU about 37 s per
page with 8 torch threads, 48.5 s with 4, 128 s with 1, because the networks take nearly all of it. The networks held at most 4.25 GB of GPU memory
on a page of 10 megapixels. The golden pages of the tests are much smaller: 2 to 7 s each on 4 CPU threads.

# 3. How good it is

## 3.1 The measures

The reader was measured on real passages of Chopin's works (scans of the Paderewski edition), each with a truth written in F1 and reviewed by the
user. Three sets: 48 dev passages (tuned on), 32 test passages (first a fair measure, then tuned on in plan 02b), 33 held-out passages (read once,
on 2026-11-16, never tuned on: the fair measure). The final numbers (`reports/02b/final.md`):

| metric | target | held-out (33 passages, 975 notes) |
|---|---|---|
| notes found (key on the right onset group) | 95 % | **98.0 %** |
| figure right | 95 % | 99.5 % |
| exact beam groups | 90 % | 89.3 % |
| key signature at the start | 98 % | 97.0 % (100 % once a truth error of H012 is fixed) |
| notes under an octava line right | 98 % | 100 % |
| time between onsets right | 95 % | **96.8 %** |
| clef changes found | 95 % | 100 % |
| tied notes found | | 76.5 % (13 of 17) |

17 of the 33 held-out passages have no error in what the app draws or plays; the other 16 have 23 errors. The held-out set is now seen: it is a
regression set, not a fair measure any more.

## 3.2 Phase 1: the package gives the measured readings

- The move of the code into `aitu_omr` changed no reading: every check of plan 02b section 5.2 gave equal outputs before and after, and 169 real
  pages (61 824 notes) gave identical readings.
- The one entry point (`read_pdf`, `read_image`) gives exactly the readings of the measures on 169 of 169 pages (48 dev, 32 test, 33 held-out,
  3 of the error set, 53 other real pages), with the networks run again on the GPU.
- CPU against GPU (the GPU runs the networks in half precision, the CPU in full precision): 104 of 106 pages identical; one page has two beam
  groups numbered in the other order with the same F1 and `notes.pmn`; one note of 40 274 differs (a small note of a run, F##5 on the GPU, F#5 on
  the CPU, F5 printed: both wrong).

## 3.3 Phase 2: the reader inside aimpromptu's backend image

The copy script put the package and its tests into a scratch copy of aimpromptu (`feat/06-copy-this-style` at `5753878`, which has the same sheet
code as `master`), with the draft of Phase 4's trill tags applied (section 8.3). The tests ran in a throwaway container of the image
`aimpromptu-backend:dev`, on the CPU, with opencv and pymupdf installed into a temporary folder (Phase 3 adds them to the image). **958 of 958 tests
passed**, the 30 golden pages included: the reader gives the same readings with the app's own libraries, which are older than the research's.

| library | research | aimpromptu image |
|---|---|---|
| numpy | 2.5.4 | 2.4.5 |
| scipy | 1.18.1 | 1.17.1 |
| torch | 2.14.1 | 2.13.0 |
| pillow | 13.0.0 | 12.3.0 |
| opencv-python-headless | 5.0.0.93 | not there (Phase 3) |
| pymupdf | 1.28.2 | not there (Phase 3) |

Phase 3 should pin opencv-python-headless and pymupdf at these versions, so that the golden pages stay a test of the same code.

# 4. Its limits (they travel with it)

- **Errors of the final measure** (`reports/02b/final.md`, section 3.3): ties missed when the curve map holds only a piece of the curve; a
  fingering or a tuplet bracket counted as a flag or a beam (4 figures of 970); small accidentals that touch a head (the kind of the dev passage
  P058: neither network sees them); a fingering read as a double sharp; a whole note with no stem beside a chord's stem placed at a time of its own;
  triplets with no printed 3 (archived by the user); trills: a missed "tr" with a short line, closing notes kept at the end of a line, accidentals
  above a sign rarely read.
- **Only one kind of print was measured**: scans of one edition (17 Chopin PDFs). A PDF made by notation software (vector, no embedded image) was
  never read; `pages._native_zoom` draws it as if it were scanned at 300 dpi. Phase 9 reads the user's own PDFs.
- **The state from the page before** was compared on 18 pairs of consecutive pages only (17 equal; the 18th better with the state).
- **One piece per upload.** No split of a book into works (the research needed an AI model for it).
- **No copyright material in aimpromptu**: the Paderewski scans and every image cut from them stay in the research (plan section 3.2). The app's
  tests use the golden pages, which are made-up music drawn by the research's renderers.

# 5. The package and its interfaces with the app

## 5.1 Modules and entry points

`aitu_backend/omr/` after the copy (`aitu_omr` in the research), 8 350 lines of Python, `models.json`, `trill_templates.npz` (151 KB), `README.md`
and a `SOURCE` file:

| module | what |
|---|---|
| `pages`, `staff_space` | PDF page to grey image at 20 px per staff space; `pdf_space` |
| `staffs` | staff lines, pentagramas and systems, the images without lines |
| `symnet` | the two networks (the pair) and their maps |
| `textboxes` | the text detector |
| `symbols`, `trills` | heads, stems, beams, flags, signs, octava lines; trill signs and their wavy lines |
| `rhythm`, `assembly` | the times of the notes of a bar; symbols to notes, system by system |
| `reading` | `Reading` (a sheet in bars, ties, extras), `to_dict`, `from_dict` |
| `reader` | `read_pdf`, `read_image`, `detect`, `read_maps` |
| `app` | `to_notes`, `pmn_body`, `to_frames`, `frames_text`, the spelling of aimpromptu, the timing rules |
| `models` | the fingerprints of the networks, `check`, `load`, `choose_device` |

```python
from aitu_backend.omr import app, models, pages, reader

nets = models.load("/home/app/omr")                  # checked against models.json; device: GPU with 5 GB free, else CPU
space = pages.pdf_space(pages.open_pdf(path))         # once per uploaded PDF (0.2 to 0.4 s per page of the PDF)
out = reader.read_pdf(path, [3, 4, 5], nets, space=space,
                      on_page=lambda page, done, total: progress(done, total))   # pages from 1; an exception stops the reading
notes = app.to_notes(out.reading)                     # notes.pmn: app.pmn_body(notes.notes)
sheet, info = app.to_frames(out.reading)              # the F1 frames sheet: app.frames_text(sheet)
```

`space` as a number and `on_page` were added in Phase 2 for the job of Phase 7 (a size computed at upload, and the progress page by page); they
change no reading. `read_pdf` keeps the state from one page to the next, so read the pages of one piece in one call.

Two process-wide settings: `models.load` sets the text detector for the whole process (`textboxes.use`), and without a text detector letters are
not checked (a warning says so once). `models.choose_device` wants 5 GB free on the GPU (`GPU_ROOM_GB`).

## 5.2 What the package uses from the app

After the copy, the package imports only these app modules (the copy script rewrites the research names; Phase 1 report, section 4.1):

| package module | from the app |
|---|---|
| `reading` | `sheet.sheet.f1` (`read`, `write` in bars mode, with the trill tags), `sheet.sheet.common.figure_quarters`, `sheet.sheet.data` (`Note`, `Sheet`) |
| `assembly` | `sheet.sheet.data` (`Bar`, `Note`, `Sheet`), `sheet.sheet.pitch.pitch_to_midi` |
| `app` | `sheet.sheet.data` (`Note`, `Sheet`, `collapse_clefs`), `sheet.sheet.f1.write` (frames mode), `sheet.sheet.figures.FIGURES`, `sheet.sheet.frames` (`MAX_BEAM`, `check`, `key_at`), `sheet.sheet.spelling` (`STEP_PC`, `WHITE`, `key_alter`, `spell`), `pmn.columns.encode_hands`, `pmn.notes.Notes` |

So a change of these names or of their meaning in the app breaks the reader: after any such change, run `tests/omr`.

## 5.3 What Phase 4 must give the app's F1

Until Phase 4, the research gave the reader its trill tags through its own older sheet package (`aitu_notation.sheet`). The copy script now writes
the app's sheet in its place, and refuses to copy the code into an app whose `Note` has no `trill_end` (`--allow-old-f1` overrides it).

- **Trill tags** (plan 02b, phase 5d): `Note.trill_end` and `Note.trill_acc`; `ORN_NAMES["shorttrill"] = "trs"`; in F1 the tags `trs`, the
  accidental suffixes `tr#`, `trb`, `trn`, `tr##`, `trbb` (and `trs#`, ...), and `~>` (bars view: a position in the note's bar or
  `<bar>:<position>`; frames view: `~>f<column>`). A draft of exactly this, tested, is `phase-4-draft/f1-trills.patch` (section 8.3).
- **Small print played in time**: a new mark on the note. The reader sets `print_small` on a reading's notes and on the frames notes of
  `to_frames` (a plain attribute today). If Phase 4 names the field `Note.print_small`, the F1 writer will write the mark for the notes the reader
  marks, with no change of the reader; then the golden `frames.f1` of the 2 pages that hold small print in time (`golden-28-beams-bars-small`,
  `golden-29-beams-frames-small`) gain the mark: an expected change, to write in the Phase 4 report and the golden files made again in the research.
- **Attributes outside the dataclass** that travel with the objects: on a reading's notes `print_small`, `at`, `trailing`; on the frames notes of
  `to_frames` `print_small`, `trill_acc`, `trill_end_frame`. They are set on the instances, so the app's `Note` must stay a plain dataclass (no
  `__slots__`).
- **frames.check** must accept the trill fields and the new mark (Phase 4, task 4.3).

## 5.4 Open points of the interface

These are not faults; they are choices for the phase named.

1. **The end of a wavy line in a frames sheet** (Phase 4 or 5). `to_frames` gives `trill_end_frame`, a column that is not rounded (the end must
   stay at the same musical place whatever the spacing, `app.trill_frames`), while F1 frames writes `~>f<column>` from `Note.trill_end`, a whole
   column. Today the frames text of a PDF piece holds no `~>`. Phase 4 chooses: the frames `Note.trill_end` as a whole column (then the research
   changes `to_frames` to set it, and copies again), or a float in F1. The golden pages hold no wavy line, so they do not decide it.
2. **Two voices and hollow heads** (Phase 5, before Phase 7 stores PDF pieces). With `voices=True` (the default), `to_frames` keeps two figures
   in one column of a hand and a blanca inside a beam group, which the app's `frames.check` rejects ("several figures", "broken by"); `to_frames`
   leaves those two messages out of `info["problems"]`. The app's engine draws such a sheet only after fixes 5 and 6 (section 7). Until then a PDF
   piece would be drawn wrong where two voices share a pentagrama; `to_frames(voices=False)` gives one chord per column instead.
3. **The reference duration** is negra = 500 ms (`app.QUARTER_MS`), the user's choice for every piece; `to_frames` and `to_notes` take
   `quarter_ms` if the app ever wants another value.

## 5.5 The networks

| role | file | bytes | SHA-256 (start) |
|---|---|---|---|
| symbols | `symnet-a4.pt` | 14 065 759 | `1dafcaeb...` |
| signs (the alterations the first one misses) | `symnet-a6.pt` | 14 065 759 | `ffbc9bfb...` |
| text detector (PP-OCRv6 small of PaddleOCR, from RapidOCR 3.10.0, Apache-2.0) | `ppocr-v6-det-small.onnx` | 9 929 594 | `090f04ab...` |

The full fingerprints are in `aitu_backend/omr/models.json`. They are not in git: `copy_code.py --models <folder>` places them, checked, in the
folder Phase 3 chooses (for example the host folder of `${AITU_CACHE_DIR}`, mounted at `/home/app` in the backend container). `models.load` checks
size and SHA-256 again before it loads them, and refuses any other file.

# 6. The tests

## 6.1 What goes (958 tests)

`copy_code.py --code` copies them into `aitu-backend/tests/omr/` with the imports rewritten:

- `tests/aitu_omr/`: the package tests (6), the golden test (31: 30 pages and a two-page PDF), `conftest.py` and the 30 golden pages
  (`golden/`, 1.3 MB);
- 30 files of reader tests (921 tests): `test_omr_alterations`, `assembly`, `chordhead`, `clefink`, `fig5`, `figura`, `figures`, `gracefalse`,
  `heads`, `inksign`, `keyrow`, `ledgerhead`, `lone_s`, `loop` (342), `octavas`, `order`, `pair`, `reading`, `sign_floor`, `sizes`, `small`,
  `small_run`, `smallnotes`, `staffs`, `symbols`, `text`, `tied`, `ties`, `trills`, `tuplet_line`. Most draw small pages in numpy.

They were chosen by running every reader test of the research with every import of `aitu_research` refused and no research data
(`experiments/02c-E02-port/survey_tests.py`). In five files a few tests needed the research; Phase 2 moved them, unchanged, into companion files
named `*_research.py` (section 6.2), so every file that goes holds only tests that run in the app.

**How to run them** (backend container, CPU):

```bash
docker exec -e CUDA_VISIBLE_DEVICES= -e NVIDIA_VISIBLE_DEVICES=void -e AITU_OMR_MODELS=/home/app/omr \
  -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -m pytest tests/omr
```

`AITU_OMR_MODELS` names the networks' folder as the container sees it. Without it the golden test (31) and the text-box tests (5) are skipped.
About 110 s with 4 torch threads; the golden pages take 100 s of it.

**The golden pages** are 30 pages of made-up music (`omr/synth/make.py` of the research), drawn by the research's two engines and by Verovio, 500 to
650 px high. For each page the test reads the image on the CPU and compares four files exactly: `<id>.reading.f1` (the reading's F1 bars text),
`<id>.reading.json` (its extras and the `print_small` list), `<id>.frames.f1` (the F1 frames text of `to_frames`) and `<id>.notes.pmn`. They cover
beams (19 pages), decoration notes (4), tuplets (2), octava lines (2), clef changes (2), key signature changes (2), ties (3), two voices in one hand
(3), trills (3, the `tr` sign only), small print in time (2), alterations (27). **A golden file changes only when the research report of that
change says why** (plan section 4.5): a difference in the app means the app's sheet changed under the reader.

## 6.2 What stays in the research, and why

| file | tests | why it stays | brought by |
|---|---|---|---|
| `test_omr_note_sides.py` | 9 | the drawing of the symbols beside a note (`omr.note_sides`, research engine) and pages of the gallery | Phase 5 (fixes 1, 2), against the app's engine |
| `test_omr_figura_research.py` | 6 | drawing patches (`drawing_rules`) and `omr.two_voices` | Phase 5 (fixes 5, 6) |
| `test_omr_fig5_research.py` | 3 | the small head drawn small (`drawing_rules`) | Phase 5 (fix 10) |
| `test_omr_reading_research.py` | 17 | the research's converters and metrics; the reminder natural sign (`printed_signs`, `reminder_naturals`); `syn2.f1` of an experiment | Phase 5 (fix 4: the 5 reminder tests) |
| `test_omr_trills_research.py` | 1 | the wavy line drawn (`drawing_rules`) | Phase 5 (fix 9) |
| `test_omr_staffs_research.py` | 4 | the research's synthetic sets (`omr.synth`) | no |
| `test_omr_pages.py` | 4 | the Chopin PDFs (copyright) and the research's copy of the app's sheet | no |
| `test_omr_synth.py` | 22 | the synthetic sets | no |
| `tests/aitu_omr/test_aitu_omr_research.py` | 2 | the research's own names of the package | no |
| `test_f1_trills.py` | 10 | the research's F1 with trills (`aitu_notation.sheet`) | Phase 4, once, as a test of the app's F1 (it is then the app's test, not copied again) |

The tests that Phase 5 brings test the research's patches of the engine; Phase 5 writes them again against the app's engine, with the same pages
and the same expected drawing.

# 7. The drawing fixes, with their research references

The research found ten things that the app's drawing must change to show what a sheet holds (plan section 4.3; plan 02 section 9, "Port to
aimpromptu"). For a PDF piece some of them already happen inside the reader's `to_frames`; the others are patches of the research's copy of the
engine, applied only while the research draws (`aitu_research.omr.app.drawing_rules`, a context manager that replaces functions of the engine).

| # | fix | where the research does it today | the code to read in the research | tests |
|---|---|---|---|---|
| 1 | the order of the symbols beside a note (sign, dot, head, decoration notes) | engine patch | `src/aitu_research/omr/note_sides.py` | `test_omr_note_sides.py` |
| 2 | a beam clears a clef inside its group | engine patch | `note_sides.py` | the same |
| 3 | the spelling rules of aimpromptu (instead of rule 4 of the app's `spelling.py`) | **in the package**, `to_frames` (`spell_note`, `sharp_columns`, `open_chords`, `spell_chord`, `chord_cost`, `apart_heights`); the app keeps the names through the `sp` tag | `src/aitu_omr/app.py` | spelling tests of `test_omr_reading.py` (they go) |
| 4 | the reminder natural sign after an altered note | engine patch | `src/aitu_research/omr/app.py`: `printed_signs`, `reminder_naturals` | `test_omr_reading_research.py` (5 tests) |
| 5 | two voices in one hand | engine patch, and `to_frames(voices=True)` keeps them | `src/aitu_research/omr/two_voices.py`, `drawing_rules`; for `engrave.frames._chords`, `layout._stems`, `_extents`, `frames.check` | `test_omr_figura_research.py`, the voice tests of `test_omr_figura.py` |
| 6 | a hollow head in a chord or on a beam | engine patch; `to_frames` gives the figure of the stem (`stem_figures`) | `hollow_heads` in `src/aitu_research/omr/app.py`; for `_chords`, `_draw_chord`, `check` | `test_omr_figura_research.py` |
| 7 | the time of decoration notes (`GRACE_MS` 60 ms; k notes share the gap before them) | **in the package**, `to_notes` and `to_frames` (`_ms_of`) | `src/aitu_omr/app.py` | `test_omr_heads.py` (goes) |
| 8 | the end of a tuplet; a plain note stays on its vertical line | **in the package** (`on_the_tuplet`) | `src/aitu_omr/app.py` | `test_omr_order.py`, `test_omr_tuplet_line.py` (go) |
| 9 | trills: the short trill, the accidental above the sign, the wavy line to its end | F1 in the research's `aitu_notation.sheet`; the column of the end in the package (`trill_frames`); the drawing is an engine patch (`trill_marks`, glyphs `ornamentShortTrill` and `wiggleTrill` added to `leipzig.json`) | `src/aitu_notation/sheet/f1.py`; `trill_marks`, `_trill_glyphs` in `src/aitu_research/omr/app.py` | `test_f1_trills.py` (Phase 4), `test_omr_trills_research.py` |
| 10 | small print played in time: heads at the size of a decoration note | the reader marks `print_small`; the drawing is an engine patch (`small_heads` and the stem side in `drawing_rules`) | `small_heads` in `src/aitu_research/omr/app.py` | `test_omr_fig5_research.py`, `test_omr_small.py` (goes) |

For fixes 3, 7 and 8 the question of Phase 5 is only whether the app's proposal for audio pieces needs them too (the user's answer 2: the fixes
are for every piece); a PDF piece has them already. Mazurkas p. 143 bar 113 is not a fix (Phase 1 report, section 4.8: the user's spelling rule).

# 8. The port kit

All in the research, `context/implementation-plans/02-reading-pdf-sheets/02c-port/`. Plain `python3`, no extra package.

## 8.1 `copy_code.py`

```bash
python3 /home/david/Documents/projects/music/poc-aitu-research/context/implementation-plans/02-reading-pdf-sheets/02c-port/copy_code.py \
  --app /home/david/Documents/projects/music/aimpromptu --code               # Phase 6
python3 .../02c-port/copy_code.py --app /home/david/Documents/projects/music/aimpromptu --models <host model folder>   # Phase 3
```

- `--code` writes `aitu-backend/src/aitu_backend/omr/` and `aitu-backend/tests/omr/` (each a fresh folder, replaced whole) and a `SOURCE` file in
  each: the research commit, its date, and the SHA-256 of every file as written. It refuses when the research files are not committed, when the
  app's `Note` has no `trill_end` (Phase 4 first), or when a file of an earlier copy was edited in the app (the reader is never changed there;
  `--force` overrides it). It rewrites `aitu_research.omr`, `aitu_omr` -> `aitu_backend.omr`; `aitu_app_sheet._backend` -> `aitu_backend`;
  `aitu_app_sheet` -> `aitu_backend.sheet`; `aitu_notation.sheet` -> `aitu_backend.sheet.sheet`, and refuses if an import of the research is left.
- `--models DIR` copies the three networks into `DIR`, each checked by size and SHA-256 before and after; a file already there and equal is left.
- `--dry-run` checks everything and writes nothing.

## 8.2 `copy-docs.sh` (run by the user, once)

It creates `context/implementations/07-pdf-sheet-reader/` in aimpromptu with `07-prompt.md`, `07-plan.md`, `07-checklist.md`, `07-context.md`,
`07-implementation-phase-1.md`, `07-implementation-phase-2.md`, `phase-4-draft/` and a `README.md`; a link to another copied document points to its
copy, and a link to a research file that is not copied becomes text with its research path (aimpromptu's `check-links.py` passes). It adds 07 to
`context/implementations/README.md`, puts at the top of the research's `07-plan.md` and `07-checklist.md` one line that points to the copies, and
commits those two research files alone. It commits nothing in aimpromptu.

## 8.3 `phase-4-draft/f1-trills.patch`

The trill tags of section 5.3 written into the app's `sheet/sheet/data.py`, `common.py` and `f1.py` (100 lines added): the same code as the research's
F1, in the app's style. Tested in Phase 2 on the scratch copy: with it, the 958 reader tests pass, and the backend suite gives the same result as
without it (Phase 2 report, section 4.4). It does not hold the mark of small print, the frames trill end of section 5.4, the `frames.check` part, the
tests or the documentation: Phase 4 does those, studies the draft, and may change it. Apply it from the aimpromptu root with
`git apply context/implementations/07-pdf-sheet-reader/phase-4-draft/f1-trills.patch`.

# 9. How a change travels after the port

- **A fault of the reader found in aimpromptu** (a wrong note on a user's PDF, a crash): write it in the phase report with the page and what the
  print shows. It is fixed and measured in the research (every check of plan 02b section 5.2), then `copy_code.py --code` copies the new version.
  The golden files change only when the research report says why.
- **A change of F1 or of the drawing** is made in aimpromptu, which owns them. Then the research copies the app's sheet package again
  (`experiments/02-E00-setup/copy_app_sheet.py --commit <sha> --force`) and runs its measures, so it always measures what the app draws; Phase 11
  does it once from the merged commit.
- `tests/omr` in aimpromptu is the check that the two sides still agree: run it after any change of the app's sheet.

# 10. Files of the research named here

- The package: `src/aitu_omr/` (its `README.md`); the research's drawing half: `src/aitu_research/omr/app.py`, `note_sides.py`, `two_voices.py`.
- The tests: `tests/aitu_omr/`, `tests/test_omr_*.py`, `tests/test_f1_trills.py`.
- The port kit: `context/implementation-plans/02-reading-pdf-sheets/02c-port/`.
- The measures: `reports/02b/final.md`, `experiments/02c-E01-package/`, `experiments/02c-E02-port/`.
- The networks: `data/derived/omr/` (not in git).
