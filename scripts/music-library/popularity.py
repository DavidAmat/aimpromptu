"""Popularity from chart positions.

The formula is copied from the app plan, section 15.6. The library plan, section 8,
keeps the same weights and sets N to 100. A position worse than N adds nothing.
The score is rounded to one decimal place. This file does not read the database.
Phase 5 writes the all-weeks scores and prints a time range.
"""

from __future__ import annotations

import math

N = 100
SUM_WEIGHT = 0.6
PEAK_WEIGHT = 0.4
SATURATION = 10.0


def points(position: int, n: int = N) -> float:
    """The points of one week at this position. Zero when the position is outside 1..N."""
    if position < 1 or position > n:
        return 0.0
    return ((n + 1 - position) / n) ** 2


def popularity(positions: list[int], n: int = N) -> float:
    """P for these positions, rounded to one decimal place.

    positions are the chart positions inside the chosen time range. The caller
    drops the weeks that are outside the range before calling this function.
    """
    counted = [position for position in positions if 1 <= position <= n]
    if not counted:
        return 0.0
    total = sum(points(position, n) for position in counted)
    best = min(counted)
    peak = ((n + 1 - best) / n) ** 3
    score = 100.0 * (
        SUM_WEIGHT * (1.0 - math.exp(-total / SATURATION)) + PEAK_WEIGHT * peak
    )
    return round(score, 1)
