"""Where a unit stands (3B.4.17): the x of its stem side, never of a head moved across the stem by a second, never of its alteraciones.

The music rule (the user, gate G7): a chord's column is the place of its stem, the heads on the normal side of the stem. An up stem has its
heads on its left and puts the upper head of a second on its right; a down stem has its heads on its right and puts a head of a second on
its left. So the normal heads of an up stem are the leftmost ones, of a down stem the rightmost ones (no stem: the leftmost). A head whose
centre stands more than ``DISPLACED_HEADS`` head widths from that side is a displaced head (it is drawn, it does not place the unit).

Pure functions on boxes ``[x0, y0, x1, y1]`` (any pixels).
"""

from __future__ import annotations

#: A head whose centre stands more than this many head widths from the stem side of its unit is on the other side of the stem.
DISPLACED_HEADS = 0.5


def cx(box) -> float:
    return (box[0] + box[2]) / 2


def width(box) -> float:
    return max(box[2] - box[0], 1.0)


def normal_heads(boxes: list, up: bool | None) -> list[int]:
    """The indices of the heads on the stem's normal side (all of them when no head is displaced)."""
    if not boxes:
        return []
    xs = [cx(b) for b in boxes]
    w = sorted(width(b) for b in boxes)[len(boxes) // 2]
    side = max(xs) if up is False else min(xs)
    return [i for i, x in enumerate(xs) if abs(x - side) <= DISPLACED_HEADS * w]


def displaced_heads(boxes: list, up: bool | None) -> list[int]:
    keep = set(normal_heads(boxes, up))
    return [i for i in range(len(boxes)) if i not in keep]


def anchor(boxes: list, up: bool | None) -> float | None:
    """The x of a unit: the mean centre of its normal heads."""
    idx = normal_heads(boxes, up)
    return sum(cx(boxes[i]) for i in idx) / len(idx) if idx else None


def stem_up(stem: str | None) -> bool | None:
    return True if stem == "up" else False if stem == "dn" else None
