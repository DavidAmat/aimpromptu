"""The three metrics of implementation 08 (plan section 2.6; format document section 11) and the diff drawing data."""

from .compare import FIELDS, Comparison, HeadRef, HeadResult, ItemRef, ItemResult, compare
from .diff import DiffHead, DiffMarks, DiffMissing, DiffUnit, diff_marks
from .scores import (
    ACCURACY,
    INTRA,
    METRICS,
    NOTAS,
    accuracy,
    accuracy_intra,
    accuracy_notas,
    aggregate,
    agree,
    metrics,
)

__all__ = [
    "ACCURACY",
    "FIELDS",
    "INTRA",
    "METRICS",
    "NOTAS",
    "Comparison",
    "DiffHead",
    "DiffMarks",
    "DiffMissing",
    "DiffUnit",
    "HeadRef",
    "HeadResult",
    "ItemRef",
    "ItemResult",
    "accuracy",
    "accuracy_intra",
    "accuracy_notas",
    "aggregate",
    "agree",
    "compare",
    "diff_marks",
    "metrics",
]
