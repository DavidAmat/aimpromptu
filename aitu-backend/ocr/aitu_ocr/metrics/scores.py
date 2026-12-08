"""The metrics of plan section 2.6 with the severity of Phase 3.1, their aggregation, and the agreement of two
transcriptions.

Three main metrics count only the *critical* differences (those that change what is played, see `compare.py` and
section 6 of `08-implementation-subphase-3.1.1.md`); three strict ones count every difference, as the metrics did
before Phase 3.1:

| main                          | strict                              |
|-------------------------------|-------------------------------------|
| `accuracy`                    | `accuracy (strict)`                 |
| `accuracy (intra-muestra)`    | `accuracy (intra-muestra, strict)`  |
| `accuracy (notas)`            | `accuracy (notas, place)`           |

`accuracy (notas)` counts a head as right when it has a partner (same pentagrama and place; the same column or a
column shift) and no critical field; the old notas counted the place only (`accuracy (notas, place)`).
"""

from __future__ import annotations

from collections.abc import Iterable

from aitu_ocr.annotation import Annotation

from .compare import Comparison, compare

ACCURACY = "accuracy"
INTRA = "accuracy (intra-muestra)"
NOTAS = "accuracy (notas)"
ACCURACY_STRICT = "accuracy (strict)"
INTRA_STRICT = "accuracy (intra-muestra, strict)"
NOTAS_PLACE = "accuracy (notas, place)"
METRICS = (ACCURACY, INTRA, NOTAS)  # the three main ones (critical differences only)
METRICS_STRICT = (ACCURACY_STRICT, INTRA_STRICT, NOTAS_PLACE)
ALL_METRICS = METRICS + METRICS_STRICT


# ---------------------------------------------------------------- strict (every difference counts)


def accuracy_strict(c: Comparison) -> int:
    """1 when the sample is fully right (every item of the truth right and no extra item), else 0."""
    return int(c.items_right == c.items_truth and c.items_extra == 0)


def accuracy_intra_strict(c: Comparison) -> float:
    """items_right / (items_truth + items_extra); 1.0 when both are 0."""
    den = c.items_truth + c.items_extra
    return c.items_right / den if den else 1.0


def accuracy_notas_place(c: Comparison) -> float:
    """heads_right_place / (heads_truth + heads_extra); 1.0 when both are 0."""
    den = c.heads_truth + c.heads_extra
    return c.heads_right_place / den if den else 1.0


# ---------------------------------------------------------------- critical differences only


def accuracy(c: Comparison) -> int:
    """1 when the sample has no critical difference (and the clef and the armadura of its ctx line are the truth's)."""
    return int(
        c.items_critical_truth == c.items_truth
        and c.items_critical_extra == 0
        and not c.context_clef_differs
        and not c.context_key_differs
    )


def accuracy_intra(c: Comparison) -> float:
    """Items with no critical difference / (items_truth + critical extra items); 1.0 when both are 0."""
    den = c.items_truth + c.items_critical_extra
    return c.items_critical_truth / den if den else 1.0


def accuracy_notas(c: Comparison) -> float:
    """Truth heads with a partner and no critical field / (heads_truth + critical extra heads); 1.0 when both are 0."""
    den = c.heads_truth + c.heads_critical_extra
    return c.heads_right_notas / den if den else 1.0


def metrics(c: Comparison) -> dict[str, float]:
    """The six metrics of one sample, under their names."""
    return {
        ACCURACY: float(accuracy(c)),
        INTRA: accuracy_intra(c),
        NOTAS: accuracy_notas(c),
        ACCURACY_STRICT: float(accuracy_strict(c)),
        INTRA_STRICT: accuracy_intra_strict(c),
        NOTAS_PLACE: accuracy_notas_place(c),
    }


def agree(a: Annotation | str, b: Annotation | str) -> bool:
    """Two transcriptions agree when the comparison is fully right in both directions (plan 2.8) and their context
    lines are equal (the context is copied from the crop, so a different one is a transcription error). STRICT: the
    acceptance of a truth does not forgive a minor difference."""
    ab = compare(a, b)
    return accuracy_strict(ab) == 1 and not ab.context_differs and accuracy_strict(compare(b, a)) == 1


def _scores(cs: list[Comparison]) -> dict[str, float]:
    if not cs:
        return {**{k: 1.0 for k in ALL_METRICS}, "critical": 0, "minor": 0, "samples": 0}
    n = len(cs)
    den = sum(c.heads_truth + c.heads_critical_extra for c in cs)
    den_place = sum(c.heads_truth + c.heads_extra for c in cs)
    return {
        ACCURACY: sum(accuracy(c) for c in cs) / n,
        INTRA: sum(accuracy_intra(c) for c in cs) / n,
        NOTAS: sum(c.heads_right_notas for c in cs) / den if den else 1.0,
        ACCURACY_STRICT: sum(accuracy_strict(c) for c in cs) / n,
        INTRA_STRICT: sum(accuracy_intra_strict(c) for c in cs) / n,
        NOTAS_PLACE: sum(c.heads_right_place for c in cs) / den_place if den_place else 1.0,
        "critical": sum(c.n_critical for c in cs),
        "minor": sum(c.n_minor for c in cs),
        "samples": n,
    }


def aggregate(rows: Iterable[tuple[str, str, str, Comparison]]) -> dict:
    """The six metrics over rows of (sample id, section, subsection, Comparison), global, by section, by subsection.

    - accuracy: the share of samples with no critical difference (`accuracy (strict)`: fully right samples);
    - accuracy (intra-muestra): the mean over the samples of the per-sample value (`, strict`: every difference);
    - accuracy (notas): the sum of the heads right (a partner and no critical field) over the sum of (heads of the
      truth + critical extra heads), pooled over the samples (not a mean), 1.0 when that sum is 0
      (`accuracy (notas, place)`: the heads with a match in place over the heads of the truth + extra heads).
    `critical` and `minor` are the summed counts of critical and minor differences, `samples` the number of samples
    of the group. Result: {"global": scores, "sections": {section: scores}, "subsections": {section: {subsection:
    scores}}}.
    """
    rows = list(rows)
    sections: dict[str, list[Comparison]] = {}
    subsections: dict[str, dict[str, list[Comparison]]] = {}
    for _, section, subsection, c in rows:
        sections.setdefault(section, []).append(c)
        subsections.setdefault(section, {}).setdefault(subsection, []).append(c)
    return {
        "global": _scores([r[3] for r in rows]),
        "sections": {s: _scores(cs) for s, cs in sections.items()},
        "subsections": {
            s: {ss: _scores(cs) for ss, cs in d.items()} for s, d in subsections.items()
        },
    }
