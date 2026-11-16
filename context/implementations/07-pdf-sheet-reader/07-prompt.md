# 07 (research plan 02c) · The port to aimpromptu: the user's brief and the first discussion

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-prompt.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. This is a copy for reference. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

Status: the first discussion is closed (2026-11-16, section 3.1); the plan is `07-plan.md`, the checklist `07-checklist.md`.

# 1. The user's brief (2026-11-16, the user's words)

> I want to port to aimpromptu all that we have done so far in this "context/implementation-plans/02-reading-pdf-sheets". For this, I recommend that we
> also create an implementation plan. Here, the implementation plan should be a file that I will also copy-paste to the target repo. This is the source
> repository. We are going to start it here because you may need to prepare some things or also prepare instructions or whatever. When we have all of the
> plan ready, we can do a terminal command to port all of this kind of documentation, the implementation plan, and whatever to the target repository. That
> way, I can only create a new AI session and simply produce a one-line message tagging a given file using the copy of the relative path only. We can
> simply say, "Start the migration phase 1" and maybe we will have different phases so that I prefer if we migrate all that we have done that at the end
> will be in that repo in a nice migration organized and neat. It is really important to understand and to define what is going to be part of the
> migration and what is not. All the experiments, the data that we have done so far, all kinds of intermediate results, intermediate reports, the final
> reports, the benchmarks, and so on will not go to the app. This will stay here. This is going to be our research repository because anything that we
> want to develop will be done here. Whenever we already have the final logic, the final algorithm, or everything, or any change to the notation or what
> needs to affect the application, then it will go to the target repository.
>
> Start the planification in a new phase called 02c-plan.

# 2. What was checked (2026-11-16)

**aimpromptu** (`/home/david/Documents/projects/music/aimpromptu`, branch `feat/06-copy-this-style`, HEAD `5753878`, two files changed and not committed):

- No PDF, image or OMR import exists. A piece enters as audio, video, YouTube or a `.aitu` project file; the backend makes `notes.pmn`, then `sheet.f1`
  (`propose_frames` or the LLM), and draws it with `render_frames` (`GET /sheet/{audio_uuid}`).
- The sheet package `aitu-backend/src/aitu_backend/sheet/` is the copy the research measured against (`fec0c94`): since then only new files were added
  (implementation 06, the style match); f1, proposal and engrave are byte-identical.
- Dependencies: numpy, scipy, pillow in the base; torch 2.13 in the transcription extras. Not there: opencv, pymupdf.
- Model files live outside git, in host folders mounted into the container (`/hf/hub`, `/home/app`); no git LFS.
- Plans live in `context/implementations/NN-name/` (the next number is 07): `NN-prompt.md`, `NN-plan.md`, `NN-checklist.md`, `README.md`, one
  `NN-implementation-phase-N.md` per phase. `03-apply-poc-research/` is the earlier port from this repository. The guidelines are in `context/guidelines/`.
- No CI; backend tests run with pytest in the container, on the CPU.

**The reader in this repository:**

- Run-time code: 14 modules of `src/aitu_research/omr/` and one function of `src/aitu_research/scans/systems.py` (about 9 000 lines), plus what it uses of
  `src/aitu_notation/sheet` (the app's `aitu_backend.sheet.sheet` holds the same code, except the trill tags of plan 02b).
- Third-party: torch, opencv-python-headless, scipy, numpy, pymupdf, pillow.
- Files read at run time: `symnet-a4.pt` and `symnet-a6.pt` (14 MB each), `ppocr-v6-det-small.onnx` (9.9 MB, Apache-2.0), `trill_templates.npz` (151 KB).
  The three model files are not in git (`data/derived/omr/`).
- Tests: 34 files, 997 tests; most draw small pages in numpy. Some need data of this repository (the gallery, the Chopin PDFs, the synthetic sets).
- **Critical:** `omr/reader.py`, the only entry point from a PDF page to a reading, is not the path that was measured. The measures read the cached maps
  with `symbols.beam_ink(...)`, black and white line images, and one staff size per book; `reader.py` passes `sym.beam_mask`, grey images, and measures
  the staff size per page. Its readings were never compared with the measured ones.
- Speed: 1.49 s per page on the GPU; the whole reader was never timed on the CPU.
- The 9 items of "Port to aimpromptu" (`02-plan.md`, section 9) are applied only while drawing, by patching the copied engine (`omr.app.drawing_rules`):
  in the app they become changes of F1 and of the drawing engine.

# 3. Questions of the first discussion

1. **How far the migration goes.**
2. **The drawing fixes: for every piece or only for PDF pieces.**
3. **Who owns which code after the migration.**
4. **Where the model files live.**
5. **When the work starts in aimpromptu.**
6. **A commit here first.**

(The options and the recommendations are in the message of 2026-11-16; the answers are written below.)

## 3.1 Answers (the user, 2026-11-16)

| Question | Options | Answer |
|---|---|---|
| 1. How far the migration goes | A. the full feature: upload the PDF of one piece, choose its pages, the piece opens in the Sheet tab; B. backend only, a command line; C. the drawing fixes only | **A**, kept simple at first: one piece per upload, the pages chosen by the user; no split of a book into works |
| 2. The drawing fixes | A. for every piece, with a before-and-after gallery of library songs; B. only for PDF pieces | **A** |
| 3. Who owns which code | A. the research owns the reader (one clean package here, copied to the app as is, with a file naming the source commit and a script to copy it again); the app owns F1 and the drawing (the research keeps its read-only copy); B. the app owns everything | **A** |
| 4. The model files | A. outside git, in the app's mounted model folder, placed by the copy command and checked by a fingerprint when the app starts; B. in git | **A** |
| 5. When the work starts in aimpromptu | A. the phases here now; the phases in aimpromptu after implementation 06 is merged into master; B. now, from the branch of 06 | **A** |
| 6. A commit here first | A. now, on main; B. not yet | **A** |
