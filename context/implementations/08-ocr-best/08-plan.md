# 08. The best OCR of piano sheets: implementation plan

The PDF reader of implementation 07 (the OCR) makes many errors on prints it was not tuned on (Op. 2, 2026-11-20). This plan builds a dataset of real
passages from the user's thousands of PDF pages, organised by casuísticas, with a ground truth written by LLMs and checked; then a benchmark and a
feedback loop that change the OCR until it stops improving; then the new OCR in the app. Brief: [`08-prompt.md`](08-prompt.md). The audio
transcription is out of this plan.

Branch: `feat/ocr-best`

## 0. Status

| Phase | Title | Model | Status |
|---|---|---|---|
| 1 | Pages, lines and compases | Opus 5.5 (orchestrator) | done (2026-11-30) |
| 2 | Annotation, drawing and metrics | Fable 5.2 (orchestrator) | done (2026-11-30) |
| 3 | The dataset | Opus 5.5 (orchestrator) | done (2026-12-05) |
| 3.1 | A critical second look: the truth, the metrics and the reader | Opus 5.5 (one orchestrator per subphase) | not started. Plan: [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md) |
| 3B | A granular dataset and one detector per casuística | Opus 5.5 (orchestrator) | done (2026-12-13; reader scene-9, G8 approved). Plan: [`08-plan-phase-3B.md`](08-plan-phase-3B.md). Phase 3.1 paused in the background |
| 4 | The OCR and the feedback loop | Opus 5.5 (orchestrator) | stopped 2026-12-07: replaced by Phase 3.1 (the user). Tasks 4.1 to 4.3 done; 4.4 to 4.8 move to Phase 3.1. Notes: [`08-implementation-phase-4.md`](08-implementation-phase-4.md) |
| 5 | The new OCR in the app | Opus 5.5 (orchestrator) | **in progress** (2026-12-13): 5.1 to 5.4 done, 5.6 written, 5.5 waits for the user's look at the pieces in the app ([`08-implementation-phase-5.md`](08-implementation-phase-5.md) section 6). Early tasks 5.1 and 5.3 done (W5a, 2026-11-30); W5b (2026-12-13) starts from Phase 3B's scene-9 reader instead of Phase 3.1's frozen reader, by the user's word "seguimos para adelante" (was: waits for W5b, given by Phase 3.1, subphase 3.1.6; [`08-handoffs.md`](08-handoffs.md) section 2b) |

Order: 1 + 2 + 3 at the same time (3 opens its tasks through the gates of [`08-handoffs.md`](08-handoffs.md)), then 4, then 5. Phases 4 and 5
wait in idle sessions and are woken by a message (section 2b of `08-handoffs.md`): early tasks first, the whole phase later. Phase 4's loop starts
only after the user's word on the dataset gallery (task 3.8).
**From 2026-12-08:** Phase 3B (its own plan, [`08-plan-phase-3B.md`](08-plan-phase-3B.md)) goes first; Phases 3.1, 4 and 5 are paused (the user).
**From 2026-12-07:** Phase 3.1 (its own plan, [`08-plan-phase-3.1.md`](08-plan-phase-3.1.md)) replaces the rest of Phase 4; then Phase 5.

## 1. How this plan works

- One phase, one AI session. Read this plan, the checklist and the **Read first** list of your phase. Read nothing else until a task needs it. Do
  only the tasks of your phase.
- Every phase runs as an orchestrator ([`guideline-orchestrator.md`](../../guidelines/guideline-orchestrator.md)): the session splits the phase
  into tasks, gives them to subagents with the model named in the task, checks their reports and decides. Models and subscriptions:
  [`guideline-parallel-agents.md`](../../guidelines/guideline-parallel-agents.md). The brief asks for many agents in parallel, so a phase may use
  the Workflow tool for its fan-outs (the prompt is the user's opt-in), inside the usage limits of section 2.9.
- Work only in the branch `feat/ocr-best`. Check it before you start. Never create a branch for a phase. At the end of your phase, commit only the
  files of your phase. Push, or merge into `master`, only when the user asks.
- If a phase that yours depends on is not fully ticked, stop and tell the user. Exception: Phase 3 opens its tasks one by one through the gates of
  [`08-handoffs.md`](08-handoffs.md). Phases 1 and 2 set a gate to ready there and send a message to the session `Fase 3` as soon as it is ready.
- Tick a box in [`08-checklist.md`](08-checklist.md) only when the task is verified. If the result changed the plan, add one line under the box.
- Write `08-implementation-phase-X.md` while you work. Only AI agents read it.
- If the plan is wrong, edit your phase or a later phase, and add a row to the change log. Do not edit a phase that is done: add a new phase.
  Never edit `08-prompt.md`.
- When a choice of the user is needed, stop and ask at that moment. Do everything else yourself. The user wants no questions on method, models or
  OCR design (brief, sections "OCR" and "Lenguaje"): decide, and list the choice in DECISIONS TAKEN.
- Phases 1, 2 and 3 run at the same time and edit different files (section 2.1, and section 6 for Phase 3). Read a shared file (this plan, the checklist) again just before you
  edit it, and edit only the rows of your phase.
- At the start, set your phase to "in progress" in the status table. At the end: notes, checklist, status table, final message.
- When the phase is done, read the status table again. Hand off only a phase that is not started and whose dependencies are done. If there is
  none, name the running phase to wait for.
- **Messages to the user are in Spanish** (brief, section "Lenguaje"), with the communication style
  ([`guideline-communication-style.md`](../../guidelines/guideline-communication-style.md)): short, 2 or 3 bullets of context, then the decision if
  there is one. Music words in the user's Spanish words (grupo, línea gruesa, pentagrama, compás, armadura, clave, alteración, nota de adorno,
  trino, puntillo, ligadura); AI, ML and data terms in English. Files stay in English, with the same Spanish music words.

## 2. Rules for every phase

### 2.1 Where things are

| What | Where | Git |
|---|---|---|
| The PDFs of the user | `/mnt/ssd2/aimpromptu/ocr/partituras/` (copied from the Mac's `~/Desktop/partituras/`; composer folders, for example `Chopin/archive/chopin_op2_variations.pdf`). The 17 PDFs of 07 are also in `/home/david/Documents/projects/music/chopin/` | no |
| Page images, crops, renders, model weights, run outputs | `/mnt/ssd2/aimpromptu/ocr/` (`pages/`, `crops/`, `renders/`, `models/`, `runs/`), rebuilt from the PDFs and the boxes | no |
| The new OCR and its tools (Python package `aitu_ocr`) | `aitu-backend/ocr/`: `aitu_ocr/` (segmenter, annotation, second pass, metrics, the reader), `lab/` (dataset builder, LLM prompts, review server, training, experiments), `tests/` | yes |
| Dataset text (manifests, boxes, annotations, audits, splits, reviews) | `aitu-backend/ocr/dataset/` | yes (no images) |
| Changes of F1 and of the drawing | `aitu-backend/src/aitu_backend/sheet/` (Phase 2) | yes |
| The reader of 07 (the baseline) | `aitu-backend/src/aitu_backend/omr/` (read-only until Phase 5); its source in `/home/david/Documents/projects/music/poc-aitu-research/src/aitu_omr/` | yes |
| Galleries for the user | `context/implementations/08-ocr-best/gallery/`, linked as `08` in the folder served on port 8099 (`context/implementations/04-app-enhancements/gallery/`, like `07`): `http://192.168.0.112:8099/08/...` | HTML yes, images no |

- `aitu-backend/ocr/` is outside `src/`, so the backend container does not reload when it changes (`--reload-dir src`). It runs with the backend's
  venv: `cd aitu-backend && uv run python -m ...` with `PYTHONPATH=ocr`. Phase 5 moves the run-time part into `aitu_backend/`.
- **This plan changes the rule of 07** that the reader is changed only in the research repository: the new OCR is built and measured here. The
  research is read only, for code and ideas.
- No image of a scan goes into git. The repository has a GitHub remote.

### 2.2 Words

| Word | Meaning |
|---|---|
| **the OCR** | The program that turns a PDF page into the annotation of each compás. Today the reader of 07; the goal of Phase 4 is a new one |
| **línea** | One system: the pentagrama of the mano derecha and the pentagrama of the mano izquierda, plus any extra pentagrama joined to them |
| **pentagrama extra** | A pentagrama of a línea that is not one of the two main ones: an ossia (a different way to play a passage, often smaller), or a third pentagrama (Op. 2, pages 9 to 11) |
| **compás** | The part of a línea between two bar lines |
| **the segmenter** | The code that cuts a page into líneas and compases, with their boxes and their order (Phase 1) |
| **a crop** | The image of one compás, a pack of 2 or 3 compases, or one línea, cut with a margin (it may show notes of the líneas above and below) |
| **the línea context** | What a crop needs from the línea: the clefs and the armadura at the start of the línea, and every change of clef or armadura before the crop |
| **the annotation** | The text that says what a crop holds, in the format of Phase 2 (`.ann`). The ground truth and the output of the OCR are both annotations |
| **the second pass** | The code that takes annotations of compases and their línea context and gives the notes that sound, the F1 sheet and `notes.pmn` (Phase 2) |
| **sample** | One crop, its línea context, one subsection, and its ground truth. A crop with two casuísticas gives two samples (one per subsection) with the same ground truth |
| **ontology** | The sections and subsections of the dataset (section 2.5) |
| **pattern finder** | An LLM that looks at a línea and proposes samples: which compases show which subsections (brief: "IA analizadoras de patrones") |
| **transcriber** | An LLM that writes the annotation of a crop (brief: "IA transcriptoras") |
| **the benchmark** | The run of an OCR on a split of the dataset, with the three metrics global, by section and by subsection (section 2.6) |
| **the diff drawing** | The drawing of the OCR's annotation with its errors in red (section 2.6) |

### 2.3 What the OCR keeps and what it ignores

From the brief. Every phase applies it; Phase 2 writes it into the annotation format.

- **Keeps**: every notehead that is played (normal, chords, notas de adorno, small notes of the orchestra as notas de adorno), its pentagrama and
  its position on it, its column (vertical alignment with the other hand), its figure, puntillo (only the dot after a note, aligned with its head),
  alteraciones exactly as printed (sostenido, bemol, becuadro, doble sostenido, doble bemol, at normal or small size), grupos with their full
  structure (líneas gruesas, sub-grupos, short líneas gruesas of one note, a note in an upper and a lower grupo, grupos across both pentagramas,
  grupos across a bar line), tresillos and grupos with a number, trinos (zigzag, "tr", both; notas de adorno before or after; trinos inside a
  grupo), clefs and clef changes (also inside a compás or a grupo), armaduras and their changes, octava lines (8va, 8vb, 15ma) with their exact
  start and end, bar lines and their kind (normal, double, final, repeat with dots), pentagramas extra.
- **Ignores, and never turns into a notehead**: silencios, ligaduras of every kind, dynamics (forte...), staccato dots, < and >, fingering
  numbers, every word and number of text (tempo, "1 negra = 190", compás numbers, page numbers, titles), pedal marks, arpegio signs, calderones.
  The "o" and "0" of text are never noteheads.
- **Rules of the figures**: a note inside a grupo takes the figure of its líneas gruesas, also when its head is hollow (a blanca inside a grupo is
  drawn filled; a chord with hollow and filled heads at the start of a grupo is one filled chord). A note never has two figures inside one grupo;
  it can have one figure in its upper grupo and another in its lower grupo. A note with a flag (gancho) and a stem to a grupo takes the figure of
  the grupo.
- **Ligaduras**: every printed notehead sounds; the tie logic of 07 is removed (the user deletes a tied note in the app if they want). One
  exception: a note tied from the compás before into this compás keeps the alteración of that compás (the second pass carries it).
- **Alteraciones in the drawing of a printed sheet**: the name of each note is the printed one (Fa doble sostenido stays Fa doble sostenido). Inside
  a compás an alteración lasts to the end of the compás, for the sound. The drawing shows the sign every time a note is outside the armadura, and
  shows the sign again the first time a note of the armadura comes back after it was altered (also in the next compás). The rules that rename notes
  for fewer signs are not used on a printed sheet; they become suggestions on click in Phase 5.
- **Armadura changes**: the drawing shows only the new armadura (no becuadros that cancel the old one). A change of armadura is always for both
  hands; a clef change can be for one hand.
- **Space**: a bar line adds a small extra horizontal space; different grupos and sub-grupos inside a grupo get a little space between them. Time
  does not change: the cursor moves faster through the extra space.
- **Vertical alignment has priority**: two noteheads in the same column in the print are in the same column in the drawing. When one hand rests,
  its pentagrama stays empty; the next note of that hand is never moved left.

### 2.4 The annotation format (requirements for Phase 2)

Phase 2 designs the format and writes it in `08-annotation-format.md`. It must:

- be easy for an LLM to write and for code to check: one line per column, left to right, near the F1 frames text (`documentation/services/backend/sheet-f1.md`);
- give each note its pentagrama (upper, lower, extra), its pitch as read with the clef in force (so the position on the pentagrama follows from
  pitch and clef), the printed alteración or none, head (filled, hollow, whole), size (normal, small), nota de adorno or not, figure, puntillo;
- say the structure of each grupo: which notes it holds, the número of líneas gruesas on each side of each note (so 3+3 sub-grupos, a short línea
  gruesa of one note and a note in two grupos are exact), the stem side, the número of a tresillo;
- hold the marks: clef change, armadura (only when the crop shows it), bar lines and their kind, octava line start and end, trino (kind, extent, the
  alteración above it), "tied in from the compás before", "grupo goes on into the next compás";
- hold no pixel coordinates (an LLM cannot give them). The OCR may add its own x and y as an extra field that the metrics ignore;
- be parsed by one parser with clear errors, and have a writer that gives the same text back.

### 2.5 The ontology

The first list. Phase 3 may add subsections (never rename one that holds samples) and writes the final list in `aitu-backend/ocr/dataset/ontology.yaml`.
Each subsection has a slug in Spanish, a definition of one line, and the minimum of samples of section 2.7.

| Section | Subsections (examples) |
|---|---|
| `figuras` | redondas, blancas, negras, corcheas con gancho (sueltas), semicorcheas/fusas/semifusas sueltas, acordes, acordes con cabezas desplazadas (segundas), puntillo |
| `grupos` | corcheas, semicorcheas, fusas y semifusas, mixtos (corchea y semicorchea alternas), sub-grupos (6 = 3+3 con línea gruesa continua), línea gruesa corta de una nota, líneas gruesas juntas o gruesas (parecen una), líneas gruesas inclinadas, grupo largo de todo el compás, palos arriba y abajo en el mismo grupo, nota en grupo superior e inferior, grupo entre las dos manos, grupo que cruza el compás, blancas dentro de grupo, acorde mixto hueco y lleno, gancho y grupo en la misma nota, grupo con silencio en medio, grupo con clave en medio, grupo con alteraciones, grupo con notas de adorno |
| `tresillos` | tresillo con número, grupo de X con número, sin número impreso |
| `adorno` | nota de adorno suelta (tachada o no), grupo de notas de adorno, corcheas de adorno en un grupo, notas pequeñas de orquesta (concierto 1 de Chopin), blancas pequeñas, alteraciones pequeñas, tamaño normal frente a pequeño en la misma página |
| `alteraciones` | sostenido, bemol, becuadro, doble sostenido, doble bemol, muchas alteraciones en un acorde, alteración en medio de un grupo, formas y tamaños de imprenta, alteración que dura el compás, ligadura con alteración de un compás al siguiente |
| `claves` | cambio de clave antes del compás, en medio del compás, en medio de un grupo, en una sola mano |
| `armaduras` | armadura al inicio de línea, cambio de armadura con becuadros, armadura frente a alteración de la primera nota |
| `trinos` | zigzag, "tr", ambos, con notas de adorno antes o después, trino dentro de un grupo, alteración encima del trino |
| `octavas` | 8va, 8vb, 15ma, inicio y fin exactos |
| `lineas-adicionales` | notas colgando de la mano izquierda hacia arriba (concierto 1, página 21, línea 2, compás 2), notas colgando de la mano derecha hacia abajo, líneas adicionales poco visibles, dos notas fundidas con línea adicional |
| `manos` | una mano parada, cruce de manos, notas de una mano en el pentagrama de la otra |
| `puntos` | puntillo frente a picado |
| `compases` | barra de compás, doble barra, barra final, repetición con puntos |
| `pentagramas-extra` | ossia más pequeño, pentagrama extra de la mano izquierda (Op. 2, páginas 9 a 11), línea de tres pentagramas |
| `ruido` | digitación, texto con "o" y "0", dinámicas, pedal, arpegio, ligaduras, reguladores, silencios: nothing becomes a note |
| `densidad` | compases con mucha notación antes de una nota (alteraciones, arpegio, varias capas) |

### 2.6 The three metrics

The user named exactly three metrics (brief, "Benchmark resultados"). No other metric is reported to the user.

- **accuracy**: the share of samples whose annotation is fully right (every item equal to the ground truth).
- **accuracy (intra-muestra)**: inside one sample, right items / (items of the ground truth + extra items of the OCR); reported as the mean over
  the samples of a section, a subsection or the whole dataset. An item is a note or a mark (clef change, armadura, bar line, octava line, trino,
  tresillo número). A note is right when every field of section 2.4 is equal (pentagrama, position, column, alteración, head, size, adorno, figure,
  puntillo, grupo structure).
- **accuracy (notas)**: right noteheads / (noteheads of the ground truth + extra noteheads of the OCR). A notehead is right when its pentagrama, its
  position on the pentagrama (line or space, from pitch and clef) and its column are right. Figure, grupo and clef do not count.

Extra items of the OCR count as errors (a letter "o" read as a note lowers the metric). Columns are matched by an alignment of the two column
sequences (the one with most matched notes), so one extra column does not shift all the rest. Each metric is reported global, by section and by
subsection, on one split.

**The diff drawing**: the drawing of the OCR's annotation where a notehead with a wrong position has a red outline (its inside black when it is
filled), and where a wrong grupo has its stems and líneas gruesas in red. A missing note is drawn from the ground truth in red at its place.

### 2.7 Splits and sizes

- **test**: whole PDFs held out (about 15 % of the PDFs, chosen to cover composers, editions, old and new prints, and Op. 2), plus at least 5
  samples per subsection; when a subsection has fewer in the held-out PDFs, Phase 3 adds samples from them. No tool, prompt or training of Phase 4
  ever reads the test split, except the final measure (task 4.8).
- **train** and **val**: the other PDFs, split by page (no page in both), about 80/20.
- Sizes for round 1: at least 40 samples per subsection where the PDFs have the case (10 for a rare case), about 3 000 samples in total. Phase 4 adds
  samples (train and val only) where the OCR fails.
- Samples are short: one casuística, few other notes, so an error in the casuística moves the metric.

### 2.8 How a ground truth is accepted

- Two independent transcriptions of the crop, by the cheapest model that passed the pilot for that subsection (task 3.3). When the two annotations
  are equal (accuracy 1 between them) the sample is accepted.
- When they differ: a third transcription by the next model up (Haiku 5.5, then Sonnet 5.5, then Opus 5.5) decides, with the two texts and the crop.
- **Render and compare**: every accepted ground truth is drawn by the app's engine, and a vision check (Opus 5.5; the pilot of Phase 2 showed that Sonnet 5.5 misses 1 planted error in 4) compares the drawing with the
  crop item by item. A difference sends the sample back to the decision step.
- Audits: Opus 5.5 checks 20 accepted samples per subsection. A model stays the transcriber of a subsection while at least 19 of 20 audited samples
  are fully right; otherwise that subsection moves one model up.

### 2.9 Models, usage and machine

- Claude models run as subagents of the phase session (Claude subscription, 10x). DeepSeek V4.1 Flash and Grok 4.7 High Fast run only through
  `cursor-agent`, one prompt and one output file each, and only if task 3.2 proves that they read images. Caps for this plan: at most 30 points of
  the Cursor "Other models" pool (DeepSeek) and 10 points of the "Cursor models" pool (Grok). ChatGPT is not used.
- Keep about 20 % of the 5-hour window for the orchestrator. A usage limit stops a fan-out; continue the rest, never change its model.
- The brief asks to try thinking and effort: the pilot (task 3.3) may set the effort of transcriber subagents.
- GPU: claim it with kb-compute (`kb_compute_claim`, project `aimpromptu`) before heavy work and always release it after. The backend keeps
  MuScriptor on the GPU (about 11 GB of 24 GB). CPU jobs only on cores 16-31 with 4 to 6 threads (the machine reaches 100 °C on the fast cores).
- Tests of the backend on the CPU in the container:
  `docker exec -e CUDA_VISIBLE_DEVICES= -e NVIDIA_VISIBLE_DEVICES=void -w /work/aimpromptu/aitu-backend aimpromptu-backend-1 python -m pytest`.
- Before an edit of `aitu-backend/src`: check the process list and `docker logs aimpromptu-backend-1` (an edit reloads the backend and stops a
  running AI run or transcription). Never write on a real library piece: temporary copies only.
- Every drawing shown to the user is checked zoomed in against its data first, and is given as an `http://192.168.0.112:...` link, never a file path.

## 3. Decisions of the user

| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | The brief decides the scope: dataset first, OCR second, audio transcription later | The brief |
| 2026-11-30 | Use the Claude weekly quota left before its reset (07:00): more parallel agents, a more complete dataset, better checks of the samples; try Sonnet 5.5 (and Haiku 5.5) as visual checkers where they are enough | The user, in the session of Phase 1 |
| 2026-11-30 (10:00) | After the reset of the weekly limit: no hard parallel fan-outs of Opus 5.5. Prefer Sonnet 5.5, Haiku 5.5 or DeepSeek V4.1 Flash through `cursor-agent` (text and code only: it does not see images, task 3.2); Opus 5.5 for the single task that needs it | The weekly limit of the Claude subscription ran out in the night and cut subagents off (the user, in the session of Phase 4) |
| 2026-12-05 | Phase 4 models: DeepSeek V4.1 Flash through the Cursor SDK for mechanical code, Sonnet 5.5 for harder code, Haiku 5.5 for runs, Opus 5.5 only as a point auditor; the user hears from Phase 4 if the loop is blocked and the metrics stop going up. The networks of the draft are agreed. A mixed reader is tried: the OCR's findings drawn on the crop as hints, and a vision LLM of low reasoning (first GPT-6.2 Sol, through Cursor) writes the annotation; the OCR is then not the source of truth ([`08-phase4-prompt.md`](08-phase4-prompt.md) section 5) | The subscription is near its limit; a middle way between the OCR alone and Opus reading the raw crop (the user, in the session of Phase 4) |
| 2026-12-07 | Phase 3.1 replaces the rest of Phase 4 (W4b) with its learnings: the truth checked again, metrics that count only critical errors, the reader to notas 0.99 at a lower cost; after the user's OK on the final predictions, only Phase 5 is left ([`08-phase3.1-prompt.md`](08-phase3.1-prompt.md)) | The improvements gave small gains, and the report shows red that is not critical (the user) |
| 2026-12-05 | The mixed reader may run in the app, with the programmatic OCR as its fallback (when no LLM call is possible) and as the source of its hints; Phase 4 improves both layers, Phase 5 takes both to the app. Measured before the choice: on val the mixed reader gives 0.624 / 0.907 / 0.965, the OCR alone 0.396 / 0.795 / 0.916; about 16 s per crop through Cursor | The mixed reader is far better than the OCR alone, and the hints of the OCR add 15 points of accuracy (the user, in the session of Phase 4) |

## 4. Phase 1: Pages, lines and compases

**Model:** Opus 5.5 (orchestrator; many visual checks). **Depends on:** the PDFs copied (HUMAN INTERVENTION of the plan). **Can run at the same time as:** Phase 2.

**Why.** Every later step works on crops: the pattern finders see líneas, the transcribers and the OCR see compases. The segmenter must be fast
and right, so the OCR can read all the compases of a PDF in parallel on the GPU.

**Read first:** this plan; [`07-context.md`](../07-pdf-sheet-reader/07-context.md) sections 2 and 4; [`07-next-plan-starting-point.md`](../07-pdf-sheet-reader/07-next-plan-starting-point.md);
`aitu-backend/src/aitu_backend/omr/README.md`, `staffs.py`, `pages.py`, `staff_space.py`; in the research `reports/02/phase-02.md` section 5 (the
systems of three pentagramas) and `src/aitu_research/scans/systems.py`.

**Tasks:**
- **1.1** Check that `/mnt/ssd2/aimpromptu/ocr/partituras/` holds the PDFs. Create `aitu-backend/ocr/` (package `aitu_ocr`, `lab/`, `tests/`,
  `dataset/`), the data folders of section 2.1, and the link `08` in the gallery folder of port 8099.
- **1.2** The inventory (subagent: Sonnet 5.5): one row per PDF (composer, work, pages, scan or vector, staff size in px, year or edition when the
  file name or the first page says it) and one row per page, in `dataset/inventory/`. Group the PDFs into prints (editions) for the test split.
- **1.3** The segmenter (subagent: Opus 5.5), from `staffs.py` of 07: pages → líneas (two main pentagramas, pentagramas extra and their size, three
  pentagramas) → compases (bar lines that cross the línea, not stems; double, final and repeat bars) → boxes with margins, the línea context zone
  (clef and armadura at the start), and the order numbers (PDF, page, línea, compás). Output: one JSON per page in `dataset/segments/`; a function
  `crop(pdf, page, línea, compases, margin)`. Pages with no pentagrama (titles) give an empty result, not an error.
- **1.4** The visual check (parallel; subagents: Opus 5.5, about 10 pages each): overlays of 200 pages chosen across every print, Op. 2 and the
  concertos included; each subagent lists wrong líneas and wrong compases. Fix and repeat until at least 99.5 % of líneas and 98 % of compases are
  right on the checked pages, with at most two rounds on the same pages (then new pages).
- **1.5** Run the segmenter on every page (CPU on cores 16-31, or GPU if a network is used); time per page; counts of líneas and compases by print.
- **1.6** Tests on made-up pages (`aitu-backend/ocr/tests/`), and a gallery of 30 overlays for the notes (served, not shown to the user).

**Done when:** every page of every PDF has its líneas and compases; the visual check passes the thresholds of 1.4 on pages it did not tune on; the
segmenter takes at most 0.5 s per page.

## 5. Phase 2: Annotation, drawing and metrics

**Model:** Fable 5.2 (orchestrator; the format is the contract of every later phase), coders Opus 5.5. **Depends on:** nothing. **Can run at the same time as:** Phase 1.

**Why.** The transcribers write annotations, the app draws them as the ground truth, the OCR writes the same format, and the metrics compare the
two. All of this must exist and be proved before the dataset is built.

**Read first:** this plan (sections 2.3, 2.4, 2.6); `documentation/services/backend/sheet-f1.md`; `documentation/services/backend/sheet-drawing.md`;
`context/backend/piano-matrix-notation.md`; `aitu-backend/src/aitu_backend/sheet/README.md` (sections 9, 12); `part_sheet/printed.py`;
[`07-context.md`](../07-pdf-sheet-reader/07-context.md) sections 5 and 7.

**Tasks:**
- **2.1** Study (subagent: Sonnet 5.5, read only): what F1 frames, `frames.check`, the engine and the printed sheet support today for each rule of
  section 2.3 and each field of section 2.4, with files and lines; what the 07 reader does with ties and spelling.
- **2.2** The annotation format: `08-annotation-format.md` (written for agents and for the prompts of the transcribers, with 20 examples from real
  crops of the 17 Chopin PDFs, one per section of the ontology), the parser, the writer and the validator in `aitu_ocr/annotation/`. Fable decides
  the format; an Opus 5.5 subagent writes the code and the examples; a second Opus 5.5 subagent with no memory of the work writes 5 crops from the
  document alone, as a test that the document is enough.
- **2.3** The second pass (subagent: Opus 5.5): annotations of the compases of a línea + the línea context → the notes that sound (armadura, the
  alteración that lasts the compás, the tied-in alteración, octava lines), the grupos joined across bar lines, `notes.pmn` and an F1 printed sheet.
  Onsets come from the figures; when they conflict with the columns, the columns win for the drawing and the conflict is listed.
- **2.4** F1 and the engine for printed sheets (subagents: Opus 5.5; one owner per file): bar lines with their kind and the extra space; puntillo;
  tresillo número; sub-grupos and short líneas gruesas exactly as annotated, with a little space between grupos and sub-grupos; a note in an upper
  and a lower grupo (one head, two stems); grupos across both pentagramas; hollow heads inside grupos drawn filled; pentagramas extra drawn at their
  size; the printed names and the sign rules of section 2.3; the new octava line (a dashed line from a short down stroke a little before the first
  note to a down stroke after the last one, the 8 or 15 above it) for every piece; colors per note part for the diff drawing. `frames.check`
  accepts all of it; old sheets draw the same except the octava line.
- **2.5** The metrics and the diff drawing (subagent: Opus 5.5) in `aitu_ocr/metrics/`, as section 2.6. Proof first: the ground truth against
  itself gives 100 % on every metric; 30 mutated annotations (a note moved one step, an extra "o" note, a sub-grupo broken, a column shifted) give
  the expected counts exactly.
- **2.6** The benchmark runner: `lab/bench.py --ocr <name> --split <split>` reads the dataset, runs an OCR on each crop (or reads its annotations),
  writes the three metrics (global, section, subsection) to `runs/<name>/` and an HTML page with the diff drawings, sorted by worst subsection.
- **2.7** The baseline adapter: the reader of 07 run on a crop (or on its page, then cut to the crop) and turned into an annotation, so it can be
  measured in Phase 3 and Phase 4.
- **2.8** Checks (subagent: Sonnet 5.5): the backend suite on the CPU; golden files that changed named and explained; a gallery of 10 library songs
  before and after the octava line, and of 20 annotated crops beside their drawing, each checked zoomed in (served, for the notes and for task 3.8).

**Done when:** an LLM can write an annotation from the document alone (task 2.2); every annotation of the 20 examples parses, draws in the app's
engine like its crop, and gives `notes.pmn`; the metrics pass the proof of 2.5; the baseline of 07 runs through the benchmark runner.

## 6. Phase 3: The dataset

**Model:** Opus 5.5 (orchestrator; much visual validation). **Depends on:** Phases 1 and 2, task by task through the gates of
[`08-handoffs.md`](08-handoffs.md). **Can run at the same time as:** Phases 1 and 2 (the user, 2026-11-30).

**Early start.** Phase 3 starts while Phases 1 and 2 run. It does first the tasks that wait for no gate (`08-handoffs.md` section 2), then each
other task when its gate is ready. A gate that is not ready is not a reason to stop the phase: do the other tasks and wait for the message. Phase 3
owns `lab/prompts/`, `lab/review/`, `lab/select_lineas.py`, `lab/pilot/`, `dataset/ontology.yaml`, `dataset/samples/`, `dataset/splits.csv`,
`dataset/reviews.jsonl` and `08-implementation-phase-3.md`; it never edits a file of Phase 1 or 2 (a request goes through `08-handoffs.md`). Work
done on a format or a segmenter that later changes is redone or converted, and the notes say which.

**Why.** A ground truth that the user trusts makes every later change of the OCR measurable without the user's eyes. Today's failures come from
cases that no set held.

**Read first:** this plan (sections 2.2 to 2.8); `08-annotation-format.md`; `08-implementation-phase-1.md`; `08-implementation-phase-2.md`;
`dataset/inventory/`.

**Tasks:**
- **3.1** The prompts (`lab/prompts/`): the pattern finder (input: a línea crop with numbered compases and the ontology; output: JSON of proposed
  samples: compases, subsection, which notes show it, one line of reason) and the transcriber (input: the crop, the línea crop for context, the
  format document in short; output: the annotation). Short prompts and small images, so many requests fit.
- **3.2** Can DeepSeek V4.1 Flash and Grok 4.7 read an image through `cursor-agent`? Try 3 crops each. If not, they are not used, and the notes say so.
- **3.3** The pilot: 60 crops across every section, transcribed by every candidate (Haiku 5.5, Sonnet 5.5, Opus 5.5, and DeepSeek and Grok if 3.2
  passed), with two effort levels; Opus 5.5 checks every answer; the orchestrator looks at the 10 hardest itself. Result: a table model × section of
  fully right samples, the prompt changes, and the transcriber of each section (the cheapest at 19 of 20). The same for the pattern finder on 20 líneas.
- **3.4** The selection of líneas: about 3 000 líneas over every print and composer, more from prints that differ (old prints, small staff size,
  concertos, Op. 2), steered by cheap signals of the segmenter (pentagramas extra, small heads, dense compases).
- **3.5** The pattern finders run on the selected líneas (parallel fan-out; model from 3.3). Proposals are joined, duplicates removed, and the
  orchestrator fills each subsection up to its size of section 2.7.
- **3.6** The transcribers run (parallel fan-out), and each sample goes through the acceptance of section 2.8 (agreement, decision, render and
  compare, audits). Rare cases that the PDFs do not hold (for example a ligadura with alteración across a compás) may be drawn as synthetic samples
  from annotations (Verovio or LilyPond); they go to train only and are marked synthetic.
- **3.7** The splits of section 2.7 frozen in `dataset/splits.csv`; the baseline of 07 measured on val (not test) with the runner of 2.6.
- **3.8** The gallery for the user: a review page on Ubuntu (`http://192.168.0.112:8100/`) by section and subsection: the crop, the drawing of the
  ground truth, the annotation text; a "mal" button with a note, saved to `dataset/reviews.jsonl`. HUMAN INTERVENTION: the user checks a part of
  each section. The phase fixes every sample the user marks, finds the cause (a prompt, a model, a rule of the format), fixes the other samples with
  the same cause, and asks the user to look again only if more than 2 % of the reviewed samples were wrong.

**Done when:** every subsection has its size of section 2.7 or the notes say why not; every sample passed section 2.8; the splits are frozen; the
user reviewed the gallery and every mark is fixed.

## 7. Phase 4: The OCR and the feedback loop

**Model:** Fable 5.2 (orchestrator; discovery, research and design), subagents Opus 5.5 for experiments and visual reviews, Sonnet 5.5 for code
that copies an example. **Depends on:** Phase 3 and the user's word on its gallery. **Can run at the same time as:** Phase 3, with the early
tasks of wake-up W4a only ([`08-handoffs.md`](08-handoffs.md) section 2b); tasks 4.1 and 4.5 to 4.8 wait for W4b.

**Why.** The OCR must be programmatic, fast and parallel on the GPU, and as close as possible to what a strong LLM reads. The dataset says where it
fails, so each change is kept or dropped by numbers, not by eye.

**Read first:** this plan (sections 2.3, 2.6, 2.7); `08-annotation-format.md`; `08-implementation-phase-3.md`; the baseline run of task 3.7;
[`07-context.md`](../07-pdf-sheet-reader/07-context.md); in the research `reports/02b/final.md` and
`context/implementation-plans/02-reading-pdf-sheets/research/` (the earlier studies of the state of the art).

**Tasks:**
- **4.1** The error map of the baseline on val: errors by subsection and by step (pentagrama lines, noteheads, size of heads, stems, líneas gruesas,
  grupos, alteraciones, clefs, text), with the diff drawings of the worst subsections read by Opus 5.5 subagents.
- **4.2** The state of the art (parallel; subagents: Opus 5.5 with web search): symbol detectors (for example YOLO or DETR models trained on
  DeepScoresV2), notation graph assembly, end-to-end models for piano scores (for example the Sheet Music Transformer), Audiveris and oemer; what
  each does well, its license, its speed, and what we can take. A report in the notes, with the options ranked for our errors.
- **4.3** The design of the new OCR, decided by the orchestrator from 4.1 and 4.2 and written in the notes. The brief's own lines are the starting
  point: pentagrama lines first; noteheads and their centres, with the median size of normal heads per page to tell notas de adorno; stems and their
  side; ledger lines (also faint ones, seen at their ends); a grupo detector that follows each línea gruesa to its ends and finds sub-grupos, short
  líneas gruesas and a thick line that is two; the centre of each alteración (the box of the sostenido, the round part of the bemol, the box of the
  becuadro) to find its note; compases read in parallel on the GPU; the stitch of compases.
- **4.4** Training data for any network: crops with ground truth are symbolic, with no boxes, so the sources are synthetic pages drawn from the
  dataset's annotations in several music fonts with scan-like noise, pseudo-labels on real crops whose reading equals the ground truth, and public
  sets with an allowed license.
- **4.5** The loop: each round is one hypothesis, one change, the benchmark on val, and a line in `lab/experiments/log.md` (hypothesis, change,
  metrics before and after, kept or dropped). Several rounds may run at the same time in separate folders of `lab/experiments/`. A change is kept
  only if accuracy (intra-muestra) on val does not go down in any section by more than 0.5 points.
- **4.6** The dataset grows: when a round finds a case that no subsection holds, the orchestrator adds a subsection or samples (Phase 3 tools,
  train and val only, never from the PDFs of test). When the cause of an error is not clear from the metrics, an Opus 5.5 subagent looks at the
  crop and the diff drawing.
- **4.7** Speed: a page in at most 2 s on the GPU (all its compases in one batch), and a measured time on the CPU on cores 16-31.
- **4.8** The stop: the loop stops when three rounds in a row gain less than 0.5 points of accuracy (intra-muestra) on val. Then the test split is
  read once. The report to the user: the three metrics on test, global and for the 5 weakest sections; the review page with the diff drawings of
  the weakest subsections; what the OCR still fails and why.

**Done when:** the loop stopped as 4.8 says; the test split was read once; the user has the report and the diff drawings.

## 8. Phase 5: The new OCR in the app

**Model:** Opus 5.5 (orchestrator), coders Sonnet 5.5 where a finished example exists. **Depends on:** Phase 3.1 (it replaces the rest of Phase 4). **Can run at the same time as:**
Phases 3 and 4, with tasks 5.1 and 5.3 only after wake-up W5a (Phase 2 done; [`08-handoffs.md`](08-handoffs.md) section 2b); the other tasks wait
for W5b.

**Why.** The user imports a PDF and gets the sheet as printed, with the choices the brief asks for in the drawing.

**Read first:** this plan (section 2.3); `08-implementation-phase-2.md`; `08-implementation-phase-4.md` section 9.13; `08-implementation-subphase-3.1.5.md` and `08-implementation-subphase-3.1.6.md` (the frozen reader: layer 1 and the mixed reader); [`07-plan.md`](../07-pdf-sheet-reader/07-plan.md)
section 10 (Phases 6 to 9); `aitu-backend/src/aitu_backend/pdf_piece/`; `aitu-frontend/src/state/pdfImport.ts`; `context/frontend/sheet-page.md`;
[`guideline-minimal-ui.md`](../../guidelines/guideline-minimal-ui.md).

**Tasks:**
- **5.1** Study (subagent: Sonnet 5.5, read only): the PDF job of 07, the printed sheet, the note toolbox, the cursor and the Speed field.
- **5.2** The new OCR in the backend: the run-time part of `aitu_ocr` moved into `aitu_backend/ocr/`; the PDF job uses it (compases in parallel on
  the GPU through the GPU queue, the CPU on cores 16-31 when the GPU is busy); the second pass writes `notes.pmn` and the printed `sheet.f1`; the old
  reader `aitu_backend/omr/` and its tie logic are removed.
- **5.3** The drawing in the app: the extra space of bar lines and grupos with the cursor that keeps the time; on click of a note, the other names
  of the same key as suggestions (Fa doble sostenido as Sol, Si sostenido as Do); the pentagramas extra: choose, per passage, which pentagrama of
  the hand is the main one, and remove the other; every step undoable.
- **5.4** The PDF choice visible for every user (today hidden by `pdfImport.ts`); the AI stays refused on a printed sheet, as in 07.
- **5.5** The real test: the user's Op. 2 and two other PDFs read in the app; a gallery of their pages beside the print, checked zoomed in.
  HUMAN INTERVENTION: the user looks at the pieces.
- **5.6** Documentation: `documentation/services/backend/pdf-reader.md` and a page in `context/backend/`, the pages this plan made false
  (`sheet-f1.md`, `sheet-drawing.md`), the 07 README (closed, replaced by 08), `context/implementations/README.md`, `00-index.md`;
  `scripts/docs/check-links.py` passes. Merge into `master` at the user's word.

**Done when:** a PDF imported in the app reads with the new OCR, draws as printed with the rules of section 2.3, and the user accepted the pieces.

## 9. Change log

| Date | Phase | Change |
|---|---|---|
| 2026-11-29 | plan | Written from `08-prompt.md` |
| 2026-11-30 | plan | Phase 3 starts early, at the same time as Phases 1 and 2 (the user); gates and messages in `08-handoffs.md` |
| 2026-11-30 | plan | Phases 4 and 5 open as idle sessions woken by messages, each with early tasks (W4a, W5a) and a full start (W4b, W5b) (the user) |
| 2026-11-30 | 2 | Phase 2 done. Section 2.8: the vision check of render and compare is Opus 5.5, not Sonnet 5.5 (pilot on 69 pairs with planted errors: Opus found 43 of 46, Sonnet 32, Haiku 19). The annotation writes the printed sign before the letter (`#F5`). The engine places every head by the octava line its column has, for every piece |
| 2026-11-30 | 1 | Phase 1 done. Task 1.4 used three fresh sets of 200 pages (round-a, round-b, round-c), one per fix round, and passed on round-c (líneas 99.54 %, compases 99.33 %); the segment JSON also holds `key`, `clefs` and `time_sig` per línea for Phase 3; suspect pages listed in `dataset/segments/suspect-pages.csv` |
| 2026-11-30 | 3 | Acceptance of a ground truth (section 2.8) in Phase 3: no model reached 19 of 20 in the pilot (Opus 5.5 high 50 of 60 crops, Sonnet 5.5 high 44 of 60; Haiku 5.5 8 of 20), so: two independent readings per crop (batch 1: Sonnet high + Opus high; from batch 2, after the user's instruction on Opus: two Sonnet high readings), the agreement compared by a script, an Opus 5.5 judge for each disagreement, then the render-and-compare check (Opus 5.5; Sonnet 5.5 only for crops where a Sonnet and an Opus reading agreed), an Opus fixer for flagged crops, and the Opus audits. The finder is Sonnet 5.5 with no verifier; the check also answers whether each subsection is shown. At most about 6 Opus agents at once. DeepSeek and Grok are not used for images (task 3.2) |
| 2026-11-30 | 4 | W4a done. The generator draws with Verovio 6.4.1 through a new `.ann` -> MEI converter (run with `uv run --with`, not a dependency of the backend). On the pilot the 07 reader finds 96.8 % of the heads, so the first draft of 4.3 starts from structure after the heads (stem tips, tuplet numbers) and measures the networks of 07 as the first variant of the detector |
| 2026-12-13 | 5 | Task 5.2 takes Phase 3B's scene-9 to the app as a generated copy of the lab (`ocr/lab/export_app.py` -> `aitu_backend/ocr/core/` and `granular/`, a test checks it equals the lab), not a move; the reading runs in a child process on the GPU too (the reader caps the GPU memory of its process); weights in `<AITU_OMR_MODELS>/ocr08/`. Measured: about 30 s a page on the GPU (the 2 s of the plan is not reached), about 2.5 min on the CPU. The app draws with its own spacing, not the printed one (F1 holds no x) |
| 2026-12-07 | 3.1 | Phase 3.1 added ([`08-plan-phase-3.1.md`](08-plan-phase-3.1.md)); Phase 4 stopped and replaced by it (tasks 4.4 to 4.8 move there); Phase 5 depends on Phase 3.1; W5b is given by subphase 3.1.6 |
| 2026-12-05 | 3 | Phase 3 done. Section 2.8 ran in the user's form (2026-11-30): every step on Sonnet 5.5 (two readings, judge, check-and-fix); the Opus audits were replaced by the user's review of the gallery (three rounds) and an Opus 5.5 re-reading of the 479 riskiest unreviewed crops through the API. Dataset: 1 534 crops (train 1 102, val 261, test 171; 113 with every sample rejected), 3 795 accepted samples; 31 subsections below their size of section 2.7 (rare cases for synthetic samples in Phase 4, train only), 47 below 5 in test. Baseline07 on val: accuracy 0.329, intra-muestra 0.786, notas 0.910 (695 samples). W4b ready |
