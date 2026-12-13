# 07-pdf-sheet-reader

**State: closed (2026-12-13), replaced by implementation 08 ([`../08-ocr-best/README.md`](../08-ocr-best/README.md)): the PDF job reads with the reader of 08, and `aitu_backend/omr/` is removed. Before: paused in Phase 9 (the user, 2026-11-23): the reader makes many errors on a new print (Op. 2), so a new plan improves it first
([`07-next-plan-starting-point.md`](07-next-plan-starting-point.md)); merged into `master` with the PDF choice hidden. Phase 5 done (2026-11-16; the user accepted its gallery, 2026-11-17); the research's task 6.0
done (2026-11-17, research `f6f1c12`); Phase 6 done (2026-11-18: the reader in the backend; on the CPU only on cores 16-31, the user's decision 6); Phase 7 done
(2026-11-18: the PDF piece in the backend, its sheet kept as printed, a synthesized piano, decision 7); Phase 8 done
(2026-11-19: the screen, From source to the sheet); Phase 9 started (the Speed field).** The user uploads the
PDF of one piano piece, chooses its pages, and the piece opens in the Sheet tab: the backend reads the pages with the PDF sheet reader built by
the research (plans 02 and 02b of `poc-aitu-research`), which finds the notes, their onsets, figures and hands. The same work brings ten fixes of
the drawing that the research found, for every piece, and two new marks of F1 (trills, small print played in time). One implementation, so its
files sit at the top of the group folder. Branch `feat/07-pdf-sheet-reader`.

The research owns the reader: `aitu_backend/omr/` is a copy made by the research's `copy_code.py`, never edited here. aimpromptu owns F1 and the
drawing. Phases 1 and 2 ran in the research (commit `c5044bc`); Phases 3 to 10 run here; Phase 11 runs in the research again.

| File | What it is |
|---|---|
| [`07-prompt.md`](07-prompt.md) | The brief in the user's words (2026-11-16), what was checked, and the answers of the first discussion |
| [`07-plan.md`](07-plan.md) | **The plan.** What moves and what stays, the design, eleven phases (1, 2 and 11 in the research), the rules, the decision points, the risks, and the changes the phases made (section 10) |
| [`07-checklist.md`](07-checklist.md) | THE status lookup, and the decisions |
| [`07-context.md`](07-context.md) | **For every phase here.** The reader: what it does, how it was measured, its numbers and limits, the package and its interfaces with the app's sheet, the tests, the drawing fixes, how a change travels |
| [`07-implementation-phase-1.md`](07-implementation-phase-1.md) | Phase 1 (research): the package `aitu_omr` and its one reader path |
| [`07-implementation-phase-2.md`](07-implementation-phase-2.md) | Phase 2 (research): the port kit, and its test on a scratch copy |
| [`07-implementation-phase-3.md`](07-implementation-phase-3.md) | Phase 3: the branch, the study for the later phases, the extra `omr`, the image, the model folder `/home/app/omr` |
| [`gallery/phase-3/`](gallery/phase-3/index.html) | The screens the plan changes, as they are (served at `http://192.168.0.112:8099/07/phase-3/`) |
| [`07-implementation-phase-4.md`](07-implementation-phase-4.md) | Phase 4: F1, the new marks (trill tags, small print in time) |
| [`phase-4-golden/`](phase-4-golden/) | The 4 golden texts of the reader that gain `small` (for the research's task 6.0) |
| [`07-implementation-phase-5.md`](07-implementation-phase-5.md) | Phase 5: the drawing fixes, for every piece (the engine, the spelling, `frames.check`, the toolbox) |
| [`phase-5-golden/`](phase-5-golden/) | The 4 golden frames texts of the reader whose `sp` tags change (for the research's task 6.0) |
| [`gallery/phase-5/`](gallery/phase-5/index.html) | The drawing fixes before and after: library songs, made-up sheets, golden drawings (served at `http://192.168.0.112:8099/07/phase-5/`) |
| [`07-implementation-phase-6.md`](07-implementation-phase-6.md) | Phase 6: the reader copied into the backend, the app's side of the networks (`pdf_piece/networks.py`), the time and the GPU memory, the heat of the CPU, the CPU reading in a child process on cores 16-31 (decision 6) |
| [`07-implementation-phase-7.md`](07-implementation-phase-7.md) | Phase 7: the PDF piece in the backend (`/pdf` routes, the job, `notes.pmn` and `sheet.f1`), the sheet kept as printed (`part_sheet/printed.py`), the AI refused on it, the synthesized piano |
| [`gallery/phase-7/`](gallery/phase-7/index.html) | The synthesized piano on made-up music (served at `http://192.168.0.112:8099/07/phase-7/`) |
| [`07-implementation-phase-8.md`](07-implementation-phase-8.md) | Phase 8: the screen (the PDF in From source, the page choice, the progress and Stop, Read other pages), `soundKey`, a failed page in plain words, a fault of the reader for the research, `check:pdf-import` |
| [`gallery/phase-8/`](gallery/phase-8/index.html) | A PDF piece from New project to its sheet, taken by `check:pdf-import` (served at `http://192.168.0.112:8099/07/phase-8/`) |
| [`phase-4-draft/`](phase-4-draft/README.md) | A draft of Phase 4's trill tags (a patch on `aitu_backend/sheet/sheet/`), tested on a scratch copy in Phase 2 |
