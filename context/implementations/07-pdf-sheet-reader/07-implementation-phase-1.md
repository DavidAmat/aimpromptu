# 07 (research plan 02c), Phase 1: the package and one reader path (research)

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-implementation-phase-1.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. This is a copy for reference. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

Date: 2026-11-16. Audience: the agents of the next phases of plan 02c (technical). Status: **done**. Experiment folder:
`experiments/02c-E01-package/` (`README.md`, `log.md`).

# 1. Context

Plan 02c brings the PDF sheet reader of plans 02 and 02b into aimpromptu. Phase 1 had two goals (plan section 4.1). First, the run-time code of the
reader must live in one clean package, `src/aitu_omr/`, that imports nothing of the research, so that Phase 2 can copy it as it is. Second, the
package must have one entry point that gives exactly the readings that every measure of plans 02 and 02b read, because `omr/reader.py` was not that
path (`07-prompt.md`, section 2).

# 2. Summary

- `src/aitu_omr/` holds the reader: `pages`, `staff_space`, `staffs`, `symnet`, `textboxes`, `symbols`, `trills` (+ `trill_templates.npz`),
  `rhythm`, `assembly`, `reading`, `reader`, `app` (the conversion to `notes.pmn` and F1), `models` (+ `models.json`), `README.md`: 8 340
  lines of Python. It imports only `aitu_app_sheet` and `aitu_notation.sheet` of this repository, and reads no file of `data/` or `dataset/`.
- The research uses it: `aitu_research.omr.<module>` is the same module object for every moved module; `aitu_research.omr.app` is `aitu_omr.app`
  with the research's drawing patches added at import. Every experiment, measure and test runs unchanged.
- **The move changes no reading** (task 1.4): the 13 outputs of every check of plan 02b section 5.2 are equal field by field; the 169 real pages give
  identical readings before and after (61 824 notes); tests 1 650 passed and 1 known failure (P038), before and after.
- **The one path gives the measured readings** (task 1.5): with the networks run again on the GPU, 169 of 169 pages identical (48 dev, 32 test, 33
  held-out, 3 of the error set, 53 other real pages).
- **The staff size** (decision of plan section 7, by the agent): `read_pdf` draws every page with one size for the whole PDF (`pages.pdf_space`),
  which reproduces the stored page images of the measures exactly (169 of 169 pages, 17 of 17 PDFs). The two options of the plan (each page's own
  size, the median of the pages read) lose notes, so they stay as options only.
- **The beam ink and the line images** (the other choice of section 4.1): no difference. The old `reader.py` form gives identical readings on 169 of
  169 pages; the package takes the measured form.
- **Speed**: GPU 1.51 s per page (1.49 s at the end of plan 02b); CPU: section 4.6.
- **Golden pages**: 30 made-up pages in `tests/aitu_omr/golden/`, every case of plan 02 section 6.4 plus trills and small print in time.
- **Mazurkas p. 143 bar 113**: not a drawing fault (section 4.8); it does not enter the table of plan section 4.3.

# 3. Methods

## 3.1 The baseline and the comparison of the move

`experiments/02c-E01-package/regress.sh <tag> <src>` is `02b-E06-final/regress.sh` with its own names (`c1-<tag>`) and output folder. It ran on a
snapshot of `47320b9` (`out/base/src`) and on a snapshot of the moved code (`out/moved/src`), with `PYTHONPATH` set to the snapshot, as plan 02b's
`fix_sync.sh` copies do. `compare_regress.py base moved` pairs every output file and compares the JSON values, apart from run times and run names; a
list that differs only in order is reported apart. `onepath.py measured` dumped the 169 pages through the measured path
(`02-E08-notes/score_dev.read`) with each snapshot, and `onepath.py compare` compared the dumps.

A page dump holds what the app gets: the reading's F1 bars text and its extras (ties, beam levels, meta; not the boxes), one row per note with
time, staff, key, figure, dots, tuplet, beam, decoration, octava, ornaments, `trill_end`, `trill_acc`, `print_small`; the F1 frames text
(`app.to_frames`, `app.frames_text`); and the `notes.pmn` body (`app.to_notes`, `app.pmn_body`).

## 3.2 The one path against the measured path

The measured path (`score_dev.read` and every tool of plan 02b) read each page from its page cache: the staff lines and the network maps computed once,
on 2026-11-09 for the 136 real pages (two networks run apart and joined by `mix_cache.py`) and on 2026-11-16 for the 33 held-out pages (the network
pair in one pass); the images without lines kept as black and white (`common.save_page`); then `symbols.read_symbols` and `assembly.read_page` with
`symbols.beam_ink`, ties on, and no state from the page before.

`aitu_omr.reader` does the same in one process: `detect` (staff lines on the grey page, the pair of networks, then the two images without lines made
black and white at 128), `read_maps` (symbols and notes as above), `read_image` (both), `read_pdf` (drawing at 20 px per staff space, then
`read_image` page after page, the state going on from the page before).

GPU work (kb-compute claim from 16:12 to 16:31 UTC, the user's choice): `onepath.py maps --device cuda` ran `detect` on the 169 pages at three staff
sizes and saved page caches (`out/maps-gpu-book`, `-own`, `-upload`), with the GPU memory of each page; then `speed.py --device cuda` on its 29 pages
(the other jobs paused for that minute). The caches were then read on the CPU (`onepath.py cached`) and compared with the measured dumps.

## 3.3 The two choices of plan section 4.1

- **Line images and beam ink.** `onepath.py old` read the GPU maps in the form of the old `reader.py`: staff lines found again on the grey page and
  kept grey, and `sym.beam_mask` given to `assembly.read_page`.
- **Staff size.** Three sizes: `book` (the stored images, one size per book from `inventory/pdfs.csv`, as every measure), `own` (each page drawn from
  its PDF with its own size, `pages.staff_space`), `upload` (the median of the own sizes of pages p-2 to p+2 of the same PDF, as `read_pdf` would draw
  an upload of five pages). `scores.py` scored the dev, test and held-out passages for each, as `score_test.py` scores the box cut, with each note's
  position scaled back to the stored image (the boxes of the passages are in its pixels).
- Then `pages.pdf_space` (the rule of the book size) on the 17 PDFs (`pdfspace.py`), and the 169 pages drawn with it against the stored images
  (`samepixels.py`).

## 3.4 The CPU

`onepath.py maps --device cpu` (2 workers, 3 torch threads each, through the heat guard) on the 169 stored images, read on the CPU and compared
with the measured dumps (which came from GPU maps). `speed.py --device cpu --threads 8 / 4 / 1` on the first pages of its list.

# 4. Results

## 4.1 The package (tasks 1.2, 1.3, 1.6)

| module | from | lines |
|---|---|---|
| `staffs`, `symnet`, `symbols`, `textboxes`, `trills`, `assembly`, `rhythm`, `reading`, `pages` | `src/aitu_research/omr/` (moved, imports rewritten) | 7 211 |
| `staff_space` | `quick_staff_space` and its six helpers from `scans/systems.py`, which imports them back | 108 |
| `app` | the conversion half of `omr/app.py` (spelling, `to_notes`, `pmn_body`, `to_frames`, `frames_text`, `frames_reading`) | 760 |
| `reader` | new: the one path | 162 |
| `models`, `models.json` | new: sizes and SHA-256 of the three networks (equal to the frozen hashes of plan 02b's final measure), `check`, `load`, `choose_device` | 85 |

What stays in the research: `omr/metrics.py`, `convert.py`, `mei.py`, `synth/`, `note_sides.py`, `two_voices.py`, and the drawing half of `omr/app.py`
(`printed_signs`, `reminder_naturals`, `hollow_heads`, `small_heads`, `trill_marks`, `drawing_rules`, `draw_frames`, `frames_svg`, the trill glyphs).

Rules that hold (and are tested in `tests/aitu_omr/test_aitu_omr_package.py`): the package imports no research module (a fresh process imports all
13 modules and sees only `aitu_omr`, `aitu_app_sheet`, `aitu_notation`); it has no text detector until the caller names one
(`textboxes.MODEL` is `None`; `textboxes.use(path)`, `models.load`, or `OMR_TEXT_MODEL`); the research names are the package modules; the package's
`app.py` holds no drawing patch; `models.check` refuses a missing file, another size or another SHA-256.

Device choice (`models.choose_device`): `cuda` when torch sees a GPU with `GPU_ROOM_GB` = 5 GB free, else `cpu`. The 5 GB come from the GPU
measure (section 4.5): 4.25 GB held at most, plus the CUDA context.

**The names the package uses from the two sheet packages** (task 1.3). The copy script of Phase 2 rewrites both to `aitu_backend` (`aitu_app_sheet.X`
is aimpromptu's `aitu_backend.sheet.X`; `aitu_app_sheet._backend.pmn.Y` is `aitu_backend.pmn.Y`).

| module | from `aitu_app_sheet` (the app has them today) | from `aitu_notation.sheet` (until Phase 4) |
|---|---|---|
| `reading` | `sheet.common.figure_quarters` | `f1.read`, `f1.write` (bars mode, with the trill tags `trs`, `tr#`..., `~>`); `data.Note`, `data.Sheet` |
| `assembly` | `sheet.pitch.pitch_to_midi` | `data.Bar`, `data.Note`, `data.Sheet` |
| `app` | `sheet.data` (`Note`, `Sheet`, `collapse_clefs`), `sheet.f1.write` (frames mode), `sheet.figures.FIGURES`, `sheet.frames` (`MAX_BEAM`, `check`, `key_at`), `sheet.spelling` (`STEP_PC`, `WHITE`, `key_alter`, `spell`), `_backend.pmn.columns.encode_hands`, `_backend.pmn.notes.Notes` | `data.Note`, `data.Sheet` (the types of a reading; `frames_reading` builds them) |

What Phase 4 must give the app's sheet so that `aitu_notation.sheet` can go: `Note.trill_end` and `Note.trill_acc` (fields), the F1 bars tags `trs`,
the accidental suffixes (`tr#`, `trb`, `trn`, `trs#`, ...), `~>` (bars and frames), and the mark of small print in time. Two more attributes are
set on notes outside the dataclass and travel with the objects only: on a reading's notes `print_small`, `at`, `trailing`; on the frames notes of
`to_frames` `print_small`, `trill_acc`, `trill_end_frame` (and `ornaments` with `trill` / `shorttrill`). The reading model and the frames model must
both accept them (today they are plain attributes set on the dataclass instances).

## 4.2 The move changes no reading (tasks 1.1, 1.4)

| check | before (`47320b9`) | after |
|---|---|---|
| tests (`tests/` and `src/aitu_notation/tests`) | 1 650 passed, 1 failed (P038 manifest) | the same |
| the 13 outputs of `regress.sh` (dev and error passages, test passages, heads, figures, alterations, ties, order, notes of the real pages, print order, the app's bars, page sweep, synthetic `dev9` / `test7` / `regression`, 15 print sizes) | `c1-base` | `c1-moved`: equal; one list of the figures measure in another order (the unordered list noted in plan 02b) |
| 169 real pages, what the app gets | 61 824 notes | identical on 169 of 169 pages |

One fault of the move was found and fixed: the first form of the research `omr.app` was a separate module with every name copied, and
`test_gallery_truth` replaces `app.open_chords` and `app.apart_heights` to see what they rename, which then did not reach `to_frames`. The research
`omr.app` is now the package module itself.

## 4.3 The one path gives the measured readings (task 1.5)

| comparison with the measured path | dev | test | held-out | error set | other real pages | total |
|---|---|---|---|---|---|---|
| the one path, networks again on the GPU, stored images | 48 of 48 | 32 of 32 | 33 of 33 | 3 of 3 | 53 of 53 | **169 of 169 identical** |
| the old `reader.py` form (grey images, `sym.beam_mask`) on the same maps | 48 | 32 | 33 | 3 | 53 | 169 of 169 identical |

The first line also shows that the network pair in one pass (`symnet.detect` with a `Pair`) gives the same readings as the two networks run apart
and joined by `mix_cache.py`, and that the GPU gives the same maps on a second run.

Why the old form is no different: `assembly.read_page` adds `sym.extra_beams` to the beam mask it receives, and `sym.beam_mask` is
`beam_ink | extra_beams`, so both forms end with the same mask; and every use of the grey images after the networks thresholds them at 128. The
package keeps the measured form, which needs no such reasoning.

## 4.4 The staff size (decision of plan section 7)

The stored page images were drawn with one staff size per book: `inventory/pdfs.csv`, the median over every page of the PDF of each page's own size
rounded to 0.1 px. A page's own size differs from its book's by 0.5 % (median of 1 338 pages with staves), 2.5 % (90th percentile); 50 pages by more
than 5 %, nearly all title and preface pages.

The scores of the passages (notes found of the notes of the truths; the box cut of `score_test.py`):

| staff size | dev (1 214) | test (789) | held-out (975) | time between onsets right, test / held-out |
|---|---|---|---|---|
| book (the measures) | 1 210 (got 1 214) | 778 (789) | 958 (976) | 93.9 % / 96.2 % |
| each page's own | 1 199 (1 216) | 778 (790) | 955 (977) | 93.6 % / 96.8 % |
| median of a 5-page upload | 1 210 (1 216) | 778 (790) | 955 (977) | 93.0 % / 96.8 % |

Both options of the plan lose notes (own: 11 on dev, 3 on held-out) or invent some (upload: 2 on dev, 1 on test), and change the readings of 143 of
169 pages. `pages.pdf_space`, the rule of the book size applied to the uploaded PDF, gives the book size for 17 of 17 PDFs, and the 169 pages drawn
with it are identical to the stored images, pixel for pixel. With the result of section 4.3, `read_pdf(space="pdf")` gives exactly the measured
readings, so it is the default; `"upload"` and `"page"` stay as options. No choice loses notes against the measures, so the user is not asked (plan
section 7).

The cost: `pdf_space` looks at every page of the PDF once (0.2 to 0.4 s per page: 4 s for 12 pages, 43 s for 132). **For Phase 7**: compute it once
per uploaded PDF, in the upload step or at the start of the job (where the page pictures are made), not once per page read.

## 4.5 GPU speed and memory (task 1.7)

`speed.py --device cuda`, the 29 pages of plan 02b, the new `read_image`: 1.51 s per page (lines 0.38, network 0.28, symbols 0.67, notes 0.18;
the slowest page 1.83 s), against 1.49 s at the end of plan 02b. The networks' peak per page: 2.95 GB allocated, 4.25 GB held by torch's
allocator, on pages up to 10 megapixels (507 page runs). During the run another process of the machine held 11.1 GB of the GPU (`/opt/venv/bin/python`,
probably aimpromptu's backend) and ComfyUI 0.4 GB: Phase 6 must measure the reader next to the transcription model (plan section 9).

## 4.6 CPU speed and CPU against GPU readings (task 1.7)

**CPU against GPU.** The networks ran on the CPU (full precision; the GPU runs in half precision) on the stored images, 2 workers of 3 threads. The
run was stopped at 106 of the 169 pages by the user's choice (a sample is enough; the heat guard made it about 1.4 pages per minute): 37 dev, 25
test, 3 error-set and 41 other real pages, no held-out page.

| result | pages |
|---|---|
| identical to the GPU reading (40 274 notes) | 104 of 106 |
| Piano concerto 1 p. 40: two beam groups numbered 82 and 83 in the other order; the F1 bars text, the frames text and `notes.pmn` identical | 1 |
| Nocturnes p. 29: one small note of a run of 39 is F##5 on the GPU and F#5 on the CPU; the print has F5 with a natural sign squeezed against the head, so both are wrong (the kind of P058, a small sign that touches its head); outside the dev passage P035 | 1 |

So one note of 40 274 changes what the app gets. The golden pages are made on the CPU (section 4.7), as plan section 4.1 asks.

**CPU time** (`speed.py --device cpu`, the first pages of its list, the first page warming up; the heat guard pins the job to the efficient cores
16 to 31 and paused it 52 times, so these are upper bounds):

| torch threads | pages timed | s per page | of which the networks |
|---|---|---|---|
| 8 | 3 | 36.9 (40.9 at most) | 34.1 |
| 4 | 3 | 48.5 (49.3 at most) | 45.7 |
| 1 | 1 (mazurkas p. 107, section 3 of `log.md`) | 128 | 126 |

Lines, symbols and notes take about 3 s on the CPU against 1.2 s on the GPU machine's runs; the networks are the whole difference (0.28 s on the GPU).
A page read on the CPU therefore costs about 40 s with 8 threads: a piece of 5 pages about 3 to 4 minutes. This is the input of the decision of
Phase 6 (plan section 7). The pages of the golden test are much smaller (0.3 to 1.3 megapixels against 9): 2 to 6 s each with 4 threads.

## 4.6b The state from the page before

`read_pdf` passes the state (clefs, key signature, bar length, the last chord of each hand) from a page to the next; the measures read each page
alone. `state.py` read the second page of the 18 pairs of consecutive pages among the 169, with the state of the first (its counters of time, bar
and beam set back to the start, because they only move every note) and alone. 17 of 18 pages read the same. On Nocturnes p. 80 the first C5 of the
right hand leaves the notes: p. 79 ends on a blanca C5 whose tie leaves the page, and p. 80 begins with the end of that tie (seen on the print). So
the reading with the state is the right one there.

## 4.7 The golden pages (task 1.8)

`tests/aitu_omr/golden/`: 30 pages of made-up music from `omr/synth/make.py` (no kern passage), drawn by the three renderers of the research
(`bars` and `frames`, the research's engines; Verovio), 500 to 650 px high and 650 to 2 200 px wide, 1.3 MB in all. Each page has
`<id>.png`, `<id>.reading.f1` and `.reading.json` (the reading, with a `print_small` list), `<id>.frames.f1` and `<id>.notes.pmn`, made on the CPU;
`samples.json` holds the samples to draw them again (`golden.py build`).

| case of plan 02 section 6.4 | pages that hold it in their reading |
|---|---|
| beams | 19 |
| decoration notes | 4 |
| tuplets | 2 |
| octava lines | 2 |
| clef changes | 2 |
| key signature changes | 2 |
| ties | 3 |
| two voices in one hand | 3 |
| trills (`tr` read) | 3 |
| small print in time (`print_small`) | 2 |
| alterations | 27 |

The generator has no kind for trills, key changes in every draw, or small print, so `golden.py build` draws such pages until their CPU reading holds
the case (at most 15 tries: 2 to 4 were needed). `tests/aitu_omr/test_aitu_omr_golden.py` reads every page on the CPU and compares the four files
exactly; it runs only when `AITU_OMR_MODELS` names the networks' folder. It passed twice (the CPU readings are repeatable). It also reads a
two-page PDF made of golden pages through `read_pdf`. With 4 threads the 31 tests take about 100 s.

## 4.8 Mazurkas p. 143, bar 113 (task 1.9)

Bar 113 is system 2, bar 3 of the page. At onset 40.5 negras the reading holds G#4 twice (a negra and a corchea of two voices), as printed. The F1 of
`to_frames` writes Ab4 with the `sp` tag. The cause is the user's spelling rule of 2026-11-04 (`app.sharp_columns`): with no key signature a Sol#/Lab
is Sol# only in a chord like Mi Sol# Si, and everything else is Lab. Here it is a single corchea with no Mi or Si in its column (the chord D4 G#4 B4
one negra before is spelled G#4). So the app draws what the research's rule writes, and the candidate is no drawing fault: it does not enter the table
of plan section 4.3. Fix 3 (the spelling rules) brings the same name into the app.

# 5. Changes of the plan

- `read_pdf` takes one staff size for the whole PDF (`space="pdf"`), not the median of the chosen pages: plan section 4.1 offered the two other forms;
  both lose notes (section 4.4).
- The package has `pages.pdf_space`, `staff_space.py`, `models.py`, `reader.detect` and `reader.read_maps` beside `read_pdf` and `read_image`.
- Golden pages: 30 (the plan said 20 to 30), with the expected reading in four files.
- The device choice wants 5 GB of free GPU memory.
- For Phase 2: the package's tests are `tests/aitu_omr/` (they need no research data; the golden test needs the networks).

# 6. Notes for the next phases

- **Phase 2 (copy script).** Rewrite `aitu_app_sheet._backend.pmn` -> `aitu_backend.pmn`, `aitu_app_sheet.` -> `aitu_backend.sheet.`, and (until
  Phase 4 brings the trill tags) `aitu_notation.sheet` -> a choice for Phase 2: the app's sheet has no trill fields today, so the copied package needs
  either `aitu_notation.sheet` copied along (not in the plan) or Phase 4 done before the package runs in the app (the plan's order, Phase 4 before
  Phase 6). The copy into a scratch aimpromptu of Phase 2 must show which.
- The golden test needs `AITU_OMR_MODELS`; in the app the copy script can place the networks and set it for the tests.
- `models.load` sets the text detector for the whole process (`textboxes.use`); a second `load` with another folder changes it.
- `pdf_space` once per PDF (section 4.4).
- The research's `omr.app` adds its drawing patches to `aitu_omr.app` when it is imported: in the research, `aitu_omr.app.drawing_rules` exists
  after `import aitu_research.omr.app`. The copied file in the app has none.

# 7. Limits

- The proof of section 4.3 is on 169 pages of 17 Chopin PDFs, all scans of one kind of edition; a PDF made by notation software (vector, no
  embedded image) was never read: `pages._native_zoom` draws it as if scanned at 300 dpi. Phase 9 reads the user's own PDFs.
- The state from the page before was compared on 18 pairs of consecutive pages only (section 4.6b).
- CPU against GPU on 106 of the 169 pages (no held-out page); the CPU times on 3 pages per thread count, with heat pauses.

# 8. Files

- `src/aitu_omr/` (the package and its `README.md`), `src/aitu_research/omr/` (shims, `__init__.py`, the drawing half of `app.py`),
  `src/aitu_research/scans/systems.py` (imports from `aitu_omr.staff_space`), `pyproject.toml` (the wheel packages).
- `tests/aitu_omr/` (package tests, golden test, `golden/`).
- `experiments/02c-E01-package/` (tools, `README.md`, `log.md`; outputs in `out/`, ignored by git).
- `experiments/02-E08-notes/speed.py` (the one path; `--name`, `--threads`).
