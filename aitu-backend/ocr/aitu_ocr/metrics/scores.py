"""The three metrics of plan section 2.6, their aggregation, and the agreement of two transcriptions."""

from __future__ import annotations

from collections.abc import Iterable

from aitu_ocr.annotation import Annotation

from .compare import Comparison, compare

ACCURACY = "accuracy"
INTRA = "accuracy (intra-muestra)"
NOTAS = "accuracy (notas)"
METRICS = (ACCURACY, INTRA, NOTAS)


def accuracy(c: Comparison) -> int:
    """1 when the sample is fully right (every item of the truth right and no extra item), else 0."""
    return int(c.items_right == c.items_truth and c.items_extra == 0)


def accuracy_intra(c: Comparison) -> float:
    """items_right / (items_truth + items_extra); 1.0 when both are 0."""
    den = c.items_truth + c.items_extra
    return c.items_right / den if den else 1.0


def accuracy_notas(c: Comparison) -> float:
    """heads_right_place / (heads_truth + heads_extra); 1.0 when both are 0."""
    den = c.heads_truth + c.heads_extra
    return c.heads_right_place / den if den else 1.0


def metrics(c: Comparison) -> dict[str, float]:
    """The three metrics of one sample, under their names."""
    return {ACCURACY: float(accuracy(c)), INTRA: accuracy_intra(c), NOTAS: accuracy_notas(c)}


def agree(a: Annotation | str, b: Annotation | str) -> bool:
    """Two transcriptions agree when the comparison is fully right in both directions (plan 2.8) and their context
    lines are equal (the context is copied from the crop, so a different one is a transcription error).
    """
    ab = compare(a, b)
    return accuracy(ab) == 1 and not ab.context_differs and accuracy(compare(b, a)) == 1


def _scores(cs: list[Comparison]) -> dict[str, float]:
    if not cs:
        return {ACCURACY: 1.0, INTRA: 1.0, NOTAS: 1.0, "samples": 0}
    right = sum(c.heads_right_place for c in cs)
    den = sum(c.heads_truth + c.heads_extra for c in cs)
    return {
        ACCURACY: sum(accuracy(c) for c in cs) / len(cs),
        INTRA: sum(accuracy_intra(c) for c in cs) / len(cs),
        NOTAS: right / den if den else 1.0,
        "samples": len(cs),
    }


def aggregate(rows: Iterable[tuple[str, str, str, Comparison]]) -> dict:
    """The three metrics over rows of (sample id, section, subsection, Comparison), global, by section, by subsection.

    - accuracy: the share of samples that are fully right;
    - accuracy (intra-muestra): the mean over the samples of the per-sample value;
    - accuracy (notas): the sum of the heads right in place over the sum of (heads of the truth + extra heads),
      pooled over the samples (not a mean of per-sample values), 1.0 when that sum is 0.
    `samples` is the number of samples of the group. Result:
    {"global": scores, "sections": {section: scores}, "subsections": {section: {subsection: scores}}}.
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
