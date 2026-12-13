# Copied from aitu-backend/ocr/lab/granular/det/puntillos/veto.py by ocr/lab/export_app.py (lab commit f63f284e9400). Do not edit: change the lab and copy again.
"""What other detectors (and the ink) say is no puntillo (the user, 2026-12-11): the ball of a silencio, a dot of the dotted line of an octava. ``vetoes(box, score, nl_dots, ctx)`` -> the rule's name or None."""
from __future__ import annotations
import cv2, numpy as np

SP = 24.0
SIL_MIN = 0.2


def ink_dots(nl) -> list:
    """the dot-sized pieces of ink, staff lines out: centres (x, y)"""
    n, _, st, c = cv2.connectedComponentsWithStats(nl.astype(np.uint8), connectivity=8)
    return [(float(c[k][0]), float(c[k][1])) for k in range(1, n) if 4 <= st[k][2] <= 14 and 4 <= st[k][3] <= 14 and st[k][4] >= 0.5 * st[k][2] * st[k][3]]


def dotted_lines(dots, reach: float = 0.8 * SP, least: int = 4) -> list:
    """the dots that stand in a chain of ``least`` or more, each at most ``reach`` from the next (a dotted line, also where it turns up or down at its end; the dots of an acorde are a whole space apart): centres"""
    pts = sorted(dots); n = len(pts); par = list(range(n))
    def root(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if pts[j][0] - pts[i][0] > reach: break
            if (pts[j][0] - pts[i][0]) ** 2 + (pts[j][1] - pts[i][1]) ** 2 <= reach ** 2: par[root(i)] = root(j)
    size: dict = {}
    for i in range(n): size[root(i)] = size.get(root(i), 0) + 1
    return [pts[i] for i in range(n) if size[root(i)] >= least]


def vetoes(box, ctx, dotted) -> str | None:
    x, y = 0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3]); inside = lambda b, p=2: b[0] - p <= x <= b[2] + p and b[1] - p <= y <= b[3] + p
    for s in (ctx or {}).get("silencios", []):
        if s["score"] >= SIL_MIN and inside(s["box"]): return "of-a-silencio"
    for o in (ctx or {}).get("octavas", []):
        if any(inside(b, 6) for b in o): return "of-an-octava"
    if any(abs(x - a) < 5 and abs(y - b) < 5 for a, b in dotted): return "dotted-line"
    return None
