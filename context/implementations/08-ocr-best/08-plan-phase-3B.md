# 08. Phase 3B: a granular dataset and one detector per casuística: implementation plan

The user starts the OCR again from its base (prompt: [`08-phase3B-prompt.md`](08-phase3B-prompt.md)). First a new dataset, **granular**: small
crops of one casuística each (a grupo, a silencio, a clave, an alteración...), with labelled boxes, built mostly by code from the OCR that already
works and the annotations of the dataset we have (now called **pasajes**). The user checks it in a grid. Then one detector per casuística, trained
and corrected in rounds until it makes almost no errors on its own granular set. Everything moves forward only after the user's check.

Branch: `feat/ocr-best`. Main plan: [`08-plan.md`](08-plan.md). Phase 3.1 ([`08-plan-phase-3.1.md`](08-plan-phase-3.1.md)), Phase 4 and Phase 5
are paused in the background; Phase 3B reuses their code where this plan says so.

## 0. Status

| Phase | Title | Model | Status |
|---|---|---|---|
| 3B.1 | The granular dataset | Opus 5.5 (orchestrator) | done (2026-12-10) |
| 3B.2 | One detector per casuística | Opus 5.5 (orchestrator) | done (2026-12-11; the viewer layers moved to 3B.3.1) |
| 3B.3 | The reader from the detectors, and the LLM as a checker | Opus 5.5 (4 sessions at once, then 1) | done (3B.3.1 done 2026-12-12; 3B.3.2 done 2026-12-12; 3B.3.3 done 2026-12-12; 3B.3.4 done 2026-12-12; 3B.3.5 done 2026-12-12: G4 not accepted) |
| 3B.4 | The faults of G4 and a rendering that keeps the original's spacing | Opus 5.5 orchestrator, Opus 5.5 supervisors, Sonnet 5.5 workers | round 1 done (G5 reviewed 2026-12-13: "muy bien"); round 2 done (G6 approved 2026-12-13; pval once: 276 -> 163 critical, 50 checker calls); round 3: scene-8 done (gval 35 -> 26, gtrain 308 -> 190, pdev 70 -> 44), G7 reviewed 2026-12-13 (new measure rules, two families); round 4 done (scene-9: gval 20, gtrain 140, pdev 22 critical; G8 approved 2026-12-13). **Phase 3B done**: scene-9 is the reader Phase 5 takes to the app |

Order: 3B.1, then (after the user's OK on the granular dataset) 3B.2, then 3B.3.1 + 3B.3.2 + 3B.3.3 + 3B.3.4 at the same time, then 3B.3.5.

## 1. How this plan works

- One phase, one AI session. Read this plan, [`08-checklist.md`](08-checklist.md) (section "Phase 3B") and the **Read first** list of your
  phase. Read nothing else until a task needs it. Do only the tasks of your phase.
- The session is the **orchestrator of its phase** ([`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md)): it gives the
  work to subagents with the model this plan names, checks their reports and decides the technical details itself.
- **The user's gates (section 2.8) are the exception to the usual rule "never stop for an approval"**: the user asked to validate each step.
  At a gate, stop, give the link and wait.
- Work only in the branch `feat/ocr-best`. Never create a branch. At the end, commit only the files of your phase. Push or merge only when the
  user asks.
- Tick a box in the checklist only when the task is verified. If the result changed the plan, add one line under the box.
- Write `08-implementation-phase-3B.X.md` while you work (X = 1, 2). Only AI agents read it: technical, every number with its source.
- If the plan is wrong, edit your phase or a later one, and add a row to the change log (section 7). Never edit `08-phase3B-prompt.md`.
- Other sessions of Phase 3.1 may still be open: read a shared file (this plan, the checklist) again just before you edit it.
- At the start, set your phase to "in progress" in section 0. At the end: notes, checklist, section 0, final message.

## 2. Rules for every phase

### 2.1 Words

- **pasajes**: the dataset we have (`aitu-backend/ocr/dataset/samples/`: 1 533 crops of one or more compases, the truth as `.ann` text per crop,
  splits in `splits.csv` and `splits-3.1.csv`).
- **granular**: the new dataset of this phase. One **sample** = one small image (a **tile**) around one element, with labelled boxes.
- **categoría**: the first level of granular (section 2.3). **subgrupo**: the second level. **rasgo**: a tag to filter by, not a level.
- **the OCR of today**: the dense network D3L (`/mnt/ssd2/aimpromptu/ocr/models/r3/D3L/last.pt`) plus the rules of `lab/ocrs/layer1*.py`
  (staff lines refit on the ink, ledger lines, stems, joins). It is what the viewer `lab/ocrview/` draws.
- Never invent a name for the user (no v1, v2, e04). In a message to the user, say what a thing is.

### 2.2 What we trust and what we check

- **Trusted** (heads F1 0.991 on pasajes val): staff lines, ledger lines, head positions and pentagrama, stems. They are not categories and
  the user does not review them.
- **Checked**: everything that the categories of section 2.3 hold. The label (figure, sign, clave, number) comes from the **pasajes truth**
  where code can match it to the OCR's boxes; from **Haiku 5.5** where the truth has no such element (silencios) or the match fails (grupos);
  never from Opus.

### 2.3 The categories and their subgrupos (the user's list; keep it short)

| Categoría | Subgrupos | Rasgos (filters, not levels) |
|---|---|---|
| Figuras sueltas | redonda, blanca, negra, corchea, semicorchea, fusa o semifusa, acorde, la misma nota a los dos lados del palo | con puntillo, palo arriba / abajo, en líneas adicionales |
| Grupos | 2 corcheas, 3 corcheas, más de 3 corcheas, 2 semicorcheas, 3 semicorcheas, más de 3 semicorcheas, 1 corchea y 1 semicorchea, corcheas y semicorcheas, fusas y semifusas, otros | líneas gruesas inclinadas hacia arriba / hacia abajo, varias líneas gruesas paralelas, líneas gruesas muy juntas, palos arriba y abajo, entre las dos manos, con alteración, con silencio en medio, que cruza la barra |
| Silencios | redonda o blanca, negra, corchea, semicorchea, fusa o más corta | con puntillo |
| Alteraciones | sostenido, bemol, becuadro, doble sostenido, doble bemol | pequeña, entre paréntesis, dentro de un grupo, en un acorde |
| Puntillos y números | puntillo, doble puntillo, picado (no es puntillo), número de tresillo, número con corchete | |
| Claves | clave de sol, clave de fa | al inicio de línea, en medio de la línea, pequeña |
| Armadura | sostenidos, bemoles, cambio de armadura con becuadros | al inicio de línea, en medio de la línea |
| Notas de adorno | figuras, grupos | con alteración |
| Octavas | 8va, 8vb, 15ma o 15mb | inicio, fin, línea entera dentro del tile |
| Otros | trinos (tr), trinos (zigzag), ligaduras (to ignore), otros | |

- A new subgrupo needs the user's word. A rare case goes to "otros" with a rasgo.
- A note in no grupo is never in Grupos; a grupo never in Figuras sueltas.

### 2.4 The sample

- Files: `aitu-backend/ocr/dataset/granular/` (`categories.yaml` = section 2.3, `samples.jsonl`, `splits.csv`, `reviews.jsonl`); tiles (PNG)
  in `/mnt/ssd2/aimpromptu/ocr/granular/tiles/` (no scan image in git).
- One line of `samples.jsonl`: `id`, `categoria`, `subgrupo`, `rasgos`, `crop` (the pasajes crop it comes from), `tile` (file), `tile_box` (in
  crop pixels), `boxes` (list of `{label, x0, y0, x1, y1}` in tile pixels, plus the fields of that label: pentagrama, place, figure, sign...),
  `source` (`auto` = truth and OCR agree, `haiku`, `user`), `status` (`auto`, `to-review`, `accepted`, `rejected`), `split`.
- Tile: 24 px per staff space (as pasajes), the element plus 1.5 staff spaces of margin, the staff lines of its pentagrama always inside.
- Boxes are **measured on the ink** (the connected ink of the symbol, with the staff lines taken away), never a fixed size: the user wants to
  see the real sizes (small alteraciones, notas de adorno).
- Labels of boxes: `cabeza`, `palo`, `linea-gruesa` (one box per grupo holding all its líneas gruesas), `gancho`, `grupo` (the whole grupo),
  `silencio`, `alteracion`, `puntillo`, `numero`, `corchete`, `clave`, `armadura` (the whole signature) and `signo-armadura` (each sign),
  `octava-numero` (the 8 or 15), `octava-linea` (the dashed line), `trino`.

### 2.5 Splits

- granular is built **only from pasajes `train` and `dev`** (`splits-3.1.csv`: 948 + 154 crops). Pasajes `val` and `test` stay untouched: they
  measure the whole reader at the end (3B.3).
- granular has its own `train` / `val` / `test` (70 / 15 / 15 %), cut by PDF page groups (all samples of one page in one split), stratified by
  subgrupo.

### 2.6 Models and limits

| Work | Model |
|---|---|
| Orchestrator of each phase, error patterns of a detector (a few errors, zoomed) | Opus 5.5 |
| Code: matcher, tile cutter, review page, training | Sonnet 5.5 subagent |
| Labels on images (grupos, silencios), fixed runs | Haiku 5.5 subagent |

- **Opus never labels the dataset** (the user). Opus looks only at a few errors at a time.
- Haiku: **at most 4 subagents at the same time**, about 10 tiles per subagent, a JSON answer. A cap of **60 Haiku subagents per phase**
  (about 600 tiles); above it, stop and ask the user. Report the count of Haiku subagents in every message.
- No OpenCode calls in Phase 3B. GPT-6.2 Sol (low) through `codex exec` (`lab/llm/codex_vision.py`) for the labels, within the 5-hour window (the user, 2026-12-09); Haiku dropped as a labeller.
- Machine: CPU jobs on cores 16-31 with 4 to 6 threads (`taskset -c 16-31`); GPU only through kb-compute (project `aimpromptu`), claimed and
  released by the session; `aitu-backend/src` untouched.

### 2.7 The review page

- A page served by a small Python server on port **8103** (`lab/granular/review.py`), link `http://192.168.0.112:8103/`.
- **A grid of 3 columns**, every image frame of the same size (moderate zoom), one feed; a click opens the tile large, in the dialog of the
  comment. Boxes with lines of 3 px and a short tag (grid: only the main elements; large view: every box). Under an image only the subgrupo
  and, in red below it, the user's comment: nothing over the image (the user, 2026-12-09). Filters: categoría, subgrupo, rasgo, source, status. Each tile shows its boxes in colours by label, with
  the subgrupo written below.
- One click on a tile marks it wrong (red border), a second click adds a short comment; the marks are saved in `reviews.jsonl` at once.
- Order inside a filter: the samples from Haiku first, then random. A count per subgrupo at the top.

### 2.8 The user's gates

| Gate | When | What the user sees |
|---|---|---|
| G1 | after 3B.1.4 (the Haiku pilot on grupos) | 20-30 grupo tiles with Haiku's answer beside the truth, on the review page |
| G2 | end of 3B.1 | the whole granular dataset on the review page |
| G3 | after each detector of 3B.2 | its results on its granular `test`, the errors first |

At a gate the session stops with a short message (the link, the counts, what to look at) and waits.

## 3. Decisions of the user

| Date | Decision | Reason |
|---|---|---|
| 2026-12-08 | Phase 3B starts the OCR again from its base; Phases 3.1, 4 and 5 stay paused in the background | "empezar otra vez desde cero y hacerlo poco a poco y con mis validaciones" |
| 2026-12-08 | A new dataset "granular" beside "pasajes", built from the OCR of today and the pasajes annotations | The prompt |
| 2026-12-08 | Heads, stems and staff lines of the OCR of today are trusted | The prompt |
| 2026-12-08 | Haiku 5.5 labels grupos (pilot of 20-30) and other cases the truth lacks; Opus never calibrates the whole dataset | The prompt |
| 2026-12-08 | Few categorías, the user's list; subgrupos only inside them; Figuras sueltas and Grupos apart; notas de adorno a categoría of its own | The prompt |
| 2026-12-08 | The review page is a grid of 3 columns, filtered by categoría and subgrupo | The prompt |
| 2026-12-08 | One detector per casuística, improved in rounds (errors -> patterns by Opus -> more samples -> train again) | The prompt |
| 2026-12-09 | One `linea-gruesa` box per grupo: all its líneas gruesas, short stubs included | The user's review of the grupo pilot |
| 2026-12-09 | Every head has a palo unless it is a redonda, shares a chord's palo, or is far on ledger lines; a missing palo is an error | The user's review: many visible palos were missed |
| 2026-12-09 | Haiku dropped for labels (grupo pilot 10/25); labels by GPT-6.2 Sol, effort low, through `codex exec`, until the 5-hour window of the plan is used up | The user, after gate G1 |
| 2026-12-09 | Slur and tie pieces that look like silencios are labelled `ligadura` (a subgrupo of Otros) and ignored | The user's look at the silencio pilot: 2 of 30 boxes were ligaduras |
| 2026-12-09 | The user reviews only what needs eyes on the image; text against text is checked by an AI or the orchestrator | The user |
| 2026-12-09 | A palo, a `linea-gruesa` box or a grupo never leaves the system of its compás (the hands share grupos, other líneas never); a palo is one unbroken run of ink from its head, its box centred on the ink | The user's G2 review |
| 2026-12-09 | A red box (`linea-gruesa`) never holds a big white space with líneas gruesas only at its top and bottom (two grupos joined) | The user, hard rule: "no quiero volver a ver este tipo de comportamientos" |
| 2026-12-09 | Fingering digits, tuplet numbers and other text get the label `texto`, found only to be ignored; `tr` and the trino zigzag stay signs; an octava is only the number with its dashed line | The user's G2 review |
| 2026-12-10 | Alteraciones are redone in a session of its own (Opus 5.5): each box whole, centred and tight on its sign, nothing else inside; the rest of granular is liked | The user's second G2 review |
| 2026-12-10 | When a method does not work, stop tuning it: look at the problem as a whole and search the web for other kinds of methods (segmentation and others) | The user, after the beams drawn as shapes worked |
| 2026-12-10 | A línea gruesa belongs to a grupo only if a palo of that grupo comes out of it; a grupo is shared between pentagramas only when palos of both come out of the same líneas gruesas (palos up and down); the pentagramas already found must be used to decide it | The user's G3 review of Grupos: red boxes that took the líneas gruesas of another pentagrama, "inaceptable" |
| 2026-12-10 | Silencios started in parallel with Grupos; each page is cut into líneas and the detectors run on all of them in parallel | The user |
| 2026-12-11 | A number of a tresillo or grupo is given only when it is certain that it belongs to the grupo; unsure = no number | "this numbering task is the most challenging task so I don't want it to become a real blocker" |
| 2026-12-11 | Notas de adorno, Otros and the numbers: OK at G3, the small faults fixed with no new review | The user |
| 2026-12-11 | The next subphases run in parallel, more than before | The user: the Claude subscription has room; speed up |
| 2026-12-13 | Round 3 of Phase 3B.4 on the tuning sets (figuras, puntillos and alteraciones, heads and the frame), no LLM call, then gate G7 | The user, after pasajes val once (163 critical) |
| 2026-12-09 | Palos and grupos are redone by two Opus 5.5 subagents (web research first, Sonnet 5.5 workers for trials, checks with their own eyes), in a new session | The user, after G2 |

## 4. Phase 3B.1: The granular dataset

**Model:** Opus 5.5 (orchestrator). **Depends on:** nothing. **Can run at the same time as:** nothing of 3B.

**Why.** A detector is only as good as its examples. Pasajes holds the right answers as text per crop; granular puts them on boxes, one
casuística per tile, so that each detector learns and is measured on exactly its case.

**Read first:** this plan; [`08-annotation-format.md`](08-annotation-format.md) sections 1 to 11 (the `.ann` format); `aitu-backend/ocr/lab/ocrview/build.py`
(how the OCR of today is run on a crop and its boxes cut); `lab/ocrs/layer1.py`, `layer1_staff.py`, `layer1_stems.py`, `layer1_marks.py`;
`lab/train/align/` (the alignment of truth heads to detections, from Phase 4); `aitu_ocr/annotation/` (parser).

**Tasks:**
- **3B.1.1** `dataset/granular/categories.yaml` from section 2.3, and the sample format of section 2.4 with a validator and tests.
  (subagent: Sonnet 5.5)
- **3B.1.2** The OCR of today on every pasajes `train` and `dev` crop (D3L on the CPU, about 0.4 s a crop, about 8 minutes), its detections
  kept as in `lab/ocrview/`. (subagent: Haiku 5.5 runs the command)
- **3B.1.3** The matcher (`lab/granular/match.py`): for each truth element of a crop, find the OCR's boxes that hold it (heads by pentagrama,
  place and column order; a unit's stem; a grupo = the stems of its units; signs and puntillos beside their head; clefs and armadura in the
  context zone of the línea or at their column). A full match gives a sample with `source auto`; a partial one goes to a list of failures
  with its reason. Categories by source of the label:
  - from the truth and the OCR: Figuras sueltas, Grupos, Alteraciones, Puntillos y números, Claves, Armadura, Notas de adorno, Octavas, trinos;
  - with no truth (the format does not write silencios): Silencios, from candidates on the ink (a blob inside the staff band that is no head,
    stem, beam, sign, clef or text) labelled by Haiku (3B.1.5).
  Tests on 10 hand-picked crops. (subagent: Sonnet 5.5)
- **3B.1.4** The Haiku pilot on grupos: 25 tiles of predicted grupos, varied (the matcher's failures first: grupos joined across silencios,
  steep and close líneas gruesas, palos arriba y abajo, between the two manos). Haiku sees the clean tile and the same tile with the stems
  numbered, and answers in JSON: the real grupos (which stems) and the figure of each note. The orchestrator compares with the truth and writes
  Haiku's accuracy. **Gate G1.** (parallel: up to 4 Haiku 5.5 subagents)
- **3B.1.5** The Haiku labels at scale, only where code cannot decide: the grupos the matcher failed (if G1 shows Haiku is right in at least
  9 of 10 cases; else those grupos go to the user's review as `to-review`), and the silencio candidates (a pilot of 30 first, the same rule).
  A Haiku answer that contradicts the truth is never accepted alone: it becomes `to-review`. (parallel: up to 4 Haiku 5.5 subagents, cap of
  section 2.6)
- **3B.1.6** Tiles and splits: cut every sample (section 2.4), measure the boxes on the ink, set the rasgos by code (slope of the líneas gruesas,
  gap between them, stems up and down, sizes against the head size of the línea), the splits of section 2.5. Target per subgrupo: up to 200
  train, 30 val, 30 test; a subgrupo under 30 samples is listed with its count, and the generator of synthetic crops (`aitu_ocr/synth/`) is
  proposed for it in 3B.2, not used here. (subagent: Sonnet 5.5)
- **3B.1.7** The review page of section 2.7. (subagent: Sonnet 5.5)
- **3B.1.8** The orchestrator's check: 5 tiles per subgrupo, zoomed, boxes against the image; a subgrupo with a wrong tile is checked again
  after the fix. Then **gate G2**: the user reviews; every mark of the user is applied (a wrong sample fixed or rejected, a pattern of marks
  fixed in the code and the subgrupo built again), and the dataset is frozen as granular 1.

**Done when:** granular 1 exists with its counts per categoría and subgrupo, every sample passes the validator, and the user has given the OK
on the review page (G2).

## 5. Phase 3B.2: One detector per casuística

**Model:** Opus 5.5 (orchestrator). **Depends on:** 3B.1 and the user's OK at G2. **Can run at the same time as:** nothing.

**Why.** The OCR of today fails most on figures and grupos (509 wrong figures in 90 of 243 pasajes val crops) and has no detector of its own
for silencios, armaduras, octavas and trinos. A small detector per casuística, measured on its own granular set, shows exactly where it fails.

**Read first:** this plan; `08-implementation-phase-3B.1.md`; `dataset/granular/`; `lab/train/dense/` (the network D3L comes from, and how it
trains); `aitu_ocr/synth/` (synthetic crops); [`08-implementation-subphase-3.1.4.md`](08-implementation-subphase-3.1.4.md) sections 4 to 7
(how heads reached 0.991).

**Order of the detectors** (the weakest first): Grupos (líneas gruesas, members, figures), Silencios, Claves and Armadura, Octavas,
Alteraciones and Puntillos y números, Figuras sueltas, Notas de adorno, Otros.

**Tasks (the same loop for each detector):**
- **3B.2.1** The first version: a small detector of the boxes of its categoría, trained on granular `train` (GPU through kb-compute), with
  the same licence rules as the networks of Phase 4 (own code, no pretrained weights). Measure on granular `val`: precision and recall per
  label and per subgrupo, box overlap, and time per tile. (subagent: Sonnet 5.5)
- **3B.2.2** Does it generalise: run it on pasajes `train` and `dev` crops that are not in granular; where the truth can say right or wrong,
  count the errors; draw 30 of its detections on the viewer for the orchestrator.
- **3B.2.3** The round: Opus (the orchestrator) looks at up to 10 errors, zoomed, and names the patterns (for example "two líneas gruesas
  2 px apart read as one"). Add samples of that pattern (from pasajes by the matcher, from Haiku within the cap, or synthetic), train again,
  measure on the same `val`. One line per round in the notes: pattern, samples added, numbers before and after.
- **3B.2.4** Stop a detector when its granular `val` has precision and recall of 0.99 or more on every subgrupo with at least 30 samples, or
  after three rounds with no gain; then measure it once on granular `test`. **Gate G3**: the user sees its results, the errors first.
- **3B.2.5** The viewer of `lab/ocrview/` gets one layer per new detector, so that the user can compare it with the OCR of today on pasajes.

**Done when:** every detector of the order above has its numbers on granular `test` and the user's OK at G3; the notes list what each one
still fails and why.

## 6. Phase 3B.3: The reader from the detectors, and the LLM as a checker

The idea of the user: code turns the detections into the annotation (pitch from place and clave, figure from palo, ganchos and líneas gruesas, grupos
from the grupo detector, silencios removed); then an LLM receives the línea and zoomed patches with the boxes and the proposed notes, and only
corrects small things.

| Subphase | Title | Folder it owns | Depends on |
|---|---|---|---|
| 3B.3.1 | One pass of all the detectors (the **scene**) | `lab/granular/scene/`, `lab/ocrview/`, `lab/granular/det/` | nothing |
| 3B.3.2 | The reader: scene -> annotation | `lab/granular/reader/` | nothing to start (perfect scenes); the real scenes of 3B.3.1 later |
| 3B.3.3 | The musical checks: annotation -> doubts | `lab/granular/checks/` | nothing |
| 3B.3.4 | The LLM as a checker: image + annotation -> corrections | `lab/granular/checker/` | nothing to start (truths with planted errors); the reader of 3B.3.2 later |
| 3B.3.5 | All together, measured on pasajes `val`, and the user's gate G4 | all | 3B.3.1 to 3B.3.4 |

### 6.0 Rules for the four sessions at once
- The user (2026-12-11) asked for more parallel work: 3B.3.1 to 3B.3.4 run at the same time, one session (Opus 5.5) each, **in the same folder and branch**, with up to three Sonnet 5.5 subagents each. A wider fan-out
  needs the user's word.
- **Edit only the folder you own** (table above), your tests `ocr/tests/test_granular_<scene|reader|checks|checker>*.py`, your notes `08-implementation-phase-3B.3.N.md` and your lines of the checklist. Import the rest.
  A fault in another session's folder: tell that session (SendMessage) or write it in your notes.
- **Images.** The detectors never saw the 190 crops (169 líneas) of granular `val`: tune and measure there. Granular `test` (187 crops) and pasajes `val` are read once, by 3B.3.5 only. Pasajes `test` is never opened.
  Granular `train` crops were seen by the detectors: use them for examples, never for a number.
- **Metric**: `aitu_ocr/metrics` (accuracy / accuracy intra-muestra / accuracy notas, critical differences only). The number to beat on pasajes `val`: 0.896 / 0.988 / 0.983 (GPT-6.2 Sol v3 with the post step, 3.1.2).
- **GPU**: the claim of kb-compute is shared (project `aimpromptu`): renew it when you need it, never release it while another session works. 4 GB a process. **CPU**: 3B.3.1 cores 16-22, 3B.3.2 23-25, 3B.3.3 26-28, 3B.3.4
  29-31, 3 threads each; `sensors | grep Package` first, wait at 85 C or more. Never `pkill`.
- No OpenCode. Opus never labels the dataset. GPT-6.2 Sol only through `lab/granular/sol.py` and its limit. `aitu-backend/src` untouched. `dataset/granular/` frozen.
- Commit only your own paths at the end (`git commit -- <paths>`). No push.

### 6.1 Subphase 3B.3.1: one pass of all the detectors (the scene)
**Read first:** `lab/granular/det/README.md` (the contracts), `08-implementation-phase-3B.2.md`, `08-implementation-phase-3B.2-b.md`, `lab/granular/det/lineas.py`.
- **3B.3.1.0** First, alone: look at the working tree and commit Phase 3B.2 (its first session is closed; ignore the loose `aitu-backend/*.png`). Say in the notes that the user's review of Octavas and of Alteraciones is left.
- **3B.3.1.1** **In the first hour, because 3B.3.2 waits for it**: `lab/granular/scene/README.md` (the JSON of a scene) and a first, simple `Scene().read(img, staffs)` that calls every detector and puts the outputs together;
  the scenes of the 190 crops and 169 líneas of granular `val`, and of the `train` crops, saved in `/mnt/ssd2/aimpromptu/ocr/granular/scene/`. The scene also has the pentagramas and the compases (bar lines) of the Phase 1
  segmenter: there is no detector of bar lines, and a missing bar line is a critical error, so measure them too.
- **3B.3.1.2** Conflicts, solved in one place: every printed mark has one owner. Notas de adorno take their heads out of Grupos and Figuras sueltas (`grupos_de_adorno`, `figuras_de_adorno`; `in_time` ones stay normal notes); the
  signs of an armadura are no alteración; the dot of a silencio or of an octava is no puntillo; a digit of an octava is no number; a head in no grupo, figura nor adorno is listed as `orphan`, never lost in silence.
- **3B.3.1.3** Speed: Grupos runs up to 4 times on a línea today (once per detector that needs its heads, at two scales): run it once per scale and share. Notas de adorno take 5.5 s a línea, Puntillos 1.6 s, the rest 0.1 to 0.2 s.
  Target: 1.5 s a línea or less, líneas and pages in parallel.
- **3B.3.1.4** The viewer layers of 3B.2.5 in `lab/ocrview/`, read from the scene.
- The runs to load: Grupos `g234`; Silencios `r3,r5,r6`; Claves `r3` + `r4`; Octavas `final`; Alteraciones `r2`; Figuras `f4a,f4b,f4c` with `g234`; Puntillos `p2` with digits `d2` and numclf `c2`; Adornos tip `a1`; Otros `r3,r3s5,r3s6`
  (its default is an older run). Always pass the segmenter's staffs: `find_staffs` is not reliable.

### 6.2 Subphase 3B.3.2: the reader
**Read first:** `08-annotation-format.md`; `lab/granular/det/README.md`; `lab/ocrs/baseline07_ann.py` (a page record -> the annotation of a crop: columns, voices, context line; the closest code) and `lab/ocrs/layer1_asm.py`.
- **3B.3.2.1** The measure and **perfect scenes**: the truth of the granular crops, with the boxes of `/mnt/ssd2/aimpromptu/ocr/granular/match/`, written as a scene. A reader that is right gives the truth back: this separates the faults
  of the reader from the faults of the detectors. Agree on the JSON with 3B.3.1 in the first hour (its README is the contract).
- **3B.3.2.2** The reader: pitch (place, clave in force, armadura, alteración, octava), figure (grupo, figura, puntillos), columns across the hands, voices, notas de adorno, trinos, numbers, clef and armadura changes, bar lines.
- **3B.3.2.3** On perfect scenes until the accuracy is 0.98 or more; then on the real scenes of granular `val`: every difference drawn and counted as "detector" or "reader", the reader's fixed, the detector's listed for 3B.3.1.
- Known: both hands always carry the same armadura (when the counts differ, one corrects the other); the note of an alteración is its nearest head in pixels, not a computed place; a number of a grupo is given only when it is sure.

### 6.3 Subphase 3B.3.3: the musical checks
**Read first:** `08-annotation-format.md`; `08-implementation-subphase-3.1.4.md` sections 3 and 5 (`layer1_check.py`: a weak duration check, why); `lab/llmview/rules_rank.py`.
- Code, no image, no network: an annotation in, a list of doubts out: `{"column", "pentagrama", "kind", "why", "fix" or null, "sure": true|false}`. Examples: the durations of the two hands of a compás do not agree; a grupo that fills no
  whole beat; a note far from its neighbours (a lost octava or a wrong clave); two notes on one place; a column with too many heads for a hand; an alteración that repeats the armadura; a number that its grupo does not need.
- Measure on the truths of granular `train` + `val`: **false alarms** (a check that fires on more than 2 % of right compases is `sure: false`) and, on truths with planted errors (one at a time: figure, place, alteración, clave,
  puntillo, lost note, extra note), **what it finds**. A fix is applied with no LLM only when it is right 99 times of 100 there.
- The planted errors are a tool for 3B.3.4 too: write them first (`checks/plant.py`), with frequencies like those of `08-implementation-subphase-3.1.3.md`.

### 6.4 Subphase 3B.3.4: the LLM as a checker
**Read first:** `08-implementation-subphase-3.1.2.md` and `3.1.3.md` (what helped and what did not: a 2x tile per pentagrama helped; geometry text and edits over a bad reading did not, because the edits kept the bad
reading's errors); `lab/llmview/` (`edits.py`, `inputs.py`, `post.py`); `lab/granular/sol.py`.
- The LLM gets: the línea, one zoomed patch per compás and pentagrama with the boxes, the proposed notes and the doubts of 3B.3.3. It answers **only with small corrections** (a closed list: change a place, a figure, an alteración, add or
  remove a note), or "nothing". Each correction names its box. Code applies it and refuses what is not on the list.
- Start on truths with planted errors (own simple ones, then `checks/plant.py`), 30 crops of granular `val`: count **errors fixed** and **right things broken**. A checker that breaks more than it fixes is not kept. Compare GPT-6.2 Sol (low)
  and Sonnet 5.5; then one full compás against one doubt at a time.
- Then on the reader's real annotations of granular `val`, as soon as 3B.3.2 has them.

### 6.5 Subphase 3B.3.5: all together (one session, after the four)
- **Read first:** `08-implementation-phase-3B.3.1.md` section 6 (the scene to use: version `scene-4`; the fast run `lab.granular.scene.run --workers 1 --pages-in-flight 3 --helpers 5`, 1.2 s a línea;
  a big línea may need `--pages-in-flight 1 --worker-gpu-mb 6000`) and the notes of 3B.3.2 to 3B.3.4. Granular `test` and pasajes `val` scenes are written only by this subphase, each once.
- Scene -> reader -> checks -> checker on granular `val`: what each step gains and costs (time, calls); then once on granular `test`; then **once on pasajes `val`**, against 0.896 / 0.988 / 0.983.
- **Gate G4**: the user sees the result on a viewer page: the línea, the notes read, the errors first.

## 7. Phase 3B.4: the faults of G4, and a rendering that keeps the original's spacing

Prompt: [`08-phase3B.4-prompt.md`](08-phase3B.4-prompt.md) (the user's words, verbatim, sections 4.1 to 4.3; the families of faults, section 3). Written by the 3B.4 orchestrator on 2026-12-12.
Sections 1, 2 and 6.0 still apply, with the changes of 7.1.

| Subphase | Family of faults | Owner | Folders it owns (edit only these) | Cores |
|---|---|---|---|---|
| 3B.4.0 | The shared base | orchestrator + 1 Sonnet 5.5 | `lab/granular/base4/`, `lab/granular/rules/`, `scene/crop.py` (split `pdev`) | 16-17 |
| 3B.4.1 | Pentagramas, and crops made wrong | Opus 5.5 supervisor | `lab/granular/fix/pentagramas/`, `fix/crops/` | 18-19 |
| 3B.4.2 | Invented notas de adorno, small notes, silencios de fusa | Opus 5.5 supervisor | `lab/granular/det/adornos/`, `det/silencios/`, `det/puntillos/`, `fix/adornos/` | 20-21 |
| 3B.4.3 | Dense passages: zoom | Opus 5.5 supervisor | `lab/granular/fix/zoom/` | 22-23 |
| 3B.4.4 | Grupos and palos | Opus 5.5 supervisor | `lab/granular/det/grupos/`, `det/figuras/`, `fix/grupos/` | 24-25 |
| 3B.4.5 | A head at a wrong place on a clean print | Opus 5.5 supervisor | `lab/granular/scene/` (but `crop.py`), `lab/granular/reader/`, `fix/place/` | 26-27 |
| 3B.4.6 | The spacing of the rendering | Opus 5.5 supervisor | `aitu_ocr/drawing.py`, `aitu_ocr/diff_drawing.py`, `aitu_ocr/second_pass/`, `src/aitu_backend/sheet/engrave/` (opt-in only, 7.1), `lab/granular/full/g4.py`, `fix/spacing/` | 28-31 |
| 3B.4.7 | All together, and gate G5 | orchestrator + Sonnet 5.5 | all | 16-31 |

3B.4.0 and 3B.4.1 to 3B.4.6 start at once; 3B.4.7 after the six supervisors report.

### 7.1 Rules for this phase
- **Roles.** The orchestrator (Opus 5.5) plans, starts the supervisors, checks their reports with its own command and picture, merges, and is the only one who talks to the user. A **supervisor** (Opus 5.5) owns
  one family: it studies the cases (zoomed drawings, with its own eyes), finds the cause, searches the web for other kinds of methods when a method keeps failing ("change method, don't tune"), gives the code
  and the calibration trials to **Sonnet 5.5 workers** (at most 2 at the same time per supervisor), checks their results itself, and reports to the orchestrator. No Haiku, no Opus worker, no OpenCode, no GPT-6.2 Sol.
- **Folders.** Edit only the folders of your row, your tests `ocr/tests/test_granular_fix_<family>*.py` (3B.4.6: also `test_drawing*.py`, `test_diff_drawing*.py` and the engine tests in `aitu-backend/tests/`),
  your notes `08-implementation-phase-3B.4.N.md`. Import the rest. A fault in another family's folder: `SendMessage` to `main` (the orchestrator), never an edit.
- **A change of the scene is a post hoc step** in your own folder: `scene JSON in -> scene JSON out` (as `scene/ledger_posthoc.py` of 3B.3.5), or for 3B.4.1 `staffs in -> staffs out` before the scene,
  or for 3B.4.3 a scene of a línea built from tiles. Each step has a switch and is measured alone against the base of 3B.4.0. The shared scenes are promoted only by the orchestrator in 3B.4.7 (`scene-6`).
  Trials go to `/mnt/ssd2/aimpromptu/ocr/granular/fix/<family>/`.
- **Sets.** Tune and measure on granular `val` (190 crops) and granular `train` (examples, and a number with "train" next to it); for a pasajes-like number, pasajes `dev` (`pdev`, 3B.4.0; give the number on its
  crops whose pages are not in granular train too). The user's crops of the prompt are pasajes `val`: look at their existing images and readings to understand the family (`/mnt/ssd2/aimpromptu/ocr/granular/full/pval/`,
  the G4 page); never tune on them one by one, never write a new pval scene or measure. Granular `test` and pasajes `test` are not opened.
- **The measure** of each change: the reader's measure (`aitu_ocr.metrics.aggregate`, accuracy / intra-muestra / notas, critical rows) on the readings **without the LLM checker** (no Sonnet calls for
  readings until 3B.4.7), against the base, and the count of crops better / worse. A change that makes one row worse says why.
- **Every hard rule of the user becomes a code check** (`fix/<family>/rules.py`: `check(scene, reading, boxes) -> [violation]`, collected by `lab/granular/rules/` of 3B.4.0) run on all outputs of each new
  tool before a result is reported. The rules of this phase:
  1. Five parallel staff lines in the línea are a pentagrama of the scene (3B.4.1).
  2. A crop that cuts a pentagrama or a grupo is listed and left out of every measure (3B.4.1).
  3. No nota de adorno without a small head clearly printed; no adorno box on a silencio (3B.4.2).
  4. A puntillo belongs to a head of its own pentagrama and of its own size (small with small); a puntillo is never drawn over another head (3B.4.2, 3B.4.6).
  5. A head between two members of a grupo, in a pentagrama where only that grupo stands at that x, belongs to the grupo even with a faint palo (3B.4.4).
  6. Chords joined by the same líneas gruesas are in one grupo (3B.4.4).
  7. In the rendering, the x order of the columns is the original's, and the spans and gaps keep the original's proportions within the limits of 7.8 (3B.4.6).
- **Machine.** CPU: your cores (table), 3 threads (`taskset -c <cores>`), `sensors | grep Package` before a long job, wait at 85 C. GPU: one process per supervisor at a time, 4 GB at most, only with 6 GB free
  (`nvidia-smi`); the kb-compute claim (project `aimpromptu`) is shared: renew it when you need it, never release it (the orchestrator releases at the end). Never `pkill`; stop only your own PIDs.
- **`aitu-backend/src`**: only 3B.4.6, only `sheet/engrave/`, only as an option that is off by default (with it off, every engine test passes and the SVG is byte for byte the same on 50 annotations). Before
  each edit there, check the full process list: if the app's backend runs, write to `main` and wait.
- **Reports to the orchestrator**: what was measured and what was assumed, the numbers before / after, the paths, the rule checks and their counts, the pictures looked at, what failed. No commits; the
  orchestrator commits each family's paths (`git commit -- <paths>`). No push.

### 7.2 Subphase 3B.4.0: the shared base (orchestrator)
- `scene-5` (the ledger rule of 3B.3.5) on granular `val` and `train` as the base scenes; `scene/crop.py` gets the split `pdev` (pasajes dev, `splits-3.1.csv`: 154 crops); the scenes of pdev (`scene-5`) and the
  OCR of today for them; the readings; the measures (reader, per crop, and the bench on pdev); which pdev crops come from pages of granular train.
- `lab/granular/rules/`: the runner of the rule checks (each family's `rules.py`), run on the base: the count per rule is the base of each family.
- Output: `/mnt/ssd2/aimpromptu/ocr/granular/base4/` (`{gval,gtrain,pdev}/` scenes, readings, boxes, `measure.md`), the paths in `08-implementation-phase-3B.4.md`. The supervisors start before it ends: they
  begin with the study of the cases, and with the `scene-4` readings of 3B.3.5 when they need a number at once.

### 7.3 Subphase 3B.4.1: pentagramas, and crops made wrong
- A **pentagrama detector**: a box over every set of five parallel staff lines of the línea (small ones, ossias, an extra staff under the piano with a title as "a)"), beside the segmenter's staffs, and the
  staffs given to the scene. Measure: pentagramas found / missed / extra on granular val, train and pdev (truth: the `.ann` counts of pentagramas), then the reader on the crops with an extra pentagrama.
- **Crops made wrong**: by code over all pasajes crops (train, dev, val, test: only the images and the crop boxes, never the truths of test): a crop whose border cuts a pentagrama (fewer than five lines inside,
  or the ink of a staff line or of heads touching the top or bottom edge) or a grupo. Output: `fix/crops/bad-crops.csv` (crop, split, what is cut, who made it: the Phase 1 segmenter of líneas or the crop tool
  of the dataset, from the crop records). These crops leave every measure (a filter the measures and the bench read). A short report and a page of the flagged crops for the user (3B.4.7).

### 7.4 Subphase 3B.4.2: invented notas de adorno, small notes, silencios de fusa
- Find why notas de adorno appear where none is printed (on the G4 readings, gval and train): a silencio de fusa missed and read as adorno, a small mark, an alteración, a beam of another grupo. Fix it in the
  detector or with a post hoc filter; an adorno needs a small head the detectors see clearly (rule 3). The silencio detector is measured on fusas and shorter, which are the confusion.
- Small notes read wrong: the place of a small head (the small head's own centre and staff lines, not the big head's rules), and the puntillos: a puntillo goes to the head of its pentagrama and size (rule 4).
- Measure: invented adorno heads (extra note rows in adornos) and wrong adorno places, before / after, on gval, train and pdev.

### 7.5 Subphase 3B.4.3: dense passages: zoom
- Where small notes and many líneas gruesas crowd (a density measure from the scene: heads and beam ink per staff space), run the detectors on **enlarged tiles with an overlap** (keep the context, enlarge the
  dense parts), map the boxes back to the línea and merge the duplicates in the overlap. Grupos and subgrupos inside adorno grupos (the count of líneas gruesas of each member: fusas read as semicorcheas).
- Measure: figure rows of adorno grupos and of dense grupos, before / after; time per línea (the zoom runs only on dense parts).

### 7.6 Subphase 3B.4.4: grupos and palos
- Palos are a hint, not a law: a head between two members of a grupo, in a pentagrama where only that grupo stands, belongs to it even when its palo is faint (rule 5); infer the faint palo from the beam and the
  head. Chords joined by the same líneas gruesas are in one grupo (rule 6).
- Measure: the grupo rows (figure, missing / extra member) on gval, train and pdev; heads left out of a grupo (`orphan`) before / after.

### 7.7 Subphase 3B.4.5: a head at a wrong place on a clean print
- On clean prints the heads and staff lines are right in every benchmark, so the wrong place comes from a later step. Trace each wrong-place row of gval, train and pdev step by step (scene place, clave in force,
  ledger lines, octava, the reader, the checker's corrections in 3B.3.5's final readings) and count the causes; fix the main ones at their step.
- Measure: place rows (critical "nota" differences with the right figure), before / after, by cause.

### 7.8 Subphase 3B.4.6: the spacing of the rendering
- Carry the x of each column (the heads that stand on one vertical, both hands), of each grupo (its box) and of each silencio from the scene into the reading's side file (a `<crop>.layout.json` beside the
  `.ann`, built from the reader's `boxes.json` and the scene; the `.ann` format does not change).
- The drawing (second pass and engine, an option off by default) places the columns at the original's relative x: the distance between one vertical set of heads and the next, in both hands, scaled to the
  engine's staff space; a grupo keeps its span and its members' relative x (not equidistant when a silencio or a chord pushes one); an adorno grupo is placed by the middle of its box, not note by note; the gap
  between the last adorno note and the next big note is kept. The engine still adds room only where glyphs would touch.
- **Check by OCR**: run our OCR on our own rendering (PNG at the crop's staff space) and compare its head x with the original's (after the scale): the error per crop (mean and max, in staff spaces) and the
  columns out of order; a rendering whose positions differ shows a rendering error (rule 7: no column out of order; mean error at most 0.5 staff space, the limit to be set from the base).
- Measure on gval and pdev (from the base readings): the position error before (today's engine spacing) and after. The G4 page shows the original above the new drawing at the same scale.

### 7.9 Subphase 3B.4.7: all together, and gate G5 (orchestrator)
- `scene-6` = `scene-5` + the post hoc steps of 3B.4.1 to 3B.4.5 that each made the measure better, in the order: staffs, zoom, adornos, grupos, place. The reader, the checker best-v2 (Sonnet 5.5) and the same-head
  fix on gval and pdev; every rule check on all outputs (0 violations, or the list).
- **Gate G5**: a page with marks (port 8104) with the user's own kinds of faults on gval and pdev crops: the original above the new drawing (3B.4.6), the errors first, the bad crops apart. One line on what to look at.
- A new measure of pasajes val (scene, reader, checker, the same crops less the bad crops) only with the user's word, once.


### 7.10 Round 2: the faults of gate G5 (2026-12-13)
The user at G5 (marks in `/mnt/ssd2/aimpromptu/ocr/granular/full/g4-reviews.jsonl`, page `g5-final`): "en general, está muy bien", but grupos and subgrupos are the main worry, adornos need a zoom, and some smaller cases matter. **Only critical differences (red) matter; minor ones (orange) are not a target.** The 3 bad crops are confirmed. Pasajes val is measured again **only after this round**, with **at most about 50 LLM calls** (the user's subscription).

| Subphase | Family of faults (the user's crops: gval / pdev, tuning sets) | Owner | Folders it owns | Cores |
|---|---|---|---|---|
| 3B.4.8 | **Grupos and subgrupos**: one grupo holds members of different figures (a corchea then two semicorcheas; one semicorchea then a subgrupo of fusas; three subgrupos of semicorcheas); a staff line taken for an extra línea gruesa (chopin preludes p0041 l2 c1; beethoven sonatas_32 p0213 l5 c1; chopin piano_concerto_1 p0039 l3 c4; rachmaninoff nocturnes p0009 l1 c1) | Opus 5.5 supervisor | `det/grupos/`, `fix/grupos/`, `fix/subgrupos/` (new) | 18-21 |
| 3B.4.9 | **Notas de adorno with zoom**: the gancho of an adorno corchea and the thin líneas gruesas of a small adorno grupo are missed (chopin variations p0010 l3 c2; liszt rhapsodies_ii p0014 l6 c9; chopin sonatas p0072 l5 c5): run the adorno and figura detectors on enlarged tiles of the small notes | Opus 5.5 supervisor | `det/adornos/`, `fix/adornos/`, `fix/zoom/` | 22-25 |
| 3B.4.10 | **Smaller cases**: two heads of a second fused in a chord, one missed (rachmaninoff sonatas p0107 l3 c3); an alteración under or over a trino, arpegio or turn symbol belongs to that ornament, not to the next note (beethoven piano_compositions_ii p0046 l5 c2); the spacing of the last notes of a passage (chopin sonatas p0072 l3 c2) | Opus 5.5 supervisor | `det/figuras/` (head boxes), `det/otros/`, `reader/`, `fix/heads/`, `fix/ornament/` (new), `aitu_ocr/drawing.py`, `fix/spacing/` | 26-29 |
| 3B.4.11 | All together again (scene-7), gate G6, then pasajes val once with at most about 50 checker calls | orchestrator + Sonnet 5.5 | all | 16-31 |

- **The base of round 2** is scene-6 (reader only): `/mnt/ssd2/aimpromptu/ocr/granular/scene6/<set>/` (gval 43, gtrain 322, pdev 75 critical rows). A new step is a post hoc step after the scene-6 chain (or a change of a detector behind a switch), measured against scene-6 on gval, gtrain and pdev: **critical rows**, crops better / worse. The rules of 7.1 still apply (owned folders, rule checks for every new hard rule, no pval, no LLM, 2 Sonnet workers at most per supervisor).
- The hard rules of round 2, as code checks: (8) a member's figure comes from its own líneas gruesas, never from the rest of its grupo; a staff line is never a línea gruesa; (9) an adorno corchea with a visible gancho is a corchea; (10) two heads of a second in a chord are two heads; (11) an alteración under or over an ornament sign does not change the next note.
- **3B.4.11, pasajes val with about 50 calls**: scene-7 and the reader on all pval crops (the write-once guard with `--again` and the user's word of 2026-12-13); the checker only on at most 50 crops chosen by code (the crops with sure doubts of 3B.3.3 or with critical rule violations), no verify calls beyond that budget.

### 7.11 Round 3: the critical rows left after round 2 (2026-12-13)
After pasajes val once (276 -> 163 critical; notas 0.9726, below GPT-6.2 Sol v3's 0.983), **the user chose round 3 on the tuning sets** (2026-12-13): the critical rows that scene-7 still has, on granular val, granular train and pasajes dev only, with **no LLM call**; then gate G7 with the user's review. Pasajes val is not measured again in this round.

| Subphase | Family (critical rows of scene-7: gval / gtrain / pdev) | Owner | Folders it owns | Cores |
|---|---|---|---|---|
| 3B.4.12 | **Figuras**: a wrong figure (9 / 100 / 20), in grupos and loose notes (ganchos, hollow or filled heads, chords that share a palo, second voices); the subgrupo case left (chopin variations p0010 l3 c2) | Opus 5.5 supervisor | `det/figuras/`, `det/grupos/`, `fix/grupos/`, `fix/subgrupos/`, `fix/zoom/`, `fix/figuras/` (new) | 18-21 |
| 3B.4.13 | **Puntillos and alteraciones**: puntillos (5 / 52 / 7) and signs (7 / 50 / 15): a dot or a sign missed, added or given to the wrong head, and the reader's rules of signs (armadura, a sign that lasts to the bar, naturals) | Opus 5.5 supervisor | `det/puntillos/`, `det/alteraciones/`, `signnet/`, `reader/`, `fix/ornament/`, `fix/signs/` (new), `fix/puntillos/` (new) | 22-25 |
| 3B.4.14 | **Heads missing or extra, and the frame**: heads (7 / 68 / 20), octavas (3 / 19 / 4), bar lines (2 / 8 / 2), claves (1 / 5 / 1), armaduras (1 / 6 / 1) | Opus 5.5 supervisor | `det/otros/`, `det/octavas/`, `det/claves/`, `det/silencios/`, `det/adornos/`, `fix/heads/`, `fix/adornos/`, `fix/pentagramas/`, `fix/place/`, `fix/crops/`, `scene/` (but `crop.py`; behind a switch), `fix/frame/` (new) | 26-29 |
| 3B.4.15 | All together (scene-8), every rule check, gate G7 | orchestrator + Sonnet 5.5 | all | 16-31 |

- **The base of round 3** is scene-7, reader only: `/mnt/ssd2/aimpromptu/ocr/granular/scene7/<set>/` (gval 35, gtrain 308, pdev 70 critical). A step is measured with `lab.granular.scene7.run7` (scene-7 scenes -> step -> reader -> measure against scene-7's readings, crops better / worse, rule checks; with no step it gives scene-7 again, checked on gval). The rules of 7.1 and 7.10 still apply (owned folders, rule checks for every hard rule, no pval, no gtest, no LLM, 2 Sonnet workers at most per supervisor, only critical rows matter).
- First task of each supervisor: trace every critical row of its family on the three sets to its cause (`reader/causes.py`: detector, reader, or the truth), count the causes, and fix the main ones as a general method.
- A rule of music notation that the reader breaks becomes a code check like the user's hard rules (for example: a sign lasts to the end of its compás, on its own place and pentagrama only).
- A fault of another family's folder: `SendMessage` to the orchestrator. Changes of `reader/` asked by 3B.4.12 or 3B.4.14 go through 3B.4.13.
- **3B.4.15**: scene-8 = scene-7 + the steps that made the measure better, every rule check on all outputs, then the G7 page (port 8104) with the critical rows first; the readings with the LLM checker on at most about 50 crops chosen by code use only stored answers (no new call). The rule modules learn a list of image roots (owed from 3B.4.11).

### 7.12 Round 4: the user's review of gate G7 (2026-12-13)
The user's review of G7 ("everything else is fine") gave new rules for the measure and two families of faults.

**The measure (orchestrator, done before the families start; `aitu_ocr/metrics/compare.py`):**
- A ligadura (`~`) is never a difference, not even minor, and plays no part in pairing heads.
- A puntillo is a minor difference (a missing dot is not critical).
- A hollow head inside a grupo of corcheas or shorter is written as a filled head of the grupo: a hollow stem against the grupo's stem of the same head is no difference.
- Critical, as before: a head missing or extra, a head at another place, a sign, a figure (but the cases above), a clef, an armadura, an octava line missing or extra, a bar line missing, extra or moved. Minor: puntillo, size (small or adorno), column, grupo, stems, tremolo, a bar kind, an octava line moved, trinos, tuplet numbers.
- With these rules scene-7 -> scene-8 is gval 30 -> 21, gtrain 256 -> 170, pdev 63 -> 43 critical (it was 35 -> 26, 308 -> 190, 70 -> 44). Re-measured in `/mnt/ssd2/aimpromptu/ocr/granular/round4/remeasure/`.

| Subphase | Family | Owner | Folders it owns | Cores |
|---|---|---|---|---|
| 3B.4.16 | **Small notes and dense passages**: small notes (`sm`) and notas de adorno (`gr`) read as normal, from the size of the head against the staff space, the other heads of the crop and the density; a zoom of the zone told that its heads are small; the place and the sign of each head in a dense run (semicorcheas to semifusas); heads that belong to two grupos (interlaced beams). Cases of the user: liszt rhapsodies p0114 l1 c1, chopin etudes p0095 l5 c1 | Opus 5.5 supervisor (the user asked for a specialist) | `det/adornos/`, `det/figuras/`, `det/grupos/`, `det/puntillos/`, `det/alteraciones/`, `signnet/`, `fix/adornos/`, `fix/zoom/`, `fix/heads/`, `fix/grupos/`, `fix/subgrupos/`, `fix/figuras/`, `fix/signs/`, `fix/small/` (new), `reader/` (behind switches) | 22-25 |
| 3B.4.17 | **Alignment and the symmetry of grupos**: an alteración never moves its chord sideways; the heads of a grupo printed at equal distances keep equal distances; a chord stays aligned with what sounds with it on the other pentagrama. Case of the user: chopin variations p0016 l3 c1 (La, Sol, Fa# equally spaced, read with La and Sol close; a double sharp in the left hand under them) | Opus 5.5 supervisor (the user asked for a specialist) | `fix/spacing/`, `fix/columns/` (new), `aitu_ocr/drawing.py` (behind a switch); a change of `reader/` goes as a diff to the orchestrator | 26-29 |
| 3B.4.18 | All together (scene-9), the G8 page (no ligadura rows, the grupo rows of a crop in one line, beams not coloured), gate G8. Built 2026-12-13: critical gval 20, gtrain 140, pdev 22; G8 waits for the user | orchestrator + Sonnet 5.5 | all | 16-21 |

- **The base of round 4** is scene-8: `/mnt/ssd2/aimpromptu/ocr/granular/scene8/<set>/final/` (gval 21, gtrain 170, pdev 43 critical with the new measure). A step is measured with `lab.granular.scene8.run8` (scene-8 scenes -> step -> reader with the switches of 3B.4.13 on -> measure against scene-8's readings; with no step it gives scene-8 again, checked on gval and pdev).
- Only the critical rows count, but for 3B.4.16 the size rows (`head:size`, `adorno`) of small notes are a second target: the user wants small notes read as small.
- The rules of 7.1, 7.10 and 7.11 still apply (owned folders, rule checks for every hard rule and every music rule the reader breaks, no pval, no gtest, no LLM call, at most 2 Sonnet workers per supervisor).

## 8. Change log

| Date | Phase | Change |
|---|---|---|
| 2026-12-08 | plan | Written from `08-phase3B-prompt.md` |
| 2026-12-09 | 3B.1 | Section 2.4: one `linea-gruesa` box per grupo (no box per segment); the palo rule (the user, G1 review) |
| 2026-12-09 | 3B.1 | Section 2.6 and 3B.1.5: labels by GPT-6.2 Sol (low) instead of Haiku, within the 5-hour window (the user, after G1) |
| 2026-12-09 | 3B.1 | G2 first pass: palos and grupos to be redone (system isolation, strict palos), text as `texto`, octava pack; handed off to a new session (notes section 5) |
| 2026-12-10 | 3B.1 | G2 second pass: only the alteraciones to redo ([`08-phase3B.1-alteraciones-prompt.md`](08-phase3B.1-alteraciones-prompt.md)); then granular 1 is frozen |
| 2026-12-10 | 3B.1 | Alteraciones redone with a segmentation network (notes section 6.1); the user's OK; granular 1 frozen with 6 431 samples; its method (real signs pasted on real crops) is a model for the detectors of 3B.2 |
| 2026-12-11 | 3B.3 | Planned: four subphases at once (scene, reader, checks, LLM checker), then 3B.3.5 |
| 2026-12-12 | 3B.3.1 | No bar-line detector: the segmenter's bar lines are 199 of 203 right on granular val; every change of the scene judged by the reader's measure of 3B.3.2 on real scenes; the shared scenes are promoted only by the orchestrator (trials in `granular/scene/trial-*`) |
| 2026-12-12 | 3B.3.5 | The whole chain measured once on granular test and pasajes val (0.751 / 0.968 / 0.948, below Sol v3's 0.896 / 0.988 / 0.983); G4 page with marks on port 8104; `scene-5` (a head between staves follows its ledger lines) after the once-measures |
| 2026-12-12 | 3B.4 | Section 7 written: 3B.4.0 (shared base) + six families with an Opus 5.5 supervisor each (owned folders, post hoc scene steps, rule checks) + 3B.4.7 (scene-6, gate G5); `src/aitu_backend/sheet/engrave/` open to 3B.4.6 as an option off by default |
| 2026-12-13 | 3B.4 | Integration order grupos before adornos (3B.4.2 gives heads back only to grupos still in the scene); scene-6 = the pentagramas scenes -> grupos -> zoom -> adornos -> parity; the checker keeps every correction kind but `sign`, with the place guard |
| 2026-12-13 | 3B.4 | Round 2 (7.10) from the user's G5 review: grupos and subgrupos, adornos with zoom, smaller cases; only critical rows matter; pval once after round 2 with at most about 50 checker calls |
| 2026-12-13 | 3B.4 | Round 3 (7.11), the user's choice after pval once: three families of the critical rows left (figuras; puntillos and alteraciones; heads and the frame) on the tuning sets, base scene-7, no LLM call; scene-8 and gate G7 |
| 2026-12-13 | 3B.4 | Round 4 (7.12) from the user's G7 review: the measure drops ligaduras, a puntillo is minor, a hollow head in a grupo is the grupo's figure; two Opus specialists (small notes and dense passages; alignment and symmetry); scene-9 and gate G8 |
| 2026-12-13 | 3B.4 | G8 approved ("1 mal de las 10 primeras, me parece bien"); Phase 3B closed. The user: no more review loops, move forward; the 8 truths without `sm` stay as they are (listed in `08-implementation-phase-3B.4.16.md` section 8); open faults (an alteración that moves a chord, small heads inside the staff a step off) go on without gates |
