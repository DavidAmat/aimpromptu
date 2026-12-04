# lab/prompts: the dataset workers (implementation 08, task 3.1)

Two kinds of LLM workers build the dataset (plan 08, section 6): the **pattern finder** looks at one línea and proposes
samples; the **transcriber** writes the `.ann` of one crop. This folder holds their prompts and the image tools they
call. Format: `context/implementations/08-ocr-best/08-annotation-format.md`; ontology: `dataset/ontology.yaml`.

| File | What it is |
|---|---|
| `pattern_finder.md` | the prompt of a pattern finder (about 1 300 words) |
| `ontology-compact.txt` | the ontology, one line `section/slug: def` per subsection (about 1 050 words); remake it after an ontology change |
| `transcriber.md` | the prompt of a transcriber: the format in short (sections 1-11 as of 2026-11-30 01:50, G1), the fixed procedure (grid, measured lines, zoom list, sizes against the línea, validator), two examples; about 4 700 words after the user's review round 2 (2026-12-04: armadura counted in both pentagramas, clefs from LINEA, chords and seconds, columns in four ordered tests, the same note printed twice, signs by their strokes, small heads measured, fingering is never a number, three pentagramas) |
| `images.py` | `linea`, `crop` (+ `--context`, `--linea-image`), `zoom`, `grid`, `lines` (the y and note of each staff line), `extent` (left and right x of one head), `size`, `ontology`; `linea` and `crop` print `key_hint` (the segmenter's armadura of the línea) |
| `check_proposals.py` | checks a finder's JSON (also its armadura against the segmenter's `key`); `--samples` writes the sample rows |

All commands run from `aitu-backend` with
`PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python` (below: `T`). Every command of
`images.py` prints one JSON line (paths, sizes, token estimate) or `{"error": ...}` with exit code 1. Images go under
`/mnt/ssd2/aimpromptu/ocr/` (never into git).

## Pages and numbers

`images.py` reads the **stored** page JSON (`dataset/segments/<pdf_id>/p<NNNN>.json`, via `load_page`) and segments
fresh only when none is stored (`"fresh": true` in its output). Compás numbers are the indexes of the segmenter in
the línea (from 1), so the finder, the crop and the sample must use **one segmenter version**: every output carries
`seg_version`; when Phase 1 rewrites a page JSON, make the línea image again before a finder looks at it, and do not cut
crops of old proposals from a newer JSON without checking `seg_version`.

The segmenter stores per línea (since seg-3) the armadura it counts (`key`: sharps > 0, flats < 0) and the clefs.
`images.py linea` and `crop` print it as `key_hint` (`4b`). The **ctx line comes from the finder** (it reads the línea
start and the clef and armadura changes before each proposal) and is checked by `check_proposals.py`: an **error** when
the línea ctx `key=` differs from the segmenter's `key`, a warning only when the finder's `note` says
`key: counted <its key> ...` (a recount; in round 2 the finder's key was wrong on 129 crops, the segmenter right on 122
of them and wrong on 53 others). The ctx is passed to the transcriber, who checks it: the clefs against `LINEA`, the
armadura counted in both pentagramas, with `KEY HINT` as a second opinion.

Pentagrama names (`pentagrama_names`): the pentagramas of normal size are `U`, `L`, `X` from top to bottom whatever
their segmenter role (a piano on three pentagramas, a `single` with an `extra` of the same size); only the small ones
take the free names of `X`, `Y` (shown as `X(ossia,small)`). Format section 3.

## The pattern finder

1. Make the línea image: `T -m lab.prompts.images linea <pdf_id> <page> <linea> <dir>/<pdf_id>__p<NNNN>__l<L>.linea.png`
   (13 px per staff space, at most 1 800 px wide; compás numbers in a band above, a tick per bar line found, the
   context zone tinted).
2. Send a Claude subagent this brief (placeholders in braces):

```text
You are a pattern finder of the OCR dataset. Read /home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts/pattern_finder.md and follow it exactly.
Read the ontology list: /home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts/ontology-compact.txt
Línea id: {LINEA_ID}. Pentagramas, top to bottom: {PENTAGRAMAS}. Compases: 1 to {N}.
KEY HINT: {KEY_HINT or "none"}
Image: {LINEA_PNG}
WANTED: {WANTED or "none (propose any subsection)"}
Write your JSON to {OUT_JSON}, then check it and fix every error until it prints ok:
cd /home/david/Documents/projects/music/aimpromptu/aitu-backend && PYTHONPATH=ocr:src CUDA_VISIBLE_DEVICES= taskset -c 16-31 .venv/bin/python -m lab.prompts.check_proposals {OUT_JSON}{ --wanted A,B when WANTED is given}
Do not read other files. Your final answer is only the path {OUT_JSON}.
```

`{PENTAGRAMAS}` is the `pentagramas` field of the `linea` command (`U L`, `U L X`, or `X(ossia,small) U L`);
`{KEY_HINT}` its `key_hint`. Without Bash (an
API call), send the prompt, the ontology and the image, ask for the JSON only, and run the checker yourself.

3. Check and turn into samples: `T -m lab.prompts.check_proposals F.json [--wanted ...] --samples F.samples.jsonl --finder <model>`.
   One row per (crop, subsection): `id` (`<crop>#<subsection>`), `crop`, `compases`, `section`, `subsection`, `ctx`,
   `shows` (the finder's `where`), `confidence`, `seg_version`, `proposed_by`.

## The transcriber

1. Cut the crop, the context strip and the línea image:
   `T -m lab.prompts.images crop <pdf_id> <page> <linea> <A>[-<B>] <dir>/<crop id>.png --context <dir>/<crop id>.ctx.png --linea-image <dir>/<crop id>.linea.png --ctx "<ctx of the sample>"`
   (24 px per staff space, margin 1 staff space as the segmenter's `crop`; the context strip goes 3 staff spaces past
   the segmenter's context zone, so a long armadura is not cut; the línea at 13 px per staff space with the
   crop framed in green, so the transcriber judges small heads against the normal heads of the línea; the output gives
   `first_of_linea` = FIRST).
2. Send a Claude subagent this brief:

```text
You are a transcriber of the OCR dataset. Read /home/david/Documents/projects/music/aimpromptu/aitu-backend/ocr/lab/prompts/transcriber.md and follow its procedure exactly (the zoom step is required).
CROP: {CROP_PNG}
CONTEXT: {CONTEXT_PNG}
LINEA: {LINEA_PNG}
CTX: {CTX}
KEY HINT: {key_hint of the crop command, or "none"}
FIRST: {yes|no}
OUT: {OUT_ANN}
WORK: {WORK_DIR}
Do not read other files. Your final answer is only the path {OUT_ANN}.
```

Do **not** pass the finder's `where` text or another transcription: the two readings of plan section 2.8 must be
independent. Give each reading its own `OUT` and `WORK`. The transcriber validates with `gold.py check` (prints
`<file>: ok`); `python -m aitu_ocr.annotation check` prints nothing on success, which a worker read as unclear.
`gold.py check` adds three warnings of the review (round 2) to the validator's: `number-no-grupo` (a `t` tag on a unit
with no `b`), `number-count` (a `t<id>=<n>` on a number of columns other than `<n>`, not for a grupo that goes on
outside the crop: often fingering) and `key-start` (a crop that starts a línea with a `key` mark, or none, that differs
from the ctx `key=`).

3. Compare two readings (`a` = the first or the truth): `T ocr/lab/gold.py diff a.ann b.ann` (prints `agree`, or the
   metrics and each difference). `T -m aitu_ocr.annotation check X.ann` validates one file.

## Image sizes and cost

Image tokens of a Claude request are about width × height / 750 (at most about 4 800 per image; current models take
up to 2 576 px on the long edge without downscaling). Measured on the smoke pages:

| Image | Size (px) | Tokens |
|---|---|---|
| línea, 13 px per staff space (Paderewski ballade, 6 compases) | 1 481 × 332 | 656 |
| línea, capped at 1 800 px (Rachmaninoff concerto 3, 7 compases, 12.3 px per space) | 1 800 × 344 | 826 |
| crop, 1 compás, 24 px per staff space | 509 × 581 to 533 × 636 | 390 to 450 |
| context strip | 140 to 231 × 581 to 636 | 120 to 180 |
| línea image of a crop (`--linea-image`) | up to 1 800 × 344 | 650 to 830 |
| grid of a crop (+ 34 px margins) | about 550 × 620 | about 450 |
| one zoom, box 100 × 100 at `--scale 3` | 300 × 300 | 120 |

One finder call: prompt and ontology about 3 000 tokens of text + one línea image (650 to 830) + the JSON out (300 to
800). One transcriber call: prompt about 4 500 tokens + crop, context, línea and grid (about 1 800) + 10 to 20 zooms
(1 500 to 5 000) + the `.ann` and the validator runs. Measured: two Opus 5.5 subagent transcriptions of a 1-compás
crop with 30 heads (example 17) used 72 600 and 75 000 subagent tokens (the whole agent context summed over its
turns), 27 to 30 tool calls, 3 to 3.5 minutes each.
