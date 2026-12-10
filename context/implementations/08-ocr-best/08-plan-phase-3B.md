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
| 3B.2 | One detector per casuística | Opus 5.5 (orchestrator) | not started |
| 3B.3 | The reader from the detectors, and the LLM as a checker | to plan after 3B.2 | not planned |

Order: 3B.1, then (after the user's OK on the granular dataset) 3B.2, then 3B.3.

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

Planned after 3B.2, with the user. The idea of the user: code turns the detections into the annotation (pitch from place and clave, figure from
palo, ganchos and líneas gruesas, grupos from the grupo detector, silencios removed); then an LLM receives the línea and zoomed patches with
the boxes and the proposed notes, and only corrects small things. Measured on pasajes `val`, the dataset that 3B.1 and 3B.2 never touch.

## 7. Change log

| Date | Phase | Change |
|---|---|---|
| 2026-12-08 | plan | Written from `08-phase3B-prompt.md` |
| 2026-12-09 | 3B.1 | Section 2.4: one `linea-gruesa` box per grupo (no box per segment); the palo rule (the user, G1 review) |
| 2026-12-09 | 3B.1 | Section 2.6 and 3B.1.5: labels by GPT-6.2 Sol (low) instead of Haiku, within the 5-hour window (the user, after G1) |
| 2026-12-09 | 3B.1 | G2 first pass: palos and grupos to be redone (system isolation, strict palos), text as `texto`, octava pack; handed off to a new session (notes section 5) |
| 2026-12-10 | 3B.1 | G2 second pass: only the alteraciones to redo ([`08-phase3B.1-alteraciones-prompt.md`](08-phase3B.1-alteraciones-prompt.md)); then granular 1 is frozen |
| 2026-12-10 | 3B.1 | Alteraciones redone with a segmentation network (notes section 6.1); the user's OK; granular 1 frozen with 6 431 samples; its method (real signs pasted on real crops) is a model for the detectors of 3B.2 |
