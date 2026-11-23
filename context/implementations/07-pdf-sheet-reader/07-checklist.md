# 07 (research plan 02c): The PDF sheet reader in aimpromptu: checklist

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-checklist.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. From that day this copy is the status lookup: update it here. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

The plan is [`07-plan.md`](07-plan.md), the brief [`07-prompt.md`](07-prompt.md). Phases 1, 2 and 11 run in the research (commits on main);
Phases 3 to 10 in aimpromptu, on the branch `feat/07-pdf-sheet-reader`. Status letters: `[x]` complete, `[p]` in progress, `[b]` blocked, `[c]`
cancelled, `[ ]` not started.

## Decisions

- [x] The first discussion (user, 2026-11-16): plan section 2. The full feature (one piece per upload, the pages chosen by the user); the drawing fixes
  for every piece; the research owns the reader, the app owns F1 and the drawing; the networks outside git with fingerprints; aimpromptu after 06 is
  merged; a research commit first (`47320b9`).
- [x] The staff size and the beam ink (Phase 1, by the agent, 2026-11-16): one staff size for the whole PDF (`pages.pdf_space`, the measures' size per
  book; gives exactly the measured readings); the beam ink and the line images make no difference (169 of 169 pages). Report section 4.4.
- [x] The library songs after the drawing fixes (Phase 5, user, 2026-11-17): the gallery accepted as it is, the spelling places included.
- [x] The reader on the CPU while the GPU is busy (Phase 6, user, 2026-11-18): on the CPU only on the efficiency cores 16-31, 4 threads,
  in a child process (43 s per page, 88 °C at most); the fast cores reach 100 °C in seconds. Report section 6.
- [x] A piece with no audio (Phase 7, the code and the user, 2026-11-18): stored like From scratch (no recorded audio, opens on the
  Sheet step) with its own source kind `pdf`. The user chose: the sheet **kept as printed** (drawn as stored; an edit changes only what it
  changes; no Enhance with AI or Copy this style on a PDF piece for now) and a **synthesized piano sound** made from the notes (a change of
  the project's rule "only recorded audio plays"). Report section 2.
- [b] The PDF pieces of the real test (Phase 9): the user saw many errors on Op. 2 and paused the plan (2026-11-23).
- [x] The merge into master, with the PDF choice hidden (the user, 2026-11-23).

# [x] Phase 1: The package and one reader path (research)

- [x] 1.1 The baseline: `experiments/02b-E06-final/regress.sh` on the code of `47320b9` (all the checks of plan 02b section 5.2), and the full test suite.
- [x] 1.2 `src/aitu_omr/`: the run-time modules moved from `src/aitu_research/omr/` (and `quick_staff_space` from `scans/systems.py`); the research
  names point to the same module objects; no research import, no read of `data/` or `dataset/`; `trill_templates.npz` inside.
- [x] 1.3 The list of every name the package uses from `aitu_app_sheet` and from `aitu_notation.sheet`.
- [x] 1.4 The checks of 1.1 again: identical.
- [x] 1.5 One entry point (`read_pdf`, `read_image`); its readings against the measured path on the 48 dev, 32 test and 33 held-out passages and the 136
  real pages; the staff size (per page or per upload) and the beam ink measured and chosen; `reader.py` replaced.
- [x] 1.6 `aitu_omr/models.json` (SHA-256 and size of the three networks) and its check when the networks load; the device choice.
- [x] 1.7 The time per page on the CPU; the CPU readings against the GPU readings (how many notes differ).
- [x] 1.8 20 to 30 made-up pages (`omr/synth/make.py`) covering plan 02 section 6.4, with their readings (F1 frames text and `notes.pmn`), made on the
  CPU: the golden files.
- [x] 1.9 The candidate of Mazurkas p. 143 bar 113: does the reading hold G#4 and the app draw Ab4? (Yes, by the user's spelling rule: not a
  drawing fault, not added.)
- [x] 1.10 The full test suite; the package's `README.md`; report `07-implementation-phase-1.md`; commit.

# [x] Phase 2: The port kit (research)

- [x] 2.1 `02c-port/copy_code.py`: `--code`, the package into `aitu-backend/src/aitu_backend/omr/` with the imports rewritten and a `SOURCE` file,
  the tests and the golden files into `aitu-backend/tests/omr/` (958 tests); `--models DIR`, the networks, checked by `models.json`.
- [x] 2.2 `02c-port/copy-docs.sh` (`copy_docs.py`): the documents into `context/implementations/07-pdf-sheet-reader/` (renamed, links rewritten, a `README.md`, the line
  in `context/implementations/README.md`).
- [x] 2.3 `07-context.md`: the method, the numbers, the limits, the tests that go and the ones that stay, the names the package uses from the sheet
  package, the drawing fixes with their research references.
- [x] 2.4 Both scripts run once into a scratch copy of aimpromptu: the package imports there, its tests pass on the CPU (958 of 958, with the
  draft of Phase 4's trill tags, `02c-port/phase-4-draft/`).
- [x] 2.5 Report `07-implementation-phase-2.md`; commit; HAND OFF (plan section 8).

# [x] Phase 3: Branch, study, dependencies, networks (aimpromptu)

- [x] 3.1 Implementation 06 merged into master (`9f7388a`); `copy-docs.sh` run by the user; the branch `feat/07-pdf-sheet-reader` from master.
- [x] 3.2 The study: New project and From source, the job system, how a piece is stored, the drawing code the fixes touch (report section 4).
- [x] 3.3 `opencv-python-headless==5.0.0.93` and `pymupdf==1.28.2` in a new extra `omr` of `aitu-backend/pyproject.toml`, and `uv.lock`; the
  image built with `--extra omr`: 3.53 GB before, 3.62 GB after (+90 MB).
- [x] 3.4 The model folder `/mnt/ssd2/aimpromptu/home/omr` (`/home/app/omr` in the container, `AITU_OMR_MODELS` in `compose.yaml`); the networks
  placed by `copy_code.py --models`; they load in the container (CPU).
- [x] 3.5 Screenshots of the screens the plan changes (`gallery/phase-3/`, `http://192.168.0.112:8099/07/phase-3/`); the backend suite on the CPU;
  report `07-implementation-phase-3.md`.

# [x] Phase 4: F1, the new marks (aimpromptu)

- [x] 4.1 The trill tags of plan 02b (`trs`, `tr#` and the other accidentals, `~>`, `Note.trill_end`, `Note.trill_acc`) in `sheet/sheet/f1.py`,
  `common.py`, `data.py`, from the draft `phase-4-draft/f1-trills.patch`; the frames trill end chosen (context section 5.4): a column with at most
  two decimals, `~>f61.53` (report section 2).
- [x] 4.2 The mark of small print played in time, in the same files: `Note.print_small`, F1 `small`.
- [x] 4.3 `frames.check` accepts them (and asks a sign under an accidental, a line that ends after its note); the research's trill tests brought
  as `tests/test_sheet_f1_marks.py` (30 tests); every old sheet reads and writes the same (347 of 347; the golden files unchanged).
- [x] 4.4 `documentation/services/backend/sheet-f1.md`; the backend suite (1 422 passed, 1 skipped); the reader in a scratch copy (956 of 958:
  the 2 small-print golden pages gain `small`, nothing else); report `07-implementation-phase-4.md`.

# [x] Phase 5: The drawing fixes (aimpromptu)

- [x] 5.1 The study: for fixes 7 and 8, whether the proposal for audio pieces needs them too (no: an audio piece has
  measured onsets and no tuplets; they stay in the reader). Report section 2.
- [x] 5.2 Fixes 1 to 10 of plan section 4.3, with their tests (`tests/test_sheet_drawing_fixes.py`, 26; 22 fail on
  the code before); the drawing equals the research's patches on 41 sheets; the spelling equals the reader's.
- [x] 5.3 Every changed golden file named with its reason: 8 bars drawings of `test_sheet_core_golden.py` (fixes 1,
  2); 3 tests of `test_sheet_frames.py` that wrote the old spelling rule. Report section 7.
- [x] 5.4 The gallery of library songs before and after, each drawing checked zoomed in, at
  `http://192.168.0.112:8099/07/phase-5/` (60 places of 17 songs, 16 made-up sheets, 7 golden drawings).
- [x] 5.5 `sheet-drawing.md` (section 5b), `sheet-f1.md`; the backend suite (1 448 passed, 1 skipped); report
  `07-implementation-phase-5.md`; **the user looked at the gallery** (accepted, 2026-11-17).

# [x] Phase 6: The reader in the backend (aimpromptu)

- [x] 6.0 (research, before the copy; Phase 4 report section 6, Phase 5 report section 9) The research's drawing patches taken out
  of its app copy (`drawing_rules`; part of 11.2); the app's sheet copied again into the research from the **Phase 5** commit; the
  package takes `Note` and F1 from `aitu_app_sheet` only; `trill_frames` sets `Note.trill_end` (two decimals); the golden files made
  again (only golden-28 and golden-29 `reading.f1` and `frames.f1`, equal to `phase-4-golden/`, and golden-08, 12, 13, 14 `frames.f1`,
  equal to `phase-5-golden/`); `test_natural_sign_is_drawn_and_kept_by_the_app` to the app's names; the research's checks; commit on main. Done 2026-11-17, research
  `f6f1c12` (`experiments/02c-E03-app-sheet/`): the 8 golden files equal to the two folders; tests 1 689 passed, 1 known failure (P038);
  the checks of plan 02b section 5.2 equal before and after.
- [x] 6.1 The package copied by `copy_code.py --code` from research `f6f1c12` (17 package files, 184 test files); the `SOURCE` files.
- [x] 6.2 The fingerprint check of the networks; the device choice (GPU when free, else CPU): in the package; the app's side
  `config.omr_models_dir()`, `pdf_piece/networks.py` (load once per device, `release`), and (decision 6) `pdf_piece/reading.py` with
  `cpu_worker.py`: a CPU reading in a child process on cores 16-31 with 4 threads; 13 tests.
- [x] 6.3 The tests and the golden files on the CPU (958 passed); the readings of the made-up pages equal to the research's.
- [x] 6.4 The time per page: GPU 1.33 s (20 of 20 pages give the research's `notes.pmn`); CPU 43 s at 4 threads on cores 16-31, 88 °C
  at most; on all cores even 4 threads reach 100 °C (report section 5.3). GPU memory 4.84 GB at most; the card 16 971 of 24 564 MiB with
  MuScriptor loaded.
- [x] 6.5 The backend suite (2 419 passed, 1 skipped); report `07-implementation-phase-6.md`; decision point 6 taken (report section 6).

# [x] Phase 7: The PDF piece in the backend (aimpromptu)

- [x] 7.1 The study: how a piece with no audio can exist (takes on a MIDI piano, the video reader); what the re-layout of the app does to a
  reader's sheet (19 of 30 golden pages changed); decision point 7 taken with the user. Report sections 2, 3.
- [x] 7.1b (from the user's answers) The sheet kept as printed: `printed=1` in F1, `Record.printed`, `part_sheet/printed.py` for every
  draw and edit, the print columns in the notehead lookups; the AI refused on a printed sheet (409, 7 routes); the synthesized piano
  (`pdf_piece/sound.py`, served by `GET /audio/{uuid}/file`). Checked on the 169 real pages of the research (0 notes moved).
- [x] 7.2 The upload route (`POST /pdf/upload`, 300 MB at most, a project of kind `pdf`); the page count and the small pictures of the
  pages (`GET /pdf/{uuid}`, `GET /pdf/{uuid}/pages/{n}.png`).
- [x] 7.3 The job `pdf-read:<uuid>` (`POST /pdf/{uuid}/read`, the GPU queue when on the GPU, a stop): the chosen pages read, the
  progress (`measure`, `read`, `write`), `notes.pmn` (negra = 500 ms, the hands saved) and `sheet.f1` (printed) written, the sound.
- [x] 7.4 Tests with small made-up PDFs, from upload to `sheet.f1` (`tests/test_pdf_piece.py`, 30; one with the real networks on the
  CPU); the backend suite (2 449 passed, 1 skipped); report `07-implementation-phase-7.md`.

# [x] Phase 8: The screen (aimpromptu)

- [x] 8.1 **PDF** in New project, From source (the same drop zone); the upload; the page choice on the piece's
  Source step (`PdfSource.tsx`: pictures with boxes, the field **Pages**, a page seen large); the progress (the
  page, the time left) and **Stop**; the piece opens in the Sheet tab; **Read other pages** in the `⋯` (a confirm);
  the player loads the sound again after a notes edit (`soundKey`). A page the reader fails on (a page with no
  staves: a fault of the reader, report section 5) is named in plain words (`PageNotRead`).
- [x] 8.2 The checks of the minimal UI guidelines; `npx tsc -b` and ESLint clean; `npm run check:pdf-import` with a
  made-up PDF (34 of 34); `check:projects`, `check:paste`; the backend suite (2 451 passed, 1 skipped); the
  screens at `http://192.168.0.112:8099/07/phase-8/`.
- [x] 8.3 Report `07-implementation-phase-8.md`.

# [b] Phase 9: The real test (aimpromptu) (paused, the user, 2026-11-23: a new plan improves the reader first)

- [x] 9.1 The user imports two or three PDFs of their own (one, Op. 2, 2026-11-20: many errors).
- [x] 9.1b (the user, 2026-11-23) The **Speed** field of the Sheet tab, any number from 0.25 to 4, for every piece; measured on the
  cursor in `check:frames-page`, kept after a notes edit of a PDF piece in `check:pdf-import` (plan section 10).
- [x] 9.1c (the user, 2026-11-23) The PDF choice hidden (`state/pdfImport.ts`) and the branch merged into master; the starting point of the new
  plan: [`07-next-plan-starting-point.md`](07-next-plan-starting-point.md).
- [b] 9.2 A gallery: the print beside what the app draws, each checked zoomed in; the errors found sent to the research (plan section 4.5).
- [b] 9.3 Report `07-implementation-phase-9.md`; **the user looks at the pieces**.

# [b] Phase 10: Documentation and closing (aimpromptu)

- [ ] 10.1 `documentation/services/backend/pdf-reader.md`; a page in `context/backend/`; the pages the work made stale; `07-context.md` updated.
- [ ] 10.2 `check-links.py`, `check-names.py`; the backend suite; the temporary copies deleted at the user's word.
- [ ] 10.3 The closing report; the merge into master at the user's ok; the message that resumes implementation 06 (plan section 8).

# [b] Phase 11: The research follows the app (research)

- [ ] 11.1 `src/aitu_app_sheet/` copied again from the merged commit (`copy_app_sheet.py --commit <sha> --force`); its tests and the parity script.
- [ ] 11.2 The drawing patches of the research that the app now holds removed.
- [ ] 11.3 Every check of plan 02b section 5.2: the same numbers, or each difference explained.
- [ ] 11.4 The loop of plan section 4.5 written in the research `README.md`; report `02c-implementation-phase-11.md`; commit.
