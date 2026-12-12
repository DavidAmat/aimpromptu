# lab/granular/checks: the musical checks (Phase 3B.3.3)

Plan: `context/implementations/08-ocr-best/08-plan-phase-3B.md` section 6.3. Notes: `08-implementation-phase-3B.3.3.md`.
Code only: an annotation (`.ann` text) in, a list of doubts out. No image, no network, no GPU. The format: `08-annotation-format.md`.
Only the orchestrator of 3B.3.3 changes this contract; other sessions import it.

## 1. Addresses (used by doubts, fixes and planted errors)

- `column`: the 0-based index of the column **among the column lines only** (`Annotation.columns`, the `column` of
  `aitu_ocr.annotation.placed_heads`). Marks are not counted.
- `pentagrama`: `"U"`, `"L"`, `"X"`, `"Y"`.
- `unit`: the 0-based index of the unit in its part (the written order of that pentagrama in that column).
- `head`: the 0-based index of the head in its unit (the written order: lowest first).
- `line`: the 0-based index in `Annotation.lines` (columns and marks together), only for marks.
- `compas`: 0-based; compás k is what lies between the k-th and the (k+1)-th `bar` (the last one may have no closing bar).

## 2. A fix: a list of edits (`edits.py`)

`apply(ann_text, edits) -> new_ann_text`. Raises `EditError` on an edit that is not in this list, an address that does not exist, or a
result that does not parse or that the validator refuses. **Every address refers to the annotation given to `apply`** (not to the result
of the edits before it), so the order of a list does not matter. Two edits may touch one head or unit when they change different fields (`figure` + `dots`;
`place` + `sign`); two edits of the same field of one head or unit, or an edit of a head, unit or mark that another edit of the list
removes, are refused.

| `op` | fields | what it does |
|---|---|---|
| `place` | column, pentagrama, unit, head, `to` (`"D5"`) | the letter and octave of a head; its sign, `~` and `=` stay |
| `sign` | column, pentagrama, unit, head, `to` (`"#"`, `"b"`, `"n"`, `"x"`, `"bb"` or `null`) | the printed sign of a head |
| `figure` | column, pentagrama, unit, `to` (1 ... 64) | the figure of a unit; on a grupo, its written counts follow (short form when it fits) |
| `dots` | column, pentagrama, unit, `to` (0, 1, 2) | the puntillos of a unit |
| `again` | column, pentagrama, unit, head | the head becomes the second stem of the same head written in an earlier unit of the part (`=E5`, format 5.4); its sign and `~` go to that earlier head when it has none; refused when there is no such earlier head |
| `add-head` | column, pentagrama, unit, `head` (`"#F5"`) | a head into an existing unit, at its place in the order |
| `remove-head` | column, pentagrama, unit, head | a unit with no head left goes; a column with no unit left goes |
| `add-unit` | column, pentagrama, `unit` (unit text, `"E4:8 up b1"`) | a unit at the end of that part of that column (the part is made when missing) |
| `add-column` | `before` (a column index, or the number of columns for the end), `text` (a column line, `"U: E4:4 L: C3:4"`) | a new column line just before column `before`; the marks right before that column stay before the new one |
| `remove-mark` | line | a mark line |
| `add-mark` | `before` (a column index, or the number of columns for the end), `text` (`"bar"`, `"clef L treble"`) | a mark line just before column `before` (after the marks already there) |
| `clef` | pentagrama, `at` (`"ctx"` or the `line` of a clef mark), `to` (`"treble"`, `"bass"`, ...) | the clef of the ctx or of a clef mark; every head of that pentagrama read with that clef is renamed so that its place stays |

A fix of a doubt is a list of these edits; `apply` of the fix of a planted error on the planted text gives the truth back (same
`canonical`).

## 3. A planted error (`plant.py`)

`plant(ann_text, kind, rng) -> (new_ann_text, record) | None` (None: the annotation has no place for that kind). One error per call; the
result always parses and passes the validator. `kind` is one of `KINDS`:

| kind | variants |
|---|---|
| `figure` | a unit's figure twice or half (a gancho or a línea gruesa missed or added; blanca/negra; on a grupo, its counts follow) |
| `place` | a head 1 step up or down (most on ledger lines), or 2 |
| `alteracion` | a sign missed, a sign added, a sign of the other kind (`#`/`n`, `b`/`n`), a sign on the next head of its chord |
| `clave` | the clef of the ctx or of a clef mark changed (heads renamed, places kept), or a clef change lost (heads after it renamed) |
| `puntillo` | a puntillo missed or added |
| `lost-note` | a head of a chord lost, or a whole unit (and its column when it was alone) |
| `extra-note` | a head added to a chord, a head written twice (a second unit with the same head, as 3.1.3 rule 1), a unit in a new column |
| `bar` | a bar line lost, or one added inside a compás |

`record`: `{"kind", "variant", "column", "pentagrama", "unit", "head", "line", "compas", "before", "after", "fix"}`: the address in the
**truth** and in the planted text as far as it applies (`null` when not), what was there and what is there now (short text), and `fix`
(the edits of section 2 that turn the planted text back into the truth). `FREQ`: the weight of each kind for a mixed set (notes, section
2), and `plant_mixed(ann_text, rng)` draws the kind by `FREQ`.

Planted sets (CLI `python -m lab.granular.checks.plant`): `/mnt/ssd2/aimpromptu/ocr/granular/checks/planted-<split>.jsonl`, one line per
(crop, kind) where the kind has a place, and `planted-mixed-<split>.jsonl`, one error per crop drawn by `FREQ`; fixed seeds. A line:
`{"crop", "split", "kind", "truth" (text), "planted" (text), "record"}`.

## 4. A doubt (`doubts.py`)

`doubts(ann_text) -> list[dict]`, each `{"column", "pentagrama", "compas", "kind", "why", "fix", "sure"}`:
`column` / `pentagrama` as section 1 (`null` when the doubt is about a whole compás or crop), `why` a short sentence for an LLM, `fix` a
list of edits (section 2) or `null`, `sure`: `true` only for a kind that fires on at most 2 % of the right compases of the truths
(measured in `measure.py`). `KINDS_SURE` (23 kinds, 2026-12-12) and `FIX_AUTO` (the kinds whose fix is applied with no LLM: right 99
times of 100 on planted errors, at least 30 times: only `same-head`) are set from the measure. Every other fix is a proposal for the LLM.
The union of the sure kinds fires on 13.8 % (train) / 11.9 % (val) of right compases: a sure doubt is a strong hint, not a proof.
Measure: `python -m lab.granular.checks.measure --split train|val --sure-from-doubts` (train ~4 min, val ~40 s).

## 5. Data

- Truths: `dataset/samples/ann/<crop>.ann` of the crops of granular `train` and `val` (page group of `lab/granular/tiles.py` +
  `dataset/granular/splits.csv`; `data.crops(split)`). Granular `test` and pasajes `val`/`test` are never opened here.
- Outputs: `/mnt/ssd2/aimpromptu/ocr/granular/checks/`.
- CPU: `taskset -c 26-28`, 3 threads. Tests: `ocr/tests/test_granular_checks*.py`.
