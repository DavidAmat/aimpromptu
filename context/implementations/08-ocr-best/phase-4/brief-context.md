# 08 Phase 4: the context every subagent of the phase reads

Only AI agents read this file. It is the shared part of every brief of Phase 4 (plan [`08-plan.md`](../08-plan.md), section 7). The orchestrator
(session `Fase 4`, Fable 5.2) wrote it on 2026-11-30; sections 2, 3 and 5 updated on 2026-12-05 for W4b (orchestrator Opus 5.5).

## 1. What we build

A new OCR of printed piano sheets (an OMR reader). The user owns thousands of PDF pages (271 PDFs, 6 867 unique pages, 44 prints: Chopin,
Beethoven, Mozart, Schubert, Schumann, Liszt, Brahms, Debussy, Rachmaninoff; scans of old and new editions, a few vector PDFs).

- **Input:** a PDF page. A segmenter (Phase 1, done by other agents, `aitu-backend/ocr/aitu_ocr/segment/`) cuts it into líneas (systems of two
  pentagramas, sometimes three) and compases (bars), with boxes.
- **Output:** for each compás, an **annotation** (`.ann`): a small text, one line per column of noteheads, left to right, with for each
  notehead its pentagrama, its pitch as printed (place on the staff read with the clef), the printed accidental, its figure, dots, small size
  (grace note `gr`, `gr/`, small in time `sm`), and the exact beam structure (grupo id, number of beams on the left and right of each stem, stem
  side, two stems on one head), plus marks: bar lines and their kind, clefs and clef changes, key signatures, octava lines, trills, tuplet numbers.
  The format is [`08-annotation-format.md`](../08-annotation-format.md), sections 1 to 11.
- **Ignored on purpose:** rests, slurs and ties (one exception, `~`), dynamics, staccato dots, hairpins, fingering, all text, pedal marks,
  arpeggio signs, fermatas. None of them may become a notehead.
- A second pass (exists, `aitu_ocr/second_pass/`) turns the annotations of a línea into the notes that sound and the sheet the app draws.

## 2. How it is measured

A dataset of real crops (one compás or 2-3 compases, cut with a margin, 24 px per staff space) with a ground truth annotation written by LLMs
and checked by Sonnet 5.5 and Opus 5.5 and by the user (three review rounds); 100 subsections of 16 sections (figuras, grupos, tresillos,
adorno, alteraciones, claves, armaduras, trinos, octavas, lineas-adicionales, manos, puntos, compases, pentagramas-extra, ruido, densidad).
The dataset is frozen (`aitu-backend/ocr/dataset/samples/`): 1 534 crops, 1 421 with a truth (`ann/`), 3 795 accepted samples;
`splits.csv`: train 1 102, val 261, test 171 crops (val: 243 crops with a truth, 695 samples). 31 subsections are below their minimum: they
get synthetic samples in train only. Three metrics (plan section 2.6): `accuracy` (share of samples fully right),
`accuracy (intra-muestra)` (right items over items, per sample), `accuracy (notas)` (noteheads with the right pentagrama, place and column).
Runner: `cd aitu-backend && PYTHONPATH=ocr uv run python -m lab.bench --ocr <name> --split <split>`; an OCR is one file in `ocr/lab/ocrs/`.
Runner settings of every number of the phase (the same as the baseline): the rejected samples of crops that have a truth are counted (41 in
val), and `aitu_ocr.metrics.compare.SCORE_RESTS = False` (truths read before review round 3 hold no `rest` line). Say so with every number.

## 3. What exists today (the baseline)

The reader of implementation 07 (`aitu-backend/src/aitu_backend/omr/`, read-only): staff lines by image processing, two small segmentation
networks (3.5 M parameters each: maps of heads, signs, stems, beams, curves), a text detector, then rules (symbols, assembly, rhythm).

- On the Chopin Paderewski scans it was tuned on: 98 % of notes found, 89 % exact beam groups. **On val** (`--run baseline07-val-final`,
  243 crops, 695 samples; 4 unreadable, 10 invalid): **accuracy 0.329, intra-muestra 0.786, notas 0.910**. Readings
  `/mnt/ssd2/aimpromptu/ocr/runs/baseline07-val-final/val/ann/`, report `http://192.168.0.112:8099/08/runs/baseline07-val-final/val/report.html`.
  On the 60 pilot crops it was 0.464 / 0.874 / 0.968: the full dataset is much harder.
- Known errors: small accidentals that touch a head; fingering read as a double sharp or a flag; a tuplet bracket read as a beam; grace notes
  against normal notes (head size); faint ledger lines; sub-groups inside a beam group (6 = 3+3), short beams of one note, two beams printed so
  close that they look like one; the letters "o" and "0" read as hollow heads; a whole note beside a chord; trills; staffs of a third size
  (ossia); notes of one hand printed on the staff of the other.
- 1.5 s per page on the GPU, 42 s on 4 CPU threads.

## 4. What LLMs do on the same crops (the teacher, not the product)

Claude Opus 5.5 with a zoom tool reads 50 of 60 crops fully right, Sonnet 5.5 44 of 60, at 3.5 minutes and about 72 000 tokens per compás. So an
LLM is too slow and too dear at run time, but it can write ground truth and pseudo-labels (thousands of crops, not millions).

## 5. Limits of the product

- **Programmatic at run time:** no LLM call, with one experiment: the **mixed reader** (the user, 2026-12-05) draws the OCR's findings on
  the crop as hints and a cheaper vision LLM (first GPT-6.2 Sol, low reasoning, through Cursor) writes the annotation. It is measured like
  any OCR, with its cost and time per page. **The user decided (2026-12-05) that the mixed reader may run in the app**, with the
  programmatic OCR as its fallback and as the source of its hints (on val: mixed 0.624 / 0.907 / 0.965, OCR alone 0.396 / 0.795 / 0.916).
  Networks are allowed.
- **Speed:** a page in at most 2 s on the GPU with all its compases in one batch. One GPU of 24 GB, shared: count on 8 to 10 GB.
  A CPU fallback (16 slow cores, 4 to 6 threads) must exist, speed measured.
- **Training:** on the same single GPU, shared, so days and not weeks; the labelled real data is symbolic (annotations, no pixel boxes).
- **License:** the app is the user's own product and may become commercial. For every model, code base and dataset say the license and
  whether weights and data may be used in a commercial product. AGPL, GPL and non-commercial sources are for ideas only.
- Today is 2026-12-05. Look for the work of 2024 to 2026 first; the older studies of the project are in the research repository
  (`/home/david/Documents/projects/music/poc-aitu-research/context/implementation-plans/02-reading-pdf-sheets/research/`).

## 6. Rules for a subagent

- Write only the files your brief names. Do not commit, push, install into the backend's venv, or edit `aitu-backend/src`.
- Never read the test split: the PDFs listed in `aitu-backend/ocr/dataset/test-pdfs.csv` are closed to every tool, prompt and training.
- No image of a scan goes into git: images live under `/mnt/ssd2/aimpromptu/ocr/`.
- CPU jobs only on cores 16-31 (`taskset -c 16-31`) with at most 4 threads. The GPU only if the brief says so.
- In the report, separate what you measured or read at the source from what you assume. Give paths and numbers, not file contents.
