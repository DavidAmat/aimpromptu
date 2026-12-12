# lab/granular/checker: the LLM as a checker (Phase 3B.3.4)

Plan: `context/implementations/08-ocr-best/08-plan-phase-3B.md` section 6.4. Notes: `08-implementation-phase-3B.3.4.md`. Owner: the 3B.3.4 session.
Only this folder, `ocr/tests/test_granular_checker*.py` and the notes are edited here; everything else is imported.

The idea: code reads the crop into an annotation; the LLM sees the crop, one zoomed patch per compás and pentagrama with every head boxed and
numbered, and the proposed notes as a list; it answers **only** with small corrections from a closed list, each naming a head box, or nothing.
Code applies them and refuses what is not on the list. A checker that breaks more right things than it fixes is not kept.

Lesson of 3.1.3 (D16): an LLM asked to edit a bad reading kept the reading's errors; here the reading is good (the reader of 3B.3.2) and the
LLM only looks for a few wrong heads, so the question is narrow and the answer short.

## 1. Data

- Crops: granular `val` only (190 crops, 169 líneas; `lab.granular.det.silencios.known.crops_of("val")`). Granular `test` and pasajes `val` /
  `test` are never opened here (3B.3.5 reads them once). Granular `train` crops may be used for prompt examples, never for a number.
- Images: `/mnt/ssd2/aimpromptu/ocr/crops/dataset/<crop>.png` (24 px per staff space), `<crop>.linea.png` (the whole línea).
- Truth: `ocr/dataset/samples/ann/<crop>.ann`. OCR of today (staff lines, heads, bars): `/mnt/ssd2/aimpromptu/ocr/granular/ocr/<crop>.json`.
- Runs, inputs, answers: `/mnt/ssd2/aimpromptu/ocr/granular/checker/` (`boxes/`, `planted/<set>/`, `inputs/<set>/<variant>/`, `answers/<set>/<model>-<variant>/`,
  `calls.jsonl`).

## 2. The box file (agreed with 3B.3.2; the reader writes it next to every `.ann`)

`<crop>.boxes.json`:

    {"crop": "...", "heads": [{"line": i, "part": "U", "unit": k, "head": j, "name": "C5", "box": [x0, y0, x1, y1], "id": ..., "est": false}],
     "marks": [{"line": i, "kind": "bar"|"clef"|"key"|"8va"|..., "box": [...] or null, "id": ...}]}

- `line` = 0-based index of the line in the `.ann` text as written (`ann 1` is line 0, so the ctx is line 1); `part` = pentagrama; `unit` =
  index of the unit in that part of the column; `head` = index of the head in the unit, lowest first as written; `box` in crop pixels (24 px
  per staff space). `est` = true when the box was not measured on the ink (put at the head's column and place).
- Until the reader's files exist (`/mnt/ssd2/aimpromptu/ocr/granular/reader/perfect/`), `boxmap.py` makes the same file for a truth: every truth
  head aligned to the OCR heads of the crop by pentagrama, place and column order; a head with no OCR partner gets an estimated box (`est`).

## 3. Planted errors: 3B.3.3's `lab/granular/checks/plant.py` (its README section 3)

`plant(ann_text, kind, rng) -> (new_ann_text, record) | None`; the ready sets `/mnt/ssd2/aimpromptu/ocr/granular/checks/planted-val.jsonl`
(one line per crop and kind) and `planted-mixed-val.jsonl`. The box file of a planted text is made by `boxmap.py` on the planted text itself
(as the reader would: a lost head has no box though its ink is in the image; an extra head has no ink, so an estimated box at its place; a head
at a wrong place is matched to the printed head of its column within 2 steps, so its box is on the ink and its name is wrong).
Sets: `p30` = 30 val crops, one error each, kinds in turn (figure, place, alteracion, clave, puntillo, lost-note, extra-note, bar), seed
20261212; `c10` = 10 other val crops with no error (to count the corrections made on right readings).

## 4. What the LLM gets (`inputs.py`)

`build(crop, ann_text, boxes, out_dir, variant, doubts=None) -> {"prompt": str, "images": [paths], "ids": {"h1": (line, part, unit, head), ...}}`

- Image 1: the clean crop at 16 px per staff space (the scale of 3.1.3's B16).
- Images 2..n: one patch per compás and pentagrama (compases cut at the OCR bar lines `bars` of the crop's OCR JSON; the pentagrama from its
  staff lines, 3 staff spaces of margin above and below, plus every boxed head of that pentagrama), at 40 px per staff space, each head boxed (2 px)
  with its id (`h1`, `h2`... in the order of the listing: columns left to right, then pentagramas top to bottom, heads lowest first) written
  beside the box. Nothing else is drawn. At most 8 patches: with more compases, two neighbours share a patch.
- The text: the ctx in words (the clef of each pentagrama and the armadura at the left edge), then the proposed notes, one line per head:
  `h7  compás 2  U  A5  sign: none  figure: corchea, in grupo 1  puntillos: 0  [patch 3]`, the figure in words (redonda, blanca, negra,
  corchea, semicorchea, fusa, semifusa), notas de adorno marked `adorno`; the marks (clef, key, octava) as lines in their place. The doubts of
  3B.3.3, when given, as one line each under the heads they name.
- The answer asked: JSON only, `{"corrections": [...]}` (an empty list = the reading is right).

## 5. The closed list of corrections (`corrections.py`)

What the LLM may answer; code turns each one into the edits of 3B.3.3's `lab/granular/checks/edits.py` (its README section 2) and applies them
with `edits.apply`. The ids are those of the listing (`h7` = column, pentagrama, unit, head).

| op | fields | the edits |
|---|---|---|
| `place` | `head`, `to` (letter and octave, e.g. `"D5"`) | `place` (sign kept) |
| `sign` | `head`, `to` (`"#"`, `"b"`, `"n"`, `"x"`, `"bb"` or `"none"`) | `sign` |
| `figure` | `head`, `to` (`"1"` ... `"64"`, one `.` per puntillo: `"8."`) | `figure` and/or `dots` of the head's unit |
| `remove` | `head` | `remove-head` |
| `add` | `beside` (a head id), `where` (`"chord"`: into its unit; `"column"`: a new unit of `staff` in its column; `"after"`: a new column right after its column), `note` (e.g. `"#F4"`), `staff` and `figure` (for column / after) | `add-head`, `add-unit` or `add-column` |

Every correction may carry `"why"` (a few words), ignored by code. `apply(ann_text, ids, corrections) -> (new_ann_text, applied, refused)`:
each correction is checked alone first (unknown op or id, bad value, an edit that `edits.apply` refuses: refused with its reason); then the
accepted ones go to `edits.apply` together (all addresses refer to the proposed text); two corrections on one head: the first wins.

## 6. The score (`score.py`)

Against the truth with `aitu_ocr.metrics.compare` (critical differences only, as the plan's metric): per crop `before` = critical differences of
the proposed annotation, `after` = of the corrected one; per correction its effect alone (applied alone to the proposed annotation): `fix`
(critical count down), `break` (up), `none`. Totals per set and model: planted errors fixed, corrections that fix, that break, that do nothing,
refused; crops better / worse / same; the three metrics before and after; calls, tokens, seconds. **Kept only when fixes > breaks on p30 and
the breaks on c10 are near 0.**

## 7. The models (`run.py`)

- GPT-6.2 Sol, effort low, only through `lab/llm/codex_vision.call` with the stops of `lab/granular/sol.py` (`meter_over`, `stop_fn`; 5-hour 60 %,
  weekly 85 %), log `/mnt/ssd2/aimpromptu/ocr/granular/checker/calls.jsonl`, at most 3 calls at once.
- Sonnet 5.5 through `claude -p --model claude-sonnet-5-5` (the image paths in the prompt, only the Read tool allowed), at most 3 at once.
- One call per crop; one repair call when the answer is not JSON or names unknown ids (the refused list sent back), never more.
- CPU: cores 29-31 (`taskset -c 29-31`), 3 threads.

## 8. The kept checker (for 3B.3.5; measured in `08-implementation-phase-3B.3.4.md` sections 6 to 12)

Sonnet 5.5 (GPT-6.2 Sol low broke right notes ~5 times as often, and was throttled). Three steps, then the corrections combined:

    cd aitu-backend
    # 0. the inputs of a set: the reader's .ann + .boxes.json (see sets.py build_real for the folder layout), prompt v2
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.sets --set real --variant v2
    # 1. one full pass per crop (prompt v2)
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.run --set real --model sonnet --variant v2 --jobs 3
    # 2. a second, neutral look at every `sign` and `add` correction (kept only when it agrees)  -> sonnetver-v2
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.verify --set real --run sonnet-v2
    # 3. one call per sure doubt of 3B.3.3 (with a column)  -> sonnetdoubt-v2
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.doubt_ask --set real
    # combined: the verified pass, then the doubt calls without their `add`s  -> best-v2; then the score
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.combine --set real --runs sonnetver-v2 sonnetdoubt-v2:-add --out best-v2
    PYTHONPATH=ocr taskset -c 29-31 uv run python -m lab.granular.checker.score --set real --runs best-v2

- The corrected annotation of a crop: `corrections.apply(proposed text, ids, best-v2 corrections)` (`score.score_crop` does it and keeps
  `new_text`).
- On the 190 real readings of granular val (3B.3.2 from 3B.3.1's scenes, 2026-12-12): .8316 / .9809 / .9733 -> **.8579 / .9856 / .9835**,
  critical 101 -> 65, 35 corrections that fix, 4 that break; ~1.4 Sonnet calls a crop (190 + 15 + 56), ~15 s a call, 3 at once.
- Not kept (measured): doubts inside the full prompt (v3), agreement of two passes, the union of two passes, Sol.
- Known weak spots: small becuadros read as bemoles (both calls); a missed note on the vertical line of the other hand (one pentagrama per
  patch); long runs of fusas / semifusas (beam counts); octave runs where the scene gave the sign to one head only (the octave-sign doubt
  finds 5 of 11).
