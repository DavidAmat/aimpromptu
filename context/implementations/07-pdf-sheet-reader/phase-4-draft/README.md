# A draft of Phase 4: the trill tags in the app's F1

Plan 02c, Phase 2 (2026-11-16). The reader writes the trill tags of research plan 02b in the F1 bars text of a reading, so the app's sheet must
read and write them before the reader can run in the app (`07-context.md`, section 5.3). Phase 2 needed them on a scratch copy of aimpromptu to
test the copied reader, so it wrote them there. This is that change, as a patch on aimpromptu `5753878` (the sheet code is the same on `master`).

`f1-trills.patch` changes three files of `aitu-backend/src/aitu_backend/sheet/sheet/`:

- `data.py`: `Note.trill_end` (where the wavy line ends: quarters from the start in a bars sheet, a column in a frames sheet; `None`: no line) and
  `Note.trill_acc` (the accidental printed above the sign: 1, -1, 0, 2, -2; `None`: none);
- `common.py`: `ORN_NAMES["shorttrill"] = "trs"`;
- `f1.py`: writing and reading `tr#`, `trb`, `trn`, `tr##`, `trbb` (and the same after `trs`), and `~>` (bars view: a position in the note's bar
  or `<bar>:<position>`; frames view: `~>f<column>`), with the module docstring. The code is the research's `aitu_notation/sheet/f1.py`, in the
  app's layout.

Tested on the scratch copy (Phase 2 report, section 4.4): the 958 tests of the reader pass with it, the 30 golden pages included, and the backend
suite gives the same result with and without it.

Not in the draft, left to Phase 4: the mark of small print played in time; the choice of the frames trill end (`07-context.md`, section 5.4,
point 1); `frames.check`; the tests (`tests/test_f1_trills.py` of the research, written against the app's names); `sheet-f1.md`. Phase 4 studies
the draft first and may change it.

Apply from the aimpromptu root:

```bash
git apply context/implementations/07-pdf-sheet-reader/phase-4-draft/f1-trills.patch
```
