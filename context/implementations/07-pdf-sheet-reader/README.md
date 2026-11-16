# 07-pdf-sheet-reader

**State: in progress. Phase 3 done (2026-11-16); Phase 4 next.** The user uploads the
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
| [`phase-4-draft/`](phase-4-draft/README.md) | A draft of Phase 4's trill tags (a patch on `aitu_backend/sheet/sheet/`), tested on a scratch copy in Phase 2 |
