# 08 Phase 4, task 4.1: the error map of the baseline on val (brief of one reader agent)

Only AI agents read this file. Orchestrator: session `Fase 4` (Opus 5.5), 2026-12-05.

## Goal

The reader of implementation 07 (the baseline OCR) was measured on the val split: accuracy 0.329, intra-muestra 0.786, notas 0.910 (243 crops,
695 samples). 157 val crops are not fully right. Each of 8 agents reads 20 of them and writes one row per wrong item, with the step of the
reader that failed and what in the print made it fail. The rows of all agents are added by a script, so the words must be exactly the
categories of the file below. The result decides where the new OCR must improve first.

## Read first

1. [`brief-context.md`](brief-context.md) (what we build, the measure, the rules of a subagent).
2. [`error-map-categories.md`](error-map-categories.md): the row format and the only allowed `step` and `kind` values.
3. [`../08-annotation-format.md`](../08-annotation-format.md) sections 1 to 11 (the annotation text; read it once, carefully).

## Inputs

- Your list: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/crops-part-<NN>.jsonl` (one crop per line: id, subsections, items, whether
  the reading is unreadable or invalid, whether a reading file exists).
- The truth: `aitu-backend/ocr/dataset/samples/ann/<crop>.ann`. The reading: `/mnt/ssd2/aimpromptu/ocr/runs/baseline07-val-final/val/ann/<crop>.ann`.
- The crop image (24 px per staff space): `/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png`; the whole línea: `<crop>.linea.png`.
- The differences (from `aitu-backend`):
  `PYTHONPATH=ocr:src .venv/bin/python ocr/lab/gold.py diff ocr/dataset/samples/ann/<crop>.ann /mnt/ssd2/aimpromptu/ocr/runs/baseline07-val-final/val/ann/<crop>.ann`
  (a = truth, b = reading; it prints the three metrics and one line per wrong head or mark).
- Enlarge a part of an image: `PYTHONPATH=ocr:src .venv/bin/python ocr/lab/gold.py zoom <image.png> <x0> <y0> <x1> <y1> --scale 3 --out <file>`
  (fractions 0..1), or `zoom <image.png> --grid 2x1 --out <prefix>`. Write zoom files only to
  `/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/zoom-part-<NN>/`. Then look at the file with your Read tool.

## Tasks

For each crop of your list, in order:

1. Run the diff. Group its lines into errors: a whole grupo wrong for one reason is ONE row with `n_items` = the heads it makes wrong; a run of
   extra heads from a neighbour compás is ONE `staffs / crop-cut` row.
2. Errors that need no image: the `~` missing or extra and the kind of a bar line (`bar double`, `bar final`, `bar repeat-*`) are
   `adapter / adapter-limit` (the 07 reader never writes them); a reading that is empty or does not parse is one `other / unreadable` row.
   Write these rows without opening the image.
3. Every other error: open the crop image, enlarge the place, and write the step, the kind and the cause (what in the PRINT made the reader
   fail, at most 12 words; `unknown` if you cannot see it). Set `sure` false when you are not sure.
4. When the image shows that the TRUTH is wrong, write a `truth / truth-doubt` row that says what the print shows. Do not change any truth.
5. Write one line per crop to `/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/notes-part-<NN>.jsonl`:
   `{"crop": ..., "rows": <n>, "note": "<at most 15 words: the main error>"}`.

Output: `/mnt/ssd2/aimpromptu/ocr/runs/phase4/error-map-val/rows-part-<NN>.jsonl`, one JSON object per line, exactly the fields of
`error-map-categories.md` section 1 (`crop`, `truth`, `reading`, `step`, `kind`, `n_items`, `counts_for`, `cause`, `sure`). Append each
crop's rows as soon as the crop is done, so a stop leaves the work done so far.

## Limits

- Write only the three paths of your part (`rows-part-<NN>.jsonl`, `notes-part-<NN>.jsonl`, `zoom-part-<NN>/`). 7 other agents write the
  other parts at the same time.
- Do not edit any file of the repository; do not commit. Never open a file of the test split (no test crop is in your list).
- CPU only, `taskset -c 16-31` is not needed for these short commands. No GPU.
- When a command fails, solve it (paths, `cd aitu-backend`). A refusal of permission is a stop: report the exact command.

## Final report (at most 200 words)

The number of crops done and of rows; the sum of `n_items` by step; the 3 most common causes in the print, with the count of crops each;
the truth doubts (crop id and what the print shows); what you could not do.
