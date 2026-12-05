# 08 Phase 4: the categories of the error map

Only AI agents read this file. The orchestrator of Phase 4 wrote it (2026-11-30); `head-double`, `three-staff` and `rests` added on 2026-12-05 (format of Phase 3, round 3). Every agent that reads the errors of an OCR on the benchmark
uses these words, so that the counts of several agents can be added.

## 1. What one row is

One row per wrong, missing or extra **item** of a reading against the ground truth of a crop (an item is a head or a mark, format section 11).
A whole grupo that is wrong for one reason is ONE row with `n_items` = the heads it makes wrong. Rows go to a JSONL file, one JSON object per line:

```json
{"crop": "<crop id>", "truth": "U: #F4,A4:8 up b1=1/2", "reading": "U: F4,A4:8 up b1", "step": "signs", "kind": "sign-missed",
 "n_items": 1, "counts_for": "intra", "cause": "small sharp touches the head", "sure": true}
```

- `truth`, `reading`: the text of the unit or mark on each side (empty string when the item is missing or extra).
- `counts_for`: `notas` when the error makes a head wrong for `accuracy (notas)` (pentagrama, place or column), else `intra` (`none` for an item
  the metrics do not score).
- `cause`: at most 12 words, what in the PRINT made the reader fail, seen on the crop image enlarged. Write `unknown` when you cannot see it.
- `sure`: false when you are not sure of the step or the cause.

## 2. Steps and kinds

| `step` | `kind` |
|---|---|
| `staffs` | `staff-missed` (a pentagrama of the crop not found), `staff-wrong` (lines at a wrong place: every head off by the same amount), `crop-cut` (the reading holds items of a neighbour compás or línea, or lost items at the edge) |
| `heads` | `head-missed`, `head-extra` (ink that is not a head and not text: a piece of a beam, a slur end, a rest), `head-place` (one line or space off; say if on ledger lines), `head-staff` (right height, wrong pentagrama), `head-double` (the same note printed twice, format section 4, read as two notes, or the reverse) |
| `head-kind` | `hollow-filled` (a blanca or redonda read filled or the reverse), `whole-in-chord` (a redonda beside a chord) |
| `size` | `small-as-normal` (a `gr`, `gr/` or `sm` read as normal), `normal-as-small`, `gr-sm-mixed` (small, but the wrong one of `gr`, `gr/`, `sm`) |
| `stems` | `stem-side`, `unit-split` (one chord read as two units), `unit-merged`, `second-stem` (a head with two stems, `=`) |
| `beams` | `count` (wrong number of líneas gruesas, so a wrong figure), `sub-grupo` (the break of a sub-grupo missed or invented), `short-beam` (a short línea gruesa missed or on the wrong side), `members` (a unit in the wrong grupo, a grupo split or two joined), `not-a-beam` (a tuplet bracket, a slur, text read as a línea gruesa), `cross` (a grupo across the pentagramas or the bar line) |
| `flags` | `flag-count` (a note with ganchos given the wrong figure), `flag-false` (a fingering or other ink read as a gancho) |
| `figures` | `figure-other` (a wrong figure that is not from beams, flags or the head kind) |
| `signs` | `sign-missed`, `sign-extra` (say what the ink was: fingering, text, a piece of a head), `sign-kind` (sharp for natural...), `sign-head` (given to the wrong head) |
| `dots` | `dot-missed`, `dot-extra` (a picado or other dot read as a puntillo) |
| `columns` | `column-split` (heads of one vertical line read as two columns; also a nota colgando or a nota de adorno over the other pentagrama given its own column), `column-merged`, `column-order` |
| `text` | `text-as-head` (a letter "o", a "0", a digit, a dynamic read as a head) |
| `clefs` | `clef-missed`, `clef-extra`, `clef-kind`, `clef-place` (right clef, wrong gap between columns) |
| `keys` | `key-missed`, `key-extra`, `key-count` |
| `bars` | `bar-missed`, `bar-extra`, `bar-kind` |
| `octavas` | `octava-missed`, `octava-extra`, `octava-ends` |
| `trinos` | `trino-missed`, `trino-extra`, `trino-kind`, `zzend` |
| `tuplets` | `number-missed`, `number-extra`, `number-cover` (the right number over the wrong units) |
| `ties` | `tie-in` (the `~` missing or extra) |
| `extra-staff` | `extra-staff` (items of a small pentagrama extra, `X` or `Y`), `three-staff` (a línea of three pentagramas of one size, `U L X` all played: a pentagrama lost, read as small, or its grupos across the pentagramas broken) |
| `rests` | `rest-missed`, `rest-extra`, `rest-kind` (a column of silencios, `rest 8`; format section 7). Not scored today (`SCORE_RESTS = False`): write the row, `counts_for` `none` |
| `adapter` | `adapter-limit` (a field that this OCR's adapter can never write; for the 07 reader: the kind of a bar line, the `~`, a pentagrama extra, the notas de adorno that close a trino) |
| `truth` | `truth-doubt` (you looked at the crop enlarged and believe the GROUND TRUTH is wrong; say what the print shows) |
| `other` | `other` (say what) |

A reading that is empty or does not parse is one row `{"step": "other", "kind": "unreadable", "n_items": <items of the truth>}`.
