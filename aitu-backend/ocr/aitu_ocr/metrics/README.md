# aitu_ocr.metrics

The three metrics of plan section 2.6, by the rules of section 11 of `08-annotation-format.md`. Standard library;
imports only `aitu_ocr.annotation`.

- `compare(truth, read) -> Comparison` (Annotation or text; both compared in `canonical` form, kept in `.truth`, `.read`):
  `.pairs` (aligned columns), `.heads` (every truth head: `right`, `wrong` with `fields` from `FIELDS` = sign, figure,
  puntillos, size, tie, grupo, or `missing`), `.extra_heads`, `.items` (marks: `right`, `wrong` with a reason, `missing`,
  `extra`), the counts `heads_truth`, `heads_extra`, `heads_right_place`, `items_truth`, `items_extra`, `items_right`.
- `metrics(c)` gives `accuracy` (1 when `items_right == items_truth` and `items_extra == 0`), `accuracy (intra-muestra)`
  (`items_right / (items_truth + items_extra)`) and `accuracy (notas)` (`heads_right_place / (heads_truth + heads_extra)`),
  each 1.0 when its denominator is 0.
- `aggregate(rows)` over `(sample id, section, subsection, Comparison)`: global, by section, by subsection. `accuracy`
  is the share of fully right samples, `accuracy (intra-muestra)` the mean over samples, `accuracy (notas)` the pooled
  sum of right heads over the pooled sum of denominators (not a mean).
- `agree(a, b)`: fully right in both directions and the same context line (acceptance of a ground truth, plan 2.8).
- `diff_marks(c) -> DiffMarks`: the data of the diff drawing of the READING (no drawing code): each head `right`,
  `wrong-place` or `wrong-fields`; each unit `stem_wrong` (grupo or figure wrong on one of its heads, or a grupo unit
  with an unmatched head); the missing truth heads with the aligned reading column or the two around it; the wrong,
  missing and extra marks. Indices refer to `c.read` (canonical); `line` is the source line.

Choices (the docstring of `compare.py` has them all): heads match inside aligned columns by pentagrama and place,
one to one; two columns with no head in common are never aligned; a grupo is right when every unit of it has the
same heads, stem side and counts; a head's `grupo` field is wrong when one of its grupos is not wholly right or it is
in a grupo on one side only; the gap of a mark is the number of aligned pairs before it (for a clef and an octava
line, the pairs with a matched head of its pentagrama); a moved or changed mark is `wrong` (not missing + extra); an
octava line, a trino (kind, sign, `zzend` gap) and a printed number (`n`, covered heads) are one item each (a `rest` line,
a column of silencios, is an item like a bar line: its figure in its gap); the
context line is not an item; a reading that does not parse is empty, with `unreadable`.

Tests: `PYTHONPATH=ocr taskset -c 16-31 uv run python -m pytest ocr/tests/test_metrics_*.py -q`.
