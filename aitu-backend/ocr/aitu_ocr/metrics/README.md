# aitu_ocr.metrics

The three metrics of plan section 2.6, by the rules of section 11 of `08-annotation-format.md`. Standard library;
imports only `aitu_ocr.annotation`.

- `compare(truth, read) -> Comparison` (Annotation or text; both compared in `canonical` form, kept in `.truth`, `.read`):
  `.pairs` (aligned columns), `.heads` (every truth head: `right`, `wrong` with `fields` from `FIELDS` = sign, figure,
  puntillos, size, tie, grupo, or `missing`), `.extra_heads`, `.items` (marks: `right`, `wrong` with a reason, `missing`,
  `extra`), the counts `heads_truth`, `heads_extra`, `heads_right_place`, `items_truth`, `items_extra`, `items_right`.
- Severity (Phase 3.1, subphase 3.1.1; tables in sections 6 and 16 of `08-implementation-subphase-3.1.1.md`): every
  difference is `critical` (the notes, the value of the figures, the signs, the clefs, the armadura, the bar lines) or
  `minor` (the rest). CRITICAL: a head missing or extra, `sign`, `figure`, `puntillos`, a clef or an armadura wrong,
  missing, extra or moved, an octava line missing, extra, of another kind or lacking its start or end, a bar missing,
  extra or moved, the clef or armadura of the ctx line. MINOR: `tie`, `size`, `adorno` (`gr`/`gr/` against a normal or
  `sm` head), `adorno-figure` (a figure or puntillos difference between two notas de adorno), `tremolo` (the same heads in a hollow unit with no grupo, figure 1 or 2, and in a grupo of 3 or more
  beams, figure 32 or more: no critical `figure`), `column` (a column shift), `stems` (a head with two stems whose
  longest stem is equal), a grupo, a bar kind, an octava line with its start or end moved, every trino difference
  (missing, extra, sign, kind, zzend) and every tuplet-number difference. A head held by two stems (`=`) sounds for its
  longest stem: a different longest length is a critical `figure` (or `puntillos`), the order of the stems is no
  difference. Each head has `critical` and `minor` lists, `shift` (its partner by a column shift) and `severity`; each item a `severity`
  (`critical`/`minor`; `none` when right); `Comparison.grupo_units` the truth units with a grupo difference (minor, once
  per unit, never per head); `context_clef_differs` and `context_key_differs` (the ctx line: critical for the sample, not
  an item); the counts `heads_right_notas`, `heads_critical_extra`, `items_critical_truth`, `items_critical_extra`,
  `n_critical`, `n_minor`. A *column shift* (an unmatched truth head and an unmatched read head, same pentagrama and
  place, the read head between the read columns aligned with the truth columns around it, one to one) is one minor
  `column` difference, not a missing plus an extra head; the strict structures (`read`, `fields`, `state`,
  `extra_heads`) are kept as before.
- `metrics(c)` gives six numbers. The three main ones count only the critical differences: `accuracy` (1 when no
  critical difference and the clef and the armadura of the ctx line are the truth's), `accuracy (intra-muestra)`
  (`items_critical_truth / (items_truth + items_critical_extra)`) and `accuracy (notas)` (`heads_right_notas /
  (heads_truth + heads_critical_extra)`: a head is right with a partner and no critical field). The strict ones count
  every difference, as the metrics did before Phase 3.1: `accuracy (strict)` (`items_right == items_truth` and no extra
  item), `accuracy (intra-muestra, strict)` (`items_right / (items_truth + items_extra)`) and `accuracy (notas, place)`
  (`heads_right_place / (heads_truth + heads_extra)`: the old notas, the place only). Each is 1.0 when its denominator
  is 0. Functions: `accuracy`, `accuracy_intra`, `accuracy_notas`, `accuracy_strict`, `accuracy_intra_strict`,
  `accuracy_notas_place`.
- `aggregate(rows)` over `(sample id, section, subsection, Comparison)`: global, by section, by subsection; each group
  has the six numbers, `critical` and `minor` (the summed counts of differences) and `samples`. `accuracy` is the share
  of samples with no critical difference, `accuracy (intra-muestra)` the mean over samples, `accuracy (notas)` the pooled
  sum of right heads over the pooled sum of denominators (not a mean); the strict ones likewise.
- `agree(a, b)`: STRICT: fully right in both directions (`accuracy_strict`) and the same context line (acceptance of a
  ground truth, plan 2.8); a minor difference is not forgiven.
- `diff_marks(c) -> DiffMarks`: the data of the diff drawing of the READING (no drawing code): each head `right`,
  `wrong-place` (no partner: critical), `wrong-fields` or `shifted` (a column shift partner), with its `severity`
  (head fields only, grupo apart); each unit with a `severity` (`critical`: a wrong figure; `minor`: only its grupo
  differs, or a grupo unit with an unmatched head); the missing truth heads (with no partner, a column shift included)
  with the aligned reading column or the two around it; the wrong, missing and extra marks, critical first. Indices
  refer to `c.read` (canonical); `line` is the source line.

Choices (the docstring of `compare.py` has them all): heads match inside aligned columns by pentagrama and place,
one to one; two columns with no head in common are never aligned; a grupo is right when every unit of it has the
same heads, stem side and counts; a head's `grupo` field is wrong when one of its grupos is not wholly right or it is
in a grupo on one side only; the gap of a mark is the number of aligned pairs before it (for a clef and an octava
line, the pairs with a matched head of its pentagrama); a moved or changed mark is `wrong` (not missing + extra); an
octava line, a trino (kind, sign, `zzend` gap) and a printed number (`n`, covered heads) are one item each (a `rest` line,
a column of silencios, is an item like a bar line: its figure in its gap); the
context line is not an item (its clef or armadura that differs makes the sample wrong, `accuracy` 0); a reading that
does not parse is empty, with `unreadable`.

Tests: `PYTHONPATH=ocr:src taskset -c 16-31 .venv/bin/python -m pytest ocr/tests/test_metrics_*.py -q` (`test_metrics_compare.py`: the
32 mutations, strict counts and critical counts; `test_metrics_severity.py`: one test per row of the severity table).
