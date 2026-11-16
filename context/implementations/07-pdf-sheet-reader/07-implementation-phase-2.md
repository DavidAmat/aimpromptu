# 07 (research plan 02c), Phase 2: the port kit (research)

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-implementation-phase-2.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. This is a copy for reference. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

Date: 2026-11-16. Audience: the agents of the next phases of plan 02c (technical). Status: **done**. Experiment folder:
`experiments/02c-E02-port/` (`README.md`, `log.md`).

# 1. Context

Phase 1 gathered the reader into one package, `src/aitu_omr/`, and proved that its one entry point gives the measured readings. Phase 2 had to make
the tools that bring it into aimpromptu (plan section 8): a script that copies the code, its tests and its networks; a script that copies the
documents of the plan; and `07-context.md`, the one document the agents in aimpromptu read about the reader. Both scripts had to run once into a
scratch copy of aimpromptu, where the package must import and its tests must pass on the CPU (task 2.4).

Phase 1 left one question for this phase (its report, section 6): the package used the research's older sheet package `aitu_notation.sheet` for
the trill tags, which the app's sheet does not have yet. Either that package travels with the reader, or Phase 4 brings the trill tags to the app
before the reader runs there.

# 2. Summary

- **`02c-port/copy_code.py`**: `--code` copies the package into `aitu-backend/src/aitu_backend/omr/` and 958 tests into
  `aitu-backend/tests/omr/`, with the imports rewritten and a `SOURCE` file (research commit, SHA-256 of every file); `--models DIR` copies the three
  networks, checked by size and SHA-256. It refuses uncommitted research files, an app with no trill tags, and an earlier copy edited by hand.
- **`02c-port/copy-docs.sh`** (`copy_docs.py`): the documents into `context/implementations/07-pdf-sheet-reader/` with new names, links rewritten,
  a `README.md`, the line in `context/implementations/README.md`, and the pointer line in this plan, committed in the research.
- **`07-context.md`**: what the reader does, its numbers and limits, the package's interface with the app's sheet, the tests that go and stay,
  the ten drawing fixes with their research references, the kit, how a change travels.
- **The tests that go**: 958 (921 reader tests in 30 files, 37 package and golden tests). Every reader test was run with the research hidden
  (section 4.1); in five files the 31 tests that need the research moved, unchanged, into companion files `*_research.py`, which stay.
- **The trill tags**: the package keeps the app's sheet only (`aitu_notation.sheet` -> `aitu_backend.sheet.sheet`), and the copy waits for Phase 4.
  A draft of Phase 4's trill change, `02c-port/phase-4-draft/f1-trills.patch` (100 lines on three files), was tested on the scratch copy.
- **The scratch run** (aimpromptu `5753878` with the draft, the backend image, the CPU): **958 of 958 reader tests pass**, the 30 golden pages
  included, with the image's older numpy, scipy, torch and pillow. The backend suite gives the same result with and without the draft
  (section 4.4). The documents script ran too, and aimpromptu's link check passes (section 4.5).
- **Two options of `read_pdf`** for the job of Phase 7, which change no reading: `space` may be a staff size computed once at upload, and
  `on_page(page, done, total)` gives the progress.

# 3. Methods

## 3.1 Which tests go

`experiments/02c-E02-port/survey_tests.py build` copied `tests/test_omr_*.py` and `tests/test_f1_trills.py` into `out/survey/tests` with
`aitu_research.omr` written as `aitu_omr`, beside copies of `aitu_omr`, `aitu_app_sheet` and `aitu_notation`, and a `conftest.py` that refuses
every import of `aitu_research`. That folder has no `data/` or `dataset/`. pytest wrote one row per test (`junit.xml`); `table` grouped them. For the
five files that failed when imported, the research imports were made lazy in the survey copy only, to see each test on its own.

`split_tests.py` then moved each test that needed the research, with the helpers and constants that only the moved tests use, into
`tests/<file>_research.py`; the companion imports the shared helpers from the first file. Unused imports were removed (`ruff --select F401`).

## 3.2 The scratch copy of aimpromptu

`git archive 5753878` (the last commit of `feat/06-copy-this-style`; `master` has the same `sheet/sheet` and `pmn` code) into the scratchpad, as a
new git repository, so that every change shows as a diff. The draft of Phase 4 was written there and committed; `copy_code.py --code --dirty
--models <scratch>/omr-models` copied the package, the tests and the networks.

The tests ran in throwaway containers of `aimpromptu-backend:dev` (`docker run --rm`, `--cpuset-cpus 16-31`, no GPU, 4 torch threads), with
the scratch mounted at `/work/aimpromptu`, the networks at `/models`, `AITU_OMR_MODELS=/models`, and opencv-python-headless 5.0.0.93 and pymupdf
1.28.2 installed by `uv pip install --target /tmp/extra` inside the container (`scratchpad/run-app-tests.sh`). The running backend of aimpromptu
was not touched. A second copy of `5753878`, without the draft and without the reader, gave the baseline of the backend suite.

# 4. Results

## 4.1 The tests (task 2.3)

| result of the survey (research hidden, no research data) | files | tests |
|---|---|---|
| every test passes | 24 | 707 |
| passes, but some tests need the research | 5 (`staffs` 4 of 25, `trills` 1 of 18, `figura` 6 of 108, `fig5` 3 of 41, `reading` 17 of 46) | 31 need it |
| reads the Chopin PDFs at their absolute path (copyright: stays) | `test_omr_pages` | 4 |
| research code only (`omr.synth`, `omr.note_sides`) | `test_omr_synth`, `test_omr_note_sides` | 31 |
| needs the text detector (runs in the app with `AITU_OMR_MODELS`) | `test_omr_text` | 5 of 7 |
| the research's F1 (Phase 4 brings it once, as the app's test) | `test_f1_trills` | 10 |

The 31 tests that need the research use `omr.synth` (4), the drawing patches `drawing_rules`, `printed_signs`, `reminder_naturals` (13),
`omr.two_voices` (2), and in `test_omr_reading` the converters, the metrics or `syn2.f1` of `02-E01` (12). They moved into `test_omr_staffs_research.py`,
`test_omr_trills_research.py`, `test_omr_figura_research.py`, `test_omr_fig5_research.py` and `test_omr_reading_research.py`; with them 12 helpers
that only they use. The five pairs give 238 passed before and after the move. In the package's own tests, the two that import `aitu_research`
moved into `tests/aitu_omr/test_aitu_omr_research.py`; the test of the text detector now gives its child process its own import path, and the test
of the drawing patches finds `app.py` through the module (an `__import__("aitu_omr")` would give `aitu_backend` after the rename).
`tests/aitu_omr/conftest.py` (new) names the text detector of `AITU_OMR_MODELS`, so the text-box tests run in the app.

The rule of the copy is then: `tests/aitu_omr/` except `*_research.py`, plus the 30 files of `copy_code.TESTS`.

## 4.2 The copy script (task 2.1)

The dry run without `--dirty` refused the uncommitted test files, as it should. From the commit, a second copy over the first worked; after a line was added by hand to the copied `rhythm.py`, the next copy refused (`edited or missing ['rhythm.py']`); into the untouched aimpromptu (no trill tags) it refused with the message of Phase 4. The copy wrote 17 package files and 184 test files (the 151 golden
files included). After the rewrite no import names the research; one docstring line does (`staff_space.py` says where its functions came from).
The three networks were copied and their SHA-256 checked. `SOURCE` holds the commit (`(with uncommitted changes)` for this scratch run), its date,
the time of the copy, and the SHA-256 of every file as written.

## 4.3 The reader in the app's image (task 2.4)

| run | tests | result |
|---|---|---|
| `tests/omr` in the scratch, CPU, 4 threads | 958 | **958 passed**, none skipped, 106 s (the 31 golden tests 99 s) |
| the same, copied again from the commit `aa671a9` (with the `read_pdf` options of section 4.6) | 958 | **958 passed**, 109 s |

The app's image has older libraries than the research (numpy 2.4.5 against 2.5.4, scipy 1.17.1 against 1.18.1, torch 2.13.0 against 2.14.1, pillow
12.3.0 against 13.0.0). The golden pages read exactly as stored with them: the readings, F1 frames text and `notes.pmn` of all 30 pages.

## 4.4 The draft of Phase 4 and the backend suite

The question of Phase 1 (section 1) was settled by the plan's own order: Phase 4 comes before Phase 6. Copying `aitu_notation.sheet` along would put
a second, older sheet package in the app (it has none of the app's lyrics, titles, user clefs or marks), which the plan does not want. So the copy
script writes `aitu_backend.sheet.sheet` for it and refuses an app whose `Note` has no `trill_end`.

To test the chain now, the trill change was written into the scratch's `sheet/sheet/` (`data.py` +6 lines, `common.py` +1, `f1.py` +93 -8): the
research's code, in the app's layout. It applies cleanly on the real aimpromptu tree (`git apply --check`, nothing written).

The whole backend suite (without `tests/omr`) on the two copies, same container, same CPU:

| copy | tests | passed | skipped | failed |
|---|---|---|---|---|
| aimpromptu `5753878`, untouched | 1 393 | 1 381 | 11 | 1 |
| the same with the draft of Phase 4 | 1 393 | 1 381 | 11 | 1 |

The two runs agree test by test (the same 1 393 test ids, no test with another result). The failure is
`test_sheet_levels_app.py::test_a_level_runs_on_the_setting_and_the_estimate_follows_the_benchmark`, which needs `OPENAI_API_KEY`: the throwaway
container has none (the key was not copied; the real backend container has it). So the draft changes nothing for the app's existing sheets, its
golden files included.

## 4.5 The documents script (task 2.2)

`copy-docs.sh --app <scratch> --no-research-change` wrote `context/implementations/07-pdf-sheet-reader/` (six documents, `phase-4-draft/`,
`README.md`) and the section of 07 in `context/implementations/README.md`. The titles read `# 07 (research plan 02c): ...`; links between the copies
point to the copies; a link to a research file that is not copied became text with its research path, for example
`` `context/implementation-plans/02-reading-pdf-sheets/02-plan.md` (research) ``. aimpromptu's `scripts/docs/check-links.py` finds no broken link
in the 07 folder. It finds 5 elsewhere in the scratch (`01-mvp` and `documentation/deprecated`), which point to an ignored `examples` folder and to
the sibling repository `vexflow-v2`, which `git archive` does not hold; on the real aimpromptu the check gives 0. The step that changes the research
(the pointer line and its commit) was not run: the user runs it with the real copy.

## 4.6 Two options of `read_pdf`

The job of Phase 7 reads the pages in the background with "the progress on the page" (plan section 4.4), and Phase 1 asked to compute the staff size
once per uploaded PDF (`pages.pdf_space` looks at every page: 43 s for 132 pages). `read_pdf` did neither: it computed the size on every call and
returned only at the end. Without a change, the app would have had to copy the loop of `read_pdf`, which is reader logic. `read_pdf` now takes
`space` as a number (a size computed before) and `on_page(page, done, total)`, called after each page; an exception it raises stops the reading
(a Stop button). The default path is unchanged. The golden PDF test checks both (the progress calls, the same F1 frames for page 2 with the size
given again, and a refusal of a size of 0).

## 4.7 The research suite after the phase

With `AITU_OMR_MODELS=data/derived/omr` (so the 31 golden tests run), on the CPU: **1 689 passed, 1 failed, nothing skipped**. The failure is the
known one (`test_gallery_truth[P038]`, a note count from before the user's truth change of 2026-11-13). Phase 1 ended with 1 650 passed, the same
failure, and the golden tests skipped; the 1 690 tests are the same tests, five files of them now split in two.

# 5. Changes of the plan

- The code script is `copy_code.py` (Python, both parts in one script: `--code`, `--models`); `copy-docs.sh` calls `copy_docs.py`.
- The tests that go are chosen by file: five research test files were split into a file that goes and a `*_research.py` companion that stays.
- The package uses only the app's sheet after the copy; the copy of the code needs Phase 4's trill tags first. The draft of Phase 4 is in
  `02c-port/phase-4-draft/` and is copied with the documents.
- `copy-docs.sh` also adds the pointer line to `07-plan.md` and `07-checklist.md` and commits these two files in the research.
- `read_pdf` takes `space` as a number and `on_page` (section 4.6).
- Phase 3 pins `opencv-python-headless==5.0.0.93` and `pymupdf==1.28.2`.

# 6. Notes for the next phases

- **Phase 3.** The networks: `copy_code.py --app <aimpromptu> --models <host folder>`, a folder inside the mount of `${AITU_CACHE_DIR}` (for example
  `/mnt/ssd2/aimpromptu/home/omr`, seen as `/home/app/omr`). The tests need `AITU_OMR_MODELS` set to the folder as the container sees it. The image
  has no `pip`; `uv` is at `/usr/local/bin/uv`.
- **Phase 4.** Start from `phase-4-draft/` (`07-context.md` section 8.3). Decide the frames trill end (`07-context.md` section 5.4, point 1). If
  the mark of small print is the field `Note.print_small`, the golden `frames.f1` of `golden-28-beams-bars-small` and `golden-29-beams-frames-small`
  will gain it: the research must make those two files again (`experiments/02c-E01-package/golden.py`).
- **Phase 5.** The tests to bring are the `*_research.py` files named in `07-context.md` section 6.2, written against the app's engine.
  `to_frames(voices=True)` keeps two voices and hollow heads that the app's `frames.check` rejects (`07-context.md` section 5.4, point 2): fixes 5
  and 6 come before Phase 7 stores PDF pieces, or Phase 7 uses `voices=False` until then.
- **Phase 6.** `copy_code.py --app <aimpromptu> --code` from a research commit; then `tests/omr` on the CPU with `AITU_OMR_MODELS`. The test
  harness of this phase is `scratchpad/run-app-tests.sh` in section 3.2: the same command without the temporary install, once Phase 3 has the two
  libraries in the image.
- **Phase 7.** `pages.pdf_space` once at upload; `read_pdf(..., space=..., on_page=...)` in the job, all pages of the piece in one call (the state
  goes from page to page).
- The backend tests that need `OPENAI_API_KEY` fail in a container without it (section 4.4); the real container has the key.

# 7. Limits

- The scratch run used the CPU only; the GPU path in the container is measured in Phase 6.
- The draft of Phase 4 was tested by the reader's tests and the backend suite, not by a drawing: the drawing of trills is Phase 5.
- The golden pages hold the trill sign `tr` only, no wavy line end and no accidental above a sign: the `~>` and `tr#` paths of the app's F1 are
  tested only by `test_f1_trills.py`, which Phase 4 brings.

# 8. Files

- `context/implementation-plans/02-reading-pdf-sheets/02c-port/`: `README.md`, `copy_code.py`, `copy_docs.py`, `copy-docs.sh`,
  `phase-4-draft/README.md`, `phase-4-draft/f1-trills.patch`.
- `context/implementation-plans/02-reading-pdf-sheets/02c-context.md`.
- `src/aitu_omr/reader.py` (`space` as a number, `on_page`), `src/aitu_omr/README.md` (the staff size of the one path, the tests).
- Tests: `tests/test_omr_{staffs,trills,figura,fig5,reading}.py` and their `*_research.py`; `tests/aitu_omr/test_aitu_omr_package.py`,
  `test_aitu_omr_research.py` (new), `conftest.py` (new), `test_aitu_omr_golden.py`.
- `experiments/02c-E02-port/`: `README.md`, `log.md`, `survey_tests.py`, `split_tests.py`; outputs in `out/` (ignored by git).
