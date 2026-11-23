# 07 (research plan 02c): The PDF sheet reader in aimpromptu: plan

> Copied from the research repository `poc-aitu-research` (`context/implementation-plans/02-reading-pdf-sheets/02c-plan.md`, commit `c5044bc`) on 2026-11-16 by `copy-docs.sh`. From that day this copy is the plan: update it here. Paths such as `src/aitu_omr/`, `experiments/` or `reports/` are paths of the research, at `/home/david/Documents/projects/music/poc-aitu-research`.

Status: written 2026-11-16, from the answers of the first discussion ([`07-prompt.md`](07-prompt.md), section 3.1). The status of every task is in
[`07-checklist.md`](07-checklist.md). Each phase writes `02c-implementation-phase-N.md` next to this file while the plan lives in the research
repository, and `07-implementation-phase-N.md` once it lives in aimpromptu (section 8).

**Where this plan lives.** Phases 1 and 2 run in the research repository (`/home/david/Documents/projects/music/poc-aitu-research`, written *the
research* below). At the end of Phase 2 one command copies this plan, its prompt, its checklist and its context into aimpromptu
(`/home/david/Documents/projects/music/aimpromptu`), as `context/implementations/07-pdf-sheet-reader/`. From then on the aimpromptu copy is the plan
that agents update; this file gets one line that points there.

**Read first.** In the research: this file, [`07-prompt.md`](07-prompt.md), `guidelines/communication-implementation-plans.md` and
`guidelines/communication-style.md`; for Phase 1 also `context/implementation-plans/02-reading-pdf-sheets/02-plan.md` (research) sections 1 to 6 and 9, `context/implementation-plans/02-reading-pdf-sheets/02b-plan.md` (research) and
`reports/02b/final.md`. In aimpromptu (Phases 3 to 10): `context/guidelines/guidelines-implementation-plan.md`,
`context/guidelines/guidelines-communication-with-user.md`, `context/implementations/03-apply-poc-research/03-context.md`,
`documentation/services/backend/sheet-f1.md` and `documentation/services/backend/sheet-drawing.md`, and `07-context.md` (written in Phase 2).

# 1. Context

Research plan 02 and its second part 02b built a reader that turns the PDF of a piano sheet into the notes to press: the key, the onset, the figure, the
hand, and what the drawing keeps (beams, decoration notes, octava lines, key signature, clefs, ties, trills). On 33 passages it had never seen, it found
98.0 % of the notes, with the right time between onsets for 96.8 % (`reports/02b/final.md`). It reads a page in about 1.5 s on the GPU.

The reader exists only in the research. aimpromptu cannot receive a PDF: a piece enters as audio, video, YouTube or a project file. The research also
found 9 places where the app's drawing must change to show what a sheet holds (the list "Port to aimpromptu", `context/implementation-plans/02-reading-pdf-sheets/02-plan.md` (research) section 9);
today the research applies them only while it draws, by patching its read-only copy of the app's engine.

| Word | Meaning in this plan |
|---|---|
| **the reader** | The code that turns a PDF page into a reading: staff lines, the networks, symbols, notes and times (`src/aitu_research/omr/` today) |
| **a reading** | What the reader gives for one or more pages: the notes with key, onset, figure, hand and the marks the drawing keeps (`omr.reading.Reading`) |
| **the networks** | The two small image models of the reader (`symnet-a4.pt`, `symnet-a6.pt`), and the text detector (`ppocr-v6-det-small.onnx`) |
| **the package** | The reader as one clean Python package with no research code, made in Phase 1 (`src/aitu_omr/` in the research) |
| **the drawing fixes** | The 9 items of "Port to aimpromptu" (section 4.3) |
| **F1** | The text format of the app's sheet (`sheet-f1.md` in aimpromptu); the frames view is what the app stores and draws |
| **the measured path** | The way every measure of plans 02 and 02b read a page: the network maps cached once per page, then `symbols.beam_ink`, black and white line images, one staff size per book |
| **a PDF piece** | A piece of the app made from a PDF, as a piece from audio is made from an audio file |

# 2. The user's answers (the first discussion, 2026-11-16)

| Question | Answer |
|---|---|
| How far the migration goes | **The full feature**: the user uploads the PDF of one piece, chooses its pages, and the piece opens in the Sheet tab. Simple at first: one piece per upload; no split of a book into works (it needed an AI model in the research) |
| The drawing fixes | **For every piece**, also pieces from audio; a before-and-after gallery of library songs first |
| Who owns which code | **The research owns the reader**: one clean package, copied into the app as it is, with a file that names the source commit and a script to copy it again. **The app owns F1 and the drawing**: the research keeps its read-only copy (`src/aitu_app_sheet/`) |
| The model files | **Outside git**, in the app's mounted model folder; the copy command places them, and the app checks a fingerprint of each file when it loads them |
| When the work starts in aimpromptu | The research phases now; **the aimpromptu phases after implementation 06 is merged into master** |
| A commit in the research first | Done: `47320b9` on main (2026-11-16) |

# 3. What moves and what stays

The rule of the user: the research is where everything is developed and measured; only the final logic, the final algorithm and the changes of the
notation or of the drawing go to the app.

## 3.1 What moves to aimpromptu

| Part | From (the research) | To (aimpromptu) | Phase |
|---|---|---|---|
| The reader | `src/aitu_omr/` (made in Phase 1 from 14 modules of `src/aitu_research/omr/` and one function of `scans/systems.py`, about 9 000 lines) | `aitu-backend/src/aitu_backend/omr/`, imports rewritten, a `SOURCE` file with the research commit | 6 |
| The trill templates | `trill_templates.npz` (151 KB) | inside the package | 6 |
| The networks | `data/derived/omr/symnet-a4.pt`, `symnet-a6.pt` (14 MB each), `ppocr-v6-det-small.onnx` (9.9 MB, Apache-2.0) | the mounted model folder (Phase 3 chooses it, for example `${AITU_CACHE_DIR}/omr/`), with a fingerprint list in the package | 3, 6 |
| The F1 changes | the trill tags of plan 02b (`src/aitu_notation/sheet/f1.py`, `common.py`, `data.py`: `trs`, `tr#` and the other accidentals, `~>`, `Note.trill_end`, `Note.trill_acc`), and a new mark for small print played in time | `aitu_backend/sheet/sheet/` and `frames.check` | 4 |
| The drawing fixes | the patches of `omr.app.drawing_rules`, `omr.note_sides`, `omr.two_voices` and the helpers of `omr.app` (section 4.3) | `aitu_backend/sheet/engrave/`, `sheet/sheet/spelling.py`, `frames.check` | 5 |
| The tests | the tests of the run-time code that need no research data, and golden files on made-up pages (section 4.2) | `aitu-backend/tests/omr/`, and the sheet tests next to the app's own | 4, 5, 6 |
| Dependencies | `opencv-python-headless`, `pymupdf` (torch, numpy, scipy and pillow are already in the backend) | `aitu-backend/pyproject.toml`, `uv.lock`, the backend image | 3 |
| Documentation | `07-context.md` (Phase 2: the method, the numbers, the limits) and the package's `README.md` | `07-context.md`; `documentation/services/backend/pdf-reader.md`; a page in `context/backend/` | 2, 10 |

## 3.2 What stays in the research

Everything else, and in particular:

- `experiments/`, `reports/`, `gallery/`, `rulebook/`, `synthesis/`, `data/` (except the three network files, which are copied, not moved);
- the datasets: the gallery, the held-out set, the page images, the synthetic sets (`context/implementation-plans/02-reading-pdf-sheets/dataset/`);
- the research-only code: `omr/metrics.py`, `omr/convert.py`, `omr/mei.py`, `omr/synth/`, the training code of `experiments/02-E07-symbols/`, and the
  training targets of `symnet.py`;
- **the Paderewski scans and every image cut from them** (plan 02, section 3: research only, never pushed). No page of them goes to the app, also not as
  a test file. The app's tests use made-up pages (section 4.2); the measures on real pages stay in the research (section 4.5).

# 4. Design

## 4.1 The package and one reader path (Phase 1)

The research gathers the run-time code of the reader into one package, `src/aitu_omr/`, as plan 01 did with `src/aitu_notation/` before its port
(`synthesis/06-modules.md`). The research code then uses the package, so there is one copy of every function, and every experiment, measure and test
of the research runs unchanged (the names `aitu_research.omr.<module>` keep pointing to the same module objects, private names included).

Rules of the package:

- it imports nothing from the research and reads nothing from `data/` or `dataset/`; its only frozen file is `trill_templates.npz`; the networks come
  from paths given by the caller, checked against the fingerprints of `aitu_omr/models.json` (SHA-256 and size);
- it uses one sheet package for the notation: `aitu_app_sheet` (the app's code) for everything the app has, and, until Phase 4 brings the trill tags
  to the app, `aitu_notation.sheet` for the rest. The copy script of Phase 2 rewrites both to `aitu_backend.sheet`; Phase 1 lists every name the
  package uses from each, so Phase 4 knows what the app's sheet must offer;
- it holds no drawing patch: the drawing fixes go to the app's engine (Phase 5), and the research keeps its patches until then (Phase 11 removes them);
- run-time dependencies: numpy, scipy, opencv-python-headless, pymupdf, pillow, torch (loaded only when a network runs).

**One reader path.** `omr/reader.py` today is not the measured path (`07-prompt.md`, section 2). The package has one entry point, for example
`read_pdf(path, pages, models, device) -> Reading` and `read_image(gray, ...)`, and Phase 1 proves that it gives exactly the readings of the measured
path on the 48 dev, 32 test and 33 held-out passages and the 136 real pages of `02b-E01-heads/inksizes.py`: the same notes, times, figures, beams,
decoration notes, octava lines, ties and trills. Two differences need a choice, which Phase 1 makes from measures and writes in its report:

1. **The staff size.** The measures drew each page at 20 px per staff space with one staff size per book (`dataset/inventory/pdfs.csv`); a PDF piece
   is one upload, so the reader can use the median of the pages the user chose, or each page's own. Phase 1 measures both on the real pages.
2. **The beam ink and the line images.** The package takes the measured form (`beam_ink`, black and white images), unless a measure shows that the
   other form is better; then it is a change of the reader, measured on every set as any change of plan 02b.

**Device and speed.** The package runs on `cuda` when it is free and on the CPU otherwise (the networks are the only part that uses the GPU). Phase 1
times the whole reader on the CPU (never measured) and checks that the CPU readings match the GPU ones: half precision on the GPU and full precision on
the CPU gave slightly different maps in plan 02b, phase 3. If they differ, the golden files of the app (made on the CPU, where the app's tests run)
record the CPU readings, and the report says how often a reading differs.

## 4.2 The tests that go to the app

The research's 997 reader tests mostly draw small pages in numpy and need no data; Phase 2 lists which ones go (`07-context.md`), and leaves the
ones that read the gallery, the Chopin PDFs, the synthetic sets or the research-only code. Golden files: 20 to 30 made-up pages from
`omr/synth/make.py` (made-up music, drawn by the research's renderers, no copyright question), each with its expected reading as F1 text and its
expected `notes.pmn`, chosen to cover the cases of plan 02 section 6.4 (beams, tuplets, decoration notes, octava lines, clefs, ties, trills, small
print, two voices). The app's test reads each page with the networks on the CPU and compares. They are made in Phase 1 and copied in Phase 6.

## 4.3 The drawing fixes, for every piece (Phases 4 and 5)

| # | Fix (the list of `02-plan.md` section 9) | Research reference | App code | Tests to bring |
|---|---|---|---|---|
| 1 | The order of the symbols beside a note | `omr.note_sides` | `engrave/layout.py`, `engrave/frames.py` | `tests/test_omr_note_sides.py` (its gallery part stays) |
| 2 | A beam clears a clef inside its group | `omr.note_sides` | the same | the same |
| 3 | The spelling rules (instead of rule 4 of `spelling.py`) | `omr.app.spell_note`, `sharp_columns`, `open_chords`, `spell_chord`, `chord_cost`, `apart_heights` (today in the `sp` tag) | `sheet/sheet/spelling.py` | the spelling tests of `tests/test_omr_reading.py` |
| 4 | The reminder natural sign | `omr.app.printed_signs` | `frames.printed_signs` | in `test_omr_reading.py` |
| 5 | Two voices in one hand | `omr.two_voices` | `engrave.frames._chords`, `layout._stems`, `_extents`, `frames.check` | `tests/test_omr_figura*.py` (the app parts) |
| 6 | A hollow head in a chord or on a beam | `omr.app.hollow_heads` | `_chords`, `_draw_chord`, `check` | the same |
| 7 | The time of decoration notes (`GRACE_MS`, 60 ms; k notes share the gap before them) | `omr.app._ms_of` | the frames timing of the app wherever it places decoration notes | `tests/test_omr_heads.py` (the timing part) |
| 8 | The end of a tuplet, and a plain note that stays on its vertical line | `omr.app.on_the_tuplet` | the frames timing of the app wherever it joins plain notes to tuplets | `tests/test_omr_order.py`, `test_omr_tuplet_line.py` |
| 9 | Trills: the short trill, the accidental above the sign, the wavy line to its end | `omr.app.trill_frames`, `trill_marks`; `leipzig.json` with `ornamentShortTrill` and `wiggleTrill` | F1 in Phase 4; `engrave/layout.py` `_ornaments`, `engrave/frames.py`, `frames._x_of` in Phase 5 | `tests/test_f1_trills.py`, the app part of `tests/test_omr_trills.py` |
| 10 | Small print played in time (a new F1 mark; heads at the size of a decoration note) | `Note.print_small`, `omr.app.small_heads`, the stem side of `drawing_rules` | F1 in Phase 4; `engrave/layout.py` in Phase 5 | `tests/test_omr_small.py`, `test_omr_small_run.py` (the app parts) |

(The list of plan 02 numbers them 1 to 9 with two in item 5; this table gives each its own line. The candidate of item 9 of that list, Mazurkas
p. 143 bar 113, is checked in Phase 1 in the research: it enters this table only if the reading holds G#4 there and the app draws Ab4.)

Some fixes may matter only for the reader's own `to_frames` (items 7 and 8 were found on read pages): the study of Phase 5 says, for each, whether the
app's proposal for audio pieces needs it too, and the report keeps that answer. Every fix changes the drawing of every piece (the user's answer 2), so
Phase 5 ends with a gallery of library songs before and after, which the user looks at before anything is merged.

## 4.4 The PDF piece (Phases 7 and 8)

The flow, simple at first (the user's answer 1):

1. **New project, From source** (the screen that already offers video), a new choice **PDF**: the user uploads one PDF; the backend stores it and
   returns the page count and small pictures of the pages.
2. The user chooses the pages of the piece (a range, or single pages).
3. The backend reads them as a background job, as a transcription is a job: page by page, through `aitu_backend.omr`, with the progress on the page.
4. The job writes what a piece needs: `notes.pmn` from the reading (`omr.app.to_notes`, the reference duration negra = 500 ms of plan 02) and
   `sheet.f1` from `to_frames`, so the piece opens in the Sheet tab and plays like any other piece.

A piece of the app is keyed today by its audio (`/sheet/{audio_uuid}`). Phase 7 studies how a piece with no audio file can exist (the takes played on a
MIDI piano and the video reader are the nearest cases) and asks the user only if the code cannot settle it.

## 4.5 How later changes travel

- **A change of the reader** is made and measured in the research (every set of plan 02b, section 5.2). Then the copy script of Phase 2 copies the
  package into aimpromptu with its `SOURCE` file (the research commit), and the app's tests and golden files run. Golden files change only when the
  research report of that change says why.
- **A change of F1 or of the drawing** is made in aimpromptu. The research then copies the app's sheet package again into `src/aitu_app_sheet/`
  (`experiments/02-E00-setup/copy_app_sheet.py --commit <sha> --force`) and runs its measures, so that it always measures what the app draws.
- Phase 11 checks this loop once, from the merged commit.

# 5. Phases

| Phase | Where | Work | Checks | Ends with |
|---|---|---|---|---|
| 1 | research | The package `src/aitu_omr/` and its one reader path (section 4.1); the research uses it; the two choices (staff size, beam ink); the CPU time and the CPU against GPU readings; `models.json`; the golden made-up pages and their readings (section 4.2); the candidate of Mazurkas p. 143 bar 113 | every check of plan 02b section 5.2 identical before and after the move (`experiments/02b-E06-final/regress.sh`); the readings of the one path equal to the measured path on every set; the full test suite | |
| 2 | research | The port kit: the script that copies the package (imports rewritten, `SOURCE`), the tests and the golden files into aimpromptu, and the networks into the model folder; the script that copies these documents; `07-context.md` (the method, the numbers, the limits, the list of tests that go, the names the package uses from the sheet package); both scripts run once into a scratch copy of aimpromptu | the scratch copy: the package imports, its tests pass there on the CPU | **HAND OFF**: the user runs the copy of the documents when 06 is merged, and opens a session in aimpromptu |
| 3 | aimpromptu | The branch `feat/07-pdf-sheet-reader` from master; the study (section 6.2): New project, From source, the job system, how a piece is stored; the dependencies and the image; the model folder and the networks in it; screenshots of the screens the plan changes | the backend suite on the CPU; the image builds; the networks load in the container | |
| 4 | aimpromptu | F1: the trill tags and the mark of small print in time (section 4.3, items 9 and 10); `frames.check` accepts them; `sheet-f1.md` updated | the backend suite; the app's golden files unchanged (only new tags, nothing old changes) | |
| 5 | aimpromptu | The drawing fixes 1 to 10 in the engine and the spelling; the tests brought; a gallery of library songs before and after, each drawing checked zoomed in, served over HTTP | the backend suite; every change of a golden file named and explained | **The user looks at the gallery** (a decision) |
| 6 | aimpromptu | The reader in the backend: the package copied by the script of Phase 2; the fingerprint check; the device choice (GPU when free, else CPU); the tests and the golden files; the time per page on the GPU and the CPU inside the container; the GPU memory next to the transcription model | the backend suite on the CPU; the golden files equal; the readings of the made-up pages equal to the research's | |
| 7 | aimpromptu | The PDF piece in the backend (section 4.4): the upload route, the pages and their pictures, the job, `notes.pmn` and `sheet.f1` written, a piece with no audio; tests with small made-up PDFs | the backend suite; a route test from upload to `sheet.f1` | |
| 8 | aimpromptu | The screen: **PDF** in New project, From source; the page choice; the progress; the piece opens in the Sheet tab; the checks of the minimal UI guidelines | `npx tsc -b`; a new browser check `npm run check:pdf-import` (made-up PDF) | |
| 9 | aimpromptu | The real test: the user imports two or three PDFs of their own (HUMAN INTERVENTION); the agent compares what the app draws with the print, in a gallery | each drawing checked zoomed in against the print | **The user looks at the pieces** (a decision) |
| 10 | aimpromptu | The documentation (`documentation/services/backend/pdf-reader.md`, a page in `context/backend/`, the pages the work made stale), `07-context.md` updated, the closing report; merge into master at the user's ok | `scripts/docs/check-links.py`, `check-names.py`; the backend suite | |
| 11 | research | The research follows the app: `src/aitu_app_sheet/` copied again from the merged commit; the drawing patches of the research that the app now holds are removed; every measure run again; the loop of section 4.5 written in the research README | every check of plan 02b section 5.2: the same numbers, or each difference explained | |

Phases 5 and 9 end with a decision of the user, so each is a phase of its own. Phase 3 waits for implementation 06 to be merged into master (the user's
answer 5). Phase 4 must come before Phase 6, because the reader writes the new F1 marks.

# 6. Rules

## 6.1 In the research (Phases 1, 2, 11)

- The rules of plan 02b stay: the long jobs through `experiments/02b-E05-ties/guarded.sh` and `flock experiments/02-E07-symbols/out/measure.lock`, at
  most 2 workers, `OPENCV_FOR_THREADS_NUM=1`, wait above 75 C; GPU work only after the user's yes, claimed and released with kb-compute; in zsh write
  `"${var}:tests"`.
- `src/aitu_app_sheet/` stays an exact copy of the app (changed only by `copy_app_sheet.py`).
- No truth file changes without the user's answer. The held-out set is seen: it is a regression set now, not a fair measure.
- The move of Phase 1 changes no reading: any difference in a check is a fault of the move, fixed before the phase ends.
- Commit at the end of each phase, on main.

## 6.2 In aimpromptu (Phases 3 to 10)

The rules of aimpromptu's plans, as `06-plan.md` section 6 states them:

- One branch, `feat/07-pdf-sheet-reader`, from master. Merge into master only at the user's ok; no PR.
- The app runs in containers that mount the working tree: the backend reloads on every `.py` edit of `src/`, which stops a running AI run and a running
  transcription. Before the first edit of `aitu-backend/src` in a session: `ps aux`, `docker logs aimpromptu-backend-1`, no AI run and no
  transcription running.
- Never print or copy a key from `.env`. Scripts run in the running container.
- Tests on the CPU: `docker exec -e CUDA_VISIBLE_DEVICES= -e NVIDIA_VISIBLE_DEVICES=void -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -m
  pytest`.
- No browser check or script writes on a real library piece: temporary copies only, deleted at the end at the user's word.
- Drawings go to the user zoomed in, checked against the data, over HTTP (`http://192.168.0.112:8099/07/`), never as a file path.
- **The reader is never changed in aimpromptu.** A fault of the reader found there is written in the phase report and fixed in the research
  (section 4.5); the app gets it by the copy script.
- **Every phase starts with a study** of the code it changes, adapts its tasks, and asks the user only for product choices the code cannot settle
  (`03-plan.md` section 6.2 of aimpromptu).

# 7. Decision points (raised in the phases, after their study)

| Phase | Decision | Who |
|---|---|---|
| 1 | The staff size (per page or per upload) and the beam ink, if the measures show a difference | the agent, from the measures; the user only if a choice loses notes somewhere |
| 5 | The drawing of the library songs after the fixes | the user, from the gallery |
| 6 | The reader on the CPU while the transcription model holds the GPU, if the CPU time is too long for a page | the user, with the measured times |
| 7 | How a piece with no audio is stored, if the code cannot settle it | the user |
| 9 | Whether the PDF pieces are good enough to merge | the user |
| 10 | The merge into master | the user |

# 8. The copy to aimpromptu and the hand-offs

At the end of Phase 2 the research holds `context/implementation-plans/02-reading-pdf-sheets/02c-port/` with the two scripts (`copy-docs.sh`,
`copy_code.py`) and the draft of Phase 4. When implementation 06 is merged into master, the user runs, in the research folder:

```bash
context/implementation-plans/02-reading-pdf-sheets/02c-port/copy-docs.sh
```

It creates `context/implementations/07-pdf-sheet-reader/` in aimpromptu with `07-prompt.md`, `07-plan.md`, `07-checklist.md`, `07-context.md`, the phase
reports of Phases 1 and 2, the draft of Phase 4 (`phase-4-draft/`) and a `README.md`; it rewrites the links between them, and adds the line of 07
to `context/implementations/README.md`. In the research it puts at the top of this file and of the checklist one line that points to the copies,
and commits these two files. It copies documents only and commits nothing in aimpromptu; the code and the networks are copied by the agents of
Phases 3 (`copy_code.py --models`) and 6 (`copy_code.py --code`).

First message for the agent of Phase 1 (in the research):

"You are working on an implementation plan. Read @context/implementation-plans/02-reading-pdf-sheets/02c-plan.md,
@context/implementation-plans/02-reading-pdf-sheets/02c-prompt.md, @guidelines/communication-implementation-plans.md and
@guidelines/communication-style.md. Start Phase 1."

First message for the agent of Phase 3 (in aimpromptu, after the copy):

"You are working on an implementation plan. Read @context/implementations/07-pdf-sheet-reader/07-plan.md,
@context/implementations/07-pdf-sheet-reader/07-prompt.md, @context/implementations/07-pdf-sheet-reader/07-context.md,
@context/implementations/07-pdf-sheet-reader/07-implementation-phase-2.md and @context/guidelines/guidelines-implementation-plan.md. Start Phase 3."

**After Phase 10: resume implementation 06.** On 2026-11-16 the user merged `feat/06-copy-this-style` into `master` (`9f7388a`, pushed) with its
Phase 4 open, so that 07 could start. When 07 is merged, the closing report of Phase 10 gives the user this message for a new session in
aimpromptu:

"You are working on an implementation plan. Read @context/implementations/06-copy-this-style/06-plan.md,
@context/implementations/06-copy-this-style/06-checklist.md, @context/implementations/06-copy-this-style/06-implementation-phase-3.md,
@context/implementations/07-pdf-sheet-reader/07-context.md and @context/guidelines/guidelines-implementation-plan.md. Implementation 06 was paused
during Phase 4 and merged into master as it was, because implementation 07 (the PDF sheet reader) ran in between and changed the sheet code (F1
marks, drawing fixes, `aitu_backend/omr/`). Create the branch `feat/06-copy-this-style-resume` from master, check first what 07 changed that
touches Copy this style and that the two copies of Phase 4 still open, then resume Phase 4."

# 9. Risks

- **The one reader path does not give the measured readings** (section 4.1). It is the first proof of Phase 1; nothing is copied before it holds.
- **The CPU readings differ from the GPU ones.** The app's tests run on the CPU; if the maps differ, a note may differ. Phase 1 measures how often; the
  golden files record the CPU readings; a real piece is read on the GPU when it is free.
- **The GPU is shared** with the transcription model (about 3.5 GB) and the knowledge base of the machine. The networks are small (3.5 M parameters
  each); Phase 6 measures the memory and the time, and the job uses the CPU when the GPU is busy.
- **The drawing fixes change every piece's sheet** (the user's answer 2). The golden files of the app change where a fix applies; Phase 5 names each
  change and the gallery shows them before the merge.
- **The F1 marks are written by an old app.** A sheet written with the new tags is read by the new app only; Phase 4 checks that every old sheet still
  reads and draws the same.
- **The image grows** with opencv and pymupdf (tens of MB). Phase 3 measures it.
- **The reader's limits travel with it**: the errors of `reports/02b/final.md` (ties, some figures, P058's small signs, triplets with no printed 3). The
  pieces of Phase 9 show them to the user; their fixes belong to the research.
- **Copyright**: no page of the Paderewski scans goes to aimpromptu (section 3.2). The user's own PDFs in Phase 9 are read in the local app and not
  committed.

# 10. Changes during the work

(Each phase appends its dated changes here and links its report.)

**Phase 1 (2026-11-16, [`07-implementation-phase-1.md`](07-implementation-phase-1.md)).**

- The staff size: `read_pdf` draws every page with one size for the whole PDF (`pages.pdf_space`: the median over all its pages of each page's size
  rounded to 0.1 px), the rule of the measures' size per book. It reproduces the stored page images exactly (169 of 169 pages, 17 of 17 PDFs), so
  the one path gives exactly the measured readings. The two forms of section 4.1 (the median of the chosen pages, each page's own) lose up to 11 of
  1 214 dev notes and 3 of 975 held-out notes; they stay as options. Cost: 0.2 to 0.4 s per page of the PDF, once per upload (Phase 7).
- The beam ink and the line images of the old `reader.py` make no difference (169 of 169 pages identical); the package keeps the measured form.
- The package also holds `staff_space.py` (seven helpers of `scans/systems.py`, which imports them back), `models.py`, and `reader.detect` /
  `read_maps`. `aitu_research.omr.app` is `aitu_omr.app` with the research's drawing patches added at import.
- Golden pages: 30, in `tests/aitu_omr/golden/`; the golden test runs when `AITU_OMR_MODELS` names the networks' folder.
- The device choice wants 5 GB of free GPU memory (a page held 4.25 GB at most).
- The CPU: about 37 s per page with 8 threads, 48.5 s with 4, 128 s with 1 (the networks take nearly all of it; 0.28 s on the GPU); 104 of
  106 pages read exactly as on the GPU, and one note of 40 274 differs (report section 4.6). Input of the decision of Phase 6.
- For Phase 2: until Phase 4, the reading's `Note` and the F1 bars text come from `aitu_notation.sheet` (the trill fields and tags); the copy script
  must handle that name (report section 6).
- Mazurkas p. 143 bar 113 is not a drawing fault (the user's spelling rule); it does not enter the table of section 4.3.

**Phase 2 (2026-11-16, [`07-implementation-phase-2.md`](07-implementation-phase-2.md)).**

- The port kit is `02c-port/`: `copy_code.py` (`--code` for the package and its tests, `--models DIR` for the networks), `copy-docs.sh`
  (`copy_docs.py`), and `phase-4-draft/`. How each works: [`07-context.md`](07-context.md), section 8.
- The package uses only the app's sheet after the copy (`aitu_notation.sheet` becomes `aitu_backend.sheet.sheet`), so `copy_code.py --code`
  refuses an app whose F1 has no trill tags: Phase 4 before Phase 6, as section 5 already orders. `phase-4-draft/f1-trills.patch` is the trill
  part of Phase 4, tested on a scratch copy; Phase 4 starts from it.
- The tests that go: 958 (921 reader tests in 30 files, 37 package and golden tests). Five research test files were split: the 31 tests that need
  research code or data are in `tests/*_research.py`, which stay. Phase 5 brings the drawing tests among them (context section 6.2).
- In a scratch copy of aimpromptu, in the backend image on the CPU, the 958 tests pass, the 30 golden pages included, with the image's older numpy,
  scipy, torch and pillow. Phase 3 pins `opencv-python-headless==5.0.0.93` and `pymupdf==1.28.2`.
- `read_pdf` takes `space` as a number (a staff size computed once at upload) and `on_page` (the progress page by page), for the job of Phase 7.
  No reading changes.
- Two open points of the interface, for Phases 4 and 5 (context section 5.4): the end of a wavy line in a frames sheet (`trill_end_frame`, a float,
  against `~>f<column>`), and two voices and hollow heads, which `to_frames(voices=True)` keeps and the app's `frames.check` rejects until fixes 5
  and 6.
- `copy-docs.sh` also adds the pointer line of this file and of the checklist, and commits them in the research.
- After the phase (the user, 2026-11-16): implementation 06 merged into `master` during its Phase 4 (`9f7388a`, pushed), so Phase 3 can start;
  06 resumes after Phase 10 (section 8).

**Phase 3 (2026-11-16, [`07-implementation-phase-3.md`](07-implementation-phase-3.md)).**

- The two libraries are a new extra `omr` of `aitu-backend/pyproject.toml` (with torch), not the base list: the project keeps heavy run-time
  libraries in extras; the image installs `--extra omr`. The image grows by 90 MB.
- The model folder is `/home/app/omr` in the container (`/mnt/ssd2/aimpromptu/home/omr` on the host, inside the existing mount of
  `AITU_CACHE_DIR`); `compose.yaml` sets `AITU_OMR_MODELS=/home/app/omr`, so the tests and the app read it with no extra option.
- The GPU (risk list, section 9): the backend's MuScriptor preload holds 11 106 MiB, not about 3.5 GB. Phase 6 measures the room left for the
  reader (it wants 5 GB free).
- For decision point 7 (section 7): a piece with no audio already exists (From scratch: `source.kind = "composed"`, no audio, opens on the Sheet
  step), so the code probably settles it; Phase 7 reads how a scratch piece plays first (report section 4.1).
- No job can be stopped today; `read_pdf(on_page=...)` stops when its callback raises, so Phase 7 can give the PDF job a stop of its own
  (report section 4.2). No upload has a size limit; Phase 7 sets one for a PDF.

**Phase 4 (2026-11-16, [`07-implementation-phase-4.md`](07-implementation-phase-4.md)).**

- The frames end of a wavy line (open point 1 of `07-context.md` section 5.4) is a column with at most two decimals in F1, `~>f61.53`: a
  whole column cannot keep the end between two onsets one column apart, and the engine's `frames._x_of` places a decimal column already.
- Small print in time is `Note.print_small`, F1 tag `small`; the reader needs no change to write it.
- The draft kept the bars ends in a module list shared by the backend's threads; they are now a list of each `read` call.
- `frames.check` asks a trill sign under an accidental and a wavy line that ends after its note; nothing else changed for old sheets (347 of
  347 stored and golden F1 texts equal before and after).
- The test file is `tests/test_sheet_f1_marks.py` (the app's naming), not `tests/test_f1_trills.py`.
- **New step before Phase 6, in the research (task 6.0)**: copy the app's sheet again from the Phase 4 commit, take `Note` and F1 from it
  only, set `Note.trill_end` in `trill_frames`, and make the 4 golden files of the two small-print pages again (they gain `small`, nothing
  else; the expected texts are in `phase-4-golden/`). Part of Phase 11 moves here; Phase 11 still copies the app's sheet from the merged
  commit.
- For Phase 5: the toolbox's trill toggle knows only `trill` and leaves `trill_acc` and `trill_end` on a note whose trill it takes off.
  For Phase 7: the AI prompts would show `~>` and `small` of a PDF piece, and an AI run does not keep them (report section 7).

**Phase 5 (2026-11-16, [`07-implementation-phase-5.md`](07-implementation-phase-5.md)).**

- Fixes 7 and 8 stay in the reader: the proposal for audio pieces does not need them (an audio piece has measured
  onsets and no tuplets). The table of section 4.3 is otherwise done as written; the tests are
  `tests/test_sheet_drawing_fixes.py` (26), written against the app's engine on made-up sheets.
- Fix 3 made the user's spelling rules the app's own (`spelling.name_notes`, run by `respell`; `frames.check` compares
  with `frames.rule_names`). Every stored piece gets it when it is drawn (`build.reapply`), with no migration: 99 of
  23 278 notes of the library songs renamed.
- The app's engine draws exactly what the research's patches drew (41 sheets, every primitive). Two choices of its
  own: a wavy line that goes on into the next line sits above that line's ink, and the wavy lines are drawn before
  the frame numbers and the lyrics.
- The bars engine shares the changed functions: 8 of its 120 golden drawings changed (fixes 1 and 2).
- The toolbox takes a printed short trill as a trill and clears `trill_acc` and `trill_end` with it.
- **Task 6.0 changes**: the research copies the app's sheet from the Phase 5 commit, not the Phase 4 one, and takes
  its drawing patches out of its app copy first (they would draw the fixes twice): part of 11.2 moves to 6.0. The
  golden files that change: 4 `frames.f1` (only `sp` tags; [`phase-5-golden/`](phase-5-golden/)) and the 4 files of
  `phase-4-golden/`; one reader test (`test_natural_sign_is_drawn_and_kept_by_the_app`).
- The user accepted the gallery as it is, the spelling places included (2026-11-17).
- For Phase 7: `build.reapply` writes the rule's figures and drops `trill_end`, `trill_acc`, `print_small`, two voices
  and hollow heads; a PDF piece must not be laid again that way (report section 10).

**Task 6.0 (2026-11-17, in the research: commit `f6f1c12` on main, `experiments/02c-E03-app-sheet/` with its `README.md` and `log.md`).**

- `src/aitu_app_sheet/` copied from `96fde74` (the commit that closed Phase 5; its sheet code equals `393e9ef`). The package takes `Note`,
  `Sheet`, `Bar` and F1 from it only (no `aitu_notation` left); `trill_frames` sets `Note.trill_end` with two decimals (`trill_end_frame` is
  gone). The research's patches of the app's engine are removed; `drawing_rules` patches only the research's core engine.
- The golden files made again: exactly the 8 files of the Phase 5 report section 9, byte-equal to `phase-4-golden/` and `phase-5-golden/`.
  `test_natural_sign_is_drawn_and_kept_by_the_app` asserts the app's own names (no `sp`).
- Beyond the task: the research's converters and synthetic samples built `aitu_notation` notes, which the app's F1 writer cannot write; they now
  give the app's classes (research code only, `omr.convert.app_sheet`), and the samples' texts keep no fingering (the app's F1 writes `fg`).
  `copy_app_sheet.py --force` deleted the research's own README of the copy; fixed.
- Checks: tests 1 689 passed, 1 known failure (P038); every check of plan 02b section 5.2 gives equal outputs before and after (13 of 13);
  the copy and the app draw 8 of 8 pop songs the same; `copy_code.py --code --dry-run` accepts `f6f1c12`. Phase 6 copies from that commit.

**Phase 6 (2026-11-17 and 18, [`07-implementation-phase-6.md`](07-implementation-phase-6.md)).**

- The reader copied from research `f6f1c12`; the 958 tests pass on the CPU in the container. The app's side is `aitu_backend/pdf_piece/`
  (`networks.py`, `reading.py`, `cpu_worker.py`) and `config.omr_models_dir()`, `omr_cpu_threads()`, `omr_cpu_cores()`: the package
  `aitu_backend/omr/` is replaced whole by each copy, so no app code lives in it. `pdf_piece/` is the package Phase 7 extends.
- On the GPU a page takes 1.33 s and 4.84 GB at most; with MuScriptor loaded the card has room (16 971 of 24 564 MiB at the peak). Every real
  page read in the container gives the research's `notes.pmn` (27 of 27, GPU and CPU).
- **Section 4.1 changes (decision 6, the user, 2026-11-18)**: the CPU fallback does not use torch's own threads. A reading on the CPU runs in
  a child process tied to the efficiency cores 16-31 with 4 threads (`pdf_piece.reading.read_on_cpu`): 43 s per page, 88 °C at most. On the
  fast cores even 4 threads reach 100 °C in 8 s (the board allows 253 W with no time limit). Section 7, decision point 6: taken.
- The risk of section 9 "the GPU is shared": the 3.5 GB there is 11.1 GB (Phase 3); the reader still fits next to it.
- For Phase 7: the job calls `pdf_piece.reading.read_pdf`; a GPU reading goes through the GPU queue of `transcription/jobs.py` (report
  section 7).

**Phase 7 (2026-11-18, [`07-implementation-phase-7.md`](07-implementation-phase-7.md)).**

- Decision point 7 (section 7), the code and the user: a PDF piece is stored like From scratch (no recorded audio, only the Sheet step)
  with its own source kind `pdf`; the PDF is a temporary file of the part (`tmp/<uid>/<part>/pdf/`), as a video is.
- **Section 4.4 changes (the user, 2026-11-18)**: the app's re-layout (`build.reapply`, on every draw and edit) changed 19 of the 30
  golden reader sheets (figures of tuplets, decoration notes, small heads, 85 notes at another column), so a PDF piece's sheet is
  **kept as printed**: F1 `printed=1`, `Record.printed`, `part_sheet/printed.py` (every note it can match kept whole; only the notes an
  edit brings take the rules). **The AI does not write a printed sheet** (no Enhance with AI, no Copy this style, no levels for now).
- **A synthesized piano** plays a PDF piece (the user, 2026-11-18): a change of the project's rule "only recorded audio plays"
  (`context/01-project.md`), for PDF pieces only (`pdf_piece/sound.py`).
- The routes are `/pdf/...` (report section 1); the job is `pdf-read:<uuid>`, on the GPU queue when the reader will use the GPU, with a
  stop of its own (`piece.arm`, `piece.stop`; 06 Phase 5 can reuse it).
- For the research (section 4.5): on 3 of its 169 real pages `frames.check` finds a decoration note with no main note at the end of
  the page (report section 3).
- For Phase 8: report section 6 (`printed` in the sheet answer, the status of an unread PDF piece, the progress, the sound to load
  again after a notes edit).

**Phase 8 (2026-11-19, [`07-implementation-phase-8.md`](07-implementation-phase-8.md)).**

- The PDF enters through the same drop zone of From source (no new control); the page choice is the Source step of
  the new piece, which a reload or a link opens again; a piece already read comes back to it from **Read other
  pages** in the project's `⋯`. Every page is ticked at first (up to 60).
- The sheet answer gains `soundKey` (the hash of the notes that names the piano sound): the Sheet tab loads the
  sound again after a notes edit, as after a paste.
- **For the research (section 4.5)**: the reader fails on a page with no staves (a title page): `symnet.detect`
  gets no image from `staffs`, and the whole reading stops (report section 5). The app names the page in plain
  words (`piece.PageNotRead`); an empty reading for such a page is the research's fix.

**Phase 9 (in progress, 2026-11-23).**

- Added at the user's word: a **Speed** field beside Play in the Sheet tab, for every piece (any number from 0.25 to 4; the pitch
  kept; `frames/SpeedField.tsx`, `ScorePlayer` `speed`). It lasts while the sheet is open; Play mode and the page of a passage do not
  have it. Frontend only.
- The user imports now and unticks a page with no staves; the fix of that fault stays with the research (section 4.5).
- **Paused (the user, 2026-11-23)**: the user's first PDF (Op. 2, `chopin_op2_variations`) reads with many errors, so a new plan improves the
  reader first. The research starts it from [`07-next-plan-starting-point.md`](07-next-plan-starting-point.md). No comparison with the
  print was made. The PDF and its reading are copied to the research, `data/raw/user-pdfs/chopin_op2_variations/` (outside git).
- The branch merges into `master` with the PDF choice **hidden** (the user): `aitu-frontend/src/state/pdfImport.ts`, opened in one browser
  by `localStorage["aitu.pdfImport"] = "1"`. The pieces already read open and play, and can be read again. The routes stay.
- Phases 9 (9.2, 9.3), 10 and 11 wait for the new reader. The message of section 8 that resumes implementation 06 can be used now
  (section 8 says "When 07 is merged"): what 07 changed is on `master`.
